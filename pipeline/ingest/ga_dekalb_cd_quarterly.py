"""DeKalb County, Georgia's consent-decree quarterly SSO reports -> data/build/events/ga-dekalb-cd-quarterly.json

Source (registry ga-dekalb-cd-quarterly; operator ga-dekalb-dwm)
  DeKalb County Department of Watershed Management, "Consent Decree" page,
  https://dekalbcountyga.gov/departments/watershed-management/consent-decree (200 to a browser User-Agent on
  2026-11-29): it links every quarterly report from 2012 (titles "DeKalb County 2026 3rd Quarterly Report", "DeKalb
  County 2017 3rd Quarter Report", ...) with the semi-annual and annual reports. The report's own words (Q3 2026,
  quoting Section IX, Paragraph 56 of the Modification to Consent Decree, Civil Action 1:10cv4039-SDG): "Each Quarterly
  SSO Report shall include the date, location, source, time reported, time stopped, estimated volume, receiving water
  (if any), cause, and actions taken to repair or otherwise resolve the cause of all SSOs occurring in the applicable
  three (3) month period". Its definitions: a spill reaches waters of the United States or the State (the Spills
  table); an overflow does not (the Overflows table); building backups and lateral-related issues have tables of
  their own.

Reading (pypdf, plain text, cd_report_common.pdf_pages)
  The Spills and Overflows tables: a row starts with its number and the date reported to DWM; its cells run over
  several lines (the description and the actions wrap), so the lines to the next row are joined and read whole
  (SPILL, OVERFLOW): number, date and time reported (a revised value in parentheses), fish kill and major spill
  flags, estimated gallons (revised), address, city, PASARP area, manhole, pipe size, cause code and description,
  then the capacity determination, rain gauge and rainfall, the receiving stream and its tributary, and the flow
  restoration date and time, the actions and the 24-hour notice and 5-day letter dates to Georgia EPD. A row that
  does not read in full is counted (never quoted) and the report's other rows are kept. Building backups (into a
  building, not a public water) and lateral-related issues are counted per report, not made records.

Records (one per spill or overflow)
  - source_record_id "spill:<year>:<number>" or "overflow:<year>:<number>" (the year of the date reported, the
    report's own number); a row a later report repeats is the same record (the newer copy).
  - started_at: the date and time reported to DWM, the revised one when given (the County revises it to when its
    flow monitoring shows the spill began), in Eastern time, time_precision minute; raw.start_is_upper_bound true
    (the spill began at or before it was reported), raw.start_kind says which. The original and revised values are
    kept as written.
  - ended_at: the Restoration Date and Time (the decree's "time stopped"), status ended; a restoration that does not
    read, or comes before the start, is kept as written and gives no end (status unknown, raw.end_note). A start that
    is dated to the day (a time the clock change skips or repeats, or no time) is compared at the earliest instant its
    time can be (the change itself for a skipped time; the day's start for no time).
  - volume: Estimated Quantity in gallons as written (the revised figure when given), estimate_flag estimated.
  - water: spills name a Receiving Stream or Waterbody and a Tributary ("Unnamed", "N/A" or a named stream): placed
    on the named tributary or else the stream, only when one record of that name reaches DeKalb County
    (cd_report_common.place_on_area; "Shoal Creek" and "Sugar Creek" name several Georgia records), else listed with
    its place. Streams of the County's reports with no record before have NHD records since 2026-12-06 (Stephenson
    Creek, Swift Creek at Stonecrest, North Fork Nancy, Glenn, Morse and March creeks), and the County's spellings of
    streams on file are read inside the County only (SPELLINGS: "Cobb Creek", "Marsh Creek" ...), each checked against
    the reports' addresses. The names with no stream of their own, shared by two records here (Crooked Creek), or
    shared by other streams of the state (Johnson and Corn creeks, Fowler Branch: a record would take every Georgia
    report naming it with no point) stay listed (research/ga/receiving-waters-missing-dekalb.json). Overflows:
    raw.reached_water false (the County's definition), no water.
  - Place: the address and city as written (outfall_name), the manhole id; DeKalb County.
  - One event, one record: a record of the same begin day and street as exactly one row of Georgia EPD's daily spill
    list for a DeKalb permit (ga-epd-spills events file, the previous run's; EPD's location read without the city,
    state and ZIP it ends with), with the same house number (or the same manhole id) when both give one, and no
    different water, is marked its duplicate (link_epd); with no house number on either side the
    two must also name the same water; a house number on one side only links nothing (in doubt, a record shown twice
    is better than a real one hidden).

Cadence: the index at most every INDEX_EVERY_H hours; a report fetched once (by quarter) when it is among the NEWEST
  newest quarters, or with --backfill every listed report from BACKFILL_FROM; a report read by an older parser is
  fetched again once; a failed report stays pending and is tried again every RETRY_H hours, as does one whose new read
  left a page unread and lacks rows the saved read has (the saved rows are kept). A report still pending when its
  retry comes makes the run partial (health false, exit 1, the records written, the quarter named). Only the parsed
  rows are kept (data/build/ga-dekalb-cd-state.json), never the PDF.
Run from pipeline/: python -m ingest.ga_dekalb_cd_quarterly [--backfill] [--file report.pdf --quarter 2026Q3 --out x]
"""
from __future__ import annotations

import argparse
import hashlib
import html as htmllib
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, BROWSER_HEADERS, error_text, event, http_get, now_iso, read_json
from common import write_events, write_json
from ingest import cd_report_common as C

