"""Water ties for older farm records (build/status.py farm_tie): a farm agency record that says the waste reached water,
gives its own point and is placed on no water, and that was never traced while recent, takes the waters of the stretch
traced from its point as ties, whatever its age. A tie is a listing on each water's page: no interval, no colour, no
reach and no drawn stretch. Complaints and records whose answer is "no" or "not stated" get nothing new; a name is
matched only as the resolver matches it (inside the county or near the point; a tributary as the sewage records'
rule reads it). The tie traces are build/reaches.py's tie points (TIE_DIR), kept apart from the drawn traces.
Run from pipeline/: python -m pytest tests/test_farm_water_ties.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import reaches as R  # noqa: E402
from build import status as S  # noqa: E402
from common import DATA_DIR  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, ev, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import FAR, _ma, point_reach  # noqa: E402

D = timedelta(days=1)
REAL = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))
RULES = copy.deepcopy(TEST_RULES)
RULES["yellow"]["by_event_type"]["farm_release"] = REAL["yellow"]["by_event_type"]["farm_release"]
RULES["farm"] = REAL["farm"]
UNSTATED = {"record_kind": "agency_record", "water_reached": "not stated"}
NO = {"record_kind": "agency_record", "water_reached": "no"}
COMPLAINT = {"record_kind": "complaint", "water_reached": "yes"}


@pytest.fixture(autouse=True)
def _rules(monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)


def farm(rid, days_ago=400, **kw):
    """A farm waste release that began `days_ago` days ago, with its own point (FAR: on no water record)."""
    kw.setdefault("event_type", "farm_release")
    kw.setdefault("status", "unknown")
    kw.setdefault("farm", {"record_kind": "agency_record", "animal": "cattle", "water_reached": "yes"})
    kw.setdefault("started_at", iso(NOW - days_ago * D))
    kw.setdefault("water_slugs", [])
    for k, v in FAR.items():
        kw.setdefault(k, v)
    return ev(rid, **kw)


def tie_trace(lat=FAR["lat"], lon=FAR["lon"], start=(-71.95, 42.0605), **kw):
    """The tie trace of a point: point_reach's stretch (a nameless brook, then along the Test River) under its tie key."""
    key = S.tie_key(lat, lon)
    _, r = point_reach("unused", start=start)
    return key, {**r, "key": key, "lat": lat, "lon": lon, "sources": [R.TIE_SOURCE], "event_ids": [], **kw}


def run(records, ties=None, reaches=None):
    w = world(tmp_events(records))
    w["reaches"] = dict(reaches or {})
    return S.build(now=NOW, write=False, state_outlines=_ma(), ties=dict(ties or {}), **w)


# ---------------------------------------------------------------- an old record with "yes" and a point

def test_an_old_record_with_no_trace_waits_for_its_tie_trace_and_is_not_drawn():
    e = farm("old")
    st, _ = run([e])
    pl = st["placements"][e["event_id"]]
    assert pl["water_slugs"] == [] and "reach" not in pl and "farm_tie" not in pl
    assert st["needs_reach"] == []                                      # never a drawn stretch's trace
    assert st["needs_tie"] == [{"key": S.tie_key(FAR["lat"], FAR["lon"]), "lat": FAR["lat"], "lon": FAR["lon"],
                                "event_ids": [e["event_id"]]}]
    assert st["counts"]["farm_ties"]["queued"] == {"ma-test": 1}
    assert st["counts"]["farm_water"]["states"]["MA"]["ma-test"]["untied"] == {"waiting": 1}


def test_an_old_record_with_yes_and_a_point_gets_its_ties_and_no_colour():
    e = farm("old", days_ago=45)                       # inside the 90-day history, past the 30-day farm caution
    k, t = tie_trace()
    bare, bare_hist = run([e])
    st, hist = run([e], {k: t})
    pl = st["placements"][e["event_id"]]
    assert pl["water_slugs"] == ["test-river-ma"] and pl["water_match"] == S.TIE_MATCH == "trace_listing"
    assert pl["farm_tie"] == {"key": k, "basis": S.POINT_TRACE_REACHED}
    # the note: the report's part, then ours; never "We drew the stretch" (nothing is drawn)
    assert pl["note"].split("; ")[-1] == (
        "The report names no water on our map. The source says the release reached water. We list the report on the "
        "mapped waters within 25 miles (40 km) downstream of its own location (our estimate, not the report's).")
    assert S.POINT_TRACE_TAIL not in pl["note"]
    assert "unplaced_reason" not in pl and e["event_id"] not in st["unplaced_events"]
    # a listing: on the water's page, with no colour, no interval, no reach and no stretch, and no source of its own
    w = st["waters"]["test-river-ma"]
    assert e["event_id"] in w["events"] and w["covered_by"] == [] and w["stale"] is False
    assert w["fixture_only"] is False
    assert "test-river-ma" not in bare["waters"]                     # listed by no record before the tie
    assert w["status"] == "grey" and w["reasons"] == [] and w["unresolved_events"] == []
    assert w["status_by_category"] == {"sewage": "grey", "farm": "grey", "beach": "grey", "bloom": "grey"}
    assert w["reaches"] == [] and st["reaches"] == {} and st["reach_events_active"] == []
    assert set(hist["waters"]["test-river-ma"]) == {"g"} and hist["intervals"]["test-river-ma"] == []
    assert "reach" not in pl and "reach_basis" not in pl and "reach_basis_note" not in pl
    assert {k: v for k, v in hist["waters"].items() if k != "test-river-ma"} == bare_hist["waters"]
    assert hist["reaches"] == bare_hist["reaches"] == {} and hist["points"] == bare_hist["points"] and st["needs_tie"] == [] and st["needs_reach"] == []
    assert st["counts"]["farm_ties"]["tied"] == {"ma-test": 1}
    fw = st["counts"]["farm_water"]["states"]["MA"]["ma-test"]
    assert fw == {"records": 1, "on_water": 1, "tied_by_trace": 1, "stretch_only": 0, "untied": {}}


