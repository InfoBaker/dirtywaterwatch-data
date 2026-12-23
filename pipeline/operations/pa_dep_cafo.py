"""Pennsylvania DEP's report of concentrated animal feeding operations -> data/build/operations/pa-dep-cafo.json.

Source (registry pa-dep-cafo; public, no sign-in, no token)
  REPORT, the Department of Environmental Protection's public report "WMS_CAFO_Details_Ext" (Clean Water, folder
  Public/DEP/CW/SSRS of the department's reporting server), exported whole as CSV by the report server's URL access
  (rs:Command=Render, rs:Format=CSV) over plain http, the scheme of the address the department's CAFO page links: the
  server's https addresses have given GitHub's runner no connection since Dec. 22, 2026, and the http address
  answered it on Dec. 23, 2026 (200, 390,441 bytes of text/csv). The request carries only the transport's public headers and
  no credential; a redirect is not followed (it fails the read). One file: UTF-8 with a byte order mark, CRLF line
  ends, a header of the sixteen columns of COLUMNS in that order, and one empty line at its end (the file read
  2026-12-20: 1,428 rows). A file whose header is not COLUMNS, in order, fails the read (columns); so does an empty
  line anywhere but the end (malformed).

POINT_LAYER, the department's own map layer of water pollution control facilities (eFACTS data, one row a
  sub-facility; CleanWater/WQDS_WaterPollutionControlFacilities, layer 0 "Water Pollution Control Facility"), whose
  PRIMARY_FACILITY_ID is the report's PRIMARY_FACILITY_ID. After the report is read, the layer is asked for the
  report's ids alone (points, below): its description (object-id field, maxRecordCount), then, for each list of ids
  (POINT_WHERE_MAX: a where of at most 1,500 characters once encoded, so every GET's query stays under 2,048
  characters; on 2026-12-23 the server answered 404 to a GET of 4,681 characters and 200 to one of 1,748), the
  layer's own count and the rows by pages ordered by the object id, only PRIMARY_FACILITY_ID, SUB_FACILITY_ID,
  SUB_FACILITY_TYPE and the geometry in WGS84 degrees asked for (POINT_COLUMNS), and only rows of the kind
  CONCENTRATED ANIMAL FEED OPERATION (PRIMARY_FACILITY_KIND). The rows must be the layer's count for each list; a row of an id not asked for, a column
  not asked for, a field of another type or points not in WGS84 fail the read. The layer has no latitude or longitude
  column, no data date and no description; it holds names and permittees that are never asked for. GETs, so the
  shared transport's second route (its proxies) may carry them where the host gives a direct request no connection.

A run: one GET of the CSV (about 0.4 MB), then the layer's description and two GETs or more for each list of ids
(2026-12-23: 493 ids in 4 lists; about 1 MB). Neither gives a data date, so both are read whole each run.

Count check: the file states no count, so the count is its own rows (as for every CSV file).

Rows: one row a facility, permit, animal type and permit type: a facility with four animal types under one permit is
four rows; a facility whose permit carries two permit types (PERMIT_TYPE; six on 2026-12-20) has each animal row once
for each type. The file of 2026-12-20 held 493 facilities (PRIMARY_FACILITY_ID), each with one permit number
(PERMIT_NO), and no permit number under two facilities.

Status: the list has no status column, and no record gives a status: every record's status_as_written is null and
its norm.status not_stated (the source file says gives_no_status: true). The column LATEST_PERMIT_ISSUE_DATE holds a
date (MM/DD/YYYY) or the words "NOT ISSUED" (NOT_ISSUED; 5 facilities on 2026-12-20, each a PAG-12 permit with no
permit type). Either is that column's value, kept under the column's own label (DATE_LABEL) in the permit entry's
dates and the record's: a date as YYYY-MM-DD, "NOT ISSUED" as written. Neither is a status. Any other text in the
column fails the read (unknown_word). The report does not say it lists only current permits.

Record (operations/schema.py)
  source_key  PRIMARY_FACILITY_ID, the department's primary facility id (KEY: a whole number of 1 to 9 digits; six
              digits on every row of 2026-12-20). One record a facility. Its rows must agree on every column the
              record uses but ANIMAL_TYPES and PERMIT_TYPE (SAME); rows of one id that disagree are not published
              (counted, named in the log by id). A row repeated word for word is one.
  name        FACILITY_NAME as written: the facility's name. The list also names the permittee (CLIENT_NAME): never
              read (below).
  address     LOCATION_ADDRESS as written, address_basis location: the column is the location's address. A post
              office box or a placeholder is no address (operations.schema, check_records).
  town        MUNICIPALITY as written (the department's municipality of the facility, "Union Twp" form); a blank or a
              placeholder is no town.
  county      COUNTY as written.
  point       the department's own: the report gives no coordinates, so the point is one sub-facility's point in
              POINT_LAYER for the facility id, chosen by the fixed order of SUB_FACILITY_TYPE (SUB_TYPES: the
              production service unit first, then storage unit, treatment plant, manure management, agricultural
              activities, pump station, internal monitoring point, land discharge, discharge point, groundwater
              monitoring point); within the first type that has one, the row of the lowest SUB_FACILITY_ID whose
              geometry is a coordinate (agency_points.coordinate). A type outside SUB_TYPES, on any row asked for,
              fails the read (unknown_word); every type word of the layer's CAFO rows was measured 2026-12-23 (ten).
              The point is kept only inside the county the report names or within 500 m of its outline
              (data/reference/pa-counties.json, operations/counties.py; agency_points.give_points), else no point;
              a facility with no row, rows with no coordinate, or two rows of the chosen sub-facility that give
              different points gets none. Each case is counted. point_basis not_stated: the layer marks
              sub-facilities and does not say what part of one its point marks; point_words is the chosen row's
              SUB_FACILITY_TYPE as the layer writes it ("PRODUCTION SERVICE UNIT"); point_method_as_written null
              (the layer gives no method). The point's type is counted in the notes (POINT_TYPE_NOTE).
  animals     one entry a kind of animal {label "Animal types" (the column's heading read as words), kind, count
              null}: the report gives no head count. The kind is the ANIMAL_TYPES value as written up to its last part,
              the standard weight the department uses for the kind's animal equivalent units ("Swine - Grow finish -
              165 lbs (57-273)" is the kind "Swine - Grow finish"; the last part of all 65 values of 2026-12-20 begins
              with a number). The weight is left out because it is no kind of animal, and because a weight range of
              three and four digits ("(500-1400)") reads as a telephone number to the record check, which would blank
              the whole value. Trailing blanks are trimmed. The kinds are sorted, so the record never depends on row
              order. Each kind's family is read from its first part, before " - "
              (FAMILY_OF: Swine, Dairy, Beef, Poultry, the horse, goat, sheep and deer groups, Other); a first part
              the table does not hold fails the read.
  animal units  TOTAL_AEUS as written (the facility's total animal equivalent units), a decimal number or null.
  type        PERMIT_TYPE as written when the facility's rows give one; both in types_as_written when they give two;
              none when blank.
  permits     one entry: PERMIT_NO as the number, FEE_CATEGORY as kind_as_written (the department's category for
              the permit: "PAG-12 CAFO Permit" for a coverage under the PAG-12 general permit, "CAFO Individual
              Permit" for an individual permit; it agreed with the number's prefix on every permit of 2026-12-20),
              and its latest issue date (no status).
  dates       {"Latest permit issue date": YYYY-MM-DD, or "NOT ISSUED" as written} where the column gives a value.
  norm        status not_stated (above); family by FAMILY_OF over the animal kinds (one family, mixed, or
              not_stated); class none.
  record_url  none: the department's facility pages (eFACTS) could not be opened on 2026-12-22, so no link is given;
              the ids are kept in link_ids.
  link_ids    pa_primary_facility_id; npdes_permit: PERMIT_NO, which the list already writes in the federal form (PA
              and seven characters: "PAG123456" for a PAG-12 coverage, "PA0123456" for an individual permit; NPDES):
              493 of 493 numbers of 2026-12-20 have that form and 480 are permit numbers in EPA's ICIS-NPDES file. A
              number of another form is kept on the permit line and not in link_ids (counted).

Placeholders: a municipality, county or address that is only a placeholder word (operations.schema.PLACEHOLDERS) is
null (check_records); a placeholder name is null (PLACEHOLDER).

Contact text: the rows that share an id are compared as the list gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not read, and why
  CLIENT_ID and CLIENT_NAME: the permittee (a person or a company holding the permit), not the operation: an owner's
  name where the list has the facility's own name, never part of a record. LOCATION_ADDRESS_CITY_STATE_ZIP: the
  location's postal city, state and ZIP code (the town kept is the municipality). REGION (the department's regional
  office), AVAILABLE_LAND (acres available for manure): the record has no field for them. Of POINT_LAYER, every field
  but the three asked for: CLIENT_NAME, CLIENT_ID, ORGANIZATION_NAME (the permittee's name on most rows), SITE_NAME,
  SITE_ID, PRIMARY_FACILITY_NAME, SUB_FACILITY_NAME, OTHER_FACILITY_ID, SOTHER_FID, the status fields, COMPLIANCE
  (no definition on the service) and CLIENT_RELATIONSHIP are never asked for; a row that holds one fails the read.
"""
from __future__ import annotations

