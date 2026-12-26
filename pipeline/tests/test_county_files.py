"""The county files under data/reference: every outline usable, the ten files built from the Census Bureau's full
outlines (scripts/county_coverage.py) a valid coverage, the county-field name match, and the coverage module's checks
on small invented states."""
import copy
import importlib.util
import json
import math
from pathlib import Path

import pytest
import shapely
from shapely import affinity
from shapely.geometry import shape

from build import status as S

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "data" / "reference"
FILES = sorted(REFERENCE.glob("*-counties.json"))
# the eleven files built by scripts/county_coverage.py: state FIPS and the Census county count
REBUILT = {"co": ("08", 64), "id": ("16", 44), "la": ("22", 64), "mn": ("27", 87), "mt": ("30", 56),
           "nd": ("38", 53), "ny": ("36", 62), "ok": ("40", 77), "sc": ("45", 46), "tn": ("47", 95), "tx": ("48", 254)}
# and the twelve the farm name test reads (scripts/farm_counties.py, county_coverage.FARM_STATES)
REBUILT.update({"ca": ("06", 58), "ga": ("13", 159), "il": ("17", 102), "ma": ("25", 14), "md": ("24", 24),
                "mi": ("26", 83), "nc": ("37", 100), "ne": ("31", 93), "nj": ("34", 21), "va": ("51", 133),
                "vt": ("50", 14), "wa": ("53", 39)})

