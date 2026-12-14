"""Tests écriture B : attaques (CRLF, non-UTF-8, concurrence) + undo_change."""
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.audit import Audit  # noqa: E402
from noyau.fileops import FileOps  # noqa: E402
import fixtures  # noqa: E402


def allow(kind, title, detail):
    return True


def deny(kind, title, detail):
    return False


def scripted(result=True, hook=None):
    def ap(kind, title, detail):
        if hook:
            hook()
        return result
    return ap


def cid_of(out):
    return out.split("change_id=")[1].split(" ")[0].split(",")[0].rstrip(")")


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

    def raw(self, p):
        with open(p, "rb") as f:
            return f.read()

    def put(self, p, data):
        with open(p, "wb") as f:
            f.write(data)

    def audit_text(self):
        with open(os.path.join(self.state, "audit.jsonl"), encoding="utf-8") as f:
            return f.read()


class TestAttaques(Base):
    def test_crlf_conservees(self):
        p = os.path.join(self.ws, "c.txt")
        self.put(p, b"alpha\r\nbeta\r\n")
        fo = self.fo(allow)
        fo.read_file(p)
        out = fo.edit_file(p, "beta", "BETA")
        self.assertTrue(out.startswith("OK"), out)
        self.assertEqual(self.raw(p), b"alpha\r\nBETA\r\n")

    def test_non_utf8_erreur(self):
        p = os.path.join(self.ws, "n.txt")
        data = b"alpha\n\xfe\xfd beta\n"
        self.put(p, data)
        fo = self.fo(allow)
        # hash injecté pour atteindre l'étape décodage (read_file le refuserait)
        fo._read_hashes[os.path.realpath(p)] = hashlib.sha256(data).hexdigest()
        out = fo.edit_file(p, "alpha", "A")
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertEqual(self.raw(p), data)

    def test_modifie_pendant_approbation(self):
        p = os.path.join(self.ws, "r.txt")
        self.put(p, b"alpha\nbeta\n")

        def hook():
            self.put(p, b"alpha\nBETA_inquiet\n")

        fo = self.fo(scripted(hook=hook))
        fo.read_file(p)
        out = fo.edit_file(p, "beta", "BETA")
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertIn("modifié pendant l'approbation", out)
        self.assertEqual(self.raw(p), b"alpha\nBETA_inquiet\n")
        self.assertFalse(os.path.exists(os.path.join(self.state, "backups")))


class TestUndo(Base):
    def test_undo_edit_restaure(self):
        p = os.path.join(self.ws, "u.txt")
        self.put(p, b"alpha\nbeta\n")
        fo = self.fo(allow)
        fo.read_file(p)
        out = fo.edit_file(p, "beta", "BETA")
        self.assertTrue(out.startswith("OK"), out)
        self.assertIn(cid_of(out), os.listdir(os.path.join(self.state, "backups")))
        out2 = fo.undo_change(cid_of(out))
        self.assertTrue(out2.startswith("OK"), out2)
        self.assertEqual(self.raw(p), b"alpha\nbeta\n")

    def test_undo_refus_et_id_inconnu(self):
        p = os.path.join(self.ws, "v.txt")
        self.put(p, b"un\n")
        fo = self.fo(allow)
        fo.read_file(p)
        self.assertTrue(fo.edit_file(p, "un", "DEUX").startswith("OK"))
        out = self.fo(deny).undo_change()
        self.assertTrue(out.startswith("REFUSE:"), out)
        self.assertEqual(self.raw(p), b"DEUX\n")   # « un » remplacé par « DEUX »
        out2 = self.fo(allow).undo_change("id_inexistant_9")
        self.assertTrue(out2.startswith("ERREUR:"), out2)

    def test_undo_refuse_si_fichier_change(self):
        p = os.path.join(self.ws, "w.txt")
        self.put(p, b"un\n")
        fo = self.fo(allow)
        fo.read_file(p)
        cid = cid_of(fo.edit_file(p, "un", "DEUX"))
        self.put(p, b"modifie a la main\n")
        res = fo.undo_change(cid)
        self.assertTrue(res.startswith(("ERREUR:", "REFUSE:")), res)
        self.assertEqual(self.raw(p), b"modifie a la main\n")

    def test_undo_creation_supprime_si_inchange(self):
        p = os.path.join(self.ws, "k.txt")
        fo = self.fo(allow)
        out = fo.create_file(p, "a_creer\n")
        self.assertTrue(out.startswith("OK"), out)
        res = fo.undo_change(cid_of(out))
        self.assertTrue(res.startswith("OK"), res)
        self.assertFalse(os.path.exists(p))

    def test_undo_creation_ne_pas_supprimer_si_change(self):
        p = os.path.join(self.ws, "m.txt")
        fo = self.fo(allow)
        out = fo.create_file(p, "a_creer\n")
        cid = cid_of(out)
        self.put(p, b"change apres coup\n")
        res = fo.undo_change(cid)
        self.assertTrue(res.startswith(("ERREUR:", "REFUSE:")), res)
        self.assertTrue(os.path.exists(p))

    def test_audit_jamais_le_contenu(self):
        p = os.path.join(self.ws, "sec.txt")
        fo = self.fo(allow)
        fo.create_file(p, "CONTENU_TOP_SECRET")
        fo.read_file(p)
        fo.edit_file(p, "CONTENU_TOP_SECRET", "modifie")
        txt = self.audit_text()
        self.assertIn("create_file", txt)
        self.assertIn("edit_file", txt)
        self.assertNotIn("CONTENU_TOP_SECRET", txt)


if __name__ == "__main__":
    unittest.main()