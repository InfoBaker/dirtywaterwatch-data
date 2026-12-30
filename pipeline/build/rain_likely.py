"""The "discharge likely; no report received" caution (docs/rain-likely.md), for build/status.py.

When rules.rain_likely.enabled is true: for each permittee with CSO outfalls, while the NOAA MRMS
radar 24-hour rainfall total at any of its outfall points is at or above the permittee's threshold
(build/rain_thresholds.py: the 10th percentile of the rainfall on its past discharge days, or the
published fallback), and no discharge notice from that permittee has started in the last 24 hours,
its modeled river reaches, the rivers they run along, and the lakes and ponds its outfalls discharge
to are yellow with the rule "rain_likely". The caution lasts until 48 hours after the 24-hour total
falls below the threshold (rules.rain_likely.tail_hours). Being yellow it never overrides red.

Inputs: data/build/rainfall.json and rainfall-history.json (ingest/rainfall.py) and
data/build/rain-thresholds.json. Everything here is pure except load_inputs().

Mid-Atlantic (2026-11-03): the radar reading covers New York, Pennsylvania, Maryland, Virginia and DC too (the
mid-Atlantic outfall registry), read as one MRMS grid an hour sampled at every outfall point (ingest/rainfall.py,
ingest/mrms_grid.py); their thresholds are the state's published rain trigger where one is documented
(rules.rain_likely.fallback.by_state), else the default. Every record names the product and how it was read
(rainfall_product, rainfall_read) and the threshold's source (threshold_source).

New Jersey (2026-11-03): the 15 New Jersey CSO permits on the permittees' shared site keep the site, not the radar;
New Jersey's other CSO permits (Camden City, Hoboken's Adams Street, Gloucester City, River Road, Camden County,
Trenton) are read by the radar like every other state's, at the site default threshold (New Jersey publishes no
rain trigger), and coverage names both methods. For the 15 New Jersey
CSO permits on the permittees' shared notification site (njcsonotifications.com, ingest/nj_cso_likely.py), the
site's own flag stands in for the radar total: an hour with the 1-hour or 4-hour rainfall over the permittee's
threshold on that site is "above", the same episodes, 48-hour tail, notice suppression and placement follow, and
the record cites the site (rain.basis "site_flag", source_id nj-cso-likely). Its history is
data/build/nj-cso-likely-history.json (one observation per hourly fetch). caution_coverage() says, per state,
whether and how the caution is computed (out/coverage.json rain_caution_states).

Levels from the operator's own history (2026-11-14, build/rain_history.py, data/rain-levels.json): when the levels file
is loaded (rain["levels"]), an operator with a usable history takes its amounts from it before its own published rule,
its state's rule or the default: the caution starts at caution_amount() and each episode is "likely" or "possible" by
its peak against the operator's "likely" amount; an operator whose entry is not usable goes to the fallback chain
(never to the 10th-percentile row) with the reason. Every rain record, episode and permit row then carries "level" and
an "evidence" record (the facts the public sentences are built from), and the labels follow the level. With no levels
file the output is what it was, byte for byte.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from common import activity_time, BUILD_DIR, DATA_DIR, load_outfall_registry, public_error, read_json, system_wide_advisory
from ingest.outfall_water_corrections import stated_off_water

RULE = "rain_likely"
# the site default where the state publishes no rain trigger of its own (owner, 2026-11-03: no other operator's
# permit is named; the methods page is its citation)
SITE_DEFAULT_TEXT = ("our default: 0.1 inch of rain in 24 hours at a combined sewer outfall, used where neither the "
                     "operator's overflow reports nor a published rain rule sets an amount")
SITE_DEFAULT_SOURCE = "Our methods page"
SITE_SOURCE_ID = "nj-cso-likely"
SITE_NAME = "the New Jersey CSO permittees' shared notification site (njcsonotifications.com)"
SITE_URL = "https://njcsonotifications.com/"
SITE_RAIN = "rainfall estimates on the permittees' shared site (Iowa Environmental Mesonet), 1-hour and 4-hour totals"
LABEL = "Discharge likely: heavy rain, no report received"
# Which amount set the caution (owner, 2026-11-04 evening): the operator's own discharge history ("operator"; New
# Jersey's shared site flags on each permittee's own threshold count as the operator's), a trigger the state
# publishes ("state"), or this site's default of 0.1 inch ("default"). The label follows it: where only the
# default applies the caution reads "Discharge possible", because at that amount no overflow followed on about
# half of past rainy days (rules.rain_likely.label_by_basis, fallback.default.cost_rationale). The colour, the
# rule id and the tail do not change.
TRIGGER_BASES = ("operator", "state", "default")
LABEL_POSSIBLE = "Discharge possible: heavy rain, no report received"
LABELS = {"operator": LABEL, "state": LABEL, "default": LABEL_POSSIBLE}
BASIS_OF_KIND = {"operator_history": "operator", "shared_site": "operator", "state": "state", "site_default": "default",
                 "operator_rule": "operator"}
# Levels from each operator's own overflow history (build/rain_history.py, data/rain-levels.json; method version 1,
# 2026-11-14). With a levels file loaded the label follows the level of the caution, not the basis of its amount: an
# episode is "likely" when its peak reaches the operator's own "likely" amount, else "possible"; an operator on a
# fallback keeps its basis's label (its own published rule and its state's rule "likely", the site default
# "possible"). trigger_basis keeps its three values so older readers still work. With no levels file nothing here
# changes a byte.
LEVELS = ("likely", "possible")
LEVEL_OF_BASIS = {"operator": "likely", "state": "likely", "default": "possible"}
EVIDENCE_BASIS = {"operator_history": "operator_history", "operator_rule": "operator_rule", "state": "state_rule",
                  "site_default": "site_default", "shared_site": "shared_site"}
NO_ENTRY = "no dated overflow report from this operator in a source we read"
HISTORY_FIELDS = ("usable", "why_not", "period", "record_from", "storms", "followed", "reports", "reports_with_no_storm",
                  "day_precision_reports", "bands", "lowest_reported", "possible_in", "likely_in", "quiet", "possible",
                  "likely", "left_out", "notes", "sources")
RAIN_RECORD_ID = "iem-iemre-mrms-daily"
RAIN_RECORD_NAME = "NOAA MRMS daily rainfall totals, from the Iowa Environmental Mesonet reanalysis point service"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")
SOURCE_ID = "noaa-mrms-qpe-imageserver"
QPF_SOURCE_ID = "nws-api-gridpoint-qpf"
RAINFALL_SOURCE = "NOAA MRMS radar-only rainfall estimate (1 km), 24-hour total"
PRODUCT = "NOAA MRMS radar-only quantitative precipitation estimate, 1 km, 24-hour total (conus_QPE_24H)"
MRMS_SERVICE = "https://mapservices.weather.noaa.gov/raster/rest/services/obs/mrms_qpe/ImageServer"
READ_TEXT = {"grid": "one radar grid an hour, sampled at each outfall", "point": "read hourly at each outfall point",
             "plant_point": "rainfall read at the treatment plant; the outfalls' own locations are not published"}
DISCHARGE_TYPES = {"cso", "sso", "bypass", "blended", "plant_bypass"}
WHOLE_WATER_KINDS = {"lake", "pond", "reservoir"}
RIVER_KINDS = {"river", "stream", "canal"}
DEFAULTS = {"tail_hours": 48, "notice_suppress_hours": 24, "rainfall_stale_hours": 3, "cadence_hours": 2}
H = timedelta(hours=1)
INSIDE_M = 30                  # an outfall this close to a lake (or in it) discharges to it


def parse_t(s) -> datetime | None:
    if not s:
        return None
    try:
        t = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        from build.status import LOCAL
        t = t.replace(tzinfo=LOCAL)
    return t.astimezone(UTC)


def iso(t: datetime | None) -> str | None:
    return t.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z") if t else None


def settings(rules: dict) -> dict:
    rl = (rules or {}).get(RULE) or {}
    return {**DEFAULTS, **{k: rl[k] for k in DEFAULTS if rl.get(k) is not None},
            "enabled": rl.get("enabled") is True, "doc": rl.get("doc"), "source": rl.get("source"),
            "label": rl.get("label") or LABEL, "labels": labels(rules)}


def labels(rules: dict) -> dict[str, str]:
    """The caution's label by trigger basis (rules.rain_likely.label_by_basis, else LABELS)."""
    rl = (rules or {}).get(RULE) or {}
    given = rl.get("label_by_basis") or {}
    base = rl.get("label") or LABEL
    return {b: given.get(b) or (LABEL_POSSIBLE if b == "default" else base) for b in TRIGGER_BASES}


def label_for(basis: str | None, rules_or_cfg: dict | None = None) -> str:
    """The label for one trigger basis; an unknown or missing basis reads as "likely" (the label it had before)."""
    cfg = rules_or_cfg or {}
    lab = cfg["labels"] if "labels" in cfg else labels(cfg)
    return lab.get(basis or "operator") or lab["operator"]


def labels_by_level(rules: dict) -> dict[str, str]:
    """The caution's label by level (rules.rain_likely.history.label_by_level, else the "likely" and "possible" labels
    of label_by_basis: the same two strings)."""
    rl = (rules or {}).get(RULE) or {}
    given = (rl.get("history") or {}).get("label_by_level") or {}
    lab = labels(rules)
    return {"likely": given.get("likely") or lab["operator"], "possible": given.get("possible") or lab["default"]}


def label_for_level(level: str | None, rules: dict | None = None) -> str:
    lab = labels_by_level(rules or {})
    return lab.get(level or "likely") or lab["likely"]


def strongest_level(levels) -> str | None:
    """"likely" when any of the levels is, else "possible" when any is given, else None."""
    got = {lv for lv in levels if lv}
    return next((lv for lv in LEVELS if lv in got), None)


def reason_rank(r: dict) -> tuple:
    """The order of several rain reasons on one water: by level when they carry one ("likely" first), then by the
    basis of the amount (TRIGGER_BASES); a reason with no level sorts by its basis alone, as before."""
    b = {x: n for n, x in enumerate(TRIGGER_BASES)}.get(r.get("trigger_basis"), len(TRIGGER_BASES))
    return (LEVELS.index(r["level"]) if r.get("level") in LEVELS else 0, b)


