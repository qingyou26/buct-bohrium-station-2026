# SUBMISSION

## 好任务

题目：科研绘图 · 规范导出与文件检查。

按技术要求（格式、物理尺寸、dpi、颜色模式、压缩、线宽、文件大小）把给定 matplotlib 图稿导出为 TIFF/PDF/EPS，并对真实生成的文件逐项测量，写 preflight.json（required/measured/pass + all_pass）。

为什么值得做：导出不是“看起来没问题”，而是对实际文件的测量；不可测的项写 null 而不是猜。

不处理的情况：与本题无关的前置/下游任务（见 SKILL.md 的适用边界）。

## 好作品

SKILL.md 给出导出与测量流程；scripts/export_artwork.py 实现平台入口 export_artwork.py <要求.json> <作图脚本.py> <输出目录>，加载 make_figure()、导出、重读文件并写 preflight.json。

主要输入为 `/input/case.json` 与 `task.md`，所有材料路径以 case.json 为准；输出写入 `/app/output/result.json`，并附可复核的中间产物。完整步骤、判断规则、异常处理与最小示例见 `SKILL.md` 与 `README.md`。

## 好效果

用 examples/ 的合成 requirements 与 figure_script 跑通：TIFF 导出 300 dpi RGB，10/10 检查通过。限制：EPS/PDF 字体只做结构检查；线宽无法恢复时 measured 为 null。

以上验证均来自本包 `examples/` 的合成样例或 `scripts/selftest.py` 的实际运行，没有使用任何未做过的检查或基准分数。
