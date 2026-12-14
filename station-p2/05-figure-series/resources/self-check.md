# 系列图一致性与交付自检清单

先跑脚本，再做这里的人工项。**不要因为脚本通过就宣称科学内容正确**；也不要在栅格图上把“无法机检”写成“通过”。

## A. 输入与范围（做完读题面再动手）

- [ ] 已打开 `/input/case.json`，并读取它点名的全部材料；没有按文件名猜内容。
- [ ] 已记录：图稿数量、每张的操作（restyle / new / replace）、指定对象及其数量、可用素材及数量、参考样式来源、`output_contract` 字段。
- [ ] 已把每个图稿的原文标签、数字、单位、面板标号、箭头方向、连接关系、节点数量登记进 `figure-plan.json` 的 `content`；缺失项已写入 `uncertainty`，没有编造。
- [ ] 已标注哪些图是新增/替换，并确认它们必须沿用同一套 style lock 与 asset map。

## B. 样式锁

- [ ] `style_lock.py validate` 通过；`style_lock.py seal` 后 `lock_sha256` 存在且随后没有未经说明的修改。
- [ ] 配色、字体（含 fallback）、字号、线宽、连接线/箭头、圆角、图标风格、recipe 全部来自案例或参考样式，并有 `source.refs`。
- [ ] 没有把“顶刊风格”“去 AI 味”当作默认规则；没有自创与案例冲突的颜色/字体。
- [ ] 新增/替换图稿时 `style_lock.py diff` 结果为 `same` 或 `extension_only`（只新增 recipe）；出现 `break` 时必须解释并重新确认，不能悄悄接受。

## C. 素材与映射

- [ ] 每个 required object 都有且只有一个规范 asset；`asset.object` 与对象类一致，`recipe` 存在。
- [ ] 每个 asset 的 `status` 真实：给定素材核对后才标 `approved`；缺的先生成再批准；`rejected` 已移除。
- [ ] `total_uses` / `reuse_required` 满足案例要求（`make_prompts.py` 自动核对）。
- [ ] 同一对象在所有图里使用同一 asset + 同一 recipe；没有用形似但未登记的素材。
- [ ] 素材来源、版本或 SHA-256（能计算时）已记录在 manifest / 报告里。

## D. 提示词

- [ ] 全部图稿提示由 `make_prompts.py` 生成，manifest `verdict` 为 `ready`。
- [ ] 每个提示都带同一个 style-lock 哈希、完整的锁定样式段、已批准 asset id、内容不变量、negative prompt。
- [ ] 内容清单在生成提示后没有改动（否则 `figure_qc.py` 会报 `PROMPT_STALE`，需重新生成）。
- [ ] 生成提示没有被手工改到与 manifest 哈希不一致；确需改模板时改 `prompt-templates.json` 并重新生成。

## E. 生成/编辑（真实产物）

- [ ] 确实把提示交给了可用的生图模型/编辑工具，或按 SVG 路径做了确定性编辑；产物真实存在，不是只给建议。
- [ ] 已记录使用的模型/工具、参考图、seed（若支持）、输出路径与原始文件；不在包内伪造图片。
- [ ] 每张图都保留原有科学内容：标签、数字、单位、符号、对象数量、箭头方向、连接、面板标号、坐标轴刻度；新增/替换图稿只用同一系列已有素材或经批准的新素材。
- [ ] 矢量输出保留可编辑文字（若案例要求）；SVG 里复用对象组带 `data-asset-id` / `data-recipe`。
- [ ] 需要的 PNG 预览已真实导出；如果运行时没有转换工具，已在 `uncertainty` 说明缺哪一步，而不是假装有。

## F. 程序化一致性检查

```bash
python3 scripts/figure_qc.py --plan work/figure-plan.json --style work/style-lock.json \
  --prompts-manifest work/prompts/prompt_manifest.json --out work/qc/figure_qc.json
```

- [ ] `verdict` 为 `consistent`（`review` 需逐条解释/修复；`needs_fix` 必须先修）。
- [ ] 配色只含 locked palette（含 `extra_allowed_hex`/背景），无自创色；无锁定外的字体。
- [ ] 样式锁禁止渐变/阴影时，SVG 中没有相应元素。
- [ ] 字号、线宽属于锁定刻度；如因单位或特殊标注偏离，写 `waivers`（`code` + ≥10 字理由），不能隐藏。
- [ ] 每个 required label 作为可读文本存在；标签被转曲时记为 `manual`，目检确认。
- [ ] 每个 asset 的实例数等于内容清单；没有 `UNDECLARED_ASSET`；recipe 与映射一致。
- [ ] 提示 manifest 与当前样式锁、内容清单一致（没有 stale / edited prompt）。

