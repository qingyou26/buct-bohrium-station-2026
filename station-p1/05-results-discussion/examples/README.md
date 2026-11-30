# examples —— 示例，非评分案例

本目录全部内容为**演示用造数**，不对应任何真实论文、真实实验或平台的正式案例：

- `input/materials/results_table.csv`：12 行酶活造数，编号 D1–D12 是编的。
- `input/materials/run_log.txt`：编的运行日志（版本号、seed 都是示意）。
- `input/materials/notes.md`：编的实验笔记，已写明"造数"。
- `input/case.json`：示例案例描述，`case_id = demo-rd-001`。

真实案例由平台在运行时提供到 `/input/`。不要把这里的内容当成答案，也不要把它当成"Skill 在某个 benchmark 上得分"的证据。

## 怎么用

```bash
python3 scripts/run_example.py          # 一键跑通：建索引 → 审计草稿 → 审计修稿 → 断言
```

单独跑：

```bash
python3 scripts/build_evidence_index.py --materials examples/input/materials \
        --out examples/work/evidence_index.json

python3 scripts/claim_audit.py --draft examples/work/draft.json \
        --index examples/work/evidence_index.json --out examples/output/audit_report.json

python3 scripts/claim_audit.py --draft examples/work/draft_fixed.json \
        --index examples/work/evidence_index.json --out examples/output/audit_report_fixed.json
```

## 两个草稿的差别（同一份材料）

| | `work/draft.json` | `work/draft_fixed.json` |
|---|---|---|
| 结论证据 | 5 条 claim，4 条有 evidence | 5/5 |
| 越界结论 | C3 声称 `causal`，证据只有 `controlled_comparison` | 无 |
| 强度词 | "证明 / 导致 / 通路 / 显著" | 改成"高于…""与…相符""不能排除" |
| 数字 | 出现材料里没有的 `37.2` | 删除；换算值 `55.0` 在 `derived_numbers` 里声明 formula |
| 限制段 | "存在一定局限性，未来工作将进一步开展" | "当底物浓度超出本实验所用范围，或温度不在所测的两个温度点时…" |
| 审计 | FAIL，7 个阻塞 | PASS，0 阻塞 / 1 提示（换算值已声明） |

## 文件

| 文件 | 来源 |
|---|---|
| `work/evidence_index.json` | `build_evidence_index.py` 的真实输出（3 份材料 / 116 个数字 / 1 个表标题） |
| `output/audit_report.json` | `claim_audit.py` 对草稿的真实输出 |
| `output/audit_report_fixed.json` | `claim_audit.py` 对修稿的真实输出 |
| `output/result.sample.json` | 最终 `result.json` 的字段形状示意（段落文本与造数材料一致） |

报告是脚本产出的真实文件，不是手写的示意；唯一手工声明的是 `result.sample.json` 里的 `_example_notice` 与本说明。
