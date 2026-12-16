"""Tests consigne 3c : run_command, git_status, git_diff + list_files dossiers."""
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.audit import Audit  # noqa: E402
from noyau.fileops import FileOps  # noqa: E402
import fixtures  # noqa: E402

GIT = shutil.which("git")


class Approver:
    def __init__(self, result=True):
        self.result = result
        self.calls = []

    def __call__(self, kind, title, detail):
        self.calls.append((kind, title, detail))
        return self.result


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        hn = fixtures.new_dir("hn")
        self.state = os.path.join(hn, "state")
        self.pol = Policy([(self.ws, "rw")], hn, workspace=self.ws)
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


class TestRunCommand(Base):
    def test_ok_approuve(self):
        self.write("make.py",
                   "open('sortie.txt', 'w').write('fait\\n')\nprint('fait')\n")
        ap = Approver()
        out = self.fo(ap).run_command("python make.py")
        self.assertTrue(out.startswith("exit=0"), out)
        self.assertIn("fait", out)
        self.assertEqual(self.read(os.path.join(self.ws, "sortie.txt")), "fait\n")
        self.assertEqual(ap.calls[0][0], "command")
        self.assertIn("run_command", self.audit_text())

    def test_duree_demandee_et_plafond(self):
        self.write("long.py", "import time\ntime.sleep(3)\nprint('fini')\n")
        fo = self.fo(Approver())
        fo.policy.security = dict(fo.policy.security,
                                  commands=dict(fo.policy.security["commands"],
                                                timeout_s=1, timeout_max_s=10))
        out = fo.run_command("python long.py")
        self.assertIn("dépassé", out)
        self.assertIn("timeout_s plus grand", out)
        out = fo.run_command("python long.py", timeout_s=8)
        self.assertTrue(out.startswith("exit=0"), out)
        self.assertIn("fini", out)
        ap = Approver()
        self.fo(ap)                                    # durée annoncée au visa, plafonnée
        fo.approver = ap
        fo.run_command("python long.py", timeout_s=99999)
        self.assertIn("durée max 10 s", ap.calls[0][2])

    def test_stop_arrete_la_commande(self):
        import threading
        import time
        self.write("long.py", "import time\ntime.sleep(30)\n")
        fo = self.fo(Approver())
        fo.stop_event = threading.Event()
        threading.Timer(1.0, fo.stop_event.set).start()
        t0 = time.time()
        out = fo.run_command("python long.py")
        self.assertLess(time.time() - t0, 8)
        self.assertIn("arrêté par l'utilisateur", out)

    def test_suivi_en_direct_et_arret_du_programme_seul(self):
        import threading
        self.write("bavard.py", "import time\nfor i in range(100):\n    print('ligne', i)\n    time.sleep(0.1)\n")
        fo = self.fo(Approver())
        vus = []

        def suivi(cmd, sortie, octets):
            vus.append(sortie)
            if "ligne 5" in sortie:
                fo.stop_commande.set()            # « Arrêter ce programme »
        fo.suivi = suivi
        out = fo.run_command("python bavard.py")
        self.assertIn("programme arrêté par l'utilisateur", out)
        self.assertTrue(any("ligne 0" in v for v in vus))      # sortie visible pendant l'exécution
        self.assertNotIn("ligne 99", out)
        fo.suivi = None
        self.write("court.py", "print('ok')\n")
        self.assertTrue(fo.run_command("python court.py").startswith("exit=0"))   # stop_commande réarmé

    def test_suivi_meme_sans_sortie_et_sortie_bornee(self):
        self.write("muet.py", "import time\ntime.sleep(3)\n")
        fo = self.fo(Approver())
        appels = []
        fo.suivi = lambda cmd, sortie, octets: appels.append(octets)
        fo.run_command("python muet.py")
        self.assertGreaterEqual(len(appels), 2)          # le compteur avance sans sortie
        # programme très bavard : mémoire et résultat bornés, début et fin gardés
        self.write("bavard.py", "for i in range(200000):\n    print('ligne', i)\n")
        fo.suivi = None
        out = fo.run_command("python bavard.py")
        self.assertLess(len(out), 9000)
        self.assertIn("ligne 0", out)
        self.assertIn("ligne 199999", out)
        self.assertIn("omis", out)

    def test_refus_utilisateur_rien_execute(self):
        self.write("make.py", "open('sortie.txt', 'w').write('x')\n")
        out = self.fo(Approver(result=False)).run_command("python make.py")
        self.assertTrue(out.startswith("REFUSE:"), out)
        self.assertFalse(os.path.exists(os.path.join(self.ws, "sortie.txt")))

    def test_refus_structurel_sans_approbation(self):
        self.write("make.py", "print(1)\n")
        ap = Approver()
        fo = self.fo(ap)
        self.assertTrue(fo.run_command("powershell whoami").startswith("REFUSE:"))
        self.assertTrue(fo.run_command("python make.py | more").startswith("REFUSE:"))
        self.assertTrue(fo.run_command("python -c print(1)").startswith("REFUSE:"))
        self.assertEqual(ap.calls, [])          # aucune approbation demandée
        self.assertIn("deny", self.audit_text())

    def test_argv_et_warnings_a_lapprobation(self):
        self.write("make.py", "import shutil\nprint(1)\n")
        ap = Approver()
        self.fo(ap).run_command("python make.py")
        kind, title, detail = ap.calls[0]
        self.assertEqual(kind, "command")
        self.assertIn("make.py", detail)        # argv exact montré
        self.assertIn("python", detail)
        self.assertIn("shutil", detail)         # warnings repris dans le détail
        self.assertNotIn("\n", detail)          # détail sur une seule ligne


@unittest.skipUnless(GIT, "git indisponible")
class TestGit(Base):
    def test_hors_depot(self):
        out = self.fo(Approver()).git_status()
        self.assertTrue(out.startswith("ERREUR:"), out)
        self.assertTrue(self.fo(Approver()).git_diff().startswith("ERREUR:"))

    def test_status_et_diff_dans_depot(self):
        subprocess.run([GIT, "init"], cwd=self.ws, shell=False,
                       capture_output=True, check=False)
        self.write("a.txt", "l1\n")
        subprocess.run([GIT, "add", "a.txt"], cwd=self.ws, shell=False,
                       capture_output=True, check=False)
        fo = self.fo(Approver())
        st = fo.git_status()
        self.assertIn("##", st, st)
        self.assertIn("a.txt", st)
        d = fo.git_diff(staged=True)
        self.assertIn("a.txt", d)
        self.assertIn("l1", d)
        self.assertIn("a.txt", fo.git_diff(path="a.txt", staged=True))


class TestListDirs(Base):
    def test_sous_dossiers_affiches(self):
        self.write("f.txt", "f")
        self.write("sub/g.txt", "g")
        fo = self.fo(Approver())
        simple = fo.list_files(".")
        self.assertIn("f.txt", simple)
        self.assertIn("sub/", simple)           # dossier montré avec "/"
        self.assertNotIn("g.txt", simple)       # pas récursif
        reco = fo.list_files(".", recursive=True)
        self.assertIn("sub/g.txt", reco)


if __name__ == "__main__":
    unittest.main()