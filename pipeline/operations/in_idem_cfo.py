"""Indiana IDEM's confined feeding operations (the CFO program's map layer) -> data/build/operations/in-idem-cfo.json.

Source (registry in-idem-cfo; public, no sign-in, no token)
  LAYER, "Confined Feeding Operations" on Indiana's GIS data server. The layer's description (LAYER?f=json, read
  2026-12-22) says it "Shows swine, chicken, turkey, beef or dairy agribusiness locations that have large enough
  numbers of animals that IDEM regulates for environmental concerns, as defined by IC 13-18-10 of the Indiana Code";
  its portal item (gisdata.in.gov/portal/sharing/rest/content/items/3ee9d7dc77374fddaf8a01adc3c56d0a, read
  2026-12-22) says it "Contains locations of all regulated animal confined feeding operations (CFO) in Indiana" with
  "farm size (CFO versus CAFO), site name, identification numbers (IDEM), address information, NPDES information, and
  number and types of animals handled", and that the CAFO designation "is strictly a size designation in Indiana".
  The field aliases repeat the column names in capitals and define nothing. maxRecordCount 1,000; object-id field
  objectid; editingInfo.lastEditDate is the change probe (2026-04-19 on 2026-12-22).

A run: the layer's description (the probe), then, when it changed, the count and two pages (4 requests; about 2.3 MB
on 2026-12-22: 1,755 rows).

Status: the layer has no status column, so the registry file says gives_no_status: true; every record's
status_as_written is null and norm.status not_stated, and the export draws each operation with a point while its
source line says the list gives no status. The portal item describes the data set as the operations IDEM regulates,
but IDEM's separate list of issued CFO and CAFO permits records approvals voided that the layer still lists (read
2026-12-22; the registry file gives the addresses), so the layer is not read as a list of current permits.
affidavit_status is the state of the construction-completion affidavit, not of the operation, and is not kept.

Record (operations/schema.py)
  source_key  master_ai_id, IDEM's agency interest id for the site (an integer; KEY). Four ids appeared twice on
              2026-12-22. Rows of one id are one operation only when they agree on every field the record uses
              (SAME), the name compared with each run of blanks folded to one and outer blanks dropped (one id's two
              rows differed by a doubled space only on 2026-12-22); rows of one id that differ in any of those are
              not published: counted, and named in the log by id. Of rows that agree, the one published is the
              first by its values (_first), so the record never depends on the order the layer returns rows in.
  name alternate_ai_name; address physical_address_line_1 with address_basis location (the column is the
              physical address, the layer's only address); town physical_address_municipallity; county
              parish_or_county_desc. physical_address_line_2 (a second road at a crossing, on 4 rows) is not kept:
              the record holds one address line as written.
  size        farm_size_desc as written ("CFO" or "CAFO": IDEM's size designation).
  animals     the head-count columns above zero, each {label "Number of animals handled", kind, count}: the label
              is IDEM's own phrase for the numbers (the portal item: "number and types of animals handled"); the
              kind is the column's animal in plain words by the fixed table KIND (the aliases repeat the column
              names); the count as the layer gives it. Column -> kind:
                nursery_pigs   Nursery pigs           dairy_calves   Dairy calves        poults   Poults
                finishers      Finishers              veal_calves    Veal calves         turkeys  Turkeys
                sows           Sows                   diary_heifers  Dairy heifers       ducks    Ducks
                boars          Boars                  layers         Layers              sheep    Sheep
                beef_cattle    Beef cattle            pullets        Pullets             horses   Horses
                beef_calves    Beef calves            broilers       Broilers
                dairy_cattle   Dairy cattle
              (the column diary_heifers is the layer's own spelling.)
  ids         IDEM's number for the farm, alternate_ai_id as written, under IDEM's own heading for it, "Farm ID #"
              (FARM_ID: the first column of IDEM's spreadsheet of issued CFO and CAFO projects, linked from its
              pending and issued permits page; the layer's alias repeats the column name): ids_as_written, never a
              permit entry, since the number is the farm's and no permit's. IDEM files the operation's documents,
              projects and general NPDES permit under this number (ING80 and the number in four digits on 417 of 420
              general permits, 2026-12-23). A row with no farm id has no ids entry.
  permits     first approval_number as written, the number of the operation's approval, with IDEM's own name for
              that permit as its kind, "CFO Approval" (APPROVAL: the "Project Type" of IDEM's spreadsheet of issued
              projects names the approvals so, beside "CFO Approval Amendment", "CFO Approval Transfer" and the
              rest; the layer's alias is APPROVAL_NUMBER); it equals the farm id on 2 of 1,755 rows (2026-12-23), and
              the two stay two entries. A row with no approval number has no entry for it. Then the federal permit:
              npdes_permit_nbr with npdes_type as written and "NPDES issued date"; an NPDES type without a number is
              kept as its type.
  dates       "Approval date" (approval_date) and "Effective date" (effective_date), UTC dates of the layer's epoch
              milliseconds, under the column names in words.
  point       y_coord_standard_value (latitude) and x_coord_standard_value (longitude) as given in the attributes
              (the geometry is the same point projected); point_basis not_stated: the layer gives "locations" and
              does not say what the point marks.
  norm        status not_stated (no status column); family from the head counts (FAMILY_OF); class none (the
              layer's size word is size_as_written).
  link_ids    npdes_permit: npdes_permit_nbr where it has the federal form (NPDES).
  record_url  IDEM's Virtual File Cabinet (ecm.idem.in.gov: public, no sign-in) searched for the site's documents of
              the confined feeding program: RECORD_URL with the key, the cabinet's own search address for its
              fields xAIID (the cabinet's "AI ID (Agency Interest)", the layer's master_ai_id) and xProgram
              ("Confined Feeding"), newest document first. The cabinet serves its results as an HTML page that names
              each document by its content id, date, program and type. Three were opened 2026-12-23 (one request
              each), each answering with that site's documents: 149, 26 and 25 of them, every one filed under that
              AI ID and the site's farm ID number. The address is made only from a key that passes KEY.

The key: master_ai_id must be a whole number of 3 to 7 digits (KEY: 2,290 to 128,519 on 2026-12-22); a row whose key
does not match is not published, counted as "key outside its pattern", and its key is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  physical_address_zip, physical_address_line_2 (above); parish_or_county_code (the county's number);
  section_desc, township_code, range_code (the public land survey of the point); sub_program_code (the program
  code; the size is farm_size_desc); the application, manure management plan,
  notice and affidavit dates and statuses and transition_to_cfo (office fields of the approval's history);
  objectid and globalid. The layer carries no owner, contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import json
import re

from operations.base import (CONTACT_NOTE, ReadResult, arcgis_count, arcgis_layer, arcgis_rows, blank_contact_groups,
                             bounded_int, check_columns, edit_date, epoch_date, oid_field)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "in-idem-cfo"
STATE = "IN"
VERSION = 5          # 2: a cell that reads as a contact is blanked after the rows are compared
                     # 3: names that differ only in runs of blanks are one operation
                     # 4: the farm id first among the permits; the approval number under its column's name; a
                     #    record link to the site's documents in IDEM's file cabinet
                     # 5: the farm id under IDEM's heading as an id of the farm (ids_as_written), never a permit; the
                     #    approval number's permit kind in IDEM's words, "CFO Approval"
LAYER = "https://gisdata.in.gov/server/rest/services/Hosted/Confined_Feeding_Operations/FeatureServer/2080"
WHERE = "1=1"

ANIMAL_LABEL = "Number of animals handled"
FARM_ID = "Farm ID #"                # IDEM's heading for alternate_ai_id (its spreadsheet of issued projects)
APPROVAL = "CFO Approval"            # IDEM's name for the permit approval_number numbers (the spreadsheet's types)
KIND = {"nursery_pigs": "Nursery pigs", "finishers": "Finishers", "sows": "Sows", "boars": "Boars",
        "beef_cattle": "Beef cattle", "beef_calves": "Beef calves", "dairy_cattle": "Dairy cattle",
        "dairy_calves": "Dairy calves", "veal_calves": "Veal calves", "diary_heifers": "Dairy heifers",
        "layers": "Layers", "pullets": "Pullets", "broilers": "Broilers", "poults": "Poults", "turkeys": "Turkeys",
        "ducks": "Ducks", "sheep": "Sheep", "horses": "Horses"}
HEADS = tuple(KIND)
FAMILY_OF = {"nursery_pigs": "swine", "finishers": "swine", "sows": "swine", "boars": "swine",
             "beef_cattle": "cattle", "beef_calves": "cattle", "dairy_cattle": "cattle", "dairy_calves": "cattle",
             "veal_calves": "cattle", "diary_heifers": "cattle", "layers": "poultry", "pullets": "poultry",
             "broilers": "poultry", "poults": "poultry", "turkeys": "poultry", "ducks": "poultry",
             "sheep": "other", "horses": "other"}
DATES = (("approval_date", "Approval date"), ("effective_date", "Effective date"))
KEY = re.compile(r"[1-9]\d{2,6}")
NPDES = re.compile(r"IN[A-Z0-9]\d{6}")       # INA00xxxx, ING80xxxx (every number read 2026-12-22)
# the Virtual File Cabinet's search for one site's documents of the confined feeding program, newest first
RECORD_URL = ("https://ecm.idem.in.gov/cs/idcplg?IdcService=GET_SEARCH_RESULTS"
              "&QueryText=xAIID+%3Cmatches%3E+%60{key}%60+%3CAND%3E+xProgram+%3Cmatches%3E+%60Confined+Feeding%60"
              "&SortField=xDocumentDate&SortOrder=Desc&ResultCount=50")
COLUMNS = {"master_ai_id": ("int", False), "alternate_ai_name": ("text", True),
           "physical_address_line_1": ("text", True), "physical_address_municipallity": ("text", True),
           "parish_or_county_desc": ("text", True), "y_coord_standard_value": ("number", True),
           "x_coord_standard_value": ("number", True), "farm_size_desc": ("text", True),
           "alternate_ai_id": ("text", True), "approval_number": ("text", True), "approval_date": ("date", True),
           "effective_date": ("date", True), "npdes_permit_nbr": ("text", True), "npdes_type": ("text", True),
           "npdes_issued_date": ("date", True),
           **{h: ("number", True) for h in HEADS}}
# the fields the record uses: rows of one id are one operation only when these agree, compared as the layer gives
# them; then a text cell that reads as a telephone number or an e-mail address is blanked and counted
SAME = tuple(COLUMNS)
TEXT = tuple(c for c, (kind, _n) in COLUMNS.items() if kind == "text")


def record_url(key: str) -> str | None:
    """The file cabinet's search for the site's documents (RECORD_URL), only for a key of its pattern (KEY)."""
    return RECORD_URL.format(key=key) if isinstance(key, str) and KEY.fullmatch(key) else None


def record(a: dict, read_at: str, source_updated: str | None) -> dict:
    heads = [h for h in HEADS if a[h] is not None and a[h] > 0]
    lat, lon = a["y_coord_standard_value"], a["x_coord_standard_value"]
    has_point = lat is not None and lon is not None
    npdes, npdes_type = as_written(a["npdes_permit_nbr"]), as_written(a["npdes_type"])
    farm_id = as_written(a["alternate_ai_id"])
    approval = as_written(a["approval_number"])
    permits = [{"number": approval, "kind_as_written": APPROVAL}] if approval else []
    if npdes or npdes_type:
        issued = epoch_date(a["npdes_issued_date"])
        permits.append({k: v for k, v in {"number": npdes, "kind_as_written": npdes_type,
                                          "dates_as_written": {"NPDES issued date": issued} if issued else None}.items()
                        if v})
    address = as_written(a["physical_address_line_1"])
    return operation(
        SOURCE_ID, str(a["master_ai_id"]), STATE,
        name_as_written=a["alternate_ai_name"], address_as_written=address,
        address_basis="location" if address else None,
        town_as_written=a["physical_address_municipallity"], county_as_written=a["parish_or_county_desc"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        animals_as_written=[{"label": ANIMAL_LABEL, "kind": KIND[h], "count": a[h]} for h in heads],
        size_as_written=a["farm_size_desc"], permits=permits,
        ids_as_written=[{"label": FARM_ID, "number": farm_id}] if farm_id else None,
        dates_as_written={label: d for k, label in DATES if (d := epoch_date(a[k]))},
        link_ids={"npdes_permit": npdes} if npdes and NPDES.fullmatch(npdes) else {},
        record_url=record_url(str(a["master_ai_id"])), source_updated=source_updated, read_at=read_at,
        norm={"family": family_of(FAMILY_OF[h] for h in heads), "status": "not_stated", "class_as_listed": None})


BLANKS = re.compile(r"\s+")
FOLDED = ("alternate_ai_name",)


def _folded(v):
    """A name for comparison: each run of blanks one space, outer blanks dropped; None when nothing is left."""
    v = as_written(v)
    return (BLANKS.sub(" ", v).strip() or None) if isinstance(v, str) else v


def _same(a: dict) -> tuple:
    return tuple(_folded(a[k]) if k in FOLDED else as_written(a[k]) for k in SAME)


def _first(rows: list[dict]) -> list[dict]:
    """The rows of one id in a fixed order by their values: the first is the one published."""
    return sorted(rows, key=lambda a: json.dumps([a[k] for k in SAME], ensure_ascii=False, default=str))



def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the layer's rows; independent of row order."""
    check_columns(rows, COLUMNS)
    dropped, groups = {}, {}
    for a in rows:
        key = a["master_ai_id"]
        if not KEY.fullmatch(str(key)):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(str(key), []).append(a)
    withheld = [key for key, rs in groups.items() if len({_same(x) for x in rs}) > 1]
    kept, blanked = blank_contact_groups({k: _first(rs) for k, rs in groups.items() if k not in withheld}, TEXT)
    folded = sum(len(rs) - 1 for rs in kept.values())
    out = [record(rs[0], read_at, source_updated) for rs in kept.values()]
    if withheld:
        dropped["rows of one site id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": folded,
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: v for k, v in notes.items() if v}, sorted(withheld, key=lambda k: (len(k), k))


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"source_updated": edit_date(info), "order": oid_field(info),
            "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS)
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped,
                      source_updated=probed.get("source_updated"), notes=notes, withheld=withheld)
