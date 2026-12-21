"""The fourth category, farm (event type farm_release: a reported release of manure or other livestock waste). A farm
release behaves as a discharge where build/status.py RELEASE_TYPES is used (its assumed end, the reach gate, the river
point rule) and nowhere else: the rain caution, the sewage charts, the coverage grade, operator rows and permit
outlets stay sewage only. Its red window is its own stated window, never a state's sewage notice law; its caution is
data/rules.json yellow.by_event_type.farm_release, by animal. A complaint (farm.record_kind "complaint") is listed
with no colour and no trace. Run from pipeline/: python -m pytest tests/test_farm_release.py -q
"""
from __future__ import annotations

import copy
import csv as std_csv
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from build.redact import PublicRecords  # noqa: E402
from common import DATA_DIR, event  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, ev, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import FAR, _ma, point_reach, queued  # noqa: E402

D = timedelta(days=1)
REAL = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))
FARM_ENTRY = REAL["yellow"]["by_event_type"]["farm_release"]
RULES = copy.deepcopy(TEST_RULES)
RULES["yellow"]["by_event_type"]["farm_release"] = FARM_ENTRY
RULES["farm"] = REAL["farm"]


@pytest.fixture(autouse=True)
def _rules(monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)


def farm(rid="f", **kw):
    """A farm waste release on the Test River in Massachusetts (a state with a 48-hour sewage notice window)."""
    kw.setdefault("event_type", "farm_release")
    kw.setdefault("farm", {"record_kind": "agency_record", "animal": "cattle", "water_reached": "yes"})
    return ev(rid, **kw)


def colour(e, t, water=None):
    c, ivs = S.status_at(S.event_intervals(e, "MA", t, water=water), t)
    return c, [iv["rule"] for iv in ivs]


def run(records, reaches=None):
    w = world(tmp_events(records))
    w["reaches"] = dict(reaches or {})
    return S.build(now=NOW, write=False, state_outlines=_ma(), **w)


# ---------------------------------------------------------------- the record

def test_the_type_and_its_block_are_validated():
    e = farm(status="ended", started_at=iso(NOW - 3 * H), ended_at=iso(NOW - 2 * H),
             farm={"record_kind": "complaint", "animal": "not stated", "water_reached": "not stated",
                   "material_as_written": "Manure", "fish_kill": False})
    assert e["event_type"] == "farm_release" and e["farm"]["record_kind"] == "complaint"
    assert "farm" not in ev("plain")                                   # absent on every other record
    bare = event(source_id="ia-test", source_record_id="1", event_type="farm_release")
    assert "farm" not in bare                                          # the block is optional
    with pytest.raises(ValueError):                                    # absent, never null
        event(source_id="ia-test", source_record_id="1", event_type="farm_release", farm=None)
    for bad in ({"record_kind": "rumour"}, {"record_kind": "complaint", "animal": "goat"},
                {"record_kind": "complaint", "water_reached": "maybe"}, {"record_kind": "complaint", "colour": "red"},
                {"animal": "cattle"}, {"record_kind": "complaint", "fish_kill": "yes"},
                {"record_kind": "complaint", "cause_as_written": 3}, "manure"):
        with pytest.raises(ValueError):
            event(source_id="ia-test", source_record_id="1", event_type="farm_release", farm=bad)
    with pytest.raises(ValueError):
        event(source_id="ma-test", source_record_id="1", event_type="sso", farm={"record_kind": "agency_record"})


def test_the_category_label_and_type_sets():
    assert S.category_of("farm_release") == "farm" and S.CATEGORIES == ("sewage", "farm", "beach", "bloom")
    assert S.CATEGORY_LABEL["farm"] == "Farm waste" and S.TYPE_LABEL["farm_release"] == "Farm waste release"
    assert S.RELEASE_TYPES == S.DISCHARGE_TYPES | {"farm_release"}
    from build import rain_likely, rain_thresholds
    from export import coverage
    for sewer_only in (S.DISCHARGE_TYPES, S.PERMIT_OUTLET_TYPES, rain_likely.DISCHARGE_TYPES,
                       rain_thresholds.DISCHARGE_TYPES, coverage.SEWAGE):
        assert "farm_release" not in sewer_only
    assert S.LEGEND["F"] == "farm waste release reported, no sewage status (red)"
    assert S.LEGEND["W"] == "farm waste caution, no sewage status (yellow)"


