# buct-20261126-16 · 知识图谱｜实体关系三元组抽取

> 玻尔校园挑战赛·北京化工大学分站｜赛道：知识图谱
> https://play.bohrium.com/challenge/buct-20261126-16

## 1. 交付物

对自建示例输入（fixture，钠离子电池正极材料，7 段 13 句 S1–S13）抽出 12 条三元组：关系全部落在 使用/属于/验证/对比 四类闭集内（分别 5/2/3/2 条），每条三元组只挂一个证据句编号（S1–S12），并逐字附上该句原文；同时给出实体归一表与关系统计表（合计 12）。fixture 已显式标注为构造材料，非真实文献数据。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 输出三元组（头实体、关系、尾实体） | 三元组表 12 行，每行 头实体/关系/尾实体 三列齐全；answer.json 的 triples 数组同构 | checks.json → triple_rows |
| 关系限定为 使用/属于/验证/对比 四类 | 12 条关系全部落在闭集内（使用 5、属于 2、验证 3、对比 2），无第五类 | checks.json → relation_domain |
| 四类关系各至少 1 条（不得缺类） | 使用 5、属于 2、验证 3、对比 2，四类均非空 | checks.json → relation_coverage |
| 每条三元组附原文句子作为证据（编号必须真实存在） | 每条唯一证据句编号 S1–S12，且「证据原句」列以同一编号开头并与 fixture 同编号句子逐字一致 | checks.json → evidence_ids |
| 结构化三元组输出 | answer.json 顶层 cid/fixture_sentences/relations/counts/triples，triples 每项含 head/relation/tail/evidence_id/sentence | checks.json → answer_json_keys |
| 关系统计（四类各多少条） | 统计表四类各一行，条数 5/2/3/2、占比 5/12–2/12、合计 12，与三元组表一致 | checks.json → stats_table |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `answer_json_keys` | PASS | 5/5 keys present |
| 2 | `triple_rows` | PASS | 12 matches (expected 12) |
| 3 | `relation_domain` | PASS | 12 matches (expected 12) |
| 4 | `relation_coverage` | PASS | 4/4 patterns matched |
| 5 | `evidence_ids` | PASS | 12 matches (expected 12) |
| 6 | `stats_table` | PASS | 5/5 patterns matched |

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
skills/entity-relation-triples.md  Skill 说明
```

## 6. 限制

- 关系是 使用/属于/验证/对比 四类闭集，无法表达「促进/抑制/导致/来源于」等语义；这类句子在本口径下只能弃抽，S13 即为因此未成边的例子。
- fixture 为自建材料：材料体系（NFM/NVP）与 128/105 mAh/g、92%/85% 等数值均为设定值，不代表任何真实实验或文献结论。
- 「一句一边」口径会漏掉同句内的次要关系（如 S6 的等效电路拟合），这是召回上的主动取舍，已在正文声明。
- 证据一致性检查用正则校验「编号 + 原句首段」匹配，未做逐字 diff；逐字核对由作者人工完成。
