"""Maryland Department of the Environment (MDE) inspection reports of animal feeding operations whose words state
livestock waste or wastewater leaving where it is kept, as farm waste releases ->
data/build/events/md-mde-afo-inspections-farm.json.

Source (registry md-mde-afo-inspections-farm; public, no sign-in, no token; licence Public Domain)
  The data set jtnq-pm89 on opendata.maryland.gov, "Maryland Department of the Environment - LMA Resource Management
  Program, Animal Feeding Operations Division(AFO) - Compliance" (its description: "... Animal Feeding Operations
  Division - AFO Compliance"; read 2026-12-26 at api/views/jtnq-pm89.json). One row is one inspection: MDE's site
  number (site_id), the operation as MDE names it (site_name), the street address, city, state and ZIP code, the
  county, the inspection's date and time (inspection_date), its reason (inspection_reason: "Routine Scheduled",
  "Complaint", "Follow-up (Non-Compliance)", "Bypass" ...), the site's condition as MDE recorded it (site_condition:
  "Noncompliance", "Corrective Actions Required", ...), the recommended action, the permit number and a link to the
  inspection's documents (document.url, https://mdedataviewer.mde.state.md.us/OpenDataDocuments?ID=<report id>).
  1,095 rows on 2026-12-26 (July 6, 2021, to Dec. 8, 2026), 1,034 with a link, every link's id distinct. MDE reloads
  the data set each morning.

The report route (measured 2026-12-26)
  A link opens MDE's "List of Documents" page for the inspection (the operation's name, site number and address, and a
  grid of files, each "<file id>_<file name>"), but only when the request comes from Open Data: opened with no Referer
  it answers MDE's own page "INVALID REQUEST The link you requested is not valid. NOTE: Please make sure you click the
  link provided in Open Data. Any url edited link will not be allowed to process the page...". A file on the list
  downloads by a link, not a postback: its button runs window.open('DownloadFileHandler.ashx?ID=<file id>'), a GET
  that answers the file (Content-Disposition attachment) when its Referer is the list's own address, and an alert
  "WARNING: Invalid Request" page without one. No cookie is needed for either.
  The reader's rules for that route (each pinned in tests/test_md_mde_afo_inspections.py):
  1. A list is opened only by a link read from the data set's rows in the same run, as written (LINK: MDE's address
     with a numeric ID and nothing else), with the data set's own address as Referer (DATASET_PAGE,
     https://opendata.maryland.gov/d/jtnq-pm89), which is where a person clicks it. A file is downloaded only by the
     link the list's own page gives (FILE_LINK), with that list's address as Referer. An id is never edited, guessed
     or enumerated: a link in another form is counted and not opened.
  2. One request a second: a request starts at least PAUSE_S after the one before it started, one at a time.
  3. A challenge (the shared transport's own recognizer, http_fallback._bot, on every answer), a sign-in page (a
     password field), MDE's refusal ("INVALID REQUEST", "Invalid Request") or any answer but 200 stops the run's
     document reads at once as a barrier: state.barrier names it, the feed's error says it, and no document is asked
     for BARRIER_WAIT_H hours. Nothing is retried on another address or a proxy plan: the transport is called with a
     getter not marked as a GET, for which it gives the direct answer only (http_fallback._is_get).
  A list longer than one page of its grid ("Displaying from 1 to 10 of 12 records") is read for the files it shows;
  the others would need a postback and are counted (meta.reports.list_beyond_first_page).

A run (each request through the shared transport, one at a time, counted in meta.requests)
  The data set's description (api/views/jtnq-pm89.json) is asked once in CHECK_H (20) hours. When its rowsUpdatedAt
  differs from the last good read's, when nothing is saved, or when an inspection's documents are due, the count
  (count(*)) and every row in one answer ($limit LIMIT, ordered by :id) are read: about 0.6 MB. The rows are refused,
  and nothing of them folded, as the violations reader refuses its rows (md_mde_afo_violations: an error, a redirect,
  an answer past MAX_BYTES or not JSON, a missing column, a count not a whole number or outside 1 to LIMIT, rows that
  differ from the count, a row without its site number or date, fewer rows than SHORT_SHARE of the last good read's).
  Then the documents of each inspection not read before, newest inspection first: the list (one request) and each
  file on it (one request each) but a photograph or a video by its name (IMAGE_EXT, never downloaded). The run starts
  no request after DOCS_WALL_S (24 minutes), drops an answer still arriving DOC_GRACE_S after it, and saves its state
  every SAVE_EVERY_S, so a run stopped at the feed's cap keeps what it read. The first read (2026-12-26: 1,034 lists
  and 1,039 files, 370 MB, 58 requests a minute) takes two runs: run 1 made 1,420 requests in 24.2 minutes and run 2
  507 in 8.8 minutes, 1,927 in all, with 150 lists read in two aborted starts before them and kept. From nothing,
  2,077 requests (the lists, the files and the data set's two reads a run): run 1 stops at its 24 minutes and run 2
  reads the other 650 or so in about 12 minutes. Later runs read only new inspections (158 in the last twelve
  months).
  Each answer is held to MAX_LIST_BYTES or MAX_FILE_BYTES while it is received, and to the run's time with its grace,
  by the getter the transport is handed (_getter), before the transport sees the body: with the proxy service
  configured the transport reads the body it is handed whole to look for a challenge. A file's bytes say what it is:
  MDE's "...AFOComplianceEvaluationReport_v2.docx" files are PDFs (all 1,039 files read were PDFs); a Word file is
  read too (docx_pages). A file that fails (too large, neither a PDF nor a Word file, unreadable) is counted and tried
  again after RETRY_H hours, at most MAX_TRIES times; STOP_AFTER failures in a row end the run's document reads.

The text (the pipeline's PDF tool: ingest/cd_report_common.pdf_pages, pypdf)
  Each page's text as the tool reads it is kept in the state, so a change of the rules reads the saved reports again
  with no request. Read: each page's running heading taken off, the pages' lines joined into paragraphs (a sentence
  wrapped in a narrow table cell or cut by a page break stays whole; text_of, page_paragraphs), each cleaned by
  cd_report_common.clean. A report whose text holds fewer than SCAN_LETTERS letters is a scan (an image of paper): an
  inspection with a scanned file and no release words elsewhere is counted as a scan, never guessed.

Selection (fixed rules, never a model)
  The violations reader's rules, imported (md_mde_afo_violations.release_words and STORMWATER_TO): a sentence that
  names a livestock waste and moves it beyond where it is kept (a movement with a place after it, a spill into a
  place, reached or entered a place), with no denial, purpose or prevention before the movement in its clause; or
  stormwater that carries a named livestock waste to a water; no likelihood or condition before the movement, between
  it and its place, or after a waste the clause names past it. Who speaks, by the shared rule
  (ia_dnr_focomp_spills.relayed_parts) read for MDE's own report (mde_parts): a sentence that tells an account MDE
  attributes to someone else (a complainant's, a neighbour's, "the complaint alleged ...") is no finding of MDE's;
  only MDE's own sentences select an inspection. A verb of speech after a word that speaks for no one is MDE's own
  sentence ("... and contaminated said pond, and discharged from an outlet pipe into Basin Run"; "Manure, believed to
  have been mixed with rainwater, ... has flowed out of the pipe and into the storm water ditch"; "Evidence indicates
  ...").
  MDE's form: the compliance evaluation report's checklist asks "Is there any waste being discharged from the
  production area that enter waters of the State of Maryland?" (item 30) and "Any waste / wastewater leaving the
  application site or entering waters of the State?" (item 37); an item MDE marks "Out of Compliance" is MDE's own
  finding, quoted with its comment (FORM_ITEMS). "No Violations Observed", "Not Applicable" and "Not Evaluated" select
  nothing, and the question's own words state nothing (the violations rules' QUESTION).
  An inspection is a record when one of its reports holds such a sentence of MDE's own, or its report id is on the
  list of releases read by hand (FOUND_BY_HAND: a report whose release the fixed rules do not reach and no fixed rule
  reaches without selecting wrong ones; MDE's deciding words quoted, checked at every run, flagged in
  meta.by_hand_changed when they are no longer in the report, which is then read by the fixed rules alone), unless:
  - its report id is on the undecided list (UNDECIDED: each report read by hand whose words the rules select but
    that do not state a release, or state one in doubt; MDE's words quoted and the reason). An entry whose quoted words
    are no longer in the report is flagged in meta.undecided_changed, and the inspection stays out until it is read
    again by hand;
  - the violations reader already made a record of the same inspection: that reader keeps it (its record,
    md-mde-afo-violations-farm:<site>_<YYYYMMDD>, is the older one and keeps its address), and this one counts it
    (meta.left_out) and names it in meta.same_inspection. The same inspection (same_inspection): a violation record
    whose rows link this report (the violation's upload_id is MDE's link to the inspection's report, as the data set
    writes it), or of the same site number and day, or else the nearest inspection of the same site within
    VIOLATION_DAYS (21) days whose report holds a sentence of the inspector's text as written (same_inspections). A
    violation's date and its inspection's can differ by days or weeks: site 151610, violation
    2025-03-31 and inspection 2025-04-01 (report 3294032), the same words; site 160796, violation 2024-09-06 (its row
    links report 3211144, which the inspection list does not hold) and inspection 2024-08-30 (report 3210963); site
    153783, violation 2025-06-18 (linking report 3348795, not in the list) and inspection 2025-05-29 (report 3348455).
    A violation with no inspection of its site within those days that holds its words ties to none: site 23560's
    violation of 2024-02-15 (no inspection that day) repeats word for word the reports of 2023-05-10 (3018406) and
    2023-06-28 (3041533), and each of those inspections stays a record of its own, with MDE's day and MDE's water
    answer (3018406 states the water), beside the violation record. The records are read
    from that reader's last events file; when the file cannot be used, the ones saved from the last good read stand.
  The inspections left are records by visit (visits): the reports of one visit are one record, kept under the
  earliest day and then the lowest report id, every other report's id and address in raw.same_visit
  (meta.same_visit, meta.left_out same_report and same_visit): one report file filed under two rows of any day (by
  the SHA-1 of the file that holds the release sentences: site 23560's Sept. 1, 2025, continuation report, 3353395,
  is filed again under a row dated 2025-09-11, 3353393), MDE's notice of violation ("Site Complaint") to the report
  it repeats (3402439, 2025-09-11, restates the Sept. 1 report), and two reports of one site and day that share a
  sentence of MDE's on the waste (the Sept. 1, 2025, investigation report 3353378 and its continuation report).
  Everything else is counted by reason (LEFT_OUT_WORDS, meta.left_out).

Records (event id md-mde-afo-inspections-farm:<report id>; event_type farm_release; status "unknown"; no end)
  - record_kind agency_record: MDE staff's finding in MDE's own report. raw.release_words quotes MDE's sentences,
    each with the file it is in (raw.release_files), raw.report_url the data set's link; a record read by hand says so
    (raw.release_read_by_hand).
  - reported_at: the inspection's day (inspection_date), day precision, as Maryland's date (America/New_York), as the
    violations reader does; the time of day stays in raw.inspection_date as written.
  - started_at: only a date MDE's own words write for the release (DATED: "On November 3, 2026, manure was observed
    flowing ..."; "11/3/2026"): when every one of MDE's release sentences writes a date on or before the inspection's
    day and all write the same one, that day, at day precision, the sentences quoted in raw.started_words. Otherwise
    no start (a report that tells an earlier inspection's leak beside the day's own runoff dates nothing): the
    inspection's day is never a start.
  - water_reached by the shared clause rules (ia_dnr_focomp_spills.water_reached as water_reached_own reads them,
    who speaks read for MDE's report: _water_mde) over MDE's release sentences, then the report's other sentences that
    name the waste, each once, a checklist's question taken off each (stated), as the violations reader reads its
    texts; "not stated" when they do not settle it; the words quoted say each sentence once (once). The water's name:
    the shared rules' waterbody_text, else the named waters the release sentences write (NAMED_CASE); none for a no.
  - material, animal, the permit list's point (raw.permit_list_point, never drawn) and the operation's name, address
    and county as the violations reader gives them (md_mde_afo_violations.material_words, animal_of, permit_points).
  - The tie: raw.ai_id (MDE's site number, the data set's site_id) and raw.report_id; the source file declares the
    site number as the number a record shares with a listed operation, as the violations source does.
  - source_url: the data set's rows for the site (resource/jtnq-pm89.json?site_id=<n>).

Run from pipeline/: python -m ingest.md_mde_afo_inspections [--at ISO] [--state PATH] [--out PATH] [--operations PATH]
    [--violations PATH] [--rows ANSWER.json] [--no-documents]
  --rows reads a saved rows answer instead of the network (tests, replays) and opens no document (a link must be read
  from the data set in the same run); --no-documents reads the data set only.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, http_get, now_iso, read_json
from common import write_events, write_json
from ingest import cd_report_common as R
from ingest import ia_dnr_focomp_spills as S
from ingest import md_mde_afo_violations as M
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "md-mde-afo-inspections-farm"
API = "https://opendata.maryland.gov"
DATASET = "jtnq-pm89"
META_URL = f"{API}/api/views/{DATASET}.json"
ROWS_URL = f"{API}/resource/{DATASET}.json"
DATASET_PAGE = f"{API}/d/{DATASET}"          # the data set's own page: the Referer of a link read from it
DOC_HOST = "mdedataviewer.mde.state.md.us"
LINK = re.compile(r"https://mdedataviewer\.mde\.state\.md\.us/OpenDataDocuments\?ID=([1-9]\d{0,11})")
FILE_URL = f"https://{DOC_HOST}/DownloadFileHandler.ashx?ID={{fid}}"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
OPERATIONS_PATH = M.OPERATIONS_PATH
VIOLATIONS_PATH = EVENTS_DIR / f"{M.SOURCE_ID}.json"
AUTHORITY = "Maryland Department of the Environment, Animal Feeding Operations Division (an inspection report)"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
CHECK_H = 20                # the data set's description is asked once in this many hours
LIMIT = 10_000              # rows in one answer; a count above it fails the read (1,095 on 2026-12-26)
MAX_BYTES = 20_000_000      # the rows' answer, held to this while it is received (about 0.6 MB)
SHORT_SHARE = 0.9
PAUSE_S = 1.0               # a request starts at least this long after the one before it started
DOCS_WALL_S = 24 * 60       # no document request starts after this many seconds of the run
DOC_GRACE_S = 120           # an answer still arriving this long after DOCS_WALL_S is dropped (read at the next run)
SAVE_EVERY_S = 60           # the state is saved this often while documents are read
TIMEOUT = (15, 60)          # to connect, and between two parts of an answer
MAX_LIST_BYTES = 2_000_000  # a list page (about 20 KB)
MAX_FILE_BYTES = 60_000_000 # a file (2.5 MB for a 7-page report with photographs)
MAX_PAGES = 120             # pages of a file read by pypdf
SCAN_LETTERS = 100          # a report with fewer letters of text than this is a scan (an image of paper)
RETRY_H = 24                # a document that failed is tried again after this many hours
MAX_TRIES = 3               # and at most this many times in all
STOP_AFTER = 5              # documents that fail in a row end the run's document reads
BARRIER_WAIT_H = 24         # no document is asked for this many hours after a challenge, a sign-in or a refusal
READS = 3                   # the description, the count and the rows
MAX_REQUESTS = 4_000        # a run's budget: the data set's reads and every document request
HEADERS = {**BROWSER_HEADERS, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.8"}
NEEDED = ("site_id", "site_name", "street_address", "city_state_zip", "county", "inspection_date",
          "inspection_reason", "site_condition", "document")
ROW_NEEDED = ("site_id", "inspection_date")
PLACE_FIELDS = ("site_name", "street_address", "city_state_zip", "county")
TIME_NOTE = ("The data set's dates have no time zone; each is read as Maryland's date (America/New_York). "
             "inspection_date is the inspection's date and time.")
RECORD_NOTE = ("An inspection report of the Maryland Department of the Environment's animal feeding operation "
               "division whose own words state livestock waste leaving where it is kept.")
SAME_VISIT_NOTE = ("The Maryland Department of the Environment files this visit's findings under each report listed "
                   "here as well.")
BY_HAND_NOTE = ("We read this report by hand. The Maryland Department of the Environment's words quoted here state the "
                "release.")
PERMIT_POINT_NOTE = M.PERMIT_POINT_NOTE
PERMIT_LIST = M.PERMIT_LIST
AGENCY = ("MDE", "Maryland Department of the Environment", "the Department")

# ---------------------------------------------------------------- the undecided list (read by hand)
# report id -> (MDE's words that the rules select, as the report writes them, and why the report stays out). Each
# entry was read by hand against the whole report; the words are checked against the saved text at every run.
UNDECIDED: dict[str, tuple[str, str]] = {
    # site 151610, 2026-04-07: the checklist item is marked, and the comment names dirt and sand
    "3405344": ("The stormwater ditch being washed out is depositing dirt/sand into the stormwater pond",
                "MDE's comment on the checklist item names dirt and sand from a washed-out ditch, no livestock waste"),
    # site 189724, 2026-09-08 (Compliance Assistance Rendered)
    "3457418": ("Any leachate flowing from the compost pile sheet flows into the nearby crop field and is utilized by "
                "the crops in that field",
                "MDE describes where any leachate of a managed compost pile goes, onto the crop field it serves; it "
                "records no leachate seen leaving"),
    # site 151406, 2025-11-04 (Satisfactory/Compliance)
    "3366313": ("Although the outer sidewall boards show a black staining that indicate compost leachate seeped "
                "through the sidewall boards, it was not active on this date",
                "a stain MDE reads as past seepage, with nothing seeping on the day; in doubt"),
    # site 67862, 2025-11-07 (Follow-up): the March 20, 2025, findings listed again, then found corrected
    "3366630": ("Some of the lower boards are warped or bent out, which has caused litter to escape and fall to the "
                "ground, which can cause a discharge",
                "the sentence is one of the March 20, 2025, findings MDE lists under \"The following were to have been "
                "corrected:\"; MDE then writes that the follow-up \"revealed the facility has implemented all "
                "corrective actions satisfactorily\", except for a low spot in the haul road"),
    # site 23560, 2026-07-15: a "10 month summary" letter with no visit of its own
    "3442021": ("Leachate has been bypassing the basin and entering the wetland areas, creating a discharge during "
                "heavy rain events",
                "a summary of ten months of findings (Report Date: July 15, 2026) with no visit of its own; its "
                "release sentences repeat the reports of the visits of May 14, May 21 and June 15, 2026, each a "
                "record"),
}

# ---------------------------------------------------------------- the list of releases read by hand
# report id -> {words: MDE's deciding words, as the report writes them; why: why they state a release; material: the
# waste the report names for the release, as written, when the words name none}: each a report whose release the fixed
# rules do not reach and that no fixed rule reaches without selecting wrong ones (each read by hand against the whole
# report). The water is read from the words by the fixed rules, as for every record. The words are checked against the
# saved text at every run: words no longer in the report are flagged in meta.by_hand_changed and the report is read by
# the fixed rules alone until it is read again by hand.
FOUND_BY_HAND: dict[str, dict] = {
    # site 23560, 2026-02-25 (Complaint): the sentence names no waste; the report's own words name it. The sentence
    # names the operation between its two parts: the words are kept as those two parts, and the record quotes the
    # whole sentence from the report (hand_sentence)
    "3416611": {"words": ["Evidence indicates a continual discharge from",
                          "into Basin Run, which is exacerbated by precipitation"],
                "why": "MDE's summary of its visit: the farm's former pond, the \"water infrastructure asset\", "
                       "\"collects rainwater and silage leachate\", and its partly failed dam discharges into the "
                       "Basin Run Tributary",
                "material": "silage leachate"},
}

# ---------------------------------------------------------------- the left-out reasons (public words)
LEFT_OUT_WORDS = LeftOutLabels({
    "no_report_link": "an inspection with no report linked",
    "link_other_form": "an inspection whose report link is in another form",
    "not_read_yet": "an inspection whose report is not read yet",
    "no_document": "an inspection with an empty document list",
    "scan": "a report that is a scanned image",
    "no_pdf": "an inspection with photographs only",
    "file_failed": "a report that could not be read",
    "no_release_words": "a report that states no waste leaving its storage",
    "account_only": "a report that tells another person's account only",
    "undecided": "a report read by hand and held for a closer reading",
    "violation_record": "an inspection shown as a record from MDE's violations list",
    "same_report": "an inspection filed with the same report as another record",
    "same_visit": "a report or notice of the same visit as another record",
})


# ---------------------------------------------------------------- days and keys

def day_of(value) -> str | None:
    return M.day_of(value)


def report_id(row: dict) -> str | None:
    """MDE's report id: the ID of the row's document link when the link is exactly MDE's form (LINK), else None."""
    url = ((row.get("document") or {}) if isinstance(row.get("document"), dict) else {}).get("url")
    m = LINK.fullmatch(str(url or ""))
    return m.group(1) if m else None


