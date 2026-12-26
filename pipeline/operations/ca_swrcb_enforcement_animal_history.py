"""The California Water Boards' enforcement actions at dairies and other animal facilities, every one of them, as
inspection and enforcement records -> data/build/operation-records/ca-swrcb-enforcement-animal-history.json
(operations/record_schema.py records).

Source (registry ca-swrcb-enforcement-animal-history; public, no sign-in, no key)
  The resource "Wastewater Enforcement Actions" (64f25cad-2e10-4a66-8368-79293f56c2f1) of the State Water Resources
  Control Board's data set "Surface Water - Water Quality Regulatory Information" on data.ca.gov: one row per
  enforcement action of a regional board, by its enforcement id (EID). The actions of the programs ANIWSTCOWS
  (dairies) and ANIWSTOTH (other animal facilities) are read, all of them (4,836 on Dec. 24, 2026, dated 1972 to
  2026). California's farm waste release reader (ingest/ca_swrcb_enforcement_animal.py) reads the same rows and keeps
  only the actions whose words state a release; this reader keeps every action.
  Field meanings: the board's "Wastewater Enforcement Actions Data Dictionary" (resource
  a3ac4e16-6c57-4863-9a7d-e4d183b181cb, read 2026-12-26).

A run (operations/base.py run_records, in the weekly lists job). Every request is made by the release reader's own
code, imported (ingest/ca_swrcb_enforcement_animal.py get_json and read_table: its transport call, its pause between
requests, its answer size limit, its count, its pages and its row checks; its request budget is the run's):
  the probe   the resource's description (resource_show): its metadata_modified (one request);
  the read    when metadata_modified differs from the last good read's, when the last good read is a whole read
              WHOLE_READ_DAYS old or more, or when nothing is saved: the count of the two programs' rows
              (datastore_search_sql count(*)) and every page of them ordered by the table's row id (one page on Dec.
              24, 2026: 3 requests in all, about 7 MB).
  A read fails, and the last good read stays (operations/base.py), when the release reader's code refuses it: a
  request that fails or answers an error or a redirect, an answer over its size limit or not JSON, no
  metadata_modified, a count that is not a whole number from 1 to its MAX_ROWS, a page that says it was truncated, a
  row that lacks a column the release reader reads or holds an EID that is not a whole number, an EID read twice, or
  rows that differ in number from the count; and when the pages pass its RUN_WALL_S. A read whose records number
  below nine tenths of the last good read's is held (operations/base.py). The answers' bytes are not counted in the
  run's log (the release reader's code does not count them).

Records, one per EID (record_schema.py)
  record_id     <source_id>:<EID>
  number        WDID, as written (trailing blanks trimmed): the waste discharge id the record shares with the
                California list's measures (ca_wdid). An action with no WDID carries no number a listing can carry and
                makes no record (counted, NO_NUMBER).
  kind          state_action; kind_as_written ENFORCEMENT ACTION TYPE, as written.
  agency_as_written
                AGENCY ISSUING ENF where the row gives it ("US EPA Region IX" on 12 rows of Dec. 24, 2026; the
                dictionary does not define the column). A row that shows such a record prints this agency as the
                issuer, never the Water Boards' name (the source file says so).
  date          ENF ACTION EFFECTIVE DATE ("Date that the enforcement action becomes active", MM/DD/YYYY), date_kind
                effective; a blank gives no date; one that is unreadable, before FIRST_YEAR or after the resource's own
                date (its metadata_modified day) is kept as written (date_as_written).
  status_as_written
                ENF ACTION STATUS as written: "Active" (the dictionary: actions are required by the discharger),
                "Historical" (the discharger has fulfilled the requirements), "Withdrawn" and "Superceded" (the
                board's spelling) as written.
  amount_assessed
                TOTAL ASSESSMENT AMOUNT, amount_basis total_assessment: the dictionary's "amount being assessed by the
                enforcement actions, including both through liabilities and through projects", which "can change
                between initial issuance of an enforcement action and the final agreement between the Water Board and
                the responsible party due to negotiations or Board action". An amount of 0 is no amount (counted); a
                value that is no number is left out (counted). The amounts paid are not read.
  title_as_written, description_as_written
                TITLE and DESCRIPTION as written (the board's "<CR>" marks kept), for the download.
  same_act_event_ids
                the release reader's event id for the same EID (ca-swrcb-enforcement-animal:<EID>): the export names it
                where that reader made a farm waste record of the action and the export wrote it.
  record_url    the data set's row for the EID (the release reader's row_url).
  source_updated_at  the resource's metadata_modified (UTC); retrieved_at the read's time.
Values are as written; nothing is paraphrased. Free text is kept as written (published as the board published it,
removable on request).
"""
from __future__ import annotations

