---
name: results-discussion-evidence-mapped
description: "Write or repair a Results & Discussion section so that every sentence has an evidence anchor: build a numbered result inventory from the real materials, map each claim to result ids, detect over-claiming (claim strength above what the evidence type supports; 显著/证明/导致/机制/首次/所有 and their English equivalents used without matching evidence), keep every number traceable to the materials while counting table re-narration, and fill role-based paragraph templates (finding / comparison / interpretation / mechanism / limitation). Trigger on: 结果与讨论, 写讨论章节, Results and Discussion, 讨论段怎么写, 结论有没有证据, 过度推断, overclaim, claim evidence mapping, 避免复述数字, 限制条件写作, 审稿人质疑结论, results discussion audit."
---

## Quick start (do this first)

These three helpers (`scaffold.py`, `discover.py`, `contract_check.py`) always exit 0; read their printed output, never their exit code.



```bash
python3 scripts/scaffold.py        # writes /app/output/result.json skeleton immediately
```

Then follow the workflow below and overwrite the skeleton. If the budget runs out
half-way, the skeleton is already a valid, honestly-labelled partial result —
never leave `/app/output/result.json` missing.

# 结果与讨论：让每条结论都有归属

本 Skill 不写"看起来通顺"的讨论段，而是把「结果清单 → 结论-证据映射 → 过度推断检测 → 段落结构」做成一条可复算的流水线。产出是一节可交稿的 Results & Discussion，外加一份能被评审逐条抽查的审计报告。

一句话：**先给证据编号，再让每句结论带上编号；带不上的，要么降级措辞，要么进缺口清单——不留在正文里装作有证据。**

## Step 0 — orient before touching anything

```bash
python3 scripts/discover.py    # case.json + material list + output_contract
python3 scripts/scaffold.py    # writes a valid /app/output/result.json immediately
```

`discover.py` prints the real paths; read those files, never infer content from a
file name. `scaffold.py` guarantees a result file exists from the first second.

## Output contract compliance

The case's `output_contract` lists the fields the grader checks. Every field must
be present in `/app/output/result.json`, even when its value is `null`:

- present and correct → the field's normal value;
- not applicable → `null` plus an entry in `uncertainty`;
- could not be produced → `null` plus a `change_log` entry naming the reason.

Never drop a field because it was hard. A missing field is scored as a failure; a
declared-null field with a reason is scored as an honest gap.

## Budget discipline

The runtime gives 64 model requests and 900 seconds per case. Spend them in this
order:

1. `scaffold.py` (seconds) — a valid partial result exists.
2. `discover.py` + reading the materials (~10% of budget).
3. The highest-value work first: the fields the contract names, in contract order.
4. Self-check the result against the contract, rewrite it, and stop.

When ~80% of the budget is gone, stop exploring and write the best complete
result you can. Never spend the last 20% on a new idea.


## 1. 为什么需要：基础 Agent 在这类任务上的四种具体失败

1. **为通顺补数。** 表里有 12.0 与 18.6，正文却写出"提升约 37.2%"，既没有算式也没有出处；或者把 18.6 抄成 16.8，读者回查表格对不上。基础 Agent 把"读起来顺"当成目标，数字就成了可协商的装饰。
2. **结论自动升格。** 材料只有同批次对照（同条件比较），正文直接写"证明化合物 X 通过抑制降解通路起作用"。观察性材料被写成因果 + 机制，是没有证据类型的上限概念：它不知道 `controlled_comparison` 最多只支撑到"比较"，要写"因果"必须换证据（干预/消融），不能换措辞。
3. **讨论段复述表格。** 把结果段已经列过的六个数在讨论里再念一遍，读者得不到方向、量级、边界，只得到重复。复述看起来"内容充实"，实际零信息增量。
4. **限制与缺口隐形。** 写"本研究存在一定局限性，未来工作将进一步开展"，同时把真正缺的东西（未做浓度梯度、无统计检验、未记录随机化顺序）留在作者脑子里；评审无法区分"知道但没写"和"不知道"。

## 2. 适用条件

**用**：
- 给定结果表 / 图 / 日志 / 实验笔记，要写出一节结果与讨论（中文或英文）。
- 要修一节已有的讨论：检查结论是否越界、数字是否有出处、限制是否落到失效场景。
- 要回答审稿人"这句话的证据在哪"。

