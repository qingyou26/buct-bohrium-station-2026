# 结果回溯写作 · Skill

从结果表/指标文件/运行日志出发，先建**证据索引**（每个数字都有出处），再写或检查引言/相关工作：每个数字带 claim 标记，每个缺口至少两篇文献支撑，每个贡献能被证据索引兑现。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 运行契约、6 步流程、四道闸门、异常表 |
| `scripts/extract_evidence.py` | 扫描结果文件，生成 claim→value→source 的证据索引 |
| `scripts/build_skeleton.py` | 按证据索引生成章节骨架，每个数字挂 claim 标记 |
| `scripts/check_writing.py` | 四闸门检查：立得住 / 分得清 / 说得实 / 对得上 |
| `resources/` | claim 台账 schema、证据规则、写作清单、骨架模板 |
| `examples/` | 示例材料与输出（**示例，非评分案例**） |

## 怎么跑

```bash
python3 scripts/extract_evidence.py --input /app/work/materials --out /app/work/evidence_index.json
python3 scripts/build_skeleton.py --evidence /app/work/evidence_index.json --out /app/work/skeleton.md
python3 scripts/check_writing.py --draft /app/work/draft.md --ledger /app/work/ledger.json \
    --evidence /app/work/evidence_index.json --report /app/work/writing_report.json
```

## 规则清单（可被第三方直接复用）

| 编号 | 规则 | 违反时 |
|---|---|---|
| E1 | 草稿里每个数字必须带 `<!--K-xx-->`，且该 claim 的证据里出现同一个值 | `numbers_traced` 下降，进 `open_items` |
| E2 | 每个 `[@key]` 必须能解析到参考文献条目 | 进 `open_items`，标 `unresolved_citation` |
| E3 | 每个研究缺口至少 2 篇独立文献支撑 | 标 `weak_gap`，不删除 |
| E4 | 每个贡献至少连到一个实测值与一个图表 | `gaps_supported` 下降 |
| E5 | 背景段不得出现填充词与未溯源数字 | `filler_absent=false` |
| E6 | 无法核验的内容进 `open_items`，不删除、不猜测 | 报告可读性 |

## 四道闸门

`立得住`（claim 有证据）/ `分得清`（缺口有支撑且连到贡献）/ `说得实`（无未溯源数字、无填充）/ `对得上`（引用可解析）。
四项均可计算、可对比，适合做“基础 Agent vs 加载 Skill”的前后对照。

## 限制

- 索引质量取决于结果文件；缺表只会进 `open_items`，不会被补出来。
- 文献支撑只做结构核验（引用可解析），不判断那篇文献是否真的支持该缺口。
- 中英文草稿都支持，混排时按章节各自处理。
