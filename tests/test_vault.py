import unittest

from mkg.vault import Vault
from tests.helpers import temp_kb, write_doc


class VaultTest(unittest.TestCase):
    def test_load_and_validate(self):
        with temp_kb() as config:
            write_doc(config, "concepts/rag.md", "RAG", "concept", ["rag"], "RAG 正文。")
            (config.vault / "index.md").write_text(
                "---\ntype: reference\ntitle: Index\n---\n# Index\n\n- [RAG](concepts/rag.md)\n",
                encoding="utf-8")
            vault = Vault(config.vault)
            docs = vault.load_documents()
            self.assertEqual(len(docs), 1)
            self.assertEqual(docs[0].type, "concept")
            result = vault.validate()
            self.assertTrue(result.ok, result.errors)

    def test_invalid_type_and_missing_index(self):
        with temp_kb() as config:
            (config.vault / "index.md").unlink()
            write_doc(config, "concepts/bad.md", "Bad", "unknown", [], "x")
            result = Vault(config.vault).validate()
            self.assertFalse(result.ok)
            self.assertTrue(any("index.md" in e for e in result.errors))
            self.assertTrue(any("invalid type" in e for e in result.errors))


if __name__ == "__main__":
    unittest.main()