def test_records_at_one_point_share_one_tie_trace():
    a, b = farm("a"), farm("b", days_ago=900)
    st, _ = run([a, b])
    assert len(st["needs_tie"]) == 1 and st["needs_tie"][0]["event_ids"] == [a["event_id"], b["event_id"]]
    k, t = tie_trace()
    st, _ = run([a, b], {k: t})
    assert all(st["placements"][x["event_id"]]["water_slugs"] == ["test-river-ma"] for x in (a, b))


def test_an_undated_record_is_tied_too():
    e = farm("u", started_at=None, reported_at=None)
    k, t = tie_trace()
    st, _ = run([e], {k: t})
    assert st["placements"][e["event_id"]]["water_slugs"] == ["test-river-ma"]


def test_a_recent_record_keeps_the_drawn_stretch_rule():
    e = farm("new", days_ago=2)
    st, _ = run([e])
    assert [n["event_id"] for n in st["needs_reach"]] == [e["event_id"]] and st["needs_tie"] == []
    k, t = tie_trace()
    st, _ = run([e], {k: t})                           # a tie trace is never a recent record's stretch
    pl = st["placements"][e["event_id"]]
    assert pl["water_slugs"] == [] and "farm_tie" not in pl and "reach" not in pl
    kr, r = point_reach(e["event_id"])
    st, _ = run([e], {k: t}, {kr: r})
    pl = st["placements"][e["event_id"]]
    assert pl["reach"] == kr and "farm_tie" not in pl and st["reaches"][kr]["status"] != "grey"


def test_an_old_record_traced_while_recent_keeps_its_own_trace_and_its_rejection():
    e = farm("was", days_ago=200)
    kr, r = point_reach(e["event_id"], start=(-71.95, 42.10))      # about 4.4 km from the point: set aside
    k, t = tie_trace()
    st, _ = run([e], {k: t}, {kr: r})
    pl = st["placements"][e["event_id"]]
    assert pl["water_slugs"] == [] and "farm_tie" not in pl and "over 2,000 m" in pl["point_trace_aside"]
    assert st["counts"]["farm_water"]["states"]["MA"]["ma-test"]["untied"] == {"start_far": 1}


# ---------------------------------------------------------------- the point-trace rule's tests hold

def test_a_tie_trace_is_judged_by_the_point_trace_rule():
    far = farm("far")
    k, t = tie_trace(start=(-71.95, 42.10))                          # its stretch starts 4.4 km from the point
    st, _ = run([far], {k: t})
    assert st["placements"][far["event_id"]]["water_slugs"] == []
    assert st["placements"][far["event_id"]]["farm_tie_untied"] == "start_far"
    lake = farm("lake")
    k, t = tie_trace(segments=[], cut_reason="lake_at_outfall")
    st, _ = run([lake], {k: t})
    assert st["placements"][lake["event_id"]]["farm_tie_untied"] == "no_path" and st["needs_tie"] == []
    failed = farm("fail")
    k, t = tie_trace(segments=[], cut_reason="no_trace", error="NLDI gave up")
    st, _ = run([failed], {k: t})
    assert len(st["needs_tie"]) == 1 and "farm_tie_untied" not in st["placements"][failed["event_id"]]
    k, t = tie_trace(segments=[], cut_reason="no_trace", error="no NHDPlus catchment at the outfall's point")
    st, _ = run([failed], {k: t})
    assert len(st["needs_tie"]) == 1 and st["placements"][failed["event_id"]]["farm_tie_untied"] == "no_path"
    recovered = farm("rec", volume_gal=3000, raw={"reached_water": True, "volume_recovered_gal": 3000})
    outside = farm("out", lat=41.0, lon=-80.0)                       # not a place in Massachusetts
    k, t = tie_trace()
    k2, t2 = tie_trace(lat=41.0, lon=-80.0)
    st, _ = run([recovered, outside], {k: t, k2: t2})
    assert st["placements"][recovered["event_id"]]["farm_tie_untied"] == "recovered"
    assert st["placements"][outside["event_id"]]["farm_tie_untied"] == "location_unusable"
    assert st["needs_tie"] == [] and all(not st["placements"][x["event_id"]]["water_slugs"]
                                         for x in (recovered, outside))