GEOMETRY_TYPES = {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon", "GeometryCollection"}


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CC = _script("county_coverage")


def test_the_glob_finds_every_county_file():
    names = {p.name for p in FILES}
    assert len(FILES) >= 32 and {f"{st}-counties.json" for st in REBUILT} <= names
    assert "tn-eastern-time-counties.json" in names


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_county_has_a_usable_outline_and_a_unique_five_digit_geoid(path):
    rows = S.county_outlines(path)
    assert rows
    assert [name for _, name, g in rows if g is None] == []
    geoids = [g for g, _, _ in rows]
    assert len(set(geoids)) == len(geoids)
    assert all(isinstance(g, str) and len(g) == 5 and g.isdigit() for g in geoids)
    # each name folds to its own key, so a county field and county_named_in pick one county
    names = [name for _, name, _ in rows]
    assert len({S._county_fold(n).replace(" ", "") for n in names}) == len(names)
    assert len({S.county_key(n) for n in names}) == len(names)


@pytest.mark.parametrize("st", sorted(REBUILT))
def test_the_rebuilt_files_are_the_census_counties_as_one_valid_coverage(st):
    fips, count = REBUILT[st]
    doc = json.loads((REFERENCE / f"{st}-counties.json").read_text())
    assert len(doc["counties"]) == count
    assert all(c["geoid"].startswith(fips) for c in doc["counties"])
    geoms = [shape(c["geometry"]) for c in doc["counties"]]
    assert shapely.coverage_is_valid(geoms)
    union = shapely.coverage_union_all(geoms)
    parts = list(getattr(union, "geoms", [union]))                    # one area, no enclosed gap, and the parts
    assert len(parts) == 1 + CC.APART.get(st.upper(), 0)              # APART names (New York County's two islands)
    assert all(p.geom_type == "Polygon" for p in parts)
    assert sum(len(p.interiors) for p in parts) == CC.GAPS.get(st.upper(), 0)    # those islands in New Jersey's waters
    url = doc["source"]["url"]
    assert "maxAllowableOffset" not in url and f"STATE%3D%27{fips}%27" in url
    assert doc["source"]["generalised"] == CC.GENERALISED


def _geometries(node, where=()):
    """(location, block) of every block whose type is a GeoJSON geometry type, whatever else it holds."""
    if isinstance(node, dict):
        if node.get("type") in GEOMETRY_TYPES:
            yield where, node
            return
        for k, v in node.items():
            yield from _geometries(v, where + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _geometries(v, where + (i,))


def _geometry_problems(doc: dict) -> list:
    """What is wrong with a county file's geometry blocks: an expected block missing (each county's outline, Idaho's
    pacific_part, each split county's outline and its two parts), or a block that cannot be read, is empty or is
    invalid. There is no exception list."""
    found = dict(_geometries(doc))
    expected = [("counties", i, "geometry") for i in range(len(doc.get("counties") or []))]
    if "time_zone" in doc:
        expected.append(("time_zone", "pacific_part"))
    for j in range(len(doc.get("split_counties") or [])):
        expected += [("split_counties", j, k) for k in ("geometry", "central_part", "mountain_part")]
    problems = [f"{where}: missing" for where in expected if where not in found]
    for where, block in found.items():
        try:
            g = shape(block)
            reason = "empty" if g.is_empty else shapely.is_valid_reason(g)
        except Exception as e:      # noqa: BLE001 - a block that cannot be read is a problem, whatever the error
            reason = f"unreadable ({type(e).__name__})"
        if reason != "Valid Geometry":
            problems.append(f"{where}: {reason}")
    return problems


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_geometry_block_in_a_county_file_is_there_and_valid(path):
    assert _geometry_problems(json.loads(path.read_text())) == []


@pytest.mark.parametrize("change", [
    pytest.param(lambda d: d["split_counties"][0].update(central_part={"type": "Polygon", "coordinates": []}),
                 id="a part emptied"),
    pytest.param(lambda d: d["split_counties"][0].update(
        central_part={"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]]}),
                 id="a part that crosses itself"),
    pytest.param(lambda d: d["split_counties"][0].update(mountain_part={"type": "Polygon"}),
                 id="a part with no coordinates"),
    pytest.param(lambda d: d["split_counties"][0].pop("mountain_part"), id="a part missing"),
    pytest.param(lambda d: d["counties"][0].update(geometry={}), id="a county with no outline"),
])
def test_a_changed_or_missing_geometry_block_is_found(change):
    doc = json.loads((REFERENCE / "ne-mountain-time-counties.json").read_text())
    assert _geometry_problems(doc) == []
    doc = copy.deepcopy(doc)
    change(doc)
    assert _geometry_problems(doc) != []


def test_idahos_pacific_part_is_expected_and_checked():
    doc = json.loads((REFERENCE / "id-counties.json").read_text())
    del doc["time_zone"]["pacific_part"]
    assert _geometry_problems(doc) == ["('time_zone', 'pacific_part'): missing"]


def test_nebraskas_outlines_carry_4_decimals_and_cherry_countys_parts_5():
    doc = json.loads((REFERENCE / "ne-mountain-time-counties.json").read_text())
    split = doc["split_counties"][0]
    assert split["county"] == "Cherry County" and 0.6 < split["mountain_share"] < 0.7

    def coords(g):
        return shapely.get_coordinates(shape(g)).ravel().tolist()
    outlines = [c["geometry"] for c in doc["counties"]] + [split["geometry"]]
    assert all(round(v, 4) == v for g in outlines for v in coords(g))
    assert all(round(v, 5) == v for k in ("central_part", "mountain_part") for v in coords(split[k]))
    assert any(round(v, 4) != v for v in coords(split["central_part"]))


def _square(x, y, size=0.5):
    return [[[x, y], [x + size, y], [x + size, y + size], [x, y + size], [x, y]]]


def test_the_nebraska_script_stops_on_an_invalid_part():
    ne = _script("ne_mountain_time_counties")
    names = ne.MOUNTAIN_COUNTIES + ne.SPLIT_COUNTIES
    counties = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"NAME": f"{n} County", "GEOID": f"31{i:03d}", "BASENAME": n},
         "geometry": {"type": "Polygon", "coordinates": _square(i * 2.0, 10.0) if n != "Cherry" else _square(0, 0, 1)}}
        for i, n in enumerate(names)]}
    # the Mountain polygon: Cherry County's west half, and a speck in its east half that 5 decimals cannot hold
    west = [[[-1, -1], [0.5, -1], [0.5, 2], [-1, 2], [-1, -1]]]
    zones = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"zone": "Mountain"},
         "geometry": {"type": "MultiPolygon", "coordinates": [west, _square(0.8, 0.8, 0.000004)]}}]}
    with pytest.raises(SystemExit, match=r"Cherry County (central|mountain)_part: the geometry as written is not a valid"):
        ne.check(ne.build(counties, zones, "2026-12-23T00:00:00Z", "2026-12-23"))
    zones["features"][0]["geometry"] = {"type": "Polygon", "coordinates": west}
    out = ne.check(ne.build(counties, zones, "2026-12-23T00:00:00Z", "2026-12-23"))
    assert out["split_counties"][0]["mountain_share"] == 0.5


