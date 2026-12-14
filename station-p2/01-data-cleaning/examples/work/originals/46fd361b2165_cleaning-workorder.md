# 清洗任务单（示例，非评分案例）

> 合成示例数据，**不是评分案例**。仅演示“先读字典/任务单，再按字段规则清洗”的接口。

1. 保留全部原始字段，不改列名；原始行号通过 row_map 与 change_ledger 追溯。
2. 缺失值：`-999`、`NA`、空白统一为空；**禁止插补**，不得用均值、中位数或模型填充。
3. 区分 `0`、`未检测`、`<LOD` 和缺失：`0` 是真实值；`未检测` 保留 `未检测`；`<LOD` 保留 `<LOD`。
4. 去重键：sample_id、batch、sampled_on。先删完全重复；再按规范化主键删“键相同且所有值语义相同”的近似重复；同一主键但值冲突时**两行都保留并标记**。
5. 注意：相似的测量值可能来自不同批次/不同日期，不得仅凭数值相似合并。
6. 异常值：按数据字典的物理/QC 上下限做规则判定，用 IQR 与 modified z-score 做统计判定；默认**只标记不删除**，只有规则显式指定 cap/null/drop_row 才改值。
7. 单位：按数据字典目标单位换算（如 lead_ug_L 以 μg/L 为输出）；保留 before/after/因子/规则依据。日期规范化为 ISO-8601。
8. 输出：清洗表、quality_report.json/md、change_ledger.csv、field_issues.csv、row_map.csv、rules_applied.json、result.json。

示例字段说明：ph 的接受范围是 0–14；lead_ug_L 的目标单位是 μg/L。以上范围已在字典与 metric-rules.json 中给出，正文提及仅用于演示。
