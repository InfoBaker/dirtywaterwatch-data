"""Missouri DNR's Environmental Incident Search (MERLIN): the incidents whose material is "Water Pollutant-Animal
Waste", as reported farm waste releases -> data/build/events/mo-dnr-merlin-animal-waste.json.

Source
  https://apps5.mo.gov/merlin/publicSearch.action (registry mo-dnr-merlin-animal-waste): the public search of the
  Missouri Environmental Record Logging Index, the Department of Natural Resources' log of the environmental
  emergencies reported to its 24-hour spill line (and the National Response Center calls it receives), from December
  2021. No sign-in, no terms of use shown.

Listing
  One POST a run of the search form with material 253, "Water Pollutant-Animal Waste" (MATERIAL_ID; the body in
  search_body, every other filter empty): one HTML table of every matching incident, no paging (38 rows, 36,797 bytes,
  on 2026-12-21; about eight a year). A row gives the incident id (the link's incidentId), the Incident Number as
  written ("260920-1500-CDW"), the address, city, state, ZIP and county joined in one cell, the Incident Cause and the
  Report Date. The search needs no session: a POST with no cookie answers the same table.
  A listing is a failed read, never an empty success, when the results table is missing or not closed, its head is not
  the four columns read, a row is not the four cells read, an incident link is not in a row read, or it holds fewer
  than half the incidents already saved (check_listing_size). A failed listing marks nothing unlisted and queues no
  page.
  An incident a read listing no longer shows keeps its record (raw._unlisted_since).

Pages read (the budget)
  Each incident's page (publicIncidentDetails_find.action?incidentId=<id>) is read when it is first listed, again
  when its listing row changes (number, address, cause or report date), and again on a schedule, because a page gains
  texts while its listing row stays the same ([4212]: the caller's report first, the regional office's finding of the
  discharge and the fish kill later): daily (REREAD_DAILY_H) until 30 days after its Report Date (REREAD_DAILY_DAYS),
  then weekly (REREAD_WEEKLY_H) until 180 days (REREAD_UNTIL_DAYS). At most PAGE_BUDGET (20) pages a run, in this
  order: the new incidents newest first, the failed reads past their backoff (the shared retry_wait_h: 1, 2, 4, 8,
  then 24 hours; at most half the budget while a new incident is queued), the changed ones, the scheduled re-reads
  (the longest unread first), and last the pages never read that keep failing. A page that fails keeps the saved record; after MAX_READ_FAILURES (5) a page read before keeps
  its saved fields and is not tried again (meta.not_reread), and one never read is tried again once a week
  (SLOW_RETRY_H, meta.unread_failing). Page reads stop after WALL_S seconds.
  A page is a failed read, never a read of less: when a field label read here is missing (DETAIL_LABELS), its
  Incident Number is not the listed one, the page is cut short (no footer or no closing tag), the Field Data Details
  section is missing, or any row of the Additional Details, the material, observation and contact tables or the
  documents is not in its expected cells (every row on the page is accounted for, so a cell whose class changed makes
  a failed read), or the report part of the page holds a word the reader does not read (check_accounted: a heading
  renamed, a block added). A re-read never replaces a populated saved value with a poorer one: a field now empty (a
  date, the point, the party), a list now shorter (the texts, the documents), field data with fewer rows, and a
  value or a cell now empty in field data or in a row that survives keep the saved value, listed in the saved
  fields' kept_fields with the reason (keep_saved).
  Cost in requests (meta.requests counts every request attempted, a failed one and the transport's further requests
  included): one POST a run, plus one request for each page read, 21 at most. The first run reads 20 of the 38
  incidents (21 requests) and the next run the other 18 (19 requests). Then, at about eight new incidents a year,
  a new incident's page once, about one scheduled re-read a day for the incidents in their first 30 days and one a
  week for each incident between 30 and 180 days (on 2026-12-21: 4 incidents, 4 pages a week): about 1 to 2 pages a
  day, some 450 requests a year beyond the hourly POST.

Which incidents are farm waste (farm_class: fixed words, never a model)
  The material class "Water Pollutant-Animal Waste" is broader than livestock waste: the department files meat-packing
  wastewater, hide fleshings, poultry-plant sludge, food-processing residuals and dead animals under it. An incident
  is kept as a farm_release when a clause of its narrative (each Additional Details text, each field observation and
  the comments of the animal-waste material lines) affirms that livestock waste was released (evidence_in), whatever
  its Property Use. The clauses are the shared sentences and parts (clauses, parts), each cut again at a subordinating
  word such as "after", "when", "because" or "without" (own_clauses). A clause is evidence when
    1. it says the waste was released, spilled, overflowed, discharged, ran, entered, was applied or spread, was
       dumped or pumped, was found or seen, or that a load of it overturned (EVIDENCE_VERB, with the shared release
       verbs), and holds no negation (the shared NEGATION): a negation covers only the assertion of its own clause,
       wherever it stands. "Manure was not released. Dead cattle were found in Turkey Creek." is no evidence; in "No
       fish kill was observed after manure entered Turkey Creek." the denial is about the fish kill;
    2. it names livestock waste: by its own name (LIVESTOCK_WORD: manure, litter, slurry, milk-house wastewater) or
       an animal word that qualifies a waste word (the shared ANIMAL_PHRASE's waste form: "hog waste", "swine
       wastewater", "chicken waste"), rule "livestock waste": [3621] "discharging swine manure from the facility into
       the Elk Fork Salt River", [881] "Over half of the chicken manure was released", [3185] "releasing hog waste",
       [114] "COW MANURE RUNNING IN CRAWFORD CREEK" (the caller believes it came from a slaughterhouse and cannot
       confirm it), [3071] "dumping chicken waste (poop)"; or a lagoon, pit, basin, effluent, sludge, waste or
       wastewater by its stated livestock source in the same clause (LIVESTOCK_SOURCE: a CAFO, an animal feeding
       operation, a feedlot, a dairy, a hog, swine, cattle, poultry or turkey farm, barn, confinement, operation or
       facility), rule "operation waste": [4212] "a nearby CAFO had discharged their waste into Turkey Creek", [992]
       "the swine production facility ... is dumping swine production waste water", "A dairy lagoon overflowed into
       Turkey Creek". A farm with no livestock named is no source ("Wastewater from a tomato farm entered Turkey
       Creek."), nor is the party's name. A Property Use that names a livestock CAFO (CAFO_USE: "Agricultural
       Facility-Concentrated Animal Feeding Operation-Swine", and the cattle, dairy and poultry forms) is the
       department's coded statement of the place and stands as the source of such a word in the clause ("The lagoon
       overflowed into the creek." at a swine CAFO); it never decides alone, and "Agricultural Facility-Other" (any
       farm) is no source;
    3. it does not tie the waste to processing (PROCESSING_WORD: slaughter, packing, processing, process water,
       rendering, blood, fats, grease, hides, fleshings, tanning, a kill floor, a plant, a lift station, residuals,
       industrial, meat, in the same clause): "Poultry wastewater from the processing plant entered Turkey Creek." is
       a plant's; a plant named in another clause or denied ("No processing plant was involved.") excludes nothing.
  Not kept (counted in meta.not_farm_waste by reason, with the ids; never published as farm waste):
    - processing or packing waste: [4282] a lift station "released 2,000 gallons of wastewater" (Agricultural
      Facility-Other), [4222] "a large beef processing facility" and its "kill floor" wastewater (Agricultural
      Facility-Other), [2202] "animal blood waste" while land applying (Agricultural Facility-Other), [1524] "a poultry
      processing plant", [1545] "animal grease/fats", [4188] "hide fleshings", [2792] "food processing residual
      wastewater"; also [1074], [1088], [1192], [1229] and [1276], wastewater, "animal waste" and blood of a beef
      packer, named in the reason by the party's name (Missouri Prime Beef Packers LLC);
    - carcasses alone: [2305] "four dead cattle improperly disposed of along Wilson Creek", [3783] a truck of live
      chickens that overturned ("chicken carcasses");
    - the material named by its class only: [1000] "what appears to be wastewater" from an unknown truck, [1490] a
      lagoon at Denali Water Solutions (no livestock operation named).
  38 incidents on 2026-12-21: 18 kept; 20 not kept (16 processing or packing waste, 2 carcasses, 2 the class only).

Records (event_type farm_release, status "unknown"; event id mo-dnr-merlin-animal-waste:<incidentId>, the Incident
Number in raw.incident_number as written; authority Missouri DNR; source_url the incident's page)
  - farm.record_kind by who speaks in the incident's texts (kind_of; fixed rules, never a model; raw.record_kind_basis
    gives what the record gives and the sentence it rests on). MERLIN is the department's own emergency-response log
    of an incident reported to its spill line, each entered and followed by its duty officers; who called (the
    operator, a neighbour, the highway patrol, the Department of Conservation, the department's own regional office)
    is in the texts. In this order:
    - agency_record, "finding": the department's own staff (MoDNR, a regional office or its staff, NERO, KCRO, SLRO,
      SERO, SWRO, an On-Scene Coordinator) as the subject that reports or finds a release ([4212] "conducted a site
      investigation today and concluded a nearby CAFO had discharged their waste into Turkey Creek");
    - agency_record, "responder": another official responder (the Department of Conservation, a conservation agent,
      the highway patrol, a sheriff, the police, a fire department) as the subject that saw or found one ([542] "A
      Missouri Department of Conservation Agent reported he observed an older hog waste lagoon dam was cut");
    - agency_record, "own report": the caller tells of a release from its own place ([2023] "to report a manure
      release from a pit fan at their west-side breeding department"), or the responsible party reports (an "owner"
      or "operator" only where the sentence names the record's Potential Responsible Party); never in a sentence
      with a third party's word or place;
    - complaint, "third party": a third party's account (a neighbour, a complainant, a citizen, an anonymous caller, a
      neighbouring farm, the farm next door or across the road, a place told by the caller's home, an owner of a pond,
      a lake or a house or one downstream, a treatment plant, a party the duty officer "cannot verify"; every such
      word in a sentence read, each unless a negation earlier in its part reaches it) with no official's own report
      of the release ([106], [992]);
    - else agency_record, undecided (raw._record_kind_undecided, meta.record_kind_undecided): a call with no speaker
      named, an official's report beside a third party's account where the record does not say the official saw the
      release ([3153]), or an official's finding held back only by a hedge or a step still to come.
    For the first two, no negation stands between the official and the verb, the sentence holds no allegation or
    attribution (the shared RELAYED: "alleged", "reportedly", "according to"), no third party is told between them
    or right after the verb ("The sheriff reported that a citizen saw ..." is the citizen's account), and the verb's
    own object (to the next comma, semicolon, "and" or "but") names a release or the waste with no negation; a hedge
    or a step to come in the object or before the verb makes it undecided, never a complaint. A complaint reaches no
    water: a yes the texts would give stays in raw._water_words and no water is named.
  - Times (America/Chicago, by the shared clock helper ia_dnr_focomp.local_time and its daylight-change rule; a
    two-digit year is 20YY): started_at the Incident Date Range's first day with the Incident Time where the page
    gives them, else the Discovery Date and Time, the basis said in raw.start_basis and raw.started_basis
    ("incident" or "discovered"; [3185], [3153] and [2023] give no incident date). An incident date with no
    Incident Time is the incident's day, at day precision: the source's own date of the incident, and the discovery
    time is not put in its place. reported_at the Report Date and Time. ended_at only when the Incident Date Range
    gives a last day later than its first ("9/20/26 - 9/22/26"), as written at day precision; a single day is no
    end, and none of the 38 gives one. No time is invented; the record gives no other end.
  - Point: Latitude and Longitude as given (decimal degrees, no datum stated; coord_source source).
  - material: the field data's material lines as written, else the class "Water Pollutant-Animal Waste";
    farm.material_as_written the animal-waste line's material ("Water Pollutant - Animal Waste"), else the class.
    farm.quantity_as_written every animal-waste line's quantity and units as written when a line's quantity holds a
    number ("50 gallons" [1545]; "unknown" [3185] alone is none), volume_gal and volume_text only when every such
    line is a number of gallons above zero ("50 gallons" with "unknown gallons" is no total). A volume in the
    narrative ("a few hundred gallons") stays in the narrative.
  - farm.cause_as_written the Incident Cause ("Blockage/Bypass"); farm.facility_as_written the Potential Responsible
    Party when the Property Use is an agricultural facility (the operation); the responsible party, its contact, the
    callers and the telephone numbers in the narrative are published as the department posts them (raw).
  - farm.animal by the shared animal rule (animal_from): the Property Use ("...-Swine" -> swine), then the
    narrative ("hog manure", "chicken manure"), then the responsible party's name; else "not stated".
  - farm.fish_kill by the Wisconsin reader's rule (wi_dnr_spills.fish_kill_of), on the narrative: true only on an
    affirmative statement ([4212] "A fish kill was also identified"), false only on a plain denial, else absent.
  - Water reached, the drain words and waterbody_text: the shared clause rules (ia_dnr_focomp_spills.water_reached
    and drain_entered, imported unchanged; their docstring has each rule with examples) on the narrative: [4212] yes,
    Turkey Creek; [3621] yes, Elk Fork Salt River; [881] yes ("Some of the chicken manure made it into the creek");
    [2839] no ("There are no waterways impacted"); [1482] not stated ("with no imminent impact to the waterway").
    The Property Use "Water-River/Stream/Creek/Ditch" is kept in raw.property_use and is not an answer by itself (it
    includes ditches). raw._no_water_reason quotes a no, raw._water_words the words behind a not stated answer.

Run from pipeline/: python -m ingest.mo_dnr_merlin [--budget N] [--at ISO] [--listing-file answer.html]
    [--page-file INCIDENT_ID=page.html ...] [--state PATH] [--out PATH] [--raw-dir DIR]
  --listing-file and --page-file read saved answers and pages instead of the network (tests, replays).
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp as F
from ingest import ia_dnr_focomp_spills as S
from ingest import wi_dnr_spills as W
from ingest.echo_pacing import Requests

SOURCE_ID = "mo-dnr-merlin-animal-waste"
BASE = "https://apps5.mo.gov/merlin"
SEARCH_URL = BASE + "/publicSearch.action"
DETAIL_URL = BASE + "/publicIncidentDetails_find.action?incidentId={iid}"
MATERIAL_ID = "253"
MATERIAL = "Water Pollutant-Animal Waste"
STATE_PATH = BUILD_DIR / "mo-dnr-merlin-animal-waste-state.json"
TZ_NAME = F.TZ_NAME
AUTHORITY = "Missouri Department of Natural Resources, environmental emergency response"
PAGE_BUDGET = 20            # incident pages a run, never more, whatever the queue holds
MAX_READ_FAILURES = F.MAX_READ_FAILURES
SLOW_RETRY_H = 7 * 24       # an incident never read that failed MAX_READ_FAILURES times is tried again once a week
REREAD_DAILY_H = 24         # a read incident's page is read again daily ...
REREAD_DAILY_DAYS = 30      # ... until this many days after its Report Date,
REREAD_WEEKLY_H = 7 * 24    # then weekly ...
REREAD_UNTIL_DAYS = 180     # ... until this many days after it
WALL_S = 420                # page reads stop after this many seconds of the run
PAUSE_S = 1.0               # between two requests to the host
LIST_HEAD = ["Incident Number", "Address, City, State, Zip, County", "Incident Cause", "Report Date"]
ROW_KEYS = ("number", "address", "cause", "report_date")   # a change in any of these queues a re-read
DETAIL_LABELS = {
    "number": "Incident Number", "discovery_date": "Discovery Date", "discovery_time": "Discovery Time",
    "report_date": "Report Date", "report_time": "Report Time", "incident_range": "Incident Date Range",
    "incident_time": "Incident Time", "address": "Address", "city": "City", "state": "State", "county": "County",
    "region": "Region", "party": "Potential Responsible Party", "party_contact": "Potential Responsible Party Contact",
    "cause": "Incident Cause", "property_use": "Property Use", "lat": "Latitude", "lon": "Longitude",
}
OTHER_LABELS = {"pstif": "Petroleum Storage Tank Insurance Fund", "hsd": "Hazardous Substance Declaration Issued",
                "hsd_by": "Issued By"}


def _clean(s) -> str:
    """Text of an HTML fragment: tags out, entities decoded, runs of spaces and tabs one space, lines trimmed."""
    return F._clean(s)


def _one_line(s) -> str:
    return re.sub(r"\s+", " ", _clean(s)).strip()


# ---------------------------------------------------------------- the listing

KEPT_SCALARS = tuple(DETAIL_LABELS)
KEPT_LISTS = ("texts", "documents")


def keep_saved(fields: dict, saved: dict | None) -> None:
    """A re-read never replaces a populated saved value with a poorer one: a field the saved read gave that is now
    empty (a date, the point, the party), a list now shorter (the texts, the documents), field data now missing or
    with fewer rows, and a value or a cell now empty inside field data or a row that survives (_keep_cells) keep the
    saved value, each listed in fields["kept_fields"] with the reason. A field that reads a new value is taken."""
    if not saved:
        return
    kept = {}
    for k in KEPT_SCALARS:
        if saved.get(k) and not fields.get(k):
            fields[k] = saved[k]
            kept[k] = "empty on this read"
    for k in KEPT_LISTS:
        if len(fields.get(k) or []) < len(saved.get(k) or []):
            fields[k] = saved[k]
            kept[k] = "fewer on this read"
    old, new = saved.get("field_data"), fields.get("field_data")
    if old and (not new or any(len(new.get(t) or []) < len(old.get(t) or []) for t in (*TABLES, "photos"))):
        fields["field_data"] = old
        kept["field_data"] = "missing or fewer rows on this read"
    elif old:
        blank = [k for k, v in old.items() if isinstance(v, str) and v and not new.get(k)]
        for k in blank:
            new[k] = old[k]
        if blank or any(_keep_cells(new.get(t) or [], old.get(t) or []) for t in TABLES):
            kept["field_data"] = "a value or a cell empty on this read"
    if fields.get("documents") and _keep_cells(fields["documents"], saved.get("documents") or []):
        kept["documents"] = "a cell empty on this read"
    if kept:
        fields["kept_fields"] = kept


def _keep_cells(rows: list[dict], saved: list[dict]) -> bool:
    """Fill, in place, each cell of a row read again that is empty where the saved row gave a value: a saved row is
    the same row as a new one when every cell both give agrees and at least one does ([881]: an observation's text
    gone while its Work Date stays keeps the saved text). True when a cell was filled."""
    filled, used = False, set()
    for o in saved:
        for i, n in enumerate(rows):
            shared = [k for k in o if o.get(k) and n.get(k)]
            if i in used or not shared or any(o[k] != n[k] for k in shared):
                continue
            used.add(i)
            for k in o:
                if o.get(k) and not n.get(k):
                    n[k] = o[k]
                    filled = True
            break
    return filled


def search_body() -> dict:
    """The search form's fields for every incident of MATERIAL_ID (each other filter empty)."""
    return {"changeFocus": "false", "incidentDateFrom": "", "incidentDateTo": "", "reportDateFrom": "",
            "reportDateTo": "", "countyId": "", "city": "", "streetAddress": "", "incidentCauseId": "",
            "materialId": MATERIAL_ID, "action:publicSearch_search": "Search"}


