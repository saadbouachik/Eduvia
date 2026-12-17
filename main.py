import hashlib
import io
import os
import secrets
import shutil
from backend import recovery
from backend.illustrations import illustration, illustrate_sections
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Literal, Optional
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from backend.extraction import EXTRACTORS, SIGNATURES
import json
import logging
import re

from fastapi import Request
from fastapi.responses import FileResponse, RedirectResponse
from backend.passkeys import configured_origin

from backend.services import get_audio, get_llm
from backend.errors import AIUnavailableError, InvalidServiceResponseError, RateLimitedError
from backend.schemas import ChatTurn, all_allowed_actions, intent_for_action

FRONTEND = Path(__file__).resolve().parent / "frontend"
MAX_UPLOAD_MB = 20
DATA_DIR = Path(os.getenv("NOUR_DATA_DIR", "."))
STORAGE = DATA_DIR / "storage"
STORAGE.mkdir(parents=True, exist_ok=True)
DB_PATH = str(DATA_DIR / "courses.db")

from backend import operations
app = FastAPI(title="Assistant IA - Accessibilité des cours",lifespan=operations.lifespan)

@app.get("/", include_in_schema=False)
def frontend(request: Request):
    # Use the same host for the initial page, session cookie and WebAuthn ceremony.
    if request.url.hostname in {"127.0.0.1", "::1"} and request.url.scheme == "http":
        port = request.url.port or 80
        local = "http://localhost" if port == 80 else f"http://localhost:{port}"
        if configured_origin() == local:
            return RedirectResponse(local + "/", status_code=307)
    return FileResponse(FRONTEND / "index.html")

