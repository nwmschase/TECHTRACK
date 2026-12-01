"""Procedure page-topic tags for Guided Diagnostics (v4.20.14, Chase t1785u / t1789u).

The October 2026 campaign used one bundled tag, "reset / calibration / programming procedure", for three
different jobs, and later-loaded manuals were never tagged. This module is the labeling rule going forward:

- split tags: reset, zero-point calibration, programming, pairing, calibration
- plus synchronizing motors / room travel sync
- classify() is evidence-based from the page text (headings and steps, not a lone keyword)
- label_imported_document() is called when a manual is loaded, so new docs get the same tags
- unlabeled_active_docs() flags an active doc that still has no page topics

page_topics live in doc_fixes.tsv and are applied at load by doc_fixes.fix_page_row; search treats the
tag words as page text (search.Library). They are not stored in index.sqlite.
"""
from __future__ import annotations

import os
import re
import sqlite3

from pagefinder import doc_fixes

# The retired bundled tag. A guard test fails if it returns in doc_fixes.tsv or in a new label.
FORBIDDEN_BUNDLED_TAG = "reset / calibration / programming procedure"

# Canonical tags (searchable shop wording; "recal" is what techs typed in test 9).
TAG_RESET = "reset procedure (controller / fault / factory reset)"
TAG_ZERO = "zero point calibration (set zero point / recal)"
TAG_PROG = "programming procedure"
TAG_PAIR = "pairing procedure"
TAG_CAL = "calibration procedure"
TAG_SYNC = "synchronizing motors / room travel sync (recal / resync)"
TAG_ERROR = "error / fault code table (what each code means)"  # already used in the October labels

PROCEDURE_TAGS = (TAG_RESET, TAG_ZERO, TAG_PROG, TAG_PAIR, TAG_CAL, TAG_SYNC)

EVIDENCE_PREFIX = "v4.20.14 procedure-tag split (Chase t1785u/t1789u): "

# --- text tests (headings + steps; a passing mention is not enough) -----------------

_RX_TOC = re.compile(r"table of contents", re.I)
_RX_RESYNC_DEVICES = re.compile(
    r"resync(?:hronize)?(?:s)? (?:the )?(?:system )?devices|resync\s*[—–-]\s*removes", re.I)

_RX_SYNC_HEAD = re.compile(
    r"(?:re-?synchroniz(?:ing|e|ation)?|synchroniz(?:ing|e|ation)?)\s+"
    r"(?:the\s+)?(?:slide(?:-?\s*out)?|room(?: travel)?|motors?|bunk(?: lift)?|"
    r"legs?|stabilizer|jacks?|system)|"
    r"to synchronize the slide motors|"
    r"synchroniz(?:ing|e|ation)? a 2[\s-]*rail",
    re.I)
_RX_SYNC_STEPS = re.compile(
    r"fully (?:extend|raise).{0,80}shut down|keep the switch engaged|"
    r"retract the (?:room|bunk).{0,40}1\s*[-–to]+\s*2|"
    r"synchroniz(?:ing)? bracket|timing cable adjustment|"
    r"repeat steps.{0,60}synchron",
    re.I | re.S)

_RX_ZERO_HEAD = re.compile(
    r"(?:level\s+)?zero[ -]?point calibrat(?:ion|e|ing)?|"
    r"setting zero[ -]?point(?: calibrat(?:ion|e|ing)?)?|"
    r"set(?:ting)? the zero[ -]?point",
    re.I)
_RX_ZERO_STEPS = re.compile(
    r"\b(?:press|hold|button|touchpad|step\s*1|1\.\s)", re.I)
_RX_ZERO_ERROR_ONLY = re.compile(
    r"zero point incorrectly calibrat|zero point not set|set zero point\s*[.|]",
    re.I)

_RX_CAL_PROC = re.compile(
    r"calibration procedure|calibrat(?:e|ing|ion) mode|"
    r"zero current calibrat|to calibrat(?:e|ion)|"
    r"perform(?:ing)? (?:a |the )?calibrat|"
    r"press.{0,50}calibrat|calibrat.{0,40}press",
    re.I | re.S)
_RX_CAL_WEAK = re.compile(
    r"calibration data lost|factory[- ]calibrat|pre-?calibrat|"
    r"calibrated at the factory|e0:\s*calibration failure|error 116",
    re.I)

_RX_PROG_PROC = re.compile(
    r"programm(?:ing)? (?:mode|procedure|the |button)|"
    r"reprogram(?:ming)?(?: the| out| in| stop| limit)?|"
    r"to program\b|enter programming",
    re.I)
_RX_PROG_WEAK = re.compile(
    r"programmable|computer program|control program and calibration data", re.I)

_RX_PAIR_PROC = re.compile(
    r"\bpair(?:ing)?\b (?:mode|procedure|the |a )|"
    r"\bto pair\b|bluetooth pair|put .{0,40}in(?:to)? \bpair",
    re.I)

