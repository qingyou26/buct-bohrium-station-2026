# SUBMISSION

## 好任务

题目：科研数据可视化。

从数据表到可溯源图件：按数据结构选图型、诚实编码（坐标轴、单位、误差线、图注）、导出 PNG(300dpi)+PDF 与绘图代码，并回算图上数值与源数据一致。

为什么值得做：图不是装饰，而是对数据的断言；每个视觉元素都能回到源列。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出图型决策与编码规则；scripts/plot.py 读 case.json 选择图型、用 matplotlib 导出图与代码并写 result.json。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

examples/ 合成数据（box）跑通，生成 figure.png/pdf、plot_code.py、result.json。限制：不做假设检验；特殊图形需 case 给 encoding。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
