# buct-20261126-07 · 方法撰写｜从结果反推方法段

> 玻尔校园挑战赛·北京化工大学分站｜赛道：方法撰写
> https://play.bohrium.com/challenge/buct-20261126-07

## 1. 交付物

Methods 段分三小节：2.1 实验设计（12 周、随机、双盲、安慰剂对照、三臂 1:1:1、120 例、每组 40 例、访视节点）、2.2 统计方法（均数±标准差、单因素方差分析 + Tukey HSD、χ² 检验、双侧 P<0.05）、2.3 伦理声明（伦理委员会批准、赫尔辛基宣言、知情同意、可随时退出）。fixture 的 4 个结果数字（18.4%、11.2%、9.2%、P<0.001）在方法段中出现 0 次，文末给出逐项核对表。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 由结果描述反推方法 | 先给 fixture 结果描述（3 组对照、2 种检验、120 例），再逐项反推为设计参数，不照抄结果数值 | checks.json → methods_block_length |
| 方法段含实验设计 | 2.1 实验设计：12 周、随机、双盲、安慰剂对照、三臂 1:1:1、120 例、每组 40 例、基线及第 4/8/12 周访视 | checks.json → methods_three_parts_ethics |
| 方法段含统计方法 | 2.2 统计方法：均数±标准差、单因素方差分析 + Tukey HSD、χ² 检验、双侧 P<0.05、样本量 120 | checks.json → methods_statistics |
| 方法段含伦理声明 | 2.3 伦理声明：本院伦理委员会审查批准、遵循《赫尔辛基宣言》与 GCP、全部受试者签署知情同意、可随时退出 | checks.json → methods_three_parts_ethics |
| 3 组对照均在 | 安慰剂组、低剂量组、高剂量组三组名称都出现在方法段的实验设计里 | checks.json → methods_three_groups |
| 2 种统计检验均在 | 第一种为单因素方差分析 + Tukey HSD 两两比较，第二种为 χ² 检验，均在 2.2 节 | checks.json → methods_statistics |
| 样本量 120 | 实验设计与统计方法两处写明 120 例、每组 40 例 | checks.json → methods_statistics |
| 不重复结果数字 | 18.4%、11.2%、9.2%、P<0.001 在 METHODS 块内命中 0 次，核对表逐项列明 | checks.json → methods_no_result_numbers |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `methods_block_length` | PASS | 1 matches (expected 1) |
| 2 | `methods_three_parts_ethics` | PASS | 5/5 patterns matched |
| 3 | `methods_three_groups` | PASS | 3/3 patterns matched |
| 4 | `methods_statistics` | PASS | 5/5 patterns matched |
| 5 | `methods_no_result_numbers` | PASS | 0 matches (expected 0) |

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
skills/results-to-methods.md  Skill 说明
```

## 6. 限制

- fixture 结果描述为本作品自行构造的示例输入，全部数值均为虚构，不代表任何真实试验；换用真实结果时替换 FIXTURE 块并重写 Methods 与核对表即可。
- 伦理声明只写「经本院伦理委员会批准、签署知情同意」，未写审批号与试验注册号，因为 fixture 未提供；真实投稿必须补齐这两项，不能由本作品代填。
- 无结果数字检查按题面要求选 4 个代表性 token（两组降幅、不良事件率、P 值）；其余结果数字（4.1%、7.5%、5.0%、P=0.012、P=0.62）同样不在方法段，但未单列 token，扩到 9 个会更严。
- methods_block_length 与 methods_statistics 未单独设负向对照（对照上限为 3 组），但两者都可被改写打破：删段会跌破 360，删 120 或 χ² 会使统计检查失败。
