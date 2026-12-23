"""Utah's feeding operations under the general permit UTG080000 in the Utah Geospatial Resource Center's layer of UPDES
permit sites -> data/build/operations/ut-ugrc-updes-cafo.json.

Source (registry ut-ugrc-updes-cafo; public, no sign-in, no token; licence CC BY 4.0)
  LAYER, layer 0 of the hosted service UPDESSites, portal item "Utah UPDES Sites" of the Utah Geospatial Resource
  Center (UGRC). The item's summary (read 2026-12-23): "This shapefile contains the location and permit numbers for
  UPDES permitted water discharge facilities in Utah."; its description: "GIS spatial data containing information
  from the Integrated Compliance Information System (ICIS) for water discharge permitted facilities within Utah.
  These data are derived from Enviromental Protection Agency's (EPA's) National Pollutant Discharge Elimination
  System (NPDES) program." The layer's own description is blank and every alias repeats its field's name.
  maxRecordCount 2,000; object-id field OBJECTID; editingInfo.dataLastEditDate the change probe (2026-11-19 when read
  2026-12-23). The layer holds 1,382 rows of every UPDES permit; the reader reads the rows whose permit number is a
  coverage under the general permit for concentrated animal feeding operations, UTG080000 (WHERE: NPDES_ID LIKE
  'UTG08%'): 68 rows of 54 permit numbers on 2026-12-23. The layer names no other row a feeding operation (one other
  row carries a livestock code in PRIM_CODE, 0273, a fish hatchery's permit under another general permit; not read).

A run: the layer's description (the probe), then, when it changed, the count and pages of the layer's maxRecordCount
(3 requests on 2026-12-23, about 30 KB). Only the columns of COLUMNS are asked for, with each row's geometry in WGS84
degrees (returnGeometry, outSR 4326: operations.mo_dnr_afo.layer_points, which fails a page whose points are in
another reference).

The list's date (DATA_DATE, the source file's data_date): the newest issue or effective date among the rows read,
Dec. 1, 2008, on 2026-12-23; the oldest is Jan. 1, 2000 (DATES_FROM). A row whose issue or effective date lies after
DATA_DATE or before DATES_FROM fails the read (unknown_word) until the source file's data_date and note and this
reader are brought up to date, so the date and the years the site prints hold for every row.

Record (operations/schema.py), one per permit number
  source_key  NPDES_ID (KEY: UTG08 and four digits). The rows of one number are one operation when they agree on
              every column the record uses (on 2026-12-23, 12 numbers stand on two to four rows, which differ only in
              the permittee's address, a column not asked for); rows of one number that differ are not published
              (counted; named in the log by number). A row whose number does not match KEY is not published (counted
              as "key outside its pattern"; never logged).
  name        FACILITY as written: the layer's facility name (PERMITEE, the permit holder, is never asked for).
  address     none, and no town. LOCATION is never asked for: blank on 66 of 68 rows on 2026-12-23, and one of its
              two values repeats the permittee's mailing block. The permittee's block (PERMITEE, OFFICIAL, PHONE,
              ADDRESS, CITY, STATE, ZIP: ADDRESS holds post office boxes and differs between the rows of one permit) is
              never asked for either. County COUNTY as written.
  point       the row's geometry in WGS84 degrees, given by the layer's own server (outSR 4326); a row without a
              geometry of two numbers has no point (counted with the operations without one). point_basis not_stated:
              the item says the layer holds "the location" of each facility and does not say what a point marks. The
              text columns LAT_DEG and LONG_DEG are not asked for: on 2026-12-23 three of their longitudes lack the
              minus sign that the geometry carries (UTG080056, UTG080059, UTG080067), and the other 65 rows agree with
              the geometry within 0.000012 degree.
  permits     one entry: number NPDES_ID, kind_as_written KIND, the general permit's name on the Utah Department of
              Environmental Quality's page for feeding operation permits (PERMIT_PAGE, read 2026-12-23: "General
              Permit – Concentrated Animal Feeding Operations (CAFO’s): UTG080000"), and its dates as UTC dates of the
              layer's epoch milliseconds under the column names read as words (DATES). The layer writes local midnight
              (06:00 or 07:00 UTC), so each UTC date is the date as the layer means it.
  status      none (gives_no_status): the layer's dates are not kept current. It gives 67 of the 68 rows an expiration
              date of Sept. 30, 2008; EPA's permit file (its archive of Dec. 20, 2026) holds eight of these coverages
              with the same expiration date and a later termination date (seven on Aug. 1, 2014, one on April 28,
              2009), so a coverage ran past the expiration date the layer gives. No status is derived from a date.
  receiving water  WATERBODY as written (blank on 54 rows).
  norm        family not stated (PRIM_CODE, a code the layer does not define, is not read); status not stated; class
              none.
  link_ids    npdes_permit (the number: already the federal form) and master_general_permit UTG080000.
  record_url  none.

Columns (COLUMNS) are checked against each page's declared fields and on every row: a missing column, or one of another
type, fails the read; maxRecordCount must be a whole number from 1 to 10,000. The rows of one number are compared on
those columns and the point.

Contact text: the rows of one number are compared as the layer gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted.

Fields not asked for, and why
  PERMITEE (the permit holder; FACILITY names the facility on every row), OFFICIAL, PHONE, ADDRESS, CITY, STATE and ZIP
  (the permittee's contact and mailing block), SUPP_ADDR, SUPP_CITY, SUP_STATE and SUP_ZIP (a second mailing block),
  LOCATION (address above), LAT_DEG and LONG_DEG (point above), STUDY, PRIM_CODE (an undefined code), NAD83UTM_X and
  NAD83UTM_Y (the same point in UTM metres), OBJECTID beyond the page order.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             blank_contact_groups, bounded_int, check_columns, edit_date, epoch_date, oid_field)
from operations.mo_dnr_afo import X, Y, layer_points
from operations.schema import as_written, operation

SOURCE_ID = "ut-ugrc-updes-cafo"
STATE = "UT"
VERSION = 2
LAYER = "https://services1.arcgis.com/99lidPhWCzftIe9K/arcgis/rest/services/UPDESSites/FeatureServer/0"
WHERE = "NPDES_ID LIKE 'UTG08%'"
GENERAL_PERMIT = "UTG080000"
PERMIT_PAGE = ("https://deq.utah.gov/water-quality/concentrated-animal-feeding-operations-cafo-and-animal-feeding-"
               "operations-afo-water-quality-permits")
KIND = "General Permit – Concentrated Animal Feeding Operations"
KEY = re.compile(r"UTG08\d{4}")
# the list's date, the source file's data_date: the newest issue or effective date among the rows read; and the oldest
DATA_DATE = "2008-12-01"
DATES_FROM = "2000-01-01"
DATES = (("ISSUE_DATE", "Issue date"), ("EFFEC_DATE", "Effective date"), ("EXP_DATE", "Expiration date"))
COLUMNS = {"NPDES_ID": ("text", True), "FACILITY": ("text", True), "COUNTY": ("text", True),
           "WATERBODY": ("text", True), "ISSUE_DATE": ("date", True), "EFFEC_DATE": ("date", True),
           "EXP_DATE": ("date", True)}
TEXT = ("FACILITY", "COUNTY", "WATERBODY")


def check_dates(rows: list[dict]) -> None:
    """Every row's issue and effective dates lie from DATES_FROM to DATA_DATE (module docstring); any other fails."""
    for a in rows:
        for c in ("ISSUE_DATE", "EFFEC_DATE"):
            d = epoch_date(a[c])
            if d is not None and not DATES_FROM <= d <= DATA_DATE:
                raise UnknownWord("permit date outside the list's dates (ISSUE_DATE, EFFEC_DATE)")


