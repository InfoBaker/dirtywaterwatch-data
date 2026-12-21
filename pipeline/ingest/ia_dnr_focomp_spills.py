"""Iowa DNR Field Office Compliance (FOCOMP): the spill records whose material is manure or poultry litter, as reported
farm waste releases -> data/build/events/ia-dnr-focomp-spills.json.

Source
  https://programs.iowadnr.gov/focomp/ (registry ia-dnr-focomp-spills): Iowa DNR's public Field Office Compliance
  application, which "tracks the major actions of FO staff since approximately 2009" (rows from 2000 on are carried
  in). A field office logs each spill reported to it (by the operator or the manure applicator under 567 IAC 65 and
  Iowa Code 455B.386, by a sheriff, a fire department, an anonymous caller or DNR's own staff) as a spill record: one
  page per record (/focomp/Detail/Spill?staffActionId=<id>&stFacID=<site>, stFacID absent when no site is tied), a
  read-only form. No sign-in.

Listing (the spill search; established 2026-12-21)
  GET /focomp/Search/Spills gives the session cookie and the form's hidden __RequestVerificationToken; POST
  /focomp/Search/SpillSearch with that token in the header XSRF-TOKEN (the header RequestVerificationToken answers
  400), the header X-Requested-With: XMLHttpRequest, and the form body MaterialId=<id>&Status=&TransferredToCS=false&
  IsTransportation=false&IsFishKill=false&IsContinuesRelease=false (a false checkbox means "not filtered"). The search
  does filter by material: every row it returns lists that material among its materials. The answer is one HTML table
  with every match, no paging (1,091 manure spills received 2000-02-28 to 2026-12-05, 3.7 MB, on 2026-12-21);
  ReceivedDateStart=MM/DD/YYYY shortens it. The page's Excel export leaves out the open spills and is not used.
  Materials read (MATERIALS): Manure (3869) and Poultry litter (4148). One GET and one POST per material a run: the
  whole history when the last whole listing is FULL_LIST_H hours old or more, else the spills received in the last
  RECENT_DAYS days. A spill a whole listing no longer shows keeps its record (raw._unlisted_since).

Pages read (the budget)
  Each new spill's page is read once, each open spill's again every REREAD_H hours, and a closed spill's again when
  its listing row changes (status, completed date, materials, quantities). Pages a run: PAGE_BUDGET (30) while any
  spill of the history is unread, whatever the bypass reader leaves; once the history is read, PAGE_BUDGET plus the
  report pages the field-office bypass reader (ingest/ia_dnr_focomp.py, run just before this one, same host) left
  unused of its own REPORT_BUDGET in this hour, read from its events file's meta (SHARE_WINDOW_MIN). Within the
  budget, four queues as in that reader, with its retry and backoff helpers and shares: failed re-reads after their
  backoff (retry_wait_h; at most RETRY_SHARE of the budget, at most MAX_READ_FAILURES times, then kept as saved and
  listed in meta.not_reread), new spills received in the last NEW_DAYS days (newest first), open or changed spills due
  a re-read (the longest unread first), and the history from BACKFILL_FROM, newest first, which keeps at least
  BACKLOG_SHARE of the budget. A page never read that fails MAX_READ_FAILURES times is unread_failing: tried again
  once in SLOW_RETRY_H hours, last, and listed in meta.unread_failing. A run stops reading pages after WALL_S seconds.
  Failed reads: a page or a listing whose expected structure is missing (a control of the form, a material line's or
  a staff note's control, the listing's table body, a spill link the rows do not account for) is a failed read, never
  an empty success: the saved record and its notes stay, the failure is counted in meta (pages_failed,
  listing_failed, errors) and the feed's health is false until it reads again. A re-read never replaces a readable
  date with an unreadable or empty one, a manure line with none, or the staff notes with fewer.
  Cost in requests (meta.requests counts every request attempted, a failed one and the transport's further requests
  included): a run makes 3 listing requests (one GET, one POST per material) and up to 30 page requests, 33 at most
  while the history is read (1,097 spills at 30 a run: about 37 hourly runs); a normal run after that makes 3 listing
  requests and the pages of new and open spills (about 10), and once a day the whole listing (3.7 MB) instead of the
  last 120 days.

Records (one per spill record, source_record_id the staffActionId; event_id ia-dnr-focomp-spills:<staffActionId>)
  - event_type farm_release; the record is kept when an active material line is Manure or Poultry litter (by material
    id), else not (counted in meta.not_animal_waste). A spill with several materials (manure and diesel, silage or a
    second manure line) is one record: `material` lists every active line as written ("Manure; Hydraulic Fluid"), the
    farm block and the volume describe every active manure and poultry litter line (Water reached, the last
    paragraph), and raw.materials keeps every line with its medium, quantity and unit.
  - Times (America/Chicago, the field office's clock; raw.time_zone): started_at the Discovered date and time (minute
    precision; with no time, time_precision "day" and the day's start, 00:00, which marks the day only),
    reported_at the Received date and time; a discovery after the receipt is kept as given. A clock the spring change
    skips (2:30 on the second Sunday of March) keeps the standard offset as typed; a clock the fall change repeats
    (1:30 on the first Sunday of November) is read as the first one. No end: the page has no end field and a closed
    case is not the end of a release (raw.closed, raw.completed_date keep DNR's case state). status
    "ongoing" when the field office checked "Continuous Release" (IsContinuesRelease), else "unknown".
  - Point: SpillLocation latitude and longitude as given (coord_source source); the page does not say whether the
    point is the spill's or the farm's (raw.point_basis). Address, township, PLSS section and HUC-12 in raw.
  - Volume: volume_gal the farm lines' quantity when their unit is gal and it is above zero; volume_text the quantity
    in words for gal, lbs, ton and qt; a quantity of 0.00 or blank is not given. estimate_flag unknown (the page does
    not say whether the quantity is an estimate).
  - authority Iowa DNR; source_url the spill's page.
  - farm block: record_kind agency_record. A spill record is the field office's own log of a release reported to it
    and, for most, investigated: that holds for a report from an anonymous caller (IsAnonymous), from DNR staff
    (IsDNRObserver) or a record that names no responsible party, so none of them is a complaint (DNR's complaints are
    a separate search, /focomp/Search/Complaints, not read here). material_as_written the line's material;
    quantity_as_written its quantity and unit as the page gives them ("1500.00 gal"); cause_as_written the incident
    statement; facility_as_written the name of the site the spill is tied to; fish_kill the page's Fish Kill box
    (DNR's fish kill database is the fuller record of kills). animal and animal_basis by fixed words (ANIMAL_WORDS) in
    the material, then the responsible party's name, then the site's name ("Wemark Dairy" -> cattle, "Iowa Select -
    Union Sow" -> swine, "Poultry litter" -> poultry); words of two animals -> mixed; none -> "not stated". The
    narrative is not read for the animal.
  - Responsible party (company or person), the reporter (name, company, title, telephone, e-mail), the staff who
    received and handled it, the staff notes with their dates and senders: in raw, as the page gives them.

Water reached (farm.water_reached), by fixed rules on the page's own words, never by a model
  Read on the material lines' medium, the incident statement and the dated staff notes, clause by clause (a clause
  ends at a full stop, a semicolon or a line break):
  1. yes: a manure or poultry litter line whose medium is "Surface Water" (staffActionId 212039: "Manure tank rollover
     at Vail and 320th, some manure entered intake", medium Surface Water). water_reached_words "Medium: Surface
     Water".
  2. yes: a clause that says the waste went into a water (REACH_INTO: a release verb, then "into" or "to" and a water:
     "release to Four Mile Creek" (216613), "eventually into Buffalo Creek" (218499), "an unknown amount entered into
     the Unnamed Tributary to Roberts Creek" (219092), "into a ditch, and an unnamed tributary to the Rock River"
     (195859)), or that it reached, entered or impacted one or is held in one (REACH_VERB: "Manure reached a water of
     the state and resulted in a fish kill" (209322), "manure impact in the WOS" (184870), "The manure is contained in
     the farm pond" (180912)). Not when the clause has a negation before the water (no, not, never, before, prevent,
     keep), a hedge anywhere (may, might, could, possibly, potential, thought, whether, "check for", "to verify"), a
     finding after the water that it was not seen ("Impact to Richland Creek not observed", 219194), or a water as its
     subject ("The tributary flows into a private farm pond", 218723), and not when the words between the release and
     the water pass to a place that leads on ("into a ditch which leads to a small private farm pond": the ditch, not
     the pond). A water is a creek, river, stream, brook, slough, tributary, lake, pond, reservoir, wetland, marsh,
     "surface water", "water(s) of the state" ("WOS"), a water body, a waterway that is not a grassed waterway, or a
     named Branch, Run or Fork; a ditch, a tile intake, a drain, a culvert, a ravine, a dry creek bed and a grassed
     waterway are not ("ended up in the waterway and tile intake" (218609) and "Manure entered intake" (219712) are not
     stated). A distance to a water ("stopped approximately 500' from the Turkey River" (209953), "about 100 yards
     south of Tipton Creek" (219510), "about 1000ft to a dry creek bed" (196219)) is not a reach.
     water_reached_words the clause; waterbody_text the named water as written ("Four Mile Creek", "Unnamed Tributary
     to Roberts Creek", "tributary of Deep Creek"), none for a water with no name ("a water of the state", "a small
     creek").
  3. no: a clause that plainly says no water was reached or affected (STATED_NONE: "No waterbodies or tile intakes
     impacted." (210370), "did not reach any surface water or drains" (211772), "No manure entered a water of the
     state" (210799), "No waterways were impacted" (219063), "No water was impacted" (213088), "no waters involved"
     (219378), "No direct surface waters impacted" (193853), "The spilled manure was contained before in reached any
     surface water" (217634), "none of the floodwater from the facility made its way to a water of the state"
     (192932)). A finding that something was not seen ("I didn't note any evidence that the spill had entered the the
     creek" (206583), "no visible manure was seen in the creek" (207699), "she did not observe manure entering Coon
     Creek" (168125)) says neither yes nor no. Words only about where water is ("No water or tile intakes nearby", 209490; "No
     drains, or water ways were located near by", 219089) or that the spill was contained, cleaned up or recovered,
     with nothing about water ("Manure was dry and contained in a shallow ditch", "Corn stalks were applied and the
     manure was cleaned up", 219274), are not a no. raw._no_water_reason 'the report says: "<words>"'.
  4. The order of decision. A clause is first cut at its contrast words (but, however, although, though, whereas,
     yet: CONTRAST); a negation or a hedge holds only in its own part.
     (a) A denial holds for the water or the thing it names; an entry to another water in the same record is yes for
         that water: "Manure did not reach Mud Creek but entered Bear Creek" is yes, Bear Creek; "Manure entered Bear
         Creek. No other waters impacted." is yes, Bear Creek; "Manure did not reach Bear Creek" alone is no.
     (b) A denial of something else says nothing about surface water: "No fish kill, but manure reached Bear Creek" is
         yes; "There was no impact to wells" alone is not stated.
     (c) A hedge or an uncertainty either way (HEDGE: may, may not, might, could, possibly, likely, "unknown whether",
         "could not determine", "appeared to") is neither yes nor no: "Manure may not have reached Bear Creek" and "No
         waters of the state or tiles appeared to be impacted" (211408) are not stated; "Manure may have reached
         Richland Creek" (219194) is not stated and keeps the named water in waterbody_text (a place the report names:
         err on the side of safety), its words in raw._water_words. A finding after the water that it was not seen
         there ("Impact to Richland Creek not observed in this area") is neither, and names nothing.
     (d) An entry the words give to another material (OTHER_MATERIAL: diesel, fuel, oil, hydraulic fluid, milk, whey,
         silage, fertilizer ...) is not a farm-waste entry: "Diesel entered Bear Creek. Manure was contained on land."
         is not stated; words that name no material ("The spill entered Bear Creek") or name manure too ("Diesel and
         manure entered Bear Creek") count, since the spill holds manure.
     (e) When two rules disagree and none of the above settles it, the answer is not stated: an entry or the medium
         Surface Water beside a plain "no water" ("Manure entered the creek. No waters of the state were impacted.";
         medium Surface Water with "No waterways were impacted."), or an entry to a water the record also denies
         ("Manure entered Bear Creek. Manure did not reach Bear Creek."). raw._water_words keeps both.
     Otherwise a yes (rules 1 and 2) is yes, and a no (rule 3) with no yes is no. waterbody_text holds the named waters
     the yes clauses name, none of a denied one.
  5. not stated: everything else.
  farm.water_reached is the whole answer: common.event sets raw.reached_water from it (yes True, no False, not stated
  absent; this reader never sets the flag), and the status build reads the block, never the page's words. The farm
  block and the medium rule take every active manure or poultry litter line: material_as_written and
  quantity_as_written list them all ("Manure; Poultry litter", "5000.00 gal; 3.00 ton"); volume_gal is their sum when
  every one is in gallons, volume_text their sum in one unit, else each line's quantity listed.
  Quoted words are the clauses as written, joined by ". ".

Identity and the other Iowa reader
  The bypass reader (ingest/ia_dnr_focomp.py, source ia-dnr-focomp-incoming-reports) reads facility pages and their
  Incoming Report pages only (keyed on incomingReportID) and follows no spill link; this reader reads spill pages
  only (keyed on staffActionId). Their event ids carry their own source ids and never meet.

Run from pipeline/: python -m ingest.ia_dnr_focomp_spills [--budget N] [--since MM/DD/YYYY] [--at ISO]
    [--listing-file MATERIAL_ID=answer.html ...] [--spill-file STAFF_ACTION_ID=page.html ...]
    [--state PATH] [--out PATH] [--raw-dir DIR]
  --since asks for the spills received on or after that day only (a short listing: none is marked unlisted);
  --listing-file and --spill-file read saved answers and pages instead of the network (tests, replays).
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp as F
from ingest.echo_pacing import Requests

SOURCE_ID = "ia-dnr-focomp-spills"
BASE = F.BASE
SEARCH_PAGE = BASE + "/Search/Spills"
SEARCH_POST = BASE + "/Search/SpillSearch"
DETAIL_URL = BASE + "/Detail/Spill?staffActionId={sid}"
MANURE, POULTRY_LITTER = "3869", "4148"
MATERIALS = {MANURE: "Manure", POULTRY_LITTER: "Poultry litter"}
STATE_PATH = BUILD_DIR / "ia-dnr-focomp-spills-state.json"
BYPASS_EVENTS = EVENTS_DIR / f"{F.SOURCE_ID}.json"
TZ_NAME = F.TZ_NAME
AUTHORITY = "Iowa Department of Natural Resources, field office spill records"
PAGE_BUDGET = 30            # spill pages a run while the history is unread; after that, also the bypass reader's leftovers
SHARE_WINDOW_MIN = 90       # the bypass reader's events file written this long ago or less is this hour's run
FULL_LIST_H = 20
RECENT_DAYS = 120
NEW_DAYS = 30
REREAD_H = F.REREAD_H
BACKFILL_FROM = "2000-01-01"
# the queues' shares and the retry bound: the bypass reader's own (ingest/ia_dnr_focomp.py)
RETRY_SHARE = F.RETRY_SHARE
BACKLOG_SHARE = F.BACKLOG_SHARE
MAX_READ_FAILURES = F.MAX_READ_FAILURES
retry_wait_h = F.retry_wait_h
SLOW_RETRY_H = 7 * 24       # a spill never read that failed MAX_READ_FAILURES times is tried again once a week
WALL_S = 420                # page reads stop after this many seconds of the run (the feed's cap is 600)
PAUSE_S = 1.0               # between two requests to the host
FIELDS_VERSION = 1
LIST_HEADER = ["View", "Spill Number", "Spill Location", "County", "Responsible Party", "Staff", "Received Date",
               "Status", "Completed Date", "Material", "Quantity"]
# the spill form's controls a page must carry for its fields to replace an earlier read: a page that drops or renames
# one is a failed read, never a record of nulls
REQUIRED_INPUTS = ("SpillID", "SpillNumber", "StaffActionID", "ReceivedDate", "ReceivedTime", "DiscoveredDate",
                   "DiscoveredTime", "SpillLocation.Latitude", "SpillLocation.Longitude", "Materials[0].MaterialName",
                   "Materials[0].materialID", "Materials[0].Quantity")
REQUIRED_SELECTS = ("IsClosed", "Materials[0].MediumTypeID", "Materials[0].UnitTypeID")
REQUIRED_TEXTAREAS = ("IncidentStatement",)
UNIT_WORDS = {"gal": ("gallon", "gallons"), "lbs": ("pound", "pounds"), "ton": ("ton", "tons"),
              "qt": ("quart", "quarts")}

# ---------------------------------------------------------------- the animal, by fixed words
ANIMAL_WORDS = {
    "cattle": re.compile(r"\b(?:dairy|dairies|beef|cattle|cows?|calf|calves|heifers?|steers?|feedlots?)\b", re.I),
    "swine": re.compile(r"\b(?:hogs?|swine|sows?|pigs?|pork|farrow\w*|finisher)\b", re.I),
    "poultry": re.compile(r"\b(?:poultry|chickens?|turkeys?|broilers?|pullets?|egg|eggs|hens?)\b", re.I),
}

# ---------------------------------------------------------------- water reached, by fixed words
NAMED_KIND = r"(?:Creek|River|Lake|Pond|Branch|Run|Slough|Reservoir|Brook|Fork|Marsh)"
# a named water: capitalised words and a capitalised kind ("Four Mile Creek", "Turkey River", "UT Buck Creek"), with a
# tributary before it in any case ("Unnamed Tributary to Roberts Creek", "a un-named tributary of Roff Creek", "a UT to
# Jones Creek"); the name part is matched case-sensitively, so "going to run" or "the creek" names no water
_NAME = rf"(?-i:(?:[A-Z][\w'’.-]*\s+){{1,4}}{NAMED_KIND})\b"
_TRIB = r"(?:(?:un-?named\s+)?(?:tributary|trib\.?|(?-i:UT))\s+(?:of|to)\s+(?:the\s+)?)"
NAMED_WATER = rf"(?:{_TRIB}?{_NAME})"
NAMED_CASE = re.compile(NAMED_WATER, re.I)
# a water with no name; "run" and "branch" count only in a name, a grassed waterway is a field's, not a water
WATER_NOUN = (r"(?:(?:un-?named\s+)?(?:creeks?|rivers?|streams?|brooks?|sloughs?|tributar(?:y|ies)|tribs?\.?|lakes?|ponds?|"
              r"reservoirs?|wetlands?|marsh|surface\s+waters?|waters?\s+of\s+the\s+state|(?-i:WOS)|"
              r"(?<!grassed\s)(?<!grass\s)waterways?|water\s*ways|water\s*bod(?:y|ies)|waterbod(?:y|ies)))\b")
WATER = rf"(?:{NAMED_WATER}|{WATER_NOUN})"
_ART = r"(?:(?:the|a|an|another|other|any|nearby|adjacent|small|private|farm)\s+)*"
# "into a ditch, and an unnamed tributary to the Rock River": a place and then the water, both reached
_COORD = r"(?:(?:[\w'-]+[\s,]+){1,3}?(?:and|then)\s+)?"
RELEASE = (r"(?:entered|enter(?:s|ing)?|reached|reach(?:es|ing)?|impacted|flow(?:ed|s|ing)?|ran|run(?:s|ning)?|went|"
           r"go(?:es|ing)?|drain(?:ed|s|ing)?|discharg(?:ed|es|ing)|released?|releasing|spill(?:ed|s|ing)?|wash(?:ed|es)|"
           r"seep(?:ed|s|ing)|emptied|pump(?:ed|ing)|leak(?:ed|ing)|travel(?:l?ed|l?ing)|roll(?:ed|ing)|"
           r"ended\s+up|got|made\s+(?:it|its\s+way)|eventually|overflow(?:ed|ing))")
# the words between the release and the water may not pass to another place that leads on ("into a ditch which
# leads to a small private farm pond", "a dry ravine that feeds a UT to Jones Creek"): that says where a place drains,
# not that the waste got there
_GAP = r"(?:(?!\b(?:which|that|leads?|leading|feeds?|feeding|toward|towards|where)\b)[^.;\n]){0,80}?"
# "release to Four Mile Creek", "eventually into Buffalo Creek", "entered into the Unnamed Tributary to Roberts Creek"
REACH_INTO = re.compile(rf"\b{RELEASE}\b{_GAP}\b(?:into|in\s+to|to)\s+{_COORD}{_ART}(?P<w>{WATER})", re.I)
# "Manure reached a water of the state", "impacted Bear Creek", "entered the creek", "The manure is contained in the
# farm pond" (held in a water is in it)
REACH_VERB = re.compile(rf"\b(?:reached|entered|impacted|affected|contained\s+(?:in|within)|impacts?\s+(?:in|to|on))\s+"
                        rf"{_ART}(?P<w>{WATER})",
                        re.I)
# a clause whose subject is a water ("The tributary flows into a private farm pond", "The storm drains into ...")
WATER_SUBJECT = re.compile(rf"^\W*(?:(?:the|this|that|a)\s+)?(?:\w+\s+){{0,2}}?(?:{WATER_NOUN}|storm\s+drains?)\s+"
                           r"(?:flows?|runs?|drains?|leads?|feeds?|empties|goes)\b", re.I)
# a finding after the water that it was not seen there ("Impact to Richland Creek not observed in this area")
NOT_SEEN = re.compile(r"\b(?:not|never)\s+(?:been\s+)?(?:observed|confirmed|found|seen|noted|documented)\b|"
                      r"\bunconfirmed\b", re.I)
NEGATION = re.compile(r"\b(?:no|not|never|nor|none|before|prevent\w*|without|avoid\w*|keep|kept)\b|n't", re.I)
# a hedge or an uncertainty either way (rule 4 (c)): "may have", "may not have", "possibly", "unknown whether", "could not
# determine", "appeared to"; such a clause says neither yes nor no
HEDGE = re.compile(r"\b(?:may|might|could|possibl[ey]|potential(?:ly)?|likely|probabl[ey]|thought|believed?|"
                   r"appear(?:s|ed)?\s+to|seem(?:s|ed)?\s+to|unknown\s+(?:if|whether)|not\s+(?:sure|known|clear|certain)|"
                   r"unclear|uncertain|undetermined|suspect\w*|if\s+any|whether|check(?:ed|ing)?\s+for|"
                   r"to\s+(?:verify|determine|confirm)|threat)\b", re.I)
# a clause is cut at a contrast ("did not reach Mud Creek but entered Bear Creek", "No fish kill, but manure reached
# Bear Creek"): a negation or a hedge holds only in its own part
CONTRAST = re.compile(r"\s*,?\s*\b(?:but|however|although|though|whereas|yet)\b\s*,?\s*", re.I)
# another material named as what moved (rule 4 (d)): "Diesel entered Bear Creek" is not a farm-waste entry; words that
# name no material, or name manure too, count when the spill holds manure
OTHER_MATERIAL = re.compile(r"\b(?:diesel|fuel|gasoline|gas|oil|hydraulic|antifreeze|coolant|milk|whey|silage|"
                            r"fertili[sz]er|anhydrous|ammonia|pesticides?|herbicides?|chemicals?)\b", re.I)
FARM_WORDS = re.compile(r"\b(?:manure|litter|waste|slurry|effluent|lagoon|pit|liquid|solids|spill(?:ed)?|release)\b",
                        re.I)
DISTANCE = re.compile(r"(?:\d[\d,.]*\s*(?:'|feet|foot|ft|yards?|yds?|miles?|mi)\.?(?:\s+(?:to|from|of))?|\bnear(?:by)?|"
                      r"\bfrom|\bof|\bdry|\b(?:due|next|close|adjacent|up|according)\s+to|"
                      r"\btoward(?:s)?|\balong|\bbeside|\babove|\bbelow|\bupstream|\bdownstream)\s*$", re.I)
STATED_NONE = [re.compile(p, re.I) for p in (
    # "No waterbodies or tile intakes impacted", "No intakes or other waters of the state were reportedly impacted",
    # "No direct surface waters impacted"; never "No water or tile intakes nearby" (where water is, not what it got)
    rf"\bno\s+(?:(?:[\w,]+\s+){{1,2}}(?:or|and|nor)\s+)?(?:other\s+|direct\s+)*{WATER_NOUN}[^.;\n]{{0,50}}?"
    r"\b(?:impacted|affected|involved|reached|entered|threatened)\b",
    # "No water was impacted", "no waters involved": a bare "water" only with the
    # verb right after it ("no water in the ditch" says nothing about a water reached)
    r"\bno\s+(?:(?:[\w,]+\s+){1,2}(?:or|and|nor)\s+)?(?:other\s+|direct\s+)*waters?\s+(?:(?:was|were|or|and|nor)\s+"
    r"(?:[\w ]{0,25}?\s)?)?(?:impacted|affected|involved|reached|threatened)\b",
    # "No manure entered a water of the state", "No manure reached a water of the state"
    rf"\b(?:no|none\s+of)\s+(?:\w+\s+){{0,6}}?(?:entered|reached|impacted|affected|made\s+(?:it|its\s+way)\s+(?:in)?to|got\s+(?:in)?to|"
    rf"went\s+(?:in)?to|flowed\s+(?:in)?to)\s+{_ART}{WATER_NOUN}",
    # "did not reach any surface water or drains", "was contained before in reached any surface water"
    rf"\b(?:did\s*n[o']?t|does\s*n[o']?t|was\s+not|were\s+not|has\s+not|have\s+not|never|not|before\s+(?:it\s+|in\s+)?)"
    rf"\s*(?:\w+\s+){{0,2}}?(?:reach|enter|impact|affect|get|go|flow|make\s+it)\w*\b[^.;\n]{{0,25}}?{WATER_NOUN}",
)]
CLAUSE = re.compile(r"[.;\n]+(?:\s|$)|\n")


def clauses(text: str) -> list[str]:
    """The clauses of a text: split at a full stop or semicolon followed by a space or the end, and at line breaks
    ("Hwy 92 & 1" and "U.S. 30" stay whole)."""
    return [c.strip() for c in CLAUSE.split(str(text or "")) if c and c.strip()]


def _named(w: str) -> str | None:
    """The named water of a matched water text ("Four Mile Creek", "Unnamed Tributary to Roberts Creek"), or None for
    a water with no name ("a water of the state", "the creek")."""
    m = NAMED_CASE.search(w)
    if not m:
        return None
    name = m.group(0).strip()
    return re.sub(r"^(?:the|a|an)\s+", "", name, flags=re.I)


def parts(clause: str) -> list[str]:
    """A clause cut at its contrast words (CONTRAST)."""
    return [p.strip() for p in CONTRAST.split(clause) if p and p.strip()]


def _farm_mover(part: str, start: int) -> bool:
    """Whether what moved is farm waste: the words before the release name no other material, or name manure too."""
    subject = part[:start]
    return not OTHER_MATERIAL.search(subject) or bool(FARM_WORDS.search(subject))


def entry_in(part: str) -> tuple[str, str | None] | None:
    """("yes" or "hedged", named water or None) when the part says farm waste went into, reached or is held in a water,
    with no negation before the water and no distance word right before it; "hedged" when the part hedges (HEDGE);
    ("unseen", None) when a finding after the water says it was not seen there; None when it says no entry."""
    if WATER_SUBJECT.search(part):
        return None
    for rx in (REACH_INTO, REACH_VERB):
        for m in rx.finditer(part):
            if NEGATION.search(part[:m.start("w")]) or not _farm_mover(part, m.start()):
                continue
            lead = part[max(0, m.start("w") - 40):m.start("w")]
            if DISTANCE.search(re.sub(rf"{_ART}$", "", lead, flags=re.I)):
                continue
            if NOT_SEEN.search(part[m.end("w"):]):
                return "unseen", None       # a finding that it was not seen there: neither yes nor a name
            return ("hedged" if HEDGE.search(part) else "yes"), m.group("w")
    return None


GENERIC_WATER = re.compile(r"^(?:waters?|surface\s+waters?|waters?\s+of\s+the\s+state|wos|water\s*bod(?:y|ies)|"
                           r"waterbod(?:y|ies)|waterways?|water\s*ways)$", re.I)
NOT_OBSERVED = re.compile(r"\b(?:not|n't|never)\s+(?:\w+\s+)?(?:observe|see|notice|witness|note)\w*\b", re.I)


def _kind(w: str) -> str:
    """The water a matched water text names: its name, else its kind word ("creek", "pond")."""
    name = _named(w)
    if name:
        return name
    m = re.search(WATER_NOUN, w, re.I)
    return re.sub(r"^un-?named\s+", "", (m.group(0) if m else w).strip().lower())


def denial_in(part: str) -> tuple[str | None, bool] | None:
    """(the water denied, scoped to "other" waters) when the part plainly says no water was reached or affected
    (STATED_NONE), with no hedge; else None. The water denied is a name ("did not reach Mud Creek"), a definite water
    ("before it reached the pond": "pond"), or None for water in general ("No waterways were impacted"). Words that the
    spill was contained or cleaned up, with nothing about water, a denial of other things ("no fish kill", "no impact
    to wells") and a finding that something was not seen ("she did not observe manure entering Coon Creek") are not a
    denial of water."""
    if HEDGE.search(part):
        return None
    for rx in STATED_NONE:
        m = rx.search(part)
        if m:
            if NOT_OBSERVED.search(m.group(0)):
                continue
            said = part[m.start():m.end() + 40]
            name = _named(said)
            if not name:
                nouns = list(re.finditer(WATER_NOUN, m.group(0), re.I))
                n = nouns[-1] if nouns else None
                definite = n and re.search(r"\b(?:the|that|this)\s+(?:\w+\s+)?$", m.group(0)[:n.start()], re.I)
                if n and definite and not GENERIC_WATER.match(n.group(0).strip()):
                    name = _kind(n.group(0))
            return name, bool(re.search(r"\bother\b", m.group(0), re.I))
    return None


def _same(a: str, b: str) -> bool:
    k = lambda x: re.sub(r"^(?:the|a|an)\s+", "", x.strip().lower())  # noqa: E731
    return k(a) == k(b) or k(a).endswith(" " + k(b)) or k(b).endswith(" " + k(a))


def water_reached(materials: list[dict], texts: list[str]) -> dict:
    """{answer: yes | no | not stated, words, waterbody_text, hedged_words} by the fixed rules of the module docstring,
    from the material lines and the page's texts (the incident statement, then each staff note)."""
    yes, no, hedged = [], [], []
    for c in (c for t in texts for c in clauses(t)):
        for p in parts(c):
            e = entry_in(p)
            if e and e[0] == "yes":
                yes.append((c, _named(e[1]), _kind(e[1])))
            elif e and e[0] == "hedged":
                hedged.append((c, _named(e[1])))
            d = denial_in(p)
            if d and not (e and e[0] == "yes"):
                no.append((c, d[0], d[1]))
    medium = any(m.get("medium") == "Surface Water" for m in materials if m.get("farm"))
    if yes or medium:
        general = [c for c, name, other in no if not name and not other]
        denied = [name for _, name, _ in no if name]
        named = [n for _, n, _ in yes if n and not any(_same(n, d) for d in denied)]
        left = [k for _, _, k in yes if not any(_same(k, d) for d in denied)]     # waters entered and not denied
        words = (["Medium: Surface Water"] if medium else []) + [c for c, _, _ in yes]
        if general or (yes and not left and not medium):
            # an entry and a plain "no water" disagree, or every water entered is also denied: not stated (rule 4 (e))
            return {"answer": "not stated", "words": None, "waterbody_text": "; ".join(dict.fromkeys(named)) or None,
                    "hedged_words": ". ".join(dict.fromkeys(words + [c for c, _, _ in no]))}
        return {"answer": "yes", "words": ". ".join(dict.fromkeys(words)),
                "waterbody_text": "; ".join(dict.fromkeys(named)) or None}
    if no:
        return {"answer": "no", "words": ". ".join(dict.fromkeys(c for c, _, _ in no)), "waterbody_text": None}
    names = [n for _, n in hedged if n]
    if hedged:
        return {"answer": "not stated", "words": None, "waterbody_text": "; ".join(dict.fromkeys(names)) or None,
                "hedged_words": ". ".join(dict.fromkeys(c for c, _ in hedged))}
    return {"answer": "not stated", "words": None, "waterbody_text": None}


def animal_of(material: str | None, party: str | None, facility: str | None) -> tuple[str, str | None]:
    """(animal, basis) by ANIMAL_WORDS in the material, then the responsible party's name, then the site's name: the
    first of them that names an animal decides; two animals in it -> mixed; none -> ("not stated", None)."""
    for label, text in (("the material", material), ("the responsible party", party), ("the site's name", facility)):
        if not text:
            continue
        found = [a for a, rx in ANIMAL_WORDS.items() if rx.search(text)]
        if found:
            return ("mixed" if len(found) > 1 else found[0]), f'{label}: "{text}"'
    return "not stated", None


# ---------------------------------------------------------------- the listing

def form_token(page: str) -> str:
    m = re.search(r'name="__RequestVerificationToken"[^>]*\bvalue="([^"]+)"', page or "") or \
        re.search(r'value="([^"]+)"[^>]*name="__RequestVerificationToken"', page or "")
    if not m:
        raise ValueError("the spill search page carries no request token")
    return m.group(1)


def search_body(material_id: str, since: str | None) -> dict:
    body = {"MaterialId": material_id, "Status": "", "TransferredToCS": "false", "IsTransportation": "false",
            "IsFishKill": "false", "IsContinuesRelease": "false"}
    if since:
        body["ReceivedDateStart"] = since
    return body


def _cell(td: str) -> list[str]:
    return [F._clean(x) for x in re.split(r"<br\s*/?>", td) if F._clean(x)]


def parse_listing(page: str) -> list[dict]:
    """The rows of a spill search answer; ValueError when it is not one: no results table, other columns, no table body,
    or a spill link the rows do not account for (tags may carry attributes)."""
    if not re.search(r'\bid\s*=\s*"ResultsTable"', page or ""):
        raise ValueError("not a spill search answer (no results table)")
    head = re.search(r"<thead\b[^>]*>(.*?)</thead>", page, re.S | re.I)
    cols = [F._clean(x) for x in re.findall(r"<th\b[^>]*>(.*?)</th>", head.group(1) if head else "", re.S | re.I)]
    if cols != LIST_HEADER:
        raise ValueError(f"the spill search answer's columns changed: {cols}")
    tb = re.search(r"<tbody\b[^>]*>", page, re.I)
    if not tb:
        raise ValueError("the spill search answer has no table body")
    body = page[tb.end():]
    rows = []
    for tr in re.findall(r"<tr\b.*?</tr>", body, re.S | re.I):
        tds = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)
        href = re.search(r'href="([^"]*staffActionId=(\d+)[^"]*)"', tr, re.I)
        if len(tds) != len(LIST_HEADER) or not href:
            raise ValueError("a spill search row the reader cannot read")
        fac = re.search(r"stFacID=(\d+)", html.unescape(href.group(1)), re.I)
        c = [_cell(td) for td in tds]
        one = lambda i: c[i][0] if c[i] else None  # noqa: E731
        rows.append({"sid": href.group(2), "fac": fac.group(1) if fac else None, "spill_number": one(1),
                     "location": one(2), "county": one(3), "responsible_party": one(4), "staff": one(5),
                     "received": F._us_date(one(6) or ""), "status": one(7),
                     "completed": F._us_date(one(8) or ""), "materials": c[9], "quantities": c[10]})
    links = set(re.findall(r"staffActionId=(\d+)", page, re.I))
    if links != {r["sid"] for r in rows}:
        raise ValueError(f"the spill search answer links {len(links)} spills and the reader read {len(rows)} rows")
    return rows


