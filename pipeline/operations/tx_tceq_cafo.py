"""Texas TCEQ's concentrated animal feeding operation authorizations (two open data sets) -> data/build/operations/
tx-tceq-cafo.json.

Source (registry tx-tceq-cafo; public, no sign-in, no token; no licence stated on either data set)
  Two Socrata data sets on data.texas.gov, both "Active/Pending" lists of the Texas Commission on Environmental
  Quality's Water Quality Division (api/views/<id>.json, read 2026-12-22; update frequency "Daily"):
  - GENERAL, 6pm5-am5m, "Water Quality General Permits Active/Pending": authorizations under ten master general
    permits, among them "TXG920000 - Concentrated Animal Feeding Operation" (the data set's description). The reader
    takes the rows whose permit number starts TXG92 (620 rows on 2026-12-22, every one of authorization type GENERAL
    PERMIT AUTHORIZATION).
  - INDIVIDUAL, 7fq8-wig2, "Water Quality Individual Permits Active/Pending": individual permits of eight kinds, among
    them "Concentrated Animal Feeding Operations (CAFO)" (the description); the reader takes the rows whose
    authorization type is "CAFO IP" (50 rows on 2026-12-22).
  Each data set's columns carry a heading and a description. The descriptions used here (2026-12-22):
    Permit Number "Authorization number (unique ID for the site/project)."
    Authorization Status "The current status of the authorization/permit number"
    Date Coverage Began "Date of the initial approval of the authorization."
    Permittee Name "The Owner/Operator of a site who holds the authorization/permit number."
    RN / Regulated Entity Number "Regulated Entity Number assigned by the TCEQ."
    Site Name "The name of the site or project as known by the public in the area where the site is located."
    Site Address "The primary street address where the facility/site is located."
    Site City (the general data set's description of this column reads "The address where the site is located." and
              its Site Address 2 column's reads "The city where the site is located."; the headings and the values,
              city names, show the descriptions exchanged; the individual data set's Site City reads "The city where
              the site is located.")
    Facility County "County in Texas where the site is located."
    Latitude, Longitude "(0 indicates missing or unrecorded in this entry)."
  rowsUpdatedAt of each data set is the change probe; the later of the two is source_updated.

A run: both data sets' descriptions (the probe), then, when either changed, each data set's count of its CAFO rows
(SoQL count(*) with the same filter) and those rows as CSV ordered by row id (6 requests; about 0.2 MB on 2026-12-22).
Each file's rows must equal its count.

Record (operations/schema.py), one per regulated entity
  source_key  rn, TCEQ's Regulated Entity Number for the site (RN and nine digits). The general data set gives one
              row per permittee of an authorization (a site with two permittees has two rows that differ only in the
              customer number and the permittee name), and one site can hold an individual permit and a general
              authorization (2 sites on 2026-12-22). The site is one operation, its authorizations collected under
              permits. Rows of one data set and one site that differ in any column the record uses are not published
              (the site is counted and named in the log by its number).
  status      each authorization's Authorization Status by the fixed table STATUS: ACTIVE in force, PENDING not in
              force (an application not yet approved); any other word fails the read. The record's status is the
              word of an authorization in force when the site has one, else PENDING. The data sets hold both, so the
              list is not declared a list of current permits alone.
  site fields name (Site Name), address (Site Address, address_basis location: the data sets label it the street
              address where the site is located), town (Site City), county (Facility County), and the point, all
              from the rows of the authorizations in force when the site has one, else from every row: those rows
              must agree, or the site is not published. A placeholder address or town ("Unknown", "TBD", "N/A",
              "Not Available", "None") is no place: left out, counted. A post office box is never the site's place
              (operations.base.check_records leaves it out). Where the site's other authorization (a pending one) gives a
              different name or point, the authorization in force decides and the case is counted.
  point       Latitude and Longitude as numbers; point_basis not_stated (neither data set says what the point marks).
              A pair with 0 (the data sets' own mark for "missing or unrecorded") is no point: listed, not mapped,
              counted.
  permits     one entry per authorization: number (Permit Number), kind_as_written (Authorization Type as written:
              GENERAL PERMIT AUTHORIZATION, CAFO IP; the data sets do not spell out "CAFO IP", so it is kept as
              written and counted), status_as_written, dates_as_written {"Date Coverage Began": YYYY-MM-DD}.
  link_ids    tceq_rn (the key) and tceq_permit (every permit number of the site).
  norm        family not stated (the data sets give no animal kind or head count); class none.
  record_url  none: the data sets carry no link to a page of the site's own.

The keys: rn must match RN and nine digits (KEY); a row whose rn does not is not published, counted as "key outside
its pattern", and its key is never logged.

Columns (COLUMNS) are checked on every row: a missing column fails the read; a coordinate cell holding anything but a
number fails it too.

Contact text: the rows of a site are compared as the data sets give them; then every text cell the record uses that
reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted.

Fields not kept, and why
  cn and Permittee Name (the customer, the owner or operator: the record keeps the site's own name); Program Code (a
  code the data sets do not define); Site Address 2 (blank on every CAFO row); Site State; the ZIP codes; Site Location
  Description (a narrative of directions); Nearest City, State and ZIP (a place near the site, not its own); Lat-Long
  (the same pair as a point); the computed region columns.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from urllib.parse import urlencode

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, bounded_int,
                             check_columns, csv_rows, fetch, fetch_json)
from operations.schema import as_written, operation

SOURCE_ID = "tx-tceq-cafo"
STATE = "TX"
VERSION = 1
API = "https://data.texas.gov"
LIMIT = 10_000             # rows in one file request; a count above it fails the read (620 and 50 on 2026-12-22)

STATUS = {"ACTIVE": "in_force", "PENDING": "not_in_force"}
KEY = re.compile(r"RN\d{9}")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
MIDNIGHT = re.compile(r"(\d{4}-\d{2}-\d{2})T00:00:00(?:\.000)?")
DATE_LABEL = "Date Coverage Began"
UNSPELLED = ("CAFO IP",)
# a placeholder is no address and no town: the field is null, counted (none on 2026-12-22)
PLACEHOLDER = re.compile(r"(?:address\s+)?unknown|tbd|n/?a|not\s+available|none", re.IGNORECASE)


def place(v) -> str | None:
    """An address or town cell as written, or None for a blank or a placeholder."""
    v = as_written(v)
    return None if v is None or PLACEHOLDER.fullmatch(v.strip()) else v   # authorization types kept as written, counted

# each data set: its id, the filter of its CAFO rows, and its columns under the record's own names
SETS = {
    "general": {"id": "6pm5-am5m", "where": "starts_with(permit_no, 'TXG92')",
                "cols": {"permit": "permit_no", "kind": "permit_type", "status": "permit_status",
                         "date": "permit_start_dt", "rn": "rn", "name": "site_name", "address": "physaddr_deliv_txt",
                         "town": "physaddr_city_name", "county": "county_name", "lat": "physaddr_lat_coord",
                         "lon": "physaddr_long_coord"}},
    "individual": {"id": "7fq8-wig2", "where": "authorization_type = 'CAFO IP'",
                   "cols": {"permit": "permit_number", "kind": "authorization_type",
                            "status": "authorization_status", "date": "date_coverage_began", "rn": "rn",
                            "name": "ai_site_name", "address": "site_address", "town": "site_city",
                            "county": "facility_county", "lat": "latitude", "lon": "longitude"}},
}
FIELDS = ("permit", "kind", "status", "date", "rn", "name", "address", "town", "county", "lat", "lon")
SITE = ("name", "address", "town", "county", "lat", "lon")
TEXT = ("permit", "kind", "date", "name", "address", "town", "county")     # blanked when one reads as a contact


def number(v: str):
    """A number cell: None for a blank, an int or a float as the cell writes it; anything else fails the read."""
    v = v.strip()
    if not v:
        return None
    if not NUMBER.fullmatch(v):
        raise ReadError("columns", "a number column holds a value that is not a number")
    return float(v) if "." in v else int(v)


def date_as_written(v) -> str | None:
    v = as_written(v)
    if v is None:
        return None
    m = MIDNIGHT.fullmatch(v)
    return m.group(1) if m else v


def renamed(rows: list[dict], which: str) -> list[dict]:
    """Rows of one data set, its columns checked, under the record's own names (FIELDS), with the set they came
    from. Only the columns of FIELDS are carried on: the permittee and every other column are left behind here."""
    cols = SETS[which]["cols"]
    check_columns(rows, {c: ("text", False) for c in cols.values()})
    return [{**{f: a[cols[f]] for f in FIELDS}, "set": which} for a in rows]


def site_tuple(a: dict) -> tuple:
    return tuple(number(a[f]) if f in ("lat", "lon") else as_written(a[f]) for f in SITE)


def record(key: str, rows: list[dict], read_at: str, source_updated: str | None) -> tuple[dict, bool]:
    """(record, chose): chose is True when the site's rows of an authorization not in force gave other site fields."""
    live = [a for a in rows if STATUS[as_written(a["status"])] == "in_force"]
    first = (live or rows)[0]
    chose = len({site_tuple(a) for a in rows}) > 1
    lat, lon = number(first["lat"]), number(first["lon"])
    has_point = lat is not None and lon is not None and lat != 0 and lon != 0
    permits, numbers = [], []
    # a number blanked as contact text is None: it sorts after every number of its data set, never compared with one
    for a in sorted(rows, key=lambda x: (x["set"], x["permit"] is None, x["permit"] or "")):
        p = {"number": as_written(a["permit"]), "kind_as_written": as_written(a["kind"]),
             "status_as_written": as_written(a["status"]),
             "dates_as_written": {DATE_LABEL: d} if (d := date_as_written(a["date"])) else {}}
        p = {k: v for k, v in p.items() if v not in (None, {})}
        if p not in permits:
            permits.append(p)
        if p.get("number") and p["number"] not in numbers:
            numbers.append(p["number"])
    status = as_written(first["status"])
    address = place(first["address"])
    links = {"tceq_rn": key}
    if numbers:
        links["tceq_permit"] = numbers if len(numbers) > 1 else numbers[0]
    rec = operation(
        SOURCE_ID, key, STATE,
        name_as_written=first["name"], address_as_written=address, address_basis="location" if address else None,
        town_as_written=place(first["town"]), county_as_written=first["county"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        permits=permits, status_as_written=status, link_ids=links,
        source_updated=source_updated, read_at=read_at,
        norm={"family": "not_stated", "status": STATUS[status], "class_as_listed": None})
    return rec, chose


def build(general: list[dict], individual: list[dict], read_at: str,
          source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from both data sets' CAFO rows; independent of row order."""
    rows = renamed(general, "general") + renamed(individual, "individual")
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["status"]) not in STATUS:
            raise UnknownWord("status (Authorization Status)")
    groups, dropped = {}, {}
    for a in rows:
        if not KEY.fullmatch(a["rn"] or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        number(a["lat"]), number(a["lon"])
        groups.setdefault(a["rn"], []).append(a)

    def differ(rs: list[dict]) -> bool:
        # rows of one data set and one authorization must agree on every column the record uses; the rows the site's
        # fields come from (those in force, else all) must agree on the site's fields
        by_permit = {}
        for a in rs:
            by_permit.setdefault((a["set"], a["permit"]), set()).add(tuple(as_written(a[f]) for f in FIELDS))
        if any(len(v) > 1 for v in by_permit.values()):
            return True
        live = [a for a in rs if STATUS[as_written(a["status"])] == "in_force"]
        return len({site_tuple(a) for a in (live or rs)}) > 1

    withheld = sorted(k for k, rs in groups.items() if differ(rs))
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out, chose, placeholders = [], 0, 0
    for k, rs in kept.items():
        rec, c = record(k, rs, read_at, source_updated)
        out.append(rec)
        chose += c
        first = ([a for a in rs if STATUS[as_written(a["status"])] == "in_force"] or rs)[0]
        placeholders += sum(1 for f in ("address", "town") if as_written(first[f]) and place(first[f]) is None)
    if withheld:
        dropped["rows of one site that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "placeholders left out (an address or town such as Unknown)": placeholders,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "sites with an authorization in each data set": sum(
                 1 for rs in kept.values() if len({a["set"] for a in rs}) > 1),
             "sites whose pending authorization gives other site fields (the one in force decides)": chose,
             "operations without a point (the data sets' 0 or a blank)": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "authorization types kept as written (not spelled out by the data sets)": sum(
                 1 for r in out for p in r["permits"] if p.get("kind_as_written") in UNSPELLED)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def updated(view: dict) -> str | None:
    """A data set's rowsUpdatedAt (epoch seconds) as a UTC time, or None."""
    s = view.get("rowsUpdatedAt")
    if not isinstance(s, int) or isinstance(s, bool) or not 0 < s < 4_200_000_000:
        return None
    return datetime.fromtimestamp(s, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def count_of(body: bytes) -> int:
    """The SoQL count(*) answer ([{"count": "620"}]) as a whole number."""
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the source did not answer JSON") from e
    n = d[0].get("count") if isinstance(d, list) and len(d) == 1 and isinstance(d[0], dict) else None
    if not (isinstance(n, str) and n.isdigit()):
        raise ReadError("count_mismatch", "the data set's count is not a number")
    return bounded_int(int(n), 1, LIMIT, "row count")


def probe(ctx) -> dict:
    """Both data sets' rowsUpdatedAt: source_times holds each one's own time, so a change in either makes the read
    whole (operations.base); source_updated is the later. Both are None when either set gives no time (a whole
    read)."""
    times = {which: updated(fetch_json(ctx, f"{API}/api/views/{s['id']}.json")) for which, s in SETS.items()}
    if None in times.values():
        return {"source_updated": None, "source_times": None}
    return {"source_updated": max(times.values()), "source_times": times}


def read_set(ctx, which: str) -> tuple[list[dict], int]:
    s = SETS[which]
    count = count_of(fetch(ctx, f"{API}/resource/{s['id']}.json?" + urlencode(
        {"$select": "count(*)", "$where": s["where"]})))
    rows = csv_rows(fetch(ctx, f"{API}/resource/{s['id']}.csv?" + urlencode(
        {"$where": s["where"], "$limit": LIMIT, "$order": ":id"})))
    if len(rows) != count:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the data set states {count}")
    return rows, count


def read(ctx, probed: dict) -> ReadResult:
    general, n_general = read_set(ctx, "general")
    individual, n_individual = read_set(ctx, "individual")
    records, dropped, notes, withheld = build(general, individual, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=n_general + n_individual, rows_read=len(general) + len(individual),
                      dropped=dropped, source_updated=probed.get("source_updated"), notes=notes, withheld=withheld,
                      source_times=probed.get("source_times"))
