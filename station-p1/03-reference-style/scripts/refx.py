#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""refx.py -- 参考文献字段化解析、去重、规范映射与正文引用对账（纯标准库）。

子命令
------
parse      把文献库（.bib/.ris/.json/.txt/.md/.docx）解析成规范化记录
dedupe     对解析结果做重复检测（DOI / 题名归一 + 作者年份约束）
style      按目标规范渲染（GB/T 7714—2015 / APA 7）
reconcile  正文引用标记 vs 参考文献表对账，并给出重排编号方案
check      端到端：读 /input/case.json，产出 /app/output/result.json + 可编辑稿件/文献表 + 审计报告
selftest   用 examples/ 的最小示例自检（含 gate 契约检查）

退出码：0 正常；1 自检失败或发现阻断问题；2 输入不可用。

设计原则
--------
1. 只报可回溯的结论：每条合并、每个编号、每个问题都带 locator。
2. 不确定就不动：低置信度重复只提议合并（merge_proposals），不改输出。
3. 缺字段不编造：缺项写进 missing_fields，渲染串里留 〔缺:field〕 标记。
4. 离线优先：不做网络核验，只给 DOI 语法判定与解析 URL 供人工/联网步骤使用。
"""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import re
import sys
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_RES_DIR = SCRIPT_DIR.parent / "resources"

FIELDS = [
    "type", "authors", "editors", "title", "container", "publisher", "place",
    "year", "volume", "issue", "pages", "doi", "url", "abstract", "keywords",
    "edition", "number", "language", "arxiv", "access_date", "note",
]
ARRAY_FIELDS = ("authors", "editors", "keywords")
FILL_FIELDS = [
    "publisher", "place", "year", "volume", "issue", "pages", "doi", "url",
    "abstract", "keywords", "edition", "number", "arxiv", "language",
]
TYPE_LABEL = {
    "journal": ("Journal article", "期刊论文"),
    "book": ("Book", "专著"),
    "chapter": ("Chapter", "章节"),
    "conference": ("Conference paper", "会议论文"),
    "thesis": ("Thesis", "学位论文"),
    "report": ("Report", "报告"),
    "web": ("Web page", "网络资源"),
    "preprint": ("Preprint", "预印本"),
    "misc": ("Document", "其他"),
}


class Unreadable(Exception):
    """材料没有可用的文本层。"""


def log(msg=""):
    print(msg)


def iso_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def read_text(path):
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    for enc in ("utf-8", "gb18030", "big5"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", "replace")


def read_docx(path):
    with zipfile.ZipFile(str(path)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = xml.replace("</w:p>", "\n")
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")


def read_pdf(path):
    import subprocess
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, timeout=120,
        )
        if proc.returncode == 0:
            text = proc.stdout.decode("utf-8", "replace")
            if text.strip():
                return text
    except Exception:
        pass
    raise Unreadable(
        "PDF 没有可用文本层：请先用平台 pdf-text-tool 转成 .md/.txt，"
        "或安装 poppler 的 pdftotext 后重试"
    )


def read_document(path):
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".docx":
        text = read_docx(p)
    elif suffix == ".pdf":
        text = read_pdf(p)
    elif suffix == ".doc":
        raise Unreadable(".doc 旧二进制格式无法用标准库解析，请另存为 .docx 或 .txt")
    else:
        text = read_text(p)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def clean_text(value):
    s = "" if value is None else str(value)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("\\&", "&").replace("\\%", "%").replace("~", " ")
    s = re.sub(r"\\[a-zA-Z]+\s*", "", s)
    s = s.replace("{", "").replace("}", "")
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def norm_text(value):
    s = clean_text(value).casefold()
    s = re.sub(r"[\W_]+", "", s, flags=re.UNICODE)
    return s


def fold_name(value):
    s = unicodedata.normalize("NFKD", clean_text(value))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s.casefold())


def cjk_ratio(text):
    text = text or ""
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return 0.0
    return sum(1 for c in chars if "\u4e00" <= c <= "\u9fff") / len(chars)


def year_int(value):
    m = re.search(r"(1[5-9]\d{2}|20\d{2}|21\d{2})", str(value or ""))
    return int(m.group(1)) if m else None


def norm_pages(value):
    s = clean_text(value)
    s = re.sub(r"[‐‑‒–—―~～]+", "-", s)
    s = re.sub(r"\s*-\s*", "-", s)
    return s.strip(" .")


def initials_list(given, dots=False):
    out = []
    for token in re.split(r"\s+", given or ""):
        token = token.strip(".")
        if not token:
            continue
        if "-" in token:
            parts = [p for p in token.split("-") if p]
            out.append("-".join(p[0].upper() + ("." if dots else "") for p in parts))
        else:
            out.append(token[0].upper() + ("." if dots else ""))
    return out


def parse_numbers(raw):
    nums = []
    for part in re.split(r"[,，、]", raw or ""):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"(\d+)\s*[-–—~～]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < b - a <= 50:
                nums.extend(range(a, b + 1))
        elif part.isdigit():
            nums.append(int(part))
    return nums


def ordinal(n):
    n = int(n)
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return "%d%s" % (n, suffix)


# --------------------------------------------------------------------------
# 资源
# --------------------------------------------------------------------------

class Resources:
    def __init__(self, root=None):
        self.root = Path(root or DEFAULT_RES_DIR)
        if not (self.root / "styles").is_dir():
            raise SystemExit("resources 目录不完整（缺少 styles/）: %s" % self.root)
        self.fieldmap = self._load("field-map.json")
        self.dedupe = self._load("dedupe-rules.json")
        self.cites = self._load("citation-patterns.json")
        self.cues = self._load("claim-cues.json")
        self.doi = self._load("doi-rules.json")
        self.schema = self._load("result-schema.json")
        self.styles = {}
        for p in sorted((self.root / "styles").glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            self.styles[d["id"]] = d
            for alias in d.get("aliases", []):
                self.styles.setdefault(alias.lower(), d)
        self.numeric_pats = [(x["name"], re.compile(x["regex"])) for x in self.cites["numeric"]]
        self.latex_pats = [(x["name"], re.compile(x["regex"])) for x in self.cites["latex"]]
        self.ay_pats = [(x["name"], re.compile(x["regex"])) for x in self.cites["author_year"]]
        self.list_heading = re.compile(self.cites["list_heading"])
        self.ref_prefix = re.compile(self.cites["reference_prefix"])
        self.context_pats = [(x["kind"], re.compile(x["regex"])) for x in self.cites["context"]]
        self.stat_pats = [re.compile(x) for x in self.cues["stat_patterns"]]
        self.doi_syntax = re.compile(self.doi["syntax_regex"])
        self.doi_extract = re.compile(self.doi["extract_regex"])

    def _load(self, name):
        return json.loads((self.root / name).read_text(encoding="utf-8"))

    def resolve_style(self, name):
        key = clean_text(name).lower()
        if not key:
            return None, ""
        if key in self.styles:
            return self.styles[key], "exact"
        for alias, style in self.styles.items():
            if alias and alias in key:
                return style, "alias:%s" % alias
        if "7714" in key or "gb" in key or "国标" in key or "顺序编码" in key:
            return self.styles["gbt7714-2015"], "fuzzy-gb"
        if "apa" in key:
            return self.styles["apa7"], "fuzzy-apa"
        if "著者" in key or "author-year" in key or "author_year" in key:
            return self.styles["apa7"], "fuzzy-author-year"
        return None, ""


# --------------------------------------------------------------------------
# DOI
# --------------------------------------------------------------------------

def normalize_doi(raw, res):
    if not raw:
        return "", None
    s = unicodedata.normalize("NFKC", str(raw)).strip().strip("\"'<>")
    for pat in res.doi["strip_prefixes"]:
        s = re.sub(pat, "", s).strip()
    s = s.strip().rstrip(res.doi["trailing_punctuation"]).strip()
    low = s.lower()
    return low, (low if low else None)


def find_doi(text, res):
    m = res.doi_extract.search(text or "")
    if not m:
        return ""
    raw = m.group(0).rstrip(res.doi["trailing_punctuation"])
    doi, _ = normalize_doi(raw, res)
    return doi


def strip_doi(text, res):
    text = re.sub(r"(?i)\s*doi\s*[:：]\s*10\.\d{4,9}/\S+", "", text)
    text = re.sub(r"(?i)\s*https?://(?:dx\.)?doi\.org/10\.\d{4,9}/\S+", "", text)
    text = re.sub(r"\s*10\.\d{4,9}/[^\s\"'<>，；,;]+", "", text)
    return text


def verify_doi(doi, res):
    if not doi:
        return {"doi": "", "present": False, "syntax_ok": False, "prefix": "",
                "example_prefix": False, "resolver": "", "metadata_api": "",
                "network_check": "not_performed_offline"}
    ok = bool(res.doi_syntax.match(doi))
    prefix = doi.split("/")[0]
    example = prefix in res.doi["example_prefixes"]
    return {
        "doi": doi,
        "present": True,
        "syntax_ok": ok,
        "prefix": prefix,
        "example_prefix": example,
        "resolver": res.doi["resolver_template"].format(doi=doi),
        "metadata_api": res.doi["metadata_api_template"].format(doi=doi),
        "network_check": "not_performed_offline",
    }


# --------------------------------------------------------------------------
# 记录与作者
# --------------------------------------------------------------------------

def blank_record():
    rec = {}
    for f in FIELDS:
        rec[f] = [] if f in ARRAY_FIELDS else ""
    rec.update({"source": {}, "raw": "", "parse_confidence": 0.0})
    return rec


def parse_name(raw):
    s = str(raw or "").strip()
    if not s:
        return None
    literal = s.startswith("{") and s.endswith("}") and len(s) > 2
    if literal:
        s = s[1:-1].strip()
    s = clean_text(s).strip(" .,;")
    if not s:
        return None
    if literal:
        return {"family": s, "given": "", "literal": True, "raw": raw}
    if re.search(r"[\u4e00-\u9fff]", s):
        return {"family": s[0], "given": s[1:], "literal": True, "raw": raw}
    if "," in s:
        fam, giv = s.split(",", 1)
        return {"family": fam.strip(), "given": giv.strip(), "literal": False, "raw": raw}
    toks = s.split()
    if len(toks) == 1:
        return {"family": toks[0], "given": "", "literal": False, "raw": raw}
    if all(len(t) <= 2 for t in toks[1:]):
        return {"family": toks[0], "given": " ".join(toks[1:]), "literal": False, "raw": raw}
    return {"family": toks[-1], "given": " ".join(toks[:-1]), "literal": False, "raw": raw}


def _merge_initial_fragments(parts):
    merged = []
    for part in parts:
        tokens = part.replace(".", ". ").split()
        is_frag = bool(tokens) and all(
            len(t.strip(".")) == 1 or (len(t.strip(".")) == 2 and "-" in t) for t in tokens
        )
        if merged and is_frag:
            merged[-1] = merged[-1] + "," + part
        else:
            merged.append(part)
    return merged


def parse_authors(raw):
    if isinstance(raw, list):
        out = []
        for item in raw:
            if isinstance(item, dict):
                out.append({
                    "family": clean_text(item.get("family", "")),
                    "given": clean_text(item.get("given", "")),
                    "literal": bool(item.get("literal", False)),
                    "raw": clean_text(item.get("literal") or item.get("family", "")),
                })
            elif str(item).strip():
                out.append(parse_name(item))
        return [a for a in out if a and (a["family"] or a["given"])]
    s = str(raw or "").strip()
    if not s:
        return []
    if re.search(r"\s+and\s+", s):
        parts = re.split(r"\s+and\s+", s)
    elif ";" in s or "；" in s:
        parts = re.split(r"[;；]", s)
    else:
        parts = _merge_initial_fragments(re.split(r"[,，]", s))
    out = []
    for part in parts:
        if not part.strip():
            continue
        if part.strip().lower() in ("et al", "et al.", "等", "et al"):
            continue
        name = parse_name(part)
        if name:
            out.append(name)
    return out


def surname(rec):
    if isinstance(rec, dict) and rec.get("authors"):
        return rec["authors"][0].get("family", "")
    return ""


def record_fullness(rec):
    score = 0
    for f in ("title", "year", "volume", "issue", "pages", "doi", "container",
              "publisher", "place", "edition", "url", "number"):
        if rec.get(f):
            score += 1
    if rec.get("authors"):
        score += 2
    if rec.get("type") == "journal":
        score += 2
    elif rec.get("type") in ("book", "conference"):
        score += 1
    elif rec.get("type") == "preprint":
        score -= 1
    return score


# --------------------------------------------------------------------------
# 解析：BibTeX / RIS / JSON / 文本
# --------------------------------------------------------------------------

def _balanced_value(body, pos):
    """body[pos] 为 { 或 \"，返回 (value, new_pos)。"""
    if pos >= len(body):
        return "", pos
    ch = body[pos]
    if ch == "{":
        depth = 1
        k = pos + 1
        while k < len(body) and depth > 0:
            if body[k] == "{":
                depth += 1
            elif body[k] == "}":
                depth -= 1
            k += 1
        return body[pos + 1:k - 1], k
    if ch == '"':
        k = pos + 1
        while k < len(body):
            if body[k] == '"' and body[k - 1] != "\\":
                break
            k += 1
        return body[pos + 1:k], k + 1
    m = re.match(r"[^,}\n]+", body[pos:])
    if not m:
        return "", pos
    return m.group(0).strip(), pos + m.end()


def parse_bib_fields(body):
    fields = {}
    pos = 0
    while pos < len(body):
        m = re.compile(r"([A-Za-z][A-Za-z0-9_\-]*)\s*=\s*").search(body, pos)
        if not m:
            break
        name = m.group(1).lower()
        value, pos = _balanced_value(body, m.end())
        fields[name] = value
    return fields


def parse_bib(text, path, res):
    records = []
    pos = 0
    header = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")
    while True:
        m = header.search(text, pos)
        if not m:
            break
        entry_type = m.group(1).lower()
        key = m.group(2)
        start = m.end()
        depth = 1
        k = start
        while k < len(text) and depth > 0:
            if text[k] == "{":
                depth += 1
            elif text[k] == "}":
                depth -= 1
            k += 1
        body = text[start:k - 1]
        pos = k
        if entry_type in ("comment", "string", "preamble"):
            continue
        fields = parse_bib_fields(body)
        rec = blank_record()
        rec["key"] = key
        rec["raw"] = text[m.start():k]
        rec["source"] = {"format": "bib", "file": str(path), "locator": "@" + key}
        fmap = res.fieldmap["bib_fields"]
        rec["type"] = res.fieldmap["bib_types"].get(entry_type, "misc")
        for bib_field, value in fields.items():
            target = fmap.get(bib_field)
            if target == "authors":
                rec["authors"] = parse_authors(value)
            elif target == "editors":
                rec["editors"] = parse_authors(value)
            elif target == "keywords":
                rec["keywords"] = [x.strip() for x in re.split(r"[,;，；]", value) if x.strip()]
            elif target:
                rec[target] = clean_text(value)
        if fields.get("eprint") and not rec["arxiv"]:
            rec["arxiv"] = clean_text(fields["eprint"])
        finalize_record(rec, res, len(records))
        records.append(rec)
    return records


def parse_ris(text, path, res):
    records = []
    current = {}
    locator = 1
    for line in text.split("\n"):
        m = re.match(r"^([A-Z][A-Z0-9])  - (.*)$", line)
        if not m:
            continue
        tag, value = m.group(1), m.group(2).strip()
        if tag == "TY":
            current = {"__ty": value, "__line": locator}
        elif tag == "ER":
            if current:
                records.append(build_ris_record(current, path, res, len(records)))
            current = {}
        else:
            current.setdefault(tag, []).append(value)
            if "pages_start" in res.fieldmap["ris_tags"].values():
                pass
        locator += 1
    if current:
        records.append(build_ris_record(current, path, res, len(records)))
    return records


def build_ris_record(raw, path, res, index):
    rec = blank_record()
    rec["source"] = {"format": "ris", "file": str(path), "locator": "line %s" % raw.get("__line", "?")}
    rec["raw"] = "; ".join("%s: %s" % (k, " | ".join(v)) for k, v in raw.items() if not k.startswith("__"))
    tagmap = res.fieldmap["ris_tags"]
    rec["type"] = res.fieldmap["ris_types"].get(raw.get("__ty", ""), "misc")
    pages_start = pages_end = ""
    for tag, values in raw.items():
        if tag.startswith("__"):
            continue
        target = tagmap.get(tag)
        if target == "authors" or target == "editors":
            for v in values:
                rec[target].extend(parse_authors(v))
        elif target == "pages_start":
            pages_start = clean_text(values[0])
        elif target == "pages_end":
            pages_end = clean_text(values[0])
        elif target == "keywords":
            rec["keywords"].extend([x.strip() for x in re.split(r"[,;，；]", values[0]) if x.strip()])
        elif target:
            rec[target] = clean_text(values[0])
    if pages_start:
        rec["pages"] = pages_start + ("-" + pages_end if pages_end and pages_end != pages_start else "")
    finalize_record(rec, res, index)
    return rec


def parse_json_library(text, path, res):
    data = json.loads(text)
    if isinstance(data, dict):
        for key in ("references", "items", "records", "entries", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            if data.get("case_id") or data.get("output_contract"):
                return []
            data = list(data.values())
    records = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        rec = blank_record()
        rec["raw"] = json.dumps(item, ensure_ascii=False)[:2000]
        rec["source"] = {"format": "json", "file": str(path), "locator": "record %d" % (len(records) + 1)}
        aliases = res.fieldmap.get("csl_field_aliases", {})
        for key, value in item.items():
            target = aliases.get(key.lower(), aliases.get(key, key.lower()))
            if target in ("type",) and isinstance(value, str):
                rec["type"] = normalize_type(value, res)
            elif target == "authors" or target == "editors":
                rec[target] = parse_authors(value)
            elif target == "year":
                if isinstance(value, dict):
                    parts = value.get("date-parts") or []
                    rec["year"] = str(parts[0][0]) if parts and parts[0] else ""
                else:
                    rec["year"] = clean_text(value)
            elif target == "keywords":
                rec["keywords"] = value if isinstance(value, list) else [str(value)]
            elif target in FIELDS:
                rec[target] = clean_text(value) if not isinstance(value, list) else value
        for f in ("authors", "editors", "keywords"):
            if not isinstance(rec[f], list):
                rec[f] = parse_authors(rec[f]) if f != "keywords" else [str(rec[f])]
        finalize_record(rec, res, len(records))
        records.append(rec)
    return records


def normalize_type(value, res):
    v = clean_text(value).lower()
    mapping = {
        "article-journal": "journal", "article": "journal", "journal-article": "journal",
        "book": "book", "monograph": "book",
        "chapter": "chapter", "book-chapter": "chapter",
        "paper-conference": "conference", "conference": "conference", "proceedings": "conference",
        "thesis": "thesis", "dissertation": "thesis",
        "report": "report",
        "webpage": "web", "web": "web", "post-weblog": "web",
        "preprint": "preprint", "posted-content": "preprint",
    }
    if v in mapping:
        return mapping[v]
    if v in res.fieldmap["bib_types"]:
        return res.fieldmap["bib_types"][v]
    return "misc"


def finalize_record(rec, res, index):
    rec["title"] = clean_text(rec.get("title", "")).strip(" .。")
    rec["container"] = clean_text(rec.get("container", "")).strip(" .。")
    rec["publisher"] = clean_text(rec.get("publisher", "")).strip(" .。")
    rec["place"] = clean_text(rec.get("place", "")).strip(" .。")
    rec["year"] = str(year_int(rec.get("year")) or "")
    rec["volume"] = clean_text(rec.get("volume", "")).strip(" .")
    rec["issue"] = clean_text(rec.get("issue", "")).strip(" .")
    rec["pages"] = norm_pages(rec.get("pages", ""))
    rec["edition"] = clean_text(rec.get("edition", "")).strip(" .")
    rec["number"] = clean_text(rec.get("number", ""))
    rec["url"] = clean_text(rec.get("url", ""))
    rec["arxiv"] = clean_text(rec.get("arxiv", ""))
    raw_doi = clean_text(rec.get("doi", ""))
    doi, _ = normalize_doi(raw_doi, res)
    rec["doi_raw"] = raw_doi
    rec["doi"] = doi if doi and res.doi_syntax.match(doi) else ""
    if raw_doi and not rec["doi"]:
        rec["doi_invalid"] = raw_doi
    if rec.get("arxiv") and not rec["doi"]:
        rec["doi"] = ""  # 不凭 arXiv 号编造 DOI
    if rec.get("arxiv") and not rec.get("url"):
        rec["url"] = "https://arxiv.org/abs/" + rec["arxiv"]
        rec.setdefault("field_provenance", {})["url"] = "derived:arxiv"
    if rec["type"] == "misc":
        if rec.get("arxiv") or rec.get("doi", "").startswith("10.48550/arxiv"):
            rec["type"] = "preprint"
        elif rec["container"] and rec["year"]:
            rec["type"] = "journal"
        elif rec["publisher"] and not rec["container"]:
            rec["type"] = "book"
    if not rec["language"]:
        rec["language"] = "zh" if cjk_ratio(rec["title"]) >= res.fieldmap["language_detection"]["cjk_ratio_threshold"] else "en"
    rec["id"] = rec.get("key") or "R%03d" % (index + 1)
    filled = sum(1 for f in ("authors", "title", "container", "year", "volume", "page", "pages", "doi", "publisher", "url") if rec.get(f))
    rec["parse_confidence"] = round(min(1.0, filled / 7.0), 2)
    return rec


def split_reference_list(text, res):
    """返回 (list_start_offset, heading_line, entries)；无参考文献表返回 (None, '', [])。"""
    lines = text.split("\n")
    heading_idx = None
    for i, line in enumerate(lines):
        if res.list_heading.match(line.strip()):
            heading_idx = i
    entries = []
    if heading_idx is None:
        return None, "", entries
    body_text = "\n".join(lines[:heading_idx])
    list_text = "\n".join(lines[heading_idx + 1:])
    entries = parse_text_entries(list_text, res, base_line=heading_idx + 1)
    offset = len(body_text) + (1 if body_text else 0)
    return offset, lines[heading_idx].strip(), entries


def parse_text_entries(text, res, base_line=0):
    lines = text.split("\n")
    pref_lines = []
    for i, line in enumerate(lines):
        if res.ref_prefix.match(line):
            pref_lines.append(i)
    entries = []
    if len(pref_lines) >= 1:
        for k, i in enumerate(pref_lines):
            end = pref_lines[k + 1] if k + 1 < len(pref_lines) else len(lines)
            chunk = "\n".join(lines[i:end]).strip()
            if not chunk:
                continue
            m = res.ref_prefix.match(chunk)
            num = None
            for g in m.groups():
                if g:
                    num = int(g)
                    break
            entries.append(make_text_entry(chunk, num, base_line + i + 1, res))
        return entries
    blocks = []
    current = []
    start = 0
    for i, line in enumerate(lines):
        if line.strip() == "":
            if current:
                blocks.append((start, "\n".join(current)))
                current = []
        else:
            if not current:
                start = i
            current.append(line)
    if current:
        blocks.append((start, "\n".join(current)))
    if len(blocks) == 1 and len([l for l in lines if l.strip()]) >= 4:
        blocks = [(i, line) for i, line in enumerate(lines) if line.strip()]
    for idx, (line_no, block) in enumerate(blocks):
        entries.append(make_text_entry(block, idx + 1, base_line + line_no + 1, res))
    return entries


TYPE_TAG = re.compile(r"\[([A-Z]{1,3}(?:/[A-Z]{2})?)\]")


def make_text_entry(chunk, number, line_no, res):
    rec = blank_record()
    raw = re.sub(r"\s*\n\s*", " ", chunk).strip()
    rec["raw"] = raw
    rec["source"] = {"format": "text", "file": "", "locator": "line %d" % line_no}
    working = raw
    doi = find_doi(working, res)
    if doi:
        rec["doi"] = doi
        working = strip_doi(working, res)
    m = TYPE_TAG.search(working)
    if m:
        rec["type"] = res.fieldmap["gb_tag_types"].get(m.group(1).split("/")[0], "misc")
        head = working[:m.start()].strip()
        tail = working[m.end():].strip().lstrip("/").strip()
        cut = max(head.rfind(". "), head.rfind("．"), head.rfind("。"))
        if cut > 0:
            rec["authors"] = parse_authors(head[:cut + 1])
            rec["title"] = head[cut + 2:].strip(" .。")
        else:
            rec["title"] = head.strip(" .。")
        parse_text_tail(tail, rec, res)
    else:
        parse_generic_text(working, rec, res)
    if not rec["year"]:
        rec["year"] = str(year_int(working) or "")
    finalize_record(rec, res, number or 0)
    rec["list_number"] = number
    rec["list_line"] = line_no
    return {"list_number": number, "record": rec, "raw": raw, "line": line_no}


def parse_text_tail(tail, rec, res):
    tail = tail.strip(" .。")
    if not tail:
        return
    parts = [p.strip() for p in re.split(r"[,，]", tail) if p.strip()]
    if not parts:
        return
    if rec["type"] in ("book", "thesis", "report", "misc"):
        rec["publisher"] = parts[0].strip(" .")
        if len(parts) > 1:
            rec["year"] = str(year_int(parts[1]) or "")
        return
    rec["container"] = parts[0].strip(" .")
    year_idx = None
    for i, p in enumerate(parts[1:], start=1):
        if year_int(p) and not re.fullmatch(r"\d+", p.strip()) or re.fullmatch(r"(19|20)\d{2}", p.strip()):
            year_idx = i
            break
    if year_idx is None:
        for i, p in enumerate(parts[1:], start=1):
            if year_int(p):
                rec["year"] = str(year_int(p))
                year_idx = i
                break
    else:
        rec["year"] = str(year_int(parts[year_idx]))
    rest = " ".join(parts[(year_idx + 1):]) if year_idx else " ".join(parts[1:])
    m = re.search(r"(\d+)\s*[（(]?\s*([^)）\s:：,，]*)\s*[)）]?", rest)
    if m:
        rec["volume"] = m.group(1)
        rec["issue"] = m.group(2).strip(" .")
    pm = re.search(r"[:：]\s*(\d+)\s*[-–—~]\s*(\d+)", rest)
    if pm:
        rec["pages"] = pm.group(1) + "-" + pm.group(2)


def parse_generic_text(raw, rec, res):
    text = raw.strip(" .。")
    segs = [s.strip() for s in re.split(r"(?<=[.。])\s+", text) if s.strip()]
    if len(segs) >= 3:
        rec["authors"] = parse_authors(segs[0])
        rec["title"] = segs[1].strip(" .。")
        rec["container"] = segs[2].strip(" .。")
        rest = " ".join(segs[3:])
    elif len(segs) == 2:
        rec["authors"] = parse_authors(segs[0])
        rec["title"] = segs[1].strip(" .。")
        rest = ""
    else:
        rec["title"] = text
        rest = ""
    rec["year"] = str(year_int(text) or "")
    m = re.search(r"(\d+)\s*[（(]\s*([^)）]+)\s*[)）]", rest)
    if m:
        rec["volume"], rec["issue"] = m.group(1), m.group(2)
    pm = re.search(r"[:：]\s*(\d+)\s*[-–—~]\s*(\d+)", rest)
    if pm:
        rec["pages"] = pm.group(1) + "-" + pm.group(2)
    if not rec["type"] or rec["type"] == "misc":
        if rec["container"]:
            rec["type"] = "journal"
        elif rec["publisher"]:
            rec["type"] = "book"


def parse_library(path, res, fmt=None):
    p = Path(path)
    text = read_document(p)
    suffix = p.suffix.lower()
    if fmt is None:
        if suffix == ".bib" or re.search(r"^@\w+\{", text, re.M):
            fmt = "bib"
        elif re.search(r"^TY  - ", text, re.M):
            fmt = "ris"
        elif suffix == ".json":
            fmt = "json"
        else:
            fmt = "text"
    if fmt == "bib":
        records = parse_bib(text, p, res)
    elif fmt == "ris":
        records = parse_ris(text, p, res)
    elif fmt == "json":
        records = parse_json_library(text, p, res)
    else:
        records = [e["record"] for e in parse_text_entries(text, res)]
    for i, rec in enumerate(records):
        if not rec.get("id") or rec["id"].startswith("R"):
            rec["id"] = rec.get("key") or "%s-%03d" % (p.stem, i + 1)
        if not rec.get("source", {}).get("file"):
            rec.setdefault("source", {})["file"] = str(p)
    return records, {"path": str(p), "format": fmt, "count": len(records)}


# --------------------------------------------------------------------------
# 模板渲染
# --------------------------------------------------------------------------

def parse_template(pattern):
    root = []
    stack = [root]
    i = 0
    while i < len(pattern):
        if pattern.startswith("{?", i):
            group = []
            stack[-1].append(("group", group))
            stack.append(group)
            i += 2
        elif pattern.startswith("?}", i):
            if len(stack) > 1:
                stack.pop()
            i += 2
        elif pattern[i] == "{":
            m = re.match(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", pattern[i:])
            if m:
                stack[-1].append(("field", m.group(1)))
                i += m.end()
            else:
                stack[-1].append(("text", "{"))
                i += 1
        else:
            j = pattern.find("{", i)
            j = len(pattern) if j < 0 else j
            stack[-1].append(("text", pattern[i:j]))
            i = j
    return root


def render_nodes(nodes, ctx):
    out = []
    has_value = False
    for kind, value in nodes:
        if kind == "text":
            out.append(value)
        elif kind == "field":
            v = ctx.get(value, "")
            v = "" if v is None else str(v)
            if v.strip():
                has_value = True
            out.append(v)
        else:
            sub, sub_has = render_nodes(value, ctx)
            if sub_has:
                out.append(sub)
                has_value = True
    return "".join(out), has_value


def cleanup_punct(s):
    for _ in range(2):
        s = re.sub(r"[ \t]+", " ", s)
        s = re.sub(r"\s+([,.;:!?])", r"\1", s)
        s = re.sub(r"([,;:])\s*\.", ".", s)
        s = re.sub(r"\.\s*,", ".", s)
        s = re.sub(r"\.\s*:", ".", s)
        s = re.sub(r"\.{2,}", ".", s)
        s = re.sub(r"//\s*\.\s*", "//", s)
        s = re.sub(r",\s*,+", ",", s)
        s = re.sub(r":\s*:", ":", s)
        s = re.sub(r"\(\s*\)", "", s)
        s = re.sub(r"\[\s*\]", "", s)
        s = re.sub(r",\s*\]", "]", s)
        s = re.sub(r"^\s*[,.;:]+", "", s)
        s = re.sub(r"\s+", " ", s).strip()
    return s


def fmt_pages(pages, style):
    s = norm_pages(pages)
    if not s:
        return ""
    return s.replace("-", style.get("page_dash", "-"))


def fmt_edition(edition, lang, style):
    s = clean_text(edition)
    if not s:
        return ""
    if re.search(r"(版|ed\.?|edition)", s, re.I):
        return s
    m = re.fullmatch(r"(\d+)", s)
    if m:
        n = int(m.group(1))
        if style["id"] == "apa7":
            return ordinal(n) + " ed."
        return ("%d版" % n) if lang == "zh" else ordinal(n) + " ed."
    return s


def gbt_name(author):
    fam = author.get("family", "")
    if author.get("literal") or re.search(r"[\u4e00-\u9fff]", fam):
        return fam + author.get("given", "")
    return (fam.upper() + " " + " ".join(initials_list(author.get("given", ""), dots=False))).strip()


def apa_name(author):
    fam = author.get("family", "")
    if author.get("literal") or re.search(r"[\u4e00-\u9fff]", fam):
        return fam + author.get("given", "")
    given = " ".join(initials_list(author.get("given", ""), dots=True))
    return (fam + ", " + given) if given else fam


def fmt_authors(rec, style):
    authors = rec.get("authors") or []
    lang = rec.get("language", "en")
    if not authors:
        return ""
    if style["citation_system"] == "numeric":
        cfg = style["author"]
        max_listed = int(cfg.get("max_listed", 3))
        shown = authors[:max_listed]
        names = [gbt_name(a) for a in shown]
        text = cfg.get("separator", ", ").join(names)
        if len(authors) > max_listed:
            etal = cfg.get("et_al_zh", "等") if lang == "zh" else cfg.get("et_al_en", "et al.")
            text = text + cfg.get("separator", ", ") + etal
        return text
    names = [apa_name(a) for a in authors]
    max_listed = int(style["author"].get("max_listed", 20))
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return names[0] + ", & " + names[1]
    if len(names) <= max_listed:
        return ", ".join(names[:-1]) + ", & " + names[-1]
    cut = int(style["author"].get("ellipsis_after", 19))
    return ", ".join(names[:cut]) + ", ... " + names[-1]


def fmt_editors(rec, style):
    editors = rec.get("editors") or []
    if not editors:
        return ""
    if style["citation_system"] == "numeric":
        return ", ".join(gbt_name(a) for a in editors)
    names = []
    for a in editors:
        given = " ".join(initials_list(a.get("given", ""), dots=True))
        fam = a.get("family", "")
        names.append((given + " " + fam).strip() or fam)
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return names[0] + " & " + names[1]
    return ", ".join(names[:-1]) + ", & " + names[-1]


def type_label(rec, style):
    labels = TYPE_LABEL.get(rec.get("type", "misc"), TYPE_LABEL["misc"])
    return labels[0] if rec.get("language") != "zh" else labels[1]


def build_ctx(rec, style, access_date=""):
    ctx = {f: "" for f in FIELDS}
    for f in FIELDS:
        if f in ARRAY_FIELDS:
            continue
        v = rec.get(f, "")
        ctx[f] = "" if v is None else str(v)
    ctx["authors"] = fmt_authors(rec, style)
    ctx["editors"] = fmt_editors(rec, style)
    ctx["pages"] = fmt_pages(rec.get("pages", ""), style)
    ctx["edition"] = fmt_edition(rec.get("edition", ""), rec.get("language", "en"), style)
    spec = style["types"].get(rec.get("type", "misc"), style["types"]["misc"])
    ctx["type_tag"] = spec.get("tag", "Z")
    ctx["type_label"] = type_label(rec, style)
    ctx["access_date"] = rec.get("access_date") or access_date or ""
    ctx["doi"] = rec.get("doi", "")
    return ctx, spec


def render_reference(rec, style, res, access_date=""):
    ctx, spec = build_ctx(rec, style, access_date)
    nodes = parse_template(spec["pattern"])
    text, _ = render_nodes(nodes, ctx)
    text = cleanup_punct(text)
    missing_required = [f for f in spec.get("required", []) if not ctx.get(f)]
    missing_recommended = [f for f in spec.get("recommended", []) if not ctx.get(f)]
    if missing_required:
        marker = style.get("missing_marker", "〔缺:{field}〕")
        text = cleanup_punct(text + " " + "".join(marker.format(field=f) for f in missing_required))
    return text, missing_required, missing_recommended


# --------------------------------------------------------------------------
# 去重
# --------------------------------------------------------------------------

def norm_title(title, res):
    s = unicodedata.normalize("NFKC", clean_text(title)).casefold()
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[\W_]+", "", s, flags=re.UNICODE)
    for article in res.dedupe["normalize"]["strip_leading_articles"]:
        if s.startswith(article) and len(s) > len(article) + 3:
            s = s[len(article):]
            break
    return s


def title_stem(title, res):
    s = clean_text(title)
    for ch in res.dedupe["normalize"]["stem_split_chars"]:
        if ch in s:
            s = s.split(ch)[0]
            break
    return norm_title(s, res)


def is_preprint(rec):
    return rec.get("type") == "preprint" or bool(rec.get("arxiv")) or rec.get("doi", "").startswith("10.48550/arxiv")


def same_value(field, a, b):
    if field == "authors":
        ka = [fold_name(x.get("family", "")) for x in a or []]
        kb = [fold_name(x.get("family", "")) for x in b or []]
        return ka == kb
    return norm_text(a) == norm_text(b)


def pair_decision(a, b, res):
    if not a.get("title") or not b.get("title"):
        return None
    ad, bd = a.get("doi", ""), b.get("doi", "")
    if ad and bd and ad == bd:
        return {"decision": "auto_merge", "confidence": 0.99, "rule": "same_doi",
                "detail": "DOI 归一后相同：%s" % ad, "similarity": 1.0}
    ta = norm_title(a["title"], res)
    tb = norm_title(b["title"], res)
    if not ta or not tb:
        return None
    sim = difflib.SequenceMatcher(None, ta, tb).ratio()
    fa, fb = fold_name(surname(a)), fold_name(surname(b))
    same_author = bool(fa) and fa == fb
    ya, yb = year_int(a.get("year")), year_int(b.get("year"))
    dy = abs(ya - yb) if (ya and yb) else None
    preprint = is_preprint(a) or is_preprint(b)
    doi_conflict = bool(ad and bd and ad != bd)
    hard_conflict = False
    for f in ("year", "volume", "issue", "pages"):
        va, vb = a.get(f, ""), b.get(f, "")
        if va and vb and not same_value(f, va, vb):
            hard_conflict = True
            break
    decision = None
    if ta == tb:
        if same_author and dy == 0:
            decision = ("auto_merge", 0.96, "same_title_author_year",
                        "题名归一后相同，第一作者与年份一致")
        elif same_author and dy is not None and dy <= 2:
            decision = ("propose_merge", 0.84, "same_title_author_version",
                        "题名相同、作者一致但年份相差 %d 年，可能是勘误/再版/预印本" % dy)
        elif not same_author:
            decision = None
    elif sim >= 0.95 and same_author and dy == 0:
        decision = ("auto_merge", 0.93, "near_identical_title",
                    "题名相似度 %.3f，第一作者与年份一致" % sim)
    elif sim >= 0.92 and same_author and (dy in (0, None)):
        decision = ("propose_merge", 0.85, "near_identical_title_propose",
                    "题名相似度 %.3f，第一作者一致，建议人工确认" % sim)
    elif preprint and same_author and sim >= 0.85:
        decision = ("propose_merge", 0.80, "preprint_published",
                    "题名相似度 %.3f，第一作者一致，其中一条为预印本" % sim)
    elif same_author and dy == 0 and sim < 0.55:
        decision = ("keep_separate", 0.80, "same_author_year_diff_title",
                    "同作者同年份但题名相似度仅 %.3f，判定为不同文献" % sim)
    if decision is None:
        return None
    level, conf, rule, detail = decision
    if level == "auto_merge":
        if doi_conflict and not (ad.startswith("10.48550/arxiv") or bd.startswith("10.48550/arxiv")):
            level, conf, rule = "propose_merge", 0.60, "doi_conflict"
            detail = "两条 DOI 不同（%s / %s），不自动合并" % (ad, bd)
        elif hard_conflict:
            level, conf, rule = "propose_merge", 0.60, "metadata_conflict"
            detail = "题名高度相似但年/卷/期/页存在冲突，不自动合并"
    return {"decision": level, "confidence": conf, "rule": rule, "detail": detail,
            "similarity": round(sim, 3)}


def merge_records(records, res):
    records = [r for r in records if r]
    if not records:
        return blank_record(), []
    ordered = sorted(records, key=record_fullness, reverse=True)
    merged = copy.deepcopy(ordered[0])
    conflicts = []
    for other in ordered[1:]:
        for f in FILL_FIELDS:
            a, b = merged.get(f, ""), other.get(f, "")
            if not a and b:
                merged[f] = copy.deepcopy(b)
            elif a and b and not same_value(f, a, b) and f in res.fieldmap["merge_policy"]["conflict_fields"]:
                conflicts.append({"field": f, "kept": a, "other": b})
        for f in ARRAY_FIELDS:
            if not merged.get(f) and other.get(f):
                merged[f] = copy.deepcopy(other[f])
    if merged.get("doi"):
        alternatives = sorted({r.get("doi") for r in records if r.get("doi") and r.get("doi") != merged["doi"]})
        if alternatives:
            merged["doi_alternatives"] = alternatives
    return merged, conflicts


def dedupe_entries(entries, res, accept_proposals=False):
    n = len(entries)
    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            d = pair_decision(entries[i]["record"], entries[j]["record"], res)
            if d:
                edges.append((i, j, d))
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    merge_edges = [e for e in edges if e[2]["decision"] == "auto_merge" or (accept_proposals and e[2]["decision"] == "propose_merge")]
    for i, j, _ in merge_edges:
        union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    clusters = []
    for members in groups.values():
        if len(members) < 2:
            continue
        records = [entries[i]["record"] for i in members]
        merged, conflicts = merge_records(records, res)
        related = [e for e in edges if e[0] in members and e[1] in members]
        decision = "auto_merge"
        if any(e[2]["decision"] == "propose_merge" for e in related):
            decision = "propose_merge"
        clusters.append({
            "cluster_id": "",
            "entry_ids": [entries[i]["entry_id"] for i in members],
            "member_indexes": members,
            "decision": "propose_merge" if decision == "propose_merge" and not accept_proposals else decision,
            "applied": decision == "auto_merge" or accept_proposals,
            "confidence": min(e[2]["confidence"] for e in related),
            "rules": [e[2] for e in related],
            "field_conflicts": conflicts,
            "merged_record": merged,
            "old_numbers": sorted(x for i in members for x in entries[i]["old_numbers"]),
        })
    applied_groups = []
    for cluster in clusters:
        if cluster["applied"]:
            applied_groups.append(cluster)
    proposals = [c for c in clusters if not c["applied"]]
    doubts = []
    for i, j, d in edges:
        if d["decision"] != "keep_separate":
            continue
        if any(i in c["member_indexes"] and j in c["member_indexes"] for c in applied_groups):
            continue
        doubts.append({
            "entry_ids": [entries[i]["entry_id"], entries[j]["entry_id"]],
            "numbers": entries[i]["old_numbers"] + entries[j]["old_numbers"],
            "rule": d["rule"], "detail": d["detail"], "confidence": d["confidence"],
        })
    return applied_groups, proposals, doubts, edges


# --------------------------------------------------------------------------
# 正文引用
# --------------------------------------------------------------------------

def split_sentences(text):
    out = []
    start = 0
    pattern = re.compile(r"(?:[。！？!?]+|(?<!\d)\.(?=\s+(?:[A-Z\u4e00-\u9fff“「(])|\s*$))")
    for m in pattern.finditer(text):
        end = m.end()
        if end > start:
            chunk = text[start:end]
            if chunk.strip():
                out.append((start, end, chunk))
        start = end
    if start < len(text) and text[start:].strip():
        out.append((start, len(text), text[start:]))
    return out


def context_kind(line, res, section):
    for kind, rx in res.context_pats:
        if rx.match(line):
            return kind
    if section and section.lower().startswith(("abstract", "摘要")):
        return "abstract"
    return "body"


def extract_citations(body, res):
    citations = []
    section = ""
    offset = 0
    for line_no, line in enumerate(body.split("\n"), start=1):
        heading = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line) or re.match(r"^\s*(\d+(?:\.\d+)*)\s+(\S.{0,80})$", line)
        if heading:
            section = clean_text(heading.group(1) if heading.lastindex == 1 else heading.group(0))
        kind = context_kind(line, res, section)
        found = []
        for category, pats in (("latex", res.latex_pats), ("numeric", res.numeric_pats), ("author_year", res.ay_pats)):
            for name, rx in pats:
                for m in rx.finditer(line):
                    found.append({
                        "type": category, "form": name,
                        "start": m.start(), "end": m.end(),
                        "raw": m.group(0), "groups": m.groups(),
                    })
        found.sort(key=lambda x: (x["start"], {"latex": 0, "numeric": 1, "author_year": 2}[x["type"]]))
        chosen = []
        last_end = -1
        for cand in found:
            if cand["start"] < last_end:
                continue
            chosen.append(cand)
            last_end = cand["end"]
        for cand in chosen:
            numbers = []
            keys = []
            authors = ""
            year = ""
            if cand["type"] == "numeric":
                numbers = parse_numbers(cand["groups"][0] if cand["groups"] else cand["raw"])
            elif cand["type"] == "latex":
                keys = [clean_text(k) for k in re.split(r"[,，]", cand["groups"][0] if cand["groups"] else "") if clean_text(k)]
            else:
                authors = clean_text(cand["groups"][0]) if cand["groups"] else ""
                year = clean_text(cand["groups"][1]) if len(cand["groups"]) > 1 else ""
            citations.append({
                "marker_id": "M%03d" % (len(citations) + 1),
                "raw": cand["raw"],
                "type": cand["type"],
                "form": cand["form"],
                "line": line_no,
                "offset": offset + cand["start"],
                "end": offset + cand["end"],
                "section": section,
                "context_kind": kind,
                "numbers": numbers,
                "keys": keys,
                "author": authors,
                "year": year,
                "resolved_entry_ids": [],
                "resolved_numbers": [],
                "new_numbers": [],
                "status": "unresolved",
                "sentence": "",
            })
        offset += len(line) + 1
    # 句子归属
    sentences = split_sentences(body)
    for c in citations:
        for start, end, text in sentences:
            if start <= c["offset"] < end or c["offset"] == end - 1:
                c["sentence"] = text.strip()[:300]
                break
    return citations


def resolve_citations(citations, canon, style, res):
    by_number = {}
    duplicates = {}
    for entry in canon:
        for num in entry["old_numbers"]:
            if num in by_number and by_number[num] is not entry:
                duplicates.setdefault(num, []).append(by_number[num]["entry_id"])
                duplicates[num].append(entry["entry_id"])
            by_number[num] = entry
    by_key = {}
    for entry in canon:
        rec = entry["record"]
        for key in (rec.get("key"), rec.get("id"), entry.get("library_key")):
            if key:
                by_key[fold_name(key)] = entry
    ay_index = {}
    for entry in canon:
        rec = entry["record"]
        fam = fold_name(surname(rec))
        yr = year_int(rec.get("year"))
        if fam and yr:
            ay_index.setdefault((fam, yr), []).append(entry)

    for c in citations:
        eids = []
        if c["type"] == "numeric":
            for num in c["numbers"]:
                entry = by_number.get(num)
                if entry:
                    c["resolved_numbers"].append(num)
                    if entry["entry_id"] not in eids:
                        eids.append(entry["entry_id"])
            if len(c["resolved_numbers"]) == len(c["numbers"]) and c["numbers"]:
                c["status"] = "ok"
            elif c["resolved_numbers"]:
                c["status"] = "partial"
            else:
                c["status"] = "dangling"
        elif c["type"] == "latex":
            for key in c["keys"]:
                entry = by_key.get(fold_name(key))
                if entry is None and key.isdigit():
                    entry = by_number.get(int(key))
                if entry and entry["entry_id"] not in eids:
                    eids.append(entry["entry_id"])
            c["status"] = "ok" if len(eids) == len([k for k in c["keys"]]) and eids else ("partial" if eids else "dangling")
        else:
            fam = fold_name(re.split(r"\s+(?:&|et\s+al)", c["author"])[0])
            yr = year_int(c["year"])
            candidates = ay_index.get((fam, yr), [])
            if len(candidates) == 1:
                eids = [candidates[0]["entry_id"]]
                c["status"] = "ok"
            elif len(candidates) > 1:
                eids = [e["entry_id"] for e in candidates]
                c["status"] = "ambiguous"
            else:
                c["status"] = "dangling"
        c["resolved_entry_ids"] = eids
    return by_number, duplicates


def reconcile(citations, canon, style, res, by_number, duplicates):
    issues = []
    entry_by_id = {e["entry_id"]: e for e in canon}
    cited_ids = set()
    for c in citations:
        cited_ids.update(c["resolved_entry_ids"])
        if style["citation_system"] != "numeric":
            continue
        if c["status"] == "dangling":
            issues.append({
                "code": "dangling_citation", "severity": "high",
                "detail": "正文标记 %s 在参考文献表中找不到对应编号 %s" % (c["raw"], c["numbers"]),
                "locator": {"line": c["line"], "marker": c["raw"]},
                "action": "补录该文献或修正编号",
            })
        elif c["status"] == "partial":
            missing = [n for n in c["numbers"] if n not in c["resolved_numbers"]]
            issues.append({
                "code": "partial_dangling_citation", "severity": "high",
                "detail": "标记 %s 中编号 %s 无对应条目" % (c["raw"], missing),
                "locator": {"line": c["line"], "marker": c["raw"]},
                "action": "补录缺失编号对应的文献",
            })
    list_numbers = sorted(n for e in canon for n in e["old_numbers"])
    if list_numbers:
        expected = set(range(1, max(list_numbers) + 1))
        gaps = sorted(expected - set(list_numbers))
        if gaps:
            issues.append({
                "code": "number_gap", "severity": "medium",
                "detail": "编号不连续，缺号 %s" % gaps,
                "locator": {"list_numbers": list_numbers},
                "action": "按首次引用顺序整体重排编号",
            })
    for num, ids in duplicates.items():
        issues.append({
            "code": "duplicate_number", "severity": "high",
            "detail": "编号 %d 同时指向多个条目 %s" % (num, ids),
            "locator": {"list_number": num},
            "action": "合并重复条目或重新编号",
        })
    uncited = []
    for entry in canon:
        if entry["entry_id"] not in cited_ids:
            uncited.append(entry)
            issues.append({
                "code": "uncited_entry", "severity": "medium",
                "detail": "条目 %s（原编号 %s）未在正文中被引用" % (
                    entry["entry_id"], entry["old_numbers"] or "无"),
                "locator": {"entry_id": entry["entry_id"], "list_numbers": entry["old_numbers"]},
                "action": "确认是否需要引用；若不需要应在文献表中删除，而不是保留未引条目",
            })
    if style["citation_system"] == "numeric":
        first_appearance = []
        seen = set()
        for c in sorted(citations, key=lambda x: x["offset"]):
            for num in c["resolved_numbers"]:
                if num not in seen:
                    seen.add(num)
                    first_appearance.append(num)
        ordered = [n for n in first_appearance if n in set(list_numbers)]
        if ordered != sorted(ordered):
            issues.append({
                "code": "out_of_order", "severity": "medium",
                "detail": "正文首次引用顺序 %s 不是升序，与顺序编码制要求的 1..N 不符" % ordered,
                "locator": {"first_appearance": ordered},
                "action": "按首次引用顺序重排文末列表并同步正文编号",
            })
    else:
        first_appearance = []
        for c in sorted(citations, key=lambda x: x["offset"]):
            first_appearance.extend(c["resolved_entry_ids"])
        for c in citations:
            if c["status"] == "ambiguous":
                issues.append({
                    "code": "author_year_ambiguous", "severity": "high",
                    "detail": "著者-出版年标记 %s 对应多条同作者同年文献，需要 a/b 后缀区分" % c["raw"],
                    "locator": {"line": c["line"], "marker": c["raw"]},
                    "action": "补充 a/b 后缀并同步文末条目",
                })
            elif c["status"] == "dangling":
                issues.append({
                    "code": "author_year_unmatched", "severity": "high",
                    "detail": "著者-出版年标记 %s 在文献表中找不到匹配条目" % c["raw"],
                    "locator": {"line": c["line"], "marker": c["raw"]},
                    "action": "核对作者姓氏、年份或补录条目",
                })
    return {
        "issues": issues,
        "first_appearance": first_appearance,
        "uncited_entry_ids": [e["entry_id"] for e in uncited],
        "list_numbers": list_numbers,
        "duplicate_numbers": {str(k): v for k, v in duplicates.items()},
    }


def plan_renumber(canon, citations, style):
    if style["citation_system"] != "numeric":
        for entry in canon:
            entry["new_number"] = None
        return [], {}
    by_number = {}
    for entry in canon:
        for num in entry["old_numbers"]:
            by_number[num] = entry
    order = []
    seen = set()
    for c in sorted(citations, key=lambda x: x["offset"]):
        for num in c["numbers"]:
            entry = by_number.get(num)
            if entry and entry["entry_id"] not in seen:
                seen.add(entry["entry_id"])
                order.append(entry)
    for entry in sorted(canon, key=lambda e: min(e["old_numbers"] or [10 ** 6])):
        if entry["entry_id"] not in seen:
            seen.add(entry["entry_id"])
            order.append(entry)
    for i, entry in enumerate(order, start=1):
        entry["new_number"] = i
    old2new = {}
    plan = []
    for entry in canon:
        for num in entry["old_numbers"]:
            old2new[num] = entry["new_number"]
            plan.append({"old": num, "new": entry["new_number"], "entry_id": entry["entry_id"]})
    plan.sort(key=lambda x: x["old"])
    return order, old2new


def render_number_marker(raw, numbers):
    text = raw.strip()
    full_width = text.startswith("［")
    superscript = text.startswith("^")
    compressed = []
    i = 0
    numbers = sorted(set(numbers))
    while i < len(numbers):
        j = i
        while j + 1 < len(numbers) and numbers[j + 1] == numbers[j] + 1:
            j += 1
        if j - i >= 2:
            compressed.append("%d-%d" % (numbers[i], numbers[j]))
        else:
            compressed.extend(str(n) for n in numbers[i:j + 1])
        i = j + 1
    body = ",".join(compressed)
    if full_width:
        return "［" + body + "］"
    if superscript:
        return "^[" + body + "]"
    return "[" + body + "]"


# --------------------------------------------------------------------------
# 论断与对齐
# --------------------------------------------------------------------------

def paragraphs(body):
    out = []
    buf = []
    start = None
    offset = 0
    for line in body.split("\n"):
        if line.strip() == "":
            if buf:
                out.append((start, "\n".join(buf)))
                buf = []
                start = None
        else:
            if start is None:
                start = offset
            buf.append(line)
        offset += len(line) + 1
    if buf:
        out.append((start, "\n".join(buf)))
    return out


def has_cue(sentence, res):
    cues = []
    for word in res.cues["claim_verbs_zh"]:
        if word in sentence:
            cues.append("verb:" + word)
    low = sentence.lower()
    for word in res.cues["claim_verbs_en"]:
        if re.search(r"\b" + re.escape(word) + r"\b", low):
            cues.append("verb:" + word)
    for word in res.cues["novelty_cues"]:
        if word.lower() in low:
            cues.append("novelty:" + word)
    for rx in res.stat_pats:
        m = rx.search(sentence)
        if m:
            cues.append("stat:" + m.group(0))
    return cues[:5]


def analyze_claims(body, citations, res):
    candidates = []
    late = []
    for start, text in paragraphs(body):
        if len(text.strip()) < 10:
            continue
        local_sents = split_sentences(text)
        sents = [(start + a, start + b, s) for a, b, s in local_sents]
        para_markers = [c for c in citations if start <= c["offset"] < start + len(text)]
        line_no = body[:start].count("\n") + 1
        cited_sent_indices = set()
        for idx, (s, e, sent) in enumerate(sents):
            if any(s <= c["offset"] < e for c in para_markers):
                cited_sent_indices.add(idx)
        for idx, (s, e, sent) in enumerate(sents):
            if len(sent.strip()) < res.cues.get("min_sentence_chars", 12):
                continue
            cues = has_cue(sent, res)
            if not cues or idx in cited_sent_indices:
                continue
            later = [i for i in cited_sent_indices if i > idx]
            if later:
                late.append({
                    "kind": "citation_attached_later_in_paragraph",
                    "line": line_no + sent_line_offset(text, s - start),
                    "sentence": sent.strip()[:200],
                    "cues": cues,
                    "related_markers": [c["raw"] for c in para_markers],
                    "action": "该句含论断线索但引用挂在同段后面的句子上，确认引用是否应前移；脚本不自动移动",
                })
            else:
                candidates.append({
                    "kind": "claim_without_citation",
                    "line": line_no + sent_line_offset(text, s - start),
                    "sentence": sent.strip()[:200],
                    "cues": cues,
                    "action": "确认该论断是否需要来源；如需，补引到该句句末（不要补到整段末尾）",
                })
    for c in citations:
        if c["status"] in ("dangling", "partial") and c["sentence"]:
            candidates.append({
                "kind": "citation_unresolved",
                "line": c["line"],
                "sentence": c["sentence"][:200],
                "cues": ["marker:" + c["raw"]],
                "action": "引用标记无法落到文献表条目，该句证据链断裂，需先补录文献",
            })
    return candidates, late


def sent_line_offset(paragraph_text, local_index):
    return paragraph_text[:local_index].count("\n")


def content_tokens(text, res):
    text = text or ""
    stop_en = set(res.cues["stopwords_en"])
    stop_zh = set(res.cues["stopwords_zh"])
    latin = {w for w in re.findall(r"[a-z][a-z\-]{3,}", text.lower()) if w not in stop_en}
    grams = set()
    for seq in re.findall(r"[\u4e00-\u9fff]+", text):
        for i in range(len(seq) - 1):
            gram = seq[i:i + 2]
            if gram[0] in stop_zh and gram[1] in stop_zh:
                continue
            grams.add(gram)
    return latin | grams


def analyze_alignment(citations, canon, res):
    by_id = {e["entry_id"]: e for e in canon}
    rows = []
    for c in citations:
        if not c["sentence"] or not c["resolved_entry_ids"]:
            continue
        sent_tokens = content_tokens(c["sentence"], res)
        if len(sent_tokens) < res.cues["alignment"].get("min_sentence_tokens", 5):
            continue
        best = None
        for eid in c["resolved_entry_ids"]:
            entry = by_id.get(eid)
            if not entry:
                continue
            rec = entry["record"]
            ref_text = " ".join([rec.get("title", ""), " ".join(rec.get("keywords") or []), rec.get("abstract", "")])
            ref_tokens = content_tokens(ref_text, res)
            shared = sent_tokens & ref_tokens
            score = round(len(shared) / max(1, min(len(sent_tokens), 12)), 3)
            lang_match = (cjk_ratio(c["sentence"]) >= 0.2) == (rec.get("language") == "zh")
            row = {
                "marker": c["raw"], "line": c["line"], "entry_id": eid,
                "shared_terms": sorted(shared)[:10], "overlap": score,
                "verdict": "strong" if len(shared) >= 2 else ("weak" if shared else "none"),
                "language_match": lang_match,
            }
            if best is None or row["overlap"] > best["overlap"]:
                best = row
        if best:
            if not best["shared_terms"] and not best["language_match"]:
                best["verdict"] = "cross_language_not_evaluated"
            rows.append(best)
    return rows


# --------------------------------------------------------------------------
# 条目装配
# --------------------------------------------------------------------------

def match_score(a, b, res):
    if a.get("doi") and b.get("doi") and a["doi"] == b["doi"]:
        return 1.0, "same_doi"
    ta = norm_title(a.get("title", ""), res)
    tb = norm_title(b.get("title", ""), res)
    if not ta or not tb:
        return 0.0, ""
    sim = difflib.SequenceMatcher(None, ta, tb).ratio()
    fa, fb = fold_name(surname(a)), fold_name(surname(b))
    same_author = bool(fa) and fa == fb
    if sim >= 0.98 and (same_author or not fa or not fb):
        return 0.95, "same_title"
    if sim >= 0.92 and same_author:
        return 0.90, "title_author"
    if sim >= 0.95:
        return 0.88, "near_identical_title"
    if sim >= 0.85 and same_author:
        return 0.82, "title_author_fuzzy"
    return 0.0, ""


def enrich_entry(entry, lib_rec, res, policy):
    rec = entry["record"]
    conflicts = []
    for f in FILL_FIELDS:
        mine, theirs = rec.get(f, ""), lib_rec.get(f, "")
        if not mine and theirs:
            rec[f] = copy.deepcopy(theirs)
            rec.setdefault("field_provenance", {})[f] = "library:%s" % lib_rec.get("id", "")
        elif mine and theirs and not same_value(f, mine, theirs) and f in policy["conflict_fields"]:
            conflicts.append({"field": f, "manuscript": mine, "library": theirs})
            if policy.get("prefer") == "library":
                rec[f] = copy.deepcopy(theirs)
                rec.setdefault("field_provenance", {})[f] = "library:%s" % lib_rec.get("id", "")
    for f in ARRAY_FIELDS:
        if not rec.get(f) and lib_rec.get(f):
            rec[f] = copy.deepcopy(lib_rec[f])
    if not rec.get("type") or rec.get("type") == "misc":
        rec["type"] = lib_rec.get("type", rec.get("type", "misc"))
    if not rec.get("language") or rec.get("language") == "unknown":
        rec["language"] = lib_rec.get("language", "en")
    entry["field_conflicts"] = conflicts
    return entry


def build_entries(list_entries, lib_records, res):
    policy = res.fieldmap["merge_policy"]
    entries = []
    used_lib = set()
    for i, item in enumerate(list_entries):
        rec = item["record"]
        entry = {
            "entry_id": "L%02d" % (i + 1),
            "old_numbers": [item["list_number"]] if item.get("list_number") else [],
            "record": rec,
            "raw": item.get("raw", ""),
            "line": item.get("line"),
            "library": None,
            "field_conflicts": [],
        }
        best = None
        for lib_rec in lib_records:
            score, method = match_score(rec, lib_rec, res)
            if score >= 0.80 and (best is None or score > best[0]):
                best = (score, method, lib_rec)
        if best:
            score, method, lib_rec = best
            used_lib.add(id(lib_rec))
            entry["library"] = {
                "record_id": lib_rec.get("id"),
                "key": lib_rec.get("key", ""),
                "matched_by": method,
                "score": score,
            }
            entry["library_key"] = lib_rec.get("key", "")
            enrich_entry(entry, lib_rec, res, policy)
        entries.append(entry)
    library_only = [r for r in lib_records if id(r) not in used_lib]
    return entries, library_only


def build_canon(entries, applied_groups, res):
    by_entry_id = {e["entry_id"]: e for e in entries}
    consumed = set()
    canon = []
    for cluster in applied_groups:
        members = [by_entry_id[eid] for eid in cluster["entry_ids"]]
        consumed.update(cluster["entry_ids"])
        canon.append({
            "entry_id": "",
            "old_numbers": cluster["old_numbers"],
            "record": cluster["merged_record"],
            "members": members,
            "decision": cluster["decision"],
            "merge": {
                "rules": cluster["rules"],
                "confidence": cluster["confidence"],
                "field_conflicts": cluster["field_conflicts"],
            },
        })
    for entry in entries:
        if entry["entry_id"] in consumed:
            continue
        canon.append({
            "entry_id": "",
            "old_numbers": entry["old_numbers"],
            "record": copy.deepcopy(entry["record"]),
            "members": [entry],
            "decision": "single",
            "merge": None,
        })
    canon.sort(key=lambda e: min(e["old_numbers"] or [10 ** 6]))
    for i, entry in enumerate(canon, start=1):
        entry["entry_id"] = "E%02d" % i
    return canon


# --------------------------------------------------------------------------
# 输出装配
# --------------------------------------------------------------------------

def reference_row(entry, style, res, access_date, missing_required_all):
    rec = entry["record"]
    formatted, miss_req, miss_rec = render_reference(rec, style, res, access_date)
    status = "ok"
    if miss_req:
        status = "missing_required"
    elif entry["decision"] == "propose_merge":
        status = "proposed_merge"
    provenance = {"manuscript": [], "library": []}
    for member in entry["members"]:
        if member.get("old_numbers"):
            provenance["manuscript"].append({
                "number": member["old_numbers"][0],
                "line": member.get("line"),
                "locator": (member["record"].get("source") or {}).get("locator", ""),
            })
        if member.get("library"):
            provenance["library"].append(member["library"])
    row = {
        "entry_id": entry["entry_id"],
        "number": entry.get("new_number"),
        "old_numbers": entry["old_numbers"],
        "formatted": formatted,
        "record": rec,
        "doi": rec.get("doi", ""),
        "status": status,
        "missing_required": miss_req,
        "missing_recommended": miss_rec,
        "provenance": provenance,
    }
    if entry.get("merge"):
        row["merge"] = entry["merge"]
    return row, miss_req, miss_rec


def shapless_summary(rows):
    return {
        "entries": len(rows),
        "with_doi": sum(1 for r in rows if r.get("doi")),
        "missing_required": sum(len(r["missing_required"]) for r in rows),
        "missing_recommended": sum(len(r["missing_recommended"]) for r in rows),
    }


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def audit_markdown(result):
    lines = []
    lines.append("# 引用审计报告（自动生成）")
    lines.append("")
    lines.append("- 案例：`%s`" % result.get("case_id"))
    lines.append("- 状态：`%s`" % result.get("status"))
    lines.append("- 目标规范：%s" % result.get("target_style", {}).get("label", ""))
    lines.append("- 生成时间：%s（UTC）" % result.get("generated_at"))
    lines.append("")
    lines.append("## 1. 关键指标")
    lines.append("")
    qc = result.get("qc", {})
    lines.append("| 指标 | 值 |")
    lines.append("|---|---|")
    for key in ("markers_total", "markers_resolved", "markers_dangling", "entries_total",
                "entries_cited", "entries_uncited", "numbering_continuous",
                "duplicates_found", "duplicates_auto_merged", "duplicates_proposed",
                "missing_required_fields", "missing_recommended_fields",
                "invalid_doi", "claim_candidates", "alignment_weak"):
        if key in qc:
            lines.append("| %s | `%s` |" % (key, qc[key]))
    lines.append("")
    lines.append("## 2. 材料")
    lines.append("")
    for m in result.get("materials", []):
        lines.append("- **%s**：`%s`（%s，%s）" % (
            m.get("role"), m.get("path"), m.get("format") or "unknown",
            m.get("note") or ("%s 条/字符" % m.get("count", ""))))
    lines.append("")
    lines.append("## 3. 合并决策")
    lines.append("")
    clusters = result.get("dedupe", {}).get("clusters", [])
    if not clusters:
        lines.append("（未发现候选重复）")
    else:
        lines.append("| 簇 | 决策 | 成员 | 规则 | 置信度 |")
        lines.append("|---|---|---|---|---|")
        for c in clusters:
            rules = ", ".join(r.get("rule", "") for r in c.get("rules", []))
            lines.append("| %s | %s | %s | %s | %.2f |" % (
                c.get("cluster_id") or "-", c.get("decision"),
                ", ".join(c.get("entry_ids", [])), rules, c.get("confidence", 0)))
    lines.append("")
    if result.get("merge_proposals"):
        lines.append("### 待确认的合并提议（未自动执行）")
        lines.append("")
        for p in result["merge_proposals"]:
            lines.append("- %s：%s（%s）" % (
                p.get("entry_ids"), p.get("detail"), p.get("rule")))
        lines.append("")
    lines.append("## 4. 编号重排")
    lines.append("")
    plan = result.get("reconcile", {}).get("renumber_plan", [])
    if not plan:
        lines.append("（著者-出版年制或无需重排）")
    else:
        lines.append("| 旧编号 | 新编号 | 条目 |")
        lines.append("|---|---|---|")
        for row in plan:
            lines.append("| %s | %s | %s |" % (row["old"], row["new"], row["entry_id"]))
    lines.append("")
    lines.append("## 5. 问题与待人工确认")
    lines.append("")
    issues = result.get("reconcile", {}).get("issues", [])
    if issues:
        lines.append("| 级别 | 代码 | 说明 | 定位 |")
        lines.append("|---|---|---|---|")
        for it in issues:
            lines.append("| %s | %s | %s | `%s` |" % (
                it.get("severity"), it.get("code"), it.get("detail"), it.get("locator")))
    else:
        lines.append("（无阻断问题）")
    lines.append("")
    uncertainty = result.get("uncertainty", [])
    if uncertainty:
        lines.append("### 不确定性")
        lines.append("")
        for u in uncertainty:
            lines.append("- **%s**：%s → 需要：%s" % (u.get("kind"), u.get("reason"), u.get("needs")))
        lines.append("")
    return "\n".join(lines) + "\n"


def make_status(citations, canon, missing_required_total, materials_ok, library_gap, parse_errors):
    if not materials_ok:
        return "unreadable"
    blocking = False
    if any(c["status"] in ("dangling", "partial") for c in citations):
        blocking = True
    if missing_required_total:
        blocking = True
    if library_gap:
        blocking = True
    if parse_errors:
        blocking = True
    return "partial" if blocking else "ok"


# --------------------------------------------------------------------------
# 材料定位
# --------------------------------------------------------------------------

MANUSCRIPT_KEYS = ["manuscript", "manuscript_path", "paper", "paper_path", "draft",
                   "draft_path", "source_document", "writing_sample", "document", "text"]
LIBRARY_KEYS = ["library", "library_path", "references_path", "reference_library",
                "bibliography", "bib", "refs", "reference_file", "library_file", "bibtex"]


def resolve_path(value, bases):
    if not isinstance(value, str) or not value.strip():
        return None
    p = Path(value)
    if p.is_absolute() and p.exists():
        return p
    for base in bases:
        q = (base / p) if not p.is_absolute() else p
        if q.exists():
            return q
    return None


def resolve_inputs(case, case_path, res):
    input_dir = case_path.parent
    bases = [input_dir, input_dir.parent, Path.cwd(), Path("/input"), Path("/app/work")]
    manuscript = None
    library = None
    inline = None
    notes = []

    def harvest(container):
        nonlocal manuscript, library, inline
        for key, value in (container or {}).items():
            if not isinstance(value, str) or not value.strip():
                continue
            low_key = key.lower()
            low_val = value.lower()
            is_lib_key = any(k in low_key for k in ("library", "bib", "ref", "bibliograph"))
            is_ms_key = any(k in low_key for k in ("manuscript", "paper", "draft", "source", "document", "text"))
            if is_lib_key and low_val.endswith((".bib", ".ris", ".json", ".txt", ".md")):
                found = resolve_path(value, bases)
                if found:
                    library = library or found
            elif is_ms_key and low_val.endswith((".md", ".txt", ".tex", ".docx", ".pdf", ".doc")):
                found = resolve_path(value, bases)
                if found:
                    manuscript = manuscript or found

    harvest(case)
    for key in ("materials", "files", "inputs", "attachments"):
        items = case.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    role = " ".join(str(item.get(k, "")) for k in ("role", "kind", "type", "name", "label", "path")).lower()
                    path = item.get("path") or item.get("file") or item.get("url")
                    if not path:
                        continue
                    found = resolve_path(path, bases)
                    if not found:
                        continue
                    if any(k in role for k in ("manuscript", "paper", "draft", "稿件", "正文", "source")):
                        manuscript = manuscript or found
                    elif any(k in role for k in ("library", "bib", "reference", "文献", "bibliograph")):
                        library = library or found
                    elif found.suffix.lower() in (".bib", ".ris"):
                        library = library or found
                    elif manuscript is None and found.suffix.lower() in (".md", ".txt", ".tex", ".docx", ".pdf"):
                        manuscript = manuscript or found
                elif isinstance(item, str):
                    found = resolve_path(item, bases)
                    if found:
                        if found.suffix.lower() in (".bib", ".ris"):
                            library = library or found
                        elif manuscript is None:
                            manuscript = manuscript or found
    refs = case.get("references")
    if isinstance(refs, list):
        inline = refs
    elif isinstance(refs, str) and not library:
        found = resolve_path(refs, bases)
        if found:
            library = found
    if manuscript is None or library is None:
        scan = []
        for base in (input_dir, Path("/input")):
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if p.is_file() and p.suffix.lower() in (".bib", ".ris", ".json", ".md", ".txt", ".tex", ".docx", ".pdf"):
                    if p.name.lower() in ("case.json", "task.md") or p.name.startswith("."):
                        continue
                    if "output" in p.parts or "work" in p.parts:
                        continue
                    scan.append(p)
        bibs = [p for p in scan if p.suffix.lower() in (".bib", ".ris")]
        if library is None and bibs:
            library = bibs[0]
        if manuscript is None:
            candidates = [p for p in scan if p.suffix.lower() in (".md", ".txt", ".tex", ".docx", ".pdf")]
            candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
            for p in candidates:
                if bibs and p == bibs[0]:
                    continue
                try:
                    text = read_document(p)
                except Unreadable:
                    continue
                if len(text.strip()) > 200:
                    manuscript = p
                    break
    if manuscript is None:
        notes.append("未找到稿件文件")
    if library is None and inline is None:
        notes.append("未找到独立文献库，将只使用稿件自带的参考文献表")
    return manuscript, library, inline, notes


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

def run_check(case_path, out_path, work_dir, res, merge_proposals=False, style_name=None,
              input_dir=None, access_date=""):
    case_path = Path(case_path)
    case = {}
    if case_path.exists():
        try:
            case = json.loads(read_text(case_path))
        except Exception as exc:  # noqa: BLE001
            case = {"_parse_error": str(exc)}
    case_id = str(case.get("case_id") or case.get("id") or "unknown")
    input_dir = Path(input_dir) if input_dir else case_path.parent
    manuscript_path, library_path, inline, notes = resolve_inputs(case, case_path, res)
    if input_dir and not manuscript_path:
        manuscript_path = None
    work_dir = Path(work_dir)
    out_path = Path(out_path)
    materials = []
    parse_errors = []
    body = ""
    heading = ""
    list_entries = []
    manuscript_text = ""
    if manuscript_path:
        try:
            manuscript_text = read_document(manuscript_path)
            list_start, heading, list_entries = split_reference_list(manuscript_text, res)
            body = manuscript_text[:list_start] if list_start is not None else manuscript_text
            materials.append({
                "role": "manuscript", "path": str(manuscript_path),
                "format": manuscript_path.suffix.lower().lstrip("."),
                "chars": len(manuscript_text),
                "list_entries": len(list_entries),
                "has_reference_list": bool(list_start is not None),
                "note": "参考文献表起始行 %s" % (heading or "未检出"),
            })
        except (Unreadable, OSError) as exc:
            parse_errors.append("稿件不可读: %s" % exc)
            materials.append({"role": "manuscript", "path": str(manuscript_path), "read": False, "note": str(exc)})
    lib_records = []
    if inline is not None:
        tmp = json.dumps({"references": inline}, ensure_ascii=False)
        lib_records = parse_json_library(tmp, Path("<inline>"), res)
        materials.append({"role": "library", "path": "<case.references>", "format": "json",
                          "count": len(lib_records), "note": "case.json 内联文献库"})
    elif library_path:
        try:
            lib_records, info = parse_library(library_path, res)
            info["role"] = "library"
            materials.append(info)
        except (Unreadable, OSError, ValueError) as exc:
            parse_errors.append("文献库不可读: %s" % exc)
            materials.append({"role": "library", "path": str(library_path), "read": False, "note": str(exc)})
    style, style_source = res.resolve_style(style_name or "") if style_name else (None, "")
    if style is None:
        blob = " ".join(str(case.get(k, "")) for k in
                        ("style", "citation_style", "target_style", "format", "reference_style", "spec", "constraints"))
        style, style_source = res.resolve_style(blob)
        if style is None:
            numeric_hits = sum(len(rx.findall(body)) for _, rx in res.numeric_pats)
            ay_hits = sum(len(rx.findall(body)) for _, rx in res.ay_pats)
            if ay_hits > numeric_hits:
                style, style_source = res.styles["apa7"], "inferred:author-year markers"
            else:
                style, style_source = res.styles["gbt7714-2015"], "default:GB/T 7714—2015"
    entries, library_only = build_entries(list_entries, lib_records, res)
    applied, proposals, doubts, edges = dedupe_entries(entries, res, merge_proposals)
    canon = build_canon(entries, applied, res)
    citations = extract_citations(body, res)
    by_number, duplicates = resolve_citations(citations, canon, style, res)
    rec_info = reconcile(citations, canon, style, res, by_number, duplicates)
    order, old2new = plan_renumber(canon, citations, style)
    for c in citations:
        if c["type"] == "numeric":
            c["new_numbers"] = [old2new.get(n) for n in c["numbers"]]

    # 渲染
    access = access_date or case.get("access_date", "") or case.get("citation_access_date", "")
    refs = []
    missing_fields = []
    verification = []
    missing_required_total = 0
    for entry in order:
        row, miss_req, miss_rec = reference_row(entry, style, res, access, None)
        refs.append(row)
        missing_required_total += len(miss_req)
        for f in miss_req:
            missing_fields.append({
                "entry_id": entry["entry_id"], "field": f, "severity": "required",
                "why": "目标规范 %s 的 %s 类型要求该字段" % (style["id"], entry["record"].get("type")),
                "action": "从文献库/原文补录；无法补录时保留 〔缺:%s〕 标记" % f,
            })
        for f in miss_rec:
            missing_fields.append({
                "entry_id": entry["entry_id"], "field": f, "severity": "recommended",
                "why": "目标规范 %s 推荐该字段（影响可核验性）" % style["id"],
                "action": "补录可提升条目可核验性，不阻断交付",
            })
        v = verify_doi(entry["record"].get("doi", ""), res)
        v["entry_id"] = entry["entry_id"]
        if entry["record"].get("doi_invalid"):
            v["invalid_raw"] = entry["record"]["doi_invalid"]
        verification.append(v)
        if v.get("example_prefix"):
            pass

    # 正文改写
    edits = []
    rewrites = []
    for c in citations:
        if c["type"] != "numeric":
            continue
        if not c["numbers"]:
            continue
        mapped = [old2new.get(n) for n in c["numbers"]]
        if any(m is None for m in mapped):
            continue
        new_nums = sorted(set(mapped))
        new_raw = render_number_marker(c["raw"], new_nums)
        if new_raw != c["raw"]:
            edits.append((c["offset"], c["end"], new_raw, c, new_nums))
    new_body = body
    for start, end, rep, c, new_nums in sorted(edits, key=lambda x: x[0], reverse=True):
        new_body = new_body[:start] + rep + new_body[end:]
        rewrites.append({
            "line": c["line"], "old": c["raw"], "new": rep,
            "old_numbers": c["numbers"], "new_numbers": new_nums,
        })
    rewrites.sort(key=lambda x: x["line"])

    # 文献表渲染（含编号）
    list_lines = []
    for entry in order:
        row = next(r for r in refs if r["entry_id"] == entry["entry_id"])
        prefix = ""
        if style["citation_system"] == "numeric" and entry.get("new_number"):
            prefix = style["list_prefix"].format(n=entry["new_number"])
        elif style["citation_system"] == "numeric":
            prefix = ""
        list_lines.append(prefix + row["formatted"])
    heading_line = heading or ("## 参考文献" if style["citation_system"] == "numeric" else "## References")
    if not heading_line.startswith("#"):
        heading_line = "## " + heading_line.lstrip("# ").strip()
    out_text = new_body.rstrip()
    if out_text:
        out_text += "\n\n"
    out_text += heading_line + "\n\n" + "\n".join(list_lines) + "\n"

    # 论断 / 对齐
    claim_candidates, late_attach = analyze_claims(body, citations, res)
    alignment = analyze_alignment(citations, canon, res)
    weak_alignment = [a for a in alignment if a["verdict"] in ("weak", "none")]

    # 统计
    markers_total = len(citations)
    markers_resolved = sum(1 for c in citations if c["status"] == "ok" and c["resolved_entry_ids"])
    markers_dangling = sum(1 for c in citations if c["status"] in ("dangling", "partial"))
    entries_cited = sum(1 for e in canon if any(e["entry_id"] in c["resolved_entry_ids"] for c in citations))
    entries_uncited = len(canon) - entries_cited
    list_numbers = sorted(n for e in canon for n in e["old_numbers"])
    numbering_continuous = bool(list_numbers) and list_numbers == list(range(1, max(list_numbers) + 1))
    invalid_doi = sum(1 for v in verification if v.get("present") and not v["syntax_ok"])
    qc = {
        "markers_total": markers_total,
        "markers_resolved": markers_resolved,
        "markers_dangling": markers_dangling,
        "entries_total": len(canon),
        "entries_cited": entries_cited,
        "entries_uncited": entries_uncited,
        "numbering_continuous": numbering_continuous,
        "gaps": sorted(set(range(1, max(list_numbers) + 1)) - set(list_numbers)) if list_numbers else [],
        "duplicates_found": len(applied) + len(proposals) + len(doubts),
        "duplicates_auto_merged": sum(1 for c in applied if len(c["entry_ids"]) > 1),
        "duplicates_proposed": len(proposals),
        "kept_separate": len(doubts),
        "missing_required_fields": missing_required_total,
        "missing_recommended_fields": sum(1 for m in missing_fields if m["severity"] == "recommended"),
        "invalid_doi": invalid_doi,
        "example_prefix_doi": sum(1 for v in verification if v.get("example_prefix")),
        "claim_candidates": len(claim_candidates),
        "late_attachment": len(late_attach),
        "alignment_checked": len(alignment),
        "alignment_weak": len(weak_alignment),
        "renumbered_markers": len(rewrites),
        "sections_scanned": len({c["section"] for c in citations if c["section"]}),
        "contexts": {kind: sum(1 for c in citations if c["context_kind"] == kind)
                     for kind in ("body", "figure", "table", "appendix", "abstract")},
    }

    # 不确定性
    uncertainty = []
    seen_un = set()

    def add_uncertainty(kind, reason, needs, locator=None, key=None):
        k = key or (kind + "|" + reason)
        if k in seen_un:
            return
        seen_un.add(k)
        uncertainty.append({"kind": kind, "reason": reason, "needs": needs, "locator": locator or {}})

    for issue in rec_info["issues"]:
        if issue["code"] in ("dangling_citation", "partial_dangling_citation"):
            add_uncertainty("dangling_citation", issue["detail"], issue["action"], issue["locator"])
        elif issue["code"] == "uncited_entry":
            add_uncertainty("uncited_entry", issue["detail"], issue["action"], issue["locator"])
        elif issue["code"] == "author_year_ambiguous":
            add_uncertainty("author_year_ambiguous", issue["detail"], issue["action"], issue["locator"])
    for proposal in proposals:
        add_uncertainty(
            "duplicate_not_merged",
            "条目 %s 可能为同一文献的不同版本（规则 %s，置信度 %.2f），默认不自动合并" % (
                proposal["entry_ids"],
                ", ".join(r["rule"] for r in proposal["rules"]),
                proposal["confidence"]),
            "人工比对题名/作者/年份，确认后用 --merge-proposals 接受，或手工保留两条",
            {"entry_ids": proposal["entry_ids"], "old_numbers": proposal["old_numbers"]},
        )
    for doubt in doubts:
        add_uncertainty(
            "kept_separate",
            "条目 %s 判定为不同文献：%s" % (doubt["numbers"], doubt["detail"]),
            "如为同一文献，请合并；脚本按不同文献保留",
            {"entry_ids": doubt["entry_ids"]},
        )
    if library_path:
        for entry in entries:
            if not entry.get("library"):
                add_uncertainty(
                    "entry_not_in_library",
                    "稿件条目（原编号 %s）在文献库中没有可匹配记录" % (entry["old_numbers"] or "无"),
                    "确认文献库是否为完整快照；必要时补录或核验该条目真实性",
                    {"line": entry.get("line")},
                )
        for lib_rec in library_only:
            add_uncertainty(
                "library_only_entry",
                "文献库条目 %s 未出现在稿件参考文献表中" % lib_rec.get("key", lib_rec.get("id")),
                "确认是漏引、备选文献还是应从文献库剔除",
                {"library_key": lib_rec.get("key", ""), "title": lib_rec.get("title", "")[:80]},
            )
    for entry in canon:
        if entry["record"].get("doi_invalid"):
            add_uncertainty(
                "invalid_doi",
                "条目 %s 的 DOI 语法无效：%s" % (entry["entry_id"], entry["record"]["doi_invalid"]),
                "人工核验 DOI 或从原文重新提取；渲染时不输出该 DOI",
                {"entry_id": entry["entry_id"]},
            )
        for conflict in (entry.get("merge") or {}).get("field_conflicts", []):
            add_uncertainty(
                "metadata_conflict",
                "条目 %s 合并时字段 %s 冲突（保留 %s，另一值 %s）" % (
                    entry["entry_id"], conflict["field"], conflict["kept"], conflict["other"]),
                "人工确认以哪个值为准",
                {"entry_id": entry["entry_id"], "field": conflict["field"]},
            )
    for v in verification:
        if v.get("example_prefix"):
            add_uncertainty(
                "example_prefix_doi",
                "条目 %s 的 DOI 使用示例前缀 %s，不对应真实文献" % (v["entry_id"], v["prefix"]),
                "替换为真实 DOI，或明确标注为示例数据",
                {"entry_id": v["entry_id"], "doi": v["doi"]},
            )
    if weak_alignment:
        add_uncertainty(
            "alignment_weak",
            "%d 条引用句与被引文献的题名/关键词重合度低，可能是论断与文献不匹配或跨主题引用" % len(weak_alignment),
            "逐句比对原文摘要与结论；脚本只提示，不判定对错",
            {"markers": [a["marker"] for a in weak_alignment][:20]},
        )
    if parse_errors:
        for err in parse_errors:
            add_uncertainty("parse_error", err, "修复文件或改用平台转换工具", {})

    status = make_status(
        citations, canon, missing_required_total,
        materials_ok=bool(manuscript_text.strip() or canon),
        library_gap=bool(library_path and any(not e.get("library") for e in entries)),
        parse_errors=parse_errors if (manuscript_path or library_path) else [],
    )

    # 证据
    evidence = []
    for cluster in applied:
        if len(cluster["entry_ids"]) < 2:
            continue
        evidence.append({
            "id": "EV%02d" % (len(evidence) + 1),
            "claim": "条目 %s 合并为一条（旧编号 %s）" % (cluster["entry_ids"], cluster["old_numbers"]),
            "basis": "; ".join("%s: %s" % (r["rule"], r["detail"]) for r in cluster["rules"]),
            "locator": {"entry_ids": cluster["entry_ids"], "old_numbers": cluster["old_numbers"]},
        })
    for row in rewrites:
        evidence.append({
            "id": "EV%02d" % (len(evidence) + 1),
            "claim": "正文标记 %s 改为 %s（第 %d 行）" % (row["old"], row["new"], row["line"]),
            "basis": "按正文首次引用顺序重排，映射见 reconcile.renumber_plan",
            "locator": {"line": row["line"]},
        })
    for entry in canon:
        if entry.get("merge"):
            continue
        src = entry["members"][0]["record"].get("source", {})
        evidence.append({
            "id": "EV%02d" % (len(evidence) + 1),
            "claim": "条目 %s 的字段来源" % entry["entry_id"],
            "basis": "稿件列表 %s；文献库 %s" % (
                src.get("locator", "无"), (entry["members"][0].get("library") or {}).get("record_id", "未匹配")),
            "locator": {"entry_id": entry["entry_id"], "source": src},
        })

    # 变更日志
    change_log = [
        {"action": "read_case", "detail": "case_id=%s；材料 %d 个" % (case_id, len(materials)), "at": "step 1"},
        {"action": "parse_manuscript", "detail": "稿件 %s 字符，参考文献表 %d 条" % (len(manuscript_text), len(list_entries)), "at": "step 2"},
        {"action": "parse_library", "detail": "文献库记录 %d 条" % len(lib_records), "at": "step 2"},
        {"action": "match_library", "detail": "%d/%d 条稿件条目匹配到文献库记录" % (
            sum(1 for e in entries if e.get("library")), len(entries)), "at": "step 3"},
        {"action": "dedupe", "detail": "自动合并 %d 簇，待确认提议 %d 簇，判定不合并 %d 对" % (
            sum(1 for c in applied if len(c["entry_ids"]) > 1), len(proposals), len(doubts)), "at": "step 4"},
        {"action": "style", "detail": "目标规范 %s（来源 %s），渲染 %d 条" % (
            style["id"], style_source or style_name or "default", len(refs)), "at": "step 5"},
        {"action": "renumber", "detail": "重排后条目 %d 条；改写正文标记 %d 处" % (len(canon), len(rewrites)), "at": "step 6"},
        {"action": "write_output", "detail": "result.json + 稿件 + 文献表 + 审计报告", "at": "step 7"},
    ]

    # 工件
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    manuscript_out = write_text(work_dir / "manuscript.formatted.md", out_text)
    refs_out = write_text(work_dir / "references.formatted.md",
                          heading_line + "\n\n" + "\n".join(list_lines) + "\n")
    result = {
        "case_id": case_id,
        "status": status,
        "skill": {"name": "reference-style-reconciler", "version": VERSION},
        "generated_at": iso_now(),
        "target_style": {
            "id": style["id"], "label": style["label"],
            "citation_system": style["citation_system"],
            "source": style_source or (style_name or "default"),
        },
        "materials": materials,
        "references": refs,
        "intext_citations": citations,
        "dedupe": {
            "clusters": [
                {
                    "cluster_id": "C%02d" % (i + 1),
                    "entry_ids": c["entry_ids"],
                    "decision": c["decision"],
                    "applied": c["applied"],
                    "confidence": c["confidence"],
                    "rules": c["rules"],
                    "field_conflicts": c["field_conflicts"],
                    "old_numbers": c["old_numbers"],
                }
                for i, c in enumerate(applied + proposals)
            ],
            "stats": {
                "pairs_compared": len(edges),
                "auto_merged": sum(1 for c in applied if len(c["entry_ids"]) > 1),
                "proposed": len(proposals),
                "kept_separate": len(doubts),
                "records_in": len(entries) + len(lib_records),
            },
            "doubts": doubts,
        },
        "merge_proposals": [
            {
                "entry_ids": c["entry_ids"],
                "old_numbers": c["old_numbers"],
                "rule": ", ".join(r["rule"] for r in c["rules"]),
                "detail": "; ".join(r["detail"] for r in c["rules"]),
                "confidence": c["confidence"],
                "would_be": {
                    "title": c["merged_record"].get("title"),
                    "authors": [a.get("family", "") for a in c["merged_record"].get("authors", [])],
                    "year": c["merged_record"].get("year"),
                    "doi": c["merged_record"].get("doi"),
                },
            }
            for c in proposals
        ],
        "reconcile": {
            "issues": rec_info["issues"],
            "first_appearance": rec_info["first_appearance"],
            "renumber_plan": [
                {"old": n, "new": old2new[n], "entry_id": eid}
                for n, eid in sorted(old2new.items())
            ] if style["citation_system"] == "numeric" else [],
            "counts": {
                "markers_total": markers_total,
                "markers_resolved": markers_resolved,
                "markers_dangling": markers_dangling,
                "entries_total": len(canon),
                "entries_cited": entries_cited,
                "entries_uncited": entries_uncited,
            },
        },
        "missing_fields": missing_fields,
        "verification": verification,
        "advisories": {
            "claim_candidates": claim_candidates,
            "late_attachment": late_attach,
            "alignment": alignment,
            "alignment_weak": weak_alignment,
        },
        "uncertainty": uncertainty,
        "change_log": change_log,
        "evidence": evidence,
        "qc": qc,
        "artifacts": [
            {"path": str(manuscript_out), "kind": "manuscript",
             "note": "正文编号已按目标规范重排，文献表已替换为目标格式"},
            {"path": str(refs_out), "kind": "reference_list",
             "note": "独立的参考文献表，可直接复制进 Word/LaTeX"},
        ],
    }
    write_json(out_path, result)
    gate_issues = quick_gate(result, res)
    write_text(work_dir / "audit.md", audit_markdown(result))
    if notes:
        for n in notes:
            result["change_log"].append({"action": "note", "detail": n, "at": "step 1"})
    return result, gate_issues


def quick_gate(result, res):
    """轻量内部自检，避免把明显不自洽的结果写出去。"""
    problems = []
    schema = res.schema
    for key in schema["required"]:
        if key not in result:
            problems.append("缺少必需字段 %s" % key)
    if result.get("status") not in schema["status_enum"]:
        problems.append("status 非法: %r" % result.get("status"))
    qc = result.get("qc", {})
    if qc.get("markers_total") != len(result.get("intext_citations", [])):
        problems.append("markers_total 与 intext_citations 数量不一致")
    if qc.get("entries_total") != len(result.get("references", [])):
        problems.append("entries_total 与 references 数量不一致")
    if qc.get("markers_resolved", 0) + qc.get("markers_dangling", 0) != qc.get("markers_total", 0):
        problems.append("resolved+dangling != total")
    if result.get("status") == "ok" and (qc.get("markers_dangling") or qc.get("missing_required_fields")):
        problems.append("status=ok 但仍有悬空引用或必需字段缺失")
    for item in result.get("uncertainty", []):
        if not item.get("reason") or not item.get("needs"):
            problems.append("uncertainty 条目缺少 reason/needs")
            break
    return problems


# --------------------------------------------------------------------------
# 子命令
# --------------------------------------------------------------------------

def dump(obj, path=None):
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    if path:
        write_text(path, text)
        log("wrote %s" % path)
    else:
        print(text)


def cmd_parse(args, res):
    records, info = parse_library(args.input, res, args.format)
    dump({"info": info, "records": records}, args.out)
    return 0 if records else 2


def cmd_dedupe(args, res):
    records, info = parse_library(args.input, res, args.format)
    entries = []
    for i, rec in enumerate(records):
        entries.append({
            "entry_id": "L%02d" % (i + 1),
            "old_numbers": [i + 1],
            "record": rec,
            "line": None,
            "library": None,
            "field_conflicts": [],
        })
    applied, proposals, doubts, edges = dedupe_entries(entries, res, args.merge_proposals)
    canon = build_canon(entries, applied, res)
    dump({
        "info": info,
        "stats": {
            "pairs_compared": len(edges),
            "auto_merged": sum(1 for c in applied if len(c["entry_ids"]) > 1),
            "proposed": len(proposals),
            "kept_separate": len(doubts),
            "records_in": len(entries),
            "records_out": len(canon),
        },
        "clusters": [
            {"entry_ids": c["entry_ids"], "decision": c["decision"],
             "rules": c["rules"], "confidence": c["confidence"],
             "field_conflicts": c["field_conflicts"], "old_numbers": c["old_numbers"]}
            for c in applied + proposals
        ],
        "doubts": doubts,
        "records_out": [{"entry_id": e["entry_id"], "old_numbers": e["old_numbers"],
                         "title": e["record"].get("title"), "doi": e["record"].get("doi")}
                        for e in canon],
    }, args.out)
    return 0


def cmd_style(args, res):
    records, info = parse_library(args.input, res, args.format)
    style, source = res.resolve_style(args.style)
    if style is None:
        log("未知目标规范: %s（可用: %s）" % (args.style, ", ".join(sorted(set(s["id"] for s in res.styles.values())))))
        return 2
    rows = []
    for i, rec in enumerate(records):
        formatted, miss_req, miss_rec = render_reference(rec, style, res, args.access_date)
        rows.append({
            "record_id": rec.get("id"), "title": rec.get("title"),
            "formatted": formatted,
            "missing_required": miss_req, "missing_recommended": miss_rec,
        })
    dump({"style": style["id"], "style_source": source, "count": len(rows), "rows": rows}, args.out)
    return 0


def cmd_reconcile(args, res):
    style, _ = res.resolve_style(args.style)
    text = read_document(args.manuscript)
    list_start, heading, list_entries = split_reference_list(text, res)
    body = text[:list_start] if list_start is not None else text
    citations = extract_citations(body, res)
    entries = []
    for i, item in enumerate(list_entries):
        entries.append({
            "entry_id": "L%02d" % (i + 1),
            "old_numbers": [item["list_number"]] if item.get("list_number") else [],
            "record": item["record"], "raw": item.get("raw", ""),
            "line": item.get("line"), "library": None, "field_conflicts": [],
        })
    if args.library:
        lib_records, _ = parse_library(args.library, res)
        entries, library_only = build_entries(list_entries, lib_records, res)
    by_number, duplicates = resolve_citations(citations, [
        {"entry_id": e["entry_id"], "old_numbers": e["old_numbers"], "record": e["record"]}
        for e in entries
    ], style, res)
    canon = [{"entry_id": e["entry_id"], "old_numbers": e["old_numbers"], "record": e["record"]} for e in entries]
    info = reconcile(citations, canon, style, res, by_number, duplicates)
    order, old2new = plan_renumber(canon, citations, style)
    dump({
        "style": style["id"], "heading": heading,
        "citations": citations, "issues": info["issues"],
        "first_appearance": info["first_appearance"],
        "renumber_plan": [{"old": n, "new": old2new[n]} for n in sorted(old2new)],
    }, args.out)
    return 0


def cmd_check(args, res):
    out = Path(args.out)
    work = Path(args.work) if args.work else (Path("/app/work") if Path("/app/work").exists() else out.parent / "work")
    result, problems = run_check(
        args.case, out, work, res,
        merge_proposals=args.merge_proposals,
        style_name=args.style,
        input_dir=args.input_dir,
        access_date=args.access_date or "",
    )
    log("case_id  : %s" % result["case_id"])
    log("status   : %s" % result["status"])
    log("style    : %s (%s)" % (result["target_style"]["id"], result["target_style"]["source"]))
    qc = result["qc"]
    log("citations: %d total / %d resolved / %d dangling" % (
        qc["markers_total"], qc["markers_resolved"], qc["markers_dangling"]))
    log("entries  : %d total / %d cited / %d uncited" % (
        qc["entries_total"], qc["entries_cited"], qc["entries_uncited"]))
    log("dedupe   : %d auto / %d proposed / %d kept separate" % (
        qc["duplicates_auto_merged"], qc["duplicates_proposed"], qc["kept_separate"]))
    log("missing  : %d required / %d recommended" % (
        qc["missing_required_fields"], qc["missing_recommended_fields"]))
    log("output   : %s" % out)
    for p in result["artifacts"]:
        log("artifact : %s" % p["path"])
    if problems:
        log("self-check: %d problem(s)" % len(problems))
        for p in problems:
            log("  - %s" % p)
        return 1
    log("self-check: pass")
    return 0


def cmd_selftest(args, res):
    examples = Path(args.examples) if args.examples else SCRIPT_DIR.parent / "examples"
    case_path = examples / "case.json"
    if not case_path.exists():
        log("找不到示例: %s" % case_path)
        return 2
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="refx-selftest-"))
    result, problems = run_check(case_path, tmp / "result.json", tmp, res)
    checks = []

    def check(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    qc = result["qc"]
    check("status 为 partial（示例含悬空引用）", result["status"] == "partial", result["status"])
    check("正文标记 7 个", qc["markers_total"] == 7, str(qc["markers_total"]))
    check("悬空标记 1 个", qc["markers_dangling"] == 1, str(qc["markers_dangling"]))
    check("自动合并 1 簇（[1]/[3]/[6]）", qc["duplicates_auto_merged"] == 1, str(qc["duplicates_auto_merged"]))
    check("待确认提议 1 簇（正式版/预印本）", qc["duplicates_proposed"] == 1, str(qc["duplicates_proposed"]))
    check("保留不合并 1 对（同作者同年不同题名）", qc["kept_separate"] == 1, str(qc["kept_separate"]))
    check("去重后条目 6 条", qc["entries_total"] == 6, str(qc["entries_total"]))
    plan = {row["old"]: row["new"] for row in result["reconcile"]["renumber_plan"]}
    check("重排 [2]->1", plan.get(2) == 1, str(plan))
    check("重排 [1]/[3]/[6] 同号", plan.get(1) == plan.get(3) == plan.get(6), str(plan))
    check("编号连续", qc["numbering_continuous"] is True, str(qc["gaps"]))
    refs = result["references"]
    check("GB/T 条目含 [J]", any("[J]" in r["formatted"] for r in refs), "")
    check("GB/T 条目含 DOI", any("DOI: 10.5555/" in r["formatted"] for r in refs), "")
    apa_rows = []
    for rec in [r["record"] for r in refs][:5]:
        formatted, _, _ = render_reference(rec, res.styles["apa7"], res)
        apa_rows.append(formatted)
    check("APA 输出含 https://doi.org/", any("https://doi.org/" in x for x in apa_rows), apa_rows[:1])
    check("APA 输出含 (年).", any(re.search(r"\(\d{4}\)\.", x) for x in apa_rows), apa_rows[:1])
    check("缺项标记不写入正常条目", not any("〔缺" in r["formatted"] for r in refs), "")
    check("文件门禁通过", not problems, "; ".join(problems))
    gate_ok, gate_detail = run_gate_file(tmp / "result.json", res)
    check("gate.py 契约检查通过", gate_ok, gate_detail)

    failed = 0
    for name, ok, detail in checks:
        log(("PASS  " if ok else "FAIL  ") + name + (("  <- " + str(detail)) if (not ok and detail) else ""))
        if not ok:
            failed += 1
    log("")
    log("selftest: %d/%d passed" % (len(checks) - failed, len(checks)))
    return 0 if failed == 0 else 1


def run_gate_file(path, res):
    sys.path.insert(0, str(SCRIPT_DIR))
    try:
        import gate  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, "无法导入 gate.py: %s" % exc
    return gate.check_file(str(path), res)


def build_parser():
    ap = argparse.ArgumentParser(description="参考文献解析/去重/规范映射/正文对账")
    ap.add_argument("--resources", default=None, help="resources 目录（默认脚本同级 ../resources）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("parse", help="解析文献库")
    p.add_argument("--input", required=True)
    p.add_argument("--format", choices=["bib", "ris", "json", "text"], default=None)
    p.add_argument("--out", default=None)

    p = sub.add_parser("dedupe", help="重复检测")
    p.add_argument("--input", required=True)
    p.add_argument("--format", choices=["bib", "ris", "json", "text"], default=None)
    p.add_argument("--merge-proposals", action="store_true", help="接受低置信度合并提议")
    p.add_argument("--out", default=None)

    p = sub.add_parser("style", help="按目标规范渲染")
    p.add_argument("--input", required=True)
    p.add_argument("--format", choices=["bib", "ris", "json", "text"], default=None)
    p.add_argument("--style", default="gbt7714-2015")
    p.add_argument("--access-date", default="")
    p.add_argument("--out", default=None)

    p = sub.add_parser("reconcile", help="正文-列表对账")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--library", default=None)
    p.add_argument("--style", default="gbt7714-2015")
    p.add_argument("--out", default=None)

    p = sub.add_parser("check", help="端到端产出 result.json")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--out", default="/app/output/result.json")
    p.add_argument("--work", default=None)
    p.add_argument("--input-dir", default=None)
    p.add_argument("--style", default=None)
    p.add_argument("--access-date", default="")
    p.add_argument("--merge-proposals", action="store_true")

    p = sub.add_parser("selftest", help="用 examples/ 自检")
    p.add_argument("--examples", default=None)

    return ap


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = build_parser().parse_args(argv)
    res = Resources(args.resources)
    handlers = {
        "parse": cmd_parse,
        "dedupe": cmd_dedupe,
        "style": cmd_style,
        "reconcile": cmd_reconcile,
        "check": cmd_check,
        "selftest": cmd_selftest,
    }
    return handlers[args.cmd](args, res)


if __name__ == "__main__":
    sys.exit(main())
