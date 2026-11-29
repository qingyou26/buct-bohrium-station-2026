---
name: nanopublication-packing
description: "Package one experiment as a declarative nanopublication: a single falsifiable claim, an evidence array where every item points at a concrete data row / figure-table number / statistic / source, a reproducible method with key parameters, and a confidence level (high/medium/low) with explicit upgrade and downgrade criteria. Trigger on: 纳米出版物, nanopublication, 声明式结果打包, claim evidence method confidence, 把实验结果打包, 每条主张对应可核查证据."
---

# 声明式结果打包

> 赛题：buct-20261126-28（纳米出版物｜声明式结果打包）｜赛道：纳米出版物

# nanopublication-packing

把一条实验结果打包成声明式纳米出版物：1 条可证伪主张配 4 条可核查证据（每条指向数据行、图表编号、统计量与来源），补齐方法要点与结论强度，并用 6 项机器检查与 3 组负向对照证明打包没有空转。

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
