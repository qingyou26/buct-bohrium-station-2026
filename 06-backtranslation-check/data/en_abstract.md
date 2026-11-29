# Fixture：英文 NLP 摘要（自建合成文本）

> 用途：`buct-20261126-06` 的输入样例。**本文件为自建 fixture，不是真实论文，也不是真实实验数据**；其中 92.4 F1、71%、0.3 F1 等数值均为设定值，仅用于演示「先译中、再回译、比对差异」的流程。

We evaluate a compact Transformer for Chinese word-segmentation tagging. The model uses 4 attention heads over token embeddings of dimension 128, and each token is projected into a 128-dimensional space; attention is computed with scaled dot products. We benchmark the model on 3 public benchmarks and obtain 92.4 F1, 1.8 points above the strongest baseline. Attention maps show that the model concentrates on the preceding token in 71% of cases. Under the benchmark protocol, results vary by 0.3 F1 across 5 random seeds.

## 术语出现计数

- attention：3 次（attention heads / attention is computed / Attention maps）
- token：3 次（token embeddings / each token / preceding token）
- benchmark：3 次（benchmark the model / 3 public benchmarks / benchmark protocol）
