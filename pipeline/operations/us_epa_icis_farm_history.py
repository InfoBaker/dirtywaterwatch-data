"""EPA's inspection, enforcement, violation and schedule records at animal feeding operations' permits
-> data/build/operation-records/us-epa-icis-farm-history.json (operations/record_schema.py records).

Source (registry us-epa-icis-farm-history; public, no sign-in, no key; U.S. government data)
  Two archives of EPA's Enforcement and Compliance History Online (ECHO) downloads, read by HTTP range requests with
  operations/us_epa_icis_cafo.py's code (its directory read, ranges, If-Match or If-Unmodified-Since on every range,
  each member's CRC-32 and size against the directory, a range asked once more after a failure of the network):
  ZIP_URL   the ICIS-NPDES national download (us_epa_icis_cafo.ZIP_URL), members read:
              the farm permit set's members (operations/farm_permits.read_farm_permits, by import: never a selection of
              this reader's own), ICIS_FACILITIES.csv (each farm permit's STATE_CODE),
              NPDES_INSPECTIONS.csv, NPDES_INFORMAL_ENFORCEMENT_ACTIONS.csv, NPDES_FORMAL_ENFORCEMENT_ACTIONS.csv,
              NPDES_SE_VIOLATIONS.csv, NPDES_PS_VIOLATIONS.csv, NPDES_CS_VIOLATIONS.csv (the rows of the farm
              permits), and NPDES_VIOLATION_ENFORCEMENTS.csv, only for the enforcement actions EPA's file links to a
              discharge finding (measured on the archive of Dec. 20, 2026: 5,092,620 rows streamed in 6 seconds
              under 70 MB of memory; 226 rows link 199 actions at farm permits to findings).
  CASE_URL  EPA's case download, members CASE_ENFORCEMENTS.csv and CASE_ENFORCEMENT_CONCLUSIONS.csv, only the cases
              EPA's own orders at the farm permits name (the order's ENF_IDENTIFIER is the case's CASE_NUMBER).
  Field meanings: EPA's "ICIS-NPDES Download Summary and Data Element Dictionary" (us_epa_icis_cafo.DICTIONARY).

Which permits: the farm permit set's classes npdes, state and unpermitted (FARM_CLASSES), as the discharge findings'
reader (ingest/us_epa_icis_farm_sev.py) reads them. Master general permits (class master) and other permit records
(class other) make no record.

A run (operations/base.py run_records, in the weekly lists job)
  The change probe: each archive's last bytes (its size, ETag, Last-Modified and directory: two requests). An archive
  whose size, ETag and Last-Modified are those of the last good read is not read again: with both unchanged the run
  reads nothing more (outcome unchanged); with only the case archive changed, the case members are read and joined
  to the saved records; with the ICIS archive changed, both archives are read (the orders read name the cases kept).
  A read is whole at least every operations.base.WHOLE_READ_DAYS days, counted from the last read of the ICIS archive
  (whole_read_at: a read of the case archive alone leaves that clock as it was), and whenever the reader's VERSION
  changes. The saved read keeps each archive's identity and the time it was read (archives: {name: {size, etag,
  last_modified, read_at}}): the case archive's read time is kept apart from the records' retrieved_at (the ICIS
  read's), and the export's source line prints both (read_times).
  A failure of the case archive (its probe, a missing member, a member's request or check; a bot check and a spent
  budget aside, which end the read) in a read of the ICIS archive keeps the new records without their case fields,
  counted (CASES_UNREAD), saves the case archive as unread so the next run reads it alone, and is the read's failure
  (the index and the log name it; the run fails). In a read of the case archive alone it fails the read.
  Before any member range, the directories must hold every member the read takes (a missing one fails the read).
  A run starts no request after RUN_LIMIT_S and asks at most MAX_REQUESTS (a whole read is about 21 ranges, each
  asked once more at most). A read that fails keeps the last good read (operations/base.py), and one whose records
  number below nine tenths of the last good read's is held, as every list's read is.

Records, one per act (record_schema.py); rows that repeat another row in every column the reader reads are one row
(EPA's informal member repeats every notice of violation, warning letter and notice of noncompliance row for row, every
column alike: 3,463 copies at farm permits on the archive of Dec. 20, 2026). Rows of one act that differ only in their
type are one record with the types joined ("; ", in code order); rows of one act that differ in another field the record
uses are withheld, named by record id. An act whose id holds a character outside letters, digits, dot, hyphen and
underscore is left out, counted (ID_OUTSIDE).
  inspection       NPDES_INSPECTIONS, keyed by permit and ACTIVITY_ID: kind_as_written COMP_MONITOR_TYPE_DESC,
                   kind_code COMP_MONITOR_TYPE_CODE, agency STATE_EPA_FLAG (S state, E epa), date ACTUAL_END_DATE
                   (date_kind inspection_end), else ACTUAL_BEGIN_DATE (inspection_begin), outcome_as_written
                   ACTIVITY_OUTCOME_DESC.
  informal_action  NPDES_INFORMAL_ENFORCEMENT_ACTIONS, keyed by permit and ACTIVITY_ID: kind_as_written ENF_TYPE_DESC,
                   kind_code ENF_TYPE_CODE, agency AGENCY (State, EPA), date ACHIEVED_DATE (achieved).
  formal_action    NPDES_FORMAL_ENFORCEMENT_ACTIONS, keyed by permit and ACTIVITY_ID: as an informal action, date
                   SETTLEMENT_ENTERED_DATE (entered); amount_assessed the action's own penalty column
                   (FED_PENALTY_ASSESSED_AMT for an EPA action, STATE_LOCAL_PENALTY_AMT for a state one; the other
                   column when only that one is filled; the dictionary's civil penalties "assessed or agreed to" at
                   the action), amount_basis "action"; where both columns hold different
                   amounts, the other one too (federal_amount_assessed or state_local_amount_assessed). An EPA
                   action's ENF_IDENTIFIER is its case_number; the case (never a record of its own) gives it
                   status_as_written (ACTIVITY_STATUS_DESC), outcome_as_written (ENF_OUTCOME_DESC), title_as_written
                   (CASE_NAME) and description_as_written (ENF_SUMMARY_TEXT), and, when the action gives no amount,
                   the case conclusions' penalties (FED_PENALTY_ASSESSED_AMT and STATE_LOCAL_PENALTY_AMT, summed over
                   the case's conclusions), amount_basis "case_conclusions". A case whose rows disagree joins nothing.
                   An amount of 0 is no amount (counted).
  violation        NPDES_SE_VIOLATIONS of every code that is not a discharge finding (us_epa_icis_farm_sev.FINDINGS,
                   by import: those rows are farm waste records, never records here), keyed by NPDES_VIOLATION_ID:
                   kind_as_written "<VIOLATION_CODE> <VIOLATION_DESC>", kind_code VIOLATION_CODE, agency
                   SINGLE_EVENT_AGENCY_TYPE_CODE (ST6 state, EP6 epa; any other code as the dictionary words it,
                   agency_as_written), date SINGLE_EVENT_VIOLATION_DATE (violation), comment_as_written the agency's
                   comment.
  report_schedule  NPDES_PS_VIOLATIONS (permit schedules), keyed by NPDES_VIOLATION_ID: kind_as_written and
                   kind_code as a violation's, schedule_item_as_written SCHEDULE_EVENT_DESC, schedule_item_code
                   SCHEDULE_EVENT_CODE (PR003 "CAFO Annual Report"), date SCHEDULE_DATE (due), done_date ACTUAL_DATE,
                   received_date REPORT_RECEIVED_DATE, schedule_event_id PERM_SCHEDULE_EVENT_ID (EPA's file enters one
                   schedule event under a violation record per status code, C10 to C40, as its status changes: the
                   NPDES_VIOLATION_IDs of one event share it; export/operation_records.py counts the event once).
  order_schedule   NPDES_CS_VIOLATIONS (compliance schedules of orders), as a report_schedule; schedule_event_id
                   COMP_SCHEDULE_EVENT_ID.
  record_id        <source_id>:inspection-<permit>-<ACTIVITY_ID>, :informal-<permit>-<ACTIVITY_ID>,
                   :formal-<permit>-<ACTIVITY_ID>, :violation-<NPDES_VIOLATION_ID>.
  number           the permit number (NPDES_ID); other_numbers the act's other farm permits in the same member.
  state            the facility's STATE_CODE (one value over the permit's facility rows), else the permit number's
                   first two letters; a record outside the fifty states, the District of Columbia and Puerto Rico is
                   left out, counted.
  Dates            MM/DD/YYYY written YYYY-MM-DD. A blank date gives no date; a date that is unreadable, before 1970 or
                   after the ICIS archive's own date (its Last-Modified day) gives none and is kept as written
                   (date_as_written, or done_date_as_written, received_date_as_written).
  discharge_finding_ids  the discharge findings at the same permit that NPDES_VIOLATION_ENFORCEMENTS links the action
                   to (the export gives the action the farm waste record made from them).
  record_url       ECHO's detailed facility report of the permit (the discharge findings' reader's form).
  source_updated_at  the ICIS archive's Last-Modified; retrieved_at the time of the read that read the act.
Values are as written (trailing blanks trimmed); nothing is paraphrased. Contact text in free text is kept as
written (published as the agency published it, removable on request).
"""
from __future__ import annotations

