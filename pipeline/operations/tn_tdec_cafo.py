"""Tennessee Division of Water Resources permits of concentrated animal feeding operations ->
data/build/operations/tn-tdec-cafo.json.

Source (registry tn-tdec-cafo; public, no sign-in, no token)
  "Permits" (REPORT_URL), an Oracle APEX interactive report of the Tennessee Department of Environment and
  Conservation's Division of Water Resources DataViewer (region DWR_PERMITS, "Report on Permits"): every permit of the
  division, one row a permit, its default view filtered to "Status not in 'Inactive, Withdrawn'". Each permit has a
  public page, "Permit Details" (not read: the record gives no link). The report's CSV export gives the fourteen
  columns of COLUMNS.

The read (REQUESTS; each GET through the shared transport, operations.base.fetch, in one requests.Session)
  1. The page (PAGE_URL): the report reset (RIR) and cleared of its filters (CIR), with the row search "CAFO"
     (IR_ROWFILTER). The host opens a session and redirects to the page in it; the session id is the page's own
     p_instance (SESSION). The page must reach the close of its main part; the active filters in its settings (the
     element DWR_PERMITS_control_panel, nothing outside it) must be exactly the row search (FILTERS); and it must give
     its row count ("1 - 50 of 807"). A page without one, "of more than", or a count at or past CAP (the report's own
     maxRowCount) fails the read.
  2. The CSV (csv_url) in that session with the same items, no redirect followed. It must hold exactly COLUMNS, end
     with a line break, give fourteen cells a row, and as many rows as the page counted (the count check).
  The session's cookies stay with the read: directly, in the read's own requests.Session; through the transport's
  proxy tiers, by the host's entry in data/residential-proxy-hosts.json ("session": true), which keeps the exit and
  the cookies of the tier that read the page for the CSV.
  3. The points (POINT_LAYER, below): the layer's description, its count and its rows for the permit types the reader
     keeps.

Rows (measured 2026-12-23: 807 rows)
  The row search matches "CAFO" in any column, so a row is kept only when its Permit Type is one of TYPES, the
  permit types of concentrated animal feeding operations: the four the viewer's "DWR Permit Types" (its menu; read
  2026-12-23) defines as such (CAFO-I, CAFO-Individual, CAFO-NoD, CAFO-NoDE: "General SOP for Class II Concentrated
  Animal Feeding Operations", "Individual NPDES Permit for Concentrated Animal Feeding Operations", "General SOP for
  Concentrated Animal Feeding Operations", the same "(100% waste export poultry)"), and the two older types the list
  writes and that page does not hold: CAFO, the coverages under the general NPDES permit for concentrated animal
  feeding operations (TNA numbers; the list's own row TNA000000 is that permit), and CAFO-SOP, state operating
  permits (SOP- numbers; the page's SOP is "State Operating Permit"). Each holds the word CAFO, so the row search
  finds every row of them. A row of another type the page defines (OTHER_TYPES) is counted by that type and kept
  nowhere; a type the page does not define fails the read (unknown_word). Two kinds of row are not operations and
  are left out, counted:
  - the general permits themselves (County "Statewide": TNA000000, SOPC00000, SOPCD0000, SOPCE0000 on 2026-12-23,
    each with the site name "State of Tennessee" and the division's office as its location), under which each
    operation's coverage has its own number;
  - a number outside the division's permit number forms (KEY; two on 2026-12-23: a demonstration record, and a TNU
    number, a form the viewer's permit types do not name, whose one record has the status Denial and no date).
  One record a Permit No. Rows of one number repeated word for word are one; rows of one number that disagree are not
  published (counted, named in the log by number).

Status (STATUS, a fixed table of the Status words: the viewer's "DWR Permitting Actions" (its menu; read 2026-12-23)
gives each word's meaning, and the division's notes on its permit data viewer (www.tn.gov, "Water Resources Data &
Map Viewers", read 2026-12-23) say what some of them mean for the permit)
  Active      in_force      "Active Permit"; the division: "An 'active' permit is one that is in effect."
  Reissuance  in_force      "Proposed Reissuance"; the division: a permit past its expiration date "remains active
                            where an application is received before the expiration date. The conditions for the
                            expired permit remain in effect until the permit has been re-issued."
  Inactive    not_in_force  "Inactivated"; the division: inactive when permit tracking is not necessary, and a
                            terminated permit "becomes inactive in the database".
  Denial      not_stated    "Proposed Denials": a proposal, while a permit being reissued may still be continued.
  New         not_stated    "Proposed New Permit Issuance": a proposed permit, while the list may already give its
                            issue and effective dates (one such permit on 2026-12-23).
  Incomplete  not_stated    "Application Incomplete"; the division: "The issued permit may be in effect (check to
                            see if it has an issue date)".
  Any other word fails the read (unknown_word).

Record (operations/schema.py)
  source_key  Permit No as written (KEY).
  name        Site Name as written. The list also names the permittee (Permittee Name): never read. A blank Site Name
              leaves the record without a name (none on 2026-12-23); Project Name is never read.
  address     Location as written (address_basis location) and town City as written: the permit's "Permit Details"
              page gives the list's Site Name, Location, City and County under "Parent Site", as the site's Site,
              Location, City and County (read 2026-12-23). County as written.
  point       the division's own: the layer's latitude and longitude for the permit number (agency_points.give_points),
              kept only inside the county the list names or within 500 m of its outline (data/reference/tn-counties.json),
              else none; each case counted. point_basis not_stated: the layer does not say what its point marks.
  permits     one entry: Permit No as the number, Permit Type as kind_as_written.
  status      Status as written; norm.status by STATUS.
  dates       {"Issued Date", "Effective Date", "Expiration Date"}: each as YYYY-MM-DD from the list's DD-MON-YYYY;
              a blank is no entry; another form fails the read.
  animals     none: the list gives no kind of animal and no count (norm.family not_stated).
  link_ids    npdes_permit: the number when it is in a federal form (NPDES), TN0 and six digits (an individual NPDES
              permit) or TNA and six digits (a coverage under the general NPDES permit for CAFOs, TNA000000); the
              SOPC, SOPCD, SOPCE and SOP- numbers are state operating permits.

Contact text: every text cell the record uses that reads as a telephone number or an e-mail address is left blank and
counted (operations.base.blank_contact_groups), after the rows of one number are compared as the list gives them.

Fields not read, and why
  Permittee Name: the holder of the permit (a person or a company), never part of a record where the list gives the
  site's name. Project Name: the record has its name from Site Name. Rating (the permit's rating, "Minor" or "N/A")
  and EFO Name (the division's field office): the record has no field for either.
"""
from __future__ import annotations

