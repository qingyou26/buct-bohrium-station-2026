# 学术语言润色 · Skill

先冻结术语与数据，再逐句最小编辑：交付**完整成稿** + **逐句修改清单**（原文 / 改文 / 五类标签 / 理由 / 编辑原则编号），并用守恒自检防止结论被悄悄加强或削弱。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 五类问题（空话/被动/名词化/连接词/一致性）、12 条编辑原则、运行契约、异常处理 |
| `scripts/segment_text.py` | 把稿件切成句级 segments，保留段号与定位 |
| `scripts/polish_diff.py` | 生成成稿与逐句 diff（含修改类型、理由、原则编号） |
| `scripts/qc.py` | 守恒自检：数字/单位/引用、限定强度、术语一致、覆盖率 |
| `resources/` | 中式英语黑名单、编辑原则表、体裁档位、模糊词表 |
| `examples/` | 示例输入与输出（**示例，非评分案例**） |

## 怎么跑

```bash
python3 scripts/segment_text.py --input /input/draft.md --out /app/work/segments.json
# 按 SKILL.md 的编辑原则产出成稿与 diff
python3 scripts/polish_diff.py --result /app/output/result.json
python3 scripts/qc.py --result /app/output/result.json --segments /app/work/segments.json
```

## 基础 Agent vs 本 Skill（对照口径）

| 典型失败 | 基础 Agent 的表现 | 本 Skill 的约束 | 怎么验 |
|---|---|---|---|
| 整段重写 | 20 词换 20 词，无法逐处核对 | 只做最小编辑，每处改动必须成对记录 before/after | diff 条数 = 改动处数 |
| 结论被加强 | `may` → `can`、`associated with` → `leads to` | 限定强度词表锁定，强度变化必须显式标注 | qc 的 hedge 守恒 |
| 术语漂移 | 同一概念三种写法 | 术语表冻结，全篇唯一 | 术语一致率 |
| 数据被动过 | 数字/单位/引用随句改写 | 数字、单位、引用标记逐一比对 | 守恒检查 |
| 只给建议 | 没有可编辑成稿 | 必须输出完整 `polished_text` | 成稿覆盖率 |

> 上表是**设计对照**，不是平台评测分数；真实对照由平台固定案例生成。

## 限制

- 不改变作者观点、不补数据、不做降重。
- 引用与术语只能基于稿件已有内容；缺失项写进 `uncertainty`。
- 中英混排稿件按段落语言分别处理，不整篇机翻。
