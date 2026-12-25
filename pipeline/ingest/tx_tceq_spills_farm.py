"""Emergency response spills reported to the Texas Commission on Environmental Quality (TCEQ) whose material or account
names manure or other livestock waste, as farm waste releases -> data/build/events/tx-tceq-spills-farm.json.

Source (registry tx-tceq-spills-farm; public, no sign-in, no token)
  TCEQ's table "Texas Commission on Environmental Quality - Emergency Response Spills" on the state's open-data portal
  (https://data.texas.gov/dataset/xagr-a3x2; SODA https://data.texas.gov/resource/xagr-a3x2.json): "Emergency Response
  Spills received by the TCEQ are assigned an Incident Tracking Number. The information submitted by the reporting
  party is documented and associated to that unique number and then further investigated. An Incident Tracking Number
  may be listed more than once if there are multiple Customer Names, Released Materials, Media, and/or Effects." (the
  table's description, read 2026-12-23). Update Frequency "Daily"; attribution "Office of Compliance & Enforcement"; no
  licence stated; 46,986 rows.

What is read (CANDIDATES, the service's own query, its count checked)
  Every row whose Material Released (material_name), Incident Description (description, "Brief summary of the
  description provided by the responsible party or complainant") or Incident Comment (comments) holds one of
  CANDIDATE_WORDS, lower-cased: manure and its spellings, litter, slurry, milk house, lagoon, effluent and its
  spellings, silage, carcass, CAFO, AFO, animal, livestock, feedlot and feed yard, lot water, and the animal words
  (dairy, cattle, cow, calf, heifer, steer, beef, hog, swine, pig, pork, finisher, farrow, poultry, chicken, turkey,
  broiler, pullet, layer, horse, equine, sheep, lamb, goat; hen, sow and egg as words, between spaces or opening the
  field, since inside other words they are in nearly every row). Every word the farm rule below takes holds one of them, and an incident whose farm words
  hold none is not kept (covered), so the query asks for everything the rule can keep. Read whole, paged, the count
  checked. Most candidates are not farm waste (a road named Hogaboom, a Dairy Queen, slurry oil, a diesel spill at a
  feed yard), so each incident is classified by fixed words (farm_class). Incidents that began (or, with no start, were received) before
  FROM_DAY (2000-01-01) are counted by year in meta.left_out_before and not published.

Which incidents are farm waste (farm_class: fixed words, never a model)
  An incident is kept when
    1. a Material Released line is livestock waste by its name (the Illinois reader's line_kind, ingest/il_iema_hazmat.py:
       "Manure"), or
    2. a clause of the account (description and comments, cut by the Missouri reader's own_clauses,
       ingest/mo_dnr_merlin.py) affirms a release of livestock waste by the Missouri reader's evidence_in (a release
       verb, no negation, livestock waste by its own name or an animal word that qualifies a waste word: "pig manure
       entering stream", "an unknown amount of manure and urine, were spilled", "horse manure was discharged"), with
       three limits: a question is no evidence ("crude oil? used oil? gasoline? manure?"); "slurry" and "litter" are
       livestock waste only beside an animal word or manure ("chicken litter", "hog slurry"; never "slurry oil", "lime
       slurry", "titanium dioxide slurry"); a clause whose only livestock word is "dairy" is no evidence where any
       affirmed clause of the account names a plant or processing (a dairy plant's wastewater) and the clause itself
       names no farm, lagoon, feedlot, CAFO, barn, pasture, herd or cattle (FARM_SOURCE: "Dairy wastewater spilled
       from the farm lagoon" stays evidence beside "A nearby processing plant was unaffected"), and an operation's waste
       ("wastewater" beside "dairy" or "CAFO") counts only when the incident's coded material is none, Other, Unknown,
       Agricultural waste or livestock waste (a coded diesel, milk or silver spill beside "Dairy Ashford" is that
       material's); a clause whose only livestock words are meat or eggs ("rancid beef waste") is a food's, never
       evidence. Where no clause is evidence and the coded material is one of those, each whole sentence is read
       by the same limits for livestock waste by its own name, so a subject and its verb cut into two parts by "and"
       still count ("an unknown amount of manure and urine, were spilled");
    3. and it is not an odour or air report: a coded material ODORS, or kept only by the account (rule 2) where every
       evidence clause spreads, applies or puts manure on land and names no water, ditch, drain or runoff, and no row's
       Receiving Water Body names a water ("Caller stated the neighbors rumored that someone is spreading turkey manure
       on a field", "BELIEVES MAXIM EGG FARM IS SPREADING CHICKEN MANURE IN A RURAL AREA"): an odour or nuisance call
       about land application.
  Not kept (counted in meta.left_out by reason, with the incident numbers in meta.left_out_ids): odour_or_air (rule 3,
  and an account with no evidence whose sentence names livestock waste beside an odour, a smell or burning: "the
  neighbor is fertilizing with turkey manure and the odors are terrible"),
  carcasses (a coded material Dead Livestock or a carcass line and no livestock waste), processing (evidence tied to
  processing in its clause: "Pilgrims Pride ... poultry process water", "organic slurry (paunch)"), and
  not_livestock_waste: every other candidate (oil, fuel, fire and plant effluent rows that only name a farm, an animal or
  a road).

Records (one per Incident Tracking Number, incid_track_num; event id tx-tceq-spills-farm:<number>; event_type
farm_release, status "unknown", no end)
  - farm.record_kind by who speaks in the row (the shared who_speaks, ingest/ia_dnr_focomp_spills.py; raw.
    record_kind_basis quotes the words that decided): "agency_record" where TCEQ's own words (Incident Comment and
    Incident Action Taken, the parts that relay another's account taken out, and the description's sentences with
    TCEQ's staff as the subject) record what its staff saw, measured or confirmed ("There was an estimated 2000 gallons of the manure entered into Cottonwood Creek", "The investigators
    documented slurry application to the field"), or where the row says the responsible party reported its own spill;
    "complaint" where the row gives another person's account (a complaint, a complainant, a private citizen, a
    neighbour, an anonymous caller: "Complaint about neighbor with pot belly pigs ...", "Ann Example, a private
    citizen, called with an initial notification of a spill", "This complaint has been referred to the TCEQ Region 13
    Waste Section"; a finding another agency reported, "the Texas Railroad Commission investigated and reported that
    they believed the discharge to be manure", is that agency's belief written in the caller's account, no finding of
    TCEQ's); where the row does not say who reported it, "agency_record", TCEQ's incident record with its tracking
    number.
  - Water reached (farm.water_reached), never by a model: for an agency record, "yes" where Receiving Water Body
    (rcv_wtr_body_txt, TCEQ's own field, "Waters of the state impacted or potentially impacted by the spill incident")
    names a water, the field quoted in water_reached_words ("Receiving Water Body: Cottonwood Creek"); a value names a
    water when it holds a water's word and no negation (WATER_FIELD), so "NA", "None", blanks, "No water impacted",
    "GROUND" and "Storm Drain" name none. For a complaint, and for a row that holds another person's account
    whatever its kind, the field is filled on that account: it stays in raw (receiving_water_as_written,
    raw.receiving_water_note) and decides nothing.
    Otherwise the shared clause rules (ingest/ia_dnr_focomp_spills.py water_reached_own) read TCEQ's own Incident
    Comment and Incident Action Taken (comments, action) only, the parts that relay another's account ("Mr. Example
    indicated that ...") taken out, and the sentences of the description in which TCEQ's staff speak ("Investigators
    responded to a complaint and noted manure entering ..."), never the caller's account; with no words that settle it, "not
    stated". The drain words likewise (drain_entered). Media (media_name) is TCEQ's "organizational unit divided
    between Air, Waste, and Water", not the medium: it stays in raw as written and decides nothing.
  - waterbody_text, for an agency record: Receiving Water Body (rcv_wtr_body_txt, "Waters of the state impacted or
    potentially impacted by the spill incident") as written, the first of the incident's rows that names a water; a
    value of no water ("NA", "N/A", "None", "none`", "Unknown", blank: the Michigan reader's NO_WATER_NAME) is nothing;
    with none written, the waters the shared rules name in a yes. A complaint names no water.
  - Point: Latitude and Longitude (lat_dec_coord_num, long_dec_coord_num, "Latitude coordinates, as provided") as
    given, when both are numbers inside Texas's box (TX_BOX); else none, and raw.point_basis says why. A point in the
    narrative text is not read. raw.point_basis: TCEQ does not say whether the point is the spill's or the site's.
  - started_at: Incident Start Date (start_dt, "Date the incident started"; raw.started_basis "incident");
    reported_at: Incident Received Date (rcvd_dt, "Date TCEQ received the incident information"). The portal states
    no time zone: the values are read on Texas's clock (America/Chicago), said on the record (raw.time_note); a value
    with a time other than midnight is read to the minute, a value of midnight as the day (every value of 2026-12-23
    is midnight). Incident Status and its date are raw only, never an end.
  - material: every Material Released as written; farm.material_as_written the livestock waste lines; the quantity of
    those lines as written, one per row of a livestock waste material (Material Released Amount and Unit of Measure:
    "9000 GALLONS", "100.00 GALLONS"; an amount of 0, none, or one that is not a plain number of at most twelve digits
    and six decimals is no quantity), volume_gal their sum when every such line is in GALLONS.
  - farm.facility_as_written: Regulated Entity Name as written, unless it is TCEQ's placeholder ("GENERIC INCIDENT ZIP
    CODE 75758"); the customer name, the addresses, the account (description) with the caller's name, and the source
    stay in raw as written.
  - animal by the shared animal_of on the materials, the account and TCEQ's texts and the entity's name.
  - raw.county "<Name> County" places the record on the county's list; source_url the table's query for the number.

Saved state and failed reads (data/build/tx-tceq-spills-farm-state.json): as ingest/tx_tceq_complaints_livestock.py
  (fold_groups): a request that fails, an answer that cannot be used, a short or changed paged read, a run past WALL_S,
  fewer rows or incidents than SHORT_SHARE (nine tenths) of the last good read's or of the saved ones still listed, or
  a field the reader uses (FILLED) filled on fewer rows than SHORT_SHARE of the last good read's share: refused, the
  saved incidents stay. A row an incident no longer holds is kept (raw.rows_from_an_earlier_read) and still read, so a
  WATER row dropped in a re-read keeps its answer; an incident a good read no longer holds keeps its record
  (raw.no_longer_listed_since, raw.last_seen_in_source).

What a run costs (meta.requests): once in CHECK_H (20) hours, counted from each attempt: the count and one page per
  5,000 candidate rows (one page on 2026-12-23): 2 requests a day. Each answer is held to MAX_BYTES while it is
  received; a read stops after WALL_S seconds.

Run from pipeline/: python -m ingest.tx_tceq_spills_farm [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--file ROWS.json]
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, now_iso, read_json, stamp, write_events
from common import write_json
from ingest import ia_dnr_focomp_spills as S
from ingest import il_iema_hazmat as L
from ingest import mi_egle_peas_farm as MI
from ingest import mo_dnr_merlin as M
from ingest import socrata_query as Q
from ingest import tx_tceq_complaints_livestock as C
from ingest import tx_transforms as TXT
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "tx-tceq-spills-farm"
DATASET = "xagr-a3x2"
URL = f"https://data.texas.gov/resource/{DATASET}.json"
PAGE = f"https://data.texas.gov/dataset/{DATASET}"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
AUTHORITY = "Texas Commission on Environmental Quality, emergency response spills"
CREDIT = "Texas Commission on Environmental Quality, Emergency Response Spills (data.texas.gov)"
FROM_DAY = "2000-01-01"
# the public phrase of each left-out reason (meta.left_out; the codes stay in meta.left_out_ids and the classes)
LEFT_OUT_WORDS = LeftOutLabels({
    "not_livestock_waste": "no livestock waste named",
    "odour_or_air": "an odor, burning or manure on land with no water named",
    "carcasses": "dead livestock or a carcass",
    "processing": "a processing plant's water or meat waste",
})
# every word the farm rule takes (a livestock waste by its name, an animal word, a livestock source) holds one of these;
# an incident is kept only when its farm words hold one (covered), so the query and the rule agree
CANDIDATE_WORDS = ("manure", "manuer", "manouer", "litter", "slurry", "milk house", "milkhouse", "lagoon", "effluent",
                   "effulent", "afluent", "silage", "carcass", "afo", "animal", "livestock", "feedlot", "feed lot",
                   "feed yard", "feedyard", "lot water", "dairy", "cattle", "cow", "calf", "calves", "heifer",
                   "beef", "hog", "swine", "pig", "pork", "poultry", "chicken", "turkey", "broiler", "pullet", "horse",
                   "equine", "sheep", "lamb", "goat", "steer", "layer", "finisher", "farrow",
                   # the short animal words between spaces (alone they are inside "when", "then", "sown", "legged")
                   " hen ", " hens ", " sow ", " sows ", " egg ", " eggs ")
TEXT_FIELDS = ("material_name", "description", "comments")
# a short word also where it opens the field ("Hen waste ..."), as covered reads it
WHERE = "(" + " OR ".join([f"lower({f}) like '%{w}%'" for w in CANDIDATE_WORDS for f in TEXT_FIELDS] +
                          [f"lower({f}) like '{w.lstrip()}%'" for w in CANDIDATE_WORDS if w.startswith(" ")
                           for f in TEXT_FIELDS]) + ")"
MAX_BYTES = 40_000_000      # one page's answer
WALL_S = 300
AMOUNT = re.compile(r"\d{1,12}(?:\.\d{1,6})?")    # a plain amount; anything else is no quantity
CHECK_H = 20
SHORT_SHARE = 0.9
NEEDED = ("incid_track_num", "material_name", "description", "comments", "action", "media_name", "rcv_wtr_body_txt",
          "start_dt", "rcvd_dt", "status_cd", "status_dt", "amt_num", "uom_cd", "reg_ent_name", "princ_name",
          "loc_cnty_name", "lat_dec_coord_num", "long_dec_coord_num", "near_city_name", "source")
FILLED = NEEDED             # every field the reader reads is checked for continuity
TX_BOX = (25.8, 36.6, -106.7, -93.5)    # south, north, west, east, a little beyond the state's edges
GENERIC_ENTITY = re.compile(r"^\s*GENERIC\s+INCIDENT\b", re.I)
MEDIA_FIELD = "TCEQ organizational unit divided between Air, Waste, and Water"
TIME_NOTE = ("The table states no time zone; its dates and times are read on Texas's clock ({zone}). A value of "
             "midnight is read as the day.")
ZONE = C.ZONE
POINT_BASIS = ("Latitude and Longitude as TCEQ gives them (\"Latitude coordinates, as provided\"); TCEQ does not say "
               "whether the point is the spill's or the site's")
RECORD_NOTE = ("TCEQ's emergency response record of a spill reported to it, by the responsible party, an official or "
               "the public, with TCEQ's own comment and action.")
# record_kind by who speaks in the row (the shared who_speaks): TCEQ's staff, the responsible party, or another person
KIND_BASIS = {
    "agency": "TCEQ's own words record what its staff saw, measured or confirmed: \"{words}\"",
    "party": "the responsible party's own report of its spill, as the row says: \"{words}\"",
    "official": "an official's own report of the spill, as the row says: \"{words}\"",
    "other": "another person's account, with no finding of TCEQ's in the row: \"{words}\"",
    None: "TCEQ's incident record with its tracking number; the row does not say who reported the spill",
}
RECEIVING_ON_ACCOUNT = ("TCEQ's Receiving Water Body is filled on another person's account; the record names the "
                        "water only from TCEQ's own finding")

# ---------------------------------------------------------------- which incidents are farm waste
# "slurry" and "litter" stand for livestock waste only beside an animal word or manure (the 25 characters before them)
_BARE = re.compile(r"\b(?:slurry|litter)\b", re.I)
_QUALIFIER = re.compile(rf"\b(?:{L._ANIMAL}|{L._MANURE}|animal)\b[\w\s,&/-]{{0,25}}$", re.I)
DAIRY_ONLY = re.compile(r"^dair(?:y|ies)\b", re.I)
MEAT_ONLY = re.compile(r"^(?:beef|pork|eggs?)\b", re.I)
# a material whose only livestock word is meat or eggs ("Beef waste", "Waste Beef"): a food's waste
MEAT_MATERIAL = re.compile(r"\b(?:beef|pork|eggs?)\b", re.I)
OTHER_THAN_MEAT = re.compile(rf"\b(?:{L._MANURE}|litter|slurry|lagoons?|feed\s*-?\s*lots?|"
                             r"hogs?|swine|pigs?|cattle|cows?|dair(?:y|ies)|steers?|heifers?|calf|calves|poultry|"
                             r"chickens?|turkeys?|broilers?|horses?|livestock)\b", re.I)
OPERATION_WORDS = ("wastewater", "waste water", "waste", "wastes", "effluent", "sludge", "lagoon", "lagoons", "pit",
                   "pits", "basin", "basins")
OPEN_CODES = re.compile(r"^\s*(?:other(?:\s+material)?|unknown(?:\s+substance)?|agricultural\s+waste)?\s*$", re.I)
ODOUR_CODE = re.compile(r"^\s*odou?rs?\s*$", re.I)
LAND_VERB = re.compile(r"\b(?:spread\w*|appl(?:y|ies|ied|ying|ication)|fertili[sz]\w*|putting)\b", re.I)
LAND_WATER = re.compile(r"\b(?:creeks?|rivers?|streams?|ponds?|lakes?|tanks?|ditch(?:es)?|waters?|run\s*-?\s*offs?|"
                        r"running\s+off|drain\w*)\b", re.I)


def covered(words) -> bool:
    """Whether the words that kept an incident hold a CANDIDATE_WORDS word, as the query reads them."""
    t = " " + " ".join(str(w) for w in words).lower() + " "     # a word opening the text, as the query asks
    return any(w in t for w in CANDIDATE_WORDS)


FARM_SOURCE = re.compile(r"\b(?:farms?|lagoons?|feed\s*-?\s*lots?|cafos?|barns?|pastures?|livestock|cattle|cows?|"
                         r"heifers?|calves|herd)\b", re.I)


def masked(text: str) -> str:
    """A text with each "slurry" and "litter" that no animal word or manure qualifies written "material"."""
    t = text or ""
    return _BARE.sub(lambda m: m.group(0) if _QUALIFIER.search(t[max(0, m.start() - 40):m.start()]) else "material",
                     t)


def _asked(pieces: list[str]) -> list[str]:
    """The pieces of a text cut at each question mark, the questions left out."""
    return [q.strip() for p in pieces for q in re.split(r"(?<=\?)\s*", p) if q.strip() and not q.rstrip().endswith("?")]


def account_texts(rows: list[dict]) -> list[str]:
    return list(dict.fromkeys(t for r in rows for t in (C.clean(r.get("description")), C.clean(r.get("comments")))
                              if t))


def account_clauses(rows: list[dict]) -> list[str]:
    """The account's clauses (the Missouri reader's own_clauses), slurry and litter masked, questions left out."""
    return [c for t in account_texts(rows) for c in _asked(M.own_clauses(masked(t)))]


def account_sentences(rows: list[dict]) -> list[str]:
    """The account's whole sentences (the shared clauses, before they are cut into parts), masked, questions left
    out."""
    return [c for t in account_texts(rows) for c in _asked(S.clauses(masked(t)))]


def farm_class(rows: list[dict]) -> dict:
    """{kept, reason, rule, words, lines} of an incident's rows (module docstring); an incident whose farm words hold
    no CANDIDATE_WORDS word is not kept (the query never asks for it)."""
    c = _farm_class(rows)
    if c["kept"] and not covered(c["words"]):
        return {"kept": False, "reason": "not_livestock_waste", "rule": None, "lines": [], "words": c["words"]}
    return c


def _farm_class(rows: list[dict]) -> dict:
    mats = list(dict.fromkeys(m for m in (C.clean(r.get("material_name")) for r in rows) if m))
    kinds = {m: L.line_kind(m) for m in mats}
    meat = [m for m in mats if kinds[m] == "livestock" and MEAT_MATERIAL.search(m) and not OTHER_THAN_MEAT.search(m)]
    lines = [m for m in mats if kinds[m] == "livestock" and m not in meat]
    if meat and not lines:
        return {"kept": False, "reason": "processing", "rule": None, "words": meat, "lines": []}
    media = {C.clean(r.get("media_name")) for r in rows} - {None}
    if any(ODOUR_CODE.match(m) for m in mats) and not lines:
        return {"kept": False, "reason": "odour_or_air", "rule": None, "words": mats, "lines": []}
    if lines:
        return {"kept": True, "reason": None, "rule": "material", "words": lines, "lines": lines}
    clauses = account_clauses(rows)
    # a processing word in an affirmed clause (a negation in it denies what it says)
    processing_anywhere = any(M.PROCESSING_WORD.search(c) and not S.NEGATION.search(c) for c in clauses)
    open_code = not mats or all(OPEN_CODES.match(m) or kinds[m] == "livestock" for m in mats)
    evidence, processing = [], []

    def weigh(c: str, sentence: bool = False) -> None:
        e = M.evidence_in(c)
        if not e:
            return
        if e["processing"]:
            processing.append(c)
        elif e["rule"] == "operation waste" and (sentence or not open_code):
            return
        elif all(MEAT_ONLY.match(w) for w in e["words"]):
            processing.append(c)        # "rancid beef waste": meat, not livestock waste
        elif all(DAIRY_ONLY.match(w) or w.lower() in OPERATION_WORDS for w in e["words"]) and processing_anywhere \
                and not FARM_SOURCE.search(c):
            processing.append(c)
        else:
            evidence.append((c, e))
    for c in clauses:
        weigh(c)
    if not evidence and open_code:
        # an account whose subject and verb stand in two parts of one sentence ("an unknown amount of manure and urine,
        # were spilled"): the whole sentence is read, by the same limits, for an incident with no other coded material
        for c in account_sentences(rows):
            weigh(c, sentence=True)
    if evidence:
        if all(LAND_VERB.search(c) and not LAND_WATER.search(c) for c, _ in evidence) and not water_written(rows)[0]:
            return {"kept": False, "reason": "odour_or_air", "rule": None, "lines": [],
                    "words": [c for c, _ in evidence]}
        return {"kept": True, "reason": None, "rule": "account", "lines": [],
                "words": list(dict.fromkeys(w for _, e in evidence for w in e["words"])),
                "clauses": [c for c, _ in evidence]}
    smelt = [c for c in account_sentences(rows) if L.LIVESTOCK_MATERIAL.search(c) and MI.ODOR.search(c)]
    if smelt:
        return {"kept": False, "reason": "odour_or_air", "rule": None, "lines": [], "words": smelt}
    if any(kinds[m] == "carcass" for m in mats):
        return {"kept": False, "reason": "carcasses", "rule": None, "lines": [],
                "words": [m for m in mats if kinds[m] == "carcass"]}
    if processing:
        return {"kept": False, "reason": "processing", "rule": None, "lines": [], "words": processing}
    return {"kept": False, "reason": "not_livestock_waste", "rule": None, "lines": [], "words": mats}


# ---------------------------------------------------------------- the network

def read_table(counter: Requests, get=None, deadline: float | None = None) -> dict:
    """{count, rows} of the candidates' whole query, paged, its count checked; QueryError when any part is not whole."""
    read = Q.read_all(URL, WHERE, "incid_track_num, :id", counter, SOURCE_ID, MAX_BYTES,
                      deadline if deadline is not None else time.monotonic() + WALL_S, get)
    Q.check_rows(read["rows"], NEEDED, "incid_track_num", "the rows answer")
    return read


