"""Ohio EPA spills layer (Office of Emergency Response), sewage rows -> data/build/events/oh-epa-spills-opendata.json.

Source (registry oh-epa-spills-opendata; research/oh/report.md section 2.2)
  https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_OpenData/MapServer, no token, "updated daily":
  layer 0 Spills_CurrentYear and layer 1 Spills_PreviousYears (from 2017). Every incident called in to Ohio EPA's
  emergency response line, with a case number, the reported product, amount and unit, the spill's day (spilldom,
  spillmonthnum, spillyear), the county, the report time (reporteddate), a point (latitude, longitude), the Ohio EPA
  district, the city or township ("28/CHESTER TWP": Ohio's county number, then the place) and the waterway ("25 -
  Alum Creek": the county number, then the water; "NULL" when none). No operator, no start time, no end.
  Credit: "Office of Emergency Response, Ohio Environmental Protection Agency"; no licence is stated.

  Rows kept (where clause, rules only): reportedproduct "SEWAGE HUMAN", "SEWAGE SLUDGE / BIOSOLIDS" and "WASTE
  WATER" (on 2026-11-08: 71, 31 and 20 in 2026; 620, 166 and 238 in 2017 to 2025). WASTE WATER is kept because the
  layer says nothing about whose or what kind of wastewater it is (98 of its 258 rows name a stream, amounts reach
  765,000 gallons): it may be a sewer release, so it is shown with the product stated (raw.product_note), never
  read as an industrial discharge. Not kept: "AIR ODOR SEWAGE" (3 and 23: an odour, not a discharge), manure, fats
  and grease, lime and other non-sewage sludges. The product code is the whole rule (the layer carries no free text).
  Fields read: objectid, casenumber, reportedproduct, reportedamount, reporteduom, recovamount, recovunit, spilldom,
  spillmonthnum, spillyear, county, reporteddate, latitude, longitude, oepadist, city_twn, waterway. Not read:
  spillmonth and spilldoy (copies of the day), locatedxy (a flag), recovproducttype. No field names a person.

Records (a supplementary source)
  - One sso record per case: source_record_id the case number; status unknown; started_at the spill's day
    (time_precision day, read in America/New_York, raw.time_zone); ended_at null (the layer gives no end: never
    invented); reported_at the time of the call (reporteddate: Ohio's wall clock stored as if UTC, read in
    America/New_York, raw.time_note); published_at and
    source_updated_at null (not given); raw._last_seen_in_source the poll.
  - material from the product ("human sewage", "sewage sludge / biosolids", or waste water with its uncertainty); volume_gal when the unit is gallons and
    the amount is above zero, else volume_text keeps what was given ("not given" for 0 with no unit).
  - Place: the layer's point (coord_source source, raw.county the county). waterbody_text the waterway with its
    county number cut ("Alum Creek"); "NULL", "UNNAMED" and "99 - UNNAMED" are no water (raw.waterway_note). A
    report whose point lies outside the county it gives (15 of 1,121 on 2026-11-08, 3 of them outside Ohio) keeps
    the point in raw.point_not_used only and is placed by its county and named water (Ohio go-live audit P3-4). A
    report with a named water is placed on it, county-aware (pipeline/build/status.py COUNTY_STATES, the county of
    the report's point); one without is placed from its point by the status build's rules. Never geocoded from the
    place text.
  - raw.limits on every record: what the layer does and does not say (the call-in reports only, no operator, no
    start or end, the waterway mostly empty). advice_text null: the layer gives no advice.
  Privacy: only the fields above are requested; the raw save holds only them; common.event runs strip_personal.

Second address (from 2026-12-30, when Ohio EPA's server answered that Spills2_OpenData was not started)
  https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_Public/MapServer layer 1, "Spill Sites and
  Products": the same rows and fields, all years in one layer, with object ids of its own. When Spills2_OpenData does
  not answer (an error in its answer, an HTTP error, a timeout, an answer that is not JSON, on any page of either
  layer), we read this layer with the same filter and fields, and nothing of the first address's answer is used. When
  Spills2_OpenData answers, this layer is not asked. The records stay the same: the same source, case numbers and
  fields; source_url stays the first address. Where a case has more than one row, a case we hold keeps the row its
  record was made from: the first row with the held record's product, amount and unit (among several, the one with its
  recovered amount too); any other case, or one with no such row, takes its first row in the layer's own order.
  raw._read_from names the service and layer read (never shown, as every underscore key). A case we hold that this
  layer does not list keeps its record as it was, counted in the reader's line and in meta.held_not_listed. An answer
  with no case, or with fewer cases than half the records we hold, is a failed read, as is a page of either address
  without a features list or an empty page that says more rows remain. One second passes before each request
  (PAUSE_S).

Failures: a failed read of both addresses writes ok=False and keeps the previous records (exit 1).
Run from pipeline/: python -m ingest.oh_epa_spills [--out events.json] [--file layer0.json --file layer1.json --out
  events.json]
Cadence: daily (with the refresh; the layer is updated daily).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import http_get
from common import DATA_DIR, EVENTS_DIR, HEADERS, event, now_iso, read_json, save_raw, write_events
from common import answer_error, error_category, error_text

SOURCE_ID = "oh-epa-spills-opendata"
SERVICE = "https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_OpenData/MapServer"
LAYERS = (0, 1)
FIRST_NAME = "Spills2_OpenData"
SIBLING = "https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_Public/MapServer"
SIBLING_LAYER = 1
SIBLING_NAME = "Spills2_Public layer 1"
SAFE_FIELDS = ["objectid", "casenumber", "reportedproduct", "reportedamount", "reporteduom", "recovamount", "recovunit",
               "spilldom", "spillmonthnum", "spillyear", "county", "reporteddate", "latitude", "longitude", "oepadist",
               "city_twn", "waterway"]
WHERE = ("reportedproduct LIKE 'SEWAGE HUMAN%' OR reportedproduct LIKE 'SEWAGE SLUDGE%' OR "
         "reportedproduct LIKE 'WASTE WATER%'")
PRODUCTS = {"SEWAGE HUMAN": "human sewage", "SEWAGE SLUDGE / BIOSOLIDS": "sewage sludge / biosolids",
            "WASTE WATER": ("waste water (Ohio EPA's product code; it may be treated or untreated sewage or industrial "
                            "wastewater)")}
PRODUCT_NOTES = {
    "WASTE WATER": ("Ohio EPA's product code says waste water, not sewage: the layer does not say whose or what kind; "
                    "kept as a possible sewage release, with the product stated"),
    "SEWAGE SLUDGE / BIOSOLIDS": ("sewage sludge or biosolids: a spill from a truck, a tank or land application is "
                                  "not a sewer overflow, though it is counted with the sewage reports"),
}
TIME_NOTE = ("reporteddate read as Ohio's wall clock: the layer stores the Eastern time of the call in the "
             "milliseconds' UTC fields (it declares no time zone; read as UTC, the calls would fall four to five hours "
             "early, before Ohio's office hours)")
TZ_NAME = "America/New_York"
PAGE_SIZE = 1000
PAUSE_S = 1.0               # before each request to the host: pages, layers and the step to the second address
CREDIT = "Office of Emergency Response, Ohio Environmental Protection Agency"
AUTHORITY = "Ohio EPA, Office of Emergency Response (a spill called in to the state)"
LIMITS = ("A spill called in to Ohio EPA's emergency response line. The layer gives the spill's day, the report time "
          "and a point; it names no operator and gives no start time and no end, and it holds only the incidents "
          "called in, not every sewer overflow reported to Ohio EPA.")
NO_WATER = re.compile(r"^(?:null|none|unnamed|unknown|n/?a|)$", re.I)


def clean(v) -> str | None:
    s = " ".join(str(v if v is not None else "").split())
    return None if not s or s.upper() == "NULL" else s


def waterway(v) -> tuple[str | None, str | None]:
    """'25 - Alum Creek' -> ('Alum Creek', None); 'NULL', 'UNNAMED', '99 - UNNAMED' -> (None, why)."""
    s = clean(v)
    if not s:
        return None, "the layer names no waterway"
    name = re.sub(r"^\d{1,2}\s*-\s*", "", s).strip()
    if NO_WATER.match(name):
        return None, f"the layer's waterway reads {s!r}: no water named"
    return name.title() if name.isupper() else name, None


def place_name(v) -> str | None:
    s = clean(v)
    return re.sub(r"^\d{1,2}/", "", s).title() if s else None


class AnswerError(ValueError):
    """A layer that answered with an error object; `err` is that object (only its code and a fixed label are kept:
    why_not)."""

    def __init__(self, msg: str, err):
        super().__init__(msg)
        self.err = err


def fetch_layer(sess, service: str, lid: int) -> list[dict]:
    """Every row of one layer that WHERE selects, page by page in the layer's own object id order. A page without a
    features list, or an empty page that says the transfer limit was exceeded, is a failed read."""
    feats, last = [], 0
    while True:
        time.sleep(PAUSE_S)
        r = http_get(f"{service}/{lid}/query", get=sess.get, timeout=(20, 300),
                     params={"where": f"({WHERE}) AND objectid > {last}", "outFields": ",".join(SAFE_FIELDS),
                             "orderByFields": "objectid ASC", "resultRecordCount": PAGE_SIZE,
                             "returnGeometry": "false", "f": "json"})
        r.raise_for_status()
        d = r.json()
        if not isinstance(d, dict):
            raise ValueError(f"layer {lid} answered something other than an object")
        if "error" in d:
            raise AnswerError(f"layer {lid} answered an error: {d['error']}", d["error"])
        got = d.get("features")
        if not isinstance(got, list):
            raise ValueError(f"layer {lid} answered a page without a features list")
        if not got and d.get("exceededTransferLimit"):
            raise ValueError(f"layer {lid} answered an empty page that says more rows remain")
        feats += got
        if not got or (len(got) < PAGE_SIZE and not d.get("exceededTransferLimit")):
            break
        last = max(f["attributes"]["objectid"] for f in got)
    return [{k: (f.get("attributes") or {}).get(k) for k in SAFE_FIELDS} for f in feats]


def fetch(sess) -> dict[int, list[dict]]:
    return {lid: fetch_layer(sess, SERVICE, lid) for lid in LAYERS}


def fetch_sibling(sess) -> list[dict]:
    return fetch_layer(sess, SIBLING, SIBLING_LAYER)


def why_not(e: BaseException) -> str:
    """A short fixed label for a failed read: "service not started", the answer's error code, or the kind of failure
    ("HTTP 500", "timeout", "not JSON"). No words of the answer itself."""
    if isinstance(e, ShortAnswer):
        return "short answer"
    if isinstance(getattr(e, "label", None), str):
        return e.label
    if "JSONDecodeError" in {c.__name__ for c in type(e).__mro__}:
        return "not JSON"
    err = getattr(e, "err", None)
    if isinstance(err, dict):
        msg = err.get("message")
        if isinstance(msg, str) and "not started" in msg.lower():
            return "service not started"
        return answer_error(err)
    cat = error_category(e)
    return cat if cat != "failed" else "no usable answer"


def rows_of(doc) -> list[dict]:
    """A saved answer: either the layer's JSON or the filtered row list this module saves."""
    if isinstance(doc, list):
        return [{k: r.get(k) for k in SAFE_FIELDS} for r in doc]
    if not isinstance(doc.get("features"), list):
        raise ValueError("no features list in the layer's answer")
    return [{k: (f.get("attributes") or {}).get(k) for k in SAFE_FIELDS} for f in doc["features"]]