def test_a_stream_along_no_water_record_ties_nothing():
    e = farm("brook")
    k, t = tie_trace()
    t["segments"] = [{**t["segments"][0], "km_end": 3.3,              # a nameless brook only, ending in no water
                      "coords": [[-71.95, 42.0605], [-71.95, 42.045], [-71.95, 42.03]]}]
    st, _ = run([e], {k: t})
    assert st["placements"][e["event_id"]]["water_slugs"] == []
    assert st["counts"]["farm_water"]["states"]["MA"]["ma-test"]["untied"] == {"along_no_water": 1}


# ---------------------------------------------------------------- nothing new for complaints, "no", "not stated"

def test_a_complaint_with_a_point_gets_nothing():
    c = farm("c", farm=COMPLAINT, raw={"reached_water": True})
    k, t = tie_trace()
    st, _ = run([c], {k: t})
    pl = st["placements"][c["event_id"]]
    assert pl["water_slugs"] == [] and "farm_tie" not in pl and "farm_tie_untied" not in pl
    assert st["needs_tie"] == [] and st["needs_reach"] == [] and st["counts"]["farm_ties"]["tied"] == {}
    assert st["counts"]["farm_water"]["states"] == {}                 # a complaint is not counted here


def test_not_stated_and_no_get_nothing():
    unstated = farm("s", farm=UNSTATED)
    no = farm("n", farm=NO, raw={"reached_water": False, "_no_water_reason": "the report says no water was reached"})
    k, t = tie_trace()
    st, _ = run([unstated, no], {k: t})
    for x in (unstated, no):
        assert st["placements"][x["event_id"]]["water_slugs"] == []
        assert "farm_tie" not in st["placements"][x["event_id"]]
    assert st["needs_tie"] == [] and st["needs_reach"] == []


def test_a_sewage_report_never_takes_a_tie():
    e = ev("sso", event_type="sso", status="ended", started_at=iso(NOW - 400 * D), ended_at=iso(NOW - 399 * D),
           water_slugs=[], raw={"reached_water": True}, **FAR)
    k, t = tie_trace()
    st, _ = run([e], {k: t})
    assert st["placements"][e["event_id"]]["water_slugs"] == [] and st["needs_tie"] == []


# ---------------------------------------------------------------- names: inside the county or near the point

WI_WATERS = {
    # a water of a common name whose record lies in Dane County, Wisconsin (about Madison)
    "turkey-creek-wi": {"slug": "turkey-creek-wi", "name": "Turkey Creek", "kind": "stream", "state": "WI",
                        "bbox": [-89.45, 43.05, -89.40, 43.08],
                        "geometry": {"type": "LineString", "coordinates": [[-89.45, 43.05], [-89.40, 43.08]]}},
}


def run_wi(records):
    w = world(tmp_events(records))
    w["waters"] = {**w["waters"], **copy.deepcopy(WI_WATERS)}
    rules = copy.deepcopy(RULES)
    rules["live_states"] = sorted(set(rules.get("live_states") or ["MA"]) | {"MA", "WI"})
    return S.build(now=NOW, write=False, state_outlines=_ma(), ties={}, rules=rules, **w)


def wi_farm(rid, county, **kw):
    return ev(rid, source_id="wi-test", event_type="farm_release", status="unknown",
              started_at=iso(NOW - 400 * D), water_slugs=[], waterbody_text="TURKEY CREEK",
              farm={"record_kind": "agency_record", "water_reached": "yes"}, raw={"state": "WI", "county": county}, **kw)


def test_a_common_name_outside_the_county_does_not_tie():
    other = wi_farm("door", "Door County")
    here = wi_farm("dane", "Dane County")
    st, _ = run_wi([other, here])
    assert st["placements"]["wi-test:door"]["water_slugs"] == []
    assert "do not reach Door County" in st["placements"]["wi-test:door"]["note"]
    assert st["placements"]["wi-test:dane"]["water_slugs"] == ["turkey-creek-wi"]
    assert st["counts"]["farm_water"]["states"]["WI"]["wi-test"]["untied"] == {"name_other_county": 1}
    assert st["needs_tie"] == []                                      # no point: no trace, no statewide match


def test_a_tributary_ties_by_the_sewage_rule():
    text = "unnamed tributary of Test River"
    # the farm record's town is among the water's towns (Massachusetts holds no county outlines: the town decides)
    f = farm("trib", days_ago=400, lat=None, lon=None, waterbody_text=text, raw={"municipality": "Testville"})
    s = ev("strib", event_type="sso", status="ended", started_at=iso(NOW - 400 * D), ended_at=iso(NOW - 399 * D),
           water_slugs=[], waterbody_text=text)
    w = world(tmp_events([f, s]))
    w["waters"]["test-river-ma"]["towns"] = ["Testville"]
    st, _ = S.build(now=NOW, write=False, state_outlines=_ma(), ties={}, **w)
    pf, ps = st["placements"][f["event_id"]], st["placements"][s["event_id"]]
    assert pf["water_slugs"] == ps["water_slugs"] == ["test-river-ma"]
    assert pf["water_match"] == ps["water_match"] == "name"
    assert "farm_tie" not in pf and st["needs_tie"] == []


