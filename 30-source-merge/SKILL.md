---
name: multi-source-merge
description: "Merge several sources that report the same conclusion into one nanopublication: label every source, stratify by experimental conditions, choose a value by explicit rule (weighted mean / interval / exclusion), tabulate numeric differences with attribution, normalize wording to what the data supports, and set confidence to high/medium/low with criteria. Trigger on: 多来源合并, 去重, merge nanopublications, 数值差异, 选值规则, combine sources one claim."
---

# 多来源合并与去重

> 赛题：buct-20261126-30（纳米出版物｜多来源合并与去重）｜赛道：纳米出版物

# multi-source-merge

把三份构造 fixture 来源的同一结论（MXene 改性 PVDF 超滤膜的 HA 截留率 98.6%/98.4%/98.5%）按条件分层、n 加权与区间估计合并成一条纳米出版物，给出选值规则、数值差异表、措辞归一与来源标注。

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
