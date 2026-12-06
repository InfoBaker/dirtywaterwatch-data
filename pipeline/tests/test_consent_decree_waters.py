"""Water records for the streams the consent-decree reports name (wave 5 follow-ups, 2026-12-06): Jackson's Town, Cany,
White Oak and Big creeks and DeKalb County's streams built from NHD (data/waters-nhd.json, ingest.waters_from_nhd
--names research/ms/receiving-waters-missing-jxn.json and research/ga/receiving-waters-missing-dekalb.json), the
County's spellings as aliases (data/water-aliases.json), and the names with no stream of their own left listed. Each
record was checked against the reports' own places (the street addresses, geocoded, and their downstream path).
Reads the real water files; no network."""
import copy
import json
from pathlib import Path

import pytest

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
    return C.AreaWaters.load("GA", G.BOX)


@pytest.fixture(scope="module")
def nhd():
    return {w["slug"]: w for w in json.loads((DATA_DIR / "waters-nhd.json").read_text())["waters"]}


def test_jacksons_streams_have_their_own_records(jackson, nhd):
    for name, slug, gnis in (("Town Creek", "town-creek-678831-ms", "678831"), ("Cany Creek", "cany-creek-ms", "668051"),
                             ("White Oak Creek", "white-oak-creek-679605-ms", "679605"),
                             ("Big Creek", "big-creek-ms", "667103")):
        assert jackson.match(name) == ([slug], ONE), name
        assert nhd[slug]["gnis_id"] == gnis and nhd[slug]["state"] == "MS" and nhd[slug]["source"] == "nhd"
    # the Town Creeks near Tupelo and Columbus and the White Oak Creek west of Jackson stay out of the city's box
    assert "town-creek-ms" in nhd and "town-creek-678845-ms" in nhd and "white-oak-creek-ms" in nhd
    others = {"town-creek-ms", "town-creek-678845-ms", "white-oak-creek-ms"}
    assert not others & {s for n in ("town creek", "white oak creek") for s in
                         (w["slug"] for w in jackson.by_name.get(n, []))}


def test_jacksons_basins_with_no_stream_of_that_name_stay_listed(jackson):
    for name in ("Belhaven Creek", "Three Mile Creek", "Eastover", "Bakers"):
        assert jackson.match(name) == ([], "no record of that name in the area"), name
    row = C.place_on_area(["Eastover"], jackson, M.AREA, True)
    assert row["water_slugs"] == [] and row["raw"]["_placement"] == "listed_only"


def test_the_cany_basin_is_read_as_gniss_cany_creek_and_placed(jackson):
    for cell in ("Cany", "Caney", "CANY"):
        name, reading = M.water_of(cell)
        assert name == "Cany Creek" and "we read it as Cany Creek" in reading
    row = C.place_on_area([M.water_of("Town")[0]], jackson, M.AREA, True)
    assert row["water_slugs"] == ["town-creek-678831-ms"] and row["water_match"] == "inferred"
    assert "we matched the name to our record of that water in Jackson" in row["raw"]["_place_basis"]


def test_dekalbs_streams_and_spellings(dekalb):
    for name, slug in (("Stephenson Creek", "stephenson-creek-ga"), ("Corn Creek", "corn-creek-ga"),
                       ("Fowler Branch", "fowler-branch-ga"), ("Fowler Branch Creek", "fowler-branch-ga"),
                       ("Swift Creek", "swift-creek-stonecrest-ga"), ("North Fork Nancy Creek", "north-fork-nancy-creek-ga"),
                       ("Glenn Creek", "glenn-creek-ga"), ("Morse Creek", "morse-creek-ga"),
                       ("Johnson Creek", "johnson-creek-ga"),
                       # the County's spellings of streams already on file (aliases)
                       ("Cobb Creek", "cobbs-creek-ga"), ("Lucky Shoal Creek", "lucky-shoals-creek-ga"),
                       ("Panthers Branch Creek", "panthers-branch-ga"), ("Barbashela", "barbashela-creek-ga"),
                       ("Lower Snapfinger Creek", "snapfinger-creek-ga"), ("Upper Snapfinger Creek", "snapfinger-creek-ga"),
                       ("Upper Crooked Creek", "crooked-creek-decatur-ga")):
        assert dekalb.match(name) == ([slug], ONE), name


def test_dekalb_names_with_no_stream_or_several_stay_listed(dekalb):
    for name in ("Cobb Fowler Creek", "Cobb Fowler Branch Creek", "Crockett Creek", "Perimeter Creek", "Peachtree Branch",
                 "South Fork Peavine Creek", "Marsh Creek", "Northeast Creek", "Warren Creek", "Blue Creek",
                 "Lamont Drive Branch", "Glendale Tributary", "Browns Mill Lake"):
        assert dekalb.match(name)[0] == [], name
    assert dekalb.match("Crooked Creek") == ([], "2 records of that name in the area")   # Dunwoody's and Stonecrest's


def test_a_named_tributary_with_a_record_is_placed_before_its_stream(dekalb):
    row = C.place_on_area(["North Fork Nancy Creek", "Nancy Creek"], dekalb, G.AREA, True)
    assert row["water_slugs"] == ["north-fork-nancy-creek-ga"]


def test_every_listed_name_has_a_record_or_a_reason_in_its_names_file(jackson, dekalb):
    for path, waters in ((JXN_NAMES, jackson), (DEKALB_NAMES, dekalb)):
        d = json.loads(path.read_text())
        for r in d["rows"]:
            assert r.get("reason") and r["reports"] >= 1 and r["points"], (path.name, r["name"])
        for r in d["resolved"]:
            assert r["slugs"] and set(waters.match(r["name"])[0]) == set(r["slugs"]), (path.name, r["name"])
    assert {r["name"] for r in json.loads(JXN_NAMES.read_text())["rows"]} == {"Belhaven Creek", "Three Mile Creek",
                                                                             "Eastover", "Bakers"}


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
