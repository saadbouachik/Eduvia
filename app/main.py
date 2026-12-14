"""API FastAPI : relie Flutter, IA, documents et audio.

Lancement (depuis backend/) :  uvicorn app.main:app --reload
Documentation OpenAPI :        http://localhost:8000/docs
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

# Permet d'importer llm_service, audio_service et schemas situés à la racine de backend/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import audio_service  # noqa: E402
from backend import llm_service  # noqa: E402
from app import storage  # noqa: E402
from backend.config import settings  # noqa: E402
from app.extraction import ALLOWED_EXTENSIONS, ExtractionError, extract_text  # noqa: E402
from backend.schemas import ChatMode, ChatTurn, Command, Language, Lesson  # noqa: E402

app = FastAPI(title="Assistant IA pour l'accessibilité des cours", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def require_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if settings.app_api_key and x_api_key != settings.app_api_key:
        raise HTTPException(401, "Clé d'accès invalide.")


# ------------------------------------------------------------ modèles
class CourseCreated(BaseModel):
    course_id: str
    status: str  # "ready" | "needs_ocr"
    title: str
    extracted_text: str
    needs_ocr: bool = False


class AdaptRequest(BaseModel):
    language: Language = "fr"
    age: int = Field(default=6, ge=3, le=12)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    mode: ChatMode = "general"
    language: Language = "fr"
    course_id: Optional[str] = None
    history: list[ChatTurn] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    mode: ChatMode
    language: Language


class TranscribeResponse(BaseModel):
    text: str
    status: str  # ok | empty | unavailable


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=3000)
    language: Language = "fr"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class CommandRequest(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    screen: Optional[str] = None


def _http_from_llm(e: llm_service.LLMError) -> HTTPException:
    code = e.status if e.status in (401, 429, 503, 504) else 502
    return HTTPException(code, str(e))


def _course_or_404(course_id: str) -> dict:
    c = storage.get_course(course_id)
    if c is None:
        raise HTTPException(404, "Cours introuvable.")
    return c


# ------------------------------------------------------------ endpoints
@app.get("/health")
def health():
    return {"status": "ok", "mocks": settings.use_mocks}


@app.post("/courses", response_model=CourseCreated, dependencies=[Depends(require_key)])
async def create_course(file: UploadFile = File(...), title: Optional[str] = Form(default=None)):
    name = file.filename or "document"
    ext = "." + name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Format non pris en charge (PDF, DOCX ou PPTX uniquement).")
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"Fichier trop volumineux (maximum {settings.max_upload_bytes // (1024 * 1024)} Mo).")
    if not data:
        raise HTTPException(400, "Fichier vide.")
    try:
        text, needs_ocr = extract_text(name, data)
    except ExtractionError as e:
        raise HTTPException(422, str(e))
    course = {
        "course_id": storage.new_id(),
        "title": (title or name.rsplit(".", 1)[0])[:120],
        "status": "needs_ocr" if needs_ocr else "ready",
        "needs_ocr": needs_ocr,
        "extracted_text": text,
        "lessons": {},
    }
    storage.save_course(course)
    return CourseCreated(**{k: course[k] for k in CourseCreated.model_fields})


@app.get("/courses", dependencies=[Depends(require_key)])
def list_courses():
    return storage.list_courses()


@app.get("/courses/{course_id}", dependencies=[Depends(require_key)])
def get_course(course_id: str):
    return _course_or_404(course_id)


@app.delete("/courses/{course_id}", dependencies=[Depends(require_key)])
def delete_course(course_id: str):
    if not storage.delete_course(course_id):
        raise HTTPException(404, "Cours introuvable.")
    return {"deleted": True}


@app.post("/courses/{course_id}/adapt", response_model=Lesson, dependencies=[Depends(require_key)])
def adapt(course_id: str, req: AdaptRequest):
    course = _course_or_404(course_id)
    if course.get("needs_ocr") or not course.get("extracted_text", "").strip():
        raise HTTPException(422, "Ce document est scanné : il faut d'abord un OCR pour en extraire le texte.")
    key = f"{req.language}-{req.age}"
    cached = course.get("lessons", {}).get(key)
    if cached:
        return Lesson.model_validate(cached)
    try:
        lesson = llm_service.adapt_course(course["extracted_text"], req.language, req.age)
    except llm_service.LLMError as e:
        raise _http_from_llm(e)
    course.setdefault("lessons", {})[key] = lesson.model_dump()
    storage.save_course(course)
    return lesson


@app.post("/chat", response_model=ChatResponse, dependencies=[Depends(require_key)])
def chat(req: ChatRequest):
    try:
        if req.mode == "course":
            if not req.course_id:
                raise HTTPException(422, "course_id est obligatoire en mode « course ».")
            course = _course_or_404(req.course_id)
            answer = llm_service.answer_course(req.question, course["extracted_text"], req.language)
        else:
            answer = llm_service.answer_general(req.question, req.language, req.history)
    except llm_service.LLMError as e:
        raise _http_from_llm(e)
    return ChatResponse(answer=answer, mode=req.mode, language=req.language)


@app.post("/voice/transcribe", response_model=TranscribeResponse, dependencies=[Depends(require_key)])
async def voice_transcribe(audio: UploadFile = File(...), language: Language = Form(default="fr")):
    data = await audio.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, "Fichier audio trop volumineux.")
    text, status = audio_service.transcribe(data, language)
    return TranscribeResponse(text=text, status=status)


@app.post("/voice/synthesize", dependencies=[Depends(require_key)])
def voice_synthesize(req: SynthesizeRequest):
    try:
        audio, mime = audio_service.synthesize(req.text, req.language, req.speed)
    except audio_service.AudioError as e:
        raise HTTPException(503, str(e))
    return Response(content=audio, media_type=mime)


@app.post("/commands", response_model=Command, dependencies=[Depends(require_key)])
def commands(req: CommandRequest):
    # 1) règles déterministes (faible latence) ; 2) LLM pour les cas ambigus ;
    # 3) dans tous les cas, validation par liste blanche : jamais de texte libre exécuté.
    action = audio_service.match_command(req.text)
    if action:
        return llm_service.validate_command(action)
    try:
        return llm_service.interpret_intent(req.text, {"screen": req.screen})
    except llm_service.LLMError:
        return Command(intent="unknown")
