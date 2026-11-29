# buct-20261126-09 · 方法撰写｜方法段压缩到 300 词

> 玻尔校园挑战赛·北京化工大学分站｜赛道：方法撰写
> https://play.bohrium.com/challenge/buct-20261126-09

## 1. 交付物

压缩后的方法段：278 个字符（含标点，不含空白），保留 23 项关键参数，未新增任何原文没有的条件。

正文见 [`execution/results/answer.md`](execution/results/answer.md)。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 压缩到 300 词以内 | 278 字符（含标点、不含空白），按最严格口径也不超限 | checks.json → total_length |
| 保留浓度参数 | 18 wt% PES、2 wt% PVP、1 g/L BSA、0.1 MPa | checks.json → key_parameters |
| 保留温度参数 | 60 ℃ 铸膜液、25 ℃ 凝固浴 | checks.json → key_parameters |
| 保留时长参数 | 12 h 搅拌、4 h 脱泡、24 h 浸泡 | checks.json → key_parameters |
| 保留仪器型号 | Zeiss Gemini 300、OCA 20、错流装置 | checks.json → key_parameters |
| 保留统计方法 | mean±SD、one-way ANOVA、Tukey、p<0.05、Origin 2023 | checks.json → key_parameters |
| 删除冗余修饰 | 6 条冗余词黑名单一律不出现 | checks.json → no_filler |

## 3. 机器检查

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `total_length` | PASS | 221 chars (allowed 200..300) |
| 2 | `key_parameters` | PASS | 23/23 required items present |
| 3 | `key_numbers` | PASS | 19/19 numbers present |
| 4 | `no_filler` | PASS | 6/6 forbidden items absent |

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
skills/methods-condensation.md  Skill 说明
```

## 6. 限制

- 字数按最严格的字符口径（含标点、不含空白）核算；按汉字或按空白分词只会更短。
- 参数台账来自原文，原文没有的条件不补写。
