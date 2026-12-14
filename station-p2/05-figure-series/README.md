# 科研绘图 · G01 系列图的素材与风格统一（Skill）

**一句话**：把“系列图风格统一”从一次性提示变成可复用契约 —— 先冻结 **对象→素材→画法映射** 与 **style lock**（配色/字体/线宽/图标/recipe），再用同一个锁哈希编译每张图的 prompt，逐图生成/编辑，并用**机械检查 + 人工清单**核对配色、字体、标签、数量、素材复用；新增/替换图稿继续用同一锁和映射。

> `examples/` 全部是合成示例，均标注“示例，非评分案例”；GitHub 链接：`PENDING`（由 lead 统一填写后替换）。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 9 个部分：为什么需要、适用/不适用、运行契约与 schema、编号步骤、异常处理、最小示例、限制、脚本与资源 |
| `scripts/scaffold.py` | 先写 `/app/output/result.json` 骨架，避免预算中断导致空输出 |
| `scripts/discover.py` | 只读定向：case 顶层键、`output_contract`、材料类型与路径 |
| `scripts/style_lock.py` | 样式锁校验、封存哈希、差异分级（`info`/`extension`/`break`）、样式合同文本 |
| `scripts/make_prompts.py` | 校验对象映射/数量，编译带锁 prompt、negative、manifest 与 asset-map CSV |
| `scripts/figure_qc.py` | SVG 配色/字体/字号线宽/渐变阴影/标签/实例数/recipe/prompt 追溯检查；栅格标 `manual` |
| `scripts/delivery_check.py` | Skill 提交包合规审计 + 运行交付检查 |
| `scripts/contract_check.py` | 最终合同字段闸门 |
| `scripts/_common.py` | 标准库共享 helper（JSON、哈希、LF 文本、临时目录） |
| `scripts/run_example.py` / `scripts/selftest.py` | 在合成示例上跑通全链路；验证坏输入会被拒绝 |
| `resources/` | 样式锁 schema、计划 schema、prompt 模板、对象→素材映射说明与 CSV 模板、自检清单 |
| `examples/` | 合成输入 + 示意输出（`input/`、`output/`、`README.md`） |
| `evidence/selftest.txt` | 自测输出与包审计摘要 |

## 运行（平台测试时）

入口 `SKILL.md` 会被加载到 `/app/submission/SKILL.md`；运行时输入 `/input/case.json` + `task.md`，工作目录 `/app/work`，结果 `/app/output`。

```bash
# 0. 定向 + 骨架
python3 scripts/discover.py
python3 scripts/scaffold.py

# 1. 按 case 填 /app/work/figure-plan.json、/app/work/style-lock.json
python3 scripts/style_lock.py validate --config work/style-lock.json
python3 scripts/style_lock.py seal    --config work/style-lock.json --out work/style-lock.json

# 2. 生成提示（包含负向提示、manifest、映射表）
python3 scripts/make_prompts.py --plan work/figure-plan.json \
  --style work/style-lock.json --out work/prompts \
  --manifest work/prompts/prompt_manifest.json --asset-map work/asset-map.csv

# 3. 调运行时生图/编辑工具，按 prompt 生成真实图稿（SVG + PNG），记录 generation_log.json

# 4. 一致性与科学保留检查
python3 scripts/figure_qc.py --plan work/figure-plan.json \
  --style work/style-lock.json --prompts-manifest work/prompts/prompt_manifest.json \
  --out work/qc/figure_qc.json

# 5. 交付
python3 scripts/contract_check.py
python3 scripts/delivery_check.py --output /app/output --case /input/case.json \
  --plan work/figure-plan.json --style work/style-lock.json --asset-map work/asset-map.csv
```

脚本只用 Python 标准库，不联网，不调用图像模型；**生图由 Agent 使用运行时工具完成**，脚本负责把“素材、样式、内容、追溯”变成可检查的契约。

## 本地示例与自测

```bash
python3 scripts/run_example.py      # 重新生成 examples/output 下的示意产物
python3 scripts/selftest.py --report evidence/selftest.txt
```

