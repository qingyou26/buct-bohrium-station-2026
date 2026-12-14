#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stats_core.py — descriptive and inferential statistics, stdlib only.

Implemented: quantiles, descriptive stats, skewness, IQR outliers, Welch t-test,
Mann-Whitney U (exact without ties when n1 <= 12 and n2 <= 50, otherwise normal
approximation with tie correction), Brown-Forsythe/Levene test, one-way ANOVA,
Welch ANOVA, Pearson correlation, Holm correction. Student-t and F tail
probabilities use the regularized incomplete beta function.

No external dependencies. Every function returns plain JSON-safe dicts.
"""

from __future__ import annotations

import math

from common import round_sig

# --------------------------------------------------------------------------
# probability helpers
# --------------------------------------------------------------------------

def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (Lentz's method)."""
    maxit = 300
    eps = 3.0e-14
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    if a <= 0 or b <= 0:
        return float("nan")
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    bt = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def student_t_two_sided_p(t: float, df: float) -> float:
    if df <= 0:
        return float("nan")
    x = df / (df + t * t)
    p = betainc(df / 2.0, 0.5, x)
    return min(1.0, max(0.0, p))


def f_sf(f: float, df1: float, df2: float) -> float:
    """Upper-tail probability P(F >= f)."""
    if f <= 0:
        return 1.0
    if df1 <= 0 or df2 <= 0:
        return float("nan")
    x = df2 / (df2 + df1 * f)
    p = betainc(df2 / 2.0, df1 / 2.0, x)
    return min(1.0, max(0.0, p))


def normal_two_sided_p(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


# --------------------------------------------------------------------------
# descriptive statistics
# --------------------------------------------------------------------------

def mean(values):
    return sum(values) / len(values) if values else None


def quantile(sorted_values, q):
    """Linear-interpolation quantile (numpy default) on pre-sorted values."""
    n = len(sorted_values)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_values[0])
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_values[lo])
    frac = pos - lo
    return float(sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac)


def sample_sd(values):
    n = len(values)
    if n < 2:
        return None
    m = mean(values)
    return math.sqrt(sum((x - m) ** 2 for x in values) / (n - 1))


def skewness(values):
    """Adjusted Fisher-Pearson sample skewness (n > 2)."""
    n = len(values)
    if n < 3:
        return None
    m = mean(values)
    m2 = sum((x - m) ** 2 for x in values) / n
    if m2 == 0:
        return 0.0
    m3 = sum((x - m) ** 3 for x in values) / n
    g1 = m3 / (m2 ** 1.5)
    return math.sqrt(n * (n - 1)) / (n - 2) * g1


def describe(values):
    """Descriptive statistics for a list of non-missing floats."""
    n = len(values)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "min": None, "q1": None,
                "median": None, "q3": None, "max": None, "iqr": None,
                "skewness": None}
    s = sorted(values)
    q1 = quantile(s, 0.25)
    q3 = quantile(s, 0.75)
    return {
        "n": n,
        "mean": round_sig(mean(s)),
        "sd": round_sig(sample_sd(s)),
        "min": round_sig(s[0]),
        "q1": round_sig(q1),
        "median": round_sig(quantile(s, 0.5)),
        "q3": round_sig(q3),
        "max": round_sig(s[-1]),
        "iqr": round_sig(q3 - q1),
        "skewness": round_sig(skewness(s)),
    }


def outlier_bounds(values):
    """Tukey fences from the 1.5*IQR rule. Returns None if n < 4 or IQR == 0."""
    if len(values) < 4:
        return None
    s = sorted(values)
    q1 = quantile(s, 0.25)
    q3 = quantile(s, 0.75)
    iqr = q3 - q1
    if iqr == 0:
        return None
    return {"lower": round_sig(q1 - 1.5 * iqr), "upper": round_sig(q3 + 1.5 * iqr),
            "q1": round_sig(q1), "q3": round_sig(q3), "iqr": round_sig(iqr)}


# --------------------------------------------------------------------------
# two-group tests
# --------------------------------------------------------------------------

