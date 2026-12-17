# Skills dans Établi — design

## Intention
Capitaliser des savoir-faire réutilisables (« analyse stat comme moi », « rapport DV3F »…)
que le modèle local (Qwen4) applique sans qu'on retape la consigne. On doit pouvoir les
**appeler** facilement depuis le harnais et les **créer** depuis le harnais, à partir d'un
modèle qui guide vers un skill efficace.

## Objectifs
- Format `SKILL.md` compatible Claude Code (frontmatter `name`, `description`, puis le corps
  en Markdown) : un skill Claude Code existant se copie tel quel.
- Deux emplacements : `skills/<nom>/SKILL.md` dans le dossier d'Établi (pour tous les
  projets) et `<dossier de travail>/.etabli/skills/<nom>/SKILL.md` (propres au projet ;
  le skill du projet l'emporte à nom égal).
- Appel : bouton « Skills » à côté de « Rôles » (palette filtrée), commande `/nom-du-skill`
  dans la saisie, entrée dans Ctrl+K.
- Un skill activé devient une **pastille au-dessus de la zone de saisie** et reste actif sur
  les tours suivants jusqu'au clic sur ✕ (contrairement aux rôles, valables un seul tour).
  Plusieurs skills peuvent être actifs à la fois.
- Création : bouton « ＋ Nouveau skill » en **première ligne du panneau Skills** (ouvert par
  le bouton « Skills » de l'en-tête), aussi `/nouveau-skill` et Ctrl+K. Il ouvre un formulaire
  pré-rempli : nom, description « quand l'utiliser », portée (tous les projets / ce projet),
  puis un corps modèle avec les sections *Quand l'utiliser*, *Étapes*, *Règles à respecter*,
  *Format du résultat*, *Exemple*, *Pièges à éviter*, chacune avec une consigne courte en
  commentaire. Le même formulaire sert à modifier un skill existant.
- Bouton « Faire compléter par le modèle » : à partir de ce que l'utilisateur a tapé, le
  modèle propose un skill complet dans le formulaire ; rien n'est enregistré sans le clic
  « Enregistrer ».

## Ce que voit le modèle
- Skills actifs : leur corps est ajouté aux consignes système (comme la consigne d'un rôle),
  sous un titre « Skill actif : <nom> », borné en taille (≈ 6000 caractères par skill).
- Option `skills.proposer_au_modele` (**activée par défaut**, décision de l'utilisateur ;
  désactivable par un interrupteur en bas du panneau Skills, mémorisé dans
  `config/etabli.json`, et par `/skills auto off|on`) : les consignes listent les skills disponibles (nom +
  description sur une ligne) et le modèle dispose d'un outil en lecture `utiliser_skill(nom)`
  qui charge le corps d'un skill. C'est ainsi que Qwen4 choisit un skill seul.

## Non-objectifs
- Pas de scripts ni de fichiers annexes exécutés par un skill (seul `SKILL.md` est lu ;
  les fichiers voisins sont ignorés pour l'instant).
- Les rôles ne changent pas.
- Pas de place de marché ni de synchronisation : les skills du harnais suivent git.

## Contraintes
- Le serveur écrit les fichiers de skill (route d'API), jamais le modèle par ses outils.
- Un skill de projet vient d'un dossier que le modèle ou un tiers peut avoir écrit : il
  n'est **jamais** activé tout seul ni proposé au modèle (liste automatique et outil
  `utiliser_skill` : skills globaux seulement) ; il n'arrive au modèle que si l'utilisateur
  l'active (décision prise à la relecture).
- Nom de skill : `[a-z0-9-]`, 40 caractères au plus ; pas de chemin.
- Les skills actifs sont conservés par la compaction (ils vivent dans les consignes, pas
  dans l'historique) et vidés par `/clear` ou au changement de dossier.
- Pas de dépendance nouvelle.

## Approches considérées
1. **Fichiers `SKILL.md` + pastilles persistantes (retenue)** : compatible Claude Code,
   lisible et versionnable, coût en jetons maîtrisé.
2. Étendre les rôles personnalisés de `config/etabli.json` : déjà en place, mais un rôle
   vaut un tour, réduit les outils et se prête mal à un long texte ; pas de compatibilité
   Claude Code.
3. Liste toujours présentée au modèle (comme Claude Code) : choix automatique par Qwen4,
   au prix de quelques jetons par skill à chaque appel ; retenue comme option activée par
   défaut et désactivable (choix de l'utilisateur).

## Laissé au constructeur
- Disposition exacte du formulaire et des pastilles (dans le style actuel d'Établi).
- Le texte exact du modèle de `SKILL.md` et de la consigne « compléter par le modèle ».
- Un skill d'exemple livré dans `skills/` pour montrer le format.
