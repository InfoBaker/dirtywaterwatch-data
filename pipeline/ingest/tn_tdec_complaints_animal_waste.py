"""TDEC Division of Water Resources complaints filed under "Ag / Animal Waste", as farm waste complaints ->
data/build/events/tn-tdec-complaints-animal-waste.json.

Source (registry tn-tdec-complaints-animal-waste; public, no sign-in)
  "DWR Complaints", an Oracle APEX interactive report of the Tennessee Department of Environment and Conservation's
  Division of Water Resources (https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250; APEX 24.2, region
  DWR_COMPLAINTS). Its page help says: "This report summarizes all complaint-related activities and information
  collected by the DWR staff. The records are presented in a descending order of date when complaint was received."
  The page states no disclaimer and no meaning for its status codes. Its CSV gives eleven columns: ID, Site ID,
  Site, EFO (the field office), County, Permit No, Concerning (a coded subject: 37 values, one of them "Ag / Animal
  Waste"), Status (coded), Received, Investigated, Completed (dates, DD-MON-YYYY). No narrative, no water, no point,
  no quantity and no time of day. Each complaint has a public page (page 34251, "Complaint Details") that the record
  links to; the reader does not read it.

The whole history and the window (measured 2026-12-23)
  The report's default view filters "Received is in the last 3 months", and the report gives at most 10,000 rows
  (its maxRowCount): cleared of its filters (CIR) it gave the first 10,000 of the query's own order, which skipped
  most of 2014 to 2025. A column filter in the address (IR_Concerning, IREQ_CONCERNING) is ignored: the columns are
  mixed-case quoted names. The report's row search is honoured in the address: IR_ROWFILTER with the words
  "Ag / Animal Waste" gives "Row text contains 'Ag / Animal Waste'". With the filters cleared (CIR) it lists the whole
  history, 768 complaints received 2009 to 2026, every year present (2014 49, 2020 28, 2024 21), far under the cap;
  with the report reset to its default (RIR) it lists the concern's complaints of the last three months (2 on
  2026-12-23). The row search matches the words in any column, so the reader keeps a row only when its Concerning is
  exactly the concern (CONCERN, outer spaces aside); any other row the search brings is counted by its Concerning in
  meta.left_out and kept nowhere.

Reads (MODES)
  - "whole" (CIR and the row search): the first run, and again once WHOLE_EVERY_DAYS (7) have passed since the last
    good whole read, so a complaint older than three months whose status TDEC changes, or that TDEC removes or files
    under another concern, is brought up to date within a week.
  - "window" (RIR and the row search): every other daily read, the default view's three months.

Requests (one at a time, PAUSE_S between the two; every GET through the shared transport, common.http_get, with a
browser's headers, the source id and the run's request counter)
  1. The page (page_url(mode); f?p=2005:34250:::NO:CIR:IR_ROWFILTER:Ag%20%2F%20Animal%20Waste for a whole read).
     The host opens a session and redirects to the page in it; the final address holds the session id (SESSION).
     The page must reach the close of its main part; the active filters in its settings (the element
     DWR_COMPLAINTS_control_panel, nothing outside it) must be exactly the mode's (FILTERS: the row search alone for a
     whole read; the row search and "Received is in the last 3 months" for the window), and it must give its row
     count ("1 - 50 of 768"; "of more than 10,000", the report's cap, is a failed read) or, in its data panel read
     whole, the report's own message for no rows, NO_DATA_TEXT (a count of 0). A page that fails these checks ends the
     read before the CSV is asked for.
  2. The CSV (csv_url(mode, session)) in that session with the same items in its own address, no redirect followed,
     asked only when the page counts a row. It must hold exactly COLUMNS, end with a line break, give eleven cells a
     row, a numeric ID on every row and no ID twice, a date in the list's form (25-JUN-2026) or nothing in Received,
     Investigated and Completed, and as many rows as the page counted.
  The host refuses the runner (plain 403); the transport reads it through its proxy tiers, the residential one
  included (data/residential-proxy-hosts.json, "session": true: the page's exit address and cookies carry the CSV).
  Through the residential tier a file is read at most once in the host's 24 hours (no ETag, no Last-Modified): within
  that interval the transport raises Deferred and the run keeps the saved records and writes nothing. Each answer is
  held to MAX_PAGE_BYTES or MAX_CSV_BYTES while it is received (the transport's proxy tiers buffer an answer within
  their own byte budgets before the reader sees it). The run's time limit, RUN_WALL_S (25 minutes), is checked before
  each request, while an answer is received, when it is whole and closed, and before the read is folded: past it
  nothing of the read is folded and the read is made at the next run. After a good read the next is made EVERY_HOURS
  later (daily).
  Cost (2026-12-23): a whole read, the first run's and the weekly one, is the page (about 82 KB) and the CSV (94 KB,
  growing by about 5 KB a year): two requests, about 0.18 MB; a window read is the page (about 39 KB) and a CSV of a
  few rows (365 bytes for 2), or the page alone when the window is empty: about 0.04 MB. The transport's tries of the
  tiers before the one that answers come on top as requests, without bodies.

Failed reads (the saved complaints stay; state.last_failure; the events file ok false with the error)
  A failed request, a bot check (the transport's own words), a redirect on the CSV, an answer over its bound, a page
  without the mode's filters or its count, a CSV that is HTML, re-laid out, cut short, holds a date in another form
  or disagrees with the page's count, and a whole read with no complaint under the concern fold nothing. A whole read
  with fewer complaints than SHORT_SHARE (nine tenths) of the last good whole read, or of the saved complaints still
  listed, is a short answer and refused; a few short is taken. A complaint a good whole read no longer lists under the
  concern keeps its record (raw.no_longer_listed_since, raw.last_seen_in_source). A window read adds and updates
  complaints and never marks one no longer listed (a quiet three months lists none). A cell a later read gives
  empty keeps the saved value (raw.kept_from_an_earlier_read). A first read that fails writes no records; a later
  failed read writes the saved complaints with the feed's health false.

Records (one per complaint ID; event id tn-tdec-complaints-animal-waste:<ID>; event_type farm_release, status
"unknown", no start, no end, no point, no water, no quantity)
  - record_kind "complaint" for every row: TDEC's complaint list, listed and never coloured or traced.
    water_reached "not stated" (no column says whether waste reached a water); no water's name.
  - reported_at is Received, the day's start in the county's zone (time_precision "day"): Eastern in the thirty East
    Tennessee counties of 49 CFR 71.5(d), Central elsewhere and where no county is given (zones.tennessee_zone, as the
    Events Report reader does; raw.time_zone, raw.timezone_note). Investigated and Completed stay in raw, as written
    and as days; neither is ever a start or an end.
  - farm.case_status_as_written is Status as written. "NOV" is TDEC's notice of violation: raw.status_meaning says
    "TDEC issued a notice of violation", and nothing reads it as a release or as waste reaching a water. The other
    statuses ("Referred to other Agency", "No Problem Found", "Closed" ...) are kept as written. Each status seen is
    kept with the day it was first seen (raw.status_history).
  - farm.facility_as_written is Site with its spaces and line breaks made single spaces; raw.site keeps it as
    written. Site ID, EFO, county and Permit No as written (raw); a permit number is kept for a later tie to a
    permit's point and places nothing.
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the site's name, after taking out an animal word
    that names a place (ANIMAL_PLACE: "Turkey Creek", "Horse Creek", "Hog Hollow Road"); the basis quotes the name as
    written.
  - source_url is the complaint's public page (DETAIL_URL, which opens with no session).

Run from pipeline/: python -m ingest.tn_tdec_complaints_animal_waste [--at ISO] [--state PATH] [--out PATH]
    [--raw-dir DIR] [--force] [--page-file page.html --csv-file complaints.csv]
  [--mode whole|window]
  --page-file and --csv-file read saved answers instead of the network (tests, replays), as a whole read unless
  --mode says window; --force reads within EVERY_HOURS; --mode whole makes a run's read a whole one.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import requests

import zones
from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.generic.csv_json import decode_csv
from ingest.tn_transforms import ZONE_NOTE, county_name

SOURCE_ID = "tn-tdec-complaints-animal-waste"
HOST = "dataviewers.tdec.tn.gov"
BASE = f"https://{HOST}/dataviewers/"
CONCERN = "Ag / Animal Waste"
SEARCH = "IR_ROWFILTER:" + quote(CONCERN, safe="")
MODES = {"whole": "CIR", "window": "RIR"}        # the report cleared of its filters, or reset to its default view
REPORT_URL = BASE + "f?p=2005:34250"
DETAIL_URL = BASE + "f?p=2005:34251:::NO:34251:P34251_ROW_ID:{cid}"
SESSION = re.compile(r"[?&]p=2005:34250:(\d{6,20})(?::|&|$)")
CONTROL = f"Row text contains '{CONCERN}'"
WINDOW_FILTER = "Received is in the last 3 months"        # the report's default filter
FILTERS = {"whole": [CONTROL], "window": sorted([CONTROL, WINDOW_FILTER])}
HELP_QUOTE = ("This report summarizes all complaint-related activities and information collected by the DWR staff. "
              "The records are presented in a descending order of date when complaint was received.")
COLUMNS = ["ID", "Site ID", "Site", "EFO", "County", "Permit No", "Concerning", "Status", "Received", "Investigated",
           "Completed"]
DATE_COLUMNS = ("Received", "Investigated", "Completed")
STATE_PATH = BUILD_DIR / "tn-tdec-complaints-animal-waste-state.json"
AUTHORITY = "Tennessee Department of Environment and Conservation, Division of Water Resources (DWR Complaints)"
MAX_ROWS = 10_000            # the report's own cap (maxRowCount): a count at or past it is not the whole history
MAX_PAGE_BYTES = 2_000_000   # the page, held to this while it is received (about 82 KB)
MAX_CSV_BYTES = 5_000_000    # the CSV (94 KB for 768 rows; 10,000 rows would be about 1.2 MB)
SHORT_SHARE = 0.9
PAUSE_S = 1.0                # between two requests to the host
RUN_WALL_S = 25 * 60         # the run's time limit: past it nothing of the read is folded; read at the next run
EVERY_HOURS = 20             # after a good read, the next read is this many hours later (a daily read)
WHOLE_EVERY_DAYS = 7         # a whole read again after this many days; the window's read on the days between
HEADERS = {**BROWSER_HEADERS, "Accept": "text/html,application/xhtml+xml,text/csv;q=0.9,*/*;q=0.8"}
# TDEC's own abbreviation among the statuses, in plain words; every other status is kept as written
STATUS_MEANING = {"NOV": "TDEC issued a notice of violation"}
# an animal word that names a place in a site's name ("Turkey Creek near Holladay, TN", "UNT to Horse Creek", "Hog
# Hollow Road"): taken out before the shared animal rule reads the name; "horse arena in Sale Creek" keeps its horse
PLACE_WORDS = (r"(?:Creek|Branch|River|Fork|Hollow|Holler|Run|Lake|Pond|Springs?|Road|Rd|Lane|Ln|Pike|Highway|Hwy|"
               r"Ridge|Mountain|Mtn|Valley|Bend|Island|Bottom|Gap|Cove|Street|St|Drive|Dr|Trail|Avenue|Ave|Circle|"
               r"Cir|Way|Court|Ct|Hills?|Knob|Bluff)")
ANIMAL_PLACE = re.compile(rf"\b(?:{'|'.join(S._ANIMAL_ALT.values())})\s+{PLACE_WORDS}\b\.?", re.I)
LIMITS = ("A complaint to TDEC's Division of Water Resources filed under \"Ag / Animal Waste\", with the division's "
          "status for it. The list gives the day the division received it, the site, the county and field office "
          "and a permit number where one applies; it gives no time of a release, no water, no point and no "
          "quantity.")
TIME_NOTE = ("Received as the list gives it, a date only, read in the county's zone (Eastern in East Tennessee, "
             "Central elsewhere).")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}


class ReadError(ValueError):
    """An answer that cannot be folded (module docstring, Failed reads)."""


class RunLimit(Exception):
    """The run's time limit passed: nothing of the read is folded; it is made at the next run."""


