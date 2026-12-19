"""etabli.serveur : serveur web local (bibliothèque standard uniquement).

Verrous, du plus large au plus fin :
- écoute sur 127.0.0.1 seulement ;
- en-tête Host en liste blanche (contre le « DNS rebinding ») ;
- jeton aléatoire par lancement, échangé une fois contre un cookie HttpOnly
  SameSite=Strict ; tout le reste exige ce cookie ;
- requêtes d'action (POST) : Origin identique, en-tête X-Etabli et
  Sec-Fetch-Site same-origin quand le navigateur l'envoie ; aucun CORS ;
- CSP stricte (aucun script en ligne, aucune ressource externe), nosniff,
  pas de cadre, pas de Referer ; tailles de corps plafonnées.
"""
import hmac
import json
import mimetypes
import os
import queue
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import config as config_mod
from .postes import resume as postes_resume
from .roles import resume as roles_resume

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MAX_JSON = 1_000_000
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")

_DIALOGUE = r'''
import sys, tkinter as tk
from tkinter import filedialog
r = tk.Tk(); r.withdraw(); r.attributes("-topmost", True)
d = filedialog.askdirectory(title="Établi : choisir le dossier de travail", initialdir=sys.argv[1] or None)
sys.stdout.write(d or "")
'''


class Etabli(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, atelier, port, racine):
        self.atelier = atelier
        self.racine = racine
        self.jeton = secrets.token_urlsafe(32)
        self.cookie = f"etabli_{port}"
        super().__init__(("127.0.0.1", port), Handler)
        self.port = self.server_address[1]
        self.cookie = f"etabli_{self.port}"
        self.hotes = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.origines = {f"http://{h}" for h in self.hotes}

    @property
    def url_entree(self):
        return f"http://127.0.0.1:{self.port}/?t={self.jeton}"


