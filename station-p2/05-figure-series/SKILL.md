---
name: g01-figure-series-style-lock
description: "科研绘图·系列图的素材与风格统一（G01）：先冻结“对象→素材→画法”映射与 style lock（配色/字体/线宽/图标/recipe），再用同一个锁哈希编译生图/改图 prompt，逐图生成或编辑，并机械核对配色、字体、标签、对象数量与素材复用；新增或替换图稿时沿用已确认的素材和样式配置。Trigger on: 科研绘图, 系列图风格统一, 素材复用, G01, 图稿重绘, 新增图稿, 替换图稿, 配色字体统一, 对象画法一致, 同对象同画法, figure series, consistent figure style, reuse figure assets, restyle figure, match figure style, style lock."
---
## Step 0 — orient before touching anything

```bash
python3 scripts/discover.py    # prints the case, the material paths and output_contract
python3 scripts/scaffold.py    # writes a valid /app/output/result.json immediately
```

Read the real files discovered from `/input/case.json`; never infer content from
a file name or from the case label. `discover.py`, `scaffold.py` and
`contract_check.py` always exit 0 — read their printed output, not the exit code.

## Output contract and budget

The case's `output_contract` lists the fields the grader checks. Every field must
be present in `/app/output/result.json`: a normal value when available, `null` +
`uncertainty` + `change_log` when it genuinely cannot be produced. A field that
is simply absent counts as a failure; an honest gap does not.

The runtime gives 64 model requests and 900 seconds per case. Spend the budget in
this order: scaffold → read materials → produce the contract fields in order →
self-check → stop. When ~80% of the budget is gone, write the best complete
result instead of starting a new idea.


## Quick start (do this first)

```bash
python3 scripts/scaffold.py        # 立即写出 /app/output/result.json 骨架，后续覆盖
python3 scripts/discover.py        # 打印 case.json 顶层键、output_contract、材料真实路径
```

`scaffold.py` / `discover.py` / `contract_check.py` 完成检查后都以 0 退出；**读打印的
VERDICT 和字段，不要只读退出码**。其余脚本同理（仅输入无法解析时退出 2）。
预算 64 次请求 / 900 秒：先保证骨架和真实产物落盘，再追求完美；到约 80% 预算时
停止探索，交付诚实的最完整结果。

# 科研绘图 · G01 系列图的素材与风格统一

## 1 为什么需要

基础 Agent 在这类“多图成系列”的任务上稳定出现四类失败，本 Skill 的每条规则都对着其中一类：

1. **同对象越画越不像**：每张图重新写提示、重新“想象”对象，形状、线宽、图标风格各不一样；即使给了素材，也只是“参考一下”，没有逐图复用同一素材。→ 用冻结的 **对象→素材→recipe 映射**，提示里写死 asset id，SVG 里用 `data-asset-id`/`data-recipe` 标注，脚本核对实例数与 recipe。
2. **配色、字体、线宽漂移**：生图模型每次都带回一点新颜色/新字体，系列图并排就看出不统一。→ **style lock** 用角色名锁死精确 hex、字体族、字号、线宽、图标风格；所有提示逐字包含同一锁，QC 扫描实际 SVG 是否只用了这些值。
3. **科学内容被悄悄改写**：标签被翻译/缩写、数字或单位变了、箭头反了、对象少了一个，图看起来“更漂亮”但结论变了。→ 生成前把标签、数字、单位、对象计数、连接、方向登记进 **content inventory**；QC 逐项核对；栅格图必须做人工目检并如实标注，不能机检通过就写 `ok`。
4. **新增或替换一张图就重来一套风格**：没有可复用的配置，或每次复制粘贴后悄悄改了配色；旧图与新图之间没有一致性证据。→ 用**同一条 style lock**（同一 `style_id` 与 `lock_sha256`）与**同一份 asset map** 扩展新图；仅允许 `render_recipes` 新增 recipe，`style_lock.py diff` 判定 `extension_only`；提示与图稿的哈希都留在 manifest 里供复核。