import re
from datetime import date, datetime

from operations import farm_permits as FP
from operations import us_epa_icis_cafo as EPA
from common import error_detail
from operations.base import ReadError
from operations.schema import as_written

SOURCE_ID = "us-epa-icis-farm-history"
STATE = "US"                 # national: each record carries its own state
VERSION = 2                  # 2: schedule_event_id on the schedule records
ZIP_URL = EPA.ZIP_URL
CASE_URL = "https://echo.epa.gov/files/echodownloads/case_downloads.zip"
NPDES, CASES = "npdes_downloads.zip", "case_downloads.zip"     # the archives, by file name (source_times)
DFR_URL = "https://echo.epa.gov/detailed-facility-report?fid={permit}"
MAX_REQUESTS = 50            # a whole read is about 21 ranges, each asked once more at most
RUN_LIMIT_S = 20 * 60        # a run starts no request after this many seconds
FARM_CLASSES = (FP.NPDES, FP.STATE, FP.UNPERMITTED)
FIRST_YEAR = 1970
US_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
AMOUNT = re.compile(r"\d+(?:\.\d+)?")

INSPECTIONS, INFORMAL, FORMAL = ("NPDES_INSPECTIONS.csv", "NPDES_INFORMAL_ENFORCEMENT_ACTIONS.csv",
                                 "NPDES_FORMAL_ENFORCEMENT_ACTIONS.csv")
