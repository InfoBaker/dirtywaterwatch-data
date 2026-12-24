"""The Indiana Department of Environmental Management's spill log rows that name manure or other livestock waste, as
reported farm waste releases -> data/build/events/in-idem-spills-farm.json.

Source (registry in-idem-spills-farm; public, no sign-in)
  IDEM's emergency response page (PAGE) links two workbooks of its spill log, the reports taken by its 24-hour spill
  line under 327 IAC 2-6.1 (a spill to the waters of the state or to soil) and 327 IAC 19-13-4 (a confined feeding
  operation's manure release), with "Other" entries: complaints and referrals.
  - CURRENT (er_spills_report.xlsx): one sheet, one row per incident and receiving water, reported 2010-12-03 to the
    end of the last posted month (29,214 rows to 2026-09-30, Last-Modified 2026-11-02 21:06 GMT, 2,643,929 bytes, on
    2026-12-21). The sheet's name carries the posting date ("ER_Spills_Report_10.01.2026"), so the sheet is found by its
    header (CURRENT_HEADER; the served names carry a leading space and "Public Intake" a trailing one: read stripped).
  - OLD (er_spills_report_old.xlsx): the history to 2010-12-03 (69,374 rows from 1973, Last-Modified 2026-04-29,
    8,152,120 bytes), header OLD_HEADER; a second sheet holds no log. Read for incidents from BACKFILL_FROM (2000-01-01).
  The page states no update rhythm; the current file was posted about a month after the last day it covers.

Reading the workbooks
  A workbook with more than one sheet bearing the log's header, a cell whose shared-string index is not one of the
  workbook's strings, or a cell with no column reference or one past Excel's last column (MAX_COLUMNS) is refused.
  Each workbook is downloaded to a temporary file and read there by the pipeline's standard-library reader of xlsx
  files (ingest/ny_sprtk.py _sheets and _col; shared strings and rows as ingest/mn_mpca_incidents.py bounds them), one
  workbook at a time and one sheet at a time, rows streamed in two passes (the selected rows, then the other rows of
  the selected incidents): only those rows are kept. Its expanded contents
  are bounded before or while they are parsed: the members' stated sizes at most MAX_UNZIPPED bytes in all, at most
  MAX_STRINGS shared strings, MAX_CELL (32,767, Excel's own limit) characters in a cell and MAX_ROWS rows in a sheet.
  A read is refused, and the saved records stay (meta.errors, state files.<file>.last_failure), when the file is not
  a ZIP, passes a bound, has no sheet whose header is the file's header (a re-laid-out file), a column the reader uses
  (FILLED) holds no value or is filled on fewer rows than SHORT_SHARE of the last good read's share, or a date column
  (DATED) holds no readable date or fewer than SHORT_SHARE of the last read's share (cells lost under a kept header), or it holds fewer than SHORT_SHARE (nine tenths) of the rows or of the selected incidents the last
  good read held, or of the incidents saved from it (check_read). A failed check or read stays in every run's output
  (ok false, its reason) until a check of that file succeeds. An incident the newest read of its file no longer lists
  keeps its record, never deleted: raw.no_longer_listed_since (the day of the first read without it) and
  raw.last_seen_in_file (the day of the last read that held it). An incident the file still lists with a material
  this reader does not select keeps its record and its saved rows: raw.material_changed_since.

Selection (fixed rules; select)
  A row is kept when its material (Material; Material Name in the old file) names manure (MANURE: "Manure", "HOG
  MANURE", "manure, dairy", "Turkey Manure Runoff", "POSSIBLE MANURE", "DAIRYmanure", the misspelling "hog maneur")
  or an animal's waste or runoff (ANIMAL_WASTE: "Swine Waste", "HOG WASTE", "Animal Waste", "Dairy Waste", "COW
  WASTE", "CATTLE WASTE", "Bovine Waste", "Cattle Wast", "CHICKEN WASTE", "VEAL WASTE", "HORSE WASTE", "POULTRY
  WASTE", "Dairy Farm Waste Suspecte", "HOG LAGOON WASTE AND STORM WATER", "municipal and animal waste", "Turkey
  Run-Off", "Wastewater (cattle)", "Sewage (cow)", "RUNOFF FROM DAIRY FARM"). The current file writes only "Manure"
  (453 rows, 422 incidents, on 2026-12-21). Left out and counted (meta.left_out): an odour or a burning only
  (ODOUR_ONLY: "manure odor", "MANURE ODOR", "swine manure odor", "Hog Waste odor", "animal waste smell", "odor of
  hog manure", "BURNING MANURE"); dog manure ("DOG manure"); and, never selected, materials that name no manure and no animal's waste:
  carcasses and dead animals ("DEAD ANIMAL WASTE", "Hog Carcass / Waste"), animal parts, fat and blood, processing,
  packing and egg wash water ("Dairy Plant Waste Water"), milk and milk-house or parlor water, silage and silage
  leachate alone, feed, litter alone, slurries, lagoon water with no animal named, "SUSPECT ANIMAL OR HUMAN WASTE",
  "PIGEON WASTE" (the candidates are counted by material in meta.left_out.materials). An old-file row whose Incident
  Date Time (else its Reported Date Time) is before BACKFILL_FROM is left out, counted by year. An old-file row whose
  Spill Type is "Air" reports a release to the air, not to water: left out, counted in meta.left_out.air_release.

Records (one per Incident Number, Spill Number in the old file; event id in-idem-spills-farm:<number>; event_type
farm_release, status "unknown", no end; authority IDEM)
  - The log repeats an incident's row for each receiving water and for each later report (a second Reported Date):
    the rows are kept together in raw.rows as written; the earliest Reported Date is reported_at, the later ones are in
    raw.later_reported. An incident's rows of another material ("CINDER MATERIAL", "Diesel", "Objectionable
    Substance") are kept in raw.other_rows: material lists every material of the incident, the farm ones first, and
    farm.material_as_written the farm ones; times, Spill Type, Receiving Water and the fish count are read from all
    its rows, the amount from its farm rows. The two files number incidents differently (six digits in the current file, nine starting with
    the year in the old); a number found in both is read from the current file (meta.number_in_both).
  - record_kind: agency_record when a row's Spill Type is a reportable spill, a non-reportable spill or an emergency
    (AGENCY_TYPES; in the old file "Spill", "Fish Kill" and "Hazardous"); complaint when it is "Emergency
    Response-Other" or the old file's "Other" (the log's complaints and referrals), and for a type the log does not
    define as a spill record (a blank): raw.record_kind_basis quotes the Spill Type. Then the old file's Material
    Name (material_kind): where every farm material of a spill record says it is alleged or a complaint ("ALLEGED
    MANURE", "manure complaint"), the record is a complaint, the Material Name quoted; where every one says it is
    alleged or only suspected ("Suspected hog manure", "POSSIBLE MANURE", "Animal waste?"), it stays IDEM's record
    and is listed as undecided (raw._record_kind_undecided, meta.record_kind_undecided), the Material Name quoted in
    raw.record_kind_basis. meta.record_kinds counts both kinds. A complaint is listed with no colour and is never
    traced (build/status.py farm_complaint).
  - started_at: the Incident Date (Incident Date Time), raw.started_basis "incident"; reported_at: the Reported Date.
    Both are Excel day numbers with no time zone, IDEM's own log entries. They are read as Indiana's clock,
    America/Indiana/Indianapolis, for every row (which also keeps Indiana's clock without daylight saving time before
    April 2006); raw.time_zone and raw.time_note say so. A clock the spring change skips keeps the standard offset as
    typed, a clock the fall change repeats is the first one. A time is given to the minute (the site's precisions are
    the minute and the day); every incident and report time the log holds with seconds is kept to the second in
    raw.times_to_the_second, and the later reports in raw.later_reported are to the second. A whole day number is a
    date (precision day). Incident Status is the case's state, in raw only; the log gives no end.
  - Receiving Water (receiving): a named water is waterbody_text (the value with IDEM's leading "*" or "@" marks and
    trailing "*" marks dropped; as written in raw.receiving_water), and water_reached stays "not stated": the log has no
    field that says the water was reached. A value that plainly says none (NONE_VALUE: "None", "NONE*", "*NONE
    REPORTED", "None - Documented", "NONE-TO SOIL", "NONE* *NO SPILL*", "No") is water_reached "no" with the field
    quoted, when no row of the incident names a water. Blank, "N/A" and "NA" (with whatever follows: "NA-TO SOIL"),
    "Unknown" and its spellings, a value that begins "None" and goes on to other words ("@ None-By Mississinewa
    River"), and values that name nothing ("**", "?", "#NAME?", "Same", "LOG ONLY", "AIR", "Ground", "**WATER", an
    NRC report number, "Complaint-Referred To Oshwm") are nothing.
  - Quantity: the amount spilled and its units as written (a number the workbook stores as a number without its
    stored ".0"; any other text as it stands, "<10"); a blank or zero amount (the log's empty amount) gives none and
    stays in raw.rows; volume_gal and volume_text when the unit is gallons and the incident's rows give one plain
    number. The old file's Recovered Amount and Recovered Units
    give farm.recovered_as_written the same way; its Contained, Affected Area and Water Supply Affected stay in raw.rows.
  - fish_kill true when the old file's Number Fish Killed is above zero, or its Spill Type is "Fish Kill" (IDEM's own
    filing); raw.fish_kill_basis says which.
  - animal by the shared rule (ingest/ia_dnr_focomp_spills.py animal_of) on the material ("Hog Manure" -> swine,
    "Turkey Manure" -> poultry); the basis names the field.
  - No point, no operation name, no cause and no narrative: the log has none, and those fields stay absent. City,
    County, Zipcode, Spill Location and Source Description stay in raw.rows as written; raw.county places the record
    on the county's list. An old-file row whose State is another state's code (five rows of 2000 to 2010: "OH", "KY",
    with County "Unknown (OH)") keeps that state in raw.state; such a county names no county (raw.county null).

What a run costs (meta.requests)
  One HEAD request for each workbook's Last-Modified once in CHECK_H (20) hours, counted from each attempt; a workbook
  (one GET: 2.6 MB and 8.2 MB) only when its Last-Modified differs from the last good read's or nothing is saved from
  it. Its body is written to a temporary file as it is received and held to MAX_BYTES (a stated Content-Length over
  the limit is refused before the body is read; a body that passes the limit, or ends short of its stated length, is
  dropped). So an hourly run makes no request, one run a day makes 2 (a few hundred bytes), and a run after a new
  posting 3 or 4. At most MAX_REQUESTS (4) a run, one at a time with PAUSE_S between two, directly to www.in.gov with
  no redirect followed.

Run from pipeline/: python -m ingest.in_idem_spills [--at ISO] [--state PATH] [--out PATH] [--current XLSX]
    [--old XLSX]
  --current and --old read saved workbooks instead of the network (tests, replays).
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import requests

import zones
from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, now_iso, read_json, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.ny_sprtk import NS, _col, _sheets

SOURCE_ID = "in-idem-spills-farm"
PAGE = "https://www.in.gov/idem/cleanups/investigation-and-cleanup-programs/emergency-response/"
URLS = {"current": "https://www.in.gov/dA/b72485673a/er_spills_report.xlsx?language_id=1",
        "old": "https://www.in.gov/dA/2c3967e145/er_spills_report_old.xlsx?language_id=1"}
FILES = ("current", "old")
FILE_LABEL = {"current": "the current spill log (from 2010-12-03)", "old": "the spill log to 2010-12-03"}
STATE_PATH = BUILD_DIR / "in-idem-spills-farm-state.json"
AUTHORITY = "Indiana Department of Environmental Management, spill log"
EASTERN_TZ = "America/Indiana/Indianapolis"
CHECK_H = 20                # each workbook's Last-Modified is asked once in this many hours
MAX_BYTES = 60_000_000      # a workbook larger than this is refused (2.6 MB and 8.2 MB on 2026-12-21)
MAX_REQUESTS = 4            # a run's requests: a HEAD and a GET for each workbook
BACKFILL_FROM = "2000-01-01"
SHORT_SHARE = 0.9           # a read with fewer rows, or selected incidents, than this share of the last good read is short
PAUSE_S = 1.0
# the workbook's expanded contents, checked before or while they are parsed (13.6 MB and 57.4 MB of XML, 29,176 and
# 91,895 strings on 2026-12-21); a cell holds at most Excel's own limit of 32,767 characters
MAX_UNZIPPED = 400_000_000
MAX_STRINGS = 2_000_000
MAX_CELL = 32_767
MAX_ROWS = 1_048_576

CURRENT_HEADER = ["Incident Number", "Incident Status", "Incident Date", "Reported Date", "City", "County", "Zipcode",
                  "Spill Location", "Source Description", "Material", "Amt. Spilled", "Units", "Receiving Water",
                  "Spill Type", "Public Intake"]
OLD_HEADER = ["Spill Number", "Incident Date Time", "Reported Date Time", "City", "County", "State", "Zip Code",
              "Spill Location", "Material Name", "Spill Source Description", "Spilled Amount", "Spilled Units",
              "Recovered Amount", "Recovered Units", "Contained", "Receiving Water", "Spill Type", "Affected Area",
              "Number Fish Killed", "Water Supply Affected", "Public Water Intake"]
HEADER = {"current": CURRENT_HEADER, "old": OLD_HEADER}
# each file's column for each thing the reader uses
FIELD = {
    "current": {"number": "Incident Number", "incident": "Incident Date", "reported": "Reported Date",
                "county": "County", "material": "Material", "amount": "Amt. Spilled", "units": "Units",
                "water": "Receiving Water", "type": "Spill Type", "status": "Incident Status"},
    "old": {"number": "Spill Number", "incident": "Incident Date Time", "reported": "Reported Date Time",
            "county": "County", "material": "Material Name", "amount": "Spilled Amount", "units": "Spilled Units",
            "water": "Receiving Water", "type": "Spill Type", "recovered": "Recovered Amount",
            "recovered_units": "Recovered Units", "fish": "Number Fish Killed"},
}
# the columns that must hold values at about the rate of the last good read (a column found empty is a failed read)
NEEDED = ("number", "reported", "county", "material", "type")
# the columns whose fill share, and the dates whose readable share, must stay near the last good read's (a column or a
# date lost under a kept header is a failed read, whatever the rows count): the needed ones, and those the records use
FILLED = NEEDED + ("incident", "water", "amount", "units")
DATED = ("incident", "reported")
MAX_COLUMNS = 16_384        # Excel's own limit (column XFD)
CELL_REF = re.compile(r"([A-Z]{1,3})(\d{1,7})")

MANURE = re.compile(r"manure|\bmaneur\b", re.I)          # "DAIRYmanure" is written as one word
_ANIMAL = (r"hogs?|swine|pigs?|cows?|cattle|bovine|dairy|veal|beef|calf|chickens?|poultry|turkeys?|horses?|goats?|"
           r"sheep|animal|livestock")
_FARM_OF = r"(?:dairy|hog|swine|cattle|turkey|chicken|poultry|livestock)"
ANIMAL_WASTE = re.compile(rf"\b(?<!dead\s)(?:{_ANIMAL})\s+(?:(?:lagoon|farm)\s+)?(?:wastes?|wast|run-?off)\b|"
                          rf"\b(?:waste\s*water|sewage)\s*\((?:cattle|cows?|hogs?|swine)\)|"
                          rf"\brun-?off\s+from\s+(?:an?\s+|the\s+)?{_FARM_OF}\b", re.I)
DOG_MANURE = re.compile(r"\bdog\s+manure\b", re.I)
# the words an odour's material may carry: the animal and the kind of manure, never a verb of release
_ODOUR_WORD = (r"(?:(?:the|a|an|hog|hogs|swine|pig|cow|cattle|dairy|beef|veal|chicken|poultry|turkey|horse|animal|"
               r"livestock|liquid|solid|dry)\s+)")
ODOUR_ONLY = re.compile(rf"^\W*(?:burning\s+{_ODOUR_WORD}?(?:manure|waste)|"
                        rf"(?:odou?rs?|smells?)\s+(?:of|from)\s+{_ODOUR_WORD}{{0,3}}(?:manure|wastes?)|"
                        rf"{_ODOUR_WORD}{{0,3}}(?:manure|wastes?)\s+(?:odou?rs?|smells?))\W*$", re.I)
# a broad net for meta.left_out.materials: the farm-like materials the selection leaves out, counted by material
FARM_LIKE = re.compile(r"manure|maneur|swine|\bhogs?\b|\bpigs?\b|animal|dairy|livestock|cattle|\bcows?\b|poultry|"
                       r"chicken|turkey|lagoon|feedlot|\bc?afo\b|confined\s+feeding|\bmilk|whey|silage|\blitter\b|"
                       r"slurry|\bbarn\b|\bfarm\b|parlor|\bveal\b|\begg|\bhorse|bovine|feces|fecal", re.I)

AGENCY_TYPES = {"Emergency Response-Reportable Spill", "Emergency Response-Non-reportable Spill",
                "Emergency Response-Emergency", "Spill", "Fish Kill", "Hazardous"}
COMPLAINT_TYPES = {"Emergency Response-Other", "Other"}
FISH_KILL_TYPE = "Fish Kill"

# Receiving Water: a value that plainly says none, after IDEM's marks ("*", "@") are dropped
NONE_VALUE = re.compile(r"^(?:no|none(?:\s*-?\s*(?:reported|found|documented|affected|no\s+spill|"
                        r"to\s+(?:soil|pavement|field|roadway|ground)|over\s+application,?\s*soil|rfrd\s+to\s+oshwm))?)$",
                        re.I)
NOTHING_VALUE = re.compile(r"^(?:|n/?a\b.*|none\b.*|unknown|unk|ukn|unknonw|undetermined|undertermined|\?+|#name\?|same|"
                           r"log\s+only|air|ground|water|nrc\s*#?\s*\d+|complaint-referred\s+to\s+oshwm)$", re.I)
GALLONS = {"gallon", "gallons", "gal", "gals", "gal."}
_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
EXCEL_EPOCH = datetime(1899, 12, 30)
EARLIEST = datetime(1950, 1, 1)

TIME_NOTE = ("The spill log gives its Incident Date and Reported Date as Excel day numbers with no time zone. They are "
             "read as Indiana's clock (America/Indiana/Indianapolis), which kept no daylight saving time before "
             "April 2006. The times are given to the minute, with the seconds the log holds in times_to_the_second; "
             "a whole day number is read as a date with no time.")
LIMITS = ("A report to IDEM's spill line or a complaint it logged. The log gives the incident and report times, the "
          "place as written, the material, the amount, a receiving water and the type of entry; it names no operation "
          "and no cause, gives no point, no narrative and no end, and has no field that says the waste reached the "
          "water it names.")


# ---------------------------------------------------------------- the workbook

def cell_text(v) -> str | None:
    """A cell as text: the workbook's escaped characters (_x000D_) decoded, its line breaks kept as "\\n", the ends
    trimmed; None for an empty cell."""
    if v is None:
        return None
    t = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), str(v)).replace("\r\n", "\n").replace("\r", "\n").strip()
    return t or None


def shared_strings(z: zipfile.ZipFile) -> list[str]:
    """The workbook's shared strings, as ingest/ny_sprtk.py _shared_strings reads them, bounded while they are parsed:
    at most MAX_STRINGS strings of at most MAX_CELL characters (ValueError over either)."""
    out = []
    if "xl/sharedStrings.xml" not in z.namelist():
        return out
    with z.open("xl/sharedStrings.xml") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == NS + "si":
                t = "".join(x.text or "" for x in el.iter(NS + "t"))
                if len(t) > MAX_CELL:
                    raise ValueError(f"the spill workbook holds a cell of {len(t)} characters, over the limit of "
                                     f"{MAX_CELL}: not read")
                out.append(t)
                el.clear()
                if len(out) > MAX_STRINGS:
                    raise ValueError(f"the spill workbook holds more than {MAX_STRINGS} shared strings: not read")
    return out


def sheet_rows(z: zipfile.ZipFile, path: str, ss: list[str]):
    """The rows of a sheet as ingest/ny_sprtk.py _rows gives them (rows with no value skipped), every cell bounded to
    MAX_CELL characters and every physical row element counted as it is parsed: ValueError past MAX_ROWS."""
    seen = 0
    with z.open(path) as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag != NS + "row":
                continue
            seen += 1
            if seen > MAX_ROWS:
                raise ValueError(f"the spill workbook's sheet holds more than {MAX_ROWS} rows: not read")
            vals = {}
            for c in el.iter(NS + "c"):
                t, v = c.get("t"), c.find(NS + "v")
                ref = c.get("r")
                m = CELL_REF.fullmatch(ref) if ref is not None else None
                if ref is not None and (not m or _col(m.group(1)) >= MAX_COLUMNS):
                    raise ValueError("the spill workbook has a cell with a column reference past Excel's last column "
                                     "or not a reference: a damaged file, not read")
                if t == "s" and v is not None:
                    k = (v.text or "").strip()
                    if not re.fullmatch(r"[0-9]{1,9}", k) or int(k) >= len(ss):
                        raise ValueError("the spill workbook has a cell whose shared-string index is not one of its "
                                         "strings: a damaged file, not read")
                    val = ss[int(k)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                else:
                    val = v.text if v is not None else None
                if val is not None and len(val) > MAX_CELL:
                    raise ValueError(f"the spill workbook holds a cell of {len(val)} characters, over the limit of "
                                     f"{MAX_CELL}: not read")
                if val is not None and str(val).strip() != "":
                    if not m:
                        raise ValueError("the spill workbook has a cell with a value and no column reference: a "
                                         "damaged file, not read")
                    vals[_col(m.group(1))] = str(val)
            el.clear()
            if vals:
                yield [vals.get(i) for i in range(max(vals) + 1)]


def read_workbook(path, which: str) -> tuple[dict, dict]:
    """({number: {rows, other_rows}}, stats) of the workbook at path (a path or a binary file) for file `which`
    ("current" or "old"): each selected incident's selected rows and its other rows (another material), each row
    {header: text}. Rows are streamed in two passes and only the selected incidents' rows kept. ValueError when
    the file is not an xlsx workbook, a part of it cannot be read (a damaged member, XML cut short), passes a bound or
    has no sheet with the file's header."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise ValueError("the spill workbook is not an xlsx file") from e
    try:
        with z:
            return _read(z, which)
    except (zipfile.BadZipFile, KeyError, SyntaxError, EOFError, zlib.error, IndexError) as e:
        raise ValueError("the spill workbook cannot be read whole: a damaged file, not read") from e


