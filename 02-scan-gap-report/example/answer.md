# 扫描件正文抽取与缺口报告

> **样张声明**：本报告处理的 `data/paper.pdf` 是为本题**构造的样张**，不是任何真实论文的扫描件：p1–p2 只有一张栅格图像（`/Subtype /Image` 的灰噪块），**没有任何文本层**；p3 是带文本层的数字页；三页统一带 1.4° 的页面倾斜（由内容流的 `cm` 记录）。`data/scan_manifest.json` 是随扫描作业下发的页面清单（输入的一部分，只给块标识，不给正文）；`data/ground_truth.json` 只在核对阶段使用，抽取阶段不读它。

## 1. 覆盖率总览

- 目标块：**8** 项（标题 1、摘要 1、5 个章节正文、参考文献 1）
- 找到：**4** 项（sec3、sec4、sec5、refs）
- 缺失：**4** 项（title、abstract、sec1、sec2）
- 覆盖率：**4/8 = 50.0%**；有文本层的页：1/3（p03）
- 缺在哪一页：p01 缺 2 项（title、abstract）；p02 缺 2 项（sec1、sec2）

## 2. 逐页明细

| 页 | 文本层 | span 数 | 噪声行 | 块数 | 应有块 | 找到 | 缺失 | 缺失块 |
|---|---|---|---|---|---|---|---|---|
| p01 | 无（图像层） | 0 | 0 | 0 | 2 | 0 | 2 | title、abstract |
| p02 | 无（图像层） | 0 | 0 | 0 | 2 | 0 | 2 | sec1、sec2 |
| p03 | 有 | 23 | 2 | 8 | 4 | 4 | 0 | — |

合计：应有 **8** 块，找到 **4** 块，缺失 **4** 块，覆盖率 **50.0%**。

## 3. 找到的块（逐字证据）

| # | 块 | 页 | 块号 | 首句/首条（PDF 文本层原文） |
|---|---|---|---|---|
| 1 | `sec3` | p03 | `p03-b002` | The selective layer controls both the flux and the rejection of the membrane. Solute transport i… |
| 2 | `sec4` | p03 | `p03-b004` | Concentration polarisation raises the solute concentration at the membrane surface above the bul… |
| 3 | `sec5` | p03 | `p03-b006` | Polydopamine deposition for 6 h gives the best compromise between permeability and selectivity f… |
| 4 | `refs` | p03 | `p03-b008` | 1. Chen Y., Wang L., Zhang H. Polydopamine-coated polyethersulfone membranes. J. Membr. Sci. Eng… |

上述 4 块均由文本层重建：先按基线归行、按字号与行距切块，再按章节号与 References 标题配对正文块；首句与 `data/ground_truth.json` 的记录逐字比对（`found_verbatim`）。

## 4. 缺失清单（缺口，不做猜测）

| # | 块 | 页 | 原因 | 恢复文本 |
|---|---|---|---|---|
| 1 | `title` | p01 | 该页为纯图像层、无文本层，提取器取不到任何 span | `null`（不猜） |
| 2 | `abstract` | p01 | 该页为纯图像层、无文本层，提取器取不到任何 span | `null`（不猜） |
| 3 | `sec1` | p02 | 该页为纯图像层、无文本层，提取器取不到任何 span | `null`（不猜） |
| 4 | `sec2` | p02 | 该页为纯图像层、无文本层，提取器取不到任何 span | `null`（不猜） |

## 5. 降级路径说明

**采用路径：`degraded_no_ocr_honest_gap_report`。** 本机没有可用的 OCR 引擎，探测结果如下（`shutil.which` 与 `importlib.util.find_spec` 的真实探测，不是声明）：

| 引擎/工具 | 类型 | 是否存在 |
|---|---|---|
| `tesseract` | binary | 否 |
| `ocrmypdf` | binary | 否 |
| `pdftotext` | binary | 否 |
| `pytesseract` | module | 否 |
| `easyocr` | module | 否 |
| `paddleocr` | module | 否 |
| `fitz` | module | 否 |

探测结论：0/7 可用，因此扫描页的像素无法转成文字。降级路径的执行顺序是「文本层提取 → 逐页统计 → 块分类 → 对照页面清单 → 缺口定位 → 只报缺口、不填文本」，缺失块的 `recovered_text` 一律为 `null`。

被否决的降级路径：

- `context_infilling`：会凭空补出正文，与题面「不得猜测」直接冲突
- `skip_image_pages`：把无文本层页当作空页跳过，会把缺口从报告里抹掉
- `fill_from_page_map`：页面清单只有块标识，没有正文；用它填文本等于伪造

升级路径（装上 OCR 后如何回到 8/8）：

1. 安装 tesseract-ocr 并带 chi_sim+eng 语言包
2. p1-p2 以 300 dpi 灰度重采样，按页面 CM 记录的 1.4° 反向去斜
3. OCR 后与 p3 文本层合并，重跑同一 parse() 管线，覆盖率应升到 8/8
4. OCR 结果仍需人工校对（页眉、页码、连字符断词）

## 6. 机器检查与负向对照

| # | 检查项 | 结果 | 观测 |
|---|---|---|---|
| 1 | `coverage_counts` | PASS | 8 目标 / 4 找到 / 4 缺失 / 覆盖率 50.0% |
| 2 | `missing_pages` | PASS | p01=2 p02=2 p03=0；缺失块页码 一致 |
| 3 | `found_verbatim` | PASS | 4/4 块逐字匹配 |
| 4 | `noise_filtered` | PASS | 2 条噪声剔除，0 条混入正文 |
| 5 | `degraded_route` | PASS | 路径 degraded_no_ocr_honest_gap_report；OCR 可用 0/7；缺失项残留猜测 0 |

负向对照 **3/3** 被对应检查捕获（每组打掉不同的检查项）：

| 对照 | 人为破坏 | 应打掉的检查 | 结果 |
|---|---|---|---|
| NC1 | 把覆盖率报告改成 8/8、100%（不存在的抽取结果），计数与逐块清单不再自洽 | `coverage_counts` | 已捕获 |
| NC2 | 把 sec2 的缺口从 p02 记到 p03（缺口总数不变，逐页分布错误） | `missing_pages` | 已捕获 |
| NC3 | 给无文本层的标题填上「推断」文本（猜测而非报告缺口） | `degraded_route` | 已捕获 |

## 7. 方法与局限

- 提取器只读 PDF 文本层的 `Tm`/`Tj`，**不解码图像、不跑 OCR、不读取字体程序**；图像页天然返回 0 个 span，这正是缺口判定的信号。
- 页面倾斜记录在内容流的首个 `cm` 上（实测 1.4°）；`Tm` 是未旋转的页内坐标，因此倾斜不影响取字，但若要把坐标映射回扫描像素位置，必须左乘该变换。
- 页眉/页码按「页边带 + 模式」剔除：正文若排进上下 45 pt 页边带，会被误判为噪声（已知失效模式）。
- 缺失页的页码来自随扫描下发的页面清单，不是从图像内容反推的；清单只给块标识，所以报告无法也不应给出缺失块的任何文字。

