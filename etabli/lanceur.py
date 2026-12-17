"""etabli.lanceur : démarre le serveur du modèle (llama.cpp) depuis Établi.

La commande est tapée par l'utilisateur dans l'interface et mémorisée dans
config/etabli.json. Le modèle n'y a jamais accès : ce n'est pas un outil.
Elle s'ouvre dans une console Windows réduite, indépendante d'Établi : fermer
Établi laisse le modèle allumé ; fermer la console l'arrête.
"""
import os
import re
import shlex
import subprocess
import sys
import threading
import time

INTERPRETEURS = ("auto", "powershell", "cmd", "anaconda")
DELAI_CHARGEMENT = 600          # s : un gros modèle sur disque lent peut être long
PERIODE = 2.0                   # s entre deux sondages

_CREATE_NEW_CONSOLE = 0x00000010
_CREATE_NO_WINDOW = 0x08000000
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000
_SW_SHOWMINNOACTIVE = 7


def _premier_mot(commande):
    c = commande.strip()
    if c.startswith(("'", '"')):
        fin = c.find(c[0], 1)
        return c[1:fin] if fin > 0 else c[1:]
    try:
        return shlex.split(c, posix=False)[0]
    except (ValueError, IndexError):
        return c.split()[0] if c.split() else ""


def deviner(commande):
    """Interpréteur adapté à la commande : .ps1 -> PowerShell, sinon cmd."""
    return "powershell" if _premier_mot(commande).lower().endswith(".ps1") else "cmd"


def chercher_conda():
    """Chemin de activate.bat d'Anaconda ou Miniconda, ou None."""
    bases = [os.environ.get(v, "") for v in ("USERPROFILE", "ProgramData", "LOCALAPPDATA")]
    noms = ("anaconda3", "miniconda3", "Anaconda3", "Miniconda3", "miniforge3")
    for b in filter(None, bases):
        for n in noms:
            for sous in (n, os.path.join("Continuum", n)):
                p = os.path.join(b, sous, "Scripts", "activate.bat")
                if os.path.isfile(p):
                    return p
    return None


_RE_PORT = re.compile(r"(?i)(?<![\w-])(--port|-Port)(\s+|=)(\d{1,5})\b")


def _script_a_param_port(chemin):
    """Vrai si le script PowerShell déclare un paramètre $Port."""
    try:
        with open(chemin, encoding="utf-8-sig", errors="replace") as f:
            debut = f.read(20000)
    except OSError:
        return False
    return re.search(r"(?is)\bparam\s*\(.*?\$Port\b", debut) is not None


def avec_port(commande, port):
    """Met le port choisi dans la commande. Renvoie (commande, appliqué ?) :
    {port} est remplacé ; sinon la valeur de --port / -Port ; sinon -Port est ajouté
    à un script .ps1 qui déclare ce paramètre, --port à llama-server. Jamais d'ajout
    à l'aveugle : un autre script peut ne pas connaître l'option."""
    c = str(commande or "")
    if port is None:
        return c, True
    if "{port}" in c:
        return c.replace("{port}", str(int(port))), True
    if _RE_PORT.search(c):
        return _RE_PORT.sub(lambda m: f"{m.group(1)}{m.group(2)}{int(port)}", c, count=1), True
    mot = _premier_mot(c)
    nom = os.path.basename(mot).lower()
    if nom.endswith(".ps1") and _script_a_param_port(mot):
        return f"{c} -Port {int(port)}", True
    if nom in ("llama-server", "llama-server.exe"):
        return f"{c} --port {int(port)}", True
    return c, False


def port_de(commande):
    """Port écrit dans la commande (--port / -Port), ou None."""
    m = _RE_PORT.search(str(commande or ""))
    return int(m.group(3)) if m else None


def construire(commande, interpreteur="auto", env_conda="", conda=None):
    """argv à lancer. La console reste ouverte (-NoExit, /k) pour lire une erreur."""
    commande = (commande or "").strip()
    if not commande:
        raise ValueError("commande de lancement vide")
    if "\n" in commande or "\r" in commande or len(commande) > 2000:
        raise ValueError("commande : une seule ligne, 2000 caractères au plus")
    if interpreteur not in INTERPRETEURS:
        raise ValueError("interpréteur : auto, powershell, cmd ou anaconda")
    if interpreteur == "auto":
        interpreteur = deviner(commande)
    if interpreteur == "powershell":
        cmd_ps = ("& " + commande) if commande[0] in "'\"" else commande
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit",
                "-Command", cmd_ps]
    if interpreteur == "cmd":
        return ["cmd.exe", "/k", commande]
    activate = conda or chercher_conda()
    if not activate:
        raise ValueError("Anaconda introuvable (activate.bat) : choisissez cmd ou PowerShell")
    env = (env_conda or "").strip()
    if env and not all(ch.isalnum() or ch in "-_." for ch in env):
        raise ValueError("environnement conda : lettres, chiffres, - _ . seulement")
    activer = f'call "{activate}" {env}' if env else f'call "{activate}"'
    return ["cmd.exe", "/k", f"{activer} && {commande}"]


_SANS_QUICKEDIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sans_quickedit.ps1")


