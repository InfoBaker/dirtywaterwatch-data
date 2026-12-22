"""Iowa DNR's animal feeding operations (the AFO database's map layer) -> data/build/operations/ia-dnr-afo.json.

Source (registry ia-dnr-afo; public, no sign-in, no token)
  LAYER, layer 3 "Facilities" of the service DNR describes as "Support data for the Animal Feeding Operation site
  selection". The layer's description (LAYER?f=json, read 2026-12-22) gives each field's name and type and no
  definitions, maxRecordCount 2,000, no editingInfo (a MapServer: no data date, so no change probe; read weekly). Its
  object-id field is uniqueID (type esriFieldTypeOID); the OBJECTID column repeats (14,248 distinct in 14,317 rows on
  2026-12-22), so pages are ordered by uniqueID. Each row's Hyperlink opens DNR's own facility page
  (programs.iowadnr.gov/afoemmp/Facility/FacilitySummaryByID?facilityID=<progid>), whose fields are the same
  (facility id, name, location address, city, county, status, operation type, animal units, head counts).

A run: the layer's count, then pages of 2,000 (9 requests; 2026-12-22: 14,317 rows, about 15.7 MB).

Record (operations/schema.py)
  source_key  progid, the facility id DNR's facility page is keyed by. Fourteen ids appeared twice on 2026-12-22, each
              with two state facility ids (stfacid). Every row of a repeated id is checked; the rows are one operation
              only when they agree on every field the record uses (name, address, town, county, point and its words,
              status, animals, animal units, type, permit flags, facility page), every stfacid then in link_ids.
              Rows of one id that differ in any of those are not published: counted, and named in the log by id.
  name facName; address LocAddress (address_basis location: the field is the location's address); town CityName;
              county countyName; type OperatType; status opStatus (the list's own status of the facility).
              A LocAddress that is a post office box ("P.O. Box 12", "RR 2 Box 12": a few rows on 2026-12-22) is
              not a location: it is left out, with its address_basis, where every list's records are checked
              (operations.schema.po_box); the town and county stay.
  animals     the head-count columns above zero, each {label "Head", kind, count}: the count as the column gives it;
              the label "Head" is DNR's own word for the number (the "Head" column of the Animal Data Summary and
              "Number of Head" in the animal form, on DNR's facility page, the layer's Hyperlink, read 2026-12-22);
              the kind is the column's animal in DNR's words, by the fixed table KIND below. The layer itself
              gives no definitions: its field aliases repeat the column names (LAYER?f=json, read 2026-12-22), and
              its service description says only "Support data for the Animal Feeding Operation site selection".
              The kinds are DNR's "Species Type" words on the same facility page (Swine, Beef Cattle, Dairy Cattle,
              Chickens, Turkeys, Horses, "Sheep, Lamb, Goats"), in sentence case; the column Other has no species
              word of DNR's and reads "Other animals". Column -> kind:
                Swine       Swine
                CattleDair  Dairy cattle
                CattleBeef  Beef cattle
                Chickens    Chickens
                Turkeys     Turkeys
                SheepLGoat  Sheep, lamb, goats
                Horses      Horses
                Other       Other animals
              Animal units AnimalUnit.
  permits     one entry for each permit flag of Y, its kind the permit in DNR's words by the fixed table PERMIT:
                ConsPermit   Construction permit
                NPDESPermit  NPDES permit
              (DNR's facility page, the layer's Hyperlink, read 2026-12-22: "Construction Permit Fee Received" in its
              Fee Summary, and its "NPDES Summary" of the facility's permits; in sentence case, as the animals). A flag
              of N or a blank makes no entry: the list says the operation holds no such permit. Any other value, on any
              row the reader takes (before rows of one id are folded or set aside), fails the read (UnknownWord). On 2026-12-22 every row held Y or N: ConsPermit Y 5,099, N 9,218; NPDESPermit Y
              211, N 14,106.
  point       Latitude and Longitude as given in the attributes. point_basis from DNR's own words by two fixed
              tables: the collection method colMthTxt first (METHOD: the address-matching methods are address_match,
              the public land survey methods section), then the reference point refPntTxt (REF_POINT: "CENTER OF
              FACILITY" site, "PLANT ENTRANCE (GENERAL)" entrance). Any other non-blank reference word is not_stated
              whatever the method says, the word kept in point_words and counted in the log; no word and a method
              outside the table is not_stated too.
  norm        status Active in force, Inactive not in force (any other word fails the read); family from the head
              counts (FAMILY_OF); class none (the layer names no federal class).
  link_ids    ia_st_fac_id: stfacid (the state facility id Iowa's spill pages carry as StFacID).

Rows left out (counted by reason in the index)
  - OperatType whose every part is a livestock truck wash or a digester (no confinement or feedlot part): not an
    operation. A part the reader does not know fails the read.
  - PUBLICVIEW other than 1: the layer documents no values; 1 is on 14,310 of 14,317 rows and 0 on the 7 others
    (2026-12-22). A row is public only when the flag is exactly 1 (number or text); any other value or a blank
    leaves it out ("not for public view"); a layer without the column fails the read.

The key: progid must match KEY (five or six digits, as every progid read on 2026-12-22); a row whose key does not
is not published, counted as "key outside its pattern", and its key is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing column, or one of another type, fails the
read.

Fields not kept, and why
  FO (DNR field office), LEGENDTYPE, MAPLABELNA (the map's label copy of the name), LOCID, State (three Iowa rows say
  MN), locZip, locSupplem, BasinInspection, the PLSS columns (TownshipNa, Tier, Range, rangeDir, Sectn), X_Coord and
  Y_Coord (a projection of the same point), Accuracy, VerifyTxt, ColDate, Congress, StHouse, StSenate, HUC, MMP,
  PindexMMP, NMP, uniqueID and OBJECTID: map and office fields, not the operation's own. collectBy (the DNR staff
  member who placed the point) and locComment (staff notes on the point): staff contact and notes, never kept.
"""
from __future__ import annotations

