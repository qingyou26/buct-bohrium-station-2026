# buct-20261126-23 · 语言润色｜长句拆分与逻辑连接

> 玻尔校园挑战赛·北京化工大学分站｜赛道：语言润色
> https://play.bohrium.com/challenge/buct-20261126-23

## 1. 交付物

交付一份自包含的长句拆分报告：§1 是按题面主题（膜分离）自建并显式标注的示例长句（fixture，构造材料；1 句 72 词，含 which / because / when / so that 4 个从句），§2 是拆成的 4 个短句（按「背景与用途 → 问题与条件 → 直接后果 → 运行代价」重排），§3 是 4 行拆分说明表（每行含拆分位置、拆分理由、所用连接词、逻辑关系；共 because / However / Consequently 3 类连接词，第 3 句以 Such fouling 指代承接而不硬加连接词），§4 列出 5 项可失败的机器检查与 3 组负向对照。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 原句含 4 个从句 | §1 原句 72 词，含 which 非限制性定语从句、because 原因状语从句、when 时间状语从句、so that 结果状语从句 | checks.json → original_clauses |
| 拆成 3-4 个短句 | §2 拆为 4 个编号短句（区间上限），按语义链重排，不改变事实内容 | checks.json → split_sentence_count |
| 补足逻辑连接词 | because 表原因、However 表转折、Consequently 表结果，共 3 类；第 3 句用 Such fouling 指代承接，避免机械连接 | checks.json → connector_variety |
| 保持学术语气 | 保留 PES、cross-flow modules、permeate flux 等术语与客观陈述，不用口语化改写，不增删结论 | checks.json → split_reasons |
| 输出拆分说明 | §3 四行表格：S1–S4 各含拆分位置、拆分理由、所用连接词、逻辑关系 | checks.json → split_reasons |
| 题目未给原文，需显式标注 fixture、不得冒充真实数据 | 首段与 §1 标题双重声明「示例输入（fixture，构造材料，非真实论文原文）」 | checks.json → fixture_labeled |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `original_clauses` | PASS | 4/4 patterns matched |
| 2 | `split_sentence_count` | PASS | 1 matches (expected 1) |
| 3 | `connector_variety` | PASS | 3/3 patterns matched |
| 4 | `split_reasons` | PASS | 4/4 patterns matched |
| 5 | `fixture_labeled` | PASS | 2/2 required items present |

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
skills/long-sentence-splitting.md  Skill 说明
```

## 6. 限制

- fixture 为按题面主题构造的示例长句，不是真实论文原句，膜材料、工况与结论均为示例设定。
- 从句数按显式标记（which / because / when / so that）统计，不含省略 that 的隐性从句；若原句有隐性从句，需人工补标。
- 连接词只覆盖 because / However / Consequently 三类；更细的逻辑关系（如让步、对照）需在说明表中人工注明。
