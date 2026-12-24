"""Reports to the Connecticut Department of Energy and Environmental Protection (DEEP) that name manure or other
livestock waste, from its spill incident log, as farm waste complaints -> data/build/events/ct-deep-spills-farm.json.

Source (registry ct-deep-spills-farm; public, no sign-in, no token): one log in two tables
  DEEP's spill log is posted on the state's open-data portal as two tables that meet at June 30, 2022:
  - "Spill Incidents from July 1, 2022 to Recent for Download" (https://data.ct.gov/d/ffju-s5c5; SODA
    https://data.ct.gov/resource/ffju-s5c5.json): "This data set represents information reported after June 30, 2022
    to the Department of Energy and Environmental Protection (CT DEEP), generally to the CT DEEP Dispatch Center,
    regarding releases of substances to the environment, generally through accidental spills." "Reports of releases
    from other persons are also included in this dataset." "CT DEEP idoes not field check and verify all reported
    information." (the table's description, read 2026-12-23). "Update Frequency: Monthly"; "Temporal Coverage: July 1,
    2022 to recent (within about a month)"; licence Public Domain; 17,649 rows, rows updated 2026-12-02.
  - "Spill Incidents from January 1, 1996 to June 30, 2022" (https://data.ct.gov/d/wr2a-rnsg): information "reported
    between July 1, 1996 and June 30, 2022"; "CT DEEP is unable to field check and verify all reported information."
    "Update Frequency: Quarterly" for a closed period; rows updated 2026-10-15. Its rows carry more fields: who reported
    (reportedby) and whom they represent (representing), the type of water and the waters affected (waterbody,
    waterbodiesaffected), the responsible party and its address, quantities by unit. A handful of its rows are dated
    in the first days of July 2022 (the newest 2022-07-05); no case number of the older table's candidates is an
    Incident ID of the newer table's (2026-12-23), and a read that would put one id in both is refused.
  Both are one source: one record per id, records from FROM_DAY (2000-01-01) by the report's date; the farm rows
  before it are counted by year (meta.left_out_before).

What is read (WHERE and OLD_WHERE, the service's own query, its count checked)
  The rows whose description (newer: Incident Description, "Summary of spill event"; older: Emergency Measures,
  "Additional information regarding the incident") or substance (newer: Chemicals, "List of chemicals at the spill, if
  known"; older: Release Substance) holds one of CANDIDATE_WORDS, lower-cased: manure and its spellings, animal,
  livestock, the animal words (dairy, beef, cattle, cow, calf, heifer, steer, feedlot, hog, swine, pig, pork, finisher,
  farrow, poultry, chicken, turkey, broiler, pullet, layer, horse, equine, sheep, lamb, goat; hen, sow and egg as words,
  between spaces or opening the field), silage, lagoon, farm, slurry, litter, feces, pasture and barn. Every word the farm rule below takes holds one of them, and a row whose farm words hold none is not
  kept (covered). Read whole, paged (ingest/socrata_query.py read_all). 329 and 714 rows on 2026-12-23, most of them
  roads (Farm Rd, Cow Hill Rd, Horseshoe Dr), tank farms, milk trucks and fuel at farms.

Which rows are farm waste (farm_class: fixed words, never a model)
  A row is kept when manure or another livestock waste is named as the material released or complained of, in the
  substance or in a sentence of the description (the shared sentence cutter, ingest/ia_dnr_focomp_spills.py clauses),
  and the words are not denied: a negation right before them ("no manure", "No cow manure was released") or after
  them in the same clause ("Cow manure was not released") sets them aside, and so does a road name after them
  ("Manure Road"):
    1. manure in its spellings (MANURE: "liquid manure", "Processed Manure - 39000 Gals", "MANUER", "chicken manure
       spread all over the road", "smells like manure");
    2. animal or livestock waste ("ILLEGAL DUMPING OF ANIMAL WASTE AND UNLICENSED SLAUGHTERHOUSE"), unless its sentence
       names a dwelling (a home, a house, an apartment, a residence: "a unoccupied home that had dead animals, and
       animal waste in it", a pet's waste); animal feces or excrement only where the row names a farm, a barn, a
       pasture, a stable, livestock, an animal or manure ("AC COOLING TOWER SLUDGE - WATER/SOIL/ANIMAL FECES" names
       none);
    3. an animal word that qualifies a waste word (the shared ANIMAL_PHRASE's waste form: "cow manure", "hog
       slurry", "chicken litter");
    4. a livestock area (an animal's pasture, barn, barnyard, yard, paddock, stall or lot, a barnyard, a feedlot) and a
       way to a water (a swale, ditch, pipe, drain, runoff or culvert) to a stream, brook, river, pond, creek, wetland
       or lake in one sentence with no negation ("Neighbor dug a swale from his horse pasture that leads to a small
       stream.").
  Every other candidate is left out and counted (meta.left_out, with the ids in meta.left_out_ids).

Records (one per id: Incident ID, or the older table's Case No.; event id ct-deep-spills-farm:<id>; event_type
farm_release, status "unknown", no end)
  - farm.record_kind "complaint" for every row: each table is the dispatch centre's log of what was reported to DEEP,
    and DEEP says it does not field check and verify all reported information (the older table: is unable to).
  - farm.water_reached "not stated" on every row: the account is the caller's. The water's name (waterbody_text) is
    only what the shared rules name in the description (water_reached's waterbody_text: a water the words say the
    waste entered, reached or affected, or may have: "Manure is being discharged into the Blackberry River" names the
    Blackberry River); a water named only as brown or smelling ("the Pease Brook is brown and smells like manure") is
    not named by the rule. The older table's water fields (waterbody, waterbodiesaffected), its reportedby and
    representing stay in raw as written; on the rows read 2026-12-23 waterbody holds the water's name ("Lake Waramaug
    Brook") and waterbodiesaffected its type ("Stream/Brook"), the other way round from DEEP's descriptions of them. The description stays in raw as written (raw.description). No point.
  - started_at: the incident's date (newer: Incident Date, "The date the spill incident occurred (sometimes
    estimated)"; older: Release date and time; raw.started_basis "incident"); reported_at: the report's (Reported
    Date, "The date the spill incident information was received"; older: Date Reported Time Reported). The newer
    table writes "YYYY/MM/DD hh:mm AM", read to the minute; the older one a timestamp, read to the minute, a value of
    midnight as the day (most of its rows). Both on Connecticut's clock (America/New_York), said on the record
    (raw.time_note); a clock the spring change skips keeps the standard offset as typed, a clock the fall change
    repeats is the first one. A value the reader cannot read gives no time (parse_error names it).
  - material: the substance as written; farm.material_as_written its livestock waste parts (each part of the
    semicolon-separated list, as written), absent when the row was kept by its description alone (raw.farm_class
    quotes the words). The quantity of such a part as written ("<material> - <amount> <unit>": "39000 Gals"); in the
    older table the quantity fields above zero, with their units ("6000.00 gallons"; DEEP: "0" can indicate an
    unknown amount); volume_gal when it is in gallons.
  - raw.town (the official town name) places the record on the town's list; the address and the other fields as
    written in raw (raw.row, the row as served).
  - animal by the shared animal_of on the substance and the description.
  - source_url: the table's query for the id.

Saved state, cadence and failed reads (data/build/ct-deep-spills-farm-state.json)
  DEEP posts the newer table about once a month, about a month behind; the older one no longer gains reports. Once in
  CHECK_H (20) hours each table's metadata is read (one request each): its rowsUpdatedAt. Only when it differs from
  that table's last good read, or the table was never read, are its count and its pages asked. So a day costs two
  requests and a new posting two or three more. A read of one table is refused, and the saved rows stay (meta.errors,
  state.tables.<table>.last_failure; the feed's health false until a read succeeds), when a request fails, an answer
  cannot be used, a page is short before the count is reached, the rows differ from the count, the run passes WALL_S,
  a row lacks its id, an id repeats or is the other table's, the rows are fewer than SHORT_SHARE (nine tenths) of that
  table's last good read or of its saved rows still listed, or a field the reader uses (FILLED, OLD_FILLED) is filled
  on fewer rows than SHORT_SHARE of the last good read's share. A row a good read no longer holds keeps its record
  (raw.no_longer_listed_since, raw.last_seen_in_source). Each answer is held to MAX_BYTES while it is received.

Run from pipeline/: python -m ingest.ct_deep_spills_farm [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--file ROWS.json] [--old-file ROWS.json]
  --file and --old-file read saved answers of the newer and the older table instead of the network.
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
from ingest import socrata_query as Q
from ingest import tx_tceq_complaints_livestock as C
from ingest import tx_tceq_spills_farm as TS
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "ct-deep-spills-farm"
DATASET = "ffju-s5c5"
OLD_DATASET = "wr2a-rnsg"
URL = f"https://data.ct.gov/resource/{DATASET}.json"
META_URL = f"https://data.ct.gov/api/views/{DATASET}.json"
PAGE = f"https://data.ct.gov/d/{DATASET}"
OLD_URL = f"https://data.ct.gov/resource/{OLD_DATASET}.json"
OLD_META_URL = f"https://data.ct.gov/api/views/{OLD_DATASET}.json"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
AUTHORITY = "Connecticut Department of Energy and Environmental Protection, spill reports"
CREDIT = "CT DEEP Emergency Response and Spill Prevention Division (data.ct.gov)"
FROM_DAY = "2000-01-01"
# the public phrase of each left-out reason (meta.left_out; the codes stay in meta.left_out_ids)
LEFT_OUT_WORDS = LeftOutLabels({"not_livestock_waste": "no livestock waste named"})
# every word the farm rule takes holds one of these; a row whose farm words hold none is not kept (covered)
CANDIDATE_WORDS = ("manure", "manuer", "manouer", "animal", "livestock", "dairy", "beef", "cattle", "cow",
                   "calf", "calves", "heifer", "feedlot", "feed lot", "hog", "swine", "pig", "pork", "poultry", "chicken",
                   "turkey", "broiler", "pullet", "horse", "equine", "sheep", "lamb", "goat", "silage", "lagoon", "farm",
                   "slurry", "litter", "feces", "pasture", "barn", "steer", "layer", "finisher", "farrow",
                   # the short animal words between spaces (alone they are inside "when", "then", "sown", "legged")
                   " hen ", " hens ", " sow ", " sows ", " egg ", " eggs ")
TEXT_FIELDS = ("incident_description", "chemicals")
OLD_TEXT_FIELDS = ("emergencymeasures", "releasesubstance")
WHERE = "(" + " OR ".join([f"lower({f}) like '%{w}%'" for w in CANDIDATE_WORDS for f in TEXT_FIELDS] +
                              [f"lower({f}) like '{w.lstrip()}%'" for w in CANDIDATE_WORDS if w.startswith(" ")
                               for f in TEXT_FIELDS]) + ")"
OLD_WHERE = "(" + " OR ".join([f"lower({f}) like '%{w}%'" for w in CANDIDATE_WORDS for f in OLD_TEXT_FIELDS] +
                              [f"lower({f}) like '{w.lstrip()}%'" for w in CANDIDATE_WORDS if w.startswith(" ")
                               for f in OLD_TEXT_FIELDS]) + ")"
MAX_BYTES = 20_000_000      # one page's answer (about 140 KB and 440 KB on 2026-12-23)
WALL_S = 300
CHECK_H = 20
SHORT_SHARE = 0.9
NEEDED = ("incident_id", "reported_date", "township", "incident_address", "incident_description", "incident_date",
          "incident_type", "incident_source", "chemicals")
OLD_NEEDED = ("caseno", "date_reported_time_reported", "releasedatetime", "townrelease", "location",
              "emergencymeasures", "releasesubstance", "releasetype", "reportedby", "representing", "waterbody",
              "waterbodiesaffected", "quangallons", "status")
FILLED = NEEDED             # every field the reader reads is checked for continuity
OLD_FILLED = OLD_NEEDED
# the older dataset's fields under the newer one's names (the record is made from the newer names)
OLD_AS_NEW = {"incident_id": "caseno", "reported_date": "date_reported_time_reported", "incident_date": "releasedatetime",
              "township": "townrelease", "incident_address": "location", "incident_description": "emergencymeasures",
              "chemicals": "releasesubstance", "incident_type": "releasetype"}
DATASETS = {
    "new": {"id": DATASET, "url": URL, "meta": META_URL, "where": WHERE, "key": "incident_id", "needed": NEEDED,
            "filled": FILLED, "order": "incident_id, :id"},
    "old": {"id": OLD_DATASET, "url": OLD_URL, "meta": OLD_META_URL, "where": OLD_WHERE, "key": "caseno",
            "needed": OLD_NEEDED, "filled": OLD_FILLED, "order": "caseno, :id"},
}
LIMITS_QUOTE = "CT DEEP idoes not field check and verify all reported information."
OLD_LIMITS_QUOTE = "CT DEEP is unable to field check and verify all reported information."
TIME_NOTE = ("The table gives its dates and times with no time zone. They are read as Connecticut's clock time "
             "(America/New_York), where DEEP's dispatch centre takes the reports.")
RECORD_NOTE = ("A report to DEEP's dispatch centre as its log records it. DEEP says it does not field check and verify "
               "all reported information.")

# ---------------------------------------------------------------- which rows are farm waste
MANURE = re.compile(rf"\b(?:{L._MANURE})\b", re.I)
NEGATED = re.compile(r"\b(?:no|not|non|never|without)\s+(?:[\w-]+\s+){0,3}$", re.I)
# a denial after the words in the same clause: "Cow manure was not released", "manure did not reach the brook"
DENIED_AFTER = re.compile(r"^\W*(?:[\w-]+\s+){0,3}?(?:(?:was|were|is|are|has|have|had|did|does|do)\s*)?"
                          r"(?:not|never|n't)\b", re.I)
ROAD = re.compile(r"^\s+(?:road|rd|lane|ln|street|st|drive|dr|avenue|ave|hill|highway|hwy|way|court|ct|place|pl)\b\.?",
                  re.I)
GENERIC = re.compile(r"\b(?:animal|livestock|farm\s+animal)\s+(?:(?P<w>wastes?)|feces|excrement)\b", re.I)
DWELLING = re.compile(r"\b(?:home|house|apartment|residence|dwelling)\b", re.I)
FARM_CONTEXT = re.compile(rf"\b(?:farms?|barns?|barnyards?|pastures?|stables?|livestock|{L._ANIMAL}|{L._MANURE})\b",
                          re.I)
AREA = re.compile(rf"\b(?:{L._ANIMAL})\s+(?:pastures?|barns?|barnyards?|yards?|paddocks?|stalls?|lots?)\b|"
                  r"\bbarnyards?\b|\bfeed\s*-?\s*lots?\b", re.I)
WAY = re.compile(r"\b(?:swales?|ditch(?:es)?|pipes?|drains?|run-?offs?|culverts?)\b", re.I)
WATER_WORD = re.compile(r"\b(?:streams?|brooks?|rivers?|ponds?|creeks?|wetlands?|lakes?)\b", re.I)


def _denied(c: str, m) -> bool:
    return bool(NEGATED.search(c[:m.start()]) or DENIED_AFTER.search(c[m.end():]))


def found_in(text: str | None, whole: str = "") -> list[tuple[str, str]]:
    """[(rule, words)] of the farm rules (module docstring) in one text, sentence by sentence; whole is the row's
    text, for the farm context of animal feces."""
    out = []
    for c in S.clauses(text or ""):
        for m in MANURE.finditer(c):
            if not _denied(c, m) and not ROAD.match(c[m.end():]):
                out.append(("manure", m.group(0)))
        if not DWELLING.search(c):
            out += [("animal waste", m.group(0)) for m in GENERIC.finditer(c) if not _denied(c, m)
                    and not ROAD.match(c[m.end():])
                    and (m.group("w") or FARM_CONTEXT.search(re.sub(GENERIC.pattern, " ", whole or c, flags=re.I)))]
        out += [("animal phrase", m.group(0)) for rx in S.ANIMAL_PHRASE.values() for m in rx.finditer(c)
                if m.group("waste") and not _denied(c, m) and not ROAD.match(c[m.end():])]
        if AREA.search(c) and WAY.search(c) and WATER_WORD.search(c) and not S.NEGATION.search(c):
            out.append(("livestock area to a water", c.strip()))
    return out


def covered(words) -> bool:
    t = " " + " ".join(str(w) for w in words).lower() + " "     # a word opening the text, as the query asks
    return any(w in t for w in CANDIDATE_WORDS)


def farm_class(row: dict) -> dict:
    """{kept, rule, words, parts} of a row in the newer dataset's names: parts are the Chemicals parts that name
    livestock waste; a row whose farm words hold no CANDIDATE_WORDS word is not kept (the query never asks for it)."""
    chem = row.get("chemicals") or ""
    whole = f"{chem} {row.get('incident_description') or ''}"
    parts = [p.strip() for p in chem.split(";") if p.strip()]
    farm_parts = [p for p in parts if found_in(p, whole)]
    found = [f for p in parts for f in found_in(p, whole)] + found_in(row.get("incident_description"), whole)
    words = list(dict.fromkeys(w for _, w in found))
    if not found or not covered(words):
        return {"kept": False, "rule": None, "words": words, "parts": []}
    return {"kept": True, "rule": found[0][0], "words": words, "parts": farm_parts}


def normal(row: dict, ds: str) -> dict:
    """A row in the newer dataset's field names (OLD_AS_NEW for the older dataset)."""
    if ds == "new":
        return row
    return {new: row.get(old) for new, old in OLD_AS_NEW.items() if row.get(old) is not None}