def page_url(mode: str) -> str:
    return BASE + f"f?p=2005:34250:::NO:{MODES[mode]}:{SEARCH}"


def csv_url(mode: str, session: str) -> str:
    return BASE + f"f?p=2005:34250:{session}:CSV::{MODES[mode]}:{SEARCH}"


PAGE_URL = page_url("whole")
WINDOW_URL = page_url("window")


# ---------------------------------------------------------------- the page

def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def element(page: str, ident: str) -> str | None:
    """The whole <div> element whose id is ident, its descendants included (div tags counted to its own close); None
    when the page has no such element or it never closes (a page cut short)."""
    m = re.search(rf'<div\b[^>]*\bid="{re.escape(ident)}"[^>]*>', page)
    if not m:
        return None
    depth = 0
    for t in re.finditer(r"<div\b[^>]*>|</div\s*>", page[m.start():]):
        depth += -1 if t.group(0).startswith("</") else 1
        if depth == 0:
            return page[m.start():m.start() + t.end()]
    return None


def page_filters(page: str) -> list[tuple[str, bool]]:
    """[(label, checked)] of the report's filters in its settings, the element DWR_COMPLAINTS_control_panel and
    nothing outside it (the row search included); highlights left out."""
    settings = element(page, "DWR_COMPLAINTS_control_panel")
    panel = re.search(r'<ul\b[^>]*class="a-IRR-controls"[^>]*>(.*?)</ul>', settings or "", re.S)
    if not panel:
        return []
    out = []
    for li in re.findall(r"<li\b[^>]*>.*?</li>", panel.group(1), re.S):
        box = re.search(r'<input\b[^>]*data-setting="filter"[^>]*>', li)
        if not box:
            continue
        fid = re.search(r'data-filter-id="([^"]+)"', box.group(0))
        label = re.search(rf'<span\b[^>]*id="control_text_{re.escape(fid.group(1))}"[^>]*>(.*?)</span>', li, re.S) \
            if fid else None
        on = re.search(r'\schecked(?:\s*=\s*"checked"|\s|/|>)', box.group(0)) is not None
        out.append((_text(label.group(1)) if label else "", on))
    return out


