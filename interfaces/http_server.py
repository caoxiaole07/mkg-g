"""`mkg serve`: a minimal standard-library HTTP API for evaluation deployments.

    python3 -m interfaces.cli serve --db .mkg/mkg.db --host 0.0.0.0 --port 8000

Endpoints (JSON, UTF-8):

* ``GET /health`` — index status: fingerprint, document and chunk counts.
* ``GET /search?q=...&k=5`` — hybrid hits, each carrying a ``path#cN`` citation.
* ``GET /ask?q=...&k=5`` — extractive answer with citations, or a refusal.
* ``GET /`` — small HTML page for manual evaluation.

``/search`` and ``/ask`` also accept ``POST`` with ``{"query": "...", "k": 5}``.
The service is read-only: no endpoint writes to the index, memories or handoffs.
It uses ``http.server`` so the deployment surface stays as small as the rest of
the project (no new dependency, no ASGI server, no build step).
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

from retrieval.answer import REFUSAL_TEXT
from retrieval.answer import answer as build_answer
from retrieval.search import HybridRetriever

DEFAULT_K = 5
MAX_K = 20
MAX_QUERY_CHARS = 500
MAX_BODY_BYTES = 8192

ENDPOINTS = ["/health", "/search?q=...&k=5", "/ask?q=...&k=5"]

INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<title>mkg · 知识库评估</title>
<style>
 body{font-family:-apple-system,"Segoe UI","PingFang SC",sans-serif;max-width:860px;margin:40px auto;padding:0 18px;color:#1f2733}
 h1{font-size:22px;margin:0 0 6px} p{color:#5b6472;font-size:14px}
 form{display:flex;gap:8px;margin:18px 0}
 input,select,button{font-size:15px;padding:8px 10px;border:1px solid #d7dde6;border-radius:8px}
 input{flex:1} button{background:#1657d9;color:#fff;border-color:#1657d9;cursor:pointer}
 pre{background:#0f172a;color:#e2e8f0;padding:16px;border-radius:10px;overflow:auto;font-size:13px;line-height:1.6}
 code{background:#eef2f7;padding:1px 6px;border-radius:5px;font-size:13px}
</style>
<h1>mkg · 知识库评估</h1>
<p>接口：<code>/health</code>、<code>/search?q=&amp;k=5</code>、<code>/ask?q=&amp;k=5</code>。
回复中的 <code>path#cN</code> 为原文引用锚点，<code>path#Lx-Ly</code> 为行号定位。</p>
<form id="f">
  <input id="q" placeholder="问点什么，例如：RRF 的 k 常量默认取多少" autocomplete="off">
  <select id="mode"><option value="ask">ask</option><option value="search">search</option></select>
  <button>发送</button>
</form>
<pre id="out">// 结果以 JSON 显示在这里</pre>
<script>
document.getElementById("f").onsubmit = async (event) => {
  event.preventDefault();
  const out = document.getElementById("out");
  const query = document.getElementById("q").value.trim();
  if (!query) { out.textContent = "请输入问题"; return; }
  const mode = document.getElementById("mode").value;
  out.textContent = "请求中…";
  try {
    const response = await fetch(`/${mode}?q=${encodeURIComponent(query)}`);
    out.textContent = JSON.stringify(await response.json(), null, 2);
  } catch (error) {
    out.textContent = `请求失败：${error}`;
  }
};
</script>
</html>
"""


