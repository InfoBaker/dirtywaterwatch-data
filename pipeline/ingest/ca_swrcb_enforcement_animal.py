"""The California Water Boards' enforcement actions at dairies and other animal facilities whose description, as
the board wrote it, states a release of waste (a discharge, spill, overflow, overtopping or leak, or a flow off the
property or into a water, a ditch or a road), as farm waste releases -> data/build/events/ca-swrcb-enforcement-
animal.json.

Source (registry ca-swrcb-enforcement-animal; public, no sign-in, no key)
  The State Water Resources Control Board's data set "Surface Water - Water Quality Regulatory Information" on
  data.ca.gov (CKAN), resource 64f25cad-2e10-4a66-8368-79293f56c2f1 "Wastewater Enforcement Actions": "active and
  historical enforcement actions records that are stored in the California Integrated Water Quality System" (the
  package's own description). One row is one enforcement action (its enforcement id, EID) of a regional board: the
  facility (its id, name, the organisation responsible, address, county and the point "used to map the regulated
  facility"), the regulatory measure violated (its id, type, WDID and order number), the action's type, its effective
  date, status, title and description ("a free text field that gives key points about the enforcement action"), the
  program, and the amounts assessed and paid. The data dictionary (resource a3ac4e16-6c57-4863-9a7d-e4d183b181cb, read
  2026-12-24) defines each of these; it does not define the column "DATE OF OLDEST VIOLATION LINKED TO ENFORCEMENT
  ACTION", which therefore never gives a start (it stays in raw). The actions of the programs ANIWSTCOWS (dairies) and
  ANIWSTOTH (other animal facilities) are read: 4,836 of the table's 53,642 rows on 2026-12-24 (4,479 and 357), at
  1,648 facility ids, dated 1972-10-06 to 2026-12-03.

A run (each request through the shared transport, one at a time, PAUSE_S apart, counted in meta.requests)
  The resource's description (action resource_show) is asked once in CHECK_H (20) hours, counted from each attempt.
  When its metadata_modified differs from the last good read's, when nothing is saved, or when the saved rows were
  chosen under another CANDIDATE_VERSION, the rows of the two programs are counted (datastore_search_sql, count(*))
  and read in pages of ca_datagov.PAGE (5,000) rows ordered by the table's row id, the named COLUMNS only: on
  2026-12-24 one page, 7.2 MB, about 1.5 s. A run makes 3 requests when the board reloads the table (weekly or so) and
  none on the other hourly runs but the daily check (1 request, under 1 KB). The run stops reading pages after
  RUN_WALL_S (25 minutes); a read that has not reached its count by then fails and the saved records stay.
  A read fails, and nothing of it is folded (the saved records stay; meta.errors and state resource.last_failure; the
  feed's health is false until a read succeeds), when a request fails or answers an error or a redirect; when an
  answer passes MAX_BYTES while it is received, is not JSON, or is not CKAN's success with a result; when the resource
  gives no metadata_modified; when the count is not a whole number from 1 to MAX_ROWS; when a page says its records
  were truncated; when a row lacks a column of COLUMNS or holds an EID that is not a whole number; when an EID repeats;
  when the rows differ in number from the count; or when the rows number fewer than SHORT_SHARE (nine tenths) of the
  last good read's (a few rows fewer is taken). A saved state that cannot be read stops the run before any request:
  the state file and the saved records stay as they are (meta.errors).

Saved rows (state actions, by EID)
  A row is saved when its description or title holds a release word (WORDS: KW and the words beside it, below) or
  when its EID is saved already: the candidates. Each saved row keeps its columns as served, the empty ones ("NaN", blank) left out. A
  later read replaces the row; a column a later read gives empty keeps the saved value (raw.cells_from_an_earlier_read
  names each with the day of the read that gave it). A saved action a later good read no longer holds keeps its record,
  marked raw.no_longer_listed_since with the day of that read (and raw.last_seen_in_source).

Selection (fixed rules on the action's text, never a model): action_class
  The text is the description, or the title when the description is empty (raw.text_basis). The record is kept only
  when its action is dated from 2000-01-01 (FROM_DAY) and the board's own words state a release of waste in the past
  or present (release_condition):
  - a word of KW (discharge, spill, overflow, any form; "dsichage", the board's own spelling in 323736) or OVERTOP
    (overtopped, overtopping), wherever the waste went, a corral, a pond or the dairy's cropland included (the board
    names it a discharge; the record quotes it);
  - LEAK (leaked, leaking, leakage) from a lagoon, pond, basin, tank, pipe, valve, liner, embankment, berm, storage,
    pit or flush lane (LEAK_SOURCE in its item), wherever it went ("The flush lane is leaking into/ponding in the
    corral" 395883, "Primary wastewater storage lagoon leaking through the east embankment" 412046), or into a place
    off the containment;
  - RELEASED (released, releasing) with a waste named in its sentence ("Runoff from corrals released into public
    roadway" 228845);
  - FLOW (drained, draining, flowed, flowing, ran off, runs off; "drain" after runoff, leachate, manure or water) from
    storage (FROM_STORAGE: from, out of, through or over a lagoon, pond, pit, tank, basin, berm or embankment:
    "wastewater was allowed to flow by gravity from the lagoon to cropland" 435522), or into, onto or to a place off
    the containment or off the property (dest_off, reading past "and" only when into, onto, to, toward or off follows
    it: a water, a ditch, a drain, a canal, a road or
    right-of-way, a neighbour's or adjacent land; "wastewater was observed draining from fields through an open pipe
    into Lone Tree Drain" 428274, "manure wastewater was flowing off of there property" 344309), its subject no place
    ("an earthen ditch that drains to an adjacent sensitive area" 441160); runoff from fields or corrals to the dairy's
    own cropland, a swale or the retention system stays out ("runoff drained to cropland" 436147);
  - ENTER (entered, entering) with a waste before it and such a place after it ("corral runoff entering Palmer Drain"
    391954; never "cows from entering creek");
  - a leak or a flow onto ground the board's text says does not drain to the retention system (ground_off: the
    words NOT_RETENTION in the same sentence or the next, their own subject naming that ground: 314590, "w/w leaking
    from cow wash pen/milking parlor through corrals and into area of unculviated ground ... Area between the corral
    and canal ... did not drain into w/w retention system"; never another area's "does not drain").
  A word whose condition fails is counted no_release_off_containment. Each word is read outside a name (NAMES:
  Discharger and the board's "Dischager", Report of Waste Discharge, Waste Discharge Requirements, the Annual Report of
  Animal Waste Discharge, a Conditional Waiver of Waste Discharge, a discharge permit, a discharge prohibition, a
  Discharge Point, a discharge structure, the National Pollutant Discharge Elimination System, a Tile Water Discharge
  monitoring report, a spillway, an overflow pipe or structure, "Discharge has agreed" written for the Discharger
  (253154), and a list of kinds of record in a parenthesis that opens "including": "lab results (including: manure,
  soil, ..., tail water discharges, ect..)" 395984), read in its own item of its clause (the shared sentence and clause
  cutters, ia_dnr_focomp_spills.clauses and parts, each part cut again at commas, semicolons, colons, dashes and
  numbered items), the first of these that holds:
    effluent_limits     a permitted discharge's results over a limit ("During the monitoring period June 2010 the
                        discharge violated the minimum pH effluent limitation contained in the WDRs", a sturgeon farm
                        375871; "Discharge of sub-surface ag drainage water to the Crescent Bypass (Kings River)
                        exceeded the Basin Plan limit of 1,000 umhos/cm" 237490): a limit or limitation with violated
                        or exceeded, or "subject to ... effluent limitations"
    condition_quoted    a permit condition or prohibition quoted with no event of its own: a condition in the
                        word's item ("The discharge of wastewater to surface waters from cropland is prohibited."
                        463700, while "Staff observed wastewater discharging into Dry Creek, which is prohibited."
                        states its event in an item of its own); a provision or liability rule in the word's own
                        clause (PROVISION, clause_of: "Any person who violates WDRs ... is subject to civil
                        liability ..., or when the violation involves the discharge of pollutants" 463700, "is
                        required to manage the discharge of waste" 438704); or a sentence that names a prohibition, a
                        provision or an order section by its label in any punctuation (LABEL, in the sentence or the
                        one before) and holds no event of its own (EVENT: observed, found, noted, documented,
                        evidence, occurred, a violation, an inspection, "on <date>"): "III. Discharge Prohibitions,
                        A. Discharge of wastewater in a manner different than that described by Order." 357788,
                        "Prohibition A.2: Discharge of wastewater to surface waters."; a sentence with its own event
                        is a statement ("Prohibition A.4  Evidence of leakage through south pond's 40 mil HDPE
                        liner" 351195, "Dairy wastes discharged to land in violation of Title 27, Section 22563."
                        237032). A quoted condition counts as a statement when the text says the prohibition was
                        violated (430090: VIOLATED_PROHIBITION)
    operation_terms     the operation's regulated discharge named with no release ("Discharging with expired permit"
                        244791, "Increase discharge by 20% since submitting RWD" 251084, "material change to
                        discharge without Report of Waste Discharge" 244495, "Initiation of discharge in the absence
                        of a complete Report of Waste Discharge" 256416)
    prevention          before the word: prevent, eliminate, avoid, protect, minimise ("measures to prevent discharge
                        in future" 245937, "Submit plan to protect Riverside Ditch from discharges of manured
                        stormwater" 251394; a Water Quality Control Board is no control)
    hypothetical        before the word: if, unless, in the event, prior to, before, allow for, future, would, will,
                        shall ("TO ALLOW FOR LEGAL DISCHARGE OF SOLID AND LIQUID WASTE" 241347)
    potential_or_threat before the word: potential, threat, threatened, threatening, can, could, may, might,
                        possible, risk, likely, appears, apparent, suspected, alleged, permitting, allowing
                        ("Threatened off-site discharge of silage leachate" 236978, "Select corrals can discharge
                        off-property" 426055, "Use of and apparent leakage from an unauthrozied wastewater retention
                        pond" 237265)
    denial              before the word: no, not, never, without, none, unconfirmed ("no documented discharges"
                        235652); after it (doubted, DOUBT), to the end of its clause and through the bare predicates
                        that continue it past commas and "but": "has not been observed", "could not be confirmed",
                        "were never observed", "alleged but not observed", "was unconfirmed", "no evidence of", "did
                        not find"; never a clause with a subject of its own ("but the creek was not observed to be
                        impacted") nor a relative clause's own words ("a pit that has not been certified"). No water
                        is named from a sentence that denies the release
    reports_and_records before the word: a failure to submit or report, a submittal, a report, monitoring, a record, a
                        measurement, a request, information, a plan ("Failure to report monitor tailwater/wastewater
                        discharged from cropland" 460404)
  An abatement, a cleanup, a stop or a cessation names the discharge it ends and is a statement ("CAO is issued
  requiring Discharger to cleanup and abate the effects of the discharge of waste" 385535, "Order requires the
  immediate cessation of discharge from the dairy's primary wastewater storage lagoon to the adjacent land" 453950).
  A complaint's frame anywhere in a sentence (COMPLAINT_FRAME: "The complaint states that ...", "received a complaint
  indicating that ...", "According to a complaint, ...", "Staff responded to a complaint that ...", "A neighbor
  complained that ...", "Complaint received regarding ...", "the caller saw", "reported by a neighbor", "it was
  reported that"; the board's own ACL Complaint, Administrative Civil Liability Complaint, pre-complaint letter and
  "complaint inspection" masked, BOARD_COMPLAINT) makes its release words the complaint's account. They are the
  board's only where staff are the subject of the release words themselves (STAFF_SUBJECT: "Staff received a
  complaint and observed wastewater discharging into the TID canal"; never "Staff received a complaint and noted that
  the caller saw wastewater discharging", nor "the dairy, which staff observed in 2015, discharged"). A complaint is
  confirmed only by a sentence in which the board's own words state the release by these rules; an observation that
  states none ("noted the violations of the WDRs") or a denial confirms nothing. An action whose only release words
  are a complaint's is left out as complaint_not_confirmed (a complaint's allegation, not confirmed in the action:
  438704, 435084). Water is never yes, and no water is named, from a complaint's sentence.
  Left out and counted by action (meta.left_out.by_class): no_date (the action's date is empty or unreadable),
  before_2000, withdrawn (ENF ACTION STATUS "Withdrawn", or a text that says the violation or the complaint was
  rescinded or withdrawn: "NOV and violation rescinded based on letter issued on 30 June 2020" 438309; a notice
  rescinded after the operator complied keeps its violation, 394225), names_only (every release word is part of a
  name), complaint_not_confirmed, and the first reason met among the classes above when no word is a statement. Rows
  with no release word are not saved and are counted in meta.read_counts (not_candidates).

Records (event id ca-swrcb-enforcement-animal:<EID>; event_type farm_release; status "unknown"; no end)
  - record_kind agency_record: the board's enforcement action, quoted as the board's; raw.record_kind_basis and
    raw.statements quote the whole sentences of the text that state the release in the board's own words
    (whole_sentences: never cut at "No.", a letter, a roman numeral, an item number or a dotted label), and a
    complaint's sentences beside them stay in raw.complaint_words only. The record names the facility only as the row
    does (farm.facility_as_written, the FACILITY NAME as written; the AGENCY NAME in raw).
  - The same release in several actions: a later action at the same facility id whose text is the same, blanks and
    letter case aside, is duplicate_of the earliest (by action date, then EID; raw.duplicate_basis), so the release
    opens one window (meta.duplicates).
  - published_at: the action's effective date (ENF ACTION EFFECTIVE DATE, "Date that the enforcement action becomes
    active", MM/DD/YYYY), day precision, as California's date (America/Los_Angeles: the board is California's and the
    column holds dates with no time). It is the date of the board's action, never the release's start.
    started_at only from a date of the release the text states (start_of: the stated discharge followed in its
    sentence by "on <date>" with nothing between that names another act, or "observed", "found" or "noted" before
    "on <date>", or "On <date>, ... staff observed ..." before it), day precision, the phrase quoted in
    raw.started_words and raw.started_basis "observed" (a discharge staff observed that day) or "occurred" (the
    text's date of the discharge); a date after the action's reads none. No reported_at: the row gives no date the
    board was told. No end.
  - water_reached by the shared clause rules (ia_dnr_focomp_spills.water_reached and drain_entered, imported
    unchanged) over the board's own sentences (a complaint's sentences left out, so a complaint's words alone never
    give yes); "not stated" when they do not settle it. A discharge to a pond, a field or land
    alone is what the rules say it is. A no quotes its words in raw._no_water_reason; a not stated answer keeps the
    sentences that bear on it in raw._water_words.
  - The water's name: the shared rules' waterbody_text when they give one, else the named waters (the shared
    NAMED_CASE) a statement sentence of the board's own writes as where the waste went (after to, into, onto, in or
    reached; never the groundwater of a river, never a complaint's words or a denying sentence's). A water the text
    names downstream of a conduit the waste entered (downstream_at: "into Lone Tree Drain ..., which ultimately
    connects to Lone Tree Creek" 428274, "into a community drain tributary to San Luis Creek" 395933, the shared rules'
    names included, split_downstream) stays in raw.downstream_waters_as_written; the relative clause ends at a comma,
    and one of the waste ("manure wastewater that drains into Dry Creek") names the water entered. None when the
    answer is no.
  - material and farm.material_as_written: the waste the statement sentences name as discharged, as written
    ("manure wastewater", "silage leachate", "DAIRY WASTEWATER"); quantity_as_written and volume_gal from "discharge of
    <n> gallons" only (409182: "129,048 gallons").
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the material, the text and the facility's name.
  - Point: the row's own latitude and longitude as given (coord_source "source"), when both read as numbers inside
    California (CA_BOX) and not (0, 0): the facility's location, which the board uses to map the facility
    (raw.place_basis). The address, city, ZIP code and county as written stay in raw; raw.county is "<county> County".
  - Numbers for ties: the facility id (raw.facility_id), the WDID, the regulatory measure id and its type, the order
    number of the measure and of the action, the region, in raw as written. The amounts assessed and paid stay in raw.
  - authority: the regional board of the row's REGION, as the data dictionary names the regions; source_url: the
    data set's row for the EID (datastore_search with the EID as its filter).

Run from pipeline/: python -m ingest.ca_swrcb_enforcement_animal [--at ISO] [--state PATH] [--out PATH]
    [--rows ANSWER.json [--resource DESCRIPTION.json]]
  --rows reads a saved answer (a datastore_search_sql answer or a list of rows) instead of the network (tests,
  replays); its own length stands for the count.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, http_get, now_iso, read_json, write_events
from common import write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.ca_datagov import API, PAGE
from ingest.echo_pacing import Requests

SOURCE_ID = "ca-swrcb-enforcement-animal"
PACKAGE = "surface-water-water-quality-regulatory-information"
RESOURCE = "64f25cad-2e10-4a66-8368-79293f56c2f1"
RESOURCE_URL = f"{API}/resource_show"
SQL_URL = f"{API}/datastore_search_sql"
ROW_URL = f"{API}/datastore_search"
PAGE_URL = f"https://data.ca.gov/dataset/{PACKAGE}/resource/{RESOURCE}"
DICTIONARY_URL = f"https://data.ca.gov/dataset/{PACKAGE}/resource/a3ac4e16-6c57-4863-9a7d-e4d183b181cb"
# the Water Boards' public CIWQS "Facility At-A-Glance" report by place id, which is the facility id (the
# ca-ciwqs-cafo source file says how it was established)
FACILITY_PAGE = ("https://ciwqs.waterboards.ca.gov/ciwqs/readOnly/CiwqsReportServlet"
                 "?inCommand=drilldown&reportName=facilityAtAGlance&placeID=")
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
PROGRAMS = ("ANIWSTCOWS", "ANIWSTOTH")
EID = "enforcement_id__eid_"
DATE = "ENF ACTION EFFECTIVE DATE"
COLUMNS = (EID, "REGION", "FACILITY ID", "FACILITY NAME", "AGENCY NAME", "PLACE TYPE", "PLACE SUBTYPE", "FACILITY TYPE",
           "PLACE ADDRESS", "PLACE CITY", "PLACE ZIP", "PLACE COUNTY", "PLACE LATITUDE", "PLACE LONGITUDE", "WDID",
           "REG MEASURE ID", "REG MEASURE TYPE", "order__", "npdes___ca_", "order___resolution_number",
           "ENFORCEMENT ACTION TYPE", DATE, "adoption___issuance_date", "ACHIEVE DATE", "enf_action_term__date",
           "ACL ISSUANCE DATE", "EPL ISSUANCE DATE", "ENF ACTION STATUS", "TITLE", "DESCRIPTION", "PROGRAM",
           "PROGRAM CATEGORY", "TOTAL ASSESSMENT AMOUNT", "INITIAL ASSESSED AMOUNT", "liability___amount",
           "project___amount", "liability___paid", "project___completed", "total___paid_completed_amount",
           "AGENCY ISSUING ENF", "DATE OF OLDEST VIOLATION LINKED TO ENFORCEMENT ACTION", "FACILITY WASTE TYPE",
           "FACILITY WASTE TYPE 2")
# a column a later read gives empty keeps the saved value
HELD = ("DESCRIPTION", "TITLE", "FACILITY NAME", "AGENCY NAME", "PLACE ADDRESS", "PLACE CITY", "PLACE ZIP",
        "PLACE COUNTY", "PLACE LATITUDE", "PLACE LONGITUDE", DATE, "FACILITY ID", "WDID")
TZ_NAME = "America/Los_Angeles"
TZ = ZoneInfo(TZ_NAME)
FROM_DAY = "2000-01-01"
CHECK_H = 20                # the resource's description is asked once in this many hours
MAX_ROWS = 50_000           # a count above it fails the read (4,836 on 2026-12-24)
MAX_PAGES = -(-MAX_ROWS // PAGE)
MAX_BYTES = 60_000_000      # an answer held to this while it is received (7,158,784 bytes for 4,836 rows)
SHORT_SHARE = 0.9           # a read with fewer rows than this share of the last good read's is short
PAUSE_S = 1.0               # between two requests to the host
RUN_WALL_S = 25 * 60        # pages stop being read after this many seconds of the run
READS = 2 + MAX_PAGES       # the description, the count and the pages
MAX_REQUESTS = READS * 4    # a run's budget: each read and the transport's further routes for it
CANDIDATE_VERSION = 3       # the rule that chooses the saved rows (WORDS); a change re-reads the table
CA_BOX = (32.4, 42.1, -124.6, -114.1)       # California's extent (lat min, lat max, lon min, lon max)
SQL_WHERE = "\"PROGRAM\" IN ({})".format(", ".join(f"'{p}'" for p in PROGRAMS))
REGIONS = {"1": "North Coast", "2": "San Francisco Bay", "3": "Central Coast", "4": "Los Angeles",
           "5F": "Central Valley", "5R": "Central Valley", "5S": "Central Valley", "6A": "Lahontan", "6B": "Lahontan",
           "6": "Lahontan", "6T": "Lahontan", "6V": "Lahontan", "7": "Colorado River", "8": "Santa Ana",
           "9": "San Diego"}
STATE_BOARD = "California State Water Resources Control Board (an enforcement action)"
UNREADABLE_STATE = "the saved state cannot be read: the run stops and the saved records stay"
TIME_NOTE = ("The date is the day the enforcement action became active (the board's effective date), read as "
             "California's date. The release's own date appears only where the board's description states it.")
RECORD_NOTE = ("An enforcement action of the California Water Boards at a dairy or another animal facility, as the "
               "board's data set gives it. Its description, as the board wrote it, states a release of waste.")
PLACE_BASIS = ("The point is the facility's location in the board's record, the latitude and longitude the board uses "
               "to map the facility.")

# ---------------------------------------------------------------- the words of the selection (module docstring)
# "dsichage" is the board's own spelling of discharge in one action (323736: "the dsichage wastewater from the
# pipelines"), kept as written
KW = re.compile(r"\b(?:discharg\w*|dsichag\w*|spill\w*|overflow\w*)", re.I)
# the release words beside KW (module docstring), each with the condition under which it states a release
OVERTOP = re.compile(r"\bover-?top\w*", re.I)
LEAK = re.compile(r"\bleak(?:ed|ing|s|age|y)?\b", re.I)
RELEASED = re.compile(r"\breleas(?:ed|ing)\b", re.I)
FLOW = re.compile(r"\b(?:drain(?:ed|ing|s)|flow(?:ed|ing|s)?|ran\s+off|run(?:s|ning)?\s+off)\b|"
                  r"(?:(?<=runoff )|(?<=run-off )|(?<=leachate )|(?<=manure )|(?<=water ))drain\b",
                  re.I)
ENTER = re.compile(r"\benter(?:ed|ing|s)?\b", re.I)
WORDS = re.compile("|".join(f"(?:{rx.pattern})" for rx in (KW, OVERTOP, LEAK, RELEASED, FLOW, ENTER)), re.I)
# a place off the containment: a water, a ditch or drain, a road, a neighbour's land
PLACE_NOUN = (r"(?:creeks?|rivers?|sloughs?|streams?|canals?|ditch(?:es)?|drains?|bayous?|lakes?|waterways?|"
              r"wetlands?|surface\s+waters?|waters?\s+of\s+the\s+(?:state|united\s+states)|channels?|laterals?|"
              r"tributar(?:y|ies)|roads?|roadways?|right[\s-]of[\s-]ways?|streets?|highways?|"
              r"(?:neighbou?r(?:'s|s'|’s|ing)?|adjacent|adjoining)\s+(?:propert(?:y|ies)|lands?|parcels?|fields?|"
              r"dair(?:y|ies)|farms?|pastures?|pastureland|orchards?))")
# where the waste went after the word: into, onto or to a place (up to five words between, none of them a word of
# place that sets the place beside another: "ground adjacent to irrigation canal" goes to the ground), or off the
# property or site
_NEAR = r"(?:adjacent|next|close|near|nearby|parallel|beside|along|alongside|by)"
DEST_PREP = re.compile(rf"\b(?:into|in\s+to|onto|to|toward|towards)\s+(?:(?!{_NEAR}\b)[\w'’.&/-]+\s+){{0,5}}?"
                       rf"{PLACE_NOUN}\b", re.I)
OFF_PROPERTY = re.compile(r"\boff[\s-]+(?:of\s+)?(?:(?:the|their|there|its|his|her|this)[\s-]+)?"
                          r"(?:property|site|premises)\b|\boffsite\b", re.I)
# (the search reads past "and" only when into, onto, to, toward or off follows it: "flowed across the road and into Dry
# Creek"; "drained to the retention pond and the ditch was dry" stops at "and")
DEST_STOP = re.compile(r"\b(?:which|that|where|but)\b|\band\b(?!\s+(?:then\s+)?(?:into|onto|in\s+to|to|toward|towards|"
                       r"off)\b)|[.;:]", re.I)
# the waste leaves storage: from, out of, through or over a lagoon, pond, pit, tank, basin, berm or embankment, after
# the word ("wastewater was allowed to flow by gravity from the lagoon to cropland" 435522)
FROM_STORAGE = re.compile(r"^(?:(?!\b(?:which|that|where|but)\b)[^.;:]){0,60}?\b(?:from|out\s+of|through|over)\s+"
                          r"(?:(?:the|an?|its|their)\s+)?(?:[\w/-]+\s+){0,3}?(?:lagoons?|ponds?|pits?|tanks?|berms?|"
                          r"embankments?|basins?)\b", re.I)
# ground the board says does not drain to the retention system is off the containment, when the words describe that
# ground: their own subject names it, in the same sentence or the next (314590: "w/w leaking from cow wash pen/milking
# parlor through corrals and into area of unculviated ground adjacent to irrigation canal. Area between the corral and
# canal was innudated with dried manure and wastewater, did not drain into w/w retention system"; never "the new heifer
# corral does not drain to the wastewater retention system" for runoff that drained to the land application area)
GROUND_DEST = re.compile(r"\b(?:into|onto|to)\s+(?:(?:the|an?)\s+)?(?:[\w/-]+\s+){0,3}?(?:areas?|ground|lands?|soil)\b",
                         re.I)
NOT_RETENTION = re.compile(r"\b(?:did|does|do)\s+not\s+drain\s+(?:in)?to\s+(?:the\s+)?(?:w/w|wastewater)\s+"
                           r"(?:retention|containment)\s+(?:systems?|ponds?)\b", re.I)
ENTER_DEST = re.compile(rf"^\s+(?:into\s+)?(?:[\w'’.&/-]+\s+){{0,4}}?{PLACE_NOUN}\b", re.I)
# a verb whose subject is a place says where the place drains, not what the waste did ("an earthen ditch that drains
# to an adjacent sensitive area" 441160, "Palmer Drain, which flows to Dry Creek" 391954)
# (the place opens the item, or a relative word follows it; "stormwater runoff from manured area draining off-site"
# 245758 is the runoff's)
_PLACES = rf"(?:{PLACE_NOUN}|pipes?|swales?|areas?|fields?|systems?|basins?|lanes?|ponds?|lagoons?)"
PLACE_SUBJECT = re.compile(rf"(?:^\W*(?:(?:the|a|an|this|that)\s+)?(?:[\w'’.-]+\s+){{0,3}}?{_PLACES}\s*|"
                           rf"{_PLACES}\s*,?\s*(?:that|which|where)\s+(?:then\s+|eventually\s+|ultimately\s+|"
                           rf"also\s+)?)$", re.I)
LEAK_SOURCE = re.compile(r"\b(?:lagoons?|ponds?|basins?|tanks?|pipes?|pipelines?|valves?|liners?|embankments?|berms?|"
                         r"storage|impoundments?|pits?|reservoirs?|separators?|flush\s+lanes?)\b", re.I)
WASTE_WORD = re.compile(r"\b(?:waste\w*|manure|slurry|leachate|effluent|runoff|run-off|water|w/w|sludge)\b", re.I)
# a complaint's frame anywhere in the sentence ("The complaint states that ...", "received a complaint indicating that
# ...", "According to a complaint, ...", "A neighbor complained that ...", "Complaint received regarding ...", "the
# caller saw", "reported by a neighbor"): the release words of that sentence are the complaint's account. The board's
# own complaint documents (an ACL Complaint, an Administrative Civil Liability Complaint, a pre-complaint letter) and
# an inspection made on a complaint ("From complaint inspection conducted on ...") are masked first (BOARD_COMPLAINT)
BOARD_COMPLAINT = re.compile(r"\b(?:ACLC?|MMPC?|administrative\s+civil\s+liability|pre-?)\s*complaints?\b|"
                             r"\bcomplaints?\s+(?:no\.?\s*|number\s+|(?=R\d))|\bcomplaint\s+(?:inspection|investigation)s?\b",
                             re.I)
COMPLAINT_FRAME = re.compile(r"\bcomplain(?:t|ts|ed|s|ing|ant|ants)\b|\bcallers?\b|\b(?:reported|alleged|observed|seen|"
                             r"called\s+in)\s+by\s+(?:a|an|the)\s+(?:neighbou?r|resident|caller|member\s+of\s+the\s+public|"
                             r"citizen|complainant|passer-?by)\w*|\bit\s+was\s+reported\s+that\b|\breportedly\b|"
                             r"\bneighbou?rs?\s+(?:reported|said|stated|saw|observed|called|alleged)\b", re.I)
# the board's own words in a complaint's sentence: staff are the subject of an observation whose object is the release
# ("Staff received a complaint and observed wastewater discharging into the TID canal"), never a verb of someone
# else after them ("Staff received a complaint and noted that the caller saw wastewater discharging"), nor a staff
# verb in a relative clause ("the dairy, which staff observed in 2015, discharged wastewater")
STAFF_SUBJECT = re.compile(r"(?<!\bwhich )(?<!\bthat )(?<!\bwhom )\b(?:staff|inspectors?)\b(?:(?!\b(?:that|which|who|whom|"
                           r"caller|callers|neighbou?rs?|complainants?|residents?)\b)[^.;:])*?\b(?:observed|found|noted|"
                           r"saw|documented|witnessed|confirmed)\s+(?:that\s+)?(?:(?!(?:which|who|whether|caller|callers|"
                           r"neighbou?rs?|complain\w*|residents?|reported|alleged)\b)[\w/'’-]+\s+){0,6}$", re.I)
NAMES = re.compile(r"\bdischarger(?:s|'s|s'|’s)?(?![\w])|\breport\s+of\s+(?:animal\s+)?(?:waste\s+)?discharges?\b|"
                   r"\b(?:annual\s+)?(?:animal\s+)?waste\s+discharge\s+(?:requirements?|reports?)\b|"
                   r"\bwaiver\s+of\s+waste\s+discharges?\b|"
                   r"\bdischarge\s+(?:permits?|prohibitions?|points?|structures?|monitoring|specifications?|"
                   r"requirements?)\b|\bpollutant\s+discharge\s+elimination\b|\btile\s+water\s+discharge\b|"
                   r"\bspillways?\b|\boverflow\s+(?:pipes?|structures?|channels?|devices?|lines?|valves?|outlets?)\b|"
                   r"\bdischarge\s+(?:has\s+)?agreed\b|\(including\b[^)]*\)?|\bdischager(?:s|'s)?\b", re.I)
ITEM_SPLIT = re.compile(r"\s*[,;:]\s+|\s+(?=\(?\d{1,2}\)\s)|\s+-\s+")
EFFLUENT = re.compile(r"\blimit(?:ation)?s?\b", re.I)
LIMIT_VERB = re.compile(r"\b(?:violat\w*|exceed\w*|subject\s+to)\b", re.I)
# a permit condition or prohibition quoted with no event of its own: a condition in the word's own item ("The
# discharge of wastewater to surface waters from cropland is prohibited." 463700; "Staff observed wastewater discharging
# into Dry Creek, which is prohibited." states the event in an item of its own); a provision or liability rule in the
# word's own clause (PROVISION: "Any person who violates WDRs ... is subject to civil liability ..., or when the
# violation involves the discharge of pollutants" 463700, "is required to manage the discharge of waste" 438704); or a
# sentence that names a prohibition, a provision or an order section by its label (LABEL, in this sentence or the one
# before) and holds no event of its own (EVENT: "III. Discharge Prohibitions, A. Discharge of wastewater in a manner
# different than that described by Order." 357788, "Prohibition A.2: Discharge of wastewater to surface waters.";
# against "Prohibition A.1 Discharge of wastewater to Dry Creek was observed during the 3 March 2020 inspection.")
CONDITION = re.compile(r"\b(?:is|are|shall\s+be)\s+prohibited\b|\bshall\s+not\b|\bprohibits\b", re.I)
PROVISION = re.compile(r"\brequired\s+to\s+manage\b|\bany\s+person\s+who\b|\bsubject\s+to\s+civil\s+liability\b",
                       re.I)
LABEL = re.compile(r"\b(?:prohibitions?|provisions?|specifications?)\b\s*[,:(\-]?\s*(?-i:[A-Z]|[IVX]+|\d{1,3})(?![A-Za-z])|"
                   r"\bsections?\s+(?-i:[IVX]+|[A-Z])\.\w", re.I)
CLAUSE_CUT = re.compile(r",\s+(?:and|but)\s+", re.I)
SENTENCE_END = re.compile(r"[.!?](?=\s+[A-Z0-9($\"']|\s*$)|\n")
# a negation or doubt of the release after the word, in its clause and the bare predicates that continue it past
# commas and "but" ("has not been observed", "could not be confirmed", "were never observed", "alleged but not
# observed", "was unconfirmed", "no evidence of", "did not find"); a clause with a subject of its own after it ("but
# the creek was not observed to be impacted") and a relative clause's own words ("a pit that has not been certified")
# deny nothing of the release
_DOUBT_VERB = (r"(?:observed|confirmed|found|seen|documented|noted|verified|substantiated|identified|detected|evident|"
               r"present|occurring|occurred|happened|discovered|witnessed)")
DOUBT = re.compile(rf"\b(?:not|never)\s+(?:(?:yet\s+)?(?:be|been|have\s+been|has\s+been)\s+)?{_DOUBT_VERB}\b|"
                   rf"n't\s+(?:(?:be|been)\s+)?{_DOUBT_VERB}\b|\bun(?:confirmed|substantiated|verified)\b|"
                   r"\bno\s+evidence\b|\b(?:did|could|was|were)\s*(?:not|n't)\s+(?:be\s+)?(?:find|f[io]und|observe|observed|"
                   r"see|seen|confirm|confirmed|document|verify|verified|substantiate|determine|occur|happen|take\s+place)\b",
                   re.I)
BARE_PART = re.compile(r"^\W*(?:then\s+|also\s+|later\s+)?(?:not|never|was|were|is|are|has|have|had|could|can|did|does|"
                       r"would|remains?|remained|appeared|un\w+ed)\b", re.I)
_RELATIVE_OPEN = re.compile(r"\b(?:that|which|who|whom|where)\b", re.I)
VIOLATED_PROHIBITION = re.compile(r"\bviolations?\s+of\s+(?:[\w.#/-]+[\s,]+){0,6}?prohibitions?\b", re.I)
OPERATION = re.compile(r"\b(?:initiat\w*|increase\w*|material\s+change|mat'l\s+change|expired\s+permit|"
                       r"discharge\s+operation)\b", re.I)
HYPOTHETICAL = re.compile(r"\b(?:if|unless|in\s+the\s+event|prior\s+to|before|allow(?:s|ed|ing)?\s+for|future|would|"
                          r"will|shall)\b", re.I)
PREVENTION = re.compile(r"\b(?:prevent\w*|eliminat\w*|avoid\w*|protect\w*|minimi[sz]\w*)\b", re.I)
POTENTIAL = re.compile(r"\b(?:potential(?:ly)?|threat\w*|can|could|may|might|possibl[ey]|risk\w*|likely|appear\w*|apparent\w*|"
                       r"suspect\w*|alleg\w*|permitting|allow(?:s|ing)?)\b", re.I)
DENIAL = re.compile(r"\b(?:no|not|never|without|none|unconfirmed|unsubstantiated|unverified)\b|n't", re.I)
REPORTS = re.compile(r"\b(?:fail\w*\s+to\s+(?:submit|report|monitor|provide|record|measure)|submit\w*|"
                     r"report(?!ed\s+(?:that|by)\b)\w*|"
                     r"monitor\w*|records?|recording|measure\w*|request\w*|informat\w*|clarif\w*|plans?)\b", re.I)
# the board's own words that it took the violation back ("NOV and violation rescinded based on letter issued on 30 June
# 2020"); a notice rescinded once the operator complied ("The Discharger has complied with the NOV requirements ... NOV is
# rescinded effective 10/28/2014", 394225) keeps its violation
WITHDRAWN_TEXT = re.compile(r"\b(?:violation|complaint)s?\s+(?:(?:was|were|is|has\s+been|have\s+been)\s+)?"
                            r"(?:rescinded|withdrawn)\b", re.I)
REASONS = ("effluent_limits", "condition_quoted", "operation_terms", "prevention", "hypothetical",
           "potential_or_threat", "denial", "reports_and_records", "no_release_off_containment")
LEFT_OUT = ("no_date", "before_2000", "withdrawn", "names_only") + REASONS + ("complaint_not_confirmed",)
# a whole sentence for quoting: a full stop after an abbreviation, a single letter, a roman numeral, a one- or
# two-digit item number or a dotted label ends none ("Order No. R5-2007-0035", "Prohibition A. 10", "and 6. Weeds",
# "III.A."), nor one before a small letter or a digit
QUOTE_JOIN = re.compile(r"(?:\b(?:no|nos|st|mr|mrs|ms|dr|co|inc|jr|sr|approx|est|ave|rd|hwy|vs|sec|dept|gen|etc|ect)|"
                        r"(?<![\w.])(?:[A-Za-z]|[IVX]+|\d{1,2})|\b\w+(?:\.\w+)+)$", re.I)
# a named water downstream of a conduit the waste entered ("into Lone Tree Drain ..., which ultimately connects to Lone
# Tree Creek" 428274; "Palmer Drain, which flows to Dry Creek and then into the Tuolumne River" 391954; "into a
# community drain tributary to San Luis Creek" 395933): the board's words of where the conduit goes, kept in raw,
# never where the waste went. The relative clause ends at a comma ("the Highline Canal, which connects to Dry Creek,
# and into Bear Creek": Bear Creek is entered), and a relative clause of the waste is the waste's ("manure wastewater
# that drains into Dry Creek")
DOWNSTREAM = re.compile(r"\b(?:which|that)\s+(?:then\s+|ultimately\s+|eventually\s+|also\s+)?(?:flows?|connects?|"
                        r"drains?|empties|leads?|runs?|feeds?|discharges?)\b[^.;,]*$", re.I)
_TRIB_OPEN = re.compile(r"(?:un-?named\s+)?(?:tributary|tribuary|trib\.?|UT)\s+(?:of|to)\s+(?:the\s+)?", re.I)
CONDUIT_TRIB = re.compile(r"\b(?:drains?|ditch(?:es)?|canals?|laterals?|channels?|pipes?|pipelines?)\s+tributary\s+"
                          r"(?:to|of)\s+(?:the\s+)?$", re.I)
SELECTED = "discharge_stated"

# the waste a statement names as discharged: a verb's object or the noun "discharge of" ..., or the words before the
# verb; MOD words before a HEAD word, as written
_MOD = (r"(?:manure|manured|dairy|animal|silage|process|lagoon|corral|liquid|solid|raw|storm|stormwater|storm-water|"
        r"tail|tailwater|cow|cattle|hog|poultry|wash|dead|hazardous|sub-surface|subsurface|ag|agricultural|drainage|"
        r"contaminated|excess|excessive|putrescible|sediment-laden)")
_HEAD = (r"(?:waste\s*water|w/w|wastes?|slurry|leachate|runoff|run-off|manure|sludge|solids|stormwater|storm\s+water|"
         r"water|effluent|urine|pollutants|cows?|carcass(?:es)?)")
_WASTE = rf"(?:{_MOD}\s+){{0,3}}{_HEAD}"
_VERB = (r"(?:discharg\w*|spill\w*|overflow\w*|over-?top\w*|leak(?:ed|ing|s|age)?|releas(?:ed|ing)|"
         r"drain(?:ed|ing|s)?|flow(?:ed|ing|s)?|ran\s+off|run(?:s|ning)?\s+off|enter(?:ed|ing|s)?)")
MATERIAL_AFTER = re.compile(rf"\b(?:discharg|spill|overflow)\w*\s+(?:of\s+)?(?:(?:the|an?|approximately|about|"
                            rf"[\d,]+\s+gallons\s+of)\s+)*(?P<m>{_WASTE})\b", re.I)
MATERIAL_BEFORE = re.compile(rf"(?P<m>\b{_WASTE})\s+(?:(?:was|were|is|are|being|had\s+been|has\s+been|have\s+been|"
                             rf"actively|directly|observed|seen|found|recently)\s+)*{_VERB}\b", re.I)
QUANTITY = re.compile(r"\b(?:discharg|spill|overflow)\w*\s+of\s+(?:approximately\s+|about\s+|an\s+estimated\s+)?"
                      r"(?P<q>(?P<n>\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s+gallons)\b(?!\s*(?:per|/|a\s+(?:minute|day)))",
                      re.I)
# where the waste went: a named water after these words in a statement sentence; never a river's groundwater
# ("into Black Rascal Creek", "into south branch of Tule River", "to the bank of Travers Creek", "into adjacent surface
# water feature (White River)")
_DEST_BEFORE = re.compile(r"(?:\b(?:to|into|in|onto|reached|entered|reach|enter)\s+(?:the\s+|an?\s+)?"
                          r"(?:(?:adjacent|nearby)\s+)?(?:(?:(?:north|south|east|west|middle|upper|lower)\s+)?"
                          r"(?:branch|fork|bank|side)\s+of\s+(?:the\s+)?)?|\bwaters?(?:\s+(?:feature|body|way))?\s*\()$",
                          re.I)
_GROUNDWATER_OF = re.compile(r"\bground\s*waters?\s+of\s+(?:the\s+)?$", re.I)

# a date in a text: "12/12/00", "9/21/2006", "24 June 2009", "June 24, 2009"
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                        "dec"), 1)}
_MON = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE_TEXT = (rf"(?:\d{{1,2}}/\d{{1,2}}/(?:\d{{4}}|\d{{2}})\b|\d{{1,2}}\s+{_MON}\.?,?\s+\d{{4}}\b|"
             rf"{_MON}\.?\s+\d{{1,2}},?\s+\d{{4}}\b)")
# after the stated discharge in its sentence: "... into Black Rascal Creek on 19 October 2017", "DISCHARGES OBSERVED ON
# 12/12/00", "observed during compliant inspection on 24 June 2009"; the words between name no other act
_OTHER_ACT = r"(?:NOV|notice|letter|order|issued|sent|dated|due|by|until|rescind\w*|respon\w*|submit\w*|received)"
START_AFTER = re.compile(rf"^(?:(?!\b{_OTHER_ACT}\b)[^.;:]){{0,140}}?\b(?:(?P<seen>observed|found|noted|seen|"
                         rf"documented)\s+(?:(?:during|at)\s+(?:an?\s+|the\s+)?(?:[\w-]+\s+){{0,2}}?inspection\s+"
                         rf"(?:conducted\s+)?)?)?on\s+(?P<d>{DATE_TEXT})", re.I)
# a sentence's own event: an observation, a finding, a violation stated, an inspection or a date ("Prohibition A.4
# Evidence of leakage through south pond's 40 mil HDPE liner" 351195)
EVENT = re.compile(rf"\b(?:observed|found|noted|seen|saw|documented|witnessed|discovered|occurred|occurring|evidence|"
                   rf"violat\w*|inspection|inspected)\b|\bon\s+{DATE_TEXT}", re.I)
# before it: "On 21 March 2019, Regional Board staff observed ...", "violation observed during inspection on 9/21/2006:"
START_BEFORE = re.compile(rf"(?:\bOn\s+(?P<d1>{DATE_TEXT}),?\s+(?:[\w-]+\s+){{0,5}}?(?:staff\s+)?(?:observed|found|"
                          rf"noted|saw)\b|\b(?:observed|found|noted)\s+(?:(?:during|at)\s+(?:an?\s+|the\s+)?"
                          rf"(?:[\w-]+\s+){{0,2}}?inspection\s+(?:conducted\s+)?)?on\s+(?P<d2>{DATE_TEXT})\s*:)", re.I)


def _norm(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def empty(v) -> bool:
    """A value the data set serves for nothing: None, blank, "NaN" (text columns) or NaN (numeric columns)."""
    if v is None:
        return True
    if isinstance(v, float):
        return math.isnan(v)
    return isinstance(v, str) and v.strip() in ("", "NaN", "nan")


def slim(row: dict) -> dict:
    """A row's COLUMNS with a value, as served (numbers that are whole stay whole)."""
    out = {}
    for k in COLUMNS:
        v = row.get(k)
        if empty(v):
            continue
        if isinstance(v, float) and v.is_integer() and k in ("FACILITY ID",):
            v = int(v)
        out[k] = v
    return out