def basis_of(row: dict) -> str:
    """A permittee row's or rain record's trigger basis, worked out from its threshold fields when it carries none."""
    if row.get("trigger_basis") in TRIGGER_BASES:
        return row["trigger_basis"]
    if row.get("threshold_kind") in BASIS_OF_KIND:
        return BASIS_OF_KIND[row["threshold_kind"]]
    if row.get("threshold_basis") == "published":
        return "default" if str(row.get("threshold_rule") or "").endswith("fallback.default") else "state"
    return "operator"


def strongest_basis(bases) -> str | None:
    """The basis a water or state shows when several operators' cautions meet: an operator's own amount, else a
    state's, else the default (the label reads "likely" whenever any caution there rests on more than the default)."""
    got = {b for b in bases if b}
    return next((b for b in TRIGGER_BASES if b in got), None)


def enabled(rules: dict) -> bool:
    return settings(rules)["enabled"]


def load_inputs() -> dict:
    from build import rain_history
    return {"rainfall": read_json(BUILD_DIR / "rainfall.json") or {},
            "history": read_json(BUILD_DIR / "rainfall-history.json") or {},
            "thresholds": read_json(BUILD_DIR / "rain-thresholds.json") or {},
            "dischargers": discharger_index(), "site_flags": site_inputs(), "levels": rain_history.load_levels()}


def shared_site_permits(build_dir=None) -> set[str]:
    """The permits New Jersey's shared notification site flags (its latest snapshot and its history): their caution
    comes from the site; every other combined sewer permit, New Jersey's included, is read by the radar."""
    d = BUILD_DIR if build_dir is None else build_dir
    snap = read_json(d / "nj-cso-likely.json") or {}
    hist = read_json(d / "nj-cso-likely-history.json") or {}
    return {r.get("npdes_permit") for r in snap.get("permittees") or [] if r.get("npdes_permit")} \
        | set(hist.get("observations") or {})


def site_inputs() -> dict:
    """New Jersey's shared notification site: the latest snapshot, the history of its flags and the registry
    outfalls of its permits (every data/outfalls-*.json through common.load_outfall_registry; combined sewer
    outfalls only, closed ones left out)."""
    snap = read_json(BUILD_DIR / "nj-cso-likely.json") or {}
    hist = read_json(BUILD_DIR / "nj-cso-likely-history.json") or {}
    permits = {r.get("npdes_permit") for r in snap.get("permittees") or []} | set(hist.get("observations") or {})
    rows = load_outfall_registry(DATA_DIR) if permits else []
    outs = [{"permit": r["npdes_permit"], "outfall": r.get("outfall"), "water_slug": r.get("water_slug"),
             "water_match": r.get("match"), "distance_m": r.get("distance_m"), "lat": r.get("lat"), "lon": r.get("lon")}
            for r in rows if r.get("npdes_permit") in permits and cso_open(r)]
    return {"snapshot": snap, "history": hist, "outfalls": outs, "permits": sorted(p for p in permits if p)} \
        if (snap or hist) else {}


def cso_open(o: dict) -> bool:
    """A registry row the caution reads: a combined sewer outfall (outfall_kind "cso"; plant outfalls never drive
    it) that is not closed (outfall_status CLS) and not set apart from the caution (rain_caution false: a lake
    reversal gate, data/outfalls-il.json, which opens when the waterway rises, on its operator's decision)."""
    return (o.get("outfall_kind") or "cso") == "cso" and not str(o.get("outfall_status") or "").upper().startswith("CLS") \
        and o.get("rain_caution") is not False


def cso_counted(o: dict) -> bool:
    """An open combined sewer outfall as the counts read it: cso_open, and not a row that names another permit's row
    for the same outfall (same_outfall_as: one point listed under two permits, scripts/outfall_point_corrections.py),
    so a shared outfall is counted once. The caution itself reads cso_open: both permits' rows still drive it, so no
    water loses or gains a caution by the marking."""
    return cso_open(o) and not o.get("same_outfall_as")


def discharger_index() -> dict[str, dict]:
    """{npdes permit: {id, name}} from data/dischargers.json (the discharger pages)."""
    d = read_json(DATA_DIR / "dischargers.json") or {}
    rows = d.get("dischargers", d) if isinstance(d, dict) else d
    out = {}
    for r in rows if isinstance(rows, list) else []:
        for p in [r.get("npdes_permit")] + list(r.get("npdes_permits") or []):
            if p and r.get("id"):
                out.setdefault(p, {"id": r["id"], "name": r.get("name")})
    return out


def operator_rule(permit: str, rules: dict, when: datetime | None = None) -> dict | None:
    """The operator's own published rain trigger for this permit (rules.json rain_likely.fallback.by_permit: inches,
    tail_hours, months, basis, source; Northern Kentucky's SD1, wave 4), when it applies at `when` (its months, the
    season the operator alerts in; any time when no months are given or `when` is None); None otherwise."""
    r = ((((rules or {}).get(RULE) or {}).get("fallback") or {}).get("by_permit") or {}).get(permit)
    if not r or r.get("inches") is None:
        return None
    if when is not None and r.get("months") and not in_season(r, when):
        return None
    return r


def in_season(rule: dict, when: datetime) -> bool:
    """Whether `when` falls in the operator rule's months, read in the rule's own zone (time_zone; the outfalls' clock),
    never in UTC: 22:00 on 31 October in Kentucky is still October (review 2026-11-08 P2-3)."""
    from zoneinfo import ZoneInfo
    if not rule.get("months"):
        return True
    t = when if when.tzinfo else when.replace(tzinfo=UTC)
    return t.astimezone(ZoneInfo(rule.get("time_zone") or "America/New_York")).month in rule["months"]


def threshold_for(permit: str, state: str | None, thresholds: dict, rules: dict, when: datetime | None = None,
                  operator: bool = True) -> dict:
    """The permittee's own threshold from its reporting history (rain-thresholds.json basis "history"), else the
    published rule for its state (rules.json rain_likely.fallback.by_state), else the site default; the published
    rule is read from rules.json on every path, so a row of rain-thresholds.json built before a state's rule was
    written never carries the default into that state (owner, 2026-11-03). kind: operator_history, state or
    site_default. trigger_basis: operator, state or default (TRIGGER_BASES); a state's entry that applies this site's
    default amount rather than a trigger of its own says so with "trigger_basis": "default" (Maryland, the District)."""
    row = ((thresholds or {}).get("permits") or {}).get(permit) or {}
    own = operator_rule(permit, rules, when) if operator else None
    if own is not None:   # the operator's own published trigger (fallback.by_permit), in its season; it comes before
        # a history row too, so a rule the operator publishes is never replaced silently (review 2026-11-08 P3-5)
        return {"threshold_in": float(own["inches"]), "basis": "published",
                "rule": f"rain_likely.fallback.by_permit.{permit}", "text": own.get("basis"), "source": own.get("source"),
                "n_discharge_days": row.get("n_discharge_days"), "since": row.get("since"), "until": row.get("until"),
                "name": row.get("name"), "kind": "operator_rule", "trigger_basis": "operator",
                "tail_hours": own.get("tail_hours"), "months": own.get("months")}
    if row.get("threshold_in") is not None and row.get("basis") == "history":
        return {"threshold_in": float(row["threshold_in"]), "basis": row.get("basis"), "rule": row.get("rule"),
                "text": row.get("basis_text"), "source": row.get("source"), "n_discharge_days": row.get("n_discharge_days"),
                "since": row.get("since"), "until": row.get("until"), "name": row.get("name"), "kind": "operator_history",
                "trigger_basis": "operator"}
    fb = ((rules or {}).get(RULE) or {}).get("fallback") or {}
    r = (fb.get("by_state") or {}).get((state or "").upper())
    key = f"rain_likely.fallback.by_state.{(state or '').upper()}" if r else "rain_likely.fallback.default"
    r = r or fb.get("default") or {"inches": 0.1, "basis": SITE_DEFAULT_TEXT, "source": SITE_DEFAULT_SOURCE}
    kind = "state" if key.endswith(f".{(state or '').upper()}") and (state or "") else "site_default"
    basis = r.get("trigger_basis") if r.get("trigger_basis") in TRIGGER_BASES else BASIS_OF_KIND[kind]
    return {"threshold_in": r.get("inches"), "basis": "published", "rule": key, "text": r.get("basis"),
            "source": r.get("source"), "n_discharge_days": row.get("n_discharge_days"), "since": row.get("since"),
            "until": row.get("until"), "name": row.get("name"), "kind": kind, "trigger_basis": basis}


# ---------------------------------------------------------------- levels from the operator's own history

def history_usable(entry: dict | None) -> bool:
    return bool(entry) and entry.get("usable") is True and entry.get("possible_in") is not None


def fallback_amount(permit: str, state: str | None, rules: dict) -> float | None:
    """The amount the fallback chain would start the caution at (the operator's own published rule, its state's rule,
    else the site default; never a 10th-percentile row), the smallest over the operator rule's season and the rest of
    the year, so a history never starts the caution later than the fallback would at any time of year."""
    got = [threshold_for(permit, state, {}, rules, None, operator=False)["threshold_in"]]
    own = operator_rule(permit, rules)
    if own is not None:
        got.append(own["inches"])
    got = [float(x) for x in got if x is not None]
    return min(got) if got else None


def caution_amount(entry: dict, fallback_in: float | None, rules: dict) -> float:
    """The rain from which the caution shows (spec "Rules of the levels"): the operator's "possible" amount when that
    is the lowest step or the range below it is long and quiet (quiet.enough); otherwise the smaller of that amount and
    the fallback's, so a thin history never removes a caution the fallback shows."""
    from build import rain_history
    rungs = [float(x) for x in rain_history.settings(rules)["rungs_in"]]
    p_in = float(entry["possible_in"])
    if p_in <= rungs[0] + 1e-9 or (entry.get("quiet") or {}).get("enough") is True or fallback_in is None:
        return p_in
    return min(p_in, float(fallback_in))


