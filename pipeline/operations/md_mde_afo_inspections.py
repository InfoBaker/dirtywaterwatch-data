"""Maryland MDE's animal feeding operation inspections, every one of them, as inspection records
-> data/build/operation-records/md-mde-afo-inspections.json (operations/record_schema.py records). The Maryland data set
reads shared with MDE's enforcement actions (operations/md_mde_afo_enforcement.py) are here too (probe_data_set,
plan_data_set, read_data_set, one_row).

Source (registry md-mde-afo-inspections; public, no sign-in, no token; licence Public Domain)
  The data set jtnq-pm89 on opendata.maryland.gov, "Maryland Department of the Environment - LMA Resource Management
  Program, Animal Feeding Operations Division(AFO) - Compliance": one row per inspection, with MDE's site number
  (site_id, "SITE NO"), the inspection's type, date and reason, the site's status, the site condition MDE recorded,
  the recommended actions, a compliance assistance mark (Y or N) and a link to the inspection's report (document).
  1,095 rows on Dec. 24, 2026, 1,032 with a report link. The columns carry headings and no descriptions
  (api/views/jtnq-pm89.json). MDE's farm waste release reader of the same data set (md-mde-afo-inspections-farm)
  makes a farm waste record of an inspection whose report states a release, under the report's id.

A run (operations/base.py run_records, in the weekly lists job), each request through the shared transport
(operations/base.py fetch), one a second:
  the probe   the data set's description (api/views/<id>.json): its rowsUpdatedAt (one request);
  the read    when rowsUpdatedAt differs from the last good read's, when the last good read is a whole read
              WHOLE_READ_DAYS old or more, or when nothing is saved: the data set's count (SoQL count(*)), then the
              whole data set as CSV ordered by row id, only the columns read (COLUMNS): 3 requests in all.
  A read fails, and the last good read stays (operations/base.py), when a request fails, when the count is not a
  whole number from 1 to the Maryland list's LIMIT, when the rows differ in number from the count, when a column read
  is missing or the file is malformed, or when every row is left out. A read whose records number below nine tenths
  of the last good read's is held (operations/base.py).

Records, one per inspection (record_schema.py)
  record_id     <source_id>:<report id>, the ID= of the row's report link
                (mdedataviewer.mde.state.md.us/OpenDataDocuments?ID=<n>, the Maryland list's DOCUMENT form); a row
                with no such link (63 on Dec. 24, 2026) is keyed by its published fields only:
                <site number>_<YYYYMMDD>_<reason>, the reason's runs of other characters written as one dot
                ("23560_20220315_Follow.up.Non.Compliance"). Rows of one key that repeat each other are one record;
                rows that differ only where one leaves a cell blank that another fills are one record with the filled
                cell; rows that differ otherwise are withheld, named by record id.
  number        site_id, MDE's site number: the Maryland list's own key (md-mde-afo). A row whose site number is not
                a whole number of 3 to 7 digits (the list's KEY) is left out, counted; its number is never logged.
  kind          inspection; kind_as_written inspection_type, reason_as_written inspection_reason, as written.
  date          the calendar day of inspection_date, date_kind inspection. The data set writes a clock time with it
                (10:30 on 229 rows of Dec. 24, 2026, 10:00 on 186) and does not say what the time marks: it is not
                kept. A blank gives no date; one that is no date, before FIRST_YEAR or after the data set's own date
                (its rowsUpdatedAt day) is kept as written.
  outcome_as_written
                site_condition, MDE's site condition, as written, every value alike ("Satisfactory/Compliance",
                "Noncompliance", "Corrective Actions Required", "Compliance Assistance Rendered", "Additional
                Investigation Required"); none where the row gives none.
  site_status_as_written, recommended_actions_as_written, compliance_assistance_as_written
                site_status, recommended_actions and compliance_assist_ ("COMPLIANCE ASSIST?"), as written.
  report_url_as_written
                the report link as written, for the download only: MDE opens it only from its own Open Data page (a
                reader's click from elsewhere answers "INVALID REQUEST"), and this reader never opens it.
  same_act_event_ids
                md-mde-afo-inspections-farm:<report id>: the export names it where MDE's report reader made a farm
                waste record of the inspection and the export wrote it.
  record_url    the data set's own page (opendata.maryland.gov/d/jtnq-pm89).
  source_updated_at  the data set's rowsUpdatedAt; retrieved_at the read's time.
Not read: the site's name, street address, city, state and ZIP code and county (the listing names the operation),
the media type and the permit number; complaint_tracking_no (blank on every row read). Values are as written; free
text is kept as written (published as MDE published it, removable on request).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import urlencode

from operations import md_mde_afo as MDL
from operations.base import ReadError, check_columns, csv_rows, fetch, fetch_json
from operations.schema import as_written

SOURCE_ID = "md-mde-afo-inspections"
STATE = "MD"
VERSION = 1
API = MDL.API
DATASET = "jtnq-pm89"
PAGE_URL = f"{API}/d/{DATASET}"
MAX_REQUESTS = 12            # a run is 3 requests, each with the transport's further routes
RUN_LIMIT_S = 10 * 60
FIRST_YEAR = 1970
RELEASE_SOURCE = "md-mde-afo-inspections-farm"     # MDE's report reader: event id <source>:<report id>
COLUMNS = ("site_id", "inspection_type", "inspection_date", "inspection_reason", "site_status", "site_condition",
           "recommended_actions", "document", "compliance_assist_")
DAY = re.compile(r"(\d{4}-\d{2}-\d{2})(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?")
KEY_PART = re.compile(r"[A-Za-z0-9]+")

# the read's counts, in fixed words
KEY_OUTSIDE = "rows whose site number is outside its pattern, left out"
DUPLICATES = "rows repeating another of the same key, read once"
FILLED = "rows of one key that differ only where one leaves a cell blank, read as one"
WITHHELD = "records whose rows disagree, withheld"
NO_DATE = "records with no date"
DATE_AS_WRITTEN = "records whose date is kept as written (no date)"
NO_LINK = "records keyed by their published fields (no report link)"


# ------------------------------------------------------------------ the data set (shared with the enforcement reader)

def probe_data_set(ctx, dataset: str) -> dict:
    """The data set's rowsUpdatedAt (one request): {archives, source_updated, source_times}."""
    upd = MDL.updated(fetch_json(ctx, f"{API}/api/views/{dataset}.json"))
    return {"archives": {dataset: {"rows_updated_at": upd}}, "source_updated": upd,
            "source_times": {dataset: upd or ""}}


