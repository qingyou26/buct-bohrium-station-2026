# LaTeX 排版｜参考文献 bib 与正文同步

> 玻尔校园挑战赛·北京化工大学分站｜赛道：LaTeX 排版｜题号 buct-20261126-27

**输入说明（必读）**：题面只说"给定一段正文与一个 .bib 文件"，**没有随题给出正文与 bib**。第 1、2 节的正文片段与 bib 文件是按题面规格（5 处 cite 命令、6 个引用键、3 处键错误、2 条缺失条目）自建的 **fixture**，**不是题面原文**；bib 里的作者、题名、期刊、卷、页全部是**占位元数据，不是真实文献**，不得直接引用，正式投稿必须替换为真实检索结果。第 3–6 节只对该 fixture 负责。

**验证边界**：本机没有 LaTeX 编译器和 BibTeX/Biber。全文只声称"结构与命令自洽"——正文每条 cite 都能在 bib 里找到同名键、bib 内键不重复、条目数与正文声明的条数一致，这些由 `execution/results/checks.json` 的静态检查逐条保证；**没有编译过，也没有跑过 bibtex，不声称"编译通过"或"参考文献已正确生成"**。

## 1. 示例输入（fixture：正文片段）

正文是"PVDF 超滤膜亲水化改性"文献综述节选，共 5 处 cite 命令、6 个引用键（第 2 段的命令一次引两条）：

```latex
% ===== 示例输入（fixture）：正文片段，5 处 cite 命令 / 6 个引用键 =====
\section{PVDF 超滤膜亲水化改性的研究进展}

超滤膜的亲水化改性主要包括表面涂覆、表面接枝与共混三条路线~\cite{zhang2021}。
其中共混改性因工艺简单、改性剂在铸膜液中分散均匀，是工程上应用最广的一条~\cite{li2019}。

PVP 同时充当致孔剂与亲水组分，其添加量对膜孔结构与通量恢复率的影响已有较多报道~\cite{wang2021,chen2018}。

在长期运行方面，多数研究只报道 24~h 内的通量衰减~\cite{liu2022}，缺少跨月尺度的污染行为数据~\cite{sun2023}。
% ===== fixture 正文结束 =====
```

| 引用处 | 位置锚点 | 正文键 | 在 fixture bib 中的状态 |
|---|---|---|---|
| 第 1 处 | 三条路线 | zhang2021 | 键错：bib 键写作 zhang2020 |
| 第 2 处 | 应用最广 | li2019 | 正确（唯一能解析的一处） |
| 第 3 处 | 较多报道（同一条命令引两个键） | wang2021、chen2018 | wang2021 键错（bib 键 wang2020a）；chen2018 无条目 |
| 第 4 处 | 通量衰减 | liu2022 | 键错：bib 键写作 liu_2022（多了下划线） |
| 第 5 处 | 跨月尺度 | sun2023 | 无条目 |

## 2. 示例输入（fixture：.bib 文件）

```bibtex
（以下 5 条为 fixture 占位条目：作者、题名、期刊、卷、页均为演示值，不是真实文献）

@article{zhang2020,
  author  = {Zhang, Wei and Li, Na},
  title   = {Hydrophilic modification routes for ultrafiltration membranes: a review},
  journal = {Journal of Membrane Science},
  year    = {2021},
  volume  = {618},
  pages   = {118--132},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{li2019,
  author  = {Li, Ming and Zhao, Hui},
  title   = {Blend modification of PVDF membranes with PVP: phase inversion kinetics},
  journal = {Journal of Membrane Science},
  year    = {2019},
  volume  = {572},
  pages   = {301--312},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{wang2020a,
  author  = {Wang, Lei and Chen, Jing},
  title   = {Effect of PVP content on pore structure and permeability of PVDF membranes},
  journal = {Desalination},
  year    = {2021},
  volume  = {498},
  pages   = {114--126},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{liu_2022,
  author  = {Liu, Yang and Sun, Peng},
  title   = {Flux decline of ultrafiltration membranes in long-term operation},
  journal = {Water Research},
  year    = {2022},
  volume  = {210},
  pages   = {117--129},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{zhao2017,
  author  = {Zhao, Hui and Ma, Lin},
  title   = {Surface grafting of zwitterionic polymers onto PVDF membranes},
  journal = {Journal of Membrane Science},
  year    = {2017},
  volume  = {541},
  pages   = {225--234},
  note    = {fixture 占位条目，元数据非真实文献}
}
```

