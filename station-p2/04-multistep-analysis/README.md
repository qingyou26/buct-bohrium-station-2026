# 多步骤数据分析 Agent · Skill

可断点续跑的 8 步流水线：导入、审计、清洗、描述统计、检验、出图、报告、QC；每步落盘，`--resume` 从失败步继续。

```bash
python3 scripts/analyze.py --case /input/case.json --work /app/work --out /app/output --resume
python3 scripts/selftest.py
```

限制：默认计划针对表格数据；图形为 SVG。