def link_of(row: dict) -> str | None:
    """The row's document link as written, when it is in MDE's form."""
    rid = report_id(row)
    return row["document"]["url"] if rid else None


def site_day(row: dict) -> str | None:
    """<site>_<YYYYMMDD> of a row (the violations reader's key of an inspection), or None."""
    site, day = str(row.get("site_id") or "").strip(), day_of(row.get("inspection_date"))
    if not M.SITE.fullmatch(site) or not day:
        return None
    return f"{site}_{day.replace('-', '')}"


# ---------------------------------------------------------------- the data set (as the violations reader reads its own)

class ReadFailed(ValueError):
    """A read that cannot be folded."""


class Barrier(Exception):
    """MDE's document host answered a challenge, a sign-in page, its refusal or another status: the run's document
    reads stop (module docstring, rule 3). kind: challenge, sign-in, refused, status."""

    def __init__(self, kind: str, words: str):
        super().__init__(f"{kind}: {words}")
        self.kind, self.words = kind, words


class BudgetSpent(Exception):
    """The run's request budget is spent."""


class Stop(Exception):
    """STOP_AFTER documents failed in a row: the run's document reads end."""


class OutOfTime(Exception):
    """The run's time for documents is spent (DOCS_WALL_S): no further request starts."""


class Pacer:
    """One request a second: a request starts at least PAUSE_S after the one before it started (rule 2)."""

    def __init__(self):
        self.last = None

    def wait(self) -> None:
        if self.last is not None:
            left = PAUSE_S - (time.monotonic() - self.last)
            if left > 0:
                time.sleep(left)
        self.last = time.monotonic()