def spill_day(a: dict) -> tuple[str | None, str]:
    """(the spill's day, its basis): the layer's spill day; without one (two rows of 2021 give day 0), the report's
    local day, the spill having been on or before it."""
    try:
        return date(int(a["spillyear"]), int(a["spillmonthnum"]), int(a["spilldom"])).isoformat(), \
            "the spill's day as the layer gives it (no time of day)"
    except (TypeError, ValueError, KeyError):
        pass
    try:
        d = wall_clock(a["reporteddate"])
        if d is None:
            raise ValueError
        return d.date().isoformat(), "the layer gives no spill day: the day of the report (the spill was on or before it)"
    except (TypeError, ValueError, KeyError):
        return None, "the layer gives no spill day and no report time"


def wall_clock(ms) -> datetime | None:
    """reporteddate as Ohio's wall clock: the layer stores the Eastern time of the call as if it were UTC (it declares
    no dateFieldsTimeReference; read as UTC the calls peak at 08:00 to 17:00Z, Ohio's office hours, and 25 calls would
    fall on the day before the spill), so the milliseconds' UTC fields are the Eastern hour typed (TIME_NOTE)."""
    try:
        v = float(ms)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    return datetime.fromtimestamp(v / 1000, UTC).replace(tzinfo=ZoneInfo(TZ_NAME))


