# buct-20261126-02 · 阅读解析｜扫描件正文抽取与缺口报告

> 玻尔校园挑战赛·北京化工大学分站｜赛道：阅读解析
> https://play.bohrium.com/challenge/buct-20261126-02

## 1. 交付物

3 页构造样张（p1–p2 为纯图像层、p3 为文本层，整页 1.4° 倾斜 + 页眉/页码）的覆盖报告：8 项目标块中找到 4 项（§3、§4、§5、参考文献，首句逐字匹配），缺失 4 项（标题、摘要、§1、§2，分别缺在 p01 与 p02），覆盖率 50.0%；降级路径为 degraded_no_ocr_honest_gap_report（OCR 探测 0/7 可用，缺失项不填任何猜测文本）。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 抽取标题、摘要、5 个章节正文、参考文献 | 8 项目标块逐块对齐：p3 的 4 块由文本层重建，p1–p2 的 4 块登记为缺失 | checks.json → coverage_counts |
| 报告「找到多少」 | 4 项（sec3、sec4、sec5、refs） | checks.json → coverage_counts |
| 报告「缺多少」 | 4 项（title、abstract、sec1、sec2），且 found+missing=8 自洽 | checks.json → coverage_counts |
| 报告「缺在哪一页」 | p01 缺 2 项、p02 缺 2 项、p03 缺 0 项，逐块页码与参考一致 | checks.json → missing_pages |
| 说明使用了哪条降级路径 | degraded_no_ocr_honest_gap_report：OCR 探测 0/7 可用，只报缺口不填文本 | checks.json → degraded_route |
| 处理倾斜与页眉干扰 | 1.4° 倾斜从内容流首个 cm 读出并记录；页眉与页码按页边带+模式剔除 2 条 | checks.json → noise_filtered |
| 不得猜测读不出的内容 | 可读块首句逐字匹配 4/4，缺失块 recovered_text 全为 null | checks.json → found_verbatim |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `coverage_counts` | PASS | 8 目标 / 4 找到 / 4 缺失 / 覆盖率 50.0% |
| 2 | `missing_pages` | PASS | p01=2 p02=2 p03=0；缺失块页码 一致 |
| 3 | `found_verbatim` | PASS | 4/4 块逐字匹配 |
| 4 | `noise_filtered` | PASS | 2 条噪声剔除，0 条混入正文 |
| 5 | `degraded_route` | PASS | 路径 degraded_no_ocr_honest_gap_report；OCR 可用 0/7；缺失项残留猜测 0 |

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
skills/scan-coverage-gap-report.md  Skill 说明
```

## 6. 限制

- 本机无 OCR，图像页只能报缺口；报告不给出任何缺失块的文字。
- 缺失页的页码来自随扫描作业下发的页面清单（输入），不是从像素内容反推的。
- 样张为构造样本（1.4° 倾斜 + 页眉页码 + 2 页纯图像），真实扫描件的噪声更多，去斜与 OCR 仍未实现。
- 块号 pXX-bYYY 是本解析器定义的页内阅读顺序编号。
