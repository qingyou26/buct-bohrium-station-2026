# buct-20261126-15 · 阅读笔记｜从笔记生成汇报提纲

> 玻尔校园挑战赛·北京化工大学分站｜赛道：阅读笔记
> https://play.bohrium.com/challenge/buct-20261126-15

## 1. 交付物

一份自建 fixture 阅读笔记（16:8 限时进食 vs 每日热量限制的 12 周 RCT，84 人）转成的 6 页组会汇报提纲：第 1 页开场问题、第 2 页方法图讲法（按流程—随机与盲法—依从性—统计四步讲）、第 3–5 页三条结果、第 6 页争议点与结论；每页都写明标题、要点、一句口播词与时长，六页时长 1.5+2.0+1.5+1.5+1.5+2.0 = 10.0 min。fixture 已在正文首行声明为构造材料，不是真实研究。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 把一份阅读笔记转成汇报提纲（题面未提供笔记） | 自建 fixture 阅读笔记（§1 问题、§2 方法与样本、§3 三条结果、§4 未决问题、§5 局限），再按 §1–§5 转成提纲；首节声明为构造材料 | checks.json → fixture_declared |
| 提纲 6 页 | 页眉固定为「### 第 N 页｜功能」，N=1..6，共 6 页；页数与 10 分钟拆分一一对应 | checks.json → six_pages |
| 开场问题 | 第 1 页「开场问题」：把研究缺口压成一个可回答的问题（热量对齐后 TRE 是否仍占优） | checks.json → outline_elements |
| 方法图讲法 | 第 2 页「方法图讲法」：先流程、再随机与盲法、再依从性测量、最后统计与主结局，给出讲图顺序 | checks.json → outline_elements |
| 三条结果 | 第 3–5 页分别为「结果一/结果二/结果三」，数值逐字取自 fixture §3（−0.9 kg、−0.7 个百分点、p=0.41/0.52/0.36） | checks.json → outline_elements |
| 一个争议点 | 第 6 页页眉「争议点与结论」，全篇「争议点」只出现一次；页内给出两种对立解释而非两个争议点 | checks.json → single_controversy |
| 结论 | 第 6 页给三条结论：TRE 不优于 CR（−0.9 kg、p=0.14）、体脂率小幅优势未达临床意义、汇报口径「可行但不神奇」 | checks.json → outline_elements |
| 每页给一句口播词 | 六页各一行「- 口播词：…」，每行一句话、可直接照读，不重复要点列表 | checks.json → speaker_per_page |
| 总时长合计约 10 分钟 | 六页时长 1.5+2.0+1.5+1.5+1.5+2.0 = 10.0 min，合计行把加数与和写全 | checks.json → total_10min |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `six_pages` | PASS | 6 matches (expected 6) |
| 2 | `speaker_per_page` | PASS | 6 matches (expected 6) |
| 3 | `outline_elements` | PASS | 6/6 required items present |
| 4 | `single_controversy` | PASS | 1 matches (expected 1) |
| 5 | `total_10min` | PASS | 1/1 patterns matched |
| 6 | `fixture_declared` | PASS | 2/2 required items present |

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
skills/note-to-talk-outline.md  Skill 说明
```

## 6. 限制

- fixture 阅读笔记为自建构造材料（16:8 限时进食 RCT），研究编号、数值与 p 值均为演示设定，不代表任何真实研究或已发表文献。
- 机器检查校验页数、口播词行数、骨架要素、争议点唯一性与合计行，不判断口播词是否真的「一句话」、是否适合口头表达；后者交给 LLM 评审。
- 「约 10 分钟」按六页时长之和 10.0 min 计，未按实际语速逐页计时；口播词长度按 1 分钟余量估算。
- 3 组负向对照分别打掉页数、口播词行数、争议点唯一性三项检查；三条结果的骨架与合计行两项为 contains_all / 固定句式匹配，未单设对照。
