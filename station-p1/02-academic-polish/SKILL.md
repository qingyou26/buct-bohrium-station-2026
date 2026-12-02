---
name: academic-polish-diff
description: "学术语言润色：先冻结术语与数据，再逐句最小编辑，交付成稿 + 逐句修改清单（原文/改文/五类标签/理由/原则编号），用改动率、限定强度、数字单位引用守恒自检，防止整段重写与结论被悄悄加强或削弱。Trigger on: 学术润色, 语言润色, 帮我改论文, 修改摘要, 中式英语, 术语一致性, 缩写统一, polish this abstract, academic editing, 逐句修改说明."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# 学术语言润色：成稿 + 逐句 diff + 守恒自检

> 第 1 部分为上方 YAML frontmatter；以下为第 2–8 部分。

## Step 0 — orient before touching anything

```bash
python3 scripts/discover.py    # case.json + material list + output_contract
python3 scripts/scaffold.py    # writes a valid /app/output/result.json immediately
```

`discover.py` prints the real paths; read those files, never infer content from a
file name. `scaffold.py` guarantees a result file exists from the first second.

## Output contract compliance

The case's `output_contract` lists the fields the grader checks. Every field must
be present in `/app/output/result.json`, even when its value is `null`:

- present and correct → the field's normal value;
- not applicable → `null` plus an entry in `uncertainty`;
- could not be produced → `null` plus a `change_log` entry naming the reason.

Never drop a field because it was hard. A missing field is scored as a failure; a
declared-null field with a reason is scored as an honest gap.

## Budget discipline

The runtime gives 64 model requests and 900 seconds per case. Spend them in this
order:

1. `scaffold.py` (seconds) — a valid partial result exists.
2. `discover.py` + reading the materials (~10% of budget).
3. The highest-value work first: the fields the contract names, in contract order.
4. Self-check the result against the contract, rewrite it, and stop.

When ~80% of the budget is gone, stop exploring and write the best complete
result you can. Never spend the last 20% on a new idea.


## 2 为什么需要

基础 Agent 的失败稳定出现四类：

1. **整段重写**：20 词换 20 词，`may` 变 `can`、`associated with` 变 `leads to`，无法逐处核对，结论被悄悄加强。
2. **只给建议不给成稿**：没有可编辑全文，也没有段落覆盖。
3. **改写掩盖语法错误**：合并句子藏起主谓不一致，错误消失但不可见。
4. **术语与符号漂移**：一个概念三种译名，缩写写成 `XRD (X-ray diffraction)`，`2 h` 变 `3 h`，无守恒检查。

## 3 适用条件

**用**：给定稿件（段落/章节/摘要/审稿回复/申请书）要求润色、修语法、统一术语，并需要成稿与修改说明；中英文、Markdown/LaTeX 均可。

**不用**：内容问答、要求改观点或补数据、降重规避查重、纯翻译、纯排版。

## 4 运行契约

- 输入 `/input/case.json`（case_id、材料路径、genre、受众、约束、`output_contract`）+ `task.md`。**按路径读真文件，不按文件名猜。**
- 工作目录 `/app/work/`（segments、术语表、diff、qc 报告留作证据）。
- 输出 `/app/output/result.json`，必含 `case_id`、`status`、`polished_text`（完整成稿）、`segments[]`、`glossary[]`、`sources[]`、`uncertainty[]`、`change_log[]`、`qc`。
- `status`：`ok` 全部完成；`partial` 有段缺材料/不可读（写清缺什么）；`unreadable` 无法解析；`refused` 非润色任务。
- 每段：`segment_id`、`locator`（章/段/句）、`source`、`target`、`edits[]`、`flags[]`、可选 `waivers[]`。每条 edit 五要素：`type`、`before`、`after`、`reason`（≥8 字，说明为何不丢信息）、`principle`（引用 P0–P11）。

| 标签 | 判据 | 改法 | 禁止 |
|---|---|---|---|
| `VAG` 空话 | 提醒语、宣传词、无标度副词 | 删，或换成可核验表述 | 编数字 |
| `PAS` 被动 | 施事已知却置句尾 | 已知改主动，未知保留 | 补 We |
| `NOM` 名词化 | conduct an analysis / 对……进行了分析 | 还原动词，条件全留 | 丢条件 |
| `CON` 连接词 | therefore/从而 与推理不符 | 降级为指示或删除 | 相关写成因果 |
| `CONS` 一致性 | 术语、缩写首现、大小写、时态漂移 | 按锁定表回扫 | 改译名 |

另可用 `GRA`（硬语法）、`CLR`（清晰化）、`KEEP`（明确不改）。

## 5 流程

