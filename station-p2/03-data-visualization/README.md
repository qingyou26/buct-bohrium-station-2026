# 科研数据可视化 · Skill

从数据表到可溯源图件：按数据结构选图型、诚实编码（坐标轴/单位/误差线/图注）、导出 PNG(300dpi)+PDF 与绘图代码，并回算图上的数值与源数据是否一致。

## 怎么跑

```bash
python3 scripts/plot.py --case /input/case.json --out /app/output
```

依赖：python3 + numpy + matplotlib。

## 输入 / 输出

- 输入 `case.json`：数据文件路径（`data`/`data_file`/`table` 或 `materials`）与可选 `visualization`（chart_type/x/y/group）。
- 输出 `/app/output/result.json`、`figure.png`、`figure.pdf`、`plot_code.py`。

## 限制

- 图型选择覆盖常见科研场景；特殊图形需在 case 里给 `encoding`。
- 不做假设检验（由统计 Skill 负责）。
