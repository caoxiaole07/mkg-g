import unittest

from compiler.pipeline import compile_vault
from retrieval.fusion import rrf
from retrieval.search import HybridRetriever
from tests.support import TempWorkspace


class FusionTest(unittest.TestCase):
    def test_rrf_prefers_documents_ranked_high_in_both_lists(self):
        fused = dict(
            rrf({"bm25": ["a", "b", "c"], "vector": ["b", "a", "d"]}, k=60)
        )
        self.assertGreater(fused["a"], fused["c"])
        self.assertGreater(fused["b"], fused["d"])
        self.assertAlmostEqual(fused["a"], 1 / 61 + 1 / 62, places=9)

    def test_rrf_only_counts_channels_that_hit(self):
        fused = dict(rrf({"bm25": ["only"], "vector": ["other", "only"]}, k=60))
        self.assertAlmostEqual(fused["only"], 1 / 61 + 1 / 62, places=9)


class RetrieverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = TempWorkspace()
        cls.vault = cls.ws.copy_example_vault()
        cls.index = compile_vault(str(cls.vault), cls.ws.db_path)
        cls.retriever = HybridRetriever(cls.ws.db_path)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_exact_query_hits_the_precise_document(self):
        hits = self.retriever.search("RRF 的 k 常量默认取 60", k=5)
        self.assertTrue(hits)
        self.assertEqual(hits[0].doc_path, "concepts/rrf-fusion.md")
        self.assertIn("60", hits[0].text)

    def test_semantic_query_hits_paraphrased_document(self):
        hits = self.retriever.search("怎么防止模型一本正经地胡说", k=5)
        self.assertIn("howto/citation-guardrails.md", [h.doc_path for h in hits[:3]])

    def test_aggregate_query_spans_multiple_documents(self):
        hits = self.retriever.search("多 Agent 共享知识库分几个阶段，每阶段交付什么", k=5)
        docs = [h.doc_path for h in hits]
        self.assertIn("references/multi-agent-roadmap.md", docs)
        self.assertTrue(any(d.startswith("decisions/") for d in docs))

    def test_hits_carry_resolvable_citations(self):
        hit = self.retriever.search("强制引用 原文 锚点", k=3)[0]
        self.assertRegex(hit.citation, r"^[^#]+#c\d+$")
        self.assertRegex(hit.locator, r"^[^#]+#L\d+-L\d+$")
        resolved = self.retriever.get_by_citation(hit.citation)
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.chunk_id, hit.chunk_id)
        self.assertEqual(resolved.text.strip(), hit.text.strip())

    def test_citation_unknown_returns_none(self):
        self.assertIsNone(self.retriever.get_by_citation("nope/missing.md#c9"))

    def test_results_are_deterministic_and_identical_for_two_agents(self):
        first = [h.as_dict() for h in self.retriever.search("多 Agent 记忆隔离", k=5)]
        second = [h.as_dict() for h in self.retriever.search("多 Agent 记忆隔离", k=5)]
        self.assertEqual(first, second)
        self.assertEqual(first[0]["citation"], second[0]["citation"])

    def test_graph_channel_is_optional_and_off_by_default(self):
        base = [h.chunk_id for h in self.retriever.search("OKF frontmatter 三条规则", k=5)]
        plain = [h.chunk_id for h in self.retriever.search("OKF frontmatter 三条规则", k=5, graph=False)]
        self.assertEqual(base, plain)
        expanded = self.retriever.search("OKF frontmatter 三条规则", k=5, graph=True)
        self.assertEqual(expanded[0].chunk_id, base[0])
        self.assertEqual(
            sorted(expanded[0].scores.keys()),
            sorted(self.retriever.search("OKF frontmatter 三条规则", k=5)[0].scores.keys()),
        )

    def test_scores_expose_each_channel(self):
        hit = self.retriever.search("BM25 词频打分", k=1)[0]
        self.assertIn("bm25", hit.scores)
        self.assertIn("vector", hit.scores)
        self.assertIn("rrf", hit.scores)

    def test_empty_query_returns_nothing(self):
        self.assertEqual(self.retriever.search("", k=5), [])


if __name__ == "__main__":
    unittest.main()
