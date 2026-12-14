"""etabli.calcul : l'outil « calculer », un bac à sable Python pour les maths.

Les petits modèles calculent mal : ils écrivent un court programme (sympy, numpy,
matplotlib) qu'Établi exécute à part, puis ils lisent le résultat exact.

Trois barrières, de la plus grossière à la plus fine (« meilleur effort », pas
une VM) :
1. analyse statique (AST) : imports en liste blanche, pas de noms dangereux
   (open, exec, getattr…), pas d'attribut commençant par « _ », pas d'écriture
   de fichier (savefig, savetxt…) ;
2. processus séparé `python -I`, environnement vidé, dossier temporaire, délai ;
3. audit hooks (PEP 578) dans ce processus : aucun sous-processus, aucun réseau,
   aucune écriture hors du dossier temporaire, lecture limitée à Python, au
   dossier de travail (hors secrets) et aux polices.
"""
import ast
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

ALLOWED_MODULES = {
    "math", "cmath", "fractions", "decimal", "statistics", "itertools",
    "functools", "random", "collections", "operator", "string", "re",
    "datetime", "sympy", "numpy", "scipy", "matplotlib", "mpmath",
}
FORBIDDEN_NAMES = {
    "__import__", "exec", "eval", "compile", "open", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr", "help",
    "exit", "quit", "memoryview", "__builtins__", "__loader__", "__spec__",
    "dir", "type", "object", "super", "classmethod", "staticmethod",
}
FORBIDDEN_ATTRS = {
    "system", "popen", "startfile", "savefig", "save", "savez",
    "savez_compressed", "savetxt", "tofile", "to_csv", "to_pickle", "dump",
    "dumps", "remove", "unlink", "rmdir", "rename", "replace_file", "preview",
    "lambdify_file", "write", "write_text", "write_bytes",
}
TIMEOUT_S = 30
MAX_CODE = 8_000
MAX_OUT = 6_000

SCHEMA = {
    "description": ("Run a short Python program for exact math or numerics "
                    "(sympy, numpy, scipy, matplotlib). The value of the last "
                    "line is returned (with LaTeX for sympy). Plots made with "
                    "matplotlib.pyplot are shown to the user. No files, no network."),
    "parameters": {"type": "object", "properties": {
        "code": {"type": "string", "description": "Python code; last line = result"}},
        "required": ["code"]},
}


class Refus(Exception):
    pass


