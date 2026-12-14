# 数据字典（示例，非评分案例）

> 本文件是**合成示例数据**的字典，只用于演示 Skill 接口与规则；**不是评分案例**，也不含任何真实研究数据。

| field | description | unit | type | min | max | missing_codes | outlier_action |
|---|---|---|---|---|---|---|---|
| sample_id | 样品编号（主键，区分批次） |  | text |  |  |  | flag |
| batch | 批次号（与样品编号、采样日期共同构成主键） |  | text |  |  |  | flag |
| site | 采样断面 |  | text |  |  |  | flag |
| sampled_on | 采样日期 |  | date |  |  |  | flag |
| ph | 酸碱度 | pH | numeric | 0 | 14 | -999 | flag |
| turbidity_ntu | 浊度 | NTU | numeric | 0 | 1000 | -999 | flag |
| nitrate_mg_L | 硝酸盐氮 | mg/L | numeric | 0 | 100 | -999, NA | flag |
| lead_ug_L | 溶解态铅 | μg/L | numeric | 0 | 1000 | -999 | flag |
| remark | 备注（文本，不得当作缺失值处理） |  | text |  |  |  | flag |

## 缺失与单位说明（示例）

- `-999`、`NA`、空白都是**缺失编码**，清洗后统一为空；不做任何插补（不使用均值/中位数/模型）。
- `未检测`（ND）和 `<LOD` 是**有信息的观察状态**，既不是 0 也不是缺失，清洗后保留为可区分 token。
- `0` 是真实测量值；`remark` 中的文本不参与缺失值推断。
- `lead_ug_L` 的目标单位是 μg/L；若单元格自带其他同量纲单位（例如 mg/L），按单位换算表转换并记录换算依据。
