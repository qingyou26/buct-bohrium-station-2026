---
name: abstract-to-intro-rewrite
description: "Rewrite a paper abstract into the opening paragraph of an introduction: delete every quantitative result, keep the problem motivation (domain context, specific problem, gap of prior work), and end with a restrained statement of what this work does. Trigger on: 摘要改写成引言, 摘要改开篇段, turn an abstract into an introduction paragraph, 写引言第一段, drop result details from an abstract."
---

# 把摘要改写成开篇段

> 赛题：buct-20261126-11（引言撰写｜把摘要改写成开篇段）｜赛道：引言撰写

# abstract-to-intro-rewrite

把给定的英文摘要改写成论文开篇第一段：删去全部结果数值、保留问题动机，末句自然引出本文工作。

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
