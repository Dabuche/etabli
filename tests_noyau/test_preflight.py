"""Tests de hm/preflight.py : load_config et check_all (serveur factice)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from noyau.preflight import load_config, check_all  # noqa: E402
import fixtures  # noqa: E402

# Vrai security.json du harnais. NB : policy._hard_deny exige une extension
# whitelistée pour TOUT chemin en écriture (y compris les dossiers) : un
# workspace sans extension (cas courant) donnera donc effective_rights "-"
# même avec un grant. Limite documentée dans le compte rendu.
_SEC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "..", "config", "security.json")
with open(_SEC_PATH, encoding="utf-8") as _f:
    SEC_MIN = json.load(_f)


class FakeClient:
    def __init__(self, caps):
        self._caps = caps

    def capabilities(self):
        return dict(self._caps)


OK_CAPS = {"ok": True, "model": "qwen4-35b", "n_ctx": 32768, "slots": 1,
           "has_tokenize": True, "error": None}


class TestLoadConfig(unittest.TestCase):
    def setUp(self):
        self.d = fixtures.new_dir("cfg")

    def tearDown(self):
        fixtures.cleanup()

    def _write(self, obj):
        p = os.path.join(self.d, "config.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(obj, f)
        return p

    def test_valide_et_defauts(self):
        cfg = load_config(self._write({"agent": {"mode": "ask"}}))
        self.assertEqual(cfg["agent"]["mode"], "ask")
        self.assertEqual(cfg["agent"]["effort"], "low")  # défaut fusionné
        self.assertEqual(cfg["server"]["base_url"], "http://127.0.0.1:8083")

    def test_max_iterations_hors_bornes(self):
        for v in (0, 301, "douze"):
            with self.assertRaises(ValueError):
                load_config(self._write({"agent": {"max_iterations": v}}))

    def test_effort_et_mode_invalides(self):
        with self.assertRaises(ValueError):
            load_config(self._write({"agent": {"effort": "ultra"}}))
        with self.assertRaises(ValueError):
            load_config(self._write({"agent": {"mode": "auto"}}))

    def test_url_non_loopback(self):
        with self.assertRaises(ValueError):
            load_config(self._write({"server": {"base_url": "http://8.8.8.8:80"}}))
        with self.assertRaises(ValueError):
            load_config(self._write({"server": {"base_url": "ftp://127.0.0.1"}}))

    def test_section_et_cle_inconnues(self):
        with self.assertRaises(ValueError):
            load_config(self._write({"bidule": {}}))
        with self.assertRaises(ValueError):
            load_config(self._write({"agent": {"magic": 1}}))


class TestCheckAll(unittest.TestCase):
    def setUp(self):
        self.d = fixtures.new_dir("pre")
        self.ws = fixtures.new_dir("ws")
        os.makedirs(os.path.join(self.d, "state"))
        p = os.path.join(self.d, "config.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"server": {"base_url": "http://127.0.0.1:1",
                                  "timeout_s": 1}}, f)
        self.cfg = load_config(p)

    def tearDown(self):
        fixtures.cleanup()

    def _policy(self, grants=(), ws=None, mode="rw"):
        from noyau.policy import Policy
        return Policy(list(grants), self.d, security=SEC_MIN,
                      workspace=ws, workspace_mode=mode)

    def _levels(self, res):
        return [lvl for lvl, _ in res]

    def test_serveur_injoignable_fail(self):
        pol = self._policy([(self.ws, "rw")], ws=self.ws)
        res = check_all(self.cfg, self.d, self.ws, pol)
        fails = [m for l, m in res if l == "fail"]
        self.assertTrue(any("serveur injoignable" in m for m in fails), fails)
        self.assertIn("fail", self._levels(res))

    def test_workspace_refuse_fail(self):
        pol = self._policy(grants=(), ws=None)  # aucun grant -> droits "-"
        res = check_all(self.cfg, self.d, self.ws, pol,
                        client=FakeClient(OK_CAPS))
        fails = [m for l, m in res if l == "fail"]
        self.assertTrue(any("workspace refusé" in m for m in fails), fails)

    def test_tout_ok_avec_client_factice(self):
        pol = self._policy([(self.ws, "rw")], ws=self.ws)
        res = check_all(self.cfg, self.d, self.ws, pol,
                        client=FakeClient(OK_CAPS))
        self.assertNotIn("fail", self._levels(res))
        msgs = " ".join(m for _, m in res)
        self.assertIn("qwen4-35b", msgs)
        self.assertIn("Python", msgs)

    def test_n_ctx_faible_warn(self):
        caps = dict(OK_CAPS, n_ctx=4096)
        pol = self._policy([(self.ws, "rw")], ws=self.ws)
        res = check_all(self.cfg, self.d, self.ws, pol, client=FakeClient(caps))
        self.assertIn("warn", self._levels(res))

    def test_sans_modele_fail(self):
        caps = dict(OK_CAPS, model="")
        pol = self._policy([(self.ws, "rw")], ws=self.ws)
        res = check_all(self.cfg, self.d, self.ws, pol, client=FakeClient(caps))
        self.assertTrue(any("modèle absent" in m for l, m in res if l == "fail"))

    def test_state_manquant_fail(self):
        d2 = fixtures.new_dir("nostate")
        pol = self._policy([(self.ws, "rw")], ws=self.ws)
        res = check_all(self.cfg, d2, self.ws, pol, client=FakeClient(OK_CAPS))
        self.assertTrue(any("state/" in m for l, m in res if l == "fail"))

    def test_security_incomplete_fail(self):
        from noyau.policy import Policy
        pol = Policy([], self.d, security={"deny_dirs": []},
                     workspace=self.ws, workspace_mode="rw")
        res = check_all(self.cfg, self.d, self.ws, pol,
                        client=FakeClient(OK_CAPS))
        self.assertTrue(any("security.json" in m for l, m in res if l == "fail"))


if __name__ == "__main__":
    unittest.main()