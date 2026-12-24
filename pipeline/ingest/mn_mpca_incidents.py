"""The Minnesota Pollution Control Agency's incident records from its Feedlots program or with manure among the
substances, as reported farm waste releases -> data/build/events/mn-mpca-incidents-farm.json.

Source
  MPCA's incident workbook (https://files.pca.state.mn.us/pub/file_requests/datasets/remediation/MPCA_Incidents.xlsx,
  registry mn-mpca-incidents-farm), "a list of public Incidents from the MPCA's Tempo database" (its Metadata sheet),
  re-posted about monthly (Last-Modified 2026-12-18 18:10 GMT, 14,148,854 bytes, on 2026-12-21). No sign-in. Two
  sheets: Incidents, one row per incident (27 columns, HEADER; 114,782 rows on 2026-12-21) and Metadata, the field
  definitions and the dataset's date ("Date of dataset", an Excel day number). The Metadata sheet says incidents that
  are part of an ongoing investigation "may be classified as not public data (Minn. Stat. 13.39)" and are then not in
  the workbook, and that MPCA may also leave out incidents to protect complainant and whistleblower identities. Each
  incident is usually opened from a report to the Minnesota Duty Officer (Minn. Stat. 115.061).

Reading the workbook
  The workbook is read by the pipeline's standard-library reader of xlsx files (ingest/ny_sprtk.py _sheets, _rows; the
  shared strings by shared_strings, its reading bounded), from a file on disk, the rows as a stream: only the selected
  rows are kept. Its expanded contents are bounded before or while they are parsed: the members' stated sizes at most
  MAX_UNZIPPED bytes in all, at most MAX_STRINGS shared strings, MAX_CELL (32,767, Excel's own limit) characters in a
  cell and MAX_ROWS rows. A read is refused, and the saved records stay (meta.errors, state workbook.last_failure),
  when the workbook is not a ZIP, passes a bound, lacks either sheet, its Incidents header is not HEADER, the Metadata
  sheet defines no longer a column the reader uses (NEEDED_COLUMNS), a column it uses holds no value or is filled on
  fewer rows than SHORT_SHARE of the last good read's share (cells lost under a kept header), or it holds fewer than
  SHORT_SHARE (nine tenths) of the rows, or of the selected rows, the last good read held (check_read). A failed check
  or read stays in every run's output (ok false, its reason) until a check succeeds. Each good read keeps the Metadata
  sheet's definitions of those columns; a record quotes the definition of Latitude as that read gives it, and a
  definition that changed since the read before is listed in meta.metadata_changed. A row the newest workbook no
  longer holds keeps its record, never deleted: raw.no_longer_listed_since (the day of the first read without it) and
  raw.last_seen_in_file (the day of the last read that held it).

Selection (fixed rules)
  A row is kept when its Program is "Feedlots" or its Substances name manure as a word ("15000 gallons Manure",
  "unknown units Manure"): 309 and 940 rows, 30 both, 1,219 in all on 2026-12-21. The Feedlots program is the main
  route from 2021, and its rows mostly leave Substances blank. A Feedlots row whose Substances name milk or whey and no
  manure is not kept (meta.left_out.feedlots_milk_or_whey); milk and whey rows of other programs are not kept either
  (counted in meta.left_out.milk_or_whey_other). Rows whose Incident_Date is before BACKFILL_FROM (2000-01-01) are left
  out, counted by year (meta.left_out.before). A row whose only release types are air releases ("Air Release -
  Unspecified", "Air Release - Unspecified, Complaint", "Air Release - Malfunction") reports a release to the air, not
  to water: left out, counted in meta.left_out.air_release_only (four rows from 2000 on, 2026-12-21).

Duplicates
  Linked_Incidents lists "other incident IDs that may be equivalent or related to this one" (the Metadata sheet).
  Selected rows joined by those links, directly or through other selected rows (a three-way link "199845, 199848,
  199853", or a chain of pairs), form one group: the lowest Incident_ID is the record shown and every other row of the
  group is its duplicate (duplicate_of, raw.duplicate_basis), the pipeline's duplicate rule: listed with its page,
  colouring nothing. A link to a row that is not selected ties nothing; it stays in raw.row.

Records (one per selected row; event id mn-mpca-incidents-farm:<Incident_ID>; event_type farm_release, status
"unknown", no end; authority MPCA)
  - record_kind complaint when Incident_Types holds "Complaint" and no release type (RELEASE_TYPES: Release, Fish
    Kill, Transportation, Railroad): "Complaint", "Complaint, Odor"; otherwise agency_record. A complaint is listed with
    no colour and is never traced (build/status.py farm_complaint).
  - started_at: the Incident_Date ("Date when the incident occurred"), at day precision, Central time
    (raw.started_basis "incident"); the workbook gives no report time and no end. Incident_Status and Closure_Type
    are the case's state and stay in raw.row; a closed case is not the end of a release. Incident_Status is also kept
    as written in farm.case_status_as_written ("Closed or Completed"), the source's word, never the record's status.
  - water_reached "not stated" on every record: the workbook has no water field and no narrative, and no water name
    is taken from the location text. A row whose Incident_Types holds "Fish Kill" sets farm.fish_kill true and nothing
    else.
  - material and farm.material_as_written: Substances as written. farm.quantity_as_written: the manure line's amount
    and unit as written where the text gives a number above zero and a plain unit of volume or weight, singular or
    plural, with or without thousands separators (QUANTITY: "15000 gallons", "1 gallon", "1,500 gallons", "50000
    pounds"); volume_gal and volume_text only when the unit is gallons, volume_text with the digits as given ("0.001
    gallons"). "unknown units", "large
    amounts", "0 gallons" and the like give no quantity, nor does a count of the unit "1000 gallons" ("60 1000 gallons
    Manure", "10000 1000 gallons Manure"), which is read only by multiplying; the text stays in material.
  - farm.facility_as_written: Source_name as written. animal by the shared rule (ingest/ia_dnr_focomp_spills.py
    animal_of): the substance, then the source's name ("Taffe Pork, LLC" -> swine); the basis names the field.
  - The point: Latitude and Longitude as given, with Coord_method (raw.coord_method) and the Metadata sheet's definition
    of Latitude quoted in raw.point_basis as the read gives it (on 2026-12-18: the point is "for the incident itself,
    or the source entity", which "might be the company headquarters"). A point whose Coord_method is address matching ("Address Matching House Number") is the
    source entity's address: it is kept in raw.source_point and not used as the incident's location
    (raw._coords_not_used), so it is never mapped, placed on a water or traced. The incident's county
    (raw.county) and municipality place the record on the state's lists.
  - Lead_Investigator (MPCA staff) and every other field stay in raw.row as the workbook gives them; a text cell's
    stored line breaks (_x000D_) are read as line breaks.

What a run costs (meta.requests)
  One HEAD request for the workbook's Last-Modified once in CHECK_H (20) hours, counted from each attempt; the workbook
  (one GET, 14 MB) only when Last-Modified differs from the last good read's or none is saved. Its body is written to a
  temporary file as it is received and held to MAX_BYTES (a stated Content-Length over the limit is refused before the
  body is read; a body that passes the limit, or ends short of its stated length, is dropped). So an hourly run makes
  no request, one run a day makes 1 (a few hundred bytes), and a run after a new posting 2. At most MAX_REQUESTS (2) a
  run. Both requests go directly to MPCA's file server, with no redirect followed.

Run from pipeline/: python -m ingest.mn_mpca_incidents [--at ISO] [--state PATH] [--out PATH] [--workbook XLSX]
  --workbook reads a saved workbook instead of the network (tests, replays).
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from decimal import Decimal
from xml.etree import ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, now_iso, read_json, write_events, write_json
from ingest import ia_dnr_focomp as F
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts
from ingest.ny_sprtk import NS, _col, _sheets

SOURCE_ID = "mn-mpca-incidents-farm"
URL = "https://files.pca.state.mn.us/pub/file_requests/datasets/remediation/MPCA_Incidents.xlsx"
STATE_PATH = BUILD_DIR / "mn-mpca-incidents-farm-state.json"
TZ_NAME = "America/Chicago"
AUTHORITY = "Minnesota Pollution Control Agency, incident records"
CHECK_H = 20                # the workbook's Last-Modified is asked once in this many hours
MAX_BYTES = 60_000_000      # a workbook larger than this is refused (14 MB on 2026-12-21)
MAX_REQUESTS = 2            # a run's requests: the HEAD and the workbook
BACKFILL_FROM = "2000-01-01"
# the public phrase of each left-out count (meta.left_out; the workbook's stats keep the codes): "count" is the rows the
# selection keeps whose Incident_Date is before BACKFILL_FROM (counted by year in "by_year")
LEFT_OUT_WORDS = LeftOutLabels({
    "count": f"an incident dated before {BACKFILL_FROM[:4]}",
    "feedlots_milk_or_whey": "milk or whey in the feedlot program",
    "milk_or_whey_other": "milk or whey outside the feedlot program",
    "air_release_only": "an air incident",
})
SHORT_SHARE = 0.9           # a read with fewer rows, or selected rows, than this share of the last good read is short
PAUSE_S = 1.0
# the workbook's expanded contents, checked before or while they are parsed (94 MB of XML, 162,962 strings and 114,783
# rows on 2026-12-21); a cell holds at most Excel's own limit of 32,767 characters
MAX_UNZIPPED = 400_000_000
MAX_STRINGS = 2_000_000
MAX_CELL = 32_767
MAX_ROWS = 1_048_576

SHEET_ROWS, SHEET_META = "Incidents", "Metadata"
HEADER = ["Incident_ID", "Incident_Date", "Program", "Incident_Types", "Substances", "Location", "AI_ID_Location",
          "Address", "Municipality", "State", "ZIP", "County", "Duty_Officer_Numbers", "Lead_Investigator",
          "Incident_Status", "Closure_Type", "Source_list", "AI_ID_source", "Source_name", "Source_Address",
          "Source_City", "Source_State", "Source_ZIP", "Latitude", "Longitude", "Coord_method", "Linked_Incidents"]
FEEDLOTS = "Feedlots"
MANURE_WORD = re.compile(r"\bmanure\b", re.I)
MILK_WORD = re.compile(r"\b(?:milk|whey)\b", re.I)
COMPLAINT = re.compile(r"\bComplaint\b")
RELEASE_TYPES = re.compile(r"\b(?:Release|Fish\s+Kill|Transportation|Railroad)\b")
FISH_KILL = re.compile(r"\bFish\s+Kill\b")
AIR_RELEASE = re.compile(r"^\s*Air\s+Release\b", re.I)
ADDRESS_MATCH = re.compile(r"^\s*address\s+match", re.I)
# the manure line's amount: a number above zero ("1", "1,500", "0.001") and a plain unit of volume or weight, singular
# or plural, as the workbook writes them; a count of "1000 gallons" units is none
QUANTITY = re.compile(r"^\s*(?P<n>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s+(?P<u>gallons?|million gallons|"
                      r"barrels? \(42 gallons\)|cubic yards?|pounds?|tons?|cups?)\s+manure\s*$", re.I)
# the columns the reader uses: each must be filled at about the rate of the last good read (a column found empty is a
# failed read), and the Metadata sheet must define each
NEEDED_COLUMNS = ("Incident_ID", "Incident_Date", "Program", "Incident_Types", "Substances", "Location", "Municipality",
                  "County", "Lead_Investigator", "Incident_Status", "Closure_Type", "Source_name", "Latitude",
                  "Longitude", "Coord_method", "Linked_Incidents")
# the Metadata sheet's definition of Latitude on 2026-12-18; a record quotes the definition of the file it was read from
# (these words only for a record saved before the definitions were kept)
POINT_DEFINITION = "Latitude for the incident itself, or the source entity, if available."
POINT_CAUTION = ("But note that there are cases where the source entity is, for example, a trucking company. Then the "
                 "coordinates might be the company headquarters, even if the incident occurred with a truck on a "
                 "highway somewhere else.")
_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")


# ---------------------------------------------------------------- the workbook

def cell_text(v) -> str | None:
    """A cell as text: the workbook's escaped characters (_x000D_, a carriage return) decoded, its line breaks kept as
    "\\n", the ends trimmed; None for an empty cell."""
    if v is None:
        return None
    t = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), str(v)).replace("\r\n", "\n").replace("\r", "\n").strip()
    return t or None


def excel_day(v) -> str | None:
    """"YYYY-MM-DD" of an Excel day number ("46340", "42375.885416666701": the day, its fraction ignored) or of a date
    the sheet holds as text ("12/31/1899", four rows on 2026-12-21), or None."""
    t = str(v or "").strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).strftime("%Y-%m-%d")
        except ValueError:
            return None
    if not re.fullmatch(r"\d{1,6}(?:\.\d+)?", t):
        return None
    return (datetime(1899, 12, 30) + timedelta(days=int(float(t)))).strftime("%Y-%m-%d")


def selection(row: dict) -> str | None:
    """Why a row is kept ("program", "substance", "program and substance"), or None (module docstring)."""
    subs = row.get("Substances") or ""
    program = (row.get("Program") or "").strip() == FEEDLOTS
    if MANURE_WORD.search(subs):
        return "program and substance" if program else "substance"
    if program and not MILK_WORD.search(subs):
        return "program"
    return None


def air_release_only(types: str | None) -> bool:
    """Whether every release type a row's Incident_Types holds is an air release ("Air Release - Unspecified,
    Complaint", "Air Release - Malfunction"): a release to the air, not to water."""
    rel = [t for t in (types or "").split(",") if RELEASE_TYPES.search(t)]
    return bool(rel) and all(AIR_RELEASE.match(t) for t in rel)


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
                    raise ValueError(f"the incident workbook holds a cell of {len(t)} characters, over the limit of "
                                     f"{MAX_CELL}: not read")
                out.append(t)
                el.clear()
                if len(out) > MAX_STRINGS:
                    raise ValueError(f"the incident workbook holds more than {MAX_STRINGS} shared strings: not read")
    return out


