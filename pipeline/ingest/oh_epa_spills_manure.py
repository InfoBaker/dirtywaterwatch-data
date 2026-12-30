"""Ohio EPA's spill cases with a manure product, as reported farm waste releases ->
data/build/events/oh-epa-spills-manure.json.

Source (registry oh-epa-spills-manure; public, no sign-in, no token)
  Ohio EPA's spills service, https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_OpenData/MapServer,
  "Spills and release incidents as reported to Ohio EPA" (the layers' item metadata): every call to the Office of
  Emergency Response's spill hotline is a case, with a case number and one row per product line. Layer 0
  Spills_CurrentYear holds this year's cases; layer 1 Spills_PreviousYears "is limited to incidents that occurred in
  years prior to the current year" (from 2017-05-18). Both have the same 21 fields. The sewage rows of the same layers
  are read by ingest/oh_epa_spills.py.

  The layer's description: "This dataset include the location, time, product type and estimates of the amount of
  products released and recovered." Its item metadata (/MapServer/<layer>/metadata, read 2026-12-21) adds the
  purpose quoted above and a use limitation (the amounts "are estimates that may vary in accuracy"); it defines no
  field. Copyright text: "Office of Emergency Response, Ohio Environmental Protection Agency"; no licence.

Requests (each counted in meta.requests; at most MAX_REQUESTS a run; PAUSE_S between two)
  For a layer read: the count (returnCountOnly) of the rows WHERE selects, the rows themselves (outFields=*, outSR=4326,
  one page: the service's maxRecordCount is 3,600), then, by POST, the count and the rows of the other product lines of
  the cases those rows belong to (casenumber IN (...) and a product that is not manure; none when the layer holds no
  manure case). Layer 0 is read every run; layer 1 once in LAYER1_EVERY_H hours, counted from each attempt, and on the
  first run. So an hourly run makes 4 requests and a daily one 8. The GETs go through the shared transport.

Second address (from 2026-12-30, when Ohio EPA's server answered that Spills2_OpenData was not started)
  https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_Public/MapServer layer 1, "Spill Sites and
  Products": the same rows, all years in one layer, with 4 fields more (countynum, costrecov, assignedto and the
  shape) and object ids of its own. When a request to Spills2_OpenData fails in a run (an error in its answer, an
  HTTP error, a timeout, an answer that is not JSON, at any of its requests), nothing it answered in that run is
  folded and the run reads this layer instead: the same four requests with the same WHERE and the 21 fields of
  Spills2_OpenData asked by name (FIELDS), a read that stands for both layers. An answer the checks below refuse
  fails that layer, as before, and does not send the run here. When Spills2_OpenData answers, this layer is not
  asked. Each case it lists is folded into the layer its record is held from (case_lines), also when that layer no
  longer lists it; a case we do not hold goes to layer 0 when it was reported in the run's year, else to layer 1. So
  its event id, source_url and raw.layer stay as they are. A case whose
  rows and other product lines are the same as those we hold, object ids aside, keeps the rows we hold (and their
  object ids, Spills2_OpenData's); any other takes the rows as this layer serves them. A case we hold that it does not
  list keeps its record (raw._not_in_layer_since), counted in the reader's line and meta.held_not_listed. An answer
  with no case, or with fewer cases than half the cases we hold, or that either layer's own check refuses, is a failed
  read, and nothing of it is folded. raw._read_from names the service and layer read (never shown, as every
  underscore key). A run then makes 5 requests (one failed request and four), at most MAX_REQUESTS.

  WHERE is UPPER(reportedproduct) LIKE '%MANURE%'. The product is a coded list (right-padded to 75 characters; read
  stripped): MANURE NOS (NOT SPECIFIED), MANURE DAIRY, MANURE SWINE, MANURE CATTLE, MANURE CHICKEN, MANURE HORSE,
  MANURE TURKEY and AIR ODOR MANURE.

Failed reads (the saved cases stay; meta.errors, meta.layers.<n>.last_failure; the feed's health is false; a run
that folds no read counts as a failed read in the events file's failure count, one that folds a layer as a partial
read)
  A layer read fails, and nothing of it is folded, when a request fails or answers an error; when the rows are fewer
  than the service's own count, or the answer says the transfer limit was exceeded, or the count is above one page;
  when an answer lacks a field the reader needs (NEEDED: a re-laid-out layer), or a row lacks one of those attributes,
  has no case number or no product, or repeats another row's object id; when the other product lines are fewer than
  the service counts or name a case not asked for; or when
  the layer answers fewer than half the cases saved from it (for layer 0, half of those saved from it that were
  reported in the run's year, so the new year's empty layer is read as it is). A case a good read no longer holds
  keeps its record (raw._not_in_layer_since): at the turn of the year a case moves from layer 0 to layer 1, and the
  record keeps the rows last read until layer 1 lists it. A layer whose last read failed keeps the feed's health false,
  with its reason, until it reads well again, in every run between.

Records (one per case number; event id oh-epa-spills-manure:<casenumber>; event_type farm_release, status "unknown")
  - source_url opens the case itself: the query of the layer that holds it for its casenumber, in the service's HTML
    form (case_url), never the service's front page.
  - The case's rows: its manure lines (a product with MANURE, AIR ODOR MANURE aside) and its other product lines,
    each kept in raw.lines as served (strings stripped). `material` lists every product of the case as written, the
    manure lines first ("MANURE DAIRY; FISH KILL"); farm.material_as_written the manure lines.
  - Left out (no record; counted in meta.left_out with the reason): a case whose only manure product is AIR ODOR
    MANURE (an odour call); a case whose finding, recovproducttype ("RECOVERED PRODUCT TYPE"), is on every manure line
    one of LEFT_OUT_FINDINGS: "No Spill/No release/No Evidence" (Ohio EPA's finding that nothing was released),
    "Sewage", "Food Products / Wastes". Kept: Manure, Other, Leachate, Unknown/Undetermined, a blank finding (the
    field empty or the text "NULL") and any other finding, which stays on the record as written (raw.findings). Milk
    and grain products are never selected by WHERE; in a manure case they are listed among its other products
    (counted in meta.other_products).
  - reported_at: the case's reporteddate (REPORTED DATE), an epoch in milliseconds. The service gives no time zone for
    its dates (dateFieldsTimeReference null). The value holds Ohio's wall clock in its UTC fields, as the sewage
    reader of the same layer reads it (oh_epa_spills.wall_clock): read as UTC the calls would fall at 07:00 to 17:59,
    with almost none from 23:00 to 06:00 (327 manure rows, 2026-12-21), which is Ohio's office day. So the clock is
    read as America/New_York time (raw.time_note); a clock the spring change skips keeps the standard offset as typed,
    a clock the fall change repeats is the first one. Precision minute: seconds and milliseconds are not kept (the
    site's precisions are the minute and the day). A value at exactly midnight is a date (precision day): the service
    stores midnight where no time was entered (one manure row of 108 from 2023 to 2026). The layer's spill date fields
    (spillyear, spillmonthnum, spilldom) equal the report's date on every manure row (327 of 327 on 2026-12-21): the
    layer has one date, the report's. No started_at, no end.
  - record_kind agency_record: the case is Ohio EPA's emergency-response hotline case. The layer has no operation,
    cause or narrative field: farm.facility_as_written and farm.cause_as_written are absent.
  - animal from the coded product by PRODUCT_ANIMAL (DAIRY and CATTLE cattle, SWINE swine, CHICKEN and TURKEY
    poultry); MANURE HORSE and MANURE NOS give "not stated" (the product stays as written); two animals: mixed.
    animal_basis names the product field and quotes it.
  - Quantity: a manure line's reportedamount with its reporteduom, as written, only for an amount above zero with a
    unit (0, "UNK" and the text "NULL" are no quantity): farm.quantity_as_written ("6500 GAL", "0.001 GAL", the digits
    the service gives); volume_gal when every such line is in GAL; volume_text the amount in words for gallons, never
    rounded. The recovered amount (recovamount, recovunit)
    likewise gives farm.recovered_as_written.
  - fish_kill true when the case has a product line FISH KILL (the coded product); else absent.
  - Water: waterway (alias "WATERWAY"; the service defines it no further). The text "NULL" is no water. A named water
    is waterbody_text, without the number before " - " ("85 - Killbuck Creek" -> "Killbuck Creek"; the value as served
    stays in raw.waterway). "UNNAMED" and "99 - UNNAMED" name a water with no name (raw.waterway_note), so nothing is
    placed by name. Nothing in the service says the waterway is the water the waste reached, entered or affected, so
    farm.water_reached is "not stated" on every record: the name stands as the water the source names, and the status
    build places the record on it by its own rules (or, with no name, from its point).
  - Point: latitude and longitude as given (WGS84; locatedxy "Y" on every manure row); the service says the dataset
    holds "the location" of each incident and does not say whether it is the release's or the farm's
    (raw.point_basis).
  - A case that also has a product line the sewage reader reads (oh_epa_spills.PRODUCTS: SEWAGE HUMAN, SEWAGE SLUDGE
    / BIOSOLIDS, WASTE WATER) and whose record oh-epa-spills-opendata:<casenumber> is in that reader's events file
    (read at this run; --sewage-events) is that record's duplicate (duplicate_of; raw.duplicate_basis), listed with
    its source and colouring nothing. Without that record in the file the case stands on its own. A file that is
    missing, cannot be read or is not an events file (an object whose records are a list of objects with an event id)
    marks no case at all: the records are published as read and the feed's health is false with a fixed message.
  - County, city or township (city_twn, "81/WASHINGTON TWP" as written), district (oepadist) in raw; raw.state OH.

Run from pipeline/: python -m ingest.oh_epa_spills_manure [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--sewage-events PATH] [--file0 ANSWER --file1 ANSWER [--other0 ANSWER --other1 ANSWER]]
  The --file and --other options read saved layer answers instead of the network (tests, replays); a saved answer's
  own length stands for the service's count.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import oh_epa_spills as SEWAGE
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels

SOURCE_ID = "oh-epa-spills-manure"
SERVICE = "https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_OpenData/MapServer"
FIRST_NAME = SEWAGE.FIRST_NAME          # Spills2_OpenData
SIBLING = SEWAGE.SIBLING                # Spills2_Public
SIBLING_LAYER = str(SEWAGE.SIBLING_LAYER)
SIBLING_NAME = SEWAGE.SIBLING_NAME
SIBLING_PAGE_MAX = 2000     # the second address's maxRecordCount
LAYERS = ("0", "1")
LAYER_NAMES = {"0": "Spills_CurrentYear", "1": "Spills_PreviousYears"}
STATE_PATH = BUILD_DIR / "oh-epa-spills-manure-state.json"
AUTHORITY = "Ohio EPA, Office of Emergency Response (a spill called in to the state)"
CREDIT = "Office of Emergency Response, Ohio Environmental Protection Agency"
WHERE = "UPPER(reportedproduct) LIKE '%MANURE%'"
PAGE_MAX = 3600             # the service's maxRecordCount: a count above it is a failed read, never a partial one
MAX_REQUESTS = 12           # a run's budget: four for each layer read, and four for a read of the second address
LAYER1_EVERY_H = 20         # layer 1 once in this many hours (a daily read on an hourly run)
PAUSE_S = 1.0               # between two requests to the host
ODOUR = "AIR ODOR MANURE"
FISH_KILL = "FISH KILL"
NEEDED = ("objectid", "casenumber", "reportedproduct", "reportedamount", "reporteduom", "recovamount", "recovunit",
          "recovproducttype", "spilldom", "spillmonthnum", "spillyear", "county", "reporteddate", "locatedxy",
          "latitude", "longitude", "oepadist", "city_twn", "waterway")
# the 21 fields of Spills2_OpenData's layers, asked by name of the second address (which has countynum, costrecov,
# assignedto and the shape besides)
FIELDS = ("objectid", "casenumber", "reportedproduct", "reportedamount", "reporteduom", "recovamount", "recovunit",
          "recovproducttype", "spillmonth", "spilldom", "spillyear", "spillmonthnum", "spilldoy", "county",
          "reporteddate", "locatedxy", "latitude", "longitude", "oepadist", "city_twn", "waterway")
# the finding (recovproducttype) that leaves a case out when every manure line carries it, with the reason
LEFT_OUT_FINDINGS = LeftOutLabels({
    "no spill/no release/no evidence": "Ohio EPA's finding: no spill, no release or no evidence",
    "sewage": "Ohio EPA's finding: sewage",
    "food products / wastes": "Ohio EPA's finding: food products or wastes",
})
# the coded product's animal (the product's words after MANURE); HORSE and NOS (NOT SPECIFIED) name none of the
# animals the site lists, so "not stated"
PRODUCT_ANIMAL = {"MANURE DAIRY": "cattle", "MANURE CATTLE": "cattle", "MANURE SWINE": "swine",
                  "MANURE CHICKEN": "poultry", "MANURE TURKEY": "poultry"}
NO_UNIT = {"", "UNK", "NULL"}
TZ_NAME = SEWAGE.TZ_NAME     # America/New_York
TIME_NOTE = ("The service gives no time zone for REPORTED DATE. The value holds Ohio's clock time of the report in its "
             "UTC fields, so it is read as Eastern time; seconds are not kept, and a time of exactly midnight is read "
             "as a date with no time.")
POINT_BASIS = ("the layer's latitude and longitude as given (WGS84); Ohio EPA says the dataset holds \"the location\" "
               "of each incident and does not say whether it is the release's or the farm's")
LIMITS = ("A case called in to Ohio EPA's spill hotline with a manure product. The layer gives the report time, the "
          "products, the amounts as estimated, Ohio EPA's finding of what was released, a point and a waterway field; "
          "it names no operation and no cause, and gives no time of the release and no end.")
PREFIX = re.compile(r"^\s*\d{1,3}\s*-\s*")


def clean(v) -> str | None:
    """A served text, stripped, with runs of spaces closed; None for an empty one. "NULL" is kept: callers decide."""
    s = " ".join(str(v if v is not None else "").split())
    return s or None


def is_null(v) -> bool:
    s = clean(v)
    return s is None or s.upper() == "NULL"


def product_of(row: dict) -> str:
    return clean((row.get("attributes") or {}).get("reportedproduct")) or ""


def is_manure(product: str) -> bool:
    p = product.upper()
    return "MANURE" in p and p != ODOUR


# ---------------------------------------------------------------- the network

class LayerError(ValueError):
    """A layer read that cannot be folded (module docstring, Failed reads); `err`, the error object of an answer that
    carried one (only its code and a fixed label are kept: oh_epa_spills.why_not)."""

    def __init__(self, msg: str, err=None):
        super().__init__(msg)
        self.err = err


class NoAnswer(LayerError):
    """The address gave no usable answer: an error object, an answer that is not JSON or not an object, a redirect.
    With a transport or HTTP error, the failures that send a run to the second address; `label`, a short fixed name
    of the failure for the reader's line."""

    def __init__(self, msg: str, err=None, label: str | None = None):
        super().__init__(msg, err)
        self.label = label