# ---------------------------------------------------------------- red and yellow

def test_start_and_end_red_to_the_end_then_the_farm_caution_cited_by_animal():
    end = NOW - 10 * H
    e = farm(status="ended", started_at=iso(end - 5 * H), ended_at=iso(end))
    ivs = S.event_intervals(e, "MA", NOW)
    assert [iv["rule"] for iv in ivs] == ["discharge", "caution"]     # no 48-hour MA window after the end
    assert ivs[0]["label"] == "Release in progress" and ivs[0]["end"] == end and ivs[0]["category"] == "farm"
    assert ivs[1]["label"] == "Within our caution window after the release ended"
    assert ivs[1]["end"] == end + 72 * H
    assert ivs[1]["rule_applied"]["rule"] == "yellow.by_event_type.farm_release.by_animal.cattle"
    assert ivs[1]["rule_applied"]["source"] == FARM_ENTRY["source"]
    assert colour(e, NOW) == ("yellow", ["caution"])
    plain = ev("p", event_type="farm_release", status="ended", started_at=iso(end - 5 * H), ended_at=iso(end))
    assert S.yellow_rule_for(plain, None, RULES)["rule"] == "yellow.by_event_type.farm_release.by_animal.mixed"
    for animal in ("swine", "poultry", "mixed"):
        e2 = farm("a", farm={"record_kind": "agency_record", "animal": animal})
        y = S.yellow_rule_for(e2, None, RULES)
        assert y["rule"] == f"yellow.by_event_type.farm_release.by_animal.{animal}" and y["hours"] == 72
    unstated = farm("n", farm={"record_kind": "agency_record", "animal": "not stated"})
    assert S.yellow_rule_for(unstated, None, RULES)["rule"].endswith(".by_animal.mixed")
    no_table = copy.deepcopy(RULES)
    del no_table["yellow"]["by_event_type"]["farm_release"]["by_animal"]
    assert S.yellow_rule_for(e, None, no_table)["rule"] == "yellow.by_event_type.farm_release"


def test_a_lake_or_a_named_water_entry_still_wins():
    e = farm(status="ended", started_at=iso(NOW - 5 * H), ended_at=iso(NOW - 4 * H))
    lake = {"slug": "big-lake-ma", "kind": "lake"}
    y = S.yellow_rule_for(e, lake, RULES)
    assert y["rule"] == "yellow.by_water_kind.lake" and y["hours"] == 96


def test_red_never_takes_a_states_or_an_operators_sewage_window():
    e = farm(status="ended", started_at=iso(NOW - 5 * H), ended_at=iso(NOW - 4 * H), discharger_id="ma-x")
    rules = copy.deepcopy(RULES)
    rules["red"]["by_discharger"] = {"ma-x": {"hours": 24, "basis": "an operator's notice"}}
    r = S.red_rule_for(e, "MA", rules)
    assert r["rule"] == "red.none" and r["hours"] is None and r["rationale"] == S.FARM_RED_NONE
    assert S.red_rule_for({**e, "advice_window_hours": 48, "advice_window_basis": "stay out 48 hours"}, "MA",
                          rules)["rule"] == "red.event"
    sewer = ev("s", status="ended", started_at=iso(NOW - 5 * H), ended_at=iso(NOW - 4 * H))
    assert S.red_rule_for(sewer, "MA", rules)["rule"] == "red.by_state.MA"          # sewage unchanged


def test_ongoing_reads_release_ongoing():
    e = farm(status="ongoing", started_at=iso(NOW - 2 * H))
    ivs = S.event_intervals(e, "MA", NOW)
    assert ivs[0]["rule"] == "ongoing" and ivs[0]["label"] == "Release ongoing (no end reported yet)"


