"""Jefferson County (Alabama) Environmental Services' sewer overflow advisories -> data/build/events/al-jefferson-county-soa.json

Source (register row AL:al-jefferson-county-public-notice)
  "Jefferson County, AL Environmental Services Department, Sanitary Sewer Overflow Advisories", https://soa.jccal.org/.
  Since December 2026 the page is a JavaScript application: it draws its table (Date, Time, Location, City, Zip,
  Affected Waterway, Downstream Of, Reason, Status, Date Resolved), its map, its count ("N records available") and its
  "Download CSV" button in the browser from the county's public list, GET /api/overflowadvisory, asked with no filter
  on load and with ?year=&month= (city, waterway) when a reader filters; /api/overflowadvisory/years gives the Year
  list (2012 to the current year). Each item: advisoryDate ("2026-12-09T00:00:00"), advisoryTime ("09:37", 24-hour),
  location, city, zip, affectedWaterway, downstreamOf, reason, status, resolvedDate, latLong, and the county's own
  fields (id, manholeNumber, the staff entry and edit times and user names, deleteReason), which are not kept. Until
  December 2026 the page was an ASP.NET form whose "Download as CSV file" button gave OverflowAdvisories.csv
  (parse_csv, kept for saved exports). The page does not define "Status" (every row reads "Resolved") or "Date
  Resolved": both are kept as the source's words (raw.status_as_written, raw.date_resolved) and never read as the end
  of the overflow.
  Law: none named on the page. Ala. Admin. Code r. 335-6-6-.12(l)6.(v) requires the permittee to report a notifiable
  overflow to "the public" as soon as possible; the county's other public channels are subscriber alerts.

Reading (our user agent, no token and no cookie kept between runs; one request a second, PAUSE_S)
  - The years list, then the list for each month, as the page asks (?year=&month=).
  - First run of this reader (state without api_history_read_at) or --backfill: every month from BACKFILL_FROM's
    year (2012) to the current month, oldest first, then the page's own unfiltered list once, whose length and rows
    must equal the months' (the service states no count of its own; the page counts the list it loads). No request
    is started after RUN_WALL_S (8 minutes; the feed cap is 10): the months left are read first in the next run.
    About 180 requests and 4 minutes for 2012 to 2026.
  - Then hourly: each month of the current year to date, and of the year before during January (a record posted late
    for December, or a row the county edits, is read again).
  - A bot check (http_fallback: the host is read directly only, DIRECT_ONLY_HOSTS), a sign-in, a refusal (HTTP 401,
    403, 405, 407 or 429) or an answer that is not the JSON list stops the run as a barrier: no further request, and
    no other address or proxy plan is tried. Any other failed request stops the run too. The months read before it
    are kept; the run's health is false.
  - Rows are mapped to the export's fields (the time as "9:37AM", the dates as "YYYY-MM-DD"), so a row read from the
    list keeps the id and the stored form it had from the export. A row with no readable date is not read: the others
    are kept, the read is partial (health false) and the row is named by its date text only (meta.rows_not_read).

Records (one sso record per row; the table has no id)
  - Rows are kept as safe_row gives them: the street and Downstream Of as written (decision 57), the point as the
    county gives it, or none with the reason when it is not one point in Alabama; the export itself is not saved.
    Rows saved before 2026-11-25 keep their scrubbed text until their year is read again.
  - source_record_id "<date>T<HHMM or 'day'>:<street key>": the row's date and time and its street, letters and
    digits with street words in one form and the house numbers cut (street_key, a key only, so the ids made before
    decision 57 stay). Rows sharing that key get "~<6 hex>" from their water, reason,
    point, city and ZIP, matched to the rows held before, so an id does not depend on the export's order
    (assign_ids; review 2026-11-17 P2-5).
  - Every row read is kept in data/build/al-jefferson-county-soa-state.json (the archive); records are rebuilt from it
    each run, so the hourly read of one year never drops the years the backfill read. A row the export no longer
    lists when its year is read again keeps its record with raw._missing_from_source_since.
  - Times: Date and Time are local wall-clock (Central: Jefferson County is in America/Chicago). started_at is that
    minute (time_precision minute); the export calls it only "Time", and it is kept as the time the county gives for
    the overflow. ended_at is null and status unknown: the table gives no end of the overflow, and "Date Resolved" is
    the date the county marked the advisory resolved (raw.date_resolved, a date, its own words). reported_at and
    published_at stay null (the table gives no posting time); raw._first_seen_at is our clock.
  - Water: "Affected Waterway" names the water and its GNIS id ("Shades Creek - IDN: 00153377": the id is the
    feature's GNIS id, the id the NHD water records carry). waterbody_text is the name; raw.gnis_id the id. The status
    build places the record by that name near the row's point (the repository's matcher), and only by that name:
    raw._placement named_water_only, so a name it cannot match never falls back to whatever water lies at the point
    (review 2026-11-17 P1-3).
    "NONE" is the county's statement that no waterway was affected: raw.reached_water false with the words, so the
    record is kept and placed on no water. "Downstream Of" is kept as written (raw.downstream_of; "N/A" is dropped).
  - Point: the MapLink latitude and longitude as the county gives them (decision 57). A point outside Alabama's box,
    or a link that is not one latitude and one longitude, is not used (raw._point_withheld says why).
  - Location: the street, the city and ZIP as written (decision 57).
  - Operator: discharger_id al-jefferson-county (Jefferson County Commission, the federal registry's operator). The
    row does not name the treatment plant or permit, so npdes_permit stays null and raw.operator_permits lists the
    county's permits.
  - Volume: the table gives none (volume_text null, estimate_flag unknown).
  - The same overflow is usually filed with ADEM (al-adem-sso-history, read before this module in the refresh): a
    county record is duplicate_of ADEM's report of the county's permits that began the same local day with its point
    within LINK_M metres (link_adem; the closest wins, one ADEM report per county record), so the status build counts
    it once and shows ADEM's report, which carries the start, stop, volume and permit. The link is not made when the
    two name different waters (build/status.py waters_differ), nor when ADEM's report names no water reached (its flag,
    its words or a placeholder: status.no_water_flag, reached_no_water, no_receiving_water) and the county names one
    (a dry-land record never absorbs a report of a water); raw._duplicate_basis says why a link was made.
Failures: exit 1 for a failed read or a barrier (the previous records and the months read before it kept); a first run
  stopped by RUN_WALL_S is a healthy read with meta.months_left (read first by the next run).
Run from pipeline/: python -m ingest.al_jefferson_county_soa [--backfill [--from 2012-01-01]] [--csv saved.csv --out events.json]
Cadence: hourly with the refresh (Alabama is live).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

from common import (BUILD_DIR, EVENTS_DIR, HEADERS, HOUSE_NUMBER_REMOVED, event, http_get, now_iso, read_json,
                    write_events, write_json)
from common import error_detail, error_text
from ingest.al_adem_sso import clean_text

SOURCE_ID = "al-jefferson-county-soa"
URL = "https://soa.jccal.org/"
HOST = "soa.jccal.org"
API = URL + "api/overflowadvisory"           # the list the page draws its table from
API_YEARS = API + "/years"
TZ_NAME = "America/Chicago"
TZ = ZoneInfo(TZ_NAME)
STATE_PATH = BUILD_DIR / "al-jefferson-county-soa-state.json"
ADEM_EVENTS = EVENTS_DIR / "al-adem-sso-history.json"
DISCHARGER_ID = "al-jefferson-county"
DISCHARGER = "Jefferson County Commission"
PERMITS = ["AL0022926", "AL0022934", "AL0023027", "AL0023647", "AL0023655", "AL0026913", "AL0050881", "AL0056120",
           "AL0067067"]                 # data/dischargers.json al-jefferson-county npdes_permits
AUTHORITY = "Jefferson County Environmental Services Department, Sanitary Sewer Overflow Advisories"
HEADER = ["Date", "Time", "Location", "City", "Zip", "Affected Waterway", "Downstream Of", "Reason", "Status",
          "Date Resolved", "MapLink", ""]
BACKFILL_FROM = "2012-01-01"
PAUSE_S = 1.0               # one request a second
RUN_WALL_S = 480            # no request started after 8 minutes (the feed cap, FEED_CAP_S, is 600)
API_DAY = re.compile(r"(\d{4}-\d{2}-\d{2})(?:T00:00:00(?:\.0+)?)?")
API_TIME = re.compile(r"(\d{1,2}):(\d{2})(?::\d{2})?")
SIGN_IN = re.compile(r"(?i)/(?:login|identity/account|sign-?in)\b")
REFUSED = {401, 403, 405, 407, 429}
LINK_M = 1000
AL_BOX = (-88.6, -84.8, 30.1, 35.1)          # lon min, lon max, lat min, lat max
POINT_DECIMALS = 3
# the one reason the list writes with commas, split by the unquoted export into two or three fields
SPLIT_REASON = re.compile(r"(?i)roots\s*,\s*grease\s*,?\s*or\s+debris")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
TIME = re.compile(r"(\d{1,2}):(\d{2})\s*([AP])M", re.I)
RESOLVED = re.compile(r"\s*(\d{4})/(\d{2})/(\d{2})\s*")
ZIP_AS_WRITTEN = re.compile(r"\s*\d{0,5}(?:-\d{4})?\s*")   # as typed: "35211", "3502", "352", blank
IDN = re.compile(r"^(.*?)\s*-\s*IDN:\s*0*(\d+)\s*$", re.I)
NUM = r"-?\d{1,3}\.\d+"
POINT = re.compile(rf"^\s*(?:lat\s*)?({NUM})\s*[,;/ ]\s*(?:long?\s*)?({NUM})\.?\s*$", re.I)
# a number left in a street after the scrub: a house number unless a route word stands before it (I-65, Hwy 150)
LEFT_NUMBER = re.compile(r"(?<![\w\-.\[])\d+[A-Za-z]?(?:\s*[-/]\s*\d+[A-Za-z]?)*(?![\w])")
# "33RD COURT N3444", "n1234 Main St": a number run into a direction letter (any case, any length)
GLUED_NUMBER = re.compile(r"(?i)\b([NSEW])(\d{1,6})\b")
# "5711Governor John Sevier", "12Main St": a number run into its street (an ordinal's two letters are not a street)
GLUED_BEFORE = re.compile(r"\b\d{1,6}(?=[A-Za-z]{3,}|(?!(?i:st|nd|rd|th)\b)[A-Za-z]{2}\b)")
ROUTE_BEFORE = re.compile(r"(?i)\b(?:highway|hwy|interstate|i|us|u\.s\.|sr|cr|route|rte|rt|county\s+road|co\.?\s*rd|"
                          r"state\s+road|exit|mile|lift\s+station|ls|pump\s+station)\s*[-#]?\s*$")


class ReadError(ValueError):
    """The page or the export is not the one this reader knows: a failed read, never "no overflows"."""


class Barrier(ReadError):
    """A bot check, a sign-in, a refusal or an answer that is not the list: the run stops and asks nothing more."""


# ---------------------------------------------------------------- text

def street_only(v: str | None) -> str | None:
    """Preserve the source public record (decision 57)."""
    return v


SUFFIXES = {"ROAD": "RD", "STREET": "ST", "AVENUE": "AVE", "AV": "AVE", "DRIVE": "DR", "LANE": "LN", "COURT": "CT",
            "PLACE": "PL", "CIRCLE": "CIR", "BOULEVARD": "BLVD", "PARKWAY": "PKWY", "PIKE": "PK", "HIGHWAY": "HWY",
            "TERRACE": "TER", "TRAIL": "TRL", "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}


def street_key(v: str | None) -> str:
    """KEY ONLY, never a published field. A comparison key for a street: the house numbers cut (identity_compat.al_street,
    the scrub as it stood before decision 57), letters and digits, street words in one form ("PINE GROVE ROAD" and
    "Pine Grove Rd." give "PINEGROVERD"; review 2026-11-17 P2-6). Decision 57 (2026-11-25) publishes the street as
    written; the key keeps the cut so record ids (public /event/<id>/ addresses) made before it stay the same, for a
    street saved scrubbed and for the same street read as written (Jefferson County, KUB, Memphis)."""
    from ingest.identity_compat import al_street
    s = (al_street(v) or "").replace(HOUSE_NUMBER_REMOVED, " ").upper()
    words = [SUFFIXES.get(w, w) for w in re.findall(r"[A-Z0-9]+", s)]
    return "".join(words)[:40] or "NOLOCATION"


def clock(v: str) -> tuple[int, int] | None:
    m = TIME.fullmatch(v.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not 1 <= h <= 12 or mi > 59:
        return None
    return h % 12 + (12 if m.group(3).upper() == "P" else 0), mi


def point(text: str) -> tuple[float | None, float | None, str | None]:
    """(lat, lon, None) as the county gives them, or (None, None, why the point is not used)."""
    t = " ".join((text or "").replace("\t", " ").split())
    if not t:
        return None, None, "the row gives no map point"
    m = POINT.match(t)
    if not m:
        return None, None, "the map link is not one latitude and one longitude"
    lat, lon = float(m.group(1)), float(m.group(2))
    if not (AL_BOX[2] <= lat <= AL_BOX[3] and AL_BOX[0] <= lon <= AL_BOX[1]):
        return None, None, "the map point lies outside Alabama"
    return lat, lon, None


# ---------------------------------------------------------------- the export

def parse_csv(text: str) -> tuple[list[dict], list[str]]:
    """(rows, the dates of the rows not read) from the export (module docstring). Raises ReadError when the header is
    not the known one."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or [h.strip() for h in lines[0].split(",")] != HEADER:
        raise ReadError(f"the export's header is not the known one: {lines[0][:120] if lines else '(empty)'!r}")
    rows, bad = [], []
    for line in lines[1:]:
        if not line.strip():
            continue
        row = parse_line(line)
        if row is None:
            d = line.split(",", 1)[0].strip()
            bad.append(d if DATE.fullmatch(d) else "(no date)")
        else:
            rows.append(row)
    return rows, bad


