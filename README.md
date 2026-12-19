# Établi — l'atelier d'IA locale

> Votre modèle, vos fichiers, votre machine. Rien ne sort.

Établi est un **atelier de travail pour ingénieurs** branché sur un modèle local
(llama.cpp, modèles de 7 à 100 milliards de paramètres). Ce n'est ni un terminal
ni un chat : c'est un **carnet d'ingénieur** (le jour) ou un **plan bleu** (la
nuit). Chaque geste de l'IA y laisse une trace visible, et vous visez chaque
écriture d'un coup de tampon.

![aperçu](docs/apercu-jour.jpg)

> **⚠ Avertissement — outil expérimental, à utiliser à vos risques.**
> Établi laisse un modèle d'IA lire, écrire des fichiers et lancer des programmes sur votre
> machine. Un modèle peut se tromper : modifier le mauvais fichier, écraser un contenu, lancer
> une commande inadaptée. Les garde-fous (périmètre, demandes avant les écritures et les
> suppressions, sauvegardes avant modification, bouton Restaurer) réduisent ces risques sans
> les supprimer.
>
> - Travaillez sur des dossiers **sauvegardés** ou suivis par **git**, jamais sur des données
>   uniques et irremplaçables.
> - Lisez ce que vous visez. Les niveaux **Confiance** et **Auto** exécutent des actions sans
>   vous les demander : choisissez-les en connaissance de cause.
> - Établi est fourni gratuitement, « tel quel », sans aucune garantie (voir `LICENSE`).
>   L'auteur ne peut être tenu responsable d'une perte de données, d'un dommage ou de tout
>   autre préjudice lié à son utilisation.

## Installer sur un autre PC, mettre à jour

