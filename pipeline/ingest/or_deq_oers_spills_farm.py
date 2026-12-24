"""Oregon DEQ: spills reported to the Oregon Emergency Response System (OERS) and verified by DEQ, 2013 to 2025-03-27, the
reports of manure or another livestock waste, as reported farm waste releases and complaints, from a frozen archive ->
data/build/events/or-deq-oers-spills-farm.json.

Source (registry or-deq-oers-spills-farm; public, no sign-in, no token)
  The layer the sewage reader reads (ingest/or_deq_oers_spills.py, source or-deq-oers-spills-2013-2025),
  https://services.arcgis.com/uUvqNMGPm7axC2dD/arcgis/rest/services/all_spills_Aug1_2013_Mar27_2025_pts/FeatureServer/1:
  "All spills reported to OERS and verified by DEQ between August 1, 2013 and March 27, 2025" (its service name); 13,337
  rows, hasStaticData true, last edited 2025-04-01 (editingInfo.lastEditDate 1743526797067, the same on 2026-12-23).
  DEQ has not updated it since, and no later public list of DEQ's spill reports was found. One row per material of an
  incident (OERS_No, the incident number; Release_Num numbers its rows).

Requests (each counted in meta.requests; PAUSE_S between two; one at a time; the shared transport, each answer held
to MAX_BYTES while it is received, no redirect followed)
  The layer's metadata (?f=json, about 20 KB) once in METADATA_EVERY_H (20) hours. The rows are read only on the first
  run, when DEQ's last edit (editingInfo.lastEditDate) differs from the one saved, or when the saved read is older than
  READ_VERSION: then the whole layer (WHOLE), its count (returnCountOnly) and its rows in pages of the sewage reader's
  request (or_deq_oers_spills.query_params: every field, OBJECTID order, PAGE rows a page) until the rows equal the
  count, so no word list on the host decides what is read. The candidates are then picked here (candidates): every
  row of each incident with an Animal Waste row (44 rows on 2026-12-23), with a title or narrative that holds a word
  the selection reads (CANDIDATE: manure, a livestock animal, a farm or feeding operation, an animal's waste), or that
  the classification keeps (classify is run on every incident): 314 rows of 291 incidents, saved; the rest is not
  kept. meta.layer_read.counts gives the rows of the layer, the Animal Waste
  rows and the rows the measurement's text query selects (another material, and MANURE, ANIMAL WASTE, CAFO, FEEDLOT,
  LIVESTOCK, DAIRY, HOG, POULTRY or CATTLE in Name or Situation: 70). So a first run makes 9 requests (the metadata,
  the count and 7 pages of 2,000 rows, about 16 MB) and later runs 1 a day. A run asks nothing after RUN_WALL_S (25
  minutes); a read not finished by then fails whole and is asked again at the next run.

Failed reads (the saved incidents stay; meta.errors, state layer.last_failure; the feed's health is false until a read
succeeds)
  A read fails, and nothing of it is folded, when a request fails, answers an error or a redirect, passes MAX_BYTES or
  is not JSON; when a count is not a number, or the rows are not the count; when an answer lacks a field the reader
  needs (NEEDED: a re-laid-out layer), or a row lacks one, has a text field that is not text (TEXTS), a figure or a
  point that is not a number, a Date2 that is not a real date ("2024-99-25"), no OERS_No, or repeats an OBJECTID; when
  the read holds no row; or when it holds fewer than SHORT_SHARE (nine tenths) of the layer's rows or of the candidate
  incidents the last good read held, or of the saved ones.
  An incident a good read no longer holds keeps its record (raw.no_longer_listed_since, raw.last_seen_in_source).

Selection (fixed rules on DEQ's title (Name) and narrative (Situation); never a model; classify)
  Read in this order on the incident's text, with a smell or a burning of manure ("smelled like manure", "burning large
  amounts of horse manure", SMELL and BURNING) set aside first:
  1. AIR: every row's MediaAffected is Air and no water is named: left out, "a release to the air" (Beef Northwest
     Feeders' hydrogen sulfide report, "Anhydrous Ammonia From Livestock").
  2. MANURE (manure, a CAFO's waste, a manure digester) or a livestock animal's waste by the shared animal phrases
     (ia_dnr_focomp_spills.animal_phrases with a waste word: "horse waste", "cow manure"): kept. Manure named as
     equipment or a plan, or a pet's waste (EQUIPMENT: "the manure truck's tank", "Manure Management Plan", "Dog
     manure"), is set aside on every path that keeps an incident, and a word the words right before deny (DENIED: "No
     manure spilled") does not count.
  3. Left out by what the text names: a dead animal or carcass ("Dead Lama", "remains from a deceased sheep":
     "a dead animal or carcass"); blood, fat, rendering, fish waste or processing ("meat processing, blood or fat");
     milk or cream ("milk or dairy products"); burning ("burning"); a sewer system's overflow, septic or human waste
     ("septic, sewer or human waste"). A dairy plant's "chlorinated" wash water (PLANT) is left out with milk before
     the animal phrases are read ("Swan Island Dairy Wastewater", a milk plant's wash water).
  4. A pet or a wild animal named with no livestock animal: left out ("Dog feces from the farm": "pets"; "Goose
     droppings at the farm pond": "wildlife"). Animal waste, feces, fecal matter, excrement, droppings or by-products
     (GENERIC) together with a livestock animal (the shared rules' animal words and goats, sheep, llamas, alpacas, mink,
     livestock) or a farm or feeding operation (a farm, dairy, feedlot or CAFO, or the row's Source "Farm"): kept ("a
     nearby farm is releasing animal waste"); runoff or a lagoon (GENERIC_ANIMAL) with a livestock animal only ("Pig
     Farm Runoff"; never "a runoff ditch" at a ranch). The bare word waste counts only within a few words of such a
     word (WASTE_NEAR:
     "The waste from the cows runs into the creek", "Dairy farm waste"; never "waste tires ... on Baker City Feed Lot
     property"). A livestock word that the text denies ("No livestock or other animals", "livestock/none") or that is
     part of a capitalised place name ("Dairy Creek", "Cow Creek", "Hogan Rd.") does not count.
  5. Otherwise left out: manure named only as a smell ("manure named only as a smell"), else "no livestock waste
     named".
  Every left-out incident is counted in meta.left_out by its reason. Kept: manure or another livestock waste of
  cattle, dairy, hogs, poultry, horses, goats or sheep, by the words above.

Records (one per OERS_No; event id or-deq-oers-spills-farm:<OERS_No>; event_type farm_release, status "unknown")
  - record_kind by who speaks in the row (the shared who_speaks, ingest/ia_dnr_focomp_spills.py; kind_of). OERS is a
    duty officer's log of calls: DEQ's title (Name) and narrative (Situation) tell the report as it came in, and DEQ
    visited none of the kept incidents (Site_Visit "No" on every one; the layer has no field that names the caller),
    so both are read as the account (who_speaks's account; AGENCY "DEQ"), the title first:
    1. DEQ's staff saw, measured or confirmed the release (a part with DEQ or its staff as the subject and a verb of
       finding, the release named, no denial, hedge or third party: "DEQ staff observed manure flowing into Bear
       Creek"): agency_record;
    2. the party responsible reports its own release ("The operator called to report the spill", "The facility
       self-reported", "company reported"): agency_record;
    3. another person's account (the shared third-party words: a complaint, a citizen, a neighbour, an anonymous
       caller, a complainant: "Citizen reported that a business next to her ...", "Complaint - Manure" in DEQ's title):
       complaint, "complaint, not confirmed";
    4. the row does not say who reported ("Caller reported ...": a caller is often the farm, a hauler or a road crew):
       agency_record, the OERS report DEQ verified, as the layer's name says.
    Two guards after who_speaks (who_decides), each a rule over the sentence:
    - a verb of finding whose subject is a person who is not DEQ's staff (NON_STAFF: a title and a name, a caller, a
      neighbour, a citizen, a resident, a complainant and the other shared third-party persons; at the part's head,
      after its last "that", or named after "by" in a passive finding) is that person's account: it is no part of DEQ's
      staff finding (case 1 rests on the other parts, and with none left the row is read again without it), and in a
      row case 2 or 3 does not decide it makes case 3 ("Mr. Example observed a hose running from the dairy farm to the
      creek"; "DEQ staff reported that the caller observed manure ..."). A span that names DEQ is DEQ's staff ("Ms.
      Example of DEQ observed ..."). A person who only reports ("Mr. Example reported ...") decides nothing (case 4);
    - the farm's own report (FARM_REPORT: the farm, a dairy or another operation, or one of its people, an employee,
      the owner or the manager, reports: "Example Dairy reported ...", "... is an employee of the pig farm and was
      instructed to make an OERS report") is case 2 where who_speaks gives case 3 or 4, unless the sentence relays
      another's words, denies the report, or names a neighbour, a caller or another third party before it; and a
      third-party word that names a person only as a place's owner, the place the waste ran to ("drains off on to the
      neighbor's property") or any place in the possessive ("near the neighbor's house"), is no person speaking
      (third_party; a complainant, an anonymous caller or a witness always is).
    raw.record_kind_basis names the case and quotes the words that decided it (KIND_BASIS).
  - reported_at: Date2 and Time as the sewage reader reads them (or_deq_oers_spills.times, in the incident's own clock:
    Pacific, or Mountain in Malheur County north of township 35 South, or_deq_oers_spills.zone_of): minute precision,
    or day when the row gives no time or no valid clock time; a valid time with seconds keeps them in
    raw.times_to_the_second. The layer gives no
    start and no end: started_at and ended_at stay null.
  - Water reached (farm.water_reached), for an agency record: "yes" when a farm row's MediaAffected names Surface
    Water or Marine Water, or its Affected_Waterway names a water (or_deq_oers_spills.waterway: "None", "NULL",
    "Unknown" are none), the field quoted (water_reached_words 'MediaAffected: "Sediment, Surface Water"'). The field
    decides first: the narrative's words beside it that hedge or deny stay in raw._water_words, and its words that
    the waste entered a drain stay in farm.drain_entered_words. With no water medium
    or name the shared clause rules (ia_dnr_focomp_spills.water_reached) over DEQ's narrative decide (yes, no or not
    stated). A storm drain or a catch basin as the medium, with no
    water, is "not stated" with farm.drain_entered_words: the narrative's words that the waste entered a drain (the
    shared drain rule), else the medium quoted, so the status build traces it from its point on the source's words. A
    complaint is "not stated": the caller's account is kept in raw, never read for an answer. An agency record whose
    row also holds another person's account (a shared third-party word that is a person speaking, or a non-staff
    person's finding, in the title or narrative, beside DEQ's staff finding or the party's own report) is read on the
    narrative with that account taken out: the shared log_account's texts (the account a third party opens runs to the
    first sentence in another voice), unless its account holds the words that made the record the agency's (then the
    whole narrative); less every part of another person's account (_other_parts); then water_reached_own (a part
    that relays another's words is left out). Its MediaAffected and Affected_Waterway decide nothing; raw.water_basis
    says so where either holds a value.
  - The water's name: Affected_Waterway by the sewage reader's waterway rule (raw.affected_waterway keeps it as
    written; a complaint is listed on it and colours nothing; an agency record whose row also holds another person's
    account takes no name from it); else the named waters the clause rules find said reached in DEQ's narrative, for
    an agency record.
  - Quantity from the farm rows (Material Animal Waste; with none, the rows of a material that names no substance of
    its own, UNNAMED_MATERIALS: "Other", "Unknown", "Sewage", ..., or none, whose amount is the waste the narrative
    names):
    Quantity_Released with its UOM as written when Quantity_Unknown is not "Yes", the amount is above zero and the unit
    is given (NULL and None are no unit); volume_gal DEQ's Q_released_gal for it (DEQ's figure in gallons, a fraction
    of a gallon kept) and volume_text in gallons ("52,000 gallons"), or the quantity as written in another unit. A row
    of a named other material ("Oil - Diesel") gives its own amount, never the waste's.
  - material: each row's Material, as written, joined by "; " (the farm rows first); farm.material_as_written the farm
    rows' Material ("Animal Waste"), else the narrative's manure words. animal by the shared rule
    (ia_dnr_focomp_spills.animal_of) on the material, then DEQ's title and narrative. farm.cause_as_written Cause.
  - Point: Lat_DD and Lon_DD as given inside Oregon (its counties' Census outlines, data/reference/or-counties.json;
    no point at all when the file cannot be read); 0, 0, a point outside it and the sewage reader's BAD_POINTS are
    none (raw._coords_rejected).
  - An incident with a Material "Sewage" row whose record or-deq-oers-spills-2013-2025:<OERS_No> is in the sewage
    reader's events file (--sewage-events) is that record's duplicate (duplicate_of; raw.duplicate_basis): listed, and
    colouring nothing, beside the sewage record that colours. A file that is missing or is no events file marks none,
    and the feed's health says so.
  - source_url: the layer's own query for the incident's OERS_No in the service's HTML form (record_url).
  - raw.rows the incident's rows as DEQ gives them (Situation, Name, Address and every other field), raw.name and
    raw.situation, City, County and Region; raw.state OR. meta.frozen is true while the last edit is the 2025 archive's.

Run from pipeline/: python -m ingest.or_deq_oers_spills_farm [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--sewage-events PATH] [--file ANSWER]
  --file reads one saved rows answer (the service's JSON: the incidents' rows) instead of the network (tests, replays).
"""
from __future__ import annotations