def test_unknown_status_no_end_yellow_14_days_unresolved_to_30_note_to_90_and_end_assumed():
    start = NOW - 40 * D
    e = farm(status="unknown", started_at=iso(start))
    assert colour(e, start + 13 * D) == ("yellow", ["no_end"])
    assert colour(e, start + 15 * D) == ("unresolved", ["unresolved"])
    assert colour(e, start + 31 * D) == ("grey", ["end_never_reported"])
    ivs = S.event_intervals(e, "MA", NOW)
    assert ivs[0]["label"] == "Release record with no status and no reported end"
    assert ivs[-1]["rule"] == "end_never_reported" and ivs[-1]["end"] == start + 90 * D
    assert S.end_assumed(e, NOW, RULES) == start + 30 * D
    assert S.end_assumed(farm("x", status="unknown", started_at=iso(NOW - 2 * D)), NOW, RULES) is None


def test_an_agencys_stay_out_advice_is_red_and_ages_out_at_14_days():
    start = NOW - 20 * D
    e = farm(status="advisory_active", started_at=iso(start), authority="Iowa DNR")
    assert colour(e, start + 13 * D) == ("red", ["advisory_active"])
    assert colour(e, start + 15 * D)[0] == "grey"
    ivs = S.event_intervals(e, "MA", NOW)
    assert ivs[0]["end"] == start + 14 * D and ivs[0]["category"] == "farm"


# ---------------------------------------------------------------- complaints, no water, text over a flag

def test_a_complaint_is_listed_with_no_colour_no_trace_and_is_counted():
    c = farm("c", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"],
             farm={"record_kind": "complaint", "animal": "swine", "water_reached": "yes"})
    pt = farm("cp", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], raw={"reached_water": True},
              farm={"record_kind": "complaint", "water_reached": "yes"}, **FAR)
    assert S.event_intervals(c, "MA", NOW) == []
    k, r = point_reach(pt["event_id"])
    st, hist = run([c, pt], {k: r})
    pl = st["placements"]["ma-test:c"]
    assert pl["unconfirmed_complaint"] == {"label": "complaint, not confirmed", "rule": "farm.complaints",
                                           "text": RULES["farm"]["complaints"]["text"], "source": "data/rules.json"}
    assert st["counts"]["unconfirmed_complaint"] == 2
    w = st["waters"]["other-pond-ma"]
    assert w["status"] == "grey" and "ma-test:c" in w["events"] and w["status_by_category"]["farm"] == "grey"
    assert set(hist["waters"]["other-pond-ma"]) == {"g"}
    assert "reach" not in st["placements"]["ma-test:cp"] and st["needs_reach"] == [] and k not in st["reaches"]


def test_a_report_that_says_no_water_was_reached_is_listed_and_colours_nothing():
    e = farm("nw", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
             raw={"reached_water": False, "_no_water_reason": "the report says no surface waters were impacted"},
             farm={"record_kind": "agency_record", "water_reached": "no",
                   "water_reached_words": "No tile intakes or surface waters impacted."}, **FAR)
    k, r = point_reach(e["event_id"])
    st, _ = run([e], {k: r})
    pl = st["placements"][e["event_id"]]
    assert pl["no_receiving_water"] == "the report says no surface waters were impacted"
    assert pl["water_slugs"] == [] and "reach" not in pl and k not in st["reaches"]
    assert e["event_id"] in st["no_receiving_water_events"]


def test_a_water_named_in_the_text_over_a_no_flag_takes_our_caution_only():
    e = farm("t", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"],
             raw={"reached_water": "text"})
    c, rules = colour(e, NOW)
    assert (c, rules) == ("yellow", ["text_caution"])


# ---------------------------------------------------------------- placement on a stretch

