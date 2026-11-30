# PDF 结构解析 · Skill

把 PDF 还原成**按页锚定的结构记录**：标题、章节、段落、表格几何、公式编号、图表题注、参考文献、页眉页脚，每项带 `pXX-bYYY` 块号；无文本层的区域标 `unreadable`，不猜。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 契约、6 步流程、块号规则、异常表 |
| `scripts/pdftext.py` | 纯标准库 PDF 文本层提取器（Flate/未压缩内容流、Tj/TJ、Tm/Tf、线段与矩形） |
| `scripts/pdf_structure.py` | 版式重建：切列 → 定表区 → 阅读顺序 → 分块分类 → 块号 → missing 标注 |
| `examples/` | 示例 case 与输出（**示例，非评分案例**） |

## 怎么跑

```bash
python3 scripts/pdf_structure.py paper.pdf --out result.json
python3 scripts/pdf_structure.py --case /input/case.json --out /app/output/result.json
```

## 预算与降级（对应 900 秒 / 64 次请求的运行时约束）

| 剩余预算 | 策略 |
|---|---|
| 充足 | 全量解析，含表格与公式 |
| 紧张（> 半数页未处理） | 先写 `partial` 结果：已解析页 + 待处理页清单 + `change_log`，保证有交付 |
| 耗尽 | 立即落盘已有结构，`status: partial`，`unreadable` 列出未处理页 |
| PDF 无法打开 | `status: unreadable`，不产生任何猜测字段 |

降级只改变“处理到多深”，不改变“每个字段必须能回到页码与块号”这条底线。

## 块号约定

- 正文块：`p<页>-b<序号>`，序号按阅读顺序（左栏到底再右栏）；
- 表格：`p<页>-t<n>`；缺失区：`p<页>-m<n>`；
- 同一表格跨页时保持一个 `id`，用 `page_start`/`page_end` 表示。

## 限制

- 不做 OCR：图像页只报 unreadable。
- 字体无可用编码时可能解出方框，该块标 unreadable 而不是音译。
- 嵌套复杂表格给出网格，不还原单元格合并语义。
