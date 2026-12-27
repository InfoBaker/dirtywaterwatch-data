"""The base of the feeding-operation readers: reading, count checks, the change probe, last good and held reads.

Run (from pipeline/):  python -m operations.base run [--source SOURCE_ID] [--deadline EPOCH_SECONDS]
                       python -m operations.base run --mac --source SOURCE_ID [--minutes N] [--stop-file F]
                                                        [--parts-limit N]   (a reader read on the Mac's runner)
                       python -m operations.base pack FILE      (the state as a .tar.gz, for R2 state/operations.tar.gz)
                       python -m operations.base restore FILE   (the same archive back, every member checked first)
                       python -m operations.base pack --records FILE, restore --records FILE
                                                                (the record readers' state, R2
                                                                state/operation-records.tar.gz)
                       python -m operations.base merge-delivered --source SOURCE_ID [FILE]   (the hourly refresh:
                                                        a Mac reader's delivered read into the state, below)
                       python -m operations.base delivered-status --source SOURCE_ID   (one JSON line, below)

Readers (READERS) are modules of this package, each small: SOURCE_ID, STATE, VERSION, probe(ctx) and read(ctx, probed).
A reader maps the source's fields, statuses, animals, points and ids to records (operations/schema.py); this module
does everything else.

Reading
  Every GET goes through the pipeline's shared transport (common.http_get -> http_fallback.get): on the runner a
  connection failure or a plain 403 is retried through the proxy tiers, and a bot check is final (http_fallback's
  docstring). This module asks a request once more, RETRY_PAUSE_S (20 seconds) after it failed, only when the failure
  is the network's and not the source's answer (fetch: no_connection, timeout, connection_cut, server_error for an
  HTTP 500, 502, 503 or 504), and at most once for one address in a run; never after a 403, a 404, a 429, another
  refusal, a bot check, an answer over the size limit or a failure of content. The second request counts against
  MAX_REQUESTS like any other, and the run's log line counts the requests asked twice. EPA's permit file reader asks
  a range of its archive once more by the same rule, a cut answer from the first byte not yet received
  (operations/us_epa_icis_cafo.py). One request per page, PAUSE_S
  apart, at most MAX_REQUESTS a source (or the reader's own MAX_REQUESTS, a whole number from 1 to READER_MAX_REQUESTS,
  for a reader whose first read walks a whole archive: request_cap), each answer held to MAX_BYTES while it is
  received. Each request sends HEADERS, or the reader's own REQUEST_HEADERS (reader_headers: the Kansas Register's
  reader sends the pipeline's own user agent, common.HEADERS). A bot check ends the
  source's read for the run and is recorded as the failure (kind bot_check) with the transport's barrier note.
  - A session: fetch hands the transport the context's getter (requests.get by default), which keeps no cookie and
    opens no session at the transport. A reader of a report whose CSV is given only in the session its page opens (an
    Oracle APEX report) reads through session_context(ctx): one requests.Session for the whole read, whose cookies go
    with each direct request, and whose getter makes the transport keep, for a host listed with "session": true in
    data/residential-proxy-hosts.json, the exit and the cookies of the proxy tier that read the first page for every
    later request of the read (http_fallback's docstring). run_source ends the source's proxy sessions after each
    read, accepted or not (http_fallback.take_barriers).
  - ArcGIS layers: the layer's own count (returnCountOnly) first, then pages by resultOffset ordered by the layer's
    object-id field (the field of type esriFieldTypeOID, which is unique: oid_field reads it from the layer's
    description, or a reader names it; Iowa's OBJECTID column repeats, its OID field is uniqueID), of the layer's
    maxRecordCount. A page that comes back shorter than the rows still to read while rows remain, a repeated object
    id, or a total that differs from the stated count fails the read.
  - CSV files: the whole file, quoting strict, every row with exactly the header's cells, its rows counted (the count
    is the file's own).
  - Columns: each reader lists the columns it uses with their types (check_columns); a missing or retyped column
    fails the read. A number the source controls (maxRecordCount) is checked before use (bounded_int).
  - Failures are fixed categories in the pipeline's own words; an answer's text, or an exception's, is never stored.
  - The change probe: a source that gives a data date (ArcGIS editingInfo, CKAN's resource last_modified) is not read
    again while that date, the reader's VERSION and the last good read are unchanged and nothing is held, and its
    last whole read is less than WHOLE_READ_DAYS (28 days) old: a source is read whole at least that often, and
    whenever its last whole read is dated after the run's own clock.

Last good and held reads (data/build/operations/, not in git; R2 state/operations.tar.gz; the record readers' in
data/build/operation-records/, R2 state/operation-records.tar.gz)
  <source_id>.json is the last good read: {source_id, read_at, count, stated_count, rows_read, source_updated,
  version, operations}. A read that fails (a request, the count check, an unknown status word, a record that fails
  operations.schema.check_operation) keeps it unchanged. A read whose count is below HOLD_SHARE (nine tenths) of the
  last good count is HELD: written to <source_id>.held.json with its count, the last good kept. The next read within
  ACCEPT_SHARE (2%) of the held count is accepted; any other next read is judged afresh against the last good. When a
  read is accepted, the operation ids that left since the last good read are logged in the index with the date.
  State that cannot be read whole (a file cut short, empty or malformed; a file the index does not hold; an index
  entry whose file is missing or whose count or time disagrees with it) stops the source with the failure
  state_unreadable and writes nothing; "no state" is only a source the index has never held. One exception: a saved
  read whose records keep every rule but the last, a value that reads as a telephone number or an e-mail address
  (schema.ContactText: a read kept under an older form of that check), is set aside at load. That source's saved
  files (last good and held) are dropped from the generation, its index entry keeps no read and says
  set_aside {count}, the run's log names the source id and the count, and the source is read whole on its next run
  as if it had no last good read; set_aside goes when a read is accepted. Every other source is untouched, and the
  export finds no read of that source to list until then. Each run writes the
  whole state as a new generation beside the old one (<dir>.next), reads it back and validates it, then swaps it in;
  any failure leaves the old generation and its index as they were (state_write). pack packs only a valid generation
  and restore restores only one, whole.
  The record check once a process: every record of every saved read is checked (operations.schema.check_operation,
  or record_schema.check_records for a record reader) each time the state is loaded and each time a new generation
  is read back, and one process runs every source in turn, so a file is record-checked again only when its bytes are
  new to the process. _read_generation hashes the exact bytes of each file it reads (sha256) and hands the hashes to
  validate_generation; a file whose name and bytes were record-checked earlier in the same process (_CHECKED, which
  lives as long as the process; clear_checked empties it) is not checked record by record again. Its result is the
  one remembered for those bytes (accepted, set aside for contact text, or a record reader's read set aside out of
  its shape), so the set-aside and the index entry are the same as a full check's, and the rules the check applies
  in place (a mail-only address, a placeholder, the outside-the-box mark) are applied again whenever they changed a
  record of those bytes, and the outside-the-box mark is set again from the present box on every hit. Every check
  across the files runs on every load: each file belongs to a source of the index,
  each entry is whole, the last good and held reads are there with the counts and times the index gives, the points
  files, the set-aside bookkeeping, and each record's id and source. A file whose check raises is never remembered;
  documents not read from disk (restore, merge-delivered) are checked whole; a commit's read-back hashes the bytes it
  reads back from <dir>.next, and the memo is never filled from the bytes written or from documents in memory, so no
  generation is swapped in unless each of its files was record-checked with those exact bytes in the same process.
  index.json carries, for every source: read_at (the last whole read, the last good one's time), probed_at (the last
  time the change probe found the list unchanged, or null), last_good {read_at, count, stated_count, rows_read,
  source_updated}, held {read_at, count} or null, failure {at, kind, text, and for kind error or transport raised:
  the exception's class and place, raised_at} (the latest run's, null when it did not fail; the export copies its at
  and kind only), last_run {at, outcome (accepted, accepted_after_hold, held, unchanged, failed), and for a read:
  rows_read, stated_count, count,
  dropped, notes; requests, bytes; addresses_left_out, the operation ids whose address receives mail only and was
  left out, when there are any}, dropped and notes (the latest accepted read's rows left out by reason, and other
  counts, ADDRESS_LEFT_OUT among them) and left (departures, the latest LEFT_KEEP).
  A reader may give same_update(stored, probed) to compare the last good read's source_updated with the probe's (a
  time whose stored form changed); else the two are compared as they are. A reader of more than one data set may
  also give source_times ({data set: its own update time}) from its probe and in its ReadResult: the last good read
  keeps them (an optional key of a read's file, DOC_OPTIONAL), and the list is unchanged only when every data
  set's own time is the same as at that read, so a change in any one of them makes the read whole.
  A reader of an archive that only grows (a register's weekly issues) may declare READS_ON_SAVED = True: run_source
  then hands it its last good read (a copy of <source_id>.json, or None) as ctx.saved, and the reader asks only for the
  parts it has not read, carrying the others' records from the saved read. Its ReadResult gives parts, the ids of the
  parts its records rest on, saved in the read's file as parts_read (the other optional key: a list of distinct ids,
  each text of at most PART_MAX characters, at most PARTS_MAX of them; parts_ok is its check). The reader alone decides
  when the saved read is not one to build on (another VERSION, no parts_read) and then reads whole.

Readers read on the Mac's own runner (READ_ON = "mac")
  A source whose host answers GitHub's runner with a bot check and the Mac's own runner without one (the Kansas
  Register, read there since 2026-12-26) declares READ_ON = "mac". The weekly run on GitHub's runner never reads it
  (run without --mac skips it with one line, and refuses it by name, exit 2). The private site repository's job on the
  Mac checks out this repository, restores the source's last delivered read (R2 state/<source_id>.tar.gz: a generation
  holding that source alone, packed and restored by pack and restore), runs `run --mac --source <id>` and packs and
  uploads the generation again. The hourly refresh never reads the source: merge-delivered puts the delivered read
  (its last good read, its held read, its index entry with its own times and failure) into data/build/operations in
  place of whatever the state held for that source, as a whole new generation (commit_generation), so the export
  states the read's own time; with no file (nothing delivered yet, or R2 holds none) the source's entry is taken out
  and the line says "not read yet", and nothing fails. A delivered read older than DELIVERED_STALE_DAYS (eight days:
  a weekly read one run late, the site's rule for a missed weekly check) is stale: the line says so and the export,
  which states its own time, shows it as any other source's late read. A delivered file that is not one generation of
  that source alone, or that fails the checks restore applies, changes nothing (exit 1).
  A Mac run reads in pieces that fit between the site's publishes: the context's deadline (--minutes), stop file (the
  job creates it when a publish is waiting) and part limit (--parts-limit, for a dry run) end the read before its next
  part (stopping); a reader that reads on its saved read keeps the parts it read, so the next run goes on from there.
  A read that stopped writes the note STOPPED_NOTE. Such a piece never replaces a whole last good read (one whose own
  notes hold no STOPPED_NOTE, as after a VERSION change): it is held, the next piece is handed that held read as
  ctx.saved (held_piece: of the current VERSION, with parts_read), and the held read is accepted once a piece built on
  it reads to the end; until then the whole read stays the one delivered. Each Mac run raises the index entry's
  pieces. delivered-status prints, in this order, pieces, issues_read, issues_left, volumes_unlisted (the reader's
  status_counts of the read in progress), stopped (STOP_WORDS), source_id, read_at, complete and failure (one JSON
  line, unsorted): complete is false while the last good read's own notes say it stopped, while a held read is kept
  beside it, or with no read kept.

Record readers (RECORD_READERS)
  A record reader reads an agency's inspection and enforcement records of the listed operations' permits or sites
  (operations/record_schema.py: one record per act, never an operation), as a module with SOURCE_ID, STATE, VERSION,
  MAX_REQUESTS, RUN_LIMIT_S, probe(ctx), plan(last, probed, whole) and read(ctx, probed, last, archives) (an
  archive is a file or a data set the reader reads whole: EPA's two downloads, the Water Boards' table, each of MDE's
  data sets). EPA's ICIS-NPDES and case downloads, the California Water Boards' enforcement actions at animal
  facilities and MDE's animal feeding operation inspections and enforcement actions are read so. It runs in
  the same weekly run, before the lists (minutes when an archive changed, seconds otherwise, so the lists' own time
  never keeps it from starting before the job's deadline), and its state is a generation of its own beside the lists'
  (data/build/operation-records/, RECORDS_STATE_DIR; R2 state/operation-records.tar.gz), written, read back, swapped
  in, packed and restored by the same code as the lists' state, so the lists' state keeps the form the code before
  the record readers reads (kind_problem: pack and restore refuse a record reader's source in the lists' state and a
  list's in the record readers'). No records state is no read yet (every record reader starts afresh).
  <source_id>.json (and .held.json) holds {source_id, read_at, count, stated_count, rows_read, source_updated, version,
  dropped, notes, withheld, source_times, archives, records} (RECORDS_DOC_KEYS), each record checked by
  record_schema.check_record, and its index entry has the same keys as a list's. run_records applies the same rules:
  the change probe (plan names the archives to read: none when every archive is the one of the last good read and the
  last whole read is under WHOLE_READ_DAYS old, nothing is held and the reader's VERSION is the same; a reader may
  give whole_read_at(last), the time of its last whole read, when a read of part of its archives leaves the saved
  read's read_at newer), the last good read kept on any failure, a read below HOLD_SHARE of the last good count held,
  a request budget (the reader's MAX_REQUESTS) and a run limit (no request starts after the reader's RUN_LIMIT_S). A
  read the reader keeps although a part of it failed (EPA's case archive: operations/us_epa_icis_farm_history.py)
  gives that part's failure with it: the read is accepted or held as any other, and the failure is the index entry's
  (the log names it and the run exits 1). The log line counts records by kind under fixed words. A saved read whose
  file is out of its shape (a record check made stricter since) is set aside at load as a list's read is for contact
  text: only that source is read whole again.

The job's deadline (run --deadline)
  The weekly workflow gives the job's own deadline (about 50 minutes into its 60-minute limit): no reader starts after
  it (the log line says NOT_STARTED, its state is untouched and the run exits 1), and a reader that started asks no
  request after it, so the state is saved within the job's time.

Points for other lists (POINTS)
  A reader may give asked_permits(docs): the permit numbers, taken from the saved reads of the generation as it stands
  before the reader runs, whose points it is to keep (EPA's permit file reader keeps EPA's facility point for the
  permit numbers of the lists whose source file says points_from_epa: true; operations/us_epa_icis_cafo.py). The run
  hands them to the reader as ctx.asked, and the reader returns ReadResult.points. When its read is accepted, the
  points are saved as <source_id>.points.json {source_id, read_at, source_updated, version, points: {permit number:
  [lat, lon] or null}} (points_doc_ok is its shape check) in the same generation, so the archive and the hourly
  refresh carry it; a held or failed read keeps the saved points file as it was. The file's read_at and version are
  those of the accepted read it was written with (points_belong): a generation whose points file belongs to no
  accepted read of its source is refused, an accepted read that writes no points removes the old file, and a read
  set aside takes its points file with it. A generation without a points file is whole. The change probe finds the
  source unchanged only when the saved points file answers exactly the numbers asked now. Readers run in READERS order, so
  the lists that ask run before the reader that answers.

The run's log names counts and source ids only: no name, address or other field of a row. A failure of kind error
or transport also names the exception's class and the place in the pipeline's own code where it was raised
("failure error (KeyError at us_epa_icis_cafo.py:538)"), never its message.
"""
from __future__ import annotations

