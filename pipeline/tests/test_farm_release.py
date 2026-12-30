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
    assert S.LEGEND["F"] == "farm waste release in progress or under an authority's advice, no sewage status (red)"
    assert S.LEGEND["W"] == "farm waste caution, no sewage status (yellow)"


# ---------------------------------------------------------------- red and yellow

def test_start_and_end_red_to_the_end_then_the_farm_caution_cited_by_animal():
    end = NOW - 10 * H
    e = farm(status="ended", started_at=iso(end - 5 * H), ended_at=iso(end))
    ivs = S.event_intervals(e, "MA", NOW)
    assert [iv["rule"] for iv in ivs] == ["discharge", "caution"]     # no 48-hour MA window after the end
    assert ivs[0]["label"] == "Release in progress" and ivs[0]["end"] == end and ivs[0]["category"] == "farm"
    assert ivs[1]["label"] == "Within our caution window after the release ended"
    assert ivs[1]["end"] == end + 30 * D
    assert ivs[1]["rule_applied"]["rule"] == "yellow.by_event_type.farm_release.by_animal.cattle"
    assert ivs[1]["rule_applied"]["source"] == FARM_ENTRY["source"]
    assert colour(e, NOW) == ("yellow", ["caution"])
    plain = ev("p", event_type="farm_release", status="ended", started_at=iso(end - 5 * H), ended_at=iso(end))
    assert S.yellow_rule_for(plain, None, RULES)["rule"] == "yellow.by_event_type.farm_release.by_animal.mixed"
    for animal in ("swine", "poultry", "mixed"):
        e2 = farm("a", farm={"record_kind": "agency_record", "animal": animal})
        y = S.yellow_rule_for(e2, None, RULES)
        assert y["rule"] == f"yellow.by_event_type.farm_release.by_animal.{animal}" and y["hours"] == 720
    unstated = farm("n", farm={"record_kind": "agency_record", "animal": "not stated"})
    assert S.yellow_rule_for(unstated, None, RULES)["rule"].endswith(".by_animal.mixed")
    no_table = copy.deepcopy(RULES)
    del no_table["yellow"]["by_event_type"]["farm_release"]["by_animal"]
    assert S.yellow_rule_for(e, None, no_table)["rule"] == "yellow.by_event_type.farm_release"


def test_a_release_with_a_reported_end_is_yellow_on_day_29_and_has_no_status_on_day_31():
    end = NOW - 40 * D
    e = farm("d30", status="ended", started_at=iso(end - 5 * H), ended_at=iso(end))
    assert colour(e, end + 29 * D) == ("yellow", ["caution"])
    assert colour(e, end + 31 * D)[1] == []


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


def test_the_text_over_a_flag_rule_never_applies_to_a_farm_record():
    with pytest.raises(ValueError):
        farm("t", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"],
             raw={"reached_water": "text"})
    with pytest.raises(ValueError):
        ev("t2", event_type="farm_release", raw={"reached_water": "text"})
    e = farm("t", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"])
    loaded = {**e, "raw": {**e["raw"], "reached_water": "text"}}      # a saved record that skipped event()
    assert S.text_over_flag(loaded) is False
    assert colour(loaded, NOW) == ("red", ["ongoing"])


# ---------------------------------------------------------------- placement on a stretch

UNSTATED = {"record_kind": "agency_record", "water_reached": "not stated"}


def test_a_point_is_traced_on_the_reached_or_near_basis_and_never_the_outlet_one():
    said = farm("a", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], **FAR)    # the block's yes alone
    assert said["raw"]["reached_water"] is True                                             # filled by event()
    silent = farm("s", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED,
                  waterbody_text="unnamed tributary of Bear Creek", **FAR)          # words are never read for farm
    assert "reached_water" not in silent["raw"]
    permit = farm("p", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED,
                  npdes_permit="MA0101613", **FAR)
    st, _ = run([said, silent, permit])
    q = queued(st)
    assert q["ma-test:a"]["basis"] == S.POINT_TRACE_REACHED and q["ma-test:s"]["basis"] == S.POINT_TRACE_NEAR
    assert q["ma-test:p"]["basis"] == S.POINT_TRACE_NEAR                                     # never the outlet basis
    k, r = point_reach(said["event_id"])
    st, _ = run([said], {k: r})
    note = st["placements"][said["event_id"]]["reach_basis_note"]
    assert S.FARM_REACHED in note and "discharge" not in note and "sewage" not in note
    near = farm("n", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED, **FAR)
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


def test_words_never_decide_a_farm_records_water_and_a_whole_recovery_is_never_traced():
    contained = farm("w", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
                     waterbody_text="contained on site", **FAR)                     # the source's answer is yes
    unsure = farm("u", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED,
                  waterbody_text="did not reach the creek", **FAR)
    recovered = farm("r", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], volume_gal=3000,
                     raw={"reached_water": True, "volume_recovered_gal": 3000}, **FAR)
    st, _ = run([contained, unsure, recovered])
    q = queued(st)
    assert q["ma-test:w"]["basis"] == S.POINT_TRACE_REACHED and q["ma-test:u"]["basis"] == S.POINT_TRACE_NEAR
    assert "ma-test:r" not in q
    assert not st["placements"]["ma-test:w"].get("no_receiving_water")
    assert not st["placements"]["ma-test:u"].get("no_receiving_water")


DRAIN = dict(UNSTATED, drain_entered_words="Manure entered intake")


