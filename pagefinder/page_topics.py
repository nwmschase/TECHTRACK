"""Page-topic tags for Guided Diagnostics (v4.20.14, Chase t1785u / t1789u / t1797u / t1798u).

Every searchable page of an active manual must have a reviewed topic string. New manuals are
labeled at load. A page with no service procedure is marked explicitly so "unreviewed" and
"nothing here" stay distinct. The retired bundled Phase B tag cannot return.

classify() is evidence-based from the page text (headings and steps, not a lone keyword).
label_imported_document() writes a topic for every page of a newly loaded manual.
unreviewed_pages() / contradicting_labels() / overbroad_labels() are the release-gate checks.
"""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile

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
TAG_TEST = "test with expected readings (volts / ohms / amps)"
TAG_SPEC = "specifications / rating table"
TAG_OVR = "manual override (manual retract / extend without power)"
TAG_WIR = "wiring diagram"
TAG_PIN = "pinout (connector pin / terminal assignments)"
TAG_TROUBLE = "troubleshooting table (what is happening / why / what should be done)"
TAG_REM = "removal / replacement / installation steps"
TAG_SEQ = "sequence of operation"
TAG_PARTS = "parts list / exploded parts view"
TAG_MAINT = "maintenance"
TAG_JUMP = "jumper / bypass test (jump the terminals or component with a jumper wire)"
TAG_SAFETY = "safety"
TAG_INTRO = "introduction"
TAG_TOC = "table of contents"
TAG_COVER = "cover / title page"
TAG_OP = "operation / how to use"
TAG_DIAGRAM = "diagram / drawing / illustration / picture / pic / image / figure: drawing / illustration"
TAG_NONE = "no procedure (reviewed: no service procedure on this page)"
# v4.20.15 (Chase t1806u, test15): the wiring family, split so a tech's "wire colors" / "harness check" / "block
# diagram" finds the page. Wording carries the shop search words (wiring, harness, connector, colors).
TAG_COLOR = "wire color code (what each wire color is for)"
TAG_HARNESS = "harness / connector inspection (check connections, pinched or damaged wires)"
TAG_BLOCK = "block diagram / harness layout / wiring layout (how the parts connect)"

PROCEDURE_TAGS = (TAG_RESET, TAG_ZERO, TAG_PROG, TAG_PAIR, TAG_CAL, TAG_SYNC)
CONTENT_TAGS = (
    TAG_ERROR, TAG_TEST, TAG_SPEC, TAG_OVR, TAG_WIR, TAG_PIN, TAG_TROUBLE, TAG_REM,
    TAG_SEQ, TAG_PARTS, TAG_MAINT, TAG_JUMP, TAG_SAFETY, TAG_INTRO, TAG_TOC, TAG_COVER,
    TAG_OP, TAG_DIAGRAM, TAG_COLOR, TAG_HARNESS, TAG_BLOCK,
)
CANONICAL_TAGS = PROCEDURE_TAGS + CONTENT_TAGS + (TAG_NONE,)
# Tags we add or remove from the text. Photo tags and hand-written component names are left alone.
CONTROLLED_TAGS = frozenset(PROCEDURE_TAGS + CONTENT_TAGS)

EVIDENCE_PREFIX = "v4.20.15 full-library labels (Chase t1806u): "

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
    r"to reset the (?:controller|system|unit|error)|"
    r"press.{0,80}(?:to reset the|reset the controller)|"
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
        r"(?:\.{3,}|[\x08\x07])\s*\d{1,3}\s*$",
        raw, re.M,
    ))
    return n >= 6




# Residual accuracy classes (Chase t1797u 90% usable was not enough to ship).


def _without_boilerplate(text: str) -> str:
    """Strip FCC / agency-listing / 'if not installed and used' legal boilerplate."""
    raw = text or ""
    patterns = (
        r"this (?:equipment|device) has been tested and found to comply.{0,240}?(?:fcc rules|harmful interference)",
        r"pursuant to part\s*15 of the fcc rules",
        r"this device complies with (?:part\s*15|fcc).{0,160}",
        r"if not installed and used(?: in accordance with.{0,80})?",
        r"fcc(?:\s+compliance)?(?:\s+class\s+[ab])?",
        r"\b(?:ul|c-?ul|csa)[- ]?listed\b",
        r"general compliance information|agency listings?",
    )
    out = raw
    for pat in patterns:
        out = re.sub(pat, " ", out, flags=re.I | re.S)
    return out


def looks_like_warranty_checklist(text: str) -> bool:
    line = _oneline(text)
    return bool(re.search(
        r"checklist for warranty|warranty (?:request|claim|checklist|form)|"
        r"incomplete or inaccurate information will delay|"
        r"photos and videos of the product issues are required|"
        r"seeing error codes|codes displayed\s*:|"
        r"once completed.{0,40}e-?mail to",
        line, re.I,
    ))


def looks_like_error_table(text: str) -> bool:
    """A real error/fault/blink code table, not a form field or settings page."""
    if looks_like_warranty_checklist(text):
        return False
    raw = text or ""
    line = _oneline(raw)
    if re.search(
        r"temp(?:erature)?\.?\s*setting|(?:fridge|freezer) temp(?:erature)?(?:\s+control)?|"
        r"cooling[- ]high|picture (?:setting|mode|menu)",
        line, re.I,
    ) and not re.search(r"\b(?:error|fault|blink) codes? (?:table|chart|list)\b", line, re.I):
        return False
    if re.search(r"^(?:error|fault|blink) codes?(?:\s+(?:table|chart|list))?\b", raw, re.I | re.M):
        return True
    if re.search(
        r"\b(?:error|fault|blink) codes? (?:table|chart|list)\b|"
        r"error / fault code table|"
        r"lcd message.{0,60}what'?s happening",
        line, re.I,
    ):
        return True
    if len(re.findall(r"\b(?:E|F|Err(?:or)?|Fault)\s*-?\s*\d{1,3}\b", raw, re.I)) >= 3:
        return True
    if re.search(r"\bblink(?:ing)? codes?\b", line, re.I) and re.search(r"\b(?:led|red|green|amber|times?)\b", line, re.I):
        return True
    return False


def looks_like_settings_or_temp_table(text: str) -> bool:
    if looks_like_error_table(text):
        return False
    line = _oneline(text)
    return bool(re.search(
        r"temp(?:erature)?\.?\s*setting|"
        r"(?:fridge|freezer|cooling|freezing)[- ]?(?:temp(?:erature)?(?:\s+control)?|high|mid|low)|"
        r"picture (?:setting|mode|menu)|"
        r"(?:set-?point|setpoint) range",
        line, re.I,
    ))


def looks_like_parts_list(text: str) -> bool:
    """A real parts list / exploded view, not a passing part number or four SKUs in body text."""
    raw = text or ""
    line = _oneline(raw)
    heading = bool(re.search(
        r"\bparts (?:list|table|catalog)\b|bill of materials|\bbom\b|"
        r"exploded (?:parts |view|drawing)|spare parts|replacement parts",
        line, re.I,
    ))
    table = bool(re.search(
        r"(?:item|item\s+no|ref(?:erence)?|callout).{0,50}(?:part\s*(?:#|no|number)|qty|description)|"
        r"\bpart\s*#|\bitem\s+(?:ref|no)\b|callout part|qty\s+description|"
        r"callout\s+part\s*#|part\s*#\s+description",
        line, re.I,
    ))
    numbered = len(re.findall(r"\b[A-Z]?\d{5,}\b", raw)) >= 3
    callouts = len(re.findall(r"(?m)^\s*[A-Z]\s+\d{4,}", raw)) >= 3
    if heading and (table or numbered or callouts or re.search(r"\b(?:item|qty|description|callout|part\s*#)\b", line, re.I)):
        return True
    if table and (numbered or callouts):
        return True
    return False


