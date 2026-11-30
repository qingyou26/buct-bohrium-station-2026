<!-- EXAMPLE DRAFT (clean) — synthetic data, not a scored case.
     Every number carries a claim marker; every claim resolves to the ledger. -->

# Introduction and related work

## 1. Research background

Fixed-budget retrieval keeps answer latency predictable because the number of retrieved passages is chosen before any query arrives [@smith2019] <!--K-01-->. Per-query controllers relax that assumption by choosing a budget at run time, but they are trained and evaluated per dataset, so the controller does not transfer for free [@lee2021] <!--K-02-->. What remains unresolved is not whether the budget can adapt, but whether adaptation stays inside a hard per-query latency cap.

## 2. Related work

### 2.1 Fixed-budget retrieval

Along this route the budget is a static top-k: gains are reported on open-domain text and recall is tied to the chosen k [@smith2019; @lee2021] <!--K-03-->.

### 2.2 Second-pass reranking

The reranking route buys precision with a second scoring pass [@chen2020], and the two routes differ in where they spend latency rather than in whether they can bound it [@park2022] <!--K-04-->.

## 3. Research gap

Both routes fix the retrieval budget before inference, so a deployment cannot trade latency for accuracy per query [@smith2019; @park2022] <!--G-01-->. Neither route reports accuracy under a hard per-query latency cap, so the cost of the static budget is unmeasured [@lee2021; @chen2020] <!--G-02-->.

## 4. Contributions

- A per-query retrieval controller that chooses the budget at inference time, raising exact-match accuracy from 0.864 to 0.912 on the 500-example held-out split, where removing the retrieval stage drops accuracy to 0.851 and removing reranking alone leaves 0.883 <!--C-01-->

- A controlled comparison of the resulting trade-off: the controller reaches 0.912 accuracy with 412 s of training time, against 905 s for the slower baseline <!--C-02-->

We attribute the difference between 0.851 and 0.912 mainly to when retrieval happens rather than to model capacity <!--K-09-->. The evaluation covers English inputs only, so the Chinese setting remains untested <!--K-08-->.