SOURCE_ID = "ga-dekalb-cd-quarterly"
INDEX = "https://dekalbcountyga.gov/departments/watershed-management/consent-decree"
STATE_PATH = BUILD_DIR / "ga-dekalb-cd-state.json"
EPD_EVENTS = EVENTS_DIR / "ga-epd-spills.json"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
DISCHARGER_ID = "ga-dekalb-dwm"
DISCHARGER = "DeKalb County Department of Watershed Management"
PERMITS = ["GA0024147", "GA0026816"]          # Snapfinger Creek and Pole Bridge Creek (data/dischargers.json)
EPD_OPERATORS = {"ga-dekalb-dwm", "ga-ga0026816"}
AUTHORITY = ("DeKalb County Department of Watershed Management, consent-decree quarterly SSO report to EPA and "
             "Georgia EPD (Modification to Consent Decree, Paragraph 56)")
AREA = "DeKalb County"
BOX = (-84.36, 33.60, -84.02, 33.98)        # DeKalb County's extent (west, south, east, north)
# The County's spellings of streams on file, read as those records inside the County's box only (AreaWaters aliases;
# never data/water-aliases.json, whose aliases the site's name matcher indexes statewide: a Georgia report with no point
# naming "Cobb Creek" anywhere would take DeKalb's Cobbs Creek). Each was checked against the reports' own places
# (2026-12-06): the Census-geocoded address's downstream path (USGS NLDI) reaches the record's stream.
SPELLINGS = {
    "cobbs-creek-ga": ["Cobb Creek"],                    # 5 reports (Memorial Dr, Larkspur Ter, Cobbs Branch Dr ...)
    "lucky-shoals-creek-ga": ["Lucky Shoal Creek"],      # Lenora Dr, Tucker
    "panthers-branch-ga": ["Panthers Branch Creek"],     # Panola Industrial Blvd
    "barbashela-creek-ga": ["Barbashela"],               # Chapman Dr, Stone Mountain (the report writes no kind word)
    "snapfinger-creek-ga": ["Lower Snapfinger Creek", "Upper Snapfinger Creek"],    # the County's parts of the creek
    "crooked-creek-decatur-ga": ["Upper Crooked Creek"],  # both Shadow Lakes Dr reports drain to GNIS 325913
    # GNIS and NHD name it March Creek (325991, the only one in Georgia); 1123 Winding Branch Cir lies 6 m from it
    "march-creek-ga": ["Marsh Creek"],
}
BACKFILL_FROM = "2023Q3"
NEWEST = 2
PARSER_VERSION = 1
PLACE_VERSION = 2              # 2 (2026-12-06): new water records and aliases for the reports' streams; match again at once
INDEX_EVERY_H = 6
RETRY_H = 24
ORD = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "first": 1, "second": 2, "third": 3, "fourth": 4}
LINK = re.compile(r"""<a\s[^>]*href=["']([^"']+\.pdf(?:\?[^"']*)?)["'][^>]*>(.*?)</a>""", re.I | re.S)
TITLE_Q = [re.compile(r"(\d{4})\s+(1st|2nd|3rd|4th)\s+Quarter(?:ly)?\s+Report", re.I),
           re.compile(r"(1st|2nd|3rd|4th)\s+Quarter(?:ly)?\s+Report\s+(\d{4})", re.I),
           re.compile(r"\bQ([1-4])\s+(?:Quarterly\s+)?Report\s+(\d{4})", re.I)]
D = r"\d{1,2}/\d{1,2}/\d{4}"
T = r"\d{1,2}:\d{2}(?::\d{2})?"
NUM = r"\d[\d,]*(?:\.\d+)?"
CITIES = ("Avondale Estates|Stone Mountain|Pine Lake|Atlanta|Brookhaven|Chamblee|Clarkston|Conley|Decatur|Doraville|"
          "Dunwoody|Ellenwood|Lithonia|Redan|Scottdale|Stonecrest|Tucker|Lilburn|Snellville|Norcross|Panthersville")
# "Not in a PASARP Area", "No PASARP Area", "Not a PASARP Area", "Not in a PASARP", or the area's code ("I-SF3")
PASARP = r"[Nn]ot?\s+(?:in\s+)?(?:a\s+)?PASARP(?:\s+[Aa]rea)?|[AI]-[A-Z]{1,4}\d{1,2}"
CAP = (r"(?P<det>Non-Capacity|Capacity)\s+(?P<gauge>[A-Z][A-Z0-9]*(?:\s+[A-Z][A-Z0-9]*)?)\s*,?\s*\(?\s*(?P<rain>[\d.]+)\s*\)?\s*"
       r"(?P<att>\*\s*See\s+Attachment\s+A)?\s*(?P<wt>.*?)\s*(?P<resdate>\d{1,2}/\d{1,2}/?\d{4})\s+(?P<restime>\d{1,2}:\d{2}|TBD)"
       r"(?P<tail>.*)$")
# the revised date and time in parentheses are taken loosely ("(2/12/2024" with no closing mark, "(8/28/203)") and
# checked when the record is made; a revised value that does not read is kept as written and not used
HEAD = (rf"^(?P<no>\d{{1,4}})\s+(?P<date>{D})(?:\s*\((?P<rdate>[^)]*?)(?:\)|(?=\s+\d{{1,2}}:)))?\s+(?P<time>{T})"
        r"(?:\s*\((?P<rtime>[^)]*)\))?\s+")
SPILL = re.compile(HEAD + rf"(?P<fish>[YN]|TBD)\s+(?P<major>[YN]|TBD)\s+(?P<gal>{NUM}|TBD)(?:\s*\((?P<rgal>{NUM})\))?\s+"
                   rf"(?P<mid>.+?)\s+{CAP}", re.I)