# ---------------------------------------------------------------- a spill's page

def _esc(name: str) -> str:
    return re.escape(name)


def _in(seg: str, name: str) -> str | None:
    return F._input(seg, _esc(name))


def _sel(seg: str, name: str) -> str | None:
    return F._selected(seg, _esc(name))


def _box(seg: str, name: str) -> bool:
    return F._checked(seg, _esc(name))


def _ta(seg: str, name: str) -> str:
    return F._textarea(seg, _esc(name))


def check_form(seg: str) -> None:
    missing = [n for n in REQUIRED_INPUTS if _in(seg, n) is None]
    missing += [n for n in REQUIRED_SELECTS if not re.search(rf'<select\b[^>]*\bname="{_esc(n)}"', seg)]
    missing += [n for n in REQUIRED_TEXTAREAS if not re.search(rf'<textarea\b[^>]*\bname="{_esc(n)}"', seg)]
    if missing:
        raise ValueError(f"the spill form lacks {', '.join(missing)}: a partial read, the earlier fields are kept")


# every material line and every staff note must carry these controls; a row that lacks one (a renamed or dropped
# control) is a failed read that keeps the saved fields, never a line or a note silently left out
MATERIAL_CONTROLS = ("MaterialName", "materialID", "MediumTypeID", "Quantity", "UnitTypeID", "IsActive")
NOTE_CONTROLS = ("Note", "NoteDate")


