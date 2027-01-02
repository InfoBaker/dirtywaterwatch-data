"""The hourly run (--wall-s) adds to data/waters-nhd.json and replaces nothing of it: no record of the file is replaced,
merged away or removed, whatever pass builds the record, and a target whose key has a row in the file writes that row
exactly, gaining only the slugs and explanations of this run's records new to the file. Without --wall-s every pass
writes as before."""
import json
from collections import Counter
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, MultiLineString, Polygon, mapping

from ingest import waters_from_nhd as N

LAT = 39.3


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


def _line(lon):
    return LineString([(lon, LAT), (lon + 0.01, LAT + 0.01)])


def _geom(lon):
    return json.loads(json.dumps(mapping(_line(lon))))


def _water(slug, name, lon, **extra):
    """A record of the file: an NHD one by default (GNIS id in extra)."""
    return {"slug": slug, "name": name, "kind": "stream", "state": "MD", "towns": ["oldtown"], "aliases": ["kept alias"],
            "source": "nhd", "gnis_id": None, "comids": [], "nhd_fcodes": [46006], "fetched_at": "2026-12-01T00:00:00Z",
            "note": "NHD high resolution: 25 flowlines", "length_km": 13.86, "targets": 1, "geometry": _geom(lon), **extra}


def _row(name, slugs, how=None, **extra):
    """A target row of the file."""
    return {"state": "MD", "name": name, "texts": [name], "outfalls": 0, "events": 9, "points": 1, "towns": ["oldtown"],
            "slugs": slugs, "how": how if how is not None else [f"file's way to {s}" for s in slugs],
            "reason": None if slugs else "no NHD flowline or waterbody of that name within 2 km", **extra}


def _target(name, lon, events):
    pt = (round(lon + 0.005, 5), round(LAT + 0.005, 5))         # on _line(lon)
    return N.Target(state="MD", key=f"MD:{N.compact(N.words(name))}", name=name, names=Counter({name: 1}),
                    texts=Counter({name: events}), outfalls=0, events=events, points=Counter({pt: events}),
                    towns=Counter(), sources=Counter(), point_mode=False, refs=[], outfall_points=Counter(),
                    words=N.words(name))