OVERFLOW = re.compile(HEAD + rf"(?P<gal>{NUM}|TBD)(?:\s*\((?P<rgal>{NUM})\))?\s+(?P<mid>.+?)\s+{CAP}", re.I)
PLACE = re.compile(rf"^(?P<addr>.+?)\s+(?P<city>{CITIES})\s+(?P<pasarp>{PASARP})\s*(?P<rest>.*)$", re.I)
# the cause code: a run of the tables' upper-case codes ("GR", "I&I", "CC/PMP FLR", "RT, BRK LN/STR2", "Outside CON")
# before the description's first word
CAUSE_REST = re.compile(r"^(?P<cause>(?:Outside\s+)?(?:[A-Z0-9][A-Z0-9&/]*(?![a-z'])|&|/)"
                        r"(?:[\s,]+(?:Con\b|CON\b|[A-Z0-9][A-Z0-9&/]*(?![a-z'])|&|/))*)[\s,]*(?P<desc>\S.*)?$")
MH_PIPE = re.compile(r"^(?P<mh>.*?)\s*(?<![\w-])(?P<pipe>\d{1,3}|N/A)\s+(?P<rest>[A-Z].*)$")
ROW_START = re.compile(rf"^\d{{1,4}}\s+{D}\b")
TABLE = re.compile(r"^Table\s+\d+\.\s*(?P<t>.+)$", re.I)
HEADER_LINE = re.compile(r"^(?:\d(?:st|nd|rd|th)\s+Quarter\s+\d{4}\s+(?:Quarterly\s+)?Report.*|.*SSO Tracking.*|"
                         r"Date/Time\s.*|Spill\s+No\.?|Overflow|No\.|Date\s+(?:Spill|Overflow|Building).*|"
                         r"Time\s+(?:Spill|Overflow|Building).*|Reported\s+to.*|DWM.*|\(Revised\)|Fish\s+Kill.*|"
                         r"Quantity\s+in|Gallons.*|DeKalb County Department of Watershed Management.*)$", re.I)
TRIB_WORD = re.compile(r"^(?P<w>.+?\b(?:Creek|River|Branch|Fork|Lake|Tributary))\s+(?P<t>(?:Unnamed|N/A|\d+)|.+?\b(?:Creek|River|Branch|Fork|Lake))$", re.I)
COVER_DATE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
                        r"(\d{1,2}),\s*(\d{4})\b")


class ReadError(ValueError):
    """A report with no Spills table this reader knows: no rows are taken from it."""


# ---------------------------------------------------------------- the index

def quarter_of_title(title: str) -> str | None:
    for i, rx in enumerate(TITLE_Q):
        m = rx.search(title)
        if not m:
            continue
        if i == 0:
            return f"{m.group(1)}Q{ORD[m.group(2).lower()]}"
        if i == 1:
            return f"{m.group(2)}Q{ORD[m.group(1).lower()]}"
        return f"{m.group(2)}Q{m.group(1)}"
    return None


def report_links(page: str, base: str = INDEX) -> dict[str, dict]:
    """{'2026Q3': {url, title}} for each quarterly report the page links (the semi-annual, annual and combined
    reports are not quarterly reports of one quarter)."""
    out: dict[str, dict] = {}
    for href, inner in LINK.findall(page or ""):
        title = " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        if re.search(r"semi|annual|combined|2012-2015", title, re.I):
            continue
        q = quarter_of_title(title)
        if q:
            url = urljoin(base, htmllib.unescape(href.strip())).replace("http://", "https://")
            b, _, qs = url.partition("?")
            keep = [x for x in qs.split("&") if x and x.split("=", 1)[0].lower() not in ("t", "v", "ts", "ver", "version")]
            out.setdefault(q, {"url": b + ("?" + "&".join(keep) if keep else ""),
                               "title": title})
    return out


# ---------------------------------------------------------------- the report

def period_of(q: str) -> list[str]:
    y, n = int(q[:4]), int(q[-1])
    first = date(y, 3 * n - 2, 1)
    last = date(y + (n == 4), 1 if n == 4 else 3 * n + 1, 1) - timedelta(days=1)
    return [first.isoformat(), last.isoformat()]


def published_of(pages: list[str], period: list[str]) -> str | None:
    """The date the report is dated on its title page (page 1 or 2), when on or after the quarter's last day."""
    for text in pages[:3]:
        for m in COVER_DATE.finditer(C.clean(text)):
            try:
                v = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date()
            except ValueError:
                continue
            if v.isoformat() > period[1]:
                return v.isoformat()
    return None


def _kind(title: str) -> str | None:
    t = C.clean(title)
    if re.search(r"\.{4,}", t):
        return None
    if re.search(r"\bSpills\b", t, re.I):
        return "spill"
    if re.search(r"\bOverflows\b", t, re.I):
        return "overflow"
    if re.search(r"Building\s+Back", t, re.I):
        return "backup"
    if re.search(r"Lateral", t, re.I):
        return "lateral"
    return None


