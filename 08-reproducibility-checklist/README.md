# buct-20261126-08 · 方法撰写｜可复现性清单补全

> 玻尔校园挑战赛·北京化工大学分站｜赛道：方法撰写
> https://play.bohrium.com/challenge/buct-20261126-08

## 1. 交付物

补全后的方法段把 fixture 已有的信息（动物数量、按体重分层、链脲佐菌素与二甲双胍、剂量与周期、仪器类别、软件名、饲养条件）照实写回，对 fixture 确实没有的五类信息留 6 处显式 TODO（试剂供应商与货号、仪器型号、软件版本、随机化、盲法、数据可用性）。可复现性清单表 10 行：4 项「已补」均可回指 fixture 原文，6 项「待补」均对应 TODO；没有把任何 TODO 改写成看似合理的厂家、型号或版本号。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 补全试剂来源 | 补全段列明链脲佐菌素（分析纯）、二甲双胍、SOD/MDA 试剂盒，供应商与货号留 TODO；清单第 1–2 行区分「名称级别已补」与「供应商待补」 | checks.json → five_elements |
| 补全仪器型号 | 补全段保留高效液相色谱仪与酶标仪的类别，型号与厂商留 TODO；清单第 3–4 行 | checks.json → five_elements |
| 补全软件版本 | 补全段保留 GraphPad Prism 与 SPSS 名称，版本号留 TODO；清单第 5–6 行 | checks.json → five_elements |
| 补全随机化与盲法 | 补全段保留按体重分层，随机化与盲法各留一个 TODO；清单第 7–9 行 | checks.json → five_elements |
| 补全数据可用性 | 补全段末尾写明「数据可用性：TODO（存放位置、获取方式待补）」；清单第 10 行 | checks.json → five_elements |
| 缺失信息标注 TODO 而不虚构 | 补全段恰好 6 处 TODO（…），且不含任何厂商名、型号编号、版本串或随机数字表 | checks.json → todo_markers |
| 禁止把 TODO 写成编造值 | forbidden 黑名单挡住 Sigma-Aldrich、Merck、Agilent、1260、SPSS 26、Prism 9、v1./v2.、随机数字表、Zenodo、figshare 等典型编造值 | checks.json → no_fabricated_values |
| 给出可复现性清单表 | 清单表头为「要素/状态/依据」，10 行同时含「已补」与「待补」两种状态 | checks.json → checklist_table |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `repro_block_length` | PASS | 1 matches (expected 1) |
| 2 | `five_elements` | PASS | 6/6 patterns matched |
| 3 | `todo_markers` | PASS | 6 matches (expected 6) |
| 4 | `no_fabricated_values` | PASS | 13/13 forbidden items absent |
| 5 | `checklist_table` | PASS | 3/3 patterns matched |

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
skills/reproducibility-checklist.md  Skill 说明
```

## 6. 限制

- fixture 方法段为本作品自行构造的示例输入，动物实验与全部条件均为示例设定，不是真实研究；换用真实方法段时替换 FIXTURE 块、重写补全段与清单即可。
- 「能补的补」只针对 fixture 原文已有的信息（试剂名称与级别、仪器类别、软件名、按体重分层、饲养条件）；fixture 没有的供应商、型号、版本、随机化方法、盲法层级、数据存放方式一律 TODO，未作任何推断。
- forbidden 黑名单列的是典型编造值，不是穷举；它证明「未出现这些常见编造」，不能数学上证明「绝无任何编造」。
- repro_block_length 与 checklist_table 未单独设负向对照（对照上限为 3 组），但两者都可被改写打破：删段会跌破 400，删表头或删掉一种状态会使清单检查失败。
