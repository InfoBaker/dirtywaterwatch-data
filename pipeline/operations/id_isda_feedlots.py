"""Idaho's feedlots as the Idaho Department of Environmental Quality posts them (a map layer of Idaho State Department
of Agriculture data) -> data/build/operations/id-isda-feedlots.json.

Source (registry id-isda-feedlots; public, no sign-in, no token)
  LAYER, layer 0 "Feedlots (ISDA)" of the hosted service Feedlots__ISDA in the Idaho Department of Environmental
  Quality's ArcGIS organization. The layer's description (LAYER?f=json, read 2026-12-23): "Point Locations of ISDA
  Feedlots with Animal Capacity." Its credit line (copyrightText, the portal item's access information) names the
  Department of Agriculture's list of Dec. 3, 2015, and "DEQ GIS Group - Updates 9/20/23". The item's licence text:
  "No metadata has been supplied by the ISDA about this layer, Locational and attribute information should be verified
  by user, may contain missing, and /or outdated information." Every field's alias repeats its name; no field is
  defined. maxRecordCount 2,000; object-id field OBJECTID; editingInfo.dataLastEditDate 2024-01-29T21:18:33Z (the day
  the layer was published). 1,361 rows on 2026-12-23.

A run: the layer's description (the probe), then, when it changed, the count and pages of the layer's maxRecordCount
(3 requests on 2026-12-23, about 0.4 MB). Only the columns of COLUMNS are asked for.

The list's date (DATA_DATE, the source file's data_date): the credit's update of Sept. 20, 2023. The probe checks the
credit line against CREDIT (its two dates and its words; the name of the department's contact person is not kept here)
and the layer's edit date against EDITED: a credit line of other words or dates, a layer that gives no edit date
(editingInfo), or an edit after EDITED fails the read (unknown_word) until the source file's data_date and this reader
are brought up to date, so the date the site prints is never older than the list.

Record (operations/schema.py), one per row
  source_key  the layer has no id of its own, and its OBJECTID is numbered afresh whenever the layer is published. The
              key is "f" and the first 16 hexadecimal digits of the SHA-256 of three published values joined by line
              feeds (key_basis below): the facility name folded, the county folded (fold: lower case, apostrophes
              dropped, every other run of punctuation and blanks one blank), and the point, DD_LAT and DD_LONG joined
              by one blank, each the number the layer gives written as Python writes a float (repr: the shortest
              decimal that reads back as the same number, "42.51", "-116.0" for a whole degree; blank for none). On
              2026-12-23 the 1,361 rows gave 1,361 keys (three names stand on two rows each; one name and county on
              two rows with two points). Rows of one key that differ in any column the record uses are not published
              (counted; named in the log by key).
  name        FACILITY_N as written: the layer's one name column.
  address     none, and no town: FACILITY_A and CITY are never asked for (Fields not asked for). County COUNTY.
  point       DD_LAT and DD_LONG as given in the attributes, on DATUM NAD83 (every row on 2026-12-23: a point on another
              datum, or none named, fails the read); point_basis not_stated: the layer calls them point locations and
              does not say what a point marks. The layer's degree-minute-second columns repeat the same points
              (within 0.0004 degree on 2026-12-23) and are not asked for.
  type        OPR_TYPE as written (TYPES: Backgrounding, Finishing, Adult Cattle, Winter Feeding, Dairy Heifer, Mixed;
              any other word fails the read).
  animals     CAPACTY as one entry, label "Animal capacity" (the layer's own words, "with Animal Capacity"), no kind,
              the count as the layer gives it.
  size        OPR_SIZE as written (a range of head such as "300-999", as the layer writes it).
  status      none: the layer has no status column (the registry file says gives_no_status: true).
  norm        family cattle where the type names cattle (Adult Cattle, Dairy Heifer), else not stated; status not
              stated; class none.
  permits, link_ids, record_url: none; the layer carries no permit number, no id and no page for a feedlot.

Contact text: the rows of one key are compared as the layer gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted.

Fields not asked for, and why
  FACILITY_A and CITY (an address and a town; the layer defines neither column, and on 2026-12-23 13 street addresses
  each stood on 2 to 5 feedlots, 33 rows, whose points lie 3 to 389 km apart, and 62 values receive mail only, so the
  column does not give the feedlot's place), CONTAMINANT (a field with no definition on the layer or its item: a
  listing never says anything of a release), Override and RuleID (the map's drawing rules), LONG_DMS and LAT_DMS (the
  same points in degrees, minutes and seconds), OBJECTID beyond the page order. The layer carries no owner, contact,
  telephone number or e-mail address.
"""
from __future__ import annotations

import hashlib
import re

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             arcgis_rows, blank_contact_groups, bounded_int, check_columns, edit_date, oid_field)
from operations.schema import as_written, operation, reads_as_contact

