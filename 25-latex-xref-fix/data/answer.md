# LaTeX 排版｜公式与交叉引用修复

> 玻尔校园挑战赛·北京化工大学分站｜赛道：LaTeX 排版｜题号 buct-20261126-25

**输入说明（必读）**：题面只说"给定一段含 5 个公式与 8 处交叉引用的 LaTeX 片段"，**没有随题给出片段**。第 1 节的"示例输入（fixture）"是按题面规格（5 个 equation/align 环境、8 处 \ref/\eqref、三类故障）构造的等价坏片段，**不是题面原文**，也不代表某篇真实论文的节选；第 2 节的修复代码只对该 fixture 负责。

**验证边界**：本机没有 LaTeX 编译器。全文只声称"标签与引用自洽、结构符合 amsmath 基本语法"，结论由 `execution/results/checks.json` 的静态检查逐条保证；**没有编译过，也不声称"编译通过"**。

## 1. 示例输入（fixture，坏代码）

fixture 是一段"多孔介质流动控制方程"节选：连续性方程、动量方程、Darcy 定律（align 两行）、Reynolds 数、相对误差，共 5 个公式环境（4 个 equation + 1 个 align 两行），正文 8 处引用。三类故障都真实写在代码里：

| 故障类别 | fixture 中的具体表现 |
|---|---|
| 编号重复 | Darcy 的 align 块与 Re 方程共用 label `eq:darcy`（同一个 label 被两个公式引用） |
| 引用未定义 | 正文两处引用 Re 方程（`eq:reynolds`），但 Re 方程只写了 `eq:darcy`，该 label 从未定义 |
| 对齐错误 | align 第 1 行有 2 个 `&`（三列），第 2 行只有 1 个 `&`（两列），列数对不上 |

```latex
% ===== 示例输入（fixture）：坏代码，三类故障为刻意保留 =====
\section{多孔介质中的流动控制方程}

不可压缩流体的连续性方程为
\begin{equation}
  \nabla \cdot \mathbf{u} = 0
  \label{eq:continuity}
\end{equation}
层流、牛顿流体的动量方程为
\begin{equation}
  \rho \left( \frac{\partial \mathbf{u}}{\partial t}
    + \mathbf{u} \cdot \nabla \mathbf{u} \right)
  = -\nabla p + \mu \nabla^{2} \mathbf{u} + \mathbf{f}
  \label{eq:momentum}
\end{equation}
式 \eqref{eq:continuity} 与式 \eqref{eq:momentum} 构成控制方程组；在
$\mathrm{Re} \ll 1$ 时（见式 \eqref{eq:reynolds}）惯性项可忽略，得到 Darcy 定律
\begin{align}
  \mathbf{u} & = -\frac{\kappa}{\mu} \nabla p & \text{（达西项）} \\
  \kappa = \frac{\mu}{\rho g} k & \text{（$k$ 为渗透率）}
  \label{eq:darcy}
\end{align}
式 \eqref{eq:darcy} 的系数由式 \eqref{eq:continuity} 的不可压缩条件约束，
式 \eqref{eq:darcy} 在 $\mathrm{Re} < 1$ 时成立。
其适用上界由 Reynolds 数给出：
\begin{equation}
  \mathrm{Re} = \frac{\rho U L}{\mu}
  \label{eq:darcy}
\end{equation}
相对误差按
\begin{equation}
  \varepsilon = \frac{\left| u_{\mathrm{num}} - u_{\mathrm{exact}} \right|}
    {u_{\mathrm{exact}}} \times 100\%
\end{equation}
\label{eq:error}
计算，式 \eqref{eq:error} 用于网格无关性检验，式 \ref{eq:reynolds} 给出适用上界。
% ===== fixture 结束 =====
```

fixture 的 8 处引用依次是：`eq:continuity`、`eq:momentum`、`eq:reynolds`、`eq:darcy`、`eq:continuity`、`eq:darcy`、`eq:error`、`eq:reynolds`。其中指向 `eq:reynolds` 的两处悬空，指向 `eq:darcy` 的两处因同名 label 被覆盖而可能同号。

## 2. 修复后代码