**不用**：
- 需要新做实验或新做统计的（本 Skill 只标注"需要什么证据"，不生成数据与 p 值）。
- 纯文献综述、纯 Methods 章节（Methods 的步骤/参数展开是另一条流水线；本 Skill 只在讨论需要引用条件时涉及）。
- 材料里既无数值也无图表（此时应改用纯论证结构模板，并明确为 `status: partial`）。

## 3. 运行契约

平台把 Skill 装在 `/skills/weekly-skill`，Agent 读到本文件后按第 4 节执行。运行时输入输出：

| 位置 | 内容 |
|---|---|
| `/input/case.json` | 案例描述：`case_id`、材料路径、目标语言/受众/体裁、`output_contract`（字段清单） |
| `task.md` | 案例说明（体裁、字数、必须覆盖的要素） |
| `/app/work/` | 中间产物：`evidence_index.json`、`inventory.json`、`draft.json`、`audit_report.json`、`draft_fixed.json` |
| `/app/output/result.json` | 最终结构化结果，必须含 `case_id` / `status` / 主结果 / 证据定位 / `uncertainty` / `change_log` |

`result.json` 主结构（字段详细定义见 `resources/claim_evidence.schema.json`）：

```json
{
  "case_id": "...",
  "status": "ok | partial | unreadable | refused",
  "section": {"kind": "results_discussion", "paragraphs": [
    {"para_id": "RD-01", "role": "results_finding",
     "text": "成稿段落", "slots": {"finding": "...", "evidence": ["R1"], "quantity": "..."},
     "claims": [{"claim_id": "C1", "text": "原句", "strength": "descriptive",
                 "evidence": ["R1"], "support": "direct | partial | absent", "gap_id": "G1"}]}
  ]},
  "result_inventory": [{"result_id": "R1", "what": "...", "type": "controlled_comparison",
                        "locator": {"file": "...", "rows": "D1-D3", "table": "Table 1"},
                        "values": ["12.0", "SD 0.4", "n=3"]}],
  "derived_numbers": [{"value": "55.0", "from": ["R1","R2"], "formula": "(18.6-12.0)/12.0*100", "why": "..."}],
  "claim_evidence_map": [], "numeric_ledger": [], "overclaim_report": {},
  "gaps": [{"gap_id": "G1", "claim_id": "C5", "what": "...", "material_needed": "...", "blocking": true}],
  "sources": [], "uncertainty": [], "change_log": []
}
```

`status` 语义：`ok` = 所有 claim 有直接证据、审计 0 阻塞、无未解决缺口；`partial` = 有结论只能部分支撑或存在未解决缺口（在 `gaps` 里逐条列出）；`unreadable` = 材料无法读取（无文本层、文件损坏）；`refused` = 题目不是结果与讨论写作。

**关键约定**：`draft.json` 与 `result.json` 共用同一 schema（result 是其超集），因此审计脚本对草稿和成稿都能直接跑；先出草稿、审计、再改名成交付物，不要跳过审计。

## 4. 流程（每步：做什么 → 产出 → 自检）

### Step 0 读材料，不读标签
打开 `case.json` 与 `task.md`，再打开它点名的每个文件。记录每份材料的类型（csv/日志/md/json/PDF 文本层）、行数、编码。
- 产出：`/app/work/manifest.json`（路径 + 类型 + 行数 + sha256 前 12 位）。
- 自检：`case.json` 里出现的每个路径都能打开；打不开的立刻记 `uncertainty`，不要根据文件名猜内容。
- 避免：把 "results.csv" 这种名字当成"里面一定有结果"。

### Step 1 建结果清单（先编号，再写字）
从表/图/日志里抽出**可被指认的结果**，每条一个 `result_id`（R1, R2…），四个必填字段：
- `what`：一句话说清测了什么（对象 + 条件）。
- `type`：证据类型，取自 `resources/evidence_types.json`（`single_observation` / `replicated_measurement` / `controlled_comparison` / `statistical_test` / `intervention_experiment` / `mechanistic_probe` / `external_validation` / `author_assertion`）。**这一项决定后面能写多强。**
- `locator`：文件 + 行/行段/表号/列名/图号，取自实际材料。
- `values`：原文写法的量值（含单位、SD、n），用于后面钉住正文数字。
- 产出：`/app/work/inventory.json`。
- 自检：`R` 编号无重复；每条至少一个 locator 键；`type` 在允许集合内；没有把"作者的初步判断"混进结果（那是 `author_assertion`）。

