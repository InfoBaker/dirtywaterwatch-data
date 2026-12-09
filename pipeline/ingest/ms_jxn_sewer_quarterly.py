"""JXN Water's quarterly sewer reports for the City of Jackson, Mississippi -> data/build/events/ms-jxn-sewer-quarterly.json

Source (registry ms-jxn-water; operator ms-jackson-jxn)
  JXN Water, the interim third-party manager the federal court appointed for Jackson's sewer system (Stipulated Order on
  the Sewer System, United States and State of Mississippi v. City of Jackson, S.D. Miss. No. 3:12-cv-790, entered
  September 30, 2023, Section 17: written status reports to the parties, filed on the court's docket). JXN Water
  posts each quarter's "Consolidated Report of Activities" as a PDF: its Resources page
  (https://jxnwater.com/resources/, "Sewer" section) lists Q4 2023 to Q4 2025 and its home page (https://jxnwater.com/)
  the newest (Q4 2025, Q1 2026 and Q3 2026 on 2026-11-29; Q2 2026 is linked from neither page).
  The reports' own words (Q3 2024): "The date, time, location, source, estimated duration, estimated volume,
  receiving water (if any), and cause of all Sanitary Sewer Overflows occurring during this reporting period are
  listed in Tables ..."

Reading (pypdf, plain text, cd_report_common.pdf_pages)
  The SSO tables are monthly, one table per month and kind (municipally owned collection system, the Frontage Road
  collapse, the West Bank Interceptor, pump stations, privately owned laterals), each titled with its month. A row:
  Date/Time SSO Originally Started, Location Street, Overflow Source, Estimated Duration (days, within the month),
  Estimated Month Volume (gallons), Reached Waters of the State (Yes/No, TRUE/FALSE in Q1 2025), Receiving Water (a
  creek basin: "Town", "Eubanks", "Hanging Moss", ...), Line Ownership (Municipal/Private), Reported Cause, SSO Status
  (SSO Stopped, SSO Ongoing, Ongoing; a "*" footnote kept in the report's words). A row's cells wrap over several
  lines: the lines from one start date to the next are joined and read whole; the Overflow Source must be one the
  tables use (SOURCES), or the row is counted as not read (never quoted) and the report's other rows are kept. The
  Prohibited Bypass tables (Q1 and Q2 2024: Savanna Street plant's storm lagoon, million gallons, Reached Waterway,
  rainfall) are read as bypass rows. Historical tables (overflows that predate the order) and the Q4 2023 report (no
  SSO Status column) are not read; BACKFILL_FROM bounds the history.

Records (one per overflow; the monthly rows of one overflow are one record)
  - identity: the original start (date and time as written) + the location (street words in one form, direction
    letters and punctuation dropped, house numbers kept) + the overflow source; "~k" for the k-th row of that identity
    in one month (whatever its table: an overflow can move from one table to another, as the Frontage Road collapse
    did from the collection table in March 2025 to its own in April). No report or month is in it, so an overflow
    listed in July, August and the next quarter is one record; for a month two reports both list, the newer report's
    row is used (its correction). A newer report that lists the overflow with its start corrected (within
    CORRECT_H hours, the same street and source, continuing it or listing one of its months, exactly one record each
    way) corrects the record's start and keeps its identity (raw.start_correction keeps the start first written).
    The ten reports of Q1 2024 to Q3 2026 hold no such correction (measured 2026-11-29).
  - started_at: the original start in Jackson (America/Chicago), time_precision minute; a time the clock change skips
    or repeats, a time written without AM or PM below 13:00, and "12:00 AM" (which the tables may use for no time) are
    dated to the day (raw.time_note).
  - status: the newest month's SSO Status: Stopped -> ended, Ongoing -> ongoing (kept as stated). ended_at is never
    given: the tables give no end time. The estimated duration of each month is kept (raw.months); our estimated end,
    when one is shown, is labelled as ours (export/estimates.py).
  - volume: one month's row: its Estimated Month Volume as volume_gal (estimate_flag estimated); several months: the
    month figures are listed in volume_text and raw.months, volume_gal null (the reports give no total).
  - water: the Receiving Water cell as written (raw.receiving_water_as_written); a basin name is read as its creek
    (BASINS: "Town" as Town Creek, "Cany" as Cany Creek ...; raw.receiving_water_reading says so, as ours) and placed
    on that water only when one record of the name reaches Jackson (cd_report_common.place_on_area; the
    Mississippi records named Town Creek near Tupelo and Columbus and White Oak Creek west of Jackson never reach it,
    while Jackson's own Town Creek, Cany Creek and White Oak Creek have their records since 2026-12-06,
    data/waters-nhd.json; Big Creek has none: twenty Mississippi streams carry the name, and a record would take every
    Mississippi report naming Big Creek with no point). Reached No (or FALSE): raw.reached_water false (colours no water, the water named is kept). N/A: no water.
  - Line Ownership Private: the overflow came from a privately owned lateral; JXN Water reports it and says it is
    not responsible (discharger_id null, discharger_name says so).
  - published_at: the date on the report's cover (the earliest report that lists the overflow); source_updated_at:
    the newest report's date, when a later report lists it again.
  - One event, one record: a record whose start matches exactly one EPA sewer overflow report of a Jackson permit
    (echo-sewer-overflow events file) to the minute, or five hours later (EPA's table runs five hours ahead of JXN
    Water's times for Jackson's reports, on every pair checked on 2026-11-29; the pairing is on EPA's time as filed,
    which the EPA feed keeps in raw while it reads these reports five hours earlier), and no other record of ours
    does, is marked its duplicate (link_echo): an EPA row naming a basin must name ours; one naming none links only to the
    minute, never at the five hours. The EPA feed dates these NeT reports to the day (its clock rule); each run this
    reader decides the clock of every EPA report one of our records pairs with (clock_pairs: that link, or the same
    street address with a house number and a start the same minute or five hours earlier, one each way) from our time,
    read five hours earlier or as filed, and writes it back into the EPA feed's events file (apply_clock; the reading
    and the pairing in raw), as Georgia EPD's reader writes its links there. A bypass row carries the Savanna Street permit
    (MS0024295, the plant its location names) and is left to the build's permit-and-day rule.

Cadence: the two index pages at most every INDEX_EVERY_H hours; a report is fetched once (by its address) when it is
  among the NEWEST newest quarters listed, or with --backfill every listed report from BACKFILL_FROM; a report read by
  an older parser is fetched again once. A report that cannot be fetched or read stays pending and is tried again
  every RETRY_H hours (never every hour); so does one whose new read left a page unread and lacks rows the saved read
  has (the saved rows are kept: a partial read never erases them). Only the parsed rows are kept
  (data/build/ms-jxn-sewer-state.json), never the PDF. Health: an index read due and neither page reading fails the
  run (the records kept); one index page failing (the home page alone lists the newest reports), or a report still
  pending when its retry comes, makes the run partial (health false, exit 1, the records written, the page or report
  named), and the failed page is read again the next hour.
Run from pipeline/: python -m ingest.ms_jxn_sewer_quarterly [--backfill] [--file report.pdf --url URL --out x.json]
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

SOURCE_ID = "ms-jxn-sewer-quarterly"
REGISTRY_ID = "ms-jxn-water"
INDEXES = ["https://jxnwater.com/resources/", "https://jxnwater.com/"]
INDEX_NAMES = {INDEXES[0]: "JXN Water's Resources page", INDEXES[1]: "JXN Water's home page (the newest reports)"}
STATE_PATH = BUILD_DIR / "ms-jxn-sewer-state.json"
ECHO_EVENTS = EVENTS_DIR / "echo-sewer-overflow.json"
TZ_NAME = "America/Chicago"
TZ = ZoneInfo(TZ_NAME)
DISCHARGER_ID = "ms-jackson-jxn"
DISCHARGER = "City of Jackson (sewer system run by JXN Water)"
PRIVATE = "Privately owned sewer line (reported by JXN Water)"
PERMITS = ["MS0024295", "MS0030295", "MS0044059"]        # data/dischargers.json ms-jackson-jxn npdes_permits
SAVANNA_PERMIT = "MS0024295"                             # Savanna Street WWTP (data/dischargers.json)
# "(City of Jackson)" as the feed row names it, so a citation names JXN Water's reports once (2026-12-09)
AUTHORITY = ("JXN Water (City of Jackson), quarterly sewer report to the court under the Stipulated Order on the "
             "Sewer System (Appendix A, SSO tables)")
AREA = "Jackson"
BOX = (-90.345, 32.17, -90.05, 32.45)       # around the City of Jackson's sewer service area (west, south, east, north)
BACKFILL_FROM = "2024Q1"                    # the first report with the SSO Status column
NEWEST = 2
PARSER_VERSION = 1
PLACE_VERSION = 2              # 2 (2026-12-06): new water records and aliases for the reports' streams; match again at once
INDEX_EVERY_H = 6
RETRY_H = 24
ECHO_SHIFTS = (0, 5)        # hours EPA's naive start may run ahead of JXN Water's (see link_echo)
ECHO_SLACK = 5             # minutes
CORRECT_H = 24             # a newer report's start this near ours (same street and source) is a correction of it
MONTHS = "|".join(C.MONTHS)
LINK = re.compile(r"""<a\s[^>]*href=["']([^"']+\.pdf(?:\?[^"']*)?)["'][^>]*>(.*?)</a>""", re.I | re.S)
DATE_START = re.compile(r"^(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\s")
TITLE = re.compile(r"^(?:Table\s+(?:A-)?\d+[AB]?\s*\.?|TABLE\s+\d+[AB]?\s*-)\s*(?P<t>\S.*)$", re.I)
OWN = r"M\s?u\s?n\s?i\s?c\s?i\s?p\s?a\s?l|P\s?r\s?i\s?v\s?a\s?t\s?e"
ROW = re.compile(
    r"^(?P<date>\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\s+(?P<time>\d{1,2}:\d{2})\s*(?P<ampm>[AP]\.?\s?M\.?)?\s+(?P<pre>.+?)\s+"
    r"(?P<dur>\d+(?:\.\s?\d+)?)\s+(?P<vol>\d[\d,]*(?:\.\d+)?|-|N/?A)(?P<vmark>\*{1,2})?\s+(?P<reached>Yes|No|TRUE|FALSE)\s+"
    rf"(?P<water>.+?)\s+(?P<own>{OWN})\s+(?P<cause>.+?)\s+"
    r"(?P<status>(?:SSO\s*)?(?:Stopped|Ongoing)|Complete\s*/\s*ended)\s?(?P<mark>\*{1,2})?$", re.I)
