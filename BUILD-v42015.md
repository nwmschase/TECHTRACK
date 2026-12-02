# BUILD v4.20.15: maker family, in-wall ranking, re-search wording, full-library labels, turn log (unpushed)

Branch `v42015-maker-family` off 22d47f2 (v4.20.14). **Not pushed.** No paid xAI calls were made. Approval: Chase t1806u
("yep do it and double check every page in the library for the need to label for he same reasons") and t1807u (test16).
Remote `main` is already `22d47f2` (v4.20.14, pushed earlier on 2026-12-01). Only this v4.20.15 branch is unpushed.
Push only on Chase's word: `git push https://github.com/nwmschase/TECHTRACK.git v42015-maker-family:main` (fast-forward only).

## Why (test15 and test16)
- **test15 (Schwintek In-Wall, code 8):** Grok searched with maker "Schwintek". The maker was a hard filter on the brand
  field, and the In-Wall service manual L6 is filed under Lippert, so only L1362 (handout) and L1430 came back. Its
  wire color page L6 p.13 was never seen, so Grok went to the web for the colors. When it looked for a diagram it searched
  the same 2 docs again.
- **test16 (through-frame hydraulic creep):** Grok said the library has no removal/install steps. That is false: Lippert
  TI-120 (L1540 p.1-2, 18-step cylinder replacement) and L1364 p.10 ("Cylinder Replacement") are both there. Grok only
  searched inside L217, which does not cover a cylinder swap.

## The six fixes (t1806u) plus the test16 add-ons (t1807u)
1. **Maker match reads the title too** (`gd_tools._brand_how`): a maker counts when it is the brand field, an
   also_brand, a family member, the product line, or a whole word in the title / product line / alt titles (not the app keyword lists, which are loose: L413 Valid lists "Lippert").
   Across unit types (the "no doc for this unit" widening) only the maker's own brand-field docs are listed.
2. **Maker family** (`pagefinder/maker_family.tsv` + `.py`, reviewed data with a source on every row): Schwintek,
   Power Gear, Kwikee, Furrion, Girard, HappiJac, Curt, Trans-Air, Solera, SureShade, Taylor Made, Everchill, Greystone,
   Metallarte -> Lippert; product lines In-Wall -> Schwintek (unless SlimRack), SlimRack -> Power Gear, Level Best -> Kwikee;
   Airxcel, Norco, Dometic families. Linked both ways (a Lippert doc whose title names Schwintek answers to Schwintek).
   Everchill / Greystone answer to Lippert only, not Furrion (a Furrion fridge search must not list Everchill first;
   brand-lock test F27 kept).
3. **Ranking** (`pagefinder/search.compound_words`, find_documents sort): "in-wall" stays one word (`inwall`) so it no
   longer ties with "Full Wall". Order: model tag, a real product line the tech named (a product_line field that only
   repeats the maker or the unit type, e.g. "Girard", "Power Gear", "Leveling", does not count), title words, service /
   diagnostic manuals, then relevance (words, or the model text when no words).
4. **Re-search wording, widened for test16** (`gd_primer.md`, `search_pages` description): before saying any procedure
   (removal, installation or replacement steps included), diagram, wiring or color chart, or spec is not in the library,
   or going to the web, Grok searches by unit type with no doc_ids. A narrowed `search_pages` now returns a `scope` line
   ("searched 1 of the 443 Slideouts documents ... the others were not searched").
5. **Full-library label pass** (every searchable page, separate pass per defect class, text read by detectors in
   `pagefinder/page_topics.py`, TOC/cover pages skipped). New tags: wire color code, harness / connector inspection, block
   diagram / harness layout. Plus missing wiring-drawing, pinout, troubleshooting-table and **R&I (test16 add-on)** tags.
6. **Release gate** (`release_gate_failures`): new classes `unlabeled_wire_colors`, `unlabeled_pinouts`,
   `unlabeled_wiring_drawings`, `unlabeled_harness_checks`, `unlabeled_block_diagrams`, `unlabeled_trouble_tables`,
   `unlabeled_ri_steps`, and `title_names_other_maker`. All are 0.
7. **Turn-5 log bug (test16 add-on)**, see below.

## Label pass counts (pagefinder/doc_fixes.tsv, vs the pre-pass copy)
| Class | Added |
|---|---|
| Harness / connector inspection | 576 |
| R&I (removal / replacement / installation steps) | 1,019 |
| Wire color code | 178 |
| Troubleshooting table / flowchart | 162 |
| Wiring drawing | 92 |
| Block diagram / harness layout | 66 |
| Pinout | 43 |
| "No procedure" (NONE) removed because a real tag now applies | 143 |

