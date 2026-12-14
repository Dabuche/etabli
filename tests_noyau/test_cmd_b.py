"""Tests cmdguard B : python, git, scan de scripts, arguments chemin."""
import json
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.cmdguard import validate  # noqa: E402
import fixtures  # noqa: E402

SEC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "config", "security.json"),
                     encoding="utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        hn = fixtures.new_dir("hn")
        self.pol = Policy([], hn, security=SEC, workspace=self.ws,
                          workspace_mode="rw")

    def tearDown(self):
        fixtures.cleanup()

    def v(self, cmd, cwd=None):
        return validate(cmd, self.pol, cwd or self.ws, SEC)

    def write(self, name, content):
        p = os.path.join(self.ws, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return p


class TestPython(Base):
    def test_hello_ok(self):
        self.write("hello.py", "print('bonjour')\n")
        r = self.v("python hello.py")
        self.assertTrue(r.ok, r.reason)
        self.assertTrue(r.argv[-1] == "hello.py")
        self.assertEqual(r.warnings, [])

    def test_python_c_refuse(self):
        for opt in ("-i", "-W", "-X"):
            r = self.v(f"python {opt} x")
            self.assertFalse(r.ok, opt)
        self.assertFalse(self.v("python -c").ok)          # sans code

    def test_python_stdin_refuse(self):
        self.assertFalse(self.v("python -").ok)

    def test_flags_toleres(self):
        self.write("hello.py", "print(1)\n")
        for fl in ("-E", "-I", "-s"):
            r = self.v(f"python {fl} hello.py")
            self.assertTrue(r.ok, f"{fl}: {r.reason}")

    def test_m_modules(self):
        self.assertTrue(self.v("python -m pytest -q").ok)  # --version retiré : whitelist stricte
        self.assertTrue(self.v("python -m unittest discover").ok)
        self.assertTrue(self.v("python -m json.tool").ok)
        for mod in ("pip", "http.server", "venv", "ensurepip", "os"):
            r = self.v(f"python -m {mod}")
            self.assertFalse(r.ok, mod)

    def test_script_hors_perimetre(self):
        probe = f"C:\\hm_probe_{uuid.uuid4().hex}.py"
        r = self.v(f"python {probe}")
        self.assertFalse(r.ok)
        self.assertFalse(os.path.exists(probe))

    def test_net_py_bloque(self):
        self.write("net.py", "import socket\nsocket.socket()\n")
        r = self.v("python net.py")
        self.assertFalse(r.ok)
        self.assertIn("socket", r.reason)

    def test_shutil_warning(self):
        self.write("cp.py", "import shutil\nshutil.copy('a', 'b')\n")
        r = self.v("python cp.py")
        self.assertTrue(r.ok, r.reason)
        self.assertTrue(any("shutil" in w for w in r.warnings), r.warnings)
        self.assertTrue(any("bac à sable" in w for w in r.warnings))

    def test_eval_warning(self):
        self.write("ev.py", "eval('1+1')\n")
        r = self.v("python ev.py")
        self.assertTrue(r.ok)
        self.assertTrue(any("eval" in w for w in r.warnings))


class TestGit(Base):
    def test_status_ok(self):
        r = self.v("git status")
        self.assertTrue(r.ok, r.reason)

    def test_push_refuse(self):
        # réseau / destructif : refusé même avec git_extra
        for sub in ("push", "pull", "fetch", "clone", "config", "reset",
                    "checkout", "clean", "rebase"):
            r = self.v(f"git {sub}")
            self.assertFalse(r.ok, sub)

    def test_profil_strict_refuse_commit(self):
        sec = json.loads(json.dumps(SEC))
        sec["commands"].pop("git_extra", None)
        for sub in ("commit", "add", "stash", "restore"):
            r = validate(f"git {sub}", self.pol, self.ws, sec)
            self.assertFalse(r.ok, sub)

    def test_profil_normal_git_extra_et_outils(self):
        for c in ("git add .", "git commit -m msg", "findstr /i /s foo *.py",
                  "where python"):
            r = self.v(c)
            self.assertTrue(r.ok, f"{c}: {r.reason}")
        r = self.v("findstr foo C:\\Windows\\win.ini")
        self.assertFalse(r.ok)

    def test_git_c_refuse(self):
        for a in ("-c core.x=y", "-C /tmp", "--git-dir=x",
                  "--work-tree=y", "--output=z", "--exec-path=p"):
            r = self.v(f"git {a} status")
            self.assertFalse(r.ok, a)

    def test_branch_restreint(self):
        self.assertTrue(self.v("git branch").ok)
        self.assertTrue(self.v("git branch -a").ok)
        self.assertTrue(self.v("git branch --list").ok)
        self.assertFalse(self.v("git branch -D ma Branche").ok)
        self.assertFalse(self.v("git branch nouvelle").ok)

    def test_git_sans_sous_commande(self):
        self.assertFalse(self.v("git").ok)

    def test_git_inconnu(self):
        self.assertFalse(self.v("git bissect").ok)


class TestPathArgs(Base):
    def test_arg_chemin_hors_perimetre(self):
        probe = f"C:\\hm_probe_{uuid.uuid4().hex}.txt"
        r = self.v(f"git show {probe}")
        self.assertFalse(r.ok)
        self.assertFalse(os.path.exists(probe))

    def test_opt_valeur_verifiee(self):
        probe = f"C:\\hm_probe_{uuid.uuid4().hex}.txt"
        r = self.v(f"git log --pretty={probe}")
        self.assertFalse(r.ok)

    def test_cwd_sans_grant_refuse(self):
        # un dossier qui n'est couvert par aucun grant : refus
        autre = fixtures.new_dir("sansgrant")
        r = validate("git status", self.pol, autre, SEC)
        self.assertFalse(r.ok)


if __name__ == "__main__":
    unittest.main()