def saved_answer(path: str) -> dict:
    rows = Q.check_rows(json.loads(Path(path).read_text(encoding="utf-8")), NEEDED, "incid_track_num",
                        f"saved answer {Path(path).name}")
    return {"count": len(rows), "rows": rows}


def fold(state: dict, read: dict, at: str) -> None:
    """Merge a whole read into state (the complaints reader's fold_groups, keyed on the incident number)."""
    C.fold_groups(state, "incidents", C.by_complaint(read["rows"]), read, at, FILLED, "incidents")


# ---------------------------------------------------------------- the record

def number(v) -> str | None:
    """An amount as the table gives it ("9000", "100.00"), as written; None for none, zero, or a value that is not a
    plain amount of at most twelve digits and six decimals (AMOUNT)."""
    t = str(v if v is not None else "").strip()
    if not AMOUNT.fullmatch(t) or Decimal(t) <= 0:
        return None
    return t


def quantity(rows: list[dict], lines: list[str]) -> dict:
    """{quantity_as_written, volume_gal, volume_text}: one quantity per row whose material is a livestock waste line,
    the same row repeated once (rows repeat per customer or medium), each amount and unit as written."""
    seen, got = set(), []
    for r in rows:
        m = C.clean(r.get("material_name"))
        if m not in lines:
            continue
        n, u = number(r.get("amt_num")), C.clean(r.get("uom_cd")) or ""
        k = (m, n, u)
        if k in seen or not n or not u:
            continue
        seen.add(k)
        got.append((n, u))
    if not got:
        return {}
    out = {"quantity_as_written": "; ".join(f"{n} {u}" for n, u in got)}
    if all(u.upper() in ("GALLONS", "GALLON", "GAL") for _, u in got):
        total = sum(Decimal(n) for n, _ in got)
        whole = total == total.to_integral_value()
        out["volume_gal"] = int(total) if whole else float(total)
        out["volume_text"] = f"{int(total):,} {'gallon' if total == 1 else 'gallons'}" if whole else \
            f"{total.normalize():,f} gallons"
    return out


