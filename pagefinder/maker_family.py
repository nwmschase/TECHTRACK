"""Maker families (v4.20.15, Chase t1806u, test15): the parent company and the brand on the product reach the same manuals.

test15: the tech typed "Schwintek"; the In-Wall service manual L6 is filed under maker Lippert, so the maker filter hid it.
The reviewed list lives in pagefinder/maker_family.tsv (with its evidence). This module only reads it:
  extra_brands(doc)   -> maker names (lowercase phrases) a doc also answers to, from its own brand, title, product line
                         and alt titles; search.Library adds them to the doc's also_brands at load, so a manual imported
                         later gets them too (no per-doc rows to forget).
  title_makers(doc, names) -> library maker names its title / product line / alt titles name (the release-gate check).
"""
from __future__ import annotations

import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
FAMILY_TSV = os.environ.get("TT_MAKER_FAMILY", os.path.join(HERE, "maker_family.tsv"))
_CACHE = {}


def phrase(text):
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def load(path=None):
    path = path or FAMILY_TSV
    if path in _CACHE:
        return _CACHE[path]
    fam = {"brand": {}, "line": [], "no_title_match": set()}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip() or line.startswith("#"):
                continue
            c = (line.rstrip("\n").split("\t") + [""] * 5)[:5]
            kind, name, maker, unless = c[0].strip(), phrase(c[1]), phrase(c[2]), phrase(c[3])
            if kind == "brand" and name and maker:
                fam["brand"].setdefault(name, set()).add(maker)
            elif kind == "line" and name and maker:
                fam["line"].append((name, maker, unless))
            elif kind == "no_title_match" and name:
                fam["no_title_match"].add(name)
            else:
                raise ValueError(f"maker_family.tsv: bad row {line.strip()!r}")
    _CACHE[path] = fam
    return fam


def doc_name_text(doc):
    """The doc's own naming text: title, product line and alt titles (as one lowercase phrase, space padded)."""
    alts = doc.get("alt_titles") or ""
    try:
        alts = " ".join(json.loads(alts)) if alts else ""
    except (TypeError, ValueError):
        alts = str(alts)
    return " " + phrase(" ".join([doc.get("title") or "", doc.get("product_line") or "", alts])) + " "


def names_in(text_padded, name):
    return bool(name) and f" {name} " in text_padded


def owners(name, fam=None):
    """All makers above `name` (Schwintek -> Lippert)."""
    fam = fam or load()
    out, todo = set(), [name]
    while todo:
        n = todo.pop()
        for m in fam["brand"].get(n, ()):
            if m not in out:
                out.add(m)
                todo.append(m)
    return out


def extra_brands(doc, fam=None):
    """Maker phrases this doc also answers to (never its own brand)."""
    fam = fam or load()
    own = phrase(doc.get("brand"))
    txt = doc_name_text(doc)
    out = set(owners(own, fam)) if own else set()
    for sub in fam["brand"]:
        if sub != own and sub not in fam["no_title_match"] and names_in(txt, sub):
            out.add(sub)
            out |= owners(sub, fam)
    for line, maker, unless in fam["line"]:
        if names_in(txt, line) and not (unless and names_in(txt, unless)) and maker != own:
            out.add(maker)
            out |= owners(maker, fam)
    out.discard(own)
    out.discard("")
    return out


def title_makers(doc, maker_names, fam=None):
    """Library maker names (phrases, >= 4 letters) that the doc's own title / product line / alt titles name."""
    fam = fam or load()
    txt = doc_name_text(doc)
    return {n for n in maker_names if len(n.replace(" ", "")) >= 4 and n not in fam["no_title_match"] and names_in(txt, n)}


def title_maker_failures(docs):
    """Release gate (v4.20.15): docs whose own title / product line / alt titles name a library maker that is neither the
    doc's brand nor one of its also_brands (doc_fixes also_brand + this family list). docs: search.Library docs
    (also_brands_l already filled). Returns [{doc_id, brand, names, title}]."""
    docs = list(docs)
    fam = load()
    makers = {phrase(d.get("brand")) for d in docs if d.get("brand")}
    out = []
    for d in docs:
        own = {phrase(d.get("brand"))} | {phrase(x) for x in (d.get("also_brands_l") or ())}
        miss = title_makers(d, makers, fam) - own
        if miss:
            out.append({"doc_id": d.get("doc_id"), "brand": d.get("brand") or "", "names": sorted(miss),
                        "title": d.get("title") or ""})
    return out
