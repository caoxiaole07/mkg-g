# Issue #1 方案设计（Plan）

## 1. 总体架构

```
vault/ (OKF, Git-native)         .mkg/index.db (SQLite)
   │                                  ▲
   ├─ index.md 唯一入口               │
   ├─ **/*.md + frontmatter           │
   │                                  │
   └── compiler ── chunk/embed ───────┘
          │
          ├─ vault/_wiki/  互连 wiki
          └─ .mkg/manifest.json 编译清单
                    │
     retrieval: BM25 + 向量 → RRF → rerank → path#anchor
                    │
        ┌───────────┼────────────┐
      CLI         MCP stdio     memory/handoff (SQLite)
```

文档层（OKF/Git）与记忆层（SQLite 元数据/向量）解耦；编译与检索、记忆/交接均建立在同一存储上，
CLI 与 MCP 复用同一套服务层。

## 2. 模块划分

| 模块 | 职责 |
|------|------|
| `mkg/config.py` | 根目录/vault/db 路径解析（`MKG_HOME` 可覆盖） |
| `mkg/frontmatter.py` | 零依赖 YAML frontmatter 子集解析/序列化 |
| `mkg/vault.py` | 扫描/校验 OKF 文档，入口 index.md 约定 |
| `mkg/chunking.py` | 结构感知分块与稳定锚点 |
| `mkg/tokenize.py` | 中英文 token（英文词 + CJK 单/双字） |
| `mkg/embedding.py` | HashingEmbedder（默认，零依赖）+ Provider 接口 |
| `mkg/bm25.py` | BM25 稀疏检索 |
| `mkg/store.py` | SQLite：chunks/vectors/memories/handoffs/meta |
| `mkg/compiler.py` | 编译管线：摘要/概念/互连 wiki/manifest |
| `mkg/retrieval.py` | 混合检索 + RRF + 重排 + 引用 |
| `mkg/memory.py` | 统一记忆模型 |
| `mkg/handoff.py` | 交接记录与续接 |
| `mkg/answer.py` | 抽取式答案与引用格式化 |
| `mkg/cli.py` | 命令行入口 |
| `mkg/mcp_server.py` | MCP stdio JSON-RPC server |

## 3. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 语言/依赖 | Python 3.10+，仅标准库 | 一键启动、无外部服务 |
| 知识格式 | OKF Markdown + frontmatter | git-native、任意 Agent 可读 |
| 向量 | 默认 hashing embedder，接口可替换 | 零依赖可运行；后续可接 BGE |
| 融合 | RRF | 无需调权重、稳健 |
| 重排 | token overlap 打分 | 零依赖、可解释，可替换 cross-encoder |
| 存储 | SQLite（向量 JSON 序列化） | 单文件、可迁移 |
| 接入 | CLI + MCP stdio | 覆盖 opencode/Claude Code/Codex |

## 4. 数据模型

- `documents(path, type, title, tags, summary, updated_at)`
- `chunks(id, doc_path, anchor, heading, text, position)`
- `vectors(chunk_id, vector TEXT)`
- `memories(id, kind, scope, agent, content, confidence, tags, created_at)`
- `handoffs(id, from_agent, to_agent, task, summary, snapshot TEXT, status, created_at)`
- `meta(key, value)`（如 schema_version、last_compile）

## 5. 测试策略（TDD seam）

- 公开 seam：`Vault.load/validate`、`chunk_document`、`BM25Index.search`、
  `HybridRetriever.search`、`SQLiteStore` 记忆/交接 API、CLI `main(argv)`、MCP `handle_message`。
- 单元测试覆盖：frontmatter、分块锚点、BM25 精确命中、混合检索引用、记忆多 Agent 复用、
  交接续接、CLI 端到端、MCP tools/call。
- 指标基线：固定问答集计算 Recall@k / MRR（`tests/metrics_baseline.py`）。

## 6. 交付里程碑

1. 编译闭环 + 混合检索 + 引用溯源（个人库 MVP）。
2. 统一记忆模型 + 共享库 + handoff + CLI/MCP + 双 Agent 一致性验收。