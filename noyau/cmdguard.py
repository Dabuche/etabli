"""Validation des commandes (hm/cmdguard.py).

Pas de shell : la commande du modèle est une chaîne, tokenisée ici même
(pas de shlex), validée structurellement, puis `run` (consigne suivante)
exécutera subprocess.run(argv, shell=False).
Règle : tout ce qui n'est pas explicitement autorisé est refusé.
"""
import os
import re
import shutil
import subprocess
import threading
import time

from .policy import Denied
from . import pyextras

MAX_CMD_LEN = 2000

# Métacaractères interdits HORS guillemets (injection / redirection / expansion)
_META_OUT = set("|&;<>`^$%!(){}")
# Interdits aussi DANS les guillemets (aucune expansion ne doit être possible)
_META_IN = set("&|;<>`$%")

# Exécutables toujours refusés (liste deny de la spec / security.json)
_DEFAULT_DENY = {
    "powershell", "pwsh", "cmd", "wscript", "cscript", "mshta", "reg", "regedit",
    "sc", "net", "net1", "netsh", "icacls", "takeown", "cacls", "attrib",
    "diskpart", "format", "bcdedit", "wmic", "certutil", "bitsadmin", "curl",
    "wget", "ssh", "scp", "ftp", "telnet", "nslookup", "ping", "rm", "rmdir",
    "rd", "del", "erase", "move", "ren", "rename", "copy", "xcopy", "robocopy",
    "mklink", "runas", "schtasks", "taskkill", "shutdown", "pip", "pip3",
    "npm", "npx", "winget", "choco", "bash", "wsl", "sh",
}

# Options python refusées (préfixe = option exacte ou option avec valeur)
_PY_DENY_OPTS = {"-c", "-", "-i"}
_PY_DENY_PREFIX = ("-W", "-X")
_PY_OK_FLAGS = {"-E", "-I", "-s", "-u", "-B", "-O", "-OO"}
# mode permissif (niveau Auto) : options à valeur acceptées en plus
_PY_PERM_OPTS_VAL = ("-X", "-W")
# extensions qu'un exécutable lancé directement ne doit pas avoir (cmd/PowerShell/WSH)
_EXT_SCRIPTS_SHELL = (".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh",
                      ".msc", ".lnk", ".hta", ".scr", ".msi")

# Options autorisées après « python -m pytest|unittest » (petite liste
# blanche : toute autre option, y compris collée comme -mpip, est refusée).
# Les chemins de test restent vérifiés par la politique (_check_path_args).
_PY_MOD_OK_OPTS = {"-q", "-v", "-x", "-k", "-s", "-m",
                   "--tb=short", "--tb=line"}
# Modules python pour lesquels la liste blanche d'options s'applique
_PY_MOD_STRICT = ("pytest", "unittest")

# Git : options et sous-commandes interdites (prioritaires)
_GIT_DENY = {
    "-c", "-C", "--git-dir", "--work-tree", "--exec-path", "--output",
    "--ext-diff", "--textconv", "--upload-pack",
    "push", "pull", "fetch", "clone", "remote", "config", "submodule",
    "am", "apply", "checkout", "reset", "clean", "rm", "mv", "restore",
    "stash", "commit", "add", "rebase", "merge", "gc", "filter-branch",
}

# Motifs de script bloquants / avertissements (garde-fou « meilleur effort »)
_SCAN_BLOCK = ("socket", "urllib", "http", "ftplib", "smtplib", "ssl",
               "requests", "ctypes", "winreg")
_SCAN_WARN_MODS = ("shutil", "subprocess", "importlib")
_SCAN_WARN_CALLS = ("os.system", "os.rename", "os.popen", "__import__",
                    "eval", "exec")
