---
name: method-translation-qa
description: "Translate an English methods paragraph into Chinese while preserving passive-voice semantics, and mechanically verify terminology consistency, numeral/unit preservation and absence of added information. Trigger on: 'translate this methods section', '方法段英译中', '翻译方法段', 'keep the passive voice in Chinese', 'check terminology consistency after translation', 'verify numbers and units survived translation', or when a translated method paragraph must be handed to a co-author with evidence rather than a promise."
---

# 方法段英译中并保留被动语态语义

> 赛题：buct-20261126-05（文献翻译｜方法段英译中并保留被动语态语义）｜赛道：文献翻译

# Method-section translation with voice-preservation QA

Methods paragraphs are written in the passive voice for a reason: the actor is
irrelevant or unknown, and the information focus sits on the material or the
measurement. A Chinese translation that flips to the active voice ("我们将样品
冷冻干燥") silently adds an actor; one that uses 被字句 ("样品被冷冻干燥") adds a
tone the source does not have. Both lose information even though every word has a
counterpart. This skill keeps the patient in subject position and then proves the
translation is faithful with checks that can fail.

## Inputs

| Input | Required | Notes |
|---|---|---|
| English source paragraph | yes | One paragraph per run; split longer text into paragraph-sized units. |
| `data/glossary.json` | yes | `{"terms": [{"en", "zh", "forbidden": [...]}]}` — one agreed rendering per term, plus the variants that must not appear. |
| `data/translation.json` | yes | The translation, one entry per source sentence, plus `passive_map` (one row per source passive), `coverage_map` (source content unit → translated fragment), `additions_forbidden`, `numbers_expected`, `units_expected`. |

## Outputs

| Output | Contents |
|---|---|
| `execution/results/translation.md` | Final translation, sentence alignment, glossary table, passive-voice mapping, rejected renderings, check table, negative controls. |
| `execution/results/checks.json` | Per-check pass/fail with observed counts; negative-control outcomes; overall verdict. |
| `execution/results/translation.json` | Machine-readable bundle of segments, glossary, passive map, metrics. |
| `execution/results/alignment.csv` | One row per sentence: source, translation, lengths. |

## Workflow

1. **Segment** the source at sentence boundaries. Keep the boundary count; a
   translation that merges two sentences into one has already changed the
   information structure.
2. **Lock the glossary** before translating. For each term choose exactly one
   Chinese rendering and list the plausible-but-rejected variants. The forbidden
   list is what makes the check meaningful — without it "consistency" is not
   testable.
3. **Translate with the patient in subject position.** The three constructions
   that work for methods text are:
   - `经 + verb` — a processed material (样品经冷冻干燥),
   - `于/在 …… 中 + verb` — dissolution or resuspension (复溶于 PBS 中),
   - `在 …… 上/下 + verb` — an instrument or condition (光谱在谱仪上采集).
   Do not supply an actor the source does not name. If the source does name one
   (`by X`), supply it and mark the row `agent_explicit: true`.
4. **Freeze the numerals and their units** in the source order; never convert
   units inside a translation.
5. **Run the checks.** Every check returns a count, not a boolean, so a partial
   pass is visible. Seven checks ship with this skill: numerals, unit pairs,
   glossary consistency, passive survival, no added actor, no added detail,
   sentence/content coverage.
6. **Run the negative controls.** Corrupt the translation four ways (drop a
   numeral, inject a detail, swap in a forbidden term, flatten a passive clause)
   and require the matching check to fail. A suite that passes both the
   translation and the corruptions is not measuring anything.
7. **Report.** Hand over the markdown report, not just the translation, so the
   co-author can see which constraint each sentence is carrying.

## Failure handling

- A check fails: do not auto-edit the translation. Report the offending row and
  the observed value; the fix is a translation decision, not a string patch.
- Glossary collision (a forbidden variant is a substring of the approved term,
  e.g. 冻干 inside 冷冻干燥): match a variant only outside the approved
  occurrences, otherwise the check fires on correct text.
- Source sentence without terminal punctuation: split on semicolons first, then
  on sentence-final punctuation, and record the rule used.
- Explicit agent in the source: `no_agent_introduced` must be relaxed for that
  row; note it in the report rather than silently passing.

## Minimal example

```bash
python3 src/reproduce.py
# [1/7] numbers_preserved              PASS  observed: 6/6 numeric tokens preserved
# ...
# SUMMARY: 7 checks, 7 passed, 0 failed
# negative controls: 4/4 detected
# VERDICT: PASS
```

Output excerpt (illustrative, from the bundled fixture):

```
Samples were lyophilized for 48 h ...
→ 样品经冷冻干燥 48 h，随后复溶于 0.1 M PBS（pH 7.4）中。
```

## Limits

- Method-paragraph genre only: short sentences, dense terminology, suppressed
  actors. Narrative or discussion prose needs clause-level parsing first.
- Consistency is judged against the supplied glossary; a term the glossary does
  not contain is recorded, not adjudicated.
- The checks verify preservation and non-addition, not literary quality. A
  faithful but clumsy sentence passes; read the report before shipping.


## 最小调用示例（示意输出，非正式案例结果）

```bash
python3 src/reproduce.py
```

示例输出见 `example/answer.md`（本次运行的真实产物，仅作接口示例，不代表平台正式案例的评分）。

## 运行证据

`example/run.log` 是本次运行的逐字 stdout；`trace/trace.jsonl` 是 ARM 步骤轨迹。
