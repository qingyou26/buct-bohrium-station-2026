# 润色前后逐句对照

共 6 段，改动 5 段（另有 1 段只记 KEEP），平均改动率 0.27，英文中位 0.31

标记：`[-删除-]` `{+新增+}`；改动率 = 1 − 词级相似度（中文按字、英文按词），越接近 0 越接近最小编辑。

| 段号 | 改动率 | 修改项 | 标记 |
|-|-|-|-|
| p001-s01 | 0.00 | 1 | - |
| p001-s02 | 0.36 | 2 | - |
| p001-s03 | 0.31 | 1 | - |
| p001-s04 | 0.02 | 2 | - |
| p001-s05 | 0.62 | 2 | - |
| p001-s06 | 0.29 | 3 | - |

### p001-s01 · 改动率 0.00

- 原文：In recent years, the removal of methylene blue by photocatalytic films has attracted increasing attention [4].
- 改文：In recent years, the removal of methylene blue by photocatalytic films has attracted increasing attention [4].
- 差异：`In recent years, the removal of methylene blue by photocatalytic films has attracted increasing attention [4].`
- 修改项：
  - `KEEP` has attracted increasing attention → has attracted increasing attention —— 空话开场，但删去后摘要失去研究动机句；原文未给出研究缺口证据，凭空补写会引入新事实，故保留原文并列 uncertainty U1

### p001-s02 · 改动率 0.36

- 原文：It is worth noting that the films was deposited by a simple spin-coating method.
- 改文：The films were deposited by a simple spin-coating method.
- 差异：`[-It is worth noting that the-]{+The+} films[- was-]{+ were+} deposited by a simple spin-coating method.`
- 修改项：
  - `VAG` It is worth noting that → （空） —— 纯提醒语，删去后命题不变；句子的信息全部保留，只减少了阅读负担
  - `GRA` the films was deposited → the films were deposited —— 主谓一致：复数主语 films 需要 were；时态保持方法描述所需的过去时

### p001-s03 · 改动率 0.31

- 原文：The implementation of the calcination process was conducted at 500 °C for 2 h in air.
- 改文：The films were calcined at 500 °C for 2 h in air.
- 差异：`The[- implementation of the calcination process was conducted-]{+ films were calcined+} at 500 °C for 2 h in air.`
- 修改项：
  - `NOM` The implementation of the calcination process was conducted → The films were calcined —— 轻动词+名词化还原为动词 calcine；施事取自上一句的 films，条件 500 °C / 2 h / air 原样保留

### p001-s04 · 改动率 0.02

- 原文：After 60 min of irradiation, the removal efficiency increased from 41.2 % to 78.4 %, therefore the film is very stable.
- 改文：After 60 min of irradiation, the removal efficiency increased from 41.2 % to 78.4 %, therefore the film is stable.
- 差异：`After 60 min of irradiation, the removal efficiency increased from 41.2 % to 78.4 %, therefore the film is[- very-] stable.`
- 修改项：
  - `VAG` the film is very stable → the film is stable —— very 是无标度程度副词，删去不改变“稳定”这一主张；稳定性本身缺循环数据，见 uncertainty U2
  - `KEEP` therefore → therefore —— therefore 把单点效率提升当作稳定性证据，推理不足；改成 indicates 会削弱主张强度、属于改动主张，故保留原文并标 U2

### p001-s05 · 改动率 0.62

- 原文：We think the film maybe has great potential in wastewater treatment.
- 改文：The film may be suitable for wastewater treatment.
- 差异：`[-We think the-]{+The+} film[- maybe has great potential in-]{+ may be suitable for+} wastewater treatment.`
- 修改项：
  - `VAG` We think the film maybe has great potential in → The film may be suitable for —— 去人称评价框架 We think 与宣传化短语 great potential；maybe→may 同为 1 级限定，不确定度不变
  - `PAS` We think → （空） —— Methods/Results 段不出现“我们认为”式主观框架，主语回到研究对象 film

### p001-s06 · 改动率 0.29

- 原文：The film was characterized by XRD (X-ray diffraction) and the results of XRD showed that the anatase phase was retained (Fig. 2a).
- 改文：X-ray diffraction (XRD) showed that the anatase phase was retained (Fig. 2a).
- 差异：`[-The film was characterized by XRD (-]X-ray diffraction{+ (XRD+})[- and the results of XRD-] showed that the anatase phase was retained (Fig. 2a).`
- 修改项：
  - `CONS` XRD (X-ray diffraction) → X-ray diffraction (XRD) —— 缩写首次出现应先全称后缩写；术语表 T3 锁定为 X-ray diffraction (XRD)
  - `PAS` The film was characterized by → （空） —— 被动“was characterized by”把方法抬成主语；XRD 直接作主语更短，且未丢失表征手段信息
  - `NOM` and the results of XRD showed → showed —— the results of XRD showed 是名词化冗余，与前半句重复；压缩后主动词仍是 showed，限定强度不变