import re

from operations.base import ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_rows, check_columns
from operations.schema import as_written, family_of, operation

SOURCE_ID = "ia-dnr-afo"
STATE = "IA"
VERSION = 4
LAYER = "https://programs.iowadnr.gov/geospatial/rest/services/Agriculture/AnimalFeedingOperations/MapServer/3"
WHERE = "1=1"
ORDER = "uniqueID"
PAGE = 2000

STATUS = {"Active": "in_force", "Inactive": "not_in_force"}
HEADS = ("Swine", "CattleDair", "CattleBeef", "Chickens", "Turkeys", "SheepLGoat", "Horses", "Other")
# each head-count column's animal in DNR's words (module docstring); "Head" is DNR's word for the number
HEAD_LABEL = "Head"
KIND = {"Swine": "Swine", "CattleDair": "Dairy cattle", "CattleBeef": "Beef cattle", "Chickens": "Chickens",
        "Turkeys": "Turkeys", "SheepLGoat": "Sheep, lamb, goats", "Horses": "Horses", "Other": "Other animals"}
FAMILY_OF = {"Swine": "swine", "CattleDair": "cattle", "CattleBeef": "cattle", "Chickens": "poultry",
             "Turkeys": "poultry", "SheepLGoat": "other", "Horses": "other", "Other": "other"}
# each permit flag's permit in DNR's words (module docstring); a flag of Y makes the entry, N or a blank none
PERMIT = {"ConsPermit": "Construction permit", "NPDESPermit": "NPDES permit"}
PERMIT_FLAG = {"Y": True, "N": False}
OPERATION_PARTS = {"Confinement", "Open Feedlot"}
OTHER_PARTS = {"Livestock Truck Wash": "truck wash", "Digester": "digester"}
REF_POINT = {"CENTER OF FACILITY": "site", "PLANT ENTRANCE (GENERAL)": "entrance"}
METHOD = {"ADDRESS MATCHING-STREET CENTERLINE": "address_match", "ADDRESS MATCHING-DIGITIZED": "address_match",
          "ADDRESS MATCHING-HOUSE NUMBER": "address_match", "ADDRESS MATCHING-NEAREST INTERSECTION": "address_match",
          "ADDRESS MATCHING-PRIMARY NAME": "address_match", "PUBLIC LAND SURVEY": "section",
          "PUBLIC LAND SURVEY-SECTION": "section", "PUBLIC LAND SURVEY-QUARTER SECTION": "section",
          "PUBLIC LAND SURVEY - SIXTEENTH SECTION": "section"}
PUBLIC = (1, "1")
KEY = re.compile(r"[1-9]\d{4,5}")       # progid: five digits on every row read 2026-12-22 (56216 to 72003)
COLUMNS = {"progid": ("text", False), "stfacid": ("int", True), ORDER: ("int", False), "PUBLICVIEW": ("text_or_int", True),
           "facName": ("text", True), "LocAddress": ("text", True), "CityName": ("text", True),
           "countyName": ("text", True), "opStatus": ("text", False), "OperatType": ("text", True),
           "AnimalUnit": ("number", True), "Latitude": ("number", True), "Longitude": ("number", True),
           "refPntTxt": ("text", True), "colMthTxt": ("text", True), "Hyperlink": ("text", True),
           "ConsPermit": ("text", True), "NPDESPermit": ("text", True),
           **{h: ("int", True) for h in HEADS}}
