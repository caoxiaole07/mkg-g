import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from interfaces.cli import main
from tests.support import QUESTIONS, REPO_ROOT, TempWorkspace


def run(argv):
    from io import StringIO
    import contextlib

    out = StringIO()
    err = StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()

    def tearDown(self):
        self.ws.cleanup()

    def test_init_creates_a_valid_okf_vault(self):
        vault = self.ws.root / "fresh"
        code, out, _ = run(["init", "--vault", str(vault), "--db", self.ws.db_path])
        self.assertEqual(code, 0, out)
        self.assertTrue((vault / "index.md").exists())
        self.assertTrue((vault / "concepts").is_dir())
        code, out, _ = run(["vault", "check", "--vault", str(vault), "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["ok"])

    def test_vault_check_reports_failure_with_exit_code_2(self):
        vault = self.ws.copy_example_vault()
        (vault / "index.md").unlink()
        code, out, _ = run(["vault", "check", "--vault", str(vault), "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])

    def test_compile_search_and_ask_pipeline(self):
        vault = self.ws.copy_example_vault()
        code, _, err = run(["compile", "--vault", str(vault), "--db", self.ws.db_path])
        self.assertEqual(code, 0, err)
        code, out, err = run(["search", "RRF 的 k 常量默认取多少", "--db", self.ws.db_path, "--json", "-k", "3"])
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["hits"][0]["doc_path"], "concepts/rrf-fusion.md")
        self.assertIn("index_fingerprint", payload)
        self.assertNotIn("index is empty", err)

        code, out, _ = run(["ask", "RRF 的 k 常量默认取多少", "--db", self.ws.db_path, "--json"])
        answer = json.loads(out)["answer"]
        self.assertTrue(answer["supported"])
        self.assertTrue(answer["citations"])

    def test_compile_returns_nonzero_for_invalid_vault(self):
        vault = self.ws.copy_example_vault()
        doc = vault / "concepts" / "rrf-fusion.md"
        doc.write_text(doc.read_text(encoding="utf-8").replace("type: reference", "type: blog"), encoding="utf-8")
        code, out, _ = run(["compile", "--vault", str(vault), "--db", self.ws.db_path, "--json"])
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["ok"])

    def test_show_resolves_a_citation_to_source_lines(self):
        vault = self.ws.copy_example_vault()
        run(["compile", "--vault", str(vault), "--db", self.ws.db_path])
        _, out, _ = run(["search", "强制引用", "--db", self.ws.db_path, "--json", "-k", "1"])
        citation = json.loads(out)["hits"][0]["citation"]
        code, out, _ = run(["show", citation, "--db", self.ws.db_path, "--vault", str(vault), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["citation"], citation)
        self.assertTrue(payload["lines"])
        self.assertIn("引用", payload["text"])

    def test_show_rejects_unknown_citation(self):
        code, _, err = run(["show", "missing.md#c1", "--db", self.ws.db_path])
        self.assertEqual(code, 2)
        self.assertIn("not found", err.lower())

    def test_memory_write_and_list_through_cli(self):
        code, out, _ = run(
            [
                "memory", "write",
                "--db", self.ws.db_path,
                "--root", str(self.ws.root / "memories"),
                "--agent", "agent-a",
                "--kind", "skill",
                "--title", "RRF 调参",
                "--content", "k 取 60，先融合后重排。",
                "--scope", "shared",
                "--confidence", "0.9",
                "--json",
            ]
        )
        self.assertEqual(code, 0, out)
        memory_id = json.loads(out)["id"]
        code, out, _ = run(
            ["memory", "list", "--db", self.ws.db_path, "--root", str(self.ws.root / "memories"),
             "--agent", "agent-b", "--json"]
        )
        self.assertEqual(code, 0)
        self.assertIn(memory_id, [r["id"] for r in json.loads(out)["memories"]])

    def test_handoff_create_and_accept_through_cli(self):
        code, out, _ = run(
            ["handoff", "create", "--db", self.ws.db_path, "--root", str(self.ws.root / "handoffs"),
             "--from", "agent-a", "--to", "agent-b", "--task", "记忆层",
             "--summary", "已完成一半", "--json"]
        )
        self.assertEqual(code, 0, out)
        handoff_id = json.loads(out)["id"]
        code, out, _ = run(
            ["handoff", "accept", "--db", self.ws.db_path, "--root", str(self.ws.root / "handoffs"),
             "--id", handoff_id, "--agent", "agent-b", "--json"]
        )
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["status"], "accepted")

    def test_eval_prints_metrics_and_writes_baseline(self):
        vault = self.ws.copy_example_vault()
        run(["compile", "--vault", str(vault), "--db", self.ws.db_path])
        baseline = self.ws.root / "baseline.json"
        code, out, _ = run(
            ["eval", "--db", self.ws.db_path, "--questions", str(QUESTIONS),
             "--write-baseline", str(baseline), "--json"]
        )
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        self.assertGreaterEqual(payload["metrics"]["recall_at_k"], 0.9)
        self.assertTrue(baseline.exists())
        self.assertEqual(json.loads(baseline.read_text(encoding="utf-8"))["metrics"]["mrr"],
                         payload["metrics"]["mrr"])

    def test_init_can_copy_the_sample_vault(self):
        vault = self.ws.root / "sampled"
        code, out, _ = run(["init", "--vault", str(vault), "--db", self.ws.db_path,
                            "--with-samples", "--json"])
        self.assertEqual(code, 0, out)
        payload = json.loads(out)
        self.assertEqual(payload["samples"], 9)
        self.assertTrue((vault / "concepts" / "rrf-fusion.md").exists())
        code, out, _ = run(["vault", "check", "--vault", str(vault), "--json"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["documents"], 10)  # 9 samples + starter doc

    def test_init_with_samples_skips_generated_wiki_pages(self):
        from unittest import mock

        sample = self.ws.root / "sample"
        (sample / "concepts").mkdir(parents=True)
        (sample / "concepts" / "a.md").write_text(
            "---\nid: a\ntype: concept\ntitle: A\n---\n\n# A\n\n正文一段。\n", encoding="utf-8"
        )
        (sample / "_wiki").mkdir()
        (sample / "_wiki" / "generated.md").write_text("# generated\n", encoding="utf-8")
        vault = self.ws.root / "from-sample"
        with mock.patch("interfaces.cli.SAMPLE_VAULT", sample):
            code, out, _ = run(["init", "--vault", str(vault), "--with-samples", "--json"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["samples"], 1)
        self.assertFalse((vault / "_wiki").exists())

    def test_serve_parser_defaults_to_localhost(self):
        from interfaces.cli import build_parser

        args = build_parser().parse_args(["serve", "--db", self.ws.db_path])
        self.assertEqual(args.host, "127.0.0.1")
        self.assertEqual(args.port, 8000)
        args = build_parser().parse_args(["serve", "--db", self.ws.db_path, "--host", "0.0.0.0",
                                          "--port", "9100"])
        self.assertEqual(args.host, "0.0.0.0")
        self.assertEqual(args.port, 9100)

    def test_usage_error_returns_2(self):
        code, _, err = run(["search", "--db", self.ws.db_path])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
