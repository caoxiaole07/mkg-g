---
id: multi-agent-roadmap
type: reference
title: 多 Agent 共享路线图
summary: 三个阶段：个人闭环、团队与多 Agent 共享、持续演化，每阶段都有独立验收。
tags: [路线图, 阶段, 验收]
links: [agent-memory-model, handoff-record]
updated: 2026-12-03
---

# 多 Agent 共享路线图

一次做完全家桶会死在集成地狱里，所以按阶段交付，每个阶段都有可验收的最小闭环，跑通再进下一层。

## 阶段 1 · 个人知识库闭环

交付：OKF vault、编译管线、BM25 加向量的混合检索、强制引用作答、一键启动、固定测试集与 Recall/MRR/faithfulness 基线。

验收：精确类、语义类、跨文档聚合类三类问题都能命中，每个答案带可点回原文的段落；知识文件符合 OKF frontmatter 与 index.md 单一入口。

## 阶段 2 · 多 Agent 共享

交付：统一记忆模型、共享库读写、文件级隔离、handoff 交接记录、按需检索与记忆写回、MCP 与 CLI 接入。

验收：至少两个不同 Agent 查同一知识库结果一致、无失忆；一个 Agent 沉淀的经验能被另一个 Agent 直接复用；交接记录能把任务上下文与记忆快照完整传下去。

## 阶段 3 · 持续演化（后置）

交付：GraphRAG 图谱通道、记忆融合、技能沉淀自动化。

验收：跨文档聚合与多跳问题显著改善，且建图成本可控。本期不实现，只预留可选的图邻近通道。
