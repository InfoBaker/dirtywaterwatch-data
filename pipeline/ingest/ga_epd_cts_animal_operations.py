"""Georgia EPD's concluded complaints about confined animal operations, as farm waste complaints ->
data/build/events/ga-epd-cts-animal-operations.json.

Source (registry ga-epd-cts-animal-operations; public, no sign-in)
  The Environmental Protection Division's Complaint Tracking System, https://cts.gaepd.org/. EPD's page for it
  (https://epd.georgia.gov/rules-laws-enforcement/complaint-tracking-system) says it holds complaints "received by EPD
  from third parties after January 1, 1998, for which EPD's investigation of the complaint has concluded", so a
  complaint appears only after EPD closes it (2026: 0 to 77 days from receipt to closure). The operator's own reports
  are not in it. A complaint's page ("Public Copy", /Complaint/<id>) gives the time EPD received it, the closure, the
  "Nature of Complaint" (the complainant's allegation), the concerns, the place (location, city, county), the source
  (its name and, where entered, its permit as "Facility ID Number"), the source's contact, and EPD's "Actions": dated
  entries by EPD staff (Initial Investigation, Follow-Up Investigation, Status Letter, Notice Of Violation ...) with
  what they found in their own words. It gives no point, no water field, no quantity and no time of a release.

Requests (each counted in meta.requests; one at a time, PAUSE_S between two; a run stops reading after RUN_WALL_S)
  The list: GET /Search?DateFrom=<y>-01-01&DateTo=<y>-12-31&Concern=<CONCERN> (the concern "Water Quality Confined
  Animal Operations" by its id), for the current year and the year before on Georgia's clock, and every year from
  FIRST_YEAR (2000) that has not yet been read whole, so a run with no saved state reads every year from 2000 (215
  complaints on 2026-12-23, received 2007 to 2026; none before 2007). The page gives "Total: N" and 25 rows a page ("Showing: 1 – 25"; further pages
  by &p=2 ...): a list that pages is read to its end (a year stopped at the run's time limit is read whole at the
  next run), and a year whose rows are
  fewer or more than its Total, repeat an ID, or whose page lacks its Total or its results table, is a failed read.
  Then the page of each complaint never read, or whose list row changed (status, closure date, source, place, staff,
  concerns), newest first, until none is left or the run has taken RUN_WALL_S (25 minutes): what is left is read
  at the next run, so the whole history is read in the first run or two. The state is saved after each page, so a
  run stopped from outside keeps every page it read. A page saved for a closed complaint ("Approved/Closed") whose row is unchanged is never read
  again; a complaint the list shows open is read again every REREAD_H hours. Every GET goes through the shared
  transport (common.http_get) with a browser's headers; the transport's further requests (its proxy tiers for a host
  that refuses the runner, a redirect hop) are counted with it. An answer the transport calls a bot check
  fails that read with the transport's own words; nothing is worked around. A redirect from the host, an answer over
  MAX_BYTES while it is received, or a page whose expected parts are missing is a failed read: a list row or a page of
  another concern, a page that ends before </main>, lacks one of the fields every public copy shows (NEEDED_TERMS),
  shows a field for the complainant (the public copy has none), or, for a closed complaint, lacks Complaint Closed,
  its Actions or its Attachments, or holds an Actions entry with no text. An open complaint's copy shows no Actions
  and no Attachments, and reads with none.
  Cost: the first run 27 list requests (2000 to 2026, 29 to 57 KB each, about 1.1 MB) and 215 complaint pages (about
  25 to 60 KB each, about 9 MB): 242 reads, about 10 MB; a later run 2 list requests and the pages of new or changed
  complaints (most runs 2 requests; about a complaint a week in 2026). The refresh's own cap for this feed is
  RUN_WALL_S and a minute (Makefile, FEED_CAP_ingest_ga_epd_cts_animal_operations). GitHub's runner gets no direct
  connection to the host (refresh 51370710637, runner probe 51353044911), and most of Webshare's data-centre proxies
  cannot reach it either (on 2026-12-23 six of nine tries from this project's measuring machine failed, the proxy
  answering the CONNECT request with an error after 91 s; the ISP tier read eleven of eleven). There each read costs
  two requests and about 17 s: a direct try that ends at the connect timeout (TIMEOUT, 10 s), the transport's
  two-second pause, a proxied read of 3 to 6 s and the one-second pause; so the first run's 242 reads take about 70
  minutes, over three runs. A data-centre proxy that does not connect is left out for the rest of the run.
  A run stops reading after STOP_AFTER (3) reads in a row fail at the transport (no connection on any route, a
  timeout, a bot check, an error status), with the transport's words in its line and first in meta.errors and the
  feed's error; what is left is read at the next run, and the saved complaints stay as they are. A read that is
  answered with a page clears the count, whether or not the page can be read. A run whose every read fails therefore
  ends after three reads: about 9 requests and under two minutes when no proxy connects (the first read tries three
  proxies of each tier, which the transport then leaves out for the run), 6 requests and under three minutes when
  each proxied request goes unanswered after it is sent.

Failed reads (the saved complaints stay; meta.errors, state years.<y>.last_failure; the feed's health is false)
  A failed year folds nothing of that year: no complaint is added, changed or marked no longer listed. A year read
  whole with fewer complaints than SHORT_SHARE (nine tenths) of the last good read of that year, or of the saved
  complaints still listed for it, is a short answer and refused; a few short is taken. A complaint a good read of its
  year no longer shows keeps its record (raw.no_longer_listed_since, raw.last_seen_in_source). A page that fails to
  read keeps the saved fields; it is tried again at the next run, and after MAX_READ_FAILURES failures once in
  SLOW_RETRY_H hours. A re-read that gives fewer Actions entries or fewer attachments than the saved read, or no
  receipt time, keeps the saved read. A field a re-read gives empty keeps the saved value
  (raw.kept_from_an_earlier_read). A failed read stays in every run's output until it reads.

Records (one per complaint ID; event id ga-epd-cts-animal-operations:<ID>; event_type farm_release, status "unknown",
no end, no point, no quantity)
  - Every complaint EPD files under the concern is kept (the list's own selection); the concerns stay in raw.
  - record_kind "complaint" (a third party's complaint: listed, never coloured, never traced), except where EPD's own
    Actions entries say the waste reached a water: the shared clause rules (ia_dnr_focomp_spills.water_reached,
    imported unchanged) read the Actions entries' texts only, never the "Nature of Complaint", and give
    water_reached "yes"; that record is an "agency_record" with EPD's sentence quoted (farm.water_reached_words and
    raw.record_kind_basis). Actions that say no water was reached are "no" only by the shared rules' own plain
    denials, quoted in raw._no_water_reason ("there was no evidence of a direct path of manure making that far to the
    creek" is not one: not stated); everything else "not stated". A Notice Of Violation entry alone says nothing of
    a water and stays in raw.actions as written. A part of an entry that relays another person's account (RELAYED,
    a verb of speech or attribution: "Contacted complainant; they indicated that ... allowing it to run into a nearby
    creek") is the teller's account written down by EPD, never EPD's finding: a yes stands only on EPD's own parts,
    with their words and waters (the rules run again without the relayed parts); a yes resting on relayed parts alone
    is "not stated" with every water kept as maybe reached (raw.water_relayed). The account carries to the later parts
    of its sentence until a part opens on EPD's own subject ("we", "I", "EPD", "staff"; OWN_SUBJECT). A noun that
    names the case ("the complaint", "the trip report") relays nothing; a part that describes the complaint's content
    ("the complaint which dealt with drains ... entering waters of the state") relays it. A part that tells where the
    inspector went ("I went to the stream at the crossing", STAFF_WENT) is set aside the same way. Entries typed with
    every word capitalised (2007 to 2010: "Dobbins Af Base Is Discharging Into This Creek") are a form the rules do not
    read: the record is "not stated" (raw.water_note). "Approved/Closed" and "Administratively Closed" are closed.
  - The water's name only from EPD's Actions texts, by the shared rules' naming rule (waterbody_text: the waters said
    reached or, hedged, maybe reached; never one said not reached). The allegation stays in raw.complainant_allegation
    as written, labelled the complainant's, and names no water of the record.
  - reported_at "Complaint Received" (date and time, Georgia's clock, America/New_York; raw.time_zone). No start: the
    system gives no time of a release (raw.start_note). "Complaint Closed" is raw only (raw.case), never an end.
  - farm.facility_as_written the Source Name as written; raw.facility_id the Facility ID Number (a permit such as
    GAG920024) where entered, the city, county and location as written; the source contact, the staff and office, the
    Actions entries with their dates and staff names, and the attachments' names as the page gives them.
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of): EPD's Actions texts, then the source's name; the
    allegation is never read for it.
  - drain_entered_words: the Actions clauses that say the waste entered a drain (the shared drain rule), never beside
    a no.
  - source_url the complaint's public page.
  "[Not entered]" is no value.

Run from pipeline/: python -m ingest.ga_epd_cts_animal_operations [--at ISO] [--state PATH] [--out PATH]
    [--raw-dir DIR] [--list-file YEAR[:PAGE]=page.html ...] [--page-file ID=page.html ...]
  --list-file and --page-file read saved pages instead of the network (tests, replays).
"""
from __future__ import annotations

