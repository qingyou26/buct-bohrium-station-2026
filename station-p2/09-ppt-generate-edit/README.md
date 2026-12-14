# 学术 PPT 生成与编辑 · Skill

以 slide plan 为单一真源生成与定向编辑：一页一个主张、讲稿备注、按模板真实版式创建、修改后无关页不漂移。

```bash
python3 scripts/build_deck.py --case /input/case.json --out /app/output
```

限制：需要 python-pptx；渲染/导出检查依赖运行时渲染器。
