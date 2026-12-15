# SUBMISSION

## 好任务

题目：多步骤数据分析 Agent。

把原始表推进到可交回的报告：导入、审计、清洗、描述统计、检验、出图、报告、QC 八步；每步落盘，支持断点续跑。

为什么值得做：过程可复核、失败可定位、重跑字节一致（无时间戳，run_id 为内容哈希）。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出 8 步计划；scripts/analyze.py + common.py + stats_core.py + svg_charts.py 实现可续跑流水线，selftest.py 覆盖正常与坏输入。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

examples/ 的 demo-case 与 bad-case 均运行；--resume 从失败步继续。限制：默认计划针对表格数据。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