以上对照口径是设计目标与检查手段，不宣称任何平台分数。

## 2 适用 / 不适用

**适用**：给定一组已有或待增补的科研图稿（图+schema、对象说明、可用素材、参考样式、数量/保留要求、`output_contract`），需要：
- 把现有图稿重绘/改绘成统一画法、图标、配色、字体；
- 生成系列图并复用给定素材，保留原有科学内容；
- 新增一张系列图或替换其中一张，且继续沿用已确认的素材与样式；
- 交付实际图稿 + 可复用的样式配置/素材映射 + 检查报告。

**不适用**：要求 Skill 自行创造新科学内容、改数据/结论、重做数据分析或统计；单纯设计海报/UI/摄影风格；只给“顶刊风格”“去 AI 味”之类无法操作化的审美要求；不提供任何源图/素材却要求复现其内容。遇到这些，如实说明范围并只做可核验的部分。

## 3 运行契约与输出 schema

### 3.1 输入

- `/input/case.json` + `/input/task.md`；材料路径以 case.json 为准。**按真实文件读取，不按文件名猜内容。**
- case 的字段命名可能随案例变化。`discover.py` 会列出顶层键、`output_contract` 字段、材料路径和是否为图像/二进制；再用你的文件/图像阅读工具打开真实材料。把“案例键 → 本 Skill 角色”的映射记在 `/app/work/case-map.json`（案例 id、图稿数量与操作、素材、样式来源、约束、输出契约字段）。
- 若 `output_contract` 不存在，用本 Skill 的标准核心字段并说明；若存在，**每个字段都必须在 result.json 里出现**。

### 3.2 工作目录与可复用产物

在 `/app/work/` 保留证据链（可选名字，但脚本参数要对上）：

| 路径 | 内容 |
|---|---|
| `/app/work/figure-plan.json` | 内部计划：assets + figures + 内容不变量 + 输出路径（schema: `resources/figure-plan.schema.json`） |
| `/app/work/style-lock.json` | 已校验、已 `seal` 的样式锁（schema: `resources/style-config.schema.json`） |
| `/app/work/prompts/` | 每图 prompt + negative prompt，`prompt_manifest.json` |
| `/app/work/asset-map.csv` | 对象→素材映射导出（可读表） |
| `/app/work/generation_log.json` | 每次生图/编辑调用的模型/工具、参数、seed、输入参考、输出与 prompt 哈希 |
| `/app/work/qc/figure_qc.json` | 一致性/保留检查报告 |
| `/app/work/raw/` | 模型原始输出（如有），不覆盖，便于回溯 |

### 3.3 输出

- 图稿放在 `/app/output/`（或 case 指定的位置），保留可编辑文件（案例允许时交付 SVG）及所需预览（通常 PNG）；文件命名以案例为准。
- 可复用配置与映射随结果一起交付：封存的 style lock、asset map、prompt manifest（以及 prompt 文本，若有帮助）。
- `/app/output/result.json`：至少包含 `case_id`、`status`、`figures[]`、`style_config`、`asset_mapping`、`qc`、`sources`、`uncertainty`、`change_log`，**并补齐案例 `output_contract` 的所有字段**。若合同要求别的字段名，按合同写，并让字段值指向真实文件或内嵌内容。

`status`：`ok`（图稿全部真实生成且 QC 无 fail）；`partial`（部分图/字段缺失、栅格目检未完成、无生图工具等，写清缺什么）；`unreadable`（关键材料不可读）；`refused`（确非系列图统一任务）。

最小结构（示例，非评分案例）：