BYPASS = re.compile(
    r"^(?P<date>\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\s+(?P<time>\d{1,2}:\d{2})\s*(?P<ampm>[AP]\.?\s?M\.?)\s+(?P<loc>.+?)\s+"
    r"(?P<dur>\d+(?:\.\d+)?)\s+(?P<mg>\d[\d,]*(?:\.\d+)?)\s+(?P<reached>Yes|No)\s+(?P<rain>\d+(?:\.\d+)?)\s+(?P<cause>\S.*)$",
    re.I)
# the Overflow Source column's words (a row whose location and source cannot be told apart is not read)
SOURCES = re.compile(r"\s(?P<src>Ground\s+Surface\s*\(\s*defective\s+pipe\s+underground\s*\)|Defective\s+Pipe\s+Above\s+"
                     r"Ground|Private\s+Manhole|Manhole|Cleanout|Lift\s+Station|Pump\s+Station|Force\s*Main|Air\s+Release\s+"
                     r"Valve|Grinder\s+Pump|Grease\s+Trap|Wet\s*Well|Cave-in|Other)$", re.I)
# page furniture: dropped anywhere (a row split over a page break); a bare page number only between rows, since a
# house number can stand alone on a line inside a row ("1 / DUTCHMAN'S ROW")
FURNITURE = re.compile(r"^(?:Quarterly Status Report|JXN Water\s+Appendix [A-Z]|[A-Z]-\d{1,2}|[ivx]{1,4}|"
                       r"Q[1-4] \d{4} Sewer Quarterly Report.*|DRAFT for review purposes only.*|The Consolidated Report of "
                       r"Activities for the Quarter.*|\d{1,3} The Consolidated Report of Activities.*|Quarterly Report Ending.*)$",
                       re.I)
PAGE_NUMBER = re.compile(r"^\d{1,3}$")
MARK_LINE = re.compile(r"^(\*{1,2})\s*-\s*(\S.*)$")
SPACED_MONTHS = "|".join(r"\s?".join(m) for m in C.MONTHS)       # pypdf may break a month: "Dec ember"
COVER_QUARTER = re.compile(rf"Quarter\s+End(?:ed|ing)\s+({SPACED_MONTHS})\s+(\d[\d ]*?)\s*,\s*(\d[\d ]{{3,5}})", re.I)
COVER_DATE = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})\s*,\s*(\d{{4}})\b")
# the Receiving Water column's creek basins, read as the water of that name in Jackson (ours; a name not here is used
# as written). "Cany" is GNIS's own spelling of the creek of that basin (Cany Creek, GNIS 668051), which some reports
# write "Caney". "Eastover" and "Bakers" name basins with no water of that name known to this reader: no stream named
# Eastover in GNIS or NHD, and the one "Bakers" report lies downtown, away from Bakers Creek west of the city.
BASINS = {"TOWN": "Town Creek", "TRAHON": "Trahon Creek", "HANGINGMOSS": "Hanging Moss Creek", "EUBANKS": "Eubanks Creek",
          "LYNCH": "Lynch Creek", "HARDY": "Hardy Creek", "WHITEOAK": "White Oak Creek", "THREEMILE": "Three Mile Creek",
          "BELHAVEN": "Belhaven Creek", "CANY": "Cany Creek", "CANEY": "Cany Creek", "PURPLE": "Purple Creek",
          "PEARL": "Pearl River", "BOGUECHITTO": "Bogue Chitto Creek", "BIG": "Big Creek"}
NO_WATER = {"NA", "N/A", "NONE", ""}
DIRECTIONS = {"N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST"}
UPLOAD = re.compile(r"/uploads/(\d{4})/(\d{2})/")


class ReadError(ValueError):
    """A report with no SSO table this reader knows: no rows are taken from it."""


# ---------------------------------------------------------------- the index

def _quarter_of(year: int, month: int) -> str:
    return f"{year}Q{(month - 1) // 3 + 1}"


