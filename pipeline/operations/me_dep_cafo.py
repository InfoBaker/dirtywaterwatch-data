"""Maine DEP's discharge licences of concentrated animal feeding operations (the MEPDES facility layer) ->
data/build/operations/me-dep-cafo.json.

Source (registry me-dep-cafo; public, no sign-in, no token)
  LAYER, "Facility" in the map service dep/MainePollutantDischargeEliminationSystem on Maine's GIS server: the
  facilities the Department of Environmental Protection licenses under the Maine Pollutant Discharge Elimination
  System (MEPDES). The layer's description is blank (LAYER?f=json, read 2026-12-22); its field aliases name the
  columns (SITE_NAME "FACILITY", NEPDES_LICENSE_ID "MEPDES ID", CITY "TOWN", COUNTY_NAME "COUNTY", LOCATION_M
  "LOCATION METHOD") and define nothing else. maxRecordCount 2,000; object-id field OBJECTID; no editingInfo (a
  MapServer: no data date, so no change probe; read weekly).

How the list is formed. The layer has no field that marks a concentrated animal feeding operation and no animal
field, and DEP's licence series is not kept for such operations alone. The list read is the fixed table LICENCES:
each MEPDES number identified as a concentrated animal feeding operation by DEP's own licence document or by EPA's
permit record, with where and the day read, in the registry file. The read asks the layer for those numbers only
(WHERE); a licence the table does not hold is not read, and a number in the table the layer no longer holds is
counted ("licences in the table the layer does not hold"). The table is a code change: a new licence is added with
its citation.

A run: the layer's description, the count and one page (3 requests; about 17 KB on 2026-12-22: 5 rows).

Status: STATUS, the layer's own status of the facility's licence, by the fixed table STATUS: ACTIVE in force;
INACTIVE and RETIRED not in force: every word the whole layer held on 2026-12-22 (a returnDistinctValues query), and
ACTIVE on each of the five licences of the table that day. Any other word stops the read (a new word is a code
change). The layer holds inactive and retired licences, so it is not a list of current licences alone.

Record (operations/schema.py)
  source_key  NEPDES_LICENSE_ID, the MEPDES number (KEY: ME and seven digits). Rows of one number are one operation
              only when they agree on every column the record uses; else none is published (counted, named in the
              log by number).
  name SITE_NAME, the column the layer calls "FACILITY". The company (COMPANY_NAME, "COMPANY NAME") is a separate
              column and is never asked for.
  address     none: ADDRESS_1 is labelled only "ADDRESS", and neither the layer nor its service says whose address
              it is, so it is never asked for. Town CITY ("TOWN") and county COUNTY_NAME as written.
  point       LATITUDE and LONGITUDE, which the layer gives as text ("44.64312108"): read as the numbers they write;
              text that is not a decimal number is no point (counted). point_basis not_stated (the layer does not
              say what the point marks); LOCATION_M ("LOCATION METHOD", "CALCULATED") kept as the point's method.
  permits     the MEPDES number with STATUS as its status, kind "MEPDES ID" (the column's own name for it), and the
              state licence MAINE_LICENSE_ID with kind "Maine license ID" (the column's alias in words).
  receiving water  WATERBODY as written; "No mapped outfall" (the layer's words for a facility with no mapped
              outfall, compared with both ends trimmed and inner blanks folded) names no water and is left out
              (counted).
  animals     none: the layer gives no animal kind or number.
  norm        status by STATUS; family not stated; class none.
  link_ids    npdes_permit: NEPDES_LICENSE_ID; maine_license: MAINE_LICENSE_ID.

Columns (COLUMNS) are asked for by name (out_fields), checked against each page's declared fields and on every row: a
missing column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not kept, and why
  COMPANY_NAME (the licensee company; the record names the facility), ADDRESS_1 (not documented as the facility's
  place), MUNICIPAL_WWTF (a sewage plant's field), FACILITY_RATING_CODE ("CATEGORY", the discharge's major or minor
  rating), DISTRICT_NAME (DEP's regional office), LOCATION_A (the point's stated accuracy), DATA_SOURC, GPS_DATE,
  COMMENT (free text about the point), LICENSED_FLOW, MAJOR_WATERSHED, HUC8_NAME, HUC8_ID, OBJECTID, the geometry
  (the same point in UTM).
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "me-dep-cafo"
STATE = "ME"
VERSION = 1
LAYER = ("https://gis.maine.gov/mapservices/rest/services/dep/MainePollutantDischargeEliminationSystem/MapServer/0")
# The MEPDES numbers identified as concentrated animal feeding operations (where, and the day read: the registry file)
LICENCES = ("ME0036986", "ME0037095", "ME0037109", "ME0037117", "ME0037125")
KEY = re.compile(r"ME\d{7}")
WHERE = "NEPDES_LICENSE_ID IN (" + ",".join(f"'{n}'" for n in LICENCES) + ")"
STATUS = {"ACTIVE": "in_force", "INACTIVE": "not_in_force", "RETIRED": "not_in_force"}
COLUMNS = {"NEPDES_LICENSE_ID": ("text", False), "MAINE_LICENSE_ID": ("text", True), "SITE_NAME": ("text", True),
           "STATUS": ("text", True), "CITY": ("text", True), "COUNTY_NAME": ("text", True),
           "LATITUDE": ("text", True), "LONGITUDE": ("text", True), "LOCATION_M": ("text", True),
           "WATERBODY": ("text", True)}
OUT_FIELDS = tuple(COLUMNS)
DECIMAL = re.compile(r"-?\d{1,3}(?:\.\d+)?")
NO_WATER = frozenset({"No mapped outfall"})


def no_water(v) -> bool:
    """True for the layer's words for no mapped outfall, compared with both ends trimmed and inner blanks folded to
    one (the layer writes them with a leading blank on some rows)."""
    return isinstance(v, str) and " ".join(v.split()) in NO_WATER
TEXT = ("MAINE_LICENSE_ID", "SITE_NAME", "STATUS", "CITY", "COUNTY_NAME", "LOCATION_M", "WATERBODY")


def status_of(word):
    if word not in STATUS:
        raise UnknownWord("status (STATUS)")
    return STATUS[word]


def point_of(a: dict):
    """(lat, lon) read from the layer's text, or None when either is not a decimal number."""
    lat, lon = as_written(a["LATITUDE"]), as_written(a["LONGITUDE"])
    if lat is None or lon is None or not DECIMAL.fullmatch(lat) or not DECIMAL.fullmatch(lon):
        return None
    return float(lat), float(lon)


