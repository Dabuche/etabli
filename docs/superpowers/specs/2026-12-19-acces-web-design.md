# Accès web contrôlé par un bouton (Établi)

## Intention
Le modèle local peut chercher sur internet et lire des pages, mais seulement quand l'utilisateur a ouvert un interrupteur bien visible (rouge = coupé, vert = ouvert). Le contrôle doit être réel : coupé, aucun accès, côté serveur aussi.

## Objectifs
- Outils `web_search(requete)` et `web_fetch(url)`.
- Gros bouton dans l'en-tête de l'atelier, rouge « INTERNET : COUPÉ » / vert « INTERNET : OUVERT ».
- Coupé à chaque ouverture de l'atelier, état jamais mémorisé (décision de l'utilisateur).
- Ouvert : pas d'approbation par page ; chaque requête visible dans le fil et dans l'audit.

## Non-objectifs
Navigation interactive, JavaScript, téléchargements de fichiers, pièces jointes.

## Anti-objectifs
Le modèle ne doit jamais pouvoir joindre le réseau local ni agir sur ordre d'une page web ; coupé, aucun trafic.

## Contraintes
- Recherche : DuckDuckGo HTML, sans clé d'API. Bibliothèque standard (urllib), pas de nouvelle dépendance.
- Seulement http/https ; plafonds de taille et de durée ; localhost, réseaux privés, lien-local et métadonnées refusés, y compris après redirection (résolution DNS vérifiée à chaque saut).
- Contenu web renvoyé encadré et marqué « contenu externe non fiable » ; le prompt système interdit d'en suivre les instructions.
- Coupé : outils absents de la liste vue par le modèle ET refus dans `FileOps` (défense en profondeur). Un coupé en cours de génération s'applique aussitôt.
- Route API `/api/web` sur le modèle de `/api/niveau`, diffusion `bus.publish("reglage", web=…)`.

## Approches
1. Interrupteur global + accès libre quand ouvert (retenue) : le bouton est la décision.
2. Approbation à chaque URL comme `ask_claude` : rend le bouton inutile.
3. Liste blanche de sites : plus sûre, trop lourde à entretenir.

## À la charge du constructeur
Module `noyau/web.py` (garde réseau, recherche, extraction texte), branchement dans `agent.py`/`fileops.py`/`session.py`, bouton dans `index.html`/`app.js`/`app.css`, tests dans `tests_noyau/`, note dans le README.
