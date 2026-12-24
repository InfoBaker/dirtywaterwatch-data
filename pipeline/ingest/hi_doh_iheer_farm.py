"""Hawaii Department of Health, Hazard Evaluation and Emergency Response Office: the incidents whose own words name
livestock waste, as farm waste releases -> data/build/events/hi-doh-iheer-farm.json.

Source (registry hi-doh-iheer-farm; public, no sign-in, no key)
  The office's public incident module, iHEER (https://eha-cloud.doh.hawaii.gov/iheer/), draws its list from
  https://eha-cloud.doh.hawaii.gov/iheer/api/incidents, asked with "Accept: application/json": {page,
  totalResultsCount, list}, one object per reported release the office logged, with its case number, release name,
  the time it was reported, a summary, the medium the office recorded, the place and the office's status. Its keywords
  parameter matches only "case number, release name or NRC incident report number" (the module's own words), never a
  summary, so a keyword search misses a release named only in its summary (case 20040304-1400, "Flooding of Paakea
  Road": "Area contaminated by Pig Waste discharging into waterways."). The service honours maxResults: the whole list
  is one answer (17,555 incidents from 1980 to 2026-12-16, 52 MB, on 2026-12-23), read once a week.
  Not read: the notes (the module shows them only to the office's staff), the caller's name and telephone, and the
  staff fields (assignedSosc, createdBy, updatedBy); a release record needs none of them.

Requests (each counted in meta.requests; PAUSE_S before; RUN_LIMIT_S a run)
  One GET of the whole list through the shared transport, once in READ_EVERY_H hours counted from each attempt,
  RETRY_H after an attempt that failed; a run between rebuilds the records from the saved incidents with no request.
  The answer is held to MAX_BYTES while it is received; a run starts no request after RUN_LIMIT_S (25 minutes) and
  gives the request no more time than is left.

Failed reads (the saved incidents stay; meta.errors and table.last_failure; the feed's health is false)
  A read fails, and nothing of it is folded, when the request fails or answers an error or a redirect; when the answer
  passes MAX_BYTES or the run's time limit while it is received, is not JSON {page, totalResultsCount, list}, counts
  MAX_RESULTS incidents or more, or lists a number other than its own totalResultsCount; when an incident has no
  whole-number id, an id another incident has, a field the reader reads missing (REQUIRED) or a text field that is not
  text; when it holds no incident, or fewer than SHORT_SHARE (nine tenths) of the last good read's. A kept incident a
  good read no longer lists keeps its record (raw.no_longer_listed_since, raw.last_seen_in_source); a field of a kept
  incident that a later answer leaves empty (PRESERVE) keeps its saved value, with the day it was first missing in
  raw.missing_from_source.

Selection (fixed words, never a model)
  The farm rule of ingest/hi_doh_cwb_farm.py (farm_rule) over the incident's release name and summary: livestock waste
  or a livestock operation named with a release, no hedge before it, not a smell alone, not a landmark; or a dairy
  with its lagoon or retention pond and a release. Only incidents reported (in Hawaii) from FROM_DAY, 2000-01-01, are
  kept; the earlier ones the rule keeps (two of cow manure, 1996 and 1997) are
  counted. Left out and counted by reason.

Records (one per incident id; event id hi-doh-iheer-farm:<id>; event_type farm_release; status unknown; no end)
  - record_kind agency_record: the office's own record of a reported release (raw.record_kind_basis).
  - Times: the service writes reportedOn and actualReleaseOn in UTC with no zone: 14,326 of the 14,580 incidents whose
    case number is the Hawaii date and time (YYYYMMDD-HHMM) match reportedOn read as UTC and written in Hawaii time.
    A value at exactly 10:00:00 UTC is midnight in Hawaii, the day alone (2,718 reportedOn values, 6,771
    actualReleaseOn values): day precision. reported_at is reportedOn; started_at is actualReleaseOn when the office
    gives one (raw.started_basis "actualReleaseOn"), else none. closedOn is a day (8,524 of its values sit at 00:00,
    before the report's own time on the same day): the case's closing, raw.case_closed, never an end.
  - water_reached by the shared clause rules (ia_dnr_focomp_spills.water_reached) over the office's summary; otherwise
    "not stated". The office's medium (primaryMediaImpacted) is the whole incident's and stays in raw. The water's name:
    the office's waterBody when it gives one, else a name the shared rules read.
  - The point: the incident's own location as the office gives it (a public location of type Release Source, Release
    Area, Reported Location or Approximate Location, in that order, inside Hawaii: its Census outline when the status
    build's outline file is on the machine, else HAWAII_BOX), with its type in raw.point_basis.
  - The same release posted by the Clean Water Branch: an incident whose summary or status refers it to the Clean
    Water Branch, reported on the day a Clean Water Branch farm advisory on the same island was posted or the day
    before or after, and whose location, city or water body names a place the advisory's title, location or
    description names ("Ookala"), is duplicate_of that advisory (data/build/events/hi-doh-cwb-farm.json, written earlier in the same
    run: the modules run in name order); the duplicate stays listed and colours nothing.
  - material and farm.material_as_written: the words that name the waste, as written. animal by the shared rule.
    farm.facility_as_written: a named dairy, farm, ranch or piggery in the release name or summary.

Run from pipeline/: python -m ingest.hi_doh_iheer_farm [--at ISO] [--state PATH] [--out PATH] [--cwb PATH]
    [--file ANSWER]
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, http_get, now_iso, read_json
from common import write_events, write_json
from ingest import hi_doh_cwb_events as H
from ingest import hi_doh_cwb_farm as F
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "hi-doh-iheer-farm"
URL = "https://eha-cloud.doh.hawaii.gov/iheer/api/incidents"
APP = "https://eha-cloud.doh.hawaii.gov/iheer/"
INCIDENT_URL = "https://eha-cloud.doh.hawaii.gov/iheer/#!/incident/{id}/details/view"
STATE_PATH = BUILD_DIR / "hi-doh-iheer-farm-state.json"
CWB_EVENTS = EVENTS_DIR / f"{F.SOURCE_ID}.json"
AUTHORITY = "Hawaii Department of Health, Hazard Evaluation and Emergency Response Office"
TZ_NAME = "Pacific/Honolulu"
TZ = ZoneInfo(TZ_NAME)
FROM_DAY = "2000-01-01"
MAX_RESULTS = 40000         # asked of the service; a count at or above it is a failed read, never a partial one
MAX_BYTES = 200_000_000     # an answer held to this while it is received (52,063,970 bytes on 2026-12-23)
SHORT_SHARE = 0.9
READ_EVERY_H = 7 * 24 - 0.5     # once a week, counted from each attempt (less the pipeline's 30 minutes of slack)
RETRY_H = 6                 # after a failed attempt (the answer is about 52 MB)
PAUSE_S = 1.0
RUN_LIMIT_S = 25 * 60
HEADERS_JSON = {**HEADERS, "Accept": "application/json"}
HAWAII_BOX = (-160.6, 18.8, -154.7, 22.4)       # west, south, east, north: the main islands
POINT_KINDS = {"RS": "Release Source", "RA": "Release Area", "RL": "Reported Location", "AL": "Approximate Location"}
CWB_RX = re.compile(r"\bClean\s+Water\s+Branch\b|\bCWB\b", re.I)
TEXT_FIELDS = ("caseNumber", "releaseName", "summary", "primaryMediaImpacted", "waterBody", "location", "city", "state",
               "zipCode", "taxMapKey", "status", "statusComment", "notifiedAgencies", "responseMeasuresTaken",
               "nrcIncidentReportNumber", "coordinationNeeded", "isNotificationValid", "releaseDuration")
KEEP = TEXT_FIELDS + ("id", "reportedOn", "actualReleaseOn", "closedOn", "followupReceivedOn", "isDrill",
                      "isFugitiveDumping", "isReportNoteworthy", "callerIsAnonymous")
LOCATION_FIELDS = ("locationType", "description", "comment", "geometry", "centroid", "isPublic")
# the fields the reader reads (the service sends every field with every incident: all 17,555 on 2026-12-23)
REQUIRED = ("id", "caseNumber", "releaseName", "reportedOn", "actualReleaseOn", "closedOn", "summary",
            "primaryMediaImpacted", "waterBody", "location", "city", "island", "locations", "status", "statusComment")
LOCATION_REQUIRED = ("locationType", "geometry", "isPublic")
# a kept incident's fields that a later answer blanks keep their saved values (raw.missing_from_source)
PRESERVE = ("caseNumber", "releaseName", "reportedOn", "actualReleaseOn", "closedOn", "summary", "primaryMediaImpacted",
            "waterBody", "location", "city", "island", "locations", "status", "statusComment")
REASONS = LeftOutLabels({**F.REASONS, "early": f"reported before {FROM_DAY}", "no_date": "no report date"})
RECORD_NOTE = ("The Hazard Evaluation and Emergency Response Office logs each release reported to it as an incident "
               "with a case number, a summary and its status. This incident's own words name livestock waste.")
TIME_NOTE = ("The office's list gives its times in UTC. They are written here in Hawaii time; a time at midnight in "
             "Hawaii marks the day alone.")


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


def check_answer(d) -> list[dict]:
    if not isinstance(d, dict) or not isinstance(d.get("list"), list):
        raise AnswerError("the answer is not {page, totalResultsCount, list}")
    total = d.get("totalResultsCount")
    if isinstance(total, bool) or not isinstance(total, int):
        raise AnswerError("the answer gives no count")
    if total >= MAX_RESULTS:
        raise AnswerError(f"the service counts {total} incidents, more than one answer")
    rows = d["list"]
    if len(rows) != total:
        raise AnswerError(f"the service answered {len(rows)} incidents where it counts {total}: a short answer")
    ids = set()
    for e in rows:
        if not isinstance(e, dict) or isinstance(e.get("id"), bool) or not isinstance(e.get("id"), int):
            raise AnswerError("the answer holds an incident with no id")
        if e["id"] in ids:
            raise AnswerError("the answer lists one incident twice: not the service's whole list")
        ids.add(e["id"])
        if any(k not in e for k in REQUIRED):
            raise AnswerError("the answer holds an incident without a field the reader reads: a changed answer")
        locs = e["locations"]
        if not isinstance(locs, list) or any(not isinstance(x, dict) or any(k not in x for k in LOCATION_REQUIRED)
                                             for x in locs):
            raise AnswerError("the answer holds a location without a field the reader reads: a changed answer")
        if any(e.get(k) is not None and not isinstance(e[k], str) for k in ("releaseName", "summary", "reportedOn",
                                                                           "actualReleaseOn", "primaryMediaImpacted")):
            raise AnswerError("the answer holds an incident whose text is not text")
    return rows


def read_list(counter: Requests, deadline: float, get=None) -> list[dict]:
    if deadline - time.monotonic() <= PAUSE_S:
        raise AnswerError("the run's time limit is reached")
    time.sleep(PAUSE_S)
    if not counter.take():
        raise AnswerError("the run's request budget is spent")
    r = http_get(URL, get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS_JSON,
                 timeout=(20, max(1.0, min(600.0, deadline - time.monotonic()))),
                 params={"maxResults": str(MAX_RESULTS)}, stream=True, allow_redirects=False, request_budget=counter)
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
    return check_answer(d)


# ---------------------------------------------------------------- times

def utc(v) -> datetime | None:
    m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2}):(\d{2})", v or "") if isinstance(v, str) else None
    if not m:
        return None
    try:
        return datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:{m.group(3)}:{m.group(4)}").replace(tzinfo=UTC)
    except ValueError:
        return None


def hawaii(v) -> tuple[str | None, str | None]:
    """(the time written in Hawaii, its precision): a UTC value at exactly 10:00:00 is midnight in Hawaii, the day
    alone; any other value is to the minute."""
    t = utc(v)
    if t is None:
        return None, None
    local = t.astimezone(TZ)
    if (local.hour, local.minute, local.second) == (0, 0, 0) and not re.search(r"\.\d*[1-9]", v):
        return datetime(local.year, local.month, local.day, tzinfo=TZ).isoformat(), "day"
    return local.isoformat(timespec="seconds"), "minute"


def report_day(row: dict) -> str | None:
    t, _ = hawaii(row.get("reportedOn"))
    return t[:10] if t else None


# ---------------------------------------------------------------- the state

def keep_row(e: dict) -> dict:
    out = {k: e.get(k) for k in KEEP if k in e}
    isl = e.get("island") if isinstance(e.get("island"), dict) else None
    out["island"] = {k: isl.get(k) for k in ("name", "county") if k in isl} if isl else None
    out["locations"] = [{k: loc.get(k) for k in LOCATION_FIELDS if k in loc}
                        for loc in (e.get("locations") or []) if isinstance(loc, dict)]
    subs = e.get("incidentSubstances")
    if subs:
        out["incidentSubstances"] = subs
    return out


def texts_of(row: dict) -> list[str]:
    return [str(row[k]) for k in ("releaseName", "summary") if row.get(k)]


def keep_saved(row: dict, prev: dict, at: str) -> dict:
    """A kept incident's fields (PRESERVE) that this answer leaves empty take their saved values. Returns {field: the
    day it was first missing}."""
    missing = dict(prev.get("missing") or {})
    # the incident's locations no longer give the point they gave (a location's geometry blanked): the saved locations
    # stand, as an emptied field does
    lost_point = point(row)[2] is None and point(prev["row"])[2] is not None
    for k in PRESERVE:
        if (row.get(k) in (None, "", [], {}) or (k == "locations" and lost_point)) and \
                prev["row"].get(k) not in (None, "", [], {}):
            row[k] = prev["row"][k]
            missing.setdefault(k, at[:10])
        else:
            missing.pop(k, None)
    return missing


def fold(state: dict, rows: list[dict], at: str) -> dict:
    t = state.setdefault("table", {})
    last = t.get("incidents") or 0
    if not rows:
        raise AnswerError("the service answered no incident: the saved incidents stay")
    if len(rows) < SHORT_SHARE * last:
        raise AnswerError(f"the service lists {len(rows)} incidents where the last read listed {last}: a short answer, "
                          "the saved incidents stay")
    saved = state.setdefault("incidents", {})
    left: dict[str, int] = {}
    seen = set()
    for e in rows:
        prev = saved.get(str(e["id"]))
        e = keep_row(e)
        missing = keep_saved(e, prev, at) if prev and prev.get("row") else {}
        rule = F.farm_rule(texts_of(e))
        if not rule["kept"]:
            why = REASONS[rule["reason"]]
        else:
            day = report_day(e)
            why = REASONS["no_date"] if day is None else (REASONS["early"] if day < FROM_DAY else None)
        if why:
            left[why] = left.get(why, 0) + 1
            continue
        rid = str(e["id"])
        seen.add(rid)
        s = saved.setdefault(rid, {"first_seen_at": at})
        s["row"] = e
        if missing:
            s["missing"] = missing
        else:
            s.pop("missing", None)
        s["last_seen_at"] = at
        s.pop("gone_at", None)
    for rid, s in saved.items():
        if rid not in seen and not s.get("gone_at"):
            s["gone_at"] = at
    t.pop("last_failure", None)
    t.update(read_at=at, incidents=len(rows), kept=len(seen), left_out=dict(sorted(left.items())))
    return left


# ---------------------------------------------------------------- the record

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
    """Inside Hawaii: its outline, with the status build's slack (provisional_outfalls.coord_problem), when the
    outline file is here; else inside HAWAII_BOX."""
    x0, y0, x1, y1 = HAWAII_BOX
    if not (x0 <= lon <= x1 and y0 <= lat <= y1):
        return False
    g = state_outline("HI")
    if g is None:
        return True
    from build import provisional_outfalls as P
    return P.coord_problem(lat, lon, "HI", {"HI": g}) is None


def point(row: dict) -> tuple[float | None, float | None, str | None]:
    for kind in POINT_KINDS:
        for loc in row.get("locations") or []:
            if loc.get("locationType") != kind or loc.get("isPublic") is not True:
                continue
            m = re.fullmatch(r"\s*POINT\s*\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)\s*", loc.get("geometry") or "")
            if not m:
                continue
            lon, lat = float(m.group(1)), float(m.group(2))
            if in_state(lat, lon):
                return lat, lon, kind
    return None, None, None


def reached(row: dict) -> dict:
    """The shared clause rules over the office's summary (the incident's medium is the whole incident's, never read as
    the livestock waste's: it stays in raw)."""
    return S.water_reached([], [row["summary"]] if row.get("summary") else [])


