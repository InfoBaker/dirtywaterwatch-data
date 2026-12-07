"""NEORSD hourly CSO map and linked annual notices, under the existing source identity.

Map identities remain outfall:weather:start-UTC. Published ends survive later map changes;
computed upper bounds are labelled in raw.estimated_end and never exported as ended_at.
All ArcGIS attributes are retained. LAST_EDITED_DATE is not a reliable publication time.
Epoch milliseconds are UTC instants, with America/New_York recorded as the source zone.
Midnight bounds retain day precision. See oh_cso_history for annual PDF discovery, source
fields, weekly correction checks and links to existing map events. Failures retain history.
Public text is preserved; requested removals are handled by the export removal service. An earlier overflow's
attributes are frozen at its last sighting: text saved there before decision 57 with a removal marker takes the same
feature's text (same OBJECTID, same layer) as the layer gives it today, where that text fills the marker
(restore_text).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import http_get
from common import BUILD_DIR, HEADERS, event, now_iso, read_json, save_raw, saved_with_markers, write_events, write_json
from common import error_detail, error_text

SOURCE_ID = "oh-neorsd-cso-notification-map"
SERVICE = ("https://utility.arcgis.com/usrsvcs/servers/d1477ea79422426b90560e015ce2bad9/rest/services/Public/"
           "CSONotificationApp_PROD/MapServer")
PAGE_URL = "https://www.neorsd.org/cso-alerts-map-and-status-of-outfalls/"
LAYERS = {4: "metered", 5: "modelled"}
KINDS = {"wet": "WW", "dry": "DW"}
PERMIT = "OH0043991"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
STATE_PATH = BUILD_DIR / "oh-neorsd-cso-state.json"
CREDIT = "Northeast Ohio Regional Sewer District, CSO alerts map"
DISPLAY_TERMS = "NEORSD publishes the map's data \"for display purposes only\"; credited to NEORSD, with a link to the map."
# NEORSD's own words on its CSO alerts page (read 2026-11-08), quoted as the record's advice
ADVICE = ("When a CSO is overflowing, public health officials advise against recreational contact with water bodies for "
          "at least two days (48 hours) after a rain event.")
MATERIAL = "combined sewage and stormwater"
MATERIAL_DRY = "combined sewage (a dry-weather overflow)"
TIME_NOTE = ("the layer's epoch milliseconds read as UTC instants; the service declares its dates in America/New_York, "
             "and its day-bounded records run from local midnight to local midnight")

def scrub_location(v: str | None) -> str | None:
    """Preserve the source public record (decision 57)."""
    return v


def water_name(v: str | None) -> str | None:
    s = " ".join(str(v or "").split())
    return s or None


def utc(ms) -> datetime | None:
    try:
        v = float(ms)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(v / 1000, UTC) if v > 0 else None


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z") if dt else None


def fetch(sess) -> dict[int, dict]:
    out = {}
    for lid in LAYERS:
        r = http_get(f"{SERVICE}/{lid}/query", get=sess.get, timeout=(20, 180),
                     params={"where": "1=1", "outFields": "*", "outSR": 4326,
                             "returnGeometry": "true", "f": "json"})
        r.raise_for_status()
        doc = r.json()
        if "error" in doc:
            raise ValueError(f"layer {lid} answered an error: {doc['error']}")
        out[lid] = doc
    return out


def rows_of(doc: dict, measurement: str) -> list[dict]:
    """Every published attribute, the point and the layer's measurement kind."""
    if not isinstance(doc.get("features"), list):
        raise ValueError("no features list in the layer's answer")
    out = []
    for f in doc["features"]:
        a = dict(f.get("attributes") or {})
        a["LOCATION"] = scrub_location(a.get("LOCATION"))
        g = f.get("geometry") or {}
        a["_lat"], a["_lon"] = g.get("y"), g.get("x")
        a["_measurement"] = measurement
        out.append(a)
    return out


def cso_number(a: dict) -> str | None:
    m = re.search(r"(\d+)", str(a.get("CSONUMBER") or ""))
    return m.group(1).zfill(3) if m else None


def _local_midnight(dt: datetime) -> bool:
    t = dt.astimezone(TZ)
    return t.hour == 0 and t.minute == 0 and t.second == 0


def times(start: datetime, end: datetime | None, dur) -> dict:
    """started_at, ended_at, precision and the day-bound note for one overflow (module docstring)."""
    if end and end > start and _local_midnight(start) and _local_midnight(end) \
            and end - start >= timedelta(days=1) and (dur is None or float(dur) < (end - start).total_seconds() / 3600):
        last_day = (end.astimezone(TZ) - timedelta(days=1)).date()
        return {"started_at": start.astimezone(TZ).date().isoformat(), "ended_at": last_day.isoformat(),
                "time_precision": "day", "ended_at_precision": "day",
                "day_bounds": ("the layer gives local midnight to local midnight and a shorter or no duration: the "
                               "overflow fell within these days, its hours not given")}
    return {"started_at": iso(start), "ended_at": iso(end) if end else None, "time_precision": "minute",
            "ended_at_precision": "minute" if end else None, "day_bounds": None}