fixture bib 共 **5 条**条目，正文需要 **6 个**键，缺口 2 条；3 条条目的键与正文对不上（zhang2020、wang2020a、liu_2022），条目 content 本身没错，错的是键。

## 3. 修正后的 bib 片段

修复策略（三条，逐条可核）：

1. **以正文为准**：正文是引用意图的载体，键以正文写下的作者姓 + 年份为规范形式；bib 键向正文靠拢，条目内容不动（3 处键错误只改键，不改作者、题名、年卷页）。
2. **补命名空间**：修正后全部键统一加 `ch3:` 章号前缀（本章第 3 章），避免与其它章的 bib 合并时撞名；正文引用同步改成带前缀的键——这就是"bib 与正文同步"。
3. **补 2 条缺失条目**：chen2018、sun2023 在 fixture bib 里完全没有条目，按正文语义补录（占位元数据），并加 `note` 字段标注。

修正后 **7 条 = fixture 5 条 + 补录 2 条**，键互不重复：

```bibtex
（以下 7 条为修正后的占位条目：键已与正文对齐并统一 ch3: 前缀，元数据仍为演示值）

@article{ch3:zhang2021,
  author  = {Zhang, Wei and Li, Na},
  title   = {Hydrophilic modification routes for ultrafiltration membranes: a review},
  journal = {Journal of Membrane Science},
  year    = {2021},
  volume  = {618},
  pages   = {118--132},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{ch3:li2019,
  author  = {Li, Ming and Zhao, Hui},
  title   = {Blend modification of PVDF membranes with PVP: phase inversion kinetics},
  journal = {Journal of Membrane Science},
  year    = {2019},
  volume  = {572},
  pages   = {301--312},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{ch3:wang2021,
  author  = {Wang, Lei and Chen, Jing},
  title   = {Effect of PVP content on pore structure and permeability of PVDF membranes},
  journal = {Desalination},
  year    = {2021},
  volume  = {498},
  pages   = {114--126},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{ch3:chen2018,
  author  = {Chen, Jing and Xu, Rui},
  title   = {Membrane fouling and chemical cleaning in PVDF ultrafiltration},
  journal = {Separation and Purification Technology},
  year    = {2018},
  volume  = {203},
  pages   = {233--244},
  note    = {fixture 补录占位条目，元数据非真实文献}
}

@article{ch3:liu2022,
  author  = {Liu, Yang and Sun, Peng},
  title   = {Flux decline of ultrafiltration membranes in long-term operation},
  journal = {Water Research},
  year    = {2022},
  volume  = {210},
  pages   = {117--129},
  note    = {fixture 占位条目，元数据非真实文献}
}

@article{ch3:sun2023,
  author  = {Sun, Peng and Liu, Yang},
  title   = {Cross-month fouling behaviour of PVDF ultrafiltration membranes},
  journal = {Water Research},
  year    = {2023},
  volume  = {231},
  pages   = {119--131},
  note    = {fixture 补录占位条目，元数据非真实文献}
}

@article{ch3:zhao2017,
  author  = {Zhao, Hui and Ma, Lin},
  title   = {Surface grafting of zwitterionic polymers onto PVDF membranes},
  journal = {Journal of Membrane Science},
  year    = {2017},
  volume  = {541},
  pages   = {225--234},
  note    = {fixture 占位条目，元数据非真实文献}
}
```

对账：`zhang2021 / li2019 / wang2021 / chen2018 / liu2022 / sun2023` 6 个被正文引用的键全部在列；`zhao2017` 是 fixture 里就存在、正文未引用的条目，保留但标注为"未被引用"，投稿前应删除或补引。