def test_a_point_is_traced_on_the_reached_or_near_basis_and_never_the_outlet_one():
    said = farm("a", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], raw={"reached_water": True}, **FAR)
    silent = farm("s", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], **FAR)
    st, _ = run([said, silent])
    q = queued(st)
    assert q["ma-test:a"]["basis"] == S.POINT_TRACE_REACHED and q["ma-test:s"]["basis"] == S.POINT_TRACE_NEAR
    near = farm("n", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], **FAR)
    k, r = point_reach(near["event_id"])                     # starts about 55 m from the point
    st, hist = run([near], {k: r})
    pl = st["placements"][near["event_id"]]
    assert pl["reach_basis"] == S.POINT_TRACE_NEAR and pl["water_slugs"] == ["test-river-ma"]
    assert pl["reach_basis_note"].endswith(S.POINT_TRACE_TAIL)       # "our estimate, not the report's"
    assert st["reaches"][k]["status"] == "red" and st["reaches"][k]["category"] == "farm"
    w = st["waters"]["test-river-ma"]
    assert w["status_by_category"] == {"sewage": "grey", "farm": "red", "beach": "grey", "bloom": "grey"}
    assert w["headline"] == {"category": "farm", "status": "red", "label": "Farm waste"}
    assert hist["reaches"][k][-1] == "F" and hist["waters"]["test-river-ma"][-1] == "F"
    active = [a for a in st["reach_events_active"] if a["event_id"] == near["event_id"]]
    assert active and active[0]["category"] == "farm"


def test_a_contained_or_recovered_release_is_never_traced():
    contained = farm("w", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
                     waterbody_text="contained on site", **FAR)
    recovered = farm("r", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], volume_gal=3000,
                     raw={"reached_water": True, "volume_recovered_gal": 3000}, **FAR)
    st, _ = run([contained, recovered])
    assert st["needs_reach"] == []


def test_a_release_on_a_river_is_coloured_on_its_reach_not_a_point():
    e = farm("riv", status="advisory_active", started_at=iso(NOW - 2 * H))
    assert S.advisory_on_river(e, {"kind": "river"}) is False
    assert S.advisory_on_river({**e, "event_type": "hab_advisory"}, {"kind": "river"}) is True


# ---------------------------------------------------------------- hour letters and precedence

def test_hour_letters_and_precedence():
    assert S.FARM_CHAR == {"red": "F", "yellow": "W", "unresolved": "W"}
    order = [S.precedence(c, s) for c, s in (("sewage", "red"), ("sewage", "yellow"), ("sewage", "unresolved"),
                                             ("farm", "red"), ("farm", "yellow"), ("beach", "red"),
                                             ("beach", "yellow"), ("bloom", "red"), ("sewage", "monthly"),
                                             ("sewage", "grey"))]
    assert order == sorted(order) and len(set(order)) == 10
    assert S.precedence("farm", "unresolved") == S.precedence("farm", "yellow")
    h0 = NOW - 4 * H

    def iv(cat, color, a, b):
        return {"category": cat, "color": color, "start": NOW - a * H, "end": NOW - b * H}
    strip = S.paint([iv("farm", "red", 4, 3), iv("farm", "yellow", 3, 2), iv("beach", "red", 4, 1),
                     iv("sewage", "yellow", 4, 3), iv("farm", "unresolved", 1, 0)], h0, NOW, 5)
    assert strip == "yWRWg"


# ---------------------------------------------------------------- export

def _render_farm_reach():
    from tests import sewage_reach_golden as G
    st = G.status()
    st["reaches"][G.CROSS]["category"] = "farm"
    st["reach_events_active"][0]["category"] = "farm"
    st["reach_events_active"][2]["category"] = "farm"
    return G, G.render(st, G.BY_EVENT, G.cached())


