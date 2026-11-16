"""Nour Classe - serveur Flask.

Sert l'interface (static/index.html) et fournit :
  /api/chat    -> assistant Minou (Claude) ; repli sur des reponses simples sans cle API
  /api/tts     -> voix francaise / arabe (gTTS), utile si l'appareil n'a pas de voix arabe
  /api/import  -> extraction du texte d'un PDF / DOCX / PPTX et adaptation en diapositives
"""
import io
import json
import os
import re

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_file, send_from_directory

load_dotenv()
app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 Mo

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
client = None
if os.getenv("ANTHROPIC_API_KEY"):
    import anthropic

    client = anthropic.Anthropic()


def ask(prompt: str, max_tokens: int = 400):
    """Envoie un prompt a Claude. Renvoie None si aucune cle API n'est configuree."""
    if not client:
        return None
    r = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in r.content if b.type == "text").strip()


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.post("/api/chat")
def chat():
    prompt = (request.get_json(force=True, silent=True) or {}).get("prompt", "")[:6000]
    try:
        text = ask(prompt)
    except Exception as e:  # reseau, quota, cle invalide...
        app.logger.error("Chat: %s", e)
        text = None
    if not text:
        return jsonify(error="IA indisponible"), 503  # l'interface passe alors en mode simple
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
    if client:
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
