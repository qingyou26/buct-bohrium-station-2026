---
name: scan-coverage-gap-report
description: "Extract what a scanned PDF's text layer actually carries, then report coverage honestly: how many target blocks were found, how many are missing, on which page, and which degradation path (no-OCR gap report vs OCR) was used - never guessing text for image-only pages. Trigger on: 扫描件正文抽取, coverage 报告, 缺口报告, 降级路径, scanned PDF without text layer, OCR fallback."
---

# 扫描件正文抽取与缺口报告

> 赛题：buct-20261126-02（阅读解析｜扫描件正文抽取与缺口报告）｜赛道：阅读解析

# scan-coverage-gap-report

从一份混合扫描件（部分页无文本层、存在 1.4° 倾斜与页眉页码干扰）中抽取可读正文，并输出 coverage 报告：找到多少、缺多少、缺在哪一页、用了哪条降级路径；无 OCR 时如实报缺口，不猜测。

## 调用

```bash
python3 src/reproduce.py
```


## 最小调用示例（示意输出，非正式案例结果）

```bash
python3 src/reproduce.py
```

示例输出见 `example/answer.md`（本次运行的真实产物，仅作接口示例，不代表平台正式案例的评分）。

## 运行证据

`example/run.log` 是本次运行的逐字 stdout；`trace/trace.jsonl` 是 ARM 步骤轨迹。
