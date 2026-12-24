"""New York DEC's spill incidents that name manure or another livestock waste, as reported farm waste releases ->
data/build/events/ny-dec-spills-farm.json.

Source (registry ny-dec-spills-farm; public, no sign-in, no token)
  The Department of Environmental Conservation's "Spill Incidents" dataset on the state's open data site,
  https://data.ny.gov/resource/u44d-k5fk.json (Socrata; about 576,000 rows: one row per material of a spill, 20
  fields). The dataset's own words: "Data is entered from each spill incident as reported. NYSDEC is unable to field
  check and verify all reported information"; "Posting Frequency: Daily"; "Spills are added to the data set typically
  within 72 hours of the date they are reported." The column waterbody is "Name of surface water body affected by the
  spill. Filled in when resource affected is surface water." The dataset gives no reporter, no remarks, no time of
  day and no point; DEC's own search of the spills database and its bulk archive are not read here.

Requests (each counted in meta.requests; at most MAX_REQUESTS a run; PAUSE_S between two)
  A read is the service's own count of the rows WHERE selects (count(*) and count(distinct spill_number)), then the rows
  themselves (one answer, $limit LIMIT, ordered by spill number), both GETs through the shared transport with each
  answer held to MAX_BYTES while it is received. A read is made once in READ_EVERY_H hours (a day less the pipeline's
  slack), counted from each attempt, on the first run, and RETRY_H after an attempt that failed; a run between rebuilds the records from the saved spills with no request. So a run makes 2
  requests or none.

  WHERE takes the rows dated (spill_date) from 2000-01-01 whose material_name holds any of LIKE_WORDS: the spellings of
  manure, the animal and farm words, and the near misses that are counted (milk, whey, silage, lagoon). The fixed code
  below then decides each row (1,216 rows of 1,207 spills on 2026-12-23, 590,331 bytes).

Failed reads (the saved spills stay; meta.errors, state table.last_failure; the feed's health is false)
  A read fails, and nothing of it is folded, when a request fails or answers an error or a redirect; when an answer
  passes MAX_BYTES or is not JSON of the expected shape; when the count is not a number or is LIMIT or more; when the
  rows' fields (the service's X-SODA2-Fields header) lack one of NEEDED (a re-laid-out dataset) or a row holds a field
  not in NEEDED; when a row has no 7-digit spill_number or no spill_date, a date that is not a day as the service writes
  it, a quantity, recovered amount or region that is not a number, a text that is not text, or a material that holds
  none of LIKE_WORDS; when the rows are not the service's count, in rows or in spills; when the answer holds no row; or
  when it holds fewer than SHORT_SHARE (nine tenths) of the spills the last good read held or of the saved spills still
  listed; or when a field is filled on fewer rows than FILLED_SHARE of the last good read's (waterbody or received_date
  blanked on every row is a changed answer). A spill a good read no longer holds keeps its record: raw.no_longer_listed_since (the day of the first read
  without it) and raw.last_seen_in_source (the day of the last read that held it). A failed read stays in every run's
  output until a read succeeds.

Selection (a row's material_name, its "other  -  " prefix and HTML entities taken off, by fixed rules)
  Kept: a material that names manure in any spelling or casing (MANURE: "manure", "other  -  LIQUID MANURE", "other  -
  cow manure", "other  -  maneur", "other  -  menure", "other  -  water/manuer mix", "other  -  Manure and possible
  oil"); animal waste or feces, or a livestock animal's waste or feces ("animal waste", "other  -  animal feces",
  "other  -  chicken feces", "other  -  chicken waste", "pig sludge"); dairy waste(s) ("dairy wastes", "other  -  DAIRY WASTE
  WATER"); farm waste; poultry litter. Left out, counted in meta.left_out by reason: a material that names manure only
  as a smell ("other  -  manure smell"); milk, whey and other dairy products ("milk", "whey", "buttermilk", "other  -
  dairy by product waste"); silage and silage leachate; lagoon foam; other animal materials (fats, parts, feed, dead
  animals, a pet's waste); feces of no livestock animal ("other  -  Human feces", "other  -  waste, feces, urine");
  and anything else the words caught ("farm chemicals", "other  -  Mushroom Farm", "other  -  kitty litter"). A spill
  is kept when one of its rows is; it is left out with the reason of its first row otherwise.

Records (one per spill_number; event id ny-dec-spills-farm:<spill_number>; event_type farm_release, status "unknown",
no end, no point)
  - The spill's kept rows are its lines (a spill with two manure lines keeps both materials: 0405840); its other rows
    of the selection stay in raw.other_lines as served. A farm line the dataset no longer lists while the spill is
    still listed (its manure row gone, its milk row still there) keeps its place on the record, in raw.earlier_lines
    with the day it was first missing. `material` and farm.material_as_written are the kept lines'
    materials as written, joined by "; ".
  - record_kind complaint (a report to the state's spill hotline, as entered: DEC's words quoted in
    raw.record_kind_basis), EXCEPT a spill a kept line of which has waterbody filled: DEC's record that surface water is
    the resource affected, so agency_record with water_reached "yes", farm.water_reached_words quoting the column and
    DEC's description of it. Every other spill is "not stated".
  - The water's name: waterbody as written. A value made only of words that name no particular water (NO_NAME_WORDS:
    "UNNAMED", "UNKNOWN", "CREEK", "POND", "WETLANDS", "CULVERT&DITCH", "ROADSIDE DITCH", "CLASS C(T) STREAM"; the part
    after a place word such as NEAR is not read: "POND NEAR DAISY BARN") gives no waterbody_text; the record still
    quotes DEC's column, and raw.water_name_note says why no name is given. Any other value, abbreviated or doubled
    ("SALMON CRK/LK ONTARI"), is waterbody_text as written, left to the pipeline's own name rules.
  - Times: started_at spill_date (raw.started_basis "incident"), reported_at received_date, each at day precision, the
    day read in New York (America/New_York): the dataset gives days only, so no clock is set. A row with no
    received_date has no reported_at. close_date is the case's closing: raw.case_closed only, never an end.
  - The place as written: program_facility_name (farm.facility_as_written; often the farm, sometimes a label such as a
    road), street_1, street_2, locality, county, zip_code, swis_code, dec_region in raw. source and contributing_factor
    as written in raw; farm.cause_as_written the contributing factor unless it is "Unknown".
  - Quantity: a kept line's quantity with its units, as the service writes them ("2000.00 Pounds"), only above zero
    (0 is DEC's unknown); a figure with no units is the figure alone ("2500.00"), no unit supplied; volume_gal and
    volume_text for one such line in Gallons. recovered likewise
    gives farm.recovered_as_written (DEC: its units are the quantity's).
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of): the materials, then the facility's name.
  - source_url opens the spill's own rows on the open data site (the dataset's query for its spill number).

The search app (ingest/ny_dec_spills_app.py: its requests, budget, time limit and stops)
  Every refresh, the dataset due or not, asks DEC's public spills search app for the detail of each saved spill that
  makes a record and has none saved, the newest first, and of each spill whose dataset rows changed since its detail
  was read (a detail of a closed spill is not read again); a run with no detail due asks nothing. A run whose dataset is
  not due reads the saved spills and saves the details beside them, with no request to the dataset. The app's part
  never fails the dataset's read: when it stops, the saved details stay and the records carry what they had. The run's
  line ends with what the app's part did ("spills search:" its note in meta.app.note, its requests, the details due
  and read, the answers not taken). A saved detail gives the record:
  - the time of day: started_at takes Spill_Time and reported_at Received_Time, read as New York's clock, each only
    where the app's date (Spill_Date, Date_Spill_Reported) is the dataset's day; where it differs, the dataset's day
    stands and raw.app_dates_differ names which (both dates are kept: raw.lines, raw.app). 00:00:00 for both times is
    no time given. time_precision is minute when every time the record has carries a clock;
  - the resource affected, as written, of the record's materials (Resource_Affected in the materials list): one that
    names Surface Water makes a complaint DEC's record that surface water is affected (agency_record, water_reached
    "yes", the field and DEC's glossary sentence quoted), also where the dataset's waterbody is empty: then the app's
    Waterbody, where it names a water, is the water's name (raw.water_name_basis). A record the dataset already makes
    an agency record stays one; when the app's resource names no surface water, raw.app_disagreement says so and
    meta.app.disagreements counts it. Unknown, Soil, On Land, In Sewer, Groundwater or Air alone change nothing;
  - Source_Name, Cause_Name, the app's Waterbody, Close_Date and the spill's page in the app, in raw.app.

Run from pipeline/: python -m ingest.ny_dec_spills_farm [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--file ANSWER]
  --file reads a saved answer ({"fields": [...], "rows": [...]}, as the raw directory keeps it) instead of the network
  (tests, replays); its own length stands for the count, and it is read whatever the hour.
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest import ny_dec_spills_app as A
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "ny-dec-spills-farm"
DATASET = "https://data.ny.gov/resource/u44d-k5fk.json"
HOMEPAGE = "https://data.ny.gov/Energy-Environment/Spill-Incidents/u44d-k5fk"
STATE_PATH = BUILD_DIR / "ny-dec-spills-farm-state.json"
AUTHORITY = "New York State Department of Environmental Conservation, spill incidents"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
FROM_DAY = "2000-01-01"
LIKE_WORDS = ("manur", "maneur", "menur", "manuer", "animal", "livestock", "dairy", "farm", "feces", "chicken",
              "poultry", "turkey", "cattle", "cow", "hog", "swine", "pig", "horse", "litter", "silage", "lagoon",
              "milk", "whey")
WHERE = ("(" + " OR ".join(f"lower(material_name) like '%{w}%'" for w in LIKE_WORDS) + ")"
         f" AND spill_date >= '{FROM_DAY}T00:00:00'")
LIMIT = 50000               # one answer; a count at or above it is a failed read, never a partial one
MAX_REQUESTS = 2            # a run's budget: the count and the rows
MAX_BYTES = 16_000_000      # an answer held to this while it is received (590,331 bytes for 1,216 rows on 2026-12-23)
SHORT_SHARE = 0.9           # a read with fewer spills than this share of the last good read's, or of the saved, is short
READ_EVERY_H = 23.5         # a read once a day, counted from each attempt: 24 hours less the pipeline's 30 minutes of
                            # slack (cadence.SLACK), so an hourly run that starts a few minutes early still reads daily
RETRY_H = 1                 # after a failed attempt, the next hourly run tries again
FILLED_SHARE = 0.9          # a read in which a field is filled on fewer rows than this share of the last good read's is
FILLED_MIN = 10             # refused, for a field the last good read filled on at least this many rows
PAUSE_S = 1.0               # between two requests to the host
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json"}
# every field the dataset serves (X-SODA2-Fields, 2026-12-23): a row omits a field it holds no value for
NEEDED = ("spill_number", "program_facility_name", "street_1", "street_2", "locality", "county", "zip_code",
          "swis_code", "dec_region", "spill_date", "received_date", "contributing_factor", "waterbody", "source",
          "close_date", "material_name", "material_family", "quantity", "units", "recovered")
DATES = ("spill_date", "received_date", "close_date")
NUMBERS = ("dec_region", "quantity", "recovered")
DAY_RE = re.compile(r"(\d{4})-(\d\d)-(\d\d)T00:00:00(?:\.000)?")     # a floating timestamp holding a day
NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
SPILL_RE = re.compile(r"\d{7}")
LIKE_RE = re.compile("|".join(LIKE_WORDS), re.I)
OTHER_PREFIX = re.compile(r"^\s*other\s*-\s*", re.I)
# manure in any spelling the dataset holds: manure, maneur, menure, manuer (and their endings)
MANURE = re.compile(r"\bm[ae]n(?:ure|uer|eur|ur)\w*", re.I)
LIVESTOCK = r"(?:animals?|livestock|chickens?|poultry|turkeys?|cattle|cows?|hogs?|swine|pigs?|horses?)"
FARM_WASTE = re.compile(rf"\b{LIVESTOCK}[\s-]+(?:wastes?|waste-?water|feces|faeces|sludge|slurry)\b|"
                        r"\bdairy[\s-]+(?:wastes?|waste-?water)\b|\bfarm[\s-]+(?:wastes?|waste-?water)\b|"
                        r"\b(?:poultry|chicken|turkey)\s+litter\b", re.I)
SMELL = re.compile(r"\b(?:smell\w*|odou?rs?)\b", re.I)
SMELL_WORDS = re.compile(r"(?:smell\w*|odou?rs?|of|like|strong|only|bad|foul|heavy|complaints?|from|the|a|an|and|"
                         r"in|air|area|chickens?|poultry|hogs?|pigs?|swine|dairy|cows?|cattle|beef|horses?|turkeys?|"
                         r"livestock|animals?|farms?)", re.I)
DAIRY_PRODUCT = re.compile(r"\b(?:milk(?!y)\w*|whey|buttermilk|dairy|cheese|ice\s+cream|cream)\b", re.I)
SILAGE = re.compile(r"\bsilage\b", re.I)
LAGOON = re.compile(r"\blagoon\b", re.I)
ANIMAL_MATERIAL = re.compile(rf"\b{LIVESTOCK}\b|\bdog\b|\bpet\b", re.I)
FECES = re.compile(r"\bfe(?:a)?ces\b", re.I)
REASONS = LeftOutLabels({
    "smell": "manure named only as a smell",
    "dairy": "milk, whey or another dairy product",
    "silage": "silage or silage leachate",
    "lagoon": "lagoon foam",
    "animal": "another animal material (fats, parts, feed, dead animals, a pet's waste)",
    "feces": "feces of no livestock animal",
    "other": "not farm waste",
})
# the words of a waterbody value that name no particular water: water and conduit nouns, the words for no name, and
# the qualifiers DEC's entries put before them ("PVT FARM POND", "CLASS C(T) STREAM", "CREEK [NOT GROUNDW]")
NO_NAME_WORDS = frozenset((
    "creek", "creeks", "cr", "crk", "pond", "ponds", "stream", "streams", "river", "rivers", "lake", "lakes", "brook",
    "brooks", "swamp", "wetland", "wetlands", "marsh", "tributary", "tributaries", "trib", "ditch", "ditches", "dtich",
    "culvert", "culverts", "drainage", "roadway", "roadside", "road", "man", "made", "personal", "pvt", "private",
    "farm", "feeder", "unnamed", "unamed", "un", "named", "unknown", "unk", "name", "class", "c", "t", "not",
    "groundw", "groundwater", "storm", "drain", "the", "a", "an", "of", "to", "and", "small", "surface", "water",
    "waterbody", "none", "na", "n", "retention", "detention", "canal", "canals", "basin", "basins", "holding", "storage",
    "sediment", "tile", "swale", "gully", "puddle", "field", "lagoon", "manmade"))
# a place word after the water's noun begins a description of where ("POND NEAR DAISY BARN"): not read for a name
WHERE_WORDS = frozenset(("near", "behind", "beside", "next", "at", "by", "on", "in", "along", "across", "off", "below",
                         "above", "from", "adjacent", "between"))
WATERBODY_DESCRIPTION = ("Name of surface water body affected by the spill. Filled in when resource affected is surface "
                         "water.")
RECORD_NOTE = ('DEC on the dataset: "Data is entered from each spill incident as reported. NYSDEC is unable to field '
               'check and verify all reported information." A spill is listed as a report to the state\'s spill '
               'hotline unless DEC filled in its waterbody column ("' + WATERBODY_DESCRIPTION + '") or DEC\'s spills '
               'search gives Surface Water as the resource affected ("' + A.GLOSSARY + '").')
APP_TIME_NOTE = ("The dataset gives days; DEC's search app gives the time of day of the spill and of the report. "
                 "Each time is read as New York's clock (America/New_York) on the dataset's day.")
TIME_NOTE = ("The dataset gives the spill's date and the date DEC received the report, as days with no time; each is "
             "read as that day in New York.")
LIMITS = ("A spill DEC entered that names manure or another livestock waste among its materials. The dataset gives the "
          "spill and received dates, the place as written, the material, the quantity, the source and cause DEC "
          "entered and the name of a water affected when one was entered; it gives no reporter, no remarks, no time of "
          "day, no point and no end of the release.")


def clean(v) -> str | None:
    """A served text with its HTML entities decoded and its ends trimmed; None for an empty one."""
    s = html.unescape(str(v)).strip() if v is not None else ""
    return s or None


# ---------------------------------------------------------------- the network

class DatasetError(ValueError):
    """A dataset read that cannot be folded (module docstring, Failed reads)."""


def _take(counter: Requests) -> None:
    if not counter.take():
        raise DatasetError("the run's request budget is spent")


def _bounded_body(r) -> bytes:
    """The answer's body, held to MAX_BYTES while it is received (a stated length over it is refused first)."""
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise DatasetError(f"the dataset's answer states more than {MAX_BYTES} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise DatasetError(f"the dataset's answer passed {MAX_BYTES} bytes: not read")
        body.append(piece)
    return b"".join(body)


def get_query(params: dict, counter: Requests, get=None) -> tuple[list, list | None]:
    """(the answer's JSON list, its fields from X-SODA2-Fields or None): one GET of the dataset by the shared
    transport, counted; a redirect, an error or an answer that is not a list is a failed read."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = http_get(DATASET, get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 180),
                 params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise DatasetError("the dataset answered with a redirect")
        r.raise_for_status()
        body = _bounded_body(r)
        fields_header = r.headers.get("X-SODA2-Fields")
    finally:
        r.close()
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise DatasetError("the dataset did not answer JSON") from e
    if isinstance(d, dict) and d.get("error"):
        raise DatasetError("the dataset answered an error")
    if not isinstance(d, list):
        raise DatasetError("the dataset's answer is not a list")
    fields = None
    if fields_header is not None:
        try:
            fields = json.loads(fields_header)
        except ValueError as e:
            raise DatasetError("the dataset's field list cannot be read") from e
        if not isinstance(fields, list):
            raise DatasetError("the dataset's field list cannot be read")
    return d, fields


def _whole(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.fullmatch(r"\d+", v.strip()):
        return int(v.strip())
    return None


def check_rows(rows: list, fields: list | None, what: str) -> list[dict]:
    """The rows of an answer; DatasetError when the fields lack one of NEEDED, or a row is not one the reader reads
    (module docstring, Failed reads)."""
    if fields is None:
        raise DatasetError(f"{what} gives no field list: not read")
    missing = [n for n in NEEDED if n not in fields]
    if missing:
        raise DatasetError(f"{what} lacks the fields {', '.join(missing)}: a changed dataset, not read")
    out = []
    for a in rows:
        if not isinstance(a, dict):
            raise DatasetError(f"{what} has a row that is not an object")
        extra = [k for k in a if k not in NEEDED]
        if extra:
            raise DatasetError(f"{what} has a row with a field the reader does not know: a changed dataset, not read")
        bad = [k for k, v in a.items() if not isinstance(v, str)]
        bad += [k for k in DATES if k in a and isinstance(a[k], str) and not DAY_RE.fullmatch(a[k])]
        bad += [k for k in NUMBERS if k in a and isinstance(a[k], str) and not NUMBER_RE.fullmatch(a[k].strip())]
        if not isinstance(a.get("spill_number"), str) or not SPILL_RE.fullmatch(a["spill_number"]):
            bad.append("spill_number")
        if not a.get("spill_date"):
            bad.append("spill_date")
        if bad:
            raise DatasetError(f"{what} has a row whose {', '.join(dict.fromkeys(bad))} the reader cannot read: a "
                               "changed dataset, not read")
        if not LIKE_RE.search(a.get("material_name") or ""):
            raise DatasetError(f"{what} holds a row whose material is none of the words asked for: not the rows asked "
                               "for")
        if a["spill_date"][:10] < FROM_DAY:
            raise DatasetError(f"{what} holds a row dated before {FROM_DAY}: not the rows asked for")
        out.append(a)
    return out


def read_dataset(counter: Requests, get=None) -> dict:
    """{count, spills, fields, rows}: the service's counts and the rows WHERE selects; DatasetError when either is not
    whole."""
    c, _ = get_query({"$select": "count(*) as n, count(distinct spill_number) as s", "$where": WHERE}, counter, get)
    n = _whole(c[0].get("n")) if c and isinstance(c[0], dict) else None
    s = _whole(c[0].get("s")) if c and isinstance(c[0], dict) else None
    if n is None or s is None:
        raise DatasetError("the dataset gave no count")
    if n >= LIMIT:
        raise DatasetError(f"the dataset counts {n} rows, more than one answer")
    rows, fields = get_query({"$where": WHERE, "$order": "spill_number,:id", "$limit": str(LIMIT)}, counter, get)
    rows = check_rows(rows, fields, "the dataset's rows")
    if len(rows) != n:
        raise DatasetError(f"the dataset answered {len(rows)} rows where it counts {n}: a short answer")
    spills = len({a["spill_number"] for a in rows})
    if spills != s:
        raise DatasetError(f"the dataset answered {spills} spills where it counts {s}: a short answer")
    return {"count": n, "spills": s, "fields": fields, "rows": rows}


def saved_answer(path: str) -> dict:
    """A read from a saved answer ({"fields": [...], "rows": [...]}); its own length stands for the count."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get("rows"), list):
        raise DatasetError(f"saved answer {Path(path).name} is not an answer the reader keeps")
    rows = check_rows(d["rows"], d.get("fields"), f"saved answer {Path(path).name}")
    return {"count": len(rows), "spills": len({a["spill_number"] for a in rows}), "fields": d.get("fields"),
            "rows": rows}


# ---------------------------------------------------------------- the state

def by_spill(rows: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for a in rows:
        out.setdefault(a["spill_number"], []).append(a)
    return out


def fold(state: dict, read: dict, at: str) -> None:
    """Merge a whole read into state; DatasetError, before anything is folded, when it holds no row, fewer than
    SHORT_SHARE of the last good read's spills or of the saved spills still listed, or a field filled on fewer rows than
    FILLED_SHARE of the last good read's (a field the last read filled on FILLED_MIN rows or more: an answer that blanks
    the waterbody or the received date of every row is a changed answer, never a set of new facts). A farm line of a
    saved spill that the read no longer holds, while the spill is still listed, is kept in earlier_lines with the day of
    the first read without it, so the spill's record stands; it leaves that list when the row, or a row of its
    material, is listed again (missing_lines). The last good read's filled counts are those of the saved lines of the
    spills still listed."""
    spills = by_spill(read["rows"])
    filled = {k: sum(1 for a in read["rows"] if clean(a.get(k))) for k in NEEDED}
    # the last good read's rows are the saved lines of the spills it listed
    held = [a for r in (state.get("spills") or {}).values() if not r.get("gone_at") for a in r.get("lines") or []]
    before = {k: sum(1 for a in held if clean(a.get(k))) for k in NEEDED}
    thin = [k for k in NEEDED if (before.get(k) or 0) >= FILLED_MIN and filled[k] < FILLED_SHARE * before[k]]
    if thin:
        raise DatasetError(f"the dataset fills {', '.join(thin)} on fewer rows than the last read: a changed answer, the "
                           "saved spills stay")
    saved = state.setdefault("spills", {})
    listed = [k for k, r in saved.items() if not r.get("gone_at")]
    last = (state.get("table") or {}).get("spills") or 0
    if not spills:
        raise DatasetError("the dataset answered no row: the saved spills stay")
    if len(spills) < SHORT_SHARE * last:
        raise DatasetError(f"the dataset holds {len(spills)} spills where the last read held {last}: a short answer, "
                           "the saved spills stay")
    if len(spills) < SHORT_SHARE * len(listed):
        raise DatasetError(f"the dataset holds {len(spills)} spills where {len(listed)} are saved: a short answer, the "
                           "saved spills stay")
    for num, lines in spills.items():
        r = saved.setdefault(num, {"first_seen_at": at})
        earlier = missing_lines(r.get("lines") or [], r.get("earlier_lines") or [], lines, at)
        if earlier:
            r["earlier_lines"] = earlier
        else:
            r.pop("earlier_lines", None)
        r["lines"] = lines
        r["last_seen_at"] = at
        r.pop("gone_at", None)
    for num, r in saved.items():
        if num not in spills and not r.get("gone_at"):
            r["gone_at"] = at
    t = state.setdefault("table", {})
    t.pop("last_failure", None)
    t.update(read_at=at, count=read["count"], spills=len(spills), filled=filled)


def _key(a: dict) -> str:
    return material_text(a.get("material_name")).lower()


def missing_lines(old: list[dict], earlier: list[dict], new: list[dict], at: str) -> list[dict]:
    """The farm lines of a spill that a read no longer holds, each {row, no_longer_listed_since}: every new row takes
    one saved row (the last read's lines, then the lines already missing), the same row first, else one of the same
    material (a row DEC edited); a farm row no new row takes is missing, since this read or since the day it was first
    missing. Two rows of one material are two lines: one gone keeps its place."""
    pool = [(a, None) for a in old] + [(e["row"], e.get("no_longer_listed_since")) for e in earlier]
    for a in new:
        i = next((i for i, (b, _) in enumerate(pool) if b == a), None)
        if i is None:
            i = next((i for i, (b, _) in enumerate(pool) if _key(b) == _key(a)), None)
        if i is not None:
            pool.pop(i)
    return [{"row": b, "no_longer_listed_since": since or at[:10]} for b, since in pool
            if material_class(b.get("material_name")) == "farm"]


# ---------------------------------------------------------------- the record's rules

def material_text(v) -> str:
    """A material as the rules read it: HTML entities decoded, the "other  -  " prefix taken off."""
    return OTHER_PREFIX.sub("", clean(v) or "")


def material_class(v) -> str:
    """"farm" for a material that names manure or another livestock waste, else the key of its reason (REASONS)."""
    m = material_text(v)
    if MANURE.search(m):
        words = re.findall(r"\w+", m)
        if SMELL.search(m) and all(MANURE.fullmatch(w) or SMELL_WORDS.fullmatch(w) for w in words):
            return "smell"
        return "farm"
    if FARM_WASTE.search(m):
        return "farm"
    for key, rx in (("dairy", DAIRY_PRODUCT), ("silage", SILAGE), ("lagoon", LAGOON), ("feces", FECES),
                    ("animal", ANIMAL_MATERIAL)):
        if rx.search(m):
            return key
    return "other"


def names_no_water(value: str | None) -> bool:
    """Whether a waterbody value names no particular water: every word before a place word (WHERE_WORDS) is one of
    NO_NAME_WORDS ("UNNAMED", "CREEK", "CULVERT&DITCH", "POND NEAR DAISY BARN")."""
    words = re.findall(r"[a-z0-9]+", (value or "").lower())
    cut = next((i for i, w in enumerate(words) if w in WHERE_WORDS and i > 0), len(words))
    return all(w in NO_NAME_WORDS for w in words[:cut])


def day_of(v) -> str | None:
    m = DAY_RE.fullmatch(v or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def day_iso(v) -> str | None:
    """The day of a served date as the start of that day in New York (precision day: no clock is set)."""
    d = day_of(v)
    if not d:
        return None
    y, mo, da = (int(x) for x in d.split("-"))
    return datetime(y, mo, da, tzinfo=TZ).isoformat()


def figure(v) -> Decimal | None:
    """A served amount above zero, or None (blank, and DEC's 0 for unknown)."""
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d > 0 else None


def amounts(lines: list[dict], key: str) -> list[tuple[str, Decimal, str]]:
    """(text as written, figure, unit) of each line's amount above zero: with its units when the row gives them, else
    the figure alone (unit "")."""
    out = []
    for a in lines:
        f, unit = figure(a.get(key)), clean(a.get("units")) or ""
        if f is not None:
            out.append((f"{str(a.get(key)).strip()} {unit}".strip(), f, unit))
    return out


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, recovered_as_written, volume_gal, volume_text} of the kept lines (module docstring)."""
    out = {}
    q, rec = amounts(lines, "quantity"), amounts(lines, "recovered")
    if q:
        out["quantity_as_written"] = "; ".join(t for t, _, _ in q)
        if len(q) == 1 and q[0][2].lower() in ("gallon", "gallons"):
            f = q[0][1]
            whole = f == f.to_integral_value()
            out["volume_gal"] = int(f) if whole else float(f)
            n = f"{int(f):,}" if whole else f"{f.normalize():,f}"
            out["volume_text"] = f"{n} {'gallon' if f == 1 else 'gallons'}"
    if rec:
        out["recovered_as_written"] = "; ".join(t for t, _, _ in rec)
    return out


def spill_url(num: str) -> str:
    """The dataset's own query for one spill: an address that opens that spill's rows."""
    return f"{DATASET}?spill_number={quote(num, safe='')}"


def first(lines: list[dict], key: str) -> str | None:
    return next((clean(a.get(key)) for a in lines if clean(a.get(key))), None)


def distinct(lines: list[dict], key: str) -> list[str]:
    return list(dict.fromkeys(clean(a.get(key)) for a in lines if clean(a.get(key))))


def record(num: str, saved: dict, at: str, detail: dict | None = None) -> tuple[dict | None, str | None]:
    """(the farm_release record of a saved spill, None) or (None, why it is left out). detail: the spill's saved
    entry of the search app (state["details"][num]), whose times, resource affected, source and cause the record takes
    by the rules of the module docstring (The search app)."""
    lines = saved.get("lines") or []
    earlier = [e for e in saved.get("earlier_lines") or [] if material_class(e["row"].get("material_name")) == "farm"]
    classes = [material_class(a.get("material_name")) for a in lines]
    kept = [a for a, c in zip(lines, classes) if c == "farm"] + [e["row"] for e in earlier]
    if not kept:
        return None, REASONS[classes[0]] if classes else REASONS["other"]
    head = next((a for a, c in zip(lines, classes) if c == "farm"), None) or (lines[0] if lines else kept[0])
    others = [a for a, c in zip(lines, classes) if c != "farm"]
    materials = distinct(kept, "material_name")
    material = "; ".join(materials)
    waters = distinct(kept, "waterbody")
    facility = first(kept, "program_facility_name")
    factor = first(kept, "contributing_factor")
    animal, animal_basis = S.animal_of(material, None, facility)
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the material (material_name)", 1)
                        .replace("the site's name", "the facility the spill names (program_facility_name)", 1))
    q = quantity(kept)
    farm = {"record_kind": "agency_record" if waters else "complaint", "material_as_written": material,
            "animal": animal, "water_reached": "yes" if waters else "not stated"}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if waters:
        farm["water_reached_words"] = (f'waterbody: "{"; ".join(waters)}" (DEC\'s description of the column: '
                                       f'"{WATERBODY_DESCRIPTION}")')
    for k in ("quantity_as_written", "recovered_as_written"):
        if q.get(k):
            farm[k] = q[k]
    if factor and factor.lower() != "unknown":
        farm["cause_as_written"] = factor
    if facility:
        farm["facility_as_written"] = facility
    named = [w for w in waters if not names_no_water(w)]
    unnamed = [w for w in waters if names_no_water(w)]
    started = day_iso(head.get("spill_date"))
    reported = day_iso(head.get("received_date"))
    raw = {"spill_number": num, "state": "NY", "county": clean(head.get("county")),
           "locality": clean(head.get("locality")), "street_1": clean(head.get("street_1")),
           "street_2": clean(head.get("street_2")), "zip_code": clean(head.get("zip_code")),
           "swis_code": clean(head.get("swis_code")), "dec_region": clean(head.get("dec_region")),
           "source": clean(head.get("source")), "contributing_factor": factor,
           "material_family": distinct(kept, "material_family"),
           "record_kind_basis": (f"DEC's waterbody column is filled in ({WATERBODY_DESCRIPTION!r}): DEC's record that "
                                 "surface water is the resource affected" if waters else
                                 "DEC's waterbody column is empty: a spill report as entered, which DEC states it is "
                                 "unable to field check and verify"),
           "waterbody_as_written": waters or None, "case_closed": day_of(head.get("close_date")),
           "lines": kept, "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "date_basis": ("spill_date, the date of the spill, and received_date, the date DEC received the report; "
                          "close_date is the case's closing, not the end of a release"),
           "limits": LIMITS, "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at,
           "started_basis": "incident", "reported_precision": "day" if reported else None,
           "started_precision": "day"}
    if others:
        raw["other_lines"] = others
    if earlier:
        # a farm line the dataset no longer lists for this spill: kept as last read, with the day it was first missing
        raw["earlier_lines"] = earlier
    if unnamed and not named:
        raw["water_name_note"] = ("DEC's waterbody column reads " + ", ".join(repr(w) for w in unnamed) +
                                  ": a water with no particular name, so no water is named")
    if q.get("quantity_as_written"):
        raw["quantity_basis"] = ("quantity with units, as DEC entered them: \"Amount of substance found/spilled\"; "
                                 "DEC notes that it can include contaminated soil or water")
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    if not reported:
        raw["reported_note"] = "the dataset gives no received date for this spill"
    precision = "day"
    app = (detail or {}).get("detail")
    if app:
        started, reported, precision, named = with_app(app, detail, head, materials, waters, named,
                                                       started, reported, farm, raw)
    return event(source_id=SOURCE_ID, source_record_id=num, event_type="farm_release", status="unknown",
                 waterbody_text="; ".join(named) or None, lat=None, lon=None, coord_source=None,
                 started_at=started, ended_at=None, time_precision=precision, reported_at=reported,
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_seen_at") or at,
                 material=material, volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag="unknown", authority=AUTHORITY, advice_text=None, source_url=spill_url(num), raw=raw,
                 parse_error=None, farm=farm), None


def with_app(app: dict, detail: dict, head: dict, materials: list[str], waters: list[str],
             named: list[str], started, reported, farm: dict, raw: dict):
    """(started, reported, precision, named) after the search app's detail (module docstring, The search app); farm
    and raw are changed in place."""
    sp_day, rc_day = day_of(head.get("spill_date")), day_of(head.get("received_date"))
    a_sp, a_rc = app["Spill_Date"].strip(), app["Date_Spill_Reported"].strip()
    s_clock, r_clock = app["Spill_Time"].strip(), app["Received_Time"].strip()
    no_clock = s_clock in ("", "00:00:00") and r_clock in ("", "00:00:00")
    res = A.resources(app, materials, material_text, material_class)
    raw["app"] = {"spill_date": a_sp, "spill_time": s_clock, "received_date": a_rc, "received_time": r_clock,
                  "resource_affected": res, "waterbody": clean(app["Waterbody"]), "close_date": A.close_day(app["Close_Date"]),
                  "source_name": clean(app["Source_Name"]), "cause_name": clean(app["Cause_Name"]),
                  "materials": app.get("materials"), "read_at": detail.get("read_at"),
                  "page": A.DETAIL_PAGE.format(n=raw["spill_number"])}
    precisions = []
    differ = []
    for which, day, a_day, clock, now in (("spill", sp_day, a_sp, s_clock, started),
                                          ("received", rc_day, a_rc, r_clock, reported)):
        if not day:
            continue
        t = None
        if a_day != day:
            differ.append(which)
        elif not no_clock:
            t, why = A.clock_iso(day, clock, TZ)
            if why:
                raw.setdefault("app_clock_notes", []).append(why)
        if which == "spill":
            started = t or started
            raw["started_precision"] = "minute" if t else "day"
        else:
            reported = t or reported
            raw["reported_precision"] = "minute" if t else "day"
        precisions.append("minute" if t else "day")
    if differ:
        raw["app_dates_differ"] = differ       # the dataset's days stand; both are kept (raw.lines, raw.app)
    if any(p == "minute" for p in precisions):
        raw["time_note"] = APP_TIME_NOTE
    if no_clock:
        raw["app_time_note"] = "the search app gives 00:00:00 for both times: read as no time given"
    precision = "minute" if precisions and all(p == "minute" for p in precisions) else "day"
    surface = [r for r in res if A.SURFACE.search(r)]
    if surface and farm["record_kind"] == "complaint":
        farm["record_kind"], farm["water_reached"] = "agency_record", "yes"
        farm["water_reached_words"] = (f'the search app\'s Resource Affected: "{"; ".join(surface)}" (DEC\'s glossary: '
                                       f'"{A.GLOSSARY}")')
        raw["record_kind_basis"] = ("DEC's search app gives Surface Water as the resource affected: DEC's record that "
                                    "surface water is the resource affected")
        app_water = clean(app["Waterbody"])
        if not waters and app_water:
            raw["waterbody_as_written"] = [app_water]
            if names_no_water(app_water):
                raw["water_name_note"] = (f"DEC's search app's Waterbody reads {app_water!r}: a water with no particular "
                                          "name, so no water is named")
            else:
                named = [app_water]
                raw["water_name_basis"] = "the search app's Waterbody (the dataset's waterbody is empty)"
    elif waters and not surface:
        raw["app_disagreement"] = ("the dataset's waterbody names a water and the search app's resource affected reads "
                                   + (", ".join(repr(r) for r in res) if res else "nothing"))
    return started, reported, precision, named


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, left-out counts by reason) of every saved spill, newest spill first."""
    out, left = [], {}
    details = state.get("details") or {}
    for num, saved in sorted((state.get("spills") or {}).items()):
        r, why = record(num, saved, at, details.get(num))
        if r is None:
            left[why] = left.get(why, 0) + 1
            continue
        out.append(r)
    out.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items()))


