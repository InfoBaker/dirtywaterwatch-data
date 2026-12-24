"""Maine DEP's spill reports (the HOSS bulk tables) that name manure or another livestock waste, as reported farm waste
releases -> data/build/events/me-dep-hoss-spills-farm.json.

Source (registry me-dep-hoss-spills-farm; public, no sign-in)
  The Department of Environmental Protection's bulk tables of its spill reports, https://www.maine.gov/dep/ftp/hoss/
  (the directory's own notice: "Documents shared at maine.gov/dep/ftp are publicly available and are updatable only by
  authorized State of Maine staff"). The readme (2014) gives each table's fields; the tables are star-separated, with
  no header, joined on the spill number (office letter, sequence, year: "P-458-2006"), and a text that holds a line
  break goes on over the next lines. The code sheet the readme names (hosscodesheet.pdf) defines the codes.
  Read here (sizes 2026-12-19): spill_report.txt (the final reports, 36 fields, 30 MB), spill_report_narrative.zip (the
  responders' narratives, 31 MB; the member read is the newest spill_report_narrative.txt in it, 54 MB expanded),
  report_product_found.txt (the products found, 9 fields), report_inc_medium.txt (the media affected), spill_log.txt
  (the log of calls, 26 fields: the reported date, and a note for calls with no final report yet) and
  report_spill_point.txt (points; not the readme's layout: a CSV with a header and LATITUDE and LONGITUDE, last
  written 2024-03-16). Not read: report_contact.txt (a release record needs no contact list), the employee, change log,
  attachment, tank, recovery and file tables.

Requests (each counted in meta.requests; PAUSE_S between two; RUN_LIMIT_S a run)
  Once in CHECK_EVERY_H hours (counted from each attempt; RETRY_H after an attempt that failed), a GET of each of the
  six files with the validators of the last good read (If-None-Match, If-Modified-Since). Every 304: nothing changed,
  no more requests. Any other answer: the files that answered 304 are asked again whole (the tables are read together),
  each answer streamed to a scratch file and held to MAX_BYTES while it is received, the zip's member to MAX_EXPANDED
  while it is expanded; the scratch files are removed when the run ends. A run starts no request after RUN_LIMIT_S (25
  minutes) and gives a request no more time than is left. The whole history is read every time a file changes (each
  weekly export rewrites them all).

Failed reads (the saved reports stay; meta.errors and table.last_failure; the feed's health is false)
  A read fails, and nothing of it is folded, when a request fails or answers an error or a redirect, an answer passes
  its bound or the run's time limit while it is received, the zip holds no narrative member, a table's usual field count is not its own (FIELDS) or more than
  ODD_SHARE of its rows (and more than ODD_MIN) have another count (a line that opens with a spill number and a star
  opens a row; a row short of its fields is left out, and the table's saved part of that spill number stands whole: a
  cut product row never loses the product saved beside a complete one), the point file's header is not POINT_HEADER, or a table holds fewer than
  SHORT_SHARE (nine tenths) of the rows of the last good read. A report the rule kept that a good read no longer
  holds or keeps keeps its record: raw.no_longer_listed_since (the day of that read) and raw.last_seen_in_source.

Selection (fixed words, never a model; every report or call from FROM_DAY, 2000-01-01: the spill date, else the
reported date, else the spill number's year)
  The waste words (WASTE): manure, an animal's or livestock's (cow, cattle, dairy, hog, pig, swine, horse) waste,
  wastewater, effluent, slurry or feces, poultry, chicken or turkey litter or feces ("chicken waste" alone is a food
  plant's word too: P-928-2012, chicken parts from a processor). A report is kept when:
  1. a product found names one (PRODUCT_OTHER "manure" under code 55, "NON-CHEMICAL NON-OIL SPECIFIED IN REPORT");
  2. a sentence of the responder's narrative or of the call's log note says the waste was released: a release verb
     (spilled, spilling, discharged, released, leaked, lost, washed, ran, flowed, dumped, overflowed, entered, moved
     into, seeped; "dump truck" is a truck) whose subject or object is the waste ("Several tons of chicken manure also spilled out of the
     trailer dump", "The spilled cow manure was removed", "liquid manure was discharged down the embankment"), the waste
     joined to the released material ("Some diesel fuel spilled ... along with many cubic yards of chicken manure"),
     the waste as the object of "spread" ("The accident spread chicken manure ... onto the lawn"), or an amount of the
     waste sent to a place ("1000 gals of manure to forested wetland area"); a verb with a negation in the three words
     before it, or a future, is no release ("Manure did not spill", "No manure was released", "will be released"); or
  3. a sentence identifies the reported material as the waste ("He reported it to be cow manure", "the pile ... was
     chicken manure").
  A mention does not count in a part of a sentence (ia_dnr_focomp_spills.clauses and parts) about a smell alone, that
  names it as equipment or its work (a manure truck, spreader, tanker, trailer, pump; landspreading), that hedges it
  (the shared HEDGE words: may, possibly, likely, apparently ...) or tells someone's concern or complaint (concern,
  complained, complaints, alleged). A release in the part counts before what follows ("A manure lagoon overflowed into
  the stream", "The manure spilled while crews used sand to contain it"). Then a mention is no release when it names
  the waste as a place (a manure pile, pit, storage, shed, area; "pile of manure"; amongst, near, next to, adjacent)
  or as a cleanup or soil material, the word governing the waste (mixed, treated, amended, incorporated, tilled,
  added, using, used, filled, compost, bank, cushion, fertilized within eight words before it; "was added", "to
  build", "and mix" right after it). A release verb whose own material is another
  (the nearest material before it, or right after it as its object: "a truck lost approximately 20 gallons of diesel
  fuel") is that material's release. A report whose media are only the air (Atmosphere, Indoor Air Quality: the code
  sheet's media) is a smell alone. Left out and counted by reason: oil, fuel or hydraulic fluid from a manure truck,
  spreader or pit pump; manure used as a cleanup material; named only as a place; a smell alone; named only as a
  possibility or a concern; named for something else; before 2000.

Records (one per spill number; event id me-dep-hoss-spills-farm:<number>; event_type farm_release; status unknown; no
end)
  - record_kind: complaint when DEP's own fields record no spill (the report's media are only "None", which the code
    sheet defines as "NO SPILL HAS OCCURED") or the call has no final report (a log entry alone); agency_record
    otherwise: DEP's final report of a release it responded to (raw.record_kind_basis says which).
  - Times, Maine's clock (America/New_York), days only (the tables give MM/DD/YYYY): started_at ACTUAL_SPILL_DATETIME
    unless its date-unknown flag is T (the log's LOG_SPILL_DATETIME for a call with no report), raw.started_basis
    "ACTUAL_SPILL_DATETIME"; reported_at the log's LOG_REPORTED_DATETIME.
  - water_reached: "yes" where the report's media name a water (Inland Surface Water, Coastal Water: the code sheet's
    words quoted; it counts sewers as inland surface water), the medium quoted first; otherwise the shared clause
    rules over the narrative and the log note; otherwise "not stated". The water's name: the report's LOCATION_NAME
    when it is a named water by the shared naming rule ("UNNAMED TRIB TO SOUTH PAERLY BROOK"), else a name the shared
    rules read.
  - The point: report_spill_point.txt's LATITUDE and LONGITUDE for the spill number, as given, inside Maine (its
    Census outline when the status build's outline file is on the machine, else MAINE_BOX).
  - material and farm.material_as_written: the words that name the waste, as written. farm.quantity_as_written: the
    product rows that name the waste or that are code 55 (the material specified in the report) with nothing in
    PRODUCT_OTHER, amount and unit as written, a 0 amount read as none; else the amount in a log note or narrative ("1000 gals of manure").
    farm.cause_as_written SPILL_CAUSE_VALUE unless it says no cause or unknown. animal by the shared rule.
  - The narrative and the log note are DEP's, kept as written in raw (names included: published as the source wrote
    them); the place as written (LOCATION_NAME, LOCATION_DESCRIPTION, the town).

Run from pipeline/: python -m ingest.me_dep_hoss_spills_farm [--at ISO] [--state PATH] [--out PATH] [--dir DIR]
  --dir reads the six files from a folder instead of the network (tests, replays), whatever the hour.
"""
from __future__ import annotations