def number_of(v) -> str | None:
    """An incident number as the log writes it ("126363", or a stored "126363.0"), or None for any other value."""
    t = (cell_text(v) or "")
    m = re.fullmatch(r"(\d{1,12})(?:\.0+)?", t)
    return str(int(m.group(1))) if m else None


def select(material: str | None) -> tuple[bool, str | None]:
    """(kept, why left out) of a row's material by the module docstring's rule; why is None for a material that names
    no manure and no animal waste."""
    m = material or ""
    farm = bool(MANURE.search(m) or ANIMAL_WASTE.search(m))
    if not farm:
        return False, None
    if ODOUR_ONLY.match(m):
        return False, "an odour or a burning only"
    if DOG_MANURE.search(m) and not ANIMAL_WASTE.search(m) and not MANURE.search(DOG_MANURE.sub(" ", m)):
        return False, "dog manure"
    return True, None


def _row(values: list, header: list[str]) -> dict:
    return {h: cell_text(values[i]) if i < len(values) else None for i, h in enumerate(header)}


def _read(z: zipfile.ZipFile, which: str) -> tuple[dict, dict]:
    expanded = sum(i.file_size for i in z.infolist())
    if expanded > MAX_UNZIPPED:
        raise ValueError(f"the spill workbook expands to {expanded} bytes, over the limit of {MAX_UNZIPPED}: not read")
    want, fmap = HEADER[which], FIELD[which]
    ss = shared_strings(z)
    stats = {"sheet": None, "rows": 0, "selected_rows": 0, "selected": 0, "other_rows": 0, "no_number": 0,
             "unreadable_dates": 0,
             "filled": {k: 0 for k in FILLED}, "dates_read": {k: 0 for k in DATED},
             "left_out": {"odour_or_burning": 0, "dog_manure": 0, "air_release": 0, "before": {"from": BACKFILL_FROM, "by_year": {},
                                                                              "rows": 0},
                          "materials": {}}}
    kept: dict[str, dict] = {}
    listed: set[str] = set()
    farm_rows: set[int] = set()
    sheet = None
    for name, path in _sheets(z):
        rows = sheet_rows(z, path, ss)
        head = [cell_text(h) for h in next(rows, None) or []]
        while head and head[-1] is None:
            head.pop()
        if head != want:
            rows.close()
            continue
        if sheet is not None:
            rows.close()
            raise ValueError("the spill workbook has more than one sheet with the log's columns: a changed file, not "
                             "read")
        stats["sheet"], sheet = name, path
        lo = stats["left_out"]
        for i, values in enumerate(rows):
            row = _row(values, want)
            num = number_of(row.get(fmap["number"]))
            if num is None:
                stats["no_number"] += 1
                continue
            stats["rows"] += 1
            listed.add(num)
            for k in FILLED:
                if row.get(fmap[k]):
                    stats["filled"][k] += 1
            for k in DATED:
                if _serial(row.get(fmap[k])):
                    stats["dates_read"][k] += 1
            material = row.get(fmap["material"])
            ok, why = select(material)
            if not ok:
                if why == "an odour or a burning only":
                    lo["odour_or_burning"] += 1
                elif why == "dog manure":
                    lo["dog_manure"] += 1
                if FARM_LIKE.search(material or ""):
                    lo["materials"][material] = lo["materials"].get(material, 0) + 1
                continue
            if which == "old":
                day = (excel_day(row.get(fmap["incident"])) or excel_day(row.get(fmap["reported"])))
                if day and day < BACKFILL_FROM:
                    lo["before"]["by_year"][day[:4]] = lo["before"]["by_year"].get(day[:4], 0) + 1
                    lo["before"]["rows"] += 1
                    continue
                if (row.get(fmap["type"]) or "").strip().casefold() == "air":
                    lo["air_release"] += 1      # a release to the air, not to water
                    continue
            if not excel_day(row.get(fmap["reported"])):
                stats["unreadable_dates"] += 1
            stats["selected_rows"] += 1
            kept.setdefault(num, {"rows": [], "other_rows": []})["rows"].append(row)
            farm_rows.add(i)
    if sheet is None:
        raise ValueError("the spill workbook has no sheet with the log's columns: a changed file, not read")
    # the second pass: the other rows of a selected incident (another material, as the log lists it)
    rows = sheet_rows(z, sheet, ss)
    next(rows, None)
    for i, values in enumerate(rows):
        if i in farm_rows:
            continue
        row = _row(values, want)
        num = number_of(row.get(fmap["number"]))
        if num in kept:
            kept[num]["other_rows"].append(row)
            stats["other_rows"] += 1
    lo = stats["left_out"]
    lo["before"]["by_year"] = dict(sorted(lo["before"]["by_year"].items()))
    lo["materials"] = dict(sorted(lo["materials"].items(), key=lambda kv: (-kv[1], kv[0])))
    stats["selected"] = len(kept)
    stats["_listed"] = listed            # every number the file lists (not saved: fold uses it and drops it)
    return kept, stats