def material_counts(state: dict) -> dict:
    """{class: {material as written: rows}} of the saved rows: what the rules kept and left out."""
    out: dict[str, dict] = {}
    for saved in (state.get("spills") or {}).values():
        for a in saved.get("lines") or []:
            c = material_class(a.get("material_name"))
            name = "farm" if c == "farm" else REASONS[c]
            m = clean(a.get("material_name")) or ""
            out.setdefault(name, {})[m] = out.setdefault(name, {}).get(m, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _hours_since(a: str | None, b: str) -> float:
    try:
        ta = datetime.fromisoformat(str(a).replace("Z", "+00:00"))
        tb = datetime.fromisoformat(str(b).replace("Z", "+00:00"))
    except ValueError:
        return float("inf")
    if ta.tzinfo is None or tb.tzinfo is None:
        return float("inf")
    return (tb - ta).total_seconds() / 3600


def due(state: dict, at: str) -> bool:
    """Whether a read is due: never attempted, or the last attempt READ_EVERY_H hours or more before `at` (an
    attempt in the future, a clock set back, is no attempt); RETRY_H after an attempt that failed."""
    t = state.get("table") or {}
    h = _hours_since(t.get("checked_at"), at)
    return not (0 <= h < (RETRY_H if t.get("last_failure") else READ_EVERY_H))


def app_spills(state: dict, at: str) -> dict[str, dict]:
    """The saved spills still listed that make a record: the ones whose detail the app is asked for."""
    return {num: sp for num, sp in (state.get("spills") or {}).items()
            if not sp.get("gone_at") and record(num, sp, at)[0] is not None}


def main(argv=None, get=None, app_get=None, app_post=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    saved_file = _arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    counter, errors, note, read = Requests(MAX_REQUESTS), [], "not due", None
    table = state.setdefault("table", {})
    if saved_file or due(state, at):
        note = "failed"
        if not saved_file:
            table["checked_at"] = at
        try:
            read = saved_answer(saved_file) if saved_file else read_dataset(counter, get)
            fold(state, read, at)
            note = f"read: {read['count']} rows, {read['spills']} spills"
        except (requests.RequestException, ValueError, OSError) as e:
            read = None
            state.setdefault("table", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    last_failure = (state.get("table") or {}).get("last_failure")
    if last_failure:
        errors.append(f"dataset: {last_failure.get('reason')}")
    if read and not saved_file:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "count": read["count"],
                                                             "fields": read["fields"], "rows": read["rows"]}))
    app = state.setdefault("app", {})
    app_counter = Requests(A.MAX_REQUESTS)
    app_out = {"note": "not asked: a saved answer is read" if saved_file else "not asked: no spill saved",
               "due": 0, "read": 0, "left": {}, "stop": None}
    # every refresh, the dataset due or not: the details of the saved spills; a run with no detail due makes no request
    if not saved_file and state.get("spills"):
        app["checked_at"] = at
        app_out = A.read_details(app_spills(state, at), state, at, app_counter, app_get, app_post)
        app.update(note=app_out["note"], last_run={k: app_out[k] for k in ("due", "read", "left", "stop")})
    recs, left = records(state, at)
    write_json(state_path, state)
    kinds = [r["farm"]["record_kind"] for r in recs]
    meta = {"registry_ids": [SOURCE_ID], "dataset": DATASET, "where": WHERE, "limits": LIMITS,
            "requests": counter.made, "request_budget": MAX_REQUESTS,
            "table": {"note": note, **(state.get("table") or {})},
            "spills_saved": len(state.get("spills") or {}), "records": len(recs),
            "agency_records": kinds.count("agency_record"), "complaints": kinds.count("complaint"),
            "left_out": left, "materials": material_counts(state),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": ("the dataset's days, each read as that day in New York (America/New_York); the spills "
                             "search's time of day on those days, read as New York's clock"),
            "errors": errors[:10],
            "app": {"note": app_out["note"], "requests": app_counter.made, "request_budget": A.MAX_REQUESTS,
                    "details_saved": sum(1 for d in (state.get("details") or {}).values() if d.get("detail")),
                    "last": app.get("last_run"),
                    "records_with_a_time": sum(1 for r in recs if r["raw"].get("started_precision") == "minute"
                                               or r["raw"].get("reported_precision") == "minute"),
                    "agency_records_by_resource": sum(1 for r in recs if r["farm"].get("water_reached_words", "")
                                                      .startswith("the search app")),
                    "disagreements": sorted(r["source_record_id"] for r in recs if r["raw"].get("app_disagreement")),
                    "dates_differ": sorted(r["source_record_id"] for r in recs if r["raw"].get("app_dates_differ"))},
            "cadence": (f"the dataset's count and rows (2 requests) once in {READ_EVERY_H} hours; the spills search's "
                        "detail of each due spill every refresh (3 version requests and one a spill, at most "
                        f"{A.WALL_S // 60} minutes)")}
    if not state.get("spills"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no dataset read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: dataset {note}; {len(recs)} records ({kinds.count('complaint')} complaints), "
          f"{sum(left.values())} spills left out; {_n(counter.made, 'dataset request')}; "
          f"{app_line(app_out, app_counter)}")
    return 0 if state.get("spills") else 1


def _n(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def app_line(app_out: dict, app_counter: Requests) -> str:
    """What the spills search's part of the run did, for the run's line: its note (a fixed word of the reader: what it
    read, or why it stopped), its requests, the details due, read and the answers not taken."""
    left = sum((app_out.get("left") or {}).values())
    return (f"spills search: {app_out['note']}; {_n(app_counter.made, 'request')}, {app_out.get('due') or 0} due, "
            f"{app_out.get('read') or 0} read, {_n(left, 'answer')} not taken")


if __name__ == "__main__":
    sys.exit(main())
