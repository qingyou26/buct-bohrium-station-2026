# buct-20261126-11 · 引言撰写｜把摘要改写成开篇段

> 玻尔校园挑战赛·北京化工大学分站｜赛道：引言撰写
> https://play.bohrium.com/challenge/buct-20261126-11

## 1. 交付物

开篇段正文 226 字符（208 汉字）、单段，按「领域背景→具体问题→已有做法的不足→本文工作」四句展开；fixture 中的 4 组结果数值（接触角、纯水通量、截留率、通量恢复率）全部删去，末句以「本文」引出研究对象、技术路线、考察范围与克制的预期贡献。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 把摘要改写成论文开篇第一段 | 正文以 OPENING 块给出，单段 226 字符，四句分别是背景、问题、不足、本文工作 | checks.json → single_paragraph |
| 去掉结果细节 | fixture 的 4 组结果数值（72.4°→38.6°、46.2 L·m⁻²·h⁻¹、96.5%、61.3%→89.7%）全部删去，正文中阿拉伯数字命中 0 次 | checks.json → opening_no_result_numbers |
| 保留问题动机 | 保留「表面疏水→蛋白质/多糖吸附沉积→通量衰减、清洗频繁」的因果链，以及「亲水性与选择性难以协同」这一不足 | checks.json → background_elements |
| 末句引出本文工作 | 末句为「本文以聚醚砜纳滤膜为对象，通过表面引发聚合构建两性离子接枝层，考察接枝条件对膜表面性质、分离性能与抗污染行为的影响，以期为长寿命纳滤膜设计提供参考。」 | checks.json → work_lead_in |
| 开篇段 180–260 字 | 226 字符（含标点，不含空白与标记行），其中汉字 208，两种口径都在区间内 | checks.json → opening_length |
| 必含 3 个背景要素 | 领域背景「纳滤膜」、具体问题「膜面吸附」、已有做法不足「亲水性与选择性」，三个要素都在正文内 | checks.json → background_elements |
| 段落数 = 1 | 全文只有正文这一行以汉字开头（标题以 #、表格以竖线、引用以 >、英文摘要以字母开头），正文未被拆段 | checks.json → single_paragraph |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `opening_length` | PASS | 1 matches (expected 1) |
| 2 | `opening_no_result_numbers` | PASS | 0 matches (expected 0) |
| 3 | `work_lead_in` | PASS | 1/1 patterns matched |
| 4 | `background_elements` | PASS | 3/3 patterns matched |
| 5 | `single_paragraph` | PASS | 1 matches (expected 1) |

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
skills/abstract-to-intro-rewrite.md  Skill 说明
```

## 6. 限制

- fixture 摘要为本作品自行构造的示例输入，数值均为虚构，不代表任何真实实验；换用真实摘要时替换 FIXTURE 块并同步重写对照表即可。
- 字数为含标点字符口径（226），汉字口径 208，两者都在 180–260 内；若期刊按英文词计，折算会更短。
- 段落数与背景要素两项检查未单独设负向对照（对照上限为 3 组），但两者都可被改写打破：拆段会使 single_paragraph 计到 2 行，删掉「亲水性与选择性」会使 background_elements 匹配失败。
