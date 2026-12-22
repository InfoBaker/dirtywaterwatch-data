"""Montana DEQ's concentrated animal feeding operation permits (FACTS) -> data/build/operations/mt-deq-cafo.json.

Source (registry mt-deq-cafo; public, no sign-in, no token)
  LAYER, "Water Discharge Permits" (service Montana_FACTS_Permits, described "FACTS_Permits_Management"), the rows
  WHERE selects: permittype 'Concentrated Animal Feeding Operations', general permit MTG010000 coverages and
  individual permits (120 rows on 2026-12-22). The layer's description (LAYER?f=json, read 2026-12-22) gives each
  field's alias and type and no definitions; maxRecordCount 1,000; object-id field objectid; editingInfo.lastEditDate
  is the change probe (2026-12-22T03:04:49Z on that day).

A run: the layer's description (the probe), then, when it changed, the count and one page (3 requests; about 86 KB).

Record (operations/schema.py)
  source_key  permitnumber (one row per permit).
  name sitename. No address, town or county: the layer's address, city and zip are left out, because neither its
  description nor its item information (FeatureServer/info/itemInfo, read 2026-12-22: description, summary and
  access information blank) says whose address it is, and its rows also carry the permittee and the permittee
  contact's title, so it may be a mailing address. The layer has no county field.
  point       latitude and longitude as given in the attributes; point_basis not_stated (the layer does not say what
              the point marks).
  type        siccode as written ("0211  Beef Cattle Feedlots"); family from its four-digit SIC code (FAMILY_OF_SIC);
              a code the table does not hold, or none, is not stated.
  permits     permitnumber with permittype and externalpermitstatus; dates under the layer's aliases (EffectiveDate,
              ExpirationDate, FinalDeterminationIssuanceDate, LastInspectionDate), as UTC dates of the layer's epoch
              milliseconds.
  status      externalpermitstatus: Effective in force, Expired not in force; another word fails the read.

The key: permitnumber must match KEY; a row whose key does not is not published, counted as "key outside its
pattern", and its key is never logged.

Columns (COLUMNS) are checked against each page's declared fields and on every row before it is mapped: a missing column, or one of another type, fails the
read; maxRecordCount must be a whole number from 1 to 10,000.

Fields not kept, and why
  permittee and title (the permit holder and its contact's title, such as "OWNER" or "FARM BOSS": a contact person),
  address, city and zip (not documented as the site's), state, applicationid, datereceived, noticeofdeficiencydate, applicationeffectivedate, daysincompleteinqueue
  (the application's office fields), objectid.
"""
from __future__ import annotations

import re

from operations.base import (ReadError, ReadResult, UnknownWord, arcgis_count, arcgis_layer, arcgis_rows,
                             bounded_int, check_columns, edit_date, epoch_date, oid_field)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "mt-deq-cafo"
STATE = "MT"
VERSION = 2
LAYER = "https://gis.mtdeq.us/hosting/rest/services/Hosted/Montana_FACTS_Permits/FeatureServer/0"
WHERE = "permittype='Concentrated Animal Feeding Operations'"
STATUS = {"Effective": "in_force", "Expired": "not_in_force"}
COLUMNS = {"permitnumber": ("text", False), "permittype": ("text", False), "sitename": ("text", True),
           "latitude": ("number", True), "longitude": ("number", True), "siccode": ("text", True),
           "externalpermitstatus": ("text", False), "effectivedate": ("date", True), "expirationdate": ("date", True),
           "finaldeterminationissuancedate": ("date", True), "lastinspectiondate": ("date", True)}
KEY = re.compile(r"MT(?:G\d{6}|\d{7})")  # MTG010176 (every row read 2026-12-22); MT0000000 for an individual permit
DATES = (("effectivedate", "EffectiveDate"), ("expirationdate", "ExpirationDate"),
         ("finaldeterminationissuancedate", "FinalDeterminationIssuanceDate"),
         ("lastinspectiondate", "LastInspectionDate"))
# SIC 1987: 0211 beef cattle feedlots, 0212 beef cattle except feedlots, 0241 dairy farms; 0213 hogs; 0251 broilers,
# 0252 chicken eggs, 0253 turkeys, 0254 poultry hatcheries, 0259 poultry and eggs NEC; 0214 sheep and goats, 0272
# horses and other equines. 0219 general livestock, 0291 general farms and 5154 livestock (wholesale) name no kind.
FAMILY_OF_SIC = {"0211": "cattle", "0212": "cattle", "0241": "cattle", "0213": "swine", "0251": "poultry",
                 "0252": "poultry", "0253": "poultry", "0254": "poultry", "0259": "poultry", "0214": "other",
                 "0272": "other"}


def record(a: dict, read_at: str, source_updated: str | None) -> dict:
    status = as_written(a.get("externalpermitstatus"))
    if status not in STATUS:
        raise UnknownWord("status (externalpermitstatus)")
    sic = as_written(a.get("siccode"))
    lat, lon = a.get("latitude"), a.get("longitude")
    has_point = isinstance(lat, (int, float)) and isinstance(lon, (int, float))
    dates = {label: d for k, label in DATES if (d := epoch_date(a.get(k)))}
    number = as_written(a.get("permitnumber"))
    return operation(
        SOURCE_ID, number, STATE,
        name_as_written=a["sitename"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        type_as_written=sic,
        permits=[{k: x for k, x in {"number": number, "kind_as_written": as_written(a.get("permittype")),
                                    "status_as_written": status}.items() if x}],
        status_as_written=status, dates_as_written=dates, source_updated=source_updated, read_at=read_at,
        norm={"family": family_of({FAMILY_OF_SIC.get((sic or "")[:4])}), "status": STATUS[status],
              "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld permit numbers); independent of row order. Rows that share a
    permit number are one operation only when they agree on every column the record uses; else none is published."""
    check_columns(rows, COLUMNS)
    groups, dropped = {}, {}
    for a in rows:
        if not KEY.fullmatch(a["permitnumber"] or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        if as_written(a["externalpermitstatus"]) not in STATUS:      # every row, a repeated number's rows included
            raise UnknownWord("status (externalpermitstatus)")
        groups.setdefault(a["permitnumber"], []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in COLUMNS) for x in rs}) > 1)
    out = [record(rs[0], read_at, source_updated) for k, rs in groups.items() if k not in withheld]
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {"rows folded into another row's operation": sum(len(rs) - 1 for k, rs in groups.items()
                                                             if k not in withheld),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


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
