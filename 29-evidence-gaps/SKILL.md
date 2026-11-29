---
name: evidence-gap-audit
description: "Audit a nanopublication draft claim by claim against a three-part evidence chain (checkable data row, statistical test, figure number), label each claim as insufficient-evidence / missing-statistics / missing-figure, and specify the minimal follow-up experiment with sample size, control and statistical test. Trigger on: 证据链缺口, 纳米出版物审查, 证据不足 统计缺失 图表缺失, audit nanopublication evidence, 补证实验设计."
---

# 证据链缺口标注

> 赛题：buct-20261126-29（纳米出版物｜证据链缺口标注）｜赛道：纳米出版物

# evidence-gap-audit

逐条审查一份构造 fixture 纳米出版物草案的 5 条主张，按「数据行—统计检验—图表编号」三要素标出证据不足、统计缺失、图表缺失三类缺口，并为每条主张给出含样本量、对照与统计检验的最小补证实验。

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
