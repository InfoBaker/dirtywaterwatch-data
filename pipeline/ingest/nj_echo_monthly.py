"""Monthly CSO discharge days per New Jersey outfall from EPA ECHO Discharge Monitoring Reports.

Source
  ECHO Effluent Charts REST service (registry: nj-echo-effluent-dmr-cso, fed-echo-effluent-charts-rest),
  https://echodata.epa.gov/echo/eff_rest_services.get_effluent_chart?output=JSON&p_id=<permit>
  &parameter_code=81381&start_date=MM/DD/YYYY&end_date=MM/DD/YYYY, no key. NJPDES CSO permits report
  parameter 81381 'Duration of discharge' per outfall as a monthly total in days, counting "as a
  whole day for any calendar day when a discharge occurs" (permit Part IV.C.1.d); most permittees
  model it with a DEP-approved model rather than measure it (Part IV.A.1.c).
  The 25 NJPDES permits in research/nj/dischargers.json (21 CSO municipalities and authorities plus
  four treatment plants that hold CSO permits): ONE request per permit, a short sleep between them.
  Each response is kept with common.save_raw (data/raw/nj-echo-monthly/<stamp>.<permit>-81381.json; read back only
  on the cache's first run, below) and, compacted to the fields the records read, in the run-to-run cache
  data/build/nj-echo-monthly-cache.json (data/build is kept between cloud runs). A run reuses a permit's answer with
  the same start date until its renewal day (--refresh asks again): ECHO is asked about once a month per permit, every
  CACHE_DAYS (30) days, each permit on a day of its own (ingest/echo_pacing.py: a stable offset from the permit, so
  about one permit a day), not all on the first run of a month as before 2026-12-09. The raw copies the old rule kept
  (this month's or the last) are taken into the cache on its first run, each renewed on the first of its permit's days
  after the day it was fetched and not before that first run, so they too are asked over the following 30 days, never
  all at once. A permit with no cached answer for the start date (a permit added, a cache lost, a raw copy the
  takeover could not read) is first asked on a day of its own too: at most NEW_PER_DAY (3, the most permits one day of
  the 30 holds) a UTC day, in the order of research/nj/dischargers.json, the day's tally kept in the cache
  (first_asks); until it is asked it has nothing to read in its place, so it is failed for the run (not ok). One whose
  first request fails is asked again on the day's next run without taking another of the day's three. --refresh and a
  new start date (each a choice made for the run) still ask every permit at once.

Records
  One per permit + outfall + month (+ limit set, when an outfall has two monitoring lines in a
  month): event_type cso, status ended, started_at the first and ended_at the last day of the month,
  time_precision month, reported_at the DMR's ValueReceivedDate, volume_text 'N days with discharge'.
  History only: month-precision records never colour a water (build/status.py). Months reported
  with zero days or a NODI code (no discharge, conditional monitoring not required ...) are not
  records; they are counted in meta. Only CSO outfalls are kept: permit features listed in the NJDEP
  outfall layer (data/build/nj-cso-outfalls.json, ingest/nj_outfalls.py) or as CSO outfalls in the
  ECHO inventory (data/outfalls-mid-atlantic.json), and any outfall of a CSO-only permit (Paterson
  028, raw.outfall_note); a treatment plant's own outfalls (MCUA 007) and internal monitoring points
  are counted in meta and skipped. outfall_id is the ECHO feature number ('030'); the NJDEP id
  ('NJ0108880-030A') is in raw. Coordinates, outfall name, receiving water and water_slugs come from
  the NJDEP layer join, else the ECHO inventory row.

Lag and cadence
  DMRs reach ECHO weeks to months after the month (median days after month end: Gloucester City 2,
  Paterson 14, Jersey City MUA 24, Camden City 27, Newark 97). The default window starts 2024-01-01
  so late and revised reports are picked up.

Failures
  A permit whose request fails three times makes the run ok=False with the permit named, keeps its earlier answer
  (the records read it) and is asked again on the next run; the previous records stay (a first run with nothing to
  keep writes what it has, still ok=False). An HTTP 429 answer, or a 503 with a Retry-After, is waited out as it asks,
  at most 60 s a wait and 180 s a run (ingest/echo_pacing.py Throttle); past either the run asks nothing more and
  each permit due and not asked is failed (it keeps its earlier answer).

Run from pipeline/:  python -m ingest.nj_echo_monthly [--since 2024-01-01] [--refresh]
"""
from __future__ import annotations