def point_of(rows: list[dict]) -> tuple[float | None, float | None, str | None]:
    """(lat, lon, note) from the first row that gives both coordinates (module docstring)."""
    for r in rows:
        a, b = r.get("lat_dec_coord_num"), r.get("long_dec_coord_num")
        if a in (None, "") and b in (None, ""):
            continue
        try:
            lat, lon = float(a), float(b)
        except (TypeError, ValueError):
            return None, None, "the table's latitude or longitude is not a number"
        s, n, w, e = TX_BOX
        if s <= lat <= n and w <= lon <= e:
            return lat, lon, None
        return None, None, f"the table's point ({a}, {b}) lies outside Texas: not used"
    return None, None, "the table gives no point for this incident"


def tceq_texts(rows: list[dict]) -> list[str]:
    """TCEQ's own texts: Incident Comment and Incident Action Taken (comments, action)."""
    return list(dict.fromkeys(t for r in rows for t in (C.clean(r.get("comments")), C.clean(r.get("action"))) if t))


def caller_texts(rows: list[dict]) -> list[str]:
    """The account as it came in: Incident Description (description)."""
    return list(dict.fromkeys(t for t in (C.clean(r.get("description")) for r in rows) if t))


AGENCY = ("TCEQ",)


def staff_texts(rows: list[dict]) -> list[str]:
    """TCEQ's own texts, then the sentences of the description in which TCEQ's staff speak ("Investigators responded to
    a complaint and noted manure entering Bear Creek")."""
    found = [c for t in caller_texts(rows) for c in S.clauses(t) if S.staff_finding([c], AGENCY)]
    return tceq_texts(rows) + found


