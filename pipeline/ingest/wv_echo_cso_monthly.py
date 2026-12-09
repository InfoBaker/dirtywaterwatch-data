"""Monthly flow at West Virginia combined sewer outlets from EPA ECHO Discharge Monitoring Reports (registry:
wv-echo-dmr-cso) -> data/build/events/wv-echo-dmr-cso.json.

Source
  ECHO Effluent Charts REST service (also fed-echo-effluent-charts-rest),
  https://echodata.epa.gov/echo/eff_rest_services.get_effluent_chart?output=JSON&p_id=<permit>&parameter_code=50050
  &start_date=MM/DD/YYYY&end_date=MM/DD/YYYY, no key. What West Virginia's CSO permits put on a monthly report was read
  on 2026-11-14 for every one of the 61 permits with an open CSO outlet in DEP's layer (one request per permit, all
  parameters, January 2025 to date): 59 file nothing at any CSO outlet (their reports cover the treatment plant's own
  outfalls only); two file a monthly line at outlet C002, 'Effluent Gross': Princeton Sanitary Board (WV0023094) and
  the City of Beckley (WV0023183), each with 50050 'Flow, in conduit or thru treatment plant' (MGD), total residual
  chlorine and fecal coliform. None of the 61 reported a number of overflow events, hours or volume at a CSO outlet
  in that period (read 2026-11-14). So this feed reads 50050 per permit: it shows, for the outlets that report one, the months in which the
  operator reported flow leaving the outlet.

Permits
  Every West Virginia permit with an open combined sewer outlet in the outfall registry (common.load_outfall_registry:
  DEP's layer in data/outfalls-wv.json); 61 on 2026-11-14. Only lines at an outlet the registry holds as a CSO outlet
  of that permit are read; the plant's own outfalls are skipped (counted in meta).

Records
  One per permit + outlet + month in which a flow above zero is reported (any statistical base): event_type cso,
  status ended, started_at the first and ended_at the last day of the month (time_precision month, Eastern time),
  reported_at the DMR's ValueReceivedDate, volume_gal null (the figure is a rate in MGD, not a monthly total),
  volume_text 'flow reported at outlet C002 in YYYY-MM: 0.342 MGD (minimum); monthly report, not an event'. These are
  monthly figures, not events: the status build gives them the monthly mark and never red or yellow (time_precision
  month; build/status.py EPA_MONTHLY_SOURCES). A month filed NODI C ('No Discharge') or with every value zero is no
  record; it is counted in meta and kept per outlet in meta.latest_month_by_outfall (a newer month of no discharge
  clears an older monthly mark). Other NODI codes and empty values say nothing. The point, receiving water and water
  record come from the registry row.

Cache and cadence
  Each answer is compacted to the CSO outlets' 50050 lines and kept in data/build/wv-echo-dmr-cso-cache.json (data/build
  is kept between cloud runs); a permit is asked again on its renewal day, once a week, the longest overdue first, in
  at most MAX_LIVE_REQUESTS (25) requests a run, every try counted, a retry included (ingest/echo_pacing.py Requests;
  review 2026-12-09 P2), and each request the shared transport sends for a try (http_fallback request_budget: a proxy
  tier's after a plain 403, a redirect hop; its re-read P2); a permit the budget leaves unasked keeps its earlier
  answer, and one with none is failed.
  Each permit renews on a day of its own (ingest/echo_pacing.py: a stable offset from the permit, about a seventh of
  the permits a day), not all on one day; an answer cached before 2026-12-09's change (no "spread" mark) renews on the
  first of its permit's days on or after the day the old rule (asked again once older than CACHE_DAYS, 7) would have
  asked it, or at once when the old rule had left it overdue before the cache's spread_since (the first run of the
  change). DMRs reach ECHO two to eight weeks after the month.

Failures
  A permit whose request fails three times keeps its cached answer and is named in meta.fetch; any failed request
  makes the run ok=False, the records (from the cache) still written. A permit ECHO calls invalid is 'not in ECHO':
  a rejected request, so the run is ok=False too, and the permit keeps what an earlier answer showed. A failed or
  rejected permit stays in cache.unresolved (meta.unresolved) until ECHO answers for it: every run is ok=False until
  then, whether or not the permit is asked again that run, and last_ok_at does not advance. An HTTP 429 answer, or a
  503 with a Retry-After, is waited out as it asks, at most 60 s a wait and 180 s a run (ingest/echo_pacing.py
  Throttle); past either the run asks nothing more (meta.fetch says so; a permit never answered before is failed). A
  permit whose retry the request budget cannot pay for is not retried: it is failed and keeps its cached answer. Each record's fetched_at is
  when ECHO was asked. The answers name the facility (a public plant), no person.

Run from pipeline/:  python -m ingest.wv_echo_cso_monthly [--since 2025-01-01] [--refresh] [--cache FILE]
"""
from __future__ import annotations