import argparse
import calendar
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

import requests

import common
from common import http_get
from common import BUILD_DIR, DATA_DIR, HEADERS, RAW_DIR, ROOT, event, now_iso, read_json, save_raw, write_events, write_json
from common import error_text
from ingest import echo_pacing as P

SOURCE_ID = "nj-echo-monthly"
URL = "https://echodata.epa.gov/echo/eff_rest_services.get_effluent_chart"
PARAM = "81381"
AUTHORITY = ("EPA ECHO monthly discharge monitoring report (modeled or measured days per month, "
             "reported weeks to months later)")
DEFAULT_SINCE = "2024-01-01"
SLEEP_S = 1.5
CACHE_DAYS = 30                # each permit's answer is renewed every 30 days, on a day of its own (echo_pacing)
# permits with no cached answer first asked a UTC day: the most permits one day of the 30 holds ("three" in fetch_log)
NEW_PER_DAY = 3
CACHE_FILE = BUILD_DIR / "nj-echo-monthly-cache.json"
THROTTLE = P.Throttle()        # this run's waits on HTTP 429 and 503 answers (main resets it)
RAW_FIELDS = ("DMRValueId", "DMRValueNmbr", "DMRUnitDesc", "StatisticalBaseDesc", "ValueTypeDesc",
              "NODICode", "NODIDesc", "ValueReceivedDate", "DMRDueDate", "DaysLate", "VersionNmbr", "LimitSetScheduleId")


def permits() -> dict[str, dict]:
    out = {}
    for r in read_json(ROOT / "research/nj/dischargers.json", []) or []:
        if r.get("npdes_permit"):
            out[r["npdes_permit"]] = r
    return out


def compact(res: dict) -> dict:
    """The answer with only what the records read (the facility name, the start date and per outfall and parameter
    the DMR rows' RAW_FIELDS): the run-to-run cache (CACHE_FILE) stays small and holds no street address."""
    feats = []
    for f in res.get("PermFeatures") or []:
        pars = [{"ParameterCode": par.get("ParameterCode"), "ParameterDesc": par.get("ParameterDesc"),
                 "MonitoringLocationDesc": par.get("MonitoringLocationDesc"),
                 "DischargeMonitoringReports": [{k: row.get(k) for k in ("MonitoringPeriodEndDate", *RAW_FIELDS)}
                                                for row in par.get("DischargeMonitoringReports") or []]}
                for par in f.get("Parameters") or []]
        feats.append({"PermFeatureNmbr": f.get("PermFeatureNmbr"), "PermFeatureTypeDesc": f.get("PermFeatureTypeDesc"),
                      "Parameters": pars})
    return {"Message": res.get("Message"), "CWPName": res.get("CWPName"), "StartDate": res.get("StartDate"),
            "PermFeatures": feats}


def month_copies(since: date, today: date) -> dict[str, dict]:
    """The cache before 2026-12-09, as cache entries: per permit, the newest raw copy of this month or the last (UTC)
    with this start date (the old rule's cache; at a month's start the last month's copies are the ones it had just
    let go). No "spread" mark: renews_on spreads them."""
    out = {}
    last = (today.replace(day=1) - timedelta(days=1)).strftime("%Y%m")
    for p in sorted((RAW_DIR / SOURCE_ID).glob(f"*.*-{PARAM}.json"), reverse=True):
        stamp_, _, rest = p.name.partition(".")
        permit = rest[:-len(f"-{PARAM}.json")]
        if permit in out or stamp_[:6] not in (today.strftime("%Y%m"), last):
            continue
        try:
            fetched = datetime.strptime(stamp_[:8], "%Y%m%d").date()
            res = json.loads(p.read_text())["Results"]
        except (ValueError, KeyError, TypeError, OSError):
            continue
        if res.get("Message") == "Success" and res.get("StartDate") == since.strftime("%m/%d/%Y"):
            out[permit] = {"fetched": fetched.isoformat(), "since": since.isoformat(), "results": compact(res)}
    return out