# ---------------------------------------------------------------- times

def _serial(v) -> tuple[datetime, bool] | None:
    """(the wall clock, whether it has a time) of an Excel day number ("46293", "46293.415983796294"), to the second;
    None for any other value or a day before 1950."""
    t = (cell_text(v) or "")
    if not re.fullmatch(r"\d{1,6}(?:\.\d+)?", t):
        return None
    try:
        d = Decimal(t)
    except InvalidOperation:
        return None
    days = int(d)
    secs = int(((d - days) * 86400).to_integral_value())
    if secs >= 86400:
        days, secs = days + 1, 0
    try:
        dt = EXCEL_EPOCH + timedelta(days=days, seconds=secs)
    except OverflowError:
        return None
    if dt < EARLIEST:
        return None
    return dt, secs != 0


def excel_day(v) -> str | None:
    """"YYYY-MM-DD" of an Excel day number, or None."""
    s = _serial(v)
    return s[0].strftime("%Y-%m-%d") if s else None


def zone_of(county: str | None = None, state: str = "IN") -> str:
    """The clock the log's times are read on: Indiana's (America/Indiana/Indianapolis) for every row, the county's
    and the row's State aside. The times are IDEM's own log entries, which give no zone."""
    return EASTERN_TZ


def state_of(row: dict) -> str:
    """The row's State in the old file when it is another state's code ("OH", "KY"), else IN."""
    st = (row.get("State") or "").strip().upper()
    return st if re.fullmatch(r"[A-Z]{2}", st) and st in zones.STATE_ZONES else "IN"


