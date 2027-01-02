"""The OSM fallback in a run with --wall-s: it never replaces a record the file holds, it answers from its cache whatever
the time left, and it writes no stream record whose parts lie far apart. Without --wall-s it behaves as before."""
import json
import math
from collections import Counter
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, mapping

from ingest import waters_from_nhd as N

LAT = 39.3
KX = 111_320 * math.cos(math.radians(LAT))


@pytest.fixture(autouse=True)
def no_network(monkeypatch, tmp_path):
    """No request leaves: every requests call fails the test; the caches are empty folders."""
    def refuse(*a, **k):
        raise AssertionError("a request was made")
    monkeypatch.setattr(N.requests, "post", refuse)
    monkeypatch.setattr(N.requests, "get", refuse)
    monkeypatch.setattr(N.requests.Session, "get", refuse)
    monkeypatch.setattr(N, "CACHE_DIR", tmp_path / "nhd-waters")
    monkeypatch.setattr(N.WX, "CACHE_DIR", tmp_path / "osm-waters")
    monkeypatch.setattr(N.time, "sleep", lambda s: None)


def advancing(monkeypatch, first=1000.0, step=0.25):
    """time.monotonic() from first, a step later at each call; clock[0] moves it on by hand."""
    clock = [first - step]

    def tick():
        clock[0] += step
        return clock[0]
    monkeypatch.setattr(N.time, "monotonic", tick)
    return clock


def line_parts(*spans_km, lon0=-76.6):
    """A MultiLineString of east-west parts at LAT, each (start km, end km) east of lon0."""
    return MultiLineString([[(lon0 + a * 1000 / KX, LAT), (lon0 + b * 1000 / KX, LAT)] for a, b in spans_km])


# ---------------------------------------------------------------- R1: a record the file holds is never replaced

def _geom(lon):
    return json.loads(json.dumps(mapping(LineString([(lon, LAT), (lon + 0.01, LAT + 0.01)]))))


START_WATERS = [
    {"slug": "cox-creek-md", "name": "Cox Creek", "kind": "stream", "state": "MD", "towns": ["arnold"], "aliases": [],
     "source": "osm", "fallback_for": "nhd", "osm": ["w1"], "gnis_id": None, "comids": [], "nhd_fcodes": [],
     "fetched_at": "2026-12-01T00:00:00Z", "note": "from OpenStreetMap", "targets": 1, "geometry": _geom(-76.5)},
    {"slug": "elk-lick-run-md", "name": "Elk Lick Run", "kind": "stream", "state": "MD", "towns": ["frostburg"],
     "aliases": [], "source": "osm", "fallback_for": "nhd", "hand": True, "osm": ["w2", "w3"], "gnis_id": None,
     "comids": [], "nhd_fcodes": [], "fetched_at": "2026-12-01T00:00:00Z", "note": "hand record", "targets": 1,
     "geometry": _geom(-78.9)},
    {"slug": "western-run-md", "name": "Western Run", "kind": "stream", "state": "MD", "towns": ["baltimore"],
     "aliases": [], "source": "nhd", "gnis_id": "599999", "comids": [11687656], "nhd_fcodes": [46006],
     "fetched_at": "2026-12-01T00:00:00Z", "note": "NHDPlus V2.1", "targets": 1, "geometry": _geom(-76.7)},
    {"slug": "doan-brook-md", "name": "Doan Brook", "kind": "stream", "state": "MD", "towns": ["towson"],
     "aliases": ["Doan Br"], "source": "nhd", "gnis_id": "588888", "comids": [], "nhd_fcodes": [46006],
     "fetched_at": "2026-12-01T00:00:00Z", "note": "NHD high resolution", "targets": 1, "geometry": _geom(-76.4)},
]
START_TARGETS = [
    {"state": "MD", "name": "Cox Creek", "texts": ["Cox Creek"], "outfalls": 0, "events": 9, "points": 1, "towns": [],
     "slugs": ["cox-creek-md"], "how": ["OSM fallback (NHDPlus has no feature of that name)"], "reason": None},
    {"state": "MD", "name": "Elk Lick Run", "texts": ["Elk Lick Run"], "outfalls": 0, "events": 37, "points": 1,
     "towns": [], "slugs": ["elk-lick-run-md"], "how": ["hand record (osm: OSM ways)"], "reason": None},
    {"state": "MD", "name": "Western Run", "texts": ["Western Run"], "outfalls": 0, "events": 5, "points": 1,
     "towns": [], "slugs": ["western-run-md"], "how": ["NLDI position COMID 11687656 (560 m)"], "reason": None},
    # the only row naming doan-brook-md is a report-name row, under another key than the hourly target's
    {"state": "MD", "name": "Doan Brook", "texts": ["Doan Brook"], "outfalls": 0, "events": 4, "points": 1,
     "towns": [], "slugs": ["doan-brook-md"], "how": ["NHD high resolution: flowline named 'Doan Brook'"],
     "reason": None, "from": "reports", "reports": 4},
]


