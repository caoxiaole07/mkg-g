import json
import os
import unittest
from pathlib import Path

from memory.model import MemoryRecord
from memory.store import MemoryStore
from tests.support import TempWorkspace


class MemoryModelTest(unittest.TestCase):
    def test_record_validates_enum_and_confidence(self):
        with self.assertRaises(ValueError):
            MemoryRecord(kind="thought", title="t", content="c", source_agent="a")
        with self.assertRaises(ValueError):
            MemoryRecord(kind="memory", title="t", content="c", source_agent="a", confidence=1.5)
        with self.assertRaises(ValueError):
            MemoryRecord(kind="memory", title="t", content="c", source_agent="")
        with self.assertRaises(ValueError):
            MemoryRecord(kind="memory", title="t", content="c", source_agent="a", scope="public")

    def test_ids_are_stable_per_owner_kind_and_title(self):
        a = MemoryRecord(kind="skill", title="检索调参", content="x", source_agent="agent-a")
        b = MemoryRecord(kind="skill", title="检索调参", content="y", source_agent="agent-a")
        c = MemoryRecord(kind="skill", title="检索调参", content="x", source_agent="agent-b")
        self.assertEqual(a.id, b.id)
        self.assertNotEqual(a.id, c.id)


class MemoryStoreTest(unittest.TestCase):
    def setUp(self):
        self.ws = TempWorkspace()
        self.store = MemoryStore(self.ws.db_path, root=str(self.ws.root / "memories"))
        self.shared = self.store.write(
            MemoryRecord(
                kind="skill",
                title="混合检索调参经验",
                content="BM25 与向量各取 top-20，RRF k 取 60，再重排到 top-5。",
                source_agent="agent-a",
                scope="shared",
                confidence=0.9,
                owner="agent-a",
            )
        )
        self.private = self.store.write(
            MemoryRecord(
                kind="memory",
                title="agent-a 的私密笔记",
                content="这条只有 agent-a 自己能看到。",
                source_agent="agent-a",
                scope="private",
                confidence=0.5,
                owner="agent-a",
            )
        )

    def tearDown(self):
        self.ws.cleanup()

    def test_write_get_round_trip_keeps_metadata(self):
        got = self.store.get(self.shared.id, viewer="agent-a")
        self.assertIsNotNone(got)
        self.assertEqual(got.title, "混合检索调参经验")
        self.assertEqual(got.source_agent, "agent-a")
        self.assertEqual(got.scope, "shared")
        self.assertAlmostEqual(got.confidence, 0.9)
        self.assertTrue(got.created_at)
        self.assertTrue(got.timestamp)

    def test_private_memory_is_invisible_to_other_agents(self):
        self.assertIsNone(self.store.get(self.private.id, viewer="agent-b"))
        ids = [r.id for r in self.store.list(viewer="agent-b")]
        self.assertNotIn(self.private.id, ids)
        self.assertIn(self.shared.id, ids)

    def test_shared_memory_is_searchable_by_another_agent(self):
        rows = self.store.search("RRF 调参", viewer="agent-b")
        self.assertTrue(rows)
        self.assertEqual(rows[0].id, self.shared.id)

    def test_non_owner_cannot_overwrite(self):
        stolen = MemoryRecord(
            kind="skill",
            title="混合检索调参经验",
            content="被篡改",
            source_agent="agent-b",
            scope="shared",
            confidence=1.0,
            owner="agent-a",
        )
        with self.assertRaises(PermissionError):
            self.store.write(stolen, actor="agent-b")

    def test_owner_update_replaces_content_without_duplicating(self):
        updated = MemoryRecord(
            kind="skill",
            title="混合检索调参经验",
            content="更新后的经验：图邻近默认关闭。",
            source_agent="agent-a",
            scope="shared",
            confidence=0.95,
            owner="agent-a",
        )
        self.store.write(updated, actor="agent-a")
        rows = [r for r in self.store.list(viewer="agent-a") if r.kind == "skill"]
        self.assertEqual(len(rows), 1)
        self.assertIn("图邻近", rows[0].content)

    def test_markdown_mirror_is_write_back_for_git_review(self):
        mirror = Path(self.ws.root / "memories" / "skill" / "agent-a" / (self.shared.id + ".md"))
        self.assertTrue(mirror.exists())
        text = mirror.read_text(encoding="utf-8")
        self.assertIn("source_agent: agent-a", text)
        self.assertIn("scope: shared", text)
        self.assertIn("confidence:", text)
        self.assertIn("type: skill", text)

    def test_private_mirror_lives_in_owner_namespace_only(self):
        mirror = Path(self.ws.root / "memories" / "memory" / "agent-a" / (self.private.id + ".md"))
        self.assertTrue(mirror.exists())
        others = list((Path(self.ws.root / "memories")).rglob("*.md"))
        for path in others:
            if self.private.id in path.name:
                self.assertIn("agent-a", str(path))

    def test_export_is_json_serialisable(self):
        payload = json.dumps([r.to_dict() for r in self.store.list(viewer="agent-a")], ensure_ascii=False)
        self.assertIn("confidence", payload)

    def test_owner_path_traversal_is_rejected(self):
        escaped = MemoryRecord(
            kind="memory",
            title="越界写入",
            content="不应写到 memory root 之外。",
            source_agent="../../escape",
            scope="private",
            owner="../../escape",
        )
        with self.assertRaises(ValueError):
            self.store.write(escaped)
        self.assertFalse((self.ws.root.parent / "escape").exists())

    def test_absolute_owner_path_is_rejected(self):
        escaped = MemoryRecord(
            kind="memory",
            title="绝对路径写入",
            content="不应写到绝对路径。",
            source_agent="/tmp/abs",
            scope="private",
            owner="/tmp/abs",
        )
        with self.assertRaises(ValueError):
            self.store.write(escaped)

    def test_private_mirror_is_owner_only(self):
        mirror = Path(self.ws.root / "memories" / "memory" / "agent-a" / (self.private.id + ".md"))
        self.assertEqual(os.stat(mirror).st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
