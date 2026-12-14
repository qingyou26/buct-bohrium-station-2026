#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""statkit.py — a dependency-free statistics toolkit for the P2 stat-analysis Skill.

Design goals
------------
1. No third-party dependency. The evaluation runtime lists "scientific-python" as
   a resource, but many sandboxes do not have SciPy installed. Every number this
   Skill reports must be reproducible with the Python standard library alone.
2. Every function returns a plain dict with both the statistic and the metadata
   needed to audit it (n, df, method, direction, alpha, seed, B ...).
3. Determinism: bootstrap and permutation helpers take an explicit seed.
4. Honest edges: undefined quantities return None and a reason instead of a
   silent 0 or NaN.

What is implemented
-------------------
Descriptives : n, mean, SD (n-1), SE, median, quartiles (R type 7), IQR, min,
               max, skewness (bias-corrected G1), kurtosis (bias-corrected G2),
               t-based 95% CI of the mean.
Normality    : D'Agostino-Pearson omnibus K^2 (n >= 8). Shapiro-Wilk is the
               preferred test when SciPy is available; it is intentionally NOT
               re-implemented here (its coefficients are large tables).
Variance     : Brown-Forsythe / median-centred Levene test.
Two groups   : Student t (pooled), Welch t, Mann-Whitney U (exact DP when there
               are no ties and N <= 50, permutation when tied and N <= 50,
               otherwise normal approximation with tie correction).
Paired       : paired t, Wilcoxon signed-rank (exact DP when no ties / n <= 25,
               otherwise normal approximation with tie correction).
k groups     : one-way ANOVA, Welch ANOVA, Kruskal-Wallis, pairwise post-hoc.
Association  : Pearson r, Spearman rho, chi-square independence, Cramer's V,
               2x2 Fisher exact.
Effects      : Cohen's d, Hedges' g, d_z, eta^2, omega^2, epsilon^2,
               rank-biserial correlation, percentile bootstrap CIs.
Multiplicity : Bonferroni, Holm, Benjamini-Hochberg FDR.

All tests are two-sided. Significance threshold is passed in by the caller.
"""

from __future__ import annotations

import math
import random

__version__ = "1.0.0"

TWO_SIDED = "two-sided"


# ---------------------------------------------------------------------------
# special functions
# ---------------------------------------------------------------------------
def _beta_cf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (Lentz method)."""
    max_iter = 300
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
    for m in range(1, max_iter + 1):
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
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _beta_cf(a, b, x) / a
    return 1.0 - bt * _beta_cf(b, a, 1.0 - x) / b


