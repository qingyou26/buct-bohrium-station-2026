# buct-20261126-22 · 语言润色｜中式英语改写

> 玻尔校园挑战赛·北京化工大学分站｜赛道：语言润色
> https://play.bohrium.com/challenge/buct-20261126-22

## 1. 交付物

交付一份自包含的改写报告：§1 是按题面示例主题构造并显式标注的示例输入（fixture，中式英语、156 词元、含 5 个数字），§2 是 142 词元的地道学术英语改写稿（主动语态、具体动词、无空话），§3 是 5 行改前/改后对照（空话开头、被动转主动、名词化、连接词、主谓一致 5 类问题各 1 行，理由均 ≤25 字），§4 把 5 个数字逐一对应核对，§5 列出 6 项可失败的机器检查与 3 组负向对照。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 把一段中式英语摘要改写为地道学术英语 | 142 词元改写稿：主动语态（We prepared / measured）、具体动词（rejected / delivered / remained）、删除空话与形式主语 | checks.json → abstract_word_range |
| 保留原意与数据 | 3 个核心数据（98.6、23.5、0.87）与 2 个条件数字（0.1、4）逐一对应；fixture 的 3 条结论在改写稿中一一承接，未新增机理或对比结论 | checks.json → abstract_data；key_numbers |
| 输出改写前后对照 | §3 表格 5 行，原句逐字摘自 §1，改句逐字摘自 §2 | checks.json → deliverable_structure |
| 标注 5 处主要改动理由 | 5 行各 1 条理由（均 ≤25 字），类型标签为 5 类互不重复的问题 | checks.json → change_type_coverage |
| 改写稿不得残留中式英语标志短语 | with the development of / more and more / has been paid / the experiment results show / it can be seen that / very important / at home and abroad / In recent years 在 §2 内命中 0 | checks.json → no_chinglish |
| 题目未给原文，需显式标注 fixture、不得冒充真实数据 | answer.md 首段与 §1 标题双重声明「示例输入（fixture，非真实数据）」，并说明数值为示例设定 | checks.json → deliverable_structure |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `abstract_word_range` | PASS | 1 matches (expected 1) |
| 2 | `abstract_data` | PASS | 3/3 patterns matched |
| 3 | `no_chinglish` | PASS | 0 matches (expected 0) |
| 4 | `deliverable_structure` | PASS | 8/8 required items present |
| 5 | `change_type_coverage` | PASS | 5/5 patterns matched |
| 6 | `key_numbers` | PASS | 5/5 numbers present |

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
skills/chinglish-abstract-rewrite.md  Skill 说明
```

## 6. 限制

- fixture 为按题面主题构造的示例输入，不是真实论文摘要，膜材料、测试条件与数值均为示例设定。
- 词数按 [A-Za-z0-9] 词元口径统计（连字符词算 1 个、数字算 1 个、单位符号拆成字母词元），与 Word 的统计结果可能有 ±3 的差异。
- 中式英语标志短语采用 8 类固定黑名单，黑名单之外的洋腔（如 plays an important role）不在机器检查范围，需人工复核。
