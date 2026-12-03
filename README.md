# mkg · 多 Agent 协同的个人知识库

以 **OKF（Open Knowledge Format）** 为知识载体、参考 **sage-wiki** 的编译与三通道检索思想做的轻量 Python 实现：
个人 OKF vault → 编译管线 → BM25 + 向量（可选图邻近）混合检索 → RRF 融合 + 重排 → **强制引用溯源** →
多 Agent 共享记忆（memory / knowledge / skill）与 **handoff 交接**，对外提供 **CLI + MCP + HTTP**。

只依赖 Python 标准库（3.10+），不需要 pip 安装、不需要联网、不需要模型下载，一条命令即可跑通。

## 实现收敛说明

本分支早期还有一套 `mkg/` 单包实现，已在收敛提交中移除（git 历史可查）。取舍依据与验收对比见
[docs/issue-1/decisions-log.md](docs/issue-1/decisions-log.md)，当前目录结构即最终交付形态。当然，
如果你更希望沿用 `mkg/` 单包布局，也可以把本实现整体移到该包内，逻辑与接口不变。

## 快速开始（本地一键）

```bash
git clone <repo> && cd mkg-g

# ① 建你自己的 vault（已存在则跳过；想直接带示例语料就用 --with-samples）
python3 -m interfaces.cli init --vault vault --db .mkg/mkg.db
# 等价于手工执行：cp -r examples/vault/* vault/ 然后 vault index
python3 -m interfaces.cli init --vault vault --with-samples --db .mkg/mkg.db

# ② 校验 OKF + 重新生成唯一入口 index.md
python3 -m interfaces.cli vault check --vault vault
python3 -m interfaces.cli vault index --vault vault

# ③ 编译（文档 → 分块 → 向量 → SQLite 索引）
python3 -m interfaces.cli compile --vault vault --db .mkg/mkg.db

# ④ 检索 / 带引用作答 / 回看原文
python3 -m interfaces.cli search "RRF 的 k 常量默认取多少" --db .mkg/mkg.db
python3 -m interfaces.cli ask   "多 Agent 共享知识库分几个阶段" --db .mkg/mkg.db
python3 -m interfaces.cli show  "concepts/rrf-fusion.md#c2" --db .mkg/mkg.db --vault vault

# ⑤ 评测（固定测试集 → Recall@5 / MRR / faithfulness）
python3 -m interfaces.cli eval --db .mkg/mkg.db --questions benchmarks/questions.jsonl
```

用示例 vault 一次跑完并看全部能力（含记忆与交接）：

```bash
bash scripts/quickstart.sh          # 初始化临时库、编译示例 vault、跑检索/作答/评测，最后跑全量测试
```

安装为命令（可选，需允许本地安装）：

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -e .
mkg search "强制引用" --db .mkg/mkg.db
```

数据库与索引是本地产物（`.mkg/`、`*.db`），已在 `.gitignore` 中排除，不会进版本库。

## 架构

```
OKF vault (Markdown + YAML frontmatter + index.md, git-native)
   │  vault.check / vault.write_index
   ▼
compiler: 结构感知分块(标题+段落, 行号锚点) → 摘要/概念(frontmatter) → 确定性哈希嵌入
   │
   ▼
