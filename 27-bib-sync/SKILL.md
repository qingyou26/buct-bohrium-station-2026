---
name: latex-bib-sync
description: "Reconcile LaTeX cite keys with a .bib file, fix key typos, add missing entries and prove static resolution."
---

# 参考文献 bib 与正文同步

> 赛题：buct-20261126-27（LaTeX 排版｜参考文献 bib 与正文同步）｜赛道：LaTeX 排版

# latex-bib-sync

## 何时用

编译日志出现 `Citation ... undefined`、参考文献表里少条目、或 bib 键与正文键字面不一致时。

## 步骤

1. 建引用台账：逐处抄出 `\cite{...}` 的位置、命令、全部键；一条命令多键要拆开登记。
2. 到 bib 里逐个查键，判三类：键正确 / 键错误（能找到近似条目）/ 无条目。
3. 定方向：以正文为准（改 bib 键）或以 bib 为准（改正文）；一条稿件只能选一个方向，写进 decision。
4. 改键：只改键，不动条目内容；统一命名空间前缀（如 `ch3:`）避免跨章撞名。
5. 补条目：无条目的键按正文语义补录，字段齐全（author/title/journal/year/volume/pages），占位数据必须标注。
6. 正文同步：键改名后正文必须同步，最终做到每条 cite 都能在 bib 里找到同名键。
7. 静态自检：cite 数、逐条可解析 + 未知键白名单、条目数 = 原条目数 + 补录数、键唯一、问题清单条数、3 键修正 + 2 新增各有记录；关键检查各配一组负向对照。
8. 没有编译器就明说：只声称“键与条目静态自洽”，不声称“编译通过”，也不声称 bibtex 已正确生成参考文献表。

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