import argparse
import copy
import csv
import dataclasses
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

import requests

from common import BROWSER_HEADERS, BUILD_DIR, ROOT, error_category, error_detail, http_get, now_iso
from operations.schema import (ContactText, OperationError, check_operation, mark_outside_box, no_address,
                               placeholder, po_box, web_address, without_placeholders, without_po_box)

STATE_DIR = BUILD_DIR / "operations"
# the record readers' own state (module docstring, Record readers): a folder beside the lists' state, never inside it
RECORDS_DIR_NAME = "operation-records"
RECORDS_STATE_DIR = BUILD_DIR / RECORDS_DIR_NAME
READERS = ("ia_dnr_afo", "ca_ciwqs_cafo", "mt_deq_cafo", "mn_mpca_feedlots", "sc_des_livestock", "ne_dwee_lwc",
           "in_idem_cfo", "md_mde_afo", "ny_dec_cafo", "fl_dep_afo", "mi_egle_cafo", "mo_dnr_afo", "nc_deq_afo",
           "nm_env_dairy", "oh_epa_cafo", "tx_tceq_cafo", "wa_wsda_dairies", "ms_mdeq_afo", "ky_eec_kndop",
           "il_iepa_afo", "de_dnrec_cafo_notices", "wv_dep_cafo", "me_dep_cafo", "wi_dnr_cafo", "az_deq_afo",
           "or_oda_cafo", "vt_aafm_farms", "pa_dep_cafo", "ga_epd_gag930000", "ga_epd_geos_cafo", "tn_tdec_cafo",
           "nv_ndep_bwpc_cafo", "ct_doag_milk_producers", "id_isda_feedlots", "id_isda_dairies",
           "ut_ugrc_updes_cafo", "us_epa_frs_al_cafo", "ks_sos_register_kdhe_livestock",
           "us_epa_icis_cafo")
# the record readers (module docstring, Record readers), run before the lists; RECORD_SOURCES are their source ids
RECORD_READERS = ("us_epa_icis_farm_history", "ca_swrcb_enforcement_animal_history", "md_mde_afo_inspections",
                  "md_mde_afo_enforcement")
RECORD_SOURCES = frozenset({"us-epa-icis-farm-history", "ca-swrcb-enforcement-animal-history",
                            "md-mde-afo-inspections", "md-mde-afo-enforcement"})
PAUSE_S = 1.0
MAX_REQUESTS = 30            # a source's requests in one run (Minnesota needs 22, Iowa 9)
READER_MAX_REQUESTS = 20_000  # the highest a reader may set its own MAX_REQUESTS (request_cap)
MAX_BYTES = 60_000_000       # one answer, held to this while it is received
HOLD_SHARE = 0.90
ACCEPT_SHARE = 0.02
LEFT_KEEP = 20
WHOLE_READ_DAYS = 28         # a source is read whole at least this often, whatever its change probe says
# every failure kind a run records (ReadError, StateError and the reader's own fault): the only words the export
# copies from the index
FAILURE_KINDS = ("bot_check", "request", "no_connection", "timeout", "connection_cut", "server_error", "transport",
                 "refused", "not_json", "malformed", "columns", "count_mismatch", "page_short", "unknown_word",
                 "record_check", "empty", "budget", "too_large", "state_unreadable", "state_write", "error")