def looks_like_install_procedure(text: str) -> bool:
    """Install/replace steps, ignoring FCC 'if not installed and used' boilerplate."""
    raw = _without_boilerplate(text)
    line = _oneline(raw)
    if re.search(
        r"removal / replacement|replacement / installation|"
        r"to (?:remove|replace|install) (?:the|a|an|this|all|both)\b|"
        r"(?:how|steps?) to (?:remove|replace|install)\b|"
        r"removal and installation|"
        r"install(?:ation)? (?:steps|procedure|instructions|method|guide)|"
        r"component replacement|\breplacement procedure\b|"
        r"bleed(?:ing)? the brakes|"
        r"(?:step\s+)?\b\d[.):]\s+(?:remove|install|replace|disconnect|loosen|torque)\b|"
        r"\b(?:re)?installing the\b|\breplacing the\b|\bremove and replace\b|"
        r"\b(?:motor|gearbox|board|assembly|component|module|pump|valve|hose|jack|window|windshield|light|bracket|rail|filter) replacement\b",
        line, re.I,
    ):
        return True
    # Section titles: "Windshield Removal", "Jack Installation", "Light Replacement"
    # Running headers like "Installation and Owner's Manual" appear on every page of many
    # Lippert PDFs and must never count as an installation heading.
    header = re.compile(
        r"installation(?:\s+and|\s*&\s*)(?:operation|owner).{0,40}(?:guide|manual)",
        re.I,
    )
    raw_no_header = header.sub(" ", raw)
    line_no_header = header.sub(" ", line)
    if re.search(
        r"(?m)^.{0,80}\b(?:installation|replacement|removal|installing|replacing)\b",
        raw_no_header, re.I,
    ) and not re.search(r"to (?:pick or )?remove (?:ice|debris|dirt|food|residue)", line_no_header, re.I):
        return True
    return False



def looks_like_service_action(text: str) -> str | None:
    """A real service action that must not be left as TAG_NONE (including short or non-English pages).

    Returns a tag key ('wir','pin','rem','maint','test','op') or None.
    A document title that only mentions an 'Installation & Operation Guide' is not enough.
    """
    raw = text or ""
    line = _oneline(raw)
    if re.search(r"pre-?order check ?list|prior to finalizing your order|warranty (?:request|checklist|form)", line, re.I):
        return None
    if re.search(r"diagramme de c[aâ]blage|\bwiring diagram\b|esquema de cableado|\bschaltplan\b", line, re.I):
        return "wir"
    if re.search(r"\bpin\s*#\s*\d|\bpin(?:out)?\b.{0,20}harness|\d+\s*pin harness", line, re.I):
        return "pin"
    if re.search(
        r"(?:step\s+)?\b\d[.):]\s+(?:identify|tighten|adjust|remove|install|replace|test|"
        r"extend|retract|align|check|unscrew|seal|relieve|determine|add|connect|disconnect|"
        r"place|apply|insert|tighten)",
        raw, re.I,
    ):
        return "rem"
    if re.search(
        r"tighten (?:these|the|this) (?:nuts?|bolts?|screws?)|tensioning nuts|"
        r"replacing the .{0,40}(?:motor|board|assembly|pump|roller|jack)|"
        r"\binstallare\b|\brimozione\b|\bsostituzione\b",
        line, re.I,
    ):
        return "rem"
    if re.search(r"test the (?:control|system|unit|alarm|jacks?|board|output)", line, re.I):
        return "test"
    if re.search(
        r"turns the (?:fan|unit|motor|system) (?:on|off)|"
        r"wall control features|"
        r"press (?:and hold )?the (?:knob|button)",
        line, re.I,
    ) and len(line) < 2000:
        return "op"
    return None


def looks_like_actionable_tip(text: str) -> bool:
    """A short tip or 'must do' note that actually tells the tech what to check or fix."""
    raw = text or ""
    line = _oneline(raw)
    if len(line) > 2500:
        return False
    return bool(re.search(
        r"listen for (?:noisy|squeal|rattle|leak|noise)|squealing belts?|"
        r"check for (?:a )?(?:bad|leaks?|damage|wear|noisy)|"
        r"top\s+\d+\s+(?:actions?|tips?|must)|"
        r"must do'?s|"
        r"if you (?:hear|notice|see|smell)\b.{0,40}(?:check|inspect|replace|tighten|adjust)",
        line, re.I,
    ))


def looks_like_callout_diagram(text: str) -> bool:
    """A labeled diagram / assembly callout page, often short OCR of part names around a figure."""
    raw = text or ""
    line = _oneline(raw)
    if len(line) > 1800:
        return False
    parts_words = len(re.findall(
        r"\b(?:gear|rack|motor|shoe|roller|gibs?|bearing|coupler|shaft|column|"
        r"bracket|arm|rail|cover|clip|gasket|housing|assembly|block|torque)\b",
        line, re.I,
    ))
    title_chunks = re.findall(r"\b[A-Z][a-z]+(?:[ -][A-Z][a-z]+)+\b", raw)
    if looks_like_settings_or_temp_table(raw) or looks_like_warranty_checklist(raw) or looks_like_error_table(raw):
        return False
    if re.search(r"\b(?:assembly|callout|exploded)\b", line, re.I) and parts_words >= 4:
        return True
    if parts_words >= 6 and len(line) < 800:
        return True
    if re.search(r"\bfig(?:ure)?\.?\s*\d", line, re.I) and parts_words >= 3 and len(line) < 900:
        return True
    return False


# --- v4.20.15 wiring family detectors (Chase t1806u, test15). Each reads the page text for the thing itself (a color
# assigned to a function, a pin assigned to a signal, an instruction to inspect a harness for damage, a drawing whose
# labels are harnesses and junctions); a word that only appears in passing is not enough.
COL=r'(?:black|red|white|green|blue|brown|yellow|orange|purple|violet|gr[ae]y|pink|tan|bare|blk|wht|grn|blu|yel|org|brn)'
_PAIR=re.compile(r'(?<![A-Za-z])('+COL+r')(?:\s*(?:/|w/|with)\s*'+COL+r'(?:\s+stripe)?)?\s*(?:wires?\s*|leads?\s*)?(?:[-–:=]|\(\s*[-+]?\s*\)|→)\s*(?=[A-Za-z+(0-9])', re.I)
_LEDCTX=re.compile(r'(?:flash\w*|solid|blink\w*|steady|led|light|lamp|indicator|status)\W{0,3}$', re.I)
_WIRECTX=re.compile(r'\bwir(?:e|es|ing)\b|\bharness|\bcable|\bleads?\b|\bawg\b|\b\d+\s*ga\b|\bgauge\b|\bconductor|\bterminal|\bpigtail', re.I)
_COLHEAD=re.compile(r'colou?r[ -]?cod(?:e|ed|ing)|wire colou?rs?\b|colou?r of (?:the )?wires?|(?:wire|cable|lead)\s+colou?r|colou?r\s*/\s*function|colou?r\s+function', re.I)
def color_pairs(t):
    out=set()
    for m in _PAIR.finditer(t):
        if _LEDCTX.search(t[max(0,m.start()-14):m.start()]): continue
        out.add(m.group(1).lower())
    return out
