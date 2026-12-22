"""Florida DEP's animal feeding operations in its wastewater facility layer (WAFR) -> data/build/operations/
fl-dep-afo.json.

Source (registry fl-dep-afo; public, no sign-in, no token)
  LAYER, "Wastewater Facilities from WAFR IMS" in DEP's OpenData WAFR map service, read for its two animal feeding
  types (WHERE). The layer's description (LAYER?f=json, read 2026-12-22): "Statewide coverage of Wastewater Facility
  Regulation (WAFR) Facilities. This dataset includes facilities whose current operating status is Active, Closed but
  Monitored, or Under Construction. Also included are un-permitted facilities for which a permit is required." DEP's
  open-data item for the layer (ITEM and its metadata, ITEM/info/metadata/metadata.xml, read 2026-12-22) defines the
  fields and their codes (CODES_READ), update "Daily". DEP's web map "Permitted Animal Feeding Operations (AFOs and
  CAFOs)" (ArcGIS item 3411d5b4ad27453289fcb50c375353a0) draws the same layer for these two types. maxRecordCount
  3,000; object-id field OBJECTID; no editingInfo (a MapServer: no data date, so no change probe; read weekly).

A run: the layer's description, the count, then pages of the layer's maxRecordCount (3 requests; about 50 KB on
2026-12-22: 46 rows).

Record (operations/schema.py), one per row
  source_key  FACILITY_ID, DEP's "Unique Facility ID" (KEY: FLA123456 form on every row read 2026-12-22; no id
              repeated). Rows of one id are one operation only when they agree on every field the record uses
              (SAME); else none is published (counted, named in the log by id).
  name        FACILITY_NAME, "The name of the wastewater facility" (the layer's only name column; it names no owner).
  address     none: the layer has no address or town. county COUNTY_NAME ("Name of the county in which the WAFR
              Facility is located").
  type        FACILITY_TYPE in DEP's words (TYPE): AFO "Animal Feeding Operation", CFO "Concentrated Animal Feeding
              Operation". Any other type fails the read.
  status      FACILITY_STATUS in DEP's words, mapped by the fixed table STATUS:
                A  Active                          in force
                X  Active Unpermitted Discharge    in force (the list shows the facility as active)
                N  Active Permit not Required      in force (the list shows the facility as active)
                T  Permitted but not operating     not stated
                U  Under Construction              not stated
                C  Closed But Monitored            not in force
                P  Plugged and Abandoned (UIC)     not in force
              Any other code, on any row, fails the read.
  permits     where NPDES is Y, one entry with DEP's words for it, "National Pollution Discharge Elimination System"
              (no number: the layer's id is DEP's facility id, not a permit number). N ("State or Local Facility")
              adds no entry; any other code adds none and is counted.
  point       the row's geometry in WGS84 degrees, given by DEP's server (outSR 4326; the LAT_* and LONG_* columns
              give the same point in degrees, minutes and seconds). The layer calls the point "the facility
              location". point_basis from the coordinate method (CMCD_COORDINATE_METHOD_ID) by the fixed table
              METHOD: ADDM "Address Matching" address_match; ZIPC "Zip Code Centroid" is no point for the map (no lat
              and lon, point_basis none, the method kept and counted); every other method not_stated, as the
              proximity code PPC_POINT_PROXIMITY_ID, which DEP defines only as "Key referencing a Proximity Code
              value", does not say what the point marks. The method is kept in DEP's words where DEP defines its
              code, else as written (counted); the proximity code is kept as written in point_words (counted).
  animals     none: the layer gives no animal type or count (its capacity columns are in million gallons a day).
  record_url  DOCUMENTS, DEP's facility search page for the facility (DEP: "Links to facility documents stored in
              DepNeus repository"), only when it has the fixed form RECORD_LINK for the row's own id; five opened
              2026-12-22 each showed that facility's own row, with no sign-in.
  norm        family not stated (no animal type); class none.
  link_ids    facility_id: FACILITY_ID.

Placeholders: a county that is a placeholder word (PLACEHOLDERS) is no county: left blank and counted.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000. The read
names its columns (out_fields).

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  LOCATIONAL_ID and WAFR_FACILITY_ID (DEP's internal keys), ENVIRONMENTAL_INTEREST and MANAGED_ENTITY_TYPE (one value
  each for these types), DESIGN_CAPACITY and PERMITTED_CAPACITY (wastewater flow), PRETREAT_REQ, OFFICE_NAME,
  DISTRICT_NAME, COUNTY (the county's number), QA_STATUS, the LAT_* and LONG_* columns (the same point), DCD_DATUM_ID,
  DETERMINATION_DATE, VERIFICATION_DATE, VERIFY_CMCD_METHOD_ID, CAC1_COORDINATE_ACCURACY_ID,
  OOIC_OBJECT_OF_INTEREST_ID, COLLECTOR_USERNAME and VERIFIER_USERNAME (DEP staff), OBJECTID. None is asked for. The
  layer carries no owner, contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, blank_contact_groups,
                             bounded_int, check_columns, oid_field)
from operations.mo_dnr_afo import X, Y, layer_points, placeholder
from operations.schema import as_written, operation

SOURCE_ID = "fl-dep-afo"
STATE = "FL"
VERSION = 1
LAYER = "https://ca.dep.state.fl.us/arcgis/rest/services/OpenData/WAFR/MapServer/3"
ITEM = "https://www.arcgis.com/sharing/rest/content/items/16c3d068cd5a436880bd393abde7d945"
CODES_READ = "2026-12-22"
WHERE = "FACILITY_TYPE IN ('AFO','CFO')"
KEY = re.compile(r"FL[A-Z0-9]\d{6}")
RECORD_LINK = "https://prodenv.dep.state.fl.us/DepNexus/public/facilitysearch?pagination=true&facility.id={}"
TYPE = {"AFO": "Animal Feeding Operation", "CFO": "Concentrated Animal Feeding Operation"}
STATUS = {"A": ("Active", "in_force"), "X": ("Active Unpermitted Discharge", "in_force"),
          "N": ("Active Permit not Required", "in_force"), "T": ("Permitted but not operating", "not_stated"),
          "U": ("Under Construction", "not_stated"), "C": ("Closed But Monitored", "not_in_force"),
          "P": ("Plugged and Abandoned (UIC)", "not_in_force")}
NPDES = {"Y": "National Pollution Discharge Elimination System", "N": None}
# DEP's coordinate method codes in its words (the layer metadata's table)
METHOD_WORDS = {"ADDM": "Address Matching", "AGPS": "Autonomous GPS", "DGPS": "Differentially Corrected GPS",
                "DMAP": "Digital Map Interpolation", "DPHO": "Digital Aerial Photography",
                "GGPS": "Geodetic Quality Global Positioning System (GPS)", "LORN": "LORAN-C Navigational Device",
                "MMAP": "Manual Map Interpolation", "MPHO": "Manual Aerial Photography", "SATI": "Satellite Imagery",
                "UNVR": "Unverified", "ZIPC": "Zip Code Centroid"}
METHOD = {"ADDM": "address_match", "ZIPC": "none"}        # every other method: not_stated
COLUMNS = {"FACILITY_ID": ("text", True), "FACILITY_NAME": ("text", True), "FACILITY_TYPE": ("text", True),
           "FACILITY_STATUS": ("text", True), "NPDES": ("text", True), "COUNTY_NAME": ("text", True),
           "CMCD_COORDINATE_METHOD_ID": ("text", True), "PPC_POINT_PROXIMITY_ID": ("text", True),
           "DOCUMENTS": ("text", True)}
SAME = tuple(COLUMNS) + (X, Y)
TEXT = ("FACILITY_NAME", "COUNTY_NAME", "PPC_POINT_PROXIMITY_ID", "CMCD_COORDINATE_METHOD_ID")


def record(a: dict, read_at: str) -> dict:
    key = as_written(a["FACILITY_ID"])
    words, status = STATUS[as_written(a["FACILITY_STATUS"])]
    code = as_written(a["CMCD_COORDINATE_METHOD_ID"])
    basis = METHOD.get(code, "not_stated")
    lat, lon = a[Y], a[X]
    has_point = lat is not None and lon is not None and basis != "none"
    npdes = NPDES.get(as_written(a["NPDES"]))
    link = as_written(a["DOCUMENTS"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["FACILITY_NAME"],
        county_as_written=None if placeholder(a["COUNTY_NAME"]) else a["COUNTY_NAME"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis=basis if has_point else "none",
        point_words=a["PPC_POINT_PROXIMITY_ID"], point_method_as_written=METHOD_WORDS.get(code, code),
        type_as_written=TYPE[as_written(a["FACILITY_TYPE"])],
        permits=[{"kind_as_written": npdes}] if npdes else [], status_as_written=words,
        record_url=link if link == RECORD_LINK.format(key) else None,
        link_ids={"facility_id": key}, read_at=read_at,
        norm={"family": "not_stated", "status": status, "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    check_columns(rows, {**COLUMNS, X: ("number", True), Y: ("number", True)})
    for a in rows:              # every row's status and type first: a row set aside below included
        if as_written(a["FACILITY_STATUS"]) not in STATUS:
            raise UnknownWord("status code (FACILITY_STATUS)")
        if as_written(a["FACILITY_TYPE"]) not in TYPE:
            raise UnknownWord("facility type (FACILITY_TYPE)")
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["FACILITY_ID"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    if withheld:
        dropped["rows of one facility id that disagree"] = sum(len(groups[k]) for k in withheld)
    firsts = [rs[0] for rs in kept.values()]
    out = [record(a, read_at) for a in firsts]
    methods = [as_written(a["CMCD_COORDINATE_METHOD_ID"]) for a in firsts]
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "placeholders left blank": sum(1 for a in firsts if placeholder(a["COUNTY_NAME"])),
             "points the list gives as a ZIP code centroid (not mapped)": sum(1 for m in methods if m == "ZIPC"),
             "method codes the list does not define": sum(1 for m in methods if m and m not in METHOD_WORDS),
             "proximity codes the list does not define": sum(1 for r in out if r["point_words"]),
             "NPDES codes the list does not define": sum(1 for a in firsts
                                                         if as_written(a["NPDES"]) not in (*NPDES, None)),
             "record links not of the fixed form": sum(1 for a, r in zip(firsts, out)
                                                       if as_written(a["DOCUMENTS"]) and r["record_url"] is None),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = layer_points(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