# ---------------------------------------------------------------- build/reaches.py: the tie points and their cache

def test_tie_points_are_traced_apart_and_never_read_as_drawn_traces(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "BUILD_DIR", tmp_path)
    monkeypatch.setattr(R, "REACH_DIR", tmp_path / "reaches")
    monkeypatch.setattr(R, "TIE_DIR", tmp_path / "reaches" / "ties")
    key = S.tie_key(FAR["lat"], FAR["lon"])
    (tmp_path / "status.json").write_text(json.dumps({"needs_tie": [
        {"key": key, "lat": FAR["lat"], "lon": FAR["lon"], "event_ids": ["ma-test:old"]},
        {"key": "pt-0123456789ab", "lat": 1, "lon": 2, "event_ids": []}]}))      # never a tie point
    pts = R.tie_points()
    assert [c["key"] for c in pts] == [key] and pts[0]["sources"] == [R.TIE_SOURCE]
    assert pts[0]["event_ids"] == ["ma-test:old"] and pts[0]["permit"] is None
    seen = []

    def fake(c, cap, prev=None):
        seen.append(c["key"])
        _, t = tie_trace()
        return {**c, **{k: v for k, v in t.items() if k not in c}, "fetched_at": R.now_iso(), "method": "nldi_position",
                "cut_reason": "cap_km", "length_km": 10.8, "error": None}
    monkeypatch.setattr(R, "trace", fake)
    outfall = {"key": "MA0000001-001", "permit": "MA0000001", "outfall": "001", "water_slug": None, "lat": 42.0,
               "lon": -71.9, "name": None, "sources": ["registry"]}
    run, cached = R.run_traces(pts + [outfall], 40.0, R.Budget(0, 0))
    assert seen == ["MA0000001-001", key]                              # after an outfall never traced
    assert (tmp_path / "reaches" / "ties" / f"{key}.json").exists()
    assert not (tmp_path / "reaches" / f"{key}.json").exists()
    assert key not in R.load_reaches() and "MA0000001-001" in R.load_reaches()
    assert R.load_ties()[key]["segments"]
    seen.clear()
    R.run_traces(pts, 40.0, R.Budget(0, 0))                            # traced once: never due again
    assert seen == []


def test_a_failed_tie_trace_is_retried_by_age():
    now = NOW
    c = {"key": "tie-0123456789ab", "sources": [R.TIE_SOURCE], "lat": 1.0, "lon": 2.0}
    failed = {"cut_reason": "no_trace", "fetched_at": iso(now - 2 * D), "failures": 1, "segments": []}
    fresh_fail = {"cut_reason": "no_trace", "fetched_at": iso(now - 2 * H), "failures": 1, "segments": []}
    good = {"cut_reason": "cap_km", "fetched_at": iso(now - 400 * D), "segments": [{"coords": [[0, 0], [1, 1]]}]}
    assert [x["key"] for x in R.plan([c], {}, now)[0]] == [c["key"]]
    assert [x["key"] for x in R.plan([c], {c["key"]: failed}, now)[0]] == [c["key"]]
    assert R.plan([c], {c["key"]: fresh_fail}, now)[0] == []
    assert R.plan([c], {c["key"]: good}, now)[0] == []                 # kept with no expiry


# ---------------------------------------------------------------- the source tally's line

def test_the_tally_counts_what_stays_untied_by_source_and_reason():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_source_tally_w7t",
                                                  Path(__file__).resolve().parents[2] / "scripts" / "gen_source_tally.py")
    T = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(T)
    e_wait, e_none = farm("old"), farm("none", lat=None, lon=None)
    k, t = tie_trace()
    st, _ = run([e_wait, e_none, farm("tied", lat=FAR["lat"], lon=FAR["lon"])], {})
    lines = T.farm_water_lines(st["counts"]["farm_water"]["states"]["MA"], st["counts"]["farm_water"]["reasons"])
    assert lines[0] == ("- Farm waste records from agencies that say the waste reached water: 3; on a water 0; "
                        "on no water 3.")
    assert lines[1] == ("  - ma-test: on no water 3 of 3 (waiting for the route from its location to be traced 2; gives "
                        "no location and names no water 1).")
    st, _ = run([e_wait], {k: t})
    lines = T.farm_water_lines(st["counts"]["farm_water"]["states"]["MA"], st["counts"]["farm_water"]["reasons"])
    assert lines == ["- Farm waste records from agencies that say the waste reached water: 1; on a water 1 (1 by the "
                     "stream traced from the record's location); on no water 0."]
    assert T.farm_water_lines({}, {}) == [] and T.farm_water_lines(None, {}) == []


# ---------------------------------------------------------------- fix round: a junction is not a reach