```json
{
  "case_id": "<以 case.json 为准>",
  "status": "ok | partial | unreadable | refused",
  "figures": [
    {"figure_id": "fig01", "operation": "restyle",
     "svg": "/app/output/fig01.svg", "png": "/app/output/fig01.png",
     "asset_ids": ["A01", "A02"],
     "style_lock_sha256": "<锁哈希>", "status": "ok"}
  ],
  "style_config": "/app/output/style-lock.json",
  "asset_mapping": "/app/output/asset-map.csv",
  "prompts": {"manifest": "/app/output/prompts/prompt_manifest.json", "dir": "/app/output/prompts"},
  "qc": {"verdict": "consistent | review | needs_fix", "report": "/app/output/qc/figure_qc.json", "fails": 0},
  "sources": [{"role": "case", "path": "/input/case.json"}],
  "uncertainty": [{"reason": "...", "needs": "..."}],
  "change_log": [{"action": "...", "detail": "...", "at": "step N"}]
}
```

- 字段不能缺；确实做不了的字段设 `null`，并在 `uncertainty` 与 `change_log` 写明原因（SPEC：诚实缺口不算缺字段）。
- `uncertainty`/`waivers` 这类列表可以为空；`figures` 不得为空。

### 3.4 核心数据契约（摘要）

- **style lock**：`palette`（角色→精确 hex）、`typography`（字体族/fallback/字号/字重）、`strokes`（线宽角色/连接线/箭头/端点）、`shapes`（圆角/渐变/阴影/质感）、`icons`（图标语言）、`render_recipes`（画法角色→填充/描边/线宽/标签字号引用）、`layout`、`rules`。必须能通过 `style_lock.py validate`；用 `seal` 生成 `lock_sha256`，之后任何修改都会使 validate 失败，直到显式重封并 diff。
- **figure plan**：每张图 `operation`（restyle/new/replace）、`content.labels[]`（精确保留的标签/数字/单位/符号）、`content.objects[]`（对象类→asset_id→count）、`orientation`/`connections`、`preserve[]`、输出路径；每份 asset 有 `asset_id/object/recipe/status/source`，可带 `reuse_required`。一个对象类默认只允许一个规范 asset。
- **prompt manifest**：每个 prompt 的 `style_lock_sha256`、`content_sha256`、`prompt_sha256`；图稿内容或锁变化后旧 prompt 被判 stale。
- **QC**：对 SVG 检查颜色/字体/字号/线宽/渐变阴影/标签/对象实例数/recipe/未登记素材/prompt 一致性；对栅格图明确标 `manual`，按 `resources/self-check.md` 目检。

## 4 编号步骤（每步都产出 + 自检）

**S0 建骨架、看题面**
```bash
python3 scripts/scaffold.py
python3 scripts/discover.py
```
读 `task.md` 与 `resources/self-check.md` 的 A 节。产出：`result.json` 骨架（`status: partial`）与 `/app/work/case-map.json`。自检：骨架已存在；合同字段清单已抄下；发现材料不可读就当场记 `partial`，不猜。

**S1 读真实材料，拆要求**
逐一打开 case 点名的文件；图像/PDF 用运行时的图像阅读工具。记录：图稿数量、每张的操作、指定对象及数量、可用素材及数量、参考样式、需保留部分、交付格式；每条记来源定位（文件路径/页/图号）。产出：更新 `case-map.json`。自检：每个 object/数量/标签都能指回材料；缺项进入 `uncertainty`。

**S2 建素材清单与内容不变量（figure-plan.json）**
按 `resources/figure-plan.schema.json` 写计划。没有案例素材的对象先标 `status: pending`；相同对象登记唯一规范 `asset_id` 与 `recipe`（recipe 在 S3 准备）。逐图登记 `content.labels`、`content.objects`、方向/连接、面板标号。对无法机器读取的源图，用图像阅读逐项人工登记并注明来源。产出：`/app/work/figure-plan.json`。自检：图数、对象数、素材数与案例一致；每个 label 是原文而不是描述；不确定处未写成确定值。

