"""MDE's animal feeding operation violations (ingest/md_mde_afo_violations.py): the inspections whose violation text
records livestock waste outside its storage, as farm waste releases.
fixtures/md_mde_afo_violations/rows.json is the whole answer of opendata.maryland.gov for the data set ksqf-gaqd
(219 rows, 2026-12-23), every field as served; it holds no telephone number or e-mail address. meta.json is the data
set's description cut to the fields the reader reads (its name, rowsUpdatedAt and its columns' names and types).
Run from pipeline/: python -m pytest tests/test_md_mde_afo_violations.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import md_mde_afo_violations as M  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "md_mde_afo_violations"
AT = "2026-12-23T15:00:00Z"
ROWS = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))
META = json.loads((FIX / "meta.json").read_text(encoding="utf-8"))
# the md-mde-afo source's points for the five sites of the selected inspections, as its permit list gave them on
# 2026-12-23 (site 160796 has no point in the list)
OPS = {"source_id": "md-mde-afo", "read_at": "2026-12-23T14:50:00Z", "count": 5, "operations": [
    {"source_key": "23560", "lat": 39.66054816, "lon": -76.08636787},
    {"source_key": "151610", "lat": 38.85399243, "lon": -75.80562911},
    {"source_key": "153783", "lat": 38.51713499, "lon": -75.71402507},
    {"source_key": "150711", "lat": 38.4483287, "lon": -75.60020056},
    {"source_key": "160796", "lat": None, "lon": None}]}


def text(i: int) -> str:
    return ROWS[i]["violation"]


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(M, "http_get", refuse)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)


def write(path: Path, obj) -> Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def run(tmp_path, rows=None, at=AT, ops=OPS, meta=META):
    out = tmp_path / "out.json"
    argv = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out),
            "--operations", str(write(tmp_path / "ops.json", ops) if ops is not None else tmp_path / "none.json"),
            "--rows", str(write(tmp_path / "rows.json", ROWS if rows is None else rows))]
    if meta is not None:
        argv += ["--meta", str(write(tmp_path / "meta.json", meta))]
    rc = M.main(argv)
    return rc, json.loads(out.read_text())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    rc, d = run(tmp_path_factory.mktemp("first"))
    assert rc == 0 and d["ok"] is True
    return {r["source_record_id"]: r for r in d["records"]}, d


# ---------------------------------------------------------------- selection, both ways

@pytest.mark.parametrize("i,cls", [
    (6, "waste_released"),        # silage leachate discharging into the adjacent wetlands and waterway
    (38, "waste_released"),       # liquid manure run-off discharging onto the farm land and into the woods edge
    (39, "waste_released"),       # leachate discharging into a wetland and waterway to the stormwater pond
    (138, "waste_released"),      # leachate draining outside the north wall of the PWSS
    (157, "waste_released"),      # leachate on the water in the swale which runs into the diversion ditch
    (174, "waste_released"),      # compost leachate on the ground that seeped from the structure
])
def test_the_violations_that_record_waste_leaving_its_storage_are_selected(i, cls):
    assert M.row_class(text(i)) == cls


@pytest.mark.parametrize("i,cls", [
    (112, "waste_at_structure"),   # litter spillage outside the structure, spilled over the backwall: no movement
    (134, "waste_at_structure"),   # manure spilled over the sidewall of the composter
    (100, "waste_at_structure"),   # composting leachate observed on the east side
    (119, "waste_at_structure"),   # minimal ponding of leachate in PWSS #1
    (143, "waste_at_structure"),   # compost leachate between the sidewall of the PWSS
    (1, "waste_at_structure"),     # residual tracking of manure on the HUA pads
    (7, "waste_at_structure"),     # litter stored on the rear HUA pad after a waterline leak
    (189, "waste_at_structure"),   # manure piled up off the end of the PWSS HUA
    (182, "structures_and_maintenance"),  # stormwater channelled into the PWSS
    (186, "structures_and_maintenance"),  # swales and ditches need cleaning for drainage of stormwater
    (103, "other"),                # feed spillage
    (147, "other"),                # waste feed on the feed tank pads
    (91, "other"),                 # steers confined in the drainage swale
    (8, "fees"),                   # 2023 Annual Fee NOV
    (0, "records_and_reports"),    # no documentation of the weekly inspection of the manure storage area
    (82, "records_and_reports"),   # 2022 AIR NOV
    (117, "records_and_reports"),  # AIR manure export tonnage
    (212, "records_and_reports"),  # no records of dairy manure transferred offsite
    (108, "mortality"),            # dead bird composter not used for bird mortality
    (177, "mortality"),            # composting in the PWSS
    (145, "structures_and_maintenance"),  # broken boards not repaired as the CNMP's schedule requires
    (30, "plans"), (217, "plans"),
    (31, "permits"),
    # "... with dry manure handling and storm-water from the facility flows to Connelly Mill Branch. The facility does
    # not have General Discharge Permit coverage." (150711): why the operation needs coverage, no material released
    (218, "permits"),
])
def test_the_other_violations_are_left_out_by_reason(i, cls):
    assert M.row_class(text(i)) == cls


@pytest.mark.parametrize("t", [
    "Manure was observed flowing from the stockpile into the road ditch.",
    "Liquid manure overflowed the lagoon and ran off toward Mud Creek.",
    "Process wastewater was discharging from the pipe into the stream.",
    "Poultry litter washed off the pad into the swale.",
    "Manure spilled into the creek.",                       # a spill into a place
    "Wastewater reached Mud Creek.",                        # reached, the water right after it
    "Goat waste flowed into the stream.",                   # the animals of the shared rules' list
    "Turkey litter washed into the creek.",
    "Sheep manure ran off onto the ground.",
    "The facility did not maintain the berm and manure flowed into the ditch.",   # the denial is another clause's
    "Manure from barn No. 4 flowed into the ditch.",                         # a number is no denial
    "The berm failed to prevent manure from flowing into the ditch.",         # a prevention that failed
    "The berm did not prevent manure from flowing into the ditch.",
    "Sow waste flowed into the stream.",
    "Goat litter washed into the creek.",
])
def test_a_waste_moving_to_a_ditch_or_a_water_is_selected(t):
    assert M.row_class(t) == "waste_released"


@pytest.mark.parametrize("t", [
    "No manure was discharged into the stream.",                  # denied
    "Repair the berm to prevent manure from flowing into the ditch.",   # a prevention
    "Manure has not reached Mud Creek.",
    "The manure storage area drains toward the ditch.",           # a structure's name, no waste moving
    "Poultry Waste Storage Structure discharges into the swale.",
    "Manure was spilled beside the composter.",
    "The waterline was leaking into the poultry house.",
    "Stormwater gets channeled into the PWSS.",
])
def test_a_text_with_no_waste_moving_beyond_its_storage_is_left_out(t):
    assert M.row_class(t) not in M.SELECTED


# HEDGED and DENIED_AFTER (added 2026-12-26 for the words of MDE's inspection reports, ingest/md_mde_afo_inspections.py)
@pytest.mark.parametrize("t,moved", [
    ("During a significant rain event the wastewater is likely to discharge into Basin Run.", False),
    ("Residual land applications of manure along the adjoining farm fields could have possibly washed into Basin "
     "Run.", False),
    ("If his operation is likely to cause a discharge of manure, litter or process wastewater from the production "
     "area into the ground or surface waters of this State, he will be required to obtain coverage.", False),
    ("Manure would flow into the ditch during a storm.", False),
    ("Leachate may enter the wetland.", False),
    ("Also, based on the observation of the facility operation, a discharge to ground or surface waters of this State "
     "of manure, litter or process wastewater from the production area under your control was not observed.", False),
    ("A discharge of manure into the ditch has not been observed.", False),
    # both ways: a likelihood after the movement, a month named May, and a denial in another clause leave it a movement
    ("Manure pit #3 shows evidence of a recent overflow which went over the berm and down the hill into the "
     "wetlands, where it is likely to discharge.", True),
    ("On May 3, 2026, manure was observed flowing into the ditch.", True),
    ("Residual wastewater travels along the ditch to the left and eventually discharges into Basin Run.", True),
    ("No erosion was observed, but leachate was draining into the swale.", True),
    # a denial after with an adverb, and the word present
    ("March 10, 2026, liquid manure discharge was not currently present in the field adjacent to the duck pond.",
     False),
    # a checklist's question states nothing; its answer after the question mark is read
    ("37. Any waste / wastewater leaving the application site or entering waters of the State? No Violations "
     "Observed", False),
    ("Is there any waste being discharged from the production area that enter waters of the State of Maryland?",
     False),
    ("Is there any waste leaving the site? Yes, manure was flowing into the road ditch.", True),
    # "to drain" with no article is the verb; a drain as the place still counts
    ("The basin directs the leachate flows to a vertical standpipe, which allows the leachate to drain through the "
     "holes into a 1000 gallon holding tank.", False),
    ("Leachate flowed to the storm drain.", True),
    # out through or from under a structure's walls
    ("A black compost leachate was observed on the ground that seeped from under the outer perimeter sidewall boards.",
     True),
    ("A black compost leachate was observed on the ground on the right side of the structure that seeped through the "
     "sidewall boards.", True),
    ("No leachate seeped through the sidewall boards.", False),
    ("Leachate drains through the curb into the collection tank.", False),
    # from a side of a structure
    ("It was also observed that compost leachate was on the ground that seeped from the north side of the structure "
     "that killed the vegetation.", True),
    ("Compost leachate did not seep from the north side of the structure.", False),
    # a road is a place beyond the storage
    ("Manure and animal debris has been spilled onto the roadway while transporting it to the manure lagoon.", True),
    ("No manure was spilled onto the road.", False),
])
def test_a_likelihood_a_condition_or_a_denial_after_the_movement_names_no_release(t, moved):
    assert bool(M.release_words(t)) is moved


# a hedge after the movement word: between the movement and its place, or after a waste the clause names past it
@pytest.mark.parametrize("t,moved", [
    ("This spilling out manure has the potential to mix with stormwater during a rain event and end up discharging "
     "into Glade creek.", False),
    ("It was observed that solid bedding pack manure stored on Dry Stack Storage2, located to the northeast of Barn5 "
     "was exposed to stormwater, which is flows to a drainage ditch, placing the manure in a position likely to "
     "discharge to discharge from a storm event below the 25-year 24-hour storm event.", False),
    ("Overflow of manure pit #3 possibly went over the berm and down into the wetlands.", False),
    ("Manure washed from the pen with the potential to run into the ditch.", False),
    # both ways: the movement reaches its place before any hedge, or the hedge follows the place with no waste between
    ("This spilling out manure was discharging into Glade creek.", True),
    ("Wastewater runs into Basin Run where it is likely to discharge.", True),
    ("Manure flowed into the ditch, which could carry it to Glade Creek.", True),
    ("Leachate was draining into the swale; the swale may overflow.", True),
])
def test_a_hedge_after_the_movement_word_names_no_release(t, moved):
    assert bool(M.release_words(t)) is moved


# ---------------------------------------------------------------- the records of the whole data set

def test_four_inspections_are_kept_and_every_row_is_counted(first):
    recs, d = first
    assert sorted(recs) == ["151610_20250331", "153783_20250618", "160796_20240906", "23560_20240215"]
    m = d["meta"]
    assert m["by_year"] == {"2024": 2, "2025": 2}
    assert m["selected_rows"] == {"waste_released": 6, "stormwater_to_water": 0}
    assert m["left_out"]["by_class"]["permits"] == 3
    assert sum(m["left_out"]["by_class"].values()) + 6 + m["read_counts"]["repeated_rows"] == 219
    assert m["read_counts"]["rows_by_year"] == {"2022": 7, "2024": 142, "2025": 58, "2026": 12}
    assert m["left_out"]["inspections"] == 107 and m["read_counts"]["inspections"] == 111
    assert all(r["farm"]["record_kind"] == "agency_record" and r["event_type"] == "farm_release" for r in recs.values())


def test_one_inspection_is_one_record_with_each_text(first):
    recs, _ = first
    r = recs["23560_20240215"]          # rows at 13:33:59 and 13:53:09 on one day
    assert r["event_id"] == "md-mde-afo-violations-farm:23560_20240215"
    assert len(r["raw"]["violations"]) == 3 and len(r["raw"]["rows"]) == 4
    assert r["raw"]["other_violations"] == [
        "The CNMP does not reflect the facilities current operations for added barns and BMP's."]
    assert r["farm"]["facility_as_written"] == "Benjamin Flahart/Kilby Farms LLC"
    assert r["material"] == "Silage Leachate; Liquid manure"


def test_the_inspection_day_is_the_report_time_with_no_start_and_no_end(first):
    recs, _ = first
    r = recs["23560_20240215"]
    assert r["reported_at"] == "2024-02-15T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["started_at"] is None and r["ended_at"] is None and r["status"] == "unknown"
    assert r["raw"]["date_basis"].startswith("violation_date, the date of the inspection")
    assert recs["153783_20250618"]["reported_at"] == "2025-06-18T00:00:00-04:00"
    assert "started_basis" not in r["raw"]


def test_the_water_answer_follows_the_shared_rules_and_the_name_is_the_texts(first):
    recs, _ = first
    k = recs["23560_20240215"]
    assert k["farm"]["water_reached"] == "not stated" and k["waterbody_text"] == "Basin Run"
    assert k["raw"]["water_name_basis"] == "the named waters the violation text writes"
    assert "reached_water" not in k["raw"]
    assert "150711_20260610" not in recs           # stormwater alone flowing to a water: left out under permits
    for key in ("151610_20250331", "153783_20250618", "160796_20240906"):
        assert recs[key]["farm"]["water_reached"] == "not stated" and recs[key]["waterbody_text"] is None


def test_the_permit_lists_point_is_kept_in_the_data_only(first):
    recs, d = first
    k = recs["23560_20240215"]
    assert (k["lat"], k["lon"], k["coord_source"]) == (None, None, None)
    assert k["raw"]["permit_list_point"] == {"site_number": "23560", "lat": 39.66054816, "lon": -76.08636787,
                                             "list": M.PERMIT_LIST, "list_read_at": "2026-12-23T14:50:00Z"}
    assert k["raw"]["permit_list_point_note"] == M.PERMIT_POINT_NOTE
    assert M.PERMIT_POINT_NOTE.endswith("It is kept in the record's data only.") and "release" not in M.PERMIT_POINT_NOTE
    n = recs["160796_20240906"]
    assert n["lat"] is None and "permit_list_point" not in n["raw"] and "permit_list_point_note" not in n["raw"]
    assert all(r["lat"] is None and r["coord_source"] is None for r in recs.values())
    assert d["meta"]["with_permit_list_point"] == 3


@pytest.mark.parametrize("t,moves", [
    ("Manure-laden stormwater flows to Mill Creek.", True),
    ("Stormwater mixed with leachate drains into the creek.", True),
    ("Storm-water from the facility flows to Connelly Mill Branch.", False),
    ("The facility maintained 155,000 chickens with dry manure handling and storm-water from the facility flows to "
     "Connelly Mill Branch.", False),
    ("The Stormwater gets channeled into PWSS.", False),
])
def test_stormwater_counts_only_with_a_livestock_waste_in_it(t, moves):
    assert bool(M.STORMWATER_TO.search(t)) is moves
    assert (M.row_class(t) in M.SELECTED) is moves


@pytest.mark.parametrize("lat,lon,flags", [(0, 0, {}), (40.9, -74.0, {}), (39.6, -76.0, {"point_outside_box": True}),
                                           (39.6, -76.0, {"point_not_a_coordinate": True}), (float("nan"), -76.0, {}),
                                           (True, -76.0, {})])
def test_a_point_outside_maryland_or_marked_by_the_list_is_none(tmp_path, lat, lon, flags):
    ops = {**OPS, "count": 1, "operations": [{"source_key": "23560", "lat": lat, "lon": lon, **flags}]}
    pts, _ = M.permit_points(write(tmp_path / "o.json", ops))
    assert pts == {}
    ok, _ = M.permit_points(write(tmp_path / "p.json", OPS))
    assert ok["23560"] == {"lat": 39.66054816, "lon": -76.08636787} and "160796" not in ok


@pytest.mark.parametrize("ops", [
    {**OPS, "operations": [], "count": 0},                                   # empty
    {**OPS, "count": 6},                                                     # differs from its own count
    {**OPS, "operations": OPS["operations"][:2], "count": 2},                # under nine tenths of the last
    {**OPS, "source_id": "md-other"},
])
def test_a_permit_list_that_is_not_whole_keeps_the_saved_points(tmp_path, ops):
    run(tmp_path)
    rc, d = run(tmp_path, at="2026-12-24T15:00:00Z", ops=ops)
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert d["meta"]["permit_list"]["used"] is False
    assert recs["23560_20240215"]["raw"]["permit_list_point"]["lat"] == 39.66054816
    assert recs["151610_20250331"]["raw"]["permit_list_point"]["lat"] == 38.85399243


def test_a_whole_list_without_a_sites_point_keeps_the_earlier_point_and_a_new_point_replaces_it(tmp_path):
    run(tmp_path)
    ops = {**OPS, "read_at": "2026-12-30T10:00:00Z", "operations": [
        {"source_key": "23560", "lat": None, "lon": None}, {"source_key": "151610", "lat": 38.86, "lon": -75.81},
        *OPS["operations"][2:]]}
    rc, d = run(tmp_path, at="2026-12-30T15:00:00Z", ops=ops)
    recs = {r["source_record_id"]: r for r in d["records"]}
    k, g = recs["23560_20240215"]["raw"]["permit_list_point"], recs["151610_20250331"]["raw"]["permit_list_point"]
    assert (k["lat"], k["list_read_at"]) == (39.66054816, "2026-12-23T14:50:00Z")
    assert (g["lat"], g["list_read_at"]) == (38.86, "2026-12-30T10:00:00Z")


def test_the_water_answer_reads_every_text_of_the_inspection():
    rows = [{**ROWS[6], "violation": "Manure flowed outside the lagoon. No waterways were affected."},
            {**ROWS[40], "violation": "Wastewater reached Mud Creek."}]
    state = {}
    M.fold(state, {"rows": rows}, AT)
    r = M.make_record("23560_20240215", state["inspections"]["23560_20240215"], {}, AT)
    alone = M.water_answer([rows[0]["violation"]])
    assert alone["answer"] == "no" and r["farm"]["water_reached"] != "no"
    rows = [{**ROWS[6], "violation": "Leachate drained outside the bunker."},
            {**ROWS[40], "violation": "The CNMP was not updated. No waterways were affected."}]
    state = {}
    M.fold(state, {"rows": rows}, AT)
    r = M.make_record("23560_20240215", state["inspections"]["23560_20240215"], {}, AT)
    assert r["farm"]["water_reached"] == "no" and "No waterways were affected" in r["raw"]["_no_water_reason"]


def test_a_missing_permit_list_keeps_the_points_of_the_last_join(tmp_path):
    run(tmp_path)
    rc, d = run(tmp_path, at="2026-12-24T15:00:00Z", ops=None)
    k = {r["source_record_id"]: r for r in d["records"]}["23560_20240215"]
    assert k["raw"]["permit_list_point"]["lat"] == 39.66054816 and d["meta"]["permit_list"]["used"] is False
    (tmp_path / "bad.json").write_text("{not json")
    rc = M.main(["--at", "2026-12-24T16:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
                 str(tmp_path / "o2.json"), "--operations", str(tmp_path / "bad.json")])
    d = json.loads((tmp_path / "o2.json").read_text())
    assert {r["source_record_id"]: r for r in d["records"]}["23560_20240215"]["raw"]["permit_list_point"]["lat"] == \
        39.66054816


def test_the_animal_and_the_operation_are_the_rows_own(first):
    recs, _ = first
    for r in recs.values():
        assert r["farm"]["animal"] in ("not stated", "poultry", "cattle", "mixed")
    assert recs["153783_20250618"]["farm"]["facility_as_written"] == "Dennis Tran/Unite Farm"
    assert recs["153783_20250618"]["raw"]["county"] == "Wicomico County"


# ---------------------------------------------------------------- saved records across reads

def test_a_second_read_neither_duplicates_nor_loses(tmp_path):
    _, a = run(tmp_path)
    rc, b = run(tmp_path, at="2026-12-24T15:00:00Z")
    assert rc == 0 and [r["event_id"] for r in a["records"]] == [r["event_id"] for r in b["records"]]


def test_a_row_or_an_inspection_gone_from_the_data_set_keeps_its_record(tmp_path):
    run(tmp_path)
    rows = [r for i, r in enumerate(ROWS) if i not in (39, 174, 175, 176)]
    rc, d = run(tmp_path, rows=rows, at="2026-12-24T15:00:00Z")
    recs = {r["source_record_id"]: r for r in d["records"]}
    k = recs["23560_20240215"]
    assert [x["violation"] for x in k["raw"]["rows_no_longer_listed"]] == [text(39)]
    assert k["raw"]["rows_no_longer_listed"][0]["_no_longer_listed_since"] == "2026-12-24"
    assert text(39).split()[0] in " ".join(k["raw"]["violations"])
    s = recs["153783_20250618"]
    assert s["raw"]["no_longer_listed_since"] == "2026-12-24" and s["raw"]["last_seen_in_source"] == "2026-12-23"
    assert d["meta"]["not_listed"] == ["153783_20250618"]


def test_a_cell_a_later_read_leaves_empty_keeps_the_saved_value(tmp_path):
    run(tmp_path)
    rows = copy.deepcopy(ROWS)
    for i in (6, 38, 39, 40):
        rows[i].pop("ai_name", None)
        rows[i].pop("county", None)
    rc, d = run(tmp_path, rows=rows, at="2026-12-24T15:00:00Z")
    k = {r["source_record_id"]: r for r in d["records"]}["23560_20240215"]
    assert k["farm"]["facility_as_written"] == "Benjamin Flahart/Kilby Farms LLC"
    assert k["raw"]["county"] == "Cecil County"
    assert k["raw"]["cells_from_an_earlier_read"] == {"ai_name": "2026-12-23", "county": "2026-12-23"}


def test_the_same_row_served_twice_is_kept_once(first):
    recs, d = first
    assert d["meta"]["read_counts"]["repeated_rows"] == 14
    state = {}
    stats = M.fold(state, {"rows": ROWS + [ROWS[6]]}, AT)
    assert stats["repeated_rows"] == 15 and len(state["inspections"]["23560_20240215"]["rows"]) == 4


# ---------------------------------------------------------------- failed reads keep the saved records

def _bad(kind):
    rows = copy.deepcopy(ROWS)
    if kind == "no_text":
        rows[5]["violation"] = " "
    elif kind == "no_site":
        del rows[5]["ai_id"]
    elif kind == "bad_date":
        rows[5]["violation_date"] = "2024-02-30T10:00:00.000"
    elif kind == "not_a_list":
        rows = {"rows": rows}
    return rows


@pytest.mark.parametrize("kind", ["no_text", "no_site", "bad_date", "not_a_list"])
def test_a_damaged_answer_is_refused_and_the_saved_records_stay(tmp_path, kind):
    _, a = run(tmp_path)
    rc, d = run(tmp_path, rows=_bad(kind), at="2026-12-24T15:00:00Z")
    assert d["ok"] is False and len(d["records"]) == len(a["records"]) == 4
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["dataset"]["last_failure"]["at"] == "2026-12-24T15:00:00Z"


def test_a_read_under_nine_tenths_is_refused_and_a_few_rows_fewer_is_taken(tmp_path):
    run(tmp_path)
    rc, d = run(tmp_path, rows=ROWS[:190], at="2026-12-24T15:00:00Z")
    assert d["ok"] is False and "short read" in d["error"] and len(d["records"]) == 4
    rc, d = run(tmp_path, rows=ROWS[:200], at="2026-12-25T15:00:00Z")
    assert d["ok"] is True


def test_a_description_without_a_needed_column_is_refused(tmp_path):
    meta = {**META, "columns": [c for c in META["columns"] if c["fieldName"] != "violation"]}
    rc, d = run(tmp_path, meta=meta)
    assert rc == 1 and d["ok"] is False and "lacks the columns violation" in d["error"]


# ---------------------------------------------------------------- the network

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """opendata.maryland.gov's answers to the reader's requests, each one recorded."""

    def __init__(self, monkeypatch, rows=None, meta=None, count=None, fail=None):
        self.rows, self.meta = (ROWS if rows is None else rows), (META if meta is None else meta)
        self.count, self.fail, self.seen = count, fail, []

        def get(url, *, params=None, **kw):
            assert kw.get("stream") is True and kw.get("allow_redirects") is False and kw.get("request_budget")
            what = "description" if url == M.META_URL else "count" if (params or {}).get("$select") else "rows"
            assert url in (M.META_URL, M.ROWS_URL)
            self.seen.append(what)
            if self.fail == what:
                raise requests.ConnectionError("Max retries exceeded with url: /resource?x=secret (Caused by x)")
            if what == "description":
                return Resp(json.dumps(self.meta).encode())
            if what == "count":
                return Resp(json.dumps([{"count": str(self.count if self.count is not None else len(self.rows))}])
                            .encode())
            return Resp(json.dumps(self.rows).encode())
        monkeypatch.setattr(M, "http_get", get)


def live(tmp_path, at=AT):
    out = tmp_path / "out.json"
    rc = M.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out), "--operations",
                 str(write(tmp_path / "ops.json", OPS))])
    return rc, json.loads(out.read_text())


def test_a_run_reads_the_description_then_the_count_and_the_rows_and_a_later_one_only_when_it_changes(
        tmp_path, monkeypatch):
    h = Host(monkeypatch)
    rc, d = live(tmp_path)
    assert rc == 0 and h.seen == ["description", "count", "rows"] and d["meta"]["requests"] == 3
    rc, d = live(tmp_path, "2026-12-23T16:00:00Z")          # within CHECK_H: no request
    assert h.seen == ["description", "count", "rows"] and d["meta"]["requests"] == 0 and len(d["records"]) == 4
    rc, d = live(tmp_path, "2026-12-24T12:00:00Z")          # due, unchanged: the description only
    assert h.seen[3:] == ["description"] and d["meta"]["data_set"]["note"].startswith("unchanged")
    h.meta = {**META, "rowsUpdatedAt": META["rowsUpdatedAt"] + 86400}
    rc, d = live(tmp_path, "2026-12-25T12:00:00Z")
    assert h.seen[4:] == ["description", "count", "rows"] and d["ok"] is True


def test_a_count_that_differs_from_the_rows_is_refused(tmp_path, monkeypatch):
    Host(monkeypatch)
    live(tmp_path)
    Host(monkeypatch, count=len(ROWS) + 1, meta={**META, "rowsUpdatedAt": META["rowsUpdatedAt"] + 1})
    rc, d = live(tmp_path, "2026-12-24T12:00:00Z")
    assert d["ok"] is False and "219 rows read where the data set states 220" in d["error"]
    assert len(d["records"]) == 4


def test_a_failed_request_names_no_text_of_the_library_and_is_tried_after_the_interval(tmp_path, monkeypatch):
    h = Host(monkeypatch, fail="rows")
    rc, d = live(tmp_path)
    assert rc == 1 and d["ok"] is False and "secret" not in d["error"] and "Max retries" not in d["error"]
    rc, d = live(tmp_path, "2026-12-23T18:00:00Z")
    assert h.seen == ["description", "count", "rows"] and "failed" in d["error"]
    h.fail = None
    rc, d = live(tmp_path, "2026-12-24T12:00:00Z")
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 4


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    monkeypatch.setattr(M, "MAX_REQUESTS", 2)
    rc, d = live(tmp_path)
    assert h.seen == ["description", "count"] and d["ok"] is False and "budget" in d["error"]


def test_an_answer_over_the_size_limit_or_a_redirect_is_refused(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    rc, d = live(tmp_path)
    assert d["ok"] is False and "passed 1000 bytes" in d["error"]

    def redirect(url, **kw):
        return Resp(b"", status=302, redirect=True)
    monkeypatch.setattr(M, "http_get", redirect)
    (tmp_path / "b").mkdir()
    rc, d = live(tmp_path / "b")
    assert d["ok"] is False and "redirect" in d["error"]


# ---------------------------------------------------------------- the registry, the step list, the law, the register

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    assert f'id: "{M.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["MD"]' in y
    assert "no violation dated 2023" in y and "date of the inspection" in y
    assert "md_mde_afo_violations (MDE's animal feeding operation violations" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert M.SOURCE_ID in law["MD"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "md.json").read_text())["channels"]
    row = [c for c in reg if M.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in row] == ["md-mde-afo-violations"] and row[0]["feed_source_id"] == M.SOURCE_ID
