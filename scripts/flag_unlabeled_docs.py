#!/usr/bin/env python3
"""Release gate: fail if any active searchable page is unreviewed or a label contradicts its text.

    python scripts/flag_unlabeled_docs.py [index.sqlite]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pagefinder.page_topics import ranking_defects, release_gate_failures, unlabeled_active_docs
from pagefinder.search import DB


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", nargs="?", default=DB, help="path to index.sqlite")
    args = p.parse_args(argv)
    gate = release_gate_failures(args.index)
    n_u, n_c, n_o, n_b = (len(gate["unreviewed"]), len(gate["contradicting"]),
                           len(gate["overbroad"]), len(gate["bundled"]))
    print(f"unreviewed pages: {n_u}")
    print(f"contradicting labels: {n_c}")
    print(f"overbroad / bundled tags: {n_o}")
    print(f"bundled-tag line hits: {n_b}")
    n_docs = len(unlabeled_active_docs(args.index))
    print(f"active docs with no searchable topics: {n_docs}")
    rank = ranking_defects(args.index)
    print(f"ranking leftovers (body text, not a release failure): {len(rank)}")
    if n_u or n_c or n_o or n_b:
        for row in gate["unreviewed"][:10]:
            print(f"  unreviewed {row['doc_id']} p.{row['sheet']} {row.get('title','')[:60]}")
        for row in gate["contradicting"][:10]:
            print(f"  contradict {row['doc_id']} p.{row['sheet']} {row.get('bad_tags')}")
        for row in gate["overbroad"][:10]:
            print(f"  overbroad line {row.get('line')} {row.get('why')} {row.get('topics','')[:80]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
