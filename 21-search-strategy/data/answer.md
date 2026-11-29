# 参考文献｜检索式与证据链整理（纳滤膜抗污染改性）

**赛题**：buct-20261126-21 ｜ **赛道**：参考文献 ｜ **交付物**：可复现检索式（3 库）+ 5 篇入选项的证据链 + 5 条排除记录

> **数据性质声明（示例，非真实文献）**：本报告中“检索式”部分是真实可执行的检索表达式（字段标识、布尔算符、时间限定、文献类型与语种限定全部写全，可直接粘贴到对应数据库的高级检索框）；而“检索结果条目 A–E”与“排除记录 X1–X5”是**构造数据（示例，非真实文献）**：作者、题名、刊名、卷期、页码、DOI 全部虚构，DOI 统一使用 10.5555 示例前缀；初检/去重/筛除的命中数（412/325/34/5 等）同样是为演示流程构造的数字。本报告**不代表任何真实文献**，不得作为真实检索证据、文献计量或系统综述数据使用。

## 一、检索策略与纳排标准

### 1.1 主题拆解（先拆概念，再写检索式）

| 概念块 | 中文表述 | 检索词（含同义词、缩写、拼写变体） | 使用字段 |
|---|---|---|---|
| P 研究对象 | 纳滤膜 | nanofiltration membrane*、NF membrane*、纳滤膜、NF膜 | TS= / TITLE-ABS-KEY() / SU= |
| I 干预（改性） | 抗污染改性 | antifouling、anti-fouling、biofouling、fouling-resistant、modif*、graft*、coat*、surface functionalization、polyelectrolyte multilayer、zwitterionic、改性、接枝、涂覆、表面功能化、两性离子 | TS= / TITLE-ABS-KEY() / SU= |
| O 结局 | 通量与污染行为 | flux recovery、flux decline、fouling rate、通量恢复率、污染速率 | **不设检索词** |
| S 研究类型 | 原始研究/综述 | DT=(Article OR Review)、DOCTYPE(ar)、DOCTYPE(re) | DT= / DOCTYPE() |

**P/O 口径说明**：结局（O）不设检索词。若把 “flux recovery” 之类指标写进检索式，摘要未报告指标的研究会被整条漏掉（这是检索式假阴性的主要来源）；结局改由纳入标准 E3 在筛选阶段判断。研究对象与干预两块必须同时命中（AND），块内同义词全部用 OR 展开，以降低漏检。

### 1.2 数据库与时间范围

数据库：Web of Science Core Collection、Scopus、CNKI 中国知网（共 3 个）

- **Web of Science Core Collection**（SCI-E，2015 年至今）：英文期刊主体库，支持 `TS=` 主题字段、`NEAR/n` 位置算符与 `PY=`、`DT=`、`LA=` 限定。
- **Scopus**（Elsevier，跨库英文文摘）：覆盖 WoS 未收录的英文期刊，字段用 `TITLE-ABS-KEY()`，时间用 `PUBYEAR`，类型用 `DOCTYPE()`。
- **CNKI 中国知网**（中文核心/EI 收录期刊）：补中文文献，字段用 `SU=`（主题），时间用发表时间限定。

时间范围：2015-01-01 至 2026-11-26（含端点；一律限定在“出版年/发表时间”字段，不用“入库时间”，避免旧文献重复入库造成偏移）。语种：英文 + 中文。检索日期：2026-11-26（三库同一日执行，减少库内更新造成的时间差）。

### 1.3 纳入与排除标准（先定标准，后看结果）

**纳入标准（全部满足）**

- **E1** 研究对象为纳滤膜（NF，截留分子量约 200–1000 Da）；超滤、反渗透、正渗透单独成篇者不纳入。
- **E2** 至少含一种抗污染改性措施：表面接枝、涂覆、共混、两性离子化、聚电解质多层组装等。
- **E3** 报告至少一项与污染相关的定量指标：通量恢复率、通量衰减速率、污染阻力、蛋白/污染物吸附量。
- **E4** 出版年落在 2015-01-01 至 2026-11-26。
- **E5** 同行评议期刊论文或专著章节，英文或中文全文可得；综述只用于追溯原始研究，本身不作为入选证据。

