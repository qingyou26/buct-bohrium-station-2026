# buct-20261126-05 · 方法段英译中（保留被动语态语义）

参赛题目：**文献翻译｜方法段英译中并保留被动语态语义**（玻尔校园挑战赛·北京化工大学分站）
题目链接：<https://play.bohrium.com/challenge/buct-20261126-05>

## 1. 交付物

**译文（终稿）**

> 样品经冷冻干燥 48 h，随后复溶于 0.1 M PBS（pH 7.4）中。光谱在 Bruker Avance III 600 MHz 谱仪上于 298 K 采集，每个样品扫描 64 次。

原文：

> Samples were lyophilized for 48 h and then redissolved in 0.1 M PBS (pH 7.4). Spectra were acquired on a Bruker Avance III 600 MHz spectrometer at 298 K, with 64 scans per sample.

完整报告见 [`execution/results/translation.md`](execution/results/translation.md)（逐句对照、术语表、被动语态映射、译法取舍、检查结果）。

## 2. 题目要求 → 证据对照

| 题目要求 | 本作品的处理 | 证据 |
|---|---|---|
| 译成中文 | 两段两处，逐句对齐，末稿见上 | `execution/results/translation.md` §2–3 |
| 保留被动语态语义 | 英文三处被动（were lyophilized / redissolved / were acquired）逐处映射为**受事主语句 + 介词结构**（经 / 于……中 / 在……上），不补出施事 | §5 映射表；`checks.json` → `passive_semantics_preserved` 3/3 |
| 术语统一 | 8 条术语各锁定唯一译名并列出禁用变体，逐条核验 | §4 术语表；`glossary_consistent` 8/8 |
| 数值与单位原样 | 6 个数值、5 组数值—单位对逐字保留，不换算不四舍五入 | `numbers_preserved` 6/6；`units_preserved` 5/5 |
| 不增删信息 | 句数 2→2，14 个内容单元全覆盖；另设增译黑名单（室温、超纯水、过夜…） | `sentence_alignment_complete` 2/2；`no_information_added` 0 处 |

## 3. 为什么不是「被」字句

英文方法段的被动不是语法装饰，它把信息焦点放在受事者（样品、光谱）上并隐去施事。中文若用「被」字句（样品**被**冷冻干燥），会带上不如意/受动色彩；若改写成主动句（**我们**将样品冷冻干燥），则会补出原文不存在的施事，属于增译。因此译文统一采用受事主语句，用「经 / 于……中 / 在……上」承接动作，既保留被动语义，也符合中文方法段习惯。取舍过程见报告 §6。

## 4. 运行方式

```bash
python3 src/reproduce.py
```

- 依赖：仅 Python 标准库（3.9+），无网络、无第三方包（`requirements.txt` 为空）。
- 输出：`execution/results/translation.md`、`translation.json`、`checks.json`、`alignment.csv`。
- 退出码：全部检查通过且负向对照全部被检出时为 0，否则为 1。
- 本次运行的 stdout 逐字保存在 `execution/run.log`。

## 5. 检查为什么可信

七个检查如果只是「跑一遍都通过」，无法说明它们能发现错误。因此脚本内置四组**负向对照**：人为制造「删掉 48 h」「加入室温」「把复溶改成溶解」「把被动句压成光谱采集」四种错误，要求对应检查必须失败。四组全部被捕获，才判定整体 PASS。

```
SUMMARY: 7 checks, 7 passed, 0 failed
negative controls: 4/4 detected
```

## 6. 目录

```
arm_manifest.json          清单（ARM v1.1）
src/reproduce.py           入口：翻译数据 + 7 项检查 + 4 组负向对照 + 报告生成
data/source_en.json        原文与译文分段
data/glossary.json         术语表（含禁用变体）
data/translation.json      被动语态映射、内容覆盖表、禁增译词表
execution/run.log          本次运行的逐字 stdout
execution/results/         报告、机器可读结果、对齐表
characterization.json      量化对比、适用范围、失效模式
trace/trace.jsonl          本次 agent 会话的 ARM 步骤轨迹
skills/method-translation-qa.md  可复用的 Skill 说明
```

## 7. 限制

- 检查面向「方法段」体裁：短句、术语密度高、施事缺省。叙述性长句需要先做句法切分。
- 术语一致性依赖 `data/glossary.json`；术语表未覆盖的新词只会被记录，不会被自动判定。
- 若原文被动句显式给出施事（`by X`），译文应补出「由 X」，此时 `no_agent_introduced` 会报为需人工确认，而不是直接判错。
