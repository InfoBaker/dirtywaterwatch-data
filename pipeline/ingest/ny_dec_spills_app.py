"""DEC's public spills search app: the detail of one spill by its number, for ingest/ny_dec_spills_farm.py (a helper
of that reader, with no run of its own).

The app (https://appfactory.dec.ny.gov/DERExternalSearch/SpillsSearch; a spill's page is SpillsDetails?SpillsID=<n>)
is DEC's "Search the Spills Incidents Database". Its detail page is an empty shell whose data come from one call,
DataActionGetSpillsDetails (POST, JSON), the one the page itself makes. Over the open dataset its answer adds the time
of day of the spill and of its receipt (Spill_Time, Received_Time) and, per material, the resource affected
(Resource_Affected; DEC's glossary: "The item that best represents the natural resource most affected by the spill":
On Land, In Sewer, Groundwater, Surface Water, Air), with DEC's source and cause (Source_Name, Cause_Name). It gives
no reporter, no remarks and no point.

Requests (each counted; at most MAX_REQUESTS a run; PAUSE_S between two; only when a detail is due)
  Every refresh asks for every spill whose detail is due (queue), the newest spill date first, one at a time, until
  none is left or the app's part of the run has taken WALL_S seconds; what is left is read in the next refresh. The
  first run reads the backlog (about 710 spills of under 1 KB each, in one or two refreshes); after it a run asks for
  the new spills and those whose dataset rows changed, one or two a day.
  1. GET moduleservices/moduleinfo: the app's current version (manifest.versionToken) and the version marks of its
     scripts;
  2. GET scripts/OutSystems.js (the app's runtime script): the anonymous request token the page sends
     (AnonymousCSRFToken);
  3. GET scripts/DERExternalSearch.MainFlow.SpillsDetails.mvc.js (the detail screen's script): the call's own
     version;
     the module information is asked for as JSON, the two scripts with "Accept: */*" as a page asks for a script
     (SCRIPT_HEADERS): the app answers HTTP 406 to a script request that accepts only JSON;
  4. one POST of the detail call a spill.
  The token and the versions are read from those answers each run and held in memory only: never in the saved state,
  a file, a log line or an error text. Every request goes to the app directly, as the page sends it, with no cookie
  and no redirect followed; the shared transport's proxy routes are not used, so a refusal is never retried by another
  route.

Stops (the app's part ends for the run with a fixed word in meta.app.note; every saved detail stays; the dataset's
read is untouched): a request that fails, times out or is refused (an HTTP error status or a redirect); an answer over
MAX_BYTES; a script with no token or no call version where the reader knows them; a POST answer that is not JSON
(a bot check or a sign-in page among them: never passed or worked around); the app saying its version changed after
the versions were read again (twice in a row); the request budget spent.

An answer is taken only when it is the spill asked for (Spill_Number equal, Error false) and has every key the reader
uses (DETAIL_KEYS, MATERIAL_KEYS); any other answer is counted in meta.app.left by its reason and nothing is saved.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import UTC, datetime

import requests

from common import BROWSER_HEADERS

APP = "https://appfactory.dec.ny.gov/DERExternalSearch"
SEARCH_PAGE = APP + "/SpillsSearch"
DETAIL_PAGE = APP + "/SpillsDetails?SpillsID={n}"
MODULE_INFO = APP + "/moduleservices/moduleinfo"
RUNTIME_SCRIPT = "/DERExternalSearch/scripts/OutSystems.js"
SCREEN_SCRIPT = "/DERExternalSearch/scripts/DERExternalSearch.MainFlow.SpillsDetails.mvc.js"
HOST = "https://appfactory.dec.ny.gov"
DETAIL_CALL = APP + "/screenservices/DERExternalSearch/MainFlow/SpillsDetails/DataActionGetSpillsDetails"
CALL_PATH = "screenservices/DERExternalSearch/MainFlow/SpillsDetails/DataActionGetSpillsDetails"
WALL_S = 25 * 60            # the app's part of a run stops asking after this many seconds (a slow app never holds the
                            # refresh); the rest is read in the next refresh
MAX_DETAILS = 2000          # details a run, never more (a finite bound beside WALL_S; the backlog is about 710)
MAX_REQUESTS = 3 + MAX_DETAILS + 3      # the three version reads, the details, one second set of version reads
MAX_BYTES = 2_000_000       # an answer held to this while it is received (the runtime script: 646,728 bytes)
PAUSE_S = 1.0               # between two requests to the app
TIMEOUT = (20, 60)
TIME_WORD = "time limit of 25 minutes reached: the rest in the next refresh"
GLOSSARY = "The item that best represents the natural resource most affected by the spill"
DETAIL_KEYS = ("Spill_Number", "Spill_Date", "Spill_Time", "Date_Spill_Reported", "Received_Time", "Waterbody",
               "Close_Date", "Source_Name", "Cause_Name")
MATERIAL_KEYS = ("MatSpilled", "Resource_Affected", "AmountSpilled")
TOKEN_RE = re.compile(r'AnonymousCSRFToken\s*=\s*"([A-Za-z0-9+/=]{8,64})"')
CALL_VERSION_RE = re.compile(r'"' + re.escape(CALL_PATH) + r'",\s*"([A-Za-z0-9+/=_-]{8,64})"')
VERSION_RE = re.compile(r"[A-Za-z0-9+/=_-]{8,64}")
MARK_RE = re.compile(r"\?[A-Za-z0-9+/=_-]{4,64}")
DAY_RE = re.compile(r"\d{4}-\d\d-\d\d")
NO_DATE = "1900-01-01"      # the app's empty date
CLOCK_RE = re.compile(r"([01]\d|2[0-3]):([0-5]\d):([0-5]\d)")
SURFACE = re.compile(r"\bsurface\s+water\b", re.I)
# an answer that is a page, not the call's JSON: a bot check or a sign-in page
PAGE_WORDS = re.compile(rb"just a moment|captcha|challenge|cf-chl|turnstile|sign[\s-]?in|log[\s-]?in|<html|<!doctype",
                        re.I)
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json"}
# the two scripts are asked for as a page asks for a script: to a request that accepts only JSON the app answers
# HTTP 406 (Not Acceptable) for a script (seen Dec. 23, 2026)
SCRIPT_HEADERS = {**BROWSER_HEADERS, "Accept": "*/*"}
POST_HEADERS = {**HEADERS, "Content-Type": "application/json; charset=UTF-8"}


class AppStop(Exception):
    """The app's part ends for the run; `word` is a fixed word of this module, never an answer's text."""

    def __init__(self, word: str):
        super().__init__(word)
        self.word = word


def _take(counter) -> None:
    if not counter.take():
        raise AppStop("the app's request budget is spent")


def _body(r) -> bytes:
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise AppStop("an answer of the app was too large")
    out, n = [], 0
    for piece in r.iter_content(1 << 10):
        _in_time()
        n += len(piece)
        if n > MAX_BYTES:
            raise AppStop("an answer of the app was too large")
        out.append(piece)
    return b"".join(out)


_deadline: list[float] = []     # the run's end time for the app's part (clock()), while read_details runs


def _in_time() -> None:
    """AppStop once the app's part of the run has had WALL_S seconds: checked before each request and while each
    answer is received, so a slow answer, the version reads and a retry all count."""
    if _deadline and clock() >= _deadline[0]:
        raise AppStop(TIME_WORD)


def get_text(url: str, counter, get=None, headers=None) -> bytes:
    """One GET of the app, direct, with `headers` (HEADERS when None); AppStop with a fixed word on any failure."""
    time.sleep(PAUSE_S)
    _in_time()
    _take(counter)
    try:
        r = (get or requests.get)(url, headers=headers or HEADERS, timeout=TIMEOUT, stream=True,
                                  allow_redirects=False)
    except requests.RequestException:
        raise AppStop("the app did not answer") from None
    try:
        if str(r.headers.get("cf-mitigated", "")).lower() == "challenge":
            raise AppStop("the app answered with a bot check")
        if r.is_redirect:
            raise AppStop("the app answered with a redirect (a sign-in page or a moved app)")
        if r.status_code >= 400:
            raise AppStop(f"the app refused a request (HTTP {int(r.status_code)})")
        return _body(r)
    finally:
        r.close()


def versions(counter, get=None) -> dict:
    """{module, call, token}: read from the module info and the two scripts (module docstring); AppStop when one is
    missing where the reader knows it."""
    try:
        info = json.loads(get_text(MODULE_INFO, counter, get).decode("utf-8"))
        manifest = info["manifest"]
        module = manifest["versionToken"]
        marks = manifest["urlVersions"]
    except AppStop:
        raise
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise AppStop("the app's module information has changed") from None
    if not isinstance(module, str) or not VERSION_RE.fullmatch(module) or not isinstance(marks, dict):
        raise AppStop("the app's module information has changed")
    found = {}
    for path, rx, key in ((RUNTIME_SCRIPT, TOKEN_RE, "token"), (SCREEN_SCRIPT, CALL_VERSION_RE, "call")):
        mark = marks.get(path)
        if not isinstance(mark, str) or not MARK_RE.fullmatch(mark):
            raise AppStop("the app's module information has changed")
        text = get_text(HOST + path + mark, counter, get, SCRIPT_HEADERS).decode("utf-8", errors="replace")
        m = rx.search(text)
        if not m:
            raise AppStop("the app's script no longer carries what the reader reads"
                          if key == "token" else "the app's detail screen no longer names its call")
        found[key] = m.group(1)
    return {"module": module, **found}


def body_for(num: str, v: dict) -> dict:
    """The detail call's body as the page sends it for one spill number."""
    return {"versionInfo": {"moduleVersion": v["module"], "apiVersion": v["call"]}, "viewName": "MainFlow.SpillsDetails",
            "screenData": {"variables": {
                "SpillsID": num, "_spillsIDInDataFetchStatus": 1, "CameFromList": False,
                "_cameFromListInDataFetchStatus": 1, "County": "", "_countyInDataFetchStatus": 1, "City": "",
                "_cityInDataFetchStatus": 1, "Street": "", "_streetInDataFetchStatus": 1, "FromDate": "1900-01-01",
                "_fromDateInDataFetchStatus": 1, "ToDate": "1900-01-01", "_toDateInDataFetchStatus": 1, "SwisCode": "",
                "_swisCodeInDataFetchStatus": 1}}}