def county_of(county: str | None) -> str | None:
    """"<county> County" for the county's list; None for a blank or an "Unknown (OH)" county."""
    c = (county or "").strip()
    return None if not c or re.match(r"unknown\b", c, re.I) else f"{c} County"


def local_time(v, tz_name: str) -> tuple[str | None, str | None]:
    """(ISO with the zone's offset, precision) of an Excel day number read as the zone's wall clock: precision minute
    (seconds dropped) when it has a time, day for a whole day number. A datetime of the zone keeps fold 0: a clock the
    spring change skips keeps the standard offset as typed, one the fall change repeats is the first."""
    s = _serial(v)
    if not s:
        return None, None
    dt, timed = s
    local = dt.replace(second=0, microsecond=0, tzinfo=ZoneInfo(tz_name))
    if not timed:
        return local.replace(hour=0, minute=0).isoformat(), "day"
    return local.isoformat(), "minute"


# ---------------------------------------------------------------- the workbook's checks and the state

def check_read(state: dict, which: str, kept: dict, stats: dict) -> None:
    """ValueError (the saved records stay) when the read of file `which` is short of the last good one: no rows, no
    selected incident, fewer than SHORT_SHARE of its rows or of its selected incidents, fewer selected incidents than
    SHORT_SHARE of those saved from the file and still listed, a column the reader uses (FILLED) empty or with no
    readable date (DATED), or filled, or holding readable dates, on fewer rows than SHORT_SHARE of the last read's
    share."""
    prev = ((state.get("files") or {}).get(which) or {}).get("stats") or {}
    if not stats.get("rows") or not kept:
        raise ValueError("the spill workbook holds no selected rows: a damaged file, the saved records stay")
    if prev.get("rows") and stats["rows"] < SHORT_SHARE * prev["rows"]:
        raise ValueError(f"the spill workbook holds {stats['rows']} rows where the last read held {prev['rows']}: a "
                         "short file, the saved records stay")
    if prev.get("selected") and len(kept) < SHORT_SHARE * prev["selected"]:
        raise ValueError(f"the spill workbook holds {len(kept)} selected incidents where the last read held "
                         f"{prev['selected']}: a short file, the saved records stay")
    saved = [n for n, s in (state.get("incidents") or {}).items() if s.get("file") == which and not s.get("left_file_at")]
    if saved and len(kept) < SHORT_SHARE * len(saved):
        raise ValueError(f"the spill workbook holds {len(kept)} selected incidents where {len(saved)} are saved from "
                         "it: a short file, the saved records stay")
    filled, was = stats.get("filled") or {}, prev.get("filled") or {}
    empty = [FIELD[which][k] for k in FILLED if not filled.get(k)]
    empty += [f"{FIELD[which][k]} (no date the reader can read)" for k in DATED
              if filled.get(k) and not (stats.get("dates_read") or {}).get(k)]
    if empty:
        raise ValueError(f"the spill workbook's columns {', '.join(empty)} hold no value: cells lost, the saved records "
                         "stay")
    if prev.get("rows") and was:
        lost = [FIELD[which][k] for k in FILLED if was.get(k) and
                filled.get(k, 0) / stats["rows"] < SHORT_SHARE * was[k] / prev["rows"]]
        dates, dwas = stats.get("dates_read") or {}, prev.get("dates_read") or {}
        lost += [f"{FIELD[which][k]} (dates the reader can read)" for k in DATED if dwas.get(k) and
                 dates.get(k, 0) / stats["rows"] < SHORT_SHARE * dwas[k] / prev["rows"]]
        if lost:
            raise ValueError(f"the spill workbook's columns {', '.join(lost)} are filled on fewer rows than the last "
                             "read's: cells lost, the saved records stay")
    # the selected rows against the saved ones, column by column (a measure that needs no counters of the last read)
    fmap = FIELD[which]
    old_rows = [r for n, x in (state.get("incidents") or {}).items() if x.get("file") == which
                and not x.get("left_file_at") for r in x.get("rows") or []]
    new_rows = [r for got in kept.values() for r in got["rows"]]
    if old_rows and new_rows:
        def share(rows, k, dated=False):
            return sum(1 for r in rows if (_serial(r.get(fmap[k])) if dated else r.get(fmap[k]))) / len(rows)
        lost = [fmap[k] for k in FILLED if share(new_rows, k) < SHORT_SHARE * share(old_rows, k)]
        lost += [f"{fmap[k]} (dates the reader can read)" for k in DATED
                 if share(new_rows, k, True) < SHORT_SHARE * share(old_rows, k, True)]
        if lost:
            raise ValueError(f"the spill workbook's selected rows fill the columns {', '.join(lost)} on fewer rows "
                             "than the saved rows do: cells lost, the saved records stay")


