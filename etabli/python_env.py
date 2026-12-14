"""etabli.python_env : quel Python le modèle utilise dans un dossier de travail.

Trois modes, choisis par l'utilisateur à l'ouverture et retenus pour chaque dossier :

- « sien »     : le modèle se débrouille. S'il a déjà créé un venv dans le dossier
                 (.venv, venv…), on le lui signale pour qu'il le réutilise au lieu
                 d'en recréer un.
- « utiliser » : un environnement existant (venv ou conda, ou un python.exe) est
                 déclaré pour la session. Installer des paquets dedans est permis
                 seulement si l'utilisateur l'a coché.
- « copier »   : l'environnement est d'abord copié dans le dossier de travail
                 (.venv-etabli) ; le modèle travaille et installe dans la copie,
                 l'original n'est jamais touché. Une copie existante est réutilisée.

Copie : conda -> `conda create --clone --offline` ; venv -> nouveau venv sur le même
Python de base puis copie de site-packages ; Python système -> venv qui voit ses paquets
(--system-site-packages). Rien ici n'est accessible au modèle.
"""
import configparser
import os
import shutil
import subprocess
import sys

MODES = ("sien", "utiliser", "copier")
NOM_COPIE = ".venv-etabli"
NOMS_VENV = (".venv", "venv", "env", ".env-py", NOM_COPIE)
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _python_de(dossier):
    for rel in (("Scripts", "python.exe"), ("python.exe",), ("bin", "python"), ("bin", "python3")):
        p = os.path.join(dossier, *rel)
        if os.path.isfile(p):
            return p
    return None


def genre_de(dossier):
    if os.path.isfile(os.path.join(dossier, "pyvenv.cfg")):
        return "venv"
    if os.path.isdir(os.path.join(dossier, "conda-meta")):
        return "conda"
    return "python"


def bases_conda():
    """Dossiers d'installation d'Anaconda / Miniconda trouvés sur ce PC."""
    from .lanceur import chercher_conda
    bases = []
    act = chercher_conda()
    if act:
        bases.append(os.path.dirname(os.path.dirname(act)))
    for v in ("CONDA_PREFIX", "CONDA_ROOT"):
        p = os.environ.get(v)
        if p and os.path.isdir(os.path.join(p, "conda-meta")):
            # CONDA_PREFIX peut être un env : remonter à la base
            base = os.path.dirname(os.path.dirname(p)) if os.path.basename(os.path.dirname(p)) == "envs" else p
            bases.append(base)
    vus, out = set(), []
    for b in bases:
        k = os.path.normcase(os.path.realpath(b))
        if k not in vus and os.path.isdir(b):
            vus.add(k)
            out.append(b)
    return out


def environnements_conda():
    """[(nom, dossier)] : bases, envs/*, et ~/.conda/environments.txt."""
    out = []
    for b in bases_conda():
        out.append((os.path.basename(b), b))
        envs = os.path.join(b, "envs")
        if os.path.isdir(envs):
            for n in sorted(os.listdir(envs)):
                d = os.path.join(envs, n)
                if os.path.isdir(os.path.join(d, "conda-meta")):
                    out.append((n, d))
    try:
        with open(os.path.join(os.path.expanduser("~"), ".conda", "environments.txt"), encoding="utf-8") as f:
            for ligne in f:
                d = ligne.strip()
                if d and os.path.isdir(os.path.join(d, "conda-meta")):
                    out.append((os.path.basename(d), d))
    except OSError:
        pass
    vus, uniques = set(), []
    for n, d in out:
        k = os.path.normcase(os.path.realpath(d))
        if k not in vus:
            vus.add(k)
            uniques.append((n, d))
    return uniques


def venvs_du_dossier(workspace):
    """Venvs déjà présents dans le dossier (premier niveau, plus .venv-etabli)."""
    out = []
    if not workspace or not os.path.isdir(workspace):
        return out
    try:
        noms = os.listdir(workspace)
    except OSError:
        return out
    for n in sorted(noms, key=lambda x: (x not in NOMS_VENV, x.lower())):
        d = os.path.join(workspace, n)
        if os.path.isfile(os.path.join(d, "pyvenv.cfg")):
            py = _python_de(d)
            if py:
                out.append({"nom": n, "dossier": d, "python": py})
    return out


def resoudre(source):
    """Chemin d'un python.exe, d'un dossier d'environnement ou nom d'un env conda
    -> {"python", "dossier", "genre"}. Lève ValueError (message lisible)."""
    s = str(source or "").strip().strip('"')
    if not s:
        raise ValueError("environnement Python : indiquez un dossier, un python.exe ou un nom d'env conda")
    if os.path.isfile(s):
        if os.path.splitext(os.path.basename(s))[0].lower() not in ("python", "python3"):
            raise ValueError("seul python.exe est accepté comme interpréteur")
        py = os.path.realpath(s)
        d = os.path.dirname(py)
        if os.path.basename(d).lower() in ("scripts", "bin"):
            d = os.path.dirname(d)
        return {"python": py, "dossier": d, "genre": genre_de(d)}
    if os.path.isdir(s):
        py = _python_de(s)
        if not py:
            raise ValueError(f"aucun python.exe dans {s}")
        d = os.path.realpath(s)
        return {"python": os.path.realpath(py), "dossier": d, "genre": genre_de(d)}
    if not any(c in s for c in "\\/:"):
        for n, d in environnements_conda():
            if n.lower() == s.lower():
                py = _python_de(d)
                if py:
                    return {"python": os.path.realpath(py), "dossier": os.path.realpath(d), "genre": "conda"}
        raise ValueError(f"environnement conda « {s} » introuvable sur ce PC")
    raise ValueError(f"introuvable : {s}")