@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(FRONTEND / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/mobile.js", include_in_schema=False)
@app.get("/sw.js", include_in_schema=False)
def mobile_script(request: Request):
    name = request.scope["route"].path.lstrip("/")
    return FileResponse(FRONTEND / name, media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/icon/{size}.png", include_in_schema=False)
def mobile_icon(size: int):
    from PIL import Image
    from fastapi.responses import Response
    if size not in (192, 512):
        raise HTTPException(404)
    with Image.open(FRONTEND / "eduvia.png") as logo:
        buffer = io.BytesIO()
        logo.resize((size, size), Image.Resampling.LANCZOS).save(buffer, "PNG")
    return Response(buffer.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.get("/classroom.js", include_in_schema=False)
def classroom_script():
    return FileResponse(FRONTEND / "classroom.js", media_type="text/javascript")

@app.get("/eduvia.png", include_in_schema=False)
def platform_logo():
    return FileResponse(FRONTEND / "eduvia.png", media_type="image/png")

@app.get("/school.js", include_in_schema=False)
def school_script():
    return FileResponse(FRONTEND / "school.js", media_type="text/javascript")

@app.get("/lessons.js", include_in_schema=False)
def lessons_script():
    return FileResponse(FRONTEND / "lessons.js", media_type="text/javascript")


# ---------- Format d'erreur unique pour toute l'API ----------
# Toutes les erreurs ont la même forme :
# {"error": {"code": "NOT_FOUND", "message": "Cours introuvable."}}

ERROR_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_FORMAT",
    422: "UNPROCESSABLE",
    429: "RATE_LIMITED",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
}
DEFAULT_MESSAGES = {
    "Not Found": "Adresse introuvable.",
    "Method Not Allowed": "Méthode non autorisée.",
}


def error_response(status_code: int, code: str, message: str, details=None):
    error = {"code": code, "message": message}
    if details:
        error["details"] = details
    return JSONResponse(status_code=status_code, content={"error": error})


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    message = DEFAULT_MESSAGES.get(str(exc.detail), str(exc.detail))
    return error_response(exc.status_code, ERROR_CODES.get(exc.status_code, "ERROR"), message)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    details = [
        {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
        for err in exc.errors()
    ]
    return error_response(422, "INVALID_REQUEST", "Les données envoyées sont invalides.", details)


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    logging.error("Erreur inattendue", exc_info=exc)
    return error_response(500, "INTERNAL_ERROR", "Une erreur inattendue s'est produite.")


# ---------- Base de données (SQLite / PostgreSQL) ----------

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

@contextmanager
def db():
    """Ouvre la base, la referme toujours proprement à la fin."""
    if DATABASE_URL:
        from backend.postgres import connection
        with connection(DATABASE_URL) as conn:
            yield conn
        return
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Crée les tables nécessaires au démarrage."""
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS courses (
                id TEXT PRIMARY KEY,
                title TEXT,
                language TEXT,
                status TEXT,
                text TEXT,
                page_count INTEGER,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS adult_access (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                salt BLOB NOT NULL,
                code_hash BLOB NOT NULL
            )
            """
        )


init_db()

from backend.classroom import install
session = install(app, db)


def find_course(course_id: str):
    """Retourne le cours, ou renvoie une erreur 404 s'il n'existe pas."""
    with db() as conn:
        row = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Cours introuvable.")
    return row


# ---------- Les "fiches" que l'appli doit remplir pour nous parler ----------

class AdaptRequest(BaseModel):
    language: Literal["fr", "ar"]
    age_range: str = "5-6"


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    mode: Literal["course", "general"]
    # Les anciens clients envoient encore language. Ne pas imposer ce choix à la réponse.
    course_id: Optional[str] = None
    lesson_id: Optional[int] = None
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


class SynthesizeRequest(BaseModel):
    text: str
    language: Literal["fr", "ar", "ary"]


class CommandRequest(BaseModel):
    text: str
    screen: Optional[str] = None


class AdultLoginRequest(BaseModel):
    code: str = Field(pattern=r"^[0-9]{4}$")


class AdultCodeChangeRequest(BaseModel):
    current_code: str = Field(pattern=r"^[0-9]{4}$")
    new_code: str = Field(pattern=r"^[0-9]{4}$")


class AdultRecoveryRequest(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class AdultRecoveryVerifyRequest(BaseModel):
    recovery_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


def hash_adult_code(code: str, salt: bytes) -> bytes:
    return hashlib.scrypt(code.encode("ascii"), salt=salt, n=2**14, r=8, p=1)


def verify_adult_code(conn: sqlite3.Connection, candidate: str) -> bool:
    saved = conn.execute("SELECT salt, code_hash FROM adult_access WHERE id = 1").fetchone()
    if saved is not None:
        return secrets.compare_digest(hash_adult_code(candidate, saved["salt"]), saved["code_hash"])
    code = os.getenv("ADULT_CODE", "")
    if not re.fullmatch(r"[0-9]{4}", code):
        raise HTTPException(503, "Le code administrateur doit être configuré par le responsable.")
    return secrets.compare_digest(candidate, code)


recovery_lock = Lock()
recovery_last_attempt = None
recovery_challenge = None


@app.post("/api/adult/login")
def adult_login(data: AdultLoginRequest, request: Request):
    with db() as conn:
        if not verify_adult_code(conn, data.code):
            raise HTTPException(401, "Code incorrect.")
    return session(request)


@app.post("/api/adult/change-code")
def change_adult_code(data: AdultCodeChangeRequest, request: Request):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not verify_adult_code(conn, data.current_code):
            raise HTTPException(401, "Le code actuel est incorrect.")
        if data.new_code == data.current_code:
            raise HTTPException(422, "Choisis un code différent du code actuel.")
        salt = secrets.token_bytes(16)
        conn.execute(
            """
            INSERT INTO adult_access (id, salt, code_hash) VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET salt = excluded.salt, code_hash = excluded.code_hash
            """,
            (salt, hash_adult_code(data.new_code, salt)),
        )
        conn.execute("DELETE FROM sessions WHERE role='admin'")
    return session(request)


@app.post("/api/adult/recover")
def recover_adult_code(data: AdultRecoveryRequest):
    global recovery_last_attempt, recovery_challenge
    recipient = os.getenv("ADULT_RECOVERY_EMAIL", "").strip()
    recovery.smtp_config()
    if not recipient:
        raise HTTPException(503, "Configure l’adresse de récupération administrateur.")

    recovery_id = secrets.token_hex(16)
    response = {"recovery_id": recovery_id}
    if data.email.casefold() != recipient.casefold():
        return response

    with recovery_lock:
        now = time.monotonic()
        if recovery_last_attempt is not None and now - recovery_last_attempt < 60:
            raise HTTPException(429, "Attends une minute avant de demander un nouveau code.")
        recovery_last_attempt = now

    code = f"{secrets.randbelow(1_000_000):06d}"
    recovery.send_code(recipient, code, "récupération de l’accès administrateur")
    with recovery_lock:
        if recovery_last_attempt == now:
            recovery_challenge = (recovery_id, code, time.monotonic() + 600, 5)
    return response


@app.post("/api/adult/recover/verify")
def verify_adult_recovery(data: AdultRecoveryVerifyRequest, request: Request):
    global recovery_challenge
    with recovery_lock:
        if recovery_challenge is not None:
            recovery_id, code, expires, attempts = recovery_challenge
            if time.monotonic() >= expires:
                recovery_challenge = None
            elif secrets.compare_digest(data.recovery_id, recovery_id):
                if secrets.compare_digest(data.code, code):
                    recovery_challenge = None
                    return session(request)
                recovery_challenge = (recovery_id, code, expires, attempts - 1) if attempts > 1 else None
    raise HTTPException(401, "Code de récupération incorrect ou expiré.")


# ---------- Les endpoints ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/courses")
def create_course(request: Request, file: UploadFile = File(...), language: str = Form("fr")):
    # 1. Vérifier l'extension (.pdf, .docx ou .pptx)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SIGNATURES:
        raise HTTPException(
            status_code=415,
            detail="Formats acceptés : PDF, Word (.docx) et PowerPoint (.pptx).",
        )

    # 2. Lire le fichier et vérifier sa taille
    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail="Fichier trop volumineux.")

    # 3. Vérifier que le contenu correspond bien au type annoncé
    if not data.startswith(SIGNATURES[ext]):
        raise HTTPException(status_code=400, detail="Ce fichier est corrompu ou n'est pas du type annoncé.")

    # 4. Extraire le texte (une entrée par page, par bloc ou par diapositive)
    try:
        pages = EXTRACTORS[ext](data)
    except Exception:
        raise HTTPException(status_code=400, detail="Impossible de lire ce document.")

    text = "\n\n".join(p for p in pages if p)
    if len(text) >= 20:
        status = "ready"
    else:
        status = "needs_ocr" if ext == ".pdf" else "empty"

    if language == "auto":
        arabic = sum(c.isalpha() and "\u0600" <= c <= "\u06ff" for c in text)
        language = "ar" if arabic * 2 > sum(c.isalpha() for c in text) else "fr"

    # 5. Sauvegarder le fichier original
    course_id = str(uuid.uuid4())
    folder = STORAGE / course_id
    folder.mkdir()
    (folder / f"original{ext}").write_bytes(data)

    # 6. Enregistrer le cours dans la base de données
    with db() as conn:
        conn.execute("INSERT INTO documents VALUES(?,?)",(course_id,request.state.username))
        conn.execute(
            "INSERT INTO courses (id, title, language, status, text, page_count, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                course_id,
                file.filename,
                language,
                status,
                text,
                len(pages),
                datetime.now(timezone.utc).isoformat(),
            ),
        )

    return {
        "course_id": course_id,
        "status": status,
        "language": language,
        "extracted_text": text,
        "page_count": len(pages),
    }


@app.get("/courses")
def list_courses(request: Request):
    with db() as conn:
        rows = conn.execute(
            "SELECT id AS course_id, title, language, status, page_count, created_at, text "
            "FROM courses WHERE id IN (SELECT id FROM documents WHERE teacher=?) ORDER BY created_at DESC",
            (request.state.username,)
        ).fetchall()
    # Regrouper les copies du même enseignant sans exposer le texte extrait.
    groups = {}
    files = []
    for row in rows:
        item = dict(row)
        content = item.pop("text")
        if content and item["status"] == "ready":
            key = (item["title"], item["language"], hashlib.sha256(content.encode()).digest())
            item["import_group"] = groups.setdefault(key, item["course_id"])
        files.append(item)
    return files


@app.get("/courses/{course_id}")
def get_course(course_id: str):
    row = find_course(course_id)
    return {
        "course_id": row["id"],
        "title": row["title"],
        "language": row["language"],
        "status": row["status"],
        "page_count": row["page_count"],
        "created_at": row["created_at"],
        "extracted_text": row["text"],
    }


ALLOWED_ACTIONS = all_allowed_actions()  # liste unique, définie dans schemas.py
MAX_AUDIO_MB = 10
MAX_AUDIO_MB = 10
AUDIO_DIR = STORAGE / "audio"
AUDIO_DIR.mkdir(exist_ok=True)
AUDIO_EXTENSIONS = {"audio/wav": ".wav", "audio/mpeg": ".mp3", "audio/ogg": ".ogg"}


def init_adaptations_table():
    """Table qui garde les leçons adaptées (pour ne pas rappeler l'IA pour rien)."""
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS adaptation_parts(
            course_id TEXT, language TEXT, age_range TEXT, part TEXT, lesson TEXT,
            PRIMARY KEY(course_id,language,age_range,part))""")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS adaptations (
                course_id TEXT,
                language TEXT,
                age_range TEXT,
                lesson TEXT,
                created_at TEXT,
                PRIMARY KEY (course_id, language, age_range)
            )
            """
        )