# ---------------------------------------------------------------- the network

def read_meta(ds: str, counter: Requests, get=None) -> str:
    """A dataset's rowsUpdatedAt (UTC ISO); QueryError when the metadata gives none."""
    meta = Q.get_json(DATASETS[ds]["meta"], None, counter, SOURCE_ID, 2_000_000, get)
    v = Q.rows_updated_at(meta)
    if not v:
        raise Q.QueryError(f"the {DATASETS[ds]['id']} table's metadata gives no rowsUpdatedAt")
    return v


def read_table(ds: str, counter: Requests, get=None, deadline: float | None = None) -> dict:
    d = DATASETS[ds]
    read = Q.read_all(d["url"], d["where"], d["order"], counter, SOURCE_ID, MAX_BYTES,
                      deadline if deadline is not None else time.monotonic() + WALL_S, get)
    Q.check_rows(read["rows"], d["needed"], d["key"], "the rows answer")
    return read


def saved_answer(path: str, ds: str = "new") -> dict:
    d = DATASETS[ds]
    rows = Q.check_rows(json.loads(Path(path).read_text(encoding="utf-8")), d["needed"], d["key"],
                        f"saved answer {Path(path).name}")
    return {"count": len(rows), "rows": rows}


def fold(state: dict, read: dict, at: str, version: str | None, ds: str = "new") -> None:
    """Merge a whole read of one dataset into state; QueryError, before anything is folded, when it holds no row,
    repeats an id, names an id the other dataset holds, holds fewer rows than SHORT_SHARE of the last good read's or of
    that dataset's saved rows still listed, or fills a field the reader uses on fewer rows than the last good read did
    (Q.check_fill)."""
    d = DATASETS[ds]
    got: dict[str, dict] = {}
    for r in read["rows"]:
        k = r[d["key"]].strip()
        if k in got:
            raise Q.QueryError("the rows answer repeats an id: not read")
        got[k] = r
    saved = state.setdefault("rows", {})
    other = [k for k in got if k in saved and saved[k].get("dataset", "new") != ds]
    if other:
        raise Q.QueryError("the rows answer holds an id the other table holds: not read")
    mine = {k: c for k, c in saved.items() if c.get("dataset", "new") == ds}
    listed = [k for k, c in mine.items() if not c.get("gone_at")]
    t = state.setdefault("tables", {}).setdefault(ds, {})
    last = t.get("rows") or 0
    if not got:
        raise Q.QueryError("the query answered no row: the saved rows stay")
    if len(got) < SHORT_SHARE * last:
        raise Q.QueryError(f"the query holds {len(got)} rows where the last read held {last}: a short answer, the "
                           "saved rows stay")
    if len(got) < SHORT_SHARE * len(listed):
        raise Q.QueryError(f"the query holds {len(got)} rows where {len(listed)} are saved: a short answer, the saved "
                           "rows stay")
    shares = Q.fill_shares(read["rows"], d["filled"])
    Q.check_fill(t.get("filled"), shares, "the rows answer")
    for k, row in got.items():
        c = saved.setdefault(k, {"first_seen_at": at})
        c["row"], c["dataset"], c["last_seen_at"] = row, ds, at
        c.pop("gone_at", None)
    for k, c in mine.items():
        if k not in got and not c.get("gone_at"):
            c["gone_at"] = at
    t.pop("last_failure", None)
    t.update(read_at=at, count=read["count"], rows=len(got), filled=shares)
    if version:
        t["rows_updated_at"] = version


