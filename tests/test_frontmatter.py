import unittest

from mkg import frontmatter


class FrontmatterTest(unittest.TestCase):
    def test_parse_scalars_and_inline_list(self):
        text = '---\ntype: concept\ntitle: "RAG 指南"\ntags: [rag, retrieval]\nconfidence: 0.9\ndraft: false\n---\n# Body\n'
        meta, body = frontmatter.parse(text)
        self.assertEqual(meta["type"], "concept")
        self.assertEqual(meta["title"], "RAG 指南")
        self.assertEqual(meta["tags"], ["rag", "retrieval"])
        self.assertEqual(meta["confidence"], 0.9)
        self.assertFalse(meta["draft"])
        self.assertIn("# Body", body)

    def test_parse_block_list(self):
        text = "---\ntype: concept\ntags:\n  - rag\n  - memory\n---\nbody"
        meta, _ = frontmatter.parse(text)
        self.assertEqual(meta["tags"], ["rag", "memory"])

    def test_roundtrip_dump(self):
        meta = {"type": "howto", "title": "启动", "tags": ["cli", "local"]}
        text = frontmatter.dump(meta) + "\n# 启动\n"
        parsed, body = frontmatter.parse(text)
        self.assertEqual(parsed["tags"], ["cli", "local"])
        self.assertIn("# 启动", body)

    def test_no_frontmatter(self):
        meta, body = frontmatter.parse("# just markdown")
        self.assertEqual(meta, {})
        self.assertEqual(body, "# just markdown")

    def test_unterminated(self):
        with self.assertRaises(frontmatter.FrontmatterError):
            frontmatter.parse("---\ntype: concept\nno end")


if __name__ == "__main__":
    unittest.main()