def looks_like_wire_color_code(text):
    t=text or ''
    if not _WIRECTX.search(t): return False
    if re.search(r'crimp', t, re.I) and not _COLHEAD.search(t): return False
    cols=set(x.lower() for x in re.findall(r'(?<![A-Za-z])'+COL+r'(?![A-Za-z])',t,re.I))
    pairs=color_pairs(t)
    if len(pairs)>=3: return True
    if _COLHEAD.search(t) and len(cols)>=3: return True
    return False
_PINHEAD=re.compile(r'\bpin\s*(?:no\.?|#|number)\s*(?:/\s*)?(?:colou?r|function|signal|description|name|wire)|\bpin\s*out\b|\bpinout\b|pin assignments?|terminal assignments?|\bpin\s+function\b|\bterminal\s+(?:no\.?|#)\s*(?:colou?r|function|description)', re.I)
_PINROW=re.compile(r'\b(?:pin|terminal|cavity|position)\s*(?:no\.?|#|n°)?\s*([0-9]{1,2}|[A-H])\b\s*[-–:=(]?\s*(?:'+COL+r'|\+?\s*12\s*v|ground|gnd|power|signal|input|output|common|neutral|hot|motor|sensor|extend|retract|brake|switch|battery|data|can|rx|tx)', re.I)
def looks_like_pinout(text):
    t=text or ''
    rows={m.group(1).upper() for m in _PINROW.finditer(t)}
    if len(rows)>=3: return True
    if _PINHEAD.search(t):
        tab=len(re.findall(r'(?m)^\s*\d{1,2}\s*$|(?<![\w.])\d{1,2}\s+(?:'+COL+r'|\+?12\s*v|ground|gnd|power|signal|motor|sensor)\b', t, re.I))
        if tab>=3: return True
    return False
_INSPECT=re.compile(r'\b(?:check|inspect|verify|examine|make sure|ensure|look|confirm|test)\w*\b[^.;\n]{0,70}?\b(?:harness(?:es)?|connectors?|connections?|wir(?:e|es|ing)|plugs?|terminals?|pigtails?|leads?)\b', re.I)
_COND=re.compile(r'pinch|damag|\btight|properly connected|connected properly|secure|fully seated|\bseated|repair or replace|continuity|loose|corro|chaf|broken|fray|proper connection|good connection|poor connection|bad connection|burn|melt|crack|bent (?:pin|terminal)|backed out|pushed back|kink|worn|abrad|exposed wire|frayed|dirty|oxid', re.I)
_IMPER=re.compile(r'(?:^|[\n.•·▪●;:]\s*|\b\d{1,2}[.)]\s*|\b[A-H][.)]\s+|\bthen\s+|\balso\s+|\bfirst\s+|\bplease\s+)$', re.I)
def looks_like_harness_inspection(text):
    t=text or ''
    for m in _INSPECT.finditer(t):
        if not _IMPER.search(t[max(0,m.start()-12):m.start()]): continue
        if re.search(r'duct|hose|gas\b|water|pipe|plumb|fitting|fuel|propane|air line|sewer|drain', m.group(), re.I): continue
        end=re.search(r'[.\n](?=\s*[A-Z0-9•])', t[m.end():m.end()+220])
        w=t[m.start():m.end()+(end.start() if end else 220)]
        if _COND.search(w) and not re.search(r'\bgas\b|leak|duct|pipe|plumb|fitting|hose|water', w, re.I): return True
    return False
_STRONG=re.compile(r'\b(harness|connector|junction|terminal|fuse|ground|gnd|relay|splice|awg|wire|wiring|breaker|plug|pin|solenoid|switch|battery|\+12v?|12\s*v(?:dc)?|ignition|negative|positive|power)\b', re.I)
def label_lines(text):
    ls=[l.strip() for l in (text or '').splitlines() if l.strip()]
    short=[l for l in ls if len(l.split())<=4]
    return ls, short
def looks_like_wiring_drawing(text):
    t=text or ''
    one=re.sub(r'\s+',' ',t)
    if len(one)>1400: return False
    ls,short=label_lines(t)
    if len(ls)<5 or len(short)/len(ls)<0.7: return False
    sentences=len(re.findall(r'(?:\b\w+\b[ ,]+){8,}\w+[.!?](?:\s|$)', one))
    if sentences>2 or re.search(r'callout\s+part|part\s*#\s*description|table of contents|\bitem\s+(?:no\.?|#)?\s*part|\bparts? list\b|flow ?chart', one, re.I): return False
    strong={m.group(1).lower() for m in _STRONG.finditer(t)}
    strong={ 'ground' if s=='gnd' else s for s in strong}
    wiring={'harness','connector','junction','terminal','fuse','relay','splice','awg','wire','wiring','breaker','pin'}
    return len(strong & wiring)>=3 and len(strong)>=5

_BLOCKPH=re.compile(r'block diagram|system diagram|interconnect(?:ion)? diagram|harness (?:layout|routing|diagram)', re.I)
_CONN=re.compile(r'\b(harness(?:es)?|junction|interconnect)\b', re.I)
_COMP=re.compile(r'\b(controller|motor|switch|module|sensor|pump|battery|panel|receiver|router|power|converter|inverter|actuator|keypad|touch ?pad|relay|solenoid|valve)\b', re.I)
def is_label_page(text):
    t=text or ''; one=re.sub(r'\s+',' ',t)
    if len(one)>1400: return False
    ls,short=label_lines(t)
    if len(ls)<5 or len(short)/len(ls)<0.7: return False
    sentences=len(re.findall(r'(?:\b\w+\b[ ,]+){8,}\w+[.!?](?:\s|$)', one))
    if sentences>2 or re.search(r'callout\s+part|part\s*#\s*description|table of contents|\bitem\s+(?:no\.?|#)?\s*part|\bparts? list\b', one, re.I): return False
    return True
def looks_like_block_diagram(text):
    t=text or ''
    if re.search(r'table of contents', t, re.I) or looks_like_parts_list(t): return False
    if _BLOCKPH.search(t) and len(re.sub(r'\s+',' ',t))<2500 and _COMP.search(t): return True
    if not is_label_page(t): return False
    if len(re.findall(r'(?m)^\s*\d{1,2}[.)]\s+[A-Z][a-z]+', t))>=2 or re.search(r'flow ?chart|\bYES\b.*\bNO\b', t): return False
    conn=len(_CONN.findall(t)); comp={m.group(1).lower() for m in _COMP.finditer(t)}
    return conn>=2 and len(comp)>=2



# v4.20.15 (Chase t1806u): troubleshooting flowcharts and symptom / cause / remedy tables were reviewed as "no procedure"
# (L355 flowcharts, L164 p.8 "Fault  Possible Cause  Remedial Action"). A heading row or a flowchart title is required.
_TT_HEAD = re.compile(
    r"troubleshoot(?:ing)?\s+(?:flow\s?chart|table|chart|tree)|diagnostic\s+flow\s?chart|"
    r"\b(?:problem|symptom|fault|issue|condition|trouble)s?\b[^\n]{0,40}?\b(?:possible\s+|probable\s+)?causes?\b[^\n]{0,60}?"
    r"\b(?:remed(?:y|ies|ial action)|solutions?|corrective action|action to take|what to do|correction|fix)\b|"
    r"\bcauses?\b[^\n]{0,30}?\b(?:remed(?:y|ies)|solutions?|action to take)\b",
    re.I)
