---
id: agent-memory-model
type: decision
title: 统一记忆模型
summary: 记忆分 memory/knowledge/skill 三类，统一带 source_agent、scope、confidence 与时间戳。
tags: [多Agent, 记忆, scope, confidence, 共享]
links: [multi-agent-roadmap, handoff-record]
updated: 2026-12-03
---

# 统一记忆模型：memory / knowledge / skill

## 决策

多个 Agent 共用一套记忆，不再各存一套。记录分三类：`memory` 是过程性事实，`knowledge` 是沉淀下来的领域知识，`skill` 是可复用的操作流程。三类同表存储，用 kind 字段区分。

## 必填字段

| 字段 | 含义 |
|------|------|
| source_agent | 这条记忆是哪个 Agent 写的，用于追溯与责任归属 |
| scope | 作用域，private 仅本人、readonly 全员可读、shared 全员可读写 |
| confidence | 置信度 0 到 1，来自验证程度的量化，低置信记录需要人工复核 |
| timestamp | 创建与更新时间，跨会话、跨 Agent 排序的依据 |

## 隔离规则

- private：只有 owner 能读，别的 Agent 完全看不到。
- readonly：所有 Agent 可读，只有 owner 能改。
- shared：所有 Agent 可读，owner 可更新；他人不能篡改，只能新建自己的记录。

记录在磁盘上按 `memories/<kind>/<owner>/<id>.md` 落盘，目录级隔离加记录级校验，两道防线。

## 为什么这样设计

经验复用是目的，越权是风险。把可见性做成记录字段而不是口头约定，才能在多 Agent 场景下既不丢经验、又不泄露私密笔记。

## 在路线图中的位置

本决策对应阶段 2 多 Agent 共享层：阶段 1 先把个人知识库的检索与引用闭环跑通，阶段 2 才引入共享记忆与交接，阶段 3 再做图谱与记忆融合。阶段 2 交付物就是这套记忆模型、共享库读写、文件级隔离与 handoff 记录，验收标准是两个不同 Agent 查同一库结果一致、经验可复用。
