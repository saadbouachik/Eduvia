# Eduvia — plateforme d’apprentissage accessible

API FastAPI : import de documents (PDF, Word, PowerPoint), bibliothèque de cours,
adaptation, chat, voix et commandes.

## Lancer le serveur en local

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn main:app --reload

Documentation interactive : http://localhost:8000/docs

## Installer Eduvia sur un téléphone

Servir FastAPI à la racine d’un domaine HTTPS accessible au téléphone.
Définir `WEBAUTHN_ORIGIN` sur l’origine exacte, par exemple
`https://edu.exemple.org`, pour les clés d’accès. Activer `COOKIE_SECURE=true`.
Le serveur doit rester disponible pour les comptes, les cours et Minou.
Sur le téléphone, `localhost` désigne le téléphone lui-même.

- Android avec Chrome — ouvrir le site puis toucher « Installer Eduvia »
  si le bouton apparaît, ou utiliser le menu « Ajouter à l’écran d’accueil ».
- iPhone avec Safari — ouvrir le site, toucher Partager, puis « Sur l’écran
  d’accueil » et « Ajouter ». Activer l’ouverture en app web si proposée.

Le service worker affiche une page de reconnexion si le serveur est
injoignable au lancement. Il ne conserve aucun cours ni compte hors ligne.

## Base partagée Supabase

Installer les dépendances avec `python -m pip install -r requirements.txt`.
Dans le fichier local `.env` du serveur, définir `DATABASE_URL` avec l’URI
PostgreSQL du Session pooler (port 5432). Encoder les caractères réservés
du mot de passe dans l’URI. Ne jamais publier ce fichier ni placer cette
variable dans le navigateur. Redémarrer le serveur après chaque changement.

Au démarrage, Eduvia initialise le schéma privé `eduvia` avec une connexion
chiffrée. Une erreur de connexion interrompt le démarrage. Si la variable
est vide ou absente, Eduvia utilise SQLite dans `NOUR_DATA_DIR`.
Le changement de base ne copie aucun compte, cours ou fichier existant.
Pour plusieurs utilisateurs, privilégier un seul serveur Eduvia accessible
en HTTPS, avec son répertoire `storage/` persistant.

Les sauvegardes SQLite automatiques sont désactivées en mode PostgreSQL.
Prévoir séparément la sauvegarde du schéma et celle des fichiers.

## Organisation du projet

Lancer les commandes depuis la racine du dépôt.

| Emplacement | Rôle |
| --- | --- |
| `app.py` et `main.py` | Lanceur local et API FastAPI principale |
| `backend/` | Configuration, comptes, classes, extraction de documents, IA et audio |
| `frontend/` | Interface HTML, scripts JavaScript, catalogue de cours et logo |
| `prompts/v1/` | Instructions utilisées par Minou |
| `tests/` | Tests Python, JavaScript et parcours Chrome |
| `scripts/` | Essai manuel du service IA avec `python -m scripts.essai_simple` |
| `backup.py` | Sauvegarde locale de la base et des fichiers |
| `app/` et `flask_app/` | Variantes FastAPI et Flask distinctes du serveur principal |

La configuration locale reste dans `.env`. Par défaut, les données restent dans
`courses.db` et `storage/` à la racine. La variable `NOUR_DATA_DIR` permet de
choisir un autre répertoire de données.

## Configuration (.env)

