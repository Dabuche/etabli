"""Tests de hm/audit.py : journalisation, expurgation, robustesse."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.audit import Audit, _scrub  # noqa: E402
import fixtures  # noqa: E402


class TestAuditLog(unittest.TestCase):
    def setUp(self):
        self.d = fixtures.new_dir("audit")
        self.path = os.path.join(self.d, "state", "audit.jsonl")
        self.a = Audit(self.path)

    def tearDown(self):
        fixtures.cleanup()

    def test_log_ecrit_ligne_json(self):
        self.a.log("cmd", target="python x.py", decision="allow",
                   result="ok", detail="detail")
        entries = self.a.read_last()
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertIn("ts", e)
        self.assertEqual(e["action"], "cmd")
        self.assertEqual(e["target"], "python x.py")
        self.assertEqual(e["decision"], "allow")
        self.assertEqual(e["result"], "ok")
        self.assertEqual(e["detail"], "detail")

    def test_dossier_cree_au_besoin(self):
        self.assertFalse(os.path.isdir(os.path.dirname(self.path)))
        self.a.log("x")
        self.assertTrue(os.path.isfile(self.path))

    def test_toutes_decisions(self):
        for dec in ("allow", "deny", "ask", "approved", "rejected"):
            self.a.log("a", decision=dec)
        self.assertEqual(len(self.a.read_last()), 5)

    def test_longueur_max_500(self):
        self.a.log("a" * 600, target="t" * 600, detail="d" * 600)
        e = self.a.read_last()[-1]
        self.assertEqual(len(e["action"]), 500)
        self.assertEqual(len(e["target"]), 500)
        self.assertEqual(len(e["detail"]), 500)

    def test_ne_leve_jamais(self):
        # chemin impossible (dossier inexistant sur lecteur invalide)
        bad = Audit("Z:\\inexistant\\audit.jsonl")
        bad.log("x", target=None, decision="allow")  # ne doit pas lever
        # chemin valide mais dossier verrouillé en lecture : on simule avec
        # un fichier à la place du dossier
        f = os.path.join(self.d, "blocker")
        with open(f, "w") as fh:
            fh.write("x")
        blocked = Audit(os.path.join(f, "sub", "audit.jsonl"))
        blocked.log("y")  # ne doit pas lever


class TestScrub(unittest.TestCase):
    def test_cle_sk(self):
        out = _scrub("use sk-abc1234567890XYZ here")
        self.assertNotIn("sk-abc", out)
        self.assertIn("[REDACTED]", out)

    def test_cle_ghp_et_akia(self):
        self.assertNotIn("ghp_", _scrub("ghp_" + "A" * 30))
        self.assertNotIn("AKIA", _scrub("AKIA" + "B" * 16))

    def test_bearer(self):
        out = _scrub("Authorization: Bearer abc123token")
        self.assertNotIn("abc123token", out)
        self.assertIn("Bearer [REDACTED]", out)

    def test_password_token_secret(self):
        for s in ("password=hunter2", "token=xyz", "secret: abc",
                  "PASSWORD = p@ss", "api_key=AAA"):
            self.assertNotIn("hunter2", _scrub(s))
            self.assertIn("[REDACTED]", _scrub(s))

    def test_cle_privee_pem(self):
        pem = ("-----BEGIN RSA PRIVATE KEY-----\n"
               "MIIEog...long...\n"
               "-----END RSA PRIVATE KEY-----")
        out = _scrub("avant\n" + pem + "\naprès")
        self.assertNotIn("MIIEog", out)
        self.assertIn("[REDACTED]", out)

    def test_none_et_non_chaine(self):
        self.assertIsNone(_scrub(None))
        self.assertEqual(_scrub(123), "123")

    def test_pas_de_contenu_fichier_incline(self):
        # l'audit n'embarque jamais le contenu d'un fichier : simple vérif
        # que _scrub ne dépile rien de bizarre
        self.assertEqual(_scrub("normal text"), "normal text")


if __name__ == "__main__":
    unittest.main()