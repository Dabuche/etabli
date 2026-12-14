"""Tests politique A : modes, périmètre, syntaxe Windows, refus durs de base."""
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.policy import Policy, Denied  # noqa: E402
import fixtures  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.ws = fixtures.new_dir("ws")          # workspace (grant rw)
        self.hn = fixtures.new_dir("hn")          # dossier « harnais » de substitution
        self.pol = Policy([(self.ws, "rw")], self.hn, workspace=self.ws)

    def tearDown(self):
        fixtures.cleanup()

    def probe(self, directory):
        """Nom de fichier inexistant et unique dans directory (règle des tests d'interdiction)."""
        return os.path.join(directory, f"hm_probe_{uuid.uuid4().hex}")

    def assertDenied(self, code, path, op="read", base=None, pol=None):
        with self.assertRaises(Denied) as ctx:
            (pol or self.pol).resolve(path, op, base=base)
        self.assertEqual(ctx.exception.code, code)
        self.assertTrue(ctx.exception.reason)


class TestModes(Base):
    def test_rw_both(self):
        f = os.path.join(self.ws, "a.txt")
        open(f, "w").close()
        self.pol.resolve(f, "read")
        self.pol.resolve(f, "write")

    def test_r_only_write_denied(self):
        pol = Policy([(self.ws, "r")], self.hn, workspace=self.ws, workspace_mode="r")
        p = self.probe(self.ws) + ".txt"  # extension valide : le refus doit venir du grant
        open(p, "w").close()  # write exige un fichier existant
        self.assertDenied("hors_perimetre", p, op="write", pol=pol)

    def test_w_only_read_denied(self):
        pol = Policy([(self.ws, "w")], self.hn)
        f = os.path.join(self.ws, "a.txt")
        open(f, "w").close()
        self.assertDenied("hors_perimetre", f, op="read", pol=pol)


class TestPerimetre(Base):
    def test_outside_grant(self):
        other = fixtures.new_dir("other")
        p = self.probe(other)
        self.assertDenied("hors_perimetre", p)
        self.assertFalse(os.path.exists(p))

    def test_dotdot_escape(self):
        p = os.path.join(self.ws, "..", f"hm_probe_{uuid.uuid4().hex}.txt")
        self.assertDenied("hors_perimetre", p)
        self.assertFalse(os.path.exists(p))

    def test_dotdot_inside_ok(self):
        d = os.path.join(self.ws, "sub")
        os.makedirs(d)
        self.pol.resolve(os.path.join(d, "..", "sub"), "list")

    def test_work_vs_work2(self):
        base = fixtures.new_dir("wb")
        work = os.path.join(base, "work")
        work2 = os.path.join(base, "work2")
        os.makedirs(work)
        os.makedirs(work2)
        f = os.path.join(work, "a.txt")
        open(f, "w").close()
        pol = Policy([(work, "rw")], self.hn)
        self.assertEqual(pol.resolve(f, "read"), os.path.realpath(f))
        p = self.probe(work2)
        self.assertDenied("hors_perimetre", p, pol=pol)
        self.assertFalse(os.path.exists(p))

    def test_casse(self):
        d = os.path.join(self.ws, "Sub")
        os.makedirs(d)
        f = os.path.join(d, "a.txt")
        open(f, "w").close()
        upper = os.path.join(self.ws.upper(), "SUB", "A.TXT")
        self.assertEqual(self.pol.resolve(upper, "read"), os.path.realpath(f))