def _gser(a: float, x: float) -> float:
    eps = 3.0e-14
    if x <= 0.0:
        return 0.0
    ap = a
    summ = 1.0 / a
    delta = summ
    for _ in range(1000):
        ap += 1.0
        delta *= x / ap
        summ += delta
        if abs(delta) < abs(summ) * eps:
            break
    return summ * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gcf(a: float, x: float) -> float:
    eps = 3.0e-14
    fpmin = 1.0e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gammainc(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0.0:
        return 0.0
    if x < a + 1.0:
        return _gser(a, x)
    return 1.0 - _gcf(a, x)


def norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def norm_sf(z: float) -> float:
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def norm_ppf(p: float) -> float:
    """Inverse standard normal CDF (Acklam's rational approximation)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00]
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )


def t_cdf(t: float, df: float) -> float:
    if df <= 0:
        raise ValueError("df must be positive")
    if t == 0.0:
        return 0.5
    if math.isinf(t):
        return 1.0 if t > 0 else 0.0
    x = df / (df + t * t)
    half_tail = 0.5 * betainc(df / 2.0, 0.5, x)
    return 1.0 - half_tail if t > 0 else half_tail


def t_sf_two(t: float, df: float) -> float:
    """Two-sided p-value for a t statistic."""
    if df <= 0:
        raise ValueError("df must be positive")
    if math.isinf(t):
        return 0.0
    x = df / (df + t * t)
    return betainc(df / 2.0, 0.5, x)


def t_ppf(p: float, df: float) -> float:
    """Quantile of the Student t distribution by bisection on the CDF."""
    if df <= 0:
        raise ValueError("df must be positive")
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    lo, hi = 0.0, 1.0
    while t_cdf(hi, df) < p:
        hi *= 2.0
        if hi > 1.0e12:
            break
    for _ in range(120):
        mid = (lo + hi) / 2.0
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def f_sf(f: float, d1: float, d2: float) -> float:
    """Upper-tail p-value for the F distribution."""
    if d1 <= 0 or d2 <= 0:
        raise ValueError("degrees of freedom must be positive")
    if f <= 0.0:
        return 1.0
    if math.isinf(f):
        return 0.0
    x = d2 / (d2 + d1 * f)
    return betainc(d2 / 2.0, d1 / 2.0, x)


def chi2_sf(x: float, df: float) -> float:
    if df <= 0:
        raise ValueError("df must be positive")
    if x <= 0.0:
        return 1.0
    return 1.0 - gammainc(df / 2.0, x / 2.0)


# ---------------------------------------------------------------------------
# descriptive statistics
# ---------------------------------------------------------------------------
def _clean_numeric(values):
    out = []
    for v in values:
        if v is None:
            continue
        if isinstance(v, bool):
            out.append(float(v))
        elif isinstance(v, (int, float)):
            if isinstance(v, float) and math.isnan(v):
                continue
            out.append(float(v))
        else:
            try:
                out.append(float(v))
            except (TypeError, ValueError):
                continue
    return out


def mean(values):
    vals = _clean_numeric(values)
    return sum(vals) / len(vals) if vals else None


def quantile(values, p: float):
    """Quantile using R type 7 (same default as numpy.quantile)."""
    vals = sorted(_clean_numeric(values))
    if not vals:
        return None
    if p <= 0.0:
        return vals[0]
    if p >= 1.0:
        return vals[-1]
    h = (len(vals) - 1) * p
    lo = int(math.floor(h))
    hi = int(math.ceil(h))
    if lo == hi:
        return vals[lo]
    frac = h - lo
    return vals[lo] + frac * (vals[hi] - vals[lo])


def variance(values, ddof: int = 1):
    vals = _clean_numeric(values)
    n = len(vals)
    if n - ddof <= 0:
        return None
    m = sum(vals) / n
    return sum((x - m) ** 2 for x in vals) / (n - ddof)


def sd(values, ddof: int = 1):
    v = variance(values, ddof)
    return math.sqrt(v) if v is not None else None


def sem(values):
    vals = _clean_numeric(values)
    s = sd(vals)
    if s is None:
        return None
    return s / math.sqrt(len(vals))


def iqr(values):
    q1 = quantile(values, 0.25)
    q3 = quantile(values, 0.75)
    if q1 is None or q3 is None:
        return None
    return q3 - q1


def skewness(values):
    """Bias-corrected sample skewness G1 (requires n >= 3)."""
    vals = _clean_numeric(values)
    n = len(vals)
    if n < 3:
        return None
    m = sum(vals) / n
    m2 = sum((x - m) ** 2 for x in vals) / n
    if m2 == 0:
        return None
    m3 = sum((x - m) ** 3 for x in vals) / n
    g1 = m3 / (m2 ** 1.5)
    return g1 * math.sqrt(n * (n - 1)) / (n - 2)


def kurtosis_fisher(values):
    """Bias-corrected excess kurtosis G2 (requires n >= 4)."""
    vals = _clean_numeric(values)
    n = len(vals)
    if n < 4:
        return None
    m = sum(vals) / n
    m2 = sum((x - m) ** 2 for x in vals) / n
    if m2 == 0:
        return None
    m4 = sum((x - m) ** 4 for x in vals) / n
    g2 = m4 / (m2 * m2) - 3.0
    return ((n + 1) * g2 + 6.0) * (n - 1) / ((n - 2) * (n - 3))


def mean_ci(values, alpha: float = 0.05):
    vals = _clean_numeric(values)
    n = len(vals)
    if n < 2:
        return None
    m = sum(vals) / n
    s = sd(vals)
    se = s / math.sqrt(n)
    tcrit = t_ppf(1.0 - alpha / 2.0, n - 1)
    return [m - tcrit * se, m + tcrit * se]


def describe(values, alpha: float = 0.05):
    """Full descriptive summary with explicit n and units left to the caller."""
    vals = _clean_numeric(values)
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "se": None, "median": None,
                "q1": None, "q3": None, "iqr": None, "min": None, "max": None,
                "range": None, "skewness": None, "kurtosis": None,
                "ci95_mean": None, "cv": None}
    m = sum(vals) / n
    s = sd(vals)
    q1 = quantile(vals, 0.25)
    q3 = quantile(vals, 0.75)
    return {
        "n": n,
        "mean": m,
        "sd": s,
        "se": sem(vals),
        "median": quantile(vals, 0.5),
        "q1": q1,
        "q3": q3,
        "iqr": (q3 - q1) if q1 is not None else None,
        "min": min(vals),
        "max": max(vals),
        "range": max(vals) - min(vals),
        "skewness": skewness(vals),
        "kurtosis": kurtosis_fisher(vals),
        "ci95_mean": mean_ci(vals, alpha),
        "cv": (s / m) if (s is not None and m != 0) else None,
    }


# ---------------------------------------------------------------------------
# data-cleaning helpers
# ---------------------------------------------------------------------------
def detect_outliers(values):
    """Return outlier indices by Tukey IQR, modified z-score (MAD), and union.

    Rules are applied within whatever vector is passed (call per group).
    Small groups (n < 4) are not flagged: with three points "outlier" is not
    identifiable. A zero IQR / zero MAD disables that rule.
    """
    vals = _clean_numeric(values)
    n = len(vals)
    iqr_idx = []
    modz_idx = []
    if n >= 4:
        q1 = quantile(vals, 0.25)
        q3 = quantile(vals, 0.75)
        spread = q3 - q1
        if spread > 0:
            lo = q1 - 1.5 * spread
            hi = q3 + 1.5 * spread
            iqr_idx = [i for i, v in enumerate(vals) if v < lo or v > hi]
        med = quantile(vals, 0.5)
        mad = quantile([abs(v - med) for v in vals], 0.5)
        if mad > 0:
            modz_idx = [i for i, v in enumerate(vals) if abs(0.6745 * (v - med) / mad) > 3.5]
    return {
        "iqr": iqr_idx,
        "modified_z": modz_idx,
        "union": sorted(set(iqr_idx) | set(modz_idx)),
        "n": n,
    }


def rankdata(values):
    """Average ranks (1-based) with ties handled."""
    vals = list(values)
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j + 2) / 2.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _tie_counts(values):
    counts = []
    vals = sorted(values)
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[j + 1] == vals[i]:
            j += 1
        counts.append(j - i + 1)
        i = j + 1
    return counts


# ---------------------------------------------------------------------------
# two-group tests
# ---------------------------------------------------------------------------
def _mean_var(vals):
    n = len(vals)
    m = sum(vals) / n
    ss = sum((x - m) ** 2 for x in vals)
    var = ss / (n - 1) if n > 1 else None
    return n, m, var, ss


def _t_from_estimate(diff, se, df, alpha):
    if se == 0:
        if diff == 0:
            t, p = 0.0, 1.0
        else:
            t, p = math.copysign(math.inf, diff), 0.0
        ci = [diff, diff]
    else:
        t = diff / se
        p = t_sf_two(t, df)
        crit = t_ppf(1.0 - alpha / 2.0, df)
        ci = [diff - crit * se, diff + crit * se]
    return t, p, ci


def cohens_d(a, b):
    """Cohen's d for independent groups: (mean_a - mean_b) / pooled SD."""
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, n2 = len(aa), len(bb)
    if n1 < 2 or n2 < 2:
        return None
    _, m1, v1, ss1 = _mean_var(aa)
    _, m2, v2, ss2 = _mean_var(bb)
    sp2 = (ss1 + ss2) / (n1 + n2 - 2)
    if sp2 <= 0:
        return None
    return (m1 - m2) / math.sqrt(sp2)


def hedges_g(a, b):
    d = cohens_d(a, b)
    if d is None:
        return None
    n1, n2 = len(_clean_numeric(a)), len(_clean_numeric(b))
    j = 1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0)
    return d * j