**S3 建/归一化并冻结 style lock**
从案例给定的样式配置/样式说明/参考图提取：主色与背景、字体族与 fallback、字号层级、线宽、连接线/箭头、圆角/阴影/渐变策略、图标语言、每类对象的 recipe。优先显式文字/数值要求；参考图只用来确认未明说的部分，并记 `source.type` 与 `refs`（`assumed` 也如实写）。不能自创与案例冲突的颜色/字体；确实缺的颜色/字体要写入 `uncertainty` 并说明依据。
```bash
python3 scripts/style_lock.py validate --config work/style-lock.json
python3 scripts/style_lock.py seal --config work/style-lock.json --out work/style-lock.json
```
产出：已封存 `style-lock.json`。自检：validate 无 errors；`lock_sha256` 存在；每个 recipe 的 `fill_role/outline_role/label_role/outline_width` 都是已定义角色；`rules` 至少覆盖“复用素材/保留标签计数/仅用锁定色与字体”。

**S4 锁定映射与数量**
核对每个 required object 有 `approved` asset 与 recipe；`reuse_required` 与案例要求一致；把修改写回计划。新增对象优先复用已有 recipe；只有现有 recipe 无法表达时才在 S8 扩展。产出：稳定的 `figure-plan.json`。自检：同对象无多 asset（除非案例明确要变体并记录）；pending/rejected 不进入图稿生成。

**S5 用模板编译提示（强制沿用锁）**
```bash
python3 scripts/make_prompts.py --plan work/figure-plan.json \
  --style work/style-lock.json --out work/prompts \
  --manifest work/prompts/prompt_manifest.json \
  --asset-map work/asset-map.csv
```
读 manifest 的 `verdict`、`errors[]`、`warnings[]`：
- `ready`：每图 prompt 含同一锁哈希、精确内容清单、已批准 asset id、negative prompt。
- `blocked`：先修 errors（未知 asset/recipe、数量不达、模板缺失、样式无效等），**不要用旧 prompt 继续生图**。
- 有 `pending` asset 时先跑它的 `asset-*.prompt.txt` 生成素材，检查后改 `approved`，再重跑本步。
产出：`prompts/` 与 manifest（保留在 `/app/work` 或复制到 `/app/output`）。自检：manifest 的 `style_lock_sha256` 与当前锁一致；所有 figure 都在 manifest 里；没有手工改过 prompt 文件（否则 `prompt_sha256` 对不上）。

**S6 调生图模型，逐图生成/编辑**
- 用运行时提供的生图/图像编辑工具（工具名随 runtime 变化；在工具列表中确认）。每张图把对应 prompt 文件的 **PROMPT 段原样**作为提示，NEGATIVE 段作为负向提示；同时把源图（restyle/replace）、系列参考图、以及该图用到的 approved asset 图片作为参考/编辑输入。
- 固定可复用的生成条件：同一系列尽量用相同 style reference、相同模型/参数/seed（若工具支持）；同一种对象不要另换一张新素材。
- 已有图优先“编辑/img2img”保持布局；新图用相同画布政策与构图语法。输出先落 `/app/work/raw/`，记录到 `generation_log.json`（工具、prompt 文件+哈希、参考图、seed、输出路径）。
- 出图后立即与内容清单逐项比对；发现标签/数量/方向/连接变了，带回具体差异重试或做确定性修补，**不能因为“观感好”接受科学内容变化**。
- **没有生图工具时**：不要编造图片。若案例允许且源图是 SVG，可按 style lock 做确定性 SVG 编辑（复用给定矢量素材/文字），并如实记录 `generator: deterministic_svg`；否则产出配置/提示/报告，缺的图稿写 `uncertainty`，`status: partial`。若模型只能出栅格而案例必须 SVG，优先用 SVG 合成嵌入已批准素材；不要用位图描摹假装“可编辑 SVG”。
- SVG 约定：复用对象组加 `data-asset-id` 与 `data-recipe`；文字保持可编辑；颜色只用样式锁里的 hex；字体族来自锁定清单；渐变/阴影仅在锁允许时使用。
产出：真实图稿文件 + `generation_log.json`。自检：每个交付文件真实存在且非空；若需要 SVG 却有 PNG-only，写清限制。

