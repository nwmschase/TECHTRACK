"""v4.20.15 (Chase t1806u / t1807u, test15 + test16): maker family, in-wall tokens, ranking, re-search wording, wiring /
trouble / R&I labels with a release gate, and the turn log that never reached R2 (test16 turn 5)."""
import ast
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pagefinder import maker_family, page_topics as PT, search as S

INDEX = ROOT / "pagefinder" / "index" / "index.sqlite"
APP_SRC = (ROOT / "rv_techtrack.py").read_text(encoding="utf-8")
PRIMER = (ROOT / "gd_primer.md").read_text(encoding="utf-8")


class TestMakerFamily(unittest.TestCase):
    def setUp(self):
        self.fam = maker_family.load()

    def test_schwintek_doc_answers_to_lippert(self):
        self.assertIn("lippert", maker_family.extra_brands({"brand": "Schwintek", "title": "Schwintek In-Wall handout"}, self.fam))

    def test_lippert_doc_naming_schwintek_answers_to_schwintek(self):
        d = {"brand": "Lippert", "title": "Lippert In-Wall Schwintek Slide-Out Troubleshooting and Service Manual"}
        self.assertIn("schwintek", maker_family.extra_brands(d, self.fam))

    def test_in_wall_line_reaches_schwintek_but_not_slimrack(self):
        self.assertIn("schwintek", maker_family.extra_brands({"brand": "Lippert", "title": "In-Wall Slide-Out Repair Kits"}, self.fam))
        self.assertNotIn("schwintek", maker_family.extra_brands(
            {"brand": "Power Gear", "title": "SlimRack Electric In-Wall Slide"}, self.fam))

    def test_every_family_row_has_evidence(self):
        for line in open(ROOT / "pagefinder" / "maker_family.tsv", encoding="utf-8"):
            if line.startswith("#") or not line.strip():
                continue
            c = line.rstrip("\n").split("\t")
            self.assertEqual(len(c), 5, line)
            self.assertTrue(c[4].strip(), f"no evidence: {line}")

    def test_lippert_family_is_complete(self):
        want = {"schwintek", "power gear", "kwikee", "furrion", "girard", "happijac", "curt", "trans air", "solera",
                "sureshade", "taylor made", "everchill", "greystone", "metallarte"}
        lip = {sub for sub, owners in self.fam["brand"].items() if "lippert" in owners}
        self.assertTrue(want <= lip, want - lip)


class TestFamilyLimits(unittest.TestCase):
    def test_everchill_answers_to_lippert_not_furrion(self):
        fam = maker_family.load()
        got = maker_family.extra_brands({"brand": "Everchill", "title": "Everchill 10.7 cu.ft. 12V Refrigerator"}, fam)
        self.assertIn("lippert", got)
        self.assertNotIn("furrion", got)


class TestInWallTokens(unittest.TestCase):
    def test_in_wall_keeps_its_compound(self):
        # guard: "in" is a stop word, so "in-wall" used to become just "wall" and tie with Full Wall hydraulic manuals
        self.assertIn("inwall", S.mwords("in-wall"))
        self.assertIn("inwall", S.mwords("In Wall slide"))

    def test_slide_out_troubleshooting_does_not_glue_two_words(self):
        w = S.compound_words("Slide-Out Troubleshooting")
        self.assertIn("slideout", w)
        self.assertNotIn("outtroubleshooting", w)
        self.assertNotIn("outthe", S.compound_words("pull out the room"))


class TestPrimerAndToolWording(unittest.TestCase):
    def test_re_search_covers_procedures_and_ri(self):
        self.assertIn("Before saying any procedure (removal, installation or replacement steps included), a diagram, "
                      "a wiring or color chart, or a spec is not in the library", PRIMER)
        self.assertIn("searches by the unit type with no doc_ids", PRIMER)

    def test_search_pages_description_says_a_narrow_miss_is_not_a_library_miss(self):
        src = (ROOT / "gd_tools.py").read_text(encoding="utf-8")
        self.assertIn("a miss inside a few doc_ids is not a library miss", src)

    def test_maker_matches_title_in_primer(self):
        self.assertIn("a Schwintek In-Wall manual may be filed under Lippert", PRIMER)


T_COLOR = ("Wiring Color Code Information\nA.\t Black - Power/Ground\nB.\t\nPurple - Not Used\nC.\t\nRed - Power/Ground\n"
           "D.\t Brown - Hall Effect Power\nE.\t\nGreen - Hall Effect Ground\nF.\t\nBlue - Hall Effect Communications\n"
           "Power Junction\nMotor 1 Harness\nMotor 2 Harness\nController\n")
