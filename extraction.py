"""Extraction du texte des documents (PDF, Word, PowerPoint)."""
import io

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pypdf import PdfReader

# Début d'un vrai fichier de chaque type (docx et pptx sont des fichiers zip)
SIGNATURES = {".pdf": b"%PDF", ".docx": b"PK", ".pptx": b"PK"}


def extract_pdf(data: bytes) -> list[str]:
    """Retourne une liste : un texte par page."""
    reader = PdfReader(io.BytesIO(data))
    return [(page.extract_text() or "").strip() for page in reader.pages]


def extract_docx(data: bytes) -> list[str]:
    """Retourne une liste d'un seul texte (Word n'a pas de pages fixes)."""
    doc = Document(io.BytesIO(data))
    lines = []
    # On parcourt le document dans l'ordre : paragraphes et tableaux mélangés
    for element in doc.element.body.iterchildren():
        if element.tag.endswith("}p"):
            text = Paragraph(element, doc).text.strip()
            if text:
                lines.append(text)
        elif element.tag.endswith("}tbl"):
            for row in Table(element, doc).rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
    return ["\n".join(lines)]


def extract_pptx(data: bytes) -> list[str]:
    """Retourne une liste : un texte par diapositive."""
    presentation = Presentation(io.BytesIO(data))
    slides = []
    for slide in presentation.slides:
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text.strip())
            elif shape.has_table:
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
        slides.append("\n".join(parts))
    return slides


EXTRACTORS = {".pdf": extract_pdf, ".docx": extract_docx, ".pptx": extract_pptx}