def check_rows(seg: str, prefix: str, controls: tuple[str, ...]) -> None:
    """ValueError unless each row index of prefix[n].* on the page carries every control, the indexes run 0..n-1 and
    every control's count matches."""
    found: dict[int, set] = {}
    for m in re.finditer(rf'\bname="{prefix}\[(\d+)\]\.(\w+)"', seg):
        found.setdefault(int(m.group(1)), set()).add(m.group(2))
    if sorted(found) != list(range(len(found))):
        raise ValueError(f"the spill form's {prefix} rows are not numbered 0..n: a partial read")
    for i, names in found.items():
        lack = [c for c in controls if c not in names]
        if lack:
            raise ValueError(f"the spill form's {prefix}[{i}] lacks {', '.join(lack)}: a partial read, the earlier "
                             "fields are kept")
    if prefix == "ActionComments" and re.search(r"ActionComments\[", seg) and not found:
        raise ValueError("the spill form's staff notes cannot be read: a partial read, the earlier fields are kept")


def _num(v: str | None) -> float | None:
    return float(v) if v not in (None, "") and re.fullmatch(r"-?\d+(?:\.\d+)?", v.strip()) else None


def parse_spill(page: str) -> dict:
    """A spill page's fields as the field office entered them; ValueError when the page is not a spill record or its
    form is incomplete. The site block (the facility the spill is tied to) precedes the spill's own form."""
    i = (page or "").find('name="SpillID"')
    if i < 0:
        raise ValueError("not a FOCOMP spill page")
    i = page.rfind("<input", 0, i)
    site, seg = page[:i], page[i:]
    check_form(seg)
    check_rows(seg, "Materials", MATERIAL_CONTROLS)
    check_rows(seg, "ActionComments", NOTE_CONTROLS)
    mats, k = [], 0
    while _in(seg, f"Materials[{k}].MaterialName") is not None:
        p = f"Materials[{k}]."
        mats.append({"name": _in(seg, p + "MaterialName") or None, "material_id": _in(seg, p + "materialID") or None,
                     "medium": _sel(seg, p + "MediumTypeID"), "quantity": _in(seg, p + "Quantity") or None,
                     "unit": _sel(seg, p + "UnitTypeID"), "active": _box(seg, p + "IsActive")})
        k += 1
    notes, k = [], 0
    while _in(seg, f"ActionComments[{k}].Note") is not None:
        p = f"ActionComments[{k}]."
        notes.append({"date": _in(seg, p + "NoteDate") or None, "note": _in(seg, p + "Note") or None,
                      "sender": _in(seg, p + "NoteSender") or None})
        k += 1
    person = lambda pre: " ".join(x for x in (_in(seg, pre + "FirstName"), _in(seg, pre + "LastName")) if x) or None  # noqa: E731
    return {
        "spill_id": _in(seg, "SpillID"), "spill_number": _in(seg, "SpillNumber"),
        "staff_action_id": _in(seg, "StaffActionID"), "st_fac_id": _in(seg, "StFacID") or None,
        "site": {"name": _in(site, "Name") or None, "address": _in(site, "Address") or None,
                 "city": _sel(site, "CityID"), "county": _sel(site, "CountyID")} if _in(site, "StFacID") else None,
        "location": {"address": _in(seg, "SpillLocation.Address") or None,
                     "township": _in(seg, "SpillLocation.TownshipName") or None,
                     "zip": _in(seg, "SpillLocation.Zip") or None,
                     "section": _in(seg, "SpillLocation.Sec") or None, "tier": _in(seg, "SpillLocation.Tier") or None,
                     "range": _in(seg, "SpillLocation.Range") or None,
                     "range_dir": _in(seg, "SpillLocation.RangeDir") or None,
                     "huc12": _in(seg, "SpillLocation.HucCode") or None},
        "lat": _num(_in(seg, "SpillLocation.Latitude")), "lon": _num(_in(seg, "SpillLocation.Longitude")),
        "received_date": _in(seg, "ReceivedDate"), "received_time": _in(seg, "ReceivedTime"),
        "discovered_date": _in(seg, "DiscoveredDate"), "discovered_time": _in(seg, "DiscoveredTime"),
        "received_by": _sel(seg, "ReceivedByStaffId"), "assigned_to": _sel(seg, "AssignedToStaffId"),
        "anonymous": _box(seg, "IsAnonymous"), "dnr_observer": _box(seg, "IsDNRObserver"),
        "reporter": {"individual": _box(seg, "ReporterContact.IsIndividual"),
                     "company": _in(seg, "ReporterContact.Company") or None, "name": person("ReporterContact."),
                     "title": _in(seg, "ReporterContact.Title") or None,
                     "phone": _in(seg, "ReporterContact.PhoneNumber") or None,
                     "phone_ext": _in(seg, "ReporterContact.PhoneExt") or None,
                     "email": _in(seg, "ReporterContact.Email") or None},
        "responsible": {"unknown": _box(seg, "IsUnknown"), "individual": _box(seg, "IndividualIsResponsible"),
                        "company": _in(seg, "ResponsibleOrg.Company") or None,
                        "address": _in(seg, "ResponsibleOrg.Address") or None,
                        "city": _in(seg, "ResponsibleOrg.City") or None,
                        "state": _sel(seg, "ResponsibleOrg.StateId"),
                        "zip": (_in(seg, "ResponsibleOrg.ZipCode") or "").strip() or None,
                        "phone": _in(seg, "ResponsibleOrg.PhoneNumber") or None,
                        "email": _in(seg, "ResponsibleOrg.Email") or None,
                        "contact": person("ResponsibleContact."),
                        "contact_title": _in(seg, "ResponsibleContact.Title") or None,
                        "contact_phone": _in(seg, "ResponsibleContact.PhoneNumber") or None,
                        "contact_email": _in(seg, "ResponsibleContact.Email") or None},
        "statement": _ta(seg, "IncidentStatement") or None,
        "materials": mats,
        "transportation": _box(seg, "IsTransportation"), "fish_kill": _box(seg, "IsFishKill"),
        "continuing": _box(seg, "IsContinuesRelease"),
        "staff_action_date": _in(seg, "StaffActionDate") or None, "investigated": _sel(seg, "Investigated"),
        "closed": _sel(seg, "IsClosed"), "action_taken": _sel(seg, "ActionTakenID"),
        "report_not_expected": _box(seg, "ReportIsNotExpected"), "transferred_to_cs": _box(seg, "TransferredToCS"),
        "notes": notes,
    }