def parse_report(pages: list[str]) -> dict:
    """{rows, counts: {spill, overflow, backup, lateral}, not_read: {spill, overflow}}. ReadError when no Spills
    table is found."""
    rows, blocks = [], []
    counts: Counter = Counter()
    ctx = None
    buf: list[str] = []
    seen_spill_table = False

    def close():
        nonlocal buf
        if buf and ctx in ("spill", "overflow"):
            blocks.append((ctx, buf))
        elif buf and ctx in ("backup", "lateral"):
            counts[ctx] += 1
        buf = []

    for text in pages:
        for line in text.split("\n"):
            c = C.clean(line)
            if not c:
                continue
            tm = TABLE.match(c)
            if tm:
                k = _kind(tm.group("t"))
                if k or not re.search(r"\.{4,}", c):
                    close()
                    ctx = k
                    seen_spill_table = seen_spill_table or k == "spill"
                continue
            if c.startswith("Acronyms") or re.match(r"^\d?This spill was", c):
                close()
                if ctx in ("spill", "overflow"):
                    ctx = ctx + "_done"
                continue
            if ctx is None or ctx.endswith("_done"):
                continue
            if ROW_START.match(c):
                close()
                buf = [c]
            elif buf and not HEADER_LINE.match(c):
                buf.append(c)
    close()
    if not seen_spill_table:
        raise ReadError("no Spills table in the report")
    not_read: Counter = Counter()
    for kind, lines in blocks:
        counts[kind] += 1
        r = parse_block(kind, C.clean(" ".join(lines)))
        if r is None:
            not_read[kind] += 1         # counted, never quoted (the row holds an address)
        else:
            rows.append(r)
    return {"rows": rows, "counts": dict(counts), "not_read": dict(not_read), "parser_version": PARSER_VERSION}


def parse_block(kind: str, s: str) -> dict | None:
    s = re.sub(r"\((\d{1,2}/\d{1,2}/[\d ]{4,6})\)", lambda m: "(" + m.group(1).replace(" ", "") + ")", s)
    m = (SPILL if kind == "spill" else OVERFLOW).match(s)
    if not m or _date(m.group("date")) is None:
        return None                     # no row, or a date reported that is no date ("2/30/2026"): not read
    pl = PLACE.match(m.group("mid"))
    if not pl:
        return None
    rest, mh, pipe = pl.group("rest"), None, None
    if kind == "spill":
        mp = MH_PIPE.match(rest)
        if not mp:
            return None
        mh, pipe, rest = mp.group("mh").strip() or None, mp.group("pipe"), mp.group("rest")
    cr = CAUSE_REST.match(rest)
    if not cr:
        return None
    g = m.groupdict()
    water, trib = split_water(g.get("wt") or "") if kind == "spill" else (None, None)
    if kind == "spill" and not water:
        return None
    tail_dates = re.findall(D, g.get("tail") or "")
    return {"kind": kind, "no": g["no"], "date": g["date"], "date_revised": (g.get("rdate") or "").strip() or None,
            "time": g["time"], "time_revised": (g.get("rtime") or "").strip() or None, "fish_kill": g.get("fish"),
            "major_spill": g.get("major"), "gallons": g["gal"], "gallons_revised": g.get("rgal"),
            "address": pl.group("addr"), "city": pl.group("city"), "pasarp": " ".join(pl.group("pasarp").split()),
            "manhole": mh, "pipe_in": pipe, "cause": " ".join(cr.group("cause").split()),
            "description": cr.group("desc"), "determination": g["det"], "rain_gauge": g["gauge"],
            "rain_in": g["rain"], "attachment": bool(g.get("att")), "water": water, "tributary": trib,
            "restoration_date": g["resdate"], "restoration_time": g["restime"],
            "notice_24h": tail_dates[0] if len(tail_dates) > 0 else None,
            "letter_5day": tail_dates[1] if len(tail_dates) > 1 else None}


def split_water(wt: str) -> tuple[str | None, str | None]:
    """(receiving stream, tributary) from the two cells pypdf runs together. The tributary is what follows the first
    "Creek", "River" or "Lake" of the text ("Shoal Creek West Tributary", "Sugar Creek A", "Nancy Creek Unnamed",
    "Pole Bridge Creek Pole Bridge Creek Tributary B"); a text with nothing after it is the stream alone ("Cobb Fowler
    Branch Creek", "Peachtree Branch")."""
    t = " ".join(wt.split())
    if not t:
        return None, None
    m = re.match(r"^(?P<w>.+?)\s+(?P<t>Un-?named(?:/\w+)?|N/A|\d+(?:\.\d+)?|[A-Z](?:-\d+)?)$", t, re.I)
    if m and re.search(r"[A-Za-z]{3}", m.group("w")):
        w, trib = m.group("w"), m.group("t")
        m2 = re.match(r"^(?P<w>.+?\b(?:Creek|River|Lake))\s+(?P<t>\S.*)$", w, re.I)
        return (m2.group("w"), f"{m2.group('t')} {trib}") if m2 else (w, trib)
    m = re.match(r"^(?P<w>.+?\b(?:Creek|River|Lake))\s+(?P<t>\S.*)$", t, re.I)
    if m:
        return m.group("w"), m.group("t")
    return t, None


GENERIC_TRIB = re.compile(r"^(?:Un-?named(?:/\w+)?|N/A|\d+(?:\.\d+)?|[A-Z](?:-\d+)?|(?:\w+\s+)?Tributary(?:\s+\w{1,3})?)$", re.I)


def water_text(stream: str | None, trib: str | None) -> str | None:
    """The water as the table gives it: the stream, an unnamed tributary of it, or the stream with its tributary."""
    if not stream:
        return None
    if not trib or trib.upper() == "N/A":
        return stream
    if re.match(r"^un-?named$", trib, re.I):
        return f"unnamed tributary of {stream}"
    return f"{stream} (tributary: {trib})"


# ---------------------------------------------------------------- records

def _date(s: str) -> date | None:
    s = s.replace(" ", "")
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/?(\d{4})", s)
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def instant(d: date | None, t: str | None) -> datetime | None:
    if d is None or not t or not re.fullmatch(T, t):
        return None
    h, mi = (int(x) for x in t.split(":")[:2])
    if not (0 <= h < 24 and mi < 60):
        return None
    return C.local_instant(d.year, d.month, d.day, h, mi, TZ)


