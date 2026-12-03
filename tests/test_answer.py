import unittest

from compiler.pipeline import compile_vault
from retrieval.answer import answer, verify_faithfulness
from retrieval.search import HybridRetriever
from tests.support import TempWorkspace


class AnswerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = TempWorkspace()
        cls.vault = cls.ws.copy_example_vault()
        compile_vault(str(cls.vault), cls.ws.db_path)
        cls.retriever = HybridRetriever(cls.ws.db_path)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_answer_is_supported_and_every_sentence_is_cited(self):
        result = answer("RRF 的 k 常量默认取多少", self.retriever)
        self.assertTrue(result.supported)
        self.assertTrue(result.sentences)
        for sentence in result.sentences:
            self.assertTrue(sentence.citations, sentence.text)
        self.assertIn("#c", result.text)

    def test_answer_text_contains_verbatim_quotes_from_sources(self):
        result = answer("强制引用 原文 锚点", self.retriever)
        self.assertTrue(result.supported)
        for sentence in result.sentences:
            hit = self.retriever.get_by_citation(sentence.citations[0])
            self.assertIn(sentence.text, hit.text)

    def test_faithfulness_is_one_for_generated_answers(self):
        result = answer("怎么避免模型编造答案", self.retriever)
        report = verify_faithfulness(result, self.retriever)
        self.assertEqual(report["sentences"], len(result.sentences))
        self.assertEqual(report["ungrounded"], 0)
        self.assertAlmostEqual(report["faithfulness"], 1.0)

    def test_tampered_answer_is_flagged(self):
        result = answer("RRF 的 k 常量默认取多少", self.retriever)
        result.sentences[0].text = result.sentences[0].text + " 该说法已被彻底推翻并由 999 取代。"
        report = verify_faithfulness(result, self.retriever)
        self.assertGreater(report["ungrounded"], 0)
        self.assertLess(report["faithfulness"], 1.0)

    def test_unrelated_question_refuses_instead_of_inventing(self):
        result = answer("如何修理一台柴油拖拉机", self.retriever)
        self.assertFalse(result.supported)
        self.assertEqual(result.sentences, [])
        self.assertIn("没有足够依据", result.text)

    def test_bridging_bigram_does_not_produce_a_false_answer(self):
        result = answer("宇宙的年龄是多少", self.retriever)
        self.assertFalse(result.supported)
        self.assertEqual(result.citations, [])
        self.assertIn("没有足够依据", result.text)

    def test_generic_terms_only_refuses(self):
        result = answer("N 等于多少", self.retriever)
        self.assertFalse(result.supported)
        self.assertEqual(result.citations, [])
        self.assertIn("没有足够依据", result.text)

    def test_answer_reports_citations(self):
        result = answer("handoff 记录有哪些字段", self.retriever)
        self.assertTrue(result.citations)
        self.assertTrue(all("#" in c for c in result.citations))


if __name__ == "__main__":
    unittest.main()