def read_workbook(path) -> tuple[dict, dict]:
    """({Incident_ID: row}, stats) of the workbook at path (a path or a binary file): the selected rows from
    BACKFILL_FROM on, each {header: text}. Rows are streamed and only the selected ones kept. ValueError when the file
    is not an xlsx workbook, a part of it cannot be read (a damaged member, XML cut short), a sheet is missing or the
    Incidents header is not HEADER."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise ValueError("the incident workbook is not an xlsx file") from e
    try:
        with z:
            return _read(z)
    except (zipfile.BadZipFile, KeyError, SyntaxError, EOFError, zlib.error, IndexError) as e:
        raise ValueError("the incident workbook cannot be read whole: a damaged file, not read") from e


def sheet_rows(z: zipfile.ZipFile, path: str, ss: list[str]):
    """The rows of a sheet as ingest/ny_sprtk.py _rows gives them (rows with no value skipped), counting every physical
    row element as it is parsed, blank ones included: ValueError past MAX_ROWS in the sheet."""
    seen = 0
    with z.open(path) as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag != NS + "row":
                continue
            seen += 1
            if seen > MAX_ROWS:
                raise ValueError(f"the incident workbook's sheet holds more than {MAX_ROWS} rows: not read")
            vals = {}
            for c in el.iter(NS + "c"):
                t, v = c.get("t"), c.find(NS + "v")
                if t == "s" and v is not None:
                    val = ss[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                else:
                    val = v.text if v is not None else None
                if val is not None and str(val).strip() != "":
                    vals[_col(c.get("r"))] = str(val)
            el.clear()
            if vals:
                yield [vals.get(i) for i in range(max(vals) + 1)]


def _bounded(values: list) -> list:
    """A sheet row whose cells are each at most MAX_CELL characters (ValueError otherwise)."""
    for v in values:
        if v is not None and len(v) > MAX_CELL:
            raise ValueError(f"the incident workbook holds a cell of {len(v)} characters, over the limit of {MAX_CELL}: "
                             "not read")
    return values


def _read(z: zipfile.ZipFile) -> tuple[dict, dict]:
    expanded = sum(i.file_size for i in z.infolist())
    if expanded > MAX_UNZIPPED:
        raise ValueError(f"the incident workbook expands to {expanded} bytes, over the limit of {MAX_UNZIPPED}: not read")
    sheets = dict(_sheets(z))
    for name in (SHEET_ROWS, SHEET_META):
        if name not in sheets:
            raise ValueError(f"the incident workbook has no {name} sheet: a changed file, not read")
    ss = shared_strings(z)
    stats = {"sheets": sorted(sheets), "rows": 0, "selected": 0, "selected_by": {}, "long_rows": 0,
             "repeated_ids": 0, "no_date": 0, "filled": {c: 0 for c in NEEDED_COLUMNS}, "air_release_ids": [],
             "left_out": {"before": BACKFILL_FROM, "by_year": {}, "count": 0, "feedlots_milk_or_whey": 0,
                          "milk_or_whey_other": 0, "air_release_only": 0}}
    meta = {}
    for r in sheet_rows(z, sheets[SHEET_META], ss):
        _bounded(r)
        if r and r[0] and len(r) > 1 and r[1] is not None:
            meta[str(r[0]).strip()] = cell_text(r[1])
    missing = [c for c in NEEDED_COLUMNS if not meta.get(c)]
    if missing:
        raise ValueError(f"the incident workbook's Metadata sheet has no definition of {', '.join(missing)}: a changed "
                         "file, not read")
    stats["definitions"] = {c: meta[c] for c in NEEDED_COLUMNS}
    stats["dataset_date"] = excel_day(meta.get("Date of dataset"))
    rows = sheet_rows(z, sheets[SHEET_ROWS], ss)
    head = [cell_text(h) for h in next(rows, None) or []]
    if head != HEADER:
        raise ValueError("the incident workbook's Incidents sheet has other columns: a changed file, not read")
    kept: dict[str, dict] = {}
    lo = stats["left_out"]
    for values in rows:
        _bounded(values)
        if len(values) > len(HEADER):
            stats["long_rows"] += 1
        row = {h: cell_text(values[i]) if i < len(values) else None for i, h in enumerate(HEADER)}
        rid = row.get("Incident_ID") or ""
        if not re.fullmatch(r"\d+", rid):
            continue
        stats["rows"] += 1
        for c in NEEDED_COLUMNS:
            if row.get(c):
                stats["filled"][c] += 1
        why = selection(row)
        if not why:
            if MILK_WORD.search(row.get("Substances") or ""):
                key = "feedlots_milk_or_whey" if (row.get("Program") or "") == FEEDLOTS else "milk_or_whey_other"
                lo[key] += 1
            continue
        day = excel_day(row.get("Incident_Date"))
        if day and day < BACKFILL_FROM:
            lo["by_year"][day[:4]] = lo["by_year"].get(day[:4], 0) + 1
            lo["count"] += 1
            continue
        if air_release_only(row.get("Incident_Types")):
            lo["air_release_only"] += 1
            stats["air_release_ids"].append(rid)
            continue
        if not day:
            stats["no_date"] += 1
        if rid in kept:
            stats["repeated_ids"] += 1
            continue
        row["_selected_by"] = why
        kept[rid] = row
        stats["selected_by"][why] = stats["selected_by"].get(why, 0) + 1
    lo["by_year"] = dict(sorted(lo["by_year"].items()))
    stats["selected"] = len(kept)
    return kept, stats


def check_read(state: dict, kept: dict, stats: dict) -> None:
    """ValueError (the saved records stay) when the read is short of the last good one: no rows, fewer than
    SHORT_SHARE of its rows or of its selected rows, or fewer selected rows than SHORT_SHARE of those saved."""
    prev = (state.get("workbook") or {}).get("stats") or {}
    if not stats.get("rows") or not kept:
        raise ValueError("the incident workbook holds no selected rows: a damaged file, the saved records stay")
    if prev.get("rows") and stats["rows"] < SHORT_SHARE * prev["rows"]:
        raise ValueError(f"the incident workbook holds {stats['rows']} rows where the last read held {prev['rows']}: "
                         "a short file, the saved records stay")
    if prev.get("selected") and len(kept) < SHORT_SHARE * prev["selected"]:
        raise ValueError(f"the incident workbook holds {len(kept)} selected rows where the last read held "
                         f"{prev['selected']}: a short file, the saved records stay")
    saved = state.get("rows") or {}
    if saved and len(kept) < SHORT_SHARE * len(saved):
        raise ValueError(f"the incident workbook holds {len(kept)} selected rows where {len(saved)} are saved: a short "
                         "file, the saved records stay")
    rows_saved = [r["row"] for r in saved.values() if r.get("row") and not r.get("left_file_at")]
    if rows_saved:
        # the selected rows against the saved ones, column by column (the measure a state saved before the file's
        # own was kept can give): a column filled on fewer than SHORT_SHARE of the saved share is cells lost
        lost = [c for c in NEEDED_COLUMNS
                if sum(1 for r in kept.values() if r.get(c)) / len(kept)
                < SHORT_SHARE * sum(1 for r in rows_saved if r.get(c)) / len(rows_saved)]
        if lost:
            raise ValueError(f"the incident workbook's selected rows fill the columns {', '.join(lost)} on fewer rows "
                             "than the saved rows do: cells lost, the saved records stay")
    filled, was = stats.get("filled") or {}, prev.get("filled") or {}
    empty = [c for c in NEEDED_COLUMNS if not filled.get(c)]
    if empty:
        raise ValueError(f"the incident workbook's columns {', '.join(empty)} hold no value: cells lost, the saved "
                         "records stay")
    if prev.get("rows") and was:
        lost = [c for c in NEEDED_COLUMNS if was.get(c) and
                filled.get(c, 0) / stats["rows"] < SHORT_SHARE * was[c] / prev["rows"]]
        if lost:
            raise ValueError(f"the incident workbook's columns {', '.join(lost)} are filled on fewer rows than the "
                             "last read's: cells lost, the saved records stay")


def fold(state: dict, kept: dict, stats: dict, head: dict, at: str) -> None:
    """Merge a good read into state (check_read first): each selected row replaces its saved row; a saved row the
    workbook no longer holds keeps its record (left_file_at)."""
    check_read(state, kept, stats)
    before = ((state.get("workbook") or {}).get("stats") or {}).get("definitions") or {}
    stats["metadata_changed"] = sorted(c for c, t in (stats.get("definitions") or {}).items()
                                       if before.get(c) and before[c] != t)
    saved = state.setdefault("rows", {})
    # a saved row the file still lists but a rule now leaves out is withdrawn, never marked gone from the file
    gone = [rid for rid in stats.get("air_release_ids") or [] if rid in saved]
    for rid in gone:
        del saved[rid]
    stats["withdrawn"] = {"air_release_only": sorted(gone, key=int)} if gone else {}
    said = (stats.get("definitions") or {}).get("Latitude")
    for rid, row in kept.items():
        r = saved.setdefault(rid, {"first_seen_at": at})
        if said:
            r["latitude_definition"] = said     # the definition of the file this row was last read from
        r["row"] = row
        r["last_in_file_at"] = at
        r.pop("left_file_at", None)
    for rid, r in saved.items():
        if rid not in kept and not r.get("left_file_at"):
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
    r = (session or requests).head(URL, headers=HEADERS, timeout=(20, 60), allow_redirects=False)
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
    r = (session or requests).get(URL, headers=HEADERS, timeout=(20, 300), stream=True, allow_redirects=False)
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

def links_of(row: dict) -> list[str]:
    return re.findall(r"\d+", row.get("Linked_Incidents") or "")


def duplicate_groups(rows: dict) -> dict[str, str]:
    """{Incident_ID: the record it duplicates}: selected rows joined by Linked_Incidents, directly or through other
    selected rows, are one group, shown as its lowest Incident_ID; every other member points at that one."""
    parent = {rid: rid for rid in rows}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for rid, r in rows.items():
        for other in links_of(r.get("row") or {}):
            if other in parent and other != rid:
                a, b = root(rid), root(other)
                if a != b:
                    lo, hi = sorted((a, b), key=int)
                    parent[hi] = lo
    return {rid: root(rid) for rid in rows if root(rid) != rid}


def record_kind(types: str | None) -> str:
    t = types or ""
    return "complaint" if COMPLAINT.search(t) and not RELEASE_TYPES.search(t) else "agency_record"


def quantity(subs: str | None) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the manure lines of Substances (QUANTITY); {} when none
    gives a number above zero and a unit."""
    lines = []
    for part in (subs or "").split(";"):
        m = QUANTITY.match(part)
        if m:
            q = Decimal(m.group("n").replace(",", ""))
            if q > 0:
                lines.append((m.group("n"), m.group("u"), q))
    if not lines:
        return {}
    out = {"quantity_as_written": "; ".join(f"{n} {u}" for n, u, _ in lines)}
    if all(u.lower() in ("gallon", "gallons") for _, u, _ in lines):
        total = sum((q for _, _, q in lines), Decimal(0))       # the digits as given: 0.001 stays 0.001
        out["volume_gal"] = float(total)
        out["volume_text"] = format(total, ",f") + (" gallon" if total == 1 else " gallons")
    return out


