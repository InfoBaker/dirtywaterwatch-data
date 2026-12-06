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
  History (read 2026-12-06 from 2012): in early 2016 the County found SSOs its staff had not reported; its
  "Supplement to Previously Submitted Quarterly Reports, January 1, 2012 to March 31, 2016" (November 1, 2016; four
  PDFs on the page: "Supplement Cover Letter, Introduction, and 2012 Combined Quarterly Reports" and the 2013, 2014 and
  2015 "Combined Quarterly Reports") restates every spill, overflow and building backup of 2012 to 2015, marks those
  newly reported (*) and renumbers the spills (Q1 2012's spill 34 is the supplement's 39). Its parts are read as
  "2012S" to "2015S" (a year's period each) and the quarterly reports of 2012 to 2015 are not (SUPERSEDED, named in
  meta.superseded); its August 2016 edition ("DeKalb County 2012-2015 Quarterly Reports") lacks the later phases'
  additions and is not read. Q1 2016 is listed twice (the first link is read); Q2 2016's title is "2nd Quarter 2016
  and Cover Letter". Q1 2018 is a scan with no text layer: a standing gap.

Reading, Q4 2021 on (pypdf, plain text, cd_report_common.pdf_pages; parse_report)
  The Spills and Overflows tables: a row starts with its number and the date reported to DWM; its cells run over
  several lines (the description and the actions wrap), so the lines to the next row are joined and read whole
  (SPILL, OVERFLOW): number, date and time reported (a revised value in parentheses), fish kill and major spill
  flags, estimated gallons (revised), address, city, PASARP area, manhole, pipe size, cause code and description,
  then the capacity determination, rain gauge and rainfall (a second gauge when two are named), the receiving stream
  and its tributary, and the flow restoration date and time (a revised value in parentheses: the end), the actions
  and the 24-hour notice and 5-day letter dates to Georgia EPD. Q4 2021 writes the flags "Yes" and "No". A row that
  does not read in full is counted (never quoted) and the report's other rows are kept. Building backups (into a
  building, not a public water) and lateral-related issues are counted per report, not made records.

Reading, 2012 to Q3 2021: the SSO Tracking Sheets (cd_report_common.pdf_layout and table_rows; parse_sheets)
  A table per kind with its column labels on every page ("Spill No.", "Overflow No.", "Building Back-up No.",
  "Lateral Issue No.") and no "Table N." heading. Until Q2 2021 there is no column between the description and the
  receiving stream, and plain text runs them together ("GREASE BLOCKED MAIN PANTHERS BRANCH CREEK"); some reports draw
  a whole row as one line moved cell by cell. So the tables are read by position: each row is the band between the
  borders drawn above and below its number, each column the space between the vertical borders, and the columns are
  mapped by what they hold (sheet_columns: the restoration date is the first column of dates after the description;
  the layouts with and without the city, manhole, PASARP and capacity columns, and Q1 2016's overflow table with no
  city, cause or restoration). A row starts at its number whose next cell begins with a date (a revised date after
  it in parentheses, "(10/10 /2020)", "(spill date 2/6/2020)", read as the County's revision; the cell on centred
  lines or drawn lower). A page whose columns do not map is not read (its rows counted, the page named in
  meta.reports_read[q].pages_not_mapped); so is a page whose text starts more rows than position finds (the difference
  counted), and a table page whose layout cannot be read at all, which also keeps the report pending (below). The cells as written, upper case included; a time with seconds or AM/PM
  ("12:17:00 PM(12:15)") reads as the clock time with its revision, kept as written in raw; a time reported that is
  no clock time ("UNK", none) dates the record to the day; dates written with two digits of the year ("01/04/12", in
  notice and restoration cells) read as 20yy.
  Every era: a row whose date reported lies more than a year from the report's period is a typo ("5/26/3022",
  "6/25/29" in Q2 2019): counted, not read (rows_dated_outside_period).

Records (one per spill or overflow)
  - source_record_id "spill:<year>:<number>" or "overflow:<year>:<number>" (the year of the date reported, the
    report's own number); a row a later report repeats (the same date reported and address) is the same record (the
    newer copy). Two different rows under one year and number (Q4 2021's spills 212 to 221, dated January 2022, and Q4
    2022's own; a mistyped year) are both kept, the older as "<id>:<the quarter of the report that first listed it>";
    a row is compared with every row of its year and number, so a later repeat of the older row updates that record.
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
    Creek, Swift Creek at Stonecrest, North Fork Nancy, Glenn, Morse and March creeks; after the history back-fill,
    Camp Creek at Tucker, Fowler Branch, Corn and Lullwater creeks, and Pine Mountain and Tom George creeks from the
    NHD high-resolution lines: research/ga/receiving-waters-missing-dekalb-history.json), and the County's spellings
    of streams on file are read inside the County only (SPELLINGS: "Cobb Creek", "Marsh Creek", "Entrenchment Creek",
    "North Crooked Creek" ...), each checked against the reports' addresses, and the tracking sheets' misspellings of
    a stream's own name ("Southfork Peachtree Creek", "Indain Creek"). Fowler Branch and Corn Creek share their names
    with one other Georgia stream each, which has a record too, so a Georgia report naming either with no point is
    placed only where its town ties it. The names with no stream of their own (Perimeter Creek, Peachtree Branch, Blue
    Creek: unnamed NHD lines), shared by several records here (Crooked Creek), shared by other streams of the state
    with no record (Johnson and Clarks creeks: a record would take every Georgia report naming it with no point), and
    the ponds stay listed (research/ga/dekalb-waters-check.json). Overflows: raw.reached_water false (the County's
    definition), no water.
  - Place: the address and city as written (outfall_name; the address alone where the table gives no city), the
    manhole id; DeKalb County. A row the supplement marks newly reported carries raw.newly_reported.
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
  retry comes makes the run partial (health false, exit 1, the records written, the quarter named), and so, from its
  first read, does a read that left a page unread (pdf_pages or pdf_layout): its rows are kept and the report stays
  pending until a read takes every page. A report fetched
  whole that cannot be read (a scan: no-text-layer, confirmed at the source; a layout not read: layout-check) is kept
  apart in state "unread", fetched again only for a new address or parser, and is a gap counted in meta.gap_ledger and
  listed in meta.barriers (ingest/standing_gaps.py): the run exits 1 and is partial while a gap is new or not yet
  standing, 0 once it stands; one of the NEWEST reports in a layout not read keeps the run partial. Only the parsed
  rows are kept (data/build/ga-dekalb-cd-state.json), never the PDF.
