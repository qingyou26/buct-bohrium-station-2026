# 图中文字修正与中英双语排版 · Skill

按给定正确文字/中英对照表生成标签计划，规范符号与单位，规划换行字号位置，只改目标标签并做改前改后审计。

```bash
python3 scripts/run_example.py
python3 scripts/label_audit.py --plan ... --observed ... --before ... --case ...
```

限制：不做栅格 OCR；批注与颜色等非目标元素保持不变。
