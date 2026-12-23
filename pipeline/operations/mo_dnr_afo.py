"""Missouri DNR's concentrated animal feeding operations (the Water Protection Program's map layer, of NPDES and state
no-discharge permits) -> data/build/operations/mo-dnr-afo.json.

Source (registry mo-dnr-afo; public, no sign-in, no token)
  LAYER, "Concentrated Animal Feeding Operations" in DNR's "NPDES_AnimalFeedingOperations" map service. The layer's
  description (LAYER?f=json, read 2026-12-22) calls it "a point dataset depicting animal feeding operations (AFO)
  outfall locations in Missouri with National Pollutant Discharge Elimination System (NPDES) operating permits". DNR's
  full metadata (METADATA, read 2026-12-22, dated 2026-02-09) describes "permitted feature locations in Missouri with
  National Pollutant Discharge Elimination System (NPDES) or state operating permits", update "As needed", and defines
  each field (quoted below). maxRecordCount 2,000; object-id field OBJECTID; no editingInfo (a MapServer: no data
  date, so no change probe; read weekly). The layer has no latitude or longitude column: its point is the feature's
  geometry, asked for in WGS84 degrees (outSR 4326) and given by DNR's own server (the UTM columns are the same point
  in meters).

A run: the layer's description, the count, then pages of the layer's maxRecordCount (3 requests; about 1 MB on
2026-12-22: 1,421 rows of 527 permits).

Rows and operations
  Every row is one permitted feature of a permit (a land application site, an outfall, another feature). The record is
  the permit (PERMIT_ID, "Unique permit identification number"), drawn at its primary feature (PRIMARY_PF "Y":
  "Indicates if permitted feature is the primary outfall for the permit"): the primary feature is kept whatever its
  type, and the permit's other features are not drawn, counted by their type (their head counts join the
  record's animals, below). On 2026-12-22 each of the 527 permits
  had exactly one primary feature. A permit is not published (counted, named in the log by permit) when it has no
  primary feature or more than one, or when its rows disagree on a field of the permit (PERMIT_FIELDS: the name,
  county, status, permit type and category, class and permit dates; on 2026-12-22 no permit's rows disagreed). Each
  permit is one version in the layer, so its status is the permit's own.

Record (operations/schema.py)
  source_key  PERMIT_ID (KEY: MO0123456, MOG012345 and MOGS12345 forms, every row read 2026-12-22). A row whose permit
              does not match is not published, counted as "key outside its pattern", and its key is never logged.
  name        FAC_NAME ("Name of the facility"). The layer also names the facility's owner and its continuing
              authority: neither is read.
  address     none. FAC_ADD1 is "Main address for the facility" and FAC_CITY "City for the facility mailing address":
              the layer does not say the address is the facility's location, and the city is a mailing city, so
              neither is kept. county FAC_COUNTY ("County where the facility is located").
  point       the primary feature's geometry (WGS84 degrees). point_basis from the feature's reference words
              (REFPTTEXT, "Description of the place for which coordinates were established") by the fixed table
              REF_POINT: "Outfall Pipe" and "Wastewater Lagoon" feature (the permitted feature), "Center of
              Operations" and "Center of Facility or Site" site; then the method (HCOLLTEXT, "the method used to
              determine the coordinates") by METHOD: the four methods DNR's metadata names (GPS in two modes,
              interpolation from a map or a photograph) leave the reference's basis as it is. A reference or method
              word outside these tables is not_stated, the word kept and counted. REFPTTEXT says where the
              coordinates were set, not what the feature is: where the basis is feature, point_words is the
              primary feature's type as DNR writes it (PF_TYPE, "Type of permitted feature": POINT_FEATURE_TYPES,
              the field's five values; none where the row gives no type); a type outside that table makes the basis
              not_stated, the type kept and counted. Otherwise point_words is the reference words.
              point_method_as_written keeps both words under DNR's field aliases: "Place Coordinates Were
              Established: <REFPTTEXT>; Method Used to Determine Coordinates: <HCOLLTEXT>".
  animals     the head columns above zero of every feature of the permit, the primary feature's first and then the
              others in the order of DNR's feature number (P_FEAT_ID, "Alphanumeric identifier for the permitted
              feature"), each {label, kind, count}: the label is DNR's own words for the number ("Total number of
              animals for the permitted feature": the field aliases' "Total Number of Animals (...) for Permitted
              Feature"); the kind is the column's animal in DNR's metadata words, in plain form (KIND). A pair of kind
              and count that an earlier feature already gave is said once (features often repeat one herd); nothing
              is added up. family follows every kind listed.
              animal_units_as_written PF_TOTALAU ("Total number of animal units for this permitted feature"); 0 is
              DNR's "Not applicable" and is left out.
  class       AFOCLASS as written ("Class IA", "Class IB", "Class IC": DNR's metadata defines the classes by animal
              units), as norm.class_as_listed.
  permits     one: number PERMIT_ID; kind from P_TYPE and the number's series together (PERMIT_KIND), in DNR's
              words: GPCF on an MOG0 number "NPDES General Permit Covered Facility (GPCF)" (DNR's metadata for the
              code; master general permit MO-G010000 gives NPDES coverage); GPCF on an MOGS1 number "General Operating
              Permit, State No-Discharge Concentrated Animal Feeding Operation (CAFO)" (the title and the heading of
              DNR's state no-discharge master general permit MO-GS10000, whose coverage is under the Missouri Clean
              Water Law, not NPDES); SITE on an MO0 number "NPDES Site Specific". Any other pair keeps the code as
              written, never with the word NPDES, and is counted. The NPDES pattern of link_ids agrees with the table.
              type P_CAT as written; status STATUS.
  dates       PF_INITIAL "Date permit first issued", PF_ISSUE "Date permit issued" (DNR: "Date the permit was last
              issued"), PF_EXPIRE "Date permit expires": UTC dates of the layer's epoch milliseconds.
  status      STATUS ("Permit Status"): Effective in force, Expired not in force; any other word, on any row, fails
              the read.
  receiving water  REC_STREAM as written ("Receiving stream permitted feature discharges to"), the primary
              feature's.
  family      from the primary feature's head counts (FAMILY_OF); none above zero: not stated.
  link_ids    permit: PERMIT_ID; npdes_permit: PERMIT_ID where it has the federal form (MO0123456, MOG012345);
              modnr_id: MODNR_ID ("DNR Facility Identification Number").

Placeholders: a county that is a placeholder word (PLACEHOLDERS) is no county: left blank and counted.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000. The read
names its columns (out_fields), so the owner, continuing authority and telephone columns are never fetched, and a row
that holds another column fails the read.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  OWN_* (the facility owner's name and address), CA_* (the continuing authority's name, mailing address and level),
  FAC_PHONE (the facility's telephone number), FAC_ADD1, FAC_ADD2, FAC_CITY, FAC_ZIP, FAC_ZIP4 (above); the
  non-primary features' points and fields other than their head counts (above); the storage structure, manure
  volume, acreage and flow columns; the watershed, water body class, legislative district, public land survey, UTM and
  coordinate accuracy columns; SIC and NAICS codes;
  GIS_LOC_ID, TOTAL_PF, REGION, ISSUE_AUTH, CAFO_REAS, NMP, NMP_DATE, PF_ACTIVE (a feature's own date),
  OBJECTID. None of these is asked for.
"""
from __future__ import annotations

