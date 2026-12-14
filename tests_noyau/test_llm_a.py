"""Tests du client llama.cpp (hm/llm.py) — partie A : hôtes locaux/refusés,
capabilities, count_tokens (avec repli), chat texte simple et payload par défaut.
Serveur factice : tests/llm_fake_server.py (aucun appel au vrai llama.cpp)."""
import json
import unittest

import llm_fake_server as fa
from noyau.llm import LlamaClient

BASE = None


def setUpModule():
    global BASE
    fa.state.update(script=[], status=200, tokenize_ok=True, last_payload=None)
    BASE = fa.start_server()


def tearDownModule():
    fa.stop_server()


class TestHosts(unittest.TestCase):
    def test_refuse_hotes_distants(self):
        for bad in ("http://example.com", "http://192.168.1.5", "http://10.0.0.1:8083"):
            with self.assertRaises(ValueError):
                LlamaClient(bad)

    def test_accepte_hotes_locaux(self):
        for ok in ("http://127.0.0.1:8083", "http://localhost:8083", "http://[::1]:8083"):
            LlamaClient(ok)


class TestBasics(unittest.TestCase):
    def test_capabilities(self):
        caps = LlamaClient(BASE).capabilities()
        self.assertTrue(caps["ok"])
        self.assertEqual(caps["model"], "qwen4-35b")
        self.assertEqual(caps["n_ctx"], 32768)
        self.assertEqual(caps["slots"], 1)
        self.assertTrue(caps["has_tokenize"])
        self.assertIsNone(caps["error"])

    def test_capabilities_serveur_absent(self):
        caps = LlamaClient("http://127.0.0.1:1").capabilities()
        self.assertFalse(caps["ok"])
        self.assertIsNotNone(caps["error"])

    def test_count_tokens(self):
        n = LlamaClient(BASE).count_tokens("un deux trois quatre")  # 20 chars // 4
        self.assertEqual(n, 5)

    def test_count_tokens_repli(self):
        fa.state["tokenize_ok"] = False
        try:
            n = LlamaClient(BASE).count_tokens("abcdefgh")  # ceil(8/3.2) = 3
            self.assertEqual(n, 3)
        finally:
            fa.state["tokenize_ok"] = True

    def test_chat_texte_simple(self):
        fa.state["script"] = [fa.chunk(content="Bonjour "), fa.chunk(content="le monde"),
                              fa.chunk(finish="stop")]
        seen = []
        r = LlamaClient(BASE).chat([{"role": "user", "content": "salut"}],
                                   on_token=seen.append)
        self.assertEqual(r.content, "Bonjour le monde")
        self.assertEqual(seen, ["Bonjour ", "le monde"])
        self.assertEqual(r.finish_reason, "stop")
        self.assertEqual(r.reasoning, "")
        self.assertEqual(r.tool_calls, [])
        self.assertIsNone(r.parse_error)
        self.assertEqual(r.usage.get("completion_tokens"), 5)
        self.assertEqual(r.timings.get("predicted_per_second"), 12.5)
        self.assertEqual(r.tok_per_s, 12.5)
        p = fa.state["last_payload"]
        self.assertTrue(p["stream"])
        self.assertEqual(p["stream_options"], {"include_usage": True})
        self.assertTrue(p["cache_prompt"])
        self.assertEqual(p["max_tokens"], 2048)
        self.assertEqual(p["reasoning_effort"], "low")
        self.assertNotIn("temperature", p)
        self.assertNotIn("tools", p)
        self.assertEqual(p["messages"], [{"role": "user", "content": "salut"}])


if __name__ == "__main__":
    unittest.main()

class TestOpenAIMessages(unittest.TestCase):
    """Régression trouvée en bout en bout : le serveur réel refuse les appels d'outils au format interne (HTTP 500)."""

    def test_internal_tool_calls_converted(self):
        from noyau.llm import _openai_messages
        msgs = [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "list_files", "arguments": {"path": "."}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "a.py"}]
        out = _openai_messages(msgs)
        tc = out[0]["tool_calls"][0]
        self.assertEqual(tc["type"], "function")
        self.assertEqual(tc["function"]["name"], "list_files")
        self.assertEqual(json.loads(tc["function"]["arguments"]), {"path": "."})
        self.assertEqual(out[1], msgs[1])

    def test_openai_format_kept(self):
        from noyau.llm import _openai_messages
        m = {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {"name": "x", "arguments": "{}"}}]}
        self.assertEqual(_openai_messages([m])[0]["tool_calls"][0]["function"]["arguments"], "{}")
