---
name: graph-question-generation
description: "Turn a small knowledge graph into a verified question set: write questions whose answers can be read off the graph, annotate the node → edge → node path for each one, prove every path has at least one edge, and list unanswerable questions with the exact missing edge or node. Trigger on: 图谱生成问题, knowledge graph question generation, 可答问题集, 标注图谱路径, 图谱无法回答的问题."
---

# 从图谱生成可答问题集

> 赛题：buct-20261126-18（知识图谱｜从图谱生成可答问题集）｜赛道：知识图谱

# graph-question-generation

给定一张小图谱（8 节点、10 边），生成 6 个可被图谱回答的问题，为每个问题标注需要走的路径（节点 → 边 → 节点），并指出 2 个图谱无法回答的问题、说明缺的是哪条边或哪个节点。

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