def _target(name, lon, events):
    pt = (round(lon + 0.005, 5), round(LAT + 0.005, 5))
    return N.Target(state="MD", key=f"MD:{N.compact(N.words(name))}", name=name, names=Counter({name: 1}),
                    texts=Counter({name: events}), outfalls=0, events=events, points=Counter({pt: events}),
                    towns=Counter(), sources=Counter(), point_mode=False, refs=[], outfall_points=Counter(),
                    words=N.words(name))


def _main(monkeypatch, tmp_path, argv, waters=(), more=(), ways=None, hand=None):
    out = tmp_path / "waters-nhd.json"
    out.write_text(json.dumps({"built": "2026-12-01T00:00:00Z", "partial": False, "stats": {}, "problems": [],
                               "skipped": [], "targets": START_TARGETS, "waters": START_WATERS + list(waters)}))
    monkeypatch.setattr(N, "OUT", out)
    targets = [_target("Elk Lick Run", -78.9, 37), _target("Cox Creek", -76.5, 9), _target("Western Run", -76.7, 5),
               _target("Doan Brook", -76.4, 3), _target("Tenmile Brook", -76.3, 2)]
    targets += [_target(n, lon, e) for n, lon, e in more] + [_target("Last Creek", -76.2, 1)]
    monkeypatch.setattr(N, "existing_waters", lambda: {})
    monkeypatch.setattr(N.S, "load_events", lambda *a, **k: (None, [], None))
    monkeypatch.setattr(N, "collect_targets", lambda existing, events, unplaced=None:
                        (targets, Counter(), {}, Counter(), None))
    http = SimpleNamespace(requests=0, fetched={}, cached={}, failed={}, deadline=None, deadline_reason=None)
    monkeypatch.setattr(N, "Http", lambda *a, **k: http)
    monkeypatch.setattr(N, "States", lambda: SimpleNamespace())
    towns = SimpleNamespace(at=lambda *a: None, canonical=lambda *a: None, along=lambda *a: [])
    monkeypatch.setattr(N, "Towns", lambda h: towns)
    monkeypatch.setattr(N, "Nhd", lambda h, s, t: SimpleNamespace(http=h))
    monkeypatch.setattr(N, "HAND", [spec for spec, _ in hand or []])
    monkeypatch.setattr(N, "build_hand", lambda spec, nhd, http: ({sp["name"]: f for sp, f in hand}[spec["name"]](), ""))
    monkeypatch.setattr(N, "validate", lambda recs, states: [])
    blank = {"unplaced": None, "unplaced_with_text": 0, "ids": set()}
    monkeypatch.setattr(N, "evaluate_unplaced", lambda *a: {"before": blank, "after": blank})
    monkeypatch.setattr(N, "evaluate", lambda *a: {"before": blank, "after": blank})

    def point(nhd, t, lon, lat):
        if t["name"] == "Last Creek":           # the run's request budget ends here: a partial run, as the hourly one
            raise N.BudgetExhausted("--max-requests 0 used")
        return None, "no NHD flowline or waterbody of that name within 2 km"
    monkeypatch.setattr(N, "resolve_point", point)
    monkeypatch.setattr(N, "mirror_order", lambda **k: ["m"])
    asked = []
    monkeypatch.setattr(N, "state_fetch", lambda q, *a, **k: asked.append(q) or
                        ({"elements": [], "osm3s": None, "_fetched_at": None}, "m"))
    monkeypatch.setattr(N, "osm_spec", lambda t, towns: {"key": f"k-{t['name']}", "name": t["name"],
                                                         "box": (0.0, 0.0, 1.0, 1.0), "osm_names": []})

    def record(t, spec, d, states, towns, existing_list):
        (lon, lat), = t["points"]
        g = MultiLineString([[(lon - 0.005, lat - 0.005), (lon + 0.005, lat + 0.005)]])
        return ({"name": t["name"], "kind": "stream", "state": "MD", "towns": ["newtown"], "aliases": [], "_geom": g,
                 "length_km": 1.4, "bbox": list(g.bounds), "source": "osm", "fallback_for": "nhd", "gnis_id": None,
                 "comids": [], "nhd_fcodes": [], "osm": (ways or {}).get(t["name"], [f"new-{t['name']}"]), "note": "new",
                 "fetched_at": "2027-01-02T00:00:00Z"}, "OSM fallback (NHDPlus has no feature of that name)")
    monkeypatch.setattr(N, "osm_record", record)
    queued = []
    real = N.Run.osm_state_pass

    def spy(self):
        queued.extend(t["name"] for t, _ in self.osm_queue)
        return real(self)
    monkeypatch.setattr(N.Run, "osm_state_pass", spy)
    assert N.main(argv) == 0
    return json.loads(out.read_text()), queued, asked