import functools
import json
import math
import re
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest import or_deq_oers_spills as SEWAGE
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "or-deq-oers-spills-farm"
LAYER = SEWAGE.LAYER
STATE_PATH = BUILD_DIR / "or-deq-oers-spills-farm-state.json"
AUTHORITY = "Oregon Department of Environmental Quality (OERS spill reports verified by DEQ)"
READ_VERSION = 2            # a saved read under this version is read again once (2: the whole layer, read once more)
METADATA_EVERY_H = 20       # the layer's metadata once in this many hours (the archive is frozen)
RUN_WALL_S = 25 * 60        # a run asks nothing after this long; what is left is asked at the next run
MAX_BYTES = 16_000_000      # an answer held to this while it is received
SHORT_SHARE = 0.9
PAUSE_S = 1.0
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json, text/plain, */*"}
TEXT_WORDS = ("MANURE", "ANIMAL WASTE", "CAFO", "FEEDLOT", "LIVESTOCK", "DAIRY", "HOG", "POULTRY", "CATTLE")
WHOLE = "1=1"
NEEDED = ("OBJECTID", "OERS_No", "Quantity_Unknown", "Quantity_Released", "UOM", "Q_released_gal", "Name", "Date2",
          "Time", "Situation", "Affected_Waterway", "Address", "City", "County", "Region", "Release_Num", "Source",
          "SourceCategory", "Material", "MaterialCategory", "MediaAffected", "Cause", "Activity", "Lat_DD", "Lon_DD")
FIGURES = ("Quantity_Released", "Q_released_gal", "Lat_DD", "Lon_DD")
# the other fields the reader needs are text (the layer's field list), Date2 a date ("2024-09-25"), OBJECTID and
# Release_Num whole numbers
TEXTS = tuple(n for n in NEEDED if n not in FIGURES + ("OBJECTID", "Release_Num", "Date2"))
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
TIME_NOTE = ("Date2 and Time are the date and time of the report to OERS, read in Oregon's clock (Mountain time in "
             "Malheur County north of township 35 South); a report with no time is read as a date.")
LIMITS = ("A spill reported to the Oregon Emergency Response System and verified by DEQ, from DEQ's archive of "
          "Aug. 1, 2013, to March 27, 2025. The archive gives the date and time of the report, DEQ's title and "
          "narrative, the material, the media affected, the water named and a point; it gives no start or end of the "
          "release.")

# ---------------------------------------------------------------- the words (fixed rules; module docstring)
SMELL = re.compile(r"\b(?:smell\w*|odou?r\w*|stench|stink\w*|reek\w*)\s+(?:\w+\s+){0,3}?(?:of|like)\s+(?:\w+\s+){0,2}?"
                   r"manure\b|\bmanure\s+(?:smell|odou?r)\w*", re.I)
BURNING = re.compile(r"\bburn\w*\s+(?:of\s+)?(?:[\w/]+\s+){0,4}?(?:manure|poop|feces|waste)\b|"
                     r"\b(?:manure|poop|feces)\s+(?:\w+\s+){0,2}?burn\w*", re.I)
MANURE = re.compile(r"\bmanure\b|\bCAFO\s+wastes?\b|\bliquid\s+manure\b|\bmanure\s+digester\b", re.I)
WASTE_TAIL = re.compile(r"\b(?:manure|litter|slurry|effluent|waste(?:water)?|run-?off)$", re.I)
CARCASS = re.compile(r"\bdead\b|\bdeceased\b|\bcarcass\w*|\bremains\b|\bdecapitated\b|\bdied\b|\bdeath\b", re.I)
PROCESSING = re.compile(r"\bblood\b|\bfat\b|\bfats\b|\brendering\b|\btallow\b|\bgrease\b|\bcooking\s+oil\b|"
                        r"\bfish\s+waste|\bprocessing\b|\bmanufactur\w*|\bslaughter\w*|\boffal\b|\bbroth\b", re.I)
MILK = re.compile(r"\bmilk\b|\bcream\b|\bwhey\b|\bdairy\s+products?\b", re.I)
HUMAN = re.compile(r"\bseptic\b|\bhuman\s+(?:waste|feces|excrement)|\bsquatters?\b|\bmanholes?\b|\bsewer\s+(?:line|main|"
                   r"system|overflow)s?\b|\blift\s+station|\bpump\s+station|\btreatment\s+(?:plant|facility)|"
                   r"\bblack\s+water\b|\btoilets?\b|\bport(?:a|able)[- ]?pott", re.I)
PETS = re.compile(r"\bcats?\b|\bfelines?\b|\bkitty\b|\bcat\s+litter\b|\bdogs?\b|\bpets?\b", re.I)
WILDLIFE = re.compile(r"\bwildlife\b|\bbirds?\b|\bgeese\b|\bgoose\b|\bducks?\b|\bdeer\b|\belk\b|\bsea\s+lions?\b|"
                      r"\bseals?\b|\bwhales?\b", re.I)
# an animal's waste in general words: kept beside a livestock animal or a farm or feeding operation
GENERIC = re.compile(r"\banimal\s+(?:waste|feces|fecal|excrement|droppings|by[- ]?products?)\b|\bfeces\b|\bfecal\b|"
                     r"\bexcrement\b|\bdroppings\b|\bby[- ]?products?\b", re.I)
# runoff or a lagoon: kept beside a livestock animal only ("Pig Farm Runoff"; never "a runoff ditch" at a ranch, nor a
# town's lagoon)
GENERIC_ANIMAL = re.compile(r"\brun-?off\b|\blagoons?\b", re.I)
# a dairy plant's wash water ("chlorinated wash water", Swan Island Dairy, a milk plant): the word is a plant's
PLANT = re.compile(r"\bchlorinated\b", re.I)
LIVESTOCK = re.compile(r"\b(?:" + "|".join(S._ANIMAL_ALT.values())
                       + r"|goats?|sheep|llamas?|alpacas?|mink|livestock)\b", re.I)
OPERATION = re.compile(r"\bfarms?\b|\bdair(?:y|ies)\b|\bfeed\s*lots?\b|\bCAFOs?\b|\branch\b|\bfairgrounds?\b", re.I)
# the bare word waste counts only beside a livestock or farm word in the same stretch of words ("The waste from the
# cows", "Dairy farm waste"; "waste tires ... on Baker City Feed Lot property" is not)
WASTE_NEAR = re.compile(rf"\bwastes?\b(?:\s+[\w'-]+){{0,4}}?\s+(?:{LIVESTOCK.pattern}|{OPERATION.pattern})|"
                        rf"(?:{LIVESTOCK.pattern}|{OPERATION.pattern})(?:\s+[\w'-]+){{0,3}}?\s+wastes?\b", re.I)
# a livestock word the text denies ("No livestock or other animals", "livestock/none")
DENIED = re.compile(r"(?:\bno|\bnot|\bnever|\bwithout|n't)\s+(?:\w+\s+){0,2}$", re.I)
DENIED_AFTER = re.compile(r"^\s*/\s*none\b", re.I)
# a capitalised place or water name that holds an animal or farm word ("Dairy Creek", "Cow Creek", "Hogan Rd.")
PLACE = re.compile(r"\b(?:[A-Z][\w'.-]*\s+){0,3}[A-Z][\w'.-]*\s+(?:Creek|River|Slough|Lake|Canyon|Hollow|Road|Rd|Lane|"
                   r"Ln|Drive|Dr|Island|Way|Street|St|Avenue|Ave|Highway|Hwy|Bay|Point|Valley)\b\.?")