def month_year(day: str | None) -> str | None:
    try:
        y, m = int(str(day)[:4]), int(str(day)[5:7])
        return f"{MONTHS[m - 1]} {y}"
    except (ValueError, IndexError, TypeError):
        return None


def inch(v) -> str:
    """0.25 inch, 1 inch, 1.5 inches."""
    return f"{float(v):g} inch" if float(v) <= 1 else f"{float(v):g} inches"


def history_threshold(permit: str, state: str | None, entry: dict, rules: dict) -> dict:
    """threshold_for's record for an operator with a usable history (data/rain-levels.json): the caution's amount, the
    "likely" amount and the facts they rest on. trigger_basis stays "operator" (older readers); kind operator_history."""
    fb = fallback_amount(permit, state, rules)
    caution = caution_amount(entry, fb, rules)
    period = entry.get("period") or [None, None]
    a, b = month_year(period[0]), month_year(period[1])
    text = (f"this operator's own overflow reports{f' from {a} to {b}' if a and b else ''}: the caution shows from "
            f"{inch(caution)} of rain in 24 hours")
    srcs = sorted({s.get("source_id") for s in entry.get("sources") or [] if s.get("source_id")})
    return {"threshold_in": caution, "basis": "history", "rule": f"{RULE}.history",
            "text": text, "source": "the operator's own overflow reports"
            + (f" ({', '.join(srcs)})" if srcs else "") + f"; {RAIN_RECORD_NAME}",
            "n_discharge_days": None, "since": period[0], "until": period[1], "name": entry.get("name"),
            "kind": "operator_history", "trigger_basis": "operator",
            "possible_in": float(entry["possible_in"]), "likely_in": entry.get("likely_in"), "fallback_in": fb}


def fallback_episodes(permit: str, state: str | None, rules: dict, values: list, start: datetime, now: datetime,
                      tail: float, stale_h: float) -> list[tuple[dict, dict]]:
    """The episodes the fallback chain alone would give (the operator's own published rule in its season, its state's
    rule or the site default; never a 10th-percentile row), each with the threshold record of its own start."""
    none = {"permits": {}}
    own = operator_rule(permit, rules)
    if own is not None and own.get("months"):
        t_own = threshold_for(permit, state, none, rules, None)
        t_def = threshold_for(permit, state, none, rules, None, operator=False)
        return [(ep, t_own) for ep in runs(values, start, float(t_own["threshold_in"]), now,
                                           float(t_own.get("tail_hours") or tail), stale_h) if in_season(own, ep["start"])] \
            + [(ep, t_def) for ep in runs(values, start, float(t_def["threshold_in"]), now, tail, stale_h)
               if not in_season(own, ep["start"])]
    t = threshold_for(permit, state, none, rules, now)
    if t["threshold_in"] is None:
        return []
    return [(ep, t) for ep in runs(values, start, float(t["threshold_in"]), now,
                                   float(t["tail_hours"]) if t.get("tail_hours") is not None else tail, stale_h)]


def _later(a: datetime | None, b: datetime | None) -> bool:
    """Whether end a is later than end b (None, an open end, is the latest)."""
    return b is not None and (a is None or a > b)


RULE_WORDS = {"operator_history": "the level from the operator's own overflow reports",
              "operator_rule": "the operator's own rule", "state_rule": "the state's rule",
              "site_default": "our default"}


def evidence_basis(thr: dict) -> str:
    """The evidence basis of a threshold record (spec section 2; a state entry applying this site's default amount,
    Maryland's or the District's, reads as the site default)."""
    basis = EVIDENCE_BASIS.get(thr.get("kind"), "site_default")
    return "site_default" if basis == "state_rule" and thr.get("trigger_basis") == "default" else basis


def union_episodes(hist_eps: list, fb_eps: list, thr: dict, site_tail: float = 48) -> list[tuple[dict, dict]]:
    """The history's episodes and the fallback's, merged where they touch: the covered time is their union. The
    episode's start, peak, last_above and dropped_at are the history threshold's (when a history episode is in the
    group); its end is the later one, cited by end_rule (the rule, amount, tail and times of the episode that ended
    later) with pieces_from (every contributing interval). The record stays the history's (thr), so the evidence and
    the level are the operator's own; its tail_hours and end_in are the end rule's. Pure."""
    tagged = sorted([(ep, t, True) for ep, t in hist_eps] + [(ep, t, False) for ep, t in fb_eps],
                    key=lambda x: (x[0]["start"], not x[2]))
    groups: list[list] = []
    for ep, t, h in tagged:
        if groups and any(m[0]["end"] is None for m in groups[-1]) or \
                (groups and ep["start"] <= max(m[0]["end"] for m in groups[-1])):
            groups[-1].append((ep, t, h))
        else:
            groups.append([(ep, t, h)])
    out = []
    for g in groups:
        hist = [m for m in g if m[2]] or g
        ender = g[0]
        for m in g[1:]:
            if _later(m[0]["end"], ender[0]["end"]) or (m[0]["end"] == ender[0]["end"] and m[2] and not ender[2]):
                ender = m
        h_last = max(hist, key=lambda m: (m[0]["end"] is None, m[0]["end"] or m[0]["start"]))
        top = max(g, key=lambda m: m[0]["peak"])
        ep = {"start": min(m[0]["start"] for m in g), "peak": top[0]["peak"], "peak_at": top[0]["peak_at"],
              "last_above": max(m[0]["last_above"] for m in hist), "dropped_at": h_last[0].get("dropped_at"),
              "end": ender[0]["end"]}
        if any(m[0].get("rainfall_stale") for m in g):
            ep["rainfall_stale"] = True
        e_ep, e_t, e_h = ender
        tail_e = e_t.get("tail_hours") if e_t.get("tail_hours") is not None else site_tail
        rec = {**thr, "tail_hours": tail_e, "end_in": e_t.get("threshold_in"),
               "end_rule": {"basis": evidence_basis(e_t), "threshold_in": e_t.get("threshold_in"),
                            "tail_hours": tail_e, "rule": e_t.get("rule"), "text": e_t.get("text"),
                            "source": e_t.get("source"), "last_above_at": iso(e_ep["last_above"]),
                            "dropped_below_at": iso(e_ep.get("dropped_at"))},
               "pieces_from": [{"basis": evidence_basis(t), "threshold_in": t.get("threshold_in"),
                                "tail_hours": t.get("tail_hours") if t.get("tail_hours") is not None else site_tail,
                                "rule": t.get("rule"), "from": iso(m["start"]),
                                "until": iso(m["end"])} for m, t, _ in g]}
        out.append((ep, rec))
    return out


def _cut(r: dict | None, keys=("lo", "hi", "storms", "followed")) -> dict | None:
    return {k: r.get(k) for k in keys} if isinstance(r, dict) else None


def episode_class(entry: dict, peak: float | None) -> dict | None:
    """The range an episode's peak falls in, with the operator's counts for it (spec section 2 "class")."""
    if peak is None or not history_usable(entry):
        return None
    l_in, p_in = entry.get("likely_in"), float(entry["possible_in"])
    if l_in is not None and peak >= float(l_in) - 1e-9:
        return {"kind": "likely", **(_cut(entry.get("likely")) or {})}
    if peak >= p_in - 1e-9:
        return {"kind": "possible", **(_cut(entry.get("possible") or entry.get("likely")) or {})}
    return {"kind": "below_lowest", **(_cut(entry.get("quiet")) or {})}


def level_of(thr: dict, peak: float | None) -> str:
    """An episode's level: by its peak against the operator's own "likely" amount on a history, else by the basis of
    the fallback amount (operator rule and state rule "likely", the site default "possible")."""
    if thr.get("kind") == "operator_history" and thr.get("possible_in") is not None:
        l_in = thr.get("likely_in")
        return "likely" if l_in is not None and peak is not None and peak >= float(l_in) - 1e-9 else "possible"
    return LEVEL_OF_BASIS.get(thr.get("trigger_basis"), "likely")


def evidence(thr: dict, entry: dict | None, levels: dict, level: str, cls: dict | None, why: str | None) -> dict:
    """The evidence record (spec section 2) for one permit row or episode."""
    hist = thr.get("kind") == "operator_history" and thr.get("possible_in") is not None
    e = entry or {}
    rr = (levels.get("rain_record") or {}).get("source_id") or RAIN_RECORD_ID
    return {"basis": evidence_basis(thr), "level": level,
            "caution_in": thr.get("threshold_in"), "likely_in": thr.get("likely_in") if hist else None,
            "class": cls, "period": e.get("period"), "lowest_reported": e.get("lowest_reported"),
            "quiet": _cut(e.get("quiet"), ("lo", "hi", "storms", "followed", "enough")) if hist else None,
            "notes": list(e.get("notes") or []), "why_no_history": None if hist else why,
            "rule_text": None if hist else thr.get("text"),
            "report_sources": sorted({s.get("source_id") for s in e.get("sources") or [] if s.get("source_id")}),
            "rain_record": rr, "method_version": e.get("method_version") or levels.get("method_version"),
            "computed": e.get("computed") or levels.get("today")}


def history_row(entry: dict | None) -> dict | None:
    return {k: entry.get(k) for k in HISTORY_FIELDS} if isinstance(entry, dict) else None


# ---------------------------------------------------------------- the rule in time