def _charger_sans_quickedit(duree=0):
    """Code PowerShell qui exécute sans_quickedit.ps1 en lisant son contenu : un fichier venu d'un zip ou
    d'un téléchargement porte la marque « Internet » et PowerShell demandait « Exécuter une fois ? » à chaque
    lancement ; un bloc de script créé depuis le texte n'est pas vérifié comme un fichier."""
    chemin = _SANS_QUICKEDIT.replace("'", "''")
    return (f"& ([scriptblock]::Create([IO.File]::ReadAllText('{chemin}', [Text.Encoding]::UTF8))) "
            f"-Duree {int(duree)}")


def sans_quickedit(argv):
    """argv précédé de la coupure de QuickEdit : un clic dans la console du modèle la mettrait en
    pause et figerait le serveur. Le mode d'une console appartient à la console, il survit donc
    au script ; sous cmd il est réappliqué en tâche de fond pendant 90 s."""
    if not os.path.isfile(_SANS_QUICKEDIT):
        return argv
    if argv[0] == "powershell.exe":
        return argv[:-1] + [f"{_charger_sans_quickedit()}; {argv[-1]}"]
    if argv[0] == "cmd.exe":
        # en arrière-plan (start /b) : cmd remet son propre mode après chaque programme qu'il lance
        return argv[:2] + [f'start "" /b powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '
                           f'"{_charger_sans_quickedit(90)}" & {argv[2]}']
    return argv


def ligne(argv):
    """Ligne de commande Windows. Pour cmd, toute la commande est entourée d'une paire
    de guillemets que cmd /k retire : les guillemets de l'utilisateur restent intacts."""
    if argv[0] == "cmd.exe":
        return f'cmd.exe /k "{argv[2]}"'
    return subprocess.list2cmdline(argv)


class Lanceur:
    """Un seul serveur lancé à la fois. `sonder` renvoie les capacités (dict avec « ok »),
    `publier(**etat)` diffuse l'état à l'interface."""

    def __init__(self, sonder, publier, fenetre=True, pret=None):
        self._sonder = sonder
        self._publier = publier
        self._pret = pret               # appelé quand le modèle lancé ici répond (pleine vitesse)
        self.fenetre = fenetre
        self.proc = None
        self.etat = "inactif"           # inactif | chargement | pret | echec | arrete
        self.message = ""
        self._lock = threading.Lock()

    def public(self):
        return {"etat": self.etat, "message": self.message,
                "lance_ici": self.proc is not None and self.proc.poll() is None}

    def _changer(self, etat, message=""):
        self.etat, self.message = etat, message
        self._publier(**self.public())

    def demarrer(self, commande, interpreteur="auto", env_conda=""):
        argv = construire(commande, interpreteur, env_conda)
        with self._lock:
            if self.proc is not None and self.proc.poll() is None:
                raise ValueError("le modèle lancé par Établi tourne déjà")
            if self._sonder().get("ok"):
                raise ValueError("un modèle répond déjà à cette adresse : rien à lancer")
            kw = {"cwd": os.path.expanduser("~")}
            if sys.platform == "win32":
                if self.fenetre:
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    si.wShowWindow = _SW_SHOWMINNOACTIVE
                    kw.update(creationflags=_CREATE_NEW_CONSOLE, startupinfo=si)
                else:
                    kw.update(creationflags=_CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                cible = ligne(sans_quickedit(argv) if self.fenetre else argv)
            else:
                cible = argv
            try:
                # hors du « job » d'Établi quand c'est permis : le modèle survit à Établi
                kw2 = dict(kw, creationflags=kw.get("creationflags", 0) | _CREATE_BREAKAWAY_FROM_JOB) \
                    if sys.platform == "win32" else kw
                try:
                    self.proc = subprocess.Popen(cible, **kw2)  # noqa: S603 (commande de l'utilisateur)
                except PermissionError:
                    self.proc = subprocess.Popen(cible, **kw)   # noqa: S603
            except OSError as e:
                raise ValueError(f"lancement impossible : {e}") from e
            self._changer("chargement", "console réduite dans la barre des tâches")
        threading.Thread(target=self._attendre, args=(self.proc,), daemon=True).start()

    def _attendre(self, proc):
        t0 = time.time()
        while time.time() - t0 < DELAI_CHARGEMENT:
            if proc is not self.proc:
                return
            if self._sonder().get("ok"):
                if self._pret is not None:
                    self._pret()
                return self._changer("pret", f"prêt en {time.time() - t0:.0f} s")
            if proc.poll() is not None:
                return self._changer("echec", "la console s'est fermée avant que le modèle réponde "
                                              f"(code {proc.returncode})")
            time.sleep(PERIODE)
        self._changer("echec", "pas de réponse après 10 min : regardez la console du modèle")

    def arreter(self):
        """Arrête uniquement ce qu'Établi a lancé (console et processus enfants)."""
        with self._lock:
            p = self.proc
            if p is None or p.poll() is not None:
                raise ValueError("aucun modèle lancé par Établi n'est en marche")
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                               capture_output=True, creationflags=_CREATE_NO_WINDOW)
            else:
                p.kill()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                pass
            self.proc = None
        self._sonder()
        self._changer("arrete", "modèle arrêté")