def reading_text(text: str | None) -> str:
    """The text as the cutters read it: the data set's "<CR>" marks are line breaks."""
    return str(text or "").replace("<CR>", "\n")


def text_of(row: dict) -> tuple[str, str]:
    """(text, basis): the description, or the title when the description is empty."""
    d = row.get("DESCRIPTION")
    if not empty(d) and _norm(d):
        return str(d), "description"
    return str(row.get("TITLE") or ""), "title"


def candidate(row: dict) -> bool:
    """A row the reader saves: its description or title holds a release word (WORDS)."""
    return any(WORDS.search(str(row.get(k) or "")) for k in ("DESCRIPTION", "TITLE") if not empty(row.get(k)))


def items(sentence: str) -> list[tuple[int, int]]:
    """The spans of a sentence's items: its parts (the shared parts) cut at commas, semicolons, colons, dashes and
    numbered items (ITEM_SPLIT)."""
    out = []
    for start, end in part_spans(sentence):
        pos = start
        for m in ITEM_SPLIT.finditer(sentence, start, end):
            if m.start() > pos:
                out.append((pos, m.start()))
            pos = m.end()
        if end > pos:
            out.append((pos, end))
    return out


def part_spans(sentence: str) -> list[tuple[int, int]]:
    """The spans of a sentence's parts (the shared parts: its clauses), the whole sentence when one cannot be found."""
    out, cur = [], 0
    for p in S.parts(sentence) or [sentence]:
        start = sentence.find(p, cur)
        if start < 0:
            return [(0, len(sentence))]
        cur = start + len(p)
        out.append((start, cur))
    return out


