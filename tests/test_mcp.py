import json
import subprocess
import sys
import unittest

from compiler.pipeline import compile_vault
from interfaces.mcp_server import TOOLS, handle_request
from tests.support import REPO_ROOT, TempWorkspace


class McpProtocolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = TempWorkspace()
        cls.vault = cls.ws.copy_example_vault()
        compile_vault(str(cls.vault), cls.ws.db_path)
        cls.ctx = {
            "db": cls.ws.db_path,
            "vault": str(cls.vault),
            "memory_root": str(cls.ws.root / "memories"),
            "handoff_root": str(cls.ws.root / "handoffs"),
            "agent": "agent-a",
        }

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_initialize_advertises_tools_capability(self):
        resp = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, self.ctx)
        self.assertEqual(resp["id"], 1)
        self.assertIn("tools", resp["result"]["capabilities"])
        self.assertTrue(resp["result"]["serverInfo"]["name"])

    def test_tools_list_covers_knowledge_memory_and_handoff(self):
        resp = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, self.ctx)
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(names, {t["name"] for t in TOOLS})
        for expected in ("kb_search", "kb_answer", "memory_write", "memory_list", "handoff_create", "vault_check"):
            self.assertIn(expected, names)

    def test_kb_search_tool_returns_hits_with_citations(self):
        resp = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "kb_search", "arguments": {"query": "RRF k 取值", "k": 3}},
            },
            self.ctx,
        )
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["hits"][0]["doc_path"], "concepts/rrf-fusion.md")
        self.assertIn("#c", payload["hits"][0]["citation"])

    def test_memory_write_then_list_as_other_agent(self):
        resp = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "memory_write",
                    "arguments": {
                        "kind": "skill",
                        "title": "MCP 写回经验",
                        "content": "通过 MCP 写入的共享技能。",
                        "scope": "shared",
                        "confidence": 0.8,
                    },
                },
            },
            self.ctx,
        )
        written = json.loads(resp["result"]["content"][0]["text"])
        self.assertTrue(written["id"].startswith("mem_"))
        other = dict(self.ctx, agent="agent-b")
        resp = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "memory_list", "arguments": {}},
            },
            other,
        )
        listed = json.loads(resp["result"]["content"][0]["text"])
        self.assertIn(written["id"], [r["id"] for r in listed["memories"]])

    def test_unknown_tool_returns_jsonrpc_error(self):
        resp = handle_request(
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "drop_table", "arguments": {}}},
            self.ctx,
        )
        self.assertIn("error", resp)
        self.assertEqual(resp["error"]["code"], -32601)

    def test_unknown_method_returns_error_and_notifications_are_ignored(self):
        resp = handle_request({"jsonrpc": "2.0", "id": 7, "method": "nope"}, self.ctx)
        self.assertEqual(resp["error"]["code"], -32601)
        self.assertIsNone(handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}, self.ctx))

    def test_non_object_request_returns_invalid_request(self):
        resp = handle_request([1], self.ctx)
        self.assertEqual(resp["error"]["code"], -32600)

    def test_non_object_params_returns_invalid_params(self):
        resp = handle_request(
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": [1]}, self.ctx
        )
        self.assertEqual(resp["error"]["code"], -32602)

    def test_non_object_arguments_returns_invalid_params(self):
        resp = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {"name": "kb_search", "arguments": [1]},
            },
            self.ctx,
        )
        self.assertEqual(resp["error"]["code"], -32602)

    def test_stdio_server_survives_bad_requests(self):
        requests = [
            [1],
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        stdin = "\n".join(json.dumps(r) for r in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "interfaces.mcp_server",
             "--db", self.ws.db_path, "--vault", str(self.vault),
             "--memory-root", str(self.ws.root / "memories"),
             "--handoff-root", str(self.ws.root / "handoffs")],
            input=stdin,
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(lines[0]["error"]["code"], -32600)
        self.assertEqual(lines[1]["error"]["code"], -32602)
        self.assertEqual(lines[2]["id"], 2)

    def test_stdio_server_round_trip(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "kb_answer", "arguments": {"query": "RRF k 常量"}},
            },
        ]
        stdin = "\n".join(json.dumps(r) for r in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, "-m", "interfaces.mcp_server",
             "--db", self.ws.db_path, "--vault", str(self.vault),
             "--memory-root", str(self.ws.root / "memories"),
             "--handoff-root", str(self.ws.root / "handoffs")],
            input=stdin,
            capture_output=True,
            text=True,
            cwd=str(REPO_ROOT),
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual([r["id"] for r in lines], [1, 2, 3])
        answer = json.loads(lines[2]["result"]["content"][0]["text"])["answer"]
        self.assertTrue(answer["supported"])


if __name__ == "__main__":
    unittest.main()