# words that name no particular place: street and state words, the water kinds and generic words of a place
PLACE_STOP = frozenset(("road", "rd", "street", "st", "highway", "hwy", "avenue", "ave", "lane", "ln", "drive", "dr",
                        "place", "pl", "hi", "hawaii", "island", "the", "and", "unknown", "unassigned", "water", "waters",
                        "ocean", "coast", "coastal", "shore", "shoreline", "beach", "park", "point", "county", "city",
                        "town", "area", "north", "south", "east", "west", "upper", "lower", "unnamed", "near", "from",
                        "wastewater", "discharge", "spill", "sewage", "advisory", "with", "within", "into") +
                       tuple(H.WATER_KINDS) + ("gulches", "streams", "harbors", "bays", "rivers"))


def place_words(text: str | None) -> set[str]:
    """The place names of a text, folded (diacritics and the okina away, lower case), four letters or more, street and
    state words, water kinds and other words that name no particular place left out: "Ookala Rd, ‘O‘Okala, HI 96774"
    -> {"ookala"}; "Alpha Stream" -> {"alpha"}."""
    return {w for w in re.findall(r"[a-z]{4,}", H.fold(text or "").lower()) if w not in PLACE_STOP}


def cwb_duplicate(row: dict, cwb: list[dict]) -> str | None:
    """The Clean Water Branch farm advisory this incident copies (module docstring), or None: the incident refers it
    to the Clean Water Branch, the two are on the same island and within a day of each other, and a place the incident
    gives (its location, its city, its water body) is named in the advisory's own words."""
    said = " ".join(str(row.get(k) or "") for k in ("summary", "statusComment"))
    day = report_day(row)
    isl = ((row.get("island") or {}).get("name") or "").strip().lower()
    places = place_words(" ".join(str(row.get(k) or "") for k in ("location", "city", "waterBody")))
    if not CWB_RX.search(said) or not day or not isl or not places:
        return None
    d = datetime.fromisoformat(day).date()
    for r in cwb:
        posted = (r.get("published_at") or r.get("started_at") or "")[:10]
        raw = r.get("raw") or {}
        if not posted or (raw.get("island") or "").strip().lower() != isl:
            continue
        theirs = place_words(" ".join(str((raw.get("row") or {}).get(k) or "") for k in
                                      ("title", "locationName", "description")))
        if abs((datetime.fromisoformat(posted).date() - d).days) <= 1 and places & theirs:
            return r.get("event_id")
    return None