import csv
import io
import re
import shutil
import sys
import tempfile
import time
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, http_get, now_iso, parse_volume_gal
from common import read_json, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "me-dep-hoss-spills-farm"
BASE = "https://www.maine.gov/dep/ftp/hoss/"
SEARCH = "https://www.maine.gov/dep/hoss/search.php"
STATE_PATH = BUILD_DIR / "me-dep-hoss-spills-farm-state.json"
AUTHORITY = "Maine Department of Environmental Protection, spill reports"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
FROM_DAY = "2000-01-01"
FILES = {"report": "spill_report.txt", "narrative": "spill_report_narrative.zip", "product": "report_product_found.txt",
         "medium": "report_inc_medium.txt", "log": "spill_log.txt", "point": "report_spill_point.txt"}
FIELDS = {"report": 36, "product": 9, "medium": 3, "log": 26}
NARRATIVE_MEMBER = "spill_report_narrative.txt"
POINT_HEADER = ["SpillNumber", "DateReported", "Note", "Product", "ProductNote", "Town", "Location", "LATITUDE",
                "LONGITUDE"]
MAX_BYTES = 200_000_000     # each answer held to this while it is received (the largest, 31 MB, 2026-12-19)
MAX_EXPANDED = 400_000_000  # the zip's member held to this while it is expanded (54 MB)
ODD_SHARE = 0.001           # a table with more rows of another field count than this share (and ODD_MIN) is changed
ODD_MIN = 3
SHORT_SHARE = 0.9
CHECK_EVERY_H = 23.5        # the conditional requests once a day (the export is weekly)
RETRY_H = 6                 # after a failed attempt (a whole read is about 95 MB)
PAUSE_S = 1.0
RUN_LIMIT_S = 25 * 60
MAINE_BOX = (-71.2, 42.9, -66.8, 47.5)
NUMBER = re.compile(r"[A-Z]{1,2}-\d{1,6}-(\d{4})")
START = re.compile(r"^([A-Z]{1,2}-\d{1,6}-\d{4})\*")
DAY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")

# report fields (readme)
R_DATE, R_DATE_UNKNOWN, R_LOC_NAME, R_LOC_DESC = 7, 8, 10, 11
R_TOWN, R_TOWN_LOCAL, R_STATE, R_TYPE, R_REPORTER, R_DETECT, R_INC_LOC, R_SOURCE, R_CAUSE = 13, 14, 15, 25, 27, 29, 31, 33, 35
# log fields
L_VOID, L_TYPE, L_SPILL, L_SPILL_DATE_UNKNOWN, L_REPORTED, L_PRODUCT, L_LOC, L_TOWN, L_NOTE = 1, 11, 12, 14, 15, 17, 21, 22, 25

# ---------------------------------------------------------------- the rule
_WASTE = (r"(?:(?:(?:liquid|liquified|liquefied|solid|dry|wet|raw|fresh|ripe|old|chicken|poultry|cow|cattle|dairy|hog|"
          r"pig|swine|horse|sheep|goat|turkey)\s+){0,2}manures?\b|\bmanur(?:ed|ing)\b|\b(?:animal|livestock|cow|cattle|"
          r"dairy|hog|pig|swine|horse)\s+(?:wastes?|waste\s*water|wastewater|effluent|slurry|feces|faeces)\b|"
          r"\b(?:poultry|chicken|turkey)\s+(?:litter|feces|faeces)\b)")
WASTE = re.compile(rf"\b{_WASTE}", re.I)
PREFILTER = re.compile(r"manur|(?:animal|livestock|cow|cattle|dairy|hog|pig|swine|horse)\s+(?:waste|effluent|slurry|feces|"
                       r"faeces)|(?:poultry|chicken|turkey)\s+(?:litter|feces|faeces)", re.I)