def fold(state: dict, which: str, kept: dict, stats: dict, head: dict, at: str) -> None:
    """Merge a good read of file `which` into state (check_read first): each selected incident's rows replace its saved
    rows; an incident saved from the file that the file no longer lists keeps its record (left_file_at); one it still
    lists with a material not selected keeps its record and rows (material_changed_at)."""
    listed = stats.pop("_listed", set())
    check_read(state, which, kept, stats)
    inc = state.setdefault("incidents", {})
    both = 0
    for num, got in kept.items():
        s = inc.get(num)
        if s and s.get("file") != which:
            both += 1
            if s.get("file") == "current":
                continue            # a number in both files: the current file's rows stand
            s = None
        if s is None:
            s = inc[num] = {"file": which, "first_seen_at": at}
        s["rows"] = got["rows"]
        s["other_rows"] = got["other_rows"]
        s["last_in_file_at"] = at
        s.pop("left_file_at", None)
        s.pop("material_changed_at", None)
    for num, s in inc.items():
        if s.get("file") != which or num in kept:
            continue
        if num in listed:
            s.setdefault("material_changed_at", at)
            s["last_in_file_at"] = at
            s.pop("left_file_at", None)
        elif not s.get("left_file_at"):
            s["left_file_at"] = at
    stats["number_in_both"] = both
    f = state.setdefault("files", {}).setdefault(which, {})
    f.pop("last_failure", None)
    f.update({k: v for k, v in head.items() if v is not None})
    f["read_at"] = at
    f["stats"] = stats


