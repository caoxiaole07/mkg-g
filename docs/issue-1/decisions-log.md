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