def student_t_test(a, b, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, m1, v1, ss1 = _mean_var(aa)
    n2, m2, v2, ss2 = _mean_var(bb)
    if n1 < 2 or n2 < 2:
        return {"test": "Student two-sample t-test", "applicable": False,
                "reason": "each group needs n >= 2"}
    df = n1 + n2 - 2
    sp2 = (ss1 + ss2) / df
    se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2)) if sp2 > 0 else 0.0
    diff = m1 - m2
    t, p, ci = _t_from_estimate(diff, se, df, alpha)
    return {
        "test": "Student two-sample t-test",
        "applicable": True,
        "statistic": t,
        "df": df,
        "p_value": p,
        "mean_diff": diff,
        "se_diff": se,
        "ci95_mean_diff": ci,
        "n1": n1,
        "n2": n2,
        "mean1": m1,
        "mean2": m2,
        "var1": v1,
        "var2": v2,
        "pooled_sd": math.sqrt(sp2) if sp2 > 0 else 0.0,
        "assumption": "independent observations; normal-ish groups; equal variance",
        "alpha": alpha,
    }


def welch_t_test(a, b, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, m1, v1, ss1 = _mean_var(aa)
    n2, m2, v2, ss2 = _mean_var(bb)
    if n1 < 2 or n2 < 2:
        return {"test": "Welch two-sample t-test", "applicable": False,
                "reason": "each group needs n >= 2"}
    se2 = v1 / n1 + v2 / n2
    diff = m1 - m2
    if se2 == 0:
        se, df = 0.0, (n1 + n2 - 2)
        t, p, ci = _t_from_estimate(diff, se, df, alpha)
    else:
        se = math.sqrt(se2)
        denom = 0.0
        if n1 > 1:
            denom += (v1 / n1) ** 2 / (n1 - 1)
        if n2 > 1:
            denom += (v2 / n2) ** 2 / (n2 - 1)
        df = (se2 ** 2) / denom if denom > 0 else (n1 + n2 - 2)
        t, p, ci = _t_from_estimate(diff, se, df, alpha)
    return {
        "test": "Welch two-sample t-test",
        "applicable": True,
        "statistic": t,
        "df": df,
        "p_value": p,
        "mean_diff": diff,
        "se_diff": se,
        "ci95_mean_diff": ci,
        "n1": n1,
        "n2": n2,
        "mean1": m1,
        "mean2": m2,
        "var1": v1,
        "var2": v2,
        "assumption": "independent observations; normal-ish groups; equal variance NOT required",
        "alpha": alpha,
    }


def _mw_exact_p(u_small: int, n1: int, n2: int) -> float:
    """Two-sided exact p for the Mann-Whitney U distribution, no ties."""
    N = n1 + n2
    max_sum = n1 * n2 + n1 * (n1 + 1) // 2
    dp = [[0] * (max_sum + 1) for _ in range(n1 + 1)]
    dp[0][0] = 1
    for r in range(1, N + 1):
        upper = min(max_sum, r * (r + 1) // 2)
        for j in range(min(n1, r), 0, -1):
            row = dp[j]
            prev = dp[j - 1]
            for s in range(upper, r - 1, -1):
                val = prev[s - r]
                if val:
                    row[s] += val
    rank_sum_obs = u_small + n1 * (n1 + 1) // 2
    cdf = sum(dp[n1][: rank_sum_obs + 1])
    total = math.comb(N, n1)
    return min(1.0, 2.0 * cdf / total)


def mann_whitney(a, b, alpha: float = 0.05, seed: int = 20261214, permutations: int = 5000):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, n2 = len(aa), len(bb)
    if n1 < 1 or n2 < 1:
        return {"test": "Mann-Whitney U test", "applicable": False,
                "reason": "each group needs n >= 1"}
    all_vals = aa + bb
    N = n1 + n2
    ranks = rankdata(all_vals)
    u1 = sum(ranks[:n1]) - n1 * (n1 + 1) / 2.0
    u2 = n1 * n2 - u1
    rb = 2.0 * u1 / (n1 * n2) - 1.0
    tied = len(set(all_vals)) < len(all_vals)
    p_exact = None
    p_perm = None
    p_approx = None
    method = None
    if not tied and N <= 50:
        p_exact = _mw_exact_p(int(min(u1, u2)), n1, n2)
        method = "exact_dp"
        p = p_exact
    elif tied and N <= 50:
        rng = random.Random(seed)
        obs_dev = abs(u1 - n1 * n2 / 2.0)
        extreme = 0
        for _ in range(permutations):
            idx = list(range(N))
            rng.shuffle(idx)
            u_perm = sum(ranks[i] for i in idx[:n1]) - n1 * (n1 + 1) / 2.0
            if abs(u_perm - n1 * n2 / 2.0) >= obs_dev - 1e-12:
                extreme += 1
        p_perm = (extreme + 1) / (permutations + 1)
        method = "permutation_tie_corrected"
        p = p_perm
    else:
        mean_u = n1 * n2 / 2.0
        tc = _tie_counts(all_vals)
        tie_term = sum(t ** 3 - t for t in tc) / (N * (N - 1)) if N > 1 else 0.0
        var_u = n1 * n2 / 12.0 * ((N + 1) - tie_term)
        diff = u1 - mean_u
        if var_u <= 0:
            z = 0.0
        elif diff > 0:
            z = (diff - 0.5) / math.sqrt(var_u)
        elif diff < 0:
            z = (diff + 0.5) / math.sqrt(var_u)
        else:
            z = 0.0
        p_approx = min(1.0, 2.0 * norm_sf(abs(z)))
        method = "normal_approx_tie_corrected"
        p = p_approx
    return {
        "test": "Mann-Whitney U test",
        "applicable": True,
        "statistic": u1,
        "u1": u1,
        "u2": u2,
        "p_value": p,
        "p_method": method,
        "p_exact": p_exact,
        "p_permutation": p_perm,
        "p_normal_approx": p_approx,
        "rank_biserial": rb,
        "n1": n1,
        "n2": n2,
        "ties_present": tied,
        "permutation_seed": seed if method == "permutation_tie_corrected" else None,
        "permutations": permutations if method == "permutation_tie_corrected" else None,
        "assumption": "independent observations; ordinal or non-normal data; same distribution shape under H0",
        "alpha": alpha,
        "direction": "positive rank_biserial = group 1 tends to be larger",
    }


# ---------------------------------------------------------------------------
# paired tests
# ---------------------------------------------------------------------------
def paired_t_test(a, b, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    if len(aa) != len(bb):
        return {"test": "Paired t-test", "applicable": False,
                "reason": "paired vectors have different lengths"}
    diffs = [x - y for x, y in zip(aa, bb)]
    n = len(diffs)
    if n < 2:
        return {"test": "Paired t-test", "applicable": False,
                "reason": "need at least 2 complete pairs"}
    m = sum(diffs) / n
    s = sd(diffs)
    se = s / math.sqrt(n) if s is not None else 0.0
    df = n - 1
    t, p, ci = _t_from_estimate(m, se, df, alpha)
    dz = (m / s) if (s and s > 0) else None
    return {
        "test": "Paired t-test",
        "applicable": True,
        "statistic": t,
        "df": df,
        "p_value": p,
        "mean_diff": m,
        "sd_diff": s,
        "se_diff": se,
        "ci95_mean_diff": ci,
        "cohens_dz": dz,
        "n_pairs": n,
        "assumption": "paired observations; differences approximately normal",
        "alpha": alpha,
    }


def _wilcoxon_exact_p(w_small: int, n: int) -> float:
    max_sum = n * (n + 1) // 2
    dp = [0] * (max_sum + 1)
    dp[0] = 1
    for r in range(1, n + 1):
        for s in range(max_sum, r - 1, -1):
            dp[s] += dp[s - r]
    cdf = sum(dp[: w_small + 1])
    total = 2 ** n
    return min(1.0, 2.0 * cdf / total)


def wilcoxon_signed_rank(a, b, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    if len(aa) != len(bb):
        return {"test": "Wilcoxon signed-rank test", "applicable": False,
                "reason": "paired vectors have different lengths"}
    diffs_all = [x - y for x, y in zip(aa, bb)]
    diffs = [d for d in diffs_all if d != 0.0]
    n = len(diffs)
    if n < 1:
        return {"test": "Wilcoxon signed-rank test", "applicable": False,
                "reason": "all paired differences are zero"}
    abs_d = [abs(d) for d in diffs]
    ranks = rankdata(abs_d)
    w_pos = sum(r for r, d in zip(ranks, diffs) if d > 0)
    w_neg = sum(r for r, d in zip(ranks, diffs) if d < 0)
    total = w_pos + w_neg
    rb = (w_pos - w_neg) / total if total > 0 else 0.0
    tied = len(set(abs_d)) < len(abs_d)
    method = None
    if not tied and n <= 25:
        p = _wilcoxon_exact_p(int(min(w_pos, w_neg)), n)
        method = "exact_dp"
    else:
        mean_w = n * (n + 1) / 4.0
        ties = [t for t in _tie_counts(abs_d) if t > 1]
        var_w = n * (n + 1) * (2 * n + 1) / 24.0 - sum(t ** 3 - t for t in ties) / 48.0
        diff = w_pos - mean_w
        if var_w <= 0:
            z = 0.0
        elif diff > 0:
            z = (diff - 0.5) / math.sqrt(var_w)
        elif diff < 0:
            z = (diff + 0.5) / math.sqrt(var_w)
        else:
            z = 0.0
        p = min(1.0, 2.0 * norm_sf(abs(z)))
        method = "normal_approx_tie_corrected"
    return {
        "test": "Wilcoxon signed-rank test",
        "applicable": True,
        "statistic": w_pos,
        "w_pos": w_pos,
        "w_neg": w_neg,
        "p_value": p,
        "p_method": method,
        "rank_biserial": rb,
        "n_pairs": len(aa),
        "n_nonzero_diffs": n,
        "ties_present": tied,
        "assumption": "paired observations; symmetric distribution of nonzero differences",
        "alpha": alpha,
        "direction": "positive rank_biserial = a tends to be larger than b",
    }


# ---------------------------------------------------------------------------
# k-group tests
# ---------------------------------------------------------------------------
def one_way_anova(groups, alpha: float = 0.05):
    gs = [_clean_numeric(g) for g in groups]
    k = len(gs)
    if k < 2:
        return {"test": "One-way ANOVA", "applicable": False, "reason": "need >= 2 groups"}
    for g in gs:
        if len(g) < 2:
            return {"test": "One-way ANOVA", "applicable": False,
                    "reason": "each group needs n >= 2"}
    all_vals = [v for g in gs for v in g]
    N = len(all_vals)
    grand = sum(all_vals) / N
    ssb = sum(len(g) * ((sum(g) / len(g)) - grand) ** 2 for g in gs)
    ssw = sum(sum((v - sum(g) / len(g)) ** 2 for v in g) for g in gs)
    sst = ssb + ssw
    dfb, dfw = k - 1, N - k
    msb = ssb / dfb
    msw = ssw / dfw if dfw > 0 else None
    if msw is None:
        return {"test": "One-way ANOVA", "applicable": False, "reason": "no within-group df"}
    if msw == 0:
        if msb == 0:
            f, p = 0.0, 1.0
        else:
            f, p = math.inf, 0.0
    else:
        f = msb / msw
        p = f_sf(f, dfb, dfw)
    eta2 = ssb / sst if sst > 0 else None
    omega2 = None
    if sst > 0:
        omega2 = (ssb - dfb * msw) / (sst + msw)
    return {
        "test": "One-way ANOVA",
        "applicable": True,
        "statistic": f,
        "df1": dfb,
        "df2": dfw,
        "p_value": p,
        "ss_between": ssb,
        "ss_within": ssw,
        "ss_total": sst,
        "ms_between": msb,
        "ms_within": msw,
        "eta_squared": eta2,
        "omega_squared": omega2,
        "k": k,
        "N": N,
        "group_means": [sum(g) / len(g) for g in gs],
        "group_n": [len(g) for g in gs],
        "alpha": alpha,
        "assumption": "independent observations; normal-ish residuals; equal variance",
    }


def welch_anova(groups, alpha: float = 0.05):
    gs = [_clean_numeric(g) for g in groups]
    k = len(gs)
    if k < 2:
        return {"test": "Welch ANOVA", "applicable": False, "reason": "need >= 2 groups"}
    for g in gs:
        if len(g) < 2:
            return {"test": "Welch ANOVA", "applicable": False,
                    "reason": "each group needs n >= 2"}
        if variance(g) == 0:
            return {"test": "Welch ANOVA", "applicable": False,
                    "reason": "a group has zero variance; Welch denominators undefined"}
    ns = [len(g) for g in gs]
    means = [sum(g) / len(g) for g in gs]
    vars_ = [variance(g) for g in gs]
    ws = [n / v for n, v in zip(ns, vars_)]
    W = sum(ws)
    xbar = sum(w * m for w, m in zip(ws, means)) / W
    A = sum(w * (m - xbar) ** 2 for w, m in zip(ws, means)) / (k - 1)
    tmp = sum((1.0 - w / W) ** 2 / (n - 1) for w, n in zip(ws, ns))
    B = 1.0 + 2.0 * (k - 2) / (k * k - 1.0) * tmp
    f = A / B
    df2 = (k * k - 1.0) / (3.0 * tmp) if tmp > 0 else None
    if df2 is None:
        return {"test": "Welch ANOVA", "applicable": False,
                "reason": "cannot estimate Welch denominator df"}
    p = f_sf(f, k - 1, df2)
    return {
        "test": "Welch ANOVA",
        "applicable": True,
        "statistic": f,
        "df1": k - 1,
        "df2": df2,
        "p_value": p,
        "k": k,
        "N": sum(ns),
        "group_means": means,
        "group_variances": vars_,
        "weights": ws,
        "alpha": alpha,
        "assumption": "independent observations; normal-ish groups; equal variance NOT required",
    }


def kruskal_wallis(groups, alpha: float = 0.05):
    gs = [_clean_numeric(g) for g in groups]
    k = len(gs)
    if k < 2:
        return {"test": "Kruskal-Wallis H test", "applicable": False,
                "reason": "need >= 2 groups"}
    for g in gs:
        if len(g) < 1:
            return {"test": "Kruskal-Wallis H test", "applicable": False,
                    "reason": "empty group"}
    all_vals = [v for g in gs for v in g]
    N = len(all_vals)
    if N <= k:
        return {"test": "Kruskal-Wallis H test", "applicable": False,
                "reason": "not enough observations"}
    ranks = rankdata(all_vals)
    offset = 0
    rank_sums = []
    for g in gs:
        rank_sums.append(sum(ranks[offset: offset + len(g)]))
        offset += len(g)
    H = 12.0 / (N * (N + 1)) * sum(r ** 2 / len(g) for r, g in zip(rank_sums, gs)) - 3.0 * (N + 1)
    ties = [t for t in _tie_counts(all_vals) if t > 1]
    tie_corr = 1.0 - sum(t ** 3 - t for t in ties) / (N ** 3 - N) if N > 1 else 1.0
    H_corr = H / tie_corr if tie_corr > 0 else H
    df = k - 1
    p = chi2_sf(H_corr, df)
    eps2 = (H_corr - k + 1) / (N - k) if N > k else None
    if eps2 is not None:
        eps2 = max(0.0, eps2)
    return {
        "test": "Kruskal-Wallis H test",
        "applicable": True,
        "statistic": H_corr,
        "H_uncorrected": H,
        "df": df,
        "p_value": p,
        "epsilon_squared": eps2,
        "k": k,
        "N": N,
        "ties_present": len(ties) > 0,
        "alpha": alpha,
        "assumption": "independent observations; same distribution shape under H0",
    }


def levene(groups, center: str = "median", alpha: float = 0.05):
    """Levene / Brown-Forsythe test. center='median' is the robust default."""
    gs = [_clean_numeric(g) for g in groups]
    k = len(gs)
    if k < 2:
        return {"test": "Levene test", "applicable": False, "reason": "need >= 2 groups"}
    for g in gs:
        if len(g) < 2:
            return {"test": "Levene test", "applicable": False,
                    "reason": "each group needs n >= 2"}
    zs = []
    for g in gs:
        c = quantile(g, 0.5) if center == "median" else sum(g) / len(g)
        zs.append([abs(v - c) for v in g])
    an = one_way_anova(zs, alpha)
    return {
        "test": "Levene test (median-centered = Brown-Forsythe)" if center == "median"
                else "Levene test (mean-centered)",
        "applicable": True,
        "statistic": an.get("statistic"),
        "df1": an.get("df1"),
        "df2": an.get("df2"),
        "p_value": an.get("p_value"),
        "center": center,
        "k": k,
        "alpha": alpha,
        "note": "p < alpha is evidence that group variances differ",
    }


# ---------------------------------------------------------------------------
# normality test
# ---------------------------------------------------------------------------
def dagostino_pearson(values):
    """D'Agostino-Pearson omnibus normality test (K^2), n >= 8.

    Follows the skewness and kurtosis transformations used by
    scipy.stats.normaltest (D'Agostino 1970; Anscombe & Glynn 1983).
    """
    vals = _clean_numeric(values)
    n = len(vals)
    if n < 8:
        return {"test": "D'Agostino-Pearson K2", "applicable": False,
                "reason": "n < 8; normality test not informative", "n": n}
    m = sum(vals) / n
    m2 = sum((x - m) ** 2 for x in vals) / n
    if m2 <= 0:
        return {"test": "D'Agostino-Pearson K2", "applicable": False,
                "reason": "zero variance (constant values)", "n": n}
    m3 = sum((x - m) ** 3 for x in vals) / n
    m4 = sum((x - m) ** 4 for x in vals) / n
    g1 = m3 / (m2 ** 1.5)
    g2 = m4 / (m2 * m2) - 3.0
    s = g1 * math.sqrt(n * (n - 1)) / (n - 2)
    # D'Agostino's kurtosis test expects PEARSON kurtosis (not excess).
    # G2 is the bias-corrected excess kurtosis, so add 3.
    kurt = ((n + 1) * g2 + 6.0) * (n - 1) / ((n - 2) * (n - 3)) + 3.0
    y = s * math.sqrt(((n + 1) * (n + 3)) / (6.0 * (n - 2)))
    beta2 = 3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3) / (
        (n - 2) * (n + 5) * (n + 7) * (n + 9)
    )
    w2 = -1.0 + math.sqrt(2.0 * (beta2 - 1.0))
    delta = 1.0 / math.sqrt(0.5 * math.log(w2))
    alpha_ = math.sqrt(2.0 / (w2 - 1.0))
    z1 = delta * math.log(y / alpha_ + math.sqrt((y / alpha_) ** 2 + 1.0))
    e = 3.0 * (n - 1) / (n + 1)
    var_k = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    x = (kurt - e) / math.sqrt(var_k)
    sqrt_beta1 = (
        6.0 * (n * n - 5 * n + 2) / ((n + 7) * (n + 9))
        * math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3)))
    )
    a = 6.0 + 8.0 / sqrt_beta1 * (2.0 / sqrt_beta1 + math.sqrt(1.0 + 4.0 / sqrt_beta1 ** 2))
    term1 = 1.0 - 2.0 / (9.0 * a)
    denom = 1.0 + x * math.sqrt(2.0 / (a - 4.0))
    if denom == 0:
        term2 = 0.0
    else:
        term2 = math.copysign(((1.0 - 2.0 / a) / abs(denom)) ** (1.0 / 3.0), denom)
    z2 = (term1 - term2) / math.sqrt(2.0 / (9.0 * a))
    k2 = z1 * z1 + z2 * z2
    p = chi2_sf(k2, 2)
    return {
        "test": "D'Agostino-Pearson K2",
        "applicable": True,
        "statistic": k2,
        "df": 2,
        "p_value": p,
        "skewness": s,
        "kurtosis_pearson": kurt,
        "z1_skew": z1,
        "z2_kurtosis": z2,
        "n": n,
        "note": "H0: the sample comes from a normal distribution; kurtosis is Pearson (excess + 3)",
    }