def whole_sentences(text: str) -> list[tuple[int, int]]:
    """The spans of a text's whole sentences for quoting: cut at a full stop, a question or exclamation mark before a
    capital or the end, and at a line break, never after an abbreviation, a letter, a roman numeral, an item number or
    a dotted label (QUOTE_JOIN)."""
    out, cur = [], 0
    for m in SENTENCE_END.finditer(text):
        if m.group(0) == "." and QUOTE_JOIN.search(text[cur:m.start()]):
            continue
        if text[cur:m.start() + 1].strip():
            out.append((cur, m.start() + (0 if m.group(0) == "\n" else 1)))
        cur = m.end()
        while cur < len(text) and text[cur].isspace():
            cur += 1
    if text[cur:].strip():
        out.append((cur, len(text)))
    return out


def clause_of(sentence: str, pos: int) -> tuple[int, int]:
    """The span of the clause that holds pos: its part (the shared parts), cut again at ", and" and ", but"."""
    start, end = next((sp for sp in part_spans(sentence) if sp[0] <= pos < sp[1]), (0, len(sentence)))
    for c in CLAUSE_CUT.finditer(sentence, start, end):
        if c.end() <= pos:
            start = c.end()
        elif c.start() > pos:
            end = c.start()
            break
    return start, end


def doubted(sentence: str, m: re.Match) -> bool:
    """Whether a negation or doubt after the word denies the release (DOUBT): read to the end of the word's part and
    through the parts after it that continue it with no subject of their own (BARE_PART), never in a relative clause
    opened after the word."""
    parts = part_spans(sentence)
    i = next((k for k, sp in enumerate(parts) if sp[0] <= m.start() < sp[1]), None)
    if i is None:
        return False
    end = parts[i][1]
    for sp in parts[i + 1:]:
        if not BARE_PART.match(sentence[sp[0]:sp[1]]):
            break
        end = sp[1]
    scope = sentence[m.end():end]
    rel = _RELATIVE_OPEN.search(scope)
    for d in DOUBT.finditer(scope):
        if rel and rel.start() < d.start() and not BARE_PART.match(sentence[m.end() + d.start():]):
            # a relative clause opened between the word and the doubt: its own words ("a pit that has not been
            # certified"); a doubt of the main clause after a comma closes it ("Discharge ..., reported by a neighbor,
            # was not observed")
            if "," not in scope[rel.start():d.start()]:
                continue
        return True
    return False