def _json(r) -> dict:
    try:
        d = r.json()
    except ValueError as e:
        raise NoAnswer("the layer did not answer JSON", label="not JSON") from e
    if not isinstance(d, dict):
        raise NoAnswer("the layer's answer is not an object", label="not an object")
    if "error" in d:
        raise NoAnswer("the layer answered an error", d["error"])
    return d


def take(counter: Requests) -> None:
    if not counter.take():
        raise LayerError("the run's request budget is spent")


def get_query(layer: str, params: dict, counter: Requests, service: str = SERVICE) -> dict:
    """One GET of the layer's query by the shared transport, counted."""
    time.sleep(PAUSE_S)
    take(counter)
    r = http_get(f"{service}/{layer}/query", get=requests.get, source_id=SOURCE_ID, headers=HEADERS,
                 timeout=(20, 180), params=params, request_budget=counter)
    r.raise_for_status()
    return _json(r)


def post_query(layer: str, data: dict, counter: Requests, session=None, service: str = SERVICE) -> dict:
    """One POST of the layer's query (a long where clause), counted; a redirect is a failed read."""
    time.sleep(PAUSE_S)
    take(counter)
    r = (session or requests).post(f"{service}/{layer}/query", data=data, headers=HEADERS, timeout=(20, 180),
                                   allow_redirects=False)
    if r.is_redirect:
        raise NoAnswer("the layer answered with a redirect", label="redirect")
    r.raise_for_status()
    return _json(r)


