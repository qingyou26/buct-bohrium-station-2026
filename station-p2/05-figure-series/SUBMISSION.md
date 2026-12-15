# SUBMISSION

## 好任务

题目：科研绘图 · 系列图的素材与风格统一。

用给定素材与参考样式，统一系列图中对象的画法、图标、配色与字体；新增/替换图稿时复用同一配置；检查风格一致且科学内容未篡改。

为什么值得做：把风格从“每次重画”变成可锁定、可检查的配置。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出风格锁定流程；scripts/style_lock.py 生成/校验风格配置，make_prompts.py 生成生图提示，figure_qc.py 检查同对象同画法/配色/字体，delivery_check.py 检查交付物。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

examples/ 用合成案例生成提示与 QC 报告；selftest.py 运行。限制：生图由运行时模型完成，脚本负责配置、提示与核验。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
