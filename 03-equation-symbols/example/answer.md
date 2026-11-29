# 公式与符号表复核

> **样张声明**：本报告处理的 `data/paper.pdf` 是为本题**构造的样张**，不是任何真实论文：4 页、12 个行间公式（编号 (1)–(12)）、文末 Symbol 说明表；公式采用样张自己声明的 ASCII 记法（`sigma`、`dP`、`dPi`、`mu`、`delta`、`rho`），其中 2 个符号用**没有 ToUnicode CMap 的 Symbol 子集字体**排印（原始字节 0xe1、0xf2），提取器只能拿到字节，因此按题面要求标注 `unidentified`，不猜字形。`data/ground_truth.json` 只在核对阶段使用。

## 1. 公式清单

| 编号 | 公式（PDF 文本层） | 页 | 文本层坐标 (x, y) |
|---|---|---|---|
| (1) | `J = Lp (dP - sigma dPi)` | p01 | (126, 411) |
| (2) | `Js = Ps dc + (1 - sigma) J cm` | p01 | (126, 395) |
| (3) | `R = 1 - cp / cf` | p01 | (126, 379) |
| (4) | `Lp = rp^2 / (8 mu delta)` | p02 | (126, 645) |
| (5) | `delta = delta0 (1 - [U1])` | p02 | (126, 630) |
| (6) | `mu = mu0 exp(Ea / (Rg T))` | p02 | (126, 569) |
| (7) | `dPi = i Rg T dc` | p02 | (126, 554) |
| (8) | `Pe = J delta / D` | p03 | (126, 655) |
| (9) | `Re = rho u dh / mu` | p03 | (126, 639) |
| (10) | `Sc = mu / (rho D)` | p03 | (126, 624) |
| (11) | `Sh = [U2] Re^0.8 Sc^0.33` | p04 | (126, 655) |
| (12) | `k = Sh D / dh` | p04 | (126, 639) |

共 **12** 个行间公式，编号 1–12 连续、无重复；每行的编号取自右对齐的 `(n)` span，与同一基线上的公式 span 配对，页码来自 span 所在页。

## 2. 符号表

含义列取自样张文末 `Symbols` 段的 `符号: 含义` 原文，不是外部知识；首次出现位置按公式编号 1→12 扫描公式文本得到。

| # | 符号 | 含义 | 首次出现公式 | 首次出现页 |
|---|---|---|---|---|
| 1 | `J` | permeate flux (L m-2 h-1) | (1) | p01 |
| 2 | `Lp` | hydraulic permeability (L m-2 h-1 bar-1) | (1) | p01 |
| 3 | `dP` | transmembrane pressure (bar) | (1) | p01 |
| 4 | `dPi` | osmotic pressure difference (bar) | (1) | p01 |
| 5 | `sigma` | reflection coefficient (-) | (1) | p01 |
| 6 | `Js` | solute flux (mol m-2 s-1) | (2) | p01 |
| 7 | `Ps` | solute permeability (m s-1) | (2) | p01 |
| 8 | `cm` | mean solute concentration in the pore (mol m-3) | (2) | p01 |
| 9 | `dc` | concentration difference (mol m-3) | (2) | p01 |
| 10 | `R` | observed rejection (-) | (3) | p01 |
| 11 | `cf` | feed concentration (mol m-3) | (3) | p01 |
| 12 | `cp` | permeate concentration (mol m-3) | (3) | p01 |
| 13 | `delta` | effective selective-layer thickness (m) | (4) | p02 |
| 14 | `mu` | dynamic viscosity (Pa s) | (4) | p02 |
| 15 | `rp` | mean pore radius (m) | (4) | p02 |
| 16 | `delta0` | reference thickness at zero compression (m) | (5) | p02 |
| 17 | `Ea` | activation energy for viscous flow (J mol-1) | (6) | p02 |
| 18 | `Rg` | universal gas constant (J mol-1 K-1) | (6) | p02 |
| 19 | `T` | absolute temperature (K) | (6) | p02 |
| 20 | `mu0` | viscosity at the reference temperature (Pa s) | (6) | p02 |
| 21 | `i` | van 't Hoff factor (-) | (7) | p02 |
| 22 | `D` | diffusivity (m2 s-1) | (8) | p03 |
| 23 | `Pe` | Peclet number (-) | (8) | p03 |
| 24 | `Re` | Reynolds number (-) | (9) | p03 |
| 25 | `dh` | hydraulic diameter (m) | (9) | p03 |
| 26 | `rho` | density (kg m-3) | (9) | p03 |
| 27 | `u` | cross-flow velocity (m s-1) | (9) | p03 |
| 28 | `Sc` | Schmidt number (-) | (10) | p03 |
| 29 | `Sh` | Sherwood number (-) | (11) | p04 |
| 30 | `k` | mass transfer coefficient (m s-1) | (12) | p04 |