Run from pipeline/: python -m ingest.ga_dekalb_cd_quarterly [--backfill] [--file report.pdf --quarter 2026Q3 --out x]
  (a part of the supplement: --quarter 2012S)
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
from ingest import standing_gaps as SG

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
    "barbashela-creek-ga": ["Barbashela", "Barbarshela Creek"],  # Chapman Dr (no kind word); S Hairston Rd, Q4 2016
    "snapfinger-creek-ga": ["Lower Snapfinger Creek", "Upper Snapfinger Creek",     # the County's parts of the creek
                            "Snapfinger"],
    # both Shadow Lakes Dr reports drain to GNIS 325913; "North Crooked Creek" (the tracking sheets, 2012-2023): 19 of
    # 21 traced addresses drain to it, the County's name for this Crooked Creek against the one to the South River
    "crooked-creek-decatur-ga": ["Upper Crooked Creek", "North Crooked Creek", "North Cooked Creek"],
    # GNIS and NHD name it March Creek (325991, the only one in Georgia); 1123 Winding Branch Cir lies 6 m from it
    "march-creek-ga": ["Marsh Creek"],
    # the tracking sheets' misspellings of the record's own name (2012-2021), each checked 2026-12-06 against the
    # reports that use it: their geocoded addresses drain to the record's stream (USGS NLDI), two of fourteen traced
    # South Fork addresses at the edge of its basin aside (research/ga/dekalb-spellings-check.json)
    "south-fork-peachtree-creek-ga": ["South Fork of Peachtree Creek", "Southfork Peachtree Creek",
                                      "South Fork Peachtee Creek"],
    # "North Peachtree Creek" (2015-2021) since the back-fill: 4 of 4 traced addresses drain to the North Fork
    "north-fork-peachtree-creek-ga": ["Northfork Peachtree Creek", "N. Fork Peachtree Creek",
                                      "North Fork Peachtee Creek", "Nork Fork Peachtree Creek", "North Peachtree Creek"],
    "indian-creek-scottdale-ga": ["Indain Creek"],
    "burnt-fork-creek-ga": ["Burtn Fork Creek", "Burn Fork Creek"],
    # after the history back-fill (2026-12-06), each checked the same way against the reports that use it
    # (research/ga/dekalb-spellings-check.json): the County's other names and misspellings of streams on file
    "intrenchment-creek-ga": ["Entrenchment Creek"],                 # 8 of 8 traced addresses (GNIS 325966)
    "shoal-creek-candler-mcafee-ga": ["Shoals Creek"],
    "conley-creek-ga": ["Conley Crrek"],
    "pole-bridge-creek-ga": ["Pole Bridge"],
    # the County's Fowler Branch and Camp Creek (records since the back-fill): its other forms of their names
    "fowler-branch-ga": ["Fowler Branch Creek", "Fowler Creek", "Cobbs Creek Fowler Branch"],
    "camp-creek-tucker-ga": ["Camping Creek"],
}
# a revised date inside the date cell's brackets; a year of more than four digits ("12/28/20214") is no date, and the
# revision is kept as written
REVISED_DATE = re.compile(r"(?<!\d)\d{1,2}/\d{1,2}/\s*(?:\d{4}|\d{2})(?!\d)")
BACKFILL_FROM = "2012Q1"            # read through the 2016 supplement for 2012 to 2015 (SUPERSEDED)
NEWEST = 2
PARSER_VERSION = 2             # 2 (2026-12-06): the tracking sheets, Yes/No flags, revised restorations, "Outside Con"
PLACE_VERSION = 4              # 4 (2026-12-06): the back-fill's streams and spellings; 3: the tracking sheets'
#                                misspellings (SPELLINGS); 2: new records and aliases
INDEX_EVERY_H = 6
RETRY_H = 24
ORD = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "first": 1, "second": 2, "third": 3, "fourth": 4}
LINK = re.compile(r"""<a\s[^>]*href=["']([^"']+\.pdf(?:\?[^"']*)?)["'][^>]*>(.*?)</a>""", re.I | re.S)
TITLE_Q = [re.compile(r"(\d{4})\s+(1st|2nd|3rd|4th)\s+Quarter(?:ly)?\s+Report", re.I),
           re.compile(r"(1st|2nd|3rd|4th)\s+Quarter(?:ly)?\s+Report\s+(\d{4})", re.I),
           re.compile(r"\bQ([1-4])\s+(?:Quarterly\s+)?Report\s+(\d{4})", re.I),
           re.compile(r"^(1st|2nd|3rd|4th)\s+Quarter\s+(\d{4})\b", re.I)]     # "2nd Quarter 2016 and Cover Letter"
# the parts of the County's Supplement to Previously Submitted Quarterly Reports of November 1, 2016 ("DeKalb County
# Supplement Cover Letter, Introduction, and 2012 Combined Quarterly Reports", "DeKalb County 2013 Combined Quarterly
# Reports"): its tables replace the quarterly reports of 2012 to 2015 (SUPERSEDED)
SUPPLEMENT_TITLE = re.compile(r"\b(20\d\d)\s+Combined\s+Quarterly\s+Reports\b", re.I)
SUPERSEDED = ("2012Q1", "2015Q4")
D = r"\d{1,2}/\d{1,2}/\d{4}"
T = r"\d{1,2}:\d{2}(?::\d{2})?"
NUM = r"\d[\d,]*(?:\.\d+)?"
CITIES = ("Avondale Estates|Avondale|Stone Mountain|Pine Lake|Atlanta|Brookhaven|Chamblee|Clarkston|Conley|Decatur|Doraville|"
          "Dunwoody|Ellenwood|Lithonia|Redan|Scottdale|Stonecrest|Tucker|Lilburn|Snellville|Norcross|Panthersville")