TABLE = re.compile(r'<table\b[^>]*\bid="searchResults"[^>]*>(.*?)</table>', re.S | re.I)
ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
CELL = re.compile(r"<t([dh])\b[^>]*>(.*?)</t\1>", re.S | re.I)
LINK = re.compile(r'publicIncidentDetails_find\.action\?incidentId=(\d+)')


def parse_listing(page: str) -> list[dict]:
    """[{iid, number, address, cause, report_date, report_day}] of the search answer, in the answer's order;
    ValueError when the table is not in the form read (module docstring)."""
    page = page or ""
    if 'id="searchResults"' not in page:
        raise ValueError("the search answer has no results table")
    m = TABLE.search(page)
    if not m or "</tbody>" not in m.group(1):
        raise ValueError("the search answer's results table is not complete")
    body = m.group(1)
    head = re.search(r"<thead\b[^>]*>(.*?)</thead>", body, re.S | re.I)
    cols = [_one_line(c) for _, c in CELL.findall(head.group(1))] if head else []
    if cols != LIST_HEAD:
        raise ValueError(f"the search answer's columns changed: {cols}")
    tbody = body[head.end():]
    rows, ids = [], []
    for r in ROW.finditer(tbody):
        cells = [c for k, c in CELL.findall(r.group(1)) if k.lower() == "d"]
        if not cells:
            continue
        link = LINK.search(cells[0]) if cells else None
        if len(cells) != 4 or not link:
            raise ValueError("a row of the search answer is not the four cells read")
        number = _one_line(cells[0])
        day = report_day(_one_line(cells[3]))
        rows.append({"iid": link.group(1), "number": number, "address": _one_line(cells[1]),
                     "cause": _one_line(cells[2]), "report_date": _one_line(cells[3]), "report_day": day})
        ids.append(link.group(1))
    if sorted(set(LINK.findall(tbody))) != sorted(set(ids)):
        raise ValueError("the search answer links incidents the rows do not account for")
    return rows


