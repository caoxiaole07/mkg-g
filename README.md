# mkg · 多 Agent 协同个人知识库（MVP）

以 [OKF（Open Knowledge Format）](https://okf.md) 作为知识载体、参考 sage-wiki 的
「文档 → 摘要 → 概念 → 互连 wiki」编译管线与 BM25 + 向量混合检索思想构建的轻量个人知识库。
多个 Agent 共享同一份长期记忆与知识库，并可在任务开始前完成上下文交接。

- **格式层**：`vault/` 目录 + Markdown + YAML frontmatter，`index.md` 为唯一入口，git-native。
- **编译层**：结构感知分块 → 摘要/概念 → 互连 wiki（`vault/_wiki/`）。
- **检索层**：BM25 + 向量双通道 → RRF 融合 → 重排，结果强制带 `path#anchor` 出处。
- **记忆/交接层**：统一 `memory/knowledge/skill` 模型 + `handoff` 记录，支持 Agent 间复用与续接。
- **接入层**：统一 **CLI + MCP**，零外部服务、仅依赖 Python 标准库。

## 一键启动

```bash
python3 -m mkg.cli init --root . --with-samples   # 创建 OKF vault 与示例知识
python3 -m mkg.cli validate --root .              # 校验 frontmatter 与 index.md
python3 -m mkg.cli compile --root .               # 编译索引（SQLite + manifest + wiki）
python3 -m mkg.cli ask --root . "混合检索怎么融合"  # 带原文引用的回答
```

检索结果示例（引用可回指原文段落 `文件#锚点`）：

```
[1] 混合检索用 BM25 抓精确命中、向量抓语义相近，再用 RRF 融合与重排。
    —— concepts/rag.md#rag
```

## OKF 知识约定

`vault/**/*.md` 的 frontmatter 至少包含：

```yaml
---
type: concept            # concept | howto | reference | decision | metric
title: RAG 与混合检索
tags: [rag, retrieval]
summary: 一句话摘要
---
```

`vault/index.md` 是唯一入口（one index, one truth），所有知识文件都从这里链接。

## CLI

| 命令 | 说明 |
|------|------|
| `mkg init [--with-samples]` | 初始化 OKF vault / `index.md` |
| `mkg validate` | 校验 type 与入口链接 |
| `mkg compile` | 编译分块、向量、互连 wiki、manifest |
| `mkg search "查询" [-k N]` | 混合检索，返回 JSON（含 citation） |
| `mkg ask "问题" [--json]` | 抽取式回答 + 强制引用 |
| `mkg memory add/list` | 共享记忆写入/查询（kind/scope/agent） |
| `mkg handoff create/list/resume` | Agent 交接记录与续接 |
| `mkg serve` | 启动 MCP stdio server |

公共参数：`--root`（默认 `MKG_HOME` 或当前目录）、`--vault`、`--db`。

### 多 Agent 记忆与交接

```bash
# Agent A 沉淀一条团队技能
mkg memory add --kind skill --scope team --agent claude-code \
  --content "排查连接失败先看防火墙与安全组" --tags ops

# Agent A 交办给 Agent B（自动带上 B 可见的共享记忆快照）
mkg handoff create --from-agent claude-code --to-agent codex \
  --task "继续完成检索优化" --summary "编译与检索已就绪"

# Agent B 续接（默认确认最新 open 交接）
mkg handoff resume --agent codex
```

## MCP 接入

`mkg serve` 通过 stdio 提供 MCP 工具，任何 MCP 客户端（opencode / Claude Code / Codex 等）都可统一接入：

- `mkg_search`、`mkg_ask`
- `mkg_memory_add`、`mkg_memory_list`
- `mkg_handoff_create`、`mkg_handoff_resume`

MCP 客户端配置示例（以 opencode `opencode.json` 为例）：

```json
{
  "mcp": {
    "mkg": {
      "type": "local",
      "command": ["python3", "-m", "mkg.cli", "serve", "--root", "/path/to/kb"],
      "enabled": true
    }
  }
}
```

## 架构

```
vault/ (OKF, Git-native)              .mkg/index.db (SQLite)
  ├─ index.md 唯一入口                     ▲
  └─ **/*.md + frontmatter                 │
        │                                  │
        └── compiler ── chunk + embed ─────┘
               ├─ vault/_wiki/  互连 wiki
               └─ .mkg/manifest.json
                         │
   retrieval: BM25 + 向量 → RRF → rerank → path#anchor
                         │
             ┌───────────┼────────────┐
           CLI         MCP stdio    memory/handoff
```

模块：`vault` / `chunking` / `compiler` / `bm25` / `embedding` / `retrieval` /
`memory` / `handoff` / `cli` / `mcp_server`。

## 测试与指标基线

```bash
python3 -m unittest discover -s tests -t . -v
python3 -m tests.metrics_baseline
```

固定测试集给出 `Recall@k` / `MRR` 基线，当前示例库为 `recall@3=1.0, mrr=1.0`。

## 设计边界（本期）

- 默认向量为确定性 hashing embedder（零依赖）；接口可替换为 BGE 等外部模型。
- 团队多租户 RBAC / 审计报表、GraphRAG、自我演化后置。
- 引入 AGPL 依赖（如 OpenViking）前需先做开源合规评估。

更完整的需求与方案见 [`docs/issue-1/spec.md`](docs/issue-1/spec.md) 与
[`docs/issue-1/plan.md`](docs/issue-1/plan.md)。

## License

MIT