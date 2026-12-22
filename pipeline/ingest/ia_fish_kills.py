"""Iowa DNR's fish kill investigations whose cause is animal waste, as reported farm waste releases ->
data/build/events/ia-dnr-fish-kills-animal-waste.json.

Source
  https://programs.iowadnr.gov/fishkill/ (registry ia-dnr-fish-kills-animal-waste): "The Iowa DNR Fish Kill Database
  stores the data from fish kill investigations across the state." Public, no sign-in. One record per kill DNR's field
  and fisheries staff investigated: the day of the kill, the water where the kill began, the county, the cause with
  its origin and mode, for an animal-waste kill the source of the waste and the animal, the size of the kill and a
  point when recorded. Kills are entered weeks to months after they happen (Created Date minus the kill date, the 13
  animal-waste kills from 2019 on: 5 to 534 days), so a year's count grows for a year or more after it ends.

Reads (one request at a time, PAUSE_S apart)
  Every request counts against the run's budget, REQUEST_BUDGET (11): the list's and each page's, and every further
  request the shared transport sends for a read (a redirect hop, a proxy tier). When the budget is spent the run
  stops reading and keeps what is saved; the events left wait for the next run. meta.requests is the count.
  1. The list, GET /fishkill/api/v1/events?f=strict: every event in one JSON answer, {"total": N, "rows": [...]}
     (1,035 events, 595,192 bytes on 2026-12-21). It is read on the daily check the other readers keep: at least
     LIST_EVERY_H (20) hours between reads on an hourly run, counted from each attempt. Kept: the rows whose cause is
     "Animal Waste" (CAUSE) with a kill date from BACKFILL_FROM (2000-01-01); 244 rows have that cause (1981 to
     2025), 129 of them from 2000. Every mode is kept (Runoff, Discharge, Pumping Incident, Spill, Unknown, Dam
     Breach/Failure): each is DNR's own finding that animal waste killed fish in that water. The rows left out by date
     are counted by year in meta.list.left_out.
     The whole list is checked before anything is merged (check_list): an object with a whole-number total equal to
     its rows; each row with every field of ROW_TYPES in its type (text fields text, the cause never null), its nested
     objects whole (the magnitude with its three fields; an animal-waste row's awEvent with its three), a real day, a
     latitude and a longitude both given or both null, and no event id twice. A list that fails one check is a failed
     read and changes nothing saved. An empty list is a failed read, and so is a list short of the last good one by
     more than the larger of SHORT_SHARE (5 per cent) and SHORT_EVENTS (10 events), compared without rounding (210 to
     199 is refused, 210 to 200 taken); a list a few events shorter is taken. A latitude or longitude that is not a
     finite number within the globe is no point: the record has none and it matches nothing. Every
     failure message is fixed text: no value from an answer enters it.
     An event the list no longer shows keeps its record, marked raw._off_list_since (the read that first missed it)
     and raw._last_seen_in_source (the last read that listed it); it is never deleted.
  2. The event page, GET /fishkill/events/<id>, for each kept event never read and each whose list row changed, newest
     kill first, at most PAGE_BUDGET (10) a run. A changed row is staged (pending_row): the saved record, its fields
     and its page, stays as it was until the event's page is read and agrees with the staged row (the kill's day, the
     county and the cause); then both are taken together. A page is a failed read when it is cut short or laid out
     anew: the list of fields closed (</dl>), every field of PAGE_REQUIRED, the point as a number or "--", the
     sections Onsite Comments and Impacted Assessment Segments with their bodies, the map or DNR's note that no
     location was recorded, and the page's end (</main>, </html>) must all be there. A section present and empty is
     kept as empty (""), and so is a field whose label is there with no value; a re-read page that lacks a field's
     label the saved page holds ("Kill Length") is a failed read. The onsite comments are the whole text of their
     card, every nested block in order, and the card must close the page's main content; a tag outside COMMENT_TAGS
     in it is a failed read. The segments card keeps each segment's id and name when the page carries them. A failed page keeps the whole saved record and is tried again after 1, 2, 4, 8, then 24 hours,
     at most MAX_READ_FAILURES (5) times (meta.not_reread).
  So a run costs 0 requests most hours, 1 for the daily list, and 1 more per new or changed event (at most 10): 11 at
  most, follow-ups included. The first runs read the 129 pages, 10 a run.

Records (event id ia-dnr-fish-kills-animal-waste:<event id>; event_type farm_release; status "unknown"; no end)
  - started_at: the Date of Kill at day precision (raw.started_basis "fish kill"); the list writes the day with a noon
    ("2025-11-23T12:00:00") that is a placeholder, never a time. reported_at: none (the record gives none).
    published_at: the page's Created Date, source_updated_at its Last Update, read in the page's two forms ("8/26/2026
    2:17:21 PM", "8/26/2026 2:17 PM") as Central time by the Iowa readers' clock helper (ia_dnr_focomp.local_time) and
    its rule: a clock the spring change skips keeps the standard offset as typed, a clock the fall change repeats is
    the first one. The seconds are kept when the page gives them. A Created Date or Last Update a re-read cannot read
    keeps the saved value (raw.page.kept_fields); the text as written is in raw.created_as_written.
  - Withdrawal: a record whose applied fields no longer give the cause "Animal Waste", or date the kill before
    BACKFILL_FROM, is withdrawn: it is left out of the events file at the next write, the way a reader drops a record
    its source no longer carries, so the export drops the record and its page (meta.withdrawn names each with the
    reason). The cutoff is applied to the date the record would publish (the page's Date of Kill once read).
  - waterbody_text: the water where the kill began, as written ("Unnamed Tributary to Otter Creek and Otter Creek").
  - Point: lat and lon as the list gives them when recorded (WGS84, as the page labels them); coord_source "source".
    A point DNR marks estimated (the list's estLoc, the page's "Estimated Origin Location: True") says so in
    raw._coord_note, as the pipeline's records state a source's approximate location; none is given a distance.
  - material and farm.material_as_written: the cause as written ("Animal Waste"). No quantity (the source gives none).
  - authority Iowa DNR; source_url the event page.
The farm block (by fixed rules, never a model)
  - record_kind agency_record: DNR's own investigation record. fish_kill true.
  - water_reached "yes", water_reached_words quoting the source's own fields: "Cause: Animal Waste; Origin Waterbody:
    Mud Creek".
  - animal from the Animal Type field (animal_of): the source's values by an explicit table (ANIMAL_VALUES: "Hogs"
    swine; "Cattle (Dairy)", "Cattle (Beef)", "Cattle (Unspecified)" cattle; "Poultry" poultry; "Multiple Animals"
    mixed; "Unknown/Unspecified" not stated); a value outside the table by the kinds it names (ANIMAL_WORDS): one kind
    is that kind ("Mixed Hogs" is swine), two kinds are mixed, none is "not stated" ("Mixed feed"). animal_basis names
    the field and quotes it.
  - cause_as_written: the cause's origin, mode and animal-waste source with the page's labels ("Cause Origin:
    Anthropogenic; Mode: Pumping Incident; Animal Waste Source: Land-Applied").
  - The magnitude, the estimated fish killed, the kill length, the valuation, the investigation expenses, the onsite
    comments and the impacted assessment segments: in raw, as the source gives them.

The tie to a field office spill record (no shared id exists)
  The record is the duplicate (duplicate_of) of a spill record of ia-dnr-focomp-spills (ingest/ia_dnr_focomp_spills.py,
  its events file, read as that reader wrote it) when the spill record has
    - the same county (the spill's raw.county and the kill's County, compared without the word "County", case,
      spaces and punctuation: "O'Brien County" is "OBrien"), and
    - a start day (its Discovered date, Central time) from two days before the kill's day to the kill's day,
  and either
    - the same water: the two waterbody texts compared as the status build compares the waters of two reports
      (build/status.py specific_water_keys, read as waters_differ reads them): each names a particular water and a
      name of one is part of a name of the other. A text that names no particular water ("Drainage Ditch 2", a spill
      record with no water) gives no match, and neither does a name of more than six words ("Unnamed Tributary to
      Otter Creek and Otter Creek"): the pipeline's comparison reads short names only; or
    - a point within TIE_POINT_M (1,000 m) of the kill's point, with the spill record's Fish Kill box checked
      (farm.fish_kill true).
  Exactly one spill record must qualify, under either rule: an ambiguous tie is no tie (two or more qualify: none,
  meta.tie.ambiguous). The basis is in raw.duplicate_basis, with the distance for a point tie. The duplicate stays
  listed with its page and colours nothing (the existing duplicate rule).
  The spill file is used only when it is whole: marked ok, its records a list of records of that source, each with
  every field the tie reads in its type (id, source, start, water name, point, raw.county, farm.fish_kill), and no
  shorter than the file the saved ties were made from. Otherwise the ties of the last good read stay
  (meta.tie.from_saved) and the feed's health is false with the reason ("spill file: ...").

Run from pipeline/: python -m ingest.ia_fish_kills [--at ISO] [--budget N] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--spills PATH] [--list-file answer.json] [--page-file ID=page.html ...]
  --list-file and --page-file read saved answers instead of the network (tests, replays).
"""
from __future__ import annotations