def test_a_drain_entered_with_no_water_named_is_traced_on_the_sources_words():
    drain = farm("dr", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=DRAIN, **FAR)
    assert "reached_water" not in drain["raw"] and drain["farm"]["water_reached"] == "not stated"
    silent = farm("si", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED, **FAR)
    st, _ = run([drain, silent])
    q = queued(st)
    assert q["ma-test:dr"]["basis"] == S.POINT_TRACE_REACHED and q["ma-test:si"]["basis"] == S.POINT_TRACE_NEAR
    # drawn from its own point, with the source's words quoted and the stretch called ours
    k, r = point_reach(drain["event_id"])
    st, _ = run([drain], {k: r})
    pl = st["placements"][drain["event_id"]]
    assert pl["reach_basis"] == S.POINT_TRACE_REACHED and pl["water_slugs"] == ["test-river-ma"]
    assert pl["reach_basis_note"] == ('The report names no water on our map. The report says the waste entered a '
                                      'drain: "Manure entered intake". We drew the stretch downstream from the '
                                      "report's own location (our estimate, not the report's).")
    assert "discharge" not in pl["reach_basis_note"] and "sewage" not in pl["reach_basis_note"]
    # the far limit of the stated basis: 1.1 km from the point is drawn (a silent record is not), 2.8 km is not
    mid = farm("mid", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=DRAIN, **FAR)
    mid_silent = farm("mids", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED, **FAR)
    far = farm("far", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=DRAIN, **FAR)
    reaches = {}
    for e, start in ((mid, (-71.95, 42.07)), (mid_silent, (-71.95, 42.07)), (far, (-71.95, 42.0855))):
        k, r = point_reach(e["event_id"], start=start)
        reaches[k] = r
    st, _ = run([mid, mid_silent, far], reaches)
    assert st["placements"][mid["event_id"]]["reach_basis"] == S.POINT_TRACE_REACHED
    assert st["placements"][mid_silent["event_id"]]["point_trace_aside"].startswith("no stated basis")
    assert st["placements"][far["event_id"]]["point_trace_aside"] == \
        f"its stretch starts over {S.POINT_TRACE_FAR_M:,} m from its location"


def test_a_drain_entered_never_traces_a_no_a_whole_recovery_or_a_complaint():
    with pytest.raises(ValueError, match="a no is final"):              # the reader must not write it beside a no
        farm("no", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=dict(DRAIN, water_reached="no"))
    ok = farm("ok", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
              farm=dict(DRAIN, water_reached="yes"))
    assert ok["farm"]["drain_entered_words"] == "Manure entered intake"          # beside a yes it is accepted
    base = farm("nl", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED, **FAR)
    no = {**base, "event_id": "ma-test:nl", "farm": dict(DRAIN, water_reached="no"),       # a saved record that
          "raw": {**base["raw"], "reached_water": False}}                                # skipped event()
    recovered = farm("rv", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=DRAIN, volume_gal=3000,
                     raw={"volume_recovered_gal": 3000}, **FAR)
    complaint = farm("cm", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], **FAR,
                     farm=dict(DRAIN, record_kind="complaint"))
    reaches = dict(point_reach(e["event_id"]) for e in (no, recovered, complaint))
    st, _ = run([no, recovered, complaint], reaches)
    assert st["needs_reach"] == []
    for e in (no, recovered):
        assert st["placements"][e["event_id"]]["point_trace_aside"] == S.FARM_TRACE_DENIED
        assert "reach" not in st["placements"][e["event_id"]]
    assert "reach" not in st["placements"]["ma-test:cm"] and "point_trace_aside" not in st["placements"]["ma-test:cm"]
    assert S.farm_drain_entered(no) is None and S.farm_drain_entered(complaint) is None
    # a yes keeps its own answer as the basis
    assert S.source_says_water(ok) == S.FARM_REACHED and S.farm_drain_entered(ok) is None
    # a sewage record carrying the same words in a farm-shaped block is never read for them
    assert S.farm_drain_entered({"event_type": "sso", "farm": DRAIN}) is None


def test_the_two_answers_must_agree_and_event_fills_the_flag():
    for said, flag in (("no", True), ("yes", False), ("not stated", True), ("no", "text"), ("not stated", False)):
        with pytest.raises(ValueError):
            farm("x", farm={"record_kind": "agency_record", "water_reached": said}, raw={"reached_water": flag})
    assert farm("n", farm={"record_kind": "agency_record", "water_reached": "no"})["raw"]["reached_water"] is False
    assert "reached_water" not in farm("k", farm={"record_kind": "agency_record"})["raw"]


def test_a_named_water_follows_the_records_answer():
    on = dict(status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"])
    no = farm("no", farm={"record_kind": "agency_record", "water_reached": "no"}, **on)
    yes = farm("yes", waterbody_text="Other Pond; spill contained, all manure recovered", **on)
    unstated = farm("un", farm=UNSTATED, **on)
    st, hist = run([no])
    pl = st["placements"]["ma-test:no"]
    assert pl["no_receiving_water"] == S.FARM_NO_WATER and pl["water_slugs"] == []
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey" and "ma-test:no" in st["no_receiving_water_events"]
    for e in (yes, unstated):
        st, hist = run([e])
        assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "red", e["event_id"]
        assert hist["waters"]["other-pond-ma"][-1] == "F"


def test_a_cached_permit_or_outfall_trace_is_never_a_farm_records():
    e = farm("po", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["test-river-ma"],
             npdes_permit="MA0101613", outfall_id="001")
    outfall_reach = {"key": "MA0101613-001", "permit": "MA0101613", "outfall": "001", "segments": [{"coords": [[0, 0]]}]}
    index = {("MA0101613", S.oid_key("001")): outfall_reach}
    assert S.event_reaches(e, {"water_slugs": ["test-river-ma"]}, index) == []
    own = {"key": "pt-x", "segments": [{"coords": [[0, 0]]}]}
    index[("event", e["event_id"])] = own
    assert S.event_reaches(e, {"outfalls": [{"outfall": "001", "water_slug": "test-river-ma"}]}, index) == [(own, None)]
    sewer = {**e, "event_type": "sso"}
    assert S.event_reaches(sewer, {}, {("MA0101613", S.oid_key("001")): outfall_reach}) == [(outfall_reach, None)]


def test_a_record_with_no_farm_block_behaves_as_a_release_and_reads_its_flag():
    bare = ev("bare", event_type="farm_release", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], **FAR)
    flagged = ev("fl", event_type="farm_release", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
                 raw={"reached_water": True}, **FAR)
    assert S.farm_water(bare) == "not stated" and S.farm_water(flagged) == "yes"
    st, _ = run([bare, flagged])
    q = queued(st)
    assert q["ma-test:bare"]["basis"] == S.POINT_TRACE_NEAR and q["ma-test:fl"]["basis"] == S.POINT_TRACE_REACHED
    assert S.event_intervals(bare, "MA", NOW)[0]["label"] == "Release ongoing (no end reported yet)"
    assert "unconfirmed_complaint" not in st["placements"]["ma-test:bare"]


def test_an_unknown_animal_on_a_loaded_record_falls_to_mixed():
    loaded = {"event_type": "farm_release", "farm": {"record_kind": "agency_record", "animal": "goat"}}
    assert S.farm_animal(loaded) == "mixed"
    assert S.yellow_rule_for(loaded, None, RULES)["rule"] == "yellow.by_event_type.farm_release.by_animal.mixed"