def runs(values: list, start: datetime, threshold: float, now: datetime, tail_hours: float = 48,
         stale_hours: float = 3) -> list[dict]:
    """Episodes from an hourly series of 24-hour totals (values[i] is the total for the 24 hours
    ending at start + i hours; None = no reading). An episode begins at the first hour at or above
    the threshold and ends tail_hours after the first later reading below it. A run still above at
    the latest reading is open (end None) while that reading is at most stale_hours old; with older
    readings it ends tail_hours after the last reading above (rainfall_stale). Episodes that touch
    are merged. Readings after now are ignored."""
    tail = timedelta(hours=tail_hours)
    out, cur, last_reading = [], None, None
    for i, v in enumerate(values or []):
        t = start + i * H
        if t > now:
            break
        if v is None:
            continue
        last_reading = t
        if v >= threshold:
            if cur is None:
                cur = {"start": t, "peak": v, "peak_at": t, "last_above": t}
            else:
                cur["last_above"] = t
                if v > cur["peak"]:
                    cur["peak"], cur["peak_at"] = v, t
        elif cur is not None:
            cur.update(dropped_at=t, end=t + tail)
            out.append(cur)
            cur = None
    if cur is not None:
        if last_reading is not None and now - last_reading <= timedelta(hours=stale_hours):
            cur.update(dropped_at=None, end=None)
        else:
            cur.update(dropped_at=None, end=cur["last_above"] + tail, rainfall_stale=True)
        out.append(cur)
    merged = []
    for r in out:
        if merged and (merged[-1]["end"] is None or r["start"] <= merged[-1]["end"]):
            m = merged[-1]
            if r["peak"] > m["peak"]:
                m["peak"], m["peak_at"] = r["peak"], r["peak_at"]
            m["last_above"] = max(m["last_above"], r["last_above"])
            m["dropped_at"], m["end"] = r.get("dropped_at"), r["end"]
            if r.get("rainfall_stale"):
                m["rainfall_stale"] = True
        else:
            merged.append(dict(r))
    return merged


def subtract(a: datetime, b: datetime | None, blocks: list[tuple[datetime, datetime]]) -> list[tuple]:
    """[a, b) (b None: open) minus the union of the blocks, as a list of (start, end) pieces."""
    pieces = [(a, b)]
    for s, e in sorted(blocks):
        nxt = []
        for x, y in pieces:
            if (y is not None and s >= y) or e <= x:
                nxt.append((x, y))
                continue
            if s > x:
                nxt.append((x, s))
            if y is None or e < y:
                nxt.append((e, y))
        pieces = nxt
    return [(x, y) for x, y in pieces if y is None or y > x]


def not_rain_driven(outfalls: list[dict] | None) -> set[tuple[str, str]]:
    """(permit, outfall id) of the registry rows set apart from the rain caution (rain_caution false: a lake reversal
    gate, data/outfalls-il.json), upper case."""
    return {(str(o.get("npdes_permit") or "").upper(), str(o.get("outfall") or "").strip().upper())
            for o in outfalls or [] if o.get("rain_caution") is False and o.get("npdes_permit")}


def discharge_starts(events: list[dict], skip: set[tuple[str, str]] | None = None) -> dict[str, list[tuple[datetime, str]]]:
    """{permit: [(start, event_id)]} for every discharge notice with a permit and a start (any
    source, any status; month and year records are not notices of a start). skip: (permit, outfall id) of structures
    outside the caution (not_rain_driven): a reversal at a lake gate, filed under a plant's permit, is no notice of
    the permit's sewer overflows and never holds back their caution (review 2026-11-06)."""
    out = defaultdict(list)
    skip = skip or set()
    for ev in events:
        if ev.get("time_precision") in ("month", "year") or not ev.get("npdes_permit"):
            continue
        if system_wide_advisory(ev):
            continue            # an advisory of the risk of overflows never holds back the caution (review 2026-11-08 P2-2)
        if (ev.get("raw") or {}).get("keeps_rain_caution") is True:
            continue            # an authority's advisory naming a water, not the outfalls that overflowed (Portland's
            #                     CSO advisories): it colours its outfalls' stretches and never switches the caution off
            #                     on the permit's other outfalls (Oregon go-live audit 2026-11-08 P1-1)
        if (str(ev["npdes_permit"]).upper(), str(ev.get("outfall_id") or "").strip().upper()) in skip:
            continue
        et = ev.get("event_type")
        if et not in DISCHARGE_TYPES and not (et == "unknown" and ev.get("status") == "ongoing"):
            continue
        t = parse_t(activity_time(ev))
        if t is not None:
            out[ev["npdes_permit"]].append((t, ev["event_id"]))
    return out


# ---------------------------------------------------------------- where it goes

def size_rule_whole(waters: dict, rules: dict) -> set[str]:
    """The lakes and reservoirs under the shoreline size rule (data/rules.json reach.shoreline.min_area_km2,
    build/shoreline.py size_entry), where an outfall with no stretch keeps the whole-water caution; empty while the
    rule is off."""
    from build import shoreline as SH
    shore = SH.rule(rules)
    if not SH.size_on(shore):
        return set()
    return {s for s, w in waters.items() if w.get("kind") in WHOLE_WATER_KINDS and SH.is_size_rule(w, shore)}


def targets(permit: str, waters: dict, outfalls: list[dict], rain_outfalls: list[dict], reaches: dict,
            reach_waters_fn, whole: set[str] | None = None) -> tuple[list[str], dict, dict, list[dict]]:
    """(reach keys, {water slug: placement tag}, {slug: reach keys}, set aside) for a permittee: its
    traced reaches and the rivers they run along ("reach"), the waters its outfalls discharge to:
    lakes, ponds and reservoirs whole (None), rivers with no traced reach ("unmodeled"), bays, sounds
    and outfalls already tidal ("tidal"). A lake, pond or reservoir is filled only when the outfall
    registry matched it by name (the receiving water the permit names agrees) or the outfall lies in
    it or at its shore (within INSIDE_M); a match by distance alone further off is set aside, since
    filling a whole lake is a strong claim. A registry row tied by the permit's statement alone whose point lies
    beyond the tie distance of the water (ingest.outfall_water_corrections.stated_off_water) is not read."""
    keys, tags, reach_of, aside = [], {}, defaultdict(set), []
    for key, r in sorted((reaches or {}).items()):
        if r.get("permit") != permit or r.get("cut_reason") == "no_trace":
            continue
        if r.get("model") == "shoreline" and r.get("outfall_kind") == "plant":
            continue        # a treatment plant's shoreline stretch: the permittee's CSO rain caution never reads it
        if r.get("rain_caution") is False:
            continue        # a lake reversal gate's stretch (data/outfalls-il.json): never rain-driven
        if r.get("segments"):
            keys.append(key)
            on = set(reach_waters_fn(r, waters))
            if r.get("water_slug") in waters:
                on.add(r["water_slug"])
            for s in on:
                tags[s] = "reach"
                reach_of[s].add(key)
        elif r.get("water_slug") in waters and r.get("cut_reason") in ("tidal_at_outfall", "lake_at_outfall"):
            tags.setdefault(r["water_slug"], "tidal")
    found = {}
    for o in outfalls or []:
        # a row tied by the permit's statement alone at a point away from the water is not read (Astra 2026-11-28)
        if o.get("npdes_permit") == permit and cso_open(o) and o.get("water_slug") and not stated_off_water(o):
            found.setdefault(o["water_slug"], []).append((o.get("outfall"), o.get("match"), o.get("distance_m")))
    for o in rain_outfalls or []:
        if o.get("water_slug"):
            found.setdefault(o["water_slug"], []).append((o.get("outfall"), o.get("water_match"), o.get("distance_m")))
    for s in sorted(found):
        if s in (whole or ()) and tags.get(s) == "reach":
            # a lake under the shoreline size rule: the stretches are drawn, and an outfall of the permit here that has
            # no stretch (no point, too far from the shore, no outline this run) keeps the whole-water caution, as
            # before the rule (build/status.py SHORE_WHOLE); the stretches stay this water's reaches too
            drawn = {str(r.get("outfall") or "").strip().upper() for r in (reaches or {}).values()
                     if r.get("permit") == permit and r.get("segments") and r.get("water_slug") == s}
            if any(str(o or "").strip().upper() not in drawn for o, _, _ in found[s]):
                tags[s] = None
            continue
        if s not in waters or s in tags:
            continue
        kind = waters[s].get("kind")
        if kind in RIVER_KINDS:
            tags[s] = "unmodeled"
        elif kind in ("bay", "sound"):
            tags[s] = "tidal"
        elif kind in WHOLE_WATER_KINDS and not any("name" in str(m or "") or m == "outfall_registry"
                                                   or (d is not None and d <= INSIDE_M) for _, m, d in found[s]):
            aside.append({"water_slug": s, "outfalls": sorted({str(o) for o, _, _ in found[s] if o}),
                          "reason": "outfall matched to this water by distance only; the permit names another water"})
        else:
            tags[s] = None
    return keys, tags, {k: sorted(v) for k, v in reach_of.items()}, aside


# ---------------------------------------------------------------- the intervals

def _point(key: str | None):
    try:
        lat, lon = (float(x) for x in str(key).split(","))
        return [lat, lon]
    except (TypeError, ValueError):
        return None


