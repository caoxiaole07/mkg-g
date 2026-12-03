---
type: concept
title: RAG 与混合检索
tags: [rag, retrieval]
summary: RAG 先检索原文片段再生成答案，必须带可回溯源。混合检索用 BM25 抓精确命中、向量抓语义相近，再用 RRF 融合与重排。
---

# RAG 与混合检索

RAG 先检索原文片段再生成答案，必须带可回溯源。混合检索用 BM25 抓精确命中、向量抓语义相近，再用 RRF 融合与重排。
