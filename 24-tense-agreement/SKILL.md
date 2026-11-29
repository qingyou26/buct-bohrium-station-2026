---
name: tense-agreement-proofreading
description: "Proofread a 200-word mixed methods-and-results paragraph in English: fix tense, subject-verb agreement, number and article errors, unify methods and results in the simple past, and deliver an 8-row correction table (original, revised, error type, grammatical basis) with at least three distinct error types. Trigger on: 时态审校, 主谓一致, 语法校对, tense and agreement check, 修改表, proofread a methods paragraph."
---

# 时态与主谓一致审校

> 赛题：buct-20261126-24（语言润色｜时态与主谓一致审校）｜赛道：语言润色

# tense-agreement-proofreading

审校一段 205 词的方法与结果混合英文段落，修正 8 处时态、主谓一致、单复数与冠词问题，输出修改稿并逐条列出原句、改句、问题类型与语法依据。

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