def compute(rain: dict, rules: dict, events: list[dict], now: datetime, h_start: datetime, waters: dict,
            outfalls: list[dict], reaches: dict, reach_waters_fn) -> tuple[dict, dict, dict]:
    """(intervals by water slug, intervals by reach key, the status.json "rain_likely" block).
    Each interval has the keys build.status gives an event's intervals, with event_id the episode
    id "rain_likely:<permit>:<start YYYYMMDDTHH>Z", rule "rain_likely" and a "rain" record for the
    page (the total, the threshold and its basis, the sources)."""
    cfg = settings(rules)
    whole = size_rule_whole(waters, rules)      # the shoreline size rule's lakes (none while it is off)
    rf = (rain or {}).get("rainfall") or {}
    hist = (rain or {}).get("history") or {}
    thresholds = (rain or {}).get("thresholds") or {}
    latest = rf.get("permits") or {}
    series = hist.get("permits") or {}
    start = parse_t(hist.get("start"))
    tail = float(cfg["tail_hours"])
    supp = timedelta(hours=float(cfg["notice_suppress_hours"]))
    starts = discharge_starts(events, not_rain_driven(outfalls))
    fetched = parse_t(rf.get("fetched_at"))
    valid = parse_t((rf.get("mrms") or {}).get("valid_time"))
    stale = valid is None or now - valid > timedelta(hours=float(cfg["rainfall_stale_hours"]) + 1)
    by_water, by_reach = defaultdict(list), defaultdict(list)
    block = {"enabled": True, "rule": RULE, "label": cfg["label"], "label_by_basis": cfg["labels"], "tail_hours": tail,
             "notice_suppress_hours": supp.total_seconds() / 3600, "rainfall_stale_hours": cfg["rainfall_stale_hours"],
             "rainfall": {"source_id": SOURCE_ID, "source": RAINFALL_SOURCE, "fetched_at": iso(fetched),
                          "valid_time": iso(valid), "ok": rf.get("ok"), "last_ok_at": rf.get("last_ok_at"),
                          "error": public_error(rf.get("error")), "stale": stale, "points": (rf.get("mrms") or {}).get("points"),
                          "read": (rf.get("mrms") or {}).get("read"), "product": PRODUCT,
                          "states": (rf.get("mrms") or {}).get("states"),
                          # the unit the service's values were read in (mm converted to inches) and the evidence
                          "units": {k: v for k, v in ((rf.get("mrms") or {}).get("units") or {}).items()
                                    if k in ("units_read", "basis", "evidence", "box_max", "determined_at", "conflict")}
                          or None},
             "forecast": {"source_id": QPF_SOURCE_ID, "window_hours": (rf.get("qpf") or {}).get("window_hours"),
                          "grids": (rf.get("qpf") or {}).get("grids")},
             "thresholds": {"built": thresholds.get("built"), "method": thresholds.get("method"),
                            "with_history": thresholds.get("with_history")},
             "permits": {}, "episodes": {}, "waters": {}, "problems": []}
    if not rf:
        block["problems"].append("no rainfall readings yet (data/build/rainfall.json missing)")
    site_permits = set(((rain or {}).get("site_flags") or {}).get("permits") or [])
    levels = (rain or {}).get("levels") if isinstance((rain or {}).get("levels"), dict) else None
    lv_permits = (levels or {}).get("permits") or {}
    if levels is not None:
        block["levels"] = {k: levels.get(k) for k in ("method_version", "built", "today", "method", "rain_record",
                                                      "counts", "crosscheck")}
        block["label_by_level"] = labels_by_level(rules)
        # the rationale the records cite: the method of the levels (rules.rain_likely.history.doc); with no levels
        # file the block's own doc stays, byte for byte
        hdoc = (((rules or {}).get(RULE) or {}).get("history") or {}).get("doc")
        if hdoc:
            cfg = {**cfg, "doc": hdoc}
    for permit in sorted(set(series) | set(latest)):
        if permit in site_permits:
            continue                    # its caution comes from the shared site (_site_flags), never twice
        if permit.startswith("sso:"):
            continue                    # a separate sewer operator's readings (build/rain_sso.py), never a permit here
        info = latest.get(permit) or {}
        state = info.get("state") or permit[:2]
        entry = lv_permits.get(permit) if levels is not None else None
        use_hist = history_usable(entry)
        # an entry that is not usable: the fallback chain, never the 10th-percentile row; no entry: as before
        thr_src = {"permits": {}} if entry is not None and not use_hist else thresholds
        why = None if use_hist else ((entry or {}).get("why_not") or NO_ENTRY)
        thr = history_threshold(permit, state, entry, rules) if use_hist else threshold_for(permit, state, thr_src,
                                                                                             rules, now)
        if thr["threshold_in"] is None:
            continue
        t_in = float(thr["threshold_in"])
        # the operator's own caution length where its published rule gives one (fallback.by_permit), else the site's
        tail_p = float(thr["tail_hours"]) if thr.get("tail_hours") is not None else tail
        dis = ((rain or {}).get("dischargers") or {}).get(permit) or {}
        name = dis.get("name") or thr.get("name") or info.get("name")
        keys, tags, reach_of, aside = targets(permit, waters, outfalls, info.get("outfalls") or [], reaches,
                                              reach_waters_fn, whole)
        stale_h = float(cfg["rainfall_stale_hours"])
        own = operator_rule(permit, rules)
        if use_hist:
            # the history's amounts all year; the tail is the site's, or the operator rule's own in its season when
            # that is longer
            own_tail = float(own["tail_hours"]) if own is not None and own.get("tail_hours") is not None else None
            if own_tail is not None and own_tail > tail and start:
                t_long = {**thr, "tail_hours": own_tail}
                eps = sorted([(ep, t_long) for ep in runs(series.get(permit) or [], start, t_in, now, own_tail, stale_h)
                              if in_season(own, ep["start"])]
                             + [(ep, thr) for ep in runs(series.get(permit) or [], start, t_in, now, tail, stale_h)
                                if not in_season(own, ep["start"])], key=lambda x: x[0]["start"])
            else:
                eps = [(ep, thr) for ep in runs(series.get(permit) or [], start, t_in, now, tail, stale_h)] \
                    if start else []
            if (entry.get("quiet") or {}).get("enough") is not True and start:
                # the safety guarantee (review 2026-11-14 P1-3): unless the record shows a long quiet range, every
                # hour the fallback alone would show carries the caution, with at least the fallback's own tail
                # (an operator rule's season can lengthen it); the history's evidence and level stay
                eps = union_episodes(eps, fallback_episodes(permit, state, rules, series.get(permit) or [], start, now,
                                                            tail, stale_h), thr, tail)
        elif own is not None and own.get("months") and start:
            # an operator rule with a season: each episode takes the rule of its own start, read in the outfalls'
            # clock (review 2026-11-08 P2-3), never the build's time: in season the operator's amount and hours, out
            # of season the state's rule or the default
            t_own = threshold_for(permit, state, thr_src, rules, None)
            t_def = threshold_for(permit, state, thr_src, rules, None, operator=False)
            eps = sorted([(ep, t_own) for ep in runs(series.get(permit) or [], start, float(t_own["threshold_in"]), now,
                                                     float(t_own.get("tail_hours") or tail), stale_h)
                          if in_season(own, ep["start"])]
                         + [(ep, t_def) for ep in runs(series.get(permit) or [], start, float(t_def["threshold_in"]),
                                                      now, tail, stale_h) if not in_season(own, ep["start"])],
                         key=lambda x: x[0]["start"])
        else:
            eps = [(ep, thr) for ep in runs(series.get(permit) or [], start, t_in, now, tail_p, stale_h)] if start else []
        blocks = [(s, s + supp) for s, _ in starts.get(permit, []) if s <= now]
        h24 = info.get("h24")
        qpf = info.get("qpf_24h_in")
        prow = {"name": name, "discharger_id": dis.get("id"), "state": state, "threshold_in": t_in, "threshold_basis": thr["basis"],
                "threshold_rule": thr["rule"], "threshold_text": thr["text"], "threshold_source": thr.get("source"),
                "threshold_kind": thr["kind"], "trigger_basis": thr["trigger_basis"],
                "label": label_for(thr["trigger_basis"], cfg),
                "n_discharge_days": thr["n_discharge_days"],
                "history_since": thr["since"], "history_until": thr["until"],
                "rain_24h_in": h24, "rain_6h_in": info.get("h6"), "rain_12h_in": info.get("h12"),
                "rain_48h_in": info.get("h48"), "valid_time": info.get("valid_time"),
                "rainfall_product": info.get("product") or PRODUCT if h24 is not None else None,
                "rainfall_read": info.get("read") if h24 is not None else None,
                "rainfall_read_text": READ_TEXT.get(info.get("read")) if h24 is not None else None,
                "point": _point(info.get("h24_point")), "qpf_24h_in": qpf, "qpf_update_time": info.get("qpf_update_time"),
                "rain_expected": qpf is not None and qpf >= t_in,
                "status": "no_reading" if h24 is None else "below", "episode": None, "suppressed_by": [],
                "waters": sorted(tags), "reaches": keys, **({"set_aside": aside} if aside else {})}
        row_level = row_class = row_thr = None
        for ep, thr_e in eps:
            t_e = float(thr_e["threshold_in"])
            tail_e = float(thr_e["tail_hours"]) if thr_e.get("tail_hours") is not None else tail
            eid = f"rain_likely:{permit}:{ep['start'].strftime('%Y%m%dT%H')}Z"
            ep_level = ep_class = None
            if levels is not None:
                ep_level = level_of(thr_e, round(ep["peak"], 2))
                ep_class = episode_class(entry, round(ep["peak"], 2)) if use_hist else None
            pieces = [(a, b) for a, b in subtract(ep["start"], ep["end"], blocks)
                      if (b is None or b > h_start) and a <= now]
            by_notice = sorted({e for s, e in starts.get(permit, []) if s <= now
                                and s + supp > ep["start"] and (ep["end"] is None or s < ep["end"])})
            in_now = ep["start"] <= now and (ep["end"] is None or ep["end"] > now)
            active = any(a <= now and (b is None or b > now) for a, b in pieces)
            if in_now:
                prow["episode"] = eid
                prow["status"] = "likely" if active else "suppressed"
                prow["suppressed_by"] = [] if active else by_notice
                row_level, row_class, row_thr = ep_level, ep_class, thr_e
            if not pieces and not in_now:
                continue
            rain_rec = {
                "permit": permit, "discharger_name": name, "discharger_id": dis.get("id"), "state": state,
                "threshold_in": t_e, "threshold_basis": thr_e["basis"], "threshold_rule": thr_e["rule"],
                "threshold_text": thr_e["text"], "threshold_source": thr_e.get("source"), "threshold_kind": thr_e["kind"],
                "trigger_basis": thr_e["trigger_basis"], "label": label_for(thr_e["trigger_basis"], cfg),
                "n_discharge_days": thr_e["n_discharge_days"],
                "history_since": thr_e["since"], "history_until": thr_e["until"],
                "peak_24h_in": round(ep["peak"], 2), "peak_at": iso(ep["peak_at"]),
                "above_from": iso(ep["start"]), "last_above_at": iso(ep["last_above"]),
                "dropped_below_at": iso(ep.get("dropped_at")), "until": iso(ep["end"]),
                "until_rule": (f"{tail_e:g} hours after the 24-hour total falls below {inch(thr_e['end_in'])}, "
                               f"{RULE_WORDS.get(thr_e['end_rule']['basis'], 'the rule applied')}"
                               if thr_e.get("end_rule") and thr_e.get("end_in") is not None
                               else f"{tail_e:g} hours after the 24-hour total falls below the threshold"),
                "rain_24h_in": h24, "valid_time": info.get("valid_time"), "point": _point(info.get("h24_point")),
                "qpf_24h_in": qpf, "qpf_update_time": info.get("qpf_update_time"),
                "rainfall_source": RAINFALL_SOURCE, "rainfall_source_id": SOURCE_ID,
                # the product and how it was read (one grid an hour sampled at the outfall, or identify there)
                "rainfall_product": info.get("product") or PRODUCT, "rainfall_read": info.get("read"),
                "rainfall_read_text": READ_TEXT.get(info.get("read")),
                "rainfall_service": MRMS_SERVICE,
                "rainfall_stale": bool(ep.get("rainfall_stale")) or stale,
                "suppressed_by": by_notice,
            }
            if levels is not None:      # the level the label follows, and the facts behind it (spec section 2)
                rain_rec["label"] = label_for_level(ep_level, rules)
                rain_rec["level"] = ep_level
                rain_rec["evidence"] = evidence(thr_e, entry, levels, ep_level, ep_class, why)
                if thr_e.get("end_rule"):   # the history's caution with the fallback's own episode: what set the end
                    rain_rec["end_rule"] = thr_e["end_rule"]
                    rain_rec["pieces_from"] = thr_e["pieces_from"]
            rule_applied = {"rule": RULE, "threshold_in": t_e, "threshold_basis": thr_e["basis"], "tail_hours": tail_e,
                            "trigger_basis": thr_e["trigger_basis"], "rationale": cfg["doc"], "source": cfg["source"],
                            # the amount is the history's (the start); the tail is the end rule's, cited here
                            **({"end_rule": {k: thr_e["end_rule"][k] for k in ("basis", "threshold_in", "tail_hours",
                                                                                 "rule")}}
                               if levels is not None and thr_e.get("end_rule") else {})}
            block["episodes"][eid] = {"permit": permit, "discharger_name": name, "discharger_id": dis.get("id"),
                                      "state": state, "trigger_basis": thr_e["trigger_basis"],
                                      **({"level": ep_level} if levels is not None else {}),
                                      "label": rain_rec["label"], "start": iso(ep["start"]),
                                      "end": iso(ep["end"]), "active": active, "in_effect": in_now,
                                      "pieces": [[iso(a), iso(b)] for a, b in pieces], "waters": sorted(tags),
                                      "reaches": keys, "rain": rain_rec}
            _emit(pieces, eid, ep, permit, rain_rec, rule_applied, cfg, tail_e, keys, tags, reach_of, by_water, by_reach,
                  SOURCE_ID, "NOAA MRMS radar estimate")
        if levels is not None:
            # outside an episode a history row reads "possible" (no caution now); a fallback row its basis's level
            # in an episode: the rule that episode's start took (review 2026-11-14 P2-7), never the build hour's
            if row_thr is not None:     # every caution field from the episode in effect (second pass P2-7)
                prow.update({"threshold_in": float(row_thr["threshold_in"]), "threshold_basis": row_thr["basis"],
                             "threshold_rule": row_thr["rule"], "threshold_text": row_thr["text"],
                             "threshold_source": row_thr.get("source"), "threshold_kind": row_thr["kind"],
                             "trigger_basis": row_thr["trigger_basis"]})
            lv = row_level or level_of(thr, None)
            prow["label"] = label_for_level(lv, rules)
            prow["level"] = lv
            prow["evidence"] = evidence(row_thr or thr, entry, levels, lv, row_class, why)
            prow["history"] = history_row(entry)
        block["permits"][permit] = prow
        for slug in tags:
            w = block["waters"].setdefault(slug, {"permits": [], "rain_24h_in": None, "qpf_24h_in": None,
                                                  "rain_expected": False, "likely": False, "sources": []})
            if SOURCE_ID not in w["sources"]:
                w["sources"].append(SOURCE_ID)
            w["permits"].append(permit)
            if h24 is not None:
                w["rain_24h_in"] = max(w["rain_24h_in"] or 0.0, h24)
            if qpf is not None:
                w["qpf_24h_in"] = max(w["qpf_24h_in"] or 0.0, qpf)
            w["rain_expected"] = w["rain_expected"] or prow["rain_expected"]
            w["likely"] = w["likely"] or prow["status"] == "likely"
    _site_flags((rain or {}).get("site_flags") or {}, cfg, now, h_start, waters, reaches, reach_waters_fn, starts, supp,
                tail, block, by_water, by_reach, levels, rules)
    # each water: the bases of its operators' amounts, and the one its caution reads by (the likely ones first)
    for w in block["waters"].values():
        rows = [block["permits"].get(p) or {} for p in w["permits"]]
        w["trigger_bases"] = sorted({r.get("trigger_basis") for r in rows if r.get("trigger_basis")},
                                    key=TRIGGER_BASES.index)
        w["trigger_basis"] = (strongest_basis(r.get("trigger_basis") for r in rows if r.get("status") == "likely")
                              or strongest_basis(w["trigger_bases"]))
        w["label"] = label_for(w["trigger_basis"], cfg)
        if levels is not None:      # "likely" when any of its operators' active episodes is likely
            w["level"] = "likely" if any(r.get("status") == "likely" and r.get("level") == "likely" for r in rows) \
                else "possible"
            w["label"] = label_for_level(w["level"], rules)
    aside = sum(len(p.get("set_aside") or []) for p in block["permits"].values())
    if aside:
        block["problems"].append(f"{aside} lake or pond placement(s) set aside: outfall matched by distance only "
                                 "(permits[].set_aside)")
    block["counts"] = {"permits": len(block["permits"]),
                       "likely_now": sum(1 for p in block["permits"].values() if p["status"] == "likely"),
                       "suppressed_now": sum(1 for p in block["permits"].values() if p["status"] == "suppressed"),
                       "rain_expected": sum(1 for p in block["permits"].values() if p["rain_expected"]),
                       "episodes": len(block["episodes"])}
    return dict(by_water), dict(by_reach), block