RELEASE = re.compile(r"\b(?:spill(?:ed|ing|s)?|spilt|discharg(?:ed|es|ing|e)|releas(?:ed|es|ing|e)|leak(?:ed|ing|s)?|"
                     r"lost|wash(?:ed|es|ing)|ran|run(?:ning|s)?|flow(?:ed|ing|s)?|dump(?:ed|ing)|"
                     r"overflow(?:ed|ing|s)?|enter(?:ed|ing|s)|moved\s+into|seep(?:ed|ing|s)?)\b", re.I)
SPREAD = re.compile(r"\bspread\s+(?:(?:the|some|a|its)\s+)?(?=" + _WASTE + ")", re.I)
AMOUNT_TO = re.compile(r"\b\d[\d,.]*\s*(?:gal\w*|gallons?|yards?|yds?\.?|cu\.?\s*yds?\.?|cubic\s+yards?|tons?|lbs?\.?|"
                       r"pounds?)\s+of\s+(?:[\w-]+\s+){0,2}?" + _WASTE + r"\s+(?:to|into|onto|in)\b", re.I)
IDENTIFIED = re.compile(r"\b(?:was|were|is|are|be|been)\s+(?:(?:a|an|the|all|just|only|some)\s+)?" + _WASTE, re.I)
# the waste used as a cleanup or soil material: the word governs the waste, within eight words before it ("mixed with
# wood chips, old horse manure", "treated in place using manure") or right after it ("Manure was added", "manure to
# build a bio-pile", "a load of manure and mix it")
CLEANUP_BEFORE = re.compile(r"\b(?:mix(?:ed|ing|es)?|treat(?:ed|ing|ment)?|amend\w*|incorporat\w*|till(?:ed|ing)?|"
                            r"rototill\w*|add(?:ed|ing)?|using|used|use|filled|compost\w*|bank\w*|cushion\w*|"
                            r"fertiliz\w*)\b(?:\s+[^\s]+){0,8}?\s+$", re.I)
CLEANUP_AFTER = re.compile(r"^\s*(?:\([^)]*\)\s*)?(?:(?:was|were|is)\s+(?:then\s+)?(?:added|used|mixed|incorporated|"
                           r"tilled)\b|to\s+(?:build|bank|cushion|treat|put\s+in)\b|and\s+(?:mix|till|spread\s+it)\b)",
                           re.I)
# a release said not to have happened, or to come ("Manure did not spill", "No manure was released", "will be released")
NEG_NEAR = re.compile(r"(?:\b(?:no|not|never|nor|none|without|prevent\w*)\b|n't)(?:\s+[\w'-]+){0,3}\s+$", re.I)
FUTURE_NEAR = re.compile(r"\b(?:will|would|shall|going\s+to|about\s+to|plan(?:s|ned)?\s+to|intend(?:s|ed)?\s+to|"
                         r"expected\s+to|scheduled\s+to)\s+(?:[\w'-]+\s+){0,3}$", re.I)
PREPOSITION = re.compile(r"\b(?:onto|into|to|on|in|from|at|down|over|out|off|along|when|while|because|due|beside|near|"
                         r"next|behind|by|around|under|across|through|toward|towards|against|past|outside|inside|within|"
                         r"after|before|during)\b", re.I)
# materials joined into one subject ("Manure and oil overflowed")
COORD_GAP = re.compile(r"^\s*(?:,\s*(?:and\s+|or\s+)?|(?:and|or|&|plus)\s+|as\s+well\s+as\s+|along\s+with\s+)"
                       r"(?:[\w-]+\s+){0,2}$", re.I)
PLACE_AFTER = re.compile(r"^\s*(?:piles?|pits?|storage|sheds?|areas?|stacks?|bunkers?|barns?|lagoons?|yards?|"
                         r"corner)\b", re.I)
PLACE_BEFORE = re.compile(r"(?:\b(?:piles?|heaps?|stacks?)\s+of\s+|\b(?:amongst|among|near|next\s+to|adjacent(?:\s+to)?|"
                          r"beside|around|nearby)\s+(?:(?:the|a|an|some|old)\s+)?)$", re.I)
EQUIPMENT_AFTER = re.compile(r"^\s*(?:or\s+[\w-]+\s+)?(?:trucks?|spreaders?|spreading|tankers?|trailers?|haulers?|pumps?|"
                             r"wagons?|vehicles?|truck\s+wreck|rollover)\b", re.I)
EQUIPMENT_BEFORE = re.compile(r"\b(?:land\s*spread\w*)\s*\(?\s*$", re.I)
# the waste as a load ("hauling chicken manure", "a dumptruck load of manure"): it can be what a release verb moves;
# with none, the report is a truck's
CARGO = re.compile(r"\b(?:hauling|hauled|carrying|carried|transporting|delivering|delivered)\s+(?:(?:a|the|some|its)\s+)?"
                   r"(?:(?:dump\s*)?(?:truck)?load\s+of\s+)?$|\bload\s+of\s+$", re.I)
CONCERN = re.compile(r"\b(?:concern\w*|complain\w*|alleg\w*|worried|suspect\w*)\b", re.I)
SMELL = re.compile(r"\b(?:odou?rs?|smell\w*|stench|stink\w*|foul)\b", re.I)
AIR_MEDIA = {"Atmosphere", "Indoor Air Quality"}
WATER_MEDIA = {"Inland Surface Water", "Coastal Water"}
CODE_SHEET_MEDIA = {
    "Inland Surface Water": "All waters within the state that is not coastal waters or groundwater. Sewers are "
                            "considered inland surface water.",
    "Coastal Water": "All waters of the State within the rise and fall of the tide and to a distance of 12 miles from "
                     "the coastline of the state",
}
NO_SPILL = "NO SPILL HAS OCCURED"           # the code sheet's own spelling, for medium "None"
NO_CAUSE = {"", "Other - No Cause", "Other - Unknown"}
PRODUCT_SPECIFIED = "55"                     # NON-CHEMICAL NON-OIL SPECIFIED IN REPORT
REASONS = LeftOutLabels({
    "equipment": "oil, fuel or hydraulic fluid from a manure truck, spreader or pit pump",
    "cleanup": "manure used as a cleanup or soil material",
    "place": "manure named only as a place",
    "smell": "a smell alone",
    "possibility": "manure named only as a possibility or a concern",
    "other": "manure named for something else",
    "early": f"before {FROM_DAY}",
    "void": "a voided call",
})
RECORD_NOTE = ("The Maine Department of Environmental Protection posts its spill reports for bulk download: the "
               "responder's narrative, the products found, the media affected and the dates. This record's own words "
               "name manure or another livestock waste as released.")