# ---------------------------------------------------------------- the record

def clock(v) -> tuple[str | None, str | None]:
    """(ISO on Connecticut's clock, precision) of the newer dataset's "YYYY/MM/DD hh:mm AM" (minute) or the older
    dataset's "YYYY-MM-DDThh:mm:ss.000" (minute; a value of midnight is the day); (None, None) for another form. A
    datetime of the zone keeps fold 0 (module docstring)."""
    t = str(v or "").strip()
    m = re.fullmatch(r"(\d{4})/(\d{2})/(\d{2})\s+(\d{1,2}):(\d{2})\s*([AP])M", t, re.I)
    if m:
        h, mi = int(m.group(4)), int(m.group(5))
        if not 1 <= h <= 12 or mi > 59:
            return None, None
        h, prec, ymd = h % 12 + (12 if m.group(6).upper() == "P" else 0), "minute", m.group(1, 2, 3)
    else:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?", t)
        if not m:
            return None, None
        h, mi, ymd = int(m.group(4)), int(m.group(5)), m.group(1, 2, 3)
        prec = "day" if (h, mi, int(m.group(6) or 0)) == (0, 0, 0) else "minute"
    try:
        x = datetime(int(ymd[0]), int(ymd[1]), int(ymd[2]), h, mi, tzinfo=TZ)
    except ValueError:
        return None, None
    return x.isoformat(), prec