def looks_like_trouble_table(text: str) -> bool:
    t = _oneline(text or "")
    if re.search(r"table of contents|\.{5,}\s*\d", t, re.I):
        return False
    for m in _TT_HEAD.finditer(t):
        # "the Troubleshooting Chart on the previous page", "Page 16, ... troubleshooting flowchart": a pointer, not the table
        before = t[max(0, m.start() - 30):m.start()].lower()
        after = t[m.end():m.end() + 30].lower()
        if re.search(r"\b(?:the|see|refer to|utilizing|page \d+,?)\s*$", before) or re.search(r"^\s*(?:on|in) (?:the )?(?:previous|next|following) page|^\s*on page", after):
            continue
        return True
    # "Troubleshooting Guide" is also a running header on override / operation pages (L215 p.7): it counts only with a
    # symptom / remedy structure on the page.
    return bool(re.search(r"troubleshoot(?:ing)?\s+guide", t, re.I) and re.search(
        r"\b(?:possible cause|probable cause|remed(?:y|ies)|solution|what to do|corrective action)\b|\byes\b.{0,200}\bno\b", t, re.I))

# v4.20.15 (Chase t1807u, test16): removal / installation / replacement steps that never got the official tag. A real R&I
# page names the job in a heading or an "outlines the procedure for replacing" line AND gives hands-on steps. Warranty
# labor wording, software / firmware / app installs and "see the install manual" pointers are not R&I.
_RI_WORD = r"(?:removal|replacement|installation|installing|replacing|removing|reinstallation|reinstalling|re-installation)"
# A heading line, not a sentence: "Slide Room Installation", "Motor Replacement Process", "Installing the Hydraulic
# Power Unit", "TO REMOVE MODULE". Up to 6 words, no sentence period.
_RI_HEAD = re.compile(
    r"(?m)^[ \t]*(?:\d{1,2}[.)]\s*|[A-Z]\.\s+|fig(?:ure)?\.?\s*\d+[a-z]?\s+)?(?:"
    r"(?:[A-Za-z][\w/&'\-®™]*\s+){0,6}" + _RI_WORD + r"(?:\s+(?:procedure|process|instructions|steps|guide))?"
    r"|(?:installing|replacing|removing|reinstalling|to remove|to replace|to install|removal of|replacement of|installation of|install)"
    r"(?:\s+[A-Za-z0-9][\w/&'\-®™]*){1,8}"
    r")\s*:?[ \t]*$", re.I)
_RI_LINE = re.compile(
    r"outlines the (?:procedure|process|steps) for (?:replacing|installing|removing)|"
    r"(?:steps|procedure|instructions) (?:to|for) (?:replac|remov|install)\w*|"
    r"(?:assembly|unit|motor|module|board|cylinder|rack|bracket|glass|panel) (?:removal|replacement) (?:procedure|instructions|steps)|"
    r"instructions to (?:replace|remove|install)\b", re.I)
_RI_NOT = re.compile(
    r"labor charges|limited warranty|warranty (?:covers|period|does not)|firmware|software|\bapp\b|usb driver|micro ?sd|"
    r"for details on how to install|see (?:the|its) (?:user|install\w*) manual|proceeding to install or operate|"
    r"to install, operate or service|professional-grade mobile router", re.I)
_RI_VERB = re.compile(
    r"\b(?:remove|install|disconnect|loosen|unscrew|tighten|attach|slide|lift|reconnect|insert|replace|mount|secure|torque|"
    r"unplug|pull|detach|cut|drill|position|align|reattach|reinstall|lower|raise|push|rotate|turn|place|apply|measure|"
    r"connect|route|retain|assemble|reassemble|prepare|wrap|snap|fasten|bolt|screw|seat|locate|support|open|clean)\b", re.I)
_RI_STEP = re.compile(r"(?m)(?:^|\s)(?:step\s*\d{1,2}|\d{1,2}[.)])\s+[A-Z]|^\s*[•●▪\-]\s*[A-Z]")
def looks_like_ri_procedure(text: str) -> bool:
    raw = _without_boilerplate(text or "")
    line = _oneline(raw)
    if re.search(r"table of contents|\.{5,}\s*\d", line, re.I) or re.search(r"\bcontents\b", line[:150], re.I):
        return False
    head = _RI_HEAD.search(raw)
    if head and re.fullmatch(r"\s*(?:installation|removal|replacement)\s*", head.group(), re.I) and re.search(
            r"safety alert|for your safety|\bintroduction\b|system description|read all instructions", line[:600], re.I):
        head = None   # a bare "Installation" heading on a cover / safety / intro page (L876 p.1, L2421 p.1)
    while head and re.search(r"installation\s*(?:and|&)\s*(?:operat|owner|user|service)|installation (?:manual|guide)|"
                             r"\bwarnings?\b|\bsafety\b|\bcontents\b|\bwarranty\b", head.group(), re.I):
        head = _RI_HEAD.search(raw, head.end())
    lead = _RI_LINE.search(line)
    if not lead and re.search(r"(?:^|\n)\s*(?:(?:before|prior to) )?operation\b|prior to operation|^(?!.*\b(?:unexpected|motor|during) operation).{0,240}\boperation\b|what.s in the box|box contents|\bunpair|\bpairing\b", line[:260], re.I):
        return False
    if not (head or lead) and len(re.findall(
            r"(?m)(?:^|\s)(?:step\s*)?\d{1,2}[.)]\s+(?:carefully\s+|then\s+)?(?:remove|install|disconnect|reconnect|reinstall|"
            r"replace|unscrew|detach|unbolt|place (?:the )?new|slide the new|pull (?:the )?(?:old )?\w+ (?:up|out))\b", raw, re.I)) >= 2 \
            and not _RI_NOT.search(line) and not re.search(
                r"override|fault code|error code|troubleshoot|maintenance|safety instructions|storage|blink|program", line, re.I):
        # a continuation page of an R&I job: steps 6-8 "Pull motor up ... to remove it", "Place new motor ..." (L6 p.15)
        return True
    if not (head or lead):
        # A continuation page of an installation / replacement manual (running header "... Installation and Owner's
        # Manual", steps 7-26 of the job): hands-on mounting steps count without a new heading.
        if re.search(r"installation\s*(?:and|&)\s*owner|replacement (?:instructions|procedure)|installation instructions", line, re.I):
            hands = len(re.findall(r"\b(?:install|remove|bolt|screw|drill|mount|attach|insert|tighten|torque|secure|"
                                   r"reassembl\w*|disassembl\w*|reinstall|detach)\b", line, re.I))
            if len(_RI_STEP.findall(raw)) >= 3 and hands >= 5 and not _RI_NOT.search(line):
                return True
        return False
    steps = len(_RI_STEP.findall(raw))
    verbs = len(_RI_VERB.findall(line))
    hard_not = re.search(r"labor charges|limited warranty|firmware|software update|usb driver|micro ?sd", line, re.I)
    if _RI_NOT.search(line) and not lead and (hard_not or not (head and steps >= 4 and verbs >= 4)):
        return False
    if re.search(r"important safety|safety instructions|safety warnings|general safety", line, re.I) and not lead:
        return False
    if not lead and (looks_like_wiring_drawing(raw) or looks_like_parts_list(raw)):
        return False
    return (steps >= 3 and verbs >= 3) or (steps >= 2 and verbs >= 5)


def _classify_procedures(raw: str, line: str) -> dict:
    """Procedure tags only (sync / zero / cal / prog / pair / reset). Shared by classify()."""
    out: dict[str, str] = {}
    _only_warning = bool(re.search(r"you will have to re-?sync", line, re.I)) and not _RX_SYNC_HEAD.search(line)
    if _RX_SYNC_HEAD.search(line) and not _RX_RESYNC_DEVICES.search(line) and not _only_warning:
        short = len(line) < 800
        has_steps = bool(_RX_SYNC_STEPS.search(raw) or re.search(r"\n\s*1[.)]\s", raw))
        if has_steps or short:
            out[TAG_SYNC] = "page teaches synchronizing motors or room travel"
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
            if TAG_ZERO not in out:
                if not _RX_CAL_WEAK.search(raw) or _RX_CAL_PROC.search(raw):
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


