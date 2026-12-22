"""Maryland MDE's animal feeding operation permits (Maryland Open Data) -> data/build/operations/md-mde-afo.json.

Source (registry md-mde-afo; public, no sign-in, no token; licence Public Domain)
  The data set s4e3-7tuu on opendata.maryland.gov, "Maryland Department of the Environment - LMA Resource Management
  Program, Animal Feeding Operations Division(AFO) - Permits" (its description repeats the title; row label "AFO
  Permits"; update frequency "Daily"; time period of content "03-16-2009 - Current"; read 2026-12-22 at
  api/views/s4e3-7tuu.json). The data set's columns carry headings in capitals and no descriptions. rowsUpdatedAt is
  the change probe (2026-12-21T14:07:06Z on 2026-12-22).

A run: the data set's description (the probe), then, when it changed, its count (SoQL count(*)) and the whole file as
CSV ordered by row id (3 requests; about 0.4 MB on 2026-12-22: 681 rows). The file's rows must equal the count.

Status: permit_status ("PERMIT STATUS") by the fixed table STATUS: Issued in force, Expired not in force; another word
fails the read. The data set holds both, so lists_only_current is not set. A permit the list marks Issued is in force
as listed, whatever its other columns say (one Issued row had a withdrawn date on 2026-12-22).

Record (operations/schema.py)
  source_key  ai_id ("SITE NO"), MDE's id for the site: one row per site on 2026-12-22 (681 ids in 681 rows). Rows
              of one id are one operation only when they agree on every column the record uses; else none is
              published (counted, named in the log by id).
  name farm_name ("FARM NAME"). agency_interest ("SITE NAME") is not kept: it repeated the farm name on every row
              read 2026-12-22.
  address     none. The data set's metadata labels street_address only by its heading, "STREET ADDRESS", with a
              blank column description, and says nothing of whose address it is (api/views/s4e3-7tuu.json, read
              2026-12-22: one of its 61 columns has a description, ADMINISTRATIVELY EXTENDED?). An address is kept
              only where the agency says it is the operation's location, so neither street_address nor
              city_state_zip ("CITY, STATE ZIP") is kept. county as written, its own blank marker "UNKNOWN" null.
  animals     the head columns above zero, each {label, kind, count} with label and kind both the column's heading
              in plain words (KIND): the data set names the kind of animal in each heading and gives no word for what
              the number is. The count is the cell's number. Column (heading) -> words:
                chickens_not_laying_hens (CHICKENS- NOT LAYING HENS-DRY)  Chickens other than laying hens, dry manure
                laying_hens_dry_manure (LAYING HENS - DRY MANURE)         Laying hens, dry manure
                chickens_liquid_manure (CHICKENS - LIQUID MANURE)         Chickens, liquid manure
                dairy_cattle (DAIRY CATTLE)                               Dairy cattle
                cattle_includes_heifers (CATTLE - INCLUDES HEIFERS)       Cattle, including heifers
                veal (VEAL)                                               Veal calves
                sheep_and_lambs (SHEEP AND LAMBS)                         Sheep and lambs
                ducks_dry_manure (DUCKS - DRY MANURE)                     Ducks, dry manure
                ducks_liquid_manure (DUCKS - LIQUID MANURE)               Ducks, liquid manure
                horses (HORSES)                                           Horses
                swine_55_lbs (SWINE >= 55 LBS)                            Swine 55 pounds or more
                swine_55_lbs_1 (SWINE < 55 LBS)                           Swine under 55 pounds
                turkeys (TURKEYS)                                         Turkeys
  permits     the registration number (registration_no, "REGISTRATION NO.") with permit_type ("PERMIT TYPE
              ACTIVITY") as written, the permit status, and the federal permit number npdes ("NPDES") as written;
              where the registration number is blank the NPDES number is the permit's number. The NPDES column's own
              blank markers (N/A, NA, and numbers of zeros alone such as 0000 or 000-000-000) are null.
  dates       "Permit start date" (effective_start_date), "Permit end date" (effective_end_date) and "Withdrawn date"
              (withdrawn_date), under the headings in words: the date as written, the calendar day alone where the
              file adds a midnight time ("2021-03-01T00:00:00.000" -> "2021-03-01").
  point       latitude and longitude ("LATITUDE", "LONGITUDE") as numbers; point_basis not_stated (the data set
              does not say what the point marks). 146 rows had no point on 2026-12-22: listed, not mapped (no point
              is made by us).
  record_url  none. The list's document links (document, "DOCUMENT": mdedataviewer.mde.state.md.us/
              OpenDataDocuments?ID=<n>) opened MDE's page "INVALID REQUEST ... The link you requested is not valid"
              on every one tried, directly and through another network, on 2026-12-22 (ten links in all), not the
              operation's record. The document's id is kept in link_ids (md_document_id) where the link has that form.
  permit kind permit_type in MDE's own words by the fixed table PERMIT_KIND (CAFO and MAFO spelled out as MDE's
              page "Animal Feeding Operations" does); a value MDE does not define (COC) or outside the table stays as
              written.
  norm        status by STATUS; family from the head columns (FAMILY_OF); class none.
  link_ids    npdes_permit: the NPDES number where it has the federal form (MD and seven characters);
              md_document_id: the id of the row's document link.

The key: ai_id must be a whole number of 3 to 7 digits (KEY); a row whose key does not match is not published,
counted as "key outside its pattern", and its key is never logged.

Columns (COLUMNS) are checked on every row: a missing column fails the read, and a number column (the point, the
heads) holding anything but a number or a blank fails it too.

Contact text: the rows that share a key are compared as the list gives them; then, in the operations published, every
text cell the record uses that reads as a telephone number or an e-mail address (operations.schema.reads_as_contact)
is left blank and counted (operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  street_address and city_state_zip (above); mailing_street_address and mailing_city_state_zip (a mailing
  address: never kept); agency_interest (above);
  alternate_ai_id (a second MDE id); permit_class and permit_category (the class repeats permit_type's word in
  brackets; the category is "AFO" on every row); administratively_extended; new_technology and organic; the notice,
  plan, comment, hearing, fee and renewal-notice dates and amounts (office fields of the permit's history);
  building counts and acres controlled.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from urllib.parse import urlencode

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, bounded_int,
                             check_columns, csv_rows, fetch, fetch_json)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "md-mde-afo"
STATE = "MD"
VERSION = 3          # 3: no record link (the document links open an error page); the permit kind in the agency's
                     # words; 2: no street address or town; a contact cell blanked after the rows are compared
API = "https://opendata.maryland.gov"
DATASET = "s4e3-7tuu"
LIMIT = 10_000             # rows in one file request; a count above it fails the read (681 on 2026-12-22)

STATUS = {"Issued": "in_force", "Expired": "not_in_force"}
KIND = {"chickens_not_laying_hens": "Chickens other than laying hens, dry manure",
        "laying_hens_dry_manure": "Laying hens, dry manure", "chickens_liquid_manure": "Chickens, liquid manure",
        "dairy_cattle": "Dairy cattle", "cattle_includes_heifers": "Cattle, including heifers", "veal": "Veal calves",
        "sheep_and_lambs": "Sheep and lambs", "ducks_dry_manure": "Ducks, dry manure",
        "ducks_liquid_manure": "Ducks, liquid manure", "horses": "Horses", "swine_55_lbs": "Swine 55 pounds or more",
        "swine_55_lbs_1": "Swine under 55 pounds", "turkeys": "Turkeys"}
HEADS = tuple(KIND)
FAMILY_OF = {"chickens_not_laying_hens": "poultry", "laying_hens_dry_manure": "poultry",
             "chickens_liquid_manure": "poultry", "dairy_cattle": "cattle", "cattle_includes_heifers": "cattle",
             "veal": "cattle", "sheep_and_lambs": "other", "ducks_dry_manure": "poultry",
             "ducks_liquid_manure": "poultry", "horses": "other", "swine_55_lbs": "swine", "swine_55_lbs_1": "swine",
             "turkeys": "poultry"}
DATES = (("effective_start_date", "Permit start date"), ("effective_end_date", "Permit end date"),
         ("withdrawn_date", "Withdrawn date"))
KEY = re.compile(r"[1-9]\d{2,6}")
NPDES = re.compile(r"MD[A-Z0-9]\d{6}")         # MDG01xxxx, MDG10xxxx (2026-12-22)
NPDES_BLANK = re.compile(r"N/?A|[0-]+")        # the column's own blank markers
COUNTY_BLANK = "UNKNOWN"
# the permit kind (permit_type, "PERMIT TYPE ACTIVITY"): every value the list held on 2026-12-22, its abbreviation in
# the words of MDE's page "Animal Feeding Operations" (mde.maryland.gov/programs/Land/RecyclingandOperationsprogram/
# Pages/AFOInfo.aspx, read 2026-12-22): "Concentrated Animal Feeding Operation (CAFO)", "Maryland Animal Feeding
# Operation (MAFO)"; the word in brackets (permit_class) as written. "COC" is not defined on that page or in MDE's
# AFO permit guide fact sheet, so "COC (New)" stays as written. A value outside the table is kept as written and
# counted in the log.
PERMIT_KIND = {"CAFO (New)": "Concentrated Animal Feeding Operation (New)",
               "CAFO (Renew)": "Concentrated Animal Feeding Operation (Renew)",
               "CAFO (Transfer)": "Concentrated Animal Feeding Operation (Transfer)",
               "CAFO (Modify)": "Concentrated Animal Feeding Operation (Modify)",
               "MAFO (New)": "Maryland Animal Feeding Operation (New)",
               "MAFO (Renew)": "Maryland Animal Feeding Operation (Renew)",
               "COC (New)": "COC (New)"}
DOCUMENT = re.compile(r"https://mdedataviewer\.mde\.state\.md\.us/OpenDataDocuments\?ID=([1-9]\d{0,9})")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
MIDNIGHT = re.compile(r"(\d{4}-\d{2}-\d{2})T00:00:00(?:\.000)?")
USED = ("ai_id", "farm_name", "county", "latitude", "longitude",
        "registration_no", "permit_type", "npdes", "permit_status", "effective_start_date", "effective_end_date",
        "withdrawn_date", "document", *HEADS)
COLUMNS = {c: ("text", False) for c in USED}
NUMERIC = ("latitude", "longitude", *HEADS)
# the text cells blanked when one reads as a telephone number or an e-mail address (the key, the status word and the
# number cells are checked by their own rules)
TEXT = tuple(c for c in USED if c not in ("ai_id", "permit_status", *NUMERIC))


def number(v: str):
    """A number cell: None for a blank, an int or a float as the cell writes it; anything else fails the read."""
    v = v.strip()
    if not v:
        return None
    if not NUMBER.fullmatch(v):
        raise ReadError("columns", "a number column holds a value that is not a number")
    return float(v) if "." in v else int(v)


def date_as_written(v: str) -> str | None:
    v = as_written(v)
    if v is None:
        return None
    m = MIDNIGHT.fullmatch(v)
    return m.group(1) if m else v


def record(a: dict, read_at: str, source_updated: str | None) -> dict:
    status = as_written(a["permit_status"])
    nums = {c: number(a[c]) for c in NUMERIC}
    heads = [h for h in HEADS if nums[h] is not None and nums[h] > 0]
    lat, lon = nums["latitude"], nums["longitude"]
    has_point = lat is not None and lon is not None
    npdes = as_written(a["npdes"])
    if npdes is not None and NPDES_BLANK.fullmatch(npdes):
        npdes = None
    reg = as_written(a["registration_no"])
    kind = as_written(a["permit_type"])
    permit = {"number": reg or npdes, "kind_as_written": PERMIT_KIND.get(kind, kind), "status_as_written": status,
              "npdes_number_as_written": npdes if reg else None}
    county = as_written(a["county"])
    doc = DOCUMENT.fullmatch(as_written(a["document"]) or "")
    links = {"npdes_permit": npdes} if npdes and NPDES.fullmatch(npdes) else {}
    if doc:
        links["md_document_id"] = doc.group(1)
    return operation(
        SOURCE_ID, a["ai_id"], STATE,
        name_as_written=a["farm_name"], address_as_written=None, address_basis=None, town_as_written=None,
        county_as_written=None if county == COUNTY_BLANK else county,
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        animals_as_written=[{"label": KIND[h], "kind": KIND[h], "count": nums[h]} for h in heads],
        permits=[{k: v for k, v in permit.items() if v}],
        status_as_written=status,
        dates_as_written={label: d for k, label in DATES if (d := date_as_written(a[k]))},
        record_url=None, link_ids=links,
        source_updated=source_updated, read_at=read_at,
        norm={"family": family_of(FAMILY_OF[h] for h in heads), "status": STATUS[status], "class_as_listed": None})


def build(rows: list[dict], read_at: str, source_updated: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the file's rows; independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's status first: a row set aside below included
        if as_written(a["permit_status"]) not in STATUS:
            raise UnknownWord("status (permit_status)")
    groups, dropped = {}, {}
    for a in rows:
        if not KEY.fullmatch(a["ai_id"]):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        for c in NUMERIC:
            number(a[c])
        groups.setdefault(a["ai_id"], []).append(a)
    withheld = sorted((k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in USED) for x in rs}) > 1),
                      key=lambda k: (len(k), k))
    # the rows of one id are compared as the file gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs[0], read_at, source_updated) for rs in kept.values()]
    if withheld:
        dropped["rows of one site id that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "permit kinds outside the table, kept as written": sum(
                 1 for rs in kept.values() if as_written(rs[0]["permit_type"]) not in PERMIT_KIND)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def updated(view: dict) -> str | None:
    """The data set's rowsUpdatedAt (epoch seconds) as a UTC time, or None."""
    s = view.get("rowsUpdatedAt")
    if not isinstance(s, int) or isinstance(s, bool) or not 0 < s < 4_200_000_000:
        return None
    return datetime.fromtimestamp(s, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def count_of(body: bytes) -> int:
    """The SoQL count(*) answer ([{"count": "681"}]) as a whole number."""
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the source did not answer JSON") from e
    n = d[0].get("count") if isinstance(d, list) and len(d) == 1 and isinstance(d[0], dict) else None
    if not (isinstance(n, str) and n.isdigit()):
        raise ReadError("count_mismatch", "the data set's count is not a number")
    return bounded_int(int(n), 1, LIMIT, "row count")


def probe(ctx) -> dict:
    return {"source_updated": updated(fetch_json(ctx, f"{API}/api/views/{DATASET}.json"))}


def read(ctx, probed: dict) -> ReadResult:
    count = count_of(fetch(ctx, f"{API}/resource/{DATASET}.json?" + urlencode({"$select": "count(*)"})))
    rows = csv_rows(fetch(ctx, f"{API}/resource/{DATASET}.csv?" + urlencode({"$limit": LIMIT, "$order": ":id"})))
    if len(rows) != count:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the data set states {count}")
    records, dropped, notes, withheld = build(rows, ctx.read_at, probed.get("source_updated"))
    return ReadResult(records=records, stated_count=count, rows_read=len(rows), dropped=dropped,
                      source_updated=probed.get("source_updated"), notes=notes, withheld=withheld)
