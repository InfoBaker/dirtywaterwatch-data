"""North Carolina DEQ's quarterly lists of complaints about animal feeding operations in which the department
determined a violation, as farm waste complaints -> data/build/events/nc-deq-afo-complaints-violations.json.

Source
  The Division of Water Resources' "Agricultural Complaint Data" page (INDEX_URL, registry
  nc-deq-afo-complaints-violations). It quotes G.S. 143-215.9D: complaints against agricultural operations, and the
  records of their investigation, "shall be considered confidential records unless and until a determination of a
  violation has occurred", and says what the lists hold: "The second set of tables below include a list of complaints
  about agricultural operations where a violation related to the complaint has been determined." It links one list per
  period, "List of Complaints in Table Format: <period>", a PDF or a
  Word file (.docx), and writes "No violations determined" for a period with none. The page says its lists cover "the
  previous six months" and are updated at least monthly, so a period's file can be replaced; on 2026-12-23 it linked
  19 lists, Nov. 1, 2018 to Sept. 30, 2026, with six periods marked "No violations determined" (July 2023 to March
  2024, October to December 2024, January to June 2026). Complaints without a determined violation stay confidential
  under that law and are not listed. Each list is a table under DEQ's title "List of Complaints Where A Violation was
  Determined" with seven columns: "Incident or Enforcement No.", "Date Received", the number of complaints with
  violations determined, "County", "Region", "Address" and "Permit #". The lists name no release, no material, no
  amount, no water and no end.

What a row is
  A complaint about an agricultural operation that DEQ investigated and in which it determined a violation. The list
  says nothing about a release reaching water, so every record is a complaint (farm.record_kind "complaint",
  farm.water_reached "not stated"): listed as the list gives it, never coloured and never traced
  (build/status.py farm_complaint). The incident or enforcement number carries a violation type code (NOV-2025-DV-0321:
  DV). The department's Animal Waste Management Annual Reports, linked from the same page, give each code's words in
  their civil penalty table (CODE_WORDS: "Discharge Violations (DV)", "Permit Conditions Violations (PC)", "Stream
  Standard Violations (SS)", "Other Water Quality Violations (WQ)", ...; the report of Oct. 1, 2025 is CODES_URL). The
  same reports count "Discharges from Animal Waste Management System" apart from "the number of discharges that
  reached surface waters of the state", so a DV code does not say that water was reached: a DV row is a complaint like
  every other. 2T has no words in those reports: the code is kept alone.

A run (budget: none fixed; one request at a time, PAUSE_S apart; RUN_LIMIT_S)
  Once in CHECK_H (20) hours: the page (one GET), then each linked list: a list at a new address is read whole (one
  GET); a list read before is asked for with its saved ETag and Last-Modified (If-None-Match, If-Modified-Since), and
  the host answers 304 when it is unchanged. A 200 whose bytes have the saved SHA-1 is unchanged too. So a day's run
  costs 20 requests on 2026-12-23 (the page, 91 KB, and 19 answers of 304), and the first run 20 requests and about
  2 MB. Every request goes through the shared transport (common.http_get) with a browser user agent; a redirect is
  followed on the department's own host only (HOSTS), at most MAX_REDIRECTS hops, each one a request. A run stops
  starting new requests after RUN_LIMIT_S (25 minutes), and an answer, a 304 or a network error that comes after it
  is dropped (OutOfTime); the lists not yet read are asked for at the next run, that one first.
  An answer is held to MAX_INDEX_BYTES or MAX_FILE_BYTES while it is received (a stated Content-Length over the limit
  is refused before the body is read, a body that passes it or ends short of its stated length is dropped).

Reading a list (by fixed code)
  PDF (pypdf, at most MAX_PAGES pages): the lists are printed from Word, which clips the text of each table cell to
  the cell's rectangle; a cell is that rectangle and the text drawn inside it, joined as drawn (Word ends a wrapped
  line with its own space, so "12/10/201" and "8" read "12/10/2018"); a row is the cells that share a band of the
  page; each cell goes to the column of the header cell above it, by position, so an empty cell is an empty column
  ("NOV-2022-DV-0087" has no address cell). A row whose number and date cells are empty at the top of a page after the
  first continues the row before it. Text drawn outside every cell that reads as part of a row (ROW_TEXT: a number, a
  date written with slashes, a permit number, "Multiple", "N/A"; a title, TITLE_TEXT, is none) refuses the list: a page
  whose cells lost their clipping.
  DOCX (zipfile and ElementTree; members at most MAX_UNZIPPED bytes in all, no document type declaration): each table
  row's cells, a merged cell by its grid span; a paragraph outside every table (at any depth) that reads as part of a
  row refuses the list. In both, the header row must name the seven columns (COLUMNS); a single cell across the
  columns after the header is a note line (the footnote "Multiple: Complaints where violations were determined and
  were received on multiple dates during this timeframe."), a blank row and the "TOTAL" row are left out and counted.
  A read is refused, and the list's saved rows stay (state files.<url>.last_failure, the run's errors), when the file
  is neither a PDF nor a DOCX, passes a bound, has no header, holds no row, holds fewer than SHORT_SHARE (nine
  tenths) of the rows its last good read held, or leaves empty on every row a column its last good read filled. The
  last good read is the list's own, or for a list the department moved to a new address, that of the same period at
  the old address (baseline_of). A cell a later read of the same list gives empty keeps the saved value
  (raw.cells_from_an_earlier_read, with the day it was read), and a row whose number or another cell is emptied keeps
  its saved key when exactly one saved row of the list agrees with every cell it gives. The page is refused, and
  nothing changes, when it holds a list line the reader cannot place (a line with two links, a link off HOSTS, a line
  with no link that is no "No violations determined"), links fewer than MIN_LISTS lists or holds fewer than
  SHORT_SHARE of the list lines its last good read held.

Records (one per incident or enforcement number; event id nc-deq-afo-complaints-violations:<key>; event_type
farm_release, status "unknown", no start and no end; authority DEQ's Division of Water Resources)
  - The key: the numbers in the cell (NUMBER: NOV-2025-DV-0321, NOD-2019-PC-0218, DV-2019-0074, PC-2024-0028 and the
    nine-digit incident numbers of the first list, 201900854), joined by "+" when a cell holds several. The same
    number in two lists, or twice in one (NOV-2022-PC-0237, received 3/16/2022 and 3/25/2022), is one record, and a
    row joins the record that holds any of its numbers (201900458 listed alone joins
    201900458+201900506+201900559): its first row in list order gives the record's fields, raw.rows holds every row
    with its list, raw.changed names each cell that differs and its values. A row a list no longer holds, or of a list
    the page no longer links, stays in raw.rows with the day of the first run without it. A row with no number
    ("Letter", "Verbal Warnings", "TBD" in the first list) keys on "row-", its list's first day and the first eight
    hex digits of the SHA-1 of its cells.
  - reported_at: "Date Received" (the day DEQ received the complaint), the earliest of the record's rows, at day
    precision (M/D/YYYY or M/D/YY as written, two-digit years read as 20YY; midnight in North Carolina's zone, with
    time_precision "day"); raw.date_received_as_written as written. "Multiple" is DEQ's word for complaints received
    on several dates in the period: no date, the footnote in raw.date_received_note. A date outside the period the page
    gives for its list is kept and marked (raw.outside_list_period). The list gives no release time: no start, no end.
  - County, region, address and permit number as written (raw); "N/A", "NA" and a blank are no permit. The county
    (raw.county) places the record on the state's and the county's lists.
  - A point only as the list gives it: a latitude and longitude written in the address cell ("Morrell Farm,
    34.984385, -77.708060") inside North Carolina's box (coord_source "source", raw.point_basis). No other point. The
    point DEQ's list of permitted animal facilities (operations source nc-deq-afo,
    data/build/operations/nc-deq-afo.json) gives for the row's permit number stays in raw only
    (raw.permit_list_point: the permit number, the point, the list and the day it was read) and sets no lat/lon
    until the site prints such a point's origin. The permit points are kept in the state (permit_points), so a permit
    list that is missing, unreadable or no longer holds the permit changes no saved one.
  - farm: record_kind "complaint", animal "not stated", water_reached "not stated". No material, no amount.
  - A record whose rows no list on the page holds any longer keeps its record: raw.no_longer_listed_since (the day of
    the first run without it) and raw.last_seen_in_list (the day a list holding it was last read or answered
    unchanged; a page read alone, or a list whose read failed, confirms nothing).

Run from pipeline/: python -m ingest.nc_deq_afo_complaints [--at ISO] [--state PATH] [--out PATH]
    [--operations PATH] [--index-file PATH] [--list-file URL=PATH ...]
  --index-file and --list-file read saved files instead of the network (tests, replays); --operations reads another
  copy of the permitted facility list.
"""
from __future__ import annotations

