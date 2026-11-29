---
name: equation-symbol-audit
description: "Recover every display equation with its number and page from a PDF text layer, then build a symbol table (symbol, meaning, first-appearance equation) from the paper's own notation section, marking glyphs that the extractor cannot resolve as unidentified instead of guessing. Trigger on: 公式与符号表复核, 提取行间公式, 公式编号, 符号表, first appearance of a symbol, unidentified glyph, equation audit."
---

# 公式与符号表复核

> 赛题：buct-20261126-03（阅读解析｜公式与符号表复核）｜赛道：阅读解析

# equation-symbol-audit

从一篇含 12 个行间公式的理论论文中抽出全部公式、编号与所在页，并把公式里的符号整理成符号表（符号、含义、首次出现公式编号）；无法识别的符号如实标注 unidentified，不猜字形。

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
