"""Washington WSDA's licensed cow milk dairy farms (map layer) -> data/build/operations/wa-wsda-dairies.json.

Source (registry wa-wsda-dairies; public, no sign-in, no token; no licence text on the item)
  LAYER, layer 0 "WADairies" of the hosted service WA_Dairies_2019_OCIO, portal item "Washington Licensed Cow Milk
  Dairy Farms" of the Washington State Department of Agriculture's Dairy Nutrient Management Program. The layer's
  description (LAYER?f=json, read 2026-12-22) says what the list holds and defines each field:
    "This dataset includes all active cow dairy milking facilities. The data are updated quarterly. ... Pursuant to
    WAC 16-06-210, some information is expressed in ranges to meet non-disclosure requirements."
    AG ID "The agency given identification number assigned at the initial licensing of the dairy."
    Facility Size "... with a dairy herd of up to 199 animals being a Small, 200-699 being medium, and 700 or greater
              being Large." (by mature, milking and dry, animals)
    Business Name "The name which appears on the milking license."
    Site Address "The street address of the farm milking facility (not the business mailing address)."
    Site City "The city wherein lies the milking facility"; County "The county wherein lies the milking facility."
    CAFO Status "whether or not the dairy milking license has an associated Confined Animal Feeding Operation (CAFO)
              permit"; CAFO ID "The permit identification number for the associated dairy."
    Range Current Milking, Dry, Heifers, Calves "The current and approximate number of" milking animals, mature dry
              animals, heifers (ages 6 months old to fresh), calves (ages 0 to 6 months) "currently in rotation".
    Latitude (WGS84), Longitude (WGS84).
    DNMA Status "Indicates whether the dairy is currently licensed ..." (blank on every row read 2026-12-22).
  The list holds licensed dairies only: no beef feedlot, poultry or other livestock operation, and no dairy's CAFO
  permit coverage beyond the number and word this layer carries. maxRecordCount 1,000; object-id field ObjectId;
  editingInfo.dataLastEditDate is the change probe (2026-10-07 on 2026-12-22). 232 rows on 2026-12-22.

A run: the layer's description (the probe), then, when it changed, the count and pages of the layer's maxRecordCount
(3 requests on 2026-12-22, about 0.1 MB). Only the columns of COLUMNS are asked for.

Record (operations/schema.py), one per row
  source_key  AG_ID as written: digits, or up to five groups of digits joined by hyphens (16 rows on 2026-12-22
              carry two or three numbers so joined; the layer does not say why, and the id is kept whole as the
              layer writes it); 232 ids in 232 rows on 2026-12-22. Rows of one id that differ in any column the record uses are not published (counted, named
              in the log by id).
  name        Business_Name, the layer's only name column: the name on the milking licence.
  address     S_Address with address_basis location (the farm milking facility's street address, the layer says,
              not the mailing address); town S_City; county County. A placeholder ("Unknown", "TBD", "N/A",
              "Not Available", "None") is no address and no town: left out, counted. A post office box is never the
              dairy's place (operations.base.check_records leaves it out).
  point       Lat and Long as given in the attributes; point_basis site: the layer maps the milking facility ("The
              milking facilities, which generally represent the heart of the operation, are mapped").
  size        Facility_Size as written (Small, Medium, Large, "New Licensee (Size Unknown)").
  animals     each range column with a value, {label "Current and approximate number", kind in words (KIND), count the
              range as written ("200 to 699", "6840 and above")}: the layer's own phrase for what the ranges are.
  permits     the CAFO permit the layer names, where it names a number or a status: number CAFO_ID, kind_as_written
              "Confined Animal Feeding Operation (CAFO) permit" (the layer's own words for the column), status
              CAFO_Status as written; the permit's status words are checked against CAFO_STATUS (Active, Inactive) and
              any other word fails the read. The layer does not say whose system the status comes from, so it stays on
              the permit line and decides nothing for the record.
  status      none: the layer's licence column, DNMA_Status, is asked for on every read and is blank on every row
              (232 of 232 on 2026-12-22). The registry file declares the list one of current dairies alone
              (lists_only_current), on the layer's sentence quoted above, and that rests on the column being blank: a
              row whose DNMA_Status holds any value fails the read (unknown_word) until a table of the agency's own
              words for it is added here.
  norm        family cattle (cow dairies); status not stated; class none.
  link_ids    wsda_ag_id (the key); cafo_permit where the CAFO ID has the state's general permit form (WAG and six
              digits).
  record_url  none: the layer carries no link to a page of the dairy's own.

The key: AG_ID must match KEY; a row whose id does not is not published, counted as "key outside its pattern", and its
id is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row: a missing column, or one of another
type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share an id are compared as the layer gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted.

Fields not kept, and why
  Reg (the program's region code), WRIA (a water resource inventory area: a planning area, not a receiving water),
  Cons_District (the conservation district serving the dairy), R_Current_Acres (land, not animals), GlobalID, the geometry (the attributes' Lat and Long are the layer's own WGS84 pair).
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, edit_date, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "wa-wsda-dairies"
STATE = "WA"
VERSION = 1
LAYER = "https://services3.arcgis.com/ikVUj9YUYY9keza1/arcgis/rest/services/WA_Dairies_2019_OCIO/FeatureServer/0"
WHERE = "1=1"
CAFO_STATUS = ("Active", "Inactive")
LABEL = "Current and approximate number"
KIND = {"R_Current_Milking": "Milking animals", "R_Current_Dry": "Mature dry animals",
        "R_Current_Heifers": "Heifers, 6 months old to fresh", "R_Current_Calves": "Calves, 0 to 6 months"}
PERMIT_KIND = "Confined Animal Feeding Operation (CAFO) permit"
KEY = re.compile(r"\d{1,6}(?: ?- ?\d{1,6}){0,4}")
CAFO_LINK = re.compile(r"WAG\d{6}")
# a placeholder is no address and no town: the field is null, counted (none on 2026-12-22)
PLACEHOLDER = re.compile(r"(?:address\s+)?unknown|tbd|n/?a|not\s+available|none", re.IGNORECASE)


def place(v) -> str | None:
    """An address or town cell as written, or None for a blank or a placeholder."""
    v = as_written(v)
    return None if v is None or PLACEHOLDER.fullmatch(v.strip()) else v
COLUMNS = {"AG_ID": ("text", True), "Business_Name": ("text", True), "S_Address": ("text", True),
           "S_City": ("text", True), "County": ("text", True), "Facility_Size": ("text", True),
           "CAFO_Status": ("text", True), "CAFO_ID": ("text", True),
           **{c: ("text", True) for c in KIND},
           "Lat": ("number", True), "Long": ("number", True)}
# the licence's status: asked for and checked on every row; blank is the only value the reader knows (module docstring)
LICENCE = "DNMA_Status"
COLUMNS[LICENCE] = ("text", True)
TEXT = [c for c, (kind, _n) in COLUMNS.items() if kind == "text" and c not in ("AG_ID", "CAFO_Status", LICENCE)]


def record(key: str, a: dict, read_at: str, source_updated: str | None) -> dict:
    lat, lon = a["Lat"], a["Long"]
    has_point = lat is not None and lon is not None
    cafo_id, cafo_status = as_written(a["CAFO_ID"]), as_written(a["CAFO_Status"])
    permit = {"number": cafo_id, "kind_as_written": PERMIT_KIND, "status_as_written": cafo_status}
    address = place(a["S_Address"])
    links = {"wsda_ag_id": key}
    if cafo_id and CAFO_LINK.fullmatch(cafo_id):
        links["cafo_permit"] = cafo_id
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["Business_Name"], address_as_written=address,
        address_basis="location" if address else None,
        town_as_written=place(a["S_City"]), county_as_written=a["County"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="site" if has_point else "none",
        size_as_written=a["Facility_Size"],
        animals_as_written=[{"label": LABEL, "kind": kind, "count": as_written(a[c])}
                            for c, kind in KIND.items() if as_written(a[c])],
        permits=[{k: v for k, v in permit.items() if v}] if cafo_id or cafo_status else [],
        link_ids=links, source_updated=source_updated, read_at=read_at,
        norm={"family": "cattle", "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld ids); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's permit status first: a row set aside below included
        if as_written(a["CAFO_Status"]) not in (None, *CAFO_STATUS):
            raise UnknownWord("CAFO status (CAFO_Status)")
        if as_written(a[LICENCE]) is not None:
            raise UnknownWord("licence status (DNMA_Status)")
    groups, dropped = {}, {}
    for a in rows:
        k = as_written(a["AG_ID"])
        if not (k and KEY.fullmatch(k)):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(k, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs[0], read_at, source_updated) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "placeholders left out (an address or town such as Unknown)": sum(
                 1 for rs in kept.values() for c in ("S_Address", "S_City")
                 if as_written(rs[0][c]) and place(rs[0][c]) is None),
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "CAFO permit numbers kept as written outside the WAG form": sum(
                 1 for r in out for p in r["permits"] if p.get("number") and not CAFO_LINK.fullmatch(p["number"]))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount"),
            "source_updated": edit_date(info)}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      source_updated=probed.get("source_updated"), withheld=withheld)