def start_floor(d: date | None, t: str | None) -> datetime | None:
    """The earliest instant a start dated to the day can be: its time at the earliest it can be read (a time the
    spring change skips: the change itself; one the autumn change repeats: its first reading), or the day's start
    when the time does not read. An end before this comes before the start."""
    if d is None:
        return None
    if t and re.fullmatch(T, t):
        h, mi = (int(x) for x in t.split(":")[:2])
        if 0 <= h < 24 and mi < 60:
            return C.earliest_instant(d.year, d.month, d.day, h, mi, TZ)
    return C.earliest_instant(d.year, d.month, d.day, 0, 0, TZ)


def record_id(r: dict) -> str:
    d = _date(r["date"])
    return f"{r['kind']}:{d.year if d else 'x'}:{int(r['no'])}"


def _order(rep: dict) -> tuple:
    return (rep.get("quarter") or "", rep.get("read_at") or "")


def build(state: dict, epd: list[dict] | None = None, places: dict[str, dict] | None = None) -> tuple[list[dict], Counter]:
    by_id: dict[str, tuple[dict, dict]] = {}
    for rep in sorted((v for v in (state.get("reports") or {}).values() if v.get("rows") is not None), key=_order):
        for r in rep["rows"]:
            by_id[record_id(r)] = (rep, r)          # a row a newer report repeats: the newer copy
    waters = C.CachedWaters(places or {})
    recs = [to_record(rid, rep, r, waters) for rid, (rep, r) in by_id.items()]
    links = link_epd(recs, epd if epd is not None else (read_json(EPD_EVENTS, {}) or {}).get("records") or [])
    recs.sort(key=lambda x: (str(x["started_at"]), x["event_id"]), reverse=True)
    return recs, links


def to_record(rid: str, rep: dict, r: dict, waters) -> dict:
    d0 = _date(r["date"])
    rd = _date(r["date_revised"]) if r.get("date_revised") else None
    rt = r["time_revised"] if r.get("time_revised") and re.fullmatch(T, r["time_revised"]) else None
    unread_revision = bool((r.get("date_revised") and rd is None) or (r.get("time_revised") and rt is None))
    revised = bool(rd or rt)
    d1, t1 = rd or d0, rt or r["time"]
    st = instant(d1, t1)
    raw = {"state": "GA", "county": "DeKalb", "time_zone": TZ_NAME, "report_quarter": rep.get("quarter"),
           "report_period": rep.get("period"), "report_url": rep.get("url"), "report_sha256": rep.get("sha256"),
           "table": "Spills" if r["kind"] == "spill" else "Overflows", "number": r["no"],
           "reported_to_dwm_as_written": f"{r['date']} {r['time']}",
           "address": r["address"], "city": r["city"], "pasarp_area": r.get("pasarp"), "manhole": r.get("manhole"),
           "pipe_size_in": r.get("pipe_in"), "cause": r.get("cause"), "description": r.get("description"),
           "capacity_determination": r.get("determination"), "rain_gauge": r.get("rain_gauge"),
           "rainfall_in": r.get("rain_in"), "restoration_as_written": f"{r['restoration_date']} {r['restoration_time']}",
           "notice_24h_to_epd": r.get("notice_24h"), "letter_5day_to_epd": r.get("letter_5day"),
           "operator_permits": PERMITS, "parser_version": rep.get("parser_version"),
           "start_is_upper_bound": True,
           "start_kind": ("the time reported to DeKalb County, as the County revised it" if revised
                          else "the time reported to DeKalb County"),
           "place_note": "the table gives an address and city in DeKalb County; no point is taken from the address"}
    if r.get("date_revised") or r.get("time_revised"):
        raw["reported_to_dwm_revised_as_written"] = f"{r.get('date_revised') or ''} {r.get('time_revised') or ''}".strip()
    if unread_revision:
        raw["revision_note"] = "a revised date or time in the table does not read as one: kept as written, not used"
    if r["kind"] == "spill":
        raw.update(fish_kill=r.get("fish_kill"), major_spill=r.get("major_spill"),
                   receiving_stream_as_written=r.get("water"), tributary_as_written=r.get("tributary"),
                   reached_water=True)
        if r.get("gallons_revised"):
            raw["gallons_original_as_written"] = r["gallons"]
    else:
        raw["reached_water"] = False
        raw["_reached_water_basis"] = ("the County lists it among its overflows, which it defines as releases that do "
                                       "not reach waters of the United States or the State")
    if r.get("attachment"):
        raw["documentary_support"] = "see Attachment A of the report"
    prec = "minute"
    started = st.isoformat() if st else None
    if st is None:
        started, prec = (d1.isoformat() if d1 else None), "day"
        raw["time_note"] = ("the time reported falls in the hour the change to or from daylight time skips or repeats, "
                            "or does not read: the record is dated to the day")
    end = instant(_date(r["restoration_date"]), r["restoration_time"])
    floor = st if st is not None else start_floor(d1, t1)
    status, ended = "unknown", None
    if end is not None and floor is not None and end >= floor:
        status, ended = "ended", end.isoformat()
        raw["ended_at_basis"] = "the table's Restoration Date and Restoration Time (flow restored)"
    else:
        raw["end_note"] = ("the restoration date and time do not read, or come before the time reported: kept as "
                           "written, no end is given")
    gal_text = r.get("gallons_revised") or r["gallons"]
    try:
        gal = round(float(gal_text.replace(",", "")))
    except ValueError:
        gal = None
    names = []
    if r["kind"] == "spill":
        trib = r.get("tributary")
        if trib and not GENERIC_TRIB.match(trib):
            names.append(trib)              # a named tributary first ("Panthers Branch"), then the stream
        names.append(r["water"])
    place = C.place_on_area(names, waters, AREA, raw["reached_water"])
    raw.update(place["raw"])
    wtext = water_text(r.get("water"), r.get("tributary")) if r["kind"] == "spill" else None
    return event(
        source_id=SOURCE_ID, source_record_id=rid, event_type="sso", status=status,
        discharger_id=DISCHARGER_ID, discharger_name=DISCHARGER, npdes_permit=None,
        outfall_id=r.get("manhole") if r.get("manhole") not in (None, "N/A") else None,
        outfall_name=f"{r['address']}, {r['city']}", waterbody_text=wtext,
        water_slugs=place["water_slugs"], water_match=place["water_match"],
        started_at=started, ended_at=ended, time_precision=prec,
        reported_at=None, published_at=rep.get("published"), source_updated_at=None,
        fetched_at=rep.get("read_at") or now_iso(), material="untreated sewage", volume_gal=gal,
        volume_text=f"{gal_text} gallons (estimated)" if gal is not None else None,
        estimate_flag="estimated" if gal is not None else "unknown", authority=AUTHORITY,
        source_url=rep.get("url"), raw=raw)