def parse_line(line: str) -> dict | None:
    t = line.split(",")
    if len(t) < 12 or not DATE.fullmatch(t[0].strip()) or t[-1].strip() or (t[1].strip() and clock(t[1]) is None):
        return None
    # Date Resolved: the last "YYYY/MM/DD" field; the status before it; the map point after it (to the trailing comma)
    ri = next((i for i in range(len(t) - 2, 2, -1) if RESOLVED.fullmatch(t[i])), None)
    if ri is None:
        return None
    status, resolved, maplink = t[ri - 1].strip(), t[ri].strip(), ",".join(t[ri + 1:-1])
    mid = t[2:ri - 1]                              # Location .. Reason
    # the reason: one field, or the two or three a comma splits "Roots, Grease or Debris" into
    n = 1
    for k in (3, 2):
        if len(mid) >= k + 5 and SPLIT_REASON.fullmatch(",".join(mid[-k:]).strip()):
            n = k
            break
    reason = " ".join(",".join(mid[-n:]).split())
    body = mid[:-n]                                # Location (may hold commas), City, Zip, Waterway, Downstream Of
    if len(body) < 5:
        return None
    location, city, zipc, water, down = ",".join(body[:-4]), body[-4], body[-3], body[-2], body[-1]
    if not ZIP_AS_WRITTEN.fullmatch(zipc) or re.search(r"\d", city):
        return None                                # the fields do not line up: not read
    y, mo, d = RESOLVED.fullmatch(resolved).groups()
    try:
        date(int(y), int(mo), int(d))
        date.fromisoformat(t[0].strip())
    except ValueError:
        return None
    return {"date": t[0].strip(), "time": t[1].strip(), "location": location.strip(), "city": city.strip(),
            "zip": zipc.strip(), "waterway": water.strip(), "downstream_of": down.strip(), "reason": reason,
            "status": status, "date_resolved": f"{y}-{mo}-{d}", "maplink": maplink.strip()}


