"""Michigan EGLE's concentrated animal feeding operations (the yearly CAFO layer) -> data/build/operations/
mi-egle-cafo.json.

Source (registry mi-egle-cafo; public, no sign-in, no token)
  LAYER, "ConcentratedAnimalFeedingOperations2024" in EGLE's ConcentratedAnimalFeedingOperations service. The layer's
  own description and metadata define no field (LAYER?f=json and LAYER/metadata, read 2026-12-22); EGLE's open-data
  item for it, "Michigan Concentrated Animal Feeding Operations (CAFOs) 2024" (ITEM, read 2026-12-22), says "This
  data includes regulated CAFOs in Michigan in 2024 only" and "New layers will be added to the open data portal on a
  yearly basis", and defines every field (quoted below). Earlier years are other layers of the service (1 for 2023,
  2 before 2023); a new year's layer is a code change. maxRecordCount 2,000; object-id field OBJECTID; no editingInfo
  (no data date, so no change probe; read weekly).

A run: the layer's description, the count, then pages of the layer's maxRecordCount (3 requests; about 250 KB on
2026-12-22: 272 rows).

Record (operations/schema.py), one per row
  source_key  PermitNumber ("The number associated with the site's permit"; KEY: MIG012345 and MI0012345 forms on
              every row read 2026-12-22; no number repeated). Rows of one number are one operation only when they
              agree on every field the record uses (SAME); else none is published (counted, named in the log by
              number).
  name        SiteName ("Permitted Site Designated Name"). The layer also names the permittee with the permittee's
              address: neither is read.
  address     SiteAddress ("Street address of the site"), address_basis location; town SiteCity ("City where the
              site is located"); county County ("County where the site is located"). A placeholder word
              (PLACEHOLDERS) is no place: left blank and counted. SiteZipCode is not kept.
  point       Latitude and Longitude ("Site Latitude", "Site Longitude") as given in the attributes; point_basis site.
              EGLE gives most points to two decimal places.
  type        SiteTypes as written ("Designation for the type of site being permitted").
  permits     one: number PermitNumber; kind PermitCategory as written ("The type of permit the site is given, either
              coverage under a general permit, an individual permit, or a no potential to discharge
              determination"); type COCPermitType as written ("Specific category for the permit under a certificate
              of coverage"); status PermitStatus.
  status      PermitStatus ("Whether the permit is in effect, extended, or expired"): In Effect and Extended in
              force, Expired not in force; any other word, on any row, fails the read.
  dates       IssueDateFirstPermit "First permit issued", IssueDateMostRecentPermit "Most recent permit issued",
              EffectiveDateMostRecentPermit "Most recent permit effective", ExpirationDateMostRecentPermit "Most
              recent permit expires": UTC dates of the layer's epoch milliseconds.
  animals     the head columns above zero, each {label, kind, count}: the label is EGLE's word for the number with
              the row's report year ("Maximum number at the site in 2024": EGLE's definitions read "Maximum number
              of ... at the site for the report year"); the kind is the column's animal in EGLE's words (KIND).
  family      from the head counts (FAMILY_OF); with none above zero, from AnimalType ("The majority type of animal
              at the farm or designated as 'Mixed' if no majority") by ANIMAL_TYPE; else not stated.
  norm        class none (the layer names no size class).
  link_ids    npdes_permit: PermitNumber.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000. The read
names its columns (out_fields), so the permittee's columns are never fetched, and a row that holds another column
fails the read.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  PermitteeName, PermitteeAddress, PermitteeCity, PermitteeState, PermitteeZipCode (the person or entity permitted
  and its address), SiteZipCode, EGLEDistrict (EGLE's district office), the waste and land application columns
  (WasteTotalDryTons, WasteTotalLiquidGal, WasteSolidTransportedTons, WasteLiquidTransportedGal,
  TotAcresAvailableLandApp, CAFOTotalAcresUsed), x and y (the point in another projection), OBJECTID. None is
  asked for.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, epoch_date, oid_field)
from operations.mo_dnr_afo import placeholder
from operations.schema import as_written, family_of, operation

SOURCE_ID = "mi-egle-cafo"
STATE = "MI"
VERSION = 1
LAYER = ("https://gisagoegle.state.mi.us/arcgis/rest/services/EGLE/ConcentratedAnimalFeedingOperations/"
         "FeatureServer/0")
ITEM = "https://www.arcgis.com/sharing/rest/content/items/d024a395bc994b3bb86ce77bd0684e4c"
WHERE = "1=1"
REPORT_YEAR = 2024          # the layer's year (its name and EGLE's item)
KEY = re.compile(r"MI(?:G\d{6}|\d{7})")
STATUS = {"In Effect": "in_force", "Extended": "in_force", "Expired": "not_in_force"}
KIND = {"MatureDairyCattle": "Mature dairy cattle",
        "CattleAllExceptMatureDairyCattl": "Cattle other than mature dairy cattle", "VealCalves": "Veal calves",
        "SwineOver55lbs": "Swine over 55 pounds",
        "SwineUnder55lbs": "Swine under 55 pounds", "ChickensAllExceptLayers": "Chickens other than egg layers",
        "ChickenLayers": "Egg layer chickens", "Turkeys": "Turkeys", "Horses": "Horses"}
HEADS = tuple(KIND)
FAMILY_OF = {"MatureDairyCattle": "cattle", "CattleAllExceptMatureDairyCattl": "cattle", "VealCalves": "cattle",
             "SwineOver55lbs": "swine", "SwineUnder55lbs": "swine", "ChickensAllExceptLayers": "poultry",
             "ChickenLayers": "poultry", "Turkeys": "poultry", "Horses": "other"}
ANIMAL_TYPE = {"Cattle": "cattle", "Swine": "swine", "Chicken": "poultry", "Turkeys": "poultry", "Horses": "other",
               "Mixed": "mixed"}
DATES = (("IssueDateFirstPermit", "First permit issued"), ("IssueDateMostRecentPermit", "Most recent permit issued"),
         ("EffectiveDateMostRecentPermit", "Most recent permit effective"),
         ("ExpirationDateMostRecentPermit", "Most recent permit expires"))
COLUMNS = {"SiteName": ("text", True), "SiteTypes": ("text", True), "PermitNumber": ("text", True),
           "PermitCategory": ("text", True), "COCPermitType": ("text", True), "PermitStatus": ("text", True),
           **{k: ("date", True) for k, _label in DATES}, "ReportYear": ("int", True), "AnimalType": ("text", True),
           **{h: ("int", True) for h in HEADS}, "SiteAddress": ("text", True), "SiteCity": ("text", True),
           "County": ("text", True), "Latitude": ("number", True), "Longitude": ("number", True)}
SAME = tuple(COLUMNS)
TEXT = ("SiteName", "SiteTypes", "PermitCategory", "COCPermitType", "AnimalType", "SiteAddress", "SiteCity", "County")
PLACES = ("SiteAddress", "SiteCity", "County")


def record(a: dict, read_at: str) -> dict:
    key = as_written(a["PermitNumber"])
    status = as_written(a["PermitStatus"])
    heads = [h for h in HEADS if a[h] is not None and a[h] > 0]
    lat, lon = a["Latitude"], a["Longitude"]
    has_point = lat is not None and lon is not None
    place = {c: None if placeholder(a[c]) else a[c] for c in PLACES}
    address = as_written(place["SiteAddress"])
    year = a["ReportYear"]
    label = f"Maximum number at the site in {year}" if year is not None else "Maximum number at the site"
    families = {FAMILY_OF[h] for h in heads} or {ANIMAL_TYPE.get(as_written(a["AnimalType"]))}
    permit = {"number": key, "kind_as_written": as_written(a["PermitCategory"]),
              "type_as_written": as_written(a["COCPermitType"]), "status_as_written": status}
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["SiteName"], address_as_written=address, address_basis="location" if address else None,
        town_as_written=place["SiteCity"], county_as_written=place["County"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="site" if has_point else "none",
        animals_as_written=[{"label": label, "kind": KIND[h], "count": a[h]} for h in heads],
        type_as_written=a["SiteTypes"], permits=[{k: v for k, v in permit.items() if v is not None}],
        status_as_written=status, dates_as_written={lb: d for k, lb in DATES if (d := epoch_date(a[k]))},
        link_ids={"npdes_permit": key}, read_at=read_at,
        norm={"family": family_of(families), "status": STATUS[status], "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["PermitStatus"]) not in STATUS:
            raise UnknownWord("status (PermitStatus)")
        if as_written(a["AnimalType"]) not in (*ANIMAL_TYPE, None):
            raise UnknownWord("animal type (AnimalType)")
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["PermitNumber"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    firsts = [rs[0] for rs in kept.values()]
    out = [record(a, read_at) for a in firsts]
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "placeholders left blank": sum(1 for a in firsts for c in PLACES if placeholder(a[c])),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "report years other than the layer's": sum(1 for a in firsts if a["ReportYear"] != REPORT_YEAR)}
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
