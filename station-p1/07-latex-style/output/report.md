# LaTeX 静态自洽检查报告

> 本报告由 `texlint` + `run_case.py` 生成。**未调用 TeX 编译器**，所有结论都是静态自洽结论，不等同于"编译通过"。

- case_id: `example-001`
- status: `partial`
- 工程: `C:\Users\lenovo\Documents\buct\station-p1\07-latex-style\work\src`，主文件 `main.tex`，1 个 .tex / 1 个 .bib / 55 行
- 修复前: 8 error / 8 warning / 3 info
- 修复后: 7 error / 7 warning
- 引擎推测: `pdflatex`；静态预测最少 3 遍 latex + 1 遍 bibtex；可收敛: 否

## 根因组（按影响面排序，先修这里）

| 组 | 级别 | 规则 | 条数 | 说明 | 一处修法 |
|---|---|---|---|---|---|
| G1 | error | `BIB_DUPLICATE_KEY` | 1 | 键 'wang2021' 在 .bib 里重复定义。 | 给重复的条目换唯一键。 |
| G2 | error | `CITE_KEY_MISSING` | 1 | \cite{chen2020} 在文献库里不存在。 | 补条目，或把键改成 .bib 里真实存在的键。 |
| G3 | error | `CJK_NO_SUPPORT` | 1 | 源码含汉字（首个在第 13 行），但导言区没有 ctex/xeCJK/CJK，文档类也不是 ctex*。 | 加 \usepackage[UTF8]{ctex}（或 xeCJK），并用 xelatex/lualatex 编译。 |
| G4 | error | `LABEL_DUPLICATE` | 1 | 标签 'sec:method' 共定义 2 次（先前位置：main.tex:19）。 | 把后出现的改成唯一名字，并同步改掉引用它的 \ref。 |
| G5 | error | `LABEL_EMPTY` | 1 | 存在 \label{}（空标签）。 | 填入唯一名称，或删掉该 \label。 |
| G6 | error | `PKG_MISSING` | 1 | 用到 [H]（1 处），但导言区没有加载 float。 | 在导言区加载对应宏包（按报错里给出的宏→宏包映射）。 |
| G7 | error | `REF_UNRESOLVED` | 1 | \ref{eq:rate} 在项目内找不到同名 \label（共 1 处引用它）。 | 补 \label{该名字}，或把 \ref 改成实际存在的标签。 |
| G8 | error | `TABLE_CELL_COUNT` | 1 | 该行有 5 个单元格，列声明 "lcc" 是 3 列。 | 按列声明增删 &，或对跨列单元格用 \multicolumn{n}{...}{...}。 |
| G9 | warning | `TABLE_HLINE_BOOKTABS` | 3 | 三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 1/3 条横线）。 | 加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。（1 处改动可消除 3 条发现） |
| G10 | warning | `LABEL_BEFORE_CAPTION` | 1 | 浮动体 figure 内 \label 出现在 \caption 之前，引用会指向错误的编号。 | 把 \label 移到同浮动体的 \caption{...} 之后。 |
| G11 | warning | `MATH_UNDERSCORE_TEXT` | 1 | 正文模式下出现未转义的 '_'：TeX 会报 Missing $ inserted。 | 改成 \_ ，或用 $...$ 包成数学模式。 |
| G12 | warning | `PKG_HYPERREF_NOT_LAST` | 1 | hyperref 在第 10 行加载，之后第 11 行又加载了 amsmath。 | 把 \usepackage{hyperref} 移到导言区最后一个 \usepackage 的位置。 |
| G13 | warning | `TPL_EMPTY_ABSTRACT` | 1 | abstract 环境为空。 | 填入真实摘要，或删掉占位环境。 |
| G14 | warning | `TPL_NO_MAKETITLE` | 1 | 有 \title 但没有 \maketitle。 | 在 \begin{document} 之后补 \maketitle（或模板规定的等价写法）。 |
| G15 | info | `CITE_UNUSED_ENTRY` | 1 | 条目 'zhao2022' 从未被 \cite。 | 确认是否漏引；确实不引用可删除条目。 |

## 逐条发现（文件:行 + 为什么 + 怎么改）

