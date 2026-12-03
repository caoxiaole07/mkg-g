import unittest

from mkg.chunking import chunk_document
from mkg.vault import Document


class ChunkingTest(unittest.TestCase):
    def _doc(self, body: str) -> Document:
        return Document(path="concepts/rag.md", type="concept", title="RAG",
                        tags=["rag"], summary="", body=body)

    def test_anchors_are_stable_and_citable(self):
        doc = self._doc("## 混合检索\n\nBM25 与向量融合。\n\n## 重排\n\ncross-encoder 精排。")
        chunks = chunk_document(doc)
        self.assertEqual([c.anchor for c in chunks], ["混合检索", "重排"])
        self.assertEqual(chunks[0].citation, "concepts/rag.md#混合检索")

    def test_long_section_is_split_with_overlap(self):
        body = "## 长文\n\n" + ("知识库内容。" * 400)
        chunks = chunk_document(self._doc(body), max_chars=120, overlap=20)
        self.assertGreater(len(chunks), 1)
        self.assertEqual(chunks[0].anchor, "长文")
        self.assertEqual(chunks[1].anchor, "长文-1")
        self.assertTrue(all(len(c.text) <= 140 for c in chunks))


if __name__ == "__main__":
    unittest.main()