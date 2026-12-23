"""Idaho's dairies as the Idaho Department of Environmental Quality posts them (a map layer of Idaho State Department
of Agriculture data) -> data/build/operations/id-isda-dairies.json.

Source (registry id-isda-dairies; public, no sign-in, no token)
  LAYER, layer 1 "Dairy Locations (ISDA)" of the hosted service Dairy_Locations__ISDA in the Idaho Department of
  Environmental Quality's ArcGIS organization. The layer's description (LAYER?f=json, read 2026-12-23) begins
  "Locations of Active Dairies, inspected by the Id Dept of Ag." Its credit line (copyrightText, the portal item's
  access information): "ISDA -- 2017 w/ 2016 Final Inspection data." The item's licence text: "No metadata has been
  supplied by the ISDA about this layer, locational and attribute information are approximate and should be verified
  by the user. CAFO estimates by county, Not to be displayed At scales below 1:100,000". Every field's alias repeats
  its name; no field is defined. maxRecordCount 2,000; object-id field OBJECTID; editingInfo.dataLastEditDate
  2024-01-29T21:19:49Z (the day the layer was published). 586 rows on 2026-12-23.

A run: the layer's description (the probe), then, when it changed, the count and pages of the layer's maxRecordCount
(3 requests on 2026-12-23, about 0.2 MB). Only the columns of COLUMNS are asked for.

The list's date (DATA_DATE, the source file's data_date): "2017", the year the credit line gives, alone; the export
judges the list's age by the last day of that year, Dec. 31, 2017, so it is never greater than the credit line
allows. The probe checks the credit line against CREDIT and the layer's edit date against EDITED: other words or
dates, a layer that gives no edit date (editingInfo), or an edit after EDITED fail the read (unknown_word) until the
source file and this reader are brought up to date.

Record (operations/schema.py), one per row
  source_key  DAIRYID as written (KEY: "DY" and seven or eight digits, "DEQ" or "DQ" and seven to nine digits, a
              letter after them on a few), a hyphen and the first 8 hexadecimal digits of the SHA-256 of the row's
              name folded (fold: lower case, apostrophes dropped, every other run of punctuation and blanks one blank),
              on every row (key_basis below), so a record keeps its key when its id gains or loses another row. On
              2026-12-23 the 586 rows held 564 ids: 17 ids stand on 39 rows, and on each such id every row names a
              facility of its own (COMPANY differs on every row of the id, with its own animal units and, on seven
              ids, its own point); the 586 rows gave 586 keys. Rows of one key that differ in any column the record
              uses are not published (counted; named in the log by key). The id itself is in link_ids.isda_dairy_id on
              every record.
  name        COMPANY as written: the layer's one name column (the dairy's name; on some rows a person's name, as the
              department writes the dairy's name).
  address     none: the layer's address columns (COMP_ADDRE, COMP_CITY, ZIP) are the company's, a mailing address,
              and are never asked for. County COUNTY as written.
  point       LATITUDE and LONGITUDE as given in the attributes, on DATUM NAD83 (every row on 2026-12-23: a point on
              another datum, or none named, fails the read); point_basis not_stated: the layer calls them locations
              and does not say what a point marks. No point method: GEOSRC (ISDA 574, IDEQ 11, DEQ 1; not defined by
              the layer) names who placed the point, not how it was made, and is not asked for.
  animal units  CAFO_AU as the layer gives it (its name says CAFO animal units; zero on 3 rows, kept as written).
  status      STATUS as written. The layer defines none of its letters (A 575, P 8, I 2, C 1 on 2026-12-23; the
              layer's description names "Active Dairies"), so each stays as written and the record's status is not
              stated (STATUS: the fixed table of the letters read; any other value fails the read). The registry file
              does not say gives_no_status: the layer gives a status column.
  norm        family not stated (the layer gives no animal kind; the department's dairy program covers cow, goat and
              sheep dairies); status not stated; class none.
  permits, record_url: none; the layer carries no permit number and no page for a dairy.

Contact text: the rows of one key are compared as the layer gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted.

Fields not asked for, and why
  COMP_ADDRE, COMP_CITY, STATE, ZIP (the company's mailing address), GEOSRC (who placed the point), NITRATE, ISOTOPE,
  SAMPLE_DAT and CONTAMINANT (sample fields with no definition on the layer or its item: a listing never says anything
  of a release), TRS and TRSQQ (the public land survey section of the point), EASTING and NORTHING (the same point on a
  state plane), Override and RuleID (the map's drawing rules), OBJECTID beyond the page order. The layer carries no
  telephone number or e-mail address.
"""
from __future__ import annotations

