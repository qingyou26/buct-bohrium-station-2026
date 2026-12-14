#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — numeric regression checks for statkit.py.

    python3 scripts/selftest.py

Every assertion below is a closed-form or hand-computable reference value, so
the test does not need SciPy. It answers: "are the distribution functions,
test statistics, effect sizes and multiplicity corrections right?" It does NOT
silently skip: a failure prints the expected/actual pair and exits non-zero.

The end-to-end example run is exercised separately:
    python3 scripts/analyze.py --case examples/input/demo-case-two-group.json ...
"""

from __future__ import annotations

import math
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import statkit as s  # noqa: E402

CHECKS = []


def close(name, got, want, tol=1e-6):
    ok = got is not None and abs(got - want) <= tol
    CHECKS.append((name, ok, "got=%r want=%r tol=%r" % (got, want, tol)))


def near(name, got, want, tol=1e-3):
    close(name, got, want, tol)


def truthy(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    # -- distribution functions ------------------------------------------------
    near("normal sf 1.96", s.norm_sf(1.96), 0.024997895, 1e-9)
    close("normal ppf 0.975", s.norm_ppf(0.975), 1.959963984540054, 1e-8)
    near("t two-sided p (t=2, df=10)", s.t_sf_two(2.0, 10), 0.073388034, 1e-6)
    near("t quantile 0.975 df=10", s.t_ppf(0.975, 10), 2.228138852, 1e-6)
    near("chi2 sf 3.841458820694124, df=1", s.chi2_sf(3.841458820694124, 1), 0.05, 1e-9)
    near("F sf(4, 1, 10) = t^2 identity", s.f_sf(4.0, 1.0, 10.0), 0.073388034, 1e-6)
    near("t cdf symmetry", s.t_cdf(0.0, 8), 0.5, 0.0)

    # -- descriptives ----------------------------------------------------------
    vals = [1, 2, 3, 4]
    d = s.describe(vals)
    close("quantile type 7 p=.25", s.quantile(vals, 0.25), 1.75, 1e-12)
    close("IQR of 1..4", s.iqr(vals), 1.5, 1e-12)
    close("mean", d["mean"], 2.5, 1e-12)
    close("sd (n-1)", d["sd"], math.sqrt(5.0 / 3.0), 1e-12)
    close("median", d["median"], 2.5, 1e-12)
    close("n", d["n"], 4, 0)
    close("t-based mean CI", d["ci95_mean"][0],
          2.5 - s.t_ppf(0.975, 3) * math.sqrt(5.0 / 3.0) / 2.0, 1e-12)
    truthy("constant data has undefined skew", s.skewness([5, 5, 5, 5]) is None)

    # -- two-group tests -------------------------------------------------------
    a = [1, 2, 3, 4, 5]
    b = [2, 4, 6, 8, 10]
    tt = s.student_t_test(a, b)
    near("student t statistic", tt["statistic"], -3.0 / math.sqrt(2.5), 1e-9)
    close("student t df", tt["df"], 8, 0)
    near("student t p", tt["p_value"], 0.0943, 5e-4)
    wt = s.welch_t_test(a, b)
    near("welch t statistic", wt["statistic"], -1.897366596, 1e-6)
    near("welch df", wt["df"], 5.882352941, 1e-6)
    truthy("welch p > student p here", wt["p_value"] > tt["p_value"])
    d2 = s.cohens_d([1, 2, 3], [2, 3, 4])
    close("cohen d", d2, -1.0, 1e-12)
    close("hedges g", s.hedges_g([1, 2, 3], [2, 3, 4]), -0.8, 1e-12)
    mw = s.mann_whitney([1, 2, 3], [4, 5, 6])
    close("mann-whitney U1", mw["u1"], 0.0, 0)
    close("mann-whitney exact p", mw["p_value"], 0.1, 1e-12)
    truthy("mann-whitney exact method", mw["p_method"] == "exact_dp")
    close("rank-biserial complete separation", mw["rank_biserial"], -1.0, 1e-12)
    mw_tie = s.mann_whitney([1, 2, 2, 3], [2, 3, 3, 4], permutations=999, seed=7)
    truthy("tied MW uses permutation", mw_tie["p_method"] == "permutation_tie_corrected")
    truthy("tied MW p in (0,1]", 0.0 < mw_tie["p_value"] <= 1.0)

    # -- paired tests ----------------------------------------------------------
    pt = s.paired_t_test([1, 2, 3, 4, 5], [0, 0, 0, 0, 0])
    near("paired t statistic", pt["statistic"], 3.0 / (math.sqrt(2.5) / math.sqrt(5)), 1e-9)
    close("paired df", pt["df"], 4, 0)
    wx = s.wilcoxon_signed_rank([1, 2, 3, 4, 5], [0, 0, 0, 0, 0])
    close("wilcoxon exact p", wx["p_value"], 0.0625, 1e-12)
    close("wilcoxon rank-biserial", wx["rank_biserial"], 1.0, 1e-12)
    truthy("wilcoxon exact method", wx["p_method"] == "exact_dp")

    # -- k-group tests ---------------------------------------------------------
    gs = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    an = s.one_way_anova(gs)
    near("ANOVA F", an["statistic"], 27.0, 1e-9)
    close("ANOVA df1", an["df1"], 2, 0)
    close("ANOVA df2", an["df2"], 6, 0)
    truthy("ANOVA p very small", 0.0005 < an["p_value"] < 0.002, "p=%r" % an["p_value"])
    close("ANOVA eta squared", an["eta_squared"], 0.9, 1e-12)
    close("ANOVA omega squared", an["omega_squared"], 52.0 / 61.0, 1e-12)
    wa = s.welch_anova(gs)
    truthy("welch ANOVA applicable", wa["applicable"])
    near("welch ANOVA df1", wa["df1"], 2.0, 0)
    kw = s.kruskal_wallis(gs)
    near("Kruskal H", kw["statistic"], 7.2, 1e-9)
    close("Kruskal df", kw["df"], 2, 0)
    near("Kruskal p", kw["p_value"], 0.027323722, 1e-4)
    near("epsilon squared", kw["epsilon_squared"], 5.2 / 6.0, 1e-9)
    lev = s.levene(gs)
    close("Levene F for identical spreads", lev["statistic"], 0.0, 1e-12)
    close("Levene p", lev["p_value"], 1.0, 1e-12)
    lev2 = s.levene([[1, 2, 3, 4, 5, 6], [10, 10, 10, 30, 30, 30]])
    truthy("Levene detects unequal spread", lev2["p_value"] < 0.05,
           "p=%r" % lev2["p_value"])

    # -- normality -------------------------------------------------------------
    nd = s.dagostino_pearson([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    truthy("normality applicable n=10", nd["applicable"])
    close("normality p = chi2_sf(K2,2)", nd["p_value"], s.chi2_sf(nd["statistic"], 2), 1e-12)
    truthy("normality requires n>=8", not s.dagostino_pearson([1, 2, 3, 4])["applicable"])
    norm_p = s.dagostino_pearson([-1.2, -0.7, -0.5, -0.2, -0.1, 0.1, 0.2, 0.4,
                                  0.6, 0.9, 1.1, 1.4])["p_value"]
    truthy("near-normal sample not rejected", norm_p > 0.05, "p=%r" % norm_p)

    # -- correlation and contingency ------------------------------------------
    pr = s.pearson_r([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
    close("pearson perfect r", pr["r"], 1.0, 1e-12)
    close("pearson t for perfect r -> 0 p", pr["p_value"], 0.0, 1e-12)
    sp = s.spearman_rho([1, 2, 3, 4, 5], [1, 4, 9, 16, 25])
    close("spearman monotone perfect rho", sp["rho"], 1.0, 1e-12)
    cs = s.chi_square_independence([[10, 20], [30, 40]])
    near("chi-square statistic", cs["statistic"], 0.79365079365, 1e-9)
    close("chi-square df", cs["df"], 1, 0)
    near("cramers V", cs["cramers_v"], math.sqrt(0.79365079365 / 100.0), 1e-9)
    fe = s.fisher_exact_2x2([[3, 1], [1, 3]])
    close("fisher exact 3,1;1,3", fe["p_value"], 34.0 / 70.0, 1e-12)

    # -- multiplicity ----------------------------------------------------------
    pv = [0.01, 0.04, 0.03]
    bon = s.p_adjust(pv, "bonferroni")
    close("bonferroni", bon[1], 0.12, 1e-12)
    holm = s.p_adjust(pv, "holm")
    close("holm p1", holm[0], 0.03, 1e-12)
    close("holm p2", holm[1], 0.06, 1e-12)
    close("holm p3", holm[2], 0.06, 1e-12)
    bh = s.p_adjust(pv, "fdr_bh")
    close("BH p1", bh[0], 0.03, 1e-12)
    close("BH p2", bh[1], 0.04, 1e-12)
    close("BH p3", bh[2], 0.04, 1e-12)
    truthy("p_adjust keeps None", s.p_adjust([None, 0.02], "holm")[0] is None)

    # -- bootstrap determinism -------------------------------------------------
    c1 = s.bootstrap_cohens_d_ci([1, 2, 3, 4, 5], [2, 3, 4, 5, 6], B=200, seed=11)
    c2 = s.bootstrap_cohens_d_ci([1, 2, 3, 4, 5], [2, 3, 4, 5, 6], B=200, seed=11)
    truthy("bootstrap deterministic", c1["ci95"] == c2["ci95"])
    truthy("bootstrap CI orders low <= high", c1["ci95"][0] <= c1["ci95"][1])

    # -- report ----------------------------------------------------------------
    failed = [name for name, ok, _ in CHECKS if not ok]
    for name, ok, detail in CHECKS:
        if not ok:
            print("FAIL  %-38s %s" % (name, detail))
    print("statkit checks: %d, failed: %d" % (len(CHECKS), len(failed)))
    if failed:
        print("SELFTEST FAILED:", ", ".join(failed))
        return 1
    print("SELFTEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