def report_time(ms) -> str | None:
    t = wall_clock(ms)
    return t.isoformat(timespec="seconds") if t else None


def volume(a: dict) -> tuple[int | None, str | None]:
    amt, uom = a.get("reportedamount"), clean(a.get("reporteduom"))
    if isinstance(amt, (int, float)) and amt > 0:
        if uom and uom.upper() in ("GAL", "GALLONS"):
            return int(round(amt)), f"{amt:g} gallons"
        return None, f"{amt:g} {uom.lower() if uom else '(no unit given)'}"
    return None, "not given" if not uom or uom.upper() in ("NULL", "UNK") else f"0 {uom.lower()}"


COUNTIES = DATA_DIR / "reference" / "oh-counties.json"
_OUTLINES: list = []


def point_county(lat, lon) -> str | None:
    """The Ohio county (its name without "County") whose Census outline holds the point, or None (outside Ohio)."""
    if not _OUTLINES:
        from shapely.geometry import shape
        doc = read_json(COUNTIES, {}) or {}
        _OUTLINES.extend((re.sub(r"\s+County$", "", c["county"]), shape(c["geometry"])) for c in doc.get("counties") or [])
    from shapely.geometry import Point
    pt = Point(float(lon), float(lat))
    return next((n for n, g in _OUTLINES if g.covers(pt)), None)