# ---------------------------------------------------------------------------
# correlation and contingency
# ---------------------------------------------------------------------------
def pearson_r(x, y, alpha: float = 0.05):
    xs, ys = _clean_numeric(x), _clean_numeric(y)
    if len(xs) != len(ys):
        return {"test": "Pearson correlation", "applicable": False,
                "reason": "vectors have different lengths"}
    n = len(xs)
    if n < 3:
        return {"test": "Pearson correlation", "applicable": False, "reason": "need n >= 3"}
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((a - mx) ** 2 for a in xs)
    syy = sum((b - my) ** 2 for b in ys)
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    if sxx <= 0 or syy <= 0:
        return {"test": "Pearson correlation", "applicable": False,
                "reason": "zero variance in one variable"}
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0:
        t, p, ci = math.copysign(math.inf, r), 0.0, [r, r]
    else:
        t = r * math.sqrt((n - 2) / (1 - r * r))
        p = t_sf_two(t, n - 2)
        ci = None
        if n > 3:
            z = math.atanh(r)
            se = 1.0 / math.sqrt(n - 3)
            zc = norm_ppf(1.0 - alpha / 2.0)
            ci = [math.tanh(z - zc * se), math.tanh(z + zc * se)]
    return {
        "test": "Pearson correlation",
        "applicable": True,
        "statistic": r,
        "r": r,
        "df": n - 2,
        "t": t,
        "p_value": p,
        "ci95_r": ci,
        "n": n,
        "assumption": "paired numeric observations; bivariate normal for inference",
        "alpha": alpha,
    }