def occurrence_reason(sentence: str, item: tuple[int, int], m: re.Match, text: str,
                      quoted: bool = False) -> str | None:
    """None when the word at m states a release in its item, else the class that leaves it out (REASONS). A quoted
    condition: a condition in the word's item, a provision or liability rule in the word's clause, or a sentence that
    names a label and holds no event (quoted), unless the text says the prohibition was violated. The other words in
    the item, before the word, and a negation or doubt after it (doubted)."""
    whole = sentence[item[0]:item[1]]
    before = sentence[item[0]:m.start()]
    clause = sentence[slice(*clause_of(sentence, m.start()))]
    if EFFLUENT.search(whole) and LIMIT_VERB.search(whole):
        return "effluent_limits"
    if (CONDITION.search(whole) or PROVISION.search(clause) or quoted) and not VIOLATED_PROHIBITION.search(text):
        return "condition_quoted"
    if OPERATION.search(whole):
        return "operation_terms"
    if PREVENTION.search(before):
        return "prevention"
    if HYPOTHETICAL.search(before):
        return "hypothetical"
    if POTENTIAL.search(before):
        return "potential_or_threat"
    if DENIAL.search(before) or doubted(sentence, m):
        return "denial"
    if REPORTS.search(before):
        return "reports_and_records"
    return None