def recovered(a: dict) -> str | None:
    """The recovered amount with its unit ("15 gal"), or None for none above zero."""
    amt = a.get("recovamount")
    if isinstance(amt, (int, float)) and amt > 0:
        return f"{amt:g} {(clean(a.get('recovunit')) or '').lower()}".strip()
    return None


def to_record(a: dict, now: str, rows: int = 1, products: list | None = None,
              read_from: str | None = None) -> dict | None:
    case = clean(a.get("casenumber"))
    if not case:
        return None
    product = clean(a.get("reportedproduct")) or ""
    start, start_basis = spill_day(a)
    water, why = waterway(a.get("waterway"))
    gal, vtext = volume(a)
    lat, lon = a.get("latitude"), a.get("longitude")
    county = clean(a.get("county"))
    off_county = None
    if isinstance(lat, (int, float)) and lat and isinstance(lon, (int, float)) and county:
        here = point_county(lat, lon)
        if here is None or here.lower() != county.lower():
            # Ohio go-live audit P3-4: the point is not in the county the report gives (17 of 1,121; 3 outside Ohio):
            # the point is kept in raw only, and the report is placed by its county and named water
            off_county = {"lat": lat, "lon": lon, "point_county": here or "outside Ohio"}
            lat = lon = None
    raw = {"case": case, "product": product, "county": county, "district": clean(a.get("oepadist")),
           "place": place_name(a.get("city_twn")), "waterway": clean(a.get("waterway")),
           "reported_amount": a.get("reportedamount"), "reported_unit": clean(a.get("reporteduom")),
           "recovered": recovered(a),
           "time_zone": TZ_NAME, "time_note": TIME_NOTE, "state": "OH", "limits": LIMITS, "_last_seen_in_source": now,
           "start_basis": start_basis, "end_note": "the layer gives no end"}
    if read_from:
        raw["_read_from"] = read_from
    if rows > 1:
        raw["case_rows"] = rows
        raw["case_products"] = products
    if why:
        raw["waterway_note"] = why
    if off_county:
        where = ("outside Ohio" if off_county["point_county"] == "outside Ohio"
                 else f"in {off_county['point_county']} County")
        raw["point_not_used"] = {**off_county, "why": (f"the layer's point lies {where}, not in {county} County, the "
                                                         "county the report gives: placed by its county and named water")}
    note = PRODUCT_NOTES.get(product.upper())
    if note:
        raw["product_note"] = note
    return event(
        source_id=SOURCE_ID, source_record_id=case, event_type="sso", status="unknown",
        waterbody_text=water,
        lat=lat if isinstance(lat, (int, float)) and lat else None,
        lon=lon if isinstance(lon, (int, float)) and lon else None,
        coord_source="source" if isinstance(lat, (int, float)) and lat else None,
        started_at=start, ended_at=None, time_precision="day",
        reported_at=report_time(a.get("reporteddate")), published_at=None, source_updated_at=None, fetched_at=now,
        material=PRODUCTS.get(product.upper(), product.lower() or None), volume_gal=gal, volume_text=vtext,
        estimate_flag="unknown", authority=AUTHORITY, advice_text=None,
        source_url=SERVICE, raw=raw)


