"""Complaints that the Maryland Department of the Environment's (MDE) Animal Feeding Operations Division lists, as farm
waste complaints -> data/build/events/md-mde-afo-complaints-farm.json.

Source (registry md-mde-afo-complaints-farm; public, no sign-in, no token; licence Public Domain)
  The data set 8shx-3frb on opendata.maryland.gov, "Maryland Department of the Environment - LMA Resource Management
  Program, Animal Feeding Operations Division(AFO) - Complaints" (read 2026-12-26 at api/views/8shx-3frb.json). One row
  is a complaint: its number (complaint, "COMPLAINT ID"), MDE's type (complaint_type: "Agricultural", "Odor",
  "Possible Permit Violation"), the day MDE received it (recieved_date, "RECIEVED DATE", as MDE spells it), the
  incident's day (incident_date, which MDE titles "COMPLAINT DATE"), the program (media, "SWP-AFO"), the county, the
  day the case was closed (incident_closed_date), its status (incident_status_desc: "Under Investigation", "Incident
  Closed - No further action", "Incident Closed-Clean-up Completed", "Clean-up Initiated", "Referred to Outside
  Agency", "Incident Closed-No Violation Observed") and the ZIP code. No site number, no address, no description, no
  water. 14 rows on 2026-12-26 (12 complaints: 242409 is served twice the same; 222131 twice, received 2024-02-12 and
  2024-02-15), received Nov. 14, 2022, to Feb. 4, 2025.

A run (each request through the shared transport, one at a time, PAUSE_S apart, counted in meta.requests)
  As the violations reader reads its own data set (ingest/md_mde_afo_violations.py): the description once in CHECK_H
  (20) hours; when its rowsUpdatedAt changed, or nothing is saved, the count (count(*)) and every row in one answer
  ($limit LIMIT, ordered by :id): 3 requests and about 15 KB. A read fails, and nothing of it is folded (the saved
  records stay; meta.errors; the feed's health false until a read succeeds), when a request fails or answers an
  error or a redirect, an answer passes MAX_BYTES or is not JSON of the expected shape, the description lacks a
  column the reader uses (NEEDED) or a rowsUpdatedAt, the count is not a whole number or is above LIMIT, the rows
  differ in number from the count, a row lacks its number or holds a received date that is not a date, or the rows
  number fewer than SHORT_SHARE (nine tenths) of the last good read's.

Which complaints (MDE's type, fixed words; never a model)
  Every complaint the division lists is about an animal feeding operation (media SWP-AFO). An "Odor" complaint is left
  out and counted (meta.left_out), as the farm complaint readers leave out an odour alone
  (tx_tceq_complaints_livestock "odour_flies_or_dust", ar_deq_complaints_livestock "odour or dust alone",
  mi_egle_peas_farm "odor_or_air"): an odour is a release to the air, not of waste to land or water. Every other type
  ("Agricultural", "Possible Permit Violation" and any new one) is kept as a complaint.

Records (one per complaint number; event id md-mde-afo-complaints-farm:<number>; event_type farm_release; status
"unknown"; no start, no end, no point)
  - record_kind "complaint" (complaint, not confirmed): the list says what was complained of only by MDE's type; it
    gives no finding. water_reached "not stated", animal "not stated". MDE's status as written in
    farm.case_status_as_written; a closed date is never an end.
  - reported_at: the day MDE received the complaint (recieved_date; the earliest of a number's rows), day precision,
    as Maryland's date (America/New_York). The data set's incident_date, which MDE titles "COMPLAINT DATE", is the
    complaint's date under MDE's own title: farm.complaint_date (the day) with farm.complaint_date_title, for the
    record to print beside the received day. It is never the start of a release, and some rows give a received day
    after the closed day (242480: complaint date 2023-06-07, closed 2023-06-09, received 2024-04-11). raw keeps it as
    written.
  - Place: the county (raw.county "<Name> County") places the record on the state's and the county's lists, as the
    county-only complaint readers do (nc_deq_afo_complaints, tx_tceq_complaints_livestock); the ZIP code stays in raw.
    No point is given and none is determined. The list carries no site number, so a complaint ties to no listed
    operation.
  - Rows of one number: kept once each (a row served twice is counted in raw.repeated_rows), every row in raw.rows. A
    number a later good read no longer lists keeps its record (raw.no_longer_listed_since).
  - source_url: the data set's rows for the number (resource/8shx-3frb.json?complaint=<n>).

Run from pipeline/: python -m ingest.md_mde_afo_complaints [--at ISO] [--state PATH] [--out PATH] [--rows ANSWER.json]
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, http_get, now_iso, read_json, write_events
from common import write_json
from ingest import md_mde_afo_violations as M
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "md-mde-afo-complaints-farm"
API = "https://opendata.maryland.gov"
DATASET = "8shx-3frb"
META_URL = f"{API}/api/views/{DATASET}.json"
ROWS_URL = f"{API}/resource/{DATASET}.json"
PAGE_URL = f"{API}/d/{DATASET}"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
AUTHORITY = "Maryland Department of the Environment, Animal Feeding Operations Division (a complaint it received)"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
CHECK_H = 20
LIMIT = 10_000
MAX_BYTES = 5_000_000
SHORT_SHARE = 0.9
PAUSE_S = 1.0
MAX_REQUESTS = 12
NEEDED = ("complaint", "complaint_type", "recieved_date", "incident_date", "county", "incident_closed_date",
          "incident_status_desc", "incident_zip")
LEFT_OUT_TYPES = {"odor": "odor"}       # MDE's type (lower case) -> the left-out reason
LEFT_OUT_WORDS = LeftOutLabels({"odor": "an odor complaint"})
TIME_NOTE = ("The data set's dates have no time zone; each is read as Maryland's date (America/New_York). "
             "recieved_date is the day MDE received the complaint.")
RECORD_NOTE = ("A complaint the Maryland Department of the Environment's animal feeding operation division lists, with "
               "its type and status as the department gives them. The list gives no finding and no description.")
DATE_BASIS = "recieved_date, the day MDE received the complaint"
INCIDENT_NOTE = ("MDE's incident date, which the data set titles COMPLAINT DATE, as written: the complaint's date under "
                 "MDE's title, never the start of a release. The record is dated by the day MDE received the complaint.")
COMPLAINT_DATE_TITLE = "COMPLAINT DATE"     # MDE's own title of incident_date (/api/views/8shx-3frb.json columns)


class ReadFailed(ValueError):
    """A read that cannot be folded."""


def _norm(v) -> str:
    return M._norm(v if isinstance(v, str) else "")


def get_json(url: str, params: dict | None, counter: Requests, get=None):
    """One GET by the shared transport, counted, PAUSE_S after the last; a redirect or an error answer fails."""
    time.sleep(PAUSE_S)
    if not counter.take():
        raise ReadFailed("the run's request budget is spent")
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers={**HEADERS, "Accept": "application/json"},
                 timeout=(20, 120), params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise ReadFailed("the data set answered with a redirect")
        r.raise_for_status()
        try:
            return M._bounded_json(r)
        except M.ReadFailed as e:
            raise ReadFailed(str(e)) from e
    finally:
        r.close()


def check_description(desc) -> str:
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


def number_of(row: dict) -> str | None:
    n = _norm(row.get("complaint"))
    return n if M.SITE.fullmatch(n) else None


def check_rows(rows, count: int) -> list[dict]:
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ReadFailed("the data set's rows are not a list of objects")
    if len(rows) != count:
        raise ReadFailed(f"{len(rows)} rows read where the data set states {count}")
    for r in rows:
        if number_of(r) is None:
            raise ReadFailed("a row lacks its complaint number or holds one that is not a number")
        if not M.day_of(r.get("recieved_date")):
            raise ReadFailed("a row's received date is not a date")
    return rows


def read_dataset(counter: Requests, get=None) -> dict:
    try:
        count = M.count_of(get_json(ROWS_URL, {"$select": "count(*)"}, counter, get))
    except M.ReadFailed as e:
        raise ReadFailed(str(e)) from e
    rows = check_rows(get_json(ROWS_URL, {"$limit": LIMIT, "$order": ":id"}, counter, get), count)
    return {"count": count, "rows": rows}


def fold(state: dict, rows: list[dict], at: str) -> dict:
    prev = (state.get("dataset") or {}).get("count")
    if prev and len(rows) < SHORT_SHARE * prev:
        raise ReadFailed(f"the data set holds {len(rows)} rows where the last read held {prev}: a short read, the "
                         "saved records stay")
    saved = state.setdefault("complaints", {})
    by_num: dict[str, list[dict]] = {}
    served: dict[str, int] = {}
    for r in rows:
        n = number_of(r)
        served[n] = served.get(n, 0) + 1
        group = by_num.setdefault(n, [])
        if r not in group:
            group.append(r)
    for n, group in by_num.items():
        c = saved.setdefault(n, {"first_seen_at": at})
        old = [x for x in c.get("rows") or [] if x.get("row") not in group]
        kept = [{"row": r, "first_seen_at": next((x.get("first_seen_at") for x in c.get("rows") or []
                                                  if x.get("row") == r), at)} for r in group]
        kept += [{**x, "gone_at": x.get("gone_at") or at} for x in old]
        c.update(rows=kept, last_seen_at=at, repeated_rows=served[n] - len(group))
        c.pop("gone_at", None)
    for n, c in saved.items():
        if n not in by_num and not c.get("gone_at"):
            c["gone_at"] = at
    return {"rows": len(rows), "complaints": len(by_num), "repeated_rows": len(rows) - sum(map(len, by_num.values()))}


def left_out_reason(c: dict) -> str | None:
    """The left-out reason of a saved complaint by MDE's type (LEFT_OUT_TYPES), or None for a kept one: a number left
    out only when every row's type is left out."""
    types = {_norm(x["row"].get("complaint_type")).lower() for x in c.get("rows") or []}
    reasons = {LEFT_OUT_TYPES.get(t) for t in types}
    return next(iter(reasons)) if len(reasons) == 1 and None not in reasons else None


