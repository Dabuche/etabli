"""Tests écriture A : create_file + edit_file (base et refus d'approbation)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.audit import Audit  # noqa: E402
from noyau.fileops import FileOps  # noqa: E402
import fixtures  # noqa: E402


class Approver:
    """Approbateur scripté (jamais input()) : résultat + crochet optionnel."""

    def __init__(self, result=True, hook=None):
        self.result = result
        self.hook = hook
        self.calls = []

    def __call__(self, kind, title, detail):
        self.calls.append((kind, title, detail))
        if self.hook:
            self.hook()
        return self.result


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        self.hn = fixtures.new_dir("hn")
        self.state = os.path.join(self.hn, "state")
        self.pol = Policy([(self.ws, "rw")], self.hn, workspace=self.ws)
        self.audit = Audit(os.path.join(self.state, "audit.jsonl"))

    def tearDown(self):
        fixtures.cleanup()

    def fo(self, ap):
        return FileOps(self.pol, ap, self.audit, self.state, self.ws)

    def write(self, rel, text):
        p = os.path.join(self.ws, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def read(self, p):
        with open(p, encoding="utf-8") as f:
            return f.read()

    def audit_text(self):
        with open(os.path.join(self.state, "audit.jsonl"), encoding="utf-8") as f:
            return f.read()


class TestCreate(Base):
    def test_create_ok_et_journalise(self):
        ap = Approver()
        out = self.fo(ap).create_file(os.path.join(self.ws, "n.txt"), "salut\n")
        self.assertTrue(out.startswith("OK"), out)
        self.assertIn("change_id=", out)
        self.assertEqual(self.read(os.path.join(self.ws, "n.txt")), "salut\n")
        self.assertEqual(ap.calls[0][0], "create")
        self.assertIn("create_file", self.audit_text())

    def test_create_refus_utilisateur_rien_ecrit(self):
        ap = Approver(result=False)
        p = os.path.join(self.ws, "non.txt")
        out = self.fo(ap).create_file(p, "SECRET_XYZ")
        self.assertTrue(out.startswith("REFUSE:"), out)
        self.assertFalse(os.path.exists(p))
        self.assertFalse(os.path.exists(os.path.join(self.state, "backups")))
        self.assertNotIn("SECRET_XYZ", self.audit_text())

    def test_create_fichier_existant(self):
        p = self.write("ex.txt", "ancien")
        ap = Approver()
        out = self.fo(ap).create_file(p, "nouveau")
        self.assertTrue(out.startswith("REFUSE:"), out)
        self.assertEqual(self.read(p), "ancien")
        self.assertEqual(ap.calls, [])          # pas d'approbation inutile

    def test_create_extension_et_hors_perimetre(self):
        fo = self.fo(Approver())
        hors = fixtures.new_dir("horsw")
        self.assertTrue(fo.create_file(os.path.join(hors, "z.txt"), "z")
                        .startswith("REFUSE:"))
        self.assertTrue(fo.create_file(os.path.join(self.ws, "x.exe"), "x")
                        .startswith("REFUSE:"))
        self.assertFalse(os.path.exists(os.path.join(self.ws, "x.exe")))

    def test_create_course_pendant_approbation(self):
        target = os.path.join(self.ws, "race.txt")

        def hook():
            with open(target, "w", encoding="utf-8") as f:
                f.write("pose pendant l'approbation")

        out = self.fo(Approver(hook=hook)).create_file(target, "contenu_harnais")
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertEqual(self.read(target), "pose pendant l'approbation")

    def test_create_sous_dossiers_zones_ecriture(self):
        out = self.fo(Approver()).create_file(
            os.path.join(self.ws, "a", "b", "f.txt"), "d")
        self.assertTrue(out.startswith("OK"), out)
        self.assertEqual(self.read(os.path.join(self.ws, "a", "b", "f.txt")), "d")


class TestEditBase(Base):
    def setUp(self):
        super().setUp()
        self.p = self.write("e.txt", "alpha\nbeta\ngamma\n")

    def test_edit_ok(self):
        ap = Approver()
        fo = self.fo(ap)
        fo.read_file(self.p)
        out = fo.edit_file(self.p, "beta", "BETA")
        self.assertTrue(out.startswith("OK"), out)
        self.assertIn("+1/-1", out)
        self.assertEqual(self.read(self.p), "alpha\nBETA\ngamma\n")
        self.assertEqual(ap.calls[0][0], "edit")
        self.assertIn("beta", ap.calls[0][2])       # le diff passe à l'approbateur
        self.assertIn("edit_file", self.audit_text())

    def test_edit_sans_lecture_preealable(self):
        fo = self.fo(Approver())
        out = fo.edit_file(self.p, "alpha", "A")
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertIn("lis d'abord", out)

    def test_edit_modifie_depuis_lecture(self):
        fo = self.fo(Approver())
        fo.read_file(self.p)
        with open(self.p, "w", encoding="utf-8") as f:
            f.write("totalement autre\n")
        out = fo.edit_file(self.p, "autre", "AUTRE")
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertIn("modifié depuis la lecture", out)
        self.assertEqual(self.read(self.p), "totalement autre\n")

    def test_edit_old_text_absent_ou_ambiguous(self):
        fo = self.fo(Approver())
        fo.read_file(self.p)
        self.assertTrue(fo.edit_file(self.p, "zebre", "Z").startswith("ERREUR:"))
        self.write("dup.txt", "x\nx\n")
        fo.read_file(os.path.join(self.ws, "dup.txt"))
        out = fo.edit_file(os.path.join(self.ws, "dup.txt"), "x", "y")
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertIn("2 fois", out)
        self.assertEqual(self.read(os.path.join(self.ws, "dup.txt")), "x\nx\n")

    def test_edit_refus_utilisateur_rien_modifie(self):
        ap = Approver(result=False)
        fo = self.fo(ap)
        fo.read_file(self.p)
        out = fo.edit_file(self.p, "beta", "BETA")
        self.assertTrue(out.startswith("REFUSE:"), out)
        self.assertEqual(self.read(self.p), "alpha\nbeta\ngamma\n")
        self.assertFalse(os.path.exists(os.path.join(self.state, "backups")))


if __name__ == "__main__":
    unittest.main()