### Step 2 建证据索引（机器视角的数字账本）
```bash
python3 scripts/build_evidence_index.py --materials /input/materials --out /app/work/evidence_index.json
```
它把材料里出现的每个数字连同文件/行/CSV 行号列名、每个图/表标题、每条统计量命中（p 值、CI、检验名、n）都编成索引。
- 产出：`evidence_index.json`（`number_set` 是"材料里确实存在的数字"的全集）。
- 自检：`materials` 条数与 Step 0 的 manifest 一致；`figures_tables` 里的表号与正文要引用的表号能对上；`number_set` 里应能找到你打算写的每个数。
- 说明：PDF/DOCX 先用平台工具转文本再放进 `--materials`；索引跳过的文件会记在 `warnings` 里，逐条看一眼。

### Step 3 逐句登记 claim（结论-证据映射）
把要写的每一句话拆成一条 `claim`：`text`（原句逐字）、`strength`（6 级之一）、`evidence`（result_id 列表）、`support`（direct / partial / absent）。
- 强度级：`descriptive`（只报数）< `associational`（同向变化）< `comparative`（同条件有差异）< `causal`（改 X 导致 Y）< `mechanistic`（经由哪条通路）< `generalizing`（超出样本外推）。
- `support` 判定：证据直接测的就是这句话说的东西 → `direct`；只测了相近的东西 → `partial`；材料里根本没有 → `absent` + 挂缺口。
- 产出：`draft.json` 的 `section.paragraphs[].claims`。
- 自检：任意 claim 都能被"这是哪张表的哪一行"回答；答不上来的改成 `absent` 挂缺口。

### Step 4 过度推断判定与三种处置
对每条 claim 算 `ceiling` = 它所引证据类型里最高的 `max_claim`，再与 `strength` 比：
- 等级越界（`strength > ceiling`）→ 三选一，**不允许只改形容词就算完**：
  1. **降级**：把 `strength` 降到 `ceiling`，同时改正文措辞（用 `resources/strength_lexicon.json` 的 `suggest`）。
  2. **补证据**：在材料里找到能支撑更强结论的证据（干预/消融/外部验证），登记成新的 `result_id` 再改 `strength`；找不到就不许补。
  3. **移出正文**：写成 `support: absent` + `gap_id`，进缺口清单，交作者确认。
- 词判据（与等级判据并行）：正文里的强度词比 claim 声明或证据上限更强 → `word_outranks_claim` / `word_unsupported`。词表见 `strength_lexicon.json`，每条都给了更弱的替代表达。
- 统计判据：`显著/无关/不影响` 需要真正的检验（p/CI/检验名），有 SD 不算；没有就改词或换成"未观察到可检出的差异"。
- 自检：`python3 scripts/claim_audit.py --draft /app/work/draft.json --index /app/work/evidence_index.json` 的 `strength_exceeds_evidence` 与 `word_unsupported` 必须清零，或每条都在 `gaps` 里有对应条目与 `fallback_wording`。

### Step 5 按段落角色成文
用 `resources/paragraph_templates.json` 的 6 个 role（`results_finding` / `results_comparison` / `discussion_interpretation` / `discussion_mechanism` / `discussion_limitation` / `discussion_implication`），每个 role 填它的 `required_slots`，再扩写成自然段：
- 结果段：发现 → 证据 → 量值（原文精度）→ 图表引用。**数字上限 6 个。**
- 比较段：对照对象与版本 → 指标与方向 → **条件可比性**（同预算/同划分/同评测脚本），不可比就写明差在哪。
- 解释段：主张 → 证据 → 限定词（可能/在本条件下/与…相符）。**数字上限 1 个。**
- 机制段：候选解释 → 证据 → **至少一条替代解释与判别方式**。
- 限制段：`当……时/在……条件下` 本结论不成立 → 适用边界。**不允许出现数字**，不允许"存在一定局限性"式套话。
- 自检：每段 `slots.evidence` 里的 id 都能在清单里找到；限制段的 `failure_scenario` 含条件触发词；每个图/表在正文至少被引用一次。

