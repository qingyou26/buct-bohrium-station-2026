# 语言润色｜长句拆分与逻辑连接（buct-20261126-23）

> **输入说明（必读）**：赛题没有提供原始长句。§1 是本作品按题面建议主题（膜分离）自建的**示例输入（fixture，构造材料，非真实论文原文）**：该句由作者撰写，只用于演示「诊断从句 → 拆分 → 补逻辑连接词」的流程；句中的膜材料、工况与结论均为示例设定，**不是真实实验数据，也不对应任何已发表文献**，不得引用为事实。§2 是拆分稿，§3 逐处说明拆分位置、理由、连接词与逻辑关系；拆分只改变句子边界与连接方式，不增删原句的事实内容。

## 一、原句（fixture，1 句 72 词，含 4 个从句）

Polyethersulfone (PES) ultrafiltration membranes, which are widely used for protein purification because they offer high mechanical strength and good chemical stability, still suffer from severe fouling when they are exposed to protein-rich feed streams in cross-flow modules, and this fouling sharply reduces the permeate flux and shortens the membrane service life, so that frequent chemical cleaning is required and the overall separation efficiency of the process declines markedly during long-term industrial operation.

## 二、拆分稿（4 个短句）

1. Polyethersulfone (PES) ultrafiltration membranes are widely used for protein purification because they offer high mechanical strength and good chemical stability.

2. However, these membranes still suffer from severe fouling when they are exposed to protein-rich feed streams in cross-flow modules.

3. Such fouling sharply reduces the permeate flux and shortens the membrane service life.

4. Consequently, frequent chemical cleaning is required, and the overall separation efficiency of the process declines markedly during long-term industrial operation.

## 三、拆分说明（4 处拆分）

原句只有 1 个句号，却含 4 个从句：which 引导的非限制性定语从句、because 引导的原因状语从句、when 引导的时间状语从句、so that 引导的结果状语从句。拆分按「背景与用途 → 问题与条件 → 直接后果 → 运行代价」四步重排：先交代膜被广泛使用及原因，再另起一句说明仍然结垢，随后把结垢的直接后果与运行代价分开。4 个短句共出现 3 类连接词（because 表原因、However 表转折、Consequently 表结果）；第 3 句刻意不用连接词，改用 Such fouling 回指上句，避免句句加连接词造成机械感。

| # | 拆分位置（原句结构） | 拆分理由 | 所用连接词 | 逻辑关系 |
|---|---|---|---|---|
| S1 | 非限制性定语从句 which are widely used...（内含 because 原因从句） | 先把「膜被广泛使用 + 原因」独立成句，交代背景；读者不必从句首逗号一路读到句末才知道主语 | because | 原因 |
| S2 | 主句 these membranes still suffer... 与 when 时间状语从句 | 「仍然结垢」另起一句，并用 these membranes 回指上句主语，缩短回指距离；However 标明与前句「广泛使用」的转折 | However | 转折 |
| S3 | 并列分句 and this fouling sharply reduces... | 通量下降与寿命缩短是结垢的直接后果，独立成句并用 Such fouling 作主语承接，因果关系不必再靠长定语表达 | 无（用 Such fouling 指代承接） | 结果 |
| S4 | so that 结果状语从句 | 「清洗频繁」与「效率下降」是同一运行代价的两面，单独成句收束，语气由现象转到代价 | Consequently | 结果 |

## 四、自检与负向对照

题面的四项要求分别落成一项可被击败的机器检查（`src/reproduce.py`，结果见 `execution/results/checks.json`）：

- `original_clauses`：§1 内同时出现 which、because、when、so that 四个从句标记（本句 4 个，达到「≥4」下限）。
- `split_sentence_count`：§2 为 3–4 个编号短句（本稿 4 句，取题面区间上限）。
- `connector_variety`：§2 内同时出现 because、However、Consequently，共 3 类连接词。
- `split_reasons`：§3 的 S1–S4 四行各含非空的拆分理由、连接词与逻辑关系，逐处对应。
- `fixture_labeled`：首段显式声明 §1 为 fixture、构造材料，非真实论文原文。

负向对照（`controls`，各针对一项不同检查）：NC1 把 §1 的 which 定语从句改成同位语 → `original_clauses` 失败；NC2 把 4 个编号短句合并为 1 条 → `split_sentence_count` 失败；NC3 删去 §2 的 However → `connector_variety` 失败。
