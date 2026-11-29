# buct-20261126-29 · 纳米出版物｜证据链缺口标注

> 玻尔校园挑战赛·北京化工大学分站｜赛道：纳米出版物
> https://play.bohrium.com/challenge/buct-20261126-29

## 1. 交付物

交付物是一份纳米出版物草案的证据链缺口审查报告：自建草案含 5 条主张（C1–C5），按「可核查数据行、统计检验、图表编号」三要素逐条检查，标出证据不足（C3、C5）、统计缺失（C1、C4）、图表缺失（C2、C4）共 6 处缺口，C4 同时命中两类；每条主张都给出最小补证实验，写明样本量（如 n=6、n=15 点）、同期对照与统计检验（Welch t、单因素/两因素 ANOVA、配对 t），并给出判定阈值。草案在正文显式标注为「示例输入（fixture，构造数据）」。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 给定一份纳米出版物草案 | 第 1 节给出构造草案：体系与方法 + 5 条主张原文，声明为 fixture，不是实测数据 | answer_md §1；checks.json → fixture_declared |
| 逐条检查证据链 | 第 3 节 3.1–3.5 逐条检查，每条列主张原文、现有证据、缺口判定；第 4 节给 5 行检查表 | checks.json → claim_rows、claim_checks |
| 标出证据不足、统计缺失、图表缺失的主张 | C3/C5 证据不足，C1/C4 统计缺失，C2/C4 图表缺失；缺口类型逐条写死在检查表第 3 列 | checks.json → gap_table |
| 给出补证所需的最小实验 | 每条主张一段「最小补证实验（Ck）」，写明样本量、同期对照、统计检验与判定阈值 | checks.json → claim_checks |
| 汇总与逐条一致 | 第 5 节按三类各 2 条汇总（C4 双计），合计 6 处/5 条主张，与第 4 节逐行一致 | checks.json → summary_counts |
| fixture 显式声明为构造数据 | 标题与声明均写「示例输入（fixture，构造数据）」「自建 fixture」「不是实测数据」 | checks.json → fixture_declared |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `claim_rows` | PASS | 5 matches (expected 5) |
| 2 | `claim_checks` | PASS | 5/5 patterns matched |
| 3 | `gap_table` | PASS | 5/5 patterns matched |
| 4 | `summary_counts` | PASS | 4/4 patterns matched |
| 5 | `fixture_declared` | PASS | 3/3 required items present |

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
skills/evidence-gap-audit.md  Skill 说明
```

## 6. 限制

- 审查对象为自建 fixture 草案，全部配方与数值为构造数据，不是真实投稿，审查结论只对该草案成立。
- 判定口径只覆盖证据链三要素（数据行、统计、图表），不评估统计功效、偏倚风险与机制解释是否成立。
- 最小补证实验只给设计与判定阈值，未实际执行；真实补证后需按新数据重新评级。
- 样本量按各组 n=4–6 的筛选级口径给出（α=0.05、功效 0.8 时可检出约 1.6–2 个 SD 的组间差），实施前仍应做功效计算。
