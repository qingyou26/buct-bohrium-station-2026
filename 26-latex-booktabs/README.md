# buct-20261126-26 · LaTeX 排版｜三线表与图注规范

> 玻尔校园挑战赛·北京化工大学分站｜赛道：LaTeX 排版
> https://play.bohrium.com/challenge/buct-20261126-26

## 1. 交付物

按题面规格自造 fixture（6 列 × 7 行 Word 全框线表，含独立单位行与 20 个显著性上标），给出完整文档骨架：tabular 列格式 lccccc 恰 6 列、列分隔符 30 个、\toprule/\midrule/\bottomrule 各 1 条、竖线全删；图注含单位与误差棒说明，表注含字母含义+Tukey HSD+p<0.05+n=3；另附 11 行转换对照与图表注正反例表。未使用 LaTeX 编译器。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 把 Word 表格转成 booktabs 三线表 | 删掉全框线的 12 条线，只留顶线/栏目线/底线各 1 条；竖线 0 条 | checks.json → booktabs_rules |
| tabular 列数与 fixture 列数一致 | 列格式 lccccc 恰 6 列，且 6 行 × 5 个列分隔符 = 30 个制表位逐行核过 | checks.json → tabular_6cols / cells_30 |
| 含单位 | 原表独立单位行并入表头量名，写成 量/(单位)；图注另写 单位：L·m^-2·h^-1 | checks.json → caption_units |
| 含显著性标记（及其说明） | 20 个上标逐格保留为 \textsuperscript{}，表注解释字母含义 + Tukey HSD + p < 0.05 + n = 3 | checks.json → sig_legend |
| 给出图注的规范写法 | 第 3.2 节 6 条规则 + 图注正反例对照（位置、编号、单位、条件、误差棒、不写结论） | answer_md §3.2 |
| 给出表注的规范写法 | 第 3.1 节 5 条规则 + 表注正反例对照（位置、字号、注：起头、必须交代的四类信息、单位不进表注） | answer_md §3.1 |
| 输出可直接编译的代码 | 第 2 节给出 ctexart 完整文档骨架（导言区 + table + figure + \begin{document}），插图路径以占位符标注 | checks.json → booktabs_rules / tabular_6cols |
| 转换对照（每个原表元素落到哪） | 第 4 节 11 行 C1–C11，逐条给出原表元素 → 三线表落点 → 依据 | answer_md §4 |
| 不得声称编译通过（本机无编译器） | 只声称结构与命令自洽，写入第 6 节限制与 limitations | answer_md §6 |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `booktabs_rules` | PASS | 3/3 patterns matched |
| 2 | `tabular_6cols` | PASS | 1 matches (expected 1) |
| 3 | `cells_30` | PASS | 30 matches (expected 30) |
| 4 | `sig_legend` | PASS | 2/2 patterns matched |
| 5 | `caption_units` | PASS | 2/2 patterns matched |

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
skills/latex-booktabs-tablefix.md  Skill 说明
```

## 6. 限制

- 本机没有 LaTeX 编译器，未实际编译；“可直接编译”只由三线命令齐备、列数与制表位数一致、题注/表注位置符合约定的静态检查间接保证，不构成编译通过的证据。
- 插图路径 fig3-2-pvp-flux.pdf 为占位符，仓库内无该文件；要真正编译需替换为实际图片（或临时换成 mwe 包的 example-image-a）。
- fixture 是按题面规格自造的 Word 表，数值、膜编号、显著性字母均为演示占位值，不是真实实验数据，也不代表任何真实论文的表格。
- 未使用 siunitx，单位以文本+数学模式上标书写，因此不保证数值按小数点对齐；改用 S 列需同时调整列格式检查与制表位计数口径。
- 未涉及 longtable、threeparttable、subcaption 等扩展；跨页表、脚注式表注、多子图需另加宏包，本文只给规范写法不给宏包级实现。