当前验证结果（合成示例，不是平台分数）：

- 样式锁 validate/seal：通过；篡改配色后 validate 报 `lock_sha256 mismatch`。
- `make_prompts.py`：3 张图 prompt + manifest，`VERDICT: ready`；两次运行 prompt 哈希完全一致（确定性）。
- `figure_qc.py`：演示 SVG → `consistent`（3/3）；故意改坏的 SVG → `needs_fix`，抓到 **6 类**问题（标签缺失、锁外颜色、锁外字体、渐变、阴影、素材实例数不符）。
- `style_lock.py diff`：改配色/字体/线宽 → `drift`（3 处 break）；仅新增 recipe → `extension_only`。
- `delivery_check.py`：合成交付物 `pass`；含 PNG 的假包被拒（`BAD_EXTENSION`）。
- `selftest.py`：**14/14 PASS**；包审计通过（见 `evidence/selftest.txt`）。

示例没有调用真实生图模型；演示 SVG 只在临时目录生成、不入包。`examples/output/result.example.json` 的 `status: ok` 仅为字段示意。

## 基础 Agent vs 本 Skill（对照口径）

> 这是**设计对照**，不是平台评测分数；真实对照由平台固定案例生成。

| 典型失败 | 基础 Agent 的表现 | 本 Skill 的约束 | 怎么验 |
|---|---|---|---|
| 同对象不同画法 | 每图重新描述对象，素材只“参考” | 冻结 asset id + recipe；提示写死；SVG 标 `data-asset-id`/`data-recipe` | `figure_qc.py` 核对实例数/recipe |
| 配色字体漂移 | 每次生成带回近似新颜色/新字体 | style lock 角色化精确值 + 所有提示同一锁；QC 扫 SVG | validate + prompt 锁哈希 + QC |
| 科学内容被改写 | 标签翻译/缩写、数字变化、少一个对象 | content inventory + prompt 不变量 + QC 标签/计数 | `content_sha256`、QC、目检 |
| 新增图另起风格 | 重新设计配色/图标 | 复用旧锁与旧映射；diff 只许 `extension_only` | `style_lock.py diff`、change_log |
| 只有“看起来像” | 无配置、无检查、无溯源 | 图稿 + 锁 + 映射 + prompt manifest + QC 报告 + result.json | `contract_check` + `delivery_check` |
| 失败被隐瞒 | 模型没产出却写 ok | 明确 fail/warn/manual；缺图 `partial`；no fake images | QC verdict、`uncertainty` |

## 确定性

- `make_prompts.py` 的输出（prompt 文本、manifest、asset-map CSV）只依赖输入 JSON；相同输入字节 → 相同输出（prompt 不含时间戳，哈希稳定）。
- `style_lock.py seal` 的哈希对 JSON 对象规范化后计算；除 `lock_sha256` 外任意字段变化都会改变哈希并让 validate 失败。
- `figure_qc.py` 的结果只依赖图稿/计划/锁/提示 manifest；给定相同 SVG 文本，结果一致。
- 示例运行在临时目录生成 SVG，脚本输出报告不含时间戳与临时绝对路径（见 `examples/output/`）。

## 限制（与 SKILL.md §8 一致）

- 不判断科学意义/实验设计；只核对清单中的可观察属性；清单抄错时 QC 抓不到。
- 脚本不调用生图模型、不保证模型遵守 prompt；栅格图只能人工目检，机器标 `manual`。
- 样式提取依赖案例显式说明/参考图阅读；精确字体需运行环境可用；建议优先案例文本规则。
- 只用标准库：不能做 SVG→PNG/PDF 渲染、不能 OCR；PNG 预览依赖运行时工具，缺失时如实写入 `uncertainty`。
- case 字段命名可能变化；`discover.py`/`case-map.json` 记录映射，不臆测。
- Skill 提交包只能是文本，因此示例不包含真实图片；流程中的图稿由平台测试时真实生成。

## GitHub

作品链接：`PENDING`（`GITHUB_URL.txt` 第一行同）。由 lead 完成提交后统一填写；不要在包内写入账号/令牌/API Key。