SOURCE_ID = "id-isda-feedlots"
STATE = "ID"
VERSION = 2
LAYER = "https://services1.arcgis.com/Kr5oFycwwDsdTyVH/arcgis/rest/services/Feedlots__ISDA/FeatureServer/0"
WHERE = "1=1"
# the list's date, the source file's data_date: the credit line's update of Sept. 20, 2023
DATA_DATE = "2023-09-20"
# the credit line (copyrightText) as read 2026-12-23, its blanks folded: the department's list of Dec. 3, 2015, then
# the DEQ GIS group's updates of Sept. 20, 2023; the contact person's name between them (no digit, no comma) is not
# kept
CREDIT = re.compile(r"ID Dept of Agriculture, [^\n,\d]{1,60} Dec 3, 2015 DEQ GIS Group - Updates 9/20/23")
# the layer's last edit as read 2026-12-23: the day the layer was published; a later edit fails the read
EDITED = "2024-01-29T21:18:33Z"
DATUMS = ("NAD83",)
LABEL = "Animal capacity"
KEY_BASIS = "facility name and county, case and punctuation folded, and the map point as the layer gives it"
TYPES = {"Backgrounding": None, "Finishing": None, "Adult Cattle": "cattle", "Winter Feeding": None,
         "Dairy Heifer": "cattle", "Mixed": None}
COLUMNS = {"FACILITY_N": ("text", True), "COUNTY": ("text", True), "OPR_TYPE": ("text", True),
           "CAPACTY": ("number", True), "OPR_SIZE": ("text", True), "DD_LAT": ("number", True),
           "DD_LONG": ("number", True), "DATUM": ("text", True)}
TEXT = ("FACILITY_N", "COUNTY", "OPR_SIZE")


def fold(text) -> str:
    """A value folded for the key: lower case, apostrophes dropped, every other run of punctuation and blanks one
    blank, no blank at either end."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", (text or "").casefold().replace("'", "").replace("’", "")).split())


def coordinate_text(v) -> str:
    """A coordinate for the key: the number the layer gives, written as Python writes a float (repr); "" for none."""
    return "" if v is None else repr(float(v))


def key_of(a: dict) -> str:
    """Only values the record publishes: the name ("" where it reads as a contact and the record leaves it blank),
    the county, and the point only where both coordinates are given (the record publishes no point otherwise)."""
    lat, lon = a["DD_LAT"], a["DD_LONG"]
    point = f"{coordinate_text(lat)} {coordinate_text(lon)}" if lat is not None and lon is not None else ""
    name = "" if reads_as_contact(a["FACILITY_N"]) else fold(a["FACILITY_N"])
    text = "\n".join((name, fold(a["COUNTY"]), point))
    return "f" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def record(key: str, a: dict, read_at: str, source_updated: str | None) -> dict:
    lat, lon = a["DD_LAT"], a["DD_LONG"]
    has_point = lat is not None and lon is not None
    kind = as_written(a["OPR_TYPE"])
    capacity = a["CAPACTY"]
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["FACILITY_N"], county_as_written=a["COUNTY"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        type_as_written=kind, size_as_written=a["OPR_SIZE"],
        animals_as_written=[{"label": LABEL, "kind": None, "count": capacity}] if capacity is not None else [],
        source_updated=source_updated, read_at=read_at, key_basis=KEY_BASIS,
        norm={"family": TYPES.get(kind) or "not_stated", "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's type and datum first: a row set aside below included
        if as_written(a["OPR_TYPE"]) is not None and as_written(a["OPR_TYPE"]) not in TYPES:
            raise UnknownWord("type (OPR_TYPE)")
        if (a["DD_LAT"] is not None or a["DD_LONG"] is not None) and as_written(a["DATUM"]) not in DATUMS:
            raise UnknownWord("datum (DATUM)")
    groups = {}
    for a in rows:
        groups.setdefault(key_of(a), []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    # the rows of one key are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs[0], read_at, source_updated) for k, rs in kept.items()]
    dropped = {}
    if withheld:
        dropped["rows of one key that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def check_dates(info: dict) -> str:
    """The layer's edit date, after checking that the credit line and the edit date are the ones this reader and the
    source file's data_date were written for (module docstring); a change, or no edit date, fails the read."""
    credit = info.get("copyrightText")
    if not (isinstance(credit, str) and CREDIT.fullmatch(" ".join(credit.split()))):
        raise UnknownWord("credit line and its dates (copyrightText)")
    edited = edit_date(info)
    if edited is None:
        raise ReadError("unknown_word", "the layer gives no edit date")
    if edited > EDITED:
        raise ReadError("unknown_word", "the layer was edited after the date its source file gives")
    return edited


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    edited = check_dates(info)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount"),
            "source_updated": edited}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      source_updated=probed.get("source_updated"), withheld=withheld)