import html
import re
from datetime import date

from operations.agency_points import NO_POINT, give_points
from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             arcgis_rows, blank_contact_groups, bounded_int, csv_rows, fetch, oid_field,
                             session_context)
from operations.schema import as_written, operation

SOURCE_ID = "tn-tdec-cafo"
STATE = "TN"
VERSION = 1
HOST = "dataviewers.tdec.tn.gov"
BASE = f"https://{HOST}/dataviewers/"
REPORT_URL = BASE + "f?p=2005:34001"
ITEMS = "RIR,CIR:IR_ROWFILTER:CAFO"          # the report reset and cleared, then the row search "CAFO"
PAGE_URL = BASE + f"f?p=2005:34001:::NO:{ITEMS}"
REGION = "DWR_PERMITS"
CONTROL = "Row text contains 'CAFO'"
FILTERS = [CONTROL]
CAP = 100_000                # the report's maxRowCount: a count at or past it is not the whole list
MAX_PAGE_BYTES = 3_000_000   # the page (about 150 KB)
MAX_CSV_BYTES = 10_000_000   # the CSV (127 KB for 807 rows)
SESSION = re.compile(r'<input\b[^>]*\bname="p_instance"[^>]*\bvalue="(\d{6,20})"[^>]*>')
COLUMNS = ("Permit No", "Site Name", "Permittee Name", "Project Name", "Permit Type", "Status", "Rating", "Location",
           "City", "County", "EFO Name", "Issued Date", "Effective Date", "Expiration Date")
USED = ("Permit No", "Site Name", "Permit Type", "Status", "Location", "City", "County", "Issued Date",
        "Effective Date", "Expiration Date")
TEXT = ("Site Name", "Location", "City", "County")
DATE_COLUMNS = ("Issued Date", "Effective Date", "Expiration Date")
STATEWIDE = "Statewide"       # the County of the general permits themselves
KEY = re.compile(r"TN[0A]\d{6}|SOPC\d{5}|SOPC[DEI]\d{4}|SOP-\d{5}")
NPDES = re.compile(r"TN[0A]\d{6}")
MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
                                      "DEC"), 1)}
DATE = re.compile(r"(\d{2})-([A-Z]{3})-(\d{4})")

# The permit types of concentrated animal feeding operations (module docstring, Rows): the four the viewer's "DWR
# Permit Types" defines, and the two older types the list writes
TYPES = ("CAFO", "CAFO-I", "CAFO-Individual", "CAFO-NoD", "CAFO-NoDE", "CAFO-SOP")
# The other types "DWR Permit Types" defines (read 2026-12-23), each counted when the row search brings a row of it
OTHER_TYPES = ("ARAP", "Biosolids", "CBS", "CGP", "Const-Individual", "Dams", "Hydrostatic", "IWT", "Individual", "MS4",
               "Mining", "Pretreatment", "RMCP", "SOP", "TMSP", "TNHA", "TNP", "UST", "WTP")
