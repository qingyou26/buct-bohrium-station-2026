---
name: twocolumn-pdf-structure
description: "Recover section headings, paragraph openers, table geometry and equation numbers from a two-column PDF text layer, with page/block ids and explicit missing markers for regions that carry no text. Trigger on: 双栏 PDF 解析, 提取章节标题, 表格行列数, 公式编号, page block id, parse a two-column paper."
---

# 双栏 PDF 章节与表格定位

> 赛题：buct-20261126-01（阅读解析｜双栏 PDF 章节与表格定位）｜赛道：阅读解析

# twocolumn-pdf-structure

从双栏 PDF 的文本层重建章节、段落首句、表格行列数、公式编号，并为每条内容标注页码与块号；读不出的区域标注 missing 而不猜测。

## 调用

```bash
python3 src/reproduce.py
```


## 最小调用示例（示意输出，非正式案例结果）

```bash
python3 src/reproduce.py
```

示例输出见 `example/answer.md`（本次运行的真实产物，仅作接口示例，不代表平台正式案例的评分）。

## 运行证据

`example/run.log` 是本次运行的逐字 stdout；`trace/trace.jsonl` 是 ARM 步骤轨迹。