**S7 一致性 + 科学内容 QC**
```bash
python3 scripts/figure_qc.py --plan work/figure-plan.json \
  --style work/style-lock.json --prompts-manifest work/prompts/prompt_manifest.json \
  --out work/qc/figure_qc.json
```
- `needs_fix`：修所有 fail（颜色/字体/禁用效果/标签缺失/实例数/recipe/未登记素材/prompt stale），再跑。`review`：处理 warn 或 manual。`consistent`：才可作为 `ok` 的 QC 依据（但仅限机检范围）。
- 只允许对“样式度量类”warn 写 `waivers`（`code` + ≥10 字理由）；标签缺失、对象数不符、未登记素材、prompt stale 等**不可豁免**。
- 栅格/PDF：按 `resources/self-check.md` G 节逐项目检，并把结论（一致/不一致/待人工）写入报告或 `result.qc.manual_reviews[]`；不得写“机检通过”。
- 把 `qc` 的 verdict、锁哈希、报告路径写入 `result.json`。
产出：`figure_qc.json` 与修复记录。自检：QC verdict 与 `status` 一致（有 fail 不能 `ok`）；失败项都有可追溯的修复或豁免。

**S8 新增/替换图稿时复用（关键回路）**
1. 先用旧锁（同一 `style_id`、`lock_sha256`）与旧 asset map；不要新建一套样式。
2. 把新图/替换图作为新 figure 加入 `figure-plan.json`，复用已有对象映射；若出现新对象，优先复用已有 recipe 和已有素材；没有可用素材时按 S5 的 asset_sheet 流程生成、审阅、批准。
3. 必须新增 recipe 时：只新增 `render_recipes` 项（不修改已有项/配色/字体/线宽），重新 `seal`，再:
```bash
python3 scripts/style_lock.py diff --before work/style-lock.old.json --after work/style-lock.json
```
预期 `extension_only`（或 `same`）；出现 `break` 必须解释并重新确认，不得默默接受。
4. 重新生成提示（至少新图；建议全部），确认 `figure_qc` 无 stale；把这些动作写进 `change_log`（新增什么、为什么、影响哪些图）。
5. 对整体系列再检查一次并排一致性（S7），尤其新图与其他图的字体大小、线宽、图标风格、留白比例。
产出：更新后的锁/计划/映射/提示/QC，全部同源同哈希。

**S9 交付与自检闸门**
1. 把交付物落到 `/app/output/`：图稿、封存的 style lock、asset map、prompt manifest（可选 prompt 文本）、QC 报告。
2. 写 `result.json`：先 `case_id/status`，再 `output_contract` 全部字段，再 `sources`（每个来源文件/素材）、`uncertainty`（没做到的、假设的、无法核验的）、`change_log`（做了/没做什么、人工先看哪里）。
3. 运行：
```bash
python3 scripts/contract_check.py --case /input/case.json --out /app/output/result.json
python3 scripts/delivery_check.py --output /app/output --case /input/case.json \
  --plan work/figure-plan.json --style work/style-lock.json \
  --asset-map work/asset-map.csv
```
4. 一直到 contract 打印 `VERDICT: complete`、delivery 打印 `VERDICT: pass`。若字段确实无法完成：设 `null` 并补 `uncertainty` + `change_log`，不要把 `status` 写成 `ok`。
5. 交付前确认：没有把任何图像/二进制产物混进 Skill 提交包（运行产物只放 `/app/output`）；工作目录里的临时文件不是交付物。

## 5 核心机制：为什么这比“写个好 prompt”强

