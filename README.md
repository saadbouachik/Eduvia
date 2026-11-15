# Backend - Assistant IA pour l'accessibilité des cours

API FastAPI : import de documents (PDF, Word, PowerPoint), bibliothèque de cours,
adaptation, chat, voix et commandes.

## Lancer le serveur en local

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn main:app --reload

Documentation interactive : http://localhost:8000/docs

## Fichiers

- main.py : les endpoints de l'API
- extraction.py : lecture des PDF, Word et PowerPoint
- services.py : services IA et audio (simulés tant que USE_MOCKS = True)

## Brancher les vrais modules

Placer llm_service.py (IA) et audio_service.py (audio) à côté de main.py,
puis mettre USE_MOCKS = False dans services.py.