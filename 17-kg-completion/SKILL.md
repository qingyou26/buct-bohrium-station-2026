---
name: graph-completion-conflict
description: "Given an existing small knowledge graph and a paragraph of new material, propose the nodes and edges that can be safely added, then mark every statement that conflicts with the graph (same head and tail but a different relation, or a numeric contradiction) and write the reason for each conflict. Trigger on: 图谱补全, knowledge graph completion with conflict annotation, 冲突标注, 同头尾不同关系, 数值矛盾, 已有图谱与新材料对齐."
---

# 图谱补全与冲突标注

> 赛题：buct-20261126-17（知识图谱｜图谱补全与冲突标注）｜赛道：知识图谱

# graph-completion-conflict

给定一张已有小图谱（8 节点、10 边）与一段新材料，找出可新增的节点与边，并把与现有图谱冲突的条目标出来（同头尾不同关系、数值矛盾），逐条给出冲突原因。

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