def guess_quarter(url: str, text: str = "") -> str | None:
    """The quarter a report's address or link names ("Q3-2026", "2024Q1", "for_Q4_2024"), else the quarter before the
    quarter it was uploaded in (reports go up a month or so after the quarter ends): for choosing what to fetch only. The
    quarter used for the rows is the one the report's cover gives."""
    name = url.rsplit("/", 1)[-1]
    m = re.search(r"Q([1-4])[-_ ]?(20\d\d)", name, re.I) or None
    if m:
        return f"{m.group(2)}Q{m.group(1)}"
    m = re.search(r"(20\d\d)[-_ ]?Q([1-4])", name, re.I)
    if m:
        return f"{m.group(1)}Q{m.group(2)}"
    u = UPLOAD.search(url)
    if u:
        y, mo = int(u.group(1)), int(u.group(2))
        q = (mo - 1) // 3                        # the quarter before the upload month's quarter
        return f"{y - 1}Q4" if q == 0 else f"{y}Q{q}"
    return None


def _plain(url: str) -> str:
    """The address without cache-busting query parameters (t=, v=, ts=, ver=), so a re-linked copy is the same report."""
    base, _, q = url.partition("?")
    keep = [x for x in q.split("&") if x and x.split("=", 1)[0].lower() not in ("t", "v", "ts", "ver", "version")]
    return base + ("?" + "&".join(keep) if keep else "")


def report_links(pages: list[tuple[str, str]]) -> dict[str, dict]:
    """{url: {title, guess, folder}} for every sewer quarterly report the index pages link (a PDF whose address names
    the sewer and a quarter or a quarterly report; the stipulated orders and newsletters are not reports)."""
    out: dict[str, dict] = {}
    for base, page in pages:
        for href, inner in LINK.findall(page or ""):
            url = _plain(urljoin(base, htmllib.unescape(href.strip())).replace("http://", "https://"))
            name = url.rsplit("/", 1)[-1]
            if not re.search(r"sewer", name, re.I) or re.search(r"stipulated|newsletter", name, re.I) \
                    or not re.search(r"quarter|Q[1-4]", name, re.I):
                continue
            title = " ".join(htmllib.unescape(re.sub(r"<[^>]+>", " ", inner)).split())
            u = UPLOAD.search(url)
            out.setdefault(url, {"title": title, "guess": guess_quarter(url, title),
                                 "folder": f"{u.group(1)}-{u.group(2)}" if u else None})
    return out


# ---------------------------------------------------------------- the report

def cover(pages: list[str]) -> dict:
    """{quarter, period, published} from the cover: "for the Quarter Ended September 30, 2026" (pypdf may space the
    digits: "202 6") and the date the report is dated, when the cover gives one on or after the quarter's end."""
    text = " ".join(C.clean(p) for p in pages[:2])
    m = COVER_QUARTER.search(text)
    if not m:
        raise ReadError("the cover gives no quarter")
    mo = C.MONTH_NO[m.group(1).replace(" ", "").lower()]
    year = int(m.group(3).replace(" ", ""))
    q = _quarter_of(year, mo)
    qn = int(q[-1])
    first = date(year, 3 * qn - 2, 1)
    last = (date(year + (qn == 4), 1 if qn == 4 else 3 * qn + 1, 1) - timedelta(days=1))
    published = None
    for d in COVER_DATE.finditer(C.clean(pages[0]) if pages else ""):
        try:
            v = date(int(d.group(3)), C.MONTH_NO[d.group(1).lower()], int(d.group(2)))
        except ValueError:
            continue
        if v > last:
            published = v.isoformat()
    return {"quarter": q, "period": [first.isoformat(), last.isoformat()], "published": published}


def _table(title: str, year: int) -> dict | None:
    """The table a title opens: {title, month 'YYYY-MM', kind} for a monthly SSO or bypass table, else None (a
    project schedule, an expenditure table, a historical table: rows under it are not read)."""
    t = C.clean(title)
    if re.search(r"\.{4,}", t) or re.search(r"historical|predate", t, re.I):
        return None
    m = re.search(MONTHS, t, re.I)
    if not m:
        return None
    month = f"{year}-{C.MONTH_NO[m.group(0).lower()]:02d}"
    if re.search(r"prohibited\s+bypass", t, re.I):
        kind = "bypass"
    elif re.search(r"frontage", t, re.I):
        kind = "collapse"
    elif re.search(r"\bWBI\b|west\s+bank", t, re.I):
        kind = "interceptor"
    elif re.search(r"pump\s+station", t, re.I):
        kind = "pump_station"
    elif re.search(r"privately", t, re.I):
        kind = "private"
    elif re.search(r"SSO", t, re.I):
        kind = "collection"
    else:
        return None
    return {"title": t, "month": month, "kind": kind}


def parse_report(pages: list[str]) -> dict:
    """{quarter, period, published, rows, bypasses, notes, not_read, tables}. ReadError when the cover gives no quarter
    or no SSO table is found."""
    cv = cover(pages)
    year = int(cv["quarter"][:4])
    rows, bypasses, notes = [], [], {}
    not_read: Counter = Counter()
    tables: Counter = Counter()
    ctx = None
    buf: list[str] = []
    note_open = None

    def close():
        nonlocal buf
        if buf and ctx and ctx["kind"] == "bypass":
            take_bypass()
        elif buf:
            not_read[ctx["kind"] if ctx else "unknown"] += 1
        buf = []

    def take_bypass():
        """A bypass row: its first line, and the lines after it that continue its cause (a lower-case start, or an
        open parenthesis: "High flows and High River (above / flood stage)")."""
        line = buf[0]
        for x in buf[1:]:
            if x[:1].islower() or line.count("(") > line.count(")"):
                line += " " + x
            else:
                break
        m = BYPASS.match(C.clean(line))
        if not m or _row_date({"date": m.group("date")}) is None:
            not_read["bypass"] += 1             # no row, or a date that is no date ("2/30/2026"): never quoted
            return
        bypasses.append({"table": ctx["title"], "month": ctx["month"], "date": m.group("date"), "time": m.group("time"),
                         "ampm": _ampm(m.group("ampm")), "location": m.group("loc"),
                         "duration_days": m.group("dur"), "volume_mg": m.group("mg"),
                         "reached": m.group("reached").title(), "rain_in": m.group("rain"), "cause": m.group("cause")})
        tables[ctx["month"] + " " + ctx["kind"]] += 1

    for text in pages:
        for line in text.split("\n"):
            c = C.clean(line)
            if not c or FURNITURE.match(c) or (not buf and PAGE_NUMBER.match(c)):
                continue
            tm = TITLE.match(c)
            if tm and not re.search(r"\.{4,}", c):
                close()
                ctx = _table(tm.group("t"), year)
                if ctx:
                    tables[ctx["month"] + " " + ctx["kind"]] += 0
                continue
            mk = MARK_LINE.match(c)
            if mk and not (buf and ctx and ctx["kind"] == "bypass"):
                close()
                notes[mk.group(1)] = mk.group(2)
                note_open = mk.group(1)
                continue
            if note_open and not buf and c[:1].islower():
                notes[note_open] = notes[note_open] + " " + c       # the footnote's next line
                continue
            note_open = None
            if ctx is None:
                continue
            if DATE_START.match(c):
                close()
                buf = [c]
            elif buf:
                buf.append(c)
            else:
                continue
            if ctx["kind"] == "bypass":
                continue                    # closed at the next row, title or the end
            m = ROW.match(C.clean(" ".join(buf)))
            if not m:
                continue
            s = SOURCES.search(" " + m.group("pre"))
            loc = (" " + m.group("pre"))[:s.start()].strip() if s else ""
            if not s or not loc or re.search(r"\d\.\s*$", loc) or _row_date({"date": m.group("date")}) is None:
                not_read[ctx["kind"]] += 1          # the location and source cannot be told apart, or the date is no
                buf = []                            # date ("2/30/2026"): never quoted
                continue
            reached = m.group("reached").upper()
            rows.append({"table": ctx["title"], "month": ctx["month"], "kind": ctx["kind"], "date": m.group("date"),
                         "time": m.group("time"), "ampm": _ampm(m.group("ampm")), "location": loc,
                         "source": " ".join(s.group("src").split()), "duration_days": m.group("dur").replace(" ", ""),
                         "volume": m.group("vol"), "volume_mark": m.group("vmark"), "reached": "Yes" if reached in ("YES", "TRUE") else "No",
                         "reached_as_written": m.group("reached"), "water": m.group("water"),
                         "ownership": "Private" if m.group("own").upper().replace(" ", "").startswith("P") else "Municipal",
                         "cause": m.group("cause"),
                         "status": "Ongoing" if "ONGOING" in m.group("status").upper() else "Stopped",   # "Repaired/ ended": stopped
                         "status_as_written": m.group("status"), "mark": m.group("mark")})
            tables[ctx["month"] + " " + ctx["kind"]] += 1
            buf = []
    close()
    if not rows and not bypasses:
        raise ReadError("no SSO table rows in the report")
    return {**cv, "rows": rows, "bypasses": bypasses, "notes": notes, "not_read": dict(not_read),
            "tables": dict(tables), "parser_version": PARSER_VERSION}