def other_where(cases: list[str]) -> str:
    quoted = ",".join("'" + c.replace("'", "''") + "'" for c in cases)
    return f"casenumber IN ({quoted}) AND NOT ({WHERE})"


def check_answer(d: dict, what: str) -> list[dict]:
    """The features of a rows answer, refused when a needed field is missing (a re-laid-out layer), the transfer limit
    was exceeded or a row has no case number."""
    names = {f.get("name") for f in d.get("fields") or [] if isinstance(f, dict)}
    missing = [n for n in NEEDED if n not in names]
    if missing:
        raise LayerError(f"{what} lacks the fields {', '.join(missing)}: a changed layer, not read")
    if d.get("exceededTransferLimit"):
        raise LayerError(f"{what} was cut at the transfer limit")
    feats = d.get("features")
    if not isinstance(feats, list):
        raise LayerError(f"{what} has no features list")
    seen = set()
    for f in feats:
        a = f.get("attributes") if isinstance(f, dict) else None
        if not isinstance(a, dict):
            raise LayerError(f"{what} has a row without attributes")
        lacks = [n for n in NEEDED if n not in a]
        if lacks:
            raise LayerError(f"{what} has a row without {', '.join(lacks)}: a changed layer, not read")
        if not clean(a.get("casenumber")) or not clean(a.get("reportedproduct")):
            raise LayerError(f"{what} has a row without a case number or a product")
        oid = a.get("objectid")
        if not isinstance(oid, int) or isinstance(oid, bool) or oid in seen:
            raise LayerError(f"{what} repeats an object id or has none: not read")
        seen.add(oid)
    return feats