def _take(counter: Requests) -> None:
    if not counter.take():
        raise BudgetSpent("the run's request budget is spent")


def _bounded(r, limit: int, deadline: float | None = None) -> bytes:
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > limit:
        raise ReadFailed(f"the answer states more than {limit} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > limit:
            raise ReadFailed(f"the answer passed {limit} bytes: not read")
        body.append(piece)
        if deadline is not None and time.monotonic() > deadline:
            raise OutOfTime("the run's time ended while an answer was received: not kept")
    return b"".join(body)


def get_json(url: str, params: dict | None, counter: Requests, pacer: Pacer, get=None):
    """One GET of opendata.maryland.gov by the shared transport, counted and paced; a redirect or an error fails."""
    pacer.wait()
    _take(counter)
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID,
                 headers={**M.HEADERS, "Accept": "application/json"}, timeout=(20, 120), params=params, stream=True,
                 allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise ReadFailed("the data set answered with a redirect")
        r.raise_for_status()
        body = _bounded(r, MAX_BYTES)
    finally:
        r.close()
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadFailed("the data set did not answer JSON") from e


def check_description(desc) -> str:
    """rowsUpdatedAt of a description that lists every NEEDED column; ReadFailed otherwise."""
    if not isinstance(desc, dict):
        raise ReadFailed("the data set's description is not an object")
    cols = {c.get("fieldName") for c in desc.get("columns") or [] if isinstance(c, dict)}
    missing = [c for c in NEEDED if c not in cols]
    if missing:
        raise ReadFailed(f"the data set's description lacks the columns {', '.join(missing)}: a changed data set")
    updated = M.rows_updated(desc)
    if not updated:
        raise ReadFailed("the data set's description gives no rowsUpdatedAt")
    return updated


def count_of(answer) -> int:
    try:
        return M.count_of(answer)
    except M.ReadFailed as e:
        raise ReadFailed(str(e)) from e


def check_rows(rows, count: int) -> list[dict]:
    """The rows of an answer; ReadFailed when the answer is not a list of objects, a row lacks its site number or
    date or holds one that cannot be read, or the rows differ in number from the count."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ReadFailed("the data set's rows are not a list of objects")
    if len(rows) != count:
        raise ReadFailed(f"{len(rows)} rows read where the data set states {count}")
    for r in rows:
        if any(not isinstance(r.get(k), str) or not r[k].strip() for k in ROW_NEEDED):
            raise ReadFailed("a row lacks its site number or its inspection date: a changed data set")
        if site_day(r) is None:
            raise ReadFailed("a row's site number or inspection date cannot be read")
    return rows


def read_dataset(counter: Requests, pacer: Pacer, get=None) -> dict:
    count = count_of(get_json(ROWS_URL, {"$select": "count(*)"}, counter, pacer, get))
    rows = check_rows(get_json(ROWS_URL, {"$limit": LIMIT, "$order": ":id"}, counter, pacer, get), count)
    return {"count": count, "rows": rows}


def fold(state: dict, rows: list[dict], at: str) -> dict:
    """Merge a good read of the rows into state. Returns the read's stats. ReadFailed for a short read."""
    prev = (state.get("dataset") or {}).get("count")
    if prev and len(rows) < SHORT_SHARE * prev:
        raise ReadFailed(f"the data set holds {len(rows)} rows where the last read held {prev}: a short read, the "
                         "saved records stay")
    saved = state.setdefault("inspections", {})
    unlinked = state["unlinked"] = {}           # the rows of this read without a link in MDE's form, and no others
    seen, other_form, no_link = set(), 0, 0
    for r in rows:
        rid = report_id(r)
        if rid is None:
            url = (r.get("document") or {}).get("url") if isinstance(r.get("document"), dict) else None
            key = f"{site_day(r)}_{hashlib.sha1(json.dumps(r, sort_keys=True).encode()).hexdigest()[:8]}"
            unlinked[key] = {"row": r, "kind": "link_other_form" if url else "no_report_link", "last_seen_at": at}
            other_form += bool(url)
            no_link += not url
            continue
        seen.add(rid)
        ins = saved.setdefault(rid, {"first_seen_at": at})
        old = ins.get("row") or {}
        if old and old != r:
            ins["row_changed_at"] = at
        place = dict(ins.get("place") or {})
        held = dict(ins.get("held_cells") or {})
        for f in PLACE_FIELDS:
            v = M._norm(r.get(f))
            if v:
                place[f] = v
                held.pop(f, None)
            elif place.get(f):
                held.setdefault(f, (ins.get("last_seen_at") or at)[:10])
        ins.update(row=r, place=place, last_seen_at=at)
        if held:
            ins["held_cells"] = held
        else:
            ins.pop("held_cells", None)
        ins.pop("gone_at", None)
    for rid, ins in saved.items():
        if rid not in seen and not ins.get("gone_at"):
            ins["gone_at"] = at
    state["linked_in_read"] = sorted(seen)
    years: dict[str, int] = {}
    for r in rows:
        y = (day_of(r.get("inspection_date")) or "")[:4]
        years[y] = years.get(y, 0) + 1
    return {"rows": len(rows), "linked": len(seen), "no_report_link": no_link, "link_other_form": other_form,
            "rows_by_year": dict(sorted(years.items()))}


# ---------------------------------------------------------------- MDE's document host

def _getter(sess, limit: int = MAX_FILE_BYTES, deadline: float | None = None):
    """The session's get, not marked as a GET for the shared transport: it gives the direct answer and never sends
    the request through a proxy tier (http_fallback._is_get; rule 3). The answer's body is read here, held to limit
    bytes and to the deadline while it is received (_bounded), before the transport sees it: with the proxy service
    configured (WEBSHARE_API, on the runner) the transport reads the body it is handed whole to look for a challenge,
    and that read is then of the bytes already held."""
    def direct(url, **kwargs):
        r = sess.get(url, **kwargs)
        held = getattr(r, "_content", False)
        try:
            if isinstance(held, bytes):          # an answer already read whole is held to the cap as it is
                if len(held) > limit:
                    raise ReadFailed(f"the answer passed {limit} bytes: not read")
                body = held
            else:
                body = _bounded(r, limit, deadline)
        except BaseException:
            r.close()
            raise
        r._content, r._content_consumed = body, True
        return r
    return direct


def _challenge(headers, body: bytes) -> bool:
    """The shared transport's own recognizer (http_fallback._bot) on an answer it handed on: a direct read is not
    judged there when no proxy service is configured (as ingest/tn_tdec_page_probe.py reads it)."""
    from http_fallback import _bot

    class _Answer:
        pass
    a = _Answer()
    a.headers = headers
    try:
        return bool(_bot(a, body))
    except Exception:  # noqa: BLE001 - a recognizer failure is no verdict; the page checks still apply
        return False


PASSWORD = re.compile(rb"<input\b[^>]*\btype\s*=\s*[\"']?password\b", re.I)
REFUSAL = re.compile(rb"INVALID\s+REQUEST|Invalid\s+Request|url\s+edited\s+link", re.I)


def verdict(status: int, headers, body: bytes, final: str) -> None:
    """Raise Barrier for a challenge, a sign-in page, MDE's refusal, an answer off MDE's host or any status but 200."""
    if (headers.get("cf-mitigated") or "").strip().lower() == "challenge" or _challenge(headers, body[:131072]) \
            or (status == 202 and not body.strip()):
        raise Barrier("challenge", "a bot check")
    if status != 200:
        raise Barrier("refused", f"HTTP {status}")
    if (urlsplit(final).hostname or "").lower() != DOC_HOST:
        raise Barrier("refused", "an answer from another host")
    if body.startswith(b"%PDF"):
        return
    if PASSWORD.search(body[:400_000]):
        raise Barrier("sign-in", "a sign-in page")
    if REFUSAL.search(body[:400_000]):
        raise Barrier("refused", "MDE's invalid request page")


def get_doc(url: str, referer: str, limit: int, sess, counter: Requests, pacer: Pacer, deadline: float) -> bytes:
    """One GET of MDE's document host by the shared transport, direct only, paced and counted, with the Referer;
    no redirect followed (a redirect is a refusal). Barrier as verdict says; ReadFailed for an answer over limit."""
    if time.monotonic() > deadline:
        raise OutOfTime("the run's time for documents is spent")
    from http_fallback import BotCheck
    pacer.wait()
    _take(counter)
    try:
        r = http_get(url, get=_getter(sess, limit, deadline + DOC_GRACE_S), source_id=SOURCE_ID,
                     headers={**HEADERS, "Referer": referer}, timeout=TIMEOUT, stream=True, allow_redirects=False,
                     request_budget=counter)
    except BotCheck:
        raise Barrier("challenge", "a bot check") from None    # the transport's own recognizer, proxy service on
    try:
        status = int(r.status_code)
        body = r.content or b""                                 # read by the getter, held to limit and the time
        if len(body) > limit:
            raise ReadFailed(f"the answer passed {limit} bytes: not read")
        if status != 200:
            body = body[:131072]
        final = str(r.url or url)
        headers = dict(r.headers or {})
    finally:
        r.close()
    verdict(status, {k.lower(): v for k, v in headers.items()}, body, final)
    return body


GRID = re.compile(r'<table\b[^>]*\bid="MainContent_gvMaster"[^>]*>(.*?)</table>', re.S | re.I)
GRID_ROW = re.compile(r'<tr\b[^>]*class="gridview\w*RowStyle"[^>]*>(.*?)</tr>', re.S | re.I)
FILE_LINK = re.compile(r"window\.open\(&#39;DownloadFileHandler\.ashx\?ID=([1-9]\d{0,11})&#39;\)")
SHOWN = re.compile(r"Displaying\s+from\s+(\d+)\s+to\s+(\d+)\s+of\s+(\d+)\s+records", re.I)
SITE_LINE = re.compile(r'id="MainContent_hdSubTitle"[^>]*>\s*\(Site\s*#\s*(\d+)\)', re.I)


def read_list(page: bytes) -> dict:
    """{files: [{id, name}], shown, total, site} of MDE's List of Documents page; ReadFailed when the page holds no
    grid (MainContent_gvMaster) or a row's link is not the page's own download link."""
    try:
        t = page.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadFailed("the list is not text") from e
    g = GRID.search(t)
    if not g or "List of Documents" not in g.group(1):
        raise ReadFailed("the page holds no List of Documents")
    files = []
    for row in GRID_ROW.findall(g.group(1)):
        m = FILE_LINK.search(row)
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)
        if not m or len(cells) < 3:
            raise ReadFailed("a row of the list has no download link of the page's own form")
        name = html.unescape(re.sub(r"<[^>]+>", "", cells[2])).strip()
        files.append({"id": m.group(1), "name": name})
    shown = SHOWN.search(g.group(1))
    site = SITE_LINE.search(t)
    return {"files": files, "shown": int(shown.group(2)) if shown else len(files),
            "total": int(shown.group(3)) if shown else len(files), "site": site.group(1) if site else None}


