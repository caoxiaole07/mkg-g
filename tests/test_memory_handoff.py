import unittest

from mkg.handoff import HandoffService
from mkg.memory import MemoryService
from mkg.store import SQLiteStore
from tests.helpers import temp_kb


class MemoryHandoffTest(unittest.TestCase):
    def test_two_agents_share_memory(self):
        with temp_kb() as config:
            with SQLiteStore(config.db) as store:
                service = MemoryService(store)
                record = service.add(kind="skill", scope="team", agent="agent-a",
                                     content="排查连接失败先看防火墙与安全组", tags=["ops"])
                self.assertEqual(record["kind"], "skill")
                recalled = service.recall("agent-b")
                self.assertTrue(any(m["id"] == record["id"] for m in recalled))
                self.assertEqual(service.list(agent="agent-a")[0]["agent"], "agent-a")

    def test_validation(self):
        with temp_kb() as config:
            with SQLiteStore(config.db) as store:
                service = MemoryService(store)
                with self.assertRaises(ValueError):
                    service.add(kind="bad", scope="team", agent="a", content="x")
                with self.assertRaises(ValueError):
                    service.add(kind="memory", scope="team", agent="a", content="x",
                                confidence=2.0)

    def test_handoff_resume(self):
        with temp_kb() as config:
            with SQLiteStore(config.db) as store:
                memory = MemoryService(store).add(
                    kind="knowledge", scope="project", agent="agent-a",
                    content="索引重建使用 mkg compile", tags=["index"])
                handoff = HandoffService(store).create(
                    from_agent="agent-a", to_agent="agent-b", task="继续实现检索",
                    summary="编译与检索已完成一半", memory_ids=[memory["id"]])
                self.assertEqual(handoff["status"], "open")
                resumed = HandoffService(store).resume("agent-b")
                self.assertIsNotNone(resumed)
                self.assertEqual(resumed["id"], handoff["id"])
                self.assertEqual(resumed["status"], "acknowledged")
                self.assertTrue(any(m["id"] == memory["id"]
                                    for m in resumed["snapshot"]["memories"]))
                self.assertIsNone(HandoffService(store).resume("agent-b"))


if __name__ == "__main__":
    unittest.main()