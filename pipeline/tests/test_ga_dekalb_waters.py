"""DeKalb County's streams after the history back-fill (2026-12-06): the water records built for the spills of 2012 to
2026 that were listed with their place (Camp Creek at Tucker, Fowler Branch, Lullwater, Corn, Pine Mountain and Tom George
creeks), the namesakes that keep Fowler Branch and Corn Creek shared names in Georgia, and the County's other spellings.
Each record was checked against the reports' street addresses, geocoded and traced downstream
(research/ga/dekalb-waters-check.json; the spellings in research/ga/dekalb-spellings-check.json). Reads the real water
files; no network."""
import json
import math
from pathlib import Path

import pytest
from shapely.geometry import Point, shape

from build import status as S
from common import DATA_DIR
from ingest import cd_report_common as C
from ingest import ga_dekalb_cd_quarterly as G

ROOT = Path(__file__).resolve().parents[2]
CHECK = json.loads((ROOT / "research" / "ga" / "dekalb-waters-check.json").read_text())
ONE = "the record of that name in the area"
KM_PER_DEG = 111 * math.cos(math.radians(33.8))          # the arithmetic of research/ga/dekalb-spellings-check.json
NEW = {"camp-creek-tucker-ga", "fowler-branch-ga", "lullwater-creek-ga", "corn-creek-ga", "pine-mountain-creek-ga",
       "tom-george-creek-ga"}


@pytest.fixture(scope="module")
def dekalb():
    return G.area_waters()


@pytest.fixture(scope="module")
def nhd():
    return {w["slug"]: w for w in json.loads((DATA_DIR / "waters-nhd.json").read_text())["waters"]}


@pytest.fixture(scope="module")
def resolver():
    old = S._STATES
    S._STATES = set(S.rules_live_states(S.load_rules()) or []) | {"GA"}
    yield S.make_resolver()
    S._STATES = old


def test_each_new_record_places_the_spills_it_should(dekalb, nhd):
    assert {r["slug"] for r in CHECK["records"]} == NEW
    for r in CHECK["records"]:
        w = nhd[r["slug"]]
        assert w["state"] == "GA" and w["source"] == "nhd" and w["gnis_id"] == r["gnis_id"], r["slug"]
        for name in r["county_names"]:                  # the record's name, and the County's forms of it (SPELLINGS)
            assert dekalb.match(name) == ([r["slug"]], ONE), name
        line = shape(w["geometry"])
        traced = [x for x in r["report_checks"] if x.get("point")]
        assert len(traced) == r["traced"] and sum(1 for x in traced if x["fits"]) == r["fit"], r["slug"]
        for x in traced:
            km = line.distance(Point(x["point"][1], x["point"][0])) * KM_PER_DEG
            assert abs(km - x["km_to_record"]) < 0.05, x["record"]
            if x["fits"] and "high resolution" in r["from"]:
                # NHDPlus V2.1 does not carry these Yellow River tributaries: the address drains to the river they join
                assert x["downstream_gnis"][0] == "326124" and km < 1.5, x["record"]
            elif x["fits"]:
                assert r["gnis_id"] in x["downstream_gnis"] and km < 2.5, x["record"]
        misses = [x["record"] for x in traced if not x["fits"]]
        assert len(misses) <= len(traced) / 2 and all(m in r["finding"] for m in misses), r["slug"]


def test_the_countys_camp_creek_is_its_own_record_and_the_others_stay_out_of_its_area(dekalb, nhd):
    """Camp Creek, Fowler Branch and Corn Creek name other Georgia streams too: inside the County only its own record
    matches, and the others are records outside its box."""
    for name, mine, others in (("Camp Creek", "camp-creek-tucker-ga", {"camp-creek-ga", "camp-creek-atlanta-ga",
                                                                       "camp-creek-alpharetta-ga"}),
                               ("Fowler Branch", "fowler-branch-ga", {"fowler-branch-355900-ga"}),
                               ("Corn Creek", "corn-creek-ga", {"corn-creek-young-harris-ga"})):
        assert dekalb.match(name) == ([mine], ONE), name
        assert others <= set(nhd)
        assert not others & {w["slug"] for w in dekalb.by_name[C._name_key(name)]}
        assert all(not C.reaches_box(nhd[s], G.BOX) for s in others), name


