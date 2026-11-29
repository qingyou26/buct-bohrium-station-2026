# buct-20261126-14 · 阅读笔记｜多篇对比笔记表

> 玻尔校园挑战赛·北京化工大学分站｜赛道：阅读笔记
> https://play.bohrium.com/challenge/buct-20261126-14

## 1. 交付物

三篇同主题（睡眠不足与认知功能）的 fixture 文献要点：文献 A 为 48 人实验室睡眠限制交叉试验，文献 B 为 1260 人前瞻队列，文献 C 为 126 人随机对照干预；三篇要点均按研究对象/方法/样本量/主要结论/局限五项写齐，再压成 3 行 × 5 列对比表，末段用一段话总结三者共识（睡眠不足损害持续注意、存在剂量—反应）与三处分歧（工作记忆是否受累、效应可逆性、因果强度与切点）。三篇均为自建构造材料，已在正文首行显式声明不是真实文献。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 读三篇同主题文献要点（题面未提供文献） | 自建文献 A/B/C 三篇 fixture，主题统一为睡眠不足与认知功能，每篇按研究对象/方法/样本量/主要结论/局限五项写齐 | checks.json → fixture_declared |
| 输出对比表（一行一篇） | markdown 表恰 3 个数据行，行首以「文献 A｜」「文献 B｜」「文献 C｜」标识 | checks.json → table_three_rows |
| 对比表含研究对象、方法、样本量、主要结论、局限五列 | 表头五列依次为研究对象、方法、样本量、主要结论、局限，五列齐全、顺序固定 | checks.json → table_columns |
| 样本量列给出数字 | 48 人（男女各 24）、1260 人（有效随访 1187 人）、126 人（干预 63 / 对照 63），三行样本量单元均以阿拉伯数字开头 | checks.json → numeric_sample_size |
| 用一段话总结三者共识与分歧 | §三 一整段，先写「三者共识在于」，再写「分歧则集中在三点」，共识 1 条依据、分歧 3 条依据 | checks.json → summary_consensus_divergence |
| 自建材料必须显式声明为 fixture（质量要求，非题面文字） | 正文首行 blockquote 写明「构造材料（fixture）」「不是真实文献，也不是真实测量结果」 | checks.json → fixture_declared |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `table_three_rows` | PASS | 3 matches (expected 3) |
| 2 | `table_columns` | PASS | 5/5 required items present |
| 3 | `numeric_sample_size` | PASS | 3/3 patterns matched |
| 4 | `summary_consensus_divergence` | PASS | 2/2 required items present |
| 5 | `fixture_declared` | PASS | 2/2 required items present |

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
skills/multi-paper-comparison-table.md  Skill 说明
```

## 6. 限制

- 三篇文献均为自建 fixture（睡眠不足与认知功能），作者、机构、数值、置信区间与 p 值均为示例设定，不代表任何真实研究或已发表文献。
- 机器检查只校验行数、列名、样本量是否为数字与总结段两词是否出现，不判断三篇是否真的同主题、结论是否被准确转述；这一层交给 LLM 评审。
- 「一段话」按文本形态要求，机器只能查关键词同一段内是否出现；本作品的总结段为单段，共识与分歧各带具体依据。
- 3 组负向对照分别打掉行数、列名、数字样本量三项结构检查；总结段与 fixture 声明两项为 contains_all 精确匹配，未单设对照，其可失败性由字符串缺失直接决定。