def _classify_content(raw: str, line: str, *, is_toc=False, is_cover=False,
                      is_safety=False, is_parts=False, is_fault_codes=False,
                      is_troubleshooting=False, is_wiring=False) -> dict:
    """Library-wide content tags (wiring, parts, specs, troubleshooting, ...)."""
    out: dict[str, str] = {}
    if is_cover and len(line) < 600 and not looks_like_callout_diagram(raw) and not looks_like_actionable_tip(raw):
        out[TAG_COVER] = "cover or title page"
        return out
    if _is_toc(raw, is_toc):
        out[TAG_TOC] = "page is a table of contents"
        return out
    if is_safety or re.search(r"^(?:safety|warnings?|cautions?)\b", raw, re.I | re.M):
        if re.search(r"\b(?:warning|caution|danger|safety)\b", line, re.I) and (
            is_safety or len(re.findall(r"\b(?:warning|caution|danger)\b", line, re.I)) >= 2
            or re.search(r"^safety\b", raw, re.I | re.M)
        ):
            out[TAG_SAFETY] = "safety or warning page"
    if is_wiring or re.search(r"\bwiring diagram\b|\bschematic\b|wire (?:harness )?diagram", line, re.I):
        out[TAG_WIR] = "page is a wiring diagram or schematic"
    if re.search(r"\bpinout\b|pin assignments?|terminal assignments?|connector pin", line, re.I):
        out[TAG_PIN] = "page lists connector pin or terminal assignments"
    if looks_like_error_table(raw):
        out[TAG_ERROR] = "page is an error or fault code table"
    if is_troubleshooting or re.search(
        r"troubleshoot(?:ing)? (?:table|chart|guide)|what's happening\??|what should (?:i|be) (?:do|done)",
        line, re.I,
    ):
        out[TAG_TROUBLE] = "page is a troubleshooting table or guide"
    if looks_like_parts_list(raw):
        out[TAG_PARTS] = "page is a parts list or exploded parts view"
    if re.search(
        r"\bspecifications\b|\brating table\b|torque (?:spec|chart)|electrical (?:specs|ratings)|"
        r"\btech(?:nical)? (?:data|specifications)\b",
        line, re.I,
    ):
        out[TAG_SPEC] = "page is a specifications or rating table"
    if looks_like_install_procedure(raw):
        out[TAG_REM] = "page teaches removal, replacement or installation"
    if re.search(
        r"expected readings?|\b(?:volts?|ohms?|amps?|vac|vdc|m[aA])\b.{0,40}(?:should|expected|reading)|"
        r"(?:should|expected) (?:read|measure|be).{0,30}\b(?:volts?|ohms?|amps?|vdc|vac)\b|"
        r"test with (?:a )?(?:meter|multimeter)",
        line, re.I,
    ):
        out[TAG_TEST] = "page is a test with expected readings"
    if re.search(
        r"manual override|manually (?:retract|extend|raise|lower)|override (?:the )?(?:system|jacks?|room)|"
        r"hand crank|crank the (?:jack|room|slide)",
        line, re.I,
    ):
        out[TAG_OVR] = "page teaches a manual override"
    if re.search(r"sequence of operation|order of operation|how the system (?:works|operates)", line, re.I):
        out[TAG_SEQ] = "page describes the sequence of operation"
    if re.search(r"^maintenance\b|\bmaintenance (?:schedule|table|procedure)\b|lubricat(?:e|ion) schedule", raw, re.I | re.M):
        out[TAG_MAINT] = "page is a maintenance procedure or schedule"
    if re.search(r"jumper / bypass|jumper (?:wire|the )|jump the (?:terminals?|wires?|circuit)|bypass test", line, re.I):
        out[TAG_JUMP] = "page teaches a jumper or bypass test"
    if re.search(r"^introduction\b|^purpose\b|^about this (?:manual|document)\b", raw, re.I | re.M) and len(line) < 2500:
        if not re.search(r"setting zero|synchroniz|calibration procedure", line, re.I):
            out[TAG_INTRO] = "introduction or purpose page"
    if re.search(r"^(?:operation|basic operation|to operate)\b", raw, re.I | re.M):
        out[TAG_OP] = "operation or how-to-use page"
    fig_n = len(re.findall(r"\bfig(?:ure)?\.?\s*\d", line, re.I))
    if fig_n >= 3 and len(line) < 900 and TAG_WIR not in out and TAG_PARTS not in out:
        out[TAG_DIAGRAM] = "page is primarily figures or drawings"
    if looks_like_actionable_tip(raw) and TAG_MAINT not in out and TAG_TROUBLE not in out:
        out[TAG_MAINT] = "page is a short diagnostic or maintenance tip"
    if looks_like_callout_diagram(raw) and TAG_WIR not in out and TAG_DIAGRAM not in out:
        out[TAG_DIAGRAM] = "page is a labeled diagram or component callout"
    return out


def classify(text: str, *, is_toc: bool = False, is_cover: bool = False,
             is_safety: bool = False, is_parts: bool = False, is_fault_codes: bool = False,
             is_troubleshooting: bool = False, is_wiring: bool = False) -> dict:
    """Return {tag: reason} from the page text. Always includes at least one tag; pages with
    no service procedure get TAG_NONE so they are reviewed, not skipped."""
    raw = text or ""
    line = _oneline(raw)
    if not line.strip():
        return {TAG_NONE: "page has no extractable text"}
    content = _classify_content(
        raw, line, is_toc=is_toc, is_cover=is_cover, is_safety=is_safety, is_parts=is_parts,
        is_fault_codes=is_fault_codes, is_troubleshooting=is_troubleshooting, is_wiring=is_wiring,
    )
    if TAG_TOC in content or (TAG_COVER in content and len(content) == 1 and len(line) < 600):
        return content
    out = _classify_procedures(raw, line)
    out.update(content)
    if not out or set(out) <= {TAG_NONE}:
        # Tight fallbacks only. The pass-6 "four SKUs + screw/kit" parts rule over-tagged and is retired.
        if looks_like_parts_list(raw):
            out[TAG_PARTS] = "page is a parts list or exploded parts view"
        elif looks_like_install_procedure(raw):
            out[TAG_REM] = "page teaches removal, replacement or installation"
        elif re.search(r"press the .{0,40}button|press the on/off", line, re.I) and re.search(
            r"\boperation\b|\bcool\b|\bheat\b|\bfan\b", line, re.I
        ):
            out[TAG_OP] = "operation or how-to-use page"
        elif re.search(r"\bfault diagnostics\b|diagnostic functions", line, re.I) and not looks_like_settings_or_temp_table(raw):
            out[TAG_TROUBLE] = "page is a troubleshooting table or guide"
        elif looks_like_actionable_tip(raw):
            out[TAG_MAINT] = "page is a short diagnostic or maintenance tip"
        elif looks_like_callout_diagram(raw):
            out[TAG_DIAGRAM] = "page is a labeled diagram or component callout"
        elif looks_like_settings_or_temp_table(raw):
            out[TAG_OP] = "operation or how-to-use page"
    out.pop(TAG_NONE, None)
    if not out:
        action = looks_like_service_action(raw)
        if action == "wir":
            out[TAG_WIR] = "page is a wiring diagram or schematic"
        elif action == "pin":
            out[TAG_PIN] = "page lists connector pin or terminal assignments"
        elif action == "rem":
            out[TAG_REM] = "page teaches removal, replacement or installation"
        elif action == "maint":
            out[TAG_MAINT] = "page is a short diagnostic or maintenance tip"
        elif action == "test":
            out[TAG_TEST] = "page is a test with expected readings"
        elif action == "op":
            out[TAG_OP] = "operation or how-to-use page"
        else:
            out[TAG_NONE] = "reviewed: no service procedure on this page"
    # v4.20.15 (Chase t1806u / t1807u): the wiring family, troubleshooting tables and R&I steps. Added AFTER the
    # v4.20.14 rules so they never switch off a v4.20.14 fallback tag (those tags stay exactly as they were).
    new = {}
    if not (TAG_TOC in out or TAG_COVER in out):
        if TAG_PIN not in out and looks_like_pinout(raw):
            new[TAG_PIN] = "page assigns pins / terminals to signals or colors"
        if TAG_WIR not in out and TAG_PARTS not in out and looks_like_wiring_drawing(raw):
            new[TAG_WIR] = "page is a wiring drawing (harness, fuse, terminal and power labels)"
        if looks_like_wire_color_code(raw):
            new[TAG_COLOR] = "page says what each wire color is for"
        if looks_like_harness_inspection(raw):
            new[TAG_HARNESS] = "page tells the tech to inspect harnesses / connectors for damage or bad connections"
        if TAG_WIR not in out and TAG_WIR not in new and looks_like_block_diagram(raw):
            new[TAG_BLOCK] = "page is a block diagram or harness layout"
        if TAG_TROUBLE not in out and looks_like_trouble_table(raw):
            new[TAG_TROUBLE] = "page is a troubleshooting flowchart or symptom / cause / remedy table"
        if TAG_REM not in out and looks_like_ri_procedure(raw):
            new[TAG_REM] = "page has removal / replacement / installation steps"
    if new:
        out.pop(TAG_NONE, None)
        out.update(new)
    return {k: v for k, v in out.items() if k in CANONICAL_TAGS}



