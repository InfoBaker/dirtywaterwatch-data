"""Wisconsin DNR's spill records whose substance is manure, as reported farm waste releases:
data/build/events/wi-dnr-brrts-manure-spills.json (closed spill activities) and
data/build/events/wi-dnr-open-spills-manure.json (open spill incidents).

Sources (both public, no sign-in; Wis. Stat. 292.11 requires the person who possesses or controls a hazardous
substance that is discharged to report it to DNR at once, and DNR records each report)
  1. wi-dnr-brrts-manure-spills: DNR's BRRTS database of remediation and redevelopment activities, in its quarterly
     bulk ZIP (https://apps.dnr.wi.gov/rrbotw/sp-bulk-data-download, "This file is updated every three months"; 36 MB
     on 2026-12-21, Update Date 12/1/2026 8:40:18 AM), and each activity's page
     (/rrbotw/botw-activity-detail?dsn=<detail_seq_no>). The ZIP holds tab-delimited members joined on detail_seq_no;
     read here: substances.txt, facility-activity.txt, spilldetails.txt, impacts.txt, who.txt (never actions.txt,
     195 MB). The activities kept are those with a substances.txt line whose substance_desc is "Manure" (the file's one
     spelling): 1,607 on 2026-12-21, all spill activities DNR has closed (the file holds closed spills only); 64
     whose spill occurred before BACKFILL_FROM (2000-01-01) are left out and counted in meta.left_out_before, by year.
  2. wi-dnr-open-spills-manure: DNR's list of open spill incidents (SERTS), "open incidents currently being
     investigated and evaluated" (https://apps.dnr.wi.gov/rrbotw/sp-openspillincidents), as the CSV the page gives for a
     POST of sender=download_csv: SERTS ID, Incident Date, County, Municipality, Substance(s), Cause, Spill Coordinator.
     The rows kept are those whose Substance(s) list names Manure (17 of 278 on 2026-12-21). No point, no water, no
     quantity, no operation name. "Once a spill has closed it is available on BRRTS Database."
  The live BRRTS search (botw-search, Activity Type 350, Substance 31), the only place a spill closed since the last
  quarterly file is listed, answers only within a session kept across a redirect; it is not read, so a closed spill
  appears with the next quarterly file (one to five months after it happened).

Reading the bulk file
  A member is read as a stream of physical lines split at CRLF only, decoded as Windows-1252 (Latin-1 for a line
  holding a byte Windows-1252 leaves undefined). A free-text field holds CRLF line breaks of its own: a record is the
  line that starts with its key fields (RECORD_START) and the lines after it until the next such line (spilldetails.txt:
  46,846 records in 105,718 physical lines; read row by row, a record broke into "short rows"). No field is quoted, and
  quote marks inside a field are text. A record with fewer fields than the header has the rest empty (_shape "short");
  one with more (a tab inside a free-text field, 46 spilldetails records, 4 of them manure) keeps the free-text span
  unsplit in _unsplit (FREE_SPAN) and its other fields by place; such a spilldetails record counts as no spill details
  from the file (its fields cannot be told apart): the record keeps it in raw.spill and its page is queued as one with
  no spilldetails row. substances.txt is streamed twice (the manure activities' keys, then only their rows), and every
  other member once, filtered to those keys, so a row of another substance is never held. Before anything is folded
  each member read is checked (check_members): a member whose header changed, a ZIP without a member read, a member
  with no records (empty or only a header), one with fewer than half the records the last good read counted, one whose
  rows cover fewer than half the manure activities saved from it, or a file holding fewer than half the manure
  activities already saved, is a failed read: the saved records stay and the reason is kept (meta.bulk.last_failure,
  meta.errors). An activity the newest file no longer holds keeps its record (raw._not_in_file_since).

What a run costs (meta.requests counts each request, a proxy tier or redirect hop of the shared transport included)
  - The bulk page (one GET) once in BULK_CHECK_H (20) hours, counted from each attempt (bulk.checked_at), so a page
    that fails is tried again after the interval, never each hour; the ZIP (one GET, 36 MB) only when the page's Update
    Date differs from the saved one or none is saved: about four times a year. Its body is held to MAX_ZIP_BYTES as it
    is received (a stated Content-Length over the limit is refused before reading; a body that passes it is dropped).
  - The open list: one POST each run.
  - Activity pages: one per activity never read whose file has no spilldetails row (8 on 2026-12-21) or a row whose
    fields cannot be told apart (a tab inside a free-text field: 4 manure records), or whose spill began within
    RECENT_DAYS (400) days of the run, newest first, at most PAGE_BUDGET (30) a run (89 on 2026-12-21: the
    first three runs; then the 20 to 25 manure spills each quarterly file adds); a closed activity's page is read once.
    A page that fails waits 1, 2, 4, 8, then 24 hours, and after MAX_READ_FAILURES (5) the record keeps the file's
    fields (meta.not_reread). The rest of the history is built from the file alone; raw.fields_from says which fields
    came from the file and which from the page. Page reads stop after WALL_S seconds.
  So a normal hourly run makes 1 request (the open list), a daily one 2, and a run after a new quarterly file 33 (the
  page, the ZIP, the list and 30 pages). Everything goes through the shared transport (common.http_get and
  http_fallback) but the list's POST, sent directly.

Records (event_type farm_release, status "unknown", no end; authority Wisconsin DNR)
  Closed activities (event id wi-dnr-brrts-manure-spills:<detail_seq_no>), one per activity:
  - Times (America/Chicago): started_at the page's Spill Occurred ("2026-04-11 1515") where the page was read and gives
    one, else the file's incident_time (raw.started_basis "occurred"); reported_at the page's Spill Reported, else
    the file's reported_time. The file writes these as dates at midnight ("4/11/2026 00:00:00": time_precision day)
    where the page gives the clock. With no reported time, the day DNR was notified (the activity's Start Date) is reported_at, at day precision
    (raw.reported_basis); a spill with no occurred time has no start. The activity's End Date is the day DNR closed the
    case (raw.case_closed), never ended_at. A clock is read by the Iowa readers' helper (ia_dnr_focomp.local_time) and
    its rule: a clock the spring change skips keeps the standard offset as typed, a clock the fall change repeats is
    the first one. A page clock of 0000 is a date too: DNR writes midnight where no time was entered and the page
    prints the same stored value, so it cannot be told from an empty clock and is not asserted (the value stays in
    raw).
  - Point: ll_lat_dd_amt and ll_long_dd_amt as the file gives them (WGS84, as the page labels them), else the page's.
  - material every substance line as written ("Manure; Dairy Products"); the manure line's amount and unit give
    farm.quantity_as_written as written whenever the file gives an amount ("2000 Gal", "25 Ton", "300 lb", "100-200
    Gal"), volume_gal when the unit is Gal and the amount a number above zero (none from a range or text),
    volume_text the amount in words for Gal, Ton and lb.
  - County and municipality as written (raw.county "Kewaunee County", raw.municipality), raw.state WI.
  - The SERTS ID (raw.serts_id): the page's SERTS Spill ID, else the one the file's activity comment carries ("***
    AUTO-POPULATED FROM SERTS ID: 20261118NE31-1 ***", on every manure activity from 2019 on).
  - Parties (who.txt: the responsible party, DNR's project manager and file contact, with addresses and e-mail), the
    page's fields and the file's rows: in raw, as the source gives them.
  Open incidents (event id wi-dnr-open-spills-manure:<SERTS ID>), one per row: started_at the Incident Date at day
  precision (raw.started_basis "incident"); "UNKNOWN" gives no start and no other time (raw.date_note): the record
  is listed and colours nothing. No point: raw.county and raw.municipality as written place it. A row the list no longer shows keeps its record
  (raw._off_list_since; raw._last_seen_in_source the last read that listed it): leaving the list is never an end.
  When exactly one closed activity carries the SERTS ID of an open row (the page's, or the file's activity comment,
  compared as written with its trailing "+" or "*"), the open row's record is duplicate_of the activity's, whichever
  was seen first: it stays listed with its source and colours nothing. An ID two closed activities carry ties it to
  neither (meta serts_ids_on_several_activities). Date, county and
  municipality alone never tie two records.

The farm block (by fixed rules, never a model)
  - record_kind agency_record: DNR's own record of a spill reported to it. material_as_written "Manure".
    facility_as_written the activity name as DNR wrote it ("BAUDHUINS GRANDVIEW DAIRY LLC SPILL", "RURAL AREA  SPILL").
    cause_as_written the spill cause and the type of location as written (file: spill_cause, spill_source_desc; page:
    the description of the cause, the type of location). An open row: its Cause.
  - animal by the Iowa reader's animal_of (ingest/ia_dnr_focomp_spills.py): the material, then each description in
    order (an animal word that qualifies the waste or the operation), then the responsible party's name (who.txt
    "Responsible Party"), then the activity's name ("WINDMILL DAIRY LLC SPILL" -> cattle); the basis names the field.
    An open row: "not stated".
  - fish_kill true when a description states one ("TWELVE TROUT DECEASED TROUT WERE COLLECTED" [599457], "APPROX 350
    DECEASED FISH COLLECTED" [599935]) with no negation before, inside or after it in its clause, no answer of "no" or
    "none" after it and no hedge in its clause (FISH_KILL: "FISH KILL WAS NOT OBSERVED", "FISH KILL: NO" are never
    true); false only when the source plainly denies one ("NO
    FISH KILL"), as the Iowa reader's fish_kill is the source's own Fish Kill box (fish_kill_of); else absent: no
    impact code names a fish kill, and a record that says nothing of fish, or says only that none was seen ("DEAD FISH
    WERE NOT FOUND"), says nothing.
  - water_reached, in this order:
    1. an impacts.txt row "Surface Water Contamination" with potential_flag "N" (actual): yes, quoted as the file codes
       it ("Impact: Surface Water Contamination; impact comment: LITTLE WOLF RIVER") [599127];
    2. the coded Type of Location "Surface Water (Lake/Harbor/Marina/River/Stream/Pond/Wetlnd)" (the file's
       spill_source_desc, else the page's Type of Location): yes, quoted as the source codes it ("Type of Location:
       Surface Water (Lake/Harbor/Marina/River/Stream/Pond/Wetlnd)") [599457], read exactly as the Iowa reader reads
       its medium "Surface Water" (its rule 0, through its water_reached): the code wins over a narrative's denial of
       a named water ("MANURE DID NOT REACH MUD CREEK": yes), and a narrative's plain denial of water in general ("NO
       SURFACE WATER IMPACTED") against the code leaves the answer not stated, never no (its rule 8), both quoted in
       raw._water_words;
    3. a Surface Water Contamination row with potential_flag "Y" only (potential): "not stated", the code quoted in
       raw._water_words [598621];
    4. otherwise the descriptions (the page's where it was read and gives one, else the file's spill_comment,
       spill_cause, resource_damage_comment and impact comments; then the cleanup, the source comment and the activity
       comment),
       read by the Iowa reader's clause rules, imported unchanged: entry, denial, hedge, another material, conduit and
       drain entry (its module docstring has each rule with examples). "NO SURFACE WATER IMPACTED" [599037] and "THE
       MANURE HAD NOT IMPACTED SANDER’S CREEK" [599751] are no; "MANURE HAD FLOWED ... INTO WHITE CREEK" [599457] is
       yes; "NO IMPACTS TO WATERWAYS AS EVERYTHING WAS CONTAINED ON THE ROAD" [600327] is no (rule 2's "no impact(s)
       to <water>"), "NO KNOWN IMPACTS TO WATERWAYS" is not stated.
    An open row is always "not stated". waterbody_text: the named water a Surface Water row's comment gives ("BRANCH
    RIVER" [598893]; "UNNAMED CREEK" names none), then the named waters the descriptions say were or may have been
    reached, as written. drain_entered_words: the clauses that say the waste entered a tile intake, tile line, drain
    tile or storm drain (Iowa's drain rule), never beside a no.
  - Texts in capitals: nearly every Wisconsin description is written in capitals. Iowa's rules find a named water by
    its capitals, so such a text is read through a copy in lower case in which a kind of water and the one to four
    words before it are capitalised (normalise_caps, NAME_STOP); every quote and water name is then mapped back to the
    source's own words. A text in mixed case is read as it is.

Run from pipeline/: python -m ingest.wi_dnr_spills [--at ISO] [--budget N] [--state PATH] [--out-brrts PATH]
    [--out-open PATH] [--raw-dir DIR] [--bulk-file ZIP --bulk-page HTML] [--open-file CSV]
    [--detail-file DSN=page.html ...]
  The --bulk-*, --open-file and --detail-file options read saved files instead of the network (tests, replays).
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import sys
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp as F
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests

SOURCE_BRRTS = "wi-dnr-brrts-manure-spills"
SOURCE_OPEN = "wi-dnr-open-spills-manure"
BASE = "https://apps.dnr.wi.gov/rrbotw"
BULK_PAGE = BASE + "/sp-bulk-data-download"
BULK_NAME = "wdnr-brrts-data.zip"
BULK_URL = BASE + "/download-document?docSeqNo=0&bulkDownload=wdnr-brrts-data.zip&sender=bulkData"
DETAIL_URL = BASE + "/botw-activity-detail?dsn={dsn}"
OPEN_URL = BASE + "/sp-openspillincidents"
STATE_PATH = BUILD_DIR / "wi-dnr-spills-state.json"
TZ_NAME = "America/Chicago"
AUTHORITY = "Wisconsin Department of Natural Resources, spill records"
MANURE = "Manure"
PAGE_BUDGET = 30            # detail pages a run, never more, whatever the queue holds
RECENT_DAYS = 400           # an activity that began this many days before the run has its detail page read
BULK_CHECK_H = 20           # the bulk file's page is read once in this many hours (a daily check on an hourly run)
BACKFILL_FROM = "2000-01-01"
PAUSE_S = 1.0               # between two requests to the host
WALL_S = 420                # page reads stop after this many seconds of the run
MAX_READ_FAILURES = 5       # a detail page that fails this many times is left to the file's fields (not_reread)
MAX_ZIP_BYTES = 80_000_000  # a bulk answer larger than this is refused (the file was 36 MB on 2026-12-21)

# ---------------------------------------------------------------- the bulk file
# the members read, and the first fields of each record: a physical line that starts with them starts a record; any
# other line continues the record before it (a free-text field holds line breaks, written as CRLF like the records')
MEMBER_DIR = "wdnr-brrts-data/"
_DSN, _DATE_T = r"\d+", r"(?:\d{1,2}/\d{1,2}/\d{4} \d{2}:\d{2}:\d{2})?"
RECORD_START = {
    "substances.txt": re.compile(rf"^{_DSN}\t"),
    "facility-activity.txt": re.compile(rf"^\d*\t{_DSN}\t\d+\t"),
    "spilldetails.txt": re.compile(rf"^{_DSN}\t\d*\t{_DATE_T}\t{_DATE_T}\t"),
    "impacts.txt": re.compile(rf"^{_DSN}\t\d*\t"),
    "who.txt": re.compile(rf"^{_DSN}\t[YN]?\t"),
}
# the header each member must carry (a changed header is a failed read, never fields read by the wrong name)
MEMBER_FIELDS = {
    "substances.txt": ["detail_seq_no", "substance_desc", "spill_released_amt", "spill_released_unit_code"],
    "impacts.txt": ["detail_seq_no", "impact_code", "impact_desc", "impact_comment", "potential_flag"],
    "who.txt": ["detail_seq_no", "org_flag", "role_desc", "full_name", "address_1", "address_2", "city", "state_abbr",
                "postal_code", "composite_address", "country_name", "email"],
    "spilldetails.txt": ["detail_seq_no", "spill_seq_no", "incident_time", "reported_time", "spill_file_no",
                         "physical_char_code", "physical_char_desc", "physical_color", "physical_odor", "spill_cause",
                         "spill_source_code", "spill_source_desc", "spill_source_comment", "resource_damage_flag",
                         "resource_damage_comment", "spill_comment", "dnr_notif_immediate_flag", "dnr_investigator"],
}
# the activity fields a record needs (the member has 55; any others are kept as read)
ACTIVITY_NEEDS = ("site_id", "detail_seq_no", "act_code", "activity_type", "address", "muni", "county_name",
                  "activity_name", "activity_display_number", "start_date", "end_date", "location_name",
                  "activity_comment", "status", "juris", "plss", "geo_located_flag", "ll_lat_dd_amt", "ll_long_dd_amt",
                  "activity_detail_address", "region")
# a record with more fields than the header (a tab inside a free-text field): the fields before the first free-text
# field and after the last are read by place; those between are kept together, unsplit (raw._unsplit), never guessed
FREE_SPAN = {"spilldetails.txt": (9, 16), "facility-activity.txt": (4, 25), "who.txt": (3, 12),
             "impacts.txt": (3, 4), "substances.txt": (1, 4)}


def _decode(b: bytes) -> str:
    """A line of the bulk file: Windows-1252 (the file's curly quotes and bullets, bytes 0x80 to 0x9f), else Latin-1
    for a line holding a byte Windows-1252 leaves undefined; every byte is kept either way."""
    try:
        return b.decode("cp1252")
    except UnicodeDecodeError:
        return b.decode("latin-1")


def _lines(stream, chunk: int = 1 << 20):
    """The physical lines of a member, split at CRLF only (a bare LF or CR inside a field stays in the field)."""
    buf = b""
    while True:
        data = stream.read(chunk)
        if not data:
            break
        buf += data
        *done, buf = buf.split(b"\r\n")
        for line in done:
            yield _decode(line)
    if buf:
        yield _decode(buf)


def member_records(stream, name: str, keep=None, stats: dict | None = None):
    """The records of one member, as dicts, streamed: a record is a line that starts as RECORD_START says, with the
    lines that follow it until the next such line (joined by CRLF, as the file wrote them). keep(dsn) -> bool filters by
    detail_seq_no before a record is split. A record with fewer fields than the header has the missing ones empty
    (_shape "short"); one with more keeps the free-text span unsplit (_shape "long", FREE_SPAN). Quotes are text
    (the file quotes nothing). ValueError when the header is not the expected one."""
    stats = stats if stats is not None else {}
    it = _lines(stream)
    head = next(it, "").split("\t")
    want = MEMBER_FIELDS.get(name)
    if want and head != want:
        raise ValueError(f"the bulk file's {name} has other columns: a changed file, not read")
    if name == "facility-activity.txt" and any(k not in head for k in ACTIVITY_NEEDS):
        raise ValueError("the bulk file's facility-activity.txt lacks a needed column: a changed file, not read")
    start = RECORD_START[name]
    dsn_at = head.index("detail_seq_no")

    def emit(rec: str):
        f = rec.split("\t")
        stats["seen"] = stats.get("seen", 0) + 1           # every record of the member, kept or not
        if len(f) <= dsn_at or (keep is not None and not keep(f[dsn_at])):
            return None
        stats["records"] = stats.get("records", 0) + 1
        out = {}
        if len(f) == len(head):
            out = dict(zip(head, f))
        elif len(f) < len(head):
            out = dict(zip(head, f + [""] * (len(head) - len(f))))
            out["_shape"] = "short"
            stats["short"] = stats.get("short", 0) + 1
        else:
            a, b = FREE_SPAN[name]
            tail = len(head) - b
            out = dict(zip(head[:a], f[:a]))
            out.update(dict(zip(head[b:], f[len(f) - tail:])) if tail else {})
            out.update({k: "" for k in head[a:b]})
            out["_unsplit"] = "\t".join(f[a:len(f) - tail])
            out["_shape"] = "long"
            stats["long"] = stats.get("long", 0) + 1
        return out

    cur = None
    for line in it:
        if start.match(line):
            if cur is not None:
                r = emit(cur)
                if r is not None:
                    yield r
            cur = line
        elif cur is not None:
            cur += "\r\n" + line
            stats["joined_lines"] = stats.get("joined_lines", 0) + 1
        else:
            stats["stray_lines"] = stats.get("stray_lines", 0) + 1
    if cur is not None:
        r = emit(cur)
        if r is not None:
            yield r


def read_bulk(source) -> tuple[dict, dict]:
    """({detail_seq_no: activity}, stats) of the bulk ZIP (a path or bytes): the activities with a substance line
    "Manure", each {activity, spill (or None), substances, impacts, who}. The members are read as streams, filtered to
    those activities; actions.txt is never opened. ValueError when the file is not the expected ZIP."""
    try:
        z = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source)
    except zipfile.BadZipFile as e:
        raise ValueError("the bulk download is not a ZIP file") from e
    names = set(z.namelist())
    for m in ("substances.txt", "facility-activity.txt", "spilldetails.txt", "impacts.txt", "who.txt"):
        if MEMBER_DIR + m not in names:
            raise ValueError(f"the bulk file has no {m}: a changed file, not read")
    stats: dict = {}
    # substances.txt twice, streamed: the manure activities' keys first (nothing else kept), then only their rows
    keys: set[str] = set()
    with z.open(MEMBER_DIR + "substances.txt") as f:
        for r in member_records(f, "substances.txt", None, {}):
            if (r.get("substance_desc") or "").strip() == MANURE:
                keys.add(r["detail_seq_no"])
    subs: dict[str, list] = {}
    st = stats.setdefault("substances.txt", {})
    with z.open(MEMBER_DIR + "substances.txt") as f:
        for r in member_records(f, "substances.txt", keys.__contains__, st):
            subs.setdefault(r["detail_seq_no"], []).append(r)
    out = {k: {"activity": None, "spill": None, "substances": subs.get(k, []), "impacts": [], "who": []}
           for k in keys}
    for m in ("facility-activity.txt", "spilldetails.txt", "impacts.txt", "who.txt"):
        st = stats.setdefault(m, {})
        with z.open(MEMBER_DIR + m) as f:
            for r in member_records(f, m, keys.__contains__, st):
                a = out[r["detail_seq_no"]]
                if m == "facility-activity.txt":
                    a["activity"] = {k: v for k, v in r.items() if k in ACTIVITY_NEEDS or k.startswith("_")}
                elif m == "spilldetails.txt":
                    if a["spill"] is not None:
                        st["second_row"] = st.get("second_row", 0) + 1
                    a["spill"] = a["spill"] or r
                else:
                    a["impacts" if m == "impacts.txt" else "who"].append(r)
    stats["manure_activities"] = len(out)
    stats["no_activity_row"] = sorted((k for k, a in out.items() if a["activity"] is None), key=int)
    stats["no_spilldetails_row"] = len([k for k, a in out.items() if a["spill"] is None])
    stats["members"] = {i.filename: [i.file_size, "%04d-%02d-%02d %02d:%02d" % i.date_time[:5]]
                        for i in z.infolist() if not i.is_dir()}
    return {k: a for k, a in out.items() if a["activity"] is not None}, stats


# the bulk page's table: Update Date | Name | Size (MB) | File
BULK_ROW = re.compile(r"<tr\b[^>]*>\s*<td\b[^>]*>([^<]*)</td>\s*<td\b[^>]*>\s*" + re.escape(BULK_NAME) +
                      r"\s*</td>\s*<td\b[^>]*>([^<]*)</td>", re.I)


def bulk_update_date(page: str) -> dict:
    """{update_date, size_mb} of the bulk page's row for the ZIP ("12/1/2026 8:40:18 AM", "34.7"); ValueError when the
    page has no such row or its date cannot be read."""
    m = BULK_ROW.search(page or "")
    if not m:
        raise ValueError("the bulk download page has no row for the BRRTS file")
    when = html.unescape(m.group(1)).strip()
    try:
        datetime.strptime(when, "%m/%d/%Y %I:%M:%S %p")
    except ValueError as e:
        raise ValueError("the bulk download page's Update Date cannot be read") from e
    return {"update_date": when, "size_mb": html.unescape(m.group(2)).strip()}


# ---------------------------------------------------------------- the detail page

DETAIL_INPUTS = {"activity_type": "ActivityType", "status": "Status", "jurisdiction": "JurisdictionDisplayName",
                 "region": "RegionName", "county": "CountyName", "location_name": "LocationName",
                 "address": "Address", "municipality": "MunicipalityName", "plss": "PLSS", "lat": "Latitude",
                 "lon": "Longitude", "start_date": "DisplayStartDate", "end_date": "DisplayEndDate",
                 "serts_id": "SpillDetail.SpillId", "occurred": "SpillDetail.SpillOccurredDateTime",
                 "reported": "SpillDetail.SpillReportedDateTime",
                 "location_type": "SpillDetail.SpillSourceDescription", "cause": "SpillDetail.CauseDescription"}
DETAIL_TEXTAREAS = {"incident": "SpillDetail.IncidentComment", "cause_comment": "SpillDetail.CauseComment",
                    "impact": "SpillDetail.ImpactCauseDescription", "cleanup": "SpillDetail.CleanupComment"}
# the controls a page must carry for its fields to count as a read; a page that lacks one is a failed read (each
# narrative control among them: a page without its description of the cause never stands in for the file's)
DETAIL_REQUIRED_INPUTS = ("ActivityType", "Status", "Latitude", "Longitude", "DisplayStartDate", "SpillDetail.SpillId",
                          "SpillDetail.SpillOccurredDateTime", "SpillDetail.SpillReportedDateTime")
DETAIL_REQUIRED_TEXTAREAS = tuple(DETAIL_TEXTAREAS.values())
# the page's descriptions, kept in raw.narrative with their labels (not twice)
PAGE_TEXTS = ("incident", "cause_comment", "impact", "cleanup")
SUBSTANCE_HEAD = ["Reported Substance(s)", "Comments", "Type", "Amt Released", "Units"]


def _clean(s) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


def _input(page: str, name: str) -> str | None:
    """The value of the input named name, as the page gives it (None when the input or its value is missing)."""
    tag = re.search(rf'<input\b[^>]*\bname="{re.escape(name)}"[^>]*>', page)
    if not tag:
        return None
    v = re.search(r'(?<![\w-])value="([^"]*)"', tag.group(0))
    return html.unescape(v.group(1)) if v else None


def _textarea(page: str, name: str) -> str | None:
    m = re.search(rf'<textarea\b[^>]*\bname="{re.escape(name)}"[^>]*>(.*?)</textarea>', page, re.S)
    if not m:
        return None
    # the form writes a line break after the opening tag; the text's own lines are kept
    return html.unescape(re.sub(r"^\r?\n", "", m.group(1))).strip()


def parse_detail(page: str) -> dict:
    """A BRRTS activity page's fields as DNR shows them; ValueError when it is not an activity page or a control it
    must carry is missing (DETAIL_REQUIRED), or its substance table is not the expected one."""
    page = page or ""
    head = re.search(r"\b(\d{2}-\d{2}-(\d+))\s+([^<]*)</", page)
    if not head or "Spill Details" not in page:
        raise ValueError("not a BRRTS spill activity page")
    missing = [n for n in DETAIL_REQUIRED_INPUTS if _input(page, n) is None] + \
        [n for n in DETAIL_REQUIRED_TEXTAREAS if _textarea(page, n) is None]
    if missing:
        raise ValueError(f"the activity page lacks {', '.join(missing)}: a partial read, the earlier fields are kept")
    out = {"activity_display_number": head.group(1), "dsn": head.group(2), "activity_name": _clean(head.group(3))}
    out.update({k: _input(page, n) for k, n in DETAIL_INPUTS.items()})
    out.update({k: _textarea(page, n) for k, n in DETAIL_TEXTAREAS.items()})
    t = re.search(r"<th\b[^>]*>\s*Reported Substance\(s\)\s*</th>(.*?)</table>", page, re.S | re.I)
    if not t:
        raise ValueError("the activity page has no substance table: a partial read, the earlier fields are kept")
    table = t.group(0)
    cols = [_clean(x) for x in re.findall(r"<th\b[^>]*>(.*?)</th>", table, re.S | re.I)]
    if cols != SUBSTANCE_HEAD:
        raise ValueError(f"the activity page's substance table has other columns: {cols}")
    subs = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table.split("</thead>", 1)[-1], re.S | re.I):
        tds = [_clean(x) for x in re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)]
        if not tds:
            continue
        if len(tds) != len(SUBSTANCE_HEAD):
            raise ValueError("a substance row the reader cannot read")
        subs.append(dict(zip(("substance", "comments", "type", "amount", "unit"), tds)))
    out["substances"] = subs
    spec = re.search(r"<b>\s*Program Specialist\s*</b>.*?<a\b[^>]*>([^<]*)</a>.*?mailTo:([^?\"]+)", page, re.S | re.I)
    out["program_specialist"] = {"name": _clean(spec.group(1)), "email": spec.group(2).strip()} if spec else None
    return out


# ---------------------------------------------------------------- the open list

OPEN_HEAD = ["SERTS ID", "Incident Date", "County", "Municipality", "Substance(s)", "Cause", "Spill Coordinator"]
SERTS_ID = re.compile(r"^\d{8}[A-Z]{2}\d{2}-\d+[+*]?$")   # "20261005NE24-2+" as DNR writes some


def substances_of(text: str | None) -> list[str]:
    return [s.strip() for s in str(text or "").split(",") if s.strip()]


def parse_open(text: str) -> list[dict]:
    """The open list's rows (the CSV DNR gives for sender=download_csv, quoted fields), parsed strictly; ValueError,
    before any saved row is touched, when its header is missing or its columns differ, when the export does not end
    with a line end after its last record or ends inside a quoted field or a quote is out of place (csv strict mode),
    or when a row has another shape. Every row is returned;
    the caller keeps those whose substances name Manure."""
    text = (text or "").lstrip("﻿")
    if not text.endswith("\n"):
        # DNR's export ends each record, the last included, with a line end: a text without one was cut short
        raise ValueError("the open spill list ends inside a record: a cut file, not read")
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as e:
        raise ValueError("the open spill list is not a whole CSV (a quote out of place or a field cut short): not read") from e
    if not rows or [c.strip() for c in rows[0]] != OPEN_HEAD:
        raise ValueError("the open spill list has other columns: a changed file, not read")
    out = []
    for r in rows[1:]:
        if not any(c.strip() for c in r):
            continue
        if len(r) != len(OPEN_HEAD):
            raise ValueError("an open spill row the reader cannot read")
        d = dict(zip(OPEN_HEAD, (c.strip() for c in r)))
        if not SERTS_ID.match(d["SERTS ID"]):
            raise ValueError("an open spill row without a SERTS ID the reader can read")
        out.append(d)
    return out


def manure_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if MANURE in substances_of(r.get("Substance(s)"))]


# ---------------------------------------------------------------- times

# Clock times are read by the Iowa readers' helper (ingest/ia_dnr_focomp.py local_time) and its documented rule, never
# a second one: Central time; a clock the spring change skips ("2026-03-08 0230") keeps the standard offset as typed
# (-06:00), a clock the fall change repeats ("2026-11-01 0130") is the first one (-05:00).
# A clock of midnight is a date (precision "day"), in the file ("4/11/2026 00:00:00") and on the page ("2026-07-15
# 0000") alike: DNR's file writes midnight where no time was entered and the page prints the same stored value, so a
# clock of 0000 cannot be told from an empty one; a spill timed at midnight exactly is rarer than an empty time, and is
# not asserted. A clock that is not a time ("2460", "9999", letters) is no clock either: the valid date is read at day
# precision. The value as written stays in raw (raw.spill, raw.page).


def _clock(hh: str, mm: str, ss: str = "00") -> str | None:
    """"HH:MM" of a clock that is a time of day other than midnight (hours 00 to 23, minutes and seconds 00 to 59);
    None for midnight or a clock that is not a time ("2460", "9999"): the date alone is then read, at day precision."""
    if not (hh.isdigit() and mm.isdigit() and ss.isdigit()):
        return None
    h, m, sec = int(hh), int(mm), int(ss)
    if h > 23 or m > 59 or sec > 59 or (h, m, sec) == (0, 0, 0):
        return None
    return f"{hh}:{mm}"


def file_time(v: str | None) -> tuple[str | None, str | None]:
    """(ISO in Central time, precision) of the file's "M/D/YYYY HH:MM:SS" by F.local_time; a time of 00:00:00, or a
    clock that is not a time, gives the date, precision "day" (the comment above)."""
    m = re.fullmatch(r"(\d{1,2}/\d{1,2}/\d{4})(?:\s+(.*))?", (v or "").strip())
    if not m:
        return None, None
    c = re.fullmatch(r"(\d{2}):(\d{2}):(\d{2})", (m.group(2) or "").strip())
    return F.local_time(m.group(1), _clock(*c.groups()) if c else None)


def page_time(v: str | None) -> tuple[str | None, str | None]:
    """(ISO in Central time, precision) of the page's "YYYY-MM-DD HHMM" by F.local_time; 0000, no clock or a clock that
    is not a time ("2460", "9999", letters) gives the date, precision "day" (the comment above)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:\s+(.*))?", (v or "").strip())
    if not m:
        return None, None
    c = re.fullmatch(r"(\d{2}):?(\d{2})", (m.group(4) or "").strip())
    return F.local_time(f"{m.group(2)}/{m.group(3)}/{m.group(1)}", _clock(*c.groups()) if c else None)


