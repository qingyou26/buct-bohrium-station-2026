# buct-20261126-30 · 纳米出版物｜多来源合并与去重

> 玻尔校园挑战赛·北京化工大学分站｜赛道：纳米出版物
> https://play.bohrium.com/challenge/buct-20261126-30

## 1. 交付物

交付物是一份多来源合并纳米出版物：三份同结论来源（S1 98.6±1.3%、S2 98.4±1.0%、S3 98.5±1.1%）全部标注为构造 fixture 并给出构造编号；先按「压力+温度+pH+过滤模式」分层，同层 S1/S3 按有效重复数 n 加权得 98.54%，报 98.5%（n=8，95% CI 97.5–99.6%）；S2 因 0.3 MPa、pH 7.4、死端不纳入点估计，仅作方向一致性证据。差异原因、措辞归一（删去无检验支撑的「显著/优于/稳定」）与来源追溯均逐条落地，结论强度按判据定为 medium。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 把三份来源的同一结论合并成一条纳米出版物 | 第 5 节给出唯一一条合并 claim（1 句），配 E1–E4 证据、method 与 confidence；answer.json 同步结构化 | checks.json → single_claim、json_keys |
| 标注来源 | 第 1 节来源表逐行标注 S1/S2/S3 的「构造 fixture」性质与构造编号 FX-2024-01/02/03 | checks.json → sources_three |
| 处理数值差异 | 第 2 节 3 行数值差异表，逐行给条件差异与归因；第 3 节给选值规则与一致性判断 | checks.json → diff_rows |
| 处理措辞差异 | 第 4 节措辞归一表，删去无检验支撑的「显著/优于/稳定」，合并主张只用中性陈述 | answer_md §4 |
| 选值规则（取哪个值/区间/加权） | 条件分层 → 同层 n 加权均值 98.54% → 报 98.5%、95% CI 97.5–99.6%；S2 排除规则写死 | checks.json → selection_rule |
| 结论强度枚举合法 | confidence 写作 medium，并给出升级到 high、降级到 low 的显式判据 | checks.json → confidence_enum |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `sources_three` | PASS | 4/4 patterns matched |
| 2 | `single_claim` | PASS | 1 matches (expected 1) |
| 3 | `diff_rows` | PASS | 3 matches (expected 3) |
| 4 | `selection_rule` | PASS | 5/5 patterns matched |
| 5 | `confidence_enum` | PASS | 1/1 patterns matched |
| 6 | `json_keys` | PASS | 5/5 keys present |

负向对照 3/3 被捕获（详见 `execution/results/checks.json`）。

## 4. 运行方式

```bash
python3 src/reproduce.py
```

仅 Python 标准库，无网络。输出写入 `execution/results/`，stdout 逐字保存在 `execution/run.log`。

## 5. 目录

```
arm_manifest.json          清单（ARM v1.1）
src/reproduce.py           检查脚本
data/answer.md             交付物
data/task.json             检查项与负向对照定义
execution/run.log          运行 stdout
execution/results/         交付物副本与检查报告
characterization.json      量化对比、适用范围、失效模式
trace/trace.jsonl          ARM 轨迹
skills/multi-source-merge.md  Skill 说明
```

## 6. 限制

- 三份来源均为自建 fixture（示例输入，构造数据），不是真实报告；来源编号 FX-2024-01/02/03 为构造编号。
- 来源只有 mean±SD 与 n，没有原始重复值，合并 SD 按组内方差近似，无法做来源内分布检验。
- 条件层 A 只有 2 份来源、总 n=8，S3 的 MXene 负载量与 S1 不完全相同，属配方容差内合并。
- 未做压力/温度/pH 的定量校正，S2 的排除是保守做法；有校正模型时可纳入敏感性分析。
- 机器检查验证的是来源标注、单条 claim、差异表行数、选值规则与枚举合法性，不验证数值背后的物理机理。
