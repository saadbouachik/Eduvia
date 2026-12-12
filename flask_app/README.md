# Nour Classe - application d'apprentissage accessible (maternelle)

Interface web (enfants / parents-enseignants) avec :
- cours lisibles, resume, description ECRITE (sourds) et ORALE (aveugles) des images ;
- commandes vocales en francais / arabe / darija (micro du navigateur, Chrome ou Edge) ;
- Minou, assistant IA (Claude) qui repond a toutes les questions ;
- import de cours PDF / DOCX / PPTX adaptes automatiquement ;
- voix arabe serveur (gTTS) si l'appareil n'a pas de voix arabe.

## Lancer
```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # puis colle ta cle ANTHROPIC_API_KEY dans .env
python app.py
```
Ouvre http://localhost:5000 dans **Chrome ou Edge** et autorise le micro.

### Brancher l'IA à l'interface

L'interface appelle `/api/chat` sur le serveur **Flask `app.py`**. Ouvre-la depuis
`http://localhost:5000`, après avoir lancé `python app.py` ; un serveur HTML seul
ou le serveur API `main.py` ne fournit pas ces routes.

Dans le `.env` situé à côté de `app.py`, renseigne `ANTHROPIC_API_KEY` pour Claude.
Tu peux aussi réutiliser `LLM_API_KEY` (ou `OPENROUTER_API_KEY`), `LLM_MODEL` et
`LLM_BASE_URL` pour une API compatible OpenAI. Si les deux sont configurées,
Anthropic est prioritaire. La même configuration sert au chat et à l'import IA.
Redémarre `app.py` après chaque changement de `.env`. La clé reste côté serveur.
Minou indique maintenant si la clé est absente, invalide, si le quota est atteint
ou si le modèle est introuvable.

## Structure
### Récupération du code adulte

Sous le clavier adulte, **Code oublié ?** ouvre un formulaire email. Dans `.env`,
renseigne `ADULT_RECOVERY_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`,
`SMTP_USERNAME` et `SMTP_PASSWORD` (mot de passe d'application si requis).
Utilise `SMTP_SSL=true` avec le port 465, sinon STARTTLS avec le port 587.
Redémarre `python app.py` après configuration.

Le code est défini par `ADULT_CODE` (4 chiffres, `1234` par défaut) et vérifié
par le serveur. Il est envoyé uniquement à l'adresse adulte configurée, avec
un délai minimum de 60 secondes entre les tentatives d'envoi par processus serveur.
Sans configuration email, le formulaire indique que la récupération est indisponible.
L'accès adulte reste un accès de démonstration : les données et l'interface sont
gérées dans le navigateur ; ce code ne constitue pas une authentification complète.

```
nour_classe_app/
|-- app.py              serveur Flask (chat IA, voix, import de cours)
|-- requirements.txt
|-- .env.example
`-- index.html          toute l'interface (HTML/CSS/JS)
```
## Notes
- Sans cle API : Minou repond avec quelques reponses simples et l'import decoupe le texte sans l'adapter.
- La voix serveur (gTTS) et l'IA demandent une connexion Internet.
- Code adulte de demonstration : 1234. Aucune donnee n'est stockee (tout est en memoire).
- La commande vocale darija depend de la reconnaissance du navigateur : elle n'est pas parfaite.

## Utilisation
- **Adulte** : code 1234 -> Tableau de bord -> Importer / Cours / Enfants. Dans *Enfants*, ajoute ou retire un eleve (prenom, identifiant, handicap).
- **Enfant** : prenom + identifiant donnes par l'adulte (eleves de demo : Yassine 101 dyslexie, Salma 102 aveugle, Adam 103 sourd).
- Les eleves et cours sont gardes dans le navigateur (localStorage).

## Minou toujours present (v3)
- Pendant les cours, Minou reste ouvert a cote (panneau a droite sur grand ecran, volet en bas sur telephone). Le bouton ⤢ l'ouvre en grand.
- Eleve dyslexique ou aveugle / malvoyant : le micro s'active automatiquement a la connexion (apres autorisation du navigateur) et l'ecoute reprend apres une interruption temporaire. Toute question (pas une commande) va a Minou, la lecture du cours se met en pause, Minou repond a voix haute, puis le cours reprend la ou il s'etait arrete.
- Eleve sourd : il tape ses questions a tout moment dans le panneau, reponses ecrites uniquement.
