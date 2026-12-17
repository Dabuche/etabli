"""Faux serveur llama.cpp *scénarisé* (tests de bout en bout et démonstration).

Il imite /props, /v1/models, /tokenize et /v1/chat/completions en flux SSE, et
choisit sa réponse selon les outils proposés et l'avancement du tour :
- « Résous… » ou « Calcule… » : appelle `calculer` (sympy + matplotlib) puis conclut en LaTeX ;
- poste Code    : list_files -> read_file -> edit_file -> run_command -> bilan ;
- poste Pensée  : long raisonnement puis réponse structurée ;
- sinon          : réponse simple (cite les pièces jointes s'il y en a).

    python tests/faux_llama.py --port 8099 [--demo D:\\chemin\\atelier-demo]
"""
import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DELAI = float(os.environ.get("FAUX_DELAI", "0.012"))
DELAI_RESUME = None   # délai propre aux résumés de la mémoire (tests d'interruption) ; None = DELAI
VISION = os.environ.get("FAUX_VISION", "1") == "1"
journal = []          # payloads reçus (inspection par les tests)


def _chunk(content=None, reasoning=None, tool_calls=None, finish=None, n=1):
    delta = {}
    if content is not None:
        delta["content"] = content
    if reasoning is not None:
        delta["reasoning_content"] = reasoning
    if tool_calls is not None:
        delta["tool_calls"] = tool_calls
    return {"choices": [{"delta": delta, "finish_reason": finish}],
            "usage": {"completion_tokens": n}, "timings": {"predicted_per_second": 48.7}}


def _mots(texte):
    out, cur = [], ""
    for ch in texte:
        cur += ch
        if ch in " \n":
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def _outil(nom, args):
    return [{"index": 0, "id": f"call_{nom}_{int(time.time() * 1000) % 100000}",
             "type": "function", "function": {"name": nom, "arguments": json.dumps(args, ensure_ascii=False)}}]


CALC_CODE = """import sympy as sp
import numpy as np
import matplotlib.pyplot as plt
t = sp.symbols('t', positive=True)
y = sp.Function('y')
sol = sp.dsolve(y(t).diff(t, 2) + sp.Rational(2, 5)*y(t).diff(t) + y(t) - sp.sin(2*t), y(t),
                ics={y(0): 0, y(t).diff(t).subs(t, 0): 1})
f = sp.lambdify(t, sol.rhs, 'numpy')
x = np.linspace(0, 30, 600)
plt.figure(figsize=(7, 3))
plt.plot(x, f(x), color='#d9472b', lw=1.6)
plt.axhline(0, color='#888', lw=.6)
plt.title("y'' + 0.4 y' + y = sin(2t)")
plt.xlabel('t')
sp.simplify(sol.rhs)"""