def test_idahos_pacific_part_lies_in_idaho_county_and_is_valid():
    doc = json.loads((REFERENCE / "id-counties.json").read_text())
    tz = doc["time_zone"]
    part = shape(tz["pacific_part"])
    county = shape(next(c for c in doc["counties"] if c["county"] == tz["split_county"])["geometry"])
    assert tz["split_county"] == "Idaho County"
    assert part.geom_type in ("Polygon", "MultiPolygon") and part.is_valid and not part.is_empty
    sy = 111_000.0
    sx = sy * math.cos(math.radians(county.centroid.y))

    def metres(g):
        return affinity.scale(g, xfact=sx, yfact=sy, origin=(0, 0))
    assert metres(county).buffer(10).covers(metres(part))                  # within 10 m of Idaho County's outline
    assert 0.70 <= part.area / county.area <= 0.80 and 0.70 <= tz["pacific_share"] <= 0.80


def test_tennessees_two_files_give_each_eastern_county_the_same_outline():
    every = {c["geoid"]: c for c in json.loads((REFERENCE / "tn-counties.json").read_text())["counties"]}
    eastern = json.loads((REFERENCE / "tn-eastern-time-counties.json").read_text())
    assert len(eastern["counties"]) == 30
    assert all(c == every[c["geoid"]] for c in eastern["counties"])
    assert eastern["source"] == json.loads((REFERENCE / "tn-counties.json").read_text())["source"]
    assert eastern["source"]["as_received"].startswith("Roane County's outline as received touches itself")


@pytest.mark.parametrize("state, field, county", [
    ("TX", "Lubbock County", "Lubbock County"),
    ("TX", "LUBBOCK", "Lubbock County"),
    ("TX", "COMAL", "Comal County"),
    ("MN", "St. Louis", "St. Louis County"),
    ("MN", "ST LOUIS COUNTY", "St. Louis County"),
    ("IN", "St. Joseph", "St. Joseph County"),
    ("MO", "St. Louis City", "St. Louis city"),
    ("MO", "St. Louis", "St. Louis County"),
    ("LA", "East Baton Rouge Parish", "East Baton Rouge Parish"),
    ("LA", "East Baton Rouge", "East Baton Rouge Parish"),
    ("LA", "De Soto Parish", "DeSoto Parish"),
    ("LA", "Pointe Coupee", "Pointe Coupée Parish"),
    ("LA", "POINTE COUPEE PARISH", "Pointe Coupée Parish"),
    ("OK", "Le Flore", "LeFlore County"),
    ("OK", "Le Flore County", "LeFlore County"),
    ("OK", "Murray County", "Murray County"),
    ("OR", "Multnomah", "Multnomah County"),
    ("LA", "E. BATON ROUGE", "East Baton Rouge Parish"),
    ("LA", "W BATON ROUGE", "West Baton Rouge Parish"),
    ("LA", "W. Feliciana", "West Feliciana Parish"),
    ("LA", "E CARROLL PARISH", "East Carroll Parish"),
    ("MT", "Lewis & Clark", "Lewis and Clark County"),
    ("MT", "LEWIS AND CLARK COUNTY", "Lewis and Clark County"),
    ("MN", "Saint Louis County", "St. Louis County"),
    ("MO", "Saint Louis City", "St. Louis city"),
    ("MO", "Saint Louis", "St. Louis County"),
    ("MO", "Sainte Genevieve", "Ste. Genevieve County"),
    ("MO", "Ste. Genevieve County", "Ste. Genevieve County"),
])
def test_a_county_field_finds_its_county(state, field, county):
    assert S.named_county(state, field)[1] == county


@pytest.mark.parametrize("state, field", [("TX", "Nowhere County"), ("TX", ""), ("TX", None), ("LA", "Parish"),
                                          ("LA", "E."), ("LA", "S"), ("LA", "WEST DELTA AREA"), ("MN", "Saint"),
                                          ("TX", "N/A")])
def test_a_county_field_that_names_no_county_finds_none(state, field):
    assert S.named_county(state, field) is None


def test_county_key_folds_accents():
    assert S.county_key("Pointe Coupee") == S.county_key("Pointe Coupée Parish") == "pointecoupee"
    assert S.county_key("SAINT LUCIE") == S.county_key("St. Lucie County")
    assert S.county_key("De Soto") == S.county_key("DeSoto Parish")
    hit = S.county_named_in(S.county_outlines(REFERENCE / "la-counties.json"), "POINTE COUPEE")
    assert hit[:2] == ("22077", "Pointe Coupée Parish")


