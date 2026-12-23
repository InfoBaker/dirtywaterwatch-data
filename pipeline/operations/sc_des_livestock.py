"""South Carolina's livestock operations (SCDES water permits map layer) -> data/build/operations/sc-des-livestock.json.

Source (registry sc-des-livestock; public, no sign-in, no token)
  LAYER, layer 17 "Livestock Operations - View" of the South Carolina Department of Environmental Services' "Water
  Permits" map service. The layer's description (LAYER?f=json, read 2026-12-22) gives each field's name and type, no
  aliases beyond the names and no definitions (its description is the database view's name); maxRecordCount 4,000; no
  editingInfo (a MapServer: no data date, so no change probe; read weekly). Its object-id field is OBJECTID.
  Every row is one version of an agricultural permit in the Bureau of Water's program area "Water - Agriculture":
  3,112 rows of 2,502 permit numbers at 2,473 sites on 2026-12-22.
  FACILITIES, layer 28 "agfacilities" of the same service: the department's points of "permitted agricultural
  facilities, including animal houses, burial sites and centroids of potential manure utilization areas (MUA)" (its
  description, read 2026-12-23), one row a structure, keyed by the permit number (NPDES), with the operation in words
  (OPERATION) and a design count (DSGNCNT_N). Every alias repeats its field name; maxRecordCount 4,000; no
  editingInfo. 30,944 rows on 2026-12-23. It gives the records their animals (below) and nothing else: its points,
  names and other fields are never asked for.

A run: each layer's description, then layer 17's count and pages, then layer 28's count and pages, each of its
layer's maxRecordCount (2026-12-23: 13 requests; layer 17 one page, layer 28 eight).

Record (operations/schema.py), one per site, with the versions of every permit at the site under permits
  source_key  the agency's own site id: the siteId of the row's link into the department's permitting system
              (PrmtPrmturl, an HTML anchor of the fixed form SITE_LINK; a signed whole number of up to 19 digits).
              The layer has no site column; the link names the site each permit belongs to. On 2026-12-22 every row
              carried one, 2,473 sites held the 2,502 permit numbers, no number sat on two sites, and 27 sites held
              two or three numbers. A site's rows are the versions (issued, superseded, in effect, closed) of each of
              its permits; the site is one operation, its permits collected. A site is not published (counted by
              reason, named in the log by site id) when its rows disagree on the site's name, address, county or
              point (SITE, compared as the layer writes them, before a cell that reads as a contact is blanked), or
              when one of its permit numbers also stands on a row with no site id or at another site. A row whose
              link does not have the fixed form is not published either: counted as "no site id in the permit link".
              The link itself is not kept. Rows that repeat word for word are one version.
  name SiteName; address SiteAddr (address_basis location: the layer labels it the site's address; it carries the
              town, state and ZIP code as written, so no town is kept apart); county SiteCnty.
  point       SiteLatitude and SiteLongitude as given in the attributes; point_basis site (the layer labels them the
              site's).
  type        PrmtPrmtTypeDescr of the versions in force where the site has any, else of the version that decides
              the status (below): one type as written, or, when those versions give different types, none with each
              type as written in types_as_written. A type that only another version carries (Not Issued, Closed,
              Superseded) is on that version's own permit line alone (each version keeps its own under permits).
              The type carries the size band where the agency gives one ("Small Swine Facility - less than 500,000
              lbs NPLW": normal live weight in pounds). Layer 17 gives no head counts (animals, below).
  permit kind PrmtRefPrmtCatgDescr as written ("WTR-Agricultural Facility (Non-Swine)"): the agency's own statement
              of what its prefix "WTR-" stands for was not found, so the prefix is not left out.
  permits     each version of each permit at the site: number PrmtPrmtNum, kind PrmtRefPrmtCatgDescr, type
              PrmtPrmtTypeDescr, status
              PrmtRefPrmtStatDescr, and its dates as UTC dates of the layer's epoch milliseconds under the field
              names read as words (DATES).
  status      the record's status is one version's word, chosen by the fixed table STATUS: a version in force
              first, then one whose word decides nothing, then the others; among versions of one kind, the latest
              issue date, then the latest effective date (a version with neither is the earliest), then the row
              order of the layer's object id. Every row's word is checked before any row is set aside. Words and
              what they mean for the map:
                In Effect                 in force
                Extended                  in force (the permit's term was extended)
                Termination in Process    in force (in effect until the termination ends it)
                Stayed                    not stated (a stay neither ends a permit nor puts it in effect)
                In Process                not stated (an application not yet decided)
                Closed, Terminated, Superseded, Not Issued, Expired, Expired (Inactive), Issued (Not In Effect)
                                          not in force
              Any other word fails the read.
  animals     from layer 28, the design counts of the animal houses of the record's permits: rows whose STRUCTURE
              is BLDG (STRUCTURES). The description names the layer's points as animal houses, burial sites and
              manure utilization areas, and its STRUCTURE words are BLDG, BURIAL, MUA and MSP (a word it does not
              define): BLDG is read as the animal houses, its buildings. Any other word fails the read.
              One entry per kind: the kind OPERATION as written ("POULTRY (BROILERS)"), the count DSGNCNT_N as the
              layer gives it (a double). The label is DESIGN, "Design count": the alias is the bare field name
              DSGNCNT_N, and the words are that name read out (DSGN CNT, design count; the layer pairs it with
              DSGNCNT_T, the same count as text). It is the number the operation is designed for, not a count of
              animals present.
              The layer writes the operation's design count on every structure row of a permit, the same number on
              each (2026-12-23: all 16 permits with two building rows carry one count on both; 22,596 manure-field
              and 1,139 burial rows carry their permit's building count; one building row's text reads "102000 IN 3
              BARNS"), so a kind's rows are never added. Where every permit number of the record gives a kind one and
              the same count, that is one entry, however many rows repeat it. Otherwise (a site whose permits give a
              kind different counts, as an older permit and the one in effect do at 2 sites on 2026-12-23, or a site
              where one permit gives the kind no count), each permit that gives the kind one count has its own
              entry, labelled "Design count, permit <number>". A permit whose rows give a kind two counts adds no
              entry for it (counted; none on 2026-12-23). A row with no count, or a count of zero (the layer's text
              for most of those is "NO ANIMALS"), adds no entry and is counted. Rows of other structures (manure
              utilization areas, burial sites, MSP) give no entry. A row whose permit no published record holds (a
              withheld site, a permit left out above, or no permit number) is counted only. Entries are in order of
              kind, then permit number.
  family      from the record's type words (FAMILY_OF_TYPE); "Other Than Swine", the animal facility size bands,
              "Stockyard" and "Miscellaneous" name no kind: not stated.
  norm.class_as_listed  none (the layer names no federal class).

Rows left out (counted by reason in the index)
  - The permits of the program's other kinds, which are not feeding operations: every row of the categories
    "WTR-Agricultural Applier/Broker", "WTR-Agricultural Integrator" and "WTR-Agricultural Waste Handling", and rows
    of the facility categories whose type is a manure broker, a land applier, a composting facility or composter, a
    stacking shed, an agricultural wastewater facility (fruit packing among them) or an agricultural waste handling
    facility (NOT_OPERATION). A category or type the reader does not know fails the read.
  - A row whose permit number does not match KEY: not published, counted as "key outside its pattern", its number
    never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  PrmtPrmt (the permittee: an owner's own name on many rows), PrmtPrmturl beyond its site id (an HTML link into the
  agency's permitting system, whose address is not documented as public), PrmtRefProgramAreaDescr (one value),
  SiteRefDistrtCode (the agency's regional office), AgFacPrmtSummary and the Dtls columns (staff summaries and
  details: barns, manure type, the integrator company, mortality disposal, growing area), OBJECTID. The owner column
  is never asked for: the read names the columns it uses (out_fields), and a row that holds another column fails
  the read.
  Layer 28: only OBJECTID and FACILITY_COLUMNS (NPDES, STRUCTURE, OPERATION, DSGNCNT_N) are asked for. FACILITY (a
  facility name, often a person's), APPLICATOR (a land applicator), COMMENTS, the editors' user names and dates,
  GROUP_, STATUS (letters the layer does not define), DSGNCNT_T, CNT_YEAR, CAFO_SIZE, the field and crop columns,
  the county and watershed columns and the point are never asked for. An OPERATION cell that reads as a telephone
  number or an e-mail address is left blank and counted with the other blanked cells.
"""
from __future__ import annotations