def another_account(rows: list[dict]) -> bool:
    """Whether the row holds another person's account (the shared OTHER_ACCOUNT words in the description or TCEQ's
    texts)."""
    return any(S.OTHER_ACCOUNT.search(t) for t in caller_texts(rows) + tceq_texts(rows))


def water_answer(rows: list[dict], field: bool = True) -> dict:
    """{answer, words, waterbody_text, hedged_words, drain_words}: a Receiving Water Body that names a water is yes,
    quoted (only with field: the agency's record with no other person's account in the row); else the shared rules on
    TCEQ's own words (its comments and action, and its staff's sentences of the description), the parts that relay
    another's account taken out (water_reached_own; module docstring)."""
    texts = staff_texts(rows)
    w = S.water_reached_own([], texts)
    norm = [S.normalise_caps(t) for t in texts]
    pairs = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), pairs)
    named = water_written(rows)[0] if field else None
    if w["answer"] == "no" and not named:
        drain = None                    # a no is final: no drain words beside it
    if named:
        said = [f"Receiving Water Body: {named}"] + ([w["words"]] if w["answer"] == "yes" and w.get("words") else [])
        hedged = w.get("hedged_words") if w["answer"] != "yes" else None
        return {"answer": "yes", "words": ". ".join(said), "waterbody_text": named,
                "hedged_words": hedged or (w.get("words") if w["answer"] == "no" else None), "drain_words": drain}
    return {**w, "drain_words": drain}