def report_day(v: str | None) -> str | None:
    """ISO day of a listing date written M/D/YY ("9/20/26" -> 2026-09-20), else None."""
    full = four_digit(v)
    return F._us_date(full) if full else None


def four_digit(v: str | None) -> str | None:
    """M/D/YY as M/D/YYYY (the search began in 2021: a two-digit year is 20YY); M/D/YYYY as it is; else None."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", (v or "").strip())
    if not m:
        return None
    y = m.group(3)
    return f"{m.group(1)}/{m.group(2)}/{'20' + y if len(y) == 2 else y}"


def check_listing_size(state: dict, rows: list[dict]) -> None:
    """ValueError when a listing holds fewer than half the incidents already saved: a short answer is a failed read,
    never a reason to mark saved incidents unlisted."""
    saved = state.get("incidents") or {}
    if saved and len(rows) * 2 < len(saved):
        raise ValueError(f"the search answer lists {len(rows)} incidents where {len(saved)} are saved: a short "
                         "answer, the saved incidents stay")


def fold_listing(state: dict, rows: list[dict], at: str) -> int:
    """Merge a read listing into state: a new incident is queued, a changed row marks a read incident for a re-read,
    an incident no longer listed is marked unlisted (its record stays). Returns the new incidents."""
    inc = state.setdefault("incidents", {})
    added, seen = 0, set()
    for row in rows:
        seen.add(row["iid"])
        cur = inc.get(row["iid"])
        if cur is None:
            inc[row["iid"]] = {"row": row, "listed_at": at}
            added += 1
            continue
        old = cur.get("row") or {}
        if cur.get("read_at") and any(old.get(k) != row.get(k) for k in ROW_KEYS):
            cur["changed"] = True
        cur["row"] = row
        cur["listed_at"] = at
        cur.pop("unlisted_since", None)
    for iid, r in inc.items():
        if iid not in seen and not r.get("unlisted_since"):
            r["unlisted_since"] = at
    return added


# ---------------------------------------------------------------- the incident page

def _label_value(page: str, label: str) -> str | None:
    """The value cell after a bold label ("<b>County</b>:"), as text; None when the label is not on the page."""
    m = re.search(rf"<b>\s*{re.escape(label)}\s*</b>\s*:\s*</div>\s*<div\b[^>]*>(.*?)</div>", page, re.S | re.I)
    return _one_line(m.group(1)) if m else None


def _section(page: str, start: str, end: str) -> str:
    i = page.find(start)
    j = page.find(end, i + 1) if i >= 0 else -1
    if i < 0 or j < 0:
        raise ValueError(f"the incident page has no {start} section")
    return page[i:j]


DETAIL_TEXT = re.compile(r'<div class="col-xl-8 col-lg-8 col-md-8 col-sm-8 text-left">(.*?)</div>', re.S)


def _cells(classes: list[str]) -> re.Pattern:
    return re.compile(r"\s*".join(rf'<div class="{re.escape(c)}">(.*?)</div>' for c in classes), re.S)


# the field-data tables, each by its label, its cells' classes and its head row
TABLES = {
    "materials": ("Materials</div>", ("material", "quantity", "units", "comments"),
                  _cells(["col-lg-5 col-md-5 col-sm-12 text-left", "col-lg-2 col-md-2 col-sm-12 text-left",
                          "col-lg-1 col-md-1 col-sm-12 text-left", "col-lg-4 col-md-4 col-sm-12 text-left"])),
    "observations": ("Observations</div>", ("observation", "work_date"),
                     _cells(["col-lg-7 col-md-7 col-sm-12 text-left", "col-lg-3 col-md-3 col-sm-12 text-left"])),
    "contacts": ("On Scene Contact</div>", ("name", "association", "phone", "email"),
                 _cells(["col-lg-3 col-md-3 col-sm-2 text-left"] * 4)),
}
TABLE_LABELS = ("Materials</div>", "Observations</div>", "On Scene Contact</div>", "Photos Collected</div>")
ROW_DIV = re.compile(r'<div class="row\s*">(?!\s*<div\b[^>]*>\s*<hr>)')


def _data_rows(seg: str) -> list[str]:
    """The plain rows of a part of the page (class "row", a rule line left out)."""
    return ROW_DIV.findall(seg)


HEADS = {"materials": ["Material", "Quantity", "Units", "Comments"], "observations": ["Observation", "Work Date"],
         "contacts": ["Name", "Association", "Phone", "Email"]}


def _table(seg: str, name: str) -> list[dict]:
    """The rows of a field-data table as {column: text}, in the page's order; a row of empty cells (the page's
    placeholder) is left out. ValueError when the table's label is on the page and its head row is not."""
    label, keys, rx = TABLES[name]
    if label not in seg:
        return []
    part = seg[seg.find(label):]
    ends = [part.find(x, len(label)) for x in TABLE_LABELS if part.find(x, len(label)) > 0]
    part = part[:min(ends)] if ends else part
    rows = [[_clean(c) for c in m.groups()] for m in rx.finditer(part)]
    if not rows or rows[0] != HEADS[name]:
        raise ValueError(f"the incident page's {name} table is not in the form read")
    # every row of the table is read: the head (a plain row only in the material table) and each data row
    if len(_data_rows(part)) != len(rows) - (0 if name == "materials" else 1):
        raise ValueError(f"the incident page's {name} table holds a row the reader cannot read")
    return [dict(zip(keys, r)) for r in rows[1:] if any(r)]


def _field_label(seg: str, name: str) -> str | None:
    """A field-data value after its label (<label for=name>...</label>), as text: every value cell up to the next
    label, joined ("EER Time On Scene: 11/1/22 | 11/1/22 16:00" -> "11/1/22 11/1/22 16:00"); None when absent."""
    m = re.search(rf'<label\b[^>]*for="?{name}"?[^>]*>.*?</label>\s*</b>\s*</div>((?:\s*<div\b[^>]*>[^<]*</div>)+)',
                  seg, re.S | re.I)
    return (_one_line(m.group(1)) or None) if m else None


