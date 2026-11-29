# buct-20261126-10 · 引言撰写｜三段式引言与研究缺口

> 玻尔校园挑战赛·北京化工大学分站｜赛道：引言撰写
> https://play.bohrium.com/challenge/buct-20261126-10

## 1. 交付物

三段式引言：第一段说明人工甜味剂作为多齿配体的配位化学背景，第二段评述大环金属识别、稳定常数汇编与甜味剂环境示踪三条脉络并落到研究缺口，第三段给出本文的三条可检验贡献；正文 1095 字符（汉字 881），5 篇引用只以「作者+年份」出现在段内，另附 5 行引用清单（作者/年份/要点/为什么代表）、缺口句标注与「未虚构标题与页码」的真实性声明。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 写成 3 段引言 | INTRO 块内恰好 3 个段落标记：第一段·领域背景、第二段·已有工作与缺口、第三段·本文贡献 | checks.json → three_paragraphs |
| 领域背景 / 已有工作与缺口 / 本文贡献三段式 | 三段分别承担背景（甜味剂是多齿配体）、评述与缺口（三条脉络未交汇）、贡献（三条可检验工作） | checks.json → three_paragraphs |
| 引用 5 篇代表性工作 | 引用清单恰好 5 行：Pedersen 1967、Cram 1974、Lehn 1978、Martell & Smith 1974、Buerge et al. 2009 | checks.json → five_citations |
| 只写作者+年份+要点 | 段内只出现「作者（年份）」；清单列为作者（年份）/要点/为什么代表，不写标题、期刊、页码 | checks.json → citation_years |
| 不得编造文献 | 只选公开可核验的经典工作，answer.md 第四节写明「引用的 5 篇均为公认代表性工作，作者+年份为公开信息，未虚构标题与页码」；机器只核对格式，真实性交 LLM 评审 | checks.json → citation_years |
| 有明确的研究缺口句 | 第二段末句「研究缺口在于：现有工作尚未回答……」；另在缺口句标注节给出缺口层级与不是空缺口的理由 | checks.json → gap_sentence |
| 引言不堆结果数字 | INTRO 段内只有 5 个四位年份，共 20 个数字位；小数、百分号、正负号、比值、带单位数值均为 0 命中 | checks.json → no_result_numbers_in_intro |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `three_paragraphs` | PASS | 3 matches (expected 3) |
| 2 | `five_citations` | PASS | 5 matches (expected 5) |
| 3 | `citation_years` | PASS | 5/5 patterns matched |
| 4 | `gap_sentence` | PASS | 2/2 patterns matched |
| 5 | `no_result_numbers_in_intro` | PASS | 0 matches (expected 0) |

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
skills/three-paragraph-introduction.md  Skill 说明
```

## 6. 限制

- 引用只到「作者+年份」粒度，未给标题与页码，无法仅凭清单直接检索；核验依赖作者—年份与公开学科史，这也是本题「不得编造」约束下的取舍。
- 第 5 篇（Buerge 等 2009）属于环境化学而非配位化学，入选是为了支撑「甜味剂被当作惰性示踪剂」的缺口判断，不代表配位化学脉络。
- 3 组负向对照覆盖全部 5 项检查，但存在连带失败：NC1 同时击穿 gap_sentence，NC2 同时击穿 citation_years；每条对照的 expect_fail 只记主检查。
- 机器检查核对段数、条目数、年份格式、缺口词与数值形态，不判断论证是否成立、引用是否贴切，后者交给 LLM 评审。
- answer.md 中的 HTML 注释（INTRO 块标记）只是机器定位用的脚手架，不属于引言正文。