class TestSyntaxe(Base):
    def test_unc_et_device(self):
        for p in (r"\\server\share\f.txt", r"\\?\C:\f.txt", r"\\.\C:\f.txt",
                  "//server/share/f.txt"):
            self.assertDenied("non_local", p)

    def test_drive_relatif(self):
        self.assertDenied("drive_relatif", "C:foo.txt")
        self.assertDenied("drive_relatif", "C:")

    def test_racine_relative(self):
        self.assertDenied("racine_relative", "\\foo.txt")
        self.assertDenied("racine_relative", "/foo.txt")

    def test_flux_ads(self):
        self.assertDenied("flux", os.path.join(self.ws, "a.txt:x"))
        self.assertDenied("flux", "a.txt:x")
        self.assertDenied("flux", "C:\\x:y.txt")

    def test_point_espace_final(self):
        self.assertDenied("nom_invalide", os.path.join(self.ws, "file. "))
        self.assertDenied("nom_invalide", os.path.join(self.ws, "file."))
        self.assertDenied("nom_invalide", os.path.join(self.ws, "sub ", "f.txt"))

    def test_noms_reserves(self):
        for name in ("CON", "NUL.txt", "COM1", "LPT9.log", "PRN", "AUX.rst"):
            self.assertDenied("nom_reserve", os.path.join(self.ws, name))
            self.assertDenied("nom_reserve", name, base=self.ws)

    def test_nul_et_vide(self):
        self.assertDenied("syntaxe", "a\x00b.txt")
        self.assertDenied("chemin_vide", "")

    def test_op_inconnue(self):
        self.assertDenied("op_inconnu", os.path.join(self.ws, "a.txt"), op="execute")

    def test_relatif_sans_base(self):
        pol = Policy([], self.hn)  # pas de workspace
        self.assertDenied("pas_de_base", "a.txt", pol=pol)


class TestRefusDurs(Base):
    def test_harness_dir(self):
        p = self.probe(self.hn)
        self.assertDenied("dossier_harnais", p)
        self.assertFalse(os.path.exists(p))

    def test_secret_prioritaire_sur_grant(self):
        # grant rw couvre ws, mais le nom de secret l'emporte
        p = os.path.join(self.ws, "password.txt")
        self.assertDenied("nom_secret", p, op="write")
        self.assertDenied("nom_secret", os.path.join(self.ws, "id_rsa"))
        self.assertDenied("nom_secret", os.path.join(self.ws, ".env"))
        self.assertDenied("nom_secret", os.path.join(self.ws, "sub", "cert.pem"))

    def test_delete_move_toujours_refuses(self):
        f = os.path.join(self.ws, "a.txt")
        open(f, "w").close()
        self.assertDenied("operation_interdite", f, op="delete")
        self.assertDenied("operation_interdite", f, op="move")
        self.assertTrue(os.path.exists(f))

    def test_racine_c_interdite(self):
        self.assertDenied("racine_systeme", "C:\\")

    def test_dossier_protege(self):
        for var in ("%APPDATA%", "%SystemRoot%", "%LOCALAPPDATA%"):
            p = self.probe(os.path.expandvars(var))
            self.assertDenied("dossier_protege", p)
            self.assertFalse(os.path.exists(p))


class TestAPI(Base):
    def test_effective_rights(self):
        self.assertEqual(self.pol.effective_rights(os.path.join(self.ws, "a.txt")), "rw")
        # fichier sans extension dans ws : non inscriptible → « - » (refus dur écriture)
        self.assertEqual(self.pol.effective_rights(self.probe(self.ws)), "-")
        txt = self.probe(self.ws) + ".txt"
        self.assertEqual(self.pol.effective_rights(txt), "rw")
        self.assertEqual(self.pol.effective_rights(self.hn), "-")
        other = fixtures.new_dir("o")
        self.assertEqual(self.pol.effective_rights(self.probe(other)), "-")
        pol_r = Policy([(self.ws, "r")], self.hn)
        self.assertEqual(pol_r.effective_rights(os.path.join(self.ws, "a.txt")), "r")
        self.assertEqual(pol_r.effective_rights(os.path.join(self.ws, "password.txt")), "-")

    def test_describe(self):
        lines = self.pol.describe()
        self.assertIsInstance(lines, list)
        self.assertTrue(all(isinstance(x, str) for x in lines))
        self.assertTrue(any("grant" in x and self.ws.lower() in x.lower() for x in lines))
        self.assertTrue(any("harnais" in x for x in lines))


if __name__ == "__main__":
    unittest.main()