def check_against(fields: dict, prev: dict | None) -> None:
    """ValueError when a read carries a date or clock it cannot read, or a re-read would lose a readable one, its
    manure or poultry litter line, or staff notes the earlier read had."""
    if prev and farm_lines(prev.get("materials") or []) and not farm_lines(fields.get("materials") or []):
        raise ValueError("the re-read has no manure or poultry litter line where the earlier read had one: the earlier "
                         "fields are kept")
    if prev and len(fields.get("notes") or []) < len(prev.get("notes") or []):
        raise ValueError("the re-read has fewer staff notes than the earlier read: the earlier fields are kept")
    for d, t in (("received_date", "received_time"), ("discovered_date", "discovered_time")):
        new = fields.get(d)
        if new and not F._us_date(new):
            raise ValueError(f"unreadable {d}: a malformed read, the earlier fields are kept")
        if prev and F._us_date(prev.get(d) or "") and not F._us_date(new or ""):
            raise ValueError(f"{d} emptied where the earlier read had one: the earlier fields are kept")
        clock = (fields.get(t) or "").strip()
        if clock and not F._clock(clock):
            raise ValueError(f"unreadable {t}: a malformed read, the earlier fields are kept")
        if prev and F._clock(prev.get(t)) and not clock:
            raise ValueError(f"{t} emptied where the earlier read had one: the earlier fields are kept")


