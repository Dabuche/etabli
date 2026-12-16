"""Tests agent B : compression, hooks, stop_event, raisonnement, clé read_file."""
import os
import threading
import unittest

from agent_tools import FakeClient, call, make  # noqa: F401
from noyau.llm import Reply                        # noqa: E402


def tool_msgs(ctx):
    return [m for m in ctx.messages() if m["role"] == "tool"]


class TestAgentB(unittest.TestCase):

    def test_compression_declenchee(self):
        # le gros message doit devenir un vieux tour pour être fusionné :
        # on joue des tours jusqu'à ce que la compression permette de finir
        agent, ctx, _ = make([Reply(content="ok")] * 8,
                             n_ctx=1000, reserve=0)
        fini = None
        for i in range(8):
            r = agent.run_turn("mot " * 3000 if i == 0 else "x")
            if r.stopped_reason == "done":
                fini = r
                break
        self.assertIsNotNone(fini, "la compression ne s'est jamais réussie")
        self.assertGreaterEqual(ctx.compressions, 1)
        self.assertEqual(fini.text, "ok")

    def test_calibrage_sur_le_prompt_du_serveur(self):
        agent, ctx, _ = make([Reply(content="ok", usage={"prompt_tokens": 5000})])
        agent.run_turn("bonjour")
        self.assertGreater(ctx.surcout_outils, 0)      # définitions d'outils comptées
        # écart serveur - estimation (messages au moment de l'appel), hors outils
        estime = ctx._total() - 1                      # sans la réponse « ok » (1 jeton)
        self.assertEqual(ctx.surcout_gabarit, 5000 - estime - ctx.surcout_outils)
        self.assertEqual(ctx.occupation(), 5000 + 1)   # prompt mesuré + la réponse ajoutée

    def test_messages_ecrits_pendant_le_tour(self):
        agent, ctx, _ = make([Reply(tool_calls=[call("list_files", {})]),
                              Reply(content="fin")])
        file = [["où en es-tu ?"]]
        agent.entrees = lambda: file.pop() if file else []
        agent.run_turn("liste")
        msgs = agent.client.calls[1]["messages"]
        # lu après le résultat d'outil, avant le second appel au modèle
        self.assertEqual([m["role"] for m in msgs[-3:]], ["assistant", "tool", "user"])
        self.assertEqual(msgs[-1]["content"], "où en es-tu ?")

    def test_compress_failed(self):
        agent, ctx, _ = make([Reply(content="x")], n_ctx=50, reserve=0)
        r = agent.run_turn("question " * 500)
        self.assertEqual(r.stopped_reason, "compress_failed")
        self.assertEqual(r.llm_calls, 0)

    def test_before_tool_refuse(self):
        agent, ctx, _ = make([Reply(tool_calls=[call("mon_outil", {})]),
                              Reply(content="fin")])
        agent.registry.register(
            "mon_outil",
            {"description": "outil de test",
             "parameters": {"type": "object", "properties": {}}},
            lambda: "OK_interne", ("ask", "plan", "code"), "read")
        vus = []
        agent.hooks.before_tool.append(
            lambda n, a: vus.append(n) or "STOP: refusé par le hook")
        r = agent.run_turn("x")
        self.assertEqual(vus, ["mon_outil"])
        self.assertEqual(tool_msgs(ctx)[0]["content"], "STOP: refusé par le hook")
        self.assertEqual(r.stopped_reason, "done")

    def test_hook_qui_plante_ignore(self):
        agent, ctx, _ = make([Reply(tool_calls=[call("list_files", {})]),
                              Reply(content="fin")])
        agent.hooks.before_tool.append(lambda n, a: 1 / 0)
        agent.hooks.after_tool.append(lambda *a: 1 / 0)
        r = agent.run_turn("x")
        self.assertEqual(r.stopped_reason, "done")
        self.assertEqual(r.text, "fin")
        self.assertEqual(len(agent.hooks.errors), 2)
        self.assertTrue(tool_msgs(ctx))

    def test_on_session_start(self):
        agent, _, _ = make([Reply(content="ok"), Reply(content="ok2")])
        vus = []
        agent.hooks.on_session_start.append(lambda c: vus.append(c))
        agent.run_turn("a")
        agent.run_turn("b")
        self.assertEqual(len(vus), 1)

    def test_stop_event_avant_appel(self):
        agent, _, _ = make([Reply(content="x")])
        ev = threading.Event()
        ev.set()
        r = agent.run_turn("x", stop_event=ev)
        self.assertEqual(r.stopped_reason, "interrupted")
        self.assertEqual(r.llm_calls, 0)

    def test_stop_event_pendant_chat(self):
        agent, _, _ = make([])
        ev = threading.Event()

        class Client:
            def chat(self, messages, tools=None, max_tokens=2048,
                     reasoning_effort="low", stop_event=None, **kw):
                ev.set()
                return Reply(content="partiel")

        agent.client = Client()
        r = agent.run_turn("x", stop_event=ev)
        self.assertEqual(r.stopped_reason, "interrupted")
        self.assertEqual(r.text, "partiel")

    def test_raisonnement_absent_de_historique(self):
        agent, ctx, _ = make([Reply(content="bonjour",
                                    reasoning="réflexion interne secrète")])
        agent.run_turn("salut")
        joined = " ".join(str(m.get("content") or "") for m in ctx.messages())
        self.assertNotIn("réflexion interne secrète", joined)
        self.assertIn("bonjour", joined)

    def test_cle_read_file(self):
        agent, ctx, fo = make([])
        p = os.path.join(fo.workspace, "a.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("ligne1\nligne2\n")
        agent.client.replies = [
            Reply(tool_calls=[call("read_file", {"path": p}),
                              call("read_file", {"path": p})]),
            Reply(content="lu")]
        r = agent.run_turn("lis")
        self.assertEqual(len(ctx._seen_keys), 1)
        k = next(iter(ctx._seen_keys))
        self.assertTrue(k.startswith("read:%s:1-:" % os.path.realpath(p)))
        contents = [m["content"] for m in tool_msgs(ctx)]
        self.assertIn("déjà dans le contexte", contents[1])


if __name__ == "__main__":
    unittest.main()