# the words the selection reads: an incident whose title or narrative holds none of them, and no Animal Waste row, is
# not a candidate
CANDIDATE = re.compile(rf"{MANURE.pattern}|{LIVESTOCK.pattern}|{OPERATION.pattern}|\banimal\s+(?:waste|feces|fecal|"
                       r"excrement|droppings|by[- ]?products?)\b", re.I)
# manure named as equipment ("the manure truck's fuel tank"), not as what was released, is set aside
EQUIPMENT = re.compile(r"\bmanure\s+(?:trucks?|tankers?|spreaders?|haulers?|pumps?|equipment|applicators?|wagons?|"
                       r"trailers?|management\s+plans?)\b|"
                       r"\b(?:dogs?|cats?|feline|canine|pets?)(?:'s|s')?\s+(?:manure|feces|waste|excrement|droppings)\b",
                       re.I)
# record_kind by who speaks in the row: the shared who_speaks over DEQ's title and narrative, both the report as OERS
# took it (module docstring); the agency's own name as the row writes it
AGENCY = ("DEQ",)
KIND_BASIS = {
    "agency": "what DEQ's staff saw, measured or confirmed, in {where}: \"{words}\"",
    "party": "the responsible party's own report, in {where}: \"{words}\"",
    "other": "another person's account, in {where}: \"{words}\"",
    None: "an OERS report DEQ verified, as the layer's name says",
}
WHERE = {"title": "DEQ's title (Name)", "narrative": "DEQ's narrative (Situation)"}
# Two guards after who_speaks (who_decides, module docstring "record_kind"; Missouri's reader guards the same gaps):
# 1. the subject of a verb of finding: a person who is not DEQ's staff (a title and a name, a caller, a neighbour, a
#    citizen, a resident, a complainant and the other shared third-party persons), at the part's head or after its
#    last "that", or named after "by" in a passive finding ("was observed ... by Mr. Example"); a span that names DEQ is
#    DEQ's staff ("Ms. Example of DEQ observed")
NON_STAFF = (rf"(?:(?:the|a|an|one|another)\s+)?(?:[\w-]+\s+)?(?:callers?\b|{S.THIRD_PERSON.pattern})|"
             r"(?:Mr|Mrs|Ms|Miss|Dr)\.?\s+(?-i:[A-Z])[\w'’-]*")
NON_STAFF_HEAD = re.compile(r"^\W*(?:[\d:/]+\s*(?:hrs?|[AP]\.?M\.?)?\s*[-:,]?\s*)?"
                            rf"(?:(?:and|but|then|so|later|also),?\s+)*(?P<who>{NON_STAFF})", re.I)
NON_STAFF_BY = re.compile(rf"\b(?:was|were|been|is|are)\s+(?P<v>{S.FINDING_VERB.pattern})[^.;]{{0,80}}?\bby\s+"
                          rf"(?P<who>{NON_STAFF})", re.I)
