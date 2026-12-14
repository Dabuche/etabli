"""Fixtures de test : dossiers temporaires sur D: (jamais tempfile, qui tombe sur C:)."""
import os
import shutil
import uuid

# ..\_tmp_tests à côté du dossier harnais\ (donc sur le même disque, hors du dossier du harnais)
ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_tmp_tests"))
_created = []


def new_dir(prefix="t"):
    """Crée un dossier unique sous _tmp_tests et retourne son chemin réel."""
    os.makedirs(ROOT, exist_ok=True)
    d = os.path.join(ROOT, f"{prefix}_{uuid.uuid4().hex[:8]}")
    os.makedirs(d)
    _created.append(d)
    return os.path.realpath(d)


def cleanup():
    """Supprime les dossiers créés par new_dir (jonctions retirées sans suivre leur cible)."""
    for d in _created:
        for dirpath, dirnames, _ in os.walk(d):
            for n in list(dirnames):
                p = os.path.join(dirpath, n)
                if os.path.islink(p) or (hasattr(os.path, "isjunction") and os.path.isjunction(p)):
                    os.rmdir(p)          # retire la jonction sans toucher à sa cible
                    dirnames.remove(n)
        shutil.rmtree(d, ignore_errors=True)
    _created.clear()
