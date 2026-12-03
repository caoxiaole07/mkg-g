"""Minimal MCP server over stdio (JSON-RPC 2.0, line-delimited).

Exposes the same capabilities as the CLI so Claude Code / Codex / opencode can
use one knowledge base without shelling out:

    python3 -m interfaces.mcp_server --db .mkg/mkg.db --vault examples/vault
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, Optional

from handoff.store import HandoffStore
from memory.model import KINDS, SCOPES, MemoryRecord
from memory.store import MemoryStore
from retrieval.answer import answer as build_answer
from retrieval.search import HybridRetriever
from vault.okf import Vault

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "mkg", "version": "0.1.0"}

TOOLS = [
    {
        "name": "kb_search",
        "description": "Hybrid (BM25 + vector + optional graph) search over the OKF vault. Returns citable hits.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer", "default": 5},
                "graph": {"type": "boolean", "default": False},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kb_answer",
        "description": "Answer a question with forced per-sentence citations, or refuse when unsupported.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "k": {"type": "integer", "default": 5}},
            "required": ["query"],
        },
    },
    {
        "name": "memory_write",
        "description": "Write a memory/knowledge/skill record to the shared store (writes back experience).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(KINDS)},
                "title": {"type": "string"},
                "content": {"type": "string"},
                "scope": {"type": "string", "enum": list(SCOPES), "default": "private"},
                "confidence": {"type": "number", "default": 0.5},
                "tags": {"type": "array", "items": {"type": "string"}},
                "refs": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["kind", "title", "content"],
        },
    },
    {
        "name": "memory_list",
        "description": "List memories visible to this agent.",
        "inputSchema": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "scope": {"type": "string", "enum": list(SCOPES)}},
        },
    },
    {
        "name": "memory_search",
        "description": "Search memories visible to this agent.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "handoff_create",
        "description": "Create a handoff record for another agent (task summary + memory/knowledge snapshot).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "to_agent": {"type": "string"},
                "task": {"type": "string"},
                "summary": {"type": "string"},
                "memory_ids": {"type": "array", "items": {"type": "string"}},
                "knowledge_refs": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["to_agent", "task", "summary"],
        },
    },
    {
        "name": "handoff_list",
        "description": "List handoff records addressed to this agent.",
        "inputSchema": {"type": "object", "properties": {"status": {"type": "string"}}},
    },
    {
        "name": "vault_check",
        "description": "Validate OKF frontmatter and index.md.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

TOOL_NAMES = {tool["name"] for tool in TOOLS}


def _retriever(ctx: Dict[str, Any]) -> HybridRetriever:
    if "_retriever" not in ctx:
        ctx["_retriever"] = HybridRetriever(ctx["db"])
    return ctx["_retriever"]


def _memories(ctx: Dict[str, Any]) -> MemoryStore:
    if "_memories" not in ctx:
        ctx["_memories"] = MemoryStore(ctx["db"], root=ctx.get("memory_root") or None)
    return ctx["_memories"]


def _handoffs(ctx: Dict[str, Any]) -> HandoffStore:
    if "_handoffs" not in ctx:
        ctx["_handoffs"] = HandoffStore(ctx["db"], root=ctx.get("handoff_root") or None)
    return ctx["_handoffs"]


def _call_tool(name: str, arguments: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    agent = str(ctx.get("agent") or "local-agent")
    if name == "kb_search":
        retriever = _retriever(ctx)
        hits = retriever.search(str(arguments["query"]), k=int(arguments.get("k", 5)), graph=bool(arguments.get("graph", False)))
        return {"hits": [hit.as_dict() for hit in hits], "index_fingerprint": retriever.fingerprint}
    if name == "kb_answer":
        result = build_answer(str(arguments["query"]), _retriever(ctx), k=int(arguments.get("k", 5)))
        return {"answer": result.as_dict()}
    if name == "memory_write":
        record = MemoryRecord(
            kind=str(arguments["kind"]),
            title=str(arguments["title"]),
            content=str(arguments["content"]),
            source_agent=agent,
            scope=str(arguments.get("scope", "private")),
            confidence=float(arguments.get("confidence", 0.5)),
            tags=list(arguments.get("tags") or []),
            refs=list(arguments.get("refs") or []),
        )
        return _memories(ctx).write(record, actor=agent).to_dict()
    if name == "memory_list":
        records = _memories(ctx).list(agent, kind=arguments.get("kind"), scope=arguments.get("scope"))
        return {"memories": [record.to_dict() for record in records]}
    if name == "memory_search":
        records = _memories(ctx).search(str(arguments["query"]), viewer=agent)
        return {"memories": [record.to_dict() for record in records]}
    if name == "handoff_create":
        record = _handoffs(ctx).create(
            from_agent=agent,
            to_agent=str(arguments["to_agent"]),
            task=str(arguments["task"]),
            summary=str(arguments["summary"]),
            memory_ids=list(arguments.get("memory_ids") or []),
            knowledge_refs=list(arguments.get("knowledge_refs") or []),
            vault_fingerprint=_retriever(ctx).fingerprint,
        )
        return record.as_dict()
    if name == "handoff_list":
        records = _handoffs(ctx).list(to_agent=agent, status=arguments.get("status"))
        return {"handoffs": [record.as_dict() for record in records]}
    if name == "vault_check":
        return Vault(ctx.get("vault") or "vault").check().as_dict()
    raise KeyError(name)


def _error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_request(request: Any, ctx: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(request, dict):
        return _error(None, -32600, "invalid request: expected a JSON object")
    method = request.get("method")
    req_id = request.get("id")
    params = request.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _error(req_id, -32602, "invalid params: expected an object")
    if req_id is None:
        return None  # notification: nothing to answer
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        if name not in TOOL_NAMES:
            return _error(req_id, -32601, f"unknown tool: {name}")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _error(req_id, -32602, f"invalid params for {name}: arguments must be an object")
        try:
            payload = _call_tool(str(name), arguments, ctx)
        except (KeyError, ValueError, PermissionError, TypeError) as exc:
            return _error(req_id, -32602, f"invalid params for {name}: {exc}")
        except Exception as exc:  # keep the stdio session alive on tool/runtime errors
            return _error(req_id, -32603, f"internal error in {name}: {exc}")
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
                "isError": False,
            },
        }
    return _error(req_id, -32601, f"method not found: {method}")


def build_context(args: argparse.Namespace) -> Dict[str, Any]:
    return {
        "db": args.db,
        "vault": args.vault,
        "memory_root": args.memory_root,
        "handoff_root": args.handoff_root,
        "agent": args.agent,
    }


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(prog="mkg-mcp", description="MCP stdio server for the mkg knowledge base")
    parser.add_argument("--db", default=os.environ.get("MKG_DB", ".mkg/mkg.db"))
    parser.add_argument("--vault", default=os.environ.get("MKG_VAULT", "vault"))
    parser.add_argument("--memory-root", default=os.environ.get("MKG_MEMORY_ROOT", "memories"))
    parser.add_argument("--handoff-root", default=os.environ.get("MKG_HANDOFF_ROOT", "handoffs"))
    parser.add_argument("--agent", default=os.environ.get("MKG_AGENT", "local-agent"))
    args = parser.parse_args(argv)
    ctx = build_context(args)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError as exc:
            print(json.dumps(_error(None, -32700, f"parse error: {exc}")), flush=True)
            continue
        try:
            response = handle_request(request, ctx)
        except Exception as exc:  # never let one bad request terminate the server loop
            req_id = request.get("id") if isinstance(request, dict) else None
            response = _error(req_id, -32603, f"internal error: {exc}")
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
