# Issue #1 任务拆解（Task）

> TDD 顺序：每个切片先提交失败测试（`test(...)`），再提交最小实现（`feat(...)`）。

| # | 切片 | 测试 seam | 提交 |
|---|------|-----------|------|
| T1 | 项目脚手架 + 需求/方案/任务文档 | — | `docs(#1)` / `chore(#1)` |
| T2 | OKF frontmatter 解析 + vault 校验 + index.md 生成 | `Vault.check()` / `write_index()` | `test(#1)` → `feat(#1)` |
| T3 | 编译管线：分词、结构感知分块、嵌入、入库、指纹 | `compile_vault()` | `test(#1)` → `feat(#1)` |
| T4 | 混合检索：BM25 + 向量 + 可选图 + RRF + 重排 | `HybridRetriever.search()` | `test(#1)` → `feat(#1)` |
| T5 | 强制引用作答 + 拒答 + faithfulness 校验 | `answer()` / `verify_faithfulness()` | `test(#1)` → `feat(#1)` |
| T6 | 评测：固定测试集（精确/语义/聚合）+ Recall/MRR/faithfulness | `evaluate()` / `mkg eval` | `test(#1)` → `feat(#1)` |
| T7 | 统一记忆模型 + 共享库 + 文件级隔离 | `MemoryStore.write/list/search` | `test(#1)` → `feat(#1)` |
| T8 | Handoff 记录 + 状态机 + 快照 | `HandoffStore.*` | `test(#1)` → `feat(#1)` |
| T9 | CLI（init/check/compile/search/ask/show/memory/handoff/eval） | `cli.main()` | `test(#1)` → `feat(#1)` |
| T10 | MCP stdio server + 双 Agent 一致性/复用验收 | `mcp_server` / 一致性断言 | `test(#1)` → `feat(#1)` |
| T11 | 示例 vault + README 一键启动 + 基线数据 | `mkg eval` 输出 | `docs(#1)` |
| T12 | 自审查 + PR + A2A QA | — | — |

## 验收执行清单

```bash
python3 -m unittest discover -s tests -v
python3 -m interfaces.cli vault check --vault examples/vault
python3 -m interfaces.cli compile --vault examples/vault --db .mkg/mkg.db
python3 -m interfaces.cli search "RRF 的 k 常量取多少" --db .mkg/mkg.db
python3 -m interfaces.cli ask "多 Agent 共享知识库需要哪几个阶段" --db .mkg/mkg.db
python3 -m interfaces.cli eval --db .mkg/mkg.db --questions benchmarks/questions.jsonl
```