IMAGE_EXT = ("jpg", "jpeg", "png", "gif", "tif", "tiff", "bmp", "heic", "mp4", "mov")


def kind_of(name: str) -> str:
    """The kind of a listed file by its name's extension: "image" (a photograph or a video, never downloaded) or
    "document" (read; its bytes say whether it is a PDF or a Word file: MDE's "...Report_v2.docx" files are PDFs)."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return "image" if ext in IMAGE_EXT else "document"


# ---------------------------------------------------------------- the text of a report

BULLET = re.compile(r"^\s*(?:[-•●▪◦*o]\s+|\(?\d{1,2}[.)]\s+|\(?[a-z][.)]\s+)")
SHORT_LINE = 0.6            # a form's label line shorter than this share of the page's longest line ends its paragraph
LINE_END = re.compile(r"[.?!:]['\"”’)]*\s*$")
LABEL = re.compile(r"^\s*(?:[A-Z][\w'’/()#&,.-]*\s+){0,5}?[\w'’/()#&,.-]+\s*:\s*\S|^\s*Page\s+\d+\s*$")


def page_paragraphs(page: str) -> list[str]:
    """A page's text as paragraphs, each cleaned (cd_report_common.clean). pypdf gives a page's lines as drawn, a
    table cell's text in short lines: a line is joined to the next unless it ends a sentence (. ? ! or :), the next is
    blank or opens with a bullet or an item number, or it is a form's short label line ("AI ID: 900001", "Site Name:
    Example Farm LLC", "Page 2"), so a sentence wrapped in a narrow cell stays whole and a page's heading stays apart."""
    lines = (page or "").splitlines()
    width = max((len(x.strip()) for x in lines), default=0)
    out, cur = [], []

    def close():
        if cur:
            out.append(R.clean(" ".join(cur)))
            cur.clear()
    for line in lines:
        if not line.strip():
            close()
            continue
        if BULLET.match(line):
            close()
        cur.append(line)
        if LINE_END.search(line) or (LABEL.match(line) and len(line.strip()) < SHORT_LINE * width):
            close()
    close()
    return [p for p in out if p]


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_UNZIPPED = 60_000_000   # a Word file's members in all, as stated


def docx_pages(body: bytes) -> list[str]:
    """The text of a Word file (word/document.xml) as one page: each paragraph a line, a table row's cells joined by
    " | " on one line. ValueError when it is not a Word file, passes MAX_UNZIPPED, declares a document type or cannot
    be parsed (the rules of ingest/nc_deq_afo_complaints.py docx_rows)."""
    import io
    import zipfile
    import zlib
    from xml.etree import ElementTree as ET
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as e:
        raise ValueError("the file is not a Word file") from e
    try:
        with z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise ValueError(f"the Word file expands past {MAX_UNZIPPED} bytes: not read")
            xml = z.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile, zlib.error, EOFError, OSError) as e:
        raise ValueError("the Word file cannot be read whole") from e
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("the Word file declares a document type: not read")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError("the Word file cannot be parsed") from e

    def para(p) -> str:
        bits = []
        for x in p.iter():
            if x.tag == W + "t":
                bits.append(x.text or "")
            elif x.tag in (W + "tab", W + "br", W + "cr"):
                bits.append(" ")
        return "".join(bits)

    lines = []

    def walk(el):
        for ch in el:
            if ch.tag == W + "p":
                lines.append(para(ch))
                lines.append("")
            elif ch.tag == W + "tbl":
                for tr in ch.iter(W + "tr"):
                    lines.append(" | ".join(" ".join(para(p) for p in tc.iter(W + "p")).strip()
                                            for tc in tr.findall(W + "tc")))
                    lines.append("")
            else:
                walk(ch)
    walk(root)
    return ["\n".join(lines)]


def report_text(body: bytes) -> dict:
    """{form, pages, pages_unread, page_texts} of a report: each page's text as the PDF tool reads it (pypdf), or a
    Word file's text as one page (docx_pages); ValueError for any other file or one that cannot be read."""
    if body.startswith(b"%PDF"):
        form = "pdf"
        try:
            pages, bad = R.pdf_pages(body, MAX_PAGES)
        except Exception as e:  # noqa: BLE001 - a file pypdf cannot open is counted, never a stop
            raise ValueError("the file cannot be read as a PDF") from e
    elif body.startswith(b"PK"):
        form, pages, bad = "word", docx_pages(body), 0
    else:
        raise ValueError("the file is neither a PDF nor a Word file")
    return {"form": form, "pages": len(pages), "pages_unread": bad, "page_texts": pages}


HEAD_LINES = 6              # a page's first lines where its running heading stands
PAGE_NO = re.compile(r"^\s*Page\s+\d+(?:\s+of\s+\d+)?\s*$", re.I)


def text_of(rep: dict) -> str:
    """A saved report's words: its pages' lines as one text, each page's running heading taken off (a line among a
    page's first HEAD_LINES that heads two pages or more, "Inspection Date: November 10, 2021", "Site Name: ...",
    and a page number), so a sentence a page break cuts stays whole ("Although a discharge of poultry litter or
    process wastewater to surface waters [page 2's heading] of this State ... has not been observed"); then its
    paragraphs (page_paragraphs), one a line. The saved pages are the tool's text as read, so a change of these rules
    reads the saved reports again with no request."""
    pages = [str(p or "").splitlines() for p in rep.get("page_texts") or []]

    def head(lines):
        return [x.strip() for x in lines if x.strip()][:HEAD_LINES]
    seen: dict[str, int] = {}
    for lines in pages:
        for x in set(head(lines)):
            seen[x] = seen.get(x, 0) + 1
    furniture = {x for x, n in seen.items() if n >= 2}
    kept = []
    for lines in pages:
        top = set(head(lines))
        done = 0
        for x in lines:
            t = x.strip()
            if t and done < HEAD_LINES:
                done += 1
                if (t in furniture and t in top) or PAGE_NO.match(t):
                    continue
            kept.append(x)
    return "\n".join(page_paragraphs("\n".join(kept)))


def is_scan(rep: dict) -> bool:
    """A report whose words hold fewer than SCAN_LETTERS letters: a scan (an image of paper)."""
    return sum(ch.isalpha() for ch in text_of(rep)) < SCAN_LETTERS


# ---------------------------------------------------------------- reading a report's words

# the checklist of MDE's compliance evaluation report: the two items that ask whether waste left the farm, each with
# MDE's status after it ("No Violations Observed", "Out of Compliance", "Not Applicable", "Not Evaluated") and a comment
FORM_ITEMS = (r"Is\s+there\s+any\s+waste\s+being\s+discharged\s+from\s+the\s+production\s+area\s+that\s+enter\s+"
              r"waters\s+of\s+the\s+State\s+of\s+Maryland\?",
              r"Any\s+waste\s*/\s*wastewater\s+leaving\s+the\s+application\s+site\s+or\s+entering\s+waters\s+of\s+"
              r"the\s+State\?")
FORM_FOUND = re.compile(rf"(?:{'|'.join(FORM_ITEMS)})\s*Out\s+of\s+Compliance\b(?P<comment>.{{0,400}}?)"
                        r"(?=\s\d{1,2}\.\s+[A-Z]|\s*Inspection\s+Date:|$)", re.I | re.S)


def form_findings(text: str) -> list[str]:
    """MDE's checklist items on waste leaving the farm (FORM_ITEMS) that MDE marks "Out of Compliance", each with its
    comment, as written (spaces made single)."""
    flat = " ".join(text.split())
    return [" ".join(m.group(0).split()) for m in FORM_FOUND.finditer(flat)]