def _ampm(v: str | None) -> str | None:
    return re.sub(r"[^APM]", "", v.upper()) if v else None


# ---------------------------------------------------------------- records

def _date(s: str) -> date:
    m, d, y = (int(x) for x in s.split("/"))
    return date(y + 2000 if y < 100 else y, m, d)


def _row_date(r: dict) -> date | None:
    """The row's start date, or None when it is no date (2/30/2026): such a row is not read."""
    try:
        return _date(str(r.get("date") or ""))
    except (ValueError, TypeError):
        return None


def start_of(r: dict) -> tuple[str, str, str | None]:
    """(started_at, precision, note) of a row's date and time in Jackson."""
    d = _date(r["date"])
    h, mi = (int(x) for x in r["time"].split(":"))
    ap = r.get("ampm")
    if ap in ("AM", "PM") and 1 <= h <= 12 and mi < 60:
        if ap == "AM" and h == 12 and mi == 0:
            return d.isoformat(), "day", ("the time is written 12:00 AM, which the tables may use for no time: the "
                                          "record is dated to the day")
        h = h % 12 + (12 if ap == "PM" else 0)
    elif ap is None and 13 <= h <= 23 and mi < 60:
        pass                                  # a 24-hour time ("3/26/2024 16:34")
    else:
        return d.isoformat(), "day", (f"the time is written '{r['time']}'" + (f" {ap}" if ap else " with no AM or PM")
                                      + ", which does not give one clock time: the record is dated to the day")
    st = C.local_instant(d.year, d.month, d.day, h, mi, TZ)
    if st is None:
        return d.isoformat(), "day", (f"the time {r['time']} {ap or ''} falls in the hour the change to or from "
                                      "daylight time skips or repeats: the record is dated to the day")
    return st.isoformat(), "minute", None


def loc_key(s: str | None) -> str:
    words = re.findall(r"[A-Z0-9]+", (s or "").upper())
    from ingest.al_jefferson_county_soa import SUFFIXES
    return "".join(SUFFIXES.get(w, w) for w in words if w not in DIRECTIONS)[:48] or "NOLOCATION"


def base_id(r: dict) -> str:
    d = _date(r["date"]).isoformat()
    hm = r["time"].replace(":", "").zfill(4) + (r.get("ampm") or "")
    return f"{d}T{hm}:{loc_key(r.get('location'))}:{C.key(r.get('source'))[:16] or 'SRC'}"


def row_ids(rows: list[dict]) -> list[str]:
    """One id per row: base_id, "~k" for the k-th row of that id in one month, whatever its table (the count and the
    id agree, so a row in two tables of one month never takes the other's id)."""
    seen: Counter = Counter()
    out = []
    for r in rows:
        b = base_id(r)
        seen[(r["month"], b)] += 1
        k = seen[(r["month"], b)]
        out.append(b if k == 1 else f"{b}~{k}")
    return out


def bypass_id(b: dict) -> str:
    hm = b["time"].replace(":", "").zfill(4) + (b.get("ampm") or "")
    return f"bypass:{_date(b['date']).isoformat()}T{hm}:{C.key(b.get('location'))[:24]}"


def row_keys(rep: dict | None) -> set[tuple[str, str]]:
    """(month, id) of every row and bypass a read holds: what a later read must not lose."""
    if not rep:
        return set()
    rows = [r for r in rep.get("rows") or [] if _row_date(r)]
    return ({(r["month"], rid) for rid, r in zip(row_ids(rows), rows)}
            | {("bypass", bypass_id(b)) for b in rep.get("bypasses") or [] if _row_date(b)})


def water_of(text: str | None) -> tuple[str | None, str | None]:
    """(water name, our reading or None) of a Receiving Water cell: a basin read as its creek (BASINS), a name that
    already ends in a water word as written, N/A none."""
    t = " ".join((text or "").split())
    if C.key(t) in {C.key(x) for x in NO_WATER}:
        return None, None
    if re.search(r"\b(creek|river|bayou|branch|lake|reservoir)\b", t, re.I):
        return t, None
    name = BASINS.get(C.key(t))
    if name:
        return name, f"the report's Receiving Water column gives '{t}'; we read it as {name}"
    return t, None


def _order(rep: dict) -> tuple:
    return (rep.get("quarter") or "", rep.get("published") or "", rep.get("read_at") or "")


def _num(v: str | None) -> float | None:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "", "-") else None
    except ValueError:
        return None


def _next_month(m: str) -> str:
    y, mo = (int(x) for x in m.split("-"))
    return f"{y + (mo == 12)}-{1 if mo == 12 else mo + 1:02d}"


def _start_instant(r: dict) -> datetime | None:
    st, prec, _ = start_of(r)
    return datetime.fromisoformat(st) if prec == "minute" else None


def _where(r: dict) -> tuple[str, str]:
    return loc_key(r.get("location")), C.key(r.get("source"))[:16]


