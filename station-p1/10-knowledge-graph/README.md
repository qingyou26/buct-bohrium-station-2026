# 文献知识图谱构建 · Skill

把一批论文转成可查询、可回查的实体—关系图谱：每个节点和每条边都带原文证据
（论文 / 章节或图表位置 / 原文片段），合并有依据、冲突有记录、查询有子图。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 触发条件、运行契约、7 步流程、异常处理、最小示例、限制 |
| `scripts/kg.py` | 图校验（id 唯一、端点存在、证据齐全、关系在 schema 内、合并有依据、冲突可解析）与 GraphML 导出 |
| `resources/schema.json` | 6 类实体、9 类关系、5 条硬规则 |

## 怎么跑

```bash
# 校验产出
python3 scripts/kg.py validate --graph /app/output/result.json

# 导出可读图
python3 scripts/kg.py export --graph /app/output/result.json --format graphml --out /app/output/graph.graphml
```

`result.json` 至少包含：`case_id`、`status`、`graph.nodes`、`graph.edges`、
`graph.conflicts`、`queries`、`unresolved`、`change_log`。

## 设计要点

1. **先定 schema 再抽取**：关系类型不许中途新增。
2. **先对齐再连边**：别名合并必须有依据（定义句、共享标识、相同化学式），
   证据弱就保留两个节点并写入 `unresolved`——错并比重复更糟。
3. **只连有证据的边**：条件（温度、浓度、规模）写进 `conditions`，方向不能反。
4. **冲突不覆盖**：两篇论文数值矛盾时保留两条边并登记 `conflicts`。
5. **查询必须可解释**：每条查询给出所用子图（节点/边 id），答不了的要说
   “unanswerable”并指出缺哪类关系。

## 限制

- 不做 OCR：无文本层的论文标记为 unreadable，不入图。
- 校验器检查结构与证据存在性，不判断语义对错；建议人工抽检 10% 的边。
- 跨段落的论证需要显式拼装并双重引用，否则会被记为 unresolved。