import re

from urllib.parse import urlencode

from operations.agency_points import NO_POINT, coordinate, give_points
from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             blank_contact_groups, bounded_int, check_columns, csv_rows, fetch, oid_field)
from operations.mo_dnr_afo import X, Y, layer_points
from operations.schema import as_written, family_of, operation

SOURCE_ID = "pa-dep-cafo"
STATE = "PA"
VERSION = 2          # 2: the department's own point from its facility layer
REPORT = ("http://cedatareporting.pa.gov/ReportServer?/Public/DEP/CW/SSRS/WMS_CAFO_Details_Ext"
          "&rs:Command=Render&rs:Format=CSV")
POINT_LAYER = ("https://gis.dep.pa.gov/depgisprd/rest/services/CleanWater/WQDS_WaterPollutionControlFacilities/"
               "MapServer/0")
POINT_KIND = "CONCENTRATED ANIMAL FEED OPERATION"      # PRIMARY_FACILITY_KIND of the layer's CAFO rows
POINT_COLUMNS = {"PRIMARY_FACILITY_ID": ("number", False), "SUB_FACILITY_ID": ("number", True),
                 "SUB_FACILITY_TYPE": ("text", True)}
POINT_WHERE_MAX = 1500       # a list of ids' where, encoded: every GET's query stays well under 2,048 characters
POINT_BASIS = "not_stated"
# SUB_FACILITY_TYPE as the layer writes it, in the order a facility's point is chosen: the animal production area
# first, then the parts where manure is kept or handled, then monitoring and discharge points
SUB_TYPES = ("PRODUCTION SERVICE UNIT", "STORAGE UNIT", "TREATMENT PLANT", "MANURE MANAGEMENT", "AGRICULTURAL ACTIVITIES",
             "PUMP STATION", "INTERNAL MONITORING POINT", "LAND DISCHARGE", "DISCHARGE POINT",
             "GROUNDWATER MONITORING POINT")
