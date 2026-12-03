"""Unified memory record: memory / knowledge / skill with provenance."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List

KINDS = ("memory", "knowledge", "skill")
SCOPES = ("private", "readonly", "shared")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_id(owner: str, kind: str, title: str) -> str:
    """Content-stable id: one owner's record with the same kind+title is unique."""
    digest = hashlib.sha1(f"{owner}|{kind}|{title.strip()}".encode("utf-8")).hexdigest()
    return f"mem_{digest[:12]}"


@dataclass
class MemoryRecord:
    kind: str
    title: str
    content: str
    source_agent: str
    scope: str = "private"
    confidence: float = 0.5
    owner: str = ""
    tags: List[str] = field(default_factory=list)
    refs: List[str] = field(default_factory=list)
    id: str = ""
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        self.title = (self.title or "").strip()
        self.content = (self.content or "").strip()
        self.source_agent = (self.source_agent or "").strip()
        self.owner = (self.owner or self.source_agent).strip()
        self.scope = (self.scope or "private").strip()
        if self.kind not in KINDS:
            raise ValueError(f"invalid kind {self.kind!r} (expected one of {', '.join(KINDS)})")
        if self.scope not in SCOPES:
            raise ValueError(f"invalid scope {self.scope!r} (expected one of {', '.join(SCOPES)})")
        if not self.source_agent:
            raise ValueError("source_agent is required")
        if not self.owner:
            raise ValueError("owner is required")
        if not self.title:
            raise ValueError("title is required")
        try:
            self.confidence = float(self.confidence)
        except (TypeError, ValueError) as exc:
            raise ValueError("confidence must be a number between 0 and 1") from exc
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if not self.id:
            self.id = make_id(self.owner, self.kind, self.title)
        now = utc_now()
        self.created_at = self.created_at or now
        self.updated_at = now

    @property
    def timestamp(self) -> str:
        return self.updated_at

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "content": self.content,
            "source_agent": self.source_agent,
            "scope": self.scope,
            "confidence": self.confidence,
            "owner": self.owner,
            "tags": list(self.tags),
            "refs": list(self.refs),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, payload: Dict[str, object]) -> "MemoryRecord":
        return cls(
            kind=str(payload.get("kind", "")),
            title=str(payload.get("title", "")),
            content=str(payload.get("content", "")),
            source_agent=str(payload.get("source_agent", "")),
            scope=str(payload.get("scope", "private")),
            confidence=float(payload.get("confidence", 0.5)),
            owner=str(payload.get("owner", "")),
            tags=list(payload.get("tags") or []),
            refs=list(payload.get("refs") or []),
            id=str(payload.get("id") or ""),
            created_at=str(payload.get("created_at") or ""),
            updated_at=str(payload.get("updated_at") or ""),
        )