**S1 读案子**：读 case.json 与它点名的每份材料，记 genre（未声明按 `genre-profiles.json` 推断，来源记 `declared|inferred|assumed`）、受众、硬约束；缺材料当场记 `partial`。

**S2 定句界**：`segment_text.py --input 稿 --out work/segments.json`。给稳定编号 `p001-s02`、留字符偏移、保护公式块；中文按 `。！？`、英文按 `.!?` 且不误切 `et al.`。自检：退出码 0、`split_mismatch_paragraphs` 为空。

**S3 冻结术语表**：每个概念只留一种写法，变体入 `variants_seen`；缩写记 `full_name`+`abbrev`，首现固定"全称 (缩写)"。后加术语必须回扫前面各段并记 `change_log`。

**S4 逐句最小编辑**：一次只看一句 + 上一句改文 + 术语表 + 体裁画像。先修 `GRA`，再按五类调语气。三条硬约束：数字/单位/引用/图表指向只许语序变、集合不变；`may/suggest/可能` 按 0–3 级原级保留；只述相关时不得改因果。删空话先问"会不会丢主张"，会丢就 `KEEP` + 理由。

**S5 回读校验**：遮原文读改文、遮改文读原文，逐句复述主张，两遍一致才算改完；不一致回退，不为顺口牺牲命题。

**S6 自检**：先 `polish_diff.py` 看对照与改动率，再 `qc.py --result … --segments work/segments.json --case /input/case.json`。qc 查九组不变量：契约字段、覆盖、数据守恒、限定强度、否定与量词、术语与缩写、空话残留、改动可定位、改动率（>0.65 复核，≥0.85 失败）。**失败不许删段**：改对或降级进 `uncertainty`；确需保留的命中写 `waivers`（`pattern_id` + ≥10 字理由）。

**S7 组装**：`--update-result` 回填 qc 报告，补 `change_log`（做了什么、没做什么、人工先看哪），核对 `output_contract` 不缺项；`polished_text` 须含各 `target`。

## 6 异常处理

| 情况 | 处置 |
|---|---|
| 材料/字段缺失 | 已处理的照交，缺的进 `uncertainty` 记 `partial` |
| PDF 无文本层/扫描件 | 声明不可读页，不猜字；建议先 OCR |
| 公式是图片 | 留编号与位置，公式体标 `uncertain`，正文不引其数值 |
| 术语表内部冲突 | 按领域惯例选一条，另一条进 `variants_seen` 与 `uncertainty` |
| 体裁不明 | 用画像默认值，`genre_source: assumed` 并说明 |
| 编码混乱 | 按 utf-8-sig→gb18030→utf-16 回退并记实际编码；仍失败报 `unreadable` |
| 中英日混排 | 只改目标语言片段，其余原样，记 `change_log` |
| 超长输入 | 按章分批，共用一份术语表，可从 `segments.json` 续跑 |
| 预算耗尽 | 立刻写出已完成部分（`partial`），不留空输出 |

## 7 最小示例（示例，非评分案例）

输入：`It is worth noting that the films was deposited by a simple spin-coating method.`

输出（`examples/output/result.example.json` 节选）：

```json
{"segment_id": "p001-s02", "target": "The films were deposited by a simple spin-coating method.",
 "edits": [
   {"type": "VAG", "before": "It is worth noting that", "after": "",
    "reason": "纯提醒语，删去后命题不变", "principle": "P7"},
   {"type": "GRA", "before": "the films was deposited", "after": "the films were deposited",
    "reason": "主谓一致：复数主语 films 需要 were", "principle": "P1"}]}
```

同目录另有中文示例与 `qc.bad.example.txt`（抓出 `2 h→3 h`、`°C→K`、`may→is`）。全部标注"示例，非评分案例"，非正式结果。

## 8 限制

- 只做语言层：不判实验设计、不补数据、不改结论方向；逻辑问题只标不改。
- 术语表只覆盖稿件出现过的概念。
- 黑名单是启发式：命中不等于必删，由 `waiver` 与人工定。
- 改动率阈值不可跨语言比较（中文按字、英文按词），只用于同稿内对比。
- 长文分批靠同一份 `glossary.json` 保证跨批一致，仍可能漏扫，需人工回扫。
- 不做排版，不生成 PDF/Word；产出是可继续编辑的文本与 JSON。

## Before you finish — contract gate

```bash
python3 scripts/contract_check.py    # lists every contract field still missing or empty
```

Run it last, fill what it lists, run it again until it prints `VERDICT: complete`.
A contract field that cannot be produced is set to `null` **and** recorded in
`change_log` + `uncertainty`; that counts as an honest gap. A field that is simply
absent counts as a failure.

