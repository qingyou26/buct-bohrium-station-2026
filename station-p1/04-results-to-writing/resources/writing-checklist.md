# 写作自查清单（写完必过一遍）

四个门对应题面的四个问句。脚本能判的标 **[auto]**，只能人判的标 **[manual]**。

## 门 1 · 立得住（背景）

- [ ] **[auto]** 背景段没有任何“近年来受到广泛关注 / plays an important role / 具有重要意义”式句子
      （`resources/filler-phrases.json`，命中即 error）
- [ ] **[auto]** 背景段出现的每个数字都绑了声明与证据（原因见 `claim-evidence-rules.md`）
- [ ] **[auto]** 背景段至少有 1 条带标记的声明，且标记在 ledger 里存在
- [ ] **[manual]** 每个“为什么现在做”的理由都指向一个具体的失效条件（数据规模、精度、成本、时延……），
      而不是时间趋势
- [ ] **[manual]** 背景里提到的场景/任务，与第 4 段贡献说的是同一个场景

## 门 2 · 分得清（相关工作）

- [ ] **[auto]** ledger 里 `groups` 至少 2 组（少于 2 组直接判 fail）
- [ ] **[auto]** 每组至少 2 篇工作（一组一篇 = 逐篇摘要，不是比较）
- [ ] **[auto]** 每篇工作都写了 `route` 与 `limitation` 两个字段（空着就是没比较）
- [ ] **[auto]** 每组引用的 key 都出现在正文里，且都在参考文献文件里
- [ ] **[manual]** 组内比较用的是**同一组维度**（问题设定 / 方法路线 / 数据与评价），
      不是“A 做了 X，B 做了 Y”的并列
- [ ] **[manual]** `limitation` 写的是原文承认的或可验证的局限，不是作者臆测
- [ ] **[manual]** 每组的“取舍”有一句概括：这一路线换来了什么、付出了什么

## 门 3 · 说得实（研究空白）

- [ ] **[auto]** 每条 gap 声明至少引 `min_gap_support`（默认 2）篇不同工作
- [ ] **[auto]** 每条 gap 都写了 `addressed_by`，且指向存在的贡献
- [ ] **[auto]** gap 出现在正文的 gap 段落里（标记存在）
- [ ] **[manual]** 空白的推导链读者能复述：这些工作共同受限于 X → X 在本场景下不可接受 → 本文用 Y 处理
- [ ] **[manual]** 没有把“别人没做过”当成空白；空白是“别人做不到/做不全”，不是“没人做”
- [ ] **[manual]** 作者判断处已显式标为判断（`type: judgment` + `scope` + `reason`），未混入事实陈述

## 门 4 · 对得上（贡献与引用）

- [ ] **[auto]** 每条贡献至少 1 条 claim，且 claim 能走到一个数值和一个图表/工件
- [ ] **[auto]** 贡献标记出现在正文，且正文里的贡献条数与 ledger 一致
- [ ] **[auto]** 正文里每个 `[@key]` 都能在参考文献文件里查到
- [ ] **[auto]** 参考文献条目的必需字段齐全（article: author/title/journal/year；
      inproceedings: +booktitle；缺字段告警）
- [ ] **[manual]** 贡献里的范围限定词（“在 X 数据集上”“对 Y 类输入”）与实验设置一致，没有外推
- [ ] **[manual]** 贡献条目顺序与方法章节、图表顺序一致，读者能按图索骥
- [ ] **[manual]** 未被引用的参考文献已处理（删掉或补引），没有“参考文献堆砌”

## 交付前最后三步

1. `python3 scripts/check_writing.py ... --report /app/work/writing_report.json`
   → `status` 必须是 `pass` 或只剩可接受的 `warn`；
2. 把 `open_items` 里每条 error 的 `fix` 逐条做完，再跑一次；
3. 把 `metrics` 的四个比率抄进 `result.json.qc`，作为“可核验”的对照口径
   （无 Skill 的基线稿用同一脚本跑一遍即可公平对比）。
