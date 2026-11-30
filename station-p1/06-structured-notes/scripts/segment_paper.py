#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Split extracted paper text into a stable paragraph index (the anchor base).

Nothing is written to the notes yet: this step only decides *where* evidence can
live. Every paragraph gets an id `P0001..`, a section id, a role and a page (or
null when the material has no page information). Notes anchor to those ids, and
`notes_qc.py` refuses anchors that do not resolve here.

Usage
----
    python3 scripts/segment_paper.py --input /app/work/paper.txt \
        --out /app/work/index.json --md /app/work/index.md

Input is plain text: the output of the platform PDF text tool, an OCR pass, or a
Markdown/plain-text source. A PDF path is rejected on purpose - text extraction
is a separate, explicit step so its quality can be judged before segmenting.

Exit codes: 0 ok, 2 unusable input (no text / PDF path / empty after cleanup).
"""

import argparse
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anchorlib import CJK_RE, has_cjk, load_json, norm_ws, utf8_stdout  # noqa: E402

VERSION = "1.0"

PAGE_MARK = re.compile(
    r"^\s*[-=_—–\*]{2,}\s*(?:page|pg|p)\.?\s*(\d{1,4})\s*[-=_—–\*]{2,}\s*$", re.I
)
PAGE_BRACKET = re.compile(r"^\s*\[{1,2}\s*(?:page|p)\.?\s*(\d{1,4})\s*\]{1,2}\s*$", re.I)
TOC_DOTS = re.compile(r"\.{2,}\s*\d{1,4}\s*$")
TOC_TRAILING = re.compile(r"\S\s{2,}\d{1,4}\s*$")
MD_HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
NUM_HEAD = re.compile(r"^((?:\d+\.)*\d+)\s*[.)]?\s+(\S.*)$")
ROMAN_HEAD = re.compile(r"^([IVX]{1,6})\.\s+(\S.*)$")
CAPTION = re.compile(r"^(fig(?:ure)?\.?|tab(?:le)?\.?)\s+(\d+[a-zA-Z]?)\b", re.I)
BULLET = re.compile(r"^(?:[-•\*·●○▪]|\(\d+\)|\d+[.)])\s+")

# Function words that almost never appear in a section title but do appear in
# ordinary sentences. Used to keep running text from being promoted to a heading.
SENTENCE_STOP = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being", "has",
    "have", "had", "we", "our", "this", "that", "these", "those", "can", "may",
    "will", "would", "should", "could", "showed", "shows", "show", "did", "does",
    "do", "not", "no", "there", "it", "its", "they", "their",
}


# --------------------------------------------------------------------------- #
# text cleanup
# --------------------------------------------------------------------------- #
def read_text(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def normalize_text(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00ad", "")  # soft hyphen
    for bad, good in (("\ufb01", "fi"), ("\ufb02", "fl"), ("\ufb00", "ff"),
                      ("\ufb03", "ffi"), ("\ufb04", "ffl")):
        text = text.replace(bad, good)
    text = text.replace("\u00a0", " ").replace("\u2009", " ").replace("\u202f", " ")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\t", "    ")
    lines = []
    for line in text.split("\n"):
        line = re.sub(r"^\s*(?:>\s*)+", "", line)  # markdown blockquote markers
        if line.count("**") >= 2 and line.count("**") % 2 == 0:
            line = line.replace("**", "")
        lines.append(line)
    text = "\n".join(lines)
    out = []
    for ch in text:
        if ch in "\n\f":
            out.append(ch)
        elif unicodedata.category(ch).startswith("C"):
            continue
        else:
            out.append(ch)
    return "".join(out)


def lines_with_pages(text):
    """Return [(page|None, line)] plus whether explicit page markers were used."""
    raw_lines = text.split("\n")
    explicit = any(PAGE_MARK.match(line) or PAGE_BRACKET.match(line) for line in raw_lines)
    lines = []
    page = None
    for chunk in text.split("\f"):
        if not explicit:
            page = 1 if page is None else page + 1
        for line in chunk.split("\n"):
            mark = PAGE_MARK.match(line) or PAGE_BRACKET.match(line)
            if mark:
                page = int(mark.group(1))
                lines.append((page, ""))
                continue
            lines.append((page if page is not None else 1, line))
    return lines, explicit


def is_heading_like(text, roles):
    return detect_heading(text, roles, None) is not None


def drop_running_headers(lines, roles):
    """Drop short lines repeating at page boundaries (running heads/footers)."""
    by_page = {}
    for idx, (page, _text) in enumerate(lines):
        by_page.setdefault(page, []).append(idx)
    boundary = {}
    for page, idxs in by_page.items():
        nonempty = [i for i in idxs if lines[i][1].strip()]
        for i in nonempty[:1] + nonempty[-1:]:
            text = lines[i][1].strip()
            if 3 <= len(text) <= 80 and len(text.split()) <= 12:
                boundary.setdefault(text, set()).add(page)
    repeated = {t for t, pages in boundary.items() if len(pages) >= 3}
    if not repeated:
        return lines, []
    keep, dropped = [], set()
    for idx, (page, text) in enumerate(lines):
        stripped = text.strip()
        if stripped in repeated and not is_heading_like(stripped, roles):
            dropped.add(stripped)
            continue
        keep.append((page, text))
    return keep, sorted(dropped)


# --------------------------------------------------------------------------- #
# headings
# --------------------------------------------------------------------------- #
def load_roles(path):
    data = load_json(path)
    compiled = []
    for role in data.get("roles", []):
        pats = [re.compile(p, re.I) for p in role.get("patterns", [])]
        compiled.append((role["role"], pats))
    return compiled, data


def role_of(title, roles):
    t = norm_ws(title)
    for role, patterns in roles:
        for pat in patterns:
            if pat.match(t):
                return role
    return None


def is_year(num):
    return bool(re.fullmatch(r"(?:19|20)\d{2}", num))


def split_number(title):
    text = norm_ws(title)
    match = NUM_HEAD.match(text)
    if match:
        num, rest = match.group(1), match.group(2)
        if not is_year(num) and not is_year(num.split(".")[0]):
            return num, rest
        return None, text
    match = ROMAN_HEAD.match(text)
    if match:
        return match.group(1), match.group(2)
    return None, text


def plausible_title(rest):
    if not rest or len(rest) > 110:
        return False
    if re.search(r"[.;:,]$", rest):
        return False
    if rest[0].islower():
        return False
    if re.search(r"[=<>%§]", rest):
        return False
    words = rest.split()
    if len(words) > 14:
        return False
    lower = [w.strip(",;:()[]").lower() for w in words[:4]]
    return not any(w in SENTENCE_STOP for w in lower)


def is_toc_line(text):
    if TOC_DOTS.search(text):
        return True
    num, _rest = split_number(text)
    return bool(num and TOC_TRAILING.search(text) and len(text) <= 100)


def detect_heading(line, roles, state):
    """Return a heading dict, {'toc': True}, or None.

    `state` carries the last accepted major section number and the running
    heading counter; pass None for a stateless "does this look like a heading"
    probe.
    """
    text = line.strip()
    if not text or len(text) > 140:
        return None
    if is_toc_line(text):
        return {"toc": True, "title": text}
    match = MD_HEAD.match(text)
    if match:
        title = match.group(2).strip()
        num, rest = split_number(title)
        level = num.count(".") + 1 if num else len(match.group(1))
        return {"level": level, "number": num, "title": title,
                "core": rest, "role": role_of(rest, roles), "source": "markdown"}
    num, rest = split_number(text)
    if num and plausible_title(rest) and len(text) <= 110:
        if state is not None:
            major = int(re.split(r"[.]", num)[0]) if re.split(r"[.]", num)[0].isdigit() else None
            if major is not None:
                if state["last_major"] is None:
                    if major > 1:
                        return None
                elif major < state["last_major"] or major > state["last_major"] + 1:
                    return None
        return {"level": num.count(".") + 1, "number": num, "title": text,
                "core": rest, "role": role_of(rest, roles), "source": "numbered"}
    role = role_of(text, roles)
    if role and len(text) <= 90 and not re.search(r"[.;:]$", text) and len(text.split()) <= 12:
        return {"level": 1, "number": None, "title": text, "core": text,
                "role": role, "source": "named"}
    return None


# --------------------------------------------------------------------------- #
# paragraphs
# --------------------------------------------------------------------------- #
def join_lines(raw_lines):
    out = ""
    for raw in raw_lines:
        line = raw.strip()
        if not line:
            continue
        if not out:
            out = line
            continue
        if out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        elif out.endswith("-") and line[:1].isdigit():
            out = out[:-1] + line
        elif CJK_RE.search(out[-1]) or CJK_RE.search(line[0]):
            out = out + line
        else:
            out = out + " " + line
    return norm_ws(out)


def classify_kind(text):
    if CAPTION.match(text):
        return "caption"
    if BULLET.match(text):
        return "list"
    return "body"


def segment(text, roles):
    raw_lines, explicit_pages = lines_with_pages(text)
    raw_lines, dropped = drop_running_headers(raw_lines, roles)

    paragraphs, sections, figures, warnings = [], [], [], []
    state = {"lines": [], "page": None}
    current = {"section": None}
    counters = {"duplicate": 0, "toc": 0, "rejected": 0, "unnumbered": 0}
    head_state = {"last_major": None, "total": 0}
    stats = {"toc_skipped": 0, "heading_candidates_rejected": 0}

    if len(norm_ws(text)) < 20:
        return None

    def ensure_front_section(page):
        if current["section"] is not None:
            return
        sec = {
            "order": len(sections) + 1, "section": "FM",
            "title": "(front matter before first heading)",
            "core_title": "(front matter)", "role": "front_matter", "level": 0,
            "page": page, "pid_start": None, "pid_end": None,
            "paragraph_count": 0, "source": "implicit",
        }
        sections.append(sec)
        current["section"] = sec

    def close_paragraph():
        if not state["lines"]:
            return
        text_out = join_lines(state["lines"])
        page = state["page"]
        state["lines"] = []
        state["page"] = None
        if not text_out:
            return
        pid = "P%04d" % (len(paragraphs) + 1)
        kind = classify_kind(text_out)
        ensure_front_section(page)
        sec = current["section"]
        record = {
            "pid": pid,
            "section": sec["section"] if sec else None,
            "section_title": sec["title"] if sec else None,
            "role": sec["role"] if sec else None,
            "page": page,
            "kind": kind,
            "chars": len(text_out),
            "text": text_out,
        }
        paragraphs.append(record)
        if sec is not None:
            sec["pid_end"] = pid
            if not sec["pid_start"]:
                sec["pid_start"] = pid
            sec["paragraph_count"] += 1
        if kind == "caption":
            match = CAPTION.match(text_out)
            figures.append({
                "label": "%s %s" % ("Figure" if match.group(1).lower().startswith("fig") else "Table",
                                    match.group(2)),
                "kind": "figure" if match.group(1).lower().startswith("fig") else "table",
                "number": match.group(2),
                "pid": pid,
                "page": page,
                "caption": text_out[:300],
            })
        if text_out[:1].islower():
            warnings.append({"code": "paragraph_starts_lowercase", "pid": pid,
                             "detail": "possible page-break split inside a sentence"})

    def add_section(heading, page):
        close_paragraph()
        number = heading.get("number")
        if number:
            sid = number
            if any(s["section"] == sid for s in sections):
                counters["duplicate"] += 1
                sid = "%s~%d" % (number, counters["duplicate"])
                warnings.append({"code": "duplicate_section_number", "section": sid,
                                 "detail": "repeated heading number; suffixed to stay unique"})
        else:
            counters["unnumbered"] += 1
            sid = "S%d" % counters["unnumbered"]
        sec = {
            "order": len(sections) + 1,
            "section": sid,
            "title": heading["title"],
            "core_title": heading.get("core") or heading["title"],
            "role": heading.get("role") or "unclassified",
            "level": heading.get("level", 1),
            "page": page,
            "pid_start": None,
            "pid_end": None,
            "paragraph_count": 0,
            "source": heading.get("source"),
        }
        if sec["role"] == "unclassified" and sec["level"] > 1:
            for prev in reversed(sections):
                if prev["level"] < sec["level"] and prev["role"] != "unclassified":
                    sec["role"] = prev["role"]
                    sec["role_inherited_from"] = prev["section"]
                    break
        sections.append(sec)
        current["section"] = sec
        head_state["total"] += 1
        num = heading.get("number")
        if num and re.match(r"^\d+$", num):
            head_state["last_major"] = int(num)

    for page, line in raw_lines:
        stripped = line.strip()
        if not stripped:
            close_paragraph()
            continue
        heading = detect_heading(stripped, roles, head_state)
        if heading and heading.get("toc"):
            close_paragraph()
            stats["toc_skipped"] += 1
            continue
        if heading:
            add_section(heading, page)
            continue
        if not state["lines"]:
            state["page"] = page
        state["lines"].append(line)
    close_paragraph()

    if not paragraphs:
        return None

    if all(sec["section"] == "FM" for sec in sections):
        warnings.append({"code": "no_headings_detected",
                         "detail": "no heading recognised; one implicit FM block, notes follow paragraph order"})
        sections[0]["role"] = "body_full"
        sections[0]["title"] = "(no heading detected)"
        sections[0]["core_title"] = "(no heading detected)"
        for para in paragraphs:
            para["role"] = "body_full"
            para["section_title"] = "(no heading detected)"

    if stats["toc_skipped"]:
        warnings.append({"code": "toc_lines_skipped", "detail": "%d line(s) looked like a table of contents" % stats["toc_skipped"]})

    long_paras = [p["pid"] for p in paragraphs if p["chars"] > 4000]
    if long_paras:
        warnings.append({"code": "very_long_paragraph", "pids": long_paras,
                         "detail": "possible two-column merge; check these spans before trusting quotes"})
    if not explicit_pages:
        warnings.append({"code": "page_from_form_feed",
                         "detail": "page numbers come from form feeds; pp. are sequential, not printed page labels"})

    if dropped:
        warnings.extend({"code": "running_headers_dropped", "detail": text} for text in dropped)

    # Anything above the first abstract/introduction-like heading is the paper's
    # front matter (title, authors, banner, licence note), not a body section.
    body_starts = ("abstract", "introduction", "related_work", "method", "results",
                   "discussion", "limitations", "conclusion")
    first_body = None
    for idx, sec in enumerate(sections):
        if sec["role"] in body_starts:
            first_body = idx
            break
    if first_body:
        for sec in sections[:first_body]:
            if sec["role"] == "unclassified" and sec["level"] <= 1:
                sec["role"] = "front_matter"
                for para in paragraphs:
                    if para["section"] == sec["section"]:
                        para["role"] = "front_matter"

    pages = [p["page"] for p in paragraphs if p["page"] is not None]
    page_count = max(pages) if pages else None

    return {"paragraphs": paragraphs, "sections": sections, "figures": figures,
            "warnings": warnings, "page_count": page_count,
            "explicit_pages": explicit_pages}


def language_hint(text):
    cjk = len(CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if cjk and latin and min(cjk, latin) > 0.1 * (cjk + latin):
        return "mixed"
    if cjk > latin:
        return "zh"
    return "en"


def render_markdown(index):
    lines = []
    lines.append("# Segment index - %s" % os.path.basename(index["material"]["path"]))
    lines.append("")
    lines.append("pages: %s | sections: %d | paragraphs: %d | language: %s" %
                 (index["page_count"], len(index["sections"]), len(index["paragraphs"]),
                  index["material"]["language"]))
    lines.append("")
    lines.append("## Outline")
    lines.append("")
    lines.append("| order | section | title | role | page | pids |")
    lines.append("|---|---|---|---|---|---|")
    for sec in index["sections"]:
        lines.append("| %d | %s | %s | %s | %s | %s-%s |" % (
            sec["order"], sec["section"], sec["core_title"].replace("|", "/"),
            sec["role"], sec["page"], sec["pid_start"] or "-", sec["pid_end"] or "-"))
    lines.append("")
    if index["figures"]:
        lines.append("## Figures and tables")
        lines.append("")
        for fig in index["figures"]:
            lines.append("- %s -> %s (p%s): %s" % (fig["label"], fig["pid"], fig["page"],
                                                   fig["caption"][:120]))
        lines.append("")
    lines.append("## Paragraphs")
    lines.append("")
    current_section = None
    core_titles = {sec["section"]: sec["core_title"] for sec in index["sections"]}
    for para in index["paragraphs"]:
        if para["section"] != current_section:
            current_section = para["section"]
            lines.append("")
            lines.append("### %s %s" % (current_section,
                                        core_titles.get(current_section) or para["section_title"] or ""))
            lines.append("")
        snippet = para["text"]
        if len(snippet) > 160:
            snippet = snippet[:157] + "..."
        lines.append("- `%s` p%s [%s] %s" % (para["pid"], para["page"], para["kind"], snippet))
    if index["warnings"]:
        lines.append("")
        lines.append("## Warnings")
        lines.append("")
        for warn in index["warnings"]:
            lines.append("- `%s` %s" % (warn["code"], warn.get("detail", warn.get("pids", ""))))
    return "\n".join(lines) + "\n"


def main(argv=None):
    utf8_stdout()
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", required=True, help="extracted text file (.txt/.md)")
    ap.add_argument("--out", default="index.json", help="where to write the index JSON")
    ap.add_argument("--md", default=None, help="optional human-readable outline")
    ap.add_argument("--roles", default=os.path.join(here, "..", "resources", "section_roles.json"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.input.lower().endswith(".pdf"):
        sys.stderr.write("This step takes extracted text, not a PDF. Run the platform PDF "
                         "text tool first and save the result, then segment that file.\n")
        return 2
    if not os.path.exists(args.input):
        sys.stderr.write("input not found: %s\n" % args.input)
        return 2

    roles_path = args.roles if os.path.exists(args.roles) else os.path.join(here, "..", "resources", "section_roles.json")
    roles, _role_data = load_roles(roles_path)
    text = normalize_text(read_text(args.input))
    result = segment(text, roles)
    if result is None:
        sys.stderr.write("no usable text after cleanup: the input is empty or has no text layer\n")
        return 2

    index = {
        "version": VERSION,
        "material": {
            "path": os.path.abspath(args.input),
            "chars": len(text),
            "language": language_hint(text),
            "explicit_page_markers": result["explicit_pages"],
        },
        "page_count": result["page_count"],
        "sections": result["sections"],
        "paragraphs": result["paragraphs"],
        "figures": result["figures"],
        "warnings": result["warnings"],
    }
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    if args.md:
        md_dir = os.path.dirname(os.path.abspath(args.md))
        if md_dir and not os.path.isdir(md_dir):
            os.makedirs(md_dir, exist_ok=True)
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(index))

    if not args.quiet:
        print("sections %d | paragraphs %d | figures %d | pages %s" % (
            len(index["sections"]), len(index["paragraphs"]), len(index["figures"]),
            index["page_count"]))
        for sec in index["sections"]:
            print("  %-6s %-13s %s" % (sec["section"], sec["role"], sec["core_title"][:70]))
        if index["warnings"]:
            print("warnings:")
            for warn in index["warnings"]:
                print("  - %s: %s" % (warn["code"], str(warn.get("detail", warn.get("pids", "")))[:160]))
        print("wrote %s" % args.out + ((" and %s" % args.md) if args.md else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
