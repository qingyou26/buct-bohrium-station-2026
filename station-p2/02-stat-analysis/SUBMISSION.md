# SUBMISSION

## 好任务

题目：统计分析与结果解读。

对带缺失/异常/重复的测量数据做描述统计、假设检验选择（正态性、方差齐性）、效应量与 95% CI、多重比较校正与克制解读。不处理实验设计与样本量估算。

为什么值得做：把“只报 p 值”变成“n + 前提 + 效应量 + 区间 + 限制”的可复核报告。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出检验决策与报告规范；scripts/analyze.py + statkit.py 端到端读 case.json，输出 result.json、report.md 与运行日志；selftest.py 跑两组合三组合合成样例。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

selftest 的两组/三组样例通过；假设不成立时改用秩检验并记录原因。限制：不含贝叶斯与混合模型。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