NO_DATA_TEXT = "Your search criteria did not match any records in the database."     # the report's own message


def no_rows(page: str) -> bool:
    """Whether the report's data panel, whole, holds the report's message for no rows (NO_DATA_TEXT) and no table."""
    panel = element(page, "DWR_COMPLAINTS_data_panel")
    if panel is None or "a-IRR-table" in panel:
        return False
    m = re.search(r'<div\b[^>]*class="a-IRR-noDataMsg"[^>]*>.*?<span\b[^>]*class="a-IRR-noDataMsg-text"[^>]*>(.*?)'
                  r'</span>\s*</div>', panel, re.S)
    return bool(m) and _text(m.group(1)) == NO_DATA_TEXT


def page_count(page: str) -> int:
    """The report's row count from its pagination ("1 - 50 of 768"), 0 where the report's data panel holds its message
    for no rows ("Your search criteria did not match any records in the database."); ReadError when the page gives
    neither or says "of more than 10,000" (the report's cap)."""
    labels = [_text(x) for x in re.findall(r'class="a-IRR-pagination-label"[^>]*>(.*?)</span>', page, re.S)]
    counts = set()
    for t in labels:
        m = re.fullmatch(r"(\d[\d,]*) - (\d[\d,]*) of (more than )?(\d[\d,]*)", t)
        if not m:
            continue
        if m.group(3):
            raise ReadError("the report counts more rows than it gives (its cap): not the whole history")
        counts.add(int(m.group(4).replace(",", "")))
    if not counts and not labels and no_rows(page):
        return 0
    if len(counts) != 1:
        raise ReadError("the page gives no count of its rows")
    return counts.pop()


