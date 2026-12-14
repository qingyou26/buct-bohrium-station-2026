# 标签核对表 — example-figure-001

> 示例，非评分案例（合成图稿；图稿不在本包中）

- 目标语言版本：bilingual
- 审核结论：pass
- 阻塞 / 警告 / 提示：0 / 0 / 0
- 标签数 / 已读回 / 通过：5 / 5 / 5
- 生成工具：label_audit.py v1.0

| ID | 位置 | 角色 | 修正前 | 期望文字 | 图中实测 | 文字一致 | 语言版本 | 符号/单位 | 双语对齐 | 排版 | 结论 | 问题代码 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| L01 | panel (a) x-axis title | axis-title | Irradation time (min) | 光照时间 (min)<br>Irradiation time (min) | 光照时间 (min)<br>Irradiation time (min) | ✓ | ✓ | ✓ | ✓ | ✓ | pass | — |
| L02 | panel (a) y-axis title | axis-title | Degration rate (%) | 降解率 (%)<br>Degradation rate (%) | 降解率 (%)<br>Degradation rate (%) | ✓ | ✓ | ✓ | ✓ | ✓ | pass | — |
| L03 | panel (a) legend entry 2 | legend-entry | 0.1 g/L cataylst | 0.1 g/L 催化剂<br>0.1 g/L catalyst | 0.1 g/L 催化剂<br>0.1 g/L catalyst | ✓ | ✓ | ✓ | ✓ | ✓ | pass | — |
| L04 | panel (b) inset annotation | annotation | BET surface area (m2/g) | BET 比表面积 (m²/g)<br>BET surface area (m²/g) | BET 比表面积 (m²/g)<br>BET surface area (m²/g) | ✓ | ✓ | ✓ | ✓ | ✓ | pass | — |
| L05 | reaction-condition annotation under panel (b) | annotation | 25oC, 1 atm | 25 °C，1 atm<br>25 °C, 1 atm | 25 °C，1 atm<br>25 °C, 1 atm | ✓ | — | ✓ | ✓ | ✓ | pass | — |

## 不变量复核

| ID | 属性 | before == after | 复核方式 |
|---|---|---|---|
| I01 | series_colors | ✓ | 示例：改前/改后图稿目视复核（合成造数） |
| I02 | data_geometry | ✓ | 示例：重新清点数据点与柱数（合成造数） |
| I03 | legend_mapping | ✓ | 示例：逐项核对图例色块与系列标记（合成造数） |

