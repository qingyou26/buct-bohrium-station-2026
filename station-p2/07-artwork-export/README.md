# 规范导出与文件检查 · Skill

按技术要求导出 TIFF/PDF/EPS，并对**真实生成的文件**实测检查，写 preflight.json（required/measured/pass + all_pass）。

```bash
python3 scripts/export_artwork.py <requirements.json> <figure_script.py> <output_dir>
```

限制：EPS/PDF 字体只做结构检查；线宽无法从文件恢复时 measured 写 null 而不是猜。