def day_time(v: str | None) -> tuple[str | None, str | None]:
    """(ISO in Central time, "day") of a date "YYYY-MM-DD", by F.local_time."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", (v or "").strip())
    if not m:
        return None, None
    return F.local_time(f"{m.group(2)}/{m.group(3)}/{m.group(1)}", None)


# ---------------------------------------------------------------- the state

def began_day(a: dict) -> str | None:
    """The day a saved activity's spill occurred ("YYYY-MM-DD"): the page's Spill Occurred, else the file's
    incident_time, else the day DNR was notified (start_date)."""
    page = a.get("page") or {}
    t, _ = page_time(page.get("occurred"))
    if not t:
        t, _ = file_time(((a.get("file") or {}).get("spill") or {}).get("incident_time"))
    if t:
        return t[:10]
    d = ((a.get("file") or {}).get("activity") or {}).get("start_date") or ""
    return d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else None


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _days_before(day: str | None, at: str) -> float:
    if not day:
        return float("inf")
    return (datetime.fromisoformat(at.replace("Z", "+00:00")).date() - datetime.fromisoformat(day).date()).days


def retry_wait_h(failures: int) -> float:
    """Hours a failed page waits before it is tried again: 1, 2, 4, 8, then 24."""
    return float(min(2 ** max(failures - 1, 0), 24))


# the members a fold needs, and the part of a saved activity each one fills
MEMBER_PART = {"facility-activity.txt": "activity", "spilldetails.txt": "spill", "substances.txt": "substances",
               "impacts.txt": "impacts", "who.txt": "who"}


def check_members(state: dict, keep: dict, stats: dict) -> None:
    """ValueError (the saved records stay) unless each needed member is plausible: it holds records (a member that is
    empty or only a header is refused), it holds at least half the records the last good read counted (stats "seen"),
    its rows cover at least half the manure activities whose saved fields came from it, and, for the activities both
    the saved state and the file hold, it gives at least half the rows saved from it (the saved records themselves are
    the count when the state holds none: 15 impact rows saved and 6 in the file is a short file)."""
    prev = ((state.get("bulk") or {}).get("stats") or {})
    acts = state.get("activities") or {}
    saved = [a["file"] for a in acts.values() if a.get("file")]
    both = [k for k in keep if (acts.get(k) or {}).get("file")]

    def rows(f: dict, part: str) -> int:
        v = f.get(part)
        return len(v) if isinstance(v, list) else int(bool(v))
    for m, part in MEMBER_PART.items():
        seen = int((stats.get(m) or {}).get("seen") or 0)
        if not seen:
            raise ValueError(f"the bulk file's {m} holds no records: a damaged file, the saved records stay")
        before = int((prev.get(m) or {}).get("seen") or 0)
        if before and seen * 2 < before:
            raise ValueError(f"the bulk file's {m} holds {seen} records where the last read held {before}: a short "
                             "file, the saved records stay")
        had = sum(1 for f in saved if f.get(part))
        has = sum(1 for a in keep.values() if a.get(part))
        if had and has * 2 < had:
            raise ValueError(f"the bulk file's {m} has rows for {has} manure spills where {had} are saved: a short "
                             "file, the saved records stay")
        had_rows = sum(rows(acts[k]["file"], part) for k in both)
        has_rows = sum(rows(keep[k], part) for k in both)
        if had_rows and has_rows * 2 < had_rows:
            raise ValueError(f"the bulk file's {m} gives {has_rows} rows for the saved manure spills where {had_rows} "
                             "are saved: a short file, the saved records stay")


def fold_bulk(state: dict, acts: dict, stats: dict, update: dict, at: str) -> None:
    """Merge a bulk file's manure activities into state: each activity whose spill occurred on or after BACKFILL_FROM
    takes the file's rows (its page fields stay); an activity saved before that the file no longer holds keeps its
    record (left_file_at). The activities left out by date are counted in state["bulk"]["left_out"]. ValueError,
    before anything is folded, when the file holds fewer than half the activities already saved from a file or a
    member fails check_members (a short or damaged file is a failed read)."""
    saved = state.setdefault("activities", {})
    known = [k for k, a in saved.items() if a.get("file")]
    keep, early = {}, {}
    for k, a in acts.items():
        day = began_day({"file": a})
        if day and day < BACKFILL_FROM:
            y = day[:4]
            early[y] = early.get(y, 0) + 1
            continue
        keep[k] = a
    if known and len(keep) * 2 < len(known):
        raise ValueError(f"the bulk file holds {len(keep)} manure spills where {len(known)} are saved: a short file, "
                         "the saved records stay")
    check_members(state, keep, stats)
    for k, a in keep.items():
        r = saved.setdefault(k, {})
        r["file"] = a
        r["file_update"] = update.get("update_date")
        r.pop("left_file_at", None)
    for k, r in saved.items():
        if r.get("file") and k not in keep and not r.get("left_file_at"):
            r["left_file_at"] = at
    prev = {k: v for k, v in (state.get("bulk") or {}).items() if k != "last_failure"}
    state["bulk"] = {**prev, **update, "read_at": at,
                     "stats": {k: v for k, v in stats.items() if k != "no_activity_row"},
                     "left_out": {"before": BACKFILL_FROM, "by_year": dict(sorted(early.items())),
                                  "count": sum(early.values())}}


def fold_open(state: dict, rows: list[dict], at: str) -> int:
    """Merge the open list's manure rows into state: a row is saved under its SERTS ID with the first and last time it
    was listed; a saved row the list no longer shows keeps its record (off_list_since: leaving the list is not an
    end). Returns the rows new to the state."""
    saved = state.setdefault("open", {})
    added, seen = 0, set()
    for row in rows:
        sid = row["SERTS ID"]
        seen.add(sid)
        cur = saved.get(sid)
        if cur is None:
            saved[sid] = {"row": row, "first_listed_at": at, "last_listed_at": at}
            added += 1
            continue
        cur["row"] = row
        cur["last_listed_at"] = at
        cur.pop("off_list_since", None)
    for sid, r in saved.items():
        if sid not in seen and not r.get("off_list_since"):
            r["off_list_since"] = at
    return added


def pages_to_read(state: dict, at: str, budget: int) -> list[str]:
    """[detail_seq_no], at most budget, newest spill first: the activities never read whose file has no spilldetails
    row, or one whose fields cannot be told apart (_shape "long"), or whose spill began within RECENT_DAYS days of the
    run; a page that failed waits retry_wait_h before it is
    tried again, and one that failed MAX_READ_FAILURES times is left to the file's fields (not_reread)."""
    out = []
    for k, r in (state.get("activities") or {}).items():
        if r.get("page_read_at") or r.get("not_reread") or not r.get("file"):
            continue
        if r.get("failures") and _hours_since(r.get("failed_at"), at) < retry_wait_h(int(r["failures"])):
            continue
        day = began_day(r)
        spill = r["file"].get("spill")
        if spill is None or spill.get("_shape") == "long" or _days_before(day, at) <= RECENT_DAYS:
            out.append((day or "", int(k), k))
    out.sort(reverse=True)
    return [k for _, _, k in out[:max(budget, 0)]]


