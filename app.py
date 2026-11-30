"""Nour Classe - serveur Flask.

Sert l'interface (index.html) et fournit :
  /api/chat    -> assistant Minou (Claude) ; repli sur des reponses simples sans cle API
  /api/tts     -> voix francaise / arabe (gTTS), utile si l'appareil n'a pas de voix arabe
  /api/import  -> extraction du texte d'un PDF / DOCX / PPTX et adaptation en diapositives
"""
import io
import json
import os
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from threading import Lock
from pathlib import Path
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_file, send_from_directory

load_dotenv(Path(__file__).resolve().with_name(".env"))
app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 Mo

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
LLM_KEY = (os.getenv("LLM_API_KEY") or os.getenv("OPENROUTER_API_KEY") or "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
client = None
if os.getenv("ANTHROPIC_API_KEY"):
    import anthropic

    client = anthropic.Anthropic(timeout=30.0, max_retries=1)


class AIUnavailable(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def ai_error(status):
    return {
        401: "La clé API IA est invalide. Vérifie la clé dans .env puis redémarre app.py.",
        403: "La clé API ne permet pas d'utiliser ce service ou ce modèle.",
        404: "Le modèle IA est introuvable. Vérifie CLAUDE_MODEL ou LLM_MODEL et LLM_BASE_URL.",
        402: "Le crédit du compte IA est insuffisant. Vérifie la facturation du fournisseur.",
        429: "La limite du service IA est atteinte. Vérifie le quota ou réessaie plus tard.",
    }.get(status, "Le service IA est indisponible pour le moment. Réessaie plus tard.")


def ask(prompt: str, max_tokens: int = 400):
    """Utilise la clé côté serveur, sans jamais l'envoyer au navigateur."""
    if not client:
        if not LLM_KEY:
            raise AIUnavailable("Aucune clé API IA configurée. Renseigne ANTHROPIC_API_KEY dans .env puis redémarre app.py.")
        if not LLM_MODEL:
            raise AIUnavailable("Le modèle IA manque : renseigne LLM_MODEL dans .env puis redémarre app.py.")
        body = json.dumps({"model": LLM_MODEL, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens}).encode()
        req = urlrequest.Request(LLM_BASE_URL + "/chat/completions", data=body, headers={"Authorization": "Bearer " + LLM_KEY, "Content-Type": "application/json"})
        try:
            with urlrequest.urlopen(req, timeout=30) as response:
                text = json.load(response)["choices"][0]["message"]["content"]
        except HTTPError as exc:
            raise AIUnavailable(ai_error(exc.code), 429 if exc.code == 429 else 503) from None
        except (URLError, OSError):
            raise AIUnavailable("Connexion au service IA impossible. Vérifie Internet et LLM_BASE_URL.") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise AIUnavailable("Le service IA a renvoyé une réponse illisible.") from None
    else:
        try:
            r = client.messages.create(model=MODEL, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}])
            text = "".join(b.text for b in r.content if b.type == "text").strip()
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            raise AIUnavailable(ai_error(status), 429 if status == 429 else 503) from None
    if not isinstance(text, str) or not text.strip():
        raise AIUnavailable("Le service IA n'a pas renvoyé de réponse.")
    return text.strip()


@app.get("/")
def index():
    return send_from_directory(app.root_path, "index.html")


ADULT_CODE = os.getenv("ADULT_CODE", "1234")
recovery_lock = Lock()
recovery_last_sent = 0.0


@app.post("/api/adult/login")
def adult_login():
    data = request.get_json(silent=True) or {}
    code = data.get("code", "") if isinstance(data, dict) else ""
    if not isinstance(code, str) or not secrets.compare_digest(code.encode(), ADULT_CODE.encode()):
        return jsonify(error="Code incorrect"), 401
    return jsonify(ok=True)