def test_a_shared_name_has_two_records_in_georgia_or_one_gnis_stream(nhd):
    """A lone record of a name takes every Georgia report naming it with no point (the status resolver checks no
    distance without a point). So each new record's name is either the only GNIS stream of its name in Georgia, or held
    by two or more Georgia records."""
    unique = {"Lullwater Creek", "Pine Mountain Creek", "Tom George Creek"}      # USGS GNIS: one each in Georgia
    for slug in NEW:
        name = nhd[slug]["name"]
        same = [w["slug"] for w in nhd.values() if w["state"] == "GA" and S.norm_name(w["name"]) == S.norm_name(name)]
        assert name in unique or len(same) >= 2, (slug, same)
    for slug, gnis in (("fowler-branch-355900-ga", "355900"), ("corn-creek-young-harris-ga", "327528")):
        assert nhd[slug]["gnis_id"] == gnis and nhd[slug]["hand"] is True


def test_a_same_named_stream_elsewhere_in_georgia_takes_nothing(resolver):
    """A Georgia report naming one of these with no point and a town elsewhere takes none of the County's records; with
    a point near the other stream of the name it goes to that stream, and near the County's to the County's."""
    dekalbs = NEW | {"intrenchment-creek-ga", "crooked-creek-decatur-ga", "north-fork-peachtree-creek-ga",
                     "shoal-creek-candler-mcafee-ga", "conley-creek-ga", "pole-bridge-creek-ga", "snapfinger-creek-ga"}
    # ("Pole Bridge" and "Snapfinger" reach their creeks statewide through the matcher's own stem rule, as on main: no
    # alias of this change)
    for text in ("Camp Creek", "Fowler Branch", "Fowler Branch Creek", "Fowler Creek", "Corn Creek", "Camping Creek",
                 "Entrenchment Creek", "North Crooked Creek", "North Peachtree Creek", "Shoals Creek", "Conley Crrek"):
        ev = {"event_id": "t:1", "source_id": "test", "event_type": "sso", "status": "unknown", "waterbody_text": text,
              "lat": None, "lon": None, "raw": {"state": "GA", "town": "Savannah"}}
        got = set(resolver.resolve(ev).get("water_slugs") or [])
        assert not got & dekalbs, (text, got)
    for text, lat, lon, want in (("Fowler Branch", 34.2105, -83.1420, "fowler-branch-355900-ga"),
                                 ("Fowler Branch", 33.7273, -84.2287, "fowler-branch-ga"),
                                 ("Corn Creek", 34.9400, -83.8370, "corn-creek-young-harris-ga"),
                                 ("Camp Creek", 33.8600, -84.1800, "camp-creek-tucker-ga")):
        ev = {"event_id": "t:2", "source_id": "test", "event_type": "sso", "status": "unknown", "waterbody_text": text,
              "lat": lat, "lon": lon, "raw": {"state": "GA"}}
        assert resolver.resolve(ev).get("water_slugs") == [want], (text, want)


def test_no_name_placed_before_moves_and_the_new_ones_place(dekalb):
    """Every stream and tributary name the County's saved reports give, as the reader matched it before this change:
    no name placed before moves to another water; the names newly placed match their records; the rest stay listed."""
    p = CHECK["placement"]
    for name, slugs in p["placed_before"].items():
        assert sorted(dekalb.match(name)[0]) == sorted(slugs), name
    for name, slugs in p["newly_placed"].items():
        assert dekalb.match(name)[0] == slugs, name
    for name in p["still_listed"]:
        assert dekalb.match(name)[0] == [], name
    # the reports' Rock Creek (near Emory) is not Rockdale County's (GNIS 321725), and Peachtree Creek's record begins
    # outside the County
    assert dekalb.match("ROCK CREEK")[0] == [] and dekalb.match("Peachtree Creek")[0] == []
    assert CHECK["replay"]["placed_spills_moved"] == 0
    assert sum(CHECK["replay"]["newly_placed"].values()) == (CHECK["replay"]["before"]["spills_listed"]
                                                            - CHECK["replay"]["after"]["spills_listed"])


def test_every_spill_still_listed_has_a_reason():
    listed = CHECK["still_listed"]
    assert sum(x["spills"] for x in listed) == CHECK["replay"]["after"]["spills_listed"]
    for x in listed:
        assert x["reason"] and x["names"] and x["spills"] >= 1, x["names"]
    text = json.dumps(CHECK)
    assert '"address"' not in text                       # points and towns only, no street addresses