def welch_ttest(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    m1, m2 = mean(a), mean(b)
    v1 = sum((x - m1) ** 2 for x in a) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in b) / (n2 - 1)
    se2 = v1 / n1 + v2 / n2
    if se2 <= 0:
        return None
    t = (m1 - m2) / math.sqrt(se2)
    denom = (v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1)
    if denom <= 0:
        return None
    df = se2 ** 2 / denom
    pooled_var = ((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2)
    d = (m1 - m2) / math.sqrt(pooled_var) if pooled_var > 0 else None
    return {
        "method": "welch_t",
        "t": round_sig(t),
        "df": round_sig(df),
        "p": round_sig(student_t_two_sided_p(t, df)),
        "mean_diff": round_sig(m1 - m2),
        "cohens_d": round_sig(d),
    }


def _ranks(values):
    """Return (ranks, tie_sizes) using average ranks for ties."""
    indexed = sorted(enumerate(values), key=lambda kv: kv[1])
    ranks = [0.0] * len(values)
    tie_sizes = []
    i = 0
    n = len(indexed)
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[indexed[k][0]] = avg
        tie_sizes.append(j - i + 1)
        i = j + 1
    return ranks, tie_sizes


def _mann_whitney_exact_p(n1, n2, u):
    """Exact two-sided p for U when there are no ties (subset-rank DP)."""
    n = n1 + n2
    # dp[k][s] = number of ways to choose k ranks (from 1..n) summing to s
    max_s = n1 * (2 * n - n1 + 1) // 2
    dp = [[0] * (max_s + 1) for _ in range(n1 + 1)]
    dp[0][0] = 1
    for r in range(1, n + 1):
        for k in range(min(r, n1), 0, -1):
            prev = dp[k - 1]
            row = dp[k]
            for s in range(max_s, r - 1, -1):
                if prev[s - r]:
                    row[s] += prev[s - r]
    total = math.comb(n, n1)
    min_sum = n1 * (n1 + 1) // 2
    u_max = n1 * n2
    # lower tail: U <= u  <=> rank sum <= min_sum + u
    lower = sum(dp[n1][s] for s in range(min_sum, min_sum + u + 1))
    upper = sum(dp[n1][s] for s in range(min_sum + u, min_sum + u_max + 1))
    p = 2.0 * min(lower, upper) / total
    return min(1.0, p)


def mann_whitney(a, b):
    n1, n2 = len(a), len(b)
    if n1 < 1 or n2 < 1:
        return None
    # put the smaller group first (U is symmetric under swapping)
    if n1 > n2:
        a, b = b, a
        n1, n2 = n2, n1
    pooled = list(a) + list(b)
    ranks, tie_sizes = _ranks(pooled)
    r1 = sum(ranks[:n1])
    u1 = r1 - n1 * (n1 + 1) / 2.0
    has_ties = any(t > 1 for t in tie_sizes)
    result = {"u": round_sig(u1), "n1": n1, "n2": n2}
    if not has_ties and n1 <= 12 and n2 <= 50:
        p = _mann_whitney_exact_p(n1, n2, int(round(u1)))
        result.update({"method": "mann_whitney_exact", "p": round_sig(p)})
        return result
    n = n1 + n2
    mu = n1 * n2 / 2.0
    var = n1 * n2 / 12.0 * ((n + 1) - sum(t ** 3 - t for t in tie_sizes) / (n * (n - 1)))
    if var <= 0:
        return None
    # continuity correction toward the mean
    corr = 0.5 if u1 < mu else -0.5
    z = (u1 - mu + corr) / math.sqrt(var)
    result.update({
        "method": "mann_whitney_normal_approx",
        "z": round_sig(z),
        "p": round_sig(normal_two_sided_p(z)),
        "ties_present": has_ties,
    })
    return result


# --------------------------------------------------------------------------
# multi-group tests
# --------------------------------------------------------------------------

def one_way_anova(groups):
    """groups: list of lists of floats. Returns ANOVA table or None."""
    groups = [g for g in groups if len(g) > 0]
    k = len(groups)
    if k < 2 or any(len(g) < 1 for g in groups):
        return None
    n = sum(len(g) for g in groups)
    if n <= k or k < 2:
        return None
    grand = mean([v for g in groups for v in g])
    ss_between = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_within = sum(sum((x - mean(g)) ** 2 for x in g) for g in groups)
    df1, df2 = k - 1, n - k
    if df2 <= 0 or ss_within <= 0:
        return None
    f = (ss_between / df1) / (ss_within / df2)
    return {
        "method": "one_way_anova",
        "f": round_sig(f),
        "df1": df1,
        "df2": df2,
        "p": round_sig(f_sf(f, df1, df2)),
        "eta_squared": round_sig(ss_between / (ss_between + ss_within)),
    }


def levene_brown_forsythe(groups):
    """Brown-Forsythe test (ANOVA on |x - group median|)."""
    groups = [g for g in groups if len(g) > 0]
    if len(groups) < 2 or any(len(g) < 2 for g in groups):
        return None
    z_groups = [[abs(x - quantile(sorted(g), 0.5)) for x in g] for g in groups]
    res = one_way_anova(z_groups)
    if res is None:
        return None
    return {"method": "brown_forsythe_levene", "f": res["f"], "df1": res["df1"],
            "df2": res["df2"], "p": res["p"]}


def welch_anova(groups):
    """Welch's one-way ANOVA (unequal-variance robust omnibus test)."""
    groups = [g for g in groups if len(g) > 0]
    k = len(groups)
    if k < 2 or any(len(g) < 2 for g in groups):
        return None
    ns = [len(g) for g in groups]
    means = [mean(g) for g in groups]
    variances = [sum((x - m) ** 2 for x in g) / (n - 1)
                 for g, m, n in zip(groups, means, ns)]
    if any(v <= 0 for v in variances):
        return None
    w = [n / v for n, v in zip(ns, variances)]
    wsum = sum(w)
    xbar = sum(wi * mi for wi, mi in zip(w, means)) / wsum
    a = sum(wi * (mi - xbar) ** 2 for wi, mi in zip(w, means)) / (k - 1)
    tmp = sum((1 - wi / wsum) ** 2 / (n - 1) for wi, n in zip(w, ns))
    if tmp <= 0:
        return None
    b = 1 + (2 * (k - 2) / (k * k - 1)) * tmp
    f = a / b
    df2 = (k * k - 1) / (3 * tmp)
    return {"method": "welch_anova", "f": round_sig(f), "df1": k - 1,
            "df2": round_sig(df2),
            "p": round_sig(f_sf(f, k - 1, df2))}


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = mean(x), mean(y)
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        p = 0.0
    else:
        t = r * math.sqrt((n - 2) / (1 - r * r))
        p = student_t_two_sided_p(t, n - 2)
    return {"r": round_sig(r), "n": n, "p": round_sig(p), "method": "pearson"}


def holm(pvalues):
    """Holm-Bonferroni adjusted p-values, preserving original order."""
    m = len(pvalues)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: (float("inf") if pvalues[i] is None else pvalues[i]))
    adjusted = [None] * m
    running = 0.0
    for rank, idx in enumerate(order):
        p = pvalues[idx]
        if p is None:
            continue
        val = min(1.0, float(p) * (m - rank))
        running = max(running, val)
        adjusted[idx] = round_sig(running)
    return adjusted
