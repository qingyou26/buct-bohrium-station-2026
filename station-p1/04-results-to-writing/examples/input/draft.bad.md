<!-- EXAMPLE DRAFT (deliberately broken) — synthetic data, not a scored case.
     Five planted defects, one per gate/check:
       1. filler opening sentence + a citation key that is not in refs.bib
       2. an unmarked number ("3 retrieval calls")
       3. a fabricated accuracy (0.935 is nowhere in the evidence index)
       4. a unit error (412 ms instead of 412 s)
       5. a gap paragraph that cites only one of its two supporting works
     Run check_writing.py on it: expect status=fail with these five issues. -->

# Introduction and related work

## 1. Research background

Retrieval-augmented question answering has attracted extensive attention over the past decade [@wang2023] <!--K-01-->. Per-query controllers relax that assumption by choosing a budget at run time [@lee2021] <!--K-02-->.

The controller issues 3 retrieval calls per query.

## 2. Related work

### 2.1 Fixed-budget retrieval

Along this route the budget is a static top-k: gains are reported on open-domain text and recall is tied to the chosen k [@smith2019; @lee2021] <!--K-03-->.

### 2.2 Second-pass reranking

The reranking route buys precision with a second scoring pass [@chen2020], and the two routes differ in where they spend latency rather than in whether they can bound it <!--K-04-->.

## 3. Research gap

Both routes fix the retrieval budget before inference, so a deployment cannot trade latency for accuracy per query [@smith2019; @park2022] <!--G-01-->. Neither route reports accuracy under a hard per-query latency cap, so the cost of the static budget is unmeasured [@lee2021] <!--G-02-->.

## 4. Contributions

- A per-query retrieval controller that chooses the budget at inference time, raising exact-match accuracy from 0.864 to 0.935 on the 500-example held-out split <!--C-01-->

- A controlled comparison of the resulting trade-off: the controller reaches 0.912 accuracy with 412 ms of training time, against 905 s for the slower baseline <!--C-02-->

We attribute the difference between 0.851 and 0.912 mainly to when retrieval happens rather than to model capacity <!--K-09-->. The evaluation covers English inputs only, so the Chinese setting remains untested <!--K-08-->.