# Who speaks in MDE's report: the report is MDE's, and only an account MDE attributes to someone else is relayed. The
# shared rule (ia_dnr_focomp_spills.relayed_parts) reads a verb of speech after any word as another's speech; in MDE's
# reports the word before it is at times one that speaks for no one, and the sentence is MDE's own: "said" as an
# adjective after a verb ("Runoff of manure left the corn field and entered a duck pond ... and contaminated said pond,
# and discharged from an outlet pipe into Basin Run, waters of the State"), a waste "believed" in the passive ("Manure,
# believed to have been mixed with rainwater, ... has flowed out of the pipe and into the storm water ditch"),
# evidence that "indicates" ("Evidence indicates a continual discharge from Example Farm into Example Creek").
NO_SPEAKER = re.compile(r"^(?:[a-z]+ed|[Ee]vidence)$")


def _speaks_for_no_one(who: str) -> bool:
    """A word before a verb of speech that names no speaker: a verb form, evidence or a livestock waste."""
    return bool(NO_SPEAKER.match(who) or M.WASTE.fullmatch(who))


def attributed(part: str) -> bool:
    """Whether a part tells an account MDE attributes to someone else, by the shared rule's words (relays): words of
    attribution (RELAYED: "reportedly", "according to", "per the complainant"), a finding of a person who is not MDE's
    staff (non_staff_finding), a talk with another person (SPOKE_WITH), what a complaint was about (CASE_CONTENT) or a
    verb of speech whose speaker is someone (not MDE, a thing, a verb form or a waste: _speaks_for_no_one)."""
    if S.RELAYED.search(part) or S.non_staff_finding(part) or S.SPOKE_WITH.match(part) or S.CASE_CONTENT.search(part):
        return True
    for m in S.SPEECH.finditer(part):
        who = S._speaker_word(part[:m.start()])
        if not who or S.OWN_SUBJECT.search(part) or S.OWN_WORD.match(who) or S.THING_WORDS.match(who) \
                or _speaks_for_no_one(who):
            continue
        return True
    return False


def mde_parts(sentence: str) -> list[tuple[str, bool]]:
    """[(part, relayed)] of a sentence of MDE's report: the shared rule's (relayed_parts), unless no part of the
    sentence tells an account MDE attributes to someone else (attributed); then every part is MDE's own."""
    got = S.relayed_parts(sentence)
    if any(r for _, r in got) and not any(attributed(p) for p, _ in got):
        return [(p, False) for p, _ in got]
    return got


def own_release(text: str) -> tuple[list[str], list[str]]:
    """(MDE's own release sentences, release sentences that tell another's account) of a report's text: the
    violations reader's release_words and STORMWATER_TO on each part of a sentence, a part that tells an account MDE
    attributes to someone else apart (mde_parts)."""
    own, told = list(form_findings(text)), []
    token = S._staff_known([text], AGENCY)
    try:
        for c in S.clauses(text):
            if not (M.release_words(c) or M.STORMWATER_TO.search(c)):
                continue
            mine = [p for p, r in mde_parts(c) if not r]
            if any(M.release_words(p) or M.STORMWATER_TO.search(p) for p in mine):
                own.append(c)
            else:
                told.append(c)
    finally:
        S._KNOWN_STAFF.reset(token)
    return list(dict.fromkeys(own)), list(dict.fromkeys(told))


MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|" \
        r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DATED = re.compile(rf"\b(?P<mon>{MONTH})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>(?:19|20)\d{{2}})\b|"
                   r"\b(?P<m2>\d{1,2})/(?P<d2>\d{1,2})/(?P<y2>(?:19|20)?\d{2})\b", re.I)
_MONTHS = {m[:3].lower(): i for i, m in enumerate(R.MONTHS, 1)}


def dates_in(sentence: str) -> list[str]:
    """The calendar days a sentence writes (November 3, 2026; Nov. 3, 2026; 11/3/2026; 11/3/26), as YYYY-MM-DD."""
    out = []
    for m in DATED.finditer(sentence):
        try:
            if m.group("mon"):
                d = date(int(m.group("y")), _MONTHS[m.group("mon")[:3].lower()], int(m.group("d")))
            else:
                y = int(m.group("y2"))
                d = date(y + 2000 if y < 100 else y, int(m.group("m2")), int(m.group("d2")))
        except (ValueError, KeyError):
            continue
        out.append(d.isoformat())
    return out


def release_start(sentences: list[str], inspection_day: str) -> tuple[str | None, str | None]:
    """(day, sentences) when every one of MDE's own release sentences writes a date on or before the inspection's day
    and they write one and the same date: that day, and the sentences joined; else (None, None). A report that tells
    an earlier inspection's release beside the day's own (site 23560, 2026-03-10: "a charged hose line, which was
    actively leaking liquid manure onto the ground during the September 16, 2025, inspection") dates no start."""
    days = set()
    for s in sentences:
        mine = {d for d in dates_in(s) if d <= inspection_day}
        if not mine:
            return None, None
        days |= mine
    if len(days) != 1:
        return None, None
    return days.pop(), " | ".join(sentences)


STATUS_WORDS = re.compile(r"^\s*Out\s+of\s+Compliance\b\s*", re.I)


def stated(sentence: str) -> str:
    """A sentence's words that state something: a checklist's question and the status after it taken off
    (the violations rules' QUESTION), so a question's own words never answer the water question."""
    asked = M.QUESTION.match(sentence)
    return STATUS_WORDS.sub("", sentence[asked.end():]) if asked else sentence


def _water_mde(texts: list[str]) -> dict:
    """The shared water rules (ia_dnr_focomp_spills.water_reached) as water_reached_own reads them, with who speaks
    read for MDE's report (mde_parts): the answer from MDE's own parts; where the whole text gives a yes MDE's own
    parts do not, the relayed words are kept in hedged_words and relayed is True. A sentence with no relayed part is
    read whole."""
    split = [mde_parts(t) for t in texts]
    w = S.water_reached([], texts)
    if not any(r for ps in split for _, r in ps):
        return w
    kept = [t if not any(r for _, r in ps) else
            " ".join(p if re.search(r"[.;?!:]$", p) else p + "." for p, r in ps if not r)
            for t, ps in zip(texts, split)]
    token = S._LEADS.set(S._parts_before([S.normalise_caps(t) for t in texts]))
    try:
        mine = S.water_reached([], [k for k in kept if k])
    finally:
        S._LEADS.reset(token)
    if mine["answer"] == "yes" or w["answer"] != "yes":
        return mine
    said = [x for x in (w.get("words"), mine.get("hedged_words")) if x]
    return {**mine, "hedged_words": ". ".join(dict.fromkeys(said)) or None, "relayed": True}


def once(words: str | None) -> str | None:
    """Words of several sentences with each sentence once (the shared rules join an entry's sentence to each of its
    links, so a sentence can come back once a link)."""
    if not words:
        return words
    return ". ".join(dict.fromkeys(S.clauses(words))) or words


def water_answer(own: list[str], text: str) -> dict:
    """The shared clause rules' water answer over MDE's release sentences, then the report's other sentences that
    name the waste, each once and with a checklist's question taken off (stated), who speaks read for MDE's report
    (_water_mde: only an account MDE attributes to someone else is relayed)."""
    mine = list(dict.fromkeys(x for x in (stated(c) for c in own) if x.strip()))
    rest = [x for x in dict.fromkeys(stated(c) for c in S.clauses(text) if c not in own and M.WASTE.search(stated(c)))
            if x not in mine]
    token = S._staff_known([text], AGENCY)
    try:
        w = _water_mde(mine + rest)
    finally:
        S._KNOWN_STAFF.reset(token)
    for k in ("words", "hedged_words"):
        if w.get(k):
            w[k] = once(w[k])
    if w["answer"] != "no":
        norm = [S.normalise_caps(t) for t in mine]
        sentences = [(a, b) for n, o in zip(norm, mine) for a, b in zip(S.clauses(n), S.clauses(o))]
        w["drain_words"] = S._restore(S.drain_entered(norm), sentences)
    return w


# ---------------------------------------------------------------- the violations reader's inspections

# A violation dated this many days from the inspection, its words in the report, is the same. Measured on the violation
# records of 2026-12-23: of the four, three tie to an inspection, MDE's violation dated 1 day (site 151610), 7 days
# (site 160796) and 20 days (site 153783) from the inspection whose report holds its words; the fourth (site 23560,
# 2024-02-15) has no inspection within 232 days. 14 days would lose the 20-day tie; 30 days ties nothing more. A
# first value from three cases: read it again as the violation list grows.
VIOLATION_DAYS = 21
MIN_WORDS = 40              # characters of a violation's sentence that must stand in the report as written