def record(a: dict, read_at: str) -> dict:
    number = as_written(a["NEPDES_LICENSE_ID"])
    word = as_written(a["STATUS"])
    state_licence = as_written(a["MAINE_LICENSE_ID"])
    water = as_written(a["WATERBODY"])
    point = point_of(a)
    permits = [{"number": number, "kind_as_written": "MEPDES ID", "status_as_written": word}]
    if state_licence:
        permits.append({"number": state_licence, "kind_as_written": "Maine license ID"})
    links = {"npdes_permit": number, **({"maine_license": state_licence} if state_licence else {})}
    return operation(
        SOURCE_ID, number, STATE,
        name_as_written=a["SITE_NAME"], town_as_written=a["CITY"], county_as_written=a["COUNTY_NAME"],
        lat=point[0] if point else None, lon=point[1] if point else None,
        point_basis="not_stated" if point else "none",
        point_method_as_written=a["LOCATION_M"] if point else None,
        permits=[{k: v for k, v in p.items() if v} for p in permits], status_as_written=word,
        receiving_water_as_written=None if no_water(water) else water, link_ids=links, read_at=read_at,
        norm={"family": "not_stated", "status": status_of(word), "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld licence numbers); independent of row order. Only the numbers in
    LICENCES are kept, whatever else a row set holds."""
    check_columns(rows, COLUMNS)
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["NEPDES_LICENSE_ID"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        if key not in LICENCES:
            dropped["licence not in the table"] = dropped.get("licence not in the table", 0) + 1
            continue
        status_of(as_written(a["STATUS"]))
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one licence that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "licences in the table the layer does not hold": len(set(LICENCES) - set(groups)),
             "receiving waters left out (No mapped outfall)": sum(
                 1 for rs in kept.values() if no_water(rs[0]["WATERBODY"])),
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