| 机制 | 做法 | 防的失败 | 可核验证据 |
|---|---|---|---|
| 角色化 style lock | 配色/字体/线宽/图标/recipe 用角色锁定 + 哈希封存 | 新颜色/新字体/画法漂移 | `style_lock.py validate/seal/diff`，prompt 中的同一哈希 |
| 对象→素材→recipe 映射 | 一个对象唯一 asset+recipe，提示写死 asset id，SVG 标注 data 属性 | 同对象不同画法、换了形似素材 | manifest、SVG 标注、figure_qc 计数与 recipe 检查 |
| 内容不变量 | 先登记标签/数字/单位/计数/方向，再生成；prompt 里逐项列出 | 科学内容被改写/丢失 | `content_sha256`、figure_qc 标签与数量检查、人工目检 |
| 锁祖先提示 + negative | 所有 prompt 共用同一 STYLE LOCK 段与 negative；提示从计划编译 | 手工写提示时遗漏规则 | prompt manifest 的锁哈希/prompt 哈希/内容哈希 |
| 新增/替换复用回路 | 旧锁+旧映射扩展；diff 只允许 extension；重编译 prompt | 新图另起一套风格 | old/new 锁 diff、change_log、serial 哈希 |
| 双层 QC | SVG 机械检查 + 栅格目检清单；明确 fail/warn/manual | 把“看起来不错”当通过 | `figure_qc.json` 的逐项 issue 与 verdict |
| 交付闸门 | contract_check + delivery_check；输出真实文件 | 缺字段/缺文件/字段空 | 脚本 VERDICT |

所有规则资源在 `resources/`：`style-config.schema.json`、`prompt-templates.json`、`object-asset-mapping.md`、`self-check.md`、`figure-plan.schema.json`。

## 6 异常处理表

| 情况 | 处置 |
|---|---|
| `case.json` 缺失/不可解析 | `status: unreadable`；保留骨架；在 `uncertainty` 写清并停止猜测 |
| 材料/字段缺失 | 能做的照做；缺的图/对象进 `uncertainty`，`status: partial` |
| 源图格式不可读（PDF/扫描件/损坏） | 声明哪些页/图不可读，不猜文字与对象；其余图照交；建议人工/转换器 |
| 样式要求互相冲突 | 以显式文字/数值为准；冲突双方写入 `uncertainty`；采用最小约定并在 `change_log` 说明 |
| 只有参考图没有样式说明 | 提取代表性颜色/字体/线宽，标 `source.type: reference_figure`，对易错点记 `uncertainty`；不要引入参考图没有的视觉元素 |
| 案例素材缺失/被标 rejected | `pending`/移出；通过 asset_sheet 生成或向人工索要；不得用形似素材顶替 |
| 对象没有 asset/recipe | `make_prompts.py` 会 blocked；先补映射或 recipe，不带病生成 |
| 样式锁无效或 seal 后又被改 | validate 修到无 errors；确认改动后用 `style_lock.py diff`，再重新 seal；变化写 `change_log` |
| prompt stale / prompt 被改 | 重新运行 `make_prompts.py`；不要手改生成文件；要改措辞改模板再重新生成 |
| 无生图模型工具/调用失败 | 若可做确定性 SVG 编辑就做并如实记录；否则保留配置/提示/报告，缺图稿写 `partial`；**不伪造图片** |
| 生成图丢失/改写科学内容 | 带差异清单重试，必要时确定性修补；重复失败就标 `partial`，不能豁免科学不变量 |
| 只有栅格输出/无法转 SVG | 交付案例要求的真实格式；机器检查做不了的标 `manual`，按 G 节目检并记录；不谎称“已机检” |
| 字体在本机缺失 | 用锁定清单里的已有 fallback；全系列统一；若只能替换，记录实际字体和限制 |
| 输出合同字段命名不同 | 按 `output_contract` 的实际键名写；额外保留本 Skill 的标准键；字段不能少 |
| 预算将尽 | 80% 时停探索，先写出已完成的真实图稿/配置/报告与诚实 `partial` 结果；`result.json` 不可缺 |
| 需要新 recipe | 只做增量，不改旧项；seal + diff 确认 `extension_only`；`change_log` 记录 |

## 7 最小示例（示例，非评分案例）