def run(layers: dict[int, list[dict]], now: str) -> tuple[list[dict], dict]:
    cases: dict[str, list[dict]] = {}
    where: dict[str, int] = {}
    for lid in LAYERS:          # a case can have a row per product line: one record per case, the first row's fields
        for a in layers.get(lid, []):
            case = clean(a.get("casenumber")) or ""
            cases.setdefault(case, []).append(a)
            where.setdefault(case, lid)
    recs = []
    for case, rows in cases.items():
        prods = sorted({clean(a.get("reportedproduct")) or "" for a in rows})
        r = to_record(rows[0], now, len(rows), prods, f"{FIRST_NAME} layer {where[case]}") if case else None
        if r:
            recs.append(r)
    recs.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    meta = {"registry_ids": [SOURCE_ID], "service": SERVICE, "where": WHERE, "credit": CREDIT, "limits": LIMITS,
            "rows": {str(k): len(v) for k, v in layers.items()}}
    return recs, meta


def _published(r: dict) -> dict:
    """A record without the read's own facts: fetched_at and the underscore keys of raw."""
    out = {k: v for k, v in r.items() if k != "fetched_at"}
    out["raw"] = {k: v for k, v in (r.get("raw") or {}).items() if not str(k).startswith("_")}
    return out


def held_row(rows: list[dict], old: dict | None) -> dict:
    """The row a case's record is made from at a read of the second address: for a case we hold, the first row with
    the held record's product, amount and unit (raw.product, raw.reported_amount, raw.reported_unit), and among
    several such rows the first with its recovered amount too (raw.recovered), so a case keeps its product whatever
    the order of its rows; otherwise, or with no such row, the first row in the layer's order."""
    raw = (old or {}).get("raw") or {}
    if old is not None and len(rows) > 1 and "product" in raw:
        same = [a for a in rows if (clean(a.get("reportedproduct")) or "") == raw.get("product")
                and a.get("reportedamount") == raw.get("reported_amount")
                and clean(a.get("reporteduom")) == raw.get("reported_unit")]
        if same:
            return next((a for a in same if recovered(a) == raw.get("recovered")), same[0])
    return rows[0]