def read_layer(layer: str, counter: Requests, session=None, service: str = SERVICE) -> dict:
    """{count, rows, other} of one layer: the count, the manure rows and the cases' other product lines (module
    docstring); LayerError when any part is not whole. The second address is asked for FIELDS by name, the first for
    every field, and each by its own page size."""
    first = service == SERVICE
    fields, page_max = ("*", PAGE_MAX) if first else (",".join(FIELDS), SIBLING_PAGE_MAX)
    c = get_query(layer, {"where": WHERE, "returnCountOnly": "true", "f": "json"}, counter, service=service)
    count = c.get("count")
    if not isinstance(count, int) or count < 0:
        raise LayerError(f"layer {layer} gave no count")
    if count > page_max:
        raise LayerError(f"layer {layer} counts {count} rows, more than one page")
    d = get_query(layer, {"where": WHERE, "outFields": fields, "outSR": "4326", "orderByFields": "objectid",
                          "returnGeometry": "true", "f": "json"}, counter, service=service)
    rows = check_answer(d, f"layer {layer}'s rows")
    if len(rows) != count:
        raise LayerError(f"layer {layer} answered {len(rows)} rows where it counts {count}: a short answer")
    cases = sorted({clean(f["attributes"]["casenumber"]) for f in rows})
    other = []
    if cases:
        where = other_where(cases)
        oc = post_query(layer, {"where": where, "returnCountOnly": "true", "f": "json"}, counter, session,
                        service=service)
        n = oc.get("count")
        if not isinstance(n, int) or isinstance(n, bool) or n < 0 or n > page_max:
            raise LayerError(f"layer {layer} gave no usable count of the other product lines")
        o = post_query(layer, {"where": where, "outFields": fields, "outSR": "4326", "returnGeometry": "true",
                               "f": "json"}, counter, session, service=service)
        other = check_answer(o, f"layer {layer}'s other product lines")
        if len(other) != n:
            raise LayerError(f"layer {layer} answered {len(other)} other product lines where it counts {n}: a short "
                             "answer")
    check_other(rows, other, f"layer {layer}")
    return {"count": count, "rows": rows, "other": other}


def check_other(rows: list[dict], other: list[dict], what: str) -> None:
    """LayerError when an other product line names a case the manure rows do not hold, is a manure line, or repeats a
    manure row's object id."""
    cases = {clean(f["attributes"]["casenumber"]) for f in rows}
    ids = {f["attributes"]["objectid"] for f in rows}
    for f in other:
        a = f["attributes"]
        if clean(a["casenumber"]) not in cases or a["objectid"] in ids or "MANURE" in product_of(f).upper():
            raise LayerError(f"{what}'s other product lines hold a line of a case not asked for: not read")


def saved_answer(path: str, other_path: str | None) -> dict:
    """A layer read from saved answers (the service's JSON); the answer's own length stands for the count."""
    rows = check_answer(json.loads(Path(path).read_text(encoding="utf-8")), f"saved answer {Path(path).name}")
    other = check_answer(json.loads(Path(other_path).read_text(encoding="utf-8")),
                         f"saved answer {Path(other_path).name}") if other_path else []
    check_other(rows, other, f"saved answer {Path(path).name}")
    return {"count": len(rows), "rows": rows, "other": other}


# ---------------------------------------------------------------- the state

def report_ms(row: dict):
    v = (row.get("attributes") or {}).get("reporteddate")
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def report_year(row: dict) -> str | None:
    t = SEWAGE.wall_clock(report_ms(row))
    return t.strftime("%Y") if t else None


