"""etabli.api : Établi depuis Python, sans interface.

    from etabli.api import Etabli
    with Etabli(r"D:\\projets\\demo", poste="atelier") as e:
        r = e.demander("Intègre sin(x)^2 entre 0 et pi")
        print(r.texte)

    # suivre le travail en direct
    with Etabli(dossier) as e:
        for ev in e.flux("Résume rapport.pdf"):
            if ev["type"] == "jeton":
                print(ev["texte"], end="")

Mêmes garde-fous que l'interface : même politique de chemins, mêmes refus
durs. Sans fonction `approuver`, toute écriture et toute commande sont refusées.
"""
import os
import queue
from dataclasses import dataclass, field

from . import config as config_mod
from .session import Atelier

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class Resultat:
    texte: str
    raison: str
    outils: list = field(default_factory=list)
    figures: list = field(default_factory=list)
    evenements: list = field(default_factory=list)


class Etabli:
    def __init__(self, dossier, droits="r", poste="analyse", niveau="prudent",
                 approuver=None, url=None, effort=None, memoire=None, skills=None):
        cfg = config_mod.charger(RACINE)
        # mémoire de projet : celle de config/etabli.json (active par défaut) ;
        # memoire=False pour des résultats reproductibles (CI)
        if memoire is not None:
            cfg["memoire"]["active"] = bool(memoire)
        if skills is not None:                   # skills=False : le modèle ne voit pas leur liste
            cfg["skills"]["proposer_au_modele"] = bool(skills)
        if url:
            cfg["serveur"]["url"] = url
            config_mod.valider(cfg)
        cfg["niveau"], cfg["poste"] = niveau, poste
        self._approuver = approuver
        self.atelier = Atelier(RACINE, cfg)
        self.atelier._demander = self._demander
        self.atelier.sonder()
        self.atelier.ouvrir(dossier, droits)
        self.atelier.choisir_poste(poste)
        self.atelier.choisir_niveau(niveau)
        if effort:
            self.atelier.choisir_effort(effort)

    def _demander(self, genre, titre, detail):
        if self._approuver is None:
            return "non"
        try:
            return "oui" if self._approuver(genre, titre, detail) else "non"
        except Exception:  # noqa: BLE001
            return "non"

    @property
    def modele(self):
        return self.atelier._caps_public()

    def deposer(self, chemin):
        """Copie un fichier (image, PDF, texte) sur l'établi ; rend l'id de pièce."""
        with open(chemin, "rb") as f:
            return self.atelier.deposer(os.path.basename(chemin), f.read())["id"]

    def flux(self, texte, pieces=(), poste=None, role=None):
        """Générateur d'événements du tour (jeton, pensee, outil, outil_fin, reponse, fin…)."""
        q = queue.Queue()
        self.atelier.bus.subscribe(q)
        try:
            ids = [self.deposer(p) if os.path.isfile(str(p)) else p for p in pieces]
            self.atelier.envoyer(texte, ids, poste, role)
            while True:
                ev = q.get()
                yield ev
                if ev["type"] == "fin":
                    t = self.atelier._tour                 # « fin » part avant la fin du fil : on l'attend
                    if t is not None:
                        t.join(timeout=10)
                    return
        finally:
            self.atelier.bus.unsubscribe(q)

    def demander(self, texte="", pieces=(), poste=None, role=None):
        """role : "verifier", "planifier", "resumer", "expliquer", "relire" ou un rôle perso."""
        evs, outils, figures, reponses = [], [], [], []
        fin = {"raison": "error", "texte": ""}
        for ev in self.flux(texte, pieces, poste, role):
            if ev["type"] in ("jeton", "pensee"):
                continue
            evs.append(ev)
            if ev["type"] == "outil":
                outils.append(ev["nom"])
            elif ev["type"] == "outil_fin":
                figures += ev.get("figures") or []
            elif ev["type"] == "reponse" and ev.get("texte"):
                reponses.append(ev["texte"])
            elif ev["type"] == "fin":
                fin = ev
        texte_final = reponses[-1] if reponses and fin["raison"] == "done" else (fin.get("texte") or "")
        return Resultat(texte=texte_final, raison=fin["raison"], outils=outils,
                        figures=figures, evenements=evs)

    def fermer(self):
        self.atelier.arreter()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()
        return False