# ---------------------------------------------------------------- the network

def _take(counter: Requests) -> None:
    if not counter.take():
        raise ValueError("the run's request budget is spent")


def head_workbook(url: str, counter: Requests, session=None) -> dict:
    """{last_modified, etag, content_length} of a workbook by one HEAD request, counted; a redirect or an answer with
    no Last-Modified is a failed read."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).head(url, headers=HEADERS, timeout=(20, 60), allow_redirects=False)
    if r.is_redirect:
        raise ValueError("the workbook's address answered with a redirect")
    r.raise_for_status()
    lm = (r.headers.get("Last-Modified") or "").strip()
    if not lm:
        raise ValueError("the workbook's address gave no Last-Modified")
    try:
        size = int(r.headers.get("Content-Length") or 0) or None
    except (TypeError, ValueError):
        size = None
    return {"last_modified": lm, "etag": (r.headers.get("ETag") or "").strip() or None, "content_length": size}


def download_workbook(url: str, counter: Requests, dest: Path, session=None) -> int:
    """A workbook by one GET, counted, written to dest as it is received and held to MAX_BYTES: a stated
    Content-Length over the limit is refused before the body is read; a body that passes the limit, ends short of its
    stated length or is not a ZIP is dropped. Returns the bytes written. ValueError on any of these."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).get(url, headers=HEADERS, timeout=(20, 300), stream=True, allow_redirects=False)
    try:
        if r.is_redirect:
            raise ValueError("the workbook's address answered with a redirect")
        r.raise_for_status()
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > MAX_BYTES:
            raise ValueError(f"the workbook states {stated} bytes, over the limit of {MAX_BYTES}: not read")
        n = 0
        with open(dest, "wb") as f:
            for piece in r.iter_content(1 << 20):
                n += len(piece)
                if n > MAX_BYTES:
                    raise ValueError(f"the workbook passed the limit of {MAX_BYTES} bytes: dropped")
                f.write(piece)
        if stated and n != stated:
            raise ValueError(f"the workbook ended after {n} of its {stated} bytes: dropped")
        with open(dest, "rb") as f:
            if f.read(2) != b"PK":
                raise ValueError("the workbook's address did not answer with an xlsx file")
        return n
    finally:
        r.close()


# ---------------------------------------------------------------- the record's rules

def receiving(v: str | None) -> tuple[str, str | None]:
    """("name", the water's name) | ("none", None) | ("nothing", None) of a Receiving Water value (module docstring)."""
    t = " ".join((v or "").split())
    core = re.sub(r"^[\s*@]+|[\s*-]+$", "", t)
    plain = " ".join(core.replace("*", " ").split())
    if NONE_VALUE.match(plain):
        return "none", None
    if NOTHING_VALUE.match(plain):
        return "nothing", None
    return "name", core


def number(v: str) -> str | None:
    """An amount as the log gives it, every digit kept, without a trailing ".0" ("5000.0" -> "5000"); None when it is
    not a number above zero."""
    try:
        d = Decimal((v or "").replace(",", "").strip())
    except InvalidOperation:
        return None
    if not d.is_finite() or d <= 0:
        return None
    return format(d.to_integral_value(), "f") if d == d.to_integral_value() else format(d.normalize(), "f")


ZERO = re.compile(r"^0+(?:\.0*)?$")


def amounts(rows: list[dict], amount_key: str, unit_key: str) -> list[tuple[str, str]]:
    """The distinct (amount, units) of the rows, in row order: a number the workbook stores as a number without its
    stored ".0" ("5000.0" -> "5000"; "1.50" and "0010" stay), any other text as written ("1,500", "<10"); an empty amount and a zero (the
    log's empty amount; the cell stays in raw.rows) give none."""
    out = []
    for r in rows:
        t = " ".join((r.get(amount_key) or "").split())
        if not t or ZERO.match(t):
            continue
        pair = (re.sub(r"(?<=\d)\.0$", "", t), (r.get(unit_key) or "").strip())   # a stored number's ".0" only
        if pair not in out:
            out.append(pair)
    return out


def written(pairs: list[tuple[str, str]]) -> str:
    return "; ".join(f"{n} {u}".strip() for n, u in pairs)


def quantity(rows: list[dict], fmap: dict) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of an incident's rows (module docstring); {} with no amount."""
    got = amounts(rows, fmap["amount"], fmap["units"])
    if not got:
        return {}
    out = {"quantity_as_written": written(got)}
    plain = number(got[0][0]) if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", got[0][0]) else None
    if len(got) == 1 and plain and got[0][1].lower() in GALLONS:
        d = Decimal(plain)
        whole = d == d.to_integral_value()
        out["volume_gal"] = int(d) if whole else float(d)
        out["volume_text"] = (f"{int(d):,}" if whole else f"{d.normalize():,f}") + (" gallon" if d == 1 else " gallons")
    return out


def record_kind(types: list[str]) -> tuple[str, str]:
    """(record_kind, basis) from the incident's Spill Type values (module docstring)."""
    quoted = ", ".join(f'"{t}"' for t in types) or "blank"
    if any(t in AGENCY_TYPES for t in types):
        return "agency_record", f"the spill log's Spill Type: {quoted}, IDEM's record of a spill"
    if types and all(t in COMPLAINT_TYPES for t in types):
        return "complaint", f"the spill log's Spill Type: {quoted}, the log's entry for a complaint or a referral"
    return "complaint", (f"the spill log's Spill Type: {quoted}, which the log does not give as a record of a spill; "
                         "listed as a complaint")


