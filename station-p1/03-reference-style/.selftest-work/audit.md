# 引用审计报告（自动生成）

- 案例：`demo-refs-001`
- 状态：`ok`
- 目标规范：GB/T 7714—2015 顺序编码制
- 生成时间：2026-12-01T13:31:01Z（UTC）

## 1. 关键指标

| 指标 | 值 |
|---|---|
| markers_total | `3` |
| markers_resolved | `3` |
| markers_dangling | `0` |
| entries_total | `5` |
| entries_cited | `2` |
| entries_uncited | `3` |
| numbering_continuous | `True` |
| duplicates_found | `1` |
| duplicates_auto_merged | `1` |
| duplicates_proposed | `0` |
| missing_required_fields | `0` |
| missing_recommended_fields | `12` |
| invalid_doi | `0` |
| claim_candidates | `0` |
| alignment_weak | `1` |

## 2. 材料

- **manuscript**：`C:\Users\lenovo\Documents\buct\station-p1\03-reference-style\examples\manuscript.md`（md，参考文献表起始行 ## References）

## 3. 合并决策

| 簇 | 决策 | 成员 | 规则 | 置信度 |
|---|---|---|---|---|
| C01 | auto_merge | L01, L03 | same_doi | 0.99 |

## 4. 编号重排

| 旧编号 | 新编号 | 条目 |
|---|---|---|
| 1 | 1 | 1 |
| 2 | 2 | 2 |
| 3 | 1 | 1 |
| 4 | 3 | 3 |
| 5 | 4 | 4 |
| 6 | 5 | 5 |

## 5. 问题与待人工确认

| 级别 | 代码 | 说明 | 定位 |
|---|---|---|---|
| medium | uncited_entry | 条目 E03（原编号 [4]）未在正文中被引用 | `{'entry_id': 'E03', 'list_numbers': [4]}` |
| medium | uncited_entry | 条目 E04（原编号 [5]）未在正文中被引用 | `{'entry_id': 'E04', 'list_numbers': [5]}` |
| medium | uncited_entry | 条目 E05（原编号 [6]）未在正文中被引用 | `{'entry_id': 'E05', 'list_numbers': [6]}` |

### 不确定性

- **uncited_entry**：条目 E03（原编号 [4]）未在正文中被引用 → 需要：确认是否需要引用；若不需要应在文献表中删除，而不是保留未引条目
- **uncited_entry**：条目 E04（原编号 [5]）未在正文中被引用 → 需要：确认是否需要引用；若不需要应在文献表中删除，而不是保留未引条目
- **uncited_entry**：条目 E05（原编号 [6]）未在正文中被引用 → 需要：确认是否需要引用；若不需要应在文献表中删除，而不是保留未引条目
- **example_prefix_doi**：条目 E01 的 DOI 使用示例前缀 10.5555，不对应真实文献 → 需要：替换为真实 DOI，或明确标注为示例数据
- **example_prefix_doi**：条目 E02 的 DOI 使用示例前缀 10.5555，不对应真实文献 → 需要：替换为真实 DOI，或明确标注为示例数据
- **example_prefix_doi**：条目 E03 的 DOI 使用示例前缀 10.5555，不对应真实文献 → 需要：替换为真实 DOI，或明确标注为示例数据
- **example_prefix_doi**：条目 E04 的 DOI 使用示例前缀 10.5555，不对应真实文献 → 需要：替换为真实 DOI，或明确标注为示例数据
- **example_prefix_doi**：条目 E05 的 DOI 使用示例前缀 10.5555，不对应真实文献 → 需要：替换为真实 DOI，或明确标注为示例数据
- **alignment_weak**：1 条引用句与被引文献的题名/关键词重合度低，可能是论断与文献不匹配或跨主题引用 → 需要：逐句比对原文摘要与结论；脚本只提示，不判定对错

