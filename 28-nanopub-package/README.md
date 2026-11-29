# buct-20261126-28 · 纳米出版物｜声明式结果打包

> 玻尔校园挑战赛·北京化工大学分站｜赛道：纳米出版物
> https://play.bohrium.com/challenge/buct-20261126-28

## 1. 交付物

交付物是一份声明式纳米出版物：1 条单句可证伪主张（PDA 改性使 PES 纳滤膜 BSA 截留率 92.1%→98.6%、通量 45.2→38.7 L·m⁻²·h⁻¹·bar⁻¹），4 条证据分别指向表 1/表 3 的具体数据行、图 1/图 2 编号、Welch t/ANOVA/配对 t 的统计量与统计口径，method 段给出制膜、PDA 浸涂、过滤、表征、统计五类可复现参数，confidence 按显式判据定为 medium。题面未给实验结果，故使用明确标注为「示例输入（fixture，合成实验数据）」的 fixture，其数据表、统计量与两张图均可由随包 generate_fixture.py 复算重建。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 把实验结果打包成 claim、evidence、method、confidence 四要素 | answer.md 第 2 节按 2.1 Claim / 2.2 Evidence / 2.3 Method / 2.4 Confidence 四节成文；answer.json 同时给出 claim、evidence、method、confidence、limitations 五个顶层键 | checks.json → json_keys |
| 每条主张对应可核查证据（含图表与统计） | 主张 C1 拆成截留率、通量、机制、稳定性四个子句，分别由 E1–E4 支撑；每条证据在同一行内给出数据行、图/表编号、统计量（t/df/p 或 F/df1/df2）与来源文件列 | checks.json → evidence_provenance |
| 证据条数不少于 3 条 | Evidence 段含 E1–E4 共 4 条独立编号证据，少于 3 条或编号重复都会使计数检查失败 | checks.json → evidence_count |
| 结论强度（confidence）取 high/medium/low 并给出判据 | 结论强度写作 medium，并给出升级到 high、降级到 low 的显式条件；非法枚举（如 very high）会被正则拦下 | checks.json → confidence_enum |
| 数字与 fixture 数据一致 | 正文 12 个关键数字（92.1、98.6、45.2、38.7、6.5、14.4、0.003、0.001、0.15、12.6、0.2、24）逐项来自 generate_fixture.py 的复算结果，任一被改写即失败 | checks.json → numbers_consistency |
| 主张是一句话、可证伪 | 主张行以「> **Claim（主张）**：」开头且行内只有一个句号（句末），行外另列可证伪条件（截留率差 <2 个百分点或 p>0.05 即推翻） | checks.json → single_claim |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `json_keys` | PASS | 5/5 keys present |
| 2 | `evidence_count` | PASS | 4 matches (expected 4) |
| 3 | `evidence_provenance` | PASS | 4/4 patterns matched |
| 4 | `confidence_enum` | PASS | 1/1 patterns matched |
| 5 | `numbers_consistency` | PASS | 12/12 numbers present |
| 6 | `single_claim` | PASS | 1 matches (expected 1) |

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
skills/nanopublication-packing.md  Skill 说明
```

## 6. 限制

- 题面未提供实验数据，全部数值为显式标注的合成 fixture（示例输入，fixture，合成实验数据），不能作为真实材料结论。
- fixture 的重复值人工设定（固定 seed 仅作版本标记，非随机抽样）；统计量由 generate_fixture.py 从重复行复算，可重建但不可外推。
- 证据链只覆盖 1 g/L BSA、0.2 MPa、25 ℃、pH 7.4 的单一批次平板膜；n=3 且稳定性仅 24 h，故 confidence 只给 medium。
- 机器检查验证的是打包格式与数字一致性，不验证物理机理；XPS/接触角只作为 PDA 沉积的旁证。