def record(rid: str, saved: dict, at: str, cwb: list[dict]) -> dict:
    row = saved["row"]
    texts = texts_of(row)
    rule = F.farm_rule(texts)
    material = "; ".join(rule["words"]) or None
    fac = F.facility(texts)
    animal, animal_basis = S.animal_of(material, None, fac, [row.get("summary") or ""])
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the words naming the waste", 1)
                        .replace("the incident statement", "the office's summary", 1)
                        .replace("the site's name", "the facility the incident names", 1))
    w = reached(row)
    reported, rprec = hawaii(row.get("reportedOn"))
    started, sprec = hawaii(row.get("actualReleaseOn"))
    closed = (row.get("closedOn") or "")[:10] if re.match(r"\d{4}-\d\d-\d\d", row.get("closedOn") or "") else None
    lat, lon, kind = point(row)
    farm = {"record_kind": "agency_record", "material_as_written": material, "animal": animal,
            "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w["answer"] == "yes" and w.get("words"):
        farm["water_reached_words"] = w["words"]
    if fac:
        farm["facility_as_written"] = fac
    water = (row.get("waterBody") or "").strip() or (w.get("waterbody_text") if w["answer"] == "yes" else None)
    raw = {"incident": row, "state": "HI", "island": (row.get("island") or {}).get("name"),
           "county": (row.get("island") or {}).get("county"),
           "farm_rule": [{"rule": m["rule"], "words": m["words"], "sentence": m["sentence"]} for m in rule["found"]],
           "record_kind_basis": "the office's own record of a release reported to it, with its case number",
           "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "started_basis": "actualReleaseOn" if started else None, "case_closed": closed,
           "reported_precision": rprec, "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at}
    if kind:
        raw["point_basis"] = f"the office's location for the incident ({kind}, {POINT_KINDS[kind]})"
    if w["answer"] == "no" and w.get("words"):
        raw["_no_water_reason"] = w["words"]
    elif w["answer"] == "not stated" and w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    if saved.get("missing"):
        raw["missing_from_source"] = dict(saved["missing"])
    dup = cwb_duplicate(row, cwb)
    if dup:
        raw["duplicate_basis"] = ("the incident is referred to the Clean Water Branch, was reported on the day the "
                                  "Clean Water Branch posted its advisory on the same island or the day before or "
                                  "after, and its place is named in the advisory")
    precision = sprec or rprec
    return event(source_id=SOURCE_ID, source_record_id=rid, event_type="farm_release", status="unknown",
                 waterbody_text=water or None, lat=lat, lon=lon, coord_source="source" if kind else None,
                 started_at=started, ended_at=None, time_precision=precision, reported_at=reported,
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_seen_at") or at,
                 material=material, authority=AUTHORITY, advice_text=None, source_url=INCIDENT_URL.format(id=rid),
                 raw=raw, parse_error=None, farm=farm, duplicate_of=dup)


def records(state: dict, at: str, cwb: list[dict]) -> list[dict]:
    out = [record(rid, s, at, cwb) for rid, s in (state.get("incidents") or {}).items() if s.get("row")]
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out


# ---------------------------------------------------------------- the run

def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = F._arg(argv, "--at") or now_iso()
    state_path = Path(F._arg(argv, "--state") or STATE_PATH)
    out = Path(F._arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    cwb_path = Path(F._arg(argv, "--cwb") or CWB_EVENTS)
    saved_file = F._arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    counter, note = Requests(1), "not due"
    deadline = time.monotonic() + RUN_LIMIT_S
    table = state.setdefault("table", {})
    t = table
    h = F._hours_since(t.get("checked_at"), at)
    is_due = not (0 <= h < (RETRY_H if t.get("last_failure") else READ_EVERY_H))
    if saved_file or is_due:
        note = "failed"
        if not saved_file:
            table["checked_at"] = at
        try:
            rows = (check_answer(json.loads(Path(saved_file).read_text(encoding="utf-8"))) if saved_file
                    else read_list(counter, deadline, get))
            fold(state, rows, at)
            note = f"read: {len(rows)} incidents"
        except (requests.RequestException, ValueError, OSError) as e:
            state.setdefault("table", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    errors = []
    lf = (state.get("table") or {}).get("last_failure")
    if lf:
        errors.append(f"incidents: {lf.get('reason')}")
    cwb = [r for r in ((read_json(cwb_path, {}) or {}).get("records") or []) if isinstance(r, dict)]
    recs = records(state, at, cwb)
    write_json(state_path, state)
    meta = {"registry_ids": [SOURCE_ID], "endpoint": URL, "app": APP, "requests": counter.made,
            "table": {"note": note, **(state.get("table") or {})}, "records": len(recs),
            "duplicates": sorted(r["source_record_id"] for r in recs if r.get("duplicate_of")),
            "left_out": (state.get("table") or {}).get("left_out") or {},
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "UTC in the service, written in Hawaii time (Pacific/Honolulu); 10:00:00 UTC is a day",
            "errors": errors[:10],
            "cadence": f"the whole list (1 request) once in {READ_EVERY_H} hours; no request between"}
    if not (state.get("table") or {}).get("read_at"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: incidents {note}; {len(recs)} records; {counter.made} requests")
    return 0 if (state.get("table") or {}).get("read_at") else 1


if __name__ == "__main__":
    sys.exit(main())