## 3. 无法识别的符号（不猜）

| # | 标记 | 原始字节 | 字体 | 页 | 所在公式 | 文本层解码（仅供参考） | 处理 |
|---|---|---|---|---|---|---|---|
| 1 | `U1` | `0xE1` | `F2` | p02 | (5) | `\xe1` | **unidentified** |
| 2 | `U2` | `0xF2` | `F2` | p04 | (11) | `\xf2` | **unidentified** |

这两个符号的字体资源没有 ToUnicode CMap，字节到字形的映射不可知；按 WinAnsi 硬解会得到上面「解码」列的字符，那是编码误差而不是符号本身，因此不写进符号表，也不参与统计的「已识别」。

## 4. 统计

| 指标 | 数值 |
|---|---|
| 行间公式 | 12 |
| 符号总数 | 32（已识别 30 + unidentified 2） |
| 已识别符号 | 30 |
| unidentified | 2 |
| 识别率 | 30/32 = 93.8% |
| 缺定义的符号 | 0 |
| 编号连续 | 是 |

## 5. 机器检查与负向对照

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `equations_complete` | PASS | 12/12 编号匹配，12/12 文本逐字一致 |
| 2 | `equation_pages` | PASS | 12/12 页正确；分布 p1=3 p2=4 p3=3 p4=2 |
| 3 | `symbols_complete` | PASS | 30/30 符号在表中，0 个含义或首次出现编号不符 |
| 4 | `unidentified_marked` | PASS | 2 个 unidentified；字节/页码/公式 一致；已猜字形 0 个 |
| 5 | `stats_consistent` | PASS | 公式 12、符号 32、已识别 30、unidentified 2、缺定义 0、编号连续 True |

负向对照 **3/3** 被对应检查捕获（每组打掉不同的检查项）：

| 对照 | 人为破坏 | 应打掉的检查 | 结果 |
|---|---|---|---|
| NC1 | 把公式 (2) 里的加号改成减号（公式文本与样张不符） | `equations_complete` | 已捕获 |
| NC2 | 把未识别符号「猜」成 phi（题面要求标注 unidentified） | `unidentified_marked` | 已捕获 |
| NC3 | 把 mu 的首次出现公式从 (4) 改成 (6)（首次出现位置错误） | `symbols_complete` | 已捕获 |

## 6. 方法与局限

- 公式定位只用文本层：右对齐 `(n)` 与同一基线的 span 配对；本样张一张页内公式不跨页，跨页公式未覆盖。
- 符号含义来自样张自带的 `Symbols` 段；若论文没有符号说明，只能给 `unidentified`，不能替作者补定义。
- 无法识别的判据是「字体资源不是正文所用字体」且「无 ToUnicode CMap」，报告只给原始字节与坐标。
- 公式以样张声明的 ASCII 记法记录；真实论文若用 Type1 数学字体或 MathML，需要解析字体编码或 OMML，本轮未实现。
- 符号按「首次出现公式」排序；同一公式内多个符号的先后不再区分。