def test_notes_on_a_farm_record_say_release():
    old = farm("old", status="unknown", started_at=iso(NOW - 40 * D), water_slugs=["other-pond-ma"])
    st, _ = run([old])
    note = st["placements"]["ma-test:old"]["note"]
    assert "we assume the release ended 30 days after it began" in note and "discharge" not in note
    sewer = ev("sw", status="unknown", started_at=iso(NOW - 40 * D), water_slugs=["other-pond-ma"])
    st, _ = run([sewer])
    assert "this site assumes the discharge ended 30 days" in st["placements"]["ma-test:sw"]["note"]


def test_no_assumed_end_for_a_complaint_or_an_agencys_advice():
    old = NOW - 40 * D
    complaint = farm("c", status="unknown", started_at=iso(old), farm={"record_kind": "complaint"})
    advice = farm("a", status="advisory_active", started_at=iso(old), source_updated_at=iso(NOW - D))
    assert S.end_assumed(complaint, NOW, RULES) is None and S.end_assumed(advice, NOW, RULES) is None
    assert colour(advice, NOW) == ("red", ["advisory_active"])          # reconfirmed yesterday: still red


def test_an_agencys_lifted_advice_ends_the_colour_at_the_lift_with_only_its_own_stated_window_after():
    end = NOW - 10 * H
    lifted = farm("l", status="advisory_lifted", started_at=iso(end - 20 * H), ended_at=iso(end))
    ivs = S.event_intervals(lifted, "MA", NOW)
    assert [iv["rule"] for iv in ivs] == ["advisory_active"] and ivs[0]["end"] == end
    windowed = farm("w", status="advisory_lifted", started_at=iso(end - 20 * H), ended_at=iso(end),
                    advice_window_hours=24, advice_window_basis="stay out 24 hours")
    ivs = S.event_intervals(windowed, "MA", NOW)
    assert [iv["rule"] for iv in ivs] == ["advisory_active", "authority_window"]
    assert ivs[1]["end"] == end + 24 * H
    assert colour(windowed, NOW) == ("red", ["authority_window"])
    standing = farm("s", status="advisory_active", started_at=iso(NOW - 2 * D))
    assert [iv["rule"] for iv in S.event_intervals(standing, "MA", NOW)] == ["advisory_active", "not_reconfirmed"]


def test_farm_records_belong_to_no_operator_row():
    from export import build as X
    from export import csv as C
    e = farm("op", status="ended", started_at=iso(NOW - 3 * H), ended_at=iso(NOW - 2 * H),
             discharger_id="ma-x", npdes_permit="MA0101613")
    sewer = ev("sw", discharger_id="ma-x", npdes_permit="MA0101613")
    dis = [{"id": "ma-x", "npdes_permit": "MA0101613"}]
    got = X.events_by_discharger(dis, [e, sewer])
    assert [x["event_id"] for x in got["ma-x"]] == ["ma-test:sw"]
    ctx = C._Context([], dis, {}, C.SiteLinks([], [], [], [], as_of=iso(NOW)))
    assert ctx.operators_of(e) == [] and ctx.operators_of(sewer) == ["ma-x"]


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
    label = next(p for p in shore if p["feature"] == "segment")["label"]
    assert label == ("Our estimate of the shore that farm waste from the reported location can reach on Lake "
                     "Michigan: up to 3.1 miles (5 km) each way. Wind and currents carry water along the shore in "
                     "either direction. We use the distance set for sewage outlets on large lakes and the ocean "
                     "shore. The stretch is a model of how the water moves.")
    stops = [p["label"] for p in shore if p["feature"] == "stop"]
    assert stops and all(x.startswith("Our estimated stretch stops here, 3.1 miles (5 km)") for x in stops)
    slow = [f["properties"] for f in feats if f["properties"]["reach"] == G.SLOW]
    assert all(p["category"] == "sewage" for p in slow)
    paths = {f["id"]: f["properties"] for f in json.loads(out["reach-paths.geojson"])["features"]}
    assert paths[G.CROSS]["category"] == "farm" and paths[G.SLOW]["category"] == "sewage"


def test_the_public_record_keeps_the_block_and_the_slim_copy_keeps_what_a_row_prints():
    from export import build as X
    block = {"record_kind": "complaint", "animal": "cattle", "water_reached": "not stated",
             "material_as_written": "Liquid dairy manure", "facility_as_written": "Example Dairy LLC"}
    e = farm("pub", status="unknown", started_at=iso(NOW - 2 * H), farm=block)
    pl = {"water_slugs": ["test-river-ma"], "unconfirmed_complaint": S.complaint_mark(RULES)}
    rec = X.public_record(e, pl, PublicRecords())
    assert rec["category"] == "farm" and rec["farm"] == block
    assert rec["unconfirmed_complaint"]["label"] == "complaint, not confirmed"
    slim = X.slim_event(rec)
    # the animal and its basis stay in the record's own file; a row prints the material, never the animal
    assert slim["farm"] == {"record_kind": "complaint", "water_reached": "not stated",
                            "material_as_written": "Liquid dairy manure", "facility_as_written": "Example Dairy LLC"}
    assert slim["unconfirmed_complaint"]["label"] == "complaint, not confirmed"
    assert "farm" not in X.slim_event(X.public_record(ev("s", started_at=iso(NOW)), {}, PublicRecords()))


# a release with every key a block may hold (invented words)
FULL_BLOCK = {"record_kind": "agency_record", "animal": "swine", "animal_basis": 'the material: "Liquid hog manure"',
              "water_reached": "yes", "water_reached_words": "Manure reached Example Creek",
              "material_as_written": "Liquid hog manure", "quantity_as_written": "<200 Gallons",
              "recovered_as_written": "About half", "cause_as_written": "Hose came loose",
              "facility_as_written": "Sample Pork Farm", "case_status_as_written": "Closed", "fish_kill": True}
ROW_KEYS = {"record_kind", "water_reached", "material_as_written", "quantity_as_written", "fish_kill",
            "facility_as_written"}


