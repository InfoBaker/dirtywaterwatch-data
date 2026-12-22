"""New Mexico Environment Department's dairy groundwater discharge permits (a map layer) -> data/build/operations/
nm-env-dairy.json.

Source (registry nm-env-dairy; public, no sign-in, no token)
  LAYER, "Dairies", in the Ground Water Quality Bureau's service gwqb/dairies, whose description reads "Dairies are
  considered to be agricultural ground water discharge permits." (FeatureServer?f=json, read 2026-12-22). The list
  holds dairies only: every row's FACILITY_TYPE is "AGS-Dairy". The layer's own description is blank and its field
  aliases repeat the column names; the bureau's dairy page (env.nm.gov/gwqb/dairy, read 2026-12-22) describes the
  dairy permits and links a separate spreadsheet, and describes no column of the layer. maxRecordCount 2,000;
  object-id field OBJECTID; no editingInfo (no data date, so no change probe: read whole each week).

A run: the layer's description, the count, then one page (3 requests; about 60 KB on 2026-12-22: 262 rows).

Status: STATUS by the fixed table STATUS: "active" in force; "terminated", "ceased", "withdrawn", "denied",
"DP Pending" (a discharge permit not yet issued) and "In Closure" not in force; a status "combined with <another
permit's name>" (the permit was joined to another) not in force, kept as written. Another word fails the read. The
layer holds permits of every status, so lists_only_current is not declared.

Record (operations/schema.py)
  source_key  PERMIT_NUMBER, the bureau's discharge permit (DP) number (KEY: two to five digits, 42 to 1790 on
              2026-12-22). One row per number on 2026-12-22; rows of one number are one operation only when they
              agree on every column the record uses; else none is published (counted, named in the log by number).
  name        FACILITY_NAME (the layer's only name column, which the bureau names the facility's).
  address     none. ADDRESS and CITY carry no label beyond their names and neither the layer nor the bureau's page
              says whose address they are; an address is kept only where the agency labels it the operation's
              location.
  county      COUNTY as written; "No corresponding county" (the layer's own words for none) is null, counted.
  animals     none: the layer gives no head count.
  type        FACILITY_TYPE as written ("AGS-Dairy"); the bureau does not define the code: kept as written, counted.
  permits     {number: the DP number}: the column is PERMIT_NUMBER, so each entry is a permit.
  point       LAT and LON as given in the attributes; point_basis not_stated (the layer does not say what the point
              marks).
  record_url  none: the layer links no record of a permit.
  norm        status by STATUS; family cattle (every row is a dairy, FACILITY_TYPE "AGS-Dairy" with the service's
              sentence above); class none.
  link_ids    nm_discharge_permit: the DP number.

The key: a row whose PERMIT_NUMBER does not match KEY is not published, counted as "key outside its pattern", and its
key is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the layer gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted
(operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  ADDRESS and CITY (above; never asked for); PERMITTED_AMOUNT and PERMITTED_UNIT (the permitted wastewater discharge,
  in gal/day: the record has no field for it); DEPTH_TO_WATER and DEPTH_UNIT (the depth to groundwater below the
  surface); OBJECTID. The layer carries no owner, contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "nm-env-dairy"
STATE = "NM"
VERSION = 1
LAYER = "https://mercator.env.nm.gov/server/rest/services/gwqb/dairies/FeatureServer/0"
WHERE = "1=1"
STATUS = {"active": "in_force", "terminated": "not_in_force", "ceased": "not_in_force",
          "withdrawn": "not_in_force", "denied": "not_in_force", "DP Pending": "not_in_force",
          "In Closure": "not_in_force"}
COMBINED = re.compile(r"combined with \S.*")          # "combined with <another permit's name>"
KEY = re.compile(r"[1-9]\d{1,4}")
COUNTY_NONE = "No corresponding county"
TYPE_CODE = "AGS-Dairy"
COLUMNS = {"PERMIT_NUMBER": ("text", False), "FACILITY_NAME": ("text", True), "COUNTY": ("text", True),
           "FACILITY_TYPE": ("text", True), "STATUS": ("text", True), "LAT": ("number", True),
           "LON": ("number", True)}
OUT_FIELDS = tuple(COLUMNS)
SAME = tuple(COLUMNS)
# STATUS is blanked like the other text it is copied with; whether the permit is in force is derived from the word as
# the layer gives it, before blanking, and blanking never changes it
TEXT = ("FACILITY_NAME", "COUNTY", "FACILITY_TYPE", "STATUS")


def status_of(word: str | None) -> str:
    """norm.status of a STATUS word; an unknown word (a blank included) fails the read."""
    if word in STATUS:
        return STATUS[word]
    if word and COMBINED.fullmatch(word):
        return "not_in_force"
    raise UnknownWord("status (STATUS)")


def record(a: dict, read_at: str, in_force: str) -> dict:
    """The record of a row whose text cells are blanked as contact text; in_force is norm.status of the row's status
    word as the layer gives it (status_of, before blanking)."""
    key = as_written(a["PERMIT_NUMBER"])
    status = as_written(a["STATUS"])
    lat, lon = a["LAT"], a["LON"]
    has_point = lat is not None and lon is not None
    county = as_written(a["COUNTY"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["FACILITY_NAME"], county_as_written=None if county == COUNTY_NONE else county,
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        type_as_written=a["FACILITY_TYPE"], permits=[{"number": key}], status_as_written=status,
        link_ids={"nm_discharge_permit": key}, read_at=read_at,
        norm={"family": "cattle", "status": in_force, "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the layer's rows; independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        status_of(as_written(a["STATUS"]))
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["PERMIT_NUMBER"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted((k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1),
                      key=lambda k: (len(k), k))
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs[0], read_at, status_of(as_written(groups[k][0]["STATUS"]))) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "counties the layer gives as none": sum(1 for rs in kept.values()
                                                     if as_written(rs[0]["COUNTY"]) == COUNTY_NONE),
             "facility types with a code the bureau does not define": sum(
                 1 for r in out if r["type_as_written"] == TYPE_CODE)}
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