def proposes(workspace=None):
    """Environnements connus, pour la liste de l'interface."""
    out = [{"libelle": f"conda : {n}", "valeur": n if os.path.basename(d) == n else d, "genre": "conda"}
           for n, d in environnements_conda()]
    for v in venvs_du_dossier(workspace):
        out.append({"libelle": f"venv du dossier : {v['nom']}", "valeur": v["dossier"], "genre": "venv"})
    return out


def chemins_conda(dossier):
    """Dossiers à mettre en tête du PATH pour un python conda non « activé »."""
    rel = ("", r"Library\mingw-w64\bin", r"Library\usr\bin", r"Library\bin", "Scripts")
    return [os.path.join(dossier, r) if r else dossier for r in rel
            if os.path.isdir(os.path.join(dossier, r) if r else dossier)]


# --------------------------------------------------------------------- copie

def _conda_exe():
    for b in bases_conda():
        for rel in (r"Scripts\conda.exe", r"condabin\conda.bat", r"Library\bin\conda.bat"):
            p = os.path.join(b, rel)
            if os.path.isfile(p):
                return p
    return shutil.which("conda")


def _home_venv(dossier):
    """Python de base d'un venv (clé « home » de pyvenv.cfg)."""
    cp = configparser.ConfigParser()
    try:
        with open(os.path.join(dossier, "pyvenv.cfg"), encoding="utf-8") as f:
            cp.read_string("[v]\n" + f.read())
    except OSError:
        return None
    home = cp.get("v", "home", fallback="").strip()
    py = os.path.join(home, "python.exe" if sys.platform == "win32" else "python3")
    return py if os.path.isfile(py) else None


def _site_packages(dossier):
    for rel in (("Lib", "site-packages"),):
        p = os.path.join(dossier, *rel)
        if os.path.isdir(p):
            return p
    lib = os.path.join(dossier, "lib")
    if os.path.isdir(lib):
        for n in os.listdir(lib):
            p = os.path.join(lib, n, "site-packages")
            if n.startswith("python") and os.path.isdir(p):
                return p
    return None


def _lancer(argv, timeout=3600):
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=_NO_WINDOW, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        dernier = ((r.stderr or r.stdout or "").strip().splitlines() or ["?"])[-1]
        raise ValueError(f"copie impossible : {dernier[:300]}")


def copier(env, workspace, publier=lambda msg: None):
    """Copie `env` (résolu) dans workspace/.venv-etabli. Réutilise une copie existante.
    Renvoie l'environnement de la copie."""
    dest = os.path.join(workspace, NOM_COPIE)
    if os.path.isdir(dest):
        py = _python_de(dest)
        if not py:
            raise ValueError(f"{dest} existe mais ne contient pas de python.exe : renommez-le")
        return {"python": os.path.realpath(py), "dossier": os.path.realpath(dest), "genre": genre_de(dest),
                "reutilisee": True}
    g = env["genre"]
    if g == "conda":
        conda = _conda_exe()
        if not conda:
            raise ValueError("conda introuvable : impossible de cloner cet environnement")
        publier("clonage conda (hors ligne)…")
        argv = [conda, "create", "-y", "-q", "--offline", "-p", dest, "--clone", env["dossier"]]
        if conda.lower().endswith(".bat"):
            argv = ["cmd.exe", "/c"] + argv
        _lancer(argv)
    elif g == "venv":
        base = _home_venv(env["dossier"])
        if not base:
            raise ValueError("Python de base de ce venv introuvable (pyvenv.cfg, clé home)")
        publier("création du venv…")
        _lancer([base, "-m", "venv", dest])
        src, cible = _site_packages(env["dossier"]), _site_packages(dest)
        if src and cible:
            publier("copie des paquets…")
            shutil.copytree(src, cible, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
    else:
        publier("création d'un venv qui voit les paquets de ce Python…")
        _lancer([env["python"], "-m", "venv", "--system-site-packages", dest])
    py = _python_de(dest)
    if not py:
        raise ValueError("la copie n'a pas produit de python.exe")
    try:                                   # un clone conda n'en écrit pas : git ne doit pas le voir
        with open(os.path.join(dest, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("# copie d'environnement faite par Établi\n*\n")
    except OSError:
        pass
    return {"python": os.path.realpath(py), "dossier": os.path.realpath(dest), "genre": genre_de(dest),
            "reutilisee": False}


# --------------------------------------------------------------------- consigne au modèle

def _rel(chemin, workspace):
    try:
        r = os.path.relpath(chemin, workspace)
        return chemin if r.startswith("..") else r
    except ValueError:
        return chemin


def consigne(reglage, actif, workspace):
    """Paragraphe ajouté aux consignes du modèle (figé pour la session)."""
    mode = (reglage or {}).get("mode", "sien")
    if mode == "sien" or not actif:
        venvs = venvs_du_dossier(workspace)
        if not venvs:
            return ""
        py = _rel(venvs[0]["python"], workspace)
        return ("\n\nPython : un environnement existe déjà dans le dossier : `" + py + "`. "
                "Utilise-le (`" + py + " script.py`, `" + py + " -m pip install paquet`) ; "
                "n'en crée pas un autre.")
    py = _rel(actif["python"], workspace)
    texte = (f"\n\nPython : utilise `{py}` pour tout ({actif['genre']}"
             + (", copie de travail dans le dossier" if mode == "copier" else ", environnement de l'utilisateur")
             + "). Ne crée pas de venv : cette consigne remplace l'exemple `python -m venv`.")
    if mode == "copier" or reglage.get("installer"):
        texte += f" Tu peux y installer des paquets : `{py} -m pip install paquet`."
    else:
        texte += " N'y installe rien : l'utilisateur ne l'a pas permis (pip install sera refusé)."
    return texte
