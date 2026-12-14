"""etabli.nouveau_pc : un dossier d'Établi copié sur un autre PC repart d'une page blanche.

state/ (carte des fichiers, mémoire des projets, journal, sauvegardes) et une partie de
config/etabli.json (dossiers récents, droits par fichier, répertoires de la carte,
commande du modèle) décrivent le PC où ils ont été faits. Au démarrage, Établi compare
le PC courant à celui inscrit dans state/machine.json :

- même PC : rien ;
- PC renommé (même identifiant Windows) : on met le nom à jour, la carte est gardée ;
- autre PC : state/ est **déplacé** (jamais effacé) vers state.ancien-<PC>-<date>/,
  config/etabli.json est copié vers config/etabli.ancien-<PC>.json, puis ses réglages
  propres au PC sont remis à zéro. Le premier scan de la carte et la première mémoire
  partent ainsi de rien.

L'identifiant est le MachineGuid de Windows (lisible sans droits administrateur) ; le
nom du PC sert de repli et de libellé.
"""
import json
import os
import platform
import shutil
import sqlite3
import time

FICHIER = "machine.json"
CLES_PC = ("recents", "perimetres", "lanceur", "environnements")          # + carte.racines


def identite():
    """{"id", "nom"} du PC courant."""
    nom = (os.environ.get("COMPUTERNAME") or platform.node() or "inconnu").strip().upper()
    guid = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                            0, winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)) as k:
            guid = str(winreg.QueryValueEx(k, "MachineGuid")[0]).strip().lower()
    except (ImportError, OSError):
        pass
    return {"id": guid or "nom:" + nom, "nom": nom}


def _lire(etat_dir):
    try:
        with open(os.path.join(etat_dir, FICHIER), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and d.get("id") else None
    except (OSError, ValueError):
        return None


def _ecrire(etat_dir, ident):
    os.makedirs(etat_dir, exist_ok=True)
    with open(os.path.join(etat_dir, FICHIER), "w", encoding="utf-8") as f:
        json.dump({**ident, "depuis": time.strftime("%Y-%m-%d %H:%M")}, f, ensure_ascii=False, indent=2)


def _machine_de_la_carte(etat_dir):
    """Nom du PC inscrit dans state/carte.db (état d'avant machine.json), ou None."""
    chemin = os.path.join(etat_dir, "carte.db")
    if not os.path.isfile(chemin):
        return None
    try:
        con = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True, timeout=5)
        try:
            r = con.execute("SELECT valeur FROM meta WHERE cle='machine'").fetchone()
            return r[0] if r else None
        finally:
            con.close()
    except sqlite3.Error:
        return None


def _a_du_contenu(etat_dir):
    try:
        return any(n != FICHIER for n in os.listdir(etat_dir))
    except OSError:
        return False


def _renommer_carte(etat_dir, nom):
    chemin = os.path.join(etat_dir, "carte.db")
    if not os.path.isfile(chemin):
        return
    try:
        con = sqlite3.connect(chemin, timeout=5)
        try:
            con.execute("CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, valeur TEXT)")
            con.execute("INSERT OR REPLACE INTO meta VALUES ('machine', ?)", (nom,))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error:
        pass


def _nom_libre(base):
    if not os.path.exists(base):
        return base
    k = 2
    while os.path.exists(f"{base}-{k}"):
        k += 1
    return f"{base}-{k}"


def _sur(nom):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in nom)[:40] or "PC"


def _reinitialiser_config(racine, ancien_nom):
    """Copie config/etabli.json puis retire ce qui décrit l'ancien PC. Renvoie la copie."""
    chemin = os.path.join(racine, "config", "etabli.json")
    if not os.path.isfile(chemin):
        return None
    copie = _nom_libre(os.path.join(racine, "config", f"etabli.ancien-{_sur(ancien_nom)}.json"))
    shutil.copy2(chemin, copie)
    try:
        with open(chemin, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return copie
    if isinstance(data, dict):
        for k in CLES_PC:
            data.pop(k, None)
        if isinstance(data.get("carte"), dict):
            data["carte"].pop("racines", None)
        tmp = chemin + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, chemin)
    return copie


def archiver(racine, etat_dir, ancien_nom, ident=None):
    """Page blanche : state/ déplacé, réglages du PC retirés de la config. Ne supprime rien."""
    ident = ident or identite()
    archive = None
    if os.path.isdir(etat_dir) and _a_du_contenu(etat_dir):
        archive = _nom_libre(f"{etat_dir}.ancien-{_sur(ancien_nom)}-{time.strftime('%Y%m%d')}")
        try:
            os.replace(etat_dir, archive)
        except OSError as e:
            # fichier tenu ouvert (antivirus qui scanne la copie…) : rien n'est changé, on
            # réessaiera au prochain démarrage ; la carte garde sa propre protection
            return {"ancien_pc": ancien_nom, "archive": None, "config_archivee": None,
                    "erreur": f"state\\ n'a pas pu être déplacé ({e.strerror or e}) : "
                              "fermez ce qui l'utilise et relancez Établi"}
    copie_cfg = _reinitialiser_config(racine, ancien_nom)
    _ecrire(etat_dir, ident)
    return {"ancien_pc": ancien_nom, "archive": archive, "config_archivee": copie_cfg}


def verifier(racine, etat_dir):
    """À appeler au démarrage, AVANT de charger la config et d'ouvrir l'atelier.
    Renvoie None (même PC) ou le compte rendu de la remise à zéro."""
    ici = identite()
    connu = _lire(etat_dir)
    if connu is None:
        nom_carte = _machine_de_la_carte(etat_dir)
        if nom_carte and nom_carte != ici["nom"]:
            # état d'avant machine.json, fait ailleurs : la carte porte le nom de l'autre PC
            return archiver(racine, etat_dir, nom_carte, ici)
        _ecrire(etat_dir, ici)                       # premier démarrage, ou état fait ici
        return None
    if connu["id"] == ici["id"]:
        if connu.get("nom") != ici["nom"]:           # PC renommé : même machine
            _renommer_carte(etat_dir, ici["nom"])
            _ecrire(etat_dir, ici)
        return None
    return archiver(racine, etat_dir, connu.get("nom") or "inconnu", ici)
