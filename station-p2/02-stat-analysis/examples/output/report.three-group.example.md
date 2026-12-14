# 统计分析报告：demo-three-group-example

> **示例，非评分案例（合成数据，仅用于演示 Skill 流程）**

- 状态：`ok`
- 分析模式：`multi_group`；设计：independent groups (synthetic dose levels)
- 问题：Low、Medium、High 三个剂量组的株高总体是否存在差异？哪些组对在 Holm 校正后仍显著？
- 显著性水平：0.05；bootstrap 次数：2000；随机种子：20261214
- 数据：`C:\Users\lenovo\Documents\buct\station-p2\02-stat-analysis\examples\input\demo-three-group.csv`（sha256 前 12 位 `8a5f77c5d313`，48 行，列：record_id, dose, plant_height_cm, batch, note）

## 1. 数据检查与 n 对账

| 步骤 | n | 移除 | 说明 |
|---|---:|---:|---|
| raw_rows | 48 | 0 | rows read from csv |
| duplicates_removed | 46 | 2 | policy=exact; exact duplicate rows=2 |
| missing_required_listwise | 45 | 1 | rows with missing/invalid required fields excluded and counted |
| outlier_policy | 45 | 0 | policy=flag; flagged=0 |

缺失值（去重后）：

| 列 | 缺失数 |
|---|---:|
| record_id | 0 |
| dose | 0 |
| plant_height_cm | 1 |
| batch | 0 |
| note | 45 |

- 重复行：完全重复 2 条；策略 `exact`，移除 2 条。
- 异常值：Tukey IQR (1.5*IQR) and modified z-score (MAD, |0.6745*(x-median)/MAD|>3.5); union used for sensitivity；标记 0 行。
- 单位：plant_height_cm=cm
- 字段类型（推断）：record_id=text；dose=categorical；plant_height_cm=numeric；batch=categorical；note=categorical

## 2. 描述统计

### plant_height_cm（单位：cm）

| 组别 | n | Mean | SD | Median | Q1 | Q3 | IQR | Min | Max | Skew | 95% CI of mean |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Low | 15 | 18.22 | 0.997 | 18.2 | 17.55 | 18.95 | 1.4 | 16.5 | 19.8 | -0.075 | [17.668, 18.772] |
| Medium | 15 | 21.98 | 0.978 | 22 | 21.4 | 22.8 | 1.4 | 20.2 | 23.4 | -0.289 | [21.439, 22.521] |
| High | 15 | 26.94 | 1.016 | 27 | 26.2 | 27.7 | 1.5 | 25.2 | 28.5 | -0.165 | [26.377, 27.503] |

## 3. 统计假设检查

| 组/变量 | n | 检验 | 统计量 | p | 结论 |
|---|---:|---|---:|---:|---|
| Low | 15 | D'Agostino-Pearson K2 normality test | 0.323 | 0.8507 | consistent_with_normality |
| Medium | 15 | D'Agostino-Pearson K2 normality test | 0.595 | 0.7425 | consistent_with_normality |
| High | 15 | D'Agostino-Pearson K2 normality test | 0.719 | 0.6981 | consistent_with_normality |

- 方差齐性（Levene test (median-centered / Brown-Forsythe)）：统计量=0.009，df1=2，df2=42，p=0.9911，结论=consistent_with_homogeneity。
- 正态性总体判定：ok；方差齐性判定：ok。

## 4. 推断检验

- **主检验**：One-way ANOVA（原因：T05）
- 统计量：288.565；df：2, 42；p：<0.0001；方向：omnibus: any difference among groups
- 选择依据：Normality and variance homogeneity are consistent with the data; one-way ANOVA is primary.

| 检验 | 统计量 | df | p | 角色 |
|---|---:|---:|---:|---|
| One-way ANOVA | 288.565 | 2 / 42 | <0.0001 | primary |
| Welch ANOVA | 276.127 | 2 / 27.99 | <0.0001 | secondary |
| Kruskal-Wallis H test | 39.13 | 2 | <0.0001 | secondary |


## 5. 效应量与 95% 置信区间

- 主要效应量：**eta squared = 0.932**，95% CI [0.914, 0.957]，方向：omnibus，量级（约定）：large。
- 口径：SS_between / SS_total for one-way ANOVA (equal-variance decomposition)
- CI 方法：percentile bootstrap (B=2000, seed=20261214)
- 次要/敏感性效应量：omega squared = 0.927，95% CI [0.908, 0.953]；(SS_between - (k-1)*MS_within) / (SS_total + MS_within); less biased than eta squared
- 次要/敏感性效应量：epsilon squared = 0.884，95% CI [0.885, 0.887]；(H - k + 1) / (N - k) for Kruskal-Wallis; robust rank-based effect size

