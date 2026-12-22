"""California's confined animal facilities regulated by the Water Boards (CIWQS) -> data/build/operations/
ca-ciwqs-cafo.json.

Source (registry ca-ciwqs-cafo; public, no sign-in, no token)
  The State Water Resources Control Board's dataset "Surface Water - Water Quality Regulated Facility Information" on
  data.ca.gov (PACKAGE), resource "Confined Animal Facilities Regulated by the Water Boards" (RESOURCE): a CSV export
  of the California Integrated Water Quality System, one row per regulatory measure (a permit, order, enrollment
  under a general order, waiver or placeholder), rebuilt weekly under a new file name that carries its date
  (reg_meas_export_cafo_2026-12-15.csv on 2026-12-22, 4,856 rows, 2,687,241 bytes). The file's address and its
  last_modified are read from CKAN's package_show each run; the download redirects to signed storage.
  The times: CKAN writes last_modified without a zone ("2026-12-16T00:55:21.305199"). It is UTC: data.ca.gov's own
  search, whose date ranges are UTC (Solr, written with Z), finds the package by its zone-less metadata_modified read
  as UTC and not read as Pacific time (package_search fq=id:PACKAGE AND metadata_modified:[2026-12-16T00:56:44Z TO
  2026-12-16T00:56:46Z] -> 1, the same range eight hours later -> 0, read 2026-12-22; that metadata_modified,
  2026-12-16T00:56:45.384374, is written by the same server 84 seconds after the resource's last_modified). So
  source_updated is the last_modified whole, its fraction of a second kept, with its zone (updated():
  "2026-12-16T00:55:21.305199Z"); a value of another form is no time. The change probe compares that whole value, so
  two times that differ only in the fraction are a change (same_update); a state written before the zone was added
  holds the last_modified exactly as CKAN gives it, and compares with the probe's by the same value.
  The agency's page for a facility: the Water Boards' public "Facility At-A-Glance" report of CIWQS, opened by the
  facility's place id, which is the list's facility_id (FACILITY_PAGE + facility_id). The report is linked, with no
  sign-in, from waterboards.ca.gov/ciwqs/publicreports.html, and the facility names in CIWQS reports open it by this
  address form (read 2026-12-22; it opened the right facility for each of 20 facility ids checked that day).
  Field meanings: the dataset's "Wastewater Facilities Permits & Orders Data Dictionary" (PDF, same package, read
  2026-12-22): STATUS "Active" is applied when the measure is issued and further action is required of the
  discharger, "Historical" when it was in effect but expired, was rescinded or terminated; FACILITY ID is the system's
  identifier of the site covered by the measure; FACILITY_NAME, PLACE ADDRESS, PLACE CITY and PLACE COUNTY are the
  site's; LATITUDE and LONGITUDE are "of the site covered by the regulatory measure". The CAFO columns (cafo_type,
  cafo_subtype, cafo_population, animal_equivalent_units_aeu) and agency_name are not in the dictionary; they are
  carried as written.

A run: package_show (the change probe: an unchanged last_modified, reader version and last good read mean no
download), then the file (2 requests and a redirect; about 2.7 MB).

Record (operations/schema.py), one per facility_id with its measures folded under permits
  name facility_name; address place_address (address_basis location: the dictionary's site address); town
  place_city; county place_county; point latitude_decimal_degrees and longitude_decimal_degrees (point_basis site, by
  the dictionary); type cafo_type when every measure gives the same one, else none, with each type as written in
  types_as_written (each measure keeps its own under permits); animals each measure's cafo_subtype with its
  cafo_population where the population is above zero, as {label "Population", kind, count}: the kind is the subtype
  as written, the count the population as written. The label is the column's heading read as words: the CAFO
  columns are not in the data dictionary, and the resource's data store labels each column with its own name
  (datastore_search?resource_id=RESOURCE&limit=0 on data.ca.gov, read 2026-12-22: "cafo_population" labelled
  "cafo_population"); the population is the number. Animal units animal_equivalent_units_aeu.
  permits     each measure: number wdid, kind reg_measure_type, status, order_number, npdes_number_ca_number,
              reg_measure_id, and its dates under the dictionary's labels.
  status      the list gives a status per measure only, so the record carries no status as written
              (status_as_written null) and each measure keeps its own under permits. norm.status is the reader's
              roll-up: in force when any measure is "Active", else not in force ("Historical"); another word fails
              the read. A facility whose only Active measure is an "Unregulated" placeholder counts as in force, as
              Active measures do; the log counts them.
  record_url  FACILITY_PAGE with the facility_id (the Facility At-A-Glance report above).
  family      the families of the subtypes with a population above zero (FAMILY_OF_SUBTYPE); with none, the type
              word (Dairies cattle, Poultry poultry, Hogs swine, Other other; Feedlots and NA not stated).
  link_ids    ca_wdid: the measures' WDIDs.
  The export writes NA and NaN for a blank (BLANK): read as no value.

Checked before a row is mapped (fails the read): every column the reader uses is in the header; every row has the
header's cells (operations.base.csv_rows); ids are digits, statuses and types are words the tables hold, coordinates,
populations and animal units are decimal numbers, dates are YYYY-MM-DD, each or a blank. The measures of one facility
are one operation only when they agree on the facility's name, address, town, county, point and animal units, and
a measure listed twice is the same word for word; a facility whose measures disagree is not published: counted, and
named in the log by facility id. A measure with no type (NA or blank) does not contradict one with a type: the
record's type is the one type given. Dates are the source's text, kept as written; nothing is computed from them, so
they are checked for their form only. The key: facility_id must match KEY; a row whose key does not is not published,
counted as "key outside its pattern", and its key is never logged.

Rows left out (counted by reason in the index)
  A measure whose facility_id is blank (NA): no facility, name, place or point (52 rows, 19 Active, on 2026-12-22).

Fields not kept, and why
  agency_name and agency_type (the operator: a person's own name on 1,148 rows, "Privately-Individual"), fee_code,
  facility_waste_type and _2, the amendment and rescission columns, adoption-review columns not in the file, program
  and program_category, region and facility_region, individual_general, approved_cnty_reg_prog, onsite,
  quality_assurance, sic_code_1 and sic_desc_1, reg_measure_title and reg_measure_description (staff titles and notes),
  place_zip, place_type: office and billing fields, the operator, and staff text, not the operation's own fields.
"""
from __future__ import annotations