class MkgHandler(BaseHTTPRequestHandler):
    server_version = "mkg-serve/0.1"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------- transport
    def _send(self, body: bytes, status: int, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Dict[str, object], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(body, status, "application/json; charset=utf-8")

    def _send_html(self, text: str, status: int = 200) -> None:
        self._send(text.encode("utf-8"), status, "text/html; charset=utf-8")

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib signature
        line = format % args
        if len(line) > 200:  # long queries would otherwise flood the log
            line = line[:197] + "..."
        sys.stderr.write(f"[mkg serve] {self.log_date_time_string()} {line}\n")

    # -------------------------------------------------------------- requests
    def do_GET(self) -> None:
        self._guard(self._handle_get)

    def do_POST(self) -> None:
        self._guard(self._handle_post)

    def _guard(self, handler) -> None:
        """Keep one bad request from killing the worker thread or the service."""
        try:
            handler()
        except (BrokenPipeError, ConnectionResetError):
            return  # client went away mid-response
        except Exception as exc:  # noqa: BLE001 - isolate any handler failure
            self.log_message("request failed: %s", exc)
            try:
                self._send_json({"error": "internal server error"}, 500)
            except OSError:
                pass

    def _handle_get(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/":
            return self._send_html(INDEX_HTML)
        if path == "/health":
            return self._send_json(self._health())
        if path in ("/search", "/ask"):
            params = parse_qs(parsed.query, keep_blank_values=True)
            query = (params.get("q") or [""])[0]
            k, error = _coerce_k((params.get("k") or [str(DEFAULT_K)])[0])
            if error is None:
                error = _validate_query(query)
            if error is not None:
                return self._send_json({"error": error}, 400)
            return self._dispatch(path, query.strip(), k)
        return self._send_json({"error": f"unknown path: {path}", "endpoints": ENDPOINTS}, 404)

    def _handle_post(self) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path not in ("/search", "/ask"):
            return self._send_json({"error": f"unknown path: {path}", "endpoints": ENDPOINTS}, 404)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send_json({"error": "invalid Content-Length"}, 400)
        if length <= 0:
            return self._send_json({"error": "empty request body; expected JSON"}, 400)
        if length > MAX_BODY_BYTES:
            return self._send_json({"error": f"request body too large (max {MAX_BODY_BYTES} bytes)"}, 413)
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._send_json({"error": "request body is not valid JSON"}, 400)
        if not isinstance(body, dict):
            return self._send_json({"error": "request body must be a JSON object"}, 400)
        query = body.get("query", body.get("q", ""))
        if not isinstance(query, str):
            return self._send_json({"error": "query must be a string"}, 400)
        raw_k = body.get("k", DEFAULT_K)
        if isinstance(raw_k, bool) or not isinstance(raw_k, (int, str)):
            return self._send_json({"error": "k must be an integer"}, 400)
        k, error = _coerce_k(str(raw_k))
        if error is None:
            error = _validate_query(query)
        if error is not None:
            return self._send_json({"error": error}, 400)
        return self._dispatch(path, query.strip(), k)

    # ------------------------------------------------------------- handlers
    def _health(self) -> Dict[str, object]:
        retriever = self.server.retriever  # type: ignore[attr-defined]
        fingerprint = retriever.fingerprint
        return {
            "status": "ok" if fingerprint else "empty_index",
            "index_fingerprint": fingerprint,
            "documents": len(retriever.documents()),
            "chunks": len(retriever.chunks()),
        }

    def _dispatch(self, path: str, query: str, k: int) -> None:
        retriever = self.server.retriever  # type: ignore[attr-defined]
        if path == "/search":
            hits = retriever.search(query, k=k)
            return self._send_json(
                {
                    "query": query,
                    "k": k,
                    "index_fingerprint": retriever.fingerprint,
                    "hits": [hit.as_dict() for hit in hits],
                }
            )
        result = build_answer(query, retriever, k=k)
        return self._send_json(
            {
                "query": query,
                "k": k,
                "index_fingerprint": retriever.fingerprint,
                "answer": result.as_dict(),
            }
        )


def _validate_query(query: str) -> Optional[str]:
    if not query or not query.strip():
        return "missing required query parameter: q"
    if len(query) > MAX_QUERY_CHARS:
        return f"query too long (max {MAX_QUERY_CHARS} characters)"
    return None


def _coerce_k(raw: str) -> Tuple[int, Optional[str]]:
    try:
        k = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_K, "k must be an integer"
    if k < 1:
        return 1, None
    return min(k, MAX_K), None


def create_server(
    db_path: str = ".mkg/mkg.db",
    host: str = "127.0.0.1",
    port: int = 8000,
) -> ThreadingHTTPServer:
    """Build a ready-to-serve HTTP server sharing one warm, read-only retriever."""
    retriever = HybridRetriever(db_path)
    retriever.documents()  # load once here: requests never race on SQLite access
    server = ThreadingHTTPServer((host, port), MkgHandler)
    server.daemon_threads = True
    server.retriever = retriever  # type: ignore[attr-defined]
    return server


def run(db_path: str = ".mkg/mkg.db", host: str = "127.0.0.1", port: int = 8000) -> int:
    """Serve until interrupted; returns the process exit code."""
    server = create_server(db_path, host, port)
    retriever = server.retriever  # type: ignore[attr-defined]
    address = f"http://{host}:{server.server_address[1]}"
    print(
        f"mkg serve listening on {address} "
        f"(documents={len(retriever.documents())}, chunks={len(retriever.chunks())}, "
        f"fingerprint={retriever.fingerprint or 'empty'})",
        file=sys.stderr,
        flush=True,
    )
    if not retriever.fingerprint:
        print(
            "warning: index is empty; run `mkg compile --vault <vault> --db <db>` first",
            file=sys.stderr,
            flush=True,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("mkg serve stopped", file=sys.stderr, flush=True)
    finally:
        server.server_close()
    return 0


__all__ = ["ENDPOINTS", "INDEX_HTML", "MkgHandler", "REFUSAL_TEXT", "create_server", "run"]

if __name__ == "__main__":
    raise SystemExit(run())