QUEUED = ["Cox Creek", "Doan Brook", "Elk Lick Run", "Tenmile Brook", "Western Run"]


def test_r1a_the_queue_and_the_query_are_the_base_and_a_held_answer_is_set_aside(monkeypatch, tmp_path, capsys):
    doc, queued, asked = _main(monkeypatch, tmp_path, ["--wall-s", "300"])
    out = capsys.readouterr().out
    assert sorted(queued) == QUEUED                       # every target the base sends goes to the fallback
    waters = {w["slug"]: w for w in doc["waters"]}
    for w in START_WATERS:                                # an OSM one, a hand one and NHD ones, exactly as they were
        assert waters[w["slug"]] == w
    rows = {N.target_key(r): r for r in doc["targets"]}
    for r in START_TARGETS:
        assert rows[N.target_key(r)] == r
    assert rows[("MD", "Tenmile Brook")]["slugs"] == ["tenmile-brook-md"] and waters["tenmile-brook-md"]["source"] == "osm"
    text = json.dumps(doc)                                # nothing of the answers set aside is in the output
    for name in ("Cox Creek", "Elk Lick Run", "Western Run", "Doan Brook"):
        assert f"new-{name}" not in text
    assert set(waters) == {w["slug"] for w in START_WATERS} | {"tenmile-brook-md"}
    assert "records set aside, the file's kept: 1 (1 by slug, 0 by feature); rows kept as the file has them: 3; rows " \
           "that gained a record: 0; OSM fallback answers set aside by the file's row: 3" in out
    base_doc, _, base_asked = _main(monkeypatch, tmp_path, [])
    assert asked == base_asked                            # the state's query text is the base's


def test_r1b_a_fallback_record_that_takes_a_file_slug_is_set_aside(monkeypatch, tmp_path):
    doc, _, _ = _main(monkeypatch, tmp_path, ["--wall-s", "300"])
    waters = {w["slug"]: w for w in doc["waters"]}
    assert waters["doan-brook-md"] == START_WATERS[3]     # the file's record, exactly
    row = {N.target_key(r): r for r in doc["targets"]}[("MD", "Doan Brook")]
    assert row["slugs"] == [] and row["how"] == []
    assert row["reason"] == ("no NHD flowline or waterbody of that name within 2 km; a water of this name is already on "
                             "record; the map service's (OpenStreetMap) answer of " + doc["built"][:10] + " was set aside")
    assert row["reason_detail"] == ["a water record of this name is in the file (doan-brook-md): the OSM fallback's "
                                    "answer is not used"]
    assert waters["tenmile-brook-md"]["source"] == "osm"   # a record that takes a free slug is written as before


def test_r1b_the_reason_reads_in_public_words():
    row = {"reason": "no NHD flowline or waterbody of that name within 2 km; a water record of this name is in the file "
                     "(murder-creek-al): the OSM fallback's answer is not used"}
    assert N.public_row(row, "2027-01-02")["reason"] == (
        "no NHD flowline or waterbody of that name within 2 km; a water of this name is already on record; the map "
        "service's (OpenStreetMap) answer of 2027-01-02 was set aside")


