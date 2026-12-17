"""Services IA et audio.

USE_MOCK_LLM=true   : faux service IA ; false : llm_service.py (collègue IA) via RealLLM
USE_MOCK_AUDIO=true : faux service audio ; false : audio_service.py (collègue) via RealAudio

RealLLM et RealAudio traduisent entre les modules des collègues (objets Pydantic, tuples,
erreurs propres) et le backend (dictionnaires, erreurs de errors.py).
"""
import io
import logging
import math
import os
from pathlib import Path
import struct
import wave

from dotenv import load_dotenv

from backend.errors import AIUnavailableError, InvalidServiceResponseError, RateLimitedError, ServiceUnavailableError
from backend.schemas import intent_for_action

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH)

USE_MOCK_LLM = os.getenv("USE_MOCK_LLM", "true").lower() == "true"
USE_MOCK_AUDIO = os.getenv("USE_MOCK_AUDIO", "true").lower() == "true"

# Mots reconnus par les faux services. Les actions sont celles de schemas.py.
# L'ordre compte : le premier mot trouvé gagne.
KEYWORDS = {
    "bibliothèque": "open_library",
    "bibliotheque": "open_library",
    "accueil": "go_home",
    "paramètres": "open_settings",
    "parametres": "open_settings",
    "pause": "pause_audio",
    "reprend": "resume_audio",
    "arrête": "stop_audio",
    "arrete": "stop_audio",
    "stop": "stop_audio",
    "suivant": "next_section",
    "lecture": "play_audio",
    "lire": "play_audio",
    "question": "open_chat",
}


def _keyword_action(text):
    text = (text or "").lower()
    for word, action in KEYWORDS.items():
        if word in text:
            return action
    return None


def _beep_wav():
    """Fabrique un petit son (bip de 0,5 seconde) au format WAV."""
    rate = 16000
    frames = b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
        for i in range(rate // 2)
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(frames)
    return buffer.getvalue()


# ---------------------------------------------------------------- faux services
class MockLLM:
    """Faux module d'IA. Même forme de réponses que le vrai (voir schemas.py)."""

    def generate_title_svg(self, title):
        return []

    def adapt_course(self, text, language, age):
        lines = [line for line in text.splitlines() if line.strip()]
        return {
            "title": lines[0][:60] if lines else "Cours",
            "language": language,
            "age_group": str(age),
            "sections": [
                {
                    "heading": "Résumé simulé",
                    "explanation": text[:200],
                    "examples": ["Exemple simulé 1", "Exemple simulé 2"],
                    "activities": ["Activité simulée"],
                    "image_descriptions": [],
                    "image_query": "",
                    "image_alt": "",
                }
            ],
        }

    def answer_auto(self, question, context, history, style=""):
        from backend.llm_service import mock_chat
        return mock_chat(question, context, history)

    def answer_course(self, question, context, language, style=""):
        return {
            "answer": f"[Simulé] Réponse à « {question} » d'après le cours ({len(context)} caractères lus).",
            "uncertain": False,
        }

    def answer_general(self, question, language, history, style=""):
        return {
            "answer": f"[Simulé] Réponse générale à : {question} (historique : {len(history)} messages)",
            "uncertain": False,
        }

    def interpret_intent(self, utterance, context):
        action = _keyword_action(utterance)
        if action:
            return {"intent": intent_for_action(action), "action": action}
        return {"intent": "unknown", "action": None}


class MockAudio:
    """Faux module audio."""

    def synthesize(self, text, language, speed=1.0):
        return _beep_wav(), "audio/wav"  # un bip, pour pouvoir tester la lecture

    def transcribe(self, audio_bytes, language, filename="audio.webm"):
        return ""

    def match_command(self, text):
        return _keyword_action(text)


# ------------------------------------------------------------------ vrais services
class RealLLM:
    """Adaptateur autour de llm_service.py (objets Pydantic et texte brut)."""

    def __init__(self):
        from backend import llm_service  # le module de la personne IA
        self.module = llm_service

    def _call(self, function, *args):
        try:
            return function(*args)
        except self.module.LLMError as error:
            logging.error("Erreur du module IA (code %s) : %s", error.status, error)
            if error.status == 429:
                raise RateLimitedError(str(error))
            if error.status == 502:
                raise InvalidServiceResponseError(str(error))
            raise AIUnavailableError(str(error)) from error

    def generate_title_svg(self, title):
        return self._call(self.module.generate_title_svg, title)

    def adapt_course(self, text, language, age):
        lesson = self._call(self.module.adapt_course, text, language, age)
        return lesson.model_dump(mode="json")

    def answer_auto(self, question, context, history, style=""):
        return self._call(self.module.answer_auto, question, context, history, style)

    def answer_course(self, question, context, language, style=""):
        answer = self._call(self.module.answer_course, question, context, language, style)
        # Quand l'information n'est pas dans le cours, le module répond par une phrase fixe
        uncertain = any(phrase in answer for phrase in self.module.NOT_IN_COURSE.values())
        return {"answer": answer, "uncertain": uncertain}

    def answer_general(self, question, language, history, style=""):
        turns = [
            item if isinstance(item, self.module.ChatTurn) else
            self.module.ChatTurn(role=item["role"], text=item.get("content") or item.get("text", ""))
            for item in history
        ]
        answer = self._call(self.module.answer_general, question, language, turns, style)
        return {"answer": answer, "uncertain": False}

    def interpret_intent(self, utterance, context):
        command = self._call(self.module.interpret_intent, utterance, context)
        return command.model_dump(mode="json")


class RealAudio:
    """Adaptateur autour de audio_service.py (tuples et AudioError)."""

    def __init__(self):
        from backend import audio_service  # le module audio
        self.module = audio_service

    def synthesize(self, text, language, speed=1.0):
        try:
            return self.module.synthesize(text, language, speed)
        except self.module.AudioError as error:
            logging.error("Erreur de synthèse vocale : %s", error)
            raise ServiceUnavailableError(str(error))

    def transcribe(self, audio_bytes, language, filename="audio.webm"):
        try:
            text, status = self.module.transcribe(audio_bytes, language, filename)
        except self.module.AudioError as error:
            raise ServiceUnavailableError(str(error)) from error
        if status == "unavailable":
            raise ServiceUnavailableError("Aucun moteur de transcription n'est configuré.")
        return text

    def match_command(self, text):
        return self.module.match_command(text)


def get_llm():
    # Relire les paramètres locaux : uvicorn ne surveille pas les fichiers .env.
    # Le module LLM lit les mêmes variables via settings à chaque appel.
    load_dotenv(ENV_PATH, override=True)
    from backend.config import settings
    return MockLLM() if settings.use_mocks else RealLLM()


def get_audio():
    return MockAudio() if USE_MOCK_AUDIO else RealAudio()
