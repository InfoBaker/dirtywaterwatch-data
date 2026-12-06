"""Water records for the streams the consent-decree reports name (wave 5 follow-ups, 2026-12-06): Jackson's Town, Cany
and White Oak creeks and DeKalb County's streams built from NHD (data/waters-nhd.json, ingest.waters_from_nhd --names
research/ms/receiving-waters-missing-jxn.json and research/ga/receiving-waters-missing-dekalb.json; March Creek a hand
record), the County's spellings read by its reader inside the County only (ga_dekalb_cd_quarterly.SPELLINGS, never
statewide aliases), and the names with no stream of their own, or one other streams of the state share, left listed.
Each record was checked against the reports' own places (the street addresses, geocoded, and their downstream path).
Reads the real water files; no network."""
import copy
import json
from pathlib import Path

import pytest

from build import status as S
from common import DATA_DIR
from ingest import cd_report_common as C
from ingest import echo_sewer_overflow_events as E
from ingest import ga_dekalb_cd_quarterly as G
from ingest import ms_jxn_sewer_quarterly as M

ROOT = Path(__file__).resolve().parents[2]
JXN_NAMES = ROOT / "research" / "ms" / "receiving-waters-missing-jxn.json"
DEKALB_NAMES = ROOT / "research" / "ga" / "receiving-waters-missing-dekalb.json"
ONE = "the record of that name in the area"


@pytest.fixture(scope="module")
def jackson():
    return C.AreaWaters.load("MS", M.BOX)


@pytest.fixture(scope="module")
def dekalb():
    return G.area_waters()


@pytest.fixture(scope="module")
def nhd():
    return {w["slug"]: w for w in json.loads((DATA_DIR / "waters-nhd.json").read_text())["waters"]}


@pytest.fixture(scope="module")
def resolver():
    old = S._STATES
    S._STATES = set(S.rules_live_states(S.load_rules()) or []) | {"GA", "MS"}
    yield S.make_resolver()
    S._STATES = old


def test_jacksons_streams_have_their_own_records(jackson, nhd):
    for name, slug, gnis in (("Town Creek", "town-creek-678831-ms", "678831"), ("Cany Creek", "cany-creek-ms", "668051"),
                             ("White Oak Creek", "white-oak-creek-679605-ms", "679605")):
        assert jackson.match(name) == ([slug], ONE), name
        assert nhd[slug]["gnis_id"] == gnis and nhd[slug]["state"] == "MS" and nhd[slug]["source"] == "nhd"
    # the Town Creeks near Tupelo and Columbus and the White Oak Creek west of Jackson stay out of the city's box
    others = {"town-creek-ms", "town-creek-678845-ms", "white-oak-creek-ms"}
    assert others <= set(nhd)
    assert not others & {w["slug"] for n in ("town creek", "white oak creek") for w in jackson.by_name.get(n, [])}


def test_jacksons_names_with_no_stream_or_a_shared_one_stay_listed(jackson, nhd):
    for name in ("Belhaven Creek", "Three Mile Creek", "Eastover", "Bakers", "Big Creek"):
        assert jackson.match(name) == ([], "no record of that name in the area"), name
    assert "big-creek-ms" not in nhd             # twenty Mississippi streams carry the name (USGS GNIS)
    row = C.place_on_area(["Eastover"], jackson, M.AREA, True)
    assert row["water_slugs"] == [] and row["raw"]["_placement"] == "listed_only"


def test_the_cany_basin_is_read_as_gniss_cany_creek_and_placed(jackson):
    for cell in ("Cany", "Caney", "CANY"):
        name, reading = M.water_of(cell)
        assert name == "Cany Creek" and "we read it as Cany Creek" in reading
    row = C.place_on_area([M.water_of("Town")[0]], jackson, M.AREA, True)
    assert row["water_slugs"] == ["town-creek-678831-ms"] and row["water_match"] == "inferred"
    assert "we matched the name to our record of that water in Jackson" in row["raw"]["_place_basis"]


def test_dekalbs_streams_and_its_own_spellings(dekalb, nhd):
    for name, slug in (("Stephenson Creek", "stephenson-creek-ga"), ("Swift Creek", "swift-creek-stonecrest-ga"),
                       ("North Fork Nancy Creek", "north-fork-nancy-creek-ga"), ("Glenn Creek", "glenn-creek-ga"),
                       ("Morse Creek", "morse-creek-ga"),
                       # the County's spellings (SPELLINGS), inside the County's box only
                       ("Cobb Creek", "cobbs-creek-ga"), ("Lucky Shoal Creek", "lucky-shoals-creek-ga"),
                       ("Panthers Branch Creek", "panthers-branch-ga"), ("Barbashela", "barbashela-creek-ga"),
                       ("Lower Snapfinger Creek", "snapfinger-creek-ga"), ("Upper Snapfinger Creek", "snapfinger-creek-ga"),
                       ("Upper Crooked Creek", "crooked-creek-decatur-ga"), ("Marsh Creek", "march-creek-ga")):
        assert dekalb.match(name) == ([slug], ONE), name
    assert nhd["march-creek-ga"]["gnis_id"] == "325991" and nhd["march-creek-ga"]["hand"] is True
    assert not nhd["march-creek-ga"]["aliases"]          # the County's spelling is the reader's, not the record's