def test_r1_without_a_wall_the_fallback_replaces_as_before(monkeypatch, tmp_path, capsys):
    doc, queued, _ = _main(monkeypatch, tmp_path, [])
    assert sorted(queued) == QUEUED
    waters = {w["slug"]: w for w in doc["waters"]}
    assert waters["western-run-md"]["source"] == "osm"     # the fallback's record takes the slug, as before
    assert waters["doan-brook-md"]["source"] == "osm"
    assert "hand" not in waters["elk-lick-run-md"]
    assert waters["cox-creek-md"]["osm"] == ["new-Cox Creek"]
    assert "set aside" not in capsys.readouterr().out


def test_r1_a_row_whose_slug_the_file_does_not_hold_is_not_kept(tmp_path):
    path = tmp_path / "f.json"
    path.write_text(json.dumps({"waters": START_WATERS[:1], "targets": START_TARGETS + [
        {"state": "MD", "name": "Cox Creek", "texts": ["Cox Creek"], "slugs": ["cox-creek-md"], "from": "reports"}]}))
    held = N.held_rows(path)
    assert set(held) == {("MD", "Cox Creek"), ("MD", "Cox Creek", "reports")}


# ---------------------------------------------------------------- R2: the fallback answers from its cache

def _osm_run(monkeypatch, states, budget, net_end, record=None):
    mirrors = []
    monkeypatch.setattr(N, "mirror_order", lambda **k: mirrors.append(k) or ["m"])
    monkeypatch.setattr(N.WX, "is_cached", lambda *a, **k: False)
    monkeypatch.setattr(N, "osm_spec", lambda t, towns: {"key": f"k-{t['name']}", "name": t["name"],
                                                         "box": (0.0, 0.0, 1.0, 1.0), "osm_names": []})
    monkeypatch.setattr(N, "osm_record", record or (lambda *a, **k: (None, "no OSM feature of that name near the points")))
    queue = []
    for st, name in states:
        t = {"name": name, "state": st, "key": f"{st}|{name}", "events": 1, "outfalls": 0, "points": [[0, 0]],
             "words": ["brook"]}
        queue.append((t, {"reason": "no NHD feature", "how": None}))
    attached = []
    run = SimpleNamespace(args=SimpleNamespace(osm_max=600, refresh=False, offline=False, osm_budget=budget),
                          osm_queue=queue, towns={}, osm_used=0, osm_remaining=[], feats={}, states={},
                          existing_list=[], problems=[], attach=lambda rec, row, t, how: attached.append(rec["name"]),
                          net_end=net_end)
    return run, mirrors, attached


def _cache_state(name):
    q = N.state_query([name], (0.0, 0.0, 1.0, 1.0))
    path = N.state_path(q)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"url": "m", "query": "q", "response": {"elements": [], "osm3s": null, "_fetched_at": null}}')


def test_r2_every_query_cached_answers_with_no_time_and_no_mirror_check(monkeypatch):
    states = [("MA", "Alpha Brook"), ("NY", "Beta Creek"), ("RI", "Gamma River")]
    for _, name in states:
        _cache_state(name)
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1000.0)      # the wall reached: budget 0
    N.Run.osm_state_pass(run)
    assert mirrors == []
    assert all(v["failed"] is None and v["sent"] == 1 for v in run.osm_states.values())
    assert run.osm_remaining == []
    assert all("no OSM feature" in row["reason"] and "left for the next run" not in row["reason"]
               for _, row in run.osm_queue)


def test_r2_a_state_not_cached_fails_with_the_same_words_and_the_others_answer(monkeypatch, capsys):
    states = [("MA", "Alpha Brook"), ("NY", "Beta Creek")]
    _cache_state("Alpha Brook")
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1000.0)
    N.Run.osm_state_pass(run)
    assert mirrors == []                                  # no time for a request: no mirror check
    assert run.osm_states["MA"]["failed"] is None and run.osm_states["MA"]["sent"] == 1
    assert run.osm_states["NY"]["failed"] == "time budget of 0 s used"
    assert run.osm_remaining == ["NY: Beta Creek"]
    assert "OSM fallback not tried this run (time budget used): left for the next run" in run.osm_queue[1][1]["reason"]
    assert "NY: 1 names, 1 asked in 1 query; FAILED (time budget of 0 s used)" in capsys.readouterr().out