T_PIN = ("12-Pin Wire Harness Pin Definitions\nPin # Color Function Pin # Color Function\n1 White Chassis Power\n"
         "7 Brown Ground\n2 Black/White Pump Solenoid\n8 Purple Curbside Front Valve\n3 Red Curbside Rear Valve\n"
         "9 Gray Pump Solenoid\n4 Green Streetside Rear Valve\n10 Blue Retract Valve\n")
T_HARN = ("Motors and Harnesses\n1.\t\nCheck for proper connections between the motors and harnesses (Fig. 17).\n2.\t\n"
          "Visually inspect the exposed harnesses to make sure they are not pinched or damaged.\n")
T_BLOCK = ("Motor to Controller Harness\nInterconnect Harness\nController Rev. B\nController Rev. C-1\nMotor 1 Junction\n"
           "Motor 2 Junction\nSwitch Junction\nPower \nJunction\nController Rev. C-2\nController 8 amp\n")
T_TROUBLE = ("Fault Possible Cause Remedial Action\nNo display on the display panel The fuse for the domestic supply is "
             "switched off. Check whether the power is on.\nCompressor is not working The unit is in defrosting mode.\n")
T_RI = ("TI-120 Replacing A Slide-Out Hydraulic Cylinder\nInstructions to replace a hydraulic cylinder on a slide-out.\n"
        "1. Completely retract the room.\n2. Measure the piston rod to the nylon locking nut.\n3. Disconnect the hoses "
        "and remove the jam nuts.\n4. Remove the original hydraulic cylinder from the slide-out system.\n5. Install the "
        "new cylinder and reset the jam nuts.\n")


class TestNewDetectors(unittest.TestCase):
    def test_positive_pages(self):
        self.assertTrue(PT.looks_like_wire_color_code(T_COLOR))
        self.assertTrue(PT.looks_like_pinout(T_PIN))
        self.assertTrue(PT.looks_like_harness_inspection(T_HARN))
        self.assertTrue(PT.looks_like_block_diagram(T_BLOCK))
        self.assertTrue(PT.looks_like_trouble_table(T_TROUBLE))
        self.assertTrue(PT.looks_like_ri_procedure(T_RI))

    def test_classify_gives_the_new_tags(self):
        self.assertIn(PT.TAG_COLOR, PT.classify(T_COLOR))
        self.assertIn(PT.TAG_HARNESS, PT.classify(T_HARN))
        self.assertIn(PT.TAG_BLOCK, PT.classify(T_BLOCK))
        self.assertIn(PT.TAG_TROUBLE, PT.classify(T_TROUBLE))
        self.assertIn(PT.TAG_REM, PT.classify(T_RI))

    def test_negatives(self):
        self.assertFalse(PT.looks_like_harness_inspection(
            "5. Attach and secure the 4” flexible duct to the duct adapter. NOTE: Ensure the duct connections at the "
            "furnace are tight. Loose connections will result in overheating."))
        self.assertFalse(PT.looks_like_trouble_table(
            "IN-WALL TROUBLESHOOTING GUIDE Electronic Manual Override 1. Locate the controller. 2. Press the mode button."))
        self.assertFalse(PT.looks_like_ri_procedure(
            "ATWOOD REFRIGERATOR LIMITED WARRANTY ... reasonable labor charges required to remove and replace the defective "
            "part.\n1. Proof of purchase\n2. Remove\n3. Install"))
        self.assertFalse(PT.looks_like_ri_procedure(
            "Before Operation What's in the Box\n1. Remove the TV\n2. Install the stand\n3. Attach the base\n4. Secure"))
        self.assertFalse(PT.looks_like_ri_procedure("TABLE OF CONTENTS\nInstallation .......... 4\nRemoval ........ 7"))

    def test_v42014_fallback_tags_are_not_switched_off(self):
        # the v4.20.15 tags are added after the v4.20.14 rules, so a v4.20.14 tag never disappears behind a new one
        txt = T_HARN + "\nTo remove the motor: 1. Remove the 4 bolts. 2. Pull the motor. 3. Install the new motor."
        self.assertIn(PT.TAG_HARNESS, PT.classify(txt))
        self.assertTrue(PT.tag_supported(txt, PT.TAG_REM))


