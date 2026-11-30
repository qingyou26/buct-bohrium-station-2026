# 字段字典（fields）

本文件是 `nanopublication.schema.json` 的文字版，供人和 Agent 对齐语义。`校验码` 一列是
`scripts/validate_nanopub.py` 报错时使用的代码，便于看报告直接定位规则。

## 顶层

| 字段 | 类型 | 必填 | 含义 | 约束 / 校验 |
|---|---|---|---|---|
| `case_id` | string | 是 | 原样复制 `/input/case.json` 的 `case_id` | 不一致 → `CASE_ID_MISMATCH` |
| `status` | enum | 是 | `ok` / `partial` / `unreadable` / `refused` | 非 ok 必须写 `status_reason` 且 `uncertainty` 非空 → `STATUS_REASON_MISSING` |
| `status_reason` | string | 非 ok 时必填 | 具体原因，例如“第 3 页为扫描图，无文本层” | 空字符串 → `STATUS_REASON_MISSING` |
| `source_metadata` | object | 是 | 来源元数据，一份文档一条 | 见下 |
| `nanopublications` | array | 是 | 断言-证据-来源-可信度四元组列表 | 空数组只在 `status != ok` 时允许 → `EMPTY_NANOPUBS` |
| `qc` | object | 是 | 自查统计，供对照 | 由校验脚本回填，人不要编 |
| `uncertainty` | array | 是 | 无法判断项 | `partial` 时不得为空 |
| `change_log` | array | 是 | 做了什么、何时 | 至少一条 |

## source_metadata

| 字段 | 类型 | 必填 | 含义 | 约束 / 校验 |
|---|---|---|---|---|
| `source_id` | string | 是 | 本文档在本结果内的稳定 id | 证据 `provenance.source_id` 必须引用它 → `SOURCE_REF_UNRESOLVED` |
| `title` | string\|null | 是 | 原文标题 | 取不到填 `null` 并把字段名写入 `missing_fields` |
| `authors` | string[] | 是 | 作者列表，按原文顺序 | 取不到填 `[]` 并写入 `missing_fields` |
| `year` | int\|null | 是 | 出版年 | 范围 1400–2200 |
| `venue` | string\|null | 否 | 期刊/会议/预印本平台 | 不要凭印象补 |
| `doi` / `pmid` / `arxiv_id` | string\|null | 否 | 持久标识符 | 只抄原文或首页，**禁止自造** |
| `version` | string\|null | 否 | 版本，如 `publisher-pdf`、`preprint-v2`、`sha256:ab12…` | 同一论文不同版本要能区分 |
| `material_path` | string | 是 | 实际读取的文件路径 | 必须是真实存在的路径字符串 |
| `material_sha256` | string\|null | 否 | 文件哈希前 16 位，用于去重 | 可用 `scripts/source_index.py build` 生成 |
| `study_design` | enum | 否 | 研究设计，喂给可信度模型 | 取值见 `evidence-strength.json` |
| `access.retrieved_from` | string | 是 | 从哪里取得（本地文件/出版社/仓储） | 不写“网上” |
| `access.access_date` | string | 是 | `YYYY-MM-DD` | 格式不符 → `META_ACCESS_FORMAT` |
| `access.text_layer` | enum | 否 | `yes`/`no`/`partial`/`unknown` | `no` 时必须 `status=partial` |
| `missing_fields` | string[] | 是 | 所有取不到值的元数据字段名 | 字段为 null/空但没列进来 → `META_UNREPORTED`（诚实性检查） |

## nanopublication（四元组）

| 字段 | 类型 | 必填 | 含义 | 约束 / 校验 |
|---|---|---|---|---|
| `np_id` | string | 是 | `urn:nanopub:<case_id>:<assertion_id>` | 全局唯一 → `DUP_NP_ID` |
| `assertion` | object | 是 | 断言图 | 见下 |
| `evidence` | array | 是 | 证据图 | 至少 1 条，除非有 `no_evidence` 缺口 → `EVIDENCE_MISSING` |
| `credibility` | object | 是 | 可信度评级 | 见下 |
| `gaps` | array | 否 | 缺口标注 | 每个缺口的 `needs` 要能指到具体表/节 |
| `provenance` | object | 是 | 抽取过程与来源引用 | `source_id` 必须解析成功 |

### assertion