def test_r2_a_state_out_of_time_answers_its_cached_chunks_and_stops_after_them(monkeypatch, capsys):
    states = [("MA", "Alpha Brook"), ("MA", "Beta Brook")]
    _cache_state("Alpha Brook")
    monkeypatch.setattr(N, "state_chunks", lambda specs: [([sp["name"]], (0.0, 0.0, 1.0, 1.0)) for sp in specs])
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1005.0)      # 5 s left: under OSM_MIN_S
    N.Run.osm_state_pass(run)
    assert mirrors == []
    assert run.osm_states["MA"]["failed"] == "time budget of 5 s used" and run.osm_states["MA"]["sent"] == 1
    assert "stopped after 1 (time budget of 5 s used)" in capsys.readouterr().out
    assert run.osm_remaining == ["MA: Beta Brook"]
    assert "no OSM feature" in run.osm_queue[0][1]["reason"]


def test_r2_with_time_and_one_query_not_cached_the_mirror_check_is_made_once(monkeypatch):
    states = [("MA", "Alpha Brook"), ("NY", "Beta Creek")]
    _cache_state("Alpha Brook")
    fetched = []

    def fetch(q, mirrors, refresh, offline, deadline=None):
        if N.state_cached(q, refresh):
            return N.json.loads(N.state_path(q).read_text())["response"], "m"
        fetched.append(q)
        return {"elements": [], "osm3s": None, "_fetched_at": None}, "m"
    monkeypatch.setattr(N, "state_fetch", fetch)
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1060.0)
    N.Run.osm_state_pass(run)
    assert len(mirrors) == 1 and len(fetched) == 1
    assert all(v["failed"] is None for v in run.osm_states.values())


def test_r2_a_time_refusal_inside_a_state_keeps_its_cached_chunks(monkeypatch, capsys):
    # the uncached chunk first, the cached one second; 12 s left and the mirror check takes 4 s: state_fetch refuses the
    # uncached chunk (under OSM_MIN_S left), and the cached chunk is still answered
    states = [("MA", "Alpha Brook"), ("MA", "Beta Brook")]
    _cache_state("Beta Brook")
    monkeypatch.setattr(N, "state_chunks", lambda specs: [([sp["name"]], (0.0, 0.0, 1.0, 1.0)) for sp in specs])
    clock = advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1012.0)
    monkeypatch.setattr(N, "mirror_order", lambda **k: mirrors.append(k) or clock.__setitem__(0, 1004.0) or ["m"])
    N.Run.osm_state_pass(run)
    assert len(mirrors) == 1
    assert run.osm_states["MA"]["failed"] == "time budget of 12 s used" and run.osm_states["MA"]["sent"] == 1
    assert "stopped after 1 (time budget of 12 s used)" in capsys.readouterr().out
    assert "no OSM feature" in run.osm_queue[1][1]["reason"]
    assert run.osm_remaining == ["MA: Alpha Brook"]
    assert "OSM fallback not tried this run (time budget used): left for the next run" in run.osm_queue[0][1]["reason"]


def test_r2_a_query_that_fails_twice_still_fails_the_state(monkeypatch):
    states = [("MA", "Alpha Brook"), ("MA", "Beta Brook")]
    _cache_state("Beta Brook")
    monkeypatch.setattr(N, "state_chunks", lambda specs: [([sp["name"]], (0.0, 0.0, 1.0, 1.0)) for sp in specs])
    monkeypatch.setattr(N, "state_fetch", lambda q, *a, **k: (None, "m: ConnectionError"))
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1060.0)
    N.Run.osm_state_pass(run)
    assert run.osm_states["MA"]["failed"] == "m: ConnectionError" and run.osm_states["MA"]["sent"] == 0
    assert run.osm_remaining == ["MA: Alpha Brook", "MA: Beta Brook"]
    assert all("failed twice" in row["reason"] for _, row in run.osm_queue)


def test_r2_an_offline_miss_fails_the_state(monkeypatch):
    states = [("MA", "Alpha Brook"), ("MA", "Beta Brook")]
    _cache_state("Beta Brook")
    monkeypatch.setattr(N, "state_chunks", lambda specs: [([sp["name"]], (0.0, 0.0, 1.0, 1.0)) for sp in specs])
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, states, 180.0, net_end=1060.0)
    run.args.offline = True
    N.Run.osm_state_pass(run)
    assert mirrors == []
    assert run.osm_states["MA"]["failed"] == "not cached (--offline)" and run.osm_states["MA"]["sent"] == 0
    assert run.osm_remaining == ["MA: Alpha Brook", "MA: Beta Brook"]


