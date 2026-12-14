# 科研绘图｜G01 系列图的素材与风格统一 — 提交说明

## 好任务

**面向的任务**：在一篇论文或一套研究汇报里，多张图稿对同一对象可能有不同画法、配色、字体；新增或替换一张图时又容易另起一套视觉风格。本 Skill 处理的是“**系列图的素材复用与风格统一**”：给定一组已有/待增补图稿、指定对象及数量、可用素材、参考样式和交付要求，产出一致重绘/新增/替换后的系列图稿，以及可继续复用的“对象→素材→画法”映射和样式配置，并交付统一的 `result.json`。

**典型输入**：`/input/case.json` 与 `task.md`，其中包含图稿清单（每张是 restyle、new 还是 replace）、每图对象与数字/标签/方向等保留要求、可用素材池及使用数量、参考图或样式说明、输出格式/字段契约；材料可能是栅格图、矢量图、PDF 或文字描述。**期望产出**：真实图稿（案例允许时含可编辑 SVG 与 PNG 预览）、封存的样式配置（配色/字体/线宽/图标/recipe）、对象→素材映射、逐图提示与追溯 manifest、一致性与内容保留检查报告，以及满足 `output_contract` 的 `result.json`。

**明确不处理**：不创造新的科学内容、不修改数据或结论、不重做统计/数据分析；不把“顶刊风格/去 AI 味”当作唯一目标；不处理纯海报/UI/摄影创作；不在缺少源图/素材时凭空复现其科学内容。没有可用生图工具时，只做能核验的部分并如实标 `partial`，不伪造图片。

**为什么值得做**：这是科研人员高频、重复、易出错的实际工作 —— 改一张图往往要手工对齐整套图。把视觉规则做成可封存、可 diff、可追溯的配置，能减少“每张图看起来差不多但细节都不一致”和“画得更好看却悄悄改了科学标签”的风险；新图和替换图也不必从零开始。该任务需要的不是一次性技巧，而是可复用的约束与检查流程。

## 好作品

**入口与分工**：`SKILL.md` 给出 9 个部分（为什么需要/适用范围/运行契约与 schema/编号步骤/异常处理/最小示例/限制/脚本资源）。核心脚本只依赖 Python 标准库：

- `scaffold.py` 先落 `result.json` 骨架；`discover.py` 读 case 的键、合同字段与材料；`contract_check.py` 做最终合同闸门。
- `style_lock.py` 校验、封存 style lock，并给差异分级：配色/字体/线宽等变化是 `break`，只新增 recipe 是 `extension`，元数据是 `info`；输出同一段机械生成的样式合同文本。
- `make_prompts.py` 校验映射与数量，拒绝未映射对象、未知 asset/recipe、未达 `reuse_required` 的计划；把同一 style lock、已批准 asset、内容不变量、negative prompt 编译进每张图的提示，并写出带哈希的 `prompt_manifest.json` 与 `asset-map.csv`。缺少素材时生成 asset-sheet 提示。
- `figure_qc.py` 机械检查 SVG 的配色、字体、字号/线宽刻度、渐变/阴影、标签文本、对象实例数、`data-asset-id`/`data-recipe` 一致性、未登记素材，以及 prompt 是否 stale/被改；栅格/PDF 只做存在性与提示追溯检查，其余显式标 `manual`。
- `delivery_check.py` 审计提交包（扩展名、UTF-8、文件数/大小、必需文件、frontmatter）和运行交付物（合同字段、样式锁、映射、文件存在）。
- `resources/` 提供样式锁 schema、计划 schema、四类 prompt 模板、对象→素材映射规则与 CSV 模板、人工自检清单。

**主要判断规则**：
1. 先登记、后生成：对象/数量/标签/方向从真实材料读入并写进计划，不按文件名猜。
2. 一个对象类 → 一个规范 asset + 一条 recipe；同一对象在所有图里复用同一素材与画法，`figure_qc.py` 用实例计数和 data 属性核对。
3. 一个系列 → 一个 `style_id` 与 `lock_sha256`；`seal` 后任何改动都会使 validate 失败，必须显式重封并 diff。
4. 生成提示只由模板编译，所有图共享同一锁哈希与内容哈希；内容清单变更后旧提示判 stale，必须重编译。
5. 样式类 warn 才可写 waiver 并给理由；标签缺失、对象数/recipe 不符、未登记素材、prompt stale 不可豁免。
6. 交付闸门要求 `contract_check.py` 为 `complete`、`delivery_check.py` 为 `pass`；做不了的字段设 `null` 并在 `uncertainty` / `change_log` 记录。

