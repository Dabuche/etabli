# Établi : note de conception (12/12/2026)

## Intention
L'ancien harnais « hm » était solide en sécurité, mais les collègues l'ont trouvé
trop classique : c'était un terminal de plus. Établi garde ce noyau et change tout
le reste. On en fait un *atelier* qu'un ingénieur ait envie d'ouvrir pour coder,
calculer, rédiger, analyser des PDF et des images, ou réfléchir. Le tout avec un modèle
llama.cpp local de moins de 100 milliards de paramètres.

## Le parti pris (la « touche unique »)
Une seule métaphore, poussée jusqu'au bout : **l'atelier d'ingénieur**.
- Le jour, un **carnet** : papier millimétré, encre, marge rouge, feuillets numérotés. La nuit, un **plan bleu** (cyanotype).
- Un **cartouche** de dessin technique en bas : projet, modèle, contexte, vision, garde, réseau, n° de feuille.
- Les écritures et les commandes deviennent des **ordres de modification** numérotés, qu'on vise d'un **tampon** (Alt+V / Alt+R).
- La **carte du périmètre** montre ce que l'IA peut voir, ce qu'elle a lu ou modifié, et les fichiers **scellés**.
- Un **manomètre** de contexte affiche ce qui occupe la petite fenêtre du modèle local.
- Le raisonnement du modèle apparaît en **brouillon** au crayon, qu'on peut replier.

## Approches envisagées
1. **Terminal amélioré** (Textual, Rich) : portable, mais trop proche de l'existant rejeté, et pas de vrai rendu des images, des maths ou des diffs.
2. **Application web locale, serveur en bibliothèque standard** (retenue). Elle tient dans le kit zip sans dépendance. Le navigateur s'ouvre en mode `--app`, donc ressemble à une application de bureau. Le rendu est riche (MathML, figures, diffs).
3. **Électron, Tauri ou FastAPI** : plus de dépendances, une étape de construction, et moins de portabilité vers les PC des collègues.

## Choix pour les modèles locaux
- **Postes** : chacun n'expose que 0 à 6 outils et un prompt court. Moins d'outils, c'est moins d'erreurs de choix pour un modèle de 7 à 35 milliards de paramètres.
- **Calculer** : le modèle écrit du sympy et du numpy au lieu de calculer « de tête ».
- **Pièces jointes pré-mâchées** : le texte des PDF est inséré et les images montrées directement, ce qui évite un appel d'outil.
- **Mesure réelle** de `n_ctx`, de la vision et de la vitesse en tok/s via `/props` et les `timings`. L'effort de réflexion se règle par poste (vif, posé, profond).

## Décisions prises par Claude (à valider)
- Nom « Établi », interface en français, thème jour par défaut.
- Droits proposés par défaut à l'ouverture : « Lecture & écriture ». Le niveau Prudent fait quand même viser chaque écriture.
- Les pièces sont copiées dans `<dossier>/.etabli/pieces/`, y compris quand le modèle n'a que la lecture : c'est l'utilisateur qui dépose.
- Au niveau Équilibré, les calculs du bac à sable passent sans demande.
- Pas d'accès réseau local (LAN) au modèle : 127.0.0.1 seulement.

## Laissé pour plus tard
- Carnets persistants : rouvrir une session passée. L'export Markdown existe déjà.
- Client MCP et extensions.
- Isolation réelle des commandes (VM, WSL, Windows Sandbox).
- Essai avec le vrai Qwen4. Jusqu'ici, Établi n'a été validé que contre un faux llama.cpp scénarisé.

## Ajouts du 12/12 (soir) — à la demande de l'utilisateur
- **Lanceur du modèle** : commande libre tapée dans l'accueil (PowerShell, cmd, Anaconda), console réduite, commande mémorisée ; « Arrêter » ne vise que ce qu'Établi a lancé.
- **Réponses longues** : plafond 16 384 jetons (borné par la place libre) ; coupure annoncée au modèle, qui découpe le fichier au lieu de le raccourcir.
- **Commandes `/`** reprises de hm (sans `/btw` : un modèle local ne génère qu'une chose à la fois, rien ne tourne en parallèle d'un tour).
- **Droits par fichier** : pastilles L / L+É / ∅ dans l'arborescence, règle la plus précise gagnante, refus durs toujours prioritaires, règles stockées hors de portée du modèle.
- **Onglets = outils, rôles = action ponctuelle** : onglet Atelier (8 outils) par défaut ; rôles Vérifier, Planifier, Résumer, Expliquer, Relire, plus rôles personnalisés dans `config/etabli.json`. Un rôle ne fait qu'ôter des outils, jamais en ajouter des droits.
- Choix faits par Claude en l'absence de l'utilisateur : liste et consignes des 5 rôles, Atelier par défaut, Vérifier autorisé à lancer des commandes (soumises au visa) mais jamais à écrire.

## Retours du 13/12
- Onglet **Calcul** retiré : le calcul se fait dans Atelier (« calcul » reste accepté comme ancien nom et mène à Atelier).
- En-tête : deux boutons nommés, **Rôles** et **Commandes** (Ctrl+K), à la place du seul « ⌘K ». Les commandes sont rangées par groupe, avec un trait entre chaque ligne ; les rôles ont leur propre liste.
- Correctif : un dossier passé en L+É s'affichait « L » (l'écriture n'était testée que pour les fichiers).