QUANTITY = re.compile(r"\s-\s*(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<u>[A-Za-z][A-Za-z. ]*)?\s*$")
OLD_UNITS = (("quangallons", "gallons"), ("quanyards", "cubic yards"), ("quanfeet", "cubic feet"),
             ("quandrums", "drums"), ("quanlbs", "pounds"))


def _volume(got: list[tuple[str, str, str]], gallons) -> dict:
    out = {"quantity_as_written": "; ".join(w for _, _, w in got)}
    if all(gallons(u) for _, u, _ in got):
        total = sum(Decimal(n) for n, _, _ in got)
        whole = total == total.to_integral_value()
        out["volume_gal"] = int(total) if whole else float(total)
        out["volume_text"] = f"{int(total):,} {'gallon' if total == 1 else 'gallons'}" if whole else \
            f"{total.normalize():,f} gallons"
    return out


def quantity(parts: list[str]) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the livestock waste parts ("Processed Manure - 39000
    Gals"); an amount of 0, one with no unit, or one that is not a plain amount is none."""
    got = []
    for p in parts:
        m = QUANTITY.search(p)
        if not m or not m.group("u"):
            continue
        raw_n = m.group("n")
        # a comma only as a thousands mark ("2,000"); "1,2" is no amount
        if "," in raw_n and not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", raw_n):
            continue
        n = TS.number(raw_n.replace(",", ""))
        if n:
            got.append((n, m.group("u").strip(), f"{m.group('n')} {m.group('u').strip()}"))
    return _volume(got, lambda u: re.fullmatch(r"gal(?:lon)?s?\.?", u, re.I)) if got else {}


def old_quantity(row: dict) -> dict:
    """The older dataset's quantity fields above zero, as written with their units ("6000.00 gallons"); DEEP says a
    0 can mean an unknown amount, so 0 is none."""
    got = [(n, u, f"{row.get(f)} {u}") for f, u in OLD_UNITS for n in [TS.number(row.get(f))] if n]
    return _volume(got, lambda u: u == "gallons") if got else {}


def record(key: str, c: dict, at: str) -> tuple[dict | None, dict]:
    ds = c.get("dataset", "new")
    served = c.get("row") or {}
    row = normal(served, ds)
    cls = farm_class(row)
    if not cls["kept"]:
        return None, cls
    desc = C.clean(row.get("incident_description"))
    chem = C.clean(row.get("chemicals"))
    started, sp = clock(row.get("incident_date"))
    reported, rp = clock(row.get("reported_date"))
    w = S.water_reached([], [row.get("incident_description") or ""])
    q = quantity(cls["parts"]) if ds == "new" else (old_quantity(served) if cls["parts"] else {})
    animal, basis = S.animal_of(chem, None, None, [desc or ""])
    farm = {"record_kind": "complaint", "animal": animal, "water_reached": "not stated"}
    if cls["parts"]:
        farm["material_as_written"] = "; ".join(cls["parts"])
    if basis:
        farm["animal_basis"] = basis
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    d = DATASETS[ds]
    raw = {"incident_id": key, "dataset": d["id"], "state": "CT", "town": C.clean(row.get("township")),
           "address": C.clean(row.get("incident_address")), "description": row.get("incident_description"),
           "description_basis": ("Incident Description, DEEP's \"Summary of spill event\" as the report gave it"
                                 if ds == "new" else "Emergency Measures, DEEP's \"Additional information regarding "
                                 "the incident\" as the report gave it"),
           "chemicals": chem, "incident_type": C.clean(row.get("incident_type")), "farm_class": cls,
           "limits": LIMITS_QUOTE if ds == "new" else OLD_LIMITS_QUOTE, "record_note": RECORD_NOTE,
           "time_zone": TZ_NAME, "time_note": TIME_NOTE, "reported_precision": rp, "started_precision": sp,
           "row": served, "first_seen_at": c.get("first_seen_at"), "_last_seen_in_source": c.get("last_seen_at")}
    if ds == "new":
        raw.update(incident_source=C.clean(served.get("incident_source")),
                   demhs_region=C.clean(served.get("demhs_region")))
    else:
        # the older table's reporter, whom they represent and its water fields, as written
        raw.update({k: served.get(k) for k in ("reportedby", "representing", "waterbody", "waterbodiesaffected",
                                               "discharger", "status", "causeinfo", "mediainfo", "actions")})
    if started:
        raw["started_basis"] = "incident"
    if w.get("waterbody_text"):
        raw["water_name_basis"] = ("named by the description's words: "
                                   + (w.get("words") or w.get("hedged_words") or ""))
    if c.get("gone_at"):
        raw["no_longer_listed_since"] = c["gone_at"][:10]
        raw["last_seen_in_source"] = (c.get("last_seen_at") or "")[:10] or None
    labels = ("Reported Date", "Incident Date") if ds == "new" else ("Date Reported Time Reported",
                                                                     "Release date and time")
    errs = [n for n, v, t in ((labels[0], row.get("reported_date"), reported),
                              (labels[1], row.get("incident_date"), started)) if v and not t]
    rec = event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                waterbody_text=w.get("waterbody_text"), lat=None, lon=None, coord_source=None, started_at=started,
                ended_at=None, time_precision="day" if "day" in (sp, rp) else (sp or rp), reported_at=reported,
                published_at=None, source_updated_at=None, fetched_at=c.get("last_seen_at") or at, material=chem,
                volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"), estimate_flag="unknown",
                authority=AUTHORITY, source_url=f"{d['url']}?{d['key']}={key}", raw=raw,
                parse_error=(f"the {' and the '.join(errs)} cannot be read" if errs else
                             None if reported else f"no {labels[0]}"), farm=farm)
    return rec, cls


