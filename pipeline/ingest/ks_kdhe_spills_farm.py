"""KDHE's reported spill locations (Kansas) whose material or KDHE's own text names livestock waste, as reported farm
waste releases -> data/build/events/ks-kdhe-spills-farm.json.

Source (registry ks-kdhe-spills-farm; public, no sign-in, no token)
  The Kansas Department of Health and Environment's layer of reported spills,
  https://maps.kdhe.ks.gov/kdhe_doe/rest/services/BER/Spills_viewer_public/MapServer/0 ("Reported Spill Locations":
  "Locations of reported surface spills to Kansas Department of Health and Environment (KDHE). Location can be
  approximate. KDHE data is updated nightly."; 32,484 rows from 1974 on 2026-12-23). One row per spill KDHE recorded,
  under three numbering systems: "KDHE-NNNNN" (to 2016), "NNNNN" (2016 to 2023) and "YY-NNNNN" (from 2024; one id is
  padded with trailing spaces, read stripped). The layer has no field descriptions; the service states its date
  fields' clock (dateFieldsTimeReference: America/Chicago, daylight saving respected). KDHE's sewage-related spills
  are not read by any other reader of this site (the register watches the layer for availability only), and KDHE's
  stream advisories after feeding-operation releases are not rows of it.

Requests (each counted in meta.requests; PAUSE_S between two; one at a time)
  The layer is read once in READ_EVERY_H (20) hours, counted from each attempt (KDHE updates it nightly), and on the
  first run. A read is the server-side candidate filter in two parts (PARTS: the host refuses a query string much
  over 6 KB, and the whole filter is about 7 KB): for each part the service's own count (returnCountOnly), then its
  rows (outFields=*, outSR=4326, orderByFields=objectid) in pages of PAGE rows (the service's maxRecordCount is
  5,000) until the rows answered equal the count. So a daily read makes 4 requests (349 candidate rows, 513 KB, on
  2026-12-23) and the other hourly runs none. Each GET goes through the shared transport with a browser user agent,
  each answer held to MAX_BYTES while it is received, no redirect followed. A run stops asking after RUN_WALL_S (25
  minutes); a part not read whole by then is a failed read, and the next run reads it again.
  The filter (WORDS, FIELDS): UPPER(<field>) LIKE '%<word>%' for each word in each of the six free-text fields
  (MATERIAL_COMBO, DISCHARGER, FACILITY_NAME, OTHER_SOURCE, OTHER_CAUSE and KDHE's narrative SPILLER_ACTION_TAKEN), and
  the coded material type (MATERIAL_TYPE) for ANIMAL and MANURE. The words: MANURE, ANIMAL, FEED, DAIRY, CATTLE, HOG,
  PORK, LAGOON, LIVESTOCK, CAFO, CONFINED, POULTRY, SWINE, SOW, PIG, TURKEY, CHICKEN, HORSE, LITTER, EFFLUENT, FECES,
  FECAL. The coded source and cause (SOURCE, SPILL_CAUSE) hold none of them (their distinct values, 2026-12-23).

Failed reads (the saved spills stay; meta.errors, state layer.last_failure; the feed's health is false until a read
succeeds)
  A read fails, and nothing of it is folded, when a request fails, answers an error or a redirect, passes MAX_BYTES or
  is not JSON; when a count is not a number; when a part's rows are fewer or more than its count, or a page answers no
  row before the count is reached; when an answer lacks a field the reader needs (NEEDED: a re-laid-out layer), or a
  row lacks one, has a date field that is not a whole number or empty, a point that is not a number or empty, a text
  field that is not text or empty (TEXTS), has no SPILL_ID, or repeats another row's object id within a part (a date
  outside 1900 to 2100 is a mistyped year: it reads as no date and stays in raw.row); when the read holds no row; or
  when it holds fewer than SHORT_SHARE (nine tenths) of the candidate rows the last good read held or of the saved
  candidates still listed. A spill a good read no longer holds keeps its record: raw.no_longer_listed_since and
  raw.last_seen_in_source (days).

Selection (fixed rules on the row's own words; never a model; classify)
  MATERIAL_COMBO holds one line per material, joined by ";": "150000 Gallons Unknown UnitsCommercial Sow Lagoon Waste"
  (from 2016: amount, unit, the form's "Unknown Units", the material) or "3000000 gallons of FEEDLOT WASTEWATER" (to
  2016); MATERIAL_TYPE holds each line's class in the same order. Each line is classified, in this order:
  1. PROCESSING in the material (blood, paunch, guts, offal, bone meal, feathers, process water, slaughter, rendering,
     packing): left out, "rendering or slaughter by-products, blood or processing water" ("animal waste from slaughter
     house", "cattle process water", "Beef blood").
  2. LIVESTOCK_MATERIAL in the material: kept (manure named as equipment, EQUIPMENT: "Diesel from a manure truck",
     a program's name, "the CAFO program", and a pet's waste, "dog manure", are set aside first, and a word the words
     right before deny, DENIED, does not count). Manure ("Manure", "paunch manure" aside by rule 1), "animal waste",
     "livestock waste", CAFO or confined feeding wastewater, feedlot or feed yard waste or wastewater, or a livestock
     animal's waste, lagoon waste, effluent, runoff, slurry or litter ("hog waste", "swine waste liquid", "Commercial
     Sow Lagoon Waste", "feedlot lagoon waste", "CAFO Wastewater", "Livestock Waste (solid)").
  3. Otherwise a material of another kind, left out by its reason: CARCASS ("Dead Pigs", "50 cows", "Hogs in a traffic
     accident", "cow/pig parts": "carcasses or live animals"); FAT ("tallow", "animal fats/grease", "Choice White
     Grease", cooking oil: "animal or vegetable oil, fat or grease"); MILK ("milk", "cream", "Dairy Products": "milk or
     dairy products"); FUEL and a fuel, oil or chemical class (diesel, crude oil, fertilizer, herbicide, ammonia,
     natural gas: "fuel, oil or a chemical"); FEED ("Liquid cattle feed", "Molasses", "Corn Steep Liquor": "feed,
     grain or food").
  4. A line whose material names only waste, wastewater or sewage, or none ("Contaminated waste water", "Animal
     by-product waste", "Sewage, sanitary/animal", a blank material; GENERIC): kept when the row names a livestock
     operation (OPERATION: a feeder, feedlot or feed yard, a CAFO or confined feeding operation, a dairy, hog, swine,
     sow, pork, poultry, chicken, turkey, cattle or livestock operation, or a livestock market: an auction market, a
     sale barn, a livestock market or a stockyard, where animals are held in pens) as its discharger, facility or
     source and the
     discharger is no processor or carrier (PROCESSOR: "Dairy Farmers of America", foods, packing, trucking ...), with
     a denied word passed over ("No cattle waste spilled" names no operation), or when KDHE's own words name livestock
     waste itself (TEXT_WASTE: manure, animal or livestock waste, a CAFO's or feedlot's wastewater, an animal's waste;
     an operation named alone, "The feedlot reported diesel", names none); otherwise left out, "waste,
     wastewater or sewage with no livestock operation named" (city sewage, septic tanks, an RV park). So the classes
     "Sewage, sanitary/animal" and "Animal by-product waste" count only with a livestock operation or a livestock
     waste named ("Pratt Feeders", "Cactus Feeders", "Henry Pork", "Lariat Feeders", "Nelson Poultry Farms", "St.
     Francis Auction Market"); "Prairie Valley Farms" (a pipeline's "Animal by-product waste", a lift station's
     "Sewage, sanitary/animal") and "Laudermann Farms LLC" (a vehicle's "Sewage, sanitary/animal" beside an oil and
     water mix) name no such operation and no livestock waste, and are left out; a farmers' market or an auction of
     equipment names none either.
  5. Any other material ("Unknown liquid"): kept when KDHE's own words (SPILLER_ACTION_TAKEN, CLEANUP_METHOD,
     OTHER_SOURCE, OTHER_CAUSE) name livestock waste itself (TEXT_WASTE, as in rule 4: "Manure spilled into the creek"),
     else left out, "another material that is not livestock waste" ("Hydrostatic Test Water"). Rule 4's KDHE words are
     read the same way: with manure named as equipment set aside and a denied word passed over.
  A spill is kept when any line is kept; its other lines stay on the record as written. A spill whose every date
  (KDHE's Spill Date/Time and Reported Date/Time) is before BACKFILL_FROM (2000-01-01) is left out, counted as
  "reported before 2000"; one reported from 2000 on is read whatever its spill date says. Every left-out spill is
  counted in meta.left_out by its first line's reason.

Records (one per SPILL_ID; event id ks-kdhe-spills-farm:<SPILL_ID>; event_type farm_release, status "unknown", no end)
  - record_kind agency_record: KDHE's record of a spill reported to it (the layer names no reporter).
  - Times. KDHE's own report of a spill (its "KDHE Incident Notification Report", read for spill 51192 on 2026-12-23)
    labels the layer's INCIDENT_DATE "Spill Date/Time" (07/26/23 5:01:00 AM; INCIDENT_DATE_TXT in its template) and
    the layer's SPILL_DATE "Reported Date/Time" (07/29/2023; NOTIFICATION_DATE_TXT). The values agree: SPILL_DATE is
    later than INCIDENT_DATE on 317 of the 349 candidates, equal on 26 and earlier on 6, and INCIDENT_DATE lies on a
    quarter hour on 256 of them (a time as told), SPILL_DATE on 123 (a clock stamp). So started_at is INCIDENT_DATE
    (raw.started_basis "spill") and reported_at is SPILL_DATE. The epochs are UTC instants of KDHE's Central clock
    (the service's dateFieldsTimeReference), read as America/Chicago for every county; a value at local midnight is a
    date (precision day); the record's times are to the minute (the site's precisions are the minute and the day), and
    a time with seconds keeps them in raw.times_to_the_second. CLOSED_DATE and SPILL_STATUS (Closed, Referred,
    Transferred, Open) are the case's state, in raw only, never an end.
  - Water reached (farm.water_reached), by fixed rules: "yes" when MEDIUM_AFFECTED's coded media (the part before
    "(Other: ...)" or "Other:") list Water or Surface water, or its Other text or OTHER_MEDIUM begins with "water" or
    "surface water", the field quoted (water_reached_words 'MEDIUM_AFFECTED: " Soil, Water"'); ground water is not
    surface water. The medium decides first: KDHE's words beside it that hedge or deny stay in raw._water_words, and
    the words that say the waste entered a drain are kept as with any other answer.
    With no water medium, the shared clause rules (ia_dnr_focomp_spills.water_reached) over KDHE's own text
    (SPILLER_ACTION_TAKEN, CLEANUP_METHOD) decide: yes, no or not stated; a medium of soil alone is "not stated", never
    "no". The shared drain rule (drain_entered) quotes KDHE's words that say the waste entered a drain.
  - The water's name: WATER_WAY_NAME as written; "NA", "N/A", "None", "Unknown" and blanks are no name (never "no
    water"); else the named waters the clause rules find said reached in KDHE's text. WATER_WAY_TYPE stays in raw.
  - Quantity from each kept line's amount and unit as written ("150000 Gallons"); an amount equal to 1111111, 111111,
    11111 or 0.1111111 ("1111111.00" too) is KDHE's placeholder for an unknown amount, and 0 or a missing amount is
    none: no quantity (raw.quantity_note). volume_gal and volume_text when every kept line with an amount is in
    gallons.
  - material: MATERIAL_COMBO's lines as written, joined by "; "; farm.material_as_written the kept lines' materials
    (the line's class when its material is blank, raw.material_basis says so). animal by the shared rule
    (ia_dnr_focomp_spills.animal_of): the kept materials, KDHE's narrative, then the discharger, then the facility.
    farm.facility_as_written the DISCHARGER as written; farm.cause_as_written SPILL_CAUSE with OTHER_CAUSE.
  - Point: LATITUDE and LONGITUDE as given (WGS84, outSR 4326); 0, 0, a point outside Kansas (its counties' Census
    outlines, data/reference/ks-counties.json, by zones.ks_point_county; no point at all when the outlines cannot be
    read) and a point more than POINT_SLACK_KM (10 km) outside the county the row names are none
    (raw._coords_rejected with the reason): spill 43219 of Morton County, in the state's southwest corner, carries a
    point in Topeka, Shawnee County, while 41562's point lies in Finney County, 0.8 km across the line from the Kearny
    County the row names ("near Kearny/Finney County Line"), and stands. KDHE says a location "can be approximate"
    (raw.point_basis).
  - source_url: the layer's own query for the spill's SPILL_ID in the service's HTML form (record_url). DETAIL_REPORT,
    an address of Esri UK's Report Builder for ArcGIS (a script page), showed KDHE's report for spill 51192 once and
    the empty report template on five other loads (2026-12-23, ids of all three numbering systems): it is kept in
    raw.row only, since it does not reliably open the record.
  - raw.row is the row as served (every field), raw.lines the material lines as parsed; county ("Butler County"),
    city, address and KDHE district in raw; raw.state KS.

Run from pipeline/: python -m ingest.ks_kdhe_spills_farm [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--file ANSWER ...]
  --file reads saved rows answers (the service's JSON) instead of the network (tests, replays); their own length
  stands for the count.
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

import zones
from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "ks-kdhe-spills-farm"
LAYER = "https://maps.kdhe.ks.gov/kdhe_doe/rest/services/BER/Spills_viewer_public/MapServer/0"
STATE_PATH = BUILD_DIR / "ks-kdhe-spills-farm-state.json"
AUTHORITY = "Kansas Department of Health and Environment, reported spills"
TZ_NAME = "America/Chicago"
READ_EVERY_H = 20           # the layer is read once in this many hours (KDHE updates it nightly)
RUN_WALL_S = 25 * 60        # a run asks nothing after this long; a part not read whole is read at the next run
PAGE = 5000                 # rows a page (the service's maxRecordCount)
MAX_BYTES = 32_000_000      # an answer held to this while it is received (513 KB for 349 rows on 2026-12-23)
SHORT_SHARE = 0.9           # a read under this share of the last good read's candidates, or of the saved, is short
PAUSE_S = 1.0               # between two requests to the host
BACKFILL_FROM = "2000-01-01"
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json, text/plain, */*"}
FIELDS = ("MATERIAL_COMBO", "DISCHARGER", "FACILITY_NAME", "OTHER_SOURCE", "OTHER_CAUSE", "SPILLER_ACTION_TAKEN")
WORDS = ("MANURE", "ANIMAL", "FEED", "DAIRY", "CATTLE", "HOG", "PORK", "LAGOON", "LIVESTOCK", "CAFO", "CONFINED",
         "POULTRY", "SWINE", "SOW", "PIG", "TURKEY", "CHICKEN", "HORSE", "LITTER", "EFFLUENT", "FECES", "FECAL")


def _like(words, fields) -> str:
    return " OR ".join(f"UPPER({f}) LIKE '%{w}%'" for f in fields for w in words)


# the filter in two parts, each well under the host's limit on a query string
PARTS = (_like(WORDS[:11], FIELDS) + " OR " + _like(("ANIMAL", "MANURE"), ("MATERIAL_TYPE",)),
         _like(WORDS[11:], FIELDS))
NEEDED = ("objectid", "SPILL_ID", "DISCHARGER", "SPILL_DATE", "LEAD_AGENCY", "MEDIUM_AFFECTED", "SPILL_STATUS",
          "MATERIAL_COMBO", "ADDRESS", "CITY", "COUNTY", "LATITUDE", "LONGITUDE", "INCIDENT_ID", "CLOSED_DATE",
          "INCIDENT_DATE", "OTHER_MEDIUM", "SPILL_CAUSE", "OTHER_CAUSE", "WATER_WAY_TYPE", "WATER_WAY_NAME", "SOURCE",
          "OTHER_SOURCE", "KDHE_DISTRICT", "FACILITY_NAME", "MATERIAL_TYPE", "SPILLER_ACTION_TAKEN", "CLEANUP_METHOD",
          "DETAIL_REPORT")
DATES = ("SPILL_DATE", "INCIDENT_DATE", "CLOSED_DATE")
FIGURES = ("LATITUDE", "LONGITUDE")
# every other field the reader needs is text (the layer's field list): a value of another type is a changed layer
TEXTS = tuple(n for n in NEEDED if n not in DATES + FIGURES + ("objectid",))
EPOCH_MIN, EPOCH_MAX = -2_208_988_800_000, 4_102_444_800_000     # 1900-01-01 and 2100-01-01
BOX = (-102.06, 36.99, -94.58, 40.01)                            # Kansas (west, south, east, north)
POINT_SLACK_KM = 10         # a point this far outside the county its row names is refused (an office or default point)
TIME_NOTE = ("The layer's dates are instants of KDHE's Central clock (the service's time reference is America/Chicago "
             "with daylight saving). KDHE's own report calls INCIDENT_DATE the spill date and time and SPILL_DATE the "
             "reported date and time. Seconds are not kept, and a time of exactly midnight is read as a date with no "
             "time.")
POINT_BASIS = "the layer's LATITUDE and LONGITUDE as given (WGS84); KDHE says a location can be approximate"
LIMITS = ("A spill reported to KDHE whose material or KDHE's text names livestock waste. The layer gives the spill's "
          "and the report's times, the material and amount as entered, the media affected, the discharger, a cause, "
          "the place and often a point; it gives no end of the release, and the name of a water only on some older "
          "rows.")

# ---------------------------------------------------------------- the words (fixed rules; module docstring)
PROCESSING = re.compile(r"\bslaughter|\brender\w*|\bpacking\b|\bpackers?\b|\bpaunch\b|\bblood\w*|\bguts?\b|\boffal\b|"
                        r"\bbone\s*meal|\bfeathers?\b|\bhides?\b|\bprocess(?:ing)?\s+water\b", re.I)
_ANIMAL = (r"hogs?|swine|pigs?|sows?|pork|cattle|cows?|beef|steers?|heifers?|calf|calves|dair(?:y|ies)|poultry|"
           r"chickens?|turkeys?|broilers?|layers?|horses?|equine|goats?|sheep|livestock")
_WASTE = r"(?:wastes?|waste\s*water|lagoons?|effluent|run-?off|slurry|litter|manure)"
LIVESTOCK_MATERIAL = re.compile(
    rf"\bmanure\b|\banimal\s+waste\b|\blivestock\s+waste\b|\bCAFOs?\b|\bconfined\s+(?:animal\s+)?feeding\b|"
    rf"\bfeed\s*lots?\b|\bfeed\s*yards?\b|\b(?:{_ANIMAL})\b(?:\s+[\w-]+){{0,2}}?\s+{_WASTE}\b", re.I)
CARCASS = re.compile(rf"\bcarcass\w*|\bdead\b|\bdeceased\b|\bparts\b|\b(?:{_ANIMAL})\s+in\s+an?\b|"
                     rf"^\s*\d*\s*(?:{_ANIMAL})\s*$|^\s*(?:{_ANIMAL})\s*/\s*(?:{_ANIMAL})\s+parts\b", re.I)
FAT = re.compile(r"\btall?ow\b|\btalo\b|\bfats?\b|\bgrease\b|\boil\b|\blard\b|\bfatty\s+acid|\bmonoglyceride|"
                 r"\bsoapstock\b|\bgravy\b", re.I)
MILK = re.compile(r"\bmilk\b|\bcream\b|\bdairy\s+products?\b|\bwhey\b|\bcheese\b", re.I)
FUEL = re.compile(r"\bdiesel|\bgasoline|\bfuel|\bcrude\b|\bhydraulic|\bantifreeze|\banti-freeze|\bammonia|"
                  r"\bmotor\b|\blube\b|\blubricat\w*|\btransformer|\binsulating|\bwaste\s+oil\b|\bmineral\s+oil|"
                  r"\bgas\b|\bgas-oil|\bheat\s+transfer|"
                  r"\bfertili[sz]er|\bherbicide|\binsecticide|\bpesticide|\bnitrogen|\bacid\b|\bsulfuric|\bnatural\s+gas|"
                  r"\bNGL\b|\bcondensate|\bproduced\s+water|\bbrine|\bdrilling|\bpropane|\bethanol|\bkerosene|"
                  r"\bglycol|\bsolvent|\bpaint\b|\bDEF\b|\bjet\b|\bavgas", re.I)
FUEL_CLASS = re.compile(r"fuels?|oil|crude|pesticide|fertilizer|chemicals?|ammonia|brine|ethanol|solvents?|acids?|"
                        r"caustics?|compressed gas|asphalt|transformer", re.I)
FEED = re.compile(r"\bfeed\b|\bmolasses\b|\bcorn\b|\bgrain\b|\bwheat\b|\bsilage\b|\bdistillers?\b|\bsteep\b|"
                  r"\bfinisher\b|\bsupplement\b|\bbeet\b|\bstillage\b|\bbiomass\b|\bstarch\b|\bsucrose\b|\bfood\b|"
                  r"\bsyrup\b|\bsugar\b|\bribs?\b|\beggs?\b|\bfrosting\b", re.I)
# a material that names only waste, wastewater or sewage, or the line's class echoed
GENERIC_WORDS = {"waste", "wastes", "wastewater", "water", "contaminated", "sewage", "sanitary", "sanitay", "animal",
                 "by-product", "byproduct", "by", "product", "products", "raw", "liquid", "liquids", "solid", "and",
                 "from", "the", "a", "of", "lagoon", "cake", "sludge", "industrial", "sewer", "/"}
OPERATION = re.compile(r"\bfeeders?\b|\bfeed\s*lots?\b|\bfeed\s*yards?\b|\bCAFOs?\b|\bconfined\s+(?:animal\s+)?feeding\b|"
                       r"\bdair(?:y|ies)\b|\bhogs?\b|\bswine\b|\bsows?\b|\bpork\b|\bpoultry\b|\bchickens?\b|"
                       r"\bturkeys?\b|\bcattle\b|\blivestock\b|"
                       # a livestock market holds animals in pens: an auction market, a sale barn, a stockyard
                       r"\bauction\s+markets?\b|\bsale\s*barns?\b|\bstock\s*yards?\b", re.I)
PROCESSOR = re.compile(r"\bfarmers\s+of\s+america\b|\bfoods?\b|\bpacking\b|\bpackers?\b|\bprocess\w*|\bmeats?\b|"
                       r"\bprotein\b|\brendering\b|\bingredients\b|\bnutrition\b|\bcreamery\b|\bexpress\b|"
                       r"\btrucking\b|\btransport\w*|\bfreight\b|\bhauling\b", re.I)
LIVESTOCK_TEXT = re.compile(r"\bmanure\b|\bCAFOs?\b|\bconfined\s+(?:animal\s+)?feeding\b|\bfeed\s*lots?\b|"
                            r"\bfeed\s*yards?\b|\blivestock\b|\banimal\s+waste\b", re.I)
# manure named as equipment, not as what was released ("Diesel from a manure truck"): set aside before the words above
# and a program's name ("the CAFO program", spill 51468's hydrostatic test water) is neither
# and a pet's waste ("dog manure") is no livestock waste
EQUIPMENT = re.compile(r"\bmanure\s+(?:trucks?|tankers?|spreaders?|haulers?|pumps?|equipment|applicators?|wagons?|"
                       r"trailers?|tanks?\s+trucks?|semis?)\b|\bCAFOs?\s+(?:programs?|sections?|units?|staff|permits?|"
                       r"permitting|inspectors?|inspections?|division|bureau|office)\b|"
                       r"\b(?:dogs?|cats?|feline|canine|pets?)(?:'s|s')?\s+(?:manure|feces|waste|excrement|droppings)\b",
                       re.I)
# KDHE's words that name livestock waste itself (rules 4 and 5): an operation named alone ("The feedlot reported
# diesel") names no waste
TEXT_WASTE = re.compile(
    rf"\bmanure\b|\banimal\s+waste\b|\blivestock\s+waste\b|"
    rf"\b(?:CAFOs?|feed\s*lots?|feed\s*yards?|confined\s+(?:animal\s+)?feeding(?:\s+(?:facilit(?:y|ies)|operations?))?)"
    rf"\s+(?:[\w-]+\s+){{0,2}}?{_WASTE}\b|\b(?:{_ANIMAL})\b(?:\s+[\w-]+){{0,2}}?\s+{_WASTE}\b", re.I)
# a livestock word the words right before deny ("No manure was involved", "not livestock waste")
DENIED = re.compile(r"(?:\bno|\bnot|\bnever|\bwithout|n't)\s+(?:[\w-]+\s+){0,2}$", re.I)
NO_NAME = re.compile(r"^\s*(?:n\s*/?\s*a|none|unknown|unk|null|-+)?\s*$", re.I)
COMBO_NEW = re.compile(r"^\s*(?P<amt>-?[\d.,]*)\s*(?P<unit>[A-Za-z][A-Za-z ]*?)?\s*Unknown Units(?P<mat>.*)$", re.S)
COMBO_OLD = re.compile(r"^\s*(?P<amt>-?[\d.,]*)\s*(?P<unit>[A-Za-z][A-Za-z ]*?)\s+of\s+(?P<mat>.*)$", re.S | re.I)
GALLONS = {"gallon", "gallons", "gal", "gals"}
WATER_MEDIA = {"water", "surface water"}

REASONS = LeftOutLabels({
    "processing": "rendering or slaughter by-products, blood or processing water",
    "carcass": "carcasses or live animals",
    "fat": "animal or vegetable oil, fat or grease",
    "milk": "milk or dairy products",
    "fuel": "fuel, oil or a chemical",
    "feed": "feed, grain or food",
    "sewage": "waste, wastewater or sewage with no livestock operation named",
    "other": "another material that is not livestock waste",
    "before": "reported before 2000",
})


def clean(v) -> str | None:
    """A served text, stripped, with runs of white space closed; None for an empty one."""
    s = " ".join(str(v if v is not None else "").split())
    return s or None


# ---------------------------------------------------------------- the network

class LayerError(ValueError):
    """A layer read that cannot be folded (module docstring, Failed reads)."""


class Clock:
    """The run's clock: monotonic seconds since the run began (a test replaces now)."""

    def __init__(self):
        self.t0 = time.monotonic()

    def now(self) -> float:
        return time.monotonic() - self.t0


