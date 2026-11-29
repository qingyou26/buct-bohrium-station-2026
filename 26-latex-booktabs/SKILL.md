---
name: latex-booktabs-tablefix
description: "Convert a Word grid table into a booktabs three-line table and write figure/table notes that carry units and significance legends."
---

# 三线表与图注规范

> 赛题：buct-20261126-26（LaTeX 排版｜三线表与图注规范）｜赛道：LaTeX 排版

# latex-booktabs-tablefix

## 何时用

Word 里带全框线的结果表要投中文期刊/学位论文：需要三线表、单位进表头、显著性上标有说明、图注自带单位。

## 步骤

1. 建元素台账：列、行、表头分层、单位行、显著性标记、表注、跨页、合并单元格，逐项抄下来。
2. 定列格式：列数 = 台账列数；首列 l，数值列 c（要对齐小数点则改 S + siunitx）。
3. 删线：只留 toprule / midrule / bottomrule 各一条，竖线与数据行之间的横线全部删除。
4. 单位：把独立单位行并入量名，写成 量/(单位)；`±` 走数学模式，`%` 写成 `\%`。
5. 显著性：上标用 `\textsuperscript{}`，含义、检验方法、p 值与 n 写进表注（`\footnotesize`，以“注：”起头）。
6. 图注：图下方居中、编号与图题间留空、自带单位与条件、误差棒含义与 n、不写结论。
7. 静态自检：三条线齐备、列格式字母数 = 列数、每行列分隔符数 = 列数 − 1、表注显著性说明、图注含单位；关键检查各配一组负向对照。
8. 没有编译器就明说：只声称“结构与命令自洽”，不声称“编译通过”。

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