# "Not in a PASARP Area", "No PASARP Area", "Not a PASARP Area", "Not in a PASARP", "Not in The PASARP Area", "Not sure"
# (Q4 2021), or the area's code ("I-SF3")
PASARP = r"[Nn]ot?\s+(?:in\s+)?(?:(?:a|the)\s+)?PASARP(?:\s+[Aa]rea)?|[Nn]ot\s+sure|[AI]-[A-Z]{1,4}\d{1,2}"
# a second rain gauge when the County names two ("Capacity RGINTREN11, (0.70) RGSHO3, (0.93) Doolittle Creek", Q4 2021
# to Q2 2022; a footnote mark "1" may stand before it)
CAP = (r"(?P<det>Non-Capacity|Capacity)\s+(?P<gauge>[A-Z][A-Z0-9]*(?:\s+[A-Z][A-Z0-9]*)?)\s*,?\s*\(?\s*(?P<rain>[\d.]+)\s*\)?\s*"
       r"(?:\d?\s*(?P<gauge2>RG[A-Z0-9]+)\s*,?\s*\(\s*(?P<rain2>[\d.]+)\s*\)\s*)?"
       r"(?P<att>\*\s*See\s+Attachment\s+A)?\s*(?P<wt>.*?)\s*(?P<resdate>\d{1,2}/\d{1,2}/?\d{4})"
       r"(?:\s*\((?P<rresdate>\d{1,2}/\d{1,2}/\d{4})\))?\s+(?P<restime>\d{1,2}:\d{2}|TBD)(?:\s*\((?P<rrestime>\d{1,2}:\d{2})\))?"
       r"(?P<tail>.*)$")
# the revised date and time in parentheses are taken loosely ("(2/12/2024" with no closing mark, "(8/28/203)") and
# checked when the record is made; a revised value that does not read is kept as written and not used
HEAD = (rf"^(?P<no>\d{{1,4}})\s+(?P<date>{D})(?:\s*\((?P<rdate>[^)]*?)(?:\)|(?=\s+\d{{1,2}}:)))?\s+(?P<time>{T})"
        r"(?:\s*\((?P<rtime>[^)]*)\))?\s+")
SPILL = re.compile(HEAD + rf"(?P<fish>Yes|No|[YN]|TBD)\s+(?P<major>Yes|No|[YN]|TBD)\s+(?P<gal>{NUM}|TBD)(?:\s*\((?P<rgal>{NUM})\))?\s+"
                   rf"(?P<mid>.+?)\s+{CAP}", re.I)