TRIB = {"slug": "south-branch-test-river-ma", "name": "South Branch Test River", "kind": "stream", "state": "MA",
        "bbox": [-71.948, 41.96, -71.94, 41.997],
        "geometry": {"type": "LineString", "coordinates": [[-71.94, 41.96], [-71.944, 41.98], [-71.948, 41.997]]}}


def junction_trace(**seg_j):
    """Down a nameless brook, through a 140 m nameless junction flowline beside the mouth of a tributary that comes in
    from the south, then along the Test River (Holsum Dairies' trace past the South Branch Manitowoc River)."""
    key = S.tie_key(FAR["lat"], FAR["lon"])
    segs = [{"comid": 11, "km_start": 0.0, "km_end": 6.6, "totdasqkm": 10, "qe_ma": 5, "slope": 1e-3, "gnis_name": None,
             "coords": [[-71.95, 42.0605], [-71.95, 42.03], [-71.95, 42.0012]]},
            {"comid": 12, "km_start": 6.6, "km_end": 6.74, "totdasqkm": 30, "qe_ma": 9, "slope": 1e-3, "gnis_name": None,
             "coords": [[-71.95, 42.0012], [-71.9497, 42.0006], [-71.9494, 42.0]], **seg_j},
            {"comid": 13, "km_start": 6.74, "km_end": 11.0, "totdasqkm": 25000, "qe_ma": 18000, "slope": 2.6e-4,
             "gnis_name": "Test River", "coords": [[-71.9494, 42.0], [-71.92, 42.0], [-71.9, 42.0]]}]
    return key, {"key": key, "permit": None, "outfall": None, "water_slug": None, "lat": FAR["lat"], "lon": FAR["lon"],
                 "event_ids": [], "sources": [R.TIE_SOURCE], "river": None, "cut_reason": "cap_km", "length_km": 11.0,
                 "segments": segs}


def run_trib(records, ties, trib=TRIB):
    w = world(tmp_events(records))
    w["waters"] = {**w["waters"], trib["slug"]: copy.deepcopy(trib)}
    return S.build(now=NOW, write=False, state_outlines=_ma(), ties=ties, **w)


def test_a_tributary_that_only_meets_the_trace_at_a_junction_is_not_tied():
    e = farm("holsum")
    k, t = junction_trace()
    S._REACH_WATERS.clear()
    waters = {**world(tmp_events([]))["waters"], TRIB["slug"]: copy.deepcopy(TRIB)}
    assert set(S.reach_waters(t, waters)) == {"test-river-ma", TRIB["slug"]}        # the drawn stretches' rule, as is
    assert S.tie_water_basis(t, TRIB["slug"], waters) is None
    assert S.tie_water_basis(t, "test-river-ma", waters) == "name"
    st, _ = run_trib([e], {k: t})
    assert st["placements"][e["event_id"]]["water_slugs"] == ["test-river-ma"]
    assert TRIB["slug"] not in st["waters"] and e["event_id"] in st["waters"]["test-river-ma"]["events"]


def test_a_water_the_trace_runs_along_or_holds_a_comid_of_stays():
    e = farm("holsum")
    k, t = junction_trace()
    st, _ = run_trib([e], {k: t}, {**TRIB, "comids": [12]})                    # the record holds the junction flowline
    assert st["placements"][e["event_id"]]["water_slugs"] == ["test-river-ma", TRIB["slug"]]
    # a trace that runs 1 km and more down the tributary's own line keeps it
    k, t = junction_trace(coords=[[-71.95, 42.0012], [-71.948, 41.997], [-71.944, 41.98], [-71.9494, 42.0]])
    t["segments"][1]["km_end"] = 6.6 + 4.6
    w = {**world(tmp_events([]))["waters"], TRIB["slug"]: copy.deepcopy(TRIB)}
    assert S.tie_water_basis(t, TRIB["slug"], w) == "along"
    # a water the trace ends on is kept (the stretch stops where it meets it: a lake, the end of the trace)
    k, t = junction_trace()
    t["segments"] = t["segments"][:2]
    t["cut_reason"] = "lake_or_reservoir"
    assert S.tie_water_basis(t, "test-river-ma", w) == "end"
    assert S.tie_water_basis(t, TRIB["slug"], w) == "end"
    # a trace cut at the cap ends where the distance ran out: a water at that end is no end match
    t["cut_reason"] = "cap_km"
    assert S.tie_water_basis(t, "test-river-ma", w) is None
    assert S.tie_water_basis(t, TRIB["slug"], w) is None


# ---------------------------------------------------------------- fix round: a farm record's name outside COUNTY_STATES

VA_WATERS = {
    # one record of a common name, near Culpeper; the farm record names its water and its county, and gives no point
    "dry-run-va": {"slug": "dry-run-va", "name": "Dry Run", "kind": "stream", "state": "VA", "towns": ["Culpeper"],
                   "bbox": [-78.0, 38.40, -77.96, 38.42],
                   "geometry": {"type": "LineString", "coordinates": [[-78.0, 38.40], [-77.96, 38.42]]}},
}
NY_WATERS = {
    # one record of a common name, in Lewis County, New York (about Lowville)
    "turkey-creek-ny": {"slug": "turkey-creek-ny", "name": "Turkey Creek", "kind": "stream", "state": "NY",
                        "towns": ["Lowville"], "bbox": [-75.50, 43.78, -75.45, 43.80],
                        "geometry": {"type": "LineString", "coordinates": [[-75.50, 43.78], [-75.45, 43.80]]}},
}