| 参数 | 估计 | 95% CI | 方法 | 角色 |
|---|---:|---|---|---|
| mean(Low) | 18.22 | [17.668, 18.772] | t-based 95% CI of the mean (df=14) | group_mean |
| mean(Medium) | 21.98 | [21.439, 22.521] | t-based 95% CI of the mean (df=14) | group_mean |
| mean(High) | 26.94 | [26.377, 27.503] | t-based 95% CI of the mean (df=14) | group_mean |
| eta squared | 0.932 | [0.914, 0.957] | percentile bootstrap (B=2000, seed=20261214) | effect_size |
| omega squared | 0.927 | [0.908, 0.953] | percentile bootstrap (B=2000, seed=20261215) | effect_size |
| epsilon squared | 0.884 | [0.885, 0.887] | percentile bootstrap (B=2000, seed=20261216) | effect_size |
| mean difference (Medium - Low) | 3.76 | [3.021, 4.499] | Welch t-based 95% CI (pairwise; unadjusted) | pairwise_secondary |
| mean difference (High - Low) | 8.72 | [7.967, 9.473] | Welch t-based 95% CI (pairwise; unadjusted) | pairwise_secondary |
| mean difference (High - Medium) | 4.96 | [4.214, 5.706] | Welch t-based 95% CI (pairwise; unadjusted) | pairwise_secondary |

> Pairwise mean-difference CIs are unadjusted; the Holm-adjusted p-values are in multiple_comparison. A 95% CI is not an individual-segment range.

## 6. 多重比较校正

- 应用：True；Holm is the primary adjustment; Bonferroni and Benjamini-Hochberg FDR are shown for transparency. FDR controls the expected proportion of false discoveries, not the family-wise error rate.

| 比较 | 检验 | 统计量 | p_raw | p_holm | p_bonferroni | p_fdr_bh | Holm 显著 |
|---|---|---:|---:|---:|---:|---:|---|
| Medium - Low | Welch two-sample t-test | 10.427 | <0.0001 | <0.0001 | <0.0001 | <0.0001 | True |
| High - Low | Welch two-sample t-test | 23.72 | <0.0001 | <0.0001 | <0.0001 | <0.0001 | True |
| High - Medium | Welch two-sample t-test | 13.622 | <0.0001 | <0.0001 | <0.0001 | <0.0001 | True |

> Holm is the primary adjustment; Bonferroni and Benjamini-Hochberg FDR are shown for transparency. FDR controls the expected proportion of false discoveries, not the family-wise error rate.

## 7. 结果解读

在 alpha=0.05 下，3 个组的 plant_height_cm（单位：cm） 总体差异达到统计显著性：One-way ANOVA（F(2, 42)=288.565，p<0.0001）。 总体效应量：eta squared=0.932（95% CI [0.914, 0.957]；按约定阈值为大）。 Holm 校正后的两两比较显示：Medium - Low（p_holm<0.0001）；High - Low（p_holm<0.0001）；High - Medium（p_holm<0.0001）。

- 统计显著性：True
- 实际意义：按常用约定阈值，eta squared=0.932 属于“大”量级；这些阈值只是约定，是否具有实际/临床意义应结合领域最小重要差异、测量误差与代价判断。
- p 值提醒：p 值是在零假设（如两组分布位置相同或总体无关联）成立时，观察到当前或更极端数据的概率；它不是“差异为真的概率”，也不能单独说明效应大小。
- 置信区间提醒：95% CI 表示在当前模型与抽样假设下，该估计量的一个区间；它不代表 95% 的个体落在其中，也不能与 p 值分别解读为互相矛盾。

可以这样写：
- 在本样本中，plant_height_cm（单位：cm） 的组间总体差异有统计学意义（One-way ANOVA，p<0.0001）；Holm 校正后显著的组对为：Medium - Low、High - Low、High - Medium；总体效应量为 eta squared=0.932（95% CI [0.914, 0.957]；按约定阈值为大）。

不能这样写：
- 本结果证明处理有效/无效（'proves effective/ineffective'）。
- 两组完全相同（no difference），仅因为 p >= alpha。
- 差异必然真实存在（the difference is necessarily real）。
- 95% CI 包含 95% 的个体观测值。
- 统计显著就等于实际/临床意义重大。
- 仅凭本统计结果即可作因果推断。
- 未做多重比较校正就把任一配对 p<0.05 当作显著。

