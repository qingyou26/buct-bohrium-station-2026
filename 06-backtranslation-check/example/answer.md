# 术语表驱动的段落回译检查：NLP 摘要（自建 fixture）

> 赛题 `buct-20261126-06`｜文献翻译：术语表驱动的段落回译检查
> 题面给定术语表：attention = 注意力，token = 词元，benchmark = 基准。
> **数据声明**：§1 的英文摘要是**自建 fixture**（合成文本，非真实论文，非真实实验数据），仅用于演示「先译中、再回译、比差异」的流程；其中 92.4 F1、71%、0.3 F1 等数值均为 fixture 设定值，不代表任何已发表结果。

## 1. Fixture 原文（EN，自建）

**F1** We evaluate a compact Transformer for Chinese word-segmentation tagging. The model uses 4 attention heads over token embeddings of dimension 128, and each token is projected into a 128-dimensional space; attention is computed with scaled dot products. We benchmark the model on 3 public benchmarks and obtain 92.4 F1, 1.8 points above the strongest baseline. Attention maps show that the model concentrates on the preceding token in 71% of cases. Under the benchmark protocol, results vary by 0.3 F1 across 5 random seeds.

## 2. 术语表（题面给定，全文锁定）

| 英文 | 中文（唯一译名） | 在 fixture 中出现 | 锁定判据 |
|---|---|---|---|
| attention | 注意力 | 3 次（attention heads / attention is computed / Attention maps） | 3 处均译「注意力」；可作定语（注意力头、注意力图），但不更换词根 |
| token | 词元 | 3 次（token embeddings / each token / preceding token） | 3 处均译「词元」；「词元嵌入」「前一个词元」保持词根 |
| benchmark | 基准 | 3 次（benchmark the model / 3 public benchmarks / benchmark protocol） | 3 处均译「基准」；「公开基准」「基准协议」保持词根 |

机器判据：`glossary_terms` 核对 3 个译名与 3 个 fixture 数值是否在位；`term_lock` 拦截每个术语各 1 条同义改写（清单共 3 条，保存在 `data/task.json`，不写入本报告，避免错误写法进入交付文本）。

## 3. 首译（ZH，第一遍直译，保留待查问题）

我们评估一个用于中文分词标注的紧凑 Transformer。模型在 128 维词元嵌入上使用 4 个注意力头，每个词元被投影到 128 维空间，注意力按缩放点积计算。我们在 3 个公开基准上评测该模型，得到 92.4 F1，比最强基线提升 1.8 个点。注意力图显示，模型在 71% 的情况下集中于前一个词元。按基准协议，结果在 5 个随机种子间波动 0.3 F1。

## 4. 回译（EN，由首译逐句直译回英文）

**BT** We evaluate a compact Transformer for Chinese word segmentation tagging. The model uses 4 attention heads on 128-dimensional token embeddings, each token is projected into a 128-dimensional space, and attention is computed by scaled dot products. We benchmark the model on 3 public benchmarks and obtain 92.4 F1, improving by 1.8 points over the strongest baseline. The attention map shows that the model concentrates on the previous token in 71% of cases. Under the benchmark protocol, results fluctuate by 0.3 F1 among 5 random seeds.

## 5. 差异表（回译 vs 原文，4 条）

| 编号 | 原文（EN） | 首译（ZH） | 回译（EN） | 差异类型 | 语义影响 | 修正措施 |
|---|---|---|---|---|---|---|
| D1 | Attention maps show | 注意力图显示 | The attention map shows | 单复数丢失 | 原文是复数，指多张（逐层／逐头）注意力图；回译成单数，把「多图证据」缩成单张图 | 首译改为「各注意力图显示」 |
| D2 | 1.8 points above the strongest baseline | 比最强基线提升 1.8 个点 | improving by 1.8 points over the strongest baseline | 静态比较→动态改进 | above 只陈述相对位置；「提升 / improving」暗示改进过程或因果；「个点」也未标明是 F1 点 | 改为「比最强基线高 1.8 个 F1 点」 |
| D3 | results vary by 0.3 F1 across 5 random seeds | 结果在 5 个随机种子间波动 0.3 F1 | results fluctuate by 0.3 F1 among 5 random seeds | 统计含义漂移 | vary by 指跨种子的变化幅度；「波动」在统计语境常被读作标准差或方差；across→among 把集合关系变成两两比较 | 改为「在 5 个随机种子下 F1 相差 0.3」 |
| D4 | Chinese word-segmentation tagging | 中文分词标注 | Chinese word segmentation tagging | 复合定语关系丢失 | 原文是「分词任务的标注」（tagging for word segmentation）；中文并列结构可读成「分词」与「标注」两项任务，回译同样歧义，任务范围被扩大 | 改为「用于中文分词任务的标注」 |

## 6. 修正后译文（终稿）

我们评估一个紧凑 Transformer，用于中文分词任务的标注。模型在 128 维词元嵌入上使用 4 个注意力头，每个词元被投影到 128 维空间，注意力按缩放点积计算。我们在 3 个公开基准上评测该模型，得到 92.4 F1，比最强基线高 1.8 个 F1 点。各注意力图显示，模型在 71% 的情况下集中于前一个词元。按基准协议，在 5 个随机种子下 F1 相差 0.3。

## 7. 终稿回译校验

**BT2** We evaluate a compact Transformer for tagging on the Chinese word segmentation task. The model uses 4 attention heads over 128-dimensional token embeddings, each token is projected into a 128-dimensional space, and attention is computed with scaled dot products. We benchmark the model on 3 public benchmarks and obtain 92.4 F1, 1.8 F1 points above the strongest baseline. The attention maps show that the model concentrates on the preceding token in 71% of cases. Under the benchmark protocol, F1 differs by 0.3 across 5 random seeds.

校验结论：D1–D4 在终稿回译中均已消失——maps 为复数、1.8 F1 points above 为静态比较、differs by 0.3 为幅度、分词任务关系明确；终稿未新增 fixture 之外的数值或结论。

## 8. 机器检查（3 项）

| # | 检查项 | 判据 | 结果 |
|---|---|---|---|
| 1 | `glossary_terms` | 3 个术语译名 + 3 个 fixture 数值（92.4 F1、71%、0.3 F1）在位 | 6/6 通过 |
| 2 | `term_lock` | 每个术语各 1 条同义改写，共 3 条，均未出现 | 0 命中 |
| 3 | `diff_rows` | 差异表按 D1–D4 行编号，行数 ≥3 | 4 行 |

## 9. 负向对照（3 组，各打掉不同检查）

| 对照 | 人为破坏 | 应失败检查 | 结果 |
|---|---|---|---|
| NC1 | 把「注意力」整体替换为近义名词 | `glossary_terms` | 检出 |
| NC2 | 把一处「词元」替换为同义写法 | `term_lock` | 检出 |
| NC3 | 删去差异表 D4 行（差异未被列出） | `diff_rows` | 检出 |

三组对照分别命中三项检查，说明检查不是空转；其中 NC3 正对应「回译差异未被列出」这一失效模式。
