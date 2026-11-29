# buct-20261126-18 · 知识图谱｜从图谱生成可答问题集

> 玻尔校园挑战赛·北京化工大学分站｜赛道：知识图谱
> https://play.bohrium.com/challenge/buct-20261126-18

## 1. 交付物

对自建构造材料（fixture：g-C3N4 光催化产氢体系，8 节点 N01–N08、10 边 E01–E10）生成 6 个可答问题：每题给出「节点 —边→ 节点」路径（边数 2、2、2、2、2、3，全部 ≥1，全部沿边方向正向遍历），答案一律取自节点属性或边的数值列，6 条路径合计覆盖全部 10 条边；另给 2 个不可答问题——X1 缺边（E11：Pt 负载量与产氢速率在 5 wt% 口径下的定量边）、X2 缺节点（N09：比表面积），并逐条说明为什么答不了；最后给出 6 行逐题可答性核验（路径边数 ≥1、端点都在图谱内、答案唯一、结论为可答）。fixture 已在正文首段显式声明为构造材料，非真实文献数据。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 给定一张小图谱（8 节点） | §1.1 逐行列出 N01–N08 共 8 个节点，含类型与关键属性；§1.4 给出规模核验 | checks.json → graph_nodes |
| 给定一张小图谱（10 边） | §1.2 逐行列出 E01–E10 共 10 条边，含头、关系、尾与数值口径；§1.3 给出 7 类关系闭集 | checks.json → graph_edges |
| 生成 6 个可被图谱回答的问题 | §2 给出 Q1–Q6 六个问题，每题附「图谱内答案」列，答案全部来自节点属性或边数值 | checks.json → question_rows |
| 标注每个问题需要走的路径（节点 → 边 → 节点） | §2 路径列用「节点 —边编号→ 节点」写出边序列（边数 2/2/2/2/2/3），§4 再逐题核验边数 ≥1 | checks.json → path_edges |
| 指出 2 个图谱无法回答的问题 | §3 给出 X1（缺边 E11）与 X2（缺节点 N09），缺失项编号均不在图谱内，并逐条给出「为什么答不了」 | checks.json → unanswerable |
| 逐题可答性核验 | §4 给出 V1–V6 六行核验：路径边数、端点是否在图谱内、是否有唯一答案、结论；结论全部为「可答」 | checks.json → verification |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `graph_nodes` | PASS | 8 matches (expected 8) |
| 2 | `graph_edges` | PASS | 10 matches (expected 10) |
| 3 | `question_rows` | PASS | 6 matches (expected 6) |
| 4 | `path_edges` | PASS | 6 matches (expected 6) |
| 5 | `unanswerable` | PASS | 2 matches (expected 2) |
| 6 | `verification` | PASS | 6 matches (expected 6) |

负向对照 3/3 被捕获（详见 `execution/results/checks.json`）。

## 4. 运行方式

```bash
python3 src/reproduce.py
```

仅 Python 标准库，无网络。输出写入 `execution/results/`，stdout 逐字保存在 `execution/run.log`。

## 5. 目录

```
arm_manifest.json          清单（ARM v1.1）
src/reproduce.py           检查脚本
data/answer.md             交付物
data/task.json             检查项与负向对照定义
execution/run.log          运行 stdout
execution/results/         交付物副本与检查报告
characterization.json      量化对比、适用范围、失效模式
trace/trace.jsonl          ARM 轨迹
skills/graph-question-generation.md  Skill 说明
```

## 6. 限制

- 小图谱为本作品自行构造的 fixture（g-C3N4 光催化产氢体系），1.86 mmol·g⁻¹·h⁻¹、4.2%、4.6 倍、1.8 倍等数值均为设定值，问题集与可答性结论只对该图谱成立。
- 图谱关系为 7 类闭集（使用/条件/负载/性能/增强/提升/制约），无法表达「优于」「导致」「来源于」等语义；问题也相应只用闭集内的边来组织。
- 只构造正向路径，未标注反向或多跳聚合（如两跳求交、计数类）问题；这类问题需要额外的查询算子，未纳入本次 6 问。
- 不可答问题只覆盖「缺边」与「缺节点」两类缺口，未覆盖「节点存在但边方向相反」「口径不一致」等更细的不可答情形。
- answer.json 与 answer.md 同源生成，条数一致性由 §0 与 §4 的计数表人工核对；机器检查以 answer.md 的行计数为准。
