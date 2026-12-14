# 科研数据清洗与处理 · Skill

由数据字典与 QC 规则驱动的清洗：缺失编码分类、不插补、按主键去重、异常值标注有依据、单位转换留痕、质量报告从结果重算。

```bash
python3 scripts/dataclean.py --case /input/case.json --out /app/output --work /app/work
```

输出：cleaned_table.csv、change_ledger.csv、quality_report.md、rules_applied.json、result.json。

限制：不插补；支持 CSV/TSV/JSON；不做统计推断。