init_adaptations_table()


def age_from_range(age_range: str) -> int:
    """'5-6' devient 6 (le module IA attend un âge, pas une tranche)."""
    numbers = [int(n) for n in re.findall(r"\d+", age_range)]
    return numbers[-1] if numbers else 5


def call_service(get_service, method: str, *args):
    """Appelle l'IA ou l'audio et traduit leurs pannes en erreurs claires."""
    try:
        return getattr(get_service(), method)(*args)
    except RateLimitedError:
        raise HTTPException(status_code=429, detail="Trop de demandes en ce moment. Réessaie dans une minute.")
    except InvalidServiceResponseError:
        raise HTTPException(status_code=502, detail="L'assistant a renvoyé une réponse invalide.")
    except AIUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        logging.exception("Erreur dans un service IA/audio")
        raise HTTPException(status_code=503, detail="Le service est momentanément indisponible. Réessaie dans un instant.")
    
@app.delete("/courses/{course_id}")
def delete_course(course_id: str):
    find_course(course_id)  # renvoie une erreur 404 si le cours n'existe pas
    with db() as conn:
        conn.execute("DELETE FROM adaptations WHERE course_id = ?", (course_id,))
        conn.execute("DELETE FROM adaptation_parts WHERE course_id = ?", (course_id,))
        conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (course_id,))
    shutil.rmtree(STORAGE / course_id, ignore_errors=True)
    return {"deleted": True}


