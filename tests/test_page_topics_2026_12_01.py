"""v4.20.14 (Chase t1785u / t1789u): split procedure tags, sync tag, intake hook, bundled tag cannot return."""
import collections
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from pagefinder import doc_fixes, search as pfsearch
from pagefinder.page_topics import (
    FORBIDDEN_BUNDLED_TAG,
    TAG_CAL,
    TAG_PAIR,
    TAG_PROG,
    TAG_RESET,
    TAG_SYNC,
    TAG_ZERO,
    bundled_tag_still_present,
    classify,
    label_imported_document,
    unlabeled_active_docs,
    unreviewed_pages,
    contradicting_labels,
    overbroad_labels,
    release_gate_failures,
    TAG_NONE,
    TAG_ERROR, TAG_PARTS, TAG_REM, TAG_MAINT, TAG_DIAGRAM, TAG_OP, TAG_WIR,
    looks_like_parts_list, looks_like_error_table, looks_like_warranty_checklist,
    looks_like_install_procedure, looks_like_actionable_tip, looks_like_callout_diagram,
    classify,
    TAG_TOC,
)

# Confirmed in the 2026-12-01 label audit (and test 9: L6 p.8 / p.21).
CONFIRMED_SYNC = [
    ("L6", 8), ("L6", 21), ("L423", 6), ("L88", 15), ("L431", 91), ("L431", 92), ("L431", 93),
    ("L17", 14), ("L178", 1), ("L217", 17), ("L428", 21), ("L21", 6), ("L422", 13),
    ("L1323", 23), ("L1324", 9), ("L1361", 5), ("L1362", 8), ("L1447", 5),
    ("L1506", 1), ("L1507", 1), ("L1508", 1), ("L1524", 28), ("L1525", 13),
    ("L1526", 18), ("L1527", 6), ("L1315", 9), ("L1364", 8), ("L1456", 13),
]
CONFIRMED_ZERO = [
    ("L154", 1), ("L983", 13), ("L990", 14), ("L993", 25), ("L994", 15), ("L1015", 15),
    ("L1028", 23), ("L1028", 28), ("L1029", 24), ("L1029", 29), ("L1030", 14), ("L1039", 20),
    ("L1042", 18), ("L1046", 15), ("L1047", 15), ("L1050", 16), ("L1070", 7), ("L1087", 20),
    ("L1150", 15), ("L1155", 18), ("L1158", 20), ("L1159", 18), ("L1163", 21), ("L1167", 19),
    ("L1168", 18), ("L1334", 7),
]


def _topics(doc, sheet):
    aid = int(str(doc).lstrip("L"))
    e = doc_fixes.load().get(aid) or {}
    return ((e.get("pages") or {}).get(sheet) or {}).get("page_topics") or ""


class TestBundledTagGone(unittest.TestCase):
    def test_tsv_and_live_code_do_not_reintroduce_the_bundled_tag(self):
        leftover = bundled_tag_still_present()
        self.assertEqual(leftover, [], f"bundled tag still in doc_fixes.tsv at lines {leftover[:10]}")
        allowed = {
            ROOT / "pagefinder/page_topics.py",  # defines FORBIDDEN_BUNDLED_TAG
            Path(__file__),
        }
        hits = []
        for p in list(ROOT.glob("*.py")) + list((ROOT / "pagefinder").glob("*.py")) + list((ROOT / "scripts").glob("*.py")):
            if p.resolve() in {a.resolve() for a in allowed} or p.name.startswith("test_"):
                continue
            text = p.read_text(encoding="utf-8")
            if FORBIDDEN_BUNDLED_TAG in text:
                # doc_fixes mentions it as retired, in a comment/docstring; that is allowed
                if p.name == "doc_fixes.py" and "retired" in text:
                    continue
                hits.append(p.as_posix())
        self.assertEqual(hits, [])

    def test_page_topics_module_keeps_the_forbidden_constant(self):
        self.assertEqual(FORBIDDEN_BUNDLED_TAG, "reset / calibration / programming procedure")


