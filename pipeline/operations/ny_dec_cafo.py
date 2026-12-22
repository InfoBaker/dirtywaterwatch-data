"""New York DEC's concentrated animal feeding operations (the DECinfo Locator layer) -> data/build/operations/
ny-dec-cafo.json.

Source (registry ny-dec-cafo; public, no sign-in, no token)
  LAYER, "Concentrated Animal Feeding Operations (CAFOs)" in the service DEC describes as "Permits and Registrations
  Layers for the DEC Info Locator". The layer's own description and metadata are blank (LAYER?f=json and
  LAYER/metadata, read 2026-12-22); its field aliases repeat the column names. DEC describes the layer on its
  DECinfo Locator Layers page (dec.ny.gov/maps/interactive-maps/decinfo-locator/layers, read 2026-12-22): CAFOs "are
  farms that meet herd size thresholds and that also confine those animals for 45 days or longer during any 12-month
  period in an area that does not produce vegetation. CAFOs are covered under the CAFO General Permit", with the
  fields "Facility location, SPDES ID, farm size", updated "Annually" ("Last updated 10/2/2026"). maxRecordCount
  2,000; object-id field OBJECTID; no editingInfo (a MapServer: no data date, so no change probe; read weekly).

A run: the layer's count, then one page (2 requests; about 150 KB on 2026-12-22: 455 rows).

Status: the layer has no status column, and DEC does not say that the farms the layer lists are covered now: its
sentence "CAFOs are covered under the CAFO General Permit" defines the program, and the layer's own description is
blank. The registry file says gives_no_status: true (and not lists_only_current), so every record's
status_as_written is null and norm.status not_stated: each operation with a point is drawn, and its source line says
the list gives no status.

Record (operations/schema.py)
  source_key  SPDES_ID, the farm's coverage number under DEC's State Pollutant Discharge Elimination System (KEY:
              NYA00E001 form on every row read 2026-12-22). Rows of one number are one operation only when they agree
              on every field the record uses; else none is published (counted, named in the log by number).
  name FACILITY_NAME. No address, town or county: the layer has none (FM_REG is DEC's region number).
  size        FACILITY_SIZE as written ("Large" or "Medium": DEC's "farm size").
  animals     none: the layer gives no animal type or count.
  permits     SPDES_ID as the permit number.
  point       LAT and LON as given in the attributes; point_basis not_stated: DEC calls it the "Facility location"
              and does not say what the point marks.
  record_url  MOREINFO as written (DEC's CAFO program page, the same on every row).
  norm        status not_stated (no status column); family not_stated (no animal type); class none (the size word is
              size_as_written).
  link_ids    spdes_permit: SPDES_ID.

The key: a row whose SPDES_ID does not match KEY is not published, counted as "key outside its pattern", and its key
is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  FM_REG (DEC's administrative region number), OBJECTID. The layer carries no owner, contact, mailing address,
  telephone number or e-mail address.
"""
from __future__ import annotations

import re

from operations.base import CONTACT_NOTE, ReadResult, arcgis_count, arcgis_rows, blank_contact_groups, check_columns
from operations.schema import as_written, operation

SOURCE_ID = "ny-dec-cafo"
STATE = "NY"
VERSION = 2          # 2: a cell that reads as a contact is blanked after the rows are compared
LAYER = "https://gisservices.dec.ny.gov/arcgis/rest/services/dil/dil_permits_and_regs/MapServer/27"
WHERE = "1=1"
ORDER = "OBJECTID"
PAGE = 1000
KEY = re.compile(r"NY[A-Z0-9]\d{2}[A-Z0-9]\d{3}")     # NYA00E001 (all 455 read 2026-12-22)
COLUMNS = {ORDER: ("int", False), "SPDES_ID": ("text", False), "FACILITY_NAME": ("text", True),
           "FACILITY_SIZE": ("text", True), "LAT": ("number", True), "LON": ("number", True),
           "MOREINFO": ("text", True)}
SAME = tuple(k for k in COLUMNS if k != ORDER)


def record(a: dict, read_at: str) -> dict:
    key = as_written(a["SPDES_ID"])
    lat, lon = a["LAT"], a["LON"]
    has_point = lat is not None and lon is not None
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["FACILITY_NAME"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        size_as_written=a["FACILITY_SIZE"], permits=[{"number": key}], record_url=a["MOREINFO"],
        link_ids={"spdes_permit": key}, read_at=read_at,
        norm={"family": "not_stated", "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    check_columns(rows, COLUMNS)
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["SPDES_ID"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1)
    # the rows of one permit are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld},
                                         ("FACILITY_NAME", "FACILITY_SIZE", "MOREINFO"))
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, ORDER, PAGE, count, COLUMNS)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
