"""ask_claude : désactivé par défaut, approbation du texte exact, script fixe."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.audit import Audit  # noqa: E402
from noyau.fileops import FileOps  # noqa: E402
import fixtures  # noqa: E402

SEC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "config", "security.json"), encoding="utf-8"))
Q = "Je suis bloque sur une erreur de test unitaire dans calc.py ligne 12, j'ai essaye deux correctifs sans succes."


class T(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        hn = fixtures.new_dir("hn")
        self.state = os.path.join(hn, "state")
        self.script = os.path.join(hn, "fake.ps1")
        with open(self.script, "w", encoding="utf-8") as f:
            f.write('param([string]$q)\nWrite-Output ("REPONSE: " + $q.Length)\n')
        self.calls = []

    def tearDown(self):
        fixtures.cleanup()

    def fo(self, enabled=True, ok=True):
        sec = json.loads(json.dumps(SEC))
        sec["ask_claude"] = {"enabled": enabled, "script": self.script}
        pol = Policy([(self.ws, "rw")], os.path.dirname(self.state), security=sec,
                     workspace=self.ws)

        def ap(kind, title, detail):
            self.calls.append((kind, detail))
            return ok
        return FileOps(pol, ap, Audit(os.path.join(self.state, "a.jsonl")),
                       self.state, self.ws)

    def test_desactive(self):
        self.assertTrue(self.fo(enabled=False).ask_claude(Q).startswith("REFUSE"))
        self.assertEqual(self.calls, [])

    def test_refus_utilisateur(self):
        self.assertTrue(self.fo(ok=False).ask_claude(Q).startswith("REFUSE"))
        self.assertEqual(self.calls[0][0], "ask_claude")
        self.assertIn(Q, self.calls[0][1])

    def test_approuve(self):
        r = self.fo().ask_claude(Q)
        self.assertIn("REPONSE:", r, r)


if __name__ == "__main__":
    unittest.main()