THAT = re.compile(r"\bthat\b", re.I)
AGENCY_NAMED = re.compile(r"\b(?:" + "|".join(re.escape(a) for a in AGENCY) + r")\b")
# 2. the farm's own report: the operation (a farm, a dairy, a ranch, a feedlot ...) or one of its people (an employee,
#    the owner, the manager ...) as the one who reports, in a sentence that relays no one ("Example Dairy reported ...",
#    "... is an employee of the pig farm and was instructed to make an OERS report"); a neighbour, an adjacent or nearby
#    owner in those words is no party (Missouri's OTHER_OWNER)
OPERATION_NOUN = r"(?:farms?|dair(?:y|ies)|ranch(?:es)?|feed\s*lots?|CAFOs?|digesters?|facilit(?:y|ies)|operations?)"
FARM_ROLE = (r"(?:employees?|workers?|owners?|operators?|managers?|fore(?:man|men)|herds(?:man|men)|staff|personnel|"
             r"representatives?)")
REPORTS = r"(?:report(?:ed|ing|s)?|self[-\s]?report\w*|called|calling|notified|contacted)"
FARM_REPORT = re.compile(
    rf"\b{FARM_ROLE}\s+(?:of|at|for|with)\s+(?:the|a|an|this|that|their|his|her)\s+(?:[\w'’-]+\s+){{0,2}}?"
    rf"{OPERATION_NOUN}\b[^.;]{{0,80}}?\b{REPORTS}\b|"
    rf"\b(?:the|a|an)\s+(?:[\w'’-]+\s+){{0,2}}?{OPERATION_NOUN}(?:'s|’s)\s+(?:[\w-]+\s+)?{FARM_ROLE}\b"
    rf"[^.;]{{0,80}}?\b{REPORTS}\b|"
    rf"^\W*(?:(?:the|a|an)\s+)?(?:[\w'’&-]+\s+){{0,3}}?{OPERATION_NOUN}\s+(?:(?:has|had|have|also|then|later)\s+)*"
    rf"{REPORTS}\b", re.I)
OTHER_OWNER = re.compile(r"\b(?:neighbou?r\w*|adjacent|nearby|(?:property|land|home)\s*owners?)\b", re.I)
REPORT_DENIED = re.compile(r"\b(?:not|never|no|failed|refused|unable)\b|n't", re.I)
#    and a third-party word that names a person only as the owner of a place, the place the waste ran to ("drains off
#    on to the neighbor's property") or any place in the possessive ("near the neighbor's house"), is no person
#    speaking; a word that names a person by the report itself is
POSSESSIVE = re.compile(r"^(?:'s|’s|'|’)\s")
REPORTER_WORD = re.compile(r"(?:complain|anonymous|witness|tipster|informant|person\s+who)", re.I)
TO_PLACE_BEFORE = re.compile(r"\b(?:on\s*to|into|in\s+to|to|toward|towards|across|over|under|through|entered|entering|"
                             r"enters|reached|reaching|reaches|flooded|flooding|floods|impacted|impacting|impacts|"
                             r"affected|affecting|affects)\s+(?:(?:the|a|an|his|her|their|its|one|two|several|"
                             r"adjoining|adjacent|nearby)\s+)?(?:[\w-]+\s+)?$", re.I)
PLACE_AFTER = re.compile(r"^(?:'s|’s|'|’)?\s+(?:[\w-]+\s+)?(?:propert(?:y|ies)|lands?|yards?|fields?|pastures?|"
                         r"lots?|parcels?|acreage|homes?|houses?|driveways?|wells?|ponds?|ditch(?:es)?|"
                         r"fence(?:\s*lines?)?|gardens?|lawns?|grounds?|farms?|ranch(?:es)?|barns?)\b", re.I)
WATER_MEDIA = {"surface water", "marine water"}
DRAIN_MEDIA = {"storm drain", "catch basin or vault", "storm drain or outfall"}
NO_UNIT = {"", "NULL", "NONE"}

REASONS = LeftOutLabels({
    "air": "a release to the air",
    "carcass": "a dead animal or carcass",
    "processing": "meat processing, blood or fat",
    "milk": "milk, dairy products or a dairy plant's wash water",
    "burning": "burning",
    "human": "septic, sewer or human waste",
    "smell": "manure named only as a smell",
    "pets": "pets",
    "wildlife": "wildlife",
    "none": "no livestock waste named",
})


def clean(v) -> str | None:
    """A served text with runs of white space closed; None for an empty one or the text "NULL" (the sewage reader's
    clean, None for its empty string)."""
    return " ".join(SEWAGE.clean(v).split()) or None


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


def get_json(url: str, params: dict, counter: Requests, clock: Clock, get=None) -> dict:
    """One GET by the shared transport, counted, after the pause; none after RUN_WALL_S."""
    if clock.now() > RUN_WALL_S:
        raise LayerError(f"the run passed its limit of {RUN_WALL_S} seconds: the rest is read at the next run")
    time.sleep(PAUSE_S)
    counter.take()
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=SEWAGE.TIMEOUT,
                 params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise LayerError("the layer answered with a redirect")
        r.raise_for_status()
        return _bounded_json(r)
    finally:
        r.close()


def metadata(counter: Requests, clock: Clock, get=None) -> dict:
    d = get_json(LAYER, {"f": "json"}, counter, clock, get)
    edit = (d.get("editingInfo") or {}).get("lastEditDate")
    if not isinstance(edit, int) or isinstance(edit, bool):
        raise LayerError("the layer's metadata gives no last edit date")
    return {"name": d.get("name"), "hasStaticData": d.get("hasStaticData"), "lastEditDate": edit}


def check_rows(d: dict, what: str) -> list[dict]:
    """The rows (attributes) of an answer; LayerError when a needed field is missing, a row lacks one, has no OERS_No
    or repeats an OBJECTID."""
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
        bad = [n for n in FIGURES if a[n] is not None and (isinstance(a[n], bool) or not isinstance(a[n], (int, float))
                                                            or not math.isfinite(a[n]))]
        bad += [n for n in TEXTS if a[n] is not None and not isinstance(a[n], str)]
        if a["Release_Num"] is not None and (isinstance(a["Release_Num"], bool) or not isinstance(a["Release_Num"], int)):
            bad.append("Release_Num")
        if not good_day(a["Date2"]):
            bad.append("Date2")
        if bad:
            raise LayerError(f"{what} has a row whose {', '.join(bad)} the reader cannot read: a changed layer, not "
                             "read")
        if not clean(a.get("OERS_No")):
            raise LayerError(f"{what} has a row without an OERS_No")
        oid = a.get("OBJECTID")
        if not isinstance(oid, int) or isinstance(oid, bool) or oid in seen:
            raise LayerError(f"{what} repeats an OBJECTID or has none: not read")
        seen.add(oid)
        rows.append(SEWAGE.safe_row(a))
    return rows


def good_day(v) -> bool:
    """Date2 as the layer serves it: empty, a real date "YYYY-MM-DD", or an epoch from 1900 to 2100 (an older form the
    sewage reader also reads)."""
    if v is None:
        return True
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return -2_208_988_800_000 <= v <= 4_102_444_800_000
    if isinstance(v, str) and DAY.fullmatch(v):
        try:
            datetime.strptime(v, "%Y-%m-%d")
            return True
        except ValueError:
            return False
    return False


def read_query(where: str, what: str, counter: Requests, clock: Clock, get=None) -> list[dict]:
    """Every row `where` selects: the count, then pages of the sewage reader's request until the rows equal it."""
    c = get_json(f"{LAYER}/query", {"where": where, "returnCountOnly": "true", "f": "json"}, counter, clock, get)
    count = c.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise LayerError(f"{what} gave no count")
    rows: list[dict] = []
    while len(rows) < count:
        page = check_rows(get_json(f"{LAYER}/query", SEWAGE.query_params(where, len(rows)), counter, clock, get),
                          f"{what}'s rows")
        if not page:
            raise LayerError(f"{what} answered no row at {len(rows)} of {count}: a short answer")
        rows += page
    if len(rows) != count or len({r["OBJECTID"] for r in rows}) != count:
        raise LayerError(f"{what} answered {len(rows)} rows where it counts {count}: not read")
    return rows