_RX_RESET_PROC = re.compile(
    r"to reset.{0,160}press|press.{0,80}(?:to reset|reset the)|"
    r"performing a factory reset|factory reset.{0,80}press|"
    r"reset to (?:factory )?defaults|restore(?:s)? (?:factory )?defaults|"
    r"when an error code is present.{0,80}reset",
    re.I | re.S)

_RX_ERROR_TABLE = re.compile(
    r"error code(?:s)?(?: chart| table)?|fault code(?:s)?(?: table)?|"
    r"when an error (?:code |occurs)|blinks? (?:from )?\d|led.{0,30}blink",
    re.I)


def _oneline(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _is_toc(text: str, is_toc: bool = False) -> bool:
    if is_toc:
        return True
    raw = text or ""
    if not _RX_TOC.search(raw):
        return False
    # Lippert TOCs often sit under a short intro and use a control character, not dotted leaders
    # (L9 p.2: "Zero Point Calibration\x08 9"). Require several page-number rows so a procedure
    # page that only mentions the table of contents is not skipped.
    n = len(re.findall(
        r"(?:\.{3,}|[\x08\x07])\s*\d{1,3}\s*$|^.{3,80}\s+\d{1,3}\s*$",
        raw, re.M,
    ))
    return n >= 6


def classify(text: str, *, is_toc: bool = False, is_cover: bool = False) -> dict:
    """Return {tag: reason} for procedure tags this page's text actually teaches. Empty if none."""
    if is_cover or not (text or "").strip():
        return {}
    raw, line = text, _oneline(text)
    if _is_toc(raw, is_toc):
        return {}
    out: dict[str, str] = {}

    # Override-only "you will have to resync" without the procedure itself is not a sync page.
    _only_warning = bool(re.search(r"you will have to re-?sync", line, re.I)) and not _RX_SYNC_HEAD.search(line)
    if _RX_SYNC_HEAD.search(line) and not _RX_RESYNC_DEVICES.search(line) and not _only_warning:
        # Heading + steps, or a short photo/diagram page whose heading is the procedure name
        # (L6 p.8 / p.21 have the title and almost no body text).
        short = len(line) < 800
        has_steps = bool(_RX_SYNC_STEPS.search(raw) or re.search(r"\n\s*1[.)]\s", raw))
        if has_steps or short:
            out[TAG_SYNC] = "page teaches synchronizing motors or room travel"

    # A document/section title is enough (L154 p.1 is the title/purpose page of a zero-point TI
    # and has no "press" yet). Error-chart wording ("zero point incorrectly calibrated") is not a title.
    _zero_title = bool(re.search(
        r"^(?:level\s+)?(?:setting\s+)?(?:the\s+)?zero[ -]?point calibrat|"
        r"^setting zero[ -]?point|"
        r"^set(?:ting)? the zero[ -]?point",
        raw, re.I | re.M,
    ))
    _zero_steps = bool(_RX_ZERO_HEAD.search(line) and _RX_ZERO_STEPS.search(raw) and re.search(
        r"zero[ -]?point.{0,240}(?:press|hold|button|step\s*1)", raw, re.I | re.S
    ))
    if (_zero_title or _zero_steps) and not (_RX_ZERO_ERROR_ONLY.search(line) and not _zero_title):
        out[TAG_ZERO] = "page teaches setting zero point calibration"

    if _RX_CAL_PROC.search(raw) and not (_RX_CAL_WEAK.search(raw) and TAG_ZERO not in out):
        if TAG_ZERO not in out or _RX_CAL_PROC.search(re.sub(_RX_ZERO_HEAD, " ", line)):
            # Zero-point pages already have TAG_ZERO; add general calibration only when a distinct
            # procedure (e.g. zero-current calibration) is also present.
            if TAG_ZERO not in out:
                if not _RX_CAL_WEAK.search(raw) or _RX_CAL_PROC.search(raw):
                    # If the only "calibration" is the weak error wording, skip.
                    weak_only = _RX_CAL_WEAK.search(raw) and not re.search(
                        r"calibration procedure|calibrat(?:e|ing|ion) mode|zero current calibrat|"
                        r"to calibrat(?:e|ion)|perform(?:ing)? (?:a |the )?calibrat",
                        raw, re.I,
                    )
                    if not weak_only:
                        out[TAG_CAL] = "page teaches a calibration procedure"

    if _RX_PROG_PROC.search(raw):
        if not (_RX_PROG_WEAK.search(raw) and not re.search(
            r"programm(?:ing)? (?:mode|procedure)|to program\b|reprogram", raw, re.I
        )):
            out[TAG_PROG] = "page teaches a programming procedure"

    if _RX_PAIR_PROC.search(raw):
        out[TAG_PAIR] = "page teaches a pairing procedure"

    if _RX_RESET_PROC.search(raw):
        out[TAG_RESET] = "page teaches a reset procedure"

    return out


def split_topics(topics: str) -> list[str]:
    return [p.strip() for p in (topics or "").split(";") if p.strip()]


def join_topics(parts) -> str:
    seen, out = set(), []
    for p in parts:
        p = (p or "").strip()
        if not p or p.lower() == FORBIDDEN_BUNDLED_TAG.lower() or p in seen:
            continue
        # Drop leftover bundled tag even if it is a prefix of a longer string's first segment
        if p.startswith(FORBIDDEN_BUNDLED_TAG):
            rest = p[len(FORBIDDEN_BUNDLED_TAG):].lstrip(" ;")
            if rest and rest not in seen:
                seen.add(rest)
                out.append(rest)
            continue
        seen.add(p)
        out.append(p)
    return "; ".join(out)


def merge_topics(existing: str, new_tags: list[str], *, add_error: bool = False, text: str = "") -> str:
    parts = split_topics(existing)
    for t in new_tags:
        if t not in parts:
            parts.append(t)
    if add_error and TAG_ERROR not in parts and _RX_ERROR_TABLE.search(text or ""):
        # Only when we already touched the page and it is clearly an error/fault table.
        parts.append(TAG_ERROR)
    return join_topics(parts)


def evidence_for(tags: dict, extra: str = "") -> str:
    why = ", ".join(tags.values()) if tags else "removed bundled reset/calibration/programming tag (page is not that procedure)"
    ev = EVIDENCE_PREFIX + why + (("; " + extra) if extra else "")
    return ev[:500]


def label_imported_document(app_id, file_path, pages, *, tsv_path=None) -> int:
    """Tag procedure pages of a newly loaded manual and append rows to doc_fixes.tsv.

    pages: iterable of (sheet, text) or dicts with pdf_sheet/page and text.
    Returns the number of pages that received a procedure tag. A doc with no
    procedure pages is still a candidate for unlabeled_active_docs().
    """
    path = tsv_path or doc_fixes.DOC_FIXES
    fname = os.path.basename(file_path or "")
    if not fname or app_id is None:
        return 0
    rows = []
    for item in pages or []:
        if isinstance(item, dict):
            sheet = int(item.get("pdf_sheet") or item.get("sheet") or item.get("page") or 0)
            text = item.get("text") or ""
            is_toc = bool(item.get("is_toc"))
            is_cover = bool(item.get("is_cover"))
        else:
            sheet, text = int(item[0]), item[1] if len(item) > 1 else ""
            is_toc = is_cover = False
        if sheet <= 0:
            continue
        tags = classify(text, is_toc=is_toc, is_cover=is_cover)
        tags = {t: why for t, why in tags.items() if t in PROCEDURE_TAGS}
        if not tags:
            continue
        ev = evidence_for(tags, extra="applied at manual load")
        rows.append((int(str(app_id).lstrip("L")), fname, sheet, "page_topics",
                     merge_topics("", list(tags)), ev))
    if not rows:
        return 0
    _append_tsv_rows(path, rows)
    doc_fixes._CACHE.pop(path, None)
    return len(rows)


def _append_tsv_rows(path, rows):
    with open(path, "a", encoding="utf-8") as fh:
        if fh.tell() == 0 or not _ends_with_newline(path):
            fh.write("\n")
        for app_id, fname, sheet, field, value, ev in rows:
            fh.write(f"{app_id}\t{fname}\t{sheet}\t{field}\t{value}\t{ev}\n")


def _ends_with_newline(path):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                return True
            fh.seek(-1, os.SEEK_END)
            return fh.read(1) == b"\n"
    except OSError:
        return True


def unlabeled_active_docs(index_db, *, tsv_path=None) -> list:
    """Active index docs that have no page_topics on any searchable (non-excluded) page.

    Used by the intake check and its test. Returns a list of
    {doc_id, title, brand, n_pages}.
    """
    path = tsv_path or doc_fixes.DOC_FIXES
    fixes = doc_fixes.load(path)
    con = sqlite3.connect(f"file:{index_db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    out = []
    for d in con.execute(
        "select doc_id, app_id, title, brand, n_pages, file_path, status from docs where status='active'"
    ):
        rec = doc_fixes.fix_for(d["doc_id"], d["file_path"], path)
        pages = (rec or {}).get("pages") or {}
        has = any((pages.get(s) or {}).get("page_topics") for s in pages)
        if not has:
            # also treat a fix record for a different file as unlabeled
            out.append({"doc_id": d["doc_id"], "title": d["title"], "brand": d["brand"],
                        "n_pages": d["n_pages"]})
    con.close()
    return out


def bundled_tag_still_present(tsv_path=None) -> list:
    """Row locations (1-based) in doc_fixes.tsv that still contain the retired bundled tag."""
    path = tsv_path or doc_fixes.DOC_FIXES
    hits = []
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        if line.startswith("#") or not line.strip():
            continue
        if FORBIDDEN_BUNDLED_TAG in line:
            hits.append(n)
    return hits
