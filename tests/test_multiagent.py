import json
import unittest

from compiler.pipeline import compile_vault
from handoff.store import HandoffStore
from memory.model import MemoryRecord
from memory.store import MemoryStore
from retrieval.search import HybridRetriever
from tests.support import TempWorkspace


class MultiAgentTest(unittest.TestCase):
    """AC3: two agents share one library, get identical results, reuse experience."""

    def setUp(self):
        self.ws = TempWorkspace()
        self.vault = self.ws.copy_example_vault()
        compile_vault(str(self.vault), self.ws.db_path)
        self.retriever = HybridRetriever(self.ws.db_path)
        self.memories = MemoryStore(self.ws.db_path, root=str(self.ws.root / "memories"))
        self.handoffs = HandoffStore(self.ws.db_path, root=str(self.ws.root / "handoffs"))

    def tearDown(self):
        self.ws.cleanup()

    def test_two_agents_get_byte_identical_search_results(self):
        query = "多 Agent 共享记忆怎么隔离"
        a = [h.as_dict() for h in self.retriever.search(query, k=5)]
        b = [h.as_dict() for h in self.retriever.search(query, k=5)]
        self.assertEqual(json.dumps(a, ensure_ascii=False, sort_keys=True),
                         json.dumps(b, ensure_ascii=False, sort_keys=True))
        self.assertEqual(a, b)

    def test_experience_written_by_one_agent_is_reused_by_another(self):
        skill = self.memories.write(
            MemoryRecord(
                kind="skill",
                title="检索无结果时的排查顺序",
                content="先查分块，再查 BM25 与向量通道，最后才怀疑模型。",
                source_agent="agent-a",
                scope="shared",
                confidence=0.85,
            ),
            actor="agent-a",
        )
        reused = self.memories.search("检索无结果 排查", viewer="agent-b")
        self.assertTrue(reused)
        self.assertEqual(reused[0].id, skill.id)
        self.assertEqual(reused[0].source_agent, "agent-a")

    def test_private_memory_never_leaks_across_agents(self):
        private = self.memories.write(
            MemoryRecord(
                kind="memory",
                title="只属于 agent-a 的草稿",
                content="私密内容：尚未公开的部署密钥位置说明（示例）。",
                source_agent="agent-a",
                scope="private",
                confidence=0.3,
            ),
            actor="agent-a",
        )
        self.assertIsNone(self.memories.get(private.id, viewer="agent-b"))
        self.assertNotIn(private.id, [r.id for r in self.memories.list(viewer="agent-b")])
        self.assertFalse(self.memories.search("部署密钥位置", viewer="agent-b"))

    def test_handoff_carries_context_to_the_next_agent(self):
        snapshot = self.memories.write(
            MemoryRecord(
                kind="knowledge",
                title="阶段 2 验收要点",
                content="双 Agent 一致性、记忆复用、交接可续接。",
                source_agent="agent-a",
                scope="shared",
                confidence=0.9,
            ),
            actor="agent-a",
        )
        record = self.handoffs.create(
            from_agent="agent-a",
            to_agent="agent-b",
            task="阶段 2 收尾",
            summary="记忆层已完成，请接续 MCP 暴露。",
            memory_ids=[snapshot.id],
            knowledge_refs=["references/multi-agent-roadmap.md#c2"],
            vault_fingerprint=self.retriever.fingerprint,
        )
        pending = self.handoffs.list(to_agent="agent-b")
        self.assertEqual([r.id for r in pending], [record.id])
        accepted = self.handoffs.accept(record.id, agent="agent-b")
        self.assertEqual(accepted.status, "accepted")
        restored = [self.memories.get(mid, viewer="agent-b") for mid in accepted.memory_ids]
        self.assertTrue(all(restored))
        self.assertEqual(restored[0].title, "阶段 2 验收要点")


if __name__ == "__main__":
    unittest.main()