def _main(monkeypatch, tmp_path, argv, waters, rows, targets, nhd=None, osm=None, hand=None, stop=True, existing=None):
    """main on a file of `waters` and `rows`, the targets [(name, lon, events)] in that order and, with stop, a last one
    at which the request budget ends (a partial run, as the hourly one). nhd: {target name: [(gnis id, lon[, name])]},
    the NHDPlus features the points name (each a record built at lon, named as the target unless a name is given);
    osm: {name: [ways]}, the fallback's answers; hand: [(spec, build)]; an nhd entry's fifth item is fields the record
    takes (its geometry under "geom"); existing: the openboatlaunch records."""
    out = tmp_path / "waters-nhd.json"
    out.write_text(json.dumps({"built": "2026-12-01T00:00:00Z", "partial": False, "stats": {}, "problems": [],
                               "skipped": [], "targets": rows, "waters": waters}))
    monkeypatch.setattr(N, "OUT", out)
    todo = [_target(n, lon, e) for n, lon, e in targets] + ([_target("Last Creek", -76.2, 1)] if stop else [])
    monkeypatch.setattr(N, "existing_waters", lambda: dict(existing or {}))
    monkeypatch.setattr(N.S, "load_events", lambda *a, **k: (None, [], None))
    monkeypatch.setattr(N, "collect_targets", lambda existing, events, unplaced=None: (todo, Counter(), {}, Counter(), None))
    http = SimpleNamespace(requests=0, fetched={}, cached={}, failed={}, deadline=None, deadline_reason=None)
    monkeypatch.setattr(N, "Http", lambda *a, **k: http)
    monkeypatch.setattr(N, "States", lambda: SimpleNamespace())
    towns = SimpleNamespace(at=lambda *a: None, canonical=lambda *a: None, along=lambda *a: [])
    monkeypatch.setattr(N, "Towns", lambda h: towns)
    monkeypatch.setattr(N, "Nhd", lambda h, s, t: SimpleNamespace(http=h))
    monkeypatch.setattr(N, "HAND", [spec for spec, _ in hand or []])
    monkeypatch.setattr(N, "build_hand", lambda spec, nhd_, http_: ({sp["name"]: f for sp, f in hand}[spec["name"]](), ""))
    monkeypatch.setattr(N, "validate", lambda recs, states: [])
    blank = {"unplaced": None, "unplaced_with_text": 0, "ids": set()}
    monkeypatch.setattr(N, "evaluate_unplaced", lambda *a: {"before": blank, "after": blank})
    monkeypatch.setattr(N, "evaluate", lambda *a: {"before": blank, "after": blank})
    found = {}                                  # (name, gnis) -> lon of the record

    def point(nhd_, t, lon, lat):
        if t["name"] == "Last Creek":
            raise N.BudgetExhausted("--max-requests 0 used")
        feats = (nhd or {}).get(t["name"])
        if not feats:
            return None, "no NHD flowline or waterbody of that name within 2 km"
        gnis, at, *more = feats[0]
        name = more[0] if more and more[0] else t["name"]
        found[(name, gnis)] = (at, more[1] if len(more) > 1 else {})
        return {"type": "line", "gnis_id": gnis, "gnis_name": name}, f"NLDI position GNIS {gnis} (40 m)"
    monkeypatch.setattr(N, "resolve_point", point)

    def build(nhd_, state, c):
        at, extra = found[(c["gnis_name"], c["gnis_id"])]
        extra = dict(extra)
        g = extra.pop("geom", None) or MultiLineString([list(_line(at).coords)])
        return {"name": c["gnis_name"], "kind": "stream", "state": state, "towns": ["newtown"], "aliases": [],
                "_geom": g, "length_km": 0.02, "area_km2": None, "bbox": list(g.bounds), "source": "nhd",
                "gnis_id": c["gnis_id"], "comids": [9000001], "nhd_fcodes": [46006], "note": "NHDPlus V2.1: 1 flowline",
                "fetched_at": "2027-01-02T00:00:00Z", **extra}
    monkeypatch.setattr(N, "build_feature", build)
    monkeypatch.setattr(N, "mirror_order", lambda **k: ["m"])
    monkeypatch.setattr(N, "state_fetch", lambda q, *a, **k: ({"elements": [], "osm3s": None, "_fetched_at": None}, "m"))
    monkeypatch.setattr(N, "osm_spec", lambda t, towns_: {"key": f"k-{t['name']}", "name": t["name"],
                                                          "box": (0.0, 0.0, 1.0, 1.0), "osm_names": []})

    def record(t, spec, d, states, towns_, existing_list):
        if t["name"] not in (osm or {}):
            return None, "no OSM feature of that name near the points"
        (lon, lat), = t["points"]
        g = MultiLineString([[(lon - 0.005, lat - 0.005), (lon + 0.005, lat + 0.005)]])
        return ({"name": t["name"], "kind": "stream", "state": "MD", "towns": ["newtown"], "aliases": [], "_geom": g,
                 "length_km": 1.4, "bbox": list(g.bounds), "source": "osm", "fallback_for": "nhd", "gnis_id": None,
                 "comids": [], "nhd_fcodes": [], "osm": osm[t["name"]], "note": "new",
                 "fetched_at": "2027-01-02T00:00:00Z"}, "OSM fallback (NHDPlus has no feature of that name)")
    monkeypatch.setattr(N, "osm_record", record)
    assert N.main(argv) == 0
    doc = json.loads(out.read_text())
    return doc, {w["slug"]: w for w in doc["waters"]}, {N.target_key(r): r for r in doc["targets"]}


WALL = ["--wall-s", "300"]


# ---------------------------------------------------------------- V1: no record of the file is replaced