def complete_title_icon(lesson):
    if lesson.get("title_svg") or not lesson.get("title"):
        return False
    try:
        paths = get_llm().generate_title_svg(lesson["title"])
    except (AIUnavailableError, RateLimitedError, InvalidServiceResponseError, ValueError, TypeError):
        logging.warning("Icône du titre indisponible, adaptation conservée.")
        return False
    if isinstance(paths, list) and paths:
        lesson["title_svg"] = paths
        return True
    return False


@app.post("/courses/{course_id}/adapt")
def adapt_course(course_id: str, body: AdaptRequest):
    row = find_course(course_id)
    if row["status"] != "ready":
        raise HTTPException(
            status_code=422,
            detail=f"Ce cours n'a pas de texte exploitable (statut : {row['status']}).",
        )

    # 1. Déjà adapté ? On réutilise la leçon (économise le quota de l'IA)
    with db() as conn:
        saved = conn.execute(
            "SELECT lesson FROM adaptations WHERE course_id = ? AND language = ? AND age_range = ?",
            (course_id, body.language, body.age_range),
        ).fetchone()
        # Un nouvel envoi change l'identifiant, même si le texte est identique.
        previous = saved or conn.execute("""
            SELECT a.lesson FROM adaptations a
            JOIN courses c ON c.id=a.course_id
            JOIN documents src ON src.id=c.id
            JOIN documents dest ON dest.teacher=src.teacher
            WHERE dest.id=? AND c.title=? AND c.text=? AND c.language=?
              AND a.language=? AND a.age_range=?
            ORDER BY a.created_at DESC LIMIT 1
        """, (course_id, row["title"], row["text"], row["language"],
              body.language, body.age_range)).fetchone()
    if previous:
        lesson = json.loads(previous["lesson"])
        lesson["course_id"] = course_id
        if complete_title_icon(lesson) or not saved:
            with db() as conn:
                conn.execute("INSERT OR REPLACE INTO adaptations (course_id,language,age_range,lesson,created_at) "
                             "VALUES (?,?,?,?,?)", (course_id, body.language, body.age_range,
                             json.dumps(lesson, ensure_ascii=False), datetime.now(timezone.utc).isoformat()))
        return lesson

    # Réutiliser les parties traitées si le quota a interrompu un document long.
    from backend.llm_service import chunk_text, MAX_CHUNKS
    chunks = chunk_text(row["text"], size=9000)
    if not chunks or len(chunks) > MAX_CHUNKS:
        raise HTTPException(413, "Document incompatible avec l’adaptation IA. Découpe le document en fichiers plus courts.")
    parts = []
    for chunk in chunks:
        key = (course_id, body.language, body.age_range, hashlib.sha256(chunk.encode()).hexdigest())
        with db() as conn:
            cached = conn.execute("""SELECT lesson FROM adaptation_parts
                WHERE course_id=? AND language=? AND age_range=? AND part=?""", key).fetchone()
        if cached:
            parts.append(json.loads(cached["lesson"]))
            continue
        part = call_service(get_llm, "adapt_course", chunk, body.language, age_from_range(body.age_range))
        if not isinstance(part, dict) or not part.get("sections"):
            raise HTTPException(502, "Aucune partie exploitable reçue du modèle IA.")
        parts.append(part)
        if len(chunks)>1:
            with db() as conn:
                conn.execute("INSERT OR REPLACE INTO adaptation_parts VALUES(?,?,?,?,?)",
                             (*key, json.dumps(part, ensure_ascii=False)))
    result = {**parts[0], "sections": [section for part in parts for section in part["sections"]]}
    lesson = {"course_id": course_id, "language": body.language, "age_range": body.age_range, **result}

    complete_title_icon(lesson)
    illustrate_sections(lesson["sections"])

    # 3. On garde la leçon dans la base
    with db() as conn:
        conn.execute("DELETE FROM adaptation_parts WHERE course_id=? AND language=? AND age_range=?",
                     (course_id,body.language,body.age_range))
        conn.execute(
            "INSERT OR REPLACE INTO adaptations (course_id, language, age_range, lesson, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                course_id,
                body.language,
                body.age_range,
                json.dumps(lesson, ensure_ascii=False),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    return lesson


app.post("/api/illustration")(illustration)


def lesson_context(lesson, question):
    """Conserver les numéros du lecteur, même si le texte doit être tronqué."""
    sections = [
        f"Partie {i} — {s.get('heading', '')}\n{s['t']}\n{s['d']}"
        for i, s in enumerate(lesson["sl"], 1)
    ]
    match = re.search(r"\b(?:partie|section|الجزء|الفقرة)\s*(?:numéro|n°|رقم)?\s*(\d{1,4})\b", question, re.I)
    index = int(match[1]) if match else None
    if not index:
        for i, ordinal in enumerate(("première|premiere|الأول|الأولى", "deuxième|deuxieme|seconde|الثاني|الثانية",
                                     "troisième|troisieme|الثالث|الثالثة"), 1):
            if re.search(rf"\b(?:(?:{ordinal}) (?:partie|section)|(?:الجزء|الفقرة) (?:{ordinal}))\b", question, re.I):
                index = i
                break
    if index and index <= len(sections):
        return "\n".join([lesson["ti"], sections[index-1]])
    return "\n".join([lesson["ti"], lesson["r"], *sections])


@app.post("/chat")
def chat(body: ChatRequest, request: Request):
    from backend.school import chat_style, present_answer
    preferences = getattr(request.state, "preferences", [])
    style = chat_style(preferences)
    context = None
    if body.mode == "course" and body.lesson_id is not None:
        lesson = getattr(request.state, "lessons", {}).get(body.lesson_id)
        if not lesson or body.course_id:
            raise HTTPException(403, "Cours non publié.")
        context = lesson_context(lesson, body.question)
    elif body.mode == "course":
        if body.course_id not in request.state.allowed:
            raise HTTPException(403, "Cours non publié.")
        if not body.course_id:
            raise HTTPException(status_code=400, detail="course_id est obligatoire en mode course.")
        lesson = next((l for l in getattr(request.state, "lessons", {}).values()
                       if l.get("course_id") == body.course_id), None)
        row = find_course(body.course_id)
        if row["status"] != "ready":
            raise HTTPException(
                status_code=422,
                detail=f"Ce cours n'a pas de texte exploitable (statut : {row['status']}).",
            )
        context = lesson_context(lesson, body.question) if lesson else row["text"]
    result = call_service(get_llm, "answer_auto", body.question, context, body.history, style)
    mode = body.mode
    if context is not None and isinstance(result, dict) and result.get("off_topic") is True:
        language = result["language"]
        result = call_service(get_llm, "answer_general", body.question, language, body.history, style)
        result["language"] = language
        mode = "general"

    # On vérifie ce que l'IA a renvoyé avant de le transmettre à l'appli
    answer = result.get("answer") if isinstance(result, dict) else None
    if not answer:
        raise HTTPException(status_code=502, detail="L'assistant a renvoyé une réponse invalide.")

    return {
        "answer": present_answer(answer, preferences),
        "uncertain": result.get("uncertain", False),
        "mode": mode,
        "language": result["language"],
    }


@app.post("/voice/transcribe")
def transcribe(audio: UploadFile = File(...), language: str = Form("fr"), seconds: float = Form(0, ge=0, le=60)):
    if language not in ("fr", "ar", "auto"):
        raise HTTPException(status_code=400, detail="Langue non prise en charge.")
    max_bytes = MAX_AUDIO_MB * 1024 * 1024
    data = audio.file.read(max_bytes + 1)
    if not data:
        raise HTTPException(status_code=400, detail="Fichier audio vide.")
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail="Fichier audio trop volumineux.")

    # L'audio n'est PAS sauvegardé : il est transcrit puis oublié
    duration = operations.audio_duration.set(seconds)
    try:
        text = call_service(get_audio, "transcribe", data, language, audio.filename or "audio.webm")
    finally:
        operations.audio_duration.reset(duration)
    return {"transcript": text, "status": "ok" if text else "empty"}


