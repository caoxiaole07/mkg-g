"""Agent handoff records: write a snapshot, let the next agent resume."""

from __future__ import annotations

from .memory import MemoryService
from .store import SQLiteStore


class HandoffService:
    def __init__(self, store: SQLiteStore):
        self.store = store
        self.memory = MemoryService(store)

    def create(self, *, from_agent: str, to_agent: str, task: str, summary: str,
               memory_ids: list[str] | None = None,
               knowledge: list[str] | None = None) -> dict:
        if not from_agent or not to_agent:
            raise ValueError("from_agent and to_agent are required")
        if not task.strip():
            raise ValueError("task is required")
        memories = []
        for memory_id in memory_ids or []:
            memory = self.store.get_memory(memory_id)
            if memory:
                memories.append(memory)
        # Always include what the target agent can already see in shared scopes.
        shared = self.memory.recall(to_agent)
        snapshot = {
            "task": task,
            "summary": summary,
            "memories": memories,
            "visible_memories": shared,
            "knowledge": knowledge or [],
        }
        return self.store.create_handoff(from_agent=from_agent, to_agent=to_agent,
                                         task=task, summary=summary, snapshot=snapshot)

    def list(self, *, to_agent: str | None = None, status: str | None = None) -> list[dict]:
        return self.store.list_handoffs(to_agent=to_agent, status=status)

    def resume(self, agent: str, handoff_id: str | None = None,
               acknowledge: bool = True) -> dict | None:
        if handoff_id:
            handoff = self.store.get_handoff(handoff_id)
            if handoff and handoff["to_agent"] != agent:
                raise ValueError(f"handoff {handoff_id} is addressed to {handoff['to_agent']}")
        else:
            open_handoffs = self.store.list_handoffs(to_agent=agent, status="open")
            handoff = open_handoffs[0] if open_handoffs else None
        if not handoff:
            return None
        result = dict(handoff)
        result["resume_for"] = agent
        if acknowledge:
            self.store.ack_handoff(handoff["id"])
            result["status"] = "acknowledged"
        return result