import unittest
from pathlib import Path

from compiler.chunker import chunk_document
from compiler.embedder import EMBEDDER_VERSION, HashingEmbedder
from compiler.pipeline import compile_vault
from compiler.tokenizer import tokenize
from tests.support import TempWorkspace, read_lines
from vault.okf import Vault


class TokenizerTest(unittest.TestCase):
    def test_keeps_ascii_terms_and_splits_cjk(self):
        tokens = tokenize("RRF 的 k 常量默认取 60，Recall@5 生效")
        self.assertIn("rrf", tokens)
        self.assertIn("60", tokens)
        self.assertIn("recall@5", tokens)
        self.assertIn("常量", tokens)
        self.assertNotIn("的", tokens)


class ChunkerTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()

    def tearDown(self):
        self.ws.cleanup()

    def test_chunks_map_back_to_real_lines_and_keep_headings(self):
        vault = self.ws.copy_example_vault()
        docs = Vault(vault).load()
        doc = [d for d in docs if d.path == "concepts/rrf-fusion.md"][0]
        chunks = chunk_document(doc, max_chars=400, overlap_paragraphs=1)
        self.assertGreater(len(chunks), 1)
        lines = read_lines(vault / doc.path)
        for chunk in chunks:
            self.assertTrue(chunk.heading.startswith("RRF"))
            self.assertLessEqual(chunk.start_line, chunk.end_line)
            window = "\n".join(lines[chunk.start_line - 1 : chunk.end_line])
            for raw in chunk.text.splitlines():
                self.assertIn(raw.strip(), window.replace("\r", ""))
            self.assertTrue(chunk.anchor.startswith("c"))

    def test_chunk_ids_are_unique_and_ordered(self):
        vault = self.ws.copy_example_vault()
        doc = [d for d in Vault(vault).load() if d.path == "concepts/rrf-fusion.md"][0]
        chunks = chunk_document(doc, max_chars=400)
        self.assertEqual([c.ordinal for c in chunks], list(range(1, len(chunks) + 1)))
        self.assertEqual(len({c.id for c in chunks}), len(chunks))

    def test_fenced_code_headings_do_not_split_chunks(self):
        vault = self.ws.copy_example_vault()
        content = """---
id: fenced-code
type: howto
title: 围栏代码块
summary: 验证代码块里的井号不会被当成标题。
tags: [code]
updated: 2026-12-03
---

# 安装

```bash
# install deps
pip install example
```

装完之后继续阅读下面的说明文字，这一整段应该和标题保持同一个 chunk。
"""
        self.ws.write_doc(vault, "howto/fenced-code.md", content)
        doc = [d for d in Vault(vault).load() if d.path == "howto/fenced-code.md"][0]
        chunks = chunk_document(doc)
        headings = [chunk.heading for chunk in chunks]
        self.assertTrue(all(heading == "安装" for heading in headings), headings)
        self.assertTrue(any("# install deps" in chunk.text for chunk in chunks))
        self.assertTrue(any("pip install example" in chunk.text for chunk in chunks))


class EmbedderTest(unittest.TestCase):
    def test_embeddings_are_deterministic_and_normalised(self):
        e = HashingEmbedder()
        a = e.embed("如何避免模型编造答案")
        b = e.embed("如何避免模型编造答案")
        self.assertEqual(a, b)
        norm = sum(x * x for x in a) ** 0.5
        self.assertAlmostEqual(norm, 1.0, places=6)
        self.assertEqual(len(a), e.dim)
        self.assertTrue(EMBEDDER_VERSION)

    def test_synonym_expansion_links_paraphrases(self):
        e = HashingEmbedder()
        query = e.embed("怎么避免大模型一本正经地胡说")
        target = e.embed("生成时强制引用，避免幻觉")
        other = e.embed("BM25 词频逆文档频率打分")
        dot = lambda x, y: sum(i * j for i, j in zip(x, y))
        self.assertGreater(dot(query, target), dot(query, other))

    def test_similar_text_is_closer(self):
        e = HashingEmbedder()
        base = e.embed("混合检索用 RRF 融合 BM25 与向量")
        near = e.embed("BM25 和向量通道用 RRF 做融合")
        far = e.embed("交接记录包含 from 与 to 字段")
        dot = lambda x, y: sum(i * j for i, j in zip(x, y))
        self.assertGreater(dot(base, near), dot(base, far))


class CompileTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()

    def tearDown(self):
        self.ws.cleanup()

    def test_compile_creates_index_with_expected_shape(self):
        result = compile_vault(str(self.ws.copy_example_vault()), self.ws.db_path)
        self.assertEqual(result.documents, 9)
        self.assertGreater(result.chunks, 9)
        self.assertEqual(result.dim, 512)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.fingerprint), 64)

    def test_compile_is_stable_and_fingerprint_tracks_content(self):
        vault = self.ws.copy_example_vault()
        first = compile_vault(str(vault), self.ws.db_path)
        second = compile_vault(str(vault), self.ws.db_path)
        self.assertEqual(first.fingerprint, second.fingerprint)
        self.assertEqual(first.chunks, second.chunks)

        target = vault / "concepts" / "rrf-fusion.md"
        target.write_text(target.read_text(encoding="utf-8") + "\n补充一段新内容。\n", encoding="utf-8")
        third = compile_vault(str(vault), self.ws.db_path)
        self.assertNotEqual(first.fingerprint, third.fingerprint)

    def test_recompile_drops_stale_chunks(self):
        import sqlite3

        vault = self.ws.copy_example_vault()
        compile_vault(str(vault), self.ws.db_path)
        (vault / "concepts" / "rrf-fusion.md").unlink()
        result = compile_vault(str(vault), self.ws.db_path)
        self.assertEqual(result.documents, 8)
        conn = sqlite3.connect(self.ws.db_path)
        try:
            stale = conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE doc_path = ?", ("concepts/rrf-fusion.md",)
            ).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(stale, 0)

    def test_compile_reports_validation_errors_without_crashing(self):
        vault = self.ws.copy_example_vault()
        (vault / "index.md").unlink()
        result = compile_vault(str(vault), self.ws.db_path)
        self.assertFalse(result.ok)
        self.assertTrue(any("index.md" in e for e in result.errors))


if __name__ == "__main__":
    unittest.main()


class WikiEmitTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()

    def tearDown(self):
        self.ws.cleanup()

    def test_compile_emits_interlinked_wiki(self):
        vault = self.ws.copy_example_vault()
        wiki_root = self.ws.root / "wiki"
        result = compile_vault(str(vault), self.ws.db_path, wiki_root=str(wiki_root))
        self.assertIsNotNone(result.wiki)
        self.assertGreaterEqual(result.wiki.concepts, 5)
        index_text = (wiki_root / "index.md").read_text(encoding="utf-8")
        self.assertIn("concepts/", index_text)
        self.assertIn("docs/", index_text)

        concept_pages = list((wiki_root / "concepts").glob("*.md"))
        self.assertTrue(concept_pages)
        self.assertIn("../docs/", concept_pages[0].read_text(encoding="utf-8"))

        doc_pages = list((wiki_root / "docs").glob("*.md"))
        self.assertEqual(len(doc_pages), 9)
        rrf_page = [page for page in doc_pages if "rrf" in page.name][0]
        text = rrf_page.read_text(encoding="utf-8")
        self.assertIn("concepts/rrf-fusion.md", text)
        self.assertIn("#c1", text)
        self.assertIn("相关文档", text)

    def test_wiki_rebuild_is_deterministic_and_does_not_leak_into_vault(self):
        vault = self.ws.copy_example_vault()
        wiki_root = self.ws.root / "wiki"
        compile_vault(str(vault), self.ws.db_path, wiki_root=str(wiki_root))
        first = (wiki_root / "index.md").read_text(encoding="utf-8")
        compile_vault(str(vault), self.ws.db_path, wiki_root=str(wiki_root))
        second = (wiki_root / "index.md").read_text(encoding="utf-8")
        self.assertEqual(first, second)
        report = Vault(vault).check()
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.documents, 9)

    def test_wiki_can_be_disabled(self):
        vault = self.ws.copy_example_vault()
        result = compile_vault(str(vault), self.ws.db_path, wiki_root=str(self.ws.root / "wiki"), emit_wiki=False)
        self.assertIsNone(result.wiki)
        self.assertFalse((self.ws.root / "wiki").exists())
