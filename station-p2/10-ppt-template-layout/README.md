# 学术 PPT 模板与格式适配 · Skill

忠实套用模板：只用模板真实版式与占位符，不做绕过母版的手工样式；适合内容槽位映射；批量检查溢出/字体/继承。

```bash
python3 scripts/apply_template.py --case /input/case.json --out /app/output
```

限制：需要 python-pptx；自定义字体缺失只报告不静默替换。