def split_topics(topics: str) -> list[str]:
    return [p.strip() for p in (topics or "").split(";") if p.strip()]


def join_topics(parts) -> str:
    seen, out = set(), []
    for p in parts:
        p = (p or "").strip()
        if not p or p.lower() == FORBIDDEN_BUNDLED_TAG.lower() or p in seen:
            continue
        if p.startswith(FORBIDDEN_BUNDLED_TAG):
            rest = p[len(FORBIDDEN_BUNDLED_TAG):].lstrip(" ;")
            if rest and rest not in seen:
                seen.add(rest)
                out.append(rest)
            continue
        seen.add(p)
        out.append(p)
    # A reviewed no-procedure marker is only kept when it is the only topic.
    if any(x != TAG_NONE for x in out) and TAG_NONE in out:
        out = [x for x in out if x != TAG_NONE]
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
    why = ", ".join(tags.values()) if tags else "reviewed from page text"
    ev = EVIDENCE_PREFIX + why + (("; " + extra) if extra else "")
    return ev[:500]


def label_imported_document(app_id, file_path, pages, *, tsv_path=None) -> dict:
    """Tag every page of a newly loaded manual and append rows to doc_fixes.tsv.

    pages: iterable of (sheet, text) or dicts with pdf_sheet/page and text.
    Returns {"pages": n_seen, "wrote": n_rows, "unreviewed": n_without_topics}.
    The load path treats unreviewed > 0 as a refused / flagged import.
    """
    path = tsv_path or os.environ.get("TT_DOC_FIXES") or None
    if not path and os.environ.get("PYTEST_CURRENT_TEST"):
        # Tests must never write the live library TSV (app_id/filename collision would also fail load()).
        path = tempfile.NamedTemporaryFile(prefix="tt_doc_fixes_", suffix=".tsv", delete=False).name
    path = path or _tsv_path()
    fname = os.path.basename(file_path or "")
    if not fname or app_id is None:
        return {"pages": 0, "wrote": 0, "unreviewed": 0}
    # All rows for one app id must share one filename (doc_fixes.load).
    existing = doc_fixes.load(path).get(int(str(app_id).lstrip("L")))
    if existing and existing.get("file") and existing["file"] != fname:
        return {"pages": 0, "wrote": 0, "unreviewed": len(list(pages or [])),
                "error": f"filename mismatch: tsv has {existing['file']}, import has {fname}"}
    rows = []
    seen = 0
    for item in pages or []:
        if isinstance(item, dict):
            sheet = int(item.get("pdf_sheet") or item.get("sheet") or item.get("page") or 0)
            text = item.get("text") or ""
            flags = dict(
                is_toc=bool(item.get("is_toc")), is_cover=bool(item.get("is_cover")),
                is_safety=bool(item.get("is_safety")), is_parts=bool(item.get("is_parts")),
                is_fault_codes=bool(item.get("is_fault_codes")),
                is_troubleshooting=bool(item.get("is_troubleshooting")),
                is_wiring=bool(item.get("is_wiring")),
            )
        else:
            sheet, text = int(item[0]), item[1] if len(item) > 1 else ""
            flags = {}
        if sheet <= 0:
            continue
        seen += 1
        tags = classify(text, **flags)
        if not tags:
            tags = {TAG_NONE: "reviewed: no service procedure on this page"}
        ev = evidence_for(tags, extra="applied at manual load")
        rows.append((int(str(app_id).lstrip("L")), fname, sheet, "page_topics",
                     merge_topics("", list(tags)), ev))
    if rows:
        _append_tsv_rows(path, rows)
        doc_fixes._CACHE.pop(path, None)
        doc_fixes._CACHE.pop(doc_fixes.DOC_FIXES, None)
    unreviewed = sum(1 for row in rows if not (row[4] or "").strip())
    return {"pages": seen, "wrote": len(rows), "unreviewed": unreviewed}


def _tsv_path(tsv_path=None) -> str:
    return tsv_path or os.environ.get("TT_DOC_FIXES") or doc_fixes.DOC_FIXES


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
    # Searchable = active page that is not page_exclude. A doc whose every page is
    # excluded (e.g. a French-only sheet) is not unreviewed.
    searchable = {}
    for r in con.execute("select doc_id, pdf_sheet from pages"):
        searchable.setdefault(r["doc_id"], []).append(int(r["pdf_sheet"]))
    out = []
    for d in con.execute(
        "select doc_id, app_id, title, brand, n_pages, file_path, status from docs where status='active'"
    ):
        rec = doc_fixes.fix_for(d["doc_id"], d["file_path"], path)
        pages = (rec or {}).get("pages") or {}
        kept = []
        for sheet in searchable.get(d["doc_id"], []):
            if (pages.get(sheet) or {}).get("page_exclude"):
                continue
            kept.append(sheet)
        if not kept:
            continue
        has = any((pages.get(s) or {}).get("page_topics") for s in kept)
        if not has:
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


# --- release-gate scans (scripts/flag_unlabeled_docs.py and the CI test call these) ------


# Distinct procedure families that must not be lumped in one topic string.
_OVERBROAD_FAMILIES = (
    ("reset", re.compile(r"\breset procedure\b|factory reset", re.I)),
    ("zero", re.compile(r"zero[ -]?point", re.I)),
    ("prog", re.compile(r"\bprogramming procedure\b", re.I)),
    ("pair", re.compile(r"\bpairing procedure\b", re.I)),
    ("cal", re.compile(r"\bcalibration procedure\b", re.I)),
    ("sync", re.compile(r"synchroniz", re.I)),
)

