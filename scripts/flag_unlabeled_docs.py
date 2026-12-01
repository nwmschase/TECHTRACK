#!/usr/bin/env python3
"""List active library docs that still have no page_topics (v4.20.14 intake check).

Does not write the index. Run by hand after a library load:

    python scripts/flag_unlabeled_docs.py [index.sqlite]

Also fails (exit 1) if the retired bundled Phase B tag is still in doc_fixes.tsv.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pagefinder.page_topics import bundled_tag_still_present, unlabeled_active_docs
from pagefinder.search import DB


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", nargs="?", default=DB, help="path to index.sqlite")
    args = p.parse_args(argv)
    leftover = bundled_tag_still_present()
    if leftover:
        print(f"FORBIDDEN bundled tag still in doc_fixes.tsv at lines: {leftover[:20]}")
        return 1
    rows = unlabeled_active_docs(args.index)
    print(f"{len(rows)} active doc(s) with no page topics")
    for r in rows[:50]:
        print(f"  {r['doc_id']}\t{r.get('brand') or ''}\t{r['title']}")
    if len(rows) > 50:
        print(f"  ... and {len(rows) - 50} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