def run_states(records, extra, states):
    w = world(tmp_events(records))
    w["waters"] = {**w["waters"], **copy.deepcopy(extra)}
    rules = copy.deepcopy(RULES)
    rules["live_states"] = sorted(set(rules.get("live_states") or ["MA"]) | {"MA", *states})
    return S.build(now=NOW, write=False, state_outlines=_ma(), ties={}, rules=rules, **w)


def named(rid, st, text, raw, event_type="farm_release", **kw):
    farm_block = {"farm": {"record_kind": "agency_record", "water_reached": "yes"}} if event_type == "farm_release" else {}
    return ev(rid, source_id=f"{st.lower()}-test", event_type=event_type, status="unknown",
              started_at=iso(NOW - 400 * D), water_slugs=[], waterbody_text=text, raw={"state": st, **raw},
              **farm_block, **kw)


def test_virginia_a_county_record_ties_inside_its_county_and_not_to_the_same_name_in_another():
    assert "VA" not in S.COUNTY_STATES and S.farm_county_outlines("VA")          # the farm name test's Census outlines
    blacksburg = named("bburg", "VA", "Dry Run", {"county": "Montgomery County", "municipality": "Blacksburg"})
    culpeper = named("culp", "VA", "Dry Run", {"county": "Culpeper County"})
    sewage = named("sso", "VA", "Dry Run", {"county": "Montgomery County", "municipality": "Blacksburg"},
                   event_type="sso", ended_at=iso(NOW - 399 * D))
    st, _ = run_states([blacksburg, culpeper, sewage], VA_WATERS, {"VA"})
    pb = st["placements"]["va-test:bburg"]
    assert pb["water_slugs"] == [] and pb["water_match"] == "none" and pb["farm_name_aside"] == "name_other_county"
    assert pb["unplaced_reason"] == "our record of Dry Run lies outside Montgomery County, the county the report gives"
    assert st["placements"]["va-test:culp"]["water_slugs"] == ["dry-run-va"]
    assert st["placements"]["va-test:sso"]["water_slugs"] == ["dry-run-va"]          # sewage: unchanged
    assert st["counts"]["farm_water"]["states"]["VA"]["va-test"]["untied"] == {"name_other_county": 1}


MI_WATERS = {
    # the Portage River of the Upper Peninsula, Houghton County
    "portage-river-mi": {"slug": "portage-river-mi", "name": "Portage River", "kind": "river", "state": "MI",
                         "towns": ["Chassell"], "bbox": [-88.55, 46.97, -88.45, 47.03],
                         "geometry": {"type": "LineString", "coordinates": [[-88.55, 46.97], [-88.45, 47.03]]}},
}


def test_michigan_a_county_record_ties_inside_its_county_and_not_to_the_same_name_in_another():
    assert "MI" not in S.COUNTY_STATES and S.farm_county_outlines("MI")
    kalamazoo = named("kzoo", "MI", "ditch that runs into portage river", {"county": "Kalamazoo County",
                                                                           "municipality": "Scotts"})
    houghton = named("hough", "MI", "Portage River", {"county": "Houghton County"})
    st, _ = run_states([kalamazoo, houghton], MI_WATERS, {"MI"})
    pk = st["placements"]["mi-test:kzoo"]
    assert pk["water_slugs"] == [] and pk["farm_name_aside"] == "name_other_county"
    assert "Kalamazoo County" in pk["unplaced_reason"]
    assert st["placements"]["mi-test:hough"]["water_slugs"] == ["portage-river-mi"]


def test_a_record_with_neither_a_county_nor_a_point_keeps_the_town_test():
    # two records of the name: the record's town picks one (its town is among that record's towns)
    waters = {**MI_WATERS, "portage-river-two-mi": {
        "slug": "portage-river-two-mi", "name": "Portage River", "kind": "river", "state": "MI", "towns": ["Vicksburg"],
        "bbox": [-85.62, 42.10, -85.50, 42.30],
        "geometry": {"type": "LineString", "coordinates": [[-85.62, 42.10], [-85.50, 42.30]]}}}
    in_town = named("town", "MI", "Portage River", {"municipality": "Chassell"})
    st, _ = run_states([in_town], waters, {"MI"})
    assert st["placements"]["mi-test:town"]["water_slugs"] == ["portage-river-mi"]   # its town is the record's town
    one = named("one", "MI", "Portage River", {})                       # no county, no town, no point
    st, _ = run_states([one], MI_WATERS, {"MI"})
    assert st["placements"]["mi-test:one"]["water_slugs"] == ["portage-river-mi"]    # the water lies in one county
    far = named("far", "MI", "Portage River", {"municipality": "Scotts"})
    w = {**MI_WATERS, "portage-river-mi": {**MI_WATERS["portage-river-mi"], "bbox": [-88.9, 46.6, -88.2, 47.2]}}
    st, _ = run_states([far], w, {"MI"})                                   # a water across counties, another town
    assert st["placements"]["mi-test:far"]["water_slugs"] == []
    assert st["placements"]["mi-test:far"]["farm_name_aside"] == "name_untied"
    assert st["placements"]["mi-test:far"]["unplaced_reason"] == (
        "the report gives a town and no point, and our record of Portage River lists other towns")
    bare = named("bare", "MI", "Portage River", {})                       # no county, no town, a water across counties
    st, _ = run_states([bare], w, {"MI"})
    assert st["placements"]["mi-test:bare"]["water_slugs"] == []
    assert st["placements"]["mi-test:bare"]["unplaced_reason"] == (
        "the report gives no point or town to place it on our record of Portage River")


