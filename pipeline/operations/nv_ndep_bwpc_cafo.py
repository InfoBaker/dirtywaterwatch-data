"""Nevada's concentrated animal feeding operation permits (NDEP's "BWPC Permits" map layer)
-> data/build/operations/nv-ndep-bwpc-cafo.json.

Source (registry nv-ndep-bwpc-cafo; public, no sign-in, no token)
  LAYER, layer 0 "BWPC Permits" of the hosted service BWPC_Permits_Copied on the Nevada Department of Conservation and
  Natural Resources' ArcGIS server, the Nevada Division of Environmental Protection's Bureau of Water Pollution
  Control (copyright text "NDEP, BWPC"). Its description (LAYER?f=json, read 2026-12-23): "This layer is updated
  nightly from the E-Permitting Oracle Database, plotted in WGS84, and reprojected into UTM". Every field's alias is its
  name in capitals; the layer defines no field. maxRecordCount 2,000; object-id field objectid. 593 rows of the bureau's
  permits of every kind on 2026-12-23 (permitcategory Groundwater 471, Minor NPDES 104, Major NPDES 18).
  WHERE asks for the rows of feeding operations: the permit type NVCAFO ("New & Existing Concentrated Animal Feeding
  Operations (CAFOs) and Aquatic Animal Production facility") or a fee type that names a concentrated animal feeding
  operation (FEE_TYPES). 24 rows of 18 permit numbers on 2026-12-23: every NVCAFO row carries one of the two CAFO fee
  types, and the 14 state groundwater permit rows (NS numbers) carry them too. A search of the other rows' names for
  farm and animal words found ranches, farms and golf courses with reclaimed water, septage or domestic wastewater fee
  types, none a feeding operation.

A run: the layer's description (the probe), the count of WHERE and one page of its rows (3 requests on 2026-12-23,
about 0.05 MB). The layer's editingInfo (2026-10-07) is the service's own edit date, and its rows' own time stamps end
in September 2025 (the newest dts 2025-09-05): neither is stated as the list's date, so the reader gives none
(source_updated null) and reads the layer whole each run. Only the columns of COLUMNS are asked for.

Rows are permit terms: one row a term of a permit (a new permit, a renewal or a modification), each with its own
effective and expiration dates and status.

Record (operations/schema.py), one per permit number
  source_key  permit_number as written (KEY: NS or NV and seven digits). A row whose number does not match is not
              published, counted as "key outside its pattern", and its number is never logged.
  the latest row  the row of the latest effective date (permiteffdt); between rows of one effective date, the row of
              the latest dts (the layer's time stamp on each row; on 2026-12-23 it falls on or a few days before a
              term's start on new and renewal rows, and later on rows changed during the term). Rows still tied that
              differ in a column the record uses withhold the permit (not published, counted, named in the log by
              its number), so the record never depends on the order rows arrive in. A row with no effective date
              sorts before every dated row.
  name        facility_description of the latest row, as written: the operation's name (businessname, the permittee,
              is never asked for). county county; address facilitystreetaddress with address_basis location and
              town facilitycity (the facility's, by the layer's field names; billing and business addresses are never
              asked for). Rows of one permit that give more than one name or county are counted in the read's notes;
              the latest row's are kept (2026-12-23: NS2014502, whose latest term has two rows of two names; the
              row of the later dts, 2025-05-14, gives the name).
  point       latitude and longitude of the latest row as given; point_basis not_stated: the layer gives the pair
              with the facility's fields and does not say what it marks (no point_words). Rows of one permit that
              give more than one point are counted in the notes (2 on 2026-12-23).
  permits     one entry a term, the latest first: number permit_number; kind_as_written permitfeetype as written, the
              fee type, which names the permit's kind for every row ("PERMIT FOR A CONCENTRATED ANIMAL FEEDING
              OPERATION THAT DOES NOT DISCHARGE WASTEWATER", "DISCHARGE OF WASTEWATER FROM A CONCENTRATED ANIMAL
              FEEDING OPERATION"; the permit type's description, permittypedesc, gives the program only: "Groundwater
              Discharge" on every state groundwater permit and a category that also covers aquatic animal production
              on every NVCAFO one); status_as_written descriptivepermitstatus; dates_as_written {"Effective date",
              "Expiration date"}, the UTC dates of the layer's epoch milliseconds. Terms that read the same are one
              entry.
  status      descriptivepermitstatus of the latest row, the layer's own word, by the fixed table STATUS (2026-12-23:
              PERMIT ISSUED 23 rows, PERMIT TERMINATED 1):
                PERMIT ISSUED      in force
                PERMIT TERMINATED  not in force
              Any other word fails the read. The word is the layer's: it stays PERMIT ISSUED on permits whose term
              has ended (NS2016506 to NS2016509, whose terms ended in 2021, for example), and each term's expiration
              date is on its permit line beside it. No status is made from a date.
  link_ids    npdes_permit, the number, only for an NV number (the federal form, NV and seven digits: an NPDES
              permit). An NS number is a state groundwater permit and has no federal number.
  norm        family not_stated (the layer names no animal); status by STATUS; class none.
  type, animals, size, dates of the record, record_url  none (the layer gives no animal, type or size column and no
              address of a page for the permit; dates are on the permit lines).

Fee types (FEE_TYPES): the two CAFO words are read; "DISCHARGE FROM A FISH HATCHERY" on a row the permit type brings in
(an aquatic animal production facility, not a feeding operation; none on 2026-12-23) is not published, counted. Any
other fee type fails the read.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing
column, or one of another type, fails the read; maxRecordCount must be a whole number from 1 to 10,000.

Contact text: the rows of one permit are compared as the layer gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields never asked for: the permittee (businessname), the billing, business and facility contact fields (names,
telephone and fax numbers, e-mail, mailing and billing addresses), federaltaxid, amountdue, debtcollectionflag,
assignedtouser, and every other column not in COLUMNS. The read names its columns (out_fields), and a row that holds
another column fails the read.
"""
from __future__ import annotations

