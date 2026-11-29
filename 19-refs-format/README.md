# buct-20261126-19 · 参考文献｜格式统一与查重

> 玻尔校园挑战赛·北京化工大学分站｜赛道：参考文献
> https://play.bohrium.com/challenge/buct-20261126-19

## 1. 交付物

交付一份自包含的参考文献整理报告：12 条合成 fixture（明确标注为非真实文献）去重合并为 9 条 GB/T 7714 数字顺序制著录，给出 2 组重复的合并依据（DOI 或题名完全一致）与 4 条缺失字段标注，并附 answer.json 结构化结果。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 输入为 12 条格式混乱的参考文献 | 构造 R1–R12 共 12 条合成 fixture，逐条保留原始混乱写法并声明非真实文献 | checks.json → fixture_12 |
| 统一为 GB/T 7714 数字顺序制 | 按“作者. 题名[文献类型]. 刊名, 年, 卷(期): 页码. DOI.”重排，按首次出现顺序编号 N1–N9 | checks.json → type_and_year |
| 合并重复条目 | R1/R5/R9 以 DOI 与题名完全一致合并为 N1；R3/R11 以 DOI 与题名完全一致合并为 N3；12−3=9 | checks.json → normalized_9；synthetic_and_dedup |
| 标出缺卷期/页码/DOI 的条目 | N2 缺 DOI；N4 缺卷、期、DOI；N5 缺页码、DOI；N9 缺 DOI，共 4 条 7 处，只标注不补写 | checks.json → missing_marks |
| answer.json 提供结构化结果 | 包含 fixture、normalized、duplicates、missing、summary 五个顶层键 | checks.json → answer_json_keys |
| 明确标注 fixture 为合成数据，不得冒充真实文献 | 报告首段与 fixture 章节双重声明 DOI 为 10.5555 示例前缀、作者题名刊名均为虚构 | checks.json → synthetic_and_dedup |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `fixture_12` | PASS | 12 matches (expected 12) |
| 2 | `normalized_9` | PASS | 9 matches (expected 9) |
| 3 | `type_and_year` | PASS | 9 matches (expected 9) |
| 4 | `synthetic_and_dedup` | PASS | 4/4 required items present |
| 5 | `missing_marks` | PASS | 7 matches (expected 7) |
| 6 | `answer_json_keys` | PASS | 5/5 keys present |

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
skills/reference-normalization.md  Skill 说明
```

## 6. 限制

- fixture 为合成数据，DOI 统一使用 10.5555 示例前缀，作者、题名、卷期页码均为虚构，刊名仅作格式占位，不代表任何真实文献。
- 判重仅采用 DOI 完全相同或题名完全相同两种硬判据；题名近似、翻译差异、拼写变体不在自动判重范围内。
- 缺失字段只按 fixture 原文判断，未联网补全，也未用外部数据库核对。
