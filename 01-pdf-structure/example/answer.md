# 双栏论文结构化解析结果

解析对象：`data/paper.pdf`（3 页，双栏正文，1 个跨页表格，2 个行间公式，1 处无文本层的图像区域）。
坐标与块号由解析器从 PDF 文本层重建，不是人工录入。

## 1. 章节标题

| # | 标题 | 页码 | 块号 |
|---|---|---|---|
| 1 | 1. Introduction | p01 | `p01-b005` |
| 2 | 2. Materials and Methods | p01 | `p01-b008` |
| 3 | 3. Results and Discussion | p01 | `p01-b014` |
| 4 | 4. Mechanism Analysis | p02 | `p02-b003` |
| 5 | 5. Conclusion | p03 | `p03-b003` |
| 6 | 6. Outlook | p03 | `p03-b005` |

## 2. 每段首句

摘要段（不计入正文段数）：`p01-b004`，首句 “Abstract: Polydopamine (PDA) coatings were deposited on polyethersulfone (PES) ultrafiltration membranes to improve surface hydrophilicity and antifouling performance.”。

正文共 16 段。

| # | 首句 | 页码 | 块号 |
|---|---|---|---|
| 1 | Ultrafiltration membranes are widely used in water treatment, food processing and biopharmaceutical separation. | p01 | `p01-b006` |
| 2 | Surface modification is the standard route to control fouling. | p01 | `p01-b007` |
| 3 | PES membranes with a nominal molecular weight cut-off of 50 kDa were used as received. | p01 | `p01-b009` |
| 4 | The pure water flux was measured in a cross-flow cell at 0.1 MPa and 25 deg C. | p01 | `p01-b010` |
| 5 | Rejection was measured with a 1 g L-1 bovine serum albumin solution at pH 7.4 and the concentration was read at 280 nm. | p01 | `p01-b012` |
| 6 | Static water contact angles were measured with 2 uL droplets and five points were averaged for each sample. | p01 | `p01-b013` |
| 7 | Table 1 summarises the permeability and rejection of the whole series. | p01 | `p01-b015` |
| 8 | The pure water flux follows the opposite trend. | p01 | `p01-b016` |
| 9 | Rejection rises from 92.1% to 98.6% over the same interval and then plateaus. | p02 | `p02-b001` |
| 10 | Fouling resistance was quantified by the flux recovery ratio after three cycles. | p02 | `p02-b002` |
| 11 | The deposition proceeds through the oxidation of dopamine to quinone, followed by intramolecular cyclisation and oxidative polymerisation. | p02 | `p02-b004` |
| 12 | The permeability loss has two contributions. | p02 | `p02-b005` |
| 13 | The rejection of the modified membrane can be described by the same sieving model once the effective pore radius is replaced by the radius of the coated pore. | p02 | `p02-b007` |
| 14 | The calculated radius decreases from 4.2 nm for the pristine membrane to 3.1 nm after 12 h. | p02 | `p02-b009` |
| 15 | Polydopamine deposition for 6 h gives the best compromise between permeability and selectivity for the PES membranes studied here. | p03 | `p03-b004` |
| 16 | Two questions remain open. | p03 | `p03-b006` |

## 3. 表格

- 行列数：**表头 + 9 数据行 × 5 列**
- 跨页：p02 → p03，续页标题为 “Table 1 (continued)”
- 块号：`p02-t001`

## 4. 公式

| 编号 | 内容 | 页码 | 块号 |
|---|---|---|---|
| (1) | `J = V / (A * t * dP)` | p01 | `p01-b011` |
| (2) | `R = (1 - Cp / Cf) * 100%` | p02 | `p02-b008` |

## 5. 读不出的部分

- p02，`p02-m001`：243×46 pt 的填充区域，无文本层，判定为 **missing**，不做猜测。
