---
name: reference-normalization
description: "Normalize a messy reference list to GB/T 7714 numeric style: fix field order and punctuation, deduplicate only on identical DOI or identical title, and flag entries missing volume/issue/pages/DOI without inventing data. Trigger on: 参考文献格式统一, GB/T 7714, 查重合并, reference dedup, 缺失卷期页码."
---

# 格式统一与查重

> 赛题：buct-20261126-19（参考文献｜格式统一与查重）｜赛道：参考文献

# reference-normalization

把 12 条格式混乱的参考文献统一为 GB/T 7714 数字顺序制，按 DOI 或题名完全一致合并重复条目，并逐条标出缺卷期、页码、DOI 的字段。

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