**排除标准（命中任一条即排除）**

- **X1** 主题不符：研究对象不是纳滤膜，或只报脱盐性能、无任何污染相关指标。
- **X2** 非原始研究：综述、会议摘要、社论、专利。
- **X3** 语种或全文不可得：非中英文，或无法获取全文。
- **X4** 重复记录：与已收录条目 DOI 相同或题名归一化后相同。
- **X5** 数据不可提取：仅给图、无数字或单位，无法录入证据表。

## 二、可复现检索式（Q1–Q3）

> 三条检索式均按各库官方高级检索语法书写；`#n` 为库内检索历史序号。时间限定、文献类型、语种限定逐条写在式内，不依赖界面勾选，保证换人执行也能复现。

### 2.1 Q1 · Web of Science Core Collection（高级检索，检索日期 2026-11-26）

```
#1  TS=("nanofiltration membrane*" OR "NF membrane*")
#2  TS=(antifouling OR "anti-fouling" OR biofouling OR (fouling NEAR/5 (resistant OR resistance)))
#3  TS=(modif* OR graft* OR coat* OR "surface functionalization" OR "polyelectrolyte multilayer" OR zwitterionic)
#4  #1 AND #2 AND #3
#5  TS=("membrane bioreactor" OR "MBR" OR "forward osmosis")
#6  #4 NOT #5
#7  #6 AND PY=(2015-2026) AND DT=(Article OR Review) AND LA=(English)
```

说明：#5 用来剔除“膜生物反应器/正渗透”语境下的抗污染研究（研究对象不是纳滤膜），但 `NOT` 有误伤风险，故把 #5 限得很窄；#7 一次性加齐出版年、文献类型与语种三个限定。

### 2.2 Q2 · Scopus（Advanced Search，检索日期 2026-11-26）

```
TITLE-ABS-KEY(
  ("nanofiltration membrane" OR "nanofiltration membranes" OR "NF membrane" OR "NF membranes")
  AND (antifouling OR "anti-fouling" OR biofouling OR "fouling resistance")
  AND (modification OR modified OR grafting OR coated OR "surface functionalization"
       OR "polyelectrolyte multilayer" OR zwitterionic)
)
AND PUBYEAR > 2014 AND PUBYEAR < 2027
AND (DOCTYPE(ar) OR DOCTYPE(re))
AND LANGUAGE(english)
```

说明：Scopus 不支持 WoS 的 `NEAR/n` 写法，故 Q2 用“同义词 OR 展开 + 三块 AND”实现同等精度；`PUBYEAR > 2014 AND PUBYEAR < 2027` 与 Q1 的 `PY=(2015-2026)` 等价（2015-01-01 至 2026-12-31，再按检索日截断到 2026-11-26）。

### 2.3 Q3 · CNKI 中国知网（专业检索，检索日期 2026-11-26）

```
SU=('纳滤膜' OR '纳滤' OR 'NF膜')
AND SU=('抗污染' OR '耐污染' OR '防污' OR '膜污染')
AND SU=('改性' OR '接枝' OR '涂覆' OR '表面功能化' OR '两性离子')
AND 年 BETWEEN ('2015','2026')
AND 来源类别=('EI' OR '核心期刊')
```

说明：CNKI 专业检索的年份限定在不同版本里字段名可能是 `年` 或 `PY`，`BETWEEN` 语法也可能提示改用界面“发表时间 2015-01-01 至 2026-11-26”；执行前按平台提示选择等价写法，两种写法在本报告中视为同一时间限定。`来源类别` 限定 EI/核心期刊，对应 E5 的同行评议要求。

### 2.4 算符清单（检索式里实际用到的每一类算符）