def record(key: str, a: dict, read_at: str, source_updated: str | None) -> dict:
    lat, lon = (a[Y], a[X]) if a[X] is not None and a[Y] is not None else (None, None)
    permit = {"number": key, "kind_as_written": KIND,
              "dates_as_written": {label: d for c, label in DATES if (d := epoch_date(a[c]))}}
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["FACILITY"], county_as_written=a["COUNTY"],
        lat=lat, lon=lon, point_basis="not_stated" if lat is not None else "none",
        permits=[{k: v for k, v in permit.items() if v not in (None, {})}],
        receiving_water_as_written=a["WATERBODY"],
        link_ids={"npdes_permit": key, "master_general_permit": GENERAL_PERMIT},
        source_updated=source_updated, read_at=read_at,
        norm={"family": "not_stated", "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld numbers); independent of row order."""
    check_columns(rows, COLUMNS)
    check_dates(rows)               # every row's dates first: a row set aside below included
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["NPDES_ID"])
        if not (key and KEY.fullmatch(key)):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items()
                      if len({tuple(as_written(x[c]) for c in (*COLUMNS, X, Y)) for x in rs}) > 1)
    # the rows of one number are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs[0], read_at, source_updated) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations with a federal permit number": len(out),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount"),
            "source_updated": edit_date(info)}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = layer_points(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      source_updated=probed.get("source_updated"), withheld=withheld)
