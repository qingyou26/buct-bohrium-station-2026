# buct-20261126-06 · 文献翻译｜术语表驱动的段落回译检查

> 玻尔校园挑战赛·北京化工大学分站｜赛道：文献翻译
> https://play.bohrium.com/challenge/buct-20261126-06

## 1. 交付物

以自建 fixture（5 句，显式标注为合成文本）为对象：3 个术语各出现 3 次并统一译名；首译→回译后列出 4 条语义差异（单复数丢失、静态比较变动态改进、统计含义漂移、复合定语关系丢失），逐条给出修正，并用二次回译验证修正生效。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 按给定术语表统一译名 | attention=注意力、token=词元、benchmark=基准，各 3 次全部统一；每个术语 1 条同义改写被拦截 | checks.json → glossary_terms（6/6）、term_lock（0 命中） |
| 自建一段英文摘要 | §1 自建 5 句 fixture 并显式标注「合成文本、非真实数据」，指标数值均声明为设定值 | answer.md §1；data/en_abstract.md |
| 先译成中文 | §3 首译 5 句对 5 句，术语与数值按术语表落位 | answer.md §3；checks.json → glossary_terms（术语与数值在位） |
| 再回译成英文 | §4 由首译逐句直译回英文，保留原句式与术语，不借原文润色 | answer.md §4；checks.json → diff_rows（比对对象为 §4 回译与 §1 原文） |
| 比较回译与原文的语义差异，列出差异点并修正 | §5 差异表 4 条（D1–D4），每条含差异类型、语义影响、修正措施；§6 终稿、§7 二次回译复核修正生效 | checks.json → diff_rows（4 行，要求 ≥3） |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `glossary_terms` | PASS | 6/6 required items present |
| 2 | `term_lock` | PASS | 3/3 forbidden items absent |
| 3 | `diff_rows` | PASS | 4 matches (expected 4) |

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
skills/glossary-backtranslation-qa.md  Skill 说明
```

## 6. 限制

- fixture 为自建合成文本，其数值与结论不对应任何真实实验；本包只验证「译—回译—比对—修正」流程，不产出可引用的实验结果。
- 差异判定依赖译者对英文语义的判读；D1–D4 是本次实际检出的全部差异，不宣称穷尽。
- diff_rows 只核对差异表行数，不能判断每条差异是否成立；条目质量仍需人工复核 §5。