import html
import json
import math
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S

SOURCE_ID = "ga-epd-cts-animal-operations"
BASE = "https://cts.gaepd.org"
SEARCH_URL = BASE + "/Search"
DETAIL_URL = BASE + "/Complaint/{cid}"
CONCERN = "8f8d8185-b08d-43b7-ba3f-a27d67684745"       # "Water Quality Confined Animal Operations"
CONCERN_NAME = "Water Quality Confined Animal Operations"
SCOPE_URL = "https://epd.georgia.gov/rules-laws-enforcement/complaint-tracking-system"
SCOPE_QUOTE = ("received by EPD from third parties after January 1, 1998, for which EPD's investigation of the "
               "complaint has concluded")
STATE_PATH = BUILD_DIR / "ga-epd-cts-animal-operations-state.json"
AUTHORITY = "Georgia Environmental Protection Division, Complaint Tracking System"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
FIRST_YEAR = 2000            # a run with no saved state reads every year from this one to the current one
PAGE_SIZE = 25               # rows a list page shows
MAX_BYTES = 2_000_000        # an answer held to this while it is received (pages of 40 to 70 KB)
SHORT_SHARE = 0.9
PAUSE_S = 1.0                # between two requests to the host
# (connect, read) seconds for each request, direct or through a proxy. Through Webshare's ISP and data-centre proxies
# from this project's measuring machine on 2026-12-23, the proxy answered the CONNECT request in 0.6 to 1.0 s, the TLS
# handshake took 0.6 to 3.0 s and the status line came 1.1 to 1.4 s after the request. The runner gets no direct
# connection to the host, so every request pays the connect timeout once before the proxies.
TIMEOUT = (10, 30)
REREAD_H = 24                # a complaint the list shows open is read again after this many hours
MAX_READ_FAILURES = 5
SLOW_RETRY_H = 7 * 24
RUN_WALL_S = 25 * 60         # a run stops reading after this long; what is left is read at the next run
STOP_AFTER = 3               # reads in a row that fail at the transport stop the run; the rest waits for the next run
HEADERS = {**BROWSER_HEADERS, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
LIST_HEAD = ["ID", "Date Received", "Status", "Source & Location", "Staff/Office Assigned", "Area(s) of Concern"]
ROW_KEYS = ("received", "status", "source", "items", "staff", "office", "concerns")
NOT_ENTERED = re.compile(r"^\s*\[\s*not\s+entered\s*\]\s*$", re.I)
# the statuses of a closed complaint (2007 to 2026 on 2026-12-23: "Approved/Closed", and "Administratively Closed" on
# 16 older complaints); any other status ("Under Investigation") is an open one
CLOSED = re.compile(r"^(?:Approved/Closed|Administratively\s+Closed)\b", re.I)
LIMITS = ("A complaint from a third party that EPD filed under its concern for confined animal operations, posted "
          "after EPD's investigation concluded. The page gives the time EPD received it, the complainant's "
          "allegation, the place and EPD's dated actions; it gives no point, no quantity and no time of a release.")
TIME_NOTE = "Complaint Received as the page gives it, read on Georgia's clock (Eastern time)."


class ReadError(ValueError):
    """A list or complaint page that cannot be folded (module docstring, Failed reads)."""


# ---------------------------------------------------------------- text

def text_of(fragment: str | None, blank_lines: bool = True) -> str | None:
    """The text of an HTML fragment: line breaks kept (<br> and the source's own), tags taken out, entities read,
    each line's spaces collapsed and its ends trimmed (blank lines inside dropped when blank_lines is false: an
    address); None for an empty text or "[Not entered]"."""
    s = re.sub(r"<br\s*/?>", "\n", fragment or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(x.replace(" ", " ").replace("‑", "-").split()) for x in s.split("\n")]
    if not blank_lines:
        lines = [x for x in lines if x]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    out = "\n".join(lines)
    return None if not out or NOT_ENTERED.match(out) else out


def flat(fragment: str | None) -> str | None:
    """text_of on one line (an address's lines joined by a space)."""
    t = text_of(fragment)
    return " ".join(t.split()) if t else None


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}


