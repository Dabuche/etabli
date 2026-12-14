"""etabli.historique : ce que l'utilisateur a tapé dans la zone de saisie, rappelé avec
la flèche du haut, même après avoir fermé Établi.

Rangé dans state/historique.json (propre à ce PC, hors de portée du modèle) et non dans
le navigateur : changer le port d'Établi ne le perd pas.
"""
import json
import os
import threading

MAX_ENTREES = 200
MAX_CARACTERES = 20000


class Historique:
    def __init__(self, etat_dir):
        self.chemin = os.path.join(etat_dir, "historique.json")
        self._verrou = threading.Lock()

    def lire(self):
        try:
            with open(self.chemin, encoding="utf-8") as f:
                d = json.load(f)
            return [x for x in d if isinstance(x, str)][-MAX_ENTREES:] if isinstance(d, list) else []
        except (OSError, ValueError):
            return []

    def ajouter(self, texte):
        t = str(texte or "")
        if not t.strip() or len(t) > MAX_CARACTERES:
            return self.lire()
        with self._verrou:
            h = [x for x in self.lire() if x != t] + [t]     # pas de doublon : le plus récent en bas
            h = h[-MAX_ENTREES:]
            os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
            tmp = self.chemin + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(h, f, ensure_ascii=False)
            os.replace(tmp, self.chemin)
        return h