TIME_NOTE = "The tables give days only; each is read as that day in Maine."


class TableError(ValueError):
    """A read of the tables that cannot be folded (module docstring, Failed reads)."""


def _materials(text: str) -> list[tuple[int, int, str]]:
    found = [(m.start(), m.end(), "farm") for m in WASTE.finditer(text)]
    found += [(m.start(), m.end(), "farm" if m.group("farm") else "other") for m in S.MATERIAL_WORD.finditer(text)]
    found += [(m.start(), m.end(), "other") for m in re.finditer(r"\b(?:crude|tar|petroleum|kerosene|sewage|septage|"
                                                                r"transformer)\b", text, re.I)]
    return sorted(found)


def _material_of(text: str) -> str | None:
    """The material doing the action of the verb after the text: the last one named, with the materials joined to it
    ("Manure and oil overflowed"): "farm" when the waste is among them, else "other"; None with no material."""
    found = _materials(text)
    if not found:
        return None
    group = [found[-1]]
    for prev in reversed(found[:-1]):
        if not COORD_GAP.match(text[prev[1]:group[-1][0]]):
            break
        group.append(prev)
    return "farm" if any(k == "farm" for _, _, k in group) else "other"


def _first_material(text: str) -> str | None:
    """The materials of a verb's object (the text before its first preposition): "farm" when the waste is among them
    ("spilled oil and manure into"), else "other"; None with no material."""
    kinds = {k for _, _, k in _materials(text)}
    return "farm" if "farm" in kinds else "other" if kinds else None


def mention_kind(part: str, m: re.Match) -> str:
    """What one mention of the waste in a part of a sentence is: release, identified, or a left-out reason key."""
    before, after = part[:m.start()], part[m.end():]
    if SMELL.search(part) and not RELEASE.search(part):
        return "smell"
    if EQUIPMENT_AFTER.match(after) or EQUIPMENT_BEFORE.search(before):
        return "equipment"
    if S.HEDGE.search(part) or CONCERN.search(part):
        return "possibility"
    for x in (AMOUNT_TO.search(part), SPREAD.search(part)):
        if x and not NEG_NEAR.search(part[:x.start()]) and not FUTURE_NEAR.search(part[:x.start()]):
            return "release"                    # "The crew did not spread manure", "will spread manure": no release
    for v in RELEASE.finditer(part):
        prior = part[:v.start()]
        if NEG_NEAR.search(prior) or FUTURE_NEAR.search(prior):
            continue                            # "Manure did not spill", "No manure was released"
        # the verb's own material: right after it as its object (before a preposition), else the nearest before it
        tail = PREPOSITION.split(part[v.end():], maxsplit=1)[0]
        obj = _first_material(tail)
        subj = _material_of(prior)
        mover = obj or subj
        # the waste carried with the released material ("spilled ... along with many cubic yards of chicken manure")
        joined = re.search(r"\b(?:along\s+with|as\s+well\s+as|together\s+with)\s+(?:[\w,.-]+\s+){0,5}$",
                           part[:m.start()]) and m.start() > v.end() and not PLACE_AFTER.match(after)
        if mover == "farm" or joined:
            return "release"
    if PLACE_AFTER.match(after) or PLACE_BEFORE.search(before):
        return "place"
    if CLEANUP_BEFORE.search(before) or CLEANUP_AFTER.match(after):
        return "cleanup"
    if IDENTIFIED.search(part):
        return "identified"
    return "equipment" if CARGO.search(before) else "other"


def classify(texts: list[str]) -> dict:
    """{kept, reason, found: [{kind, words, sentence}]} over the narrative and the log note (module docstring)."""
    found = []
    for t in texts:
        for sent in S.clauses(t or ""):
            for p in S.parts(sent):
                for m in WASTE.finditer(p):
                    found.append({"kind": mention_kind(p, m), "words": m.group(0).strip(), "sentence": sent})
    counting = [f for f in found if f["kind"] in ("release", "identified")]
    if counting:
        return {"kept": True, "reason": None, "found": counting}
    if not found:
        return {"kept": False, "reason": None, "found": []}
    kinds = {f["kind"] for f in found}
    reason = next(k for k in ("equipment", "smell", "place", "possibility", "cleanup", "other") if k in kinds)
    return {"kept": False, "reason": reason, "found": found}


# ---------------------------------------------------------------- the tables

def star_rows(path: Path, n: int, cut: set | None = None) -> tuple[dict[str, list[str]], Counter]:
    """{spill number: fields} of a star table and the count of rows by field count. A line that opens with a spill
    number and a star opens a row; any other line goes on from the row before it (a text that holds a line break). A
    row with fewer than n fields (a cut row) is counted and left out, its spill number added to cut, so its saved
    values stand."""
    out, counts, cur = {}, Counter(), None

    def close(text):
        r = text.split("*")
        counts[len(r)] += 1
        if len(r) >= n:
            out.setdefault(r[0], r)
        elif cut is not None:
            cut.add(r[0])

    with open(path, encoding="latin-1", newline="") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if START.match(line):
                if cur is not None:
                    close(cur)
                cur = line
            elif cur is not None:
                cur += "\n" + line
    if cur is not None:
        close(cur)
    return out, counts


