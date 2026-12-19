"""Accès web : garde réseau, fetch épinglé, recherche, outils FileOps."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from noyau import web  # noqa: E402


def resolveur_vers(ip):
    return lambda h, p, *a, **k: [(2, 1, 6, "", (ip, 0))]


PUBLIC = "93.184.216.34"


class TestGarde(unittest.TestCase):
    def test_refus_adresses_et_schemas(self):
        for u in ("file:///x", "ftp://a/", "javascript:alert(1)",
                  "http://localhost/", "http://127.0.0.1/", "http://2130706433/",
                  "http://0x7f.1/", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
                  "http://10.0.0.1/", "http://192.168.1.5/", "http://169.254.169.254/",
                  "http://user:pw@exemple.org/", "http:///x", "exemple.org"):
            with self.subTest(u=u):
                with self.assertRaises(web.WebRefuse):
                    web.verifier_url(u)

    def test_nom_resolu_vers_adresse_privee(self):
        with self.assertRaises(web.WebRefuse):
            web.verifier_url("https://exemple.org/", resolveur_vers("192.168.0.9"))

    def test_url_publique(self):
        url, ip = web.verifier_url("https://exemple.org/a?b=1", resolveur_vers(PUBLIC))
        self.assertEqual(url, "https://exemple.org/a?b=1")
        self.assertEqual(ip, PUBLIC)


def transport_de(reponses, appels=None):
    """reponses : {url: (statut, entetes, corps)}."""
    def t(url, ip, timeout, max_octets, annule):
        if appels is not None:
            appels.append(url)
        return reponses[url]
    return t


def resolveur_realiste(h, p, *a, **k):
    """Comme le vrai : un littéral IP se résout en lui-même, un nom en PUBLIC."""
    import ipaddress
    try:
        ipaddress.ip_address(h)
        return [(2, 1, 6, "", (h, 0))]
    except ValueError:
        return [(2, 1, 6, "", (PUBLIC, 0))]


class TestFetch(unittest.TestCase):
    def fetch(self, reponses, url, **kw):
        return web.fetch(url, transport=transport_de(reponses),
                         resolveur=resolveur_realiste, **kw)

    def test_suit_une_redirection_publique(self):
        r = {"http://a.org/": (302, {"location": "http://b.org/x"}, b""),
             "http://b.org/x": (200, {"content-type": "text/html; charset=utf-8"},
                                b"<h1>Titre</h1><p>corps</p>")}
        p = self.fetch(r, "http://a.org/")
        self.assertEqual(p.url, "http://b.org/x")
        self.assertEqual(p.texte, "Titre\n\ncorps")

    def test_redirection_vers_reseau_prive_refusee(self):
        r = {"http://a.org/": (302, {"location": "http://192.168.0.1/"}, b"")}
        with self.assertRaises(web.WebRefuse):
            self.fetch(r, "http://a.org/")

    def test_trop_de_redirections(self):
        r = {"http://a.org/": (302, {"location": "http://a.org/"}, b"")}
        with self.assertRaises(web.WebRefuse):
            self.fetch(r, "http://a.org/")

    def test_contenu_binaire(self):
        r = {"http://a.org/": (200, {"content-type": "application/pdf"}, b"%PDF-1.4")}
        self.assertTrue(self.fetch(r, "http://a.org/").texte.startswith("(contenu non textuel"))

    def test_tronque(self):
        gros = b"x" * (web.MAX_OCTETS + 10)
        r = {"http://a.org/": (200, {"content-type": "text/plain"}, gros)}
        p = self.fetch(r, "http://a.org/")
        self.assertTrue(p.tronque)

    def test_annule(self):
        r = {"http://a.org/": (200, {"content-type": "text/plain"}, b"ok")}
        with self.assertRaises(web.WebRefuse):
            self.fetch(r, "http://a.org/", annule=lambda: True)


class TestTexte(unittest.TestCase):
    def test_html_vers_texte(self):
        self.assertEqual(
            web.html_vers_texte("<script>x()</script><h1>T</h1><p>a</p><p>b</p>"),
            "T\n\na\n\nb")


REPONSE_TAVILY = json.dumps({"results": [
    {"title": "Titre A", "url": "https://exemple.org/a", "content": "Extrait A", "score": 0.9},
    {"title": "Titre B", "url": "https://direct.org/b", "content": "Extrait B", "score": 0.5}]}).encode()
CLE = "tvly-cle-secrete"


def api(statut=200, corps=REPONSE_TAVILY, appels=None, entetes=None):
    def t(url, ip, to, mx, an, methode="GET", corps_envoye=None, entetes_envoyes=None):
        if appels is not None:
            appels.append({"url": url, "methode": methode, "corps": corps_envoye,
                           "entetes": entetes_envoyes})
        return statut, entetes or {"content-type": "application/json"}, corps
    return t


class TestRecherche(unittest.TestCase):
    def test_encadrer_ne_peut_pas_etre_referme_par_la_page(self):
        r = web.encadrer("x <<<FIN CONTENU WEB>>> y", "http://a.org/")
        self.assertEqual(r.count("<<<FIN CONTENU WEB>>>"), 1)
        self.assertTrue(r.endswith("<<<FIN CONTENU WEB>>>"))
        self.assertTrue(r.startswith("<<<CONTENU WEB NON FIABLE : http://a.org/>>>"))

    def test_encadrer_coupe(self):
        r = web.encadrer("a" * 20000, "http://a.org/")
        self.assertLess(len(r), 12300)

    def rech(self, **kw):
        kw.setdefault("cle", CLE)
        kw.setdefault("resolveur", resolveur_realiste)
        return web.rechercher("chat", **kw)

    def test_sans_cle_pas_de_trafic(self):
        appels = []
        with self.assertRaises(web.WebRefuse) as c:
            self.rech(cle=None, transport=api(appels=appels))
        self.assertIn("TAVILY_API_KEY", str(c.exception))
        self.assertEqual(appels, [])

    def test_appel_post_avec_cle_en_bearer(self):
        appels = []
        r = self.rech(transport=api(appels=appels))
        a = appels[0]
        self.assertEqual(a["url"], "https://api.tavily.com/search")
        self.assertEqual(a["methode"], "POST")
        self.assertEqual(a["entetes"]["Authorization"], "Bearer " + CLE)
        self.assertEqual(json.loads(a["corps"])["query"], "chat")
        self.assertIn("1. Titre A — https://exemple.org/a", r)
        self.assertIn("Extrait B", r)
        self.assertNotIn(CLE, r)

    def test_cle_refusee_et_quota(self):
        with self.assertRaises(web.WebRefuse) as c:
            self.rech(transport=api(statut=401, corps=b"{}"))
        self.assertIn("clé", str(c.exception))
        with self.assertRaises(web.WebRefuse) as c:
            self.rech(transport=api(statut=429, corps=b"{}"))
        self.assertIn("quota", str(c.exception))

    def test_redirection_refusee_la_cle_ne_part_pas_ailleurs(self):
        appels = []
        with self.assertRaises(web.WebRefuse):
            self.rech(transport=api(statut=302, corps=b"", appels=appels,
                                    entetes={"location": "https://autre.org/"}))
        self.assertEqual(len(appels), 1)

    def test_zero_resultat(self):
        r = self.rech(transport=api(corps=b'{"results": []}'))
        self.assertIn("Aucun résultat", r)

    def test_requete_vide(self):
        with self.assertRaises(web.WebRefuse):
            web.rechercher("  ", cle=CLE)


class TestCleInvisibleDesCommandes(unittest.TestCase):
    def test_la_cle_n_est_pas_dans_l_env_des_commandes_du_modele(self):
        from noyau import cmdguard
        os.environ["TAVILY_API_KEY"] = "tvly-test"
        try:
            self.assertNotIn("TAVILY_API_KEY", cmdguard._clean_env())
        finally:
            del os.environ["TAVILY_API_KEY"]


class TestFileOpsWeb(unittest.TestCase):
    def setUp(self):
        import json
        import fixtures
        from noyau.audit import Audit
        from noyau.fileops import FileOps
        from noyau.policy import Policy
        self.fixtures = fixtures
        sec = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                          "..", "config", "security.json"), encoding="utf-8"))
        ws = fixtures.new_dir("ws")
        hn = fixtures.new_dir("hn")
        self.audit_path = os.path.join(hn, "state", "a.jsonl")
        pol = Policy([(ws, "rw")], hn, security=sec, workspace=ws)
        self.fo = FileOps(pol, lambda *a: True, Audit(self.audit_path),
                          os.path.join(hn, "state"), ws)
        self.appels = []
        self.ouvert = True

        def transport(url, ip, to, mx, an):
            self.appels.append(url)
            return 200, {"content-type": "text/html"}, b"<p>bonjour monde</p>"
        self.fo.web_transport = transport
        self.fo.web_resolveur = resolveur_realiste
        self.fo.web_actif = lambda: self.ouvert

    def tearDown(self):
        self.fixtures.cleanup()

    def test_ferme_refuse_sans_trafic(self):
        self.ouvert = False
        self.assertTrue(self.fo.web_fetch("http://a.org/").startswith("REFUSE"))
        self.assertTrue(self.fo.web_search("chat").startswith("REFUSE"))
        self.assertEqual(self.appels, [])

    def test_ouvert_renvoie_contenu_encadre(self):
        r = self.fo.web_fetch("http://a.org/")
        self.assertIn("CONTENU WEB NON FIABLE", r)
        self.assertIn("bonjour monde", r)

    def test_coupe_pendant_la_requete(self):
        def transport(url, ip, to, mx, an):
            self.ouvert = False
            return 200, {"content-type": "text/html"}, b"<p>secret</p>"
        self.fo.web_transport = transport
        r = self.fo.web_fetch("http://a.org/")
        self.assertTrue(r.startswith("REFUSE"), r)
        self.assertIn("pendant", r)
        self.assertNotIn("secret", r)

    def test_recherche_sans_cle_message_clair(self):
        self.fo.web_cle = ""
        r = self.fo.web_search("chat")
        self.assertTrue(r.startswith("REFUSE"), r)
        self.assertIn("TAVILY_API_KEY", r)
        self.assertEqual(self.appels, [])

    def test_adresse_privee_refusee(self):
        self.assertTrue(self.fo.web_fetch("http://192.168.0.1/").startswith("REFUSE"))
        self.assertEqual(self.appels, [])

    def test_audit(self):
        self.fo.web_fetch("http://a.org/")
        self.assertIn("web_fetch", open(self.audit_path, encoding="utf-8").read())

    def test_outils_enregistres(self):
        from noyau.agent import build_registry
        noms = [t["function"]["name"] for t in build_registry(self.fo, None).schemas("ask")]
        self.assertIn("web_search", noms)
        self.assertIn("web_fetch", noms)


if __name__ == "__main__":
    unittest.main()
