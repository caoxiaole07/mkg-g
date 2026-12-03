"""Handoff records: pointers + snapshot, not copies of the truth."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from storage import connect


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class HandoffRecord:
    id: str
    from_agent: str
    to_agent: str
    task: str
    summary: str
    memory_ids: List[str] = field(default_factory=list)
    knowledge_refs: List[str] = field(default_factory=list)
    vault_fingerprint: str = ""
    status: str = "created"
    created_at: str = ""
    accepted_at: str = ""

    def as_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "from_agent": self.from_agent,
            "to_agent": self.to_agent,
            "task": self.task,
            "summary": self.summary,
            "memory_ids": list(self.memory_ids),
            "knowledge_refs": list(self.knowledge_refs),
            "vault_fingerprint": self.vault_fingerprint,
            "status": self.status,
            "created_at": self.created_at,
            "accepted_at": self.accepted_at,
        }


class HandoffStore:
    def __init__(self, db_path: str, root: Optional[str] = None) -> None:
        self.db_path = db_path
        self.root = Path(root) if root else None
        connect(db_path).close()

    def create(
        self,
        from_agent: str,
        to_agent: str,
        task: str,
        summary: str,
        memory_ids: Optional[List[str]] = None,
        knowledge_refs: Optional[List[str]] = None,
        vault_fingerprint: str = "",
    ) -> HandoffRecord:
        from_agent = (from_agent or "").strip()
        to_agent = (to_agent or "").strip()
        if not from_agent or not to_agent:
            raise ValueError("from_agent and to_agent are required")
        if from_agent == to_agent:
            raise ValueError("from_agent and to_agent must differ")
        record = HandoffRecord(
            id=f"handoff_{uuid.uuid4().hex[:12]}",
            from_agent=from_agent,
            to_agent=to_agent,
            task=(task or "").strip(),
            summary=(summary or "").strip(),
            memory_ids=list(memory_ids or []),
            knowledge_refs=list(knowledge_refs or []),
            vault_fingerprint=vault_fingerprint,
            status="created",
            created_at=_now(),
        )
        self._persist(record)
        return record

    def get(self, handoff_id: str) -> HandoffRecord:
        conn = connect(self.db_path)
        try:
            row = conn.execute("SELECT * FROM handoffs WHERE id = ?", (handoff_id,)).fetchone()
        finally:
            conn.close()
        if not row:
            raise KeyError(f"handoff not found: {handoff_id}")
        return _row_to_record(row)

    def list(self, to_agent: Optional[str] = None, status: Optional[str] = None, limit: int = 50) -> List[HandoffRecord]:
        sql = "SELECT * FROM handoffs WHERE 1=1"
        params: List[object] = []
        if to_agent:
            sql += " AND to_agent = ?"
            params.append(to_agent)
        if status:
            sql += " AND status = ?"
            params.append(status)
        sql += " ORDER BY created_at DESC, id ASC LIMIT ?"
        params.append(limit)
        conn = connect(self.db_path)
        try:
            rows = conn.execute(sql, params).fetchall()
        finally:
            conn.close()
        return [_row_to_record(row) for row in rows]

    def accept(self, handoff_id: str, agent: str) -> HandoffRecord:
        record = self.get(handoff_id)
        if record.to_agent != agent:
            raise PermissionError(f"handoff {handoff_id} is addressed to {record.to_agent}, not {agent}")
        record.status = "accepted"
        record.accepted_at = _now()
        self._persist(record)
        return record

    # -------------------------------------------------------------- persistence
    def _persist(self, record: HandoffRecord) -> None:
        path = str(self.root / f"{record.id}.json") if self.root else ""
        conn = connect(self.db_path)
        try:
            conn.execute(
                "INSERT INTO handoffs(id, from_agent, to_agent, task, summary, memory_ids, knowledge_refs,"
                " vault_fingerprint, status, created_at, accepted_at, path)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET status=excluded.status, accepted_at=excluded.accepted_at,"
                " memory_ids=excluded.memory_ids, knowledge_refs=excluded.knowledge_refs, path=excluded.path",
                (
                    record.id,
                    record.from_agent,
                    record.to_agent,
                    record.task,
                    record.summary,
                    json.dumps(record.memory_ids, ensure_ascii=False),
                    json.dumps(record.knowledge_refs, ensure_ascii=False),
                    record.vault_fingerprint,
                    record.status,
                    record.created_at,
                    record.accepted_at,
                    path,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        if self.root:
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / f"{record.id}.json").write_text(
                json.dumps(record.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )


def _row_to_record(row) -> HandoffRecord:
    return HandoffRecord(
        id=row["id"],
        from_agent=row["from_agent"],
        to_agent=row["to_agent"],
        task=row["task"],
        summary=row["summary"],
        memory_ids=json.loads(row["memory_ids"] or "[]"),
        knowledge_refs=json.loads(row["knowledge_refs"] or "[]"),
        vault_fingerprint=row["vault_fingerprint"],
        status=row["status"],
        created_at=row["created_at"],
        accepted_at=row["accepted_at"],
    )
