# 05 · 结果与讨论：结论-证据映射 Skill

> 交付物是一个 **可被 Agent 安装调用的 Skill**，不是某个案例的答案。示例材料全部是造数，正式案例由平台提供。

- Skill 名称：`results-discussion-evidence-mapped`
- 入口：[SKILL.md](SKILL.md)
- 依赖：Python 3.9+（仅标准库），无网络、无第三方包
- 文件：见下方"目录清单"（纯文本，远低于 50 文件 / 500KB / 2MB 限额）

## 解决什么问题

"结果与讨论"最常见的四个失败，本 Skill 各配一个可执行的拦截点：

| 失败现象 | 拦截机制 |
|---|---|
| 为了让段落通顺，写出材料里没有的数字 | `build_evidence_index.py` 先建"材料里确实存在的数字"全集；`claim_audit.py` 把正文数字分四类：已登记 / 材料有但未登记 / 声明换算 / 无出处 |
| 观察性材料写成因果或机制结论 | 证据类型 → 可支撑强度的上限表（`resources/evidence_types.json`）；`claim.strength > ceiling` 即阻塞 |
| 讨论段把表格数字再念一遍 | 按 role 的复述上限 + 讨论段复述比例，报 `number_restatement` |
| 限制写成"存在一定局限性"，缺口隐形 | 限制段必须有条件触发词；套话黑名单；`support != direct` 的结论必须挂缺口 |

## 核心机制（一句话）

**结果清单 → 结论-证据映射 → 过度推断检测 → 段落结构模板**：先给证据编号（R1..Rn，带文件/行/表/列定位与证据类型），每句结论登记 `strength + evidence`，脚本用"证据类型上限"和"强度词表"两把尺子同时量，超出的只能降级措辞、补证据或移入缺口清单；最后按 6 个段落角色填空成文，数字只能来自清单。

## 快速开始

```bash
# 0) 看规范
sed -n '1,60p' SKILL.md

# 1) 材料 → 证据索引（数字/图/表/统计量）
python3 scripts/build_evidence_index.py --materials /input/materials \
        --out /app/work/evidence_index.json

# 2) 写草稿 /app/work/draft.json（结构见 resources/claim_evidence.schema.json）

# 3) 审计：结论覆盖、强度越界、无出处数字、段落结构
python3 scripts/claim_audit.py --draft /app/work/draft.json \
        --index /app/work/evidence_index.json --out /app/work/audit_report.json
#    退出码 0 = 无阻塞；1 = 有阻塞；2 = 用法/解析错误

# 4) 按 verdict.next_actions 修，重跑直到 pass，再补 status/sources/uncertainty/change_log
#    另存为 /app/output/result.json

# 一键验证脚本与示例都能跑（16 条断言，含失败路径）
python3 scripts/run_example.py
```

`--strict` 把 warn 也当阻塞（用于终稿前的严格自查）；`--json` 把报告打到 stdout 便于管道处理。

## 示例（造数，非评分案例）

```
examples/
  input/case.json                 # 示例案例描述
  input/materials/                # 造数材料：结果表、运行日志、实验笔记
  work/draft.json                 # 故意留缺陷的草稿
  work/draft_fixed.json           # 同一材料按审计建议修完的稿
  work/evidence_index.json        # build_evidence_index.py 的真实输出
  output/audit_report.json        # 草稿的审计报告（FAIL，7 个阻塞）
  output/audit_report_fixed.json  # 修稿的审计报告（PASS，0 阻塞 / 1 提示）
  output/result.sample.json       # 最终 result.json 的字段形状示意
```

`python3 scripts/run_example.py` 的实际结果：`16 checks, 0 failed`。同一份材料下，草稿的 5 类问题（无出处数字、无统计的"显著"、因果越界、强度词越界、套话限制）全部被抓出，修稿 0 阻塞——这就是"使用增益"的可复算口径，不是自述分数。

## 可复算的对照口径

| 指标 | 报告字段 | 草稿 | 修稿 |
|---|---|---|---|
| 结论有证据率 | `summary.claims_with_evidence` | 4/5 | 5/5 |
| 结论越界数 | `summary.claims_beyond_evidence` | 1 | 0 |
| 无出处数字 | `numeric.novel` | 1 | 0 |
| 阻塞项 | `summary.blocking` | 7 | 0 |

（数字来自 `examples/output/audit_report*.json`，可用 `scripts/run_example.py` 复现。）

## 目录清单

| 路径 | 说明 |
|---|---|
| `SKILL.md` | Skill 本体：YAML frontmatter + 为什么需要 / 适用条件 / 运行契约 / 6 步流程 / 异常处理 / 示例 / 限制 |
| `scripts/build_evidence_index.py` | 材料数字、图/表标题、统计量索引（纯标准库，确定性输出） |
| `scripts/claim_audit.py` | 主审计器：证据覆盖、强度越界、数字四分类、段落槽位、图表引用 |
| `scripts/run_example.py` | 冒烟 + 回归测试（16 条断言，含缺文件必须 exit 2） |
| `resources/evidence_types.json` | 6 级强度梯、9 类证据上限、升级路径 |
| `resources/strength_lexicon.json` | 中英强度词表 + 更弱替代 + 否定/对冲窗口规则 |
| `resources/paragraph_templates.json` | 6 个段落角色、必需槽位、复述上限、套话黑名单 |
| `resources/gap_checklist.json` | 缺口 schema、严重度规则、六类要素覆盖清单 |
| `resources/claim_evidence.schema.json` | `draft.json` / `result.json` JSON Schema |
| `examples/` | 造数示例：输入、草稿、修稿、审计报告、结果形状 |

## 限制（不吹的能力边界）

- 强度词表是启发式，会误报与漏报；每条发现都要人读一遍再决定。
- 只判断"有没有说超过材料的话"，不做统计推断、不生成/修改数据。
- 数字索引是正则近似：中文数字（"三次"）、科学计数、区间写法可能漏计。
- 英文覆盖弱于中文；长英文句的否定窗口可能截断。
- 不保证文风与期刊格式；术语一致性需另行处理。

## 维护

- 词表/模板改完，跑 `python3 scripts/run_example.py`；16 条断言必须全绿。
- 新增段落 role：改 `resources/paragraph_templates.json` 的 `roles` 与 `section_rules.require_roles`，无需改脚本。
- 修 bug 时优先补 `run_example.py` 的断言，避免回归。
- 版本：脚本 1.0，资源 1.0；`audit_report.json` 里带 `tool` / `version` 便于追溯。

## 声明

- 本目录不包含任何正式案例的答案或结果；`examples/` 中所有数值均为演示造数，文件内已逐处标注"示例/造数"。
- 未提交（提交由 lead 统一执行）；`GITHUB_URL.txt` 发布前为 `PENDING`。