def post_detail(num: str, v: dict, counter, post=None) -> dict:
    """One POST of the detail call; the answer's JSON object, or AppStop with a fixed word."""
    time.sleep(PAUSE_S)
    _in_time()
    _take(counter)
    try:
        r = (post or requests.post)(DETAIL_CALL, data=json.dumps(body_for(num, v)),
                                    headers={**POST_HEADERS, "X-CSRFToken": v["token"]}, timeout=TIMEOUT,
                                    stream=True, allow_redirects=False)
    except requests.RequestException:
        raise AppStop("the app did not answer") from None
    try:
        if r.is_redirect:
            raise AppStop("the app answered with a redirect (a sign-in page or a moved app)")
        if str(r.headers.get("cf-mitigated", "")).lower() == "challenge":
            raise AppStop("the app answered with a bot check")
        if r.status_code >= 400:
            raise AppStop(f"the app refused a request (HTTP {int(r.status_code)})")
        body = _body(r)
    finally:
        r.close()
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise AppStop("the app answered a page, not its data (a bot check or a sign-in page)"
                      if PAGE_WORDS.search(body[:4096]) else "the app did not answer JSON") from None
    if not isinstance(d, dict):
        raise AppStop("the app did not answer JSON")
    return d


def version_changed(d: dict) -> bool:
    vi = d.get("versionInfo")
    return isinstance(vi, dict) and bool(vi.get("hasModuleVersionChanged") or vi.get("hasApiVersionChanged"))