SE, PS, CS = "NPDES_SE_VIOLATIONS.csv", "NPDES_PS_VIOLATIONS.csv", "NPDES_CS_VIOLATIONS.csv"
LINKS = "NPDES_VIOLATION_ENFORCEMENTS.csv"
CASE_MEMBER, CONCLUSIONS = "CASE_ENFORCEMENTS.csv", "CASE_ENFORCEMENT_CONCLUSIONS.csv"
COLUMNS = {
    INSPECTIONS: ("NPDES_ID", "ACTIVITY_ID", "COMP_MONITOR_TYPE_CODE", "COMP_MONITOR_TYPE_DESC", "STATE_EPA_FLAG",
                  "ACTUAL_BEGIN_DATE", "ACTUAL_END_DATE", "ACTIVITY_OUTCOME_DESC"),
    INFORMAL: ("NPDES_ID", "ACTIVITY_ID", "ENF_TYPE_CODE", "ENF_TYPE_DESC", "AGENCY", "ACHIEVED_DATE"),
    FORMAL: ("NPDES_ID", "ACTIVITY_ID", "ENF_IDENTIFIER", "ENF_TYPE_CODE", "ENF_TYPE_DESC", "AGENCY",
             "SETTLEMENT_ENTERED_DATE", "FED_PENALTY_ASSESSED_AMT", "STATE_LOCAL_PENALTY_AMT"),
    SE: ("NPDES_ID", "NPDES_VIOLATION_ID", "VIOLATION_CODE", "VIOLATION_DESC", "SINGLE_EVENT_VIOLATION_DATE",
         "SINGLE_EVENT_VIOLATION_COMMENT", "SINGLE_EVENT_AGENCY_TYPE_CODE"),
    PS: ("NPDES_ID", "NPDES_VIOLATION_ID", "PERM_SCHEDULE_EVENT_ID", "VIOLATION_CODE", "VIOLATION_DESC",
         "SCHEDULE_EVENT_CODE", "SCHEDULE_EVENT_DESC", "SCHEDULE_DATE", "ACTUAL_DATE", "REPORT_RECEIVED_DATE"),
    CS: ("NPDES_ID", "NPDES_VIOLATION_ID", "COMP_SCHEDULE_EVENT_ID", "VIOLATION_CODE", "VIOLATION_DESC",
         "SCHEDULE_EVENT_CODE", "SCHEDULE_EVENT_DESC", "SCHEDULE_DATE", "ACTUAL_DATE", "REPORT_RECEIVED_DATE"),
    LINKS: ("NPDES_VIOLATION_ID", "ACTIVITY_ID"),
    CASE_MEMBER: ("CASE_NUMBER", "CASE_NAME", "ACTIVITY_STATUS_DESC", "ENF_OUTCOME_DESC", "ENF_SUMMARY_TEXT"),
    CONCLUSIONS: ("CASE_NUMBER", "FED_PENALTY_ASSESSED_AMT", "STATE_LOCAL_PENALTY_AMT"),
}
# each schedule member's column for the schedule event a violation is about
EVENT_COLUMN = {PS: "PERM_SCHEDULE_EVENT_ID", CS: "COMP_SCHEDULE_EVENT_ID"}
FACILITY_COLUMNS = ("NPDES_ID", "STATE_CODE")
NPDES_MEMBERS = (FP.SICS, FP.NAICS, EPA.COMPONENTS, EPA.PERMITS, EPA.FACILITIES, INSPECTIONS, INFORMAL, FORMAL, SE,
                 PS, CS, LINKS)
CASE_MEMBERS = (CASE_MEMBER, CONCLUSIONS)
# the type columns of each activity member: rows of one act that differ only in these are one record, types joined
TYPE_COLUMNS = {INSPECTIONS: ("COMP_MONITOR_TYPE_CODE", "COMP_MONITOR_TYPE_DESC"),
                INFORMAL: ("ENF_TYPE_CODE", "ENF_TYPE_DESC"), FORMAL: ("ENF_TYPE_CODE", "ENF_TYPE_DESC")}