class Handler(BaseHTTPRequestHandler):
    server_version = "Etabli"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    # ------------------------------------------------------------ réponses

    def _entetes_communs(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), usb=()")
        self.send_header("Cache-Control", "no-store")

    def _envoyer(self, code, corps=b"", ctype="text/plain; charset=utf-8", extra=None):
        if isinstance(corps, str):
            corps = corps.encode("utf-8")
        self.send_response(code)
        self._entetes_communs()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(corps)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if code >= 400:
            # corps de requête éventuellement non lu : on ne réutilise pas la connexion
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def _json(self, obj, code=200):
        self._envoyer(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def _erreur(self, code, message):
        self._json({"erreur": message}, code)

    # ------------------------------------------------------------ verrous

    def _hote_ok(self):
        return self.headers.get("Host", "") in self.server.hotes

    def _cookie_ok(self):
        brut = self.headers.get("Cookie", "")
        for morceau in brut.split(";"):
            k, _, v = morceau.strip().partition("=")
            if k == self.server.cookie and hmac.compare_digest(v.encode(), self.server.jeton.encode()):
                return True
        return False

    def _meme_origine(self):
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None and site not in ("same-origin", "none"):
            return False
        return True

    def _action_ok(self):
        if self.headers.get("Origin") not in self.server.origines:
            return False
        if self.headers.get("X-Etabli") != "1":
            return False
        return self.headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"

    def _corps_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_JSON:
            raise ValueError("requête trop grosse")
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            raise ValueError("JSON attendu")
        data = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("objet JSON attendu")
        return data

    # ------------------------------------------------------------ GET

    def do_HEAD(self):
        self._envoyer(405, "")

    def do_GET(self):
        if not self._hote_ok():
            return self._envoyer(421, "hôte refusé")
        url = urlsplit(self.path)
        q = parse_qs(url.query)
        if url.path == "/" and "t" in q:
            if hmac.compare_digest(q["t"][0].encode(), self.server.jeton.encode()):
                return self._envoyer(303, "", extra={
                    "Location": "/",
                    "Set-Cookie": f"{self.server.cookie}={self.server.jeton}; HttpOnly; SameSite=Strict; Path=/"})
            return self._envoyer(403, "jeton invalide")
        if not self._cookie_ok():
            return self._envoyer(403, _PAGE_403, "text/html; charset=utf-8")
        navigation = (url.path == "/" and self.headers.get("Sec-Fetch-Mode", "navigate") == "navigate")
        if not navigation and not self._meme_origine():
            return self._envoyer(403, "origine refusée")
        at = self.server.atelier
        try:
            if url.path == "/":
                return self._fichier("index.html")
            if url.path.startswith("/static/"):
                return self._fichier(unquote(url.path[len("/static/"):]))
            if url.path == "/api/flux":
                return self._flux(int((q.get("apres") or ["0"])[0] or 0))
            if url.path == "/api/etat":
                e = at.etat()
                e["postes"] = postes_resume()
                e["roles"] = roles_resume(at.config)
                e["recents"] = at.config["recents"]
                e["theme"] = at.config["interface"]["theme"]
                e["propose"] = getattr(self.server, "dossier_propose", None)
                e["ports"]["actuel"] = self.server.server_address[1]
                return self._json(e)
            if url.path == "/api/arbre":
                return self._json(at.arbre((q.get("rel") or [""])[0]))
            if url.path.startswith("/api/piece/"):
                return self._piece(url.path.rsplit("/", 1)[1])
            if url.path == "/api/carnet.md":
                return self._envoyer(200, at.carnet_markdown(), "text/markdown; charset=utf-8",
                                     {"Content-Disposition": 'attachment; filename="carnet-etabli.md"'})
            if url.path == "/api/audit":
                return self._json({"lignes": at.audit.read_last(80)})
            if url.path == "/api/memoire":
                return self._json(at.memoire_etat())
            if url.path == "/api/carte":
                return self._json(at.carte_etat())
            if url.path == "/api/skills":
                return self._json(at.skills_etat())
            if url.path == "/api/historique":
                return self._json({"historique": at.historique.lire()})
            if url.path == "/api/pythons":
                dossier = (q.get("dossier") or [""])[0]
                from . import python_env
                reel = os.path.realpath(dossier) if dossier and os.path.isdir(dossier) else None
                return self._json({"proposes": python_env.proposes(reel),
                                   "reglage": at.config["environnements"].get(os.path.normcase(reel)) if reel else None})
            if url.path == "/api/diagnostic":
                return self._json(at.diagnostic())
        except ValueError as e:
            return self._erreur(400, str(e))
        return self._envoyer(404, "introuvable")

    def _fichier(self, rel):
        if rel.startswith(("/", "\\")) or ".." in rel.replace("\\", "/").split("/"):
            return self._envoyer(404, "introuvable")
        chemin = os.path.realpath(os.path.join(STATIC, rel))
        if not chemin.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(chemin):
            return self._envoyer(404, "introuvable")
        ctype = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml",
                 ".woff2": "font/woff2", ".json": "application/json"}.get(
            os.path.splitext(chemin)[1].lower()) or mimetypes.guess_type(chemin)[0] or "application/octet-stream"
        with open(chemin, "rb") as f:
            self._envoyer(200, f.read(), ctype)

    def _piece(self, pid):
        p = self.server.atelier.piece(pid)
        if not p or p["genre"] not in ("image", "pdf"):
            return self._envoyer(404, "introuvable")
        from .pieces import IMAGES
        ctype = IMAGES.get(p["ext"], "application/pdf")
        try:
            with open(p["chemin"], "rb") as f:
                data = f.read()
        except OSError:
            return self._envoyer(404, "introuvable")
        self._envoyer(200, data, ctype, {"Content-Disposition": "inline"})

    def _flux(self, apres):
        bus = self.server.atelier.bus
        q = queue.Queue()
        bus.subscribe(q)
        try:
            self.send_response(200)
            self._entetes_communs()
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            vus = apres
            for ev in bus.since(apres):
                self._ecrire_ev(ev)
                vus = ev["id"]
            self._ecrire_ev({"id": 0, "type": "rejoue", "dernier": vus})
            while True:
                try:
                    ev = q.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": battement\n\n")
                    self.wfile.flush()
                    continue
                if ev["id"] and ev["id"] <= vus:
                    continue
                self._ecrire_ev(ev)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            bus.unsubscribe(q)
            self.close_connection = True

    def _ecrire_ev(self, ev):
        data = json.dumps(ev, ensure_ascii=False)
        self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
        self.wfile.flush()

    # ------------------------------------------------------------ POST

    def _vider_corps(self):
        """Lit (et jette) un petit corps de requête avant un refus, pour répondre proprement."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return
        if 0 < n <= MAX_JSON:
            self.rfile.read(n)

    def do_POST(self):
        if not self._hote_ok():
            self._vider_corps()
            return self._envoyer(421, "hôte refusé")
        if not self._cookie_ok() or not self._action_ok():
            self._vider_corps()
            return self._erreur(403, "requête refusée (origine ou jeton)")
        at = self.server.atelier
        route = urlsplit(self.path).path
        try:
            if route == "/api/deposer":
                return self._deposer()
            d = self._corps_json()
            if route == "/api/ouvrir":
                etat = at.ouvrir(d.get("dossier"), d.get("droits", "r"), d.get("python"))
                self._memoriser_recent(etat["dossier"], d.get("droits", "r"))
                return self._json(etat)
            if route == "/api/choisir-dossier":
                return self._json({"dossier": self._dialogue_dossier(d.get("depart") or "")})
            if route == "/api/envoyer":
                r = at.parler(d.get("texte"), d.get("pieces") or [], d.get("poste"), d.get("role") or None)
                return self._json({"ok": True, **r})
            if route == "/api/arreter-commande":
                at.arreter_commande()
                return self._json({"ok": True})
            if route == "/api/arreter":
                at.arreter()
                return self._json({"ok": True})
            if route == "/api/decider":
                at.decider(str(d.get("aid")), d.get("choix"))
                return self._json({"ok": True})
            if route == "/api/poste":
                at.choisir_poste(d.get("poste"))
                self._preferences(poste=at.poste)
                return self._json({"ok": True, "effort": at.agent.effort if at.agent else None})
            if route == "/api/niveau":
                at.choisir_niveau(d.get("niveau"))
                self._preferences(niveau=at.niveau)
                return self._json({"ok": True})
            if route == "/api/web":
                at.choisir_web(d.get("ouvert"))
                return self._json({"ok": True})
            if route == "/api/effort":
                at.choisir_effort(d.get("effort"))
                return self._json({"ok": True})
            if route == "/api/theme":
                if d.get("theme") not in ("jour", "nuit"):
                    raise ValueError("thème : jour ou nuit")
                at.config["interface"]["theme"] = d["theme"]
                self._preferences()
                return self._json({"ok": True})
            if route == "/api/annuler":
                return self._json({"resultat": at.annuler(str(d.get("id")))})
            if route == "/api/droit":
                mode = d.get("mode")
                rel = at.poser_droit(str(d.get("rel") or ""), mode if mode in ("-", "r", "rw") else None)
                self._preferences()
                return self._json({"rel": rel, "mode": mode})
            if route == "/api/reessayer":
                at.reessayer()
                return self._json({"ok": True})
            if route == "/api/oublier-regles":
                at.oublier_regles()
                return self._json({"ok": True})
            if route == "/api/compacter":
                return self._json(at.compacter(str(d.get("consigne") or "")))
            if route == "/api/oublier":
                at.oublier()
                return self._json({"ok": True})
            if route == "/api/lancer-modele":
                avert = at.lancer_modele(d.get("commande"), d.get("interpreteur") or "auto",
                                         d.get("env_conda") or "")
                self._preferences()
                return self._json({**at.lanceur.public(), "avertissement": avert})
            if route == "/api/historique":
                return self._json({"historique": at.historique.ajouter(d.get("texte"))})
            if route == "/api/ports":
                r = at.changer_ports(d.get("port_modele"), d.get("port_etabli"))
                self._preferences()
                r["port_actuel"] = self.server.server_address[1]
                return self._json(r)
            if route == "/api/pleine-vitesse":
                return self._json(at.pleine_vitesse())
            if route == "/api/arreter-modele":
                at.lanceur.arreter()
                return self._json(at.lanceur.public())
            if route == "/api/memoire":
                action = str(d.get("action") or "")
                champs = {k: d.get(k) for k in ("texte", "etat", "notes", "active", "fichier") if k in d}
                for k in ("texte", "etat", "notes", "fichier"):
                    if k in champs and not isinstance(champs[k], str):
                        raise ValueError(f"{k} : texte attendu")
                r = at.memoire_action(action, **champs)
                if action == "activer":
                    self._preferences()
                return self._json(r)
            if route == "/api/skills":
                action = str(d.get("action") or "")
                champs = {k: d.get(k) for k in ("nom", "description", "corps", "portee", "active") if k in d}
                for k in ("nom", "description", "corps", "portee"):
                    if k in champs and not isinstance(champs[k], str):
                        raise ValueError(f"{k} : texte attendu")
                r = at.skill_action(action, **champs)
                if action == "auto":
                    self._preferences()
                return self._json(r)
            if route == "/api/carte":
                action = str(d.get("action") or "")
                champs = {k: d.get(k) for k in ("chemin", "chemins", "id", "texte", "motif", "active", "nombre") if k in d}
                if "chemins" in champs and not (isinstance(champs["chemins"], list)
                                                and all(isinstance(x, str) for x in champs["chemins"])):
                    raise ValueError("chemins : liste de textes attendue")
                for k in ("chemin", "id", "texte", "motif"):
                    if k in champs and not isinstance(champs[k], str):
                        raise ValueError(f"{k} : texte attendu")
                r = at.carte_action(action, **champs)
                if action in ("ajouter", "retirer", "activer", "scanner"):
                    self._preferences()
                return self._json(r)
                at.sonder()
                return self._json(at._caps_public())
        except ValueError as e:
            return self._erreur(400, str(e))
        except Exception as e:  # noqa: BLE001
            return self._erreur(500, f"erreur interne : {type(e).__name__}")
        return self._erreur(404, "route inconnue")

    def _deposer(self):
        at = self.server.atelier
        n = int(self.headers.get("Content-Length") or 0)
        from .pieces import MAX_OCTETS
        if n <= 0 or n > MAX_OCTETS:
            raise ValueError("taille de fichier invalide (40 Mo au plus)")
        nom = unquote(self.headers.get("X-Nom", "piece"))
        data = self.rfile.read(n)
        return self._json(at.deposer(nom, data))

    def _dialogue_dossier(self, depart):
        try:
            r = subprocess.run([sys.executable, "-I", "-c", _DIALOGUE, str(depart)],
                               capture_output=True, text=True, timeout=600,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return os.path.normpath(r.stdout.strip()) if r.stdout.strip() else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def _memoriser_recent(self, dossier, droits):
        at = self.server.atelier
        rec = [r for r in at.config["recents"] if isinstance(r, dict) and r.get("dossier") != dossier]
        at.config["recents"] = [{"dossier": dossier, "droits": droits}] + rec[:7]
        self._preferences()

    def _preferences(self, **kw):
        at = self.server.atelier
        at.config.update(kw)
        try:
            config_mod.sauver_preferences(self.server.racine, at.config)
        except OSError:
            pass


_PAGE_403 = """<!DOCTYPE html><meta charset="utf-8"><title>Établi</title>
<body><h1>Établi</h1><p>Accès refusé : ouvrez Établi avec le lien affiché au lancement
(il contient une clé à usage local). Relancez <code>START.bat</code> si besoin.</p></body>"""


def demarrer(atelier, racine, port, dossier_propose=None):
    """Crée le serveur (essaie quelques ports si le premier est pris)."""
    derniere = None
    for p in range(port, port + 20):
        try:
            srv = Etabli(atelier, p, racine)
            srv.dossier_propose = dossier_propose
            return srv
        except OSError as e:
            derniere = e
    raise OSError(f"aucun port libre à partir de {port} : {derniere}")


def lancer_en_fond(srv):
    t = threading.Thread(target=srv.serve_forever, name="etabli-http", daemon=True)
    t.start()
    return t
