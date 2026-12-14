"""Tests FileOps A : list_files, read_file, get_file_info (cas normaux + refus)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.audit import Audit  # noqa: E402
from noyau.fileops import FileOps  # noqa: E402
import fixtures  # noqa: E402


def deny_approver(kind, title, detail):
    return False


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        self.hn = fixtures.new_dir("hn")
        self.pol = Policy([(self.ws, "rw")], self.hn, workspace=self.ws)
        self.audit = Audit(os.path.join(self.hn, "state", "audit.jsonl"))
        self.fo = FileOps(self.pol, deny_approver, self.audit,
                          os.path.join(self.hn, "state"), self.ws)

    def tearDown(self):
        fixtures.cleanup()

    def write(self, rel, text):
        p = os.path.join(self.ws, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_list_files_normal_et_recursif(self):
        self.write("a.txt", "x")
        self.write("sub/c.txt", "y")
        out = self.fo.list_files(self.ws)
        self.assertIn("a.txt", out)
        self.assertIn("sub/", out)           # dossiers montrés (consigne 3c)
        self.assertNotIn("c.txt", out)       # mais pas leur contenu (non récursif)
        out2 = self.fo.list_files(self.ws, recursive=True)
        self.assertIn("sub/c.txt", out2)          # chemins relatifs avec « / »

    def test_list_files_ignores_bruit(self):
        self.write(".git/config", "g")
        self.write("__pycache__/x.pyc", "p")
        self.write("node_modules/m.js", "m")
        self.write("ok.txt", "o")
        out = self.fo.list_files(self.ws, recursive=True)
        self.assertIn("ok.txt", out)
        for interdit in (".git", "__pycache__", "node_modules"):
            self.assertNotIn(interdit, out)

    def test_list_files_refuse_hors_perimetre_et_dotdot(self):
        hors = fixtures.new_dir("hors")
        with open(os.path.join(hors, "z.txt"), "w") as f:
            f.write("z")
        self.assertTrue(self.fo.list_files(hors).startswith("REFUSE:"))
        self.assertTrue(self.fo.list_files("..").startswith("REFUSE:"))
        self.assertTrue(self.fo.list_files(os.path.join(self.ws, "..", ".."))
                        .startswith("REFUSE:"))

    def test_list_files_cache_fichier_refuse_politique(self):
        self.write("ok.txt", "o")
        self.write(".env", "SECRET=1")          # nom refusé par security.json
        out = self.fo.list_files(self.ws)
        self.assertIn("ok.txt", out)
        self.assertNotIn(".env", out)

    def test_read_file_lignes_numerotees(self):
        self.write("f.txt", "alpha\nbeta\ngamma\n")
        out = self.fo.read_file(os.path.join(self.ws, "f.txt"))
        self.assertIn("1| alpha", out)
        self.assertIn("3| gamma", out)

    def test_read_file_troncature_explicite(self):
        self.write("g.txt", "\n".join(f"ligne {i}" for i in range(200)))
        out = self.fo.read_file(os.path.join(self.ws, "g.txt"), max_chars=200)
        self.assertLess(len(out), 400)
        self.assertIn("lignes de plus, utilise start_line=", out)

    def test_read_file_memorise_hash(self):
        import hashlib
        p = self.write("h.txt", "contenu\n")
        with open(p, "rb") as f:
            attendu = hashlib.sha256(f.read()).hexdigest()   # fins de ligne Windows
        self.fo.read_file(p)
        self.assertEqual(self.fo._read_hashes[os.path.realpath(p)], attendu)

    def test_read_file_refuse_env_binaire_trop_gros(self):
        self.write(".env", "S=1")
        self.assertTrue(self.fo.read_file(os.path.join(self.ws, ".env"))
                        .startswith("REFUSE:"))
        pb = os.path.join(self.ws, "b.bin")
        with open(pb, "wb") as f:
            f.write(b"\x00\x01\x02")
        self.assertTrue(self.fo.read_file(pb).startswith("REFUSE:"))
        pt = self.write("t.txt", "x" * 50)
        self.fo.limits["max_file_bytes"] = 10
        self.assertTrue(self.fo.read_file(pt).startswith("REFUSE:"))

    def test_read_file_arguments_invalides(self):
        for bad in (None, "", "   "):
            out = self.fo.read_file(bad)
            self.assertTrue(out.startswith("ERREUR:") or
                            out.startswith("REFUSE:"), out)
            self.assertTrue(out.startswith("ERREUR:"), out)

    def test_read_file_chemin_hors_perimetre(self):
        hors = fixtures.new_dir("hors2")
        with open(os.path.join(hors, "z.txt"), "w") as f:
            f.write("z")
        self.assertTrue(self.fo.read_file(os.path.join(hors, "z.txt"))
                        .startswith("REFUSE:"))

    def test_get_file_info(self):
        p = self.write("i.txt", "une\nligne\n")
        taille = os.path.getsize(p)   # « \n » -> « \r\n » en écriture texte Windows
        out = self.fo.get_file_info(p)
        for attendu in (f"taille={taille}", "lignes=2", "hash=", "droits=rw"):
            self.assertIn(attendu, out)

    def test_audit_journalise_sans_contenu(self):
        self.write("j.txt", "MOTSECRET\n")
        self.fo.read_file(os.path.join(self.ws, "j.txt"))
        with open(os.path.join(self.hn, "state", "audit.jsonl"),
                  encoding="utf-8") as f:
            lignes = f.read()
        self.assertIn("read_file", lignes)
        self.assertIn("allow", lignes)
        self.assertNotIn("MOTSECRET", lignes)


if __name__ == "__main__":
    unittest.main()