POINT_TYPE_NOTE = "points kept at the department's {}"   # with a type of SUB_TYPES in lower case
COLUMNS = ("PRIMARY_FACILITY_ID", "FACILITY_NAME", "PERMIT_NO", "CLIENT_ID", "CLIENT_NAME", "MUNICIPALITY", "COUNTY",
           "REGION", "PERMIT_TYPE", "FEE_CATEGORY", "LATEST_PERMIT_ISSUE_DATE", "AVAILABLE_LAND", "TOTAL_AEUS",
           "LOCATION_ADDRESS", "LOCATION_ADDRESS_CITY_STATE_ZIP", "ANIMAL_TYPES")
# the columns a record uses; all but the last two must agree on every row of one facility
SAME = ("FACILITY_NAME", "PERMIT_NO", "MUNICIPALITY", "COUNTY", "FEE_CATEGORY", "LATEST_PERMIT_ISSUE_DATE",
        "TOTAL_AEUS", "LOCATION_ADDRESS")
USED = (*SAME, "PERMIT_TYPE", "ANIMAL_TYPES")
TEXT = ("FACILITY_NAME", "MUNICIPALITY", "COUNTY", "LOCATION_ADDRESS", "ANIMAL_TYPES", "PERMIT_TYPE")
KEY = re.compile(r"[1-9]\d{0,8}")
NPDES = re.compile(r"PA(?:G\d{6}|\d{7})")
DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
DATE_LABEL = "Latest permit issue date"     # the column LATEST_PERMIT_ISSUE_DATE's heading read as words
ANIMAL_LABEL = "Animal types"               # the column ANIMAL_TYPES's heading read as words
# the column LATEST_PERMIT_ISSUE_DATE's one value that is not a date: kept as written under the column's label, no status
NOT_ISSUED = "NOT ISSUED"
# the first part of an ANIMAL_TYPES value (before " - ") -> family
FAMILY_OF = {"Swine": "swine", "Dairy": "cattle", "Beef": "cattle", "Poultry": "poultry",
             "Light Horses & Mules": "other", "Draft Horses": "other", "Ponies & Donkeys": "other",
             "Miniature Horses & Miniature Donkeys": "other", "Goats, meat": "other", "Goats, dairy": "other",
             "Sheep, larger breed": "other", "Sheep, medium breed": "other", "Sheep, smaller breed": "other",
             "Deer": "other", "Other": "other"}