def _corrects(rid: str, rows: list[dict], listed_here: set[str], parts: dict[str, dict],
              where: dict[tuple, set]) -> str | None:
    """The record a newer report's new identity corrects the start of, or None: one record of the same street and
    source whose start lies within CORRECT_H hours, that this report does not list under its own start, and that the
    new rows continue (the month after an ongoing last month) or relist (a month it has). Rows that repeat in one
    month ("~k") and starts dated to the day are never taken for corrections (in doubt, two records)."""
    t0 = _start_instant(rows[0])
    if "~" in rid or t0 is None:
        return None
    months = {r["month"] for r in rows}
    out = []
    for x in where.get(_where(rows[0])) or ():
        if x in listed_here or "~" in x:
            continue
        last = max(parts[x])
        _, rx = parts[x][last]
        tx = _start_instant(rx)
        if tx is None or tx == t0 or abs((t0 - tx).total_seconds()) > CORRECT_H * 3600:
            continue
        if months & set(parts[x]) or (rx["status"] == "Ongoing" and min(months) == _next_month(last)):
            out.append(x)
    return out[0] if len(out) == 1 else None


def build(state: dict, echo: list[dict] | None = None, places: dict[str, dict] | None = None) -> tuple[list[dict], Counter]:
    """The records of every report in the state, oldest report first (newest report's row for a month two reports
    list; a newer report's corrected start corrects the record it continues, _corrects), linked to EPA's copies
    (link_echo). A saved row whose date is no date is set aside."""
    parts: dict[str, dict] = {}
    where: dict[tuple, set] = {}
    reps = sorted((v for v in (state.get("reports") or {}).values() if v.get("rows") is not None), key=_order)
    for rep in reps:
        rows = [r for r in rep["rows"] if _row_date(r)]
        groups: dict[str, list[dict]] = {}
        for rid, r in zip(row_ids(rows), rows):
            groups.setdefault(rid, []).append(r)
        listed = set(groups)
        target = {rid: _corrects(rid, g, listed, parts, where) for rid, g in groups.items() if rid not in parts}
        claimed = Counter(t for t in target.values() if t)
        for rid, g in groups.items():
            key = target.get(rid) if claimed[target.get(rid)] == 1 else rid
            for r in g:
                parts.setdefault(key, {})[r["month"]] = (rep, r)    # a newer report's row for the month replaces it
            where.setdefault(_where(g[0]), set()).add(key)
    places = places if places is not None else {}
    waters = C.CachedWaters(places)
    out = []
    for rid, months in parts.items():
        out.append(to_record(rid, [months[m] for m in sorted(months)], waters))
    for rep in reps:
        for i, b in enumerate(rep.get("bypasses") or []):
            if _row_date(b):
                out.append(bypass_record(rep, b, i))
    links = link_echo(out, echo if echo is not None else (read_json(ECHO_EVENTS, {}) or {}).get("records") or [])
    out.sort(key=lambda r: (str(r["started_at"]), r["event_id"]), reverse=True)
    return out, links


def _start_text(r: dict) -> str:
    return f"{r['date']} {r['time']}" + (f" {r['ampm']}" if r.get("ampm") else "")


def to_record(rid: str, months: list[tuple[dict, dict]], waters) -> dict:
    rep_last, last = months[-1]
    rep_first = min((rp for rp, _ in months), key=_order)
    rep_new, newest = max(months, key=lambda m: _order(m[0]))      # the newest report's start (its correction)
    started, prec, tnote = start_of(newest)
    status = "ongoing" if last["status"] == "Ongoing" else "ended"
    reached = any(r["reached"] == "Yes" for _, r in months)
    cell = next((r["water"] for _, r in reversed(months) if C.key(r["water"]) not in {"NA", "NONE", ""}), last["water"])
    water, reading = water_of(cell)
    private = last["ownership"] == "Private"
    mlist = [{"month": r["month"], "table": r["table"], "duration_days_as_written": r["duration_days"],
              "volume_gal_as_written": r["volume"], "reached_waters_as_written": r["reached_as_written"],
              "receiving_water_as_written": r["water"], "status_as_written": r["status_as_written"],
              "report_quarter": rp.get("quarter"), "report_url": rp.get("url")} for rp, r in months]
    raw = {"state": "MS", "county": "Hinds", "time_zone": TZ_NAME, "location": last["location"],
           "overflow_source": last["source"], "line_ownership": last["ownership"], "cause": last["cause"],
           "table_kind": last["kind"], "months": mlist, "reached_water": reached,
           "receiving_water_as_written": cell, "operator_permits": PERMITS,
           "reports": sorted({rp.get("url") for rp, _ in months if rp.get("url")}),
           "report_quarters": sorted({rp.get("quarter") for rp, _ in months if rp.get("quarter")}),
           "report_period": rep_last.get("period"), "parser_version": rep_last.get("parser_version"),
           "date_basis": "the table's Date/Time SSO Originally Started column, in Jackson (Central time)",
           "place_note": "the table gives a street location in Jackson; no point is taken from the street"}
    if reading:
        raw["receiving_water_reading"] = reading
    if tnote:
        raw["time_note"] = tnote
    earlier = next(((rp, r) for rp, r in months if _start_text(r) != _start_text(newest)), None)
    if earlier:
        raw["start_correction"] = {"earlier_start_as_written": _start_text(earlier[1]),
                                   "earlier_report": earlier[0].get("url"), "start_from": rep_new.get("url"),
                                   "note": ("a newer report gives the start differently; the newer report's start "
                                            "is used")}
    if not reached:
        raw["_reached_water_basis"] = "the report's Reached Waters of the State column: No"
    mark = last.get("mark") or last.get("volume_mark")
    if mark:
        raw["status_mark" if last.get("mark") else "volume_mark"] = mark
        note = (rep_last.get("notes") or {}).get(mark)
        if note:
            raw["mark_note"] = note             # the report's footnote, in its words
    if private:
        raw["ownership_note"] = ("the table lists the overflow among those from privately owned sewer lines, which "
                                 "JXN Water says it is not responsible for")
    first_month_end = _month_end(months[0][1]["month"])
    if _date(last["date"]) > first_month_end:
        raw["date_note"] = (f"the start given lies after the month of the first table that lists it "
                            f"({months[0][1]['month']}); kept as JXN Water wrote it")
    vols = [(r["month"], r["volume"], _num(r["volume"])) for _, r in months]
    if len(vols) == 1:
        gal = round(vols[0][2]) if vols[0][2] is not None else None
        vtext = f"{vols[0][1]} gallons (estimated)" if gal is not None else None
    else:
        gal = None
        vtext = "; ".join(f"{v} gallons in {_month_words(m)}" for m, v, n in vols if n is not None)
        vtext = (vtext + " (estimated monthly volumes; the reports give no total)") if vtext else None
    place = C.place_on_area([water] if water else [], waters, AREA, reached)
    raw.update(place["raw"])
    published = rep_first.get("published")
    updated = rep_last.get("published") if rep_last.get("published") != published else None
    return event(
        source_id=SOURCE_ID, source_record_id=rid, event_type="sso", status=status,
        discharger_id=None if private else DISCHARGER_ID, discharger_name=PRIVATE if private else DISCHARGER,
        npdes_permit=None, outfall_name=last["location"], waterbody_text=water,
        water_slugs=place["water_slugs"], water_match=place["water_match"],
        started_at=started, ended_at=None, time_precision=prec,
        reported_at=None, published_at=published, source_updated_at=updated,
        fetched_at=rep_last.get("read_at") or now_iso(),
        material="untreated sewage", volume_gal=gal, volume_text=vtext,
        estimate_flag="estimated" if vtext else "unknown", authority=AUTHORITY, source_url=rep_last.get("url"), raw=raw)


