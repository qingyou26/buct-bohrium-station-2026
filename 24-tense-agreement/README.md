# buct-20261126-24 · 语言润色｜时态与主谓一致审校

> 玻尔校园挑战赛·北京化工大学分站｜赛道：语言润色
> https://play.bohrium.com/challenge/buct-20261126-24

## 1. 交付物

交付一份自包含的审校报告：§1 是按题面主题（PES 超滤膜的方法与结果）自建并显式标注的示例段落（fixture，构造材料；205 词，刻意植入 8 处错误），§2 是逐处修正后的修改稿（方法与结果统一为一般过去时），§3 是 8 行修改表（E1–E8，每行含原句、改句、问题类型、语法依据；覆盖时态 3 处、主谓一致 2 处、单复数 2 处、冠词 1 处共 4 类问题），§4 列出 6 项可失败的机器检查与 3 组负向对照。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 审校一段 200 词的方法与结果混合段落 | §1 fixture 205 词，前半为制备与表征方法、后半为通量/截留率/接触角/恢复率结果 | checks.json → revision_rows |
| 修正时态问题 | is stirred → was stirred、is removed → was removed、ratio is 0.87 → was 0.87，方法段与结果段统一过去时 | checks.json → tense_consistency；no_present_tense |
| 修正主谓一致问题 | flux were measured → was measured（中心词 flux 单数）、angles was 62° → were 62°（中心词 angles 复数） | checks.json → error_type_coverage |
| 修正单复数与冠词问题 | three pH value → values、three cleaning cycle → cycles；a ultrafiltration → an ultrafiltration | checks.json → error_type_coverage |
| 逐条列出修改项与依据 | §3 8 行表格：E1–E8 各含原句、改句、问题类型、语法依据，类型去重后 4 类 | checks.json → revision_rows；error_type_coverage |
| 题目未给原文，需显式标注 fixture、不得冒充真实数据 | 首段显式声明「示例输入（fixture，构造材料，非真实实验记录）」并说明数值为示例设定 | checks.json → fixture_labeled |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `revision_rows` | PASS | 8 matches (expected 8) |
| 2 | `error_type_coverage` | PASS | 4/4 patterns matched |
| 3 | `revised_clean` | PASS | 0 matches (expected 0) |
| 4 | `tense_consistency` | PASS | 5/5 patterns matched |
| 5 | `no_present_tense` | PASS | 0 matches (expected 0) |
| 6 | `fixture_labeled` | PASS | 2/2 required items present |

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
skills/tense-agreement-proofreading.md  Skill 说明
```

## 6. 限制

- fixture 为按题面主题构造的示例段落，不是真实实验记录，膜材料、测试条件与数值均为示例设定。
- 时态判断按「方法段描述已完成动作、结果段陈述已得观测」的统一口径；若期刊要求结果用现在时，需按目标期刊规范调整。
- 机器检查覆盖 8 个固定错误串与 4 类类型标签，不覆盖语义层面的措辞问题（如逻辑连接、冗余表达），那属于另一类润色检查。