def violation_index(path: Path) -> list[dict] | None:
    """The violations reader's records in its events file, each {event_id, site, day, reports, texts}: the site
    number, the day of the key, the report ids of the document links its rows carry (upload_id, MDE's link to the same
    inspection's report) and the inspector's texts; None when the file is missing, cannot be read or is not that
    reader's."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    recs = doc.get("records") if isinstance(doc, dict) else None
    if not isinstance(recs, list) or (doc.get("source_id") not in (None, M.SOURCE_ID)):
        return None
    out = []
    for r in recs:
        if not (isinstance(r, dict) and r.get("source_id") == M.SOURCE_ID and isinstance(r.get("source_record_id"),
                                                                                      str)):
            continue
        key = r["source_record_id"]
        raw = r.get("raw") if isinstance(r.get("raw"), dict) else {}
        rows = [x for x in raw.get("rows") or [] if isinstance(x, dict)]
        links = {LINK.fullmatch(str(x["upload_id"].get("url") or "")) if isinstance(x.get("upload_id"), dict)
                 else None for x in rows}
        texts = [t for t in (raw.get("violations") or []) + (raw.get("other_violations") or []) if isinstance(t, str)]
        site, _, ymd = key.partition("_")
        out.append({"event_id": f"{M.SOURCE_ID}:{key}", "site": site,
                    "day": f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}" if len(ymd) == 8 else None,
                    "reports": sorted(m.group(1) for m in links if m), "texts": texts})
    return out


def _words(ins: dict) -> str:
    return " ".join(M._norm(text_of(r)) for r in (ins.get("reports") or {}).values() if r.get("text_read"))


def same_inspections(inspections: dict, index: list[dict]) -> dict[str, str]:
    """{report id: the violations reader's event id} of the inspections that record is of: each violation record ties
    to the reports its rows link (upload_id), else to the inspections of its site and day, else to the nearest
    inspection of its site within VIOLATION_DAYS days whose report holds a sentence of its inspector's text as written
    (MIN_WORDS characters or more; the earlier one of two as near); else to none. An inspection months from the
    violation keeps its own record, its own day and its own water answer: site 23560's violation of 2024-02-15 repeats
    the reports of 2023-05-10 and 2023-06-28, and folding them into the violation would date MDE's finding by the
    violation's day and lose the water the 2023-05-10 report states."""
    out: dict[str, str] = {}
    by_site: dict[str, list[tuple[str, str]]] = {}
    said: dict[str, str] = {}

    def words_of(r: str) -> str:
        if r not in said:
            said[r] = _words(inspections[r])
        return said[r]
    for rid, ins in inspections.items():
        row = ins.get("row") or {}
        day = day_of(row.get("inspection_date"))
        if day:
            by_site.setdefault(str(row.get("site_id") or "").strip(), []).append((rid, day))
    for v in index:
        linked = [r for r in v["reports"] if r in inspections]
        if linked:
            out.update({r: v["event_id"] for r in linked})
            continue
        here = by_site.get(v["site"]) or []
        same_day = [r for r, d in here if d == v["day"]]
        if same_day:
            out.update({r: v["event_id"] for r in same_day})
            continue
        if not v["day"]:
            continue
        texts = [c for t in v["texts"] for c in S.clauses(M._norm(t)) if len(c) >= MIN_WORDS]
        near = sorted((abs((date.fromisoformat(d) - date.fromisoformat(v["day"])).days), d, r) for r, d in here
                      if abs((date.fromisoformat(d) - date.fromisoformat(v["day"])).days) <= VIOLATION_DAYS)
        for _, _, r in near:
            if any(t in words_of(r) for t in texts):
                out[r] = v["event_id"]
                break
    return out


# ---------------------------------------------------------------- reading the documents

def _hours_since(a: str | None, b: str) -> float:
    return M._hours_since(a, b)


def _later(at: str, hours: float) -> str:
    t = datetime.fromisoformat(at.replace("Z", "+00:00")) + timedelta(hours=hours)
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def docs_due(state: dict, at: str) -> list[str]:
    """The report ids whose documents are due, newest inspection first: linked in the rows read in this run (rule 1),
    with no list read yet, or a file not read yet or failed and due again."""
    linked = set(state.get("linked_in_read") or [])
    out = []
    for rid, ins in (state.get("inspections") or {}).items():
        if rid not in linked or ins.get("gone_at"):
            continue
        if _due(ins, at):
            out.append(rid)
    rows = state["inspections"]
    out.sort(key=lambda k: (str(rows[k]["row"].get("inspection_date") or ""), int(k)), reverse=True)
    return out


def _due(ins: dict, at: str) -> bool:
    lst = ins.get("list")
    if lst is None:
        f = ins.get("list_failure")
        return not f or (f.get("count", 0) < MAX_TRIES and _hours_since(f.get("at"), at) >= RETRY_H)
    for f in lst.get("files") or []:
        if kind_of(f["name"]) == "image":
            continue
        got = (ins.get("reports") or {}).get(f["id"])
        if got is None:
            return True
        fail = got.get("failure")
        if fail and not got.get("text_read") and fail.get("count", 0) < MAX_TRIES \
                and _hours_since(fail.get("at"), at) >= RETRY_H:
            return True
    return False


def read_documents(state: dict, at: str, counter: Requests, pacer: Pacer, deadline: float, sess, save=None) -> dict:
    """Read the due lists and PDF files into state (module docstring); returns the run's tally for meta.reports."""
    tally = {"due": 0, "lists_read": 0, "files_read": 0, "bytes": 0, "failed": {}, "stopped": None, "barrier": None}
    if (state.get("barrier") or {}).get("until", "") > at:
        tally["stopped"] = "barrier"
        tally["barrier"] = state["barrier"]
        return tally
    due = docs_due(state, at)
    tally["due"] = len(due)
    saved_at = time.monotonic()

    def failed(kind: str) -> None:
        tally["failed"][kind] = tally["failed"].get(kind, 0) + 1

    in_row = 0

    def failure(kind: str, e: BaseException, prev: dict | None) -> dict:
        nonlocal in_row
        tally["failed"][kind] = tally["failed"].get(kind, 0) + 1
        in_row += 1
        if in_row >= STOP_AFTER:
            raise Stop("failures")
        return {"at": at, "count": int((prev or {}).get("count") or 0) + 1, "reason": error_text(e)}

    try:
        for rid in due:
            ins = state["inspections"][rid]
            link = link_of(ins["row"])
            if ins.get("list") is None:
                try:
                    page = get_doc(link, DATASET_PAGE, MAX_LIST_BYTES, sess, counter, pacer, deadline)
                    tally["bytes"] += len(page)
                    ins["list"] = {**read_list(page), "read_at": at}
                    ins.pop("list_failure", None)
                    tally["lists_read"] += 1
                    in_row = 0
                except (ReadFailed, requests.RequestException, OSError) as e:
                    ins["list_failure"] = failure("list", e, ins.get("list_failure"))
                    continue
            reports = ins.setdefault("reports", {})
            for f in ins["list"]["files"]:
                if kind_of(f["name"]) == "image":
                    continue
                got = reports.get(f["id"])
                if got is not None and (got.get("text_read") or not got.get("failure")):
                    continue
                fail = (got or {}).get("failure")
                if fail and (fail.get("count", 0) >= MAX_TRIES or _hours_since(fail.get("at"), at) < RETRY_H):
                    continue
                try:
                    body = get_doc(FILE_URL.format(fid=f["id"]), link, MAX_FILE_BYTES, sess, counter, pacer,
                                   deadline)
                    tally["bytes"] += len(body)
                    txt = report_text(body)
                    reports[f["id"]] = {"name": f["name"], "read_at": at, "bytes": len(body), "text_read": True,
                                        "sha1": hashlib.sha1(body).hexdigest(), **txt}
                    tally["files_read"] += 1
                    in_row = 0
                except (ReadFailed, ValueError, requests.RequestException, OSError) as e:
                    reports[f["id"]] = {"name": f["name"], "failure": failure("file", e, fail)}
            if save and time.monotonic() - saved_at >= SAVE_EVERY_S:
                save()
                saved_at = time.monotonic()
                print(f"{SOURCE_ID}: {tally['lists_read']} lists and {tally['files_read']} files read, "
                      f"{counter.made} requests", file=sys.stderr, flush=True)
    except OutOfTime:
        tally["stopped"] = "time"
    except BudgetSpent:
        tally["stopped"] = "budget"
    except Stop:
        tally["stopped"] = "failures"
    except Barrier as b:
        state["barrier"] = {"kind": b.kind, "words": b.words, "at": at, "until": _later(at, BARRIER_WAIT_H)}
        tally["stopped"] = "barrier"
        tally["barrier"] = state["barrier"]
    tally["left"] = len(docs_due(state, at)) if tally["stopped"] else 0
    return tally


# ---------------------------------------------------------------- the reading of the saved reports

def reading(ins: dict, rid: str | None = None) -> dict:
    """{reason, own, told, files} of a saved inspection: reason None for a record, else the left-out reason (the
    checks of the module docstring other than the undecided list and the violation records). A report on the list of
    releases read by hand (FOUND_BY_HAND) whose quoted words are in its saved text is a record with those words first
    (by_hand "held"); one whose words are gone is read by the fixed rules alone (by_hand "changed")."""
    read = _reading(ins)
    entry = FOUND_BY_HAND.get(rid or "")
    if not entry:
        return read
    for f in (ins.get("list") or {}).get("files") or []:
        got = (ins.get("reports") or {}).get(f["id"]) or {}
        said = hand_sentence(entry["words"], text_of(got)) if got.get("text_read") else None
        if said:
            words = M._norm(said)
            own = [said] + [x for x in read.get("own") or [] if M._norm(x) != words]
            return {"reason": None, "own": own, "told": read.get("told") or [],
                    "files": {**(read.get("files") or {}), said: f["name"]},
                    "sources": sorted(set(read.get("sources") or []) | ({got["sha1"]} if got.get("sha1") else set())),
                    "by_hand": "held"}
    return {**read, "by_hand": "changed"}


HAND_GAP = 80      # characters at most between the two parts of a hand-list sentence (the operation's name)


def hand_sentence(words, text: str) -> str | None:
    """MDE's sentence of a hand-list entry as the report writes it, or None when the report no longer holds it. The
    entry's words are the sentence itself, or its two parts around a name the repository does not hold (an operation's
    name in MDE's sentence): the report's text from the first part to the second, at most HAND_GAP characters apart
    within one sentence, is the sentence, quoted whole in the record as MDE wrote it."""
    if isinstance(words, str):
        return words if words and M._norm(words) in M._norm(text or "") else None
    if not (isinstance(words, (list, tuple)) and len(words) == 2 and all(isinstance(w, str) and w for w in words)):
        return None
    flat = re.sub(r"\s+", " ", text or "")
    pat = re.escape(re.sub(r"\s+", " ", words[0])) + r"([^.?!]{1,%d}?)" % HAND_GAP + re.escape(re.sub(r"\s+", " ", words[1]))
    m = re.search(pat.replace(r"\ ", r"\s+"), flat)
    return m.group(0) if m else None


def _reading(ins: dict) -> dict:
    row = ins.get("row") or {}
    if report_id(row) is None:
        return {"reason": "no_report_link"}
    lst = ins.get("list")
    if lst is None:
        return {"reason": "not_read_yet"}
    pdfs = [f for f in lst.get("files") or [] if kind_of(f["name"]) != "image"]
    if not lst.get("files"):
        return {"reason": "no_document"}
    if not pdfs:
        return {"reason": "no_pdf"}
    reports = ins.get("reports") or {}
    own, told, files, scans, unread, texts, sources = [], [], {}, 0, 0, 0, set()
    for f in pdfs:
        got = reports.get(f["id"])
        if got is None:
            unread += 1
            continue
        if not got.get("text_read"):
            unread += 1
            continue
        if is_scan(got):
            scans += 1
            continue
        texts += 1
        o, t = own_release(text_of(got))
        for s in o:
            files.setdefault(s, f["name"])
        if o and got.get("sha1"):
            sources.add(got["sha1"])
        own += o
        told += t
    own, told = list(dict.fromkeys(own)), list(dict.fromkeys(told))
    # a sentence another of the list holds whole is said once (a checklist comment beside its item's quote)
    own = [x for x in own if not any(o != x and M._norm(x) in M._norm(o) for o in own)]
    if own:
        return {"reason": None, "own": own, "told": told, "files": files, "sources": sorted(sources)}
    if told:
        return {"reason": "account_only", "told": told}
    if scans:
        return {"reason": "scan"}             # a file of it is an image of paper: its words are not read
    if texts:
        return {"reason": "no_release_words"}
    if unread and not scans:
        return {"reason": "not_read_yet" if any((reports.get(f["id"]) is None) for f in pdfs) else "file_failed"}
    return {"reason": "scan" if scans else "file_failed"}


def undecided_state(rid: str, ins: dict) -> str | None:
    """'held' when the report is on the undecided list and its quoted words are still in its saved text, 'changed'
    when they are no longer there, else None."""
    entry = UNDECIDED.get(rid)
    if not entry:
        return None
    words = M._norm(entry[0])
    texts = " ".join(M._norm(text_of(r)) for r in (ins.get("reports") or {}).values() if r.get("text_read"))
    return "held" if words and words in texts else "changed"


def _merged(read: dict, also: list) -> dict:
    """A visit's reading: the record's own, then each other report's sentences not said before (compared with spaces
    made single), each with its file; the accounts likewise."""
    own, told, files = list(read["own"]), list(read.get("told") or []), dict(read.get("files") or {})
    seen = {M._norm(x) for x in own}
    for _, _, r, _, _ in also:
        for x in r.get("own") or []:
            if M._norm(x) not in seen:
                seen.add(M._norm(x))
                own.append(x)
                files.setdefault(x, (r.get("files") or {}).get(x))
        told += [x for x in r.get("told") or [] if x not in told]
    return {**read, "own": own, "told": told, "files": files}


def make_record(rid: str, ins: dict, read: dict, points: dict, at: str, also: list | None = None) -> dict:
    """The record of an inspection (and of the other reports of its visit, also: [(report id, inspection, reading,
    tie, tied to)], whose sentences and texts it reads too and whose ids and addresses it lists in raw.same_visit)."""
    also = also or []
    row, place = ins["row"], ins.get("place") or {}
    site = str(row.get("site_id")).strip()
    day = day_of(row.get("inspection_date"))
    reported = datetime(*map(int, day.split("-")), tzinfo=TZ).isoformat()
    read = _merged(read, also)
    own = read["own"]
    text = "\n".join(text_of(r) for i in [ins] + [a[1] for a in also] for r in (i.get("reports") or {}).values()
                     if r.get("text_read"))
    w = water_answer(own, text)
    by_hand = FOUND_BY_HAND.get(rid) if read.get("by_hand") == "held" else None
    water = None if w["answer"] == "no" else (w.get("waterbody_text") or M.named_waters([stated(x) for x in own]))
    materials = M.material_words(own)
    material = "; ".join(materials) or (by_hand or {}).get("material")
    facility = place.get("site_name")
    animal, basis = S.animal_of(material, None, facility, [stated(x) for x in own])
    if basis:
        basis = (basis.replace("the incident statement", "the inspection report", 1)
                 .replace("a staff note", "the inspection report", 1)
                 .replace("the site's name", "the operation's name", 1))
    start, start_words = release_start(own, day)
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": w["answer"]}
    if material:
        farm["material_as_written"] = material
    if basis:
        farm["animal_basis"] = basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if facility:
        farm["facility_as_written"] = facility
    raw = {"ai_id": site, "report_id": rid, "report_url": link_of(row), "inspection_date": row.get("inspection_date"),
           "inspection_day": day, "inspection_reason": row.get("inspection_reason"),
           "site_condition": row.get("site_condition"), "recommended_actions": row.get("recommended_actions"),
           "permit_no": row.get("permit_no"), "state": "MD", "county": M.county_name(place.get("county")),
           "county_as_written": place.get("county"), "operation_as_written": facility,
           "address": place.get("street_address"), "city_state_zip": place.get("city_state_zip"),
           "release_words": own, "release_files": [read["files"].get(s) for s in own],
           "files": [{"id": f["id"], "name": f["name"], "kind": kind_of(f["name"]),
                      "pages": ((ins.get("reports") or {}).get(f["id"]) or {}).get("pages"),
                      "read_at": ((ins.get("reports") or {}).get(f["id"]) or {}).get("read_at")}
                     for f in ins["list"]["files"]],
           "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "date_basis": "inspection_date, the day of the inspection whose report states the release",
           "reported_precision": "day", "first_seen_at": ins.get("first_seen_at"),
           "last_seen_in_source": (ins.get("last_seen_at") or "")[:10] or None,
           "_read_at": ins.get("last_seen_at") or at}
    if read.get("told"):
        raw["account_words"] = read["told"]
    if read.get("by_hand") == "held":
        raw["release_read_by_hand"] = True
        raw["release_read_by_hand_note"] = BY_HAND_NOTE
    if also:
        raw["same_visit"] = [{"report_id": o, "report_url": link_of(i["row"]),
                              "inspection_date": i["row"].get("inspection_date"),
                              "inspection_reason": i["row"].get("inspection_reason"),
                              "site_condition": i["row"].get("site_condition"), "tie": tie, "tied_to": to,
                              "files": [f["name"] for f in (i.get("list") or {}).get("files") or []]}
                             for o, i, _, tie, to in also]
        raw["same_visit_note"] = SAME_VISIT_NOTE
    if start:
        raw["started_words"] = start_words
        raw["started_basis"] = "a date MDE's own release sentence writes"
    if ins.get("held_cells"):
        raw["cells_from_an_earlier_read"] = ins["held_cells"]
    if ins.get("gone_at"):
        raw["no_longer_listed_since"] = ins["gone_at"][:10]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'MDE\'s report says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if water and not w.get("waterbody_text"):
        raw["water_name_basis"] = "the named waters MDE's release sentences write"
    pt = (points or {}).get(site)
    if pt:
        raw["permit_list_point"] = {"site_number": site, "lat": pt["lat"], "lon": pt["lon"], "list": PERMIT_LIST,
                                    "list_read_at": pt.get("list_read_at")}
        raw["permit_list_point_note"] = PERMIT_POINT_NOTE
    started = datetime(*map(int, start.split("-")), tzinfo=TZ).isoformat() if start else None
    return event(source_id=SOURCE_ID, source_record_id=rid, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=None, lon=None, coord_source=None, started_at=started, ended_at=None,
                 time_precision="day", reported_at=reported, published_at=None, source_updated_at=None,
                 fetched_at=ins.get("last_seen_at") or at, material=material, volume_gal=None, volume_text=None,
                 estimate_flag="unknown", authority=AUTHORITY,
                 source_url=f"{ROWS_URL}?{urlencode({'site_id': site})}", raw=raw, parse_error=None, farm=farm)


# ---------------------------------------------------------------- one visit, one record

# MDE's notice of violation (its "Site Complaint" form) in its fixed words: it names the violator and restates the
# findings of a visit's report
SITE_COMPLAINT = re.compile(r"\bhas\s+violated\s+Maryland\s+laws,\s+regulations,?\s+and/or\s+permits\s+regarding\b",
                            re.I)
TIES = ("same_file", "site_complaint", "same_day")      # the order a report's tie is named in when it has two


def files_of(ins: dict) -> frozenset:
    """The SHA-1 digests of an inspection's report files read."""
    return frozenset(r["sha1"] for r in (ins.get("reports") or {}).values() if r.get("text_read") and r.get("sha1"))


def _texts(ins: dict) -> list[str]:
    return [text_of(r) for r in (ins.get("reports") or {}).values() if r.get("text_read")]


def is_notice(ins: dict, read: dict) -> bool:
    """Whether every file that holds an inspection's release sentences is MDE's notice of violation (SITE_COMPLAINT):
    a notice filed beside a visit's own report leaves that visit a visit of its own."""
    names = set((read.get("files") or {}).values())
    texts = [text_of((ins.get("reports") or {}).get(f["id"]) or {}) for f in (ins.get("list") or {}).get("files") or []
             if f["name"] in names and ((ins.get("reports") or {}).get(f["id"]) or {}).get("text_read")]
    return bool(texts) and all(SITE_COMPLAINT.search(t) for t in texts)


def waste_sentences(ins: dict) -> set[str]:
    """An inspection's sentences of MIN_WORDS characters or more that name a livestock waste (WASTE), spaces made
    single: MDE's words about the waste, never a form's labels or its letterhead."""
    return {M._norm(c) for t in _texts(ins) for c in S.clauses(t) if len(M._norm(c)) >= MIN_WORDS and M.WASTE.search(c)}


def visits(cands: list[tuple[str, dict, dict]]) -> list[list[tuple[str, str | None, str | None]]]:
    """The visits of the inspections that state a release (cands: [(report id, inspection, reading)]), each
    [(report id, tie, tied to)]: first the record (the earliest day, then the lowest report id), then the other
    reports of the visit, each with its tie (TIES) to a report of it:
    - same_file: the same site, and every file that holds the release sentences of one is a file of the other by its
      SHA-1, on any day (MDE files one report under two inspection rows now and then: 3353393, dated 2025-09-11, holds
      the Sept. 1, 2025, continuation report of 3353395 byte for byte); a file both lists hold beside their reports
      ties nothing;
    - site_complaint: MDE's notice of violation (is_notice: every file that holds its release sentences is one) whose
      release sentence a report of the same site on or before its day holds, the nearest such ("Site Complaint
      SC-O-EOA20250002", 3402439, restates the Sept. 1, 2025, report);
    - same_day: the same site and day, and a sentence of MDE's on the waste in both reports (waste_sentences: the
      investigation report and the continuation report of site 23560's Sept. 1, 2025, visit)."""
    info = {}
    for rid, ins, read in cands:
        row = ins["row"]
        info[rid] = {"site": str(row.get("site_id") or "").strip(), "day": day_of(row.get("inspection_date")) or "",
                     "files": files_of(ins), "sources": set(read.get("sources") or []), "waste": waste_sentences(ins),
                     "own": read.get("own") or [],
                     "form": is_notice(ins, read),
                     "words": " ".join(M._norm(t) for t in _texts(ins))}
    edges: dict[str, dict[str, str]] = {r: {} for r in info}

    def tie(a: str, b: str, kind: str) -> None:
        for x, y in ((a, b), (b, a)):
            if y not in edges[x] or TIES.index(kind) < TIES.index(edges[x][y]):
                edges[x][y] = kind
    ids = sorted(info, key=lambda r: (info[r]["day"], int(r)))
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if info[a]["site"] != info[b]["site"]:
                continue
            if (info[a]["sources"] and info[a]["sources"] <= info[b]["files"]) or \
                    (info[b]["sources"] and info[b]["sources"] <= info[a]["files"]):
                tie(a, b, "same_file")
            if info[a]["day"] == info[b]["day"] and info[a]["waste"] & info[b]["waste"]:
                tie(a, b, "same_day")
    for a in ids:
        if not info[a]["form"]:
            continue
        said = [M._norm(stated(x)) for x in info[a]["own"]]
        held = [b for b in ids if b != a and info[b]["site"] == info[a]["site"] and info[b]["day"] <= info[a]["day"]
                and any(x and x in info[b]["words"] for x in said)]
        if held:
            tie(a, max(held, key=lambda b: (info[b]["day"], -int(b))), "site_complaint")
    out, done = [], set()
    for first in ids:
        if first in done:
            continue
        group, frontier = {first: (None, None)}, [first]
        while frontier:
            nxt: dict[str, tuple[int, str]] = {}
            for u in frontier:
                for v, kind in edges[u].items():
                    if v not in group and (v not in nxt or (TIES.index(kind), u) < nxt[v]):
                        nxt[v] = (TIES.index(kind), u)
            for v, (k, u) in nxt.items():
                group[v] = (TIES[k], u)
            frontier = sorted(nxt, key=lambda r: (info[r]["day"], int(r)))
        done |= set(group)
        out.append([(first, None, None)] + [(r, *group[r]) for r in sorted(group, key=lambda r: (info[r]["day"],
                                                                                                   int(r)))
                                            if r != first])
    return out


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per visit whose report states a release, newest first (visits: the reports of
    one visit, MDE's notice of violation that repeats one, and one report filed under two rows are one record, kept
    under its earliest day and lowest report id, the others' ids and addresses in raw.same_visit)."""
    out, left, same, changed, by_hand_changed = [], {}, {}, [], []
    twins = same_inspections(state.get("inspections") or {}, state.get("violations") or [])
    for u in (state.get("unlinked") or {}).values():
        left[u["kind"]] = left.get(u["kind"], 0) + 1
    cands = []
    for rid in sorted(state.get("inspections") or {}, key=int):
        ins = state["inspections"][rid]
        read = reading(ins, rid)
        if read.get("by_hand") == "changed":
            by_hand_changed.append(rid)
        reason = read["reason"]
        if reason is None:
            u = undecided_state(rid, ins)
            if u:
                reason = "undecided"
                if u == "changed":
                    changed.append(rid)
            elif rid in twins:
                reason = "violation_record"
                same[rid] = twins[rid]
        if reason:
            left[reason] = left.get(reason, 0) + 1
            continue
        cands.append((rid, ins, read))
    found = {rid: (ins, read) for rid, ins, read in cands}
    same_visit = {}
    for group in visits(cands):
        rid = group[0][0]
        ins, read = found[rid]
        also = [(o, found[o][0], found[o][1], tie, to) for o, tie, to in group[1:]]
        for o, _, _, tie, to in also:
            code = "same_report" if tie == "same_file" else "same_visit"
            left[code] = left.get(code, 0) + 1
            same_visit[o] = {"record": rid, "tie": tie, "tied_to": to}
        out.append(make_record(rid, ins, read, state.get("points") or {}, at, also))
    out.sort(key=lambda r: (r["reported_at"], r["event_id"]), reverse=True)
    by_year: dict[str, int] = {}
    for r in out:
        by_year[r["reported_at"][:4]] = by_year.get(r["reported_at"][:4], 0) + 1
    return out, {"left_out": left, "same_inspection": same, "undecided_changed": changed,
                 "by_hand_changed": by_hand_changed, "same_visit": same_visit,
                 "by_year": dict(sorted(by_year.items())),
                 "water_reached": {a: sum(1 for r in out if r["farm"]["water_reached"] == a)
                                   for a in ("yes", "no", "not stated")},
                 "with_start": sum(1 for r in out if r["started_at"]),
                 "with_permit_list_point": sum(1 for r in out if r["raw"].get("permit_list_point"))}


def join_points(state: dict, path: Path, at: str) -> dict:
    """The permit list's points for the saved inspections' sites (md_mde_afo_violations.permit_points); when the
    list's file cannot be used the saved points stand, and a site the list gives no point for keeps an earlier one."""
    pts, read_at = M.permit_points(path, state.get("points_list_count"))
    if pts is None:
        return {"used": False, "note": "the permit list's file could not be used whole; the points saved earlier stand"}
    sites = {str((i.get("row") or {}).get("site_id") or "").strip() for i in (state.get("inspections") or {}).values()}
    saved = state.get("points") or {}
    state["points"] = {s: ({**pts[s], "list_read_at": read_at} if s in pts else saved[s])
                       for s in sorted(sites) if s in pts or s in saved}
    state["points_joined_at"] = at
    state["points_list_count"] = M.permit_count(path)
    return {"used": True, "list_read_at": read_at, "sites_with_point": len(state["points"]), "sites": len(sites)}


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, get=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    began = time.monotonic()
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    ops_path = Path(_arg(argv, "--operations") or OPERATIONS_PATH)
    vio_path = Path(_arg(argv, "--violations") or VIOLATIONS_PATH)
    rows_file = _arg(argv, "--rows")
    no_docs = "--no-documents" in argv or bool(rows_file)
    try:
        state = read_json(state_path, {}) or {}
    except ValueError:
        state = {}
    state.pop("linked_in_read", None)            # links are opened only from the rows read in this run (rule 1)
    ds = state.setdefault("dataset", {})
    counter, pacer, errors, note, tally = Requests(MAX_REQUESTS), Pacer(), [], "not due", None
    try:
        if rows_file:
            rows = json.loads(Path(rows_file).read_text(encoding="utf-8"))
            check_rows(rows, len(rows) if isinstance(rows, list) else -1)
            if not rows:
                raise ReadFailed("the saved answer holds no rows")
            stats = fold(state, rows, at)
            ds.update(rows_updated_at="saved file", read_at=at, checked_at=at, count=len(rows), stats=stats)
            ds.pop("last_failure", None)
            note = "read (saved file)"
        else:
            due_check = _hours_since(ds.get("checked_at"), at) >= CHECK_H
            updated = ds.get("rows_updated_at")
            if due_check:
                ds["checked_at"] = at
                updated = check_description(get_json(META_URL, None, counter, pacer, get))
            pending = not no_docs and any(_due(i, at) for i in (state.get("inspections") or {}).values()
                                          if not i.get("gone_at"))
            barred = (state.get("barrier") or {}).get("until", "") > at
            if (due_check and updated != ds.get("rows_updated_at")) or not state.get("inspections") or \
                    (pending and not barred):
                read = read_dataset(counter, pacer, get)
                stats = fold(state, read["rows"], at)
                ds.update(rows_updated_at=updated, read_at=at, count=read["count"], stats=stats)
                note = f"read, rows updated {updated}"
            elif due_check:
                note = f"unchanged, rows updated {updated}"
            ds.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError, BudgetSpent) as e:
        note = "failed"
        errors.append(f"data set: {error_text(e)}")
        ds["last_failure"] = {"at": at, "reason": error_text(e)}
        state.pop("linked_in_read", None)
    if not no_docs and state.get("linked_in_read"):
        sess = session if session is not None else requests.Session()
        deadline = began + DOCS_WALL_S
        tally = read_documents(state, at, counter, pacer, deadline, sess, save=lambda: write_json(state_path, state))
    b = state.get("barrier") or {}
    if b.get("until", "") > at:
        errors.append(f"MDE's document host: {b['kind']} ({b['words']}) on {b['at'][:16]}Z; no document is asked "
                      f"for until {b['until'][:16]}Z")
    index = violation_index(vio_path)
    if index is not None:
        state["violations"] = index
        state["violations_read_at"] = at
    points_note = join_points(state, ops_path, at)
    state.pop("linked_in_read", None)
    write_json(state_path, state)
    recs, counts = records(state, at)
    ins_all = state.get("inspections") or {}
    files = [r for i in ins_all.values() for r in (i.get("reports") or {}).values()]
    meta = {"registry_ids": [SOURCE_ID], "url": ROWS_URL, "page": DATASET_PAGE, "requests": counter.made,
            "request_budget": MAX_REQUESTS, "seconds": round(time.monotonic() - began, 1),
            "data_set": {"note": note, **{k: v for k, v in ds.items() if k != "stats"}},
            "read_counts": ds.get("stats"), "records": len(recs), "agency_records": len(recs),
            "reports": {"run": tally, "inspections": len(ins_all),
                        "lists_read": sum(1 for i in ins_all.values() if i.get("list") is not None),
                        "files_read": sum(1 for r in files if r.get("text_read")),
                        "scans": sum(1 for r in files if r.get("text_read") and is_scan(r)),
                        "files_failed": sum(1 for r in files if not r.get("text_read")),
                        "list_beyond_first_page": sum(1 for i in ins_all.values()
                                                      if (i.get("list") or {}).get("total", 0)
                                                      > (i.get("list") or {}).get("shown", 0)),
                        "barrier": state.get("barrier")},
            "left_out": public_counts(counts["left_out"], LEFT_OUT_WORDS),
            "same_inspection": counts["same_inspection"], "same_visit": counts["same_visit"],
            "undecided": sorted(UNDECIDED), "by_hand": sorted(FOUND_BY_HAND),
            "by_hand_changed": counts["by_hand_changed"],
            "undecided_changed": counts["undecided_changed"], "by_year": counts["by_year"],
            "water_reached": counts["water_reached"], "with_start": counts["with_start"],
            "with_permit_list_point": counts["with_permit_list_point"], "permit_list": points_note,
            "violations_read_at": state.get("violations_read_at"), "time_reading": TIME_NOTE,
            "errors": errors[:5],
            "cadence": f"the data set's description once in {CHECK_H} hours (1 request); its count and rows when it "
                       "changes or documents are due (2 requests); each new inspection's document list and PDF "
                       "files, one request a second"}
    if not state.get("inspections"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    left = (tally or {}).get("left")
    print(f"{SOURCE_ID}: data set {note}; {len(recs)} records; {counter.made} requests"
          + (f"; documents: {tally['lists_read']} lists, {tally['files_read']} files read, {left} inspections left"
             f"{', stopped: ' + tally['stopped'] if tally['stopped'] else ''}" if tally else ""))
    return 0 if state.get("inspections") else 1


if __name__ == "__main__":
    sys.exit(main())