输入（`examples/input/`，合成案例）：3 张图（2 张 restyle + 1 张 new）、3 个对象（gold_nanoparticle / lipid_bilayer / cell）、3 份给定素材、样式说明。

样式锁摘录（已 seal，`lock_sha256: 270a6731…`）：

```json
{
  "style_id": "g01-example-series",
  "palette": {"background": "#FFFFFF", "ink": "#1F2933", "primary": "#1F6E8C",
              "secondary": "#C08A2E", "membrane": "#7C8F3A", "cell": "#E6D5C3", "accent": "#9B2C2C"},
  "typography": {"family": {"latin": "Arial", "cjk": "Noto Sans CJK SC"},
                 "fallback": ["Helvetica", "sans-serif"],
                 "sizes_pt": {"panel_label": 9, "node_label": 7, "annotation": 6, "legend": 6}},
  "strokes": {"widths_pt": {"outline": 0.6, "connector": 0.8, "emphasis": 1.2},
              "connector": {"style": "solid", "arrowhead": "filled_triangle"}},
  "shapes": {"gradient": false, "shadow": false},
  "render_recipes": {
    "sphere_flat": {"icon": "sphere", "fill_role": "secondary", "outline_role": "ink",
                    "outline_width": "outline", "label_role": "node_label"}
  }
}
```

计划摘录（`examples/input/figure-plan.example.json`）：

```json
{"assets": [{"asset_id": "A01", "object": "gold_nanoparticle", "recipe": "sphere_flat",
             "status": "approved", "reuse_required": 7}],
 "figures": [{"figure_id": "fig01", "operation": "restyle",
              "content": {"labels": ["a", "AuNP", "membrane", "uptake"],
                          "objects": [{"object": "gold_nanoparticle", "asset_id": "A01", "count": 3},
                                      {"object": "lipid_bilayer", "asset_id": "A02", "count": 1}]}}]}
```

实际跑通（示例）的检查结果：

- `style_lock.py validate` → `valid`（示例已 seal）。
- `make_prompts.py` → `VERDICT: ready`，3 个 figure prompt + manifest；每个 prompt 带同一锁哈希，negative 写明禁止新色/新字体/改标签/改数量。
- `figure_qc.py` 对演示合成 SVG → `consistent`；故意改坏后 → `needs_fix`，抓到 `LABEL_MISSING / COLOR_NOT_LOCKED / FONT_NOT_LOCKED / GRADIENT_FORBIDDEN / SHADOW_FORBIDDEN / ASSET_COUNT_MISMATCH` 六类问题。
- `style_lock.py diff` 对改动配色/字体/线宽的版本 → `drift`（3 处 break）。
- `delivery_check.py` 对合成交付物 → `pass`。
- `selftest.py` → 14/14 通过（见 `evidence/selftest.txt`）。

这些是**合成示例**，不是官方测试案例；示例用 SVG 只在临时目录生成，不在提交包内。示例没有调用真实生图模型；`result.example.json` 的 `status: ok` 只是字段示意，不代表实际生成完成。其余输出在 `examples/output/`，均标注“示例，非评分案例”。

## 8 限制

- **不判科学意义**：只能核对清单里的标签、数量、方向、颜色等可观察属性；实验设计、正确性、单位换算是否科学正确，仍需人工/领域检查。若清单本身抄错，QC 抓不到。
- **生图不可控**：脚本不调用图像模型，也不能保证模型遵守提示；模型可能改写小字或形状，需要目检与重试。栅格输出无法靠本 Skill 机检。
- **样式提取是启发式**：从参考图取色/识字体依赖视觉工具和人工判断；精确字体需本机安装；颜色可能受截图压缩影响。应优先案例的显式说明。
- **SVG 检查偏词汇**：只查声明中的颜色/字体/字号/线宽、标签文本、data 属性计数等；不查语义正确、箭头视觉方向或视觉美观。标签转曲后无法自动核对。
- **不能自己渲染**：脚本只用标准库，不做 SVG→PNG/PDF 转换；预览渲染依赖运行时可用工具（浏览器/Inkscape/cairosvg 等）。没有工具就如实说明。
- **不 OCR、不解析任意 PDF**：需用运行时阅读工具/人工先把图片/PDF 内容读出来，再登记清单。
- **案例 schema 多样**：不保证任何案例都能自动映射；AI 需要读实际键名与文件。`case-map.json` 与 `uncertainty` 用于记录不匹配。
- **豁免可被滥用**：只有样式度量类 warn 可写 waiver；人工检查仍需确认，不可把科学不变量问题标记成豁免来让脚本“通过”。
- **Skill 自身限制**：提交包只收文本，因此不预置真实图片/示例图；示例 SVG 只在运行时临时生成。运行产物不受文本资源上限限制。

