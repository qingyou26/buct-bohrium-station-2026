# 文献翻译 · Skill

把科研论文译成中英段落级对照：术语先冻结、逐段翻译、数字/单位/公式/引用/否定逐段核对，每段都带原文定位与译法依据。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 触发条件、运行契约、result.json 结构、7 步流程、异常表、最小示例、限制 |
| `scripts/qc.py` | 逐段核对：数字集合、单位、引用标记、否定词、公式；术语唯一译名；段落数守恒 |
| `examples/` | 示例输入（case / segments / result），**均为示例，不是评分案例** |
| `evidence/selftest.txt` | 本目录示例的真实运行输出 |

## 怎么跑

```bash
# 1) 按 SKILL.md 的分段规则产出 /app/work/segments.json
# 2) 翻译并组装 /app/output/result.json
# 3) 核验
python3 scripts/qc.py --source /app/work/segments.json --result /app/output/result.json
```

退出码：0 = 无失败项；1 = 有失败项（逐条打印段号与差异）。

## 示例（示例，非评分案例）

```bash
python3 scripts/qc.py --source examples/segments.example.json --result examples/result.example.json
```

真实输出（见 `evidence/selftest.txt`）：

```
segments 2 -> 2
  numbers    2/2
  units      2/2
  citations  2/2
  negation   2/2
  formulas   2/2
glossary terms: 4
failures: 0
```

## 它证明了什么

- 段落数守恒：少了段、多了段都会被判失败；
- 数字、单位、引用标记、否定词逐段对齐，不是看译文通不通顺；
- 术语表里一个术语只能有一个译名，出现第二种写法即失败；
- 失败项带段号，能直接回到原文那一句。

## 限制

- 不做 OCR：扫描件按 `unreadable` 报告，不猜文本。
- 校验器只证明“保真”，不评价文笔；译法依据写在每段的 `method_note`。
- 超长文档可分多次运行，从 `/app/work/segments.json` 续跑。