import hashlib
import html
import io
import logging
import re
import sys
import time
import zipfile
import zlib
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, http_get, now_iso, read_json
from common import write_events, write_json
from http_fallback import ProxyFetchError
from ingest.echo_pacing import Requests

SOURCE_ID = "nc-deq-afo-complaints-violations"
BASE = "https://www.deq.nc.gov"
INDEX_URL = (BASE + "/about/divisions/water-resources/water-quality-permitting/animal-feeding-operations/"
             "agricultural-complaint-data")
HOSTS = ("www.deq.nc.gov", "deq.nc.gov")
CODES_URL = "https://www.deq.nc.gov/water-resources/animalops/10012025afoannualreport/open"
CODES_TITLE = ("Animal Waste Management Annual Report, Oct. 1, 2025, Table 7, civil penalty assessment by type and "
               "region")
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
OPERATIONS_PATH = BUILD_DIR / "operations" / "nc-deq-afo.json"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
AUTHORITY = "North Carolina Department of Environmental Quality, Division of Water Resources"
CHECK_H = 20                # the page and its lists are asked for once in this many hours
RUN_LIMIT_S = 25 * 60       # a run starts no request after this many seconds; the rest follows at the next run
PAUSE_S = 1.0               # before every request to the host but the run's first
MAX_REDIRECTS = 3           # redirect hops a read may follow, each one a request
MAX_INDEX_BYTES = 3_000_000     # the page (91,120 bytes on 2026-12-23)
MAX_FILE_BYTES = 10_000_000     # a list (14,392 to 157,781 bytes on 2026-12-23)
MAX_PAGES = 40              # pages of a PDF list (one or two on 2026-12-23)
MAX_UNZIPPED = 20_000_000   # a DOCX list's members in all, as stated (about 75 KB on 2026-12-23)
MAX_LINKS = 400             # list lines the page may hold
MIN_LISTS = 5               # list files the page links at the least (19 on 2026-12-23)
SHORT_SHARE = 0.9           # a read with fewer list lines, or a list with fewer rows, than this share of the last
                            # good read is refused
NC_BOX = (-84.38, 33.79, -75.41, 36.64)     # west, south, east, north (operations/schema.py STATE_BOX)

# the seven columns, by the words their header cells begin with (the files word the count's heading two ways)
COLUMNS = (("incident", re.compile(r"^incident\b", re.I)), ("date_received", re.compile(r"^date received\b", re.I)),
           ("complaints", re.compile(r"^number of complaints\b", re.I)), ("county", re.compile(r"^county\b", re.I)),
           ("region", re.compile(r"^region\b", re.I)), ("address", re.compile(r"^address\b", re.I)),
           ("permit", re.compile(r"^permit\b", re.I)))
FIELDS = tuple(f for f, _ in COLUMNS)
# the violation type codes in the department's own words: the civil penalty table of its Animal Waste Management Annual
# Reports (2017-18, 2018-19, 2019-20 and 2024-25, all linked from INDEX_URL), "<words> (<code>)"
CODE_WORDS = {"SP": "Stipulated Penalties", "LM": "Limit/Monitoring Violation", "LV": "Limit Violations",
              "MV": "Monitoring Violations", "FK": "Fish Kills", "OV": "Operator Violations",
              "RV": "Renewal Violations", "CV": "Construction Violations", "DV": "Discharge Violations",
              "OP": "Operating Without Permits", "LA": "Late Annual Reports", "LR": "Late Monthly Reports",
              "PC": "Permit Conditions Violations", "SS": "Stream Standard Violations",
              "WQ": "Other Water Quality Violations", "GW": "Groundwater Standard Violations"}
NUMBER = re.compile(r"\b(?:NOV|NOD)-\d{4}-[A-Z0-9]{2}-\d{4}\b|\b[A-Z0-9]{2}-\d{4}-\d{4}\b|\b\d{9}\b", re.I)
# text outside every table cell that reads as part of a row: an incident or enforcement number, a date written with
# slashes, a permit number or the list's word "Multiple" (a page whose cells lost their clipping, a row typed outside
# the table)
ROW_TEXT = re.compile(r"\b(?:NOV|NOD)-\d{4}-|\b[A-Z0-9]{2}-\d{4}-\d{4}\b|\b\d{9}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|"
                      r"\b(?:AW[A-Z]|MHC|NCA)\d{4,6}\b|\bMultiple\b(?!:)|\bN/A\b", re.I)
# the lines above and around a list's table that are no row: its titles and the department's heading
TITLE_TEXT = re.compile(r"^(?:List of Complaints|N\.\s?C\.\s+Department of Environmental Quality)\b", re.I)


def row_text(parts: list[str]) -> bool:
    """A line outside the table, given as the pieces it is drawn in, that reads as part of a row (ROW_TEXT, on the
    pieces joined as drawn or with spaces), unless it is a title (TITLE_TEXT)."""
    joined, spaced = _clean("".join(parts)), _clean(" ".join(parts))
    if not joined or TITLE_TEXT.match(spaced) or TITLE_TEXT.match(joined):
        return False
    return bool(ROW_TEXT.search(joined) or ROW_TEXT.search(spaced))
