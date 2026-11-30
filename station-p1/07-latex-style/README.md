# LaTeX 写作规范 · Skill

编译之前就能回答的问题：环境是否闭合、标签是否重复、引用是否存在、表格列数是否对得上、三线表是否真的用了 booktabs、宏包是否加载。**只做静态检查，不声称编译通过**；发现按根因分组，给修复顺序，并可产出修补后的源码树。

## 交付内容

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 契约、5 步流程、异常表、`compile_claim` 声明 |
| `scripts/texlint.py` | 规则引擎：结构/闭合/引用/表格/宏包/模板/中文支持，含 `--json`、`--fix`、`--selftest`、`--list-rules` |
| `scripts/run_case.py` | 读 `/input/case.json` 跑端到端并写 `result.json` |
| `examples/` | 坏样例工程（main.tex + refs.bib）与 case 描述 |

## 怎么跑

```bash
python3 scripts/texlint.py --root /app/work/src                 # 人读报告
python3 scripts/texlint.py --root /app/work/src --json --out report.json
python3 scripts/texlint.py --root /app/work/src --fix --out-dir /app/output/patched
python3 scripts/texlint.py --list-rules                          # 规则目录
python3 scripts/run_case.py --case /input/case.json              # 端到端
```

## 下游复用接口

`--json` 的报告是稳定 schema（规则号 / 严重度 / 文件:行:列 / 片段 / 原因 / 修法 / 根因组），可直接被 CI 或别的工具消费：

```json
{"rule": "LBL-DUP-01", "severity": "error",
 "locator": {"file": "main.tex", "line": 88, "col": 7},
 "snippet": "\\label{eq:darcy}", "why": "...", "fix": "...", "root_cause": "RC1"}
```

`--fix` 产出的 patched 树保持原目录结构，便于 diff 与回滚；`--log <tex.log>` 可把静态预测与真实编译日志对账。

## 规则目录（摘要）

| 组 | 例子 | 严重度 |
|---|---|---|
| 结构 | `\input` 目标缺失、环境不配对 | error |
| 闭合 | 花括号/数学定界符不平衡 | error |
| 引用 | 重复 `\label`、悬空 `\ref`、`.bib` 键缺失 | error |
| 表格 | 列声明与 `&` 数不符、缺 booktabs 三线 | error / warning |
| 宏包 | 用了宏但没加载提供者、hyperref 顺序 | warning |
| 中文 | 有 CJK 正文却无 ctex/xeCJK | error |

## 限制

- 不编译、不安装宏包、不做版面视觉检查。
- 宏展开是近似的：由宏拼出的 label 可能被报为未解析，报告会注明。
- 期刊模板只按 case 提供的 spec 校验。
