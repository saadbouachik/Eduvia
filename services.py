"""Services IA et audio.

Pour l'instant : versions SIMULEES (mocks). Quand les collègues livrent
llm_service.py (Personne 1) et audio_service.py (Personne 4), il suffira de
passer USE_MOCKS à False : le reste du backend ne change pas.
"""
import io
import math
import struct
import wave

USE_MOCKS = True

# Mots reconnus par le faux "interpréteur d'intentions".
# L'ordre compte : le premier mot trouvé gagne.
KEYWORDS = {
    "bibliothèque": "open_library",
    "bibliotheque": "open_library",
    "accueil": "go_home",
    "pause": "pause_audio",
    "reprend": "resume_audio",
    "arrête": "stop_audio",
    "arrete": "stop_audio",
    "stop": "stop_audio",
    "plus fort": "volume_up",
    "moins fort": "volume_down",
    "suivant": "next",
    "lecture": "start_audio",
    "lire": "start_audio",
}


def _beep_wav() -> bytes:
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


class MockLLM:
    """Faux module d'IA (même fonctions que celui de la Personne 1)."""

    def adapt_course(self, text, language, age):
        lines = [line for line in text.splitlines() if line.strip()]
        return {
            "title": lines[0][:60] if lines else "Cours",
            "sections": [
                {
                    "heading": "Résumé simulé",
                    "explanation": text[:200],
                    "examples": ["Exemple simulé 1", "Exemple simulé 2"],
                    "activities": ["Activité simulée"],
                }
            ],
        }

    def answer_course(self, question, context, language):
        return {
            "answer": f"[Simulé] Réponse à « {question} » d'après le cours ({len(context)} caractères lus).",
            "uncertain": False,
        }

    def answer_general(self, question, language, history):
        return {"answer": f"[Simulé] Réponse générale à : {question}", "uncertain": False}

    def interpret_intent(self, utterance, context):
        text = utterance.lower()
        for word, action in KEYWORDS.items():
            if word in text:
                return {"intent": "navigate", "action": action}
        return {"intent": "unknown", "action": None}


class MockAudio:
    """Faux module audio (même fonctions que celui de la Personne 4)."""

    def synthesize(self, text, language):
        return _beep_wav(), "audio/wav"  # un bip, pour pouvoir tester la lecture

    def transcribe(self, audio_bytes, language):
        return "ouvre la bibliothèque"


def get_llm():
    if USE_MOCKS:
        return MockLLM()
    import llm_service  # fichier de la Personne 1
    return llm_service


def get_audio():
    if USE_MOCKS:
        return MockAudio()
    import audio_service  # fichier de la Personne 4
    return audio_service