# Status as the viewer writes it -> norm.status (module docstring, Status: the viewer's and the division's meanings)
STATUS = {"Active": "in_force", "Reissuance": "in_force", "Inactive": "not_in_force", "Denial": "not_stated",
          "New": "not_stated", "Incomplete": "not_stated"}
ADDRESS_BASIS = "location"

POINT_LAYER = "https://tdeconline.tn.gov/arcgis/rest/services/DWR_Public/MapServer/1"
POINT_COLUMNS = {"PERMIT_NUMBER": ("text", True), "PERMIT_TYPE": ("text", True), "LATITUDE": ("number", True),
                 "LONGITUDE": ("number", True), "COUNTY": ("text", True)}
POINT_BASIS = "not_stated"
LAYER_UNUSED = "rows of the map service for a permit the list does not hold"


def csv_url(session: str) -> str:
    return BASE + f"f?p=2005:34001:{session}:CSV::{ITEMS}"


# ------------------------------------------------------------------ the page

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
    """[(label, checked)] of the report's filters in its settings, the element DWR_PERMITS_control_panel and nothing
    outside it (the row search included)."""
    settings = element(page, f"{REGION}_control_panel")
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


def page_count(page: str) -> int:
    """The report's row count from its pagination ("1 - 50 of 807"); ReadError when the page gives none, two counts,
    or "of more than" (the report's cap)."""
    labels = [_text(x) for x in re.findall(r'class="a-IRR-pagination-label"[^>]*>(.*?)</span>', page, re.S)]
    counts = set()
    for t in labels:
        m = re.fullmatch(r"(\d[\d,]*) - (\d[\d,]*) of (more than )?(\d[\d,]*)", t)
        if not m:
            continue
        if m.group(3):
            raise ReadError("count_mismatch", "the report counts more rows than it gives (its cap)")
        counts.add(int(m.group(4).replace(",", "")))
    if len(counts) != 1:
        raise ReadError("count_mismatch", "the page gives no single count of its rows")
    return counts.pop()


def read_page(body: bytes) -> tuple[int, str]:
    """(the report's row count, the session id) of the page, after its checks (module docstring)."""
    try:
        page = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "the page is not UTF-8 text") from e
    if "</main>" not in page:
        raise ReadError("malformed", "the page ends before its main part closes")
    filters = page_filters(page)
    if not filters:
        raise ReadError("refused", "the page shows no row search")
    if sorted(label for label, on in filters if on) != FILTERS:
        raise ReadError("refused", "the page's filters are not the row search alone")
    n = page_count(page)
    if n >= CAP:
        raise ReadError("count_mismatch", "the report counts as many rows as it can give (its cap)")
    sessions = set(SESSION.findall(page))
    if len(sessions) != 1:
        raise ReadError("refused", "the page names no single session")
    return n, sessions.pop()


# ------------------------------------------------------------------ the CSV

def table(body: bytes, expected: int) -> list[dict]:
    """The CSV's rows, checked: the header is COLUMNS in order, the file ends with a line break, and its rows are the
    page's count."""
    head = body.lstrip()[:200].lower()
    if head.startswith((b"<!doctype", b"<html")):
        raise ReadError("refused", "the source answered a page, not the CSV")
    if not body.endswith((b"\n", b"\r")):
        raise ReadError("malformed", "the file ends inside a row")
    rows = csv_rows(body)
    if not rows:
        raise ReadError("empty", "the file holds no rows")
    if tuple(rows[0]) != COLUMNS:
        raise ReadError("columns", "the file's columns are not the ones the reader knows")
    if len(rows) != expected:
        raise ReadError("count_mismatch", f"the file gives {len(rows)} rows where the page counts {expected}")
    return rows


# ------------------------------------------------------------------ the records

def day(v) -> str | None:
    """A date of the list (09-JUN-2026) as YYYY-MM-DD; None for a blank; another form fails the read."""
    v = as_written(v)
    if v is None:
        return None
    m = DATE.fullmatch(v.strip())
    if not m or m.group(2) not in MONTHS:
        raise ReadError("columns", "a date column holds a date in another form")
    try:
        return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))).isoformat()
    except ValueError as e:
        raise ReadError("columns", "a date column holds a date that does not exist") from e


def check_row(a: dict) -> None:
    """Every kept row's words and dates before anything is grouped."""
    if as_written(a["Status"] or "") not in STATUS:
        raise UnknownWord("status (Status)")
    for c in DATE_COLUMNS:
        day(a[c])