# appels qui suppriment des fichiers : signalés à part, demandés à tous les niveaux
_SCAN_DELETE = (("os.remove", r"\bos\.remove\s*\("), ("remove", r"\bfrom\s+os\s+import\b[^\n]*\b(?:remove|unlink|rmdir)\b"), ("os.unlink", r"\bos\.unlink\s*\("),
                ("os.rmdir", r"\bos\.rmdir\s*\("), ("os.removedirs", r"\bos\.removedirs\s*\("),
                ("rmtree", r"\brmtree\s*\("), ("Path.unlink", r"\.unlink\s*\("),
                ("Path.rmdir", r"\.rmdir\s*\("), ("send2trash", r"\bsend2trash\b"))


class Verdict:
    """Résultat de validate() : ok, raison, argv prêt à exécuter, warnings."""

    def __init__(self, ok: bool, reason: str, argv=None, warnings=None, limits=None):
        self.ok = ok
        self.reason = reason
        self.argv = argv or []
        self.warnings = warnings or []
        # Limites de sécurité (timeout_s, max_output_chars) mémorisées par
        # validate() pour que run() n'ait pas besoin de la configuration.
        self.limits = limits or {}


def _tokenize(command: str):
    """Tokeniseur maison. Retourne la liste de tokens, ou lève ValueError.

    Guillemets doubles et simples ; pas d'échappement par backslash ;
    les parties quotées/non quotées adjacentes fusionnent dans un même
    token. Refus : longueur, NUL, retours à la ligne, métacaractères.
    """
    if not isinstance(command, str) or not command.strip():
        raise ValueError("commande vide")
    if len(command) > MAX_CMD_LEN:
        raise ValueError("commande trop longue (> 2000 caractères)")
    if "\x00" in command:
        raise ValueError("contient un octet NUL")
    if "\n" in command or "\r" in command:
        raise ValueError("contient un retour à la ligne")
    tokens = []
    cur = []
    in_q = None  # None, '"' ou "'"
    for ch in command:
        if in_q is None:
            if ch in ('"', "'"):
                in_q = ch
                continue
            if ch in _META_OUT:
                raise ValueError(f"caractère interdit hors guillemets : {ch!r}")
            if ch in (" ", "\t"):
                if cur:
                    tokens.append("".join(cur))
                    cur = []
                continue
            cur.append(ch)
        else:
            if ch == in_q:
                in_q = None
                continue
            if ch in _META_IN:
                raise ValueError(f"caractère interdit même entre guillemets : {ch!r}")
            cur.append(ch)
    if in_q is not None:
        raise ValueError("guillemet non fermé")
    if cur:
        tokens.append("".join(cur))
    if not tokens:
        raise ValueError("commande vide")
    return tokens


def _under(child: str, parent: str) -> bool:
    """True si child est parent ou sous-dossier de parent (normcase)."""
    try:
        return os.path.commonpath([child, parent]) == os.path.normpath(parent)
    except ValueError:
        return False