def verifier(code):
    """Analyse statique. Retourne la liste des modules importés ; lève Refus."""
    if not isinstance(code, str) or not code.strip():
        raise Refus("code vide")
    if len(code) > MAX_CODE:
        raise Refus(f"code trop long ({len(code)} > {MAX_CODE} caractères)")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise Refus(f"erreur de syntaxe ligne {e.lineno} : {e.msg}") from None
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                modules.append(a.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                raise Refus("import relatif interdit")
            modules.append(node.module or "")
            for a in node.names:
                if a.name == "*" and (node.module or "").split(".")[0] not in ("math", "sympy", "cmath"):
                    raise Refus("import * réservé à math, cmath et sympy")
                if a.name.startswith("_") or a.name in FORBIDDEN_ATTRS:
                    raise Refus(f"import interdit : {a.name}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            raise Refus(f"nom interdit : {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise Refus(f"attribut interdit : {node.attr}")
            if node.attr in FORBIDDEN_ATTRS:
                raise Refus(f"attribut interdit (écriture ou système) : {node.attr}")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            raise Refus("global/nonlocal interdit")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and node.value.startswith("__") and node.value.endswith("__"):
            raise Refus("chaîne « __…__ » interdite")
    for m in modules:
        if m.split(".")[0] not in ALLOWED_MODULES:
            raise Refus(f"module non autorisé : {m} (autorisés : "
                        + ", ".join(sorted(ALLOWED_MODULES)) + ")")
    return sorted(set(modules))


# Programme exécuté dans le processus enfant. Il lit le code sur stdin.
_RUNNER = r'''
import ast, fnmatch, io, json, os, sys, traceback, contextlib
TMP = os.path.normcase(os.path.realpath(sys.argv[1]))
WS = os.path.normcase(os.path.realpath(sys.argv[2])) if sys.argv[2] else None
DENY = json.loads(sys.argv[3])
MODULES = json.loads(sys.argv[4])
code = sys.stdin.read()
out = io.StringIO()
res = {"ok": False, "stdout": "", "valeur": None, "latex": None, "figures": [], "erreur": None}
if any(m.split(".")[0] == "matplotlib" for m in MODULES):
    import matplotlib
    matplotlib.use("Agg")
for m in MODULES:
    __import__(m)
READ_ROOTS = [os.path.normcase(os.path.realpath(p)) for p in sys.path if p and os.path.exists(p)]
READ_ROOTS += [TMP, os.path.normcase(os.path.join(os.environ.get("SYSTEMROOT", "C:\\Windows"), "Fonts"))]

def under(p, root):
    return p == root or p.startswith(root.rstrip("\\/") + os.sep)

def norm(p):
    if isinstance(p, int):
        return None
    if isinstance(p, bytes):
        p = os.fsdecode(p)
    return os.path.normcase(os.path.realpath(str(p)))

BLOCK = ("subprocess.", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile",
         "os.fork", "os.kill", "socket.", "ctypes.dlopen", "ctypes.dlsym", "ctypes.call_function",
         "winreg.", "urllib.", "http.", "ftplib.", "smtplib.", "webbrowser.", "_winapi.", "msvcrt.",
         "os.putenv", "os.unsetenv", "os.chmod", "os.chown", "os.link", "os.symlink", "os.truncate",
         "shutil.", "pty.", "sys.setprofile", "sys.settrace", "cpython.remote")
MUTATE = ("os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.utime")

def hook(event, args):
    if event.startswith(BLOCK):
        raise PermissionError(f"bac à sable : {event} interdit")
    if event in MUTATE:
        p = norm(args[0])
        if p is None or not under(p, TMP):
            raise PermissionError(f"bac à sable : {event} hors du dossier temporaire")
    if event == "open":
        p = norm(args[0])
        if p is None:
            return
        mode = args[1] if len(args) > 1 else None
        flags = args[2] if len(args) > 2 else 0
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                  (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC))
        if writing:
            if not under(p, TMP):
                raise PermissionError("bac à sable : écriture hors du dossier temporaire")
            return
        if any(under(p, r) for r in READ_ROOTS):
            return
        if WS and under(p, WS):
            parts = [c for c in p[len(WS):].replace("/", "\\").split("\\") if c]
            if any(fnmatch.fnmatch(c, pat.lower()) for c in parts for pat in DENY):
                raise PermissionError("bac à sable : fichier protégé (secret)")
            return
        raise PermissionError("bac à sable : lecture hors du dossier de travail")

sys.addaudithook(hook)
try:
    tree = ast.parse(code)
    last = None
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = ast.Expression(tree.body.pop().value)
    g = {"__name__": "__calcul__"}
    with contextlib.redirect_stdout(out):
        exec(compile(tree, "<calcul>", "exec"), g)
        val = eval(compile(last, "<calcul>", "eval"), g) if last is not None else None
    if val is not None:
        res["valeur"] = repr(val)[:4000]
        if "sympy" in sys.modules:
            try:
                import sympy
                if isinstance(val, (sympy.Basic, sympy.MatrixBase)) or isinstance(val, (list, tuple, dict)):
                    res["latex"] = sympy.latex(val)
            except Exception:
                pass
    if "matplotlib.pyplot" in sys.modules:
        plt = sys.modules["matplotlib.pyplot"]
        for i, num in enumerate(plt.get_fignums()[:4]):
            name = f"figure_{i + 1}.png"
            plt.figure(num).savefig(os.path.join(TMP, name), dpi=110, bbox_inches="tight")
            res["figures"].append(name)
    res["ok"] = True
except BaseException as e:
    tb = traceback.format_exception_only(type(e), e)
    res["erreur"] = "".join(tb).strip()[-1500:]
res["stdout"] = out.getvalue()[-6000:]
sys.__stdout__.write("\n@@ETABLI@@" + json.dumps(res))
'''


def executer(code, workspace=None, deny_patterns=(), timeout=TIMEOUT_S, python=None):
    """Exécute `code` dans le bac à sable. Retourne un dict :
    ok, stdout, valeur, latex, figures (liste de data-URI PNG), erreur."""
    modules = verifier(code)
    tmp = tempfile.mkdtemp(prefix="etabli_calc_")
    try:
        runner = os.path.join(tmp, "runner.py")
        with open(runner, "w", encoding="utf-8") as f:
            f.write(_RUNNER)
        env = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
               "TEMP": tmp, "TMP": tmp, "MPLBACKEND": "Agg", "MPLCONFIGDIR": tmp,
               "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        argv = [python or sys.executable, "-I", "-X", "utf8", runner, tmp,
                workspace or "", json.dumps(list(deny_patterns)), json.dumps(modules)]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            p = subprocess.run(argv, input=code, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", cwd=tmp, env=env,
                               timeout=timeout, creationflags=flags)
        except subprocess.TimeoutExpired:
            return {"ok": False, "erreur": f"délai dépassé ({timeout} s)", "stdout": "",
                    "valeur": None, "latex": None, "figures": []}
        raw = p.stdout or ""
        if "@@ETABLI@@" not in raw:
            err = (p.stderr or "").strip().splitlines()[-3:]
            return {"ok": False, "erreur": "le calcul s'est arrêté : " + " | ".join(err),
                    "stdout": raw[-MAX_OUT:], "valeur": None, "latex": None, "figures": []}
        res = json.loads(raw.rsplit("@@ETABLI@@", 1)[1])
        figs = []
        for name in res.get("figures") or []:
            path = os.path.join(tmp, os.path.basename(name))
            if os.path.isfile(path) and os.path.getsize(path) < 4_000_000:
                with open(path, "rb") as f:
                    figs.append("data:image/png;base64," + base64.b64encode(f.read()).decode("ascii"))
        res["figures"] = figs
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def resume_pour_modele(res):
    """Texte compact renvoyé au modèle (les figures sont décrites, pas envoyées)."""
    if not res.get("ok"):
        out = res.get("stdout") or ""
        return ("ERREUR: " + str(res.get("erreur")) + (f"\nsortie :\n{out[-1500:]}" if out else ""))
    parts = []
    if res.get("stdout"):
        parts.append("sortie :\n" + res["stdout"][-MAX_OUT:])
    if res.get("valeur") is not None:
        parts.append("valeur : " + res["valeur"])
    if res.get("latex"):
        parts.append("latex : " + res["latex"][:1500])
    if res.get("figures"):
        parts.append(f"{len(res['figures'])} figure(s) affichée(s) à l'utilisateur")
    return "\n".join(parts) or "OK (aucune sortie : termine par une expression pour voir sa valeur)"