KEY_PREFIX = {INSPECTIONS: "inspection", INFORMAL: "informal", FORMAL: "formal"}
KIND = {INSPECTIONS: "inspection", INFORMAL: "informal_action", FORMAL: "formal_action", SE: "violation",
        PS: "report_schedule", CS: "order_schedule"}
AGENCY_FLAG = {"S": "state", "E": "epa", "State": "state", "EPA": "epa", "ST6": "state", "EP6": "epa"}
# SINGLE_EVENT_AGENCY_TYPE_CODE in the dictionary's words (the discharge findings' reader's table, by import)
from ingest.us_epa_icis_farm_sev import AGENCY_CODES, FINDINGS  # noqa: E402
CASE_FIELDS = ("status_as_written", "outcome_as_written", "title_as_written", "description_as_written")

# the read's notes, in fixed words
DUPLICATE_ROWS = "rows repeating another in every column read, read once"
TYPES_JOINED = "acts entered under two or more types, types joined"
WITHHELD = "acts whose rows disagree, withheld"
FINDINGS_LEFT = "discharge findings (farm waste records, never records here)"
OUTSIDE = "records outside the fifty states, the District of Columbia and Puerto Rico"
NO_DATE = "records with no date"
DATE_AS_WRITTEN = "records whose date is kept as written (no date)"
ZERO_AMOUNTS = "penalty amounts of 0, written as no amount"
NOT_AMOUNTS = "penalty amounts that are not a number, left out"
CASES_JOINED = "EPA actions joined to their case"
CASES_DISAGREE = "cases whose rows disagree, joined to nothing"
LINKED = "actions linked to a discharge finding"
CASES_UNREAD = "EPA actions not joined to their case (the case archive could not be read)"
# a failure of the case archive's requests that ends the read whole: a bot check ends the source's read for the run,
# and a spent budget or run limit leaves no request for the rest
FINAL_KINDS = ("bot_check", "budget")
ID_OUTSIDE = "acts whose id is outside its form (letters, digits, dot, hyphen, underscore), left out"
ID_PART = re.compile(r"[A-Za-z0-9._-]+")


# ------------------------------------------------------------------ values

def file_day(source_updated: str | None) -> date | None:
    """The ICIS archive's own date (its Last-Modified day, UTC), or None."""
    try:
        return datetime.strptime(source_updated, "%Y-%m-%dT%H:%M:%SZ").date() if source_updated else None
    except ValueError:
        return None


def day_of(cell, latest: date | None) -> tuple[str | None, str | None]:
    """(YYYY-MM-DD, None) for a real MM/DD/YYYY date from FIRST_YEAR to the file's own date; (None, None) for a blank;
    (None, the cell as written) for anything else (unreadable, before FIRST_YEAR, after the file's date)."""
    v = as_written(cell)
    if v is None or not v.strip():
        return None, None
    m = US_DATE.fullmatch(v.strip())
    if m:
        mm, dd, yyyy = (int(x) for x in m.groups())
        try:
            d = date(yyyy, mm, dd)
        except ValueError:
            d = None
        if d and d.year >= FIRST_YEAR and (latest is None or d <= latest):
            return d.isoformat(), None
    return None, v


def amount_of(cell) -> tuple[int | float | None, str | None]:
    """(the amount as a number, None), (None, None) for a blank, (None, a note) for 0 or a cell that is no number."""
    v = (cell or "").strip()
    if not v:
        return None, None
    if not AMOUNT.fullmatch(v):
        return None, NOT_AMOUNTS
    n = float(v)
    if n == 0:
        return None, ZERO_AMOUNTS
    return (int(n) if n == int(n) else n), None


def _put(rec: dict, key: str, value) -> None:
    if value is not None and value != "" and value != []:
        rec[key] = value


def _tally(notes: dict, key: str, n: int = 1) -> None:
    if n:
        notes[key] = notes.get(key, 0) + n


def _dated(rec: dict, kind: str, cell, latest, notes: dict) -> None:
    d, written = day_of(cell, latest)
    if d:
        rec["date"], rec["date_kind"] = d, kind
    elif written:
        rec["date_as_written"], rec["date_kind"] = written, kind
        _tally(notes, DATE_AS_WRITTEN)
    else:
        _tally(notes, NO_DATE)


def _other_day(rec: dict, key: str, cell, latest) -> None:
    d, written = day_of(cell, latest)
    _put(rec, key, d)
    _put(rec, f"{key}_as_written", written)


# ------------------------------------------------------------------ acts

def acts(rows: list[dict], key) -> tuple[dict, dict]:
    """({act key: [distinct rows]}, counts {duplicates}) from a member's rows: rows that repeat another in every column
    read are one row."""
    seen, out, dup = set(), {}, 0
    for r in rows:
        t = tuple(sorted(r.items()))
        if t in seen:
            dup += 1
            continue
        seen.add(t)
        out.setdefault(key(r), []).append(r)
    return out, {DUPLICATE_ROWS: dup}