import math
import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_cells, blank_contact_groups, bounded_int, check_columns, epoch_date,
                             oid_field)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "sc-des-livestock"
STATE = "SC"
VERSION = 4          # 4: animals, the design counts of layer 28's animal houses
                     # 3: the record's type from the versions in force (else the deciding version) only
                     # 2: one operation a site; a contact cell blanked after the site's rows are compared
LAYER = "https://gis.des.sc.gov/gisserver/rest/services/water/Water_Permits/MapServer/17"
FACILITIES = "https://gis.des.sc.gov/gisserver/rest/services/water/Water_Permits/MapServer/28"
WHERE = "1=1"
KEY = re.compile(r"ND\d{7}")          # ND0012345 form: every permit number read 2026-12-22
# the link's one form on every row read 2026-12-22; its siteId is the site's key
SITE_LINK = re.compile(r'<a href="https://epermitting\.des\.sc\.gov/int/ncore/site/permits/edit/-?\d{1,19}/detail'
                       r'\?siteId=(-?[1-9]\d{0,18})">Download</a>')
STATUS = {"In Effect": "in_force", "Extended": "in_force", "Termination in Process": "in_force",
          "Stayed": "not_stated", "In Process": "not_stated",
          "Closed": "not_in_force", "Terminated": "not_in_force", "Superseded": "not_in_force",
          "Not Issued": "not_in_force", "Expired": "not_in_force", "Expired (Inactive)": "not_in_force",
          "Issued (Not In Effect)": "not_in_force"}