import html
import json
import math
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from http_fallback import RequestBudgetSpent
from ingest import ia_dnr_focomp as F
from ingest.echo_pacing import Requests

SOURCE_ID = "ia-dnr-fish-kills-animal-waste"
SPILL_SOURCE = "ia-dnr-focomp-spills"
BASE = "https://programs.iowadnr.gov/fishkill"
LIST_URL = BASE + "/api/v1/events?f=strict"
PAGE_URL = BASE + "/events/{id}"
STATE_PATH = BUILD_DIR / "ia-fish-kills-state.json"
SPILLS_PATH = EVENTS_DIR / f"{SPILL_SOURCE}.json"
TZ = F.TZ
TZ_NAME = F.TZ_NAME
AUTHORITY = "Iowa Department of Natural Resources, Fish Kill Database"
CAUSE = "Animal Waste"
BACKFILL_FROM = "2000-01-01"
LIST_EVERY_H = 20           # the daily check: at least this many hours between list reads on an hourly run
PAGE_BUDGET = 10            # event pages a run, never more
REQUEST_BUDGET = 1 + PAGE_BUDGET    # every request of a run, follow-ups included
SHORT_SHARE = 0.05          # a list short of the last good one by more than this share ...
SHORT_EVENTS = 10           # ... or this many events, whichever is larger, is refused
PAUSE_S = 1.0               # between two requests to the host
WALL_S = 300                # page reads stop after this many seconds of the run
MAX_READ_FAILURES = 5
TIE_DAYS = 2                # a spill that began this many days before the kill, up to the kill's day, may tie
TIE_POINT_M = 1000          # a spill with its Fish Kill box checked this close to the kill's point may tie
retry_wait_h = F.retry_wait_h

# each list row's fields and the types they take (a row that differs is a list of another shape)
_TEXT, _INT, _NUM = (str,), (int,), (int, float)
ROW_TYPES = {"id": _INT, "date": _TEXT, "originWaterbody": _TEXT, "county": _TEXT, "wbType": _TEXT, "cause": _TEXT,
             "causeOrigin": _TEXT, "causeMode": _TEXT, "awEvent": (dict, type(None)), "magnitude": (dict,),
             "lat": _NUM + (type(None),), "lon": _NUM + (type(None),), "estLoc": (bool,), "impactedSegs": (list,),
             "fo": _INT + (type(None),)}
