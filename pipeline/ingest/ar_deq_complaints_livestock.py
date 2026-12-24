"""Complaints to the Arkansas Division of Environmental Quality (DEQ) that allege livestock waste at a water, as farm
waste complaints -> data/build/events/ar-deq-complaints-livestock.json.

Source (registry ar-deq-complaints-livestock; public, no sign-in, no key)
  DEQ's SEEK complaints search, https://adeq.state.ar.us/complaints/searches/ ("complaints submitted on or after
  October 23rd, 2024, will be viewable in this search"; its first complaint was received 2024-10-22). The page shows
  the complaints through its own data service, SERVICE, which the page's configuration (api-report.js, report
  "api/seek/complaint/complaint") and its script name: GET SERVICE?top=<n>&skip=<n>&sortby=submRcvdDate,desc, the
  page's own default order (received day, newest first). The page's browser sends the Origin and Referer of the page
  (HEADERS); the reader sends the same and nothing else of note. The answer is JSON {"count": N, "data": [row, ...]},
  one row per complaint with ten fields (FIELDS): datasetId, siteSiteurl (a link to DEQ's internal site page, which
  opens nothing for the public: raw only), siteComplaintType (one or more of the search's media, comma-joined, as
  "Water Pollution Complaint"), siteSiteCnty (the county), siteSiteAddr (the site's address as the complainant gave
  it), submSubmRefNum (COMPLAINT-NNNNN, stable), submRefFormTypeDescr ("Complaint" on every row), submStatus
  ("Completed" on every row), submRcvdDate (the received day, midnight with the day's Central offset) and
  submCmplntDescr (the complainant's description as submitted, at times as entered by DEQ staff on the complainant's
  behalf or relayed from the National Response Center). No point, no water field, no operation field, no outcome, no
  release date and no quantity. Measured 2026-12-23: 3,594 complaints received 2024-10-22 to 2026-12-22, 987 of them
  of a type that includes Water Pollution.

What a row is
  A complaint someone submitted to DEQ. The service holds complaints only, and "Completed" says nothing of what DEQ
  found. So every record is a complaint (farm.record_kind "complaint"): listed as the search gives it, never coloured
  and never traced (build/status.py farm_complaint). farm.water_reached is "not stated" on every record and no water
  name is taken: the text that names a water is the complainant's.

Requests (each counted in meta.requests; PAUSE_S between two; a whole read stops, failed, after WALL_S seconds)
  - A daily read, once in DAILY_H hours (counted from each attempt): the newest PAGE rows, then the next page, until a
    page holds a complaint received before the newest received day already saved (most days one call, at most
    DAILY_PAGES). It adds and updates complaints and marks none as gone.
  - A whole read, once in WHOLE_H hours (counted from its last success, tried at most once in DAILY_H hours), and on
    the first run: every page from skip 0 to the service's own count (36 calls for 3,594 complaints, about 3 MB, about
    a minute), as many calls as the count needs, within WALL_S (25 minutes; a read cut by it fails and is tried
    again at the next run). It replaces the daily read in a run it is due.
  Every call is one direct GET (http_get: requests, never the shared transport, which reads a body whole before the
  reader sees it and asks a refused request again by other routes), with no redirect followed and its body held to
  MAX_BYTES while it is received. A daily read that reaches DAILY_PAGES before the saved days advances nothing and
  makes the next run a whole read.

Failed reads (the saved complaints stay; meta.errors, state service.last_failure; the feed's health is false)
  A read fails, and nothing of it is folded, when a call fails, is refused or answers a redirect (the transport's own
  word is kept: a refusal is not worked around, and nothing asks for a key, a sign-in or a bot check); when an answer
  passes MAX_BYTES, is not JSON, is not an object with a whole-number count and a list of rows, or holds more rows than
  were asked for; when a row lacks one of FIELDS, holds a field that is not text, has no COMPLAINT-NNNNN reference
  number or no received day the reader can read; when a page repeats a reference number another page of the same read
  gave; when a page before the last of a whole read holds fewer rows than were asked for; when a whole read's pages give
  different counts, or its distinct complaints differ from the service's count; and when a count is fewer than
  SHORT_SHARE (nine tenths) of the last whole read's or of the saved complaints still listed. A failed read stays in
  every run's output until a read succeeds. A complaint a good whole read no longer holds keeps its record:
  raw.no_longer_listed_since (the day of the first whole read without it) and raw.last_seen_in_source.
  A field a saved complaint held and a later read gives empty, or a description given as the first part only of the
  saved one (a cut copy), keeps the saved value, named in raw.fields_from_an_earlier_read with the day it was read. A
  saved complaint is updated by every read that holds it, whatever its type now says (a type corrected to another
  medium withdraws it: counted, no longer published). A received day is read only with an offset of at most 14 hours
  in quarter hours.

Saved
  Every complaint of a type that includes "Water Pollution" (state complaints, keyed on the reference number), with
  the newest received day of any type, so a complaint whose text DEQ later changes is selected again at each run.
  The other types are counted by the last whole read only.

Selection (fixed rules on the type and the text, never a model; select)
  1. The complaint's type includes "Water Pollution" (TYPE_WATER).
  2. The complainant's description names livestock waste as what is at or moving toward a water. The description is
     cut into sentences by the shared sentence cutter (ingest/ia_dnr_focomp_spills.py clauses). A complaint is kept
     when one sentence is at a water (at_water: it names a water, WATER: a creek, river, stream, lake, pond, spring,
     well, well water, ground water, a water table, a bayou, a watershed, a ditch, a drain, a gully, a culvert, a creek
     or stream bed, a named water; with a word of movement or place, MOVE: runoff, drains, washes, flows, goes, seeps,
     leaks, dumps, into, toward, next to, beside, near, along ..., or "in" within three words before the water,
     "Manure is in the creek"; and no denial before the water, DENIAL: "Manure did not reach the creek", "No manure
     entered the ditch") and that sentence or another of the description names livestock waste (waste_words: the
     complainants often name the waste first and the water later, "This waste is leaking ... into Buffalo River
     Watershed" four sentences after the litter). A sentence at a water that names another material (OTHER_MATERIAL: diesel, oil, sediment, trash,
     sewage ...) links only to livestock waste in its own sentence ("Manure is stored indoors. A diesel spill flows
     into the creek" is not kept), and an operation's release word in a sentence that names another material is no
     livestock waste ("A hog farm leaks diesel into the creek"). The livestock waste words:
       - manure, in the complainants' spellings ("manure", "manuer");
       - an animal's waste, feces, droppings, litter or effluent ("chicken waste", "swine waste", "animal waste",
         "turkey litter", "cow manure", "poultry waste");
       - litter in a description that names poultry (a chicken, a poultry or turkey house, a litter shed or service) and
         in a sentence that names no rubbish (trash, garbage, debris, bags ...): "the litter moves into a creek";
       - a lagoon or a waste pond, and feces, in a description that names a farm animal (FARM_ANIMAL, horses among
         them);
       - runoff, a leak, a discharge or dumping from an animal operation (a chicken house, a hog farm, a swine farm, a
         cattle operation, a feedlot): the operation, then the release word, in one sentence ("A neighbor of mine has
         a chicken house and when it rains the runoff goes into the creek"), or "waste from a chicken house", or
         "their runoff" in a description that names such an operation.
     A hedge keeps a complaint ("the runoff from the litter could enter the river"): the complaint is the
     complainant's account of a risk or an event, listed as such.
  Left out, and counted by reason in meta.left_out (left_out_reason), in this order:
     - "not a water pollution complaint": step 1;
     - "received before the search's start": a received day before FROM_DAY;
     - "construction of animal houses": the description speaks of houses or an operation proposed, being built, put up,
       added or under construction (CONSTRUCTION);
     - "residuals of food processing": the description names Denali, residuals, a rendering or processing plant, or
       waste at "the plant" (PROCESSING);
       neither of these two holds when one sentence names livestock waste of its own at a water in plain terms, with
       no word of construction, of processing or of a general case or a time to come (GENERAL: typically, can, may,
       would, if ...): direct_release ("Cattle manure flows into the creek. A chicken house is being built elsewhere"
       is kept; "Poultry litter ... can run off into nearby ditches" in a complaint about proposed houses is not);
     - when no sentence passes step 2: "dead animals alone" (dead animals or carcasses named and no livestock waste),
       "household rubbish called litter" (litter named with no poultry), "odour or dust alone" (an odour, a smell, dust
       or ammonia named), "livestock waste at no water" (livestock waste named, with no water beside it), "no livestock
       waste named" (a farm word, FARM_WORDS, with none of the above) and "no farm word".
  The counts of the whole read of 2026-12-23 (987 water complaints) are in the source file.

Records (one per selected complaint; event id ar-deq-complaints-livestock:<COMPLAINT-NNNNN>; event_type
farm_release, status "unknown", no start, no end, no point)
  - reported_at: the received day (submRcvdDate) at day precision (time_precision "day"); DEQ's service writes it as
    midnight with the day's Central offset, which is a date, not a time. No start (the description is the
    complainant's, and the search gives no release date), no end.
  - farm: record_kind "complaint", water_reached "not stated", animal by the shared rule (ia_dnr_focomp_spills.animal_of)
    on the words that met step 2 (the first three: "Turkey litter" -> poultry, "waste from a chicken house" ->
    poultry), then the description; material_as_written the waste words of step 2 as the complainant wrote them (the
    first three, in order: manure, an animal's waste, litter, a lagoon, feces), none when only an operation's release
    word met it ("the runoff").
  - raw: the reference number, the county ("Marion" -> raw.county "Marion County"), the site's address and the type as
    written, the complainant's description whole and as written (raw.complainant_description, with
    raw.description_label saying whose words they are), the sentences that met step 2 (raw.selection_words), DEQ's
    status and form type, the dataset id, the internal site link (raw only), and the row as served.
  - authority AUTHORITY; source_url the public search page (SEARCH_PAGE); no water name, no facility (the search has no
    operation field), no quantity.

Run from pipeline/: python -m ingest.ar_deq_complaints_livestock [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--whole] [--pages FILE ...]
  --whole asks for a whole read now; --pages reads saved answers (each the service's JSON for one page, in order)
  instead of the network and folds them as a whole read (tests, replays).
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from common import (BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, now_iso, read_json, stamp,
                    write_events, write_json)
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "ar-deq-complaints-livestock"
SEARCH_PAGE = "https://adeq.state.ar.us/complaints/searches/"
SERVICE = "https://report.dokku.node.eeintranet.org/api/seek/complaint/complaint"
STATE_PATH = BUILD_DIR / "ar-deq-complaints-livestock-state.json"
AUTHORITY = "Arkansas Division of Environmental Quality"
TZ_NAME = "America/Chicago"
SORT = "submRcvdDate,desc"   # the page's own default order (api-report.js defaults.sortby)
PAGE = 100                  # rows a call, as the measurement and the page's larger page size
DAILY_H = 20                # a daily read once in this many hours, from each attempt
WHOLE_H = 7 * 24 - 4        # a whole read once a week (from its last success; tried at most once in DAILY_H)
DAILY_PAGES = 3             # a daily read stops after this many calls
WALL_S = 25 * 60            # a whole read still short of the count after this many seconds fails (about 60 s today)
MAX_BYTES = 4_000_000       # an answer held to this while it is received (about 90 KB a page of 100 on 2026-12-23)
SHORT_SHARE = 0.9           # a count under this share of the last whole read's, or of the saved, is a short answer
PAUSE_S = 1.0               # between two calls
FROM_DAY = "2024-10-22"     # the service's first received day; the older search is not read here
# the public phrase of each left-out reason (meta.left_out; left_out_reason and description_reason keep their reasons)
LEFT_OUT_WORDS = LeftOutLabels({
    "not a water pollution complaint": "a complaint of a type outside water pollution",
    "received before the search's start": "a complaint received before Oct. 22, 2024",
    "no farm word": "no farm or livestock named",
    "construction of animal houses": "construction of animal houses",
    "residuals of food processing": "residuals of food processing",
    "odour or dust alone": "an odor or dust alone",
    "livestock waste at no water": "livestock waste with no water named",
    "dead animals alone": "dead animals alone",
    "household rubbish called litter": "household trash called litter",
    "no livestock waste named": "no livestock waste named",
})
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json, text/plain, */*", "Origin": "https://adeq.state.ar.us",
           "Referer": SEARCH_PAGE}
FIELDS = ("datasetId", "siteSiteurl", "siteComplaintType", "siteSiteCnty", "siteSiteAddr", "submSubmRefNum",
          "submRefFormTypeDescr", "submStatus", "submRcvdDate", "submCmplntDescr")
# the fields a later read may give empty while a saved complaint held them: the saved value is kept and named
KEEP_FIELDS = tuple(f for f in FIELDS if f != "submSubmRefNum")
REF = re.compile(r"^COMPLAINT-(\d{1,9})$")
DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})T00:00:00(?:\.0+)?([+-]\d{2}:\d{2}|Z)$")
MAX_OFFSET = timedelta(hours=14)    # the widest UTC offset in use; a wider one is no time the reader can read
TYPE_WATER = re.compile(r"\bWater Pollution\b", re.I)
COVERAGE = ('The search page says complaints "submitted on or after October 23rd, 2024, will be viewable in this '
            'search" (https://adeq.state.ar.us/complaints/searches/).')
RECORD_NOTE = ("A complaint submitted to the Arkansas Division of Environmental Quality, as the division's complaint "
               "search shows it. The search records no finding by the division.")
DESCRIPTION_LABEL = "The complainant's description, as submitted to the division"
DATE_BASIS = ("submRcvdDate, the day the division received the complaint; the search gives no date of a release and "
              "no end")

# ---------------------------------------------------------------- the selection's words (module docstring)
_ANIMAL = (r"chickens?|chicke|chichen|chick|poultry|turkeys?|broilers?|hens?|hogs?|swine|pigs?|sows?|cattle|cows?|"
           r"dairy|dairies|livestock|animals?|horses?|goats?|sheep|calf|calves")
_POULTRY = r"chickens?|chicke|chichen|poultry|turkeys?|broilers?"
_EXCRETA = r"wastes?|waste\s*water|feces|fecal|excrement|droppings|litter|manure|manuer|effluent|poop|urine|slurry"
MANURE = re.compile(r"\b(?:manure[sd]?|manuer|manuere|manoure|maniure)\b", re.I)
ANIMAL_WASTE = re.compile(rf"\b(?:{_ANIMAL})\s+(?:[a-z]+\s+)?(?:{_EXCRETA})\b", re.I)
# "animal" or "animals" with no farm animal named: only its waste or manure ("animal waste"); "animal feces" in a
# neighbourhood's storm water names no livestock
GENERIC_ANIMAL = re.compile(r"^animals?\b", re.I)
GENERIC_EXCRETA = re.compile(r"\b(?:wastes?|manure|manuer)$", re.I)
LITTER = re.compile(r"\blitter\b", re.I)
POULTRY_CONTEXT = re.compile(rf"\b(?:{_POULTRY})\b|\blitter\s+(?:shed|service|barn)s?\b", re.I)
RUBBISH = re.compile(r"\b(?:trash|garbage|debris|bags?|household|rubbish|cans|bottles|tires|junk|plastics?|needles|"
                     r"scrap|styrofoam|metal|refuse|dumpsters?)\b", re.I)
LAGOON = re.compile(r"\b(?:lagoons?|waste\s+ponds?|waste\s+pits?|manure\s+pits?)\b", re.I)
FECES = re.compile(r"\b(?:feces|fecal|faeces|droppings)\b", re.I)
HUMAN = re.compile(r"\b(?:humans?|people|septic|toilets?|potty)\b", re.I)
FARM_ANIMAL = re.compile(r"\b(?:chickens?|chicke|chichen|poultry|turkeys?|broilers?|hogs?|swine|pigs?|sows?|cattle|"
                         r"horses?|goats?|sheep|"
                         r"cows?|dairy|dairies|livestock)\b", re.I)
_OPERATION = (rf"(?:(?:{_ANIMAL})\s+(?:houses?|farms?|barns?|operations?|pens?|lots?|sheds?|confinements?|"
              r"facilit(?:y|ies)|cafos?)|feedlots?|cafos?|pfos?)")
OPERATION = re.compile(rf"\b{_OPERATION}\b", re.I)
_RELEASE = r"run[\s-]?offs?|leak\w*|discharg\w*|dump\w*|waste|wastes|spill\w*"
OPERATION_RELEASE = re.compile(rf"\b{_OPERATION}\b[^.;\n]*?\b(?:{_RELEASE})\b", re.I)
FROM_OPERATION = re.compile(rf"\b(?:{_RELEASE}|water)\s+(?:coming\s+)?(?:from|of|out\s+of)\s+(?:(?:a|an|the|this|that|"
                            rf"his|her|their|these|those|neighbou?r'?s)\s+)?(?:[a-z]+\s+)?{_OPERATION}\b", re.I)
THEIR_RUNOFF = re.compile(r"\b(?:their|his|her|its)\s+(?:run[\s-]?offs?|waste|wastes|waste\s*water)\b", re.I)

_WELL = (r"\bwells\b|\bwell\s+water\b|\b(?:water|drinking|private|freshwater|my|our|his|her|their|the|a|nearby)\s+well\b"
         r"(?!\s+(?:as|be|being|known|aware|over|maintained|documented|done|enough))")
WATER = re.compile(rf"{S.WATER_NOUN}|{S.NAMED_WATER}|(?-i:\bsprings?\b)|{_WELL}|\bground\s*water\b|\bwater\s+table\b|"
                   r"\bbayous?\b|\bwatersheds?\b|\bditch(?:es)?\b|\bdrains?\b|\bdrainage\b|\bgull(?:y|ies)\b|"
                   r"\bculverts?\b|\b(?:creek|stream)\s*beds?\b|\bbranch\s+streams?\b", re.I)
MOVE = re.compile(r"\b(?:run[\s-]?offs?|runs?|running|ran|drain\w*|wash\w*|flow\w*|go|goes|going|gone|went|enter\w*|"
                  r"reach\w*|seep\w*|leak\w*|leach\w*|dump\w*|discharg\w*|end(?:s|ed)?\s+up|pollut\w*|contaminat\w*|"
                  r"mov(?:e|es|ed|ing)|spill\w*|spread\w*|into|in\s+to|onto|toward|towards|effects?|affect\w*|"
                  r"receiv\w*|next\s+to|beside|near|nearby|along|against|edge|banks?|bottom|directly|adjacent|"
                  r"close|proximity|feeds?|empties|piled|stored|sits|contains?)\b", re.I)
# "in" before a water, within three words: "Manure is in the creek", "Hog waste is in my well"
IN_WATER = re.compile(rf"\b(?:in|inside|within)\s+(?:[\w'-]+\s+){{0,3}}?(?:{WATER.pattern})", re.I)
# another material named in a sentence: a sentence at a water that names one, and no livestock waste of its own, says
# nothing of the waste named in another sentence ("A diesel spill flows into the creek"); an operation's release word in
# such a sentence is not livestock waste ("A hog farm leaks diesel into the creek")
OTHER_MATERIAL = re.compile(r"\b(?:diesel|fuel|gas(?:oline)?|oils?|hydraulic|paint|chemicals?|sewage|sediment|silt|"
                            r"mud|soil|dirt|trash|garbage|debris|quick\s*lime|lime|cement|concrete|foam|sludge|"
                            r"asbestos|plumbing|antifreeze|pesticides?|herbicides?)\b", re.I)
# a denial before the water in its sentence: "Manure did not reach the creek", "No manure entered the ditch"
DENIAL = re.compile(r"\b(?:not|never|nothing)\b|n't\b|\bno\s+(?:\w+\s+){0,2}?(?:manure|manuer|waste|wastes|litter|"
                    r"feces|fecal|faeces|droppings|excrement|poop|urine|slurry|effluent|lagoons?|run[\s-]?offs?|"
                    r"discharges?|spills?|leaks?)\b", re.I)
# a sentence that speaks in general terms or of a time to come ("Poultry litter ... can run off into nearby ditches")
GENERAL = re.compile(r"\b(?:typically|usually|generally|can|could|may|might|would|will|if|when\s+mismanaged)\b", re.I)
CONSTRUCTION = re.compile(r"\b(?:construct\w*|being\s+built|to\s+be\s+built|be\s+built|proposed|being\s+put\s+up|"
                          r"put\s+up\s+with|being\s+added|are\s+being\s+added|under\s+construction|grow\s+houses)\b",
                          re.I)
HOUSES = re.compile(rf"\b{_OPERATION}\b|\b(?:grow|mega|broiler|poultry|chicken)\s+(?:\w+\s+)?houses?\b", re.I)
PROCESSING = re.compile(r"\b(?:denali|residuals?|rendering|(?:processing|packing|slaughter\w*)\s+(?:plants?|houses?|"
                        r"facilit(?:y|ies))|(?:of|side\s+of|outlet\s+of)\s+(?:the\s+)?plant)\b", re.I)
DEAD = re.compile(r"\b(?:dead|carcass\w*|decomp\w*|bones|guts)\b", re.I)
ODOUR = re.compile(r"\b(?:odou?rs?|odorous|smell\w*|stench|stinch|stink\w*|dust|ammonia|amonia|fumes|emissions?)\b",
                   re.I)
# the measurement's farm words: a description with none of them, and no livestock waste, is counted as "no farm word"
FARM_WORDS = re.compile(r"\b(?:manure|manuer|litter|hogs?|swine|dairy|feedlot|cattle|cows?|lagoons?|chicken|poultry|"
                        r"broilers?|animal\s+waste|turkey|pigs?|livestock)\b", re.I)


def _fold_space(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def waste_words(sentence: str, text: str) -> list[tuple[str, str]]:
    """The livestock waste words of one sentence as written, in order, each with its kind: "waste" (manure, an animal's
    waste, litter, a lagoon, feces) or "operation" (a release word from an animal operation); text is the whole
    description, which decides litter, a lagoon, feces and "their runoff" by its other words (module docstring)."""
    found = []
    for m in MANURE.finditer(sentence):
        found.append((m.start(), m.group(0), "waste"))
    for m in ANIMAL_WASTE.finditer(sentence):
        w = m.group(0)
        if HUMAN.search(w) or (GENERIC_ANIMAL.match(w) and not GENERIC_EXCRETA.search(w)
                               and not FARM_ANIMAL.search(text)):
            continue
        found.append((m.start(), w, "waste"))
    if POULTRY_CONTEXT.search(text) and not RUBBISH.search(sentence):
        found += [(m.start(), m.group(0), "waste") for m in LITTER.finditer(sentence)]
    if FARM_ANIMAL.search(text):
        found += [(m.start(), m.group(0), "waste") for m in LAGOON.finditer(sentence)]
        if not HUMAN.search(sentence):
            found += [(m.start(), m.group(0), "waste") for m in FECES.finditer(sentence)]
    if not OTHER_MATERIAL.search(sentence):
        for rx in (OPERATION_RELEASE, FROM_OPERATION):
            found += [(m.start(), m.group(0), "operation") for m in rx.finditer(sentence)]
        if OPERATION.search(text):
            found += [(m.start(), m.group(0), "operation") for m in THEIR_RUNOFF.finditer(sentence)]
    out, end = [], -1
    for start, w, kind in sorted(found, key=lambda x: (x[0], -len(x[1]))):
        if start < end:
            continue
        end = start + len(w)
        out.append((kind, _fold_space(w)))
    return out


def at_water(sentence: str) -> bool:
    """Whether a sentence names a water (WATER) with a word of movement or place (MOVE), or "in" before it
    (IN_WATER), and no denial (DENIAL) before the water."""
    w = WATER.search(sentence)
    if not w or not (MOVE.search(sentence) or IN_WATER.search(sentence)):
        return False
    return not DENIAL.search(sentence[:w.start()])


def select(text: str | None) -> dict:
    """Step 2 on a description: {"kept": bool, "words": [the livestock waste words, as written], "materials": [those
    of kind "waste"], "sentences": [the sentences that met the rule, as written: the one at a water and the one that
    names the waste, nearest first]}."""
    t = str(text or "")
    sents = S.clauses(t)
    waste = [waste_words(s, t) for s in sents]
    words = [w for ws in waste for _, w in ws]
    materials = []
    for w in (w for ws in waste for k, w in ws if k == "waste"):
        # a word already held by an earlier one ("litter" after "Poultry litter") is not listed again
        if not any(w.lower() in m.lower() for m in materials):
            materials.append(w)
    near = [(abs(i - j), i, j) for i, s in enumerate(sents) if at_water(s) for j in range(len(sents))
            if waste[j] and (i == j or not OTHER_MATERIAL.search(s))]
    if not near:
        return {"kept": False, "words": words, "materials": materials, "sentences": []}
    _, i, j = min(near)
    return {"kept": True, "words": words, "materials": materials,
            "sentences": [sents[k] for k in sorted({i, j})]}


def direct_release(text: str) -> bool:
    """Whether one sentence of the description names livestock waste of its own (waste_words) at a water, in plain
    terms (no GENERAL word) and with no word of construction or processing: such a complaint is kept whatever else the
    description says of houses being built or of a plant ("Cattle manure flows into the creek. A chicken house is being
    built elsewhere")."""
    for sent in S.clauses(text):
        if at_water(sent) and waste_words(sent, text) \
                and not (GENERAL.search(sent) or CONSTRUCTION.search(sent) or PROCESSING.search(sent)):
            return True
    return False


def left_out_reason(row: dict) -> str | None:
    """Why a saved complaint is left out (module docstring, Selection), or None when it is kept."""
    if not TYPE_WATER.search(str(row.get("siteComplaintType") or "")):
        return "not a water pollution complaint"
    day = received_day(row.get("submRcvdDate"))
    if not day or day < FROM_DAY:
        return "received before the search's start"
    return description_reason(row.get("submCmplntDescr"))


def description_reason(description: str | None) -> str | None:
    """Step 2 and the exclusions on a complainant's description alone (module docstring, Selection): why it is left
    out, or None when it names livestock waste at a water. The reader of the division's older search uses it too."""
    text = str(description or "")
    if not FARM_WORDS.search(text) and not select(text)["words"]:
        return "no farm word"
    direct = direct_release(text)
    if CONSTRUCTION.search(text) and HOUSES.search(text) and not direct:
        return "construction of animal houses"
    if PROCESSING.search(text) and not direct:
        return "residuals of food processing"
    s = select(text)
    if s["kept"]:
        return None
    sents = S.clauses(text)
    smell = any(ODOUR.search(x) and (FARM_WORDS.search(x) or waste_words(x, text)) for x in sents)
    if s["words"]:
        return "odour or dust alone" if smell else "livestock waste at no water"
    if DEAD.search(text) and FARM_ANIMAL.search(text):
        return "dead animals alone"
    if LITTER.search(text) and not POULTRY_CONTEXT.search(text):
        return "household rubbish called litter"
    if smell:
        return "odour or dust alone"
    if FARM_WORDS.search(text):
        return "no livestock waste named"
    return "no farm word"


# ---------------------------------------------------------------- fields

def received_day(v) -> str | None:
    """The received day of submRcvdDate ("2025-05-15T00:00:00.0000000-05:00" -> "2025-05-15"), or None for a value
    that is not a midnight date the reader can read."""
    m = DAY.match(str(v or "").strip())
    if not m or (m.group(2) != "Z" and m.group(2)[-2:] not in ("00", "15", "30", "45")):
        return None
    try:
        t = datetime.fromisoformat(f"{m.group(1)}T00:00:00{'+00:00' if m.group(2) == 'Z' else m.group(2)}")
    except ValueError:
        return None
    off = t.utcoffset()
    if off is None or abs(off) > MAX_OFFSET or off.total_seconds() % 900:
        return None
    return m.group(1)


def clean(v) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s or None


def ref_number(row: dict) -> int:
    m = REF.match(str(row.get("submSubmRefNum") or ""))
    return int(m.group(1)) if m else -1


def internal_link(v) -> str | None:
    """The address in siteSiteurl's anchor ("<a href=\\"https://seek...\\">Download</a>"), as written; None when none."""
    m = re.search(r'href\s*=\s*"([^"]+)"', str(v or ""))
    return m.group(1) if m else clean(v)


# ---------------------------------------------------------------- the network

class ServiceError(ValueError):
    """A read of the service that cannot be folded (module docstring, Failed reads)."""


def _take(counter: Requests) -> None:
    if not counter.take():
        raise ServiceError("the run's request budget is spent")


def _bounded_json(r) -> object:
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise ServiceError(f"the service's answer states more than {MAX_BYTES} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise ServiceError(f"the service's answer passed {MAX_BYTES} bytes: not read")
        body.append(piece)
    try:
        return json.loads(b"".join(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ServiceError("the service did not answer JSON") from e


def http_get(url: str, **kw):
    """One direct GET (requests), its body streamed so _bounded_json holds it to MAX_BYTES while it is received. The
    shared transport is not used: it reads a body whole before the reader sees it, and it would ask a refused request
    again through other routes, where a refusal here ends the read."""
    return requests.get(url, **kw)


def get_page(skip: int, counter: Requests, get=None, first: bool = False) -> object:
    """One GET of the service (PAGE rows from skip, newest first), counted; a redirect is a failed read."""
    if not first:
        time.sleep(PAUSE_S)
    _take(counter)
    r = (get or http_get)(SERVICE, headers=HEADERS, timeout=(20, 120),
                          params={"top": str(PAGE), "skip": str(skip), "sortby": SORT}, stream=True,
                          allow_redirects=False)
    try:
        if r.is_redirect:
            raise ServiceError("the service answered with a redirect")
        r.raise_for_status()
        return _bounded_json(r)
    finally:
        r.close()


def check_page(d: object, what: str) -> tuple[int, list[dict]]:
    """(count, rows) of one answer; ServiceError when it is not the service's shape (module docstring)."""
    if not isinstance(d, dict):
        raise ServiceError(f"{what} is not an object")
    count, rows = d.get("count"), d.get("data")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise ServiceError(f"{what} gives no count")
    if not isinstance(rows, list):
        raise ServiceError(f"{what} has no list of rows")
    if len(rows) > PAGE:
        raise ServiceError(f"{what} holds more rows than were asked for")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ServiceError(f"{what} has a row that is not an object")
        lacks = [f for f in FIELDS if f not in row]
        if lacks:
            raise ServiceError(f"{what} has a row without {', '.join(lacks)}: a changed service, not read")
        bad = [f for f in FIELDS if row[f] is not None and not isinstance(row[f], str)]
        if bad:
            raise ServiceError(f"{what} has a row whose {', '.join(bad)} is not text: a changed service, not read")
        if ref_number(row) < 0:
            raise ServiceError(f"{what} has a row without a COMPLAINT reference number")
        if not received_day(row.get("submRcvdDate")):
            raise ServiceError(f"{what} has a row whose received day the reader cannot read")
        if row["submSubmRefNum"] in seen:
            raise ServiceError(f"{what} repeats a reference number")
        seen.add(row["submSubmRefNum"])
    return count, rows


def read_whole(counter: Requests, get=None, pages: list | None = None) -> dict:
    """{whole: True, count, rows}: every page to the service's count; pages: saved answers in place of the network."""
    rows, counts, refs, i = [], set(), set(), 0
    started = time.monotonic()
    while True:
        if time.monotonic() - started > WALL_S:
            raise ServiceError(f"the whole read passed {WALL_S} seconds before the service's count: tried again next run")
        what = f"page {i + 1} of the whole read"
        if pages is not None:
            if i >= len(pages):
                raise ServiceError("the saved answers end before the service's count")
            d = pages[i]
        else:
            d = get_page(i * PAGE, counter, get, first=i == 0)
        count, page = check_page(d, what)
        counts.add(count)
        if len(counts) > 1:
            raise ServiceError("the service's count changed during the whole read: not read")
        for row in page:
            if row["submSubmRefNum"] in refs:
                raise ServiceError("the whole read repeats a reference number on two pages: an unstable order")
            refs.add(row["submSubmRefNum"])
        rows += page
        i += 1
        if len(rows) >= count:
            break
        if len(page) < PAGE:
            raise ServiceError(f"{what} holds {len(page)} rows before the service's count: a short answer")
    if len(rows) != count:
        raise ServiceError(f"the whole read holds {len(rows)} complaints where the service counts {count}")
    return {"whole": True, "count": count, "rows": rows, "pages": i}


def read_daily(state: dict, counter: Requests, get=None) -> dict:
    """{whole: False, complete, count, rows}: the newest pages to the first complaint received before the newest saved
    day. complete is False when DAILY_PAGES calls end before that day: the next run then makes a whole read. A page of
    fewer than PAGE rows before the service's count is a short answer."""
    newest = (state.get("service") or {}).get("newest_day")
    rows, refs, count, complete = [], set(), None, False
    for i in range(DAILY_PAGES):
        count, page = check_page(get_page(i * PAGE, counter, get, first=i == 0), f"page {i + 1} of the daily read")
        if len(page) < PAGE and i * PAGE + len(page) < count:
            raise ServiceError(f"page {i + 1} of the daily read holds {len(page)} rows before the service's count: a "
                               "short answer")
        for row in page:
            if row["submSubmRefNum"] in refs:
                raise ServiceError("the daily read repeats a reference number on two pages")
            refs.add(row["submSubmRefNum"])
        rows += page
        if not page or len(page) < PAGE or (newest and any(received_day(r["submRcvdDate"]) < newest for r in page)):
            complete = True
            break
    return {"whole": False, "complete": complete, "count": count, "rows": rows, "pages": i + 1}


# ---------------------------------------------------------------- the state

def fold(state: dict, read: dict, at: str) -> None:
    """Merge a read into state; ServiceError, before anything is folded, when its count is short (module docstring)."""
    saved = state.setdefault("complaints", {})
    svc = state.setdefault("service", {})
    listed = [k for k, r in saved.items() if not r.get("gone_at")]
    last = svc.get("whole_count") or 0
    count = read["count"] or 0
    if read["whole"] and not read["rows"]:
        raise ServiceError("the service answered no complaint: the saved complaints stay")
    if count < SHORT_SHARE * last:
        raise ServiceError(f"the service counts {count} complaints where the last whole read counted {last}: a short "
                           "answer, the saved complaints stay")
    water = [r for r in read["rows"] if TYPE_WATER.search(str(r.get("siteComplaintType") or ""))]
    # a complaint saved before is updated whatever its type now says, so a corrected type withdraws it
    water_ids = {id(r) for r in water}
    update = [r for r in read["rows"] if id(r) in water_ids or r["submSubmRefNum"] in saved]
    if read["whole"] and len(update) < SHORT_SHARE * len(listed):
        raise ServiceError(f"the service holds {len(water)} water complaints where {len(listed)} are saved: a short "
                           "answer, the saved complaints stay")
    day = at[:10]
    for row in update:
        ref = row["submSubmRefNum"]
        r = saved.setdefault(ref, {"first_seen_at": at})
        prev = r.get("row") or {}
        new = dict(row)
        kept = dict(r.get("kept_fields") or {})
        for f in KEEP_FIELDS:
            was, now = clean(prev.get(f)), clean(new.get(f))
            # a value given empty, or a description given as a cut copy of the saved one (its first part only), keeps
            # the saved value
            if was and (not now or (f == "submCmplntDescr" and len(now) < len(was) and was.startswith(now))):
                new[f] = prev[f]
                kept.setdefault(f, (r.get("last_seen_at") or at)[:10])
            elif now:
                kept.pop(f, None)
        r["row"] = new
        if kept:
            r["kept_fields"] = kept
        else:
            r.pop("kept_fields", None)
        r["last_seen_at"] = at
        r.pop("gone_at", None)
    if read["whole"]:
        present = {r["submSubmRefNum"] for r in read["rows"]}
        for ref, r in saved.items():
            if ref not in present and not r.get("gone_at"):
                r["gone_at"] = at
        types: dict = {}
        for row in read["rows"]:
            t = clean(row.get("siteComplaintType")) or "(none)"
            types[t] = types.get(t, 0) + 1
        svc.update(whole_at=at, whole_count=count, types=dict(sorted(types.items())))
        svc.pop("whole_due", None)
    elif not read.get("complete", True):
        # the daily read ended at its page cap before the saved days: the days are not advanced and a whole read is due
        svc["whole_due"] = True
    days = [received_day(r["submRcvdDate"]) for r in read["rows"]]
    if days and read.get("complete", True):
        svc["newest_day"] = max([d for d in days if d] + ([svc["newest_day"]] if svc.get("newest_day") else []))
    svc.pop("last_failure", None)
    svc.update(read_at=at, read_kind="whole" if read["whole"] else "daily", count=count, rows_read=len(read["rows"]),
               pages=read.get("pages"), read_day=day)


# ---------------------------------------------------------------- the record

def county_of(v) -> str | None:
    s = clean(v)
    if not s:
        return None
    return s if re.search(r"\bcounty\b", s, re.I) else f"{s} County"


def record(ref: str, saved: dict, at: str) -> tuple[dict | None, str | None]:
    """(the farm_release record of a saved complaint, None) or (None, why it is left out)."""
    row = saved.get("row") or {}
    why = left_out_reason(row)
    if why:
        return None, why
    text = row.get("submCmplntDescr") or ""
    sel = select(text)
    material = "; ".join(sel["materials"][:3]) or None
    animal, basis = S.animal_of("; ".join(list(dict.fromkeys(sel["words"]))[:3]) or None, None, None, [text])
    if basis:
        basis = (basis.replace("the material", "the complainant's livestock waste words", 1)
                 .replace("the incident statement", "the complainant's description", 1))
    farm = {"record_kind": "complaint", "animal": animal, "water_reached": "not stated"}
    if material:
        farm["material_as_written"] = material
    if basis:
        farm["animal_basis"] = basis
    day = received_day(row.get("submRcvdDate"))
    offset = str(row.get("submRcvdDate"))[-6:] if re.search(r"[+-]\d{2}:\d{2}$", str(row.get("submRcvdDate"))) else ""
    reported = f"{day}T00:00:00{offset}" if offset else day
    raw = {"reference_number": ref, "state": "AR", "county": county_of(row.get("siteSiteCnty")),
           "site_address": clean(row.get("siteSiteAddr")), "complaint_type": clean(row.get("siteComplaintType")),
           "received_day": day, "complainant_description": text or None, "description_label": DESCRIPTION_LABEL,
           "selection_words": sel["sentences"], "selection_rule": ("the description names livestock waste as what is "
                                                                   "at or moving toward a water"),
           "deq_status": clean(row.get("submStatus")), "form_type": clean(row.get("submRefFormTypeDescr")),
           "dataset_id": clean(row.get("datasetId")), "internal_site_link": internal_link(row.get("siteSiteurl")),
           "record_note": RECORD_NOTE, "coverage": COVERAGE, "date_basis": DATE_BASIS, "reported_precision": "day",
           "start_note": "the search gives no date of a release", "time_zone": TZ_NAME, "row": row,
           "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at}
    if saved.get("kept_fields"):
        raw["fields_from_an_earlier_read"] = saved["kept_fields"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    return event(source_id=SOURCE_ID, source_record_id=ref, event_type="farm_release", status="unknown",
                 waterbody_text=None, lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                 time_precision="day", reported_at=reported, published_at=None, source_updated_at=None,
                 fetched_at=saved.get("last_seen_at") or at, material=None, volume_gal=None, volume_text=None,
                 estimate_flag="unknown", authority=AUTHORITY, advice_text=None, source_url=SEARCH_PAGE, raw=raw,
                 parse_error=None, farm=farm), None


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, left-out counts) of every saved complaint, newest received first."""
    out, left = [], {}
    for ref, saved in sorted((state.get("complaints") or {}).items()):
        r, why = record(ref, saved, at)
        if r is None:
            left[why] = left.get(why, 0) + 1
            continue
        out.append(r)
    out.sort(key=lambda r: (r["raw"]["received_day"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items()))


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def due(state: dict, at: str, whole_asked: bool = False) -> str | None:
    """"whole", "daily" or None (not due) for a run at `at` (module docstring, Requests)."""
    svc = state.get("service") or {}
    if _hours_since(svc.get("attempt_at"), at) < DAILY_H and not whole_asked:
        return None
    if whole_asked or not state.get("complaints") or svc.get("whole_due") \
            or _hours_since(svc.get("whole_at"), at) >= WHOLE_H:
        return "whole"
    return "daily"


def _args(argv, flag) -> list[str]:
    if flag not in argv:
        return []
    i, out = argv.index(flag) + 1, []
    while i < len(argv) and not argv[i].startswith("--"):
        out.append(argv[i])
        i += 1
    return out


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    page_files = _args(argv, "--pages")
    state = read_json(state_path, {}) or {}
    svc = state.setdefault("service", {})
    kind = "whole" if page_files else due(state, at, "--whole" in argv)
    budget = None if kind == "whole" else DAILY_PAGES
    counter, errors, note, read = Requests(budget), [], "not due", None
    if kind:
        if not page_files:
            svc["attempt_at"] = at          # the attempt: a failed read is tried again after DAILY_H
        try:
            if page_files:
                pages = [json.loads(Path(p).read_text(encoding="utf-8")) for p in page_files]
                read = read_whole(counter, pages=pages)
            elif kind == "whole":
                read = read_whole(counter, get)
            else:
                read = read_daily(state, counter, get)
            fold(state, read, at)
            note = f"{kind} read: {len(read['rows'])} of {read['count']} complaints in {read['pages']} calls"
        except (requests.RequestException, ValueError, OSError) as e:
            read, note = None, "failed"
            errors.append(f"service: {error_text(e)}")
            state.setdefault("service", {})["last_failure"] = {"at": at, "kind": kind, "reason": error_text(e)}
    lf = (state.get("service") or {}).get("last_failure")
    if note == "not due" and lf:
        # the failed read stays in every run's output until a read succeeds
        errors.append(f"service: the read of {lf.get('at')} failed ({lf.get('reason')}); the next read is due "
                      f"{DAILY_H} hours after it")
    if read and not page_files:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "kind": kind, "count": read["count"],
                                                             "rows": read["rows"]}))
    write_json(state_path, state)
    recs, left = records(state, at)
    svc = state.get("service") or {}
    meta = {"registry_ids": [SOURCE_ID], "page": SEARCH_PAGE, "service": SERVICE, "sortby": SORT,
            "coverage": COVERAGE, "requests": counter.made, "request_budget": budget,
            "service_read": {"note": note, **{k: v for k, v in svc.items() if k != "types"}},
            "types_in_last_whole_read": svc.get("types"),
            "water_complaints_saved": len(state.get("complaints") or {}), "records": len(recs),
            "complaints": len(recs), "left_out": public_counts(left, LEFT_OUT_WORDS),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "errors": errors[:10],
            "cadence": (f"a daily read once in {DAILY_H} hours (1 call, at most {DAILY_PAGES}); a whole read once a "
                        f"week ({PAGE} complaints a call, 36 calls on 2026-12-23, within {WALL_S // 60} minutes)")}
    if not state.get("complaints"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: service {note}; {len(recs)} records, {sum(left.values())} water complaints left out; "
          f"{counter.made} requests")
    return 0 if state.get("complaints") else 1


if __name__ == "__main__":
    sys.exit(main())
