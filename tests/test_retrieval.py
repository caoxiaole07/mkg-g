import unittest

from mkg.answer import build_answer
from mkg.retrieval import HybridRetriever
from mkg.store import SQLiteStore
from tests.helpers import compile_kb, temp_kb, write_doc


class RetrievalTest(unittest.TestCase):
    def _build(self, config):
        write_doc(config, "concepts/rag.md", "混合检索", "concept", ["rag", "retrieval"],
                  "## 双通道\n\nBM25 负责精确关键词命中，向量负责语义相近；RRF 融合后再重排。")
        write_doc(config, "reference/errors.md", "错误码参考", "reference", ["errors"],
                  "## 连接错误\n\n错误码 ERR_CONN_REFUSED 表示连接被拒绝，请检查防火墙策略。")
        write_doc(config, "decisions/stack.md", "技术栈决策", "decision", ["stack"],
                  "## 语言\n\n本期采用轻量 Python 实现，本地优先，SQLite 存储索引。")
        compile_kb(config)

    def test_exact_and_semantic_queries_are_cited(self):
        with temp_kb() as config:
            self._build(config)
            with SQLiteStore(config.db) as store:
                retriever = HybridRetriever(store)
                exact = retriever.search("ERR_CONN_REFUSED", k=3)
                semantic = retriever.search("关键词精确命中用什么", k=3)
            self.assertTrue(exact)
            self.assertEqual(exact[0].doc_path, "reference/errors.md")
            self.assertIn("#", exact[0].citation)
            self.assertTrue(semantic)
            self.assertEqual(semantic[0].doc_path, "concepts/rag.md")

    def test_answer_has_mandatory_citations(self):
        with temp_kb() as config:
            self._build(config)
            with SQLiteStore(config.db) as store:
                results = HybridRetriever(store).search("SQLite 存储", k=2)
            answer = build_answer("索引存在哪里", results)
            self.assertTrue(answer["citations"])
            self.assertTrue(all("#" in c for c in answer["citations"]))
            self.assertIn("decisions/stack.md", answer["answer"])

    def test_empty_index(self):
        with temp_kb() as config:
            compile_kb(config)
            with SQLiteStore(config.db) as store:
                self.assertEqual(HybridRetriever(store).search("anything"), [])


if __name__ == "__main__":
    unittest.main()