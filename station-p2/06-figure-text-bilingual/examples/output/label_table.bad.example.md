# 标签核对表 — example-figure-001

> 示例，非评分案例（故意留缺陷的坏稿，用于证明核对器能抓到问题）

- 目标语言版本：bilingual
- 审核结论：fail
- 阻塞 / 警告 / 提示：24 / 4 / 0
- 标签数 / 已读回 / 通过：5 / 4 / 0
- 生成工具：label_audit.py v1.0

| ID | 位置 | 角色 | 修正前 | 期望文字 | 图中实测 | 文字一致 | 语言版本 | 符号/单位 | 双语对齐 | 排版 | 结论 | 问题代码 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| L01 | panel (a) x-axis title | axis-title | Irradation time (min) | 光照时间 (min) / Irradiation time (min) | 光照时间 (min) / Irradiation time (min) | ✓ | ✓ | ✓ | ✓ | ✗ | fail | E_BILINGUAL_FORMAT, E_LINE_TOO_WIDE |
| L02 | panel (a) y-axis title | axis-title | Degration rate (%) | — | Degradation rate (%) | — | ✗ | ✓ | ✗ | ✓ | fail | E_MISSING_TEXT, E_NO_PROVIDED, E_BILINGUAL_INCOMPLETE, E_MISSING_EXPECTED, E_PROVIDED_MISSING_FROM_CASE |
| L03 | panel (a) legend entry 2 | legend-entry | 0.1 g/L cataylst | 0.1 g/L 催化剂<br>0.1 g/L cataylst | 0.1 g/L 催化剂<br>0.1 g/L cataylst | ✓ | ✓ | ✓ | ✓ | ✗ | fail | E_MISSPELLING_HINT, E_FONT_MISMATCH, E_OVERLAP, E_PROVIDED_DEVIATES_FROM_CASE |
| L04 | panel (b) inset annotation | annotation | BET surface area (m2/g) | BET 比表面积 (m²/g)<br>BET surface area (m2/g) | — | — | ✓ | ✗ | ✓ | ✓ | fail | E_TEXT_DEVIATES, E_SYMBOL_UNIT, E_NO_OBSERVATION |
| L05 | reaction-condition annotation under panel (b) | annotation | 25oC, 1 atm | 25 °C，1 atm<br>25 °C, 2 atm | 25oC, 1 atm | ✗ | — | ✓ | ✗ | ✗ | fail | E_TEXT_DEVIATES, E_TOKEN_LOST, E_TOKEN_ADDED, E_BILINGUAL_TOKEN_MISMATCH, E_OBSERVED_MISMATCH, E_RESIDUE, E_FONT_TOO_SMALL |

## 阻塞项

- **global** `E_TARGET_LABEL_MISSING`：目标标签在改后台账中不存在
- **global** `E_NON_TARGET_CHANGED`：非目标标签文字被改动（本 Skill 只允许改目标标签）
- **global** `E_INVARIANT_CHANGED`：不变量 I01（series_colors）改后与改前不同
- **global** `E_INVARIANT_UNVERIFIED`：不变量 I02 缺少 verified_by（怎么确认的）
- **L01** `E_LINE_TOO_WIDE`：有行超出角色行宽上限（16.0 em），请按语义换行而不是缩字号
- **L02** `E_MISSING_TEXT`：缺少 zh 版本的 text（计划输出文字）
- **L02** `E_NO_PROVIDED`：案例未给出 zh 版本的 provided（正确文字来源）
- **L02** `E_BILINGUAL_INCOMPLETE`：双语版本缺少中文侧
- **L02** `E_MISSING_TEXT`：缺少 text.bilingual（双语显示串）
- **L02** `E_MISSING_EXPECTED`：无法得到期望的双语文字
- **L02** `E_PROVIDED_MISSING_FROM_CASE`：plan.provided 缺少案例给定的 zh 文本
- **L03** `E_FONT_MISMATCH`：实际使用字体与案例字体要求不一致
- **L03** `E_OVERLAP`：文字框与受保护图形区域重叠（global #2）
- **L03** `E_PROVIDED_DEVIATES_FROM_CASE`：plan.provided.en 与案例给定文本不一致
- **L04** `E_TEXT_DEVIATES`：en 版本文字与案例给定文本不一致
- **L04** `E_SYMBOL_UNIT`：符号/单位不规范：unit exponent written inline（m2 → m²）
- **L04** `E_NO_OBSERVATION`：改后标签台账里没有这个标签（无法证明已修正）
- **L05** `E_TEXT_DEVIATES`：en 版本文字与案例给定文本不一致
- **L05** `E_TOKEN_LOST`：en 版本相对案例给定文本少了数字/单位（疑似删科学限定语）
- **L05** `E_TOKEN_ADDED`：en 版本相对案例给定文本多了数字/单位
- **L05** `E_BILINGUAL_TOKEN_MISMATCH`：中英两侧的数字 token 不一致（对照表可能漏/多数字）
- **L05** `E_OBSERVED_MISMATCH`：最终图稿读回的文字与期望不一致
- **L05** `E_RESIDUE`：改后文字仍残留原错误文本片段
- **L05** `E_FONT_TOO_SMALL`：字号 6.0 pt 低于角色下限 7.0 pt

## 警告（需人工确认）

- **global** `E_FONT_INCONSISTENT`：同一角色（annotation）字号不一致：6.0–8.0 pt
- **global** `E_OBSERVED_SOURCE_MISSING`：after_labels 未记录来源（应写明从哪里读回，如视觉复核最终图稿）
- **L01** `E_BILINGUAL_FORMAT`：text.bilingual 与按 bilingual_join/bilingual_order 拼接的结果不同（仅格式不同可接受，需确认内容齐全）
- **L03** `E_MISSPELLING_HINT`：常见错拼提示：cataylst → catalyst（以案例给定文本为准）

## 不变量复核

| ID | 属性 | before == after | 复核方式 |
|---|---|---|---|
| I01 | series_colors | ✗ | 坏稿示例：颜色被改 |
| I02 | data_geometry | ✗ | — |
| I03 | legend_mapping | ✓ | 坏稿示例：图例核对 |

