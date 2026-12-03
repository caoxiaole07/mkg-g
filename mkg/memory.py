"""Unified multi-agent memory model (memory / knowledge / skill)."""

from __future__ import annotations

from .store import SQLiteStore

VALID_KINDS = ("memory", "knowledge", "skill")
VALID_SCOPES = ("personal", "team", "project", "agent")


class MemoryService:
    def __init__(self, store: SQLiteStore):
        self.store = store

    def add(self, *, kind: str, scope: str, agent: str, content: str,
            confidence: float = 0.8, tags: list[str] | None = None) -> dict:
        if kind not in VALID_KINDS:
            raise ValueError(f"invalid kind '{kind}' (expected {', '.join(VALID_KINDS)})")
        if scope not in VALID_SCOPES:
            raise ValueError(f"invalid scope '{scope}' (expected {', '.join(VALID_SCOPES)})")
        if not agent:
            raise ValueError("agent (source_agent) is required")
        if not content.strip():
            raise ValueError("content is required")
        if not 0.0 <= float(confidence) <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        return self.store.add_memory(kind=kind, scope=scope, agent=agent,
                                     content=content, confidence=confidence,
                                     tags=tags)

    def list(self, *, kind: str | None = None, scope: str | None = None,
             agent: str | None = None) -> list[dict]:
        return self.store.list_memories(kind=kind, scope=scope, agent=agent)

    def recall(self, agent: str, *, kind: str | None = None, limit: int = 20) -> list[dict]:
        """Return memories visible to an agent: its own, plus shared team/project.

        This is what lets one agent reuse another agent's distilled experience.
        """
        visible = []
        for memory in self.store.list_memories(kind=kind):
            if memory["agent"] == agent or memory["scope"] in ("team", "project"):
                visible.append(memory)
            if len(visible) >= limit:
                break
        return visible