def test_the_slim_copy_keeps_the_quantity_as_written_and_the_fish_kill_and_no_more():
    from export import build as X
    rec = X.public_record(farm("row", started_at=iso(NOW - 2 * H), farm=dict(FULL_BLOCK)), {}, PublicRecords())
    slim = X.slim_event(rec)
    assert set(slim["farm"]) == ROW_KEYS
    assert slim["farm"]["quantity_as_written"] == "<200 Gallons" and slim["farm"]["fish_kill"] is True
    assert rec["farm"] == FULL_BLOCK                       # the record's own file keeps the whole block
    # a blank value is left out; a false fish kill is the source's answer and kept
    rec = X.public_record(farm("b", started_at=iso(NOW), farm={**FULL_BLOCK, "quantity_as_written": "",
                                                                  "fish_kill": False}), {}, PublicRecords())
    slim = X.slim_event(rec)
    assert "quantity_as_written" not in slim["farm"] and slim["farm"]["fish_kill"] is False


def test_the_slim_copy_carries_a_second_category_the_raw_gives_at_its_top_level():
    from export import build as X
    adv = ev("ks", event_type="beach_advisory", status="advisory_active", started_at=iso(NOW),
             raw={"_also_categories": ["farm"], "waters": ["Example Creek"]})
    rec = X.public_record(adv, {}, PublicRecords())
    assert rec["category"] == "beach" and rec["raw"]["_also_categories"] == ["farm"]
    slim = X.slim_event(rec)
    assert slim["also_categories"] == ["farm"] and "raw" not in slim
    # its own category, an unknown one or none: nothing added
    for also in (["beach"], ["weather"], [], None):
        e = ev("k2", event_type="beach_advisory", status="advisory_active", started_at=iso(NOW),
               raw={"_also_categories": also} if also is not None else {})
        assert "also_categories" not in X.slim_event(X.public_record(e, {}, PublicRecords()))
    # a bloom with bacteria (Wisconsin's beach reasons) keeps both, its own first
    both = ev("wi", event_type="beach_advisory", status="advisory_active", started_at=iso(NOW),
              raw={"_also_categories": ["bloom"]})
    assert X.slim_event(X.public_record(both, {}, PublicRecords()))["also_categories"] == ["bloom"]


def _removal(*entries):
    from export.removals import RemovalList
    return RemovalList([{"id": f"request-{i:03d}", "added": "2026-12-22", "scope": {}, **e}
                        for i, e in enumerate(entries, 1)])


@pytest.mark.parametrize("entry", [
    {"kind": "field", "match": "farm.quantity_as_written", "scope": {"event_id": "ma-test:rm"}},
    {"kind": "text", "match": "Sample Pork Farm", "scope": {"event_id": "ma-test:rm"}},
])
def test_a_removal_request_removes_the_slim_copys_new_keys_as_the_full_records(tmp_path, entry):
    """A field request on the quantity as written and a text request whose words stand in it: the short record in
    events.json loses them as the record's own file does, through the publish pass and its final check."""
    from export import build as X
    block = {**FULL_BLOCK, "quantity_as_written": "200 gallons behind Sample Pork Farm"}
    rec = X.public_record(farm("rm", started_at=iso(NOW), farm=block), {}, PublicRecords())
    assert rec["event_id"] == "ma-test:rm"
    slim = X.slim_event(rec)
    assert slim["farm"]["quantity_as_written"] == block["quantity_as_written"]
    p = _removal(entry)
    p.register([rec])
    (tmp_path / "events").mkdir()
    (tmp_path / "events.json").write_text(json.dumps({"events": [slim]}))
    (tmp_path / rec["file"]).write_text(json.dumps(rec))
    p.publish(tmp_path)
    p.enforce(tmp_path)
    short = json.loads((tmp_path / "events.json").read_text())["events"][0]
    full = json.loads((tmp_path / rec["file"]).read_text())
    for out in (short, full):
        assert out["event_id"] == "ma-test:rm"
        if entry["kind"] == "field":
            assert "quantity_as_written" not in out["farm"] and "200 gallons" not in json.dumps(out)
            assert out["farm"]["facility_as_written"] == "Sample Pork Farm"      # the request names one field
        else:
            assert "Sample Pork Farm" not in json.dumps(out)
            assert out["farm"]["quantity_as_written"] == "200 gallons behind [removed on request]"
            assert out["farm"]["facility_as_written"] == "[removed on request]"
    # the same request applied to the record alone (apply) gives the same short record
    assert p.apply(slim)["farm"] == short["farm"]