### Step 6 审计循环 → 交付
```bash
python3 scripts/claim_audit.py --draft /app/work/draft.json --index /app/work/evidence_index.json \
        --out /app/work/audit_report.json
```
按报告修：**先清 `blocking: true`，再看 `info`**（`number_restatement` 提示该段在复述表格）。修完重跑，直到 `verdict.pass = true`。然后把 `draft.json` 补上 `status` / `sources` / `uncertainty` / `change_log` / `numeric_ledger` / `overclaim_report`，另存为 `/app/output/result.json`。
- 自检三问（写进 `change_log`）：哪些结论降级了、降了几级；哪些数字被删或被声明为换算；作者必须先回答哪三个问题。
- 若预算将尽：立刻写出当前版本，`status: partial`，把未清的 `blocking` 条目抄进 `uncertainty`。不要留空文件。

## 5. 可验证的对照口径（使用增益怎么算）

同一个案例、同一份材料，用下面四个数对比"加载前 / 加载后"，全部可由 `scripts/claim_audit.py` 的报告直接读出，不需要评审相信任何自述：

| 口径 | 字段 | 含义 |
|---|---|---|
| 结论有证据率 | `summary.claims_with_evidence` | 带 `result_id` 的 claim 占比 |
| 结论越界数 | `summary.claims_beyond_evidence` | 声明强度超过证据上限的条数 |
| 无出处数字数 | `numeric.novel` | 材料与清单里都找不到的数字个数 |
| 讨论段复述率 | `numeric.discussion_restated_ratio` | 讨论段中"结果段已出现数值"的占比 |

效率口径：作者返工次数 ≈ `verdict.next_actions` 的条数（每条 = 一次需要作者确认或补材料）。这些是**本地可复算的过程指标**，不是 benchmark 分数；`scripts/run_example.py` 用示例材料演示了同一材料下"草稿 7 个阻塞 → 修稿 0 阻塞"的过程。

## 6. 异常处理

| 情况 | 处置 |
|---|---|
| 材料缺失（`case.json` 点名的文件不存在） | `status: partial`；在 `uncertainty` 记 `missing_material` + 路径；不写依赖该材料的结果 |
| 扫描件 / 无文本层 PDF | 先试平台 OCR；仍无文本 → `status: partial`，`uncertainty.reason = "no text layer"`，按页列不可读范围；**不根据图题猜数值** |
| 公式是图片 | 保留公式编号与位置，公式体标 `uncertain`；正文引用写"式 (N)"，不重写符号 |
| 字段缺失（表里无 n / 无 SD / 无版本） | 不补默认值；在 `gaps` 记"需要什么"，正文改写成不定量表述 |
| 配置与日志冲突（两处参数不同） | 两值都写进 `values`，标 `conflict`，正文只写"材料中记录为 A（配置）/B（日志）"，交作者裁决 |
| 无统计检验但材料要求写差异 | 只写数值方向与量级，`strength` 停在 `comparative`，`显著` 一律改词；把"未做检验"写进限制段与 `uncertainty` |
| 作者判断被当成结果 | 登记为 `author_assertion` 类型；它不能作为唯一证据（审计会报 `claim_author_assertion_only`），移入缺口 |
| 预算/时间将尽 | 立即落盘 `status: partial` + 已完成的段落 + 未清阻塞项清单；后续可从 `draft.json` 续跑 |
| 案例其实不是结果与讨论任务 | `status: refused`，一句话说明理由，不硬套模板 |

## 7. 资源与脚本

| 文件 | 作用 | 版本 |
|---|---|---|
| `scripts/build_evidence_index.py` | 材料数字/图表/统计量索引（防编造的地基） | 1.0 |
| `scripts/claim_audit.py` | 覆盖 + 强度 + 数字 + 结构审计，输出 `audit_report.json`，退出码 0/1/2 | 1.0 |
| `scripts/run_example.py` | 一键跑通示例并自检（16 条断言，含失败路径） | 1.0 |
| `resources/evidence_types.json` | 6 级强度梯 + 9 类证据的 `max_claim` + 升级路径 | 1.0 |
| `resources/strength_lexicon.json` | 中英强度词表（显著/证明/导致/机制/首次/所有…），含更弱替代 | 1.0 |
| `resources/paragraph_templates.json` | 6 个段落角色、必需槽位、数字复述上限、套话黑名单 | 1.0 |
| `resources/gap_checklist.json` | 缺口记录 schema、严重度规则、六类要素覆盖清单 | 1.0 |
| `resources/claim_evidence.schema.json` | `draft.json` / `result.json` 的 JSON Schema | 1.0 |