def _emit(pieces, eid, ep, permit, rain_rec, rule_applied, cfg, tail, keys, tags, reach_of, by_water, by_reach,
          source_id, authority):
    """The intervals of one episode's pieces on its reaches and waters."""
    for a, b in pieces:
        iv = {"start": a, "end": b, "color": "yellow", "rule": RULE, "label": rain_rec.get("label") or cfg["label"],
              "trigger_basis": rain_rec.get("trigger_basis"),
              **({"level": rain_rec["level"]} if rain_rec.get("level") else {}),
              "rule_applied": rule_applied, "event_id": eid, "source_id": source_id, "fixture": False,
              "event_type": None, "event_status": None, "authority": authority,
              "window_hours": tail, "window_basis": rain_rec["until_rule"], "red_rule": None,
              "yellow_rule": {"rule": RULE, "hours": tail, "rationale": cfg["doc"], "source": cfg["source"]},
              "started_at": iso(ep["start"]), "ended_at": None, "permit": permit, "rain": rain_rec}
        for key in keys:
            by_reach[key].append({**iv, "placement": "reach", "reach": key})
        for slug, tag in tags.items():
            on = (reach_of.get(slug) or []) if tag == "reach" else []
            by_water[slug].append({**iv, "placement": tag, "reach": on[0] if on else None,
                                   **({"reaches": list(on)} if on else {})})


def _hour(t: datetime) -> datetime:
    return t.replace(minute=0, second=0, microsecond=0)


def site_series(obs: list, now: datetime) -> tuple[datetime | None, list]:
    """(start, values): an hourly series from the site's observations ([fetched_at, exceeded, ...]): 1.0 for an
    hour with a reading over the threshold, 0.0 for one with only readings under it, None without a reading."""
    rows = [(parse_t(o[0]), o[1]) for o in obs or [] if o and parse_t(o[0]) is not None]
    rows = [(t, ex) for t, ex in rows if t <= now]
    if not rows:
        return None, []
    t0 = _hour(min(t for t, _ in rows))
    vals = [None] * (int((_hour(now) - t0) / H) + 1)
    for t, ex in rows:
        if ex is None:
            continue
        i = int((_hour(t) - t0) / H)
        vals[i] = max(vals[i] or 0.0, 1.0 if ex else 0.0)
    return t0, vals


