---
name: reproducibility-checklist
description: "Complete a methods paragraph into a reproducibility checklist without inventing anything: fill what the source actually states, mark reagent sources, instrument models, software versions, randomization and blinding, and data availability as TODO when absent, and report each item's status and evidence in a table. Trigger on: 可复现性清单, 方法段补全, reproducibility checklist, TODO 不虚构, 补试剂来源与仪器型号."
---

# 可复现性清单补全

> 赛题：buct-20261126-08（方法撰写｜可复现性清单补全）｜赛道：方法撰写

# reproducibility-checklist

把一段故意缺失试剂来源、仪器型号、软件版本、随机化与盲法、数据可用性的方法段补全为可复现清单：fixture 能确定的照实写，不能确定的标 TODO，绝不虚构。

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