def _bounded_json(r) -> dict:
    """The answer's JSON, its body held to MAX_BYTES while it is received (a stated length over it is refused first)."""
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise LayerError(f"the layer's answer states more than {MAX_BYTES} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise LayerError(f"the layer's answer passed {MAX_BYTES} bytes: not read")
        body.append(piece)
    try:
        d = json.loads(b"".join(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise LayerError("the layer did not answer JSON") from e
    if not isinstance(d, dict):
        raise LayerError("the layer's answer is not an object")
    if "error" in d:
        raise LayerError("the layer answered an error")
    return d


def get_query(params: dict, counter: Requests, clock: Clock, get=None) -> dict:
    """One GET of the layer's query by the shared transport, counted, after the pause; none after RUN_WALL_S."""
    if clock.now() > RUN_WALL_S:
        raise LayerError(f"the run passed its limit of {RUN_WALL_S} seconds: the rest is read at the next run")
    time.sleep(PAUSE_S)
    counter.take()
    r = http_get(f"{LAYER}/query", get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS,
                 timeout=(20, 180), params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise LayerError("the layer answered with a redirect")
        r.raise_for_status()
        return _bounded_json(r)
    finally:
        r.close()


def check_answer(d: dict, what: str) -> list[dict]:
    """The rows (attributes, with the geometry kept as _geometry) of an answer; LayerError when a needed field is
    missing (a re-laid-out layer), a row lacks one, has a date the reader cannot read or no SPILL_ID, or repeats an
    object id."""
    names = {f.get("name") for f in d.get("fields") or [] if isinstance(f, dict)}
    missing = [n for n in NEEDED if n not in names]
    if missing:
        raise LayerError(f"{what} lacks the fields {', '.join(missing)}: a changed layer, not read")
    feats = d.get("features")
    if not isinstance(feats, list):
        raise LayerError(f"{what} has no features list")
    rows, seen = [], set()
    for f in feats:
        a = f.get("attributes") if isinstance(f, dict) else None
        if not isinstance(a, dict):
            raise LayerError(f"{what} has a row without attributes")
        lacks = [n for n in NEEDED if n not in a]
        if lacks:
            raise LayerError(f"{what} has a row without {', '.join(lacks)}: a changed layer, not read")
        bad = [n for n in DATES if a[n] is not None and not (isinstance(a[n], int) and not isinstance(a[n], bool))]
        bad += [n for n in FIGURES if a[n] is not None and (isinstance(a[n], bool) or not isinstance(a[n], (int, float))
                                                            or not math.isfinite(a[n]))]
        bad += [n for n in TEXTS if a[n] is not None and not isinstance(a[n], str)]
        if bad:
            raise LayerError(f"{what} has a row whose {', '.join(bad)} the reader cannot read: a changed layer, not "
                             "read")
        if not clean(a.get("SPILL_ID")):
            raise LayerError(f"{what} has a row without a SPILL_ID")
        oid = a.get("objectid")
        if not isinstance(oid, int) or isinstance(oid, bool) or oid in seen:
            raise LayerError(f"{what} repeats an object id or has none: not read")
        seen.add(oid)
        row = dict(a)
        if isinstance(f.get("geometry"), dict):
            row["_geometry"] = f["geometry"]
        rows.append(row)
    return rows


def read_part(where: str, n: int, counter: Requests, clock: Clock, get=None) -> dict:
    """{count, rows} of one part of the filter: the count, then pages until the rows equal it."""
    c = get_query({"where": where, "returnCountOnly": "true", "f": "json"}, counter, clock, get)
    count = c.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise LayerError(f"part {n} gave no count")
    rows: list[dict] = []
    while len(rows) < count:
        d = get_query({"where": where, "outFields": "*", "outSR": "4326", "orderByFields": "objectid",
                       "returnGeometry": "true", "resultOffset": str(len(rows)), "resultRecordCount": str(PAGE),
                       "f": "json"}, counter, clock, get)
        page = check_answer(d, f"part {n}'s rows")
        if not page:
            raise LayerError(f"part {n} answered no row at {len(rows)} of {count}: a short answer")
        rows += page
    if len(rows) != count:
        raise LayerError(f"part {n} answered {len(rows)} rows where it counts {count}: not read")
    if len({r["objectid"] for r in rows}) != len(rows):
        raise LayerError(f"part {n}'s pages repeat an object id: not read")
    return {"count": count, "rows": rows}


def read_layer(counter: Requests, clock: Clock, get=None) -> dict:
    """{counts, rows}: every part read whole, its rows merged by SPILL_ID (a row both parts hold is one row)."""
    counts, by_id = [], {}
    for n, where in enumerate(PARTS, 1):
        part = read_part(where, n, counter, clock, get)
        counts.append(part["count"])
        for r in part["rows"]:
            by_id.setdefault(clean(r["SPILL_ID"]), r)
    return {"counts": counts, "rows": list(by_id.values())}


def saved_answer(paths: list[str]) -> dict:
    """A read from saved rows answers (the service's JSON); their own lengths stand for the counts."""
    counts, by_id = [], {}
    for p in paths:
        rows = check_answer(json.loads(Path(p).read_text(encoding="utf-8")), f"saved answer {Path(p).name}")
        counts.append(len(rows))
        for r in rows:
            by_id.setdefault(clean(r["SPILL_ID"]), r)
    return {"counts": counts, "rows": list(by_id.values())}


# ---------------------------------------------------------------- the state

def fold(state: dict, read: dict, at: str) -> None:
    """Merge a whole read into state; LayerError, before anything is folded, when it holds no row or fewer than
    SHORT_SHARE of the last good read's candidates or of the saved candidates still listed."""
    rows = {clean(a["SPILL_ID"]): a for a in read["rows"]}
    saved = state.setdefault("spills", {})
    listed = [k for k, r in saved.items() if not r.get("gone_at")]
    last = (state.get("layer") or {}).get("rows") or 0
    if not rows:
        raise LayerError("the layer answered no candidate row: the saved spills stay")
    if len(rows) < SHORT_SHARE * last:
        raise LayerError(f"the layer holds {len(rows)} candidate rows where the last read held {last}: a short "
                         "answer, the saved spills stay")
    if len(rows) < SHORT_SHARE * len(listed):
        raise LayerError(f"the layer holds {len(rows)} candidate rows where {len(listed)} are saved: a short answer, "
                         "the saved spills stay")
    for sid, a in rows.items():
        r = saved.setdefault(sid, {"first_seen_at": at})
        r["row"] = a
        r["last_seen_at"] = at
        r.pop("gone_at", None)
    for sid, r in saved.items():
        if sid not in rows and not r.get("gone_at"):
            r["gone_at"] = at
    t = state.setdefault("layer", {})
    t.pop("last_failure", None)
    t.update(read_at=at, counts=read["counts"], rows=len(rows))


# ---------------------------------------------------------------- the record's rules

def lines_of(row: dict) -> list[dict]:
    """MATERIAL_COMBO's lines, each {written, amount, unit, material, class}: the classes of MATERIAL_TYPE paired by
    position when the two fields hold as many parts, else none."""
    combo = [p for p in str(row.get("MATERIAL_COMBO") or "").split(";")]
    types = [clean(t) for t in str(row.get("MATERIAL_TYPE") or "").split(";")]
    paired = len(types) == len(combo)
    out = []
    for i, part in enumerate(combo):
        m = COMBO_NEW.match(part) or COMBO_OLD.match(part)
        amt, unit, mat = (clean(m.group("amt")), clean(m.group("unit")), clean(m.group("mat"))) if m else \
            (None, None, clean(part))
        if mat and mat.lower().startswith("of "):
            mat = clean(mat[3:])            # "1000 Unknown Units of anerobic reactor effluent"
        if not clean(part) and not (paired and types[i]):
            continue
        out.append({"written": clean(part), "amount": amt, "unit": unit, "material": mat,
                    "class": types[i] if paired else None})
    return out or [{"written": None, "amount": None, "unit": None, "material": None,
                    "class": clean(row.get("MATERIAL_TYPE"))}]


def generic(material: str | None) -> bool:
    """A material that names only waste, wastewater or sewage, or none."""
    if not material:
        return True
    words = re.findall(r"[a-z]+(?:-[a-z]+)?|/", material.lower())
    return bool(words) and all(w in GENERIC_WORDS for w in words) and bool(
        re.search(r"waste|sewage|sanitary|sanitay", material, re.I))


def operation_named(row: dict) -> str | None:
    """The words that name a livestock operation as the row's discharger, facility or source (OPERATION), with a
    denied word passed over and equipment or a program's name set aside (livestock_named), or None; a discharger that
    is a processor or a carrier (PROCESSOR) names none."""
    discharger = clean(row.get("DISCHARGER")) or ""
    if PROCESSOR.search(discharger):
        return None
    for field in ("DISCHARGER", "FACILITY_NAME", "OTHER_SOURCE", "SOURCE"):
        v = clean(row.get(field))
        if v and livestock_named(v, OPERATION):
            return f'{field}: "{v}"'
    return None


def kdhe_text(row: dict) -> list[str]:
    return [t for t in (clean(row.get("SPILLER_ACTION_TAKEN")), clean(row.get("CLEANUP_METHOD"))) if t]


def livestock_named(text: str | None, *rxs: re.Pattern) -> str | None:
    """The first livestock words of the patterns in text, with manure named as equipment set aside (EQUIPMENT) and a
    match the words right before deny (DENIED) passed over; None when there is none."""
    t = EQUIPMENT.sub(lambda m: " " * len(m.group(0)), text or "")
    for rx in rxs:
        for m in rx.finditer(t):
            if not DENIED.search(t[:m.start()]):
                return m.group(0)
    return None


def text_names_livestock(row: dict) -> str | None:
    """KDHE's own words that name livestock waste (the narrative, the cleanup, the other source and cause), quoted, or
    None (module docstring, Selection rule 4)."""
    for field in ("SPILLER_ACTION_TAKEN", "CLEANUP_METHOD", "OTHER_SOURCE", "OTHER_CAUSE"):
        hit = livestock_named(clean(row.get(field)), TEXT_WASTE)
        if hit:
            return f'{field}: "{hit}"'
    return None


def classify_line(line: dict, row: dict) -> tuple[bool, str, str]:
    """(kept, reason key or "kept", basis) of one material line (module docstring, Selection)."""
    m = line["material"] or ""
    cls = line["class"] or ""
    if PROCESSING.search(m):
        return False, "processing", f'the material "{m}"'
    if livestock_named(m, LIVESTOCK_MATERIAL):
        return True, "kept", f'the material "{m}"'
    if CARCASS.search(m):
        return False, "carcass", f'the material "{m}"'
    if FUEL.search(m) or (FUEL_CLASS.search(cls) and not FAT.search(m) and not generic(m)):
        return False, "fuel", f'the material "{m}" ({cls or "no class"})'
    if FAT.search(m):
        return False, "fat", f'the material "{m}"'
    if MILK.search(m):
        return False, "milk", f'the material "{m}"'
    if FEED.search(m):
        return False, "feed", f'the material "{m}"'
    if generic(m):
        op = operation_named(row)
        if op:
            return True, "kept", f'the material "{m or cls}" with a livestock operation named ({op})'
        said = text_names_livestock(row)
        if said:
            return True, "kept", f'the material "{m or cls}" with KDHE\'s text naming livestock waste ({said})'
        return False, "sewage", f'the material "{m or cls}" with no livestock operation named'
    said = text_names_livestock(row)
    if said:
        return True, "kept", f'the material "{m}" with KDHE\'s text naming livestock waste ({said})'
    return False, "other", f'the material "{m}"'


def ms_local(ms) -> datetime | None:
    """An epoch as KDHE's Central clock; None for no value or one outside 1900 to 2100 (a mistyped year: CLOSED_DATE
    -57571927764000, the year 145, on one candidate row of 2026-12-23), kept in raw.row as served."""
    if not isinstance(ms, int) or isinstance(ms, bool) or not EPOCH_MIN <= ms <= EPOCH_MAX:
        return None
    return datetime.fromtimestamp(ms / 1000, UTC).astimezone(ZoneInfo(TZ_NAME))


def when(ms) -> tuple[str | None, str | None]:
    """(ISO in Kansas's Central clock, precision) of an epoch: minute, or day at exactly local midnight."""
    t = ms_local(ms)
    if t is None:
        return None, None
    midnight = (t.hour, t.minute, t.second, t.microsecond) == (0, 0, 0, 0)
    return t.replace(second=0, microsecond=0).isoformat(timespec="seconds"), "day" if midnight else "minute"


def classify(row: dict) -> tuple[bool, str, list[dict]]:
    """(kept, reason key or "kept", the lines with their answers) of a candidate row."""
    lines = lines_of(row)
    for ln in lines:
        ln["kept"], ln["reason"], ln["basis"] = classify_line(ln, row)
    # before 2000 only when every date the row gives is: a spill reported from 2000 on is in the history whatever its
    # spill date reads (KDHE-36544: spill date 2002-01-11, reported 2016-01-11)
    days = [t.strftime("%Y-%m-%d") for t in (ms_local(row.get("INCIDENT_DATE")), ms_local(row.get("SPILL_DATE")))
            if t is not None]
    if days and max(days) < BACKFILL_FROM:
        return False, "before", lines
    if any(ln["kept"] for ln in lines):
        return True, "kept", lines
    return False, lines[0]["reason"], lines


PLACEHOLDERS = frozenset(Decimal(x) for x in ("1111111", "111111", "11111", "0.1111111"))


def placeholder(amount: str | None) -> bool:
    """KDHE's placeholders for an unknown amount: an amount equal to 1111111, 111111, 11111 or 0.1111111 ("1111111.00"
    is 1111111); any other amount, 1111.11 among them, is an amount."""
    try:
        return Decimal((amount or "").replace(",", "")) in PLACEHOLDERS
    except InvalidOperation:
        return False


def amount_of(line: dict) -> Decimal | None:
    """A line's amount above zero, or None (blank, zero, a placeholder, not a number)."""
    a = (line.get("amount") or "").replace(",", "")
    if not a or placeholder(a):
        return None
    try:
        d = Decimal(a)
    except InvalidOperation:
        return None
    return d if d > 0 else None


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text, note} of the kept lines (module docstring)."""
    got = [(ln, amount_of(ln)) for ln in lines]
    held = [ln for ln, d in got if d is None and ln.get("amount") and placeholder(ln["amount"].replace(",", ""))]
    real = [(ln, d) for ln, d in got if d is not None and ln.get("unit")]
    out: dict = {}
    if held:
        out["note"] = (f"KDHE's amount {', '.join(repr(ln['amount']) for ln in held)} is its placeholder for an unknown "
                       "amount: no quantity")
    if not real:
        return out
    out["quantity_as_written"] = "; ".join(f"{ln['amount']} {ln['unit']}" for ln, _ in real)
    if all((ln["unit"] or "").lower() in GALLONS for ln, _ in real):
        total = sum(d for _, d in real)
        whole = total == total.to_integral_value()
        out["volume_gal"] = int(total) if whole else float(total)
        n = f"{int(total):,}" if whole else f"{total.normalize():,f}"
        out["volume_text"] = f"{n} {'gallon' if total == 1 else 'gallons'}"
    return out


def medium_water(row: dict) -> str | None:
    """The medium field that names water or surface water, quoted (module docstring), or None."""
    med = clean(row.get("MEDIUM_AFFECTED"))
    other = clean(row.get("OTHER_MEDIUM"))
    texts = []
    if med:
        coded, free = med, None
        m = re.search(r"\(\s*Other:(.*)\)\s*$", med, re.I)
        if m:
            coded, free = med[:m.start()], m.group(1)
        else:
            m = re.match(r"^\s*Other:(.*)$", med, re.I)
            if m:
                coded, free = "Other", m.group(1)
        tokens = [t.strip().lower() for t in re.split(r"[,/]", coded) if t.strip()]
        if any(t in WATER_MEDIA for t in tokens):
            return f'MEDIUM_AFFECTED: "{row.get("MEDIUM_AFFECTED")}"'
        if free:
            texts.append(("MEDIUM_AFFECTED", free, row.get("MEDIUM_AFFECTED")))
    if other:
        texts.append(("OTHER_MEDIUM", other, row.get("OTHER_MEDIUM")))
    for field, text, written in texts:
        for t in re.split(r"[,;/&]|\band\b", text):
            if re.match(r"^\s*(?:surface\s+)?waters?\b", t, re.I):
                return f'{field}: "{written}"'
    return None


def water_answer(row: dict) -> dict:
    """{answer, words, hedged_words, drain_words, waterbody_text, basis} by the medium and the shared clause rules over
    KDHE's own text (module docstring)."""
    medium = medium_water(row)
    texts = kdhe_text(row)
    w = S.water_reached([], texts) if texts else {"answer": "not stated", "words": None, "waterbody_text": None}
    out = dict(w)
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), sentences) if texts and (medium or w["answer"] != "no") else None
    if medium:
        # the medium decides first: a medium of water is a yes, whatever the text says; the text may still name the
        # water it reached and the drain it entered
        out = {"answer": "yes", "words": medium, "waterbody_text": w.get("waterbody_text"), "drain_words": drain,
               "basis": "the media affected (MEDIUM_AFFECTED or OTHER_MEDIUM)"}
        if w["answer"] != "yes" and (w.get("words") or w.get("hedged_words")):
            out["hedged_words"] = w.get("words") or w.get("hedged_words")
        return out
    out["drain_words"] = drain
    out["basis"] = ("KDHE's text (SPILLER_ACTION_TAKEN, CLEANUP_METHOD), by the shared clause rules; the media affected "
                    "name no water" if texts else "the media affected name no water and KDHE's text is empty")
    return out


def county_of(v) -> str | None:
    c = clean(v)
    if not c or NO_NAME.match(c):
        return None
    return c if re.search(r"\bcounty$", c, re.I) else f"{c} County"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def county_distance_km(lat: float, lon: float, county: str | None) -> float | None:
    """How far the point lies outside the named Kansas county (0 inside it), or None when the county is not one of
    Kansas's (the shapes of data/reference/ks-counties.json, read through zones)."""
    if not county:
        return None
    from shapely.geometry import Point
    want = zones.tn_county_key(county)
    for name, g in zones._ks_county_shapes():
        if zones.tn_county_key(name) == want:
            pt = Point(float(lon), float(lat))
            if g.covers(pt):
                return 0.0
            from shapely.ops import nearest_points
            q = nearest_points(g, pt)[0]
            return round(haversine_km(lat, lon, q.y, q.x), 1)
    return None


def point(row: dict) -> tuple[float | None, float | None, list | None, str | None]:
    """(lat, lon, the point refused, why) of LATITUDE and LONGITUDE as given: 0, 0, a point outside Kansas's box, and a
    point more than POINT_SLACK_KM outside the county the row names are none (module docstring)."""
    lat, lon = row.get("LATITUDE"), row.get("LONGITUDE")
    ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon))
    if not ok:
        return None, None, None, None
    if lat == 0 and lon == 0:
        return None, None, [lat, lon], "the layer's point is 0, 0: no point"
    if not all(math.isfinite(v) for v in (lat, lon)):
        return None, None, [lat, lon], "the layer's point is not a place"
    try:
        inside = zones.ks_point_county(float(lat), float(lon)) is not None
    except (OSError, ImportError, ValueError):
        return None, None, [lat, lon], "Kansas's county outlines could not be read, so the point is not used"
    if not inside:
        return None, None, [lat, lon], "the layer's point lies outside Kansas"
    county = county_of(row.get("COUNTY"))
    try:
        km = county_distance_km(float(lat), float(lon), county)
    except (OSError, ImportError, ValueError):
        km = None
    if km is not None and km > POINT_SLACK_KM:
        return None, None, [lat, lon], (f"the layer's point lies {km:g} km outside {county}, the county the row "
                                        "names")
    return float(lat), float(lon), None, None