def bypass_record(rep: dict, b: dict, i: int) -> dict:
    started, prec, tnote = start_of(b)
    mg = _num(b.get("volume_mg"))
    savanna = bool(re.search(r"savanna", b.get("location") or "", re.I))
    raw = {"state": "MS", "county": "Hinds", "time_zone": TZ_NAME, "location": b.get("location"),
           "duration_days_as_written": b.get("duration_days"), "volume_million_gallons_as_written": b.get("volume_mg"),
           "reached_waterway_as_written": b.get("reached"), "rainfall_inches_as_written": b.get("rain_in"),
           "cause": b.get("cause"), "table": b.get("table"), "month": b.get("month"), "report_quarter": rep.get("quarter"),
           "report_url": rep.get("url"), "reports": [rep.get("url")], "reached_water": b.get("reached") == "Yes",
           "parser_version": rep.get("parser_version"),
           "date_basis": "the table's Date Began and Time Began columns, in Jackson (Central time)"}
    if savanna:
        raw["permit_basis"] = ("the bypass table names the Savanna WWTP, the Savanna Street plant of permit MS0024295 "
                               "(data/dischargers.json)")
    if tnote:
        raw["time_note"] = tnote
    rid = bypass_id(b)
    return event(
        source_id=SOURCE_ID, source_record_id=rid, event_type="bypass", status="unknown",
        discharger_id=DISCHARGER_ID, discharger_name=DISCHARGER, npdes_permit=SAVANNA_PERMIT if savanna else None,
        outfall_name=b.get("location"), started_at=started, ended_at=None, time_precision=prec,
        reported_at=None, published_at=rep.get("published"), fetched_at=rep.get("read_at") or now_iso(),
        material="untreated or partly treated sewage", volume_gal=round(mg * 1_000_000) if mg is not None else None,
        volume_text=f"{b.get('volume_mg')} million gallons (estimated)" if mg is not None else None,
        estimate_flag="estimated" if mg is not None else "unknown", authority=AUTHORITY.replace("SSO tables",
                                                                                                "prohibited bypass tables"),
        source_url=rep.get("url"), raw=raw)


def _month_end(m: str) -> date:
    y, mo = (int(x) for x in m.split("-"))
    return date(y + (mo == 12), 1 if mo == 12 else mo + 1, 1) - timedelta(days=1)


def _month_words(m: str) -> str:
    y, mo = (int(x) for x in m.split("-"))
    return f"{C.MONTHS[mo - 1]} {y}"


def _wall(v) -> datetime | None:
    """A start as a wall-clock time with no zone (EPA's table gives none; ours is Jackson's)."""
    if not v or len(str(v)) <= 10:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None, second=0, microsecond=0)
    except ValueError:
        return None


def _epa_wall(e: dict) -> datetime | None:
    """EPA's start as its table gives it (raw.sewer_overflow_bypass_start_datetime, EPA's own text), else the record's
    start: the EPA feed dates Jackson's NeT reports to the day until this reader's pairing decides their clock
    (apply_clock), and the pairing below is on the time as filed."""
    filed = (e.get("raw") or {}).get("sewer_overflow_bypass_start_datetime")
    return _wall(str(filed).replace(" ", "T")) if filed else _wall(e.get("started_at"))


def _basins(r: dict) -> set[str]:
    raw = r.get("raw") or {}
    return {C.key(x) for x in (raw.get("receiving_water_as_written"), r.get("waterbody_text")) if x and C.key(x) not in
            {"NA", "NONE", ""}}


def _epa_basins(e: dict) -> set[str]:
    return {C.key(x) for x in str(e.get("waterbody_text") or "").split(";") if C.key(x) not in {"NA", "NONE", ""}}


def link_echo(records: list[dict], echo: list[dict]) -> Counter:
    """Mark an SSO record duplicate_of the EPA overflow report of a Jackson permit that gives the same start to the
    minute (ECHO_SLACK), or the same start five hours later (ECHO_SHIFTS: the EPA table's times for Jackson's reports
    run five hours ahead of JXN Water's own on every pair checked on 2026-11-29, winter and summer alike), when exactly
    one report and one record of ours pair that way. An EPA row naming a basin must name ours (a record of ours naming
    none is not linked to it); an EPA row naming none links only to the minute, never at the five hours. A record
    dated to the day is never linked (no clock time to match)."""
    cands = []
    for e in echo:
        if e.get("npdes_permit") not in PERMITS or e.get("duplicate_of") or e.get("event_type") not in ("sso", "unknown"):
            continue
        t = _epa_wall(e)
        if t is not None:
            cands.append((t, e))
    counts: Counter = Counter()
    if not cands:
        return counts
    ours = [(r, _wall(r["started_at"])) for r in records if r["event_type"] == "sso" and r["time_precision"] == "minute"]

    def pair(t, u):
        d = (u - t).total_seconds() / 60
        return next((h for h in ECHO_SHIFTS if abs(d - h * 60) <= ECHO_SLACK), None)

    def agree(r, e, shift):
        b = _epa_basins(e)
        if not b:
            return shift == 0               # no basin to agree: only the same minute
        a = _basins(r)
        return bool(a) and any(x in y or y in x for x in a for y in b)
    for r, t in ours:
        if t is None:
            continue
        hits = [(e, pair(t, u)) for u, e in cands if pair(t, u) is not None and agree(r, e, pair(t, u))]
        if not hits:
            continue
        if len(hits) > 1:
            counts["not linked: several EPA reports at that time"] += 1
            continue
        e, shift = hits[0]
        u = _epa_wall(e)
        rivals = [x for x, tx in ours if tx is not None and x is not r and pair(tx, u) is not None
                  and agree(x, e, pair(tx, u))]
        if rivals:
            counts["not linked: several of our records at that time"] += 1
            continue
        r["duplicate_of"] = e["event_id"]
        r["raw"]["_duplicate_basis"] = (
            f"EPA's sewer overflow report of permit {e.get('npdes_permit')} gives the same start"
            + (" to the minute" if shift == 0 else f" {shift} hours later (EPA's table runs {shift} hours ahead of JXN "
                                                   "Water's times for Jackson's reports)")
            + (" and names the same basin" if _epa_basins(e) else ""))
        counts["linked" if shift == 0 else f"linked at +{shift} h"] += 1
    return counts


def _street(text: str | None) -> str | None:
    """A street address in one form (loc_key: words, suffixes and house number; direction letters dropped), only when it
    begins with a house number; EPA's description gives the address before " - " ("4049 N. WEST ST - MANHOLE")."""
    t = (text or "").split(" - ")[0].strip()
    return loc_key(t) if re.match(r"^\d+\s", t) else None


