"""etabli.perimetre : droits par fichier ou dossier, choisis dans l'arborescence.

Une règle ne vaut que dans le dossier de travail. La règle la plus précise
(le plus long chemin) l'emporte ; sans règle, c'est le droit du dossier ouvert.
Les refus durs du noyau (secrets, zones système, extensions) passent TOUJOURS
avant : une règle ne peut jamais les lever. Les règles sont gardées dans
config/etabli.json (dossier d'Établi, interdit au modèle), jamais dans le
dossier de travail où le modèle pourrait les réécrire.
"""
import os

from noyau.policy import Denied, Policy

MODES = ("-", "r", "rw")


class PolicyEtabli(Policy):
    def __init__(self, *a, regles=None, **kw):
        super().__init__(*a, **kw)
        self.regles = {}                         # chemin réel normcase -> (rel, mode)
        for rel, mode in (regles or {}).items():
            try:
                self.poser(rel, mode)
            except ValueError:
                pass                             # règle périmée (fichier disparu, etc.)

    def _cle(self, rel):
        if self.workspace is None:
            raise ValueError("aucun dossier ouvert")
        rel = str(rel or "").replace("\\", "/").strip("/")
        if not rel or rel.startswith("../") or "/../" in "/" + rel + "/" or os.path.isabs(rel) or ":" in rel:
            raise ValueError("chemin relatif au dossier de travail attendu")
        real = os.path.realpath(os.path.join(self.workspace, rel))
        if not self._under(os.path.normcase(real), os.path.normcase(self.workspace)) \
                or os.path.normcase(real) == os.path.normcase(self.workspace):
            raise ValueError("hors du dossier de travail")
        return rel, os.path.normcase(real)

    def poser(self, rel, mode):
        """mode : "-", "r", "rw" ou None (revient au droit hérité)."""
        rel, cle = self._cle(rel)
        if mode is None:
            self.regles.pop(cle, None)
        elif mode in MODES:
            self.regles[cle] = (rel, mode)
        else:
            raise ValueError("droit : -, r, rw ou null")
        return rel

    def regle_de(self, real):
        r = self.regles.get(os.path.normcase(real))
        return r[1] if r else None

    def _grant_rights(self, real):
        rc = os.path.normcase(real)
        meilleur = None
        for cle, (_, mode) in self.regles.items():
            if self._under(rc, cle) and (meilleur is None or len(cle) > len(meilleur[0])):
                meilleur = (cle, mode)
        if meilleur is not None:
            return "".join(sorted(set(meilleur[1]) - {"-"})) or "-"
        return super()._grant_rights(real)

    def resolve_sans_regles(self, path, op):
        """Comme resolve, sans les règles utilisateur : pour que l'interface puisse
        encore déplier un dossier masqué au modèle. Refus durs inchangés."""
        self._syntax_check(path)
        real = self._real(path, self.workspace)
        self._drive_ok(real)
        self._hard_deny(real, op)
        if "r" not in Policy._grant_rights(self, real):
            raise Denied("hors_perimetre", "chemin hors des zones autorisées")
        return real

    def exporter(self):
        """{rel: mode} pour la sauvegarde (chemins tels que l'utilisateur les a vus)."""
        return {rel: mode for rel, mode in self.regles.values()}
