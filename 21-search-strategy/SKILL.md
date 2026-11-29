---
name: search-strategy-evidence-chain
description: "Turn a research topic into a reproducible multi-database search strategy: concept blocks with synonyms, field tags, boolean/proximity/truncation operators, explicit time windows and document-type limits, then build an evidence chain of included records with inclusion reasons and excluded records with exclusion reasons — all fixture data declared as synthetic. Trigger on: 检索式, 检索策略, 布尔逻辑, 证据链, 入选理由, 排除理由, reproducible search strategy, systematic search."
---

# 检索式与证据链整理

> 赛题：buct-20261126-21（参考文献｜检索式与证据链整理）｜赛道：参考文献

# search-strategy-evidence-chain

围绕“纳滤膜抗污染改性”写出 3 个数据库的可复现检索式（字段标识、布尔/位置/截词算符、时间范围、类型与语种限定写全），并整理 5 篇入选文献的入选理由、5 条排除记录与排除理由，形成可逐步复核的证据链。

## 调用

```bash
python3 src/reproduce.py
```


## 最小调用示例（示意输出，非正式案例结果）

```bash
python3 src/reproduce.py
```

示例输出见 `example/answer.md`（本次运行的真实产物，仅作接口示例，不代表平台正式案例的评分）。

## 运行证据

`example/run.log` 是本次运行的逐字 stdout；`trace/trace.jsonl` 是 ARM 步骤轨迹。