def read_page(page: str, mode: str = "whole") -> int:
    """The row count of the report page, after checking its active filters are exactly the mode's (FILTERS);
    ReadError otherwise, and for a page cut short before its main part closes."""
    if "</main>" not in page:
        raise ReadError("the page ends before its main part closes: cut short")
    filters = page_filters(page)
    if not filters:
        raise ReadError("the page shows no row search: not the concern's complaints")
    active = sorted(label for label, on in filters if on)
    if active != FILTERS[mode]:
        raise ReadError("the page's filters are not the row search alone" if mode == "whole" else
                        "the page's filters are not the row search and the default three months")
    n = page_count(page)
    if n >= MAX_ROWS:
        raise ReadError("the report counts as many rows as it can give (its cap): not the whole history")
    return n


def session_of(url: str) -> str:
    """The APEX session id in the page's final address; ReadError when the host or the session is missing."""
    parts = urlsplit(url or "")
    m = SESSION.search("?" + parts.query) if parts.netloc.lower() == HOST else None
    if not m:
        raise ReadError("no session in the page's final address: the handshake changed")
    return m.group(1)


# ---------------------------------------------------------------- the CSV

def read_csv(content: bytes, expected: int | None) -> list[dict]:
    """The rows of the CSV as written ({column: cell}); ReadError for an answer that is HTML, re-laid out, cut short,
    holds an ID twice or disagrees with the page's count (expected; None in a replay without the page)."""
    text = decode_csv(content, {"csv": {"encoding": "utf-8-sig", "invalid_bytes": "cp1252"}})
    if "<html" in text[:500].lower() or "<!doctype" in text[:500].lower():
        raise ReadError("an HTML page, not the CSV")
    if not text.strip():
        if expected == 0:
            return []
        raise ReadError("an empty CSV")
    if not text.endswith(("\n", "\r")):
        raise ReadError("the CSV ends inside a row: cut short")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows or rows[0] != COLUMNS:
        raise ReadError("the CSV's columns changed")
    out, seen = [], set()
    for cells in rows[1:]:
        if len(cells) != len(COLUMNS):
            raise ReadError(f"a CSV row of {len(cells)} cells where the report has {len(COLUMNS)}")
        row = dict(zip(COLUMNS, cells))
        cid = row["ID"].strip()
        if not cid.isdigit():
            raise ReadError("a CSV row without a numeric ID")
        if cid in seen:
            raise ReadError("an ID twice in the CSV")
        if any(row[k].strip() and day_of(row[k]) is None for k in DATE_COLUMNS):
            raise ReadError("a date in a form the list does not use (25-JUN-2026): the list's layout changed")
        seen.add(cid)
        out.append(row)
    if expected is not None and len(out) != expected:
        raise ReadError(f"the CSV gives {len(out)} rows where the page counts {expected}")
    if len(out) >= MAX_ROWS:
        raise ReadError("the CSV gives as many rows as the report can give (its cap): not the whole history")
    return out