Copier .env.example vers .env (ce fichier n'est jamais envoyé sur GitHub).

- USE_MOCK_LLM=true : réponses IA simulées ; false : module llm_service.py (clé LLM_API_KEY requise)
- USE_MOCK_AUDIO=true : bip simulé, sans transcription vocale ; false : audio_service.py (voix/transcription réelles, fournisseur STT requis)
- Après toute modification de .env, relancer le serveur.
## Interface web

Lancer `python app.py` (ou `uvicorn main:app --reload`), puis ouvrir
http://localhost:8000 dans le navigateur. Le frontend `frontend/index.html` est servi
par FastAPI : ne pas ouvrir directement le fichier HTML.

L'interface appelle `/courses` puis `/courses/{id}/adapt` pour importer un
cours, `/chat` pour les questions et `/voice/synthesize` pour la voix lorsque
le navigateur ne dispose pas de la langue choisie. Les cours importés gardent
leur identifiant backend ; leur suppression dans l'interface supprime aussi
le document backend. Les modifications pédagogiques et profils enfants sont
enregistrés dans SQLite sur le serveur. Le chat utilise le contexte du cours
importé lorsque son lecteur est ouvert.

Les modes simulés du backend restent disponibles pour les essais sans clé API.

## Les trois accès adultes

Depuis **Espace adulte**, chaque personne choisit son rôle.

| Accès | Fonctions |
| --- | --- |
| Administration | Créer, modifier et révoquer les comptes, rattacher les élèves aux parents, voir les sessions actives et changer le code administrateur |
| Professeur | Gérer ses classes, cours, exercices, affectations et bilans. Échanger avec les parents rattachés |
| Parent | Consulter les résultats de ses enfants. Échanger avec leurs professeurs |

Au premier démarrage après mise à jour, les anciennes sessions sont invalidées.
Le code adulte devient le code administrateur. **Le changer immédiatement
s’il a déjà été partagé** et vérifier que l’adresse de récupération appartient
au responsable. Le code modifié en interface prime sur la valeur de .env.

1. Dans Administration, créer un compte professeur avec un identifiant
   unique, son Gmail de récupération et un mot de passe de quatre chiffres.
   Quitter la session.
2. Dans Professeur, importer les données locales ou ajouter les élèves.
3. Dans Administration, actualiser la liste et créer chaque compte parent
   en cochant les enfants concernés. Utiliser Modifier pour réinitialiser
   un mot de passe ou changer les rattachements. Toute modification ou
   révocation du compte ferme ses sessions. Révoquer conserve les élèves.

Les professeurs disposent chacun de leur propre espace. L’administration voit
les prénoms et identifiants nécessaires au rattachement, sans les résultats.

### Mise à jour depuis la classe partagée

Avant de créer de nouveaux cours, ouvrir **Administration → Données sans
professeur**. Attribuer l’ancienne classe partagée à un compte professeur
sans cours ni élèves. Les anciens enregistrements ne précisent pas leur auteur.
L’attribution transfère donc tout l’ancien ensemble au responsable choisi.
Si plusieurs enseignants y travaillaient, vérifier cette répartition avant de
distribuer les comptes. Un compte professeur révoqué laisse ses données dans
un ensemble distinct, également réattribuable. Les conversations sont effacées
quand un compte ou le rattachement correspondant est supprimé.

## Récupération du mot de passe parent ou professeur

Les mots de passe des adultes comportent exactement quatre chiffres, y compris
les zéros en début de code. Les anciens mots de passe longs ne sont plus
acceptés. Les comptes concernés sont signalés dans Administration. Définir
un code avec **Modifier** ou utiliser la récupération Gmail. Cinq erreurs
successives en moins de cinq minutes bloquent la connexion au compte pendant
cinq minutes. Une réinitialisation débloque le compte.

Dans **Administration → Comptes → Modifier**, saisir le Gmail du titulaire
et enregistrer. L’adresse en @gmail.com est obligatoire à la création et
dans le formulaire de modification. Les anciens comptes restent utilisables.
La mention « Gmail de récupération à renseigner » signale les comptes qui
ne peuvent pas encore recevoir de code. Vérifier chaque adresse avec son
titulaire avant de l’enregistrer.

Dans son espace **Parent** ou **Professeur**, choisir **Mot de passe oublié ?**,
saisir son identifiant puis **Recevoir un code**. Le serveur utilise uniquement
l’adresse enregistrée par l’administration. Le code à six chiffres est valable
dix minutes, pour une seule utilisation et cinq essais au maximum. Attendre
une minute entre deux demandes. Saisir le code et confirmer le nouveau mot
de passe, puis se reconnecter. Les autres sessions de ce compte sont fermées.

Le service utilise le même expéditeur SMTP que la récupération administrateur.
Les adresses personnelles sont conservées dans SQLite, sans demander le mot
de passe Gmail des utilisateurs. Toute modification du compte invalide les
codes en attente. Les sauvegardes excluent les demandes de récupération.

## Récupération de l’accès administrateur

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

Le micro s'active automatiquement uniquement pour les profils malvoyance
ou non-voyant, sauf en mode sourd ou malentendant. Prévenir les familles
et vérifier le service audio configuré. Le navigateur demande l'autorisation du micro
si elle n'a pas encore été accordée. L'enregistrement et la transcription
démarrent sans cliquer sur le bouton du micro, par séquences de 15 secondes
maximum. En écoute automatique comme en enregistrement manuel, la transcription
se lance après deux secondes de silence suivant une prise de parole détectée.
Le mode manuel garde une limite de 30 secondes et permet un envoi anticipé.
Après une question vocale, l’enregistrement reprend à la fin de la réponse
de Minou. En mode manuel, le bouton de fin de capture termine la conversation
et envoie la parole déjà détectée sans relancer le micro.
Les séquences silencieuses ne sont pas envoyées au service de transcription.
Si la reconnaissance vocale du navigateur est utilisée en remplacement, elle
reprend automatiquement après une interruption temporaire.

## Première utilisation de la classe FastAPI

1. Ouvrir l’espace Professeur avec le navigateur et l’adresse habituels. Avant
   le premier enregistrement, confirmer l’import des données locales si elles
   appartiennent à la classe. Les fichiers source restent sur le serveur initial.
2. Créer un élève dans Enfants et conserver son identifiant confidentiel.
   Créer des classes dans **Classes et planning** puis choisir la classe
   dans **Enfants**. Minou adapte sa réponse à la langue de chaque question
   écrite ou transcrite, indépendamment de la langue des menus et du cours.
   Les langues proposées sont le français, l’arabe standard et la darija marocaine.
   Pour une question dans une autre langue, Minou répond en français.
3. Publier deux cours avec des titres différents. Quitter l’espace Professeur,
   entrer le prénom et l’identifiant de l’élève, puis ouvrir le quiz.
4. Revenir au tableau de bord Professeur et ouvrir le bilan détaillé. Dans la
   fenêtre d’impression, choisir Enregistrer au format PDF. Chaque réponse
   compte comme une tentative, y compris les répétitions.

La session par cookie dure une heure. Utiliser Quitter avant de changer
d’utilisateur. Éviter les comptes simultanés dans le même navigateur.
Le code administrateur à quatre chiffres et le prénom avec identifiant sont
destinés au pilote local. Avant un accès distant, renforcer ces accès, prévoir HTTPS et
`COOKIE_SECURE=true`. La limitation des tentatives est locale au processus.
Les API de cours nécessitent une session professeur et /docs une session administrateur.

### Reprendre un import interrompu

Dans **Professeur → Importer → Imports à terminer**, choisir la matière
puis **Réessayer avec l’IA** ou **Créer un brouillon sans IA**. La liste
présente les fichiers du professeur dont le texte a été extrait et qui
n’ont pas encore été ajoutés à sa bibliothèque. Inutile de les téléverser
à nouveau. L’adaptation des documents longs réutilise les parties terminées
en cas d’interruption. Le mode sans IA conserve le texte extrait et propose
les premières lignes comme résumé à réviser. Il ne fait pas de reconnaissance
de texte sur les pages scannées.

### Planning, exercices et inclusion

Dans **Professeur → Cours → Catalogue de cours**, sélectionner les cours
souhaités ou utiliser **Tout sélectionner**. Les 16 nouveautés couvrent les
fruits, les légumes, le marché, la croissance des plantes, la météo et les
cinq sens en français et en arabe, ainsi que quatre activités de mathématiques.
Chaque ajout depuis le catalogue est un brouillon. Utiliser **Affecter les
cours** avant validation pour limiter la diffusion. Les cours déjà ajoutés
ne sont pas remplacés. Un nouveau professeur peut aussi accepter les 20 cours
de démonstration lors de son premier accès.

- Dans **Classes et planning**, ouvrir un cours, choisir le jour conseillé,
  les classes et les élèves. Sans destinataire spécifique, le cours validé
  est accessible à tous les élèves du professeur. Le jour est un repère
  hebdomadaire. Il ne bloque pas l’accès les autres jours.
- Ajouter un QCM par cours, manuellement ou avec **Générer avec l’IA**.
  Relire la correction avant d’enregistrer. L’élève ouvre **Faire l’exercice**
  dans le lecteur. Le quiz de reconnaissance reste disponible.
- Dans **Cours**, ajouter une illustration par partie et écrire sa description
  ou la proposer via le modèle IA configuré avec vision, après confirmation.
  Les illustrations originales des documents ne sont pas extraites automatiquement.
- Dans le lecteur enfant, un clic droit, un clic simple ou un appui tactile
  sur une photo ou un pictogramme demande à Minou de lire sa description validée.
  Au clavier, utiliser Tab puis Entrée ou Espace. Le bouton **Arrêter** interrompt
  la voix. Le profil sourd ou malentendant affiche la description sans lecture
  automatique. Le lecteur n’envoie pas d’image au service IA.
  Dans l’éditeur professeur, le clic droit sur une image ajoutée propose
  une nouvelle description après confirmation de l’envoi au modèle de vision.
- Les commandes comprennent « mes cours », « cours numéro deux », « lis »,
  « exercice », « réponse deux », « j’ai terminé », « aide-moi » et « retour ».
  Le français, l’arabe et des commandes en darija sont disponibles. Le rendu
  oral dépend des voix et de la transcription installées. Le surlignage et
  le défilement des sous-titres dépendent des événements de mots de la
  synthèse vocale du navigateur. Le texte du cours reste disponible.
- Les profils adaptent la lecture, la présentation
  et les consignes de réponse de Minou. Le service reçoit des
  consignes de présentation sans les intitulés des profils.

### Lecture personnalisée

Dans **Enfants**, choisir les aides de lecture de l’élève. À l’ouverture d’un
cours publié, Minou peut reformuler le résumé et le texte de chaque partie.
Le bouton **Voir l’original** rétablit les textes validés par le professeur.
Les illustrations, leurs descriptions et les corrections des exercices restent
inchangées. Une reformulation automatique peut contenir des erreurs.

- **Dyslexie** sépare les phrases et propose **Syllabes** lorsque le texte
  contient des mots du lexique français. Le soulignement alterne selon les
  syllabes écrites. La lecture vocale conserve le mot entier.
- **Autisme** affiche une partie à la fois. Les commandes « étape suivante »
  et « étape précédente » permettent aussi de naviguer à la voix.
- **Malvoyance** agrandit les illustrations. Avec **Malvoyance** ou
  **Non-voyant**, la lecture inclut les descriptions et les choix du quiz
  peuvent être indiqués oralement par numéro.
- **Sourd ou malentendant** donne priorité à l’écrit et désactive la lecture
  automatique, y compris avec un autre profil.

Les adaptations utilisent le modèle configuré pour Minou. Seuls les textes
du cours et les consignes pédagogiques sont nécessaires à cette requête.
Le cache SQLite `reading_cache` est réutilisé pendant 30 jours à contenu,
profil, modèle et consignes identiques. Le serveur vérifie les droits de
l’élève avant de consulter le cache. En simulation, en cas d’échec ou si une
partie isolée dépasse la capacité de traitement, le cours original reste lisible
avec les aides de présentation.

### Bilans et messagerie

Le temps affiché est une estimation par intervalles de 15 secondes, page
visible, avec interaction récente ou lecture en cours. Les graphiques couvrent
7 ou 30 jours UTC. Les taux par matière cumulent les tentatives sur les
cours encore attribués. « J’ai terminé » est une déclaration de l’élève.
Les conseils IA utilisent les matières et scores, sans prénom. Seul l’espace
professeur propose le bouton **Imprimer / PDF** sur les fiches individuelles.

Les notifications sont internes et actualisées toutes les 30 secondes
sur la page visible. Le bilan inséré dans la messagerie est un texte
modifiable. Vérifier le destinataire et le contenu avant envoi.

### Administration et sauvegardes

**Administration** permet de définir le nom et le logo, de suivre le dernier
statut HTTP des services, les appels, les erreurs et les sauvegardes. Le
journal enregistre le rôle, la route, l’heure et le statut sans le corps des
messages. Pour estimer le coût du modèle, renseigner LLM_INPUT_USD_M et
LLM_OUTPUT_USD_M avec les tarifs par million de jetons. Le calcul applique
ces tarifs à tous les jetons déclarés par le fournisseur, hors coûts audio.

Le serveur vérifie après une minute, puis chaque heure, si la sauvegarde
du jour est nécessaire. Les copies se trouvent dans backups/auto-AAAA-MM-JJ
sous le dossier de données. Aucune rotation automatique. Surveiller l’espace
disque, les accès à ces copies et les éventuels échecs. Les copies ne
contiennent ni sessions actives, ni demandes de clés en attente, ni audio.

## Clé d’accès sur l’appareil personnel de l’enfant

Utiliser le serveur FastAPI à l’adresse exacte `http://localhost:8000` pour
un essai sur le PC serveur. Pour une tablette ou un téléphone, publier le
service sur un domaine HTTPS accessible depuis cet appareil. Dans le .env
du serveur, indiquer par exemple `WEBAUTHN_ORIGIN=https://classe.exemple.ma`
et `COOKIE_SECURE=true`, puis relancer le serveur. Ne pas utiliser l’adresse
IP locale en HTTP. Conserver le même domaine après l’inscription.

1. Avec le parent ou le professeur, ouvrir **Prénom et identifiant** sur
   l’appareil personnel et connecter l’enfant.
2. Sélectionner **Ma clé d’accès**, puis **Activer ma clé d’accès**.
   Confirmer sur l’appareil. L’application exige la vérification locale
   et enregistre une clé publique, jamais une image d’empreinte.
3. Quitter. Depuis l’accueil, utiliser **Connexion par clé d’accès** ou
   appuyer sur Entrée lorsque la page a le focus. **Écouter les instructions**
   utilise la synthèse du navigateur. Vérifier que le bon profil s’ouvre.
4. Pour remplacer une clé, dans **Professeur → Enfants**, choisir
   **Révoquer la clé d’accès**. Cette action ferme les sessions de l’élève.
   Recommencer l’inscription sur son nouvel appareil. L’ancienne clé peut
   encore apparaître dans le gestionnaire de mots de passe de l’appareil.

Une seule clé active par enfant. Le gestionnaire du système peut la synchroniser
sur plusieurs appareils. La connexion classique reste disponible et permet
l’inscription initiale, donc protéger le prénom et surtout l’identifiant de
l’enfant. En cas de perte d’un appareil, la révocation de la clé ne change
pas ces identifiants. La vérification locale peut utiliser un code, une
empreinte ou le visage selon le matériel. Tester sur les appareils cibles
avant de distribuer les accès.

## Sauvegarde et tests

Arrêter le serveur puis exécuter `python backup.py` depuis le projet.
Le dossier backups horodaté contient la base et les documents hors audio.
Protéger ces copies qui contiennent des données personnelles. Conserver
séparément le fichier .env. Pour restaurer, serveur arrêté, préserver une
copie des données actuelles puis replacer courses.db et storage ensemble.

Exécuter `python -m unittest discover -s tests -v` et `node tests/test_ui.cjs`.
Le second test génère le HTML avec un DOM simulé.
Avec Chrome et Playwright installés, `python -m tests.check_browser` vérifie les
principaux parcours sur une base temporaire et avec des requêtes locales.

## Docker local

    docker build -t nour-classe .
    docker run --rm --env-file .env -p 127.0.0.1:8000:8000 -v nour-data:/data nour-classe

Le volume Docker est indépendant des données du lancement local.

## Version Flask

La version Flask est disponible dans [flask_app](flask_app/README.md).