## G. 栅格图专项目检（无 SVG 或不提供 SVG 时必做）

对每张栅格图逐项记录（可以写入报告或 `result.qc.manual_reviews[]`）：

- [ ] 配色：与系列参考图/样式锁逐色对比，无额外颜色。
- [ ] 字体与字号层级：标题/面板标号/节点标签/注释与系列一致；无换字体、无缺字方块。
- [ ] 线宽、箭头、连接线样式与系列一致。
- [ ] 图标/对象画法：同对象与已批准素材一致，未出现写实/矢量混搭或重画的形似物。
- [ ] 科学内容：标签逐字、数字/单位、节点数量、箭头方向、连接、面板标号、坐标轴刻度无改动。
- [ ] 版面：未裁切、未遮挡、未新增未要求的水印/标题/边框。
- [ ] 结论：一致的项、仍不一致的项、需要人工复核的项分开写；不一致不能标 `ok`。

## H. 新增/替换图稿的复用检查

- [ ] 复用当前 `style_id` 与 `lock_sha256`（不是新建一套样式）。
- [ ] 只新增必要的 asset/recipe；已有对象的映射没有变化。
- [ ] 新图加入 manifest 与资产映射，并重新生成全部提示（或至少验证旧提示仍与当前 lock 匹配）。
- [ ] 新图与系列其他图并排放置时，检查尺寸比例、字体大小、线宽、留白、图标风格一致。
- [ ] `change_log` 记录了新增了什么、为什么、影响了哪些图；`uncertainty` 记录了无法确认的部分。

## I. 交付与如实汇报

- [ ] 所有声明的图稿路径（SVG/PNG 等）真实存在且非空；输出文件名与案例要求一致。
- [ ] `result.json` 含 `case_id`、`status`、图稿清单、样式配置引用、映射引用、QC 报告、`sources`、`uncertainty`、`change_log`，以及案例 `output_contract` 的全部字段。
- [ ] `status` 与实际一致：部分失败写 `partial`，不要写成 `ok`；无法完成的字段设为 `null` 并给出原因。
- [ ] 已运行：
  - `python3 scripts/contract_check.py` → `VERDICT: complete`
  - `python3 scripts/delivery_check.py --output /app/output --case /input/case.json ...` → `VERDICT: pass`
- [ ] 交付目录内若包含提示词/报告/配置，均为文本且可读；运行产物（图片）不放进 Skill 提交包。
- [ ] 提交包本身只含允许扩展名的 UTF-8 文本，无 BOM、无 `__pycache__`、无符号链接，文件数与大小在上限内。

## 常见问题对照

| 症状 | 可能原因 | 处置 |
|---|---|---|
| `COLOR_NOT_LOCKED` | 模型/源图带入新颜色 | 改回锁定色，或在案例确实要求时先扩展 style lock 并 diff |
| `FONT_NOT_LOCKED` | 新字体或 fallback 不一致 | 改回锁定字体族；不要临时加字体 |
| `LABEL_MISSING` | 文字被改写/裁掉/转曲 | 补回准确文本；转曲则目检并记录 manual |
| `ASSET_COUNT_MISMATCH` | 对象数量、重复标注或漏标 `data-asset-id` | 先确认科学数量，再修正标注/实例 |
| `RECIPE_MISMATCH` | 同对象换了画法 | 按映射统一 recipe 与素材 |
| `PROMPT_STALE` | 改计划后没重新生成提示 | 重新 `make_prompts.py` |
| `RASTER_NEEDS_VISUAL_REVIEW` | 输出是位图/PDF | 做 G 节目检并写结论 |
| `OUTPUT_MISSING` | 计划声明的文件未生成 | 生成真实文件或改计划并说明 |
| 样式 `lock_sha256 mismatch` | 封存后又改配置 | 复核改动，重新封存并做 diff |

**示例，非评分案例**。本清单本身不是评分标准；它是防止“看起来差不多”却丢科学内容、或者新图另起风格的操作检查。