def select(rows: list[dict]) -> tuple[list[dict], dict]:
    """(the rows whose Concerning is the concern, {other Concerning: count}): the fixed rule of the source."""
    kept, other = [], {}
    for r in rows:
        c = r.get("Concerning") or ""
        if c.strip() == CONCERN:
            kept.append(r)
        else:
            other[c] = other.get(c, 0) + 1
    return kept, other


# ---------------------------------------------------------------- the records

def day_of(s: str | None) -> str | None:
    """'25-JUN-2026' -> '2026-06-25'; None when it is not such a date."""
    m = re.fullmatch(r"\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s*", s or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return datetime(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def one_line(s: str | None) -> str | None:
    t = " ".join((s or "").split())
    return t or None


def animal_of_site(site: str | None) -> tuple[str, str | None]:
    """(animal, basis) from the site's name by the shared rule, with an animal word that names a place taken out
    first (ANIMAL_PLACE); the basis quotes the name as written."""
    if not site:
        return "not stated", None
    animal, basis = S.animal_of(None, None, ANIMAL_PLACE.sub(" ", site))
    return animal, (f'the site\'s name: "{site}"' if basis else None)


def make_record(cid: str, saved: dict, at: str) -> dict:
    row = saved.get("row") or {}
    site = one_line(row.get("Site"))
    county = county_name(row.get("County"))
    zone = zones.tennessee_zone(county) if county else zones.CENTRAL
    received = day_of(row.get("Received"))
    reported = datetime.fromisoformat(received).replace(tzinfo=ZoneInfo(zone)).isoformat() if received else None
    status = (row.get("Status") or "").strip() or None
    animal, basis = animal_of_site(site)
    farm = {"record_kind": "complaint", "animal": animal, "water_reached": "not stated"}
    if basis:
        farm["animal_basis"] = basis
    if site:
        farm["facility_as_written"] = site
    if status:
        farm["case_status_as_written"] = status
    cell = lambda k: (row.get(k) or "").strip() or None  # noqa: E731
    raw = {"complaint_id": cid, "state": "TN", "site_id": cell("Site ID"), "site": row.get("Site") or None,
           "efo": cell("EFO"), "county": county, "county_as_written": cell("County"), "permit_no": cell("Permit No"),
           "concerning": cell("Concerning"), "status": status,
           "received_as_written": cell("Received"),
           "investigated": day_of(row.get("Investigated")), "investigated_as_written": cell("Investigated"),
           "completed": day_of(row.get("Completed")), "completed_as_written": cell("Completed"),
           "time_zone": zone,
           "timezone_note": ZONE_NOTE.format(zone="Eastern" if zone == zones.EASTERN else "Central",
                                             county=county or "county not given: the state's larger part"),
           "time_note": TIME_NOTE, "start_note": "the list gives no time of a release",
           "record_kind_basis": "a complaint to TDEC's Division of Water Resources, as its complaint list files it",
           "water_basis": "the list has no field for whether waste reached a water",
           "limits": LIMITS, "scope": {"quote": HELP_QUOTE, "url": REPORT_URL},
           "status_history": saved.get("statuses") or [],
           "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("listed_at") or "")[:10] or None}
    if status in STATUS_MEANING:
        raw["status_meaning"] = STATUS_MEANING[status]
    if received is None:
        raw["received_note"] = "the list gives no Received date: no report time"
    if saved.get("kept"):
        raw["kept_from_an_earlier_read"] = saved["kept"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=cid, event_type="farm_release", status="unknown",
                 waterbody_text=None, lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                 time_precision="day" if reported else None, reported_at=reported, published_at=None,
                 source_updated_at=None, fetched_at=saved.get("listed_at") or at, material=None, volume_gal=None,
                 volume_text=None, estimate_flag="unknown", authority=AUTHORITY, advice_text=None,
                 source_url=DETAIL_URL.format(cid=cid), raw=raw, parse_error=None, farm=farm)


def records(state: dict, at: str) -> list[dict]:
    out = [make_record(cid, c, at) for cid, c in (state.get("complaints") or {}).items()]
    out.sort(key=lambda r: (r["reported_at"] or "", int(r["source_record_id"])), reverse=True)
    return out


# ---------------------------------------------------------------- the state

def fold(state: dict, rows: list[dict], at: str, mode: str = "whole") -> int:
    """Merge a read's rows of the concern into state. A whole read: ReadError, before anything is folded, for a read
    with no complaint or a short one; a saved complaint it does not list is marked no longer listed. A window read
    adds and updates only. Returns the new complaints."""
    saved = state.setdefault("complaints", {})
    listed = [k for k, c in saved.items() if not c.get("gone_at")]
    last = state.get("last_total") or 0
    n = len(rows)
    whole = mode == "whole"
    if whole and n == 0:
        raise ReadError("the row search lists no complaint under the concern: the saved complaints stay")
    if whole and n < SHORT_SHARE * last:
        raise ReadError(f"the list gives {n} complaints where the last read gave {last}: a short answer, the saved "
                        "complaints stay")
    if whole and n < SHORT_SHARE * len(listed):
        raise ReadError(f"the list gives {n} complaints where {len(listed)} are saved: a short answer, the saved "
                        "complaints stay")
    added, seen, day = 0, set(), at[:10]
    for row in rows:
        cid = row["ID"].strip()
        seen.add(cid)
        c = saved.get(cid)
        status = (row.get("Status") or "").strip()
        if c is None:
            saved[cid] = {"row": dict(row), "first_seen_at": at, "listed_at": at,
                          "statuses": [{"status": status, "first_seen": day}] if status else []}
            added += 1
            continue
        old, new, kept = c.get("row") or {}, dict(row), list(c.get("kept") or [])
        for k in COLUMNS:
            if not (new.get(k) or "").strip() and (old.get(k) or "").strip():
                new[k] = old[k]                       # a cell given empty keeps the saved value
                if k not in kept:
                    kept.append(k)
            elif (new.get(k) or "").strip() and k in kept:
                kept.remove(k)
        if kept:
            c["kept"] = kept
        else:
            c.pop("kept", None)
        hist = c.setdefault("statuses", [])
        now_status = (new.get("Status") or "").strip()
        if now_status and (not hist or hist[-1].get("status") != now_status):
            hist.append({"status": now_status, "first_seen": day})
        c.update(row=new, listed_at=at)
        c.pop("gone_at", None)
    if whole:
        for cid, c in saved.items():
            if cid not in seen and not c.get("gone_at"):
                c["gone_at"] = at
        state.update(last_whole_at=at, last_total=n)
    else:
        state["last_window_at"] = at
    state.pop("last_failure", None)
    state["last_read_at"] = at
    return added


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    t = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return (t(b) - t(a)).total_seconds() / 3600


# ---------------------------------------------------------------- the network

def _past(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise RunLimit()


def get_answer(url: str, sess, counter, limit: int, follow: bool, deadline: float = float("inf")) -> tuple[str, bytes]:
    """(the final address, the body) of one GET by the shared transport in the run's session, counted; the body held
    to limit bytes while it is received. A redirect where none is followed, a status of 400 or more, or an answer
    over limit is a failed read; RunLimit when the deadline passes before the request, while the answer is received or
    by the time it is whole and closed."""
    _past(deadline)
    _take(counter)
    r = http_get(url, get=sess.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120), stream=True,
                 allow_redirects=follow, request_budget=counter)
    try:
        _past(deadline)
        if r.is_redirect:
            raise ReadError("the host answered with a redirect")
        r.raise_for_status()
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > limit:
            raise ReadError(f"the answer states more than {limit} bytes: not read")
        body, n = [], 0
        for piece in r.iter_content(1 << 16):
            n += len(piece)
            if n > limit:
                raise ReadError(f"the answer passed {limit} bytes: not read")
            body.append(piece)
            _past(deadline)
        final = str(r.url or "")
    finally:
        r.close()
    _past(deadline)                                   # the answer's end and its close count too
    return final, b"".join(body)


def _take(counter) -> None:
    if not counter.take():
        raise ReadError("the run's request budget is spent")


def fetch(mode: str, counter, deadline: float, sess=None) -> tuple[int, bytes]:
    """(the page's row count, the CSV's bytes, b"" when the page counts none) of one read in the mode; ReadError for a
    page that fails its checks (the CSV is then not asked for); RunLimit past the run's time limit."""
    sess = sess or requests.Session()
    sess.headers.update(HEADERS)
    final, body = get_answer(page_url(mode), sess, counter, MAX_PAGE_BYTES, True, deadline)
    try:
        page = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("the page is not text") from e
    total = read_page(page, mode)
    session = session_of(final)
    if total == 0:
        return 0, b""
    time.sleep(PAUSE_S)
    return total, get_answer(csv_url(mode, session), sess, counter, MAX_CSV_BYTES, False, deadline)[1]


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _years(recs: list[dict]) -> dict:
    out: dict[str, int] = {}
    for r in recs:
        y = (r["raw"].get("received_as_written") or "")[-4:]
        out[y or "none"] = out.get(y or "none", 0) + 1
    return dict(sorted(out.items()))


def main(argv=None, get_session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    page_file, csv_file = _arg(argv, "--page-file"), _arg(argv, "--csv-file")
    offline = bool(page_file or csv_file)
    state = read_json(state_path, {}) or {}
    if not offline and "--force" not in argv and out.exists() and \
            _hours_since(state.get("last_read_at"), at) < EVERY_HOURS:
        print(f"{SOURCE_ID}: read at {state['last_read_at']}; the next read after {EVERY_HOURS} hours")
        return 0
    from http_fallback import Deferred, take_barriers, take_route
    from ingest.echo_pacing import Requests
    counter, errors, t0 = Requests(None), [], time.monotonic()
    added, total, left_out, body = 0, None, {}, None
    if offline:
        mode = _arg(argv, "--mode") or "whole"
    else:
        whole_due = _hours_since(state.get("last_whole_at"), at) >= WHOLE_EVERY_DAYS * 24
        mode = "whole" if whole_due or _arg(argv, "--mode") == "whole" else "window"
    if mode not in MODES:
        print(f"{SOURCE_ID}: --mode is whole or window", file=sys.stderr)
        return 2
    try:
        if offline:
            page = Path(page_file).read_text(encoding="utf-8") if page_file else None
            total = read_page(page, mode) if page is not None else None
            body = Path(csv_file).read_bytes() if csv_file else b""
        else:
            total, body = fetch(mode, counter, t0 + RUN_WALL_S, get_session() if get_session else None)
        rows = read_csv(body, total)
        kept, left_out = select(rows)
        if not offline:
            _past(t0 + RUN_WALL_S)                    # nothing is folded after the run's time limit
        added = fold(state, kept, at, mode)
    except Deferred:
        # the residential proxy read this source within its interval and the host gives no validator to ask with:
        # not a failure; the events file stays as the last run wrote it (http_fallback's docstring)
        take_route(SOURCE_ID)
        take_barriers(SOURCE_ID)
        print(f"{SOURCE_ID}: not read this run (read through the residential proxy within its interval); "
              f"{len(state.get('complaints') or {})} complaints kept from the last read")
        return 0
    except RunLimit:
        take_route(SOURCE_ID)
        take_barriers(SOURCE_ID)
        print(f"{SOURCE_ID}: the run's time limit passed during the read; nothing of it is kept, and it is made at "
              "the next run")
        return 0
    except (requests.RequestException, ValueError, OSError) as e:
        errors.append(error_text(e))
        state["last_failure"] = {"at": at, "reason": error_text(e)}
    if not errors and not offline and body:
        digest = hashlib.sha256(body).hexdigest()
        if digest != state.get("csv_sha256"):         # a copy of each CSV that differs from the last one kept
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / f"{stamp()}.csv").write_bytes(body)
            state["csv_sha256"] = digest
    write_json(state_path, state)
    recs = records(state, at)
    comps = state.get("complaints") or {}
    statuses: dict[str, int] = {}
    for r in recs:
        s = r["raw"].get("status") or "none"
        statuses[s] = statuses.get(s, 0) + 1
    meta = {"registry_ids": [SOURCE_ID], "url": REPORT_URL, "read_url": page_url(mode), "mode": mode,
            "concern": CONCERN, "search": CONTROL, "scope": {"quote": HELP_QUOTE, "url": REPORT_URL}, "limits": LIMITS,
            "last_whole_at": state.get("last_whole_at"), "whole_every_days": WHOLE_EVERY_DAYS, "rows_counted": total,
            "left_out": left_out, "new_complaints": added, "complaints_saved": len(comps),
            "records": len(recs), "complaints": len(recs), "agency_records": 0,
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "by_year_received": _years(recs), "by_status": dict(sorted(statuses.items())),
            "requests": counter.made, "run_limit_s": RUN_WALL_S, "every_hours": EVERY_HOURS,
            "time_reading": "Received, a date only, in the county's zone (America/New_York in East Tennessee, "
                            "America/Chicago elsewhere)",
            "errors": errors[:20],
            "cadence": ("once a day: the report page and its CSV, the concern's complaints of the last three months, "
                        "and every complaint under the concern in the first run and once a week")}
    if errors and comps:
        # the saved complaints are the records (a lost events file is written again from them); health stays false
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {mode} read, {total if total is not None else 'no'} rows counted, {len(recs)} complaints "
          f"({added} new, {len(meta['no_longer_listed'])} no longer listed); {counter.made} requests"
          + (f"; failed: {errors[0]}" if errors else ""))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
