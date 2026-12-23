"""Kentucky's issued agriculture approvals (Energy and Environment Cabinet) -> data/build/operations/ky-eec-kndop.json.

Source (registry ky-eec-kndop; public, no sign-in, no token, no bot check met on 2026-12-22)
  SEARCH, the Department for Environmental Protection's Issued Approvals search service (eSearch), which the
  cabinet's Issued Approvals page uses: "The Issued Approvals page will give you up-to-date information on permits,
  registrations, registered-permits-by-rule, general permit (GP) and other approvals the department has issued"
  (dep.gateway.ky.gov/eSearch/Approvals/Issued, read 2026-12-22). A read sends one POST of the page's own search a
  type of approval (TYPES: the three Kentucky No Discharge Operational Permit (KNDOP) agriculture types and the
  agriculture construction type), every other field null; each answer is the whole JSON array of approvals, with no
  paging and no count of its own. The page's results name the columns (its script, js/Approvals/IssuedApprovals.js):
  Agency Interest Id, Agency Interest Name, Municipality, County, Program, Activity Type, Issued Date, Milestone,
  Milestone Date.

POINTS, the cabinet's own map service of agency interests: the Department for Environmental Protection's "Agency
  Interests" layer (POINT_LAYER), which describes itself as "Location of active agency interests in Tempo with a
  lat/long. Active means no agency interest end date." (the layer's description, read 2026-12-23; Tempo is the
  cabinet's permit system). Its MASTER_AI_ID is the list's Agency Interest Id. After the list is read, the layer is
  asked for the records' ids (operations/agency_points.py: lists of at most 900 ids joined by OR, one POST for the
  layer's own count and one for the rows, only MASTER_AI_ID, LATITUDE, LONGITUDE and COUNTY asked for and kept).

A run: four POSTs of the search and two of the layer (6 requests; about 0.9 MB on 2026-12-22: 374, 1,626, 6 and 306
approvals). The POSTs go through the
pipeline's shared transport like every GET (common.http_get): a POST is sent once, directly, and never retried through
a proxy (http_fallback retries a GET only). The service gives no data date, so it is read whole each run.

Count check: the service states no count, so the count is the answers' own rows (as for a CSV file); every row must be
of the type asked for and hold every column of COLUMNS with its type.

Status (rule: from the approval in force, never from every version). An operation's KNDOP approvals are versions of
one coverage (New, then Renewal or Mod); the list keeps each version's own milestone, and a superseded version keeps
"Approval Issued" after a later one is terminated. The version in force is the operation's latest KNDOP approval by
Issued Date; where approvals share that date, the one of the greatest ActivityYear, then of the greatest ActivityNum,
each used only when every tied approval gives it (a missing value is never taken as zero). Approvals still tied that
agree on Milestone and Milestone Date give the status; tied approvals that disagree withhold the operation
(counted, its id in the log), so the status never depends on the order rows arrive in. Its Milestone is the record's
status_as_written, mapped by KNDOP_STATUS:
  Approval Issued            in force
  Authorization Inactivated  not in force
  Terminated                 not in force
  Permit Terminated          not in force
  No Approval Required       not in force (the cabinet found no approval was needed: none is held)
  Application Withdrawn      not in force
The list gives no end or expiry date for an approval. An operation with construction approvals only (111 on
2026-12-22) holds no operating coverage in the list: its status is not stated (status_as_written null); its
construction approvals' milestones (CONSTRUCTION_WORDS: Approval Issued, Construction Completed, No Approval
Required, Terminated, Application Withdrawn) are on its permit lines. Another word, in either kind, fails the read.

Record (operations/schema.py)
  source_key  "Agency Interest Id" (AgencyId), the cabinet's agency interest id (KEY: a whole number of 1 to 7
              digits; 20 to 189,367 on 2026-12-22). One record an id; its approvals are its permit entries. The rows
              of one id agreed on name, county and municipality on 2026-12-22; ids whose rows disagree are not
              published (counted, named in the log by id). A row repeated with the same approval key
              (AgencyId, ActivityCode, ActivityYear, ActivityNum) and any difference withholds the id too.
  name        "Agency Interest Name" (AgencyName) as written: the list's one name column, the cabinet's name for the
              agency interest.
  town        "Municipality" as written: the page names the column Municipality and gives no street address.
  county      "County" as written.
  point       the search gives no coordinates; the point is the layer's LATITUDE and LONGITUDE for the id
              (agency_points.give_points): kept only for an id with one row (or rows that agree), a pair that is a
              coordinate, and a point inside the county the list names or within 500 m of its outline
              (data/reference/ky-counties.json, operations/counties.py); else no point (point_basis none), counted.
              point_basis not_stated: the layer calls its point the "location" of the agency interest and does not
              say what the latitude and longitude mark (a building, an entrance, an address match). The layer gives
              no method field: point_method_as_written null; point_words null. None is made here.
  permits     one entry an approval, sorted by Issued Date: "Activity Type" as kind_as_written (the approval's own
              kind), "Milestone" as status_as_written, and dates_as_written {"Issued Date", "Milestone Date"} as
              YYYY-MM-DD (the service writes "YYYY-MM-DDT00:00:00"). The list has no permit number column.
  dates       the version in force's "Issued Date" and "Milestone Date".
  type        none: the list gives no kind of operation (Activity Type names the approval's action).
  animals     none: the rows give no animals.
  norm        status by KNDOP_STATUS (above); family not_stated; class none.
  record_url  the cabinet's agency details page for the id (AI_URL): five were opened 2026-12-22, each showing
              that operation's own id, name and county, served with the page, with no sign-in.
  link_ids    ky_ai_id (the Agency Interest Id).

Placeholders: a municipality or county that is only a placeholder word (PLACEHOLDER) is null (none on 2026-12-22).

Contact text: the rows that share an id are compared as the list gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not read, and why
  Program ("Wastewater" on every row), ActivityCode ("APE" on every row), DetailRows (the number of documents the
  page offers for an approval) and LastIssuedDays (null: a search field). The rows carry no owner, contact, mailing
  address, telephone number or e-mail address. The approval documents and the agency details page are never read by
  a run.
"""
from __future__ import annotations

