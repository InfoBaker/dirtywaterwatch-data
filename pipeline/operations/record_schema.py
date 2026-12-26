"""The record of an agency's act at a listed feeding operation's permit or site: an inspection, an enforcement action,
a violation or a missed schedule item, as the agency's file gives it. One record per act and number; records tie to a
listing only by the number both carry (export/operation_records.py). Every reader of such records (EPA's ICIS-NPDES
files: operations/us_epa_icis_farm_history.py; the California Water Boards' enforcement actions:
operations/ca_swrcb_enforcement_animal_history.py; MDE's inspections and enforcement actions:
operations/md_mde_afo_inspections.py and operations/md_mde_afo_enforcement.py) writes records of this shape, and
operations/base.py checks every record of a read with check_record before it is saved.

A record (fields written only when present; text as the source wrote it, trailing blanks trimmed):
  record_id        <source_id>:<key>, the key from the source's own published ids (unique within a read)
  source_id        the reader's source id (the record_id's first part)
  state            the record's own state, a postal code: a record ties only to a listing of this state
  number           the number the record carries that a listing may carry too (a permit or site number)
  other_numbers    the other numbers the source enters the same act under (an act under two permits)
  kind             one of KINDS
  kind_as_written  the source's own type or code text
  kind_code        the source's own code for that type, as written
  reason_as_written
                   the source's own reason for the act, as written (MDE's inspection reason)
  agency           one of AGENCIES (the source's own flag), else agency_as_written: the source's words
  date             the source's date for the act, YYYY-MM-DD; date_kind (DATE_KINDS) says what it is
  date_as_written  a date the source wrote that is no date (unreadable, before FIRST_YEAR or after the file's own
                   date), with date_kind; a blank date gives neither date nor date_as_written
  done_date, received_date
                   a schedule item's done and received dates (YYYY-MM-DD); done_date_as_written and
                   received_date_as_written for one that is no date
  schedule_item_as_written, schedule_item_code
                   the schedule item a schedule violation is about, as written
  schedule_event_id
                   the source's own id of the schedule event a schedule violation is about, as written (EPA's
                   PERM_SCHEDULE_EVENT_ID on a permit schedule, COMP_SCHEDULE_EVENT_ID on an order's schedule): EPA's
                   file enters one schedule event under a violation record per status code as the event's status
                   changes, so records sharing it are one event (export/operation_records.py counts it once)
  amount_assessed  a penalty assessed, as the source gives it (a number), written only where the source itself calls
                   the amount assessed; amount_basis (AMOUNT_BASES) says whose amount it is and what: action (the
                   action's own penalty column; EPA's dictionary defines FED_PENALTY_ASSESSED_AMT and
                   STATE_LOCAL_PENALTY_AMT as the civil penalties "assessed or agreed to" at a formal enforcement
                   action, so a text that prints the amount says "assessed or agreed to" where it names the source's
                   word), case_conclusions (the penalties of the case the action names),
                   total_assessment (the action's total assessment, liabilities and projects together, an amount the
                   source says can change between the action's issuance and the final agreement);
                   federal_amount_assessed and state_local_amount_assessed give the other agency's column where the
                   source fills both with different amounts
  penalty_amount_as_written, penalty_type_as_written
                   the cells of a source's penalty columns that hold words or that the source does not describe, as
                   written (MDE's PENALTY AMOUNT and PENALTY TYPE): never read as an amount, never called assessed
  status_as_written, outcome_as_written
                   the source's own status and outcome words
  site_status_as_written
                   the source's status of the site at the act, as written (MDE's inspection site status)
  closed_date      the day the source lists the act's case closed (YYYY-MM-DD); closed_date_as_written for one that is
                   no date
  case_number      the case the action names, as written
  discharge_finding_ids
                   ids of the source's discharge findings that its file links the action to (the export turns them
                   into the farm waste records' event ids; never published as they are)
  same_act_event_ids
                   the event ids a farm waste reader gives a record it makes from the same act (California's release
                   reader's id for the same enforcement id; MDE's inspection report reader's id for the same report):
                   the export names those it wrote as farm waste records, and never publishes the field as it is
  title_as_written, comment_as_written, description_as_written
                   free text as written (the download carries it; a popup prints none of it)
  recommended_actions_as_written, compliance_assistance_as_written
                   the source's recommended actions and its compliance assistance mark, as written (the download
                   carries them)
  report_url_as_written
                   the source's link to the act's report as written, for the download only (MDE opens its links only
                   from its own Open Data page)
  record_url       the agency's page for the record, its facility or its data set (http or https)
  source_updated_at, retrieved_at
                   the file's own date and the read's time, apart
"""
from __future__ import annotations

import re
from datetime import date

KINDS = ("inspection", "informal_action", "formal_action", "violation", "report_schedule", "order_schedule",
         "state_action")
AGENCIES = ("state", "epa")
DATE_KINDS = ("inspection_end", "inspection_begin", "achieved", "entered", "violation", "due", "effective",
              "inspection", "issued")
AMOUNT_BASES = ("action", "case_conclusions", "total_assessment")
FIRST_YEAR = 1970
RECORD_ID = re.compile(r"([a-z]{2}-[a-z0-9-]+):([A-Za-z0-9][A-Za-z0-9._-]*)")
EVENT_ID = re.compile(r"[a-z]{2}-[a-z0-9-]+:[A-Za-z0-9][A-Za-z0-9._-]*")     # a farm waste record's event id
STATE = re.compile(r"[A-Z]{2}")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
WEB = re.compile(r"https?://[^\s]+")
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
TEXT_FIELDS = ("number", "kind_as_written", "kind_code", "reason_as_written", "agency_as_written", "date_as_written",
               "done_date_as_written", "received_date_as_written", "closed_date_as_written",
               "schedule_item_as_written", "schedule_item_code", "schedule_event_id", "penalty_amount_as_written",
               "penalty_type_as_written", "status_as_written", "outcome_as_written", "site_status_as_written",
               "case_number", "title_as_written", "comment_as_written", "description_as_written",
               "recommended_actions_as_written", "compliance_assistance_as_written", "report_url_as_written")
