# 实现收敛记录

本 Issue 的 `feat/issue-1` 分支上先后存在两套实现：早期提交的 `mkg/` 单包版本，以及当前按 Spec
模块划分（vault / compiler / retrieval / memory / handoff / interfaces）的版本。两者覆盖同一范围，
但目录结构、记忆 `scope` 取值、评测指标（仅 Recall/MRR vs 含 faithfulness）与测试覆盖差异较大。

为避免同一个仓库里长期并存两套实现，本次在早期提交之上收敛为一套：

- 保留当前模块划分与 `examples/vault` 示例库；
- 移除被取代的 `mkg/` 包、其专属测试与 4 篇示例内容（历史仍可在 git 中查阅）；
- 早期实现在评测上只覆盖 Recall/MRR 且每篇文档仅 1 个分块，当前实现补齐 faithfulness、拒答、
  文件级隔离、handoff 接收权限校验与互连 wiki 生成。

判断依据：Spec 的 Acceptance Criteria（三类问题命中 + 可点回原文、OKF frontmatter 与 index.md
单一入口、双 Agent 一致性、固定测试集含 Recall/MRR/faithfulness、新增测试覆盖）与两条实现的
实测结果对比，而不是代码风格偏好。

# 部署验证能力补充（mkg serve）

用户要求在合入前部署可访问服务验证效果，QA 核验当时 head 无任何 HTTP 服务端代码。补最小实现时做了三点取舍：

- **标准库 `http.server` 而非 FastAPI/uvicorn**：项目硬约束是零第三方运行时依赖，部署面要和个人库一样小；
  `ThreadingHTTPServer` 足够支撑评估流量，也避免为一次验证引入 ASGI 依赖与构建步骤。
- **只读三接口（/health、/search、/ask）**：验证目标就是「检索带引用 + 无依据拒答」，写入类能力仍走 CLI/MCP，
  服务端不暴露记忆/交接写接口，减少临时服务被滥用的面。
- **默认绑定 127.0.0.1**：个人知识库内容不适合默认公网可达；对外演示由部署方显式 `--host 0.0.0.0` 并自行加访问控制，
  同时限制查询长度 500 字符、k ≤ 20、请求体 ≤ 8 KB，单请求异常隔离为 500 而不影响进程。

同时补 `init --with-samples`：示例库在 `examples/vault`，此前只能手工复制；该选项按白名单复制示例文档
（跳过 `_wiki/` 等派生产物），保证「一条命令拿到可检索内容」在新环境同样成立。