# ---------------------------------------------------------------- the record

def farm_lines(materials: list[dict]) -> list[dict]:
    """The lines the farm block describes: every active manure or poultry litter line, in the page's order."""
    return [m for m in materials if m.get("active", True) and (m.get("material_id") or "") in MATERIALS]


def _qty_words(qty: float, unit: str | None) -> str | None:
    words = UNIT_WORDS.get((unit or "").strip().lower())
    if not words:
        return None
    n = f"{qty:,.2f}".rstrip("0").rstrip(".")
    return f"{n} {words[0] if qty == 1 else words[1]}"


def make_record(f: dict, row: dict, at: str) -> dict | None:
    """The farm_release record of a spill's fields (f, parse_spill) and its listing row; None when no active line is
    manure or poultry litter."""
    lines = farm_lines(f["materials"])
    if not lines:
        return None
    mats = [dict(m, farm=any(m is x for x in lines)) for m in f["materials"]]
    texts = [f.get("statement") or ""] + [n.get("note") or "" for n in f.get("notes") or []]
    w = water_reached(mats, texts)
    start, sp = F.local_time(f["discovered_date"], f["discovered_time"])
    recd, _ = F.local_time(f["received_date"], f["received_time"])
    given = [(q, (m.get("unit") or "").strip(), m) for m in lines for q in [_num(m.get("quantity"))] if q and q > 0]
    units = {u.lower() for _, u, _ in given}
    # one unit on every farm line: their sum; lines in different units are listed, never added
    qty = sum(q for q, _, _ in given) if given and len(units) == 1 else None
    unit = given[0][1] if qty is not None else ""
    gal = qty if qty is not None and unit.lower() == "gal" else None
    volume_text = _qty_words(qty, unit) if qty is not None else \
        ("; ".join(w for w in (_qty_words(q, u) for q, u, _ in given) if w) or None)
    resp = f.get("responsible") or {}
    party = (resp.get("contact") if resp.get("individual") else resp.get("company")) or resp.get("company") or \
        resp.get("contact")
    site = f.get("site") or {}
    facility = site.get("name")
    names = "; ".join(dict.fromkeys(m.get("name") for m in lines if m.get("name")))
    animal, basis = animal_of(names, party, facility)
    farm = {"record_kind": "agency_record", "material_as_written": names, "animal": animal,
            "water_reached": w["answer"], "fish_kill": bool(f.get("fish_kill"))}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if given:
        farm["quantity_as_written"] = "; ".join(" ".join(x for x in (m.get("quantity"), u) if x) for _, u, m in given)
    if f.get("statement"):
        farm["cause_as_written"] = f["statement"]
    if facility:
        farm["facility_as_written"] = facility
    notes = [n for n in f.get("notes") or [] if n.get("note")]
    raw = {"spill_number": f.get("spill_number"), "spill_id": f.get("spill_id"), "st_fac_id": f.get("st_fac_id"),
           "county": f"{row['county']} County" if row.get("county") else None, "state": "IA",
           "location": f.get("location"), "site": f.get("site"),
           "point_basis": ("SpillLocation latitude and longitude as DNR entered them; the page does not say whether the "
                           "point is the spill's or the farm's"),
           "materials": [{k: v for k, v in m.items()} for m in f["materials"]],
           "narrative": f.get("statement"),
           "staff_notes": "\n".join(f"{n.get('date') or ''}: {n['note']}" for n in notes) or None,
           "notes_dated": f.get("notes") or [],
           "responsible_party": party, "responsible": resp, "reporter": f.get("reporter"),
           "anonymous": f.get("anonymous"), "dnr_observer": f.get("dnr_observer"),
           "received_by": f.get("received_by"), "assigned_to": f.get("assigned_to"),
           "transportation": f.get("transportation"), "continuing_release": f.get("continuing"),
           "fish_kill": f.get("fish_kill"), "closed": f.get("closed"), "completed_date": row.get("completed"),
           "action_taken": f.get("action_taken"), "investigated": f.get("investigated"),
           "staff_action_date": f.get("staff_action_date"),
           "time_zone": TZ_NAME, "timezone_note": "Central time: DNR's field office records are Iowa local times",
           "date_basis": ("Discovered date and time as the field office entered them; Received date and time is when "
                          "DNR received the report; the record gives no end of the release"),
           "_read_at": at}
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the report says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if row.get("unlisted_since"):
        raw["_unlisted_since"] = row["unlisted_since"]
    perr = None if start else "no Discovered date the reader can read"
    return event(source_id=SOURCE_ID, source_record_id=f.get("staff_action_id") or row["sid"],
                 event_type="farm_release", status="ongoing" if f.get("continuing") else "unknown",
                 waterbody_text=w.get("waterbody_text"), lat=f["lat"] or None, lon=f["lon"] or None,
                 coord_source="source" if f["lat"] else None, started_at=start, ended_at=None,
                 time_precision=sp, reported_at=recd, published_at=None, source_updated_at=None, fetched_at=at,
                 material="; ".join(m["name"] for m in f["materials"] if m.get("name") and m.get("active", True)),
                 volume_gal=gal, volume_text=volume_text,
                 estimate_flag="unknown", authority=AUTHORITY,
                 source_url=detail_url(row["sid"], f.get("st_fac_id") or row.get("fac")), raw=raw,
                 parse_error=perr, farm=farm)