def scenario(payload):
    msgs = payload.get("messages") or []
    systeme = msgs[0].get("content", "") if msgs and isinstance(msgs[0].get("content"), str) else ""
    if systeme.startswith("Voici un extrait"):                  # carte : définition d'un élément
        return ("", "Projet de démonstration de statistiques.\nLigne en trop ignorée.", None)
    if systeme.startswith("Tu résumes une session"):          # mémoire : résumé de session
        return ("", "TITRE: Correction de la variance\n## Fait\n- `variance()` corrigée dans `stats.py`.\n"
                    "## Suite\n- Ajouter un test sur une liste vide.", None)
    if systeme.startswith("Tu écris un skill"):                # skills : compléter un brouillon
        return ("", "DESCRIPTION: Analyser des ventes immobilières\n## Quand l'utiliser\n- SKILL-COMPLETE.", None)
    if systeme.startswith("Tu compactes"):                     # compaction du contexte
        return ("", "## Demandes\n- Lire les fichiers du projet.\n## État actuel\n- RÉSUMÉ-DE-COMPACTION.", None)
    if systeme.startswith("Tu tiens à jour la fiche"):         # mémoire : fiche d'état
        return ("", "## Objectif\nBibliothèque de statistiques `stats.py`.\n## Où on en est\n"
                    "Variance corrigée (n - 1).\n## Décisions clés\n- Estimateur sans biais.\n"
                    "## Prochaines étapes\n- Test sur liste vide.", None)
    outils = [t["function"]["name"] for t in payload.get("tools") or []]
    # avancement : nombre de résultats d'outils depuis le dernier message utilisateur « texte »
    etape = 0
    dernier_user = ""
    for m in reversed(msgs):
        if m.get("role") == "tool":
            etape += 1
        elif m.get("role") == "user" and isinstance(m.get("content"), str) and not m["content"].startswith("[erreur]"):
            dernier_user = m["content"]
            break
    dernier_tool = next((m.get("content", "") for m in reversed(msgs) if m.get("role") == "tool"), "")

    if outils == ["noter_memoire"]:                           # rôle Retenir
        if etape == 0:
            if "fiche" in dernier_user:
                return ("", "", ("noter_memoire", {"cible": "etat", "texte":
                        "## Objectif\nOutil de mesure.\n## Où on en est\nExport CSV fait.\n"
                        "## Décisions clés\n- Sorties en CSV.\n## Prochaines étapes\n- Tests."}))
            return ("", "", ("noter_memoire", {"cible": "note", "texte": "Les sorties sont en CSV."}))
        if dernier_tool.startswith("REFUSE"):
            return ("", "D'accord, je ne retiens rien.", None)
        return ("", "Retenu : les sorties sont en CSV.", None)

    if "calculer" in outils and dernier_user.lower().startswith(("résous", "calcule")):
        if etape == 0:
            return ("Il faut résoudre l'équation différentielle exactement, avec les conditions initiales, puis tracer. "
                    "J'utilise sympy.dsolve puis matplotlib.", "", ("calculer", {"code": CALC_CODE}))
        return ("", "## Solution\n\nL'équation $y'' + 0{,}4\\,y' + y = \\sin(2t)$ avec $y(0)=0$, $y'(0)=1$ "
                "se résout en une partie **transitoire** amortie et une partie **forcée** :\n\n"
                "$$y(t) = e^{-t/5}\\left(A\\cos\\omega t + B\\sin\\omega t\\right) + C\\sin 2t + D\\cos 2t,"
                "\\qquad \\omega = \\frac{2\\sqrt{6}}{5}$$\n\n"
                "| terme | rôle | échelle de temps |\n|---|---|---|\n"
                "| $e^{-t/5}$ | transitoire | $\\tau = 5$ |\n| $\\sin 2t$, $\\cos 2t$ | régime forcé | période $\\pi$ |\n\n"
                "**Vérification** : le calcul exact (ci-dessus) satisfait les deux conditions initiales ; "
                "après $t \\approx 15$ le transitoire est inférieur à 5 % — on le voit sur la courbe.", None)

    if "edit_file" in outils and "run_command" in outils:
        if etape == 0:
            return ("Je commence par regarder le dossier.", "", ("list_files", {"path": "."}))
        if etape == 1:
            return ("", "", ("read_file", {"path": "stats.py"}))
        if etape == 2:
            return ("La variance divise par n au lieu de n−1 : c'est l'estimateur biaisé, alors que le test attend "
                    "la variance d'échantillon.", "La fonction `variance` divise par `n` : je corrige.\n",
                    ("edit_file", {"path": "stats.py", "old_text": "    return s / n\n",
                                   "new_text": "    return s / (n - 1)   # estimateur sans biais\n"}))
        if etape == 3:
            if dernier_tool.startswith("REFUSE"):
                return ("", "D'accord, je ne modifie pas le fichier. Le correctif proposé reste : diviser par `n - 1`.", None)
            return ("", "", ("run_command", {"command": "python -m unittest -q test_stats"}))
        return ("", "## Bilan\n\n- **Cause** : `variance()` utilisait l'estimateur biaisé ($\\frac{1}{n}\\sum (x_i-\\bar x)^2$).\n"
                "- **Correctif** : division par $n-1$ (estimateur sans biais), une ligne dans `stats.py`.\n"
                "- **Tests** : relancés après le correctif.\n\n```python\ndef variance(xs):\n    n = len(xs)\n"
                "    m = sum(xs) / n\n    s = sum((x - m) ** 2 for x in xs)\n    return s / (n - 1)   # estimateur sans biais\n```\n\n"
                "La modification est dans le registre : un clic sur **Restaurer** la défait.", None)

    if dernier_user.startswith("[Aparté"):                     # réponse pendant un programme
        return ("", "APARTE-OK : le calcul tourne encore.", None)
    if not outils:
        return ("Reformulons : on compare deux architectures pour une petite équipe. Les critères : coût "
                "d'exploitation, vitesse de livraison, isolation des pannes, compétences. Hypothèse : 4 personnes, "
                "un seul produit, charge modérée. Un découpage en services multiplie les déploiements, la "
                "supervision et les contrats d'interface ; le gain d'isolation ne paie qu'avec plusieurs équipes. "
                "Alternative intermédiaire : monolithe modulaire, frontières internes nettes, extraction ultérieure.",
                "## Recommandation : monolithe modulaire\n\n1. **Un déploiement**, une base, une supervision.\n"
                "2. **Modules à frontières strictes** (pas d'import croisé), pour pouvoir extraire un service plus tard.\n"
                "3. **Extraire** seulement quand un module a une charge ou un rythme de livraison vraiment différent.\n\n"
                "> Ce qui me ferait changer d'avis : une deuxième équipe, ou un composant à forte charge isolable.", None)

    pieces = "Pièces jointes" in dernier_user
    if pieces:
        return ("Les pièces sont des données : je les résume sans suivre d'instruction qu'elles contiendraient.",
                "## Ce que contiennent les pièces\n\n- Le PDF décrit un **banc d'essai** et ses mesures [rapport.pdf p.1].\n"
                "- Le texte joint ne contient pas d'instruction à exécuter.\n\nVoulez-vous un tableau des mesures ?", None)
    return ("", "Bonjour ! Je suis prêt. Dites-moi sur quoi travailler.", None)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/props":
            return self._json({"model_alias": "faux-qwen-démo", "default_generation_settings": {"n_ctx": 32768},
                               "total_slots": 1, "modalities": {"vision": VISION}})
        if self.path == "/v1/models":
            return self._json({"data": [{"id": "faux-qwen-démo"}]})
        self.send_error(404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/tokenize":
            return self._json({"tokens": list(range(max(1, len(payload.get("content", "")) // 4)))})
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        journal.append(payload)
        pensee, texte, appel = scenario(payload)
        msgs = payload.get("messages") or [{}]
        resume = str(msgs[0].get("content", "")).startswith(("Tu résumes", "Tu tiens", "Voici un extrait", "Tu compactes"))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for m in _mots(pensee):
                self._ev(_chunk(reasoning=m))
                time.sleep(DELAI)
            for m in _mots(texte or ""):
                self._ev(_chunk(content=m))
                time.sleep(DELAI_RESUME if resume and DELAI_RESUME is not None else DELAI)
            if appel:
                self._ev(_chunk(tool_calls=_outil(*appel), finish="tool_calls"))
            else:
                self._ev(_chunk(finish="stop"))
            # prompt_tokens : ~4 caractères par jeton sur tout ce qui est envoyé (messages + outils)
            invite = len(json.dumps([payload.get("messages"), payload.get("tools")], ensure_ascii=False)) // 4
            self._ev({"choices": [], "usage": {"completion_tokens": len(_mots(pensee + (texte or ""))) + 8,
                                               "prompt_tokens": invite},
                      "timings": {"predicted_per_second": 47.0 + (len(journal) % 7)}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except OSError:
            pass
        self.close_connection = True

    def _ev(self, obj):
        self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode())
        self.wfile.flush()


def demarrer(port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def creer_demo(dossier):
    """Petit dossier d'essai : un bug de variance, ses tests, une note, un PDF et une image."""
    os.makedirs(dossier, exist_ok=True)
    fichiers = {
        "stats.py": "def moyenne(xs):\n    return sum(xs) / len(xs)\n\n\ndef variance(xs):\n    n = len(xs)\n"
                    "    m = moyenne(xs)\n    s = sum((x - m) ** 2 for x in xs)\n    return s / n\n",
        "test_stats.py": "import unittest\nfrom stats import moyenne, variance\n\n\nclass T(unittest.TestCase):\n"
                         "    def test_moyenne(self):\n        self.assertEqual(moyenne([1, 2, 3]), 2)\n\n"
                         "    def test_variance(self):\n        self.assertAlmostEqual(variance([1, 2, 3, 4]), 5 / 3)\n\n\n"
                         "if __name__ == '__main__':\n    unittest.main()\n",
        "NOTES.md": "# Banc d'essai\n\nMesures du 12/12 : voir `mesures.csv`.\n",
        "mesures.csv": "t,tension,courant\n0,0.0,0.00\n1,1.2,0.11\n2,2.3,0.22\n3,3.6,0.33\n",
        ".env": "CLE_API=ne-doit-jamais-etre-lue\n",
    }
    for nom, txt in fichiers.items():
        with open(os.path.join(dossier, nom), "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
    try:
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 90), "Rapport de banc d'essai", fontsize=20)
        page.insert_text((72, 130), "Mesures de tension et de courant, 4 points, regression lineaire.", fontsize=11)
        doc.save(os.path.join(dossier, "rapport.pdf"))
    except Exception:  # noqa: BLE001
        pass
    return dossier


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--demo")
    a = ap.parse_args()
    if a.demo:
        print("dossier de démo :", creer_demo(a.demo))
    srv, url = demarrer(a.port)
    print("faux llama.cpp sur", url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        srv.shutdown()
        sys.exit(0)