def note_failure(r: dict, at: str) -> None:
    r["failures"] = int(r.get("failures") or 0) + 1
    r["failed_at"] = at
    if r["failures"] >= MAX_READ_FAILURES:
        r["not_reread"] = at


def note_success(r: dict) -> None:
    for k in ("failures", "failed_at", "not_reread"):
        r.pop(k, None)


# ---------------------------------------------------------------- the network

def get_text(url: str, counter: Requests) -> str:
    """A page by the shared transport (common.http_get and its fallback), counted: one request is taken before it is
    sent and the transport takes one for each further request (a proxy tier, a redirect hop)."""
    time.sleep(PAUSE_S)
    counter.take()
    r = http_get(url, get=requests.get, source_id=SOURCE_BRRTS, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    return r.text


def bounded_get(url: str, **kwargs):
    """A GET whose body is held to MAX_ZIP_BYTES while it is received: a stated Content-Length over the limit is
    refused before any of the body is read; otherwise the body is read in pieces and dropped (the connection closed)
    once it passes the limit. ValueError either way. The shared transport may replay it through its proxy tiers (a
    GET), which keep their own byte caps."""
    r = requests.get(url, **{**kwargs, "stream": True})
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_ZIP_BYTES:
        r.close()
        raise ValueError(f"the bulk download states {stated} bytes, over the limit of {MAX_ZIP_BYTES}: not read")
    body = bytearray()
    for piece in r.iter_content(1 << 20):
        body += piece
        if len(body) > MAX_ZIP_BYTES:
            r.close()
            raise ValueError(f"the bulk download passed the limit of {MAX_ZIP_BYTES} bytes: dropped")
    r._content, r._content_consumed = bytes(body), True
    return r


bounded_get.http_method = "GET"


def get_bulk(counter: Requests) -> bytes:
    """The bulk ZIP by the shared transport, counted as get_text, its body held to MAX_ZIP_BYTES as it is received
    (bounded_get); ValueError when it is not a ZIP or is larger than MAX_ZIP_BYTES."""
    time.sleep(PAUSE_S)
    counter.take()
    r = http_get(BULK_URL, get=bounded_get, source_id=SOURCE_BRRTS, headers=HEADERS, timeout=(20, 600),
                 request_budget=counter)
    r.raise_for_status()
    body = r.content
    if len(body) > MAX_ZIP_BYTES or not body.startswith(b"PK"):
        raise ValueError("the bulk download is not the expected ZIP file")
    return body


def post_open(counter: Requests, session=None) -> str:
    """The open list as CSV: one POST (sender=download_csv), counted; a redirect is a failed read."""
    time.sleep(PAUSE_S)
    counter.take()
    r = (session or requests).post(OPEN_URL, data={"sender": "download_csv"}, headers={**HEADERS, "Referer": OPEN_URL},
                                   timeout=(20, 120), allow_redirects=False)
    if r.is_redirect:
        raise ValueError("the open spill list answered with a redirect, not the CSV")
    r.raise_for_status()
    r.encoding = r.encoding or "utf-8"
    return r.text


# ---------------------------------------------------------------- texts in capitals
# the reading copy of a text in capitals and the restore of the source's own words are the shared rules' (ingest/
# ia_dnr_focomp_spills.py, "Texts in capitals"); their names stay importable here
NAME_KIND, NAME_GAP, NAME_STOP = S.NAME_KIND, S.NAME_GAP, S.NAME_STOP
caps_text, normalise_caps, _restore, _restore_names = S.caps_text, S.normalise_caps, S._restore, S._restore_names


# ---------------------------------------------------------------- the record's rules

FISH_KILL = re.compile(r"\bfish\s*-?\s*kills?\b|\b(?:dead|deceased|killed)\s+(?:[\w-]+\s+){0,2}?(?:fish|trout|minnows?|"
                       r"suckers?|bass|carp|perch|chubs?|shiners?)\b|\b(?:fish|trout|minnows?)\s+(?:[\w-]+\s+){0,2}?"
                       r"(?:dead|deceased|killed)\b", re.I)
SURFACE_WATER = "Surface Water Contamination"
NOT_PROVIDED = re.compile(r"^\s*(?:not\s+provided|n/?a|none)?\s*\.?\s*$", re.I)
SERTS_IN_COMMENT = re.compile(r"AUTO-POPULATED FROM SERTS ID:\s*(\d{8}[A-Z]{2}\d{2}-\d+[+*]?)")


def _unwrap(t: str | None) -> str:
    """A file text without the stray pair of double quotes the file wraps some in ('" 4/11/26 - ... "')."""
    t = str(t or "").strip()
    if len(t) >= 2 and t.startswith('"') and t.endswith('"'):
        t = t[1:-1].strip()
    return t


def _page_or_file(page_text: str | None, file_text: str | None) -> str:
    """The page's text when it gives one (not empty, not "NOT PROVIDED"), else the file's."""
    t = str(page_text or "").strip()
    return t if t and not NOT_PROVIDED.match(t) else _unwrap(file_text)


def narratives(r: dict) -> list[tuple[str, str]]:
    """[(label, text)] the record's own words in order: the description of the incident, of the cause, of the
    environmental impact, each impact comment, of the cleanup, of the source, and the activity comment: the detail
    page's text where the page was read and gives one, else the file's (a page never discards a file text it does not
    replace); empty, "NOT PROVIDED" and repeated texts left out."""
    f = r.get("file") or {}
    s, a, p = f.get("spill") or {}, f.get("activity") or {}, r.get("page") or {}
    pairs = [("the description of the incident", _page_or_file(p.get("incident"), s.get("spill_comment"))),
             ("the description of the cause", _page_or_file(p.get("cause_comment"), s.get("spill_cause"))),
             ("the description of the environmental impact", p.get("impact") if p else None),
             ("the description of the environmental impact", _unwrap(s.get("resource_damage_comment")))]
    pairs += [("an impact comment", _unwrap(i.get("impact_comment"))) for i in f.get("impacts") or []]
    pairs += [("the description of the cleanup", p.get("cleanup") if p else None),
              ("the description of the source", _unwrap(s.get("spill_source_comment"))),
              ("the activity comment", _unwrap(a.get("activity_comment")))]
    out, seen = [], set()
    for label, t in pairs:
        t = str(t or "").replace("\r\n", "\n").strip()
        key = re.sub(r"\s+", " ", t).lower()
        if not t or NOT_PROVIDED.match(t) or key in seen:
            continue
        seen.add(key)
        out.append((label, t))
    return out


# a plain denial of a fish kill (FISH_KILL), the source's own no: "NO FISH KILL", "THERE WAS NO FISH KILL", "NO DEAD
# FISH", "NO FISH WERE KILLED", "DID NOT RESULT IN A FISH KILL" (before it), "FISH WERE NOT KILLED" (inside it), "FISH
# KILL DID NOT OCCUR" (after it)
FISH_DENIED_BEFORE = re.compile(r"(?:\b(?:no|none)\s+(?:(?:a|any|the)\s+)?|(?:\bdid\s*n[o']?t|\bdoes\s*n[o']?t|"
                                r"\bwas\s+not|\bwere\s+not|\bhas\s+not|\bhave\s+not|\bhad\s+not|\bnever)\s+"
                                r"(?:result(?:ed)?\s+in|cause[ds]?|lead\s+to)\s+(?:(?:a|an|any)\s+)?)$", re.I)
FISH_DENIED_IN = re.compile(r"\b(?:not|never)\b|n't", re.I)
FISH_DENIED_AFTER = re.compile(r"^\s*(?:was|were|did|has|have|had)\s*(?:not|n't|never)\s+(?:been\s+)?"
                               r"(?:occur(?:red)?|happen(?:ed)?)\b", re.I)
# a field-style answer after the phrase: "FISH KILL: NO", "FISH KILL OBSERVATIONS: NONE", "FISH KILL - NONE OBSERVED"
FISH_ANSWER_NO = re.compile(r"^\s*(?:[A-Za-z]+\s*){0,2}?[:\-\u2013\u2014]+\s*(?:no|none|nil|n/?a)\b", re.I)


def fish_kill_of(texts: list[str]) -> bool | None:
    """The fish kill the descriptions state, by fixed words (FISH_KILL), never a model: True when a clause states one
    ("TWELVE TROUT DECEASED TROUT WERE COLLECTED", "APPROX 350 DECEASED FISH COLLECTED") with no negation before it,
    inside it or after it in its clause and no hedge in its clause ("FISH KILL WAS NOT OBSERVED", "DEAD FISH WERE NOT
    FOUND", "MAY HAVE KILLED FISH" are never true); False when no clause states one and a clause plainly denies one
    (FISH_DENIED_*, FISH_ANSWER_NO: "NO FISH KILL", "FISH KILL DID NOT OCCUR", "FISH KILL: NO"), with no hedge, no purpose and no statement of what was
    or was not observed in its clause (the shared rules' HEDGE, PURPOSE and OBSERVED: "FISH KILL WAS NOT OBSERVED", "DEAD
    FISH WERE NOT FOUND", "NO FISH KILL WAS OBSERVED" say what was seen, not what happened); else None (absent: the
    file codes no fish kill). As the Iowa reader's fish_kill is its page's own Fish Kill box, true or false as the
    source marks it, so here: false only where the source itself says there was none; a stated kill anywhere wins."""
    denied = False
    for t in texts:
        for c in S.clauses(t):
            for p in S.parts(c):
                if S.HEDGE.search(p):
                    continue
                for m in FISH_KILL.finditer(p):
                    before, inside, after = p[:m.start()], m.group(0), p[m.end():]
                    if not (S.NEGATION.search(before) or FISH_DENIED_IN.search(inside) or FISH_DENIED_IN.search(after)
                            or FISH_ANSWER_NO.search(after)):
                        return True
                    if S.OBSERVED.search(p) or S.PURPOSE.search(p):
                        continue
                    if FISH_DENIED_BEFORE.search(before) or FISH_DENIED_IN.search(inside) or \
                            FISH_DENIED_AFTER.search(after) or FISH_ANSWER_NO.search(after):
                        denied = True
    return False if denied else None


def impacts_of(r: dict) -> tuple[list[dict], list[dict]]:
    """(actual, potential): the file's Surface Water Contamination impact rows, potential_flag "N" (actual) and "Y"
    (potential)."""
    imp = [i for i in (r.get("file") or {}).get("impacts") or [] if (i.get("impact_desc") or "").strip() == SURFACE_WATER]
    return ([i for i in imp if (i.get("potential_flag") or "").strip().upper() == "N"],
            [i for i in imp if (i.get("potential_flag") or "").strip().upper() == "Y"])


SURFACE_LOCATION = re.compile(r"^\s*surface\s+water\b", re.I)


def surface_location(r: dict) -> str | None:
    """The coded Type of Location as the source writes it when it is "Surface Water (Lake/Harbor/Marina/River/Stream/
    Pond/Wetlnd)": the file's spill_source_desc, else the page's Type of Location; else None."""
    s, p = ((r.get("file") or {}).get("spill") or {}), (r.get("page") or {})
    for v in (s.get("spill_source_desc"), p.get("location_type")):
        v = (v or "").strip()
        if v and SURFACE_LOCATION.match(v):
            return v
    return None


def _impact_name(rows: list[dict]) -> list[str]:
    """The water names the Surface Water rows' own comments give ("BRANCH RIVER", "GENEVA LAKE"), as written: a
    comment that is a named water and nothing else ("UNNAMED CREEK" names none)."""
    out = []
    for i in rows:
        t = _unwrap(i.get("impact_comment"))
        n = normalise_caps(t)
        m = S.NAMED_CASE.fullmatch(n.strip()) if n.strip() else None
        name = S._named(m.group(0)) if m else None
        if name:
            out.append(_restore_names(name, [(n, t)]))
    return out


def _join_names(first: list[str], more: str | None) -> str | None:
    """'; '-joined names, each once (compared without regard to case or spacing), the impact comment's first."""
    out, seen = [], set()
    for n in first + (more.split("; ") if more else []):
        k = re.sub(r"\s+", " ", n).strip().lower()
        if k and k not in seen:
            seen.add(k)
            out.append(n.strip())
    return "; ".join(out) or None


def water_answer(r: dict) -> dict:
    """{answer, words, waterbody_text, hedged_words, rule, drain_words} for a saved activity, by fixed rules, never a
    model (module docstring): a Surface Water Contamination impact marked actual is yes; a Type of Location "Surface
    Water (...)" is yes as Iowa's medium is; a Surface Water impact marked potential only, not stated; otherwise the narratives by Iowa's clause rules (water_reached), read through their reading copies."""
    texts = narratives(r)
    pairs = [(normalise_caps(t), t) for _, t in texts]
    norm = [n for n, _ in pairs]
    sentences = [(a, b) for n, o in pairs for a, b in zip(S.clauses(n), S.clauses(o))]
    w = S.water_reached([], norm)
    said = {k: _restore(w.get(k), sentences) for k in ("words", "hedged_words")}
    names = _restore_names(w.get("waterbody_text"), pairs)
    actual, potential = impacts_of(r)
    drain = S.drain_entered(norm)
    drain = _restore(drain, sentences)
    if actual:
        named = _impact_name(actual)
        names_all = _join_names(named, names if w["answer"] != "no" else None)
        words = "; ".join(["Impact: Surface Water Contamination"] +
                          [f"impact comment: {_unwrap(i.get('impact_comment'))}" for i in actual
                           if _unwrap(i.get("impact_comment"))])
        if w["answer"] == "yes" and said["words"]:
            words += ". " + said["words"]
        out = {"answer": "yes", "words": words, "waterbody_text": names_all, "rule": "impact code, actual"}
        if w["answer"] != "yes":
            out["hedged_words"] = said["words"] or said["hedged_words"]
        return {**out, "drain_words": drain}
    loc = surface_location(r)
    if loc:
        # the coded Type of Location, read as Iowa's medium "Surface Water" (its rule 0): yes, unless a narrative
        # plainly denies water in general, which leaves it not stated, never no (Iowa's rule 8)
        tag = f"Type of Location: {loc}"
        wl = S.water_reached([{"medium": "Surface Water", "farm": True}], norm)
        named = _impact_name(potential)
        names_all = _join_names(named, _restore_names(wl.get("waterbody_text"), pairs))
        if wl["answer"] == "yes":
            words = _restore(wl["words"], sentences).replace("Medium: Surface Water", tag, 1)
            return {"answer": "yes", "words": words, "waterbody_text": names_all, "rule": "type of location",
                    "drain_words": drain}
        said = _restore(wl.get("hedged_words"), sentences) or ""
        said = said.replace("Medium: Surface Water", tag, 1) if said else tag
        if potential:
            said = "Impact: Surface Water Contamination, marked potential; " + said
        return {"answer": "not stated", "words": None, "waterbody_text": names_all, "rule": "type of location",
                "hedged_words": said, "drain_words": drain}
    if potential:
        named = _impact_name(potential)
        names_all = _join_names(named, names if w["answer"] != "no" else None)
        return {"answer": "not stated", "words": None, "waterbody_text": names_all, "rule": "impact code, potential",
                "hedged_words": "; ".join(["Impact: Surface Water Contamination, marked potential"] +
                                          ([said["words"] or said["hedged_words"]]
                                           if said["words"] or said["hedged_words"] else [])),
                "drain_words": drain}
    return {"answer": w["answer"], "words": said["words"], "waterbody_text": names,
            "hedged_words": said["hedged_words"], "rule": "narrative" if w["answer"] != "not stated" or
            said["hedged_words"] else "none", "drain_words": drain if w["answer"] != "no" else None}


def animal_from(material: str | None, party: str | None, facility: str | None,
                texts: list[tuple[str, str]]) -> tuple[str, str | None]:
    """(animal, basis) by Iowa's animal_of, never a model: the material, then each narrative in order (an animal word
    that qualifies the waste or the operation), then the responsible party's name, then the activity's name; the basis
    names the Wisconsin field it came from."""
    a, b = S.animal_of(material, None, None, [])
    if a != "not stated":
        return a, b
    for label, t in texts:
        a, b = S.animal_of(None, None, None, [normalise_caps(t)])
        if a != "not stated":
            quoted = re.findall(r'"([^"]*)"', b or "")
            orig = _restore_names("; ".join(quoted), [(normalise_caps(t), t)]) if quoted else None
            words = ", ".join(f'"{q}"' for q in (orig.split("; ") if orig else quoted))
            return a, f"{label}: {words}"
    a, b = S.animal_of(None, party, facility, [])
    if b:
        b = b.replace("the site's name", "the activity's name", 1)
    return a, b


# ---------------------------------------------------------------- the records

UNIT_WORDS = {"gal": ("gallon", "gallons"), "lb": ("pound", "pounds"), "ton": ("ton", "tons")}


def _amount(v: str | None) -> float | None:
    t = str(v or "").replace(",", "").strip()
    return float(t) if re.fullmatch(r"\d+(?:\.\d+)?", t) else None


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the manure lines: quantity_as_written the amount and unit as
    the file gives them whenever it gives an amount ("2000 Gal", "25 Ton", "300 lb", "100-200 Gal"), whether or not a
    number can be read from it; volume_gal the amount when every line is a number in Gal above zero (never from a range
    or text: "100-200 Gal" gives none); volume_text the amount in words for Gal, Ton and lb when every line is a number;
    an amount of 0 or blank is not given."""
    written = []
    for m in lines:
        t, u = (m.get("spill_released_amt") or "").strip(), (m.get("spill_released_unit_code") or "").strip()
        q = _amount(t)
        if not t or (q is not None and q <= 0):
            continue
        written.append((t, u, q))
    if not written:
        return {}
    out = {"quantity_as_written": "; ".join(" ".join(x for x in (t, u) if x) for t, u, _ in written)}
    if any(q is None for _, _, q in written):
        return out
    units = {u.lower() for _, u, _ in written}
    total = sum(q for _, _, q in written) if len(units) == 1 else None
    unit = written[0][1].lower() if total is not None else ""

    def say(q, u):
        w = UNIT_WORDS.get(u.lower())
        if not w:
            return None
        n = f"{q:,.2f}".rstrip("0").rstrip(".")
        return f"{n} {w[0] if q == 1 else w[1]}"
    if total is not None and unit == "gal":
        out["volume_gal"] = total
    text = say(total, unit) if total is not None and UNIT_WORDS.get(unit) else \
        "; ".join(x for x in (say(q, u) for _, u, q in written) if x)
    if text:
        out["volume_text"] = text
    return out


def serts_of(r: dict) -> tuple[str | None, str | None]:
    """(SERTS ID, basis) of a saved activity: the detail page's SERTS Spill ID, else the ID the file's activity comment
    carries ("*** AUTO-POPULATED FROM SERTS ID: 20261118NE31-1 ***"), as written (a trailing + or * kept, as the open
    list writes it too: "20261005NE24-2+"); else (None, None)."""
    p = (r.get("page") or {}).get("serts_id") or ""
    if SERTS_ID.match(p.strip()):
        return p.strip(), "the activity page's SERTS Spill ID"
    m = SERTS_IN_COMMENT.search(((r.get("file") or {}).get("activity") or {}).get("activity_comment") or "")
    if m:
        return m.group(1), "the activity comment in DNR's bulk file"
    return None, None


def brrts_record(dsn: str, r: dict, at: str) -> dict:
    """The farm_release record of a saved BRRTS activity (module docstring)."""
    f = r["file"]
    a, s, p = f.get("activity") or {}, f.get("spill") or {}, r.get("page") or {}
    occ = page_time(p.get("occurred")) if p else (None, None)
    took = {}
    if occ[0]:
        took["started_at"] = "page"
    else:
        occ = file_time(s.get("incident_time"))
        took["started_at"] = "file" if occ[0] else None
    rep = page_time(p.get("reported")) if p else (None, None)
    if rep[0]:
        took["reported_at"] = "page"
    else:
        rep = file_time(s.get("reported_time"))
        took["reported_at"] = "file" if rep[0] else None
    reported_basis = None
    if not rep[0]:
        rep = day_time(a.get("start_date"))
        if rep[0]:
            took["reported_at"] = "file start_date"
            reported_basis = "the day DNR was notified (the activity's Start Date): the record gives no reported time"
    lines = [m for m in f.get("substances") or [] if (m.get("substance_desc") or "").strip() == MANURE]
    q = quantity(lines)
    texts = narratives(r)
    w = water_answer(r)
    who = f.get("who") or []
    party = next((x.get("full_name") for x in who if (x.get("role_desc") or "").strip() == "Responsible Party"
                  and (x.get("full_name") or "").strip()), None)
    facility = (a.get("activity_name") or p.get("activity_name") or "").strip() or None
    animal, basis = animal_from(MANURE, party, facility, texts)
    cause = [x for x in ((s.get("spill_cause") or "").strip() or (p.get("cause_comment") or "").strip(),
                         (s.get("spill_source_desc") or "").strip() or (p.get("location_type") or "").strip()) if x]
    farm = {"record_kind": "agency_record", "material_as_written": MANURE, "animal": animal,
            "water_reached": w["answer"]}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if cause:
        farm["cause_as_written"] = "; ".join(_unwrap(x) for x in cause)
    if facility:
        farm["facility_as_written"] = facility
    fish = fish_kill_of([t for _, t in texts])
    if fish is not None:
        farm["fish_kill"] = fish
    lat, lon = _amount_signed(a.get("ll_lat_dd_amt")), _amount_signed(a.get("ll_long_dd_amt"))
    point_from = "file"
    if lat is None or lon is None:
        lat, lon, point_from = _amount_signed(p.get("lat")), _amount_signed(p.get("lon")), "page"
        if lat is None or lon is None:
            lat = lon = point_from = None
    serts, serts_basis = serts_of(r)
    county = (a.get("county_name") or "").strip() or (p.get("county") or "").strip().title() or None
    raw = {"activity_display_number": a.get("activity_display_number"), "detail_seq_no": dsn,
           "serts_id": serts, "serts_id_basis": serts_basis,
           "county": f"{county} County" if county else None, "municipality": (a.get("muni") or "").strip() or None,
           "state": "WI", "address": (a.get("address") or "").strip() or None,
           "location_name": (a.get("location_name") or "").strip() or None,
           "location_detail": (a.get("activity_detail_address") or "").strip() or None, "plss": a.get("plss") or None,
           "region": a.get("region") or None,
           "point_basis": "the activity's latitude and longitude as DNR gives them (WGS84, per the activity page)"
           if point_from else None,
           "activity": a, "spill": s or None, "substances": f.get("substances") or [], "impacts": f.get("impacts") or [],
           "parties": who,
           "page": {k: v for k, v in p.items() if k not in PAGE_TEXTS} or None if p else None, "narrative": "\n\n".join(f"{lab}: {t}" for lab, t in texts) or None,
           "case_status": a.get("status") or None, "case_closed": a.get("end_date") or None,
           "fields_from": {"file": "DNR's quarterly bulk file, updated " + str(r.get("file_update") or "unknown"),
                           "page": f"the activity page, read {r['page_read_at']}" if r.get("page_read_at") else None,
                           "started_at": took.get("started_at"), "reported_at": took.get("reported_at"),
                           "point": point_from, "texts": "page" if p else "file"},
           "water_rule": w.get("rule"), "time_zone": TZ_NAME,
           "date_basis": ("Spill Occurred and Spill Reported as DNR gives them, Central time; a time of midnight in "
                          "the bulk file is a date; the activity's End Date is the day DNR closed the case, not an "
                          "end of the release"), "_read_at": r.get("page_read_at") or r.get("file_read_at") or at}
    if reported_basis:
        raw["reported_basis"] = reported_basis
    if occ[0]:
        raw["started_basis"] = "occurred"           # the source's word for the time used as the start
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the report says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if r.get("left_file_at"):
        raw["_not_in_file_since"] = r["left_file_at"]
    started, sp = occ
    return event(source_id=SOURCE_BRRTS, source_record_id=dsn, event_type="farm_release", status="unknown",
                   waterbody_text=w.get("waterbody_text"), lat=lat, lon=lon, coord_source="source" if lat else None,
                   started_at=started, ended_at=None, time_precision=sp if started else rep[1], reported_at=rep[0],
                   published_at=None, source_updated_at=None, fetched_at=r.get("page_read_at") or at,
                   material="; ".join((m.get("substance_desc") or "").strip() for m in f.get("substances") or []
                                      if (m.get("substance_desc") or "").strip()) or MANURE,
                   volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"), estimate_flag="unknown",
                   authority=AUTHORITY, source_url=DETAIL_URL.format(dsn=dsn), raw=raw, parse_error=None, farm=farm)


def _amount_signed(v) -> float | None:
    t = str(v or "").strip()
    return float(t) if re.fullmatch(r"-?\d+(?:\.\d+)?", t) and float(t) != 0 else None


def open_record(sid: str, r: dict, at: str, duplicate_of: str | None) -> dict:
    """The farm_release record of an open spill incident (module docstring): no point, no water, no quantity."""
    row = r["row"]
    when = (row.get("Incident Date") or "").strip()
    started, sp = day_time(when)
    subs = substances_of(row.get("Substance(s)"))
    farm = {"record_kind": "agency_record", "material_as_written": MANURE, "animal": "not stated",
            "water_reached": "not stated"}
    if (row.get("Cause") or "").strip():
        farm["cause_as_written"] = row["Cause"].strip()
    county = (row.get("County") or "").strip()
    raw = {"serts_id": sid, "county": f"{county} County" if county else None,
           "municipality": (row.get("Municipality") or "").strip() or None, "state": "WI",
           "incident_date_as_written": when or None, "substances": subs, "cause": row.get("Cause") or None,
           "spill_coordinator": row.get("Spill Coordinator") or None, "row": row,
           "first_listed_at": r.get("first_listed_at"), "_last_seen_in_source": r.get("last_listed_at"),
           "time_zone": TZ_NAME,
           "date_basis": "Incident Date as the open list gives it, a date; the list gives no time and no end",
           "_read_at": r.get("last_listed_at") or at}
    if started:
        raw["started_basis"] = "incident"           # the open list's word: its Incident Date
    if not started:
        raw["date_note"] = f'the list gives the Incident Date as "{when}": the record has no start'
    if r.get("off_list_since"):
        raw["_off_list_since"] = r["off_list_since"]
    if duplicate_of:
        raw["duplicate_basis"] = "the closed BRRTS activity carries this SERTS ID"
    return event(source_id=SOURCE_OPEN, source_record_id=sid, event_type="farm_release", status="unknown",
                   waterbody_text=None, lat=None, lon=None, coord_source=None, started_at=started, ended_at=None,
                   time_precision=sp, reported_at=None, published_at=None, source_updated_at=None,
                   fetched_at=r.get("last_listed_at") or at, material=", ".join(subs) or MANURE, volume_gal=None,
                   volume_text=None, estimate_flag="unknown", authority=AUTHORITY, source_url=OPEN_URL, raw=raw,
                   parse_error=None, farm=farm, duplicate_of=duplicate_of)


def records(state: dict, at: str) -> tuple[list[dict], list[dict], dict]:
    """(BRRTS records, open records, counts): one record per saved activity and per saved open row; an open row whose
    SERTS ID exactly one BRRTS record carries is that record's duplicate (duplicate_of), whenever either was first
    seen. The ID is compared as written, its trailing "+" or "*" included ("20261005NE24-2+" is not "20261005NE24-2").
    An ID that two or more closed activities carry ties the open row to none of them (counts.serts_on_several)."""
    brrts, by_serts, counts = [], {}, {"tied": 0, "serts_on_several": 0}
    for dsn, r in sorted((state.get("activities") or {}).items(), key=lambda kv: int(kv[0])):
        if not r.get("file"):
            continue
        rec = brrts_record(dsn, r, at)
        brrts.append(rec)
        if rec["raw"].get("serts_id"):
            by_serts.setdefault(rec["raw"]["serts_id"], []).append(rec["event_id"])
    counts["serts_on_several"] = sum(1 for v in by_serts.values() if len(v) > 1)
    opens = []
    for sid, r in sorted((state.get("open") or {}).items()):
        ids = by_serts.get(sid) or []
        dup = ids[0] if len(ids) == 1 else None
        counts["tied"] += bool(dup)
        opens.append(open_record(sid, r, at, dup))
    return brrts, opens, counts


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _pairs(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("=")
            out[k] = v
    return out


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_brrts = Path(_arg(argv, "--out-brrts") or EVENTS_DIR / f"{SOURCE_BRRTS}.json")
    out_open = Path(_arg(argv, "--out-open") or EVENTS_DIR / f"{SOURCE_OPEN}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_BRRTS)
    bulk_file, bulk_page = _arg(argv, "--bulk-file"), _arg(argv, "--bulk-page")
    open_file, detail_files = _arg(argv, "--open-file"), _pairs(argv, "--detail-file")
    offline = bool(bulk_file or bulk_page or open_file or detail_files)
    state = read_json(state_path, {}) or {}
    t0 = time.monotonic()
    counter, errors, open_errors = Requests(None), [], []
    # 1. the bulk file: its page once in BULK_CHECK_H hours, the ZIP when the Update Date changed or none is saved
    bulk = state.setdefault("bulk", {})
    bulk_note, bulk_ok = "not due", True
    try:
        if offline:
            if bulk_file:
                update = bulk_update_date(Path(bulk_page).read_text(encoding="utf-8")) if bulk_page else \
                    {"update_date": "saved file"}
                acts, stats = read_bulk(bulk_file)
                fold_bulk(state, acts, stats, update, at)
                bulk_note = "read (saved file)"
        elif _hours_since(bulk.get("checked_at"), at) >= BULK_CHECK_H:
            bulk["checked_at"] = at             # the attempt: a page that fails is tried again after the interval
            update = bulk_update_date(get_text(BULK_PAGE, counter))
            if update["update_date"] != bulk.get("update_date") or not bulk.get("read_at"):
                acts, stats = read_bulk(get_bulk(counter))
                fold_bulk(state, acts, stats, update, at)
                bulk_note = f"read, Update Date {update['update_date']}"
            else:
                bulk_note = f"unchanged, Update Date {update['update_date']}"
                bulk.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError) as e:
        bulk_ok = False
        bulk_note = "failed"
        errors.append(f"bulk file: {error_text(e)}")
        state.setdefault("bulk", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    # 2. the open list: one POST a run
    open_ok, open_rows, added = True, [], 0
    if not offline or open_file:
        try:
            text = Path(open_file).read_text(encoding="utf-8") if open_file else post_open(counter, session)
            open_rows = manure_rows(parse_open(text))
            added = fold_open(state, open_rows, at)
            state.setdefault("listing", {})["open_read_at"] = at
        except (requests.RequestException, ValueError, OSError) as e:
            open_ok = False
            open_errors.append(f"open list: {error_text(e)}")
    # 3. detail pages: at most the budget, newest first
    budget = min(int(_arg(argv, "--budget") or PAGE_BUDGET), PAGE_BUDGET)
    acts_state = state.setdefault("activities", {})
    todo = [k for k in detail_files if k in acts_state] if offline else pages_to_read(state, at, budget)
    read, failed, saved = 0, 0, []
    for dsn in todo:
        if not offline and time.monotonic() - t0 > WALL_S:
            errors.append(f"activity {dsn}: not read this run (time limit), queued")
            break
        r = acts_state[dsn]
        try:
            page = Path(detail_files[dsn]).read_text(encoding="utf-8") if offline else \
                get_text(DETAIL_URL.format(dsn=dsn), counter)
            fields = parse_detail(page)
            if fields["dsn"] != dsn:
                raise ValueError(f"the page is activity {fields['dsn']}, not {dsn}")
            r.update(page=fields, page_read_at=at)
            note_success(r)
            saved.append({"detail_seq_no": dsn, **fields})
            read += 1
        except (requests.RequestException, ValueError, OSError) as e:
            note_failure(r, at)
            failed += 1
            errors.append(f"activity {dsn}: {error_text(e)}")
    if saved and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "pages": saved}, indent=1))
    write_json(state_path, state)
    brrts, opens, counts = records(state, at)
    acts_saved = state.get("activities") or {}
    queued = len(pages_to_read(state, at, 10 ** 6)) if not offline else None
    meta = {"registry_ids": [SOURCE_BRRTS], "url": BULK_PAGE, "requests": counter.made,
            "bulk": {"note": bulk_note, **{k: v for k, v in (state.get("bulk") or {}).items() if k != "stats"}},
            "bulk_counts": (state.get("bulk") or {}).get("stats"), "activities": len(acts_saved),
            "left_out_before": (state.get("bulk") or {}).get("left_out"),
            "pages_read": read, "pages_failed": failed, "page_budget": budget, "pages_queued": queued,
            "not_reread": sorted(k for k, r in acts_saved.items() if r.get("not_reread")),
            "not_in_file": sorted(k for k, r in acts_saved.items() if r.get("left_file_at")),
            "live_search": "not read: spills closed since the last quarterly file appear with the next file",
            "backfill_from": BACKFILL_FROM, "errors": errors[:20],
            "cadence": f"the bulk page once in {BULK_CHECK_H} hours, the ZIP when its Update Date changes; "
                       f"{budget} activity pages a run, newest first"}
    meta_open = {"registry_ids": [SOURCE_OPEN], "url": OPEN_URL, "requests_open_list": 1 if not offline else 0,
                 "listed_manure_rows": len(open_rows), "new_rows": added, "rows_saved": len(state.get("open") or {}),
                 "tied_to_closed_activity": counts["tied"],
                 "serts_ids_on_several_activities": counts["serts_on_several"], "errors": open_errors[:5],
                 "cadence": "the open list each run (one POST)"}
    ok_brrts = bulk_ok and bool(acts_saved) and not errors
    if not acts_saved:
        write_events(SOURCE_BRRTS, [], ok=False, error="; ".join(errors[:5]) or "no bulk file read yet", meta=meta,
                     path=out_brrts)
    elif ok_brrts:
        write_events(SOURCE_BRRTS, brrts, meta=meta, path=out_brrts)
    else:
        write_events(SOURCE_BRRTS, brrts, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta,
                     path=out_brrts)
    if open_ok and (not offline or open_file):
        write_events(SOURCE_OPEN, opens, meta=meta_open, path=out_open)
    elif not open_ok:
        write_events(SOURCE_OPEN, opens, ok=False, partial=bool(opens), error="; ".join(open_errors), meta=meta_open,
                     path=out_open)
    print(f"{SOURCE_BRRTS}: bulk {bulk_note}; {len(brrts)} records, {read} pages read, {failed} failed; "
          f"{SOURCE_OPEN}: {len(open_rows)} manure rows listed, {len(opens)} records, {counts['tied']} tied; "
          f"{counter.made} requests")
    return 0 if (acts_saved or open_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
