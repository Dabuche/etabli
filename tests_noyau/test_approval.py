"""Tests de hm/approval.py : niveaux de sécurité (couche autour de l'approbation)."""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau.approval import ApprovalPolicy, LEVELS, is_safe_command, is_auto_command  # noqa: E402


class Rec:
    """Faux demandeur humain : enregistre les questions, répond selon `answers`."""
    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []
        self.shown = []

    def ask(self, kind, title, detail):
        self.asked.append((kind, title))
        return self.answers.pop(0) if self.answers else "non"

    def show(self, kind, title, detail):
        self.shown.append((kind, title))


def mk(level="prudent", *answers):
    r = Rec(*answers)
    return ApprovalPolicy(r.ask, r.show, level), r


class TestNiveaux(unittest.TestCase):
    def test_niveaux(self):
        self.assertEqual(LEVELS, ("lecture", "prudent", "equilibre", "confiance", "auto"))

    def test_niveau_invalide(self):
        with self.assertRaises(ValueError):
            ApprovalPolicy(lambda *a: "non", None, "zzz")
        p, _ = mk()
        with self.assertRaises(ValueError):
            p.set_level("zzz")

    def test_lecture_refuse_tout_sans_demander(self):
        p, r = mk("lecture", "oui", "oui")
        for kind in ("create", "edit", "undo", "command", "ask_claude"):
            self.assertFalse(p(kind, "t", "d"), kind)
        self.assertEqual(r.asked, [])

    def test_prudent_demande_toujours(self):
        p, r = mk("prudent", "oui", "non", "oui")
        self.assertTrue(p("edit", "modifier a.py", "+x"))
        self.assertFalse(p("command", "c", "python -m unittest"))
        self.assertTrue(p("create", "créer b.py", "x"))
        self.assertEqual(len(r.asked), 3)

    def test_equilibre_accepte_fichiers_pas_commandes(self):
        p, r = mk("equilibre", "non")
        for kind in ("create", "edit", "undo"):
            self.assertTrue(p(kind, "t-" + kind, "d"))
        self.assertEqual(r.asked, [])
        self.assertEqual(len(r.shown), 3)
        self.assertFalse(p("command", "c", "python -m unittest"))   # demande -> « non »
        self.assertEqual(len(r.asked), 1)

    def test_confiance_commandes_sures_sans_demande(self):
        p, r = mk("confiance")
        for cmd in ("python -m unittest discover -s tests", "python -m pytest -q",
                    "C:\\Python314\\python.exe -m unittest", "pytest tests",
                    "git status", "git diff --stat", "git log -n 3"):
            self.assertTrue(p("command", "c", cmd), cmd)
        self.assertEqual(r.asked, [])

    def test_confiance_commande_non_sure_demande(self):
        p, r = mk("confiance", "non", "non", "non", "non", "non")
        for cmd in ("git commit -m x", "git restore a.py", "git status ; warnings: attention",
                    "python", "python x.py ; warnings: suppression : rmtree",
                    "C:\\v\\python.exe -m pip install pandas ; warnings: réseau : pip"):
            self.assertFalse(p("command", "c", cmd), cmd)
        self.assertEqual(len(r.asked), 6)

    def test_confiance_scripts_python_sans_demande(self):
        p, r = mk("confiance")
        for cmd in ("python script.py", "python -c print(1)", "python -m pip list",
                    "C:\\v\\.venv\\Scripts\\python.exe etude.py", "ruff check .",
                    "python -m venv .venv", "git ls-files"):
            self.assertTrue(p("command", "c", cmd), cmd)
        self.assertEqual(r.asked, [])
        self.assertTrue(is_auto_command("black src"))
        self.assertFalse(is_auto_command("curl x"))

    def test_auto_accepte_pip_et_scripts_a_risque(self):
        p, r = mk("auto")
        for cmd in ("C:\\v\\python.exe -m pip install pandas ; warnings: réseau : pip",
                    "python lance.py ; warnings: import à risque : subprocess",
                    "python x.py", "git status", "ruff check ."):
            self.assertTrue(p("command", "c", cmd), cmd)
        for kind in ("create", "edit"):
            self.assertTrue(p(kind, "t", "d"))
        self.assertTrue(p("undo", "restaurer a.py", "d"))
        self.assertEqual(r.asked, [])

    def test_auto_demande_suppressions_et_git_qui_ecrit(self):
        p, r = mk("auto", "non", "non", "non", "non")
        self.assertFalse(p("command", "c", "python nettoie.py ; warnings: suppression : os.remove"))
        self.assertFalse(p("undo", "supprimer le fichier créé a.py", "d"))
        self.assertFalse(p("command", "c", "git commit -m x"))
        self.assertFalse(p("command", "c", "git restore a.py"))
        self.assertEqual(len(r.asked), 4)

    def test_auto_nettoie_ses_tmp_sans_demander(self):
        p, r = mk("auto")
        self.assertTrue(p("undo", "supprimer le fichier créé tmp_test.py", "d"))
        self.assertEqual(r.asked, [])
        self.assertEqual(len(r.shown), 1)

    def test_tmp_demande_hors_auto_et_autres_noms_toujours_demandes(self):
        for niveau in ("prudent", "equilibre", "confiance"):
            p, r = mk(niveau, "non")
            self.assertFalse(p("undo", "supprimer le fichier créé tmp_a.py", "d"), niveau)
            self.assertEqual(len(r.asked), 1)
        p, r = mk("auto", "non", "non", "non")
        self.assertFalse(p("undo", "supprimer le fichier créé a_tmp_x.py", "d"))
        self.assertFalse(p("undo", "supprimer le fichier créé données.py", "d"))
        self.assertFalse(p("command", "c", "python x.py ; warnings: suppression : os.remove tmp_a"))
        self.assertEqual(len(r.asked), 3)

    def test_suppression_demandee_a_tous_les_niveaux(self):
        for niveau in ("equilibre", "confiance"):
            p, r = mk(niveau, "non")
            self.assertFalse(p("undo", "supprimer le fichier créé a.py", "d"), niveau)
            self.assertEqual(len(r.asked), 1)

    def test_ask_claude_demande_toujours_meme_en_auto(self):
        p, r = mk("auto", "oui")
        self.assertTrue(p("ask_claude", "t", "question"))
        self.assertEqual(len(r.asked), 1)

    def test_ask_claude_jamais_de_regle_toujours(self):
        p, r = mk("prudent", "toujours", "non")
        self.assertTrue(p("ask_claude", "t", "q"))
        self.assertFalse(p("ask_claude", "t", "q"))     # redemande : pas de règle mémorisée
        self.assertEqual(len(r.asked), 2)
        self.assertEqual(p.list_rules(), [])


