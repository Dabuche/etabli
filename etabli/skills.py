"""etabli.skills : savoir-faire réutilisables, au format SKILL.md de Claude Code.

Un skill est un fichier <nom>/SKILL.md : un en-tête (name, description) puis des
instructions en Markdown. Deux emplacements :
- <dossier d'Établi>/skills/ : pour tous les projets (portée « global ») ;
- <dossier de travail>/.etabli/skills/ : propres au projet (portée « projet »),
  prioritaires à nom égal.
Seul le serveur écrit ces fichiers, jamais le modèle par ses outils.
"""
import os
import re

NOM_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MAX_CORPS = 6000           # caractères du corps injectés dans les consignes
MAX_DESC = 200
PORTEES = ("global", "projet")

MODELE = """## Quand l'utiliser
<!-- Les demandes ou situations qui doivent déclencher ce skill, et celles qui ne le doivent pas. -->

## Étapes
<!-- La marche à suivre, numérotée. Une action vérifiable par étape ; nomme les outils à utiliser
     (read_file, calculer, run_command…) et les fichiers à lire en premier. -->
1.
2.
3.

## Règles à respecter
<!-- Ce qui est obligatoire ou interdit : conventions, bibliothèques, style, unités, langue. -->
-

## Format du résultat
<!-- Ce que la réponse finale doit contenir et dans quel ordre (titres, tableau, fichier créé…). -->

## Exemple
<!-- Une demande typique et l'allure de la bonne réponse, en quelques lignes. -->

## Pièges à éviter
<!-- Les erreurs déjà vues, les cas limites, ce qu'il ne faut pas supposer. -->
-
"""


def _dossier(racine, workspace, portee):
    if portee == "global":
        return os.path.join(racine, "skills")
    return os.path.join(workspace, ".etabli", "skills") if workspace else None


def _une_ligne(t, n):
    return " ".join(str(t or "").split())[:n]


def lire(chemin):
    """{"nom", "description", "corps"} d'un SKILL.md, ou None s'il est illisible."""
    try:
        with open(chemin, encoding="utf-8-sig", errors="replace") as f:
            texte = f.read()
    except OSError:
        return None
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    entete = {}
    m = re.match(r"---\n(.*?)\n---[ \t]*(?:\n|$)", texte, re.S)
    if m:
        for ligne in m.group(1).split("\n"):
            k, sep, v = ligne.partition(":")
            if sep and k.strip() in ("name", "description"):
                entete[k.strip()] = v.strip().strip("\"'")
        texte = texte[m.end():]
    nom = entete.get("name") or os.path.basename(os.path.dirname(chemin))
    return {"nom": nom, "description": _une_ligne(entete.get("description"), MAX_DESC),
            "corps": texte.strip()[:MAX_CORPS]}


def lister(racine, workspace):
    """Skills disponibles, triés par nom ; un skill du projet masque le global du même nom."""
    trouves = {}
    for portee in PORTEES:                      # le projet en dernier : il l'emporte
        d = _dossier(racine, workspace, portee)
        if not d or not os.path.isdir(d):
            continue
        for nom in os.listdir(d):
            chemin = os.path.join(d, nom, "SKILL.md")
            if not NOM_RE.match(nom) or not os.path.isfile(chemin):
                continue
            s = lire(chemin)
            if s is not None:
                trouves[nom] = {"nom": nom, "description": s["description"], "portee": portee, "chemin": chemin}
    return [trouves[k] for k in sorted(trouves)]


def trouver(racine, workspace, nom):
    """Le skill `nom` avec son corps, ou None."""
    if not isinstance(nom, str) or not NOM_RE.match(nom):
        return None
    for s in lister(racine, workspace):
        if s["nom"] == nom:
            contenu = lire(s["chemin"])
            return {**s, "description": contenu["description"], "corps": contenu["corps"]} if contenu else None
    return None


def texte_fichier(nom, description, corps):
    return f"---\nname: {nom}\ndescription: {_une_ligne(description, MAX_DESC)}\n---\n\n{str(corps or '').strip()}\n"


def enregistrer(racine, workspace, nom, description, corps, portee):
    """Écrit (ou remplace) le SKILL.md ; renvoie l'entrée de liste du skill."""
    nom = str(nom or "")
    if not NOM_RE.match(nom):
        raise ValueError("nom de skill : minuscules, chiffres et tirets, 40 caractères au plus (ex. rapport-dv3f)")
    if not _une_ligne(description, MAX_DESC):
        raise ValueError("description : dites en une phrase quand utiliser ce skill")
    if portee not in PORTEES:
        raise ValueError("portée : global ou projet")
    d = _dossier(racine, workspace, portee)
    if d is None:
        raise ValueError("portée projet : ouvrez d'abord un dossier de travail")
    os.makedirs(os.path.join(d, nom), exist_ok=True)
    chemin = os.path.join(d, nom, "SKILL.md")
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(texte_fichier(nom, description, corps))
    os.replace(tmp, chemin)
    return {"nom": nom, "description": _une_ligne(description, MAX_DESC), "portee": portee, "chemin": chemin}