OVERFLOW = re.compile(HEAD + rf"(?P<gal>{NUM}|TBD)(?:\s*\((?P<rgal>{NUM})\))?\s+(?P<mid>.+?)\s+{CAP}", re.I)
PLACE = re.compile(rf"^(?P<addr>.+?)\s+(?P<city>{CITIES})\s+(?P<pasarp>{PASARP})\s*(?P<rest>.*)$", re.I)
# the cause code: a run of the tables' upper-case codes ("GR", "I&I", "CC/PMP FLR", "RT, BRK LN/STR2", "Outside CON")
# before the description's first word
CAUSE_REST = re.compile(r"^(?P<cause>(?:Outside\s+Con\b|(?:Outside\s+)?(?:[A-Z0-9][A-Z0-9&/]*(?![a-z'])|&|/))"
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
    """A report with no Spills table this reader knows: no rows are taken from it (a standing gap, layout-check)."""


class NoTextLayer(ReadError):
    """A scanned report: its pages carry no text to read (a standing gap, no-text-layer)."""


# ---------------------------------------------------------------- the index

def quarter_of_title(title: str) -> str | None:
    for i, rx in enumerate(TITLE_Q):
        m = rx.search(title)
        if not m:
            continue
        if i == 0:
            return f"{m.group(1)}Q{ORD[m.group(2).lower()]}"
        if i in (1, 3):
            return f"{m.group(2)}Q{ORD[m.group(1).lower()]}"
        return f"{m.group(2)}Q{m.group(1)}"
    return None


def report_links(page: str, base: str = INDEX) -> dict[str, dict]:
    """{'2026Q3': {url, title}} for each quarterly report the page links, and {'2012S': ...} for each year's part of
    the County's November 2016 supplement of 2012 to 2015. The semi-annual and annual reports are not quarterly
    reports; the supplement's August 2016 edition ("DeKalb County 2012-2015 Quarterly Reports") is replaced by the
    November edition, which adds the SSOs its later phases found."""
    out: dict[str, dict] = {}
    for href, inner in LINK.findall(page or ""):
        title = " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        sup = SUPPLEMENT_TITLE.search(title)
        if re.search(r"semi|annual|2012-2015", title, re.I) or (re.search(r"combined", title, re.I) and not sup):
            continue
        q = f"{sup.group(1)}S" if sup else quarter_of_title(title)
        if q:
            url = urljoin(base, htmllib.unescape(href.strip())).replace("http://", "https://")
            b, _, qs = url.partition("?")
            keep = [x for x in qs.split("&") if x and x.split("=", 1)[0].lower() not in ("t", "v", "ts", "ver", "version")]
            out.setdefault(q, {"url": b + ("?" + "&".join(keep) if keep else ""),
                               "title": title})
    return out


# ---------------------------------------------------------------- the report

def period_of(q: str) -> list[str]:
    """The quarter's first and last days; a year's for a part of the 2016 supplement ("2012S")."""
    if q.endswith("S"):
        return [f"{q[:4]}-01-01", f"{q[:4]}-12-31"]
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
            "rain_in": g["rain"], "rain_gauge_2": g.get("gauge2"), "rain_in_2": g.get("rain2"),
            "attachment": bool(g.get("att")), "water": water, "tributary": trib,
            "restoration_date": g["resdate"], "restoration_time": g["restime"],
            "restoration_date_revised": g.get("rresdate"), "restoration_time_revised": g.get("rrestime"),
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


GENERIC_TRIB = re.compile(r"^(?:Un-?named(?:/\w+)?|Unname\s*d|N/A|UNK|UKN|None|\d+(?:\.\d+)?|[A-Z](?:-\d+)?|"
                          r"(?:\w+\s+)?Tributary(?:\s+\w{1,3})?)$", re.I)


def water_text(stream: str | None, trib: str | None) -> str | None:
    """The water as the table gives it: the stream, an unnamed tributary of it, or the stream with its tributary."""
    if not stream:
        return None
    if not trib or trib.upper() == "N/A":
        return stream
    if re.match(r"^un-?name\s*d$", trib, re.I):
        return f"unnamed tributary of {stream}"
    return f"{stream} (tributary: {trib})"


# ---------------------------------------------------------------- the tracking sheets (2012 to Q3 2021)

# The County's reports before Q4 2021 (and its 2016 supplement of 2012-2015) are "SSO Tracking Sheets": a table per
# kind with its column labels on each page ("Spill No.", "Overflow No.", "Building Back-up No.", "Lateral Issue No.")
# and no "Table N." heading. Their cells run together in plain text with no column between the description and the
# receiving water, so they are read by position (cd_report_common.table_rows): the columns are mapped by what they hold
# (SHEET_LAYOUTS), and a page whose columns do not map is not read (its rows counted, never guessed).
SHEET_LABEL = re.compile(r"(Spill\s*No|Overflow\s*No|Building\s*Back-?\s*up\s*No|Lateral\s*(?:Issue\s*)?No)", re.I)
SHEET_KIND = {"spil": "spill", "over": "overflow", "buil": "backup", "late": "lateral"}
FLAG = re.compile(r"^(?:Y|N|YES|NO|TBD|UNK)?$", re.I)
GAL_CELL = re.compile(r"^(?:\d[\d,\s]*(?:\.\d+)?(?:\s*\(\s*\d[\d,\s]*\))?|UNK|UKN|N/?A|TBD|UNKNOWN)?$", re.I)
PIPE_CELL = re.compile(r"^(?:\d{1,3}(?:\s+\d/\d)?(?:\s*(?:in\.?|\"|''))?(?:\s*(?:&|/|,|AND)\s*\d{1,3})*|N/?A|UNK|-)?$", re.I)
CAP_CELL = re.compile(r"capacity", re.I)
PASARP_CELL = re.compile(rf"^(?:{PASARP}|)$", re.I)
WATER_CELL = re.compile(r"creek|river|branch|lake|fork|pond|tributary|stream|drain", re.I)
# the columns between the city (or the address) and the restoration date, by count
SHEET_LAYOUTS = {
    "spill": {6: ["manhole", "pipe", "cause", "desc", "water", "trib"],
              7: ["pasarp", "manhole", "pipe", "cause", "desc", "water", "trib"],
              8: ["manhole", "pipe", "cause", "desc", "det", "gauge", "water", "trib"],
              9: ["pasarp", "manhole", "pipe", "cause", "desc", "det", "gauge", "water", "trib"]},
    "overflow": {3: ["city", "cause", "desc"], 4: ["city", "pasarp", "cause", "desc"],
                 5: ["city", "cause", "desc", "det", "gauge"], 6: ["city", "pasarp", "cause", "desc", "det", "gauge"]}}


def _share(rows: list[list[str]], ci: int, rx: re.Pattern) -> float | None:
    vals = [r[ci] for r in rows if ci < len(r) and r[ci]]
    return sum(1 for v in vals if rx.search(v)) / len(vals) if vals else None


def sheet_columns(kind: str, rows: list[list[str]]) -> tuple[dict | None, str | None]:
    """({field: column}, None) for a page's rows of one table, or (None, why) when its columns do not map. Spills:
    number, date and time reported, fish kill, major spill, gallons, address, then the city (absent in Q1 2017's sheet,
    whose seventh column is the pipe size), PASARP area, manhole, pipe size, cause, description, capacity determination
    and rain gauge (Q3 2021), receiving stream and tributary, and the restoration date (the first column of dates after
    them) and time, the 24-hour notice and 5-day letter. Overflows: number, date, time, gallons, address, then the
    city, PASARP area, cause, description (and the capacity columns) before the restoration date; Q1 2016's overflow
    table has no city, cause or restoration columns."""
    n = len(rows[0]) if rows else 0
    if not rows or any(len(r) != n for r in rows):
        return None, "rows of different widths"
    dates = [ci for ci in range(n) if (_share(rows, ci, C.CELL_DATE) or 0) >= 0.6]
    if kind == "spill":
        f = {"no": 0, "date": 1, "time": 2, "fish": 3, "major": 4, "gal": 5, "addr": 6}
        if n < 16:
            return None, f"{n} columns"
        if any((_share(rows, f[k], FLAG) or 1) < 0.9 for k in ("fish", "major")):
            return None, "the fish kill or major spill column holds other values"
        if (_share(rows, 5, GAL_CELL) or 1) < 0.9:
            return None, "the gallons column holds other values"
        res = next((ci for ci in dates if ci >= 11), None)
        if res is None:
            return None, "no restoration date column"
        start = 8
        if (_share(rows, 7, PIPE_CELL) or 0) >= 0.9 and res - 7 == 5:
            names = ["pipe", "cause", "desc", "water", "trib"]           # Q1 2017: no city and no manhole columns
            start = 7
        else:
            f["city"] = 7
            names = SHEET_LAYOUTS["spill"].get(res - start)
        if not names:
            return None, f"{res - start} columns between the city and the restoration date"
        f.update(zip(names, range(start, res)))
        if "pasarp" in f and (_share(rows, f["pasarp"], PASARP_CELL) or 0) < 0.9:
            return None, "no PASARP column where one is expected"
        if (_share(rows, f["pipe"], PIPE_CELL) or 1) < 0.8:
            return None, "the pipe size column holds other values"
        if "det" in f and (_share(rows, f["det"], CAP_CELL) or 0) < 0.8:
            return None, "no capacity determination column where one is expected"
        if (_share(rows, f["water"], WATER_CELL) or 0) < 0.6:
            return None, "the receiving stream column holds other values"
    elif kind == "overflow":
        f = {"no": 0, "date": 1, "time": 2, "gal": 3, "addr": 4}
        if n < 6:
            return None, f"{n} columns"
        if (_share(rows, 3, GAL_CELL) or 1) < 0.9:
            return None, "the gallons column holds other values"
        res = next((ci for ci in dates if ci >= 6), None)
        if res is None:
            return f, None              # Q1 2016: number, date, time, gallons, address, action, results, comments
        names = SHEET_LAYOUTS["overflow"].get(res - 5)
        if not names:
            return None, f"{res - 5} columns between the address and the restoration date"
        f.update(zip(names, range(5, res)))
        if "pasarp" in f and (_share(rows, f["pasarp"], PASARP_CELL) or 0) < 0.9:
            return None, "no PASARP column where one is expected"
    else:
        return None, "not a table this reader reads"
    f.update(resdate=res, restime=res + 1)
    later = [ci for ci in dates if ci > res + 1]
    if kind == "spill" and later:
        f["notice"] = later[0]
        if len(later) > 1 and later[1] == later[0] + 1:
            f["letter"] = later[1]
    return f, None


CLOCK = r"\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?"
# a date cell ("8/21/2013", "10/6/2021 (10/5/2021)", "1/3/2019- (12/28/18)", "3/2/2020 9:50:00 AM(09:30)": the time
# written into it) and a time cell ("15:57", "12:41(12:15)", "12:17:00 PM(12:15)")
DATE_REV = re.compile(rf"^(?P<d>\d{{1,2}}/\d{{1,2}}/\d{{2,4}})-?(?:\s+(?P<t>{CLOCK}))?(?:\s*\((?P<r>[^)]*)\)?)?$", re.I)
TIME_REV = re.compile(rf"^(?P<t>{CLOCK})(?:\s*\((?P<r>[^)]*)\)?)?$", re.I)


def clock(s: str | None) -> str | None:
    """"9:50:00 AM" -> "9:50", "12:17:00 PM" -> "12:17", "15:57" -> "15:57"; None when it is no clock time."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*([AP]M)?", (s or "").strip(), re.I)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), m.group(2), (m.group(3) or "").upper()
    if ap and not 1 <= h <= 12:
        return None
    h = (h % 12) + (12 if ap == "PM" else 0) if ap else h
    return f"{h}:{mi}"
GAUGE_CELL = re.compile(r"(?P<att>\*\s*See\s+Attachment\s+A)?\s*(?P<gauge>[A-Z][A-Z0-9]*(?:\s+[A-Z][A-Z0-9]*)?)?\s*,?\s*"
                        r"\(?\s*(?P<rain>[\d.]+)?\s*\)?\s*(?P<att2>\*\s*See\s+Attachment\s+A)?", re.I)


def sheet_row(kind: str, f: dict, cells: list[str]) -> dict | None:
    """One row of a tracking sheet as the reader's row (parse_block's fields), or None when its number or date
    reported does not read. A time reported that is not a clock time ("UNK", none, "730") is kept as written and the
    record is dated to the day; "9:50:00 AM" reads as 9:50."""
    def cell(k):
        return " ".join((cells[f[k]] if k in f and f[k] < len(cells) else "").split()) or None
    m = C.ROW_NO.match(cell("no") or "")
    date_cell, time_cell = (re.sub(r"\s*:\s*", ":", cell(k) or "") for k in ("date", "time"))
    if not TIME_REV.match(time_cell) and re.match(rf"^{D}\s+\d", date_cell):
        date_cell, time_cell = date_cell + time_cell, ""     # a date and time written past the date cell's border
    d = DATE_REV.match(date_cell)
    if not (m and d and _date(d.group("d"))):
        return None
    t = TIME_REV.match(time_cell)
    if t:
        written, time_r = t.group("t"), (t.group("r") or "").strip() or None
    elif d.group("t") and not time_cell:
        written, time_r = d.group("t"), (d.group("r") or "").strip() or None
    else:
        written, time_r = time_cell, None
    time_w = clock(written) or written
    date_rw = None if d.group("t") else ((d.group("r") or "").strip() or None)
    # "(10/10 /2020)", "(spill date 2/6/2020)", "(spill started date 8/14/2019)": the date the County revised it to
    dm = REVISED_DATE.search(date_rw or "")
    date_r = re.sub(r"\s+", "", dm.group(0)) if dm else date_rw
    if time_r and clock(time_r):
        time_r = clock(time_r)
    gal = re.sub(r"\s+", "", cell("gal") or "") or None
    rgal = None
    if gal and "(" in gal:
        gal, _, rgal = gal.partition("(")
        rgal = rgal.rstrip(")") or None
    res_d = DATE_REV.match(cell("resdate") or "")
    res_t = TIME_REV.match(cell("restime") or "")
    city, addr = cell("city"), cell("addr")
    if city and addr and C.key(city) == C.key(addr):
        city = None                     # the County repeated the address in the City cell
    g = GAUGE_CELL.fullmatch(cell("gauge") or "") if "gauge" in f else None
    row = {"kind": kind, "no": m.group(1), "newly_reported": bool(m.group(2)), "layout": "tracking sheet",
           "date": d.group("d"), "date_revised": date_r, "time": time_w, "time_revised": time_r,
           "time_as_written": written if written != time_w else None,
           "date_revised_as_written": date_rw if date_rw != date_r else None,
           "fish_kill": cell("fish"), "major_spill": cell("major"), "gallons": gal or "", "gallons_revised": rgal,
           "address": addr or "", "city": city, "pasarp": cell("pasarp"), "manhole": cell("manhole"),
           "pipe_in": cell("pipe"), "cause": cell("cause"), "description": cell("desc"),
           "determination": cell("det"), "rain_gauge": (g.group("gauge") if g else None) or (None if g else cell("gauge")),
           "rain_in": g.group("rain") if g else None, "attachment": bool(g and (g.group("att") or g.group("att2"))),
           "water": cell("water"), "tributary": cell("trib"),
           "restoration_date": res_d.group("d") if res_d else (cell("resdate") or ""),
           "restoration_time": (clock(res_t.group("t")) or res_t.group("t")) if res_t else (cell("restime") or ""),
           "restoration_time_as_written": res_t.group("t") if res_t and clock(res_t.group("t")) != res_t.group("t") else None,
           "restoration_date_revised": (res_d.group("r") or "").strip() or None if res_d else None,
           "restoration_time_revised": (res_t.group("r") or "").strip() or None if res_t else None,
           "notice_24h": cell("notice"), "letter_5day": cell("letter")}
    if kind == "overflow":
        for k in ("fish_kill", "major_spill", "manhole", "pipe_in", "water", "tributary", "notice_24h", "letter_5day"):
            row[k] = None
    return row


def page_kinds(pages: list[str]) -> list[str | None]:
    """The table each page holds, from its column labels; a page with none continues the page before; a page with
    labels of two tables is None (not read)."""
    out, kind = [], None
    for text in pages:
        ks = {SHEET_KIND[m.group(1)[:4].lower()] for m in SHEET_LABEL.finditer(text or "")}
        if len(ks) > 1:
            out.append(None)
            kind = None
            continue
        kind = next(iter(ks)) if ks else kind
        out.append(kind)
    return out


# a row's first text line: its number and the date reported on one line (a row whose date cell is drawn on lines of
# its own does not start a text line this way; position finds it, so the text gives a floor, not the count)
TEXT_ROW = re.compile(r"(?m)^[ \t]*\d{1,4}[ \t]*\*{0,2}'?[ \t]+\d{1,2}/\d{1,2}/\d{2,4}\b")


def parse_sheets(pages: list[str], layout: list[dict | None]) -> dict:
    """{rows, counts, not_read, pages_not_mapped, layout_pages_not_read, layout} for a tracking-sheet report (the shape
    parse_report gives). A page of the Spills or Overflows table whose layout could not be read (pdf_layout's None)
    is a page not mapped: its rows (as many as its text starts) counted not read, the page counted in
    layout_pages_not_read (read_report keeps the report pending). A page whose text starts more rows than position
    finds counts the difference not read and is named. ReadError when no page holds a Spills table."""
    rows, counts, not_read, unmapped, failed = [], Counter(), Counter(), [], 0
    kinds = page_kinds(pages)
    for i, kind in enumerate(kinds):
        page = layout[i] if i < len(layout) else None
        if kind is None:
            continue
        in_text = len(TEXT_ROW.findall(pages[i] or ""))
        if page is None:
            if kind in ("spill", "overflow"):
                failed += 1
                not_read[kind] += in_text
                counts[kind] += in_text
                unmapped.append({"page": i + 1, "table": kind, "rows": in_text,
                                 "why": "the page's layout could not be read"})
            continue
        anchors, cells, how = C.table_rows(page)
        if kind in ("spill", "overflow") and in_text > len(anchors):
            missing = in_text - len(anchors)
            not_read[kind] += missing           # rows the text starts that position does not find: counted
            counts[kind] += missing
            unmapped.append({"page": i + 1, "table": kind, "rows": missing,
                             "why": f"{in_text} rows in the page's text, {len(anchors)} found by position"})
        if not anchors:
            continue
        counts[kind] += len(anchors)
        if kind not in ("spill", "overflow"):
            continue
        f, why = sheet_columns(kind, cells)
        if f is None:
            not_read[kind] += len(anchors)       # counted, never quoted
            unmapped.append({"page": i + 1, "table": kind, "rows": len(anchors), "why": why})
            continue
        for c in cells:
            r = sheet_row(kind, f, c)
            if r is None:
                not_read[kind] += 1
            else:
                rows.append(r)
    if not counts.get("spill"):
        raise ReadError("no Spills table in the report")
    return {"rows": rows, "counts": dict(counts), "not_read": dict(not_read), "pages_not_mapped": unmapped,
            "layout_pages_not_read": failed, "layout": "tracking sheet", "parser_version": PARSER_VERSION}


# ---------------------------------------------------------------- records

def _date(s: str) -> date | None:
    """A date as the County writes it: "7/6/2026", "7/62026" (a slash lost), or with two digits of the year in the
    tracking sheets' notice and restoration cells ("01/04/12": 2012)."""
    s = s.replace(" ", "")
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/?(\d{4})", s) or re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2})", s)
    if not m:
        return None
    try:
        y = int(m.group(3))
        return date(y if y >= 100 else 2000 + y, int(m.group(1)), int(m.group(2)))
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