PLACEHOLDER = {"address unknown", "unknown", "tbd", "n/a", "na", "not available", "none"}


def value(v):
    """A cell as written, a placeholder word null."""
    v = as_written(v)
    return None if v is not None and v.strip().lower() in PLACEHOLDER else v


def table(body: bytes) -> list[dict]:
    """The file's rows, checked: the header is COLUMNS in order; the one empty line at the file's end is not a row,
    and an empty line anywhere else fails the read."""
    if body.endswith(b"\r\n\r\n"):
        body = body[:-2]
    elif body.endswith(b"\n\n"):
        body = body[:-1]
    rows = csv_rows(body)
    head = tuple(rows[0]) if rows else None
    if head is None:
        raise ReadError("empty", "the file holds no rows")
    if head != COLUMNS:
        raise ReadError("columns", "the file's columns are not the ones the reader knows")
    return rows


def first_part(kind: str) -> str:
    return kind.split(" - ", 1)[0].strip()


WEIGHT = re.compile(r"\d")


def kind_of(v):
    """The kind of animal of an ANIMAL_TYPES value: the value up to its last part when that part (the standard weight)
    begins with a digit; trailing blanks trimmed; None for a blank."""
    v = as_written(v)
    if v is None:
        return None
    parts = v.split(" - ")
    if len(parts) > 1 and WEIGHT.match(parts[-1]):
        return as_written(" - ".join(parts[:-1]))
    return v


def issue(v):
    """LATEST_PERMIT_ISSUE_DATE as kept: a date as YYYY-MM-DD, the words NOT ISSUED as written, None for a blank;
    another text fails the read."""
    v = as_written(v)
    if v is None:
        return None
    m = DATE.fullmatch(v)
    if m:
        return f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
    if v == NOT_ISSUED:
        return v
    raise UnknownWord("word in the latest permit issue date (LATEST_PERMIT_ISSUE_DATE)")


def check_row(a: dict) -> None:
    """Every row's words and numbers before anything is grouped: a row set aside below included."""
    issue(a["LATEST_PERMIT_ISSUE_DATE"])
    kind = as_written(a["ANIMAL_TYPES"])
    if kind is not None and first_part(kind) not in FAMILY_OF:
        raise UnknownWord("kind of animal (ANIMAL_TYPES)")
    aeu = as_written(a["TOTAL_AEUS"])
    if aeu is not None and not NUMBER.fullmatch(aeu):
        raise ReadError("columns", "the animal equivalent units column holds something other than a number")


