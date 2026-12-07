"""Every registered outfall has a water record or a stated reason (owner, 2026-11-03: "Do we have all water bodies
clearly identified as we move forward with more states?"), and the pieces that give them one: ingest/outfall_waters.py
and the NHD builder's other places of a name, short branch names and kept slugs (ingest/waters_from_nhd.py).
Run from pipeline/: python -m pytest tests -q
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from common import DATA_DIR  # noqa: E402
from ingest import outfall_waters as OW  # noqa: E402
from ingest import waters_from_nhd as N  # noqa: E402


# ---------------------------------------------------------------- the registries themselves

@pytest.fixture(scope="module")
def registry():
    rows = []
    for name in OW.FILES:
        d = json.loads((DATA_DIR / name).read_text())
        assert d["count"] == len(d["outfalls"]), f"{name}: count {d['count']} for {len(d['outfalls'])} rows"
        rows += [(name, o) for o in d["outfalls"]]
    return rows


def built_states() -> list[str]:
    """The states a state build has made water records for (data/waters-nhd.json stats.state_builds)."""
    d = json.loads((DATA_DIR / "waters-nhd.json").read_text())
    return sorted(((d.get("stats") or {}).get("state_builds") or {}))


@pytest.fixture(scope="module")
def state_registry():
    """The rows of the state-built states: data/outfalls-us.json, data/outfalls-plants-us.json, data/outfalls-<st>.json
    (ingest.outfall_waters --state)."""
    states = set(built_states())
    rows = []
    for name in list(OW.STATE_FILES) + [f"outfalls-{st.lower()}.json" for st in sorted(states)]:
        path = DATA_DIR / name
        if path.exists():
            rows += [(name, o) for o in json.loads(path.read_text())["outfalls"] if (o.get("state") or "") in states]
    return rows


@pytest.fixture(scope="module")
def waters():
    w = S.load_waters()
    return w, S.slug_aliases(w)


def test_every_registered_outfall_has_a_water_record_or_a_stated_reason(registry, waters):
    w, moved = waters
    bad = []
    for name, o in registry:
        where = f"{name} {o.get('npdes_permit')} {o.get('outfall')}"
        slug = o.get("water_slug")
        if slug:
            if moved.get(slug, slug) not in w:
                bad.append(f"{where}: water_slug {slug} is no water record")
        elif not str(o.get("no_water_reason") or "").strip():
            bad.append(f"{where}: no water_slug and no no_water_reason")
        if not str(o.get("water_match") or "").strip():
            bad.append(f"{where}: no water_match note")
    assert not bad, f"{len(bad)} outfalls:\n" + "\n".join(bad[:40])


def test_every_outfall_of_a_state_built_state_has_a_water_record_or_a_stated_reason(state_registry, waters):
    """A state build (2026-11-04) ties every outfall row of the state, CSO and treatment plant, before the state goes
    live: a slug that is a water record on file, or no_water_reason; and the note of how."""
    w, moved = waters
    bad = []
    for name, o in state_registry:
        where = f"{name} {o.get('npdes_permit')} {o.get('outfall')}"
        slug = o.get("water_slug")
        if slug:
            if moved.get(slug, slug) not in w:
                bad.append(f"{where}: water_slug {slug} is no water record")
        elif not str(o.get("no_water_reason") or "").strip():
            bad.append(f"{where}: no water_slug and no no_water_reason")
        if not str(o.get("water_match") or "").strip():
            bad.append(f"{where}: no water_match note")
    assert not bad, f"{len(bad)} outfalls:\n" + "\n".join(bad[:40])


def test_a_named_match_carries_a_name_of_the_receiving_water(registry, waters):
    """A slug matched by name alone (match 'name_only') must be a water of that name: the registry once matched
    'Burr Creek' to Burr Pond (status.Resolver.row_water makes the same check at build time)."""
    w, moved = waters
    bad = []
    for name, o in registry:
        slug = moved.get(o.get("water_slug"), o.get("water_slug"))
        if not slug or o.get("match") != "name_only" or slug not in w:
            continue
        text = OW.text_of(o)
        if not text or OW.why_not_a_name(text):
            continue
        rec = w[slug]
        names = [rec.get("name") or ""] + list(rec.get("aliases") or [])
        tw = N.words(text)
        if not any(N.name_score(tw, n) >= 0.7 or S.norm_name(n) in S.norm_name(" ".join(OW.variants(text)))
                   for n in names) and S.names_disagree(text, rec.get("name")):
            bad.append(f"{o['npdes_permit']} {o['outfall']}: '{text}' -> {slug} ({rec.get('name')})")
    assert not bad, "\n".join(bad[:40])


def test_no_name_only_match_names_another_water(registry, waters):
    """match_outfalls.py's words() dropped kind words, so its name-only matches sent 'Onondaga Creek' to Onondaga Lake
    and 'Upper New York Bay' to Upper Little York Lake (106 rows, re-matched 2026-11-03). A name-only match left in the
    registry must pass build/status.py's own check (the record's name inside the receiving water's text, or the text
    inside it). Exempt: this pass's matches whose note says why the text is not the record's name (a short form, 'read
    as'; a one-letter spelling or a qualifier, 'name and town'; a text that names no water, matched by the permit's
    listed water or the point)."""
    w, moved = waters

    def explained(o):
        note = str(o.get("water_match") or "")
        return str(o.get("water_matched_by") or "").startswith(OW.BY_HERE) and (
            "(read as '" in note or note.startswith(("name and town", "permit's receiving water", "point"))
            or bool(OW.why_not_a_name(OW.text_of(o))))
    bad = [f"{o['npdes_permit']} {o['outfall']}: '{OW.text_of(o)}' -> {o['water_slug']}"
           for _, o in registry
           if o.get("water_slug") and not explained(o)
           and OW.names_another_water({**o, "water_slug": moved.get(o["water_slug"], o["water_slug"])}, w)]
    assert not bad, "\n".join(bad[:40])


def test_a_replaced_match_is_kept_on_the_row(registry):
    for _, o in registry:
        rm = o.get("replaced_match")
        if rm:
            # the same slug may come back by another step (the name and the permittee's town), said in the note
            assert rm["water_slug"] and rm["why"] and "replaces" in o["water_match"]
            assert rm["water_slug"] != o.get("water_slug") or o["water_match"].startswith("name and town")


def test_a_moved_point_keeps_echos_values_and_says_why(registry):
    for _, o in registry:
        if o.get("coords_problem"):
            assert o.get("lat") is None and o.get("echo_lat") is not None and o.get("water_slug")


# ---------------------------------------------------------------- outfall_waters helpers

@pytest.mark.parametrize("text,why", [
    ("Outlet Saugus River-Frontal Broad Sound", "HUC-12"),
    ("Charles River-Frontal Boston Harbor", "HUC-12"),
    ("POTOMAC RIVER - ALLEGHANY COUNTY", "basin label"),
    ("UPPER POTOMAC RIVER", "basin label"),
    ("TO UBWPAD FINAL DSCHGE TO BLACKSTON", "treatment plant"),
    ("Ditch at Water Street & Canton Street", "street ditch"),
    ("", "no receiving-water text"),
])
def test_texts_that_name_no_water(text, why):
    assert why in (OW.why_not_a_name(text) or "")


@pytest.mark.parametrize("text", ["Unnamed Trib To Sawmill Run", "Great Ditch", "Queen Ditch", "Dutch Kills",
                                  "South Branch Park River Conduit", "Atlantic Ocean (Boston Harbor)", "Third Branch"])
def test_texts_that_name_a_water(text):
    assert OW.why_not_a_name(text) is None


def test_short_forms_of_a_receiving_water():
    assert "Upper New York Bay" in OW.variants("Upper NY Bay")
    assert "South Branch Park River" in OW.variants("South Branch Park River Conduit")
    assert "Park River Auxiliary" in OW.variants("Park River Aux. Conduit")


# ---------------------------------------------------------------- the NHD builder

def test_a_short_branch_name_is_its_river_branch_and_only_that():
    w = N.words
    assert N.name_score(w("THIRD BRANCH"), "Third Branch White River") == 0.8
    assert N.name_score(w("East Branch"), "East Branch Ausable River") == 0.8
    assert N.name_score(w("West Branch"), "East Branch Indian Creek") == 0.0
    assert N.name_score(w("Branch"), "Branch Brook") == 0.0


def test_kills_is_a_kind_word():
    assert N.has_kind(N.words("Dutch Kills")) and N.osm_kind(N.words("English Kills")) == "bay"


def _rec(name, gnis, weight, town):
    return {"name": name, "state": "PA", "gnis_id": gnis, "_weight": weight, "towns": [town],
            "_slug_towns": Counter({town: weight}), "comids": [int(gnis)]}


def test_a_record_keeps_its_slug_when_a_same_named_water_with_more_reports_appears():
    old = _rec("West Run", "1", 3, "Wetmore")
    new = _rec("West Run", "2", 9, "West Homestead")
    N.assign_slugs([old, new], {}, previous={("PA", "gnis", "1"): "west-run-pa"})
    assert old["slug"] == "west-run-pa" and new["slug"] == "west-run-west-homestead-pa"
    a, b = _rec("West Run", "1", 3, "Wetmore"), _rec("West Run", "2", 9, "West Homestead")
    N.assign_slugs([a, b], {})                       # no file: the most reported takes the plain slug, as before
    assert b["slug"] == "west-run-pa" and a["slug"] == "west-run-wetmore-pa"


def test_a_kept_slug_must_be_free_and_carry_the_name():
    r = _rec("Mill Creek", "5", 1, "Erie")
    N.assign_slugs([r], {"mill-creek-pa": {"slug": "mill-creek-pa", "name": "Mill Creek", "state": "PA"}},
                   previous={("PA", "gnis", "5"): "mill-creek-pa"})
    assert r["slug"] == "mill-creek-erie-pa"         # an openboatlaunch record holds that slug now
    r = _rec("Mill Creek", "5", 1, "Erie")
    N.assign_slugs([r], {}, previous={("PA", "gnis", "5"): "sawmill-run-pa"})
    assert r["slug"] == "mill-creek-pa"


def test_a_kept_record_keeps_its_slug_unless_this_run_built_the_same_water():
    """The file's records a run does not rebuild stay in the file (merge_waters), so their slugs are not free: a Lick
    Run found 60 km from Roanoke's must not take Roanoke's slug (the merge would drop Roanoke's record). A Bull Run
    that NHDPlus now names where only OSM had named it is the same water: it takes the slug."""
    roanoke = LineString([(-79.99, 37.27), (-79.95, 37.28)])
    lick = {**_rec("Lick Run", "9", 5, "Bedford"), "state": "VA", "_geom": LineString([(-79.35, 37.25), (-79.33, 37.30)])}
    N.assign_slugs([lick], {}, previous={}, kept=[("lick-run-va", "VA", "lick run", ("VA", "osm", ("w1",)), roanoke)])
    assert lick["slug"] == "lick-run-bedford-va"
    osm_bull = LineString([(-77.60, 38.80), (-77.45, 38.78)])
    bull = {**_rec("Bull Run", "7", 1, "Sudley"), "state": "VA", "_geom": LineString([(-77.60, 38.8001), (-77.45, 38.7801)])}
    N.assign_slugs([bull], {}, previous={}, kept=[("bull-run-va", "VA", "bull run", ("VA", "osm", ("r1",)), osm_bull)])
    assert bull["slug"] == "bull-run-va"


def test_other_places_of_a_name_are_the_points_no_record_of_it_reaches():
    """West Run in Pennsylvania: the record built near Wetmore does not reach West Homestead's outfalls, 181 km
    away; they are one more place to resolve, ahead of places only reports name."""
    wetmore, homestead, events_only = (-78.83, 41.65), (-79.9175, 40.4022), (-77.0, 40.9)
    t = {"name": "West Run", "state": "PA",
         "points": Counter({wetmore: 2, homestead: 3, (-79.9183, 40.4022): 1, events_only: 5}),
         "outfall_points": Counter({homestead: 3, (-79.9183, 40.4022): 1})}
    row = {"_recs": [{"_geom": LineString([(-78.86, 41.645), (-78.80, 41.655)])}], "slugs": [], "_tried": [wetmore]}
    fake = SimpleNamespace(existing={}, place_geoms=lambda r: N.Run.place_geoms(fake, r))
    places = N.Run.uncovered_places(fake, t, row)
    by_point = {(round(lon, 4), round(lat, 4)): (o, n) for lon, lat, o, n in places}
    assert by_point[homestead] == (4, 4) and by_point[events_only] == (0, 5)
    assert wetmore not in by_point


def test_a_point_counts_each_outfall_once_for_the_collapsed_flag():
    """Two registry copies of one outfall at one point (EPA's national row and the state layer's row that supersedes it:
    IDEM's point at its own precision is often EPA's to four decimals, 2026-12-07) are one outfall there, not a point
    the permit's outfalls share; two outfalls at one point are (synthetic permits and points)."""
    epa = {"npdes_permit": "IN0000011", "outfall": "002", "lat": 40.123456, "lon": -86.654321}
    idem = dict(epa, outfall="2", lat=40.12345612345, lon=-86.65432098765)        # the same outfall, the layer's digits
    other = dict(epa, outfall="003", lat=40.12348, lon=-86.65429)                 # another outfall, the same 4-place point
    moved = {"npdes_permit": "IN0000011", "outfall": "004", "lat": None, "lon": None, "echo_lat": 40.2, "echo_lon": -86.7}
    alone = OW.shared_points([epa, idem])
    assert alone[("IN0000011", 40.1235, -86.6543)] == 1
    assert not OW.Matcher.diagnose(SimpleNamespace(in_state=lambda o: (True, 0)), idem, alone)["collapsed"]
    both = OW.shared_points([epa, idem, other, moved])
    assert both[("IN0000011", 40.1235, -86.6543)] == 2 and ("IN0000011", 40.2, -86.7) not in both
    assert OW.shared_points([moved], echo=True)[("IN0000011", 40.2, -86.7)] == 1
    assert OW.Matcher.diagnose(SimpleNamespace(in_state=lambda o: (True, 0)), idem, both)["collapsed"]


# ---------------------------------------------------------------- ties from the operator's or the permit's own source
# (ties follow-ups 2026-12-07: the Ohio ties step stopped on the city source crosswalk's rows, KeyError 'why')

def _crosswalk_row(**kw):
    """A row as Ohio's city source crosswalk (2026-11-28) left it: the city's water, the source's address and words, and
    the matcher's earlier tie in replaced_match with no 'why' (synthetic permit and address)."""
    o = {"npdes_permit": "OH0000099", "outfall": "004", "state": "OH", "receiving_water_echo": None,
         "lat": 41.45, "lon": -82.69, "water_slug": "sandusky-bay-oh", "water_name": "Sandusky Bay", "water_kind": "bay",
         "distance_m": None, "match": "permit_stated", "water_match": "The city's annual notice names Sandusky Bay.",
         "water_matched_by": "City source crosswalk, 2026-11-28",
         "replaced_match": {"water_slug": "lake-erie-oh", "water_name": "Lake Erie",
                            "water_match": "EPA's point lies 134 m from Lake Erie", "no_water_reason": None,
                            "water_matched_by": "scripts/match_outfalls.py (2026-11-01)"},
         "source_url": "https://example.org/annual-cso-notice.pdf", "source_receiving_water": "Sandusky Bay",
         "source_basis": "The city's annual notice names Sandusky Bay."}
    o.update(kw)
    return o


# the records the synthetic source rows name (names and hand aliases, as Matcher.waters carries them)
SOURCE_WATERS = {"sandusky-bay-oh": {"name": "Sandusky Bay", "state": "OH", "aliases": []},
                 "lake-erie-oh": {"name": "Lake Erie", "state": "OH", "aliases": []},
                 "pike-run-oh": {"name": "Pike Run", "state": "OH", "aliases": ["Pike Run Ditch"]}}


def _no_match(calls, waters=None):
    """A matcher that records the rows it is asked to match and finds nothing."""
    return SimpleNamespace(diagnose=lambda o, shared: calls.append(o["outfall"]) or {},
                           match=lambda o, flags=None: {"reason": "no record"}, source_of=lambda s: None,
                           canon=lambda s: s, waters=SOURCE_WATERS if waters is None else waters)


def _lima_row(**kw):
    o = {"npdes_permit": "OH0000098", "outfall": "016", "state": "OH", "receiving_water_echo": "Ottawa River",
         "lat": 40.75, "lon": -84.11, "water_slug": "pike-run-oh", "water_name": "Pike Run Ditch", "match": "source",
         "water_matched_by": "City of Lima CSO form, read 2026-11-28", "source_receiving_water": "Pike Run Ditch",
         "water_source_url": "https://example.org/supplemental-cso-form.pdf"}
    o.update(kw)
    return o


def test_a_tie_from_the_operators_own_source_is_kept_as_it_is():
    import copy
    from collections import defaultdict
    rows = [_crosswalk_row(),
            # a row the source left without a water: its reason names the water the source gives, which has no record
            _crosswalk_row(outfall="023", water_slug=None, water_name=None, water_kind=None, match="none",
                           source_receiving_water="Ravine between E 230 St & 232 St",
                           water_match="none: the permit names the Ravine between E 230 St & 232 St, which has no record",
                           no_water_reason="the permit names the Ravine between E 230 St & 232 St, which has no record"),
            _lima_row()]                    # Lima's form: water_source_url, the record's alias 'Pike Run Ditch'
    keep = copy.deepcopy(rows)
    counts, diag, calls = defaultdict(Counter), [], []
    for o in rows:
        assert OW.source_tie(o, SOURCE_WATERS)
        OW.match_cso_row(_no_match(calls), "outfalls-oh.json", o, Counter(), diag, counts, state_build=True)
        OW.match_plant_row(_no_match(calls), o, counts, diag, state_build=True)
    assert rows == keep and calls == [] and diag == []
    assert counts["OH"]["kept: the operator's or the permit's own source"] == 6


def test_a_source_that_does_not_support_the_row_is_not_kept():
    """Ties follow-ups review 2026-12-07, P2: the cited source must name the row's water (by the record's name or
    alias), or, for a row with no water, a water with no record that the row's reason names. Euclid 023 and 024 cited
    the City's 'Lake Erie' while the row had no water and named a ravine: not kept, matched again."""
    from collections import defaultdict
    euclid = _crosswalk_row(outfall="023", water_slug=None, water_name=None, water_kind=None, match="none",
                            source_receiving_water="Lake Erie",
                            water_match="none: the permit names a ravine with no water record yet",
                            no_water_reason="the permit names a ravine with no water record yet")
    assert not OW.source_tie(euclid, SOURCE_WATERS)
    # the reason names the source's water, but a record carries that name: the source does not support "no water"
    assert not OW.source_tie(dict(euclid, no_water_reason="no record named Lake Erie here"), SOURCE_WATERS)
    assert not OW.source_tie(_crosswalk_row(source_receiving_water="Lake Erie"), SOURCE_WATERS)    # another water
    assert not OW.source_tie(_lima_row(source_receiving_water=None), SOURCE_WATERS)       # the source names none
    assert not OW.source_tie(_lima_row(), {**SOURCE_WATERS, "pike-run-oh": {"name": "Pike Run", "aliases": []}})
    assert not OW.source_tie(_crosswalk_row(), None)                                      # nothing to compare with
    counts, diag, calls = defaultdict(Counter), [], []
    OW.match_cso_row(_no_match(calls), "outfalls-oh.json", euclid, Counter(), diag, counts, state_build=True)
    assert calls == ["023"] and counts["OH"]["kept: the operator's or the permit's own source"] == 0


def test_a_builders_own_address_or_a_pipeline_tie_is_not_a_source_tie():
    """A builder's source_url is the row's source (NEORSD's map layer), not its water's; a tie by this pass, the
    matcher, a gate script or the hand corrections file is matched as before."""
    neorsd = {"npdes_permit": "OH0000097", "outfall": "211", "state": "OH", "receiving_water_echo": "Nine Mile Creek",
              "source_url": "https://example.org/MapServer/5"}
    assert not OW.source_tie(neorsd, SOURCE_WATERS)
    assert not OW.source_tie(dict(neorsd, water_matched_by="ingest.outfall_waters (2026-12-07)"), SOURCE_WATERS)
    for by in ("ingest.outfall_waters (2026-11-17)", "scripts/match_outfalls.py (2026-11-01)",
               "scripts/wa_gate_ties.py (WA go-live gates)", "data/outfall-water-corrections.json (hand correction, 2026-11-28)"):
        assert not OW.source_tie(_crosswalk_row(water_matched_by=by), SOURCE_WATERS), by
    assert not OW.source_tie(_crosswalk_row(source_receiving_water=None), SOURCE_WATERS)     # the source names no water
    assert not OW.source_tie(_crosswalk_row(source_url="example.org/notice.pdf"), SOURCE_WATERS)


def test_a_replaced_match_this_pass_did_not_write_does_not_stop_it():
    """A row matched again whose replaced_match has no 'why' (another step's record, not a name-only match this pass
    replaced) is matched without a KeyError, its record left as it stands and not described as match_outfalls'."""
    from collections import defaultdict
    o = _crosswalk_row(water_matched_by="ingest.outfall_waters (2026-11-17)", source_url=None)
    before = dict(o["replaced_match"])
    counts, diag, calls = defaultdict(Counter), [], []
    OW.match_cso_row(_no_match(calls), "outfalls-oh.json", o, Counter(), diag, counts, state_build=True)
    assert calls == ["004"] and o["water_slug"] is None and o["no_water_reason"] == "no record"
    assert o["replaced_match"] == before and "replaces" not in o["water_match"]
    assert counts["OH"]["without a water from match_outfalls.py"] == 1


def test_the_committed_source_ties_are_ohios_city_rows_and_nothing_else_lacks_a_why():
    """Under the stricter rule (the cited source supports the row) the rows a pass keeps as the operator's own source
    are Ohio's 18 tied crosswalk rows (Euclid 007, 013, 020; Defiance; Sandusky) and Lima's 2 (the form's 'Pike Run
    Ditch', a hand alias of Pike Run). Euclid 023 and 024, which the City's 'Lake Erie' did not support as rows with
    no water, are hand corrections now; every row's replaced_match says why, but the crosswalk's own."""
    waters = S.load_waters()
    kept, no_why = Counter(), []
    for path in sorted(DATA_DIR.glob("outfalls-*.json")):
        d = json.loads(path.read_text())
        for o in d["outfalls"] if isinstance(d, dict) else d:
            if OW.source_tie(o, waters):
                kept[(path.name, o["npdes_permit"], o["water_matched_by"], o["water_slug"])] += 1
            elif o.get("replaced_match") and not o["replaced_match"].get("why"):
                no_why.append((path.name, o["npdes_permit"], o.get("outfall")))
    assert no_why == []
    cw = "City source crosswalk, 2026-11-28"
    assert kept == {("outfalls-oh.json", "OH0031062", cw, "lake-erie-oh"): 3,
                    ("outfalls-oh.json", "OH0024899", cw, "preston-run-oh"): 2,
                    ("outfalls-oh.json", "OH0027332", cw, "sandusky-bay-oh"): 13,
                    ("outfalls-oh.json", "OH0026069", "City of Lima CSO form, read 2026-11-28", "pike-run-oh"): 2}


def test_a_state_pass_keeps_the_final_newline_of_a_state_builders_file(tmp_path, monkeypatch):
    """--state writes data/outfalls-<st>.json in its builder's format: indent 1 and, when the file had one, its final
    newline (data/outfalls-oh.json; the pass dropped it). Kept source rows stay as they are."""
    from ingest import outfall_water_corrections as HAND
    oh = {"source": "synthetic", "outfalls": [_crosswalk_row(),
                                              {"npdes_permit": "OH0000096", "outfall": "001", "state": "OH",
                                               "receiving_water_echo": "Nowhere Creek", "lat": 41.0, "lon": -82.0}]}
    (tmp_path / "outfalls-oh.json").write_text(json.dumps(oh, indent=1) + "\n")
    (tmp_path / "outfalls-us.json").write_text(json.dumps({"outfalls": []}, indent=1))
    (tmp_path / OW.PLANTS_FILE).write_text(OW.dumps_plants({"outfalls": []}))
    calls = []
    monkeypatch.setattr(OW, "DATA_DIR", tmp_path)
    monkeypatch.setattr(OW, "BUILD_DIR", tmp_path / "build")
    monkeypatch.setattr(OW, "Matcher", lambda offline=False, states=None: _no_match(calls))
    monkeypatch.setattr(HAND, "_default", lambda: [])
    s = OW.run_state(["OH"])
    text = (tmp_path / "outfalls-oh.json").read_text()
    assert s["files_written"] == ["outfalls-oh.json"] and calls == ["001"]
    assert text.endswith("}\n") and not text.endswith("\n\n")
    rows = json.loads(text)["outfalls"]
    assert rows[0] == _crosswalk_row() and rows[1]["no_water_reason"] == "no record"
    (tmp_path / "outfalls-oh.json").write_text(json.dumps(oh, indent=1))     # a file with no final newline gets none
    OW.run_state(["OH"])
    assert (tmp_path / "outfalls-oh.json").read_text().endswith("}")