def renews_on(e: dict, permit: str, spread_since: date) -> date | None:
    """The UTC day from which a permit's cached answer is asked again: the first of the permit's own days
    (echo_pacing, a cycle of CACHE_DAYS) after the day it was fetched; for a copy from before the spread (no "spread"
    mark), the first of them after that day and on or after spread_since, the cache's first run under the spread.
    None when unreadable."""
    try:
        fetched = date.fromisoformat(e["fetched"])
    except (KeyError, TypeError, ValueError):
        return None
    if e.get("spread"):
        return P.renew_on(permit, fetched, CACHE_DAYS)
    return P.renewal_day(permit, max(fetched + timedelta(days=1), spread_since), CACHE_DAYS)


def fetch(permit: str, since: date) -> tuple[dict | None, str]:
    params = {"output": "JSON", "p_id": permit, "parameter_code": PARAM,
              "start_date": since.strftime("%m/%d/%Y"), "end_date": date.today().strftime("%m/%d/%Y")}
    err = "not tried"
    for i in range(3):
        if THROTTLE.spent:
            return None, (f"failed ({err})" if i else f"failed (not asked: ECHO {THROTTLE.stop})")
        try:
            r = http_get(URL, get=requests.get, params=params, headers=HEADERS, timeout=120)
            r.raise_for_status()
            js = r.json()
            if (js.get("Results") or {}).get("Message") != "Success":
                raise ValueError(str(js)[:200])
            save_raw(SOURCE_ID, r.content, f"{permit}-{PARAM}.json")
            return js["Results"], "live"
        except (requests.RequestException, ValueError) as e:
            err = f"{error_text(e)}"
            # 3, 6, 9 s; after HTTP 429, or 503 with a Retry-After, what it asks, capped (echo_pacing.Throttle)
            THROTTLE.pause(e, i)
    return None, f"failed ({err})"


def month_bounds(period_end: str) -> tuple[str, str, str]:
    d = datetime.strptime(period_end, "%d-%b-%y").date()
    first = d.replace(day=1)
    last = d.replace(day=calendar.monthrange(d.year, d.month)[1])
    return first.isoformat(), last.isoformat(), first.strftime("%Y-%m")


def ddmon(s: str | None) -> str | None:
    try:
        return datetime.strptime(s, "%d-%b-%y").date().isoformat() if s else None
    except ValueError:
        return None