class TestConfirmedPagesTagged(unittest.TestCase):
    def test_confirmed_sync_pages_carry_the_sync_tag(self):
        miss = [(d, s, _topics(d, s)) for d, s in CONFIRMED_SYNC if TAG_SYNC not in _topics(d, s)]
        self.assertEqual(miss, [])

    def test_confirmed_zero_point_pages_carry_the_zero_tag(self):
        miss = [(d, s, _topics(d, s)) for d, s in CONFIRMED_ZERO if TAG_ZERO not in _topics(d, s)]
        self.assertEqual(miss, [])

    def test_l6_error_reset_is_not_tagged_calibration(self):
        t = _topics("L6", 11)
        self.assertIn(TAG_RESET, t)
        self.assertNotIn(TAG_CAL, t)
        self.assertNotIn(TAG_SYNC, t)
        self.assertNotIn("calibration", t.lower().split("reset procedure")[0] if False else t.replace(TAG_RESET, ""))
        # The reset tag itself may contain no "calibration"; the retired bundle is gone.
        self.assertNotIn("calibration procedure", t)
        self.assertNotIn(FORBIDDEN_BUNDLED_TAG, t)


class TestClassifier(unittest.TestCase):
    def test_sync_heading_and_steps(self):
        text = (
            "Synchronizing the Slide-Out Motors\n"
            "1. Fully extend the room until the motors shut down.\n"
            "2. Retract the room 1-2 inches.\n"
            "3. Repeat steps 1-2 until the room is in time.\n"
        )
        self.assertIn(TAG_SYNC, classify(text))

    def test_photo_page_with_only_the_sync_heading(self):
        text = "Synchronizing the Slide-Out Motors\nFig. 10  Extend until shut down"
        self.assertIn(TAG_SYNC, classify(text))

    def test_override_warning_alone_is_not_sync(self):
        text = (
            "Manual Override\nIf you use the crank, you will have to resync motors after power is restored.\n"
            "1. Remove the cap.\n2. Turn the crank."
        )
        self.assertNotIn(TAG_SYNC, classify(text))

    def test_resync_devices_is_not_motor_sync(self):
        text = "OneControl: Resync devices. Resync - removes and rediscovers system devices.\n1. Press Resync."
        self.assertNotIn(TAG_SYNC, classify(text))

    def test_zero_point_title_page(self):
        text = "SETTING ZERO POINT CALIBRATION USING A ONECONTROL TOUCH PANEL\nPurpose\nThis document outlines the procedure."
        self.assertIn(TAG_ZERO, classify(text))

    def test_error_chart_recalibrate_cell_is_not_calibration(self):
        text = (
            "Error Codes\nCode  What  Remedy\n"
            "E12  Zero point incorrectly calibrated  Recalibrate / set zero point.\n"
            "When an error code is present, press IN to reset the controller."
        )
        tags = classify(text)
        self.assertNotIn(TAG_CAL, tags)
        self.assertNotIn(TAG_ZERO, tags)
        self.assertIn(TAG_RESET, tags)

    def test_repair_the_issue_is_not_pairing(self):
        text = "Troubleshooting\n1. Correct or otherwise repair the issue (see the table below).\n2. Repair or replace as necessary."
        self.assertNotIn(TAG_PAIR, classify(text))

    def test_toc_is_tagged_as_contents_not_as_a_procedure(self):
        text = "TABLE OF CONTENTS\nSynchronizing the Slide-Out Motors ........ 8\nZero Point Calibration ........ 9"
        tags = classify(text, is_toc=True)
        self.assertIn(TAG_TOC, tags)
        self.assertNotIn("synchronizing motors", " ".join(tags))

    def test_lippert_toc_with_intro_is_not_a_procedure(self):
        text = (
            "System\nThe Ground Control LCD is a leveling system.\n"
            "TABLE OF CONTENTS\n"
            "System\x08 2\nSafety\x08 3\nPreparation\x08 4\nOperation\x08 5\n"
            "Auto Level\x08 6\nHoming Jacks\x08 8\nZero Point Calibration\x08 9\n"
            "Troubleshooting\x08 9\nManual Override\x08 9\nTouchpad Error Codes\x08 12\n"
        )
        tags = classify(text)
        self.assertIn(TAG_TOC, tags)
        self.assertNotIn("zero point calibration", " ".join(tags).lower())