import math
import re
from urllib.parse import urlencode

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             blank_contact_groups, bounded_int, check_columns, check_fields, epoch_date, fetch_json,
                             oid_field)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "mo-dnr-afo"
STATE = "MO"
VERSION = 2
LAYER = "https://gis.dnr.mo.gov/host/rest/services/waste/NPDES_AnimalFeedingOperations/MapServer/0"
METADATA = "https://info.mo.gov/dnr/DNR_GIS/metadata/WASTE.NPDES_AFO.xml"
WHERE = "1=1"
KEY = re.compile(r"MO(?:\d{7}|G\d{6}|GS\d{5})")
NPDES = re.compile(r"MO(?:\d{7}|G\d{6})")
STATUS = {"Effective": "in_force", "Expired": "not_in_force"}
# P_TYPE's codes (DNR's metadata); any other code, on any row, stops the read
PERMIT_TYPES = ("GPCF", "SITE")
# a permit number's series: its letters and first digit (on 2026-12-22 the list held MOGS1 482, MOG0 26, MO0 19)
SERIES = (("MOGS1", re.compile(r"MOGS1\d{4}")), ("MOG0", re.compile(r"MOG0\d{5}")), ("MO0", re.compile(r"MO0\d{6}")))
# the permit's kind by (P_TYPE, series) in DNR's own words (cited in data/sources/mo-dnr-afo.yaml): GPCF is DNR's code
# for coverage under a general permit of either series, and only MOG0 coverage is NPDES coverage; a pair the table
# does not hold keeps the code as the list writes it, and is counted
PERMIT_KIND = {("GPCF", "MOG0"): "NPDES General Permit Covered Facility (GPCF)",
               ("GPCF", "MOGS1"): "General Operating Permit, State No-Discharge Concentrated Animal Feeding Operation "
                                  "(CAFO)",
               ("SITE", "MO0"): "NPDES Site Specific"}
