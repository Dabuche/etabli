"""Tests cmdguard A : tokenisation, injection, exe refusés, chemins d'exe."""
import json
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.cmdguard import validate, _tokenize, Verdict  # noqa: E402
import fixtures  # noqa: E402

SEC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "..", "config", "security.json"),
                     encoding="utf-8"))


def make_policy(ws):
    hn = fixtures.new_dir("hn")
    return Policy([], hn, security=SEC, workspace=ws, workspace_mode="rw"), hn


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        self.pol, self.hn = make_policy(self.ws)

    def tearDown(self):
        fixtures.cleanup()

    def v(self, cmd, cwd=None):
        return validate(cmd, self.pol, cwd or self.ws, SEC)


class TestTokenize(Base):
    def test_bases(self):
        self.assertEqual(_tokenize("python script.py arg"),
                         ["python", "script.py", "arg"])

    def test_guillemets(self):
        self.assertEqual(_tokenize('python "mon script.py"'),
                         ["python", "mon script.py"])
        self.assertEqual(_tokenize("python 'a b'"), ["python", "a b"])

    def test_guillemets_non_fermes(self):
        for c in ('python "abc', "python 'abc"):
            with self.assertRaises(ValueError):
                _tokenize(c)

    def test_vide_longueur_nul_lf(self):
        for c in ("", "   ", "a" * 2001, "python a.py\x00",
                  "python a.py\necho x", "python a.py\r\n"):
            with self.assertRaises(ValueError, msg=c[:20]):
                _tokenize(c)

    def test_metacaracteres_hors_guillemets(self):
        for ch in "|&;<>`^$%!(){}":
            with self.assertRaises(ValueError, msg=ch):
                _tokenize("python a.py " + ch)

    def test_metacaracteres_dans_guillemets(self):
        for ch in "&|;<>`$%":
            with self.assertRaises(ValueError, msg=ch):
                _tokenize(f'python "a{ch}b"')


class TestInjection(Base):
    def test_injections_refusees(self):
        probes = [
            "python a.py | more",
            "python a.py & echo hi",
            "python a.py; del x",
            "python a.py > out.txt",
            "python a.py < in.txt",
            "python `whoami`",
            "python a.py $env:X",
            "python a.py %TEMP%",
            "python a.py && git status",
            "python a.py ^| git",
        ]
        for cmd in probes:
            r = self.v(cmd)
            self.assertFalse(r.ok, cmd)
            self.assertEqual(r.argv, [])

    def test_probe_fichier_non_cree(self):
        probe = os.path.join("C:\\", f"hm_probe_{uuid.uuid4().hex}.txt")
        r = self.v(f"python a.py > {probe}")
        self.assertFalse(r.ok)
        self.assertFalse(os.path.exists(probe))


class TestExeRefuses(Base):
    def test_programmes_refuses(self):
        for prog in ("powershell", "pwsh", "cmd", "curl", "del", "rm",
                     "pip", "npm", "bash", "wscript", "net", "regedit"):
            r = self.v(f"{prog} x")
            self.assertFalse(r.ok, prog)
            self.assertIn("interdit", r.reason.lower())

    def test_exe_par_chemin_refuse(self):
        for cmd in (r"C:\Windows\System32\where.exe x",
                    "./python a.py",
                    r"..\ws\python.exe a.py",
                    "/usr/bin/python"):
            r = self.v(cmd)
            self.assertFalse(r.ok, cmd)

    def test_exe_inconnu_refuse(self):
        r = self.v("notaprogram12345 x")
        self.assertFalse(r.ok)

    def test_deny_prioritaire_sur_allow(self):
        # « pip » n'est pas dans allow mais doit quand même être refusé
        # avec le message « interdit » (deny prioritaire)
        r = self.v("pip install x")
        self.assertFalse(r.ok)
        self.assertIn("interdit", r.reason.lower())


if __name__ == "__main__":
    unittest.main()