def make_record(n: str, c: dict, at: str) -> dict:
    listed = [x for x in c.get("rows") or [] if not x.get("gone_at")] or c.get("rows") or []
    rows = [x["row"] for x in listed]
    first = min(rows, key=lambda r: (M.day_of(r.get("recieved_date")) or "9999", json.dumps(r, sort_keys=True)))
    day = M.day_of(first.get("recieved_date"))
    reported = datetime(*map(int, day.split("-")), tzinfo=TZ).isoformat()
    status = _norm(first.get("incident_status_desc")) or None
    county = _norm(first.get("county")) or None
    farm = {"record_kind": "complaint", "animal": "not stated", "water_reached": "not stated"}
    if status:
        farm["case_status_as_written"] = status
    if complaint_day := M.day_of(first.get("incident_date")):
        farm.update(complaint_date=complaint_day, complaint_date_title=COMPLAINT_DATE_TITLE)
    raw = {"complaint": n, "complaint_type": _norm(first.get("complaint_type")) or None,
           "received_date": first.get("recieved_date"), "incident_date": first.get("incident_date"),
           "incident_date_note": INCIDENT_NOTE, "closed_date": first.get("incident_closed_date"),
           "status": status, "media": first.get("media"), "state": "MD", "county": M.county_name(county),
           "county_as_written": county, "zip": _norm(first.get("incident_zip")) or None,
           "rows": rows, "record_note": RECORD_NOTE, "date_basis": DATE_BASIS, "time_zone": TZ_NAME,
           "time_note": TIME_NOTE, "reported_precision": "day", "first_seen_at": c.get("first_seen_at"),
           "last_seen_in_source": (c.get("last_seen_at") or "")[:10] or None, "_read_at": c.get("last_seen_at") or at}
    if c.get("repeated_rows"):
        raw["repeated_rows"] = c["repeated_rows"]
    gone = [{**x["row"], "_no_longer_listed_since": x["gone_at"][:10]} for x in c.get("rows") or []
            if x.get("gone_at")]
    if gone:
        raw["rows_no_longer_listed"] = gone
    if c.get("gone_at"):
        raw["no_longer_listed_since"] = c["gone_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=n, event_type="farm_release", status="unknown",
                 waterbody_text=None, lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                 time_precision="day", reported_at=reported, published_at=None, source_updated_at=None,
                 fetched_at=c.get("last_seen_at") or at, material=None, volume_gal=None, volume_text=None,
                 estimate_flag="unknown", authority=AUTHORITY,
                 source_url=f"{ROWS_URL}?{urlencode({'complaint': n})}", raw=raw, parse_error=None, farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    out, left = [], {}
    for n in sorted(state.get("complaints") or {}, key=int):
        c = state["complaints"][n]
        reason = left_out_reason(c)
        if reason:
            left[reason] = left.get(reason, 0) + 1
            continue
        out.append(make_record(n, c, at))
    out.sort(key=lambda r: (r["reported_at"], r["event_id"]), reverse=True)
    by_year: dict[str, int] = {}
    for r in out:
        by_year[r["reported_at"][:4]] = by_year.get(r["reported_at"][:4], 0) + 1
    return out, {"left_out": left, "by_year": dict(sorted(by_year.items()))}


def types_of(state: dict) -> dict[str, int]:
    """The saved complaints counted by MDE's type (the first row's) as written."""
    out: dict[str, int] = {}
    for c in (state.get("complaints") or {}).values():
        t = _norm(((c.get("rows") or [{}])[0].get("row") or {}).get("complaint_type")) or "not given"
        out[t] = out.get(t, 0) + 1
    return dict(sorted(out.items()))


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    rows_file = _arg(argv, "--rows")
    try:
        state = read_json(state_path, {}) or {}
    except ValueError:
        state = {}
    ds = state.setdefault("dataset", {})
    counter, errors, note = Requests(MAX_REQUESTS), [], "not due"
    try:
        if rows_file:
            rows = json.loads(Path(rows_file).read_text(encoding="utf-8"))
            check_rows(rows, len(rows) if isinstance(rows, list) else -1)
            if not rows:
                raise ReadFailed("the saved answer holds no rows")
            ds.update(rows_updated_at="saved file", read_at=at, checked_at=at, count=len(rows),
                      stats=fold(state, rows, at))
            note = "read (saved file)"
        elif M._hours_since(ds.get("checked_at"), at) >= CHECK_H:
            ds["checked_at"] = at
            updated = check_description(get_json(META_URL, None, counter, get))
            if updated != ds.get("rows_updated_at") or not state.get("complaints"):
                read = read_dataset(counter, get)
                ds.update(rows_updated_at=updated, read_at=at, count=read["count"],
                          stats=fold(state, read["rows"], at))
                note = f"read, rows updated {updated}"
            else:
                note = f"unchanged, rows updated {updated}"
        ds.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError) as e:
        note = "failed"
        errors.append(f"data set: {error_text(e)}")
        ds["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = ds.get("last_failure")
    if note == "not due" and lf:
        errors.append(f"data set: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check is due "
                      f"{CHECK_H} hours after it")
    write_json(state_path, state)
    recs, counts = records(state, at)
    meta = {"registry_ids": [SOURCE_ID], "url": ROWS_URL, "page": PAGE_URL, "requests": counter.made,
            "request_budget": MAX_REQUESTS, "data_set": {"note": note, **{k: v for k, v in ds.items() if k != "stats"}},
            "read_counts": ds.get("stats"), "records": len(recs), "complaints": len(recs),
            "left_out": public_counts(counts["left_out"], LEFT_OUT_WORDS), "by_year": counts["by_year"],
            "types": types_of(state),
            "time_reading": TIME_NOTE, "errors": errors[:5],
            "cadence": f"the data set's description once in {CHECK_H} hours (1 request); its count and rows when "
                       "MDE reloads it (2 requests)"}
    if not state.get("complaints"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: data set {note}; {len(recs)} records; {counter.made} requests")
    return 0 if state.get("complaints") else 1


if __name__ == "__main__":
    sys.exit(main())
