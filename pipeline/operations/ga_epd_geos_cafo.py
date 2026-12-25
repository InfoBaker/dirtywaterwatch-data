"""Georgia EPD's GEOS list of applications for coverage under its general permits for concentrated animal feeding
operations -> data/build/operations/ga-epd-geos-cafo.json.

Source (registry ga-epd-geos-cafo; a public web page, no sign-in, no token)
  GEOS, the Georgia Environmental Protection Division's online permit system, publishes "GEOS - Public" (PAGE), whose
  tab "Submitted Applications" lists the applications submitted through it, searched by its filters. The reader asks
  for one Application, "General Permits for CAFOs" (APPLICATION), and reads every row of the answer. A row is an
  application: the facility it is for, the application's submittal number, its App Type (new coverage, renewal,
  modification or termination), its program, the date it was submitted and its review status. The grid gives no
  permit number, county, address, point, animal or contact column: the Permit No. and County are search filters only.
  So no record carries a federal permit number, and beside EPA's permit file the export leaves none of them out.

The read (an ASP.NET form, in one requests.Session whose cookies the page sets)
  1. The page, by GET through the shared transport (operations.base.fetch, in the read's session: session_context):
     its form (the hidden fields, the text fields and each list's chosen value) and the Application list's option
     whose text is APPLICATION (exactly one; its value is the search's: 2121 on 2026-12-25).
  2. The search: a POST of that form with the Application chosen and the Search button. The answer is the grid's
     first page of PAGE_ROWS rows and the line "1 - 15 of 149 displayed, total 149 item(s)".
  3. Each further page: a POST of the last answer's form with the grid's pager event (Page$2, Page$3, ...).
  A POST goes from the read's session directly to the host (the shared transport reads by GET only, so a POST never
  takes its proxy tiers) under fetch's rules: PAUSE_S after the request before it, counted against MAX_REQUESTS, held
  to MAX_PAGE_BYTES while it is received (the page's GET too), a failure a fixed kind; a request that fails for a
  reason of the network (RETRY_KINDS) is asked once more after RETRY_PAUSE_S, once for each page in a run
  (ctx.asked_twice), and a redirect or any status but 200 fails the read. GitHub's runner read the page directly on
  2026-12-23 (200, 88,672 bytes).
  Checks, every answer: the page's form; the grid with exactly HEADINGS; the total line, its total the search's and
  its range the page's; the Application list still set to the search's value; the pager showing the page asked as
  the current one (a grid of more than one page); PAGE_ROWS rows on every page but the last, which holds the rest. An
  answer without the form or the grid (a server error page) fails the read (malformed), "No items found" fails it
  (empty), a submittal number read twice fails it (count_mismatch: the list moved while it was read), and the rows
  read must equal the total (count_mismatch). A row whose cells are not the grid's six in their form, or whose
  application is not APPLICATION, fails the read (columns).

Measured 2026-12-25 (read whole from this Mac, directly): 149 rows on 10 pages, 11 requests (the page, the search,
nine pages); 149 submittal numbers, 94 facility names as written (35 of them named in two to five applications, 90
applications in all), so 94 records; App Type "Concentrated Animal Feeding Operation (CAFO) - Renew" 55, "CAFO -
Terminate" 51, "... - New" 28, "... - Modify" 15; submitted from Sept. 29, 2020, to Dec. 21, 2026, one row with no
date. A run reads 1 + ceil(rows / 15) requests: about 28 at 400 rows, within MAX_REQUESTS with room for retries.

One record per facility (operations/schema.py: one record per operation per source)
  A facility named in more than one application is one record. Applications are one facility when their Facility
  cells agree once folded (fold): lower case, and every blank and mark of punctuation dropped, so "Example Creek
  Dairy, LLC" and "EXAMPLE CREEK  DAIRY LLC" are one facility. Names that differ by more than that (a word added,
  dropped or spelled otherwise: "Example Farm" and "Example Farms", "Example Dairy" and "Example Dairy Inc.") stay two
  records. The grid gives no town, county or facility number (the facility's own id sits behind the row's view
  button, a form event), so two facilities of exactly the same name would be one record.
  The record is read from the facility's latest application: the latest submitted date, then the higher submittal
  number (an application with no submitted date counts as earlier than every dated one). Each application's own
  submittal number is in link_ids, and each one's submitted date is in the record's dates, latest first.
  The count check: the rows read (applications) must equal the list's total; the records written and the applications
  folded into another application's record (counted) make up the applications read, with those left out (counted).

Record (operations/schema.py)
  source_key  "f" and the first 16 hexadecimal digits of the SHA-256 of the folded facility name (key_basis
              KEY_BASIS)
  name        the latest application's Facility cell as written, its white space made single blanks as the page shows
              it: the grid's one name column, which GEOS heads "Facility". An application whose Facility cell is blank
              (or left blank as contact text, below) names no facility: it is left out and counted.
  type        the latest application's App Type as written: the kind of application ("Concentrated Animal Feeding
              Operation (CAFO) - New", "CAFO - Terminate")
  status      the latest application's Review Status as written (STATUS_WORDS, the page's own list of submittal
              statuses; any other word, in any application, fails the read: unknown_word); a blank cell is no status
              (counted, by application). norm.status not_stated: a review status is the application's, and a record is
              never in force or not in force by it.
  dates       for each application with a date, latest first, {"Submitted on (Submittal No. N)": YYYY-MM-DD}: GEOS's
              own labels, "Submitted on:" from the Type cell ("Submitted on: MM/DD/YYYY") and "Submittal No:" from
              its filter, with the application's number N; an application with no date gives none (counted)
  link_ids    {"geos_submittal": the submittal number, or every one, latest first, when the facility is named in more
              than one application}: each application's own id (digits, as the grid writes it)
  point       none (point_basis none): the grid gives no location; every record is listed, none is drawn
  norm        family not_stated (no animal column), status not_stated, class none
  record_url  none: the row's view button is a form event, not an address

Fields not kept: the program ("Wastewater" on every row), the application's name (APPLICATION on every row, checked),
the Metadata column (blank on every row) and the view button. The grid holds no owner, contact, mailing address,
telephone number or e-mail address. Contact text: a cell read that holds a telephone number or e-mail address is left
blank and counted (operations.base.blank_contact_cells), application by application before the fold, so no such text
is folded into a key.
"""
from __future__ import annotations