def record(rows: list[dict], read_at: str) -> dict:
    a = rows[0]
    key = a["PRIMARY_FACILITY_ID"].strip()
    day = issue(a["LATEST_PERMIT_ISSUE_DATE"])
    kinds = sorted({k for r in rows if (k := as_written(r["ANIMAL_TYPES"]))})
    types = sorted({t for r in rows if (t := as_written(r["PERMIT_TYPE"]))})
    number = as_written(a["PERMIT_NO"])
    dates = {DATE_LABEL: day} if day else {}
    permit = {k: v for k, v in (("number", number), ("kind_as_written", as_written(a["FEE_CATEGORY"]))) if v}
    if dates:
        permit["dates_as_written"] = dict(dates)
    links = {"pa_primary_facility_id": key}
    if number and NPDES.fullmatch(number):
        links["npdes_permit"] = number
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=value(a["FACILITY_NAME"]),
        address_as_written=as_written(a["LOCATION_ADDRESS"]),
        address_basis="location" if as_written(a["LOCATION_ADDRESS"]) else None,
        town_as_written=as_written(a["MUNICIPALITY"]), county_as_written=value(a["COUNTY"]),
        lat=None, lon=None, point_basis="none",
        animals_as_written=[{"label": ANIMAL_LABEL, "kind": k, "count": None} for k in kinds],
        animal_units_as_written=as_written(a["TOTAL_AEUS"]),
        type_as_written=types[0] if len(types) == 1 else None,
        types_as_written=types if len(types) > 1 else None,
        permits=[permit] if permit else [],
        status_as_written=None, dates_as_written=dates,
        link_ids=links, read_at=read_at,
        norm={"family": family_of({FAMILY_OF[first_part(k)] for k in kinds}),
              "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the file's rows; independent of row order."""
    for a in rows:
        check_row(a)
    groups, dropped = {}, {}
    for a in rows:
        key = (a["PRIMARY_FACILITY_ID"] or "").strip()
        if not KEY.fullmatch(key):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        row = {c: a[c] for c in ("PRIMARY_FACILITY_ID", *USED)}
        row["ANIMAL_TYPES"] = kind_of(a["ANIMAL_TYPES"])
        groups.setdefault(key, []).append(row)
    folded = 0
    for k, rs in groups.items():                 # a row repeated word for word is one
        unique = list({tuple(sorted(r.items())): r for r in rs}.values())
        folded += len(rs) - len(unique)
        groups[k] = unique
    withheld = sorted((k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1),
                      key=lambda k: (len(k), k))
    # the rows of one id are compared as the list gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs, read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows repeated word for word": folded,
             "operations with two permit types": sum(1 for r in out if r.get("types_as_written")),
             "operations whose permit is not issued": sum(1 for r in out
                                                          if r["dates_as_written"].get(DATE_LABEL) == NOT_ISSUED),
             "permit numbers not in the federal form": sum(1 for r in out
                                                           if r["permits"] and "npdes_permit" not in r["link_ids"]),
             "operations with a federal permit number": sum(1 for r in out if "npdes_permit" in r["link_ids"]),
             "operations without a point": len(out)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


# ------------------------------------------------------------------ the department's own points

def point_wheres(ids) -> list[str]:
    """The layer's where for the ids: the CAFO kind and `PRIMARY_FACILITY_ID IN (...)`, the ids as whole numbers in
    ascending order, in as few lists as keep each where within POINT_WHERE_MAX characters once encoded."""
    nums = sorted({int(i) for i in ids})
    if not nums:
        raise ReadError("empty", "no ids to ask the map service for")
    head = f"PRIMARY_FACILITY_KIND = '{POINT_KIND}' AND PRIMARY_FACILITY_ID IN ("
    out, chunk = [], []
    for n in nums:
        trial = head + ",".join(str(x) for x in (*chunk, n)) + ")"
        if chunk and len(urlencode({"where": trial})) > POINT_WHERE_MAX:
            out.append(head + ",".join(str(x) for x in chunk) + ")")
            chunk = []
        chunk.append(n)
    out.append(head + ",".join(str(x) for x in chunk) + ")")
    return out


def _whole(v) -> int | None:
    """A whole number the layer gives as a double (688895.0), or None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return None
    return int(v) if v == int(v) else None


def layer_rows(ctx, ids) -> list[dict]:
    """The layer's rows for the ids, each list checked against the layer's own count (layer_points); every row of an
    id asked for, of a type SUB_TYPES holds."""
    info = arcgis_layer(ctx, POINT_LAYER)
    order = oid_field(info)
    page = bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")
    asked, rows = {int(i) for i in ids}, []
    for where in point_wheres(ids):
        n = arcgis_count(ctx, POINT_LAYER, where)
        rows += layer_points(ctx, POINT_LAYER, where, order, page, n, POINT_COLUMNS, tuple(POINT_COLUMNS))
    check_columns(rows, {**POINT_COLUMNS, X: ("number", True), Y: ("number", True)})
    seen = set()
    for a in rows:
        if a[order] in seen:
            raise ReadError("count_mismatch", "the map service gave one row for two lists of ids")
        seen.add(a[order])
        if _whole(a["PRIMARY_FACILITY_ID"]) not in asked:
            raise ReadError("malformed", "a row of the map service is of an id the reader did not ask for")
        if a["SUB_FACILITY_ID"] is not None and _whole(a["SUB_FACILITY_ID"]) is None:
            raise ReadError("malformed", "a sub-facility id of the map service is not a whole number")
        if as_written(a["SUB_FACILITY_TYPE"]) not in SUB_TYPES:
            raise UnknownWord("sub-facility type (SUB_FACILITY_TYPE)")
    return rows


def chosen(rows: list[dict]) -> list[dict]:
    """The rows give_points takes, {id, lat, lon, county None, words}: for each id, the rows of its chosen
    sub-facility (the first type of SUB_TYPES with a coordinate, then the lowest sub-facility id with one), so two
    such rows that disagree give no point; an id whose rows give no coordinate, one row with no pair. Independent of
    row order."""
    by_id: dict[str, list] = {}
    for a in rows:
        by_id.setdefault(str(_whole(a["PRIMARY_FACILITY_ID"])), []).append(a)
    out = []
    for key, rs in by_id.items():
        ok = [a for a in rs if coordinate(a[Y], a[X])]
        if not ok:
            out.append({"id": key, "lat": None, "lon": None, "county": None, "words": None})
            continue
        rank = lambda a: (SUB_TYPES.index(as_written(a["SUB_FACILITY_TYPE"])),          # noqa: E731
                          a["SUB_FACILITY_ID"] is None, _whole(a["SUB_FACILITY_ID"]) or 0)
        best = min(rank(a) for a in ok)
        out += [{"id": key, "lat": a[Y], "lon": a[X], "county": None, "words": as_written(a["SUB_FACILITY_TYPE"])}
                for a in ok if rank(a) == best]
    return out


def with_points(ctx, records: list, notes: dict) -> tuple[list, dict]:
    """The records with the department's own point where the rules of the module docstring give one, and the notes
    with the counts of the join, the kept points by type, and NO_POINT recounted."""
    if not records:
        return records, notes
    records, tally = give_points(records, chosen(layer_rows(ctx, [r["source_key"] for r in records])), POINT_BASIS)
    kinds = {POINT_TYPE_NOTE.format(t.lower()): sum(1 for r in records if r["lat"] is not None and r["point_words"] == t)
             for t in SUB_TYPES}
    notes = {**{k: v for k, v in notes.items() if k != NO_POINT}, **tally, **kinds,
             NO_POINT: sum(1 for r in records if r["lat"] is None)}
    return records, {k: n for k, n in notes.items() if n}


def probe(ctx) -> dict:
    return {}                   # neither the report nor the layer gives a data date: read whole each run


def read(ctx, probed: dict) -> ReadResult:
    rows = table(fetch(ctx, REPORT))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    records, notes = with_points(ctx, records, notes)
    return ReadResult(records=records, stated_count=len(rows), rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
