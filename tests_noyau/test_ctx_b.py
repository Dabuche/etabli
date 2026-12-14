"""Tests hm/context.py (B) : stats, seuil, compression (conservation, paires,
idempotence, message explicatif, focus)."""
import unittest

from noyau.context import ContextManager


def make(n_ctx=8192, **kw):
    return ContextManager(n_ctx, lambda s: len(s) // 4, **kw)


def rempli(n_tours=8, n_ctx=8192, **kw):
    """Contexte saturé : goal + décisions + n_tours tours assistant/outils."""
    c = make(n_ctx, **kw)
    c.set_system("sys")
    c.set_goal("objectif final")
    c.note_decision("décision A")
    for i in range(n_tours):
        c.add_user(f"question {i} " + "x" * 40)
        c.add_assistant("je lis", tool_calls=[
            {"id": f"c{i}", "name": "read_file", "arguments": {}}])
        c.add_tool_result(f"c{i}", "read_file", "r" * 800, key=f"read:f{i}")
    return c


class TestStats(unittest.TestCase):
    def test_somme_coherente(self):
        c = rempli()
        s = c.stats()
        sys_tokens = sum(m["_tokens"] for m in c._messages
                         if m["_meta"]["type"] == "system")
        self.assertEqual(s["prompt_tokens"],
                         s["history_tokens"] + s["tool_tokens"] + sys_tokens)
        self.assertEqual(set(s), {"n_ctx", "prompt_tokens", "history_tokens",
                                  "tool_tokens", "file_tokens", "reserve",
                                  "safety", "free", "used_pct",
                                  "compressions"})

    def test_read_file_compte_comme_file(self):
        c = make()
        c.add_tool_result("c1", "read_file", "abc", key="k")
        c.add_tool_result("c2", "ls", "abc")
        s = c.stats()
        self.assertEqual(s["file_tokens"], 0)  # 'abc' // 4 == 0 tokens
        c2 = make()
        c2.add_tool_result("c1", "read_file", "r" * 400, key="k")
        self.assertEqual(c2.stats()["file_tokens"], c2.stats()["tool_tokens"])


class TestSeuil(unittest.TestCase):
    def test_formule_seuil(self):
        # seuil = (n_ctx * (1 - safety)) * 0.85 ; ici 1000*0.9*0.85 = 765
        c = make(1000, reserve_response=10)
        self.assertFalse(c.needs_compression())   # 0 + 10 <= 765
        c.add_user("t" * 4000)                    # 1000 tokens
        self.assertTrue(c.needs_compression())    # 1000 + 10 > 765
        # avec la reserve par défaut (2048), un petit ctx déclenche toujours
        c2 = make(100)
        self.assertTrue(c2.needs_compression())


class TestCompression(unittest.TestCase):
    def test_conserve_goal_decisions_derniers_tours(self):
        c = rempli(n_tours=10, keep_last_turns=2)
        c.note_decision("décision B")
        texte = c.compress(focus="se concentrer sur les tests")
        contenus = [m.get("content") or "" for m in c.messages()]
        joined = "\n".join(contenus)
        self.assertIn("objectif final", joined)
        self.assertIn("décision A", joined)
        self.assertIn("décision B", joined)
        self.assertIn("se concentrer sur les tests", joined)
        # les 2 derniers tours (user+assistant+tool) sont entiers
        self.assertIn("question 9 " + "x" * 40, contenus)
        self.assertIn("r" * 800, contenus)
        # message explicatif présent et retourné
        self.assertTrue(texte.startswith("[Contexte compressé"))
        self.assertIn(texte, contenus)
        self.assertEqual(c.stats()["compressions"], 1)

    def test_integrite_paires_tool_call_resultat(self):
        c = rempli(n_tours=10, keep_last_turns=2)
        c.compress()
        ids_calls, ids_results = [], []
        for m in c.messages():
            if m["role"] == "assistant" and m.get("tool_calls"):
                ids_calls += [tc["id"] for tc in m["tool_calls"]]
            if m["role"] == "tool":
                ids_results.append(m["tool_call_id"])
        # chaque résultat a son appel ; tout appel vieux a un stub ou résultat
        for rid in ids_results:
            self.assertIn(rid, ids_calls)
        for cid in ids_calls:
            self.assertIn(cid, ids_results)

    def test_idempotente(self):
        c = rempli(n_tours=10)
        c.compress()
        apres1 = c.messages()
        texte = c.compress()
        apres2 = c.messages()
        # un deuxième compress() ne casse rien : messages stables ou
        # seulement enrichis d'un nouveau message explicatif
        self.assertEqual(len(apres2), len(apres1) + 1)
        self.assertEqual(apres2[:-1], apres1)
        self.assertTrue(texte.startswith("[Contexte compressé"))
        self.assertEqual(c.stats()["compressions"], 2)

    def test_stubs_pour_anciens_outils(self):
        c = rempli(n_tours=10, keep_last_turns=2)
        c.compress()
        stubs = [m for m in c.messages()
                 if m["role"] == "tool" and "ancien résultat retiré"
                 in m["content"]]
        self.assertGreaterEqual(len(stubs), 1)

    def test_jamais_troncature_silencieuse_apres_compression(self):
        c = rempli(n_tours=12, tool_result_max_tokens=50)
        c.compress()
        for m in c.messages():
            content = m.get("content") or ""
            # tout contenu long est marqué explicitement (troncature à
            # l'ajout, stub de compression ou journal) ; jamais de troncature
            # silencieuse
            if len(content) > 200:
                self.assertTrue("[tronqué :" in content
                                or "ancien résultat retiré" in content
                                or "Journal compact" in content)


if __name__ == "__main__":
    unittest.main()