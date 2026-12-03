import json
import unittest
from pathlib import Path

from handoff.store import HandoffStore
from tests.support import TempWorkspace


class HandoffStoreTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()
        self.store = HandoffStore(self.ws.db_path, root=str(self.ws.root / "handoffs"))
        self.record = self.store.create(
            from_agent="agent-a",
            to_agent="agent-b",
            task="实现阶段 2 记忆层",
            summary="已完成记忆模型与隔离，剩余 MCP 工具暴露。",
            memory_ids=["mem_abc123"],
            knowledge_refs=["concepts/rrf-fusion.md#c2"],
            vault_fingerprint="f" * 64,
        )

    def tearDown(self):
        self.ws.cleanup()

    def test_create_persists_snapshot_and_status(self):
        self.assertTrue(self.record.id.startswith("handoff_"))
        self.assertEqual(self.record.status, "created")
        self.assertEqual(self.record.memory_ids, ["mem_abc123"])
        self.assertEqual(self.record.knowledge_refs, ["concepts/rrf-fusion.md#c2"])
        self.assertTrue(self.record.created_at)

    def test_list_filters_by_target_agent(self):
        self.assertEqual([r.id for r in self.store.list(to_agent="agent-b")], [self.record.id])
        self.assertEqual(self.store.list(to_agent="agent-c"), [])

    def test_only_target_agent_can_accept(self):
        with self.assertRaises(PermissionError):
            self.store.accept(self.record.id, agent="agent-c")
        accepted = self.store.accept(self.record.id, agent="agent-b")
        self.assertEqual(accepted.status, "accepted")
        self.assertTrue(accepted.accepted_at)
        self.assertEqual(self.store.get(self.record.id).status, "accepted")

    def test_unknown_handoff_raises(self):
        with self.assertRaises(KeyError):
            self.store.get("handoff_missing")
        with self.assertRaises(KeyError):
            self.store.accept("handoff_missing", agent="agent-b")

    def test_record_is_a_git_friendly_json_file(self):
        path = Path(self.ws.root / "handoffs" / (self.record.id + ".json"))
        self.assertTrue(path.exists())
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["from_agent"], "agent-a")
        self.assertEqual(payload["to_agent"], "agent-b")
        self.assertEqual(payload["status"], "created")

    def test_create_rejects_missing_endpoints(self):
        with self.assertRaises(ValueError):
            self.store.create(from_agent="", to_agent="agent-b", task="t", summary="s")
        with self.assertRaises(ValueError):
            self.store.create(from_agent="agent-a", to_agent="agent-a", task="t", summary="s")


if __name__ == "__main__":
    unittest.main()