def num(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def outfall_tables() -> tuple[dict, dict]:
    """(permit, ECHO feature number) -> NJDEP layer row, and -> ECHO inventory row (CSO outfalls)."""
    nj = {}
    for o in (read_json(BUILD_DIR / "nj-cso-outfalls.json", {}) or {}).get("outfalls", []):
        if o.get("echo_outfall"):
            nj[(o["npdes_permit"], str(o["echo_outfall"]).upper())] = o
    echo = {}
    for o in (read_json(DATA_DIR / "outfalls-mid-atlantic.json", {}) or {}).get("outfalls", []):
        if str(o.get("npdes_permit", "")).startswith("NJ"):
            echo[(o["npdes_permit"], str(o["outfall"]).upper())] = o
    return nj, echo


def collect(results: dict[str, dict], nj: dict, echo: dict, stats: dict, disc: dict) -> tuple[dict, dict]:
    """(permit, feature, period end, limit set) -> chosen DMR row; and permit -> ECHO facility name."""
    cells: dict[tuple, dict] = {}
    names = {}
    for permit, res in results.items():
        names[permit] = res.get("CWPName")
        for f in res.get("PermFeatures") or []:
            feat = str(f.get("PermFeatureNmbr") or "").upper()
            for par in f.get("Parameters") or []:
                n = len(par.get("DischargeMonitoringReports") or [])
                if "internal" in (par.get("MonitoringLocationDesc") or "").lower():
                    stats["skipped_internal"][f"{permit}:{feat}"] += n
                    continue
                listed = (permit, feat) in nj or (permit, feat) in echo
                if not listed and (disc.get(permit) or {}).get("kind") != "cso":
                    # a treatment plant's own outfall (MCUA 007), not a CSO outfall
                    stats["skipped_not_cso_outfall"][f"{permit}:{feat} ({f.get('PermFeatureTypeDesc')})"] += n
                    continue
                if not listed:
                    stats["unlisted_outfalls_kept"][f"{permit}:{feat}"] += n
                for row in par.get("DischargeMonitoringReports") or []:
                    if not row.get("MonitoringPeriodEndDate"):
                        continue
                    key = (permit, feat, row["MonitoringPeriodEndDate"], row.get("LimitSetScheduleId"))
                    prev = cells.get(key)
                    if prev is None or (prev.get("DMRValueNmbr") in (None, "") and row.get("DMRValueNmbr") not in (None, "")):
                        cells[key] = dict(row, _location=par.get("MonitoringLocationDesc"), _code=par.get("ParameterCode"),
                                          _param=par.get("ParameterDesc"), _feature_type=f.get("PermFeatureTypeDesc"),
                                          _listed=listed)
    return cells, names


def latest_months(cells: dict) -> dict[str, dict]:
    """{"<permit>|<outfall>": {month, discharged, days, received_at}}: each outfall's latest month as the DMRs give it,
    zero-day and "no discharge" (NODI C) months included, which are no events (build/status.py: a newer month of no
    discharge clears an older monthly mark; review 2026-11-03 SOL P2-7). Other NODI codes and empty values say
    nothing and are left out."""
    out: dict[str, dict] = {}
    for (permit, feat, pend, _ls), row in cells.items():
        try:
            _s, _e, ym = month_bounds(pend)
        except ValueError:
            continue
        days = num(row.get("DMRValueNmbr"))
        if row.get("NODICode") or row.get("NODIDesc"):
            if str(row.get("NODICode") or "").upper() != "C":
                continue
            days = 0.0
        if days is None:
            continue
        k = f"{permit}|{feat}"
        cur = out.get(k)
        if cur is None or ym > cur["month"] or (ym == cur["month"] and days > (cur["days"] or 0)):
            out[k] = {"month": ym, "discharged": days > 0, "days": days, "received_at": ddmon(row.get("ValueReceivedDate"))}
    return dict(sorted(out.items()))


def build_records(cells: dict, names: dict, disc: dict, nj: dict, echo: dict, stats: dict) -> list[dict]:
    sets: dict[tuple, list] = defaultdict(list)
    for (permit, feat, pend, ls) in cells:
        if ls not in sets[(permit, feat, pend)]:
            sets[(permit, feat, pend)].append(ls)
    for k in sets:
        sets[k].sort(key=lambda x: str(x))
    records = []
    for (permit, feat, pend, ls), row in sorted(cells.items()):
        try:
            start, end, ym = month_bounds(pend)
        except ValueError:
            stats["unparsed_period"][f"{permit}:{feat}:{pend}"] += 1
            continue
        days = num(row.get("DMRValueNmbr"))
        if row.get("NODICode") or row.get("NODIDesc"):
            stats["nodi_months"][f"{permit}: {row.get('NODIDesc') or row.get('NODICode')}"] += 1
            continue
        if days is None:
            stats["no_value_months"][permit] += 1
            continue
        if days <= 0:
            stats["zero_day_months"][permit] += 1
            continue
        o, e = nj.get((permit, feat)), echo.get((permit, feat))
        same = sets[(permit, feat, pend)]
        srid = f"{permit}:{feat}:{ym}" + (f":{same.index(ls) + 1}" if len(same) > 1 else "")
        unit = row.get("DMRUnitDesc") or ""
        if unit == "d":
            vtext = f"{days:g} day{'s' if days != 1 else ''} with discharge in {ym} ({row.get('StatisticalBaseDesc') or 'monthly'})"
        else:
            vtext = f"{days:g} {unit} duration of discharge in {ym} ({row.get('StatisticalBaseDesc') or 'monthly'})"
        if o and o.get("water_slug"):
            slugs, how = [o["water_slug"]], o.get("water_match") or "outfall_registry"
        elif e and e.get("water_slug"):
            slugs, how = [e["water_slug"]], "outfall_registry"
        else:
            slugs, how = [], "none"
        lat = (o or {}).get("lat") if (o or {}).get("lat") is not None else (e or {}).get("lat")
        lon = (o or {}).get("lon") if (o or {}).get("lat") is not None else (e or {}).get("lon")
        d = disc.get(permit, {})
        raw = {"month": ym, "permit_feature": feat, "feature_type": row.get("_feature_type"),
               "monitoring_location": row.get("_location"), "parameter": row.get("_param"),
               "parameter_code": row.get("_code"),
               "dmr": {k: row.get(k) for k in RAW_FIELDS},
               "njdep_outfall_id": (o or {}).get("outfall_id"), "njdep_outfall_status": (o or {}).get("status"),
               "receiving_water_echo": (e or {}).get("receiving_water_echo"),
               "note": "monthly DMR total of days with a discharge (modeled or measured), not an individual event"}
        if not row.get("_listed"):
            raw["outfall_note"] = "outfall not in the NJDEP CSO layer or the ECHO CSO inventory; reported under a CSO permit"
        records.append(event(
            source_id=SOURCE_ID, source_record_id=srid, event_type="cso", status="ended",
            discharger_id=d.get("id"), discharger_name=d.get("name") or names.get(permit), npdes_permit=permit,
            outfall_id=feat, outfall_name=(o or {}).get("outfall_name") or (e or {}).get("outfall_name") or None,
            waterbody_text=(o or {}).get("receiving_water") or (e or {}).get("receiving_water_echo"),
            water_slugs=slugs, water_match=how, lat=lat, lon=lon,
            coord_source="outfall_layer" if lat is not None else None,
            started_at=start, ended_at=end, time_precision="month", reported_at=ddmon(row.get("ValueReceivedDate")),
            material="combined sewage and stormwater", volume_text=vtext, estimate_flag="unknown",
            authority=AUTHORITY, source_url=f"https://echo.epa.gov/effluent-charts#{permit}", raw=raw,
        ))
    records.sort(key=lambda r: (r["started_at"], r["event_id"]), reverse=True)
    return records


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", default=DEFAULT_SINCE)
    ap.add_argument("--refresh", action="store_true", help="ask every permit again (the cached answers ignored)")
    args = ap.parse_args(argv)
    since = date.fromisoformat(args.since)
    today = datetime.now(UTC).date()

    disc = permits()
    doc = read_json(CACHE_FILE, {}) or {}
    try:
        spread_since = date.fromisoformat(doc.get("spread_since") or "")
        answers = doc.get("answers") or {}
    except (TypeError, ValueError):
        # the cache's first run: the month's raw copies the old rule kept
        spread_since, answers = today, month_copies(since, today)
    results, fetch_log = {}, {}
    # the permits with no cached answer asked for the first time today (UTC): at most NEW_PER_DAY a day
    first_asks = doc.get("first_asks") if isinstance(doc.get("first_asks"), dict) else {}
    if first_asks.get("day") != today.isoformat() or not isinstance(first_asks.get("permits"), list):
        first_asks = {"day": today.isoformat(), "permits": []}
    # a damaged or hand-edited tally never lets more through: its permit ids once each, the first NEW_PER_DAY of them
    first_asks["permits"] = list(dict.fromkeys(p for p in first_asks["permits"] if isinstance(p, str)))[:NEW_PER_DAY]
    THROTTLE.reset()
    for permit in disc:
        held = answers.get(permit) or {}
        e = held if held.get("since") == since.isoformat() and held.get("results") else {}
        renew = renews_on(e, permit, spread_since) if e else None
        if renew is not None and today < renew and not args.refresh:
            results[permit] = e["results"]
            fetch_log[permit] = f"cache (fetched {e['fetched']}; renewed from {renew.isoformat()})"
            continue
        # no answer for this start date and none for another (a new start date asks every permit at once): first asked
        # on a day of its own, NEW_PER_DAY a day; one not asked yet has nothing to read in its place: failed
        if not e and not held.get("results") and not args.refresh:
            if permit not in first_asks["permits"] and len(first_asks["permits"]) >= NEW_PER_DAY:
                fetch_log[permit] = ("failed (not asked yet: permits with no cached answer are first asked three a "
                                     "day); no earlier answer")
                continue
            if not THROTTLE.spent and permit not in first_asks["permits"]:
                first_asks["permits"].append(permit)
        if not THROTTLE.spent and any(v == "live" for v in fetch_log.values()):
            time.sleep(SLEEP_S)
        res, how = fetch(permit, since)
        fetch_log[permit] = how
        if res is not None:
            answers[permit] = {"fetched": today.isoformat(), "since": since.isoformat(), "spread": True,
                               "results": compact(res)}
            results[permit] = answers[permit]["results"]
        elif e:
            results[permit] = e["results"]          # the earlier answer still counts; the run is not ok
    write_json(CACHE_FILE, {"source_id": SOURCE_ID, "about": "compact ECHO answers per permit (ingest/"
                            "nj_echo_monthly.py compact): the run-to-run cache; spread_since: the first run that "
                            "renewed answers on a day of their own; first_asks: the permits with no cached answer "
                            "asked on that UTC day (NEW_PER_DAY a day)", "spread_since": spread_since.isoformat(),
                            "first_asks": first_asks, "answers": dict(sorted(answers.items()))})

    if not results:
        write_events(SOURCE_ID, [], ok=False, error=f"all requests failed: {fetch_log}")
        print(f"{SOURCE_ID}: all requests failed", file=sys.stderr)
        return 1

    nj, echo = outfall_tables()
    stats = defaultdict(Counter)
    cells, names = collect(results, nj, echo, stats, disc)
    records = build_records(cells, names, disc, nj, echo, stats)
    per_permit = Counter(r["npdes_permit"] for r in records)
    meta = {"registry_ids": ["nj-echo-effluent-dmr-cso", "fed-echo-effluent-charts-rest"], "since": args.since,
            "parameter": f"{PARAM} Duration of discharge (days per month)", "permits": sorted(disc),
            "fetch": fetch_log, "records_per_permit": dict(per_permit),
            "permits_without_records": sorted(set(disc) - set(per_permit)),
            **{k: dict(v) for k, v in stats.items()},
            "cadence": ("asked every 30 days per permit, each on a day of its own (about one permit a day); DMRs "
                        "reach ECHO weeks to months after the month"),
            "latest_month_by_outfall": latest_months(cells),
            "history_only": "month precision: never colours a water"}
    failed = {k: v for k, v in fetch_log.items() if v.startswith("failed")}
    if failed:
        err = "requests failed: " + "; ".join(f"{k} {v}" for k, v in failed.items())
        path = common.EVENTS_DIR / f"{SOURCE_ID}.json"
        prev = read_json(path, {}) or {}
        if prev.get("records") or not records:
            write_events(SOURCE_ID, [], ok=False, error=err, meta=meta)
        else:
            write_json(path, {"source_id": SOURCE_ID, "fetched_at": now_iso(), "ok": False, "error": err,
                              "last_ok_at": None, "meta": meta, "count": len(records), "records": records})
        print(f"{SOURCE_ID}: run not ok ({err})", file=sys.stderr)
        return 1
    path = write_events(SOURCE_ID, records, meta=meta)
    print(f"{SOURCE_ID}: {len(records)} outfall-months from {len(per_permit)} permits -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
