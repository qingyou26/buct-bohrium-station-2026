# Changelog

## 1.0.0 — 2026-12-14

初版，面向 P2 第 5 题 `challenge-c6011c12`（G01 系列图的素材与风格统一）。

### Added

- `SKILL.md`（9 个部分）与 `README.md`、`SUBMISSION.md`。
- 样式锁机制：`resources/style-config.schema.json`、`style-config.template.json`，`scripts/style_lock.py` 支持 validate / seal / diff / text。
- 计划与映射机制：`resources/figure-plan.schema.json`、`object-asset-mapping.md`、`object-asset-mapping.template.csv`。
- 提示编译：`resources/prompt-templates.json`（figure_restyle / figure_replace / figure_new / asset_sheet）与 `scripts/make_prompts.py`，输出 prompt、negative、`prompt_manifest.json`、asset-map CSV 与 pending 素材的 asset-sheet 提示。
- 检查：`scripts/figure_qc.py`（SVG 词汇/结构检查 + prompt 追溯 + 栅格 manual 标记）与 `resources/self-check.md` 人工清单。
- 交付：`scripts/delivery_check.py`（提交包合规 + 运行交付）、`scripts/contract_check.py`、`scripts/scaffold.py`、`scripts/discover.py`。
- 合成示例 `examples/`（**示例，非评分案例**）与 `scripts/run_example.py`。
- 自测 `scripts/selftest.py` 与运行证据 `evidence/selftest.txt`（14/14 PASS）。

### Verified

- 合成示例上：样式锁 validate/seal、提示生成（确定性）、QC 好坏对比、样式 diff、交付检查、包审计、坏输入拒绝。
- 未调用真实生图模型；演示 SVG 只在临时目录生成，不进入提交包。
- 已知限制见 `SKILL.md` §8 与 `SUBMISSION.md`「好效果」。

### Notes

- `GITHUB_URL.txt` 第一行为 `PENDING`，由 lead 统一提交后填写。
