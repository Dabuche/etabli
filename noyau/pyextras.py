"""hm/pyextras.py : python « agent » (pip dans un venv, venv, python -c,
interpréteur externe déclaré) pour cmdguard.

Principe : le modèle peut travailler (installer des paquets, créer un
environnement, lancer ses scripts) mais ne peut pas modifier l'extérieur :
- pip n'installe QUE dans un venv (pyvenv.cfg) ; jamais --target/--user/-e/
  URL/index personnalisé ; seul l'index par défaut (PyPI) est joignable ;
- `python -m venv` : un seul dossier, sous une zone accordée en écriture ;
- un interpréteur donné par chemin doit être déclaré (commands.interpreters)
  ou être le python d'un venv situé dans une zone accordée en écriture ;
- `python -c` : le code est scanné comme un script, aucun avertissement toléré.
Garde-fous « meilleur effort », pas un bac à sable."""
import os
import re

from .policy import Denied

_SPEC = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?"
                   r"((==|~=|!=)[A-Za-z0-9.*+_-]+)?$")
_PIP_SUB = ("install", "list", "show", "freeze", "check")
_PIP_FLAGS = {"--upgrade", "-U", "-q", "--quiet", "--no-cache-dir",
              "--no-deps", "--prefer-binary", "--only-binary=:all:"}
_VENV_FLAGS = {"--system-site-packages"}
PIP_TIMEOUT_S = 600
NET_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy",
           "https_proxy", "no_proxy")


def _under(child, parent):
    try:
        return os.path.commonpath([os.path.normcase(child),
                                   os.path.normcase(parent)]) == os.path.normcase(
                                       os.path.normpath(parent))
    except ValueError:
        return False


def writable_zone(policy, real):
    """True si `real` est sous le workspace ou un grant en écriture."""
    if getattr(policy, "workspace", None) and _under(real, policy.workspace):
        return True
    return any("w" in m and _under(real, g) for g, m in getattr(policy, "grants", []))


def is_venv_python(exe):
    """python.exe d'un venv : pyvenv.cfg dans son dossier ou le parent."""
    d = os.path.dirname(os.path.realpath(exe))
    return any(os.path.isfile(os.path.join(x, "pyvenv.cfg"))
               for x in (d, os.path.dirname(d)))


def explicit_interpreter(name, cmdsec, policy):
    """Interpréteur donné par chemin : retourne le chemin réel ou lève."""
    real = os.path.realpath(os.path.join(getattr(policy, "workspace", None)
                                         or os.getcwd(), name))
    if not os.path.isfile(real):
        raise ValueError(f"interpréteur introuvable : {name!r}")
    if os.path.splitext(os.path.basename(real))[0].lower() != "python":
        raise ValueError("chemin explicite : seul python.exe est accepté")
    declared = {os.path.normcase(os.path.realpath(p))
                for p in cmdsec.get("interpreters", []) if isinstance(p, str)}
    if os.path.normcase(real) in declared:
        return real
    if is_venv_python(real) and writable_zone(policy, real):
        return real
    raise ValueError("interpréteur non déclaré : ajoutez son chemin à "
                     "commands.interpreters (security.json) ou utilisez le "
                     "python d'un venv de votre dossier de travail")


def scan_inline(code, security, scan_source):
    """python -c : refus au moindre blocage OU avertissement."""
    warnings, blocked = scan_source(code, security)
    if blocked:
        raise ValueError(blocked)
    if warnings:
        raise ValueError("python -c refusé (" + "; ".join(warnings[:-1]) +
                         ") : écrivez un script fichier")


def check_venv(rest, policy, cwd):
    pos = [a for a in rest if not a.startswith("-")]
    bad = [a for a in rest if a.startswith("-") and a not in _VENV_FLAGS]
    if bad or len(pos) != 1:
        raise ValueError("venv : un seul dossier cible, options autorisées : "
                         + ", ".join(sorted(_VENV_FLAGS)))
    target = os.path.realpath(os.path.join(cwd, pos[0]))
    if not writable_zone(policy, target):
        raise ValueError("venv : dossier cible hors zone accordée en écriture")
    return []


def cle_exe(exe):
    return os.path.normcase(os.path.realpath(exe))


def pip_hors_venv(exe, cmdsec):
    """True si l'utilisateur a permis pip dans cet interpréteur qui n'est pas un venv (conda)."""
    return bool((cmdsec or {}).get("pip_envs", {}).get(cle_exe(exe))) and not is_venv_python(exe)


def check_pip(rest, policy, cwd, exe, cmdsec=None):
    """Retourne les avertissements ; lève ValueError si refusé.
    cmdsec["pip_envs"] : {python normcase: bool} décidé par l'utilisateur pour la
    session (environnement proposé au modèle) ; prioritaire sur la règle du venv."""
    if not rest or rest[0] not in _PIP_SUB:
        raise ValueError("pip : sous-commande autorisée : " + ", ".join(_PIP_SUB))
    sub, args = rest[0], rest[1:]
    if sub != "install":
        bad = [a for a in args if a.startswith("-") and a not in ("-q", "--quiet")]
        if bad:
            raise ValueError(f"pip {sub} : option non autorisée {bad[0]!r}")
        return []
    choix = (cmdsec or {}).get("pip_envs", {}).get(cle_exe(exe))
    if choix is False:
        raise ValueError("pip install : l'utilisateur n'a pas permis d'installer dans cet "
                         "environnement (lancez seulement vos scripts)")
    if not choix and not is_venv_python(exe):
        raise ValueError("pip install : seulement dans un venv. Créez-le d'abord : "
                         "python -m venv .venv puis lancez son python.exe")
    i, pkgs = 0, 0
    while i < len(args):
        a = args[i]
        if a in _PIP_FLAGS:
            i += 1
        elif a == "-r":
            if i + 1 >= len(args):
                raise ValueError("pip -r sans fichier")
            try:
                policy.resolve(args[i + 1], "read", base=cwd)
            except Denied as d:
                raise ValueError(f"pip -r : fichier refusé ({d.reason})")
            pkgs += 1
            i += 2
        elif a.startswith("-"):
            raise ValueError(f"pip install : option non autorisée {a!r}")
        else:
            if not _SPEC.match(a):
                raise ValueError(f"pip install : paquet invalide {a!r} "
                                 "(nom, nom==version ; ni URL ni chemin)")
            pkgs += 1
            i += 1
    if not pkgs:
        raise ValueError("pip install : aucun paquet")
    return ["réseau : pip télécharge depuis PyPI"]


def net_env(base_env, environ, hors_venv=False):
    """Env d'une commande pip : proxys hérités + pip cantonné au venv (sauf
    environnement conda permis par l'utilisateur)."""
    env = dict(base_env)
    for k in NET_ENV:
        if k in environ:
            env[k] = environ[k]
    env.update({"PIP_REQUIRE_VIRTUALENV": "0" if hors_venv else "1", "PIP_NO_INPUT": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1"})
    return env
