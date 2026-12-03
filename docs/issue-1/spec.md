# Issue #1 需求文档（Spec）· 多 Agent 协同个人知识库 MVP

## 1. 背景与目标

在空仓库 `caoxiaole07/mkg-g` 上从零构建一个「个人知识库 + 多 Agent 共享记忆/交接」的最小闭环。
知识载体遵循 OKF（Open Knowledge Format）：目录 + Markdown + YAML frontmatter，`index.md`
为唯一入口，git-native；引擎参考 sage-wiki 的「文档 → 摘要 → 概念 → 互连 wiki」编译管线与
BM25 + 向量（+ 可选图邻近）混合检索思想，做轻量 Python 实现。

目标：让多个 Agent 共享同一份长期记忆与知识库，任务开始前可完成上下文协同/交接，
一个 Agent 沉淀的经验可被另一个 Agent 复用，检索结果强制带可回溯源。

## 2. 本期范围（已由用户确认）

- 语言栈：轻量 Python 实现（不整仓 fork Go 版 sage-wiki）。
- 范围：个人知识库 + 多 Agent 共享记忆/交接最小闭环。
- 接入：统一 CLI + MCP。
- 后置（本期不做）：团队多租户 RBAC / 审计报表、GraphRAG、自我演化自动化。

## 3. 功能需求

### 3.1 OKF 知识载体
- `vault/**/*.md`，YAML frontmatter 必含 `type`，取值 `concept/howto/reference/decision/metric`。
- `vault/index.md` 为唯一入口，列出全部知识文件链接。
- 提供 `mkg init` 生成合规骨架，`mkg validate` 校验 frontmatter 与入口。

### 3.2 编译管线
- 读取 vault 文档，按标题/段落做结构感知分块（可配置大小与重叠）。
- 生成摘要、概念标签、互连 wiki（`vault/_wiki/`），并写入 `_build/manifest.json`。
- 每个分块产出稳定可溯源锚点 `文件路径#锚点`。

### 3.3 混合检索与引用
- BM25 稀疏检索 + 向量稠密检索双通道，RRF 融合，token-overlap 重排。
- 向量默认使用零依赖 hashing embedder（可替换为外部模型），保证本地一键启动。
- `mkg search` 返回带 `path#anchor` 引用；`mkg ask` 输出抽取式答案 + 原文引用。

### 3.4 多 Agent 记忆与交接
- 统一记忆模型：`kind ∈ {memory, knowledge, skill}`，`scope ∈ {personal, team, project, agent}`，
  带 `agent/source_agent`、`confidence`、`tags`、`created_at`。
- `mkg memory add/list` 读写共享记忆库；按 agent/scope 隔离与查询。
- `mkg handoff create/list/resume`：交接记录 from→to、任务摘要、知识/记忆快照；
  下游 Agent 可按 to_agent 续接，做到「不失忆」。

### 3.5 统一接入
- CLI：`init/compile/validate/search/ask/memory/handoff/serve`。
- MCP：stdio JSON-RPC server，暴露 `mkg_search`、`mkg_ask`、`mkg_memory_add`、
  `mkg_memory_list`、`mkg_handoff_create`、`mkg_handoff_resume` 工具。

## 4. 非功能需求
- 本地优先、零外部服务，仅依赖 Python 标准库；SQLite 存储元数据/向量/记忆/交接。
- 一键启动：`python -m mkg.cli init && python -m mkg.cli compile && python -m mkg.cli ask ...`。
- 可测试：固定测试集 + Recall/MRR 基线脚本。

## 5. 验收标准
- [ ] 精确/语义/聚合三类问题均可命中，答案带可点回原文的出处。
- [ ] 知识文件符合 OKF frontmatter 与 `index.md` 单一入口约定。
- [ ] ≥2 个 Agent 查询同一库结果一致；一个 Agent 经验可被另一个复用。
- [ ] 提供本地一键启动说明与固定测试集 + Recall/MRR 指标基线。