def test_r2_without_a_wall_a_cached_query_past_the_budget_is_not_answered(monkeypatch, capsys):
    _cache_state("Alpha Brook")
    advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, [("MA", "Alpha Brook")], 0.2, net_end=None)
    N.Run.osm_state_pass(run)
    assert run.osm_states["MA"]["failed"] == "time budget of 0.2 s used" and run.osm_states["MA"]["sent"] == 0
    assert run.osm_remaining == ["MA: Alpha Brook"]
    assert "MA: 1 names, 1 asked in 1 query; FAILED (time budget of 0.2 s used)" in capsys.readouterr().out


def test_r2_state_fetch_keeps_its_shape():
    q = N.state_query(["Alpha Brook"], (0.0, 0.0, 1.0, 1.0))
    assert N.state_cached(q, False) is False
    _cache_state("Alpha Brook")
    assert N.state_cached(q, False) is True and N.state_cached(q, True) is False
    assert N.state_fetch(q, [], False, False) == ({"elements": [], "osm3s": None, "_fetched_at": None}, "m")


# ---------------------------------------------------------------- R3: no stream record of parts far apart

@pytest.mark.parametrize("parts,gap", [
    ([(0, 1)], 0.0),
    ([(0, 1), (3.6, 5)], 2.6),
    ([(0, 1), (7.0, 8)], 6.0),
    ([(0, 1), (14.7, 16)], 13.7),
    ([(0, 1), (1.5, 2), (42.9, 44), (44.5, 45)], 40.9),
])
def test_r3_the_gap_is_the_longest_step_joining_all_parts(parts, gap):
    assert N.parts_gap_km(line_parts(*parts)) == pytest.approx(gap, abs=1e-6)


def _record_of(geom):
    def record(t, spec, d, states, towns, existing_list):
        kind = "stream" if geom.geom_type.endswith("LineString") else "lake"
        return ({"name": t["name"], "kind": kind, "_geom": geom}, "OSM fallback (NHDPlus has no feature of that name)")
    return record


def _r3(monkeypatch, geom, net_end=1060.0):
    _cache_state("Alpha Brook")
    advancing(monkeypatch)
    run, _, attached = _osm_run(monkeypatch, [("MD", "Alpha Brook")], 180.0, net_end=net_end, record=_record_of(geom))
    if net_end is None:
        monkeypatch.setattr(N, "state_fetch", lambda q, *a, **k: ({"elements": [], "osm3s": None, "_fetched_at": None},
                                                                  "m"))
    N.Run.osm_state_pass(run)
    return run, attached, run.osm_queue[0][1]


@pytest.mark.parametrize("parts", [[(0, 1)], [(0, 1), (3.6, 5)], [(0, 1), (7.0, 8)]])
def test_r3_one_part_or_parts_up_to_6_km_apart_are_written(monkeypatch, parts):
    run, attached, row = _r3(monkeypatch, line_parts(*parts))
    assert attached == ["Alpha Brook"] and row["reason"] is None


@pytest.mark.parametrize("parts,words", [
    ([(0, 1), (14.7, 16)], "(parts 14 km apart)"),
    ([(0, 1), (1.5, 2), (42.9, 44), (44.5, 45)], "(parts 41 km apart)"),
])
def test_r3_parts_more_than_10_km_apart_are_not_written(monkeypatch, parts, words):
    run, attached, row = _r3(monkeypatch, line_parts(*parts))
    assert attached == [] and run.feats == {}
    assert row["reason"] == f"no NHD feature; OpenStreetMap has several waters of this name here {words}"
    assert run.osm_remaining == [] and "next run" not in row["reason"]


def test_r3_a_lake_is_not_tested(monkeypatch):
    far = MultiPolygon([Polygon([(-76.6, LAT), (-76.59, LAT), (-76.59, LAT + 0.01)]),
                        Polygon([(-76.2, LAT), (-76.19, LAT), (-76.19, LAT + 0.01)])])
    run, attached, row = _r3(monkeypatch, far)
    assert attached == ["Alpha Brook"] and row["reason"] is None


def test_r3_without_a_wall_a_25_km_join_is_written(monkeypatch):
    run, attached, row = _r3(monkeypatch, line_parts((0, 1), (26, 27)), net_end=None)
    assert attached == ["Alpha Brook"] and row["reason"] is None


