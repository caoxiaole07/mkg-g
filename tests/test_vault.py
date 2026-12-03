import unittest
from pathlib import Path

from tests.support import TempWorkspace
from vault.frontmatter import dumps, parse_document
from vault.okf import OKF_TYPES, Vault


class FrontmatterTest(unittest.TestCase):
    def test_parses_scalars_lists_and_block_lists(self):
        text = (
            "---\n"
            "id: demo\n"
            "type: concept\n"
            "title: \"带: 冒号的标题\"\n"
            "confidence: 0.8\n"
            "tags: [a, b, 中文]\n"
            "links:\n"
            "  - one\n"
            "  - two\n"
            "---\n"
            "\n"
            "# 正文\n"
        )
        meta, body, body_line = parse_document(text)
        self.assertEqual(meta["id"], "demo")
        self.assertEqual(meta["title"], "带: 冒号的标题")
        self.assertAlmostEqual(meta["confidence"], 0.8)
        self.assertEqual(meta["tags"], ["a", "b", "中文"])
        self.assertEqual(meta["links"], ["one", "two"])
        self.assertTrue(body.startswith("# 正文"))
        self.assertEqual(body_line, 11)

    def test_document_without_frontmatter_returns_empty_meta(self):
        meta, body, _ = parse_document("# just body\n")
        self.assertEqual(meta, {})
        self.assertEqual(body, "# just body\n")

    def test_dumps_round_trips_lists(self):
        rendered = dumps({"id": "x", "tags": ["a", "b"], "confidence": 0.5})
        meta, _, _ = parse_document("---\n" + rendered + "---\nbody\n")
        self.assertEqual(meta["id"], "x")
        self.assertEqual(meta["tags"], ["a", "b"])


class VaultCheckTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()

    def tearDown(self):
        self.ws.cleanup()

    def test_example_vault_is_valid(self):
        report = Vault(self.ws.copy_example_vault()).check()
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.documents, 9)
        self.assertEqual(report.types["concept"], 3)

    def test_missing_index_is_an_error(self):
        vault = self.ws.copy_example_vault()
        (vault / "index.md").unlink()
        report = Vault(vault).check()
        self.assertFalse(report.ok)
        self.assertTrue(any("index.md" in e for e in report.errors))

    def test_invalid_type_and_missing_title_are_errors(self):
        vault = self.ws.copy_example_vault()
        self.ws.write_doc(vault, "concepts/broken.md", "---\nid: broken\ntype: blog\n---\nbody\n")
        report = Vault(vault).check()
        self.assertFalse(report.ok)
        joined = " ".join(report.errors)
        self.assertIn("type", joined)
        self.assertIn("title", joined)

    def test_duplicate_ids_are_errors(self):
        vault = self.ws.copy_example_vault()
        self.ws.write_doc(
            vault,
            "concepts/dup.md",
            "---\nid: okf-format\ntype: concept\ntitle: 重复\n---\nbody\n",
        )
        report = Vault(vault).check()
        self.assertFalse(report.ok)
        self.assertIn("duplicate", " ".join(report.errors).lower())

    def test_document_without_frontmatter_is_an_error(self):
        vault = self.ws.copy_example_vault()
        self.ws.write_doc(vault, "concepts/plain.md", "# no frontmatter\n")
        report = Vault(vault).check()
        self.assertFalse(report.ok)

    def test_types_enum_is_stable(self):
        self.assertEqual(OKF_TYPES, ("concept", "howto", "reference", "decision", "metric"))


class VaultIndexTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()

    def tearDown(self):
        self.ws.cleanup()

    def test_write_index_lists_every_document_by_type(self):
        vault = self.ws.copy_example_vault()
        (vault / "index.md").unlink()
        path = Vault(vault).write_index()
        text = Path(path).read_text(encoding="utf-8")
        for rel in (
            "concepts/okf-format.md",
            "howto/citation-guardrails.md",
            "decisions/agent-memory-model.md",
            "metrics/retrieval-baseline.md",
            "references/handoff-record.md",
        ):
            self.assertIn(rel, text)
        for type_name in OKF_TYPES:
            self.assertIn("## " + type_name, text)

    def test_write_index_is_idempotent(self):
        vault = self.ws.copy_example_vault()
        v = Vault(vault)
        first = Path(v.write_index()).read_text(encoding="utf-8")
        second = Path(v.write_index()).read_text(encoding="utf-8")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