STRUCTURAL = ("no data", "keys missing")      # an answer of another form: the app's part stops for the run


def taken(num: str, d: dict) -> tuple[dict | None, str | None]:
    """(the detail kept from an answer, None) or (None, why the answer is left). "no data" and "keys missing" are
    answers of another form (STRUCTURAL); the others are about one spill."""
    data = d.get("data")
    if not isinstance(data, dict):
        return None, "no data"
    if data.get("Error") is not False:
        return None, "the app reports an error"
    s, lst = data.get("SpillDetails"), (data.get("SpillDescriptionList") or {})
    lst = lst.get("List") if isinstance(lst, dict) else None
    if not isinstance(s, dict) or not isinstance(lst, list):
        return None, "keys missing"
    if any(not isinstance(s.get(k), str) for k in DETAIL_KEYS):
        return None, "keys missing"
    if any(not isinstance(m, dict) or any(not isinstance(m.get(k), str) for k in MATERIAL_KEYS) for m in lst):
        return None, "keys missing"
    if s["Spill_Number"].strip() != num:
        return None, "not the spill asked for"
    if not lst:
        return None, "no materials"
    return {**{k: s[k] for k in DETAIL_KEYS}, "materials": [{k: m[k] for k in MATERIAL_KEYS} for m in lst]}, None


def close_day(v: str) -> str | None:
    """The app's close date, or None: blank, or 1900-01-01, the app's empty date (an open spill: 2607031)."""
    v = (v or "").strip()
    return v if DAY_RE.fullmatch(v) and v != NO_DATE else None


def signature(lines: list[dict]) -> str:
    """A fixed digest of a spill's dataset rows, to see when they change."""
    return hashlib.sha1(json.dumps(lines, sort_keys=True).encode("utf-8")).hexdigest()


def _hours(a, b) -> float:
    try:
        ta = datetime.fromisoformat(str(a).replace("Z", "+00:00"))
        tb = datetime.fromisoformat(str(b).replace("Z", "+00:00"))
        return (tb - ta).total_seconds() / 3600
    except (ValueError, TypeError):
        return float("inf")