def day_of(c: dict) -> str | None:
    row = normal(c.get("row") or {}, c.get("dataset", "new"))
    for f in ("reported_date", "incident_date"):
        t, _ = clock(row.get(f))
        if t:
            return t[:10]
    return None


def records(state: dict, at: str) -> tuple[list[dict], int, list[str], dict]:
    """(records, the candidates left out, their ids, the farm rows before FROM_DAY counted by year)."""
    out, left, before = [], [], {}
    for key, c in sorted((state.get("rows") or {}).items()):
        r, _ = record(key, c, at)
        day = day_of(c)
        if r is not None and day and day < FROM_DAY:
            before[day[:4]] = before.get(day[:4], 0) + 1
        elif r is None:
            left.append(key)
        else:
            out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, len(left), left, dict(sorted(before.items()))


# ---------------------------------------------------------------- the run

def read_dataset(state: dict, ds: str, at: str, counter: Requests, get, saved_file: str | None,
                 deadline: float) -> tuple[str, dict | None]:
    """(note, the read) of one dataset: due once in CHECK_H hours (each attempt counted), its metadata first and its
    rows only when rowsUpdatedAt differs from the last good read's or nothing of it is saved."""
    t = state.setdefault("tables", {}).setdefault(ds, {})
    if saved_file:
        read = saved_answer(saved_file, ds)
        fold(state, read, at, None, ds)
        return f"read: {read['count']} rows (saved file)", None
    if C.hours_since(t.get("checked_at"), at) < CHECK_H:
        return "not due", None
    t["checked_at"] = at
    version = read_meta(ds, counter, get)
    t["checked_version"] = version
    if version == t.get("rows_updated_at") and t.get("read_at"):
        t.pop("last_failure", None)
        return f"unchanged, rows updated {version}", None
    read = read_table(ds, counter, get, deadline)
    fold(state, read, at, version, ds)
    return f"read: {read['count']} rows", read


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = C._arg(argv, "--at") or now_iso()
    state_path = Path(C._arg(argv, "--state") or STATE_PATH)
    out = Path(C._arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(C._arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    files = {"new": C._arg(argv, "--file"), "old": C._arg(argv, "--old-file")}
    offline = any(files.values())
    state = read_json(state_path, {}) or {}
    counter, errors, notes, reads = Requests(None), [], {}, {}
    deadline = time.monotonic() + WALL_S
    for ds in DATASETS:
        if offline and not files[ds]:
            notes[ds] = "not read (no saved answer)"
            continue
        try:
            notes[ds], read = read_dataset(state, ds, at, counter, get, files[ds], deadline)
            if read:
                reads[ds] = read
        except (requests.RequestException, ValueError, OSError) as e:
            notes[ds] = "failed"
            errors.append(f"{DATASETS[ds]['id']}: {error_text(e)}")
            state.setdefault("tables", {}).setdefault(ds, {})["last_failure"] = {"at": at, "reason": error_text(e)}
    for ds in DATASETS:
        lf = (state.get("tables") or {}).get(ds, {}).get("last_failure")
        if lf and not any(e.startswith(f"{DATASETS[ds]['id']}:") for e in errors):
            errors.append(f"{DATASETS[ds]['id']}: the read of {lf.get('at')} failed ({lf.get('reason')}); the next "
                          f"read is due {CHECK_H} hours after it")
    if reads:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "reads": reads}))
    write_json(state_path, state)
    recs, left, left_ids, before = records(state, at)
    by_table = {}
    for r in recs:
        by_table[r["raw"]["dataset"]] = by_table.get(r["raw"]["dataset"], 0) + 1
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "page": PAGE, "older_url": OLD_URL,
            "candidate_words": list(CANDIDATE_WORDS), "credit": CREDIT, "limits": LIMITS_QUOTE,
            "requests": counter.made, "time_limit_s": WALL_S,
            "tables": {DATASETS[ds]["id"]: {"note": notes.get(ds), **(state.get("tables") or {}).get(ds, {})}
                       for ds in DATASETS},
            "rows_saved": len(state.get("rows") or {}), "records": len(recs), "complaints": len(recs),
            "records_by_table": by_table, "left_out": public_counts({"not_livestock_waste": left}, LEFT_OUT_WORDS),
            "left_out_ids": {"not_livestock_waste": left_ids}, "left_out_before": {"before": FROM_DAY, "by_year": before},
            "with_water_name": sum(1 for r in recs if r.get("waterbody_text")),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "Connecticut's clock (America/New_York)", "errors": errors[:10],
            "cadence": f"each table's metadata once in {CHECK_H} hours (1 request each), its count and rows, paged, "
                       "when its rowsUpdatedAt moves"}
    if not state.get("rows"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no table read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {DATASET} {notes.get('new')}, {OLD_DATASET} {notes.get('old')}; {len(recs)} records "
          f"(complaints), {left} candidates left out; {counter.made} requests")
    return 0 if state.get("rows") else 1


if __name__ == "__main__":
    sys.exit(main())
