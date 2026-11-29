# buct-20261126-20 · 参考文献｜正文引用与列表对账

> 玻尔校园挑战赛·北京化工大学分站｜赛道：参考文献
> https://play.bohrium.com/challenge/buct-20261126-20

## 1. 交付物

交付一份自包含的对账报告：标注为 fixture 的正文（6 段、20 处引用标记、编号 [1]–[22] 混用）与 22 条文献列表（明确声明为构造数据、非真实文献），由 src/reproduce.py 解析重算后给出三类问题（未被引用 4 条、被多次引用 2 条、编号错位 3 条，合计 9 条）、9 行对账表、22 行编号引用次数统计表（合计 20 次）以及逐条修正建议。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 正文含 20 处引用标记，编号 [1]–[22] 混用 | 六段节选共 20 处 [k] 标记，用到 18 个不同编号（[3]、[8] 各 2 次），非顺序编码 | checks.json → body_and_list |
| 文末 22 条文献列表 | 列表 [1]–[22] 连续无缺号，作者/年份可解析 | checks.json → body_and_list |
| 找出未被引用的条目 | 重算正文 0 次的条目为 [15]、[17]、[20]、[22]，共 4 条 | checks.json → class_counts |
| 找出被多次引用的条目 | [3] 与 [8] 各出现 2 次，共 2 条 | checks.json → class_counts |
| 找出编号错位（正文 [k] 指向的条目与作者/年份不符） | [5] 括注马超/2019 实为 [11]、[12] 括注 Tanaka/2023 实为 [18]、[19] 括注周敏/2016 实为 [9]，共 3 条并给出应改编号 | checks.json → mismatch_evidence |
| 对账表行数与问题总数一致 | 对账表 P01–P09 共 9 行 = 4 + 2 + 3；每行类型、次数与重算结果一致，9 条问题在修正建议中均有处理 | checks.json → table_rows_total |
| 每个编号在正文的出现次数与列表统计一致 | 22 行次数表逐号与正文重算值一致，合计 20 次，无缺号无越界 | checks.json → count_consistency |
| fixture 必须显式声明为构造数据 | 首段“输入性质声明”、第二/三节标题、文末再次声明，共 4 处“（fixture，构造数据，非真实文献）”，并写明 DOI 为 10.5555 示例前缀、不代表任何真实文献 | checks.json → fixture_declared |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `fixture_declared` | PASS | 4 次构造数据声明（需 ≥3），必备表述 4/4 |
| 2 | `body_and_list` | PASS | 正文 20 处标记 / 18 个不同编号 / 列表 22 条 / 两次引用 2 个 |
| 3 | `class_counts` | PASS | 报告 4/2/3/9（未引用/多引/错位/合计）vs 重算 4/2/3/9 |
| 4 | `table_rows_total` | PASS | 对账表 9 行（问题总数 9）；逐行一致 9/9；修正建议覆盖 9/9 |
| 5 | `count_consistency` | PASS | 22 行次数表覆盖 22/22 个编号，合计 20 次（正文 20 处） |
| 6 | `mismatch_evidence` | PASS | 3/3 条错位给出括注作者、列表实际作者与应改编号 |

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
skills/citation-reconciliation.md  Skill 说明
```

## 6. 限制

- 正文与 22 条文献全部为构造数据（fixture），作者、题名、刊名、卷期页码、DOI 均虚构，DOI 使用 10.5555 示例前缀，不代表任何真实文献。
- 错位判定只用“首作者 + 出版年”两个字段，不做题名相似度匹配；作者年份都正确但指向另一篇同年同作者文献的情形检测不出。
- 次数表统计的是“编号被写的次数”，不是“文献被真正阅读的次数”；编号错位改正后各号次数会变化，报告已单列改正后影响。
- 未联网核对任何条目，缺失信息一律不补写。
