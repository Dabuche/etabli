"""Tests agent A : réponse directe, outil, mode ask, plafonds, boucle,
parse_error, outil inconnu."""
import unittest

from agent_tools import call, make  # noqa: F401
from noyau.llm import Reply           # noqa: E402


def tool_msgs(ctx):
    return [m for m in ctx.messages() if m["role"] == "tool"]


class TestAgentA(unittest.TestCase):

    def test_reponse_directe(self):
        agent, ctx, _ = make([Reply(content="bonjour")])
        r = agent.run_turn("salut")
        self.assertEqual(r.text, "bonjour")
        self.assertEqual(r.stopped_reason, "done")
        self.assertEqual(r.llm_calls, 1)
        self.assertEqual(r.tool_calls, 0)

    def test_outil_puis_reponse(self):
        agent, ctx, _ = make([Reply(tool_calls=[call("list_files", {})]),
                              Reply(content="voilà")])
        r = agent.run_turn("liste")
        self.assertEqual(r.tool_calls, 1)
        self.assertEqual(r.text, "voilà")
        self.assertEqual(r.stopped_reason, "done")
        self.assertEqual(len(tool_msgs(ctx)), 1)
        self.assertIn("tool", str(agent.client.calls[1]["messages"][2]))

    def test_outil_interdit_en_ask_refuse_par_le_moteur(self):
        agent, ctx, _ = make([Reply(tool_calls=[call(
            "create_file", {"path": "x.txt", "content": "y"})]),
            Reply(content="ok")], mode="ask")
        r = agent.run_turn("crée un fichier")
        self.assertEqual(r.tool_calls, 1)
        self.assertEqual(tool_msgs(ctx)[0]["content"],
                         "REFUSE: outil indisponible en mode ask")
        # le schéma create_file n'est même pas exposé au modèle en mode ask
        noms = [t["function"]["name"] for t in agent.client.calls[0]["tools"]]
        self.assertNotIn("create_file", noms)
        self.assertIn("list_files", noms)
        self.assertEqual(r.stopped_reason, "done")

    def test_plafond_iterations(self):
        agent, _, _ = make([Reply(tool_calls=[call("list_files", {})])
                            for _ in range(5)], max_iterations=2)
        r = agent.run_turn("liste")
        self.assertEqual(r.stopped_reason, "max_iterations")
        self.assertEqual(r.iterations, 2)
        self.assertEqual(r.llm_calls, 2)

    def test_boucle_avertit_puis_arrete(self):
        agent, ctx, _ = make([Reply(tool_calls=[
            call("list_files", {"path": "."})]) for _ in range(12)])
        r = agent.run_turn("liste")
        self.assertEqual(r.stopped_reason, "error")
        self.assertIn("Boucle", r.text)
        self.assertEqual(r.tool_calls, 9)                      # 3 détections x 3 appels
        avis = [m for m in ctx.messages() if m.get("role") == "user"
                and str(m.get("content", "")).startswith("[boucle]")]
        self.assertEqual(len(avis), 2)                         # 2 avertissements, puis arrêt

    def test_meme_appel_resultats_differents_n_est_pas_une_boucle(self):
        agent, _, _ = make([Reply(tool_calls=[call("compteur", {})]) for _ in range(6)]
                           + [Reply(content="fini")])
        etat = {"n": 0}

        def compteur():
            etat["n"] += 1
            return f"progression {etat['n']}"
        agent.registry.register("compteur", {"description": "x", "parameters":
                                             {"type": "object", "properties": {}}},
                                compteur, ("code",), "read")
        r = agent.run_turn("suis la progression")
        self.assertEqual(r.stopped_reason, "done")
        self.assertEqual(r.tool_calls, 6)

    def test_avertissement_puis_le_modele_change_de_methode(self):
        agent, _, _ = make([Reply(tool_calls=[call("list_files", {"path": "."})])
                            for _ in range(3)]
                           + [Reply(tool_calls=[call("list_files", {"path": "sous"})]),
                              Reply(content="ok")])
        r = agent.run_turn("liste")
        self.assertEqual(r.stopped_reason, "done")

    def test_parse_error_une_relance_puis_ok(self):
        agent, ctx, _ = make([Reply(content="", parse_error="JSON invalide"),
                              Reply(content="corrigé")])
        r = agent.run_turn("x")
        self.assertEqual(r.stopped_reason, "done")
        self.assertEqual(r.text, "corrigé")
        self.assertEqual(r.llm_calls, 2)

    def test_parse_error_deux_fois_erreur(self):
        agent, _, _ = make([Reply(parse_error="bad"), Reply(parse_error="bad")])
        r = agent.run_turn("x")
        self.assertEqual(r.stopped_reason, "error")
        self.assertEqual(r.llm_calls, 2)

    def test_coupure_appel_outil_explique_la_coupure(self):
        agent, ctx, _ = make([Reply(content="", parse_error="JSON invalide", finish_reason="length"),
                              Reply(content="", parse_error="JSON invalide", finish_reason="length"),
                              Reply(content="découpé")], max_tokens=1000)
        r = agent.run_turn("x")
        self.assertEqual(r.stopped_reason, "done")           # deux coupures tolérées
        msgs = [m["content"] for m in ctx.messages() if m["role"] == "user"]
        self.assertTrue(any("coupée" in m and "1000" in m and "plusieurs" in m for m in msgs))
        self.assertFalse(any("corrige les arguments" in m for m in msgs))

    def test_reponse_texte_coupee_signalee(self):
        agent, _, _ = make([Reply(content="début du texte", finish_reason="length")], max_tokens=500)
        r = agent.run_turn("x")
        self.assertIn("début du texte", r.text)
        self.assertIn("coupée", r.text)

    def test_outil_inconnu_erreur(self):
        agent, ctx, _ = make([Reply(tool_calls=[call("outil_inconnu", {})]),
                              Reply(content="fin")])
        r = agent.run_turn("x")
        self.assertEqual(r.tool_calls, 1)
        self.assertTrue(tool_msgs(ctx)[0]["content"].startswith("ERREUR:"))
        self.assertEqual(r.stopped_reason, "done")

    def test_arguments_invalides_erreur(self):
        agent, ctx, _ = make([Reply(tool_calls=[
            call("read_file", {"path": "a.txt", "inconnu": 1}),
            call("read_file", {}),
            call("list_files", "pas-un-dict")]), Reply(content="fin")])
        r = agent.run_turn("x")
        contents = [m["content"] for m in tool_msgs(ctx)]
        self.assertTrue(contents[0].startswith("ERREUR: argument inattendu"))
        self.assertTrue(contents[1].startswith("ERREUR: argument manquant"))
        self.assertTrue(contents[2].startswith("ERREUR:"))


if __name__ == "__main__":
    unittest.main()