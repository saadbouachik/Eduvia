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
- USE_MOCK_AUDIO=true : bip simulé, sans transcription vocale ; false : audio_service.py (voix/transcription réelles, fournisseur STT requis)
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

Pour activer « Code oublié ? » avec Gmail, activer la validation en deux
étapes sur le compte expéditeur, puis créer un
[mot de passe d'application Google](https://myaccount.google.com/apppasswords).
Ajouter les valeurs suivantes au fichier `.env` existant.

```dotenv
ADULT_RECOVERY_EMAIL=responsable@example.com
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SSL=false
SMTP_USERNAME=expediteur@gmail.com
SMTP_PASSWORD=mot_de_passe_application_google
```

L'adresse `SMTP_USERNAME` est utilisée comme expéditeur par défaut.
`SMTP_FROM` permet de configurer une autre adresse autorisée par le compte.
Le port 587 utilise STARTTLS. Pour utiliser TLS dès la connexion, configurer
le port 465 et `SMTP_SSL=true`. Relancer FastAPI, puis saisir l'adresse
`ADULT_RECOVERY_EMAIL` dans « Code oublié ? ». L’application ouvre une
fenêtre pour saisir le code à six chiffres envoyé à cette adresse.
Ce code expire après dix minutes, cinq essais incorrects ou une validation.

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

Le micro s'active automatiquement lorsque l'élève se connecte avec le profil
Dyslexie ou Aveugle / malvoyant. Le navigateur demande l'autorisation du micro
si elle n'a pas encore été accordée. L'enregistrement et la transcription
démarrent sans cliquer sur le bouton du micro, par séquences de 15 secondes.
Les séquences silencieuses ne sont pas envoyées au service de transcription.
Si la reconnaissance vocale du navigateur est utilisée en remplacement, elle
reprend automatiquement après une interruption temporaire.

## Version Flask

La version Flask est disponible dans [flask_app](flask_app/README.md).