前提与限制：
- 设计/前提：独立观测、配对结构或列联表独立性若不成立，上述 p 值和 CI 不可靠。
- 数据检查：n 对账：raw_rows → n=48（移除 0）；duplicates_removed → n=46（移除 2）；missing_required_listwise → n=45（移除 1）；outlier_policy → n=45（移除 0）；缺失值（去重后、必需字段处理前）：note=45，plant_height_cm=1 个缺失单元；必需字段缺失或无效的 1 行被整行排除（listwise），已计入 n 对账。；完全重复行 2 条；去重策略为 exact，实际移除 2 条（保留首次出现）。；异常值：未发现满足 IQR 或修正 z 判据的记录；这不等于数据中没有测量错误。
- 单位：cm（来自参数/数据字典）。
- 检验选择：One-way ANOVA（Normality and variance homogeneity are consistent with the data; one-way ANOVA is primary.）。
- 事前两两比较采用 Welch two-sample t-test，并同时报告 Holm、Bonferroni、BH-FDR 三种校正；主校正为 Holm。
- 正态性状态=ok；方差齐性状态=ok（alpha=0.05）。
- 统计显著不等于实际重要；p 值不是“差异为真的概率”，95% CI 也不是个体取值范围。
- 本分析未做样本量/功效计算、未校正未指定的多结局或多变量族；这些需要预先设计。

## 8. 图表建议

- **fig1**：boxplot_with_jitter（Three or more groups: show the full distribution; annotate pairwise results only after correction.）
  - 映射：{"x": "dose", "y": "plant_height_cm", "overlays": ["all points", "mean marker with 95% CI"], "annotations": ["n per group", "omnibus test p", "effect size (eta^2 or epsilon^2) with CI", "only Holm-adjusted pairwise brackets"]}
- **fig2**：forest_plot_of_pairwise_mean_differences（Forest plot displays all pairwise estimates and intervals without implying that any pair is 'significant' by visual overlap alone.）
  - 映射：{"x": "mean difference (with 95% CI)", "y": "group pair"}
- 避免：multiple separate bar charts；3-D bars；sorting groups by mean without saying so
- 说明：Pairwise brackets must use Holm-adjusted p-values; overall test and effect size belong in the caption.

## 9. 可复核信息

- 脚本：scripts/analyze.py（版本 1.0.0；statkit 1.0.0）
- 命令：`scripts/analyze.py --case examples/input/demo-case-three-group.json --out examples/output/result.three-group.example.json --report examples/output/report.three-group.example.md --log examples/output/run_log.three-group.example.txt --quiet`
- 随机种子：20261214；bootstrap：2000；permutations：5000
- Python：3.12.14；平台：win32
- 输入 sha256：`8a5f77c5d31322106b911ac72a3e5a9a7566cd00e32867a5db9c28763458fd7a`

## 10. 不确定性与变更记录

### 不确定性
- [listwise_missing] 1 row(s) were excluded because a required field was missing or invalid; n dropped from 46 to 45. Counts by column: {"plant_height_cm": 1, "note": 45}
- [duplicate_rows_removed] 2 duplicate row(s) removed (policy=exact); removed row numbers: [47, 48]
- [normality_test_method] Normality is tested with the pure-standard-library D'Agostino-Pearson K2 (n>=8). If SciPy is available, cross-check with Shapiro-Wilk; do not silently swap tests.
- [example_synthetic_data] 示例，非评分案例（合成数据，仅用于演示 Skill 流程）
- [processing_note] mode=multi_group

### 变更记录
- [load_data] read C:\Users\lenovo\Documents\buct\station-p2\02-stat-analysis\examples\input\demo-three-group.csv (48 rows, 5 columns)
- [deduplicate] policy=exact; exact duplicate rows=2; removed=2; row numbers=[47, 48]
- [missing_handling] listwise deletion of missing/invalid required fields: 1 row(s); n=46 -> 45
- [outlier_policy] policy=flag; flagged=0 row(s); primary n=45
- [assumptions] normality=ok; homogeneity=ok (alpha=0.05)
- [test_selection] rule T05; primary=One-way ANOVA
- [effect_and_ci] primary effect=eta squared with 95% CI; standard-library D'Agostino-Pearson normality, bootstrap seed=20261214 B=2000
- [multiplicity] Holm over 3 pairwise tests (Bonferroni and BH-FDR also reported)
- [interpretation] p, effect size, 95% CI, n and assumptions reported together; no proof/causality wording; limitations listed
- [not_done] no sample-size/power calculation, no causal design adjustment, no correction for unspecified secondary outcomes
- [processing_note] mode=multi_group
- [contract] all 13 output_contract field(s) present/mapped

---

示例，非评分案例（合成数据，仅用于演示 Skill 流程）
