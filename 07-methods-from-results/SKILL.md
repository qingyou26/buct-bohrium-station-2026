---
name: results-to-methods
description: "Reverse-engineer a paper Methods section from a result description: state the design (arms, randomization, blinding, sample size), the statistical tests and alpha, and the ethics statement, while keeping every result number out of the methods text. Trigger on: 从结果反推方法, 结果写方法段, write Methods from results, 方法段不重复结果数字, 三组对照方法段."
---

# 从结果反推方法段

> 赛题：buct-20261126-07（方法撰写｜从结果反推方法段）｜赛道：方法撰写

# results-to-methods

由一段含 3 组对照、2 种统计检验、样本量 120 的结果描述反推可直接放入论文 Methods 的方法段：写全实验设计、统计方法与伦理声明，且不重复任何结果数字。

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
