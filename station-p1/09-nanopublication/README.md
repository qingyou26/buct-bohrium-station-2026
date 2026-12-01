# 纳米出版物 · Skill

把论文发现打包成**可证伪的断言 + 逐字证据 + 诚实元数据 + 校准后的可信度**：一条断言只讲一件事，证据片段必须能在原文按偏移找到，取不到的元数据写进 `missing_fields`，证据不足的断言用 gap code 标注而不是硬凑。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 契约、6 步流程、异常表、限制 |
| `scripts/source_index.py` | 建原文索引（段号 + 字符偏移），支持 `build` / `locate` / `attach` |
| `scripts/validate_nanopub.py` | 结构 + 证据核验：四元组齐全、断言单一可证伪、引用逐字命中、偏移自洽、数字可溯源、元数据诚实、可信度不虚高、缺口已标 |
| `scripts/nanopub_lib.py` | 断言/证据处理公共库 |
| `scripts/export_trig.py` | 导出 TriG |
| `resources/` | 断言词汇表、证据强度分级、schema、字段字典 |
| `examples/` | 示例输入与输出（**示例，非评分案例**） |

## 怎么跑

```bash
python3 scripts/source_index.py build --input /app/work/paper.txt --out /app/work/index.json
python3 scripts/source_index.py locate --index /app/work/index.json --quote "verbatim text"
python3 scripts/validate_nanopub.py --result /app/output/result.json --source /app/work/paper.txt \
    --case /input/case.json --json /app/work/validation_report.json
python3 scripts/export_trig.py --result /app/output/result.json --out /app/output/nanopubs.trig
```

## 自检：它真的会失败吗

`validate_nanopub.py` 的每条规则都配了坏样例（见 `examples/` 与脚本内自检）：

| 人为破坏 | 应触发的规则 |
|---|---|
| 断言里塞两句 | 断言单一性 |
| 证据片段改写成同义句 | 逐字命中 |
| 偏移与实际位置不符 | 偏移自洽 |
| 断言数字在证据里找不到 | 数字溯源 |
| 元数据补一个不存在的 DOI | 元数据诚实 |
| 可信度写成 A 但只有单篇 n=1 | 可信度复算 |
| 证据不足却无 gap code | 缺口标注 |

只要有一条没被捕获，就说明校验器失效——这比“全部通过”更能说明质量。

## 限制

- 离线：不解析 DOI、不跨库查重。
- 可信度按证据类型与重复数校准，不按效应量大小。
- TriG 导出覆盖 schema 内字段；换词汇表需要自己映射。