import re

from operations.base import ReadError, ReadResult, UnknownWord, ckan_resource, csv_rows, fetch
from operations.schema import as_written, family_of, operation

SOURCE_ID = "ca-ciwqs-cafo"
STATE = "CA"
VERSION = 4
API = "https://data.ca.gov/api/3/action"
PACKAGE = "449407ec-22a5-412b-b934-2cc01481bb06"
RESOURCE = "c16335af-f2dc-41e6-a429-f19edba5b957"
NEEDED = ("reg_measure_id", "reg_measure_type", "status", "facility_id", "facility_name", "place_address",
          "place_city", "place_county", "latitude_decimal_degrees", "longitude_decimal_degrees", "cafo_type",
          "cafo_subtype", "cafo_population", "wdid", "order_number", "npdes_number_ca_number",
          "animal_equivalent_units_aeu", "effective_date", "expiration_review_date", "termination_date",
          "adoption_date")
DIGITS = re.compile(r"\d+")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FACILITY = ("facility_name", "place_address", "place_city", "place_county", "latitude_decimal_degrees",
            "longitude_decimal_degrees", "animal_equivalent_units_aeu")
KEY = re.compile(r"[1-9]\d{5,6}")      # facility_id: six digits on every row with a facility (2026-12-15 export)
BLANK = {"NA", "NaN"}
# CIWQS "Facility At-A-Glance" by place id (= facility_id): the module docstring
FACILITY_PAGE = ("https://ciwqs.waterboards.ca.gov/ciwqs/readOnly/CiwqsReportServlet"
                 "?inCommand=drilldown&reportName=facilityAtAGlance&placeID=")
