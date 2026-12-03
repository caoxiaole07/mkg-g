"""Shared memory store with record-level visibility and file-level isolation.

Every record is persisted twice: as a row (fast queries) and as a Markdown file
under ``memories/<kind>/<owner>/<id>.md`` (git-native review, per-owner
directory isolation). The store enforces both barriers; callers cannot bypass
them by writing files directly.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import List, Optional

from compiler.tokenizer import tokenize
from memory.model import MemoryRecord
from storage import connect
from vault.frontmatter import dumps

READABLE_SCOPES = ("readonly", "shared")
SAFE_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")


class MemoryStore:
    def __init__(self, db_path: str, root: Optional[str] = None) -> None:
        self.db_path = db_path
        self.root = Path(root) if root else None
        conn = connect(db_path)
        conn.close()

    # -------------------------------------------------------------- visibility
    @staticmethod
    def visible_to(record: MemoryRecord, viewer: str) -> bool:
        return record.owner == viewer or record.scope in READABLE_SCOPES

    def get(self, memory_id: str, viewer: str) -> Optional[MemoryRecord]:
        conn = connect(self.db_path)
        try:
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        record = _row_to_record(row)
        return record if self.visible_to(record, viewer) else None

    def list(self, viewer: str, kind: Optional[str] = None, scope: Optional[str] = None, limit: int = 100) -> List[MemoryRecord]:
        sql = "SELECT * FROM memories WHERE 1=1"
        params: List[object] = []
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        if scope:
            sql += " AND scope = ?"
            params.append(scope)
        sql += " ORDER BY updated_at DESC, id ASC LIMIT ?"
        params.append(limit)
        conn = connect(self.db_path)
        try:
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()
        records = [_row_to_record(row) for row in rows]
        return [record for record in records if self.visible_to(record, viewer)]

    # -------------------------------------------------------------- write path
    def write(self, record: MemoryRecord, actor: Optional[str] = None) -> MemoryRecord:
        actor = (actor or record.source_agent).strip()
        if not actor:
            raise ValueError("actor is required")
        conn = connect(self.db_path)
        try:
            existing = conn.execute(
                "SELECT owner, created_at FROM memories WHERE id = ?", (record.id,)
            ).fetchone()
            if existing:
                if existing["owner"] != actor:
                    raise PermissionError(
                        f"memory {record.id} belongs to {existing['owner']}; {actor} cannot overwrite it"
                    )
                record.created_at = existing["created_at"]
                record.updated_at = record.updated_at or record.created_at
            else:
                if record.owner != actor:
                    raise PermissionError(
                        f"cannot create memory owned by {record.owner} while acting as {actor}"
                    )
            conn.execute(
                "INSERT INTO memories(id, kind, title, content, source_agent, scope, confidence, owner,"
                " created_at, updated_at, tags, refs, path)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, title=excluded.title,"
                " content=excluded.content, source_agent=excluded.source_agent, scope=excluded.scope,"
                " confidence=excluded.confidence, owner=excluded.owner, updated_at=excluded.updated_at,"
                " tags=excluded.tags, refs=excluded.refs, path=excluded.path",
                (
                    record.id,
                    record.kind,
                    record.title,
                    record.content,
                    record.source_agent,
                    record.scope,
                    record.confidence,
                    record.owner,
                    record.created_at,
                    record.updated_at,
                    json.dumps(record.tags, ensure_ascii=False),
                    json.dumps(record.refs, ensure_ascii=False),
                    str(self._mirror_path(record)) if self.root else "",
                ),
            )
            conn.commit()
        finally:
            conn.close()
        if self.root:
            self._write_mirror(record)
        return record

    # ------------------------------------------------------------- markdown io
    @staticmethod
    def _safe_segment(name: str, field: str) -> str:
        value = str(name or "")
        if value in ("", ".", "..") or not SAFE_PATH_SEGMENT.fullmatch(value):
            raise ValueError(f"unsafe {field} {value!r}: only [A-Za-z0-9._-] is allowed")
        return value

    def _mirror_path(self, record: MemoryRecord) -> Path:
        assert self.root is not None
        kind = self._safe_segment(record.kind, "kind")
        owner = self._safe_segment(record.owner, "owner")
        memory_id = self._safe_segment(record.id, "id")
        candidate = self.root / kind / owner / f"{memory_id}.md"
        root = self.root.resolve()
        resolved = candidate.resolve()
        if resolved != root and root not in resolved.parents:
            raise ValueError(f"mirror path escapes memory root: {resolved}")
        return candidate

    def _write_mirror(self, record: MemoryRecord) -> None:
        path = self._mirror_path(record)
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {
            "id": record.id,
            "type": record.kind,
            "title": record.title,
            "source_agent": record.source_agent,
            "owner": record.owner,
            "scope": record.scope,
            "confidence": record.confidence,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "tags": record.tags,
            "refs": record.refs,
        }
        path.write_text("---\n" + dumps(meta) + "---\n\n" + record.content + "\n", encoding="utf-8")
        if record.scope == "private":
            os.chmod(path, 0o600)

    # ------------------------------------------------------------------ search
    def search(self, query: str, viewer: str, limit: int = 10) -> List[MemoryRecord]:
        terms = list(dict.fromkeys(tokenize(query)))
        if not terms:
            return []
        scored = []
        for record in self.list(viewer, limit=1000):
            haystack = f"{record.title}\n{record.content}\n{' '.join(record.tags)}"
            tokens = set(tokenize(haystack))
            hits = sum(1 for term in terms if term in tokens)
            if hits:
                scored.append((hits, record))
        scored.sort(key=lambda item: (-item[0], -item[1].confidence, item[1].id))
        return [record for _, record in scored[:limit]]


def _row_to_record(row) -> MemoryRecord:
    return MemoryRecord(
        kind=row["kind"],
        title=row["title"],
        content=row["content"],
        source_agent=row["source_agent"],
        scope=row["scope"],
        confidence=row["confidence"],
        owner=row["owner"],
        tags=json.loads(row["tags"] or "[]"),
        refs=json.loads(row["refs"] or "[]"),
        id=row["id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
