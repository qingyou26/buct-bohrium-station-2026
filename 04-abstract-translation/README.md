# buct-20261126-04 · 文献翻译｜摘要中译保持术语一致

> 玻尔校园挑战赛·北京化工大学分站｜赛道：文献翻译
> https://play.bohrium.com/challenge/buct-20261126-04

## 1. 交付物

3 句英文摘要的中文终稿：8 条术语锁定唯一译名，7 处数值与 6 组数值—单位对逐项核验（未换算、未四舍五入），3 句对 3 句、9 个信息单元无增删；13 条禁用写法（11 条同义改写 + 2 条增补性表述）全部缺席。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 译成中文 | 3 句摘要逐句译出，3 句对 3 句，术语与数值按表锁定 | answer.md §3；checks.json → numbers_verbatim（6/6） |
| 术语统一 | 8 条术语各锁定唯一译名，11 条同义改写由禁用写法清单逐条拦截 | checks.json → term_consistency（0 命中） |
| 数字与单位原样 | 7 处数值、6 组数值—单位对逐字保留；mg/day 不改为中文单位，不换算、不取整 | checks.json → numbers_verbatim（6/6）、units_verbatim（6/6） |
| 不增加或删减信息 | 9 个信息单元（I1–I9）逐一在位；未加入疗效判断、安全性结论、临床推荐等原文没有的内容 | checks.json → term_consistency（增补性表述 0 命中）；answer.md §5 |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `numbers_verbatim` | PASS | 6/6 patterns matched |
| 2 | `units_verbatim` | PASS | 6/6 required items present |
| 3 | `term_consistency` | PASS | 13/13 forbidden items absent |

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
skills/abstract-translation-qa.md  Skill 说明
```

## 6. 限制

- units_verbatim 在全文范围核对单位写法；若译文正文漏写某单位而核对表仍列有该行，该检查不会报错——这是把核对表视为交付物一部分的取舍，正文一侧由 numbers_verbatim 的锚点兜底。
- 增补性表述只能拦截清单内的 2 条写法，开放域新增结论无法自动发现，需人工复核 §5。
- 本包方法面向 3 句短摘要；更长段落需先做句对齐，才能逐句核验。
