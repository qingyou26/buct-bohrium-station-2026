#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""svg_charts.py — dependency-free SVG chart builders.

Three chart types, chosen for a stated reason:
  * histogram_svg      — distribution of one continuous variable
  * mean_bar_svg       — group means with SD error bars (y axis starts at 0)
  * missing_bar_svg    — missing-rate by column
No timestamps, no random ids, stable element order -> byte-identical output.
"""

from __future__ import annotations

import math
from xml.sax.saxutils import escape

W, H = 720, 420
MARGIN_L, MARGIN_R, MARGIN_T, MARGIN_B = 72, 24, 58, 72
COLORS = ["#3b6fb6", "#d2762f", "#4c9a6a", "#8c5fb0", "#b64a4a", "#5a8f9a"]


def _txt(x, y, s, size=12, anchor="middle", weight="normal", fill="#222222",
         transform=None):
    t = f' transform="{transform}"' if transform else ""
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" '
            f'text-anchor="{anchor}" font-weight="{weight}" fill="{fill}"{t}>'
            f'{escape(str(s))}</text>')


def _axis(x1, y1, x2, y2, width=1, color="#333333"):
    return (f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
            f'stroke="{color}" stroke-width="{width}"/>')


def _fmt_axis(v):
    av = abs(v)
    if av >= 1000:
        return f"{v:.0f}"
    if av >= 100:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    if av >= 1:
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return f"{v:.3f}".rstrip("0").rstrip(".")


def _frame(title, subtitle, y_title):
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" role="img" aria-label="{escape(title)}">',
        f"<title>{escape(title)}</title>",
        f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
        _txt(W / 2, 24, title, size=15, weight="bold"),
        _txt(W / 2, 44, subtitle, size=11, fill="#555555"),
        _txt(18, (MARGIN_T + H - MARGIN_B) / 2, y_title, size=12,
             transform=f"rotate(-90 18 {(MARGIN_T + H - MARGIN_B) / 2:.2f})"),
    ]
    return parts


def _plot_box():
    return MARGIN_L, MARGIN_T, W - MARGIN_R, H - MARGIN_B


def _draw_y_ticks(parts, ymax, y_title_y0=0):
    left, top, right, bottom = _plot_box()
    ticks = 5
    for i in range(ticks + 1):
        val = ymax * i / ticks
        y = bottom - (bottom - top) * i / ticks
        parts.append(_axis(left, y, right, y, width=0.5, color="#dddddd"))
        parts.append(_txt(left - 8, y + 4, _fmt_axis(val), size=11, anchor="end"))
    parts.append(_axis(left, bottom, right, bottom))
    parts.append(_axis(left, top, left, bottom))
    return left, top, right, bottom


def _nice_ymax(vmax):
    if vmax is None or vmax <= 0:
        return 1.0
    return vmax * 1.12


def histogram_counts(values, bins=None):
    """Return the exact binning/counts behind histogram_svg (for evidence)."""
    if not values:
        return {"n": 0, "bins": 0, "edges": [], "counts": [], "bin_width": None,
                "lo": None, "hi": None, "note": "no non-missing values"}
    lo, hi = min(values), max(values)
    if bins is None:
        bins = _choose_bins(values)
    if hi == lo:
        lo -= 0.5
        hi += 0.5
    width = (hi - lo) / bins
    counts = [0] * bins
    for v in values:
        idx = int((v - lo) / width)
        if idx >= bins:
            idx = bins - 1
        if idx < 0:
            idx = 0
        counts[idx] += 1
    edges = [round(lo + i * width, 10) for i in range(bins + 1)]
    return {"n": len(values), "bins": bins, "edges": edges, "counts": counts,
            "bin_width": round(width, 10), "lo": round(lo, 10), "hi": round(hi, 10),
            "note": "equal-width bins; last bin includes the maximum"}


def histogram_svg(values, title, x_title, n_missing=0, bins=None):
    """values: list of floats (already non-missing)."""
    left, top, right, bottom = _plot_box()
    parts = _frame(title, f"n={len(values)}（非缺失）；缺失 {n_missing}；纵轴为频数",
                   "频数")
    if not values:
        parts.append(_txt(W / 2, H / 2, "无可用数值", size=14, fill="#888888"))
        parts.append("</svg>")
        return "\n".join(parts)
    data = histogram_counts(values, bins=bins)
    lo, hi, bins, width, counts = (data["lo"], data["hi"], data["bins"],
                                   data["bin_width"], data["counts"])
    ymax = _nice_ymax(max(counts))
    left, top, right, bottom = _draw_y_ticks(parts, ymax)
    plot_w = right - left
    plot_h = bottom - top
    bw = plot_w / bins
    for i, c in enumerate(counts):
        x = left + i * bw
        y = bottom - plot_h * c / ymax
        hgt = bottom - y
        parts.append(
            f'<rect x="{x + bw * 0.06:.2f}" y="{y:.2f}" width="{max(bw * 0.88, 0.5):.2f}" '
            f'height="{max(hgt, 0):.2f}" fill="{COLORS[0]}" fill-opacity="0.85"/>')
        if c > 0:
            parts.append(_txt(x + bw / 2, y - 3, str(c), size=10))
    # x ticks: min, quartiles, max (at most 6 labels)
    edges = sorted({0, bins // 4, bins // 2, (3 * bins) // 4, bins - 1})
    for i in edges:
        x = left + (i + 0.5) * bw
        parts.append(_axis(x, bottom, x, bottom + 4))
        parts.append(_txt(x, bottom + 18, _fmt_axis(lo + i * width), size=10))
    parts.append(_txt((left + right) / 2, H - 26, x_title, size=12))
    parts.append(_txt((left + right) / 2, H - 8, "(分箱：等宽，边界见 figures[].data)", size=10,
                      fill="#777777"))
    parts.append("</svg>")
    return "\n".join(parts)


def _choose_bins(values):
    n = len(values)
    s = sorted(values)
    if n >= 4:
        q1 = s[int(0.25 * (n - 1))]
        q3 = s[int(0.75 * (n - 1))]
        iqr = q3 - q1
        if iqr > 0:
            h = 2 * iqr / (n ** (1 / 3))
            if h > 0:
                k = int(math.ceil((max(s) - min(s)) / h))
                return max(5, min(20, k))
    return max(5, min(20, int(math.ceil(math.log2(max(n, 2))) + 1)))


def mean_bar_svg(labels, means, sds, ns, title, y_title,
                 subtitle="误差线 = 1 SD（样本标准差）；横轴标注组样本量；纵轴从 0 起"):
    left, top, right, bottom = _plot_box()
    parts = _frame(title, subtitle, y_title)
    if not labels:
        parts.append(_txt(W / 2, H / 2, "无分组比较", size=14, fill="#888888"))
        parts.append("</svg>")
        return "\n".join(parts)
    tops = [(m or 0) + (s or 0) for m, s in zip(means, sds)]
    ymax = _nice_ymax(max(tops) if tops else 1)
    left, top, right, bottom = _draw_y_ticks(parts, ymax)
    plot_w = right - left
    plot_h = bottom - top
    k = len(labels)
    slot = plot_w / k
    bw = min(slot * 0.55, 90)
    for i, (lab, m, sd, n) in enumerate(zip(labels, means, sds, ns)):
        cx = left + slot * (i + 0.5)
        m = m if m is not None else 0
        sd = sd if sd is not None else 0
        y = bottom - plot_h * m / ymax
        parts.append(
            f'<rect x="{cx - bw / 2:.2f}" y="{y:.2f}" width="{bw:.2f}" '
            f'height="{max(bottom - y, 0):.2f}" fill="{COLORS[i % len(COLORS)]}" '
            f'fill-opacity="0.88"/>')
        if sd and sd > 0:
            y_hi = bottom - plot_h * min(m + sd, ymax) / ymax
            y_lo = bottom - plot_h * max(m - sd, 0) / ymax
            parts.append(_axis(cx, y_hi, cx, y_lo, width=1.4, color="#222222"))
            parts.append(_axis(cx - 5, y_hi, cx + 5, y_hi, width=1.4, color="#222222"))
            parts.append(_axis(cx - 5, y_lo, cx + 5, y_lo, width=1.4, color="#222222"))
        parts.append(_txt(cx, y - 7, _fmt_axis(m), size=10))
        parts.append(_txt(cx, bottom + 18, lab, size=11))
        parts.append(_txt(cx, bottom + 34, f"n={n}", size=10, fill="#555555"))
    parts.append("</svg>")
    return "\n".join(parts)


def missing_bar_svg(columns, counts, total, title, subtitle=None):
    labels = [c for c, n in zip(columns, counts)]
    rates = [100.0 * n / total if total else 0.0 for n in counts]
    if subtitle is None:
        subtitle = "仅列缺失非零的字段；纵轴为缺失率（%）"
    parts = _frame(title, subtitle, "缺失率 (%)")
    if not labels:
        parts.append(_txt(W / 2, H / 2, "无缺失", size=14, fill="#888888"))
        parts.append("</svg>")
        return "\n".join(parts)
    ymax = _nice_ymax(max(rates) if rates else 1)
    left, top, right, bottom = _draw_y_ticks(parts, ymax)
    plot_w = right - left
    plot_h = bottom - top
    k = len(labels)
    slot = plot_w / k
    bw = min(slot * 0.55, 80)
    for i, (lab, rate, cnt) in enumerate(zip(labels, rates, counts)):
        cx = left + slot * (i + 0.5)
        y = bottom - plot_h * rate / ymax
        parts.append(
            f'<rect x="{cx - bw / 2:.2f}" y="{y:.2f}" width="{bw:.2f}" '
            f'height="{max(bottom - y, 0):.2f}" fill="{COLORS[4]}" fill-opacity="0.85"/>')
        parts.append(_txt(cx, y - 5, f"{rate:.1f}% ({cnt})", size=10))
        parts.append(_txt(cx, bottom + 18, lab, size=10))
    parts.append("</svg>")
    return "\n".join(parts)