def test_an_nhdplus_record_that_takes_a_file_slug_leaves_the_file_record_and_row_exactly(monkeypatch, tmp_path):
    # a high-resolution record and a hand record; the run's NHDPlus records are other features of the name at the same
    # place, so each inherits the file's slug by name and place (assign_slugs)
    hr = _water("tarabusi-creek-md", "Tarabusi Creek", -76.0, gnis_id="111")
    hand = _water("scajaquada-creek-md", "Scajaquada Creek", -75.8, gnis_id="121", hand=True, length_km=24.33)
    rows = [_row("Tarabusi Creek", ["tarabusi-creek-md"]), _row("Scajaquada Creek", ["scajaquada-creek-md"])]
    targets = [("Tarabusi Creek", -76.0, 5), ("Scajaquada Creek", -75.8, 4)]
    nhd = {"Tarabusi Creek": [("112", -76.0)], "Scajaquada Creek": [("122", -75.8)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [hr, hand], rows, targets, nhd)
    assert waters["tarabusi-creek-md"] == hr and waters["scajaquada-creek-md"] == hand
    assert set(waters) == {"tarabusi-creek-md", "scajaquada-creek-md"}
    for r in rows:
        assert got[N.target_key(r)] == r
    _, base, _ = _main(monkeypatch, tmp_path, [], [hr, hand], rows, targets, nhd)
    assert base["tarabusi-creek-md"]["gnis_id"] == "112" and base["tarabusi-creek-md"]["length_km"] == 0.02
    assert base["scajaquada-creek-md"]["gnis_id"] == "122" and "hand" not in base["scajaquada-creek-md"]


def test_an_nhdplus_record_with_a_free_slug_and_a_file_feature_is_set_aside(monkeypatch, tmp_path):
    little = _water("little-run-md", "Little Run", -75.6, gnis_id="333")
    targets = [("Big Run", -75.6, 3)]
    nhd = {"Big Run": [("333", -75.6)]}                   # the file's feature under another name
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [little], [], targets, nhd)
    assert waters == {"little-run-md": little}             # no alias added, no slug_aliases, nothing else written
    row = got[("MD", "Big Run")]
    assert row["slugs"] == ["little-run-md"] and row["reason"] is None
    assert row["how"] == ["NLDI position GNIS 333 (40 m); the file's record of this feature is kept"]
    _, base, _ = _main(monkeypatch, tmp_path, [], [little], [], targets, nhd)
    assert set(base) == {"big-run-md"} and "little-run-md" in base["big-run-md"]["slug_aliases"]


def test_two_file_records_the_run_would_merge_by_feature_both_stay(monkeypatch, tmp_path):
    a = _water("a-creek-md", "A Creek", -75.4, gnis_id="444")
    b = _water("b-creek-md", "B Creek", -75.2, gnis_id="555")
    targets = [("B Creek", -75.2, 3)]
    nhd = {"B Creek": [("444", -75.2)]}                   # B Creek's place and name, A Creek's feature
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [a, b], [], targets, nhd)
    assert waters == {"a-creek-md": a, "b-creek-md": b}
    _, base, _ = _main(monkeypatch, tmp_path, [], [a, b], [], targets, nhd)
    assert set(base) == {"b-creek-md"} and base["b-creek-md"]["gnis_id"] == "444"


def test_a_hand_record_the_run_rebuilds_stays_as_the_file_has_it(monkeypatch, tmp_path):
    elk = _water("elk-run-md", "Elk Run", -75.0, source="osm", fallback_for="nhd", osm=["w5"], hand=True,
                 note="hand record")
    rows = [_row("Elk Run", ["elk-run-md"], how=["hand record (osm: OSM ways)"])]
    g = MultiLineString([list(_line(-75.0).coords), list(_line(-74.98).coords)])

    def rebuilt():
        return {"name": "Elk Run", "state": "MD", "kind": "stream", "source": "osm", "fallback_for": "nhd",
                "osm": ["w5"], "gnis_id": None, "comids": [], "nhd_fcodes": [], "towns": ["newtown"], "aliases": [],
                "length_km": 3.1, "bbox": list(g.bounds), "note": "hand record", "fetched_at": "2027-01-02T00:00:00Z",
                "hand": True, "_geom": g, "_targets": [], "_weight": 0, "_slug_towns": Counter(),
                "_key": ("hand", "MD", "elk-run"), "_targets_n": 0}
    spec = {"name": "Elk Run", "state": "MD", "source": "osm", "osm_ways": ["w5"]}
    targets = [("Elk Run", -75.0, 6)]
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [elk], rows, targets, hand=[(spec, rebuilt)])
    assert waters == {"elk-run-md": elk} and waters["elk-run-md"]["hand"] is True
    assert got[("MD", "Elk Run")] == rows[0]
    _, base, _ = _main(monkeypatch, tmp_path, [], [elk], rows, targets, hand=[(spec, rebuilt)])
    assert base["elk-run-md"]["length_km"] == 3.1 and base["elk-run-md"]["fetched_at"] == "2027-01-02T00:00:00Z"