def test_r3_the_per_name_fallback_keeps_the_same_rule(monkeypatch):
    geom = line_parts((0, 1), (26, 27))
    monkeypatch.setattr(N, "osm_fallback", lambda *a: ({"name": "Alpha Brook", "kind": "stream", "_geom": geom},
                                                       "OSM fallback (NHDPlus has no feature of that name)"))
    for net_end, written in ((1060.0, False), (None, True)):
        run = SimpleNamespace(args=SimpleNamespace(refresh=False, offline=False), osm_used=0, feats={}, states={},
                              towns={}, existing_list=[], net_end=net_end, attach=lambda *a: None)
        row = {"reason": "no NHD feature"}
        N.Run.osm_one(run, {"state": "MD"}, row)
        assert bool(run.feats) is written
        assert (row["reason"] is None) is written


def test_r3_the_reason_reads_in_public_words():
    row = {"state": "MD", "name": "Cox Creek", "slugs": [],
           "reason": "no NHD flowline or waterbody of that name within 2 km; OpenStreetMap has several waters of this name "
                     "here (parts 26 km apart)"}
    out = N.public_row(row, "2027-01-02")
    assert out["reason"] == ("no NHD flowline or waterbody of that name within 2 km; the map service (OpenStreetMap) has "
                             "several waters of this name in the area on 2027-01-02")
    assert out["reason_detail"] == ["OpenStreetMap has several waters of this name here (parts 26 km apart)"]


# ---------------------------------------------------------------- the file's records, by feature and on every pass

def _osm_water(slug, name, ways, lon, **extra):
    return {"slug": slug, "name": name, "kind": "stream", "state": "MD", "towns": [], "aliases": ["kept alias"],
            "source": "osm", "fallback_for": "nhd", "osm": ways, "gnis_id": None, "comids": [], "nhd_fcodes": [],
            "fetched_at": "2026-12-01T00:00:00Z", "note": "from OpenStreetMap", "targets": 1, "geometry": _geom(lon),
            **extra}


def test_r1b_a_fallback_record_with_the_feature_of_a_file_record_is_set_aside(monkeypatch, tmp_path, capsys):
    old = _osm_water("old-creek-md", "Old Creek", ["w9"], -75.9)
    doc, _, _ = _main(monkeypatch, tmp_path, ["--wall-s", "300"], waters=[old], more=[("New Creek", -75.5, 2)],
                      ways={"New Creek": ["w9"]})
    waters = {w["slug"]: w for w in doc["waters"]}
    assert waters["old-creek-md"] == old and "new-creek-md" not in waters
    row = {N.target_key(r): r for r in doc["targets"]}[("MD", "New Creek")]
    assert row["slugs"] == [] and row["how"] == []
    assert row["reason"].endswith("this water is already on record; the map service's (OpenStreetMap) answer of "
                                  + doc["built"][:10] + " was set aside")
    assert row["reason_detail"] == ["the file holds this OpenStreetMap feature as old-creek-md: the OSM fallback's "
                                    "answer is not used"]
    assert "records set aside, the file's kept: 2 (1 by slug, 1 by feature); rows kept as the file has them: 3; rows " \
           "that gained a record: 0; OSM fallback answers set aside by the file's row: 3" in capsys.readouterr().out


def test_r1b_a_record_that_inherits_a_protected_slug_once_another_is_set_aside_is_set_aside_too(monkeypatch, tmp_path):
    # Pine Creek has the file record's feature and takes its slug first; once it is set aside, Pine Creek North would
    # inherit the slug by name and place
    north = _osm_water("pine-creek-north-md", "Pine Creek North", ["w11"], -76.1)
    doc, _, _ = _main(monkeypatch, tmp_path, ["--wall-s", "300"], waters=[north],
                      more=[("Pine Creek", -76.1, 4), ("Pine Creek North", -76.1, 3)],
                      ways={"Pine Creek": ["w11"], "Pine Creek North": ["w12"]})
    waters = {w["slug"]: w for w in doc["waters"]}
    assert waters["pine-creek-north-md"] == north
    assert not any(s.startswith("pine-creek") and s != "pine-creek-north-md" for s in waters)
    rows = {N.target_key(r): r for r in doc["targets"]}
    for name in ("Pine Creek", "Pine Creek North"):
        assert rows[("MD", name)]["slugs"] == []
        assert rows[("MD", name)]["reason_detail"] == ["a water record of this name is in the file "
                                                       "(pine-creek-north-md): the OSM fallback's answer is not used"]