def parse_field_data(seg: str) -> dict | None:
    """The Field Data Details section: None when the page says "No field data collected", else {eer_time_on_scene,
    contractor_time_on_scene, weather, temperature, product_released, materials [{material, quantity, units,
    comments}], observations [{observation, work_date}], contacts [{name, association, phone, email}], photos
    [names]}, as written."""
    if re.search(r"No field data collected", seg):
        return None
    out = {"eer_time_on_scene": _field_label(seg, "eerTimeOnScene"),
           "contractor_time_on_scene": _field_label(seg, "contractorTimeOnScene"),
           "weather": _field_label(seg, "weatherCondition"), "temperature": _field_label(seg, "temperature"),
           "product_released": _field_label(seg, "productReleased")}
    for name in TABLES:
        out[name] = _table(seg, name)
    i = seg.find("Photos Collected</div>")
    out["photos"] = [_one_line(x) for x in re.findall(r"<a\b[^>]*displayImage[^>]*>(.*?)</a>", seg[i:], re.S)] \
        if i >= 0 else []
    return out


def parse_documents(seg: str) -> list[dict]:
    """[{date, name}] of the Documents Added to Incident section, as written."""
    out = []
    for m in re.finditer(r'<div class="row">\s*<div\b[^>]*>\s*([\d/]+)\s*</div>\s*<div\b[^>]*>\s*<a\b[^>]*>(.*?)</a>',
                         seg, re.S):
        out.append({"date": m.group(1).strip(), "name": _one_line(m.group(2))})
    if len(out) != len(re.findall(r"findDocument\.action", seg)):
        raise ValueError("the incident page lists documents the reader cannot read")
    return out


def parse_incident(page: str) -> dict:
    """The fields of an incident page (module docstring): every DETAIL_LABELS value as written (one line), the
    Additional Details texts in the page's order, the newest first as the page lists them (texts), the field data
    (field_data, None when none was collected) and the documents. ValueError when the page is not an incident page in
    the form read."""
    page = page or ""
    if "Incident Report" not in page or "<b>Incident Number</b>" not in page:
        raise ValueError("not a MERLIN incident page")
    if "<footer" not in page or not re.search(r"</html>\s*$", page):
        raise ValueError("the incident page is cut short (no footer or no end)")
    f = {}
    for key, label in {**DETAIL_LABELS, **OTHER_LABELS}.items():
        v = _label_value(page, label)
        if v is None and key in DETAIL_LABELS:
            raise ValueError(f"the incident page has no {label} field")
        f[key] = v
    if not f["number"]:
        raise ValueError("the incident page gives no Incident Number")
    field = _section(page, "Field Data Details", "Documents Added to Incident")
    # the Additional Details section is on the page only when a text was entered: none is no text
    add = page[page.find("Additional Details"):page.find("Field Data Details")] if "Additional Details" in page else ""
    cells = DETAIL_TEXT.findall(add)
    if len(cells) != len(_data_rows(add)) - (1 if add else 0):       # the section's head is one row
        raise ValueError("the incident page's Additional Details hold a row the reader cannot read")
    f["texts"] = [_clean(t) for t in cells if _clean(t)]
    f["field_data"] = parse_field_data(field)
    docs = page[page.find("Documents Added to Incident"):]
    docs = docs[:docs.find("<footer")] if "<footer" in docs else docs
    f["documents"] = parse_documents(docs)
    check_accounted(page, f)
    return f


# the page's own fixed words around the values read: its headings, labels and placeholders
PAGE_WORDS = ("Incident Report", "Additional Details", "Detail Text", "Field Data Details", "Data Collected",
              "No field data collected.", "EER Time On Scene:", "Contractor Time On Scene:", "Weather Condition:",
              "Temperature:", "Product Released:", "Materials", "Material", *HEADS["materials"], "Observations",
              *HEADS["observations"], "On Scene Contact", *HEADS["contacts"], "Photos Collected",
              "Documents Added to Incident", "Date Added", "Document Name",
              "No additional Documents have been added to this Incident.", "Select a document from the list to view.")
# labelled values on the page that no record uses (the declaration's date and time), accounted for all the same
UNUSED_LABELS = ("Date", "Time")
WORD = re.compile(r"\w+")


def check_accounted(page: str, f: dict) -> None:
    """ValueError when the report part of the page (from its "Incident Report" heading to the end of the form) holds a
    word the reader did not read: every word must be one of the page's own fixed words (PAGE_WORDS), a label read, or
    a value, text, field-data cell, photo or document read. A heading renamed ("Additional Details" as "Additional
    Information") or a block added anywhere makes a failed read, never a read of less."""
    i = page.find("<h1>Incident Report</h1>")
    j = page.find("</form>", i)
    if i < 0 or j < 0:
        raise ValueError("the incident page is cut short (no report form)")
    text = _clean(page[i:j])
    read: list[str] = [w for w in PAGE_WORDS if w in text]          # a fixed phrase counts only where the page has it
    for label in (*DETAIL_LABELS.values(), *OTHER_LABELS.values(), *UNUSED_LABELS):
        read += [f"{label}:", _label_value(page, label) or ""]
    read += [v or "" for k, v in f.items() if isinstance(v, str)]
    read += f.get("texts") or []
    fd = f.get("field_data") or {}
    read += [v for v in fd.values() if isinstance(v, str)] + list(fd.get("photos") or [])
    read += [v or "" for t in TABLES for row in fd.get(t) or [] for v in row.values()]
    read += [v or "" for d in f.get("documents") or [] for v in d.values()]
    left = Counter(WORD.findall(text)) - Counter(WORD.findall(" ".join(read)))
    if left:
        raise ValueError(f"the incident page holds {sum(left.values())} words outside the fields the reader reads "
                         "(a renamed heading or a new block)")


# ---------------------------------------------------------------- the queue and the budget

def note_failure(r: dict, at: str) -> None:
    """A read of incident r failed: its saved fields stay (the shared note_failure: backoff; a page read before is
    left out after MAX_READ_FAILURES). A page never read that fails MAX_READ_FAILURES times is unread_failing: tried
    again once in SLOW_RETRY_H hours."""
    F.note_failure(r, at)
    if not r.get("read_at") and int(r.get("failures") or 0) >= MAX_READ_FAILURES:
        r.pop("retry", None)
        r["unread_failing"] = at


def note_success(r: dict) -> None:
    F.note_success(r)
    for k in ("changed", "unread_failing"):
        r.pop(k, None)


def _days_since(day: str | None, at: str) -> float:
    if not day:
        return float("inf")
    a = datetime.fromisoformat(at.replace("Z", "+00:00")).date()
    return (a - datetime.fromisoformat(day).date()).days


def reread_every_h(row: dict, at: str) -> float | None:
    """Hours between scheduled re-reads of a read incident: REREAD_DAILY_H until REREAD_DAILY_DAYS days after its
    Report Date, REREAD_WEEKLY_H until REREAD_UNTIL_DAYS, then None (no scheduled re-read)."""
    age = _days_since((row or {}).get("report_day"), at)
    if age <= REREAD_DAILY_DAYS:
        return REREAD_DAILY_H
    if age <= REREAD_UNTIL_DAYS:
        return REREAD_WEEKLY_H
    return None


