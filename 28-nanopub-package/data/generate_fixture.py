#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the synthetic fixture for the nanopublication task buct-20261126-28.

WARNING — 示例输入（fixture，合成实验数据）.
The replicate values below are hand-set synthetic numbers.  They are NOT real
measurements and must never be read as a material-science result.  They exist
only so that the nanopublication can be packaged and machine-checked: group
means reproduce the illustrative values named in the task brief (BSA rejection
92.1 % -> 98.6 %, water flux 45.2 -> 38.7 L m-2 h-1 bar-1, n = 3), and every
statistic quoted in answer.md is recomputed here from the replicate rows with a
standard-library implementation of the Student t and F distributions.

Outputs (all written next to this file, deterministic, no network):
    nanopub_fixture.csv        group table, one row per coupon
    nanopub_stability.csv      M3 24 h cross-flow stability, one row per coupon
    nanopub_stats.json         means, SDs, Welch t, one-way ANOVA, paired t
    fig1_groups_synthetic.png  rejection / flux / XPS N by membrane group
    fig2_stability_synthetic.png  M3 rejection and flux over 24 h

The CSV/JSON outputs need the standard library only.  The two PNG figures are
drawn with Pillow; if Pillow is unavailable the script still writes the CSV and
stats files and skips the figures.

Run:  python generate_fixture.py
"""

import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent

SEED = 20261126
LABEL = "示例输入（fixture，合成实验数据）"

# --------------------------------------------------------------------------
# 1. Replicate-level synthetic data (n = 3 coupons per membrane)
# --------------------------------------------------------------------------
GROUPS = [
    {"id": "M0", "pda_h": 0, "rej": [91.0, 92.1, 93.2],
     "flux": [44.2, 45.2, 46.2], "ca": [70.1, 71.3, 72.5], "n1s": [0.3, 0.4, 0.5]},
    {"id": "M1", "pda_h": 1, "rej": [94.6, 95.4, 96.2],
     "flux": [42.0, 42.8, 43.6], "ca": [61.1, 62.5, 63.9], "n1s": [1.4, 1.6, 1.8]},
    {"id": "M2", "pda_h": 2, "rej": [96.6, 97.2, 97.8],
     "flux": [39.7, 40.5, 41.3], "ca": [54.1, 55.1, 56.1], "n1s": [2.3, 2.5, 2.7]},
    {"id": "M3", "pda_h": 4, "rej": [97.3, 98.6, 99.9],
     "flux": [37.8, 38.7, 39.6], "ca": [48.7, 49.8, 50.9], "n1s": [3.0, 3.2, 3.4]},
]

STABILITY = {
    "time_h": [1, 4, 8, 12, 24],
    "rej": [[97.3, 98.6, 99.9],
            [97.4, 98.5, 99.6],
            [97.2, 98.4, 99.6],
            [97.3, 98.3, 99.3],
            [97.2, 98.2, 99.2]],
    "flux": [[37.8, 38.7, 39.6],
             [37.6, 38.5, 39.4],
             [37.3, 38.2, 39.1],
             [37.1, 38.0, 38.9],
             [36.7, 37.5, 38.3]],
}


# --------------------------------------------------------------------------
# 2. Statistics (stdlib only)
# --------------------------------------------------------------------------
def mean(xs):
    return sum(xs) / len(xs)


def sd(xs):
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function (NR, 6.4)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-14:
            break
    return h


def _betai(a, b, x):
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    if not math.isfinite(t):
        return 0.0
    return _betai(df / 2.0, 0.5, df / (df + t * t))


def f_survival_p(F, df1, df2):
    if F <= 0:
        return 1.0
    return _betai(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * F))


def welch_t(a, b):
    ma, mb = mean(a), mean(b)
    va, vb = sd(a) ** 2, sd(b) ** 2
    na, nb = len(a), len(b)
    se = math.sqrt(va / na + vb / nb)
    t = (ma - mb) / se
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    return {"t": round(t, 4), "df": round(df, 4), "p": round(t_two_sided_p(t, df), 6),
            "mean_a": round(ma, 2), "mean_b": round(mb, 2),
            "sd_a": round(math.sqrt(va), 2), "sd_b": round(math.sqrt(vb), 2),
            "delta": round(ma - mb, 2), "n_a": na, "n_b": nb}


def paired_t(a, b):
    d = [y - x for x, y in zip(a, b)]
    md = mean(d)
    s = sd(d)
    t = md / (s / math.sqrt(len(d)))
    df = len(d) - 1
    return {"t": round(t, 4), "df": df, "p": round(t_two_sided_p(t, df), 6),
            "mean_diff": round(md, 2), "sd_diff": round(s, 4), "n": len(d)}


def one_way_anova(groups):
    grand = mean([x for g in groups for x in g])
    ssb = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ssw = sum((x - mean(g)) ** 2 for g in groups for x in g)
    df1, df2 = len(groups) - 1, sum(len(g) for g in groups) - len(groups)
    F = (ssb / df1) / (ssw / df2)
    return {"F": round(F, 2), "df1": df1, "df2": df2,
            "p": round(f_survival_p(F, df1, df2), 6)}


# --------------------------------------------------------------------------
# 3. CSV tables
# --------------------------------------------------------------------------
def write_csvs():
    with (HERE / "nanopub_fixture.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["membrane", "coupon", "pda_time_h", "bsa_rejection_pct",
                    "water_flux_LMH_bar", "contact_angle_deg", "xps_n_atomic_pct"])
        for g in GROUPS:
            for i in range(3):
                w.writerow([g["id"], "c%d" % (i + 1), g["pda_h"],
                            "%.1f" % g["rej"][i], "%.1f" % g["flux"][i],
                            "%.1f" % g["ca"][i], "%.1f" % g["n1s"][i]])
    with (HERE / "nanopub_stability.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["membrane", "coupon", "time_h", "bsa_rejection_pct", "water_flux_LMH_bar"])
        for ti, t in enumerate(STABILITY["time_h"]):
            for ci in range(3):
                w.writerow(["M3", "c%d" % (ci + 1), t,
                            "%.1f" % STABILITY["rej"][ti][ci],
                            "%.1f" % STABILITY["flux"][ti][ci]])


# --------------------------------------------------------------------------
# 4. Statistics JSON (the numbers quoted in answer.md come from here)
# --------------------------------------------------------------------------
def build_stats():
    m0, m3 = GROUPS[0], GROUPS[3]
    tests = {
        "E1_rejection_M3_vs_M0": welch_t(m3["rej"], m0["rej"]),
        "E2_flux_M3_vs_M0": welch_t(m3["flux"], m0["flux"]),
        "E3_xps_n_anova": one_way_anova([g["n1s"] for g in GROUPS]),
        "E4a_rejection_24h_vs_1h": paired_t(STABILITY["rej"][0], STABILITY["rej"][-1]),
        "E4b_flux_24h_vs_1h": paired_t(STABILITY["flux"][0], STABILITY["flux"][-1]),
    }
    groups = []
    for g in GROUPS:
        groups.append({
            "id": g["id"], "pda_time_h": g["pda_h"], "n": 3,
            "bsa_rejection_pct": {"mean": round(mean(g["rej"]), 1), "sd": round(sd(g["rej"]), 1)},
            "water_flux_LMH_bar": {"mean": round(mean(g["flux"]), 1), "sd": round(sd(g["flux"]), 1)},
            "contact_angle_deg": {"mean": round(mean(g["ca"]), 1), "sd": round(sd(g["ca"]), 1)},
            "xps_n_atomic_pct": {"mean": round(mean(g["n1s"]), 1), "sd": round(sd(g["n1s"]), 1)},
        })
    stab = []
    for ti, t in enumerate(STABILITY["time_h"]):
        stab.append({
            "time_h": t,
            "bsa_rejection_pct": {"mean": round(mean(STABILITY["rej"][ti]), 1),
                                  "sd": round(sd(STABILITY["rej"][ti]), 1)},
            "water_flux_LMH_bar": {"mean": round(mean(STABILITY["flux"][ti]), 1),
                                   "sd": round(sd(STABILITY["flux"][ti]), 1)},
        })
    return {
        "nanopub_id": "NP-BUCT-20261126-28",
        "synthetic": True,
        "fixture_label": LABEL,
        "generator_seed": SEED,
        "generated_by": "generate_fixture.py",
        "groups": groups,
        "stability": stab,
        "tests": tests,
        "derived": {
            "rejection_delta_pp": round(mean(m3["rej"]) - mean(m0["rej"]), 1),
            "flux_delta_pct": round((mean(m3["flux"]) - mean(m0["flux"])) / mean(m0["flux"]) * 100, 2),
            "xps_n_fold_M3_over_M0": round(mean(m3["n1s"]) / mean(m0["n1s"]), 1),
            "flux_retention_24h_pct": round(mean(STABILITY["flux"][-1]) / mean(STABILITY["flux"][0]) * 100, 1),
            "rejection_delta_24h_pp": round(mean(STABILITY["rej"][-1]) - mean(STABILITY["rej"][0]), 1),
        },
    }


# --------------------------------------------------------------------------
# 5. Figures (Pillow, English axis labels, synthetic watermark)
# --------------------------------------------------------------------------
def _font(size):
    from PIL import ImageFont
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _bar_panel(draw, x0, y0, w, h, title, labels, vals, sds, ymax, tag):
    from PIL import ImageDraw
    f_title, f_tick, f_small = _font(17), _font(14), _font(13)
    left, top, right, bottom = x0 + 62, y0 + 42, x0 + w - 18, y0 + h - 52
    draw.text((x0 + 8, y0 + 8), title, fill=(20, 20, 20), font=f_title)
    draw.rectangle([left, top, right, bottom], outline=(60, 60, 60), width=1)
    for frac in (0.0, 0.5, 1.0):
        yy = bottom - frac * (bottom - top)
        draw.line([left, yy, right, yy], fill=(228, 228, 228), width=1)
        draw.text((left - 34, yy - 8), "%.0f" % (ymax * frac), fill=(90, 90, 90), font=f_tick)
    n = len(vals)
    slot = (right - left) / n
    bw = min(42, slot * 0.5)
    colours = [(140, 140, 140), (127, 168, 217), (127, 168, 217), (47, 92, 158)]
    for i, v in enumerate(vals):
        cx = left + slot * (i + 0.5)
        yv = bottom - (v / ymax) * (bottom - top)
        draw.rectangle([cx - bw / 2, yv, cx + bw / 2, bottom], fill=colours[i % len(colours)], outline=(60, 60, 60))
        lo = bottom - ((v - sds[i]) / ymax) * (bottom - top)
        hi = bottom - ((v + sds[i]) / ymax) * (bottom - top)
        draw.line([cx, lo, cx, hi], fill=(30, 30, 30), width=2)
        cap = max(7, bw * 0.35)
        draw.line([cx - cap / 2, hi, cx + cap / 2, hi], fill=(30, 30, 30), width=2)
        draw.line([cx - cap / 2, lo, cx + cap / 2, lo], fill=(30, 30, 30), width=2)
        txt = "%.1f" % v
        tw = draw.textlength(txt, font=f_small)
        draw.text((cx - tw / 2, hi - 18), txt, fill=(20, 20, 20), font=f_small)
        lw = draw.textlength(labels[i], font=f_tick)
        draw.text((cx - lw / 2, bottom + 8), labels[i], fill=(20, 20, 20), font=f_tick)
    draw.text((x0 + w - 60, y0 + h - 24), tag, fill=(200, 40, 40), font=f_small)


def _line_panel(draw, x0, y0, w, h, title, xs, series, sds, ymin, ymax, ylab, tag):
    from PIL import ImageDraw
    f_title, f_tick, f_small = _font(17), _font(14), _font(13)
    left, top, right, bottom = x0 + 62, y0 + 42, x0 + w - 18, y0 + h - 56
    draw.text((x0 + 8, y0 + 8), title, fill=(20, 20, 20), font=f_title)
    draw.rectangle([left, top, right, bottom], outline=(60, 60, 60), width=1)
    span = ymax - ymin
    for frac in (0.0, 0.5, 1.0):
        yy = bottom - frac * (bottom - top)
        draw.line([left, yy, right, yy], fill=(228, 228, 228), width=1)
        draw.text((left - 44, yy - 8), "%.1f" % (ymin + span * frac), fill=(90, 90, 90), font=f_tick)
    pts = []
    for i, (v, s) in enumerate(zip(series, sds)):
        px = left + (right - left) * (i / (len(series) - 1))
        py = bottom - ((v - ymin) / span) * (bottom - top)
        pts.append((px, py))
        cap = 6
        draw.line([px, bottom - ((v - s - ymin) / span) * (bottom - top),
                   px, bottom - ((v + s - ymin) / span) * (bottom - top)], fill=(90, 90, 90), width=2)
        draw.line([px - cap, bottom - ((v + s - ymin) / span) * (bottom - top),
                   px + cap, bottom - ((v + s - ymin) / span) * (bottom - top)], fill=(90, 90, 90), width=2)
        draw.text((px - 8, bottom + 8), str(xs[i]), fill=(20, 20, 20), font=f_tick)
    for i in range(len(pts) - 1):
        draw.line([pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]], fill=(47, 92, 158), width=3)
    for px, py in pts:
        draw.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(47, 92, 158), outline=(255, 255, 255))
    draw.text((x0 + w - 60, y0 + h - 24), tag, fill=(200, 40, 40), font=f_small)


def write_figures(stats):
    from PIL import Image, ImageDraw
    tags = {"E1": "synthetic", "E2": "synthetic", "E3": "synthetic"}
    g = stats["groups"]
    labels = [x["id"] for x in g]
    fig1 = Image.new("RGB", (1320, 440), "white")
    d1 = ImageDraw.Draw(fig1)
    _bar_panel(d1, 0, 0, 440, 420, "a  BSA rejection (%, mean +/- SD, n=3)", labels,
               [x["bsa_rejection_pct"]["mean"] for x in g],
               [x["bsa_rejection_pct"]["sd"] for x in g], 100, tags["E1"])
    _bar_panel(d1, 440, 0, 440, 420, "b  Pure-water flux (L m-2 h-1 bar-1)", labels,
               [x["water_flux_LMH_bar"]["mean"] for x in g],
               [x["water_flux_LMH_bar"]["sd"] for x in g], 50, tags["E2"])
    _bar_panel(d1, 880, 0, 440, 420, "c  XPS N atomic fraction (at%)", labels,
               [x["xps_n_atomic_pct"]["mean"] for x in g],
               [x["xps_n_atomic_pct"]["sd"] for x in g], 4, tags["E3"])
    fig1.save(HERE / "fig1_groups_synthetic.png")

    st = stats["stability"]
    xs = [x["time_h"] for x in st]
    fig2 = Image.new("RGB", (1000, 400), "white")
    d2 = ImageDraw.Draw(fig2)
    _line_panel(d2, 0, 0, 500, 390, "a  M3 BSA rejection (%, mean +/- SD)", xs,
                [x["bsa_rejection_pct"]["mean"] for x in st],
                [x["bsa_rejection_pct"]["sd"] for x in st], 95, 101, "", "synthetic")
    _line_panel(d2, 500, 0, 500, 390, "b  M3 water flux (L m-2 h-1 bar-1)", xs,
                [x["water_flux_LMH_bar"]["mean"] for x in st],
                [x["water_flux_LMH_bar"]["sd"] for x in st], 35, 40, "", "synthetic")
    fig2.save(HERE / "fig2_stability_synthetic.png")


def main():
    write_csvs()
    stats = build_stats()
    (HERE / "nanopub_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        write_figures(stats)
    except ImportError:
        print("Pillow not available: CSV + stats written, figures skipped.")
    print(json.dumps(stats["tests"], ensure_ascii=False, indent=2))
    print("derived:", json.dumps(stats["derived"], ensure_ascii=False))
    print("wrote fixture files to", HERE)


if __name__ == "__main__":
    main()