## 9 脚本与资源（可运行）

```bash
python3 scripts/discover.py                 # 读题意，打印合同/材料
python3 scripts/scaffold.py                 # 先写 result.json 骨架
python3 scripts/style_lock.py validate --config work/style-lock.json
python3 scripts/style_lock.py seal --config work/style-lock.json --out work/style-lock.json
python3 scripts/style_lock.py diff --before old.json --after new.json
python3 scripts/make_prompts.py --plan work/figure-plan.json --style work/style-lock.json \
  --out work/prompts --manifest work/prompts/prompt_manifest.json --asset-map work/asset-map.csv
python3 scripts/figure_qc.py --plan work/figure-plan.json --style work/style-lock.json \
  --prompts-manifest work/prompts/prompt_manifest.json --out work/qc/figure_qc.json
python3 scripts/contract_check.py
python3 scripts/delivery_check.py --output /app/output --case /input/case.json \
  --plan work/figure-plan.json --style work/style-lock.json --asset-map work/asset-map.csv
```

| 文件 | 作用 |
|---|---|
| `scripts/scaffold.py` | **先写骨架**：保证 `/app/output/result.json` 从第 1 秒起存在，字段可被合同检查识别 |
| `scripts/discover.py` | 只读定向：case 路径/顶层键/output_contract/材料清单与类型 |
| `scripts/style_lock.py` | **真实脚本**：样式锁校验、封存哈希、差异分级（info/extension/break）、打印样式合同文本 |
| `scripts/make_prompts.py` | **真实脚本**：校验映射/数量，编译带锁提示、negative、prompt manifest、asset-map CSV |
| `scripts/figure_qc.py` | **真实脚本**：SVG 配色/字体/效果/标签/实例数/recipe/prompt 追溯检查；栅格标 manual |
| `scripts/delivery_check.py` | 提交包合规审计 + 运行交付检查（合同字段、样式锁、映射、图稿文件） |
| `scripts/contract_check.py` | 最后闸门：合同字段缺失/为空（present-but-empty）检查 |
| `scripts/run_example.py` / `scripts/selftest.py` | 在合成示例上跑通全链路；验证坏输入会失败；写 `evidence/selftest.txt` |
| `resources/style-config.schema.json` | 样式锁 JSON Schema |
| `resources/figure-plan.schema.json` | 计划 JSON Schema |
| `resources/prompt-templates.json` | 重绘/替换/新增/素材表四类提示模板 |
| `resources/object-asset-mapping.md` + `.template.csv` | 对象→素材→recipe 映射规则与表模板 |
| `resources/self-check.md` | 一致性与科学保留的人工/程序自检清单 |
| `examples/` | 合成输入与示意输出（**示例，非评分案例**） |

**最后一步：`contract_check.py` 必须打印 `VERDICT: complete`；`delivery_check.py` 必须打印 `VERDICT: pass`。** 一个字段做不出来就写 `null` + 原因（`uncertainty` 与 `change_log`），这是诚实缺口；字段缺失才是失败。

**示例，非评分案例**：以上示例与命令输出用于说明机制，不构成平台评分或真实论文结果。