def same_row(a: dict, b: dict) -> bool:
    """One spill or overflow in two reports: the same date reported and the same address."""
    return _date(a.get("date") or "") == _date(b.get("date") or "") and C.key(a.get("address")) == C.key(b.get("address"))


def _order(rep: dict) -> tuple:
    return (rep.get("quarter") or "", rep.get("read_at") or "")


def build(state: dict, epd: list[dict] | None = None, places: dict[str, dict] | None = None) -> tuple[list[dict], Counter]:
    groups: dict[str, list[list]] = {}          # year and number -> [[record id, report, row, first quarter], ...]
    for rep in sorted((v for v in (state.get("reports") or {}).values() if v.get("rows") is not None), key=_order):
        for r in rep["rows"]:
            base = record_id(r)
            group = groups.setdefault(base, [])
            hit = next((e for e in group if same_row(e[2], r)), None)
            if hit is not None:
                hit[1], hit[2] = rep, r             # a row a newer report repeats: the newer copy, under its id
                continue
            # another spill under the same year and number (Q4 2021's numbers carried into January 2022, a year
            # mistyped): both are kept; the newest takes the plain id, the one it displaces the quarter of the report
            # that first listed it
            plain = next((e for e in group if e[0] == base), None)
            if plain is not None:
                rid, n = f"{base}:{plain[3]}", 2
                while any(e[0] == rid for e in group):
                    rid, n = f"{base}:{plain[3]}:{n}", n + 1
                plain[0] = rid
            group.append([base, rep, r, rep.get("quarter")])
    by_id = {e[0]: (e[1], e[2]) for group in groups.values() for e in group}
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
           "reported_to_dwm_as_written": f"{r['date']} {r.get('time_as_written') or r['time']}".strip(),
           "address": r["address"], "city": r["city"], "pasarp_area": r.get("pasarp"), "manhole": r.get("manhole"),
           "pipe_size_in": r.get("pipe_in"), "cause": r.get("cause"), "description": r.get("description"),
           "capacity_determination": r.get("determination"), "rain_gauge": r.get("rain_gauge"),
           "rainfall_in": r.get("rain_in"),
           "restoration_as_written": f"{r['restoration_date']} {r.get('restoration_time_as_written') or r['restoration_time']}".strip(),
           "notice_24h_to_epd": r.get("notice_24h"), "letter_5day_to_epd": r.get("letter_5day"),
           "operator_permits": PERMITS, "parser_version": rep.get("parser_version"),
           "start_is_upper_bound": True,
           "start_kind": ("the time reported to DeKalb County, as the County revised it" if revised
                          else "the time reported to DeKalb County"),
           "place_note": ("the table gives an address and city in DeKalb County; no point is taken from the address"
                          if r.get("city") else "the table gives an address in DeKalb County; no point is taken from "
                                                "the address")}
    if r.get("layout"):
        raw["report_layout"] = r["layout"]
    if r.get("newly_reported"):
        raw["newly_reported"] = ("the County marks it newly reported: an SSO its 2016 review of service requests found "
                                 "and the quarterly reports of the time did not list")
    if r.get("date_revised") or r.get("time_revised"):
        raw["reported_to_dwm_revised_as_written"] = (f"{r.get('date_revised_as_written') or r.get('date_revised') or ''} "
                                                     f"{r.get('time_revised') or ''}").strip()
    if unread_revision:
        raw["revision_note"] = "a revised date or time in the table does not read as one: kept as written, not used"
    if r["kind"] == "spill":
        raw.update(fish_kill=r.get("fish_kill"), major_spill=r.get("major_spill"),
                   receiving_stream_as_written=r.get("water"), tributary_as_written=r.get("tributary"),
                   reached_water=True)
        if not r.get("water"):
            raw["water_note"] = "the County lists it among its spills (reached a water) with no receiving stream named"
        if r.get("gallons_revised"):
            raw["gallons_original_as_written"] = r["gallons"]
    else:
        raw["reached_water"] = False
        raw["_reached_water_basis"] = ("the County lists it among its overflows, which it defines as releases that do "
                                       "not reach waters of the United States or the State")
    if r.get("attachment"):
        raw["documentary_support"] = "see Attachment A of the report"
    if r.get("rain_gauge_2"):
        raw.update(rain_gauge_2=r["rain_gauge_2"], rainfall_in_2=r.get("rain_in_2"))
    prec = "minute"
    started = st.isoformat() if st else None
    if st is None:
        started, prec = (d1.isoformat() if d1 else None), "day"
        raw["time_note"] = ("the time reported falls in the hour the change to or from daylight time skips or repeats, "
                            "or does not read: the record is dated to the day")
    # the County's revised restoration in parentheses ("1/4/2023 (1/5/2023) 12:00"), when it reads, else the one written
    rres_d = _date(r["restoration_date_revised"]) if r.get("restoration_date_revised") else None
    rres_t = r.get("restoration_time_revised") if re.fullmatch(T, r.get("restoration_time_revised") or "") else None
    if r.get("restoration_date_revised") or r.get("restoration_time_revised"):
        raw["restoration_revised_as_written"] = " ".join(
            x for x in (r.get("restoration_date_revised"), r.get("restoration_time_revised")) if x)
    end = instant(rres_d or _date(r["restoration_date"]), rres_t or r["restoration_time"])
    floor = st if st is not None else start_floor(d1, t1)
    status, ended = "unknown", None
    if end is not None and floor is not None and end >= floor:
        status, ended = "ended", end.isoformat()
        raw["ended_at_basis"] = ("the table's Restoration Date and Restoration Time (flow restored)" if not (rres_d or rres_t)
                                 else "the table's Restoration Date and Restoration Time as the County revised them "
                                      "(flow restored)")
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
        if r.get("water"):
            names.append(r["water"])
    place = C.place_on_area(names, waters, AREA, raw["reached_water"])
    raw.update(place["raw"])
    wtext = water_text(r.get("water"), r.get("tributary")) if r["kind"] == "spill" else None
    return event(
        source_id=SOURCE_ID, source_record_id=rid, event_type="sso", status=status,
        discharger_id=DISCHARGER_ID, discharger_name=DISCHARGER, npdes_permit=None,
        outfall_id=r.get("manhole") if r.get("manhole") not in (None, "N/A") else None,
        outfall_name=", ".join(x for x in (r["address"], r.get("city")) if x) or None, waterbody_text=wtext,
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

def parse_any(pages: list[str], content: bytes) -> dict:
    """The report's rows: by its "Table N." headings (Q4 2021 on, parse_report), else as tracking sheets read by
    position (parse_sheets). NoTextLayer when the pages hold no text (a scan); ReadError when neither finds a Spills
    table."""
    if sum(len(C.clean(t)) for t in pages) < 40 * max(1, len(pages)) and not any(SHEET_LABEL.search(t) for t in pages):
        raise NoTextLayer("the report is a scanned image with no text layer")
    try:
        return parse_report(pages)
    except ReadError:
        layout, _ = C.pdf_layout(content)
        return parse_sheets(pages, layout)


def read_report(state: dict, quarter: str, info: dict, content: bytes, at: str) -> dict:
    pages, bad_pages = C.pdf_pages(content)
    rep = parse_any(pages, content)
    bad_pages += rep.get("layout_pages_not_read") or 0      # a table page whose positions could not be read
    period = period_of(quarter)
    rep["rows"], late = in_period(rep["rows"], period)
    for r in late:                      # a date reported a year or more from the report's period: a typo ("5/26/3022")
        rep["not_read"][r["kind"]] = rep["not_read"].get(r["kind"], 0) + 1
    if late:
        rep["rows_dated_outside_period"] = len(late)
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
                                         "last_tried": at, "pages_not_read": bad_pages}
        else:
            state.setdefault("pending", {}).pop(quarter, None)  # read whole: the fuller earlier read stands
        return prev
    rep["attempts"] = ((prev or {}).get("attempts") or []) + [attempt]
    state["reports"][quarter] = rep
    state.setdefault("unread", {}).pop(quarter, None)
    if bad_pages:
        # a read that left a page unread is kept (it loses no saved row) and the report stays pending: tried again
        # every RETRY_H hours, the run partial until a read takes every page
        p = state.setdefault("pending", {}).get(quarter) or {}
        state["pending"][quarter] = {
            "url": info.get("url"), "since": p.get("since") or at, "last_tried": at, "pages_not_read": bad_pages,
            "reason": f"the read left {bad_pages} page{'s' if bad_pages > 1 else ''} unread: its rows are not read"}
    else:
        state.setdefault("pending", {}).pop(quarter, None)
    return rep