| 编号 | 位置 | 级别 | 规则 | 发现 | 修法 |
|---|---|---|---|---|---|
| E001 | `main.tex:13` | error | `CJK_NO_SUPPORT` | 源码含汉字（首个在第 13 行），但导言区没有 ctex/xeCJK/CJK，文档类也不是 ctex*。 | 加 \usepackage[UTF8]{ctex}（或 xeCJK），并用 xelatex/lualatex 编译。 |
| E002 | `main.tex:23` | error | `LABEL_DUPLICATE` | 标签 'sec:method' 共定义 2 次（先前位置：main.tex:19）。 | 把后出现的改成唯一名字，并同步改掉引用它的 \ref。 |
| E003 | `main.tex:24` | error | `REF_UNRESOLVED` | \ref{eq:rate} 在项目内找不到同名 \label（共 1 处引用它）。 | 补 \label{该名字}，或把 \ref 改成实际存在的标签。 |
| E004 | `main.tex:27` | error | `PKG_MISSING` | 用到 [H]（1 处），但导言区没有加载 float。 | 在导言区加载对应宏包（按报错里给出的宏→宏包映射）。 |
| E005 | `main.tex:33` | error | `TABLE_CELL_COUNT` | 该行有 5 个单元格，列声明 "lcc" 是 3 列。 | 按列声明增删 &，或对跨列单元格用 \multicolumn{n}{...}{...}。 |
| E006 | `main.tex:51` | error | `LABEL_EMPTY` | 存在 \label{}（空标签）。 | 填入唯一名称，或删掉该 \label。 |
| E007 | `main.tex:52` | error | `CITE_KEY_MISSING` | \cite{chen2020} 在文献库里不存在。 | 补条目，或把键改成 .bib 里真实存在的键。 |
| E008 | `refs.bib:12` | error | `BIB_DUPLICATE_KEY` | 键 'wang2021' 在 .bib 里重复定义。 | 给重复的条目换唯一键。 |
| W001 | `main.tex:10` | warning | `PKG_HYPERREF_NOT_LAST` | hyperref 在第 10 行加载，之后第 11 行又加载了 amsmath。 | 把 \usepackage{hyperref} 移到导言区最后一个 \usepackage 的位置。 |
| W002 | `main.tex:13` | warning | `TPL_NO_MAKETITLE` | 有 \title 但没有 \maketitle。 | 在 \begin{document} 之后补 \maketitle（或模板规定的等价写法）。 |
| W003 | `main.tex:16` | warning | `TPL_EMPTY_ABSTRACT` | abstract 环境为空。 | 填入真实摘要，或删掉占位环境。 |
| W004 | `main.tex:21` | warning | `MATH_UNDERSCORE_TEXT` | 正文模式下出现未转义的 '_'：TeX 会报 Missing $ inserted。 | 改成 \_ ，或用 $...$ 包成数学模式。 |
| W005 | `main.tex:30` | warning | `TABLE_HLINE_BOOKTABS` | 三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 1/3 条横线）。 | 加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。 |
| W006 | `main.tex:32` | warning | `TABLE_HLINE_BOOKTABS` | 三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 2/3 条横线）。 | 加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。 |
| W007 | `main.tex:35` | warning | `TABLE_HLINE_BOOKTABS` | 三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 3/3 条横线）。 | 加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。 |
| W008 | `main.tex:40` | warning | `LABEL_BEFORE_CAPTION` | 浮动体 figure 内 \label 出现在 \caption 之前，引用会指向错误的编号。 | 把 \label 移到同浮动体的 \caption{...} 之后。 |
| I001 | `main.tex:19` | info | `LABEL_UNUSED` | 标签 'sec:method' 定义了但从未被 \ref。 | 确认是否漏引；确定不用就删掉。 |
| I002 | `main.tex:51` | info | `LABEL_UNUSED` | 标签 'sec:discussion' 定义了但从未被 \ref。 | 确认是否漏引；确定不用就删掉。 |
| I003 | `refs.bib:-` | info | `CITE_UNUSED_ENTRY` | 条目 'zhao2022' 从未被 \cite。 | 确认是否漏引；确实不引用可删除条目。 |

## 修改后自查（证明没有把问题改坏）

- 已消除: `PKG_HYPERREF_NOT_LAST:hyperref`, `PKG_MISSING:float`
- 仍存在: `BIB_DUPLICATE_KEY:wang2021`, `CITE_KEY_MISSING:chen2020`, `CJK_NO_SUPPORT:cjk`, `LABEL_BEFORE_CAPTION:figure`, `LABEL_DUPLICATE:sec:method`, `LABEL_EMPTY:<empty>`, `MATH_UNDERSCORE_TEXT:_`, `REF_UNRESOLVED:eq:rate`, `TABLE_CELL_COUNT:main.tex#1`, `TABLE_HLINE_BOOKTABS:main.tex#1`, `TPL_EMPTY_ABSTRACT:abstract`, `TPL_NO_MAKETITLE:maketitle`
- 新增回归: 无
- 比较口径: 按 (规则号, 符号) 比较；同一规则同一符号的多个实例视为同一项。

## 改动记录

