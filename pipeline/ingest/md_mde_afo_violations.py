"""Violations that Maryland Department of the Environment (MDE) inspectors of animal feeding operations recorded,
where the inspector's text records manure, litter, leachate or another livestock waste moving beyond where it is kept,
as farm waste releases -> data/build/events/md-mde-afo-violations-farm.json.

Source (registry md-mde-afo-violations-farm; public, no sign-in, no token; licence Public Domain)
  The data set ksqf-gaqd on opendata.maryland.gov, "Maryland Department of the Environment - LMA Resource Management
  Program, Animal Feeding Operations Division(AFO) - Violations" (its description repeats the title; row label
  "Violations"; update frequency "Daily"; read 2026-12-23 at api/views/ksqf-gaqd.json). One row is one violation an
  inspector recorded: MDE's site number (ai_id), the operation and its owner as MDE names them (ai_name), the street
  address, the city, state and ZIP code, the county, the program (media, "SWP-AFO"), the violation's date
  (violation_date), the inspector's text (violation), its status (violation_status), its priority, the day it was
  resolved (resolved_date) and a link to a document (upload_id). 219 rows on 2026-12-23: 2022 7, 2023 none, 2024 142,
  2025 58, 2026 12. The data set holds no row dated 2023: a gap in the posted data, not a year without violations.
  The violation's date is the date of the inspection that recorded it, never the date of a release.

A run (each request through the shared transport, one at a time, PAUSE_S apart, counted in meta.requests)
  The data set's description (api/views/ksqf-gaqd.json) is asked once in CHECK_H (20) hours, counted from each
  attempt. When its rowsUpdatedAt differs from the last good read's, or nothing is saved, the data set's count
  (SoQL count(*)) and then every row in one answer ($limit LIMIT, ordered by row id) are read: 3 requests and about
  100 KB on 2026-12-23. MDE reloads the data set each morning, so a day's run makes 3 requests and the other hourly
  runs none. The whole data set is one answer, so a run never stops part way.
  A read fails, and nothing of it is folded (the saved records stay; meta.errors and state dataset.last_failure; the
  feed's health is false until a read succeeds), when a request fails or answers an error or a redirect; when an
  answer passes MAX_BYTES while it is received or is not JSON of the expected shape; when the description lacks a
  column the reader uses (NEEDED) or a rowsUpdatedAt; when the count is not a whole number, is zero or is above LIMIT;
  when the rows differ in number from the count; when a row lacks ai_id, violation_date or violation, holds a site
  number that is not a whole number, or a violation date that is not a date; or when the rows number fewer than
  SHORT_SHARE (nine tenths) of the last good read's or of the saved rows still listed (a few rows fewer is taken).

Inspections (one record per inspection: ai_id and the day of violation_date)
  Several violation rows of one inspection are one record, each text kept (raw.violations). The day keys the
  inspection: one inspection's rows carry clock times minutes apart (Kilby Farms, site 23560, 2024-02-15 13:33:59 and
  13:53:09), and the data set does not say what the time marks, so the time stays in raw only. A row is identified in
  its inspection by its violation date as written and its text; the same row served twice (rows 0 to 5 of
  2026-12-23 repeat two texts three times) is kept once and counted (raw.repeated_rows). A row a later good read no
  longer holds stays in its inspection, marked with the first read without it (raw.rows_no_longer_listed); an
  inspection with no row left in the data set keeps its record (raw.no_longer_listed_since, raw.last_seen_in_source).
  The operation's name, address, city and county, when a later read gives none for an inspection, keep the values
  of the saved read (raw.cells_from_an_earlier_read names each with the day of that read).

Selection (fixed rules on the inspector's text, sentence by sentence by the shared sentence cutter
ia_dnr_focomp_spills.clauses; never a model): row_class
  An inspection is kept when one of its rows is in a selected class:
  - waste_released: a sentence names a livestock waste (WASTE: manure, litter, leachate, silage or compost leachate,
    slurry, effluent, process wastewater or wastewater, animal, livestock or an animal's waste, the animals of the
    shared rules' list: cattle, dairy, hogs, poultry, horses, goats, sheep; a "Poultry Waste Storage Structure" names a
    structure, not a waste) and one of its clauses (ia_dnr_focomp_spills.parts) moves it: a movement (MOVE: discharged,
    discharging, ran or run off, runoff, runs, running, flowed or flows, drained or draining, seeped, overflowed,
    released, leaked, washed, escaped, entered) with where the waste went after it (DEST: into, onto, to or toward a
    water, a wetland, a ditch, a drain, a swale, a pipe, a culvert, the woods, a field or the ground; outside or beyond;
    or from a structure); a spill (SPILL) into or toward such a place ("Manure spilled into the creek"); or reached or
    entered with the place right after it ("Wastewater reached Mud Creek"). A denial, a purpose or a prevention before
    the movement in its clause leaves it out (NOT_MOVED: "No manure was discharged into the stream", "Repair the berm to
    prevent manure from flowing into the ditch"); a number ("barn No. 4") is no denial, and a prevention that failed
    ("The berm failed to prevent manure from flowing into the ditch") is a movement. Added 2026-12-26 for the words of
    MDE's inspection reports (ingest/md_mde_afo_inspections.py imports these rules; this data set's selection is
    unchanged): a likelihood, a possibility or a condition before the movement (HEDGED: "the wastewater is likely to
    discharge into Basin Run", "could have possibly washed into Basin Run", "if his operation is likely to cause a
    discharge of manure ... into the ground"), or one after it: between the movement and its place, or after a waste
    the clause names past the movement ("This spilling out manure has the potential to mix with stormwater during a rain
    event and end up discharging into Glade creek"; "... was exposed to stormwater, which is flows to a drainage ditch,
    placing the manure in a position likely to discharge"), a denial after it (DENIED_AFTER: "a discharge ... of manure
    ... was not observed", "liquid manure discharge was not currently present"), the words of a question (QUESTION: a
    checklist's "Is there any waste being discharged from the production area that enter waters of the State of
    Maryland?") and
    "to drain" as the verb leave it out; out through or from under a structure's walls or boards, from a side of a
    structure and a road are places beyond it ("seeped from under the outer perimeter sidewall boards", "seeped from
    the north side of the structure", "spilled onto the roadway"). Examples of 2026-12-23: "Ongoing
    discharge observed from the Silage Leachate bunkers / Leachate BMP into the adjacent wetlands and waterway" (23560);
    "Liquid manure run-off was also observed in the fields across the stream discharging from the fields onto the farm
    land and into the woods edge" (23560); "Leachate was observed draining outside the north wall of the PWSS" (160796);
    "a layer of thick black leachate on top of the water in the swale which runs through the pipe and into the
    Stormwater diversion ditch" (151610); "Compost leachate was observed ... on the ground that seeped from the
    structure" (153783).
  - stormwater_to_water: stormwater that carries a named livestock waste (manure, litter, leachate, wastewater)
    said to flow, run, drain, discharge, enter or reach a water (STORMWATER_TO: "manure-laden stormwater flows to Mill
    Creek"). Stormwater alone flowing to a water names no release: "The facility is a large AFO that maintained a
    maximum of 155,000 chickens other than laying hens with dry manure handling and storm-water from the facility
    flows to Connelly Mill Branch. The facility does not have General Discharge Permit coverage." (150711, 2026-06-10)
    says why the operation needs permit coverage and is left out under permits; stormwater channelled into a structure
    ("The Stormwater gets channeled into PWSS", 133672) is no flow to a water.
  Left out and counted by row (meta.left_out.by_class), in this order: fees ("2023 Annual Fee NOV");
  records_and_reports (documentation, logs, records, paperwork, the annual implementation report "AIR", manure
  analyses); waste_at_structure (a livestock waste named with no movement beyond where it is kept: "Manure was spilled
  over the sidewall of composter", "Poultry litter spillage as observed outside the structure that spilled over the
  rear backwall of the structure", "minimal ponding of leachate in PWSS #1", "residual tracking of manure on the
  Heavy Use Area (HUA) concrete pads"); mortality (composting dead birds and handling mortality); other (feed, trash,
  animals kept outside a designated area); permits (operating without permit coverage, 150711's stormwater text
  among them); structures_and_maintenance (storage structures, pads, swales, culverts, ponding stormwater, repairs);
  plans (CNMP, NMP); and structures_and_maintenance for any other text. On 2026-12-23: 6 rows selected in 4 inspections (2024 2, 2025 2).

Records (event id md-mde-afo-violations-farm:<ai_id>_<YYYYMMDD>; event_type farm_release; status "unknown"; no end)
  - record_kind agency_record: the violation MDE's inspector recorded. The record names the operation only as the data set's
    row does (farm.facility_as_written, the ai_name as written).
  - reported_at: the inspection's day (violation_date), day precision, as Maryland's date (America/New_York; the
    data set's dates are Socrata calendar dates with no time zone, and MDE is in Maryland). No start and no end: the
    data set gives neither. violation_status, priority, resolved_date and upload_id stay in raw.rows as served;
    a resolved date is never an end.
  - water_reached by the shared clause rules (ia_dnr_focomp_spills.water_reached and drain_entered, imported
    unchanged) over every violation text of the inspection, the selected ones first; "not stated" when they do not
    settle it. A no quotes its words in raw._no_water_reason; a not stated answer keeps the sentences that bear on it
    in raw._water_words.
  - The water's name: the shared rules' waterbody_text when they give one, else the named waters the selected texts
    write, by the shared naming rule (ia_dnr_focomp_spills.NAMED_CASE): "Basin Run" (23560). None when the answer is
    no.
  - material and farm.material_as_written: the livestock waste words of the selected rows as written ("Silage
    Leachate; Liquid manure"), or the waste a stormwater_to_water text says the stormwater carries.
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the material, the selected texts ("the violation
    text") and the operation's name.
  - Point: none on the record (lat, lon and coord_source stay empty; the record is placed by its words). The
    operation's location in MDE's own permit list (data set s4e3-7tuu, read by the md-mde-afo source, its last good
    read data/build/operations/md-mde-afo.json) for the same site number is kept in the record's data only:
    raw.permit_list_point {site_number, lat, lon, list, list_read_at} with raw.permit_list_point_note, never drawn and
    never the release's place. None where the list gives no point, (0, 0), a point outside Maryland or one the list
    marks as no coordinate. When that file is missing, cannot be read, is empty, differs from its own count or is
    shorter than nine tenths of the list last joined, the points of the last good join stand; a site a whole list
    gives no point for keeps the point an earlier list gave.
  - The operation's name, street address, city, state and ZIP code and county as written stay in raw; raw.county is
    "<county> County" for the county lists.
  - source_url: the data set's rows for that site number (resource/ksqf-gaqd.json?ai_id=<id>).

Run from pipeline/: python -m ingest.md_mde_afo_violations [--at ISO] [--state PATH] [--out PATH]
    [--operations PATH] [--rows ANSWER.json [--meta DESCRIPTION.json]]
  --rows reads a saved rows answer instead of the network (tests, replays); its own length stands for the count.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, http_get, now_iso, read_json, write_events
from common import write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests

SOURCE_ID = "md-mde-afo-violations-farm"
PERMIT_SOURCE = "md-mde-afo"
API = "https://opendata.maryland.gov"
DATASET = "ksqf-gaqd"
META_URL = f"{API}/api/views/{DATASET}.json"
ROWS_URL = f"{API}/resource/{DATASET}.json"
PAGE_URL = f"{API}/d/{DATASET}"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
OPERATIONS_PATH = BUILD_DIR / "operations" / f"{PERMIT_SOURCE}.json"
AUTHORITY = "Maryland Department of the Environment, Animal Feeding Operations Division (a violation an inspector recorded)"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
CHECK_H = 20                # the data set's description is asked once in this many hours
LIMIT = 10_000              # rows in one answer; a count above it fails the read (219 on 2026-12-23)
MAX_BYTES = 20_000_000      # an answer held to this while it is received (99,440 bytes for 219 rows)
SHORT_SHARE = 0.9           # a read with fewer rows than this share of the last good read's, or of the saved, is short
PAUSE_S = 1.0               # between two requests to the host
READS = 3                   # the description, the count and the rows
MAX_REQUESTS = READS * 4    # a run's budget: each read and the transport's further routes for it
NEEDED = ("ai_id", "ai_name", "addressinfo", "city_state_zip", "county", "violation_date", "violation",
          "violation_status", "resolved_date")
ROW_NEEDED = ("ai_id", "violation_date", "violation")
PLACE_FIELDS = ("ai_name", "addressinfo", "city_state_zip", "county")
MD_BOX = (37.85, 39.75, -79.50, -75.00)       # Maryland's extent (lat min, lat max, lon min, lon max)
DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?")
SITE = re.compile(r"[1-9]\d{0,8}")
TIME_NOTE = ("The data set's dates have no time zone; each is read as Maryland's date (America/New_York). "
             "violation_date is the date of the inspection that recorded the violation.")
RECORD_NOTE = ("A violation the Maryland Department of the Environment's animal feeding operation inspector recorded "
               "at an inspection, as the data set gives it. The data set gives the inspection's date and no end.")
GAP_NOTE = "The data set holds no violation dated 2023, a gap in the posted data."
PERMIT_POINT_NOTE = ("The operation's location in the Maryland Department of the Environment's animal feeding "
                     "operation permit list, found by the same site number. It is kept in the record's data only.")
PERMIT_LIST = "Maryland Department of the Environment animal feeding operation permits (md-mde-afo)"

# ---------------------------------------------------------------- the classes of a row (module docstring)
SELECTED = ("waste_released", "stormwater_to_water")
LEFT_OUT = ("fees", "records_and_reports", "waste_at_structure", "mortality", "other", "permits",
            "structures_and_maintenance", "plans")
CLASSES = SELECTED + LEFT_OUT
# the animals of the shared rules' list (cattle and dairy, hogs, poultry, horses, goats, sheep)
_ANIMALS = (r"(?:cows?|cattle|dairy|beef|bulls?|steers?|heifers?|calf|calves|hogs?|swine|pigs?|piglets?|sows?|boars?|"
            r"gilts?|poultry|chickens?|broilers?|hens?|layers?|pullets?|turkeys?|ducks?|geese|horses?|goats?|"
            r"sheep|lambs?|ewes?)")
_QUAL = rf"(?:(?:liquid|solid|dry|wet|raw|{_ANIMALS}|silage|compost(?:ing)?|spent)\s+)*"
WASTE = re.compile(rf"\b{_QUAL}(?:manure|litter|leachate|slurry|effluent|process\s+(?:waste\s*)?water|"
                   rf"waste\s*water|(?:animal|livestock|agricultural|{_ANIMALS})\s+wastes?)\b"
                   r"(?!\s+(?:storage|handling|management|analys[ie]s|exports?|application|equipment|structures?|"
                   r"areas?|logs?|records?|tonnage|transferred|operations?))", re.I)
MOVE = re.compile(r"\b(?:discharg(?:e|ed|es|ing)|ran\s+off|run[\s-]?offs?|runs|running|flow(?:ed|s|ing)?|"
                  r"drain(?:ed|s|ing)|seep(?:ed|s|ing|age)?|overflow(?:ed|s|ing)?|releas(?:e|ed|es|ing)|"
                  r"leak(?:ed|s|ing)|wash(?:ed|es|ing)|escap(?:e|ed|es|ing)|enter(?:ed|s|ing))\b", re.I)
# a spill moves the waste only into or toward a place (DEST_INTO): "Manure spilled into the creek"; spillage beside a
# structure ("spilled over the sidewall of composter") names no movement beyond it
SPILL = re.compile(r"\bspill(?:ed|s|ing)?\b", re.I)
# reached or entered with the place right after it: "Wastewater reached Mud Creek"
REACH = re.compile(r"\b(?:reach(?:ed|es|ing)?|enter(?:ed|s|ing)?)\b", re.I)
# a denial, a purpose or a prevention before the movement in its own clause: "No manure was discharged into the
# stream", "Repair the berm to prevent manure from flowing into the ditch"
NOT_MOVED = re.compile(r"\bno\b(?!\.?\s*\d)|\b(?:not|never|none|nor|without|prevent\w*|avoid\w*)\b|n't|"
                       r"\bto\s+(?:keep|stop|contain|block|divert)\b", re.I)
# a prevention that failed says the waste moved: "The berm failed to prevent manure from flowing into the ditch", "did
# not stop the manure from flowing"; taken out before NOT_MOVED is read
FAILED_TO_STOP = re.compile(r"\b(?:fail(?:ed|s|ing)?\s+to|unable\s+to|(?:did|could|was|were)\s+not|(?:did|could)n't|"
                            r"(?:was|were)n't)\s+(?:\w+\s+)?(?:prevent|stop|keep|contain|block|divert|avoid)\w*\b", re.I)
# a movement told as a likelihood, a possibility or a condition before it in its clause names no release (MDE's
# inspection reports, read 2026-12-26: "During a significant rain event the wastewater is likely to discharge into Basin
# Run", "residual land applications of manure ... could have possibly washed into Basin Run", "if his operation is
# likely to cause a discharge of manure, litter or process wastewater ... into the ground or surface waters"); "may" in
# lower case only ("May 3, 2026" is the month)
HEDGED = re.compile(r"\b(?:could|would|might|likely|possibl[ey]|potential(?:ly)?|if)\b|(?-i:\bmay\b)", re.I)
# a movement denied after it in its clause: "a discharge to ground or surface waters of this State of manure, litter or
# process wastewater from the production area under your control was not observed", "... has not been observed" (the
# closing words of MDE's compliance evaluation reports)
DENIED_AFTER = re.compile(r"\b(?:was|were|is|are|has|have|had)\s*(?:not|never|n['’]t)\s+(?:\w+ly\s+)?(?:been\s+)?"
                          r"(?:observed|found|noted|seen|documented|detected|evident|identified|witnessed|present)\b",
                          re.I)
# the words up to a question mark ask a question (an inspection checklist's item: "Is there any waste being discharged
# from the production area that enter waters of the State of Maryland?"): they state nothing
QUESTION = re.compile(r"^[^?]*\?")
_PLACE = (r"(?:the\s+|a\s+|an\s+|adjacent\s+(?:to\s+)?(?:a\s+|the\s+)?|nearby\s+|stormwater\s+|storm-water\s+|"
          r"diversion\s+)*")
# a road is beyond a farm's storage as in the shared rules' places beyond (ia_dnr_focomp_spills PLACE_BEYOND): "Manure
# and animal debris has been spilled onto the roadway while transporting it to the manure lagoon" (MDE, 2026-09-24)
_TARGET = (rf"(?:{S.WATER}|wetlands?|ditch(?:es)?|drains?|swales?|pipes?|culverts?|woods?|fields?|ground|"
           r"farm\s+land|outfall|roads?|roadways?)")
# "to drain" with no article is the verb ("... to direct the leachate flows to a vertical standpipe ..., which allows
# the leachate to drain through the holes into a 1000 gallon holding tank"), never a drain as the place
DEST_INTO = re.compile(rf"\b(?:into|in\s+to|onto|to(?!\s+drain\b)|toward|towards)\s+{_PLACE}(?:[\w-]+\s+){{0,2}}?"
                       rf"{_TARGET}\b", re.I)
# out through or from under a structure's walls (MDE's inspection reports: "A black compost leachate was observed on the
# ground that seeped from under the outer perimeter sidewall boards", "... that seeped through the sidewall boards")
_THROUGH_WALL = (r"\b(?:from\s+(?:under|beneath)|through|under|beneath)\s+(?:the\s+|its\s+)?(?:[\w-]+\s+){0,3}?"
                 r"(?:side\s*walls?|walls?|boards?)\b")
# from a structure, or from a side of it ("compost leachate was on the ground that seeped from the north side of the
# structure", MDE's inspection report of 2025-05-29 at site 153783)
DEST = re.compile(rf"{DEST_INTO.pattern}|{_THROUGH_WALL}|\b(?:outside|beyond|off[\s-]?site|from\s+the\s+(?:[\w-]+\s+)?"
                  r"(?:(?:side|end|corner|wall|base|bottom)\s+of\s+the\s+)?(?:structure|PWSS|bunkers?|BMP|pond|"
                  r"lagoon|pit|tank|storage))\b", re.I)
DEST_NEXT = re.compile(rf"\s+{_PLACE}(?:[\w-]+\s+){{0,2}}?{_TARGET}\b", re.I)
# stormwater that carries a named livestock waste, moving to a water: "manure-laden stormwater flows to Mill Creek",
# "stormwater mixed with leachate drains into the creek". Stormwater alone flowing to a water names no release: "dry
# manure handling and storm-water from the facility flows to Connelly Mill Branch" (150711) states why the operation
# needs discharge permit coverage, and the manure there is handled, not moving.
_IN_WATER = r"(?:manure|litter|leachate|waste\s*water|process\s+(?:waste\s*)?water|(?:animal|livestock|poultry)\s+wastes?)"
STORMWATER_TO = re.compile(rf"\b(?:{_IN_WATER}[\s-]+(?:laden|contaminated|impacted|tainted)\s+storm[\s-]?water|"
                           rf"storm[\s-]?water\s+(?:[\w-]+\s+){{0,3}}?(?:with|carrying|containing|contaminated\s+"
                           rf"(?:with|by)|mixed\s+with|laden\s+with)\s+(?:[\w-]+\s+){{0,2}}?{_IN_WATER})\b"
                           rf"[^.;]{{0,80}}?\b(?:flow(?:s|ed|ing)?|runs?|ran|drain(?:s|ed|ing)?|discharg(?:es|ed|ing)|"
                           rf"enter(?:s|ed|ing)?|reach(?:es|ed|ing)?)\s+(?:(?:in)?to\s+)?{_PLACE}(?P<w>{S.WATER})", re.I)
FEES = re.compile(r"\bannual\s+fee\b|\bfees?\b", re.I)
RECORDS = re.compile(r"\b(?:documentations?|records?|logs?|paperwork|analysis|nonsubmittal|submit\w*|tonnage|"
                     r"altered)\b|(?-i:\bAIR\b)", re.I)
MORTALITY = re.compile(r"\bmortality\b|\bdead\s+bird\s+compost|\bcompost(?:ing)?\s+birds?\b|\bcomposting\s+in\b|"
                       r"\bcomposting\s+(?:its|their)\b", re.I)
PLANS = re.compile(r"\b(?:C?NMP|nutrient\s+management\s+plan)\b", re.I)
STRUCTURES = re.compile(r"\b(?:PWSS\w*|boards?|culverts?|HUA|pads?|ruts?|rutted|depressions?|ponding|filter\s+strip|"
                        r"haul\s+roads?|downspouts?|holes|deflector|clogg\w*|depth\s+measuring|repair\w*|"
                        r"maintain\w*|maintenance|swales?|ditch(?:es)?|drainage)\b", re.I)
PERMITS = re.compile(r"\bpermit\s+coverage\b|\bwithout\s+(?:a\s+)?permit\b", re.I)
OTHER = re.compile(r"\bfeed\b|\btrash\b|\b(?:steers|cattle|cows|heifers|animals)\s+(?:were|was)\s+(?:being\s+)?"
                   r"confined\b", re.I)


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _moved(part: str) -> bool:
    """A clause that moves a waste: a movement (MOVE) with a place after it (DEST), a spill (SPILL) into or toward a
    place (DEST_INTO), or reached or entered (REACH) with the place right after it; none with a denial, a purpose or
    a prevention before it in the clause (NOT_MOVED), a likelihood, a possibility or a condition before it (HEDGED),
    between it and its place, or after a waste the clause names past it (_hedged_after), or a denial after it ("...
    was not observed", DENIED_AFTER)."""
    for rx, dest, right_after in ((MOVE, DEST, False), (SPILL, DEST_INTO, False), (REACH, DEST_NEXT, True)):
        for m in rx.finditer(part):
            before = part[:m.start()]
            if NOT_MOVED.search(FAILED_TO_STOP.sub(" ", before)) or HEDGED.search(before) or \
                    DENIED_AFTER.search(part[m.end():]):
                continue
            rest = part[m.end():]
            place = dest.match(rest) if right_after else dest.search(part[m.start():])
            if place and not _hedged_after(rest, "" if right_after else part[m.end():m.start() + place.start()]):
                return True
    return False


def _hedged_after(rest: str, between: str) -> bool:
    """A movement told as a likelihood after its word: a hedge (HEDGED) between the movement and its place ("This
    spilling out manure has the potential to mix with stormwater ... and end up discharging into Glade creek"), or
    after a waste the clause names past the movement ("... stormwater, which is flows to a drainage ditch, placing the
    manure in a position likely to discharge"). A hedge after the place on its own is a further step and leaves the
    movement standing ("wastewater runs into Basin Run where it is likely to discharge")."""
    if HEDGED.search(between):
        return True
    hedge, waste = HEDGED.search(rest), WASTE.search(rest)
    return bool(hedge and waste and waste.start() < hedge.start())


def release_words(text: str | None) -> list[str]:
    """The sentences of a violation text that record a livestock waste moving beyond where it is kept (waste_released),
    each as written: a sentence that names a livestock waste (WASTE) with a clause of it (the shared clause cutter,
    ia_dnr_focomp_spills.parts) that moves it (_moved)."""
    out = []
    for c in S.clauses(_norm(text)):
        asked = QUESTION.match(c)
        rest = c[asked.end():] if asked else c        # a question states nothing (QUESTION)
        if WASTE.search(rest) and any(_moved(p) for p in (S.parts(rest) or [rest])):
            out.append(c)
    return out


def row_class(text: str | None) -> str:
    """The class of a violation text (CLASSES; module docstring)."""
    t = _norm(text)
    if release_words(t):
        return "waste_released"
    if STORMWATER_TO.search(t):
        return "stormwater_to_water"
    if FEES.search(t):
        return "fees"
    if RECORDS.search(t):
        return "records_and_reports"
    if WASTE.search(t):
        return "waste_at_structure"
    if MORTALITY.search(t):
        return "mortality"
    if OTHER.search(t):
        return "other"
    if PERMITS.search(t):
        return "permits"
    if STRUCTURES.search(t):
        return "structures_and_maintenance"
    if PLANS.search(t):
        return "plans"
    return "structures_and_maintenance"


def material_words(texts: list[str]) -> list[str]:
    """The waste words of the selected texts as written, each once (compared without case): the livestock waste named
    in a release sentence, or the waste the stormwater of a stormwater_to_water text carries."""
    out, seen = [], set()
    for t in texts:
        found = [m.group(0) for c in release_words(t) for m in WASTE.finditer(c)]
        if not found:
            found = [w.group(0) for m in STORMWATER_TO.finditer(_norm(t)) for w in re.finditer(_IN_WATER, m.group(0),
                                                                                                re.I)]
        for w in found:
            w = _norm(w)
            if w.lower() not in seen:
                seen.add(w.lower())
                out.append(w)
    # a word that a longer phrase of the list holds whole adds nothing ("Leachate" beside "Silage Leachate")
    return [w for w in out if not any(o != w and re.search(rf"\b{re.escape(w)}\b", o, re.I) for o in out)]


# ---------------------------------------------------------------- days and keys

def day_of(value) -> str | None:
    """The calendar day (YYYY-MM-DD) of a Socrata calendar date ("2024-02-15T13:33:59.554"), or None."""
    m = DAY.fullmatch(str(value or "").strip())
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
    except ValueError:
        return None


def inspection_key(row: dict) -> str | None:
    """<ai_id>_<YYYYMMDD> of a row, or None when either part cannot be read."""
    site, day = str(row.get("ai_id") or "").strip(), day_of(row.get("violation_date"))
    if not SITE.fullmatch(site) or not day:
        return None
    return f"{site}_{day.replace('-', '')}"


def row_id(row: dict) -> str:
    """A row's identity within its inspection: its violation date as written and its text."""
    return f"{str(row.get('violation_date') or '').strip()}|{_norm(row.get('violation'))}"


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


def get_json(url: str, params: dict | None, counter: Requests, get=None):
    """One GET by the shared transport, counted, PAUSE_S after the last; a redirect or an error answer fails."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers={**HEADERS, "Accept": "application/json"},
                 timeout=(20, 120), params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise ReadFailed("the data set answered with a redirect")
        r.raise_for_status()
        return _bounded_json(r)
    finally:
        r.close()


def rows_updated(desc) -> str | None:
    """The data set's rowsUpdatedAt (epoch seconds) as a UTC time, or None."""
    s = desc.get("rowsUpdatedAt") if isinstance(desc, dict) else None
    if not isinstance(s, int) or isinstance(s, bool) or not 0 < s < 4_200_000_000:
        return None
    return datetime.fromtimestamp(s, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_description(desc) -> str:
    """rowsUpdatedAt of a description that lists every NEEDED column; ReadFailed otherwise."""
    if not isinstance(desc, dict):
        raise ReadFailed("the data set's description is not an object")
    cols = {c.get("fieldName") for c in desc.get("columns") or [] if isinstance(c, dict)}
    missing = [c for c in NEEDED if c not in cols]
    if missing:
        raise ReadFailed(f"the data set's description lacks the columns {', '.join(missing)}: a changed data set")
    updated = rows_updated(desc)
    if not updated:
        raise ReadFailed("the data set's description gives no rowsUpdatedAt")
    return updated


def count_of(answer) -> int:
    """The SoQL count(*) answer ([{"count": "219"}]) as a whole number from 1 to LIMIT."""
    n = answer[0].get("count") if isinstance(answer, list) and len(answer) == 1 and isinstance(answer[0], dict) \
        else None
    if not (isinstance(n, str) and n.isdigit()):
        raise ReadFailed("the data set's count is not a whole number")
    if not 0 < int(n) <= LIMIT:
        raise ReadFailed(f"the data set's count is {n}, outside 1 to {LIMIT}")
    return int(n)


def check_rows(rows, count: int) -> list[dict]:
    """The rows of an answer; ReadFailed when the answer is not a list of objects, a row lacks a needed field or holds
    a site number or a violation date that cannot be read, or the rows differ in number from the count."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ReadFailed("the data set's rows are not a list of objects")
    if len(rows) != count:
        raise ReadFailed(f"{len(rows)} rows read where the data set states {count}")
    for r in rows:
        if any(not isinstance(r.get(k), str) or not r[k].strip() for k in ROW_NEEDED):
            raise ReadFailed("a row lacks its site number, its violation date or its text: a changed data set")
        if inspection_key(r) is None:
            raise ReadFailed("a row's site number or violation date cannot be read")
    return rows


def read_dataset(counter: Requests, get=None) -> dict:
    """{rows_updated, count, rows}: the count and the rows (two requests)."""
    count = count_of(get_json(ROWS_URL, {"$select": "count(*)"}, counter, get))
    rows = check_rows(get_json(ROWS_URL, {"$limit": LIMIT, "$order": ":id"}, counter, get), count)
    return {"count": count, "rows": rows}


# ---------------------------------------------------------------- the saved state

def check_short(state: dict, rows: list[dict]) -> None:
    """ReadFailed when the read holds fewer than SHORT_SHARE of the last good read's rows or of the saved rows still
    listed."""
    prev = (state.get("dataset") or {}).get("count")
    if prev and len(rows) < SHORT_SHARE * prev:
        raise ReadFailed(f"the data set holds {len(rows)} rows where the last read held {prev}: a short read, the "
                         "saved records stay")
    listed = sum(1 for i in (state.get("inspections") or {}).values() for x in i.get("rows") or []
                 if not x.get("gone_at"))
    if listed and len(rows) < SHORT_SHARE * listed:
        raise ReadFailed(f"the data set holds {len(rows)} rows where {listed} are saved: a short read, the saved "
                         "records stay")


def fold(state: dict, read: dict, at: str) -> dict:
    """Merge a good read into state (check_short first). Returns the read's stats."""
    rows = read["rows"]
    check_short(state, rows)
    saved = state.setdefault("inspections", {})
    by_key: dict[str, list[dict]] = {}
    served: dict[str, int] = {}
    for r in rows:
        k = inspection_key(r)
        served[k] = served.get(k, 0) + 1
        group = by_key.setdefault(k, [])
        if not any(row_id(x) == row_id(r) for x in group):
            group.append(r)            # the same row served twice is kept once (repeated_rows)
    for k, group in by_key.items():
        ins = saved.setdefault(k, {"first_seen_at": at})
        old = {row_id(x["row"]): x for x in ins.get("rows") or []}
        new_ids = {row_id(r) for r in group}
        kept = [{"row": r, "first_seen_at": (old.get(row_id(r)) or {}).get("first_seen_at") or at} for r in group]
        for rid, x in old.items():
            if rid not in new_ids:
                kept.append({**x, "gone_at": x.get("gone_at") or at})
        # the operation's name, address and county: a read that gives none keeps the saved value
        held = dict(ins.get("held_cells") or {})
        place = dict(ins.get("place") or {})
        for f in PLACE_FIELDS:
            v = next((_norm(r.get(f)) for r in group if _norm(r.get(f))), None)
            if v:
                place[f] = v
                held.pop(f, None)
            elif place.get(f):
                held.setdefault(f, (ins.get("last_seen_at") or at)[:10])
        ins.update(rows=kept, place=place, last_seen_at=at, repeated_rows=served[k] - len(group))
        if held:
            ins["held_cells"] = held
        else:
            ins.pop("held_cells", None)
        ins.pop("gone_at", None)
    for k, ins in saved.items():
        if k not in by_key and not ins.get("gone_at"):
            ins["gone_at"] = at
    years: dict[str, int] = {}
    for r in rows:
        y = (day_of(r.get("violation_date")) or "")[:4]
        years[y] = years.get(y, 0) + 1
    return {"rows": len(rows), "inspections": len(by_key), "repeated_rows": len(rows) - sum(map(len, by_key.values())),
            "rows_by_year": dict(sorted(years.items()))}


# ---------------------------------------------------------------- the permit list (points)

def permit_points(path: Path, saved_count: int | None = None) -> tuple[dict | None, str | None]:
    """({site number: {lat, lon}} from the md-mde-afo source's last good read, its read time) or (None, None) when the
    file is missing, cannot be read or is not that source's whole read: its source id, a list of operations as long as
    its own count and not empty, each with a site number, and no shorter than SHORT_SHARE of the list last joined
    (saved_count). A point is kept only when it is two finite numbers inside Maryland (MD_BOX), not (0, 0), and the list
    marks it neither outside its state's box nor as no coordinate."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    if not isinstance(doc, dict) or doc.get("source_id") != PERMIT_SOURCE or not isinstance(doc.get("operations"), list):
        return None, None
    ops, count = doc["operations"], doc.get("count")
    if not ops or not isinstance(count, int) or isinstance(count, bool) or count != len(ops):
        return None, None
    if saved_count and len(ops) < SHORT_SHARE * saved_count:
        return None, None
    out = {}
    for op in doc["operations"]:
        if not isinstance(op, dict) or not isinstance(op.get("source_key"), str):
            return None, None
        lat, lon = op.get("lat"), op.get("lon")
        if op.get("point_outside_box") or op.get("point_not_a_coordinate"):
            continue
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (lat, lon)):
            continue
        if (lat, lon) == (0, 0) or not (MD_BOX[0] <= lat <= MD_BOX[1] and MD_BOX[2] <= lon <= MD_BOX[3]):
            continue
        out[op["source_key"]] = {"lat": lat, "lon": lon}
    return out, doc.get("read_at") if isinstance(doc.get("read_at"), str) else None


def permit_count(path: Path) -> int:
    """The number of operations in the permit list's file (read whole by permit_points just before)."""
    return len(json.loads(Path(path).read_text(encoding="utf-8"))["operations"])


def join_points(state: dict, path: Path, at: str) -> dict:
    """Refresh the saved points of the saved inspections' sites from the permit list when its file can be used; else
    the saved points stand. Returns a note for meta."""
    pts, read_at = permit_points(path, state.get("points_list_count"))
    if pts is None:
        return {"used": False, "note": "the permit list's file could not be used whole; the points saved earlier stand"}
    sites = {k.split("_", 1)[0] for k in state.get("inspections") or {}}
    saved = state.get("points") or {}
    # a point the list gives replaces the saved one; a site it gives none for keeps the point of an earlier list
    state["points"] = {s: ({**pts[s], "list_read_at": read_at} if s in pts else saved[s])
                       for s in sorted(sites) if s in pts or s in saved}
    state["points_joined_at"] = at
    state["points_list_count"] = permit_count(path)
    return {"used": True, "list_read_at": read_at, "sites_with_point": len(state["points"]), "sites": len(sites)}


# ---------------------------------------------------------------- the records

def county_name(v: str | None) -> str | None:
    v = _norm(v)
    if not v:
        return None
    return v if re.search(r"\b(?:county|city)$", v, re.I) else f"{v} County"


def water_answer(texts: list[str]) -> dict:
    """{answer, words, hedged_words, waterbody_text, drain_words} of the shared clause rules over the selected texts."""
    texts = [_norm(t) for t in texts]
    w = S.water_reached([], texts)
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), sentences) if w["answer"] != "no" else None
    return {**w, "drain_words": drain}