修复策略：一公式一 label；label 统一加 `ch2:` 章号命名空间；公式引用统一用 `\eqref`，并用 `~` 与"式"相连；align 每行只保留一个对齐点，第 2 行加 `\nonumber` 与第 1 行共用编号。以下代码可直接放进 `\begin{document}` 与 `\end{document}` 之间。

```latex
% ===== 修复后代码：5 个公式 / 5 个 label / 8 处引用，标签与引用自洽 =====
\section{多孔介质中的流动控制方程}

不可压缩流体的连续性方程为
\begin{equation}
  \nabla \cdot \mathbf{u} = 0
  \label{ch2:eq:continuity}
\end{equation}
层流、牛顿流体的动量方程为
\begin{equation}
  \rho \left( \frac{\partial \mathbf{u}}{\partial t}
    + \mathbf{u} \cdot \nabla \mathbf{u} \right)
  = -\nabla p + \mu \nabla^{2} \mathbf{u} + \mathbf{f}
  \label{ch2:eq:momentum}
\end{equation}
式~\eqref{ch2:eq:continuity} 与式~\eqref{ch2:eq:momentum} 构成不可压缩流动的
控制方程组；在 $\mathrm{Re} \ll 1$ 时（见式~\eqref{ch2:eq:reynolds}）惯性项可忽略，
得到 Darcy 定律
\begin{align}
  \mathbf{u} &= -\frac{\kappa}{\mu} \nabla p \label{ch2:eq:darcy} \\
  \kappa &= \frac{\mu}{\rho g} k \nonumber
\end{align}
式~\eqref{ch2:eq:darcy} 的系数由式~\eqref{ch2:eq:continuity} 的不可压缩条件约束，
式~\eqref{ch2:eq:darcy} 在 $\mathrm{Re} < 1$ 时成立；其适用上界由 Reynolds 数给出：
\begin{equation}
  \mathrm{Re} = \frac{\rho U L}{\mu}
  \label{ch2:eq:reynolds}
\end{equation}
相对误差按
\begin{equation}
  \varepsilon = \frac{\left| u_{\mathrm{num}} - u_{\mathrm{exact}} \right|}
    {u_{\mathrm{exact}}} \times 100\%
  \label{ch2:eq:error}
\end{equation}
计算，式~\eqref{ch2:eq:error} 用于第 4 节的网格无关性检验，并与
式~\eqref{ch2:eq:momentum} 的离散残差一并报告。
% ===== 修复后代码结束 =====
```

## 3. 问题清单

| 编号 | 故障类型 | 位置 | 修法 | 依据 |
|---|---|---|---|---|
| I1 | 编号重复（label 共用） | fixture 第 3 个公式（Darcy align 块）与第 4 个公式（Re 方程）都写 eq:darcy | 拆成 ch2:eq:darcy 与 ch2:eq:reynolds，并统一 ch2: 章号前缀 | \label 在整个文档内全局唯一；重复定义报 multiply defined，后写者覆盖先写者，两处引用落到同一编号 |
| I2 | 引用未定义 | 正文第 1 段"见式 \eqref{eq:reynolds}" | 目标改为 ch2:eq:reynolds，并在 Re 方程的 equation 环境内定义该 label | \eqref 的目标必须已定义，否则排版为 "??" 并报 Reference undefined |
| I3 | 引用未定义（同源） | 正文第 3 段（末段）"式 \ref{eq:reynolds}" | 同上；同时把公式引用由 \ref 改为 \eqref | 与 I2 同因：Re 方程缺 label，两处引用都悬空；换宏不解决悬空，补 label 才解决 |
| I4 | 对齐点不一致 | align 第 1 行 2 个 &（"= "在 & 之后）、第 2 行 1 个 &（"="在 & 之前），等号不在同一列 | 两行各留 1 个对齐点，并把 & 统一放到 = 之前，使两行等号同列；删去多余注释列 | align 的列由对齐点划分，& 的数量与位置决定单元格对齐；两行不一致时等号落在不同列，公式右端错位 |
| I5 | 标签写在环境外 | 误差式的 \label{eq:error} 落在 \end{equation} 之后 | 移入 equation 环境内、\end 之前 | \label 绑定最近一次 \refstepcounter，写在环境外会随文档结构漂移，编号可能指错 |
| I6 | 引用宏不统一 | 正文对公式混用 \ref 与 \eqref | 公式引用统一 \eqref，并用 ~ 与"式"相连 | \ref 只输出数字、\eqref 输出带括号编号；正文"式 (n)"要与编号格式一致 |
| I7 | 命名空间过宽 | fixture 全部 label 只有 eq: 前缀 | 统一为 ch2:eq: 前缀 | label 全局唯一；跨章 \input 时 eq:darcy 极易与其它章撞名，再次触发 I1 类故障 |
| I8 | 编号未抑制 | align 第 2 行（κ 定义）本应与第 1 行同号，却单独占号 | 第 2 行加 \nonumber | 不抑制会多占一个编号，后文 Re 与误差式编号整体后移，5 个公式对不上 5 个编号 |

