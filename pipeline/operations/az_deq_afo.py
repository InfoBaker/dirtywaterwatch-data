"""Arizona DEQ's permitted places typed as commercial animal feeding operations or dairies (the department's permits
map layer) -> data/build/operations/az-deq-afo.json.

Source (registry az-deq-afo; public, no sign-in, no token)
  LAYER, layer 0 "Air/Waste/Water Permits" of the hosted feature service "Permits" of the Arizona Department of
  Environmental Quality (ArcGIS Online). The service's and the item's description (read 2026-12-23): "The dataset
  consists of permitted locations for ten environmental programs and is regenerated daily." Each row is one permit
  (licence) at one place; the place has its own id (PLACE_ID), name, address, city, county, ZIP code, map point and
  place type. The rows read are those WHERE selects: the place types "CAFO - COMMERCIAL ANIMAL FEEDING OPERATION"
  and "DAIRY" (16 of 33,378 rows on 2026-12-23, by the layer's own count query: 13 and 3, at 9 and 3 places). The
  layer's description and the field aliases define nothing (the aliases repeat the column names); no field has a
  domain. maxRecordCount 2,000; object-id field OBJECTID; editingInfo gives the data date (the change probe).
  The department's own pages on feeding operations (azdeq.gov) answer a bot check; they are never read.

A run: the layer's description, the count and one page (3 requests; about 40 KB on 2026-12-23).

What a place's permits are: the department's licences of every program at the place (on 2026-12-23: air quality
registrations and Class II licences, drinking water construction approvals, historic groundwater permits, biosolids
applicator registrations, a waste tire site registration, a composting registration, one individual AZPDES permit and
two stormwater authorizations). The layer gives no permit number (LTF_ID is the licensing time frame's id) and no
federal permit number, so no record carries link_ids.npdes_permit.

Status: PERMIT_STATUS, the permit's status as the layer writes it, by the fixed table STATUS (the words the whole
layer held on 2026-12-23, by a returnDistinctValues query): ISSUED in force, PENDING not in force. Another word, on
any row, stops the read (a new word is a code change). STAT_CODE repeats the word as one letter (I, P): not kept.
The place's status: the layer lists a place as a permitted location by its permits, none of which is a version of
another, so a place is in force when any of its permits is ISSUED (status_as_written "ISSUED") and not in force when
every one is PENDING (status_as_written "PENDING"); each permit keeps its own word on its permit line. The layer
holds permits whose expiration date has passed under ISSUED (one CAFO row on 2026-12-23): the status is the layer's
own column, never computed from a date. Not declared a list of current permits alone (lists_only_current): the layer
holds pending permits.

Record (operations/schema.py)
  source_key  PLACE_ID, the department's place id (KEY: a whole number of 1 to 7 digits; the layer types it as a
              double, and a value with a fraction fails the read). One record a place; its rows are its permits. Rows
              of one place are one operation only when they agree on every place column (PLACE_COLUMNS); else the
              place is not published (counted, named in the log by id).
  name        NAME, the layer's one name column, the place's name (the dataset is of permitted locations).
  address     ADDRESS as written, address_basis "location": the dataset is of permitted locations, and the address
              is a column of the place with its id, name and point; the layer carries no owner, mailing or contact
              column. town CITY, county COUNTY, as written. The ZIP code has no field in the record and is not kept.
  point       LATITUDE and LONGITUDE as given in the attributes; point_basis not_stated (the layer does not say what
              the point marks).
  type        PLACE_TYPE as written: the layer's one word for the place's type. No class (class_as_listed null):
              the layer has no class column (PLACE_CODE is a short form of the same type), and a class repeating the
              type would print the same words twice.
  permits     one entry a row, sorted by issue date then LTF_ID: LTF_CATEGORY (the licence's own category, such as
              "Composting Registration") as kind_as_written, ENV_PROGRAM as type_as_written, PERMIT_STATUS as
              status_as_written, and dates_as_written {"Issue date", "Expiration date"}: the layer's ISSUE_DT and
              EXPIRE_DT, epoch milliseconds, written YYYY-MM-DD (UTC).
  animals     none: the layer gives no kind or number of animals. Family not stated: neither place type names an
              animal.
  record_url  none: the layer links to no page per place.
  link_ids    adeq_place_id (PLACE_ID) and adeq_ltf_ids (each permit's LTF_ID, as whole numbers in text).
  source_updated  the layer's data date (editingInfo).

Columns (COLUMNS) are asked for by name (out_fields), checked against each page's declared fields and on every row: a
missing column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a place are compared as the layer gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not kept, and why
  ZIP_CODE (the record has no field for it), MYDEQ (a Y/N code the layer does not define), PLACE_CODE (a short form of
  PLACE_TYPE), LTF_PROGRAM (the licensing time frame program, a heading over LTF_CATEGORY), APP_STATUS (the
  application's outcome, such as Granted), STAT_CODE (PERMIT_STATUS as one letter), GENERATED (the date the layer's
  rows were built; the layer's data date is kept), OBJECTID and the geometry. The layer carries no owner, contact,
  mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             arcgis_rows, blank_contact_groups, bounded_int, check_columns, edit_date, epoch_date,
                             oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "az-deq-afo"
STATE = "AZ"
VERSION = 1
LAYER = "https://services.arcgis.com/SzoH1oFM2apCSkx3/arcgis/rest/services/Permits/FeatureServer/0"
PLACE_TYPES = ("CAFO - COMMERCIAL ANIMAL FEEDING OPERATION", "DAIRY")
WHERE = "PLACE_TYPE IN (" + ",".join(f"'{t}'" for t in PLACE_TYPES) + ")"
KEY = re.compile(r"[1-9]\d{0,6}")            # 431 to 141230 on 2026-12-23
STATUS = {"ISSUED": "in_force", "PENDING": "not_in_force"}
COLUMNS = {"OBJECTID": ("int", False), "PLACE_ID": ("number", False), "LTF_ID": ("number", True),
           "NAME": ("text", True), "ADDRESS": ("text", True), "CITY": ("text", True), "COUNTY": ("text", True),
           "LATITUDE": ("number", True), "LONGITUDE": ("number", True), "PLACE_TYPE": ("text", False),
           "ENV_PROGRAM": ("text", True), "LTF_CATEGORY": ("text", True), "ISSUE_DT": ("date", True),
           "EXPIRE_DT": ("date", True), "PERMIT_STATUS": ("text", True)}
OUT_FIELDS = tuple(COLUMNS)
PLACE_COLUMNS = ("NAME", "ADDRESS", "CITY", "COUNTY", "LATITUDE", "LONGITUDE", "PLACE_TYPE")
TEXT = ("NAME", "ADDRESS", "CITY", "COUNTY", "PLACE_TYPE", "ENV_PROGRAM", "LTF_CATEGORY", "PERMIT_STATUS")
DATES = (("ISSUE_DT", "Issue date"), ("EXPIRE_DT", "Expiration date"))


def whole(v) -> str | None:
    """A whole number the layer types as a double, as text ("9535"); a value with a fraction fails the read."""
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or v < 0:
        raise ReadError("columns", "an id column holds a value that is not a whole number")
    return str(int(v))


def status_of(word):
    if word is None:
        return None
    if word not in STATUS:
        raise UnknownWord("status (PERMIT_STATUS)")
    return STATUS[word]


def permit(a: dict) -> dict:
    dates = {label: d for k, label in DATES if (d := epoch_date(a[k]))}
    p = {"kind_as_written": as_written(a["LTF_CATEGORY"]), "type_as_written": as_written(a["ENV_PROGRAM"]),
         "status_as_written": as_written(a["PERMIT_STATUS"]), "dates_as_written": dates}
    return {k: v for k, v in p.items() if v}


def place_status(rows: list[dict]) -> tuple[str | None, str]:
    """(status_as_written, norm.status): ISSUED and in force when any permit is ISSUED; PENDING and not in force when
    every one is PENDING; not stated when no row gives a status."""
    words = {as_written(a["PERMIT_STATUS"]) for a in rows} - {None}
    if "ISSUED" in words:
        return "ISSUED", "in_force"
    if words == {"PENDING"}:
        return "PENDING", "not_in_force"
    return None, "not_stated"


def record(key: str, rows: list[dict], read_at: str) -> dict:
    a = rows[0]
    rows = sorted(rows, key=lambda x: (x["ISSUE_DT"] is None, x["ISSUE_DT"] or 0, x["LTF_ID"] or 0))
    word, status = place_status(rows)
    lat, lon = a["LATITUDE"], a["LONGITUDE"]
    has_point = lat is not None and lon is not None
    address = as_written(a["ADDRESS"])
    ltf = [i for x in rows if (i := whole(x["LTF_ID"]))]
    links = {"adeq_place_id": key, **({"adeq_ltf_ids": ltf} if ltf else {})}
    kind = as_written(a["PLACE_TYPE"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["NAME"], address_as_written=address, address_basis="location" if address else None,
        town_as_written=a["CITY"], county_as_written=a["COUNTY"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        type_as_written=kind, permits=[permit(x) for x in rows], status_as_written=word,
        link_ids=links, read_at=read_at,
        norm={"family": "not_stated", "status": status, "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld place ids); independent of row order."""
    check_columns(rows, COLUMNS)
    groups, dropped = {}, {}
    for a in rows:
        status_of(as_written(a["PERMIT_STATUS"]))      # every row's word first: a row set aside below included
        if as_written(a["PLACE_TYPE"]) not in PLACE_TYPES:
            raise ReadError("malformed", "a row is of a place type the read did not ask for")
        key = whole(a["PLACE_ID"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted((k for k, rs in groups.items()
                       if len({tuple(as_written(x[c]) for c in PLACE_COLUMNS) for x in rs}) > 1), key=int)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs, read_at) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one place that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "permits (rows) of places published": sum(len(rs) for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount"),
            "source_updated": edit_date(info)}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, OUT_FIELDS)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows),
                      source_updated=probed.get("source_updated"), dropped=dropped, notes=notes, withheld=withheld)
