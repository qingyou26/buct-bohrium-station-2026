# buct-20261126-25 · LaTeX 排版｜公式与交叉引用修复

> 玻尔校园挑战赛·北京化工大学分站｜赛道：LaTeX 排版
> https://play.bohrium.com/challenge/buct-20261126-25

## 1. 交付物

按题面规格自造 fixture（5 个 equation/align 环境、8 处引用、三类故障），给出修复后代码：5 个 label 互不相同、8 处 \eqref 全部指向已定义 label、align 两行各一个对齐点，并附 8 条问题清单与 8 处引用逐一对账表。未使用 LaTeX 编译器。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 修复编号重复 | 一公式一 label，5 个 label 名互不相同；align 第二行 \nonumber 与第一行共用编号 | checks.json → labels_5 / labels_unique |
| 修复引用未定义 | Re 方程补写 label，8 处引用全部改为指向已定义 label 的 \eqref | checks.json → refs_8 / refs_resolve |
| 修复公式对齐错误 | align 两行各保留一个对齐点，& 统一放到 = 之前使两行等号同列，删去多余注释列 | checks.json → align_consistent |
| 输出修复后代码 | 第 2 节给出可直接放进 document 环境的完整片段 | answer_md §2 |
| 输出问题清单 | 第 3 节 8 条问题清单，逐条给位置、修法、依据 | checks.json → issue_table |
| 8 处引用逐一对账 | 第 4 节 8 行对照表，列出位置、宏、目标 label、目标定义处与修复前后状态 | answer_md §4 |
| 不得声称编译通过（本机无编译器） | 只声称标签/引用自洽，限制写进第 6 节与 limitations | answer_md §6 |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `labels_5` | PASS | 5 matches (expected 5) |
| 2 | `labels_unique` | PASS | 0 matches (expected 0) |
| 3 | `refs_8` | PASS | 8 matches (expected 8) |
| 4 | `refs_resolve` | PASS | 9/9 patterns matched |
| 5 | `align_consistent` | PASS | 2 matches (expected 2) |
| 6 | `issue_table` | PASS | 8 matches (expected 8) |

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
skills/latex-crossref-repair.md  Skill 说明
```

## 6. 限制

- 本机没有 LaTeX 编译器，未实际编译；“可编译”只由标签/引用自洽与 amsmath 基本命令的静态检查间接保证，不构成编译通过的证据。
- 题面称“编号重复”，实际机制是同一 label 被两个公式共用（multiply defined，后定义者覆盖先定义者）；公式计数器本身不会重复发号。
- fixture 是按题面规格自造的样例，不是题面原文，也不代表真实论文节选；换真实片段需按同一流程重做。
- 片段内编号 (1)–(5) 按片段独立编号表述；整篇文档中实际编号由所在章/节的计数器决定，本文不做断言。
- 只覆盖 equation、align 与 \eqref、\ref、\nonumber 的组合；未涉及 split、subequations、hyperref 等其他交叉引用形式。