def moment(v) -> tuple[str | None, str | None]:
    """(ISO on Texas's clock, precision) of a SODA date ("2023-06-28T00:00:00.000"): minute when it holds a time
    other than midnight, else day; (None, None) for none or another form. A datetime of the zone keeps fold 0."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?", str(v or "").strip())
    if not m:
        return None, None
    h, mi = int(m.group(4) or 0), int(m.group(5) or 0)
    try:
        t = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), h, mi, tzinfo=ZoneInfo(ZONE))
    except ValueError:
        return None, None
    return t.isoformat(), ("minute" if (h, mi, int(m.group(6) or 0)) != (0, 0, 0) else "day")


def start_day(rows: list[dict]) -> str | None:
    return C.day_of((C.firsts(rows, "start_dt") or "")[:10])


def received_day(rows: list[dict]) -> str | None:
    return C.day_of((C.firsts(rows, "rcvd_dt") or "")[:10])


# a Receiving Water Body names a water when it holds a water's word and no negation ("Cottonwood Creek", "Segment 1213
# of the Brazos River Basin", "NEIGHBORING STOCK TANK"); "NA", "None", "No water impacted", "CONTAINED ON SITE",
# "GROUND", "DRAINAGE DITCH" and "Storm Drain" name none
WATER_FIELD = re.compile(r"\b(?:creeks?|cr(?:ee)?k|rivers?|streams?|brooks?|bayous?|lakes?|ponds?|reservoirs?|"
                         r"tributar(?:y|ies)|tribs?|harbou?rs?|bays?|canals?|sloughs?|draws?|segments?|springs?|"
                         r"wetlands?|gulf|laguna|estuar(?:y|ies)|marsh(?:es)?|branch|fork|rio|stock\s+tanks?|"
                         r"waters?\s+of\s+the\s+state|surface\s+waters?)\b", re.I)


def names_a_water(v: str | None) -> bool:
    return bool(v) and not MI.NO_WATER_NAME.fullmatch(v) and bool(WATER_FIELD.search(v)) \
        and not S.NEGATION.search(v)


def water_written(rows: list[dict]) -> tuple[str | None, str | None]:
    """(the first Receiving Water Body that names a water (names_a_water), the first value written at all)."""
    vals = [v for v in (C.clean(r.get("rcv_wtr_body_txt")) for r in rows) if v]
    return next((v for v in vals if names_a_water(v)), None), (vals[0] if vals else None)


def record(key: str, c: dict, at: str) -> tuple[dict | None, dict]:
    """(the farm_release record of a saved incident or None, its class)."""
    rows = C.all_rows(c)
    cls = farm_class(rows)
    if not cls["kept"]:
        return None, cls
    mats = list(dict.fromkeys(m for m in (C.clean(r.get("material_name")) for r in rows) if m))
    county_raw = C.firsts(rows, "loc_cnty_name")
    county, zone = TXT.county_name(county_raw), ZONE
    start, received = start_day(rows), received_day(rows)
    started_at, sp = moment(C.firsts(rows, "start_dt"))
    reported_at, rp = moment(C.firsts(rows, "rcvd_dt"))
    case, case_words = S.who_speaks(tceq_texts(rows), caller_texts(rows), AGENCY)
    kind = "complaint" if case == "other" else "agency_record"
    # the receiving water field counts only for TCEQ's record of a row that holds no other person's account
    field = kind == "agency_record" and not another_account(rows)
    w = water_answer(rows, field=field)
    water, written = water_written(rows)
    if kind == "complaint":
        water = None                    # a receiving water written on another's account names no water of the record
    elif not field:
        water = None
    q = quantity(rows, cls["lines"])
    entity = C.firsts(rows, "reg_ent_name")
    facility = None if not entity or GENERIC_ENTITY.match(entity) else entity
    texts = [t for t in (C.firsts(rows, "description"), C.firsts(rows, "comments"), C.firsts(rows, "action")) if t]
    animal, basis = S.animal_of("; ".join(cls["lines"]) or None, None, facility, texts)
    lat, lon, pnote = point_of(rows)
    farm = {"record_kind": kind, "animal": animal, "water_reached": w["answer"]}
    if cls["lines"]:
        farm["material_as_written"] = "; ".join(cls["lines"])
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words"):
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if facility:
        farm["facility_as_written"] = facility
    raw = {"incident_number": key, "state": "TX", "county_as_written": county_raw,
           "city": C.firsts(rows, "near_city_name"), "materials": mats, "farm_class": cls,
           "media": sorted({C.clean(r.get("media_name")) for r in rows} - {None}), "media_field": MEDIA_FIELD,
           "receiving_water_as_written": written, "account": C.firsts(rows, "description"),
           "account_basis": ("Incident Description, TCEQ's \"Brief summary of the description provided by the "
                             "responsible party or complainant\""),
           "comment": C.firsts(rows, "comments"), "action": C.firsts(rows, "action"),
           "status": C.firsts(rows, "status_cd"), "status_date": C.day_of(C.firsts(rows, "status_dt")),
           "start_date": start, "received_date": received, "time_zone": zone, "time_note": TIME_NOTE.format(zone=zone),
           "point_basis": POINT_BASIS if lat is not None else pnote, "record_note": RECORD_NOTE,
           "rows": c.get("rows") or [], "started_precision": sp, "reported_precision": rp,
           "first_seen_at": c.get("first_seen_at"), "_last_seen_in_source": c.get("last_seen_at")}
    raw["record_kind_basis"] = KIND_BASIS[case].format(words=case_words)
    if not field and written:
        raw["receiving_water_note"] = RECEIVING_ON_ACCOUNT
    if county:
        raw["county"] = county
    if start:
        raw["started_basis"] = "incident"
    if w["answer"] == "no":
        raw["_no_water_reason"] = w.get("words")
    elif w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if c.get("earlier_rows"):
        raw["rows_from_an_earlier_read"] = c["earlier_rows"]
    if c.get("gone_at"):
        raw["no_longer_listed_since"] = c["gone_at"][:10]
        raw["last_seen_in_source"] = (c.get("last_seen_at") or "")[:10] or None
    rec = event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                waterbody_text=None if kind == "complaint" else (water or w.get("waterbody_text")), lat=lat, lon=lon,
                coord_source="source" if lat is not None else None, started_at=started_at, ended_at=None,
                time_precision=sp or rp, reported_at=reported_at,
                published_at=None, source_updated_at=None, fetched_at=c.get("last_seen_at") or at,
                material="; ".join(mats) or None, volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                estimate_flag="unknown", authority=AUTHORITY, source_url=f"{URL}?incid_track_num={key}", raw=raw,
                parse_error=None if received else "no Incident Received Date the reader can read", farm=farm)
    return rec, cls


def begun(rows: list[dict]) -> str | None:
    return start_day(rows) or received_day(rows)


def records(state: dict, at: str) -> tuple[list[dict], dict, dict, dict]:
    """(records, left-out counts by reason, their ids, counts of the incidents before FROM_DAY by year)."""
    out, left, ids, before = [], {}, {}, {}
    for key, c in sorted((state.get("incidents") or {}).items(), key=lambda x: (len(x[0]), x[0])):
        day = begun(C.all_rows(c))
        if day and day < FROM_DAY:
            before[day[:4]] = before.get(day[:4], 0) + 1
            continue
        r, cls = record(key, c, at)
        if r is None:
            left[cls["reason"]] = left.get(cls["reason"], 0) + 1
            ids.setdefault(cls["reason"], []).append(key)
        else:
            out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items())), dict(sorted(ids.items())), dict(sorted(before.items()))


# ---------------------------------------------------------------- the run

def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = C._arg(argv, "--at") or now_iso()
    state_path = Path(C._arg(argv, "--state") or STATE_PATH)
    out = Path(C._arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(C._arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    saved_file = C._arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    t = state.setdefault("table", {})
    counter, errors, note, read = Requests(None), [], "not due", None
    if saved_file or C.hours_since(t.get("checked_at"), at) >= CHECK_H:
        if not saved_file:
            t["checked_at"] = at
        try:
            read = saved_answer(saved_file) if saved_file else read_table(counter, get)
            fold(state, read, at)
            note = f"read: {read['count']} rows"
        except (requests.RequestException, ValueError, OSError) as e:
            read, note = None, "failed"
            errors.append(f"table: {error_text(e)}")
            t["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = (state.get("table") or {}).get("last_failure")
    if lf and not errors:
        errors.append(f"table: the read of {lf.get('at')} failed ({lf.get('reason')}); the next read is due "
                      f"{CHECK_H} hours after it")
    if read and not saved_file:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "count": read["count"],
                                                             "rows": read["rows"]}))
    write_json(state_path, state)
    recs, left, left_ids, before = records(state, at)
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "page": PAGE, "candidate_words": list(CANDIDATE_WORDS),
            "credit": CREDIT, "requests": counter.made, "time_limit_s": WALL_S,
            "table": {"note": note, **(state.get("table") or {})},
            "incidents_saved": len(state.get("incidents") or {}), "records": len(recs),
            "left_out": public_counts(left, LEFT_OUT_WORDS), "left_out_ids": left_ids, "left_out_before": {"before": FROM_DAY, "by_year": before},
            "water_reached": {a: sum(1 for r in recs if r["farm"]["water_reached"] == a)
                              for a in ("yes", "no", "not stated")},
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "Texas's clock (America/Chicago); a value of midnight is a day",
            "errors": errors[:10], "cadence": f"the count and the rows, paged, once in {CHECK_H} hours"}
    if not state.get("incidents"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no table read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: table {note}; {len(recs)} records, {sum(left.values())} incidents left out; "
          f"{counter.made} requests")
    return 0 if state.get("incidents") else 1


if __name__ == "__main__":
    sys.exit(main())