# The old file's Material Name sometimes says whose account the row is: an allegation or a complaint IDEM logged
# ("ALLEGED MANURE", "MANURE (ALLEGED)", "manure complaint"), or a material only suspected ("Suspected hog manure",
# "POSSIBLE MANURE", "UNKNOWN MAY BE MANURE", "Animal waste?"). A denial up to two words before either word is none
# ("MANURE NO  COMPLAINT", "Manure, not a complaint", "MANURE - NON-COMPLAINT", "Manure (not alleged)").
ALLEGED_WORD = re.compile(r"\balleg\w*|\bcomplain\w*", re.I)
ALLEGED_DENIED = re.compile(r"\b(?:no|not|non|never|without)\b[\s-]*(?:[\w'-]+\s+){0,2}$", re.I)


def alleged(m: str | None) -> bool:
    """Whether a Material Name holds an allegation or complaint word that no denial reaches (the comment above)."""
    return any(not ALLEGED_DENIED.search(m[:x.start()]) for x in ALLEGED_WORD.finditer(m or ""))
SUSPECTED = re.compile(r"\bsuspect\w*|\bpossibl[ey]\b|\bmay\s+be\b|\bmaybe\b|\bprobabl[ey]\b|\bunconfirmed\b|\?", re.I)


def material_kind(kind: str, basis: str, materials: list[str], types: list[str] = ()) -> tuple[str, str, str | None]:
    """(record_kind, basis, undecided) after the Material Name's own words (comment above), for an incident the Spill
    Type gives as IDEM's record of a spill: every farm material an allegation or a complaint is a complaint; every one
    an allegation or only suspected keeps IDEM's record, undecided (the log does not say who suspects it); any other
    keeps the kind as it is. undecided: the reason, else None."""
    if kind != "agency_record" or not materials:
        return kind, basis, None
    quoted = ", ".join(f'"{m}"' for m in materials)
    if all(alleged(m) for m in materials):
        typed = ", ".join(f'"{t}"' for t in types)
        return "complaint", (f"the spill log's Material Name: {quoted}, an allegation or a complaint IDEM logged"
                             + (f" under the Spill Type {typed}" if typed else "")), None
    if all(alleged(m) or SUSPECTED.search(m) for m in materials):
        return kind, f"{basis}; the Material Name gives the material as suspected: {quoted}", (
            "the Material Name gives the material as suspected and the log does not say who suspects it")
    return kind, basis, None


def _times(rows: list[dict], fmap: dict, tz_name: str) -> dict:
    inc = sorted({v for v in (r.get(fmap["incident"]) for r in rows) if _serial(v)}, key=lambda v: _serial(v)[0])
    rep = sorted({v for v in (r.get(fmap["reported"]) for r in rows) if _serial(v)}, key=lambda v: _serial(v)[0])
    started, sp = local_time(inc[0], tz_name) if inc else (None, None)
    reported, rp = local_time(rep[0], tz_name) if rep else (None, None)
    later = [to_the_second(v, tz_name) for v in rep[1:]]
    seconds = {}
    for key, vals in (("incident", inc), ("reported", rep)):
        got = [to_the_second(v, tz_name) for v in vals if _serial(v)[0].second]
        if got:
            seconds[key] = got
    return {"started": started, "sp": sp, "reported": reported, "rp": rp, "later": list(dict.fromkeys(later)),
            "incidents": len(inc), "seconds": seconds}


def to_the_second(v, tz_name: str) -> str:
    """An Excel day number as the zone's wall clock to the second (a whole day number: the date at midnight)."""
    dt, _ = _serial(v)
    return dt.replace(tzinfo=ZoneInfo(tz_name)).isoformat()