def held_records(path: Path | None) -> list[dict]:
    """The records of the events file we hold (none when it is missing or unreadable)."""
    doc = read_json(path if path is not None else EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}
    recs = doc.get("records") if isinstance(doc, dict) else None
    return [r for r in recs or [] if isinstance(r, dict) and r.get("source_record_id")]


class ShortAnswer(ValueError):
    """A second-address answer with no case, or with fewer cases than half the records we hold."""


def run_sibling(rows: list[dict], held: list[dict], now: str, why: str) -> tuple[list[dict], dict, int]:
    """(records, meta, held cases not listed) of a read of the second address (module docstring). ShortAnswer when the
    answer lists no case or fewer than half the records we hold."""
    cases: dict[str, list[dict]] = {}
    for a in rows:
        case = clean(a.get("casenumber"))
        if case:
            cases.setdefault(case, []).append(a)
    if not cases or len(cases) * 2 < len(held):
        raise ShortAnswer(f"{SIBLING_NAME} lists {len(cases)} cases where {len(held)} records are held: a short answer")
    by_case = {r["source_record_id"]: r for r in held}
    recs = []
    for case, rs in cases.items():
        prods = sorted({clean(a.get("reportedproduct")) or "" for a in rs})
        pick = to_record(held_row(rs, by_case.get(case)), now, len(rs), prods, SIBLING_NAME)
        if pick:
            recs.append(pick)
    listed = {r["source_record_id"] for r in recs}
    kept = [r for r in held if r["source_record_id"] not in listed]
    recs += kept
    recs.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    meta = {"registry_ids": [SOURCE_ID], "service": SERVICE, "where": WHERE, "credit": CREDIT, "limits": LIMITS,
            "rows": {SIBLING_NAME: len(rows)}, "read_from": SIBLING, "read_from_name": SIBLING_NAME,
            "first_address": f"{FIRST_NAME} did not answer: {why}", "held_not_listed": len(kept)}
    return recs, meta, len(kept)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", action="append", help="saved answers, layer 0 then layer 1 (needs --out)")
    ap.add_argument("--out", help="the events file to write (and, for a network read, the one whose records we hold)")
    a = ap.parse_args(argv)
    now = now_iso()
    if a.file:
        if not a.out:
            ap.error("--file needs --out")
        layers = {lid: rows_of(json.loads(Path(f).read_text())) for lid, f in zip(LAYERS, a.file)}
        recs, meta = run(layers, now)
        write_events(SOURCE_ID, recs, meta=meta, path=Path(a.out))
        print(f"{SOURCE_ID}: {len(recs)} records (file) -> {a.out}")
        return 0
    out = Path(a.out) if a.out else None
    sess = requests.Session()
    sess.headers.update(HEADERS)
    try:
        layers = fetch(sess)
    except (requests.RequestException, ValueError, KeyError) as first:
        return read_sibling(sess, first, now, out)
    save_raw(SOURCE_ID, json.dumps(layers), "json")
    recs, meta = run(layers, now)
    path = write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {len(recs)} records -> {path}")
    return 0


def read_sibling(sess, first: BaseException, now: str, out: Path | None) -> int:
    """The read of the second address after the first did not answer; both failing writes ok=False (exit 1)."""
    why = why_not(first)
    try:
        rows = fetch_sibling(sess)
        held = held_records(out)
        recs, meta, kept = run_sibling(rows, held, now, why)
    except (requests.RequestException, ValueError, KeyError) as e:
        write_events(SOURCE_ID, [], ok=False, error=f"layers: {error_text(first)}; {SIBLING_NAME}: {error_text(e)}",
                     path=out)
        print(f"{SOURCE_ID}: FAILED {FIRST_NAME} did not answer: {why}; {SIBLING_NAME}: {why_not(e)}",
              file=sys.stderr)
        return 1
    save_raw(SOURCE_ID, json.dumps({"read_from": SIBLING_NAME, "rows": rows}), "json")
    write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {len(recs)} records ({SIBLING_NAME}; {FIRST_NAME} did not answer: {why}); {kept} held cases "
          "not listed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