def text_query_row(r: dict) -> bool:
    """A row the text query of the measurement selects: another material, and a TEXT_WORDS word in Name or
    Situation (counted in meta; the reader's own selection reads every row)."""
    t = f'{r.get("Name") or ""} {r.get("Situation") or ""}'.upper()
    return clean(r.get("Material")) != "Animal Waste" and any(w in t for w in TEXT_WORDS)


def candidates(rows: list[dict], total: int) -> dict:
    """{counts, rows}: every row of each incident with an Animal Waste row, a row whose title or narrative holds a word
    the selection reads (CANDIDATE), or that the classification keeps (classify, run on every incident, so no kept
    incident is lost to the word list); the classification decides among them."""
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(clean(r["OERS_No"]), []).append(r)
    keep = {no for no, rs in by.items()
            if any(clean(r.get("Material")) == "Animal Waste"
                   or CANDIDATE.search(f'{r.get("Name") or ""} {r.get("Situation") or ""}') for r in rs)
            or classify(rs)[0]}
    out = [r for r in rows if clean(r["OERS_No"]) in keep]
    return {"counts": {"layer_rows": total, "animal_waste": sum(1 for r in rows if clean(r.get("Material")) ==
                                                                  "Animal Waste"),
                       "text_query_rows": sum(1 for r in rows if text_query_row(r)), "candidate_incidents": len(keep),
                       "candidate_rows": len(out)}, "rows": out}


def read_layer(counter: Requests, clock: Clock, get=None) -> dict:
    """{counts, rows}: the whole layer read (its count, then every page), its candidate incidents kept (candidates)."""
    rows = read_query(WHOLE, "the layer", counter, clock, get)
    if not rows:
        raise LayerError("the layer answered no row: not read")
    return candidates(rows, len(rows))


def saved_answer(path: str) -> dict:
    """A read from a saved rows answer (the service's JSON), taken as the whole layer."""
    rows = check_rows(json.loads(Path(path).read_text(encoding="utf-8")), f"saved answer {Path(path).name}")
    return candidates(rows, len(rows))


# ---------------------------------------------------------------- the state

def fold(state: dict, read: dict, at: str, edit) -> None:
    """Merge a whole read into state (rows grouped by OERS_No); LayerError, before anything is folded, when it holds no
    row or fewer than SHORT_SHARE of the last good read's incidents or of the saved incidents still listed."""
    by: dict[str, list] = {}
    for r in sorted(read["rows"], key=lambda x: x["OBJECTID"]):
        by.setdefault(clean(r["OERS_No"]), []).append(r)
    saved = state.setdefault("incidents", {})
    listed = [k for k, x in saved.items() if not x.get("gone_at")]
    last = (state.get("layer") or {}).get("incidents") or 0
    if not by:
        raise LayerError("the layer answered no row: the saved incidents stay")
    total, was = read["counts"].get("layer_rows") or 0, (state.get("layer") or {}).get("layer_rows") or 0
    if total < SHORT_SHARE * was:
        raise LayerError(f"the layer holds {total} rows where the last read held {was}: a short answer, the saved "
                         "incidents stay")
    if len(by) < SHORT_SHARE * last or len(by) < SHORT_SHARE * len(listed):
        raise LayerError(f"the layer holds {len(by)} incidents where {max(last, len(listed))} are saved: a short "
                         "answer, the saved incidents stay")
    for k, rows in by.items():
        x = saved.setdefault(k, {"first_seen_at": at})
        x["rows"] = rows
        x["last_seen_at"] = at
        x.pop("gone_at", None)
    for k, x in saved.items():
        if k not in by and not x.get("gone_at"):
            x["gone_at"] = at
    t = state.setdefault("layer", {})
    t.pop("last_failure", None)
    t.update(read_at=at, counts=read["counts"], incidents=len(by), last_edit_ms=edit, read_version=READ_VERSION)
    t["layer_rows"] = read["counts"].get("layer_rows")


# ---------------------------------------------------------------- the record's rules

def texts_of(rows: list[dict]) -> tuple[str, str]:
    """(the incident's titles, its narratives), each distinct value once, in row order."""
    names = list(dict.fromkeys(n for n in (clean(r.get("Name")) for r in rows) if n))
    sits = list(dict.fromkeys(s for s in (clean(r.get("Situation")) for r in rows) if s))
    return ". ".join(names), " ".join(sits)


def _counted(rx: re.Pattern, text: str, place: bool = True) -> list[str]:
    """The matches of rx in text that the text neither denies nor (with place) names as part of a place."""
    masked = PLACE.sub(lambda m: " " * len(m.group(0)), text) if place else text
    out = []
    for m in rx.finditer(masked):
        if DENIED.search(masked[:m.start()]) or DENIED_AFTER.match(masked[m.end():]):
            continue
        out.append(m.group(0))
    return out


def classify(rows: list[dict]) -> tuple[bool, str, str]:
    """(kept, reason key or "kept", basis) of an incident by the module docstring's rules."""
    name, sit = texts_of(rows)
    full = f"{name}. {sit}"
    text = BURNING.sub(" ", SMELL.sub(" ", full))
    media = [m.strip().lower() for r in rows for m in str(clean(r.get("MediaAffected")) or "").split(",") if m.strip()]
    waters = [w for r in rows for w in SEWAGE.waterway(r.get("Affected_Waterway"))[0]]
    if media and all(m == "air" for m in media) and not waters:
        return False, "air", "every row's media affected is Air"
    # manure named as equipment or a plan, and a pet's waste, are set aside on every path that keeps an incident
    text = EQUIPMENT.sub(lambda x: " " * len(x.group(0)), text)
    said = _counted(MANURE, text, place=False)
    if said:
        return True, "kept", f'the text names "{said[0]}"'
    if PLANT.search(text):
        return False, "milk", f'the text names "{PLANT.search(text).group(0)}"'
    waste = [p for _, p in S.animal_phrases(text) if WASTE_TAIL.search(p)
             and _counted(re.compile(re.escape(p), re.I), text, place=False)]
    if waste:
        return True, "kept", f'the text names "{waste[0]}"'
    for key, rx in (("carcass", CARCASS), ("processing", PROCESSING), ("milk", MILK)):
        if rx.search(text):
            return False, key, f'the text names "{rx.search(text).group(0)}"'
    if BURNING.search(full):
        return False, "burning", f'the text names "{BURNING.search(full).group(0)}"'
    if HUMAN.search(text):
        return False, "human", f'the text names "{HUMAN.search(text).group(0)}"'
    animals = _counted(LIVESTOCK, text)
    if not animals:
        # a pet's or a wild animal's waste is theirs, whatever farm the text names ("Dog feces from the farm")
        for key, rx in (("pets", PETS), ("wildlife", WILDLIFE)):
            said = _counted(rx, text)
            if said:
                return False, key, f'the text names "{said[0]}"'
    generic = _counted(GENERIC, text, place=False)
    if generic:
        ops = _counted(OPERATION, text) + [f'Source: {clean(r.get("Source"))}' for r in rows
                                           if (clean(r.get("Source")) or "").lower() == "farm"]
        if animals or ops:
            return True, "kept", f'the text names "{generic[0]}" with "{(animals or ops)[0]}"'
    runoff = _counted(GENERIC_ANIMAL, text, place=False)
    if runoff and animals:
        return True, "kept", f'the text names "{runoff[0]}" with "{animals[0]}"'
    near = _counted(WASTE_NEAR, text)
    if near:
        return True, "kept", f'the text names "{near[0]}"'
    if SMELL.search(full):
        return False, "smell", f'the text names "{SMELL.search(full).group(0)}"'
    for key, rx in (("pets", PETS), ("wildlife", WILDLIFE)):
        said = _counted(rx, text)
        if said:
            return False, key, f'the text names "{said[0]}"'
    return False, "none", "the text names no livestock waste"