AW_TYPES = {"source": _TEXT, "animal": _TEXT, "approxHead": _INT + (type(None),)}
MAGNITUDE_TYPES = {"magnitudeID": _INT, "magnitudeDesc": _TEXT, "estFishKilled": _INT + (type(None),)}
SEGMENT_TYPES = {"id": _INT, "isOriginSeg": (bool,)}
ROW_KEYS = tuple(ROW_TYPES)
DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:T[\d:.]+)?$")


def _typed(v, types) -> bool:
    return isinstance(v, types) and not (isinstance(v, bool) and bool not in types)


def _fields_ok(obj, spec: dict) -> bool:
    return isinstance(obj, dict) and all(k in obj and _typed(obj[k], t) for k, t in spec.items())


def _real_day(s: str) -> bool:
    m = DAY.match(s)
    if not m:
        return False
    try:
        datetime.fromisoformat(m.group(1))
    except ValueError:
        return False
    return True


# ---------------------------------------------------------------- the list

def check_list(answer, saved_count: int | None) -> list[dict]:
    """The list's rows, or ValueError with a fixed message (nothing replaced) when the answer has another shape (module
    docstring) or is short of the last good list (saved_count) by more than SHORT_SHARE or SHORT_EVENTS."""
    if not isinstance(answer, dict) or not isinstance(answer.get("rows"), list):
        raise ValueError("the fish kill list has another shape: no rows")
    rows, total = answer["rows"], answer.get("total")
    if not _typed(total, _INT) or total != len(rows):
        raise ValueError("the fish kill list has another shape: its total is not the number of its rows")
    ids = set()
    for r in rows:
        if not isinstance(r, dict) or any(k not in r for k in ROW_KEYS):
            raise ValueError("the fish kill list has another shape: a row lacks a field")
        if not all(_typed(r[k], t) for k, t in ROW_TYPES.items()) or not _real_day(r["date"]):
            raise ValueError("the fish kill list has another shape: a row's field cannot be read")
        if not _fields_ok(r["magnitude"], MAGNITUDE_TYPES):
            raise ValueError("the fish kill list has another shape: a row's magnitude cannot be read")
        if (r["cause"] == CAUSE or r["awEvent"] is not None) and not _fields_ok(r["awEvent"], AW_TYPES):
            raise ValueError("the fish kill list has another shape: a row's animal waste fields cannot be read")
        if (r["lat"] is None) != (r["lon"] is None):
            raise ValueError("the fish kill list has another shape: a row's point is half given")
        if not all(_fields_ok(s, SEGMENT_TYPES) for s in r["impactedSegs"]):
            raise ValueError("the fish kill list has another shape: a row's segments cannot be read")
        if r["id"] in ids:
            raise ValueError("the fish kill list has another shape: it repeats an event id")
        ids.add(r["id"])
    if not rows:
        raise ValueError("the fish kill list is empty: the saved records stay")
    if saved_count and saved_count - len(rows) > max(SHORT_EVENTS, saved_count * SHORT_SHARE):
        raise ValueError("the fish kill list is a short list, shorter than the last good list by more than "
                         f"{SHORT_EVENTS} events and {SHORT_SHARE:.0%}: the saved records stay")
    return rows


def kill_day(row: dict) -> str | None:
    """The kill's day ("2025-11-23") of a list row: the date's day; its noon is a placeholder."""
    m = DAY.match(str(row.get("date") or ""))
    return m.group(1) if m else None


def kept(row: dict) -> bool:
    return row.get("cause") == CAUSE and (kill_day(row) or "") >= BACKFILL_FROM


def fold_list(state: dict, rows: list[dict], at: str) -> dict:
    """Merge a checked list into state: a new kept row is saved under its id; a saved event's changed row is staged
    (pending_row) for its page; a saved event the list no longer shows keeps its record (off_list_since). Returns
    {new, changed, left_out}."""
    events = state.setdefault("events", {})
    new = changed = 0
    left_out: dict[str, int] = {}
    seen = set()
    for r in rows:
        key = str(r["id"])
        cur = events.get(key)
        if cur is None:
            if kept(r):
                events[key] = {"row": r, "first_listed_at": at, "listed_at": at}
                seen.add(key)
                new += 1
            elif r.get("cause") == CAUSE:
                y = (kill_day(r) or "")[:4]
                left_out[y] = left_out.get(y, 0) + 1
            continue
        seen.add(key)
        cur["listed_at"] = at
        cur.pop("off_list_since", None)
        same = json.dumps(cur.get("row"), sort_keys=True) == json.dumps(r, sort_keys=True)
        if same:
            for k in ("pending_row", "changed"):
                cur.pop(k, None)
            continue
        if json.dumps(cur.get("pending_row"), sort_keys=True) != json.dumps(r, sort_keys=True):
            cur["pending_row"] = r
            cur["changed"] = True
            for k in ("failures", "failed_at", "not_reread"):
                cur.pop(k, None)
            changed += 1
    for key, cur in events.items():
        if key not in seen and not cur.get("off_list_since"):
            cur["off_list_since"] = at
    state["list"] = {**{k: v for k, v in (state.get("list") or {}).items() if k != "last_failure"},
                     "read_at": at, "count": len(rows),
                     "kept": sum(1 for r in rows if kept(r)),
                     "left_out": {"before": BACKFILL_FROM, "by_year": dict(sorted(left_out.items())),
                                  "count": sum(left_out.values())}}
    return {"new": new, "changed": changed, "left_out": sum(left_out.values())}


