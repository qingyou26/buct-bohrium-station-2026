# 统计分析报告：demo-two-group-example

> **示例，非评分案例（合成数据，仅用于演示 Skill 流程）**

- 状态：`ok`
- 分析模式：`two_group`；设计：independent groups (synthetic parallel design)
- 问题：Treated 与 Control 的酶活性是否存在差异？差异多大、区间多宽？
- 显著性水平：0.05；bootstrap 次数：2000；随机种子：20261214
- 数据：`C:\Users\lenovo\Documents\buct\station-p2\02-stat-analysis\examples\input\demo-two-group.csv`（sha256 前 12 位 `c7d68e84c6dc`，34 行，列：record_id, group, enzyme_activity, batch, note）

## 1. 数据检查与 n 对账

| 步骤 | n | 移除 | 说明 |
|---|---:|---:|---|
| raw_rows | 34 | 0 | rows read from csv |
| duplicates_removed | 32 | 2 | policy=exact; exact duplicate rows=2 |
| missing_required_listwise | 30 | 2 | rows with missing/invalid required fields excluded and counted |
| outlier_policy | 30 | 0 | policy=flag; flagged=1 |

缺失值（去重后）：

| 列 | 缺失数 |
|---|---:|
| record_id | 0 |
| group | 0 |
| enzyme_activity | 2 |
| batch | 0 |
| note | 29 |

- 重复行：完全重复 2 条；策略 `exact`，移除 2 条。
- 异常值：Tukey IQR (1.5*IQR) and modified z-score (MAD, |0.6745*(x-median)/MAD|>3.5); union used for sensitivity；标记 1 行。
- 单位：enzyme_activity=U/mL
- 字段类型（推断）：record_id=text；group=categorical；enzyme_activity=numeric；batch=categorical；note=categorical

## 2. 描述统计

### enzyme_activity（单位：U/mL）

| 组别 | n | Mean | SD | Median | Q1 | Q3 | IQR | Min | Max | Skew | 95% CI of mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Control | 16 | 19.419 | 1.355 | 19.4 | 18.425 | 20.175 | 1.75 | 17.2 | 22.1 | 0.375 | [18.697, 20.141] |
| Treated | 14 | 24.193 | 4.983 | 23 | 22.175 | 23.825 | 1.65 | 21.2 | 41.2 | 3.515 | [21.316, 27.07] |

## 3. 统计假设检查

| 组/变量 | n | 检验 | 统计量 | p | 结论 |
|---|---:|---|---:|---:|---|
| Control | 16 | D'Agostino-Pearson K2 normality test | 0.71 | 0.7011 | consistent_with_normality |
| Treated | 14 | D'Agostino-Pearson K2 normality test | 43.855 | <0.0001 | violates_normality |

- 方差齐性（Levene test (median-centered / Brown-Forsythe)）：统计量=0.681，df1=1，df2=28，p=0.4161，结论=consistent_with_homogeneity。
- 正态性总体判定：violated；方差齐性判定：ok。

## 4. 推断检验