def test_a_new_record_with_a_free_slug_and_a_new_feature_is_written_as_without_a_wall(monkeypatch, tmp_path):
    old = _water("old-creek-md", "Old Creek", -74.6, gnis_id="901")
    targets = [("Fresh Creek", -74.4, 3)]
    nhd = {"Fresh Creek": [("902", -74.4)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [old], [], targets, nhd)
    _, base, base_rows = _main(monkeypatch, tmp_path, [], [old], [], targets, nhd)
    assert waters["old-creek-md"] == old and set(waters) == {"old-creek-md", "fresh-creek-md"}
    drop = {"fetched_at"}
    assert {k: v for k, v in waters["fresh-creek-md"].items() if k not in drop} == \
        {k: v for k, v in base["fresh-creek-md"].items() if k not in drop}
    assert got[("MD", "Fresh Creek")] == base_rows[("MD", "Fresh Creek")]


# ---------------------------------------------------------------- V2: a row of the file keeps all it has

def test_a_row_with_reaches_and_outfalls_gains_a_new_place_and_keeps_every_field(monkeypatch, tmp_path):
    crooked = _water("crooked-creek-md", "Crooked Creek", -76.3, gnis_id="661")
    row = _row("Crooked Creek", ["crooked-creek-md"], outfalls=7, permits=["MD0001", "MD0002"], define_by="reach",
               defined_by="reach", reach_slugs={"02060003001234": "crooked-creek-md"}, outfall_ref=["MD0001", "001"],
               notes=["EPA reach 02060003001234"])
    targets = [("Crooked Creek", -75.3, 12)]             # reports from another place of the name
    nhd = {"Crooked Creek": [("662", -75.3)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [crooked], [row], targets, nhd)
    assert waters["crooked-creek-md"] == crooked
    new = [s for s in waters if s != "crooked-creek-md"]
    assert len(new) == 1 and new[0].startswith("crooked-creek-") and waters[new[0]]["gnis_id"] == "662"
    written = got[("MD", "Crooked Creek")]
    assert written == {**row, "slugs": ["crooked-creek-md", new[0]],
                       "how": row["how"] + ["NLDI position GNIS 662 (40 m)"]}
    assert list(written) == list(row)                     # the file's fields in the file's order
    _, _, base_rows = _main(monkeypatch, tmp_path, [], [crooked], [row], targets, nhd)
    assert base_rows[("MD", "Crooked Creek")]["outfalls"] == 0 and "reach_slugs" not in base_rows[("MD", "Crooked Creek")]


def test_a_row_of_five_slugs_whose_run_finds_two_is_the_file_row(monkeypatch, tmp_path):
    mills = [_water(f"mill-creek-{t}-md", "Mill Creek", -76.6 + i * 0.1, gnis_id=f"70{i}")
             for i, t in enumerate(["a", "b", "c", "d", "e"])]
    row = _row("Mill Creek", [w["slug"] for w in mills], outfalls=3)
    targets = [("Mill Creek", -76.6, 20)]
    nhd = {"Mill Creek": [("700", -76.6)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, mills, [row], targets, nhd)
    assert got[("MD", "Mill Creek")] == row
    assert waters == {w["slug"]: w for w in mills}
    _, _, base_rows = _main(monkeypatch, tmp_path, [], mills, [row], targets, nhd)
    assert base_rows[("MD", "Mill Creek")]["slugs"] == ["mill-creek-a-md"]


def test_a_reason_row_the_run_maps_gains_and_one_it_does_not_map_is_the_file_row(monkeypatch, tmp_path):
    fox = _row("Fox Run", [], reason_detail=["not cached (--offline)"], outfalls=2)
    hen = _row("Hen Run", [], outfalls=1)
    targets = [("Fox Run", -74.0, 4), ("Hen Run", -73.8, 2)]
    nhd = {"Fox Run": [("950", -74.0)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [], [fox, hen], targets, nhd)
    assert set(waters) == {"fox-run-md"}
    assert got[("MD", "Fox Run")] == {**{k: v for k, v in fox.items() if k != "reason_detail"}, "slugs": ["fox-run-md"],
                                      "how": ["NLDI position GNIS 950 (40 m)"], "reason": None}
    assert got[("MD", "Hen Run")] == hen
    _, _, base_rows = _main(monkeypatch, tmp_path, [], [], [fox, hen], targets, nhd)
    assert base_rows[("MD", "Hen Run")] != hen                  # without a wall the run's reason row replaces it


def test_a_slug_taken_by_another_feature_leaves_no_slug_and_gives_the_reason(monkeypatch, tmp_path):
    otter = _water("otter-creek-md", "Otter Creek", -73.6, gnis_id="801")
    targets = [("Otter Creek", -73.6, 5)]
    nhd = {"Otter Creek": [("802", -73.6)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [otter], [], targets, nhd)
    assert waters == {"otter-creek-md": otter}
    row = got[("MD", "Otter Creek")]
    assert row["slugs"] == [] and row["how"] == []
    assert row["reason"] == "a water of this name is already on record"
    assert row["reason_detail"] == ["a water record of this name is in the file (otter-creek-md): this run's record is "
                                    "not used"]


def test_the_reason_reads_in_public_words():
    row = {"reason": "no NHD flowline or waterbody of that name within 2 km; a water record of this name is in the file "
                     "(otter-creek-md): this run's record is not used"}
    out = N.public_row(row, "2027-01-02")
    assert out["reason"] == "no NHD flowline or waterbody of that name within 2 km; a water of this name is already on " \
                            "record"
    assert out["reason_detail"] == ["a water record of this name is in the file (otter-creek-md): this run's record is "
                                    "not used"]


# ---------------------------------------------------------------- V3: the count line, and the file's form

def test_the_count_line_gives_the_five_numbers(monkeypatch, tmp_path, capsys):
    waters = [_water("tarabusi-creek-md", "Tarabusi Creek", -76.0, gnis_id="111"),     # by slug
              _water("little-run-md", "Little Run", -75.6, gnis_id="333"),             # by feature
              _water("crooked-creek-md", "Crooked Creek", -76.3, gnis_id="661"),
              _water("cox-creek-md", "Cox Creek", -74.2, source="osm", fallback_for="nhd", osm=["w1"])]
    rows = [_row("Tarabusi Creek", ["tarabusi-creek-md"]), _row("Crooked Creek", ["crooked-creek-md"]),
            _row("Cox Creek", ["cox-creek-md"]), _row("Hen Run", [])]
    targets = [("Tarabusi Creek", -76.0, 9), ("Big Run", -75.6, 8), ("Crooked Creek", -75.3, 7), ("Cox Creek", -74.2, 6),
               ("Hen Run", -73.8, 5)]
    nhd = {"Tarabusi Creek": [("112", -76.0)], "Big Run": [("333", -75.6)], "Crooked Creek": [("662", -75.3)]}
    _main(monkeypatch, tmp_path, WALL, waters, rows, targets, nhd, osm={"Cox Creek": ["w1"]})
    out = capsys.readouterr().out
    assert "  records set aside, the file's kept: 2 (1 by slug, 1 by feature); rows kept as the file has them: 3; " \
           "rows that gained a record: 1; OSM fallback answers set aside by the file's row: 1\n" in out
    assert "OSM fallback answers set aside, the file's records kept" not in out
    _main(monkeypatch, tmp_path, [], waters, rows, targets, nhd, osm={"Cox Creek": ["w1"]})
    assert "set aside" not in capsys.readouterr().out


def test_no_working_key_is_written(monkeypatch, tmp_path):
    waters = [_water("little-run-md", "Little Run", -75.6, gnis_id="333"),
              _water("otter-creek-md", "Otter Creek", -73.6, gnis_id="801"),
              _water("crooked-creek-md", "Crooked Creek", -76.3, gnis_id="661")]
    rows = [_row("Crooked Creek", ["crooked-creek-md"], define_by="reach", defined_by="reach", permits=[])]
    targets = [("Big Run", -75.6, 8), ("Otter Creek", -73.6, 7), ("Crooked Creek", -75.3, 6)]
    nhd = {"Big Run": [("333", -75.6)], "Otter Creek": [("802", -73.6)], "Crooked Creek": [("662", -75.3)]}
    doc, _, _ = _main(monkeypatch, tmp_path, WALL, waters, rows, targets, nhd)

    def keys(x):
        if isinstance(x, dict):
            for k, v in x.items():
                yield k
                yield from keys(v)
        elif isinstance(x, list):
            for v in x:
                yield from keys(v)
    assert not [k for k in keys(doc) if str(k).startswith("_")]


# ---------------------------------------------------------------- the run's set and the slugs, the hand records

def test_a_record_with_a_file_feature_holds_its_place_so_a_new_record_keeps_the_slug_it_gets_without_a_wall(
        monkeypatch, tmp_path):
    # the run builds Sparkill Creek again (the file's feature) and a second Sparkill Creek 200 m from it (a tributary
    # target's record): the second takes the town slug, as without a wall, and the tributary's reason row gains it
    spark = _water("sparkill-creek-md", "Sparkill Creek", -73.9, gnis_id="965946")
    rows = [_row("Sparkill Creek", ["sparkill-creek-md"]), _row("Sparkill Tributary", [])]
    targets = [("Sparkill Creek", -73.9, 9), ("Sparkill Tributary", -73.897, 3)]
    nhd = {"Sparkill Creek": [("965946", -73.9)], "Sparkill Tributary": [("880777", -73.897, "Sparkill Creek")]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [spark], rows, targets, nhd)
    _, base, _ = _main(monkeypatch, tmp_path, [], [spark], rows, targets, nhd)
    new = [s for s, w in base.items() if w["gnis_id"] == "880777"]
    assert len(new) == 1 and new[0] != "sparkill-creek-md"
    assert waters["sparkill-creek-md"] == spark and set(waters) == {"sparkill-creek-md", new[0]}
    drop = {"fetched_at"}
    assert {k: v for k, v in waters[new[0]].items() if k not in drop} == \
        {k: v for k, v in base[new[0]].items() if k not in drop}
    assert got[("MD", "Sparkill Creek")] == rows[0]
    assert got[("MD", "Sparkill Tributary")]["slugs"] == [new[0]]


def test_the_hand_pass_sees_the_name_carried_by_a_record_with_a_file_feature_as_without_a_wall(monkeypatch, tmp_path,
                                                                                                capsys):
    jen = _water("jennings-run-md", "Jennings Run", -73.0, gnis_id="585223")
    rows = [_row("Jennings Run", ["jennings-run-md"])]
    built = []

    def hand_build():
        built.append(1)
        raise AssertionError("the hand record is built")
    spec = {"name": "Jennings Run", "state": "MD", "source": "nhd", "gnis_id": "585223"}
    for argv in (WALL, []):
        doc, waters, got = _main(monkeypatch, tmp_path, argv, [jen], rows, [("Jennings Run", -73.0, 4)],
                                 {"Jennings Run": [("585223", -73.0)]}, hand=[(spec, hand_build)])
        assert "hand record Jennings Run (MD) not needed: this run's Jennings Run already carries the name" in \
            capsys.readouterr().out
    assert built == []
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [jen], rows, [("Jennings Run", -73.0, 4)],
                             {"Jennings Run": [("585223", -73.0)]}, hand=[(spec, hand_build)])
    assert waters == {"jennings-run-md": jen} and got[("MD", "Jennings Run")] == rows[0]


# ---------------------------------------------------------------- every row of the file, stopped or not

def test_a_wall_run_that_reaches_every_target_keeps_every_row_of_the_file(monkeypatch, tmp_path, capsys):
    deer = _water("deer-creek-md", "Deer Creek", -72.6, gnis_id="611")
    outside = [_row("Deer Creek", ["deer-creek-md"], outfalls=4, permits=["MD0021"], define_by="reach",
                    defined_by="reach", reach_slugs={"02060003000111": "deer-creek-md"}),
               _row("Deer Creek", ["deer-creek-md"], **{"from": "reports", "reports": 6})]
    rows = outside + [_row("Hen Run", [], outfalls=1)]
    targets = [("Hen Run", -73.8, 2), ("Fresh Creek", -74.4, 3)]
    nhd = {"Fresh Creek": [("902", -74.4)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [deer], rows, targets, nhd, stop=False)
    assert "stopped" not in doc["stats"] and doc["partial"] is False
    assert "warning" not in doc["stats"]["write"]
    for r in rows:
        assert got[N.target_key(r)] == r
    assert doc["targets"][:3] == rows and waters["deer-creek-md"] == deer
    assert got[("MD", "Fresh Creek")]["slugs"] == ["fresh-creek-md"]
    _, _, base_rows = _main(monkeypatch, tmp_path, [], [deer], rows, targets, nhd, stop=False)
    assert set(base_rows) == {("MD", "Hen Run"), ("MD", "Fresh Creek")}     # without a wall the run's rows alone


# ---------------------------------------------------------------- the final rechecks, the file's records as read

KM = 1 / 86.1                                             # degrees of longitude per km at LAT


def _east(lon, km):
    return LineString([(lon, LAT), (lon + km * KM, LAT)])


def _recheck_world(monkeypatch):
    """The outlines the rechecks measure against: two rivers and a lake of openboatlaunch's."""
    lake = Polygon([(-71.0, LAT), (-70.99, LAT), (-70.99, LAT + 0.01), (-71.0, LAT + 0.01)])
    outlines = {"sand-river-md": _east(-72.0, 2), "fox-river-md": _east(-71.5, 1), "elm-river-main-md": _east(-70.5, 1),
                "big-lake-md": lake}
    monkeypatch.setattr(N.S, "water_geometry", lambda slug, waters=None: outlines.get(slug))
    return {"big-lake-md": {"slug": "big-lake-md", "name": "Big Lake", "kind": "lake", "state": "MD",
                            "bbox": list(lake.bounds)}}, lake


def test_the_rechecks_change_no_record_or_row_of_the_file_and_drop_a_new_record_with_its_gain(monkeypatch, tmp_path):
    existing, lake = _recheck_world(monkeypatch)
    cut = {**_water("sand-river-lower-md", "Sand River", -72.0, covers_part_of="sand-river-md", length_km=5.0),
           "geometry": mapping(_east(-72.0, 5))}            # 2 of its 5 km on the river: recut
    gone = {**_water("fox-river-upper-md", "Fox River", -71.5, covers_part_of="fox-river-md", length_km=1.0),
            "geometry": mapping(_east(-71.5, 1))}           # wholly on the river: dropped
    copy = {**_water("pine-pond-md", "Pine Pond", -71.0, source="osm", fallback_for="nhd", osm=["w40"], kind="lake"),
            "geometry": mapping(lake), "bbox": list(lake.bounds)}       # on openboatlaunch's lake: dropped
    cut, gone, copy = json.loads(json.dumps([cut, gone, copy]))       # as the file holds them
    rows = [_row("Sand River", ["sand-river-lower-md"]),
            _row("Fox River", ["fox-river-upper-md"], reach_slugs={"02070001000001": "fox-river-upper-md"}),
            _row("Pine Pond", ["pine-pond-md"]), _row("Elm River", [])]
    targets = [("Elm River", -70.5, 4)]
    nhd = {"Elm River": [("990", -70.5, None, {"covers_part_of": "elm-river-main-md",
                                              "geom": MultiLineString([list(_east(-70.5, 1).coords)])})]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [cut, gone, copy], rows, targets, nhd, existing=existing)
    assert waters == {"sand-river-lower-md": cut, "fox-river-upper-md": gone, "pine-pond-md": copy}
    assert [w["slug"] for w in doc["waters"]] == ["sand-river-lower-md", "fox-river-upper-md", "pine-pond-md"]
    for r in rows:                                        # Elm River's new record is dropped: no gain
        assert got[N.target_key(r)] == r
    assert any(p.startswith("elm-river-") and "dropped" in p for p in doc["problems"])
    _, base, base_rows = _main(monkeypatch, tmp_path, [], [cut, gone, copy], rows, targets, nhd, existing=existing)
    assert set(base) == {"sand-river-lower-md"} and base["sand-river-lower-md"]["length_km"] < 5.0
    assert base_rows[("MD", "Fox River")]["slugs"] == ["fox-river-md"]
    assert base_rows[("MD", "Fox River")]["reach_slugs"] == {"02070001000001": "fox-river-md"}
    assert base_rows[("MD", "Pine Pond")]["slugs"] == ["big-lake-md"]
    assert base_rows[("MD", "Elm River")]["slugs"] == ["elm-river-main-md"]


def test_two_file_records_of_one_feature_both_stay_and_the_row_names_one_the_file_holds(monkeypatch, tmp_path):
    a = _water("a-creek-md", "A Creek", -75.4, gnis_id="444")
    b = {**_water("b-creek-md", "B Creek", -75.2, gnis_id="444"), "fetched_at": "2026-12-20T00:00:00Z"}
    targets = [("Gum Creek", -75.0, 3)]
    nhd = {"Gum Creek": [("444", -75.0)]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [a, b], [], targets, nhd)
    assert doc["waters"] == [a, b]                        # the file's records as read, in its order
    assert got[("MD", "Gum Creek")]["slugs"] == ["a-creek-md"]
    _, base, _ = _main(monkeypatch, tmp_path, [], [a, b], [], targets, nhd)
    assert "a-creek-md" not in base                        # without a wall merge_waters keeps one record of a feature


def test_rebuild_with_a_wall_is_refused(monkeypatch, tmp_path, capsys):
    def no_run(*a, **k):
        raise AssertionError("the run started")
    monkeypatch.setattr(N, "OUT", tmp_path / "waters-nhd.json")
    monkeypatch.setattr(N, "existing_waters", no_run)
    with pytest.raises(SystemExit):
        N.main(["--wall-s", "300", "--rebuild"])
    assert "--rebuild would drop the records of the file that a run with --wall-s keeps" in capsys.readouterr().err


def test_a_new_record_the_recheck_cuts_and_keeps_is_written_cut_and_the_file_row_gains_it(monkeypatch, tmp_path):
    existing, _ = _recheck_world(monkeypatch)
    rows = [_row("Elm River", [])]
    nhd = {"Elm River": [("991", -72.0, None, {"covers_part_of": "sand-river-md", "length_km": 5.0,
                                              "geom": MultiLineString([list(_east(-72.0, 5).coords)])})]}
    doc, waters, got = _main(monkeypatch, tmp_path, WALL, [], rows, [("Elm River", -72.0, 4)], nhd, existing=existing)
    (slug, rec), = waters.items()                          # 2 of its 5 km on the river: recut, under its slug
    assert rec["covers_part_of"] == "sand-river-md" and 1.0 <= rec["length_km"] < 5.0
    assert got[("MD", "Elm River")] == {**rows[0], "slugs": [slug], "how": ["NLDI position GNIS 991 (40 m)"],
                                        "reason": None}
    assert any(p.startswith(f"{slug}: recut") for p in doc["problems"])


@pytest.mark.parametrize("more", [["--osm-only"], ["--state", "MD"], ["--names", "names.json", "--state", "MD"],
                                  ["--tidy", "--state", "MD"]])
def test_the_other_builds_are_refused_with_a_wall(monkeypatch, tmp_path, capsys, more):
    def no_run(*a, **k):
        raise AssertionError("the run started")
    monkeypatch.setattr(N, "OUT", tmp_path / "waters-nhd.json")
    for name in ("existing_waters", "osm_only", "state_main", "names_main", "tidy_main"):
        monkeypatch.setattr(N, name, no_run)
    with pytest.raises(SystemExit):
        N.main(["--budget-s", "150", "--wall-s", "300"] + more)
    assert "a run with --wall-s keeps every record and row of the file; --osm-only, --state, --names and --tidy builds " \
           "are run without it" in capsys.readouterr().err


def test_the_hourly_form_still_runs(monkeypatch, tmp_path):
    rows = [_row("Hen Run", [])]
    doc, waters, got = _main(monkeypatch, tmp_path, ["--budget-s", "150", "--wall-s", "300"], [], rows,
                             [("Fresh Creek", -74.4, 3)], {"Fresh Creek": [("902", -74.4)]})
    assert set(waters) == {"fresh-creek-md"} and got[("MD", "Hen Run")] == rows[0]
