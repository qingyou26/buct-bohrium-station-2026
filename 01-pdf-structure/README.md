# buct-20261126-01 · 阅读解析｜双栏 PDF 章节与表格定位

> 玻尔校园挑战赛·北京化工大学分站｜赛道：阅读解析
> https://play.bohrium.com/challenge/buct-20261126-01

## 1. 交付物

对 3 页双栏样张的完整解析：6 个章节、16 段首句、表头+9 数据行×5 列跨页表格、2 个公式编号，全部带 pXX-bYYY 块号；1 处无文本层图像区域标注为 missing。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 章节标题 | 按字号与「N. 标题」模式识别，共 6 个 | checks.json → sections_recovered 6/6 |
| 每段首句 | 按列切分、按行距切段后取首句 | checks.json → paragraph_openers 16/16 |
| 表格行列数 | 横线簇定表区，单元格 x 聚类定列数 | checks.json → table_geometry 9×5 |
| 公式编号 | 识别右对齐 (n) 并与同行公式配对 | checks.json → equation_numbers [1,2] |
| 页码与块号 | 每页按阅读顺序编号 pXX-bYYY，全表唯一且页码前缀一致 | checks.json → block_id_format 31 个 id |
| 读不出标注 missing | 无文本层的填充区域判 missing，记录尺寸，不给猜测文本 | checks.json → missing_marked 1 处 |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `sections_recovered` | PASS | 6/6 sections matched |
| 2 | `paragraph_openers` | PASS | 16/16 first sentences matched |
| 3 | `paragraph_count` | PASS | 16 paragraphs recovered, 16 expected |
| 4 | `table_geometry` | PASS | 9x5 on pages 2-3 |
| 5 | `equation_numbers` | PASS | 2 equations found: [1, 2] |
| 6 | `missing_marked` | PASS | 1 missing region(s) reported |
| 7 | `block_id_format` | PASS | 31 ids, format True, unique True |

负向对照 4/4 被捕获（详见 `execution/results/checks.json`）。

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
skills/twocolumn-pdf-structure.md  Skill 说明
```

## 6. 限制

- 解析器面向有文本层的 PDF；扫描件只能报告 missing，不能 OCR。
- 样张由仓库内 tools/make_fixture.py 生成，结构与 ground_truth.json 一一对应；真实论文的版式噪声更大。
- 块号是本解析器定义的阅读顺序编号，不同工具编号可能不同。