def star_lines(path: Path, n: int, cut: set | None = None) -> tuple[list[list[str]], Counter]:
    """Every row of a star table with several rows per number (products, media); a cut row is left out and its spill
    number added to cut."""
    rows, counts = [], Counter()
    with open(path, encoding="latin-1", newline="") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line:
                continue
            if not START.match(line) and rows:
                rows[-1][-1] += "\n" + line
                continue
            r = line.split("*")
            counts[len(r)] += 1
            rows.append(r)
    if cut is not None:
        cut.update(r[0] for r in rows if len(r) < n)
    return [r for r in rows if len(r) >= n], counts


def check_counts(name: str, counts: Counter) -> None:
    total = sum(counts.values())
    if not total:
        raise TableError(f"{FILES[name]} holds no row")
    usual = counts.most_common(1)[0][0]
    if usual != FIELDS[name]:
        raise TableError(f"{FILES[name]}'s rows have {usual} fields, not {FIELDS[name]}: a changed table, not read")
    if total - counts[usual] > max(ODD_MIN, ODD_SHARE * total):
        raise TableError(f"{FILES[name]} has too many rows of another field count: a changed table, not read")


def fix_report(r: list[str]) -> list[str]:
    """A report row with stars in its free text (P-368-2016: a location name typed with degree marks as stars) read
    back into its 36 fields: the extra stars put in the location name (fields 11 to 36 read from the right), or, when
    that leaves the town code and the state where they cannot be, in the material disposal text (fields 1 to 22 from
    the left, 24 to 36 from the right). A short row is filled with empty fields."""
    n = FIELDS["report"]
    if len(r) <= n:
        return r + [""] * (n - len(r))
    extra = len(r) - n
    a = r[:10] + ["*".join(r[10:11 + extra])] + r[11 + extra:]
    if re.fullmatch(r"\d{5}|", a[12]) and re.fullmatch(r"[A-Z]{2}|", a[R_STATE]):
        return a
    return r[:22] + ["*".join(r[22:23 + extra])] + r[23 + extra:]


def narrative_member(zf: zipfile.ZipFile) -> zipfile.ZipInfo:
    members = [i for i in zf.infolist() if i.filename.lower().rsplit("/", 1)[-1] == NARRATIVE_MEMBER]
    if not members:
        raise TableError("the narrative archive holds no narrative file")
    m = max(members, key=lambda i: (i.date_time, i.filename))
    if m.file_size > MAX_EXPANDED:
        raise TableError(f"the narrative file states more than {MAX_EXPANDED} bytes: not read")
    return m


def narratives(path: Path) -> tuple[dict[str, str], int]:
    """({number: narrative} of the narratives the prefilter keeps, how many narratives in all): the newest member,
    bounded while it is expanded; a line that opens with a spill number and a star starts a narrative (75,996 such
    lines, every one a number of the report or log tables, on 2026-12-19)."""
    out, total, cur, buf, n = {}, 0, None, [], 0
    with zipfile.ZipFile(path) as zf:
        info = narrative_member(zf)
        with zf.open(info) as raw:
            for bline in raw:
                n += len(bline)
                if n > MAX_EXPANDED:
                    raise TableError(f"the narrative file passed {MAX_EXPANDED} bytes while expanded: not read")
                line = bline.decode("latin-1").rstrip("\r\n")
                m = START.match(line)
                if m:
                    if cur is not None:
                        text = "\n".join(buf)
                        if PREFILTER.search(text):
                            out[cur] = (out[cur] + "\n\n" + text) if cur in out else text
                    cur, buf = m.group(1), [line[m.end():]]
                    total += 1
                elif cur is not None:
                    buf.append(line)
    if cur is not None:
        text = "\n".join(buf)
        if PREFILTER.search(text):
            out[cur] = (out[cur] + "\n\n" + text) if cur in out else text
    return out, total


def points(path: Path) -> tuple[dict[str, dict], int]:
    with open(path, encoding="latin-1", newline="") as f:
        rd = csv.reader(f)
        head = next(rd, None)
        if head != POINT_HEADER:
            raise TableError(f"{FILES['point']}'s header is not the one the reader knows: a changed file, not read")
        out, n = {}, 0
        for r in rd:
            if not r:
                continue
            n += 1
            if len(r) == len(POINT_HEADER):
                out.setdefault(r[0], dict(zip(POINT_HEADER, r)))
    return out, n


def read_tables(paths: dict[str, Path]) -> dict:
    """Every table read whole from its file, selected (module docstring): {reports: {number: saved}, left_out,
    counts}. TableError when a table is not one the reader reads."""
    cuts = {"report": set(), "log": set(), "products": set(), "media": set()}
    rep, rc = star_rows(paths["report"], FIELDS["report"], cuts["report"])
    check_counts("report", rc)
    log, lc = star_rows(paths["log"], FIELDS["log"], cuts["log"])
    check_counts("log", lc)
    nars, ntotal = narratives(paths["narrative"])
    if not ntotal:
        raise TableError("the narrative file holds no narrative")
    prows, pc = star_lines(paths["product"], FIELDS["product"], cuts["products"])
    check_counts("product", pc)
    mrows, mc = star_lines(paths["medium"], FIELDS["medium"], cuts["media"])
    check_counts("medium", mc)
    pts, ptotal = points(paths["point"])
    products: dict[str, list] = {}
    for r in prows:
        products.setdefault(r[0], []).append(r)
    media: dict[str, list] = {}
    for r in mrows:
        media.setdefault(r[0], []).append(r[2] if len(r) > 2 else "")
    cand = set(nars) | {k for k, r in log.items() if PREFILTER.search(" ".join(r[L_PRODUCT:]))} | \
        {k for k, rs in products.items() if any(PREFILTER.search(" ".join(r[2:4])) for r in rs)}
    kept, left = {}, Counter()
    for num in sorted(cand):
        r = fix_report(rep[num]) if num in rep else None
        lg = log.get(num)
        texts = [nars.get(num) or "", (lg[L_NOTE] if lg and len(lg) > L_NOTE else "")]
        by_product = [p for p in products.get(num, []) if PREFILTER.search(" ".join(p[2:4]))]
        c = classify(texts)
        meds = [m for m in media.get(num, []) if m]
        if lg and lg[L_VOID] == "T" and not r:
            left[REASONS["void"]] += 1
            continue
        if not by_product and meds and set(meds) <= AIR_MEDIA:
            c = {"kept": False, "reason": "smell", "found": c["found"]}
        if not (by_product or c["kept"]):
            if c["reason"]:
                left[REASONS[c["reason"]]] += 1
            continue
        day = report_day(num, r, lg)
        if day < FROM_DAY:
            left[REASONS["early"]] += 1
            continue
        kept[num] = {"report": r, "log": lg, "narrative": nars.get(num), "products": products.get(num, []),
                     "media": meds, "point": pts.get(num), "found": c["found"], "by_product": bool(by_product),
                     "cut": sorted(k for k, nums in cuts.items() if num in nums)}
    counts = {"report": len(rep), "log": len(log), "narrative": ntotal, "product": len(prows), "medium": len(mrows),
              "point": ptotal}
    return {"reports": kept, "left_out": dict(sorted(left.items())), "counts": counts}


