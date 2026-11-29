---
name: entity-relation-triples
description: "Extract entity-relation triples from a short scientific text with a closed relation set (使用/属于/验证/对比), attach exactly one verbatim evidence sentence to every triple, and prove the extraction with machine checks that fail on out-of-set relations, dangling evidence ids, or a collapsed relation class. Trigger on: 实体关系三元组, knowledge graph triple extraction, 知识图谱抽取, 关系限定四类, 每条三元组附证据句."
---

# 实体关系三元组抽取

> 赛题：buct-20261126-16（知识图谱｜实体关系三元组抽取）｜赛道：知识图谱

# entity-relation-triples

从文本中抽取实体关系三元组（头实体、关系、尾实体），关系限定为 使用/属于/验证/对比 四类，每条三元组附原文句子作为证据。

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
