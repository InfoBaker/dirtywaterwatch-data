"""Complaints in the Arkansas Division of Environmental Quality's older complaint search (received to Oct. 22, 2024)
that allege livestock waste at a water, with the division's investigation text -> data/build/events/
ar-deq-complaints-livestock-legacy.json.

Source (registry ar-deq-complaints-livestock-legacy; public, no sign-in, no key)
  DEQ's "Search DEQ Complaints and Inspections Data" form, https://adeq.state.ar.us/complaints/searches/deq.aspx, the
  search of the division's system before SEEK (complaints from Oct. 23, 2024 are in SEEK, read by
  ingest/ar_deq_complaints_livestock.py). The form is posted as the page posts it: T_ComplaintDesc (the page's
  "Miscellaneous Search": a word of the complaint's text), R_SearchType C (complaints), D_MediaCode % (every medium),
  T_DateStart and T_DateEnd (MM/DD/YYYY), PageNo 1, RecordsPerPage 500 and Search. The answer is an HTML page that
  echoes the form's values, states "Recs Found: N" and lists each complaint in two table rows: the AFIN, the complaint
  number (six digits, stable) with its "(C)" and its attached files, the permit, the name and address as written
  (the facility, or "UNKNOWN (<COUNTY> COUNTY)", the street and city lines and "County: <county>"), the day received
  and the media code; then one text holding "COMPLAINT LOCATION:", "COMPLAINT DESCRIPTION:" (the complainant's
  account, as the division recorded it) and "COMPLAINT INVESTIGATION:" (the division's own dated text), often ending
  "[Last modified by ... on ...]". A page with no complaint says "Currently no records found." The detail page,
  p_complaints.aspx?CompInspNbr=<number>, adds the division's coded fields (Latitude, Longitude, Discharge To Stream,
  Discharge To Stream Name, Valid Complaint, Final Disposition Description, the site visit dates). The downloadable
  Access database (CompInsp_web.zip, about 66 MB, 414 MB expanded) is not read.
  Measured 2026-12-23 by this reader's first run (625 requests, within WALL_S): 1,938 complaints with a farm word,
  received 2003-03-20 to 2024-10-22; 200 kept, 1 of them the division's record. After Oct. 22, 2024 the search holds
  air complaints only (176 in 2025, none in 2026), so the years read end with 2024.

Queries (state queries; one at a time, PAUSE_S apart, each answer held to MAX_BYTES while it is received)
  One query per farm word (WORDS: the stems of the SEEK reader's farm words, so the search's word match finds every
  form) and year (FIRST_YEAR 2000 to LAST_DAY 2024-10-22, the older system's last complaint). A run with queries
  never read reads them newest year first until all are read or WALL_S (25 minutes) have passed; the rest wait for
  the next run (the first one or two runs read the whole history: 17 words x 25 years, 425 queries). Once every query
  is read, each run re-reads the queries of one year in turn (the one read longest ago: investigation text is still
  added to old complaints), and nothing else. A query whose page says it found more than one page holds (PAGE, 500) is
  split into the two halves of its window and each half asked (DEQ's order is not unique, so a second page could
  repeat or skip rows); a window of one day with more than a page fails.
  The detail page of each complaint the rule keeps is read once, and again when its row changes, within WALL_S.

Failed reads (nothing of the query is folded; the saved complaints stay; meta.errors, the feed's health false)
  A query fails when the request fails, is refused (the division's answer is never asked again by another route) or
  answers a redirect; when the answer passes MAX_BYTES; when the page does not echo the word and the dates asked; when
  it has neither the count and the results table nor "Currently no records found."; when the rows read differ from
  "Recs Found"; when a complaint has no number or no day; or when a re-read finds fewer than SHORT_SHARE (nine
  tenths) of the complaints the query found before. A failed query is asked again at the next run. A complaint that a
  good re-read of every query that found it no longer holds keeps its record: raw.no_longer_listed_since. A detail page
  that does not name the complaint is a failed detail read: the saved detail stays.

Selection (fixed rules, never a model)
  1. The media code is one of WATER_CODES: W (Water), WN (Water-NPDES), WS (Water-SPB, the state permits branch,
     which permits liquid animal waste systems), WU (Water-UIC) and AG (Ag exempt compl, the agricultural complaints
     the division takes under its water program's exemption); the page's list of codes is in MEDIA_CODES. The other
     codes (air, asbestos, hazardous waste, mining, storage tanks, solid waste, tires) are left out and counted.
  2. The complainant's description (the text after "COMPLAINT DESCRIPTION:") passes the SEEK reader's rule:
     ar_deq_complaints_livestock.description_reason, imported (livestock waste at or moving toward a water; left out
     and counted: odour or dust alone, construction of animal houses, dead animals alone, food processing residuals,
     litter as rubbish, livestock waste at no water, no livestock waste named, no farm word).

Records (one per complaint number across the words; event id ar-deq-complaints-livestock-legacy:<number>;
event_type farm_release, status "unknown", no start, no end)
  - record_kind "complaint", except where the division's own investigation text says waste reached a water: the
    shared clause rules (ingest/ia_dnr_focomp_spills.py water_reached), reading the investigation text only, never the
    description, give "yes"; then "agency_record", with farm.water_reached_words quoting the division's sentence. The
    rules read the investigation with its retelling parts taken out first (the shared relay rule, relayed_parts): a
    part that gives the complainant's account ("the complainant stated", "caller reports", "they indicated",
    "according to the complainant", "alleged") is not the division's finding. The division's coded Discharge To
    Stream "Y" is a yes beside its own words that staff saw, found or photographed a discharge (the shared
    staff_finding) where the text has no plain words that no release was found (the comment at STREAM_FLAG says why
    the flag alone is not). A "no" comes only from the shared rules' own affirmative
    denials, quoted in raw._no_water_reason ("No evidence found" names no water and is "not stated"). Everything else
    is "not stated". A yes stands only where a sentence it quotes names livestock waste by the SEEK reader's waste
    words, in plain terms (no GENERAL word) and with no denial, and the text says nowhere that no release was found
    (yes_fails): the shared rules were written for spill records, and an investigation also describes drainage, a trip
    on a lake, sediment or what would happen in rain. A yes set aside is "not stated", its words in raw._water_words
    and the reason in raw.yes_set_aside.
  - The water's name only from the investigation text, by the shared rules (waterbody_text of water_reached), else
    the coded Discharge To Stream Name where it is a water's name written whole (stream_name), and only beside the
    division's own yes: a name given with "not stated" would list a complaint on a water the division only mentions.
  - reported_at the complaint's day at day precision (midnight at Arkansas's offset of that day; time_precision
    "day"); no start, no end (a site visit or a case's closing is never an end; the visit dates stay in raw).
  - farm.facility_as_written the name as the page writes it; raw.street, raw.city, raw.county as written; the AFIN,
    the permit, the media code and its name, the attached file names; raw.complainant_description (labelled the
    complainant's) and raw.investigation (labelled the division's); the detail page's fields in raw.detail; lat and
    lon the detail page's Latitude and Longitude where both are numbers in Arkansas (coord_source "source",
    raw.coord_note says what the page calls them).
  - animal by the shared rule on the words that met the selection, then the description.
  - source_url the complaint's own detail page.

Run from pipeline/: python -m ingest.ar_deq_complaints_livestock_legacy [--at ISO] [--state PATH] [--out PATH]
    [--pages DIR] [--save DIR]
  --pages reads saved answers (DIR/<word>_<year>.html and DIR/detail_<number>.html) instead of the network; --save
  writes each answer read from the network there, by the same names.
"""
from __future__ import annotations

