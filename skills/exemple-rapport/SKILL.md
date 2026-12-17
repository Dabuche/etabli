---
name: exemple-rapport
description: Rédiger une note de synthèse d'une page à partir des fichiers d'un dossier (exemple de skill à copier)
---

## Quand l'utiliser
- L'utilisateur demande une synthèse, un bilan ou une note sur le contenu du dossier.
- Pas pour résumer la conversation (rôle Résumer) ni pour relire un texte existant (rôle Relire).

## Étapes
1. list_files pour voir ce que contient le dossier ; repère les fichiers .md, .txt, .csv et les PDF.
2. Lis les fichiers utiles (read_file, read_media pour les PDF), du plus récent au plus ancien.
3. Note pour chaque fichier l'idée principale et un chiffre ou un fait vérifiable.
4. Rédige la note, puis relis-la en vérifiant chaque chiffre dans sa source.

## Règles à respecter
- Une page au plus : 5 sections courtes.
- Chaque fait porte sa source entre crochets, ex. [bilan.md] ou [rapport.pdf p.3].
- N'invente rien : ce qui manque est écrit « non trouvé dans le dossier ».

## Format du résultat
1. **Objet** (1 phrase)
2. **Ce qu'il faut retenir** (3 à 5 puces)
3. **Chiffres clés** (tableau : indicateur, valeur, source)
4. **Points ouverts**
5. **Sources consultées**

## Exemple
Demande : « fais-moi une synthèse du dossier ».
Réponse : la note ci-dessus, avec 3 puces, un tableau de 4 lignes et la liste des 6 fichiers lus.

## Pièges à éviter
- Lire un seul fichier et généraliser.
- Recopier de longs passages au lieu de synthétiser.
- Oublier de dire quels fichiers n'ont pas pu être lus.