def test_the_operations_county_rule_keeps_its_state_list():
    from operations import counties as CO
    assert CO.OPERATION_COUNTY_STATES == frozenset({
        "AL", "AR", "CO", "DE", "IA", "ID", "IN", "KS", "KY", "LA", "MN", "MO", "MS", "MT", "ND", "NV", "NY", "OH", "OK",
        "OR", "PA", "SC", "TN", "TX", "UT", "WI", "WY"})
    files = {p.name[:2].upper() for p in CO.REFERENCE_DIR.glob("??-counties.json")}
    farm_only = {"CA", "GA", "IL", "MA", "MD", "MI", "NC", "NE", "NJ", "VA", "VT", "WA"}
    assert files - CO.OPERATION_COUNTY_STATES == farm_only and CO.OPERATION_COUNTY_STATES <= files
    for st in farm_only:                                       # a point inside a county the record names: still no file
        cs = S.farm_county_outlines(st)
        g = next(geom for _, _, geom in cs if geom is not None)
        c = g.representative_point()
        assert CO.county_miss(st, cs[0][1], c.y, c.x, {}) == CO.NO_COUNTY_FILE, st
    pa = S.farm_county_outlines("PA")
    g = next(geom for _, n, geom in pa if n == "Lancaster County")
    c = g.representative_point()
    assert CO.county_miss("PA", "Lancaster", c.y, c.x, {}) is None              # a listed state reads its file


def test_new_york_a_common_name_with_no_point_ties_only_inside_the_county_the_record_gives():
    assert "NY" not in S.COUNTY_STATES and S.farm_county_outlines("NY")            # New York's Census outlines held
    erie = named("erie", "NY", "TURKEY CREEK", {"county": "Erie"})
    lewis = named("lewis", "NY", "TURKEY CREEK", {"county": "Lewis"})
    nocounty = named("none", "NY", "TURKEY CREEK", {})                               # the water lies in one county
    sewage = named("sso", "NY", "TURKEY CREEK", {"county": "Erie"}, event_type="sso", ended_at=iso(NOW - 399 * D))
    st, _ = run_states([erie, lewis, nocounty, sewage], NY_WATERS, {"NY"})
    pe = st["placements"]["ny-test:erie"]
    assert pe["water_slugs"] == [] and pe["farm_name_aside"] == "name_other_county"
    assert pe["unplaced_reason"] == "our record of Turkey Creek lies outside Erie County, the county the report gives"
    assert st["placements"]["ny-test:lewis"]["water_slugs"] == ["turkey-creek-ny"]
    assert st["placements"]["ny-test:none"]["water_slugs"] == ["turkey-creek-ny"]
    assert st["placements"]["ny-test:sso"]["water_slugs"] == ["turkey-creek-ny"]     # sewage: unchanged


def test_a_named_record_with_a_point_keeps_the_guard():
    near = named("pt", "NY", "TURKEY CREEK", {"county": "Erie"}, lat=43.79, lon=-75.47)   # on the record, county aside
    st, _ = run_states([near], NY_WATERS, {"NY"})
    assert st["placements"]["ny-test:pt"]["water_slugs"] == ["turkey-creek-ny"]


# ---------------------------------------------------------------- fix round: the tally's reasons by constant

def test_farm_untied_maps_the_point_trace_reasons_by_constant():
    e = farm("x")
    for aside, code in ((S.FARM_TRACE_DENIED, "recovered"), (S.POINT_TRACE_NO_PATH, "no_path"),
                        (S.POINT_TRACE_START_FAR, "start_far"), (S.POINT_TRACE_NEAR_OFF, "near_off"),
                        (S.POINT_TRACE_NOT_REACHED, "names_unreached"),
                        (S.POINT_TRACE_UNUSABLE.format(bad="outside MA"), "location_unusable"),
                        ("a reason written later", "other")):
        assert S.farm_untied(e, {"water_slugs": [], "point_trace_aside": aside}, set()) == code, aside
    assert set(S.ASIDE_CODES.values()) | {"location_unusable", "other"} <= set(S.FARM_UNTIED_WORDS)
    assert S.FARM_UNTIED_WORDS["waiting"] == "waiting for the route from its location to be traced"