import html as H
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, now_iso, read_json, write_events, write_json
from ingest import ar_deq_complaints_livestock as SEEK
from ingest import ia_dnr_focomp_spills as S
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "ar-deq-complaints-livestock-legacy"
SEARCH = "https://adeq.state.ar.us/complaints/searches/deq.aspx"
DETAIL = "https://adeq.state.ar.us/complaints/searches/p_complaints.aspx?CompInspNbr={n}"
STATE_PATH = BUILD_DIR / "ar-deq-complaints-livestock-legacy-state.json"
AUTHORITY = "Arkansas Division of Environmental Quality"
TZ_NAME = "America/Chicago"
TZ = ZoneInfo(TZ_NAME)
FIRST_YEAR = 2000
# the public phrase of each left-out reason (meta.left_out; selection keeps its reasons)
LEFT_OUT_WORDS = LeftOutLabels({
    **SEEK.LEFT_OUT_WORDS,
    "not a complaint": "an entry other than a complaint",
    "not a water complaint": "a complaint DEQ filed under air, solid waste or another program outside water",
})
LAST_DAY = date(2024, 10, 22)   # the older system's last complaint; SEEK holds the complaints from Oct. 23, 2024
WORDS = ("manure", "manuer", "litter", "hog", "swine", "dairy", "feedlot", "cattle", "cow", "lagoon", "chicken",
         "poultry", "broiler", "animal waste", "turkey", "pig", "livestock")
PAGE = 500
WALL_S = 25 * 60
PAUSE_S = 1.0
MAX_BYTES = 8_000_000
SHORT_SHARE = 0.9
HEADERS = {**BROWSER_HEADERS, "Referer": SEARCH}
MEDIA_CODES = {"AG": "Ag exempt compl", "A": "Air", "AS": "Air-Asbestos", "AI": "Air-Incinerator", "H": "Haz Waste",
               "HE": "Haz Waste EPAID", "HP": "Haz Waste Pmt", "M": "Mining", "MC": "Mining-Coal",
               "ME": "Mining-Explore", "MN": "Mining-Non-Coal", "MQ": "Mining-Quarry", "R": "RST", "S": "Solid Waste",
               "TS": "Tech Services", "SX": "Tire Collection", "SP": "Tire Processors", "W": "Water",
               "WN": "Water-NPDES", "WS": "Water-SPB", "WU": "Water-UIC"}
WATER_CODES = ("W", "WN", "WS", "WU", "AG")
NO_RECORDS = "Currently no records found."
RECORD_NOTE = ("A complaint in the Arkansas Division of Environmental Quality's older complaint search, as the search "
               "shows it, with the division's investigation text.")
DESCRIPTION_LABEL = "The complainant's description, as the division recorded it"
INVESTIGATION_LABEL = "The division's investigation text"
COORD_NOTE = "The complaint's detail page gives these as Latitude and Longitude."
DATE_BASIS = "the day the division received the complaint; the search gives no date of a release and no end"
# a part of the investigation text that gives the complainant's account, not the division's finding: the shared
# relay rule (ia_dnr_focomp_spills.RELAYED, SPEECH, relays, relayed_parts)
RETOLD = S.RELAYED

_TR = re.compile(r"<tr[^>]*class='addfooplus'[^>]*>(.*?)</tr>\s*<tr[^>]*>\s*<td[^>]*id=\"Description\"[^>]*>(.*?)</td>",
                 re.S | re.I)