@app.post("/voice/synthesize")
def synthesize(body: SynthesizeRequest, request: Request):
    audio_bytes, mime_type = call_service(get_audio, "synthesize", body.text, body.language)
    filename = str(uuid.uuid4()) + AUDIO_EXTENSIONS.get(mime_type, ".bin")
    (AUDIO_DIR / filename).write_bytes(audio_bytes)
    return {"audio_url": str(request.base_url) + "audio/" + filename, "mime_type": mime_type}


@app.get("/audio/{filename}")
def get_audio_file(filename: str):
    path = AUDIO_DIR / Path(filename).name  # .name empêche d'aller chercher d'autres dossiers
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Audio introuvable ou expiré.")
    return FileResponse(path)


@app.post("/commands")
def command(body: CommandRequest):
    # 1. Règles rapides et sûres ; 2. sinon l'IA propose une action
    action = call_service(get_audio, "match_command", body.text)
    if not action:
        raw = call_service(get_llm, "interpret_intent", body.text, {"screen": body.screen})
        action = raw.get("action") if isinstance(raw, dict) else None
    # Liste blanche : seules les actions autorisées passent
    if isinstance(action, str) and action in ALLOWED_ACTIONS:
        return {"intent": intent_for_action(action), "action": action}
    return {"intent": "unknown", "action": None}