Python 3.9+，只用标准库，无网络依赖。`scripts/*.py` 的 `--resources` 默认指向脚本同级 `../resources`，因此从任何目录调用都能跑。

## 8. 最小示例（示例，非评分案例）

输入 `/input/case.json` 摘要：
```json
{"case_id": "demo-rd-001", "language": "zh",
 "materials": {"table": "materials/results_table.csv", "log": "materials/run_log.txt"},
 "task": "写一节结果与讨论，每条结论要能指到证据，不得出现材料里没有的数字。"}
```
草稿里有一句 `这证明化合物 X 通过抑制降解通路导致活性升高。`（`strength: causal`，唯一证据 R2 是 `controlled_comparison`），审计输出摘要：
```json
{"summary": {"claims_with_evidence": "4/5", "claims_beyond_evidence": 1, "blocking": 7},
 "verdict": {"pass": false,
   "blocking_codes": ["generic_limitation", "novel_number", "stat_word_without_stat",
                      "strength_exceeds_evidence", "word_unsupported"]},
 "findings": [
   {"code": "strength_exceeds_evidence", "where": {"para_id": "RD-03", "claim_id": "C3"},
    "detail": "声称强度 causal 超过证据上限 comparative（证据类型：controlled_comparison）",
    "suggest": "把 strength 降到 comparative，或补到能支撑 causal 的证据"},
   {"code": "novel_number", "where": {"para_id": "RD-03", "value": "37.2"},
    "detail": "数字 37.2 在结果清单与材料索引中都找不到"},
   {"code": "stat_word_without_stat", "where": {"para_id": "RD-02", "claim_id": "C2"},
    "detail": "『显著』需要统计证据，但被引结果里没有检验/p 值/置信区间"},
   {"code": "generic_limitation", "where": {"para_id": "RD-04"},
    "detail": "限制段只有套话：存在一定局限"}]}
```
按建议修改后（降级措辞、删无出处数字、限制段写成"当底物浓度超出本实验所用范围……可能改变"），同一个脚本输出 `summary.blocking = 0`、`warnings = 0`、`infos = 1`（那 1 条提示是"用了已声明的换算值"）。完整输入、草稿、修稿、两份审计报告与最终 `result.json` 形状见 `examples/`。

## 9. 限制

- 强度词表是**启发式**：中文一词多义（"显著"在少数语境里指"明显"）与英文 `significant` 的统计学含义都可能误报；报出来的每一条都要人读一遍再决定，脚本不替你判断科学对错。
- `ceiling` 只按 `type` 查表，**不看**具体数值是否支持该结论（例如同条件比较但样本量极小时，`comparative` 也未必站得住）。
- 不做统计推断：不生成 p 值、不判断"差异是否真实"，只判断"你有没有说超过材料的话"。
- 数字索引是正则近似：`1e-3`、范围 `12–18`、中文数字（"三次"）可能被漏计或计成一个端点。
- 数值按规范化比较（`12.0`、`12`、`12.00` 视为同一值），因此**格式/精度退化不会被报出**：判据是"能不能在材料里找到这个数"，不是"精度是否照抄"。
- 英文材料的词表覆盖弱于中文，长英文句的否定/对冲窗口（前 18 字符）可能截断。
- 它保证"不无据"，不保证"写得好"：段落是否流畅、术语是否符合期刊风格，仍需人改。

## Before you finish — contract gate

```bash
python3 scripts/contract_check.py    # lists every contract field still missing or empty
```

Run it last, fill what it lists, run it again until it prints `VERDICT: complete`.
A contract field that cannot be produced is set to `null` **and** recorded in
`change_log` + `uncertainty`; that counts as an honest gap. A field that is simply
absent counts as a failure.