import argparse
import calendar
import json
import statistics
import sys
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import requests

import common
from common import http_get
from common import BUILD_DIR, HEADERS, event, now_iso, read_json, write_events, write_json
from common import error_text
from ingest import echo_pacing as P

SOURCE_ID = "wv-echo-dmr-cso"
URL = "https://echodata.epa.gov/echo/eff_rest_services.get_effluent_chart"
PARAM = "50050"
# the subject (parameter 50050 is flow) and the department spelled out, so the feed row's name is words of this
# and the citation names the source once (2026-12-09)
AUTHORITY = ("EPA ECHO discharge monitoring reports (the operator's own monthly report of flow at combined sewer "
             "outlets, filed with the West Virginia Department of Environmental Protection; published weeks after "
             "the month)")
TZ = "America/New_York"
DEFAULT_SINCE = "2025-01-01"
CACHE_DAYS = 7
MAX_LIVE_REQUESTS = 25
THROTTLE = P.Throttle()        # this run's waits on HTTP 429 and 503 answers (main resets it)
REQUESTS = P.Requests()        # this run's requests, every try counted (main resets it to MAX_LIVE_REQUESTS)
CACHE_FILE = BUILD_DIR / "wv-echo-dmr-cso-cache.json"
REQUEST_TIMEOUT = (10, 60)
KEEP = ("MonitoringPeriodEndDate", "DMRValueNmbr", "DMRUnitDesc", "StatisticalBaseDesc", "NODICode", "NODIDesc",
        "ValueReceivedDate", "DMRValueId", "VersionNmbr", "LimitSetScheduleId")


def norm(o) -> str:
    return common.outfall_key("X", o)[1]


def cso_outlets() -> dict[str, dict[str, dict]]:
    """permit -> {outlet key: registry row} for West Virginia's open CSO outlets."""
    out: dict[str, dict[str, dict]] = {}
    for r in common.load_outfall_registry(provisional=False):
        if r.get("state") != "WV" or r.get("outfall_kind") != "cso" or common._closed(r):
            continue
        out.setdefault(r["npdes_permit"], {})[norm(r.get("outfall"))] = r
    return out


def compact(results: dict, outlets: dict[str, dict]) -> dict:
    """The answer's lines at the permit's CSO outlets, and the count of lines skipped."""
    lines, skipped = {}, 0
    for f in results.get("PermFeatures") or []:
        num = f.get("PermFeatureNmbr")
        for p in f.get("Parameters") or []:
            if p.get("ParameterCode") != PARAM:
                continue
            rows = p.get("DischargeMonitoringReports") or []
            if norm(num) not in outlets:
                skipped += len(rows)
                continue
            if "gross" not in str(p.get("MonitoringLocationDesc") or "").lower():
                skipped += len(rows)
                continue
            lines.setdefault(num, []).extend({k: r.get(k) for k in KEEP} for r in rows)
    return {"name": results.get("CWPName"), "lines": lines, "skipped_non_cso": skipped}