# the fields the record uses: rows of one progid are one operation only when these agree
SAME = tuple(k for k in COLUMNS if k not in ("stfacid", ORDER, "PUBLICVIEW"))


def point_basis(method: str | None, ref: str | None) -> str:
    if ref and ref not in REF_POINT:          # a reference word outside the table: not stated, whatever the method
        return "not_stated"
    if method in METHOD:
        return METHOD[method]
    return REF_POINT.get(ref, "not_stated")


def drop_reason(kind: str | None) -> str | None:
    """Why a row is not an operation (its OperatType), or None."""
    if kind is None:
        return None
    parts = [p.strip() for p in kind.split("/")]
    unknown = [p for p in parts if p not in OPERATION_PARTS and p not in OTHER_PARTS]
    if unknown:
        raise UnknownWord("type (OperatType part)")
    if any(p in OPERATION_PARTS for p in parts):
        return None
    return " and ".join(sorted({OTHER_PARTS[p] for p in parts}))


def permits(a: dict) -> list[dict]:
    """A permit entry for each flag of Y (PERMIT); N or a blank none; any other value fails the read."""
    out = []
    for col, kind in PERMIT.items():
        flag = as_written(a.get(col))
        if flag is None:
            continue
        if flag not in PERMIT_FLAG:
            raise UnknownWord(f"permit flag ({col})")
        if PERMIT_FLAG[flag]:
            out.append({"number": None, "kind_as_written": kind})
    return out


def record(a: dict, stfacids: list[str], read_at: str) -> dict:
    status = as_written(a.get("opStatus"))
    heads = [h for h in HEADS if a[h] is not None and a[h] > 0]
    animals = [{"label": HEAD_LABEL, "kind": KIND[h], "count": a[h]} for h in heads]
    lat, lon = a["Latitude"], a["Longitude"]
    has_point = lat is not None and lon is not None
    ref, method = as_written(a["refPntTxt"]), as_written(a["colMthTxt"])
    return operation(
        SOURCE_ID, a["progid"], STATE,
        name_as_written=a["facName"], address_as_written=a["LocAddress"],
        address_basis="location" if as_written(a["LocAddress"]) else None,
        town_as_written=a["CityName"], county_as_written=a["countyName"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis=point_basis(method, ref) if has_point else "none",
        point_words=ref, point_method_as_written=method,
        animals_as_written=animals, animal_units_as_written=a["AnimalUnit"],
        type_as_written=a["OperatType"],
        permits=permits(a),
        status_as_written=status, record_url=a["Hyperlink"],
        link_ids={"ia_st_fac_id": stfacids[0] if len(stfacids) == 1 else stfacids} if stfacids else {},
        read_at=read_at,
        norm={"family": family_of(FAMILY_OF[h] for h in heads), "status": STATUS[status],
              "class_as_listed": None})


def _same(a: dict) -> tuple:
    return tuple(as_written(a[k]) for k in SAME)


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list[str]]:
    """(records, dropped by reason, notes, withheld keys) from the layer's rows; independent of row order."""
    check_columns(rows, COLUMNS)
    dropped, groups = {}, {}
    for a in rows:
        if not KEY.fullmatch(a["progid"] or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        if as_written(a["opStatus"]) not in STATUS:          # every row's status, a repeated id's rows included
            raise UnknownWord("status (opStatus)")
        permits(a)                                          # every row's permit flags, before any row is set aside
        if a["PUBLICVIEW"] not in PUBLIC:
            dropped["not for public view"] = dropped.get("not for public view", 0) + 1
            continue
        why = drop_reason(as_written(a["OperatType"]))
        if why:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        groups.setdefault(a["progid"], []).append(a)
    out, folded, withheld = [], 0, []
    for key, rs in groups.items():
        if len({_same(x) for x in rs}) > 1:
            withheld.append(key)
            continue
        folded += len(rs) - 1
        ids = sorted({str(x["stfacid"]) for x in rs if x["stfacid"] is not None}, key=lambda s: (len(s), s))
        out.append(record(rs[0], ids, read_at))
    if withheld:
        dropped["rows of one facility id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {"rows folded into another row's operation": folded,
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "reference words outside the table": sum(1 for r in out if r["point_words"]
                                                      and r["point_words"] not in REF_POINT)}
    return out, dropped, {k: v for k, v in notes.items() if v}, sorted(withheld)


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, ORDER, PAGE, count, COLUMNS)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