# CKAN's last_modified: UTC written without a zone (module docstring), a fraction of a second or not
CKAN_TIME = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?)(?:Z|\+00:00)?")
POPULATION_LABEL = "Population"        # cafo_population read as words (module docstring)
STATUS = {"Active": "in_force", "Historical": "not_in_force"}
DATES = (("effective_date", "Effective Date"), ("expiration_review_date", "Expiration Date or Review Date"),
         ("termination_date", "Termination Date"), ("adoption_date", "Adoption/Issuance Date"))
TYPE_FAMILY = {"Dairies": "cattle", "Poultry": "poultry", "Hogs": "swine", "Other": "other", "Feedlots": None}
FAMILY_OF_SUBTYPE = {
    "Mature dairy cattle": "cattle", "Heifers (non dairy affiliated)": "cattle", "Calf feedlots": "cattle",
    "Cattle or cow/calf pairs": "cattle", "Veal calves": "cattle",
    "Non-layers (other than liquid manure system)": "poultry", "Layers (other than liquid manure system)": "poultry",
    "Layers or Broilers (liquid manure system)": "poultry", "Turkeys": "poultry",
    "Ducks (other than liquid manure system)": "poultry", "Ducks (liquid manure system)": "poultry",
    "Swine (> 55 pounds)": "swine", "Swine (< 55 pounds)": "swine",
    "Horses": "other", "Goat Dairies": "other", "Sheep or Lambs": "other",
    "Finishing Yards/Auction Yards": None,
}


def v(row: dict, k: str):
    x = as_written(row.get(k))
    return None if x in BLANK else x


def _number(s):
    """A decimal number the row check has already matched (NUMBER), or None for a blank."""
    return float(s) if s is not None else None


def check_row(r: dict) -> None:
    """The row check of the module docstring."""
    def bad(why):
        raise ReadError("columns", why)
    if not DIGITS.fullmatch(r["reg_measure_id"].strip()):
        bad("a reg_measure_id is not digits")
    if v(r, "status") not in STATUS:
        raise UnknownWord("status")
    if v(r, "cafo_type") is not None and v(r, "cafo_type") not in TYPE_FAMILY:
        raise UnknownWord("type (cafo_type)")
    for k in ("latitude_decimal_degrees", "longitude_decimal_degrees", "cafo_population", "animal_equivalent_units_aeu"):
        if v(r, k) is not None and not NUMBER.fullmatch(v(r, k)):
            bad("a number column holds something else")
    if (v(r, "latitude_decimal_degrees") is None) != (v(r, "longitude_decimal_degrees") is None):
        bad("a row has one coordinate without the other")
    for k, _label in DATES:
        if v(r, k) is not None and not DATE.fullmatch(v(r, k)):
            bad("a date column holds something else")


