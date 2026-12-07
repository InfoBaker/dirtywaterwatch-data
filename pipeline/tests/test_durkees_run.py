"""Durkees Run at Lafayette (ties follow-ups of 2026-12-07): IDEM's CSO layer names 'Durkees Run to Wabash River' as
the receiving stream of Lafayette's outfalls 009, 011 and 012 (IN0032468), which had no record of that name. The record
is a hand record (ingest/waters_from_nhd.py HAND) from the unnamed USGS NHD high-resolution line the outfalls lie on,
with the name from IDEM, the City of Lafayette and the Tippecanoe County Historical Association. Data tests on the
files as committed and the resolver's rules; no network.
Run from pipeline/: python -m pytest tests/test_durkees_run.py -q
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from common import event, load_outfall_registry  # noqa: E402
from ingest import waters_from_nhd as W  # noqa: E402

SLUG = "durkees-run-in"
NAMES_FILE = "research/in/receiving-waters-followup-2026-12-07.json"
# IDEM's points for the three outfalls (data/outfalls-in.json) and how far the record may lie from each
OUTFALLS = {"009": (40.401811234617924, -86.91057036112528, 15), "011": (40.39888900000005, -86.88166699999994, 35),
            "012": (40.39872000000002, -86.879556, 15)}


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
                "https://lafayette.in.gov/2084/Durkees-Run-Stormwater-Park",
                "https://tippecanoehistory.org/finding-aids/enchanting-mysterious-durkees-run/"):
        assert url in w["note"], url
    assert "INB0823_T1002" in w["note"] and "10204849" in w["note"]       # IDEM's unnamed unit, NHDPlus's flowline
    for oid, (lat, lon, within) in OUTFALLS.items():
        assert _metres(S.water_geometry(SLUG, waters), lat, lon) <= within, oid
    assert 3.5 <= w["length_km"] <= 4.0
    assert "Durkee's Run" in w["aliases"]                                  # the hand alias (data/water-aliases.json)


def test_the_spec_is_scoped_to_its_names_file_and_cites_its_sources():
    spec = [h for h in W.HAND if h["state"] == "IN" and h["name"] == "Durkees Run"]
    assert len(spec) == 1
    h = spec[0]
    assert h["names_file"] == NAMES_FILE and (W.ROOT / NAMES_FILE).exists()
    assert h["service"] == "hr" and len(h["pids"]) == len(set(h["pids"])) == 27 and not h.get("gnis_id")
    assert h["near"] == pytest.approx((OUTFALLS["012"][1], OUTFALLS["012"][0]), abs=1e-9)     # outfall 012's point
    assert not h.get("supersede")           # the automatic record of the same stream keeps its slug


def test_the_three_outfalls_are_tied_to_it_by_name_and_point(registry):
    for oid, (lat, lon, within) in OUTFALLS.items():
        o = registry[("IN0032468", oid)]
        assert o["receiving_water_echo"] == "Durkees Run to Wabash River" and (o["lat"], o["lon"]) == (lat, lon)
        assert (o["water_slug"], o["match"]) == (SLUG, "geometry+name") and o["distance_m"] <= within, oid
        assert o["water_matched_by"].startswith("ingest.outfall_waters") and "no_water_reason" not in o


@pytest.mark.parametrize("oid,slug", [("009", SLUG), ("011", SLUG), ("012", SLUG),
                                      ("015", SLUG),        # IDEM's 'Unnamed Tributary', 1 m from the line
                                      ("022", "unnamed-stream-near-fairfield-in")])     # EPA's row, NLDI's flowline
def test_a_report_of_a_lafayette_outfall_places_on_the_stream(resolver, oid, slug):
    ev = event(source_id="test-registry", source_record_id=f"IN0032468-{oid}", event_type="cso", status="ended",
               npdes_permit="IN0032468", outfall_id=oid, raw={"state": "IN"})
    pl = resolver.resolve(ev)
    assert pl["water_slugs"] == [slug] and pl["water_match"] == "outfall_registry", pl


@pytest.mark.parametrize("text", ["Durkees Run", "Durkee's Run", "Durkees Run to Wabash River"])
def test_a_report_naming_the_stream_at_lafayette_places_on_it(resolver, text):
    ev = event(source_id="test-names", source_record_id=text, event_type="cso", status="ended", waterbody_text=text,
               lat=40.3989, lon=-86.8817, raw={"state": "IN"})
    assert SLUG in resolver.resolve(ev)["water_slugs"]


def test_a_report_naming_it_far_from_lafayette_is_not_placed_on_it(resolver):
    ev = event(source_id="test-names", source_record_id="far", event_type="cso", status="ended",
               waterbody_text="Durkees Run", lat=39.77, lon=-86.15, raw={"state": "IN"})
    assert SLUG not in resolver.resolve(ev)["water_slugs"]


def test_the_automatic_record_of_the_same_stream_keeps_its_slug(waters):
    w = waters["unnamed-stream-near-fairfield-in"]
    assert w["comids"] == [10204849] and w["name"] == "Unnamed stream near Fairfield"
