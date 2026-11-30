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

## Configuration (.env)

Copier .env.example vers .env (ce fichier n'est jamais envoyé sur GitHub).

- USE_MOCK_LLM=true : réponses IA simulées ; false : module llm_service.py (clé LLM_API_KEY requise)
- USE_MOCK_AUDIO=true : bip simulé ; false : audio_service.py (edge-tts, internet requis)
- Après toute modification de .env, relancer le serveur.
## Interface web

Lancer `python app.py` (ou `uvicorn main:app --reload`), puis ouvrir
http://localhost:8000 dans le navigateur. Le frontend `index.html` est servi
par FastAPI : ne pas ouvrir directement le fichier HTML.

L'interface appelle `/courses` puis `/courses/{id}/adapt` pour importer un
cours, `/chat` pour les questions et `/voice/synthesize` pour la voix lorsque
le navigateur ne dispose pas de la langue choisie. Les cours importés gardent
leur identifiant backend ; leur suppression dans l'interface supprime aussi
le document backend. Les modifications pédagogiques et profils enfants restent
dans le stockage local du navigateur. Le chat utilise le contexte du cours
importé lorsque son lecteur est ouvert.

Les modes simulés du backend restent disponibles pour les essais sans clé API.

## Accès adulte et récupération du code

Dans `.env`, renseigner `ADULT_CODE` avec le code à quatre chiffres choisi
par le responsable. Le serveur vérifie le code saisi dans l'interface.

Pour activer « Code oublié ? », renseigner `ADULT_RECOVERY_EMAIL`,
`SMTP_HOST` et `SMTP_FROM`. Utiliser le port 587 avec STARTTLS, ou le
port 465 avec `SMTP_SSL=true`. Si le serveur SMTP demande une
authentification, renseigner `SMTP_USERNAME` et `SMTP_PASSWORD`.
Relancer FastAPI après la configuration. Le code est envoyé uniquement
à l'adresse enregistrée dans `ADULT_RECOVERY_EMAIL`.

## Activer le service LLM depuis le front-end

Dans `.env`, renseigner `USE_MOCK_LLM=false`, `LLM_BASE_URL`,
`LLM_API_KEY` et `LLM_MODEL` (identifiant du modele chez le fournisseur).
Le fichier `.env.example` donne les variables attendues.
`USE_MOCK_LLM` est prioritaire sur l ancien interrupteur `USE_MOCKS`.
La cle reste sur le serveur et ne doit jamais etre ajoutee au HTML.

Lancer `.venv\Scripts\python.exe app.py`, puis ouvrir http://localhost:8000.
Le chat transmet les 20 derniers messages au backend ; le module LLM utilise
les 6 derniers pour construire son contexte. Dans un cours importe ouvert,
les questions utilisent le texte de ce cours.

## Navigation avec Minou

Les commandes du chat ouvrent les pages et les cours du navigateur :
? Ouvre le cours Les couleurs ?, ? Ouvre le cours sur les animaux ?,
? Ouvre mes cours ?, ? Va aux reglages ?, ? Retour a l accueil ?,
? Cours suivant ?, ? Cours precedent ?, ? Retour ?.
En cas de plusieurs correspondances, saisir le titre exact propose par Minou.
Les questions ordinaires continuent a etre envoyees au LLM.
Les commandes vocales d ouverture utilisent le meme mecanisme.

## Version Flask

La version Flask est disponible dans [flask_app](flask_app/README.md).