def merged(rows: list[dict], types: tuple) -> tuple[dict | None, list[tuple[str, str]]]:
    """(the act's row, its (code, type) pairs in code order), or (None, []) when its rows differ in a field other
    than the type columns."""
    rest = {tuple((k, v) for k, v in sorted(r.items()) if k not in types) for r in rows}
    if len(rest) > 1:
        return None, []
    pairs = sorted({(as_written(r[types[0]]) or "", as_written(r[types[1]]) or "") for r in rows}) if types else []
    return rows[0], pairs


def agency(rec: dict, flag) -> None:
    v = as_written(flag)
    if v is None:
        return
    if v.strip() in AGENCY_FLAG:
        rec["agency"] = AGENCY_FLAG[v.strip()]
    else:
        rec["agency_as_written"] = AGENCY_CODES.get(v.strip(), v)


def facility_states(rows: list[dict]) -> dict[str, str]:
    """{permit: state} where the permit's facility rows give one STATE_CODE."""
    seen: dict[str, set] = {}
    for f in rows:
        st = (f["STATE_CODE"] or "").strip()
        if st:
            seen.setdefault(f["NPDES_ID"], set()).add(st)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def state_of(permit: str, states: dict) -> str:
    return states.get(permit) or permit[:2].upper()


def base_record(rid: str, permit: str, kind: str, states: dict) -> dict:
    return {"record_id": f"{SOURCE_ID}:{rid}", "source_id": SOURCE_ID, "state": state_of(permit, states),
            "number": permit, "kind": kind}


def finish(rec: dict, source_updated: str | None, read_at: str) -> dict:
    rec["record_url"] = DFR_URL.format(permit=rec["number"])
    _put(rec, "source_updated_at", source_updated)
    rec["retrieved_at"] = read_at
    return rec


def activity_records(member: str, rows: list[dict], states: dict, latest, source_updated, read_at, notes: dict,
                     withheld: list) -> list[dict]:
    """The records of an activity member (inspections, informal and formal actions)."""
    types = TYPE_COLUMNS[member]
    groups, counts = acts(rows, lambda r: (r["NPDES_ID"].strip(), r["ACTIVITY_ID"].strip()))
    _tally(notes, f"{member}: {DUPLICATE_ROWS}", counts[DUPLICATE_ROWS])
    permits_of: dict[str, set] = {}
    for (permit, aid) in groups:
        permits_of.setdefault(aid, set()).add(permit)
    out = []
    for (permit, aid), rs in sorted(groups.items()):
        if not aid or not permit:
            raise ReadError("malformed", "a row has no activity id or permit number")
        if not ID_PART.fullmatch(aid):
            _tally(notes, ID_OUTSIDE)
            continue
        rid = f"{KEY_PREFIX[member]}-{permit}-{aid}"
        row, pairs = merged(rs, types)
        if row is None:
            withheld.append(f"{SOURCE_ID}:{rid}")
            continue
        if len(pairs) > 1:
            _tally(notes, f"{member}: {TYPES_JOINED}")
        rec = base_record(rid, permit, KIND[member], states)
        _put(rec, "other_numbers", sorted(permits_of[aid] - {permit}))
        _put(rec, "kind_as_written", "; ".join(t for _c, t in pairs if t))
        _put(rec, "kind_code", "; ".join(c for c, _t in pairs if c))
        if member == INSPECTIONS:
            agency(rec, row["STATE_EPA_FLAG"])
            end, begin = row["ACTUAL_END_DATE"], row["ACTUAL_BEGIN_DATE"]
            if (end or "").strip() or not (begin or "").strip():
                _dated(rec, "inspection_end", end, latest, notes)
            else:
                _dated(rec, "inspection_begin", begin, latest, notes)
            _put(rec, "outcome_as_written", as_written(row["ACTIVITY_OUTCOME_DESC"]))
        elif member == INFORMAL:
            agency(rec, row["AGENCY"])
            _dated(rec, "achieved", row["ACHIEVED_DATE"], latest, notes)
        else:
            agency(rec, row["AGENCY"])
            _dated(rec, "entered", row["SETTLEMENT_ENTERED_DATE"], latest, notes)
            penalty(rec, row, notes)
            if rec.get("agency") == "epa":
                _put(rec, "case_number", as_written((row["ENF_IDENTIFIER"] or "").strip()))
        out.append(finish(rec, source_updated, read_at))
    return out


def penalty(rec: dict, row: dict, notes: dict) -> None:
    """amount_assessed from the action's own penalty column (module docstring)."""
    fed, fed_note = amount_of(row["FED_PENALTY_ASSESSED_AMT"])
    state, state_note = amount_of(row["STATE_LOCAL_PENALTY_AMT"])
    for n in (fed_note, state_note):
        if n:
            _tally(notes, n)
    own, other, other_key = ((fed, state, "state_local_amount_assessed") if rec.get("agency") == "epa"
                             else (state, fed, "federal_amount_assessed"))
    if own is None and other is not None:
        own, other = other, None
    if own is not None:
        rec["amount_assessed"], rec["amount_basis"] = own, "action"
        if other is not None and other != own:
            rec[other_key] = other