def api_row(item) -> dict | None:
    """One item of the county's list in the export's fields (the time as "9:37AM", the dates as "YYYY-MM-DD"), or None
    when its date cannot be read. The county's own id, manhole number and staff fields are not kept."""
    if not isinstance(item, dict):
        return None
    d = API_DAY.fullmatch(str(item.get("advisoryDate") or "").strip())
    try:
        day = date.fromisoformat(d.group(1)).isoformat() if d else None
    except ValueError:
        day = None
    if not day:
        return None
    t = str(item.get("advisoryTime") or "").strip()
    hm = None
    if t:
        m = API_TIME.fullmatch(t)
        if m and int(m.group(1)) <= 23 and int(m.group(2)) <= 59:
            hm = int(m.group(1)), int(m.group(2))
        else:
            hm = clock(t)                          # "9:37 AM", as the export wrote it
        if hm is None:
            return None
    res = API_DAY.fullmatch(str(item.get("resolvedDate") or "").strip())

    def text_of(k):                                # as the export gave a field: its own words, trimmed
        v = item.get(k)
        return "" if v is None else str(v).strip()
    return {"date": day, "time": f"{hm[0] % 12 or 12}:{hm[1]:02d}{'PM' if hm[0] >= 12 else 'AM'}" if hm else "",
            "location": text_of("location"), "city": text_of("city"), "zip": text_of("zip"),
            "waterway": text_of("affectedWaterway"), "downstream_of": text_of("downstreamOf"),
            "reason": text_of("reason"), "status": text_of("status"),
            "date_resolved": res.group(1) if res else "", "maplink": text_of("latLong")}


