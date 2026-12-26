"""Maryland MDE's animal feeding operation enforcement actions, every one of them, as enforcement records
-> data/build/operation-records/md-mde-afo-enforcement.json (operations/record_schema.py records).

Source (registry md-mde-afo-enforcement; public, no sign-in, no token; licence Public Domain)
  The data set cjxm-kk5w on opendata.maryland.gov, "Maryland Department of the Environment - LMA Resource Management
  Program, Animal Feeding Operations Division(AFO) - Enforcement Actions": one row per enforcement action, with MDE's
  site number (site_id, "SITE NO"), the action's type (enforcement_action), its number (enforcement_action_no), the
  day it was issued, the day its case closed, a reason, a document link, a penalty type and a penalty amount. 143 rows
  on Dec. 24, 2026: "Notice of Violation (Penalty Settlement ID)" 83, "Site Complaint" 57, "Notice of Violation
  (Notice of Violation)" 2, "Notice of Violation" 1. The columns carry headings and no descriptions
  (api/views/cjxm-kk5w.json).
  "Site Complaint" is MDE's name for one of its enforcement instruments (numbered SC-O-<yy>-AF-<nnnn>): it is written
  as MDE writes it, a state action like the rest, and never read as a complaint.
  The data set's PENALTY AMOUNT column ("penalty_amount") holds the words "Administrative Penalty" on every one of its
  84 filled rows of Dec. 24, 2026, and no number; its PENALTY TYPE ("penalty_type") holds "Animal Feeding Operations
  (AFO)" on one row. Neither column is described. Both are kept as written (penalty_amount_as_written,
  penalty_type_as_written): no amount is read from them, and nothing is called assessed, settled or paid.
  MDE's complaints (data set 8shx-3frb) carry no site number and are not read.

A run: as MDE's inspections (operations/md_mde_afo_inspections.py: probe_data_set, plan_data_set, read_data_set):
the data set's rowsUpdatedAt (one request), and when it changed, its count and the whole data set as CSV, only the
columns read (COLUMNS): 3 requests. The failures and the held read are the inspections'.

Records, one per action (record_schema.py)
  record_id     <source_id>:<enforcement_action_no> (140 of 143 rows on Dec. 24, 2026); a row with no number, or one
                whose number holds a character other than letters, digits, dot, hyphen and underscore, is keyed by its
                published fields only: <site number>_<YYYYMMDD>_<type>, the type's runs of other characters written as
                one dot ("23560_20250901_Site.Complaint"). Rows of one key are one record as the inspections' are:
                SC-O-25-AF-0024 is on two rows that differ only in a penalty type one of them leaves blank (one
                record, with it).
  number        site_id, MDE's site number: the Maryland list's own key (md-mde-afo); outside the list's KEY, left
                out and counted.
  kind          state_action; kind_as_written enforcement_action, as written; reason_as_written reason.
  date          enforcement_action_issued, date_kind issued; a blank gives no date; one that is no date, before
                FIRST_YEAR or after the data set's own date is kept as written.
  closed_date   case_closed ("CASE CLOSED") as a day; one that is no date is kept as written (closed_date_as_written).
  penalty_amount_as_written, penalty_type_as_written
                penalty_amount and penalty_type, as written (above).
  report_url_as_written
                document, as written, for the download only (never opened).
  record_url    the data set's own page (opendata.maryland.gov/d/cjxm-kk5w).
  source_updated_at  the data set's rowsUpdatedAt; retrieved_at the read's time.
Not read: the site's name, street address, city, state and ZIP code, county and point (the listing names the
operation). Values are as written.
"""
from __future__ import annotations

import re

from operations import md_mde_afo_inspections as I
from operations.base import ReadError

SOURCE_ID = "md-mde-afo-enforcement"
STATE = "MD"
VERSION = 1
DATASET = "cjxm-kk5w"
PAGE_URL = f"{I.API}/d/{DATASET}"
MAX_REQUESTS = I.MAX_REQUESTS
RUN_LIMIT_S = I.RUN_LIMIT_S
COLUMNS = ("site_id", "enforcement_action", "enforcement_action_no", "enforcement_action_issued", "case_closed",
           "reason", "document", "penalty_type", "penalty_amount")
NUMBER_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
NO_NUMBER = "records keyed by their published fields (no usable action number)"


def key_of(row: dict) -> str:
    """The action number, else <site number>_<YYYYMMDD>_<type> from the published fields."""
    n = (row["enforcement_action_no"] or "").strip()
    if NUMBER_KEY.fullmatch(n):
        return n
    return "_".join((row["site_id"].strip(), I.date_part(row["enforcement_action_issued"]),
                     I.key_part(row["enforcement_action"])))


def record(key: str, row: dict, read_at: str, source_updated: str | None, latest, notes: dict) -> dict:
    rec = {"record_id": f"{SOURCE_ID}:{key}", "source_id": SOURCE_ID, "state": STATE,
           "number": row["site_id"].strip(), "kind": "state_action"}
    I.put(rec, "kind_as_written", row["enforcement_action"])
    I.put(rec, "reason_as_written", row["reason"])
    I.dated(rec, row["enforcement_action_issued"], "issued", latest, notes)
    closed, written = I.day_of(row["case_closed"], None)
    if closed:
        rec["closed_date"] = closed
    elif written:
        rec["closed_date_as_written"] = written
    I.put(rec, "penalty_amount_as_written", row["penalty_amount"])
    I.put(rec, "penalty_type_as_written", row["penalty_type"])
    if not NUMBER_KEY.fullmatch((row["enforcement_action_no"] or "").strip()):
        notes[NO_NUMBER] = notes.get(NO_NUMBER, 0) + 1
    I.put(rec, "report_url_as_written", row["document"])
    rec["record_url"] = PAGE_URL
    if source_updated:
        rec["source_updated_at"] = source_updated
    rec["retrieved_at"] = read_at
    return rec


def build(rows: list[dict], read_at: str, source_updated: str | None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped, notes, withheld) from the data set's rows."""
    notes, dropped = {}, {}
    kept, withheld = I.keyed(rows, key_of, COLUMNS, SOURCE_ID, notes, dropped)
    latest = I.file_day(source_updated)
    return ([record(k, r, read_at, source_updated, latest, notes) for k, r in kept.items()], dropped, notes,
            withheld)


def probe(ctx) -> dict:
    return I.probe_data_set(ctx, DATASET)


def plan(last: dict | None, probed: dict, whole: bool) -> tuple[str, ...]:
    return I.plan_data_set(DATASET, last, probed, whole)


def read(ctx, probed: dict, last: dict | None, archives: tuple) -> dict:
    count, rows = I.read_data_set(ctx, DATASET, COLUMNS)
    upd = probed.get("source_updated")
    records, dropped, notes, withheld = build(rows, ctx.read_at, upd)
    if not records:
        raise ReadError("empty", "the read made no records")
    return {"records": records, "rows_read": len(rows), "stated_count": count, "source_updated": upd,
            "source_times": dict(probed.get("source_times") or {}), "archives": {DATASET: probed["archives"][DATASET]},
            "dropped": dropped, "notes": notes, "withheld": withheld}