def violation_records(member: str, rows: list[dict], states: dict, latest, source_updated, read_at, notes: dict,
                      withheld: list) -> list[dict]:
    """The records of a violation member (single-event, permit schedule and order schedule violations); the
    discharge findings are none of them."""
    groups, counts = acts(rows, lambda r: r["NPDES_VIOLATION_ID"].strip())
    _tally(notes, f"{member}: {DUPLICATE_ROWS}", counts[DUPLICATE_ROWS])
    out = []
    for vid, rs in sorted(groups.items()):
        if not vid:
            raise ReadError("malformed", "a row has no violation id")
        if not ID_PART.fullmatch(vid):
            _tally(notes, ID_OUTSIDE)
            continue
        row, _pairs = merged(rs, ())
        rid = f"violation-{vid}"
        if row is None:
            withheld.append(f"{SOURCE_ID}:{rid}")
            continue
        code = (row["VIOLATION_CODE"] or "").strip()
        if member == SE and code in FINDINGS:
            _tally(notes, FINDINGS_LEFT)
            continue
        permit = row["NPDES_ID"].strip()
        rec = base_record(rid, permit, KIND[member], states)
        desc = as_written(row["VIOLATION_DESC"])
        _put(rec, "kind_as_written", " ".join(x for x in (code, (desc or "").strip()) if x) or None)
        _put(rec, "kind_code", code or None)
        if member == SE:
            agency(rec, row["SINGLE_EVENT_AGENCY_TYPE_CODE"])
            _dated(rec, "violation", row["SINGLE_EVENT_VIOLATION_DATE"], latest, notes)
            comment = as_written(row["SINGLE_EVENT_VIOLATION_COMMENT"])
            _put(rec, "comment_as_written", comment.strip() if comment else None)
        else:
            _put(rec, "schedule_item_as_written", as_written(row["SCHEDULE_EVENT_DESC"]))
            _put(rec, "schedule_item_code", as_written((row["SCHEDULE_EVENT_CODE"] or "").strip()))
            _put(rec, "schedule_event_id", as_written((row[EVENT_COLUMN[member]] or "").strip()))
            _dated(rec, "due", row["SCHEDULE_DATE"], latest, notes)
            _other_day(rec, "done_date", row["ACTUAL_DATE"], latest)
            _other_day(rec, "received_date", row["REPORT_RECEIVED_DATE"], latest)
        out.append(finish(rec, source_updated, read_at))
    return out


# ------------------------------------------------------------------ cases

def case_table(case_rows: list[dict], conclusion_rows: list[dict], notes: dict) -> dict:
    """{case number: {status, outcome, title, summary, amount}} of the cases read; a case whose rows disagree is left
    out, counted."""
    by: dict[str, set] = {}
    for r in case_rows:
        by.setdefault(r["CASE_NUMBER"].strip(), set()).add(tuple(as_written(r[c]) for c in COLUMNS[CASE_MEMBER][1:]))
    amounts: dict[str, float] = {}
    for r in conclusion_rows:
        for c in ("FED_PENALTY_ASSESSED_AMT", "STATE_LOCAL_PENALTY_AMT"):
            n, _note = amount_of(r[c])
            if n is not None:
                amounts[r["CASE_NUMBER"].strip()] = amounts.get(r["CASE_NUMBER"].strip(), 0) + n
    out = {}
    for k, vals in by.items():
        if len(vals) > 1:
            _tally(notes, CASES_DISAGREE)
            continue
        name, status, outcome, summary = next(iter(vals))
        a = amounts.get(k)
        out[k] = {"status": status, "outcome": outcome, "title": name, "summary": summary,
                  "amount": (int(a) if a is not None and a == int(a) else a)}
    return out


def unjoin(rec: dict) -> dict:
    """The record without what a case gave it (an EPA action's case fields, and an amount taken from the case's
    conclusions); any other record as it is."""
    if rec.get("kind") != "formal_action" or not rec.get("case_number"):
        return dict(rec)
    out = {k: v for k, v in rec.items() if k not in CASE_FIELDS}
    if out.get("amount_basis") == "case_conclusions":
        out.pop("amount_assessed", None)
        out.pop("amount_basis", None)
    return out


def join_cases(records: list[dict], cases: dict, notes: dict) -> list[dict]:
    """Each EPA action with a case the case file holds, with the case's status, outcome, name, summary and, where the
    action gives no amount, the case conclusions' penalties. A case is never a record of its own."""
    out = []
    for rec in records:
        rec = unjoin(rec)
        case = cases.get(rec.get("case_number")) if rec.get("kind") == "formal_action" else None
        if case:
            _tally(notes, CASES_JOINED)
            for field, key in zip(CASE_FIELDS, ("status", "outcome", "title", "summary")):
                _put(rec, field, case[key])
            if "amount_assessed" not in rec and case.get("amount") is not None:
                rec["amount_assessed"], rec["amount_basis"] = case["amount"], "case_conclusions"
        out.append(rec)
    return out


# ------------------------------------------------------------------ the read

