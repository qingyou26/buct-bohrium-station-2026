---
name: methods-condensation
description: "Compress a verbose experimental methods paragraph to a hard limit while keeping every parameter (concentration, temperature, duration, instrument, statistics) a reader needs to reproduce the experiment. Trigger on: 压缩方法段, condense methods, 方法段超字数, cut a methods section to N words, 保留参数压缩."
---

# 方法段压缩到 300 词

> 赛题：buct-20261126-09（方法撰写｜方法段压缩到 300 词）｜赛道：方法撰写

# methods-condensation

把一段冗长的实验方法压缩到 300 词以内，同时保留全部关键参数（浓度、温度、时长、仪器、统计方法），删除冗余修饰。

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