| 算符类型 | 写法 | 作用 | 使用次数 |
|---|---|---|---|
| 布尔 AND | `AND` | 概念块求交（研究对象 ∩ 干预） | 15 |
| 布尔 OR | `OR` | 块内同义词展开 | 36 |
| 布尔 NOT | `NOT` | 排除非纳滤膜语境 | 1 |
| 位置算符 NEAR/n | `NEAR/5` | 要求两词在 5 词内共现 | 1 |
| 短语检索（双引号） | `"..."` | 固定词组，避免拆词 | 16 |
| 截词检索（*） | `modif*` | 覆盖 modify/modified/modification | 5 |

三类布尔算符（AND / OR / NOT）全部用上，另加位置算符、短语检索与截词检索，合计 6 类；每一类的实际次数由 `src/reproduce.py` 从上面三个检索式代码块中重新数一遍，再与本表核对。

## 三、检索与筛选流程（构造数据，演示流程用）

| 阶段 | 记录数 | 说明 |
|---|---|---|
| 初检（Q1 + Q2 + Q3） | 412 | Q1 218 + Q2 143 + Q3 51 |
| 去重后 | 325 | 去除 DOI 或题名重复记录 87 条 |
| 题录筛选后 | 34 | 排除 291 条：X1 主题不符 168、X2 非原始研究 71、X3 语种/全文 29、X4 漏网重复 23 |
| 全文评估后 | 5 | 排除 29 条：X2 综述/会议 12、X5 数据不可提取 9、X3 全文不可得 5、X1 主题不符 3 |
| 最终入选 | 5 | 条目 A–E，见第四节 |

流程为“先去重、再题录筛选、最后全文评估”的三段式：412 − 87 = 325，325 − 291 = 34，34 − 29 = 5，各级数字与上一级可对账。**上述命中数、去重数、筛除数均为构造数据**，只用于演示“检索式 → 去重 → 筛选 → 证据链”的流程闭环，不能当作真实检索结果引用。

## 四、入选文献 A–E 与入选理由

入选文献：5 篇（A、B、C、D、E），逐条给出入选理由与可复核的证据要素。

| 编号 | 检索结果条目（示例，非真实文献） | 来源库/检索式 | 入选理由 | 证据要素（可复核） |
|---|---|---|---|---|
| A | ZHOU L, KIM S. Zwitterionic grafting of nanofiltration membranes for protein fouling control[J]. Journal of Membrane Science, 2022, 655: 120533. DOI: 10.5555/jms.2022.120533 | Q1 / Scopus 同时命中 | 研究对象为纳滤膜（E1），采用两性离子接枝改性（E2），报告通量恢复率与多循环污染测试（E3），2022 年出版（E4），期刊论文全文可得（E5）；与 B 的聚电解质多层路线互补，用于对比“化学接枝”与“层层组装”两类改性 | 通量恢复率、污染循环次数、接触角、表面荷电性 |
| B | BROWN A, GARCIA M. Layer-by-layer polyelectrolyte coatings for antifouling nanofiltration[J]. Desalination, 2020, 480: 114320. DOI: 10.5555/des.2020.114320 | Q1 命中 | 纳滤膜 + 聚电解质多层组装（E1、E2），报告通量衰减与污染阻力（E3），2020 年（E4），全文可得（E5）；多层组装是涂覆类改性的代表路线，可与 A 的接枝路线对照 | 层数、通量衰减曲线、污染阻力、清洗恢复率 |
| C | 陈曦, 黄晓. 氧化石墨烯共混改性纳滤膜的抗污染性能[J]. 水处理技术, 2020, 46(2): 55-61. DOI: 10.5555/wtt.2020.0207 | Q3 命中 | 中文核心期刊，纳滤膜 + 共混改性（E1、E2），报告牛血清白蛋白污染后的通量恢复与染料截留（E3），2020 年（E4），中文全文可得（E5）；补齐中文文献，避免只依赖英文库的收录偏倚 | 通量恢复率、截留率、接触角、片层添加量 |
| D | NAKAMURA K, SATO T. Polydopamine-assisted antifouling coating on thin-film composite nanofiltration membranes[J]. Journal of Membrane Science, 2019, 585: 117-126. DOI: 10.5555/jms.2019.117126 | Q1 命中 | 纳滤膜 + 聚多巴胺涂覆（E1、E2），报告污染速率与清洗后通量恢复（E3），2019 年（E4），全文可得（E5）；涂覆路线与 A、B 的接枝/组装路线形成第三条技术路线对照 | 涂层厚度、污染速率、清洗恢复率、稳定性测试时长 |
| E | TANAKA Y. Fouling control of nanofiltration membranes in pilot-scale water treatment[J]. Desalination, 2023, 548: 116280. DOI: 10.5555/des.2023.116280 | Q1 命中 | 纳滤膜 + 抗污染改性在中试规模验证（E1、E2），报告中试装置的通量与污染速率（E3），2023 年（E4），全文可得（E5）；提供“实验室配方 → 中试”的外推证据，是 5 篇中唯一的规模化研究 | 中试通量、污染速率、清洗周期、进水水质 |

