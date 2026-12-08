"""TDEC's Sewer Overflow event report, the per-event copy of record behind TDEC's Events Report (a helper and a table
builder for data/sources/tn-tdec-events-report.yaml; not a feed).

The form: MyTDEC Forms' "NPDES Sewer Overflow/Release/ByPass/Upset Event Report" (version 1.x to 2025, 2.0 since),
filed by the permittee within five days of the event (Tenn. Comp. R. & Regs. 0400-40-05-.07(2)(o)) and kept in TDEC's
Document Viewer (classId SewerOF; POST /docview_api/publicDoc/search, GET /docview_api/publicDoc/download/{Id}). TDEC
stamps each PDF "Copy Of Record". One document holds one or more events ("Sewer Overflow Event (k of n)"); some
documents are ZIP files of the form and its photographs. For each event the form gives:
  - Location: the filer's own point ("36.611016442329216,-87.46236352298837", from the form's map pin or typed);
  - Date Event Began / Approximate Time Event Began, Date Event Ended / Approximate Time Event Ended (version 2.0;
    version 1.x gives the start date and the duration only), Duration (Hours);
  - Est. Volume (Gallons), Type of Event (TDEC's label, as in the table), Street, City;
  - Did this event reach Waters of the State? Yes or No (version 1.x and 2.0);
  - Name of Receiving Water, asked only when the answer is Yes: the name TDEC's DWR Waterbodies Spatial Tool gives for a
    waterbody segment, with the segment's id ("Little West Fork from West Fork Red River to Fort Campbell STP outfall
    (TN05130206034_1000)"), or the filer's own words.

What is read here (parse_document, parse_lines): those fields, as written and as values (the point as decimal degrees,
the times as a 24-hour clock), per event. pypdf's layout mode keeps each label above its answer, so a label's answer
is the lines between it and the next label (the plain mode moves a page's radio answers away from their questions).

The receiving water (receiving_water): a segment name is "<water> from <place> to <place>", "<water> on <river>",
"<water> ... Ecoregion ...": the segment's own water is the part before those words (the bounds name other waters: the
Little West Fork's segment runs from the West Fork Red River, which the sewage did not enter there). "Misc tribs to X"
is TDEC's segment of X's small tributaries and stays as written; the status build reads it as X, the water they reach.
The words as given and the segment id are kept.

The point (read_point, point_problem): read as written, never repaired (no sign added, no axes swapped, no minutes of
60 or more carried over); a value out of range, or a point outside Tennessee's boundary (the union of its counties'
Census outlines, data/reference/tn-counties.json), is not used, and the record keeps the words and the reason. A point
in another county than TDEC's row names is used and noted.

Matching (match_events): the table gives no id, so each form event is tied to a row by the row's permit, the day the
event began, the street, TDEC's type and the volume, one each way (a row takes at most one event and an event at most
one row). Resubmissions of one event (the same permit, day, street, type and volume in two documents) are one event:
the later submission is kept. Rows and events that nothing tells apart (TDEC's repeats with equal or missing volumes)
are left unmatched as ambiguous and counted: a wrong match is worse than none.

The table (data/reference/tn-tdec-sewerof.json, written by scripts/tn_tdec_sewerof.py) holds per matched row: the
point as the form gives it (decision 57: a table built before 2026-12-07 holds it to three decimals until it is built
again, scripts/tn_tdec_sewerof.py --table-only), the water text as given (an index into its list of waters), the times, the answer
"reached water", the document id and k of n. The reader (tn_sewerof_join, a post hook of the events block) adds them
to the record; see apply_entry for the fields.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from common import DATA_DIR

TABLE = DATA_DIR / "reference" / "tn-tdec-sewerof.json"
TABLE_FORMAT = "dww-tn-sewerof/1"
SEARCH_URL = "https://tdec.tn.gov/docview_api/publicDoc/search"
DOWNLOAD_URL = "https://tdec.tn.gov/docview_api/publicDoc/download/{id}"
VIEWER_URL = "https://tdec.tn.gov/document-viewer/search/dwr/SewerOF"
MAX_BYTES = 1_500_000          # a larger document (a ZIP of photographs) is not read
MAX_PAGES = 60
ZIP_FORM_MAX = 1_500_000       # the form PDF inside a ZIP is read only up to this size
FORM_MEMBER = re.compile(r"^[A-Z0-9]{3}-[A-Z0-9]{4}-[A-Z0-9]{5}-v\d+\.pdf$")   # MyTDEC's submission id: HQS-30MR-4B1DV

EVENT = re.compile(r"^Sewer Overflow Event \((\d+) of (\d+)\)$")
FOOTER = re.compile(r"^\d{1,2}\s*/\s*\d{1,2}/\d{4}\s+\d{1,2}:\d{2}:\d{2}\s*[AP]M\s+Page \d+ of \d+$")
END = re.compile(r"^(Agreements and Signature\(s\)|SUBMISSION AGREEMENTS|Submission Agreements)$")
BOILERPLATE = re.compile(
    r"^(If you need help identifying receiving waterbodies.*|locate the waterbody\..*|can copy the Source_FeatureID.*|"
    r"paste it in the Receiving Water Name below\.|DWR Waterbodies Spatial Tool|"
    r"PLEASE LOOKUP WATERBODY USING MAPPING TOOL)$")
# the form's questions, by the key this module gives each answer (both form versions)
LABELS = {
    "Type of Event": "type",
    "Did the event occur during wet weather?": "wet_weather",
    "Is this an event that may endanger human health or the environment?": "endanger",
    "Select the potential health or environmental impact(s) for the event": "impacts",
    "Date Event Began": "began_date",
    "Approximate Time Event Began": "began_time",
    "Date Event Ended": "ended_date",
    "Approximate Time Event Ended": "ended_time",
    "Duration (Hours)": "duration_hours",
    "Location": "location",
    "State": "state",
    "City": "city",
    "Street Address": "street_address",
    "Structure/Component ID": "structure_id",
    "Structure/Component": "structure",
    "Other - Please Specify": "structure_other",
    "Describe Structure/Component": "structure_text",
    "Next Down Stream Pump Station": "next_pump_station",
    "Est. Volume (Gallons)": "volume_gal",
    "Identify the method used to quantify the discharge amount or rate.": "volume_method",
    "Did this event reach Waters of the State?": "reached_water",
    "Name of Receiving Water": "receiving_water",
    "Cause(s) of Event": "cause",
    "Primary Cause of Event": "cause",
    "Describe Cause of Event": "cause_text",
    "Corrective Action(s) Taken (select all that apply)": "action",
    "Primary Corrective Action Taken": "action",
    "Describe Corrective Action(s) Taken": "action_text",
    "Describe Corrective Action Taken": "action_text",
    "Select the type of treatment at the location of the event. (select all that apply)": "treatment",
    "Photos": "photos",
    "Comment": "comment",
    "Notes": "notes",
    "Has a separate initial notification of non-compliance been submitted? i.e. the 24 hour notification?":
        "initial_notice",
}
DOC_LABELS = {"Permit Number": "permit", "Permittee Name": "permittee", "Facility Name": "facility"}
VERSION = re.compile(r"^version\s+(\d+(?:\.\d+)*)$", re.I)
SUBMISSION = re.compile(r"^\(Submission #:\s*([A-Z0-9-]+),\s*version\s*(\d+)\)$")
SUBMITTED = re.compile(r"^Submitted\s+(\d{1,2}/\d{1,2}/\d{4})\b")
SEGMENT_ID = re.compile(r"\(?\b(TN\d{11,12}T?_\d{4})\b\)?")
# words that end a segment's own water in TDEC's segment names
SEGMENT_BOUND = re.compile(r"(?:^|\s+)(?:from|on|along|near|Ecoregion|below|above|between|at)\s+|\s*\(", re.I)
# a note TDEC's staff add to a form after it is filed ("NOTE (CREATED) The name of the receiving water ... Created on
# 7/15/2026 10:14 AM by ..."; "CORRECTION REQUEST (CORRECTED) Confirm Event Type ... Created on ... by ...", with the
# filer's replies after it): not the filer's answer, so it ends the answer it follows
STAFF_NOTE = re.compile(r"^(?:NOTE|CORRECTION REQUEST) \((?:CREATED|EDITED|UPDATED|CORRECTED|APPROVED)\)", re.I)
# the same header run into an answer by a reader that did not know it (events the backfill kept before 2026-12-07)
# (only with its "Created on <date>" line after it, so a filer's own words are never cut)
STAFF_NOTE_IN = re.compile(r"\s*\b(?:NOTE|CORRECTION REQUEST) \((?:CREATED|EDITED|UPDATED|CORRECTED|APPROVED)\)"
                           r"(?=.*?\b(?:Created|Edited|Updated) on \d{1,2}/\d{1,2}/\d{4}\b).*\Z", re.S)
NOTE_END = re.compile(r"\b(?:Created|Edited|Updated) on \d{1,2}/\d{1,2}/\d{4}\b", re.I)
PORTION = re.compile(r"^(?:the\s+)?(?:Tennessee|TN)\s+portion\s+of\s+", re.I)
TRIBS = re.compile(r"^(?:misc\.?|miscellaneous)\s+tribs?\.?\s+to\s+|^unnamed\s+tribs?\.?\s+(?:to|of)\s+", re.I)
GENERIC_ONLY = re.compile(r"^(?:(?:misc\.?|miscellaneous|unnamed|un-named|tribs?\.?|tributar(?:y|ies)|to|of|the)\s*)+$",
                          re.I)
CLOCK = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?$|^(\d{1,2}):(\d{2})$", re.I)
DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
NUMBER = re.compile(r"^-?\d[\d,]*(?:\.\d+)?$")
DECIMAL_PAIR = re.compile(r"^\s*\(?\s*(-?\d{1,3}\.\d+)\s*[,; ]\s*(-?\d{1,3}\.\d+)\s*\)?\s*$")
# the form's map pin then the address it shows ("36.2779,-86.6239 101 Wilmington Ct." or "35.45,-86.78 401 Woodside Ave,
# Lewisburg, TN 37091, USA"): the pair is read as written and the address is left in location_as_written
DECIMAL_PAIR_THEN_TEXT = re.compile(r"^\s*\(?\s*(-?\d{1,3}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)\s*\)?[\s,]+(?=.*[A-Za-z])\S")
DMS = re.compile(r"(\d{1,3})\s*[°d]\s*(\d{1,2})\s*['m]\s*(\d{1,2}(?:\.\d+)?)?\s*(?:\"|''|s)?\s*([NSEW])?", re.I)
# Tennessee's extent with a margin of about 5 km: a quick first test before the county outlines (point_problem)
TN_BOX = (34.93, -90.36, 36.73, -81.60)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").replace("\u00a0", " ")).strip()


def form_bytes(content: bytes, allow_zip: bool = False) -> tuple[bytes | None, str | None]:
    """(the form PDF, why not) of a document: the PDF itself, or, with allow_zip (a file already on disk), the form
    inside a ZIP (the member named by MyTDEC's submission id, "HQR-CFKZ-94RN8-v1.pdf"), read only up to ZIP_FORM_MAX;
    None and the reason otherwise."""
    if content[:4] == b"%PDF":
        return content, None
    if content[:2] != b"PK":
        return None, "not a PDF or a ZIP"
    if not allow_zip:
        return None, "a ZIP (not opened)"
    try:
        z = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile:
        return None, "a ZIP that cannot be opened"
    forms = [i for i in z.infolist() if FORM_MEMBER.match(i.filename.rsplit("/", 1)[-1])]
    if len(forms) != 1:
        return None, f"a ZIP with {len(forms)} form PDFs"
    if forms[0].file_size > ZIP_FORM_MAX:
        return None, "the ZIP's form PDF is larger than the cap"
    return z.read(forms[0]), None


def form_lines(content: bytes) -> tuple[list[str], int]:
    """(lines, pages pypdf could not read): each page's text in pypdf's layout mode, spaces made plain, page footers,
    blank lines and the form's help text left out."""
    import logging
    import pypdf
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = pypdf.PdfReader(io.BytesIO(content))
    lines, bad = [], 0
    for i, page in enumerate(reader.pages):
        if i >= MAX_PAGES:
            break
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except Exception:       # noqa: BLE001 - one unreadable page never stops the document; it is counted
            bad += 1
            continue
        lines += clean_lines(text)
    return lines, bad


def clean_lines(text: str) -> list[str]:
    """A page's text as lines, spaces made plain, with page footers, blank lines and the form's help text left out."""
    out = []
    for line in str(text or "").splitlines():
        line = _norm(line)
        if line and not FOOTER.match(line) and not BOILERPLATE.match(line):
            out.append(line)
    return out


def _join_wrapped(lines: list[str]) -> list[str]:
    """A question the layout wraps over two lines ("... i.e. the 24 hour" / "notification?") as one line."""
    out, i = [], 0
    while i < len(lines):
        if i + 1 < len(lines) and f"{lines[i]} {lines[i + 1]}" in LABELS and lines[i] not in LABELS:
            out.append(f"{lines[i]} {lines[i + 1]}")
            i += 2
        else:
            out.append(lines[i])
            i += 1
    return out


def parse_lines(lines: list[str]) -> dict:
    """The document's fields and its events from form_lines' lines (or a text excerpt split into lines)."""
    lines = _join_wrapped([_norm(x) for x in lines if _norm(x)])
    doc: dict = {"form_version": None, "submission_id": None, "submission_version": None, "submitted": None,
                 "permit": None, "permittee": None, "facility": None, "events": []}
    i = 0
    # the header: version, submission, then Permit Number / Permittee Name / Facility Name with the answer below
    while i < len(lines) and not EVENT.match(lines[i]):
        line = lines[i]
        m = VERSION.match(line)
        if m and not doc["form_version"]:
            doc["form_version"] = m.group(1)
        m = SUBMISSION.match(line)
        if m:
            doc["submission_id"], doc["submission_version"] = m.group(1), int(m.group(2))
        m = SUBMITTED.match(line)
        if m:
            doc["submitted"] = _date(m.group(1))
        if line in DOC_LABELS and i + 1 < len(lines) and not doc[DOC_LABELS[line]]:
            nxt = lines[i + 1]
            if nxt not in DOC_LABELS and nxt not in LABELS and not EVENT.match(nxt):
                doc[DOC_LABELS[line]] = nxt
        i += 1
    current, key, in_note, note_head = None, None, False, False
    for line in lines[i:]:
        m = EVENT.match(line)
        if m:
            current = {"k": int(m.group(1)), "n": int(m.group(2)), "street": None, "answers": {}}
            doc["events"].append(current)
            key, in_note = None, False
            continue
        if current is None:
            continue
        if END.match(line):
            current, key = None, None
            continue
        if line.startswith("Street:") and current["street"] is None and not current["answers"]:
            current["street"] = _norm(line[len("Street:"):]) or None
            continue
        if STAFF_NOTE.match(line):
            # TDEC's note on a field: "NOTE (CREATED)", the field's label, the note, "Created on ... by ..."
            key = "staff_note"
            current["answers"].setdefault(key, [])
            in_note = note_head = True
            continue
        if in_note:
            head, note_head = note_head, False
            if line in LABELS and head:     # each note's first line may be the field it is about, a second note's too
                current["answers"]["staff_note"].append(f"[{line}]")
                continue
            if line not in LABELS:
                current["answers"]["staff_note"].append(line)
                if NOTE_END.search(line):
                    in_note, key = False, None
                continue
            in_note = False             # a question after the note's text, with no "Created on" line: the note ended
        if line in LABELS:
            key = LABELS[line]
            current["answers"].setdefault(key, [])
            continue
        if key is not None:
            current["answers"][key].append(line)
    doc["events"] = [_event(e) for e in doc["events"]]
    return doc


def without_staff_notes(ev: dict) -> dict:
    """An event as _event gives it, with a staff note that an earlier reader ran into the Type of Event or Location
    answer cut off (STAFF_NOTE_IN), and a Location so cut read again; anything else as it was."""
    out = dict(ev)
    for key in ("type_as_written", "location_as_written"):
        v = out.get(key)
        if isinstance(v, str) and STAFF_NOTE_IN.search(v):
            out[key] = STAFF_NOTE_IN.sub("", v).strip() or None
            if key == "location_as_written":
                pt, why = read_point(out[key])
                out["lat"], out["lon"] = (pt[0], pt[1]) if pt else (None, None)
                out["point_problem"] = why if not pt else point_problem(pt[0], pt[1])
    return out


def with_point_read_again(ev: dict) -> dict:
    """An event saved with no point whose Location read_point now reads (a reader before 2026-12-08 refused the map pin
    followed by its address): the point as read_point gives it; any other event as it was."""
    if ev.get("lat") is not None or not isinstance(ev.get("location_as_written"), str):
        return ev
    pt, why = read_point(ev["location_as_written"])
    if not pt:
        return ev
    return {**ev, "lat": pt[0], "lon": pt[1], "point_form": pt[2], "point_problem": point_problem(pt[0], pt[1])}


def _one(answers: dict, key: str) -> str | None:
    v = answers.get(key) or []
    v = [x for x in v if x != "NONE PROVIDED"]
    return " ".join(v) if v else None


def _event(e: dict) -> dict:
    a = e["answers"]
    out = {"k": e["k"], "n": e["n"], "street": e["street"], "staff_note": _one(a, "staff_note")}
    for key in ("type", "wet_weather", "began_date", "began_time", "ended_date", "ended_time", "duration_hours",
                "location", "city", "street_address", "structure_id", "structure", "volume_gal", "reached_water",
                "receiving_water"):
        out[key + "_as_written"] = _one(a, key)
    out["began_date"] = _date(out["began_date_as_written"])
    out["ended_date"] = _date(out["ended_date_as_written"])
    out["began_time"] = clock(out["began_time_as_written"])
    out["ended_time"] = clock(out["ended_time_as_written"])
    out["duration_hours"] = _number(out["duration_hours_as_written"])
    out["volume_gal"] = _number(out["volume_gal_as_written"])
    pt, why = read_point(out["location_as_written"])
    out["lat"], out["lon"] = (pt[0], pt[1]) if pt else (None, None)
    out["point_form"] = pt[2] if pt else None
    out["point_problem"] = why if not pt else point_problem(pt[0], pt[1])
    rw = (out["reached_water_as_written"] or "").strip().lower()
    out["reached_water"] = True if rw == "yes" else False if rw == "no" else None
    water = receiving_water(out["receiving_water_as_written"])
    out.update({"water_as_given": water["as_given"], "segment_id": water["segment_id"], "water_name": water["name"],
                "water_why": water["why"]})
    return out


def _date(text: str | None) -> str | None:
    m = DATE.match(_norm(text)) if text else None
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date().isoformat()
    except ValueError:
        return None


def _number(text: str | None) -> float | None:
    t = _norm(text).replace(" ", "") if text else ""
    if not NUMBER.match(t):
        return None
    v = float(t.replace(",", ""))
    return int(v) if v.is_integer() else v


def clock(text: str | None) -> str | None:
    """A time of day as written ("01:30 pm", "1 PM", "13:30") as "HH:MM", or None."""
    m = CLOCK.match(_norm(text)) if text else None
    if not m:
        return None
    if m.group(3):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= h <= 12 or mi > 59:
            return None
        h = h % 12 + (12 if m.group(3).lower() == "p" else 0)
    else:
        h, mi = int(m.group(4)), int(m.group(5))
        if h > 23 or mi > 59:
            return None
    return f"{h:02d}:{mi:02d}"


def read_point(text: str | None) -> tuple[tuple[float, float, str] | None, str | None]:
    """((lat, lon, form), None) for the form's Location as decimal degrees, or (None, why): a decimal pair "lat,lon"
    ("decimal"; also a comma pair followed by the address the form's map shows, "decimal" too, the text kept as written),
    or degrees, minutes and seconds with N/S and E/W ("dms"; west and south negative). The pair is taken in
    the form's own order (latitude first) and never repaired: no sign added, no axes swapped, no minutes of 60 or more
    carried into the degree; a value out of range gives no point (and a point outside Tennessee is refused by
    point_problem)."""
    t = _norm(text)
    if not t:
        return None, "no Location given"
    m = DECIMAL_PAIR.match(t) or DECIMAL_PAIR_THEN_TEXT.match(t)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if abs(lat) > 90 or abs(lon) > 180:
            return None, "the Location's degrees are out of range"
        return (lat, lon, "decimal"), None
    parts = DMS.findall(t)
    if len(parts) == 2 and all(p[3] for p in parts):
        if parts[0][3].upper() not in "NS" or parts[1][3].upper() not in "EW":
            return None, "the Location's degrees, minutes and seconds are not latitude then longitude"
        vals = []
        for (d, mi, sec, hemi), top in zip(parts, (90, 180)):
            if int(mi) >= 60 or (sec and float(sec) >= 60):
                return None, "the Location's minutes or seconds are 60 or more"
            v = int(d) + int(mi) / 60 + (float(sec) if sec else 0) / 3600
            if v > top:
                return None, "the Location's degrees are out of range"
            vals.append(-v if hemi.upper() in "SW" else v)
        return (vals[0], vals[1], "dms"), None
    return None, "the Location is not a pair of coordinates"


def parse_point(text: str | None) -> tuple[float, float, str] | None:
    """(lat, lon, form) of the form's Location, or None (read_point says why)."""
    return read_point(text)[0]


@lru_cache(maxsize=1)
def _counties() -> list:
    """Tennessee's counties (data/reference/tn-counties.json, the Census Bureau's TIGERweb outlines), each with its
    box and a prepared outline: the state is their union."""
    from shapely.prepared import prep
    from ingest.tn_transforms import _tn_counties
    return [(name, g.bounds, prep(g)) for name, g in _tn_counties()]


def tn_county(lat, lon) -> str | None:
    """The Tennessee county a point lies in ("Davidson County"), or None: the point lies outside Tennessee."""
    if lat is None or lon is None:
        return None
    from shapely.geometry import Point
    p = Point(float(lon), float(lat))
    for name, (x0, y0, x1, y1), outline in _counties():
        if x0 <= lon <= x1 and y0 <= lat <= y1 and outline.covers(p):
            return name
    return None


def point_problem(lat, lon) -> str | None:
    """Why a parsed point is not used as a source point (zero, or outside Tennessee's boundary: the union of its
    counties' Census outlines), or None."""
    if lat is None or lon is None:
        return "no point"
    if abs(lat) < 1e-9 or abs(lon) < 1e-9:
        return "the point is zero"
    s, w, n, e = TN_BOX
    if not (s <= lat <= n and w <= lon <= e) or tn_county(lat, lon) is None:
        return "the point lies outside Tennessee"
    return None


def receiving_water(text: str | None) -> dict:
    """{"as_given", "segment_id", "name", "why"}: the Name of Receiving Water as written, TDEC's segment id in it, and
    the segment's own water (the words before the segment's bounds), or the filer's words when they name no segment."""
    t = _norm(text)
    out = {"as_given": t or None, "segment_id": None, "name": None, "why": None}
    if not t:
        return out
    ids = SEGMENT_ID.findall(t)
    if ids:
        out["segment_id"] = ids[-1]
    body = _norm(SEGMENT_ID.sub(" ", t)).strip(" ,;-")
    if not ids:
        out["name"] = body or None
        out["why"] = "the filer's words (no TDEC segment id)"
        return out
    name = PORTION.sub("", body)
    trib = TRIBS.match(name)
    head, rest = (name[:trib.end()], name[trib.end():]) if trib else ("", name)
    cut = SEGMENT_BOUND.search(rest)
    own = _norm(head + (rest[:cut.start()] if cut else rest))
    if trib and own == _norm(head):          # "Unnamed Trib to from Trace Creek ...": the tributary's water is lost
        own = None
    if own and (len(re.sub(r"[^A-Za-z]", "", own)) < 3 or GENERIC_ONLY.match(own)):
        own = None          # a name cut short in the form's list ("J (TN05130203003_1000)"), or only "Misc"
    out["name"] = own or None
    out["why"] = (f"TDEC's segment {out['segment_id']}: the segment's own water is {own}" if own and own != body
                  else f"TDEC's segment {out['segment_id']}" if own else
                  f"TDEC's segment {out['segment_id']} names no water before its bounds")
    return out


def parse_document(content: bytes, allow_zip: bool = False) -> dict:
    """The document's fields and events, with "read" (True, or the reason it could not be read). A ZIP is opened only
    with allow_zip (a file already on disk); the backfill never opens one it was sent."""
    pdf, why = form_bytes(content, allow_zip)
    if pdf is None:
        return {"read": why, "events": []}
    try:
        lines, bad = form_lines(pdf)
    except Exception as e:  # noqa: BLE001 - a PDF pypdf cannot open is a document not read, with the reason
        return {"read": f"pypdf could not open it ({type(e).__name__})", "events": []}
    doc = parse_lines(lines)
    doc["pages_not_read"] = bad
    doc["from_zip"] = content[:2] == b"PK"
    doc["read"] = True if doc["events"] else "no event block found"
    return doc


# ---------------------------------------------------------------- matching form events to the table's rows

STREET_WORDS = {"street": "st", "road": "rd", "avenue": "ave", "drive": "dr", "lane": "ln", "court": "ct",
                "boulevard": "blvd", "highway": "hwy", "pike": "pk", "pk": "pk", "place": "pl", "circle": "cir",
                "parkway": "pkwy", "north": "n", "south": "s", "east": "e", "west": "w", "terrace": "ter",
                "trail": "trl", "way": "way", "hollow": "holw", "mount": "mt", "mountain": "mtn"}


def street_key(text: str | None) -> list[str]:
    """The words of a street address, lower case, abbreviated alike ("Drakewood Drive" and "drakewood dr")."""
    words = re.findall(r"[a-z0-9]+", str(text or "").lower())
    return [STREET_WORDS.get(w, w) for w in words]


def street_score(a: str | None, b: str | None) -> float:
    """How alike two addresses are: 1.0 the same words, else the share of the shorter one's words in the other
    (a house number counts as a word: two addresses on one street differ by it)."""
    ka, kb = street_key(a), street_key(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    sa, sb = set(ka), set(kb)
    num_a = {w for w in sa if w.isdigit()}
    num_b = {w for w in sb if w.isdigit()}
    if num_a and num_b and not (num_a & num_b):
        return 0.0          # different house numbers: another place on the street
    return len(sa & sb) / min(len(sa), len(sb)) * 0.9


def type_key(text: str | None) -> str:
    return re.sub(r"[^a-z]", "", str(text or "").lower())


def record_permit(rec: dict) -> str:
    raw = rec.get("raw") or {}
    return str(rec.get("npdes_permit") or raw.get("state_permit") or (raw.get("row") or {}).get("permit_no") or "")\
        .strip().upper()


def record_day(rec: dict) -> str | None:
    s = rec.get("started_at")
    return s[:10] if isinstance(s, str) and len(s) >= 10 else None


def record_street(rec: dict) -> str | None:
    return ((rec.get("raw") or {}).get("row") or {}).get("event_address")


def pair_score(rec: dict, ev: dict) -> float | None:
    """The match score of a row and a form event of the same permit, or None when they cannot be one event (another
    day, or another street when both give one)."""
    if record_day(rec) != ev.get("began_date"):
        return None
    street = street_score(record_street(rec), ev.get("street") or ev.get("street_address_as_written"))
    if record_street(rec) and (ev.get("street") or ev.get("street_address_as_written")) and street < 0.5:
        return None
    score = 1.0 + street
    if type_key((rec.get("raw") or {}).get("_source_type")) == type_key(ev.get("type_as_written")):
        score += 0.5
    vol = rec.get("volume_gal")
    if vol is not None and ev.get("volume_gal") is not None and float(vol) == float(ev["volume_gal"]):
        score += 0.25
    return score


def same_event(a: dict, b: dict) -> bool:
    """Two form events of two documents that are one event filed twice: the same day, street, type and volume (two
    such events in one document are two events: Portland's form of 2026-11-09 lists 115 Demase St twice, with two
    points, and TDEC's table has two rows)."""
    if a.get("doc_id") == b.get("doc_id"):
        return False
    return (a.get("began_date") == b.get("began_date") and street_key(a.get("street")) == street_key(b.get("street"))
            and type_key(a.get("type_as_written")) == type_key(b.get("type_as_written"))
            and a.get("volume_gal") == b.get("volume_gal"))


def _submission_order(ev: dict) -> tuple:
    return (ev.get("submitted") or "", ev.get("doc_date") or "", ev.get("submission_version") or 0,
            ev.get("doc_id") or "")


def collapse_resubmissions(events: list[dict]) -> tuple[list[dict], list[dict]]:
    """(kept, replaced): of form events filed twice (same_event), the latest submission is kept."""
    kept: list[dict] = []
    replaced: list[dict] = []
    for ev in sorted(events, key=_submission_order, reverse=True):
        twin = next((k for k in kept if k.get("permit") == ev.get("permit") and same_event(k, ev)), None)
        if twin is not None:
            replaced.append({**ev, "replaced_by": twin.get("doc_id")})
        else:
            kept.append(ev)
    return kept, replaced


def _basis(rec: dict, ev: dict) -> str:
    parts = ["permit", "start day"]
    if street_score(record_street(rec), ev.get("street")) >= 0.5:
        parts.append("street")
    if type_key((rec.get("raw") or {}).get("_source_type")) == type_key(ev.get("type_as_written")):
        parts.append("type")
    vol = rec.get("volume_gal")
    if vol is not None and ev.get("volume_gal") is not None and float(vol) == float(ev["volume_gal"]):
        parts.append("volume")
    return ", ".join(parts)


def match_events(records: list[dict], events: list[dict]) -> dict:
    """{"pairs": [(record, event, basis)], "records_unmatched", "events_unmatched", "ambiguous", "replaced"}: rows and
    form events (each event with "permit", "doc_id", "submitted") tied one each way, best score first (pair_score).
    Where the best score ties, the rows and events that tie with each other form a block, and the whole block is left
    unmatched as ambiguous: TDEC's repeats of one street and day (id~2 ...) pair with their form events only where
    their volumes tell them apart (the score counts an equal volume)."""
    events, replaced = collapse_resubmissions(events)
    by_permit: dict[str, list[int]] = {}
    for ei, ev in enumerate(events):
        by_permit.setdefault(str(ev.get("permit") or "").upper(), []).append(ei)
    scores: dict[tuple[int, int], float] = {}
    for ri, rec in enumerate(records):
        for ei in by_permit.get(record_permit(rec), []):
            s = pair_score(rec, events[ei])
            if s is not None:
                scores[(ri, ei)] = s
    used_r: set[int] = set()
    used_e: set[int] = set()
    pairs, ambiguous = [], []
    while True:
        avail = sorted(((s, ri, ei) for (ri, ei), s in scores.items() if ri not in used_r and ei not in used_e),
                       key=lambda x: (-x[0], x[1], x[2]))
        if not avail:
            break
        s, ri, ei = avail[0]
        top = [(r, e) for sc, r, e in avail if sc == s]
        rows, evs = {ri}, {ei}
        grown = True
        while grown:                    # the rows and events tied at this score with the block, transitively
            grown = False
            for r, e in top:
                if (r in rows) != (e in evs):
                    rows.add(r)
                    evs.add(e)
                    grown = True
        if len(rows) == 1 and len(evs) == 1:
            used_r.add(ri)
            used_e.add(ei)
            pairs.append((records[ri], events[ei], _basis(records[ri], events[ei])))
            continue
        # nothing tells these rows and events apart (an equal volume counts in the score, so a tie means the volumes
        # are equal, missing or match none): which event belongs to which row is not known, and a wrong match is
        # worse than none
        ambiguous.append({"records": sorted(str(records[r].get("source_record_id")) for r in rows),
                          "events": sorted(f"{events[e].get('doc_id')}#{events[e].get('k')}" for e in evs),
                          "why": f"{len(rows)} rows and {len(evs)} form events score alike"})
        used_r |= rows
        used_e |= evs
    amb_r = {r for a in ambiguous for r in a["records"]}
    amb_e = {e for a in ambiguous for e in a["events"]}
    return {"pairs": pairs,
            "records_unmatched": [r for i, r in enumerate(records)
                                  if i not in used_r and str(r.get("source_record_id")) not in amb_r],
            "events_unmatched": [e for i, e in enumerate(events)
                                 if i not in used_e and f"{e.get('doc_id')}#{e.get('k')}" not in amb_e],
            "ambiguous": ambiguous, "replaced": replaced}


# ---------------------------------------------------------------- the table and the reader's join

def record_key(source_record_id: str) -> str:
    """The table's key for a row: the first 12 hex digits of the SHA-1 of its source_record_id (the block's id)."""
    return hashlib.sha1(source_record_id.encode()).hexdigest()[:12]


def table_entry(ev: dict, waters: list[str]) -> list:
    """One table row: [lat, lon, water index or None, start "HH:MM" or None, end or None, reached 1/0/None,
    document id, k, n], and a tenth element {"as_written", "why"} only when the form's Location gave no point that is
    used (read_point, point_problem). The point is the form's, as read (decision 57); the end is "HH:MM" on the start day or
    "YYYY-MM-DDTHH:MM"; reached is None where the form did not ask."""
    problem = ev.get("point_problem") if "point_problem" in ev else (
        read_point(ev.get("location_as_written"))[1] if ev.get("lat") is None else None)
    if not problem and ev.get("lat") is not None:
        problem = point_problem(ev.get("lat"), ev.get("lon"))
    ok = not problem and ev.get("lat") is not None
    lat = ev["lat"] if ok else None
    lon = ev["lon"] if ok else None
    widx = None
    if ev.get("water_as_given"):
        if ev["water_as_given"] not in waters:
            waters.append(ev["water_as_given"])
        widx = waters.index(ev["water_as_given"])
    end = None
    if ev.get("ended_date") and ev.get("ended_time"):
        end = ev["ended_time"] if ev["ended_date"] == ev.get("began_date") else f"{ev['ended_date']}T{ev['ended_time']}"
    reached = 1 if ev.get("reached_water") is True else 0 if ev.get("reached_water") is False else None
    row = [lat, lon, widx, ev.get("began_time"), end, reached, (ev.get("doc_id") or "").strip("{}").upper(),
           ev.get("k"), ev.get("n")]
    if not ok and ev.get("location_as_written"):
        row.append({"as_written": ev["location_as_written"], "why": problem or "no point"})
    return row


@lru_cache(maxsize=1)
def load_table() -> dict:
    if not TABLE.exists():
        return {"rows": {}, "waters": []}
    doc = json.loads(TABLE.read_text())
    if doc.get("format") != TABLE_FORMAT:
        return {"rows": {}, "waters": []}
    return doc


POINT_BASIS = ("Location: the operator's own coordinates on its Sewer Overflow event report to TDEC (the copy of "
               "record).")
FORM_NAME = "TDEC Sewer Overflow event report (MyTDEC Forms, copy of record)"


def _local(day: str, hhmm: str, tz: ZoneInfo) -> datetime | None:
    try:
        y, mo, d = (int(x) for x in day.split("-"))
        h, mi = (int(x) for x in hhmm.split(":"))
        return datetime(y, mo, d, h, mi, tzinfo=tz)
    except (ValueError, AttributeError):
        return None


def apply_entry(rec: dict, row: list, waters: list[str]) -> None:
    """Add a table row's fields to a record of the events report, keeping TDEC's table words as they are (raw.row and
    the record's own fields from it stay; what the form adds is said in raw):
      - the point: lat/lon as the table gives them, coord_source "source", raw._place_from_operator_coords (place tier 1,
        method operator_coordinates, its basis), so the status build may place it by the operator's point;
      - waterbody_text: the segment's own water (receiving_water), the words as given in raw._water_text_as_given,
        the segment id in raw.tdec_segment_id;
      - started_at / ended_at at the form's approximate time of day, time_precision "minute", with raw._basis;
      - raw.reached_water from the form's answer (False: raw._no_water_reason quotes it), raw._reached_water_basis;
      - raw.copy_of_record: the document id, k of n, the form's name and its address."""
    from zones import CENTRAL
    raw = rec.setdefault("raw", {})
    lat, lon, widx, start, end, reached, doc_id, k, n, refused = (list(row) + [None] * 10)[:10]
    raw["copy_of_record"] = {"document_id": doc_id, "event": f"{k} of {n}" if k and n else None, "form": FORM_NAME,
                             "url": DOWNLOAD_URL.format(id="{" + doc_id + "}") if doc_id else None}
    if lat is not None and lon is not None:
        rec.update(lat=lat, lon=lon, coord_source="source", coord_precision_m=None)
        raw["_place_from_operator_coords"] = {
            "place_tier": 1, "place_method": "operator_coordinates", "place_basis": POINT_BASIS,
            "place_precision_m": None, "source_field": "Location", "source_document": doc_id}
        county = tn_county(lat, lon)
        if county and raw.get("county") and county != raw["county"]:
            # reported, not refused: TDEC's county may be the permit's, and a collection system can cross a line
            raw["_point_county_note"] = f"the operator's point lies in {county}; TDEC's row gives {raw['county']}"
    elif isinstance(refused, dict):
        raw["_location_as_written"] = refused.get("as_written")
        raw["_place_coords_rejected"] = refused.get("why")
    if widx is not None and 0 <= widx < len(waters):
        given = waters[widx]
        water = receiving_water(given)
        raw["_water_text_as_given"] = given
        if water["segment_id"]:
            raw["tdec_segment_id"] = water["segment_id"]
        if water["why"]:
            raw["_water_text_why"] = water["why"]
        if water["name"]:
            rec["waterbody_text"] = water["name"]
            (raw.get("_water") or {}).pop("why_none", None)
            if raw.get("_water") == {}:
                raw.pop("_water")
    tz = ZoneInfo(raw.get("time_zone") or CENTRAL)
    day = (rec.get("started_at") or "")[:10]
    basis = raw.setdefault("_basis", {})
    if start and day:
        t = _local(day, start, tz)
        if t is not None:
            raw["_started_day_as_given"] = rec.get("started_at")
            rec["started_at"] = t.isoformat()
            rec["time_precision"] = "minute"
            basis["started_at"] = (f"the day TDEC's table gives, at the approximate time the operator's report gives "
                                   f"({start})")
    if end and day:
        t = _local(day, end, tz) if len(end) == 5 else _local(end[:10], end[11:16], tz)
        s = datetime.fromisoformat(rec["started_at"]) if rec.get("started_at") else None
        if t is not None and (s is None or t >= s):
            raw["_ended_as_given_by_table"] = rec.get("ended_at")
            rec["ended_at"] = t.isoformat()
            raw["ended_at_precision"] = "minute"
            basis["ended_at"] = (f"the date and approximate time the operator's report gives for the end "
                                 f"({t.strftime('%Y-%m-%d %H:%M')})")
            rec["status"] = "ended"
    if reached == 1:
        if raw.get("reached_water") is False:
            # TDEC's type says a release reached no water; the operator's own form says it did: shown (err on the
            # side of safety), with both kept
            raw["_type_said_no_water"] = raw.pop("_no_water_reason", None)
        raw["reached_water"] = True
        raw["_reached_water_basis"] = ("the operator's report answers “Did this event reach Waters of the "
                                       "State?” Yes")
    elif reached == 0:
        raw["reached_water"] = False
        raw["_no_water_reason"] = ("the operator's report to TDEC answers “Did this event reach Waters of the "
                                   "State?” No")
        raw["_reached_water_basis"] = raw["_no_water_reason"]


def tn_sewerof_join(records: list[dict], ctx=None) -> dict:
    """The events block's post hook: each record whose key is in the table gets the operator's form fields
    (apply_entry); counted in the run's duplicates stats as sewerof_*."""
    table = load_table()
    rows, waters = table.get("rows") or {}, table.get("waters") or []
    n = {"sewerof_joined": 0, "sewerof_points": 0, "sewerof_points_refused": 0, "sewerof_point_in_other_county": 0}
    for rec in records:
        sid = rec.get("source_record_id")
        row = rows.get(record_key(sid)) if sid else None
        if not row:
            continue
        apply_entry(rec, row, waters)
        n["sewerof_joined"] += 1
        raw = rec.get("raw") or {}
        if rec.get("coord_source") == "source":
            n["sewerof_points"] += 1
        if raw.get("_place_coords_rejected"):
            n["sewerof_points_refused"] += 1
        if raw.get("_point_county_note"):
            n["sewerof_point_in_other_county"] += 1
    return n