PRECEDENCE = {"in_force": 0, "not_stated": 1, "not_in_force": 2}
FACILITY_CATEGORIES = {"WTR-Agricultural Facility (Non-Swine)", "WTR-Agricultural Facility (Swine)"}
OTHER_CATEGORIES = {"WTR-Agricultural Applier/Broker": "manure broker or land applier",
                    "WTR-Agricultural Integrator": "integrator",
                    "WTR-Agricultural Waste Handling": "waste handling"}
NOT_OPERATION = {"Manure Broker": "manure broker or land applier", "Land Applier": "manure broker or land applier",
                 "Composting Facility": "composting", "Composter": "composting", "Stacking Shed": "stacking shed",
                 "Agricultural Wastewater Facility": "agricultural wastewater",
                 "Agricultural Waste Handling Facility": "waste handling"}
FAMILY_OF_TYPE = {
    "Poultry": "poultry", "Turkey": "poultry", "Pigeon Quail": "other", "Dairy": "cattle", "Beef": "cattle",
    "Horse": "other",
    "Small Swine Facility - less than 500,000 lbs NPLW": "swine",
    "Large Swine Facility - 500,000 lbs or more, less than 1,000,000 lbs NPLW": "swine",
    "X-Large Swine Facility - 1,000,000 lbs or more NPLW": "swine",
    "Other Than Swine": None, "Wet Other Than Swine": None, "Stockyard": None, "Miscellaneous": None,
    "Small Animal Facility - less than 500,000 lbs NPLW": None,
    "Large Animal Facility - 500,000 lbs or more, less than 1,000,000 lbs NPLW": None,
    "X-Large Animal Facility - 1,000,000 lbs or more NPLW": None,
}
DATES = (("PrmtIssueDate", "Issue date"), ("PrmtEfctvDate", "Effective date"), ("PrmtExprDate", "Expiration date"))
COLUMNS = {"PrmtPrmtNum": ("text", True), "PrmtPrmtTypeDescr": ("text", True), "PrmtRefPrmtCatgDescr": ("text", True),
           "PrmtRefPrmtStatDescr": ("text", True), "PrmtIssueDate": ("date", True), "PrmtEfctvDate": ("date", True),
           "PrmtExprDate": ("date", True), "SiteName": ("text", True), "SiteAddr": ("text", True),
           "SiteLatitude": ("number", True), "SiteLongitude": ("number", True), "SiteCnty": ("text", True),
           "PrmtPrmturl": ("text", True)}
SITE = ("SiteName", "SiteAddr", "SiteCnty", "SiteLatitude", "SiteLongitude")
# layer 28: the columns asked for (with the object id), and what each structure word gives
FACILITY_COLUMNS = {"NPDES": ("text", True), "STRUCTURE": ("text", True), "OPERATION": ("text", True),
                    "DSGNCNT_N": ("number", True)}
STRUCTURES = {"BLDG": True, "BURIAL": False, "MUA": False, "MSP": False}     # True: an animal house, its count read
DESIGN = "Design count"
NO_PERMIT = "facility rows of a permit no published operation holds"
NO_COUNT = "animal-house rows with no design count"
DISAGREE = "design counts left out: one permit's rows give a kind two counts"
WITH_COUNT = "operations with a design count"


