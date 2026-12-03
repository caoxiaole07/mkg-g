---
id: okf-format
type: concept
title: OKF 知识格式
summary: OKF 用目录 + Markdown + YAML frontmatter 表达知识，index.md 是唯一入口。
tags: [OKF, frontmatter, 格式标准]
links: [compile-pipeline]
updated: 2026-12-03
---

# OKF 知识格式

OKF（Open Knowledge Format）不是知识库引擎，而是一套知识打包规范：一个目录的 Markdown 文件加 YAML frontmatter，再加三条规则，就构成整个格式。

## 三条规则

1. `index.md` 是唯一入口（one index, one truth）。任何工具或 Agent 不猜目录结构，先读它再决定去哪。
2. `type` 字段给每个文件打类型。合法取值是 `concept`、`howto`、`reference`、`decision`、`metric` 五种，Agent 按类型选择对应的处理方式。
3. git-native。知识像代码一样 diff、branch、review，并用语义化版本标注演进，不被私有格式锁死。

## 为什么可移植

因为知识就是纯文本，任何人用任何编辑器都能读，任何 Agent 都能直接解析 frontmatter。换 wiki、换检索引擎、换模型，都不需要迁移格式。

## 边界

OKF 只负责「知识长得规整、可移植」，不负责检索、问答、图谱。检索与记忆属于编译层和共享层，二者解耦。
