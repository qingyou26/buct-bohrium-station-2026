# buct-20261126-13 · 阅读笔记｜一页纸结构化笔记

> 玻尔校园挑战赛·北京化工大学分站｜赛道：阅读笔记
> https://play.bohrium.com/challenge/buct-20261126-13

## 1. 交付物

一页纸结构化笔记：8 条（问题 1、方法 1、结果 3、局限 2、延伸方向 1），每条末尾标注 (§1)–(§6)；另附 fixture 材料（正文 645 字，§1–§6 六个编号段落）与 8 行「结论 → 来源段落 → 原文佐证句」映射表，佐证句均为 fixture 原文逐字摘录。fixture 为自建示例输入，已在正文首行声明，不是真实数据。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 读给定材料（含研究问题、方法、主要结果、局限） | 题面未提供材料，自建 §1–§6 fixture（正文 645 字，含 ZIF-8/Pebax 膜的具体数值），并在正文首行标注「示例输入（fixture）、非真实数据」 | checks.json → section_headings |
| 笔记含「问题」 | 1 条问题，末尾标注 (§1) | checks.json → citation_marks |
| 笔记含「方法」 | 1 条方法，末尾标注 (§2) | checks.json → citation_marks |
| 笔记含「三条主要结果」 | 结果 1–3 各 1 条，各带 fixture 原始数值（1850 GPU / 34.2 / 7.0%） | checks.json → results_quantified |
| 笔记含「两条局限」 | 局限 1–2 共 2 条，逐条对应 §6 的 (1)(2)（二元气+0.3 MPa；720 h 加速+SEM 仅测前采集） | checks.json → limitation_count |
| 笔记含「一条可延伸方向」 | 延伸方向 1 条：SO₂ 混合气 + 2000 h + 测试前后 SEM/XPS，由两条局限直接推出 | checks.json → citation_marks |
| 每条结论标注来源段落 | 8 条结论均以 (§N) 结尾，N ∈ 1..6，且段号与 fixture 一致；另附映射表给出原文佐证句 | checks.json → citation_marks |
| 一页纸篇幅 | 全文 1430 汉字（fixture + 笔记 + 映射表），笔记本体 270 汉字，单页可读完 | checks.json → doc_length |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `section_headings` | PASS | 6/6 required items present |
| 2 | `note_eight_items` | PASS | 8/8 required items present |
| 3 | `citation_marks` | PASS | 8/8 patterns matched |
| 4 | `results_quantified` | PASS | 3/3 patterns matched |
| 5 | `limitation_count` | PASS | 2 matches (expected 2) |
| 6 | `doc_length` | PASS | 1430 cjk (allowed 1250..1700) |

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
skills/structured-reading-note.md  Skill 说明
```

## 6. 限制

- fixture 是自建示例输入（MOF 混合基质膜 CO₂/N₂ 分离），其中数值与结论仅用于演示笔记方法，不代表任何真实实验或已发表文献。
- 机器检查校验条数、段号、数值是否出现，不判断笔记内容是否偏题或是否漏读材料要点；后者交给 LLM 评审。
- 「一页纸」按汉字数（1250–1700）与条目数（8 条）约束，不渲染真实 PDF 单页。
