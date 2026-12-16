"""Tests du client llama.cpp (hm/llm.py) — partie C : correctifs de la recette
externe. (1) format /props réel du llama-server b12992 (n_ctx dans
default_generation_settings, total_slots à la racine, model_alias) ;
(2) chien de garde stop_event : interruption en < 1 s même serveur muet ;
(3) nom de modèle court : model_alias > id /v1/models > nom de fichier,
et chat() envoie ce nom comme "model"."""
import threading
import time
import unittest

import llm_fake_server as fa
from noyau.llm import LlamaClient, LlamaError

BASE = None
PROPS_ORIG = dict(fa.state["props"])


def setUpModule():
    global BASE
    fa.state.update(script=[], status=200, tokenize_ok=True, last_payload=None)
    BASE = fa.start_server()


def tearDownModule():
    fa.state["props"] = dict(PROPS_ORIG)
    fa.state.pop("models_data", None)
    fa.state["script"] = []
    fa.stop_server()


class TestPropsReelB12992(unittest.TestCase):
    def test_n_ctx_et_slots_format_reel(self):
        fa.state["props"] = {"total_slots": 4,
                             "default_generation_settings": {"n_ctx": 65536},
                             "model_alias": "x"}
        try:
            caps = LlamaClient(BASE).capabilities()
        finally:
            fa.state["props"] = dict(PROPS_ORIG)
        self.assertTrue(caps["ok"])
        self.assertEqual(caps["n_ctx"], 65536)
        self.assertEqual(caps["slots"], 4)
        self.assertEqual(caps["model"], "x")

    def test_n_ctx_racine_prioritaire_sur_default_generation_settings(self):
        fa.state["props"] = {"n_ctx": 8192,
                             "default_generation_settings": {"n_ctx": 65536}}
        try:
            caps = LlamaClient(BASE).capabilities()
        finally:
            fa.state["props"] = dict(PROPS_ORIG)
        self.assertEqual(caps["n_ctx"], 8192)

    def test_slots_racine_total_slots_et_repli_dgs(self):
        fa.state["props"] = {"default_generation_settings": {"total_slots": 2}}
        try:
            caps = LlamaClient(BASE).capabilities()
        finally:
            fa.state["props"] = dict(PROPS_ORIG)
        self.assertEqual(caps["slots"], 2)


class TestModeleCourt(unittest.TestCase):
    def test_model_alias_passe_a_chat(self):
        fa.state["props"] = {"total_slots": 4,
                             "default_generation_settings": {"n_ctx": 65536},
                             "model_alias": "qwen4-35b-a3b"}
        fa.state["script"] = [fa.chunk(content="ok", finish="stop")]
        try:
            c = LlamaClient(BASE)
            caps = c.capabilities()
            c.chat([{"role": "user", "content": "?"}])
            p = fa.state["last_payload"]
            self.assertEqual(caps["model"], "qwen4-35b-a3b")
            self.assertEqual(p["model"], "qwen4-35b-a3b")
        finally:
            fa.state["props"] = dict(PROPS_ORIG)
            fa.state["script"] = []

    def test_id_v1_models_devant_le_chemin(self):
        fa.state["props"] = {"model_path": "models/x/autre.gguf"}
        # /v1/models par défaut renvoie l'id "qwen4-35b"
        try:
            caps = LlamaClient(BASE).capabilities()
            self.assertEqual(caps["model"], "qwen4-35b")
        finally:
            fa.state["props"] = dict(PROPS_ORIG)

    def test_repli_nom_de_fichier_si_pas_dalias_ni_id(self):
        fa.state["props"] = {"model_path": "models/llm/qwen4-35b-a3b.gguf"}
        fa.state["models_data"] = []
        try:
            caps = LlamaClient(BASE).capabilities()
            self.assertEqual(caps["model"], "qwen4-35b-a3b.gguf")
        finally:
            fa.state["props"] = dict(PROPS_ORIG)
            fa.state.pop("models_data", None)


class TestChienDeGarde(unittest.TestCase):
    def test_arret_serveur_muet_en_moins_de_1_5s(self):
        # un chunk puis serveur muet 5 s (traitement long du prompt)
        fa.state["script"] = [fa.chunk(content="début "), {"sleep": 5}]
        ev = threading.Event()

        def stopper():
            time.sleep(0.5)
            ev.set()

        threading.Thread(target=stopper, daemon=True).start()
        try:
            # timeout client volontairement grand : c'est le chien de garde
            # qui doit débloquer la lecture, pas le socket timeout
            t0 = time.time()
            r = LlamaClient(BASE, timeout=60).chat([{"role": "user", "content": "?"}],
                                                   stop_event=ev)
            elapsed = time.time() - t0
        finally:
            fa.state["script"] = []
        self.assertLess(elapsed, 1.5)
        self.assertEqual(r.finish_reason, "interrupted")
        self.assertIn("début", r.content)
        # le chien de garde s'arrête dès la fin de chat()
        time.sleep(0.3)
        vivants = [t for t in threading.enumerate() if t.name == "llm-stop-watch"]
        self.assertEqual(vivants, [])

    def test_arret_pendant_la_lecture_du_prompt(self):
        # aucun en-tête avant 5 s (llama-server lit un long prompt) : /stop entendu quand même
        fa.state["avant_entetes"], fa.state["script"] = 5, [fa.chunk(content="tard")]
        ev = threading.Event()
        threading.Timer(0.5, ev.set).start()
        try:
            t0 = time.time()
            r = LlamaClient(BASE, timeout=60).chat([{"role": "user", "content": "?"}],
                                                   stop_event=ev)
            elapsed = time.time() - t0
        finally:
            fa.state["avant_entetes"], fa.state["script"] = 0, []
        self.assertLess(elapsed, 1.5)
        self.assertEqual(r.finish_reason, "interrupted")

    def test_silence_trop_long_message_clair(self):
        fa.state["avant_entetes"], fa.state["script"] = 3, [fa.chunk(content="tard")]
        try:
            with self.assertRaises(LlamaError) as cm:
                LlamaClient(BASE, timeout=1).chat([{"role": "user", "content": "?"}])
        finally:
            fa.state["avant_entetes"], fa.state["script"] = 0, []
        self.assertIn("rien envoyé pendant 1 s", str(cm.exception))

    def test_arret_serveur_muet_depuis_le_depart(self):
        # serveur muet dès le premier octet, stop levé immédiatement
        fa.state["script"] = [{"sleep": 5}]
        ev = threading.Event()
        ev.set()
        try:
            t0 = time.time()
            r = LlamaClient(BASE, timeout=60).chat([{"role": "user", "content": "?"}],
                                                   stop_event=ev)
            elapsed = time.time() - t0
        finally:
            fa.state["script"] = []
        self.assertLess(elapsed, 1.5)
        self.assertEqual(r.finish_reason, "interrupted")
        self.assertEqual(r.content, "")


if __name__ == "__main__":
    unittest.main()