# ---------------------------------------------------------------- fix round: the plan and the unused tie traces

def test_tie_points_wait_for_the_failed_and_stale_outfall_traces():
    now = NOW
    tie = {"key": "tie-0123456789ab", "sources": [R.TIE_SOURCE], "lat": 1.0, "lon": 2.0}
    failed = {"key": "MA0000001-001", "permit": "MA0000001", "outfall": "001", "sources": ["registry"], "lat": 1, "lon": 2}
    stale = {"key": "MA0000001-002", "permit": "MA0000001", "outfall": "002", "sources": ["registry"], "lat": 1, "lon": 2}
    cached = {failed["key"]: {"cut_reason": "no_trace", "fetched_at": iso(now - 3 * D), "failures": 1, "lat": 1, "lon": 2},
              stale["key"]: {"cut_reason": "cap_km", "fetched_at": iso(now - 40 * D), "segments": [{}], "lat": 1, "lon": 2}}
    todo, _ = R.plan([tie, failed, stale], cached, now)
    assert [c["key"] for c in todo] == [failed["key"], stale["key"], tie["key"]]


def test_a_tie_trace_unused_for_ninety_days_is_removed(tmp_path, monkeypatch):
    from datetime import datetime, UTC
    monkeypatch.setattr(R, "BUILD_DIR", tmp_path)
    monkeypatch.setattr(R, "TIE_DIR", tmp_path / "reaches" / "ties")
    R.TIE_DIR.mkdir(parents=True)
    now = datetime(2027, 6, 1, tzinfo=UTC)
    old, fresh, used, waiting = "tie-00000000000a", "tie-00000000000b", "tie-00000000000c", "tie-00000000000d"
    for k, made in ((old, now - 100 * D), (fresh, now - 10 * D), (used, now - 400 * D), (waiting, now - 400 * D)):
        (R.TIE_DIR / f"{k}.json").write_text(json.dumps({"key": k, "fetched_at": iso(made)}))
    (tmp_path / "status.json").write_text(json.dumps({"needs_tie": []}))
    assert R.prune_ties(now) == []                                  # a status.json from before the list judges nothing
    (tmp_path / "status.json").write_text(json.dumps({"tie_keys_used": [used], "needs_tie": [{"key": waiting}]}))
    assert R.prune_ties(now) == [old]
    assert sorted(p.stem for p in R.TIE_DIR.glob("*.json")) == [fresh, used, waiting]
    seen = json.loads((tmp_path / R.TIE_USE_FILE).read_text())
    assert set(seen) == {used, waiting}
    # a trace last asked for 91 days ago goes; one asked for since stays
    (tmp_path / "status.json").write_text(json.dumps({"tie_keys_used": [], "needs_tie": []}))
    assert R.prune_ties(now + 91 * D) == sorted([fresh, used, waiting])


def test_a_point_outside_the_county_its_record_gives_is_not_traced(monkeypatch):
    # Montgomery County, Virginia (Blacksburg); a point near Culpeper lies far outside it
    inside = {"event_type": "farm_release", "state": "VA", "lat": 37.2296, "lon": -80.4139,
              "raw": {"county": "Montgomery County"}}
    outside = {**inside, "lat": 38.4735, "lon": -77.9966}
    assert S.point_off_own_county(inside) is False
    assert S.point_off_own_county(outside) is True
    assert S.point_off_own_county({**outside, "raw": {}}) is False               # no county: the point decides alone
    assert S.point_off_own_county({**outside, "raw": {"county": "Nowhere County"}}) is False
    # farm_tie asks it after the state check, before any trace: the point is set aside, not queued for a trace
    monkeypatch.setattr(S, "point_trace_basis", lambda ev, pl: ("yes", None))
    monkeypatch.setattr(S, "point_coord_problem", lambda ev, outlines: None)
    out = S.farm_tie(outside, {}, None, {}, {})
    assert out.get("untied") == "location_off_county" and "location_off_county" in S.FARM_UNTIED_WORDS
    assert S.farm_tie(inside, {}, None, {}, {}).get("queue")                    # inside its county: traced


def test_the_county_test_reaches_ten_km_past_a_water_records_box():
    assert S.FARM_COUNTY_PAD_M == 10_000
    cs = S.farm_county_outlines("MI")
    kz = S.county_named_in(cs, "Kalamazoo County")
    near = {"bbox": [-85.25, 42.20, -85.23, 42.22]}      # about 3.6 km east of Kalamazoo County's line (-85.294)
    far = {"bbox": [-85.15, 42.20, -85.13, 42.22]}       # about 12 km east
    assert kz[0] in S.file_record_counties("MI", cs, near, S.FARM_COUNTY_PAD_M)
    assert kz[0] not in S.file_record_counties("MI", cs, near, S.NAME_MATCH_M)   # the 2 km pad alone misses it
    assert kz[0] not in S.file_record_counties("MI", cs, far, S.FARM_COUNTY_PAD_M)
