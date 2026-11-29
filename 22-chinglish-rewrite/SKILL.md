---
name: chinglish-abstract-rewrite
description: "Rewrite a Chinglish academic abstract into idiomatic English while preserving every number and conclusion, then present a 5-row before/after table with one reason per change across five distinct problem types (empty opener, passive voice, nominalization, connectors, tense/agreement). Trigger on: 中式英语改写, Chinglish to academic English, 摘要润色, 改写前后对照, polish a Chinese-English abstract."
---

# 中式英语改写

> 赛题：buct-20261126-22（语言润色｜中式英语改写）｜赛道：语言润色

# chinglish-abstract-rewrite

把一段中式英语摘要改写为地道学术英语，保留原意与 5 个数字，输出改写前后对照并标注 5 处主要改动理由（5 类不同问题）。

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