def test_county_key_reads_a_one_letter_direction_an_ampersand_and_saint():
    assert S.county_key("E. BATON ROUGE") == S.county_key("East Baton Rouge Parish") == "eastbatonrouge"
    assert S.county_key("Lewis & Clark") == S.county_key("Lewis and Clark County") == "lewisandclark"
    assert S.county_key("Saint Louis County") == S.county_key("St. Louis County") == "stlouis"
    assert S.county_key("Sainte Genevieve") == S.county_key("Ste. Genevieve County") == "stegenevieve"
    # only a first word of one letter is a direction: an "E" inside a name, or a lone letter, stays as it is
    assert S.county_key("Prince E Island") == "princeeisland" and S.county_key("E") == "e"
    hit = S.county_named_in(S.county_outlines(REFERENCE / "la-counties.json"), "E. BATON ROUGE")
    assert hit[:2] == ("22033", "East Baton Rouge Parish")


# scripts/county_coverage.py on invented states (state code ZZ, FIPS 99)
def _feature(geoid, name, ring):
    return {"type": "Feature", "properties": {"NAME": name, "GEOID": geoid, "BASENAME": name.split()[0]},
            "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in ring]]}}


def _answer(*features):
    return {"type": "FeatureCollection", "features": list(features)}


WEST = [(0, 0), (1, 0), (1, 0.4999), (1.0001, 0.5), (1, 0.5001), (1, 1), (0, 1), (0, 0)]
EAST = [(1, 0), (2, 0), (2, 1), (1, 1), (1, 0.5001), (1.0001, 0.5), (1, 0.4999), (1, 0)]


@pytest.fixture
def zz(monkeypatch):
    def states(count):
        monkeypatch.setitem(CC.STATES, "ZZ", ("99", count))
    return states


def test_a_valid_coverage_comes_out_valid_with_one_shared_line(zz):
    zz(2)
    west = [(x + 0.123456789, y) for x, y in WEST]
    east = [(x + 0.123456789, y) for x, y in EAST]
    rows, pinched = CC.counties("ZZ", _answer(_feature("99002", "East County", east),
                                              _feature("99001", "West County", west)))
    assert [r["geoid"] for r in rows] == ["99001", "99002"] and pinched == []
    geoms = [shape(r["geometry"]) for r in rows]
    assert all(g.is_valid for g in geoms) and shapely.coverage_is_valid(geoms)

    def shared(g):
        return sorted({tuple(c) for c in shapely.get_coordinates(g).tolist() if abs(c[0] - 1.12346) < 0.01})
    assert shared(geoms[0]) == shared(geoms[1]) == [(1.12346, 0.0), (1.12346, 1.0)]
    coords = shapely.get_coordinates(geoms).ravel().tolist()
    assert all(round(c, 5) == c for c in coords)


def test_the_document_cites_the_full_resolution_query(zz):
    zz(2)
    doc = CC.document("ZZ", _answer(_feature("99001", "West County", WEST), _feature("99002", "East County", EAST)),
                      "2026-12-23T14:00:00Z")
    assert doc["source"]["url"] == CC.url("99") and "maxAllowableOffset" not in doc["source"]["url"]
    assert doc["source"]["fetched_at"] == "2026-12-23T14:00:00Z" and doc["source"]["generalised"] == CC.GENERALISED
    assert "as_received" not in doc["source"] and doc["rule"] == CC.RULE


def test_two_counties_that_do_not_meet_stop_it(zz):
    zz(2)
    west = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    east = [(1.0001, 0), (2, 0), (2, 1), (1.0001, 1), (1.0001, 0)]
    with pytest.raises(SystemExit, match=r"as received do not make one area: their union has 2 part\(s\)"):
        CC.counties("ZZ", _answer(_feature("99001", "West County", west), _feature("99002", "East County", east)))


def test_parts_apart_from_the_rest_are_taken_only_where_apart_names_them(zz, monkeypatch):
    zz(2)
    west = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    island = [(3, 0), (3.01, 0), (3.01, 0.01), (3, 0.01), (3, 0)]
    answer = _answer(_feature("99001", "West County", west), _feature("99002", "Island County", island))
    with pytest.raises(SystemExit, match=r"2 part\(s\)"):
        CC.counties("ZZ", answer)
    monkeypatch.setitem(CC.APART, "ZZ", 1)
    rows, _ = CC.counties("ZZ", answer)
    assert [r["geoid"] for r in rows] == ["99001", "99002"]
    assert CC.APART == {"NY": 2, "CA": 6, "ZZ": 1} and CC.SCRIPTS["NY"] == ("ny_counties", [])
    assert CC.GAPS == {"NJ": 2} and CC.SCRIPTS["MI"] == ("farm_counties", ["MI"])


def test_an_enclosed_gap_stops_it(zz):
    zz(3)
    south = [(0, 0), (3, 0), (3, 1), (2, 1), (1, 1), (0, 1), (0, 0)]
    west = [(0, 1), (1, 1), (1, 2), (0, 2), (0, 1)]
    north_east = [(2, 1), (3, 1), (3, 3), (0, 3), (0, 2), (1, 2), (2, 2), (2, 1)]
    with pytest.raises(SystemExit, match=r"1 part\(s\) and 1 enclosed gap\(s\)"):
        CC.counties("ZZ", _answer(_feature("99001", "South County", south), _feature("99002", "West County", west),
                                  _feature("99003", "North County", north_east)))


def test_a_simplification_that_changes_the_states_area_stops_it(zz):
    zz(1)
    # a 0.001-degree county with a bump 0.0001 high on its outer line: the simplifier takes the bump (1% of the area)
    bump = [(0, 0), (0.0004, 0), (0.0005, -0.0001), (0.0006, 0), (0.001, 0), (0.001, 0.001), (0, 0.001), (0, 0)]
    with pytest.raises(SystemExit, match="of the area received"):
        CC.counties("ZZ", _answer(_feature("99001", "Bump County", bump)))


def test_a_self_crossing_ring_as_received_stops_it(zz):
    zz(1)
    with pytest.raises(SystemExit, match="Self-intersection"):
        CC.counties("ZZ", _answer(_feature("99001", "Bow County", [(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)])))


PINCH = [(0, 0), (4, 0), (4, 4), (2, 4), (3, 3), (1, 3), (2, 4), (0, 4), (0, 0)]


def test_a_ring_touching_itself_at_one_point_is_written_as_the_same_area(zz, capsys):
    zz(2)
    pinched = PINCH
    lobe = [(2, 4), (1, 3), (3, 3), (2, 4)]        # the county inside the pinched lobe, as Roane's neighbour fills it
    assert shapely.is_valid_reason(shape(_feature("99001", "Pinch County", pinched)["geometry"])).startswith(
        "Ring Self-intersection")
    doc = CC.document("ZZ", _answer(_feature("99001", "Pinch County", pinched), _feature("99002", "Lobe County", lobe)),
                      "2026-12-23T14:00:00Z")
    g = shape(doc["counties"][0]["geometry"])
    assert g.is_valid and g.area == 15.0 and len(g.interiors) == 1
    assert shape(doc["counties"][1]["geometry"]).equals(shape(_feature("99002", "x", lobe)["geometry"]))
    assert doc["source"]["as_received"].count("touches itself") == 1
    assert doc["source"]["as_received"] == ("Pinch County's outline as received touches itself at one point; it is "
                                            "written as the same area in valid form.")
    assert "Pinch County (99001)" in capsys.readouterr().out


@pytest.mark.parametrize("rings", [
    pytest.param([[(0, 0), (8, 0), (8, 8), (6, 8), (7, 7), (5, 7), (6, 8), (2, 8), (3, 7), (1, 7), (2, 8), (0, 8), (0, 0)]],
                 id="two touches"),
    pytest.param([[(0, 0), (4, 0), (4, 2), (6, 2), (4, 2), (4, 4), (2, 4), (3, 3), (1, 3), (2, 4), (0, 4), (0, 0)]],
                 id="a touch and an out-and-back spike"),
    pytest.param([[(0, 0), (4, 0), (4, 4), (2, 4), (2, 2), (2, 4), (0, 4), (0, 0)]], id="an out-and-back spike"),
    pytest.param([[(0, 0), (1, 0), (1, 0.5), (3, 0.5), (3, 0), (4, 0), (4, 1), (3, 1), (3, 0.5), (1, 0.5), (1, 1), (0, 1),
                   (0, 0)]], id="a retraced segment"),
    pytest.param([PINCH, [(0.5, 0.5), (1.5, 1.5), (1.5, 0.5), (0.5, 1.5), (0.5, 0.5)]], id="a touch and a crossing hole"),
    pytest.param([PINCH, [(5, 5), (6, 5), (6, 6), (5, 6), (5, 5)]], id="a touch and a hole outside its shell"),
    pytest.param([PINCH, [(-0.5, 1), (1, 1), (1, 2), (-0.5, 2), (-0.5, 1)]], id="a touch and a hole across its shell"),
    pytest.param([[(x - 100, y + 40) for x, y in PINCH], [(-95, 41), (-94.99999, 41), (-95, 41.00001), (-95, 41)]],
                 id="a touch and a tiny hole outside its shell"),
])
def test_a_touch_with_any_other_fault_stops_it(zz, rings):
    zz(1)
    feature = _feature("99001", "Fault County", rings[0])
    feature["geometry"]["coordinates"] = [[list(p) for p in r] for r in rings]
    with pytest.raises(SystemExit, match=r"Fault County \(99001\)"):
        CC.counties("ZZ", _answer(feature))


@pytest.mark.parametrize("geometry", [
    pytest.param({"type": "MultiPolygon", "coordinates": [[[[0, 0], [1, 0], [1, 1], [0, 0]]], []]}, id="an empty part"),
    pytest.param({"type": "Polygon", "coordinates": [[0, 1, 2, 0]]}, id="positions that are not pairs"),
    pytest.param({"type": "Polygon", "coordinates": []}, id="no ring"),
])
def test_a_malformed_outline_stops_it_with_its_own_message(zz, geometry):
    zz(1)
    feature = _feature("99001", "Broken County", [(0, 0), (1, 0), (1, 1), (0, 0)])
    feature["geometry"] = geometry
    with pytest.raises(SystemExit, match=r"Broken County \(99001\)"):
        CC.counties("ZZ", _answer(feature))


@pytest.mark.parametrize("rings, kind, parts, holes", [
    pytest.param([PINCH], "Polygon", 1, 1, id="a shell with a lobe inside: a shell and a hole"),
    pytest.param([[(0, 0), (2, 0), (2, 2), (4, 2), (4, 4), (2, 4), (2, 2), (0, 2), (0, 0)],
                  [(3, 3), (3.5, 3), (3.5, 3.5), (3, 3)]], "MultiPolygon", 2, 1,
                 id="a shell of two lobes: two polygons touching, each with its own holes"),
    pytest.param([[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)],
                  [(2, 2), (4, 2), (4, 4), (6, 4), (6, 6), (4, 6), (4, 4), (2, 4), (2, 2)]], "Polygon", 1, 2,
                 id="a hole of two lobes: two holes"),
])
def test_a_single_touch_is_split_into_its_valid_form(rings, kind, parts, holes):
    from shapely.geometry import Polygon
    g = Polygon(rings[0], rings[1:])
    fixed, _ = CC._pinch("Touch County (99001)", g)
    assert fixed.is_valid and fixed.geom_type == kind and fixed.area == g.area
    assert len(CC._polygons(fixed)) == parts and sum(len(p.interiors) for p in CC._polygons(fixed)) == holes