- **主检验**：Mann-Whitney U test（原因：T03）
- 统计量：219.5；df：NA；p：0.0002；方向：Treated - Control
- 选择依据：At least one group violates normality (D'Agostino-Pearson p < alpha); Mann-Whitney U is the pre-specified robust choice. Parametric tests are reported as sensitivity only.

| 检验 | 统计量 | df | p | 角色 |
|---|---:|---:|---:|---|
| Mann-Whitney U test | 219.5 | NA | 0.0002 | primary |
| Student two-sample t-test | 3.688 | 28 | 0.0010 | secondary |
| Welch two-sample t-test | 3.474 | 14.683618094201883 | 0.0035 | secondary |


## 5. 效应量与 95% 置信区间

- 主要效应量：**rank-biserial correlation = 0.96**，95% CI [0.857, 1]，方向：Treated - Control，量级（约定）：large。
- 口径：2*U1/(n1*n2) - 1 for Treated vs Control; positive = Treated tends larger
- CI 方法：percentile bootstrap (B=2000, seed=20261214)
- 次要/敏感性效应量：Cohen's d = 1.35，95% CI [1.132, 3.989]；(mean(Treated) - mean(Control)) / pooled SD; positive = Treated larger
- 次要/敏感性效应量：Hedges' g = 1.313，95% CI [1.102, 3.881]；Cohen's d multiplied by small-sample correction J; positive = Treated larger

| 参数 | 估计 | 95% CI | 方法 | 角色 |
|---|---:|---|---|---|
| mean(Control) | 19.419 | [18.697, 20.141] | t-based 95% CI of the mean (df=15) | group_mean |
| mean(Treated) | 24.193 | [21.316, 27.07] | t-based 95% CI of the mean (df=13) | group_mean |
| mean difference (Treated - Control) | 4.774 | [1.84, 7.709] | t-based 95% CI from Welch two-sample t-test | secondary_parametric_check |
| rank-biserial correlation | 0.96 | [0.857, 1] | percentile bootstrap (B=2000, seed=20261214) | effect_size |
| Cohen's d | 1.35 | [1.132, 3.989] | percentile bootstrap of Cohen's d | effect_size |
| Hedges' g | 1.313 | [1.102, 3.881] | percentile bootstrap of Cohen's d scaled by Hedges' J=0.9730 | effect_size |

> A 95% CI describes uncertainty of the estimated parameter under the model; it is NOT the range containing 95% of individuals.

## 6. 多重比较校正

- 应用：False；Two groups and one pre-specified primary test; no multiplicity correction is needed. The three tests are alternative candidates chosen by assumptions, not three chances to find significance.
## 7. 结果解读

在 alpha=0.05 下，Treated 与 Control 的 enzyme_activity U/mL 差异达到统计显著性：Mann-Whitney U test（统计量=219.5，df=NA，p=0.0002，p 计算方法=置换检验（tie-corrected））。 主检验为非参数方法；rank-biserial correlation=0.96（95% CI [0.857, 1]；按约定阈值为大），均值差（Treated - Control）= 4.774 U/mL（Welch 参考 95% CI [1.84, 7.709]，仅作参数敏感性）。

- 统计显著性：True
- 实际意义：按常用约定阈值，rank-biserial correlation=0.96 属于“大”量级；这些阈值只是约定，是否具有实际/临床意义应结合领域最小重要差异、测量误差与代价判断。
- p 值提醒：p 值是在零假设（如两组分布位置相同或总体无关联）成立时，观察到当前或更极端数据的概率；它不是“差异为真的概率”，也不能单独说明效应大小。
- 置信区间提醒：95% CI 表示在当前模型与抽样假设下，该估计量的一个区间；它不代表 95% 的个体落在其中，也不能与 p 值分别解读为互相矛盾。

可以这样写：
- 在本样本中，Treated 的 enzyme_activity 均值高于 Control，均值差 4.774 U/mL（95% CI [1.84, 7.709]），Mann-Whitney U test p=0.0002，效应量为 rank-biserial correlation=0.96（95% CI [0.857, 1]；按约定阈值为大）。

不能这样写：
- 本结果证明处理有效/无效（'proves effective/ineffective'）。
- 两组完全相同（no difference），仅因为 p >= alpha。
- 差异必然真实存在（the difference is necessarily real）。
- 95% CI 包含 95% 的个体观测值。
- 统计显著就等于实际/临床意义重大。
- 仅凭本统计结果即可作因果推断。
- Mann-Whitney U 显著时直接表述为'均值差异显著'（它检验的是分布位置/随机优势；均值差仅作描述）。

前提与限制：
- 设计/前提：独立观测、配对结构或列联表独立性若不成立，上述 p 值和 CI 不可靠。
- 数据检查：n 对账：raw_rows → n=34（移除 0）；duplicates_removed → n=32（移除 2）；missing_required_listwise → n=30（移除 2）；outlier_policy → n=30（移除 0）；缺失值（去重后、必需字段处理前）：note=29，enzyme_activity=2 个缺失单元；必需字段缺失或无效的 2 行被整行排除（listwise），已计入 n 对账。；完全重复行 2 条；去重策略为 exact，实际移除 2 条（保留首次出现）。；异常值：按组内 IQR/修正 z 标记 1 行（30）；策略为 flag。
- 单位：U/mL（来自参数/数据字典）。
- 检验选择：Mann-Whitney U test（At least one group violates normality (D'Agostino-Pearson p < alpha); Mann-Whitney U is the pre-specified robust choice. Parametric tests are reported as sensitivity only.）。
- 正态性状态=violated；方差齐性状态=ok（alpha=0.05）。
- 统计显著不等于实际重要；p 值不是“差异为真的概率”，95% CI 也不是个体取值范围。
- 本分析未做样本量/功效计算、未校正未指定的多结局或多变量族；这些需要预先设计。
- 异常值敏感性分析：排除被标记的 1 行后 n=29，Student two-sample t-test p<0.0001，仍达到显著。 显著性结论未因排除离群点而改变，但效应量估计仍可能变化。

## 8. 图表建议

- **fig1**：boxplot_with_jitter（Two groups: the boxplot shows center/spread while jittered points expose small-n structure; adding mean marks prevents over-reading the median.）
  - 映射：{"x": "group", "y": "enzyme_activity", "overlays": ["all individual points", "mean marker with 95% CI"], "annotations": ["n per group", "primary test name and p", "effect size with 95% CI"]}
- **fig2**：qq_plot_by_group（Show the normality assumption behind the selected test; pair with the assumption_checks table.）
  - 映射：{"x": "theoretical quantiles", "y": "observed quantiles"}
- 避免：bar chart of means with error bars only (hides distribution and n)；3-D anything；pie chart

## 9. 可复核信息

- 脚本：scripts/analyze.py（版本 1.0.0；statkit 1.0.0）
- 命令：`scripts/analyze.py --case examples/input/demo-case-two-group.json --out examples/output/result.two-group.example.json --report examples/output/report.two-group.example.md --log examples/output/run_log.two-group.example.txt`
- 随机种子：20261214；bootstrap：2000；permutations：5000
- Python：3.12.14；平台：win32
- 输入 sha256：`c7d68e84c6dce1ee9855d155157d5ef48e5cc914b2e2075c6fba9deae351572d`

## 10. 不确定性与变更记录

### 不确定性
- [listwise_missing] 2 row(s) were excluded because a required field was missing or invalid; n dropped from 32 to 30. Counts by column: {"enzyme_activity": 2, "note": 29}
- [duplicate_rows_removed] 2 duplicate row(s) removed (policy=exact); removed row numbers: [33, 34]
- [outliers_flagged] 1 row(s) flagged by IQR/modified-z (rows: [30]); policy=flag. Flagging is not proof of measurement error.
- [assumption_violated] Normality rejected for Treated (p=<0.0001); primary test is the conservative/nonparametric choice.
- [normality_test_method] Normality is tested with the pure-standard-library D'Agostino-Pearson K2 (n>=8). If SciPy is available, cross-check with Shapiro-Wilk; do not silently swap tests.
- [example_synthetic_data] 示例，非评分案例（合成数据，仅用于演示 Skill 流程）
- [processing_note] mode=two_group

### 变更记录
- [load_data] read C:\Users\lenovo\Documents\buct\station-p2\02-stat-analysis\examples\input\demo-two-group.csv (34 rows, 5 columns)
- [deduplicate] policy=exact; exact duplicate rows=2; removed=2; row numbers=[33, 34]
- [missing_handling] listwise deletion of missing/invalid required fields: 2 row(s); n=32 -> 30
- [outlier_policy] policy=flag; flagged=1 row(s); primary n=30
- [assumptions] normality=violated; homogeneity=ok (alpha=0.05)
- [test_selection] rule T03; primary=Mann-Whitney U test
- [effect_and_ci] primary effect=rank-biserial correlation with 95% CI; standard-library D'Agostino-Pearson normality, bootstrap seed=20261214 B=2000
- [multiplicity] not applied: single pre-specified test
- [interpretation] p, effect size, 95% CI, n and assumptions reported together; no proof/causality wording; limitations listed
- [not_done] no sample-size/power calculation, no causal design adjustment, no correction for unspecified secondary outcomes
- [processing_note] mode=two_group
- [contract] all 13 output_contract field(s) present/mapped

---

示例，非评分案例（合成数据，仅用于演示 Skill 流程）