def test_csv_keeps_every_column_in_place_and_adds_the_farm_columns_at_the_end(tmp_path, monkeypatch):
    from export import csv as C
    farm_cols = ["farm_record_kind", "farm_material", "farm_animal", "farm_water_reached", "farm_quantity",
                 "farm_recovered", "farm_cause", "farm_facility", "farm_fish_kill", "farm_drain_entered",
                 "farm_case_status"]
    # the listed operation's two columns come after them (export/operation_links.py), then a complaint's own date,
    # then the operator's average per overflow (2026-12-30)
    avg = ["average_volume_gal", "average_volume_years", "average_volume_method"]
    assert C.COLUMNS[-3:] == avg
    cols = C.COLUMNS[:-3]
    assert cols[-len(farm_cols) - 4:-4] == farm_cols
    assert cols[-4:] == ["listed_operation_id", "listed_operation_number", "farm_complaint_date",
                         "farm_complaint_date_title"]
    assert cols[-len(farm_cols) - 5] == "place_precision_m"
    monkeypatch.setattr(S, "_STATES", {"MA"})
    block = {"record_kind": "agency_record", "material_as_written": "Manure", "animal": "swine",
             "water_reached": "yes", "quantity_as_written": "3,000 gallons", "recovered_as_written": "2,500 gallons",
             "cause_as_written": "Hose failure", "facility_as_written": "Example Farms", "fish_kill": True,
             "drain_entered_words": "Manure entered intake", "case_status_as_written": "Closed or Completed"}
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
                                                "2,500 gallons", "Hose failure", "Example Farms", "true",
                                                "Manure entered intake", "Closed or Completed"]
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
    month = farm("mo", status="ended", started_at="2026-07-01", time_precision="month", discharger_id="ma-x",
                 npdes_permit="MA0101613", water_slugs=["other-pond-ma"])
    year = farm("yr", status="ended", started_at="2025-01-01", time_precision="year", water_slugs=["other-pond-ma"])
    data = SimpleNamespace(events=[e, month, year], superseded={}, duplicates={}, effective={}, dropped={},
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
    assert FARM_ENTRY["hours"] == 720 and FARM_ENTRY["rationale"] and FARM_ENTRY["source"]
    assert set(FARM_ENTRY["by_animal"]) == {"cattle", "swine", "poultry", "mixed"}
    assert all(a["hours"] == 720 and a["rationale"] for a in FARM_ENTRY["by_animal"].values())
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


# ---------------------------------------------------------------- the second round

def test_an_ended_release_under_standing_advice_stays_red_then_takes_the_caution_left():
    start = NOW - 5 * D
    advice = farm("adv", status="advisory_active", started_at=iso(start), ended_at=iso(start + 3 * H),
                  source_updated_at=iso(NOW - D))
    ivs = S.event_intervals(advice, "MA", NOW)
    assert [iv["rule"] for iv in ivs] == ["advisory_active", "not_reconfirmed", "caution"]   # 30 days outlast it
    assert ivs[-1]["start"] == ivs[0]["end"] and ivs[-1]["end"] == start + 3 * H + 30 * D
    three_days = copy.deepcopy(RULES)
    three_days["yellow"]["by_event_type"]["farm_release"]["by_animal"]["cattle"]["hours"] = 72
    ivs = S._event_intervals(advice, "MA", NOW, None, three_days)
    assert [iv["rule"] for iv in ivs] == ["advisory_active", "not_reconfirmed"]   # 72 h after the end lies inside it
    assert ivs[0]["end"] == NOW - D + 14 * D and colour(advice, NOW) == ("red", ["advisory_active"])
    short = farm("sh", status="advisory_active", started_at=iso(NOW - 20 * D), ended_at=iso(NOW - 20 * D + 3 * H),
                 source_updated_at=iso(NOW - 20 * D + 12 * H))
    ivs = S._event_intervals(short, "MA", NOW - 20 * D, None, three_days)
    adv_end = NOW - 20 * D + 12 * H + 14 * D
    assert [iv["rule"] for iv in ivs][0] == "advisory_active" and ivs[0]["end"] == adv_end
    assert all(iv["rule"] != "caution" for iv in ivs)          # the release's 72 hours ended inside the advice
    late = farm("la", status="advisory_active", started_at=iso(NOW - 3 * D), ended_at=iso(NOW - 2 * D),
                source_updated_at=iso(NOW - 3 * D), raw={"_last_seen_in_source": iso(NOW - 3 * D)})
    rules = copy.deepcopy(RULES)
    rules["yellow"]["by_event_type"]["farm_release"]["by_animal"]["cattle"]["hours"] = 24 * 20
    ivs = S._event_intervals(late, "MA", NOW, None, rules)
    cau = [iv for iv in ivs if iv["rule"] == "caution"]
    assert len(cau) == 1 and cau[0]["start"] == NOW - 3 * D + 14 * D and cau[0]["end"] == NOW - 2 * D + 20 * D


def test_no_is_final_even_with_a_second_named_water():
    e = farm("no2", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"],
             farm={"record_kind": "agency_record", "water_reached": "no"}, raw={"_also_named_waters": ["Test River"]})
    st, hist = run([e])
    pl = st["placements"]["ma-test:no2"]
    assert pl["water_slugs"] == [] and "also_named_waters" not in pl and pl["no_receiving_water"] == S.FARM_NO_WATER
    assert set(hist["waters"].get("test-river-ma", "g")) == {"g"} and S.event_intervals(e, "MA", NOW) == []


def test_unknown_status_and_assumed_end_explanations_say_release():
    start = NOW - 40 * D
    ivs = S.event_intervals(farm("u", status="unknown", started_at=iso(start)), "MA", NOW)
    assert ivs[0]["rule_applied"]["rationale"] == ("A release record with unclear status shows caution for 14 days "
                                                    "after its report time. It then follows the rule for unconfirmed "
                                                    "records.")
    assert ivs[-1]["rule_applied"]["rationale"] == ("A report with no end is shown as unresolved for 30 days after it "
                                                     "began; after that we assume the release ended and the record says "
                                                     "the end was never reported.")
    real = copy.deepcopy(RULES)
    real["unresolved"] = REAL["unresolved"]
    sewer = S._event_intervals(ev("s", status="unknown", started_at=iso(start)), "MA", NOW, None, real)
    assert sewer[0]["rule_applied"]["rationale"] == REAL["unresolved"]["unknown_status_rationale"]
    assert sewer[-1]["rule_applied"]["rationale"] == REAL["unresolved"]["end_assumed_rationale"]


def test_a_named_water_rule_still_overrides_the_farm_entry():
    rules = copy.deepcopy(RULES)
    rules["yellow"]["by_water"]["other-pond-ma"] = {"hours": 120, "rationale": "a slow pond", "source": "s"}
    e = farm("bw", status="ended", started_at=iso(NOW - 5 * H), ended_at=iso(NOW - 4 * H))
    y = S.yellow_rule_for(e, {"slug": "other-pond-ma", "kind": "pond"}, rules)
    assert (y["rule"], y["hours"]) == ("yellow.by_water.other-pond-ma", 120)


def test_a_permit_alone_joins_no_operator_row():
    from export import build as X
    from export import csv as C
    e = farm("pp", status="ended", started_at=iso(NOW - 3 * H), ended_at=iso(NOW - 2 * H), npdes_permit="MA0101613")
    dis = [{"id": "ma-x", "npdes_permit": "MA0101613"}]
    assert X.events_by_discharger(dis, [e]) == {}
    assert C._Context([], dis, {}, C.SiteLinks([], [], [], [], as_of=iso(NOW))).operators_of(e) == []


def test_an_older_farm_record_moves_no_sewage_coverage_span():
    from types import SimpleNamespace
    from build import charts as C
    sewer = ev("s", status="ended", started_at="2026-06-01T10:00:00Z", ended_at="2026-06-01T12:00:00Z",
               discharger_id="ma-x")
    old = farm("o", source_id="ma-test", status="ended", started_at="2025-01-01T10:00:00Z",
               ended_at="2025-01-01T12:00:00Z", discharger_id="ma-x")
    data = SimpleNamespace(events=[sewer, old], files={"ma-test": {"last_ok_at": iso(NOW)}}, now=NOW)
    spans, per = C.source_spans(data)
    assert spans == {"ma-test": (datetime(2026, 6, 1, 10, tzinfo=UTC), NOW)}
    assert per == {("ma-test", "ma-x"): (datetime(2026, 6, 1, 10, tzinfo=UTC), NOW)}


def test_the_public_record_of_a_release_with_no_location_or_no_water():
    from export import build as X
    nowhere = farm("nl", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED)
    dry = farm("nw", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=["other-pond-ma"],
               farm={"record_kind": "agency_record", "water_reached": "no"})
    st, _ = run([nowhere, dry])
    a = X.public_record(nowhere, st["placements"]["ma-test:nl"], PublicRecords())
    b = X.public_record(dry, st["placements"]["ma-test:nw"], PublicRecords())
    assert (a["category"], a["water_slugs"], a["no_receiving_water"], a["reach"]) == ("farm", [], None, None)
    assert a["unplaced_reason"] and "ma-test:nl" in st["unplaced_events"] and st["needs_reach"] == []
    assert (b["water_slugs"], b["no_receiving_water"], b["reach"]) == ([], S.FARM_NO_WATER, None)
    assert b["farm"]["water_reached"] == "no" and "ma-test:nw" in st["no_receiving_water_events"]


def test_reasons_and_stops_on_a_farm_record_speak_of_the_release():
    nowhere = farm("f2", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[], farm=UNSTATED)
    sewer = ev("s2", event_type="sso", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[])
    dry = farm("f3", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
               farm={"record_kind": "agency_record", "water_reached": "no"}, **FAR)
    st, _ = run([nowhere, sewer, dry])
    assert st["placements"]["ma-test:f2"]["unplaced_reason"] == "the report names no water"
    assert st["placements"]["ma-test:s2"]["unplaced_reason"] == \
        "the report names no water and no outfall the registry lists"
    assert st["placements"]["ma-test:f3"]["point_trace_aside"] == \
        "the report says no water was reached, or its recovered volume covers the whole release"
    sewer_dry = ev("sd", event_type="sso", status="ongoing", started_at=iso(NOW - 2 * H), water_slugs=[],
                   raw={"reached_water": False}, **FAR)
    st, _ = run([sewer_dry])
    assert st["placements"]["ma-test:sd"]["point_trace_aside"] == \
        "the source says no water was reached, or the spill was contained or recovered"
    from export import build as X
    for cut, farm_words in (("cap_km", "Model stops here (40 km from the reported location): the cap is a product "
                                       "decision, not a sign the water is clean below this point."),
                            ("tidal", "Below this point the river is tidal. Water moves back and forth with the tide "
                                      "and wind, so we do not model where the release goes. See the official notice "
                                      "and local beach or shellfish advisories.")):
        assert X.stop_text({"cut_reason": cut}, 40.0, "farm") == farm_words
        assert X.stop_text({"cut_reason": cut}, 40.0) == X.STOP_TEXT[cut].format(cap=40.0)


def test_the_farm_no_end_sentence_says_what_the_status_build_does():
    """A record with no status and no end: caution for up to 14 days from its report, then the end not confirmed, both
    stopping 30 days after the release began. A release begun Dec. 1 and reported Dec. 25 gets six days of caution and
    no end-not-confirmed time: both stop on Dec. 31."""
    text = REAL["farm"]["no_end"]["text"]
    u = REAL["unresolved"]
    assert text == ("For a farm waste release whose record states no status and no end, we show our caution for up to "
                    f"{u['unknown_status_yellow_days']} days from its report, then mark the end as not confirmed. Both "
                    f"stop {u['unresolved_yellow_days']} days after the release began.")
    rules = copy.deepcopy(RULES)
    rules["unresolved"] = u
    start, told = datetime(2026, 12, 1, 15, tzinfo=UTC), datetime(2026, 12, 25, 15, tzinfo=UTC)
    late = farm("late", status="unknown", started_at=iso(start), reported_at=iso(told))
    ivs = S._event_intervals(late, "MA", datetime(2027, 3, 1, tzinfo=UTC), None, rules)
    coloured = [(iv["rule"], iv["start"], iv["end"]) for iv in ivs if iv["rule"] != "end_never_reported"]
    assert coloured == [("no_end", told, start + timedelta(days=30))]
    # reported the day it began: 14 days of caution, then the end not confirmed to day 30
    prompt = farm("prompt", status="unknown", started_at=iso(start), reported_at=iso(start))
    ivs = S._event_intervals(prompt, "MA", datetime(2027, 3, 1, tzinfo=UTC), None, rules)
    coloured = [(iv["rule"], iv["start"], iv["end"]) for iv in ivs if iv["rule"] != "end_never_reported"]
    assert coloured == [("no_end", start, start + timedelta(days=14)),
                        ("unresolved", start + timedelta(days=14), start + timedelta(days=30))]


# ---------------------------------------------------------------- removal at the exporter's own boundary

QTY, MAT, FAC = "About 300 gallons by Harlow Bend", "Liquid manure from the Tamsin barn", "Brindlewood Dairy LLC"
FARM_TEXTS = {"quantity": "Harlow Bend", "material": "Tamsin barn", "facility": "Brindlewood"}


def _export_farm_world(tmp_path, monkeypatch, entries, withheld=False, raw=None):
    """Run the exporter itself (export.build.export) on one farm release and one sewage report in a test bay, with a
    synthetic request list; returns the output folder and the release's event id. withheld: the release's source file
    is marked as one the publication leaves out (meta.distribution_discouraged)."""
    from build import charts as C, rain_history, reaches
    from export import build as X, coverage, outfalls
    from export.removals import RemovalList
    import common
    at = "2026-11-24T12:00:00+00:00"
    slug = "test-bay-ri"
    data, out = tmp_path / "data", tmp_path / "out"
    build = data / "build"
    inputs = build / "events"
    inputs.mkdir(parents=True)
    water = {"slug": slug, "name": "Test Bay", "state": "RI", "kind": "bay"}
    block = {"record_kind": "agency_record", "animal": "cattle", "water_reached": "yes",
             "material_as_written": MAT, "quantity_as_written": QTY, "facility_as_written": FAC, "fish_kill": True}
    release = common.event(source_id="ri-farm-test", source_record_id="r1", event_type="farm_release",
                           status="unknown", started_at=at, fetched_at=at, water_slugs=[slug], farm=block,
                           raw=raw or {"state": "RI"})
    other = common.event(source_id="ri-test", source_record_id="kept", event_type="sso", status="ongoing",
                         started_at=at, fetched_at=at, water_slugs=[slug], raw={"state": "RI"})
    farm_file = {"source_id": "ri-farm-test", "fetched_at": at, "ok": True, "count": 1, "records": [release]}
    if withheld:
        farm_file["meta"] = {"distribution_discouraged": True}
    common.write_json(inputs / "ri-farm-test.json", farm_file)
    common.write_json(inputs / "ri-test.json", {"source_id": "ri-test", "fetched_at": at, "ok": True, "count": 1,
                                                "records": [other]})
    common.write_json(data / "dischargers.json", {"dischargers": []})
    p = RemovalList([{"id": f"test-request-{i}", "added": "2026-11-24", **e} for i, e in enumerate(entries, 1)])
    rules = {**copy.deepcopy(RULES), "version": "test", "live_states": ["RI"]}
    monkeypatch.setattr(RemovalList, "load", lambda: p)
    monkeypatch.setattr(common, "DATA_DIR", data)
    monkeypatch.setattr(common, "BUILD_DIR", build)
    for module in (S, X, reaches):
        monkeypatch.setattr(module, "DATA_DIR", data)
        monkeypatch.setattr(module, "BUILD_DIR", build)
    monkeypatch.setattr(X, "OUT_DIR", out)
    monkeypatch.setattr(X, "EVENTS_DIR", inputs)
    monkeypatch.setattr(S, "_RULES", rules)
    monkeypatch.setattr(S, "load_waters", lambda: {slug: water})
    monkeypatch.setattr(S, "load_registry_outfalls", lambda **kw: [])
    monkeypatch.setattr(S, "load_registry", lambda: {"ri-test": {"id": "ri-test", "states": ["RI"]},
                                                     "ri-farm-test": {"id": "ri-farm-test", "states": ["RI"]}})
    monkeypatch.setattr(S, "load_rules", lambda: rules)
    monkeypatch.setattr(S, "water_geometry", lambda *args: None)
    monkeypatch.setattr(X, "launches_for", lambda *args: [])
    monkeypatch.setattr(rain_history, "load_levels", lambda: None)
    monkeypatch.setattr(reaches, "load_reaches", lambda: {})
    monkeypatch.setattr(outfalls, "ma_layer_rows", lambda: [])
    monkeypatch.setattr(coverage, "load_notification_pages", lambda: None)
    monkeypatch.setattr(coverage, "load_register", lambda: None)
    monkeypatch.setattr(C, "DATA_DIR", data)
    monkeypatch.setattr(C, "BUILD_DIR", build)
    monkeypatch.setattr(C, "CHARTS_DIR", out / "charts")
    monkeypatch.setattr(C, "load_waters", lambda: {slug: water})
    monkeypatch.setattr(C, "load_rules", S.load_rules)
    monkeypatch.setattr(C, "load_events", lambda **kw: S.load_events(inputs, **kw))

    def status_now(*args):
        st, hist = S.build(now=datetime.fromisoformat(at), events_dir=inputs, write=False, waters={slug: water},
                           outfalls=[], registry={}, rules=rules, reaches={}, flows=({}, {}), discharger_towns={},
                           discharger_waters={}, discharger_aliases_map={}, rain={}, placement_cache=False)
        common.write_json(build / "status.json", st)
        common.write_json(build / "history.json", hist)
        C.build(now=datetime.fromisoformat(at))
        return st, hist
    monkeypatch.setattr(X, "ensure_status", status_now)
    X.export()
    return out, release["event_id"]


def _emitted(out: Path) -> dict[str, bytes]:
    """Every file the exporter wrote, by its path under the output folder, a gzip file read unpacked."""
    import gzip
    got = {}
    for f in sorted(out.rglob("*")):
        if f.is_file():
            b = f.read_bytes()
            got[f.relative_to(out).as_posix()] = gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b
    return got


def test_the_exporter_publishes_the_farm_words_when_nothing_is_requested(tmp_path, monkeypatch):
    """The baseline the removal tests stand on: with no request, the short record and the record's own file carry
    the quantity, the material and the facility as written."""
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch, [])
    files = _emitted(out)
    short = [e for e in json.loads(files["events.json"])["events"] if e["event_id"] == eid]
    assert len(short) == 1
    assert short[0]["farm"]["quantity_as_written"] == QTY and short[0]["farm"]["material_as_written"] == MAT
    assert short[0]["farm"]["facility_as_written"] == FAC
    full = json.loads(files["events/" + X.event_file_name(eid)])
    assert full["farm"]["quantity_as_written"] == QTY
    for words in FARM_TEXTS.values():
        assert words.encode() in files["events.json"]