@unittest.skipUnless(INDEX.exists(), "no library index")
class TestLiveLabels(unittest.TestCase):
    """The pages from test15 / test16 carry the labels a tech's words need (the full gate runs in
    test_page_topics_2026_12_01.test_live_library_has_no_unreviewed_pages_or_contradicting_labels)."""

    @classmethod
    def setUpClass(cls):
        want = {("L6", 13), ("L6", 8), ("L1362", 6), ("L423", 13), ("L1540", 1), ("L1540", 2), ("L1364", 10),
                ("L88", 4), ("L88", 7), ("L57", 1), ("L1535", 2), ("L6", 15), ("L1432", 1), ("L900", 5)}
        cls.t = {(p["doc_id"], p["sheet"]): PT.split_topics(p["topics"]) for p in PT.iter_searchable_pages(str(INDEX))
                 if (p["doc_id"], p["sheet"]) in want}

    def test_in_wall_color_and_harness_pages(self):
        self.assertIn(PT.TAG_COLOR, self.t[("L6", 13)])
        self.assertIn(PT.TAG_COLOR, self.t[("L423", 13)])
        self.assertIn(PT.TAG_HARNESS, self.t[("L6", 8)])
        self.assertIn(PT.TAG_BLOCK, self.t[("L1362", 6)])

    def test_cylinder_and_rack_ri_pages(self):
        for k in [("L1540", 1), ("L1540", 2), ("L1364", 10), ("L88", 4), ("L88", 7), ("L57", 1)]:
            self.assertIn(PT.TAG_REM, self.t[k], k)

    def test_slide_motor_and_pump_motor_swaps_are_ri(self):
        # the 318-page review: real R&I pages the first rule missed (heading with a trademark sign, a continuation page,
        # "unexpected motor operation" in a warning) and an operation page it must still leave alone
        for k in [("L1535", 2), ("L6", 15), ("L1432", 1)]:
            self.assertIn(PT.TAG_REM, self.t[k], k)
        self.assertNotIn(PT.TAG_REM, self.t[("L900", 5)])

    def test_gate_has_the_new_classes(self):
        src = (ROOT / "pagefinder" / "page_topics.py").read_text(encoding="utf-8")
        body = src.split("def release_gate_failures(", 1)[1]
        self.assertIn("v42015_unlabeled(", body)
        self.assertIn('"title_names_other_maker"', body)


@unittest.skipUnless(INDEX.exists(), "no library index")
class TestTitleMakerGate(unittest.TestCase):
    def test_no_doc_title_names_a_maker_it_is_not_filed_under(self):
        bad = PT.title_maker_failures(str(INDEX))
        self.assertEqual(bad, [], bad[:5])

    def test_l435_bed_tilt_is_schwintek(self):
        lib = S.Library(str(INDEX))
        d = lib.docs.get("L435")
        self.assertIsNotNone(d)
        self.assertEqual(d.get("brand"), "Schwintek")


@unittest.skipUnless(INDEX.exists(), "no library index")
class TestReplays(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import gd_pages
        import gd_tools
        f = gd_pages.LibraryPageFinder(index_dir=str(ROOT / "pagefinder" / "index"))
        cls.tools = gd_tools.LibraryTools.for_finder(f)

    def test_test15_turn1_schwintek_in_wall_finds_the_service_manual(self):
        r = self.tools.find_documents(brand="Schwintek", model="in-wall", unit_type="Slideouts", limit=10)
        self.assertIn("L6", [c["doc_id"] for c in r["documents"]])

    def test_test15_turn5_unit_search_reaches_l6_p13(self):
        r = self.tools.search_pages(words="wiring diagram wire colors motor harness", unit_type="Slideouts",
                                    brand="Schwintek", limit=10)
        self.assertIn(("L6", 13), [(h["doc_id"], int(h["sheet"])) for h in r["hits"]][:5])

    def test_test9_args_still_find_l6(self):
        r = self.tools.find_documents(brand="Lippert", model="Schwintek", unit_type="Slide-outs",
                                      words="C2 controller fault codes", limit=10)
        self.assertEqual(r["documents"][0]["doc_id"], "L6")

    def test_test16_turn3_words_without_doc_ids_find_ti120(self):
        r = self.tools.search_pages(words="hydraulic cylinder removal installation", brand="Lippert",
                                    unit_type="Slideouts", limit=5)
        top = [(h["doc_id"], int(h["sheet"])) for h in r["hits"]][:2]
        self.assertEqual(sorted(top), [("L1540", 1), ("L1540", 2)])

    def test_test16_turn3_narrow_search_says_its_scope(self):
        r = self.tools.search_pages(words="hydraulic cylinder removal installation", doc_ids=["L217"], limit=5)
        self.assertIn("searched 1 of the", r.get("scope", ""))
        self.assertIn("no doc_ids covers them all", r["scope"])


# ---- test16 turn 5: the turn log that never reached R2 --------------------------------------------------------------

def _publisher(put):
    tree = ast.parse(APP_SRC)
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and (
        n.name in ("_gd_publish_turn_log", "_gd_log_text", "_gd_secret_values", "_gd_jsonable")
        or n.name.startswith("_gd_turn_log_")))
        or (isinstance(n, ast.Assign) and any(getattr(t, "id", "").startswith("GD_TURN_LOG_")
                                              or getattr(t, "id", "") == "R2_LAST_PUT_ERROR" for t in n.targets))]

    class St:
        session_state = {"ask_chat_id": 17}
    ns = {"json": json, "time": __import__("time"), "st": St, "os": os, "r2_put_bytes": put}
    exec(compile(ast.Module(body=keep, type_ignores=[]), "x", "exec"), ns)
    ns["GD_TURN_LOG_RETRY_SECONDS"] = (0, 0)
    return ns