def test_reach_features_take_the_events_category_and_say_farm_waste():
    G, out = _render_farm_reach()
    feats = json.loads(out["reaches.geojson"])["features"]
    cross = [f["properties"] for f in feats if f["properties"]["reach"] == G.CROSS]
    assert cross and all(p["category"] == "farm" for p in cross)
    seg = next(p for p in cross if p["feature"] == "segment")
    assert seg["label"].startswith("If farm waste entered the river at outfall 001 at ")
    shore = [f["properties"] for f in feats if f["properties"]["reach"] == G.SHORE]
    assert all(p["category"] == "farm" for p in shore)
    assert "can carry farm waste either way" in next(p for p in shore if p["feature"] == "segment")["label"]
    slow = [f["properties"] for f in feats if f["properties"]["reach"] == G.SLOW]
    assert all(p["category"] == "sewage" for p in slow)
    paths = {f["id"]: f["properties"] for f in json.loads(out["reach-paths.geojson"])["features"]}
    assert paths[G.CROSS]["category"] == "farm" and paths[G.SLOW]["category"] == "sewage"


def test_the_public_record_keeps_the_block_and_the_slim_copy_keeps_two_keys():
    from export import build as X
    block = {"record_kind": "complaint", "animal": "cattle", "water_reached": "not stated",
             "material_as_written": "Liquid dairy manure", "facility_as_written": "Example Dairy LLC"}
    e = farm("pub", status="unknown", started_at=iso(NOW - 2 * H), farm=block)
    pl = {"water_slugs": ["test-river-ma"], "unconfirmed_complaint": S.complaint_mark(RULES)}
    rec = X.public_record(e, pl, PublicRecords())
    assert rec["category"] == "farm" and rec["farm"] == block
    assert rec["unconfirmed_complaint"]["label"] == "complaint, not confirmed"
    slim = X.slim_event(rec)
    assert slim["farm"] == {"record_kind": "complaint", "water_reached": "not stated"}
    assert slim["unconfirmed_complaint"]["label"] == "complaint, not confirmed"
    assert "farm" not in X.slim_event(X.public_record(ev("s", started_at=iso(NOW)), {}, PublicRecords()))


def test_csv_keeps_every_column_in_place_and_adds_the_farm_columns_at_the_end(tmp_path, monkeypatch):
    from export import csv as C
    farm_cols = ["farm_record_kind", "farm_material", "farm_animal", "farm_water_reached", "farm_quantity",
                 "farm_recovered", "farm_cause", "farm_facility", "farm_fish_kill"]
    assert C.COLUMNS[-len(farm_cols):] == farm_cols
    assert C.COLUMNS[-len(farm_cols) - 1] == "place_precision_m"
    monkeypatch.setattr(S, "_STATES", {"MA"})
    block = {"record_kind": "agency_record", "material_as_written": "Manure", "animal": "swine",
             "water_reached": "yes", "quantity_as_written": "3,000 gallons", "recovered_as_written": "2,500 gallons",
             "cause_as_written": "Hose failure", "facility_as_written": "Example Farms", "fish_kill": True}
    rows = []
    for rid, et, kw in (("1", "sso", {}), ("2", "farm_release", {"farm": block})):
        e = event(source_id="ma-test", source_record_id=rid, event_type=et, status="ended",
                  started_at="2026-10-20T10:00:00-04:00", water_slugs=[], **kw)
        e["fixture"] = False
        rows.append(e)
    C.write_csvs(rows, [], [], tmp_path / "csv", page_ids=set(), as_of="2026-11-03T12:00:00Z")
    with (tmp_path / "csv" / "all-reports-2026.csv").open(newline="", encoding="utf-8") as f:
        got = {r["record_id"]: r for r in std_csv.DictReader(f)}
    assert got["2"]["category"] == "farm"
    assert [got["2"][c] for c in farm_cols] == ["agency_record", "Manure", "swine", "yes", "3,000 gallons",
                                                "2,500 gallons", "Hose failure", "Example Farms", "true"]
    assert [got["1"][c] for c in farm_cols] == [""] * len(farm_cols)


# ---------------------------------------------------------------- sewage-only outputs stay sewage

