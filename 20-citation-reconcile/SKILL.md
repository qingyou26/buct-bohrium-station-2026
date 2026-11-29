---
name: citation-reconciliation
description: "Reconcile in-text citation markers against a reference list: count occurrences per number, find uncited entries, multiply-cited entries and number mismatches (where the author/year annotation disagrees with the entry that number points to), and report a row-per-problem table with the correct number each mismatch should use. Trigger on: 正文引用与列表对账, 引用次数核对, 未被引用条目, 编号错位, citation reconciliation, uncited references."
---

# 正文引用与列表对账

> 赛题：buct-20261126-20（参考文献｜正文引用与列表对账）｜赛道：参考文献

# citation-reconciliation

给定一篇正文的 20 处引用标记（编号 [1]–[22] 混用）与文末 22 条文献列表，用脚本把正文标记与列表条目双向对齐，找出未被引用、被多次引用、编号错位三类问题，输出可逐格复核的对账表与修正建议。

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