def record(a: dict, read_at: str) -> dict:
    number = a["Permit No"].strip()
    status = as_written(a["Status"])
    dates = {c: d for c in DATE_COLUMNS if (d := day(a[c]))}
    address = as_written(a["Location"])
    links = {"npdes_permit": number} if NPDES.fullmatch(number) else {}
    return operation(
        SOURCE_ID, number, STATE,
        name_as_written=a["Site Name"],
        address_as_written=address, address_basis=ADDRESS_BASIS if address else None,
        town_as_written=a["City"], county_as_written=a["County"],
        lat=None, lon=None, point_basis="none",
        permits=[{"number": number, "kind_as_written": as_written(a["Permit Type"])}],
        status_as_written=status, dates_as_written=dates,
        link_ids=links, read_at=read_at,
        norm={"family": "not_stated", "status": STATUS[status], "class_as_listed": None})


def _add(d: dict, k: str, n: int = 1) -> None:
    d[k] = d.get(k, 0) + n


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld numbers) from the file's rows; independent of row order."""
    dropped, groups = {}, {}
    for a in rows:
        kind = as_written(a["Permit Type"] or "")
        if kind not in TYPES:
            if kind not in OTHER_TYPES:
                raise UnknownWord("permit type (Permit Type)")
            _add(dropped, f"rows of permit type {kind}")
            continue
        check_row(a)
        if (a["County"] or "").strip() == STATEWIDE:
            _add(dropped, "the general permits themselves (County Statewide)")
            continue
        key = (a["Permit No"] or "").strip()
        if not KEY.fullmatch(key):
            _add(dropped, "key outside its pattern")
            continue
        groups.setdefault(key, []).append({c: a[c] for c in USED})
    folded = 0
    for k, rs in groups.items():                 # a row repeated word for word is one
        unique = list({tuple(sorted(r.items())): r for r in rs}.values())
        folded += len(rs) - len(unique)
        groups[k] = unique
    withheld = sorted(k for k, rs in groups.items() if len(rs) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one number that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows repeated word for word": folded,
             "operations without a name": sum(1 for r in out if r["name_as_written"] is None),
             "operations with a federal permit number": sum(1 for r in out if "npdes_permit" in r["link_ids"]),
             NO_POINT: len(out)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


# ------------------------------------------------------------------ the division's own points

def layer_where() -> str:
    """The layer's rows of the permit types the reader keeps."""
    return "PERMIT_TYPE IN (" + ",".join(f"'{t}'" for t in TYPES) + ")"


def layer_rows(ctx) -> list[dict]:
    """The layer's rows of TYPES: the layer's description, its own count, then its rows by pages ordered by the
    object id, only the columns of POINT_COLUMNS asked for (operations.base.arcgis_rows)."""
    info = arcgis_layer(ctx, POINT_LAYER)
    order = oid_field(info)
    page = bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")
    where = layer_where()
    n = arcgis_count(ctx, POINT_LAYER, where)
    rows = arcgis_rows(ctx, POINT_LAYER, where, order, page, n, POINT_COLUMNS, tuple(POINT_COLUMNS))
    for a in rows:
        if as_written(a["PERMIT_TYPE"]) not in TYPES:
            raise ReadError("malformed", "a row of the map service is of a type the reader did not ask for")
        if not (isinstance(a["PERMIT_NUMBER"], str) and a["PERMIT_NUMBER"].strip()):
            raise ReadError("malformed", "a row of the map service has no permit number")
    return rows


def with_points(ctx, records: list, notes: dict) -> tuple[list, dict]:
    """The records with the division's own point where the rules of the module docstring give one, and the notes
    with the counts of the join and NO_POINT recounted."""
    if not records:
        return records, notes
    rows = layer_rows(ctx)
    keys = {r["source_key"] for r in records}
    got = [{"id": a["PERMIT_NUMBER"].strip(), "lat": a["LATITUDE"], "lon": a["LONGITUDE"], "county": a["COUNTY"],
            "words": None} for a in rows]
    records, tally = give_points(records, [g for g in got if g["id"] in keys], POINT_BASIS)
    notes = {**{k: v for k, v in notes.items() if k != NO_POINT}, **tally,
             LAYER_UNUSED: sum(1 for g in got if g["id"] not in keys),
             NO_POINT: sum(1 for r in records if r["lat"] is None)}
    return records, {k: n for k, n in notes.items() if n}


# ------------------------------------------------------------------ the read

def probe(ctx) -> dict:
    return {}                   # neither the report nor the layer gives a data date: read whole each run


def read(ctx, probed: dict) -> ReadResult:
    s = session_context(ctx)          # the page and its CSV in one session
    total, session = read_page(fetch(s, PAGE_URL, redirects=True, max_bytes=MAX_PAGE_BYTES))
    rows = table(fetch(s, csv_url(session), max_bytes=MAX_CSV_BYTES), total)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    records, notes = with_points(ctx, records, notes)
    return ReadResult(records=records, stated_count=total, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
