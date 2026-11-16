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

## Structure
```
nour_classe_app/
|-- app.py              serveur Flask (chat IA, voix, import de cours)
|-- requirements.txt
|-- .env.example
`-- static/index.html   toute l'interface (HTML/CSS/JS)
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
- Eleve aveugle : micro toujours actif. Toute question (pas une commande) va a Minou, la lecture du cours se met en pause, Minou repond a voix haute, puis le cours reprend la ou il s'etait arrete.
- Eleve sourd : il tape ses questions a tout moment dans le panneau, reponses ecrites uniquement.