def spearman_rho(x, y, alpha: float = 0.05):
    xs, ys = _clean_numeric(x), _clean_numeric(y)
    if len(xs) != len(ys):
        return {"test": "Spearman correlation", "applicable": False,
                "reason": "vectors have different lengths"}
    n = len(xs)
    if n < 3:
        return {"test": "Spearman correlation", "applicable": False, "reason": "need n >= 3"}
    rx, ry = rankdata(xs), rankdata(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    if sxx <= 0 or syy <= 0:
        return {"test": "Spearman correlation", "applicable": False,
                "reason": "zero rank variance"}
    rho = sxy / math.sqrt(sxx * syy)
    if abs(rho) >= 1.0:
        t, p, ci = math.copysign(math.inf, rho), 0.0, [rho, rho]
    else:
        t = rho * math.sqrt((n - 2) / (1 - rho * rho))
        p = t_sf_two(t, n - 2)
        ci = None
        if n > 3:
            z = math.atanh(rho)
            se = 1.0 / math.sqrt(n - 3)
            zc = norm_ppf(1.0 - alpha / 2.0)
            ci = [math.tanh(z - zc * se), math.tanh(z + zc * se)]
    return {
        "test": "Spearman rank correlation",
        "applicable": True,
        "statistic": rho,
        "rho": rho,
        "df": n - 2,
        "t": t,
        "p_value": p,
        "ci95_rho": ci,
        "n": n,
        "assumption": "paired ordinal or numeric observations; monotone association",
        "alpha": alpha,
        "note": "p-value uses the t approximation; ties can make it approximate",
    }


def chi_square_independence(table, alpha: float = 0.05):
    if not table or len(table) < 2 or len(table[0]) < 2:
        return {"test": "Chi-square test of independence", "applicable": False,
                "reason": "need at least a 2x2 table"}
    r = len(table)
    c = len(table[0])
    if any(len(row) != c for row in table):
        return {"test": "Chi-square test of independence", "applicable": False,
                "reason": "ragged contingency table"}
    row_sums = [sum(row) for row in table]
    col_sums = [sum(table[i][j] for i in range(r)) for j in range(c)]
    N = sum(row_sums)
    if N <= 0:
        return {"test": "Chi-square test of independence", "applicable": False,
                "reason": "empty table"}
    expected = [[row_sums[i] * col_sums[j] / N for j in range(c)] for i in range(r)]
    chi2 = 0.0
    for i in range(r):
        for j in range(c):
            if expected[i][j] > 0:
                chi2 += (table[i][j] - expected[i][j]) ** 2 / expected[i][j]
            elif table[i][j] != 0:
                return {"test": "Chi-square test of independence", "applicable": False,
                        "reason": "zero expected count"}
    df = (r - 1) * (c - 1)
    p = chi2_sf(chi2, df)
    min_exp = min(min(row) for row in expected)
    n_small = sum(1 for i in range(r) for j in range(c) if expected[i][j] < 5)
    v = math.sqrt(chi2 / (N * (min(r, c) - 1))) if min(r, c) > 1 else None
    return {
        "test": "Chi-square test of independence",
        "applicable": True,
        "statistic": chi2,
        "df": df,
        "p_value": p,
        "cramers_v": v,
        "n": N,
        "rows": r,
        "cols": c,
        "min_expected": min_exp,
        "cells_expected_lt_5": n_small,
        "expected_lt_5_warning": n_small > 0,
        "alpha": alpha,
        "assumption": "independent observations; expected counts preferably >= 5",
    }


def fisher_exact_2x2(table):
    if len(table) != 2 or len(table[0]) != 2 or len(table[1]) != 2:
        return {"test": "Fisher exact test (2x2)", "applicable": False,
                "reason": "need a 2x2 table"}
    a, b = table[0]
    c, d = table[1]
    if any(v < 0 for v in (a, b, c, d)):
        return {"test": "Fisher exact test (2x2)", "applicable": False,
                "reason": "negative cell"}
    n = a + b + c + d
    r1 = a + b
    c1 = a + c
    if n == 0:
        return {"test": "Fisher exact test (2x2)", "applicable": False,
                "reason": "empty table"}
    denominator = math.comb(n, c1)

    def pmf(x):
        return math.comb(r1, x) * math.comb(n - r1, c1 - x) / denominator

    lo = max(0, c1 - (n - r1))
    hi = min(r1, c1)
    obs = pmf(a)
    p = 0.0
    for x in range(lo, hi + 1):
        px = pmf(x)
        if px <= obs + 1e-12:
            p += px
    return {
        "test": "Fisher exact test (2x2)",
        "applicable": True,
        "p_value": min(1.0, p),
        "n": n,
        "method": "two-sided, sum of hypergeometric probabilities <= observed",
    }


# ---------------------------------------------------------------------------
# effect sizes
# ---------------------------------------------------------------------------
def eta_squared(groups):
    an = one_way_anova(groups)
    if not an["applicable"]:
        return None
    return an["eta_squared"]


def omega_squared(groups):
    an = one_way_anova(groups)
    if not an["applicable"]:
        return None
    return an["omega_squared"]


def epsilon_squared(groups):
    kw = kruskal_wallis(groups)
    if not kw["applicable"]:
        return None
    return kw["epsilon_squared"]


def rank_biserial_from_u(u1, n1, n2):
    return 2.0 * u1 / (n1 * n2) - 1.0 if n1 and n2 else None


# ---------------------------------------------------------------------------
# bootstrap confidence intervals
# ---------------------------------------------------------------------------
def _percentile(samples, p):
    return quantile(samples, p)


def _bootstrap_summary(samples, B, seed, alpha, method="percentile bootstrap"):
    samples = [s for s in samples if s is not None and math.isfinite(s)]
    if not samples:
        return {"ci95": [None, None], "B": B, "seed": seed, "valid_replicates": 0,
                "method": method, "alpha": alpha}
    return {
        "ci95": [_percentile(samples, alpha / 2.0), _percentile(samples, 1.0 - alpha / 2.0)],
        "B": B,
        "seed": seed,
        "valid_replicates": len(samples),
        "method": method,
        "alpha": alpha,
    }


def bootstrap_cohens_d_ci(a, b, B: int = 2000, seed: int = 20261214, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, n2 = len(aa), len(bb)
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        ra = [aa[rng.randrange(n1)] for _ in range(n1)]
        rb = [bb[rng.randrange(n2)] for _ in range(n2)]
        vals.append(cohens_d(ra, rb))
    return _bootstrap_summary(vals, B, seed, alpha, "percentile bootstrap of Cohen's d")


def bootstrap_hedges_g_ci(a, b, B: int = 2000, seed: int = 20261214, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, n2 = len(aa), len(bb)
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        ra = [aa[rng.randrange(n1)] for _ in range(n1)]
        rb = [bb[rng.randrange(n2)] for _ in range(n2)]
        vals.append(hedges_g(ra, rb))
    return _bootstrap_summary(vals, B, seed, alpha, "percentile bootstrap of Hedges' g")


def bootstrap_rank_biserial_ci(a, b, B: int = 2000, seed: int = 20261214, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    n1, n2 = len(aa), len(bb)
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        ra = [aa[rng.randrange(n1)] for _ in range(n1)]
        rb = [bb[rng.randrange(n2)] for _ in range(n2)]
        ranks = rankdata(ra + rb)
        u1 = sum(ranks[:n1]) - n1 * (n1 + 1) / 2.0
        vals.append(rank_biserial_from_u(u1, n1, n2))
    return _bootstrap_summary(vals, B, seed, alpha, "percentile bootstrap of rank-biserial r")


def bootstrap_eta_squared_ci(groups, B: int = 2000, seed: int = 20261214, alpha: float = 0.05):
    gs = [_clean_numeric(g) for g in groups]
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        resampled = []
        for g in gs:
            resampled.append([g[rng.randrange(len(g))] for _ in range(len(g))])
        vals.append(eta_squared(resampled))
    return _bootstrap_summary(vals, B, seed, alpha, "percentile bootstrap of eta^2")


def bootstrap_epsilon_squared_ci(groups, B: int = 2000, seed: int = 20261214, alpha: float = 0.05):
    gs = [_clean_numeric(g) for g in groups]
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        resampled = []
        for g in gs:
            resampled.append([g[rng.randrange(len(g))] for _ in range(len(g))])
        vals.append(epsilon_squared(resampled))
    return _bootstrap_summary(vals, B, seed, alpha, "percentile bootstrap of epsilon^2")


def bootstrap_paired_dz_ci(a, b, B: int = 2000, seed: int = 20261214, alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    diffs = [x - y for x, y in zip(aa, bb)]
    n = len(diffs)
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        s = sd(sample)
        vals.append((sum(sample) / n) / s if s and s > 0 else None)
    return _bootstrap_summary(vals, B, seed, alpha, "percentile bootstrap of Cohen's d_z")


def bootstrap_paired_rank_biserial_ci(a, b, B: int = 2000, seed: int = 20261214,
                                      alpha: float = 0.05):
    aa, bb = _clean_numeric(a), _clean_numeric(b)
    diffs = [x - y for x, y in zip(aa, bb)]
    n = len(diffs)
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        nz = [d for d in sample if d != 0.0]
        if not nz:
            continue
        ranks = rankdata([abs(d) for d in nz])
        wpos = sum(r for r, d in zip(ranks, nz) if d > 0)
        wneg = sum(r for r, d in zip(ranks, nz) if d < 0)
        total = wpos + wneg
        vals.append((wpos - wneg) / total if total > 0 else 0.0)
    return _bootstrap_summary(vals, B, seed, alpha,
                              "percentile bootstrap of paired rank-biserial r")


# ---------------------------------------------------------------------------
# multiple comparison adjustment
# ---------------------------------------------------------------------------
def p_adjust(pvalues, method: str):
    """Return adjusted p-values in the original order.

    method: 'bonferroni' | 'holm' | 'fdr_bh'. None entries stay None and are
    excluded from the family size.
    """
    m = len(pvalues)
    indexed = [(i, p) for i, p in enumerate(pvalues) if p is not None]
    out = [None] * m
    if not indexed:
        return out
    k = len(indexed)
    method_l = method.lower()
    if method_l == "bonferroni":
        for i, p in indexed:
            out[i] = min(1.0, p * k)
        return out
    ordered = sorted(indexed, key=lambda t: t[1])
    if method_l == "holm":
        running = 0.0
        for rank, (i, p) in enumerate(ordered):
            val = (k - rank) * p
            running = max(running, val)
            out[i] = min(1.0, running)
        return out
    if method_l in ("fdr_bh", "bh", "fdr"):
        running = 1.0
        for rank in range(k - 1, -1, -1):
            i, p = ordered[rank]
            val = p * k / (rank + 1)
            running = min(running, val)
            out[i] = min(1.0, running)
        return out
    raise ValueError("unknown adjustment method: %s" % method)


def effect_band(value, kind="d"):
    """Conventional (not normative) magnitude labels; documented in resources."""
    if value is None:
        return None
    v = abs(value)
    if kind == "d":
        if v < 0.2:
            return "negligible"
        if v < 0.5:
            return "small"
        if v < 0.8:
            return "medium"
        return "large"
    if kind == "v":
        if v < 0.1:
            return "negligible"
        if v < 0.3:
            return "small"
        if v < 0.5:
            return "medium"
        return "large"
    if kind == "r":
        if v < 0.1:
            return "negligible"
        if v < 0.3:
            return "small"
        if v < 0.5:
            return "medium"
        return "large"
    if kind in ("eta2", "eps2"):
        if v < 0.01:
            return "negligible"
        if v < 0.06:
            return "small"
        if v < 0.14:
            return "medium"
        return "large"
    return None