def _site_flags(site: dict, cfg: dict, now, h_start, waters, reaches, reach_waters_fn, starts, supp, tail, block,
                by_water, by_reach, levels: dict | None = None, rules: dict | None = None) -> None:
    """New Jersey's shared notification site: its exceedance flag as the caution at its permits' outfalls. With a
    levels file the records carry level "likely" and evidence basis "shared_site" (the site's own thresholds stand)."""
    if not site:
        return
    whole = size_rule_whole(waters, rules or {})
    site_thr = {"kind": "shared_site", "trigger_basis": "operator", "threshold_in": None}
    snap, hist = site.get("snapshot") or {}, site.get("history") or {}
    rows = {r.get("npdes_permit"): r for r in snap.get("permittees") or [] if r.get("npdes_permit")}
    obs = hist.get("observations") or {}
    fetched = parse_t(snap.get("fetched_at"))
    last_ok = parse_t(snap.get("last_ok_at"))
    stale = last_ok is None or now - last_ok > timedelta(hours=float(cfg["rainfall_stale_hours"]) + 1) \
        or bool(snap.get("source_is_stale")) or bool(snap.get("source_is_historical"))
    block["site_flags"] = {"source_id": SITE_SOURCE_ID, "source": SITE_NAME, "url": SITE_URL, "rainfall": SITE_RAIN,
                           "fetched_at": iso(fetched), "ok": snap.get("ok"), "last_ok_at": iso(last_ok),
                           "error": public_error(snap.get("error")), "stale": stale, "disclaimer": snap.get("disclaimer"),
                           "permits": len(set(rows) | set(obs))}
    outs_by = defaultdict(list)
    for o in site.get("outfalls") or []:
        outs_by[o["permit"]].append(o)
    rule_applied = {"rule": RULE, "threshold_in": None, "threshold_basis": "site_flag", "tail_hours": tail,
                    "trigger_basis": "operator", "rationale": cfg["doc"], "source": cfg["source"]}
    for permit in sorted(set(rows) | set(obs)):
        row = rows.get(permit) or {}
        outs = [o for o in outs_by.get(permit, []) if o.get("water_slug")]
        keys, tags, reach_of, aside = targets(permit, waters, [], outs, reaches, reach_waters_fn, whole)
        t0, vals = site_series(obs.get(permit) or [], now)
        eps = runs(vals, t0, 0.5, now, tail, float(cfg["rainfall_stale_hours"])) if t0 else []
        blocks = [(st, st + supp) for st, _ in starts.get(permit, []) if st <= now]
        pt = next(([o["lat"], o["lon"]] for o in outs_by.get(permit, []) if o.get("lat") is not None), None)
        short_in = (row.get("short_window") or {}).get("total_in")
        long_in = (row.get("long_window") or {}).get("total_in")
        now_windows = [w for w, k in (("1-hour", "short_window"), ("4-hour", "long_window"))
                       if (row.get(k) or {}).get("exceeded")]
        name = row.get("name")
        prow = {"name": name, "discharger_id": row.get("discharger_id"), "state": "NJ", "threshold_in": None,
                "threshold_basis": "site_flag", "threshold_rule": "rain_likely.site_flag", "threshold_kind": "shared_site",
                "trigger_basis": "operator", "label": label_for("operator", cfg),
                "threshold_text": f"the permittee's own 1-hour or 4-hour rainfall threshold on {SITE_NAME}",
                "n_discharge_days": None, "history_since": None, "history_until": None,
                "rain_24h_in": None, "rain_1h_in": short_in, "rain_4h_in": long_in, "site_alert": row.get("alert_label"),
                # the site's own times are labels with no year: kept as labels; our fetch time apart (SOL P1-4)
                "valid_time": None, "observed_label": row.get("latest_observation_label"),
                "site_updated_label": snap.get("source_last_updated_label"), "site_fetched_at": iso(fetched),
                "flag_windows": now_windows, "point": pt, "qpf_24h_in": None, "rain_expected": False,
                "status": "no_reading" if row.get("exceeded") is None or stale else "below", "episode": None,
                "suppressed_by": [], "waters": sorted(tags), "reaches": keys, "source_id": SITE_SOURCE_ID,
                "source_url": SITE_URL, **({"set_aside": aside} if aside else {})}
        for ep in eps:
            eid = f"rain_likely:{permit}:{ep['start'].strftime('%Y%m%dT%H')}Z"
            pieces = [(a, b) for a, b in subtract(ep["start"], ep["end"], blocks) if (b is None or b > h_start) and a <= now]
            by_notice = sorted({e for st, e in starts.get(permit, []) if st <= now
                                and st + supp > ep["start"] and (ep["end"] is None or st < ep["end"])})
            in_now = ep["start"] <= now and (ep["end"] is None or ep["end"] > now)
            active = any(a <= now and (b is None or b > now) for a, b in pieces)
            if in_now:
                prow["episode"] = eid
                prow["status"] = "likely" if active else "suppressed"
                prow["suppressed_by"] = [] if active else by_notice
            if not pieces and not in_now:
                continue
            seen = [o for o in obs.get(permit) or [] if o and o[1]
                    and ep["start"] <= _hour(parse_t(o[0])) <= ep["last_above"]]
            wins = sorted({w for o in seen for w, i in (("1-hour", 4), ("4-hour", 5)) if len(o) > i and o[i]})
            peak1 = max((o[2] for o in seen if len(o) > 2 and o[2] is not None), default=None)
            peak4 = max((o[3] for o in seen if len(o) > 3 and o[3] is not None), default=None)
            labels = [o[6] for o in seen if len(o) > 6 and o[6]]
            rain_rec = {
                "permit": permit, "discharger_name": name, "discharger_id": row.get("discharger_id"), "state": "NJ",
                "basis": "site_flag", "site": SITE_NAME, "site_url": SITE_URL, "site_alert": row.get("alert_label"),
                # the citation is the shared site: which window it flagged and its own observation labels
                "citation": {"name": SITE_NAME, "url": SITE_URL, "rainfall": SITE_RAIN,
                             "statement": snap.get("disclaimer")},
                "flag_windows": wins, "observed_labels": [labels[0], labels[-1]] if labels else [],
                "site_fetched_at": [o[0] for o in seen][-1] if seen else None,
                "threshold_in": None, "threshold_basis": "site_flag", "threshold_rule": "rain_likely.site_flag",
                "threshold_kind": "shared_site", "trigger_basis": "operator", "label": prow["label"],
                "threshold_text": prow["threshold_text"], "n_discharge_days": None,
                "rain_1h_in": peak1, "rain_4h_in": peak4, "peak_24h_in": None, "peak_at": iso(ep["peak_at"]),
                "above_from": iso(ep["start"]), "last_above_at": iso(ep["last_above"]),
                "dropped_below_at": iso(ep.get("dropped_at")), "until": iso(ep["end"]),
                "until_rule": f"{tail:g} hours after the site's rainfall flag clears",
                "rain_24h_in": None, "valid_time": None, "point": pt, "qpf_24h_in": None,
                "rainfall_source": SITE_RAIN, "rainfall_source_id": SITE_SOURCE_ID,
                "rainfall_stale": bool(ep.get("rainfall_stale")) or stale, "suppressed_by": by_notice}
            if levels is not None:
                rain_rec["label"] = label_for_level("likely", rules)
                rain_rec["level"] = "likely"
                rain_rec["evidence"] = evidence({**site_thr, "text": prow["threshold_text"]},
                                                ((levels.get("permits") or {}).get(permit)), levels, "likely", None, None)
            block["episodes"][eid] = {"permit": permit, "discharger_name": name, "discharger_id": row.get("discharger_id"),
                                      "state": "NJ", "trigger_basis": "operator",
                                      **({"level": "likely"} if levels is not None else {}), "label": rain_rec["label"],
                                      "start": iso(ep["start"]), "end": iso(ep["end"]), "active": active,
                                      "in_effect": in_now, "pieces": [[iso(a), iso(b)] for a, b in pieces],
                                      "waters": sorted(tags), "reaches": keys, "rain": rain_rec}
            _emit(pieces, eid, ep, permit, rain_rec, rule_applied, cfg, tail, keys, tags, reach_of, by_water, by_reach,
                  SITE_SOURCE_ID, "New Jersey CSO permittees' shared notification site")
        if levels is not None:
            entry = (levels.get("permits") or {}).get(permit)
            prow["label"] = label_for_level("likely", rules)
            prow["level"] = "likely"
            prow["evidence"] = evidence({**site_thr, "text": prow["threshold_text"]}, entry, levels, "likely", None, None)
            prow["history"] = history_row(entry)
        block["permits"][permit] = prow
        for slug in tags:
            w = block["waters"].setdefault(slug, {"permits": [], "rain_24h_in": None, "qpf_24h_in": None,
                                                  "rain_expected": False, "likely": False, "sources": []})
            if SITE_SOURCE_ID not in w["sources"]:
                w["sources"].append(SITE_SOURCE_ID)
            w["permits"].append(permit)
            w["likely"] = w["likely"] or prow["status"] == "likely"


def caution_coverage(block: dict, cso_states=()) -> dict[str, dict]:
    """Per state, whether the "discharge likely" caution is computed there and how (out/coverage.json
    rain_caution_states): {covered, methods ("radar", "site_flag"), permits, cso_permits, waters, sources,
    sentence}. cso_states: the states with open combined sewer outfalls in the registries, or {state: their
    permits}; a state there with no permittee here is covered: false, and cso_permits counts its operators."""
    cso = cso_states if isinstance(cso_states, dict) else {st: set() for st in cso_states or ()}
    out: dict[str, dict] = {}
    on = bool(block and block.get("enabled"))
    radar_read = ((block or {}).get("rainfall") or {}).get("read")
    amounts: dict[str, set] = defaultdict(set)
    at_plant: dict[str, int] = defaultdict(int)       # operators whose rainfall is read at the treatment plant
    for permit, p in ((block or {}).get("permits") or {}).items():
        st = (p.get("state") or permit[:2]).upper()
        method = "site_flag" if p.get("threshold_basis") == "site_flag" else "radar"
        e = out.setdefault(st, {"covered": on, "methods": [], "permits": 0, "waters": set(), "sources": []})
        e["permits"] += 1
        e["waters"].update(p.get("waters") or [])
        if (p.get("evidence") or {}).get("basis") == "operator_history":
            e["history_permits"] = e.get("history_permits", 0) + 1     # levels from its own overflow reports
        b = basis_of(p)
        if b not in e.setdefault("trigger_bases", []):
            e["trigger_bases"].append(b)
        if method not in e["methods"]:
            e["methods"].append(method)
        src = SITE_SOURCE_ID if method == "site_flag" else SOURCE_ID
        if src not in e["sources"]:
            e["sources"].append(src)
        if method == "radar":                # (amount, whose): a state's published trigger or this site's default
            amounts[st].add((p.get("threshold_in"), "site_default" if p.get("trigger_basis") == "default"
                             else p.get("threshold_kind") or "state")
                            if p.get("threshold_basis") == "published" else None)
            how = p.get("rainfall_read") or radar_read
            if how == "plant_point":
                at_plant[st] += 1
            if how and how not in e.setdefault("rainfall_read", []):
                e["rainfall_read"].append(how)
    for st in cso:
        out.setdefault(str(st).upper(), {"covered": False, "methods": [], "permits": 0, "waters": set(), "sources": []})
    covered_permits = {permit for permit in ((block or {}).get("permits") or {})}
    names = {"radar": "NOAA radar rainfall at their outfalls, against each operator's own threshold (or a published "
                      "one)", "site_flag": f"the rainfall flags of {SITE_NAME}"}
    for st, e in out.items():
        e["waters"] = len(e["waters"])
        e["trigger_bases"] = sorted(e.get("trigger_bases") or [], key=TRIGGER_BASES.index)
        if "radar" in e["methods"]:
            reads = sorted(e.get("rainfall_read") or [])
            e["rainfall_read"] = reads
            at_outfalls = [r for r in reads if r != "plant_point"] or reads
            e["method"] = "NOAA MRMS radar rainfall: " + (READ_TEXT.get(at_outfalls[0], at_outfalls[0])
                                                           if len(at_outfalls) == 1 else "read hourly at each outfall")
            a = amounts.get(st) or set()
            if len(a) == 1 and None not in a:
                e["threshold_in"], e["threshold_kind"] = next(iter(a))
        listed = set(cso.get(st) or ())
        e["cso_permits"] = len(listed | {p for p in covered_permits if p[:2] == st}) if listed else None
        missing = len(listed - covered_permits) if listed else 0
        if e["covered"] and e["permits"]:
            parts = dict(names)
            if e.get("threshold_in") is not None:
                whose = ("our default amount" if e.get("threshold_kind") == "site_default"
                         else "the published amount")
                parts["radar"] = f"NOAA radar rainfall at their outfalls, against {whose} of {inch(e['threshold_in'])}"
            if e.get("history_permits"):
                parts["radar"] = ("NOAA radar rainfall at their outfalls, against amounts from each operator's own "
                                  "overflow reports where it has enough of them, else a published amount or our "
                                  "default")
            how = " and ".join(parts[m] for m in e["methods"])
            of = f" of the {e['cso_permits']}" if missing else ""
            bases = set(e["trigger_bases"])
            word = ('"discharge possible"' if bases == {"default"} else '"discharge likely" or "discharge possible"'
                    if "default" in bases or e.get("history_permits") else '"discharge likely"')
            e["sentence"] = (f"The {word} caution covers {e['permits']}{of} combined sewer operator"
                             f"{'' if e['permits'] == 1 and not missing else 's'} here, from {how}.")
            if at_plant.get(st):
                n = at_plant[st]
                e["sentence"] += (f" For {n} of them, rainfall is read at the treatment plant; the outfalls' own "
                                  f"locations are not published." if n > 1 else " For one of them, rainfall is read "
                                  "at the treatment plant; the outfalls' own locations are not published.")
            if missing:
                e["sentence"] += (f" For the other {missing}, we show no rain caution.")
        else:
            e["covered"] = False
            e["sentence"] = ("We show no rain caution here because we do not read rainfall at this state's "
                             "combined sewer outfalls.")
    separate_sewer_coverage(block, out)
    return dict(sorted(out.items()))


