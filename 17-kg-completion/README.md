# buct-20261126-17 · 知识图谱｜图谱补全与冲突标注

> 玻尔校园挑战赛·北京化工大学分站｜赛道：知识图谱
> https://play.bohrium.com/challenge/buct-20261126-17

## 1. 交付物

对自建构造材料（fixture：8 节点 / 10 边的 PB-Fe 图谱 + 10 句新材料 M1–M10）做补全与冲突标注：确定性新增 3 个节点（N09 Ar 气氛退火工序、N10 抗坏血酸、N11 200 圈容量保持率）与 7 条边（G01–G07，全部落在 6 类关系闭集内，每条挂唯一依据句 M2–M7）；另有 4 条与图谱冲突的条目——2 条关系冲突（F01 使用 vs 条件、F02 制约 vs 去除）与 2 条数值冲突（F03 145 vs 132 mAh/g、F04 0.1 vs 0.05 mol/L），4 条全部写明冲突类型、图谱现有条目、新材料条目与判定原因。补全后图谱 11 节点 / 17 边，无悬空边。fixture 已在正文首段显式声明为构造材料，非真实文献数据。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 给定一张已有图谱（构造材料为 8 节点、10 边） | §1 逐行列出 8 个节点（N01–N08）与 10 条边（E01–E10），并给出关系闭集与规模核验（无悬空边、无孤立节点） | checks.json → graph_fidelity |
| 给定一段新材料（须可逐句引用） | §2 给出 10 句构造材料 M1–M10，每句独立成行、句首带编号，供新增边与冲突条目引用 | checks.json → material_sentences |
| 找出可新增的节点 | §3 给出 3 个新增节点 N09 / N10 / N11，各附类型、属性、依据句与可连接的边 | checks.json → new_nodes |
| 找出可新增的边 | §4 给出 7 条新增边 G01–G07，每条含头节点、关系、尾节点、数值口径与依据句；7 条落在验收带 5–9 条内 | checks.json → new_edges |
| 标出与现有图谱冲突的条目 | §5.2 给出 4 条冲突（F01–F04）：2 条同头同尾不同关系、2 条同头同关系同尾数值矛盾 | checks.json → conflicts |
| 给出冲突原因 | §5.2 每条冲突的「冲突原因」列给出成文原因（≥6 字），并配 §5.1 判定口径与 §5.3 处置统计 | checks.json → conflict_reasons |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `graph_fidelity` | PASS | 18/18 patterns matched |
| 2 | `material_sentences` | PASS | 10 matches (expected 10) |
| 3 | `new_edges` | PASS | 7 matches (expected 7) |
| 4 | `new_nodes` | PASS | 3 matches (expected 3) |
| 5 | `conflicts` | PASS | 4 matches (expected 4) |
| 6 | `conflict_reasons` | PASS | 4 matches (expected 4) |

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
skills/graph-completion-conflict.md  Skill 说明
```

## 6. 限制

- 两份输入（已有图谱、新材料）均为本作品自行构造的 fixture，材料体系与全部数值为设定值，补全与冲突结论只对该 fixture 成立，不能外推到真实 PB-Fe 体系。
- 关系闭集为 6 类（使用/条件/性能/去除/制约/验证），无法表达「促进」「抑制」「来源于」「优于」等更细语义；落在闭集外的表述一律不成边。
- 数值冲突的 ±3% 容差是 fixture 自定的演示口径，不是行业标准；真实场景需要用同批次重复实验的标准差实测得到。
- 冲突判定只做「同头同尾不同关系」与「同头同关系同尾不同数值」两类，未做跨句推理冲突（例如两条边组合后推出矛盾）与单位换算冲突。
- answer.json 与 answer.md 同源生成，条数一致性由 §6 与 §0 的计数表人工核对；机器检查以 answer.md 的行计数为准。
