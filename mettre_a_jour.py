"""Met Établi à jour depuis son dépôt git, avec la bibliothèque Python `dulwich` (le programme Git n'est pas
nécessaire). Lancé par METTRE-A-JOUR.bat.

 - Dossier venu d'un zip (pas de .git) : il est rattaché au dépôt et mis à la dernière version. Les fichiers
   propres à ce PC (state\\, config\\etabli.json, .venv\\) sont hors de git : ils ne sont jamais touchés.
 - Dossier déjà rattaché : mise à jour « avance rapide » ; refusée si des fichiers d'Établi ont été
   modifiés à la main (rien n'est écrasé).

Adresse du dépôt : variable ETABLI_DEPOT, sinon la 1re ligne de config\\depot.txt, sinon GitHub.
"""
import os
import sys

DEPOT_DEFAUT = "https://github.com/Dabuche/etabli.git"
BRANCHE = "master"
ICI = os.path.dirname(os.path.abspath(__file__))


def adresse_depot():
    if os.environ.get("ETABLI_DEPOT", "").strip():
        return os.environ["ETABLI_DEPOT"].strip()
    try:
        with open(os.path.join(ICI, "config", "depot.txt"), encoding="utf-8-sig") as f:
            ligne = f.readline().strip()
        if ligne:
            return ligne
    except OSError:
        pass
    return DEPOT_DEFAUT


def main():
    try:
        from dulwich import porcelain
        from dulwich.repo import Repo
    except ImportError:
        print("  dulwich est absent : python -m pip install dulwich")
        return 1
    url = adresse_depot()
    premiere = not os.path.isdir(os.path.join(ICI, ".git"))
    repo = Repo.init(ICI) if premiere else Repo(ICI)
    try:
        if premiere:
            print("  Ce dossier n'est pas encore rattaché au dépôt : rattachement.")
        config = repo.get_config()
        config.set((b"remote", b"origin"), b"url", url.encode())
        config.set((b"remote", b"origin"), b"fetch", b"+refs/heads/*:refs/remotes/origin/*")
        config.write_to_path()
        print(f"  Recherche de la dernière version ({url}) ...")
        porcelain.fetch(repo, "origin")
        try:
            cible = repo.refs[f"refs/remotes/origin/{BRANCHE}".encode()]
        except KeyError:
            print(f"  La branche {BRANCHE} est introuvable dans ce dépôt.")
            return 1
        if not premiere:
            try:
                actuel = repo.head()
            except KeyError:
                actuel = None
            if actuel == cible:
                print("  Déjà à jour.")
                return 0
            etat = porcelain.status(repo)
            modifies = list(etat.staged["add"]) + list(etat.staged["modify"]) + list(etat.staged["delete"]) \
                + list(etat.unstaged)
            modifies = sorted(set(m.decode(errors="replace") if isinstance(m, bytes) else m for m in modifies))
            if modifies:
                print("  Mise à jour impossible : fichiers d'Établi modifiés sur ce PC (rien n'est écrasé) :")
                for m in modifies[:15]:
                    print("    -", m)
                return 1
            if actuel is not None and not _ancetre(repo, actuel, cible):
                print("  Mise à jour impossible : ce dossier a des versions que le dépôt n'a pas.")
                return 1
        repo.refs.set_symbolic_ref(b"HEAD", f"refs/heads/{BRANCHE}".encode())
        repo.refs[f"refs/heads/{BRANCHE}".encode()] = cible
        porcelain.reset(repo, "hard", cible.decode())
        commit = repo[cible]
        titre = commit.message.decode(errors="replace").splitlines()[0]
        print(f"\n  Version installée : {cible.decode()[:7]}  {titre}")
        return 0
    finally:
        repo.close()


def _ancetre(repo, ancien, recent):
    """Vrai si `ancien` est un ancêtre de `recent` (mise à jour en avance rapide)."""
    return any(e.commit.id == ancien for e in repo.get_walker(include=[recent]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # réseau, proxy, droits : message clair plutôt qu'une trace
        print(f"  Échec : {type(e).__name__} : {e}")
        sys.exit(1)