def drop_reason(a: dict) -> str | None:
    """Why a row is not a feeding operation (its category or type), or None; an unknown word fails the read."""
    cat, kind = as_written(a["PrmtRefPrmtCatgDescr"]), as_written(a["PrmtPrmtTypeDescr"])
    if cat in OTHER_CATEGORIES:
        return OTHER_CATEGORIES[cat]
    if cat not in FACILITY_CATEGORIES:
        raise UnknownWord("category (PrmtRefPrmtCatgDescr)")
    if kind in NOT_OPERATION:
        return NOT_OPERATION[kind]
    if kind not in FAMILY_OF_TYPE:
        raise UnknownWord("type (PrmtPrmtTypeDescr)")
    return None


def _order(a: dict, oid: str) -> tuple:
    """The deciding version: in force first, then not stated, then the rest; latest issue, then effective date."""
    return (PRECEDENCE[STATUS[as_written(a["PrmtRefPrmtStatDescr"])]],
            -(a["PrmtIssueDate"] if a["PrmtIssueDate"] is not None else float("-inf")),
            -(a["PrmtEfctvDate"] if a["PrmtEfctvDate"] is not None else float("-inf")),
            -a[oid])


def site_id(link) -> str | None:
    """The site id in a row's permitting-system link, or None when the link is not of its fixed form."""
    m = SITE_LINK.fullmatch(link) if isinstance(link, str) else None
    return m.group(1) if m else None


def _count(v):
    """A design count above zero, as the layer gives it; else None (no count, zero, or no finite number)."""
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v <= 0:
        return None
    return v


def design_counts(facilities: list[dict], published: set) -> tuple[dict, dict]:
    """({permit number: {kind as written: {counts}}}, notes) from layer 28's animal-house rows of the published permit
    numbers. Every row's structure word is checked first: a word STRUCTURES does not hold fails the read."""
    for f in facilities:
        word = as_written(f["STRUCTURE"])
        if word is not None and word not in STRUCTURES:
            raise UnknownWord("structure (STRUCTURE)")
    counts, notes = {}, {NO_PERMIT: 0, NO_COUNT: 0}
    for f in facilities:
        number = as_written(f["NPDES"])
        if number not in published:
            notes[NO_PERMIT] += 1
            continue
        if not STRUCTURES.get(as_written(f["STRUCTURE"])):
            continue
        n = _count(f["DSGNCNT_N"])
        if n is None:
            notes[NO_COUNT] += 1
            continue
        counts.setdefault(number, {}).setdefault(as_written(f["OPERATION"]), set()).add(n)
    return counts, notes


def animals(numbers, counts: dict) -> tuple[list[dict], int]:
    """(entries, permit kinds left out) for a record's permit numbers: one entry per kind where every permit number of
    the record gives it one and the same count; else one per permit, labelled with its number, for each permit whose
    rows give the kind one count (a permit whose rows give it two counts adds none, and a permit with no count for
    the kind adds none and keeps the others under their own numbers). Never a sum."""
    numbers = set(numbers)
    by_kind = {}
    for number in sorted(numbers):
        for kind, found in counts.get(number, {}).items():
            by_kind.setdefault(kind, {})[number] = found
    out, left_out = [], 0
    for kind in sorted(by_kind, key=lambda k: (k is None, k or "")):
        one = {number: next(iter(found)) for number, found in by_kind[kind].items() if len(found) == 1}
        left_out += len(by_kind[kind]) - len(one)
        if set(one) == numbers and len(set(one.values())) == 1:
            out.append({"label": DESIGN, "kind": kind, "count": next(iter(one.values()))})
        else:
            out += [{"label": f"{DESIGN}, permit {number}", "kind": kind, "count": n}
                    for number, n in sorted(one.items())]
    return out, left_out