_CELL = lambda name: re.compile(rf'<td[^>]*headers="{name}"[^>]*>(.*?)</td>', re.S | re.I)   # noqa: E731
NUMBER = re.compile(r'CompInspNbr=(\d{6})"[^>]*>\s*(\d{6})\s*</a>\s*(?:&nbsp;)?\s*\((C|I)\)', re.I)
FOUND = re.compile(r'Records Found">Recs Found</abbr>:\s*(?:&nbsp;)?\s*(\d+)', re.I)
PARTS = re.compile(r"\b(COMPLAINT LOCATION|COMPLAINT DESCRIPTION|COMPLAINT INVESTIGATION):", re.I)
LAST_MODIFIED = re.compile(r"\s*\[Last modified by [^\]]*\]\s*$", re.I)


class SearchFailed(ValueError):
    """A query or a detail page that cannot be folded (module docstring, Failed reads)."""


def _text(fragment: str) -> str:
    """A fragment's text: tags out, entities read, line breaks (<br>) kept as one space, spaces collapsed."""
    t = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    t = H.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    return re.sub(r"[ \t\r\f\v]+", " ", t).strip()


def split_text(t: str) -> dict:
    """{location, description, investigation, last_modified} of a complaint's text, each as written or None."""
    out = {"location": None, "description": None, "investigation": None, "last_modified": None}
    marks = list(PARTS.finditer(t))
    for i, m in enumerate(marks):
        part = t[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(t)].strip()
        key = m.group(1).split()[-1].lower()
        if key == "investigation":
            # every "[Last modified by ...]" line at its end (a complaint edited twice carries two)
            marks_ = []
            while (lm := LAST_MODIFIED.search(part)):
                marks_.insert(0, lm.group(0).strip(" []\n"))
                part = part[:lm.start()].rstrip()
            if marks_:
                out["last_modified"] = "; ".join(marks_)
        out[key] = part or None
    return out


def parse_rows(page: str) -> list[dict]:
    """The complaints of one result page (module docstring, Source)."""
    rows = []
    for head, body in _TR.findall(page):
        num = NUMBER.search(head)
        cells = {k: _CELL(k).search(head) for k in ("AFIN", "Permit Number", "Name and Address", "Date", "Media")}
        missing = [k for k, v in cells.items() if v is None]
        afin = _text(cells["AFIN"].group(1)) if cells["AFIN"] else None
        permit = re.search(r"PmtNbr=([^\"&]*)", cells["Permit Number"].group(1)) if cells["Permit Number"] else None
        name_html = cells["Name and Address"].group(1) if cells["Name and Address"] else ""
        county = re.search(r"County:\s*(?:&nbsp;)?\s*</b>\s*([^<]*)", name_html, re.I)
        lines = [x for x in (_text(p) for p in re.split(r"<br\s*/?>", re.split(r"<b>\s*County:", name_html,
                                                                             flags=re.I)[0], flags=re.I)) if x]
        day = re.search(r"(\d{2})/(\d{2})/(\d{4})", _text(cells["Date"].group(1))) if cells["Date"] else None
        files = re.findall(r"/downloads/WebDatabases/Complaints/[^\"']*[\"'][^>]*>([^<]+)</a>", head)
        text = _text(body)
        rows.append({
            "number": num.group(2) if num and num.group(1) == num.group(2) else None,
            "kind": num.group(3) if num else None,
            "afin": afin or None, "permit": (permit.group(1).strip() or None) if permit else None,
            "name": lines[0] if lines else None, "address_lines": lines[1:],
            "county": _text(county.group(1)) if county else None,
            "day": f"{day.group(3)}-{day.group(1)}-{day.group(2)}" if day else None,
            "media": _text(cells["Media"].group(1)) if cells["Media"] else None,
            "files": [H.unescape(f).strip() for f in files], "text": text, **split_text(text),
            **({"_missing": missing} if missing else {})})
    return rows


def echoed(page: str, word: str, start: date, end: date) -> bool:
    """Whether the page's form echoes the word and the dates asked."""
    w = re.search(r"name=\"T_ComplaintDesc\"[^>]*value='([^']*)'", page)
    a = re.search(r'id="T_DateStart"[^>]*value="([^"]*)"', page)
    b = re.search(r'id="T_DateEnd"[^>]*value="([^"]*)"', page)
    return bool(w and a and b) and H.unescape(w.group(1)) == word and a.group(1) == f"{start:%m/%d/%Y}" \
        and b.group(1) == f"{end:%m/%d/%Y}"


def check_page(page: str, word: str, start: date, end: date) -> tuple[int, list[dict]]:
    """(found, rows) of one answer; SearchFailed when it is not a whole answer to the query (module docstring)."""
    if not echoed(page, word, start, end):
        raise SearchFailed(f"{word} {start}..{end}: the page does not echo the query asked")
    m = FOUND.search(page)
    if m is None:
        if NO_RECORDS in page and not _TR.search(page):
            return 0, []
        raise SearchFailed(f"{word} {start}..{end}: neither a count nor the no-records line is on the page")
    found, rows = int(m.group(1)), parse_rows(page)
    if "</tbody>" not in page[m.end():]:
        raise SearchFailed(f"{word} {start}..{end}: the results table is not closed")
    seen = set()
    for r in rows:
        if not r["number"] or not r["day"]:
            raise SearchFailed(f"{word} {start}..{end}: a complaint without its number or day")
        if r.get("_missing"):
            raise SearchFailed(f"{word} {start}..{end}: a complaint row without its {', '.join(r['_missing'])} cell: a "
                               "changed page, not read")
        try:
            d = date.fromisoformat(r["day"])
        except ValueError:
            raise SearchFailed(f"{word} {start}..{end}: a complaint whose day is no calendar day") from None
        if not start <= d <= end:
            raise SearchFailed(f"{word} {start}..{end}: a complaint received outside the days asked")
        if r["number"] in seen:
            raise SearchFailed(f"{word} {start}..{end}: a complaint listed twice on the page")
        seen.add(r["number"])
    return found, rows


