"""Durkees Run at Lafayette (ties follow-ups of 2026-12-07): IDEM's CSO layer and the City of Lafayette's CSO Long Term
Control Plan name Durkee's Run as the receiving stream of Lafayette's outfalls 009, 011 and 012 (IN0032468), which had no
record of that name. The record is a hand record (ingest/waters_from_nhd.py HAND) from the unnamed USGS NHD
high-resolution line the outfalls lie on, and it holds NHDPlus V2.1's unnamed flowline 10204849, the same stream: the
automatic record of that flowline (unnamed-stream-near-fairfield-in) is merged into it, its slug kept in slug_aliases,
so one report colours one water (review of 2026-12-07, P1). Data tests on the files as committed and the resolver's
rules; no network.
Run from pipeline/: python -m pytest tests/test_durkees_run.py -q
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from common import DATA_DIR, event, load_outfall_registry  # noqa: E402
from ingest import waters_from_nhd as W  # noqa: E402

SLUG = "durkees-run-in"
OLD = "unnamed-stream-near-fairfield-in"            # NHDPlus V2.1's unnamed flowline 10204849, the same stream
NAMES_FILE = "research/in/receiving-waters-followup-2026-12-07.json"
LTCP = "https://www.lafayette.in.gov/DocumentCenter/View/4455"
# IDEM's points for the three outfalls (data/outfalls-in.json) and how far the record may lie from each
OUTFALLS = {"009": (40.401811234617924, -86.91057036112528, 15), "011": (40.39888900000005, -86.88166699999994, 35),
            "012": (40.39872000000002, -86.879556, 15)}
# the line's ends in the NHD high-resolution flowlines (layer 6, read 2026-12-07): the outlet of the City's Durkees Run
# Stormwater Park, and the node where the stream meets the Wabash River's flowlines (GNIS 449850, artificial paths
# {9fec2caa-29f2-47a8-b9b7-612caf2edf14} and {54e0d997-20a7-448c-b32a-da4c014a6fba})
HEAD = (-86.87649264743169, 40.400075176764695)
MOUTH = (-86.91185507692367, 40.40377029359238)
END_M = 5


@pytest.fixture(scope="module")
def waters():
    return S.load_waters()


@pytest.fixture(scope="module")
def resolver(waters):
    S._STATES = S.derive_states(waters, S.load_rules())
    return S.make_resolver(waters)


@pytest.fixture(scope="module")
def registry():
    return {(o["npdes_permit"], o["outfall"]): o for o in load_outfall_registry(provisional=False)}


def _m(lat0):
    k = math.cos(math.radians(lat0))
    return lambda lon, lat: (lon * 111320 * k, lat * 110540)


def _metres(geom: dict, lat: float, lon: float) -> float:
    import numpy as np
    from shapely import transform
    from shapely.geometry import Point, shape
    k = math.cos(math.radians(lat))
    m = transform(shape(geom), lambda a: np.column_stack([(a[:, 0] - lon) * 111320 * k, (a[:, 1] - lat) * 110540]))
    return m.distance(Point(0, 0))


def test_the_record_is_a_hand_record_from_the_nhd_line_at_the_outfalls(waters):
    w = waters[SLUG]
    assert (w["name"], w["kind"], w["state"], w.get("hand"), w["source"], w.get("gnis_id")) == \
        ("Durkees Run", "stream", "IN", True, "nhd", None)
    assert w["note"].startswith("USGS National Hydrography Dataset, high resolution") and "Hand record:" in w["note"]
    for url in ("https://services5.arcgis.com/w1CjlfkUGYWS5MJd/arcgis/rest/services/CSO_Locations_Map_WFL1/FeatureServer/0",
                LTCP, "https://lafayette.in.gov/2084/Durkees-Run-Stormwater-Park",
                "https://tippecanoehistory.org/finding-aids/enchanting-mysterious-durkees-run/"):
        assert url in w["note"], url
    assert "INB0823_T1002" in w["note"] and "10204849" in w["note"]       # IDEM's unnamed unit, NHDPlus's flowline
    assert "table 1.2-1" in w["note"]                                      # the City's plan names the run for the three
    for oid, (lat, lon, within) in OUTFALLS.items():
        assert _metres(S.water_geometry(SLUG, waters), lat, lon) <= within, oid
    assert 3.5 <= w["length_km"] <= 4.0
    assert "Durkee's Run" in w["aliases"]                                  # the hand alias (data/water-aliases.json)


def test_the_line_is_connected_from_the_park_outlet_to_the_wabash(waters):
    """Review of 2026-12-07, P2: the record is one connected line whose upstream end is the park's outlet and whose
    downstream end is on the Wabash River, within a few metres of its flowlines' node and of the Wabash record when its
    outline is on this machine (openboatlaunch, OBL_WATER_DIR)."""
    from shapely.geometry import LineString, Point, shape
    from shapely.ops import linemerge
    g = shape(S.water_geometry(SLUG, waters))
    line = linemerge(g) if g.geom_type == "MultiLineString" else g
    assert line.geom_type == "LineString", "the record's line is not connected"
    first, last = line.coords[0], line.coords[-1]
    m = _m(MOUTH[1])
    assert math.dist(m(*first), m(*HEAD)) <= END_M and math.dist(m(*last), m(*MOUTH)) <= END_M
    assert LineString([m(*c) for c in line.coords]).length / 1000 == pytest.approx(3.75, abs=0.15)
    wabash = S.water_geometry("wabash-river-in", waters)
    if wabash is None:
        pytest.skip("the Wabash River's openboatlaunch outline is not on this machine (OBL_WATER_DIR)")
    assert wabash.distance(Point(*last)) * 111_320 <= END_M
    assert wabash.distance(Point(*first)) * 111_320 > 1000              # the head is the park, not the river


def test_the_spec_is_scoped_to_its_names_file_holds_the_nhdplus_flowline_and_cites_its_sources():
    spec = [h for h in W.HAND if h["state"] == "IN" and h["name"] == "Durkees Run"]
    assert len(spec) == 1
    h = spec[0]
    assert h["names_file"] == NAMES_FILE and (W.ROOT / NAMES_FILE).exists()
    assert h["service"] == "hr" and len(h["pids"]) == len(set(h["pids"])) == 27 and not h.get("gnis_id")
    assert h["near"] == pytest.approx((OUTFALLS["012"][1], OUTFALLS["012"][0]), abs=1e-9)    # outfall 012's point
    assert W.held_comids(h) == [10204849] and not h.get("supersede")


# ------------------------------------------------------------------ one stream, one record (review 2026-12-07, P1)

def test_the_automatic_record_of_the_same_stream_is_merged_into_it(waters):
    """The file holds one record of the stream: NHDPlus's unnamed flowline 10204849 is this record's (comids, the
    feature's identity), and the slug of the automatic record it replaced resolves to it (slug_aliases), so events,
    outfall rows and pages that name the old slug follow it."""
    doc = json.loads((DATA_DIR / "waters-nhd.json").read_text())
    rows = [w for w in doc["waters"] if 10204849 in (w.get("comids") or [])]
    assert [w["slug"] for w in rows] == [SLUG]
    assert OLD not in waters and waters[SLUG]["slug_aliases"] == [OLD] and waters[SLUG]["comids"] == [10204849]
    assert S.SLUG_ALIASES.get(OLD) == SLUG
    assert W.water_identity(rows[0]) == ("IN", "comids", (10204849,))
    assert len(doc["waters"]) == doc["count"]


def test_a_run_absorbs_the_automatic_record_of_the_flowlines_a_hand_record_holds(monkeypatch):
    """A full Indiana build's automatic pass makes a record of the NHDPlus flowline at outfall 022 ('Unnamed stream near
    Fairfield'), named by EPA's reach code and NHDPlus id for 022 (_epa); the hand record that holds that flowline
    (comids) replaces it in the same run, as a superseded record is replaced: its targets and its EPA association go to
    the hand record, which keeps its slug (assign_slugs, from the file's records: previous_slugs), and the finished
    target row maps the reach and the COMID to durkees-run-in (finish_rows: reach_slugs, which ingest.outfall_waters'
    reach step reads). Review of 2026-12-07, P2: the mapping was lost."""
    from shapely.geometry import LineString
    auto = {"name": "Unnamed stream near Fairfield", "state": "IN", "comids": [10204849], "aliases": [], "gnis_id": None,
            "length_km": 3.89, "_targets": [], "_weight": 1, "_geom": LineString([(0, 0), (1, 1)])}
    other = {"name": "Unnamed stream near Elsewhere", "state": "IN", "comids": [10204849, 99], "aliases": [],
             "length_km": 1.0, "_targets": [], "_geom": LineString([(5, 5), (6, 6)])}
    row = {"_key": "IN-022", "state": "IN", "name": None, "texts": ["unnamed outfall IN0032468 022"], "outfalls": 1,
           "events": 0, "points": 1, "towns": ["Lafayette"], "slugs": [], "how": ["NLDI position COMID 10204849"],
           "reason": None, "define_by": "unnamed", "defined_by": "unnamed", "permits": ["IN0032468"],
           "outfall_ref": ["IN0032468", "022"], "_recs": [auto], "_epa": [(["05120108001011", "10204849"], auto)]}
    auto["_targets"] = [row]
    rec = {"name": "Durkees Run", "state": "IN", "aliases": [], "source": "nhd", "comids": [10204849], "gnis_id": None,
           "hand": True, "_key": ("hand", "IN", "durkees-run"), "_targets": [], "_weight": 0,
           "_geom": LineString([(0, 0), (1, 1.01)])}
    spec = {"name": "Durkees Run", "state": "IN", "kind": "stream", "source": "nhd", "service": "hr",
            "comids": [10204849], "why": "x"}
    monkeypatch.setattr(W, "HAND", [spec])
    monkeypatch.setattr(W, "build_hand", lambda s, *a: (rec, ""))

    def attach(r, rw, t, how):
        r["_targets"].append(rw)
        rw["_recs"].append(r)

    run = SimpleNamespace(feats={("line", "IN", "comid10204849"): auto, ("line", "IN", "comid99"): other},
                          existing={}, problems=[], nhd=None, http=None, attach=attach)
    W.Run.hand_pass(run, [({"state": "IN", "name": None, "names": []}, row)])
    assert ("line", "IN", "comid10204849") not in run.feats and run.feats[rec["_key"]] is rec
    assert ("line", "IN", "comid99") in run.feats          # a record of more flowlines than the hand record holds stays
    assert row["_recs"] == [rec] and any("COMID 10204849" in x for x in row["how"])
    assert row["_epa"] == [(["05120108001011", "10204849"], rec)]
    W.assign_slugs([rec], {}, W.previous_slugs())          # the committed file's records: the feature keeps its slug
    assert rec["slug"] == SLUG
    out = W.finish_rows([row], "2026-12-07")[0]
    assert out["slugs"] == [SLUG]
    assert out["reach_slugs"] == {"05120108001011": SLUG, "10204849": SLUG}
    assert not any(k.startswith("_") for k in out)


def test_the_committed_target_of_outfall_022_maps_its_reach_to_the_record_through_the_old_slug(waters):
    """The file as committed still maps 022's reach and COMID to the old slug (the merge does not rewrite target rows);
    the outfall registry's reach step reads them through the slug's alias, so 022 ties to Durkees Run (and a full
    build writes the new slug: the test above)."""
    from ingest import outfall_waters as OW
    doc = json.loads((DATA_DIR / "waters-nhd.json").read_text())
    t = [r for r in doc["targets"] if r.get("outfall_ref") == ["IN0032468", "022"]]
    assert len(t) == 1 and set(t[0]["reach_slugs"]) == {"05120108001011", "10204849"}
    _, reach_slugs, outfall_slugs = OW.index_targets(doc["targets"])
    assert S.SLUG_ALIASES.get(t[0]["reach_slugs"]["10204849"], t[0]["reach_slugs"]["10204849"]) == SLUG
    assert S.SLUG_ALIASES.get(outfall_slugs[("IN0032468", "022")][0], outfall_slugs[("IN0032468", "022")][0]) == SLUG


# ------------------------------------------------------------------ a stretch is drawn from 010 and 015, on the run

NLDI_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "lafayette_nldi.json"
# NLDI's indexed points for the two outfalls (npdes features, read 2026-12-07)
INDEXED = {"010": (-86.884711997, 40.399156126), "015": (-86.891135586, 40.398117532)}


def _nldi_from_fixture(no_npdes: bool = False):
    answers = json.loads(NLDI_FIXTURE.read_text())["answers"]

    def get(url: str, timeout: int = 60):
        from urllib.parse import unquote
        path = url.split("/linked-data/", 1)[1]
        if path.startswith("comid/position"):
            key = "comid/position " + unquote(path.split("POINT(", 1)[1].rstrip(")"))
        else:
            key = path.split("?", 1)[0]
        if no_npdes and key.startswith("npdes/"):
            return None                                      # NLDI does not know the outfall: the point is snapped
        assert key in answers, f"no cached NLDI answer for {url}"
        return answers[key]
    return get


def _metres_between(a, b) -> float:
    k = math.cos(math.radians(a[1]))
    return math.hypot((a[0] - b[0]) * 111320 * k, (a[1] - b[1]) * 110540)


@pytest.mark.parametrize("oid", ["010", "015"])
@pytest.mark.parametrize("no_npdes", [False, True])
def test_a_stretch_is_drawn_from_010_and_015_starting_on_durkees_run(monkeypatch, waters, oid, no_npdes):
    """Both outfalls are reach candidates (their points lie within the 400 m tie distance of the run, so they are not
    stated_off_water), and the trace starts on Durkees Run: at NLDI's indexed point for the outfall (npdes navigation,
    trimmed by NLDI; 010's about 40.399156 N 86.884712 W) or, when NLDI does not know the outfall, on the flowline NLDI's
    position gives for IDEM's point, trimmed at the place on it nearest the point. NLDI's answers come from a fixture
    (tests/fixtures/lafayette_nldi.json); the network is never asked."""
    from build import reaches as R
    skipped = {}
    cands = {c["key"]: c for c in R.candidate_outfalls(live={"IN"}, reported=set(), skipped=skipped)}
    key = R.reach_key("IN0032468", oid)
    assert key in cands and key not in skipped
    o = cands[key]
    assert o["water_slug"] == SLUG and o["file"] == "data/outfalls-in.json"
    monkeypatch.setattr(R, "session", lambda: (_ for _ in ()).throw(AssertionError("network")))
    monkeypatch.setattr(R, "nldi_get", _nldi_from_fixture(no_npdes))
    monkeypatch.setattr(R, "fetch_attrs", lambda comids: {})
    seen = {}

    def river_trace(lines, attrs, cap, tidal_river=False):
        seen["lines"] = lines
        return {"segments": [], "cut_reason": "captured", "length_km": 0.0, "river": None}
    monkeypatch.setattr(R, "river_trace", river_trace)
    monkeypatch.setitem(R.MODE, "walk", False)
    rec = R.trace(o, 2.0)
    assert rec["error"] is None and rec["cut_reason"] == "captured", rec
    assert rec["method"] == ("nldi_position" if no_npdes else "nldi_npdes")
    first = seen["lines"][0]
    assert first["comid"] == 10204849
    start = tuple(first["coords"][0][:2])
    assert _metres(S.water_geometry(SLUG, waters), start[1], start[0]) <= 15        # the start lies on Durkees Run
    if not no_npdes:
        assert rec["npdes_id"] == f"IN0032468{oid}" and _metres_between(start, INDEXED[oid]) <= 20


def test_one_report_from_these_outfalls_colours_one_water(waters, resolver):
    """A report of 009, 011 or 012 is placed on Durkees Run alone, and the stretch modeled down the stream (unnamed
    NHDPlus flowlines, which status.reach_waters matches to every river record within 500 m) runs along one record."""
    for oid in ("009", "010", "011", "012", "015", "022"):
        ev = event(source_id="test-registry", source_record_id=f"IN0032468-{oid}", event_type="cso", status="ended",
                   npdes_permit="IN0032468", outfall_id=oid, raw={"state": "IN"})
        pl = resolver.resolve(ev)
        assert pl["water_slugs"] == [SLUG] and pl["water_match"] == "outfall_registry", (oid, pl)
    from shapely.geometry import shape
    line = shape(S.water_geometry(SLUG, waters))
    coords = [c for part in getattr(line, "geoms", [line]) for c in part.coords if c[0] > -86.902]   # 1 km above the mouth
    segs = [{"coords": [list(a), list(b)], "gnis_name": None, "comid": 10204849} for a, b in zip(coords, coords[1:])]
    reach = {"key": "test-durkees-run-one-water", "segments": segs}
    S._REACH_WATERS.pop(reach["key"], None)
    assert S.reach_waters(reach, waters) == [SLUG]


def test_the_outfalls_are_tied_to_it(registry):
    for oid, (lat, lon, within) in OUTFALLS.items():
        o = registry[("IN0032468", oid)]
        assert o["receiving_water_echo"] == "Durkees Run to Wabash River" and (o["lat"], o["lon"]) == (lat, lon)
        assert (o["water_slug"], o["match"]) == (SLUG, "geometry+name") and o["distance_m"] <= within, oid
        assert o["water_matched_by"].startswith("ingest.outfall_waters") and "no_water_reason" not in o
    # EPA's outfall 022 (no receiving water; NLDI's flowline) moved with the merge, in both files that hold it
    assert registry[("IN0032468", "022")]["water_slug"] == SLUG
    us = {(o["npdes_permit"], o["outfall"]): o for o in json.loads((DATA_DIR / "outfalls-us.json").read_text())["outfalls"]}
    assert us[("IN0032468", "022")]["water_slug"] == SLUG
    for path in DATA_DIR.glob("outfalls-*.json"):
        assert OLD not in path.read_text(), path.name


@pytest.mark.parametrize("text", ["Durkees Run", "Durkee's Run", "Durkees Run to Wabash River"])
def test_a_report_naming_the_stream_at_lafayette_places_on_it(resolver, text):
    ev = event(source_id="test-names", source_record_id=text, event_type="cso", status="ended", waterbody_text=text,
               lat=40.3989, lon=-86.8817, raw={"state": "IN"})
    assert SLUG in resolver.resolve(ev)["water_slugs"]


def test_a_report_naming_it_far_from_lafayette_is_not_placed_on_it(resolver):
    ev = event(source_id="test-names", source_record_id="far", event_type="cso", status="ended",
               waterbody_text="Durkees Run", lat=39.77, lon=-86.15, raw={"state": "IN"})
    assert SLUG not in resolver.resolve(ev)["water_slugs"]