def separate_sewer_coverage(block: dict | None, out: dict[str, dict]) -> None:
    """The separate sewer operators the caution covers, per state (build/rain_sso.py), added to caution_coverage's
    rows only where the block carries them (the switch on)."""
    ss = (block or {}).get("separate_sewers") or {}
    per: dict[str, int] = defaultdict(int)
    for r in (ss.get("operators") or {}).values():
        per[str(r.get("state") or "").upper()] += 1
    for st, n in sorted(per.items()):
        e = out.setdefault(st, {"covered": False, "methods": [], "permits": 0, "waters": 0, "sources": [],
                                "sentence": None})
        who = "one separate sewer operator" if n == 1 else f"{n} separate sewer operators"
        line = (f"It also covers {who} whose own overflow reports show a strong link to rainfall, shown only where "
                "their past rain-driven reports were made.")
        e["separate_sewers"] = {"operators": n, "sentence": line}
        if e.get("covered") and e.get("permits"):
            e["sentence"] = f"{e['sentence']} {line}"
        else:
            e["sentence"] = (f"Our rain caution here covers only {who} whose own overflow reports show a strong link "
                             "to rainfall, shown where their past rain-driven reports were made; we read no rainfall "
                             "at combined sewer outfalls here.")


def site_health_file(rain: dict) -> dict | None:
    """The New Jersey site's snapshot header in the shape build.status.source_health reads."""
    snap = ((rain or {}).get("site_flags") or {}).get("snapshot") or {}
    if not snap:
        return None
    return {"source_id": SITE_SOURCE_ID, "ok": snap.get("ok"), "error": public_error(snap.get("error")),
            "fetched_at": snap.get("fetched_at"), "last_ok_at": snap.get("last_ok_at"), "fixture": False,
            "records": snap.get("count")}


def water_context(block: dict, slug: str) -> dict | None:
    """What a water page says about rain: the permittees discharging here, the radar total, the
    threshold, the forecast ("rain expected" when the next 24 hours' forecast reaches the threshold)."""
    w = (block.get("waters") or {}).get(slug)
    if not w:
        return None
    perms = [{"permit": p, **{k: (block["permits"].get(p) or {}).get(k) for k in
                              ("name", "threshold_in", "threshold_basis", "threshold_rule", "threshold_kind",
                               "trigger_basis", "rain_24h_in", "valid_time", "qpf_24h_in", "qpf_update_time",
                               "rain_expected", "status", "episode")},
              **({"level": (block["permits"].get(p) or {}).get("level")} if "level" in w else {})}
             for p in w["permits"]]
    return {"rain_24h_in": w["rain_24h_in"], "qpf_24h_in": w["qpf_24h_in"], "rain_expected": w["rain_expected"],
            "likely": w["likely"], "trigger_basis": w.get("trigger_basis"), "trigger_bases": w.get("trigger_bases") or [],
            **({"level": w["level"]} if "level" in w else {}),
            "label": w.get("label") or label_for(w.get("trigger_basis")), "valid_time": (block.get("rainfall") or {}).get("valid_time"),
            "rainfall_source": RAINFALL_SOURCE, "forecast_source": "NWS gridpoint forecast (api.weather.gov), next 24 hours",
            "rainfall_stale": (block.get("rainfall") or {}).get("stale"), "permits": perms}


def health_file(rain: dict) -> dict | None:
    """The rainfall file's header in the shape build.status.source_health reads."""
    rf = (rain or {}).get("rainfall") or {}
    if not rf:
        return None
    return {"source_id": SOURCE_ID, "ok": rf.get("ok"), "error": public_error(rf.get("error")), "fetched_at": rf.get("fetched_at"),
            "last_ok_at": rf.get("last_ok_at"), "fixture": False, "records": (rf.get("mrms") or {}).get("points")}


def _band(lo, hi) -> str:
    return f"{inch(lo)} or more" if hi is None else f"{float(lo):g} to {inch(hi)}"


def history_facts(ev: dict) -> str:
    """The reason line's facts for a caution from the operator's own history, compactly, in the public sentences'
    facts (spec section 3): " · its own reports, July 2022 to October 2026: an overflow after 159 of 188 storms of
    0.25 inch or more"."""
    period = ev.get("period") or [None, None]
    a, b = month_year(period[0]), month_year(period[1])
    when = f", {a} to {b}" if a and b else ""
    c = ev.get("class") or {}
    if c.get("storms") is None or c.get("lo") is None:
        return f" · caution from {inch(ev['caution_in'])}, from its own overflow reports{when}" \
            if ev.get("caution_in") is not None else ""
    rng = _band(c["lo"], c.get("hi"))
    if c.get("kind") == "below_lowest":
        out = (f" · its own reports{when}: none of {c['storms']} storms of {rng} followed by a reported overflow; "
               f"that record is too short to start the caution any higher")
    else:
        out = f" · its own reports{when}: an overflow after {c['followed']} of {c['storms']} storms of {rng}"
        low = ev.get("lowest_reported") or {}
        if c.get("kind") == "possible" and low.get("size_in") is not None and low.get("rounded_in") is not None \
                and float(low["size_in"]) > float(low["rounded_in"]) + 1e-9:
            out += f"; smallest storm followed {inch(low['size_in'])}, rounded down to {inch(low['rounded_in'])}"
    for n in ev.get("notes") or []:
        if n.get("what") == "reported_less_since" and n.get("after"):
            out += (f"; fewer reports since {n.get('year')} ({n['after'][0]} of {n['after'][1]} larger storms), whole "
                    f"record used")
    return out


def separate_facts(ev: dict) -> str:
    """The reason line's facts for a separate sewer caution (build/rain_sso.py): its own record and where it shows."""
    period = ev.get("period") or [None, None]
    a, b = month_year(period[0]), month_year(period[1])
    when = f", {a} to {b}" if a and b else ""
    out = ""
    if ev.get("storms") is not None and ev.get("followed") is not None:
        out = f" · its own reports{when}: an overflow after {ev['followed']} of {ev['storms']} storms"
    return out + " · a separate sewer: shown where its past rain-driven reports were made"


def short(iv: dict, where: str = "") -> str:
    r = iv.get("rain") or {}
    label = r.get("label") or iv.get("label") or label_for(r.get("trigger_basis") or iv.get("trigger_basis"))
    who = f" · {r['discharger_name']}" if r.get("discharger_name") else ""
    if r.get("basis") == "site_flag":
        wins = " or ".join(r.get("flag_windows") or []) or "1-hour or 4-hour"
        return f"{label}{who} · {wins} rainfall over the threshold on the permittees' shared notification site{where}"
    peak = r.get("peak_24h_in")
    thr = r.get("threshold_in")
    ev = r.get("evidence") or {}
    if ev.get("basis") == "separate_sewer_history":
        at = r.get("peak_at")
        amt = (f" · radar peak {peak:.2f} inch{'es' if peak > 1 else ''} in the 24 hours to "
               f"{str(at)[:16].replace('T', ' ')} UTC" if at else f" · radar peak {peak:.2f} inch{'es' if peak > 1 else ''} in 24 hours") \
            if peak is not None else ""
        return f"{label}{who}{amt}{separate_facts(ev)}{where}"
    if ev.get("basis") == "operator_history" and ev.get("why_no_history") is None:
        amt = f" · {peak:.2f} inch{'es' if peak > 1 else ''} in 24 hours (radar)" if peak is not None else ""
        return f"{label}{who}{amt}{history_facts(ev)}{where}"
    kind = " (our default)" if (r.get("trigger_basis") or iv.get("trigger_basis")) == "default" else ""
    rain = f" · {peak:.2f} in in 24 h (radar), threshold {thr:.2f} in{kind}" if peak is not None and thr is not None else ""
    return f"{label}{who}{rain}{where}"