REF_POINT = {"Outfall Pipe": "feature", "Wastewater Lagoon": "feature", "Center of Operations": "site",
             "Center of Facility or Site": "site"}
# DNR's metadata names these methods; none says the point is not the feature's place, so the reference decides
METHOD = {"GPS, Carrier Phase, Static Mode (SA Off)", "GPS, Carrier Phase, Static Mode (SA on)",
          "Interpolation from map", "Interpolation from photography"}
# the layer's own words for a feature's type (PF_TYPE, "Type of permitted feature"; every value of the field over all
# 1,421 rows, groupBy read 2026-12-22): where the point is the permitted feature, its type is the point's word
POINT_FEATURE_TYPES = ("Land Application Site", "Other", "Outfall", "Receiving Water Monitoring", "Storm Water Outfall")
# DNR's own labels (the field aliases) for the two words of how the point was made, kept together in the record
REF_LABEL, METHOD_LABEL = "Place Coordinates Were Established", "Method Used to Determine Coordinates"
PLACEHOLDERS = {"address unknown", "unknown", "tbd", "n/a", "not available", "none"}
ANIMAL_LABEL = "Total number of animals for the permitted feature"
KIND = {"BEEF": "Beef cattle, feeder cows or cow-calf pairs", "DAIRY": "Mature dairy cows",
        "BROILERS": "Broilers, pullets or turkey poults on dry litter",
        "LAYERS": "Laying hens or broilers on a wet system", "PULLETS": "Pullets",
        "TURKEYS": "Turkeys in the growout phase", "SW_OVR_55": "Swine over 55 pounds",
        "SW_UND_55": "Swine under 55 pounds", "GOAT": "Sheep, lambs or goats", "HORSE": "Horses"}
HEADS = tuple(KIND)
FAMILY_OF = {"BEEF": "cattle", "DAIRY": "cattle", "BROILERS": "poultry", "LAYERS": "poultry", "PULLETS": "poultry",
             "TURKEYS": "poultry", "SW_OVR_55": "swine", "SW_UND_55": "swine", "GOAT": "other", "HORSE": "other"}
DATES = (("PF_INITIAL", "Date permit first issued"), ("PF_ISSUE", "Date permit issued"),
         ("PF_EXPIRE", "Date permit expires"))
COLUMNS = {"PERMIT_ID": ("text", True), "PRIMARY_PF": ("text", True), "PF_TYPE": ("text", True),
           "MODNR_ID": ("int", True), "FAC_NAME": ("text", True), "FAC_COUNTY": ("text", True),
           "STATUS": ("text", True), "P_TYPE": ("text", True), "P_CAT": ("text", True), "AFOCLASS": ("text", True),
           "PF_INITIAL": ("date", True), "PF_ISSUE": ("date", True), "PF_EXPIRE": ("date", True),
           "PF_TOTALAU": ("int", True), "REC_STREAM": ("text", True), "REFPTTEXT": ("text", True),
           "HCOLLTEXT": ("text", True), "P_FEAT_ID": ("text", True), **{h: ("int", True) for h in HEADS}}
# the fields of the permit: every row (feature) of one permit must give the same
PERMIT_FIELDS = ("FAC_NAME", "FAC_COUNTY", "STATUS", "P_TYPE", "P_CAT", "AFOCLASS", "PF_INITIAL", "PF_ISSUE",
                 "PF_EXPIRE", "MODNR_ID")
TEXT = ("FAC_NAME", "FAC_COUNTY", "PF_TYPE", "P_CAT", "AFOCLASS", "REC_STREAM", "REFPTTEXT", "HCOLLTEXT")
X, Y = "_x", "_y"          # the geometry's longitude and latitude, added to each row's attributes
# the layer's own words for a permitted feature's type (PF_TYPE, read 2026-12-22): a feature that is not a permit's
# primary feature is counted under its type only when the type is one of these; any other value is counted under
# FEATURE_OTHER, so no other text in the field reaches the log
FEATURE_TYPES = ("Land Application Site", "Other", "Outfall")
FEATURE_OTHER = "another feature type"


# ------------------------------------------------------------------ a layer's rows with their points