def record(rows: list[dict], read_at: str, source_updated: str | None) -> dict:
    rows = sorted(rows, key=lambda r: (r.get("reg_measure_id") or ""))
    statuses = [v(r, "status") for r in rows]
    status = "Active" if "Active" in statuses else "Historical"
    first = rows[0]
    kinds = sorted({v(r, "cafo_type") for r in rows} - {None})
    animals, fams = [], set()
    for r in rows:
        sub, pop = v(r, "cafo_subtype"), v(r, "cafo_population")
        n = _number(pop)
        if sub and n and n > 0:
            if sub not in FAMILY_OF_SUBTYPE:
                raise UnknownWord("animal kind (cafo_subtype)")
            a = {"label": POPULATION_LABEL, "kind": sub, "count": pop}
            if a not in animals:
                animals.append(a)
            fams.add(FAMILY_OF_SUBTYPE[sub])
    fams.discard(None)
    if not fams:
        fams = {TYPE_FAMILY[k] for k in kinds} - {None}
    lat, lon = _number(v(first, "latitude_decimal_degrees")), _number(v(first, "longitude_decimal_degrees"))
    has_point = lat is not None and lon is not None
    wdids = sorted({w for r in rows if (w := v(r, "wdid"))})
    permits = []
    for r in rows:
        p = {"number": v(r, "wdid"), "type_as_written": v(r, "cafo_type"), "kind_as_written": v(r, "reg_measure_type"), "status_as_written": v(r, "status"),
             "measure_id": v(r, "reg_measure_id"), "order_number_as_written": v(r, "order_number"),
             "npdes_number_as_written": v(r, "npdes_number_ca_number"),
             "dates_as_written": {label: d for k, label in DATES if (d := v(r, k))}}
        permits.append({k: x for k, x in p.items() if x not in (None, {})})
    aeu = {x for r in rows if (x := v(r, "animal_equivalent_units_aeu"))}
    key = as_written(first["facility_id"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=v(first, "facility_name"), address_as_written=v(first, "place_address"),
        address_basis="location" if v(first, "place_address") else None,
        town_as_written=v(first, "place_city"), county_as_written=v(first, "place_county"),
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="site" if has_point else "none",
        animals_as_written=animals, animal_units_as_written=sorted(aeu)[0] if len(aeu) == 1 else None,
        type_as_written=kinds[0] if len(kinds) == 1 else None,
        types_as_written=kinds if len(kinds) > 1 else None, permits=permits, status_as_written=None,
        record_url=FACILITY_PAGE + key if KEY.fullmatch(key or "") else None,
        link_ids={"ca_wdid": wdids[0] if len(wdids) == 1 else wdids} if wdids else {},
        source_updated=source_updated, read_at=read_at,
        norm={"family": family_of(fams), "status": STATUS[status], "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld facility ids) from the file's rows; independent of row order."""
    source_updated = updated(source_updated)
    if rows and any(k not in rows[0] for k in NEEDED):
        raise ReadError("columns", "the file lacks a column the reader needs: a changed export")
    groups, dropped = {}, {}
    for r in rows:
        check_row(r)
        key = r["facility_id"]
        if key.strip() in BLANK or not key.strip():
            dropped["measure with no facility"] = dropped.get("measure with no facility", 0) + 1
            continue
        if not KEY.fullmatch(key):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(r)
    def disagree(rs):
        if len({tuple(v(r, f) for f in FACILITY) for r in rs}) > 1:
            return True
        by_measure = {}
        for r in rs:
            by_measure.setdefault(r["reg_measure_id"], set()).add(tuple(sorted(r.items())))
        return any(len(x) > 1 for x in by_measure.values())
    withheld = sorted(k for k, rs in groups.items() if disagree(rs))
    published_rows = sum(len(rs) for k, rs in groups.items() if k not in withheld)
    for k in groups:            # a measure listed twice, word for word, is one measure
        seen, uniq = set(), []
        for r in groups[k]:
            if r["reg_measure_id"] not in seen:
                seen.add(r["reg_measure_id"])
                uniq.append(r)
        groups[k] = uniq if k not in withheld else groups[k]
    if withheld:
        dropped["measures of a facility that disagree"] = sum(len(groups[k]) for k in withheld)
    out = [record(rs, read_at, source_updated) for k, rs in groups.items() if k not in withheld]
    only_placeholder = sum(1 for k, rs in groups.items() if k not in withheld
                           and any(v(r, "status") == "Active" for r in rs)
                           and all(v(r, "reg_measure_type") == "Unregulated" for r in rs if v(r, "status") == "Active"))
    notes = {"measures folded into facilities": published_rows - len(out),
             "in force by an Unregulated placeholder only": only_placeholder,
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def updated(v) -> str | None:
    """CKAN's last_modified whole, with its fraction of a second, as a UTC time with its zone
    ("2026-12-16T00:55:21.305199Z"); None for a value of another form."""
    m = CKAN_TIME.fullmatch(v) if isinstance(v, str) else None
    return f"{m.group(1)}Z" if m else None


def same_update(stored, probed) -> bool:
    """True when the last good read's time and the probe's are the same time by their whole value, fraction included;
    a time stored without its zone (as CKAN gives it) compares as the same UTC time. No time is never the same."""
    a, b = updated(stored), updated(probed)
    return a is not None and a == b


def probe(ctx) -> dict:
    res = ckan_resource(ctx, API, PACKAGE, RESOURCE)
    return {"source_updated": updated(res.get("last_modified")), "url": res["url"]}


def read(ctx, probed: dict) -> ReadResult:
    rows = csv_rows(fetch(ctx, probed["url"], redirects=True))
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=len(rows), rows_read=len(rows),
                      source_updated=updated(probed.get("source_updated")), dropped=dropped, notes=notes,
                      withheld=withheld)