def _by_case(feats: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f in feats:
        out.setdefault(clean(f["attributes"]["casenumber"]), []).append(f)
    return out


def fold_layer(state: dict, layer: str, read: dict, at: str, read_from: str | None = None) -> None:
    """Merge a whole layer read into state (module docstring); LayerError, before anything is folded, when the layer
    answers fewer than half the cases saved from it (layer 0: those reported in the run's year)."""
    cases = state.setdefault("cases", {})
    rows, other = _by_case(read["rows"]), _by_case(read["other"])
    saved = {k: c for k, c in cases.items() if layer in (c.get("by_layer") or {}) and layer not in (c.get("gone") or {})}
    if layer == "0":
        saved = {k: c for k, c in saved.items()
                 if any(report_year(r) == at[:4] for r in c["by_layer"]["0"].get("rows") or [])}
    if saved and len(rows) * 2 < len(saved):
        raise LayerError(f"layer {layer} holds {len(rows)} manure cases where {len(saved)} are saved from it: a short "
                         "answer, the saved cases stay")
    for k, lines in rows.items():
        c = cases.setdefault(k, {"first_seen_at": at})
        c.setdefault("by_layer", {})[layer] = {"rows": lines, "other": other.get(k, []), "read_at": at}
        if read_from:
            c["by_layer"][layer]["read_from"] = read_from
        c["last_seen_at"] = at
        (c.get("gone") or {}).pop(layer, None)
        if not c.get("gone"):
            c.pop("gone", None)
    for k, c in cases.items():
        if k not in rows and layer in (c.get("by_layer") or {}) and layer not in (c.get("gone") or {}):
            c.setdefault("gone", {})[layer] = at
    info = state.setdefault("layers", {}).setdefault(layer, {})
    info.pop("last_failure", None)
    info.update(read_at=at, count=read["count"], rows=len(read["rows"]), cases=len(rows),
                other_lines=len(read["other"]))


def _content(f: dict) -> str:
    """A row as served, its object id aside (the two addresses number their rows each in their own way)."""
    a = {k: v for k, v in (f.get("attributes") or {}).items() if k != "objectid"}
    return json.dumps([a, f.get("geometry")], sort_keys=True, default=str)


def same_lines(a: list[dict], b: list[dict]) -> bool:
    return sorted(map(_content, a)) == sorted(map(_content, b))


def fold_sibling(state: dict, read: dict, at: str) -> int:
    """Fold a read of the second address, which stands for both layers (module docstring, Second address); the
    number of cases we hold that it does not list. LayerError, before anything is folded, when it lists no case or
    fewer than half the cases we hold, or when a layer's own check refuses its part."""
    cases = state.get("cases") or {}
    rows, other = _by_case(read["rows"]), _by_case(read["other"])
    if not rows or len(rows) * 2 < len(cases):
        raise LayerError(f"{SIBLING_NAME} holds {len(rows)} manure cases where {len(cases)} are saved: a short answer, "
                         "the saved cases stay")
    parts = {L: {"rows": [], "other": []} for L in LAYERS}
    for k, lines in rows.items():
        c = cases.get(k) or {}
        by = c.get("by_layer") or {}
        layer = case_lines(c)[0]        # a held case stays in the layer its record is held from, gone or not
        if layer is None:
            layer = "0" if any(report_year(r) == at[:4] for r in lines) else "1"
        mine, more = lines, other.get(k, [])
        old = by.get(layer)
        if old and same_lines(old.get("rows") or [], mine) and same_lines(old.get("other") or [], more):
            mine, more = old.get("rows") or [], old.get("other") or []
        parts[layer]["rows"] += mine
        parts[layer]["other"] += more
    work = json.loads(json.dumps(state))
    for L in LAYERS:
        fold_layer(work, L, {"count": len(parts[L]["rows"]), **parts[L]}, at, read_from=SIBLING_NAME)
    state.clear()
    state.update(work)
    return sum(1 for k in cases if k not in rows)


def case_lines(c: dict) -> tuple[str | None, dict, str | None]:
    """(layer, its read, not-in-layer-since) of a saved case: layer 0's read when the layer still holds it, else layer
    1's, else the read of the layer it left last (with the time it left)."""
    by, gone = c.get("by_layer") or {}, c.get("gone") or {}
    for layer in LAYERS:
        if layer in by and layer not in gone:
            return layer, by[layer], None
    if not by:
        return None, {}, None
    layer = max(by, key=lambda x: gone.get(x) or "")
    return layer, by[layer], gone.get(layer)


# ---------------------------------------------------------------- the record's rules

def finding_of(row: dict) -> str | None:
    """recovproducttype as written; None when blank or the text "NULL"."""
    v = (row.get("attributes") or {}).get("recovproducttype")
    return None if is_null(v) else clean(v)


def left_out_reason(manure: list[dict], odour: list[dict]) -> str | None:
    """Why a case is left out, or None: no manure line but an odour call; or every manure line's finding one of
    LEFT_OUT_FINDINGS."""
    if not manure:
        return "an odour call (AIR ODOR MANURE)" if odour else "no manure product"
    found = [finding_of(r) for r in manure]
    keys = [f.lower() if f else None for f in found]
    if all(k in LEFT_OUT_FINDINGS for k in keys):
        return LEFT_OUT_FINDINGS[keys[0]] if len(set(keys)) == 1 else "; ".join(
            dict.fromkeys(LEFT_OUT_FINDINGS[k] for k in keys))
    return None


def animal_from(products: list[str]) -> tuple[str, str]:
    """(animal, basis) from the coded manure products by PRODUCT_ANIMAL, never a model."""
    named = list(dict.fromkeys(PRODUCT_ANIMAL[p.upper()] for p in products if p.upper() in PRODUCT_ANIMAL))
    animal = "not stated" if not named else named[0] if len(named) == 1 else "mixed"
    words = ", ".join(f'"{p}"' for p in dict.fromkeys(products))
    return animal, f"the reported product (REPORTED PRODUCT): {words}"


def number(v) -> str:
    """An amount as the service gives it, every digit kept, without a trailing ".0" (6500.0 -> "6500", 0.001 ->
    "0.001")."""
    d = Decimal(repr(float(v)))
    return format(d.to_integral_value(), "f") if d == d.to_integral_value() else format(d.normalize(), "f")


def amounts(lines: list[dict], amount_key: str, unit_key: str) -> list[tuple[float, str]]:
    """[(amount, unit)] of the lines with an amount above zero and a unit (0, "UNK" and "NULL" are none)."""
    out = []
    for r in lines:
        a = r.get("attributes") or {}
        amt, unit = a.get(amount_key), (clean(a.get(unit_key)) or "")
        if isinstance(amt, (int, float)) and not isinstance(amt, bool) and amt > 0 and unit.upper() not in NO_UNIT:
            out.append((float(amt), unit))
    return out


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the manure lines (module docstring)."""
    got = amounts(lines, "reportedamount", "reporteduom")
    if not got:
        return {}
    out = {"quantity_as_written": "; ".join(f"{number(q)} {u}" for q, u in got)}
    if all(u.upper() == "GAL" for _, u in got):
        total = sum(Decimal(number(q)) for q, _ in got)
        whole = total == total.to_integral_value()
        out["volume_gal"] = int(total) if whole else float(total)
        n = f"{int(total):,}" if whole else f"{total.normalize():,f}"
        out["volume_text"] = f"{n} {'gallon' if total == 1 else 'gallons'}"
    return out


def water_of(lines: list[dict]) -> dict:
    """{waterbody_text, as_written, note} from the case's waterway fields (module docstring)."""
    written = list(dict.fromkeys(clean(r["attributes"].get("waterway")) for r in lines
                                 if not is_null(r["attributes"].get("waterway"))))
    names, unnamed = [], []
    for w in written:
        name = PREFIX.sub("", w).strip()
        if not name or name.upper() == "UNNAMED":
            unnamed.append(w)
        else:
            names.append(name)
    note = None
    if not written:
        note = "the layer's waterway field is empty (NULL)"
    elif unnamed and not names:
        note = f"the layer's waterway field reads {', '.join(repr(u) for u in unnamed)}: a water with no name"
    return {"waterbody_text": "; ".join(dict.fromkeys(names)) or None, "as_written": "; ".join(written) or None,
            "note": note}


def report_time(ms) -> tuple[str | None, str | None]:
    """(ISO in Ohio's time, precision) of reporteddate by the sewage reader's wall_clock (Ohio's clock in the UTC
    fields; a datetime of the zone keeps fold 0: a clock the spring change skips keeps the standard offset as typed,
    one the fall change repeats is the first); seconds and milliseconds dropped (precision minute); a value at exactly
    midnight is a date (precision day)."""
    t = SEWAGE.wall_clock(ms)
    if t is None:
        return None, None
    midnight = (t.hour, t.minute, t.second, t.microsecond) == (0, 0, 0, 0)
    return t.replace(second=0, microsecond=0).isoformat(timespec="seconds"), "day" if midnight else "minute"


def line_of(row: dict) -> dict:
    """A product line as served, strings stripped (the right padding), the point and the geometry kept."""
    a = row.get("attributes") or {}
    out = {k: (clean(v) if isinstance(v, str) else v) for k, v in a.items()}
    if isinstance(row.get("geometry"), dict):
        out["_geometry"] = row["geometry"]
    return out


def _coord(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0 else None


def case_url(case: str, layer: str) -> str:
    """The layer's own query for one case (its casenumber, a text field) in the service's HTML form: an address that
    opens that case's rows, never the service's front page."""
    from urllib.parse import quote
    if layer not in LAYERS:
        return SERVICE
    where = quote("casenumber='" + case + "'", safe="")
    return f"{SERVICE}/{layer}/query?where={where}&outFields=*&f=html"


def record(case: str, c: dict, at: str, sewage_ids: set | frozenset = frozenset()) -> tuple[dict | None, str | None]:
    """(the farm_release record of a saved case, None) or (None, why it is left out)."""
    layer, read, gone_at = case_lines(c)
    rows, other = read.get("rows") or [], read.get("other") or []
    manure = [r for r in rows if is_manure(product_of(r))]
    odour = [r for r in rows if product_of(r).upper() == ODOUR]
    why = left_out_reason(manure, odour)
    if why:
        return None, why
    others = odour + [r for r in rows if r not in manure and r not in odour] + other
    m_products = list(dict.fromkeys(product_of(r) for r in manure))
    o_products = list(dict.fromkeys(product_of(r) for r in others if product_of(r)))
    animal, basis = animal_from([product_of(r) for r in manure])
    q = quantity(manure)
    rec_amt = amounts(manure, "recovamount", "recovunit")
    w = water_of(manure + others)
    farm = {"record_kind": "agency_record", "material_as_written": "; ".join(m_products), "animal": animal,
            "animal_basis": basis, "water_reached": "not stated"}
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if rec_amt:
        farm["recovered_as_written"] = "; ".join(f"{number(x)} {u}" for x, u in rec_amt)
    if any(p.upper() == FISH_KILL for p in o_products):
        farm["fish_kill"] = True
    times = sorted({ms for ms in (report_ms(r) for r in manure) if ms})
    reported, prec = report_time(times[0] if times else None)
    first = manure[0]["attributes"]
    lat, lon = _coord(first.get("latitude")), _coord(first.get("longitude"))
    if lat is None or lon is None:
        lat = lon = None
    findings = [finding_of(r) for r in manure]
    sewer = sorted({p for p in o_products if p.upper() in SEWAGE.PRODUCTS})
    raw = {"case": case, "layer": LAYER_NAMES.get(layer, layer), "state": "OH",
           "county": clean(first.get("county")), "city_twn": clean(first.get("city_twn")),
           "district": clean(first.get("oepadist")),
           "lines": [line_of(r) for r in manure], "other_lines": [line_of(r) for r in others],
           "findings": findings, "findings_note": ("recovproducttype (RECOVERED PRODUCT TYPE): Ohio EPA's record of "
                                                   "what was released, as written; blank where the field is empty"),
           "waterway": w["as_written"], "reporteddate_ms": times[0] if times else None,
           "time_note": TIME_NOTE, "time_zone": TZ_NAME,
           "date_basis": ("REPORTED DATE, the time the hotline took the report; the layer's spill date fields are the "
                          "same date, and the layer gives no time of the release and no end"),
           "point_basis": POINT_BASIS if lat is not None else "the layer gives no point for this case",
           "limits": LIMITS, "first_seen_at": c.get("first_seen_at"), "_last_seen_in_source": c.get("last_seen_at"),
           "_read_at": read.get("read_at") or at, "_read_from": read.get("read_from") or f"{FIRST_NAME} layer {layer}"}
    if w["note"]:
        raw["waterway_note"] = w["note"]
    elif w["waterbody_text"]:
        raw["waterway_note"] = ("the layer's waterway field (WATERWAY) names this water; the service does not say "
                                "whether the waste reached it")
    if len(times) > 1:
        raw["reporteddate_note"] = "the case's manure lines give more than one report time: the earliest is used"
    if farm.get("fish_kill"):
        raw["fish_kill_basis"] = "a product line of the case is FISH KILL"
    if gone_at:
        raw["_not_in_layer_since"] = gone_at
    dup = None
    if sewer and f"{SEWAGE.SOURCE_ID}:{case}" in sewage_ids:
        dup = f"{SEWAGE.SOURCE_ID}:{case}"
        raw["duplicate_basis"] = (f"the case also has the product {', '.join(sewer)}, which the sewage reader of the "
                                  "same layer publishes under the same case number")
    return event(source_id=SOURCE_ID, source_record_id=case, event_type="farm_release", status="unknown",
                 waterbody_text=w["waterbody_text"], lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=None, ended_at=None, time_precision=prec, reported_at=reported, published_at=None,
                 source_updated_at=None, fetched_at=read.get("read_at") or at,
                 material="; ".join(m_products + o_products), volume_gal=q.get("volume_gal"),
                 volume_text=q.get("volume_text"), estimate_flag="estimated" if q.get("quantity_as_written") else
                 "unknown", authority=AUTHORITY, advice_text=None, source_url=case_url(case, layer), raw=raw, parse_error=None,
                 farm=farm, duplicate_of=dup), None


SEWAGE_UNUSABLE = ("sewage events file: could not be used, so no case is marked as the duplicate of a sewage "
                   "record")


def sewage_ids(path: Path) -> set | None:
    """The event ids of the sewage reader's events file, or None when the file is missing, cannot be read or is not
    an object whose records are a list of objects that each carry an event id (the records are then published with
    no duplicate mark, and the health says the file could not be used)."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    recs = doc.get("records") if isinstance(doc, dict) else None
    if not isinstance(recs, list) or not all(isinstance(r, dict) and isinstance(r.get("event_id"), str)
                                             and r["event_id"] for r in recs):
        return None
    return {r["event_id"] for r in recs}


def records(state: dict, at: str, sewer: set | frozenset = frozenset()) -> tuple[list[dict], dict]:
    """(records, left-out counts) of every saved case, newest report first; sewer: the sewage reader's event ids."""
    out, left = [], {}
    for case, c in sorted((state.get("cases") or {}).items()):
        r, why = record(case, c, at, sewer)
        if r is None:
            left[why] = left.get(why, 0) + 1
        else:
            out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items()))


