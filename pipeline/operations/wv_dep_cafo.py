"""West Virginia DEP's concentrated animal feeding operation permits (the NPDES permit layer) -> data/build/operations/
wv-dep-cafo.json.

Source (registry wv-dep-cafo; public, no sign-in, no token)
  LAYER, "All Permits" in the map service WVDEP_enterprise/water_resources of the Department of Environmental
  Protection's TAGIS server (Division of Water and Waste Management permits), the rows WHERE selects: sub_desc
  'CAFO', the permit subcategory the layer writes for concentrated animal feeding operations (3 of 87,269 rows on
  2026-12-22, by the layer's own count query). The layer's description and the service's are blank (LAYER?f=json and
  the MapServer's ?f=json, read 2026-12-22); the field aliases repeat the column names in capitals and define
  nothing. maxRecordCount 2,000; object-id field objectid; no editingInfo (a MapServer: no data date, so no change
  probe; read weekly). DEP also publishes the same permits as a daily shapefile (tagis.dep.wv.gov/data/vector/
  SHP_WVDEP_GIS_data_water_resources_npdes_permits.zip); the layer is read, as it can be counted and paged.

A run: the layer's description, the count and one page (3 requests; about 9 KB on 2026-12-22).

Status: t_c_desc, the layer's word for the permit's latest transaction, as written. The words are DEP's own and are
read as what they say by the fixed table STATUS (every word the whole layer held on 2026-12-22, read by a
returnDistinctValues query):
    New, Renewed, Extended, Reinstated, Modified, Re-Activated after Release   in force
    Inactive (OWR), Permit Voided for Nonpayment of Fee                        not in force
A blank t_c_desc is status not stated; any other
word stops the read (a new word is a code change). statusflag is a one-letter code the layer does not define ("O" on
every row of the whole layer on 2026-12-22): not kept. The CAFO rows on 2026-12-22: Renewed 2, Permit Voided for
Nonpayment of Fee 1. The layer holds voided permits, so it is not a list of current permits alone.

Record (operations/schema.py)
  source_key  permit_id, DEP's NPDES permit number (KEY: WV and seven digits on every CAFO row read 2026-12-22). Rows
              of one number are one operation only when they agree on every column the record uses; else none is
              published (counted, named in the log by number).
  name fac_name, the facility's name. The responsible party (resp_name, resp_id) is a separate column and is never
              asked for. No address, town or county: the layer has none.
  point       latitude and longitude as given in the attributes; point_basis not_stated (the layer does not say what
              the point marks).
  permits     permit_id with sub_desc as its kind ("CAFO"), perm_type as its type ("Industrial"), t_c_desc as its
              status and its dates.
  dates       issuedate, expiredate, start_date and end_date, text "YYYY/MM/DD" in the layer, written YYYY-MM-DD
              under the column names in words (DATES); "NA" (end_date on every CAFO row) is no date and is left out;
              a date in another form is kept as written and counted.
  receiving water  rstream as written.
  norm        status by STATUS; family not stated (the layer gives no animal kind or number); class "CAFO" (sub_desc).
  link_ids    npdes_permit: permit_id.

The key: a row whose permit_id does not match KEY is not published, counted as "key outside its pattern", and its key
is never logged.

Columns (COLUMNS) are asked for by name (out_fields), checked against each page's declared fields and on every row: a
missing column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not kept, and why
  resp_name and resp_id (the responsible party, an owner or permittee: never asked for), statusflag (an undefined
  one-letter code, the same on every row), sludge_ton, customers, dist_acres, des_flow_q, avg_flow_q and major_flag
  (flow and sewage-plant fields), huc and rs_code (codes the layer does not define), objectid, the geometry.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "wv-dep-cafo"
STATE = "WV"
VERSION = 1
LAYER = "https://tagis.dep.wv.gov/arcgis/rest/services/WVDEP_enterprise/water_resources/MapServer/2"
WHERE = "sub_desc='CAFO'"
KEY = re.compile(r"WV\d{7}")          # WV0116475 (every CAFO row read 2026-12-22)
STATUS = {"New": "in_force", "Renewed": "in_force", "Extended": "in_force", "Reinstated": "in_force",
          "Modified": "in_force", "Re-Activated after Release": "in_force",
          "Inactive (OWR)": "not_in_force", "Permit Voided for Nonpayment of Fee": "not_in_force"}
COLUMNS = {"permit_id": ("text", False), "fac_name": ("text", True), "sub_desc": ("text", False),
           "perm_type": ("text", True), "t_c_desc": ("text", True), "issuedate": ("text", True),
           "expiredate": ("text", True), "start_date": ("text", True), "end_date": ("text", True),
           "latitude": ("number", True), "longitude": ("number", True), "rstream": ("text", True)}
OUT_FIELDS = tuple(COLUMNS)
DATES = (("issuedate", "Issue date"), ("expiredate", "Expire date"), ("start_date", "Start date"),
         ("end_date", "End date"))
SLASH_DATE = re.compile(r"(\d{4})/(\d{2})/(\d{2})")
NO_DATE = frozenset({"NA"})
TEXT = ("fac_name", "sub_desc", "perm_type", "t_c_desc", "rstream", *(k for k, _ in DATES))


def date_of(v) -> tuple[str | None, bool]:
    """(the date written YYYY-MM-DD, or as written when of another form; True when kept as written)."""
    v = as_written(v)
    if v is None or v in NO_DATE:
        return None, False
    m = SLASH_DATE.fullmatch(v)
    return (f"{m.group(1)}-{m.group(2)}-{m.group(3)}", False) if m else (v, True)


def status_of(word):
    if word is None:
        return "not_stated"
    if word not in STATUS:
        raise UnknownWord("status (t_c_desc)")
    return STATUS[word]


def record(a: dict, read_at: str) -> dict:
    number = as_written(a["permit_id"])
    word = as_written(a["t_c_desc"])
    lat, lon = a["latitude"], a["longitude"]
    has_point = lat is not None and lon is not None
    dates = {label: d for k, label in DATES if (d := date_of(a[k])[0])}
    permit = {"number": number, "kind_as_written": as_written(a["sub_desc"]),
              "type_as_written": as_written(a["perm_type"]), "status_as_written": word, "dates_as_written": dates}
    return operation(
        SOURCE_ID, number, STATE,
        name_as_written=a["fac_name"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        permits=[{k: v for k, v in permit.items() if v}], status_as_written=word, dates_as_written=dates,
        receiving_water_as_written=a["rstream"], link_ids={"npdes_permit": number}, read_at=read_at,
        norm={"family": "not_stated", "status": status_of(word), "class_as_listed": as_written(a["sub_desc"])})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld permit numbers); independent of row order."""
    check_columns(rows, COLUMNS)
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["permit_id"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        status_of(as_written(a["t_c_desc"]))           # every row, a repeated number's rows included
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "dates kept as written (not YYYY/MM/DD)": sum(date_of(rs[0][k])[1] for rs in kept.values()
                                                           for k, _ in DATES),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, OUT_FIELDS)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