import re

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             blank_contact_groups, bounded_int, check_columns, epoch_date, oid_field)
from operations.schema import as_written, operation

SOURCE_ID = "nv-ndep-bwpc-cafo"
STATE = "NV"
VERSION = 1
LAYER = "https://arcgis.water.nv.gov/arcgis/rest/services/Hosted/BWPC_Permits_Copied/FeatureServer/0"
WHERE = "permittype='NVCAFO' OR permitfeetype LIKE '%ANIMAL FEEDING%'"
KEY = re.compile(r"N[SV]\d{7}")
FEDERAL = re.compile(r"NV\d{7}")
STATUS = {"PERMIT ISSUED": "in_force", "PERMIT TERMINATED": "not_in_force"}
# the fee types: True, a feeding operation's permit (read); a word, a row that is not a feeding operation (counted)
FEE_TYPES = {"PERMIT FOR A CONCENTRATED ANIMAL FEEDING OPERATION THAT DOES NOT DISCHARGE WASTEWATER": True,
             "DISCHARGE OF WASTEWATER FROM A CONCENTRATED ANIMAL FEEDING OPERATION": True,
             "DISCHARGE FROM A FISH HATCHERY": "fish hatchery (aquatic animal production)"}
DATES = (("permiteffdt", "Effective date"), ("permitexpdt", "Expiration date"))
COLUMNS = {"permit_number": ("text", True), "facility_description": ("text", True), "county": ("text", True),
           "facilitystreetaddress": ("text", True), "facilitycity": ("text", True),
           "latitude": ("number", True), "longitude": ("number", True), "permitfeetype": ("text", True),
           "descriptivepermitstatus": ("text", True), "permiteffdt": ("date", True), "permitexpdt": ("date", True),
           "dts": ("date", True)}
TEXT = ("facility_description", "county", "facilitystreetaddress", "facilitycity")
# the columns a record uses: rows of one permit tied on the latest dates are compared on these
USED = ("facility_description", "county", "facilitystreetaddress", "facilitycity", "latitude", "longitude",
        "permitfeetype", "descriptivepermitstatus", "permiteffdt", "permitexpdt")
NAMES_DIFFER = "permits whose rows give more than one name or county (the latest row's kept)"
POINTS_DIFFER = "permits whose rows give more than one point (the latest row's kept)"
TIED = "rows of permits whose latest rows tie and disagree"


