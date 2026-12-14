"""Stockage simple en JSON (un fichier par cours). À remplacer par une base de données
(SQLite/PostgreSQL) en production.

Politique de conservation : les cours sont supprimables via DELETE /courses/{id}.
Aucune donnée personnelle d'enfant n'est demandée ; ne stockez que le contenu pédagogique.
"""
from __future__ import annotations

import json
import threading
import uuid
from typing import Any, Optional

from backend.config import settings

_lock = threading.Lock()


def _path(course_id: str):
    return settings.data_dir / f"{course_id}.json"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def save_course(course: dict[str, Any]) -> None:
    with _lock:
        _path(course["course_id"]).write_text(json.dumps(course, ensure_ascii=False), encoding="utf-8")


def get_course(course_id: str) -> Optional[dict[str, Any]]:
    # L'identifiant est alphanumérique : empêche toute traversée de répertoire.
    if not course_id.isalnum():
        return None
    p = _path(course_id)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def list_courses() -> list[dict[str, Any]]:
    out = []
    for p in sorted(settings.data_dir.glob("*.json")):
        c = json.loads(p.read_text(encoding="utf-8"))
        out.append({k: c.get(k) for k in ("course_id", "title", "status", "needs_ocr")})
    return out


def delete_course(course_id: str) -> bool:
    if not course_id.isalnum():
        return False
    p = _path(course_id)
    if p.exists():
        p.unlink()
        return True
    return False
