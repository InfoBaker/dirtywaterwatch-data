"""Nebraska's livestock waste control facilities (DWEE's facility locations layer) -> data/build/operations/
ne-dwee-lwc.json.

Source (registry ne-dwee-lwc; public, no sign-in, no token)
  LAYER, layer 0 "LWC_Facility_Locations" of the service "NDEE_LWC_Facility_Locations" on the state's GIS catalog
  (giscat.ne.gov): the Nebraska Department of Water, Energy, and Environment's livestock waste control facilities.
  The layer's description (LAYER?f=json, read 2026-12-22) gives each field's name and type, no aliases beyond the
  names and no definitions; its description and copyright are blank; maxRecordCount 2,000; no editingInfo (a
  MapServer: no data date, so no change probe; read weekly). Its object-id field is OID. 14,381 rows on 2026-12-22.

A run: the layer's description, the count, then pages of the layer's maxRecordCount (10 requests on 2026-12-22,
about 6 MB).

Record (operations/schema.py), one per row
  source_key  FACILITY_ID, the department's facility number (a whole number; each appears once). Rows that share a
              number are one operation only when they agree on every column the record uses; else none is published
              (counted, and named in the log by number).
  name FACILITY_NAME; address FACILITY_ADDRESS (address_basis location: the layer labels it the facility's
              address); town FACILITY_CITY; county COUNTY.
  point       LATITUDE and LONGITUDE as given in the attributes; point_basis not_stated: the layer's description is
              blank and defines no field, and its name ("Facility Locations") does not say what a point marks. DDLat
              and DDLon, blank on every row read, are not used.
  class       CLASSIFICATION as written (the layer pads it with trailing blanks, trimmed): Large, Medium, Small and
              Class I to Class IV on 2026-12-22; the layer does not define them, so they are carried as words, kept
              once, as norm.class_as_listed. The layer gives no animal kind and no head count, so family is not
              stated.
  status      ACTIVITY_STATUS: Active in force, Inactive not in force; any other word fails the read, on any row,
              a row whose key is set aside included.
  The layer lists no permit: no permits are kept.

The key: FACILITY_ID must be a whole number of one to nine digits; a row whose id is not is not published, counted as
"key outside its pattern", and its id is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  FACILITY_STATE (Nebraska on every row), FACILITY_ZIPCODE (the record keeps no ZIP code), DDLat and DDLon (blank),
  OID.
"""
from __future__ import annotations

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "ne-dwee-lwc"
STATE = "NE"
VERSION = 2          # 2: point basis not stated; a contact cell blanked after the rows are compared
LAYER = "https://giscat.ne.gov/agencyext/rest/services/NDEE_LWC_Facility_Locations/MapServer/0"
WHERE = "1=1"
STATUS = {"Active": "in_force", "Inactive": "not_in_force"}
COLUMNS = {"FACILITY_ID": ("int", True), "FACILITY_NAME": ("text", True), "FACILITY_ADDRESS": ("text", True),
           "FACILITY_CITY": ("text", True), "COUNTY": ("text", True), "CLASSIFICATION": ("text", True),
           "ACTIVITY_STATUS": ("text", True), "LATITUDE": ("number", True), "LONGITUDE": ("number", True)}
KEY_MAX = 999_999_999


def record(a: dict, read_at: str) -> dict:
    status = as_written(a["ACTIVITY_STATUS"])
    cls = as_written(a["CLASSIFICATION"])
    lat, lon = a["LATITUDE"], a["LONGITUDE"]
    has_point = lat is not None and lon is not None
    return operation(
        SOURCE_ID, str(a["FACILITY_ID"]), STATE,
        name_as_written=a["FACILITY_NAME"], address_as_written=a["FACILITY_ADDRESS"],
        address_basis="location" if as_written(a["FACILITY_ADDRESS"]) else None,
        town_as_written=a["FACILITY_CITY"], county_as_written=a["COUNTY"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        status_as_written=status, read_at=read_at,
        norm={"family": "not_stated", "status": STATUS[status], "class_as_listed": cls})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld facility ids); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["ACTIVITY_STATUS"]) not in STATUS:
            raise UnknownWord("status (ACTIVITY_STATUS)")
    groups, dropped = {}, {}
    for a in rows:
        k = a["FACILITY_ID"]
        if not (isinstance(k, int) and 0 < k <= KEY_MAX):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(str(k), []).append(a)
    withheld = sorted((k for k, rs in groups.items()
                       if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1), key=int)
    # the rows of one facility id are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld},
                                         [c for c, (kind, _n) in COLUMNS.items() if kind == "text"])
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one facility id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for k, rs in groups.items()
                                                             if k not in withheld),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