def dest_off(after: str) -> bool:
    """Whether the words after a release word, to the next relative word, "but", mark or "and" that no destination
    follows, take the waste into, onto or to a place off the containment (DEST_PREP, never "adjacent to ..." and the
    like) or off the property."""
    stop = DEST_STOP.search(after)
    scope = after[:stop.start()] if stop else after
    if OFF_PROPERTY.search(scope):
        return True
    for d in DEST_PREP.finditer(scope):
        prev = re.search(r"(\w+)\s*$", scope[:d.start()])
        if not (prev and re.fullmatch(_NEAR, prev.group(1), re.I)):
            return True
    return False


def ground_off(text: str, at: int, after: str) -> bool:
    """Whether the ground the words after a leak or a flow name (GROUND_DEST, to the next stop) is ground the board's
    text says does not drain to the retention system: NOT_RETENTION in the same whole sentence or the next, whose own
    subject (from the sentence's start, its last semicolon or item number) names that ground's head word."""
    stop = DEST_STOP.search(after)
    g = GROUND_DEST.search(after[:stop.start()] if stop else after)
    if not g:
        return False
    heads = {w.lower().rstrip("s") for w in re.findall(r"\b(?:areas?|ground|lands?|soil)\b", g.group(0), re.I)}
    whole = whole_sentences(text)
    i = next((k for k, (a, b) in enumerate(whole) if a <= at < b), None)
    if i is None:
        return False
    for a, b in whole[i:i + 2]:
        for nr in NOT_RETENTION.finditer(text, a, b):
            start = max([a] + [a + x.end() for x in re.finditer(r";|\d{1,2}\)", text[a:nr.start()])])
            subject = text[start:nr.start()]
            if any(re.search(rf"\b{h}s?\b", subject, re.I) for h in heads):
                return True
    return False