import hashlib
import re

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             arcgis_rows, blank_contact_groups, bounded_int, check_columns, edit_date, oid_field)
from operations.schema import as_written, operation, reads_as_contact

SOURCE_ID = "id-isda-dairies"
STATE = "ID"
VERSION = 2
LAYER = "https://services1.arcgis.com/Kr5oFycwwDsdTyVH/arcgis/rest/services/Dairy_Locations__ISDA/FeatureServer/1"
WHERE = "1=1"
# the list's date, the source file's data_date: the credit line's year, as it gives it (module docstring)
DATA_DATE = "2017"
# the credit line (copyrightText) as read 2026-12-23, its blanks folded
CREDIT = re.compile(r"ISDA -- 2017 w/ 2016 Final Inspection data\.")
# the layer's last edit as read 2026-12-23: the day the layer was published; a later edit fails the read
EDITED = "2024-01-29T21:19:49Z"
DATUMS = ("NAD83",)
KEY = re.compile(r"(?:DY ?\d{7,8}|DQ\d{8}|DEQ\d{7,9})[A-Za-z]?")
KEY_BASIS = "dairy id and facility name, the name case and punctuation folded"
STATUS = {"A": "not_stated", "C": "not_stated", "I": "not_stated", "P": "not_stated"}
SHARED_NOTE = "rows of a dairy id that other rows share, each kept as its own facility"
COLUMNS = {"DAIRYID": ("text", True), "STATUS": ("text", True), "CAFO_AU": ("number", True),
           "COMPANY": ("text", True), "COUNTY": ("text", True), "LATITUDE": ("number", True),
           "LONGITUDE": ("number", True), "DATUM": ("text", True)}
TEXT = ("COMPANY", "COUNTY")


def fold(text) -> str:
    """A name folded for the key: lower case, apostrophes dropped, every other run of punctuation and blanks one
    blank, no blank at either end."""
    return " ".join(re.sub(r"[^0-9a-z]+", " ", (text or "").casefold().replace("'", "").replace("’", "")).split())


def key_of(dairy_id: str, a: dict) -> str:
    """The id and a hash of the published name ("" where it reads as a contact and the record leaves it blank)."""
    name = "" if reads_as_contact(a["COMPANY"]) else fold(a["COMPANY"])
    return f"{dairy_id}-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:8]


def record(key: str, dairy_id: str, a: dict, read_at: str, source_updated: str | None) -> dict:
    lat, lon = a["LATITUDE"], a["LONGITUDE"]
    has_point = lat is not None and lon is not None
    status = as_written(a["STATUS"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["COMPANY"], county_as_written=a["COUNTY"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        animal_units_as_written=a["CAFO_AU"], status_as_written=status,
        link_ids={"isda_dairy_id": dairy_id}, source_updated=source_updated, read_at=read_at,
        key_basis=KEY_BASIS,
        norm={"family": "not_stated", "status": STATUS[status] if status else "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status and datum first: a row set aside below included
        if as_written(a["STATUS"]) is not None and as_written(a["STATUS"]) not in STATUS:
            raise UnknownWord("status (STATUS)")
        if (a["LATITUDE"] is not None or a["LONGITUDE"] is not None) and as_written(a["DATUM"]) not in DATUMS:
            raise UnknownWord("datum (DATUM)")
    by_id, dropped = {}, {}
    for a in rows:
        k = as_written(a["DAIRYID"])
        if not (k and KEY.fullmatch(k)):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        by_id.setdefault(k, []).append(a)
    groups, id_of = {}, {}
    for dairy_id, rs in by_id.items():
        for a in rs:
            key = key_of(dairy_id, a)           # the id and the row's own name, on every row
            groups.setdefault(key, []).append(a)
            id_of[key] = dairy_id
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    # the rows of one key are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, id_of[k], rs[0], read_at, source_updated) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one key that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             SHARED_NOTE: sum(len(rs) for k, rs in kept.items() if len(by_id[id_of[k]]) > 1),
             "dairy ids on more than one row": sum(1 for rs in by_id.values() if len(rs) > 1),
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