def detail_url(sid: str, fac: str | None) -> str:
    return DETAIL_URL.format(sid=sid) + (f"&stFacID={fac}" if fac else "")


# ---------------------------------------------------------------- the queue and the budget

def note_failure(r: dict, at: str) -> None:
    """A read of spill r failed: its saved fields stay (the bypass reader's note_failure: backoff, and a spill read
    before is left out after MAX_READ_FAILURES). A spill never read that fails MAX_READ_FAILURES times is marked
    unread_failing: it is tried again only every SLOW_RETRY_H hours, last, and listed in meta.unread_failing."""
    F.note_failure(r, at)
    if not r.get("read_at") and int(r.get("failures") or 0) >= MAX_READ_FAILURES:
        r.pop("retry", None)
        r["unread_failing"] = at


def note_success(r: dict) -> None:
    F.note_success(r)
    for k in ("changed", "unread_failing"):
        r.pop(k, None)


def _days_before(day: str | None, at: str) -> float:
    if not day:
        return float("inf")
    a = datetime.fromisoformat(at.replace("Z", "+00:00")).date()
    return (a - datetime.fromisoformat(day).date()).days


def spills_to_read(state: dict, at: str, budget: int) -> list[str]:
    """[staffActionId], at most budget, from four queues: failed re-reads past their backoff (the longest waiting
    first; at most RETRY_SHARE of the budget), unread spills received in the last NEW_DAYS days (newest first), open
    or changed spills due a re-read (the longest unread first), and the unread history from BACKFILL_FROM (newest
    first; kept at least BACKLOG_SHARE; unread pages that keep failing come last, once a week). Slots a queue leaves
    unused go to the others in the same order."""
    retry, new, due, old, slow = [], [], [], [], []
    for sid, r in (state.get("spills") or {}).items():
        if r.get("not_reread") and r.get("read_at"):
            continue
        received = (r.get("row") or {}).get("received") or ""
        if r.get("unread_failing"):
            if F._hours_since(r.get("failed_at"), at) >= SLOW_RETRY_H:
                slow.append((r.get("failed_at") or "", sid))
            continue
        if r.get("retry") or (r.get("failures") and not r.get("read_at")):
            if F._hours_since(r.get("failed_at"), at) < retry_wait_h(int(r.get("failures") or 1)):
                continue
            if r.get("read_at"):
                retry.append((r.get("failed_at") or "", sid))
                continue
        if not r.get("read_at"):
            if received and received < BACKFILL_FROM:
                continue
            (new if _days_before(received, at) <= NEW_DAYS else old).append((received, sid))
        elif r.get("changed") or (r.get("closed") != "Closed" and F._hours_since(r["read_at"], at) >= REREAD_H):
            due.append((r["read_at"], sid))
    retry.sort()
    new.sort(reverse=True)
    due.sort()
    old.sort(reverse=True)
    slow.sort()
    old += slow                 # the unread pages that keep failing: tried again last, once a week
    budget = max(budget, 0)
    retry_cap = max(1, int(budget * RETRY_SHARE)) if budget else 0
    backlog_min = min(len(old), max(1, int(budget * BACKLOG_SHARE)) if budget >= 2 else 0)
    take_retry = retry[:retry_cap]
    fresh = new + due
    take_fresh = fresh[:max(budget - len(take_retry) - backlog_min, 0)]
    take_old = old[:max(budget - len(take_retry) - len(take_fresh), 0)]
    room = budget - len(take_retry) - len(take_fresh) - len(take_old)
    extra_retry = retry[len(take_retry):][:max(room, 0)]
    room -= len(extra_retry)
    extra_fresh = fresh[len(take_fresh):][:max(room, 0)]
    picked = take_retry + extra_retry + take_fresh + extra_fresh + take_old
    return [sid for _, sid in picked][:budget]


