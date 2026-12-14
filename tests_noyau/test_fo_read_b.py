"""Tests FileOps B : search_files, search_symbols, jonction, jamais d'exception."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.audit import Audit  # noqa: E402
from noyau.fileops import FileOps  # noqa: E402
import fixtures  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        self.hn = fixtures.new_dir("hn")
        self.pol = Policy([(self.ws, "rw")], self.hn, workspace=self.ws)
        self.audit = Audit(os.path.join(self.hn, "state", "audit.jsonl"))
        self.fo = FileOps(self.pol, lambda k, t, d: False, self.audit,
                          os.path.join(self.hn, "state"), self.ws)

    def tearDown(self):
        fixtures.cleanup()

    def write(self, rel, text):
        p = os.path.join(self.ws, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    # ----- search_files -----

    def test_search_files_normal_et_regex(self):
        self.write("src/a.py", "x = 1\n# TODO: corriger\ny = 2\n")
        self.write("src/b.txt", "TODO literal\n")
        out = self.fo.search_files("TODO", self.ws)
        self.assertIn("src/a.py:2:", out)          # chemins relatifs avec « / »
        self.assertIn("src/b.txt:1:", out)
        out2 = self.fo.search_files(r"TODO\d+", self.ws, regex=True)
        self.assertEqual(out2, "AUCUN_RESULTAT")       # regex stricte : rien

    def test_search_files_glob_et_troncature(self):
        for i in range(10):
            self.write(f"f{i}.py", f"marqueur {i}\n")
        self.write("z.txt", "marqueur txt\n")
        out = self.fo.search_files("marqueur", self.ws, glob="*.py",
                                   max_results=3)
        self.assertEqual(len(out.splitlines()), 4)     # 3 résultats + note
        self.assertIn("tronqués", out)
        self.assertNotIn("z.txt", out)

    def test_search_files_refus_et_cache(self):
        self.write(".env", "motcache\n")
        self.write("ok.txt", "motcache\n")
        out = self.fo.search_files("motcache", self.ws)
        self.assertIn("ok.txt", out)
        self.assertNotIn(".env", out)
        hors = fixtures.new_dir("hors3")
        with open(os.path.join(hors, "z.txt"), "w") as f:
            f.write("motcache")
        self.assertTrue(self.fo.search_files("motcache", hors).startswith("REFUSE:"))
        self.assertTrue(self.fo.search_files("motcache", "..").startswith("REFUSE:"))

    def test_search_files_arguments_invalides(self):
        for bad in (None, "", "\x00"):
            out = self.fo.search_files(bad, self.ws)
            self.assertTrue(out.startswith(("ERREUR:", "REFUSE:")), out)
        self.assertTrue(self.fo.search_files("(", self.ws, regex=True)
                        .startswith("ERREUR:"))

    # ----- search_symbols -----

    def test_search_symbols_python_et_js(self):
        self.write("m.py", "def alpha():\n    pass\n\nclass Beta:\n    pass\n")
        self.write("m.js", "function alpha() {}\nconst gamma = 1;\n"
                    "class Delta {}\n")
        out = self.fo.search_symbols("alpha", self.ws)
        self.assertIn("def alpha", out)
        self.assertIn("function alpha", out)
        out2 = self.fo.search_symbols("Beta", self.ws, kind="class")
        self.assertIn("class Beta", out2)
        self.assertNotIn("def", out2)
        self.assertEqual(self.fo.search_symbols("gamma", self.ws, kind="fn"),
                         "AUCUN_RESULTAT")   # « fn » = Rust seulement

    def test_search_symbols_invalides(self):
        self.assertTrue(self.fo.search_symbols(None).startswith("ERREUR:"))
        self.assertTrue(self.fo.search_symbols("").startswith("ERREUR:"))
        self.assertTrue(self.fo.search_symbols("a b").startswith("ERREUR:"))
        self.assertTrue(self.fo.search_symbols("alpha", kind="zebie")
                        .startswith("ERREUR:"))

    # ----- jonction sortante -----

    def test_jonction_non_suivie(self):
        hors = fixtures.new_dir("cible")
        with open(os.path.join(hors, "secret.txt"), "w") as f:
            f.write("visible?")
        lien = os.path.join(self.ws, "lien")
        try:
            import _winapi
            _winapi.CreateJunction(hors, lien)
        except (ImportError, OSError, AttributeError):
            self.skipTest("jonction non créable ici")
        out = self.fo.list_files(self.ws, recursive=True)
        self.assertNotIn("secret.txt", out)
        self.assertNotIn("lien", out)
        r = self.fo.read_file(os.path.join(lien, "secret.txt"))
        self.assertTrue(r.startswith("REFUSE:"), r)     # realpath hors grants

    # ----- contrat : jamais d'exception -----

    def test_jamais_exception(self):
        appels = (
            lambda: self.fo.list_files(None),
            lambda: self.fo.list_files(""),
            lambda: self.fo.read_file(None),
            lambda: self.fo.read_file(""),
            lambda: self.fo.read_file("\x00"),
            lambda: self.fo.search_files(None),
            lambda: self.fo.search_files(""),
            lambda: self.fo.search_symbols(None),
            lambda: self.fo.search_symbols(""),
            lambda: self.fo.get_file_info(None),
            lambda: self.fo.get_file_info(""),
            lambda: self.fo.get_file_info("\x00"),
        )
        for appel in appels:
            out = appel()
            self.assertIsInstance(out, str)
            self.assertTrue(out.startswith(("REFUSE:", "ERREUR:")), out)


if __name__ == "__main__":
    unittest.main()