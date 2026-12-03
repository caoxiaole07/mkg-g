import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from mkg.cli import main


def run_cli(*argv: str) -> tuple[int, str]:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(list(argv))
    return code, buffer.getvalue()


class CliTest(unittest.TestCase):
    def test_init_compile_search_ask(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _ = run_cli("init", "--root", tmp, "--with-samples")
            self.assertEqual(code, 0)
            code, _ = run_cli("validate", "--root", tmp)
            self.assertEqual(code, 0)
            code, out = run_cli("compile", "--root", tmp)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["documents"], 4)

            code, out = run_cli("search", "--root", tmp, "BM25 精确命中", "-k", "3")
            self.assertEqual(code, 0)
            results = json.loads(out)
            self.assertTrue(results)
            self.assertIn("#", results[0]["citation"])

            code, out = run_cli("ask", "--root", tmp, "混合检索怎么做", "--json")
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertTrue(payload["citations"])

    def test_memory_and_handoff_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_cli("init", "--root", tmp)
            run_cli("compile", "--root", tmp)
            code, out = run_cli("memory", "add", "--root", tmp, "--kind", "skill",
                                "--scope", "team", "--agent", "agent-a",
                                "--content", "先看日志再改代码")
            self.assertEqual(code, 0)
            memory = json.loads(out)

            code, out = run_cli("handoff", "create", "--root", tmp,
                                "--from-agent", "agent-a", "--to-agent", "agent-b",
                                "--task", "接手任务", "--memory", memory["id"])
            self.assertEqual(code, 0)
            handoff = json.loads(out)
            self.assertEqual(handoff["to_agent"], "agent-b")

            code, out = run_cli("handoff", "resume", "--root", tmp, "--agent", "agent-b")
            self.assertEqual(code, 0)
            resumed = json.loads(out)
            self.assertEqual(resumed["status"], "acknowledged")

    def test_ask_requires_compile(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_cli("init", "--root", tmp)
            buffer = io.StringIO()
            with self.assertRaises(SystemExit), redirect_stderr(buffer):
                main(["ask", "--root", tmp, "x"])
            self.assertIn("compile", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()