import hashlib
import math
import re
from datetime import date
from html.parser import HTMLParser

from common import BROWSER_HEADERS
from operations.base import (CONTACT_NOTE, NETWORK_ERRORS, PAUSE_S, RETRY_KINDS, RETRY_PAUSE_S,
                             RETRY_STATUS, ReadError, ReadResult, UnknownWord, blank_contact_cells, fetch,
                             request_failed, session_context)
from operations.schema import operation

SOURCE_ID = "ga-epd-geos-cafo"
STATE = "GA"
VERSION = 2
HOST = "https://geos.epd.georgia.gov"
PAGE = HOST + "/GA/GEOS/Public/Client/GA_GEOS/Public/Pages/PublicApplicationList.aspx"
APPLICATION = "General Permits for CAFOs"
PAGE_ROWS = 15
PREFIX = "ctl00$ctl00$SimpleMainContent$MainContent$ucApplicationSubmitList$"
APP_FIELD = PREFIX + "ddlApplication"
BUTTON = PREFIX + "btnSearch"
GRID_EVENT = PREFIX + "GridView1"
FORM_ID = "form1"
GRID_ID = "SimpleMainContent_MainContent_ucApplicationSubmitList_GridView1"
HEADINGS = ("", "Facility", "App Info.", "Type", "Review Status", "Metadata")
ROW_CLASSES = ("grdRow", "grdRowAlt")
POST_HEADERS = {**BROWSER_HEADERS, "Referer": PAGE, "Origin": HOST}
MAX_PAGE_BYTES = 2_000_000    # one answer (a page of the grid: about 140,000 bytes on 2026-12-25)
# the page's own list of submittal statuses (the Submittal Status filter, read 2026-12-25), each word as the grid
# writes it; a review status, so no word makes a record in force or not in force
STATUS_WORDS = frozenset({
    "Admin Review Completed", "Admin Review Start", "Approved", "Certificate Issued", "Complete Submittal",
    "Engineering Review", "Final Technical Review", "On Hold", "Partial Submittal", "Permit Issued",
    "Pre- Application Review Complete", "Public Comment Period Closed", "Public Comment Period Open",
    "ReAssignSubmittalType", "Renewal Archived", "Revision Archived", "Technical Review", "Technical Review Completed",
    "WLA Review"})