def clock_pairs(records: list[dict], echo: list[dict]) -> dict[str, dict]:
    """{EPA event id: {"shift_h": 0 or 5, "jxn_record": event id, "by": [...]}} for each EPA report of a Jackson permit
    that one of our records pairs with: our link to it (link_echo, duplicate_of), or the same street address with a
    house number and a start the same minute or five hours earlier than EPA's (ECHO_SLACK), one record each way. Both
    ways naming another record or another shift decide nothing. The operator's own time then decides how EPA's clock
    is read (apply_clock)."""
    epa = {e["event_id"]: e for e in echo if e.get("npdes_permit") in PERMITS and e.get("event_id")}
    found: dict[str, set] = {}
    ours = [(r, _wall(r["started_at"])) for r in records if r["event_type"] == "sso" and r["time_precision"] == "minute"]

    def shift_of(t, u):
        d = (u - t).total_seconds() / 60
        return next((h for h in ECHO_SHIFTS if abs(d - h * 60) <= ECHO_SLACK), None)
    for r, t in ours:
        e = epa.get(r.get("duplicate_of") or "")
        u = _epa_wall(e) if e else None
        if t is not None and u is not None and shift_of(t, u) is not None:
            found.setdefault(e["event_id"], set()).add((r["event_id"], shift_of(t, u), "link"))
    by_street: dict[str, list] = {}
    for e in epa.values():
        k, u = _street((e.get("raw") or {}).get("sewer_overflow_bypass_description_text")), _epa_wall(e)
        if k and u is not None:
            by_street.setdefault(k, []).append((e, u))
    pairs = []
    for r, t in ours:
        k = _street(r.get("outfall_name"))
        if not k or t is None:
            continue
        for e, u in by_street.get(k, []):
            h = shift_of(t, u)
            if h is not None:
                pairs.append((r["event_id"], e["event_id"], h))
    per_ours, per_epa = Counter(a for a, _, _ in pairs), Counter(b for _, b, _ in pairs)
    for a, b, h in pairs:
        if per_ours[a] == 1 and per_epa[b] == 1:
            found.setdefault(b, set()).add((a, h, "address"))
    out = {}
    for eid, ways in found.items():
        if len({(a, h) for a, h, _ in ways}) == 1:
            a, h, _ = next(iter(ways))
            out[eid] = {"shift_h": h, "jxn_record": a, "by": sorted({w for _, _, w in ways})}
    return out


def apply_clock(echo: list[dict], pairs: dict[str, dict]) -> Counter:
    """Read each NeT report of a Jackson permit (in the EPA feed's records, in place) by our pairing: five hours earlier
    where our record's start is five hours earlier than EPA's, as filed where it is the same minute (minute
    precision), and dated to the day, both readings held, where none of ours pairs with it (the EPA feed's own rule).
    Recomputed from EPA's text each run, so a pairing that goes away goes back to the day."""
    from ingest import echo_sewer_overflow_events as E
    counts: Counter = Counter()
    for e in echo:
        if e.get("npdes_permit") not in PERMITS:
            continue
        p = pairs.get(e.get("event_id") or "")
        if p:
            how = "shift" if p["shift_h"] else "filed"
            basis = (f"JXN Water's own record of this overflow ({p['jxn_record']}, its quarterly report to the court; "
                     f"paired by {' and '.join('our link' if w == 'link' else 'street address and day' for w in p['by'])}) "
                     + ("gives the start five hours earlier than EPA's table: read five hours earlier"
                        if p["shift_h"] else "gives the same minute as EPA's table: read as filed"))
            notes = {"clock_correction" if p["shift_h"] else "clock_reading": basis,
                     "clock_pairing": {"jxn_record": p["jxn_record"], "shift_h": p["shift_h"], "by": p["by"]}}
        else:
            how, notes = "day", {"clock_note": E.NET_UNCERTAIN_NOTE}
        (e.get("raw") or {}).pop("clock_pairing", None)
        if E.net_reread(e, how, notes):
            counts["read five hours earlier" if how == "shift" else "read as filed" if how == "filed"
                   else "dated to the day (no record of ours pairs)"] += 1
    return counts


def _instant(v) -> datetime | None:
    """A start as an instant in Jackson: a date alone is that day's start; a naive time (EPA's) is local."""
    if not v:
        return None
    s = str(v)
    try:
        if len(s) == 10:
            d = date.fromisoformat(s)
            return datetime(d.year, d.month, d.day, tzinfo=TZ)
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.replace(tzinfo=TZ) if t.tzinfo is None else t.astimezone(TZ)


# ---------------------------------------------------------------- reading and running

def read_report(state: dict, url: str, content: bytes, at: str, folder: str | None = None) -> dict:
    pages, bad_pages = C.pdf_pages(content)
    rep = parse_report(pages)
    rep.update(url=url, sha256=hashlib.sha256(content).hexdigest(), read_at=at, pages_not_read=bad_pages,
               folder=folder)
    prev = state.setdefault("reports", {}).get(url)
    attempt = {"sha256": rep["sha256"], "read_at": at, "rows": len(rep["rows"]), "bypasses": len(rep["bypasses"]),
               "rows_not_read": sum(rep["not_read"].values()), "pages_not_read": bad_pages,
               "parser_version": PARSER_VERSION}
    why = C.kept_read_reason(prev, row_keys(prev), row_keys(rep), bad_pages, sum(rep["not_read"].values()),
                             (prev or {}).get("parser_version") == PARSER_VERSION)
    if why:
        # a read that left a page unread (or more rows not read) and lacks saved rows never replaces the saved read;
        # one that left a page unread keeps the report pending (tried again every RETRY_H hours) with its saved rows
        prev.setdefault("attempts", []).append(attempt)
        if bad_pages:
            p = state.setdefault("pending", {}).get(url) or {}
            state["pending"][url] = {"reason": why, "since": p.get("since") or at, "last_tried": at}
        else:
            state.setdefault("pending", {}).pop(url, None)      # read whole: the fuller earlier read stands
        return prev
    rep["attempts"] = ((prev or {}).get("attempts") or []) + [attempt]
    state["reports"][url] = rep
    state.setdefault("pending", {}).pop(url, None)
    return rep


def _hours_since(then: str | None, now: str) -> float:
    if not then:
        return 1e9
    try:
        a = datetime.fromisoformat(then.replace("Z", "+00:00"))
        b = datetime.fromisoformat(now.replace("Z", "+00:00"))
    except ValueError:
        return 1e9
    return (b - a).total_seconds() / 3600


def due(state: dict, links: dict[str, dict], now: str, backfill: bool) -> list[str]:
    """Reports to fetch: listed reports from BACKFILL_FROM not yet read (hourly only the NEWEST newest quarters by their
    address, every one with --backfill), a report read by an older parser, and a pending report last tried RETRY_H
    hours ago or more."""
    listed = {u: v for u, v in links.items() if (v.get("guess") or "9999") >= BACKFILL_FROM}
    quarters = sorted({v["guess"] for v in listed.values() if v.get("guess")})
    newest = set(quarters[-NEWEST:])
    reps, pend = state.get("reports") or {}, state.get("pending") or {}
    out = []
    for u, v in sorted(listed.items(), key=lambda kv: (kv[1].get("guess") or "", kv[0])):
        rep = reps.get(u)
        p = pend.get(u)
        if p is not None:
            if _hours_since(p.get("last_tried"), now) >= RETRY_H:
                out.append(u)
            continue
        if rep is None and (backfill or v.get("guess") in newest):
            out.append(u)
        elif rep is not None and (rep.get("parser_version") or 0) < PARSER_VERSION:
            out.append(u)
    return out


def retained(prev: dict, state: dict, recs: list[dict]) -> list[dict]:
    """The previous events file's records none of whose reports the state holds (no state file, an emptied one):
    kept, so a lost state never drops an earlier record."""
    have = set(state.get("reports") or {})
    ids = {r["event_id"] for r in recs}
    out = []
    for r in prev.get("records") or []:
        if not isinstance(r, dict) or r.get("event_id") in ids:
            continue
        raw = r.get("raw") or {}
        if set(raw.get("reports") or []) & have:
            continue
        out.append({**r, "raw": {**raw, "retained_from": "the previous events file (no copy of its report in the state)"}})
    return out