def _latest_first(a: dict) -> tuple:
    """The sort key of a permit's rows, the latest first: the effective date, then dts (a missing value earliest)."""
    eff, dts = a["permiteffdt"], a["dts"]
    return (-(eff if eff is not None else float("-inf")), -(dts if dts is not None else float("-inf")))


def _tied(rows: list[dict]) -> bool:
    """True when the permit's latest rows (the first two by _latest_first) tie on both dates and differ in a column the
    record uses."""
    if len(rows) < 2 or _latest_first(rows[0]) != _latest_first(rows[1]):
        return False
    top = [a for a in rows if _latest_first(a) == _latest_first(rows[0])]
    return len({tuple(as_written(a[c]) for c in USED) for a in top}) > 1


def record(key: str, rows: list[dict], read_at: str) -> dict:
    rows = sorted(rows, key=_latest_first)
    first = rows[0]
    status = as_written(first["descriptivepermitstatus"])
    lat, lon = first["latitude"], first["longitude"]
    has_point = lat is not None and lon is not None
    permits = []
    for a in rows:
        p = {"number": key, "kind_as_written": as_written(a["permitfeetype"]),
             "status_as_written": as_written(a["descriptivepermitstatus"]),
             "dates_as_written": {label: d for k, label in DATES if (d := epoch_date(a[k]))}}
        p = {k: x for k, x in p.items() if x not in (None, {})}
        if p not in permits:
            permits.append(p)
    address = as_written(first["facilitystreetaddress"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=first["facility_description"], address_as_written=address,
        address_basis="location" if address else None, town_as_written=first["facilitycity"],
        county_as_written=first["county"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        permits=permits, status_as_written=status,
        link_ids={"npdes_permit": key} if FEDERAL.fullmatch(key) else {}, read_at=read_at,
        norm={"family": "not_stated", "status": STATUS[status], "class_as_listed": None})


def build(rows: list[dict], read_at: str, oid: str = "objectid") -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld permit numbers); independent of row order."""
    check_columns(rows, {**COLUMNS, oid: ("int", False)})
    for a in rows:              # every row's words and dates first: a row set aside below included
        if as_written(a["descriptivepermitstatus"]) not in STATUS:
            raise UnknownWord("status (descriptivepermitstatus)")
        if as_written(a["permitfeetype"]) not in FEE_TYPES:
            raise UnknownWord("fee type (permitfeetype)")
        for k, _label in DATES:
            epoch_date(a[k])
        epoch_date(a["dts"])
    groups, dropped = {}, {}
    for a in rows:
        why = FEE_TYPES[as_written(a["permitfeetype"])]
        if why is not True:
            dropped[why] = dropped.get(why, 0) + 1
            continue
        k = as_written(a["permit_number"])
        if not (k and KEY.fullmatch(k)):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(k, []).append(a)
    for k in groups:
        groups[k] = sorted(groups[k], key=lambda a: (_latest_first(a), a[oid]))
    withheld = sorted(k for k, rs in groups.items() if _tied(rs))
    # the rows of one permit are compared as the layer gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs, read_at) for k, rs in sorted(kept.items())]
    if withheld:
        dropped[TIED] = sum(len(groups[k]) for k in withheld)
    published = {k: groups[k] for k in kept}
    notes = {CONTACT_NOTE: blanked,
             "permit terms folded into another row's operation": sum(len(rs) - 1 for rs in published.values()),
             NAMES_DIFFER: sum(1 for rs in published.values()
                               if len({(as_written(a["facility_description"]), as_written(a["county"])) for a in rs}) > 1),
             POINTS_DIFFER: sum(1 for rs in published.values()
                                if len({(a["latitude"], a["longitude"]) for a in rs}) > 1),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "operations with a federal permit number": sum(1 for r in out if r["link_ids"])}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    info = arcgis_layer(ctx, LAYER)
    return {"order": oid_field(info), "page": bounded_int(info.get("maxRecordCount"), 1, 10_000, "maxRecordCount")}


def read(ctx, probed: dict) -> ReadResult:
    count = arcgis_count(ctx, LAYER, WHERE)
    if not count:
        raise ReadError("empty", "the layer holds no row of a feeding operation")
    rows = arcgis_rows(ctx, LAYER, WHERE, probed["order"], probed["page"], count, COLUMNS, tuple(COLUMNS))
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed["order"])
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