def other_products(state: dict) -> dict:
    """{product: lines} of the other product lines of the saved cases (milk, grain, fuel and the rest)."""
    n: dict = {}
    for c in (state.get("cases") or {}).values():
        _, read, _ = case_lines(c)
        for r in (read.get("rows") or []) + (read.get("other") or []):
            p = product_of(r)
            if not is_manure(p):
                n[p] = n.get(p, 0) + 1
    return dict(sorted(n.items()))


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    sewage_path = Path(_arg(argv, "--sewage-events") or EVENTS_DIR / f"{SEWAGE.SOURCE_ID}.json")
    files = {L: _arg(argv, f"--file{L}") for L in LAYERS}
    others = {L: _arg(argv, f"--other{L}") for L in LAYERS}
    offline = any(files.values())
    state = read_json(state_path, {}) or {}
    counter, errors, saved, notes = Requests(MAX_REQUESTS), [], {}, {}
    reads, due, first, fallback, refused = {}, [], None, None, {}
    for layer in LAYERS:
        info = state.setdefault("layers", {}).setdefault(layer, {})
        if offline:
            if not files[layer]:
                notes[layer] = "not read (no saved answer)"
                continue
        elif layer == "1" and info.get("read_at") and _hours_since(info.get("checked_at"), at) < LAYER1_EVERY_H:
            notes[layer] = "not due"
            continue
        info["checked_at"] = at             # the attempt: a layer that fails is tried again after the interval
        due.append(layer)
        if not offline:
            if first is None:               # after a failed request the first address is not asked again this run
                try:
                    reads[layer] = read_layer(layer, counter, session)
                except (requests.RequestException, NoAnswer) as e:
                    first = (layer, e)
                except (ValueError, OSError) as e:      # an answer the checks refuse: that layer fails, as before
                    refused[layer] = e
            continue
        try:
            read = saved_answer(files[layer], others[layer])
            fold_layer(state, layer, read, at)
            saved[layer] = read
            notes[layer] = f"read: {read['count']} manure rows"
        except (requests.RequestException, ValueError, OSError) as e:
            notes[layer] = "failed"
            errors.append(f"layer {layer}: {error_text(e)}")
            info["last_failure"] = {"at": at, "reason": error_text(e)}
    if not offline and first is None:
        for layer in due:
            try:
                if layer in refused:
                    raise refused[layer]
                read = reads[layer]
                fold_layer(state, layer, read, at)
                saved[layer] = read
                notes[layer] = f"read: {read['count']} manure rows"
            except (ValueError, OSError) as e:
                notes[layer] = "failed"
                errors.append(f"layer {layer}: {error_text(e)}")
                state["layers"][layer]["last_failure"] = {"at": at, "reason": error_text(e)}
    elif not offline:
        fallback = {"why": SEWAGE.why_not(first[1])}
        try:
            sib = read_layer(SIBLING_LAYER, counter, session, service=SIBLING)
            fallback["held_not_listed"] = fold_sibling(state, sib, at)
            saved[SIBLING_NAME] = sib
            for layer in LAYERS:
                notes[layer] = f"read from {SIBLING_NAME}: {sib['count']} manure rows"
        except (requests.RequestException, ValueError, OSError) as e:
            fallback["failed"] = SEWAGE.why_not(e)
            for layer in due:
                why = error_text(refused.get(layer) or first[1])
                notes[layer] = "failed"
                errors.append(f"layer {layer}: {why}")
                state["layers"][layer]["last_failure"] = {"at": at, "reason": why}
            errors.append(f"{SIBLING_NAME}: {error_text(e)}")
    if saved and not offline:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "layers": saved}))
    write_json(state_path, state)
    sewer = sewage_ids(sewage_path)
    if sewer is None:
        errors.append(SEWAGE_UNUSABLE)
    recs, left = records(state, at, sewer or set())
    # a layer whose last read failed keeps the health false until it reads well, whatever the schedule
    for layer in LAYERS:
        fail = (state.get("layers") or {}).get(layer, {}).get("last_failure")
        if fail and not any(e.startswith(f"layer {layer}:") for e in errors):
            errors.append(f"layer {layer}: last read failed at {fail.get('at')}: {fail.get('reason')}")
    meta = {"registry_ids": [SOURCE_ID], "service": SERVICE, "where": WHERE, "credit": CREDIT, "limits": LIMITS,
            "requests": counter.made, "request_budget": MAX_REQUESTS,
            "layers": {L: {"note": notes.get(L), **(state.get("layers") or {}).get(L, {})} for L in LAYERS},
            "cases_saved": len(state.get("cases") or {}), "records": len(recs), "left_out": left,
            "other_products": other_products(state),
            "duplicates_of_sewage_records": sum(1 for r in recs if r.get("duplicate_of")),
            "not_in_layer": sorted(r["source_record_id"] for r in recs if r["raw"].get("_not_in_layer_since")),
            "time_reading": "Ohio's wall clock (America/New_York)",
            "read_from": (SIBLING_NAME if fallback and "failed" not in fallback else
                          None if fallback or offline else FIRST_NAME),
            "errors": errors[:10],
            "cadence": f"layer 0 each run (4 requests), layer 1 once in {LAYER1_EVERY_H} hours (4 requests)"}
    if fallback:
        meta["first_address"] = f"{FIRST_NAME} did not answer: {fallback['why']}"
        if "held_not_listed" in fallback:
            meta["held_not_listed"] = fallback["held_not_listed"]
    if not state.get("cases"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no layer read yet", meta=meta, path=out)
    elif errors:
        # a run that folded no read writes the saved records again as a failed read (the failure count advances)
        write_events(SOURCE_ID, recs, ok=False, partial=True, read_failed=not saved, error="; ".join(errors[:5]),
                     meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    if fallback and "failed" not in fallback:
        print(f"{SOURCE_ID}: {len(recs)} records, {sum(left.values())} cases left out ({SIBLING_NAME}; {FIRST_NAME} "
              f"did not answer: {fallback['why']}); {fallback['held_not_listed']} held cases not listed; "
              f"{counter.made} requests")
    else:
        also = f", {SIBLING_NAME} failed: {fallback['failed']}" if fallback else ""
        print(f"{SOURCE_ID}: layer 0 {notes.get('0')}, layer 1 {notes.get('1')}{also}; {len(recs)} records, "
              f"{sum(left.values())} cases left out; {counter.made} requests")
    return 0 if state.get("cases") else 1


if __name__ == "__main__":
    sys.exit(main())
