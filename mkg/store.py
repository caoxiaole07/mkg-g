"""SQLite persistence for compiled chunks, vectors, memories and handoffs."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = "1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    path TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    tags TEXT NOT NULL,
    summary TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    doc_path TEXT NOT NULL,
    anchor TEXT NOT NULL,
    heading TEXT NOT NULL,
    text TEXT NOT NULL,
    position INTEGER NOT NULL,
    doc_type TEXT NOT NULL,
    title TEXT NOT NULL,
    tags TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vectors (
    chunk_id TEXT PRIMARY KEY,
    vector TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL,
    agent TEXT NOT NULL,
    content TEXT NOT NULL,
    confidence REAL NOT NULL,
    tags TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS handoffs (
    id TEXT PRIMARY KEY,
    from_agent TEXT NOT NULL,
    to_agent TEXT NOT NULL,
    task TEXT NOT NULL,
    summary TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SQLiteStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)",
            (SCHEMA_VERSION,),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "SQLiteStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- compile data -------------------------------------------------
    def replace_index(self, documents: Iterable[dict], chunks: Iterable[dict],
                      vectors: Iterable[tuple[str, list[float]]]) -> None:
        cur = self.conn
        cur.execute("DELETE FROM chunks")
        cur.execute("DELETE FROM vectors")
        cur.execute("DELETE FROM documents")
        for doc in documents:
            cur.execute(
                "INSERT OR REPLACE INTO documents"
                "(path, type, title, tags, summary, updated_at) VALUES(?,?,?,?,?,?)",
                (doc["path"], doc["type"], doc["title"],
                 json.dumps(doc["tags"], ensure_ascii=False), doc["summary"], _now()),
            )
        for chunk in chunks:
            cur.execute(
                "INSERT OR REPLACE INTO chunks"
                "(id, doc_path, anchor, heading, text, position, doc_type, title, tags)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (chunk["id"], chunk["doc_path"], chunk["anchor"], chunk["heading"],
                 chunk["text"], chunk["position"], chunk["doc_type"], chunk["title"],
                 json.dumps(chunk["tags"], ensure_ascii=False)),
            )
        for chunk_id, vector in vectors:
            cur.execute("INSERT OR REPLACE INTO vectors(chunk_id, vector) VALUES(?,?)",
                        (chunk_id, json.dumps(vector)))
        cur.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('last_compile', ?)",
                    (_now(),))
        cur.commit()

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?,?)", (key, value))
        self.conn.commit()

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def documents(self) -> list[dict]:
        return [dict(row) for row in self.conn.execute("SELECT * FROM documents")]

    def chunks(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM chunks ORDER BY position").fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["tags"] = json.loads(item["tags"])
            item["citation"] = f"{item['doc_path']}#{item['anchor']}"
            result.append(item)
        return result

    def vectors(self) -> dict[str, list[float]]:
        return {
            row["chunk_id"]: json.loads(row["vector"])
            for row in self.conn.execute("SELECT chunk_id, vector FROM vectors")
        }

    # ---- memories -----------------------------------------------------
    def add_memory(self, *, kind: str, scope: str, agent: str, content: str,
                   confidence: float = 0.8, tags: list[str] | None = None) -> dict:
        record = {
            "id": uuid.uuid4().hex[:16],
            "kind": kind,
            "scope": scope,
            "agent": agent,
            "content": content,
            "confidence": float(confidence),
            "tags": tags or [],
            "created_at": _now(),
        }
        self.conn.execute(
            "INSERT INTO memories(id, kind, scope, agent, content, confidence, tags, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (record["id"], record["kind"], record["scope"], record["agent"],
             record["content"], record["confidence"],
             json.dumps(record["tags"], ensure_ascii=False), record["created_at"]),
        )
        self.conn.commit()
        return record

    def list_memories(self, *, kind: str | None = None, scope: str | None = None,
                      agent: str | None = None) -> list[dict]:
        clauses: list[str] = []
        params: list[Any] = []
        if kind:
            clauses.append("kind=?")
            params.append(kind)
        if scope:
            clauses.append("scope=?")
            params.append(scope)
        if agent:
            clauses.append("agent=?")
            params.append(agent)
        query = "SELECT * FROM memories"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC"
        rows = self.conn.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["tags"] = json.loads(item["tags"])
            result.append(item)
        return result

    def get_memory(self, memory_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["tags"] = json.loads(item["tags"])
        return item

    # ---- handoffs -----------------------------------------------------
    def create_handoff(self, *, from_agent: str, to_agent: str, task: str,
                       summary: str, snapshot: dict) -> dict:
        record = {
            "id": uuid.uuid4().hex[:16],
            "from_agent": from_agent,
            "to_agent": to_agent,
            "task": task,
            "summary": summary,
            "snapshot": snapshot,
            "status": "open",
            "created_at": _now(),
        }
        self.conn.execute(
            "INSERT INTO handoffs(id, from_agent, to_agent, task, summary, snapshot, status, created_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (record["id"], record["from_agent"], record["to_agent"], record["task"],
             record["summary"], json.dumps(record["snapshot"], ensure_ascii=False),
             record["status"], record["created_at"]),
        )
        self.conn.commit()
        return record

    def list_handoffs(self, *, to_agent: str | None = None,
                      status: str | None = None) -> list[dict]:
        clauses: list[str] = []
        params: list[Any] = []
        if to_agent:
            clauses.append("to_agent=?")
            params.append(to_agent)
        if status:
            clauses.append("status=?")
            params.append(status)
        query = "SELECT * FROM handoffs"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at DESC"
        rows = self.conn.execute(query, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["snapshot"] = json.loads(item["snapshot"])
            result.append(item)
        return result

    def get_handoff(self, handoff_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM handoffs WHERE id=?", (handoff_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["snapshot"] = json.loads(item["snapshot"])
        return item

    def ack_handoff(self, handoff_id: str) -> bool:
        cur = self.conn.execute("UPDATE handoffs SET status='acknowledged' WHERE id=? AND status='open'",
                                (handoff_id,))
        self.conn.commit()
        return cur.rowcount > 0