# ---------------------------------------------------------------- the network

def http_post(session, url: str, **kw):
    return session.post(url, **kw)


def http_get(session, url: str, **kw):
    return session.get(url, **kw)


RECEIVE_S = 300             # an answer still arriving after this many seconds is dropped


def _bounded(r) -> str:
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise SearchFailed(f"an answer states more than {MAX_BYTES} bytes: not read")
    body, n, t0 = [], 0, time.monotonic()
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise SearchFailed(f"an answer passed {MAX_BYTES} bytes: not read")
        if time.monotonic() - t0 > RECEIVE_S:
            raise SearchFailed(f"an answer still arriving after {RECEIVE_S} seconds: not read")
        body.append(piece)
    return b"".join(body).decode("utf-8", errors="replace")


class Net:
    """One run's requests: one at a time, PAUSE_S apart, counted; saved answers in place of the network (pages)."""

    def __init__(self, session=None, pages: Path | None = None, save: Path | None = None):
        self.session, self.pages, self.save, self.made, self.last = session, pages, save, 0, None

    def _keep(self, name: str, text: str) -> str:
        if self.save is not None:
            self.save.mkdir(parents=True, exist_ok=True)
            (self.save / name).write_text(text, encoding="utf-8")
        return text

    def _wait(self):
        if self.last is not None:
            time.sleep(PAUSE_S)
        self.last = time.monotonic()

    def search(self, word: str, start: date, end: date, page_no: int = 1) -> str:
        if self.pages is not None:
            p = self.pages / f"{word.replace(' ', '_')}_{start.year}.html"
            if not p.exists():
                raise SearchFailed(f"{word} {start.year}: no saved answer")
            return p.read_text(encoding="utf-8", errors="replace")
        self._wait()
        self.made += 1
        data = {"T_ComplaintDesc": word, "R_SearchType": "C", "D_MediaCode": "%", "T_DateStart": f"{start:%m/%d/%Y}",
                "T_DateEnd": f"{end:%m/%d/%Y}", "PageNo": str(page_no), "RecordsPerPage": str(PAGE), "Search": "Search"}
        r = http_post(self.session, SEARCH, data=data, headers=HEADERS, timeout=(20, 180), stream=True,
                      allow_redirects=False)
        suffix = "" if (start.month, start.day) == (1, 1) and end == year_window(start.year)[1] else f"_{start}_{end}"
        suffix += f"_p{page_no}" if page_no > 1 else ""
        return self._keep(f"{word.replace(' ', '_')}_{start.year}{suffix}.html", self._read(r))

    def detail(self, number: str) -> str:
        if self.pages is not None:
            p = self.pages / f"detail_{number}.html"
            if not p.exists():
                raise SearchFailed(f"detail {number}: no saved answer")
            return p.read_text(encoding="utf-8", errors="replace")
        self._wait()
        self.made += 1
        r = http_get(self.session, DETAIL.format(n=number), headers=HEADERS, timeout=(20, 120), stream=True,
                     allow_redirects=False)
        return self._keep(f"detail_{number}.html", self._read(r))

    @staticmethod
    def _read(r) -> str:
        try:
            if r.is_redirect:
                raise SearchFailed("the division answered with a redirect")
            r.raise_for_status()
            return _bounded(r)
        finally:
            r.close()


class TimeUp(Exception):
    """The run's time limit came before a query was whole: the query is asked again at the next run."""


