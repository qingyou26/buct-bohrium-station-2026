# 论文转学术 PPT · Skill

从论文抽取主线 → 页级主张 → 证据定位 → python-pptx 生成可编辑 pptx + 讲稿 → 证据与版面检查。

```bash
python3 scripts/build_deck.py --plan /app/work/deck_plan.json --out /app/output/deck.pptx --result /app/output/result.json
```

限制：需要模板与渲染器时在运行时提供；不做 OCR。