def page_budget(at: str, bypass_file: Path | None = None, state: dict | None = None) -> tuple[int, int]:
    """(pages this run, of which left over by the bypass reader): PAGE_BUDGET while any spill of the history is
    unread; after that, PAGE_BUDGET plus the report pages the bypass reader left unused of its REPORT_BUDGET in this
    hour's run (its events file written within SHARE_WINDOW_MIN)."""
    if any(not r.get("read_at") and not r.get("unread_failing") for r in ((state or {}).get("spills") or {}).values()):
        return PAGE_BUDGET, 0
    doc = read_json(bypass_file or BYPASS_EVENTS, {}) or {}
    meta = doc.get("meta") or {}
    left = 0
    if doc.get("fetched_at") and 0 <= F._hours_since(doc["fetched_at"], at) * 60 <= SHARE_WINDOW_MIN and \
            isinstance(meta.get("reports_read"), int):
        left = max(0, F.REPORT_BUDGET - meta["reports_read"])
    return PAGE_BUDGET + left, left


def fold_listing(state: dict, rows: list[dict], at: str, whole: bool) -> int:
    """Merge a listing's rows into state: a new spill is queued, a changed row marks a read spill for a re-read, and
    with a whole listing a spill no longer shown is marked unlisted. Returns the new spills."""
    spills = state.setdefault("spills", {})
    added, seen = 0, set()
    for row in rows:
        seen.add(row["sid"])
        cur = spills.get(row["sid"])
        if cur is None:
            spills[row["sid"]] = {"row": row, "listed_at": at}
            added += 1
            continue
        old = cur.get("row") or {}
        keys = ("status", "completed", "materials", "quantities")
        if cur.get("read_at") and any(old.get(k) != row.get(k) for k in keys):
            cur["changed"] = True
        if old.get("material_ids"):
            row = dict(row, material_ids=sorted(set(old["material_ids"]) | set(row.get("material_ids") or [])))
        cur["row"] = row
        cur["listed_at"] = at
        cur.pop("unlisted_since", None)
    if whole:
        for sid, r in spills.items():
            if sid not in seen and not r.get("unlisted_since"):
                r["unlisted_since"] = at
    return added


