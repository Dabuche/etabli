"""Tests politique B : jonctions, liens physiques, .git, extensions, existence, from_config."""
import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy, Denied  # noqa: E402
import fixtures  # noqa: E402

HARNAIS = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")
        self.hn = fixtures.new_dir("hn")
        self.pol = Policy([(self.ws, "rw")], self.hn, workspace=self.ws)

    def tearDown(self):
        fixtures.cleanup()

    def assertDenied(self, code, path, op="read", pol=None):
        with self.assertRaises(Denied) as ctx:
            (pol or self.pol).resolve(path, op)
        self.assertEqual(ctx.exception.code, code)


class TestJonctions(Base):
    def mklink_j(self, link, target):
        r = subprocess.run(["cmd", "/c", "mklink", "/J", link, target],
                           capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout.decode(errors="replace"))

    def test_jonction_vers_lexterieur(self):
        # la jonction est DANS ws mais pointe dehors : résoudre AVANT de vérifier
        target = fixtures.new_dir("jt")
        f = os.path.join(target, "f.txt")
        open(f, "w").close()
        link = os.path.join(self.ws, "link_out")
        self.mklink_j(link, target)
        try:
            self.assertDenied("hors_perimetre", os.path.join(link, "f.txt"))
            # et via un chemin relatif au workspace
            self.assertDenied("hors_perimetre", "link_out/f.txt")
        finally:
            os.rmdir(link)

    def test_jonction_dehors_vers_dedans(self):
        # la jonction est DEHORS ws mais pointe dedans : le chemin réel est inside → autorisé
        outside = fixtures.new_dir("jt2")
        link = os.path.join(outside, "link_in")
        self.mklink_j(link, self.ws)
        try:
            open(os.path.join(self.ws, "f_int.txt"), "w").close()
            real = self.pol.resolve(os.path.join(link, "f_int.txt"), "read")
            self.assertEqual(real, os.path.realpath(os.path.join(self.ws, "f_int.txt")))
        finally:
            os.rmdir(link)


class TestLiensPhysiques(Base):
    def test_hardlink_ecriture_refusee(self):
        f1 = os.path.join(self.ws, "orig.txt")
        f2 = os.path.join(self.ws, "hard.txt")
        open(f1, "w").close()
        os.link(f1, f2)  # nlink = 2
        self.assertDenied("lien_physique", f2, op="write")
        # la lecture n'est pas concernée par le nlink
        self.pol.resolve(f1, "read")


class TestGitEtExtensions(Base):
    def test_git_hg_svn_ecriture_refusee(self):
        for d in (".git", ".hg", ".svn"):
            sub = os.path.join(self.ws, d)
            os.makedirs(sub, exist_ok=True)
            f = os.path.join(sub, "config.txt")
            open(f, "w").close()
            self.assertDenied("dossier_git", f, op="write")
            self.assertDenied("dossier_git", f, op="create")
            # lecture autorisée (grant rw)
            self.pol.resolve(f, "read")

    def test_extension_interdite(self):
        for name in ("prog.exe", "calc.dll", "archive.zip", "image.png"):
            self.assertDenied("extension_interdite", os.path.join(self.ws, name),
                              op="create")
        self.assertDenied("extension_interdite", os.path.join(self.ws, "sans_ext"),
                          op="write")

    def test_extension_autorisee(self):
        f = os.path.join(self.ws, "code.py")
        open(f, "w").close()
        self.pol.resolve(f, "write")
        self.pol.resolve(os.path.join(self.ws, "nouveau.txt"), "create")
        # « .gitignore » : nom entier accepté comme extension
        self.pol.resolve(os.path.join(self.ws, ".gitignore"), "create")
        self.assertFalse(os.path.exists(os.path.join(self.ws, ".gitignore")))

    def test_existence(self):
        f = os.path.join(self.ws, "a.txt")
        open(f, "w").close()
        self.assertDenied("deja_existant", f, op="create")
        self.assertDenied("introuvable", os.path.join(self.ws, "absent.txt"), op="write")
        # un dossier portant une extension d'écriture : ni fichier régulier
        d = os.path.join(self.ws, "dir.txt")
        os.makedirs(d)
        self.assertDenied("pas_un_fichier", d, op="write")


class TestFromConfig(Base):
    def test_from_config_grants_r(self):
        cfg = fixtures.new_dir("cfg")
        shutil.copy(os.path.join(HARNAIS, "config", "security.json"), cfg)
        with open(os.path.join(cfg, "grants.json"), "w", encoding="utf-8") as fh:
            json.dump({"grants": [{"path": self.ws, "mode": "r"}]}, fh)
        pol = Policy.from_config(cfg, self.hn)
        f = os.path.join(self.ws, "a.txt")
        open(f, "w").close()
        pol.resolve(f, "read")
        self.assertDenied("hors_perimetre", f, op="write", pol=pol)
        # refus dur toujours prioritaire même via from_config
        self.assertDenied("nom_secret", os.path.join(self.ws, "secret.txt"),
                          op="write", pol=pol)

    def test_from_config_sans_grants_json(self):
        cfg = fixtures.new_dir("cfg2")
        shutil.copy(os.path.join(HARNAIS, "config", "security.json"), cfg)
        pol = Policy.from_config(cfg, self.hn, workspace=self.ws)
        open(os.path.join(self.ws, "x.txt"), "w").close()
        self.assertEqual(pol.resolve("x.txt", "read"),
                         os.path.realpath(os.path.join(self.ws, "x.txt")))

    def test_relatif_avec_base(self):
        sub = os.path.join(self.ws, "sub")
        os.makedirs(sub)
        f = os.path.join(sub, "a.txt")
        open(f, "w").close()
        self.assertEqual(self.pol.resolve("a.txt", "read", base=sub),
                         os.path.realpath(f))
        # base par défaut = workspace
        self.assertEqual(self.pol.resolve("sub/a.txt", "read"), os.path.realpath(f))


if __name__ == "__main__":
    unittest.main()