@pytest.mark.parametrize("field, words", sorted(FARM_TEXTS.items()))
def test_a_text_request_in_one_farm_field_leaves_no_copy_in_any_file_the_exporter_writes(tmp_path, monkeypatch,
                                                                                          field, words):
    out, eid = _export_farm_world(tmp_path, monkeypatch, [{"kind": "text", "match": words}])
    files = _emitted(out)
    for name, body in files.items():
        assert words.lower().encode() not in body.lower(), name
        assert words.lower() not in name.lower(), name
    short = [e for e in json.loads(files["events.json"])["events"] if e["event_id"] == eid]
    assert len(short) == 1                                   # the record stays, its words replaced
    others = set(FARM_TEXTS.values()) - {words}
    assert all(w.encode() in files["events.json"] for w in others)


@pytest.mark.parametrize("scope", [{}, {"scope": {"event_id": "ri-farm-test:r1"}}])
def test_a_field_request_on_one_farm_text_field_leaves_no_copy(tmp_path, monkeypatch, scope):
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch,
                                  [{"kind": "field", "match": "farm.quantity_as_written", **scope}])
    assert eid == "ri-farm-test:r1"
    files = _emitted(out)
    for name, body in files.items():
        assert FARM_TEXTS["quantity"].lower().encode() not in body.lower(), name
    short = [e for e in json.loads(files["events.json"])["events"] if e["event_id"] == eid]
    assert len(short) == 1 and "quantity_as_written" not in short[0]["farm"]
    assert short[0]["farm"]["material_as_written"] == MAT and short[0]["farm"]["facility_as_written"] == FAC
    full = json.loads(files["events/" + X.event_file_name(eid)])
    assert "quantity_as_written" not in full["farm"] and full["farm"]["material_as_written"] == MAT