NO_PERMIT = re.compile(r"^(?:n/?a|none|tbd|-+)?$", re.I)
DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})$")
MULTIPLE = re.compile(r"^multiple$", re.I)
TOTAL = re.compile(r"^total\b", re.I)
COORDS = re.compile(r"(?<![\d.])(-?\d{2}\.\d{3,})\s*,\s*(-\s?\d{2,3}\.\d{3,})(?![\d.])")
_MONTH = (r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
          r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
PERIOD = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}}),?\s*(\d{{4}})?\s*(?:to|through|thru|–|-)\s*{_MONTH}\s+(\d{{1,2}}),?"
                    r"\s*(\d{4})\b", re.I)
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}
LIST_LINE = re.compile(r"^List of Complaints\b", re.I)
# a link and its text; the address in double quotes, single quotes or none
HREF = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))[^>]*>(.*?)</a\s*>""", re.I | re.S)
NONE_WORDS = re.compile(r"\bNo violations? (?:were )?determined\b", re.I)

RECORD_NOTE = ("A complaint about an animal feeding operation, from the North Carolina Department of Environmental "
               "Quality's list of complaints in which it determined a violation. The list gives the incident or "
               "enforcement number, the date the complaint was received, the county, the regional office, the address "
               "and the permit number.")
DATE_BASIS = "The date is the day the department received the complaint. The list gives no date of a release."
TIME_NOTE = "Dates are days in North Carolina's time zone (America/New_York), with no time of day."
NO_WORDS = "The department's annual reports give words for the other codes and none for this one."
OUTSIDE_PERIOD = "The date received falls outside the period the department's page gives for this list."
POINT_IN_CELL = "the latitude and longitude written in the list's address cell"
PERMIT_LIST = "North Carolina Department of Environmental Quality, List of Permitted Animal Facilities"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# ---------------------------------------------------------------- the page

def _text(fragment: str) -> str:
    """The visible text of an HTML fragment, its spaces made plain and single."""
    t = html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).replace("\xa0", " ")
    return " ".join(t.split())


def period_of(label: str) -> dict:
    """{period_as_written, period_from, period_to} of a list line ("Nov. 1, 2018 to April 30, 2019"; "Oct. 1 to Dec.
    31, 2024" takes the closing year); {} when the line gives no period the reader can read."""
    m = PERIOD.search(label or "")
    if not m:
        return {}
    m1, d1, y1, m2, d2, y2 = m.groups()
    try:
        b, e = MONTHS[m1[:3].lower()], MONTHS[m2[:3].lower()]
        year2 = int(y2)
        year1 = int(y1) if y1 else (year2 - 1 if b > e else year2)
        start, end = date(year1, b, int(d1)), date(year2, e, int(d2))
    except (KeyError, ValueError):
        return {}
    return {"period_as_written": m.group(0), "period_from": start.isoformat(), "period_to": end.isoformat()}


def parse_index(page: str) -> dict:
    """{lists: [{url, label, period...}], none: [{label, period...}], odd: [text]} of the page: each line that begins
    "List of Complaints" with one link is a list, one with no link that says "No violations determined" is a period
    with none, any other is odd (counted). A link off the department's host is odd. ValueError when the page holds
    more than MAX_LINKS such lines."""
    lists, none, odd, seen = [], [], [], set()
    for piece in re.split(r"<br\s*/?>|</p\s*>|</li\s*>|</div\s*>|<p\b[^>]*>|<li\b[^>]*>", page or "", flags=re.I):
        text = _text(piece)
        if not LIST_LINE.match(text):
            continue
        if len(lists) + len(none) + len(odd) >= MAX_LINKS:
            raise ValueError(f"the page holds more than {MAX_LINKS} list lines: not read")
        links = [(a or b or c, _text(t)) for a, b, c, t in re.findall(HREF, piece)]
        links = [(h, t) for h, t in links if LIST_LINE.match(t)]
        if len(links) == 1 and not links[0][0].strip():
            odd.append(text)            # a link with no address
        elif len(links) == 1:
            url = urljoin(INDEX_URL, html.unescape(links[0][0]).strip())
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.hostname not in HOSTS:
                odd.append(text)
                continue
            if url in seen:
                continue
            seen.add(url)
            lists.append({"url": url, "label": links[0][1], **period_of(links[0][1])})
        elif not links and NONE_WORDS.search(text):
            none.append({"label": text, **period_of(text)})
        else:
            odd.append(text)
    return {"lists": lists, "none": none, "odd": odd}


def check_index(state: dict, got: dict) -> None:
    """ValueError (nothing changes) when the page holds a list line the reader cannot place (odd: no link and no "No
    violations determined", two links, a link off the department's host), links fewer than MIN_LISTS lists or holds
    fewer list lines than SHORT_SHARE of the last good read's."""
    if got["odd"]:
        raise ValueError(f"the page holds {len(got['odd'])} list lines the reader cannot place: a changed page, the "
                         "saved records stay")
    n = len(got["lists"])
    if n < MIN_LISTS:
        raise ValueError(f"the page links {n} lists, fewer than {MIN_LISTS}: a changed page, the saved records stay")
    prev = (state.get("index") or {}).get("lines") or 0
    lines = n + len(got["none"])
    if prev and lines < SHORT_SHARE * prev:
        raise ValueError(f"the page holds {lines} list lines where the last read held {prev}: a short page, the saved "
                         "records stay")


# ---------------------------------------------------------------- the lists' tables

def _clean(t: str | None) -> str:
    return " ".join((t or "").replace("\xa0", " ").split())


def _mul(a: tuple, b: tuple) -> tuple:
    """The product of two PDF matrices (a then b)."""
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


def _apply(m: tuple, x: float, y: float) -> tuple[float, float]:
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


def _clips(reader, page) -> list[tuple]:
    """The clipping rectangles a page sets with re ... W (or W*), in page space (x0, y0, x1, y1)."""
    from pypdf.generic import ContentStream
    ctm, stack, pending, out = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), [], None, []
    for operands, op in ContentStream(page.get_contents(), reader).operations:
        if op == b"q":
            stack.append(ctm)
        elif op == b"Q":
            ctm = stack.pop() if stack else ctm
        elif op == b"cm" and len(operands) == 6:
            ctm = _mul(tuple(float(v) for v in operands), ctm)
        elif op == b"re" and len(operands) == 4:
            x, y, w, h = (float(v) for v in operands)
            corners = [_apply(ctm, a, b) for a, b in ((x, y), (x + w, y + h))]
            pending = (min(c[0] for c in corners), min(c[1] for c in corners),
                       max(c[0] for c in corners), max(c[1] for c in corners))
            continue
        elif op in (b"W", b"W*") and pending:
            out.append(pending)
            continue
        pending = None
    return out


def _bands(cells: list[tuple]) -> list[list[tuple]]:
    """Cells (x0, y0, x1, y1, text) grouped in rows, top first: a cell joins a row when its height overlaps the row's
    first cell by more than half the smaller height; each row left to right."""
    rows: list[list[tuple]] = []
    for c in sorted(cells, key=lambda c: (-c[3], c[0])):
        for r in rows:
            a = r[0]
            overlap = min(a[3], c[3]) - max(a[1], c[1])
            if overlap > 0.5 * min(a[3] - a[1], c[3] - c[1]):
                r.append(c)
                break
        else:
            rows.append([c])
    return [sorted(r, key=lambda c: c[0]) for r in rows]