def identity(archive: dict | None) -> dict | None:
    """An archive's identity (size, ETag, Last-Modified), from the probe's directory or the saved read's entry (which
    also keeps the time the archive was read, read_at)."""
    return {k: archive.get(k) for k in ("size", "etag", "last_modified")} if archive else None


def whole_read_at(last: dict | None) -> str | None:
    """The time of the last read of the ICIS archive (the saved entry's read_at), from which operations/base.py counts
    WHOLE_READ_DAYS: a read of the case archive alone joins the cases anew and leaves that clock where it was. The
    saved read's own read_at where the entry keeps none."""
    if not isinstance(last, dict):
        return None
    entry = (last.get("archives") or {}).get(NPDES) if isinstance(last.get("archives"), dict) else None
    at = entry.get("read_at") if isinstance(entry, dict) else None
    return at if isinstance(at, str) else last.get("read_at")


def probe(ctx) -> dict:
    """Both archives' directories (two requests): their identities and Last-Modified (source_times). A failure of the
    case archive's request (other than a bot check or the budget, which end the run's read) is kept as case_failure
    with no case archive: the ICIS archive's records are still read when it changed (read)."""
    npdes = EPA.archive_info(ctx)
    try:
        cases, failure = EPA.archive_info(ctx, CASE_URL), None
    except ReadError as e:
        if e.kind in FINAL_KINDS:
            raise
        cases, failure = None, e
    times = {NPDES: npdes["source_updated"] or ""}
    if cases is not None:
        times[CASES] = cases["source_updated"] or ""
    return {"archives": {NPDES: npdes, CASES: cases}, "source_updated": npdes["source_updated"],
            "source_times": times, "case_failure": failure}


def plan(last: dict | None, probed: dict, whole: bool) -> tuple[str, ...]:
    """The archives to read: () when both are those of the last good read, (CASES,) when only the case archive
    changed, both otherwise (no usable last good read, a whole read due, the ICIS archive changed). With the ICIS
    archive unchanged and the case archive's probe failed, the read fails (the last good read stays)."""
    saved = (last or {}).get("archives") if isinstance(last, dict) else None
    if whole or not isinstance(saved, dict) or not isinstance(last.get("records"), list):
        return (NPDES, CASES)
    now = {k: identity(v) for k, v in probed["archives"].items()}
    if identity(saved.get(NPDES)) != now[NPDES]:
        return (NPDES, CASES)
    if probed.get("case_failure") is not None:
        raise probed["case_failure"]
    return () if identity(saved.get(CASES)) == now[CASES] else (CASES,)


def check_members(archive: dict, names) -> None:
    for name in names:
        if name not in (archive.get("members") or {}):
            raise ReadError("columns", "the archive holds no member the reader reads")


def read_npdes(ctx, archive: dict, notes: dict, withheld: list) -> tuple[list[dict], int, dict]:
    """(records before the cases are joined, rows read in the record members, counts) from the ICIS archive."""
    check_members(archive, NPDES_MEMBERS)
    classes = FP.read_farm_permits(ctx, archive)
    farm = {k for k, (cls, _w) in classes.items() if cls in FARM_CLASSES}
    if not farm:
        raise ReadError("empty", "the farm permit set holds no farm permit")
    facilities, _n = EPA.member_rows(ctx, archive, EPA.FACILITIES, FACILITY_COLUMNS, lambda f: f["NPDES_ID"] in farm)
    states = facility_states(facilities)
    latest = file_day(archive.get("source_updated"))
    upd, at = archive.get("source_updated"), ctx.read_at
    records, rows_read = [], 0
    keep = lambda r: r["NPDES_ID"].strip() in farm  # noqa: E731
    finding_permit: dict[str, str] = {}
    for member in (INSPECTIONS, INFORMAL, FORMAL):
        rows, n = EPA.member_rows(ctx, archive, member, COLUMNS[member], keep)
        rows_read += n
        _tally(notes, f"{member}: rows at farm permits", len(rows))
        records += activity_records(member, rows, states, latest, upd, at, notes, withheld)
    for member in (SE, PS, CS):
        rows, n = EPA.member_rows(ctx, archive, member, COLUMNS[member], keep)
        rows_read += n
        _tally(notes, f"{member}: rows at farm permits", len(rows))
        if member == SE:
            finding_permit = {r["NPDES_VIOLATION_ID"].strip(): r["NPDES_ID"].strip() for r in rows
                              if (r["VIOLATION_CODE"] or "").strip() in FINDINGS}
        records += violation_records(member, rows, states, latest, upd, at, notes, withheld)
    actions = {r["record_id"].rsplit("-", 1)[1] for r in records if r["kind"] in ("informal_action", "formal_action")}
    links, _n = EPA.member_rows(ctx, archive, LINKS, COLUMNS[LINKS],
                                lambda r: r["NPDES_VIOLATION_ID"].strip() in finding_permit
                                and r["ACTIVITY_ID"].strip() in actions)
    linked: dict[tuple[str, str], set] = {}
    for r in links:
        vid, aid = r["NPDES_VIOLATION_ID"].strip(), r["ACTIVITY_ID"].strip()
        linked.setdefault((aid, finding_permit[vid]), set()).add(vid)
    out = []
    for rec in records:
        if rec["state"] not in EPA.JURISDICTIONS:
            _tally(notes, OUTSIDE)
            continue
        if rec["kind"] in ("informal_action", "formal_action"):
            vids = linked.get((rec["record_id"].rsplit("-", 1)[1], rec["number"]))
            if vids:
                rec["discharge_finding_ids"] = sorted(vids, key=lambda v: (len(v), v))
                _tally(notes, LINKED)
        out.append(rec)
    return out, rows_read, {"farm_permits": len(farm), "permits_decided": len(classes)}