def _parts(texts: list[str]) -> list[str]:
    """The parts of the texts as the shared staff_finding cuts them (clauses, then relayed_parts of each)."""
    return [x for t in texts for c in S.clauses(t or "") for x, _ in S.relayed_parts(c)]


def non_staff_finding(part: str) -> str | None:
    """Guard 1 (NON_STAFF): the words of a part in which a person who is not DEQ's staff saw or found the waste or a
    release ("Mr. Example observed a hose running from the dairy to the creek"), or None."""
    m = S.FINDING_VERB.search(part)
    if not m or not (S.WASTE_NAMED.search(part) or S.RELEASE_NAMED.search(part)):
        return None
    head = part[:m.start()]
    heads = [head] + [head[t.end():] for t in THAT.finditer(head)][-1:]
    for h in heads:
        s = NON_STAFF_HEAD.match(h)
        if s and not AGENCY_NAMED.search(h):
            return f"{h[s.start('who'):].strip()} {m.group(0)}"
    b = NON_STAFF_BY.search(part)
    return part[b.start("v"):b.end()] if b else None


def _non_staff_in(parts: list[str]) -> list[str]:
    """The parts that are a non-staff person's finding (non_staff_finding), and a bare verb of finding that continues
    one ("The caller I spoke with observed manure in the ditch and noted manure entering Oak Creek")."""
    out, carried = [], False
    for x in parts:
        carried = bool(non_staff_finding(x)) or (carried and bool(S.FINDING_VERB.match(x.strip())))
        if carried:
            out.append(x)
    return out


def farm_report(texts: list[str]) -> str | None:
    """Guard 2 (FARM_REPORT): the words in which the farm or one of its people reports, in a sentence that relays no
    one and names no neighbour or other person before them, the report not denied; or None."""
    for t in texts:
        for c in S.clauses(t or ""):
            m = FARM_REPORT.search(c)
            if not m or S.RELAYED.search(c) or REPORT_DENIED.search(m.group(0)):
                continue
            if OTHER_OWNER.search(c[max(0, m.start() - 40):m.end()]) or \
                    re.search(rf"\bcallers?\b|{S.OTHER_ACCOUNT.pattern}", c[:m.start()], re.I):
                continue
            return m.group(0).strip()
    return None


def third_party(text: str) -> str | None:
    """The first of the shared third-party words (OTHER_ACCOUNT) in a text that is a person speaking. A word that
    names a person only as the owner of a place is passed over: the place the waste ran to ("drains off on to the
    neighbor's property"), or any place in the possessive ("near the neighbor's house", "past a resident's home"); a
    word that names a person by the report itself (a complainant, an anonymous caller, a witness) is never passed
    over."""
    for m in S.OTHER_ACCOUNT.finditer(text or ""):
        after = text[m.end():]
        if PLACE_AFTER.match(after) and not REPORTER_WORD.match(m.group(0)) and \
                (POSSESSIVE.match(after) or TO_PLACE_BEFORE.search(text[:m.start()])):
            continue
        return m.group(0)
    return None


def _without(text: str, parts: list[str]) -> str:
    for x in parts:
        text = text.replace(x, "", 1)
    return text


def who_decides(rows: list[dict]) -> tuple[str | None, list[str]]:
    """(case, words) of the row: the shared who_speaks with no text of DEQ's own and DEQ's title and narrative as the
    account, the title first, then the two guards (module docstring "record_kind"):
    - "agency": the parts DEQ's staff finding rests on, less those whose finder is a person who is not DEQ's staff;
      with none left, the shared rules again without those parts;
    - the farm's own report (farm_report) makes "party" where the shared rules give "other" or None;
    - "other" needs a third-party word that is a person speaking (third_party);
    - with None, a non-staff person's finding in the row makes "other".
    words: what decided, each piece as the row writes it."""
    name, sit = texts_of(rows)
    texts = [t for t in (name, sit) if t]
    case, words = S.who_speaks([], texts, AGENCY)
    refused: list[str] = []
    while case == "agency":
        found = [x for x in _parts(texts) if x in words]
        bad = [x for x in _non_staff_in(_parts(texts)) if x in found]
        if not found or len(bad) < len(found):
            return "agency", [x for x in found if x not in bad] or [words]
        refused += [w for w in map(non_staff_finding, bad) if w]
        rest = [_without(t, bad) for t in texts]
        if rest == texts:
            case, words = None, None
            break
        texts = rest
        case, words = S.who_speaks([], texts, AGENCY)
    if case == "party":
        return case, [words]
    party = farm_report(texts)
    if party:
        return "party", [party]
    if case == "other":
        word = next((w for w in map(third_party, texts) if w), None)
        if word:
            return "other", [word]
    seen = refused or [w for w in map(non_staff_finding, _non_staff_in(_parts(texts))) if w]
    return ("other", seen[:1]) if seen else (None, [])


def _in_title(name: str, words: list[str]) -> bool:
    """Whether the deciding words stand in DEQ's title as words (never inside a longer word: "Resident" is not in
    "Residential spill")."""
    return bool(name) and bool(words) and all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", name) for w in words)


def kind_of(rows: list[dict]) -> tuple[str, str]:
    """(record_kind, basis) by who speaks in the row (who_speaks; module docstring). A complaint DEQ's title names
    quotes the title whole."""
    name, _ = texts_of(rows)
    case, words = who_decides(rows)
    kind = "complaint" if case == "other" else "agency_record"
    if case is None:
        return kind, KIND_BASIS[None]
    if _in_title(name, words):
        if case == "other":
            return kind, f'DEQ\'s title (Name): "{name}"'
        return kind, KIND_BASIS[case].format(where=WHERE["title"], words=". ".join(words))
    return kind, KIND_BASIS[case].format(where=WHERE["narrative"], words=". ".join(words))


def _other_parts(parts: list[str]) -> list[str]:
    """The parts that give another person's account: a third-party word that is a person speaking, or a non-staff
    person's finding."""
    return [x for x in parts if third_party(x)] + [x for x in _non_staff_in(parts) if not third_party(x)]


def _own_words(text: str, pieces: list[str]) -> str:
    """The text with another person's account taken out, each kept part read as a sentence of its own (the shared
    own_texts): a part that relays another's words (relayed_parts) goes, and so does every part of another person's
    account (_other_parts), except a part that holds the words that made the record the agency's (pieces: the party's
    own report is told as its report)."""
    parts = S.relayed_parts(text)
    other = set(_other_parts([x for x, _ in parts]))
    kept = [x for x, r in parts if any(p in x or x in p for p in pieces) or (x not in other and not r)]
    return " ".join(x if re.search(r"[.;?!:]$", x) else x + "." for x in kept)


def another_account(rows: list[dict]) -> bool:
    """Whether DEQ's title or narrative holds another person's account (_other_parts): an agency record's water is
    then read on DEQ's narrative with that account taken out (water_answer)."""
    return any(third_party(t) for t in texts_of(rows) if t) or bool(_non_staff_in(_parts(list(texts_of(rows)))))


def farm_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if clean(r.get("Material")) == "Animal Waste"]


# the materials that name no substance of their own: in an incident with no Animal Waste row, whose narrative names the
# livestock waste, such a row's amount is the waste's ("Other", "600 gallons of horse waste spilled")
UNNAMED_MATERIALS = {"other", "unknown", "sewage", "wastewater (non-sewage)", "biological material", "solid waste"}


def quantity_rows(rows: list[dict]) -> list[dict]:
    """The rows whose amounts are the farm waste's: the Animal Waste rows, else the rows of an unnamed material."""
    return farm_rows(rows) or [r for r in rows if (clean(r.get("Material")) or "").lower() in UNNAMED_MATERIALS
                               or not clean(r.get("Material"))]