def test_the_countys_spellings_are_no_statewide_alias():
    """Review P2-2: the County's spellings live in its reader, not in data/water-aliases.json (indexed statewide)."""
    aliases = json.loads((DATA_DIR / "water-aliases.json").read_text())
    assert aliases["barbashela-creek-ga"] == ["Babashela Creek"]
    for slug, spellings in G.SPELLINGS.items():
        assert not set(spellings) & set(aliases.get(slug) or []), slug
    plain = C.AreaWaters.load("GA", G.BOX)                    # without the reader's table
    assert plain.match("Cobb Creek")[0] == [] and plain.match("Marsh Creek")[0] == []


def test_a_georgia_report_with_no_point_elsewhere_never_takes_dekalbs_records(resolver):
    # the County's spellings and the names left out; ("Lower Snapfinger Creek" reaches snapfinger-creek-ga through the
    # matcher's own qualifier rule, as on main: no alias of this branch's)
    for text in ("Cobb Creek", "Lucky Shoal Creek", "Upper Crooked Creek", "Marsh Creek", "Johnson Creek", "Corn Creek",
                 "Fowler Branch"):
        ev = {"event_id": "t:1", "source_id": "test", "event_type": "sso", "status": "unknown", "waterbody_text": text,
              "lat": None, "lon": None, "raw": {"state": "GA", "town": "Savannah"}}
        got = set(resolver.resolve(ev).get("water_slugs") or [])
        assert not got & {"cobbs-creek-ga", "lucky-shoals-creek-ga", "crooked-creek-decatur-ga", "snapfinger-creek-ga",
                          "march-creek-ga", "johnson-creek-ga", "corn-creek-ga", "fowler-branch-ga"}, (text, got)
    ms = {"event_id": "t:2", "source_id": "test", "event_type": "sso", "status": "unknown", "waterbody_text": "Big Creek",
          "lat": None, "lon": None, "raw": {"state": "MS", "town": "Gulfport"}}
    assert not resolver.resolve(ms).get("water_slugs")


def test_dekalb_names_with_no_stream_or_several_stay_listed(dekalb):
    # (Fowler Branch and Corn Creek have records since the history back-fill, with the other Georgia stream of each
    # name: tests/test_ga_dekalb_waters.py)
    for name in ("Cobb Fowler Creek", "Cobb Fowler Branch Creek", "Crockett Creek", "Perimeter Creek", "Peachtree Branch",
                 "South Fork Peavine Creek", "Northeast Creek", "Warren Creek", "Blue Creek", "Lamont Drive Branch",
                 "Glendale Tributary", "Browns Mill Lake", "Johnson Creek"):
        assert dekalb.match(name)[0] == [], name
    assert dekalb.match("Crooked Creek") == ([], "2 records of that name in the area")   # Dunwoody's and Stonecrest's


def test_a_named_tributary_with_a_record_is_placed_before_its_stream(dekalb):
    row = C.place_on_area(["North Fork Nancy Creek", "Nancy Creek"], dekalb, G.AREA, True)
    assert row["water_slugs"] == ["north-fork-nancy-creek-ga"]


def test_every_listed_name_has_a_record_a_reading_or_a_reason(jackson, dekalb):
    for path, waters in ((JXN_NAMES, jackson), (DEKALB_NAMES, dekalb)):
        d = json.loads(path.read_text())
        for r in d["rows"]:
            assert r.get("reason") and r["reports"] >= 1 and r["points"], (path.name, r["name"])
            assert r.get("place_check") or r.get("read_by_reader"), (path.name, r["name"])
        for r in d["resolved"]:
            assert r["slugs"] and set(waters.match(r["name"])[0]) == set(r["slugs"]), (path.name, r["name"])
        for r in d.get("left_out") or []:
            assert "would take every report naming" in r["reason"] and waters.match(r["name"])[0] == []
    assert {r["name"] for r in json.loads(JXN_NAMES.read_text())["rows"]} == {"Belhaven Creek", "Three Mile Creek",
                                                                             "Eastover", "Bakers"}
    assert {r["name"] for r in json.loads(DEKALB_NAMES.read_text())["left_out"]} == {"Johnson Creek"}


def test_epas_caney_reports_read_as_cany_creek_within_reach():
    doc = json.loads((Path(__file__).parent / "fixtures" / "ms_epa_sobe.json").read_text())
    t = {k: v for k, v in doc.items() if isinstance(v, list)}
    next(w for w in t["waters"] if w["sewer_overflow_bypass_event_key"] == "6027")["name_receiving_water"] = "CANEY"
    far, _, _ = E.build(copy.deepcopy(t), {"extract_date": "2026-11-04"})
    assert next(r for r in far if r["source_record_id"] == "MS0024295:1:1")["waterbody_text"] == "CANEY"   # 6 km off
    ev = next(e for e in t["events"] if e["sewer_overflow_bypass_event_key"] == "6027")
    ev["latitude_measure"], ev["longitude_measure"] = "32.257819", "-90.239505"     # a point EPA gives in the basin
    near, _, _ = E.build(copy.deepcopy(t), {"extract_date": "2026-11-04"})
    r = next(r for r in near if r["source_record_id"] == "MS0024295:1:1")
    assert r["waterbody_text"] == "Cany Creek" and r["raw"]["receiving_water_aliases"] == {"CANEY": "Cany Creek"}