def make_record(num: str, saved: dict, wb: dict, at: str) -> dict:
    """The farm_release record of a saved incident (module docstring)."""
    which = saved.get("file") or "current"
    fmap = FIELD[which]
    rows = list(saved.get("rows") or [])
    others = list(saved.get("other_rows") or [])
    every = rows + others
    first = rows[0] if rows else {}
    county = first.get(fmap["county"])
    state = state_of(first)
    tz_name = zone_of(county, state)
    t = _times(every, fmap, tz_name)
    materials = list(dict.fromkeys(r.get(fmap["material"]) for r in rows if r.get(fmap["material"])))
    farm_material = "; ".join(materials) or None
    material = "; ".join(dict.fromkeys(materials + [r.get(fmap["material"]) for r in others
                                                     if r.get(fmap["material"])])) or None
    types = list(dict.fromkeys((r.get(fmap["type"]) or "").strip() for r in every
                               if (r.get(fmap["type"]) or "").strip()))
    kind, kind_basis = record_kind(types)
    kind, kind_basis, undecided = material_kind(kind, kind_basis, materials, types)
    waters = list(dict.fromkeys(r.get(fmap["water"]) for r in every if r.get(fmap["water"])))
    named, nones = [], []
    for w in waters:
        k, name = receiving(w)
        if k == "name":
            named.append(name)
        elif k == "none":
            nones.append(w)
    animal, basis = S.animal_of(farm_material, None, None, [])
    farm = {"record_kind": kind, "animal": animal, "water_reached": "not stated"}
    if farm_material:
        farm["material_as_written"] = farm_material
    if basis:
        farm["animal_basis"] = basis.replace("the material", f"the spill log's {fmap['material']}", 1)
    q = quantity(rows, fmap)
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    raw = {"incident_number": num, "file": FILE_LABEL[which], "state": state,
           "county": county_of(county), "spill_type": "; ".join(types) or None,
           "record_kind_basis": kind_basis, "receiving_water": "; ".join(waters) or None,
           "rows": [{k: v for k, v in r.items() if v is not None} for r in rows], "time_zone": tz_name,
           "time_note": TIME_NOTE, "limits": LIMITS,
           "date_basis": (f"{fmap['incident']}, the time of the incident, and {fmap['reported']}, the time IDEM took "
                          "the report; the log gives no end"),
           "workbook": {"last_modified": wb.get("last_modified")}, "_read_at": saved.get("last_in_file_at") or at}
    if others:
        raw["other_rows"] = [{k: v for k, v in r.items() if v is not None} for r in others]
    if undecided:
        raw["_record_kind_undecided"] = undecided
    if which == "current":
        statuses = list(dict.fromkeys(r.get(fmap["status"]) for r in every if r.get(fmap["status"])))
        raw["incident_status"] = "; ".join(statuses) or None
    if t["started"]:
        raw["started_basis"] = "incident"
    if t["reported"]:
        raw["reported_precision"] = t["rp"]
    if t["seconds"]:
        raw["times_to_the_second"] = t["seconds"]
    if t["incidents"] > 1:
        raw["incident_date_note"] = f"the incident's rows give more than one {fmap['incident']}: the earliest is used"
    if t["later"]:
        raw["later_reported"] = t["later"]
    if named:
        raw["receiving_water_note"] = ("the spill log's Receiving Water names this water; the log has no field that "
                                       "says whether the waste reached it")
    elif nones:
        farm["water_reached"] = "no"
        farm["water_reached_words"] = "; ".join(f'Receiving Water: "{w}"' for w in nones)
        raw["_no_water_reason"] = "the spill log's Receiving Water reads " + ", ".join(f'"{w}"' for w in nones)
    if which == "old":
        rec_amt = amounts(rows, fmap["recovered"], fmap["recovered_units"])
        if rec_amt:
            farm["recovered_as_written"] = written(rec_amt)
        fish = [n for n in (number(r.get(fmap["fish"]) or "") for r in every) if n]
        why = []
        if fish:
            why.append(f"Number Fish Killed: {', '.join(dict.fromkeys(fish))}")
        if FISH_KILL_TYPE in types:
            why.append(f'Spill Type: "{FISH_KILL_TYPE}"')
        if why:
            farm["fish_kill"] = True
            raw["fish_kill_basis"] = "the spill log's " + "; ".join(why)
    if saved.get("left_file_at"):
        # an incident gone from its file keeps its record: no longer listed since the first read without it
        raw["_not_in_file_since"] = saved["left_file_at"]
        raw["no_longer_listed_since"] = saved["left_file_at"][:10]
        raw["last_seen_in_file"] = (saved.get("last_in_file_at") or "")[:10] or None
    if saved.get("material_changed_at"):
        raw["material_changed_since"] = saved["material_changed_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=num, event_type="farm_release", status="unknown",
                 waterbody_text="; ".join(dict.fromkeys(named)) or None, lat=None, lon=None,
                 started_at=t["started"], ended_at=None, time_precision=t["sp"] or t["rp"], reported_at=t["reported"],
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_in_file_at") or at,
                 material=material, volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag="unknown", authority=AUTHORITY, source_url=URLS[which], raw=raw,
                 parse_error=None if (t["started"] or t["reported"]) else "no date the reader can read", farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved incident, newest report first."""
    files = state.get("files") or {}
    out = [make_record(n, s, files.get(s.get("file") or "current") or {}, at)
           for n, s in (state.get("incidents") or {}).items()]
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    counts = {"records": len(out),
              "complaints": sum(1 for r in out if r["farm"]["record_kind"] == "complaint"),
              "record_kinds": {k: sum(1 for r in out if r["farm"]["record_kind"] == k)
                               for k in ("agency_record", "complaint")},
              "record_kind_undecided": sorted(r["source_record_id"] for r in out
                                              if r["raw"].get("_record_kind_undecided")),
              "named_water": sum(1 for r in out if r.get("waterbody_text")),
              "no_water": sum(1 for r in out if r["farm"]["water_reached"] == "no"),
              "fish_kill": sum(1 for r in out if r["farm"].get("fish_kill")),
              "by_file": {w: sum(1 for s in (state.get("incidents") or {}).values() if s.get("file") == w)
                          for w in FILES}}
    return out, counts


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def run_file(state: dict, which: str, at: str, counter: Requests, saved_file: str | None, offline: bool,
             session=None) -> tuple[str, int | None]:
    """(note, bytes) of one workbook's turn this run (module docstring); ValueError and the transport's errors on a
    failed check or read."""
    f = state.setdefault("files", {}).setdefault(which, {})
    if offline:
        if not saved_file:
            return "not read (no saved file)", None
        kept, stats = read_workbook(saved_file, which)
        fold(state, which, kept, stats, {"last_modified": "saved file"}, at)
        return "read (saved file)", None
    if _hours_since(f.get("checked_at"), at) < CHECK_H:
        return "not due", None
    f["checked_at"] = at                # the attempt: a check that fails is tried again after the interval
    head = head_workbook(URLS[which], counter, session)
    has_saved = any(s.get("file") == which for s in (state.get("incidents") or {}).values())
    if head["last_modified"] == f.get("last_modified") and has_saved and f.get("stats"):
        f.pop("last_failure", None)
        return f"unchanged, Last-Modified {head['last_modified']}", None
    fd, tmp = tempfile.mkstemp(prefix="in-idem-", suffix=".xlsx")
    os.close(fd)
    try:
        size = download_workbook(URLS[which], counter, Path(tmp), session)
        kept, stats = read_workbook(tmp, which)
    finally:
        Path(tmp).unlink(missing_ok=True)
    fold(state, which, kept, stats, head, at)
    return f"read, Last-Modified {head['last_modified']}", size


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    saved = {w: _arg(argv, f"--{w}") for w in FILES}
    offline = any(saved.values())
    state = read_json(state_path, {}) or {}
    counter, errors, notes, sizes = Requests(MAX_REQUESTS), [], {}, {}
    for which in FILES:
        try:
            notes[which], sizes[which] = run_file(state, which, at, counter, saved[which], offline, session)
        except (requests.RequestException, ValueError, OSError) as e:
            notes[which] = "failed"
            errors.append(f"{which} workbook: {error_text(e)}")
            state.setdefault("files", {}).setdefault(which, {})["last_failure"] = {"at": at, "reason": error_text(e)}
    for which in FILES:
        lf = ((state.get("files") or {}).get(which) or {}).get("last_failure")
        if lf and notes.get(which) != "failed":
            # a failed check stays in every run's output until a check of that file succeeds
            errors.append(f"{which} workbook: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check "
                          f"is due {CHECK_H} hours after it")
    write_json(state_path, state)
    recs, counts = records(state, at)
    files = state.get("files") or {}
    inc = state.get("incidents") or {}
    meta = {"registry_ids": [SOURCE_ID], "page": PAGE, "urls": URLS, "requests": counter.made,
            "request_budget": MAX_REQUESTS, "bytes": sizes,
            "files": {w: {"note": notes.get(w), **{k: v for k, v in (files.get(w) or {}).items() if k != "stats"}}
                      for w in FILES},
            "file_counts": {w: {k: v for k, v in ((files.get(w) or {}).get("stats") or {}).items() if k != "left_out"}
                            for w in FILES},
            "left_out": {w: ((files.get(w) or {}).get("stats") or {}).get("left_out") for w in FILES},
            "incidents_saved": len(inc), **counts, "backfill_from": BACKFILL_FROM,
            "not_in_file": sorted((n for n, s in inc.items() if s.get("left_file_at")), key=int),
            "material_changed": sorted((n for n, s in inc.items() if s.get("material_changed_at")), key=int),
            "time_reading": f"Indiana's clock ({EASTERN_TZ}) for every row",
            "errors": errors[:5],
            "cadence": f"each workbook's Last-Modified once in {CHECK_H} hours (one HEAD request each), a workbook when "
                       "it changes (one GET)"}
    if not inc:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no workbook read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: current {notes.get('current')}, old {notes.get('old')}; {len(recs)} records, "
          f"{counts['complaints']} complaints; {counter.made} requests")
    return 0 if inc else 1


if __name__ == "__main__":
    sys.exit(main())