class TestRegles(unittest.TestCase):
    def test_toujours_memorise_cette_commande_exacte(self):
        p, r = mk("prudent", "toujours", "non")
        self.assertTrue(p("command", "c", "python script.py"))
        self.assertTrue(p("command", "c", "python script.py"))   # sans demande
        self.assertFalse(p("command", "c", "python autre.py"))   # autre commande : demande
        self.assertEqual(len(r.asked), 2)
        self.assertEqual(len(p.list_rules()), 1)

    def test_regle_fichier_par_titre(self):
        p, r = mk("prudent", "toujours")
        self.assertTrue(p("edit", "modifier a.py", "+x"))
        self.assertTrue(p("edit", "modifier a.py", "+y"))
        self.assertEqual(len(r.asked), 1)

    def test_oubli_des_regles(self):
        p, r = mk("prudent", "toujours", "non")
        p("command", "c", "x")
        p.forget_rules()
        self.assertFalse(p("command", "c", "x"))
        self.assertEqual(len(r.asked), 2)

    def test_lecture_ignore_les_regles(self):
        p, r = mk("prudent", "toujours")
        p("command", "c", "x")
        p.set_level("lecture")
        self.assertFalse(p("command", "c", "x"))

    def test_changement_de_niveau_garde_les_regles(self):
        p, r = mk("prudent", "toujours")
        p("command", "c", "x")
        p.set_level("equilibre")
        self.assertEqual(len(p.list_rules()), 1)


class TestSure(unittest.TestCase):
    def test_non_sures(self):
        for cmd in ("", "python -m pip install x", "python -m http.server", "git push",
                    "git reset --hard", "git status; rm x", "ruff check", "python -m unittest ; warnings: w"):
            self.assertFalse(is_safe_command(cmd), cmd)

    def test_robuste_aux_entrees_bizarres(self):
        for cmd in (None, 12, 'python -m unittest "unclosed', "\x00"):
            self.assertIsInstance(is_safe_command(cmd), bool)


class TestAudit(unittest.TestCase):
    def test_auto_approbation_journalisee(self):
        class A:
            def __init__(self):
                self.rows = []

            def log(self, action, **kw):
                self.rows.append((action, kw))
        a = A()
        p = ApprovalPolicy(lambda *x: "non", None, "equilibre", audit=a)
        p("edit", "modifier a.py", "+x")
        self.assertEqual(a.rows[0][0], "auto_approve")
        self.assertIn("equilibre", str(a.rows[0][1]))




if __name__ == '__main__':
    unittest.main()