def release_condition(sentence: str, item: tuple[int, int], m: re.Match, text: str = "", at: int = 0) -> bool:
    """Whether a word that no exclusion holds states a release: a word of KW or OVERTOP wherever the waste went; a
    leak from storage, a pipe, a valve or a flush lane (LEAK_SOURCE in its item), wherever it went, or into a place off
    the containment; "released" with a waste named in its sentence; drained, flowed or ran off from storage
    (FROM_STORAGE) or into, onto or to a place off the containment or off the property (dest_off), its subject no
    place; entered a place off the containment (ENTER_DEST) with a waste before it. A leak or a flow onto ground the
    board's text says does not drain to the retention system (ground_off) is off the containment."""
    word, whole = m.group(0), sentence[item[0]:item[1]]
    after, before = sentence[m.end():item[1]], sentence[item[0]:m.start()]
    if KW.fullmatch(word) or OVERTOP.fullmatch(word):
        return True
    rest = sentence[m.end():]
    if LEAK.fullmatch(word):
        return bool(LEAK_SOURCE.search(whole) or dest_off(rest) or ground_off(text, at + m.start(), rest))
    if RELEASED.fullmatch(word):
        return bool(WASTE_WORD.search(sentence))
    if ENTER.fullmatch(word):
        # the waste enters ("corral runoff entering Palmer Drain" 391954), never an animal ("cows from entering creek")
        return bool(ENTER_DEST.match(after) and WASTE_WORD.search(before)) and not PLACE_SUBJECT.search(before.rstrip())
    if PLACE_SUBJECT.search(before.rstrip()):
        return False
    return bool(FROM_STORAGE.match(after) or dest_off(rest) or ground_off(text, at + m.start(), rest))


def complaint_frame(sentence: str) -> bool:
    """Whether a sentence holds a complaint's frame (COMPLAINT_FRAME), the board's own complaint documents and
    inspections masked (BOARD_COMPLAINT)."""
    return bool(COMPLAINT_FRAME.search(BOARD_COMPLAINT.sub(lambda x: " " * len(x.group(0)), sentence)))


def read_text(text: str | None) -> dict:
    """{class, statements, quotes, alleged, alleged_quotes, denied, reasons}: the clauses of the text that state a
    release in the board's own words (statements) and the whole sentences that hold them (quotes), those whose release
    words are a complaint's account (alleged, alleged_quotes), those that deny or doubt the release (denied), and the
    reason of each word that states none (module docstring). An action whose only release words are a complaint's is
    complaint_not_confirmed: the board's own words confirm a complaint only by stating the release themselves, staff
    the subject of the release words."""
    t = reading_text(text)
    whole = whole_sentences(t)
    statements, alleged, denied, reasons, said_at, heard_at = [], [], [], [], [], []
    cur = 0
    for c in S.clauses(t):
        at = t.find(c, cur)
        at = at if at >= 0 else cur
        cur = at + len(c)
        said, heard, doubt = False, False, False
        names = [n.span() for n in NAMES.finditer(c)]
        spans = items(c)
        framed = complaint_frame(c)
        for m in WORDS.finditer(c):
            if any(a <= m.start() < b for a, b in names):
                continue
            item = next((sp for sp in spans if sp[0] <= m.start() < sp[1]), (0, len(c)))
            i = next((k for k, (a, b) in enumerate(whole) if a <= at + m.start() < b), None)
            here = t[slice(*whole[i])] if i is not None else c
            label = LABEL.search(here) or (i is not None and i > 0 and LABEL.search(t[slice(*whole[i - 1])]))
            quoted = bool(label) and not EVENT.search(here)
            why = occurrence_reason(c, item, m, t, quoted)
            if why is None and not release_condition(c, item, m, t, at):
                why = "no_release_off_containment"
            if why is not None:
                reasons.append(why)
                doubt = doubt or why == "denial"
                continue
            if framed and not STAFF_SUBJECT.search(c[:m.start()]):
                heard = True
            else:
                said = True
        if said:
            statements.append(c)
            said_at.append(at)
        elif heard:
            alleged.append(c)
            heard_at.append(at)
        elif doubt:
            denied.append(c)

    def quotes(offsets):
        out = []
        for o in offsets:
            q = next((t[a:b].strip() for a, b in whole if a <= o < b), None)
            if q and q not in out:
                out.append(q)
        return out
    if statements:
        cls = SELECTED
    elif alleged:
        cls = "complaint_not_confirmed"
    elif reasons:
        cls = min(reasons, key=REASONS.index)
    else:
        cls = "names_only"
    return {"class": cls, "statements": statements, "quotes": quotes(said_at), "alleged": alleged,
            "alleged_quotes": quotes(heard_at), "denied": denied, "reasons": sorted(set(reasons), key=REASONS.index)}


def action_day(row: dict) -> str | None:
    """The action's effective date (MM/DD/YYYY) as YYYY-MM-DD, or None."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(row.get(DATE) or "").strip())
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date().isoformat()
    except ValueError:
        return None


def action_class(row: dict) -> tuple[str, dict]:
    """(class, the text's reading) of a saved row: SELECTED or one of LEFT_OUT (module docstring)."""
    text, _ = text_of(row)
    reading = read_text(text)
    day = action_day(row)
    if day is None:
        return "no_date", reading
    if day < FROM_DAY:
        return "before_2000", reading
    if str(row.get("ENF ACTION STATUS") or "").strip().lower() == "withdrawn" or WITHDRAWN_TEXT.search(text):
        return "withdrawn", reading
    return reading["class"], reading


# ---------------------------------------------------------------- what a statement says

def materials(statements: list[str]) -> list[str]:
    """The wastes the statement sentences name as discharged, as written, each once (compared without case); a word
    that a longer one of the list holds whole adds nothing."""
    out, seen = [], set()
    for c in statements:
        found = [(m.start("m"), m.group("m")) for rx in (MATERIAL_AFTER, MATERIAL_BEFORE) for m in rx.finditer(c)]
        for _, w in sorted(found):
            w = _norm(w)
            if w.lower() not in seen:
                seen.add(w.lower())
                out.append(w)
    return [w for w in out if not any(o != w and re.search(rf"\b{re.escape(w)}\b", o, re.I) for o in out)]


def quantity(statements: list[str]) -> tuple[str | None, float | None]:
    """(quantity as written, gallons) from "discharge of <n> gallons" in a statement sentence, the first one."""
    for c in statements:
        m = QUANTITY.search(c)
        if m:
            return m.group("q"), float(m.group("q").split()[0].replace(",", ""))
    return None, None


def downstream_at(before: str) -> bool:
    """Whether a named water after these words is downstream of a conduit the waste entered (DOWNSTREAM, its relative
    clause not the waste's own; CONDUIT_TRIB)."""
    if CONDUIT_TRIB.search(before):
        return True
    d = DOWNSTREAM.search(before)
    return bool(d) and not re.search(rf"\b{_HEAD}\s*,?\s*$", before[:d.start()], re.I)


def destination_waters(statements: list[str]) -> tuple[str | None, list[str]]:
    """(the named waters, the shared NAMED_CASE, a statement sentence writes as where the waste went, each once; the
    named waters it writes downstream of a conduit (downstream_at), kept apart)."""
    out, down = [], []
    for c in statements:
        for m in S.NAMED_CASE.finditer(c):
            before, n = c[:m.start()], S._named(m.group(0))
            trib = _TRIB_OPEN.match(m.group(0))
            if trib and CONDUIT_TRIB.search(before + trib.group(0)):
                # "into a community drain tributary to San Luis Creek" (395933): the drain's downstream water
                n = n[len(trib.group(0)):] if n and n.lower().startswith(trib.group(0).lower()) else n
                if n and n.lower() not in {x.lower() for x in down}:
                    down.append(n)
                continue
            if not _DEST_BEFORE.search(before[-40:]) or _GROUNDWATER_OF.search(before[-40:]):
                continue
            into = down if downstream_at(before) else out
            if n and n.lower() not in {x.lower() for x in into}:
                into.append(n)
    return "; ".join(out) or None, down


def split_downstream(names: str | None, statements: list[str]) -> tuple[str | None, list[str]]:
    """The shared rules' named waters split into those the waste entered and those a statement writes only downstream
    of a conduit (downstream_at at every place it is written)."""
    keep, down = [], []
    for n in [x for x in (names or "").split("; ") if x]:
        spots = [c[:k.start()] for c in statements for k in re.finditer(re.escape(n), c, re.I)]
        (down if spots and all(downstream_at(b) for b in spots) else keep).append(n)
    return "; ".join(keep) or None, down


def _date(text: str) -> str | None:
    """A DATE_TEXT as YYYY-MM-DD, or None (a two-digit year is 20yy)."""
    t = text.strip().rstrip(",")
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})", t)
    try:
        if m:
            y = int(m.group(3))
            return datetime(y + 2000 if y < 100 else y, int(m.group(1)), int(m.group(2))).date().isoformat()
        m = re.fullmatch(rf"(\d{{1,2}})\s+({_MON})\.?,?\s+(\d{{4}})", t, re.I)
        if m:
            return datetime(int(m.group(3)), _MONTHS[m.group(2)[:3].lower()], int(m.group(1))).date().isoformat()
        m = re.fullmatch(rf"({_MON})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})", t, re.I)
        if m:
            return datetime(int(m.group(3)), _MONTHS[m.group(1)[:3].lower()], int(m.group(2))).date().isoformat()
    except ValueError:
        return None
    return None


