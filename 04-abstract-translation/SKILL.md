---
name: abstract-translation-qa
description: "Translate a supplied English abstract into Chinese while locking one rendering per term, keeping every numeral and unit verbatim (no conversion, no rounding), and adding no information. Ship a glossary, a number/unit reconciliation table and an add/omit self-check, backed by checks that fail when a term drifts, a numeral is rewritten, or a unit is converted. Trigger on: 摘要中译, 术语一致翻译, 数字单位原样, translate abstract keep terms, 术语表驱动翻译."
---

# 摘要中译保持术语一致

> 赛题：buct-20261126-04（文献翻译｜摘要中译保持术语一致）｜赛道：文献翻译

# abstract-translation-qa

把题面自带的英文摘要译成中文：8 条术语锁定唯一译名，数字与单位原样照录，不增删信息，并交付术语表、数字/单位逐项核对表与增删自查。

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
