"""Tests des skills : module etabli.skills (fichiers SKILL.md)."""
import os
import shutil
import sys
import unittest
import uuid

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [RACINE, ICI]

from etabli import skills  # noqa: E402

TMP = os.path.join(os.path.dirname(RACINE), "_tmp_etabli_skills")


def _dossiers():
    base = os.path.join(TMP, uuid.uuid4().hex[:8])
    racine, ws = os.path.join(base, "racine"), os.path.join(base, "ws")
    os.makedirs(racine)
    os.makedirs(ws)
    return racine, ws


def _ecrire(chemin, data):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "wb") as f:
        f.write(data)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class TestLecture(unittest.TestCase):
    def test_frontmatter_crlf_bom(self):
        racine, ws = _dossiers()
        p = os.path.join(racine, "skills", "stats", "SKILL.md")
        _ecrire(p, "﻿---\r\nname: stats\r\ndescription: Analyse stat\r\n---\r\n# Étapes\r\n1. lire\r\n".encode())
        s = skills.lire(p)
        self.assertEqual(s["nom"], "stats")
        self.assertEqual(s["description"], "Analyse stat")
        self.assertEqual(s["corps"], "# Étapes\n1. lire")

    def test_sans_frontmatter_nom_du_dossier(self):
        racine, ws = _dossiers()
        p = os.path.join(racine, "skills", "brut", "SKILL.md")
        _ecrire(p, "Fais ceci puis cela.\n".encode())
        s = skills.lire(p)
        self.assertEqual(s["nom"], "brut")
        self.assertEqual(s["description"], "")
        self.assertEqual(s["corps"], "Fais ceci puis cela.")

    def test_description_guillemets_et_bornes(self):
        racine, ws = _dossiers()
        p = os.path.join(racine, "skills", "x", "SKILL.md")
        _ecrire(p, ('---\nname: x\ndescription: "' + "d" * 500 + '"\n---\n' + "c" * 9000).encode())
        s = skills.lire(p)
        self.assertEqual(len(s["description"]), skills.MAX_DESC)
        self.assertEqual(len(s["corps"]), skills.MAX_CORPS)

    def test_fichier_absent(self):
        self.assertIsNone(skills.lire(os.path.join(TMP, "rien", "SKILL.md")))


class TestListe(unittest.TestCase):
    def test_projet_prioritaire_et_tri(self):
        racine, ws = _dossiers()
        skills.enregistrer(racine, ws, "zeta", "global z", "corps z", "global")
        skills.enregistrer(racine, ws, "alpha", "global a", "corps a", "global")
        skills.enregistrer(racine, ws, "alpha", "projet a", "corps pa", "projet")
        l = skills.lister(racine, ws)
        self.assertEqual([s["nom"] for s in l], ["alpha", "zeta"])
        self.assertEqual(l[0]["portee"], "projet")
        self.assertEqual(skills.trouver(racine, ws, "alpha")["corps"], "corps pa")
        self.assertEqual(skills.trouver(racine, None, "alpha")["corps"], "corps a")
        self.assertIsNone(skills.trouver(racine, ws, "inconnu"))
        self.assertIsNone(skills.trouver(racine, ws, "../alpha"))

    def test_dossier_sans_skill_ignore(self):
        racine, ws = _dossiers()
        os.makedirs(os.path.join(racine, "skills", "vide"))
        self.assertEqual(skills.lister(racine, ws), [])


class TestEnregistrer(unittest.TestCase):
    def test_noms_refuses(self):
        racine, ws = _dossiers()
        for nom in ("../x", "A", "é", "", "a" * 41, "a/b", "-a"):
            with self.assertRaises(ValueError, msg=nom):
                skills.enregistrer(racine, ws, nom, "d", "c", "global")
        self.assertFalse(os.path.exists(os.path.join(racine, "skills")))

    def test_refus_description_vide_et_projet_sans_dossier(self):
        racine, ws = _dossiers()
        with self.assertRaises(ValueError):
            skills.enregistrer(racine, ws, "ok", "  ", "c", "global")
        with self.assertRaises(ValueError):
            skills.enregistrer(racine, None, "ok", "d", "c", "projet")
        with self.assertRaises(ValueError):
            skills.enregistrer(racine, ws, "ok", "d", "c", "ailleurs")

    def test_aller_retour(self):
        racine, ws = _dossiers()
        r = skills.enregistrer(racine, ws, "rapport-dv3f", "Rapport DV3F\nsur deux lignes", "## Étapes\n1. a", "projet")
        self.assertEqual(r["chemin"], os.path.join(ws, ".etabli", "skills", "rapport-dv3f", "SKILL.md"))
        s = skills.trouver(racine, ws, "rapport-dv3f")
        self.assertEqual(s["description"], "Rapport DV3F sur deux lignes")
        self.assertEqual(s["corps"], "## Étapes\n1. a")

    def test_modele_contient_les_sections(self):
        for titre in ("Quand l'utiliser", "Étapes", "Règles à respecter", "Format du résultat", "Exemple", "Pièges à éviter"):
            self.assertIn(titre, skills.MODELE)


if __name__ == "__main__":
    unittest.main()
