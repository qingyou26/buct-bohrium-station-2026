# 对象 → 素材映射表（Object → asset → recipe）

这是系列图“同对象同画法”的单一登记处。样式锁（`style-config`）只冻结“画法词汇表”；**哪个科学对象用哪张已批准素材、哪条 recipe** 记录在这里，并随每次新增/替换图稿一起复用。

## 字段

| 字段 | 含义 |
|---|---|
| `asset_id` | 稳定编号（如 `A01`）。生成提示、SVG 的 `data-asset-id`、交付的映射表都用它。 |
| `object` | 科学对象类，如 `gold_nanoparticle`；一个对象类只映射一张主素材。 |
| `recipe` | 样式锁 `render_recipes` 里的画法编号，如 `sphere_flat`。 |
| `status` | `approved` 可用；`pending` 还需生成/确认；`rejected` 不可用，必须从计划中移除。 |
| `total_uses` | 本系列所有图里该素材出现的总次数（由计划自动汇总）。 |
| `reuse_required` | 案例要求的最少使用次数（如有）；`make_prompts.py` 会核对。 |
| `source` | 真实素材路径、case 定位符或“由案例文字描述提供”。 |
| `description` | 客观描述；用于生成缺失素材、也用于人工核对。 |

示例（与 `examples/` 对应，**示例，非评分案例**）：

| asset_id | object | recipe | status | total_uses |
|---|---|---|---|---|
| A01 | gold_nanoparticle | sphere_flat | approved | 7 |
| A02 | lipid_bilayer | bilayer_flat | approved | 3 |
| A03 | cell | cell_round | approved | 3 |

## 规则

1. **一个对象类 → 一个规范素材 + 一条 recipe**。除非案例明确要求多种形态，否则同一对象在不同图里使用不同素材/recipe 会被 `make_prompts.py` 判为错误（`allow_multiple_assets_per_object` 只用于案例确实要求变体的情形，并要在 `change_log` 说明）。
2. **数量必须来自内容清单**。每张图的 `content.objects[]` 写明对象类和次数；`total_uses` 由这些次数求和得出。案例给出的“使用 N 次/至少 N 次”写入 `reuse_required` 并核验。
3. **status 只在核对后改**。拿到给定素材先登记为 `pending`，核对文件/版本/是否与案例要求一致后再改 `approved`。缺少的素材先按 `asset_sheet` 模板生成一张、检查、批准，再加入图稿。
4. **不静默替换**。素材更新必须保留旧 `asset_id` 的变更记录，或分配新 id 并说明原因；不能在同一系列里悄悄换掉某对象的外观。
5. **新增对象优先复用已有 recipe**。只有现有 recipe 无法表达时才新增 recipe；新增 recipe 在样式锁里是 `extension`，原有 recipe/配色/字体/线宽不允许顺手改。改完要重新 `seal`，用 `style_lock.py diff` 确认没有 `break`。
6. **SVG 标注约定**：图稿中每个复用对象的组写
   `data-asset-id="A01" data-recipe="sphere_flat"`。
   `figure_qc.py` 据此核对次数、recipe 一致性和是否有未登记素材。栅格图无法机检，按 `self-check.md` 目检。
7. **CSV 是导出视图，计划 JSON 才是源**。`make_prompts.py --asset-map` 生成 CSV；修改映射请改计划后重新导出，避免两份表不一致。

## 最小操作

```bash
# 1) 在 figure-plan.json 里登记 assets + figures
# 2) 生成提示、导出 CSV 与 manifest
python3 scripts/make_prompts.py --plan work/figure-plan.json \
  --style work/style-lock.json --out work/prompts \
  --manifest work/prompts/prompt_manifest.json \
  --asset-map work/asset-map.csv
# 3) 检查未知素材、未映射对象、reuse_required 是否达标
python3 scripts/style_lock.py diff --before work/style-lock.json --after work/style-lock.next.json
```
