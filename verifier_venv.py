"""Vérifie, sans rien installer, ce que pip changerait dans le .venv existant.

Appelé par INSTALLER.bat avec le Python du .venv. Lance une installation à blanc
(pip --dry-run) de requirements.txt et compare avec les paquets déjà installés.

Codes de sortie :
    0  rien de ce qui est installé ne serait modifié (seuls des ajouts)
    2  au moins un paquet déjà installé changerait de version (liste affichée)
    1  la vérification a échoué
"""
import json
import os
import subprocess
import sys
import tempfile
from importlib import metadata


def _norm(nom):
    return nom.lower().replace("_", "-").replace(".", "-")


def main():
    exigences = sys.argv[1] if len(sys.argv) > 1 else "requirements.txt"
    installes = {_norm(d.metadata["Name"]): d.version
                 for d in metadata.distributions() if d.metadata["Name"]}

    fd, rapport = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--dry-run", "--quiet",
             "--disable-pip-version-check", "--report", rapport, "-r", exigences],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if r.returncode != 0:
            print(r.stderr)
            print("  La verification par pip a echoue.")
            return 1
        with open(rapport, encoding="utf-8") as f:
            prevu = json.load(f).get("install", [])
    finally:
        os.remove(rapport)

    changes, ajouts = [], []
    for item in prevu:
        nom = item["metadata"]["name"]
        version = item["metadata"]["version"]
        ancienne = installes.get(_norm(nom))
        if ancienne is None:
            ajouts.append(f"{nom} {version}")
        elif ancienne != version:
            changes.append(f"{nom} : {ancienne} -> {version}")

    if ajouts:
        print("  Modules qui seraient AJOUTES (rien n'est remplace) :")
        for a in ajouts:
            print("    +", a)
    if changes:
        print()
        print("  ATTENTION : ces modules DEJA INSTALLES changeraient de version :")
        for c in changes:
            print("    !", c)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
