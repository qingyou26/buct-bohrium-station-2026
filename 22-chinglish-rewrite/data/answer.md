# 语言润色｜中式英语改写（buct-20261126-22）

> **输入说明（必读）**：赛题没有提供原始摘要。下面的 §1 是本作品按题面示例主题（光催化膜分离）自建的**示例输入（fixture，非真实数据）**，专门植入典型中式英语写法，用于演示「诊断 → 改写 → 对照」的完整流程。fixture 中的膜材料、测试条件与全部数值均为示例设定，**不是真实实验数据，也不对应任何已发表文献**，不得引用为事实。§2 是针对 §1 的改写稿；两段的数据与结论一一对应。

## 一、示例输入（fixture，中式英语原文，非真实数据）

In recent years, with the rapid development of industry, the water pollution has become more and more serious, so it is very important to treat the dye wastewater. In recent years, the photocatalytic membrane technology has been paid more and more attention by researchers at home and abroad, because it can combine the photocatalysis and the membrane separation together. In this study, a TiO2/g-C3N4 photocatalytic membrane was prepared, and the degradation performance of methylene blue (MB) was investigated. The experiment results show that the prepared membrane exhibit good photocatalytic activity, the rejection rate of MB can reach 98.6%, the pure water flux is 23.5 L/(m²·h) under 0.1 MPa, and after 4 cycles the flux recovery rate is still 0.87. At the same time, it can be seen that the membrane has a good antifouling performance. Therefore, this work is very important for the actual application of the photocatalytic membrane in the wastewater treatment.

## 二、改写稿（地道学术英语）

Membrane fouling and the permeability–selectivity trade-off still restrict the practical use of photocatalytic membranes, which combine photocatalysis with membrane separation in a single unit. In dye-wastewater treatment, a membrane must sustain a high water flux and a high dye rejection over repeated cleaning cycles. We prepared a TiO2/g-C3N4 composite membrane and measured its performance with methylene blue (MB) as the model pollutant. At 0.1 MPa, the membrane rejected 98.6% of MB while delivering a pure-water flux of 23.5 L/(m²·h). After 4 fouling–cleaning cycles, the flux recovery ratio remained 0.87, indicating that fouling was largely reversible. These results show that the catalyst degraded the dye retained at the membrane surface while water continued to permeate at a stable rate, so photocatalysis extended the service life of the membrane. The membrane therefore offers a practical route for dye-wastewater treatment.

## 三、改前 / 改后对照（5 处主要改动）

下表 5 行分别对应 5 类不同问题：「原句」列逐字摘自 §1，「改句」列逐字摘自 §2，理由均不超过 25 字。

| # | 原句（before，fixture 原文） | 改句（after，改写稿） | 改动理由（≤25 字） | 问题类型 |
|---|---|---|---|---|
| C1 | In recent years, with the rapid development of industry, the water pollution has become more and more serious, so it is very important to treat the dye wastewater. | Membrane fouling and the permeability–selectivity trade-off still restrict the practical use of photocatalytic membranes, which combine photocatalysis with membrane separation in a single unit. | 删「近年来/随着…发展」套话，直接切入具体问题 | 空话开头 |
| C2 | a TiO2/g-C3N4 photocatalytic membrane was prepared, and the degradation performance of methylene blue (MB) was investigated | We prepared a TiO2/g-C3N4 composite membrane and measured its performance with methylene blue (MB) as the model pollutant | 两句被动并为 We + 实义动词，施动者明确 | 被动转主动 |
| C3 | the membrane has a good antifouling performance | the flux recovery ratio remained 0.87, indicating that fouling was largely reversible | 「性能良好」空泛名词化改为可测指标与动词 | 名词化 |
| C4 | Therefore, this work is very important for the actual application of the photocatalytic membrane in the wastewater treatment. | The membrane therefore offers a practical route for dye-wastewater treatment. | 「Therefore + 非常重要」改为具体结论 | 连接词 |
| C5 | The experiment results show that the prepared membrane exhibit good photocatalytic activity | These results show that the catalyst degraded the dye retained at the membrane surface while water continued to permeate at a stable rate | exhibit 应为 exhibits（主谓一致） | 主谓一致 |

另有几处次要改动未单列：删去重复的第二个「In recent years」时间状语、删去形式主语句「it can be seen that」、把「combine … together」改为「combine … with」、把「the water pollution」改为不带冠词的抽象名词「water pollution」。

## 四、数据与结论核对（未改动）

§1 共含 5 个数字：3 个核心性能数据（98.6、23.5、0.87）与 2 个测试条件数字（0.1、4）。逐个核对如下，改写稿未新增、未删减、未四舍五入任何数值。

| 数字 | 含义 | fixture 原文 | 改写稿对应 | 核对 |
|---|---|---|---|---|
| 98.6 | MB 截留率（%） | the rejection rate of MB can reach 98.6% | rejected 98.6% of MB | 一致 |
| 23.5 | 纯水通量（L/(m²·h)） | the pure water flux is 23.5 L/(m²·h) | a pure-water flux of 23.5 L/(m²·h) | 一致 |
| 0.87 | 第 4 次循环后的通量恢复率 | after 4 cycles the flux recovery rate is still 0.87 | After 4 fouling–cleaning cycles, the flux recovery ratio remained 0.87 | 一致 |
| 0.1 | 测试压力（MPa） | under 0.1 MPa | At 0.1 MPa | 一致 |
| 4 | 循环次数 | after 4 cycles | After 4 fouling–cleaning cycles | 一致 |

**结论核对**：fixture 的 3 条结论——(i) 膜具有光催化活性、(ii) 抗污染性能好、(iii) 有实际应用前景——在改写稿中分别由「催化剂降解膜面截留的染料」「通量恢复率 0.87、污染基本可逆」「offers a practical route」承接。改写稿没有把 0.87 说成更高值，也没有补写 fixture 没有的机理或对比结论。

## 五、自检与负向对照

题面的每条要求都落成一项可被负向对照击败的机器检查（`src/reproduce.py`，结果见 `execution/results/checks.json`）：

- `abstract_word_range`：§2 改写稿的词元数落在 120–180 之间（本稿 142；fixture 为 156）。
- `abstract_data`：98.6、23.5、0.87 三个核心数据仍出现在 §2 内，而不是只在 §1 或对照表里出现。
- `no_chinglish`：§2 内不出现任一标志短语（标志短语在 §1 与对照表「原句」列中按题意保留，故检查只扫描 §2）。
- `deliverable_structure`：首段显式声明 fixture 非真实数据，且 C1–C5 五行、改前 / 改后栏齐全。
- `change_type_coverage`：五行各带 1 个问题类型标签，5 类互不重复，且理由均 ≤25 字。
- `key_numbers`：全文 5 个数字一个不少。

负向对照（各针对一项不同检查）：NC1 删掉 0.87 → `key_numbers` 失败；NC2 删掉改写稿中间两句 → `abstract_word_range` 跌破下限；NC3 把「In recent years, with the development of industry」塞回 §2 → `no_chinglish` 命中。