DAY_FIELDS = ("date", "done_date", "received_date", "closed_date")
AMOUNT_FIELDS = ("amount_assessed", "federal_amount_assessed", "state_local_amount_assessed")
LIST_FIELDS = ("other_numbers", "discharge_finding_ids", "same_act_event_ids")
FIELDS = ("record_id", "source_id", "state", "number", "other_numbers", "kind", "kind_as_written", "kind_code",
          "reason_as_written", "agency", "agency_as_written", "date", "date_kind", "date_as_written", "done_date",
          "done_date_as_written", "received_date", "received_date_as_written", "closed_date",
          "closed_date_as_written", "schedule_item_as_written", "schedule_item_code", "schedule_event_id",
          "amount_assessed",
          "amount_basis", "federal_amount_assessed", "state_local_amount_assessed", "penalty_amount_as_written",
          "penalty_type_as_written", "status_as_written", "outcome_as_written", "site_status_as_written",
          "case_number", "discharge_finding_ids", "same_act_event_ids", "title_as_written", "comment_as_written",
          "description_as_written", "recommended_actions_as_written", "compliance_assistance_as_written",
          "report_url_as_written", "record_url", "source_updated_at", "retrieved_at")
REQUIRED = ("record_id", "source_id", "state", "number", "kind", "retrieved_at")


class RecordError(ValueError):
    """A record outside its shape; the message is the pipeline's own fixed words, never a value."""


def day(v) -> bool:
    """True for a real calendar day written YYYY-MM-DD."""
    if not (isinstance(v, str) and DAY.fullmatch(v)):
        return False
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def _text(v) -> bool:
    return isinstance(v, str) and v != "" and v == v.rstrip()


def _amount(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v >= 0 and v != float("inf")


def check_record(rec) -> None:
    """Raise RecordError unless the record has its shape (module docstring)."""
    def bad(what):
        raise RecordError(f"a record's {what} is not in its form")
    if not isinstance(rec, dict):
        bad("body")
    if set(rec) - set(FIELDS):
        bad("field set")
    for k in REQUIRED:
        if k not in rec:
            bad(k)
    m = RECORD_ID.fullmatch(rec["record_id"]) if isinstance(rec["record_id"], str) else None
    if not m or m.group(1) != rec["source_id"]:
        bad("record_id")
    if not (isinstance(rec["state"], str) and STATE.fullmatch(rec["state"])):
        bad("state")
    if rec["kind"] not in KINDS:
        bad("kind")
    for k in TEXT_FIELDS:
        if k in rec and not _text(rec[k]):
            bad(k)
    for k in DAY_FIELDS:
        if k in rec and not day(rec[k]):
            bad(k)
    for k in AMOUNT_FIELDS:
        if k in rec and not _amount(rec[k]):
            bad(k)
    for k in LIST_FIELDS:
        if k in rec and not (isinstance(rec[k], list) and rec[k] and all(_text(v) for v in rec[k])
                             and len(set(rec[k])) == len(rec[k])):
            bad(k)
    if "same_act_event_ids" in rec and not all(EVENT_ID.fullmatch(v) for v in rec["same_act_event_ids"]):
        bad("same_act_event_ids")
    if "agency" in rec and (rec["agency"] not in AGENCIES or "agency_as_written" in rec):
        bad("agency")
    if "date" in rec and "date_as_written" in rec:
        bad("date")
    if ("date" in rec or "date_as_written" in rec) != ("date_kind" in rec):
        bad("date_kind")
    if "date_kind" in rec and rec["date_kind"] not in DATE_KINDS:
        bad("date_kind")
    for k in ("done_date", "received_date", "closed_date"):
        if k in rec and f"{k}_as_written" in rec:
            bad(k)
    if ("amount_assessed" in rec) != ("amount_basis" in rec) or rec.get("amount_basis", AMOUNT_BASES[0]) \
            not in AMOUNT_BASES:
        bad("amount_basis")
    if "record_url" in rec and not (isinstance(rec["record_url"], str) and WEB.fullmatch(rec["record_url"])):
        bad("record_url")
    if not (isinstance(rec["retrieved_at"], str) and TIME.fullmatch(rec["retrieved_at"])):
        bad("retrieved_at")
    if "source_updated_at" in rec and not (isinstance(rec["source_updated_at"], str)
                                           and (TIME.fullmatch(rec["source_updated_at"])
                                                or day(rec["source_updated_at"]))):
        bad("source_updated_at")


def check_records(records, source_id: str) -> list:
    """Every record passes check_record, is of this source and has an id of its own; sorted by record_id."""
    if not isinstance(records, list):
        raise RecordError("a read's records are not a list")
    ids = set()
    for rec in records:
        check_record(rec)
        if rec["source_id"] != source_id:
            raise RecordError("a record is of another source")
        if rec["record_id"] in ids:
            raise RecordError("two records share a record_id")
        ids.add(rec["record_id"])
    return sorted(records, key=lambda r: r["record_id"])


def counts_by_kind(records) -> dict:
    """{kind: records} in the order of KINDS, kinds with none left out."""
    out = {k: 0 for k in KINDS}
    for r in records:
        if isinstance(r, dict) and r.get("kind") in out:
            out[r["kind"]] += 1
    return {k: n for k, n in out.items() if n}