def read_cases(ctx, archive: dict, records: list[dict], notes: dict) -> dict:
    """The cases the EPA actions name, from the case archive."""
    check_members(archive, CASE_MEMBERS)
    named = {r["case_number"] for r in records if r.get("case_number")}
    keep = lambda r: r["CASE_NUMBER"].strip() in named  # noqa: E731
    case_rows, _n = EPA.member_rows(ctx, archive, CASE_MEMBER, COLUMNS[CASE_MEMBER], keep)
    conclusion_rows, _n = EPA.member_rows(ctx, archive, CONCLUSIONS, COLUMNS[CONCLUSIONS], keep)
    return case_table(case_rows, conclusion_rows, notes)


def read(ctx, probed: dict, last: dict | None, archives: tuple) -> dict:
    """A read of the archives named (plan): {records, rows_read, stated_count, source_updated, source_times,
    archives, dropped, notes, withheld, failure}. With the ICIS archive unread, the last good read's records are joined
    to the cases read anew. archives keeps each archive's identity and the time this read or an earlier one read it
    (read_at). A failure of the case archive (its probe, a missing member, a member's request or check) in a read of
    the ICIS archive keeps the new records without their cases (counted, CASES_UNREAD; the case archive saved as unread,
    so the next run reads it) and is the read's failure (operations/base.py run_records); in a read of the case
    archive alone it fails the read."""
    notes, withheld, dropped = {}, [], {}
    arch = probed["archives"]
    case_failure = probed.get("case_failure")
    if case_failure is None:
        try:
            check_members(arch[CASES], CASE_MEMBERS)
        except ReadError as e:
            case_failure = e
    if NPDES in archives:
        check_members(arch[NPDES], NPDES_MEMBERS)
        records, rows_read, counts = read_npdes(ctx, arch[NPDES], notes, withheld)
        notes.update(counts)
        saved_archives = {NPDES: {**identity(arch[NPDES]), "read_at": ctx.read_at}}
        source_updated = arch[NPDES].get("source_updated")
        times = {NPDES: probed["source_times"][NPDES]}
    else:
        if case_failure is not None:
            raise case_failure
        records = [unjoin(r) for r in last["records"]]
        rows_read, source_updated = last.get("rows_read"), last.get("source_updated")
        saved_archives = {NPDES: (last.get("archives") or {}).get(NPDES)}
        times = {NPDES: (last.get("source_times") or {}).get(NPDES, "")}
        notes.update({k: v for k, v in (last.get("notes") or {}).items()
                      if k not in (CASES_JOINED, CASES_DISAGREE, CASES_UNREAD)})
        withheld = list(last.get("withheld") or [])
        dropped = dict(last.get("dropped") or {})
    for k in (CASES_JOINED, CASES_DISAGREE, CASES_UNREAD):
        notes.pop(k, None)
    cases = None
    if case_failure is None:
        try:
            cases = read_cases(ctx, arch[CASES], records, notes)
        except ReadError as e:
            if e.kind in FINAL_KINDS or NPDES not in archives:
                raise
            case_failure = e
    failure = None
    if case_failure is None:
        records = join_cases(records, cases, notes)
        saved_archives[CASES] = {**identity(arch[CASES]), "read_at": ctx.read_at}
        times[CASES] = probed["source_times"][CASES]
    else:
        for k in (CASES_JOINED, CASES_DISAGREE):
            notes.pop(k, None)
        records = [unjoin(r) for r in records]
        _tally(notes, CASES_UNREAD, sum(1 for r in records if r.get("kind") == "formal_action"
                                        and r.get("case_number")))
        saved_archives[CASES] = None
        failure = {"kind": case_failure.kind,
                   "text": f"the case archive: {error_detail(case_failure)}; the ICIS records are kept without their "
                           f"cases"}
        if case_failure.kind == "transport" and case_failure.raised:
            failure["raised"] = case_failure.raised
    if not records:
        raise ReadError("empty", "the read made no records")
    if withheld:
        dropped[WITHHELD] = len(withheld)
    return {"records": records, "rows_read": rows_read, "stated_count": None, "source_updated": source_updated,
            "source_times": times, "archives": saved_archives, "dropped": dropped, "notes": notes,
            "withheld": sorted(withheld), "failure": failure}