def pdf_pages(content: bytes) -> list[list[list[tuple]]]:
    """Per page, its rows of cells [(x0, x1, text)], top first (module docstring). ValueError when the file cannot be
    read or has more than MAX_PAGES pages."""
    import pypdf
    log = logging.getLogger("pypdf")
    level = log.level
    log.setLevel(logging.ERROR)         # pypdf's warnings about a page's fonts, for this read only
    try:
        try:
            reader = pypdf.PdfReader(io.BytesIO(content))
            if len(reader.pages) > MAX_PAGES:
                raise ValueError(f"the list has more than {MAX_PAGES} pages: not read")
            out = []
            for page in reader.pages:
                box = page.mediabox
                pw, ph = float(box.width), float(box.height)
                # a cell's clip, never the whole page's (the heading above the table is clipped to the page)
                clips = [c for c in set(_clips(reader, page)) if c[2] - c[0] > 1 and c[3] - c[1] > 1
                         and not (c[2] - c[0] > 0.9 * pw and c[3] - c[1] > 0.9 * ph)]
                texts: list[tuple] = []

                def seen(text, cm, tm, _font, _size, texts=texts):
                    if text and text != "\n":
                        texts.append((text.replace("\n", ""),) + _apply(cm, tm[4], tm[5]))
                page.extract_text(visitor_text=seen)
                owned: dict[tuple, list[str]] = {}
                stray: dict[int, list[str]] = {}
                for t, x, y in texts:
                    home = [c for c in clips if c[0] - 1 <= x <= c[2] + 1 and c[1] - 1 <= y <= c[3] + 1]
                    if home:
                        owned.setdefault(min(home, key=lambda c: (c[2] - c[0]) * (c[3] - c[1])), []).append(t)
                    else:
                        stray.setdefault(round(y), []).append(t)
                if any(row_text(ts) for ts in stray.values()):
                    raise ValueError("the list holds row text outside its table's cells: a changed list, not read")
                cells = [(c[0], c[1], c[2], c[3], _clean("".join(ts))) for c, ts in owned.items()]
                out.append([[(c[0], c[2], c[4]) for c in band] for band in _bands(cells)])
            return out
        except ValueError:
            raise
        except Exception as e:      # noqa: BLE001 - pypdf's many errors on a damaged file: one fixed message
            raise ValueError("the list's PDF cannot be read whole: not read") from e
    finally:
        log.setLevel(level)


def _docx_text(el) -> str:
    """A cell's text: each paragraph's runs joined, a tab or a break a space, the paragraphs joined by a space."""
    paras = []
    for p in el.iter(W + "p"):
        bits = []
        for x in p.iter():
            if x.tag == W + "t":
                bits.append(x.text or "")
            elif x.tag in (W + "tab", W + "br", W + "cr"):
                bits.append(" ")
        paras.append("".join(bits))
    return _clean(" ".join(paras))


def docx_rows(content: bytes) -> list[list[tuple]]:
    """The rows of the document's tables in order, each [(first grid column, last grid column, text)]. ValueError
    when the file is not a DOCX, passes MAX_UNZIPPED, declares a document type or cannot be parsed."""
    try:
        z = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as e:
        raise ValueError("the list is not a Word file") from e
    try:
        with z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise ValueError(f"the list's Word file expands past {MAX_UNZIPPED} bytes: not read")
            xml = z.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile, zlib.error, EOFError, OSError) as e:
        raise ValueError("the list's Word file cannot be read whole: not read") from e
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("the list's Word file declares a document type: not read")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError("the list's Word file cannot be parsed: not read") from e
    rows: list[list[tuple]] = []
    def outside(el):
        # the paragraphs outside every table, at any depth (a content control, w:sdt, holds its own)
        for ch in el:
            if ch.tag == W + "p":
                yield ch
            elif ch.tag != W + "tbl":
                yield from outside(ch)
    if any(row_text([_docx_text(p)]) for p in outside(root)):
        raise ValueError("the list holds row text outside its table: a changed list, not read")

    def walk(el, in_cell=False):
        for ch in el:
            if ch.tag == W + "tbl" and not in_cell:
                for tr in ch.iter(W + "tr"):
                    col, cells = 0, []
                    for tc in tr.findall(W + "tc"):
                        span_el = tc.find(f"{W}tcPr/{W}gridSpan")
                        try:
                            span = max(1, int(span_el.get(W + "val"))) if span_el is not None else 1
                        except (TypeError, ValueError):
                            span = 1
                        vm = tc.find(f"{W}tcPr/{W}vMerge")
                        cont = vm is not None and vm.get(W + "val", "continue") != "restart"
                        cells.append((col, col + span - 1, "" if cont else _docx_text(tc)))
                        col += span
                    rows.append(cells)
            elif ch.tag != W + "tbl":
                walk(ch, in_cell or ch.tag == W + "tc")
    walk(root)
    return rows


def header_of(cells: list[tuple]) -> dict | None:
    """{field: (x0, x1, heading as written)} when a row's cells are the seven column headings (COLUMNS), each once;
    else None."""
    got = {}
    for x0, x1, text in cells:
        name = next((f for f, rx in COLUMNS if rx.match(text)), None)
        if name is None and text:
            return None
        if name in got:
            return None
        if name:
            got[name] = (x0, x1, text)
    return got if len(got) == len(COLUMNS) else None


def _place(header: dict, x0: float, x1: float, pdf: bool) -> list[str]:
    """The columns a cell covers: in a PDF the column whose header holds the cell's middle (a cell as wide as two
    headers covers both); in a DOCX those whose grid columns it spans."""
    if pdf:
        mid = (x0 + x1) / 2
        return [f for f, (a, b, _t) in header.items() if (a - 1 <= mid <= b + 1) or (x0 - 1 <= (a + b) / 2 <= x1 + 1)]
    return [f for f, (a, b, _t) in header.items() if x0 <= a and b <= x1]


def table_rows(pages: list[list[list[tuple]]], pdf: bool) -> tuple[list[dict], dict]:
    """(rows, stats) of a list's pages of cell rows: each row {field: text} under the last header row seen, plus "_row"
    {header as written: text}. Notes (one cell across the columns), blank rows and TOTAL rows are counted in stats.
    ValueError when the list has no header row, or a row's cell lies outside the header's columns."""
    rows: list[dict] = []
    stats = {"pages": len(pages), "blank_rows": 0, "total_rows": 0, "notes": [], "continued_rows": 0, "headers": 0}
    header = None
    for pno, page in enumerate(pages):
        data_on_page = False
        for cells in page:
            h = header_of(cells)
            if h is not None:
                header = h
                stats["headers"] += 1
                continue
            if header is None:
                continue        # the department's heading and the list's title, above the table
            names = {f: v[2] for f, v in header.items()}
            texts = [c for c in cells if c[2]]
            if not texts:
                stats["blank_rows"] += 1
                continue
            if len(texts) == 1 and len(_place(header, texts[0][0], texts[0][1], pdf)) > 1:
                stats["notes"].append(texts[0][2])
                continue
            row = {f: "" for f in FIELDS}
            for x0, x1, t in texts:
                where = _place(header, x0, x1, pdf)
                if len(where) != 1:
                    raise ValueError("a row's cell lies outside the list's columns: a changed list, not read")
                row[where[0]] = _clean(f"{row[where[0]]} {t}")
            if TOTAL.match(row["incident"]):
                stats["total_rows"] += 1
                stats["total_as_written"] = row["complaints"] or None
                continue
            if pdf and pno > 0 and not data_on_page and rows and not row["incident"] and not row["date_received"]:
                # the rest of the row before it, carried over a page break
                for f in FIELDS:
                    if row[f]:
                        rows[-1][f] = _clean(f"{rows[-1][f]} {row[f]}")
                        rows[-1]["_row"][names[f]] = rows[-1][f]
                stats["continued_rows"] += 1
                data_on_page = True
                continue
            data_on_page = True
            row["_row"] = {names[f]: row[f] for f in FIELDS}
            rows.append(row)
    if header is None:
        raise ValueError("the list has no header row with its seven columns: a changed list, not read")
    return rows, stats


def read_list(content: bytes) -> tuple[list[dict], dict]:
    """(rows, stats) of a list file, a PDF or a DOCX by its first bytes. ValueError when it is neither, cannot be read
    or holds no row."""
    if content[:5] == b"%PDF-":
        rows, stats = table_rows(pdf_pages(content), pdf=True)
        stats["kind"] = "pdf"
    elif content[:2] == b"PK":
        rows, stats = table_rows([[[(a, b, t) for a, b, t in r] for r in docx_rows(content)]], pdf=False)
        stats["kind"] = "docx"
    else:
        raise ValueError("the list is neither a PDF nor a Word file: not read")
    if not rows:
        raise ValueError("the list holds no rows: a changed list, not read")
    stats["rows"] = len(rows)
    return rows, stats