def api_rows(items) -> tuple[list[dict], list[str]]:
    """(rows, the date texts of the items not read) from one answer of the list; ReadError when it is not a list."""
    if not isinstance(items, list):
        raise ReadError("the advisory list is not a list")
    rows, bad = [], []
    for item in items:
        r = api_row(item)
        if r is None:
            d = str((item or {}).get("advisoryDate") if isinstance(item, dict) else "")[:10]
            bad.append(d if DATE.fullmatch(d) else "(no date)")
        else:
            rows.append(r)
    return rows, bad


class Pace:
    """One request a second, and none started after RUN_WALL_S."""

    def __init__(self, sleep=time.sleep, clock=time.monotonic):
        self.sleep, self.clock, self.began, self.last, self.requests = sleep, clock, clock(), None, 0

    def over(self) -> bool:
        return self.clock() - self.began > RUN_WALL_S

    def __call__(self):
        if self.last is not None:
            wait = PAUSE_S - (self.clock() - self.last)
            if wait > 0:
                self.sleep(wait)
        self.last = self.clock()
        self.requests += 1


def ask(sess, url: str, params: dict | None, pace: Pace):
    """One request of the list (or the years list), as JSON. Barrier for a bot check, a sign-in, a refusal or an
    answer that is not JSON; requests.RequestException or ReadError for any other failure."""
    from http_fallback import BotCheck
    pace()
    try:
        r = http_get(url, get=sess.get, source_id=SOURCE_ID, params=params or None, timeout=(20, 60))
    except BotCheck:
        raise Barrier(f"bot check at {HOST}") from None
    for hop in [*getattr(r, "history", ()), r]:
        if SIGN_IN.search(urlparse(getattr(hop, "url", "") or "").path):
            raise Barrier(f"sign-in asked at {HOST}")
    if r.status_code in REFUSED:
        raise Barrier(f"refused at {HOST} (HTTP {r.status_code})")
    r.raise_for_status()
    ctype = (r.headers.get("content-type") or "").lower()
    if "json" not in ctype:
        raise Barrier(f"an answer that is not the advisory list at {HOST} ({ctype.split(';')[0] or 'no type'})")
    try:
        return r.json()
    except ValueError:
        raise ReadError("the advisory list is not readable JSON") from None