def layer_points(ctx, layer: str, where: str, order: str, page: int, count: int, columns: dict,
                 out_fields: tuple[str, ...]) -> list[dict]:
    """Every row's attributes with the point of its geometry in WGS84 degrees (X, Y; None for none), by resultOffset
    pages ordered by the object-id field, as operations.base.arcgis_rows reads attributes alone: the count checked, a
    short page, a repeated object id or a column not asked for failing the read, and each page's declared fields
    checked against columns."""
    rows, seen = [], set()
    asked = tuple(dict.fromkeys((order, *out_fields)))
    while len(rows) < count:
        q = {"where": where, "outFields": ",".join(asked), "returnGeometry": "true", "outSR": "4326",
             "orderByFields": f"{order} ASC", "resultOffset": len(rows), "resultRecordCount": page, "f": "json"}
        d = fetch_json(ctx, f"{layer}/query?" + urlencode(q))
        feats = d.get("features")
        if not isinstance(feats, list):
            raise ReadError("not_json", "a page holds no features list")
        check_fields(d.get("fields"), columns)
        sr = d.get("spatialReference") or {}
        if feats and 4326 not in (sr.get("wkid"), sr.get("latestWkid")):
            raise ReadError("malformed", "a page's points are not in WGS84 degrees")
        want = min(page, count - len(rows))
        if len(feats) < want:
            raise ReadError("page_short", f"a page came back with {len(feats)} rows where {want} were due")
        for f in feats:
            a = f.get("attributes") if isinstance(f, dict) else None
            if not isinstance(a, dict) or a.get(order) is None:
                raise ReadError("not_json", "a row has no attributes or no object id")
            if not set(a) <= set(asked):
                raise ReadError("columns", "a row holds a column the reader did not ask for")
            if a[order] in seen:
                raise ReadError("count_mismatch", "a page repeated a row already read")
            seen.add(a[order])
            g = f.get("geometry")
            x, y = (g.get("x"), g.get("y")) if isinstance(g, dict) else (None, None)
            ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (x, y))
            rows.append({**a, X: x if ok else None, Y: y if ok else None})
    if len(rows) != count:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the layer states {count}")
    return rows


def placeholder(v) -> bool:
    """True for a placeholder that is no place ("Unknown", "Address Unknown", "TBD", "N/A", "Not Available",
    "None"), compared without case and outer blanks."""
    return isinstance(v, str) and v.strip().lower() in PLACEHOLDERS


# ------------------------------------------------------------------ mapping

def series(key: str | None) -> str | None:
    """The series of a permit number (SERIES), or None for a number of no series the table names."""
    return next((name for name, pat in SERIES if pat.fullmatch(key or "")), None)


def permit_kind(code: str | None, key: str | None) -> str | None:
    """The permit's kind in DNR's words for its type and series; the code as written where the table has no pair."""
    return PERMIT_KIND.get((code, series(key)), code)


def point_basis(ref: str | None, method: str | None) -> str:
    if method and method not in METHOD:       # a method outside the table: not stated, whatever the reference says
        return "not_stated"
    return REF_POINT.get(ref, "not_stated")


def point_of(ref: str | None, method: str | None, ftype: str | None, has_point: bool) -> tuple[str, str | None]:
    """(point_basis, point_words): where the reference words make the point the permitted feature, the words are the
    feature's type as DNR writes it (POINT_FEATURE_TYPES), none where the row gives no type; a type outside that
    table is not_stated with the type kept as written. Otherwise the reference words, as before."""
    if not has_point:
        return "none", ref
    basis = point_basis(ref, method)
    if basis != "feature":
        return basis, ref
    if ftype is None or ftype in POINT_FEATURE_TYPES:
        return "feature", ftype
    return "not_stated", ftype


def method_as_written(ref: str | None, method: str | None) -> str | None:
    """Where the coordinates were established and how, each under DNR's own label, as the layer writes them."""
    parts = [f"{label}: {v}" for label, v in ((REF_LABEL, ref), (METHOD_LABEL, method)) if v is not None]
    return "; ".join(parts) or None


def feature_order(a: dict) -> tuple:
    """A feature's place after the primary one: DNR's feature number (none last), then its head counts, so the order
    never depends on the order rows come in."""
    fid = as_written(a["P_FEAT_ID"])
    return fid is None, fid or "", tuple(a[h] or 0 for h in HEADS)


def animals_of(features: list[dict]) -> list[dict]:
    """The head counts above zero of each feature in turn, a (kind, count) pair an earlier feature gave said once."""
    out, seen = [], set()
    for a in features:
        for h in HEADS:
            if a[h] is not None and a[h] > 0 and (h, a[h]) not in seen:
                seen.add((h, a[h]))
                out.append({"label": ANIMAL_LABEL, "kind": KIND[h], "count": a[h]})
    return out


