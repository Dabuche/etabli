"""Tests GrantStore (consigne 1b) : add/list/remove, persistance, refus, JSON corrompu."""
import json
import os
import shutil
import sys
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy, GrantStore  # noqa: E402
import fixtures  # noqa: E402

HARNESS_DIR = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


class GrantsTest(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        self.cfg = fixtures.new_dir("cfg")
        self.gpath = os.path.join(self.cfg, "grants.json")
        # security.json réelle (copiée dans le dossier de config de test)
        shutil.copy(os.path.join(HARNESS_DIR, "config", "security.json"),
                    os.path.join(self.cfg, "security.json"))
        self.store = GrantStore(self.gpath, harness_dir=HARNESS_DIR)

    def tearDown(self):
        fixtures.cleanup()

    def probe(self, directory):
        """Nom inexistant et unique (règle des tests d'interdiction)."""
        return os.path.join(directory, f"hm_probe_{uuid.uuid4().hex}")

    # ----- add / list / remove -----

    def test_add_list_remove(self):
        self.assertEqual(self.store.list(), [])
        self.store.add(self.ws, "rw")
        self.assertEqual(self.store.list(), [(os.path.realpath(self.ws), "rw")])
        self.assertTrue(self.store.remove(self.ws))
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.store.remove(self.ws))  # déjà retiré

    def test_mode_replacement(self):
        self.store.add(self.ws, "r")
        self.store.add(self.ws, "w")  # remplace, n'ajoute pas de doublon
        self.assertEqual(self.store.list(), [(os.path.realpath(self.ws), "w")])

    def test_persistence(self):
        self.store.add(self.ws, "rw")
        with open(self.gpath, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data, {"grants": [{"path": os.path.realpath(self.ws),
                                            "mode": "rw"}]})
        # nouvelle instance : relit le fichier
        self.assertEqual(GrantStore(self.gpath, harness_dir=HARNESS_DIR).list(),
                         [(os.path.realpath(self.ws), "rw")])

    # ----- refus de add (rien n'est créé, rien n'est écrit) -----

    def test_refuse_c_root(self):
        with self.assertRaises(ValueError):
            self.store.add("C:\\", "rw")
        self.assertEqual(self.store.list(), [])
        self.assertFalse(os.path.exists(self.gpath))

    def test_refuse_unc(self):
        unc = "\\\\hm-probe-" + uuid.uuid4().hex[:8] + "\\share"
        with self.assertRaises(ValueError):
            self.store.add(unc, "r")
        self.assertEqual(self.store.list(), [])

    def test_refuse_inexistant(self):
        p = self.probe(self.ws)  # nom inexistant et unique
        with self.assertRaises(ValueError):
            self.store.add(p, "r")
        self.assertFalse(os.path.exists(p))
        self.assertEqual(self.store.list(), [])

    def test_refuse_dossier_systeme(self):
        with self.assertRaises(ValueError):
            self.store.add(os.path.expandvars("%SystemRoot%"), "r")
        self.assertEqual(self.store.list(), [])

    def test_refuse_dossier_harnais(self):
        with self.assertRaises(ValueError):
            self.store.add(HARNESS_DIR, "rw")
        self.assertEqual(self.store.list(), [])

    def test_mode_invalide(self):
        with self.assertRaises(ValueError):
            self.store.add(self.ws, "x")
        with self.assertRaises(ValueError):
            self.store.add(self.ws, "rw+")
        self.assertEqual(self.store.list(), [])

    def test_refuse_racine_autre_disque_ok(self):
        # une racine de disque non-système (D:\) doit être acceptée (disque local)
        d_root = os.path.splitdrive(self.ws)[0] + "\\"
        self.store.add(d_root, "r")
        self.assertIn((os.path.realpath(d_root), "r"), self.store.list())

    # ----- JSON corrompu / absent -----

    def test_json_corrompu_grantstore(self):
        with open(self.gpath, "w", encoding="utf-8") as f:
            f.write("{pas du json")
        with self.assertRaises(ValueError):
            self.store.list()

    def test_from_config_grants_absents(self):
        # grants.json absent = aucun grant, pas d'erreur
        hn = fixtures.new_dir("hn")
        pol = Policy.from_config(self.cfg, hn)
        self.assertEqual(pol.grants, [])

    def test_from_config_json_corrompu(self):
        with open(os.path.join(self.cfg, "grants.json"), "w", encoding="utf-8") as f:
            f.write("[oops")
        with self.assertRaises(ValueError):
            Policy.from_config(self.cfg, fixtures.new_dir("hn"))

    def test_from_config_lit_les_grants(self):
        with open(self.gpath, "w", encoding="utf-8") as f:
            json.dump({"grants": [{"path": self.ws, "mode": "rw"}]}, f)
        pol = Policy.from_config(self.cfg, fixtures.new_dir("hn"))
        self.assertEqual(pol.grants, [(os.path.realpath(self.ws), "rw")])


if __name__ == "__main__":
    unittest.main()

class TestEffectiveRightsDossier(unittest.TestCase):
    """Régression (recette externe) : /grants affichait [-] pour le workspace (liste d'extensions appliquée aux dossiers)."""

    def test_dossier_workspace_rw(self):
        import json
        import fixtures
        from noyau.policy import Policy
        d = fixtures.new_dir("er")
        try:
            sec = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "security.json"), encoding="utf-8"))
            pol = Policy([], os.path.join(d, "harn"), security=sec, workspace=d)
            self.assertEqual(pol.effective_rights(d), "rw")
        finally:
            fixtures.cleanup()