import dataclasses
import json
import re

import requests

from operations.agency_points import NO_POINT, Layer, with_points
from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, check_columns,
                             fetch)
from operations.schema import as_written, operation

SOURCE_ID = "ky-eec-kndop"
STATE = "KY"
VERSION = 3                 # 3: the point from the cabinet's Agency Interests layer (POINT_LAYER)
SEARCH = "https://dep.gateway.ky.gov/eSearch.WebApi/api/IssuedApprovals/Search"
AI_URL = "https://dep.gateway.ky.gov/eSearch/agencydetails?agencyid={}"
POINT_LAYER = Layer(url="https://watermaps.ky.gov/arcgis/rest/services/WebMapServices/Agency_Interests/MapServer/0",
                    id_field="MASTER_AI_ID", lat_field="LATITUDE", lon_field="LONGITUDE", county_field="COUNTY")
POINT_BASIS = "not_stated"      # the layer: "Location of active agency interests"; what the pair marks is not stated
KNDOP = ("KNDOP Agriculture New", "KNDOP Agriculture Renewal", "KNDOP Agriculture Mod")
CONSTRUCTION = "Agriculture Construction"
TYPES = (*KNDOP, CONSTRUCTION)
KNDOP_STATUS = {"Approval Issued": "in_force", "Authorization Inactivated": "not_in_force",
                "Terminated": "not_in_force", "Permit Terminated": "not_in_force",
                "No Approval Required": "not_in_force", "Application Withdrawn": "not_in_force"}
CONSTRUCTION_WORDS = ("Approval Issued", "Construction Completed", "No Approval Required", "Terminated",
                      "Application Withdrawn")