def in_period(rows: list[dict], period: list[str]) -> tuple[list[dict], list[dict]]:
    """(rows, rows set apart): a row whose date reported falls more than a year before or after the report's period
    is a typo the County made in the year ("6/27/2721", "6/25/29" in Q2 2019): counted, not read, never guessed."""
    lo = date.fromisoformat(period[0]) - timedelta(days=366)
    hi = date.fromisoformat(period[1]) + timedelta(days=366)
    keep, out = [], []
    for r in rows:
        d = _date(r.get("date") or "")
        (keep if d and lo <= d <= hi else out).append(r)
    return keep, out


def mark_unread(state: dict, quarter: str, info: dict, content: bytes, err: ReadError, at: str) -> None:
    """A report fetched whole that this reader cannot read: a scan (no-text-layer, confirmed at the source) or a layout
    it does not know (layout-check). Kept apart from pending (it is not fetched again every day): listed as a standing
    gap, fetched again when its address changes or the parser changes."""
    prev = (state.get("unread") or {}).get(quarter) or {}
    scan = isinstance(err, NoTextLayer)
    state.setdefault("unread", {})[quarter] = {
        "url": info.get("url"), "sha256": hashlib.sha256(content).hexdigest(),
        "cause": "no-text-layer" if scan else "layout-check", "reason": str(err),
        "since": prev.get("since") if prev.get("cause") == ("no-text-layer" if scan else "layout-check") else at,
        "last_tried": at, "parser_version": PARSER_VERSION}
    state.setdefault("pending", {}).pop(quarter, None)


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


