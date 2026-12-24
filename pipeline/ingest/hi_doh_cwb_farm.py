"""Hawaii Department of Health, Clean Water Branch: the sewage spill advisories whose own words name livestock waste,
as farm waste releases -> data/build/events/hi-doh-cwb-farm.json.

Source (registry hi-doh-cwb-farm; public, no sign-in, no key)
  The Clean Water Branch's portal (https://eha-cloud.doh.hawaii.gov/cwb/) draws its events from
  https://eha-cloud.doh.hawaii.gov/cwb/api/events, asked with "Accept: application/json" (ingest/hi_doh_cwb_events.py,
  the sewage reader of the same service). Asked by type with maxResults, the service answers every event of that type
  in one answer, {page, totalResultsCount, list}: 332 Sewage Spill events from 2009-01-06 to 2026-11-26 on 2026-12-23.
  The service's five types hold 1,919 events (Sewage Spill 332, Brown Water Advisory 1,179, Beach Advisory 235, Beach
  Notification 156, Permit Exceedance 17); only Sewage Spill events name livestock waste as the waste released (the
  Brown Water Advisories' "animal fecal matter" is the closing list of what runoff may carry, the beach and permit
  types' "fecal" is fecal indicator bacteria), so READ_TYPES is that type alone.

Requests (each counted in meta.requests; PAUSE_S before each; RUN_LIMIT_S a run)
  One GET per type in READ_TYPES through the shared transport, once in READ_EVERY_H hours counted from each attempt,
  RETRY_H after an attempt that failed; a run between rebuilds the records from the saved events with no request. The
  answer is held to MAX_BYTES while it is received. A run starts no request after RUN_LIMIT_S (25 minutes) and gives a
  request no more time than is left.

Failed reads (the saved events stay; meta.errors and the state's table.last_failure; the feed's health is false)
  A read fails, and nothing of it is folded, when the request fails or answers an error or a redirect; when the answer
  passes MAX_BYTES or the run's time limit while it is received, is not JSON {page, totalResultsCount, list}, counts
  MAX_RESULTS events or more, or lists a number of events other than its own totalResultsCount; when an event has no
  whole-number id, an id another event has, a field the reader reads missing (REQUIRED), another type than the one
  asked, or no posting time; when it holds no event, or fewer than SHORT_SHARE (nine tenths) of the events the last
  good read held. A kept event that a good read no longer lists keeps its record: raw.no_longer_listed_since (the day
  of the first read without it) and raw.last_seen_in_source; an advisory open at the last read that listed it takes
  raw._unlisted_since and raw._end_not_confirmed as the sewage reader sets them (the Department's cancellation was not
  seen). A field of a kept event that a later answer leaves empty (PRESERVE: the closing, the texts, the island) keeps
  its saved value, with the day it was first missing in raw.missing_from_source.

The farm rule (farm_rule; fixed words, never a model; also read by ingest/hi_doh_iheer_farm.py, and by the sewage
reader, which leaves out every event of READ_TYPES that the rule keeps, so no event is listed twice)
  The event's own texts (title, locationName, description, cause) are cut into sentences and parts (the shared
  sentence cutter, ia_dnr_focomp_spills.clauses and parts). A part names livestock waste when it holds manure (any
  animal or state before it: "cow manure", "liquid manure"), an animal's or livestock's waste, wastewater, effluent,
  feces, urine or slurry ("animal waste", "Pig Waste"), poultry, chicken or turkey litter, or a livestock operation (a
  piggery, a feedlot, a hog, pig, swine, poultry, chicken, cattle, livestock or dairy farm, operation or ranch). Word
  boundaries hold: "Hoghway" and "Houghtailing" name no hog. A mention counts only when its part says the waste was
  released: a release word (discharge, spill, overflow, runoff, washed, leak, release, dumped, flowed into,
  contaminated, entered, seeped) with no negation in the three words before it and no future ("Manure did not spill",
  "No manure was released", "will be released": none), whose material is the waste (the material named right after
  the word, else the last one before it; "Oil spilled from a manure truck" is the oil's) or no material at all. An
  operation counts only in a part that names no other material ("Diesel spilled from a tank at a pig farm" is the
  diesel's), and never as a landmark ("former feedlot at end of Olai", "near the piggery": former, old, abandoned,
  near, nearby, behind, beside, next to, across from, adjacent, past). The waste named as equipment or a place ("a
  manure truck", "the manure pile"), a hedge before the mention in its sentence (possible, potentially, may, might,
  could, suspected, likely, probably: "due to possible ... animal fecal matter") and a part about a smell alone do not
  count. A dairy is a farm only by its waste: a dairy named in the event together with a lagoon or a retention pond,
  a part of the dairy's or the pond's sentence releasing it ("Big Island Dairy Wastewater Discharge" ... "wastewater
  lagoons overflow led to discharge to the ocean"), counts. Left out and counted by reason: no livestock waste named;
  a dairy named with no livestock waste ("a wastewater discharge from Meadow Gold Dairy at 826 Cedar Street", a milk
  plant); livestock waste named only as a possibility, only as a smell, with no release, or beside another
  material's release, or as equipment or a place.

Records (one per event id; event id hi-doh-cwb-farm:<id>; event_type farm_release)
  - record_kind agency_record: the Department's own posted advisory (raw.record_kind_basis).
  - The window is the Department's, read as the sewage reader reads it (its helpers imported): status advisory_active
    while the event is Open, advisory_lifted with ended_at closedDate once Closed; started_at and published_at the
    posting (postedDate); source_updated_at updatedOn. The service writes these in UTC with no zone; they are written
    here in Hawaii time (Pacific/Honolulu), minute precision. reported_at is null (the service gives no receipt time);
    raw.started_basis "postedDate". advice_text the Department's own sentences of advice; advice_window_basis says the
    Department keeps its advisory until it cancels it.
  - The water's name from the Department's place fields, as the sewage reader takes them (place: the "Affected waters"
    lines, the water the advice names, locationName, the title's place), with its water records per island.
  - water_reached by the shared clause rules (ia_dnr_focomp_spills.water_reached) over the description; where they
    leave it not stated, the Department's own statement that a water was contaminated with the waste (DOH_CONTAMINATED:
    "Water within Alaialoa Gulch was contaminated with animal waste", no hedge or negation in its clause, the material
    phrase after "with" or "by" opening with the waste, a named water of a water's kind, never a ditch) is yes, quoted; the
    shared rules' no beside such a statement leaves it not stated. The events give no point.
  - material and farm.material_as_written: the words that name the waste, as written ("animal waste; cow manure").
    farm.quantity_as_written: the notice's Volume line as written, or a figure of gallons of the waste in its text
    ("approximately 300 gallons of cow manure"); "undetermined" and the like are the Department's word for no amount.
    volume_gal only for one plain figure of gallons. farm.cause_as_written: the cause field, or the notice's Cause line
    when the field is the Department's "Unconfirmed". farm.facility_as_written: a named dairy, farm, ranch or piggery
    in the text ("Big Island Dairy"). animal by the shared rule (ia_dnr_focomp_spills.animal_of).

Run from pipeline/: python -m ingest.hi_doh_cwb_farm [--at ISO] [--state PATH] [--out PATH] [--file ANSWER]
  --file reads a saved answer of the service (one type) instead of the network (tests, replays), whatever the hour.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, http_get, now_iso, parse_volume_gal, read_json
from common import write_events, write_json
from ingest import hi_doh_cwb_events as H
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "hi-doh-cwb-farm"
URL = H.URL
PORTAL = H.PORTAL
STATE_PATH = BUILD_DIR / "hi-doh-cwb-farm-state.json"
AUTHORITY = "Hawaii Department of Health, Clean Water Branch"
TZ_NAME = "Pacific/Honolulu"
READ_TYPES = ("Sewage Spill",)
MAX_RESULTS = 5000          # asked of the service; a count at or above it is a failed read, never a partial one
MAX_BYTES = 40_000_000      # an answer held to this while it is received (625,377 bytes for 332 events, 2026-12-23)
SHORT_SHARE = 0.9           # a read with fewer events than this share of the last good read's is short
READ_EVERY_H = 23.5         # once a day, counted from each attempt (24 hours less the pipeline's 30 minutes of slack)
RETRY_H = 1                 # after a failed attempt, the next hourly run tries again
PAUSE_S = 1.0               # before each request to the host
RUN_LIMIT_S = 25 * 60       # a run starts no request after this many seconds
HEADERS_JSON = {**HEADERS, "Accept": "application/json"}

# ---------------------------------------------------------------- the farm rule
_ANIMAL = (r"(?:cows?|cattle|calf|calves|heifers?|hogs?|pigs?|swine|sows?|poultry|chickens?|hens?|turkeys?|goats?|"
           r"sheep|horses?|livestock|animals?)")
MANURE_RX = re.compile(rf"\b(?:(?:liquid|solid|dry|wet|raw|fresh|dairy|{_ANIMAL})\s+){{0,2}}manures?\b", re.I)
WASTE_RX = re.compile(rf"\b{_ANIMAL}\s+(?:wastes?|waste\s*water|wastewater|effluent|feces|faeces|excrement|urine|"
                      r"slurry)\b|\b(?:poultry|chicken|turkey)\s+litter\b", re.I)
OPERATION_RX = re.compile(r"\b(?:pigger(?:y|ies)|feedlots?|(?:hog|pig|swine|poultry|chicken|cattle|livestock|dairy)\s+"
                          r"(?:farms?|operations?|ranch(?:es)?))\b", re.I)
DAIRY_RX = re.compile(r"\bdair(?:y|ies)\b", re.I)
HOLDING_RX = re.compile(r"\b(?:(?:waste\s*water|wastewater|effluent|manure)\s+)?(?:lagoons?|retention\s+ponds?)\b", re.I)
SMELL_RX = re.compile(r"\b(?:odou?rs?|smell\w*|stench)\b", re.I)
HEDGE_RX = re.compile(r"\b(?:possibl[ey]|potential(?:ly)?|may|might|could|suspected|likely|probabl[ey])\b", re.I)
# an operation named as a landmark, not as the waste's source ("former feedlot at end of Olai", "near the piggery")
OP_PLACE = re.compile(r"\b(?:former|old|abandoned|near|nearby|behind|beside|next\s+to|across\s+from|adjacent(?:\s+to)?|"
                      r"past)\s+(?:(?:the|a|an)\s+)?(?:[\w'-]+\s+){0,2}$", re.I)
# the waste named as equipment or a place, not as what was released ("a manure truck", "the manure pile")
EQUIPMENT_AFTER = re.compile(r"^\s*(?:or\s+[\w-]+\s+)?(?:trucks?|spreaders?|tankers?|trailers?|haulers?|pumps?|wagons?|"
                             r"vehicles?)\b", re.I)
PLACE_AFTER = re.compile(r"^\s*(?:piles?|heaps?|stacks?|sheds?|areas?)\b", re.I)
RELEASE_RX = re.compile(r"\b(?:discharg\w*|spill\w*|overflow\w*|run-?offs?|ran\s+off|wash(?:ed|es|ing)|leak\w*|"
                        r"releas\w*|dump(?:ed|ing)|flow(?:ed|s|ing)?\s+(?:in)?to|contaminat\w*|entered|seep\w*)", re.I)
# a release said not to have happened, or to come ("Manure did not spill", "No manure was released", "will be released")
NEG_NEAR = re.compile(r"(?:\b(?:no|not|never|nor|none|without|prevent\w*)\b|n't)(?:\s+[\w'-]+){0,3}\s+$", re.I)
FUTURE_NEAR = re.compile(r"\b(?:will|would|shall|going\s+to|about\s+to|plan(?:s|ned)?\s+to|intend(?:s|ed)?\s+to|"
                         r"expected\s+to|scheduled\s+to)\s+(?:[\w'-]+\s+){0,3}$", re.I)
# the materials a release verb can move: the livestock waste, or another material named in the same part
OTHER_MATERIAL = re.compile(r"\b(?:crude|tar|petroleum|kerosene|sewage|septage|transformer|oil|diesel|fuel|gasoline|gas|"
                            r"hydraulic|antifreeze|coolant|milk|whey|silage|fertili[sz]er|ammonia|pesticides?|"
                            r"herbicides?|chemicals?|paint|solvents?)\b", re.I)
PREPOSITION = re.compile(r"\b(?:onto|into|to|on|in|from|at|down|over|out|off|along|when|while|because|due|beside|near|"
                         r"next|behind|by|around|under|across|through|toward|towards|against|past|outside|inside|within|"
                         r"after|before|during)\b", re.I)
# materials joined into one subject or object ("Manure and oil overflowed", "spilled oil and manure")
COORD_GAP = re.compile(r"^\s*(?:,\s*(?:and\s+|or\s+)?|(?:and|or|&|plus)\s+|as\s+well\s+as\s+|along\s+with\s+)"
                       r"(?:[\w-]+\s+){0,2}$", re.I)
JOINED = re.compile(r"\b(?:along\s+with|as\s+well\s+as|together\s+with)\s+(?:[\w,.-]+\s+){0,5}?$", re.I)
REASONS = LeftOutLabels({
    "none": "no livestock waste named",
    "dairy": "a dairy named with no livestock waste",
    "hedged": "livestock waste named only as a possibility",
    "smell": "livestock waste named only as a smell",
    "no_release": "livestock waste or a farm named with no release",
    "other": "livestock waste or a farm named beside another material's release, or as equipment or a place",
})

# the Department's own statement that a water was contaminated with the waste (water_reached, after the shared rules)
_KINDS = r"Gulch|Stream|Bay|Harbor|Harbour|Canal|Pond|River|Lagoon|Cove|Channel|Marina|Estuary|Inlet|Reservoir|Beach"
DOH_CONTAMINATED = re.compile(
    rf"(?:\b(?:the\s+)?waters?\s+(?:with)?in\s+(?:the\s+)?)?(?P<w>(?-i:(?:[A-Z][\w'‘’ʻ-]*\s+){{1,4}}(?:{_KINDS}))|"
    r"(?:the\s+)?(?:ocean|coastal\s+waters?|gulch|stream|bay|harbou?r|canal|pond|river))\s+"
    r"(?:was|were|is|are|has\s+been|have\s+been)\s+contaminated\s+(?:with|by)\s+(?P<m>[^.;\n]+)", re.I)
NEGATED = re.compile(r"\b(?:no|not|never|none)\b|n't", re.I)
# the material phrase opens with the waste ("animal waste due to ...", "the cow manure"); "sand and animal waste" and
# "oil, not animal waste" are another material's
WASTE_LED = re.compile(rf"\s*(?:(?:the|an?|some)\s+)?(?:{MANURE_RX.pattern}|{WASTE_RX.pattern})", re.I)

# quantities: the Volume line, or gallons of the waste in the text
NO_AMOUNT = re.compile(r"^\s*(?:undetermined|unknown|tbd|n/?a|none|not\s+(?:known|determined)|pending|unk\.?)\s*\.?\s*$",
                       re.I)
QTY_RX = re.compile(r"\b(?:(?:approximately|about|an\s+estimated|estimated|roughly|nearly|over|more\s+than|up\s+to)\s+)?"
                    r"\d[\d,]*(?:\.\d+)?\s*(?:gallons?|gal\.?)\s+of\s+(?:the\s+)?[^.;,\n]{0,40}?"
                    r"(?:manure|waste|wastewater|effluent)\b", re.I)
CAUSE_LINE = re.compile(r"(?im)^\s*Cause\s*:\s*(.+?)\s*$")
NO_CAUSE = re.compile(r"^\s*(?:unconfirmed|unknown|undetermined|tbd|n/?a|none)\s*$", re.I)
FACILITY_RX = re.compile(r"(?<![\w'‘’ʻ-])((?-i:(?:[A-Z][\w'‘’ʻ-]*\s+){1,4})(?:Dairy|Dairies|Farms?|Ranch|Piggery|Feedlot))\b")

RECORD_NOTE = ("The Department of Health's Clean Water Branch posts its sewage spill advisories with the place, a "
               "description and the cause. This advisory's own words name livestock waste as the waste released.")
TIME_NOTE = ("The department's list gives the posting, the cancellation and the last update in UTC. They are written "
             "here in Hawaii time.")
WINDOW_BASIS = "the Department keeps the advisory until it cancels it"


def _texts(row: dict) -> list[str]:
    return [str(row.get(k)) for k in ("title", "locationName", "description", "cause") if row.get(k)]


def _materials(text: str) -> list[tuple[int, int, str]]:
    found = [(m.start(), m.end(), "farm") for rx in (MANURE_RX, WASTE_RX) for m in rx.finditer(text)]
    found += [(m.start(), m.end(), "other") for m in OTHER_MATERIAL.finditer(text)]
    return sorted(found)


def subject_kind(before: str) -> str | None:
    """The material that does the action of a verb: the last one named before it, with the materials joined to it
    ("Manure and oil overflowed"): "farm" when the waste is among them, else "other"; None with no material."""
    found = _materials(before)
    if not found:
        return None
    group = [found[-1]]
    for prev in reversed(found[:-1]):
        if not COORD_GAP.match(before[prev[1]:group[-1][0]]):
            break
        group.append(prev)
    return "farm" if any(k == "farm" for _, _, k in group) else "other"


def object_kind(after: str) -> str | None:
    """The material a verb moves as its object: the materials named before the first preposition after it ("spilled
    oil and manure into"), "farm" when the waste is among them; or the waste carried along with it ("spilled ... along
    with many cubic yards of manure")."""
    tail = PREPOSITION.split(after, maxsplit=1)[0]
    kinds = {k for _, _, k in _materials(tail)}
    for st, _, k in _materials(after):
        if k == "farm" and JOINED.search(after[:st]):
            kinds.add("farm")
    return "farm" if "farm" in kinds else "other" if kinds else None


def released(part: str) -> list[str]:
    """What each affirmed release verb of a part moves: "farm", "other" or "" (no material named). A verb with a
    negation within three words before it, or a future, is no release."""
    out = []
    for v in RELEASE_RX.finditer(part):
        before = part[:v.start()]
        if NEG_NEAR.search(before) or FUTURE_NEAR.search(before):
            continue
        obj = object_kind(part[v.end():])
        subj = subject_kind(before)
        out.append(obj or subj or "")          # the object when one is named, else the subject
    return out


def mentions(texts: list[str]) -> list[dict]:
    """Every mention of livestock waste or a farm in the texts: {rule, words, sentence, kind}; kind "release" when it
    counts (the module docstring), else hedged, smell, other or no_release."""
    out = []
    for t in texts:
        for sent in S.clauses(t):
            for part in S.parts(sent):
                moved = released(part)
                for rule, rx in (("manure", MANURE_RX), ("livestock waste", WASTE_RX), ("operation", OPERATION_RX)):
                    for m in rx.finditer(part):
                        before, after = part[:m.start()], part[m.end():]
                        if rule == "operation" and OP_PLACE.search(before):
                            continue
                        if HEDGE_RX.search(sent[:sent.find(part) + m.start()] if part in sent else before):
                            kind = "hedged"
                        elif SMELL_RX.search(part) and not moved:
                            kind = "smell"
                        elif rule != "operation" and (EQUIPMENT_AFTER.match(after) or PLACE_AFTER.match(after)):
                            kind = "other"
                        elif not moved:
                            kind = "no_release"
                        elif rule == "operation":
                            # an operation counts only where the part names no other material ("Diesel spilled from
                            # a tank at a pig farm")
                            kind = "release" if not OTHER_MATERIAL.search(part) else "other"
                        else:
                            kind = "release" if "farm" in moved or "" in moved else "other"
                        out.append({"rule": rule, "words": m.group(0), "sentence": sent, "kind": kind})
    return out


def farm_rule(texts: list[str]) -> dict:
    """{kept: bool, reason (a key of REASONS when left out), found: [mentions that count], words: [the words that name
    the waste, as written]} by the rule of the module docstring."""
    found = mentions(texts)
    counting = [m for m in found if m["kind"] == "release"]
    sents = [s for t in texts for s in S.clauses(t)]
    dairy = [s for s in sents if DAIRY_RX.search(s)]
    holding = [s for s in sents if HOLDING_RX.search(s)]
    dairy_kept = []
    if dairy and holding:
        for s in dict.fromkeys(dairy + holding):
            for part in S.parts(s):
                moved = released(part)
                if not moved or "other" in moved or SMELL_RX.search(part):
                    continue
                for rx in (DAIRY_RX, HOLDING_RX):
                    for m in rx.finditer(part):
                        if not HEDGE_RX.search(part[:m.start()]):
                            dairy_kept.append({"rule": "dairy and its lagoon or pond", "words": m.group(0),
                                               "sentence": s, "kind": "release"})
        if not any(HOLDING_RX.search(d["words"]) for d in dairy_kept):
            dairy_kept = []
    if counting or dairy_kept:
        kept = counting + dairy_kept
        words: list[str] = []
        named = [m for m in counting if m["rule"] != "operation"]
        for m in named or dairy_kept:
            w = m["words"]
            if m["rule"] == "dairy and its lagoon or pond":
                if not HOLDING_RX.fullmatch(w):
                    continue
                held = re.match(r"(waste\s*water|wastewater|effluent|manure)\s+", w, re.I)
                w = held.group(1) if held else w        # "wastewater lagoons": the waste is the wastewater
            if not any(w.lower() in x.lower() for x in words):
                words = [x for x in words if x.lower() not in w.lower()] + [w]
        if not words:
            words = [kept[0]["words"]]
        return {"kept": True, "reason": None, "found": kept, "words": words}
    if found:
        kinds = {m["kind"] for m in found}
        why = next(k for k in ("other", "no_release", "smell", "hedged") if k in kinds)
    else:
        why = "dairy" if dairy else "none"
    return {"kept": False, "reason": why, "found": found, "words": []}


def kept_event(row: dict) -> bool:
    """Whether the farm reader keeps this service event: one of READ_TYPES whose texts the farm rule keeps (read by
    the sewage reader, which leaves such an event to this reader)."""
    return isinstance(row, dict) and row.get("type") in READ_TYPES and farm_rule(_texts(row))["kept"]


# ---------------------------------------------------------------- the network

class AnswerError(ValueError):
    """An answer of the service that cannot be folded (module docstring, Failed reads)."""


def _bounded_body(r, deadline: float | None = None) -> bytes:
    """The answer's body, held to MAX_BYTES and to the run's deadline while it is received."""
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise AnswerError(f"the service's answer states more than {MAX_BYTES} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise AnswerError(f"the service's answer passed {MAX_BYTES} bytes: not read")
        if deadline is not None and time.monotonic() > deadline:
            raise AnswerError("the run's time limit was reached while the answer was received: not read")
        body.append(piece)
    return b"".join(body)


# the fields the service sends with every event (all 1,919 on 2026-12-23; it leaves out a field it holds no value
# for: closedDate, island and locationName are absent from some): an event that lacks one is a changed answer
REQUIRED = ("id", "type", "postedDate", "status", "title", "description", "cause", "updatedOn")
# a kept event's fields that a later answer blanks or leaves out keep their saved values (raw.missing_from_source)
PRESERVE = ("status", "closedDate", "signRemovalDate", "title", "locationName", "description", "cause", "island",
            "updatedOn")


def check_answer(d, typ: str) -> list[dict]:
    """The events of an answer for one type; AnswerError when the answer is not whole (module docstring)."""
    if not isinstance(d, dict) or not isinstance(d.get("list"), list):
        raise AnswerError("the answer is not {page, totalResultsCount, list}")
    total = d.get("totalResultsCount")
    if isinstance(total, bool) or not isinstance(total, int):
        raise AnswerError("the answer gives no count")
    if total >= MAX_RESULTS:
        raise AnswerError(f"the service counts {total} events, more than one answer")
    rows = d["list"]
    if len(rows) != total:
        raise AnswerError(f"the service answered {len(rows)} events where it counts {total}: a short answer")
    ids = set()
    for e in rows:
        if not isinstance(e, dict) or isinstance(e.get("id"), bool) or not isinstance(e.get("id"), int):
            raise AnswerError("the answer holds an event with no id")
        if e["id"] in ids:
            raise AnswerError("the answer lists one event twice: not the service's whole list")
        ids.add(e["id"])
        if any(k not in e for k in REQUIRED):
            raise AnswerError("the answer holds an event without a field the reader reads: a changed answer")
        if e.get("type") != typ:
            raise AnswerError("the answer holds an event of another type than the one asked")
        if H.when(e.get("postedDate")) is None:
            raise AnswerError("the answer holds an event with no posting time")
        for k in ("title", "locationName", "description", "cause"):
            if e.get(k) is not None and not isinstance(e[k], str):
                raise AnswerError("the answer holds an event whose text is not text")
    return rows


def read_type(typ: str, counter: Requests, deadline: float, get=None) -> list[dict]:
    left = deadline - time.monotonic()
    if left <= PAUSE_S:
        raise AnswerError("the run's time limit is reached")
    time.sleep(PAUSE_S)
    if not counter.take():
        raise AnswerError("the run's request budget is spent")
    r = http_get(URL, get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS_JSON,
                 timeout=(20, max(1.0, min(180.0, deadline - time.monotonic()))),
                 params={"type": typ, "maxResults": str(MAX_RESULTS)}, stream=True, allow_redirects=False,
                 request_budget=counter)
    try:
        if r.is_redirect:
            raise AnswerError("the service answered with a redirect")
        r.raise_for_status()
        body = _bounded_body(r, deadline)
    finally:
        r.close()
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise AnswerError("the service did not answer JSON") from e
    return check_answer(d, typ)


# ---------------------------------------------------------------- the state

def keep_saved(row: dict, prev: dict, at: str) -> dict:
    """A kept event's fields (PRESERVE) that this answer leaves empty take their saved values; the closing stays only
    while the event is not open again. Returns {field: the day it was first missing}."""
    missing = dict(prev.get("missing") or {})
    opened = str(row.get("status") or "").lower() == "open"
    for k in PRESERVE:
        if row.get(k) in (None, "", [], {}) and prev["row"].get(k) not in (None, "", [], {}) and \
                not (opened and k in ("closedDate", "signRemovalDate")):
            row[k] = prev["row"][k]
            missing.setdefault(k, at[:10])
        else:
            missing.pop(k, None)
    return missing


def fold(state: dict, rows: list[dict], at: str) -> dict:
    """Merge a whole read (every event of READ_TYPES) into state; AnswerError, before anything is folded, when it holds
    no event or fewer than SHORT_SHARE of the last good read's. Returns the left-out counts by reason."""
    t = state.setdefault("table", {})
    last = t.get("events") or 0
    if not rows:
        raise AnswerError("the service answered no event: the saved events stay")
    if len(rows) < SHORT_SHARE * last:
        raise AnswerError(f"the service lists {len(rows)} events where the last read listed {last}: a short answer, "
                          "the saved events stay")
    saved = state.setdefault("events", {})
    left: dict[str, int] = {}
    seen = set()
    for e in rows:
        row = H.safe_row(e)
        prev = saved.get(str(row["id"]))
        missing = keep_saved(row, prev, at) if prev and prev.get("row") else {}
        rule = farm_rule(_texts(row))
        if not rule["kept"]:
            left[REASONS[rule["reason"]]] = left.get(REASONS[rule["reason"]], 0) + 1
            continue
        rid = str(row["id"])
        seen.add(rid)
        s = saved.setdefault(rid, {"first_seen_at": at})
        s["row"] = row
        if missing:
            s["missing"] = missing
        else:
            s.pop("missing", None)
        s["last_seen_at"] = at
        if str(row.get("status") or "").lower() == "open":
            s["open_seen_at"] = at
        s.pop("gone_at", None)
    for rid, s in saved.items():
        if rid not in seen and not s.get("gone_at"):
            s["gone_at"] = at
    t.pop("last_failure", None)
    t.update(read_at=at, events=len(rows), kept=len(seen), left_out=dict(sorted(left.items())))
    return left


# ---------------------------------------------------------------- the record

def reached(desc: str) -> dict:
    """{answer, words, waterbody_text, hedged_words}: the shared clause rules, then the Department's own statement that
    a water was contaminated with the waste (module docstring)."""
    w = S.water_reached([], [desc])
    said, names = [], []
    for sent in S.clauses(desc):
        for p in S.parts(sent):
            for m in DOH_CONTAMINATED.finditer(p):
                if NEGATED.search(p[:m.start("m")]) or S.HEDGE.search(p) or S.HEARSAY.search(p):
                    continue
                # the material contaminating the water is the livestock waste: named first, with no negation and no
                # other material before it ("contaminated with oil, not animal waste" is the oil's)
                if not WASTE_LED.match(m.group("m")):
                    continue
                said.append(sent)
                if m.group("w")[:1].isupper():
                    names.append(m.group("w").strip())
    said = list(dict.fromkeys(said))
    if w["answer"] == "yes":
        words = ". ".join(dict.fromkeys([w["words"]] + said)) if said else w["words"]
        return {**w, "words": words}
    if said and w["answer"] == "not stated":
        return {"answer": "yes", "words": ". ".join(said),
                "waterbody_text": "; ".join(dict.fromkeys(names)) or w.get("waterbody_text")}
    if said and w["answer"] == "no":
        return {"answer": "not stated", "words": None, "waterbody_text": None,
                "hedged_words": ". ".join(dict.fromkeys(said + [w["words"]]))}
    return w


def quantity(desc: str) -> dict:
    """{quantity_as_written, volume_gal, volume_text, estimate_flag} from the Volume line or gallons of the waste."""
    lines = H.VOLUME_RE.findall(desc or "")
    text = lines[0].strip() if lines else None
    if text and NO_AMOUNT.match(text):
        text = None
    if not text:
        m = QTY_RX.search(desc or "")
        text = m.group(0) if m else None
    if not text:
        return {}
    out = {"quantity_as_written": text}
    if H.GALLONS_RE.search(text) and not H.DATE_IN_TEXT.search(text):
        gal, est = parse_volume_gal(re.sub(r"\s+of\s+.*$", "", text))
        if gal is not None:
            out.update(volume_gal=gal, volume_text=re.sub(r"\s+of\s+.*$", "", text), estimate_flag=est)
    return out


def cause(row: dict) -> str | None:
    c = (row.get("cause") or "").strip()
    if c and not NO_CAUSE.match(c):
        return c
    line = CAUSE_LINE.findall(row.get("description") or "")
    return line[0] if line and not NO_CAUSE.match(line[0]) else None


def facility(texts: list[str]) -> str | None:
    for t in texts:
        m = FACILITY_RX.search(t)
        if m:
            return m.group(1).strip()
    return None


def record(rid: str, saved: dict, at: str, waters) -> dict:
    """The farm_release record of a saved event."""
    row = saved["row"]
    texts = _texts(row)
    desc = row.get("description") or ""
    rule = farm_rule(texts)
    isl = H.island_of(row)
    posted, closed, updated = H.when(row.get("postedDate")), H.when(row.get("closedDate")), H.when(row.get("updatedOn"))
    open_ = str(row.get("status") or "").lower() == "open"
    gone = saved.get("gone_at")
    status = "advisory_active" if open_ else ("advisory_lifted" if closed else "unknown")
    pl = H.place(row, "farm_release", waters, isl)
    material = "; ".join(rule["words"]) or None
    fac = facility(texts)
    animal, animal_basis = S.animal_of(material, None, fac, [desc])
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the words naming the waste", 1)
                        .replace("the incident statement", "the Department's description", 1)
                        .replace("the site's name", "the facility the advisory names", 1))
    w = reached(desc)
    q = quantity(desc)
    farm = {"record_kind": "agency_record", "material_as_written": material, "animal": animal,
            "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w["answer"] == "yes" and w.get("words"):
        farm["water_reached_words"] = w["words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    c = cause(row)
    if c:
        farm["cause_as_written"] = c
    if fac:
        farm["facility_as_written"] = fac
    raw = {"row": row, "state": "HI", "island": H.ISLANDS[isl][0] if isl else None,
           "county": (row.get("island") or {}).get("countyName"), "places": pl["texts"],
           "_water_names": [n["name"] for n in pl["names"]], "match_basis": pl["match_basis"],
           "farm_rule": [{"rule": m["rule"], "words": m["words"], "sentence": m["sentence"]} for m in rule["found"]],
           "record_kind_basis": "the Department's own advisory, posted on its events service",
           "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "started_basis": "postedDate", "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at}
    if row.get("signRemovalDate"):
        raw["sign_removal_hawaii_time"] = row["signRemovalDate"]
    if w["answer"] == "no" and w.get("words"):
        raw["_no_water_reason"] = w["words"]
    elif w["answer"] == "not stated" and w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if w.get("waterbody_text"):
        raw["water_named_in_words"] = w["waterbody_text"]
    if saved.get("missing"):
        raw["missing_from_source"] = dict(saved["missing"])
    if open_ and saved.get("open_seen_at"):
        raw["_last_seen_in_source"] = saved["open_seen_at"]
    if gone:
        raw["no_longer_listed_since"] = gone[:10]
        if open_ and status == "advisory_active":
            raw["_unlisted_since"] = gone
            raw["_end_basis"] = ("the advisory was open at the last read that listed it and is missing from a later "
                                 "complete read; the Department's cancellation was not seen")
            raw["_end_not_confirmed"] = True
    if pl["names"] and not pl["slugs"]:
        raw["unplaced_reason"] = "; ".join(f"{n}: {why}" for n, why in pl["match_basis"].items())
    return event(source_id=SOURCE_ID, source_record_id=rid, event_type="farm_release", status=status,
                 waterbody_text="; ".join(n["name"] for n in pl["names"]) or None, water_slugs=pl["slugs"],
                 water_match="name" if pl["slugs"] else "none", lat=None, lon=None, coord_source=None,
                 started_at=H.iso(posted), ended_at=H.iso(closed) if closed and not open_ else None,
                 time_precision="minute", reported_at=None, published_at=H.iso(posted),
                 source_updated_at=H.iso(updated), fetched_at=saved.get("last_seen_at") or at, material=material,
                 volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag=q.get("estimate_flag") or "unknown", authority=AUTHORITY,
                 advice_text=H.advice(desc), advice_window_hours=None, advice_window_basis=WINDOW_BASIS,
                 source_url=H.EVENT_URL.format(id=rid), raw=raw, parse_error=None, farm=farm)


def records(state: dict, at: str, waters=None) -> list[dict]:
    waters = waters or H.Waters(H.load_hi_waters(), H.national_slugs())
    out = [record(rid, s, at, waters) for rid, s in (state.get("events") or {}).items() if s.get("row")]
    out.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    return out


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _hours_since(a, b: str) -> float:
    try:
        ta = datetime.fromisoformat(str(a).replace("Z", "+00:00"))
        tb = datetime.fromisoformat(str(b).replace("Z", "+00:00"))
    except ValueError:
        return float("inf")
    if ta.tzinfo is None or tb.tzinfo is None:
        return float("inf")
    return (tb - ta).total_seconds() / 3600


def due(state: dict, at: str) -> bool:
    """Whether a read is due: never attempted, or the last attempt READ_EVERY_H hours or more before `at` (an attempt
    in the future, a clock set back, is no attempt); RETRY_H after an attempt that failed."""
    t = state.get("table") or {}
    h = _hours_since(t.get("checked_at"), at)
    return not (0 <= h < (RETRY_H if t.get("last_failure") else READ_EVERY_H))


def main(argv=None, get=None, waters=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    saved_file = _arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    counter, note = Requests(len(READ_TYPES)), "not due"
    deadline = time.monotonic() + RUN_LIMIT_S
    table = state.setdefault("table", {})
    if saved_file or due(state, at):
        note = "failed"
        if not saved_file:
            table["checked_at"] = at
        try:
            if saved_file:
                d = json.loads(Path(saved_file).read_text(encoding="utf-8"))
                rows = check_answer(d, READ_TYPES[0])
            else:
                rows = [e for typ in READ_TYPES for e in read_type(typ, counter, deadline, get)]
            fold(state, rows, at)
            note = f"read: {len(rows)} events"
        except (requests.RequestException, ValueError, OSError) as e:
            state.setdefault("table", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    errors = []
    last_failure = (state.get("table") or {}).get("last_failure")
    if last_failure:
        errors.append(f"events: {last_failure.get('reason')}")
    recs = records(state, at, waters)
    write_json(state_path, state)
    meta = {"registry_ids": [SOURCE_ID], "endpoint": URL, "portal": PORTAL, "types_read": list(READ_TYPES),
            "requests": counter.made, "table": {"note": note, **(state.get("table") or {})},
            "records": len(recs), "left_out": (state.get("table") or {}).get("left_out") or {},
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "UTC in the service, written in Hawaii time (Pacific/Honolulu)", "errors": errors[:10],
            "cadence": f"one request per type read once in {READ_EVERY_H} hours; no request between"}
    if not (state.get("table") or {}).get("read_at"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: events {note}; {len(recs)} records; {counter.made} requests")
    return 0 if (state.get("table") or {}).get("read_at") else 1


if __name__ == "__main__":
    sys.exit(main())