@pytest.mark.parametrize("scope", [{}, {"scope": {"event_id": "ri-farm-test:r1"}},
                                   {"scope": {"source_id": "ri-farm-test"}}])
def test_a_field_request_on_the_whole_farm_block_leaves_no_copy_and_the_export_whole(tmp_path, monkeypatch, scope):
    """A request naming the block itself: the exporter finishes, the block and its words are gone from every file,
    the record and the other report stay, and every count is still a number. With a scope nothing outside the
    block is rewritten. Without one the bare key names every key so spelled, in records and settings alike, and
    the text those keys hold."""
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch, [{"kind": "field", "match": "farm", **scope}])
    assert eid == "ri-farm-test:r1"
    files = _emitted(out)
    for name, body in files.items():
        for words in FARM_TEXTS.values():
            assert words.lower().encode() not in body.lower(), (name, words)
        if scope:
            assert b"[removed on request]" not in body, name
    events = json.loads(files["events.json"])
    assert type(events["count"]) is int and events["count"] == len(events["events"]) == 2
    short = [e for e in events["events"] if e["event_id"] == eid]
    assert len(short) == 1 and "farm" not in short[0] and short[0]["event_type"] == "farm_release"
    assert "farm" not in json.loads(files["events/" + X.event_file_name(eid)])
    kept = [e for e in events["events"] if e["event_id"] != eid]
    assert len(kept) == 1 and kept[0]["source_id"] == "ri-test"

    def numbers_only(value, name):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in ("count", "n", "total") and child is not None:
                    assert isinstance(child, (int, float)) and not isinstance(child, bool), (name, key, child)
                numbers_only(child, name)
        elif isinstance(value, list):
            for child in value:
                numbers_only(child, name)
    for name, body in files.items():
        if name.endswith(".json"):
            numbers_only(json.loads(body), name)