def _resolve_exe(name: str, security, policy):
    """Résout l'exécutable en chemin absolu, ou lève ValueError.

    - refus des chemins explicites (\\ / : dans le 1er token) ;
    - liste deny prioritaire, puis liste allow ;
    - shutil.which avec un PATH sans « . » ni cwd ;
    - refus si l'exe se trouve sous le workspace ou un grant en écriture.
    """
    perm = bool(security.get("permissif"))
    if any(c in name for c in "\\/:"):
        # chemin explicite : un interpréteur déclaré / un venv ; en Auto, aussi
        # un programme du périmètre (ex. build\prog.exe compilé par le modèle)
        try:
            return pyextras.explicit_interpreter(name, security, policy)
        except ValueError:
            if not perm:
                raise
        return _exe_explicite(name, security, policy)
    deny = {d.lower() for d in security.get("deny", _DEFAULT_DENY)}
    allow = {a.lower() for a in security.get("allow", ["python", "pytest", "git"])}
    base = name.lower()
    stem = base[:-4] if base.endswith(".exe") else base
    if stem in deny or base in deny:
        raise ValueError(f"exécutable interdit : {name!r}")
    if stem not in allow and base not in allow and not perm:
        raise ValueError(f"exécutable non autorisé : {name!r}")
    # PATH épuré : ni « . » ni dossier courant (plantage d'exe possible)
    cwd = os.getcwd()
    entries = [p for p in os.environ.get("PATH", "").split(os.pathsep)
               if p and p not in (".", "", cwd)]
    found = shutil.which(name, path=os.pathsep.join(entries)) if entries else None
    if not found:
        raise ValueError(f"exécutable introuvable dans le PATH épuré : {name!r}")
    real = os.path.realpath(found)
    rstem, rext = os.path.splitext(os.path.basename(real).lower())
    if rext in _EXT_SCRIPTS_SHELL:
        raise ValueError(f"script {rext} : il passerait par cmd ou PowerShell, interdits")
    if rstem in deny:
        raise ValueError(f"exécutable interdit : {name!r}")
    if perm:
        return real
    # Exécutable sous le workspace ou un grant en écriture = planté possible
    bad = []
    if policy.workspace and _under(real, policy.workspace):
        bad.append("workspace")
    for gpath, mode in getattr(policy, "grants", []):
        if "w" in mode and _under(real, gpath):
            bad.append(gpath)
    if bad:
        raise ValueError("exécutable situé dans une zone en écriture (plantage possible)")
    return real

def _exe_explicite(name, security, policy):
    """Niveau Auto : programme désigné par son chemin, dans le périmètre lisible,
    jamais un script shell ni un exécutable de la liste interdite."""
    base = getattr(policy, "workspace", None) or os.getcwd()
    real = os.path.realpath(os.path.join(base, name))
    if not os.path.isfile(real):
        raise ValueError(f"programme introuvable : {name!r}")
    stem, ext = os.path.splitext(os.path.basename(real).lower())
    if ext in _EXT_SCRIPTS_SHELL:
        raise ValueError(f"script {ext} : il passerait par cmd ou PowerShell, interdits")
    if ext not in (".exe", ".com"):
        raise ValueError(f"programme {ext or 'sans extension'} : seul un .exe se lance directement")
    if stem in {d.lower() for d in security.get("deny", _DEFAULT_DENY)}:
        raise ValueError(f"exécutable interdit : {name!r}")
    policy.resolve(real, "read")
    return real