def test_a_wrong_county_count_stops_it(zz):
    zz(3)
    with pytest.raises(SystemExit, match="not ZZ's 3"):
        CC.counties("ZZ", _answer(_feature("99001", "West County", WEST), _feature("99002", "East County", EAST)))


@pytest.mark.parametrize("geoids", [("99001", "99001"), ("98001", "99002"), ("9901", "99002")])
def test_a_wrong_or_repeated_geoid_stops_it(zz, geoids):
    zz(2)
    with pytest.raises(SystemExit):
        CC.counties("ZZ", _answer(_feature(geoids[0], "West County", WEST), _feature(geoids[1], "East County", EAST)))


def test_an_overlap_in_the_input_stops_it(zz):
    zz(2)
    over = [(0.5, 0), (1.5, 0), (1.5, 1), (0.5, 1), (0.5, 0)]
    with pytest.raises(SystemExit, match="not a valid coverage"):
        CC.counties("ZZ", _answer(_feature("99001", "West County", WEST), _feature("99002", "Over County", over)))


def test_an_unclosed_ring_stops_it(zz):
    zz(1)
    with pytest.raises(SystemExit, match="not closed"):
        CC.counties("ZZ", _answer(_feature("99001", "Open County", [(0, 0), (1, 0), (1, 1), (0, 1)])))


def test_a_saved_answer_needs_its_fetch_time(zz, tmp_path):
    zz(2)
    path = tmp_path / "zz.geojson"
    path.write_text(json.dumps(_answer(_feature("99001", "West County", WEST))))
    with pytest.raises(SystemExit, match="--fetched-at"):
        CC.answer("ZZ", ["--file", str(path)])
    doc, fetched_at = CC.answer("ZZ", ["--file", str(path), "--fetched-at", "2026-12-23T14:00:00Z"])
    assert fetched_at == "2026-12-23T14:00:00Z" and len(doc["features"]) == 1