SOURCE_ROW = {"state": "RI", "row": {"Source_name": FAC, "Amount": QTY, "Head": 40}}
ONE_EVENT = {"scope": {"event_id": "ri-farm-test:r1"}}


def test_a_block_request_alone_leaves_the_same_words_in_the_source_row(tmp_path, monkeypatch, capsys):
    """The source's own row holds the facility and the amount too. A request naming the farm block removes the
    block; what the row holds stays until it is named, and the last check says so by the request's id."""
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch, [{"kind": "field", "match": "farm", **ONE_EVENT}],
                                  raw=SOURCE_ROW)
    files = _emitted(out)
    full = json.loads(files["events/" + X.event_file_name(eid)])
    assert "farm" not in full and full["raw"]["row"] == SOURCE_ROW["row"]
    assert "test-request-1 names a nested object" in capsys.readouterr().out
    assert all(b"[removed on request]" not in body for body in files.values())


def test_a_block_request_with_its_copies_named_leaves_no_copy(tmp_path, monkeypatch):
    """The block, and the two fields of the source row that hold the same words, each named: no file the exporter
    writes keeps the words, the row's number stays a number, and nothing else is rewritten."""
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch, [
        {"kind": "field", "match": "farm", **ONE_EVENT},
        {"kind": "field", "match": "raw.row.Source_name", **ONE_EVENT},
        {"kind": "field", "match": "raw.row.Amount", **ONE_EVENT}], raw=SOURCE_ROW)
    files = _emitted(out)
    for name, body in files.items():
        for words in FARM_TEXTS.values():
            assert words.lower().encode() not in body.lower(), (name, words)
        assert b"[removed on request]" not in body, name
    full = json.loads(files["events/" + X.event_file_name(eid)])
    assert "farm" not in full and full["raw"]["row"] == {"Head": 40} and full["raw"]["state"] == "RI"
    events = json.loads(files["events.json"])
    assert type(events["count"]) is int and events["count"] == len(events["events"]) == 2


def test_a_record_request_on_a_farm_release_leaves_no_copy(tmp_path, monkeypatch):
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch, [{"kind": "record", "match": "ri-farm-test:r1"}])
    assert eid == "ri-farm-test:r1"
    files = _emitted(out)
    for name, body in files.items():
        for words in FARM_TEXTS.values():
            assert words.lower().encode() not in body.lower(), (name, words)
    short = [e for e in json.loads(files["events.json"])["events"] if e["event_id"] == eid]
    assert short == [] and "events/" + X.event_file_name(eid) not in files


def test_a_withheld_source_with_farm_words_leaves_no_copy(tmp_path, monkeypatch):
    from export import build as X
    out, eid = _export_farm_world(tmp_path, monkeypatch, [], withheld=True)
    files = _emitted(out)
    for name, body in files.items():
        for words in FARM_TEXTS.values():
            assert words.lower().encode() not in body.lower(), (name, words)
        assert eid.encode() not in body, name
    assert "events/" + X.event_file_name(eid) not in files


def test_a_complaints_own_date_reaches_the_record_the_row_and_the_csv(tmp_path, monkeypatch):
    from common import check_farm
    from export import build as X
    from export import csv as C
    block = {"record_kind": "complaint", "animal": "not stated", "water_reached": "not stated",
             "complaint_date": "2025-01-26", "complaint_date_title": "COMPLAINT DATE"}
    rec = X.public_record(farm("cd", status="unknown", started_at=None, reported_at="2025-02-04T00:00:00-05:00",
                               farm=dict(block)), {}, PublicRecords())
    assert rec["farm"]["complaint_date"] == "2025-01-26" and rec["started_at"] is None
    slim = X.slim_event(rec)
    assert (slim["farm"]["complaint_date"], slim["farm"]["complaint_date_title"]) == ("2025-01-26", "COMPLAINT DATE")
    monkeypatch.setattr(S, "_STATES", {"MA"})
    e = event(source_id="ma-test", source_record_id="9", event_type="farm_release", status="unknown", started_at=None,
              reported_at="2025-02-04T00:00:00-05:00", water_slugs=[], farm=dict(block))
    e["fixture"] = False
    C.write_csvs([e], [], [], tmp_path / "csv", page_ids=set(), as_of="2026-11-03T12:00:00Z")
    with (tmp_path / "csv" / "all-reports-2025.csv").open(newline="", encoding="utf-8") as f:
        row = next(std_csv.DictReader(f))
    assert (row["farm_complaint_date"], row["farm_complaint_date_title"]) == ("2025-01-26", "COMPLAINT DATE")
    for bad in ({"complaint_date": "2025-02-30"}, {"complaint_date": "2025-13-01"}, {"complaint_date": "0000-01-01"},
                {"complaint_date_title": ""}, {"record_kind": "agency_record"}):
        with pytest.raises(ValueError):
            check_farm({**block, **bad}, "farm_release")