def test_r1b_a_file_record_with_no_geometry_is_not_replaced(monkeypatch, tmp_path):
    oak = _osm_water("oak-creek-md", "Oak Creek", ["w7"], -75.7)
    del oak["geometry"]
    doc, _, _ = _main(monkeypatch, tmp_path, ["--wall-s", "300"], waters=[oak], more=[("Oak Creek", -75.7, 2)])
    waters = {w["slug"]: w for w in doc["waters"]}
    assert waters["oak-creek-md"] == oak
    row = {N.target_key(r): r for r in doc["targets"]}[("MD", "Oak Creek")]
    assert row["slugs"] == [] and row["reason_detail"] == [
        "a water record of this name is in the file (oak-creek-md): the OSM fallback's answer is not used"]


def test_r1b_the_feature_reason_reads_in_public_words():
    row = {"reason": "no NHD flowline or waterbody of that name within 2 km; the file holds this OpenStreetMap feature "
                     "as old-creek-md: the OSM fallback's answer is not used"}
    assert N.public_row(row, "2027-01-02")["reason"] == (
        "no NHD flowline or waterbody of that name within 2 km; this water is already on record; the map service's "
        "(OpenStreetMap) answer of 2027-01-02 was set aside")


def test_r2_no_mirror_check_when_the_end_passes_while_the_queries_are_built(monkeypatch, capsys):
    clock = advancing(monkeypatch)
    run, mirrors, _ = _osm_run(monkeypatch, [("MA", "Alpha Brook")], 180.0, net_end=1010.0)   # 10 s at the start
    monkeypatch.setattr(N, "state_query", lambda names, box: clock.__setitem__(0, 1011.0) or f"q {names[0]}")
    N.Run.osm_state_pass(run)
    assert mirrors == []
    assert run.osm_states["MA"]["failed"] == "time budget of 10 s used"
    assert "MA: 1 names, 1 asked in 1 query; FAILED (time budget of 10 s used)" in capsys.readouterr().out


def test_r1b_a_fallback_record_set_aside_after_the_hand_records_leaves_a_hand_record_on_the_row(monkeypatch, tmp_path):
    # the file holds Mill Creek (ways w20); the fallback answers Mill Creek far from it, under a free slug; the hand
    # record Old Creek, with the alias Mill Creek, carries w20, so the final slugs free mill-creek-md and the fallback
    # record would take it: the second pass sets it aside, and sets aside the hand record, which has the file record's
    # feature, leaving the file's slug on the row in its place
    mill = _osm_water("mill-creek-md", "Mill Creek", ["w20"], -75.0)
    g = N.shape(mill["geometry"])

    def old_creek():
        return {"name": "Old Creek", "state": "MD", "kind": "stream", "source": "osm", "fallback_for": "nhd",
                "osm": ["w20"], "gnis_id": None, "comids": [], "nhd_fcodes": [], "towns": ["oldtown"], "aliases": [],
                "length_km": 1.4, "bbox": list(g.bounds), "note": "hand record", "fetched_at": "2027-01-02T00:00:00Z",
                "hand": True, "_geom": g, "_targets": [], "_weight": 0, "_slug_towns": Counter(),
                "_key": ("hand", "MD", "old-creek"), "_targets_n": 0}
    spec = {"name": "Old Creek", "state": "MD", "aliases": ["Mill Creek"], "source": "osm", "osm_ways": ["w20"]}
    doc, _, _ = _main(monkeypatch, tmp_path, ["--wall-s", "300"], waters=[mill], more=[("Mill Creek", -76.15, 2)],
                      hand=[(spec, old_creek)])
    waters = {w["slug"]: w for w in doc["waters"]}
    row = {N.target_key(r): r for r in doc["targets"]}[("MD", "Mill Creek")]
    assert row["slugs"] == ["mill-creek-md"]
    assert row["how"] == ["hand record (osm: OSM ways); the file's record of this feature is kept"]
    assert row["reason"] is None and "reason_detail" not in row
    assert not any(w.get("osm") == ["new-Mill Creek"] for w in waters.values())    # the fallback's record: nowhere
    assert waters["mill-creek-md"] == mill and "old-creek-md" not in waters