def superseded(q: str) -> bool:
    """A quarter of 2012 to 2015: its report is replaced by the County's November 2016 supplement (read instead)."""
    return SUPERSEDED[0] <= q <= SUPERSEDED[1] and "Q" in q


def listed_quarters(links: dict[str, dict]) -> list[str]:
    return sorted(q for q in links if q >= BACKFILL_FROM and not superseded(q))


def due(state: dict, links: dict[str, dict], now: str, backfill: bool) -> list[str]:
    listed = listed_quarters(links)
    newest = set(listed[-NEWEST:])
    reps, pend, unread = state.get("reports") or {}, state.get("pending") or {}, state.get("unread") or {}
    out = []
    for q in listed:
        rep, p, u = reps.get(q), pend.get(q), unread.get(q)
        if u is not None and rep is None:
            if (u.get("parser_version") or 0) < PARSER_VERSION or u.get("url") != links[q]["url"]:
                out.append(q)               # a scan or an unknown layout: again only for a new address or parser
            continue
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
        except ReadError as e:      # fetched whole, not readable: a scan or a layout this reader does not know
            mark_unread(state, q, links[q], resp.content, e, now)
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
    unread = {q: v for q, v in (state.get("unread") or {}).items() if q in links and q not in reps}
    listed = listed_quarters(links)
    meta = {"registry_ids": [SOURCE_ID], "index": INDEX, "credit": AUTHORITY, "time_zone": TZ_NAME,
            "covers_operator": DISCHARGER_ID, "carried_from": BACKFILL_FROM,
            "reports_read": {q: {"published": v.get("published"), "rows": len(v.get("rows") or []),
                                 "table_rows": v.get("counts"), "rows_not_read": v.get("not_read"),
                                 **({"pages_not_mapped": v["pages_not_mapped"]} if v.get("pages_not_mapped") else {}),
                                 "read_at": v.get("read_at")} for q, v in sorted(reps.items())},
            "listed_not_read": [q for q in listed if q not in reps and q not in pend and q not in unread],
            "unread": {q: v.get("reason") for q, v in sorted(unread.items())},
            "superseded": {q: f"{q[:4]}S" for q in sorted(links) if superseded(q)},
            "superseded_note": ("the County's Supplement to Previously Submitted Quarterly Reports (November 1, 2016) "
                                "restates every SSO of 2012 to 2015 after its review of service requests, adding those "
                                "not reported before (marked newly reported) and renumbering the spills; its tables are "
                                "read for those years and the quarterly reports it supplements are not"),
            "pending": dict(sorted(pend.items())), "epd_links": dict(elinks),
            "placement": dict(Counter("placed" if x["water_slugs"] else ("listed, no record in DeKalb County"
                                                                         if x["raw"].get("_placement") == "listed_only"
                                                                         else "overflow (no water reached)")
                                      for x in recs)),
            "not_records": "building backups and lateral-related issues are counted per report (table_rows), not "
                           "made records",
            "retained_from_previous_events": len(held),
            "cadence": f"the index at most every {INDEX_EVERY_H} hours; each report once; a failed report every {RETRY_H} hours"}
    # the reports fetched whole that cannot be read are standing gaps (ingest/standing_gaps.py): a scan is confirmed
    # at the source and stands from its second run; a layout this reader does not know stands after three
    prev_doc = read_json(out if out else EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}
    verdict = SG.reconcile(prev_doc.get("meta"), [unread_gap(q, v) for q, v in sorted(unread.items())], now)
    meta.update(SG.meta_fields(verdict, notes=GAP_NOTES))
    # a listed report still pending when its retry comes, or one of the newest reports in a layout this reader does
    # not know: the run is partial, its records written, health false until the report reads
    newest = set(listed[-NEWEST:])
    stale = [f"the {q} report is still pending: {v['reason']} (since {v.get('since')})" for q, v in sorted(pend.items())
             if _hours_since(v.get("since"), now) >= RETRY_H or v.get("pages_not_read")]
    stale += [f"the {q} report is not read: {v['reason']}" for q, v in sorted(unread.items())
              if q in newest and v.get("cause") != "no-text-layer"]
    stale += verdict.problems()
    if stale:
        err = "; ".join(stale)
        write_events(SOURCE_ID, recs, ok=False, partial=True, error=err, meta=meta, path=out)
        print(f"{SOURCE_ID}: PARTIAL {len(recs)} records from {len(reps)} reports; {err}", file=sys.stderr)
        return 1
    path = write_events(SOURCE_ID, recs, meta=meta, path=out)
    problems = [f"{q}: {v['reason']}" for q, v in sorted(pend.items())]
    print(f"{SOURCE_ID}: {len(recs)} records from {len(reps)} reports (EPD links {dict(elinks)}; {verdict.summary()}"
          + (f"; pending: {'; '.join(problems)}" if problems else "") + f") -> {path}")
    return verdict.exit_code


