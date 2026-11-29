#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the constructed theory-paper fixture for buct-20261126-03.

Writes into ../data:
    paper.pdf          4 pages, 12 display equations numbered (1)-(12), a
                       Symbols section that defines every symbol, and two
                       symbols set in a Symbol subset font that carries no
                       ToUnicode CMap.
    ground_truth.json  scoring reference: equations (number/page/text),
                       symbol table (symbol/meaning/first equation), the two
                       unidentified tokens, and the statistics block.

The PDF is written by hand (no third-party library).  Formula notation is the
ASCII transliteration the fixture declares on page 1 (Lp, dP, sigma, mu,
delta, ...), so the text layer is unambiguous; the two unidentified symbols are
raw bytes 0xE1 and 0xF2 in font /F2, which is exactly the case a real extractor
cannot resolve without a ToUnicode CMap.
"""

import json
import math
from pathlib import Path

W, H = 612.0, 792.0
MARGIN = 54.0
TEXT_W = W - 2 * MARGIN
TITLE_SIZE = 15.0
HEAD_SIZE = 11.5
BODY_SIZE = 9.5
SMALL = 8.5
LEAD = 11.6
CW = 0.505 * BODY_SIZE          # advance estimate shared with the parser
EQ_X = 126.0
NUM_X = W - MARGIN - 24.0

DATA = Path(__file__).resolve().parent.parent / "data"


def esc(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def glyph_octets(raw):
    return "".join("\\%03o" % b for b in raw)


class Doc:
    def __init__(self):
        self.pages = []

    def page(self):
        self.pages.append([])
        return self.pages[-1]

    def text(self, pg, x, y, s, size=BODY_SIZE, font="F1"):
        pg.append("BT /%s %.2f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET" % (font, size, x, y, esc(s)))

    def raw_glyph(self, pg, x, y, raw, size=BODY_SIZE, font="F2"):
        pg.append("BT /%s %.2f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET" % (font, size, x, y, glyph_octets(raw)))

    def rule(self, pg, x1, y1, x2, y2, width=0.6):
        pg.append("%.2f w %.2f %.2f m %.2f %.2f l S" % (width, x1, y1, x2, y2))


def wrap(text, size, width=TEXT_W):
    cpl = max(20, int(width / (0.505 * size)))
    words, lines, cur = text.split(), [], ""
    for wd in words:
        cand = (cur + " " + wd).strip()
        if len(cand) <= cpl:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def para(pg, y, text, size=BODY_SIZE, gap=5.0):
    lead = LEAD * size / BODY_SIZE
    for ln in wrap(text, size):
        pg["doc"].text(pg["lines"], MARGIN, y, ln, size)
        y -= lead
    return y - gap


def heading(pg, y, text, size=HEAD_SIZE, gap=4.0):
    pg["doc"].text(pg["lines"], MARGIN, y, text, size)
    return y - (LEAD + 2.0) * (size / BODY_SIZE) - gap


def equation(pg, y, num, parts):
    """parts: [(font, payload, lead_chars)]; lead_chars is the gap in char widths."""
    x = EQ_X
    for font, payload, lead in parts:
        x += lead * CW
        if font == "F1":
            pg["doc"].text(pg["lines"], x, y, payload, BODY_SIZE, "F1")
        else:
            pg["doc"].raw_glyph(pg["lines"], x, y, payload, BODY_SIZE, "F2")
        x += len(payload) * CW
    pg["doc"].text(pg["lines"], NUM_X, y, "(%d)" % num, BODY_SIZE, "F1")
    return y - LEAD - 4.0


U1 = b"\xe1"
U2 = b"\xf2"
U1_TEXT = "[U1]"
U2_TEXT = "[U2]"

# number, page, parts, flattened text (unidentified glyphs as [U1]/[U2])
EQUATIONS = [
    (1, 1, [("F1", "J = Lp (dP - sigma dPi)", 0)], "J = Lp (dP - sigma dPi)"),
    (2, 1, [("F1", "Js = Ps dc + (1 - sigma) J cm", 0)], "Js = Ps dc + (1 - sigma) J cm"),
    (3, 1, [("F1", "R = 1 - cp / cf", 0)], "R = 1 - cp / cf"),
    (4, 2, [("F1", "Lp = rp^2 / (8 mu delta)", 0)], "Lp = rp^2 / (8 mu delta)"),
    (5, 2, [("F1", "delta = delta0 (1 -", 0), ("F2", U1, 1), ("F1", ")", 0)],
     "delta = delta0 (1 - %s)" % U1_TEXT),
    (6, 2, [("F1", "mu = mu0 exp(Ea / (Rg T))", 0)], "mu = mu0 exp(Ea / (Rg T))"),
    (7, 2, [("F1", "dPi = i Rg T dc", 0)], "dPi = i Rg T dc"),
    (8, 3, [("F1", "Pe = J delta / D", 0)], "Pe = J delta / D"),
    (9, 3, [("F1", "Re = rho u dh / mu", 0)], "Re = rho u dh / mu"),
    (10, 3, [("F1", "Sc = mu / (rho D)", 0)], "Sc = mu / (rho D)"),
    (11, 4, [("F1", "Sh =", 0), ("F2", U2, 1), ("F1", "Re^0.8 Sc^0.33", 1)],
     "Sh = %s Re^0.8 Sc^0.33" % U2_TEXT),
    (12, 4, [("F1", "k = Sh D / dh", 0)], "k = Sh D / dh"),
]

MEANINGS = {
    "J": "permeate flux (L m-2 h-1)",
    "Lp": "hydraulic permeability (L m-2 h-1 bar-1)",
    "dP": "transmembrane pressure (bar)",
    "sigma": "reflection coefficient (-)",
    "dPi": "osmotic pressure difference (bar)",
    "Js": "solute flux (mol m-2 s-1)",
    "Ps": "solute permeability (m s-1)",
    "dc": "concentration difference (mol m-3)",
    "cm": "mean solute concentration in the pore (mol m-3)",
    "R": "observed rejection (-)",
    "cp": "permeate concentration (mol m-3)",
    "cf": "feed concentration (mol m-3)",
    "rp": "mean pore radius (m)",
    "mu": "dynamic viscosity (Pa s)",
    "delta": "effective selective-layer thickness (m)",
    "delta0": "reference thickness at zero compression (m)",
    "mu0": "viscosity at the reference temperature (Pa s)",
    "Ea": "activation energy for viscous flow (J mol-1)",
    "Rg": "universal gas constant (J mol-1 K-1)",
    "T": "absolute temperature (K)",
    "i": "van 't Hoff factor (-)",
    "Pe": "Peclet number (-)",
    "D": "diffusivity (m2 s-1)",
    "Re": "Reynolds number (-)",
    "rho": "density (kg m-3)",
    "u": "cross-flow velocity (m s-1)",
    "dh": "hydraulic diameter (m)",
    "Sc": "Schmidt number (-)",
    "Sh": "Sherwood number (-)",
    "k": "mass transfer coefficient (m s-1)",
}

SYMBOL_ORDER = sorted(MEANINGS)

P1 = {
    "title": "Transport Theory of Stagnant-Layer Polarisation in Ultrafiltration",
    "authors": "L. Wang, Y. Chen, H. Zhang   |   School of Materials Science, Beijing University of Chemical Technology",
    "abstract": (
        "A one-dimensional transport model is developed for the stagnant layer that forms above an "
        "ultrafiltration membrane. The model couples the Kedem-Katchalsky relations to a boundary-layer "
        "mass balance and closes the system with a Sherwood correlation. Formula notation in this paper is "
        "written in plain ASCII so that the text layer stays unambiguous: sigma is the reflection "
        "coefficient, dP the transmembrane pressure and dPi the osmotic pressure difference. All symbols "
        "are listed in the Symbols section on the last page."
    ),
    "intro1": (
        "The flux of a membrane is limited by the layer of concentrated solute that builds up on its "
        "high-pressure side. The thickness of that layer is set by the balance between convective delivery "
        "and back diffusion, and it changes both the driving force and the observed rejection."
    ),
    "intro2": (
        "Earlier treatments either neglected the osmotic term or assumed a constant layer thickness. Both "
        "assumptions fail when the cross-flow velocity is low and the feed is concentrated. The model below "
        "keeps the osmotic term and lets the thickness respond to the local pressure."
    ),
    "theory": (
        "The membrane is treated as a thin selective layer with uniform properties. The volumetric flux and "
        "the solute flux follow the Kedem-Katchalsky relations, and the observed rejection is formed from "
        "the permeate and feed concentrations."
    ),
    "theory_intro": "The three relations below define the fluxes and the rejection.",
}
P2 = {
    "head": "2.1 Transport coefficients",
    "para1": (
        "The hydraulic permeability of a layer of uniform pores follows from the Hagen-Poiseuille relation. "
        "The layer compresses with pressure, so its thickness is written relative to the uncompressed "
        "reference value; the factor that describes the porosity is printed from the Symbol font and is not "
        "known to the text extractor."
    ),
    "para2": (
        "The viscosity of the permeate is temperature dependent and follows an Arrhenius form. The osmotic "
        "pressure difference across the layer is written with the van 't Hoff relation, which closes the "
        "driving force of the flux equation."
    ),
}
P3 = {
    "head": "3. Dimensionless groups",
    "para1": (
        "Three dimensionless groups control the layer. The Peclet number compares convection to diffusion "
        "across the layer, the Reynolds number fixes the flow regime in the channel, and the Schmidt number "
        "is a property of the permeate."
    ),
    "para2": (
        "The groups are formed from the same symbols as the flux equations, so no new quantity is "
        "introduced on this page. Their numerical values for the present channel are reported in the "
        "worked example."
    ),
}
P4 = {
    "head": "4. Mass transfer coefficient",
    "para1": (
        "The mass transfer coefficient follows from the Sherwood number and the hydraulic diameter. One "
        "factor in the correlation is printed from the Symbol font as well; it is a fitted constant and the "
        "extractor cannot resolve its glyph, so it is reported as unidentified rather than guessed."
    ),
}


def flatten(t):
    return " ".join(t.split())


def tokenize(text):
    import re
    cleaned = re.sub(r"\[U\d+\]", " ", text)
    toks = re.findall(r"[A-Za-z][A-Za-z0-9]*", cleaned)
    return [t for t in toks if t not in ("exp", "ln")]


def build_truth():
    first = {}
    for num, page, parts, text in EQUATIONS:
        for tok in tokenize(text):
            first.setdefault(tok, num)
    assert set(first) == set(MEANINGS), (set(first) ^ set(MEANINGS))
    page_of = {num: page for num, page, _, _ in EQUATIONS}
    symbols = []
    for sym in sorted(first, key=lambda s: (first[s], s)):
        symbols.append({"symbol": sym, "meaning": MEANINGS[sym], "first_eq": first[sym],
                        "first_page": page_of[first[sym]], "status": "identified"})
    unidentified = [
        {"tag": "U1", "raw_hex": U1.hex(), "page": page_of[5], "first_eq": 5, "font": "F2",
         "status": "unidentified", "meaning": "unidentified"},
        {"tag": "U2", "raw_hex": U2.hex(), "page": page_of[11], "first_eq": 11, "font": "F2",
         "status": "unidentified", "meaning": "unidentified"},
    ]
    return {
        "fixture": "constructed_theory_paper",
        "fixture_note": "Not a real paper: 4 generated pages, 12 display equations, ASCII-transliterated notation.",
        "pages": 4,
        "notation": "ASCII transliteration: sigma, dP, dPi, mu, delta, rho; two symbols are raw Symbol-font bytes.",
        "equations": [{"number": n, "page": p, "text": flatten(t)} for n, p, _, t in EQUATIONS],
        "equation_pages": {str(n): p for n, p, _, _ in EQUATIONS},
        "symbols": symbols,
        "unidentified": unidentified,
        "stats": {
            "equations": len(EQUATIONS),
            "symbols_total": len(symbols) + len(unidentified),
            "identified": len(symbols),
            "unidentified": len(unidentified),
        },
    }


def to_pdf(doc):
    objs = []

    def add(s):
        objs.append(s)
        return len(objs)

    font_id = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    symbol_id = add("<< /Type /Font /Subtype /Type1 /BaseFont /Symbol /Encoding /SymbolEncoding >>")
    pages_id_placeholder = len(objs) + 1 + len(doc.pages) * 2
    page_ids = []
    for content_lines in doc.pages:
        stream = "\n".join(content_lines)
        content_id = add("<< /Length %d >>\nstream\n%s\nendstream" % (len(stream.encode("latin-1")), stream))
        page_id = add(
            "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.0f %.0f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
            % (pages_id_placeholder, W, H, font_id, symbol_id, content_id)
        )
        page_ids.append(page_id)
    pages_id = add("<< /Type /Pages /Count %d /Kids [%s] >>" % (len(page_ids), " ".join("%d 0 R" % p for p in page_ids)))
    catalog_id = add("<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % i).encode()
        out += body.encode("latin-1")
        out += b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n" % (len(objs) + 1)).encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, catalog_id, xref)).encode()
    return bytes(out)


def build():
    doc = Doc()
    eq_by_page = {}
    for num, page, parts, text in EQUATIONS:
        eq_by_page.setdefault(page, []).append((num, parts))

    # ------------------------------------------------------------------ page 1
    pg = {"doc": doc, "lines": doc.page()}
    y = H - 70
    for ln in wrap(P1["title"], TITLE_SIZE):
        doc.text(pg["lines"], MARGIN, y, ln, TITLE_SIZE)
        y -= 18.0
    y -= 2
    doc.text(pg["lines"], MARGIN, y, P1["authors"], SMALL)
    doc.rule(pg["lines"], MARGIN, y - 6, W - MARGIN, y - 6, 0.8)
    y -= 26
    y = heading(pg, y, "Abstract")
    y = para(pg, y, P1["abstract"], gap=10.0)
    y = heading(pg, y, "1. Introduction")
    y = para(pg, y, P1["intro1"])
    y = para(pg, y, P1["intro2"])
    y = heading(pg, y, "2. Theory")
    y = para(pg, y, P1["theory"], gap=2.0)
    y = para(pg, y, P1["theory_intro"], gap=8.0)
    for num, parts in eq_by_page.get(1, []):
        y = equation(pg, y, num, parts)

    # ------------------------------------------------------------------ page 2
    pg = {"doc": doc, "lines": doc.page()}
    y = H - 74
    y = heading(pg, y, P2["head"])
    y = para(pg, y, P2["para1"], gap=6.0)
    for num, parts in eq_by_page.get(2, [])[:2]:
        y = equation(pg, y, num, parts)
    y -= 4
    y = para(pg, y, P2["para2"], gap=6.0)
    for num, parts in eq_by_page.get(2, [])[2:]:
        y = equation(pg, y, num, parts)

    # ------------------------------------------------------------------ page 3
    pg = {"doc": doc, "lines": doc.page()}
    y = H - 74
    y = heading(pg, y, P3["head"])
    y = para(pg, y, P3["para1"], gap=8.0)
    for num, parts in eq_by_page.get(3, []):
        y = equation(pg, y, num, parts)
    y -= 2
    y = para(pg, y, P3["para2"], gap=6.0)

    # ------------------------------------------------------------------ page 4
    pg = {"doc": doc, "lines": doc.page()}
    y = H - 74
    y = heading(pg, y, P4["head"])
    y = para(pg, y, P4["para1"], gap=8.0)
    for num, parts in eq_by_page.get(4, []):
        y = equation(pg, y, num, parts)
    y -= 6
    y = heading(pg, y, "Symbols")
    for sym in SYMBOL_ORDER:
        doc.text(pg["lines"], MARGIN, y, "%s: %s" % (sym, MEANINGS[sym]), SMALL)
        y -= LEAD * (SMALL / BODY_SIZE)

    return doc


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    doc = build()
    pdf = to_pdf(doc)
    (DATA / "paper.pdf").write_bytes(pdf)
    truth = build_truth()
    (DATA / "ground_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", DATA / "paper.pdf", len(pdf), "bytes")
    print("pages", len(doc.pages), "equations", len(EQUATIONS), "symbols", len(truth["symbols"]),
          "unidentified", len(truth["unidentified"]))


if __name__ == "__main__":
    main()