def water_answer(rows: list[dict], kind: str, others: bool = False) -> dict:
    """{answer, words, hedged_words, drain_words, waterbody_text, basis} (module docstring). others: the row holds
    another person's account (another_account): an agency record is then read on DEQ's narrative with that account
    taken out (the shared log_account, unless its account holds the words that made the record the agency's; then the
    parts of another person's account, _other_parts, a part that holds those words kept; then the shared
    water_reached), and the fields filled on that call decide nothing."""
    fr = farm_rows(rows) or rows
    media_said, name_said = None, None
    filled = any(clean(r.get(k)) for r in fr for k in ("MediaAffected", "Affected_Waterway"))
    for r in fr:
        media = [m.strip().lower() for m in str(clean(r.get("MediaAffected")) or "").split(",") if m.strip()]
        if any(m in WATER_MEDIA for m in media) and not media_said:
            media_said = f'MediaAffected: "{clean(r.get("MediaAffected"))}"'
        if SEWAGE.waterway(r.get("Affected_Waterway"))[0] and not name_said:
            name_said = f'Affected_Waterway: "{clean(r.get("Affected_Waterway"))}"'
    if kind != "agency_record":
        return {"answer": "not stated", "words": None, "waterbody_text": None,
                "basis": "a complaint: the caller's account is kept and not read for an answer"}
    _, sit = texts_of(rows)
    texts = [sit] if sit else []
    if others:
        log = S.log_account(texts, []) if texts else {"account": [], "texts": []}
        pieces = who_decides(rows)[1]
        if not any(p in a for a in log["account"] for p in pieces):
            texts = log["texts"]
        texts = [t for t in (_own_words(t, pieces) for t in texts) if t]
        w = S.water_reached([], texts) if texts else {"answer": "not stated", "words": None, "waterbody_text": None}
        out = dict(w)
        if texts and w["answer"] != "no":
            norm = [S.normalise_caps(t) for t in texts]
            sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
            out["drain_words"] = S._restore(S.drain_entered(norm), sentences)
        out["basis"] = "DEQ's narrative (Situation), with another person's account set aside"
        if filled:
            out["basis"] += "; the media affected and the water named are not read on such a record"
        return out
    said = media_said or name_said
    w = S.water_reached([], texts) if texts else {"answer": "not stated", "words": None, "waterbody_text": None}
    out = dict(w)
    if said:
        # the field decides first: surface water in the media, or a water named, is a yes whatever the narrative says;
        # the narrative's words that the waste entered a drain are kept as with any other answer
        out = {"answer": "yes", "words": said, "waterbody_text": w.get("waterbody_text"),
               "basis": "the media affected (MediaAffected) or the water named (Affected_Waterway)"}
        if w["answer"] != "yes" and (w.get("words") or w.get("hedged_words")):
            out["hedged_words"] = w.get("words") or w.get("hedged_words")
        if texts:
            norm = [S.normalise_caps(t) for t in texts]
            sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
            out["drain_words"] = S._restore(S.drain_entered(norm), sentences)
        return out
    if texts and w["answer"] != "no":
        norm = [S.normalise_caps(t) for t in texts]
        sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
        out["drain_words"] = S._restore(S.drain_entered(norm), sentences)
    if w["answer"] == "not stated" and not out.get("drain_words"):
        drains = [f'MediaAffected: "{clean(r.get("MediaAffected"))}"' for r in fr
                  if any(m.strip().lower() in DRAIN_MEDIA for m in str(clean(r.get("MediaAffected")) or "").split(","))]
        if drains:
            out["drain_words"] = drains[0]
    out["basis"] = ("DEQ's narrative (Situation), by the shared clause rules; the media affected name no water" if texts
                    else "the media affected name no water and the narrative is empty")
    return out


def quantity(rows: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the farm rows (module docstring)."""
    got = []
    for r in quantity_rows(rows):
        q, unit = r.get("Quantity_Released"), clean(r.get("UOM")) or ""
        if (clean(r.get("Quantity_Unknown")) or "").lower() == "yes" or not isinstance(q, (int, float)) \
                or isinstance(q, bool) or q <= 0 or unit.upper() in NO_UNIT:
            continue
        got.append((r, Decimal(repr(float(q))), unit))
    if not got:
        return {}
    def fmt(d: Decimal) -> str:
        return format(d.to_integral_value(), "f") if d == d.to_integral_value() else format(d.normalize(), "f")
    out = {"quantity_as_written": "; ".join(f"{fmt(d)} {u}" for _, d, u in got)}
    gal = [r.get("Q_released_gal") for r, _, _ in got]
    if all(isinstance(g, (int, float)) and not isinstance(g, bool) and g > 0 for g in gal):
        total = sum(Decimal(repr(float(g))) for g in gal)
        whole = total == total.to_integral_value()
        out["volume_gal"] = int(total) if whole else float(total)
        if all(u.lower() in ("gallons", "gallon", "gal") for _, _, u in got):
            n = f"{int(total):,}" if whole else f"{total.normalize():,f}"
            out["volume_text"] = f"{n} {'gallon' if total == 1 else 'gallons'}"
        else:
            out["volume_text"] = out["quantity_as_written"]
    return out


@functools.lru_cache(maxsize=1)
def _oregon():
    """Oregon's outline: the union of its counties' Census outlines (data/reference/or-counties.json, the file
    pipeline/zones.py reads for Malheur County), or None when it cannot be read."""
    try:
        from shapely.geometry import shape
        from shapely.ops import unary_union
        doc = json.loads((Path(__file__).resolve().parents[2] / "data" / "reference" / "or-counties.json").read_text())
        return unary_union([shape(c["geometry"]) for c in doc["counties"]])
    except (OSError, ValueError, KeyError, ImportError):
        return None


def inside_oregon(lat: float, lon: float) -> bool:
    """Whether the point lies in Oregon's outline; False when the outline cannot be read (no point is used then)."""
    g = _oregon()
    if g is None or not (math.isfinite(lat) and math.isfinite(lon)):
        return False
    from shapely.geometry import Point
    return bool(g.covers(Point(lon, lat)))


def point(a: dict) -> tuple[float | None, float | None, list | None]:
    """DEQ's Lat_DD and Lon_DD as given; 0, 0, a point outside Oregon and the sewage reader's BAD_POINTS are none."""
    lat, lon = a.get("Lat_DD"), a.get("Lon_DD")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon)):
        return None, None, None
    if (lat == 0 and lon == 0) or not inside_oregon(float(lat), float(lon)) \
            or clean(a.get("OERS_No")) in SEWAGE.BAD_POINTS:
        return None, None, [lat, lon]
    return float(lat), float(lon), None


def record_url(no: str) -> str:
    where = quote("OERS_No='" + no.replace("'", "''") + "'", safe="")
    return f"{LAYER}/query?where={where}&outFields=*&f=html"