def _street(s: str | None) -> str:
    from ingest.al_jefferson_county_soa import street_key
    return street_key(s)


HOUSE_NO = re.compile(r"^\s*(\d+(?:-?[A-Z])?(?:\s*[-/&]\s*\d+(?:-?[A-Z])?)?)\b", re.I)


def _house_no(s: str | None) -> str | None:
    """The house number a location begins with ("1234", "1234-1240", "12A"), or None."""
    m = HOUSE_NO.match(s or "")
    return re.sub(r"\s+", "", m.group(1)).upper() if m else None


def place_tail(cities) -> re.Pattern:
    """The city, state and ZIP Georgia EPD's OVERFLOW_LOCATION ends with ("... Road Decatur, Georgia 30030", "...,
    Chamblee, GA 30341"), for the cities given (the County rows' City column) and the reader's list."""
    names = sorted({c.strip() for c in cities if c and c.strip()} | set(CITIES.split("|")), key=len, reverse=True)
    return re.compile(rf"[\s,]+(?:{'|'.join(re.escape(n) for n in names)})\s*,?\s*(?:Georgia|GA)\.?"
                      r"(?:\s*\d{5}(?:-?\d{4})?)?\s*$", re.I)


def _manhole_in(mh: str | None, e: dict) -> bool | None:
    """True when EPD's row gives our manhole id (its outfall id, or the id in its location), False when its outfall id
    is another, None when it gives none."""
    if not mh or mh.upper() == "N/A":
        return None
    ids = [x.strip() for x in mh.split(",") if re.search(r"\d", x)]
    eid = str(e.get("outfall_id") or "").strip()
    if eid:
        return any(C.key(eid) == C.key(x) for x in ids)
    text = str(e.get("outfall_name") or "")
    return True if any(re.search(rf"(?<![\w-]){re.escape(x)}(?![\w-])", text, re.I) for x in ids) else None


def link_epd(records: list[dict], epd: list[dict]) -> Counter:
    """Mark a record duplicate_of Georgia EPD's spill-list row of a DeKalb permit that began the same local day (the
    County's revised date or its date reported) at the same place: the same street with the same house number, or our
    manhole id on EPD's row; with no house number on either side, the same street and the same water. EPD's location
    is compared without the city, state and ZIP it ends with (place_tail). A different house number or manhole id, or
    a house number on one side only, is not the same place (in doubt, no link: a record shown twice is better than a
    real record hidden). Exactly one row and one record must pair that way, and the two must not name different
    waters. The County record is the duplicate: EPD's list is the statewide record, with its 72-hour caution."""
    from build.status import specific_water_keys, waters_differ
    tail = place_tail((r.get("raw") or {}).get("city") for r in records)

    def where(e):
        return tail.sub("", str(e.get("outfall_name") or "")).strip()
    by_day: dict[str, list[dict]] = {}
    for e in epd:
        if e.get("duplicate_of") or not (e.get("npdes_permit") in PERMITS or e.get("discharger_id") in EPD_OPERATORS):
            continue
        d = str(e.get("started_at") or "")[:10]
        if len(d) == 10:
            by_day.setdefault(d, []).append(e)
    counts: Counter = Counter()
    if not by_day:
        return counts

    def days(r):
        out = {str(r["started_at"])[:10]}
        d0 = _date(r["raw"]["reported_to_dwm_as_written"].split()[0])
        if d0:
            out.add(d0.isoformat())
        return out

    def same_place(r, e) -> str | None:
        """None when r and e are the same place, else why not (or "" when they are not even on one street)."""
        raw = r["raw"]
        mh = _manhole_in(raw.get("manhole"), e)
        if mh is False:
            return "not linked: a different manhole"
        same_street = _street(raw.get("address")) == _street(where(e))
        if not same_street and not mh:
            return ""
        a, b = _house_no(raw.get("address")), _house_no(where(e))
        if a and b and a != b:
            return "not linked: a different house number"
        if mh or (a and b):
            return None
        if a or b:
            return "not linked: a house number on one side only"
        ka, kb = specific_water_keys(r.get("waterbody_text")), specific_water_keys(e.get("waterbody_text"))
        if not (ka and kb and any(x in y or y in x for x in ka for y in kb)):
            return "not linked: no house number and not the same water"
        return None

    pairs: dict[str, list[dict]] = {}
    claims: Counter = Counter()
    for r in records:
        cands, why = {}, Counter()
        for d in days(r):
            for e in by_day.get(d, []):
                w = same_place(r, e)
                if w is None:
                    cands[e["event_id"]] = e
                elif w:
                    why[w] += 1
        if cands:
            pairs[r["event_id"]] = list(cands.values())
            for eid in cands:
                claims[eid] += 1
        elif why:
            counts[next(iter(why))] += 1
    for r in records:
        cands = pairs.get(r["event_id"])
        if not cands:
            continue
        if len(cands) > 1 or claims[cands[0]["event_id"]] > 1:
            counts["not linked: several reports of one day and place"] += 1
            continue
        e = cands[0]
        if waters_differ(r, e):
            counts["not linked: the two name different waters"] += 1
            continue
        r["duplicate_of"] = e["event_id"]
        r["raw"]["_duplicate_basis"] = ("Georgia EPD's spill list row of a DeKalb County permit began the same day at "
                                        "the same place")
        counts["linked"] += 1
    return counts