class TestSearchRanksProcedurePage(unittest.TestCase):
    def _pages(self, rows):
        out = []
        for doc, sheet, text, topics in rows:
            tf = collections.Counter(pfsearch.tokens(text + ("\n" + topics if topics else "")))
            out.append({"doc_id": doc, "pdf_sheet": sheet, "text": text, "topics": topics,
                        "tf": tf, "len": sum(tf.values())})
        return out

    def test_recal_ranks_sync_page_above_error_reset(self):
        pages = self._pages([
            ("L6", 11, "When an error code is present, the controller needs to be reset. Press the IN button to reset.",
             TAG_RESET + "; error / fault code table (what each code means)"),
            ("L6", 8, "Synchronizing the Slide-Out Motors. Fully extend the room until the motors shut down. Retract 1-2 inches. Repeat.",
             TAG_SYNC),
        ])
        scores = pfsearch.hybrid(None, "recal", pages)
        self.assertGreater(scores.get(("L6", 8), 0), scores.get(("L6", 11), 0))
        self.assertGreater(scores.get(("L6", 8), 0), 0)

    def test_set_zero_point_ranks_zero_page_above_error_chart(self):
        pages = self._pages([
            ("L9", 12, "Error Codes. LCD Message What's Happening? What Should I Do? Set zero point. Recalibrate.",
             "error / fault code table (what each code means)"),
            ("L9", 9, "Zero Point Calibration. The Zero Point is the programmed point the trailer returns to. Press and hold Auto Level.",
             TAG_ZERO),
        ])
        scores = pfsearch.hybrid(None, "set zero point", pages)
        self.assertGreater(scores.get(("L9", 9), 0), scores.get(("L9", 12), 0))


