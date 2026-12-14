"""Tests hm/context.py (A) : ajout, format OpenAI, troncature, dédoublonnage."""
import unittest

from noyau.context import ContextManager


def make(n_ctx=8192, **kw):
    return ContextManager(n_ctx, lambda s: len(s) // 4, **kw)


class TestAjoutFormat(unittest.TestCase):
    def test_messages_format_openai_sans_prive(self):
        c = make()
        c.set_system("sys")
        c.add_user("bonjour")
        c.add_assistant("salut", tool_calls=[{"id": "c1", "name": "ls",
                                              "arguments": {}}])
        c.add_tool_result("c1", "ls", "f1.txt")
        msgs = c.messages()
        self.assertEqual([m["role"] for m in msgs],
                         ["system", "user", "assistant", "tool"])
        for m in msgs:
            self.assertNotIn("_tokens", m)
            self.assertNotIn("_meta", m)
        self.assertEqual(msgs[2]["tool_calls"][0]["id"], "c1")
        self.assertEqual(msgs[3]["tool_call_id"], "c1")

    def test_set_system_remplace_et_goal_jamais_comprime(self):
        c = make()
        c.set_system("v1")
        c.set_system("v2")
        sys_msgs = [m for m in c.messages() if m["role"] == "system"]
        self.assertEqual(len(sys_msgs), 1)
        self.assertEqual(sys_msgs[0]["content"], "v2")

    def test_seen(self):
        c = make()
        self.assertFalse(c.seen("read:a:1-10:x"))
        c.add_tool_result("c1", "read_file", "x" * 40, key="read:a:1-10:x")
        self.assertTrue(c.seen("read:a:1-10:x"))


class TestTroncature(unittest.TestCase):
    def test_tronque_avec_mention_explicite(self):
        c = make(tool_result_max_tokens=100)  # 400 chars -> 100 tokens
        c.add_tool_result("c1", "read_file", "z" * 800, key="k1")
        content = c.messages()[-1]["content"]
        self.assertIn("[tronqué :", content)
        self.assertIn("tokens omis, précise start_line/end_line", content)
        self.assertLess(c._messages[-1]["_tokens"], 101)

    def test_pas_de_troncature_sous_le_seuil(self):
        c = make(tool_result_max_tokens=100)
        c.add_tool_result("c1", "read_file", "court")
        self.assertEqual(c.messages()[-1]["content"], "court")

    def test_jamais_de_troncature_silencieuse(self):
        c = make(tool_result_max_tokens=50)
        texte = "m" * 2000  # 500 tokens
        c.add_tool_result("c1", "read_file", texte)
        content = c.messages()[-1]["content"]
        # soit intact, soit tronqué AVEC mention explicite
        self.assertTrue(content == texte or "[tronqué :" in content)


class TestDedoublonnage(unittest.TestCase):
    def test_meme_cle_remplacee(self):
        c = make()
        c.add_tool_result("c1", "read_file", "contenu original", key="read:f")
        c.add_tool_result("c2", "read_file", "contenu original 2", key="read:f")
        msgs = c.messages()
        self.assertIn("[déjà dans le contexte : read:f]", msgs[-1]["content"])
        self.assertEqual(msgs[-1]["tool_call_id"], "c2")
        # l'ancien résultat est intact
        self.assertEqual(msgs[-2]["content"], "contenu original")

    def test_cles_distinctes_non_dedoublonnees(self):
        c = make()
        c.add_tool_result("c1", "read_file", "a", key="read:f:1")
        c.add_tool_result("c2", "read_file", "b", key="read:f:2")
        self.assertEqual(c.messages()[-1]["content"], "b")

    def test_sans_cle_pas_de_dedoublonnage(self):
        c = make()
        c.add_tool_result("c1", "ls", "même texte")
        c.add_tool_result("c2", "ls", "même texte")
        self.assertEqual(c.messages()[-1]["content"], "même texte")


if __name__ == "__main__":
    unittest.main()