def poll(state: dict, rows: list[dict], now: str) -> dict:
    """Open or update one record per outfall, kind and start seen in this snapshot; returns counts.

    An overflow is running only while the layer gives no end for its start and marks the outfall overflowing; a
    published end is never erased (a changed one is kept in end_revisions). When the layer shows a newer start for
    the same outfall and kind, an earlier record still without an end is closed at that start: the earlier overflow
    ended at or before it (ended_at_precision bound; a missed poll can no longer leave it running)."""
    evs = state.setdefault("events", {})
    counts = {"opened": 0, "updated": 0, "seen": 0, "bounded": 0, "text_restored": 0}
    for a in rows:
        num = cso_number(a)
        if not num:
            continue
        overflowing = a.get("CURRENTLYOVERFLOWING") not in (None, 0, 0.0)
        last = utc(a.get("LASTOVERFLOWSTART"))
        for kind, p in KINDS.items():
            st = utc(a.get(f"{p}OVERFLOWSTART"))
            if st is None:
                continue
            key = f"{num}:{kind}:{iso(st)}"
            end = utc(a.get(f"{p}OVERFLOWEND"))
            running = overflowing and last == st and end is None
            cur = evs.get(key)
            if cur is None:
                cur = evs[key] = {"cso": num, "kind": kind, "start": iso(st), "first_seen_at": now, "end_revisions": []}
                counts["opened"] += 1
            else:
                counts["seen"] += 1
            new_end = iso(end)
            if new_end:
                if cur.get("end") and new_end != cur["end"]:
                    cur["end_revisions"].append({"end": cur["end"], "basis": cur.get("end_basis") or "published",
                                                 "replaced_at": now})
                    counts["updated"] += 1
                cur["end"], cur["end_basis"] = new_end, "published"
            cur.update(running=running and not cur.get("end"), volume_mg=a.get(f"{p}OVERFLOWVOLUME"),
                       duration_h=a.get(f"{p}OVERFLOWDURATION"), last_seen_at=now,
                       attributes=dict(a))
            for k2, ev2 in evs.items():          # an earlier overflow of this outfall and kind left without an end
                if k2 != key and ev2["cso"] == num and ev2["kind"] == kind and not ev2.get("end") \
                        and ev2["start"] < iso(st):
                    ev2.update(end=iso(st), end_basis="bound", running=False, end_bound_seen_at=now)
                    counts["bounded"] += 1
        counts["text_restored"] += restore_text(evs, num, a)
    return counts


def restore_text(evs: dict, num: str, a: dict) -> int:
    """The outfall's own text (its LOCATION and the other text the layer gives for the outfall) in earlier overflows of
    the same feature, where a build before decision 57 (2026-11-25) saved it with a removal marker ("Behind [house
    number removed] W. 114th.St.") and the feature's text today fills it (common.saved_with_markers): an earlier
    overflow's attributes are frozen at its last sighting, so its marker would otherwise stay. Only the same feature
    gives its text, the same OBJECTID of the same layer (and the same outfall number), never another feature whose
    text happens to fit. Returns how many values were restored."""
    n = 0
    for ev in evs.values():
        old = ev.get("attributes") or {}
        if ev.get("cso") != num or old.get("OBJECTID") is None or old.get("OBJECTID") != a.get("OBJECTID") \
                or old.get("_measurement") != a.get("_measurement"):
            continue
        for k, v in old.items():
            if isinstance(v, str) and saved_with_markers(v, a.get(k)):
                old[k] = a[k]
                n += 1
    return n