def report_day(num: str, r: list[str] | None, lg: list[str] | None) -> str:
    """The day the floor reads: the spill date, else the reported date, else the spill number's year."""
    for v, unknown in ((r[R_DATE] if r else "", r[R_DATE_UNKNOWN] if r else ""),
                       (lg[L_SPILL] if lg else "", lg[L_SPILL_DATE_UNKNOWN] if lg else ""),
                       (lg[L_REPORTED] if lg else "", "")):
        d = day_of(v)
        if d and unknown != "T":
            return d
    m = NUMBER.fullmatch(num)
    return f"{m.group(1)}-01-01" if m else "0000-01-01"


def day_of(v: str | None) -> str | None:
    m = DAY.fullmatch((v or "").strip())
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date().isoformat()
    except ValueError:
        return None


def day_iso(d: str | None) -> str | None:
    if not d:
        return None
    y, mo, da = (int(x) for x in d.split("-"))
    return datetime(y, mo, da, tzinfo=TZ).isoformat()


# ---------------------------------------------------------------- the network

def _get(url: str, counter: Requests, deadline: float, headers: dict, dest: Path, get=None) -> tuple[int, dict]:
    """(status, validators) of one GET, the body streamed to dest and held to MAX_BYTES."""
    if deadline - time.monotonic() <= PAUSE_S:
        raise TableError("the run's time limit is reached")
    time.sleep(PAUSE_S)
    if not counter.take():
        raise TableError("the run's request budget is spent")
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers={**BROWSER_HEADERS, **headers},
                 timeout=(20, max(1.0, min(600.0, deadline - time.monotonic()))), stream=True, allow_redirects=False,
                 request_budget=counter)
    try:
        if r.is_redirect:
            raise TableError("the host answered with a redirect")
        if r.status_code == 304:
            return 304, {}
        r.raise_for_status()
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > MAX_BYTES:
            raise TableError(f"an answer states more than {MAX_BYTES} bytes: not read")
        n = 0
        with open(dest, "wb") as f:
            for piece in r.iter_content(1 << 16):
                n += len(piece)
                if n > MAX_BYTES:
                    raise TableError(f"an answer passed {MAX_BYTES} bytes: not read")
                if time.monotonic() > deadline:
                    raise TableError("the run's time limit was reached while an answer was received: not read")
                f.write(piece)
        return r.status_code, {"etag": r.headers.get("ETag"), "last_modified": r.headers.get("Last-Modified"),
                               "length": n}
    finally:
        r.close()


def fetch(state: dict, counter: Requests, deadline: float, tmp: Path, get=None) -> tuple[dict | None, dict]:
    """({name: path} of the six files when one changed, else None; {name: validators})."""
    saved = (state.get("files") or {}) if (state.get("table") or {}).get("read_at") else {}
    paths, valid, unchanged = {}, {}, []
    for name, fname in FILES.items():
        v = saved.get(name) or {}
        h = {}
        if v.get("etag"):
            h["If-None-Match"] = v["etag"]
        if v.get("last_modified"):
            h["If-Modified-Since"] = v["last_modified"]
        status, val = _get(BASE + fname, counter, deadline, h, tmp / fname, get)
        if status == 304:
            unchanged.append(name)
            valid[name] = v
        else:
            paths[name], valid[name] = tmp / fname, val
    if not paths:
        return None, valid
    for name in unchanged:
        status, val = _get(BASE + FILES[name], counter, deadline, {}, tmp / FILES[name], get)
        if status == 304:
            raise TableError("the host answered 304 to a request without validators")
        paths[name], valid[name] = tmp / FILES[name], val
    return paths, valid


# ---------------------------------------------------------------- the state

KEPT_PARTS = ("report", "log", "narrative", "products", "media", "point")


def fold(state: dict, read: dict, at: str, valid: dict | None = None) -> None:
    """Merge a whole read into state; TableError, before anything is folded, when a table holds fewer than SHORT_SHARE
    of the last good read's rows. A kept report's part (its report row, log row, narrative, products, media or point)
    that a later read lacks keeps its saved value, with the day it was first missing (raw.missing_from_source); a
    saved report no longer kept is marked gone (raw.no_longer_listed_since)."""
    t = state.setdefault("table", {})
    last = t.get("counts") or {}
    short = [k for k, n in read["counts"].items() if last.get(k) and n < SHORT_SHARE * last[k]]
    if short:
        raise TableError(f"{', '.join(FILES[k] for k in short)} holds fewer rows than the last read: a short answer, "
                         "the saved reports stay")
    saved = state.setdefault("reports", {})
    for num, r in read["reports"].items():
        s = saved.setdefault(num, {"first_seen_at": at})
        missing = dict(s.get("missing") or {})
        for k in KEPT_PARTS:
            if (not r.get(k) or k in (r.get("cut") or [])) and s.get(k):
                r = {**r, k: s[k]}                     # a part a later read lacks keeps its saved value
                missing.setdefault(k, at[:10])
            elif r.get(k):
                missing.pop(k, None)
        s.update(r)
        if missing:
            s["missing"] = missing
        else:
            s.pop("missing", None)
        s["last_seen_at"] = at
        s.pop("gone_at", None)
    for num, s in saved.items():
        if num not in read["reports"] and not s.get("gone_at"):
            s["gone_at"] = at
    t.pop("last_failure", None)
    t.update(read_at=at, counts=read["counts"], kept=len(read["reports"]), left_out=read["left_out"])
    if valid is not None:
        state["files"] = valid


