"""Extraction de texte depuis PDF, DOCX et PPTX."""
from __future__ import annotations

import io

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx"}
MIN_CHARS_PER_PAGE = 20  # en dessous : document probablement scanné


class ExtractionError(Exception):
    pass


def extract_text(filename: str, data: bytes) -> tuple[str, bool]:
    """Retourne (texte, needs_ocr)."""
    ext = "." + filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    try:
        if ext == ".pdf":
            return _pdf(data)
        if ext == ".docx":
            return _docx(data), False
        if ext == ".pptx":
            return _pptx(data), False
    except ExtractionError:
        raise
    except Exception as e:
        raise ExtractionError("Le document est illisible ou corrompu.") from e
    raise ExtractionError("Format non pris en charge (PDF, DOCX ou PPTX uniquement).")


def _pdf(data: bytes) -> tuple[str, bool]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = [(p.extract_text() or "").strip() for p in reader.pages]
    text = "\n\n".join(t for t in pages if t)
    needs_ocr = len(pages) > 0 and len(text) < MIN_CHARS_PER_PAGE * len(pages)
    return text, needs_ocr


def _docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def _pptx(data: bytes) -> str:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    parts: list[str] = []
    for i, slide in enumerate(prs.slides, 1):
        texts = [
            shape.text_frame.text.strip()
            for shape in slide.shapes
            if shape.has_text_frame and shape.text_frame.text.strip()
        ]
        if texts:
            parts.append(f"Diapositive {i}\n" + "\n".join(texts))
    return "\n\n".join(parts)
