"""Calls to the Pollution Emergency Alerting System (PEAS) hotline of Michigan's Department of Environment, Great Lakes,
and Energy (EGLE) whose material is manure or other livestock waste, as farm waste complaints
-> data/build/events/mi-egle-peas-farm.json.

Source
  EGLE's workbook of the calls logged by the PEAS hotline since 1987 (Historical-PEAS-Data.xlsx, registry
  mi-egle-peas-farm), linked from EGLE's spill and release reporting questions page ("We offer historical PEAS data
  dating back to 1987", read 2026-12-21). No sign-in. EGLE replaces the file irregularly: on 2026-12-21 it was the file
  of 2026-09-23 (Last-Modified 2026-09-23 19:45:10 GMT, 12,163,844 bytes), whose newest call was taken on 2026-09-22,
  so the log is posted some months behind. Two sheets: "Sheet2", a pivot table of one office's counts (not read), and
  "PEAS Data All" (SHEET), one row per material of a call, 17 columns (HEADER), 73,091 rows on 2026-09-23. A row gives
  the call's date and time, the incident number, the date and time the caller said it occurred, the district office,
  the dispatcher, the street address, city or township and county, the material released as the caller described it
  (free text, often "<material>/<amount>"), the water body named (free text), the lead division and the EGLE staff
  member. It has no narrative, no point, no responsible party, no cause and no case status.

What a row is
  Anyone may call the hotline: an operator meeting a reporting duty, a neighbour, a county. The log holds each call as
  the dispatcher took it, and no field records what EGLE found. So every record is a complaint (farm.record_kind
  "complaint"): listed as the log gives it, never coloured and never traced (build/status.py farm_complaint).

Reading the workbook
  The workbook is read by the pipeline's standard-library reader of xlsx files (ingest/ny_sprtk.py _sheets, _col), from
  a file on disk, the rows as a stream: only the selected rows are kept. Its expanded contents are bounded before or
  while they are parsed: the members' stated sizes at most MAX_UNZIPPED bytes in all, at most MAX_STRINGS shared
  strings, MAX_CELL (32,767, Excel's own limit) characters in a cell and MAX_ROWS rows. A read is refused, and the saved
  records stay (meta.errors, state workbook.last_failure), when the workbook is not a ZIP, passes a bound, lacks the
  SHEET sheet, a cell has no readable reference (a column past MAX_COLUMNS) or names a shared string that is not
  there, its header is not HEADER, a column the reader uses (NEEDED_COLUMNS) holds no value or is filled on fewer
  rows than SHORT_SHARE (nine tenths) of the last good read's share, it holds fewer than SHORT_SHARE of the rows or of
  the selected rows the last good read held or the saved records number, or its newest call is older than the last good
  read's (check_read). A file a few rows shorter than the last good read is taken. A failed check or read stays in
  every run's output (ok false, its reason) until a check succeeds. A row the newest workbook no longer holds keeps its
  record, never deleted: raw.no_longer_listed_since (the day of the first read without it) and raw.last_seen_in_file
  (the day of the last read that held it). A saved row that the workbook still holds but whose material the rules
  below no longer select is withdrawn (meta.withdrawn).

Selection (fixed rules on the material text, never a model; material_class)
  Rows whose call was taken on or after BACKFILL_FROM (2000-01-01) are read; older rows are counted by year in
  meta.left_out.before. Each material text that names a farm word is put in one of five classes; class 1 is kept and the
  other four are left out and counted in meta.left_out.by_class:
  1. farm_release: manure, in any of the log's spellings ("manure", "manuer", "manuere", "manurer", "manoure",
     "maniure"), alone or with an animal or a state ("liquid manure", "liquid cow manure", "pig manure", "horse manure",
     "chicken manure", "turkey manure", "dairy manure"); a farm animal's waste, feces, excrement, droppings, urine,
     slurry or litter ("animal waste", "livestock waste", "cattle waste", "cow waste", "hog waste", "pig feces", "horse
     excrement", "turkey droppings", "chicken fecal matter", "pig slurry", "dairy farm waste", "waste from cows");
     barn flushings; milking parlor waste ("milking parlor clean out", "milk parlor waste"); runoff from a dairy farm;
     silage leachate ("leachate from silage"); lagoon waste or lagoon water; sewage from cattle and farm sewage;
     "cattle/horse contaminated water".
  2. cafo_named: a concentrated animal feeding operation named with no material ("cafos", "cafo's", "reporting cafo",
     "cafo report", "cafo sewage"): a report about a feeding operation, not a release.
  3. odor_or_air: a farm material named with an odor, a smell, an emission, ammonia, burning or smoke ("manure odor",
     "burning manure", "ammonia release from manure", "smells like manure"), or an odor from hogs, pigs, cattle, a dairy,
     livestock, a lagoon or a feeding operation ("odor from hogs", "pig odor", "hog smell/4,000 hogs", "odor from
     lagoon", "cafo emissions"): a release to the air. A material that also names gallons, a spill or runoff stays in
     class 1 ("manure odor/5,000 gallons").
  4. milk: milk with no manure ("milk", "raw milk", "milk/6000 gallons", "diesel and milk"); "milky substance" and "milk
     of magnesia" name no milk.
  5. not_farm: the waste of a dog, a human, a deer, an elk, a duck, a fish or a bat ("dog manure", "manure/human waste",
     "human & horse waste", "dog/horse/cow manure", "odor from deer/elk feces"), septage, septic waste, biosolids, a digester's or digested
     material, cherry brine and apple pulp; and every other text with a farm word that is in no class above ("dead
     cows", "animal carcasses", "concrete slurry", "animal feces", "cows in stream"). A text with no farm word ("diesel
     fuel", "farm waste", "farm chemicals", "milky substance") is in no class and not counted. An animal word
     leaves a row out only where it names the waste's animal, so "manure spill, dead fish" and "truck hit a deer and spilled manure" stay farm releases.
  The classes are checked in this order: class 5's exclusions, then class 1 (or class 3 with an odor word), then 4, 3
  and 2. On the file of 2026-09-23 the rows from 2000 on hold 655 of class 1, 21 of class 2, 67 of class 3, 90 of
  class 4 and 274 of class 5.

Records (one per selected call: the incident number and the call's day; event id mi-egle-peas-farm:<key>;
event_type farm_release, status "unknown", no end; authority EGLE)
  - The key (row_key): the incident number with characters other than letters, digits and hyphens dropped ("(Ambs)
    2314" -> "Ambs2314"), "_", the call's day as YYYYMMDD; a call with no incident number (94 calls from 2000 on) keys
    on "call_", its day, its minute and the first six hex digits of the SHA-1 of its county, city or township and
    street address, so two such calls in one minute at two places stay two records; a later read that empties one of
    those cells keeps the saved key when exactly one saved call of that minute agrees with every place cell it gives. Selected rows of one key (a call
    whose material the log split over two rows) are one record: the first row's fields, every selected row's
    material, the first water name any of them gives, and each further row whole in raw.other_rows; the same row
    repeated adds nothing (stats repeated_rows). The call's rows that are not selected (a
    second material: "motorfluids" beside "manure/lagoon waste", six calls from 2000 on) are listed in
    raw.other_materials as written.
  - A cell that a saved call held and a later read gives empty keeps the saved value, and the record names it with
    the day of the read it came from (raw.cells_from_an_earlier_read; a call's further rows are matched in their
    order, "other_rows[0].<column>", and a further row gone from the file stays whole); a saved call whose material
    cell is now empty is kept, never withdrawn.
  - reported_at: Report Date and Time Stamp (the call), minute precision; started_at: Occurred Date and Occurred Time
    (raw.started_basis "occurred"), minute precision with a time, day precision without one; none when the log gives no
    Occurred Date. The workbook gives no time zone: the clock is read as Michigan's (America/Detroit; the record says so
    in raw.time_note), a clock the spring change skips keeps the standard offset as typed and a clock the fall change
    repeats is the first one. time_precision is the coarser of the two times' precisions, each in raw
    (reported_precision, started_precision). Excel keeps a time as a fraction of a day ("0.45277777777777778" is
    10:52); a time cell that is no fraction of a day ("906"), a zero ("0", which the log also uses for no time) or words ("UNKNOWN", "late
    morn") give the day only, and a clock written as "5:00pm" or "17:00" is read as written. Every cell stays in raw.row.
  - water: "Name of Water Body Involved" as written is the record's water name; a value that says only yes, no, none,
    unknown, unsure, possibly, not applicable or the like (NO_WATER_NAME: "None", "N/A", "NO", "Unknown", "Yes",
    "Possibly", "not yet") names no water and gives none. farm.water_reached is "not stated" on every record: the log
    has no field that says the waste reached a water, and the caller's word in the water field ("Yes", "No") stays in
    raw.row.
  - material and farm.material_as_written: Material Released as written. farm.quantity_as_written only where the text
    after its first slash is one plain number and unit (QUANTITY: "liquid manure/5,000 gallons", "liquid
    manure/approx 50,000 gallons", "manure/11,000 gallons"); a range ("3,000-5,000 gallons"), words ("thousands of
    gallons", "unknown volume"), a count of loads or acres and a second material give none; the units are gallons,
    pounds, tons, cubic yards or feet, liters and kilograms, as the text writes them. volume_gal and volume_text
    only when the unit is gallons (common.parse_volume_gal, "estimated" when the text says approximately or about).
  - animal by the shared rule (ingest/ia_dnr_focomp_spills.py animal_of) on the material ("liquid cow manure" ->
    cattle, "pig manure" -> swine, "turkey manure" -> poultry; horse manure and "manure" -> not stated).
  - No point (the log has none), no narrative, no responsible party (farm.facility_as_written absent): the street
    address, city or township and county stay in raw as written, and the county (raw.county) places the record on the
    state's and the county's lists. District, dispatcher, lead division, EGLE staff member and related incident numbers
    stay in raw.row as the log gives them.

What a run costs (meta.requests)
  One HEAD request for the workbook's Last-Modified once in CHECK_H (20) hours, counted from each attempt; the workbook
  (one GET, 12 MB) only when Last-Modified differs from the last good read's or none is saved. Its body is written to a
  temporary file as it is received and held to MAX_BYTES (a stated Content-Length over the limit is refused before the
  body is read; a body that passes the limit, or ends short of its stated length, is dropped). So an hourly run makes no
  request, one run a day makes 1 (a few hundred bytes), and a run after a new posting 2. At most MAX_REQUESTS (2) a run.
  Both go to www.michigan.gov with a browser user agent (the address answered one on 2026-12-21), no redirect followed.

Run from pipeline/: python -m ingest.mi_egle_peas_farm [--at ISO] [--state PATH] [--out PATH] [--workbook XLSX]
  --workbook reads a saved workbook instead of the network (tests, replays).
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import requests

from common import (BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, now_iso, parse_volume_gal, read_json,
                    write_events, write_json)
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts
from ingest.ny_sprtk import NS, _col, _sheets

SOURCE_ID = "mi-egle-peas-farm"
URL = ("https://www.michigan.gov/egle/-/media/Project/Websites/egle/Documents/Programs/ESD/Spill-Release-Reporting/"
       "Historical-PEAS-Data.xlsx")
FAQ_URL = "https://www.michigan.gov/egle/faqs/environmental-assistance/spills-and-release-reporting"
STATE_PATH = BUILD_DIR / "mi-egle-peas-farm-state.json"
TZ_NAME = "America/Detroit"
TZ = ZoneInfo(TZ_NAME)
AUTHORITY = "Michigan Department of Environment, Great Lakes, and Energy, Pollution Emergency Alerting System"
CHECK_H = 20                # the workbook's Last-Modified is asked once in this many hours
MAX_BYTES = 60_000_000      # a workbook larger than this is refused (12 MB on 2026-12-21)
MAX_REQUESTS = 2            # a run's requests: the HEAD and the workbook
BACKFILL_FROM = "2000-01-01"
# the public phrase of each left-out count (meta.left_out; the workbook's stats keep the codes): "count" is the
# manure calls (class farm_release) whose Report Date is before BACKFILL_FROM (counted by year in "by_year")
LEFT_OUT_WORDS = LeftOutLabels({"count": f"a call taken before {BACKFILL_FROM[:4]}"})
SHORT_SHARE = 0.9           # a read with fewer rows, or selected rows, than this share of the last good read is short
PAUSE_S = 1.0
# the workbook's expanded contents, checked before or while they are parsed (76 MB of XML with the pivot cache, 137,325
# strings and 73,092 rows on 2026-09-23); a cell holds at most Excel's own limit of 32,767 characters
MAX_UNZIPPED = 400_000_000
MAX_STRINGS = 2_000_000
MAX_CELL = 32_767
MAX_ROWS = 1_048_576
MAX_COLUMNS = 16_384      # Excel's last column, XFD
_CELL_REF = re.compile(r"([A-Z]{1,3})([1-9]\d{0,6})")

SHEET = "PEAS Data All"
HEADER = ["Source", "Report Date", "Time Stamp", "Incident Number", "Incident Number(s) Related", "Occurred Date",
          "Occurred Time", "District", "Office Hours or After Hours", "PEAS Dispatcher", "INCIDENT LOCATION STR ADDRESS",
          "Incident City or Twp", "Incident County DD", "Material Released", "Name of Water Body Involved",
          "Lead Division", "EGLE Primary"]
# the columns the reader uses: each must hold values at about the rate of the last good read (a column found empty is a
# failed read)
NEEDED_COLUMNS = ("Source", "Report Date", "Time Stamp", "Incident Number", "Occurred Date", "Occurred Time",
                  "INCIDENT LOCATION STR ADDRESS", "Incident City or Twp", "Incident County DD", "Material Released",
                  "Name of Water Body Involved")
TIME_NOTE = ("The workbook gives no time zone for its dates and times. They are read as Michigan's clock time "
             "(America/Detroit), where the hotline takes its calls.")
RECORD_NOTE = ("A call to EGLE's Pollution Emergency Alerting System hotline as the log records it. The log has no "
               "field for what EGLE found.")
_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")

# ---------------------------------------------------------------- the five classes (module docstring)
CLASSES = ("farm_release", "cafo_named", "odor_or_air", "milk", "not_farm")
_MANURE = r"manure[sd]?|manuer|manuere|manurer|manoure|maniure"
_SPECIES = (r"cows?|cattle|calf|calves|dairy|heifers?|steers?|hogs?|pigs?|swine|sows?|horses?|chickens?|poultry|"
            r"turkeys?|livestock")
_EXCRETA = r"waste|wastes|feces|fecal|excrement|droppings|urine|slurry|poop|litter|manure"
FARM_RELEASE = re.compile("|".join([
    rf"\b(?:{_MANURE})\b",
    rf"\b(?:animal|{_SPECIES})\s+(?:farm\s+|barn\s+)?(?:waste|wastes)\b",
    rf"\b(?:{_SPECIES})\s+(?:farm\s+|barn\s+)?(?:{_EXCRETA})\b",
    rf"\b(?:waste|feces|urine)\s+from\s+(?:the\s+)?(?:{_SPECIES})\b",
    r"\bbarn\s+flush",
    r"\bmilk(?:ing)?\s+parlou?rs?\b",
    r"\brun[\s-]?offs?\s+from\s+(?:a\s+|the\s+)?dairy\b|\bdairy[\s-]+farm[\s-]+run[\s-]?offs?\b",
    r"\bsilage\s+leachate\b|\bleachate\s+from\s+(?:the\s+)?silage\b",
    r"\blagoon\s+(?:waste|water)\b",
    rf"\bsewage\s+from\s+(?:the\s+)?(?:{_SPECIES})\b|\bfarm\s+sewage\b",
    rf"\b(?:{_SPECIES})(?:\s*/\s*(?:{_SPECIES}))*\s+contaminated\s+water\b",
]), re.I)
# class 5's exclusions: an animal word that names the waste's animal, and the materials that are not farm waste
_NOT_FARM_ANIMAL = r"dogs?|canines?|humans?|hunman|deer|elk|ducks?|fish|bats?"
_WASTE_WORD = r"feces|fecal|waste|wastes|manure|excrement|droppings|poop|urine|guano|sewage|sludge"
# an animal that names the waste: the animal word, then animal names joined to it ("dog/horse/cow", "human & horse",
# "deer/elk", "human and animal"), then the waste word; never an arbitrary word between ("a deer and spilled manure")
_JOIN = r"\s*(?:/|,|&|-|\band\b|\bor\b)\s*(?:(?:and|or)\s+)?"
_ANY_ANIMAL = rf"(?:{_NOT_FARM_ANIMAL}|{_SPECIES}|animals?)"
NOT_FARM = re.compile("|".join([
    rf"\b(?:{_NOT_FARM_ANIMAL})\b(?:{_JOIN}{_ANY_ANIMAL}\b)*\s*(?:{_WASTE_WORD})\b",
    rf"\b(?:{_WASTE_WORD})\s+(?:from|of)\s+(?:the\s+|a\s+)?(?:{_NOT_FARM_ANIMAL})\b",
    r"\bseptage\b|\bseptic\b|\bbio-?solids?\b|\bdigest\w*|\bcherry[\s-]+brine\b|\bapple\s+pulp\b",
]), re.I)
ODOR = re.compile(r"\b(?:odou?rs?|smell\w*|emissions?|ammonia|burn(?:ing|t|ed)?|smoke)\b", re.I)
RELEASE_WORDS = re.compile(r"\b(?:gallons?|gals?|spill\w*|run[\s-]?offs?)\b", re.I)
ODOR_SOURCE = re.compile(r"\b(?:hogs?|pigs?|swine|cows?|cattle|dairy|livestock|lagoons?|cafo'?s?)\b", re.I)
MILK = re.compile(r"\bmilk\b(?!\s+of\s+magnesia)(?!\s+crates?)", re.I)
CAFO = re.compile(r"\bcafo(?:'?s)?\b", re.I)
# the farm words of the measurement: a text with none of them, and no class-1 phrase, is in no class (not counted)
FARM_WORDS = re.compile(rf"\b(?:{_MANURE}|animals?|livestock|hogs?|pigs?|swine|dairy|cattle|cows?|poultry|chickens?|"
                        r"turkeys?|lagoons?|silage|milk|feces|fecal|cafo'?s?|horses?|slurry|septage)\b", re.I)

# a water field that names no water: only words of yes, no, none, not known or not applicable (and punctuation)
_NO_WATER_WORD = (r"yes|no|none|nothing|unknown|unkown|unk|unsure|not|sure|known|yet|n/?a|n\.a\.?|na|applicable|possibly|"
                  r"possible|potential|potentially|maybe|at|this|time|see|remarks|tbd")
NO_WATER_NAME = re.compile(rf"^[\W_]*(?:(?:{_NO_WATER_WORD})[\W_]*)*$", re.I)
# the amount after the material's first slash: one number and a unit, an "approximately" or "about" before it at most
QUANTITY = re.compile(r"^\s*(?P<q>(?:(?:approx\.?|approximately|about|around|est\.?|estimated)\s+)?"
                      r"(?P<n>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
                      r"(?P<u>gallons?|gals?\.?|pounds?|lbs?\.?|tons?|cubic\s+yards?|cubic\s+feet|cu\.?\s*ft\.?|"
                      r"liters?|litres?|kilograms?|kgs?\.?))\s*$", re.I)
_GALLONS = re.compile(r"^gal", re.I)


def material_class(text: str | None) -> str | None:
    """The class of a material text (CLASSES; module docstring), or None for a text with no farm word."""
    t = re.sub(r"\s+", " ", text or "").strip()
    farm = bool(FARM_RELEASE.search(t))
    if not farm and not FARM_WORDS.search(t):
        return None
    if NOT_FARM.search(t):
        return "not_farm"
    odor = bool(ODOR.search(t)) and not RELEASE_WORDS.search(t)
    if farm:
        return "odor_or_air" if odor else "farm_release"
    if MILK.search(t):
        return "milk"
    if odor and ODOR_SOURCE.search(t):
        return "odor_or_air"
    if CAFO.search(t):
        return "cafo_named"
    return "not_farm"


# ---------------------------------------------------------------- cells, days and clocks

def cell_text(v) -> str | None:
    """A cell as text: the workbook's escaped characters (_x000D_) decoded, line breaks kept as "\\n", the ends trimmed;
    None for an empty cell."""
    if v is None:
        return None
    t = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), str(v)).replace("\r\n", "\n").replace("\r", "\n").strip()
    return t or None


def excel_day(v) -> date | None:
    """The day of an Excel day number ("46282", its fraction ignored) or of a date written as M/D/YYYY; None for words,
    a bare fraction ("0.55694444444444446", a time with no day) or a day before 1950 or after 2099."""
    t = str(v or "").strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    try:
        if m:
            d = date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
        elif re.fullmatch(r"\d{1,6}(?:\.\d+)?", t):
            d = date(1899, 12, 30) + timedelta(days=int(float(t)))
        else:
            return None
    except (ValueError, OverflowError):
        return None
    return d if 1950 <= d.year <= 2099 else None


def excel_clock(v) -> tuple[int, int] | None:
    """(hour, minute) of a time cell: a fraction of a day above zero and below one ("0.45277777777777778",
    "2.0833332964684814E-3"), to the nearest minute; or a clock written "5:00pm", "5:00 p.m." or "17:00". None for an
    empty cell, a zero, a number that is no fraction of a day ("906") and words ("UNKNOWN", "late morn")."""
    t = str(v or "").strip()
    if re.fullmatch(r"\d*\.\d+(?:[eE]-?\d+)?|\d(?:\.\d+)?[eE]-\d+", t):
        f = float(t)
        if not 0 < f < 1:
            return None
        mins = round(f * 1440)
        return divmod(mins, 60) if mins < 1440 else None
    m = re.fullmatch(r"(\d{1,2}):(\d{2})\s*(?:([ap])\.?\s*m\.?)?", t, re.I)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if m.group(3).lower() == "p" else 0)
    return (h, mi) if h < 24 and mi < 60 else None


def local_iso(d: date | None, hm: tuple[int, int] | None) -> tuple[str | None, str | None]:
    """(ISO with Michigan's offset, precision) of a day and an optional clock. A datetime of the zone keeps fold 0: a
    clock the spring change skips keeps the standard offset as typed, a clock the fall change repeats is the first
    one."""
    if d is None:
        return None, None
    if hm:
        return datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=TZ).isoformat(), "minute"
    return datetime(d.year, d.month, d.day, tzinfo=TZ).isoformat(), "day"


def row_key(row: dict) -> str | None:
    """The record key of a row (module docstring), or None when the call's day cannot be read."""
    day = excel_day(row.get("Report Date"))
    if day is None:
        return None
    slug = re.sub(r"[^0-9A-Za-z-]+", "", row.get("Incident Number") or "").strip("-")
    if slug:
        return f"{slug}_{day:%Y%m%d}"
    hm = excel_clock(row.get("Time Stamp"))
    place = "|".join(re.sub(r"\s+", " ", row.get(c) or "").strip().lower()
                     for c in ("Incident County DD", "Incident City or Twp", "INCIDENT LOCATION STR ADDRESS"))
    return (f"call_{day:%Y%m%d}" + (f"_{hm[0]:02d}{hm[1]:02d}" if hm else "") +
            f"_{hashlib.sha1(place.encode('utf-8')).hexdigest()[:6]}")


# ---------------------------------------------------------------- the workbook

def shared_strings(z: zipfile.ZipFile) -> list[str]:
    """The workbook's shared strings, bounded while they are parsed: at most MAX_STRINGS strings of at most MAX_CELL
    characters (ValueError over either)."""
    out = []
    if "xl/sharedStrings.xml" not in z.namelist():
        return out
    with z.open("xl/sharedStrings.xml") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == NS + "si":
                t = "".join(x.text or "" for x in el.iter(NS + "t"))
                if len(t) > MAX_CELL:
                    raise ValueError(f"the PEAS workbook holds a cell of {len(t)} characters, over the limit of "
                                     f"{MAX_CELL}: not read")
                out.append(t)
                el.clear()
                if len(out) > MAX_STRINGS:
                    raise ValueError(f"the PEAS workbook holds more than {MAX_STRINGS} shared strings: not read")
    return out


def sheet_rows(z: zipfile.ZipFile, path: str, ss: list[str]):
    """The rows of a sheet (rows with no value skipped), counting every physical row element as it is parsed:
    ValueError past MAX_ROWS rows or a cell over MAX_CELL characters."""
    seen = 0
    with z.open(path) as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag != NS + "row":
                continue
            seen += 1
            if seen > MAX_ROWS:
                raise ValueError(f"the PEAS workbook's sheet holds more than {MAX_ROWS} rows: not read")
            vals = {}
            for c in el.iter(NS + "c"):
                t, v = c.get("t"), c.find(NS + "v")
                ref = _CELL_REF.fullmatch(c.get("r") or "")
                if not ref or _col(ref.group(1)) >= MAX_COLUMNS:
                    raise ValueError("the PEAS workbook holds a cell with no readable reference: not read")
                if t == "s" and v is not None:
                    if not re.fullmatch(r"\d{1,9}", (v.text or "").strip()) or int(v.text) >= len(ss):
                        raise ValueError("the PEAS workbook holds a cell whose shared string cannot be found: not read")
                    val = ss[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                else:
                    val = v.text if v is not None else None
                if val is not None and len(val) > MAX_CELL:
                    raise ValueError(f"the PEAS workbook holds a cell of {len(val)} characters, over the limit of "
                                     f"{MAX_CELL}: not read")
                if val is not None and str(val).strip() != "":
                    vals[_col(ref.group(1))] = str(val)
            el.clear()
            if vals:
                yield [vals.get(i) for i in range(max(vals) + 1)]


def read_workbook(path, saved_keys=()) -> tuple[dict, dict]:
    """({key: row}, stats) of the workbook at path (a path or a binary file): the class-1 rows of calls from
    BACKFILL_FROM on, each {header: text, "_class", "_materials"}. Rows are streamed and only the selected ones kept;
    stats["unselected_saved"] lists the saved_keys the workbook holds with no selected row. ValueError when the file is
    not an xlsx workbook, a part of it cannot be read, the sheet is missing or its header is not HEADER. A kept row's
    "_other_materials" lists the materials of the call's rows that are not selected ("manure/lagoon waste" with
    "motorfluids")."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise ValueError("the PEAS workbook is not an xlsx file") from e
    try:
        with z:
            return _read(z, saved_keys if isinstance(saved_keys, dict) else {k: {} for k in saved_keys})
    except (zipfile.BadZipFile, KeyError, SyntaxError, EOFError, zlib.error, IndexError) as e:
        raise ValueError("the PEAS workbook cannot be read whole: a damaged file, not read") from e


PLACE = ("Incident County DD", "Incident City or Twp", "INCIDENT LOCATION STR ADDRESS")


def saved_call_key(row: dict, key: str, saved: dict) -> str:
    """The saved key of a call with no incident number whose place cells a later read gives in part: the one saved
    call of the same day and minute whose place cells agree with every place cell the row gives, when the row has
    emptied at least one of them; else key."""
    if key in saved or not key.startswith("call_"):
        return key
    prefix = key.rsplit("_", 1)[0] + "_"
    found = []
    for k, r in saved.items():
        old = (r or {}).get("row") or {}
        if not k.startswith(prefix) or not old:
            continue
        if any(row.get(c) and row.get(c) != old.get(c) for c in PLACE):
            continue
        if any(not row.get(c) and old.get(c) for c in PLACE):
            found.append(k)
    return found[0] if len(found) == 1 else key


def _read(z: zipfile.ZipFile, saved_keys: dict) -> tuple[dict, dict]:
    expanded = sum(i.file_size for i in z.infolist())
    if expanded > MAX_UNZIPPED:
        raise ValueError(f"the PEAS workbook expands to {expanded} bytes, over the limit of {MAX_UNZIPPED}: not read")
    sheets = dict(_sheets(z))
    if SHEET not in sheets:
        raise ValueError(f"the PEAS workbook has no {SHEET} sheet: a changed file, not read")
    ss = shared_strings(z)
    stats = {"sheets": sorted(sheets), "rows": 0, "rows_from": 0, "selected": 0, "selected_rows": 0, "long_rows": 0,
             "no_report_date": 0, "merged_rows": 0, "repeated_rows": 0, "last_report_date": None,
             "filled": {c: 0 for c in NEEDED_COLUMNS},
             "left_out": {"before": BACKFILL_FROM, "by_year": {}, "count": 0,
                          "by_class": {c: 0 for c in CLASSES if c != "farm_release"}}}
    rows = sheet_rows(z, sheets[SHEET], ss)
    head = [cell_text(h) for h in next(rows, None) or []]
    if head != HEADER:
        raise ValueError(f"the PEAS workbook's {SHEET} sheet has other columns: a changed file, not read")
    kept: dict[str, dict] = {}
    present: set[str] = set()
    others: dict[str, list] = {}        # the materials of a call's rows that are not selected, by key
    lo = stats["left_out"]
    for values in rows:
        if len(values) > len(HEADER):
            stats["long_rows"] += 1
        row = {h: cell_text(values[i]) if i < len(values) else None for i, h in enumerate(HEADER)}
        stats["rows"] += 1
        for c in NEEDED_COLUMNS:
            if row.get(c):
                stats["filled"][c] += 1
        day = excel_day(row.get("Report Date"))
        if day is None:
            stats["no_report_date"] += 1
            continue
        iso = day.isoformat()
        if stats["last_report_date"] is None or iso > stats["last_report_date"]:
            stats["last_report_date"] = iso
        cls = material_class(row.get("Material Released"))
        if iso < BACKFILL_FROM:
            if cls == "farm_release":
                lo["by_year"][iso[:4]] = lo["by_year"].get(iso[:4], 0) + 1
                lo["count"] += 1
            continue
        stats["rows_from"] += 1
        key = saved_call_key(row, row_key(row), saved_keys)
        if key in saved_keys:
            present.add(key)
        if cls is None and not row.get("Material Released") and key in saved_keys:
            # a saved call whose material cell is now empty: kept, its saved cells stand in (fold)
            cls = "farm_release"
        if cls != "farm_release":
            if cls is not None:
                lo["by_class"][cls] += 1
            if row.get("Material Released"):
                others.setdefault(key, []).append(row.get("Material Released"))
            continue
        stats["selected_rows"] += 1
        if key in kept:
            # a call whose material the log split over rows: one record, every row's material and every row kept
            first = kept[key]
            if any(row == {h: x.get(h) for h in HEADER} for x in [first] + first.get("_rows", [])):
                stats["repeated_rows"] += 1          # the same row again: nothing new
                continue
            stats["merged_rows"] += 1
            if row.get("Material Released") and row["Material Released"] not in first["_materials"]:
                first["_materials"].append(row["Material Released"])
            first.setdefault("_rows", []).append(dict(row))
            continue
        row["_class"] = cls
        row["_materials"] = [row["Material Released"]] if row.get("Material Released") else []
        kept[key] = row
    for key, row in kept.items():
        if others.get(key):
            row["_other_materials"] = others[key]
    lo["by_year"] = dict(sorted(lo["by_year"].items()))
    stats["selected"] = len(kept)
    stats["unselected_saved"] = sorted(present - set(kept))
    return kept, stats


def check_read(state: dict, kept: dict, stats: dict) -> None:
    """ValueError (the saved records stay) when the read is short of, or older than, the last good one (module
    docstring)."""
    prev = (state.get("workbook") or {}).get("stats") or {}
    if not stats.get("rows") or not kept:
        raise ValueError("the PEAS workbook holds no selected rows: a damaged file, the saved records stay")
    if prev.get("rows") and stats["rows"] < SHORT_SHARE * prev["rows"]:
        raise ValueError(f"the PEAS workbook holds {stats['rows']} rows where the last read held {prev['rows']}: a "
                         "short file, the saved records stay")
    if prev.get("selected") and len(kept) < SHORT_SHARE * prev["selected"]:
        raise ValueError(f"the PEAS workbook holds {len(kept)} selected calls where the last read held "
                         f"{prev['selected']}: a short file, the saved records stay")
    saved = state.get("rows") or {}
    if saved and len(kept) < SHORT_SHARE * len(saved):
        raise ValueError(f"the PEAS workbook holds {len(kept)} selected calls where {len(saved)} are saved: a short "
                         "file, the saved records stay")
    if prev.get("last_report_date") and (stats.get("last_report_date") or "") < prev["last_report_date"]:
        raise ValueError(f"the PEAS workbook's newest call is of {stats.get('last_report_date')}, older than the last "
                         f"read's {prev['last_report_date']}: an older file, the saved records stay")
    filled, was = stats.get("filled") or {}, prev.get("filled") or {}
    empty = [c for c in NEEDED_COLUMNS if not filled.get(c)]
    if empty:
        raise ValueError(f"the PEAS workbook's columns {', '.join(empty)} hold no value: cells lost, the saved records "
                         "stay")
    if prev.get("rows") and was:
        lost = [c for c in NEEDED_COLUMNS if was.get(c) and
                filled.get(c, 0) / stats["rows"] < SHORT_SHARE * was[c] / prev["rows"]]
        if lost:
            raise ValueError(f"the PEAS workbook's columns {', '.join(lost)} are filled on fewer rows than the last "
                             "read's: cells lost, the saved records stay")
    rows_saved = [r["row"] for r in saved.values() if r.get("row") and not r.get("left_file_at")]
    if rows_saved:
        # the selected rows against the saved ones, column by column: a column filled on fewer than SHORT_SHARE of
        # the saved share is cells lost
        lost = [c for c in NEEDED_COLUMNS
                if sum(1 for r in kept.values() if r.get(c)) / len(kept)
                < SHORT_SHARE * sum(1 for r in rows_saved if r.get(c)) / len(rows_saved)]
        if lost:
            raise ValueError(f"the PEAS workbook's selected rows fill the columns {', '.join(lost)} on fewer rows than "
                             "the saved rows do: cells lost, the saved records stay")


def fold(state: dict, kept: dict, stats: dict, head: dict, at: str) -> None:
    """Merge a good read into state (check_read first): each selected row replaces its saved row; a saved row the
    workbook no longer holds keeps its record (left_file_at); a saved row the workbook holds with no selected row is
    withdrawn."""
    check_read(state, kept, stats)
    saved = state.setdefault("rows", {})
    gone = [k for k in stats.get("unselected_saved") or [] if k in saved]
    for k in gone:
        del saved[k]
    stats["withdrawn"] = sorted(gone)
    for key, row in kept.items():
        r = saved.setdefault(key, {"first_seen_at": at})
        old = r.get("row") or {}
        was = r.get("kept_cells") or {}
        day = (r.get("last_in_file_at") or at)[:10]
        held: dict = {}

        def restore(new: dict, before: dict, prefix: str) -> None:
            # a cell emptied in this read keeps the saved value, with the day of the read it came from
            for h in HEADER:
                if not new.get(h) and before.get(h):
                    new[h] = before[h]
                    held[prefix + h] = was.get(prefix + h, day)
        restore(row, old, "")
        more, before_more = row.get("_rows") or [], old.get("_rows") or []
        for i, x in enumerate(more[:len(before_more)]):
            restore(x, before_more[i], f"other_rows[{i}].")
        for i in range(len(more), len(before_more)):
            # a further row of the call no longer in the file: kept whole, with the day it was last read
            more.append(dict(before_more[i]))
            held[f"other_rows[{i}]"] = was.get(f"other_rows[{i}]", day)
        if more:
            row["_rows"] = more
        row["_materials"] = list(dict.fromkeys(x["Material Released"] for x in [row] + more
                                               if x.get("Material Released")))
        if held:
            r["kept_cells"] = held
        else:
            r.pop("kept_cells", None)
        r["row"] = row
        r["last_in_file_at"] = at
        r.pop("left_file_at", None)
    for key, r in saved.items():
        if key not in kept and not r.get("left_file_at"):
            r["left_file_at"] = at
    wb = state.setdefault("workbook", {})
    wb.pop("last_failure", None)
    wb.update({k: v for k, v in head.items() if v is not None})
    wb["read_at"] = at
    wb["stats"] = stats


# ---------------------------------------------------------------- the network

def _take(counter: Requests) -> None:
    if not counter.take():
        raise ValueError("the run's request budget is spent")


def head_workbook(counter: Requests, session=None) -> dict:
    """{last_modified, etag, content_length} of the workbook by one HEAD request, counted; a redirect or an answer
    with no Last-Modified is a failed read."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).head(URL, headers=BROWSER_HEADERS, timeout=(20, 60), allow_redirects=False)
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


def download_workbook(counter: Requests, dest: Path, session=None) -> int:
    """The workbook by one GET, counted, written to dest as it is received and held to MAX_BYTES: a stated
    Content-Length over the limit is refused before the body is read; a body that passes the limit, ends short of
    its stated length or is not a ZIP is dropped. Returns the bytes written. ValueError on any of these."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).get(URL, headers=BROWSER_HEADERS, timeout=(20, 300), stream=True, allow_redirects=False)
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


# ---------------------------------------------------------------- the records

def water_name(text: str | None) -> str | None:
    """The water field as written, or None when it names no water (NO_WATER_NAME)."""
    t = (text or "").strip()
    return None if not t or NO_WATER_NAME.fullmatch(t) else t


def quantity(material: str | None) -> dict:
    """{quantity_as_written, volume_gal, volume_text, estimate_flag} of the amount after the material's first slash
    (QUANTITY); {} when there is none."""
    parts = (material or "").split("/", 1)
    if len(parts) < 2:
        return {}
    m = QUANTITY.match(parts[1])
    if not m:
        return {}
    q = re.sub(r"\s+", " ", m.group("q")).strip()
    if float(m.group("n").replace(",", "")) <= 0:
        return {}
    out = {"quantity_as_written": q}
    if _GALLONS.match(m.group("u")):
        gal, flag = parse_volume_gal(q)
        if gal:
            out.update(volume_gal=gal, volume_text=q, estimate_flag=flag)
    return out


def make_record(key: str, saved: dict, wb: dict, at: str) -> dict:
    """The farm_release record of a saved row (module docstring)."""
    row = {k: v for k, v in (saved.get("row") or {}).items() if not k.startswith("_")}
    materials = list(dict.fromkeys(m for m in (saved.get("row") or {}).get("_materials")
                                   or [row.get("Material Released")] if m))
    material = "; ".join(materials) or None
    more = (saved.get("row") or {}).get("_rows") or []
    reported, rp = local_iso(excel_day(row.get("Report Date")), excel_clock(row.get("Time Stamp")))
    started, sp = local_iso(excel_day(row.get("Occurred Date")), excel_clock(row.get("Occurred Time")))
    q = quantity(materials[0] if len(materials) == 1 else None)
    animal, basis = S.animal_of(material, None, None)
    farm = {"record_kind": "complaint", "animal": animal, "water_reached": "not stated"}
    if material:
        farm["material_as_written"] = material
    if basis:
        farm["animal_basis"] = basis
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    water = next((w for w in (water_name(x.get("Name of Water Body Involved")) for x in [row] + more) if w), None)
    county = row.get("Incident County DD")
    day = excel_day(row.get("Report Date"))
    raw = {"incident_number": row.get("Incident Number"), "report_date": day.isoformat() if day else None,
           "county": f"{county} County" if county and not re.search(r"\bcounty\b", county, re.I) else county,
           "municipality": row.get("Incident City or Twp"), "address": row.get("INCIDENT LOCATION STR ADDRESS"),
           "state": "MI", "district": row.get("District"), "lead_division": row.get("Lead Division"),
           "related_incidents": row.get("Incident Number(s) Related"), "material_class": "farm_release",
           "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE, "row": row,
           "date_basis": ("Report Date and Time Stamp are the call; Occurred Date and Occurred Time are when the "
                          "caller said it occurred. The log gives no end."),
           "workbook": {"last_modified": wb.get("last_modified"),
                        "last_report_date": (wb.get("stats") or {}).get("last_report_date")},
           "_read_at": saved.get("last_in_file_at") or at}
    if len(materials) > 1:
        raw["materials"] = materials
    if more:
        # the call's other selected rows, whole and as written
        raw["other_rows"] = more
    if saved.get("kept_cells"):
        raw["cells_from_an_earlier_read"] = saved["kept_cells"]
    raw["reported_precision"], raw["started_precision"] = rp, sp
    other = (saved.get("row") or {}).get("_other_materials")
    if other:
        # the same call's other rows (another material the caller named): kept as written, not farm waste
        raw["other_materials"] = other
    if started:
        raw["started_basis"] = "occurred"
    if saved.get("left_file_at"):
        # a row gone from the file keeps its record: no longer listed since the first read without it
        raw["_not_in_file_since"] = saved["left_file_at"]
        raw["no_longer_listed_since"] = saved["left_file_at"][:10]
        raw["last_seen_in_file"] = (saved.get("last_in_file_at") or "")[:10] or None
    return event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=None, lon=None, coord_source=None, started_at=started, ended_at=None,
                 time_precision="day" if "day" in (sp, rp) else (sp or rp),
                 reported_at=reported, published_at=None, source_updated_at=None,
                 fetched_at=saved.get("last_in_file_at") or at, material=material, volume_gal=q.get("volume_gal"),
                 volume_text=q.get("volume_text"), estimate_flag=q.get("estimate_flag") or "unknown",
                 authority=AUTHORITY, source_url=URL, raw=raw,
                 parse_error=None if reported else "no Report Date the reader can read", farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved row whose materials the rules still select, oldest call first."""
    every = state.get("rows") or {}
    off = [k for k, r in every.items()
           if not any(material_class(m) == "farm_release"
                      for m in (r.get("row") or {}).get("_materials") or [(r.get("row") or {}).get("Material Released")])]
    rows = {k: r for k, r in every.items() if k not in off}
    wb = state.get("workbook") or {}

    out = [make_record(k, rows[k], wb, at) for k in sorted(rows, key=lambda k: (k.split("_")[1], k))]
    counts = {"records": len(out), "complaints": len(out),
              "with_water_name": sum(1 for r in out if r.get("waterbody_text")),
              "with_start": sum(1 for r in out if r.get("started_at")),
              "with_quantity": sum(1 for r in out if r["farm"].get("quantity_as_written")),
              "by_year": {}, "withdrawn_now": len(off)}
    for r in out:
        y = (r["raw"].get("report_date") or "")[:4]
        counts["by_year"][y] = counts["by_year"].get(y, 0) + 1
    counts["by_year"] = dict(sorted(counts["by_year"].items()))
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


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    saved_file = _arg(argv, "--workbook")
    state = read_json(state_path, {}) or {}
    wb = state.setdefault("workbook", {})
    counter, errors, note, size = Requests(MAX_REQUESTS), [], "not due", None
    try:
        if saved_file:
            kept, stats = read_workbook(saved_file, state.get("rows") or {})
            fold(state, kept, stats, {"last_modified": "saved file"}, at)
            note = "read (saved file)"
        elif _hours_since(wb.get("checked_at"), at) >= CHECK_H:
            wb["checked_at"] = at           # the attempt: a check that fails is tried again after the interval
            head = head_workbook(counter, session)
            if head["last_modified"] != wb.get("last_modified") or not state.get("rows"):
                fd, tmp = tempfile.mkstemp(prefix="mi-peas-", suffix=".xlsx")
                os.close(fd)
                try:
                    size = download_workbook(counter, Path(tmp), session)
                    kept, stats = read_workbook(tmp, state.get("rows") or {})
                finally:
                    Path(tmp).unlink(missing_ok=True)
                fold(state, kept, stats, head, at)
                note = f"read, Last-Modified {head['last_modified']}"
            else:
                note = f"unchanged, Last-Modified {head['last_modified']}"
                wb.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError) as e:
        note = "failed"
        errors.append(f"workbook: {error_text(e)}")
        state.setdefault("workbook", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = (state.get("workbook") or {}).get("last_failure")
    if note == "not due" and lf:
        # the failed check stays in every run's output until a check succeeds
        errors.append(f"workbook: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check is due "
                      f"{CHECK_H} hours after it")
    write_json(state_path, state)
    recs, counts = records(state, at)
    wb = state.get("workbook") or {}
    st = wb.get("stats") or {}
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "page": FAQ_URL, "requests": counter.made, "bytes": size,
            "workbook": {"note": note, **{k: v for k, v in wb.items() if k != "stats"}},
            "workbook_counts": {k: v for k, v in st.items() if k not in ("left_out", "unselected_saved")},
            "left_out": public_counts(st.get("left_out"), LEFT_OUT_WORDS), "rows_saved": len(state.get("rows") or {}),
            "not_in_file": sorted(k for k, r in (state.get("rows") or {}).items() if r.get("left_file_at")),
            "withdrawn": st.get("withdrawn") or [], **counts, "backfill_from": BACKFILL_FROM,
            "newest_call": st.get("last_report_date"), "errors": errors[:5],
            "cadence": f"the workbook's Last-Modified once in {CHECK_H} hours (one HEAD request), the workbook when it "
                       "changes (one GET)"}
    if not state.get("rows"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no workbook read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: workbook {note}; {len(recs)} records (complaints); {counter.made} requests")
    return 0 if state.get("rows") else 1


if __name__ == "__main__":
    sys.exit(main())