# ---------------------------------------------------------------- reading and running

def read_report(state: dict, quarter: str, info: dict, content: bytes, at: str) -> dict:
    pages, bad_pages = C.pdf_pages(content)
    rep = parse_report(pages)
    period = period_of(quarter)
    rep.update(quarter=quarter, period=period, published=published_of(pages, period), url=info.get("url"),
               sha256=hashlib.sha256(content).hexdigest(), read_at=at, pages_not_read=bad_pages)
    prev = state.setdefault("reports", {}).get(quarter)
    attempt = {"url": rep["url"], "sha256": rep["sha256"], "read_at": at, "rows": len(rep["rows"]),
               "rows_not_read": sum(rep["not_read"].values()), "pages_not_read": bad_pages,
               "parser_version": PARSER_VERSION}
    same_parser = (prev or {}).get("parser_version") == PARSER_VERSION
    why = C.kept_read_reason(prev, row_keys(prev), row_keys(rep), bad_pages, sum(rep["not_read"].values()), same_parser)
    if why is None and same_parser and prev and prev.get("rows") is not None and len(rep["rows"]) < len(prev["rows"]):
        why = "the latest read has fewer rows than the earlier read: the earlier read is kept"
    if why:
        # a copy that reads less completely never replaces the accepted one; one that left a page unread keeps the
        # quarter pending (tried again every RETRY_H hours) with its saved rows
        prev.setdefault("attempts", []).append(attempt)
        if bad_pages:
            p = state.setdefault("pending", {}).get(quarter) or {}
            state["pending"][quarter] = {"url": info.get("url"), "reason": why, "since": p.get("since") or at,
                                         "last_tried": at}
        else:
            state.setdefault("pending", {}).pop(quarter, None)  # read whole: the fuller earlier read stands
        return prev
    rep["attempts"] = ((prev or {}).get("attempts") or []) + [attempt]
    state["reports"][quarter] = rep
    state.setdefault("pending", {}).pop(quarter, None)
    return rep


def row_keys(rep: dict | None) -> set[str]:
    """The record ids of a read's rows: what a later read must not lose."""
    return {record_id(r) for r in (rep or {}).get("rows") or []}


def _hours_since(then: str | None, now: str) -> float:
    if not then:
        return 1e9
    try:
        return (datetime.fromisoformat(now.replace("Z", "+00:00"))
                - datetime.fromisoformat(then.replace("Z", "+00:00"))).total_seconds() / 3600
    except ValueError:
        return 1e9


def due(state: dict, links: dict[str, dict], now: str, backfill: bool) -> list[str]:
    listed = sorted(q for q in links if q >= BACKFILL_FROM)
    newest = set(listed[-NEWEST:])
    reps, pend = state.get("reports") or {}, state.get("pending") or {}
    out = []
    for q in listed:
        rep, p = reps.get(q), pend.get(q)
        if p is not None:
            if _hours_since(p.get("last_tried"), now) >= RETRY_H:
                out.append(q)
            continue
        if rep is None and (backfill or q in newest):
            out.append(q)
        elif rep is not None and (rep.get("parser_version") or 0) < PARSER_VERSION:
            out.append(q)
        elif rep is not None and rep.get("url") != links[q]["url"] and links[q]["url"] not in {
                a.get("url") for a in rep.get("attempts") or [] if a.get("parser_version") == PARSER_VERSION}:
            out.append(q)                   # a new address for the quarter, read once (a kept read is not refetched)
    return out


def retained(prev: dict, state: dict, recs: list[dict]) -> list[dict]:
    have = set(state.get("reports") or {})
    ids = {r["event_id"] for r in recs}
    out = []
    for r in prev.get("records") or []:
        if not isinstance(r, dict) or r.get("event_id") in ids or (r.get("raw") or {}).get("report_quarter") in have:
            continue
        out.append({**r, "raw": {**(r.get("raw") or {}),
                                 "retained_from": "the previous events file (no copy of its report in the state)"}})
    return out


def names_in(state: dict) -> set[str]:
    out = set()
    for rep in (state.get("reports") or {}).values():
        for r in rep.get("rows") or []:
            for n in (r.get("water"), r.get("tributary")):
                if n and not GENERIC_TRIB.match(n):
                    out.add(n)
    return out


def area_waters(data_dir=None) -> C.AreaWaters:
    """Georgia's water records reaching the County's box, with the County's own spellings (SPELLINGS)."""
    return C.AreaWaters.load("GA", BOX, **({"data_dir": data_dir} if data_dir else {}), aliases=SPELLINGS)


