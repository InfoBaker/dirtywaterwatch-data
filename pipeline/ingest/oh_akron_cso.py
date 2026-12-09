"""Akron live map trigger, linked minute logs, daily totals and annual corrections.

The map archive keeps its established identities. Poll-observed quiet updates are
bounds in raw.observed_end, never reported ends. A log supplies the actual minute
start/stop where available. History and source revisions survive failed reads.
The linked PDF helper joins daily aggregates without counting them again as events.
All published layer attributes are retained; the source's icon is not a site color.
A saved site the map leaves out for LEFT_AFTER_HOURS has left the map: its details and records stay published.
More sites gone at once than leaving_limit (the smaller of LEAVING_AT_ONCE_MAX and a fifth of the sites on the map,
at least one) is held as a broken publish until a person confirms each removal (CONFIRMED_PATH) or the site is back;
until then the poll stays incomplete.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import http_get
from common import BUILD_DIR, HEADERS, ROOT, event, now_iso, read_json, save_raw, write_events, write_json
from common import error_text

SOURCE_ID = "oh-akron-cso-notifications"
LAYER = "https://agis.akronohio.gov/server/rest/services/City_of_Akron_CSO_Notifications/MapServer/0"
PAGE_URL = "https://www.akronwaterwaysrenewed.com/overflow-status"
PERMIT = "OH0023833"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
STATE_PATH = BUILD_DIR / "oh-akron-cso-state.json"
CREDIT = "City of Akron, Akron Waterways Renewed overflow status map"
# Akron's own words on its overflow status page (read 2026-11-08), quoted as the record's advice
ADVICE = ("While this is the most current information available, the real-time data has not yet been reviewed for "
          "accuracy.")
CAVEAT = "Akron: the real-time data \"has not yet been reviewed for accuracy\"."
MATERIAL = "combined sewage and stormwater"
ACTIVE = "1"
QUIET = "0"
# A saved site the map leaves out for this long (from the first poll that found it absent) has left the map: its
# saved details and records stay, and its absence no longer marks the poll incomplete. A shorter absence may be one
# bad answer, so it still does.
LEFT_AFTER_HOURS = 24
# The one genuine removal on record took 4 sites off the map at once (CSO32 to CSO35, 2026-12-07, one document group
# on the Cuyahoga River), so more than 4 absent at once is held as a broken or partial publish until a person checks.
# On a smaller map four is too many to let go unchecked (four of eight sites would be half the map), so the limit is
# also at most a fifth of the sites on the map, rounded down and never below one (leaving_limit): 4 from 20 sites up
# (Akron's map had 28 on 2026-11-28 and 24 after the removal), 3 from 15 to 19, 2 from 10 to 14, 1 below 10.
LEAVING_AT_ONCE_MAX = 4
LEAVING_SHARE = 5              # a fifth
# A person's check of a held removal: each entry names a site key and the absence it confirms (the absent-since time the
# log printed), so a confirmation never covers a later absence of the same site.
CONFIRMED_FILE = "data/reference/oh-akron-left-map-confirmed.json"
CONFIRMED_PATH = ROOT / CONFIRMED_FILE


def leaving_limit(on_map: int) -> int:
    """The most saved sites that may be absent at once without a hold: the smaller of LEAVING_AT_ONCE_MAX and a fifth
    of the sites on the map (on_map: the saved sites that have not left it), rounded down, never below one."""
    return max(1, min(LEAVING_AT_ONCE_MAX, on_map // LEAVING_SHARE))


def site_key(a: dict) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(a.get("name") or "").lower()).strip("-")
    return s or f"oid-{a.get('ESRI_OID')}"


def local_time(v) -> str | None:
    """'2026-11-07 19:04:00' (Akron's wall clock) -> ISO with the Eastern offset; None when unreadable."""
    try:
        dt = datetime.strptime(str(v or "").strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return dt.replace(tzinfo=TZ).isoformat()


def water_of(note: str | None) -> str | None:
    m = re.search(r"receiving water for this overflow is (?:the )?(.+?)\.?\s*$", str(note or ""), re.I)
    return m.group(1).strip() if m else None


def fetch(sess) -> dict:
    r = http_get(LAYER + "/query", get=sess.get, timeout=(20, 120),
                 params={"where": "1=1", "outFields": "*", "outSR": 4326, "returnGeometry": "true",
                         "f": "json"})
    r.raise_for_status()
    doc = r.json()
    if "error" in doc:
        raise ValueError(f"layer answered an error: {doc['error']}")
    return doc


def rows_of(doc: dict) -> list[dict]:
    if not isinstance(doc.get("features"), list):
        raise ValueError("no features list in the layer's answer")
    out = []
    for f in doc["features"]:
        a = dict(f.get("attributes") or {})
        g = f.get("geometry") or {}
        a["_lat"], a["_lon"] = g.get("y"), g.get("x")
        out.append(a)
    return out


def poll(state: dict, rows: list[dict], now: str, evidence: bool = True) -> dict:
    """Open, continue and end map events from one answer. An open event whose site the answer leaves out gets
    left_layer_at, and only from an answer that is evidence of absence (not truncated, not empty; see track_absence):
    a degraded answer changes no event because of a site it omits."""
    evs, open_ = state.setdefault("events", {}), state.setdefault("open", {})
    counts = {"opened": 0, "continued": 0, "ended": 0}
    seen = set()
    for a in rows:
        u = site_key(a)
        seen.add(u)
        st = str(a.get("status") if a.get("status") is not None else "").strip()
        upd = local_time(a.get("updatetime"))
        cur = open_.get(u)
        if st in ("", QUIET):
            if cur and st == QUIET:
                ev = evs[cur]
                ev.update(end=upd or now, end_basis="updatetime" if upd else "poll", end_seen_at=now)
                ev["end_bounds"] = [ev.get("last_active_update") or ev["start"], upd or now]
                del open_[u]
                counts["ended"] += 1
            continue
        if cur is None:
            start = upd or now
            cur = f"{u}:{re.sub(r'[^0-9T]', '', start[:16])}"
            evs[cur] = {"site": u, "start": start, "start_basis": "updatetime" if upd else "poll",
                        "first_seen_at": now, "statuses": []}
            open_[u] = cur
            counts["opened"] += 1
        else:
            counts["continued"] += 1
        ev = evs[cur]
        ev.pop("left_layer_at", None)
        ev.update(attributes=a, last_seen_at=now, last_active_update=upd or ev.get("last_active_update"))
        if st not in ev["statuses"]:
            ev["statuses"].append(st)
    for u in list(open_):
        if evidence and u not in seen:
            evs[open_[u]].setdefault("left_layer_at", now)
    return counts


def hours_between(earlier: str | None, later: str) -> float | None:
    try:
        a = datetime.fromisoformat(str(earlier).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(later).replace("Z", "+00:00"))
        return (b - a).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def instant(v) -> datetime | None:
    """An ISO time with its offset, else None."""
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else None


def confirmed_departures(path: Path | None = None) -> dict[str, set]:
    """{site key: every confirmed absent-since instant} from the committed list of removals a person confirmed
    (CONFIRMED_PATH), in any order; {} when there is no list. A list this reader cannot read raises ValueError: run()
    then confirms nothing and says so."""
    path = path or CONFIRMED_PATH
    if not path.exists():
        return {}
    doc = json.loads(path.read_text())
    entries = doc.get("confirmed") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        raise ValueError("The list of confirmed removals has no confirmed list.")
    out = {}
    for e in entries:
        e = e if isinstance(e, dict) else {}
        key, since = e.get("site"), e.get("absent_since")
        if (not isinstance(key, str) or not key or instant(since) is None
                or not str(e.get("checked") or "").strip() or not str(e.get("basis") or "").strip()):
            raise ValueError("A confirmed removal needs a site key, the absent-since time the log printed, the date "
                             "checked and what was checked.")
        out.setdefault(key, set()).add(instant(since))
    return out


def track_absence(state: dict, saved: dict, present: set, now: str, evidence: bool,
                  confirmed: dict | None = None, limit: int | None = None) -> tuple[list, list, list]:
    """Saved sites this answer leaves out, as (missing, left, held): missing for less than LEFT_AFTER_HOURS since the
    first poll that found them absent (state['missing_since']), or left the map (the saved site's _left_map_at is that
    first absent poll). A site present again loses its marks (the row merge drops _left_map_at). A truncated or empty
    answer is no evidence that a site is absent: it starts no clock and moves no site to left.

    When more than `limit` absent sites (default leaving_limit of the saved sites that have not left the map) have
    neither left nor a person's confirmation (`confirmed`, from
    confirmed_departures: each site key with every absence confirmed for it), each of them is held
    (state['held_for_check']): it stays missing, however long, until it is back on the map or its absence is confirmed.
    `held` lists those still unconfirmed. Their absence clocks keep running, so a confirmed site's _left_map_at is still
    its first absent poll."""
    since = state.setdefault("missing_since", {})
    hold = state.setdefault("held_for_check", {})
    confirmed = confirmed or {}
    if limit is None:
        limit = leaving_limit(sum(1 for r in saved.values() if not r.get("_left_map_at")))
    for key in present:
        since.pop(key, None)
        hold.pop(key, None)
    absent = sorted(saved.keys() - present)

    def checked(key):
        current = instant(since.get(key))
        return current is not None and current in confirmed.get(key, ())

    if evidence:
        for key in absent:
            since.setdefault(key, now)
        unchecked = [k for k in absent if not saved[k].get("_left_map_at") and not checked(k)]
        if len(unchecked) > limit:
            for key in unchecked:
                hold.setdefault(key, now)
    missing, left = [], []
    for key in absent:
        if evidence and (key not in hold or checked(key)):
            hours = hours_between(since[key], now)
            if hours is not None and hours >= LEFT_AFTER_HOURS:
                saved[key].setdefault("_left_map_at", since[key])
        if saved[key].get("_left_map_at"):
            hold.pop(key, None)
            left.append(key)
        else:
            missing.append(key)
    return missing, left, [k for k in sorted(hold) if not checked(k)]


def to_record(key: str, ev: dict) -> dict:
    a = ev["attributes"]
    ended = ev.get("end")
    raw = {"layer": {k: v for k, v in a.items() if not k.startswith("_")}, "time_zone": TZ_NAME, "state": "OH",
           "statuses_seen": ev["statuses"], "_first_seen_at": ev["first_seen_at"],
           "_last_seen_in_source": ev["last_seen_at"], "caveat": CAVEAT,
           "start_basis": ("the row's update time at the first poll that showed the site overflowing: when Akron's "
                           "system marked it, not when the overflow began, which the layer does not give; it began at "
                           "or before this time" if ev["start_basis"] == "updatetime" else
                           "the first poll that showed the site overflowing (the row gave no update time)"),
           "pdfs": [x for x in (a.get("URL1"), a.get("URL2")) if x]}
    if ended:
        raw.update(observed_end={"at": ended, "precision": "poll", "bounds": ev.get("end_bounds"),
                                 "basis": "First source update observed at status 0, not a reported stop time."},
                   end_bounds=ev.get("end_bounds"),
                   end_basis="the first update showing the site back at status 0; the overflow ended between the "
                             "last update at 1 and this one")
    if ev.get("left_layer_at"):
        raw["left_layer_at"] = ev["left_layer_at"]
    odd = [s for s in ev["statuses"] if s != ACTIVE]
    if odd:
        raw["code_undecoded"] = (f"Akron's layer gave status {', '.join(odd)}, whose meaning Akron does not publish "
                                 "(0 no overflow, 1 overflowing are the map's own legend)")
    return event(
        source_id=SOURCE_ID, source_record_id=key, event_type="cso", status="ended" if ended else "ongoing",
        discharger_name="City of Akron", npdes_permit=PERMIT, outfall_id=None, outfall_name=a.get("name"),
        waterbody_text=water_of(a.get("note")),
        lat=a.get("_lat"), lon=a.get("_lon"), coord_source="source" if a.get("_lat") is not None else None,
        started_at=ev["start"], ended_at=None, time_precision="poll",
        reported_at=None, published_at=None, source_updated_at=local_time(a.get("updatetime")),
        fetched_at=ev["last_seen_at"], material=MATERIAL, authority=CREDIT, advice_text=ADVICE,
        source_url=PAGE_URL, raw=raw)


def run(doc: dict | None, now: str, state_path: Path) -> tuple[list[dict], dict]:
    state = read_json(state_path, {}) or {}
    from ingest import oh_akron_history as history
    from ingest.oh_cso_history import held
    reports = held(state_path)
    # Seed the identity archive from pre-upgrade state before applying this poll.
    published = state.get('published_records') or history.combine(
        [to_record(k, ev) for k, ev in state.get('events', {}).items()], reports, state.get('last_sites', []))
    if doc is not None:
        rows = rows_of(doc)
        saved = {site_key(r): r for r in state.get('last_sites', [])}
        truncated = bool(doc.get('exceededTransferLimit'))
        # A row without geometry still lists its site, so such an answer is evidence of absence; a truncated or
        # empty one is not.
        evidence = bool(rows) and not truncated
        try:
            confirmed, unreadable = confirmed_departures(), None
        except (OSError, ValueError) as e:
            confirmed, unreadable = {}, error_text(e)
        # the map as last read: the saved sites that have not left it
        limit = leaving_limit(sum(1 for r in saved.values() if not r.get('_left_map_at')))
        missing, left, held = track_absence(state, saved, {site_key(r) for r in rows}, now, evidence=evidence,
                                            confirmed=confirmed, limit=limit)
        degraded_geometry = any(r.get('_lat') is None or r.get('_lon') is None for r in rows)
        for row in rows:
            key = site_key(row)
            merged = {**saved.get(key, {}), **{k: v for k, v in row.items() if v is not None}}
            merged.pop('_left_map_at', None)
            if row.get('_lat') is None or row.get('_lon') is None:
                for field in ('_lat', '_lon'):
                    merged[field] = saved.get(key, {}).get(field)
                    row[field] = merged[field]
            saved[key] = merged
        counts = poll(state, rows, now, evidence=evidence)
        state['last_sites'] = list(saved.values())
        if left:
            print(f"{SOURCE_ID}: {len(left)} site(s) left the map (absent {LEFT_AFTER_HOURS} hours or more), "
                  "saved details and records kept: "
                  + "; ".join(f"{k} ({saved[k].get('name')}, absent since {saved[k]['_left_map_at']})" for k in left))
        if held:
            print(f"{SOURCE_ID}: {len(missing)} saved site(s) absent from the map; {len(held)} held for a check "
                  f"(more than {limit} went at once), none recorded as having left until it is back on "
                  f"the map or its absence is confirmed in {CONFIRMED_FILE}: "
                  + "; ".join(f"{k} ({saved[k].get('name')}, absent since {state['missing_since'][k]})"
                              for k in held))
        state["last_poll"] = {"at": now, "sites": len(rows),
                              "incomplete": bool(missing or degraded_geometry or truncated),
                              "retained_missing_sites": missing,
                              "left_map": left,
                              "held_for_check": held,
                              "leaving_limit": limit,
                              "overflowing": sum(1 for r in rows if str(r.get("status") or "").strip() not in ("", QUIET)),
                              **counts}
        if unreadable:
            state["last_poll"]["confirmations_unreadable"] = unreadable
    rows = state.get('last_sites', [])
    recs = [to_record(k, ev) for k, ev in state.get("events", {}).items()]
    recs = history.combine(recs, reports, rows, published)
    state['published_records'] = recs
    write_json(state_path, state)
    recs.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    meta = {"registry_ids": [SOURCE_ID], "layer": LAYER, "poll": state.get("last_poll", {}), "credit": CREDIT,
            "caveat": CAVEAT,
            "empty_note": "No record means no overflow was found in the map archive or the documents read; a quiet status is not a water-quality finding."}
    return recs, meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", help="a saved layer answer (needs --out; its state is kept next to that file)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    now = now_iso()
    if a.file:
        if not a.out:
            ap.error("--file needs --out (only live polls reach the archive)")
        out = Path(a.out)
        recs, meta = run(json.loads(Path(a.file).read_text()), now, out.with_suffix(".state.json"))
        write_events(SOURCE_ID, recs, meta=meta, path=out)
        print(f"{SOURCE_ID}: {len(recs)} records (file) -> {out}")
        return 0
    from ingest import oh_akron_history as history
    sess = requests.Session()
    sess.headers.update(HEADERS)
    errors = {}
    doc = None
    try:
        doc = fetch(sess)
        rows_of(doc)
    except (requests.RequestException, ValueError) as e:
        errors['layer'] = error_text(e)
        doc = None
    if doc is not None:
        save_raw(SOURCE_ID, json.dumps(doc), 'json')
    run(doc, now, STATE_PATH)
    state = read_json(STATE_PATH, {}) or {}
    try:
        response = sess.get(PAGE_URL, timeout=(20, 90))
        response.raise_for_status()
        docs = history.discover(response.text, PAGE_URL, state.get('last_sites', []))
        if not any(kind == 'annual' for _, kind, _ in docs):
            raise ValueError('Akron index has no annual report links')
        _, history_meta = history.refresh_documents(docs, STATE_PATH, now, sess)
        errors.update(history_meta['errors'])
    except (requests.RequestException, ValueError) as e:
        errors['history_index'] = error_text(e)
        history_meta = {'errors': errors}
    for url, why in (history_meta.get('gone') or {}).items():
        print(f"{SOURCE_ID}: a document only sites that left the map list no longer answers ({why}); "
              f"its stored records kept: {url}")
    for url, m in (history_meta.get('gone_not_asked') or {}).items():
        print(f"{SOURCE_ID}: a document only sites that left the map list was gone when last asked "
              f"({m['note']}, {m['last_asked_at']}); not asked again before {m['ask_again_after']}; its stored "
              f"records kept: {url}")
    recs, meta = run(None, now, STATE_PATH)
    if meta['poll'].get('incomplete'):
        errors['layer_partial'] = error_text(ValueError('The map answer is incomplete; we retained saved site details.'))
    if meta['poll'].get('held_for_check'):
        errors['layer_held'] = error_text(ValueError(
            f"{len(meta['poll']['held_for_check'])} saved sites the map leaves out are held for a check (more than "
            f"{meta['poll'].get('leaving_limit', LEAVING_AT_ONCE_MAX)} went at once); none is recorded as having left "
            "the map until it is back or its "
            "removal is confirmed."))
    if meta['poll'].get('confirmations_unreadable'):
        errors['confirmations'] = error_text(ValueError(
            'The list of confirmed removals is unreadable, so no removal was confirmed.'))
    meta['history'] = history_meta
    ok = not errors
    path = write_events(SOURCE_ID, recs, ok=ok, partial=not ok and bool(recs),
                        error=error_text(ValueError('; '.join(errors.values()))) if errors else None, meta=meta)
    print(f"{SOURCE_ID}: {len(recs)} records, {len(errors)} errors -> {path}")
    return 0 if ok else 1



if __name__ == "__main__":
    sys.exit(main())
