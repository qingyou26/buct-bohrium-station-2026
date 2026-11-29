# buct-20261126-12 · 引言撰写｜审稿意见驱动的引言修补

> 玻尔校园挑战赛·北京化工大学分站｜赛道：引言撰写
> https://play.bohrium.com/challenge/buct-20261126-12

## 1. 交付物

审稿意见驱动的引言修补：fixture 为自拟初版引言（115 字符）与两条审稿意见（贡献不清晰、与已有工作区分不足）；修改稿 550 字符（475 汉字），把末段改写为三条可检验贡献 + 一句边界，补写表面涂覆／共混／接枝三类路线的局限并以「与上述工作不同」点明差异；另附逐条回应（含改动位置与改动内容）与 2 行修改前后对照表。fixture 已明确标注为示例输入，不是真实稿件。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 给定初版引言（fixture） | BEFORE 块给出 1 段初版引言（115 字符），首行标注为示例输入 | checks.json → each_review_has_change |
| 给定两条审稿意见（贡献不清晰、与已有工作区分不足） | 1.2 节逐字给出两条意见，意见 1 指向「贡献不清晰」，意见 2 指向「与已有工作区分不足」 | checks.json → each_review_has_change |
| 逐条回应 | 两个回应小节分别含「意见原文 / 回应 / 改动位置 / 改动内容 / 如何回应」 | checks.json → each_review_has_change |
| 两条意见各有对应改动 | 意见 1 对应修改稿第 3 段重写（三条贡献 + 边界）；意见 2 对应第 2 段新增三类路线与局限 + 第 3 段首句差异陈述 | checks.json → change_table_rows |
| 输出修改前后对照表 | 对照表 2 行，列为审稿意见 / 改动位置 / 改动内容（修改前 → 修改后）/ 如何回应 | checks.json → change_table_rows |
| 改后引言字数 | 修改稿 550 字符（475 汉字），落在 520–620 字符区间；初版 115 字符 | checks.json → revised_intro_length |
| 每条回应含定位 | 两条回应各写「改动位置：修改稿第 3 段……」与「修改稿第 2 段……」 | checks.json → response_locators |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `each_review_has_change` | PASS | 2/2 patterns matched |
| 2 | `change_table_rows` | PASS | 2 matches (expected 2) |
| 3 | `revised_intro_length` | PASS | 1 matches (expected 1) |
| 4 | `response_locators` | PASS | 2 matches (expected 2) |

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
skills/review-driven-intro-revision.md  Skill 说明
```

## 6. 限制

- fixture 的初版引言与两条审稿意见均为自拟示例，不是真实投稿或真实审稿记录；修改稿中的贡献与边界是写作示例，不含任何实验数据。
- 「改后引言字数」按 REVISED 块内字符计（556 字符、475 汉字），含标点与段间换行、不含块标记；按英文词或纯汉字口径会更短。
- 3 组负向对照覆盖全部 4 项检查，但存在连带失败：NC1 删整个回应小节会同时击穿 response_locators；每条对照的 expect_fail 只记主检查。
- 机器检查只核对回应小节、对照表行数、字数与定位格式，不判断修改是否真正提升论证质量，后者交给 LLM 评审。
- answer.md 中 BEFORE/REVISED 两个 HTML 注释块只是机器定位用的脚手架，不属于引言正文；原题若直接给出现成初版，可替换 BEFORE 块并同步重写回应。