def test_the_coverage_grade_is_unchanged_by_farm_records(monkeypatch):
    from tests import test_coverage as TC
    monkeypatch.setattr(S, "_STATES", {"MA", "NJ", "ME", "PA", "VA", "CT"})
    base = [TC.rec("ma-massdep", "1", "MA", TC.NOW - 2 * D, "minute", water_slugs=["test-river-ma"]),
            TC.rec("ma-massdep", "2", "MA", TC.NOW - 5 * D, "minute")]
    farms = [TC.rec("ma-farm", str(i), st, TC.NOW - i * D, "day", event_type="farm_release",
                    farm={"record_kind": "agency_record"}) for i, st in ((1, "MA"), (2, "CT"), (3, "VA"))]
    a, b = TC.build(base), TC.build(base + farms)
    assert a["states"] == b["states"] and a["waters"] == b["waters"]


def test_farm_releases_stay_out_of_the_sewage_and_advisory_charts():
    from types import SimpleNamespace
    from build import charts as C
    e = farm("ch", status="advisory_active", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"])
    data = SimpleNamespace(events=[e], superseded={}, duplicates={}, effective={}, dropped={},
                           origin=lambda x: ("MA", None), operator_short=lambda x: None, water_links=lambda x: [],
                           slugs=lambda x: ["other-pond-ma"], status={},
                           waters={"other-pond-ma": {"state": "MA", "kind": "pond", "area_km2": 0.5}})
    buckets, _, _ = C.gather(data)
    assert not any(b.events or b.advisories or b.totals for b in buckets.values())


def test_a_history_strip_reads_its_farm_records_back():
    from types import SimpleNamespace
    from build import charts as C
    start = datetime(2026, 8, 10, tzinfo=UTC)
    h = {"start": iso(start), "count": 4, "waters": {"w": "gFWg"},
         "intervals": {"w": [[iso(start + H), iso(start + 2 * H), "red", "discharge", "ma-test:f", "farm"],
                             [iso(start + 2 * H), iso(start + 3 * H), "yellow", "caution", "ma-test:f", "farm"]]}}
    assert C.strip_records(SimpleNamespace(history=h), "w")[0] == {"ma-test:f"}


# ---------------------------------------------------------------- the rules file

def test_the_rules_file_carries_the_farm_entries():
    assert FARM_ENTRY["hours"] == 72 and FARM_ENTRY["rationale"] and FARM_ENTRY["source"]
    assert set(FARM_ENTRY["by_animal"]) == {"cattle", "swine", "poultry", "mixed"}
    assert all(a["hours"] == 72 and a["rationale"] for a in FARM_ENTRY["by_animal"].values())
    f = REAL["farm"]
    assert set(f["exemption"]) >= {"text", "cite", "source"} and "33 U.S.C. 1362(14)" in f["exemption"]["text"]
    for k in ("complaints", "placement"):
        assert f[k]["text"] and f[k]["rationale"] and f[k]["source"]
    feet = int(round(S.POINT_TRACE_NEAR_M * 3.28084))
    assert f"{feet:,} feet ({S.POINT_TRACE_NEAR_M:,} m)" in f["placement"]["text"]


def test_a_research_trace_of_a_farm_release_becomes_a_farm_record():
    from build import fixtures as F
    assert F.map_type("manure spill") == "farm_release" and F.map_type("livestock waste") == "farm_release"
    assert F.map_type("cso (main Gorge outfall)") == "cso" and F.map_type("Farmington River cso") == "cso"
    r = {"event_id": "ia-1", "event_type": "manure spill", "started_at": "2026-10-09T08:00", "waterbody": "Bear Creek",
         "farm": {"record_kind": "agency_record", "animal": "swine", "water_reached": "yes"}}
    e = F.convert("ia", r, {}, "2026-10-10T00:00:00Z")
    assert e["event_type"] == "farm_release" and e["farm"]["animal"] == "swine" and e["status"] == "unknown"
    assert "farm" not in F.convert("ia", {**r, "event_type": "sso"}, {}, "2026-10-10T00:00:00Z")