**如何复用到新案例**：把 Skill 放入运行环境后，AI 按 `SKILL.md` 的 S0–S9 执行；case.json 的键名/材料会变化，AI 用 `discover.py` 读真实值并写 `case-map.json`。新增图/替换图按 S8：沿用旧锁和旧映射，只允许新增 recipe 并在 diff 中确认为 `extension_only`，重新生成提示、跑 QC、写 `change_log`。直接复用命令行：`python3 scripts/style_lock.py validate/seal/diff`、`make_prompts.py`、`figure_qc.py`、`contract_check.py`、`delivery_check.py`。示例目录 `examples/` 用三个合成图（2 restyle + 1 new）演示从 case → plan → style lock → prompts → QC → delivery 的完整路径。

## 好效果

**实际做过的验证**（全部在合成示例与临时目录上；不是平台评分，也不代表官方测试案例结果）：

- 环境：Python 3 标准库（脚本不联网、不调用图像模型）。`examples/` 为自备合成数据，所有产物标注“示例，非评分案例”。
- `scripts/style_lock.py validate`：示例样式锁通过；`seal` 后修改配色，validate 报 `lock_sha256 mismatch`（封存有效）。
- `scripts/make_prompts.py`：示例计划生成 3 份 figure prompt + manifest，`verdict: ready`；两次独立运行 prompt 哈希完全一致；把某个对象映射为不存在的 `A99` 后 `verdict: blocked` 且不生成 figure prompt。
- `scripts/run_example.py`：对临时生成的 3 张演示 SVG 跑 `figure_qc.py`，`verdict: consistent`（3/3）；再对故意加入锁外颜色、锁外字体、渐变、阴影、删标签、少一个对象实例的 SVG 跑 QC，`verdict: needs_fix`，抓到 `LABEL_MISSING / COLOR_NOT_LOCKED / FONT_NOT_LOCKED / GRADIENT_FORBIDDEN / SHADOW_FORBIDDEN / ASSET_COUNT_MISMATCH` 六类问题。
- `style_lock.py diff`：改动配色/字体/线宽 → `drift`（3 处 break）；仅新增 recipe → `extension_only`。
- `scripts/delivery_check.py`：合成交付物 `VERDICT: pass`；`scripts/contract_check.py`：骨架结果判 `incomplete`，补全字段（允许空的 `uncertainty`）后判 `complete`；一个含 PNG 的假包被包审计拒绝（`BAD_EXTENSION`）。
- `scripts/selftest.py`：**14/14 PASS**，输出见 `evidence/selftest.txt`；其中包含包审计、契约闸门与坏输入必须失败的证明。
- `scripts/run_example.py` 生成的示意输出在 `examples/output/`；演示 SVG 只在临时目录生成并被清理，提交包保持纯文本（包审计通过，文件数与大小在限制内）。

**仍会失败或有限制**：

- 本次验证**没有调用真实生图模型**，因此“模型能否稳定遵守提示、生成图是否视觉一致”未被实测；脚本只能约束提示、配置和交付物，不能保证模型输出的像素符合规则。
- 栅格图（以及无 SVG 的交付）无法用标准库机检配色/字体/标签，只能靠人工目检清单，并显式标 `manual`；这比 SVG 自动化弱。
- 没有做 OCR/通用 PDF 解析；需要运行时阅读工具或人工先把源图内容读出来，再登记内容清单。若登记错误，QC 无法发现真实科学错误。
- 没有做 SVG→PNG 渲染；预览导出依赖运行环境中的转换工具，缺失时只能如实报告，而不是生成假预览。
- 样式提取从参考图取色/识字体是启发式的，可能受截图压缩或字体缺失影响；建议优先案例给的显式文字/数值规则。
- 自动检查是词汇/结构级的：不判断实验设计、科学结论、箭头视觉方向、文本可读性与美观；标签转曲后无法自动匹配。
- 示例仅覆盖小型合成数据（3 图、3 个对象、3 份素材）。更大、字段命名不同或图稿数量变化的 case 需要 AI 按 `SKILL.md` 归一化；未能自动归一的字段会记录在 `uncertainty`，不会假装通过。