class TestIntakeHook(unittest.TestCase):
    def test_import_one_calls_the_labeler_after_insert(self):
        src = (ROOT / "library_bulk_import.py").read_text(encoding="utf-8")
        insert_at = src.index("INSERT INTO documents")
        hook_at = src.index("label_imported_document(doc_id, key, pages")
        self.assertGreater(hook_at, insert_at)

    def test_label_imported_document_writes_sync_tag_and_marks_empty_pages(self):
        with tempfile.TemporaryDirectory() as d:
            tsv = Path(d) / "doc_fixes.tsv"
            tsv.write_text(
                "# test\n# Columns (TAB): app document id\tfile\tsheet\tfield\tvalue\tevidence\n",
                encoding="utf-8",
            )
            result = label_imported_document(
                9001,
                "folder/new-schwintek.pdf",
                [
                    (1, "Cover page"),
                    (8, "Synchronizing the Slide-Out Motors\n1. Fully extend the room until the motors shut down.\n2. Retract 1-2 inches."),
                ],
                tsv_path=str(tsv),
            )
            self.assertEqual(result["wrote"], 2)
            self.assertEqual(result["unreviewed"], 0)
            text = tsv.read_text(encoding="utf-8")
            self.assertIn(TAG_SYNC, text)
            self.assertIn(TAG_NONE, text)
            self.assertIn("new-schwintek.pdf", text)
            self.assertIn("9001", text)
            again = label_imported_document(9001, "folder/new-schwintek.pdf", [(2, "No procedure here.")], tsv_path=str(tsv))
            self.assertEqual(again["wrote"], 1)
            self.assertEqual(again["unreviewed"], 0)

    def test_unlabeled_active_docs_flags_a_doc_with_no_topics_and_not_a_tagged_one(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "index.sqlite"
            tsv = Path(d) / "doc_fixes.tsv"
            tsv.write_text(
                "# test\n"
                "1\tkeep.pdf\t1\tpage_topics\t"
                + TAG_SYNC
                + "\tv4.20.14 procedure-tag split (Chase t1785u/t1789u): fixture for unlabeled check\n",
                encoding="utf-8",
            )
            con = sqlite3.connect(str(db))
            con.executescript(
                "create table docs (doc_id text, app_id int, title text, brand text, n_pages int, file_path text, status text);"
                "create table pages (doc_id text, pdf_sheet int);"
                "insert into docs values ('L1','1','Tagged manual','Lippert',1,'keep.pdf','active');"
                "insert into docs values ('L2','2','Bare manual','Lippert',1,'bare.pdf','active');"
                "insert into pages values ('L1',1);"
                "insert into pages values ('L2',1);"
            )
            con.commit()
            con.close()
            rows = unlabeled_active_docs(str(db), tsv_path=str(tsv))
            ids = {r["doc_id"] for r in rows}
            self.assertIn("L2", ids)
            self.assertNotIn("L1", ids)



class TestReleaseGate(unittest.TestCase):
    """Fails the release if any active searchable page is unreviewed or a label contradicts its text."""

    @unittest.skipUnless((ROOT / "pagefinder/index/index.sqlite").exists(), "library index not on this box")
    def test_live_library_has_no_unreviewed_pages_or_contradicting_labels(self):
        db = str(ROOT / "pagefinder/index/index.sqlite")
        gate = release_gate_failures(db)
        self.assertEqual(gate["bundled"], [], "retired bundled tag returned")
        self.assertEqual(gate["overbroad"], [], "overbroad procedure tags still in the TSV")
        self.assertEqual(gate["unreviewed"], [], "active searchable pages still have no topics")
        self.assertEqual(gate["contradicting"], [], "controlled tags contradict the page text")
        self.assertEqual(gate["boilerplate_tags"], [], "tags driven only by FCC/legal boilerplate")
        self.assertEqual(gate["false_error_tags"], [], "error-code tag on a warranty form or settings table")
        self.assertEqual(gate["none_on_tips"], [], "no-procedure mark on a short tip with a real fix")
        self.assertEqual(gate["none_on_diagrams"], [], "no-procedure mark on a labeled diagram or callout")
        self.assertEqual(gate["none_on_actions"], [], "no-procedure mark on a page that teaches a real service action")
        self.assertEqual(gate["false_parts_tags"], [], "parts-list tag on a page that is not a parts list")


class TestAccuracyResidualClasses(unittest.TestCase):
    """The five residual wrong classes from the 50-page spot-check must not recur."""

    FCC_ONLY = (
        "GENERAL COMPLIANCE INFORMATION\nFCC Compliance Class B\n"
        "NOTE: This equipment has been tested and found to comply with the limits for a Class B "
        "digital device, pursuant to Part 15 of the FCC Rules. These limits are designed to provide "
        "reasonable protection against harmful interference. This equipment generates radio frequency "
        "energy, and if not installed and used in accordance with the instruction manual, may cause "
        "harmful interference to radio communications."
    )
    FCC_PLUS_INSTALL = FCC_ONLY + (
        "\nINSTALLATION INSTRUCTIONS\nInstalling the WF-8900MBA Series Main Board Assembly\n"
        "Refer to Replacing the Converter Section (MBA) on page 8 for complete removal and installation instructions."
    )
    WARRANTY = (
        "Invision Refrigerator checklist for warranty request "
        "*Incomplete or inaccurate information will delay the warranty processing. "
        "Photos and videos of the product issues are required when submitting a warranty request. "
        "Seeing error codes Yes/No CODES DISPLAYED: _______ Refrigerator powers on, is temperature correct?"
    )
    TEMP_SETTINGS = (
        "Functions Press and hold on \"Power\" button for 5s to activate the control panel. "
        "1. Functions 1.1 Temp. Setting Fridge temp. control: Cooling-High: 2°C~4°C (35.6°F~39°F) "
        "Cooling-Mid: 5°C~7°C Cooling-Low: 7°C~10°C Freezer temp. control: Freezing-High: -20°C~-16°C"
    )
    TIP = (
        "Listen for noisy motors or squealing belts #9 Top 10 Actions Must Do's to Get the Most from Your Bus AC"
    )
    CALLOUT = (
        "SCHWINTEK IN-WALL SLIDE-OUT UPPER COLUMN ASSEMBLY "
        "Gear Rack Motor Shoe V-Roller Gibs Spur Gear Upper Bearing Block Coupler Torque Shaft Column 1 2"
    )
    FALSE_PARTS = (
        "See kit 10234 and screw 55678 on the bracket 99001. The gasket 44556 sits under the cover. "
        "Call the shop at 800-555-1212 if the rotor will not spin."
    )
    REAL_PARTS = (
        "APPENDIX C – Spare Parts (all models)\n"
        "Item  Ref.  Part no.  Component\n"
        "1  NYA  Flue Duct Assembly\n"
        "4  77000-90100  Exhaust Pressure Switch\n"
        "5  77000-00208  Flue Fan Assembly\n"
        "Callout Part # Description\n"
    )
    ERROR_TABLE = (
        "Error Codes\nLCD Message  What's Happening?  What Should I Do?\n"
        "Error 12  Low voltage  Check battery\nError 13  Sensor fault  Replace sensor\n"
        "Error 14  Overcurrent  Inspect wiring"
    )
    DIRT = (
        "When an error code is present, the controller needs to be reset. "
        "Use compressed air or a dry brush to remove any dirt or debris from the rack."
    )

    def test_fcc_boilerplate_alone_is_not_installation(self):
        self.assertFalse(looks_like_install_procedure(self.FCC_ONLY))
        self.assertNotIn(TAG_REM, classify(self.FCC_ONLY))

    def test_fcc_page_with_real_install_section_keeps_install_tag(self):
        self.assertTrue(looks_like_install_procedure(self.FCC_PLUS_INSTALL))
        self.assertIn(TAG_REM, classify(self.FCC_PLUS_INSTALL))

    def test_warranty_checklist_is_not_an_error_table(self):
        self.assertTrue(looks_like_warranty_checklist(self.WARRANTY))
        self.assertFalse(looks_like_error_table(self.WARRANTY))
        self.assertNotIn(TAG_ERROR, classify(self.WARRANTY))

    def test_temperature_settings_are_operation_not_error_codes(self):
        self.assertNotIn(TAG_ERROR, classify(self.TEMP_SETTINGS))
        self.assertIn(TAG_OP, classify(self.TEMP_SETTINGS))

    def test_short_noisy_motor_tip_is_maintenance_not_none(self):
        self.assertTrue(looks_like_actionable_tip(self.TIP))
        tags = classify(self.TIP)
        self.assertIn(TAG_MAINT, tags)
        self.assertNotIn(TAG_NONE, tags)

    def test_column_callout_diagram_is_diagram_not_none(self):
        self.assertTrue(looks_like_callout_diagram(self.CALLOUT))
        tags = classify(self.CALLOUT)
        self.assertIn(TAG_DIAGRAM, tags)
        self.assertNotIn(TAG_NONE, tags)

    def test_four_skus_and_the_word_screw_are_not_a_parts_list(self):
        self.assertFalse(looks_like_parts_list(self.FALSE_PARTS))
        self.assertNotIn(TAG_PARTS, classify(self.FALSE_PARTS))

    def test_real_spare_parts_table_is_a_parts_list(self):
        self.assertTrue(looks_like_parts_list(self.REAL_PARTS))
        self.assertIn(TAG_PARTS, classify(self.REAL_PARTS))

    def test_real_error_code_table_still_tagged(self):
        self.assertTrue(looks_like_error_table(self.ERROR_TABLE))
        self.assertIn(TAG_ERROR, classify(self.ERROR_TABLE))

    def test_to_remove_any_dirt_is_not_an_install_procedure(self):
        self.assertFalse(looks_like_install_procedure(self.DIRT))
        self.assertNotIn(TAG_REM, classify(self.DIRT))


    def test_tensioning_and_french_wiring_are_not_none(self):
        tension = (
            "PLUG & PLAY Slider Tensioning TENSIONING NUTS. It is not necessary to remove rails to adjust tension. "
            "These tensioning nuts can be tightened. Tighten these nuts in small increments until you just begin to hear a change in the motor pitch."
        )
        wiring = "Diagramme de câblage Vue de côté DC + - + Batterie Positive (DC) Négative (DC) Fusible de batterie Terre Onduleur 700 W"
        test = "Test the control by extending the jacks and releasing the park brake. The alarm should sound and the jacks should automatically retract."
        self.assertNotIn(TAG_NONE, classify(tension))
        self.assertIn(TAG_WIR, classify(wiring))
        self.assertNotIn(TAG_NONE, classify(test))


if __name__ == "__main__":
    unittest.main()
