"""Nebraska's livestock waste control facilities (DWEE's facility locations layer) -> data/build/operations/
ne-dwee-lwc.json.

Source (registry ne-dwee-lwc; public, no sign-in, no token)
  LAYER, layer 0 "LWC_Facility_Locations" of the service "NDEE_LWC_Facility_Locations" on the state's GIS catalog
  (giscat.ne.gov): the Nebraska Department of Water, Energy, and Environment's livestock waste control facilities.
  The layer's description (LAYER?f=json, read 2026-12-22) gives each field's name and type, no aliases beyond the
  names and no definitions; its description and copyright are blank; maxRecordCount 2,000; no editingInfo (a
  MapServer: no data date, so no change probe; read weekly). Its object-id field is OID. 14,381 rows on 2026-12-22.

FACILITIES, layer 0 "Facilities" of the department's feature service FacilitiesExternal (dweegis.nebraska.gov), the
  data behind the department's Facilities Map: one row per facility and program. Its description and copyright are
  blank (FACILITIES?f=json, read 2026-12-23); its fields carry aliases in words ("Facility ID", "Program", "Program
  ID", "Program Status", "Program Interests"); no field has a domain; maxRecordCount 2,000; no editingInfo. Its
  FacilityID is the LWC layer's FACILITY_ID. Only the rows of the livestock waste control program are asked for
  (FAC_WHERE: Program 'LWC', the service's own value; 17,446 of its 160,328 rows on 2026-12-23) and only FAC_COLUMNS:
  never the service's facility name, address, city, state, ZIP code, county, location description or directions,
  point or location source, and never a row of its other programs (air, water, waste and the rest).

A run: the LWC layer's description, its count and its pages (10 requests on 2026-12-22); then the service's
description, its count of LWC rows and their pages (11 requests on 2026-12-23). The LWC layer is read first and whole,
and its rows are checked and mapped before the service is asked for anything. A count that differs from the rows read
fails the read, on either. A failure of the service fails the read as a failure of the LWC layer does, and the last
good read stays: no read is kept without the service's part, as for the readers that take a second layer of the
same agency (operations/agency_points.py, Kentucky and Mississippi).

Record (operations/schema.py), one per LWC row
  source_key  FACILITY_ID, the department's facility number (a whole number; each appears once). Rows that share a
              number are one operation only when they agree on every column the record uses; else none is published
              (counted, and named in the log by number).
  name FACILITY_NAME; address FACILITY_ADDRESS (address_basis location: the layer labels it the facility's
              address); town FACILITY_CITY; county COUNTY.
  point       LATITUDE and LONGITUDE as given in the attributes; point_basis not_stated: the layer's description is
              blank and defines no field, and its name ("Facility Locations") does not say what a point marks. DDLat
              and DDLon, blank on every row read, are not used. The service's own point is never used.
  class       CLASSIFICATION as written (the layer pads it with trailing blanks, trimmed): Large, Medium, Small and
              Class I to Class IV on 2026-12-22; the layer does not define them, so they are carried as words, kept
              once, as norm.class_as_listed.
  status      ACTIVITY_STATUS: Active in force, Inactive not in force; any other word fails the read, on any row,
              a row whose key is set aside included. The service's program status never changes the record's status.
  permits     from the service's LWC rows of the facility id (join): one entry per distinct ProgramID as written
              (trailing blanks trimmed) that has the federal permit number's form (NPDES), sorted: number the
              ProgramID; kind_as_written the row's Program value as written ("LWC": the field has no domain, and
              neither the service nor the department's pages read spell the code out beside it, so it is kept as
              written); status_as_written the ProgramStatus as written (Active and Inactive on 2026-12-23).
  ids         every other ProgramID with a digit, sorted, under the field's alias, "Program ID" (ID_LABEL, checked in
              the service's description on every read with the interests label: interests_label_ok): an id of the
              department's program and no permit's number (the department names no permit for it), so
              ids_as_written {label, number, kind_as_written "LWC", status_as_written}, never a permit entry (the
              read of 2026-12-25: 16,356 program id entries on 14,381 records, 2,820 of them federal permit numbers
              on 2,592 records and 13,536 ids of forms such as "14-026", "9-001" and "14-1017" on 13,503 records).
              For both: rows of one program id that disagree on the status give that entry no status (counted). A
              ProgramID that holds no digit is a word in the number's place, not a number ("NPDES GENERAL PERMIT",
              "GENERAL OPEN LOT", "NOTIFICATIONS": 977 of the 17,446 rows on 2026-12-23): it gives no entry
              (counted). A row with no ProgramID gives none either.
  link_ids    npdes_permit: the program ids in the federal form (NPDES: NE0 or NEG and six digits), one as text,
              several as a sorted list.
  animals     the service's ProgramInterests ("Program Interests", the field's alias), a free-text field of the
              department's: beside kinds of animal it holds permit notes ("NPDES - Exempt"), states of a site ("Never
              Built"), sizes, cross-references to other facility ids and people's names. A value is an animal entry
              only when it names animals and nothing else (animal_kind: no digit; only letters, blanks and the
              characters & , / ; - . ; every word one of ANIMAL_WORDS, KIND_WORDS or "and" or "or", "W." only
              before "Pigs"; at least one of ANIMAL_WORDS: "Feeder" or "Nursery" alone names no animal); any other
              value is left out and counted. The department joins kinds with "&", "and", commas, slashes, semicolons
              and hyphens alike (no one separator), so a value is never split: each is one entry {label "Program
              Interests", kind the value as written, count null} (the field gives a kind and never a number). One
              entry per kind of the facility's LWC rows, kinds that differ only in letter case or blanks being one
              (the first in sorted order is kept), sorted. The label is the field's alias, checked in the service's
              description on every read (interests_label_ok): another alias fails the read. The record's family
              stays not stated.
  record_url  none: the service's document link (AllFacilityDocuments, the department's public access viewer, keyed
              by facility id) answered three real ids on 2026-12-23 with the viewer's script shell only, the same
              2,802-byte page for each, naming no facility and no document.

Joining the service (join): every row the service answers must be of the program asked for (a row of another program
fails the read, as a column missing or retyped does); a row whose FacilityID is blank or outside the key's pattern is
counted and not used; rows of a facility id the list does not hold, or holds but does not publish (set aside or
withheld), are counted and not used. A value of the service that reads as a telephone number or an e-mail address
(operations.schema.reads_as_contact) is left out after the rows are compared, and counted: a permit whose number reads
so is left out whole. The log carries counts only (JOIN_NOTES), never an id, a name or a value.

The key: FACILITY_ID must be a whole number of one to nine digits; a row whose id is not is not published, counted as
"key outside its pattern", and its id is never logged.

Columns (COLUMNS, FAC_COLUMNS) are checked against each page's declared fields and on every row before it is mapped:
a missing column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  LWC layer: FACILITY_STATE (Nebraska on every row), FACILITY_ZIPCODE (the record keeps no ZIP code), DDLat and DDLon
  (blank), OID.
  Service: never asked for: FacilityName, Address, City, State, Zip, County (the LWC layer's own are the record's),
  NRD, NRDNumber, Section, Township, Range, Direction, Latitude, Longitude, LocationSource (the LWC layer's point is
  the record's), LocationDescription and LocationDirections (free text), and the three document links (record_url).
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer,
                             arcgis_rows, blank_contact_groups, bounded_int, check_columns, oid_field)
from operations.schema import as_written, operation, reads_as_contact

SOURCE_ID = "ne-dwee-lwc"
STATE = "NE"
VERSION = 4          # 4: a program id that is not a federal permit number is an id under the service's own label
                     #    ("Program ID", ids_as_written), never a permit entry
                     # 3: the program ids, their status and the animal kinds from the department's facilities service
                     # 2: point basis not stated; a contact cell blanked after the rows are compared
LAYER = "https://giscat.ne.gov/agencyext/rest/services/NDEE_LWC_Facility_Locations/MapServer/0"
WHERE = "1=1"
STATUS = {"Active": "in_force", "Inactive": "not_in_force"}
COLUMNS = {"FACILITY_ID": ("int", True), "FACILITY_NAME": ("text", True), "FACILITY_ADDRESS": ("text", True),
           "FACILITY_CITY": ("text", True), "COUNTY": ("text", True), "CLASSIFICATION": ("text", True),
           "ACTIVITY_STATUS": ("text", True), "LATITUDE": ("number", True), "LONGITUDE": ("number", True)}
KEY_MAX = 999_999_999

FACILITIES = "https://dweegis.nebraska.gov/weesr/rest/services/FacilitiesExternal/FeatureServer/0"
PROGRAM = "LWC"                                 # the service's Program value for the livestock waste control program
FAC_WHERE = f"Program = '{PROGRAM}'"
FAC_COLUMNS = {"FacilityID": ("int", True), "Program": ("text", True), "ProgramID": ("text", True),
               "ProgramStatus": ("text", True), "ProgramInterests": ("text", True)}
INTERESTS_LABEL = "Program Interests"           # the alias of ProgramInterests
ID_LABEL = "Program ID"                         # the alias of ProgramID
NPDES = re.compile(r"NE(?:0\d{6}|G\d{6})")      # a federal permit number: NE0123456, NEG012345 (2026-12-23)
# the words a ProgramInterests value may hold to be read as kinds of animal (animal_kind): ANIMAL_WORDS name animals
# (dairy and beef as the department writes them alone, for dairy and beef cattle); KIND_WORDS name a kind of them and
# are never read alone (feeder, weaned, nursery, laying; pairs as in "Cow/Calf Pairs"); "and" and "or" join them. "W."
# is read as weaned only before "Pigs" ("W. Pigs", "W.Pigs": the department's short form for weaned pigs)
ANIMAL_WORDS = frozenset("""
    cattle cow cows calf calves heifers steers bulls yearlings beef dairy
    swine hog hogs pig pigs sows boars
    poultry chicken chickens hens layers pullets broiler broilers turkey turkeys ducks pheasants
    horse horses sheep lambs ewes goat goats buffalo bison elk rabbits deer""".split())
KIND_WORDS = frozenset({"feeder", "weaned", "nursery", "laying", "pairs"})
JOINING_WORDS = frozenset({"and", "or"})
KIND_FORM = re.compile(r"[A-Za-z &,/;.\-]+")
WORD = re.compile(r"[A-Za-z]+")
WEANED_SHORT = re.compile(r"\bW\.\s*(?=Pigs\b)", re.IGNORECASE)
# the join's counts, in the pipeline's own words (the log carries counts only)
FAC_ROWS = "facilities service rows read (program LWC)"
FAC_MATCHED = "operations with a program row in the facilities service"
FAC_UNMATCHED = "operations without a program row in the facilities service"
FAC_OTHER_ID = "facilities service rows of a facility id not published from the list"
FAC_NO_ID = "facilities service rows with no facility id"
FAC_NO_PROGRAM_ID = "facilities service rows with no program id"
FAC_WORD_ID = "program ids that hold no digit (no permit kept)"
FAC_STATUS_DISAGREES = "program ids whose rows disagree on the status (no status kept)"
FAC_NOT_KINDS = "program interests that are not only animal kinds (left out)"
FAC_CONTACT = "facilities service values left out: they read as a telephone number or e-mail address"
FAC_NPDES = "operations with a federal permit number"
JOIN_NOTES = (FAC_ROWS, FAC_MATCHED, FAC_UNMATCHED, FAC_OTHER_ID, FAC_NO_ID, FAC_NO_PROGRAM_ID, FAC_WORD_ID,
              FAC_STATUS_DISAGREES, FAC_NOT_KINDS, FAC_CONTACT, FAC_NPDES)


def record(a: dict, read_at: str) -> dict:
    status = as_written(a["ACTIVITY_STATUS"])
    cls = as_written(a["CLASSIFICATION"])
    lat, lon = a["LATITUDE"], a["LONGITUDE"]
    has_point = lat is not None and lon is not None
    return operation(
        SOURCE_ID, str(a["FACILITY_ID"]), STATE,
        name_as_written=a["FACILITY_NAME"], address_as_written=a["FACILITY_ADDRESS"],
        address_basis="location" if as_written(a["FACILITY_ADDRESS"]) else None,
        town_as_written=a["FACILITY_CITY"], county_as_written=a["COUNTY"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        status_as_written=status, read_at=read_at,
        norm={"family": "not_stated", "status": STATUS[status], "class_as_listed": cls})


def key_ok(k) -> bool:
    """A facility number: a whole number of one to nine digits."""
    return isinstance(k, int) and not isinstance(k, bool) and 0 < k <= KEY_MAX


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld facility ids); independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["ACTIVITY_STATUS"]) not in STATUS:
            raise UnknownWord("status (ACTIVITY_STATUS)")
    groups, dropped = {}, {}
    for a in rows:
        k = a["FACILITY_ID"]
        if not key_ok(k):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(str(k), []).append(a)
    withheld = sorted((k for k, rs in groups.items()
                       if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1), key=int)
    # the rows of one facility id are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld},
                                         [c for c, (kind, _n) in COLUMNS.items() if kind == "text"])
    out = [record(rs[0], read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one facility id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for k, rs in groups.items()
                                                             if k not in withheld),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def animal_kind(value) -> bool:
    """True when a ProgramInterests value names animals and nothing else (module docstring: animals): only letters,
    blanks and & , / ; - . ; every word one of ANIMAL_WORDS, KIND_WORDS or JOINING_WORDS ("W." only before "Pigs");
    at least one of ANIMAL_WORDS."""
    if not isinstance(value, str) or not KIND_FORM.fullmatch(value):
        return False
    words = [w.lower() for w in WORD.findall(WEANED_SHORT.sub("weaned ", value))]
    return (all(w in ANIMAL_WORDS or w in KIND_WORDS or w in JOINING_WORDS for w in words)
            and any(w in ANIMAL_WORDS for w in words))


def interests_label_ok(info: dict) -> None:
    """The service's description gives ProgramInterests the alias the records carry as the animals' label
    (INTERESTS_LABEL) and ProgramID the alias they carry as the ids' label (ID_LABEL); another alias, or none, fails
    the read: a changed label is a code change."""
    aliases = {f.get("name"): f.get("alias") for f in info.get("fields") or [] if isinstance(f, dict)}
    if aliases.get("ProgramInterests") != INTERESTS_LABEL:
        raise ReadError("columns", "the facilities service's label for the program interests is not the one the "
                                   "reader carries")
    if aliases.get("ProgramID") != ID_LABEL:
        raise ReadError("columns", "the facilities service's label for the program ids is not the one the reader "
                                   "carries")


def _same_kind(v: str) -> str:
    return " ".join(v.split()).lower()


def join(records: list[dict], fac_rows: list[dict]) -> tuple[list[dict], dict]:
    """(the records, each with its LWC program ids (the federal permit numbers as permits, the others as ids), its
    federal numbers and its animal kinds from the service's rows; the join's counts by fixed word, JOIN_NOTES).
    Independent of row order; a record given is never changed."""
    check_columns(fac_rows, FAC_COLUMNS)
    if any(as_written(a["Program"]) != PROGRAM for a in fac_rows):
        raise ReadError("malformed", "the facilities service answered a row of another program")
    tally = dict.fromkeys(JOIN_NOTES, 0)
    tally[FAC_ROWS] = len(fac_rows)
    by_id: dict[str, list] = {}
    for a in fac_rows:
        if not key_ok(a["FacilityID"]):
            tally[FAC_NO_ID] += 1
            continue
        by_id.setdefault(str(a["FacilityID"]), []).append(a)
    keys = {r["source_key"] for r in records}
    tally[FAC_OTHER_ID] = sum(len(rs) for k, rs in by_id.items() if k not in keys)
    out = []
    for r in records:
        rows = by_id.get(r["source_key"], [])
        if not rows:
            tally[FAC_UNMATCHED] += 1
            out.append(r)
            continue
        tally[FAC_MATCHED] += 1
        # the rows of one program id are compared as the service gives them, before anything is left out
        statuses: dict[str, set] = {}
        for a in rows:
            pid = as_written(a["ProgramID"])
            if pid is None:
                tally[FAC_NO_PROGRAM_ID] += 1
                continue
            statuses.setdefault(pid, set()).add(as_written(a["ProgramStatus"]))
        permits, ids = [], []
        for pid in sorted(statuses):
            if reads_as_contact(pid):
                tally[FAC_CONTACT] += 1
                continue
            if not re.search(r"\d", pid):
                tally[FAC_WORD_ID] += 1
                continue
            words = statuses[pid]
            status = None
            if len(words) > 1:
                tally[FAC_STATUS_DISAGREES] += 1
            else:
                status = next(iter(words))
                if reads_as_contact(status):
                    tally[FAC_CONTACT] += 1
                    status = None
            if NPDES.fullmatch(pid):
                permits.append({"number": pid, "kind_as_written": PROGRAM, "status_as_written": status})
            else:
                ids.append({"label": ID_LABEL, "number": pid, "kind_as_written": PROGRAM,
                            **({"status_as_written": status} if status is not None else {})})
        kinds: dict[str, str] = {}
        for a in rows:
            v = as_written(a["ProgramInterests"])
            if v is None:
                continue
            if not animal_kind(v):
                tally[FAC_NOT_KINDS] += 1
                continue
            if reads_as_contact(v):
                tally[FAC_CONTACT] += 1
                continue
            k = _same_kind(v)
            kinds[k] = min(kinds.get(k, v), v)
        animals = [{"label": INTERESTS_LABEL, "kind": v, "count": None} for v in sorted(kinds.values())]
        federal = sorted(p["number"] for p in permits if NPDES.fullmatch(p["number"]))
        links = dict(r["link_ids"])
        if federal:
            links["npdes_permit"] = federal[0] if len(federal) == 1 else federal
            tally[FAC_NPDES] += 1
        out.append({**r, "permits": permits, "animals_as_written": animals, "link_ids": links,
                    **({"ids_as_written": ids} if ids else {})})
    return out, {k: n for k, n in tally.items() if n}


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    # the department's facilities service, once the LWC layer is read whole: its LWC rows' program ids and kinds
    info = arcgis_layer(ctx, FACILITIES)
    interests_label_ok(info)
    order, page = oid_field(info), bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")
    n = arcgis_count(ctx, FACILITIES, FAC_WHERE)
    fac_rows = arcgis_rows(ctx, FACILITIES, FAC_WHERE, order, page, n, FAC_COLUMNS, tuple(FAC_COLUMNS))
    records, tally = join(records, fac_rows)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped,
                      notes={**notes, **tally}, withheld=withheld)