## 4. 正文同步（修正后）

正文与 bib 的键必须同名，所以键改名后正文同步修改。5 处 cite 命令、6 个键，与第 3 节的 7 条 bib 一一对上；编号与段落次序与 fixture 完全一致，只改键名：

```latex
% ===== 修正后正文：5 处 cite 命令，6 个键全部命中第 3 节 bib =====
\section{PVDF 超滤膜亲水化改性的研究进展}

超滤膜的亲水化改性主要包括表面涂覆、表面接枝与共混三条路线~\cite{ch3:zhang2021}。
其中共混改性因工艺简单、改性剂在铸膜液中分散均匀，是工程上应用最广的一条~\cite{ch3:li2019}。

PVP 同时充当致孔剂与亲水组分，其添加量对膜孔结构与通量恢复率的影响已有较多报道~\cite{ch3:wang2021, ch3:chen2018}。

在长期运行方面，多数研究只报道 24~h 内的通量衰减~\cite{ch3:liu2022}，缺少跨月尺度的污染行为数据~\cite{ch3:sun2023}。
% ===== 修正后正文结束 =====
```

## 5. 引用映射表（正文键 → bib 键 → 条目）

| # | 引用处 | 正文键（fixture） | fixture bib 键 | 修正后 bib 键 | 条目（第一作者·年份·主题） | 结论 |
|---|---|---|---|---|---|---|
| 1 | 第 1 段（三条路线） | zhang2021 | zhang2020 | ch3:zhang2021 | Zhang 2021，超滤膜亲水化改性的三条路线综述 | 键错误：bib 键年份写成 2020，条目 year 字段却是 2021，键与条目自相矛盾 |
| 2 | 第 1 段（应用最广） | li2019 | li2019 | ch3:li2019 | Li 2019，PVP 共混改性与相转化动力学 | 键正确，只补 ch3: 命名空间前缀 |
| 3 | 第 2 段（较多报道） | wang2021 | wang2020a | ch3:wang2021 | Wang 2021，PVP 含量对孔结构与渗透性的影响 | 键错误：bib 用了带字母后缀的旧键 wang2020a，与正文 wang2021 不同名 |
| 4 | 第 2 段（较多报道，同一条命令） | chen2018 | 无条目 | ch3:chen2018 | Chen 2018，PVDF 超滤膜的污染与化学清洗 | 缺条目：bib 里没有 chen2018，引用会排版成 "?"，需补录 |
| 5 | 第 3 段（通量衰减） | liu2022 | liu_2022 | ch3:liu2022 | Liu 2022，长期运行中的通量衰减 | 键错误：bib 用下划线 liu_2022，正文无下划线，两键不相等 |
| 6 | 第 3 段（跨月尺度） | sun2023 | 无条目 | ch3:sun2023 | Sun 2023，跨月尺度的污染行为 | 缺条目：bib 里没有 sun2023，需补录 |

映射结论：6 个正文键 → 6 个修正后 bib 键，逐一对应且都指向第 3 节存在的条目；其中 3 个是"只改键、条目不动"，2 个是"新增条目"，1 个（li2019）只加前缀。另有 fixture 里的 zhao2017 未被正文引用。

## 6. 问题清单