def record_url(sid: str) -> str:
    """The layer's own query for one spill (its SPILL_ID, a text field; the service matches a padded value), in the
    service's HTML form: an address that opens that spill's row."""
    where = quote("SPILL_ID='" + sid.replace("'", "''") + "'", safe="")
    return f"{LAYER}/query?where={where}&outFields=*&f=html"


def record(sid: str, saved: dict, at: str) -> tuple[dict | None, str | None]:
    """(the farm_release record of a saved spill, None) or (None, the reason key it is left out)."""
    row = saved.get("row") or {}
    kept, why, lines = classify(row)
    if not kept:
        return None, why
    farm_lines = [ln for ln in lines if ln["kept"]]
    other = [ln for ln in lines if not ln["kept"]]
    written = [ln["material"] or ln["class"] for ln in farm_lines]
    q = quantity(farm_lines)
    w = water_answer(row)
    discharger = clean(row.get("DISCHARGER"))
    facility = clean(row.get("FACILITY_NAME"))
    action = clean(row.get("SPILLER_ACTION_TAKEN"))
    animal, animal_basis = S.animal_of("; ".join(x for x in written if x), discharger, facility,
                                       [action] if action else [])
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the material (MATERIAL_COMBO)", 1)
                        .replace("the incident statement", "KDHE's narrative (SPILLER_ACTION_TAKEN)", 1)
                        .replace("the responsible party", "the discharger (DISCHARGER)", 1)
                        .replace("the site's name", "the facility (FACILITY_NAME)", 1))
    cause = "; ".join(x for x in (clean(row.get("SPILL_CAUSE")), clean(row.get("OTHER_CAUSE"))) if x) or None
    farm = {"record_kind": "agency_record", "material_as_written": "; ".join(x for x in written if x) or None,
            "animal": animal, "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if discharger:
        farm["facility_as_written"] = discharger
    if cause:
        farm["cause_as_written"] = cause
    name = clean(row.get("WATER_WAY_NAME"))
    name_basis = "the layer's water name (WATER_WAY_NAME)"
    if not name or NO_NAME.match(name):
        name = w.get("waterbody_text")
        name_basis = "the waters KDHE's text says were reached, by the shared clause rules" if name else None
    started, sp = when(row.get("INCIDENT_DATE"))
    reported, rp = when(row.get("SPILL_DATE"))
    closed, _ = when(row.get("CLOSED_DATE"))
    lat, lon, rejected, rejected_why = point(row)
    raw = {"spill_id": sid, "state": "KS", "county": county_of(row.get("COUNTY")), "city": clean(row.get("CITY")),
           "address": clean(row.get("ADDRESS")), "kdhe_district": clean(row.get("KDHE_DISTRICT")),
           "facility_name": facility, "lines": lines,
           "selection_basis": "; ".join(ln["basis"] for ln in farm_lines),
           "record_kind_basis": "KDHE's record of a spill reported to it; the layer names no reporter",
           "case": {"status": clean(row.get("SPILL_STATUS")), "closed": closed},
           "medium_affected": clean(row.get("MEDIUM_AFFECTED")), "other_medium": clean(row.get("OTHER_MEDIUM")),
           "water_way_type": clean(row.get("WATER_WAY_TYPE")), "water_way_name": clean(row.get("WATER_WAY_NAME")),
           "water_basis": w["basis"], "water_name_basis": name_basis,
           "row": row, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "date_basis": ("INCIDENT_DATE, which KDHE's report calls the spill date and time, and SPILL_DATE, which it "
                          "calls the reported date and time; the closure of the case is not the end of a release"),
           "point_basis": POINT_BASIS if lat is not None else "the layer gives no usable point for this spill",
           "limits": LIMITS, "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at}
    if any(not ln["material"] for ln in farm_lines):
        raw["material_basis"] = "a kept line's material is blank: its class (MATERIAL_TYPE) stands for it"
    if started:
        raw["started_basis"] = "spill"
    else:
        raw["start_note"] = "the layer gives no spill time"
    if reported and rp == "day":
        raw["reported_precision"] = "day"
    i, p = ms_local(row.get("INCIDENT_DATE")), ms_local(row.get("SPILL_DATE"))
    seconds = {k: t.replace(microsecond=0).isoformat() for k, t in (("spill", i), ("reported", p))
               if t is not None and (t.second or t.microsecond)}
    if seconds:
        raw["times_to_the_second"] = seconds
    if i is not None and p is not None and i > p:
        raw["time_order_note"] = "KDHE's spill time is later than its reported time; both are kept as given"
    if rejected is not None:
        raw["_coords_rejected"], raw["_coords_rejected_reason"] = rejected, rejected_why
    if q.get("note"):
        raw["quantity_note"] = q["note"]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'KDHE\'s text says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if other:
        raw["other_lines"] = [ln["written"] for ln in other]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=sid, event_type="farm_release", status="unknown",
                 waterbody_text=name, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=started, ended_at=None, time_precision=sp if started else rp, reported_at=reported,
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_seen_at") or at,
                 material="; ".join(ln["written"] for ln in lines if ln["written"]) or None,
                 volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag="estimated" if q.get("quantity_as_written") else "unknown", authority=AUTHORITY,
                 advice_text=None, source_url=record_url(sid), raw=raw, parse_error=None, farm=farm), None


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, left-out counts by reason) of every saved spill, newest report first."""
    out, left = [], {}
    for sid, saved in sorted((state.get("spills") or {}).items()):
        r, why = record(sid, saved, at)
        if r is None:
            reason = REASONS.get(why, why)
            left[reason] = left.get(reason, 0) + 1
            continue
        out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items()))


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _files(argv) -> list[str]:
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--file" and i + 1 < len(argv)]


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def main(argv=None, get=None, clock: Clock | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    files = _files(argv)
    state = read_json(state_path, {}) or {}
    info = state.setdefault("layer", {})
    counter, errors, note, read = Requests(None), [], "not due", None
    due = bool(files) or not info.get("read_at") or _hours_since(info.get("checked_at"), at) >= READ_EVERY_H
    if due:
        if not files:
            info["checked_at"] = at          # the attempt: a read that fails is tried again after the interval
        try:
            read = saved_answer(files) if files else read_layer(counter, clock or Clock(), get)
            fold(state, read, at)
            note = f"read: {len(read['rows'])} candidate rows"
        except (requests.RequestException, ValueError, OSError) as e:
            read, note = None, "failed"
            errors.append(f"layer: {error_text(e)}")
            info["last_failure"] = {"at": at, "reason": error_text(e)}
    if read and not files:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "counts": read["counts"],
                                                             "rows": read["rows"]}))
    write_json(state_path, state)
    recs, left = records(state, at)
    fail = (state.get("layer") or {}).get("last_failure")
    if fail and not errors:
        errors.append(f"layer: last read failed at {fail.get('at')}: {fail.get('reason')}")
    by_year: dict = {}
    for r in recs:
        y = (r["started_at"] or r["reported_at"] or "")[:4]
        by_year[y] = by_year.get(y, 0) + 1
    meta = {"registry_ids": [SOURCE_ID], "layer": LAYER, "where_parts": len(PARTS), "limits": LIMITS,
            "requests": counter.made, "run_limit_s": RUN_WALL_S,
            "layer_read": {"note": note, **(state.get("layer") or {})},
            "candidates_saved": len(state.get("spills") or {}), "records": len(recs), "by_year": dict(sorted(
                by_year.items())), "left_out": left,
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "the layer's epochs read as KDHE's Central clock (America/Chicago)",
            "errors": errors[:10],
            "cadence": f"the layer once in {READ_EVERY_H} hours (4 requests: each part's count and rows)"}
    if not state.get("spills"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no layer read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: layer {note}; {len(recs)} records, {sum(left.values())} candidates left out; "
          f"{counter.made} requests")
    return 0 if state.get("spills") else 1


if __name__ == "__main__":
    sys.exit(main())
