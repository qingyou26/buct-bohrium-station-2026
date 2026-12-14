# 数据质量报告 / Data Quality Report

- case_id: `example-water-quality-cleaning-001`
- title: 示例：河流水质汇总表清洗（示例，非评分案例）
- generated_at: 2026-12-14T12:31:33Z
- 生成器: `dataclean.py 1.0.0`（示例输出必须标注“示例，非评分案例”；运行时输出为真实结果）
- **策略: 不插补（impute=false）；0 是真实值；未检测 / 低于检出限 / 缺失三态分开；异常默认只标记。**

## 总览 / Summary

| 指标 | 值 |
|---|---|
| tables | 1 |
| rows_before | 15 |
| rows_after | 13 |
| rows_dropped | 2 |
| cells_changed | 5 |
| missing_cells_before | 14 |
| missing_cells_after | 13 |
| sentinel_cells | 2 |
| not_detected_cells | 1 |
| below_lod_cells | 1 |
| rule_outliers | 1 |
| stat_outliers | 7 |
| unit_conversions | 1 |
| duplicate_groups_dropped | 2 |
| duplicate_rows_dropped | 2 |
| outlier_rows_dropped | 0 |
| key_conflicts | 1 |

## 表 / Table: `sample_raw`

- input: `examples/input/sample_raw.csv` (sha256 `2bbb8d1044a644fc`), encoding `utf-8-sig`, delimiter `','`, rows 15 → 13, cols 9
- output: `examples/output/cleaned_table.csv` (sha256 `94bd52efa77399e6`)
- 去重键: sample_id, batch, sampled_on (来源: workorder/dictionary prose)

### 字段级清单 / Field-level issues

| column | type | unit→target | missing before | missing after | sentinel | ND | <LOD | zeros b→a | rule out | stat out | converted | changed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| sample_id | text | (none)→(none) | 0 (0.00%) | 0 (0.00%) | 0 | 0 | 0 | 0→0 | 0 | 0 | 0 | 0 |
| batch | text | (none)→(none) | 0 (0.00%) | 0 (0.00%) | 0 | 0 | 0 | 0→0 | 0 | 0 | 0 | 0 |
| site | text | (none)→(none) | 0 (0.00%) | 0 (0.00%) | 0 | 0 | 0 | 0→0 | 0 | 0 | 0 | 0 |
| sampled_on | date | (none)→(none) | 0 (0.00%) | 0 (0.00%) | 0 | 0 | 0 | 0→0 | 0 | 0 | 0 | 1 |
| ph | numeric | (none)→pH | 0 (0.00%) | 0 (0.00%) | 0 | 0 | 0 | 0→0 | 1 | 1 | 0 | 0 |
| turbidity_ntu | numeric | NTU→NTU | 2 (13.33%) | 2 (15.38%) | 1 | 1 | 0 | 1→1 | 0 | 1 | 0 | 1 |
| nitrate_mg_L | numeric | mg/L→mg/L | 3 (20.00%) | 2 (15.38%) | 1 | 0 | 0 | 2→1 | 0 | 2 | 0 | 2 |
| lead_ug_L | numeric | μg/L→μg/L | 0 (0.00%) | 0 (0.00%) | 0 | 0 | 1 | 0→0 | 0 | 3 | 1 | 1 |
| remark | text | (none)→(none) | 9 (60.00%) | 9 (69.23%) | 0 | 0 | 0 | 0→0 | 0 | 0 | 0 | 0 |

**每列处置 / Actions per column**

- **sample_id**: no issue found
- **batch**: no issue found
- **site**: no issue found
- **sampled_on**: no issue found
- **ph**: rule outliers flagged: 1; statistical outliers flagged: 1
- **turbidity_ntu**: missing:2->2 (rate 13.33%); sentinel code(s): 1; not_detected preserved: before=1 after=1; detected zeros kept as real values: before=1 after=1; statistical outliers flagged: 1
- **nitrate_mg_L**: missing:3->2 (rate 20.00%); sentinel code(s): 1; detected zeros kept as real values: before=2 after=1; statistical outliers flagged: 2
- **lead_ug_L**: below_lod preserved: before=1 after=1; unit converted mg/L->μg/L: 1; statistical outliers flagged: 3
- **remark**: missing:9->9 (rate 60.00%)

**完全重复组 / Exact duplicate groups**: [{'kept_source_row': 3, 'dropped_source_rows': [4], 'basis': 'all cells identical after cleaning'}]