# ---------------------------------------------------------------- state and records

def row_hash(r: dict) -> str:
    return hashlib.sha256("\x1f".join(str(r.get(k) or "") for k in sorted(r)).encode()).hexdigest()[:16]


def safe_row(r: dict) -> dict:
    """The row as it is kept (state, ids, records): the street and Downstream Of as written, the map point as the county
    gives it or none with the reason (decision 57)."""
    lat, lon, why = point(r.get("maplink") or "")
    ds = " ".join((r.get("downstream_of") or "").split())
    out = {**r, "location": street_only(r.get("location")) or "",
           "downstream_of": ds if ds.upper() in ("", "N/A", "NA", "NONE") else (street_only(ds) or ""),
           "maplink": f"{lat}, {lon}" if lat is not None else ""}
    if why:
        out["point_withheld"] = r.get("point_withheld") or why     # safe_row of a kept row keeps the first reason
    return out


def base_id(r: dict) -> str:
    c = clock(r["time"]) if r.get("time") else None
    hm = f"{c[0]:02d}{c[1]:02d}" if c else "day"
    return f"{r['date']}T{hm}:{street_key(r['location'])}"


def ident(r: dict) -> str:
    """What tells two rows of one date, time and street apart (the water, reason, point, city and ZIP)."""
    from ingest.identity_compat import al_point
    lat, lon, _ = al_point(r.get("maplink") or "")
    r = {**r, "maplink": f"{lat}, {lon}" if lat is not None else ""}
    return hashlib.sha256("\x1f".join(str(r.get(k) or "") for k in ("waterway", "reason", "maplink", "city", "zip"))
                          .encode()).hexdigest()[:6]


