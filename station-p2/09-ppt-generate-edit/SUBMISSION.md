# SUBMISSION

## 好任务

题目：学术 PPT 生成与编辑。

按论文与模板生成可打开、可编辑的演示稿，并支持定向编辑单页而不破坏母版与其他页；每页含主张、要点、图表与讲稿备注。

为什么值得做：生成和编辑是同一套操作：以 slide plan 为单一真源。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出计划/生成/编辑流程；scripts/build_deck.py 读 case.json 生成计划并用 python-pptx 从模板真实版式创建页面、写备注、记录编辑。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

examples/ 合成论文生成两页+结果 json。限制：需要 python-pptx；动画不处理。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