SUBMITTAL = re.compile(r"(\d{1,12}) - (\S(?:.*\S)?)")
APP_TYPE = re.compile(r"App Type:(?: (\S(?:.*\S)?))?")
SUBMITTED = re.compile(r"Submitted on:(?: (\d{2})/(\d{2})/(\d{4}))?")
TOTAL = re.compile(r"(\d{1,6}) - (\d{1,6}) of (\d{1,6}) displayed, total (\d{1,6}) item\(s\)")
NO_ITEMS = "No items found"
BLOCK = frozenset({"br", "div", "p", "li", "ul", "ol", "table", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6"})
NOTE_NO_DATE = "applications with no submitted date"
NOTE_NO_STATUS = "applications with no review status"
NOTE_NO_POINT = "operations without a point"
NOTE_FOLDED = "applications folded into another application's facility record"
NOTE_REPEAT = "facilities named in more than one application"
DROP_NO_NAME = "applications that name no facility"
KEY_BASIS = "facility name, case, spacing and punctuation folded"
LINK = "geos_submittal"
DATE_LABEL = "Submitted on (Submittal No. {})"


def line(text: str) -> str:
    """Text as the page shows it: white space made single blanks, trimmed."""
    return " ".join(text.split())


class PageParser(HTMLParser):
    """The page's form (inputs and lists inside the form FORM_ID), its grid (the table GRID_ID: the heading cells, each
    row of ROW_CLASSES as cells of lines, a <br> or a block element ending a line, and the pager's current page) and
    its visible text. Scripts and styles are not text; a table inside the grid (the pager's) is read for its current
    page only."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inputs, self.selects, self.text = [], {}, []
        self.form_seen, self.grid_seen = False, False
        self.headings, self.rows, self.current = [], [], []
        self._form = 0
        self._hidden = 0
        self._select, self._option = None, None
        self._grid = 0            # table depth inside the grid table (1: the grid's own rows)
        self._tr = None           # "head", "row", "pager" or "other" for the grid's own row
        self._cell = None
        self._span = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag in ("script", "style", "template"):
            self._hidden += 1
        if tag == "form" and a.get("id") == FORM_ID:
            self._form += 1
            self.form_seen = True
        elif tag == "form" and self._form:
            self._form += 1
        if self._form and tag == "input":
            self.inputs.append((a.get("name"), (a.get("type") or "text").lower(), a.get("value", ""),
                                "checked" in a))
        elif self._form and tag == "select" and a.get("name"):
            self._select = a["name"]
            self.selects.setdefault(self._select, [])
        elif self._select is not None and tag == "option":
            self._option = [a.get("value", ""), "", "selected" in a]
            self.selects[self._select].append(self._option)
        if tag == "table":
            if self._grid:
                self._grid += 1
            elif a.get("id") == GRID_ID:
                self._grid, self.grid_seen = 1, True
        elif self._grid == 1 and tag == "tr":
            cls = a.get("class", "")
            self._tr = ("head" if cls == "grdHead" else "row" if cls in ROW_CLASSES else
                        "pager" if cls == "grdPager" else "other")
            if self._tr == "row":
                self.rows.append([])
        elif self._grid == 1 and tag in ("td", "th") and self._tr in ("head", "row"):
            self._cell = [""]
            (self.headings if self._tr == "head" else self.rows[-1]).append(self._cell)
        elif self._grid > 1 and self._tr == "pager" and tag == "span":
            self._span = ""
        if self._cell is not None and tag in BLOCK:
            self._cell.append("")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template"):
            self._hidden = max(0, self._hidden - 1)
        if tag == "form" and self._form:
            self._form -= 1
        elif tag == "select":
            self._select, self._option = None, None
        elif tag == "option":
            self._option = None
        if self._cell is not None and tag in BLOCK and tag not in ("td", "th"):
            self._cell.append("")
        if tag == "table" and self._grid:
            self._grid -= 1
            if not self._grid:
                self._tr, self._cell = None, None
        elif self._grid == 1 and tag in ("td", "th"):
            self._cell = None
        elif self._grid == 1 and tag == "tr":
            self._tr, self._cell = None, None
        elif tag == "span" and self._span is not None:
            self.current.append(line(self._span))
            self._span = None

    def handle_data(self, data):
        if self._hidden:
            return
        self.text.append(data)
        if self._option is not None:
            self._option[1] += data
        if self._cell is not None:
            self._cell[-1] += data
        if self._span is not None:
            self._span += data

    def visible(self) -> str:
        return line(" ".join(self.text))


def cell_lines(cell: list[str]) -> list[str]:
    """A cell's lines as the page shows them, blank lines left out."""
    return [x for x in (line(t) for t in cell) if x]


def parse(body: bytes) -> PageParser:
    """The page's parts; an answer without the form fails the read (malformed)."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "the page is not UTF-8 text") from e
    p = PageParser()
    p.feed(text)
    p.close()
    if not p.form_seen:
        raise ReadError("malformed", "the answer is not the list's page (no form)")
    return p


def form_fields(p: PageParser) -> dict:
    """The fields a browser sends with the form: every hidden and text input with its value, each checked box, and
    each list's chosen option (the first option when none is chosen); never a button or an image."""
    out = {}
    for name, kind, value, checked in p.inputs:
        if not name or kind in ("submit", "image", "button", "reset", "file"):
            continue
        if kind in ("checkbox", "radio") and not checked:
            continue
        out[name] = value
    for name, options in p.selects.items():
        chosen = [o for o in options if o[2]] or options[:1]
        out[name] = chosen[0][0] if chosen else ""
    return out


def application_value(p: PageParser) -> str:
    """The value of the Application list's option whose text is APPLICATION (exactly one), else the read fails."""
    hits = [o[0] for o in p.selects.get(APP_FIELD, []) if line(o[1]) == APPLICATION and o[0]]
    if len(hits) != 1:
        raise ReadError("columns", "the page's Application list does not offer the list's application once")
    return hits[0]


def chosen(p: PageParser, name: str) -> str | None:
    """The chosen option's value of a list, or None."""
    sel = [o[0] for o in p.selects.get(name, []) if o[2]]
    return sel[0] if len(sel) == 1 else None


def check_page(p: PageParser, value: str, page: int, total: int | None) -> tuple[int, list]:
    """(the total, the page's rows) after the checks of the module docstring for an answer of the search asked."""
    vis = p.visible()
    if NO_ITEMS in vis and not p.rows:
        raise ReadError("empty", "the search found no application")
    if not p.grid_seen:
        raise ReadError("malformed", "the answer holds no grid")
    if tuple(" ".join(cell_lines(c)) for c in p.headings) != HEADINGS:
        raise ReadError("columns", "the grid's headings are not the ones the reader knows")
    if chosen(p, APP_FIELD) != value:
        raise ReadError("refused", "the answer is not of the search asked")
    m = TOTAL.findall(vis)
    if len(m) != 1:
        raise ReadError("malformed", "the answer does not give its total once")
    first, last, shown, stated = (int(x) for x in m[0])
    if not stated:
        raise ReadError("empty", "the search found no application")
    if shown != stated or (total is not None and stated != total):
        raise ReadError("count_mismatch", "the answer's total differs from the search's")
    want = min(PAGE_ROWS, stated - PAGE_ROWS * (page - 1))
    if want <= 0 or len(p.rows) != want or (first, last) != (PAGE_ROWS * (page - 1) + 1,
                                                             PAGE_ROWS * (page - 1) + want):
        raise ReadError("page_short", "a page does not hold the rows its place in the list calls for")
    pages = math.ceil(stated / PAGE_ROWS)
    if pages > 1 and p.current != [str(page)]:
        raise ReadError("page_short", "the answer is not the page asked")
    return stated, p.rows


def row(cells: list) -> dict:
    """One grid row as {key, facility, app_type, submitted, status}; a row of another form fails the read."""
    if len(cells) != len(HEADINGS):
        raise ReadError("columns", "a row does not hold the grid's six cells")
    facility, info, typ, status = (cell_lines(c) for c in cells[1:5])
    if len(info) != 2 or len(typ) != 2 or len(status) > 1 or len(facility) > 1:
        raise ReadError("columns", "a row's cells are not in the form the reader knows")
    s, t, d = SUBMITTAL.fullmatch(info[0]), APP_TYPE.fullmatch(info[1]), SUBMITTED.fullmatch(typ[1])
    if not (s and t and d):
        raise ReadError("columns", "a row's cells are not in the form the reader knows")
    if s.group(2) != APPLICATION:
        raise ReadError("columns", "a row is not an application of the list's kind")
    return {"key": s.group(1), "facility": facility[0] if facility else None, "app_type": t.group(1),
            "submitted": day(d), "status": status[0] if status else None}


def day(m) -> str | None:
    """"Submitted on: MM/DD/YYYY" as YYYY-MM-DD; None when the cell gives no date."""
    if not m.group(1):
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
    except ValueError as e:
        raise ReadError("malformed", "a submitted date is not a calendar date") from e


def fold(name: str | None) -> str:
    """A facility name folded for recognizing one facility across its applications: lower case (casefold), and every
    character that is not a letter or a digit (a blank, a mark of punctuation) dropped. "Example Creek Dairy, LLC" and
    "EXAMPLE CREEK  DAIRY LLC" are one facility; "Example Farm" and "Example Farms" stay two."""
    return "".join(c for c in (name or "").casefold() if c.isalnum())


def key_of(name: str) -> str:
    return "f" + hashlib.sha256(fold(name).encode("utf-8")).hexdigest()[:16]


def latest_first(apps: list[dict]) -> list[dict]:
    """A facility's applications, latest first: by submitted date (none counts as earlier than every date), then by
    the higher submittal number."""
    return sorted(apps, key=lambda a: (a["submitted"] or "", int(a["key"])), reverse=True)


def record(key: str, apps: list[dict], read_at: str) -> dict:
    """A facility's record from its applications, latest first: the latest one's name, type and status, every one's
    submittal number and date."""
    last = apps[0]
    ids = [a["key"] for a in apps]
    return operation(
        SOURCE_ID, key, STATE, name_as_written=last["facility"], type_as_written=last["app_type"],
        status_as_written=last["status"],
        dates_as_written={DATE_LABEL.format(a["key"]): a["submitted"] for a in apps if a["submitted"]},
        link_ids={LINK: ids[0] if len(ids) == 1 else ids}, key_basis=KEY_BASIS, point_basis="none",
        read_at=read_at, norm={"family": "not_stated", "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the grid's rows, one record per facility (the module
    docstring); independent of row order."""
    seen = set()
    for a in rows:
        if a["key"] in seen:
            raise ReadError("count_mismatch", "a submittal number was read twice")
        seen.add(a["key"])
        if a["status"] is not None and a["status"] not in STATUS_WORDS:
            raise UnknownWord("review status")
    # contact text is blanked application by application, before the fold, so none is folded into a key
    kept, blanked = blank_contact_cells(rows, ("facility", "app_type", "status"))
    groups, unnamed = {}, 0
    for a in kept:
        if not fold(a["facility"]):
            unnamed += 1
            continue
        groups.setdefault(key_of(a["facility"]), []).append(a)
    out = [record(k, latest_first(apps), read_at) for k, apps in sorted(groups.items())]
    folded = sum(len(apps) - 1 for apps in groups.values())
    if len(out) + folded + unnamed != len(rows):
        raise ReadError("count_mismatch", "the records and the applications folded or left out differ from the "
                                          "applications read")
    notes = {CONTACT_NOTE: blanked, NOTE_NO_DATE: sum(1 for a in kept if not a["submitted"]),
             NOTE_NO_STATUS: sum(1 for a in kept if a["status"] is None), NOTE_NO_POINT: len(out),
             NOTE_FOLDED: folded, NOTE_REPEAT: sum(1 for apps in groups.values() if len(apps) > 1)}
    dropped = {DROP_NO_NAME: unnamed} if unnamed else {}
    return out, dropped, {k: n for k, n in notes.items() if n}, []


# ------------------------------------------------------------------ the form's requests

def poster(ctx):
    """The read's session's post (the session whose getter the context holds: session_context), else the read fails."""
    post = getattr(getattr(ctx.get, "__self__", None), "post", None)
    if not callable(post):
        raise ReadError("request", "the read holds no session to send the search form")
    return post


def _post_key(label: str) -> str:
    """A POST as asked once more at most in a run (ctx.asked_twice), apart from the page's GET."""
    return f"{PAGE} {label}"


def _post_once(ctx, post, form: dict, label: str, again: bool = False) -> bytes:
    """One POST of the form from the read's session, PAUSE_S after the previous request, counted, held to
    MAX_PAGE_BYTES."""
    if not again and ctx.meter.requests:
        ctx.sleep(PAUSE_S)
    if not ctx.meter.take():
        raise ReadError("budget", "the source's request budget for the run is spent")
    if again:
        ctx.asked_twice.add(_post_key(label))   # counted once the second request is taken from the budget
    try:
        r = post(PAGE, data=form, headers=POST_HEADERS, timeout=(20, 180), stream=True, allow_redirects=False)
    except NETWORK_ERRORS as e:
        raise request_failed(e) from e
    try:
        if r.is_redirect:
            raise ReadError("refused", "the source answered a redirect")
        if r.status_code in RETRY_STATUS:
            raise ReadError("server_error", f"the source answered HTTP {r.status_code}")
        if r.status_code != 200:
            raise ReadError("refused", f"the source answered HTTP {r.status_code}")
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > MAX_PAGE_BYTES:
            raise ReadError("too_large", f"the answer states more than {MAX_PAGE_BYTES} bytes")
        body, n = [], 0
        try:
            for piece in r.iter_content(1 << 16):
                n += len(piece)
                if n > MAX_PAGE_BYTES:
                    raise ReadError("too_large", f"the answer passed {MAX_PAGE_BYTES} bytes")
                body.append(piece)
        except NETWORK_ERRORS as e:    # cut or timed out while the body was read
            raise request_failed(e) from e
        ctx.meter.bytes += n
        return b"".join(body)
    finally:
        r.close()


def post_form(ctx, post, form: dict, label: str) -> bytes:
    """_post_once, asked once more after a request that failed on the network (operations.base's rule)."""
    try:
        return _post_once(ctx, post, form, label)
    except ReadError as e:
        if e.kind not in RETRY_KINDS or _post_key(label) in ctx.asked_twice or ctx.meter.spent:
            raise
    ctx.sleep(RETRY_PAUSE_S)
    return _post_once(ctx, post, form, label, again=True)


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    ctx = session_context(ctx)
    first = parse(fetch(ctx, PAGE, max_bytes=MAX_PAGE_BYTES))
    value = application_value(first)
    post = poster(ctx)
    form = {**form_fields(first), APP_FIELD: value, BUTTON: "Search"}
    answer = parse(post_form(ctx, post, form, "search"))
    total, got = check_page(answer, value, 1, None)
    rows = [row(c) for c in got]
    for page in range(2, math.ceil(total / PAGE_ROWS) + 1):
        form = {**form_fields(answer), "__EVENTTARGET": GRID_EVENT, "__EVENTARGUMENT": f"Page${page}"}
        answer = parse(post_form(ctx, post, form, f"Page${page}"))
        _total, got = check_page(answer, value, page, total)
        rows += [row(c) for c in got]
    if len(rows) != total:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the list states {total}")
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=total, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