| 编号 | 类型 | 位置 | fixture 现状 | 修法 | 依据 |
|---|---|---|---|---|---|
| P1 | 键错误 | 正文第 1 段第 1 处（三条路线） | bib 键 zhang2020，条目 year = 2021 | 改 bib 键 zhang2020 → ch3:zhang2021，正文同步 | 键是 cite 与 bib 之间唯一的连接；键不同名就是 Reference undefined，且旧键的年份与条目 year 矛盾，说明键是手写笔误 |
| P2 | 键错误 | 正文第 2 段（较多报道） | bib 键 wang2020a | 改 bib 键 wang2020a → ch3:wang2021，正文同步 | 带 a/b/c 后缀的键常见于同一作者同年多篇；此处条目 year = 2021，后缀式旧键与实际年份不符 |
| P3 | 键错误 | 正文第 3 段（通量衰减） | bib 键 liu_2022（多一个下划线） | 改 bib 键 liu_2022 → ch3:liu2022，正文同步 | 下划线是 Word 自动更正/手工敲键的典型残留；两键字面不同即视为两个不同条目，cite 解析不到 |
| P4 | 条目缺失 | 正文第 2 段（较多报道） | bib 中无 chen2018 条目 | 补录 ch3:chen2018 一条（作者、题名、期刊、年、卷、页、note） | 正文引用了 bib 里不存在的键，BibTeX 只报 warning 并在正文排版成 "?"，参考文献表里整条缺失 |
| P5 | 条目缺失 | 正文第 3 段（跨月尺度） | bib 中无 sun2023 条目 | 补录 ch3:sun2023 一条（作者、题名、期刊、年、卷、页、note） | 同 P4；缺条目比键错误更隐蔽——键错误至少还能在 bib 里搜到相近条目 |

5 条记录 = **3 处键错误（P1–P3）+ 2 条缺失（P4–P5）**，与题面的 3 + 2 严格对应。另有 1 条治理建议不入清单：fixture 里的 zhao2017 未被任何正文引用，投稿前应删除该条目或补上引用，否则参考文献表会出现"列了但没引"的条目。

## 7. 静态检查

| 检查 id | 断言 | 观测 |
|---|---|---|
| cites_5 | 修正后正文的 cite 命令数 = 5 | 5 |
| cite_keys_resolve | 5 处命令逐条写死：锚点 + 目标键 + 该键在修正后 bib 中确有条目；另加白名单断言，不存在指向 ch3: 之外的未知键 | 6/6 模式命中 |
| bib_entries_7 | 修正后 bib 条目数 = 7（5 + 补录 2） | 7 |
| bibkey_unique | 不存在同名 bib 键重复出现 | 0 次重复 |
| problem_rows_5 | 问题清单 5 条（3 键错误 + 2 缺条目） | 5 |
| records_ok | P1–P3 各记录"旧键 → 新键"，P4–P5 各记录"补录的键" | 5/5 命中 |

这 6 项检查跑在 `src/reproduce.py` 里，结果写入 `execution/results/checks.json`。3 组负向对照必须被对应检查捕获，否则构建判定失败：把某处正文键改回旧键（zhang2020，bundle 解析不到）、往 bib 里追加第 8 条条目（条目数与声明不符）、把 zhao2017 的键改成已有的 sun2023（同键重复）。

## 8. 限制

- **本机没有 LaTeX 编译器，也没有 BibTeX/Biber**：未实际编译、未实际跑 bibtex。只声称"正文键与 bib 键逐一对应、bib 键不重复、条目数与声明一致"，这些由静态检查保证，**不构成编译通过或参考文献已正确生成的证据**。真正的同步还要靠编译日志里的 `Citation ... undefined` / `There were undefined references` 复查。
- fixture 的正文与 bib 均为按题面规格自造的样例：**作者、题名、期刊、卷、页全部是占位元数据，不是真实文献**，不得作为引用来源；换真实材料需按第 5、6 节同一流程重做。
- 修复方向选择"以正文为准、改 bib 键"：若期刊要求以 bib 键为准（例如文献管理软件导出的键），则应反向改正文 5 处 cite，映射表方向不变、改的列不同。
- 未涉及 BibTeX 与 Biber 的差异（`@article` 的 `journal` / `journaltitle` 字段、`date` 字段、UTF-8 排序）、未涉及 `\bibliographystyle`（GB/T 7714、unsrt、plain 等样式）以及 `.bbl` 内容；也未检查重复条目的语义去重（同一条文献两条不同键）——本 fixture 不存在该情况。
- 键加 `ch3:` 命名空间前缀是为跨章合并 bib 服务的；若期刊投稿要求单文件 bib 且不接受冒号，可退化为 `zhang2021` 这类无前缀键，此时 6 项检查的命名空间白名单需同步放宽。
