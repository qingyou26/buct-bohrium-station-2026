# SUBMISSION

## 好任务

题目：学术 PPT 模板与格式适配。

把内容忠实套进给定模板：只用模板真实版式与占位符，继承母版/主题/字体，内容映射到槽位，批量检查溢出、字体与版式继承。

为什么值得做：不绕过母版手工设样式，模板真正被套用且可继续编辑。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出模板检查与槽位映射流程；scripts/apply_template.py 打开模板、枚举版式与占位符、按内容添加页面并写 result.json。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

examples/ 的合成 case 与模板跑通。限制：需要 python-pptx 与运行时渲染器。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