def start_of(statements: list[str], published_day: str) -> dict | None:
    """{day, basis, words} of the release's date a statement sentence gives (module docstring), the earliest; None
    when none does or the date is after the action's."""
    found = []
    for c in statements:
        for kw in WORDS.finditer(c):
            m = START_AFTER.match(c[kw.end():])
            if m:
                found.append((_date(m.group("d")), "observed" if m.group("seen") else "occurred", c))
        for m in START_BEFORE.finditer(c):
            if WORDS.search(c[m.end():]) or WORDS.search(c[m.start():m.end()]):
                found.append((_date(m.group("d1") or m.group("d2")), "observed", c))
    found = [f for f in found if f[0] and f[0] <= published_day]
    if not found:
        return None
    day, basis, words = min(found, key=lambda f: f[0])
    return {"day": day, "basis": basis, "words": words}


def at_midnight(day: str) -> str:
    y, mo, d = (int(x) for x in day.split("-"))
    return datetime(y, mo, d, tzinfo=TZ).isoformat()


def point_of(row: dict) -> tuple[float | None, float | None]:
    """The row's latitude and longitude as numbers inside California, not (0, 0); else (None, None)."""
    try:
        lat, lon = float(row.get("PLACE LATITUDE")), float(row.get("PLACE LONGITUDE"))
    except (TypeError, ValueError):
        return None, None
    if not (math.isfinite(lat) and math.isfinite(lon)) or (lat, lon) == (0, 0):
        return None, None
    if not (CA_BOX[0] <= lat <= CA_BOX[1] and CA_BOX[2] <= lon <= CA_BOX[3]):
        return None, None
    return lat, lon


def authority_of(row: dict) -> str:
    """The regional board of the row's REGION (the data dictionary's names), or the state board."""
    region = REGIONS.get(str(row.get("REGION") or "").strip().upper())
    if not region:
        return STATE_BOARD
    return f"California Regional Water Quality Control Board, {region} Region (an enforcement action)"


def county_name(v) -> str | None:
    v = _norm(v)
    if not v:
        return None
    return v if re.search(r"\bcounty$", v, re.I) else f"{v} County"


def row_url(eid: str) -> str:
    return f"{ROW_URL}?{urlencode({'resource_id': RESOURCE, 'filters': json.dumps({EID: eid})})}"


# ---------------------------------------------------------------- the network

class ReadFailed(ValueError):
    """A read that cannot be folded (module docstring)."""


def _take(counter: Requests) -> None:
    if not counter.take():
        raise ReadFailed("the run's request budget is spent")