# ---------------------------------------------------------------- rows and keys

def numbers_of(cell: str) -> list[str]:
    return [n.upper() for n in NUMBER.findall(cell or "")]


def code_of(number: str) -> str | None:
    """The violation type code of a number: NOV-2025-DV-0321 -> DV, DV-2019-0074 -> DV; None for an incident number."""
    parts = number.split("-")
    if len(parts) == 4:
        return parts[2]
    if len(parts) == 3:
        return parts[0]
    return None


def row_key(row: dict, period_from: str | None) -> str:
    """The record key of a row (module docstring)."""
    nums = numbers_of(row.get("incident"))
    if nums:
        return "+".join(dict.fromkeys(nums))
    cells = "|".join(row.get(f) or "" for f in FIELDS)
    return f"row-{(period_from or '').replace('-', '')}-{hashlib.sha1(cells.encode('utf-8')).hexdigest()[:8]}"


def day_of(text: str | None) -> date | None:
    """The day of a "Date Received" cell (M/D/YYYY or M/D/YY, read as 20YY); None for any other text."""
    m = DATE.match((text or "").strip())
    if not m:
        return None
    y = int(m.group(3))
    y = 2000 + y if y < 100 else y
    try:
        d = date(y, int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None
    return d if 1990 <= d.year <= 2099 else None


def permit_of(text: str | None) -> str | None:
    t = _clean(text)
    return None if NO_PERMIT.match(t) else t


def point_in_cell(address: str | None) -> tuple[float, float] | None:
    """A latitude and longitude written in the address cell, inside North Carolina's box; else None."""
    for m in COORDS.finditer(address or ""):
        lat, lon = float(m.group(1)), float(m.group(2).replace(" ", ""))
        w, s, e, n = NC_BOX
        if s <= lat <= n and w <= lon <= e:
            return lat, lon
    return None


def permit_points(path: Path | None) -> tuple[dict, str, str | None]:
    """({permit number: (lat, lon)}, note, the list's read_at) from DEQ's list of permitted animal facilities as the
    operations reader saved it; a point outside the state's box or with no coordinate pair is left out. ({}, why,
    None) when there is none."""
    try:
        doc = read_json(Path(path), None) if path is not None else None
    except (ValueError, OSError):
        doc = None          # a file cut short or unreadable: no permit points this run
    if not isinstance(doc, dict) or not isinstance(doc.get("operations"), list):
        return {}, "the permitted animal facility list is not available to this run", None
    out = {}
    for op in doc["operations"]:
        if not isinstance(op, dict) or op.get("point_outside_box") or op.get("point_not_a_coordinate"):
            continue
        lat, lon, key = op.get("lat"), op.get("lon"), op.get("source_key")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and isinstance(key, str):
            out[key.strip().upper()] = (float(lat), float(lon))
    read_at = doc.get("read_at") if isinstance(doc.get("read_at"), str) else None
    return out, f"the permitted animal facility list read at {read_at}", read_at


# ---------------------------------------------------------------- folding a list's read into the state

def check_list(before: list[dict], rows: list[dict]) -> None:
    """ValueError (the saved rows stay) when a list's read is short of its last good read (before), or a column its
    last good read filled is empty on every row."""
    if before and len(rows) < SHORT_SHARE * len(before):
        raise ValueError(f"the list holds {len(rows)} rows where its last read held {len(before)}: a short list, the "
                         "saved rows stay")
    lost = [f for f in FIELDS if any(r.get(f) for r in before) and not any(r.get(f) for r in rows)]
    if lost:
        raise ValueError(f"the list's column {', '.join(lost)} is empty on every row: cells lost, the saved rows stay")


def fold_list(entry: dict, rows: list[dict], stats: dict, head: dict, at: str, baseline: list[dict] | None = None,
              baseline_read_at: str | None = None) -> None:
    """A good read of a list into its entry. Its last good rows (the entry's own, else baseline: the same period's
    list at the address it had before) are checked against it (check_list) and stand in for what it empties: a row
    whose key this read cannot match (its number or another cell emptied) keeps the key of the one last good row that
    no other row of this read holds and that agrees with every cell this row gives; a cell this read gives empty keeps
    the last good value of the same key's row (the occurrence of that key that shares the most cells with it), with
    the day it was read."""
    before = entry.get("rows") or baseline or []
    check_list(before, rows)
    day = (entry.get("read_at") or baseline_read_at or at)[:10]
    by_key: dict[str, list[dict]] = {}
    for r in before:
        by_key.setdefault(r["key"], []).append(r)
    keys = [row_key(r, entry.get("period_from")) for r in rows]
    pair = pair_rows(rows, keys, by_key)
    spare = [b for b in before if not any(b is v for v in pair.values())]
    out = []
    for n, (r, key) in enumerate(zip(rows, keys)):
        r = dict(r)
        if n not in pair:
            fits = [b for b in spare if all(b.get(f) == r.get(f) for f in FIELDS if r.get(f))
                    and any(b.get(f) and not r.get(f) for f in FIELDS)]
            if len(fits) == 1:
                pair[n] = fits[0]
                key = fits[0]["key"]
                spare.remove(fits[0])
        r["key"] = key
        old = [pair[n]] if n in pair else []
        held = {}
        if old:
            was = old[0].get("kept_cells") or {}
            for f in FIELDS:
                if not r.get(f) and old[0].get(f):
                    r[f] = old[0][f]
                    held[f] = was.get(f, day)
            names = list(r.get("_row") or {})
            if held and len(names) == len(FIELDS):
                # the row as written, with the kept cells under this read's own headings
                r["_row"] = {n: r[f] for n, f in zip(names, FIELDS)}
        if held:
            r["kept_cells"] = held
        out.append(r)
    entry["rows"] = out
    entry["stats"] = stats
    entry["read_at"] = entry["confirmed_at"] = at
    entry.update({k: v for k, v in head.items() if v is not None})
    entry.pop("last_failure", None)


def pair_rows(rows: list[dict], keys: list[str], by_key: dict[str, list[dict]]) -> dict[int, dict]:
    """{index of a row of this read: the saved row it continues}: each row takes, among the saved occurrences of its
    key not yet taken, the one that shares the most cells with it (the first on a tie)."""
    left = {k: list(v) for k, v in by_key.items()}
    pair = {}
    for n, (r, key) in enumerate(zip(rows, keys)):
        olds = left.get(key) or []
        if olds:
            best = max(olds, key=lambda b: sum(1 for f in FIELDS if (b.get(f) or "") == (r.get(f) or "")))
            pair[n] = best
            olds.remove(best)
    return pair


def baseline_of(files: dict, url: str) -> tuple[list[dict] | None, str | None]:
    """(rows, read_at) of the list for the same period at an address the page no longer links, the latest read: the
    last good read of a list the department moved to a new address."""
    e = files.get(url) or {}
    if not e.get("period_from"):
        return None, None
    same = [x for u, x in files.items() if u != url and not x.get("in_index") and x.get("rows")
            and (x.get("period_from"), x.get("period_to")) == (e.get("period_from"), e.get("period_to"))]
    if not same:
        return None, None
    last = max(same, key=lambda x: x.get("read_at") or "")
    return last["rows"], last.get("read_at")


# ---------------------------------------------------------------- the network

class OutOfTime(ValueError):
    """The run's time limit passed before or while an answer was received: the address is asked for at the next run."""


def get(url: str, counter: Requests, headers: dict | None, limit: int, first: bool = False,
        deadline: float | None = None) -> tuple[int, bytes, dict]:
    """(status, body, headers) of one GET through the shared transport, paid from the run's counter with the pause
    before it (but the run's first); a 304 has no body. A redirect is followed on HOSTS only. The body is held to limit
    while it is received, and to deadline (time.monotonic()) before each request, while the body is received and
    before it is returned: past it, an answer, a 304 or a network error is OutOfTime."""
    def in_time():
        if deadline is not None and time.monotonic() > deadline:
            raise OutOfTime("the run's time limit passed: asked for again at the next run")
    for hop in range(MAX_REDIRECTS + 1):
        if not (first and hop == 0):
            time.sleep(PAUSE_S)
        in_time()
        if not counter.take():
            raise ValueError("the run's request budget is spent")
        try:
            r = http_get(url, get=requests.get, source_id=SOURCE_ID, headers={**BROWSER_HEADERS, **(headers or {})},
                         timeout=(20, 120), stream=True, allow_redirects=False, request_budget=counter)
        except (requests.RequestException, ProxyFetchError, OSError) as e:
            if deadline is not None and time.monotonic() > deadline:
                raise OutOfTime("the run's time limit passed: asked for again at the next run") from e
            raise
        try:
            if r.is_redirect:
                nxt = urljoin(url, r.headers.get("location") or "")
                parts = urlsplit(nxt)
                if parts.scheme != "https" or parts.hostname not in HOSTS:
                    raise ValueError("an address redirects off the department's host: not read")
                url = nxt
                continue
            if r.status_code == 304:
                in_time()
                return 304, b"", dict(r.headers)
            r.raise_for_status()
            try:
                stated = int(r.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                stated = 0
            if stated > limit:
                raise ValueError(f"the answer states {stated} bytes, over the limit of {limit}: not read")
            body = bytearray()
            for piece in r.iter_content(1 << 16):
                in_time()
                body += piece
                if len(body) > limit:
                    raise ValueError(f"the answer passed the limit of {limit} bytes: dropped")
            if stated and len(body) != stated:
                raise ValueError(f"the answer ended after {len(body)} of its {stated} bytes: dropped")
            in_time()
            return r.status_code, bytes(body), dict(r.headers)
        except (requests.RequestException, ProxyFetchError, OSError) as e:
            if deadline is not None and time.monotonic() > deadline:
                raise OutOfTime("the run's time limit passed: asked for again at the next run") from e
            raise
        finally:
            r.close()
    raise ValueError(f"more than {MAX_REDIRECTS} redirects")


def _validators(entry: dict) -> dict:
    out = {}
    if entry.get("etag"):
        out["If-None-Match"] = entry["etag"]
    if entry.get("last_modified"):
        out["If-Modified-Since"] = entry["last_modified"]
    return out


def _head(headers: dict, body: bytes) -> dict:
    h = {str(k).lower(): v for k, v in (headers or {}).items()}
    return {"etag": (h.get("etag") or "").strip() or None,
            "last_modified": (h.get("last-modified") or "").strip() or None,
            "size": len(body), "sha1": hashlib.sha1(body).hexdigest()}


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _name(entry: dict) -> str:
    """A list's name in an error: its period as the reader read it (dates of its own), never the page's words."""
    if entry.get("period_from"):
        return f"{entry['period_from']} to {entry.get('period_to')}"
    return "with no period the reader can read"


def due(state: dict, at: str) -> bool:
    """A run reads when lists of the last check are still to be asked for, or CHECK_H hours have passed since the
    page was last asked for."""
    return bool((state.get("cycle") or {}).get("todo")) or _hours_since((state.get("index") or {}).get("checked_at"),
                                                                        at) >= CHECK_H


def run(state: dict, fetch, at: str, out_of_time=lambda: False) -> dict:
    """One run on fetch(url, headers) -> (status, body, headers): the page when a check is due, then the lists still to
    be asked for, until they are done or out_of_time() says the run's time is up. Updates state in place; returns the
    run's counts and errors."""
    errors: list[str] = []
    stats = {"index": "not due", "lists_read": 0, "lists_unchanged": 0, "lists_failed": 0, "lists_left": 0,
             "bytes": 0, "index_ok": False}
    idx = state.setdefault("index", {})
    files = state.setdefault("files", {})
    cycle = state.setdefault("cycle", {})
    if not cycle.get("todo") and _hours_since(idx.get("checked_at"), at) >= CHECK_H:
        idx["checked_at"] = at          # the attempt: a page that fails is asked for again after CHECK_H
        try:
            status, body, _h = fetch(INDEX_URL, {})
            stats["bytes"] += len(body)
            if status != 200:
                raise ValueError(f"the page answered {status}")
            got = parse_index(body.decode("utf-8", errors="replace"))
            check_index(state, got)
        except (requests.RequestException, ProxyFetchError, ValueError, OSError) as e:
            errors.append(f"page: {error_text(e)}")
            idx["last_failure"] = {"at": at, "reason": error_text(e)}
            stats["index"] = "failed"
        else:
            listed = {x["url"] for x in got["lists"]}
            for x in got["lists"]:
                e = files.setdefault(x["url"], {"first_seen_at": at})
                e.update({k: v for k, v in x.items() if k != "url"})
                e["in_index"] = True
                e.pop("left_index_at", None)
            for url, e in files.items():
                if url not in listed and e.get("in_index", True):
                    e["in_index"] = False
                    e["left_index_at"] = at
            idx.update(read_at=at, lines=len(got["lists"]) + len(got["none"]), lists=len(got["lists"]),
                       none=got["none"], odd=got["odd"])
            idx.pop("last_failure", None)
            cycle.update(started_at=at, todo=[x["url"] for x in got["lists"]])
            stats["index"] = "read"
            stats["index_ok"] = True
    todo = list(cycle.get("todo") or [])
    while todo:
        if out_of_time():
            break
        url = todo.pop(0)
        entry = files.setdefault(url, {"first_seen_at": at, "in_index": True})
        entry["checked_at"] = at
        try:
            status, body, headers = fetch(url, _validators(entry) if entry.get("rows") else {})
            stats["bytes"] += len(body)
            if status == 304 and entry.get("rows"):
                stats["lists_unchanged"] += 1
                entry["confirmed_at"] = at
                entry.pop("last_failure", None)
                continue
            if status != 200:
                raise ValueError(f"the list answered {status}")
            head = _head(headers, body)
            if entry.get("rows") and head["sha1"] == entry.get("sha1"):
                entry.update({k: v for k, v in head.items() if v is not None})
                stats["lists_unchanged"] += 1
                entry["confirmed_at"] = at
                entry.pop("last_failure", None)
                continue
            rows, rstats = read_list(body)
            base, base_at = baseline_of(files, url) if not entry.get("rows") else (None, None)
            fold_list(entry, rows, rstats, head, at, base, base_at)
            stats["lists_read"] += 1
        except OutOfTime:
            todo.insert(0, url)         # not read: first in the queue of the next run
            break
        except (requests.RequestException, ProxyFetchError, ValueError, OSError) as e:
            stats["lists_failed"] += 1
            entry["last_failure"] = {"at": at, "reason": error_text(e)}
            errors.append(f"list {_name(entry)}: {error_text(e)}")
        finally:
            cycle["todo"] = list(todo)
    stats["lists_left"] = len(cycle.get("todo") or [])
    for url, e in sorted(files.items()):
        lf = e.get("last_failure")
        if lf and e.get("in_index") and lf.get("at") != at:
            # a list whose last attempt failed stays in every run's errors until it reads again
            errors.append(f"list {_name(e)}: the attempt at {lf.get('at')} failed ({lf.get('reason')})")
    lf = idx.get("last_failure")
    if lf and stats["index"] == "not due":
        errors.append(f"page: the attempt at {lf.get('at')} failed ({lf.get('reason')}); it is asked for again "
                      f"{CHECK_H} hours after it")
    fold_records(state, at)
    stats["errors"] = errors
    return stats


def _list_of(r: dict) -> tuple:
    """A row's list: its period, else its address (a list the department moves keeps its period)."""
    lst = r.get("_list") or {}
    return (lst.get("period_from"), lst.get("period_to")) if lst.get("period_from") else (lst.get("url"),)


def fold_records(state: dict, at: str) -> None:
    """The records' rows. A row of a list the page links joins the record of its key, or the record that holds any of
    its numbers already, in its key or in any saved row (201900458 listed alone joins 201900458+201900506+201900559); a
    list the page links at a new address and has not yet read whole keeps the rows of its old address (unconfirmed).
    A record keeps every row it held that the lists no longer hold (raw.rows marks it; one of two rows of the same key
    in a list is matched by its cells), so a list leaving the page loses no date or cell. A record is last listed at
    the latest confirmation (a good read, or an unchanged answer) of a list that holds it, never earlier than before;
    a record no list holds any longer keeps its rows and the day of the first run without it."""
    files = state.get("files") or {}
    recs = state.setdefault("records", {})
    owner: dict[str, str] = {}
    for key, rec in recs.items():
        nums = [] if key.startswith("row-") else key.split("+")
        for row in rec.get("rows") or []:
            nums += numbers_of(row.get("incident"))
        for n in nums:
            owner.setdefault(n, key)
    current: dict[str, list[dict]] = {}
    for url in sorted(files, key=lambda u: ((files[u].get("period_from") or ""), u)):
        e = files[url]
        if not e.get("in_index"):
            continue
        src, src_url = e, url
        if not e.get("rows"):
            base = [(u, x) for u, x in files.items() if u != url and not x.get("in_index") and x.get("rows")
                    and e.get("period_from") and (x.get("period_from"), x.get("period_to"))
                    == (e.get("period_from"), e.get("period_to"))]
            if base:
                src_url, src = max(base, key=lambda ux: ux[1].get("read_at") or "")
        lst = {"url": src_url, "label": src.get("label"), "period_as_written": src.get("period_as_written"),
               "period_from": src.get("period_from"), "period_to": src.get("period_to")}
        for r in src.get("rows") or []:
            key = r["key"]
            if not key.startswith("row-"):
                nums = key.split("+")
                key = next((owner[n] for n in nums if n in owner), key)
                for n in nums:
                    owner.setdefault(n, key)
            current.setdefault(key, []).append({**r, "_list": lst, "_confirmed_at": src.get("confirmed_at")})
    for key, rows in current.items():
        rec = recs.setdefault(key, {"first_seen_at": at})
        olds: dict[tuple, list[dict]] = {}
        for r in rec.get("rows") or []:
            olds.setdefault((_list_of(r), r["key"]), []).append(r)
        for r in rows:
            # each row of the lists continues the saved row of its list and key that shares the most cells with it
            same = olds.get((_list_of(r), r["key"])) or []
            if same:
                same.remove(max(same, key=lambda o: sum(1 for f in FIELDS if (o.get(f) or "") == (r.get(f) or ""))))
        # a saved row the lists no longer hold: kept, with the day of the first run without it
        kept = [{**r, "_not_listed_since": r.get("_not_listed_since") or at} for rs in olds.values() for r in rs]
        rec["rows"] = sorted(kept + rows, key=lambda r: ((r.get("_list") or {}).get("period_from") or ""))
        confirmed = [r["_confirmed_at"] for r in rows if r.get("_confirmed_at")]
        if confirmed:
            rec["last_listed_at"] = max(confirmed + [rec.get("last_listed_at") or ""])
        rec.pop("left_list_at", None)
    for key, rec in recs.items():
        if key not in current and not rec.get("left_list_at"):
            rec["left_list_at"] = at


def fold_permit_points(state: dict, points: dict, read_at: str | None) -> None:
    """Keep the permit list's point for each permit number a saved record gives (state permit_points), with the day of
    the permit list it came from; a permit list that is missing, unreadable or no longer holds a permit changes no
    saved point."""
    want = {p.upper() for r in (state.get("records") or {}).values() for row in r.get("rows") or []
            for p in [permit_of(row.get("permit"))] if p}
    saved = state.setdefault("permit_points", {})
    for permit in sorted(want):
        if permit in points:
            lat, lon = points[permit]
            saved[permit] = {"lat": lat, "lon": lon, "list_read_at": read_at}


# ---------------------------------------------------------------- the records

def _local_midnight(d: date) -> str:
    return datetime(d.year, d.month, d.day, tzinfo=TZ).isoformat()


def violation_types(numbers: list[str]) -> list[dict]:
    out = []
    for n in numbers:
        code = code_of(n)
        if code is None:
            continue
        item = {"number": n, "code": code, "words": CODE_WORDS.get(code)}
        if item["words"] is None:
            item["note"] = NO_WORDS
        out.append(item)
    return out


def make_record(key: str, saved: dict, points: dict, at: str) -> dict:
    """The farm_release complaint record of a saved key (module docstring); points: the saved permit points."""
    rows = saved.get("rows") or []
    first = rows[0] if rows else {}
    lst = first.get("_list") or {}
    nums = list(dict.fromkeys(n for r in rows for n in numbers_of(r.get("incident"))))
    days = [d for d in (day_of(r.get("date_received")) for r in rows) if d]
    day = min(days) if days else None
    permit = permit_of(first.get("permit"))
    county = first.get("county") or None
    raw = {"incident_or_enforcement_number": first.get("incident") or None, "numbers": nums,
           "date_received_as_written": first.get("date_received") or None,
           "report_date": day.isoformat() if day else None,
           "complaints_with_violations_as_written": first.get("complaints") or None,
           "county": county, "region": first.get("region") or None, "address": first.get("address") or None,
           "permit": permit, "permit_as_written": first.get("permit") or None, "state": "NC",
           "list": {"label": lst.get("label"), "url": lst.get("url"), "period": lst.get("period_as_written")},
           "row": first.get("_row") or {}, "record_note": RECORD_NOTE, "date_basis": DATE_BASIS,
           "time_zone": TZ_NAME, "time_note": TIME_NOTE, "_read_at": saved.get("last_listed_at") or at}
    types = violation_types(nums)
    if types:
        raw["violation_types"] = types
        raw["violation_words_source"] = {"title": CODES_TITLE, "url": CODES_URL}
    if MULTIPLE.match(first.get("date_received") or ""):
        files_notes = (first.get("_notes") or [])
        raw["date_received_note"] = next((n for n in files_notes if n.lower().startswith("multiple")), None) or \
            "The list writes Multiple for complaints received on several dates in its period."
    outside = [r for r in rows if day_of(r.get("date_received")) and (r.get("_list") or {}).get("period_from")
               and not ((r["_list"]["period_from"]) <= day_of(r["date_received"]).isoformat()
                        <= (r["_list"].get("period_to") or "9999"))]
    if outside:
        raw["outside_list_period"] = True
        raw["outside_list_period_note"] = OUTSIDE_PERIOD
    if len(rows) > 1:
        raw["rows"] = [{"list": (r.get("_list") or {}).get("period_as_written") or (r.get("_list") or {}).get("label"),
                        "url": (r.get("_list") or {}).get("url"), "row": r.get("_row") or {},
                        **({"no_longer_listed_since": r["_not_listed_since"][:10]} if r.get("_not_listed_since")
                           else {})} for r in rows]
        changed = {}
        for f in FIELDS:
            vals = [r.get(f) or "" for r in rows]
            if len(set(vals)) > 1:
                changed[f] = vals
        if changed:
            raw["changed"] = changed
    kept = {(f"{i}.{f}" if len(rows) > 1 else f): d
            for i, r in enumerate(rows) for f, d in (r.get("kept_cells") or {}).items()}
    if kept:
        raw["cells_from_an_earlier_read"] = kept
    lat = lon = coord_source = None
    here = point_in_cell(first.get("address"))
    if here:
        lat, lon, coord_source = here[0], here[1], "source"
        raw["point_basis"] = POINT_IN_CELL
    if permit and isinstance(points.get(permit.upper()), dict):
        # the permit list's point for the permit: in raw only, never the record's point
        pt = points[permit.upper()]
        raw["permit_list_point"] = {"permit": permit, "lat": pt.get("lat"), "lon": pt.get("lon"), "list": PERMIT_LIST,
                                    "list_read": (pt.get("list_read_at") or "")[:10] or None}
    if saved.get("left_list_at"):
        raw["no_longer_listed_since"] = saved["left_list_at"][:10]
        raw["last_seen_in_list"] = (saved.get("last_listed_at") or "")[:10] or None
    bad_date = bool(first.get("date_received")) and day is None and not MULTIPLE.match(first.get("date_received") or "")
    farm = {"record_kind": "complaint", "animal": "not stated", "water_reached": "not stated"}
    return event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                 waterbody_text=None, lat=lat, lon=lon, coord_source=coord_source, started_at=None, ended_at=None,
                 time_precision="day" if day else None, reported_at=_local_midnight(day) if day else None,
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_listed_at") or at,
                 material=None, volume_gal=None, volume_text=None, estimate_flag="unknown", authority=AUTHORITY,
                 source_url=lst.get("url") or INDEX_URL, raw=raw,
                 parse_error="a Date Received the reader cannot read" if bad_date else None, farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved key, the earliest date received first; points from the saved permit
    points (fold_permit_points)."""
    points = state.get("permit_points") or {}
    files = state.get("files") or {}
    saved = state.get("records") or {}
    for r in saved.values():
        for row in r.get("rows") or []:
            notes = ((files.get((row.get("_list") or {}).get("url")) or {}).get("stats") or {}).get("notes") or []
            row["_notes"] = notes
    out = [make_record(k, saved[k], points, at) for k in saved]
    for r in saved.values():
        for row in r.get("rows") or []:
            row.pop("_notes", None)
    out.sort(key=lambda r: (r["raw"].get("report_date") or "9999", r["source_record_id"]))
    counts = {"records": len(out), "complaints": len(out), "by_year": {}, "by_code": {},
              "with_point": {"source": 0}, "permit_list_point_in_raw": 0, "not_in_list": 0, "outside_list_period": 0,
              "no_date": sum(1 for r in out if not r["reported_at"])}
    for r in out:
        y = (r["raw"].get("report_date") or "")[:4] or "no date"
        counts["by_year"][y] = counts["by_year"].get(y, 0) + 1
        for t in r["raw"].get("violation_types") or []:
            counts["by_code"][t["code"]] = counts["by_code"].get(t["code"], 0) + 1
        if r["coord_source"]:
            counts["with_point"][r["coord_source"]] += 1
        counts["permit_list_point_in_raw"] += 1 if r["raw"].get("permit_list_point") else 0
        counts["not_in_list"] += 1 if r["raw"].get("no_longer_listed_since") else 0
        counts["outside_list_period"] += 1 if r["raw"].get("outside_list_period") else 0
    counts["by_year"] = dict(sorted(counts["by_year"].items()))
    counts["by_code"] = dict(sorted(counts["by_code"].items()))
    return out, counts


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _pairs(argv, flag) -> dict[str, Path]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv) and "=" in argv[i + 1]:
            k, v = argv[i + 1].rsplit("=", 1)
            out[k] = Path(v)
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_path = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    ops_path = Path(_arg(argv, "--operations") or OPERATIONS_PATH)
    index_file, list_files = _arg(argv, "--index-file"), _pairs(argv, "--list-file")
    offline = bool(index_file or list_files)
    state = read_json(state_path, {}) or {}
    counter, t0 = Requests(None), time.monotonic()

    def fetch(url: str, headers: dict) -> tuple[int, bytes, dict]:
        if offline:
            path = Path(index_file) if url == INDEX_URL and index_file else list_files.get(url)
            if path is None:
                raise ValueError("no saved copy of this address")
            body = path.read_bytes()
            return 200, body, {"Last-Modified": "saved file"}
        return get(url, counter, headers, MAX_INDEX_BYTES if url == INDEX_URL else MAX_FILE_BYTES,
                   first=not counter.made, deadline=t0 + RUN_LIMIT_S)

    if offline:
        # a replay reads every saved copy now
        state.setdefault("index", {}).pop("checked_at", None)
        state.setdefault("cycle", {})["todo"] = []
    stats = run(state, fetch, at, out_of_time=lambda: not offline and time.monotonic() - t0 > RUN_LIMIT_S)
    points, points_note, points_read = permit_points(ops_path)
    fold_permit_points(state, points, points_read)
    write_json(state_path, state)
    recs, counts = records(state, at)
    idx = state.get("index") or {}
    files = state.get("files") or {}
    meta = {"registry_ids": [SOURCE_ID], "url": INDEX_URL, "requests": counter.made, "bytes": stats.get("bytes"),
            "index": {"note": stats.get("index"), **{k: v for k, v in idx.items() if k not in ("none", "odd")}},
            "no_violations_determined": [x.get("period_as_written") or x.get("label") for x in idx.get("none") or []],
            "odd_lines": len(idx.get("odd") or []),
            "lists": {"linked": sum(1 for e in files.values() if e.get("in_index")),
                      "read": stats.get("lists_read", 0), "unchanged": stats.get("lists_unchanged", 0),
                      "failed": stats.get("lists_failed", 0), "left_for_next_run": stats.get("lists_left", 0),
                      "no_longer_linked": sum(1 for e in files.values() if not e.get("in_index"))},
            **counts, "points": points_note, "violation_words": {"title": CODES_TITLE, "url": CODES_URL},
            "errors": stats["errors"][:10],
            "cadence": (f"the page and a conditional request for each list once in {CHECK_H} hours; a list read again "
                        "when its address, date or bytes change")}
    if not state.get("records"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(stats["errors"][:5]) or "no list read yet", meta=meta,
                     path=out_path)
        print(f"{SOURCE_ID}: no list read yet; {counter.made} requests", file=sys.stderr)
        return 1
    if stats["errors"]:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(stats["errors"][:5]), meta=meta,
                     path=out_path)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: page {stats.get('index')}; lists read {stats.get('lists_read', 0)}, unchanged "
          f"{stats.get('lists_unchanged', 0)}, failed {stats.get('lists_failed', 0)}; {len(recs)} records "
          f"(complaints); {counter.made} requests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