def records(state: dict) -> tuple[list[dict], int]:
    out, not_farm = [], 0
    for sid, r in sorted((state.get("spills") or {}).items(), key=lambda kv: int(kv[0])):
        f = r.get("fields")
        if not f:
            continue
        rec = make_record(f, dict(r.get("row") or {"sid": sid}, unlisted_since=r.get("unlisted_since")),
                          r.get("read_at"))
        if rec is None:
            not_farm += 1
            continue
        out.append(rec)
    return out, not_farm


# ---------------------------------------------------------------- the network

def get_page(url: str, counter=None) -> str:
    """A spill page by the shared transport (the bypass reader's getter's, common.http_get), counted: one request is
    taken before it is sent and the transport takes one for each further request (a proxy tier, a redirect hop)."""
    time.sleep(PAUSE_S)
    if counter is not None:
        counter.take()
    r = http_get(url, get=requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    return r.text


def listing(sess, materials: list[str], since: str | None, counter=None) -> tuple[list[dict], int]:
    """The rows of the spill search for each material (one GET for the token, one POST per material) and the requests
    attempted (a failed one included). A row listed under both materials is one row."""
    counter = counter or Requests(None)
    counter.take()
    r = http_get(SEARCH_PAGE, get=sess.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    token = form_token(r.text)
    rows = {}
    for mid in materials:
        time.sleep(PAUSE_S)
        counter.take()
        a = sess.post(SEARCH_POST, data=search_body(mid, since), timeout=(20, 300),
                      headers={**HEADERS, "XSRF-TOKEN": token, "X-Requested-With": "XMLHttpRequest",
                               "Referer": SEARCH_PAGE})
        a.raise_for_status()
        for row in parse_listing(a.text):
            cur = rows.setdefault(row["sid"], dict(row, material_ids=[]))
            cur["material_ids"] = sorted(set(cur["material_ids"]) | {mid})
    return list(rows.values()), counter.made


def _files(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("=")
            out[k] = Path(v).read_text(encoding="utf-8")
    return out


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    since = _arg(argv, "--since")
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_path = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    list_files, spill_files = _files(argv, "--listing-file"), _files(argv, "--spill-file")
    offline = bool(list_files or spill_files)
    state = read_json(state_path, {}) or {}
    t0 = time.monotonic()
    errors, counter = [], Requests(None)
    last_full = (state.get("listing") or {}).get("full_at")
    whole = not since and F._hours_since(last_full, at) >= FULL_LIST_H
    ask_since = since or (None if whole else
                          (datetime.fromisoformat(at.replace("Z", "+00:00")) - timedelta(days=RECENT_DAYS))
                          .strftime("%m/%d/%Y"))
    rows, listed_ok = [], False
    try:
        if offline:
            for mid, text in list_files.items():
                for row in parse_listing(text):
                    row["material_ids"] = [mid]
                    rows.append(row)
            whole = whole and set(list_files) >= set(MATERIALS)
        else:
            rows, _ = listing(session or requests.Session(), list(MATERIALS), ask_since, counter)
        listed_ok = True
    except (requests.RequestException, ValueError) as e:
        errors.append(f"listing: {error_text(e)}")
    if since:
        rows = [r for r in rows if (r.get("received") or "") >= (F._us_date(since) or "")]
    added = fold_listing(state, rows, at, whole) if listed_ok else 0
    if listed_ok:
        state.setdefault("listing", {})["full_at" if whole else "short_at"] = at
    budget_arg = _arg(argv, "--budget")
    budget, left = (int(budget_arg), 0) if budget_arg else page_budget(at, state=state)
    if offline:
        todo = [sid for sid in spill_files if sid in state.get("spills", {})]
    else:
        todo = spills_to_read(state, at, budget)
        if since:
            todo = [s for s in todo if ((state["spills"][s].get("row") or {}).get("received") or "")
                    >= (F._us_date(since) or "")]
    read, saved, failed = 0, [], 0
    for sid in todo:
        if not offline and time.monotonic() - t0 > WALL_S:
            errors.append(f"spill {sid}: not read this run (time limit), queued")
            break
        r = state["spills"][sid]
        try:
            page = spill_files[sid] if offline else get_page(detail_url(sid, (r.get("row") or {}).get("fac")), counter)
            fields = parse_spill(page)
            if fields.get("staff_action_id") not in (None, "", sid):
                raise ValueError(f"the page is spill {fields.get('staff_action_id')}, not {sid}")
            check_against(fields, r.get("fields"))
            r.update(fields=fields, read_at=at, closed=fields["closed"], fields_version=FIELDS_VERSION)
            note_success(r)
            saved.append({"staff_action_id": sid, **fields})
            read += 1
        except (requests.RequestException, ValueError) as e:
            note_failure(r, at)
            failed += 1
            errors.append(f"spill {sid}: {error_text(e)}")
    for sid, r in sorted((state.get("spills") or {}).items()):
        if r.get("retry") and not any(e.startswith(f"spill {sid}:") for e in errors):
            errors.append(f"spill {sid}: an earlier read failed and it has not been read again yet")
    if saved and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "spills": saved}, indent=1))
    write_json(state_path, state)
    recs, not_farm = records(state)
    spills = state.get("spills") or {}
    unread = sum(1 for r in spills.values() if not r.get("read_at"))
    meta = {"registry_ids": [SOURCE_ID], "url": SEARCH_PAGE, "materials": MATERIALS,
            "listing": "whole" if whole else ("saved answers" if offline else f"received from {ask_since}"),
            "listed_rows": len(rows),
            "new_spills": added, "spills_known": len(spills), "spills_unread": unread, "pages_read": read,
            "page_budget": budget, "pages_left_by_bypass_reader": left, "requests": counter.made,
            "pages_failed": failed, "listing_failed": not listed_ok,
            "unread_failing": sorted(sid for sid, r in spills.items() if r.get("unread_failing")),
            "not_animal_waste": not_farm, "backfill_from": BACKFILL_FROM, "errors": errors[:20],
            "not_reread": sorted(sid for sid, r in spills.items() if r.get("not_reread")),
            "cadence": f"the spill search each run; {budget} spill pages a run, new and open spills first"}
    ok = listed_ok or read > 0
    if not ok:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]), meta=meta, path=out_path)
        print(f"{SOURCE_ID}: FAILED {errors[:3]}", file=sys.stderr)
        return 1
    if errors:
        meta["unread"] = errors[:50]
        path = write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta,
                            path=out_path)
        print(f"{SOURCE_ID}: {len(rows)} listed, {read} spill pages read; {len(errors)} unread; {len(recs)} records "
              f"-> {path}")
        return 0
    path = write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: {len(rows)} listed ({added} new), {read} spill pages read, {unread} unread; {len(recs)} "
          f"records -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
