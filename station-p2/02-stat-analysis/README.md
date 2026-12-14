# 统计分析与结果解读 · Skill

审计 → 描述 → 假设检验（正态性/方差齐性 → 检选）→ 效应量与 95% CI → 多重比较校正 → 克制解读。

```bash
python3 scripts/analyze.py --case /input/case.json
python3 scripts/selftest.py
```

限制：假设不成立会报告而非强推参数法；不含贝叶斯/混合模型。