| 字段 | 类型 | 必填 | 含义 | 约束 / 校验 |
|---|---|---|---|---|
| `assertion_id` | string | 是 | 本 NP 内的断言 id，如 `a001` | 唯一 → `DUP_ASSERTION_ID` |
| `text` | string | 是 | **单一、可判真假**的陈述句，12–380 字符 | 分号/多句 → `COMPOUND_SENTENCE`；超长 → `ASSERTION_TOO_LONG`；命中评价性套话 → `EVALUATIVE_NOT_FALSIFIABLE` |
| `subject.name` | string | 是 | 主语实体（干预/暴露/对象） | 空 → `ENTITY_MISSING` |
| `subject.type` | string\|null | 否 | `intervention`/`population`/`molecular_entity`/`measurement`/`method` 等 | 自由文本，但同一份结果内建议一致 |
| `predicate.id` | string | 是 | 受控谓词 id | 不在词表 → `PREDICATE_NOT_IN_VOCAB`；与文本动词不符 → `PREDICATE_TEXT_MISMATCH`（警告） |
| `object.name` | string | 是 | 宾语实体/被测量 | 空 → `ENTITY_MISSING` |
| `qualifiers` | object | 否 | 限定：`population`/`comparator`/`duration`/`dose`/`n`/`method`/`detection_level`/`condition` | 值只能是标量；数值型限定可用于数字溯源 |
| `polarity` | enum | 是 | `positive`/`negative`/`mixed` | `negative` 但文本无否定线索 → `POLARITY_MISMATCH`（警告）；`mixed` → `MIXED_POLARITY_SPLIT`（错误，必须拆） |
| `claim_type` | enum | 是 | `causal`/`associational`/`comparative`/`descriptive`/`methodological`/`hypothesis`/`attribution` | 不在枚举 → `CLAIM_TYPE_INVALID` |
| `falsification_test` | string | 是 | 怎样会证伪，≥20 字符 | 太短/空 → `FALSIFICATION_MISSING` |
| `atomicity.single_claim` | bool | 是 | 是否单主张 | 声明 true 但文本多句 → `NOT_ATOMIC` |
| `atomicity.clauses` | int | 是 | 谓词-论元结构数 | ≥1；>1 且 single_claim=true → `NOT_ATOMIC` |
| `atomicity.split_from` | string\|null | 否 | 原句 block_id | 建议填，便于回溯 |

### evidence

| 字段 | 类型 | 必填 | 含义 | 约束 / 校验 |
|---|---|---|---|---|
| `evidence_id` | string | 是 | 唯一 id | 重复 → `DUP_EVIDENCE_ID` |
| `role` | enum | 是 | `direct`/`indirect`/`contextual`/`contradicting` | 见词表语义 |
| `snippet` | string | 是 | **逐字**引文，16–600 字符 | 在原文中找不到 → `EVIDENCE_NOT_ANCHORED`；>600 → `SNIPPET_NOT_MINIMAL`（警告） |
| `locator.page` | int\|null | 否 | 页码（1 起） | 与 `block_id` 至少有一个 |
| `locator.section` | string\|null | 否 | 章节标题/编号 | 原文有编号就抄原文 |
| `locator.block_id` | string\|null | 否 | `p<页>-b<段>` | 由 `source_index.py` 生成 |
| `locator.char_start` / `char_end` | int\|null | 否 | 归一化全文中的字符偏移 | 切片与 `snippet` 不一致 → `OFFSET_MISMATCH` |
| `locator.figure` / `table` | string\|null | 否 | 图表号 | 跨图表证据必须填，且 `role` 不能是 `direct`（正文没写数值时） |
| `minimal_sufficient` | bool | 是 | 是否最小充分 | 声明 true 但片段 >600 字符 → 警告 |
| `supports` | string\|null | 否 | 支撑断言的哪一部分 | 建议填：`subject`/`relation`/`value`/`qualifier` |

### credibility

| 字段 | 类型 | 必填 | 含义 | 约束 / 校验 |
|---|---|---|---|---|
| `grade` | enum | 是 | `A`/`B`/`C`/`D` | 高于复算值 → `GRADE_OVERSTATED`；与复算差 1 级 → 警告 |
| `score` | number | 是 | 0–1，三位小数 | 与复算差 >0.12 → 警告 `SCORE_DRIFT` |
| `basis` | string[] | 是 | 依据码，取自 `basis_codes` | 未登记码 → `BASIS_CODE_UNKNOWN` |
| `rationale` | string | 是 | 为什么是这个级别（≥10 字符） | 空 → `CREDIBILITY_RATIONALE_MISSING` |
| `limitations` | string[] | 否 | 已知局限 | 建议与 `gaps` 呼应 |

复算公式见 `resources/evidence-strength.json`；它保证可复现，不保证等于真实可信度。

### gap

| 字段 | 类型 | 必填 | 含义 |
|---|---|---|---|
| `field` | string | 是 | 缺的是哪个字段/哪个事实，如 `object.value`、`evidence.direct`、`methods.dose` |
| `status` | enum | 是 | `not_reported`/`no_evidence`/`conflicting`/`ambiguous`/`needs_human`/`truncated`/`out_of_scope` |
| `detail` | string | 是 | 具体缺什么，照实写 |
| `needs` | string | 视 status | 人工接管位置：查 Table 2 / 补 Supplementary / 回第 3 页 |

## provenance

| 字段 | 类型 | 必填 | 含义 | 约束 |
|---|---|---|---|---|
| `source_id` | string | 是 | 指向 `source_metadata.source_id` | 解析失败 → `SOURCE_REF_UNRESOLVED` |
| `extracted_by` | string | 是 | 生成者与版本，如 `skill:nanopub-assertion-evidence@0.1.0` | 空 → 警告 `PROVENANCE_THIN` |
| `method` | string | 是 | 用了哪几步（切句/词表映射/锚定） | 空 → 警告 |
| `extracted_at` | string\|null | 否 | ISO 时间 | 不要编造 |
| `review_status` | enum | 否 | `machine_draft`/`human_checked`/`disputed` | 未人工核对就写 `machine_draft` |