QUERY_BY_TAG = {
    TAG_SYNC: ("recal", "motor sync", "synchronize slide-out motors"),
    TAG_ZERO: ("set zero point", "zero point calibration", "recal"),
    TAG_RESET: ("factory reset", "reset the controller"),
    TAG_CAL: ("calibration procedure",),
    TAG_PROG: ("programming procedure",),
    TAG_PAIR: ("pairing procedure",),
    TAG_WIR: ("wiring diagram",),
    TAG_PIN: ("pinout",),
    TAG_REM: ("installation steps", "removal replacement"),
    TAG_OVR: ("manual override",),
    TAG_TEST: ("expected readings",),
}

_DISTRACTOR_TAGS = frozenset({TAG_ERROR, TAG_TROUBLE, TAG_OVR})


def iter_searchable_pages(index_db, *, tsv_path=None):
    """Yield dicts for active, non-excluded pages: doc_id, sheet, text, flags, topics, title, brand."""
    import os
    path = _tsv_path(tsv_path)
    fixes = doc_fixes.load(path)
    con = sqlite3.connect(f"file:{index_db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    docs = {r["doc_id"]: dict(r) for r in con.execute(
        "select doc_id, title, brand, file_path, status, n_pages from docs where status='active'")}
    for r in con.execute(
        "select doc_id, pdf_sheet, text, is_toc, is_cover, is_safety, is_parts, "
        "is_fault_codes, is_troubleshooting, is_wiring from pages"
    ):
        d = docs.get(r["doc_id"])
        if not d:
            continue
        aid = int(str(r["doc_id"]).lstrip("L"))
        rec = fixes.get(aid)
        if rec and rec.get("file") and rec["file"] != os.path.basename(d.get("file_path") or ""):
            rec = None
        pf = ((rec or {}).get("pages") or {}).get(int(r["pdf_sheet"])) or {}
        if pf.get("page_exclude"):
            continue
        yield {
            "doc_id": r["doc_id"], "sheet": int(r["pdf_sheet"]), "text": r["text"] or "",
            "is_toc": bool(r["is_toc"]), "is_cover": bool(r["is_cover"]),
            "is_safety": bool(r["is_safety"]), "is_parts": bool(r["is_parts"]),
            "is_fault_codes": bool(r["is_fault_codes"]),
            "is_troubleshooting": bool(r["is_troubleshooting"]),
            "is_wiring": bool(r["is_wiring"]),
            "topics": pf.get("page_topics") or "",
            "title": d.get("title") or "", "brand": d.get("brand") or "",
            "file_path": d.get("file_path") or "",
        }
    con.close()


def unreviewed_pages(index_db, *, tsv_path=None) -> list:
    """Searchable pages of active docs that still have no page_topics (TAG_NONE counts as reviewed)."""
    return [p for p in iter_searchable_pages(index_db, tsv_path=tsv_path) if not (p["topics"] or "").strip()]



def _controlled_on_page(topics: str) -> list:
    return [t for t in split_topics(topics) if t in CONTROLLED_TAGS]


def tag_supported(text: str, tag: str, **flags) -> bool:
    """Looser than classify(): True unless the page text clearly cannot support this controlled tag."""
    if tag not in CONTROLLED_TAGS:
        return True
    got = classify(text or "", **{k: flags.get(k, False) for k in (
        "is_toc", "is_cover", "is_safety", "is_parts", "is_fault_codes",
        "is_troubleshooting", "is_wiring")})
    if tag in got:
        return True
    # Procedure tags are high-stakes (the bundled-tag bug). If classify rejects them, they go.
    if tag in PROCEDURE_TAGS:
        return False
    # Residual accuracy classes: do not keep these tags on boilerplate, forms, or weak word hits.
    if tag == TAG_ERROR:
        return looks_like_error_table(text or "")
    if tag == TAG_PARTS:
        return looks_like_parts_list(text or "")
    if tag == TAG_REM:
        return looks_like_install_procedure(text or "") or looks_like_ri_procedure(text or "")
    line = _oneline(_without_boilerplate(text or ""))
    weak = {
        TAG_WIR: r"\bwir(?:e|ing|es)\b|\bschematic\b|\bharness\b",
        TAG_PIN: r"\bpin\b|\bterminal\b|\bconnector\b",
        TAG_TROUBLE: r"troubleshoot|\bsymptom\b|what's happening",
        TAG_SPEC: r"\bspec|\brating\b|\btorque\b|\bvoltage\b",
        TAG_TEST: r"\bvolt|\bohm|\bamp|\bmeter\b|\breading",
        TAG_OVR: r"\boverride\b|\bcrank\b|manually",
        TAG_SEQ: r"sequence|\boperat",
        TAG_MAINT: r"\bmaintenanc|\blubricat",
        TAG_JUMP: r"\bjumper\b|\bbypass\b",
        TAG_SAFETY: r"\bwarning\b|\bcaution\b|\bsafety\b|\bdanger\b",
        TAG_INTRO: r"introduction|\bpurpose\b",
        TAG_TOC: r"table of contents|\bcontents\b",
        TAG_COVER: r".",
        TAG_OP: r"\boperation\b|\boperate\b|\bon/off\b|\bcooling mode\b|press the",
        TAG_DIAGRAM: r"\bfig(?:ure)?\b|\bdrawing\b|\bdiagram\b",
        TAG_COLOR: r"\b(?:black|red|white|green|blue|brown|yellow|orange|purple|gr[ae]y)\b",
        TAG_HARNESS: r"\bharness|\bconnect|\bwir(?:e|es|ing)\b|\bplug|\bterminal",
        TAG_BLOCK: r"\bharness|\bjunction|\binterconnect|\bdiagram|\bcontroller|\bmodule",
        TAG_NONE: r".",
    }.get(tag)
    return bool(weak and re.search(weak, line, re.I))


def contradicting_labels(index_db, *, tsv_path=None) -> list:
    """Pages whose controlled tags are not supported by the page text."""
    hits = []
    for p in iter_searchable_pages(index_db, tsv_path=tsv_path):
        flags = {k: p[k] for k in (
            "is_toc", "is_cover", "is_safety", "is_parts", "is_fault_codes",
            "is_troubleshooting", "is_wiring")}
        bad = []
        for tag in _controlled_on_page(p["topics"]):
            if tag == TAG_NONE:
                # NONE alongside a real tag is cleaned by join_topics; alone it is fine.
                continue
            if not tag_supported(p["text"], tag, **flags):
                bad.append(tag)
        if bad:
            hits.append({**p, "bad_tags": bad})
    return hits


def overbroad_labels(tsv_path=None) -> list:
    """Topic segments that lump distinct procedures into one tag, or still use the bundled tag."""
    path = _tsv_path(tsv_path)
    hits = []
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        if line.startswith("#") or not line.strip():
            continue
        c = line.rstrip("\n").split("\t")
        if len(c) < 6 or c[3].strip() != "page_topics":
            continue
        value = c[4]
        if FORBIDDEN_BUNDLED_TAG in value:
            hits.append({"line": n, "app_id": c[0], "sheet": c[2], "topics": value, "why": "bundled Phase B tag"})
            continue
        for seg in split_topics(value):
            families = [name for name, rx in _OVERBROAD_FAMILIES if rx.search(seg)]
            # "zero point calibration" is one family (zero), not zero+cal.
            if "zero" in families and "cal" in families:
                families = [f for f in families if f != "cal"]
            if len(set(families)) >= 2:
                hits.append({"line": n, "app_id": c[0], "sheet": c[2], "topics": seg, "why": ",".join(families)})
    return hits


