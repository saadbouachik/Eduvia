"""Schémas partagés (contrats JSON) entre LLM, backend et Flutter."""
import re
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

Language = Literal["fr", "ar"]
LessonLanguage = Literal["fr", "ar", "ary"]
ChatMode = Literal["course", "general"]

# Liste blanche des actions que Flutter peut exécuter.
ALLOWED_ACTIONS = {
    "navigate": ["open_library", "go_home", "open_settings", "open_chat", "open_reader"],
    "audio": ["play_audio", "pause_audio", "resume_audio", "stop_audio", "next_section"],
}


def all_allowed_actions() -> set[str]:
    return {a for actions in ALLOWED_ACTIONS.values() for a in actions}


def intent_for_action(action: str) -> Optional[str]:
    for intent, actions in ALLOWED_ACTIONS.items():
        if action in actions:
            return intent
    return None


class Section(BaseModel):
    heading: str
    explanation: str
    examples: list[str] = Field(default_factory=list)
    activities: list[str] = Field(default_factory=list)
    image_descriptions: list[str] = Field(default_factory=list)
    image_query: str = ""  # mot choisi dans la bibliothèque d'images validées ("" si notion abstraite)
    image_alt: str = ""  # texte alternatif de l'image, dans la langue de la leçon

    @field_validator("image_query", mode="before")
    @classmethod
    def _clean_query(cls, v):
        if not isinstance(v, str):
            return ""
        return " ".join(re.sub(r"[^\w \-]|_", " ", v).split())[:40]  # lettres Unicode : accents et arabe conservés

    @field_validator("image_alt", mode="before")
    @classmethod
    def _clean_alt(cls, v):
        return v.strip()[:120] if isinstance(v, str) else ""


class Lesson(BaseModel):
    title: str
    language: LessonLanguage
    age_group: str = "6-8"
    sections: list[Section]


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class Command(BaseModel):
    intent: Literal["navigate", "audio", "unknown"]
    action: Optional[str] = None


class Summary(BaseModel):
    title: str
    language: LessonLanguage
    summary: str
    key_points: list[str] = Field(default_factory=list)