def query(net: Net, word: str, start: date, end: date, deadline: float | None = None) -> list[dict]:
    """Every complaint of one word received from start to end (days, inclusive); a window whose count passes PAGE is
    asked again in halves, and a single day with more than a page is read page by page (module docstring, Queries).
    No request is sent after deadline (time.monotonic): TimeUp."""
    def ask(page_no: int = 1) -> str:
        if deadline is not None and time.monotonic() > deadline:
            raise TimeUp()
        return net.search(word, start, end, page_no) if page_no > 1 else net.search(word, start, end)
    found, rows = check_page(ask(), word, start, end)
    if found > len(rows):
        if len(rows) < PAGE and len(rows) < found:
            raise SearchFailed(f"{word} {start}..{end}: {len(rows)} complaints read, the page says {found}")
        if start < end:
            mid = start + (end - start) // 2
            rows = query(net, word, start, mid, deadline) + query(net, word, mid + timedelta(days=1), end, deadline)
        else:
            for n in range(2, -(-found // PAGE) + 1):
                f2, more = check_page(ask(n), word, start, end)
                if f2 != found:
                    raise SearchFailed(f"{word} {start}: the count changed between pages ({found} then {f2})")
                rows += more
    if len({r["number"] for r in rows}) != len(rows):
        raise SearchFailed(f"{word} {start}..{end}: a complaint listed twice across the pages")
    if len(rows) != found:
        raise SearchFailed(f"{word} {start}..{end}: {len(rows)} complaints read, the page says {found}")
    return rows


def year_window(year: int) -> tuple[date, date]:
    return date(year, 1, 1), min(date(year, 12, 31), LAST_DAY)


# ---------------------------------------------------------------- the detail page

DETAIL_FIELDS = ("Complaint Received Date", "First Site Visit Date", "Second Site Visit Date", "Third Site Visit Date",
                 "AFIN", "Permit Number", "Media", "Name", "County", "Address", "Latitude", "Longitude",
                 "Number of Site Visits", "Discharge To Stream", "Discharge To Stream Name", "Valid Complaint",
                 "Final Disposition Description", "Inactive Investigation", "Inactive Investigation Reason",
                 "Previous Complaint", "Action Case ID", "Action Case Name", "ERC Event Number")


# the labels every one of the 200 detail pages read on 2026-12-23 carries (older pages lack the final disposition,
# the investigation comment or the location comment)
DETAIL_NEEDED = ("Complaint Received Date", "Media", "County", "Latitude", "Longitude", "Discharge To Stream",
                 "Discharge To Stream Name", "Valid Complaint", "Number of Site Visits")
LABEL = re.compile(r"^[A-Z][A-Za-z /]{1,40}:$")


def parse_detail(page: str, number: str) -> dict:
    """{field: value as written} of a complaint's detail page; SearchFailed when the page does not name it."""
    if not re.search(rf"Details for Complaint Number\s*{number}\b", _text(page)):
        raise SearchFailed(f"detail {number}: the page does not name the complaint")
    lacks = [f for f in DETAIL_NEEDED if f"{f}:" not in _text(page)]
    if lacks:
        raise SearchFailed(f"detail {number}: the page lacks {', '.join(lacks)}: a changed page, not read")
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S | re.I)
    cells = [x for x in (_text(c) for c in re.split(r"<[^>]+>", body)) if x]
    out = {}
    for i, c in enumerate(cells):
        if c.endswith(":") and c[:-1] in DETAIL_FIELDS and c[:-1] not in out:
            nxt = cells[i + 1] if i + 1 < len(cells) else ""
            # an empty field is followed at once by the next label ("Latitude: | Longitude: | ...")
            out[c[:-1]] = None if LABEL.match(nxt) else nxt
    return out


def point(detail: dict | None) -> tuple[float | None, float | None]:
    """(lat, lon) of the detail page's Latitude and Longitude when both are numbers inside Arkansas, else (None,
    None)."""
    try:
        lat, lon = float((detail or {}).get("Latitude") or ""), float((detail or {}).get("Longitude") or "")
    except ValueError:
        return None, None
    if lon > 0:
        return None, None
    return (lat, lon) if 33.0 <= lat <= 36.6 and -94.7 <= lon <= -89.6 else (None, None)


# ---------------------------------------------------------------- the state

def fold_query(state: dict, word: str, year: int, rows: list[dict], at: str) -> None:
    """Merge one good query into state; SearchFailed, before anything is folded, when it is short."""
    key = f"{word}:{year}"
    q = state.setdefault("queries", {}).get(key) or {}
    if q.get("found") and len(rows) < SHORT_SHARE * q["found"]:
        raise SearchFailed(f"{word} {year}: {len(rows)} complaints where the query found {q['found']}: a short answer")
    saved = state.setdefault("complaints", {})
    now = {r["number"] for r in rows}
    for r in rows:
        c = saved.setdefault(r["number"], {"first_seen_at": at, "queries": []})
        prev = c.get("row") or {}
        new = dict(r)
        kept = dict(c.get("kept_fields") or {})
        for f in ("name", "county", "day", "media", "description", "investigation", "location", "afin", "permit",
                  "address_lines", "files", "last_modified"):
            was, cur = prev.get(f), new.get(f)
            # a value given empty, or a text given as the first part only of the saved one (a cut copy), keeps the
            # saved value
            cut = isinstance(was, str) and isinstance(cur, str) and len(cur) < len(was) and was.startswith(cur) \
                and f in ("description", "investigation", "location")
            if was and (not cur or cut):
                new[f] = was
                kept.setdefault(f, (c.get("last_seen_at") or at)[:10])
            elif cur:
                kept.pop(f, None)
        if new != prev:
            c["changed_at"] = at
        c["row"] = new
        if kept:
            c["kept_fields"] = kept
        else:
            c.pop("kept_fields", None)
        if key not in c["queries"]:
            c["queries"].append(key)
        c["last_seen_at"] = at
        c.pop("gone_at", None)
    for n, c in saved.items():
        if key in c.get("queries", []) and n not in now:
            c["queries"].remove(key)
            if not c["queries"] and not c.get("gone_at"):
                c["gone_at"] = at
    state["queries"][key] = {"read_at": at, "found": len(rows)}


ROTATION_H = 20             # once the history is read, a year's queries once in this many hours (one year a day)


def _hours(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    return (datetime.fromisoformat(b.replace("Z", "+00:00")) -
            datetime.fromisoformat(a.replace("Z", "+00:00"))).total_seconds() / 3600


def order(state: dict, at: str | None = None) -> list[tuple[str, int]]:
    """The queries a run reads, in order: those that failed at an earlier run, then those never read, newest year
    first; when every one is read and none waits, the queries of the year read longest ago, once in ROTATION_H hours
    (none in between)."""
    qs = state.get("queries") or {}
    todo = [(w, y) for y in range(LAST_DAY.year, FIRST_YEAR - 1, -1) for w in WORDS if f"{w}:{y}" not in qs]
    failed = [tuple(k.rsplit(":", 1)) for k in sorted(state.get("query_failures") or {}) if k in qs]
    failed = [(w, int(y)) for w, y in failed if w in WORDS]
    if todo or failed:
        return failed + [q for q in todo if q not in failed]
    if at is not None and _hours(state.get("rotation_at"), at) < ROTATION_H:
        return []
    oldest = min(range(FIRST_YEAR, LAST_DAY.year + 1),
                 key=lambda y: (max(qs[f"{w}:{y}"]["read_at"] for w in WORDS), -y))
    return [(w, oldest) for w in WORDS]


# ---------------------------------------------------------------- the record

def retold(sentence: str) -> bool:
    return S.relays(sentence)


def division_words(investigation: str | None) -> tuple[str, list[str]]:
    """(the investigation text with its retelling parts taken out, the parts taken out), by the shared relay rule
    (relayed_parts): a part that gives another's account ("the complainant stated", "caller reports", "they
    indicated", "according to the complainant", "alleged") carries to the later parts of its sentence until the
    division's own subject, and a retelling sentence that opens a passage ("The complainant reported the following:")
    to the end of its paragraph."""
    ps = S.relayed_parts(investigation)
    kept = [x for x, r in ps if not r]
    return " ".join(c if re.search(r"[.;?!:]$", c) else c + "." for c in kept), [x for x, r in ps if r]


# the division's coded "Discharge To Stream" (Y or N) and "Discharge To Stream Name" (cut at 30 characters) on the
# detail page. The flag is no finding by itself: of the 23 complaints of 2006 to 2023 it marks Y, several say no
# discharge was seen ("no drainage was observed emanating from the piles", 010511; "I did not observe any water
# quality issues with the runoff", 025427). So a Y is the division's statement that waste reached the stream only beside
# its own words that staff saw, found or photographed a discharge or release (the shared staff_finding: "We observed
# discharge of milking equipment area washout", "I found and photographed two unpermitted discharges") and no plain
# words that no release was found (NO_RELEASE). The name is the water of the record beside a yes when the text names
# none and it is a water's name written whole: a named water (the shared NAMED_WATER), under 30 characters, not N/A or
# none, not a ditch or a conveyance ("UNNAMED DITCH", "stormwater conveyance, thence").
STREAM_FLAG, STREAM_NAME, NAME_CUT = "Discharge To Stream", "Discharge To Stream Name", 30


def stream_name(detail: dict | None) -> str | None:
    """The detail page's Discharge To Stream Name when it is a water's name written whole (comment above), else
    None."""
    v = re.sub(r"\s+", " ", str((detail or {}).get(STREAM_NAME) or "")).strip(" .")
    if not v or len(v) >= NAME_CUT or re.search(rf"\b(?:n/?a|none|{S.CONDUIT})\b", v, re.I) \
            or re.search(r"\b(?:conveyance|thence)\b", v, re.I):
        return None
    m = S.NAMED_CASE.fullmatch(S.normalise_caps(v)) if S.caps_text(v) else S.NAMED_CASE.fullmatch(v)
    return v if m else None


def water_answer(investigation: str | None, detail: dict | None = None, context: str | None = None) -> dict:
    """The shared clause rules on the division's own words of the investigation text, then the checks of a yes
    (yes_fails), then the coded Discharge To Stream (comment above; module docstring). context: the complainant's
    description, read only for what kind of operation the text speaks of (a dairy's lagoon is livestock waste)."""
    text, taken = division_words(investigation)
    if not text:
        return {"answer": "not stated", "words": None, "waterbody_text": None, "retold": taken}
    w = {**S.water_reached([], [text]), "retold": taken}
    if w["answer"] == "yes":
        why = yes_fails(w.get("words") or "", text)
        if why:
            w = {"answer": "not stated", "words": None, "waterbody_text": None, "retold": taken,
                 "hedged_words": w.get("words"), "yes_set_aside": why}
    if w["answer"] != "yes" and (detail or {}).get(STREAM_FLAG) == "Y" and not NO_RELEASE.search(text):
        found = S.staff_finding([text])
        # the finding, or the sentence right after it that says what was found, must name livestock waste as a yes does
        # (yes_fails): a pipe, sediment or water seen is none ("A waste water pipe was observed discharging down a hill
        # side", "Water was observed flowing in the ditch after the rain")
        sents = S.clauses(text)
        said = []
        for part in (found or "").split(". "):
            at = next((i for i, c in enumerate(sents) if part and part in c), None)
            said += [part] + ([sents[at + 1]] if at is not None and at + 1 < len(sents) else [])
        wide = f"{text} {context or ''}"
        named = [x for x in said if any(SEEK.waste_words(p, wide) and not GENERAL.search(p) and not
                                        SEEK.DENIAL.search(p) for c in S.clauses(x) for p in S.parts(c))]
        if found and named:
            found = ". ".join(dict.fromkeys([found] + [x for x in named if x not in found]))
            w = {"answer": "yes", "words": f"{STREAM_FLAG}: Y. {found}", "waterbody_text": None, "retold": taken,
                 "basis": "stream flag"}
    if w["answer"] == "yes":
        w["waterbody_text"] = w.get("waterbody_text") or stream_name(detail)
    elif w["answer"] != "no":
        w["waterbody_text"] = None          # a water name only beside the division's own yes
    return w


# the investigation text's plain words that no release reached a water, anywhere in it ("The investigation revealed
# no pollutants had been introduced into the stream", "No evidence was found of any manure run-off")
NO_RELEASE = re.compile(r"\bno\s+(?:evidence|sign|signs|indication)s?\b[^.;]{0,40}\b(?:manure|waste|litter|"
                        r"run-?off|discharg\w*|releas\w*|pollut\w*|overflow\w*|reached|entered)\b|\bno\s+(?:pollutants?|discharges?|waste|manure|"
                        r"litter|run-?off)\b[^.;]{0,60}\b(?:introduced|reached|entered|observed|found|evident|"
                        r"discharg\w*)\b|\bwas\s+not\s+(?:observed|found|evident)\b|"
                        # "no drainage was observed emanating from the piles", "I did not observe any flow in the swale"
                        r"\bno\s+(?:drainage|flow|discharge|run-?off)\s+(?:was|were)\s+(?:observed|noted|seen|found)\b|"
                        r"\b(?:did\s+not|didn't)\s+(?:observe|see|find|note)\s+any\s+(?:flow|discharge|run-?off|"
                        r"drainage)\b", re.I)


# SEEK's general and future words, with "May" before a day or a year read as the month ("On May 3, manure entered")
GENERAL = re.compile(r"\b(?:typically|usually|generally|can|could|(?!May\s+\d)may|might|would|will|if|"
                     r"when\s+mismanaged)\b", re.I)


def yes_fails(words: str, text: str) -> str | None:
    """Why the shared rules' yes on the investigation text does not stand, or None. The rules were written for spill
    records; an investigation also describes the land and the drainage ("a drainage area that drained to a culvert and
    to Piney Creek"), a trip ("We went upstream to the Blue Springs boat ramp down to Hickory Creek Marina"), another
    material ("Sediment can be seen ... discharging directly into the pond") or what would happen ("during a rain
    event, it would flow into Lake Hamilton"). So a yes stands only when a sentence it quotes names livestock waste
    (the SEEK reader's waste words: "The waste water, that contains manure from the cow ... discharges into a
    ravine"), holds no word of a general case or a time to come (GENERAL) and no denial (SEEK.DENIAL), and the text
    says nowhere in plain words that no release reached a water (NO_RELEASE)."""
    if NO_RELEASE.search(text):
        return "the investigation text also says no release was found"
    for sent in S.clauses(words):
        for part in S.parts(sent):
            if SEEK.waste_words(part, text) and not GENERAL.search(part) and not SEEK.DENIAL.search(part):
                return None
    return "no sentence of the yes names livestock waste, in plain terms and undenied"


def selection(row: dict) -> str | None:
    """Why a saved complaint is left out, or None when the rule keeps it (module docstring, Selection)."""
    if row.get("kind") != "C":
        return "not a complaint"
    if row.get("media") not in WATER_CODES:
        return "not a water complaint"
    return SEEK.description_reason(row.get("description"))


def day_iso(day: str) -> str:
    d = date.fromisoformat(day)
    off = datetime(d.year, d.month, d.day, tzinfo=TZ).strftime("%z")
    return f"{day}T00:00:00{off[:3]}:{off[3:]}"


def record(number: str, saved: dict, at: str) -> tuple[dict | None, str | None]:
    row = saved.get("row") or {}
    why = selection(row)
    if why:
        return None, why
    desc = row.get("description") or ""
    sel = SEEK.select(desc)
    material = "; ".join(sel["materials"][:3]) or None
    animal, basis = S.animal_of("; ".join(list(dict.fromkeys(sel["words"]))[:3]) or None, None, None, [desc])
    if basis:
        basis = (basis.replace("the material", "the complainant's livestock waste words", 1)
                 .replace("the incident statement", "the complainant's description", 1))
    detail = (saved.get("detail") or {}).get("fields")
    w = water_answer(row.get("investigation"), detail, row.get("description"))
    kind = "agency_record" if w["answer"] == "yes" else "complaint"
    farm = {"record_kind": kind, "animal": animal, "water_reached": w["answer"]}
    if material:
        farm["material_as_written"] = material
    if basis:
        farm["animal_basis"] = basis
    if row.get("name"):
        farm["facility_as_written"] = row["name"]
    if w["answer"] == "yes" and w.get("words"):
        farm["water_reached_words"] = w["words"]
    lat, lon = point(detail)
    raw = {"complaint_number": number, "state": "AR", "county": SEEK.county_of(row.get("county")),
           "county_as_written": row.get("county"),
           # the lines after the name: any further name lines, the street, the city; the last two are read as the
           # street and the city only when there are two or more
           "street": (row["address_lines"][-2] if len(row.get("address_lines") or []) > 1 else
                      (row["address_lines"][0] if row.get("address_lines") else None)),
           "city": row["address_lines"][-1] if len(row.get("address_lines") or []) > 1 else None,
           "address_lines": row.get("address_lines"), "afin": row.get("afin"), "permit": row.get("permit"),
           "media_code": row.get("media"), "media": MEDIA_CODES.get(row.get("media") or ""),
           "files": row.get("files"), "received_day": row.get("day"), "location": row.get("location"),
           "complainant_description": row.get("description"), "description_label": DESCRIPTION_LABEL,
           "investigation": row.get("investigation"), "investigation_label": INVESTIGATION_LABEL,
           "last_modified": row.get("last_modified"), "selection_words": sel["sentences"],
           "record_kind_basis": ("the division's coded Discharge To Stream and its investigation text: "
                                 f"\"{w['words']}\"" if w.get("basis") == "stream flag" else
                                 "the division's investigation text, by the shared clause rules: "
                                 f"\"{w['words']}\"" if kind == "agency_record" else
                                 "no sentence of the division's investigation text says waste reached a water"),
           "investigation_retold": w.get("retold") or None, "detail": detail,
           "record_note": RECORD_NOTE, "date_basis": DATE_BASIS, "reported_precision": "day",
           "start_note": "the search gives no date of a release", "time_zone": TZ_NAME,
           "first_seen_at": saved.get("first_seen_at"), "last_seen_in_source": (saved.get("last_seen_at") or "")[:10],
           "_read_at": saved.get("last_seen_at") or at}
    if w.get("yes_set_aside"):
        raw["yes_set_aside"] = w["yes_set_aside"]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the division\'s investigation text says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if lat is not None:
        raw["coord_note"] = COORD_NOTE
    if saved.get("kept_fields"):
        raw["fields_from_an_earlier_read"] = saved["kept_fields"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=number, event_type="farm_release", status="unknown",
                 waterbody_text=w.get("waterbody_text"), lat=lat, lon=lon, coord_source="source" if lat else None,
                 started_at=None, ended_at=None, time_precision="day", reported_at=day_iso(row["day"]),
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_seen_at") or at,
                 material=None, volume_gal=None, volume_text=None, estimate_flag="unknown", authority=AUTHORITY,
                 advice_text=None, source_url=DETAIL.format(n=number), raw=raw, parse_error=None, farm=farm), None


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    out, left = [], {}
    for n, c in sorted((state.get("complaints") or {}).items()):
        r, why = record(n, c, at)
        if r is None:
            left[why] = left.get(why, 0) + 1
        else:
            out.append(r)
    out.sort(key=lambda r: (r["raw"]["received_day"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items()))


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def run(state: dict, net: Net, at: str, errors: list, checkpoint=None) -> dict:
    """One run's reads within WALL_S: the queries due (order), then the detail pages due. Returns counts."""
    started, done, failed, details = time.monotonic(), 0, 0, 0
    late = False
    todo = order(state, at)
    rotation = bool(todo) and all(f"{w}:{y}" in (state.get("queries") or {}) for w, y in todo) \
        and not state.get("query_failures")
    for word, year in todo:
        if time.monotonic() - started > WALL_S:
            late = True
            break
        a, b = year_window(year)
        try:
            fold_query(state, word, year, query(net, word, a, b, started + WALL_S), at)
            done += 1
        except TimeUp:
            late = True
            break
        except (requests.RequestException, ValueError, OSError) as e:
            failed += 1
            errors.append(f"{word} {year}: {error_text(e)}")
            state.setdefault("query_failures", {})[f"{word}:{year}"] = {"at": at, "reason": error_text(e)}
            continue
        state.get("query_failures", {}).pop(f"{word}:{year}", None)
        if checkpoint:
            checkpoint(state)           # a run stopped from outside keeps every query it read
    if rotation and not late:
        state["rotation_at"] = at
    for n, c in sorted((state.get("complaints") or {}).items(), reverse=True):
        if selection(c.get("row") or {}) is not None:
            continue
        d = c.get("detail") or {}
        if d.get("read_at") and d.get("read_at") >= (c.get("changed_at") or ""):
            continue
        if time.monotonic() - started > WALL_S:
            late = True
            break
        try:
            c["detail"] = {"read_at": at, "fields": parse_detail(net.detail(n), n)}
            details += 1
            if checkpoint:
                checkpoint(state)
        except (requests.RequestException, ValueError, OSError) as e:
            errors.append(f"detail {n}: {error_text(e)}")
    return {"queries_read": done, "queries_failed": failed, "details_read": details, "stopped_at_time_limit": late}


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    pages = _arg(argv, "--pages")
    state = read_json(state_path, {}) or {}
    save = _arg(argv, "--save")
    net = Net(session or requests.Session(), Path(pages) if pages else None, Path(save) if save else None)
    errors: list = []
    counts = run(state, net, at, errors, checkpoint=lambda st: write_json(state_path, st))
    write_json(state_path, state)
    recs, left = records(state, at)
    qs = state.get("queries") or {}
    meta = {"registry_ids": [SOURCE_ID], "search": SEARCH, "words": list(WORDS),
            "years": [FIRST_YEAR, LAST_DAY.year], "water_codes": list(WATER_CODES), "requests": net.made, **counts,
            "queries_saved": len(qs), "queries_total": len(WORDS) * (LAST_DAY.year - FIRST_YEAR + 1),
            "history_read": len(qs) == len(WORDS) * (LAST_DAY.year - FIRST_YEAR + 1),
            "complaints_saved": len(state.get("complaints") or {}), "records": len(recs),
            "agency_records": sum(1 for r in recs if r["farm"]["record_kind"] == "agency_record"),
            "complaints": sum(1 for r in recs if r["farm"]["record_kind"] == "complaint"),
            "left_out": public_counts(left, LEFT_OUT_WORDS),
            "query_failures": state.get("query_failures") or {}, "errors": errors[:10],
            "cadence": ("every query until the history is read (425 queries, within 25 minutes a run); then the queries "
                        "of one year a run")}
    unhealthy = errors or state.get("query_failures")
    if not state.get("complaints") and not qs:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no query read yet", meta=meta, path=out)
    elif unhealthy:
        write_events(SOURCE_ID, recs, ok=False, partial=True,
                     error="; ".join(errors[:5]) or "a query failed at an earlier run and waits for a good read",
                     meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {counts['queries_read']} queries read, {counts['queries_failed']} failed, "
          f"{counts['details_read']} detail pages; {len(recs)} records; {net.made} requests")
    return 0 if qs else 1


if __name__ == "__main__":
    sys.exit(main())
