"""Ohio EPA's concentrated animal feeding operations with federal discharge permits (a map layer) ->
data/build/operations/oh-epa-cafo.json.

Source (registry oh-epa-cafo; public, no sign-in, no token)
  LAYER, "Concentrated Animal Feeding Operations (NPDES Permits)", layer 5 of Ohio EPA's SurfaceWater/NPDES service,
  whose description reads, among the programs Ohio EPA administers: "Concentrated Animal Feeding Operation -
  Livestock operations meeting certain criteria may require an NPDES permit." (FeatureServer?f=json, read
  2026-12-22). The layer's own description is blank and its field aliases repeat the column names. maxRecordCount
  4,000; object-id field objectid; no editingInfo (no data date, so no change probe: read whole each week). The
  layer holds the CAFO permits Ohio EPA issues under the federal program only; the Ohio Department of Agriculture's
  permits to install and operate are not in it.

A run: the layer's description, the count, then one page (3 requests; about 20 KB on 2026-12-22: 19 rows). The page
asks for the columns the record uses only (OUT_FIELDS): the layer's contact person and telephone columns are never
fetched.

Status: permit_status by the fixed table STATUS: "ACTIVE" in force; another word fails the read. All 19 rows were
ACTIVE on 2026-12-22, 12 of them with an expiration date already passed: the status is the layer's own column, as
written. lists_only_current is not declared (the layer does not say it holds current permits alone).

Record (operations/schema.py)
  source_key  the permit's base number: ohio_epa_no before its "*" (4IK00018 of 4IK00018*DD; the letters after "*"
              mark the permit's issue, and the permit document linked in plink is named by the base number). KEY.
              The rows of one base number are versions of one permit: the record takes its name, place,
              status and dates from the version in force (exactly one row ACTIVE), or from the only row; each
              version is kept as its own permit line with its own number, type, status and dates. Versions that
              disagree on the operation's name, county, address, town or point, or several versions in force, or
              several and none in force, withhold the permit (counted, named in the log by base number).
  name        facility_name (the layer's only name column, named for the facility).
  address     facility_addr with address_basis location (the column is named for the facility; an address that
              receives mail only is left out by operations.schema.without_po_box); town facility_city; county as
              written. A placeholder ("Unknown", "Address Unknown", "TBD", "N/A", "NA", "Not Available", "None") is
              no address and no town: null, counted.
  animals     none: the layer gives no animal type or count. fac_type_descrip is an industrial classification word
              ("Tannery: Rendering Plant" on every row read), not the animal: not kept.
  type        none (type_as_written null): the layer has no field for the operation's type. permit_type_descrip
              ("INDIVIDUAL": an individual permit, not a general one) is the permit's kind, kept on each permit line.
  permits     {number: ohio_epa_no as written, kind_as_written: permit_type_descrip as written, status_as_written,
              dates_as_written}: the column is Ohio EPA's permit number, so each entry is a permit.
  dates       "Effective date" (effective_date) and "Expiration date" (expiration_date), the layer's epoch
              milliseconds as UTC calendar dates (YYYY-MM-DD).
  point       facility_latitude and facility_longitude as given; ll_source (FAC_COORDS on every row) names where the
              point came from, and the layer does not define the code: point_basis not_stated, the word kept in
              point_words as written and counted.
  record_url  plink, the permit document's address, where it is Ohio EPA's own permit PDF for that base number
              (PERMIT_PDF); five opened 2026-12-22, each the permit's own document with no sign-in. Any other link
              is not given (counted).
  norm        status by STATUS; family not_stated (no animal type); class none.
  link_ids    oh_permit: the base number; npdes_permit: us_epa_no where it has the federal form (OH and seven digits).

The key: a row whose ohio_epa_no does not have the form of NUMBER is not published, counted as "key outside its
pattern", and its key is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows that share a key are compared as the layer gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted
(operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  facility_contact_person and faciliy_phone (a contact person and a telephone number: never fetched); facility_state
  and facility_zip; fac_type_descrip (above); core_place_id, applicationid, permit_id (Ohio EPA's internal ids);
  ll_last_update (the date the point was last changed); fac_rating, permit_category, permit_type_ind (office
  classifications); district (the Ohio EPA district office); objectid.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, epoch_date, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "oh-epa-cafo"
STATE = "OH"
VERSION = 2                  # 2: the permit type is the permit line's kind, not the operation's type
LAYER = "https://geo.epa.ohio.gov/arcgis/rest/services/SurfaceWater/NPDES/FeatureServer/5"
WHERE = "1=1"
STATUS = {"ACTIVE": "in_force"}
NUMBER = re.compile(r"(\d[A-Z]{2}\d{5})\*[A-Z]{2}")          # 4IK00018*DD (all 19 read 2026-12-22)
NPDES = re.compile(r"OH\d{7}")
PERMIT_PDF = "https://epa.ohio.gov/static/Portals/35/permits/doc/{}.pdf"
PLACEHOLDER = re.compile(r"(?:address\s+)?unknown|tbd|n/?a|not\s+available|none", re.IGNORECASE)
POINT_WORDS = ("FAC_COORDS",)        # the layer's point source words seen; none is defined by Ohio EPA
DATES = (("effective_date", "Effective date"), ("expiration_date", "Expiration date"))
COLUMNS = {"ohio_epa_no": ("text", True), "us_epa_no": ("text", True), "facility_name": ("text", True),
           "county": ("text", True), "facility_addr": ("text", True), "facility_city": ("text", True),
           "permit_type_descrip": ("text", True), "permit_status": ("text", True),
           "effective_date": ("date", True), "expiration_date": ("date", True),
           "facility_latitude": ("number", True), "facility_longitude": ("number", True),
           "ll_source": ("text", True), "plink": ("text", True)}
OUT_FIELDS = tuple(COLUMNS)
# the operation's own fields: every version of one permit must give the same
PLACE = ("facility_name", "county", "facility_addr", "facility_city", "facility_latitude", "facility_longitude")
TEXT = ("facility_name", "county", "facility_addr", "facility_city", "permit_type_descrip", "ll_source", "plink",
        "us_epa_no")


def placeholder(v) -> bool:
    return isinstance(v, str) and bool(PLACEHOLDER.fullmatch(v.strip()))


def status_of(word: str | None) -> str:
    if word not in STATUS:
        raise UnknownWord("status (permit_status)")
    return STATUS[word]


def permit_line(a: dict) -> dict:
    dates = {label: d for k, label in DATES if (d := epoch_date(a[k]))}
    p = {"number": as_written(a["ohio_epa_no"]), "kind_as_written": as_written(a["permit_type_descrip"]),
         "status_as_written": as_written(a["permit_status"]), "dates_as_written": dates}
    return {k: v for k, v in p.items() if v}


def record(base: str, rows: list[dict], read_at: str) -> dict:
    """The record of one permit from its versions; the version in force (or the only one) gives its fields."""
    live = [a for a in rows if status_of(as_written(a["permit_status"])) == "in_force"]
    a = live[0] if live else rows[0]
    lat, lon = a["facility_latitude"], a["facility_longitude"]
    has_point = lat is not None and lon is not None
    address = None if placeholder(a["facility_addr"]) else as_written(a["facility_addr"])
    town = None if placeholder(a["facility_city"]) else as_written(a["facility_city"])
    npdes = as_written(a["us_epa_no"])
    url = as_written(a["plink"])
    links = {"oh_permit": base}
    if npdes and NPDES.fullmatch(npdes):
        links["npdes_permit"] = npdes
    versions = sorted(rows, key=lambda x: as_written(x["ohio_epa_no"]))
    return operation(
        SOURCE_ID, base, STATE,
        name_as_written=a["facility_name"], address_as_written=address,
        address_basis="location" if address else None, town_as_written=town, county_as_written=a["county"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        point_words=a["ll_source"] if has_point else None,
        type_as_written=None, permits=[permit_line(x) for x in versions],
        status_as_written=a["permit_status"],
        dates_as_written={label: d for k, label in DATES if (d := epoch_date(a[k]))},
        record_url=url if url == PERMIT_PDF.format(base) else None,
        link_ids=links, read_at=read_at,
        norm={"family": "not_stated", "status": status_of(as_written(a["permit_status"])), "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the layer's rows; independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        status_of(as_written(a["permit_status"]))
    groups, dropped = {}, {}
    for a in rows:
        m = NUMBER.fullmatch(as_written(a["ohio_epa_no"]) or "")
        if not m:
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(m.group(1), []).append(a)

    def bad(rs):
        if len({tuple(as_written(x[c]) if isinstance(x[c], str) else x[c] for c in PLACE) for x in rs}) > 1:
            return True
        if len({as_written(x["ohio_epa_no"]) for x in rs}) < len(rs):
            return True                         # one version twice
        live = sum(1 for x in rs if STATUS[as_written(x["permit_status"])] == "in_force")
        return len(rs) > 1 and live != 1

    withheld = sorted(k for k, rs in groups.items() if bad(rs))
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs, read_at) for k, rs in sorted(kept.items())]
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    with_point = [r for r in out if r["lat"] is not None]
    notes = {CONTACT_NOTE: blanked,
             "older versions kept as permit lines": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": len(out) - len(with_point),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "point source words the agency does not define": sum(1 for r in with_point if r["point_words"]),
             "point source words outside the reader's table": sum(
                 1 for r in with_point if r["point_words"] and r["point_words"] not in POINT_WORDS),
             "addresses or towns that are placeholders": sum(
                 1 for rs in kept.values() for c in ("facility_addr", "facility_city") if placeholder(rs[0][c])),
             "permit links not given (not the permit's own document)": sum(
                 1 for r in out if r["record_url"] is None)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, OUT_FIELDS)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
