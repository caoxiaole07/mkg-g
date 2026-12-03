import json
import tempfile
import unittest
from pathlib import Path

from compiler.pipeline import compile_vault
from retrieval.evaluate import evaluate, load_questions
from retrieval.search import HybridRetriever
from tests.support import QUESTIONS, TempWorkspace


class EvaluateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = TempWorkspace()
        cls.vault = cls.ws.copy_example_vault()
        compile_vault(str(cls.vault), cls.ws.db_path)
        cls.retriever = HybridRetriever(cls.ws.db_path)
        cls.questions = load_questions(str(QUESTIONS))
        cls.report = evaluate(cls.retriever, cls.questions, k=5)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_every_question_type_is_present(self):
        types = {q["type"] for q in self.questions}
        self.assertEqual(types, {"exact", "semantic", "aggregate", "negative"})

    def test_fixed_set_met_its_baseline(self):
        metrics = self.report["metrics"]
        self.assertGreaterEqual(metrics["recall_at_k"], 0.9)
        self.assertGreaterEqual(metrics["mrr"], 0.85)
        self.assertAlmostEqual(metrics["faithfulness"], 1.0)
        self.assertEqual(metrics["hit_rate"], 1.0)

    def test_every_question_is_answered_with_citations(self):
        for row in self.report["per_question"]:
            if row["type"] == "negative":
                self.assertTrue(row["refused"], row)
                self.assertFalse(row["citations"], row)
                continue
            self.assertTrue(row["hit"], row)
            self.assertGreater(row["recall"], 0.0, row)
            self.assertTrue(row["citations"], row)
            self.assertAlmostEqual(row["faithfulness"], 1.0, places=6, msg=str(row))

    def test_negative_questions_are_all_refused(self):
        self.assertGreaterEqual(self.report["negative_questions"], 3)
        self.assertAlmostEqual(self.report["metrics"]["refusal_rate"], 1.0)

    def test_report_is_json_serialisable(self):
        payload = json.dumps(self.report, ensure_ascii=False)
        self.assertIn("recall_at_k", payload)
        self.assertIn("per_question", payload)

    def test_load_questions_rejects_broken_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "q.jsonl"
            path.write_text('{"id": "x"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_questions(str(path))


if __name__ == "__main__":
    unittest.main()