def pages_to_read(state: dict, at: str, budget: int) -> list[str]:
    """[event id], at most budget, newest kill first: the saved events never read and those with a staged row; a page
    that failed waits retry_wait_h, and one that failed MAX_READ_FAILURES times keeps its saved record."""
    out = []
    for key, r in (state.get("events") or {}).items():
        if r.get("not_reread"):
            continue
        if r.get("page_read_at") and not r.get("changed"):
            continue
        if r.get("failures") and F._hours_since(r.get("failed_at"), at) < retry_wait_h(int(r["failures"])):
            continue
        out.append((kill_day(r.get("pending_row") or r.get("row") or {}) or "", int(key), key))
    out.sort(reverse=True)
    return [k for _, _, k in out[:max(budget, 0)]]


def note_failure(r: dict, at: str) -> None:
    """A page read failed: the saved record, its row, page and any staged row, stays as it was."""
    r["failures"] = int(r.get("failures") or 0) + 1
    r["failed_at"] = at
    if r["failures"] >= MAX_READ_FAILURES:
        r["not_reread"] = at


def apply_page(r: dict, fields: dict, at: str) -> None:
    """Take a checked page with the staged row (or the saved row): ValueError, nothing changed, when the page's kill
    day, county or cause differ from the row's. A Created Date or Last Update the page gives in a form that cannot be
    read keeps the saved page's value (kept_fields)."""
    row = r.get("pending_row") or r.get("row") or {}
    if F._us_date(fields.get("kill_date") or "") != kill_day(row) or (fields.get("county") or "") != row.get("county") \
            or (fields.get("cause") or "") != row.get("cause"):
        raise ValueError("the event page and the list disagree on the kill's day, county or cause: the saved record "
                         "stays")
    old = r.get("page") or {}
    if any(k in old and k not in fields for k in PAGE_FIELDS.values()):
        raise ValueError("the event page lacks a field the saved page holds: the saved record stays")
    kept_fields = []
    for k in ("created", "last_update"):
        if page_clock(fields.get(k)) is None and page_clock(old.get(k)) is not None:
            fields = {**fields, k: old[k]}
            kept_fields.append(k)
    if kept_fields:
        fields = {**fields, "kept_fields": kept_fields}
    r["row"] = row
    r["page"] = fields
    r["page_read_at"] = at
    for k in ("pending_row", "changed", "failures", "failed_at", "not_reread"):
        r.pop(k, None)


# ---------------------------------------------------------------- the event page

PAGE_REQUIRED = ("Event ID", "Date of Kill", "Cause", "Mode", "County", "LongDD", "LatDD", "Created Date",
                 "Last Update")
PAGE_FIELDS = {"Event ID": "event_id", "Date of Kill": "kill_date", "Waterbody Type": "waterbody_type",
               "Cause Origin": "cause_origin", "Cause": "cause", "Mode": "mode",
               "Animal Waste Source": "animal_waste_source", "Animal Type": "animal_type", "Approx Head": "approx_head",
               "Magnitude": "magnitude", "Estimated Fish Killed": "estimated_fish_killed",
               "Kill Length": "kill_length", "Valuation": "valuation",
               "Investigation Expenses": "investigation_expenses", "County": "county",
               "ESD Field Office": "field_office", "Fisheries Office": "fisheries_office", "LongDD": "lon",
               "LatDD": "lat", "Estimated Origin Location": "estimated_origin_location",
               "Created Date": "created", "Last Update": "last_update"}
CARD_BODY = r'<div class="[^"]*\bcard-body\b[^"]*">'


def _text(s) -> str:
    """A fragment's text: tags dropped, entities read, spaces joined."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


# the markup a comments block may hold (every tag seen in the event pages read on 2026-12-21, and the plain text tags
# beside them); any other tag in the block is markup the reader does not know, and the page a failed read
COMMENT_TAGS = {"p", "br", "div", "span", "b", "i", "u", "em", "strong", "font", "table", "thead", "tbody", "tr", "td",
                "th", "a", "ul", "ol", "li", "sup", "sub"}
DIV_TAG = re.compile(r"<(/?)div\b[^>]*>", re.I)


def _div_body(page: str, start: int) -> str | None:
    """The whole content of the div whose opening tag ends at start, nested divs included, up to its own closing tag;
    None when the div never closes (a page cut short)."""
    depth = 1
    for m in DIV_TAG.finditer(page, start):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return page[start:m.start()]
    return None


def _card(page: str, heading: str, last: bool = False) -> str | None:
    """The whole body of the card headed heading (its card-body div), or None when the card or its body is missing or
    cut short. last: the card closes the page's main content (the onsite comments card does), so its body, then the
    card's own closing tag, then </main> must follow one another; a block left open inside it fails this."""
    m = re.search(re.escape(heading) + r"\s*</div>\s*" + CARD_BODY, page, re.S)
    body = _div_body(page, m.end()) if m else None
    if body is None or not last:
        return body
    rest = page[m.end() + len(body):]
    return body if re.match(r"\s*</div>\s*</div>\s*</main>", rest, re.I) else None


def _block(s) -> str:
    """A fragment's text with its paragraph, block and row breaks kept as line ends; every part in order."""
    t = re.sub(r"\s+", " ", str(s or ""))         # the source's own line wrapping is not a break
    t = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li)\s*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    lines = [re.sub(r"[ \t\r\f\v]+", " ", x).strip() for x in t.split("\n")]
    return "\n".join(x for x in lines if x).strip()