def plan_data_set(dataset: str, last: dict | None, probed: dict, whole: bool) -> tuple[str, ...]:
    """(dataset,) when it is to be read; () when its rowsUpdatedAt is the last good read's and no whole read is due.
    A data set that gives no rowsUpdatedAt is read every run."""
    saved = (last or {}).get("archives") if isinstance(last, dict) else None
    now = probed["archives"][dataset]
    if whole or not isinstance(saved, dict) or not isinstance(last.get("records"), list) or not now.get(
            "rows_updated_at"):
        return (dataset,)
    return () if saved.get(dataset) == now else (dataset,)


def read_data_set(ctx, dataset: str, columns: tuple) -> tuple[int, list[dict]]:
    """(count, rows): the count (SoQL count(*)), then the whole data set as CSV ordered by row id, only the columns
    named; the rows must number the count and hold every column named."""
    count = MDL.count_of(fetch(ctx, f"{API}/resource/{dataset}.json?" + urlencode({"$select": "count(*)"})))
    rows = csv_rows(fetch(ctx, f"{API}/resource/{dataset}.csv?" + urlencode(
        {"$select": ",".join(columns), "$limit": MDL.LIMIT, "$order": ":id"})))
    if len(rows) != count:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the data set states {count}")
    check_columns(rows, {c: ("text", False) for c in columns})
    return count, rows


def file_day(source_updated: str | None) -> date | None:
    try:
        return datetime.strptime(source_updated, "%Y-%m-%dT%H:%M:%SZ").date() if source_updated else None
    except ValueError:
        return None


def day_of(cell, latest: date | None) -> tuple[str | None, str | None]:
    """(YYYY-MM-DD, None) for a calendar day (a clock time after it left out) from FIRST_YEAR to the data set's own
    date; (None, None) for a blank; (None, the cell as written) for anything else."""
    v = as_written(cell)
    if v is None or not v.strip():
        return None, None
    m = DAY.fullmatch(v.strip())
    if m:
        try:
            d = date.fromisoformat(m.group(1))
        except ValueError:
            d = None
        if d and d.year >= FIRST_YEAR and (latest is None or d <= latest):
            return d.isoformat(), None
    return None, v


def key_part(v: str | None) -> str:
    """A published value as a part of a key: its runs of characters other than letters and digits as one dot."""
    return ".".join(KEY_PART.findall(v or ""))


def date_part(cell) -> str:
    d, written = day_of(cell, None)
    return d.replace("-", "") if d else key_part(written)


def one_row(rows: list[dict], columns) -> tuple[dict | None, str | None]:
    """(the key's row, the note) from the rows of one key: rows alike are one (DUPLICATES); rows that differ only
    where one leaves a cell blank are one with the filled cells (FILLED); (None, WITHHELD) when they differ
    otherwise."""
    if len(rows) == 1:
        return rows[0], None
    out = {}
    for c in columns:
        vals = {as_written(r[c]) for r in rows} - {None}
        if len(vals) > 1:
            return None, WITHHELD
        out[c] = next(iter(vals)) if vals else ""
    alike = len({tuple(as_written(r[c]) for c in columns) for r in rows}) == 1
    return out, DUPLICATES if alike else FILLED