def record(a: dict, read_at: str, others: list[dict] = ()) -> dict:
    """The permit at its primary feature a; others are the permit's other features, for their animals."""
    key = as_written(a["PERMIT_ID"])
    status = as_written(a["STATUS"])
    animals = animals_of([a, *sorted(others, key=feature_order)])
    families = {FAMILY_OF[h] for h in HEADS for x in animals if x["kind"] == KIND[h]}
    lat, lon = a[Y], a[X]
    has_point = lat is not None and lon is not None
    ref, method = as_written(a["REFPTTEXT"]), as_written(a["HCOLLTEXT"])
    basis, words = point_of(ref, method, as_written(a["PF_TYPE"]), has_point)
    kind = as_written(a["P_TYPE"])
    permit = {"number": key, "kind_as_written": permit_kind(kind, key), "type_as_written": as_written(a["P_CAT"]),
              "status_as_written": status}
    county = None if placeholder(a["FAC_COUNTY"]) else a["FAC_COUNTY"]
    links = {"permit": key}
    if NPDES.fullmatch(key):
        links["npdes_permit"] = key
    if a["MODNR_ID"] is not None:
        links["modnr_id"] = str(a["MODNR_ID"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["FAC_NAME"], county_as_written=county,
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis=basis, point_words=words, point_method_as_written=method_as_written(ref, method),
        animals_as_written=animals,
        animal_units_as_written=a["PF_TOTALAU"] or None,
        permits=[{k: v for k, v in permit.items() if v is not None}], status_as_written=status,
        dates_as_written={label: d for k, label in DATES if (d := epoch_date(a[k]))},
        receiving_water_as_written=a["REC_STREAM"], link_ids=links, read_at=read_at,
        norm={"family": family_of(families), "status": STATUS[status],
              "class_as_listed": as_written(a["AFOCLASS"])})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld permits); independent of row order."""
    check_columns(rows, {**COLUMNS, X: ("number", True), Y: ("number", True)})
    for a in rows:              # every row's status and permit type first: a row set aside below included
        if as_written(a["STATUS"]) not in STATUS:
            raise UnknownWord("status (STATUS)")
        if as_written(a["P_TYPE"]) not in PERMIT_TYPES:
            raise UnknownWord("permit type (P_TYPE)")
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["PERMIT_ID"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld, primary = [], {}
    for key, rs in groups.items():
        prim = [a for a in rs if as_written(a["PRIMARY_PF"]) == "Y"]
        if len(prim) != 1 or len({tuple(as_written(x[c]) for c in PERMIT_FIELDS) for x in rs}) > 1:
            withheld.append(key)
            why = ("permits with no primary feature" if not prim else "permits with more than one primary feature"
                   if len(prim) > 1 else "rows of one permit that disagree")
            dropped[why] = dropped.get(why, 0) + len(rs)
            continue
        primary[key] = prim[0]
        for a in rs:
            if a is not prim[0]:
                kind = as_written(a["PF_TYPE"])
                kind = "no type" if kind is None else kind if kind in FEATURE_TYPES else FEATURE_OTHER
                why = f"features other than the permit's primary feature ({kind})"
                dropped[why] = dropped.get(why, 0) + 1
    # the rows of one permit are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: [a] for k, a in primary.items()}, TEXT)
    placeholders = sum(1 for rs in kept.values() if placeholder(rs[0]["FAC_COUNTY"]))
    pairs = [(rs[0], record(rs[0], read_at, [x for x in groups[k] if x is not primary[k]]))
             for k, rs in kept.items()]
    out = [r for _a, r in pairs]
    placed = [a for a, r in pairs if r["lat"] is not None]
    notes = {CONTACT_NOTE: blanked,
             "permits whose type and number series the kind table does not hold":
                 sum(1 for rs in kept.values()
                     if (as_written(rs[0]["P_TYPE"]), series(as_written(rs[0]["PERMIT_ID"]))) not in PERMIT_KIND),
             "placeholders left blank": placeholders,
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "reference words outside the table": sum(1 for a in placed if as_written(a["REFPTTEXT"])
                                                      and as_written(a["REFPTTEXT"]) not in REF_POINT),
             "method words outside the table": sum(1 for a in placed if as_written(a["HCOLLTEXT"])
                                                   and as_written(a["HCOLLTEXT"]) not in METHOD),
             "feature types outside the table": sum(1 for a in placed
                                                    if point_basis(as_written(a["REFPTTEXT"]),
                                                                   as_written(a["HCOLLTEXT"])) == "feature"
                                                    and as_written(a["PF_TYPE"]) is not None
                                                    and as_written(a["PF_TYPE"]) not in POINT_FEATURE_TYPES)}
    return out, dropped, {k: n for k, n in notes.items() if n}, sorted(withheld)


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = layer_points(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
