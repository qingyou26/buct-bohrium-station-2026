---
name: glossary-backtranslation-qa
description: "Run a glossary-driven back-translation QA loop on a paragraph: translate EN→ZH with one locked rendering per glossary term, back-translate ZH→EN, align the back-translation against the source sentence by sentence, list every semantic drift (number, plurality, comparison, statistical wording, compound scope) with its impact and a concrete fix, then verify the fixes with a second back-translation. Trigger on: 回译检查, 术语表驱动翻译, back-translation QA, 回译差异, glossary consistency."
---

# 术语表驱动的段落回译检查

> 赛题：buct-20261126-06（文献翻译｜术语表驱动的段落回译检查）｜赛道：文献翻译

# glossary-backtranslation-qa

按题面给定的术语表（attention=注意力，token=词元，benchmark=基准）自建一段英文 NLP 摘要，先译中、再回译英，逐条比较回译与原文的语义差异并给出修正。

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