def _bounded_json(r):
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise ReadFailed(f"the answer states more than {MAX_BYTES} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise ReadFailed(f"the answer passed {MAX_BYTES} bytes: not read")
        body.append(piece)
    try:
        return json.loads(b"".join(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadFailed("the data set did not answer JSON") from e


def result_of(answer) -> dict:
    """CKAN's result of a successful answer; ReadFailed otherwise."""
    if not isinstance(answer, dict) or answer.get("success") is not True or not isinstance(answer.get("result"), dict):
        raise ReadFailed("the data set's answer is not a successful result")
    return answer["result"]


def get_json(url: str, params: dict | None, counter: Requests, get=None) -> dict:
    """One GET by the shared transport, counted, PAUSE_S after the last; a redirect or an error answer fails."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers={**HEADERS, "Accept": "application/json"},
                 timeout=(20, 300), params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise ReadFailed("the data set answered with a redirect")
        r.raise_for_status()
        return result_of(_bounded_json(r))
    finally:
        r.close()


def metadata_modified(desc) -> str:
    """The resource's metadata_modified (CKAN's time with no zone, UTC) as given; ReadFailed when there is none."""
    v = desc.get("metadata_modified") if isinstance(desc, dict) else None
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?", v.strip()):
        raise ReadFailed("the resource's description gives no metadata_modified")
    return v.strip()


def count_of(result) -> int:
    """The count(*) answer ({"records": [{"n": 4836}]}) as a whole number from 1 to MAX_ROWS."""
    recs = result.get("records") if isinstance(result, dict) else None
    n = recs[0].get("n") if isinstance(recs, list) and len(recs) == 1 and isinstance(recs[0], dict) else None
    if isinstance(n, str) and n.isdigit():
        n = int(n)
    if not isinstance(n, int) or isinstance(n, bool):
        raise ReadFailed("the data set's count is not a whole number")
    if not 0 < n <= MAX_ROWS:
        raise ReadFailed(f"the data set's count is {n}, outside 1 to {MAX_ROWS}")
    return n


def page_rows(result) -> list[dict]:
    """A page's rows; ReadFailed when the page says its records were truncated or is not a list of objects."""
    if result.get("records_truncated"):
        raise ReadFailed("the data set says the page's records were truncated")
    rows = result.get("records")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ReadFailed("the data set's rows are not a list of objects")
    return rows


def check_rows(rows, count: int) -> list[dict]:
    """The rows of a read; ReadFailed when a row lacks a column of COLUMNS or holds an EID that is not a whole number,
    an EID repeats, or the rows differ in number from the count."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ReadFailed("the data set's rows are not a list of objects")
    if len(rows) != count:
        raise ReadFailed(f"{len(rows)} rows read where the data set states {count}")
    seen = set()
    for r in rows:
        if any(k not in r for k in COLUMNS):
            raise ReadFailed("a row lacks a column the reader reads: a changed data set")
        eid = str(r.get(EID) or "").strip()
        if not re.fullmatch(r"[1-9]\d{0,9}", eid):
            raise ReadFailed("a row's enforcement id is not a whole number")
        if eid in seen:
            raise ReadFailed("an enforcement id repeats in the read")
        seen.add(eid)
    return rows


def sql(columns: str, tail: str = "") -> str:
    return f'SELECT {columns} FROM "{RESOURCE}" WHERE {SQL_WHERE}{tail}'


def read_table(counter: Requests, started: float, get=None, clock=time.monotonic) -> dict:
    """{count, rows}: the count, then every page (the count's request and one a page)."""
    count = count_of(get_json(SQL_URL, {"sql": sql("count(*) AS n")}, counter, get))
    cols = ", ".join(f'"{c}"' for c in COLUMNS)
    rows: list[dict] = []
    while len(rows) < count:
        if clock() - started > RUN_WALL_S:
            raise ReadFailed(f"the run passed {RUN_WALL_S} seconds before every page was read")
        page = page_rows(get_json(SQL_URL, {"sql": sql(cols, f' ORDER BY "_id" LIMIT {PAGE} OFFSET {len(rows)}')},
                                  counter, get))
        if not page:
            break
        rows += page
    return {"count": count, "rows": check_rows(rows, count)}


# ---------------------------------------------------------------- the saved state

def check_short(state: dict, rows: list[dict]) -> None:
    prev = (state.get("resource") or {}).get("count")
    if prev and len(rows) < SHORT_SHARE * prev:
        raise ReadFailed(f"the data set holds {len(rows)} rows where the last read held {prev}: a short read, the "
                         "saved records stay")


def fold(state: dict, read: dict, at: str) -> dict:
    """Merge a good read into state (check_short first). Returns the read's stats."""
    rows = read["rows"]
    check_short(state, rows)
    saved = state.setdefault("actions", {})
    seen, candidates, by_type, by_year = set(), 0, {}, {}
    for r in rows:
        eid = str(r[EID]).strip()
        seen.add(eid)
        t = _norm(r.get("ENFORCEMENT ACTION TYPE")) or "not stated"
        by_type[t] = by_type.get(t, 0) + 1
        y = (action_day(r) or "")[:4] or "no date"
        by_year[y] = by_year.get(y, 0) + 1
        is_candidate = candidate(r)
        candidates += is_candidate
        if not is_candidate and eid not in saved:
            continue
        new = slim(r)
        old = saved.get(eid) or {"first_seen_at": at}
        held = dict(old.get("held_cells") or {})
        for k in HELD:
            if k in new:
                held.pop(k, None)
            elif k in (old.get("row") or {}):
                new[k] = old["row"][k]
                held.setdefault(k, (old.get("last_seen_at") or at)[:10])
        entry = {"row": new, "first_seen_at": old.get("first_seen_at") or at, "last_seen_at": at}
        if held:
            entry["held_cells"] = held
        saved[eid] = entry
    for eid, a in saved.items():
        if eid not in seen and not a.get("gone_at"):
            a["gone_at"] = at
    return {"rows": len(rows), "candidates": candidates, "not_candidates": len(rows) - candidates,
            "by_type": dict(sorted(by_type.items())), "rows_by_year": dict(sorted(by_year.items()))}


# ---------------------------------------------------------------- the records

def make_record(eid: str, a: dict, at: str) -> dict | None:
    """The farm_release record of a saved action whose class is SELECTED, else None."""
    row = a["row"]
    cls, reading = action_class(row)
    if cls != SELECTED:
        return None
    text, basis = text_of(row)
    statements, alleged = reading["statements"], reading["alleged"]
    day = action_day(row)
    published = at_midnight(day)
    start = start_of(statements, day)
    rt = reading_text(text)
    # water reached on the board's own words: a complainant's words never make it yes (nor no)
    # a complaint's sentences and those that deny the release name no water and never make it yes
    left = set(alleged) | set(reading["denied"])
    own = "\n".join(c for c in S.clauses(rt) if c not in left) if left else rt
    w = S.water_reached([], [own])
    norm = S.normalise_caps(own)
    pairs = list(zip(S.clauses(norm), S.clauses(own)))
    drain = S._restore(S.drain_entered([norm]), pairs) if w["answer"] != "no" else None
    named, downstream = destination_waters(statements)
    shared, shared_down = split_downstream(w.get("waterbody_text"), statements)
    downstream = list(dict.fromkeys(downstream + shared_down))
    water = None if w["answer"] == "no" else (shared or named)
    mats = materials(statements)
    material = "; ".join(mats) or None
    facility = _norm(row.get("FACILITY NAME")) or None
    animal, animal_basis = S.animal_of(material, None, facility, [rt])
    if animal_basis:
        animal_basis = (animal_basis.replace("the incident statement", f"the board's {basis}", 1)
                        .replace("the site's name", "the facility's name", 1))
    qty, gal = quantity(statements)
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": w["answer"]}
    if material:
        farm["material_as_written"] = material
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if drain:
        farm["drain_entered_words"] = drain
    if qty:
        farm["quantity_as_written"] = qty
    if facility:
        farm["facility_as_written"] = facility
    lat, lon = point_of(row)
    said = " ".join(f'"{s}"' for s in reading["quotes"])
    raw = {"eid": eid, "action_type": row.get("ENFORCEMENT ACTION TYPE"), "action_status": row.get("ENF ACTION STATUS"),
           "effective_date": day, "title": row.get("TITLE"), "description": row.get("DESCRIPTION"),
           "text_basis": basis, "statements": reading["quotes"],
           "record_kind_basis": f"the board's {basis} states: {said}",
           "program": row.get("PROGRAM"), "region": row.get("REGION"), "facility_id": _id_text(row.get("FACILITY ID")),
           "facility_as_written": facility, "agency_as_written": row.get("AGENCY NAME"),
           "place_type": row.get("PLACE TYPE"), "place_subtype": row.get("PLACE SUBTYPE"),
           "address": row.get("PLACE ADDRESS"), "city": row.get("PLACE CITY"), "zip": row.get("PLACE ZIP"),
           "state": "CA", "county": county_name(row.get("PLACE COUNTY")), "county_as_written": row.get("PLACE COUNTY"),
           "wdid": row.get("WDID"), "reg_measure_id": row.get("REG MEASURE ID"),
           "reg_measure_type": row.get("REG MEASURE TYPE"), "measure_order_number": row.get("order__"),
           "action_order_number": row.get("order___resolution_number"), "row": row,
           "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "published_basis": "ENF ACTION EFFECTIVE DATE, the date the enforcement action became active",
           "published_precision": "day", "first_seen_at": a.get("first_seen_at"),
           "last_seen_in_source": (a.get("last_seen_at") or "")[:10] or None, "_read_at": a.get("last_seen_at") or at}
    if raw["facility_id"]:
        raw["facility_report_url"] = FACILITY_PAGE + raw["facility_id"]
    if lat is not None:
        raw["place_basis"] = PLACE_BASIS
    if start:
        raw.update(started_basis=start["basis"], started_words=start["words"], started_precision="day")
    if gal is not None:
        raw["volume_basis"] = "the gallons the board's text gives for the discharge"
    if a.get("held_cells"):
        raw["cells_from_an_earlier_read"] = a["held_cells"]
    if a.get("gone_at"):
        raw["no_longer_listed_since"] = a["gone_at"][:10]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'The board\'s {basis} says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if water and not shared:
        raw["water_name_basis"] = "the named water the board's text gives as where the waste went"
    if downstream:
        # the board's words of where a conduit the waste entered goes: kept, never the record's water
        raw["downstream_waters_as_written"] = downstream
    off = NOT_RETENTION.search(rt)
    if off:
        # the board's words that put the ground the waste reached outside the retention system (314590)
        raw["off_containment_words"] = next((rt[x:y].strip() for x, y in whole_sentences(rt) if x <= off.start() < y),
                                            None)
    if alleged:
        # a complaint's words the board quotes beside its own: kept, never a statement, a water or its name
        raw["complaint_words"] = reading["alleged_quotes"]
    return event(source_id=SOURCE_ID, source_record_id=eid, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=at_midnight(start["day"]) if start else None, ended_at=None, time_precision="day",
                 reported_at=None, published_at=published, source_updated_at=None,
                 fetched_at=a.get("last_seen_at") or at, material=material, volume_gal=gal,
                 volume_text=f"{gal:,.0f} gallons" if gal is not None else None, estimate_flag="unknown",
                 authority=authority_of(row), source_url=row_url(eid), raw=raw, parse_error=None, farm=farm)


def _id_text(v) -> str | None:
    if empty(v):
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip() or None


def same_text(row: dict) -> str:
    """An action's text for comparing: the description, or the title, with runs of blanks and letter case aside."""
    return re.sub(r"\s+", " ", reading_text(text_of(row)[0])).strip().lower()


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved action of the selected class, newest action first. A later action at
    the same facility id whose text is the same, blanks and case aside, is the same release recorded again: it is
    duplicate_of the earliest (by action date, then EID), so the release opens one window (raw.duplicate_basis)."""
    out, by_class = [], {c: 0 for c in (SELECTED,) + LEFT_OUT}
    for eid in sorted(state.get("actions") or {}, key=int):
        a = state["actions"][eid]
        cls, _ = action_class(a["row"])
        by_class[cls] += 1
        if cls == SELECTED:
            out.append(make_record(eid, a, at))
    first: dict[tuple, dict] = {}
    duplicates = 0
    for r in sorted(out, key=lambda r: (r["published_at"], int(r["source_record_id"]))):
        fac = r["raw"].get("facility_id")
        if not fac:
            continue
        key = (fac, same_text(r["raw"]["row"]))
        if key in first:
            r["duplicate_of"] = first[key]["event_id"]
            r["raw"]["duplicate_basis"] = (f"the same text at the same facility id as the board's action "
                                           f"{first[key]['source_record_id']}")
            duplicates += 1
        else:
            first[key] = r
    out.sort(key=lambda r: (r["published_at"], r["event_id"]), reverse=True)
    by_year: dict[str, int] = {}
    for r in out:
        by_year[r["published_at"][:4]] = by_year.get(r["published_at"][:4], 0) + 1
    return out, {"by_class": by_class, "by_year": dict(sorted(by_year.items())),
                 "water_reached": {x: sum(1 for r in out if r["farm"]["water_reached"] == x)
                                   for x in ("yes", "no", "not stated")},
                 "with_point": sum(1 for r in out if r["lat"] is not None),
                 "with_start": sum(1 for r in out if r["started_at"]), "duplicates": duplicates}


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def saved_answer(path: str) -> list:
    """The rows of a saved answer: a datastore_search_sql answer, its result, or a list of rows."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(doc, dict) and "result" in doc:
        doc = result_of(doc)
    if isinstance(doc, dict):
        doc = page_rows(doc)
    return doc


def main(argv=None, get=None, clock=time.monotonic) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    rows_file, resource_file = _arg(argv, "--rows"), _arg(argv, "--resource")
    try:
        state = read_json(state_path, {}) or {}
    except ValueError:
        # an unreadable state stops the run: the state file and the saved records stay as they are
        write_events(SOURCE_ID, [], ok=False, error=UNREADABLE_STATE, meta={"registry_ids": [SOURCE_ID]}, path=out)
        print(f"{SOURCE_ID}: {UNREADABLE_STATE}")
        return 1
    if not isinstance(state, dict):
        write_events(SOURCE_ID, [], ok=False, error=UNREADABLE_STATE, meta={"registry_ids": [SOURCE_ID]}, path=out)
        print(f"{SOURCE_ID}: {UNREADABLE_STATE}")
        return 1
    res = state.setdefault("resource", {})
    counter, errors, note, started = Requests(MAX_REQUESTS), [], "not due", clock()
    try:
        if rows_file:
            rows = saved_answer(rows_file)
            modified = metadata_modified(json.loads(Path(resource_file).read_text(encoding="utf-8")).get("result")) \
                if resource_file else "saved file"
            if not isinstance(rows, list) or not rows:
                raise ReadFailed("the saved answer holds no rows")
            read = {"count": len(rows), "rows": check_rows(rows, len(rows))}
            stats = fold(state, read, at)
            res.update(metadata_modified=modified, read_at=at, checked_at=at, count=read["count"], stats=stats,
                       candidate_version=CANDIDATE_VERSION)
            res.pop("last_failure", None)
            note = "read (saved file)"
        elif _hours_since(res.get("checked_at"), at) >= CHECK_H:
            res["checked_at"] = at          # the attempt: a check that fails is tried again after the interval
            modified = metadata_modified(get_json(RESOURCE_URL, {"id": RESOURCE}, counter, get))
            if modified != res.get("metadata_modified") or not state.get("actions") \
                    or res.get("candidate_version") != CANDIDATE_VERSION:
                read = read_table(counter, started, get, clock)
                stats = fold(state, read, at)
                res.update(metadata_modified=modified, read_at=at, count=read["count"], stats=stats,
                           candidate_version=CANDIDATE_VERSION)
                note = f"read, modified {modified}"
            else:
                note = f"unchanged, modified {modified}"
            res.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError) as e:
        note = "failed"
        errors.append(f"data set: {error_text(e)}")
        res["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = res.get("last_failure")
    if note == "not due" and lf:
        errors.append(f"data set: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check is due "
                      f"{CHECK_H} hours after it")
    write_json(state_path, state)
    recs, counts = records(state, at)
    meta = {"registry_ids": [SOURCE_ID], "url": SQL_URL, "page": PAGE_URL, "dictionary": DICTIONARY_URL,
            "requests": counter.made, "request_budget": MAX_REQUESTS,
            "resource": {"note": note, **{k: v for k, v in res.items() if k != "stats"}},
            "read_counts": res.get("stats"), "records": len(recs), "agency_records": len(recs),
            "left_out": {"by_class": {c: n for c, n in counts["by_class"].items() if c != SELECTED}},
            "by_year": counts["by_year"], "water_reached": counts["water_reached"], "with_point": counts["with_point"],
            "with_start": counts["with_start"], "duplicates": counts["duplicates"],
            "not_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": TIME_NOTE, "errors": errors[:5],
            "cadence": f"the resource's description once in {CHECK_H} hours (1 request); the count and the rows of "
                       "the two programs when its metadata_modified changes (2 requests and more for each page past "
                       "the first)"}
    if not state.get("actions"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: data set {note}; {len(recs)} records; {counter.made} requests")
    return 0 if state.get("actions") else 1


if __name__ == "__main__":
    sys.exit(main())