# a request that failed for one of these reasons, the network's and not the source's answer, is asked once more (fetch)
RETRY_KINDS = ("no_connection", "timeout", "connection_cut", "server_error")
RETRY_STATUS = (500, 502, 503, 504)
RETRY_PAUSE_S = 20.0
OUTCOMES = ("accepted", "accepted_after_hold", "held", "unchanged", "failed")
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json, text/csv, */*"}
STATE_MEMBER = re.compile(r"data/build/operations/(?:index|[a-z]{2}-[a-z0-9-]+(?:\.held|\.points)?)\.json")
STATE_DIRS = {"data", "data/build", "data/build/operations"}
RECORDS_MEMBER = re.compile(r"data/build/operation-records/(?:index|[a-z]{2}-[a-z0-9-]+(?:\.held)?)\.json")
RECORDS_DIRS = {"data", "data/build", "data/build/operation-records"}
# a reader not started because the job's deadline passed (run): the log's fixed words
NOT_STARTED = "not started: the job's deadline passed"
MEMBER_MAX = 300_000_000


class ReadError(RuntimeError):
    """A read that cannot be kept; kind is a fixed word (FAILURE_KINDS: bot_check, request, no_connection, timeout,
    connection_cut, server_error, transport, refused, not_json, malformed, columns, count_mismatch, page_short,
    unknown_word, record_check, empty, budget, too_large), the message the pipeline's own fixed words: never an
    answer's text. raised: for kind transport, the unexpected exception's class and place (raised_at)."""

    def __init__(self, kind: str, text: str, raised: str | None = None):
        super().__init__(text)
        self.kind = kind
        self.raised = raised


# An unexpected exception is named by its class and the place in the pipeline's own code where it was raised, never
# by its message (which can hold an address, a name or a piece of a record) or a local variable.
PIPELINE_DIR = Path(__file__).resolve().parent.parent
CLASS_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,59}")
CODE_FILE = re.compile(r"[A-Za-z0-9_-]{1,80}\.py")
RAISED = re.compile(r"(?:[A-Za-z_][A-Za-z0-9_]{0,59}) at [A-Za-z0-9_-]{1,80}\.py:\d{1,7}|[A-Za-z_][A-Za-z0-9_]{0,59}")
NOT_OURS = {".venv", "venv", "site-packages", "dist-packages"}


def _our_place(code_file: str) -> str | None:
    """The file's base name when it lies under the pipeline's own folder (never a library's: a virtual environment
    or site-packages there is not ours), else None."""
    try:
        rel = Path(code_file).resolve().relative_to(PIPELINE_DIR)
    except (ValueError, OSError):
        return None
    if NOT_OURS & set(rel.parts) or not CODE_FILE.fullmatch(rel.name):
        return None
    return rel.name


def raised_at(e: BaseException) -> str:
    """The words "<class> at <file>:<line>": the exception's class name (an identifier of at most 60 characters, else the word
    unnamed) and the innermost frame of its traceback that lies under the pipeline's own folder (the file's base name
    and the line); the class alone when no frame does. Never the message, a full path or a library's frame."""
    name = type(e).__name__
    name = name if isinstance(name, str) and CLASS_NAME.fullmatch(name) else "unnamed"
    place, tb = None, e.__traceback__
    while tb is not None:
        here = _our_place(tb.tb_frame.f_code.co_filename)
        if here:
            place = f"{here}:{tb.tb_lineno}"
        tb = tb.tb_next
    return f"{name} at {place}" if place else name


class UnknownWord(ReadError):
    """A status or type word a reader's table does not hold: a new word is a code change, never a silent default."""

    def __init__(self, what: str):
        super().__init__("unknown_word", f"a {what} the reader does not know")


class Meter:
    """The source's requests and bytes in this run; also the transport's request budget (take(), spent)."""

    def __init__(self, cap: int | None = None):
        self.cap, self.requests, self.bytes = cap or MAX_REQUESTS, 0, 0

    def take(self) -> bool:
        if self.spent:
            return False
        self.requests += 1
        return True

    @property
    def spent(self) -> bool:
        """True when no request is left: the transport reads it before each further request it would send for a read
        (its second route), so it must say that the budget is used up, never how much of it is."""
        return self.requests >= self.cap


@dataclass
class Context:
    source_id: str
    read_at: str
    meter: Meter
    get: object = None              # the getter handed to the transport (requests.get by default; tests pass a fake)
    sleep: object = time.sleep
    asked: frozenset | None = None  # permit numbers whose points a reader is asked for (POINTS: run_source sets it)
    asked_twice: set = field(default_factory=set)    # addresses (fetch) and ranges of EPA's archive asked once more
    #                                                  after a failure of the network
    saved: dict | None = None       # the read a reader that declares READS_ON_SAVED builds on (run_source sets it)
    deadline: float | None = None   # a Mac run's piece: no part is started after this time (time.time())
    stop_file: Path | None = None   # a Mac run's piece: no part is started once this file exists (a publish waits)
    parts_limit: int | None = None  # a dry run: no part is started after this many
    mac: bool = False               # a run on the Mac's runner (run --mac): raises the index entry's pieces
    headers: dict | None = None     # the reader's own request headers (REQUEST_HEADERS: run_source sets them)


STOP_TIME = "time limit"
STOP_ASKED = "a publish is waiting"
STOP_PARTS = "part limit"
# the note a reader read in pieces writes when it stops before its end (its count is 1), and the fixed word of each
# reason in the delivered status
STOPPED_NOTE = "read stopped before the end ({why})"
STOP_WORDS = {STOP_TIME: "time_limit", STOP_ASKED: "publish_waiting", STOP_PARTS: "part_limit"}


def stopped_reason(notes) -> str | None:
    """The reason (STOP_TIME, STOP_ASKED, STOP_PARTS) a read's notes say it stopped before its end, or None."""
    if not isinstance(notes, dict):
        return None
    return next((why for why in STOP_WORDS if notes.get(STOPPED_NOTE.format(why=why))), None)


def stopping(ctx: Context, parts_done: int = 0, clock=None) -> str | None:
    """Why a reader read in pieces starts no further part (STOP_TIME, STOP_ASKED, STOP_PARTS), or None to go on."""
    if ctx.parts_limit is not None and parts_done >= ctx.parts_limit:
        return STOP_PARTS
    if ctx.stop_file is not None and Path(ctx.stop_file).exists():
        return STOP_ASKED
    if ctx.deadline is not None and (clock or time.time)() >= ctx.deadline:
        return STOP_TIME
    return None


@dataclass
class ReadResult:
    records: list
    stated_count: int | None        # the count the source states (the layer's count; the file's own rows)
    rows_read: int
    source_updated: str | None = None
    dropped: dict = field(default_factory=dict)      # rows left out, by reason
    notes: dict = field(default_factory=dict)        # other counts for the log (folded rows, points outside the box)
    withheld: list = field(default_factory=list)     # keys whose rows disagree: not published, named by key only
    source_times: dict | None = None                 # each data set's own update time (module docstring)
    points: dict | None = None                       # {permit number: [lat, lon] or None} for ctx.asked (POINTS)
    parts: list | None = None                        # the parts read, for a reader that reads on its saved read


# ------------------------------------------------------------------ requests

# The kind of a failed request is decided by what failed: the classes in the exception's chain and their errno, never
# an exception's text (which can hold a host name or a provider's words). TLS is checked first.
def _chain(e: BaseException):
    """The exception and every exception it wraps: __cause__, __context__, exceptions among its args, and the
    `reason` urllib3 and requests keep (MaxRetryError.reason, a ProtocolError's args)."""
    todo, seen = [e], set()
    while todo:
        x = todo.pop()
        if not isinstance(x, BaseException) or id(x) in seen:
            continue
        seen.add(id(x))
        yield x
        todo.extend((x.__cause__, x.__context__, getattr(x, "reason", None), *getattr(x, "args", ())))


def _classes():
    import errno
    import http.client
    import socket
    import ssl
    from urllib3 import exceptions as u3
    tls = (ssl.SSLError, ssl.CertificateError, requests.exceptions.SSLError, u3.SSLError)
    none = (requests.ConnectTimeout, u3.ConnectTimeoutError, u3.NewConnectionError, socket.gaierror,
            ConnectionRefusedError, *(c for c in (getattr(u3, "NameResolutionError", None),) if c))
    late = (requests.ReadTimeout, u3.ReadTimeoutError, TimeoutError, socket.timeout)
    cut = (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, u3.ProtocolError, u3.IncompleteRead,
           http.client.IncompleteRead, requests.exceptions.ChunkedEncodingError)
    errnos = ({errno.ECONNREFUSED, errno.EHOSTUNREACH, errno.ENETUNREACH}, {errno.ECONNRESET, errno.EPIPE})
    return tls, none, late, cut, errnos


def _kind_of_classes(e: BaseException) -> str:
    tls, none, late, cut, (none_errno, cut_errno) = _classes()
    chain = list(_chain(e))
    if any(isinstance(x, tls) for x in chain):
        return "request"
    if any(isinstance(x, none) or (isinstance(x, OSError) and x.errno in none_errno) for x in chain):
        return "no_connection"
    if any(isinstance(x, late) for x in chain):
        return "timeout"
    if any(isinstance(x, cut) or (isinstance(x, OSError) and x.errno in cut_errno) for x in chain):
        return "connection_cut"
    return "request"


# The transport's own fixed words (http_fallback; its words, never an answer's):
#   "HTTP <status> at <host>; incomplete response": an answer whose body or response hook failed after its status line
#     (_incomplete_response for a status under 400, _direct_get for any status). The failure that caused it is the
#     ProxyFetchError's __context__ (raised inside the handler that caught it).
#   "<kind> at <host>" raised after the proxy tiers' loop with no exception being handled: every try failed to
#     connect (each judged a connection failure by the transport's class checks, _connection_failure), so no route
#     connected. Raised inside the loop, the same words carry the try's exception as __context__.
INCOMPLETE = re.compile(r"HTTP (\d{3}) at [A-Za-z0-9.-]+; incomplete response")
NO_ROUTE = re.compile(r"(?:timeout|reset|refused|dns|unreachable|tls|HTTP 5\d\d) at [A-Za-z0-9.-]+")


def network_kind(e: BaseException) -> str:
    """The fixed kind of a failed request: no_connection, timeout, connection_cut (each asked once more, fetch), or
    refused / request (never asked again). Decided by the classes and errno of the exception's chain (_kind_of_classes),
    TLS first; for the transport's own ProxyFetchError, by its fixed words and the exception it wraps: an incomplete
    answer whose status is not 200 is that status's refusal, whatever happened to its body; one of status 200 is judged
    by the failure it wraps, and is never asked again when there is none to judge."""
    from http_fallback import BotCheck, Deferred, ProxyFetchError, RequestBudgetSpent
    if isinstance(e, ProxyFetchError):
        if isinstance(e, (BotCheck, Deferred, RequestBudgetSpent)):
            return "request"
        text = str(e)
        m = INCOMPLETE.fullmatch(text)
        if m:
            if m.group(1) != "200":
                return "refused"
            return _kind_of_classes(e.__context__) if e.__context__ is not None else "request"
        if NO_ROUTE.fullmatch(text):
            return _kind_of_classes(e.__context__) if e.__context__ is not None else "no_connection"
        return "request"
    return _kind_of_classes(e)


NETWORK_TEXT = {"no_connection": "no connection was made", "timeout": "no answer came in time",
                "connection_cut": "the connection was cut while the answer was read"}


def _network_errors() -> tuple:
    """The classes a request or an answer's body can fail with on the network: requests' and the OS's, and urllib3's
    and http.client's own (a ProtocolError, an IncompleteRead or a ReadTimeoutError that no requests class wraps)."""
    import http.client
    from urllib3.exceptions import HTTPError
    return requests.RequestException, OSError, HTTPError, http.client.HTTPException


NETWORK_ERRORS = _network_errors()


def request_failed(e: BaseException) -> ReadError:
    """The ReadError of a request or a body read that failed with one of NETWORK_ERRORS: its kind from network_kind."""
    return _request_failed(e)


def _request_failed(e: BaseException) -> ReadError:
    kind = network_kind(e)
    if kind in NETWORK_TEXT:
        return ReadError(kind, f"the request failed: {NETWORK_TEXT[kind]}")
    if kind == "refused":
        return ReadError("refused", "the source's answer was not one to read, and its body was cut")
    return ReadError("request", f"the request failed ({error_category(e)})")


def session_context(ctx: Context) -> Context:
    """The context of a read that keeps one session (module docstring, Reading): its getter is one requests.Session's
    get; the meter, the pauses and the addresses asked twice are the read's own, shared. A context that already has a
    getter (a test's) is returned as it is."""
    if ctx.get is not None:
        return ctx
    return dataclasses.replace(ctx, get=requests.Session().get)


def fetch(ctx: Context, url: str, *, redirects: bool = False, max_bytes: int | None = None) -> bytes:
    """One GET through the shared transport, counted, PAUSE_S after the previous one, held to max_bytes. A request
    that fails for a reason of the network (RETRY_KINDS) is asked once more after RETRY_PAUSE_S, once for one address
    in a run (ctx.asked_twice); the second request is counted like the first, and its failure is the read's."""
    try:
        return _fetch_once(ctx, url, redirects, max_bytes)
    except ReadError as e:
        # no second request when the budget has none left: the first failure is the read's, with no pause
        if e.kind not in RETRY_KINDS or url in ctx.asked_twice or ctx.meter.spent:
            raise
    ctx.sleep(RETRY_PAUSE_S)
    return _fetch_once(ctx, url, redirects, max_bytes, again=True)


def _fetch_once(ctx: Context, url: str, redirects: bool, max_bytes: int | None, again: bool = False) -> bytes:
    from http_fallback import BotCheck
    max_bytes = max_bytes or MAX_BYTES
    if not again and ctx.meter.requests:
        ctx.sleep(PAUSE_S)
    if not ctx.meter.take():
        raise ReadError("budget", "the source's request budget for the run is spent")
    if again:
        ctx.asked_twice.add(url)        # counted once the second request is taken from the budget
    try:
        r = http_get(url, get=ctx.get or requests.get, source_id=ctx.source_id, headers=ctx.headers or HEADERS,
                     timeout=(20, 180), stream=True, allow_redirects=redirects, request_budget=ctx.meter)
    except BotCheck as e:
        raise ReadError("bot_check", "the host answered a bot check; not retried") from e
    except NETWORK_ERRORS as e:
        raise _request_failed(e) from e
    except ReadError:
        raise
    except Exception as e:      # the transport's own fault: a fixed kind of its own, apart from a reader's (error)
        raise ReadError("transport", "the transport stopped on an unexpected error", raised_at(e)) from e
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
        if stated > max_bytes:
            raise ReadError("too_large", f"the answer states more than {max_bytes} bytes")
        body, n = [], 0
        try:
            for piece in r.iter_content(1 << 16):
                n += len(piece)
                if n > max_bytes:
                    raise ReadError("too_large", f"the answer passed {max_bytes} bytes")
                body.append(piece)
        except NETWORK_ERRORS as e:    # cut or timed out while the body was read
            raise _request_failed(e) from e
        ctx.meter.bytes += n
        return b"".join(body)
    finally:
        r.close()


def fetch_json(ctx: Context, url: str, **kw) -> dict:
    body = fetch(ctx, url, **kw)
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the source did not answer JSON") from e
    if not isinstance(d, dict):
        raise ReadError("not_json", "the source's answer is not an object")
    if "error" in d:
        raise ReadError("refused", "the source answered an error")
    return d


# ------------------------------------------------------------------ ArcGIS

def arcgis_layer(ctx: Context, layer: str) -> dict:
    """The layer's description (fields, maxRecordCount, editingInfo)."""
    return fetch_json(ctx, f"{layer}?f=json")


def oid_field(info: dict) -> str:
    oid = [f.get("name") for f in info.get("fields") or [] if isinstance(f, dict) and f.get("type") == "esriFieldTypeOID"]
    if len(oid) != 1 or not oid[0]:
        raise ReadError("count_mismatch", "the layer names no single object-id field")
    return oid[0]


def edit_date(info: dict) -> str | None:
    """The layer's editingInfo.lastEditDate (or dataLastEditDate) as a UTC time, or None."""
    e = info.get("editingInfo") or {}
    ms = e.get("dataLastEditDate") or e.get("lastEditDate")
    if not isinstance(ms, (int, float)) or isinstance(ms, bool):
        return None
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def arcgis_count(ctx: Context, layer: str, where: str) -> int:
    d = fetch_json(ctx, f"{layer}/query?" + urlencode({"where": where, "returnCountOnly": "true", "f": "json"}))
    n = d.get("count")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ReadError("count_mismatch", "the layer's count is not a number")
    return n


ESRI = {"text": {"esriFieldTypeString"},
        "int": {"esriFieldTypeInteger", "esriFieldTypeSmallInteger", "esriFieldTypeOID"},
        "number": {"esriFieldTypeInteger", "esriFieldTypeSmallInteger", "esriFieldTypeDouble", "esriFieldTypeSingle"},
        "text_or_int": {"esriFieldTypeString", "esriFieldTypeInteger", "esriFieldTypeSmallInteger"},
        "date": {"esriFieldTypeDate"}}


def check_fields(fields, columns: dict) -> None:
    """The layer's own field list declares every column a reader uses with a type of its kind (ESRI): a column that
    is null in every row still fails when its declared type changed."""
    if not isinstance(fields, list):
        raise ReadError("columns", "the answer declares no field list")
    declared = {f.get("name"): f.get("type") for f in fields if isinstance(f, dict)}
    for name, (kind, _nullable) in columns.items():
        if declared.get(name) not in ESRI[kind]:
            raise ReadError("columns", "a column the reader uses is missing or declared with another type")


def arcgis_rows(ctx: Context, layer: str, where: str, order: str, page: int, count: int,
                columns: dict | None = None, out_fields: tuple[str, ...] | None = None) -> list[dict]:
    """Every row's attributes, by resultOffset pages ordered by the object-id field; checked against count, and each
    page's declared fields against columns. out_fields names the only columns asked for (the object-id field is
    added); None asks for every column. A layer that also carries contact columns is read with out_fields, so those
    columns are never fetched; a row that holds a column not asked for fails the read."""
    rows, seen = [], set()
    asked = None if out_fields is None else tuple(dict.fromkeys((order, *out_fields)))
    fields = "*" if asked is None else ",".join(asked)
    while len(rows) < count:
        q = {"where": where, "outFields": fields, "returnGeometry": "false", "orderByFields": f"{order} ASC",
             "resultOffset": len(rows), "resultRecordCount": page, "f": "json"}
        d = fetch_json(ctx, f"{layer}/query?" + urlencode(q))
        feats = d.get("features")
        if not isinstance(feats, list):
            raise ReadError("not_json", "a page holds no features list")
        if columns is not None:
            check_fields(d.get("fields"), columns)
        want = min(page, count - len(rows))
        if len(feats) < want:
            raise ReadError("page_short", f"a page came back with {len(feats)} rows where {want} were due")
        for f in feats:
            a = f.get("attributes") if isinstance(f, dict) else None
            if not isinstance(a, dict) or a.get(order) is None:
                raise ReadError("not_json", "a row has no attributes or no object id")
            if asked is not None and not set(a) <= set(asked):
                raise ReadError("columns", "a row holds a column the reader did not ask for")
            if a[order] in seen:
                raise ReadError("count_mismatch", "a page repeated a row already read")
            seen.add(a[order])
            rows.append(a)
    if len(rows) != count:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the layer states {count}")
    return rows


def epoch_date(ms) -> str | None:
    """An ArcGIS date field (epoch milliseconds) as its UTC calendar date; None for none."""
    if ms is None:
        return None
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or not -2.2e12 < ms < 4.2e12:
        raise ReadError("columns", "a date field is not epoch milliseconds from 1900 to 2100")
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


# ------------------------------------------------------------------ CSV and CKAN

def csv_rows(body: bytes) -> list[dict]:
    """The file's rows as {header: cell}. Quoting is strict, the header has no blank or repeated name, and every row
    has exactly the header's number of cells: a file cut short or a malformed row fails the read. A quotation mark
    inside an unquoted cell is kept as written: strict parsing already refuses quoting that moves a cell boundary, and
    a name may hold a quotation mark."""
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "the file is not UTF-8 text") from e
    try:
        table = list(csv.reader(io.StringIO(text, newline=""), strict=True))
    except csv.Error as e:
        raise ReadError("malformed", "the file's quoting is malformed") from e
    if not table:
        raise ReadError("empty", "the file holds no header")
    head = table[0]
    if not all(head) or len(set(head)) != len(head):
        raise ReadError("columns", "the file's header has a blank or repeated column")
    rows = []
    for cells in table[1:]:
        if len(cells) != len(head):
            raise ReadError("malformed", "a row's cells do not match the header")
        rows.append(dict(zip(head, cells)))
    return rows


TYPES = {
    "text": lambda v: isinstance(v, str),
    "int": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "text_or_int": lambda v: isinstance(v, str) or (isinstance(v, int) and not isinstance(v, bool)),
    "date": lambda v: isinstance(v, int) and not isinstance(v, bool),
}


def check_columns(rows: list[dict], columns: dict) -> None:
    """Every row holds every column a reader uses, of its type. columns: {name: (type, nullable)}; a missing or
    retyped column fails the read (a changed source is a code change, never a silent blank)."""
    for a in rows:
        for name, (kind, nullable) in columns.items():
            if name not in a:
                raise ReadError("columns", "a column the reader uses is missing")
            v = a[name]
            if v is None and nullable:
                continue
            if not TYPES[kind](v):
                raise ReadError("columns", "a column the reader uses holds a value of another type")


CONTACT_NOTE = "cells left blank: they read as a telephone number or e-mail address"


def blank_contact_cells(rows: list[dict], columns, keep=()) -> tuple[list[dict], int]:
    """(rows, count): copies of the rows in which every text cell of the named columns that reads as a telephone
    number or an e-mail address (operations.schema.reads_as_contact, the check every record passes) is blank, and how
    many cells were blanked. Such a value is never read into a record (a list's name field that also holds a contact's
    number or address, for instance); the rest of the row is read as written. A name holding a run of ten digits is
    taken for a telephone number and blanked with the rest. keep names columns left as they are (a key, checked by
    its own pattern)."""
    from operations.schema import reads_as_contact
    out, n = [], 0
    for a in rows:
        b = dict(a)
        for c in columns:
            v = b.get(c)
            if c not in keep and reads_as_contact(v):
                b[c] = None
                n += 1
        out.append(b)
    return out, n


def blank_contact_groups(groups: dict, columns, keep=()) -> tuple[dict, int]:
    """({key: rows}, count): blank_contact_cells over each group's rows. Every reader that folds rows into one
    operation calls it after comparing a group's rows as the list gives them (a group whose rows disagree is withheld
    and never reaches it), and before any record is made: Minnesota, South Carolina, Nebraska, Indiana, Maryland and
    New York, each in its build(). A reader that does not fold rows can pass each row as its own group."""
    out, n = {}, 0
    for k, rows in groups.items():
        out[k], m = blank_contact_cells(rows, columns, keep)
        n += m
    return out, n


def bounded_int(v, lo: int, hi: int, what: str) -> int:
    """A source-controlled whole number checked before use (never converted by an exception whose text is kept)."""
    if not (isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi):
        raise ReadError("malformed", f"the source's {what} is not a whole number from {lo} to {hi}")
    return v


def ckan_resource(ctx: Context, api: str, package: str, resource: str) -> dict:
    """The resource's current {url, last_modified, name} from the package's package_show."""
    d = fetch_json(ctx, f"{api}/package_show?" + urlencode({"id": package}))
    res = [r for r in ((d.get("result") or {}).get("resources") or []) if isinstance(r, dict) and r.get("id") == resource]
    if len(res) != 1 or not isinstance(res[0].get("url"), str) or not res[0]["url"].startswith("https://"):
        raise ReadError("refused", "the package does not list the resource with an https address")
    return {"url": res[0]["url"], "last_modified": res[0].get("last_modified"), "name": res[0].get("name")}


# ------------------------------------------------------------------ state, last good and held reads

class StateError(RuntimeError):
    """The state on disk cannot be trusted (state_unreadable) or a new generation could not be written whole
    (state_write): nothing is saved over the old generation."""

    def __init__(self, kind: str, text: str):
        super().__init__(text)
        self.kind = kind


DOC_NAME = re.compile(r"([a-z]{2}-[a-z0-9-]+)(\.held|\.points)?\.json")
DOC_KEYS = {"source_id", "read_at", "count", "stated_count", "rows_read", "source_updated", "version", "dropped",
            "notes", "operations"}
DOC_OPTIONAL = {"source_times", "parts_read"}
PARTS_MAX = 50_000          # parts a read's file may name (READS_ON_SAVED)
PART_MAX = 200              # characters of one part's id


def parts_ok(parts) -> bool:
    """A list of distinct ids, each non-empty text of at most PART_MAX characters, at most PARTS_MAX of them."""
    return (isinstance(parts, list) and len(parts) <= PARTS_MAX
            and all(isinstance(p, str) and 0 < len(p) <= PART_MAX for p in parts) and len(set(parts)) == len(parts))


RECORDS_DOC_KEYS = {"source_id", "read_at", "count", "stated_count", "rows_read", "source_updated", "version",
                    "dropped", "notes", "withheld", "source_times", "archives", "records"}


def doc_keys_ok(doc: dict) -> bool:
    """A read's file holds every key of DOC_KEYS, no other but DOC_OPTIONAL, source_times, when there, is a map of
    data set names to times (text), and parts_read, when there, passes parts_ok."""
    if not DOC_KEYS <= set(doc) <= DOC_KEYS | DOC_OPTIONAL:
        return False
    if "parts_read" in doc and not parts_ok(doc["parts_read"]):
        return False
    t = doc.get("source_times", {"": ""})
    return (isinstance(t, dict) and bool(t)
            and all(isinstance(k, str) and isinstance(v, str) for k, v in t.items()))


POINTS_KEYS = {"source_id", "read_at", "source_updated", "version", "points"}
POINTS_MAX = 50_000
PERMIT_NUMBER = re.compile(r"[A-Z]{2}[A-Z0-9]{7}")     # a federal (NPDES) permit number


def points_name(sid: str) -> str:
    return f"{sid}.points.json"


def points_doc_ok(doc, sid: str) -> bool:
    """A points file (POINTS) holds exactly its keys: the source id, the read's time, the date of the source's file
    (text or null), the reader's version (a whole number) and {permit number: [lat, lon] or null}, each number a
    federal permit number and each pair two numbers that are a coordinate."""
    if not isinstance(doc, dict) or set(doc) != POINTS_KEYS or doc["source_id"] != sid:
        return False
    if not isinstance(doc["read_at"], str) or not (doc["source_updated"] is None or isinstance(doc["source_updated"], str)):
        return False
    if not isinstance(doc["version"], int) or isinstance(doc["version"], bool):
        return False
    pts = doc["points"]
    if not isinstance(pts, dict) or len(pts) > POINTS_MAX:
        return False
    for k, v in pts.items():
        if not (isinstance(k, str) and PERMIT_NUMBER.fullmatch(k)):
            return False
        if v is None:
            continue
        if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                             and x == x and abs(x) != float("inf") for x in v)
                and -90 <= v[0] <= 90 and -180 <= v[1] <= 180):
            return False
    return True


def points_belong(pts, good) -> bool:
    """True when a points file belongs to the source's accepted read (its last good, <source_id>.json): the points
    are written with that read alone (run_source), so their read_at and version are the read's own."""
    return (isinstance(pts, dict) and isinstance(good, dict) and isinstance(pts.get("read_at"), str)
            and pts.get("read_at") == good.get("read_at")
            and type(pts.get("version")) is int and pts.get("version") == good.get("version"))


def points_asked(doc) -> frozenset | None:
    """The permit numbers a saved points file answers, or None when there is no whole one."""
    return frozenset(doc["points"]) if isinstance(doc, dict) and isinstance(doc.get("points"), dict) else None


def _parse(data: bytes):
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise StateError("state_unreadable", "a state file is not whole JSON") from e


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n")
    tmp.replace(path)


# the note a read carries for the addresses check_records left out (operations.schema.po_box): counted at the read
# (run_source), named in the log by operation id only
ADDRESS_LEFT_OUT = "addresses left out (mail only)"
PLACEHOLDER_ADDRESSES = "addresses left out (a placeholder)"
PLACEHOLDER_TOWNS = "towns left out (a placeholder)"


def check_records(records: list) -> list:
    """Every record passes check_operation, ids are unique; sorted by operation_id. Before the check, rules that hold
    for every list are applied to every record, so a reader gets them without calling anything: an address that is a
    post office box is left out with its address_basis (operations.schema.without_po_box), a placeholder address or
    town ("Address Unknown", "TBD": operations.schema.without_placeholders) is left out, a record_url that is not
    an http or https address is left out, and point_outside_box is set from the state's present box
    (operations.schema.mark_outside_box), so a saved read the export checks holds whatever the boxes are today."""
    ids = set()
    for rec in records:
        if isinstance(rec, dict):
            without_po_box(rec)
            without_placeholders(rec)
            mark_outside_box(rec)
            if rec.get("record_url") is not None and not web_address(rec["record_url"]):
                rec["record_url"] = None
        try:
            check_operation(rec)
        except OperationError as e:
            raise ReadError("record_check", f"a record failed the check: {error_detail(e)}") from e
        if rec["operation_id"] in ids:
            raise ReadError("record_check", "two records share an operation_id")
        ids.add(rec["operation_id"])
    if not records:
        raise ReadError("empty", "the read made no records")
    return sorted(records, key=lambda r: r["operation_id"])


ENTRY_KEYS = {"source_id", "state", "last_good", "held", "failure", "last_run"}
SUMMARY_KEYS = ("read_at", "count", "stated_count", "rows_read", "source_updated")
HELD_KEYS = ("read_at", "count")


# The record check once a process (module docstring): {(kind, file name, sha256 of the exact bytes _read_generation
# read): result}. kind "list": (set aside for contact text, the in-place rules changed a record); kind "records":
# True for a read out of its shape (set aside), False for one that passed. Filled only by validate_generation, for a
# document handed in with the hash of the bytes it was parsed from; a file whose check raises is never remembered.
_CHECKED: dict[tuple[str, str, str], object] = {}
_ABSENT = object()
RULED_KEYS = ("address_as_written", "address_basis", "town_as_written", "point_outside_box")


def clear_checked() -> None:
    """Forget every file the record check has seen in this process."""
    _CHECKED.clear()


def _memo_key(kind: str, name: str, hashes: dict | None) -> tuple[str, str, str] | None:
    digest = hashes.get(name) if isinstance(hashes, dict) else None
    return (kind, name, digest) if isinstance(digest, str) else None


def _ruled(rec: dict) -> tuple:
    """The values of a record the in-place rules may change (RULED_KEYS), an absent key told apart from null."""
    return tuple(rec.get(k, _ABSENT) for k in RULED_KEYS)


def _rules_in_place(rec: dict) -> None:
    # A read saved before a rule on addresses was added (a mail-only address, a placeholder) still loads: the rule is
    # applied to it here, as it is to every new read, and the record is kept without the value.
    without_po_box(rec)
    without_placeholders(rec)
    # A read saved before a state's box changed still loads: the outside-the-box mark is set from the present box, by
    # the function every reader's records get it from (operations.schema.mark_outside_box).
    mark_outside_box(rec)


def _check_doc(doc, sid: str, key: tuple | None = None) -> bool:
    """Raise StateError when the file does not hold a whole read; True when it does and a record fails only the last
    rule (ContactText), so the read is set aside. key: the memo's (_memo_key), only for a document parsed from the
    bytes it names. A file the memo holds is not record-checked again: its result is the remembered one, each
    record's id and source are checked, and the in-place rules run again when they changed a record of those bytes.
    A file that passes or is set aside is remembered; one that raises is not."""
    bad = StateError("state_unreadable", "a state file does not hold a whole read")
    if not isinstance(doc, dict) or not doc_keys_ok(doc) or doc["source_id"] != sid:
        raise bad
    ops, n = doc["operations"], doc["count"]
    if not isinstance(ops, list) or not isinstance(n, int) or isinstance(n, bool) or len(ops) != n or not ops:
        raise bad
    if not isinstance(doc["read_at"], str) or not isinstance(doc["version"], int):
        raise bad
    known = _CHECKED.get(key) if key is not None else None
    if known is not None:
        refused, ruled = known
        ids = set()
        for rec in ops:
            if not isinstance(rec, dict) or not isinstance(rec.get("operation_id"), str):
                raise bad
            if ruled:
                _rules_in_place(rec)
            else:
                # the box may have changed since these bytes were checked: the mark follows the present box
                mark_outside_box(rec)
            if rec["operation_id"] in ids or rec.get("source_id") != sid:
                raise bad
            ids.add(rec["operation_id"])
        return refused
    refused, ruled, ids = False, False, set()
    for rec in ops:
        if isinstance(rec, dict):
            before = _ruled(rec)
            _rules_in_place(rec)
            ruled = ruled or _ruled(rec) != before
        try:
            check_operation(rec)
        except ContactText:          # every other rule of the record holds
            refused = True
        except OperationError as e:
            raise bad from e
        if rec["operation_id"] in ids or rec["source_id"] != sid:
            raise bad
        ids.add(rec["operation_id"])
    if key is not None:
        _CHECKED[key] = (refused, ruled)
    return refused


def _check_records_doc(doc, sid: str, key: tuple | None = None) -> bool:
    """Raise StateError unless the file holds a record reader's whole read (RECORDS_DOC_KEYS, every record checked);
    False (a records read is never set aside). key: the memo's (_memo_key); a file whose exact bytes passed
    check_records in this process is not checked again but for each record's source and id, and one that passes is
    remembered."""
    from operations.record_schema import RecordError, check_records
    bad = StateError("state_unreadable", "a state file does not hold a whole read")
    if not isinstance(doc, dict) or set(doc) != RECORDS_DOC_KEYS or doc["source_id"] != sid:
        raise bad
    recs, n = doc["records"], doc["count"]
    if not isinstance(recs, list) or not isinstance(n, int) or isinstance(n, bool) or len(recs) != n or not recs:
        raise bad
    if not isinstance(doc["read_at"], str) or not isinstance(doc["version"], int):
        raise bad
    if key is not None and _CHECKED.get(key) is False:
        ids = set()
        for rec in recs:
            if not isinstance(rec, dict) or not isinstance(rec.get("record_id"), str) \
                    or rec.get("source_id") != sid or rec["record_id"] in ids:
                raise bad
            ids.add(rec["record_id"])
        return False
    try:
        check_records(recs, sid)
    except RecordError as e:
        raise bad from e
    if key is not None:
        _CHECKED[key] = False
    return False


def validate_generation(index, docs: dict, hashes: dict | None = None) -> dict:
    """The index and the files agree: every file belongs to a source the index holds, every last good and held read
    the index names is there whole with the count and time the index gives, and nothing else is. A source whose saved
    read fails only the last record rule is set aside here (module docstring), in index and docs as given; returns
    {source_id: operations set aside}. hashes ({file name: sha256 of the exact bytes the document was parsed from})
    is given by _read_generation alone: a document that comes with its hash is not record-checked again when those
    bytes were in this process (the record check once a process); every other check runs on every call, and a
    document without a hash (restore, merge_delivered) is checked whole."""
    if not isinstance(index, dict):
        raise StateError("state_unreadable", "the state index is not an object")
    set_aside = {}
    for name in docs:
        m = DOC_NAME.fullmatch(name)
        if not m or m.group(1) not in index:
            raise StateError("state_unreadable", "a state file belongs to no source of the index")
    for sid, e in list(index.items()):
        if not isinstance(e, dict) or e.get("source_id") != sid or not ENTRY_KEYS <= set(e) \
                or not isinstance(e.get("last_run"), dict) or not {"at", "outcome"} <= set(e["last_run"]):
            raise StateError("state_unreadable", "an index entry is incomplete")
        if "set_aside" in e and not _set_aside_ok(e):
            raise StateError("state_unreadable", "an index entry's set_aside is malformed")
        if e["last_good"] is None and e["held"] is None and e["last_run"]["outcome"] != "failed" \
                and "set_aside" not in e:
            raise StateError("state_unreadable", "an index entry names no read")
        refused = False
        for kind, name, keys in (("last_good", f"{sid}.json", SUMMARY_KEYS), ("held", f"{sid}.held.json", HELD_KEYS)):
            summary, doc = e[kind], docs.get(name)
            if (summary is None) != (doc is None):
                raise StateError("state_unreadable", "the index and the state files disagree")
            if doc is not None and sid in RECORD_SOURCES:
                # a record reader's saved read out of its shape (a record check made stricter) is set aside, as a
                # list's read is for contact text: that source alone is read whole again
                key = _memo_key("records", name, hashes)
                if key is not None and _CHECKED.get(key) is True:
                    refused = True          # these exact bytes were found out of shape in this process
                    continue
                try:
                    _check_records_doc(doc, sid, key)
                except StateError:
                    if key is not None:
                        _CHECKED[key] = True
                    refused = True
                    continue
            elif doc is not None:
                refused = _check_doc(doc, sid, _memo_key("list", name, hashes)) or refused
            if doc is not None:
                if not isinstance(summary, dict) or set(summary) != set(keys) \
                        or any(summary[k] != doc[k] for k in keys):
                    raise StateError("state_unreadable", "the index and the state files disagree")
        pts = docs.get(points_name(sid))
        if pts is not None and not points_doc_ok(pts, sid):
            raise StateError("state_unreadable", "a points file is not whole")
        if pts is not None and not points_belong(pts, docs.get(f"{sid}.json")):
            raise StateError("state_unreadable", "a points file belongs to no accepted read of its source")
        if refused:
            docs.pop(points_name(sid), None)        # the points go with the accepted read they belong to
            counts = [docs.pop(name) for name in (f"{sid}.json", f"{sid}.held.json") if name in docs]
            n = sum(d["count"] for d in counts if isinstance(d, dict) and type(d.get("count")) is int)
            index[sid] = {**e, "last_good": None, "held": None, "set_aside": {"count": max(n, 1)}}
            set_aside[sid] = n
    return set_aside


def _set_aside_ok(e: dict) -> bool:
    v = e["set_aside"]
    return (isinstance(v, dict) and set(v) == {"count"} and isinstance(v["count"], int)
            and not isinstance(v["count"], bool) and v["count"] > 0 and e["last_good"] is None and e["held"] is None)


def _read_generation(state_dir: Path, set_aside: dict | None = None) -> tuple[dict, dict]:
    """(index, docs), validated; a saved read set aside is reported in set_aside when given, else refused. Each file's
    bytes are hashed as they are read, for the record check once a process (validate_generation's hashes)."""
    try:
        if not state_dir.exists():
            return {}, {}
        files = {p.name: p for p in state_dir.iterdir()}
        if not files:
            return {}, {}
        if "index.json" not in files:
            raise StateError("state_unreadable", "state files without an index")
        index = _parse(files.pop("index.json").read_bytes())
        docs, hashes = {}, {}
        for name, p in files.items():
            data = p.read_bytes()
            hashes[name] = hashlib.sha256(data).hexdigest()
            docs[name] = _parse(data)
    except OSError as e:
        raise StateError("state_unreadable", "the state could not be read") from e
    aside = validate_generation(index, docs, hashes)
    if aside and set_aside is None:
        raise StateError("state_unreadable", "a saved read fails the record check")
    if set_aside is not None:
        set_aside.update(aside)
    return index, docs


def _valid(path: Path) -> bool:
    try:
        index, _docs = _read_generation(path, {})
    except StateError:
        return False
    return bool(index)


def recover(state_dir: Path) -> None:
    """Finish or undo a swap a run left unfinished, before anything else touches the state. With the state folder
    in place, leftovers beside it (<dir>.next, <dir>.old) are removed. Without it, the surviving complete generation
    wins: the new one (.next) when it is whole and valid, else the old one (.old); a folder that existed is never
    left without a generation."""
    nxt = state_dir.with_name(state_dir.name + ".next")
    old = state_dir.with_name(state_dir.name + ".old")
    try:
        if not state_dir.exists():
            for cand in (nxt, old):
                if cand.exists() and _valid(cand):
                    os.replace(cand, state_dir)
                    break
            else:
                if old.exists() or nxt.exists():
                    raise StateError("state_unreadable", "an unfinished swap left no whole generation")
        shutil.rmtree(nxt, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
    except OSError as e:
        raise StateError("state_unreadable", "an unfinished swap could not be recovered") from e


def load_generation(state_dir: Path, set_aside: dict | None = None) -> tuple[dict, dict]:
    """(index, {file name: document}) of the state directory, validated whole, after recovering an unfinished swap.
    No directory, or an empty one, is no state; anything else that cannot be read whole raises StateError. With
    set_aside (a dict), a saved read the record check refuses only for contact text is set aside in what is returned
    and named there ({source_id: count}); without it, such a state raises StateError."""
    recover(state_dir)
    return _read_generation(state_dir, set_aside)


def commit_generation(state_dir: Path, index: dict, docs: dict) -> None:
    """Write the whole generation beside the old one, read it back and validate it, then swap it in. Any failure
    leaves the old generation as it was. The read-back hashes the bytes it reads back from <dir>.next: a file is
    record-checked again unless those exact bytes were checked in this process (never the bytes written or the
    documents given)."""
    nxt = state_dir.with_name(state_dir.name + ".next")
    old = state_dir.with_name(state_dir.name + ".old")
    recover(state_dir)
    try:
        nxt.mkdir(parents=True)
        for name, doc in docs.items():
            _write(nxt / name, doc)
        _write(nxt / "index.json", index)
        _read_generation(nxt)
    except (OSError, StateError) as e:
        shutil.rmtree(nxt, ignore_errors=True)
        raise StateError("state_write", "the new state could not be written whole; the old one is kept") from e
    try:
        if state_dir.exists():
            os.replace(state_dir, old)
        try:
            os.replace(nxt, state_dir)
        except OSError:
            if old.exists() and not state_dir.exists():
                os.replace(old, state_dir)
            raise
    except OSError as e:
        shutil.rmtree(nxt, ignore_errors=True)
        raise StateError("state_write", "the new state could not be swapped in; the old one is kept") from e
    shutil.rmtree(old, ignore_errors=True)


def _doc(source_id: str, ctx: Context, res: ReadResult, records: list, version: int) -> dict:
    doc = {"source_id": source_id, "read_at": ctx.read_at, "count": len(records), "stated_count": res.stated_count,
           "rows_read": res.rows_read, "source_updated": res.source_updated, "version": version,
           "dropped": res.dropped, "notes": res.notes, "operations": records}
    if res.source_times is not None:
        doc["source_times"] = dict(res.source_times)
    if res.parts is not None:
        if not parts_ok(res.parts):
            raise ReadError("malformed", "the read's parts are not a list of distinct ids")
        doc["parts_read"] = list(res.parts)
    return doc


def _summary(doc: dict | None, keys=("read_at", "count", "stated_count", "rows_read", "source_updated")):
    return {k: doc.get(k) for k in keys} if doc else None


def _days(earlier, later) -> float:
    """Days from one UTC time to another; infinite when either cannot be read (so a whole read is due)."""
    try:
        a = datetime.strptime(earlier, "%Y-%m-%dT%H:%M:%SZ")
        b = datetime.strptime(later, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return float("inf")
    return (b - a).total_seconds() / 86400


def judge(last: dict | None, held: dict | None, n: int) -> str:
    """accept or hold, by the rule of the module docstring."""
    if held and abs(n - held["count"]) <= ACCEPT_SHARE * held["count"]:
        return "accept"
    if last and n < HOLD_SHARE * last["count"]:
        return "hold"
    return "accept"


def held_piece(held: dict | None, version) -> bool:
    """A held read that a stopped piece of the reader's current VERSION left (STOPPED_NOTE, parts_read): the read
    the next piece goes on from."""
    return (isinstance(held, dict) and held.get("version") == version and parts_ok(held.get("parts_read"))
            and stopped_reason(held.get("notes")) is not None)


def reader_headers(mod) -> dict | None:
    """The reader's own request headers (REQUEST_HEADERS: a map of header names to text), else None (HEADERS)."""
    h = getattr(mod, "REQUEST_HEADERS", None)
    if isinstance(h, dict) and h and all(isinstance(k, str) and isinstance(v, str) for k, v in h.items()):
        return dict(h)
    return None


def _count_ok(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _failed(mod, ctx: Context, kind: str, text: str, entry: dict | None = None) -> dict:
    e = dict(entry or {"source_id": mod.SOURCE_ID, "state": mod.STATE})
    e["failure"] = {"at": ctx.read_at, "kind": kind, "text": text}
    e["last_run"] = {"at": ctx.read_at, "outcome": "failed", "requests": ctx.meter.requests, "bytes": ctx.meter.bytes}
    e["saved"] = False
    return e


def run_source(mod, ctx: Context, state_dir: Path = STATE_DIR) -> dict:
    """Read one source and apply the rule; returns the source's index entry. The new generation (every file and the
    index) is written whole or not at all; state that cannot be read whole stops the source and saves nothing."""
    sid = mod.SOURCE_ID
    good, heldname = f"{sid}.json", f"{sid}.held.json"
    aside = {}
    try:
        index, docs = load_generation(state_dir, aside)
    except StateError as e:
        return _failed(mod, ctx, e.kind, error_detail(e), {"source_id": sid, "state": mod.STATE})
    kept = copy.deepcopy(index.get(sid)) or {"source_id": sid, "state": mod.STATE, "last_good": None, "held": None}
    entry = dict(index.get(sid) or {})
    last, held = docs.get(good), docs.get(heldname)
    pointsname = points_name(sid)
    outcome, failure, this_read = None, None, {}
    try:
        # a reader that keeps points for other lists' permit numbers (POINTS): asked from the saved reads as they are
        # now, before its own read; a change in what is asked makes its read whole
        ask = getattr(mod, "asked_permits", None)
        asked = ask(docs) if ask else None
        ctx.asked = asked
        ctx.headers = reader_headers(mod) or ctx.headers
        # a reader that reads on its saved read (READS_ON_SAVED) is handed a copy of its last good read, or of the held
        # read of a piece of its current VERSION (held_piece), which the next pieces go on from
        on_held = getattr(mod, "READS_ON_SAVED", False) is True and held_piece(held, mod.VERSION)
        if getattr(mod, "READS_ON_SAVED", False) is True:
            base_read = held if on_held else last
            ctx.saved = copy.deepcopy(base_read) if base_read else None
        probed = mod.probe(ctx) or {}
        upd = probed.get("source_updated")
        same = getattr(mod, "same_update", None) or (lambda a, b: a == b)    # a reader's own comparison, if it has one
        times = probed.get("source_times")              # each data set's own time, for a reader of several
        if (upd and last and not held and same(last.get("source_updated"), upd)
                and (times is None or last.get("source_times") == times)
                and last.get("version") == mod.VERSION and 0 <= _days(last.get("read_at"), ctx.read_at) < WHOLE_READ_DAYS
                and (asked is None or points_asked(docs.get(pointsname)) == asked)):
            outcome = "unchanged"
        else:
            res = mod.read(ctx, probed)
            # counted here, once a read: check_records leaves these addresses out, and counts nothing itself
            left_out = sorted(str(r.get("operation_id")) for r in res.records
                              if isinstance(r, dict) and po_box(r.get("address_as_written")))
            if left_out:
                res.notes = {**res.notes, ADDRESS_LEFT_OUT: len(left_out)}
            # likewise the placeholders check_records leaves out: counted in the read's notes, for every reader
            for note, key, rule in ((PLACEHOLDER_ADDRESSES, "address_as_written", no_address),
                                    (PLACEHOLDER_TOWNS, "town_as_written", placeholder)):
                n = sum(1 for r in res.records if isinstance(r, dict) and rule(r.get(key)))
                if n:
                    res.notes = {**res.notes, note: n}
            records = check_records(res.records)
            doc = _doc(sid, ctx, res, records, mod.VERSION)
            stopped = stopped_reason(res.notes)
            if stopped and last and stopped_reason(last.get("notes")) is None:
                verdict = "hold"        # a piece never replaces a whole last good read
            elif on_held and not stopped and len(records) >= held["count"]:
                verdict = "accept"      # the pieces built on the held read have read to the end
            else:
                verdict = judge(last, held, len(records))
            if verdict == "hold":
                docs[heldname] = doc
                outcome = "held"
            else:
                if last:
                    gone = sorted({r["operation_id"] for r in last["operations"]} - {r["operation_id"] for r in records})
                    if gone:
                        entry["left"] = ((entry.get("left") or []) + [
                            {"date": ctx.read_at[:10], "count": len(gone), "operation_ids": gone}])[-LEFT_KEEP:]
                docs[good] = doc
                docs.pop(heldname, None)
                if asked is not None and res.points is not None:
                    docs[pointsname] = {"source_id": sid, "read_at": ctx.read_at, "source_updated": res.source_updated,
                                        "version": mod.VERSION, "points": dict(sorted(res.points.items()))}
                else:
                    docs.pop(pointsname, None)      # points belong to the accepted read they were written with
                entry.pop("set_aside", None)
                outcome = ("accepted_after_hold" if held and (on_held or abs(len(records) - held["count"])
                                                              <= ACCEPT_SHARE * held["count"]) else "accepted")
                entry["dropped"], entry["notes"], entry["withheld_keys"] = res.dropped, res.notes, res.withheld
            this_read = {"rows_read": res.rows_read, "stated_count": res.stated_count, "count": len(records),
                         "dropped": res.dropped, "notes": res.notes, "withheld_keys": res.withheld}
            if left_out:
                this_read["addresses_left_out"] = left_out
    except ReadError as e:
        failure = {"at": ctx.read_at, "kind": e.kind, "text": error_detail(e)}
        if e.kind == "transport" and e.raised:
            failure["raised"] = e.raised
    except Exception as e:  # a reader's own fault: a fixed category and the class and place, never the exception's text
        failure = {"at": ctx.read_at, "kind": "error", "text": "the reader stopped on an unexpected error",
                   "raised": raised_at(e)}
    # the read is over: its barrier notes are taken and its proxy sessions end (http_fallback.take_barriers), whether
    # it was accepted or not; the notes are kept with a failure only
    try:
        from http_fallback import take_barriers
        notes = take_barriers(sid)
    except Exception:
        notes = []
    if failure:
        outcome = "failed"
        if notes:
            failure["barrier"] = "; ".join(notes)[:300]
    entry["read_at"] = (docs.get(good) or {}).get("read_at")
    entry["probed_at"] = ctx.read_at if outcome == "unchanged" else entry.get("probed_at")
    entry.update(source_id=sid, state=mod.STATE, last_good=_summary(docs.get(good)),
                 held=_summary(docs.get(heldname), ("read_at", "count")), failure=failure,
                 last_run={"at": ctx.read_at, "outcome": outcome, **this_read, "requests": ctx.meter.requests,
                           "bytes": ctx.meter.bytes,
                           **({"asked_twice": len(ctx.asked_twice)} if ctx.asked_twice else {})})
    if ctx.mac:
        entry["pieces"] = (entry.get("pieces") if _count_ok(entry.get("pieces")) else 0) + 1
    index[sid] = entry
    try:
        commit_generation(state_dir, dict(sorted(index.items())), docs)
    except StateError as e:
        return _failed(mod, ctx, e.kind, error_detail(e), kept)      # the generation that was kept, not this one
    return {**entry, "saved": True, **({"set_aside_now": aside} if aside else {})}


def _limited(sleep, limit_s: float, clock=time.monotonic):
    """The context's sleep, which refuses (ReadError budget) a pause that would end after the run's limit: every
    request but the first is preceded by a pause, so no request starts after it."""
    end = clock() + limit_s

    def pause(s: float) -> None:
        if clock() + s >= end:
            raise ReadError("budget", "the run's time limit is reached")
        sleep(s)
    return pause


def run_records(mod, ctx: Context, state_dir: Path = RECORDS_STATE_DIR, clock=time.monotonic) -> dict:
    """Read one record source (module docstring, Record readers) and apply the rules; returns its index entry. The
    new generation is written whole or not at all."""
    from operations.record_schema import RecordError, check_records, counts_by_kind
    sid = mod.SOURCE_ID
    good, heldname = f"{sid}.json", f"{sid}.held.json"
    aside = {}
    try:
        index, docs = load_generation(state_dir, aside)
    except StateError as e:
        return _failed(mod, ctx, e.kind, error_detail(e), {"source_id": sid, "state": mod.STATE})
    kept = copy.deepcopy(index.get(sid)) or {"source_id": sid, "state": mod.STATE, "last_good": None, "held": None}
    entry = dict(index.get(sid) or {})
    last, held = docs.get(good), docs.get(heldname)
    if getattr(mod, "RUN_LIMIT_S", None):
        ctx.sleep = _limited(ctx.sleep, mod.RUN_LIMIT_S, clock)
    outcome, failure, partial, this_read = None, None, None, {}
    try:
        probed = mod.probe(ctx)
        # the last whole read: the reader's own when a read of part of its archives leaves the saved read's time newer
        whole_at = mod.whole_read_at(last) if last and hasattr(mod, "whole_read_at") else (last or {}).get("read_at")
        whole = (not last or held is not None or last.get("version") != mod.VERSION
                 or not 0 <= _days(whole_at, ctx.read_at) < WHOLE_READ_DAYS)
        archives = mod.plan(last, probed, whole)
        if not archives:
            outcome = "unchanged"
        else:
            res = mod.read(ctx, probed, last, archives)
            partial = _partial_failure(res.get("failure"), ctx.read_at)
            records = check_records(res["records"], sid)
            if not records:
                raise ReadError("empty", "the read made no records")
            doc = {"source_id": sid, "read_at": ctx.read_at, "count": len(records),
                   "stated_count": res.get("stated_count"), "rows_read": res.get("rows_read"),
                   "source_updated": res.get("source_updated"), "version": mod.VERSION,
                   "dropped": res.get("dropped") or {}, "notes": res.get("notes") or {},
                   "withheld": res.get("withheld") or [], "source_times": res.get("source_times") or {},
                   "archives": res.get("archives") or {}, "records": records}
            if judge(last, held, len(records)) == "hold":
                docs[heldname] = doc
                outcome = "held"
            else:
                docs[good] = doc
                docs.pop(heldname, None)
                entry.pop("set_aside", None)
                outcome = ("accepted_after_hold" if held and abs(len(records) - held["count"])
                           <= ACCEPT_SHARE * held["count"] else "accepted")
                entry["dropped"], entry["notes"], entry["withheld_keys"] = doc["dropped"], doc["notes"], doc["withheld"]
            this_read = {"rows_read": doc["rows_read"], "stated_count": doc["stated_count"], "count": len(records),
                         "dropped": doc["dropped"], "notes": doc["notes"], "withheld_keys": doc["withheld"],
                         "archives_read": list(archives), "by_kind": counts_by_kind(records)}
    except ReadError as e:
        failure = {"at": ctx.read_at, "kind": e.kind, "text": error_detail(e)}
        if e.kind == "transport" and e.raised:
            failure["raised"] = e.raised
    except RecordError as e:
        failure = {"at": ctx.read_at, "kind": "record_check", "text": f"a record failed the check: {error_detail(e)}"}
    except Exception as e:  # a reader's own fault: a fixed category and the class and place, never the exception's text
        failure = {"at": ctx.read_at, "kind": "error", "text": "the reader stopped on an unexpected error",
                   "raised": raised_at(e)}
    try:
        from http_fallback import take_barriers
        notes = take_barriers(sid)
    except Exception:
        notes = []
    if failure:
        outcome = "failed"
    else:
        failure = partial            # the read is kept; the part it could not read is its failure
    if failure and notes:
        failure["barrier"] = "; ".join(notes)[:300]
    entry["read_at"] = (docs.get(good) or {}).get("read_at")
    entry["probed_at"] = ctx.read_at if outcome == "unchanged" else entry.get("probed_at")
    entry.update(source_id=sid, state=mod.STATE, last_good=_summary(docs.get(good)),
                 held=_summary(docs.get(heldname), ("read_at", "count")), failure=failure,
                 last_run={"at": ctx.read_at, "outcome": outcome, **this_read, "requests": ctx.meter.requests,
                           "bytes": ctx.meter.bytes,
                           **({"asked_twice": len(ctx.asked_twice)} if ctx.asked_twice else {})})
    index[sid] = entry
    try:
        commit_generation(state_dir, dict(sorted(index.items())), docs)
    except StateError as e:
        return _failed(mod, ctx, e.kind, error_detail(e), kept)
    return {**entry, "saved": True, **({"set_aside_now": aside} if aside else {})}


def _partial_failure(given, at: str) -> dict | None:
    """The failure of a read that is kept (a record reader's read of part of its archives: EPA's case archive), as the
    index holds it: {at, kind, text, raised}; a kind outside FAILURE_KINDS is error. None when the read gives none."""
    if not isinstance(given, dict):
        return None
    kind = given.get("kind") if given.get("kind") in FAILURE_KINDS else "error"
    out = {"at": at, "kind": kind, "text": str(given.get("text") or "a part of the read failed")[:300]}
    if isinstance(given.get("raised"), str) and RAISED.fullmatch(given["raised"]):
        out["raised"] = given["raised"]
    return out


def records_log_line(entry: dict) -> str:
    """One line for a record source: the outcome, the archives read, records by kind and the read's counts under
    fixed words, the last good and held reads, the failure's kind, requests and bytes; counts and ids only."""
    lg, h, f, r = entry.get("last_good") or {}, entry.get("held"), entry.get("failure"), entry["last_run"]
    parts = [f"{entry['source_id']}: {r['outcome']}"]
    if "count" in r:
        parts.append("archives read " + ", ".join(r.get("archives_read") or []))
        parts.append(f"rows read {r.get('rows_read')}, records {r['count']}"
                     + (" (" + ", ".join(f"{k} {n}" for k, n in (r.get("by_kind") or {}).items()) + ")"
                        if r.get("by_kind") else ""))
        for k in ("dropped", "notes"):
            if r.get(k):
                parts.append(f"{k} " + ", ".join(f"{a} {b}" for a, b in sorted(r[k].items())
                                                 if isinstance(b, int) and not isinstance(b, bool)))
        if r.get("withheld_keys"):
            parts.append("records withheld (rows disagree) " + ", ".join(r["withheld_keys"]))
    parts.append(f"last good {lg.get('count')} read {lg.get('read_at')}" if lg else "no last good read")
    parts.append(f"held {h['count']} read {h['read_at']}" if h else "nothing held")
    raised = f.get("raised") if f else None
    raised = f" ({raised})" if isinstance(raised, str) and RAISED.fullmatch(raised) else ""
    parts.append(f"failure {f['kind']}{raised}" if f else "no failure")
    for sid, n in sorted((entry.get("set_aside_now") or {}).items()):
        parts.append(f"saved read set aside (record check): {sid} {n} records")
    if entry.get("saved") is False:
        parts.append("state not saved")
    parts.append(f"requests {r['requests']}, bytes {r['bytes']}"
                 + (f", requests asked twice {r['asked_twice']}" if r.get("asked_twice") else ""))
    return "; ".join(parts)


def log_line(entry: dict) -> str:
    """One line a source: counts and keys only."""
    lg, h, f, r = entry.get("last_good") or {}, entry.get("held"), entry.get("failure"), entry["last_run"]
    parts = [f"{entry['source_id']}: {r['outcome']}"]
    if "rows_read" in r:
        parts.append(f"rows read {r['rows_read']} of {r['stated_count']} stated (count check passed), "
                     f"operations {r['count']}")
        for k in ("dropped", "notes"):
            if r.get(k):
                parts.append(f"{k} " + ", ".join(f"{a} {b}" for a, b in sorted(r[k].items())))
        if r.get("withheld_keys"):
            parts.append("keys withheld (rows disagree) " + ", ".join(r["withheld_keys"]))
        if r.get("addresses_left_out"):
            parts.append(f"{ADDRESS_LEFT_OUT}: " + ", ".join(r["addresses_left_out"]))
    parts.append(f"last good {lg.get('count')} read {lg.get('read_at')}" if lg else "no last good read")
    parts.append(f"held {h['count']} read {h['read_at']}" if h else "nothing held")
    raised = f.get("raised") if f else None
    raised = f" ({raised})" if isinstance(raised, str) and RAISED.fullmatch(raised) else ""
    parts.append(f"failure {f['kind']}{raised}" if f else "no failure")
    for sid, n in sorted((entry.get("set_aside_now") or {}).items()):
        parts.append(f"saved read set aside (record check): {sid} {n} operations")
    if entry.get("set_aside") and entry["source_id"] not in (entry.get("set_aside_now") or {}):
        parts.append(f"saved read set aside (record check): {entry['source_id']} {entry['set_aside']['count']} "
                     "operations, no read accepted since")
    if entry.get("saved") is False:
        parts.append("state not saved")
    parts.append(f"requests {r['requests']}, bytes {r['bytes']}"
                 + (f", requests asked twice {r['asked_twice']}" if r.get("asked_twice") else ""))
    return "; ".join(parts)


def request_cap(mod) -> int:
    """The reader's own MAX_REQUESTS when it declares one (a whole number from 1 to READER_MAX_REQUESTS), else
    MAX_REQUESTS. Any other value is not a cap: the run uses MAX_REQUESTS."""
    v = getattr(mod, "MAX_REQUESTS", None)
    if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= READER_MAX_REQUESTS:
        return v
    return MAX_REQUESTS


def load(name: str):
    import importlib
    if name not in READERS and name not in RECORD_READERS:
        raise SystemExit("no such reader")
    return importlib.import_module(f"operations.{name}")


def read_on(mod) -> str | None:
    """"mac" for a reader read on the Mac's own runner (READ_ON = "mac"), else None."""
    return "mac" if getattr(mod, "READ_ON", None) == "mac" else None


def mac_source_ids() -> set[str]:
    return {m.SOURCE_ID for m in (load(n) for n in READERS) if read_on(m)}


MAC_ONLY_LINE = "{sid}: read on the Mac's runner and delivered through R2 (not read here)"


def records_dir_beside(state_dir: Path) -> Path:
    """The record readers' state beside a lists' state: data/build/operation-records beside data/build/operations."""
    return Path(state_dir).parent / RECORDS_DIR_NAME


def run(only: str | None = None, state_dir: Path = STATE_DIR, get=None, sleep=time.sleep, mac: bool = False,
        minutes: float | None = None, stop_file: Path | None = None, parts_limit: int | None = None,
        clock=None, records_dir: Path | None = None, deadline: float | None = None, wall=time.time) -> int:
    """Every reader (or one, by module or source id), one after the other, the record readers first: the lists into
    state_dir, the record readers into records_dir (records_dir_beside(state_dir) when not given). Exit 1 when any
    failed or was not started. A reader read on the Mac's runner (READ_ON) is skipped with one line, and refused by
    name (exit 2), unless mac is set; a Mac run names one such reader and may end its read in pieces (minutes,
    stop_file, parts_limit: stopping; minutes counted by clock, time.time when not given). deadline: the job's own
    (seconds since the epoch, by wall): no reader starts after it (its line says NOT_STARTED and its state is
    untouched), and a reader that starts asks no request after it (its pauses are limited to the time left, counted
    by clock, time.monotonic when not given, as a record reader's RUN_LIMIT_S limits them)."""
    mods = [load(n) for n in (*RECORD_READERS, *READERS)]
    if only:
        mods = [m for m in mods if only in (m.SOURCE_ID, m.__name__.rsplit(".", 1)[1])]
        if not mods:
            print("no such source")
            return 2
    if mac:
        if not only or len(mods) != 1 or not read_on(mods[0]):
            print("a Mac run names one source read on the Mac's runner")
            return 2
    else:
        for m in [m for m in mods if read_on(m)]:
            print(MAC_ONLY_LINE.format(sid=m.SOURCE_ID), flush=True)
        if only and all(read_on(m) for m in mods):
            return 2
        mods = [m for m in mods if not read_on(m)]
    piece = (clock or time.time)() + minutes * 60 if mac and minutes is not None else None
    records_dir = Path(records_dir) if records_dir is not None else records_dir_beside(state_dir)
    bad = 0
    for m in mods:
        left = None if deadline is None else deadline - wall()
        if left is not None and left <= 0:
            print(f"{m.SOURCE_ID}: {NOT_STARTED}", flush=True)
            bad += 1
            continue
        ctx = Context(source_id=m.SOURCE_ID, read_at=now_iso(), meter=Meter(request_cap(m)), get=get,
                      sleep=sleep if left is None else _limited(sleep, left, clock or time.monotonic),
                      deadline=piece, stop_file=stop_file if mac else None,
                      parts_limit=parts_limit if mac else None, mac=mac)
        if m.SOURCE_ID in RECORD_SOURCES:
            entry = run_records(m, ctx, records_dir)
            print(records_log_line(entry), flush=True)
        else:
            entry = run_source(m, ctx, state_dir)
            print(log_line(entry), flush=True)
        bad += entry["failure"] is not None
    return 1 if bad else 0


# ------------------------------------------------------------------ the R2 archive

def _folder(records: bool) -> str:
    """The state's folder under the repository root: the lists' (R2 state/operations.tar.gz) or the record readers'
    (R2 state/operation-records.tar.gz)."""
    return f"data/build/{RECORDS_DIR_NAME}" if records else "data/build/operations"


def kind_problem(index: dict, records: bool) -> str | None:
    """Why a generation may not be packed or restored as the lists' state (records False) or the record readers'
    (records True), or None: the lists' state holds no record reader's source (it keeps the form the code before the
    record readers reads), and the record readers' state holds only theirs."""
    if records and any(sid not in RECORD_SOURCES for sid in index):
        return "a list's source is in the record readers' state"
    if not records and any(sid in RECORD_SOURCES for sid in index):
        return "a record reader's source is in the lists' state"
    return None


def pack(out: Path, root: Path = ROOT, records: bool = False) -> int:
    """Pack the lists' state (or, records True, the record readers') when it is a whole, valid generation of its
    kind (kind_problem); else pack nothing (exit 1)."""
    folder = _folder(records)
    state = root / folder
    try:
        index, docs = load_generation(state)         # a saved read the record check refuses is never packed
    except StateError as e:
        print(f"not packed: {error_detail(e)}")
        return 1
    if not index or not docs:
        print("not packed: no source has a read to keep")
        return 1
    why = kind_problem(index, records)
    if why:
        print(f"not packed: {why}")
        return 1
    with tarfile.open(out, "w:gz") as t:
        for name in ["index.json", *sorted(docs)]:
            t.add(state / name, arcname=f"{folder}/{name}", recursive=False)
    print(f"packed {len(docs) + 1} {'operation records' if records else 'operations'} state files")
    return 0


def member_problem(m: tarfile.TarInfo, records: bool = False) -> str | None:
    name = m.name.rstrip("/")
    if m.isdir():
        return None if name in (RECORDS_DIRS if records else STATE_DIRS) else "a directory outside the operations state"
    if not m.isfile():
        return "not a regular file"
    if not (RECORDS_MEMBER if records else STATE_MEMBER).fullmatch(name):
        return "a file outside the operations state"
    if m.size > MEMBER_MAX:
        return "a file over the size limit"
    return None


def _archive(src: Path, records: bool = False) -> tuple[dict, dict] | None:
    """(index, {file name: document}) of a state archive whose every member is a state file of its kind (the lists',
    or with records the record readers'), read whole; None (the reason printed) for anything else."""
    try:
        raw = gzip.decompress(src.read_bytes())          # the whole stream: a file cut short is refused here
    except (OSError, EOFError, gzip.BadGzipFile):
        print("not restored: the archive could not be read whole")
        return None
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as t:
            ms = t.getmembers()
            bad = [why for m in ms if (why := member_problem(m, records))]
            if bad:
                print(f"not restored: {len(bad)} members refused ({', '.join(sorted(set(bad)))})")
                return None
            files = {}
            for m in ms:
                if m.isfile():
                    f = t.extractfile(m)
                    files[m.name.rsplit("/", 1)[1]] = _parse(f.read() if f else b"")
    except (OSError, tarfile.TarError, EOFError):
        print("not restored: the archive could not be read")
        return None
    except StateError as e:
        print(f"not restored: {error_detail(e)}")
        return None
    if "index.json" not in files:
        print("not restored: the archive holds no index")
        return None
    index = files.pop("index.json")
    if not isinstance(index, dict) or not index or not files:
        print("not restored: the archive holds no source")
        return None
    return index, files


def restore(src: Path, root: Path = ROOT, records: bool = False) -> int:
    """Restore the archive under root only when every member is a state file of its kind (the lists', or with records
    the record readers') and together they are a whole, valid generation of that kind (an index and the files it
    names); else restore nothing."""
    got = _archive(src, records)
    if got is None:
        return 1
    index, files = got
    why = kind_problem(index, records)
    if why:
        print(f"not restored: {why}")
        return 1
    try:
        aside = validate_generation(index, files)       # a refused saved read is restored set aside
        commit_generation(root / _folder(records), index, files)
    except StateError as e:
        print(f"not restored: {error_detail(e)}")
        return 1
    print(f"restored {len(files) + 1} {'operation records' if records else 'operations'} state files")
    for sid, n in sorted(aside.items()):
        print(f"saved read set aside (record check): {sid} {n} operations")
    return 0


DELIVERED_STALE_DAYS = 8
NOT_READ_YET = "not read yet"


def _age_days(at, now: datetime) -> float | None:
    try:
        t = datetime.strptime(str(at), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None
    return (now - t).total_seconds() / 86400


def delivered_line(sid: str, entry: dict | None, now: datetime) -> str:
    """The refresh's line for a Mac reader's delivered read: "not read yet", or its own time, its count, the latest
    run's failure, and "stale" past DELIVERED_STALE_DAYS. Counts, times and fixed words only."""
    lg = (entry or {}).get("last_good")
    fail = (entry or {}).get("failure")
    kind = fail.get("kind") if isinstance(fail, dict) else None
    if not isinstance(lg, dict):
        return f"{sid}: {NOT_READ_YET}" + (f" (the latest run on the Mac failed: {kind})" if kind else
                                           " (no read delivered from the Mac's runner)")
    line = f"{sid}: delivered read of {lg.get('read_at')} ({lg.get('count')} operations)"
    if kind:
        line += f"; the latest run on the Mac failed: {kind}, its last good read kept"
    age = _age_days(lg.get("read_at"), now)
    if age is None or age > DELIVERED_STALE_DAYS:
        line += f"; stale: older than its weekly cadence ({DELIVERED_STALE_DAYS} days)"
    return line


def merge_delivered(src: Path | None, sid: str, state_dir: Path = STATE_DIR, now: datetime | None = None) -> int:
    """Put a Mac reader's delivered read (an archive of a generation holding that source alone) into the state in
    place of what the state held for it, as one new generation; with no file, take the source's entry out ("not read
    yet"). Exit 0 merged or not read yet, 1 nothing changed (the reason printed), 2 not a Mac reader's source id."""
    now = now or datetime.now(UTC)
    if sid not in mac_source_ids():
        print("not merged: not a source read on the Mac's runner")
        return 2
    delivered_index, delivered = {}, {}
    if src is not None and Path(src).is_file():
        got = _archive(Path(src))
        if got is None:
            return 1
        delivered_index, delivered = got
        if set(delivered_index) != {sid} or any((m := DOC_NAME.fullmatch(n)) is None or m.group(1) != sid
                                                for n in delivered):
            print("not merged: the delivered archive holds another source")
            return 1
        try:
            if validate_generation(delivered_index, delivered):
                print("not merged: the delivered read fails the record check")
                return 1
        except StateError as e:
            print(f"not merged: {error_detail(e)}")
            return 1
    try:
        index, docs = load_generation(state_dir)
        index = {k: v for k, v in index.items() if k != sid}
        docs = {n: d for n, d in docs.items() if (DOC_NAME.fullmatch(n) or [None, None])[1] != sid}
        index.update(delivered_index)
        docs.update(delivered)
        validate_generation(index, docs)
        if index or Path(state_dir).exists():
            commit_generation(state_dir, index, docs)
    except StateError as e:
        print(f"not merged: {error_detail(e)}")
        return 1
    print(delivered_line(sid, delivered_index.get(sid), now), flush=True)
    return 0


def delivered_status(sid: str, state_dir: Path = STATE_DIR) -> dict:
    """A Mac reader's source in the state, in this order: pieces (the Mac runs counted on its index entry), issues_read,
    issues_left and volumes_unlisted (the reader's status_counts of the read in progress: the held read of a piece
    where there is one, else the last good read; 0 where it gives none), stopped (the fixed word of the reason that
    read stopped before its end, STOP_WORDS, or None), source_id, read_at (the last good read's time, None for none),
    complete (true only with a last good read whose own notes say it read to the end and no held read beside it) and
    failure (the latest run's kind, or None). Counts, times and fixed words only."""
    try:
        index, docs = load_generation(state_dir)
    except StateError:
        index, docs = {}, {}
    e = index.get(sid) if isinstance(index.get(sid), dict) else {}
    lg = docs.get(f"{sid}.json") if isinstance(e.get("last_good"), dict) else None
    held = docs.get(f"{sid}.held.json") if isinstance(e.get("held"), dict) else None
    current = held if isinstance(held, dict) else lg if isinstance(lg, dict) else None
    counts = {"issues_read": 0, "issues_left": 0, "volumes_unlisted": 0}
    mod = next((m for m in (load(n) for n in READERS) if m.SOURCE_ID == sid), None)
    give = getattr(mod, "status_counts", None)
    if current is not None and callable(give):
        counts.update({k: v for k, v in (give(current) or {}).items() if k in counts and _count_ok(v)})
    why = stopped_reason(current.get("notes")) if current is not None else None
    fail = e.get("failure") if isinstance(e.get("failure"), dict) else None
    return {"pieces": e.get("pieces") if _count_ok(e.get("pieces")) else 0, **counts,
            "stopped": STOP_WORDS.get(why), "source_id": sid,
            "read_at": lg.get("read_at") if isinstance(lg, dict) else None,
            "complete": isinstance(lg, dict) and stopped_reason(lg.get("notes")) is None and held is None,
            "failure": fail.get("kind") if fail else None}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="operations.base")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--source", default="")
    r.add_argument("--mac", action="store_true")
    r.add_argument("--minutes", type=float, default=None)
    r.add_argument("--stop-file", type=Path, default=None)
    r.add_argument("--parts-limit", type=int, default=None)
    # the job's deadline in seconds since the epoch (the weekly workflow's job clock); blank: none
    r.add_argument("--deadline", default="", type=lambda s: float(s) if s.strip() else None)
    for name in ("pack", "restore"):
        s = sub.add_parser(name)
        s.add_argument("file", type=Path)
        s.add_argument("--records", action="store_true",
                       help="the record readers' state (data/build/operation-records)")
    md = sub.add_parser("merge-delivered")
    md.add_argument("--source", required=True)
    md.add_argument("file", type=Path, nargs="?", default=None)
    ds = sub.add_parser("delivered-status")
    ds.add_argument("--source", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "run":
        if a.minutes is not None and not (0 < a.minutes <= 24 * 60):
            print("--minutes is out of range")
            return 2
        return run(a.source.strip() or None, mac=a.mac, minutes=a.minutes, stop_file=a.stop_file,
                   parts_limit=a.parts_limit, deadline=a.deadline)
    if a.cmd == "merge-delivered":
        return merge_delivered(a.file, a.source.strip())
    if a.cmd == "delivered-status":
        print(json.dumps(delivered_status(a.source.strip())))       # in its own order: the counts first
        return 0
    return pack(a.file, records=a.records) if a.cmd == "pack" else restore(a.file, records=a.records)


if __name__ == "__main__":
    # -m runs this file as __main__, beside the operations.base the readers import: its main catches their ReadError
    from operations.base import main as _main
    sys.exit(_main())