@app.post("/api/adult/recover")
def recover_adult_code():
    global recovery_last_sent
    data = request.get_json(silent=True) or {}
    email = data.get("email", "") if isinstance(data, dict) else ""
    if not isinstance(email, str) or len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return jsonify(error="Saisis une adresse email valide."), 400
    recipient = os.getenv("ADULT_RECOVERY_EMAIL", "").strip()
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    if not all((recipient, host, sender)):
        return jsonify(error="La récupération par email n'est pas encore configurée. Contacte le responsable de l'application."), 503
    message = "Si cette adresse correspond à l'adresse adulte enregistrée, un email contenant le code lui sera envoyé."
    # Ne jamais envoyer le code à une adresse fournie librement par le navigateur.
    if email.strip().casefold() != recipient.casefold():
        return jsonify(message=message)
    with recovery_lock:
        now = time.monotonic()
        if recovery_last_sent and now - recovery_last_sent < 60:
            return jsonify(message=message)
        recovery_last_sent = now
    mail = EmailMessage()
    mail["Subject"] = "Nour Classe — récupération du code adulte"
    mail["From"] = sender
    mail["To"] = recipient
    mail.set_content(f"Bonjour,\n\nVotre code adulte Nour Classe est : {ADULT_CODE}\n\nSi vous n'avez pas demandé cet email, vous pouvez l'ignorer.\n")
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        use_ssl = os.getenv("SMTP_SSL", "false").lower() == "true"
        smtp_class = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        options = {"context": ssl.create_default_context()} if use_ssl else {}
        with smtp_class(host, port, timeout=15, **options) as smtp:
            if not use_ssl:
                smtp.starttls(context=ssl.create_default_context())
            username = os.getenv("SMTP_USERNAME", "")
            if username:
                smtp.login(username, os.getenv("SMTP_PASSWORD", ""))
            smtp.send_message(mail)
    except (OSError, smtplib.SMTPException, ValueError):
        app.logger.error("Échec de l'envoi de l'email de récupération adulte.")
        return jsonify(error="Envoi impossible pour le moment. Réessaie plus tard ou contacte le responsable."), 503
    return jsonify(message=message)


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("prompt"), str) or not data["prompt"].strip():
        return jsonify(error="Écris une question pour Minou."), 400
    prompt = data["prompt"][:12000]
    try:
        text = ask(prompt)
    except AIUnavailable as exc:
        return jsonify(error=str(exc)), exc.status
    return jsonify(text=text)


@app.get("/api/tts")
def tts():
    from gtts import gTTS

    text = request.args.get("text", "")[:1200]
    lang = "ar" if request.args.get("lang", "fr").startswith("ar") else "fr"
    buf = io.BytesIO()
    gTTS(text=text, lang=lang).write_to_fp(buf)
    buf.seek(0)
    return send_file(buf, mimetype="audio/mpeg")


def extract_text(f):
    name = (f.filename or "").lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader

        return "\n".join(p.extract_text() or "" for p in PdfReader(f).pages)
    if name.endswith(".docx"):
        import docx

        return "\n".join(p.text for p in docx.Document(f).paragraphs)
    if name.endswith(".pptx"):
        from pptx import Presentation

        return "\n".join(
            sh.text_frame.text
            for sl in Presentation(f).slides
            for sh in sl.shapes
            if sh.has_text_frame
        )
    return None


IMPORT_PROMPT = """Tu adaptes un cours pour des enfants de maternelle (3 a 6 ans), dont certains
sont dyslexiques, malvoyants ou sourds. Langue du cours : {lang}. Reste dans cette langue.
Reponds UNIQUEMENT avec un JSON valide :
{{"resume": "1 phrase tres simple",
  "slides": [{{"e": "2 ou 3 emojis qui illustrent", "t": "1 ou 2 phrases tres courtes et simples",
              "d": "description ecrite de l'illustration : objets, actions, positions"}}]}}
Maximum 6 diapositives. Ne rien inventer qui ne soit pas dans le cours.

COURS :
{text}"""


def naive_slides(text):
    parts = [s.strip() for s in re.split(r"(?<=[.!?\u061f])\s+|\n+", text) if len(s.strip()) > 2]
    chunks = [" ".join(parts[i:i + 2]) for i in range(0, min(len(parts), 12), 2)] or [text[:200]]
    return [{"e": "\U0001F4C4", "t": c, "d": "Illustration du cours : description a ajouter par un adulte."} for c in chunks]


@app.post("/api/import")
def import_course():
    f = request.files.get("file")
    lang = request.form.get("lang", "fr")
    if not f:
        return jsonify(error="Fichier manquant"), 400
    try:
        text = extract_text(f)
    except Exception as e:
        app.logger.warning("Import: %s", e)
        return jsonify(error="Fichier illisible ou corrompu"), 422
    if text is None:
        return jsonify(error="Format non pris en charge (PDF, DOCX ou PPTX)"), 415
    if len(text.strip()) < 20:
        return jsonify(error="Document illisible (scanne ?) : aucun texte trouve"), 422

    data = None
    if client or LLM_KEY:
        try:
            raw = ask(IMPORT_PROMPT.format(lang="arabe" if lang == "ar" else "francais", text=text[:8000]), 1500)
            data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        except Exception as e:
            app.logger.warning("Adaptation IA impossible: %s", e)
    if data and data.get("slides"):
        slides = [
            {"e": s.get("e", "\U0001F4C4"), "t": s.get("t", ""), "d": s.get("d", "")}
            for s in data["slides"][:8]
        ]
        resume = data.get("resume", "")
    else:
        slides, resume = naive_slides(text), "Resume non genere (cle API absente) : a relire."
    title = os.path.splitext(f.filename)[0]
    return jsonify(l=lang, ti=title, r=resume, sl=slides)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=True)