**近似重复组 / Near duplicate groups**: [{'kind': 'normalized_key', 'kept_source_row': 5, 'dropped_source_rows': [6], 'key': ['T:s004', 'T:b1', 'D:2024-03-02'], 'differing_original_formats': ['lead_ug_L', 'sample_id'], 'basis': 'same normalized key; all cells semantically equal after number/date/text normalization'}]

**同键冲突 / Same-key conflicts (kept)**: [{'key': {'sample_id': 's005', 'batch': 'b1', 'sampled_on': '2024-03-03'}, 'rows': [7, 8], 'differing_columns': ['nitrate_mg_L'], 'action': 'keep_all_flag', 'reason': 'same normalized primary key but semantically different values; rows retained'}]

**不同键但相似（仅提示，不合并）**: [{'rows': [9, 10], 'similarity': 1.0, 'differing_key_columns': ['batch', 'sampled_on'], 'action': 'keep_both_review', 'reason': 'similar non-key measurements but primary key/time/batch differs; may be different batches'}]

## 数据来源 / Sources

- `examples/input/case.json` — case (case contract / material list)
- `examples/input/sample_raw.csv` — table (delimited data table (delimiter ','))
- `examples/input/data-dictionary.md` — dictionary (markdown field-metadata table(s))
- `examples/input/metric-rules.json` — rules (structured dictionary / metric rule JSON)
- `examples/input/cleaning-workorder.md` — workorder (cleaning workorder prose)

## 不确定性 / Uncertainty

- [KEY_CONFLICT] table sample_raw: same normalized key but conflicting values in ['nitrate_mg_L']; rows kept
- [UNIT_ASSUMPTION] sample_raw.sample_id: no unit metadata available; units left as written
- [SMALL_N] sample_raw.sample_id: statistical outlier test uses n=0; treat as descriptive, not inferential
- [UNIT_ASSUMPTION] sample_raw.batch: no unit metadata available; units left as written
- [SMALL_N] sample_raw.batch: statistical outlier test uses n=0; treat as descriptive, not inferential
- [UNIT_ASSUMPTION] sample_raw.site: no unit metadata available; units left as written
- [SMALL_N] sample_raw.site: statistical outlier test uses n=0; treat as descriptive, not inferential
- [UNIT_ASSUMPTION] sample_raw.sampled_on: no unit metadata available; units left as written
- [SMALL_N] sample_raw.sampled_on: statistical outlier test uses n=0; treat as descriptive, not inferential
- [OUTLIER_KEPT] sample_raw.ph: 1 rule-based outlier(s) flagged (action=flag); values retained unless rule says otherwise
- [OUTLIER_STAT_KEPT] sample_raw.ph: 1 statistical outlier(s) flagged by iqr,mad; n=13, min_n=5; flag-only default
- [SMALL_N] sample_raw.ph: statistical outlier test uses n=12; treat as descriptive, not inferential
- [OUTLIER_STAT_KEPT] sample_raw.turbidity_ntu: 1 statistical outlier(s) flagged by iqr,mad; n=10, min_n=5; flag-only default
- [SMALL_N] sample_raw.turbidity_ntu: statistical outlier test uses n=10; treat as descriptive, not inferential
- [OUTLIER_STAT_KEPT] sample_raw.nitrate_mg_L: 2 statistical outlier(s) flagged by iqr,mad; n=11, min_n=5; flag-only default
- [SMALL_N] sample_raw.nitrate_mg_L: statistical outlier test uses n=11; treat as descriptive, not inferential
- [OUTLIER_STAT_KEPT] sample_raw.lead_ug_L: 3 statistical outlier(s) flagged by iqr,mad; n=12, min_n=5; flag-only default
- [SMALL_N] sample_raw.lead_ug_L: statistical outlier test uses n=12; treat as descriptive, not inferential
- [UNIT_ASSUMPTION] sample_raw.remark: no unit metadata available; units left as written
- [SMALL_N] sample_raw.remark: statistical outlier test uses n=0; treat as descriptive, not inferential
- [NO_IMPUTATION] missing values are never imputed; 0/not detected/below LOD/missing remain distinct

## 变更记录 / Change log

- read_case: ok — case_id=example-water-quality-cleaning-001; materials=4
- assemble: write — cleaned tables=1; rows 15->13; cells changed=5; ledger entries=7
- not_done: skip — no imputation; no population-statistics inference; no silent deletion of unflagged values

> 本报告中的所有 after 数字均从写出的 CSV 重新读取复算；`scripts/qc.py` 会再次独立复核。