def parse_page(page: str) -> dict:
    """An event page's fields as DNR shows them (PAGE_FIELDS, values as written), with the place in words, the onsite
    comments and the impacted segments; ValueError with a fixed message when it is not an event page, or is cut short
    or laid out anew (module docstring)."""
    page = page or ""
    title = re.search(r"<title>\s*Fish Kill Event #(\d+)\b", page)
    if not title:
        raise ValueError("not a fish kill event page")
    if "</main>" not in page or "</html>" not in page:
        raise ValueError("the event page is cut short: the saved record stays")
    dl = re.search(r'<dl\b[^>]*>(.*?)</dl>', page, re.S)
    if not dl:
        raise ValueError("the event page's list of fields is cut short: the saved record stays")
    labels = {}
    for dt, dd in re.findall(r"<dt\b[^>]*>(.*?)</dt>\s*<dd\b[^>]*>(.*?)</dd>", dl.group(1), re.S):
        labels[_text(dt)] = _text(dd)
    missing = [k for k in PAGE_REQUIRED if k not in labels]
    if missing:
        raise ValueError(f"the event page lacks {', '.join(missing)}: a partial read, the saved record stays")
    out = {PAGE_FIELDS.get(k, k): v for k, v in labels.items()}
    if out.get("event_id") != title.group(1):
        raise ValueError("the event page's Event ID differs from its title")
    for k in ("lat", "lon"):
        v = out.get(k) or ""
        if re.fullmatch(r"-?\d+(?:\.\d+)?", v):
            continue
        if v != "--":
            raise ValueError("the event page's point cannot be read: the saved record stays")
        out[k] = None
    if out.get("lat") is not None and out.get("lon") is not None and \
            not valid_point(float(out["lat"]), float(out["lon"])):
        out["lat"] = out["lon"] = None              # a point outside the globe is no point
    if ("<arcgis-map" in page) == ("No locational information recorded" in page):
        raise ValueError("the event page has neither its map nor its note on the location: the saved record stays")
    com = _card(page, "Onsite Comments", last=True)
    if com is None:
        raise ValueError("the event page has no onsite comments section, or it is cut short: the saved record stays")
    if any(t.lower() not in COMMENT_TAGS for t in re.findall(r"</?([A-Za-z][A-Za-z0-9]*)", com)):
        raise ValueError("the event page's onsite comments hold markup the reader does not know: the saved record stays")
    out["onsite_comments"] = _block(com)
    # the segments card: DNR's "No segments listed", or the list the page's script fills (id adbNetSegs), with each
    # segment's id and name when the page carries them
    seg = _card(page, "Impacted Assessment Segments")
    if seg is None or not ('id="adbNetSegs"' in seg or "No segments listed" in seg):
        raise ValueError("the event page has no impacted segments section: the saved record stays")
    out["impacted_segments"] = [{"id": a, "name": _text(b)} for a, b in
                                re.findall(r'<a\b[^>]*href="[^"]*/segments/(\d+)"[^>]*>(.*?)</a>', seg, re.S)]
    out["segments_listed"] = "No segments listed" not in seg
    sub = re.search(r'<p class="event-location-subtitle[^"]*"[^>]*>(.*?)</p>', page, re.S)
    out["place_words"] = _text(sub.group(1)) if sub else None
    head = re.search(r"<h1>\s*Fish Kill Event - (.*?)</h1>", page, re.S)
    out["water_in_heading"] = _text(head.group(1)) if head else None
    out["no_location_note"] = "No locational information recorded" in page or None
    return out


def page_clock(v: str | None) -> str | None:
    """ISO in Central time of the page's "M/D/YYYY h:mm:ss AM" or "M/D/YYYY h:mm AM", by the Iowa readers' clock
    helper (ia_dnr_focomp.local_time) and its rule for the daylight changes; the seconds kept when given. None when it
    cannot be read."""
    m = re.fullmatch(r"(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AP]M)", (v or "").strip(), re.I)
    if not m:
        return None
    day, h, mi, s, ap = m.groups()
    if not 1 <= int(h) <= 12 or int(mi) > 59 or int(s or 0) > 59:
        return None
    h24 = int(h) % 12 + (12 if ap.upper() == "PM" else 0)
    iso, precision = F.local_time(day, f"{h24:02d}:{mi}")
    if precision != "minute":
        return None
    return datetime.fromisoformat(iso).replace(second=int(s or 0)).isoformat()


# ---------------------------------------------------------------- the record's rules

# the Animal Type values the database uses (2026-12-21: Hogs, Cattle (Dairy), Cattle (Beef), Cattle (Unspecified),
# Poultry, Multiple Animals, Unknown/Unspecified), each with its animal
ANIMAL_VALUES = {"Hogs": "swine", "Swine": "swine", "Cattle (Dairy)": "cattle", "Cattle (Beef)": "cattle",
                 "Cattle (Unspecified)": "cattle", "Cattle": "cattle", "Poultry": "poultry", "Turkeys": "poultry",
                 "Chickens": "poultry", "Multiple Animals": "mixed", "Unknown/Unspecified": "not stated"}
ANIMAL_WORDS = (("swine", re.compile(r"\b(?:hogs?|swine|pigs?)\b", re.I)),
                ("cattle", re.compile(r"\b(?:cattle|dairy|beef|cows?)\b", re.I)),
                ("poultry", re.compile(r"\b(?:poultry|turkeys?|chickens?)\b", re.I)))


def animal_of(animal_type: str | None) -> tuple[str, str | None]:
    """(animal, basis) from the Animal Type field, never a model: the source's values by ANIMAL_VALUES; another value
    by the kinds it names: one kind is that kind ("Mixed Hogs" is swine), two are mixed, none is "not stated"."""
    t = (animal_type or "").strip()
    if not t:
        return "not stated", None
    basis = f'the Animal Type field: "{t}"'
    if t in ANIMAL_VALUES:
        return ANIMAL_VALUES[t], basis
    found = [a for a, rx in ANIMAL_WORDS if rx.search(t)]
    if len(found) > 1:
        return "mixed", basis
    return (found[0] if found else "not stated"), basis