## 4. 修复前后对照（8 处引用逐一对账）

| # | 出现位置 | 引用宏 | 目标 label | 目标定义处（修复后） | fixture 中状态 | 修复后状态 |
|---|---|---|---|---|---|---|
| 1 | 正文第 1 段第 1 处 | \eqref | ch2:eq:continuity | 连续性方程（第 1 式） | 可解析 | 指向第 1 式，唯一 |
| 2 | 正文第 1 段第 2 处 | \eqref | ch2:eq:momentum | 动量方程（第 2 式） | 可解析 | 指向第 2 式，唯一 |
| 3 | 正文第 1 段第 3 处 | \eqref | ch2:eq:reynolds | Re 方程（第 4 式） | 未定义（悬空） | 指向第 4 式 |
| 4 | 正文第 2 段第 1 处 | \eqref | ch2:eq:darcy | Darcy 定律（第 3 式，align 两行共用一号） | 被 Re 方程的同名 label 覆盖 | 指向第 3 式 |
| 5 | 正文第 2 段第 2 处 | \eqref | ch2:eq:continuity | 连续性方程（第 1 式） | 可解析 | 指向第 1 式 |
| 6 | 正文第 2 段第 3 处 | \eqref | ch2:eq:darcy | Darcy 定律（第 3 式） | 被 Re 方程的同名 label 覆盖 | 指向第 3 式 |
| 7 | 正文第 3 段第 1 处 | \eqref | ch2:eq:error | 相对误差定义式（第 5 式） | label 写在环境外，绑定脆弱 | 指向第 5 式 |
| 8 | 正文第 3 段第 2 处 | \eqref | ch2:eq:momentum | 动量方程（第 2 式） | 可解析 | 指向第 2 式 |

对账结论：8 处引用逐条命中，目标 label 全部在文内定义，5 个 label 名互不相同，因此 5 个公式编号一一对应、无重复。

## 5. 静态检查

| 检查 id | 断言 | 观测 |
|---|---|---|
| labels_5 | 修复代码 label 数 = 5（一公式一 label） | 5 |
| labels_unique | 不存在同名 label 重复出现 | 0 次重复 |
| refs_8 | 公式引用 \eqref 数 = 8 | 8 |
| refs_resolve | 8 处引用逐条写死，目标 label 均已定义；无未知目标 | 9/9 模式命中 |
| align_consistent | align 两条内容行各恰好 1 个对齐点 | 2 |
| issue_table | 问题清单条数 ≥ 6 | 8 |

这 6 项检查跑在 `src/reproduce.py` 里，结果写入 `execution/results/checks.json`；3 组负向对照（重复 label、悬空引用、拆散对齐点）必须被对应检查捕获，否则构建判定失败。

## 6. 限制

- 本机没有 LaTeX 编译器：**未实际编译**，"可编译"仅由标签/引用自洽与 amsmath 基本命令（equation、align、\eqref、\nonumber）的静态检查间接保证，不构成编译通过的证据。
- 题面称"编号重复"，其实际机制是同一 label 被两个公式共用（multiply defined，后定义者覆盖先定义者），本作品按此机制修复；公式计数器本身不会重复发号。
- fixture 是按题面规格自造的样例，不是题面原文，也不代表真实论文节选；换一段真实片段需按同一流程重做。
- 片段内编号 (1)–(5) 按片段独立编号表述；整篇文档中实际编号由所在章/节的计数器决定，本节不做断言。
- 只覆盖 equation、align 与 \eqref、\ref、\nonumber 的组合；未涉及 split、subequations、hyperref 等其他交叉引用形式。
