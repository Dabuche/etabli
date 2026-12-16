"""Tests cmdguard C : run() + correctifs validate (options python -m)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy  # noqa: E402
from noyau.cmdguard import validate, run, Verdict  # noqa: E402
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

    def v(self, cmd):
        return validate(cmd, self.pol, self.ws, SEC)

    def write(self, name, content):
        p = os.path.join(self.ws, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return p


class TestAutoPermissif(Base):
    """Niveau Auto : autres programmes, python -u/-X, python -m quelconque ;
    shells, réseau, scripts .bat/.ps1 et chemins hors périmètre restent refusés."""

    def vp(self, cmd):
        sec = dict(SEC, commands=dict(SEC["commands"], permissif=True))
        return validate(cmd, self.pol, self.ws, sec)

    def test_python_options_et_modules(self):
        self.write("train.py", "import numpy, os\nprint(1)\n")
        os.makedirs(os.path.join(self.ws, "pkg"))
        self.write(os.path.join("pkg", "__init__.py"), "")
        self.write(os.path.join("pkg", "train.py"), "print(1)\n")
        self.write(os.path.join("pkg", "web.py"), "import os, requests\n")
        self.assertTrue(self.v("python -u train.py --epochs 10").ok)     # -u : à tous les niveaux
        self.assertTrue(self.v("python train.py --out resultats --n 5").ok)  # options du script
        self.assertFalse(self.v("python train.py --out D:\\ailleurs\\x").ok)  # chemins vérifiés
        for cmd in ("python -X utf8 train.py", "python -m pkg.train", "python -m pkg.train --epochs 3"):
            self.assertTrue(self.vp(cmd).ok, cmd)
            self.assertFalse(self.v(cmd).ok, cmd)                # hors Auto : refusé comme avant
        for cmd in ("python -m http.server", "python -m pkg.web"):
            self.assertFalse(self.vp(cmd).ok, cmd)

    def test_autres_programmes(self):
        import shutil
        nom = next((n for n in ("tar", "sort", "hostname") if shutil.which(n)), None)
        if nom is None:
            self.skipTest("aucun programme système de test")
        self.assertTrue(self.vp(f"{nom} --help").ok)
        self.assertFalse(self.v(f"{nom} --help").ok)
        for cmd in ("cmd /c dir", "powershell -c ls", "curl http://x", "del a.txt"):
            self.assertFalse(self.vp(cmd).ok, cmd)

    def test_exe_du_projet_mais_pas_les_scripts_shell(self):
        import shutil
        src = shutil.which("where")
        if src is None:
            self.skipTest("where.exe absent")
        os.makedirs(os.path.join(self.ws, "build"))
        shutil.copy(src, os.path.join(self.ws, "build", "prog.exe"))
        self.write("lance.bat", "@echo off\n")
        self.assertTrue(self.vp("build\\prog.exe x").ok)
        self.assertFalse(self.v("build\\prog.exe x").ok)
        self.assertFalse(self.vp("lance.bat").ok)
        self.assertFalse(self.vp("lance").ok)

    def test_imports_en_liste_detectes(self):
        self.write("a.py", "import numpy, os, requests\n")
        self.write("b.py", "import os\nm = __import__('socket')\n")
        self.assertFalse(self.vp("python a.py").ok)
        self.assertFalse(self.vp("python b.py").ok)
        self.write("c.py", "import numpy, subprocess\n")
        self.assertIn("import à risque : subprocess", self.vp("python c.py").warnings)


class TestRun(Base):
    def test_suppressions_signalees_a_part(self):
        from noyau.cmdguard import _scan_source
        w, bloque = _scan_source("import os, shutil\nos.remove('a')\nshutil.rmtree('d')\n"
                                 "from pathlib import Path\nPath('x').unlink()\n", {"scan_scripts": "block"})
        self.assertIsNone(bloque)
        self.assertIn("suppression : os.remove", w)
        self.assertIn("suppression : rmtree", w)
        self.assertIn("suppression : Path.unlink", w)
        w, _ = _scan_source("print(open('a').read())\n", {"scan_scripts": "block"})
        self.assertFalse(any(x.startswith("suppression") for x in w))

    def test_execution_simple(self):
        self.write("ok.py", "print('bonjour')\n")
        r = run(self.v("python ok.py"), self.ws)
        self.assertEqual(r["returncode"], 0)
        self.assertIn("bonjour", r["output"])
        self.assertFalse(r["truncated"])
        self.assertFalse(r["timed_out"])

    def test_argument_passe(self):
        self.write("arg.py", "import sys\nprint(sys.argv[1])\n")
        r = run(self.v("python arg.py coucou"), self.ws)
        self.assertIn("coucou", r["output"])

    def test_sortie_tronquee(self):
        self.write("big.py", "print('x' * 20000)\n")
        r = run(self.v("python big.py"), self.ws, max_output=500)
        self.assertTrue(r["truncated"])
        self.assertIn("caractères omis", r["output"])
        self.assertLess(len(r["output"]), 600)
        self.assertTrue(r["output"].startswith("xxx"))
        self.assertTrue(r["output"].rstrip().endswith("xxx"))

    def test_timeout_tue_arbre(self):
        self.write("slow.py", "import time\ntime.sleep(30)\n")
        r = run(self.v("python slow.py"), self.ws, timeout=2)
        self.assertTrue(r["timed_out"])
        self.assertNotEqual(r["returncode"], 0)

    def test_env_secret_absent(self):
        os.environ["HM_SECRET_PROBE_TOKEN"] = "s3cr3t-valeur"
        try:
            self.write("env.py",
                       "import os\nprint(repr(os.environ.get('HM_SECRET_PROBE_TOKEN')))\n")
            r = run(self.v("python env.py"), self.ws)
            self.assertIn("None", r["output"])
        finally:
            del os.environ["HM_SECRET_PROBE_TOKEN"]

    def test_stdin_ferme(self):
        self.write("stdin.py", "import sys\nprint(repr(sys.stdin.read()))\n")
        r = run(self.v("python stdin.py"), self.ws)
        self.assertIn("''", r["output"])  # DEVNULL : lecture vide immédiate

    def test_refus_verdict_invalide(self):
        with self.assertRaises(ValueError):
            run(Verdict(False, "non"), self.ws)

    def test_limites_depuis_config(self):
        self.write("x.py", "print(1)\n")
        v = self.v("python x.py")
        self.assertTrue(v.ok)
        self.assertEqual(v.limits["timeout_s"], 1800)       # config/security.json : 30 min par défaut
        self.assertEqual(v.limits["max_output_chars"], 8000)


class TestCorrectifsValidate(Base):
    def test_python_seul_refuse(self):
        self.assertFalse(self.v("python").ok)

    def test_m_sans_module(self):
        self.assertFalse(self.v("python -m").ok)

    def test_option_collee_mpip(self):
        self.assertFalse(self.v("python -mpip install x").ok)

    def test_option_collee_c(self):
        self.assertFalse(self.v("python -cprint(1)").ok)

    def test_pytest_c_refuse(self):
        self.assertFalse(self.v("python -m pytest -c x.ini").ok)

    def test_pytest_rootdir_refuse(self):
        self.assertFalse(self.v(r"python -m pytest --rootdir=C:\Windows").ok)

    def test_pytest_p_refuse(self):
        self.assertFalse(self.v("python -m pytest -p plugin").ok)

    def test_pytest_confcutdir_refuse(self):
        self.assertFalse(self.v("python -m pytest --confcutdir=..").ok)

    def test_whitelist_ok(self):
        self.write("t.py", "print(1)\n")
        self.assertTrue(self.v("python -m pytest -q t.py").ok)
        self.assertTrue(self.v("python -m unittest discover").ok)


if __name__ == "__main__":
    unittest.main()