SQLite: documents / chunks / vectors / memories / handoffs      ← storage.py
   │
   ├── retrieval: BM25 ─┐
   │             向量  ─┼→ RRF(k=60) → 启发式重排 → Hit(path#cN, Lx-Ly)
   │             图邻近┘  (可选，默认关闭，关闭不退化)
   │        └→ answer: 抽句 + 逐句强制引用；无依据直接拒答
   │        └→ evaluate: Recall@k / MRR / faithfulness
   │
   ├── memory: MemoryRecord(kind, source_agent, scope, confidence, timestamp)
   │          共享读写 + 记录级可见性 + 目录级文件隔离 + Markdown 镜像
   └── handoff: HandoffRecord(from→to, task, summary, memory_ids, knowledge_refs, fingerprint)
                JSON 落盘 + created/accepted 状态机
   │
   ▼
interfaces: CLI (mkg ...) ＋ MCP stdio server ＋ HTTP API (mkg serve: /health、/search、/ask)
```

## OKF 约定

- 每个知识文件是 Markdown + YAML frontmatter，必填 `type`（`concept` / `howto` / `reference` / `decision` / `metric`）与 `title`，推荐 `id`、`summary`、`tags`、`links`、`updated`。
- `index.md` 是唯一入口，由 `mkg vault index` 从 frontmatter 生成（幂等、无时间戳）。
- `links` 填写其它文档的 `id`，编译后成为图邻近通道的边。
- frontmatter 只支持扁平键值、行内列表与块列表（刻意不引入 PyYAML）。

示例 vault：`examples/vault/`（9 篇文档，覆盖 OKF、混合检索、RRF、编译管线、引用护栏、记忆模型、路线图、交接记录、指标基线）。

## 检索与引用

| 通道 | 作用 | 实现 |
|------|------|------|
| BM25 | 精确命中：报错码、常量、字段名 | Okapi BM25（k1=1.5, b=0.75），ASCII 词 + CJK bigram |
| 向量 | 语义命中：改写、近义 | 512 维确定性哈希嵌入 + 领域同义词扩展，L2 归一化 |
| 图邻近 | 跨文档补充（可选） | frontmatter `links` 建边，权重 0.5，默认关闭 |

- 融合：RRF `Σ 1/(60 + rank)`；重排：`0.6*归一化RRF + 0.4*(0.6*词覆盖 + 0.25*短语命中 + 0.15*向量分)`。
- 每条结果带 `citation`（`path#cN`）与 `locator`（`path#Lx-Ly`），`mkg show` 直接打开原文行区间。
- 作答逐句引用；命中分数低于阈值或没有句子能挂引用时返回「知识库中没有足够依据回答该问题」，绝不编造。
- faithfulness 的机器判定：句子是引用块的原文子串且引用可解析，才算忠实。

> 语义通道默认用「确定性哈希嵌入 + 同义词表」，是为了离线可复现与测试稳定，**不是** BGE 级别模型。
> 接入真实模型只需实现同签名的 `embed()` 并重编译（嵌入版本参与索引指纹，换模型必须重编译）。

## 多 Agent 共享

统一记忆模型（`memory/model.py`）：

| 字段 | 说明 |
|------|------|
| kind | `memory`（过程事实）/ `knowledge`（领域知识）/ `skill`（可复用流程） |
| source_agent | 写入者，用于追溯 |
| scope | `private`（仅 owner）/ `readonly`（全员可读）/ `shared`（全员可读，owner 可写） |
| confidence | 0~1，来源可信度，低值需复核 |
| created_at / updated_at | 时间戳；`timestamp` 取 updated_at |

隔离有两道：store 层校验（非 owner 覆盖会被 `PermissionError` 拒绝）+ 目录级落盘 `memories/<kind>/<owner>/<id>.md`（git 可 diff、可审计）。同一个 owner 的 `kind+title` 生成稳定 id，重复写入即更新，不会产生同义重复记录。

```bash
python3 -m interfaces.cli memory write --db .mkg/mkg.db --root memories \
  --agent codex --kind skill --title "检索无结果排查顺序" \
  --content "先查分块，再查 BM25 与向量通道，最后才怀疑模型。" \
  --scope shared --confidence 0.9
python3 -m interfaces.cli memory search "排查顺序" --db .mkg/mkg.db --root memories --agent claude
```

交接（`handoff/`）只搬指针不搬正文：记录 `memory_ids`、`knowledge_refs`、`vault_fingerprint`，只有 `to_agent` 本人能 `accept`。

```bash
python3 -m interfaces.cli handoff create --db .mkg/mkg.db --root handoffs \
  --from codex --to claude --task "阶段 2 收尾" --summary "记忆层已完成，请接续 MCP 暴露" \
  --knowledge-refs "references/multi-agent-roadmap.md#c2" --memory-ids mem_xxx
python3 -m interfaces.cli handoff accept --db .mkg/mkg.db --root handoffs --id handoff_xxx --agent claude
```

一致性：检索是纯函数，同一索引指纹 + 同一查询 + 同一参数，不同 Agent 的结果逐字相同（`tests/test_multiagent.py` 断言）。

## MCP 接入

```bash
python3 -m interfaces.mcp_server --db .mkg/mkg.db --vault examples/vault --agent codex
```

stdio + JSON-RPC 2.0（行分隔），工具：`kb_search`、`kb_answer`、`memory_write`、`memory_list`、`memory_search`、`handoff_create`、`handoff_list`、`vault_check`。

MCP 客户端配置示例（Claude Code / Codex / opencode 通用形态）：

```json
{
  "mcpServers": {
    "mkg": {
      "command": "python3",
      "args": ["-m", "interfaces.mcp_server",
               "--db", ".mkg/mkg.db", "--vault", "examples/vault", "--agent", "claude"]
    }
  }
}
```

## HTTP 服务（评估用）

合入前想直接点开看效果，可以起一个只读 HTTP 服务（标准库 `http.server`，零新增依赖）：

```bash
# ① 准备可检索内容（带示例语料；也可换成你自己的 vault）
python3 -m interfaces.cli init --vault /tmp/vault --with-samples --db /tmp/mkg.db
python3 -m interfaces.cli compile --vault /tmp/vault --db /tmp/mkg.db

# ② 启动服务；默认只监听 127.0.0.1，需要对外访问时显式 --host 0.0.0.0
python3 -m interfaces.cli serve --db /tmp/mkg.db --host 127.0.0.1 --port 8000
```

| 接口 | 说明 | 示例 |
|------|------|------|
| `GET /health` | 索引状态：指纹、文档数、块数 | `curl -s localhost:8000/health` |
| `GET /search?q=&k=5` | 混合检索结果，每条带 `path#cN` 引用与 `path#Lx-Ly` 行号 | `curl -s 'localhost:8000/search?q=RRF&k=3'` |
| `GET /ask?q=&k=5` | 抽取式作答：逐句引用；无依据时返回拒答文案 | `curl -s 'localhost:8000/ask?q=RRF+的+k+常量默认取多少'` |
| `GET /` | 极简 HTML 页面，手动输入问题查看 JSON 结果 | 浏览器打开 `http://localhost:8000/` |

- `/search`、`/ask` 同时接受 `POST {"query": "...", "k": 5}`，便于脚本调用。
- 服务**只读**：不写索引、记忆或交接记录；查询上限 500 字符、`k` 上限 20、请求体上限 8 KB。
- 默认绑定 `127.0.0.1` 是为了避免把个人知识库裸奔到公网；部署到临时环境时由部署方显式指定 `--host 0.0.0.0`，并自行加上访问控制。
- 索引为空时 `/health` 返回 `status: "empty_index"`，`/ask` 正常拒答，不会 500。

## 评测基线

固定测试集：`benchmarks/questions.jsonl`（12 题：精确 3 / 语义 3 / 跨文档聚合 2 / 负样本 4），基线：`benchmarks/baseline.json`。

| 指标 | 基线（示例 vault，hybrid，k=5） |
|------|------|
| Recall@5 | 1.000 |
| MRR | 1.000 |
| hit_rate | 1.000 |
| faithfulness | 1.000 |
| answer_rate | 1.000 |
| refusal_rate | 1.000 |

按类型：exact / semantic / aggregate 三组均为 Recall=1.000、MRR=1.000；负样本组必须全部拒答。

> 示例 vault 只有 9 篇文档、测试集就是为它设计的，满分只说明管线在该规模下没有结构缺陷，**不代表真实语料上的表现**。
> 换到自己的 vault 后，先扩充 `benchmarks/questions.jsonl`（标注 `expected_docs`）再跑 `mkg eval`，让数字说话。

## 目录

```
vault/        OKF 文档层（frontmatter 解析、校验、index.md）
compiler/     分词、结构分块、嵌入、编译入库
retrieval/    BM25 / 向量 / 图通道、RRF、重排、检索、作答、评测
memory/       统一记忆模型与共享库
handoff/      交接记录
interfaces/   CLI、MCP server 与 HTTP 服务（mkg serve）
storage.py    共享 SQLite schema
examples/vault  示例 OKF 知识库
benchmarks/   固定测试集与基线
tests/        105 个 unittest（零依赖）
docs/issue-1/ 需求文档、方案设计、任务拆解
bin/mkg       免安装的命令包装
scripts/quickstart.sh  一键演示
```

## 测试

```bash
python3 -m unittest discover -s tests -v
```

## 已知边界

- 单机本地优先：SQLite + 暴力向量扫描，适合个人/小团队量级（万级块以内）；更大规模换向量库即可。
- 语义通道是确定性近似方案，跨语言/深层改写能力弱于 BGE-M3 等模型；接口已预留替换点。
- 阶段 3（GraphRAG 建图、记忆融合与技能沉淀自动化）不做；团队多租户 RBAC 与审计报表后置。
- 未引入 OpenViking（AGPL-3.0），避免许可证传染风险。

## 许可

MIT，见 [LICENSE](LICENSE)。