GAP_BARRIER = {"no-text-layer": "scanned image, no text layer", "layout-check": "report layout not read"}
GAP_NOTES = {"scanned image, no text layer": lambda n: (f"{n} quarterly report"
                                                        f"{' is a scanned image' if n == 1 else 's are scanned images'} "
                                                        "with no text to read. We list each with its address and when "
                                                        "we first saw it."),
             "report layout not read": lambda n: (f"{n} quarterly report{'' if n == 1 else 's'} could not be read in "
                                                  "the layout we read. We list each with its address and when we first "
                                                  "saw it.")}


# reports checked by hand and recorded as scans with no text layer (standing from their first run, ingest/standing_gaps.py
# "recorded"): the 2018 Q1 report, every page an image (checked 2026-12-06 in the history build and its review); without
# this the backfill's first run exits 1 on it and the refresh's backfill step stops before the state is saved
RECORDED_SCANS = {"2018Q1"}


def unread_gap(q: str, v: dict) -> dict:
    """The standing-gap item of a report fetched whole and not read."""
    cause = v.get("cause") or "layout-check"
    return {"key": q, "url": v.get("url"), "cause": cause, "barrier": GAP_BARRIER.get(cause, cause),
            "source_side": cause == "no-text-layer", "unit": "document", "label": f"the {quarter_label(q)} report",
            "reason": v.get("reason"), "recorded": cause == "no-text-layer" and q in RECORDED_SCANS}


def quarter_label(q: str) -> str:
    """"Q1 2018" for 2018Q1, "2012 supplement" for 2012S."""
    return f"{q[:4]} supplement" if q.endswith("S") else f"Q{q[-1]} {q[:4]}"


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
