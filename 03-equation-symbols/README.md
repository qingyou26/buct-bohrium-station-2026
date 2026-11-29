# buct-20261126-03 · 阅读解析｜公式与符号表复核

> 玻尔校园挑战赛·北京化工大学分站｜赛道：阅读解析
> https://play.bohrium.com/challenge/buct-20261126-03

## 1. 交付物

4 页构造样张的复核报告：12 个行间公式（编号 (1)–(12)）全部抽出，编号连续、文本逐字一致、页码正确（p1=3、p2=4、p3=3、p4=2）；符号表 30 个已识别符号（含义取自样张文末 Symbols 段，首次出现公式 1–12）+ 2 个用无 ToUnicode 的 Symbol 字体排印的符号，标注 unidentified（原始字节 0xE1、0xF2），识别率 30/32 = 93.8%。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 抽出全部公式 | 12/12，文本与样张逐字一致（[U1]/[U2] 为未识别字形的占位） | checks.json → equations_complete |
| 抽出编号 | 编号取自右对齐 (n)，1–12 连续、无重复 | checks.json → equations_complete |
| 所在页 | 逐公式页码与逐页分布 p1=3、p2=4、p3=3、p4=2 | checks.json → equation_pages |
| 符号表（符号/含义/首次出现位置） | 30 个已识别符号；含义取自文末 Symbols 段原文，首次出现按公式编号扫描 | checks.json → symbols_complete |
| 无法识别的符号如实标注 | 2 个（字节 0xE1、0xF2）标 unidentified，给页码与所在公式，不给猜测字形 | checks.json → unidentified_marked |
| 统计 | 12 公式 / 32 符号 / 30 已识别 / 2 unidentified / 识别率 93.8%，与表格逐项自洽 | checks.json → stats_consistent |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `equations_complete` | PASS | 12/12 编号匹配，12/12 文本逐字一致 |
| 2 | `equation_pages` | PASS | 12/12 页正确；分布 p1=3 p2=4 p3=3 p4=2 |
| 3 | `symbols_complete` | PASS | 30/30 符号在表中，0 个含义或首次出现编号不符 |
| 4 | `unidentified_marked` | PASS | 2 个 unidentified；字节/页码/公式 一致；已猜字形 0 个 |
| 5 | `stats_consistent` | PASS | 公式 12、符号 32、已识别 30、unidentified 2、缺定义 0、编号连续 True |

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
skills/equation-symbol-audit.md  Skill 说明
```

## 6. 限制

- 样张为构造样本：4 页、12 个公式、ASCII 记法；真实论文的数学排版更复杂。
- 公式文本按文本层原样记录，未做 LaTeX/MathML 还原。
- 符号含义来自样张自带的 Symbol 说明段，未引入任何外部知识。
- 无法识别的符号只报原始字节、字体、页与公式，不猜测其字形或物理含义。