# ---------------------------------------------------------------- the record

def _named_water(text: str | None) -> str | None:
    if not text:
        return None
    reading = S.normalise_caps(text)
    m = S.NAMED_CASE.search(reading) if reading else None
    if not m:
        return None
    named = re.match(S.NAMED_WATER, reading[m.start():], re.I) and S._named(m.group(0))
    return text[m.start():m.end()].strip() if named else None


def words_of(saved: dict) -> list[str]:
    words: list[str] = []
    for w in [p[3] for p in saved.get("products") or [] if PREFILTER.search(" ".join(p[2:4]))] + \
             [f["words"] for f in saved.get("found") or []]:
        w = (w or "").strip()
        if w and not any(w.lower() in x.lower() for x in words):
            words = [x for x in words if x.lower() not in w.lower()] + [w]
    return words


def quantity(saved: dict) -> dict:
    rows = [p for p in saved.get("products") or [] if PREFILTER.search(" ".join(p[2:4])) or
            (p[1] == PRODUCT_SPECIFIED and not p[3].strip())]
    said = []
    for p in rows:
        try:
            amount = float(p[4]) if p[4].strip() else 0.0
        except ValueError:
            amount = 0.0
        if amount > 0:
            said.append((f"{p[4].strip()} {p[6].strip()}".strip(), amount, p[5].strip()))
    out = {}
    if said:
        out["quantity_as_written"] = "; ".join(t for t, _, _ in said)
        if len(said) == 1 and said[0][2] == "G":
            gal, est = parse_volume_gal(said[0][1])
            if gal is not None:
                out.update(volume_gal=gal, volume_text=f"{said[0][0]}",
                           estimate_flag="estimated" if rows[0][7].upper() == "ESTIMATE" else "unknown")
        return out
    for t in (saved.get("log") or [""] * 26)[L_NOTE:L_NOTE + 1] + [saved.get("narrative") or ""]:
        m = AMOUNT_TO.search(t or "")
        if m:
            out["quantity_as_written"] = re.sub(r"\s+(?:to|into|onto|in)$", "", m.group(0).strip())
            break
    return out


def reached(saved: dict) -> dict:
    texts = [t for t in (saved.get("narrative"), (saved.get("log") or [None] * 26)[L_NOTE]) if t]
    w = S.water_reached([], texts)
    water_media = [m for m in saved.get("media") or [] if m in WATER_MEDIA]
    if water_media:
        said = "; ".join(f"Medium: {m}" for m in dict.fromkeys(water_media))
        words = f"{said}. {w['words']}" if w["answer"] == "yes" and w.get("words") else said
        return {"answer": "yes", "words": words, "waterbody_text": w.get("waterbody_text")}
    return w


_OUTLINES: dict = {}


def state_outline(state: str):
    """The state's Census outline when the outline file is on this machine (the status build's file), else None."""
    if state not in _OUTLINES:
        try:
            from ingest import waters_extra as WX
            from ingest import waters_from_nhd as WFN
            _OUTLINES[state] = WFN.read_state_outlines({state}, zip_path=WX.states_zip(download=False)).get(state)
        except Exception:                       # no file here: the box alone, and the status build checks again
            _OUTLINES[state] = None
    return _OUTLINES[state]


def in_state(lat: float, lon: float) -> bool:
    """Inside Maine: its outline, with the status build's slack (provisional_outfalls.coord_problem), when the outline
    file is here; else inside MAINE_BOX."""
    x0, y0, x1, y1 = MAINE_BOX
    if not (x0 <= lon <= x1 and y0 <= lat <= y1):
        return False
    g = state_outline("ME")
    if g is None:
        return True
    from build import provisional_outfalls as P
    return P.coord_problem(lat, lon, "ME", {"ME": g}) is None