import math
import re
import time
from contextlib import contextmanager
from datetime import date, datetime

import requests

from common import error_detail
from ingest import ca_swrcb_enforcement_animal as CA
from operations.base import ReadError, request_failed
from operations.schema import as_written

SOURCE_ID = "ca-swrcb-enforcement-animal-history"
STATE = "CA"
VERSION = 1
RESOURCE = CA.RESOURCE              # the archive: the board's table, by its resource id
MAX_REQUESTS = CA.MAX_REQUESTS      # the release reader's budget for the same requests
RUN_LIMIT_S = CA.RUN_WALL_S         # the release reader's own wall stops its pages
FIRST_YEAR = 1970
TYPE, STATUS, AGENCY = "ENFORCEMENT ACTION TYPE", "ENF ACTION STATUS", "AGENCY ISSUING ENF"
AMOUNT = "TOTAL ASSESSMENT AMOUNT"
CKAN_TIME = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?")
NUMBER = re.compile(r"\d+(?:\.\d+)?")

# the read's counts, in fixed words
NO_NUMBER = "actions with no WDID (no number a listing can carry), left out"
NO_DATE = "records with no date"
DATE_AS_WRITTEN = "records whose date is kept as written (no date)"
ZERO_AMOUNTS = "assessment amounts of 0, written as no amount"
NOT_AMOUNTS = "assessment amounts that are not a number, left out"
# the release reader's refusals, by the words they hold (its own fixed words), as the run's failure kinds
REFUSALS = (("budget", "budget"), ("seconds", "budget"), ("bytes", "too_large"), ("JSON", "not_json"),
            ("truncated", "page_short"), ("rows read where", "count_mismatch"), ("count", "count_mismatch"),
            ("column", "columns"), ("redirect", "refused"), ("successful result", "refused"),
            ("not a list", "not_json"))


# ------------------------------------------------------------------ requests, by the release reader's code

def _kind(words: str) -> str:
    return next((kind for key, kind in REFUSALS if key in words), "malformed")


def _move_barriers() -> None:
    """The transport notes a bot check under the release reader's source id (its code makes the request): the note
    is this reader's."""
    from http_fallback import _note_barrier, take_barriers
    for note in take_barriers(CA.SOURCE_ID):
        _note_barrier(SOURCE_ID, note)


@contextmanager
def reading():
    """The release reader's refusals and the network's failures as the run's ReadError, in fixed words."""
    from http_fallback import BotCheck
    try:
        yield
    except CA.ReadFailed as e:
        words = error_detail(e)
        raise ReadError(_kind(words), words) from e
    except BotCheck as e:
        _move_barriers()
        raise ReadError("bot_check", "the host answered a bot check; not retried") from e
    except requests.HTTPError as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status in (500, 502, 503, 504):
            raise ReadError("server_error", f"the source answered HTTP {status}") from e
        raise ReadError("refused", f"the source answered HTTP {status}" if isinstance(status, int)
                        else "the source refused the request") from e
    except (requests.RequestException, OSError) as e:
        raise request_failed(e) from e


def utc(modified: str | None) -> str | None:
    """CKAN's metadata_modified (UTC with no zone) as YYYY-MM-DDTHH:MM:SSZ."""
    m = CKAN_TIME.fullmatch(modified or "")
    return f"{m.group(1)}Z" if m else None


def probe(ctx) -> dict:
    """The resource's metadata_modified (one request)."""
    with reading():
        modified = CA.metadata_modified(CA.get_json(CA.RESOURCE_URL, {"id": CA.RESOURCE}, ctx.meter, ctx.get))
    upd = utc(modified)
    return {"archives": {RESOURCE: {"metadata_modified": modified}}, "source_updated": upd,
            "source_times": {RESOURCE: upd or ""}}


def plan(last: dict | None, probed: dict, whole: bool) -> tuple[str, ...]:
    """(RESOURCE,) when the table is to be read, () when its metadata_modified is the last good read's and no whole
    read is due."""
    saved = (last or {}).get("archives") if isinstance(last, dict) else None
    if whole or not isinstance(saved, dict) or not isinstance(last.get("records"), list):
        return (RESOURCE,)
    return () if saved.get(RESOURCE) == probed["archives"][RESOURCE] else (RESOURCE,)