COLUMNS = {"AgencyId": ("int", False), "AgencyName": ("text", True), "County": ("text", True),
           "Municipality": ("text", True), "ActivityType": ("text", False), "IssuedDate": ("text", False),
           "CurrentMilestone": ("text", False), "MilestoneDate": ("text", True), "ActivityCode": ("text", True),
           "ActivityYear": ("number", True), "ActivityNum": ("number", True)}
USED = ("AgencyName", "County", "Municipality")                 # the operation's own cells: one value an id
TEXT = USED                                                     # the text cells blanked when one reads as contact
KEY_MAX = 9_999_999
DATE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:T00:00:00(?:\.0+)?)?")
PLACEHOLDER = {"address unknown", "unknown", "tbd", "n/a", "na", "not available", "none"}
BODY = {"AgencyId": None, "LastIssuedDays": None, "ActivityType": None, "AgencyName": None, "County": None,
        "Municipality": None, "Program": None}


def value(v):
    """A cell as written, a placeholder word null."""
    v = as_written(v)
    return None if v is not None and v.strip().lower() in PLACEHOLDER else v


def day(v, nullable: bool = False) -> str | None:
    """A service date ("2026-04-21T00:00:00") as YYYY-MM-DD; any other form fails the read."""
    if v is None and nullable:
        return None
    m = DATE.fullmatch(v) if isinstance(v, str) else None
    if not m:
        raise ReadError("columns", "a date column holds a value that is not a calendar date")
    return m.group(1)


def answer_rows(body: bytes, activity_type: str) -> list[dict]:
    """One answer's rows, checked: a JSON array of objects, each of the type asked for."""
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the source did not answer JSON") from e
    if not isinstance(d, list) or not all(isinstance(a, dict) for a in d):
        raise ReadError("not_json", "the source's answer is not a list of approvals")
    check_columns(d, COLUMNS)
    if any(a["ActivityType"] != activity_type for a in d):
        raise ReadError("malformed", "an approval is of another type than the one asked for")
    return d


def _order(a: dict):
    """The permit lines' order: Issued Date, then activity year and number (a missing one before a given one), then
    the row's own text, so the order never depends on the order rows arrive in. Never decides the status."""
    return (day(a["IssuedDate"]), a["ActivityYear"] is not None, a["ActivityYear"] or 0,
            a["ActivityNum"] is not None, a["ActivityNum"] or 0, json.dumps(a, sort_keys=True))


TIE_FIELDS = ("ActivityYear", "ActivityNum")
TIED = object()


def latest(kndop: list[dict]):
    """The approval in force: the KNDOP approval of the latest Issued Date; where several share it, the one of the
    greatest ActivityYear, then of the greatest ActivityNum, each field used only when every tied approval gives it
    (a missing value is never read as a number). Approvals still tied are one answer only when they agree on
    Milestone and Milestone Date; else TIED (the operation is withheld). None when there is no KNDOP approval."""
    if not kndop:
        return None
    top = max(day(r["IssuedDate"]) for r in kndop)
    tied = [r for r in kndop if day(r["IssuedDate"]) == top]
    for field in TIE_FIELDS:
        if len(tied) == 1 or any(r[field] is None for r in tied):
            break
        most = max(r[field] for r in tied)
        tied = [r for r in tied if r[field] == most]
    if len({(r["CurrentMilestone"], day(r["MilestoneDate"], True)) for r in tied}) > 1:
        return TIED
    return min(tied, key=lambda r: json.dumps(r, sort_keys=True))


def _approval_key(a: dict):
    return (a["ActivityCode"], a["ActivityYear"], a["ActivityNum"])