def _coord(v) -> float | None:
    t = str(v or "").strip()
    return float(t) if re.fullmatch(r"-?\d+(?:\.\d+)?", t) and float(t) != 0 else None


def make_record(rid: str, saved: dict, dup_of: str | None, wb: dict, at: str) -> dict:
    """The farm_release record of a saved row (module docstring)."""
    row = {k: v for k, v in (saved.get("row") or {}).items() if not k.startswith("_")}
    types = row.get("Incident_Types")
    kind = record_kind(types)
    day = excel_day(row.get("Incident_Date"))
    started, sp = F.local_time(f"{day[5:7]}/{day[8:10]}/{day[:4]}", None) if day else (None, None)
    subs = row.get("Substances")
    q = quantity(subs)
    facility = row.get("Source_name")
    animal, basis = S.animal_of(subs, None, facility, [])
    if basis:
        basis = basis.replace("the material", "the substances", 1).replace("the site's name", "the source's name", 1)
    farm = {"record_kind": kind, "animal": animal, "water_reached": "not stated"}
    if subs:
        farm["material_as_written"] = subs
    if basis:
        farm["animal_basis"] = basis
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if facility:
        farm["facility_as_written"] = facility
    if FISH_KILL.search(types or ""):
        farm["fish_kill"] = True
    case_status = row.get("Incident_Status")
    if isinstance(case_status, str) and case_status.strip():
        farm["case_status_as_written"] = case_status      # MPCA's word for its case, as written; never the status
    lat, lon = _coord(row.get("Latitude")), _coord(row.get("Longitude"))
    method = row.get("Coord_method")
    said = saved.get("latitude_definition") or ((wb.get("stats") or {}).get("definitions") or {}).get("Latitude")
    said = re.sub(r"\s+", " ", said).strip() if said else f"{POINT_DEFINITION} {POINT_CAUTION}"
    county = row.get("County")
    raw = {"incident_id": rid, "incident_date": day, "county": f"{county} County" if county else None,
           "municipality": row.get("Municipality"), "state": "MN", "program": row.get("Program"),
           "incident_types": types, "selected_by": (saved.get("row") or {}).get("_selected_by"),
           "coord_method": method, "row": row, "time_zone": TZ_NAME,
           "date_basis": ("Incident_Date, the date the incident occurred as MPCA gives it, a day; the workbook gives no "
                          "report time and no end, and Incident_Status and Closure_Type are the case's state"),
           "workbook": {"last_modified": wb.get("last_modified"), "dataset_date": (wb.get("stats") or {}).get(
               "dataset_date")},
           "_read_at": saved.get("last_in_file_at") or at}
    if started:
        raw["started_basis"] = "incident"
    if lat is not None and lon is not None and method and ADDRESS_MATCH.match(method):
        raw["source_point"] = {"lat": lat, "lon": lon, "coord_method": method}
        raw["_coords_not_used"] = (f'MPCA gives this point by address matching ("{method}"): the address of the source '
                                   f'entity, not the incident\'s place. MPCA defines Latitude as: "{said}" It is not '
                                   "used as the incident's location.")
        lat = lon = None
    elif lat is not None and lon is not None:
        raw["point_basis"] = (f'Latitude and Longitude as MPCA gives them, collection method "{method or "not stated"}". '
                              f'MPCA defines Latitude as: "{said}"')
    else:
        lat = lon = None
    if dup_of:
        raw["duplicate_basis"] = (f"MPCA links this incident to incident {dup_of.rsplit(':', 1)[-1]} "
                                  "(Linked_Incidents); the lowest incident number of linked incidents is the record "
                                  "shown")
    if saved.get("left_file_at"):
        # a row gone from the file keeps its record: no longer listed since the first read without it
        raw["_not_in_file_since"] = saved["left_file_at"]
        raw["no_longer_listed_since"] = saved["left_file_at"][:10]
        raw["last_seen_in_file"] = (saved.get("last_in_file_at") or "")[:10] or None
    return event(source_id=SOURCE_ID, source_record_id=rid, event_type="farm_release", status="unknown",
                 waterbody_text=None, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=started, ended_at=None, time_precision=sp, reported_at=None, published_at=None,
                 source_updated_at=None, fetched_at=saved.get("last_in_file_at") or at, material=subs,
                 volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"), estimate_flag="unknown",
                 authority=AUTHORITY, source_url=URL, raw=raw,
                 parse_error=None if started else "no Incident_Date the reader can read", farm=farm,
                 duplicate_of=dup_of)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved row, oldest Incident_ID first; duplicates by duplicate_groups."""
    every = state.get("rows") or {}
    # a saved row a rule now leaves out (an air release only) is withdrawn here too, before the next read removes it
    off = [rid for rid, r in every.items() if air_release_only((r.get("row") or {}).get("Incident_Types"))]
    rows = {rid: r for rid, r in every.items() if rid not in off}
    dups = duplicate_groups(rows)
    wb = state.get("workbook") or {}
    out = [make_record(rid, rows[rid], f"{SOURCE_ID}:{dups[rid]}" if rid in dups else None, wb, at)
           for rid in sorted(rows, key=int)]
    groups = {}
    for rid, top in dups.items():
        groups.setdefault(top, []).append(rid)
    kinds = {r["source_record_id"]: r["farm"]["record_kind"] for r in out}
    counts = {"records": len(out), "duplicates": len(dups), "duplicate_groups": len(groups),
              "groups_by_size": {}, "complaints": sum(1 for k in kinds.values() if k == "complaint"),
              "shown_complaint_with_agency_record_duplicate": sum(
                  1 for top, ids in groups.items() if kinds.get(top) == "complaint"
                  and any(kinds.get(i) == "agency_record" for i in ids)),
              "address_matched_points": sum(1 for r in out if (r["raw"] or {}).get("source_point")),
              "points": sum(1 for r in out if r.get("lat") is not None),
              "withdrawn": {"air_release_only": len(off)} if off else {}}
    for ids in groups.values():
        n = str(len(ids) + 1)
        counts["groups_by_size"][n] = counts["groups_by_size"].get(n, 0) + 1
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
            kept, stats = read_workbook(saved_file)
            fold(state, kept, stats, {"last_modified": "saved file"}, at)
            note = "read (saved file)"
        elif _hours_since(wb.get("checked_at"), at) >= CHECK_H:
            wb["checked_at"] = at           # the attempt: a check that fails is tried again after the interval
            head = head_workbook(counter, session)
            if head["last_modified"] != wb.get("last_modified") or not state.get("rows"):
                fd, tmp = tempfile.mkstemp(prefix="mn-mpca-", suffix=".xlsx")
                os.close(fd)
                try:
                    size = download_workbook(counter, Path(tmp), session)
                    kept, stats = read_workbook(tmp)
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
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "requests": counter.made, "bytes": size,
            "workbook": {"note": note, **{k: v for k, v in wb.items() if k != "stats"}},
            "workbook_counts": {k: v for k, v in (wb.get("stats") or {}).items() if k != "definitions"},
            "left_out": public_counts((wb.get("stats") or {}).get("left_out"), LEFT_OUT_WORDS),
            "metadata_changed": (wb.get("stats") or {}).get("metadata_changed") or [],
            "rows_saved": len(state.get("rows") or {}),
            "not_in_file": sorted((k for k, r in (state.get("rows") or {}).items() if r.get("left_file_at")
                                   and not air_release_only((r.get("row") or {}).get("Incident_Types"))), key=int),
            **counts, "backfill_from": BACKFILL_FROM,
            "withdrawn": ({k: len(v) for k, v in ((wb.get("stats") or {}).get("withdrawn") or {}).items()}
                          or counts["withdrawn"]), "errors": errors[:5],
            "cadence": f"the workbook's Last-Modified once in {CHECK_H} hours (one HEAD request), the workbook when it "
                       "changes (one GET)"}
    if not state.get("rows"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no workbook read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: workbook {note}; {len(recs)} records, {counts['complaints']} complaints, "
          f"{counts['duplicates']} duplicates; {counter.made} requests")
    return 0 if state.get("rows") else 1


if __name__ == "__main__":
    sys.exit(main())
