"""Tests du client llama.cpp (hm/llm.py) — partie B : raisonnement, tool_calls
fragmentés, repli de parsing, erreurs HTTP, stop_event, variantes de payload."""
import json
import threading
import unittest

import llm_fake_server as fa
from noyau.llm import LlamaClient, LlamaError


def setUpModule():
    fa.state.update(script=[], status=200, tokenize_ok=True, last_payload=None)
    fa.BASE = fa.start_server()


def tearDownModule():
    fa.stop_server()


def tc(idx, tc_id=None, name=None, args=None):
    """Fragment de tool_call dans un delta."""
    fn = {}
    if name is not None:
        fn["name"] = name
    if args is not None:
        fn["arguments"] = args
    d = {"index": idx}
    if tc_id:
        d["id"] = tc_id
    if fn:
        d["function"] = fn
    return {"choices": [{"delta": {"tool_calls": [d]}, "finish_reason": None}]}


class TestReasoning(unittest.TestCase):
    def test_reasoning_et_texte(self):
        fa.state["script"] = [
            {"choices": [{"delta": {"reasoning_content": "Je "}, "finish_reason": None}]},
            {"choices": [{"delta": {"reasoning_content": "réfléchis"}, "finish_reason": None}]},
            fa.chunk(content="Réponse", finish="stop")]
        seen_r, seen_t = [], []
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}],
                                      on_token=seen_t.append, on_reasoning=seen_r.append)
        self.assertEqual(r.reasoning, "Je réfléchis")
        self.assertEqual(seen_r, ["Je ", "réfléchis"])
        self.assertEqual(r.content, "Réponse")
        self.assertEqual(seen_t, ["Réponse"])


class TestToolCallsFragmentes(unittest.TestCase):
    def test_arguments_fragmentes_par_index(self):
        fa.state["script"] = [
            tc(0, tc_id="call_1", name="read_file", args='{"path": "a'),
            tc(0, args='.py"}'),
            tc(1, tc_id="call_2", name="ls", args='{"dir": "."}'),
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "lis"}])
        self.assertEqual(r.finish_reason, "tool_calls")
        self.assertIsNone(r.parse_error)
        self.assertEqual(r.tool_calls, [
            {"id": "call_1", "name": "read_file", "arguments": {"path": "a.py"}},
            {"id": "call_2", "name": "ls", "arguments": {"dir": "."}}])

    def test_json_arguments_invalide(self):
        fa.state["script"] = [tc(0, tc_id="c", name="x", args='{"broken":}'),
                              {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}]
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}])
        self.assertEqual(r.tool_calls, [])
        self.assertIsNotNone(r.parse_error)

    def test_tool_call_dans_le_contenu_format1(self):
        bloc = '<tool_call>{"id": "f1", "name": "ls", "arguments": {"dir": "."}}</tool_call>'
        fa.state["script"] = [fa.chunk(content="Je liste : " + bloc, finish="stop")]
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}])
        self.assertEqual(r.tool_calls, [{"id": "f1", "name": "ls", "arguments": {"dir": "."}}])
        self.assertIsNone(r.parse_error)

    def test_tool_call_dans_le_contenu_format2(self):
        txt = '<function=run_cmd><parameter=cmd>dir</parameter><parameter=cwd>.</parameter></function>'
        fa.state["script"] = [fa.chunk(content=txt, finish="stop")]
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}])
        self.assertEqual(r.tool_calls, [{"id": "fallback_0", "name": "run_cmd",
                                         "arguments": {"cmd": "dir", "cwd": "."}}])

    def test_repli_json_invalide(self):
        bad = '<tool_call>{"name": "x", "arguments": {cassé}}</tool_call>'
        fa.state["script"] = [fa.chunk(content=bad, finish="stop")]
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}])
        self.assertEqual(r.tool_calls, [])
        self.assertIsNotNone(r.parse_error)


class TestErreurs(unittest.TestCase):
    def test_http_500(self):
        fa.state["status"] = 500
        try:
            with self.assertRaises(LlamaError) as cm:
                LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}])
        finally:
            fa.state["status"] = 200
        self.assertIn("500", str(cm.exception))

    def test_stop_event(self):
        fa.state["script"] = [fa.chunk(content=f"mots-{i} ") for i in range(20)]
        ev = threading.Event()
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}],
                                       on_token=lambda t: ev.set(), stop_event=ev)
        self.assertEqual(r.finish_reason, "interrupted")
        self.assertTrue(ev.is_set())
        self.assertIn("mots-0", r.content)


class TestPayload(unittest.TestCase):
    def test_options_payload(self):
        fa.state["script"] = [fa.chunk(content="ok", finish="stop")]
        tools = [{"type": "function", "function": {"name": "ls", "parameters": {}}}]
        LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}], tools=tools,
                                  max_tokens=512, temperature=0.2,
                                  reasoning_effort="off")
        p = fa.state["last_payload"]
        self.assertEqual(p["tools"], tools)
        self.assertEqual(p["temperature"], 0.2)
        self.assertEqual(p["max_tokens"], 512)
        self.assertEqual(p["reasoning_effort"], "off")
        self.assertEqual(p["chat_template_kwargs"], {"enable_thinking": False})

    def test_tok_per_s_calcule_sans_timings(self):
        c = {"choices": [{"delta": {"content": "x"}, "finish_reason": "stop"}],
             "usage": {"completion_tokens": 10}}
        fa.state["script"] = [c]
        r = LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}])
        self.assertEqual(r.timings, {})
        self.assertGreater(r.tok_per_s, 0)

    def test_effort_high_sans_kwargs(self):
        fa.state["script"] = [fa.chunk(content="ok", finish="stop")]
        LlamaClient(fa.BASE).chat([{"role": "user", "content": "?"}],
                                  reasoning_effort="high")
        p = fa.state["last_payload"]
        self.assertEqual(p["reasoning_effort"], "high")
        self.assertNotIn("chat_template_kwargs", p)
        self.assertNotIn("temperature", p)


if __name__ == "__main__":
    unittest.main()