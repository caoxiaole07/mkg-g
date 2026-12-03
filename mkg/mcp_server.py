"""Minimal MCP (Model Context Protocol) stdio JSON-RPC server.

Exposes knowledge search/ask and shared memory/handoff tools so any MCP-capable
agent runtime (opencode, Claude Code, Codex, ...) can use the same knowledge
base through a single, uniform interface.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from . import __version__
from .answer import build_answer
from .config import Config
from .handoff import HandoffService
from .memory import MemoryService
from .retrieval import HybridRetriever
from .store import SQLiteStore

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "mkg_search",
        "description": "Hybrid search (BM25 + vector) over the OKF knowledge base; returns path#anchor citations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "mkg_ask",
        "description": "Answer a question from the knowledge base with mandatory source citations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "k": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    },
    {
        "name": "mkg_memory_add",
        "description": "Write a memory/knowledge/skill record into the shared multi-agent memory store.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["memory", "knowledge", "skill"]},
                "scope": {"type": "string", "enum": ["personal", "team", "project", "agent"]},
                "agent": {"type": "string"},
                "content": {"type": "string"},
                "confidence": {"type": "number", "default": 0.8},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["kind", "scope", "agent", "content"],
        },
    },
    {
        "name": "mkg_memory_list",
        "description": "List shared memory records, optionally filtered by kind/scope/agent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string"},
                "scope": {"type": "string"},
                "agent": {"type": "string"},
            },
        },
    },
    {
        "name": "mkg_handoff_create",
        "description": "Create an agent handoff record with a memory/knowledge snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "from_agent": {"type": "string"},
                "to_agent": {"type": "string"},
                "task": {"type": "string"},
                "summary": {"type": "string"},
                "memory_ids": {"type": "array", "items": {"type": "string"}},
                "knowledge": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["from_agent", "to_agent", "task"],
        },
    },
    {
        "name": "mkg_handoff_resume",
        "description": "Resume (and acknowledge) the latest open handoff addressed to an agent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "agent": {"type": "string"},
                "handoff_id": {"type": "string"},
            },
            "required": ["agent"],
        },
    },
]


class McpServer:
    def __init__(self, config: Config):
        self.config = config

    def _store(self) -> SQLiteStore:
        return SQLiteStore(self.config.db)

    def _tool_search(self, args: dict) -> dict:
        with self._store() as store:
            results = HybridRetriever(store).search(args.get("query", ""),
                                                    k=int(args.get("k", 5)))
        return {"results": [r.as_dict() for r in results]}

    def _tool_ask(self, args: dict) -> dict:
        with self._store() as store:
            results = HybridRetriever(store).search(args.get("query", ""),
                                                    k=int(args.get("k", 5)))
        return build_answer(args.get("query", ""), results)

    def _tool_memory_add(self, args: dict) -> dict:
        with self._store() as store:
            return MemoryService(store).add(
                kind=args.get("kind", "memory"), scope=args.get("scope", "team"),
                agent=args.get("agent", ""), content=args.get("content", ""),
                confidence=float(args.get("confidence", 0.8)),
                tags=args.get("tags") or [])

    def _tool_memory_list(self, args: dict) -> dict:
        with self._store() as store:
            return {"memories": MemoryService(store).list(
                kind=args.get("kind"), scope=args.get("scope"), agent=args.get("agent"))}

    def _tool_handoff_create(self, args: dict) -> dict:
        with self._store() as store:
            return HandoffService(store).create(
                from_agent=args.get("from_agent", ""), to_agent=args.get("to_agent", ""),
                task=args.get("task", ""), summary=args.get("summary", ""),
                memory_ids=args.get("memory_ids") or [],
                knowledge=args.get("knowledge") or [])

    def _tool_handoff_resume(self, args: dict) -> dict:
        with self._store() as store:
            record = HandoffService(store).resume(
                args.get("agent", ""), handoff_id=args.get("handoff_id"))
        if record is None:
            return {"ok": False, "message": "no open handoff for this agent"}
        return record

    def call_tool(self, name: str, arguments: dict) -> dict:
        handlers = {
            "mkg_search": self._tool_search,
            "mkg_ask": self._tool_ask,
            "mkg_memory_add": self._tool_memory_add,
            "mkg_memory_list": self._tool_memory_list,
            "mkg_handoff_create": self._tool_handoff_create,
            "mkg_handoff_resume": self._tool_handoff_resume,
        }
        if name not in handlers:
            raise ValueError(f"unknown tool: {name}")
        return handlers[name](arguments)

    def handle_message(self, message: dict) -> dict | None:
        method = message.get("method")
        msg_id = message.get("id")
        if method == "initialize":
            return self._result(msg_id, {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "mkg", "version": __version__},
            })
        if method in ("notifications/initialized", "initialized"):
            return None
        if method == "ping":
            return self._result(msg_id, {})
        if method == "tools/list":
            return self._result(msg_id, {"tools": TOOLS})
        if method == "tools/call":
            params = message.get("params") or {}
            try:
                payload = self.call_tool(params.get("name", ""), params.get("arguments") or {})
            except Exception as exc:  # noqa: BLE001 - report tool errors to client
                return self._result(msg_id, {
                    "isError": True,
                    "content": [{"type": "text", "text": f"error: {exc}"}],
                })
            return self._result(msg_id, {
                "isError": False,
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
            })
        if msg_id is None:
            return None
        return self._error(msg_id, -32601, f"method not found: {method}")

    @staticmethod
    def _result(msg_id: Any, result: Any) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _error(msg_id: Any, code: int, text: str) -> dict:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": text}}


def run_stdio(config: Config, stdin: TextIO | None = None,
              stdout: TextIO | None = None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    server = McpServer(config)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "parse error"}}
        else:
            response = server.handle_message(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()