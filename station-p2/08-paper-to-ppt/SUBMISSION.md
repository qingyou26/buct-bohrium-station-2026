# SUBMISSION

## 好任务

题目：论文转学术 PPT。

把论文转成主线成立、页序可讲、可编辑的学术 PPT：一页一个主张、图表/表号与原文定位对应、讲稿备注、按模板生成并检查版面与数值一致性。

为什么值得做：不是把摘要搬进文本框，而是结构重写 + 证据可回查。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出页级主张与证据映射流程；scripts/build_deck.py 从 plan 生成可编辑 pptx，check_evidence.py 核对数字/图号，check_layout.py 检查溢出与字号。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

examples/ 的小 plan 能生成 deck 与 result.json。限制：渲染 PDF/PNG 需运行时渲染器；不做 OCR。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
