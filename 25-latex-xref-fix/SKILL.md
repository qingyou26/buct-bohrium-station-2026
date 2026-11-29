---
name: latex-crossref-repair
description: "Repair duplicate labels, undefined references and inconsistent align tabs in a LaTeX fragment, then prove static consistency."
---

# 公式与交叉引用修复

> 赛题：buct-20261126-25（LaTeX 排版｜公式与交叉引用修复）｜赛道：LaTeX 排版

# latex-crossref-repair

## 何时用

LaTeX 片段出现 `Label multiply defined`、`Reference ... undefined`、`Extra alignment tab`
一类问题时：编号重复、引用悬空、align 对齐点不一致。

## 步骤

1. 建台账：逐条抄出所有 `\label{...}` 与 `\ref`/`\eqref`，写成 label→公式、ref→label 两张表。
2. 一公式一 label：重名的拆开；label 加章号前缀（如 `ch2:eq:`）避免跨章撞名。
3. 补定义、去悬空：每个 `\eqref` 的目标必须出现在某个编号环境内；`\label` 写在 `\end` 之前。
4. 公式引用统一 `\eqref`，用 `~` 与“式”相连。
5. align 每行 & 数 = 列数 − 1；一行一编号时其余行加 `\nonumber`。
6. 静态自检：label 数、label 唯一性、ref 数、每条 ref 可解析、align 对齐点、问题清单条数；关键检查各配一组负向对照（重复 label、悬空引用、拆散对齐点）。
7. 没有编译器就明说：只声称“标签/引用自洽”，不声称“编译通过”。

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