def places_for(state: dict, now: str) -> dict[str, dict]:
    return C.placement_cache(state, names_in(state), area_waters, PLACE_VERSION, now)


def _get(url: str):
    return http_get(url, get=requests.get, headers=BROWSER_HEADERS, timeout=(20, 180), source_id=SOURCE_ID)


def run(now: str, state_path: Path = STATE_PATH, out: Path | None = None, get=_get, backfill: bool = False,
        epd: list[dict] | None = None, places: dict | None = None) -> int:
    state = read_json(state_path, {}) or {}
    links = state.get("index_reports") or {}
    if backfill or not links or _hours_since(state.get("index_read_at"), now) >= INDEX_EVERY_H:
        try:
            r = get(INDEX)
            r.raise_for_status()
            found = report_links(r.text)
            if not found:
                raise ReadError("the page lists no quarterly report")
        except (requests.RequestException, ValueError) as e:
            err = f"index not read ({error_text(e)})"
            write_events(SOURCE_ID, [], ok=False, error=err, meta={"index": INDEX}, path=out)
            print(f"{SOURCE_ID}: FAILED {err}", file=sys.stderr)
            return 1
        links = {**links, **found}
        state["index_reports"] = links
        state["index_read_at"] = now
    pend = state.setdefault("pending", {})
    for q in due(state, links, now, backfill):
        try:
            resp = get(links[q]["url"])
            resp.raise_for_status()
            read_report(state, q, links[q], resp.content, now)
        except Exception as e:      # noqa: BLE001 - one report's failure never stops the rest; named, retried daily
            p = pend.get(q) or {}
            code = getattr(getattr(e, "response", None), "status_code", None)
            why = f"the report could not be fetched (HTTP {code})" if code else f"the report could not be read ({type(e).__name__})"
            pend[q] = {"url": links[q]["url"], "reason": why, "since": p.get("since") or now, "last_tried": now}
    place_map = places if places is not None else places_for(state, now)
    write_json(state_path, state)
    recs, elinks = build(state, epd, place_map)
    held = retained(read_json(out if out else EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}, state, recs)
    recs += held
    reps = state.get("reports") or {}
    listed = sorted(q for q in links if q >= BACKFILL_FROM)
    meta = {"registry_ids": [SOURCE_ID], "index": INDEX, "credit": AUTHORITY, "time_zone": TZ_NAME,
            "covers_operator": DISCHARGER_ID, "carried_from": BACKFILL_FROM,
            "reports_read": {q: {"published": v.get("published"), "rows": len(v.get("rows") or []),
                                 "table_rows": v.get("counts"), "rows_not_read": v.get("not_read"),
                                 "read_at": v.get("read_at")} for q, v in sorted(reps.items())},
            "listed_not_read": [q for q in listed if q not in reps and q not in pend],
            "pending": dict(sorted(pend.items())), "epd_links": dict(elinks),
            "placement": dict(Counter("placed" if x["water_slugs"] else ("listed, no record in DeKalb County"
                                                                         if x["raw"].get("_placement") == "listed_only"
                                                                         else "overflow (no water reached)")
                                      for x in recs)),
            "not_records": "building backups and lateral-related issues are counted per report (table_rows), not "
                           "made records",
            "retained_from_previous_events": len(held),
            "cadence": f"the index at most every {INDEX_EVERY_H} hours; each report once; a failed report every {RETRY_H} hours"}
    # a listed report still pending when its retry comes: the run is partial, its records written, health false
    # until the report reads
    stale = [f"the {q} report is still pending: {v['reason']} (since {v.get('since')})" for q, v in sorted(pend.items())
             if _hours_since(v.get("since"), now) >= RETRY_H]
    if stale:
        err = "; ".join(stale)
        write_events(SOURCE_ID, recs, ok=False, partial=True, error=err, meta=meta, path=out)
        print(f"{SOURCE_ID}: PARTIAL {len(recs)} records from {len(reps)} reports; {err}", file=sys.stderr)
        return 1
    path = write_events(SOURCE_ID, recs, meta=meta, path=out)
    problems = [f"{q}: {v['reason']}" for q, v in sorted(pend.items())]
    print(f"{SOURCE_ID}: {len(recs)} records from {len(reps)} reports (EPD links {dict(elinks)}"
          + (f"; pending: {'; '.join(problems)}" if problems else "") + f") -> {path}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true", help=f"read every listed report from {BACKFILL_FROM}")
    ap.add_argument("--file", help="a saved report PDF (needs --quarter and --out)")
    ap.add_argument("--quarter")
    ap.add_argument("--url")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.file:
        if not (a.quarter and a.out):
            ap.error("--file needs --quarter and --out")
        out = Path(a.out)
        state_path = out.with_suffix(".state.json")
        state = read_json(state_path, {}) or {}
        read_report(state, a.quarter, {"url": a.url or Path(a.file).name}, Path(a.file).read_bytes(), now_iso())
        places = places_for(state, now_iso())
        write_json(state_path, state)
        recs, links = build(state, places=places)
        write_events(SOURCE_ID, recs, meta={"registry_ids": [SOURCE_ID], "epd_links": dict(links)}, path=out)
        print(f"{SOURCE_ID}: {len(recs)} records from {a.file}")
        return 0
    out = Path(a.out) if a.out else None
    return run(now_iso(), out.with_suffix(".state.json") if out else STATE_PATH, out, backfill=a.backfill)


if __name__ == "__main__":
    sys.exit(main())
