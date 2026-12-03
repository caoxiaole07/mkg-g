---
id: rrf-fusion
type: reference
title: RRF 倒数排名融合
summary: RRF 用 1/(k+rank) 累加各路榜单名次，k 常量默认取 60。
tags: [RRF, 融合, k常量]
links: [hybrid-retrieval]
updated: 2026-12-03
---

# RRF 倒数排名融合

RRF（Reciprocal Rank Fusion）是混合检索的默认融合器。它不看各路分值的绝对大小，只看名次，因此不需要归一化，也不会被某个通道的量纲带偏。

## 公式

对一个候选文档 d，若它在第 i 个通道的排名是 rank_i(d)，则：

    score(d) = Σ 1 / (k + rank_i(d))

k 是平滑常量，业界默认取 60。k 越大，靠前名次的优势越被压平；k 越小，头部结果越突出。60 这个默认值是 TREC 系列评测里长期验证过的稳健选择。

## 实现要点

- 只在命中的通道上求和，未命中的通道不贡献分值。
- 排序必须稳定：分值相同的时候用文档标识做 tie-break，保证同一库、同一查询在不同 Agent 上得到完全一致的顺序。
- RRF 之后仍然要做重排，融合只解决「把谁捞进来」，重排解决「谁排第一」。