def named_waters(texts: list[str]) -> str | None:
    """The named waters the texts write, by the shared naming rule (NAMED_CASE), each once, '; '-joined."""
    out = []
    for t in texts:
        for m in S.NAMED_CASE.finditer(_norm(t)):
            n = S._named(m.group(0))
            if n and n.lower() not in {x.lower() for x in out}:
                out.append(n)
    return "; ".join(out) or None


def make_record(key: str, ins: dict, points: dict, at: str) -> dict | None:
    """The farm_release record of a saved inspection, or None when no row of it is in a selected class."""
    rows = ins.get("rows") or []
    classes = [row_class(x["row"].get("violation")) for x in rows]
    picked = [x for x, c in zip(rows, classes) if c in SELECTED]
    if not picked:
        return None
    texts = list(dict.fromkeys(_norm(x["row"].get("violation")) for x in picked))
    others = list(dict.fromkeys(_norm(x["row"].get("violation")) for x, c in zip(rows, classes) if c not in SELECTED))
    site, ymd = key.split("_", 1)
    day = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"
    reported = datetime(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]), tzinfo=TZ).isoformat()
    place = ins.get("place") or {}
    facility = place.get("ai_name")
    w = water_answer(texts + others)            # every text of the inspection, the selected ones first
    water = None if w["answer"] == "no" else (w.get("waterbody_text") or named_waters(texts))
    materials = material_words(texts)
    material = "; ".join(materials) or None
    animal, basis = S.animal_of(material, None, facility, texts)
    if basis:
        basis = (basis.replace("the incident statement", "the violation text", 1)
                 .replace("a staff note", "the violation text", 1)
                 .replace("the site's name", "the operation's name", 1))
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": w["answer"]}
    if material:
        farm["material_as_written"] = material
    if basis:
        farm["animal_basis"] = basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if facility:
        farm["facility_as_written"] = facility
    pt = (points or {}).get(site)
    raw = {"ai_id": site, "inspection_date": day, "state": "MD", "county": county_name(place.get("county")),
           "county_as_written": place.get("county"), "operation_as_written": facility,
           "address": place.get("addressinfo"), "city_state_zip": place.get("city_state_zip"),
           "violations": texts, "other_violations": others,
           "classes": {c: classes.count(c) for c in CLASSES if c in classes},
           "rows": [x["row"] for x in rows if not x.get("gone_at")],
           "record_note": RECORD_NOTE, "gap_note": GAP_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "date_basis": "violation_date, the date of the inspection that recorded the violation",
           "reported_precision": "day", "first_seen_at": ins.get("first_seen_at"),
           "last_seen_in_source": (ins.get("last_seen_at") or "")[:10] or None,
           "_read_at": ins.get("last_seen_at") or at}
    gone = [{**x["row"], "_no_longer_listed_since": x["gone_at"][:10]} for x in rows if x.get("gone_at")]
    if gone:
        raw["rows_no_longer_listed"] = gone
    if ins.get("repeated_rows"):
        raw["repeated_rows"] = ins["repeated_rows"]
    if ins.get("held_cells"):
        raw["cells_from_an_earlier_read"] = ins["held_cells"]
    if ins.get("gone_at"):
        raw["no_longer_listed_since"] = ins["gone_at"][:10]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'MDE\'s violation text says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if water and not w.get("waterbody_text"):
        raw["water_name_basis"] = "the named waters the violation text writes"
    if pt:
        # the permit list's point for the operation, kept in the data only: the record carries no point
        raw["permit_list_point"] = {"site_number": site, "lat": pt["lat"], "lon": pt["lon"], "list": PERMIT_LIST,
                                    "list_read_at": pt.get("list_read_at")}
        raw["permit_list_point_note"] = PERMIT_POINT_NOTE
    return event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                 time_precision="day",
                 reported_at=reported, published_at=None, source_updated_at=None,
                 fetched_at=ins.get("last_seen_at") or at, material=material, volume_gal=None, volume_text=None,
                 estimate_flag="unknown", authority=AUTHORITY,
                 source_url=f"{ROWS_URL}?{urlencode({'ai_id': site})}", raw=raw, parse_error=None, farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved inspection with a selected row, newest inspection first."""
    out, by_class, inspections = [], {c: 0 for c in CLASSES}, {"selected": 0, "left_out": 0}
    for key in sorted(state.get("inspections") or {}):
        ins = state["inspections"][key]
        for x in ins.get("rows") or []:
            by_class[row_class(x["row"].get("violation"))] += 1
        r = make_record(key, ins, state.get("points") or {}, at)
        if r is None:
            inspections["left_out"] += 1
            continue
        inspections["selected"] += 1
        out.append(r)
    out.sort(key=lambda r: (r["reported_at"], r["event_id"]), reverse=True)
    by_year: dict[str, int] = {}
    for r in out:
        by_year[r["reported_at"][:4]] = by_year.get(r["reported_at"][:4], 0) + 1
    return out, {"by_class": by_class, "inspections": inspections, "by_year": dict(sorted(by_year.items())),
                 "water_reached": {a: sum(1 for r in out if r["farm"]["water_reached"] == a)
                                   for a in ("yes", "no", "not stated")},
                 "with_permit_list_point": sum(1 for r in out if r["raw"].get("permit_list_point"))}


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    ops_path = Path(_arg(argv, "--operations") or OPERATIONS_PATH)
    rows_file, meta_file = _arg(argv, "--rows"), _arg(argv, "--meta")
    try:
        state = read_json(state_path, {}) or {}
    except ValueError:
        state = {}
    ds = state.setdefault("dataset", {})
    counter, errors, note, stats = Requests(MAX_REQUESTS), [], "not due", None
    try:
        if rows_file:
            rows = json.loads(Path(rows_file).read_text(encoding="utf-8"))
            updated = check_description(json.loads(Path(meta_file).read_text(encoding="utf-8"))) if meta_file \
                else "saved file"
            read = {"count": len(rows) if isinstance(rows, list) else 0, "rows": rows}
            check_rows(rows, read["count"])
            if not read["count"]:
                raise ReadFailed("the saved answer holds no rows")
            stats = fold(state, read, at)
            ds.update(rows_updated_at=updated, read_at=at, checked_at=at, count=read["count"], stats=stats)
            ds.pop("last_failure", None)
            note = "read (saved file)"
        elif _hours_since(ds.get("checked_at"), at) >= CHECK_H:
            ds["checked_at"] = at           # the attempt: a check that fails is tried again after the interval
            updated = check_description(get_json(META_URL, None, counter, get))
            if updated != ds.get("rows_updated_at") or not state.get("inspections"):
                read = read_dataset(counter, get)
                stats = fold(state, read, at)
                ds.update(rows_updated_at=updated, read_at=at, count=read["count"], stats=stats)
                note = f"read, rows updated {updated}"
            else:
                note = f"unchanged, rows updated {updated}"
            ds.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError) as e:
        note = "failed"
        errors.append(f"data set: {error_text(e)}")
        ds["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = ds.get("last_failure")
    if note == "not due" and lf:
        errors.append(f"data set: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check is due "
                      f"{CHECK_H} hours after it")
    points_note = join_points(state, ops_path, at)
    write_json(state_path, state)
    recs, counts = records(state, at)
    meta = {"registry_ids": [SOURCE_ID], "url": ROWS_URL, "page": PAGE_URL, "requests": counter.made,
            "request_budget": MAX_REQUESTS,
            "data_set": {"note": note, **{k: v for k, v in ds.items() if k != "stats"}},
            "read_counts": ds.get("stats"), "records": len(recs), "agency_records": len(recs),
            "left_out": {"by_class": {c: n for c, n in counts["by_class"].items() if c not in SELECTED},
                         "inspections": counts["inspections"]["left_out"]},
            "selected_rows": {c: counts["by_class"][c] for c in SELECTED},
            "by_year": counts["by_year"], "water_reached": counts["water_reached"],
            "with_permit_list_point": counts["with_permit_list_point"], "permit_list": points_note,
            "not_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "gap_note": GAP_NOTE, "time_reading": TIME_NOTE, "errors": errors[:5],
            "cadence": f"the data set's description once in {CHECK_H} hours (1 request); the count and the rows when "
                       "its rows-updated time changes (2 requests)"}
    if not state.get("inspections"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: data set {note}; {len(recs)} records; {counter.made} requests")
    return 0 if state.get("inspections") else 1


if __name__ == "__main__":
    sys.exit(main())
