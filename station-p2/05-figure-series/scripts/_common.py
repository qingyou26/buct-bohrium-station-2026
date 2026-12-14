#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Shared, stdlib-only helpers for the G01 figure-series skill.

No network, no third-party packages. Every helper is deterministic: the same
bytes in produce the same bytes out, which is what makes the "style lock"
hash and the prompt manifest comparable across runs and across figures.
"""

import contextlib
import hashlib
import json
import os
import shutil
import tempfile
import uuid
from pathlib import Path


def load_json(path, default=None):
    """Read a JSON file as UTF-8 (a BOM is tolerated for *input* files).

    Returns default when the file is missing or cannot be parsed; callers decide
    whether that is fatal. Outputs are always written without a BOM.
    """
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
        return json.loads(text)
    except Exception:
        return default


def write_utf8(path, text):
    """Write LF-terminated UTF-8 text, independent of the host OS newline."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return p


def dump_json(path, obj):
    return write_utf8(path, json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n")


def canonical_json(obj):
    """Stable JSON for hashing: sorted keys, no insignificant whitespace."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(obj):
    return sha256_text(canonical_json(obj))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_text(value):
    """Collapse whitespace so SVG line breaks do not break label matching."""
    return " ".join(str(value or "").split())


def relpath(path, start):
    """Best-effort relative path for reports; never raises."""
    try:
        return str(Path(path).resolve().relative_to(Path(start).resolve()))
    except Exception:
        try:
            return str(Path(path).name)
        except Exception:
            return str(path)


def text_or_value(item, key="text"):
    """Labels / object entries may be plain strings or small dicts."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        if key and key in item:
            return str(item.get(key) or "")
        if "label" in item:
            return str(item.get("label") or "")
        if "name" in item:
            return str(item.get("name") or "")
    return "" if item is None else str(item)


def make_temp_dir(prefix="g01-"):
    """Create a scratch dir without restrictive ACLs.

    tempfile.mkdtemp() asks for mode 0o700; on some Windows sandboxes that makes
    the new directory unwritable for child processes. A plain makedirs with a
    random name avoids the problem while staying stdlib-only and unguessable.
    The base can be pinned with G01_TMP_DIR.
    """
    bases = [os.environ.get("G01_TMP_DIR"), tempfile.gettempdir(), os.getcwd()]
    last_error = None
    for base in bases:
        if not base:
            continue
        candidate = Path(base) / ("%s%s" % (prefix, uuid.uuid4().hex[:12]))
        try:
            candidate.mkdir(parents=True, exist_ok=False)
            return candidate
        except Exception as exc:
            last_error = exc
            continue
    raise RuntimeError("cannot create temp dir: %s" % last_error)


@contextlib.contextmanager
def temp_dir(prefix="g01-"):
    path = make_temp_dir(prefix)
    try:
        yield str(path)
    finally:
        shutil.rmtree(path, ignore_errors=True)