def queue(spills: dict[str, dict], details: dict, at: str) -> list[str]:
    """The spill numbers whose detail is due, in order, each group newest spill date first: no detail saved and never
    asked; no detail saved after an answer that was left (asked again every refresh, after the others); then those
    whose dataset rows changed since their detail was read, except a spill the app showed closed. spills: {number: its
    saved spill} of the records."""
    new, left, changed = [], [], []
    for num, sp in spills.items():
        d = details.get(num) or {}
        day = max((a.get("spill_date") or "" for a in sp.get("lines") or []), default="")
        if not d.get("detail"):
            (left if d.get("left_at") else new).append((day, num))
        elif d.get("sig") != signature(sp.get("lines") or []) and not d.get("closed"):
            changed.append((day, num))
    return [n for g in (new, left, changed) for _, n in sorted(g, reverse=True)]


def less_than(old: dict, new: dict) -> bool:
    """Whether a second answer for a spill holds less than its saved detail: no materials, or a time the saved one
    gives now blank (such an answer is left and the saved detail kept)."""
    if not new.get("materials") and old.get("materials"):
        return True
    return any((old.get(k) or "").strip() not in ("", "00:00:00") and not (new.get(k) or "").strip()
               for k in ("Spill_Time", "Received_Time", "Spill_Date", "Date_Spill_Reported"))


def clock() -> float:
    return time.monotonic()


def read_details(spills: dict[str, dict], state: dict, at: str, counter, get=None, post=None) -> dict:
    """Read the due details (queue) into state["details"]; returns {note, read, left, stop}. Never raises."""
    details = state.setdefault("details", {})
    todo = queue(spills, details, at)[:MAX_DETAILS]
    out = {"due": len(queue(spills, details, at)), "read": 0, "left": {}, "stop": None}
    if not todo:
        out["note"] = "no detail due"
        return out
    _deadline[:] = [clock() + WALL_S]
    try:
        v = versions(counter, get)
        for num in todo:
            d = post_detail(num, v, counter, post)
            if version_changed(d):
                v = versions(counter, get)
                d = post_detail(num, v, counter, post)
                if version_changed(d):
                    raise AppStop("the app said its version changed twice in a row")
            kept, why = taken(num, d)
            if why in STRUCTURAL:
                raise AppStop("the app's answer has another form")
            old = (details.get(num) or {}).get("detail")
            if kept is not None and old and less_than(old, kept):
                kept, why = None, "a second answer with less than the saved detail"
            if kept is None and old:
                # the saved detail stays; the spill is asked again at the next change of its rows
                details[num]["sig"] = signature(spills[num].get("lines") or [])
            if kept is None:
                out["left"][why] = out["left"].get(why, 0) + 1
                details.setdefault(num, {})["left_at"] = at
                continue
            details[num] = {"detail": kept, "read_at": at, "sig": signature(spills[num].get("lines") or []),
                            "closed": close_day(kept["Close_Date"]) is not None}
            out["read"] += 1
    except AppStop as stop:
        out["stop"] = stop.word
    except Exception:       # noqa: BLE001 - the app's part never fails the dataset's read
        out["stop"] = "the app's answer could not be read"
    finally:
        _deadline.clear()
    out["note"] = out["stop"] or f"read {out['read']} details"
    return out


# ---------------------------------------------------------------- what a detail gives a record

def clock_iso(day: str, clock_text: str, tz) -> tuple[str | None, str | None]:
    """(a day and a clock, HH:MM:SS, as New York's time, None) or (None, why it is not used): no clock; a clock the
    spring change skips ("does not exist") or one the fall change repeats ("occurs twice"), whose offset the app does
    not say, so the day is kept."""
    m = CLOCK_RE.fullmatch(clock_text or "")
    if not DAY_RE.fullmatch(day or "") or not m:
        return None, None
    y, mo, da = (int(x) for x in day.split("-"))
    t = datetime(y, mo, da, int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=tz)
    if t.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != t.replace(tzinfo=None):
        return None, f"{clock_text} does not exist on {day} in New York (the clock change): the day is kept"
    if t.replace(fold=1).utcoffset() != t.utcoffset():
        return None, f"{clock_text} occurs twice on {day} in New York (the clock change): the day is kept"
    return t.isoformat(), None


def resources(detail: dict, kept_materials: list[str], text_of, class_of) -> list[str]:
    """The resource affected, as written, of the app's materials that are the record's: the same material, its
    "other  -  " prefix aside; when none is the same by name, every app material only when each is itself a farm
    material by the reader's rules (class_of)."""
    want = {text_of(m).lower() for m in kept_materials}
    mats = detail.get("materials") or []
    same = [m for m in mats if text_of(m.get("MatSpilled")).lower() in want]
    if not same and mats and all(class_of(m.get("MatSpilled")) == "farm" for m in mats):
        same = mats
    out = []
    for m in same:
        r = " ".join((m.get("Resource_Affected") or "").split())
        if r:
            out.append(r)
    return list(dict.fromkeys(out))