**入选理由的共同结构**：每条先对齐 E1–E5 五项纳入标准，再说明它在 5 篇中的角色（路线对照 / 语种补齐 / 规模外推），最后列出可从原文提取的证据要素字段。这样每条入选都能被第三方按字段复核，而不是只写“相关性强”。

## 五、排除记录 X1–X5 与排除理由

排除理由：5 条，分别对应 X1–X5 五个排除标准，每条给出排除阶段与判定依据。

| 编号 | 排除条目（示例，非真实文献） | 排除阶段 | 排除理由 | 依据标准 |
|---|---|---|---|---|
| X1 | LI M, ZHOU Q. Antifouling reverse osmosis membranes for brackish water desalination[J]. Desalination, 2021, 500: 114900. DOI: 10.5555/des.2021.114900 | 题录筛选 | 研究对象是反渗透膜而非纳滤膜，且只报告脱盐率与通量，没有任何污染相关定量指标，无法回答本主题问题 | X1 主题不符 |
| X2 | WANG H. A review of antifouling modification of nanofiltration membranes[J]. Membranes, 2019, 9(3): 41. DOI: 10.5555/mem.2019.0304 | 全文评估 | 综述文章，虽主题吻合但不含原始实验数据，不能作为入选证据；仅用于追溯其引用的原始研究（雪球法） | X2 非原始研究 |
| X3 | GARCIA P, LOPEZ R. Modification de membranas de nanofiltracion[J]. Revista de Membranas, 2020, 12(2): 33-40. DOI: 10.5555/rm.2020.0203 | 题录筛选 | 西班牙语期刊论文，超出中英文语种限定；且无法获取可读全文，无法提取数据完成证据表 | X3 语种/全文不可得 |
| X4 | ZHOU L, KIM S. Zwitterionic grafting of nanofiltration membranes for protein fouling control[J]. Journal of Membrane Science, 2022, 655: 120533. DOI: 10.5555/jms.2022.120533 | 题录筛选 | 与条目 A 的 DOI 完全相同（题名亦一致），属不同库导出造成的重复记录，只保留首次出现的 A | X4 重复记录 |
| X5 | SMITH J. Surface modification of nanofiltration membranes: an experimental study[J]. Journal of Water Process Engineering, 2021, 40: 101950. DOI: 10.5555/jwpe.2021.101950 | 全文评估 | 全文仅给出 SEM 形貌图与定性描述，没有通量恢复率、污染速率等数字或单位，无法录入证据要素表，按数据不可提取排除 | X5 数据不可提取 |

**排除记录的写法要求**：每条必须写清“在哪个阶段被排除 + 命中了哪条排除标准 + 具体理由”，只写“不相关”不算排除理由，因为下游无法复核。

## 六、证据链与复现步骤

### 6.1 每条记录随附的可复核字段