def pages_to_read(state: dict, at: str, budget: int) -> list[str]:
    """[incident id], at most budget: incidents never read (the newest report first), failed reads past their backoff
    (the longest waiting first; at most half the budget while a new incident is queued), read incidents whose listing
    row changed, scheduled re-reads that are due (the longest unread first), then pages never read that keep failing
    (once a week)."""
    retry, new, changed, due, slow = [], [], [], [], []
    for iid, r in (state.get("incidents") or {}).items():
        if r.get("not_reread") and r.get("read_at"):
            continue
        day = (r.get("row") or {}).get("report_day") or ""
        if r.get("unread_failing"):
            if F._hours_since(r.get("failed_at"), at) >= SLOW_RETRY_H:
                slow.append((r.get("failed_at") or "", iid))
            continue
        if r.get("failures"):
            if F._hours_since(r.get("failed_at"), at) < F.retry_wait_h(int(r["failures"])):
                continue
            retry.append((r.get("failed_at") or "", iid))
        elif not r.get("read_at"):
            new.append((day, int(iid)))
        elif r.get("changed"):
            changed.append((r.get("read_at") or "", iid))
        else:
            every = reread_every_h(r.get("row") or {}, at)
            if every is not None and F._hours_since(r.get("read_at"), at) >= every:
                due.append((r.get("read_at") or "", iid))
    retry.sort()
    new.sort(reverse=True)
    changed.sort()
    due.sort()
    slow.sort()
    budget = max(budget, 0)
    first = [str(i) for _, i in new][:budget]
    retries = [i for _, i in retry][:budget // 2 if new else budget]
    picked = first + retries + [i for _, i in changed] + [i for _, i in due] + [i for _, i in slow]
    return picked[:budget]


# ---------------------------------------------------------------- the network

def get_page(url: str, counter: Requests) -> str:
    """An incident page by the shared transport (common.http_get), counted: one request is taken before it is sent and
    the transport takes one for each further request."""
    time.sleep(PAUSE_S)
    counter.take()
    r = http_get(url, get=requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    return r.text


def post_listing(counter: Requests, session=None) -> str:
    """The search answer: one POST, counted; a redirect is a failed read."""
    time.sleep(PAUSE_S)
    counter.take()
    r = (session or requests).post(SEARCH_URL, data=search_body(), headers={**HEADERS, "Referer": SEARCH_URL},
                                   timeout=(20, 120), allow_redirects=False)
    if r.is_redirect:
        raise ValueError("the incident search answered with a redirect, not the results")
    r.raise_for_status()
    return r.text


# ---------------------------------------------------------------- which incidents are farm waste

# Evidence is read clause by clause (own_clauses): the shared sentences (clauses) and their parts (parts), each cut
# again at a subordinating word (SUBORDINATE), so that a negation covers only the assertion of its own clause: "No fish
# kill was observed | after manure entered Turkey Creek".
SUBORDINATE = re.compile(r"\s*,?\s*\b(?:after|when|whenever|while|because|since|until|before|once|without|unless|if)\b"
                         r"\s*,?\s*", re.I)
# "Lagoon No. 2" is a number, not a negation
NUMBER_SIGN = re.compile(r"\bno\.?\s*(?=\d)", re.I)
# a clause that says the waste was released: the shared release verbs (RELEASE: entered, ran, flowed, discharged,
# released, spilled, pumped, leaked, overflowed ...), their nouns ("a manure release", "the discharge"), applied or
# spread on land, dumped, found or seen, and a load that overturned or wrecked ("a truck carrying chicken manure
# overturned")
EVIDENCE_VERB = re.compile(rf"\b(?:{S.RELEASE}|releases?|spills?|overflows?|discharges?|"
                           r"appl(?:y|ies|ied|ying|ication)|spread(?:s|ing)?|dump(?:s|ed|ing)?|pumps?|"
                           r"found|observed|discovered|identified|seen|overturn(?:ed|s)?|wreck(?:ed|s)?|crash(?:ed|es)?|"
                           r"rolled\s+over|tipped(?:\s+over)?)\b", re.I)
# livestock waste by its own name: manure, litter, slurry, a dairy's milk-house wastewater
LIVESTOCK_WORD = re.compile(r"\b(?:manure|litter|slurry|milk\s*-?\s*house\s+(?:waste\s*-?\s*water|waste))\b", re.I)
# the animal words that name a livestock operation (the shared animal words without the names of meat and eggs:
# "Best Beef facility" is a packer, "beef processing facility" a plant)
_SOURCE_ANIMAL = "|".join(a for alt in S._ANIMAL_ALT.values() for a in alt.split("|")
                          if a not in ("beef", "pork", "egg", "eggs"))
# a livestock operation stated as the source: a CAFO, an animal feeding operation, a feedlot, a dairy, or an animal word
# before an operation word ("hog farm", "swine production facility", "turkey barn", "cattle confinement")
LIVESTOCK_SOURCE = re.compile(
    rf"\b(?:CAFOs?|AFOs?|(?:concentrated\s+)?animal\s+feeding\s+operations?|feedlots?|dair(?:y|ies)|"
    rf"(?:{_SOURCE_ANIMAL})\s+(?:[\w-]+\s+){{0,2}}?(?:farms?|barns?|confinements?|operations?|facilit(?:y|ies)|"
    rf"houses?|buildings?|sites?|units?|lots?))\b", re.I)
# a waste word that is livestock waste only beside its livestock source in the same clause: "A dairy lagoon
# overflowed", "Sludge from the CAFO lagoon", "a nearby CAFO had discharged their waste"
OPERATION_WASTE = re.compile(r"\b(?:lagoons?|pits?|basins?|effluent|sludge|waste\s*-?\s*waters?|wastes?)\b", re.I)
# a processing context: waste a clause ties to one of these is a plant's, not livestock waste
PROCESSING_WORD = re.compile(r"\b(?:slaughter\w*|packers?|packing|processing|process\s+water|render\w*|blood|fats?|"
                             r"grease|hides?|fleshings?|tanning|kill\s+floor|plants?|lift\s+stations?|residuals?|"
                             r"industrial|meat)\b", re.I)
# a processor's name, used only to name the reason an incident is not kept
PROCESSOR_PARTY = re.compile(r"\b(?:foods?|packers?|packing|processing|processors?|rendering|grease)\b", re.I)
CARCASS_WORD = re.compile(r"\b(?:carcass(?:es)?|dead\s+(?:cattle|cows?|calves|hogs?|pigs?|swine|chickens?|turkeys?|"
                          r"poultry|animals?|livestock)|perished)\b", re.I)
AGRICULTURAL = re.compile(r"^\s*Agricultural Facility\b", re.I)
# a Property Use that names a livestock CAFO ("Agricultural Facility-Concentrated Animal Feeding Operation-Swine", and
# its cattle, dairy and poultry forms): the department's coded statement of the place, so it may stand as the source of
# an operation-waste word; "Agricultural Facility-Other" and a non-concentrated operation name no livestock CAFO
CAFO_USE = re.compile(rf"^\s*Agricultural\s+Facility\s*-\s*(?:Concentrated\s+Animal\s+Feeding\s+Operation|CAFO)\s*-\s*"
                      rf"(?:{_SOURCE_ANIMAL})\s*$", re.I)


def own_clauses(text: str) -> list[str]:
    """The clauses of a text, each read on its own: the shared sentences (clauses) and parts (parts), each cut again at
    a subordinating word (SUBORDINATE)."""
    out = []
    for c in S.clauses(text or ""):
        for p in S.parts(c):
            out += [q.strip(" ,") for q in SUBORDINATE.split(p) if q.strip(" ,")]
    return out


def _words(rx: re.Pattern, clause: str) -> list[str]:
    return [re.sub(r"\s+", " ", m.group(0)) for m in rx.finditer(clause)]


def evidence_in(clause: str, use: str | None = None) -> dict | None:
    """{rule, words, processing} when a clause affirms that livestock waste was released, else None. The clause holds a
    release (EVIDENCE_VERB), no negation anywhere in it (the shared NEGATION; "Manure was not released." is none), and
    livestock waste: by its own name or an animal word that qualifies a waste word (the shared ANIMAL_PHRASE's waste
    form: "hog waste", "swine wastewater") -> rule "livestock waste"; or a lagoon, pit, basin, effluent, sludge, waste
    or wastewater beside its livestock source (LIVESTOCK_SOURCE) or, with use, a Property Use that names a livestock
    CAFO (CAFO_USE) -> rule "operation waste" ("Wastewater from a tomato farm" names no livestock; "The lagoon
    overflowed into the creek." at a swine CAFO is the CAFO's). processing lists the clause's processing words (PROCESSING_WORD): such waste is a
    plant's ("Poultry wastewater from the processing plant entered Turkey Creek.")."""
    q = NUMBER_SIGN.sub("number ", clause)
    if S.NEGATION.search(q) or not EVIDENCE_VERB.search(q):
        return None
    words = _words(LIVESTOCK_WORD, q) + [re.sub(r"\s+", " ", m.group(0)) for rx in S.ANIMAL_PHRASE.values()
                                         for m in rx.finditer(q) if m.group("waste")]
    rule = "livestock waste"
    if not words:
        source = _words(LIVESTOCK_SOURCE, q) or ([f"Property Use: {use.strip()}"] if use and CAFO_USE.match(use) else [])
        waste = _words(OPERATION_WASTE, q)
        if not (source and waste):
            return None
        words, rule = waste + source, "operation waste"
    return {"rule": rule, "words": list(dict.fromkeys(words)), "processing": _words(PROCESSING_WORD, q)}


def farm_class(f: dict) -> dict:
    """{kept, rule, reason, words} for an incident's fields, by fixed rules, never a model (module docstring, "Which
    incidents are farm waste"): kept when a clause of the narrative (each text, each field observation and the
    comments of the animal-waste material lines) affirms a release of livestock waste (evidence_in) and does not tie it
    to processing. The Property Use never decides alone: one that names a livestock CAFO may stand as the source of an
    operation-waste word in such a clause; the party's name only labels a reason."""
    texts = narrative(f)
    use = f.get("property_use") or ""
    found = [e for t in texts for c in own_clauses(t) for e in [evidence_in(c, use)] if e]
    kept = [e for e in found if not e["processing"]]
    if kept:
        rule = "livestock waste" if any(e["rule"] == "livestock waste" for e in kept) else "operation waste"
        return {"kept": True, "rule": rule, "words": list(dict.fromkeys(w for e in kept for w in e["words"])),
                "reason": "the narrative names livestock waste" if rule == "livestock waste" else
                "the narrative names a livestock operation's waste"}
    joined = "\n".join(texts)
    processing = [w for e in found for w in e["processing"]] + [m.group(0) for m in PROCESSING_WORD.finditer(joined)]
    carcass = [m.group(0) for m in CARCASS_WORD.finditer(joined)]
    if carcass and not found:
        return {"kept": False, "rule": None, "words": carcass, "reason": "carcasses"}
    processing += [m.group(0) for m in PROCESSOR_PARTY.finditer(f.get("party") or "")]
    if processing:
        return {"kept": False, "rule": None, "words": list(dict.fromkeys(processing)),
                "reason": "processing_or_packing_waste"}
    return {"kept": False, "rule": None, "words": [], "reason": "material_class_only"}


# ---------------------------------------------------------------- the record

ANIMAL_WASTE_LINE = re.compile(r"^\s*Water Pollutant\s*-\s*Animal Waste\s*$", re.I)
NO_PARTY = re.compile(r"^\s*(?:unknown(?:\s+organization)?|n/?a|none)?\s*$", re.I)


def waste_lines(f: dict) -> list[dict]:
    """The field data's material lines of the animal-waste class, in the page's order."""
    return [m for m in ((f.get("field_data") or {}).get("materials") or [])
            if ANIMAL_WASTE_LINE.match(m.get("material") or "")]


def narrative(f: dict) -> list[str]:
    """The incident's own words, in the page's order: each Additional Details text, each field observation, then the
    comments of the animal-waste material lines; empty and repeated texts left out."""
    fd = f.get("field_data") or {}
    out = list(f.get("texts") or []) + [o.get("observation") or "" for o in fd.get("observations") or []] + \
        [m.get("comments") or "" for m in waste_lines(f)]
    seen, keep = set(), []
    for t in out:
        k = re.sub(r"\s+", " ", t).strip().lower()
        if k and k not in seen:
            seen.add(k)
            keep.append(t.strip())
    return keep


def clock(v: str | None) -> str | None:
    """HH:MM (24 hours) of a page time "3:00:00 PM"; None when the cell holds no time in that form."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*([AP])\.?M\.?", (v or "").strip(), re.I)
    if not m or not 1 <= int(m.group(1)) <= 12 or int(m.group(2)) > 59:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).upper() == "P" else 0)
    return f"{h:02d}:{m.group(2)}"


def local(day: str | None, time_: str | None) -> tuple[str | None, str | None]:
    """(ISO with Central offset, precision) of a page date (M/D/YY) and time, by the shared clock helper and its
    daylight-change rule (ia_dnr_focomp.local_time): a clock the spring change skips keeps the standard offset as
    typed, a clock the fall change repeats is the first one."""
    full = four_digit(day)
    return F.local_time(full, clock(time_)) if full else (None, None)


RANGE = re.compile(r"^\s*(\d{1,2}/\d{1,2}/\d{2,4})\s*(?:(?:-|–|to|through|thru)\s*(\d{1,2}/\d{1,2}/\d{2,4}))?\s*$",
                   re.I)


def incident_range(v: str | None) -> tuple[str | None, str | None, bool]:
    """(first day, last day, readable) of the Incident Date Range as written: "9/20/26" is a single day (no last day);
    "9/20/26 - 9/22/26" (or "to", "through") gives both; empty is (None, None, True); any other text is unreadable and
    gives neither."""
    t = (v or "").strip()
    if not t:
        return None, None, True
    m = RANGE.match(t)
    if not m or not four_digit(m.group(1)) or (m.group(2) and not four_digit(m.group(2))):
        return None, None, False
    return m.group(1), m.group(2), True


def times(f: dict) -> dict:
    """{started_at, precision, start_basis, reported_at, ended_at, end_note} by the module docstring's rule."""
    first, last, readable = incident_range(f.get("incident_range"))
    out = {"end_note": None}
    if first:
        out["started_basis"] = "incident"
        out["started_at"], out["precision"] = local(first, f.get("incident_time"))
        out["start_basis"] = "the Incident Date Range and Incident Time" if out["precision"] == "minute" else \
            "the Incident Date Range (the page gives no Incident Time)"
    else:
        out["started_basis"] = "discovered"
        out["started_at"], out["precision"] = local(f.get("discovery_date"), f.get("discovery_time"))
        out["start_basis"] = ("the Discovery Date and Discovery Time: the page gives no incident date"
                              if readable else "the Discovery Date and Discovery Time: the Incident Date Range "
                              f"\"{f.get('incident_range')}\" is not a date the reader can read")
    out["reported_at"], _ = local(f.get("report_date"), f.get("report_time"))
    out["ended_at"] = None
    if last:
        end, _ = local(last, None)
        start_day, _ = local(first, None)
        if end and start_day and end > start_day:
            out["ended_at"] = end
        else:
            out["end_note"] = f"the Incident Date Range \"{f.get('incident_range')}\" ends on its first day: no end"
    return out


def animal_from(f: dict, texts: list[str]) -> tuple[str, str | None]:
    """(animal, basis) by the shared animal rule (ia_dnr_focomp_spills.animal_of), never a model: the Property Use
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Swine" -> swine), then the narrative (an animal word
    that qualifies the waste or the operation: "hog manure", "chicken manure", "swine wastewater"), then the
    responsible party's name; the basis names the field."""
    use = f.get("property_use") or ""
    a, _ = S.animal_of(use, None, None, [])
    if a != "not stated":
        return a, f'the Property Use: "{use}"'
    a, b = S.animal_of(None, None, None, texts)
    if a != "not stated":
        return a, (b or "").replace("the incident statement", "the narrative", 1).replace("a staff note",
                                                                                          "the narrative", 1)
    party = f.get("party") if not NO_PARTY.match(f.get("party") or "") else None
    a, b = S.animal_of(None, party, None, [])
    return a, b


# Who speaks in an incident's texts (kind_of, module docstring "record_kind"): the department's own staff, another
# official responder, the party responsible, or anyone else
DEPT = (r"(?:MoDNR|Missouri\s+Department\s+of\s+Natural\s+Resources?|the\s+department(?:'s|’s)\s+(?:[\w-]+\s+){0,3}?"
        r"(?:Regional\s+Office|staff|Section)|(?:[\w-]+\s+)?Regional\s+Office\s+(?:\((?-i:[A-Z]{3,4})\)\s+)?staff|"
        r"(?-i:NERO|KCRO|SLRO|SERO|SWRO|CRO|SOSCs?)|State\s+On[-\s]Scene\s+Coordinators?)")
RESPONDER = (r"(?:(?-i:MDC)|Missouri\s+Department\s+of\s+Conservation|conservation\s+agents?|(?:highway|state)\s+patrol|"
             r"troopers?|sheriff\S*|deput(?:y|ies)|police|fire\s+(?:department|dept\.?|chief|district|crew))")
SEEN = r"(?:observed|noticed|found|saw|traced|concluded|confirmed|documented|identified|discovered)"
REPORTED = r"(?:reported|reports|called\s+(?:and\s+reported|to\s+report)|contacted\s+[^.;]{0,40}?\bto\s+report)"
_THIRD = S.THIRD_PARTY
# another's account told right after the official's verb: "reported that a citizen saw ...", "reported that the caller
# ...", "reported that they had received a concern ..."
RETOLD = re.compile(rf"^\s*(?:that\s+)?(?:(?:a|an|the|one)\s+)?(?:(?:[\w-]+\s+)?(?:{_THIRD})|callers?|"
                    r"individual|reporting\s+party|concerns?|complaints?)\b|"
                    r"^\s*(?:that\s+)?(?:he|she|they|it|staff)\s+(?:had\s+|has\s+|have\s+)?received\b", re.I)
# the same between the official and the verb: "The sheriff reported that a citizen saw ..." (the official's own "he",
# "she" or "they" after its report stays the official: "Agent reported he observed ...")
GAP_TOLD = re.compile(rf"\b(?:reported|reports|said|says|stated|states|told|advised|indicated)\s+(?:that\s+)?"
                      rf"(?!(?:he|she|they|staff|it)\b)\w+|\b(?:{_THIRD}|callers?)\b", re.I)
AHEAD = re.compile(r"\b(?:will|would|shall|to\s+(?:investigate|confirm|determine|verify|see)|on\s+the\s+way|en\s+route|"
                   r"in\s+route|is\s+responding|are\s+responding)\b", re.I)
RELEASE_OR_KILL = re.compile(r"\b(?:discharg\w*|releas\w*|spill\w*|overflow\w*|leak\w*|run-?off|flow(?:ed|ing)|"
                             r"entering|draining|running|fish\s+kill)\b", re.I)
# the verb's own object: what follows it to the next comma, semicolon, "and" or "but"
OBJECT_END = re.compile(r"\s*[,;]|\s+(?:and|but)\s+", re.I)
NEGATED = re.compile(r"\b(?:no|not|never|nor|none|without)\b|n't", re.I)
# the party's own report: the caller tells of a release from its own place ("to report a manure release from a pit
# fan at their west-side breeding department"), or the responsible party reports (the shared PARTY_REPORT)
OWN_PLACE = re.compile(r"\bcaller\b[^.;]{0,80}?\b(?:report\w*|stated|states)\b[^.;]{0,120}?\b(?:from|at)\s+(?:their|our|"
                       r"its)\s+(?!neighbou?r|home\b|house\b|residence\b|propert)", re.I)
# a third party's place or standing beside the shared OTHER_ACCOUNT words: a neighbouring farm, the farm next door, a
# place told by the caller's home, an owner downstream or of a pond, a treatment plant, a party the duty officer
# "cannot verify"
OTHER_PLACE = re.compile(r"\bneighbou?ring\s+(?:[\w-]+\s+){0,2}?(?:farms?|propert\w*|operations?|facilit\w*|"
                         r"landowners?|owners?)\b|\bnext\s+door\b|\bacross\s+the\s+(?:road|street)\b|"
                         r"\bdown\s+the\s+road\b|\b(?:of|from|near|behind|next\s+to|at)\s+(?:her|his|their)\s+"
                         r"(?:address|home|house|residence)\b|\b(?:pond|lake|downstream|upstream|home|house|"
                         r"residence)\s*owners?\b|\b(?:downstream|upstream)\s+(?:residents?|"
                         r"neighbou?rs?|landowners?)\b|\btreatment\s+plant\b|\bcannot\s+verify\b", re.I)
# the shared PARTY_REPORT's "owner", "operator" or "manager" is the responsible party only where the record's
# responsible-party field names it in the same sentence
LOOSE_PARTY = re.compile(r"\b(?:owner|operator|manager|facility|company)\b", re.I)
KIND_BASIS = {
    "finding": "The department's record, with its own staff's finding or report",
    "responder": "The department's record, with a responder's finding",
    "own report": "The department's record, with the responsible party's own report",
    "third party": "Complaint. The record gives a third party's account",
    "undecided": "The department's record of an incident reported to it"}


def _sentences_of(texts: list[str]) -> list[str]:
    return [c for t in texts for c in S.clauses(t or "") if c.strip()]


def _undenied(sentence: str, rx: re.Pattern) -> str | None:
    """The first match of rx in the sentence that no negation earlier in its own part denies ("no neighboring farms
    ..." denies the place; the shared third_party reads the third-party words so)."""
    # a comma, a semicolon or "but" ends a negation's reach ("Caller did not see the spill himself, a man down the
    # road told him ..." keeps "down the road")
    for p in S.parts(sentence) or [sentence]:
        for m in rx.finditer(p):
            if not S._negated_before(p[:m.start()]):
                return m.group(0)
    return None


def _third(sentence: str) -> str | None:
    """A third party in the sentence: the shared third_party (a third-party word that is a person speaking, not denied
    and not only a place's owner), or a third party's place or standing (OTHER_PLACE) no negation denies."""
    return S.third_party(sentence) or _undenied(sentence, OTHER_PLACE)


def _official(sentence: str, who: str, verbs: str) -> str:
    """"found" when an official of who is the subject of one of verbs in the sentence and its object names a release
    or the waste; "retold" when another's account follows the verb; "blocked" when only a hedge or a step still to
    come stands in the way; "" otherwise (no such subject, a denial before or in the object, an allegation, no release
    named). The object is the verb's own clause, to the next comma, semicolon, "and" or "but"."""
    out = ""
    for m in re.finditer(rf"\b(?P<who>{who})\b(?P<gap>[^.;]{{0,100}}?)\b(?P<v>{verbs})\b", sentence, re.I):
        after = sentence[m.end("v"):]
        obj = OBJECT_END.split(after, maxsplit=1)[0]
        if NEGATED.search(m.group("gap")) or NEGATED.search(obj) or S.RELAYED.search(sentence):
            continue
        if RETOLD.search(after) or GAP_TOLD.search(m.group("gap")):
            out = out or "retold"
            continue
        if not (RELEASE_OR_KILL.search(obj) or S.WASTE_NAMED.search(obj)):
            continue
        if AHEAD.search(m.group("gap")) or AHEAD.search(obj) or S.HEDGE.search(obj):
            out = "blocked"
            continue
        return "found"
    return out


def _party_report(sentence: str, party: str | None) -> bool:
    """The party's own report by the shared party_report (never an owner of another's place, nor a report another
    person tells), in a sentence with no third party (_third); an "owner", "operator", "manager", "facility" or
    "company" only where the sentence names the record's responsible party."""
    said = S.party_report([sentence])
    if not said or _third(sentence):
        return False
    if LOOSE_PARTY.search(said):
        names = [w for w in re.findall(r"[A-Za-z]{4,}", party or "") if w.lower() not in
                 {"farm", "farms", "llc", "inc", "unknown", "organization", "none"}]
        return bool(names) and any(re.search(rf"\b{re.escape(w)}\b", sentence, re.I) for w in names)
    return True


def kind_of(texts: list[str], party: str | None = None) -> dict:
    """{kind, rule, words, undecided} of an incident by who speaks in its texts (module docstring "record_kind"), by
    fixed rules in this order: the department's own staff report or find a release ("finding"); another official
    responder finds one ("responder"); the party reports its own ("own report"); a third party's account, with no
    official's own report of the release and no official's finding held back only by a hedge or a step to come
    ("third party", a complaint); else the department's record, undecided. party: the record's responsible-party
    field."""
    sents = _sentences_of(texts)
    blocked = None
    for rule, who, verbs in (("finding", DEPT, rf"{SEEN}|{REPORTED}"), ("responder", RESPONDER, SEEN)):
        for s in sents:
            got = _official(s, who, verbs)
            if got == "found":
                return {"kind": "agency_record", "rule": rule, "words": s.strip(), "undecided": None}
            if got == "blocked":
                blocked = blocked or s.strip()
    for s in sents:
        if (OWN_PLACE.search(s) and not _third(s)) or _party_report(s, party):
            return {"kind": "agency_record", "rule": "own report", "words": s.strip(), "undecided": None}
    third = next((s.strip() for s in sents if _third(s)), None)
    told = next((s.strip() for s in sents if _official(s, RESPONDER, REPORTED) not in ("retold",) and
                 re.search(rf"\b{RESPONDER}\b[^.;]{{0,60}}?\b{REPORTED}\b", s, re.I) and not S.RELAYED.search(s)),
                None)
    if third and not told and not blocked:
        return {"kind": "complaint", "rule": "third party", "words": third, "undecided": None}
    if blocked:
        why = "an official's words of the release are hedged or still to come"
    elif third:
        why = ("an official's report beside a third party's account, and the record does not say the official saw "
               "the release")
    else:
        why = "the words do not settle who saw or reported the release"
    return {"kind": "agency_record", "rule": "undecided", "words": blocked or (told if third else None),
            "undecided": why}


def water_answer(texts: list[str]) -> dict:
    """{answer, words, waterbody_text, hedged_words, drain_words} of the narrative by the shared clause rules
    (ia_dnr_focomp_spills.water_reached and drain_entered, imported unchanged; a text in capitals read through its
    reading copy and quoted in the source's own words)."""
    w = S.water_reached([], texts)
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), sentences) if w["answer"] != "no" else None
    return {**w, "drain_words": drain}


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the animal-waste lines. quantity_as_written lists every line's
    quantity and units as written ("50 gallons"; "50 gallons; unknown gallons") when any line's quantity holds a
    number; a quantity with no number on every line ("unknown") gives none. volume_gal and volume_text only when every
    line has a plain number above zero and every unit is gallons: "50 gallons" with "unknown gallons" is no total."""
    pairs = [((m.get("quantity") or "").strip(), (m.get("units") or "").strip()) for m in lines]
    if not any(re.search(r"\d", q) for q, _ in pairs):
        return {}
    out = {"quantity_as_written": "; ".join(" ".join(x for x in p if x) for p in pairs if any(p))}
    nums = [float(q.replace(",", "")) if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", q) else None for q, _ in pairs]
    if pairs and all(n is not None and n > 0 for n in nums) and \
            all(re.fullmatch(r"gal(?:lon)?s?\.?", u, re.I) for _, u in pairs):
        total = sum(nums)
        out["volume_gal"] = total
        n = f"{total:,.2f}".rstrip("0").rstrip(".")
        out["volume_text"] = f"{n} {'gallon' if total == 1 else 'gallons'}"
    return out


def _coord(v) -> float | None:
    t = str(v or "").strip()
    return float(t) if re.fullmatch(r"-?\d+(?:\.\d+)?", t) and float(t) != 0 else None


def make_record(iid: str, f: dict, row: dict, at: str) -> dict | None:
    """The farm_release record of an incident's fields (parse_incident) and its listing row; None when the rule of
    "Which incidents are farm waste" does not keep it."""
    cls = farm_class(f)
    if not cls["kept"]:
        return None
    texts = narrative(f)
    w = water_answer(texts)
    kind = kind_of(texts, f.get("party"))
    if kind["kind"] == "complaint" and w["answer"] == "yes":
        # a third party's account reaches no water: its words stay in raw._water_words
        w = {**w, "answer": "not stated", "words": None, "waterbody_text": None, "drain_words": None,
             "hedged_words": ". ".join(x for x in (w.get("words"), w.get("hedged_words")) if x) or None}
    t = times(f)
    lines = waste_lines(f)
    q = quantity(lines)
    animal, basis = animal_from(f, texts)
    use = f.get("property_use") or ""
    party = None if NO_PARTY.match(f.get("party") or "") else f["party"]
    farm = {"record_kind": kind["kind"],
            "material_as_written": "; ".join(dict.fromkeys(m["material"] for m in lines)) or MATERIAL,
            "animal": animal, "water_reached": w["answer"]}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if f.get("cause"):
        farm["cause_as_written"] = f["cause"]
    if party and AGRICULTURAL.search(use):
        farm["facility_as_written"] = party
    fish = W.fish_kill_of(texts)
    if fish is not None:
        farm["fish_kill"] = fish
    lat, lon = _coord(f.get("lat")), _coord(f.get("lon"))
    if lat is None or lon is None:
        lat = lon = None
    fd = f.get("field_data") or {}
    raw = {"incident_number": f.get("number"), "incident_id": iid, "state": "MO",
           "county": f"{f['county']} County" if f.get("county") else None, "city": f.get("city") or None,
           "address": f.get("address") or None, "region": f.get("region") or None,
           "listing_address": row.get("address"), "property_use": use or None, "incident_cause": f.get("cause"),
           "responsible_party": f.get("party") or None, "responsible_party_contact": f.get("party_contact") or None,
           "discovery": " ".join(x for x in (f.get("discovery_date"), f.get("discovery_time")) if x) or None,
           "report": " ".join(x for x in (f.get("report_date"), f.get("report_time")) if x) or None,
           "incident_date_range": f.get("incident_range") or None, "incident_time": f.get("incident_time") or None,
           "start_basis": t["start_basis"],
           "point_basis": ("Latitude and Longitude as the page gives them (decimal degrees; the page states no "
                           "datum and does not say whether the point is the release's or the facility's)"),
           "narrative": "\n\n".join(texts) or None, "texts": f.get("texts") or [],
           "field_data": fd or None, "documents": f.get("documents") or [],
           "farm_rule": {"rule": cls["rule"], "basis": cls["reason"], "words": cls["words"]},
           "petroleum_storage_tank_insurance_fund": f.get("pstif"), "hazardous_substance_declaration": f.get("hsd"),
           "time_zone": TZ_NAME,
           "date_basis": ("Incident Date Range and Incident Time as the department entered them, else Discovery Date "
                          "and Time; Report Date and Time is when the spill line received the report; Central time"),
           "_read_at": at}
    raw["record_kind_basis"] = KIND_BASIS[kind["rule"]] + (f': "{kind["words"]}".' if kind.get("words") else ".")
    if kind["undecided"]:
        raw["_record_kind_undecided"] = kind["undecided"]
    if t["started_at"]:
        raw["started_basis"] = t["started_basis"]     # the source's word for the time used as the start
    if t["ended_at"]:
        raw["ended_at_precision"] = "day"      # the range's last day, counted to the end of that day
    if t["end_note"]:
        raw["end_note"] = t["end_note"]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the report says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if row.get("unlisted_since"):
        raw["_unlisted_since"] = row["unlisted_since"]
    material = "; ".join(m["material"] for m in fd.get("materials") or [] if m.get("material")) or MATERIAL
    return event(source_id=SOURCE_ID, source_record_id=iid, event_type="farm_release", status="unknown",
                 waterbody_text=w.get("waterbody_text"), lat=lat, lon=lon, coord_source="source" if lat else None,
                 started_at=t["started_at"], ended_at=t["ended_at"], time_precision=t["precision"],
                 reported_at=t["reported_at"], published_at=None, source_updated_at=None, fetched_at=at,
                 material=material, volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag="unknown", authority=AUTHORITY, source_url=DETAIL_URL.format(iid=iid), raw=raw,
                 parse_error=None if t["started_at"] else "no incident or discovery date the reader can read",
                 farm=farm)


def records(state: dict) -> tuple[list[dict], dict]:
    """(records, not kept): one record per saved incident the rule keeps; the others counted by reason, with their
    ids."""
    out, left = [], {}
    for iid, r in sorted((state.get("incidents") or {}).items(), key=lambda kv: int(kv[0])):
        f = r.get("fields")
        if not f:
            continue
        rec = make_record(iid, f, dict(r.get("row") or {}, unlisted_since=r.get("unlisted_since")), r.get("read_at"))
        if rec is None:
            left.setdefault(farm_class(f)["reason"], []).append(iid)
            continue
        out.append(rec)
    return out, left


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _pairs(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("=")
            out[k] = v
    return out


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_path = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    list_file, page_files = _arg(argv, "--listing-file"), _pairs(argv, "--page-file")
    offline = bool(list_file or page_files)
    state = read_json(state_path, {}) or {}
    t0 = time.monotonic()
    counter, errors = Requests(None), []
    rows, listed_ok, added = [], False, 0
    if not offline or list_file:
        try:
            text = Path(list_file).read_text(encoding="utf-8") if list_file else post_listing(counter, session)
            rows = parse_listing(text)
            check_listing_size(state, rows)
            listed_ok = True
        except (requests.RequestException, ValueError, OSError) as e:
            errors.append(f"listing: {error_text(e)}")
            rows = []
    if listed_ok:
        added = fold_listing(state, rows, at)
        state.setdefault("listing", {})["read_at"] = at
    budget = min(int(_arg(argv, "--budget") or PAGE_BUDGET), PAGE_BUDGET)
    inc = state.setdefault("incidents", {})
    todo = [i for i in page_files if i in inc] if offline else pages_to_read(state, at, budget)
    read, failed, saved = 0, 0, []
    for iid in todo:
        if not offline and time.monotonic() - t0 > WALL_S:
            errors.append(f"incident {iid}: not read this run (time limit), queued")
            break
        r = inc[iid]
        try:
            page = Path(page_files[iid]).read_text(encoding="utf-8") if offline else \
                get_page(DETAIL_URL.format(iid=iid), counter)
            fields = parse_incident(page)
            listed = (r.get("row") or {}).get("number")
            if listed and fields["number"] != listed:
                raise ValueError(f"the page is incident {fields['number']}, not {listed}")
            keep_saved(fields, r.get("fields"))
            r.update(fields=fields, read_at=at)
            note_success(r)
            saved.append({"incident_id": iid, **fields})
            read += 1
        except (requests.RequestException, ValueError, OSError) as e:
            note_failure(r, at)
            failed += 1
            errors.append(f"incident {iid}: {error_text(e)}")
    for iid, r in sorted(inc.items()):
        # a failed read waiting for its retry, or a page never read that keeps failing: the feed's health stays
        # marked until the page is read
        if (r.get("retry") or r.get("unread_failing")) and not any(e.startswith(f"incident {iid}:") for e in errors):
            errors.append(f"incident {iid}: an earlier read failed and it has not been read again yet")
    if saved and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "incidents": saved}, indent=1))
    write_json(state_path, state)
    recs, left = records(state)
    unread = sum(1 for r in inc.values() if not r.get("read_at"))
    meta = {"registry_ids": [SOURCE_ID], "url": SEARCH_URL, "material": {MATERIAL_ID: MATERIAL},
            "listed_rows": len(rows), "new_incidents": added, "incidents_known": len(inc), "incidents_unread": unread,
            "pages_read": read, "pages_failed": failed, "page_budget": budget, "requests": counter.made,
            "listing_failed": not listed_ok and (not offline or bool(list_file)),
            "not_farm_waste": {k: len(v) for k, v in sorted(left.items())},
            "not_farm_waste_ids": {k: v for k, v in sorted(left.items())},
            "unread_failing": sorted(i for i, r in inc.items() if r.get("unread_failing")),
            "not_reread": sorted(i for i, r in inc.items() if r.get("not_reread")),
            "unlisted": sorted(i for i, r in inc.items() if r.get("unlisted_since")),
            "record_kinds": {k: sum(1 for r in recs if r["farm"]["record_kind"] == k)
                             for k in ("agency_record", "complaint")},
            "record_kind_undecided": sorted((r["source_record_id"] for r in recs
                                             if r["raw"].get("_record_kind_undecided")), key=int),
            "errors": errors[:20],
            "cadence": f"the search each run (one POST); {budget} incident pages a run: new and changed incidents, "
                       f"then each page daily to {REREAD_DAILY_DAYS} days after its report and weekly to "
                       f"{REREAD_UNTIL_DAYS} days"}
    if not inc or not (listed_ok or read):
        write_events(SOURCE_ID, recs, ok=False, partial=bool(recs), read_failed=True,
                     error="; ".join(errors[:5]) or "nothing read", meta=meta, path=out_path)
        print(f"{SOURCE_ID}: FAILED {errors[:3]}", file=sys.stderr)
        return 1 if not recs else 0
    if errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out_path)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: {len(rows)} listed ({added} new), {read} pages read, {failed} failed, {unread} unread; "
          f"{len(recs)} records, {sum(len(v) for v in left.values())} not farm waste; {counter.made} requests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