def record(no: str, saved: dict, at: str, sewer: set | frozenset = frozenset()) -> tuple[dict | None, str | None]:
    """(the farm_release record of a saved incident, None) or (None, the reason key it is left out). sewer: the sewage
    reader's event ids."""
    rows = saved.get("rows") or []
    kept, why, basis = classify(rows)
    if not kept:
        return None, why
    kind, kind_basis = kind_of(rows)
    others = kind == "agency_record" and another_account(rows)
    w = water_answer(rows, kind, others)
    fr = farm_rows(rows)
    first = (fr or rows)[0]
    zone = SEWAGE.zone_of(first)
    reported, prec = SEWAGE.times(first, ZoneInfo(zone))
    secs = re.match(r"^\s*([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)\s*$", clean(first.get("Time")) or "")
    secs = secs if prec == "minute" else None
    q = quantity(rows)
    name, sit = texts_of(rows)
    written = list(dict.fromkeys(clean(r.get("Material")) for r in fr)) if fr else \
        list(dict.fromkeys(m.group(0) for m in MANURE.finditer(BURNING.sub(" ", SMELL.sub(" ", f"{name}. {sit}")))))
    materials = list(dict.fromkeys(m for m in (clean(r.get("Material")) for r in fr + [r for r in rows if r not in fr])
                                   if m))
    # the shared rule reads its texts in order: the title as its "incident statement", the narrative as a "staff note"
    animal, animal_basis = S.animal_of("; ".join(x for x in written if x), None, None, [name or "", sit or ""])
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the material (Material)", 1)
                        .replace("the incident statement", "DEQ's title (Name)", 1)
                        .replace("a staff note", "DEQ's narrative (Situation)", 1))
    farm = {"record_kind": kind, "material_as_written": "; ".join(x for x in written if x) or None, "animal": animal,
            "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no" and kind == "agency_record":
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    cause = clean(first.get("Cause"))
    if cause:
        farm["cause_as_written"] = cause
    waters, place = [], None
    for r in ([] if others else fr or rows):                # a water named on another person's account names none
        ws, pl = SEWAGE.waterway(r.get("Affected_Waterway"))
        waters += [x for x in ws if x not in waters]
        place = place or pl
    water = "; ".join(waters) or (w.get("waterbody_text") if kind == "agency_record" else None)
    lat, lon, rejected = point(first)
    raw = {"oers_no": no, "state": "OR", "name": name or None, "situation": sit or None,
           "county": clean(first.get("County")), "city": clean(first.get("City")), "region": clean(first.get("Region")),
           "address": clean(first.get("Address")), "media_affected": [clean(r.get("MediaAffected")) for r in rows],
           "affected_waterway": clean(first.get("Affected_Waterway")), "rows": rows,
           "selection_basis": basis, "record_kind_basis": kind_basis, "water_basis": w["basis"],
           "water_name_basis": ("Affected_Waterway" if waters else "the waters DEQ's narrative says were reached, by "
                                "the shared clause rules" if water else None),
           "time_zone": zone, "time_note": TIME_NOTE,
           "date_basis": ("Date2 and Time, the date and time of the report to OERS; DEQ's archive gives no start and no "
                          "end of a release"),
           "point_basis": ("DEQ's Lat_DD and Lon_DD as given" if lat is not None else
                           "DEQ's archive gives no usable point for this incident"),
           "limits": LIMITS, "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at}
    if place:
        raw["waterway_place"] = place
    if reported and secs and int(secs.group(3)):
        raw["times_to_the_second"] = {"reported": f"{reported[:16]}:{secs.group(3)}{reported[19:]}"}
    if not fr:
        raw["material_basis"] = ("no row's Material is Animal Waste: the narrative names the farm waste, and the rows' "
                                 "amounts are those of their own materials")
    if rejected is not None:
        raw["_coords_rejected"] = rejected
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'DEQ\'s narrative says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    dup = None
    want = f"{SEWAGE.SOURCE_ID}:{no}"
    if any(clean(r.get("Material")) == "Sewage" for r in rows) and want in sewer:
        dup = want
        raw["duplicate_basis"] = ("DEQ's material for a row of this incident is Sewage; the sewage reader of the same "
                                  "archive publishes it under the same incident number")
    return event(source_id=SOURCE_ID, source_record_id=no, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=None, ended_at=None, time_precision=prec, reported_at=reported, published_at=None,
                 source_updated_at=None, fetched_at=saved.get("last_seen_at") or at, material="; ".join(materials) or None,
                 volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag="estimated" if q.get("quantity_as_written") else "unknown", authority=AUTHORITY,
                 advice_text=None, source_url=record_url(no), raw=raw,
                 parse_error=None if reported else "no report date", farm=farm, duplicate_of=dup), None


SEWAGE_UNUSABLE = ("sewage events file: could not be used, so no incident is marked as the duplicate of a sewage "
                   "record")


def sewage_ids(path: Path) -> set | None:
    """The event ids of the sewage reader's events file, or None when it is missing, cannot be read or is not an
    object whose records are a list of objects that each carry an event id."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    recs = doc.get("records") if isinstance(doc, dict) else None
    if not isinstance(recs, list) or not all(isinstance(r, dict) and isinstance(r.get("event_id"), str)
                                             and r["event_id"] for r in recs):
        return None
    return {r["event_id"] for r in recs}


def records(state: dict, at: str, sewer: set | frozenset = frozenset()) -> tuple[list[dict], dict]:
    """(records, left-out counts by reason) of every saved incident, newest report first."""
    out, left = [], {}
    for no, saved in sorted((state.get("incidents") or {}).items()):
        r, why = record(no, saved, at, sewer)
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
    sewage_path = Path(_arg(argv, "--sewage-events") or EVENTS_DIR / f"{SEWAGE.SOURCE_ID}.json")
    saved_file = _arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    info = state.setdefault("layer", {})
    counter, errors, note, read, clock = Requests(None), [], "not due", None, clock or Clock()
    try:
        if saved_file:
            read, edit = saved_answer(saved_file), info.get("last_edit_ms")
            fold(state, read, at, edit)
            note = f"read: {len(read['rows'])} rows from a saved answer"
        elif not info.get("read_at") or _hours_since(info.get("checked_at"), at) >= METADATA_EVERY_H \
                or int(info.get("read_version") or 0) < READ_VERSION:
            info["checked_at"] = at
            lmeta = metadata(counter, clock, get)
            info["metadata"] = lmeta
            same = info.get("read_at") and info.get("last_edit_ms") == lmeta["lastEditDate"] \
                and int(info.get("read_version") or 0) >= READ_VERSION
            if same:
                note = "unchanged since the last read: metadata only"
            else:
                read = read_layer(counter, clock, get)
                fold(state, read, at, lmeta["lastEditDate"])
                note = f"read: {len(read['rows'])} rows of {state['layer']['incidents']} incidents"
    except (requests.RequestException, ValueError, OSError) as e:
        read, note = None, "failed"
        errors.append(f"layer: {error_text(e)}")
        info["last_failure"] = {"at": at, "reason": error_text(e)}
    if read and not saved_file:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "counts": read["counts"],
                                                             "rows": read["rows"]}, ensure_ascii=False))
    write_json(state_path, state)
    sewer = sewage_ids(sewage_path)
    if sewer is None:
        errors.append(SEWAGE_UNUSABLE)
    recs, left = records(state, at, sewer or set())
    fail = (state.get("layer") or {}).get("last_failure")
    if fail and not any(e.startswith("layer:") for e in errors):
        errors.append(f"layer: last read failed at {fail.get('at')}: {fail.get('reason')}")
    edit = (state.get("layer") or {}).get("last_edit_ms")
    by_year: dict = {}
    for r in recs:
        y = (r["reported_at"] or "")[:4]
        by_year[y] = by_year.get(y, 0) + 1
    kinds = [r["farm"]["record_kind"] for r in recs]
    meta = {"registry_ids": [SOURCE_ID], "layer": LAYER, "limits": LIMITS, "requests": counter.made,
            "run_limit_s": RUN_WALL_S, "layer_read": {"note": note, **(state.get("layer") or {})},
            "frozen": edit in (None, SEWAGE.FROZEN_EDIT_MS),
            "layer_last_edit": (datetime.fromtimestamp(edit / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                                if isinstance(edit, int) else None),
            "incidents_saved": len(state.get("incidents") or {}), "records": len(recs),
            "agency_records": kinds.count("agency_record"), "complaints": kinds.count("complaint"),
            "by_year": dict(sorted(by_year.items())), "left_out": left,
            "duplicates_of_sewage_records": sum(1 for r in recs if r.get("duplicate_of")),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "credit": ("Oregon Department of Environmental Quality, spills reported to OERS and verified by DEQ, 2013 to "
                       "March 27, 2025"),
            "time_reading": "Date2 and Time in Oregon's clock (Mountain time in northern Malheur County)",
            "errors": errors[:10],
            "cadence": (f"the metadata once in {METADATA_EVERY_H} hours (1 request); the rows only when DEQ edits the "
                        "layer (10 requests)")}
    if not state.get("incidents"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no layer read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: layer {note}; {len(recs)} records ({kinds.count('complaint')} complaints), "
          f"{sum(left.values())} incidents left out; {counter.made} requests")
    return 0 if state.get("incidents") else 1


if __name__ == "__main__":
    sys.exit(main())