Il faut [Git pour Windows](https://git-scm.com) et Python 3.10 ou plus récent. Le dépôt est
privé : son propriétaire doit vous y inviter sur GitHub.

```
git clone https://github.com/Dabuche/etabli.git D:\etabli
```

Puis, dans `D:\etabli` : `INSTALLER.bat` (modules facultatifs), puis `START.bat`. La première
connexion à GitHub ouvre une fenêtre de connexion.

**Mettre à jour** : double-cliquez sur **`METTRE-A-JOUR.bat`**. Il utilise la bibliothèque Python
`dulwich` (installée toute seule au premier lancement) : le programme Git n'est **pas** nécessaire,
et un dossier venu d'un **zip** est rattaché au dépôt à la première mise à jour (ses fichiers n'ont
pas la marque « Internet » : plus de demande « Exécuter une fois ? » de PowerShell). Vos réglages,
la mémoire, la carte et le `.venv` ne sont pas dans git : ils ne sont jamais touchés. Si des fichiers
d'Établi ont été modifiés à la main, la mise à jour est refusée et rien n'est écrasé. Autre adresse de
dépôt (Bitbucket, miroir, dépôt privé avec jeton dans l'URL) : la 1re ligne de `config\depot.txt`
(ou la variable `ETABLI_DEPOT`). Si `requirements.txt` a changé, relancez `INSTALLER.bat`. Dans
`config\security.json`, le chemin du script `ask_claude` (aide externe) est celui du PC
d'origine : adaptez-le si vous l'utilisez.

## Démarrer en 30 secondes

1. Double-cliquez sur **`START.bat`**, ou glissez-déposez un dossier dessus.
2. Si le modèle n'est pas lancé, tapez sa commande dans la carte **Modèle** de l'accueil
   (ex. `D:\llama.cpp\lancer-qwen4.ps1 -Vision` ou
   `llama-server -m modele.gguf --jinja -c 32768 --port 8083`), choisissez l'interpréteur
   (Auto, PowerShell, cmd, Anaconda Prompt) et cliquez **Démarrer**. La commande s'ouvre
   dans une console réduite et **est retenue** : la fois suivante, un clic sur la case
   Modèle du cartouche (ou `/modele`) suffit. Fermer Établi laisse le modèle allumé ;
   « Arrêter » n'arrête que ce qu'Établi a lancé.
   Établi coupe la sélection à la souris (QuickEdit) de cette console : sur Windows, un clic dans
   la fenêtre (ou un programme d'auto-clic) mettait en pause toute écriture et figeait le serveur
   jusqu'à Entrée ou Ctrl+C.
3. Une fenêtre d'application s'ouvre (Edge ou Chrome en mode `--app`). Choisissez le
   dossier et les droits, puis cliquez sur « Ouvrir l'atelier ».

**Ports** : sous la commande, *Port du modèle* et *Établi* choisissent où le modèle écoute
(8083 par défaut) et où l'interface d'Établi écoute (8787). Le port du modèle est pris aussitôt
et mis dans la commande au lancement : `{port}` y est remplacé, sinon la valeur de `--port` /
`-Port`, sinon `-Port` est ajouté à un script `.ps1` qui déclare ce paramètre (comme
`lancer-qwen4.ps1`) et `--port` à `llama-server`. Le port d'Établi sert au prochain démarrage
(s'il est pris, Établi essaie les suivants). Les deux sont retenus dans `config\etabli.json`.

Python 3.10 ou plus récent suffit : **aucune dépendance obligatoire**. Les modules
`sympy`, `numpy`, `scipy` et `matplotlib` activent le calcul (onglet Atelier), `pymupdf` ou `pypdf` les PDF,
et `Pillow` la réduction des images.

**Installer les modules facultatifs** : double-cliquez sur **`INSTALLER.bat`**. Il crée un
environnement `.venv\` à côté d'Établi et y installe `requirements.txt` ; `START.bat`
l'utilise ensuite tout seul. Un `.venv` déjà présent n'est jamais recréé ni vidé. Avant d'y
installer quoi que ce soit, `verifier_venv.py` fait une installation à blanc : si un module
déjà installé devait changer de version, la liste s'affiche et l'installation **demande
confirmation** (Non = rien n'est touché ; renommez alors ce `.venv` pour en créer un neuf
réservé à Établi). Les simples ajouts passent sans question. À la main :

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Attention : `START.bat` lance Python en mode isolé (`-I`), qui ignore les paquets installés
avec `pip install --user`. Installez donc dans `.venv` (ou dans le Python principal, sans `--user`).

### Installer sur un autre PC

`state\` (journal, sauvegardes, mémoire, carte) et `config\etabli.json` (dossiers récents,
droits, commande du modèle, répertoires de la carte) décrivent **ce** PC.

- **Avec git** (le plus simple) : `git clone` du dépôt. `state\` et `config\etabli.json` ne sont
  pas dans git : le clone part d'une page blanche.
- **Dossier copié tel quel** (clé USB, zip) : au premier démarrage, Établi voit qu'il n'est
  plus sur le même PC (identifiant Windows inscrit dans `state\machine.json`). Il **déplace**
  `state\` vers `state.ancien-<PC>-<date>\` (rien n'est effacé), garde une copie de la config
  dans `config\etabli.ancien-<PC>.json` et retire de la config ce qui décrit l'ancien PC
  (dossiers récents, droits par fichier, répertoires de la carte, commande du modèle). Le
  thème, l'onglet et le niveau de garde sont gardés. L'accueil le signale ; la carte et la
  mémoire repartent de zéro. Un PC simplement renommé n'est pas un nouveau PC.
- **Copie propre à la main** : double-cliquez sur **`PREPARER-COPIE.bat`** : il crée une copie propre
(`harnais-copie` à côté, ou `PREPARER-COPIE.bat E:\etabli`), sans ces fichiers, ni `.venv`,
ni `__pycache__`, et ne remplace jamais un dossier existant. Sur le nouveau PC :
`INSTALLER.bat`, puis `START.bat` (réglages par défaut), puis `/carte` pour choisir les
répertoires de ce PC-là. À vérifier : dans `config\security.json`, le chemin du script
`ask_claude` (aide externe) est celui de l'ancien PC.

### Python pour le modèle

Dans l'accueil, **Python pour le modèle** choisit l'interpréteur que le modèle utilise dans ce
dossier (choix retenu pour chaque dossier, visible dans `/status`) :

| Choix | Ce que fait le modèle |
|---|---|
| **Le sien** (défaut) | crée son venv si besoin ; s'il en existe déjà un dans le dossier (`.venv`, `venv`…), on le lui signale et il le réutilise |
| **Utiliser** un environnement | lance ses scripts avec cet environnement (venv, env conda par son nom ou son dossier, ou un `python.exe`). Il n'y installe des paquets que si la case **il peut y installer des paquets** est cochée ; sinon `pip install` est refusé |
| **Copier** un environnement | l'environnement est copié une fois dans le dossier (`.venv-etabli`), puis réutilisé ; le modèle y installe ce qu'il veut, l'original n'est jamais touché. Conda : `conda create --clone --offline` ; venv : nouveau venv et copie de ses paquets |

Un environnement conda est lancé avec ses dossiers `Library\bin` en tête du PATH (comme s'il
était activé). L'interpréteur choisi n'est déclaré que pour la session : `security.json` ne change pas.

### Le modèle est lent sur ce PC ?

Tapez **`/diagnostic`**. Établi affiche le processeur, la mémoire vive libre, la carte
graphique, secteur ou batterie, le mode d'alimentation, et pour le serveur du modèle (trouvé
par son port) sa priorité, le **bridage d'énergie de Windows** et les réglages lus dans sa
ligne de commande (`-t`, `-ngl`, `--n-cpu-moe`, `-c`…). Survolez la jauge `t/s` du bandeau :
elle donne la vitesse d'écriture, celle de **lecture** du prompt et la part reprise du cache.

- Lecture lente avec peu de cache repris : c'est le nombre de jetons relus.
- Lecture et écriture lentes avec un bon cache : c'est la machine ou le lancement. Un script
  comme `lancer-qwen4.ps1` est réglé pour **un** PC (nombre de fils, couches sur la carte
  graphique, experts en RAM) : faites-en une copie réglée pour l'autre PC.
- Windows peut brider (EcoQoS : cœurs lents) un programme dont la console est réduite ou en
  arrière-plan, surtout en mode d'alimentation « Équilibré » sur un portable. Établi lève ce
  bridage pour le modèle qu'il lance ; pour un modèle lancé à la main, cliquez **Pleine vitesse**
  dans `/diagnostic`.

## Ce qui le rend différent

| | Établi | harnais classiques |
|---|---|---|
| **Où vit le modèle** | uniquement `127.0.0.1` (vérifié au démarrage, refusé sinon) | cloud par défaut |
| **Écritures** | *ordre de modification* : diff complet, tampon VISÉ / REFUSÉ, Alt+V / Alt+R | invite de terminal |
| **Retour arrière** | registre des modifications, bouton **Restaurer** par fichier | git à la main |
| **Ce que voit l'IA** | *carte du périmètre* : droits, fichiers lus (●) et modifiés (●), secrets **scellés** (✶) | invisible |
| **Contexte** | *manomètre* : consignes / conversation / outils / avant compaction, sur tout le `-c`, avec le seuil de compaction marqué | opaque |
| **Petits modèles** | 5 *postes* : chacun n'expose que 0 à 6 outils et un prompt court | 20+ outils pour tous |
| **Maths** | outil `calculer` (sympy exact, numpy, figures matplotlib), rendu LaTeX | calcul « de tête » |
| **Pièces** | glisser-déposer ou **Ctrl+V** d'une capture ; le texte des PDF est joint d'office | chemins à taper |
| **Carte des fichiers** | index de vos répertoires (hors du dossier ouvert), définitions rédigées par le modèle, consulté par lui quand il en a besoin ; secrets et zones système jamais indexés | recherche à l'aveugle |
| **Mémoire** | fiche d'état du projet résumée à la fin de chaque session, hors de portée du modèle, visible et corrigeable | aucune, ou un service en ligne |

### Les onglets : avec quels outils (Alt+1 … Alt+6)

Un onglet ne crée pas une autre conversation : il choisit les **outils** que le modèle voit
(moins d'outils, moins d'erreurs pour un petit modèle). On change d'onglet en cours de
route, la conversation continue : Atelier pour corriger, `/atelier vérifie la formule`,
puis `/redaction écris la note`.

| Onglet | Pour | Outils montrés au modèle |
|---|---|---|
| ◆ **Atelier** (défaut) | tout : code, calcul, rédaction, PDF et images | list_files, read_file, search_files, edit_file, create_file, run_command, calculer, read_media |
| ⌘ **Code** | lire, modifier, lancer les tests | list_files, read_file, search_files, edit_file, create_file, run_command |
| ¶ **Rédaction** | écrire et réviser des documents ; ne lance rien | list_files, read_file, search_files, create_file, edit_file, read_media |
| ◎ **Analyse** | PDF, images, dossiers ; **ne modifie rien** | list_files, read_file, search_files, read_media, calculer |
| ∴ **Pensée** | réfléchir longuement (raisonnement long) | aucun |

Avec un petit modèle (7–14 B), préférez les onglets spécialisés à Atelier.

### Les rôles : quel travail faire maintenant (bouton « Rôles » en haut, ou commande /)

Un rôle lance **un seul tour** sur la conversation en cours, avec une consigne fixe et des
outils réduits, puis l'onglet reprend la main. Le texte tapé dans la zone de saisie est
ajouté à la consigne (ex. Planifier + « ajouter une fonction ecart_type »). Aussi en
commande : `/verifier`, `/planifier`, `/resumer`, `/expliquer`, `/relire`, `/retenir`.

| Rôle | Ce que fait le modèle | Peut écrire ? |
|---|---|---|
| ✓ **Vérifier** | relit le dernier travail, **relance** tests et calculs ; rend vérifié / erreurs / risques / non vérifié | non (lance seulement des commandes, soumises au visa) |
| ☰ **Planifier** | explore puis propose un plan d'étapes vérifiables, risques, questions | non |
| ≡ **Résumer** | objectif, fait, décisions, fichiers touchés, reste à faire | non (aucun outil) |
| ? **Expliquer** | explique simplement le dernier résultat ou un fichier | non |
| ✎ **Relire** | relit un texte : fautes, clarté, structure ; corrections proposées, pas appliquées | non |
| ◈ **Retenir** | propose une note ou une nouvelle fiche d'état pour la mémoire du projet | seulement la mémoire, et seulement avec votre visa |

Un rôle ne donne jamais plus de droits que le dossier et les pastilles. **Rôles
personnalisés** : ajoutez-les dans `config/etabli.json`, ils deviennent des boutons :

```json
"roles": [
  { "nom": "Rapporteur", "glyphe": "▤",
    "consigne": "Rédige un compte rendu d'essai : contexte, méthode, résultats chiffrés, limites.",
    "outils": ["list_files", "read_file", "read_media", "calculer"] }
]
```
Outils possibles : list_files, read_file, search_files, read_media, calculer, edit_file,
create_file, run_command (les trois derniers restent soumis au niveau de garde).

### Les skills : des savoir-faire réutilisables (bouton « ✦ Skills » en haut)

Un skill est un fichier `SKILL.md`, au même format que ceux de Claude Code : un en-tête
(`name`, `description` : quand l'utiliser) puis des instructions en Markdown. Un skill de
Claude Code se copie tel quel.

- **Où** : `skills/<nom>/SKILL.md` dans le dossier d'Établi (tous les projets) ou
  `<dossier de travail>/.etabli/skills/<nom>/SKILL.md` (ce projet ; prioritaire à nom égal).
  Exemple fourni : `skills/exemple-rapport`.
- **Activer** : bouton « Skills » puis un clic, `/nom-du-skill` (ou `/skill nom`), ou Ctrl+K. Le skill actif
  s'affiche en pastille au-dessus de la zone de saisie et vaut pour toutes les demandes
  suivantes, jusqu'au ✕, à `/clear` ou au changement de dossier.
- **Le modèle choisit seul** (activé par défaut) : il voit la liste des skills « tous les
  projets » (nom et description) et charge celui qui convient avec l'outil `utiliser_skill`.
  Les skills d'un projet ne lui sont jamais proposés : vous seul les activez. Le fil l'indique.
  Coût : quelques jetons par skill à chaque appel. À couper dans le panneau Skills ou par
  `/skills auto off`.
- **Créer** : « ＋ Nouveau skill » en tête du panneau Skills (ou `/nouveau-skill`) ouvre un
  formulaire pré-rempli : *Quand l'utiliser*, *Étapes*, *Règles à respecter*, *Format du
  résultat*, *Exemple*, *Pièges à éviter*. « Faire compléter par le modèle » transforme
  quelques lignes en skill complet, à relire avant d'enregistrer. « ✎ Modifier » dans le
  même panneau rouvre un skill existant.

Le modèle ne peut pas écrire dans `skills/` (dossier d'Établi). Il peut écrire dans
`.etabli/` d'un dossier ouvert en écriture : c'est pourquoi un skill de projet n'est jamais
proposé au modèle ni activé sans vous.

### Niveaux de garde

- **Prudent** (par défaut) : un ordre à viser pour chaque écriture, commande ou calcul.
- **Équilibré** : les fichiers et les calculs passent seuls ; les commandes demandent.
- **Confiance** : les scripts Python, les tests et les outils courants passent aussi ;
  pip install et les scripts signalés à risque demandent.
- **Auto** : tout ce que la garde laisse passer s'exécute sans demander, pip install dans un
  venv et scripts signalés compris. La garde s'élargit aussi : `python -X …`, `python -m`
  d'un module du projet ou installé, les autres programmes du PATH (node, Rscript, java,
  ffmpeg…) et les `.exe` du dossier. Restent refusés : shells (cmd, PowerShell, bash), curl,
  del et la liste interdite, scripts `.bat`/`.cmd`/`.ps1`, modules réseau dans les scripts
  Python, chemins hors du périmètre. Seules les **suppressions de fichiers** sont demandées
  (script qui appelle `os.remove`, `rmtree`, `unlink`…, ou annulation d'une création), ainsi
  que git qui modifie le dépôt et l'appel à Claude.

La garde reste la même à tous les niveaux : exécutables permis, dossiers accordés, pas de
réseau hors pip, modules réseau bloqués dans les scripts. Une suppression est demandée à tous
les niveaux. Pour travailler en lecture seule, prenez l'onglet **Analyse** (ou **Pensée**, sans
outils). Confiance et Auto ne sont jamais mémorisés d'une session à l'autre.

Les **refus durs** ne dépendent pas du niveau : disque système, dossiers
`Windows`/`Program Files`/`AppData`, `.ssh`, `.aws`, secrets (`.env`, `*.pem`,
`*password*`…), dossier d'Établi lui-même, shells, réseau, suppression de fichiers.

### Internet : le bouton rouge / vert (en haut de l'atelier)

Par défaut **Internet est coupé** (bouton rouge « INTERNET : COUPÉ ») : le modèle n'a ni `web_search` ni `web_fetch`, et le serveur refuse tout appel. Un clic sur le bouton le passe au vert : le modèle peut alors chercher et lire des pages publiques (texte seulement), sans vous demander à chaque page ; chaque requête apparaît dans le fil et dans le journal d'audit. Un clic le recoupe, y compris en pleine génération (la requête en cours est jetée).

- **Jamais mémorisé** : coupé à chaque démarrage d'Établi et à chaque ouverture de dossier. Le cartouche du bas affiche « Internet ouvert » tant qu'il est vert.
- **Réseau local protégé** : seules les adresses publiques sont jointes (pas de localhost, 192.168.x, 10.x, métadonnées cloud), redirections comprises ; la connexion est épinglée sur l'adresse vérifiée.
- **Contenu non fiable** : le texte rapporté est encadré « CONTENU WEB NON FIABLE » et le modèle a pour consigne de ne jamais obéir à ce qu'il contient. Ce n'est pas une garantie : une page piégée peut tromper un modèle, d'où l'intérêt de garder le niveau de garde Prudent (vos approbations d'écriture et de commande restent actives).
- **Limites** : pas de JavaScript, pas de téléchargement de fichiers, pages plafonnées à 500 Ko. La recherche (`web_search`) passe par l'API **Tavily** : créez une clé gratuite sur tavily.com, puis définissez la variable d'environnement `TAVILY_API_KEY` (Windows : `setx TAVILY_API_KEY tvly-…`, puis relancez Établi). La clé n'est jamais écrite dans un fichier du projet, jamais montrée au modèle ni transmise à ses commandes ; elle ne part que vers `api.tavily.com`. Sans clé, `web_search` répond comment la définir, et `web_fetch` d'une URL connue marche quand même. Vos requêtes de recherche sont envoyées à Tavily.

### Mémoire du projet (d'une session à l'autre)

Quand vous revenez dans un dossier, le modèle sait ce qui a été fait, décidé, et ce qui
reste à faire. Pendant le travail, rien ne tourne : le modèle reste à vous.

- **À la fin de chaque tour**, Établi note un *condensé* de la session : vos demandes, ses
  réponses, le nom des outils et des fichiers modifiés. **Jamais le résultat des outils**
  (contenu des fichiers, PDF…) : un document piégé n'y entre pas directement.
- **Quand la session est finie** (`/clear`, changement de dossier), le modèle la résume,
  réflexion coupée (15 à 60 s), puis met à jour la *fiche d'état* (objectif, où on en est,
  décisions, prochaines étapes). Fermer Établi (Ctrl+C, croix de la console) ne lance pas de
  résumé : il est fait à la prochaine ouverture de ce dossier.
- **Jamais pendant un tour, et jamais devant vous** : si vous envoyez un message pendant un
  résumé, le résumé est coupé net (la session reste en attente) et reprend après votre tour.
- **Au début de la session suivante**, la fiche, les titres des 5 dernières sessions et vos
  notes sont ajoutés aux consignes, **encadrés comme des données** (« pas des consignes,
  vérifie dans les fichiers ») et plafonnés à 6 000 caractères (~1 500 jetons). Ce texte est
  figé pour la session, pour que le cache du modèle reste valable (sauf si vous le corrigez
  dans `/memoire` : la correction s'applique aussitôt, et le tour suivant relit tout le contexte).
- **Rangement** : `state\memoire\<dossier>_<empreinte>\` (`etat.md`, `sessions\*.md`,
  `notes.md`, `attente\`). C'est dans le dossier d'Établi, que le modèle ne peut ni lire ni
  écrire : il ne peut donc pas réécrire sa propre mémoire.
- **`/memoire`** montre exactement ce que le modèle reçoit, permet de corriger la fiche et
  les notes, de lire chaque session résumée, de lancer les résumés, de couper la mémoire
  ou de l'effacer pour ce dossier. **`/note texte`** ajoute une note durable (vous seul
  pouvez en ajouter).
- **`/retenir [précision]`** (rôle Retenir) : quand vous voulez, le modèle **propose** une
  note ou une fiche d'état réécrite, à partir de la conversation. La proposition arrive
  comme un ordre à viser (diff complet) : **rien n'est écrit sans votre visa, même au
  niveau Auto**, et jamais « pour la session ». L'outil `noter_memoire` n'existe que dans
  ce rôle : ni les onglets ni les rôles personnalisés ne le voient, donc un document piégé
  lu en Analyse ne peut pas s'en servir.
- Réglages : `"memoire": { "active": true, "max_caracteres": 6000, "sessions": 5 }` dans
  `config/etabli.json`. Active par défaut, y compris depuis Python (`Etabli(…, memoire=False)` pour la couper, ex. en CI).

### Carte des fichiers (où est quoi, hors du dossier ouvert)

Le modèle ne voit que le dossier ouvert. La carte lui dit où se trouvent vos autres projets,
fichiers, bases SQLite et tables, avec une phrase de définition pour chacun.

- **`/carte scan`** (ou « Scanner le dossier ouvert ») ne scanne **que le dossier ouvert**
  dans Établi, la racine du projet, jamais au-delà.
- **`/carte ajouter D:\projets`**, ou son synonyme **`/carte scan D:\projets`** (ou « Ajouter
  et scanner » dans `/carte`, avec Parcourir…), est **le seul moyen de cartographier un
  répertoire en dehors**. Plusieurs d'un coup : `/carte scan D:\projets E:\données
  "D:\Mes documents"` (guillemets si le nom contient un espace) ; les refusés sont signalés,
  les autres sont scannés ensemble. Chacun est inscrit dans la
  liste puis scanné aussitôt ; « Rescanner » sur une ligne de la liste refait la même chose.
  Vous seul choisissez, jamais le modèle. Un répertoire refusé par Établi (disque système,
  `AppData`, dossier d'Établi, disque réseau…) est rejeté.
- **Le scan** tourne en arrière-plan, **sans le modèle**, même pendant un tour ;
  `/carte stop` (« Arrêter le scan ») est sans risque.
  Les fichiers inchangés ne sont pas relus ; les disparus sont retirés. Les **refus durs
  s'appliquent** : dossiers protégés, secrets (`*password*`, `.env`, `*.pem`…), caches et
  environnements (`node_modules`, `.venv`…) ne sont jamais indexés, pas même leur nom.
- **Les définitions sont rédigées par le modèle** : après chaque scan, un lot (50 par
  défaut, `definitions_auto`), puis à la demande (« Faire rédiger ces définitions » ou
  `/carte definir 200`). Ordre : projets, bases, tables, dossiers. Seulement quand le
  modèle est libre ; **un message de votre part l'interrompt**, le lot reprend après votre
  tour. Une définition écrite par vous (✎ dans la recherche) n'est jamais écrasée ; une
  définition dont l'élément a changé est marquée `[à revoir]` et réécrite au lot suivant.
- **Le modèle consulte la carte de lui-même** (outil `carte`, onglets Atelier et Analyse) :
  `chercher` un mot du nom, puis `voir` un chemin. Il reçoit chemins, genres, définitions et
  noms du contenu, **jamais le contenu des fichiers ni des lignes de tables**, et il ne peut
  pas lire ces chemins : il vous les donne, vous ouvrez le dossier si besoin. Carte vide ou
  coupée : l'outil disparaît (0 jeton).
- **Rangement** : `state\carte.db` (hors de portée du modèle). La carte retient le PC qui
  l'a scannée : copiée sur un autre PC, elle est ignorée (le modèle ne la voit pas) jusqu'à
  ce que vous choisissiez dans `/carte` de la **vider** (conseillé) ou de la **garder**.
- **Ligne de commande** (ex. scan nocturne par le Planificateur de tâches) :
  `python start.py carte scan` (rescanne les répertoires déjà inscrits dans la liste), `carte definir --nombre 200`, `carte stats`,
  `carte importer <carte.db du plugin>` (reprend une carte existante et retire ce qu'Établi interdit).
- Réglages : `"carte": { "active": true, "racines": ["D:/"], "definitions_auto": 50 }`.

## Raccourcis

| Touche | Action |
|---|---|
| Entrée / Maj+Entrée | envoyer / aller à la ligne |
| ↑ / ↓ (dans la zone de saisie) | rappeler les messages et commandes déjà tapés, même après avoir fermé Établi (gardés dans `state\historique.json`, 200 au plus). ↑ agit depuis la première ligne, ↓ depuis la dernière ; ↓ après le plus récent rend le brouillon en cours |
| **Alt+V** / **Alt+Maj+V** / **Alt+R** | viser / viser pour la session / refuser l'ordre en attente (V et R seuls marchent aussi hors de la zone de saisie) |
| Échap | arrêter le tour en cours |
| Ctrl+K ou bouton **Commandes** (en haut à droite) | toutes les commandes, rangées par groupe : onglets, garde, conversation, modèle, dossier, affichage |
| bouton **Rôles** (en haut à droite) | la liste des rôles avec leur description ; le texte en cours sert de précision |
| Alt+1…5 | changer d'onglet |
| Ctrl+V | coller une capture d'écran comme pièce |

**Brouillon (réflexion du modèle)** : le cadre suit le texte tant qu'on est en bas ; remontez
pour lire, il ne bouge plus jusqu'à ce que vous redescendiez. Le coin en bas à droite du
cadre (et de celui des sorties de commandes) permet de l'agrandir.

### Commandes `/` (tapez `/` dans la zone de saisie : la liste s'affiche)

| Commande | Effet |
|---|---|
| `/aide` | liste des commandes |
| `/compact [consigne]` | le modèle résume les anciens échanges ; les derniers tours restent tels quels (garde la consigne) |
| `/clear` | nouvelle conversation pour le modèle (le fil reste à l'écran) |
| `/skill <nom>` | active un skill (sans nom : le panneau Skills) |
| `/nouveau-skill` | crée un skill à partir du modèle à remplir |
| `/skills [auto on\|off]` | le panneau Skills ; `auto` : le modèle peut-il choisir un skill seul |
| `/diagnostic` | pourquoi le modèle est lent : machine, serveur du modèle, bridage de Windows, cache (voir plus haut) |
| `/retry` | renvoie la dernière demande (le tour précédent est retiré du contexte) |
| `/stop` | arrête le tour en cours (Échap) |
| `/status`, `/context` | état : modèle, dossier, droits, poste, garde, occupation du contexte, vitesse |
| `/atelier`, `/code`, `/redaction`, `/analyse`, `/pensee` `[demande]` | change d'onglet (la conversation continue), puis envoie la demande éventuelle |
| `/verifier`, `/planifier`, `/resumer`, `/expliquer`, `/relire`, `/retenir` `[précision]` | lance le rôle sur la conversation en cours |
| `/mode atelier\|code\|…` | idem (ancien `/mode ask\|plan\|code` accepté) |
| `/niveau prudent\|equilibre\|confiance\|auto\|oublier` | niveau de garde ; `oublier` efface les « viser pour la session » |
| `/effort vif\|pose\|profond` | effort de réflexion (accepte aussi off, low, high) |
| `/think off\|court\|full` | affichage du brouillon (raisonnement) |
| `/annuler` | restaure la dernière modification de fichier |
| `/carte [scan [dossiers…]\|ajouter <dossiers…>\|stop\|definir [n]]` | carte des fichiers : `scan` seul = dossier ouvert ; `scan` ou `ajouter` suivis de répertoires = ceux-là (inscrits puis scannés) |
| `/memoire`, `/note texte` | voir et corriger la mémoire du projet ; ajouter une note durable |
| `/modele [stop]` | démarre le modèle avec la commande retenue, ou l'arrête |
| `/piece`, `/export`, `/journal`, `/dossier`, `/theme`, `/reglages`, `/exit` | joindre, exporter le carnet, journal d'audit, changer de dossier, thème, palette, fermer |

Un seul tour à la fois : un modèle local ne traite qu'une génération à la fois, donc rien
ne tourne en parallèle d'un tour en cours.

### Droits par fichier (pastilles de l'arborescence)

À gauche de chaque fichier ou dossier, une pastille indique ce que le modèle peut faire :
**L** lecture, **L+É** lecture et écriture, **∅** masqué. Un clic fait tourner :
hérité → L → L+É → ∅ → hérité. Trait plein : règle posée ici ; pointillé : héritée du
dossier parent. On peut ainsi ouvrir un dossier en lecture seule et n'autoriser l'écriture
que sur deux fichiers, ou masquer un sous-dossier entier sauf un fichier. Les règles sont
retenues par dossier dans `config/etabli.json`, hors de portée du modèle. Les fichiers
**scellés** (✶ : secrets, zones système) le restent quoi qu'il arrive. Dans un dossier ouvert
en lecture seule, les commandes (tests…) restent refusées, même si un fichier y est en L+É.

## Sécurité : ce qui est fait (et ce qui ne l'est pas)

**Le noyau** (`noyau/`) est repris de l'ancien harnais « hm », déjà éprouvé (276 tests
d'attaque) : résolution réelle des chemins (jonctions, liens, UNC, ADS, noms
réservés), écritures atomiques avec sauvegarde et contrôle d'empreinte, commandes
sans shell et analysées une à une, journal d'audit expurgé.

**L'interface web locale** ajoute ses propres verrous (`etabli/serveur.py`) :
- écoute sur 127.0.0.1 seulement, en-tête `Host` en liste blanche (contre le DNS rebinding) ;
- clé aléatoire par lancement, échangée contre un cookie `HttpOnly; SameSite=Strict` ;
- chaque action exige `Origin` identique, un en-tête `X-Etabli` et `Sec-Fetch-Site: same-origin`. Aucun CORS ;
- CSP stricte (`script-src 'self'`, rien en ligne, aucune ressource externe ; KaTeX est fourni avec Établi) ;
- **le texte du modèle est traité comme hostile** : le Markdown est construit nœud par nœud,
  jamais via `innerHTML`, et les liens ne sont pas cliquables. Les ordres de
  modification sont dessinés par l'interface, hors du texte du modèle : un PDF
  piégé ne peut donc pas imiter un bouton « Viser ».

**Bac à sable de calcul** : analyse statique (imports en liste blanche, pas de `open`,
`exec`, `getattr`, attributs `_…`), puis un processus `python -I` à part,
environnement vidé, délai de 30 s. Des *audit hooks* y bloquent sous-processus,
réseau, écriture hors du dossier temporaire et lecture des secrets.

**Limites connues, à dire honnêtement** :
- pas de vraie isolation de processus sous Windows sans droits administrateur :
  `run_command` (par exemple `python script.py`) exécute du code avec vos droits.
  C'est pour cela que chaque commande vous est soumise (sauf au niveau Auto) ;
- le bac à sable de calcul est un « meilleur effort », pas une VM ;
- le modèle peut se tromper : relisez les diffs avant de les viser.

## Depuis Python (scripts, CI)

```python
from etabli.api import Etabli

with Etabli(r"D:\projets\banc", poste="atelier", niveau="equilibre") as e:
    r = e.demander("Valeurs propres de [[2,1],[1,3]] ?")
    print(r.texte, r.figures)

# suivre en direct
with Etabli(r"D:\projets\banc", poste="analyse") as e:
    for ev in e.flux("Résume rapport.pdf", pieces=[r"D:\docs\rapport.pdf"]):
        if ev["type"] == "jeton":
            print(ev["texte"], end="", flush=True)
```

Sans fonction `approuver=…`, toute écriture et toute commande sont refusées.
En ligne de commande (lecture seule) :
`python start.py demander "Que fait ce projet ?" --dossier D:\projets\banc`

## Réglages (`config/etabli.json`)

```json
{ "serveur": { "url": "http://127.0.0.1:8083", "silence_flux_s": 180 },
  "interface": { "port": 8787, "navigateur": "app" },
  "agent": { "max_jetons": 16384, "max_jetons_pensee": 24576 },
  "contexte": { "max_jetons_outil": 1800, "max_jetons_piece": 3000, "seuil_compaction": 0.90 } }
```
**Serveur figé.** Si le serveur ne produit plus rien pendant `silence_flux_s` secondes (180 par défaut) au milieu d'une réponse, Établi coupe la connexion, affiche l'erreur avec l'état des slots (`/slots`) et rend la main. Les requêtes courtes (`/props`, `/tokenize`) sont limitées à 20 s.

**Compaction.** La taille du contexte est lue sur le serveur (le `-c` du lancement), pas fixée
dans Établi. Quand le contexte réellement occupé dépasse `seuil_compaction` (90 % du `-c` par
défaut), Établi compacte avant d'envoyer la requête suivante. Le compte inclut les définitions
d'outils et le gabarit de chat, recalés à chaque réponse sur le nombre de jetons que le serveur
a vraiment lus. Le modèle résume les anciens échanges (demandes, décisions, fichiers touchés,
résultats, suite) ; le résumé prend place dans les consignes de tête, les derniers tours et la
demande en cours restent tels quels. Si le résumé échoue, un journal mécanique le remplace.
`/clear` efface aussi le résumé.
**Longs travaux.** Un tour peut enchaîner jusqu'à 1 000 étapes et 3 000 appels d'outils
(`agent.max_iterations`, `agent.max_outils`) ; au-delà, écrivez « continue ». Une commande
lancée par le modèle dure au plus 30 min par défaut ; pour un programme long, le modèle
demande une durée (`timeout_s`, jusqu'à 4 h : `commands.timeout_s` et `commands.timeout_max_s`
dans `config/security.json`), affichée dans l'ordre de commande. `/stop` arrête aussi la
commande en cours. `serveur.timeout_s` (30 min) est le silence maximal toléré du serveur du
modèle, par exemple pendant la lecture d'un très long prompt ; `/stop` reste entendu pendant
cette attente.

**Pendant un tour.** On peut toujours écrire au modèle : le message attend et le modèle le lit
à sa prochaine étape (« lu par le modèle »). S'il attend la fin d'un programme, il répond tout
de suite en aparté, d'après la conversation et les dernières lignes du programme, puis relit
le message à la reprise. Un message arrivé après la fin du tour devient le tour suivant ;
`/stop` annule les messages en attente. Un programme lancé par le modèle s'affiche en direct
(durée, sortie) avec un bouton « Arrêter ce programme », qui l'arrête seul : le modèle reprend
avec ce que le programme a produit.

`max_jetons` plafonne chaque réponse (raisonnement compris), et jamais au-delà de la place
libre dans le contexte. Si une réponse est coupée au milieu d'un fichier, le modèle en est
averti et écrit le fichier en plusieurs fois au lieu de le raccourcir.
Option ponctuelle : `START.bat --modele http://127.0.0.1:8080`.
`"navigateur": "defaut"` ouvre le navigateur habituel au lieu d'une fenêtre d'application.

## Organisation

```
START.bat, start.py        lanceur Windows / point d'entrée
etabli/                    session, postes, calcul, pièces, mémoire, carte, serveur web, API Python
etabli/static/             interface (HTML/CSS/JS sans framework, KaTeX fourni)
noyau/                     sécurité éprouvée : policy, cmdguard, fileops, approval, audit, llm, context, media
config/                    security.json (refus durs), etabli.json (vos réglages)
tests/                     60 tests Établi (serveur, bac à sable, tours complets) + faux llama.cpp scénarisé
tests_noyau/               276 tests du noyau
state/                     audit.jsonl, sauvegardes, memoire/ et carte.db (jamais accessibles au modèle)
```

Tests : `python -m unittest discover -s tests` (110 tests) puis `python -m unittest discover -s tests_noyau` (335).
Démo sans modèle : `python tests\faux_llama.py --port 8099 --demo D:\etabli-demo`, puis
`START.bat D:\etabli-demo --modele http://127.0.0.1:8099`.

## Licence

MIT (voir `LICENSE`) : libre de réutiliser, modifier et redistribuer, en gardant la mention
de copyright. KaTeX, fourni dans `etabli/static/vendor/`, garde sa propre licence MIT (`KATEX-LICENSE.txt`).
