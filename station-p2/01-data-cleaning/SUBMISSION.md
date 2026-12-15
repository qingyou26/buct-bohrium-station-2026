# SUBMISSION

## 好任务

题目：科研数据清洗与处理。

面向带数据字典、QC 规则与清洗工单的科研表格：缺失值编码分类（空白/NA/-999/未检测 vs 真 0）、按主键去重、异常值标注、单位与格式转换留痕、质量报告与清洗后表格一致。不处理统计推断与绘图。

为什么值得做：清洗错了下游全错；可逆账本让每个被改的单元格都能回查，质量报告从结果重算而不是叙述。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出流程与规则；scripts/dataclean.py 读 case.json、数据字典与 QC 规则，逐列应用规则并输出 cleaned_table.csv、change_ledger.csv、field_issues.csv、rules_applied.json、quality_report.md 与 result.json。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

用 examples/ 的合成样例跑通：缺失编码区分、真 0 保留、重复行入账本、报告与表格行数一致。限制：不插补；只支持 CSV/TSV/JSON。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