def to_record(key: str, ev: dict) -> dict:
    a = ev["attributes"]
    st = datetime.fromisoformat(ev["start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(ev["end"].replace("Z", "+00:00")) if ev.get("end") else None
    bound = ev.get("end_basis") == "bound"
    t = times(st, None if bound else end, ev.get("duration_h"))
    measured = a.get("_measurement") == "metered"
    raw = {"layer": {k: v for k, v in a.items() if not k.startswith("_")}, "time_zone": TZ_NAME,
           "weather": "wet weather" if ev["kind"] == "wet" else "dry weather",
           "measurement": "metered by NEORSD" if measured else "modelled by NEORSD",
           "volume_mg": ev.get("volume_mg"), "duration_h": ev.get("duration_h"),
           "_first_seen_at": ev["first_seen_at"], "_last_seen_in_source": ev["last_seen_at"],
           "time_note": TIME_NOTE, "display_terms": DISPLAY_TERMS, "state": "OH",
           "update_time_note": ("the layer's LAST_EDITED_DATE is not used as the source's update time: it reads hours "
                                "after the polls that read it")}
    if t["ended_at_precision"]:
        raw["ended_at_precision"] = "bound" if bound else t["ended_at_precision"]
    if bound:
        raw["estimated_end"] = {"at": ev["end"], "calculated_by": "DirtyWaterWatch",
                                "formula": "upper bound = next published start at the same outfall",
                                "inputs": {"next_start": ev["end"]}}
        raw["_end_basis"] = (f"NEORSD's map later showed a newer overflow at this outfall, starting {ev['end']}; this "
                             "one ended at or before then (its own end was not seen)")
    if t["day_bounds"]:
        raw["day_bounds"] = t["day_bounds"]
    if ev.get("end_revisions"):
        raw["end_revisions"] = ev["end_revisions"]
    if end is not None and end == st and ev.get("volume_mg") is None:
        raw["end_note"] = "the layer gives the same minute for start and end and no volume or duration"
    if ev.get("running"):
        raw["end_note"] = "NEORSD's layer marked the outfall overflowing at its update; no end is given yet"
    vol = ev.get("volume_mg")
    gal = int(round(float(vol) * 1_000_000)) if isinstance(vol, (int, float)) and vol > 0 and not bound else None
    status = "ongoing" if ev.get("running") else ("ended" if t["ended_at"] else "unknown")
    return event(
        source_id=SOURCE_ID, source_record_id=key, event_type="cso", status=status,
        discharger_name="Northeast Ohio Regional Sewer District", npdes_permit=PERMIT, outfall_id=ev["cso"],
        outfall_name=" ".join(x for x in (a.get("CSONUMBER"), a.get("LOCATION")) if x) or None,
        waterbody_text=water_name(a.get("RECIEVINGWATER")),
        lat=a.get("_lat"), lon=a.get("_lon"), coord_source="source" if a.get("_lat") is not None else None,
        started_at=t["started_at"], ended_at=t["ended_at"], time_precision=t["time_precision"],
        reported_at=None, published_at=None, source_updated_at=None, fetched_at=ev["last_seen_at"],
        material=MATERIAL if ev["kind"] == "wet" else MATERIAL_DRY,
        volume_gal=gal, volume_text=f"{vol} million gallons" if vol is not None and not bound else None,
        estimate_flag=("measured" if measured else "estimated") if gal else "unknown",
        authority=f"{CREDIT} ({'metered' if measured else 'modelled'} by NEORSD)", advice_text=ADVICE,
        source_url=PAGE_URL, raw=raw)


def run(docs: dict[int, dict], now: str, state_path: Path) -> tuple[list[dict], dict]:
    from ingest import oh_cso_history as history
    state = read_json(state_path, {}) or {}
    rows = [r for lid, doc in docs.items() for r in rows_of(doc, LAYERS[lid])]
    counts = poll(state, rows, now)
    if rows:
        state["last_poll"] = {"at": now, "outfalls": len(rows), **counts}
    state.setdefault("last_poll", {"at": None, "outfalls": 0})
    write_json(state_path, state)
    recs = [to_record(k, ev) for k, ev in state["events"].items()]
    recs = history.combine(recs, history.held(state_path))
    recs.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    meta = {"registry_ids": [SOURCE_ID], "service": SERVICE, "layers": {str(k): v for k, v in LAYERS.items()},
            "poll": state["last_poll"], "credit": CREDIT, "display_terms": DISPLAY_TERMS, "time_note": TIME_NOTE}
    return recs, meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", action="append", help="saved layer answers, layer 4 first, then layer 5 (needs --out)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    now = now_iso()
    if a.file:
        if not a.out or len(a.file) != 2:
            ap.error("--file twice (layer 4, layer 5) and --out (only live polls reach the archive)")
        out = Path(a.out)
        docs = {lid: json.loads(Path(f).read_text()) for lid, f in zip(LAYERS, a.file)}
        recs, meta = run(docs, now, out.with_suffix(".state.json"))
        write_events(SOURCE_ID, recs, meta=meta, path=out)
        print(f"{SOURCE_ID}: {len(recs)} records (file) -> {out}")
        return 0
    sess = requests.Session()
    sess.headers.update(HEADERS)
    from ingest import oh_cso_history as history
    errors = []
    docs = {}
    try:
        docs = fetch(sess)
        rows = [r for lid, doc in docs.items() for r in rows_of(doc, LAYERS[lid])]
        save_raw(SOURCE_ID, json.dumps(rows), "json")
    except (requests.RequestException, ValueError) as e:
        docs = {}
        errors.append(f"layers: {error_text(e)}")
    _, annual_meta = history.refresh('neorsd', PAGE_URL, STATE_PATH, now, sess)
    errors.extend(f"annual: {value}" for value in annual_meta['errors'].values())
    recs, meta = run(docs, now, STATE_PATH)
    meta['annual_history'] = annual_meta
    path = write_events(SOURCE_ID, recs, ok=not errors, partial=bool(errors),
                        error='; '.join(errors) or None, meta=meta)
    print(f"{SOURCE_ID}: {len(recs)} records; {len(errors)} read errors -> {path}")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
