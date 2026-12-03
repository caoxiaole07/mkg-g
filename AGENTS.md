# AGENTS.md · mkg 协作约定

本文件是 AI Agent 与人类贡献者的共同约定。改动前先读完本文；与本文冲突的“习惯做法”以本文为准。

## 1. 项目概览与结构

mkg 是一个零依赖（仅 Python 3.10+ 标准库）的本地优先个人/小团队知识库：OKF vault → 编译管线 →
BM25 + 向量（可选图邻近）混合检索 → RRF 融合 + 重排 → 逐句强制引用作答（无依据直接拒答），
并提供多 Agent 共享记忆、handoff 交接、CLI / MCP / HTTP 三种入口。

| 目录 | 职责 |
|------|------|
| `vault/` | OKF 文档层：frontmatter 解析、校验、`index.md` 生成 |
| `compiler/` | 分词、结构分块（标题+段落、行号锚点）、确定性哈希嵌入、编译入库 |
| `retrieval/` | BM25 / 向量 / 图通道、RRF 融合、重排、检索、作答、评测 |
| `memory/` | 统一记忆模型与共享存储（可见性、镜像文件） |
| `handoff/` | Agent 交接记录与状态机 |
| `interfaces/` | `cli.py`（`mkg ...`）、`mcp_server.py`（stdio JSON-RPC）、`http_server.py`（`mkg serve`） |
| `storage.py` | 共享 SQLite schema 与连接 |
| `tests/` | unittest 全量测试（零第三方依赖） |
| `examples/vault/` | 示例语料；`benchmarks/` 固定测试集与指标基线 |
| `docs/issue-N/` | 需求、方案、任务拆解、决策记录 |

## 2. 开发命令

```bash
# 测试（必须全绿）
python3 -m unittest discover -s tests -t .

# 一键演示：初始化 → 编译 → 检索/作答 → 记忆/交接 → 评测 → 全量测试
bash scripts/quickstart.sh

# 本地起 HTTP 服务评估（只读；默认 127.0.0.1，对外需显式 --host 0.0.0.0）
python3 -m interfaces.cli init --vault /tmp/vault --with-samples --db /tmp/mkg.db
python3 -m interfaces.cli compile --vault /tmp/vault --db /tmp/mkg.db
python3 -m interfaces.cli serve --db /tmp/mkg.db --port 8000
```

指标基线（示例 vault，`mkg eval`）：Recall@5 / MRR / faithfulness / answer_rate / refusal_rate 均为 1.000；
负样本必须全部拒答。改动检索或作答逻辑后，需重跑 `eval` 并说明指标变化，不能只看单元测试。

## 3. 代码规范

- **风格**：PEP 8，4 空格缩进，行宽 ≤ 120；模块顶部 `"""docstring"""` 说明职责。
- **类型**：公开函数写类型注解（项目已 `from __future__ import annotations`），返回值明确。
- **命名**：模块/函数 `snake_case`，类 `CapWords`，常量 `UPPER_SNAKE`；测试方法 `test_<行为>_<期望>`。
- **导入顺序**：标准库 → 项目内部模块；禁止引入第三方运行时依赖（`dependencies = []` 是硬约束）。
- **提交信息**：Conventional Commits 风格，带 Issue 号，例如 `feat(#1): 新增 mkg serve HTTP 接口`、
  `fix(#1): 修正拒答阈值`、`test(#1): 补 serve 冒烟测试`。一个提交只做一件事。
- **测试要求**：行为改动必须带测试；先写失败测试再实现（RED → GREEN）；PR 前全量测试必须全绿。
- **范围**：只改与当前 Issue 相关的文件，不顺手重构无关代码，不提交本地脚本/日志/派生产物
  （`_wiki/`、`.mkg/`、`*.db`、`logs/` 已在 `.gitignore`）。

## 4. 安全约定

- 禁止提交密钥、token、凭据、真实个人数据；示例语料只能是可公开的合成内容。
- 一切外部输入（CLI 参数、MCP 请求、HTTP 查询参数/请求体、frontmatter 字段）都要做类型与边界校验，
  不要假设调用方守规矩。
- 文件路径必须规范化并校验根边界（`Path.resolve()` + 相对根目录判断），防目录穿越；
  `memory/` 的 `kind/owner/id` 白名单是既有实现，新增写盘路径要走同样的校验。
- 写盘权限最小化：private 记忆镜像为 `0600`，目录仅 owner 可读写。
- 服务默认绑定 `127.0.0.1`；对外暴露时由部署方显式指定并自行加访问控制，服务保持只读。
- 日志不得包含 token、密钥、完整内部路径等敏感信息；对外错误信息给结论，不泄内部结构。
- 引入新依赖或参考外部项目前先看许可证：AGPL/BSL 等强传染或受限协议默认不引入（本项目的
  OpenViking 取舍见 `docs/issue-1/decisions-log.md`）。

## 5. AI Agent 协作约定

- 改动前先读本文件、`README.md` 与对应的 `docs/issue-N/` 文档，确认需求边界再动手。
- 提交前跑 `python3 -m unittest discover -s tests -t .`，并对本次改动 diff 做一次敏感信息扫描
  （只扫改动范围，不做全历史审计）。
- 不擅自修改无关文件、不重写 git 历史、不直接合并 PR；交付以 PR + 可复现的验证结果为准。
- 结论要与证据一致：测试数字、命令输出、指标基线必须来自真实执行；未验证的能力不能写进交付说明。