| 文件 | 行 | 方式 | 内容 | 依据规则 |
|---|---|---|---|---|
| `main.tex` | 12 | insert_after | `\usepackage{float}` | `PKG_MISSING` |
| `main.tex` | 10 | delete | `(删除该行)` | `PKG_HYPERREF_NOT_LAST` |
| `main.tex` | 12 | insert_after | `\usepackage{hyperref}` | `PKG_HYPERREF_NOT_LAST` |

## 需要人工/作者确认（脚本不猜）

- `TABLE_HLINE_BOOKTABS` @ `main.tex:30`：中等风险改动未自动应用（未开 --fix-all） → 建议：    \toprule
- `TABLE_HLINE_BOOKTABS` @ `main.tex:32`：中等风险改动未自动应用（未开 --fix-all） → 建议：    \midrule
- `TABLE_HLINE_BOOKTABS` @ `main.tex:35`：中等风险改动未自动应用（未开 --fix-all） → 建议：    \bottomrule
- `CJK_NO_SUPPORT` @ `main.tex:13`：源码含汉字（首个在第 13 行），但导言区没有 ctex/xeCJK/CJK，文档类也不是 ctex*。 → 建议：加 \usepackage[UTF8]{ctex}（或 xeCJK），并用 xelatex/lualatex 编译。
- `LABEL_DUPLICATE` @ `main.tex:23`：标签 'sec:method' 共定义 2 次（先前位置：main.tex:19）。 → 建议：把后出现的改成唯一名字，并同步改掉引用它的 \ref。
- `REF_UNRESOLVED` @ `main.tex:24`：\ref{eq:rate} 在项目内找不到同名 \label（共 1 处引用它）。 → 建议：补 \label{该名字}，或把 \ref 改成实际存在的标签。
- `TABLE_CELL_COUNT` @ `main.tex:33`：该行有 5 个单元格，列声明 "lcc" 是 3 列。 → 建议：按列声明增删 &，或对跨列单元格用 \multicolumn{n}{...}{...}。
- `LABEL_EMPTY` @ `main.tex:51`：存在 \label{}（空标签）。 → 建议：填入唯一名称，或删掉该 \label。
- `CITE_KEY_MISSING` @ `main.tex:52`：\cite{chen2020} 在文献库里不存在。 → 建议：补条目，或把键改成 .bib 里真实存在的键。
- `BIB_DUPLICATE_KEY` @ `refs.bib:12`：键 'wang2021' 在 .bib 里重复定义。 → 建议：给重复的条目换唯一键。
- `TPL_NO_MAKETITLE` @ `main.tex:13`：有 \title 但没有 \maketitle。 → 建议：在 \begin{document} 之后补 \maketitle（或模板规定的等价写法）。
- `TPL_EMPTY_ABSTRACT` @ `main.tex:16`：abstract 环境为空。 → 建议：填入真实摘要，或删掉占位环境。
- `MATH_UNDERSCORE_TEXT` @ `main.tex:21`：正文模式下出现未转义的 '_'：TeX 会报 Missing $ inserted。 → 建议：改成 \_ ，或用 $...$ 包成数学模式。
- `TABLE_HLINE_BOOKTABS` @ `main.tex:30`：三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 1/3 条横线）。 → 建议：加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。
- `TABLE_HLINE_BOOKTABS` @ `main.tex:32`：三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 2/3 条横线）。 → 建议：加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。
- `TABLE_HLINE_BOOKTABS` @ `main.tex:35`：三线表位置用了 \hline；booktabs 规范要求 \toprule/\midrule/\bottomrule（本表第 3/3 条横线）。 → 建议：加载 booktabs，并把首条 \hline 换成 \toprule、末条换 \bottomrule、中间换 \midrule。
- `LABEL_BEFORE_CAPTION` @ `main.tex:40`：浮动体 figure 内 \label 出现在 \caption 之前，引用会指向错误的编号。 → 建议：把 \label 移到同浮动体的 \caption{...} 之后。

## 不确定性

- 本机没有 TeX 发行版：以上为静态自洽结论，宏展开/宏包冲突/字体缺失等只有真编译才能确认。
- 静态预测编译不收敛：1 个 \ref 目标不存在，编译会一直报 undefined references；1 个引用键无法解析

## 限制

- 静态分析不执行 TeX：宏展开、宏包冲突、字体缺失、内存/递归深度等只能在真编译时暴露。
- 轮次预测是按 \ref/\cite/目录依赖的保守下界，不是实测轮次。
- 单元格数检查在列声明含自定义列型（dcolumn 的 D、类文件自定义列）时自动跳过，避免误报。
- 公式语义、数值正确性、版式观感不在检查范围。
- 本机若无 TeX 发行版，本报告不能作为"编译通过"的证据。
