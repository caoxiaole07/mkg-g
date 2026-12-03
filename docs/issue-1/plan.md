# Issue #1 方案设计（Plan）

## 1. 模块与数据流

```
vault/            OKF 文档层（Markdown + frontmatter + index.md）
  frontmatter.py  YAML 子集解析/序列化（零依赖）
  okf.py          OkfDocument / Vault / check() / write_index()
        │
compiler/         编译管线（sage-wiki 思想的轻量复刻）
  tokenizer.py    ASCII 词 + CJK bigram 分词
  chunker.py      标题-段落结构感知分块（行号可回溯）
  embedder.py     确定性哈希嵌入 + 同义词扩展（可换真实模型）
  pipeline.py     文档 → 分块 → 向量 → SQLite；生成索引指纹
        │
retrieval/        三通道检索 + 融合 + 重排 + 作答
  bm25.py         Okapi BM25（k1=1.5, b=0.75）
  vector.py       余弦相似（向量已归一化）
  graph.py        可选图邻近通道（frontmatter links）
  fusion.py       RRF（k=60）
  rerank.py       启发式重排（覆盖度/短语/向量），可换 cross-encoder
  search.py       HybridRetriever → Hit/Citation（path#cN + 行号）
  answer.py       抽取式作答 + 强制引用 + 拒绝 + faithfulness 校验
  evaluate.py     Recall@k / MRR / faithfulness
        │
memory/           多 Agent 共享记忆层
  model.py        MemoryRecord（kind/scope/confidence/source_agent/timestamp）
  store.py        写入/读取/可见性隔离/检索 + Markdown 镜像
        │
handoff/          Agent 交接
  store.py        HandoffRecord（from→to、任务、快照、状态机）
        │
interfaces/
  cli.py          mkg init|vault|compile|search|ask|show|serve|memory|handoff|eval|mcp
  mcp_server.py   MCP stdio server（initialize/tools/list/tools/call）
  http_server.py  HTTP 评估服务（/health、/search、/ask；只读，标准库 http.server）
        │
storage.py        共享 SQLite 连接与 schema
benchmarks/       固定测试集 + 指标基线
examples/vault/   示例 OKF vault（三类问题语料）
tests/            unittest 全量覆盖
```

数据流（编译）：`vault → OkfDocument[] → chunk[] → embed → docs/chunks/vectors 表 + 索引指纹`
数据流（检索）：`query → [BM25, 向量, (图)] → RRF → 重排 → top-k Hit → 作答（逐句引用）`

## 2. 关键契约（测试 seam）

编码前先钉住这些公开边界，测试只打这些 seam：

1. `Vault.check() -> CheckReport`：`ok`、`errors[]`、`warnings[]`；`write_index()` 幂等。
2. `compile_vault(vault_root, db_path) -> CompiledIndex`：返回 `documents/chunks/dim/fingerprint`。
3. `HybridRetriever.search(query, k=5, graph=False) -> list[Hit]`：`Hit.citation` 形如 `path/to/doc.md#c2`，`Hit.start_line/end_line` 可回原文。
4. `answer(question, retriever) -> Answer`：`Answer.sentences[].citations` 非空（除拒答），`Answer.supported` 表明是否有依据。
5. `MemoryStore.write(record, actor)` / `list(viewer)` / `search(viewer, query)`：可见性由 store 强制。
6. `HandoffStore.create(...)` / `list(to_agent=...)` / `accept(id, agent)`。
7. CLI：`main(argv) -> int`，`--json` 输出可解析，退出码 0 成功 / 2 用法或校验失败。
8. MCP：stdio 行分隔 JSON-RPC，`tools/call` 返回 `{"content":[{"type":"text","text":...}]}`。

## 3. 算法细节

- **分词**：ASCII 词（含数字/`@`/`.`/`-`）保留原样；CJK 连续段产出单字与 bigram；停用词表极小。
- **分块**：解析 `#` 标题层级维护 `heading_path`；块内按空行段落聚合至 600 字上限；跨块重叠以「段落」为单位（默认 1 段），`start_line/end_line` 始终对应真实行号。
- **嵌入**：特征 = 词/bigram + 同义词扩展 + CJK bigram；`tf → 1+log(tf)`；blake2b 哈希到 512 维取符号位；L2 归一化。`EMBEDDER_VERSION` 进索引指纹。
- **BM25**：语料统计在检索时按 DB 内全部分块现算（vault 量级小）；tie-break 用 chunk_id 保证确定性。
- **RRF**：`score(d) = Σ 1/(60 + rank_i(d))`；只在命中通道上求和。
- **重排**：`0.6 * norm(rrf) + 0.4 * (0.6*query_token_coverage + 0.25*phrase_hit + 0.15*vector_sim)`。
- **作答**：命中块按句切分，仅保留含 query token 的句子；每句必须带 citation；top-1 分数低于 `MIN_SUPPORT_SCORE` → 拒答。
- **faithfulness**：逐句校验 citation 指向真实分块且句子文本是该分块原文子串；未带引用或引用不成立计为不忠实。

## 4. 多 Agent 一致性与隔离

- 一致性：检索是纯函数（同库 + 同指纹 + 同参数 → 同结果）；`search` 输出含 `index_fingerprint`，agent 身份不参与打分。测试断言两 agent 结果逐字相同。
- 隔离：
  - `private`：仅 `owner` 可读；
  - `readonly`：所有 agent 可读，仅 owner 可更新；
  - `shared`：所有 agent 可读，owner 可更新；他人写同 id 被拒绝（需新建自己的记录）。
- 目录镜像：`memories/<kind>/<owner>/<id>.md`，frontmatter 记录 `source_agent/scope/confidence/timestamp`，天然文件级隔离，可 git diff 审阅。
- 交接：`handoffs/<id>.json` 记录 `memory_ids[]`、`knowledge_refs[]`、`vault_fingerprint`；`accept` 只允许目标 agent。

## 5. 风险与对策

| 风险 | 对策 |
|------|------|
| 无网络/无模型导致语义通道失效 | 确定性哈希嵌入 + 同义词扩展，测试可复现；接口预留真实 embedding 适配位 |
| 语义召回弱于真实 BGE | 评测基线如实记录；README 标注「本地确定性基线，生产建议换 BGE-M3 后重编译」 |
| 分块锚点与原文行号漂移 | 编译时按行号生成锚点，`mkg show` 直接读原文行区间；文档改动需重编译（指纹变更提示） |
| 多 Agent 越权写 | store 层强制校验 actor==owner；handoff accept 校验 to_agent |
| 一次性范围过大 | 严格阶段 1 → 阶段 2；阶段 3 只留可选图通道 |

## 6. 交付物

代码（7 个模块 + storage）、示例 vault、固定测试集与基线、README 一键启动、`docs/issue-1/{spec,plan,task}.md`、PR。