def ranking_defects(index_db, *, tsv_path=None, limit_docs=None) -> list:
    """Procedure pages that lose to an error/override page in the same manual on a natural query.

    Only pages tagged with a procedure/content tag in QUERY_BY_TAG are checked, and only against
    distractor pages (error / trouble / override) that do not carry the same target tag.
    """
    from collections import defaultdict
    from pagefinder import search as pfsearch
    by_doc = defaultdict(list)
    for p in iter_searchable_pages(index_db, tsv_path=tsv_path):
        by_doc[p["doc_id"]].append(p)
    if limit_docs is not None:
        by_doc = {k: by_doc[k] for k in list(by_doc)[:limit_docs]}
    hits = []
    for doc_id, pages in by_doc.items():
        # Prebuild hybrid-ready rows once per doc
        rows = []
        for p in pages:
            blob = p["text"] + (("\n" + p["topics"]) if p["topics"] else "")
            tf = __import__("collections").Counter(pfsearch.tokens(blob))
            rows.append({**p, "doc_id": doc_id, "pdf_sheet": p["sheet"], "tf": tf, "len": sum(tf.values())})
        # One check per (tag, query) for the whole doc: defect only if the best
        # error/override page outranks the best page that carries the target tag
        # (another procedure page of the same kind ranking first is not a miss).
        tag_pages = {}
        for p in rows:
            for tag in split_topics(p["topics"]):
                if tag in QUERY_BY_TAG:
                    tag_pages.setdefault(tag, []).append(p)
        distractors = [p for p in rows if set(split_topics(p["topics"])) & _DISTRACTOR_TAGS]
        if not tag_pages or not distractors:
            continue
        for tag, procs in tag_pages.items():
            proc_sheets = {p["sheet"] for p in procs}
            for q in QUERY_BY_TAG[tag]:
                scores = pfsearch.hybrid(None, q, rows)
                best_proc = max(((scores.get((doc_id, p["sheet"]), 0), p) for p in procs), key=lambda x: x[0])
                if best_proc[0] <= 0:
                    continue
                rivals = [d for d in distractors if d["sheet"] not in proc_sheets]
                if not rivals:
                    continue
                best_d = max(((scores.get((doc_id, d["sheet"]), 0), d) for d in rivals), key=lambda x: x[0])
                if best_d[0] > best_proc[0]:
                    hits.append({
                        "doc_id": doc_id, "sheet": best_proc[1]["sheet"], "query": q, "tag": tag,
                        "score": round(best_proc[0], 4),
                        "beaten_by": best_d[1]["sheet"],
                        "beaten_score": round(best_d[0], 4),
                        "beaten_topics": best_d[1]["topics"],
                        "title": best_proc[1].get("title") or "",
                    })
    return hits


def accuracy_class_failures(index_db, *, tsv_path=None) -> dict:
    """Residual wrong classes from the 50-page spot-check. Any hit fails the release."""
    boilerplate, false_error, none_tips, none_diagrams, false_parts, none_actions = [], [], [], [], [], []
    for p in iter_searchable_pages(index_db, tsv_path=tsv_path):
        topics = split_topics(p["topics"])
        text = p["text"] or ""
        has_none = TAG_NONE in topics and not any(t in CONTROLLED_TAGS for t in topics)
        if has_none and looks_like_actionable_tip(text):
            none_tips.append(p)
        if has_none and looks_like_callout_diagram(text):
            none_diagrams.append(p)
        if has_none and looks_like_service_action(text):
            none_actions.append(p)
        if TAG_ERROR in topics and (looks_like_warranty_checklist(text) or looks_like_settings_or_temp_table(text) or not looks_like_error_table(text)):
            if TAG_ERROR in topics and not looks_like_error_table(text):
                false_error.append(p)
        if TAG_PARTS in topics and not looks_like_parts_list(text):
            false_parts.append(p)
        flags = {k: p[k] for k in (
            "is_toc", "is_cover", "is_safety", "is_parts", "is_fault_codes",
            "is_troubleshooting", "is_wiring")}
        # Boilerplate-driven: a controlled tag that only survives on FCC/legal wording.
        cleaned = _without_boilerplate(text)
        if cleaned.strip() != (text or "").strip():
            for tag in _controlled_on_page(p["topics"]):
                if tag in (TAG_ERROR, TAG_PARTS):
                    continue  # counted above
                if tag_supported(text, tag, **flags) and not tag_supported(cleaned, tag, **flags):
                    boilerplate.append({**p, "bad_tags": [tag]})
                    break
            # REM on an FCC page is the known case; also catch when full text wouldn't classify as REM
            if TAG_REM in topics and not looks_like_install_procedure(text):
                if not any(x.get("doc_id") == p["doc_id"] and x.get("sheet") == p["sheet"] for x in boilerplate):
                    boilerplate.append({**p, "bad_tags": [TAG_REM]})
    return {
        "boilerplate_tags": boilerplate,
        "false_error_tags": false_error,
        "none_on_tips": none_tips,
        "none_on_diagrams": none_diagrams,
        "none_on_actions": none_actions,
        "false_parts_tags": false_parts,
    }


# v4.20.15 (Chase t1806u / t1807u): a page the v4.20.15 detectors call a wire color code, pinout, wiring drawing,
# harness inspection, block diagram, troubleshooting table or R&I procedure must carry that tag.
V42015_CLASSES = (
    ("unlabeled_wire_colors", TAG_COLOR, "looks_like_wire_color_code"),
    ("unlabeled_pinouts", TAG_PIN, "looks_like_pinout"),
    ("unlabeled_wiring_drawings", TAG_WIR, "looks_like_wiring_drawing"),
    ("unlabeled_harness_checks", TAG_HARNESS, "looks_like_harness_inspection"),
    ("unlabeled_block_diagrams", TAG_BLOCK, "looks_like_block_diagram"),
    ("unlabeled_trouble_tables", TAG_TROUBLE, "looks_like_trouble_table"),
    ("unlabeled_ri_steps", TAG_REM, "looks_like_ri_procedure"),
)


def v42015_unlabeled(index_db, *, tsv_path=None) -> dict:
    out = {name: [] for name, _, _ in V42015_CLASSES}
    for p in iter_searchable_pages(index_db, tsv_path=tsv_path):
        topics = split_topics(p["topics"])
        text = p["text"] or ""
        if p["is_toc"] or p["is_cover"] or TAG_TOC in topics or TAG_COVER in topics or re.search(
                r"table of contents|\.{5,}\s*\d", text, re.I):
            continue
        for name, tag, fn in V42015_CLASSES:
            if tag in topics:
                continue
            if tag == TAG_WIR and TAG_PARTS in topics:
                continue
            if tag == TAG_BLOCK and TAG_WIR in topics:
                continue
            if globals()[fn](text):
                out[name].append(p)
    return out


def title_maker_failures(index_db) -> list:
    """Docs whose title names a library maker that is not in their brand / also_brand (pagefinder.maker_family)."""
    from pagefinder import maker_family, search
    lib = search.Library(index_db)
    return maker_family.title_maker_failures(lib.docs.values())


def release_gate_failures(index_db, *, tsv_path=None) -> dict:
    """The CI / release gate: any unreviewed page or label-vs-text inconsistency fails the release."""
    acc = accuracy_class_failures(index_db, tsv_path=tsv_path)
    return {
        **v42015_unlabeled(index_db, tsv_path=tsv_path),
        "title_names_other_maker": title_maker_failures(index_db),
        "unreviewed": unreviewed_pages(index_db, tsv_path=tsv_path),
        "contradicting": contradicting_labels(index_db, tsv_path=tsv_path),
        "overbroad": overbroad_labels(tsv_path=tsv_path),
        "bundled": bundled_tag_still_present(tsv_path=_tsv_path(tsv_path)),
        **acc,
    }
