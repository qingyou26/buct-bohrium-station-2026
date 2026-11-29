---
name: long-sentence-splitting
description: "Split one 70–90 word English sentence carrying four or more subordinate clauses into 3–4 short academic sentences, add explicit logical connectors (cause, contrast, result) without changing the facts, and deliver a row-by-row split rationale table (position, reason, connector, logical relation). Trigger on: 长句拆分, split a long sentence, 拆分说明, 逻辑连接词, 学术长句改写."
---

# 长句拆分与逻辑连接

> 赛题：buct-20261126-23（语言润色｜长句拆分与逻辑连接）｜赛道：语言润色

# long-sentence-splitting

把一句含 4 个从句的 72 词英文长句拆成 4 个短句，补足 because / However / Consequently 三类逻辑连接词，保持学术语气，并逐处说明拆分理由与逻辑关系。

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