def norm_county(s: str | None) -> str:
    t = re.sub(r"(?i)\s+county\s*$", "", str(s or "").strip())
    return re.sub(r"[^a-z0-9]", "", t.lower())


def same_water(a: str | None, b: str | None) -> bool:
    """Whether two waterbody texts name the same water as the status build compares two reports' waters
    (specific_water_keys, read as waters_differ reads them): each names a particular water and a name of one is part
    of a name of the other."""
    from build.status import specific_water_keys
    ka, kb = specific_water_keys(a), specific_water_keys(b)
    return bool(ka and kb) and any(x in y or y in x for x in ka for y in kb)


def distance_m(lat1, lon1, lat2, lon2) -> float:
    """Great-circle distance in metres (mean Earth radius 6,371 km)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def valid_point(lat, lon) -> bool:
    """A latitude and a longitude that are finite numbers within the globe (-90 to 90, -180 to 180)."""
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon)):
        return False
    return math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180


def _point(e: dict):
    lat, lon = e.get("lat"), e.get("lon")
    return (float(lat), float(lon)) if valid_point(lat, lon) else None


def tie_for(kill: dict, spills: list[dict]) -> tuple[str | None, str | None, int]:
    """(spill event id, basis, candidates) for a kill record: the spill records with the same county and a start from
    TIE_DAYS days before the kill's day to the kill's day, and either the same water or, with the spill's Fish Kill box
    checked, a point within TIE_POINT_M (module docstring). One candidate ties; none or several tie none."""
    raw = kill.get("raw") or {}
    county, day = norm_county(raw.get("county")), str(kill.get("started_at") or "")[:10]
    if not county or not DAY.match(day):
        return None, None, 0
    lo = (datetime.fromisoformat(day) - timedelta(days=TIE_DAYS)).date().isoformat()
    water, here = kill.get("waterbody_text"), _point(kill)
    hits = {}
    for s in spills:
        sday = str(s.get("started_at") or "")[:10]
        if not DAY.match(sday) or not (lo <= sday <= day):
            continue
        if norm_county((s.get("raw") or {}).get("county")) != county:
            continue
        by_water = bool(water) and same_water(s.get("waterbody_text"), water)
        there = _point(s)
        dist = distance_m(*here, *there) if here and there else None
        by_point = (dist is not None and dist <= TIE_POINT_M and (s.get("farm") or {}).get("fish_kill") is True)
        if by_water or by_point:
            hits[s["event_id"]] = (s, sday, by_water, dist if by_point else None)
    if len(hits) != 1:
        return None, None, len(hits)
    s, sday, by_water, dist = next(iter(hits.values()))
    sraw = s.get("raw") or {}
    sid = sraw.get("spill_number") or s.get("source_record_id")
    if by_water:
        what = f'names the same county ({sraw.get("county")}) and the same water ("{s.get("waterbody_text")}")'
        if dist is not None:
            what += f", marks a fish kill, its point is {round(dist):,} m from the kill's"
    else:
        what = (f"names the same county ({sraw.get('county')}) and marks a fish kill, its point is {round(dist):,} m "
                "from the kill's")
    basis = (f"Iowa DNR's field office spill record {sid} {what}, and the spill was discovered on {sday}, within "
             f"{TIE_DAYS} days before the kill on {day}.")
    return s["event_id"], basis, 1


_OPT_TEXT, _OPT_NUM = (str, type(None)), (int, float, type(None))


def _spill_whole(r) -> bool:
    """A spill record carries every field the tie reads, each in its type: event_id and source_id, started_at and
    waterbody_text (text or null), lat and lon (numbers or null), raw.county (text or null) and farm.fish_kill (true or
    false)."""
    if not isinstance(r, dict) or not isinstance(r.get("event_id"), str) or r.get("source_id") != SPILL_SOURCE:
        return False
    if any(k not in r or not _typed(r[k], t) for k, t in (("started_at", _OPT_TEXT), ("waterbody_text", _OPT_TEXT),
                                                           ("lat", _OPT_NUM), ("lon", _OPT_NUM))):
        return False
    raw, farm = r.get("raw"), r.get("farm")
    return (isinstance(raw, dict) and "county" in raw and _typed(raw["county"], _OPT_TEXT)
            and isinstance(farm, dict) and isinstance(farm.get("fish_kill"), bool))


def load_spills_checked(path: Path, saved_count: int | None = None) -> tuple[list[dict] | None, str | None]:
    """(records, None) of the spill reader's file when it is whole: marked ok, its records a list of that source's
    records each with the fields the tie reads (_spill_whole), and no shorter than saved_count (the file the saved
    ties were made from); else (None, the reason in fixed words)."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "the spill file cannot be read"
    if not isinstance(d, dict) or not isinstance(d.get("records"), list):
        return None, "the spill file has another shape"
    if d.get("ok") is not True:
        return None, "the spill file is marked failed"
    recs = d["records"]
    if not all(_spill_whole(r) for r in recs):
        return None, "the spill file holds records without the fields the tie reads"
    if saved_count and len(recs) < saved_count:
        return None, "the spill file is shorter than the one the saved ties were made from"
    return recs, None


def load_spills(path: Path, saved_count: int | None = None) -> list[dict] | None:
    """The records of a whole spill file (load_spills_checked), else None."""
    return load_spills_checked(path, saved_count)[0]


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def withdrawal(r: dict) -> str | None:
    """Why a saved event is withdrawn (module docstring), from its applied fields; None when it is published."""
    row, p = r.get("row") or {}, r.get("page") or {}
    if row.get("cause") != CAUSE or (p and p.get("cause") != CAUSE):
        return "DNR's record no longer gives the cause Animal Waste"
    day = (F._us_date(p.get("kill_date") or "") if p else None) or kill_day(row)
    if not day or day < BACKFILL_FROM:
        return f"DNR's record now dates the kill before {BACKFILL_FROM}"
    return None