class TestTurnLogAlwaysLands(unittest.TestCase):
    def setUp(self):
        os.environ["GD_TURN_LOG_SPOOL"] = os.path.join(tempfile.mkdtemp(), "spool.jsonl")

    def test_tuple_keys_no_longer_drop_the_log(self):
        puts = []
        ns = _publisher(lambda b, k, ct: puts.append((b, k)) or True)
        out = io.StringIO()
        with redirect_stdout(out):
            ns["_gd_publish_turn_log"]({"turn": 5, "drawn": {("L217", 18): True}})
        self.assertEqual(len(puts), 1)
        self.assertEqual(json.loads(puts[0][0])["turn"], 5)
        self.assertIn("turn_log_json", out.getvalue())   # tagged fallback

    def test_r2_retried_then_kept_and_sent_with_the_next_turn(self):
        state = {"fail": 3, "puts": []}

        def put(body, key, ct):
            if state["fail"] > 0:
                state["fail"] -= 1
                return False
            state["puts"].append(key)
            return True
        ns = _publisher(put)
        out = io.StringIO()
        with redirect_stdout(out):
            ns["_gd_publish_turn_log"]({"turn": 5})
        self.assertEqual(state["puts"], [])
        self.assertIn('"where": "turn_log_r2"', out.getvalue())
        self.assertIn("after 3 tries", out.getvalue())
        spooled = ns["_gd_turn_log_spooled"]()
        self.assertEqual(len(spooled), 1)
        k5 = spooled[0]["key"]
        with redirect_stdout(io.StringIO()):
            ns["_gd_publish_turn_log"]({"turn": 6})
        self.assertEqual(state["puts"][0], k5)          # turn 5 lands first, under its own key
        self.assertEqual(len(state["puts"]), 2)
        self.assertEqual(ns["_gd_turn_log_spooled"](), [])

    def test_one_bad_try_is_retried(self):
        state = {"n": 0}

        def put(body, key, ct):
            state["n"] += 1
            return state["n"] > 1
        ns = _publisher(put)
        out = io.StringIO()
        with redirect_stdout(out):
            ns["_gd_publish_turn_log"]({"turn": 5})
        self.assertEqual(state["n"], 2)
        self.assertNotIn("turn_log_r2", out.getvalue())

    def test_no_r2_at_all_is_one_try_and_no_wait(self):
        calls = []

        def put(body, key, ct):
            calls.append(key)
            ns["R2_LAST_PUT_ERROR"][key] = "R2 not set up"
            return False
        ns = _publisher(put)
        ns["GD_TURN_LOG_RETRY_SECONDS"] = (30, 30)   # a wait would hang the test
        out = io.StringIO()
        with redirect_stdout(out):
            ns["_gd_publish_turn_log"]({"turn": 1})
            ns["_gd_publish_turn_log"]({"turn": 2})
        # turn 1: one try; turn 2: one try for the kept log (still down, so the rest wait) and one for its own log
        self.assertEqual(len(calls), 3)
        self.assertIn("after 1 try (R2 not set up)", out.getvalue())
        self.assertEqual(len(ns["_gd_turn_log_spooled"]()), 2)

    def test_r2_put_keeps_the_reason(self):
        body = APP_SRC.split("def r2_put_bytes(", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("R2_LAST_PUT_ERROR[key]", body)
        self.assertNotIn("except Exception:\n        return False", body)

    def test_stop_or_rerun_still_publishes(self):
        body = APP_SRC.split("def _gd_official_reply(", 1)[1].split("\ndef gd_send_key(", 1)[0]
        self.assertIn("except BaseException as e:", body)
        self.assertIn('"turn_interrupted"', body)
        self.assertIn("finally:", body)
        self.assertIn('"turn_interrupted_after_reply"', body)
        # the normal publish is still the one after the findings and the ledger
        self.assertEqual(body.count('_gd_publish_turn_log(result.get("log")'), 1)

    def test_old_silent_json_return_is_gone(self):
        pub = APP_SRC.split("def _gd_publish_turn_log(", 1)[1].split("\ndef ", 1)[0]
        self.assertNotIn('error_record(e, "turn_log_json"))\n        return', pub)


if __name__ == "__main__":
    unittest.main()
