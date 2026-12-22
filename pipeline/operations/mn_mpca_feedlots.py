"""Minnesota's animal feedlots (MPCA "Feedlots in Minnesota") -> data/build/operations/mn-mpca-feedlots.json.

Source (registry mn-mpca-feedlots; public, no sign-in, no token)
  LAYER, layer 0 "Feedlots" of the Minnesota Pollution Control Agency's feature service env_feedlots on the state's
  geospatial host. Field meanings: the dataset's metadata "Feedlots in Minnesota" (METADATA, a PDF beside the
  dataset's download, read 2026-12-22): the data "are refreshed daily"; the points are "point representations of the
  locations of animal feedlot facilities in Minnesota". The layer's own description (LAYER?f=json, read 2026-12-22)
  gives each field's name and type and no definitions; maxRecordCount 2,000; no editingInfo (no data date, so no
  change probe; read weekly). Its object-id field is objectid. 38,384 rows on 2026-12-22.

A run: the layer's description, the count, then pages of the layer's maxRecordCount, asking only for the columns
the record uses (COLUMNS, out_fields): 22 requests on 2026-12-22, about 63 MB.

Never asked for, so never read: the layer also carries the owner's and a contact person's names, telephone numbers
and mailing addresses (owner, phone_owner, addr_m_owner, city_m_owner, state_m_owner, zip_m_owner, contact,
phone_contact, addr_m_contact, city_m_contact, state_m_contact, zip_m_contact). The read names its columns, and a row
that holds a column not asked for fails the read (operations.base.arcgis_rows), so none of them can reach a record.

Record (operations/schema.py), one per row
  source_key  item_id, "the unique ID that defines an item": the feedlot's agency interest id, a hyphen, and its
              subject item (AREA and a number). One agency interest can hold several feedlot sites (389 on
              2026-12-22); each site is its own record, with the agency interest id in link_ids (mn_ai_id). Every
              item_id read on 2026-12-22 appears once; rows that share one are one operation only when they agree on
              every column the record uses, else none is published (counted, and named in the log by item_id).
  name name ("the name of the feedlot"); address addr_p_feedlot ("the physical address of the feedlot":
              address_basis location); town city_p_feedlot; county county_name (the metadata: derived from the
              point). The physical address's state (Minnesota on all but 38 rows on 2026-12-22) is not kept.
  point       latitude and longitude as given in the attributes (WGS84 decimal degrees). point_basis from the
              agency's own words by two fixed tables: the method first (METHOD: address matching address_match, the
              public land survey methods section), then the reference point
              (REF_POINT: "General Location" and "Center of Feature Represented" site, "Primary Entrance" and
              "Driveway at Street" entrance). Any other reference word is not_stated whatever the method says, the
              word kept in point_words and counted in the log. A point whose method is "Zip Code Centroid" is a
              ZIP code's centre, not the feedlot's place: the record has no point (point_basis none), the method's
              words stay in point_method_as_written, and the log counts these.
  address     A placeholder ("Address Unknown", "TBD") is no address and no town (operations.schema.PLACEHOLDERS).
  animals     each head-count column above zero, as {label "Number of animals", kind, count}: the metadata defines
              each column as "<kind> - actual number of animals"; the kind is the definition's words before that
              (KIND), the count as the layer gives it. Animal units au_count ("number of total animals units").
  type        type_fdlt as written ("Registered feedlot with current registration"); norm.class_as_listed
              cafo_flag as written ("CAFO", or none).
  permits     the most recent registration (num_reg, "The MPCA registration number": kind type_reg where its words
              say registration, else kind "Registration" and type_reg as its type; its start and end dates) and the
              most recent permit (num_per, kind type_per, type per_class, its start and end dates), each where it has
              a number.
  dates       last_animal_date under the metadata's words "Date feedlot last had animals".
  status      status_fdlt: active in force, inactive not in force ("a feedlot may be active but no longer have
              animals"); any other word fails the read, on any row, a row whose key is set aside included.
  family      from the head counts above zero (FAMILY_OF): one family, mixed, or not stated.
  link_ids    mn_ai_id: ai_id ("Tempo database ID for the feedlot").
  record_url  none. MPCA's page for an agency interest (webapp.pca.state.mn.us/wimn/site/<ai_id>) answers a script
              shell only (the same page, "Loading...", for every id tried on 2026-12-22); the record is drawn by
              script, so no link is given.

The key: item_id must match KEY; a row whose key does not is not published, counted as "key outside its pattern",
and its key is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  The owner and contact columns above (never asked for). Also never asked for: title_reg and title_per (document
  titles), loc_desc (a free-text location description), program_list, the activity ids, the legislative districts,
  the watershed and drinking-water area columns, the public land survey columns, method_code, ref_code,
  verified_flag, collection_date, the structure and water flags, the well distances, waterbody_type_code, the
  animal-unit columns by kind and by group, animal_count (the sum of the head counts kept), primary_stock,
  category_fdlt, reg_required, reg_current, per_active, npdes_sds, co_num_reg, int_doc_id (0 on every row), si_cat,
  si_id (both inside item_id), state_p_feedlot and zip_p_feedlot.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, epoch_date, oid_field)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "mn-mpca-feedlots"
STATE = "MN"
VERSION = 3          # 3: a ZIP code centre is no point; a registration's entry says registration; a placeholder
                     # address or town is null; 2: a cell that reads as a contact is blanked after the rows are compared
LAYER = "https://enterprise.gisdata.mn.gov/aghost/rest/services/us_mn_state_pca/env_feedlots/FeatureServer/0"
METADATA = "https://operations.gis.data.mn.gov/api/publicdownload/download/299/metadata.pdf"
WHERE = "1=1"
KEY = re.compile(r"[1-9]\d{0,8}-AREA\d{1,12}")     # 12345-AREA67890 form: every item_id read 2026-12-22
STATUS = {"active": "in_force", "inactive": "not_in_force"}
ANIMALS_LABEL = "Number of animals"
# each head-count column's kind in the metadata's words ("<kind> - actual number of animals")
KIND = {
    "cattle_dl": "Dairy cattle less than 1000 pounds", "heifer_d": "Dairy cattle - heifers",
    "calf_d": "Dairy cattle - calves", "cattle_db": "Dairy cattle greater than 1000 pounds",
    "steer_b": "Beef cattle - slaughter/stock", "heifer_b": "Beef cattle - feeder/heifer",
    "cow_calf_b": "Beef cattle - cow/calf pairs", "calf_b": "Beef cattle - calves", "bull_mature": "Bulls",
    "veal_calf": "Veal calves", "swine_big": "Swine greater than 300 pounds", "swine_medium": "Swine 55-300 pounds",
    "swine_little": "Swine less than 55 pounds", "horse": "Horses", "sheep": "Sheep or lambs",
    "chx_lm": "Chickens - liquid manure", "chx_b_big": "Chickens - broilers greater than 5 pounds",
    "chx_b_little": "Chickens - broilers less than 5 pounds", "chx_l_big": "Chickens - layers greater than 5 pounds",
    "chx_l_little": "Chickens - layers less than 5 pounds", "turkey_big": "Turkeys greater than 5 pounds",
    "turkey_little": "Turkeys less than 5 pounds", "duck": "Ducks - dry manure", "duck_lm": "Ducks - liquid manure",
    "alpacas": "Alpacas", "bison": "Bison/buffalo", "bison_calf": "Bison calf", "camels": "Camels", "deer": "Deer",
    "donkey_mule": "Donkeys/mules", "elk": "Elk", "emus_ostriches": "Emus/ostriches", "peacocks": "Peacocks",
    "fowl": "Fowl", "foxes": "Foxes", "geese": "Geese", "goats": "Goats", "goats_small": "Small goats",
    "ponies": "Horses - mini horses/ponies", "llamas": "Llamas", "mink": "Mink", "rabbits": "Rabbits",
    "reindeer_caribou": "Reindeer/caribou", "unknown": "All other types of animals",
}
CATTLE = ("cattle_dl", "heifer_d", "calf_d", "cattle_db", "steer_b", "heifer_b", "cow_calf_b", "calf_b", "bull_mature",
          "veal_calf")
SWINE = ("swine_big", "swine_medium", "swine_little")
POULTRY = ("chx_lm", "chx_b_big", "chx_b_little", "chx_l_big", "chx_l_little", "turkey_big", "turkey_little", "duck",
           "duck_lm", "geese")
FAMILY_OF = {c: "cattle" if c in CATTLE else "swine" if c in SWINE else "poultry" if c in POULTRY else "other"
             for c in KIND}
REF_POINT = {"General Location": "site", "Center of Feature Represented": "site", "Primary Entrance": "entrance",
             "Driveway at Street": "entrance"}
METHOD = {"Address Matching House Number": "address_match", "Public Land Survey-Two Quarter": "section",
          "Public Land Survey-One Quarter": "section", "Public Land Survey - Section": "section",
          "Public Land Survey-Quartering": "section"}
# the method that makes the point a ZIP code's centre, not the feedlot's place: such a row is listed with no point
ZIP_CENTROID = "Zip Code Centroid"
REGISTRATION = "Registration"       # the metadata: num_reg is "The MPCA registration number"
REG_WORD = re.compile(r"\bregistrations?\b", re.I)
PERMIT_WORD = re.compile(r"\bpermits?\b", re.I)
REG_DATES = (("start_d_reg", "Start date"), ("end_d_reg", "End date"))
PER_DATES = (("start_d_per", "Start date"), ("end_d_per", "End date"))
COLUMNS = {"item_id": ("text", True), "ai_id": ("int", True), "name": ("text", True), "status_fdlt": ("text", True),
           "addr_p_feedlot": ("text", True), "city_p_feedlot": ("text", True), "county_name": ("text", True),
           "latitude": ("number", True), "longitude": ("number", True), "method_desc": ("text", True),
           "ref_desc": ("text", True), "au_count": ("number", True), "type_fdlt": ("text", True),
           "cafo_flag": ("text", True), "num_reg": ("text", True), "type_reg": ("text", True),
           "start_d_reg": ("date", True), "end_d_reg": ("date", True), "num_per": ("text", True),
           "type_per": ("text", True), "per_class": ("text", True), "start_d_per": ("date", True),
           "end_d_per": ("date", True), "last_animal_date": ("date", True),
           **{c: ("number", True) for c in KIND}}
# the columns the owner and contact person are read from; never asked for (module docstring); the tests prove it
TEXT = tuple(c for c, (kind, _n) in COLUMNS.items() if kind == "text")
NEVER_ASKED = ("owner", "phone_owner", "addr_m_owner", "city_m_owner", "state_m_owner", "zip_m_owner", "contact",
               "phone_contact", "addr_m_contact", "city_m_contact", "state_m_contact", "zip_m_contact", "loc_desc",
               "title_reg", "title_per")


def point_basis(method: str | None, ref: str | None) -> str:
    if ref and ref not in REF_POINT:          # a reference word outside the table: not stated, whatever the method
        return "not_stated"
    if method in METHOD:
        return METHOD[method]
    return REF_POINT.get(ref, "not_stated")


def registration_kind(word) -> tuple[str | None, str | None]:
    """(kind, type) of the registration's entry: type_reg as the kind where it says registration (and not permit);
    else the kind is "Registration" (the column holds the MPCA registration number) and type_reg, the activity type
    of the registration document, as written is the type."""
    word = as_written(word)
    if word and REG_WORD.search(word) and not PERMIT_WORD.search(word):
        return word, None
    return REGISTRATION, word


def _entry(number, kind, kind_of, dates, a) -> dict | None:
    if not as_written(number):
        return None
    p = {"number": as_written(number), "kind_as_written": as_written(kind), "type_as_written": as_written(kind_of),
         "dates_as_written": {label: d for k, label in dates if (d := epoch_date(a[k]))}}
    return {k: x for k, x in p.items() if x not in (None, {})}


def record(a: dict, read_at: str) -> dict:
    status = as_written(a["status_fdlt"])
    heads = [c for c in KIND if a[c] is not None and a[c] > 0]
    lat, lon = a["latitude"], a["longitude"]
    ref, method = as_written(a["ref_desc"]), as_written(a["method_desc"])
    has_point = lat is not None and lon is not None and method != ZIP_CENTROID
    permits = [p for p in (_entry(a["num_reg"], *registration_kind(a["type_reg"]), REG_DATES, a),
                           _entry(a["num_per"], a["type_per"], a["per_class"], PER_DATES, a)) if p]
    last = epoch_date(a["last_animal_date"])
    return operation(
        SOURCE_ID, a["item_id"], STATE,
        name_as_written=a["name"], address_as_written=a["addr_p_feedlot"],
        address_basis="location" if as_written(a["addr_p_feedlot"]) else None,
        town_as_written=a["city_p_feedlot"], county_as_written=a["county_name"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis=point_basis(method, ref) if has_point else "none",
        point_words=ref, point_method_as_written=method,
        animals_as_written=[{"label": ANIMALS_LABEL, "kind": KIND[c], "count": a[c]} for c in heads],
        animal_units_as_written=a["au_count"], type_as_written=a["type_fdlt"], permits=permits,
        status_as_written=status, dates_as_written={"Date feedlot last had animals": last} if last else {},
        link_ids={"mn_ai_id": str(a["ai_id"])} if a["ai_id"] is not None else {},
        read_at=read_at,
        norm={"family": family_of(FAMILY_OF[c] for c in heads), "status": STATUS[status],
              "class_as_listed": as_written(a["cafo_flag"])})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld item ids); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["status_fdlt"]) not in STATUS:
            raise UnknownWord("status (status_fdlt)")
    groups, dropped = {}, {}
    for a in rows:
        if not KEY.fullmatch(a["item_id"] or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(a["item_id"], []).append(a)
    # the rows of one item id are compared as the layer gives them; only then is a contact cell blanked
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT,
                                         keep=("item_id",))
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one item id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for k, rs in groups.items()
                                                             if k not in withheld),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are a ZIP code centre, not mapped": sum(1 for r in out
                                                                    if r.get("point_method_as_written") == ZIP_CENTROID),
             "reference words outside the table": sum(1 for r in out if r["point_words"]
                                                      and r["point_words"] not in REF_POINT)}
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