def withdrawn(state: dict) -> dict:
    return {k: w for k, r in sorted((state.get("events") or {}).items(), key=lambda kv: int(kv[0]))
            for w in [withdrawal(r)] if w}


def make_record(key: str, r: dict, at: str) -> dict:
    """The farm_release record of a saved event's applied fields (module docstring), with no tie yet."""
    row, p = r.get("row") or {}, r.get("page") or {}
    aw = row.get("awEvent") if isinstance(row.get("awEvent"), dict) else {}
    mag = row.get("magnitude") if isinstance(row.get("magnitude"), dict) else {}
    page_day = F._us_date(p.get("kill_date") or "") if p else None
    day = page_day or kill_day(row)
    started, sp = (datetime(*map(int, day.split("-")), tzinfo=TZ).isoformat(), "day") if day else (None, None)
    cause = row.get("cause") or CAUSE
    water = (row.get("originWaterbody") or "").strip() or None
    animal_type = (p.get("animal_type") if p else None) or aw.get("animal")
    animal, basis = animal_of(animal_type)
    parts = [("Cause Origin", row.get("causeOrigin")), ("Mode", row.get("causeMode")),
             ("Animal Waste Source", aw.get("source"))]
    farm = {"record_kind": "agency_record", "material_as_written": cause, "animal": animal, "water_reached": "yes",
            "fish_kill": True}
    if basis:
        farm["animal_basis"] = basis
    farm["water_reached_words"] = f"Cause: {cause}" + (f"; Origin Waterbody: {water}" if water else "")
    cause_words = "; ".join(f"{k}: {v.strip()}" for k, v in parts if isinstance(v, str) and v.strip())
    if cause_words:
        farm["cause_as_written"] = cause_words
    lat, lon = _num(row.get("lat")), _num(row.get("lon"))
    if not valid_point(lat, lon) or (lat == 0 and lon == 0):
        lat = lon = None
    estimated = row.get("estLoc") is True or (p.get("estimated_origin_location") or "").strip().lower() == "true"
    county = (row.get("county") or "").strip() or None
    raw = {"event_number": row.get("id"), "state": "IA", "county": f"{county} County" if county else None,
           "kill_date_as_written": (p.get("kill_date") if p else None) or row.get("date"),
           "waterbody_type": row.get("wbType"), "cause": cause, "cause_origin": row.get("causeOrigin"),
           "cause_mode": row.get("causeMode"), "animal_waste_source": aw.get("source"),
           "animal_type": animal_type, "approx_head": aw.get("approxHead"),
           "magnitude": mag.get("magnitudeDesc"), "magnitude_class": mag.get("magnitudeID"),
           "estimated_fish_killed": mag.get("estFishKilled"),
           "impacted_segments": [{"id": s.get("id"), "origin_segment": s.get("isOriginSeg"),
                                  "url": s.get("html_url")} for s in row.get("impactedSegs") or []
                                 if isinstance(s, dict)],
           "field_office": row.get("fo"), "started_basis": "fish kill",
           "point_basis": "the kill's origin point as DNR gives it (WGS84, as the event page labels it)" if lat else None,
           "estimated_location": estimated if lat else None,
           "time_zone": TZ_NAME,
           "date_basis": ("Date of Kill as DNR gives it, a day (the list's noon is a placeholder, not a time); Created "
                          "Date is when DNR entered the record; the record gives no end of the release"),
           "row": row, "_read_at": r.get("page_read_at") or r.get("listed_at") or at,
           "_last_seen_in_source": r.get("listed_at")}
    if lat is not None and estimated:
        raw["_coord_note"] = "Iowa DNR marks this location as estimated"
    published = updated = None
    if p:
        published, updated = page_clock(p.get("created")), page_clock(p.get("last_update"))
        raw.update({"created_as_written": p.get("created"), "last_update_as_written": p.get("last_update"),
                    "place_words": p.get("place_words"), "onsite_comments": p.get("onsite_comments"),
                    "kill_length": p.get("kill_length"), "valuation": p.get("valuation"),
                    "investigation_expenses": p.get("investigation_expenses"),
                    "fisheries_office": p.get("fisheries_office"), "page": {k: v for k, v in p.items()
                                                                            if k != "onsite_comments"}})
    raw["fields_from"] = {"list": f"the list, read {r.get('listed_at')}",
                          "page": f"the event page, read {r['page_read_at']}" if r.get("page_read_at") else None}
    if r.get("off_list_since"):
        raw["_off_list_since"] = r["off_list_since"]
    return event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=started, ended_at=None, time_precision=sp, reported_at=None, published_at=published,
                 source_updated_at=updated, fetched_at=r.get("page_read_at") or r.get("listed_at") or at,
                 material=cause, volume_gal=None, volume_text=None, estimate_flag="unknown", authority=AUTHORITY,
                 source_url=PAGE_URL.format(id=key), raw=raw, parse_error=None if started else "no kill date",
                 farm=farm)


