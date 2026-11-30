# 结构化阅读笔记 · Skill

把论文变成**按章节、可回查**的笔记：每个字段要么挂着原文段落锚点与逐字引用，要么用 gap code 明确写“未报告”，不允许模棱两可的填空。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 契约、5 步流程、gap code 用法、异常表 |
| `scripts/segment_paper.py` | 按阅读顺序切段，产出段落索引（id / 页 / 原文） |
| `scripts/notes_qc.py` | 硬校验：锚点存在、引用逐字命中、数字可溯源、字段有锚点、章节顺序 |
| `scripts/metrics.py` | 把 QC 结果折算成覆盖率指标 |
| `scripts/anchorlib.py` | 锚点与字段处理的公共库 |
| `scripts/selftest.py` | 一键自检（含坏输入必须失败） |

## 怎么跑

```bash
python3 scripts/segment_paper.py --input /app/work/paper.pdf --out /app/work/index.json
# 按 SKILL.md 填字段（每字段一个 anchor + quote）
python3 scripts/notes_qc.py --index /app/work/index.json --result /app/output/result.json --json /app/work/qc.json
python3 scripts/metrics.py --index /app/work/index.json --result /app/output/result.json
python3 scripts/selftest.py
```

## 确定性（同输入同输出）

- 切段只依赖文本与坐标，不使用随机数、不依赖时间；
- `notes_qc.py` 的报告顺序固定（按段落 id、字段顺序），可直接 diff；
- 同一篇论文重复运行，`index.json` 与 `qc.json` 字节级一致（`selftest.py` 用两次运行结果比对验证）。

这意味着可以做回归：改了笔记内容后重跑 QC，只有真正变化的项会出现在 diff 里。

## 基础 Agent vs 本 Skill

| 典型失败 | 表现 | 本 Skill 的约束 |
|---|---|---|
| 无法复核 | 摘要式总结，指不回原文 | 每字段必须 anchor + 逐字 quote |
| 幻觉数字 | 笔记里的数字原文没有 | 数字必须在锚定段落中出现 |
| 漏章节 | 只写结果，跳过方法 | 章节顺序校验 + 跳段检测 |
| 填空话 | “文中未明确说明，但…” | 必须用 gap code，正文留空 |

> 设计对照，非平台分数。

## 限制

- 无 OCR：扫描件按 unreadable 处理。
- 引用逐字命中证明“这段话存在”，不判断作者是否读懂了它——那一步仍要人。
- 图表内容只有在文本层可读时才进索引。
