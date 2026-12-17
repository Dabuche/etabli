"""Lancement : python -m etabli [dossier] [--port N] [--sans-fenetre]
            python -m etabli demander "question" --dossier D [--poste analyse]"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import webbrowser

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

from etabli import config as config_mod  # noqa: E402
from etabli.serveur import demarrer, lancer_en_fond  # noqa: E402
from etabli.session import Atelier  # noqa: E402

BANNIERE = r"""
   ┌─────────────────────────────────────────────┐
   │  É T A B L I   ·  atelier d'IA locale        │
   │  rien ne sort de cette machine              │
   └─────────────────────────────────────────────┘"""


def _ouvrir_fenetre(url, mode):
    """Fenêtre d'application (Edge ou Chrome en --app, sans barre d'adresse) ;
    à défaut, le navigateur par défaut."""
    if mode == "app":
        candidats = [shutil.which("msedge"), shutil.which("chrome"),
                     os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
                     os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
                     os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
                     os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe")]
        for exe in candidats:
            if exe and os.path.isfile(exe):
                try:
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1480,940"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return True
                except OSError:
                    continue
    return webbrowser.open(url)


def _verifier_pc():
    """Dossier d'Établi copié d'un autre PC : page blanche (ancien état archivé, jamais effacé)."""
    from etabli import nouveau_pc
    etat = os.environ.get("ETABLI_ETAT") or os.path.join(RACINE, "state")
    r = nouveau_pc.verifier(RACINE, etat)
    if r and r.get("erreur"):
        print(f"\n   Nouveau PC détecté, mais {r['erreur']}")
    elif r:
        print(f"\n   Nouveau PC : l'état de {r['ancien_pc']} (carte, mémoire, journal) est archivé"
              + (f" dans {r['archive']}" if r["archive"] else "") + ".\n   Établi repart d'une page blanche.")
    return r


def servir(args):
    nouveau = _verifier_pc()
    cfg = config_mod.charger(RACINE)
    if args.modele:
        cfg["serveur"]["url"] = args.modele
        config_mod.valider(cfg)
    atelier = Atelier(RACINE, cfg)
    atelier.nouveau_pc = nouveau
    atelier.sonder()
    propose = os.path.realpath(args.dossier) if args.dossier and os.path.isdir(args.dossier) else None
    srv = demarrer(atelier, RACINE, args.port or cfg["interface"]["port"], propose)
    lancer_en_fond(srv)
    print(BANNIERE)
    m = atelier.caps
    print(f"\n   modèle  : {m.get('model') or 'injoignable'} ({cfg['serveur']['url']})"
          + (f" · {m.get('n_ctx')} jetons de contexte" if m.get("ok") else ""))
    print(f"   adresse : {srv.url_entree}")
    print("   (ce lien contient une clé locale : ne le partagez pas)\n   Ctrl+C pour arrêter.\n")
    if not args.sans_fenetre:
        _ouvrir_fenetre(srv.url_entree, cfg["interface"]["navigateur"])
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Arrêt d'Établi.")
        atelier.arreter()
        srv.shutdown()
    return 0


def demander(args):
    """Question en ligne de commande, sans interface (scripts, CI)."""
    from etabli.api import Etabli
    with Etabli(args.dossier, droits="r", poste=args.poste) as e:
        r = e.demander(args.question)
        print(r.texte)
        return 0 if r.raison == "done" else 1


def carte(args):
    """Carte des fichiers sans interface : import du plugin, scan (planifiable), définitions, stats."""
    from etabli.carte import Carte
    from noyau.llm import LlamaClient
    _verifier_pc()
    cfg = config_mod.charger(RACINE)
    etat = os.environ.get("ETABLI_ETAT") or os.path.join(RACINE, "state")
    c = Carte(etat, RACINE, cfg["carte"])
    if args.action == "importer":
        if not args.source:
            print("indiquez la carte à importer : carte importer D:\\chemin\\carte.db")
            return 1
        r = c.importer(args.source)
        for x in r["racines"]:
            try:
                x = c.verifier_racine(x)
            except ValueError as e:
                print(f"racine ignorée : {x} ({e})")
                continue
            if x not in cfg["carte"]["racines"]:
                cfg["carte"]["racines"].append(x)
        config_mod.sauver_preferences(RACINE, cfg)
        print(f"importé : {r['gardes']} éléments gardés, {r['retires']} retirés (refus durs d'Établi), "
              f"{r['definitions']} définition(s) ; répertoires : {', '.join(cfg['carte']['racines'])}")
    elif args.action == "scan":
        racines = args.racine or cfg["carte"]["racines"]
        if not racines:
            print("aucun répertoire : ajoutez-en dans /carte ou passez --racine D:\\projets")
            return 1
        r = c.scanner([c.verifier_racine(x) for x in racines],
                      lambda **e: print(f"  {e.get('dossiers')} dossiers, {e.get('fichiers')} fichiers ({e.get('duree')} s)"))
        print(f"terminé : {r['dossiers']} dossiers, {r['fichiers']} fichiers en {r['duree']} s")
    elif args.action == "definir":
        client = LlamaClient(base_url=cfg["serveur"]["url"], timeout=cfg["serveur"]["timeout_s"],
                             silence_flux=cfg["serveur"].get("silence_flux_s", 180))
        caps = client.capabilities()
        faites, _ = c.definir(client, args.nombre, publier=lambda **e: print(f"  [{e['faites']}/{e['lot']}] {e['dernier']}"),
                              modele=caps.get("model") or "")
        print(f"{faites} définition(s) rédigée(s)")
    else:
        st = c.stats()
        print(f"{st['noeuds']} éléments {st['genres']} ; {st['definitions']} définition(s), "
              f"{st['a_revoir']} à revoir, {st['a_definir']} à définir")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "carte":
        d = argparse.ArgumentParser(prog="etabli carte", description="carte des fichiers")
        d.add_argument("action", choices=["importer", "scan", "definir", "stats"])
        d.add_argument("source", nargs="?", help="carte.db du plugin (importer)")
        d.add_argument("--racine", action="append", help="répertoire à scanner (sinon ceux de /carte)")
        d.add_argument("--nombre", type=int, default=50, help="définitions à rédiger")
        return carte(d.parse_args(argv[1:]))
    if argv and argv[0] == "demander":
        d = argparse.ArgumentParser(prog="etabli demander",
                                    description="question sans interface (lecture seule)")
        d.add_argument("question")
        d.add_argument("--dossier", required=True)
        d.add_argument("--poste", default="analyse")
        return demander(d.parse_args(argv[1:]))
    p = argparse.ArgumentParser(prog="etabli", description="Établi : atelier d'IA locale")
    p.add_argument("dossier", nargs="?", help="dossier proposé à l'ouverture")
    p.add_argument("--port", type=int)
    p.add_argument("--modele", help="URL du serveur llama.cpp local (défaut : config/etabli.json)")
    p.add_argument("--sans-fenetre", action="store_true", help="ne pas ouvrir de fenêtre")
    return servir(p.parse_args(argv))

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:  # noqa: BLE001
        pass
    sys.exit(main())
