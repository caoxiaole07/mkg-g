import io
import json
import tempfile
import unittest

from mkg.cli import main
from mkg.config import resolve_config
from mkg.mcp_server import McpServer, run_stdio


def _compile_sample(tmp: str) -> None:
    main(["init", "--root", tmp, "--with-samples"])
    main(["compile", "--root", tmp])


class McpTest(unittest.TestCase):
    def test_initialize_and_tools_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            _compile_sample(tmp)
            server = McpServer(resolve_config(root=tmp))
            init = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
            self.assertEqual(init["result"]["serverInfo"]["name"], "mkg")
            listing = server.handle_message(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            names = {tool["name"] for tool in listing["result"]["tools"]}
            self.assertIn("mkg_search", names)
            self.assertIn("mkg_ask", names)
            self.assertIn("mkg_handoff_create", names)

    def test_tools_call_search_memory_handoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            _compile_sample(tmp)
            server = McpServer(resolve_config(root=tmp))
            search = server.handle_message({
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "mkg_search", "arguments": {"query": "BM25", "k": 2}}})
            payload = json.loads(search["result"]["content"][0]["text"])
            self.assertTrue(payload["results"])

            add = server.handle_message({
                "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "mkg_memory_add", "arguments": {
                    "kind": "skill", "scope": "team", "agent": "a",
                    "content": "复用经验"}}})
            memory = json.loads(add["result"]["content"][0]["text"])

            handoff = server.handle_message({
                "jsonrpc": "2.0", "id": 5, "method": "tools/call",
                "params": {"name": "mkg_handoff_create", "arguments": {
                    "from_agent": "a", "to_agent": "b", "task": "接手",
                    "memory_ids": [memory["id"]]}}})
            self.assertEqual(json.loads(handoff["result"]["content"][0]["text"])["to_agent"], "b")

            resume = server.handle_message({
                "jsonrpc": "2.0", "id": 6, "method": "tools/call",
                "params": {"name": "mkg_handoff_resume", "arguments": {"agent": "b"}}})
            self.assertEqual(
                json.loads(resume["result"]["content"][0]["text"])["status"], "acknowledged")

    def test_stdio_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            _compile_sample(tmp)
            stdin = io.StringIO(
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}) + "\n" +
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n")
            stdout = io.StringIO()
            run_stdio(resolve_config(root=tmp), stdin=stdin, stdout=stdout)
            lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
            self.assertEqual(len(lines), 2)
            self.assertEqual(lines[0]["id"], 1)

    def test_unknown_tool_is_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            _compile_sample(tmp)
            server = McpServer(resolve_config(root=tmp))
            response = server.handle_message({
                "jsonrpc": "2.0", "id": 7, "method": "tools/call",
                "params": {"name": "nope", "arguments": {}}})
            self.assertTrue(response["result"]["isError"])


if __name__ == "__main__":
    unittest.main()