def fetch(permit: str, since: date) -> tuple[dict | None, str]:
    """(answer, how) for one permit, three tries. The first try's request is taken from REQUESTS by main when it starts
    the permit; each retry takes its own, and one the budget cannot pay for is not made (failed). The shared transport
    takes one from REQUESTS for each further request it sends for a try (a proxy tier's after a plain 403 or no
    connection, a redirect hop) and sends none the budget cannot pay for. A failed try is waited on only when the
    budget leaves a request after it."""
    params = {"output": "JSON", "p_id": permit, "parameter_code": PARAM,
              "start_date": since.strftime("%m/%d/%Y"), "end_date": date.today().strftime("%m/%d/%Y")}
    err = "not asked"
    for i in range(3):
        if THROTTLE.spent:
            return None, (f"failed ({err})" if i else f"failed (not asked: ECHO {THROTTLE.stop})")
        if i and not REQUESTS.take():       # each retry takes a request of its own
            return None, f"failed ({err}; not retried: the run's {REQUESTS.limit} requests are spent)"
        try:
            r = http_get(URL, get=requests.get, request_budget=REQUESTS, params=params, headers=HEADERS,
                         timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            res = r.json().get("Results") or {}
            msg = str(res.get("Message") or "")
            if "invalid" in msg.lower():
                return None, "not in ECHO"
            if msg != "Success":
                raise ValueError(msg[:200])
            return res, "live"
        except (requests.RequestException, ValueError) as e:
            err = f"{error_text(e)}"
            if REQUESTS.spent:
                # no request left after this try, a retry or the run's next: none is waited for or made
                return None, (f"failed ({err}; not retried: the run's {REQUESTS.limit} requests are spent)" if i < 2
                              else f"failed ({err})")
            # 3, 6, 9 s; after HTTP 429, or 503 with a Retry-After, what it asks, capped (echo_pacing.Throttle)
            THROTTLE.pause(e, i)
    return None, f"failed ({err})"


def renews_on(e: dict, permit: str, spread_since: date | None = None) -> date | None:
    """The UTC day from which a permit's cached answer is asked again (echo_pacing.renew_on): the first of the permit's
    own days after the day it was asked; for an answer cached before the spread (no "spread" mark), the first of them
    on or after the day the old rule (asked again once CACHE_DAYS old) would have asked it, or that day itself when it
    came before spread_since, the cache's first run under the spread. None when unreadable."""
    try:
        asked = datetime.fromisoformat(str(e["asked_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return None
    if asked.tzinfo is None:
        asked = asked.replace(tzinfo=UTC)
    asked = asked.astimezone(UTC)
    return P.renew_on(permit, asked.date(), CACHE_DAYS, spread=bool(e.get("spread")),
                      old_due=(asked + timedelta(days=CACHE_DAYS)).date(), started=spread_since)


def _r3(v):
    """The registry's coordinate as a float (the name is from when it was rounded to three decimals)."""
    return None if v is None else float(v)


def ddmon(s) -> date | None:
    try:
        return datetime.strptime(s, "%d-%b-%y").date() if s else None
    except ValueError:
        return None


def num(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def build(cache: dict, outlets: dict[str, dict[str, dict]]) -> tuple[list[dict], dict]:
    records, no_dis, latest, lags = [], Counter(), {}, []
    for permit, entry in sorted((cache.get("permits") or {}).items()):
        for outlet, rows in sorted((entry.get("lines") or {}).items()):
            reg = (outlets.get(permit) or {}).get(norm(outlet))
            months: dict[str, list[dict]] = {}
            for r in rows:
                d = ddmon(r.get("MonitoringPeriodEndDate"))
                if d:
                    months.setdefault(d.strftime("%Y-%m"), []).append(r)
            for ym, rs in sorted(months.items()):
                vals = [(num(r.get("DMRValueNmbr")), r) for r in rs]
                said = [v for v, _ in vals if v is not None] + [0.0 for r in rs if str(r.get("NODICode") or "") == "C"]
                received = max(filter(None, (ddmon(r.get("ValueReceivedDate")) for r in rs)), default=None)
                if said:
                    k = f"{permit}|{outlet}"
                    if k not in latest or ym > latest[k]["month"]:
                        latest[k] = {"month": ym, "discharged": any(v > 0 for v in said), "events": None,
                                     "received_at": received.isoformat() if received else None}
                pos = [(v, r) for v, r in vals if v is not None and v > 0]
                if not pos:
                    if said:
                        no_dis[permit] += 1
                    continue
                y, m = map(int, ym.split("-"))
                first, last = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
                if received:
                    lags.append((received - last).days)
                parts = "; ".join(f"{r.get('DMRValueNmbr')} {r.get('DMRUnitDesc') or ''} ({str(r.get('StatisticalBaseDesc') or '').lower()})".replace(" (", " (", 1)
                                  for _, r in sorted(pos, key=lambda x: str(x[1].get("StatisticalBaseDesc"))))
                records.append(event(
                    source_id=SOURCE_ID, source_record_id=f"{permit}:{outlet}:{ym}", event_type="cso", status="ended",
                    discharger_name=(reg or {}).get("permittee") or entry.get("name"), npdes_permit=permit,
                    outfall_id=outlet, waterbody_text=(reg or {}).get("receiving_water_echo"),
                    water_slugs=[reg["water_slug"]] if reg and reg.get("water_slug") else [],
                    water_match="outfall_registry" if reg and reg.get("water_slug") else "none",
                    # the registry's point, as the registry gives it (decision 57)
                    lat=_r3((reg or {}).get("lat")), lon=_r3((reg or {}).get("lon")),
                    coord_source="outfall_layer" if reg and reg.get("lat") is not None else None,
                    started_at=first.isoformat(), ended_at=last.isoformat(), time_precision="month",
                    reported_at=received.isoformat() if received else None,
                    material="combined sewage and stormwater", volume_gal=None,
                    volume_text=f"flow reported at outlet {outlet} in {ym}: {parts}; monthly report, not an event",
                    estimate_flag="unknown", authority=AUTHORITY,
                    source_url=f"https://echo.epa.gov/effluent-charts#{permit}",
                    raw={"month": ym, "permit_feature": outlet, "parameter": PARAM, "asked_at": entry.get("answered_at") or entry.get("asked_at"),
                         "lines": [{k: r.get(k) for k in KEEP} for r in rs], "time_zone": TZ,
                         "note": "monthly DMR flow at a combined sewer outlet (a rate in MGD), not an individual event"}))
    for r in records:     # when ECHO was asked for the answer the record comes from, not this build's time
        r["fetched_at"] = r["raw"].get("asked_at") or r["fetched_at"]
    records.sort(key=lambda r: (r["started_at"], r["event_id"]), reverse=True)
    meta = {"no_discharge_months": dict(no_dis), "latest_month_by_outfall": dict(sorted(latest.items())),
            "median_days_month_end_to_receipt": statistics.median(lags) if lags else None}
    return records, meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=DEFAULT_SINCE)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--cache", help="read this cache file and ask nothing (tests)")
    args = ap.parse_args(argv)
    since = date.fromisoformat(args.since)
    outlets = cso_outlets()
    path = Path(args.cache) if args.cache else CACHE_FILE
    cache = read_json(path, {}) or {}
    if cache.get("since") != args.since:
        cache = {"since": args.since, "permits": {}}
    fetch_log: dict[str, str] = {}
    # a failed or rejected request stays unresolved, whatever the cadence, until ECHO answers for that permit
    unresolved = {p: v for p, v in (cache.get("unresolved") or {}).items() if p in outlets}
    for p, e in cache["permits"].items():     # a cache from before unresolved was kept: a rejection still on record
        if p in outlets and e.get("not_in_echo") and p not in unresolved:
            unresolved[p] = {"reason": "not in ECHO", "since": e.get("asked_at"), "last_tried": e.get("asked_at")}
    if not args.cache:
        THROTTLE.reset()
        REQUESTS.reset(MAX_LIVE_REQUESTS)
        today = datetime.now(UTC).date()
        try:
            spread_since = date.fromisoformat(cache.get("spread_since") or "")
        except (TypeError, ValueError):
            spread_since = today
        cache["spread_since"] = spread_since.isoformat()
        renew = {p: renews_on(cache["permits"].get(p) or {}, p, spread_since) for p in outlets}
        # never asked first, then the longest overdue
        due = sorted(outlets, key=lambda p: (renew[p] or date.min, p))
        asked_any = False
        for p in due:
            if renew[p] is not None and not args.refresh and today < renew[p]:
                continue
            if THROTTLE.spent:
                fetch_log[p] = (f"not asked this run (ECHO {THROTTLE.stop})" if p in cache["permits"] else
                                f"failed (not asked: ECHO {THROTTLE.stop})")
                continue
            if REQUESTS.spent:
                # one with no earlier answer has nothing to read in its place: failed, so the run is not ok
                fetch_log[p] = ("not asked this run (request budget)" if p in cache["permits"] else
                                "failed (not asked: request budget); no earlier answer")
                continue
            if asked_any:
                time.sleep(1)               # a second between permits; none after the last, when no request follows
            asked_any = True
            REQUESTS.take()                 # the permit's first try (fetch takes one for each retry)
            res, how = fetch(p, since)
            fetch_log[p] = how
            if res is not None:
                t = now_iso()
                cache["permits"][p] = {**compact(res, outlets[p]), "asked_at": t, "answered_at": t, "spread": True}
                unresolved.pop(p, None)
            else:
                t = now_iso()
                unresolved[p] = {"reason": how, "since": (unresolved.get(p) or {}).get("since") or t, "last_tried": t}
                if how == "not in ECHO":
                    # a rejection never empties what an earlier answer showed: the lines stay, the rejection is noted
                    prev = cache["permits"].get(p) or {"name": None, "lines": {}}
                    cache["permits"][p] = {**prev, "answered_at": prev.get("answered_at") or prev.get("asked_at"),
                                           "asked_at": t, "not_in_echo": True, "spread": True}
        cache["unresolved"] = dict(sorted(unresolved.items()))
        write_json(path, cache)
    records, meta = build(cache, outlets)
    meta.update({"registry_ids": [SOURCE_ID], "since": args.since,
                 "permits_asked": len(outlets), "fetch": fetch_log,
                 "permits_with_cso_lines": sorted(p for p, e in cache["permits"].items() if e.get("lines")),
                 "unresolved": dict(sorted(unresolved.items())),
                 "cadence": ("weekly per permit, each on a day of its own (about a seventh a day); DMRs reach ECHO "
                             "weeks after the month")})
    # a permit ECHO calls invalid is a rejected request, not an answer: the run is degraded (not ok), the cached months
    # and their original fetch times kept
    failed = {p: v for p, v in fetch_log.items() if v.startswith("failed") or v == "not in ECHO"}
    # a permit whose last request failed or was rejected and was not asked again this run is still unresolved
    failed.update({p: f"unresolved since {v.get('since')} ({v.get('reason')})" for p, v in unresolved.items()
                   if p not in failed})
    if failed:
        # the records come from the cache, which keeps every earlier answer, so they are complete; the run is not ok
        # and names the permits whose request failed (all of them, or some)
        out = common.EVENTS_DIR / f"{SOURCE_ID}.json"
        write_json(out, {"source_id": SOURCE_ID, "fetched_at": now_iso(), "ok": False,
                         "error": f"{len(failed)} of {len(fetch_log)} requests failed or were rejected: {failed}",
                         "last_ok_at": (read_json(out, {}) or {}).get("last_ok_at"), "meta": meta,
                         "count": len(records), "records": records})
        print(f"{SOURCE_ID}: {len(failed)} requests failed; {len(records)} outlet-months from the cache", file=sys.stderr)
        return 1
    out = write_events(SOURCE_ID, records, meta=meta)
    print(f"{SOURCE_ID}: {len(records)} outlet-months -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
