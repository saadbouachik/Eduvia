"""Module audio : synthèse vocale (TTS), transcription (STT) et commandes vocales simples.

- synthesize(text, language) -> (bytes, mime). Utilise edge-tts si installé et si
  USE_MOCKS=false ; sinon génère un WAV de silence (utile pour tester Flutter).
- transcribe(audio, language) -> (texte, statut), via une API de transcription.
- match_command(text) : règles déterministes à faible latence (fr, ar, darija).
"""
from __future__ import annotations

import asyncio
import base64
import os
import io
import re
import wave
from typing import Optional
from urllib.parse import urlsplit

import httpx

from backend.config import settings

VOICES = {"fr": "fr-FR-DeniseNeural", "ar": "ar-SA-ZariyahNeural",
          "ary": "ar-MA-MounaNeural"}
MAX_TTS_CHARS = 3000


class AudioError(Exception):
    pass


# ------------------------------------------------------------------- TTS
def _silent_wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


def _speed_to_rate(speed: float) -> str:
    pct = int(round((max(0.5, min(speed, 2.0)) - 1.0) * 100))
    return f"{pct:+d}%"


async def _edge_tts(text: str, voice: str, rate: str) -> bytes:
    import edge_tts  # import tardif : dépendance optionnelle

    communicate = edge_tts.Communicate(text, voice, rate=rate)
    chunks = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.extend(chunk["data"])
    return bytes(chunks)


def synthesize(text: str, language: str = "fr", speed: float = 1.0) -> tuple[bytes, str]:
    """Retourne (audio, type MIME)."""
    text = text.strip()
    if not text:
        raise AudioError("Aucun texte à lire.")
    text = text[:MAX_TTS_CHARS]
    if settings.use_mocks:
        return _silent_wav(), "audio/wav"
    try:
        audio = asyncio.run(_edge_tts(text, VOICES.get(language, VOICES["fr"]), _speed_to_rate(speed)))
    except ImportError as e:
        raise AudioError("edge-tts n'est pas installé.") from e
    except Exception as e:  # réseau, quota, service indisponible
        raise AudioError("La synthèse vocale est momentanément indisponible.") from e
    if not audio:
        raise AudioError("La synthèse vocale n'a produit aucun son.")
    return audio, "audio/mpeg"


# ------------------------------------------------------------------- STT
def cloudflare_transcribe(audio: bytes, language: str) -> tuple[str, str]:
    account = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not re.fullmatch("[a-fA-F0-9]{32}", account) or not token:
        return "", "unavailable"
    payload = {"audio": base64.b64encode(audio).decode("ascii"), "vad_filter": True}
    if language != "auto":
        payload["language"] = language
    try:
        response = httpx.post(
            f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/openai/whisper-large-v3-turbo",
            headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=45,
        )
        if response.status_code in (401, 403):
            raise AudioError("Accès à Cloudflare Whisper refusé. Vérifie le jeton Workers AI.")
        if response.status_code == 429:
            raise AudioError("Limite de transcription atteinte. Réessaie plus tard.")
        response.raise_for_status()
        text = response.json()["result"]["text"]
        from backend.operations import count_whisper
        count_whisper()
        if not isinstance(text, str):
            raise ValueError()
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        raise AudioError("Cloudflare Whisper ne peut pas transcrire cet enregistrement.") from error
    return text.strip(), "ok" if text.strip() else "empty"


def transcribe(audio: bytes, language: str = "fr", filename: str = "audio.webm") -> tuple[str, str]:
    """Retourne (transcription, statut) pour un enregistrement audio."""
    if not audio:
        return "", "empty"
    if settings.use_mocks:
        return "", "empty"
    if settings.stt_provider == "cloudflare":
        return cloudflare_transcribe(audio, language)
    base_url = settings.stt_base_url
    groq_url = "https://api.groq.com/openai/v1"
    key = settings.stt_api_key
    if not key and base_url == groq_url and urlsplit(settings.llm_base_url).hostname == "api.groq.com":
        key = settings.llm_api_key
    model = settings.stt_model or ("whisper-large-v3" if base_url == groq_url else "")
    if settings.stt_provider != "api" or not model or (base_url == groq_url and not key):
        return "", "unavailable"
    form = {"model": model}
    if language != "auto":
        form["language"] = language
    elif "whisper" in model.lower():
        form["prompt"] = "Français, العربية الفصحى، الدارجة المغربية. Bonjour, ما هو الدرس؟ شنو هو الدرس؟"
    try:
        response = httpx.post(
            f"{base_url}/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            data=form,
            files={"file": (filename, audio)},
            timeout=45,
        )
        response.raise_for_status()
        data = response.json()
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str):
            raise ValueError("Invalid transcription response")
    except (httpx.HTTPError, ValueError) as error:
        raise AudioError("Le service de transcription est momentanément indisponible.") from error
    text = text.strip()
    return text, "ok" if text else "empty"


# -------------------------------------------------- commandes déterministes
# Chaque action -> mots-clés (fr, ar standard, darija translittérée/arabe).
_COMMAND_KEYWORDS: dict[str, list[str]] = {
    "pause_audio": ["pause", "arrête la lecture", "stop pause", "توقف مؤقتا", "وقف", "وقّف"],
    "resume_audio": ["reprends", "reprise", "continue", "continuer", "استمر", "كمل", "كمّل"],
    "stop_audio": ["arrête", "stop", "أوقف", "سالي", "ساليه"],
    "play_audio": ["lis", "lire", "lecture", "joue", "écouter", "اقرأ", "شغل", "شغّل"],
    "next_section": ["suivant", "section suivante", "التالي", "اللي بعد", "الجاية"],
    "go_home": ["accueil", "maison", "الرئيسية", "الصفحة الرئيسية", "الدار"],
    "open_library": ["bibliothèque", "mes cours", "المكتبة", "الكتب", "الدروس"],
    "open_settings": ["paramètres", "réglages", "الإعدادات", "الاعدادات"],
    "open_chat": ["question", "discuter", "chat", "سؤال", "اسأل", "محادثة"],
}
# Ordre : les expressions plus spécifiques d'abord.
_ORDER = [
    "resume_audio", "pause_audio", "next_section", "open_library", "open_settings",
    "open_chat", "go_home", "play_audio", "stop_audio",
]


def _norm(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[ً-ٰٟ]", "", text)  # retire les diacritiques arabes
    return re.sub(r"[^\w\s]", " ", text)


def match_command(text: str) -> Optional[str]:
    """Retourne une action de la liste blanche, ou None si ambigu (-> LLM)."""
    t = _norm(text)
    if not t:
        return None
    for action in _ORDER:
        for kw in _COMMAND_KEYWORDS[action]:
            k = _norm(kw)
            if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", t):
                return action
    return None
