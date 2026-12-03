---
id: handoff-record
type: reference
title: Handoff 交接记录
summary: 交接记录包含 from/to、任务摘要、记忆与知识快照，以及 created/accepted 状态机。
tags: [handoff, 交接, 多Agent, 快照]
links: [agent-memory-model, multi-agent-roadmap]
updated: 2026-12-03
---

# Handoff 交接记录

交接是多 Agent 协作的断点续传。没有交接记录，下一个 Agent 只能从零开始猜上下文。

## 字段

- from_agent 与 to_agent：谁交给谁，必须都是真实的 Agent 标识。
- task：一句话任务名；summary：交接说明，写清已完成什么、还剩什么。
- memory_ids：本次任务依赖或新产生的记忆编号列表。
- knowledge_refs：相关的 vault 文档锚点，例如 `concepts/rrf-fusion.md#c2`。
- vault_fingerprint：交接时的索引指纹，下游据此判断知识是否已变更。
- status：created 表示已创建待接收，accepted 表示目标 Agent 已接收。

## 状态机

创建时状态是 created，只有 to_agent 本人可以把它改成 accepted；其他人尝试接收会被拒绝。整条记录以 JSON 落盘，git 可 diff，便于审计「谁在什么时候把什么交给了谁」。

## 与记忆的关系

交接只搬指针不搬正文：memory_ids 指向共享记忆，knowledge_refs 指向文档锚点。这样交接记录本身很小，也不会因为复制正文而产生第二份会过期的真相。