| 字段 | 取值示例 | 作用 |
|---|---|---|
| 记录号 | A–E / X1–X5 | 与第四、五节一一对应 |
| 检索式版本 | Q1-WoS-20261126 | 锁定“哪条式子的结果”，改式即换版本号 |
| 命中库 | WoS / Scopus / CNKI | 判断重复来源与收录偏倚 |
| 导出格式 | RIS / CSV | 保证题录字段可回溯 |
| 决策码 | E1–E5 / X1–X5 | 入选或排除的唯一依据 |
| 证据要素 | 通量恢复率、污染速率等字段名 | 第三方按字段回原文核对 |

### 6.2 复现步骤

1. 在 WoS 高级检索中逐条执行 Q1 的 #1–#7，检索日期固定为 2026-11-26，导出 RIS，命名 `Q1-WoS-20261126.ris`。
2. 在 Scopus Advanced Search 执行 Q2，导出 CSV，命名 `Q2-Scopus-20261126.csv`。
3. 在 CNKI 专业检索执行 Q3（年份限定按 2.3 的等价写法），导出 NoteExpress/EndNote 格式，命名 `Q3-CNKI-20261126.ris`。
4. 去重：先按 DOI 精确匹配，再按题名归一化（去标点、统一大小写）匹配，两步都判为重复才删除；删除记录写入 X4。
5. 题录筛选：两人背对背按 E1–E5 / X1–X5 打决策码，分歧交第三人裁决，裁决理由写进决策日志。
6. 全文评估：按证据要素表逐字段抄录数据；无数字或单位者判 X5，非中英文或无全文者判 X3。
7. 复核：用第 1–6 步重跑一遍，若入选集合变化，说明检索式或标准有歧义，回到第一步修式而不是直接改结论。

### 6.3 检索式版本表

| 版本号 | 数据库 | 时间限定写法 | 类型/语种限定 | 检索日期 |
|---|---|---|---|---|
| Q1-WoS-20261126 | Web of Science Core Collection | `PY=(2015-2026)` | `DT=(Article OR Review)`、`LA=(English)` | 2026-11-26 |
| Q2-Scopus-20261126 | Scopus | `PUBYEAR > 2014 AND PUBYEAR < 2027` | `DOCTYPE(ar)`/`DOCTYPE(re)`、`LANGUAGE(english)` | 2026-11-26 |
| Q3-CNKI-20261126 | CNKI 中国知网 | `年 BETWEEN ('2015','2026')` | `来源类别=('EI' OR '核心期刊')` | 2026-11-26 |

## 七、声明与限制

1. **真实部分**：第二、六节的检索表达式按 WoS / Scopus / CNKI 官方高级检索语法书写，字段标识、布尔算符、位置算符、截词、时间限定、类型与语种限定均写全，可直接粘贴执行；检索式本身可复现。
2. **构造部分**：检索结果条目 A–E、排除记录 X1–X5，以及 412/218/143/51/87/291/29 等命中与筛除数字，全部为构造数据（示例，非真实文献）。作者、题名、刊名、卷期、页码、DOI 均虚构，DOI 使用 10.5555 示例前缀，**不代表任何真实文献**，不得用于真实综述、文献计量或任何形式的引用。
3. **未实际执行**：本报告未联网执行三个库的检索，也未导入任何真实题录；上表命中数为构造值，真实执行时数量必然不同，但流程与检索式不变。
4. **检索式局限**：只覆盖 3 个库，未含 Embase、PubMed、专利库与学位论文库；未做引文追溯（雪球法）与前向引证，可能漏掉未被这三库收录的区域性研究；`NOT` 排除膜生物反应器/正渗透语境存在误伤风险，须在全文评估阶段抽查被排除记录。
5. **字段名差异**：CNKI 的年份字段名与 `BETWEEN` 语法在不同版本间存在差异，WoS 的 `PY=(2015-2026)` 在部分镜像站需写成 `PY=2015-2026`；执行前按平台提示选择等价写法，报告已注明等价关系。
6. **规模**：入选仅 5 篇，只用于演示“检索式—筛选—证据链”的闭环，不构成对纳滤膜抗污染改性领域的完整综述。