def short_date(s: str | None) -> str | None:
    """'2-Sep-2026' (the list's and the Actions' form) -> '2026-09-02'; None when it is not one."""
    m = re.fullmatch(r"\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s*", s or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return datetime(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def long_time(s: str | None) -> tuple[str | None, str | None]:
    """'January 3, 2023 2:30 PM' (the complaint page's form) -> (ISO on Georgia's clock, "minute"); a date alone ->
    (that day's start, "day"); (None, None) when it is neither."""
    t = " ".join((s or "").split())
    for fmt, precision in (("%B %d, %Y %I:%M %p", "minute"), ("%B %d, %Y", "day")):
        try:
            d = datetime.strptime(t, fmt)
        except ValueError:
            continue
        return d.replace(tzinfo=TZ).isoformat(), precision
    return None, None


# ---------------------------------------------------------------- the list

def list_url(year: int, page: int = 1) -> str:
    u = f"{SEARCH_URL}?DateFrom={year}-01-01&DateTo={year}-12-31&Concern={CONCERN}"
    return u + (f"&p={page}" if page > 1 else "")


TOTAL = re.compile(r"\bTotal:\s*([\d,]+)")
SHOWING = re.compile(r"\bShowing:\s*([\d,]+)\s*[–—-]\s*([\d,]+)")
# the page's own words for a search that finds nothing (a year with no closed complaint yet, 2027 on 2026-12-23)
NO_RESULTS = re.compile(r'<p\b[^>]*>\s*No matching results found\.\s*</p>')


def _num(s: str) -> int:
    return int(s.replace(",", ""))


def _cell(row: str, label: str) -> str | None:
    """A row's cell by its data-label, the label as the page writes it ("Source & Location", its ampersand raw or as
    an entity)."""
    alt = "|".join(re.escape(x) for x in dict.fromkeys((label, html.escape(label, quote=False))))
    m = re.search(rf'<t[dh]\b[^>]*data-label="(?:{alt})"[^>]*>(.*?)</t[dh]>', row, re.S)
    return m.group(1) if m else None


def parse_list(page: str) -> dict:
    """{total, first, last, rows} of one list page; ReadError when its Total, its results table or a row's ID or date
    cannot be read. A page that says it found nothing is {total: 0, rows: []}."""
    page = page or ""
    m = TOTAL.search(page)
    if not m:
        if NO_RESULTS.search(page) and 'id="SearchResults"' in page:
            return {"total": 0, "first": None, "last": None, "rows": []}
        raise ReadError("the list page gives no total")
    total = _num(m.group(1))
    show = SHOWING.search(page)
    t = re.search(r'<table\b[^>]*aria-label="Complaint search results"[^>]*>(.*?)</table>', page, re.S)
    if not t:
        if total == 0:
            return {"total": 0, "first": None, "last": None, "rows": []}
        raise ReadError("the list page has no results table")
    head = re.search(r"<thead>(.*?)</thead>", t.group(1), re.S)
    names = [flat(x) for x in re.findall(r"<th\b[^>]*>(.*?)</th>", head.group(1) if head else "", re.S)]
    names = [re.sub(r"\s*[▲▼]$", "", n or "") for n in names]
    if names != LIST_HEAD:
        raise ReadError("the list's columns changed: not read")
    body = re.search(r"<tbody>(.*?)</tbody>", t.group(1), re.S)
    if not body:
        raise ReadError("the list's results table has no body")
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body.group(1), re.S):
        idc = _cell(tr, "Complaint ID")
        cid = re.search(r'href="/Complaint/(\d+)"', idc or "")
        received = short_date(flat(_cell(tr, "Date Received")))
        if not cid or not received:
            raise ReadError("a list row has no complaint ID or date received")
        src = _cell(tr, "Source & Location") or ""
        name = flat(re.split(r"<ul\b", src, maxsplit=1)[0])
        items = [flat(x) for x in re.findall(r"<li\b[^>]*>(.*?)</li>", src, re.S)]
        staff_cell = _cell(tr, "Staff/Office Assigned") or ""
        parts = re.split(r"<br\b[^>]*>\s*(?:<span\b[^>]*>.*?</span>)?", staff_cell, maxsplit=1, flags=re.S)
        conc = _cell(tr, "Area(s) of Concern") or ""
        concerns = [flat(x) for x in re.findall(r"<li\b[^>]*>(.*?)</li>", conc, re.S)] or [flat(conc)]
        if CONCERN_NAME not in [x for x in concerns if x]:
            raise ReadError("a list row names another concern: not the complaints asked for")
        rows.append({"id": cid.group(1), "received": received, "status": flat(_cell(tr, "Status")),
                     "source": name, "items": [x for x in items if x], "staff": flat(parts[0]),
                     "office": flat(parts[1]) if len(parts) > 1 else None,
                     "concerns": [x for x in concerns if x]})
    return {"total": total, "first": _num(show.group(1)) if show else None,
            "last": _num(show.group(2)) if show else None, "rows": rows}


class RunLimit(Exception):
    """The run reached its time limit (RUN_WALL_S) before a request: what is left is read at the next run."""


def read_year(year: int, get_page, out_of_time=lambda: False) -> dict:
    """{total, rows} of a year's list, every page read (get_page(url) -> text); ReadError when the rows read are not
    the Total, repeat an ID or a page's range disagrees with its rows; RunLimit when out_of_time() says so before a
    further page (nothing of the year is folded)."""
    first = parse_list(get_page(list_url(year)))
    total, rows = first["total"], list(first["rows"])
    pages = max(1, math.ceil(total / PAGE_SIZE))
    for p in range(2, pages + 1):
        if out_of_time():
            raise RunLimit()
        nxt = parse_list(get_page(list_url(year, p)))
        if nxt["total"] != total:
            raise ReadError(f"the list of {year} changed its total while it was read")
        if nxt["first"] is not None and nxt["first"] != len(rows) + 1:
            raise ReadError(f"page {p} of the list of {year} does not follow the page before")
        rows += nxt["rows"]
    ids = [r["id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise ReadError(f"the list of {year} repeats a complaint ID")
    if len(rows) != total:
        raise ReadError(f"the list of {year} shows {len(rows)} rows where its total is {total}")
    for r in rows:
        if not r["received"].startswith(f"{year}-"):
            raise ReadError(f"the list of {year} holds a complaint received in another year")
    return {"total": total, "rows": rows}


# ---------------------------------------------------------------- the complaint page

def _dl(page: str) -> dict:
    out = {}
    for dt, dd in re.findall(r"<dt\b[^>]*>((?:(?!</?dt\b).)*?)</dt>\s*<dd\b[^>]*>(.*?)</dd>", page, re.S):
        k = flat(dt)
        if k and k not in out:
            out[k] = dd
    return out


# the fields every public copy shows (the 41 of 2023 to 2026 on 2026-12-23); a closed complaint's page also shows
# Complaint Closed, its Actions and its Attachments (an open one's page shows neither section)
NEEDED_TERMS = ("Complaint Received", "Assigned Office", "Primary Concern", "Secondary Concern", "Location of Complaint",
                "City of Complaint", "County of Complaint", "Source Name", "Facility ID Number", "Contact Name",
                "Source Address")
# a field for the complainant: the public copy shows none, so a page that has one is not saved
COMPLAINANT_FIELD = re.compile(r"\b(?:complainant|caller|reporter|reported\s+by)\b", re.I)


def parse_complaint(page: str) -> dict:
    """The fields of a complaint's public page; ReadError when its heading, its received time, a needed field, the
    Nature of Complaint or an Actions entry cannot be read."""
    page = page or ""
    h1 = re.search(r"<h1\b[^>]*>\s*Complaint ID\s+(\d+)\b(.*?)</h1>", page, re.S)
    if not h1 or "Public Copy" not in (flat(h1.group(2)) or ""):
        raise ReadError("the page is not a complaint's public copy")
    status = re.search(r"<h2\b[^>]*>\s*Status:\s*(.*?)</h2>", page, re.S)
    if any(COMPLAINANT_FIELD.search(flat(k) or "") for k in re.findall(r"<dt\b[^>]*>(.*?)</dt>", page, re.S)):
        raise ReadError("the complaint page shows a field for the complainant: not saved")
    dl = _dl(page)
    lacks = [k for k in NEEDED_TERMS if k not in dl]
    if not status or lacks:
        raise ReadError("the complaint page lacks a field it shows: a changed page, not read")
    if "</main>" not in page:
        raise ReadError("the complaint page ends before its last section: not read")
    if CONCERN_NAME not in (flat(dl["Primary Concern"]), flat(dl["Secondary Concern"])):
        raise ReadError("the complaint page names another concern: not the complaints asked for")
    closed_page = bool(CLOSED.match(flat(status.group(1)) or ""))
    if closed_page and not all(re.search(rf"<h2\b[^>]*>\s*{h}\s*</h2>", page) for h in ("Actions", "Attachments")):
        raise ReadError("a closed complaint's page lacks its Actions or its Attachments: not read")
    if closed_page and "Complaint Closed" not in dl:
        raise ReadError("a closed complaint's page gives no closing time: not read")
    received, precision = long_time(flat(dl["Complaint Received"]))
    if not received:
        raise ReadError("the complaint page's received time cannot be read")
    nature = re.search(r"<h2\b[^>]*>\s*Nature of Complaint\s*</h2>\s*<p\b[^>]*>(.*?)</p>", page, re.S)
    if not nature:
        raise ReadError("the complaint page has no Nature of Complaint")
    actions = []
    sec = re.search(r"<h2\b[^>]*>\s*Actions\s*</h2>(.*?)(?=<h2\b|</main>|$)", page, re.S)
    if sec:
        # every element whose class holds the token "card" is one entry ("card-header" and "card-body" are its parts)
        cards = re.split(r'<div\b[^>]*\bclass="(?:[^"]*\s)?card(?:\s[^"]*)?"[^>]*>', sec.group(1))[1:]
        for c in cards:
            m = re.search(r'<h3\b[^>]*card-title[^>]*>(.*?)</h3>\s*<h4\b[^>]*card-subtitle[^>]*>(.*?)</h4>.*?'
                          r'<div class="text-break text-pre-line">(.*?)</div>', c, re.S)
            if not m:
                raise ReadError("an Actions entry cannot be read")
            if not text_of(m.group(3)):
                raise ReadError("an Actions entry has no text")
            sub = flat(m.group(2)) or ""
            by = re.match(r"(\S+)(?:\s+by\s+(.+))?$", sub)
            actions.append({"type": flat(m.group(1)), "date": short_date(by.group(1)) if by else None,
                            "date_as_written": by.group(1) if by else None,
                            "by": by.group(2) if by and by.group(2) else None,
                            "text": text_of(m.group(3))})
    attach = []
    at = re.search(r"<h2\b[^>]*>\s*Attachments\s*</h2>(.*?)(?=<h2\b|</main>|$)", page, re.S)
    if at:
        for tr in re.findall(r"<tbody>(.*?)</tbody>", at.group(1), re.S):
            for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", tr, re.S):
                cells = [flat(x) for x in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
                if cells and cells[0]:
                    attach.append(cells[0])
    closed, _ = long_time(flat(dl.get("Complaint Closed")))
    return {
        "complaint_id": h1.group(1), "status": flat(status.group(1)),
        "received": received, "received_precision": precision,
        "received_as_written": flat(dl["Complaint Received"]),
        "closed": closed, "closed_as_written": flat(dl.get("Complaint Closed")),
        "assigned_office": flat(dl.get("Assigned Office")), "review_comments": text_of(dl.get("Review Comments")),
        "nature": text_of(nature.group(1)),
        "primary_concern": flat(dl.get("Primary Concern")), "secondary_concern": flat(dl.get("Secondary Concern")),
        "location": text_of(dl.get("Location of Complaint")), "city": flat(dl.get("City of Complaint")),
        "county": flat(dl.get("County of Complaint")), "source_name": flat(dl.get("Source Name")),
        "facility_id": flat(dl.get("Facility ID Number")), "contact_name": flat(dl.get("Contact Name")),
        "source_address": text_of(dl.get("Source Address"), blank_lines=False), "actions": actions, "attachments": attach,
    }


def check_against(fields: dict, prev: dict | None) -> None:
    """ReadError when a re-read gives fewer Actions entries or fewer attachments than the saved read (the saved read
    stays)."""
    if not prev:
        return
    for k in ("actions", "attachments"):
        if len(fields.get(k) or []) < len(prev.get(k) or []):
            raise ReadError(f"the complaint page shows fewer {k} than the saved read: the saved read stays")


KEPT_TEXTS = ("status", "received", "received_as_written", "closed", "closed_as_written", "assigned_office",
              "review_comments", "nature", "primary_concern", "secondary_concern", "location", "city", "county",
              "source_name", "facility_id", "contact_name", "source_address")


def keep_saved(fields: dict, prev: dict | None) -> None:
    """A field a re-read gives empty that the saved read had keeps the saved value, listed in fields.kept_fields: a
    value is replaced only by another value."""
    if not prev:
        return
    kept = [k for k in KEPT_TEXTS if prev.get(k) not in (None, "") and fields.get(k) in (None, "")]
    for k in kept:
        fields[k] = prev[k]
    if kept:
        fields["kept_fields"] = kept


# ---------------------------------------------------------------- the record's rules

def action_texts(fields: dict) -> list[str]:
    return [a["text"] for a in fields.get("actions") or [] if a.get("text")]


# An Actions clause that relays another person's account: EPD staff writing what the complainant, a neighbour or
# another agency told them ("Contacted complainant; they indicated that the neighboring property is dumping pig waste
# ... and allowing it to run into a nearby creek", 2024). The shared rules read it as an entry; it is the teller's
# account, so a yes whose every quoted clause is relayed is "not stated" (its words kept in raw._water_words, its
# water kept as one maybe reached). Counter-example: "We found evidence of manure flowing into the pond" is EPD's own
# finding. Only a yes is changed: a relayed clause never makes or keeps a no.
# A clause relays when it holds a verb of speech or a word that attributes the account (RELAYED); a noun that only
# names the case ("We investigated the complaint and observed manure entering Example Creek", "the allegation", "the
# trip report") relays nothing. A yes keeps only the waters and words of EPD's own clauses: the shared rules are run
# again on the Actions texts with the relayed clauses taken out, and that answer's yes, its words and its waters stand
# ("The complainant reported manure entering Mud Creek. We observed manure entering Bear Creek.": yes, Bear Creek
# only); when that run gives no yes, the record is "not stated" with every water kept as one maybe reached.
RELAYED = re.compile(r"\b(?:reportedly|allegedly|supposedly|purportedly|said|says|stated|states|stating|told|tells|"
                     r"claim(?:s|ed|ing)|alleg(?:es|ed|ing)|according\s+to|indicat(?:es|ed|ing)|reported|reporting|"
                     r"(?<!trip\s)(?<!site\s)(?<!inspection\s)(?<!investigation\s)reports(?!\s*[.,;:]|$)|"
                     r"explain(?:s|ed|ing)|"
                     r"mention(?:s|ed)|contend(?:s|ed)|assert(?:s|ed)|believes?|believed|if|unless|in\s+case|"
                     # the complaint's content described ("the second part of the complaint which dealt with drains
                     # from the chicken houses entering waters of the state", 2011)
                     r"(?:complaint|allegation|concern)s?\s+(?:which|that)\s+(?:dealt|deals|concerned|concerns|"
                     r"was\s+about|is\s+about|involved|involves|alleged|claimed))\b", re.I)
# EPD staff going somewhere ("1:31 PM: I went to the stream at the crossing on Poplar Creek Road", 2023): the shared
# rules read "went to the stream" as an entry; a part whose subject is EPD's staff with a verb of going is the
# inspector's movement, never the waste's, and is set aside as a relayed part is
STAFF_WENT = re.compile(r"^\W*(?:[\d:]+\s*(?:[AP]\.?M\.?)?\s*[-:]?\s*)?(?:(?:and|then|later|also)\s+)*"
                        r"(?:I|we|EPD|staff|the\s+(?:inspector|investigator))\s+(?:then\s+|also\s+|later\s+)?"
                        r"(?:went|go|goes|drove|drive|walked|walk|travel+ed|proceeded|returned|headed|visited|arrived|"
                        r"followed|met)\b", re.I)


def clauses_of(words: str | None) -> list[str]:
    return [c for c in re.split(r"(?<=[.;])\s+|\.\s+", words or "") if c.strip()]


def relayed(words: str | None) -> bool:
    """Whether every clause of a yes's quoted words relays another person's account (RELAYED)."""
    cl = clauses_of(words)
    return bool(cl) and all(RELAYED.search(c) for c in cl)


# a part that opens with EPD's own subject or the time of its own visit begins EPD's account again ("The caller stated
# that manure entered Mud Creek and we observed manure entering Bear Creek"); any other part after a relayed one in the
# same sentence is still the teller's ("The caller stated that manure entered Mud Creek and runoff entered Bear Creek")
OWN_SUBJECT = re.compile(r"^\W*(?:(?:and|but|then|so)\s+)*(?:(?:then|later|also|upon\s+\w+|during\s+(?:the|my|our)\s+"
                         r"[\w-]+(?:\s+[\w-]+)?|at\s+the\s+(?:time|site)(?:\s+of\s+(?:the\s+)?[\w-]+)?),?\s+)?"
                         r"(?:we|i|epd|staff|the\s+(?:inspector|investigator|division|department))\b", re.I)


# a part that tells where the inspector went is set aside only when it names no waste ("We visited the farm where
# manure was entering Example Creek" is EPD's own finding)
WASTE_NAMED = re.compile(r"\b(?:manure|litter|slurry|effluent|lagoon|feces|fecal|waste\w*|sludge|runoff|run-off|"
                         r"discharg\w*|spill\w*)\b", re.I)


def relayed_parts(text: str) -> list[tuple[str, bool]]:
    """[(part, relayed)] of a text by the shared sentence and part cutters: a part is relayed when it holds RELAYED, or
    follows a relayed part of its sentence without opening on EPD's own subject (OWN_SUBJECT)."""
    out = []
    for c in S.clauses(text):
        carried = False
        for x in S.parts(c):
            if not x.strip():
                continue
            if RELAYED.search(x):
                carried = True
            elif carried and OWN_SUBJECT.search(x):
                carried = False
            went = bool(STAFF_WENT.search(x)) and not WASTE_NAMED.search(x)
            out.append((x, carried or went))
    return out


def own_texts(texts: list[str]) -> list[str]:
    """The Actions texts with every relayed part (RELAYED) taken out, by the shared sentence and part cutters
    (S.clauses, S.parts: "The complainant reported manure entering Mud Creek and we observed manure entering Bear
    Creek" keeps "we observed manure entering Bear Creek"); each kept part is read as a sentence of its own."""
    out = []
    for t in texts:
        kept = [x for x, r in relayed_parts(t) if not r]
        if kept:
            out.append(" ".join(c if re.search(r"[.;?!]$", c) else c + "." for c in kept))
    return out


def title_case(text: str | None) -> bool:
    """Whether a text is typed with (nearly) every word capitalised: 5 words of letters or more, at least 85 per cent
    of them beginning with a capital and fewer than 80 per cent of the letters in capitals (a text in capitals is the
    shared rules' own case, read through their reading copy)."""
    words = re.findall(r"\b[A-Za-z][A-Za-z'’]*\b", str(text or ""))
    if len(words) < 5 or S.caps_text(text):
        return False
    return sum(w[0].isupper() for w in words) >= 0.85 * len(words)


def water_answer(fields: dict) -> dict:
    """{answer, words, waterbody_text, hedged_words, drain_words}: the shared clause rules on EPD's Actions texts only;
    a yes that only relays another person's account is "not stated" (RELAYED)."""
    texts = action_texts(fields)
    if not texts:
        return {"answer": "not stated", "words": None, "waterbody_text": None, "drain_words": None}
    if any(title_case(t) for t in texts):
        # an older entry typed with every word capitalised ("Dobbins Af Base Is Discharging Into This Creek", 2008):
        # the shared rules read "This Creek" as a water's name, so the rules are not applied to the record's entries
        return {"answer": "not stated", "words": None, "waterbody_text": None, "drain_words": None,
                "hedged_words": None, "title_case": True}
    w = S.water_reached([], texts)
    if any(r for t in texts for _, r in relayed_parts(t)):
        own = S.water_reached([], own_texts(texts))
        if own["answer"] == "yes":
            w = own
        elif w["answer"] == "yes":
            names = [n for x in (w, own) for n in (x.get("waterbody_text") or "").split("; ") if n]
            said = [x for x in (w.get("words"), own.get("hedged_words")) if x]
            w = {"answer": "not stated", "words": None, "waterbody_text": "; ".join(dict.fromkeys(names)) or None,
                 "hedged_words": ". ".join(dict.fromkeys(said)) or None, "relayed": True}
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), sentences) if w["answer"] != "no" else None
    return {**w, "drain_words": drain}


def entry_of(fields: dict, words: str | None) -> dict | None:
    """The first Actions entry whose text holds the first quoted clause of words."""
    first = (words or "").split(". ")[0].strip()
    for a in fields.get("actions") or []:
        if first and first in (a.get("text") or ""):
            return a
    return None


def _entry_label(a: dict | None) -> str:
    if not a:
        return "EPD's Actions entries"
    return f"EPD's Actions entry ({a.get('type') or 'untitled'}, {a.get('date_as_written') or 'undated'})"


def make_record(cid: str, saved: dict, at: str) -> dict | None:
    f = saved.get("fields")
    if not f:
        return None
    row = saved.get("row") or {}
    w = water_answer(f)
    kind = "agency_record" if w["answer"] == "yes" else "complaint"
    entry = entry_of(f, w.get("words")) if w.get("words") else None
    texts = action_texts(f)
    animal, animal_basis = S.animal_of(None, None, f.get("source_name"), [""] + texts)
    if animal_basis:
        animal_basis = (animal_basis.replace("a staff note", "EPD's Actions entries", 1)
                        .replace("the site's name", "the source the complaint names", 1))
    farm = {"record_kind": kind, "animal": animal, "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if f.get("source_name"):
        farm["facility_as_written"] = f["source_name"]
    if f.get("status"):
        farm["case_status_as_written"] = f["status"]
    raw = {"complaint_id": cid, "state": "GA", "county": f.get("county"), "city": f.get("city"),
           "location": f.get("location"), "source_name": f.get("source_name"), "facility_id": f.get("facility_id"),
           "source_contact": {"name": f.get("contact_name"), "address": f.get("source_address")},
           "complainant_allegation": f.get("nature"),
           "complainant_allegation_basis": "the Nature of Complaint: the complainant's allegation as EPD entered it",
           "concerns": [x for x in (f.get("primary_concern"), f.get("secondary_concern")) if x],
           "assigned_office": f.get("assigned_office"), "staff": row.get("staff"),
           "actions": f.get("actions") or [], "attachments": f.get("attachments") or [],
           "case": {"status": f.get("status"), "closed": f.get("closed"),
                    "closed_as_written": f.get("closed_as_written"), "review_comments": f.get("review_comments")},
           "record_kind_basis": (f'{_entry_label(entry)}, by the shared clause rules: "{w["words"]}"'
                                 if kind == "agency_record" else
                                 "a complaint from a third party, as EPD's system files it"),
           "water_basis": "EPD's Actions entries, by the shared clause rules; the allegation is not read",
           "received_as_written": f.get("received_as_written"),
           "start_note": "the system gives no time of a release",
           "time_zone": TZ_NAME, "time_note": TIME_NOTE, "limits": LIMITS,
           "scope": {"quote": SCOPE_QUOTE, "url": SCOPE_URL},
           "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("listed_at") or "")[:10] or None,
           "_read_at": saved.get("read_at") or at}
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'{_entry_label(entry)} says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if w.get("title_case"):
        raw["water_note"] = ("EPD's Actions entries are typed with every word capitalised, a form the clause rules do "
                             "not read: not stated")
    if w.get("relayed"):
        raw["water_relayed"] = ("EPD's Actions entries say the waste reached a water only where they relay another "
                                "person's account or tell where the inspector went: not stated")
    if f.get("kept_fields"):
        raw["kept_from_an_earlier_read"] = f["kept_fields"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=cid, event_type="farm_release", status="unknown",
                 waterbody_text=w.get("waterbody_text") if w["answer"] != "no" else None,
                 lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                 time_precision=f.get("received_precision"), reported_at=f.get("received"),
                 published_at=None, source_updated_at=None, fetched_at=saved.get("read_at") or at,
                 material=None, volume_gal=None, volume_text=None, estimate_flag="unknown",
                 authority=AUTHORITY, advice_text=None, source_url=DETAIL_URL.format(cid=cid), raw=raw,
                 parse_error=None, farm=farm)


def records(state: dict, at: str) -> list[dict]:
    out = []
    for cid, saved in (state.get("complaints") or {}).items():
        r = make_record(cid, saved, at)
        if r is not None:
            out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out


# ---------------------------------------------------------------- the state

def georgia_year(at: str) -> int:
    return datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(TZ).year


def years_to_read(state: dict, at: str) -> list[int]:
    """The current year and the year before on Georgia's clock, and every year from FIRST_YEAR not yet read whole;
    newest first."""
    now = georgia_year(at)
    done = {int(y) for y, v in (state.get("years") or {}).items() if v.get("read_at")}
    want = {now, now - 1} | {y for y in range(FIRST_YEAR, now + 1) if y not in done}
    return sorted(want, reverse=True)


def fold_year(state: dict, year: int, read: dict, at: str) -> int:
    """Merge a whole year's list into state; ReadError, before anything is folded, for a short answer. Returns the new
    complaints."""
    saved = state.setdefault("complaints", {})
    ys = state.setdefault("years", {}).setdefault(str(year), {})
    listed = [k for k, c in saved.items() if c.get("year") == year and not c.get("gone_at")]
    last = ys.get("total") or 0
    n = len(read["rows"])
    if n < SHORT_SHARE * last:
        raise ReadError(f"the list of {year} shows {n} complaints where the last read showed {last}: a short answer, "
                        "the saved complaints stay")
    if n < SHORT_SHARE * len(listed):
        raise ReadError(f"the list of {year} shows {n} complaints where {len(listed)} are saved: a short answer, the "
                        "saved complaints stay")
    added, seen = 0, set()
    for row in read["rows"]:
        seen.add(row["id"])
        c = saved.get(row["id"])
        if c is None:
            saved[row["id"]] = {"row": row, "year": year, "first_seen_at": at, "listed_at": at}
            added += 1
            continue
        old = c.get("row") or {}
        if c.get("read_at") and any(old.get(k) != row.get(k) for k in ROW_KEYS):
            c["changed"] = True
        c.update(row=row, year=year, listed_at=at)
        c.pop("gone_at", None)
    for cid, c in saved.items():
        if c.get("year") == year and cid not in seen and not c.get("gone_at"):
            c["gone_at"] = at
    ys.pop("last_failure", None)
    ys.update(read_at=at, total=read["total"])
    return added


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    t = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return (t(b) - t(a)).total_seconds() / 3600


def to_read(state: dict, at: str) -> list[str]:
    """[complaint ID] in the order they are read: failed reads due again, never-read complaints (newest first), changed ones,
    then open ones due a re-read. A closed complaint read before with an unchanged row is never read again."""
    first, again = [], []
    for cid, c in (state.get("complaints") or {}).items():
        if c.get("gone_at"):
            continue
        fails = int(c.get("failures") or 0)
        if fails >= MAX_READ_FAILURES and _hours_since(c.get("failed_at"), at) < SLOW_RETRY_H:
            continue
        received = (c.get("row") or {}).get("received") or ""
        if not c.get("read_at"):
            first.append((received, cid))
        elif c.get("changed") or fails:
            again.append((received, cid))
        elif not CLOSED.match((c.get("row") or {}).get("status") or "") and \
                _hours_since(c.get("read_at"), at) >= REREAD_H:
            again.append((received, cid))
    first.sort(reverse=True)
    again.sort(reverse=True)
    return [cid for _, cid in first + again]


# ---------------------------------------------------------------- the network

def _take(counter) -> None:
    if not counter.take():
        raise ReadError("the run's request budget is spent")


def get_page(url: str, counter, get=None) -> str:
    """One GET by the shared transport, counted; a redirect, an answer over MAX_BYTES or one that is not text is a
    failed read."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=TIMEOUT,
                 stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise ReadError("the host answered with a redirect")
        r.raise_for_status()
        stated = 0
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > MAX_BYTES:
            raise ReadError(f"the answer states more than {MAX_BYTES} bytes: not read")
        body, n = [], 0
        for piece in r.iter_content(1 << 16):
            n += len(piece)
            if n > MAX_BYTES:
                raise ReadError(f"the answer passed {MAX_BYTES} bytes: not read")
            body.append(piece)
        try:
            return b"".join(body).decode("utf-8")
        except UnicodeDecodeError as e:
            raise ReadError("the answer is not text") from e
    finally:
        r.close()


# ---------------------------------------------------------------- the run

def _files(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("=")
            out[k] = Path(v).read_text(encoding="utf-8")
    return out


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    list_files, page_files = _files(argv, "--list-file"), _files(argv, "--page-file")
    offline = bool(list_files or page_files)
    state = read_json(state_path, {}) or {}
    from ingest.echo_pacing import Requests
    counter, errors, t0 = Requests(None), [], time.monotonic()
    queued: list[str] = []

    def fetch(url: str) -> str:
        if offline:
            m = re.search(r"DateFrom=(\d{4})-.*?(?:&p=(\d+))?$", url)
            key = f"{m.group(1)}:{m.group(2)}" if m and m.group(2) else (m.group(1) if m else url)
            if key not in list_files:
                raise ReadError("no saved list page for this request")
            return list_files[key]
        return get_page(url, counter, get)

    years = sorted({int(k.split(":")[0]) for k in list_files}, reverse=True) if offline else years_to_read(state, at)
    added, listed = 0, {}
    in_a_row: list[str] = []          # the reads in a row that failed at the transport, in its own words
    stopped: str | None = None

    def no_answer(e: Exception) -> None:
        """Count a read that failed at the transport (a connection failure, a timeout, a bot check or an error status:
        all OSError); a page that was answered but cannot be folded (ReadError) clears the count. STOP_AFTER of them
        in a row stop the run's reading."""
        nonlocal stopped
        if not isinstance(e, OSError):
            in_a_row.clear()
            return
        in_a_row.append(error_text(e))
        if len(in_a_row) >= STOP_AFTER and stopped is None:
            stopped = in_a_row[-1]

    for y in years:
        if stopped or (not offline and time.monotonic() - t0 > RUN_WALL_S):
            queued.append(f"list {y}")
            continue
        try:
            read = read_year(y, fetch, lambda: not offline and time.monotonic() - t0 > RUN_WALL_S)
            in_a_row.clear()
            added += fold_year(state, y, read, at)
            listed[str(y)] = read["total"]
        except RunLimit:
            queued.append(f"list {y}")
        except (requests.RequestException, ValueError, OSError) as e:
            no_answer(e)
            errors.append(f"list {y}: {error_text(e)}")
            state.setdefault("years", {}).setdefault(str(y), {})["last_failure"] = {"at": at, "reason": error_text(e)}
    todo = [c for c in page_files if c in (state.get("complaints") or {})] if offline else to_read(state, at)
    read_n, saved_pages, failed = 0, [], 0
    for cid in todo:
        if stopped or (not offline and time.monotonic() - t0 > RUN_WALL_S):
            queued += [f"complaint {x}" for x in todo[todo.index(cid):]]
            break
        c = state["complaints"][cid]
        try:
            page = page_files[cid] if offline else get_page(DETAIL_URL.format(cid=cid), counter, get)
            in_a_row.clear()
            fields = parse_complaint(page)
            if fields["complaint_id"] != cid:
                raise ReadError("the page is another complaint's")
            check_against(fields, c.get("fields"))
            keep_saved(fields, c.get("fields"))
            c.update(fields=fields, read_at=at)
            for k in ("changed", "failures", "failed_at"):
                c.pop(k, None)
            saved_pages.append(fields)
            read_n += 1
            if not offline:
                write_json(state_path, state)         # a run stopped from outside keeps every page it read
        except (requests.RequestException, ValueError, OSError) as e:
            no_answer(e)
            c["failures"] = int(c.get("failures") or 0) + 1
            c["failed_at"] = at
            failed += 1
            errors.append(f"complaint {cid}: {error_text(e)}")
    if stopped:       # first, so meta.errors and the feed's error (the first few errors) always carry it
        errors.insert(0, f"stopped after {STOP_AFTER} reads in a row failed ({stopped}); {len(queued)} reads left "
                         "for the next run")
    for cid, c in sorted((state.get("complaints") or {}).items()):
        if c.get("failures") and not any(e.startswith(f"complaint {cid}:") for e in errors):
            errors.append(f"complaint {cid}: an earlier read failed and it has not been read again yet")
    for y, v in sorted((state.get("years") or {}).items()):
        if v.get("last_failure") and not any(e.startswith(f"list {y}:") for e in errors):
            errors.append(f"list {y}: an earlier read failed and it has not been read whole yet")
    if saved_pages and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "complaints": saved_pages}, indent=1))
    write_json(state_path, state)
    recs = records(state, at)
    comps = state.get("complaints") or {}
    kinds = [r["farm"]["record_kind"] for r in recs]
    meta = {"registry_ids": [SOURCE_ID], "url": SEARCH_URL, "concern": {"id": CONCERN, "name": CONCERN_NAME},
            "scope": {"quote": SCOPE_QUOTE, "url": SCOPE_URL}, "limits": LIMITS,
            "years_read": listed, "new_complaints": added, "complaints_saved": len(comps),
            "complaints_unread": sorted(k for k, c in comps.items() if not c.get("read_at")),
            "pages_read": read_n, "pages_failed": failed, "requests": counter.made, "run_limit_s": RUN_WALL_S,
            "queued_for_next_run": len(queued),
            "records": len(recs), "agency_records": kinds.count("agency_record"),
            "complaints": kinds.count("complaint"),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "Complaint Received on Georgia's clock (America/New_York)",
            "errors": errors[:20],
            "cadence": ("each run: the list of the current year and the year before (one request each), and the page "
                        "of each new or changed complaint")}
    if not recs and not comps:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no list read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {len(listed)} of {len(years)} years listed, {added} new; {read_n} pages read, {failed} "
          f"failed; {len(recs)} records ({kinds.count('agency_record')} agency records); {counter.made} requests"
          + (f"; stopped after {STOP_AFTER} reads in a row failed: {stopped}" if stopped else ""))
    return 0 if comps else 1


if __name__ == "__main__":
    sys.exit(main())
