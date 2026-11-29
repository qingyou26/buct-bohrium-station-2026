# 语言润色｜时态与主谓一致审校（buct-20261126-24）

> **输入说明（必读）**：赛题没有提供原始段落。§1 是本作品按题面主题（膜分离的方法与结果）自建的**示例输入（fixture，构造材料，非真实实验记录）**：段落由作者撰写，其中膜材料、测试条件与数值均为示例设定，**不是真实实验数据，也不对应任何已发表文献**，不得引用为事实；段内 8 处语病是为演示审校流程而刻意植入的。§2 是逐处修正后的修改稿，§3 用 8 行表格列出原句、改句、问题类型与语法依据。

## 一、原句（fixture，205 词，含 8 处错误）

Polyethersulfone (PES) ultrafiltration membranes were prepared by non-solvent-induced phase separation from a casting solution that contained polyvinylpyrrolidone (PVP) as a pore former. The casting solution is stirred at 60 °C for 12 h and then degassed for 4 h. The membranes were cast with a 200 μm doctor blade and immediately immersed in a 25 °C water bath. The residual solvent is removed by soaking the membranes in deionised water for 24 h. Each sample was cut from a ultrafiltration membrane sheet and mounted in a cross-flow cell with an effective area of 12.6 cm². The pure-water flux of each membrane were measured at 0.1 MPa, and the rejection of bovine serum albumin (BSA) was determined at 280 nm with a UV–vis spectrophotometer. The surface morphology was observed with a scanning electron microscope. The contact angles of the modified membranes was 62° on average. The zeta potential measurements were performed at three pH value to assess the surface charge of the membranes. After four fouling–cleaning cycles, the flux recovery ratio is 0.87. The membranes showed a lower flux decline after three cleaning cycle. Overall, the modified membranes exhibited better antifouling performance than the pristine membranes, and the results were reproducible in duplicate runs.

## 二、修改稿（统一为一般过去时）

Polyethersulfone (PES) ultrafiltration membranes were prepared by non-solvent-induced phase separation from a casting solution that contained polyvinylpyrrolidone (PVP) as a pore former. The casting solution was stirred at 60 °C for 12 h and then degassed for 4 h. The membranes were cast with a 200 μm doctor blade and immediately immersed in a 25 °C water bath. The residual solvent was removed by soaking the membranes in deionised water for 24 h. Each sample was cut from an ultrafiltration membrane sheet and mounted in a cross-flow cell with an effective area of 12.6 cm². The pure-water flux of each membrane was measured at 0.1 MPa, and the rejection of bovine serum albumin (BSA) was determined at 280 nm with a UV–vis spectrophotometer. The surface morphology was observed with a scanning electron microscope. The contact angles of the modified membranes were 62° on average. The zeta potential measurements were performed at three pH values to assess the surface charge of the membranes. After four fouling–cleaning cycles, the flux recovery ratio was 0.87. The membranes showed a lower flux decline after three cleaning cycles. Overall, the modified membranes exhibited better antifouling performance than the pristine membranes, and the results were reproducible in duplicate runs.

## 三、修改表（8 行）

8 处修改覆盖 4 类问题：时态 3 处（E1、E2、E7）、主谓一致 2 处（E4、E5）、单复数 2 处（E6、E8）、冠词 1 处（E3）。修改稿只改这 8 处，其余措辞与 fixture 完全一致；方法与结果两段都统一为一般过去时。

| # | 原句（fixture，错误） | 改句（修改稿） | 问题类型 | 语法依据 |
|---|---|---|---|---|
| E1 | The casting solution is stirred at 60 °C for 12 h | The casting solution was stirred at 60 °C for 12 h | 时态 | 方法与制备步骤描述已完成的实验动作，须用一般过去时，并与同段 were prepared 保持一致 |
| E2 | The residual solvent is removed by soaking the membranes in deionised water for 24 h | The residual solvent was removed by soaking the membranes in deionised water for 24 h | 时态 | 同一方法段内时态须统一；去溶剂是已完成动作，用 was removed |
| E3 | Each sample was cut from a ultrafiltration membrane sheet | Each sample was cut from an ultrafiltration membrane sheet | 冠词 | ultrafiltration 以元音音素 /ʌ/ 开头，不定冠词用 an 而非 a |
| E4 | The pure-water flux of each membrane were measured at 0.1 MPa | The pure-water flux of each membrane was measured at 0.1 MPa | 主谓一致 | 主语中心词 flux 为单数，谓语用 was；of each membrane 只是修饰语，不改变主语的数 |
| E5 | The contact angles of the modified membranes was 62° on average | The contact angles of the modified membranes were 62° on average | 主谓一致 | 主语中心词 angles 为复数，谓语用 were |
| E6 | The zeta potential measurements were performed at three pH value | The zeta potential measurements were performed at three pH values | 单复数 | 数词 three 后接可数名词，须用复数 values |
| E7 | After four fouling–cleaning cycles, the flux recovery ratio is 0.87 | After four fouling–cleaning cycles, the flux recovery ratio was 0.87 | 时态 | 结果句陈述已完成实验的观测值，用一般过去时 was，与全段时态一致 |
| E8 | The membranes showed a lower flux decline after three cleaning cycle | The membranes showed a lower flux decline after three cleaning cycles | 单复数 | 数词 three 修饰可数名词 cycle，须用复数 cycles |

## 四、自检与负向对照

题面的四项要求分别落成一项可被击败的机器检查（`src/reproduce.py`，结果见 `execution/results/checks.json`）：

- `revision_rows`：§3 恰有 8 行（E1–E8）修改记录，删掉任一行即失败。
- `error_type_coverage`：8 行覆盖时态、主谓一致、单复数、冠词 4 类问题（≥3 类且去重）。
- `revised_clean`：§2 修改稿内不再出现 fixture 的 8 个错误串（is stirred / is removed / a ultrafiltration / were measured / was 62° / three pH value. / ratio is 0.87 / three cleaning cycle.）。
- `tense_consistency`：§2 中方法与结果的关键谓语均为过去时（were prepared、was stirred、was measured、showed、was 0.87）。
- `no_present_tense`：§2 内不出现 is / are / has / have 等现在时谓语，证明「方法过去时、结果过去时」已统一。
- `fixture_labeled`：首段显式声明 §1 为 fixture、构造材料与非真实实验记录。

负向对照（`controls`，各针对一项不同检查）：NC1 删掉 E7 行 → `revision_rows` 失败；NC2 把 E3 的问题类型改成「时态」→ `error_type_coverage` 失败（冠词类消失）；NC3 把修改稿的 was 0.87 改回 is 0.87 → `revised_clean` 失败（同时 `tense_consistency`、`no_present_tense` 也被打掉，说明时态检查不是空转）。
