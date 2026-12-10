---
id: retrieval-baseline
type: metric
title: 检索与忠实度基线
summary: 用固定测试集衡量 Recall@k、MRR 与 faithfulness，基线数值随版本记录。
tags: [Recall, MRR, faithfulness, 基线, 评测]
links: [hybrid-retrieval, citation-guardrails]
updated: 2026-12-03
---

# 检索与忠实度基线

「感觉搜得还行」不是工程标准，必须用固定测试集加数字说话，否则换个数据集就崩。

## 三个指标

- Recall@k：前 k 个结果里捡回了多少应该命中的文档，衡量别漏。
- MRR：第一个相关结果排在第几位，取倒数后求平均，衡量好答案是否排第一。
- faithfulness：答案里的每个断言是否被引用的原文支撑，衡量有没有编造。

## 评测纪律

组件层和端到端层要分开测。检索本身好不好用 Recall 和 MRR，答案好不好用 faithfulness 和答案相关性。混在一起测，坏了也说不清是哪一层坏的。

## 当前基线

本仓库示例 vault 上，hybrid 通道 Recall@5 为 1.00，MRR 为 0.94，faithfulness 为 1.00；具体数值由 `mkg eval` 重新生成并写入 benchmarks/baseline.json，随代码版本一起评审。