def records(state: dict, spills: list[dict] | None, at: str) -> tuple[list[dict], dict]:
    """(records, tie counts): one record per saved event that is not withdrawn, each tied to a spill record by tie_for;
    with no usable spill file (spills None) the ties saved by the last good read stay."""
    out, counts = [], {"tied": 0, "ambiguous": 0, "from_saved": spills is None}
    ties = state.setdefault("ties", {})
    for key, r in sorted((state.get("events") or {}).items(), key=lambda kv: int(kv[0])):
        if not r.get("row") or withdrawal(r):
            continue
        rec = make_record(key, r, at)
        if spills is not None:
            dup, basis, n = tie_for(rec, spills)
            counts["ambiguous"] += n > 1
            if dup:
                ties[key] = {"duplicate_of": dup, "basis": basis, "at": at}
            else:
                ties.pop(key, None)
        t = ties.get(key)
        if t:
            rec["duplicate_of"] = t["duplicate_of"]
            rec["raw"]["duplicate_basis"] = t["basis"]
            counts["tied"] += 1
        out.append(rec)
    if spills is not None:
        state["ties_from"] = {"spill_records": len(spills), "at": at}
    return out, counts


# ---------------------------------------------------------------- the network

def get_text(url: str, counter: Requests) -> str:
    """A GET by the shared transport, counted: one request is taken before it is sent (RequestBudgetSpent when none is
    left) and the transport takes one for each further request (a proxy tier, a redirect hop)."""
    if counter.spent:
        raise RequestBudgetSpent("the run's request budget is spent")
    time.sleep(PAUSE_S)
    counter.take()
    r = http_get(url, get=requests.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120),
                 request_budget=counter)
    r.raise_for_status()
    return r.text


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _pairs(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            k, _, v = argv[i + 1].partition("=")
            out[k] = v
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_path = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    spills_path = Path(_arg(argv, "--spills") or SPILLS_PATH)
    list_file, page_files = _arg(argv, "--list-file"), _pairs(argv, "--page-file")
    offline = bool(list_file or page_files)
    state = read_json(state_path, {}) or {}
    t0 = time.monotonic()
    counter, errors = Requests(REQUEST_BUDGET), []
    lst = state.setdefault("list", {})
    list_note, folded = "not due", {"new": 0, "changed": 0, "left_out": 0}
    # 1. the list: the daily check, at least LIST_EVERY_H hours after the last attempt
    due = list_file if offline else F._hours_since(lst.get("checked_at"), at) >= LIST_EVERY_H
    if due:
        if not offline:
            lst["checked_at"] = at
        try:
            text = Path(list_file).read_text(encoding="utf-8") if offline else get_text(LIST_URL, counter)
            try:
                answer = json.loads(text)
            except ValueError as e:
                raise ValueError("the fish kill list is not JSON") from e
            rows = check_list(answer, lst.get("count"))
            folded = fold_list(state, rows, at)
            list_note = "read"
        except (requests.RequestException, ValueError, OSError) as e:
            list_note = "failed"
            errors.append(f"list: {error_text(e)}")
            state.setdefault("list", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    # 2. event pages: new and changed events, newest kill first, at most the budget
    budget = min(int(_arg(argv, "--budget") or PAGE_BUDGET), PAGE_BUDGET)
    events = state.setdefault("events", {})
    todo = [k for k in page_files if k in events] if offline else pages_to_read(state, at, budget)
    read, failed, saved = 0, 0, []
    for key in todo[:budget]:
        if not offline and time.monotonic() - t0 > WALL_S:
            errors.append(f"event {key}: not read this run (time limit), queued")
            break
        if not offline and counter.spent:
            errors.append("event pages: the run's request budget is spent, the rest queued")
            break
        r = events[key]
        try:
            page = Path(page_files[key]).read_text(encoding="utf-8") if offline else \
                get_text(PAGE_URL.format(id=key), counter)
            fields = parse_page(page)
            if fields["event_id"] != key:
                raise ValueError("the page is for another event")
            apply_page(r, fields, at)
            saved.append({"event_id": key, **fields})
            read += 1
        except RequestBudgetSpent:
            errors.append("event pages: the run's request budget is spent, the rest queued")
            break
        except (requests.RequestException, ValueError, OSError) as e:
            note_failure(r, at)
            failed += 1
            errors.append(f"event {key}: {error_text(e)}")
    if saved and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "pages": saved}, indent=1))
    spills, unusable = load_spills_checked(spills_path, (state.get("ties_from") or {}).get("spill_records"))
    if unusable:
        errors.append(f"spill file: {unusable}, the saved ties stay")
    recs, ties = records(state, spills, at)
    write_json(state_path, state)
    queued = len(pages_to_read(state, at, 10 ** 6))
    gone = withdrawn(state)
    meta = {"registry_ids": [SOURCE_ID], "url": LIST_URL, "requests": counter.made, "request_budget": REQUEST_BUDGET,
            "list": {"note": list_note, **{k: v for k, v in (state.get("list") or {}).items()}},
            "new_events": folded["new"], "changed_events": folded["changed"], "events_saved": len(events),
            "staged_changes": sorted(k for k, r in events.items() if r.get("pending_row")),
            "withdrawn": gone,
            "off_list": sorted(k for k, r in events.items() if r.get("off_list_since")),
            "pages_read": read, "pages_failed": failed, "page_budget": budget, "pages_queued": queued,
            "not_reread": sorted(k for k, r in events.items() if r.get("not_reread")),
            "tie": {"spill_source": SPILL_SOURCE, "spill_records": None if spills is None else len(spills), **ties},
            "backfill_from": BACKFILL_FROM, "errors": errors[:20],
            "cadence": (f"the list on the daily check (at least {LIST_EVERY_H} hours apart); {budget} event pages a "
                        f"run, newest kill first; {REQUEST_BUDGET} requests a run at most")}
    if not (state.get("list") or {}).get("read_at"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no list read yet", meta=meta,
                     path=out_path)
        print(f"{SOURCE_ID}: no list read yet; {counter.made} requests", file=sys.stderr)
        return 1
    if errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out_path)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: list {list_note}; {len(recs)} records, {read} pages read, {failed} failed, "
          f"{ties['tied']} tied to a spill record; {counter.made} requests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