def _get(url: str):
    return http_get(url, get=requests.get, headers=BROWSER_HEADERS, timeout=(20, 180), source_id=SOURCE_ID)


def places_for(state: dict, records_names: set[str], now: str) -> dict[str, dict]:
    return C.placement_cache(state, records_names, lambda: C.AreaWaters.load("MS", BOX), PLACE_VERSION, now)


def names_in(state: dict) -> set[str]:
    out = set()
    for rep in (state.get("reports") or {}).values():
        for r in rep.get("rows") or []:
            w, _ = water_of(r.get("water"))
            if w:
                out.add(w)
    return out


def run(now: str, state_path: Path = STATE_PATH, out: Path | None = None, get=_get, backfill: bool = False,
        echo: list[dict] | None = None, places: dict | None = None) -> int:
    state = read_json(state_path, {}) or {}
    pages_failed: list[str] = []
    links = state.get("index_reports") or {}
    if backfill or _hours_since(state.get("index_read_at"), now) >= INDEX_EVERY_H or not links:
        pages, failed = [], []
        for u in INDEXES:
            try:
                r = get(u)
                r.raise_for_status()
                pages.append((u, r.text))
            except Exception as e:      # noqa: BLE001 - one index page down: the other may list the reports
                failed.append(f"{u}: {error_text(e)}")
                pages_failed.append(f"{INDEX_NAMES[u]} not read ({error_text(e)})")
        found = report_links(pages)
        if not found:
            err = "index not read (" + ("; ".join(failed) or "no sewer quarterly report listed") + ")"
            write_events(SOURCE_ID, [], ok=False, error=err, meta={"indexes": INDEXES}, path=out)
            print(f"{SOURCE_ID}: FAILED {err}", file=sys.stderr)
            return 1
        links = {**links, **found}          # a report one page stops listing is still read from the state
        state["index_reports"] = links
        state["index_pages_failed"] = failed
        if not failed:
            state["index_read_at"] = now    # a page that failed is read again at the next run, not 6 hours on
    pend = state.setdefault("pending", {})
    for u in due(state, links, now, backfill):
        try:
            resp = get(u)
            resp.raise_for_status()
            read_report(state, u, resp.content, now, links.get(u, {}).get("folder"))
        except Exception as e:      # noqa: BLE001 - one report's failure never stops the rest; named, retried daily
            p = pend.get(u) or {}
            code = getattr(getattr(e, "response", None), "status_code", None)
            why = f"the report could not be fetched (HTTP {code})" if code else f"the report could not be read ({type(e).__name__})"
            pend[u] = {"reason": why, "since": p.get("since") or now, "last_tried": now}
    place_map = places if places is not None else places_for(state, names_in(state), now)
    write_json(state_path, state)
    epa_doc = None
    if echo is None:            # the EPA feed's events file: read here, and written back with the clock readings
        epa_doc = read_json(ECHO_EVENTS, {}) or {}
        echo = epa_doc.get("records") or []
    recs, links_echo = build(state, echo, place_map)
    clock = apply_clock(echo, clock_pairs(recs, echo))
    if epa_doc and epa_doc.get("records") and clock:
        epa_doc["meta"] = {**(epa_doc.get("meta") or {}), "jxn_clock": {"at": now, **dict(clock)}}
        write_json(ECHO_EVENTS, epa_doc)
    held = retained(read_json(out if out else EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}, state, recs)
    recs += held
    reps = state.get("reports") or {}
    listed = sorted({v.get("guess") for v in links.values() if v.get("guess") and v["guess"] >= BACKFILL_FROM})
    meta = {"registry_ids": [REGISTRY_ID], "indexes": INDEXES, "credit": AUTHORITY, "time_zone": TZ_NAME,
            "covers_operator": DISCHARGER_ID, "carried_from": BACKFILL_FROM,
            "reports_read": {u: {"quarter": v.get("quarter"), "published": v.get("published"),
                                 "rows": len(v.get("rows") or []), "bypasses": len(v.get("bypasses") or []),
                                 "rows_not_read": v.get("not_read"), "pages_not_read": v.get("pages_not_read"),
                                 "read_at": v.get("read_at")} for u, v in sorted(reps.items())},
            "quarters_listed": listed,
            "listed_not_read": sorted(u for u, v in links.items() if u not in reps and u not in pend
                                      and (v.get("guess") or "") >= BACKFILL_FROM),
            "pending": dict(sorted(pend.items())), "echo_links": dict(links_echo), "echo_clock": dict(clock),
            "placement": dict(Counter("placed" if r["water_slugs"] else ("listed, no record in Jackson"
                                                                         if (r["raw"].get("_placement") == "listed_only")
                                                                         else "no water reached or named")
                                      for r in recs if r["event_type"] == "sso")),
            "retained_from_previous_events": len(held), "index_pages_failed": state.get("index_pages_failed") or [],
            "cadence": f"the index pages at most every {INDEX_EVERY_H} hours; each report once; a failed report every {RETRY_H} hours"}
    problems = [f"{u}: {v['reason']}" for u, v in sorted(pend.items())]
    # a listed report still pending when its retry comes, or an index page not read (the other page may list only
    # older reports): the run is partial, its records written, health false until the report or page reads
    stale = [f"the {links.get(u, {}).get('guess') or 'listed'} report ({u.rsplit('/', 1)[-1]}) is still pending: "
             f"{v['reason']} (since {v.get('since')})" for u, v in sorted(pend.items())
             if _hours_since(v.get("since"), now) >= RETRY_H]
    gaps = pages_failed + stale
    if gaps:
        err = "; ".join(gaps)
        write_events(SOURCE_ID, recs, ok=False, partial=True, error=err, meta=meta, path=out)
        print(f"{SOURCE_ID}: PARTIAL {len(recs)} records from {len(reps)} reports; {err}", file=sys.stderr)
        return 1
    path = write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {len(recs)} records from {len(reps)} reports (EPA links {dict(links_echo)}"
          + (f"; pending: {'; '.join(problems)}" if problems else "") + f") -> {path}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true", help=f"read every listed report from {BACKFILL_FROM}")
    ap.add_argument("--file", help="a saved report PDF, read in place of the live one (needs --out)")
    ap.add_argument("--url", help="the address the saved report was published at")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.file:
        if not a.out:
            ap.error("--file needs --out")
        out = Path(a.out)
        state_path = out.with_suffix(".state.json")
        state = read_json(state_path, {}) or {}
        read_report(state, a.url or Path(a.file).name, Path(a.file).read_bytes(), now_iso())
        places = places_for(state, names_in(state), now_iso())
        write_json(state_path, state)
        recs, links = build(state, places=places)
        write_events(SOURCE_ID, recs, meta={"registry_ids": [REGISTRY_ID], "echo_links": dict(links)}, path=out)
        print(f"{SOURCE_ID}: {len(recs)} records from {a.file}")
        return 0
    out = Path(a.out) if a.out else None
    return run(now_iso(), out.with_suffix(".state.json") if out else STATE_PATH, out, backfill=a.backfill)


if __name__ == "__main__":
    sys.exit(main())
