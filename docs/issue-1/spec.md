# Issue #1 需求文档（Spec）

> 目标分支：`main`（仓库默认分支，未注入 `GRAPE_WORK_BRANCH`）
> 来源：Issue #1 正文 + 附件《从零构建个人 · 团队 · 多 Agent 知识库 —— 学习与落地路线图》+ Spec v1（评论 7376548560）+ 用户澄清（评论 7376867408）

## 1. 目标

在空仓库 `caoxiaole07/mkg-g` 上从零实现一个**个人知识库 + 多 Agent 共享记忆/交接**的最小闭环：

- 知识载体用 **OKF**（目录 + Markdown + YAML frontmatter + `index.md` 单一入口 + git-native）；
- 编译管线参考 **sage-wiki** 的「文档 → 摘要/分块 → 概念 → 互连 wiki」思想，用**轻量 Python 复刻**；
- 检索为**混合检索**：BM25 + 向量，RRF 融合 + 重排，图邻近可选（关闭不退化）；
- 回答**强制引用溯源**，引不出来就明确拒绝作答；
- 存储本地优先：SQLite + 本地向量索引，无外部服务、无网络模型下载；
- 对外接入：**CLI + MCP**（stdio），覆盖 opencode / Claude Code / Codex。

## 2. 范围

### In Scope

阶段 1（个人库 MVP）：

1. OKF vault：目录约定、frontmatter 校验（`type` ∈ concept/howto/reference/decision/metric）、`index.md` 唯一入口、可再生成。
2. 编译管线：结构感知分块（按标题/段落切）、摘要、概念抽取、互连 wiki（frontmatter `links` 解析成图边）、段落 ID 与行号锚点。
3. 混合检索：BM25、向量（本地确定性哈希嵌入 + 领域同义词扩展）、可选图邻近、RRF（k=60）融合、启发式重排。
4. 引用强制：每句答案带 `path#cN`（含行号区间），`mkg show` 可回看原文；无依据时拒绝。
5. CLI 一键启动（仅标准库，无 pip 依赖）+ 固定测试集与 Recall@k / MRR / faithfulness 基线。
6. `tests/`：新功能全覆盖（unittest，零依赖）。

阶段 2（多 Agent 共享层，本期核心增量）：

7. 统一记忆模型：`kind` ∈ memory/knowledge/skill，字段含 `source_agent`、`scope`、`confidence`、`timestamp`。
8. 共享库读写 + 文件级隔离：`private` / `readonly` / `shared` 可见性，落到 `memories/<kind>/<owner>/<id>.md`，git 可 diff。
9. `handoff/`：交接记录（from → to、任务摘要、知识/记忆快照、状态机 created/accepted），可查询、可续接。
10. 按需检索与记忆写回；MCP 工具暴露同一套能力。

### Out of Scope（后置）

- 团队多租户 RBAC / 审计报表（阶段 2 之后）。
- GraphRAG 建图与自我演化自动化（阶段 3）；本期仅保留「可选图邻近」通道且默认关闭。
- 直接 fork Go 版 sage-wiki；不引入 AGPL 的 OpenViking。
- 真实 LLM 生成（本期用抽取式作答，接口预留）。

## 3. 验收标准（对应 Issue AC）

| # | 验收项 | 落地验证 |
|---|--------|---------|
| AC1 | 精确 / 语义 / 跨文档聚合三类问题均命中，答案带可点回原文出处 | `tests/test_eval.py` 三类问题断言命中；`mkg eval` 输出 Recall/MRR/faithfulness |
| AC2 | 知识文件符合 OKF frontmatter 与 `index.md` 单一入口 | `vault.check()` 校验 + `tests/test_vault.py` |
| AC3 | ≥2 个不同 Agent 查同一库结果一致；经验可复用 | `tests/test_multiagent.py`：同库不同 agent 检索结果完全相同；A 写入 shared 技能 B 可检索复用，A 的 private 记忆 B 不可见 |
| AC4 | 本地一键启动说明 + 固定测试集 + 指标基线 | `README.md` 快速开始；`benchmarks/questions.jsonl` + `benchmarks/baseline.json` |
| AC5 | 新增测试覆盖新功能 | 全量 unittest 通过，覆盖 vault/compiler/retrieval/memory/handoff/cli/mcp |

## 4. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 语言栈 | Python 3.10+，仅标准库 | 可离线一键启动；核心增量在记忆/交接层 |
| 存储 | SQLite（索引/记忆/交接元数据）+ Markdown 镜像（OKF / 记忆文件） | 本地优先，git-native，可人工审阅 |
| 向量 | 确定性哈希 n-gram 嵌入（512 维）+ 领域同义词扩展；接口可换 BGE/M3 | 无网络、可复现、测试稳定；生产可插拔 |
| 分块 | 标题-段落结构感知，600 字上限，段落级重叠 | 保留标题上下文，锚点可映射回行号 |
| 融合 | RRF（k=60）+ 启发式重排（覆盖度/短语/向量） | 与 sage-wiki 三通道思想一致，无需训练 |
| 作答 | 抽取式 + 强制逐句引用；低于阈值拒绝 | 无 LLM 也必须能证明「不幻觉」 |
| 隔离 | 记忆记录级 visibility + 目录级 owner 分桶 | 文件级隔离可审计、可 diff |