def record(site: str, rows: list[dict], oid: str, read_at: str, counts: dict | None = None) -> tuple[dict, int]:
    rows = sorted(rows, key=lambda a: _order(a, oid))
    first = rows[0]
    status = as_written(first["PrmtRefPrmtStatDescr"])
    # the record's type: the versions in force where the site has one, else the version that decides the status; a
    # type only another version carries (Not Issued, Closed, Superseded) stays on that version's own permit line
    if STATUS[status] == "in_force":
        deciding = [a for a in rows if STATUS[as_written(a["PrmtRefPrmtStatDescr"])] == "in_force"]
    else:
        deciding = [first]
    kinds = sorted({k for a in deciding if (k := as_written(a["PrmtPrmtTypeDescr"]))})
    lat, lon = first["SiteLatitude"], first["SiteLongitude"]
    has_point = lat is not None and lon is not None
    permits = []
    for a in rows:
        p = {"number": as_written(a["PrmtPrmtNum"]), "kind_as_written": as_written(a["PrmtRefPrmtCatgDescr"]),
             "type_as_written": as_written(a["PrmtPrmtTypeDescr"]),
             "status_as_written": as_written(a["PrmtRefPrmtStatDescr"]),
             "dates_as_written": {label: d for k, label in DATES if (d := epoch_date(a[k]))}}
        p = {k: x for k, x in p.items() if x not in (None, {})}
        if p not in permits:
            permits.append(p)
    entries, left_out = animals([p["number"] for p in permits], counts or {})
    return operation(
        SOURCE_ID, site, STATE,
        name_as_written=first["SiteName"], address_as_written=first["SiteAddr"],
        address_basis="location" if as_written(first["SiteAddr"]) else None,
        county_as_written=first["SiteCnty"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="site" if has_point else "none",
        type_as_written=kinds[0] if len(kinds) == 1 else None,
        types_as_written=kinds if len(kinds) > 1 else None, animals_as_written=entries,
        permits=permits, status_as_written=status, read_at=read_at,
        norm={"family": family_of({FAMILY_OF_TYPE[k] for k in kinds}), "status": STATUS[status],
              "class_as_listed": None}), left_out


def build(rows: list[dict], read_at: str, oid: str = "OBJECTID", facilities: list[dict] | None = None,
          facility_oid: str = "OBJECTID") -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld site ids) from layer 17's rows and layer 28's (facilities; none:
    no animals); independent of row order."""
    check_columns(rows, {**COLUMNS, oid: ("int", False)})
    facilities = list(facilities or [])
    check_columns(facilities, {**FACILITY_COLUMNS, facility_oid: ("int", False)})
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["PrmtRefPrmtStatDescr"]) not in STATUS:
            raise UnknownWord("status (PrmtRefPrmtStatDescr)")
    groups, dropped, sites_of, unsited = {}, {}, {}, set()
    for a in rows:
        if not KEY.fullmatch(a["PrmtPrmtNum"] or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        why = drop_reason(a)
        if why:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        site = site_id(a["PrmtPrmturl"])
        if site is None:
            dropped["no site id in the permit link"] = dropped.get("no site id in the permit link", 0) + 1
            unsited.add(a["PrmtPrmtNum"])
            continue
        groups.setdefault(site, []).append(a)
        sites_of.setdefault(a["PrmtPrmtNum"], set()).add(site)
    split = {k for k, rs in groups.items()
             if any(a["PrmtPrmtNum"] in unsited or len(sites_of[a["PrmtPrmtNum"]]) > 1 for a in rs)}
    differ = {k for k, rs in groups.items()
              if k not in split and len({tuple(as_written(x[c]) for c in SITE) for x in rs}) > 1}
    withheld = sorted(split | differ, key=int)
    # a site's rows are compared (differ) as the layer gives them; only the published sites' cells are then blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in split and k not in differ},
                                         [c for c, (kind, _n) in COLUMNS.items() if kind == "text"],
                                         keep=("PrmtPrmtNum", "PrmtPrmturl"))
    published = {a["PrmtPrmtNum"] for rs in kept.values() for a in rs}
    facilities, blanked_kinds = blank_contact_cells(facilities, ["OPERATION"])
    counts, facility_notes = design_counts(facilities, published)
    made = [record(k, rs, oid, read_at, counts) for k, rs in kept.items()]
    out = [r for r, _n in made]
    if split:
        dropped["rows of a site whose permit number also stands elsewhere"] = sum(len(groups[k]) for k in split)
    if differ:
        dropped["rows of one site that disagree on the site"] = sum(len(groups[k]) for k in differ)
    notes = {CONTACT_NOTE: blanked + blanked_kinds,
             "permit versions folded into another row's operation": sum(len(rs) - 1 for k, rs in groups.items()
                                                                       if k not in withheld),
             "sites holding more than one permit number": sum(1 for r in out
                                                              if len({p["number"] for p in r["permits"]}) > 1),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             WITH_COUNT: sum(1 for r in out if r["animals_as_written"]),
             DISAGREE: sum(n for _r, n in made), **facility_notes}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    facilities = arcgis_layer(ctx, FACILITIES)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount"),
            "facility_order": oid_field(facilities),
            "facility_page": bounded_int(facilities.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    fcount = arcgis_count(ctx, FACILITIES, WHERE)
    facilities = arcgis_rows(ctx, FACILITIES, WHERE, probed["facility_order"], probed["facility_page"], fcount,
                             FACILITY_COLUMNS, tuple(FACILITY_COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed["order"], facilities, probed["facility_order"])
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