def _scan_script(path: str, security):
    """Analyse statique « meilleur effort » d'un script. Retourne
    (warnings, blocked_reason). Garde-fou, PAS un bac à sable."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            src = f.read()
    except OSError as e:
        return [], f"script illisible : {e}"
    return _scan_source(src, security)


def _importe(src, mod):
    """`mod` importé : « import a, mod », « import mod.x as y », « from mod(.x) import … »,
    ou __import__("mod") / importlib.import_module("mod")."""
    m = re.escape(mod)
    return bool(re.search(rf"^[ \t]*import[ \t]+[^#\n]*?(?<![\w.]){m}(?![\w])", src, re.M)
                or re.search(rf"^[ \t]*from[ \t]+{m}(?![\w])", src, re.M)
                or re.search(rf"\b(?:__import__|import_module)\s*\(\s*[\'\"]{m}(?![\w])", src))


def _scan_source(src: str, security):
    warnings = []
    mode = security.get("scan_scripts", "block")
    for mod in _SCAN_BLOCK:
        if _importe(src, mod):
            if mode == "block":
                return [], f"import bloqué dans le script : {mod}"
            warnings.append(f"import à risque : {mod}")
    for mod in _SCAN_WARN_MODS:
        if _importe(src, mod):
            warnings.append(f"import à risque : {mod}")
    for call in _SCAN_WARN_CALLS:
        if call in ("eval", "exec"):
            pat = rf"\b{call}\s*\("
        else:
            pat = rf"\b{re.escape(call)}\s*\("
        if re.search(pat, src):
            warnings.append(f"appel à risque : {call}")
    for nom, pat in _SCAN_DELETE:
        if re.search(pat, src):
            warnings.append(f"suppression : {nom}")
    if warnings:
        warnings.append("analyse statique = garde-fou « meilleur effort », pas un bac à sable")
    return warnings, None


def _looks_like_path(arg: str, cwd: str) -> bool:
    """Un argument « ressemble à un chemin » s'il contient \\ / : ou
    désigne un fichier existant sous cwd."""
    if any(c in arg for c in "\\/:"):
        return True
    if arg.startswith("-"):
        return False
    return os.path.exists(os.path.join(cwd, arg))


def _is_switch(arg: str) -> bool:
    """Option Windows du type /s, /i, /C:texte (sans antislash : pas un chemin)."""
    return bool(re.match(r"^/[A-Za-z?]([:=][^\\]*)?$", arg))


def _check_path_args(args, policy, cwd):
    """Vérifie chaque argument ressemblant à un chemin (et la valeur de
    --opt=valeur) via policy.resolve(arg, 'read', base=cwd)."""
    for arg in args:
        val = None
        if arg.startswith("--") and "=" in arg:
            val = arg.split("=", 1)[1]
        elif not arg.startswith("-") and _looks_like_path(arg, cwd):
            val = arg
        if val is None:
            continue
        try:
            policy.resolve(val, "read", base=cwd)
        except Denied as d:
            raise ValueError(f"argument chemin refusé : {arg!r} ({d.reason})")


def _check_python(args, security, policy, cwd, exe=None):
    """Valide les arguments de python. Retourne (warnings, script_path).

    Refus : « python » sans script ni -m (interpréteur interactif), -m sans
    module, options collées (-mpip, -cprint), options hors liste blanche en
    mode -m pytest|unittest. Les chemins sont vérifiés par la politique.
    """
    if not args:
        raise ValueError("python sans script ni -m : interpréteur interactif interdit")
    warnings = []
    i = 0
    script = None
    module_mode = False  # True après « -m <module> »
    strict_mod = False   # True après « -m pytest|unittest » : liste blanche
    code_idx = set()     # indices des arguments « code » de -c (pas des chemins)
    while i < len(args):
        a = args[i]
        if script is not None:
            break                      # après le script : ses propres arguments (chemins vérifiés plus bas)
        if a == "-c" and not module_mode:
            if i + 1 >= len(args):
                raise ValueError("-c sans code")
            pyextras.scan_inline(args[i + 1], security, _scan_source)
            code_idx.add(i + 1)
            i += 2
            continue
        if security.get("permissif") and not module_mode and script is None \
                and a.startswith(_PY_PERM_OPTS_VAL):
            i += 1 if len(a) > 2 else 2          # -Xutf8 ou -X utf8
            continue
        if a in _PY_DENY_OPTS or a.startswith(_PY_DENY_PREFIX):
            raise ValueError(f"option python interdite : {a!r}")
        if a in _PY_OK_FLAGS:
            i += 1
            continue
        if a == "-m":
            if i + 1 >= len(args):
                raise ValueError("-m sans module")
            mod = args[i + 1]
            if mod.startswith("-"):
                raise ValueError(f"module invalide : {mod!r}")
            allowed = security.get("python_modules", [])
            if mod not in allowed:
                if not security.get("permissif"):
                    raise ValueError(f"module python non autorisé : {mod!r}")
                racine = mod.split(".")[0]
                if racine in _SCAN_BLOCK or racine in ("smtpd", "xmlrpc", "socketserver", "webbrowser"):
                    raise ValueError(f"module réseau interdit : {mod!r}")
                # module du projet : son code est analysé comme un script
                for cand in (os.path.join(cwd, *mod.split(".")) + ".py",
                             os.path.join(cwd, *mod.split("."), "__main__.py")):
                    if os.path.isfile(cand):
                        w, blocked = _scan_script(cand, security)
                        if blocked:
                            raise ValueError(blocked)
                        warnings.extend(w)
                        break
            if mod in ("pip", "venv"):
                rest = args[i + 2:]
                if mod == "venv":
                    return pyextras.check_venv(rest, policy, cwd), None
                return pyextras.check_pip(rest, policy, cwd, exe, security), None
            strict_mod = mod in _PY_MOD_STRICT
            module_mode = True
            i += 2
            continue
        if a.startswith("-"):
            if module_mode and not strict_mod:
                i += 1                     # option du module lui-même (les chemins restent vérifiés)
                continue
            if strict_mod:
                # liste blanche stricte : toute autre option (y compris
                # collée : -mpip, --rootdir=...) est refusée
                if a not in _PY_MOD_OK_OPTS:
                    raise ValueError(f"option non autorisée pour le module : {a!r}")
                if a == "-k":
                    if i + 1 >= len(args) or args[i + 1].startswith("-"):
                        raise ValueError("-k sans expression")
                    i += 1  # saute l'expression (pas un chemin)
                i += 1
                continue
            raise ValueError(f"option python inconnue : {a!r}")
        # premier argument positionnel = script ; le reste = arguments.
        # En mode -m, les positionnels sont des arguments du module.
        if script is None and not module_mode:
            script = a
        i += 1
    _check_path_args([a for k, a in enumerate(args) if k not in code_idx],
                     policy, cwd)
    if script is not None:
        script_path = os.path.realpath(os.path.join(cwd, script))
        try:
            policy.resolve(script, "read", base=cwd)
        except Denied as d:
            raise ValueError(f"script hors périmètre : {script!r} ({d.reason})")
        if script_path.lower().endswith(".py") or not os.path.splitext(script)[1]:
            w, blocked = _scan_script(script_path, security)
            warnings.extend(w)
            if blocked:
                raise ValueError(blocked)
    return warnings, script


def _check_git(args, extra=()):
    """Valide les arguments de git. Retourne la sous-commande autorisée.
    `extra` : sous-commandes supplémentaires autorisées par la config
    (commands.git_extra), jamais réseau ni destructives par défaut."""
    sub = None
    for a in args:
        if (a in _GIT_DENY and a not in extra) or a.startswith("--git-dir") or a.startswith("--work-tree") \
                or a.startswith("--output") or a.startswith("--exec-path"):
            raise ValueError(f"option/sous-commande git interdite : {a!r}")
        if sub is None and not a.startswith("-"):
            sub = a
    if sub is None:
        raise ValueError("git sans sous-commande")
    allowed = ("status", "diff", "log", "show", "ls-files", "rev-parse",
               "blame", "branch") + tuple(extra)
    if sub not in allowed:
        raise ValueError(f"sous-commande git non autorisée : {sub!r}")
    if sub == "branch":
        idx = args.index(sub)
        rest = args[idx + 1:]
        for r in rest:
            if r not in ("-a", "--list"):
                raise ValueError(f"branch : argument non autorisé : {r!r}")
    return sub


def _is_pip(args) -> bool:
    return len(args) >= 2 and args[0] == "-m" and args[1] == "pip"


def _cwd_writable(policy, cwd: str) -> bool:
    """True si un grant en écriture couvre cwd (chemin réel)."""
    try:
        real = os.path.realpath(os.path.normpath(cwd))
    except OSError:
        return False
    for gpath, mode in getattr(policy, "grants", []):
        if "w" in mode and _under(real, gpath):
            return True
    return False


def validate(command: str, policy, cwd: str, security: dict) -> Verdict:
    """Valide structurellement une commande. Ne lève jamais : renvoie
    Verdict(ok=False, reason=...) en cas de refus."""
    cmdsec = security.get("commands", {}) if isinstance(security, dict) else {}
    try:
        # cwd doit être autorisé en lecture ET en écriture.
        # Lecture via resolve() ; écriture via les grants (la vérification
        # « write » de la politique vise des fichiers, pas des dossiers).
        try:
            policy.resolve(cwd, "read", base=None)
        except Denied as d:
            return Verdict(False, f"cwd non autorisé en lecture : {d.reason}")
        if not _cwd_writable(policy, cwd):
            return Verdict(False, "cwd non autorisé en écriture")
        tokens = _tokenize(command)
        exe = _resolve_exe(tokens[0], cmdsec, policy)
        args = tokens[1:]
        warnings = []
        base = os.path.basename(exe).lower()
        stem = base[:-4] if base.endswith(".exe") else base
        if stem in ("python", "pytest"):
            if stem == "python":
                warnings, _ = _check_python(args, cmdsec, policy, cwd, exe)
            else:  # pytest : arguments passés comme chemins
                _check_path_args(args, policy, cwd)
        elif stem == "git":
            _check_git(args, tuple(cmdsec.get("git_extra", [])))
            _check_path_args(args, policy, cwd)
        elif stem in {t.lower() for t in cmdsec.get("tools", [])}:
            # outil courant « simple » (where, findstr, ruff...) : seuls les
            # chemins sont contrôlés ; les options /x ou -x passent.
            _check_path_args([a for a in args if not _is_switch(a)], policy, cwd)
        elif cmdsec.get("permissif"):
            # niveau Auto : tout autre programme ; ses chemins restent contrôlés
            _check_path_args([a for a in args if not _is_switch(a)], policy, cwd)
        else:
            return Verdict(False, f"exécutable non pris en charge : {tokens[0]!r}")
        limits = {"timeout_s": cmdsec.get("timeout_s", 120),
                  "max_output_chars": cmdsec.get("max_output_chars", 8000)}
        if stem == "python" and _is_pip(args):
            limits["net"] = True
            limits["timeout_s"] = max(limits["timeout_s"], pyextras.PIP_TIMEOUT_S)
            if pyextras.pip_hors_venv(exe, cmdsec):
                limits["pip_hors_venv"] = True
        # environnement conda proposé par l'utilisateur : ses DLL en tête du PATH
        prefixe = cmdsec.get("env_path", {}).get(pyextras.cle_exe(exe)) if stem == "python" else None
        if prefixe:
            limits["path_prefix"] = list(prefixe)
        return Verdict(True, "ok", argv=[exe] + args, warnings=warnings,
                       limits=limits)
    except ValueError as e:
        return Verdict(False, str(e))
    except Denied as d:
        return Verdict(False, f"politique : {d.reason}")
    except Exception as e:  # filet de sécurité : jamais d'exception vers l'appelant
        return Verdict(False, f"erreur interne : {e}")


# Environnement épuré : liste blanche stricte (aucune variable sensible
# KEY/TOKEN/SECRET/PASSWORD/PROXY ne passe).
_ENV_KEEP = {"PATH", "SYSTEMROOT", "TEMP", "TMP"}
_ENV_EXTRA = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
# CREATE_NO_WINDOW : pas de fenêtre console (Windows)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _clean_env():
    """Construit un environnement épuré depuis os.environ (liste blanche)."""
    env = {}
    for key in _ENV_KEEP:
        if key in os.environ:
            env[key] = os.environ[key]
    env.update(_ENV_EXTRA)
    return env


def _truncate(text: str, max_chars: int):
    """Tronque en gardant début ET fin. Retourne (texte, truncated)."""
    if max_chars <= 0 or len(text) <= max_chars:
        return text, False
    # On garde la moitié début et la moitié fin, moins la mention
    head = max_chars // 2
    tail = max_chars - head
    omitted = len(text) - head - tail
    marker = f"[... {omitted} caractères omis ...]"
    return text[:head] + marker + text[-tail:], True


def _kill_tree(pid: int):
    """Tue l'arbre de processus via taskkill (best effort)."""
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                       stdin=subprocess.DEVNULL, capture_output=True,
                       shell=False, timeout=10,
                       creationflags=_NO_WINDOW)
    except Exception:
        pass  # le processus est déjà mort ou taskkill indisponible