def keyed(rows: list[dict], key_of, columns, sid: str, notes: dict, dropped: dict) -> tuple[dict, list]:
    """({key: row}, withheld record ids) from the rows: a row whose site number is outside the list's KEY is left
    out (counted); the rows of one key are one row (one_row) or withheld."""
    groups: dict[str, list] = {}
    for r in rows:
        if not MDL.KEY.fullmatch((r["site_id"] or "").strip()):
            dropped[KEY_OUTSIDE] = dropped.get(KEY_OUTSIDE, 0) + 1
            continue
        groups.setdefault(key_of(r), []).append(r)
    out, withheld = {}, []
    for k, rs in sorted(groups.items()):
        row, note = one_row(rs, columns)
        if note:
            notes[note] = notes.get(note, 0) + (1 if note == WITHHELD else len(rs) - 1)
        if row is None:
            withheld.append(f"{sid}:{k}")
            continue
        out[k] = row
    if withheld:
        dropped[WITHHELD] = len(withheld)
    return out, withheld


def dated(rec: dict, cell, kind: str, latest, notes: dict) -> None:
    d, written = day_of(cell, latest)
    if d:
        rec["date"], rec["date_kind"] = d, kind
    elif written:
        rec["date_as_written"], rec["date_kind"] = written, kind
        notes[DATE_AS_WRITTEN] = notes.get(DATE_AS_WRITTEN, 0) + 1
    else:
        notes[NO_DATE] = notes.get(NO_DATE, 0) + 1


def put(rec: dict, key: str, v) -> None:
    v = as_written(v)
    if v is not None:
        rec[key] = v


# ------------------------------------------------------------------ the inspections

def report_id(row: dict) -> str | None:
    m = MDL.DOCUMENT.fullmatch((row.get("document") or "").strip())
    return m.group(1) if m else None


def key_of(row: dict) -> str:
    """The report id, else <site number>_<YYYYMMDD>_<reason> from the published fields."""
    return report_id(row) or "_".join((row["site_id"].strip(), date_part(row["inspection_date"]),
                                       key_part(row["inspection_reason"])))


def record(key: str, row: dict, read_at: str, source_updated: str | None, latest, notes: dict) -> dict:
    rec = {"record_id": f"{SOURCE_ID}:{key}", "source_id": SOURCE_ID, "state": STATE,
           "number": row["site_id"].strip(), "kind": "inspection"}
    put(rec, "kind_as_written", row["inspection_type"])
    put(rec, "reason_as_written", row["inspection_reason"])
    dated(rec, row["inspection_date"], "inspection", latest, notes)
    put(rec, "outcome_as_written", row["site_condition"])
    put(rec, "site_status_as_written", row["site_status"])
    rid = report_id(row)
    if rid:
        rec["same_act_event_ids"] = [f"{RELEASE_SOURCE}:{rid}"]
    else:
        notes[NO_LINK] = notes.get(NO_LINK, 0) + 1
    put(rec, "recommended_actions_as_written", row["recommended_actions"])
    put(rec, "compliance_assistance_as_written", row["compliance_assist_"])
    put(rec, "report_url_as_written", row["document"])
    rec["record_url"] = PAGE_URL
    if source_updated:
        rec["source_updated_at"] = source_updated
    rec["retrieved_at"] = read_at
    return rec


def build(rows: list[dict], read_at: str, source_updated: str | None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped, notes, withheld) from the data set's rows."""
    notes, dropped = {}, {}
    kept, withheld = keyed(rows, key_of, COLUMNS, SOURCE_ID, notes, dropped)
    latest = file_day(source_updated)
    return ([record(k, r, read_at, source_updated, latest, notes) for k, r in kept.items()], dropped, notes,
            withheld)


def probe(ctx) -> dict:
    return probe_data_set(ctx, DATASET)


def plan(last: dict | None, probed: dict, whole: bool) -> tuple[str, ...]:
    return plan_data_set(DATASET, last, probed, whole)


def read(ctx, probed: dict, last: dict | None, archives: tuple) -> dict:
    count, rows = read_data_set(ctx, DATASET, COLUMNS)
    upd = probed.get("source_updated")
    records, dropped, notes, withheld = build(rows, ctx.read_at, upd)
    if not records:
        raise ReadError("empty", "the read made no records")
    return {"records": records, "rows_read": len(rows), "stated_count": count, "source_updated": upd,
            "source_times": dict(probed.get("source_times") or {}), "archives": {DATASET: probed["archives"][DATASET]},
            "dropped": dropped, "notes": notes, "withheld": withheld}