def record(rows: list[dict], read_at: str) -> dict:
    a = rows[0]
    key = str(a["AgencyId"])
    rows = sorted(rows, key=_order)
    current = latest([r for r in rows if r["ActivityType"] in KNDOP])
    permits = [{"kind_as_written": as_written(r["ActivityType"]), "status_as_written": as_written(r["CurrentMilestone"]),
                "dates_as_written": {k: d for k, d in (("Issued Date", day(r["IssuedDate"])),
                                                       ("Milestone Date", day(r["MilestoneDate"], True))) if d}}
               for r in rows]
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["AgencyName"], address_as_written=None, address_basis=None,
        town_as_written=value(a["Municipality"]), county_as_written=value(a["County"]),
        lat=None, lon=None, point_basis="none",
        permits=permits,
        status_as_written=current["CurrentMilestone"] if current else None,
        dates_as_written={k: d for k, d in (("Issued Date", day(current["IssuedDate"])),
                                            ("Milestone Date", day(current["MilestoneDate"], True))) if d}
        if current else {},
        record_url=AI_URL.format(key), link_ids={"ky_ai_id": key}, read_at=read_at,
        norm={"family": "not_stated", "status": KNDOP_STATUS[current["CurrentMilestone"]] if current else "not_stated",
              "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the answers' rows; independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:              # every row's words and dates first: a row set aside below included
        if a["ActivityType"] not in TYPES:
            raise UnknownWord("approval type (Activity Type)")
        words = CONSTRUCTION_WORDS if a["ActivityType"] == CONSTRUCTION else KNDOP_STATUS
        if a["CurrentMilestone"] not in words:
            raise UnknownWord("milestone (Milestone)")
        day(a["IssuedDate"])
        day(a["MilestoneDate"], True)
    groups, dropped = {}, {}
    for a in rows:
        k = a["AgencyId"]
        if not 1 <= k <= KEY_MAX:
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(str(k), []).append(a)
    withheld, folded = [], 0
    for k, rs in list(groups.items()):
        approvals = {}
        for r in rs:
            approvals.setdefault(_approval_key(r), set()).add(json.dumps(r, sort_keys=True))
        if len({tuple(as_written(x[c]) for c in USED) for x in rs}) > 1 or any(len(v) > 1 for v in approvals.values()):
            withheld.append(k)
            continue
        if len(approvals) < len(rs):        # word-for-word repeats of one approval are one
            seen, kept_rows = set(), []
            for r in rs:
                if _approval_key(r) not in seen:
                    seen.add(_approval_key(r))
                    kept_rows.append(r)
            folded += len(rs) - len(kept_rows)
            groups[k] = kept_rows
    tied = [k for k, rs in groups.items()
            if k not in withheld and latest([r for r in rs if r["ActivityType"] in KNDOP]) is TIED]
    withheld += tied
    withheld.sort(key=lambda k: (len(k), k))
    # the rows of one id are compared as the list gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs, read_at) for rs in kept.values()]
    if len(withheld) > len(tied):
        dropped["rows of one id that disagree"] = sum(len(groups[k]) for k in withheld if k not in tied)
    if tied:
        dropped["rows of ids whose latest approvals tie and disagree"] = sum(len(groups[k]) for k in tied)
    notes = {CONTACT_NOTE: blanked,
             "approvals repeated word for word": folded,
             "operations with construction approvals only": sum(1 for r in out if r["status_as_written"] is None),
             NO_POINT: len(out)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def post(ctx, url: str, body: dict) -> bytes:
    """One POST of the search through the shared transport (base.fetch: counted, paused, size-held, bot check
    recorded); a POST is sent once and never retried through a proxy."""
    send = ctx.get or requests.post

    def poster(u, **kw):
        return send(u, json=body, **kw)
    return fetch(dataclasses.replace(ctx, get=poster), url)


def probe(ctx) -> dict:
    return {}                   # the service gives no data date: read whole each run


def read(ctx, probed: dict) -> ReadResult:
    rows = []
    for t in TYPES:
        rows += answer_rows(post(ctx, SEARCH, {**BODY, "ActivityType": t}), t)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    records, notes = with_points(ctx, POINT_LAYER, POINT_BASIS, records, notes)
    return ReadResult(records=records, stated_count=len(rows), rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
