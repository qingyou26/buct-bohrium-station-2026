# buct-20261126-21 · 参考文献｜检索式与证据链整理

> 玻尔校园挑战赛·北京化工大学分站｜赛道：参考文献
> https://play.bohrium.com/challenge/buct-20261126-21

## 1. 交付物

交付一份自包含的检索策略与证据链报告：概念拆解表 + 纳排标准（E1–E5 / X1–X5）+ 3 条可直接粘贴执行的检索式（WoS Q1 / Scopus Q2 / CNKI Q3，含 PY=、PUBYEAR、年 BETWEEN 三种时间限定写法）+ 算符清单（6 类算符，次数由脚本从检索式代码块重算核对）+ 筛选流程图（412→325→34→5，逐级可对账）+ 入选文献 A–E 的入选理由与证据要素 + 排除记录 X1–X5 的排除理由。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 数据库 ≥ 2 个 | Web of Science Core Collection、Scopus、CNKI 中国知网，共 3 个数据库，各写 1 条检索式（Q1–Q3） | checks.json → databases_ge2 |
| 检索式必须写全时间范围 | 总时间范围 2015-01-01 至 2026-11-26；Q1 用 PY=(2015-2026)、Q2 用 PUBYEAR > 2014 AND PUBYEAR < 2027、Q3 用 年 BETWEEN ('2015','2026')，三条式内均写死 | checks.json → time_range |
| 布尔算符 ≥ 3 种 | AND / OR / NOT 三类齐全，另加 NEAR/5、短语检索、截词检索，共 6 类；各类实际次数由脚本从检索式代码块重算后与算符清单核对 | checks.json → boolean_operators |
| 检索式真实可执行（字段、布尔、时间限定写全） | 按 WoS 高级检索、Scopus TITLE-ABS-KEY、CNKI 专业检索语法书写，字段标识与限定写进式内，不依赖界面勾选 | checks.json → time_range |
| 整理 5 篇入选文献的入选理由 | 条目 A–E 各给出对齐 E1–E5 的入选理由（≥25 字）与可复核的证据要素字段 | checks.json → five_included |
| 整理排除理由 | 排除记录 X1–X5 共 5 条，每条给出排除阶段、排除理由（≥10 字）与命中的 X1–X5 标准 | checks.json → exclusion_reasons |
| 不得编造真实文献 | A–E 与 X1–X5 显式标注（示例，非真实文献），DOI 统一 10.5555 示例前缀，命中数声明为构造数据，报告多次声明不代表任何真实文献 | checks.json → fixture_declared |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `databases_ge2` | PASS | 3 个数据库（Web of Science Core Collection、Scopus、CNKI 中国知网）+ 3 条检索式，名单与检索式数一致 |
| 2 | `time_range` | PASS | 2015-01-01 至 2026-11-26；3/3 条检索式写全时间限定（PY= / PUBYEAR / 年 BETWEEN） |
| 3 | `boolean_operators` | PASS | 6 类算符：AND 15 / OR 36 / NOT 1 / NEAR 1 / 短语 16 / 截词 5；清单表 6/6 与实算一致 |
| 4 | `five_included` | PASS | 5 篇入选（ABCDE）；入选理由 5/5 条达标（≥25 字）；证据要素 5/5 条 |
| 5 | `exclusion_reasons` | PASS | 5 条排除记录（X1、X2、X3、X4、X5）；排除理由 5/5 条达标（≥10 字且对应 X1–X5） |
| 6 | `fixture_declared` | PASS | 5 处“示例，非真实文献”声明（需 ≥3），必备表述 3/3 |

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
skills/search-strategy-evidence-chain.md  Skill 说明
```

## 6. 限制

- 检索式为真实可执行的表达式，但本报告未联网实际执行；A–E、X1–X5 及 412/325/34/5 等命中数为构造数据（示例，非真实文献），真实执行时数量必然不同。
- 只覆盖 WoS、Scopus、CNKI 三个库，未含 Embase、PubMed、专利库与学位论文库；未做引文追溯（雪球法）与前向引证。
- 入选仅 5 篇，用于演示“检索式—去重—筛选—证据链”闭环，不构成对该领域的完整综述。
- 构造条目的作者、题名、刊名、卷期页码、DOI 全为虚构，DOI 统一使用 10.5555 示例前缀，不得作为真实文献引用。
