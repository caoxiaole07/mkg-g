"""HTTP evaluation API (`mkg serve`): health, search and ask over one index."""
import json
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from compiler.pipeline import compile_vault
from interfaces.http_server import REFUSAL_TEXT, create_server
from tests.support import TempWorkspace


class ServeTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()
        vault = self.ws.copy_example_vault()
        result = compile_vault(str(vault), self.ws.db_path)
        self.assertTrue(result.ok, result.errors)
        self.server = create_server(self.ws.db_path, host="127.0.0.1", port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.ws.cleanup()

    def _request(self, path, payload=None, raw=False):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                body = response.read()
                content_type = response.headers.get("Content-Type", "")
                return response.status, body if raw else json.loads(body.decode("utf-8")), content_type
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8")), exc.headers.get("Content-Type", "")

    def test_health_reports_the_compiled_index(self):
        status, payload, _ = self._request("/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["documents"], 9)
        self.assertGreater(payload["chunks"], 0)
        self.assertTrue(payload["index_fingerprint"])

    def test_health_reports_an_empty_index_without_crashing(self):
        empty_db = self.ws.root / "empty.db"
        server = create_server(str(empty_db), host="127.0.0.1", port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}/health"
            with urllib.request.urlopen(url, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.assertEqual(payload["status"], "empty_index")
        self.assertEqual(payload["documents"], 0)

    def test_search_returns_hits_with_path_anchor_citations(self):
        query = urllib.parse.quote("RRF 的 k 常量默认取多少")
        status, payload, _ = self._request(f"/search?q={query}&k=3")
        self.assertEqual(status, 200)
        self.assertEqual(payload["query"], "RRF 的 k 常量默认取多少")
        self.assertEqual(payload["k"], 3)
        self.assertEqual(payload["hits"][0]["doc_path"], "concepts/rrf-fusion.md")
        citation = payload["hits"][0]["citation"]
        self.assertIn("#c", citation)
        self.assertTrue(payload["hits"][0]["locator"].startswith("concepts/rrf-fusion.md#L"))

    def test_ask_returns_an_answer_with_resolvable_citations(self):
        query = urllib.parse.quote("RRF 的 k 常量默认取多少")
        status, payload, _ = self._request(f"/ask?q={query}")
        self.assertEqual(status, 200)
        answer = payload["answer"]
        self.assertTrue(answer["supported"])
        self.assertTrue(answer["citations"])
        self.assertIn(answer["citations"][0], answer["text"])

    def test_ask_refuses_when_the_index_has_no_evidence(self):
        query = urllib.parse.quote("宇宙的年龄是多少")
        status, payload, _ = self._request(f"/ask?q={query}")
        self.assertEqual(status, 200)
        answer = payload["answer"]
        self.assertFalse(answer["supported"])
        self.assertEqual(answer["text"], REFUSAL_TEXT)
        self.assertEqual(answer["citations"], [])

    def test_post_accepts_a_json_body(self):
        status, payload, _ = self._request(
            "/ask", payload={"query": "RRF 的 k 常量默认取多少", "k": 2}
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["answer"]["supported"])
        self.assertEqual(payload["k"], 2)

    def test_missing_or_malformed_query_is_a_client_error(self):
        status, payload, _ = self._request("/search?k=3")
        self.assertEqual(status, 400)
        self.assertIn("q", payload["error"])

        status, payload, _ = self._request("/search", payload={"k": 3})
        self.assertEqual(status, 400)
        self.assertIn("q", payload["error"])

        too_long = urllib.parse.quote("长" * 501)
        status, payload, _ = self._request(f"/search?q={too_long}")
        self.assertEqual(status, 400)

    def test_internal_error_is_isolated_to_one_request(self):
        from unittest import mock

        broken = mock.Mock()
        broken.fingerprint = "test"
        broken.search.side_effect = RuntimeError("boom")
        with mock.patch.object(self.server, "retriever", broken):
            status, payload, _ = self._request("/search?q=RRF")
        self.assertEqual(status, 500)
        self.assertIn("error", payload)

        status, payload, _ = self._request("/health")  # service survived
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")

    def test_unknown_path_returns_404(self):
        status, payload, _ = self._request("/nope")
        self.assertEqual(status, 404)
        self.assertIn("unknown path", payload["error"])

    def test_root_serves_the_evaluation_page(self):
        status, body, content_type = self._request("/", raw=True)
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn("mkg", body.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()