def record(num: str, saved: dict, at: str) -> dict:
    r, lg = saved.get("report"), saved.get("log")
    meds = saved.get("media") or []
    words = words_of(saved)
    material = "; ".join(words) or None
    narrative = saved.get("narrative")
    note = lg[L_NOTE] if lg and len(lg) > L_NOTE else None
    animal, animal_basis = S.animal_of(material, None, None, [t for t in (narrative, note) if t])
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the words naming the waste", 1)
                        .replace("the incident statement", "the responder's narrative", 1)
                        .replace("a staff note", "the log's note", 1))
    w = reached(saved)
    q = quantity(saved)
    if r is None:
        kind, basis = "complaint", "a call DEP logged, with no final report posted"
    elif meds and set(meds) == {"None"}:
        kind, basis = "complaint", (f'the report\'s medium is "None", which DEP\'s code sheet defines as "{NO_SPILL}": '
                                    "a call DEP took, with no release recorded")
    else:
        kind, basis = "agency_record", "DEP's final report of a release its responder recorded"
    farm = {"record_kind": kind, "material_as_written": material, "animal": animal, "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w["answer"] == "yes" and w.get("words"):
        farm["water_reached_words"] = w["words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    cause = r[R_CAUSE].strip() if r else ""
    if cause and cause not in NO_CAUSE:
        farm["cause_as_written"] = cause
    if r is not None:
        started_day = day_of(r[R_DATE]) if r[R_DATE_UNKNOWN] != "T" else None
        started_basis = "ACTUAL_SPILL_DATETIME"
    else:
        started_day = day_of(lg[L_SPILL]) if lg and lg[L_SPILL_DATE_UNKNOWN] != "T" else None
        started_basis = "LOG_SPILL_DATETIME"
    reported_day = day_of(lg[L_REPORTED]) if lg else None
    water = _named_water(r[R_LOC_NAME] if r else None) or (w.get("waterbody_text") if w["answer"] == "yes" else None)
    lat = lon = None
    pt = saved.get("point")
    if pt:
        try:
            la, lo = float(pt["LATITUDE"]), float(pt["LONGITUDE"])
            if in_state(la, lo):
                lat, lon = la, lo
        except (TypeError, ValueError, KeyError):
            pass
    raw = {"spill_number": num, "state": "ME", "record_kind_basis": basis, "record_note": RECORD_NOTE,
           "time_zone": TZ_NAME, "time_note": TIME_NOTE, "started_basis": started_basis if started_day else None,
           "reported_precision": "day" if reported_day else None, "media": meds, "narrative": narrative,
           "log_note": note, "products": [{"code": p[1], "value": p[2], "other": p[3], "amount": p[4], "unit": p[6],
                                          "qualifier": p[7], "primary": p[8]} for p in saved.get("products") or []
                                         if len(p) >= 9],
           "farm_rule": ([{"rule": "product", "words": p[3] or p[2]} for p in saved.get("products") or []
                          if PREFILTER.search(" ".join(p[2:4]))] +
                         [{"rule": f["kind"], "words": f["words"], "sentence": f["sentence"]}
                          for f in saved.get("found") or [] if f["kind"] in ("release", "identified")]),
           "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at, "lookup": f"HOSS search ({SEARCH}), spill number {num}"}
    if r is not None:
        raw.update(location_name=r[R_LOC_NAME] or None, location_description=r[R_LOC_DESC] or None,
                   town=r[R_TOWN] or None, town_local_name=r[R_TOWN_LOCAL] or None, state_province=r[R_STATE] or None,
                   spill_type=r[R_TYPE] or None, reporter_type=r[R_REPORTER] or None,
                   detection_method=r[R_DETECT] or None, incident_location=r[R_INC_LOC] or None,
                   spill_source=r[R_SOURCE] or None, spill_cause=r[R_CAUSE] or None)
    if lg is not None:
        raw.update(log_spill_type=lg[L_TYPE] or None, log_reported_product=lg[L_PRODUCT] or None,
                   log_location=lg[L_LOC] or None, log_town=lg[L_TOWN] or None)
    if lat is not None:
        raw["point_basis"] = ("DEP's point for the spill report, as given (its point file, reported "
                              f"{pt.get('DateReported')})")
    if any(m in CODE_SHEET_MEDIA for m in meds):
        raw["medium_definitions"] = {m: CODE_SHEET_MEDIA[m] for m in meds if m in CODE_SHEET_MEDIA}
    if w["answer"] == "no" and w.get("words"):
        raw["_no_water_reason"] = w["words"]
    elif w["answer"] == "not stated" and w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    if saved.get("missing"):
        raw["missing_from_source"] = {FILES.get({"products": "product", "media": "medium"}.get(k, k), k): d
                                      for k, d in saved["missing"].items()}
    return event(source_id=SOURCE_ID, source_record_id=num, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=day_iso(started_day), ended_at=None, time_precision="day",
                 reported_at=day_iso(reported_day), published_at=None, source_updated_at=None,
                 fetched_at=saved.get("last_seen_at") or at, material=material, volume_gal=q.get("volume_gal"),
                 volume_text=q.get("volume_text"), estimate_flag=q.get("estimate_flag") or "unknown",
                 authority=AUTHORITY, advice_text=None, source_url=BASE, raw=raw, parse_error=None, farm=farm)


def records(state: dict, at: str) -> list[dict]:
    out = [record(num, s, at) for num, s in (state.get("reports") or {}).items()]
    out.sort(key=lambda r: (r["started_at"] or r["reported_at"] or "", r["event_id"]), reverse=True)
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
    t = state.get("table") or {}
    h = _hours_since(t.get("checked_at"), at)
    return not (0 <= h < (RETRY_H if t.get("last_failure") else CHECK_EVERY_H))


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    folder = _arg(argv, "--dir")
    state = read_json(state_path, {}) or {}
    counter, note = Requests(2 * len(FILES)), "not due"
    deadline = time.monotonic() + RUN_LIMIT_S
    table = state.setdefault("table", {})
    if folder or due(state, at):
        note = "failed"
        if not folder:
            table["checked_at"] = at
        tmp = Path(tempfile.mkdtemp(prefix="me-hoss-"))
        try:
            if folder:
                paths, valid = {k: Path(folder) / v for k, v in FILES.items()}, None
            else:
                paths, valid = fetch(state, counter, deadline, tmp, get)
            if paths is None:
                note = "unchanged"
                state["table"].pop("last_failure", None)
            else:
                read = read_tables(paths)
                fold(state, read, at, valid)
                note = f"read: {read['counts']['report']} reports, {len(read['reports'])} kept"
        except (requests.RequestException, ValueError, OSError, zipfile.BadZipFile, csv.Error, KeyError,
                IndexError) as e:
            state.setdefault("table", {})["last_failure"] = {"at": at, "reason": error_text(e)}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    errors = []
    lf = (state.get("table") or {}).get("last_failure")
    if lf:
        errors.append(f"tables: {lf.get('reason')}")
    recs = records(state, at)
    write_json(state_path, state)
    kinds = [r["farm"]["record_kind"] for r in recs]
    meta = {"registry_ids": [SOURCE_ID], "directory": BASE, "files": list(FILES.values()), "requests": counter.made,
            "table": {"note": note, **(state.get("table") or {})}, "records": len(recs),
            "agency_records": kinds.count("agency_record"), "complaints": kinds.count("complaint"),
            "left_out": (state.get("table") or {}).get("left_out") or {},
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "days only, each read as that day in Maine (America/New_York)", "errors": errors[:10],
            "cadence": f"a conditional request per file once in {CHECK_EVERY_H} hours; the six files whole when one "
                       "changed"}
    if not (state.get("table") or {}).get("read_at"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: tables {note}; {len(recs)} records ({kinds.count('complaint')} complaints); "
          f"{counter.made} requests")
    return 0 if (state.get("table") or {}).get("read_at") else 1


if __name__ == "__main__":
    sys.exit(main())