def run(verdict, cwd, timeout=None, max_output=None, stop_event=None,
        stop_cmd=None, suivi=None) -> dict:
    """Exécute une commande validée. Lève ValueError si verdict.ok est faux.
    `stop_event` (/stop du tour) ou `stop_cmd` (arrêter ce programme seul) levé :
    le processus et ses enfants sont arrêtés aussitôt. `suivi(fin_de_sortie, octets)` :
    appelé chaque seconde, même sans nouvelle sortie (affichage en direct).
    Mémoire bornée : début et fin de la sortie seulement (longs programmes bavards).

    Retourne {"returncode": int, "output": str, "truncated": bool,
              "timed_out": bool, "stopped": bool}.
    """
    if not getattr(verdict, "ok", False):
        raise ValueError(f"commande refusée par validate : {verdict.reason}")
    limits = getattr(verdict, "limits", {}) or {}
    if timeout is None:
        timeout = limits.get("timeout_s", 120)
    if max_output is None:
        max_output = limits.get("max_output_chars", 8000)
    env = _clean_env()
    env["PYTHONUNBUFFERED"] = "1"          # sortie Python visible au fil de l'eau
    if limits.get("path_prefix"):
        env["PATH"] = os.pathsep.join(list(limits["path_prefix"]) + [env.get("PATH", "")])
    if limits.get("net"):
        env = pyextras.net_env(env, os.environ, hors_venv=bool(limits.get("pip_hors_venv")))
    proc = subprocess.Popen(verdict.argv, cwd=cwd, env=env,
                            stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            shell=False, creationflags=_NO_WINDOW)
    garde = max(4096, int(max_output) if max_output and max_output > 0 else 8000)
    tete, queue_ = bytearray(), bytearray()
    total = [0]
    verrou = threading.Lock()

    def lire():
        try:
            while True:
                b = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
                if not b:
                    return
                with verrou:
                    total[0] += len(b)
                    if len(tete) < garde:
                        n = garde - len(tete)
                        tete.extend(b[:n])
                        b = b[n:]
                    if b:
                        queue_.extend(b)
                        if len(queue_) > garde:
                            del queue_[:len(queue_) - garde]
        except (OSError, ValueError):
            return

    def fin_de_sortie():
        with verrou:
            t = bytes(tete) + bytes(queue_) if total[0] <= 2 * garde else bytes(queue_)
        return t[-6000:].decode("utf-8", errors="replace")

    lecteur = threading.Thread(target=lire, name="cmd-sortie", daemon=True)
    lecteur.start()
    timed_out = stopped = False
    fin = time.monotonic() + timeout
    while True:
        try:
            proc.wait(timeout=min(1.0, max(0.05, fin - time.monotonic())))
            break
        except subprocess.TimeoutExpired:
            pass
        if suivi is not None:
            try:
                suivi(fin_de_sortie(), total[0])
            except Exception:  # noqa: BLE001 - l'affichage ne doit jamais casser la commande
                pass
        if (stop_event is not None and stop_event.is_set()) or \
                (stop_cmd is not None and stop_cmd.is_set()):
            stopped = True
        elif time.monotonic() >= fin:
            timed_out = True
        else:
            continue
        _kill_tree(proc.pid)
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
            proc.wait()
        break
    lecteur.join(timeout=5)
    try:
        proc.stdout.close()
    except OSError:
        pass
    reste = total[0] - len(tete)                # octets après le début gardé
    suite = bytes(queue_[-reste:]) if reste > 0 else b""
    omis = reste - len(suite)
    text = tete.decode("utf-8", errors="replace")
    if omis > 0:
        text += f"\n[... {omis} octets omis ...]\n"
    text += suite.decode("utf-8", errors="replace")
    text, truncated = _truncate(text, max_output)
    truncated = truncated or omis > 0
    return {"returncode": proc.returncode if proc.returncode is not None else -1,
            "output": text, "truncated": truncated, "timed_out": timed_out,
            "stopped": stopped}