# ------------------------------------------------------------------ records

def _tally(notes: dict, key: str) -> None:
    notes[key] = notes.get(key, 0) + 1


def text(v) -> str | None:
    """A cell as written, None for the data set's blanks (CA.empty: None, blank, "NaN")."""
    if CA.empty(v):
        return None
    return as_written(str(v) if not isinstance(v, str) else v)


def file_day(source_updated: str | None) -> date | None:
    try:
        return datetime.strptime(source_updated, "%Y-%m-%dT%H:%M:%SZ").date() if source_updated else None
    except ValueError:
        return None


def dated(rec: dict, row: dict, latest: date | None, notes: dict) -> None:
    written = text(row.get(CA.DATE))
    if written is None:
        _tally(notes, NO_DATE)
        return
    d = CA.action_day(row)
    if d and int(d[:4]) >= FIRST_YEAR and (latest is None or date.fromisoformat(d) <= latest):
        rec["date"], rec["date_kind"] = d, "effective"
    else:
        rec["date_as_written"], rec["date_kind"] = written, "effective"
        _tally(notes, DATE_AS_WRITTEN)


def amount_of(v, notes: dict) -> int | float | None:
    """TOTAL ASSESSMENT AMOUNT as a number above 0, else None (0 and a value that is no number counted)."""
    if CA.empty(v):
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        _tally(notes, NOT_AMOUNTS)
        return None
    if isinstance(v, str):
        if not NUMBER.fullmatch(v.strip()):
            _tally(notes, NOT_AMOUNTS)
            return None
        v = float(v.strip())
    if not math.isfinite(v) or v < 0:
        _tally(notes, NOT_AMOUNTS)
        return None
    if v == 0:
        _tally(notes, ZERO_AMOUNTS)
        return None
    return int(v) if float(v).is_integer() else float(v)


def record(row: dict, read_at: str, source_updated: str | None, latest: date | None, notes: dict) -> dict | None:
    """The record of one action, or None when it carries no WDID."""
    eid = str(row[CA.EID]).strip()
    wdid = text(row.get("WDID"))
    wdid = wdid.strip() if wdid else None
    if not wdid:
        return None
    rec = {"record_id": f"{SOURCE_ID}:{eid}", "source_id": SOURCE_ID, "state": STATE, "number": wdid,
           "kind": "state_action"}
    put = lambda k, v: rec.__setitem__(k, v) if v is not None else None  # noqa: E731
    put("kind_as_written", text(row.get(TYPE)))
    put("agency_as_written", text(row.get(AGENCY)))
    dated(rec, row, latest, notes)
    amount = amount_of(row.get(AMOUNT), notes)
    if amount is not None:
        rec["amount_assessed"], rec["amount_basis"] = amount, "total_assessment"
    put("status_as_written", text(row.get(STATUS)))
    rec["same_act_event_ids"] = [f"{CA.SOURCE_ID}:{eid}"]
    put("title_as_written", text(row.get("TITLE")))
    put("description_as_written", text(row.get("DESCRIPTION")))
    rec["record_url"] = CA.row_url(eid)
    put("source_updated_at", source_updated)
    rec["retrieved_at"] = read_at
    return rec


def build(rows: list[dict], read_at: str, source_updated: str | None) -> tuple[list[dict], dict, dict]:
    """(records, dropped, notes) from the rows the release reader's code read and checked."""
    notes, dropped = {}, {}
    latest = file_day(source_updated)
    out = []
    for row in rows:
        rec = record(row, read_at, source_updated, latest, notes)
        if rec is None:
            _tally(dropped, NO_NUMBER)
            continue
        out.append(rec)
    return out, dropped, notes


def read(ctx, probed: dict, last: dict | None, archives: tuple, clock=time.monotonic) -> dict:
    """The count and every page (the release reader's read_table): {records, rows_read, stated_count, ...}."""
    with reading():
        table = CA.read_table(ctx.meter, clock(), ctx.get, clock)
    upd = probed.get("source_updated")
    records, dropped, notes = build(table["rows"], ctx.read_at, upd)
    if not records:
        raise ReadError("empty", "the read made no records")
    return {"records": records, "rows_read": len(table["rows"]), "stated_count": table["count"],
            "source_updated": upd, "source_times": dict(probed.get("source_times") or {}),
            "archives": {RESOURCE: probed["archives"][RESOURCE]}, "dropped": dropped, "notes": notes, "withheld": []}
