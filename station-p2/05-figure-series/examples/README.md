# 示例（示例，非评分案例）

本目录是**合成的示例输入与示意输出**，用于让读者和脚本验证接口，不是官方测试案例，也不是任何真实论文/实验结果。所有文件都带“示例，非评分案例”标注。

## 输入（`input/`）

| 文件 | 作用 |
|---|---|
| `case.example.json` | 合成 case：3 张系列图（2 restyle + 1 new）、3 个对象、3 份给定素材、样式说明与 `output_contract`。素材用占位路径/文字描述表示；二进制素材未放入包内。 |
| `style-notes.example.txt` | 案例随附的样式要求（示例）。 |
| `style-config.example.json` | 从上述要求整理出的、已封存的样式锁（`lock_sha256` 由 `style_lock.py seal` 生成）。 |
| `figure-plan.example.json` | 归一化后的工作计划：assets + figures + 内容不变量 + 输出路径。真实运行时由 AI 从 `/input/case.json` 填写。 |
| `object-asset-map.source.example.csv` | 案例侧给出的对象/素材登记（示例）。 |

> 注意：`case.example.json` 中 `fig03` 的 cell 数量是 2；`figure-plan.example.json` 与之对齐（total_uses: A01=7, A02=3, A03=3）。这两份是手写合成输入，正式运行一律以真实 `/input/case.json` 为准。

## 示意输出（`output/`）

| 文件 | 生成方式 |
|---|---|
| `prompts/fig01.prompt.example.txt` 等 3 份 | `make_prompts.py` 用示例计划与样式锁生成；同一 style-lock 哈希、asset id、内容不变量和 negative prompt。 |
| `prompt_manifest.example.json` | 图稿提示 → 样式锁/内容清单的追溯表（含 prompt 哈希、content 哈希）。 |
| `asset-map.example.csv` | 计划导出的对象→素材映射（`total_uses` 已汇总）。 |
| `figure_qc.example.json` | 对**演示用合成 SVG** 的一致性与内容检查：`consistent`。 |
| `figure_qc.bad.example.json` | 对故意加入新颜色、换字体、渐变/阴影、删标签、少一个对象实例的 SVG 的检查：`needs_fix`，列出 6 类问题。 |
| `style-diff.example.json` | 改动配色/字体/线宽后的样式差异：`drift`，3 处 break。 |
| `delivery-report.example.txt` | 对临时目录中合成交付物的 `delivery_check` 输出：`pass`。 |
| `result.example.json` | `result.json` 的字段示意（含示例 `output_contract` 字段），不是实际提交结果。 |

**演示用 SVG 不在包内**：`run_example.py` 只在临时目录生成它们，用后删除；提交包保持纯文本。检查报告里的路径是示例计划中的 `/app/output/...` 或相对路径，不是包内文件。

## 复跑

```bash
python3 scripts/style_lock.py validate --config examples/input/style-config.example.json
python3 scripts/make_prompts.py --plan examples/input/figure-plan.example.json \
  --style examples/input/style-config.example.json --out examples/output/prompts \
  --suffix .example --manifest examples/output/prompt_manifest.example.json \
  --asset-map examples/output/asset-map.example.csv
python3 scripts/run_example.py        # 重新生成 examples/output 下的示意报告
python3 scripts/selftest.py           # 14 项成功/失败路径自测
```

## 适用范围提醒

- 这里的报告只证明脚本能在合成输入上正确接收/拒绝，不证明任何真实生图模型的输出质量，也不证明某个真实论文图的科学正确性。
- 所有示例 SVGs 都是简单几何形状的演示，不是科学插图；`status: ok` 只出现在 `result.example.json` 的**字段示意**里，不代表真实生成完成。
