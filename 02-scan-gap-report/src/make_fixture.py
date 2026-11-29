#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the constructed hybrid-scan fixture for buct-20261126-02.

Writes into ../data:
    paper.pdf          3 pages.  p1-p2 carry a raster image only (no text
                       layer at all); p3 carries a born-digital text layer.
    scan_manifest.json the page map that ships with the digitisation job
                       (input, not an extraction result).
    ground_truth.json  scoring reference for the coverage report.

The PDF is written by hand (no third-party library).  Every page is wrapped in
a 1.4 deg page transform, and page 3 carries a running head and a folio, so the
extractor has to survive skew and header noise.  The image pages are a genuine
/Subtype /Image XObject drawn under the page transform, so a viewer shows a
grey noisy block where a scan would be - and any text extractor sees nothing.
"""

import json
import math
from pathlib import Path

W, H = 612.0, 792.0
MARGIN = 54.0
TEXT_W = W - 2 * MARGIN
SKEW_DEG = 1.4
SKEW_CS = math.cos(math.radians(SKEW_DEG))
SKEW_SN = math.sin(math.radians(SKEW_DEG))
HEAD_SIZE = 11.5
BODY_SIZE = 9.5
SMALL = 8.5
LEAD = 11.6

DATA = Path(__file__).resolve().parent.parent / "data"


def esc(s):
    return s.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def glyph_octets(raw):
    """Literal-string body for raw bytes, octal-escaped so the stream stays ASCII."""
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

    def rect(self, pg, x, y, w, h, gray=0.9):
        pg.append("%.2f g %.2f %.2f %.2f %.2f re f 0 g" % (gray, x, y, w, h))


class Page:
    def __init__(self, doc):
        self.doc = doc
        self.lines = doc.page()
        self.lines.append("q %.4f %.4f %.4f %.4f %.3f %.3f cm" % (
            SKEW_CS, SKEW_SN, -SKEW_SN, SKEW_CS, *skew_translation()))

    def close(self):
        self.lines.append("Q")

    def text(self, x, y, s, size=BODY_SIZE, font="F1"):
        self.doc.text(self.lines, x, y, s, size, font)

    def raw_glyph(self, x, y, raw, size=BODY_SIZE, font="F2"):
        self.doc.raw_glyph(self.lines, x, y, raw, size, font)


def skew_translation():
    """Rotation about the page centre: translate(c) . rotate . translate(-c)."""
    cx, cy = W / 2.0, H / 2.0
    tx = cx - SKEW_CS * cx + SKEW_SN * cy
    ty = cy - SKEW_SN * cx - SKEW_CS * cy
    return tx, ty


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


def para(pg, y, text, size=BODY_SIZE, lead=None, gap=4.0):
    lead = lead or (LEAD * size / BODY_SIZE)
    for ln in wrap(text, size):
        pg.text(MARGIN, y, ln, size)
        y -= lead
    return y - gap


def heading(pg, y, text, size=HEAD_SIZE):
    pg.text(MARGIN, y, text, size)
    return y - (LEAD + 2.0) * (size / BODY_SIZE) - 2.0


# ---------------------------------------------------------------- source text
BODY3 = (
    "The selective layer controls both the flux and the rejection of the membrane. Solute transport is "
    "described by a solution-diffusion model in which the local flux is proportional to the concentration "
    "gradient across the layer. At high pressure the convective term dominates and the rejection approaches "
    "a plateau. The measured rejection of the 66 kDa protein rises from 92.1% for the pristine membrane to "
    "98.6% after 6 h of deposition, which is consistent with a pore radius that shrinks from 4.2 nm to "
    "3.1 nm."
)
BODY4 = (
    "Concentration polarisation raises the solute concentration at the membrane surface above the bulk "
    "value. The boundary layer thickness is set by the balance between convective delivery and back "
    "diffusion. A Sherwood correlation of the form Sh = 0.023 Re^0.8 Sc^0.33 reproduces the measured mass "
    "transfer coefficient within 8% over the Reynolds range 400 to 2400. The corrected wall concentration "
    "lowers the apparent rejection by less than one percentage point in all runs."
)
BODY5 = (
    "Polydopamine deposition for 6 h gives the best compromise between permeability and selectivity for "
    "the membranes studied here. The contact angle falls to 42.8 deg and the flux recovery ratio after "
    "three cycles reaches 88.5%. Long-term chlorine stability was not tested and remains open."
)
REFS = [
    "1. Chen Y., Wang L., Zhang H. Polydopamine-coated polyethersulfone membranes. J. Membr. Sci. Eng. "
    "44 (2026) 137-149.",
    "2. Lee H., Dellatore S. M., Miller W. M. Mussel-inspired surface chemistry for multifunctional "
    "coatings. Science 318 (2007) 426-430.",
    "3. Mulder M. Basic Principles of Membrane Technology. Kluwer, Dordrecht, 1996.",
]
RUNNING_HEAD = "Journal of Membrane Science and Engineering  Vol. 44, No. 3 (2026) 137-149"
FOLIO = "- 137 -"


def first_sentence(text):
    t = " ".join(text.split())
    m = t.find(". ")
    return t[:m + 1] if m >= 0 else t


def image_object():
    """32x32 grey noise, ASCIIHexDecode: an image, not a vector fill."""
    px = bytearray()
    for yy in range(32):
        for xx in range(32):
            px.append(180 + ((xx * 7 + yy * 13) % 41))
    hexed = px.hex().encode("ascii") + b">"
    body = ("<< /Type /XObject /Subtype /Image /Width 32 /Height 32 /ColorSpace /DeviceGray "
            "/BitsPerComponent 8 /Filter /ASCIIHexDecode /Length %d >>\nstream\n" % len(hexed)).encode("ascii")
    body += hexed + b"\nendstream"
    assert b"endobj" not in body
    return body.decode("latin-1")


def to_pdf(doc, with_image=True):
    objs = []

    def add(s):
        objs.append(s)
        return len(objs)

    font_id = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    image_id = add(image_object()) if with_image else None

    pages_id_placeholder = len(objs) + 1 + len(doc.pages) * 2
    page_ids = []
    for content_lines in doc.pages:
        stream = "\n".join(content_lines)
        content_id = add("<< /Length %d >>\nstream\n%s\nendstream" % (len(stream.encode("latin-1")), stream))
        xobj = " /XObject << /Im1 %d 0 R >>" % image_id if image_id else ""
        page_id = add(
            "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.0f %.0f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >>%s >> /Contents %d 0 R >>"
            % (pages_id_placeholder, W, H, font_id, font_id, xobj, content_id)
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

    # ---------------------------------------------------------- p1, image only
    p1 = Page(doc)
    p1.lines.append("q %.2f 0 0 %.2f 0 0 cm /Im1 Do Q" % (W, H))
    p1.close()

    # ---------------------------------------------------------- p2, image only
    p2 = Page(doc)
    p2.lines.append("q %.2f 0 0 %.2f 0 0 cm /Im1 Do Q" % (W, H))
    p2.close()

    # ------------------------------------------------- p3, born-digital text layer
    p3 = Page(doc)
    p3.text(MARGIN, H - 34, RUNNING_HEAD, SMALL)
    p3.text(MARGIN, 34, FOLIO, SMALL)

    y = H - 84
    y = heading(p3, y, "3. Transport through the selective layer")
    y = para(p3, y, BODY3)
    y = heading(p3, y, "4. Concentration polarisation and mass transfer")
    y = para(p3, y, BODY4)
    y = heading(p3, y, "5. Conclusions")
    y = para(p3, y, BODY5)

    y -= 6
    p3.text(MARGIN, y, "References", HEAD_SIZE)
    y -= LEAD * (HEAD_SIZE / BODY_SIZE)
    for ref in REFS:
        for ln in wrap(ref, SMALL):
            p3.text(MARGIN, y, ln, SMALL)
            y -= LEAD * (SMALL / BODY_SIZE)
        y -= 2.0
    p3.close()

    truth = {
        "fixture": "constructed_hybrid_scan",
        "fixture_note": "Not a real paper: p1-p2 are a raster placeholder with no text layer, p3 is a born-digital page.",
        "pages": 3,
        "skew_deg": SKEW_DEG,
        "image_only_pages": [1, 2],
        "text_pages": [3],
        "target_items": 8,
        "found": [
            {"id": "sec3", "page": 3, "opening": first_sentence(BODY3)},
            {"id": "sec4", "page": 3, "opening": first_sentence(BODY4)},
            {"id": "sec5", "page": 3, "opening": first_sentence(BODY5)},
            {"id": "refs", "page": 3, "opening": " ".join(REFS[0].split())},
        ],
        "missing": [
            {"id": "title", "page": 1, "reason": "page image-only: no text layer to extract"},
            {"id": "abstract", "page": 1, "reason": "page image-only: no text layer to extract"},
            {"id": "sec1", "page": 2, "reason": "page image-only: no text layer to extract"},
            {"id": "sec2", "page": 2, "reason": "page image-only: no text layer to extract"},
        ],
        "noise": [
            {"page": 3, "kind": "running_head", "text": RUNNING_HEAD},
            {"page": 3, "kind": "folio", "text": FOLIO},
        ],
    }
    manifest = {
        "profile": "constructed hybrid scan: p1-p2 raster only, p3 born-digital text layer",
        "note": "Page map of the digitisation job. Input to the pipeline; it carries block identity only, never body text.",
        "pages": 3,
        "page_map": [
            {"page": 1, "role": "front_matter", "expected_items": [
                {"id": "title", "kind": "title", "label": "标题"},
                {"id": "abstract", "kind": "abstract", "label": "摘要"},
            ]},
            {"page": 2, "role": "body_part_1", "expected_items": [
                {"id": "sec1", "kind": "section_body", "label": "第 1 章正文"},
                {"id": "sec2", "kind": "section_body", "label": "第 2 章正文"},
            ]},
            {"page": 3, "role": "body_part_2", "expected_items": [
                {"id": "sec3", "kind": "section_body", "label": "第 3 章正文"},
                {"id": "sec4", "kind": "section_body", "label": "第 4 章正文"},
                {"id": "sec5", "kind": "section_body", "label": "第 5 章正文"},
                {"id": "refs", "kind": "references", "label": "参考文献"},
            ]},
        ],
    }
    expected_total = sum(len(p["expected_items"]) for p in manifest["page_map"])
    assert expected_total == truth["target_items"], expected_total
    return doc, truth, manifest


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    doc, truth, manifest = build()
    pdf = to_pdf(doc)
    (DATA / "paper.pdf").write_bytes(pdf)
    (DATA / "ground_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (DATA / "scan_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", DATA / "paper.pdf", len(pdf), "bytes")
    print("pages", len(doc.pages), "target items", truth["target_items"])


if __name__ == "__main__":
    main()