**2,023 pages in 965 manuals changed** (counts vs 22d47f2). 2,470 TOC/cover pages skipped. Order of work: one pass per class; contradiction
strip found 25 on the first try (new tags switching off v4.20.14 fallback tags) -> fixed in code (new detectors run after the
v4.20.14 logic) -> strip 0 on every later run. 17 R&I tags from a loose first rule were reverted; a recheck after the
spot-check tightening dropped 35 tags (17 R&I, 10 trouble, 8 harness) the tighter rules no longer support. A final pass
for each class adds 0.

- **387 "no procedure" pages with wiring words:** 89 now carry a real tag; 298 stay NONE (passing mentions only).
- **318 R&I pages missing the tag (test16 add-on):** 152 tagged, 144 rejected after reading, 22 no longer searchable
  (duplicates / excluded). **Slideouts (36 searchable of 38): 24 tagged, 12 rejected** (manual override, programming,
  fault-mode, bunk-lift safety, OEM rail leveling and Euroloft bed-frame pages). Pages fixed on review: L1535 p.2 (pump
  motor swap), L6 p.15-16 (In-Wall motor swap continuation), L1432 p.1 (TI-162 In-Wall motor replacement).

## Spot-checks
- 100 changed pages (seed 2026120115): about 73 right, 21 partly right, 6 wrong (~94% usable). Wrong ones: wiring
  drawing on a flowchart (L366 p8) and a tools page (L893 p3), harness on a links page (L16 p1); the class rules were then
  tightened (troubleshooting-chart pointers, gas-connection pages, bare "Installation" headings on safety pages).
- 30 of the 199 R&I tags from the final R&I rule (seed 2026120116): 26 right, 4 partial (exhaust warning page, deck
  retracting, fuel pressure test, owner's manual step page). Lists in `gd-test15-2026-12-01/work/labelpass/`.

## Replays (the tools Grok calls, no xAI)
| Search | Before | After |
|---|---|---|
| test15 turn1 Schwintek / in-wall / Slideouts | 2 docs (L1362, L1430); L6 absent | 30 docs; L6 #3 (L21, L88, L6, L422 ...) |
| test15 turn5 wiring words, unit type + Schwintek | L6 never reached | **L6 p.13 #1** (L423 p.13 #4) |
| test15 turn5 same 2 doc_ids | no hint | `scope`: searched 2 of 3606 |
| test9 call1 Lippert / Schwintek / C2 fault codes | L6 #1 | L6 #1 |
| Lippert / in-wall | Full Wall hydraulic #1-2 | In-Wall manuals #1-10 |
| test16 turn3 "hydraulic cylinder removal installation" inside L217 | silent miss | `scope`: searched 1 of the 443 Slideouts documents |
| test16 turn3 same words, Lippert + Slideouts, no doc_ids | (not run by Grok) | **L1540 p.1, p.2 #1-2 (TI-120)** |

## test16 turn 5 never reached R2 gd-turn-logs
Turn 6's log shows turns=6 and pages turn 5 opened, so turn 5's run_turn finished; its log was lost after. From the code,
three paths could lose a log without a trace: (a) `r2_put_bytes` swallowed the error with no reason, no retry, and the
fallback line went to stdout only; (b) a `json.dumps` failure returned with no GD_TURN line and no R2 copy; (c) a
Streamlit stop/rerun (BaseException) between reply and publish skipped the publish. **All three fixed:** 3 tries with
backoff, failure reason kept (`R2_LAST_PUT_ERROR`), failed logs spooled to disk and sent first on the next turn
(`GD_TURN_LOG_LATE`), a plain-made copy with a `turn_log_json` fallback tag on a json error, and a `turn_interrupted` /
`turn_interrupted_after_reply` log on stop/rerun. Which path hit turn 5 can only be confirmed from the Manage app logs for
2:33-2:36 PM PT (look for GD_TURN, GD_FALLBACK where=turn_log_r2, or GD_ERROR turn_log_json). Cost: up to ~2 s extra at
the end of a turn while R2 is failing.

## Tests
`tests/test_gd_v42015_2026_12_01.py` (32 tests): family, in-wall tokens, wording, detectors, live labels, title gate,
replays (incl. test16 turn3 -> L1540 p.1/p.2), turn-log paths. Older tests updated for the version bump only. Shipped
index re-applied with `apply_fixes_in_place` (21 doc rows: also_brands, L435 brand Schwintek, 3 titles). Full suite
result: see the commit message.
