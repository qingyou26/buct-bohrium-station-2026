# 参考文献著录规范 · Skill

把乱七八糟的文献库变成**字段化记录**，去重、按目标规范渲染、与正文引用对账；缺卷期/页码/DOI 的条目如实标注，不编造。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 运行契约、5 步流程、异常表、最小示例、限制 |
| `scripts/refx.py` | `parse` / `dedupe` / `style` / `reconcile` / `check` / `selftest` 六个子命令，纯标准库 |
| `resources/styles/` | GB/T 7714—2015 与 APA 7 的字段映射 |
| `resources/` | DOI 规则、去重规则、引用标记模式、字段映射、输出 schema |

## 怎么跑

```bash
python3 scripts/refx.py parse     --input refs.bib --out /app/work/parsed.json
python3 scripts/refx.py dedupe    --input /app/work/parsed.json
python3 scripts/refx.py style     --input /app/work/parsed.json --style gbt7714-2015
python3 scripts/refx.py reconcile --text /app/work/manuscript.md --refs /app/work/parsed.json
python3 scripts/refx.py check     --case /input/case.json     # 端到端，写 result.json
python3 scripts/refx.py selftest                              # 用 examples 自检
```

## 退出码与失败语义

| 码 | 含义 | 出现时的处置 |
|---|---|---|
| 0 | 正常完成 | — |
| 1 | 自检失败或发现阻断问题（如正文引用了不存在的条目） | 看 `problems` / `open_items`，修输入或标 `partial` |
| 2 | 输入不可用（文件打不开、格式不认识） | 返回 `status: unreadable`，列出文件与原因 |

缺字段不编造：渲染串里出现 `〔缺:volume〕` 这类标记，同时 `missing_fields` 列出字段名；人工补齐后再跑一遍即可。

## 基础 Agent vs 本 Skill

| 典型失败 | 表现 | 本 Skill 的约束 |
|---|---|---|
| 重复条目 | 同一 DOI 两条，作者缩写不同 | 按 DOI / 题名归一后去重，弱证据只提议不合并 |
| 编号错位 | 正文 [7] 指向重排后的另一条 | 对账产出重排方案并保留首次引用顺序 |
| 编造字段 | 缺卷期却“补”了一个 | 缺项标注 `〔缺:field〕`，绝不填充 |
| 假格式 | 看起来像 GB/T 7714，字段顺序错 | 按 `resources/styles/*.json` 的字段表渲染 |

> 设计对照，非平台分数。

## 限制

- 离线：DOI 只做语法判定，是否真实存在需人工/联网核验。
- 支持 .bib/.ris/.json/.txt/.md/.docx 文本层，不支持扫描 PDF。
- 期刊自定义格式可能需要再加一行字段映射。
