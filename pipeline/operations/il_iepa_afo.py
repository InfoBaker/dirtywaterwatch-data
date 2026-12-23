"""Illinois EPA's animal feeding operations inventory (the Bureau of Water's map service) -> data/build/operations/
il-iepa-afo.json.

Source (registry il-iepa-afo; public, no sign-in, no token)
  LAYER, layer 0 "Animal Feeding Operations Inventory" of the map service "AnimalFeedingOperationInventory"
  (map name "Animal Feeding Operation Inventory") in the Water folder of Illinois EPA's GIS server
  (geoservices.epa.illinois.gov). Read 2026-12-22: the service's description, its service description, its copyright
  text and its item's summary, description and access information are blank (MapServer?f=json,
  MapServer/info/itemInfo?f=json); the layer's description and copyright text are blank (LAYER?f=json). The field
  aliases repeat the column names, except Species_Types, whose alias is "Species/Types"; no field has a description
  and no field has a domain. Nothing in the service says what an entry is beyond the layer's name, what a point marks,
  whether the inventory holds only current operations, or how current it is. The layer has no editingInfo (a
  MapServer: no data date, so no change probe; read weekly). maxRecordCount 2,000; object-id field OBJECTID.
  Illinois EPA's CAFO page (epa.illinois.gov/topics/water-quality/watershed-management/cafos.html, read 2026-12-22)
  does not mention the inventory.

A run: the layer's count, then one page (2 requests; about 106 KB on 2026-12-22: 603 rows).

Name: the layer has no name column. Every record's name_as_written is null; the record is known by its key, the
county and the kind of animal.

Status: the layer has no status column and Illinois EPA says nothing about whether the operations listed are current.
Every record's status_as_written is null and norm.status not_stated. The registry file says gives_no_status: true (it
does not declare lists_only_current): each operation with a point is drawn, and the site says the list gives no
status.

Record (operations/schema.py)
  source_key  BOWID, the agency's identifier (its alias is BOWID, not expanded; the layer's display field; KEY: "W"
              and ten digits on every row read 2026-12-22). Rows of one id are one operation only when they agree on every column the
              record uses (SAME: county, kind of animal, latitude, longitude); rows of one id that differ in any of
              those are not published: counted, and named in the log by id. On 2026-12-22, 603 rows held 597 ids:
              one id on three rows that agree in full (one operation), and four ids on two rows each whose points
              differ by 0.02 to 6.3 km (withheld: the layer does not say which point is the operation's, or whether
              the id covers two sites).
  name        none (above). No address and no town: the layer has none.
  county      County as written; a placeholder (PLACEHOLDER: "Unknown", "N/A" and the like) is no county: null,
              counted.
  animals     one entry {label "Species/Types", kind, count null}: the label is the column's alias, the kind is
              Species_Types as written (trailing blanks trimmed: the layer writes "Swine " with a blank), and the
              layer gives no head count. Words read 2026-12-22 (also the layer's own renderer values): Swine, Dairy,
              Cattle, Turkeys, Layer (Dry System), Chickens (Dry System). Each word maps to a family by the fixed
              table FAMILY_OF; a word the table does not hold fails the read (a new word is a code change). A blank
              kind is no entry and family not_stated.
  permits     none: the layer lists no permit.
  point       Latitude and Longitude as given in the attributes (the geometry, asked not to be returned, is the same
              point projected); point_basis not_stated: the layer does not say what the point marks.
  record_url  none: the layer links to no page per operation.
  norm        status not_stated (no status column); family by FAMILY_OF; class none (the layer names no class).
  link_ids    il_bow_id: BOWID.

The key: a row whose BOWID does not match KEY is not published, counted as "key outside its pattern", and its key
is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; the read asks for these columns only.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  HUC12 (the 12-digit hydrologic unit code of a watershed, blank on 335 of 603 rows on 2026-12-22; the layer does not
  say whether it is the watershed of the point or of a receiving water, and the record has no field for a
  watershed), OBJECTID (a row number), Shape (the same point as Latitude and Longitude). The layer carries no owner,
  contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_rows, blank_contact_groups,
                             check_columns)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "il-iepa-afo"
STATE = "IL"
VERSION = 1
LAYER = ("https://geoservices.epa.illinois.gov/arcgis/rest/services/Water/AnimalFeedingOperationInventory/"
         "MapServer/0")
WHERE = "1=1"
ORDER = "OBJECTID"
PAGE = 1000
KEY = re.compile(r"W\d{10}")                 # W0018210009 form (all 603 rows read 2026-12-22)
SPECIES_LABEL = "Species/Types"              # the alias of Species_Types
# the layer's words for the kind of animal (trailing blanks trimmed) -> family
FAMILY_OF = {"Swine": "swine", "Dairy": "cattle", "Cattle": "cattle", "Turkeys": "poultry",
             "Layer (Dry System)": "poultry", "Chickens (Dry System)": "poultry"}
# a county cell that names no county
PLACEHOLDER = {"unknown", "tbd", "n/a", "na", "not available", "none"}
COLUMNS = {ORDER: ("int", False), "BOWID": ("text", False), "County": ("text", True),
           "Species_Types": ("text", True), "Latitude": ("number", True), "Longitude": ("number", True)}
SAME = ("County", "Species_Types", "Latitude", "Longitude")


def county(v):
    """The county as written, or None for a blank or a placeholder."""
    v = as_written(v)
    return None if v is None or v.strip().lower() in PLACEHOLDER else v


def record(a: dict, read_at: str) -> dict:
    key = as_written(a["BOWID"])
    kind = as_written(a["Species_Types"])
    lat, lon = a["Latitude"], a["Longitude"]
    has_point = lat is not None and lon is not None
    return operation(
        SOURCE_ID, key, STATE,
        county_as_written=county(a["County"]),
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        animals_as_written=[{"label": SPECIES_LABEL, "kind": kind, "count": None}] if kind else [],
        link_ids={"il_bow_id": key}, read_at=read_at,
        norm={"family": family_of({FAMILY_OF[kind]} if kind else set()), "status": "not_stated",
              "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's kind first: a row set aside below included
        kind = as_written(a["Species_Types"])
        if kind is not None and kind not in FAMILY_OF:
            raise UnknownWord("kind of animal (Species_Types)")
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["BOWID"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1)
    # the rows of one id are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld},
                                         ("County", "Species_Types"))
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "counties left out (placeholder)": sum(1 for rs in kept.values()
                                                    if as_written(rs[0]["County"]) and county(rs[0]["County"]) is None),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, ORDER, PAGE, count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
