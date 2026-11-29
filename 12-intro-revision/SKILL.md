---
name: review-driven-intro-revision
description: "Repair an introduction in response to reviewer comments: address each comment point by point, mark the exact changed location, rewrite the intro, and deliver a before/after table mapping each comment to location, change, and response. Trigger on: 审稿意见回复, 改引言, reviewer comment response, 修改前后对照表, 回应审稿意见, revise introduction for reviewers."
---

# 审稿意见驱动的引言修补

> 赛题：buct-20261126-12（引言撰写｜审稿意见驱动的引言修补）｜赛道：引言撰写

# review-driven-intro-revision

针对「贡献不清晰」「与已有工作区分不足」两条审稿意见，逐条回应并修补引言，给出修改前后对照表（每条意见 → 改动位置 → 改动内容 → 如何回应）。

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