def assign_ids(rows: list[dict], held: dict, base_of=base_id, ident_of=ident) -> list[tuple[str, dict]]:
    """(source_record_id, row) for one read, stable across reads (review 2026-11-17 P2-5): a row whose date, time and
    street no other row shares (in this read or the state) keeps the plain key; rows that share one are told apart by
    ident_of, matched first to the held row with the same ident, then (one left on each side) to the one held row
    left; a new one gets "<key>~<ident>" ("~2", "~3" more for rows identical in every field)."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(base_of(r), []).append(r)
    out = []
    for base, grp in groups.items():
        olds = {rid: h for rid, h in held.items() if rid == base or rid.startswith(base + "~")}
        taken, left = set(), []
        for r in grp:
            i = ident_of(r)
            rid = next((k for k, h in olds.items() if k not in taken and h.get("ident") == i), None)
            if rid:
                taken.add(rid)
                out.append((rid, r))
            else:
                left.append(r)
        spare = [k for k in olds if k not in taken]
        if len(left) == 1 and len(spare) == 1:
            out.append((spare[0], left[0]))
            continue
        for r in left:
            rid = base if not olds and len(grp) == 1 else f"{base}~{ident_of(r)}"
            n = 1
            while rid in taken or (rid in olds and rid not in spare):
                n += 1
                rid = f"{base}~{ident_of(r)}~{n}"
            taken.add(rid)
            out.append((rid, r))
    return out


def keyed(rows: list[dict], held: dict | None = None) -> list[tuple[str, dict]]:
    return assign_ids([safe_row(r) for r in rows], held or {})


def take(state: dict, years: list, rows: list[dict], now: str) -> dict:
    """Merge one read of the given years (2026) or months ("2026-12") into the state (rows kept only as safe_row gives
    them); returns counts."""
    periods = [str(p) for p in years]
    held = state.setdefault("rows", {})
    got = dict(keyed(rows, held))
    counts = Counter()
    for rid, r in got.items():
        h = row_hash(r)
        prev = held.get(rid)
        if prev is None:
            held[rid] = {"row": r, "hash": h, "ident": ident(r), "first_seen_at": now, "last_seen_at": now}
            counts["new"] += 1
        else:
            if prev.get("hash") != h:
                prev.update(row=r, hash=h, ident=ident(r), revised_at=now)
                counts["revised"] += 1
            else:
                counts["same"] += 1
            prev["last_seen_at"] = now
            prev.pop("missing_since", None)
    for rid, h in held.items():
        if any(rid.startswith(p) for p in periods) and rid not in got and not h.get("missing_since"):
            h["missing_since"] = now
            counts["missing"] += 1
    for p in periods:
        state.setdefault("years_read" if len(p) == 4 else "months_read", {})[p] = now
    return counts


def to_record(rid: str, h: dict) -> dict:
    r = safe_row(h["row"])
    c = clock(r["time"]) if r.get("time") else None
    d = date.fromisoformat(r["date"])
    st = datetime(d.year, d.month, d.day, *(c or (0, 0)), tzinfo=TZ)
    lat, lon, _ = point(r.get("maplink") or "")
    why = r.get("point_withheld")
    ww = " ".join((r.get("waterway") or "").split())
    m = IDN.match(ww)
    water, gnis = (m.group(1).strip(), m.group(2)) if m else (ww or None, None)
    raw = {"state": "AL", "county": "Jefferson", "time_zone": TZ_NAME, "location": r.get("location") or None,
           "city": r.get("city") or None, "zip": r.get("zip") or None,
           "affected_waterway_as_written": ww or None, "gnis_id": gnis,
           "reason": r.get("reason") or None, "status_as_written": r.get("status") or None,
           "date_resolved": r.get("date_resolved") or None,
           "date_resolved_note": ("the table's \"Date Resolved\", the date the county marked the advisory resolved; "
                                  "the page does not say it is the end of the overflow, so it is not used as one"),
           "time_note": ("the export's Date and Time, local wall-clock with no zone; Jefferson County is on Central time"
                         if c else "the export gives a date and no time: the record is dated to the day"),
           "_placement": "named_water_only",
           "operator_permits": PERMITS,
           "_first_seen_at": h.get("first_seen_at"), "_last_seen_in_source": h.get("last_seen_at")}
    ds = " ".join((r.get("downstream_of") or "").split())
    if ds and ds.upper() not in ("N/A", "NA", "NONE"):
        raw["downstream_of"] = ds
    if water and water.strip().upper() == "NONE":
        water = None
        raw["reached_water"] = False
        raw["_no_water_reason"] = "the county's advisory gives the affected waterway as NONE"
    if why:
        raw["_point_withheld"] = why
    if h.get("missing_since"):
        raw["_missing_from_source_since"] = h["missing_since"]
    return event(
        source_id=SOURCE_ID, source_record_id=rid, event_type="sso", status="unknown",
        discharger_id=DISCHARGER_ID, discharger_name=DISCHARGER, npdes_permit=None,
        waterbody_text=water, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
        coord_precision_m=None,
        started_at=st.isoformat(), ended_at=None, time_precision="minute" if c else "day",
        reported_at=None, published_at=None, source_updated_at=None, fetched_at=h.get("last_seen_at") or now_iso(),
        material="untreated sewage", volume_gal=None, volume_text=None, estimate_flag="unknown",
        authority=AUTHORITY, advice_text=None, source_url=URL, raw=raw)


def _metres(a: dict, b: dict) -> float | None:
    if None in (a.get("lat"), a.get("lon"), b.get("lat"), b.get("lon")):
        return None
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    x = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(x))


def _local_day(v) -> date | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return (t.replace(tzinfo=UTC) if t.tzinfo is None else t).astimezone(TZ).date()


def link_adem(records: list[dict], adem: list[dict]) -> Counter:
    """Mark each county record duplicate_of ADEM's report of the same overflow (module docstring); returns counts.
    Not when the two name different waters, nor when ADEM's report names no water reached (its flag, its words, or a
    placeholder) and the county names one (build/status.py's own tests: review 2026-11-17 P1-4)."""
    from build import status as S          # here, not at the top: the status build's tests of a water and of none
    by_day: dict[date, list[dict]] = {}
    for a in adem:
        if a.get("npdes_permit") not in PERMITS or a.get("duplicate_of"):
            continue
        d = _local_day(a.get("started_at"))
        if d:
            by_day.setdefault(d, []).append(a)
    pairs = []
    for r in records:
        d = _local_day(r["started_at"])
        for a in by_day.get(d, []):
            m = _metres(r, a)
            if m is not None and m <= LINK_M:
                pairs.append((m, r["event_id"], a["event_id"]))
    pairs.sort()
    by_id = {r["event_id"]: r for r in records}
    adem_by = {a["event_id"]: a for a in adem}
    used, counts = set(), Counter()
    for m, rid, aid in pairs:
        r, a = by_id[rid], adem_by[aid]
        if r.get("duplicate_of") or aid in used:
            continue
        if S.waters_differ(r, a):
            counts["not linked: the two name different waters"] += 1
            continue
        a_dry = bool(S.no_water_flag(a) or S.reached_no_water(a) or S.no_receiving_water(a))
        if a_dry and r.get("waterbody_text"):
            counts["not linked: ADEM's report names no water reached, the county names one"] += 1
            continue
        r["duplicate_of"] = aid
        r["raw"]["_duplicate_basis"] = (f"ADEM's report {aid.split(':', 1)[-1]} of permit {a.get('npdes_permit')} "
                                        f"began the same day, {round(m)} m from the county's point")
        used.add(aid)
        counts["linked"] += 1
    return counts


def build(state: dict, adem: list[dict] | None = None) -> tuple[list[dict], Counter]:
    recs = [to_record(rid, h) for rid, h in (state.get("rows") or {}).items()]
    links = link_adem(recs, adem if adem is not None else (read_json(ADEM_EVENTS, {}) or {}).get("records") or [])
    recs.sort(key=lambda r: (r["started_at"], r["event_id"]), reverse=True)
    return recs, links


# ---------------------------------------------------------------- fetching

def _session():
    """Our user agent; no cookie is kept or sent back (the host sets them), and no token."""
    from http.cookiejar import DefaultCookiePolicy
    s = requests.Session()
    s.headers.update(HEADERS)
    s.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
    return s


def months_to_read(state: dict, offered: list[int], today: date, backfill: bool, since: str) -> tuple[list[str], bool]:
    """(the months to ask, oldest first, and whether this is the history read). Every run asks the current year's
    months (and the year before's during January); the history read (the first runs of this reader, or --backfill)
    adds every month from since's year that no earlier run of it has read."""
    hourly = [today.year - 1, today.year] if today.month == 1 else [today.year]
    months = {f"{y}-{m:02d}" for y in hourly for m in range(1, 13) if (y, m) <= (today.year, today.month)}
    history = backfill or not state.get("api_history_read_at")
    if history:
        done = set() if backfill else set(state.get("api_history_months") or [])
        years = [y for y in offered if int(since[:4]) <= y <= today.year]
        months |= {f"{y}-{m:02d}" for y in years for m in range(1, 13)
                   if (y, m) <= (today.year, today.month) and f"{y}-{m:02d}" not in done}
    return sorted(months), history


def count_check(state: dict, whole: list[dict], whole_bad: list[str]) -> dict:
    """The page's own list (its first request, no filter) against the rows the months gave: its length, and the ids
    on each side (the service states no count of its own; the page counts the list it loads)."""
    held = state.get("rows") or {}
    listed = {rid for rid, _ in keyed(whole, held)}
    kept = {rid for rid, h in held.items() if not h.get("missing_since")}
    out = {"page_list": len(whole) + len(whole_bad), "rows_held": len(kept),
           "page_rows_not_read": len(whole_bad), "on_the_list_not_held": sorted(listed - kept)[:20],
           "held_not_on_the_list": sorted(kept - listed)[:20]}
    out["equal"] = len(whole) == len(kept) and listed == kept
    return out


def run(now: str, state_path: Path = STATE_PATH, out: Path | None = None, sess=None, backfill: bool = False,
        since: str = BACKFILL_FROM, today: date | None = None, sleep=time.sleep, clock=time.monotonic,
        adem: list[dict] | None = None, save: bool = True) -> int:
    """One run (module docstring); returns the exit code. sess has get(url, params=..., timeout=...)."""
    sess = sess or _session()
    today = today or datetime.now(TZ).date()
    pace = Pace(sleep, clock)
    state = read_json(state_path, {}) or {}
    try:
        offered = ask(sess, API_YEARS, None, pace)
        if not isinstance(offered, list) or not offered or not all(isinstance(y, int) for y in offered):
            raise ReadError("the years list is not a list of years")
    except (requests.RequestException, ReadError) as e:
        kind = "barrier" if isinstance(e, Barrier) else "years"
        write_events(SOURCE_ID, [], ok=False, error=f"{kind}: {error_text(e)}"[:300],
                     meta={"barrier": error_text(e)} if isinstance(e, Barrier) else None, path=out)
        print(f"{SOURCE_ID}: FAILED {error_detail(e)}", file=sys.stderr)
        return 1
    months, history = months_to_read(state, offered, today, backfill, since)
    counts, bad_all, stop, read, left = Counter(), [], None, [], []
    for i, mo in enumerate(months):
        if pace.over():
            left = months[i:]
            break
        try:
            rows, bad = api_rows(ask(sess, API, {"year": int(mo[:4]), "month": int(mo[5:])}, pace))
            wrong = [x for x in rows if not x["date"].startswith(mo)]
            if wrong:
                raise ReadError(f"the list for {mo} holds {len(wrong)} rows of other months")
        except (requests.RequestException, ReadError) as e:
            stop, left = e, months[i:]
            break
        bad_all += bad
        counts.update(take(state, [mo], rows, now))
        read.append(mo)
        if history and mo not in state.setdefault("api_history_months", []):
            state["api_history_months"].append(mo)
    check = None
    if history and stop is None and not left and not pace.over():
        try:
            check = count_check(state, *api_rows(ask(sess, API, None, pace)))
        except (requests.RequestException, ReadError) as e:
            stop = e
        else:
            if check["equal"]:
                state["api_history_read_at"] = now
    state["last_read"] = {"at": now, "months": read, "requests": pace.requests, **counts}
    if read or check:
        write_json(state_path, state)
    recs, links = build(state, adem)
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "list_url": API, "credit": AUTHORITY, "time_zone": TZ_NAME,
            "months_read": len(read), "requests": pace.requests, "seconds": round(pace.clock() - pace.began, 1),
            "history_read": history, "rows_not_read": bad_all, "adem_links": dict(links),
            "covers_operator": DISCHARGER_ID}
    if check is not None:
        meta["count_check"] = check
    if left:
        meta["months_left"] = len(left)            # read first by the next run
    problems = []
    if stop is not None:
        if isinstance(stop, Barrier):
            meta["barrier"] = str(stop)
        problems.append(f"{'barrier' if isinstance(stop, Barrier) else 'stopped'}: {error_text(stop)}"[:200])
    if bad_all:
        problems.append(f"{len(bad_all)} rows with no readable date: " + ", ".join(bad_all[:10]))
    if check is not None and not check["equal"]:
        problems.append(f"the page's list ({check['page_list']} rows) does not match the {check['rows_held']} rows "
                        f"the months gave")
    if problems:
        err = "; ".join(problems)
        if not read:
            write_events(SOURCE_ID, [], ok=False, error=err, meta=meta, path=out)
            print(f"{SOURCE_ID}: FAILED {err}", file=sys.stderr)
            return 1
        write_events(SOURCE_ID, recs, ok=False, partial=True, error=err, meta=meta, path=out)
        print(f"{SOURCE_ID}: PARTIAL {len(recs)} records; {err}", file=sys.stderr)
        return 1
    path = write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {len(recs)} records ({dict(counts)}; {len(read)} months, {pace.requests} requests, "
          f"{meta['seconds']} s{f'; {len(left)} months left for the next run' if left else ''}; "
          f"count check {check}; ADEM links {dict(links)}) -> {path}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true", help="read every month the list offers from --from's year")
    ap.add_argument("--from", dest="since", default=BACKFILL_FROM)
    ap.add_argument("--csv", help="a saved export, read in place of the live one (needs --out)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.csv and not a.out:
        ap.error("--csv needs --out")
    out = Path(a.out) if a.out else None
    state_path = out.with_suffix(".state.json") if out else STATE_PATH
    if a.csv:
        text = Path(a.csv).read_text(encoding="utf-8-sig")
        rows, bad = parse_csv(text)
        state = read_json(state_path, {}) or {}
        years = sorted({int(r["date"][:4]) for r in rows})
        for y in years:
            take(state, [y], [r for r in rows if r["date"].startswith(str(y))], now_iso())
        write_json(state_path, state)
        recs, links = build(state)
        write_events(SOURCE_ID, recs, meta={"registry_ids": [SOURCE_ID], "url": URL, "rows_not_read": bad,
                                            "adem_links": dict(links)}, path=out)
        print(f"{SOURCE_ID}: {len(recs)} records from {a.csv}; {len(bad)} rows not read; ADEM links {dict(links)}")
        return 0
    return run(now_iso(), state_path, out, backfill=a.backfill, since=a.since)


if __name__ == "__main__":
    sys.exit(main())
