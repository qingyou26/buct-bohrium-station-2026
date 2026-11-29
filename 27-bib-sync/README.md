# buct-20261126-27 · LaTeX 排版｜参考文献 bib 与正文同步

> 玻尔校园挑战赛·北京化工大学分站｜赛道：LaTeX 排版
> https://play.bohrium.com/challenge/buct-20261126-27

## 1. 交付物

按题面规格自造 fixture（5 处 cite 命令 / 6 个键；bib 仅 5 条且 3 条键与正文对不上、2 个键无条目），给出修正后 bib 7 条（5 + 补录 2，键统一 ch3: 前缀且互不重复）、同步后的正文 5 处 cite、6 行引用映射表（正文键→fixture 键→修正后键→条目）、5 条问题清单（P1–P3 键错误 + P4–P5 缺条目）。未使用 LaTeX 编译器，也未跑 bibtex。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 修正 3 处引用键错误 | zhang2020→ch3:zhang2021、wang2020a→ch3:wang2021、liu_2022→ch3:liu2022，只改键不动条目内容，正文同步 | checks.json → records_ok |
| 补 2 条缺失条目 | 补录 ch3:chen2018、ch3:sun2023（含 note 占位标注），fixture 5 条 → 修正后 7 条 | checks.json → bib_entries_7 / records_ok |
| 输出修正后的 bib 片段 | 第 3 节给出 7 条完整条目，键统一 ch3: 前缀且互不重复 | checks.json → bib_entries_7 / bibkey_unique |
| 输出引用映射表（正文键 → bib 键 → 条目） | 第 5 节 6 行：引用处、正文键、fixture bib 键、修正后 bib 键、条目、结论 | answer_md §5 |
| 正文与 bib 同步（5 处 cite 全部命中） | 第 4 节给出同步后正文，5 处 cite 全部改成 ch3: 键，逐条可解析 | checks.json → cites_5 / cite_keys_resolve |
| 无重复 bibkey | 7 条条目 7 个不同键，反向引用检查 0 次重复 | checks.json → bibkey_unique |
| 问题清单（3 键错误 + 2 缺条目各一条） | 第 6 节 P1–P5，逐条给位置、fixture 现状、修法、依据 | checks.json → problem_rows_5 / records_ok |
| 不得声称编译通过（本机无编译器） | 只声称键/条目静态自洽，写入第 8 节限制与 limitations（并说明未跑 bibtex） | answer_md §8 |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `cites_5` | PASS | 5 matches (expected 5) |
| 2 | `cite_keys_resolve` | PASS | 6/6 patterns matched |
| 3 | `bib_entries_7` | PASS | 7 matches (expected 7) |
| 4 | `bibkey_unique` | PASS | 0 matches (expected 0) |
| 5 | `problem_rows_5` | PASS | 5 matches (expected 5) |
| 6 | `records_ok` | PASS | 5/5 patterns matched |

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
skills/latex-bib-sync.md  Skill 说明
```

## 6. 限制

- 本机没有 LaTeX 编译器，也没有 BibTeX/Biber：未实际编译、未实际跑 bibtex；只声称“正文键与 bib 键逐一对应、键不重复、条目数与声明一致”，不构成编译通过或参考文献已正确生成的证据。
- fixture 的正文与 bib 均为按题面规格自造的样例：作者、题名、期刊、卷、页全部是占位元数据，不是真实文献，不得作为引用来源。
- 修复方向选“以正文为准、改 bib 键”；若以 bib 键为准，则应反向改正文 5 处 cite，映射表列的方向不变但改动对象不同。
- 未涉及 BibTeX 与 Biber 的字段差异、未涉及 \bibliographystyle（GB/T 7714、unsrt、plain 等）与 .bbl 内容，也未做同一条文献多键的语义去重。
- 键加 ch3: 前缀是为跨章合并 bib 服务；若期刊要求单文件 bib 且不接受冒号，可退化为无前缀键，此时白名单断言需同步放宽。
