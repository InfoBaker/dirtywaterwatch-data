"""Iowa DNR field-office spill records of manure and poultry litter (ingest/ia_dnr_focomp_spills.py): farm waste
releases. The pages in fixtures/ia_focomp_spills/ are real reads of programs.iowadnr.gov (2026-12-21), kept whole but
for the form's anti-forgery token, replaced in each by the fixed value DUMMY-FORM-TOKEN-FOR-TESTS: the spill search
page, the search answers for Manure (received in 2026) and Poultry litter (all years, and the empty answer for 2026),
and eight spill pages (the medium Surface Water, a narrative that denies any water, a named creek, two materials, an
open spill, a fish kill, an anonymous report, a site out of state whose manure entered an intake), with dummy
telephone numbers and e-mail addresses. Run from pipeline/: python -m pytest tests/test_ia_focomp_spills.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ia_dnr_focomp as F  # noqa: E402
from ingest import ia_dnr_focomp_spills as S  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ia_focomp_spills"
AT = "2026-12-21T15:00:00Z"
GET_PAGE = S.get_page          # the real getter, for the request count (the network is refused in every test)
SPILLS = ("212039", "210370", "219092", "193853", "219194", "209322", "218352", "219712")


def page(sid: str) -> str:
    return (FIX / f"spill-{sid}.html").read_text(encoding="utf-8")


def rec(sid: str, **row) -> dict:
    return S.make_record(S.parse_spill(page(sid)), {"sid": sid, "county": "Example", **row}, AT)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError(f"no network in tests: {a}")
    monkeypatch.setattr(S, "get_page", refuse)
    monkeypatch.setattr(F, "get", refuse)
    monkeypatch.setattr(S.time, "sleep", lambda s: None)


# ---------------------------------------------------------------- the pages

def test_every_fixture_is_a_whole_spill_page_and_parses():
    for sid in SPILLS:
        text = page(sid)
        assert text.rstrip().endswith("</html>") and len(text) > 150_000      # trimmed of nothing
        f = S.parse_spill(text)
        assert f["staff_action_id"] == sid and f["materials"] and f["received_date"] and f["discovered_date"]


def test_surface_water_medium_is_water_reached():
    r = rec("212039")
    assert r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["water_reached_words"] == "Medium: Surface Water"
    assert r["raw"]["reached_water"] is True and r["waterbody_text"] is None      # filled by common.event
    assert r["raw"]["narrative"] == "Manure tank rollover at Vail and 320th, some manure entered intake."
    assert r["volume_gal"] == 4000 and r["volume_text"] == "4,000 gallons" and r["farm"]["quantity_as_written"] == "4000.00 gal"


def test_a_narrative_that_denies_any_water_lists_the_record_with_no_water():
    r = rec("210370")
    assert r["farm"]["water_reached"] == "no"
    assert r["farm"]["water_reached_words"] == "No waterbodies or tile intakes impacted"
    assert r["raw"]["reached_water"] is False
    assert r["raw"]["_no_water_reason"] == 'the report says: "No waterbodies or tile intakes impacted"'
    from build import status as ST
    assert ST.no_water_flag(r) == r["raw"]["_no_water_reason"]           # the pipeline's no-water rule reads it


def test_a_named_creek_is_the_water_and_the_clause_is_quoted():
    r = rec("219092")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Unnamed Tributary to Roberts Creek"
    assert r["farm"]["water_reached_words"] == ("Manure ran from the facility grounds into a road ditch and an unknown "
                                                "amount entered into the Unnamed Tributary to Roberts Creek")
    assert r["started_at"] == "2026-11-10T08:00:00-06:00" and r["reported_at"] == "2026-11-10T11:15:00-06:00"
    assert r["time_precision"] == "minute" and r["raw"]["time_zone"] == "America/Chicago"
    assert r["raw"]["started_basis"] == "discovered"
    assert r["farm"]["animal"] == "swine"          # "hog confinement" in the statement
    assert r["source_url"] == "https://programs.iowadnr.gov/focomp/Detail/Spill?staffActionId=219092&stFacID=" + \
        r["raw"]["st_fac_id"]


def test_two_materials_make_one_record_described_by_the_manure_line():
    r = rec("193853")
    assert r["material"] == "Manure; Hydraulic Fluid"
    assert [m["name"] for m in r["raw"]["materials"]] == ["Manure", "Hydraulic Fluid"]
    assert [m["unit"] for m in r["raw"]["materials"]] == ["gal", "gal"]
    assert r["farm"]["material_as_written"] == "Manure" and r["farm"]["quantity_as_written"] == "5000.00 gal"
    assert r["volume_gal"] == 5000                                        # the manure line only, not 5,010
    assert r["farm"]["water_reached"] == "no" and r["farm"]["water_reached_words"].startswith("No direct surface waters impacted")


def test_an_open_spill_is_no_end_and_a_hedged_creek_is_named_but_not_stated():
    r = rec("219194")
    assert r["raw"]["closed"] == "Open" and r["status"] == "unknown" and r["ended_at"] is None
    assert r["farm"]["water_reached"] == "not stated" and "reached_water" not in r["raw"]
    assert r["waterbody_text"] == "Richland Creek"
    assert r["raw"]["_water_words"] == "Hog manure in adjacent road ditch and may have reached Richland Creek"
    assert "reached_water" not in r["raw"]          # not stated: common.event leaves the flag absent


def test_the_fish_kill_box_and_a_staff_note_saying_water_was_reached():
    r = rec("209322")
    assert r["farm"]["fish_kill"] is True and r["raw"]["fish_kill"] is True
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] is None
    assert r["farm"]["water_reached_words"] == "Manure reached a water of the state and resulted in a fish kill"
    assert rec("210370")["farm"]["fish_kill"] is False


def test_an_anonymous_report_stays_an_agency_record_and_names_are_published():
    r = rec("218352")
    assert r["raw"]["anonymous"] is True and r["farm"]["record_kind"] == "agency_record"
    assert r["started_at"] == "2026-09-18T08:00:00-05:00" and r["reported_at"] == "2026-10-13T11:00:00-05:00"
    assert r["farm"]["water_reached"] == "not stated"           # "entered the grassed waterway"; "thought it was contained"
    assert r["raw"]["responsible_party"] == "Amvc Re Llc - Chicago Unit"
    assert r["farm"]["facility_as_written"] == r["raw"]["site"]["name"]
    assert "Jay Petersen" in r["raw"]["narrative"]                   # published as the source wrote it
    assert all(n["sender"] for n in r["raw"]["notes_dated"])
    assert rec("212039")["raw"]["reporter"]["name"] == "Andrew Hetland"   # the reporter as the page gives them
    assert rec("219092")["raw"]["responsible"]["contact"] == "Dave Hoefer"


def test_continuous_release_box_makes_the_record_ongoing():
    f = S.parse_spill(page("219092"))
    assert f["continuing"] is False
    r = S.make_record(dict(f, continuing=True), {"sid": "219092"}, AT)
    assert r["status"] == "ongoing" and r["raw"]["continuing_release"] is True


def test_a_page_with_no_manure_or_litter_line_makes_no_record_and_poultry_litter_does():
    f = S.parse_spill(page("193853"))
    fuel = [m for m in f["materials"] if m["material_id"] != S.MANURE]
    assert S.make_record(dict(f, materials=fuel), {"sid": "193853"}, AT) is None
    litter = [dict(fuel[0], name="Poultry litter", material_id=S.POULTRY_LITTER, quantity="27.00", unit="ton")]
    r = S.make_record(dict(f, materials=litter), {"sid": "193853"}, AT)
    assert r["farm"]["material_as_written"] == "Poultry litter" and r["farm"]["animal"] == "poultry"
    assert r["farm"]["animal_basis"] == 'the material: "Poultry litter"'
    assert r["volume_gal"] is None and r["volume_text"] == "27 tons"


def test_a_page_missing_a_form_control_is_a_failed_read():
    text = page("219092").replace('name="DiscoveredDate"', 'name="DiscoveredOn"')
    with pytest.raises(ValueError, match="DiscoveredDate"):
        S.parse_spill(text)
    with pytest.raises(ValueError):
        S.parse_spill("<html><body>Service unavailable</body></html>")


# ---------------------------------------------------------------- the fixed water rules

@pytest.mark.parametrize("text,answer,water", [
    # yes, from real pages (staffActionId)
    ("Troy Weber with Iowa Select called to report a 1,500 gal manure release to Four Mile Creek near Thayer",
     "yes", "Four Mile Creek"),                                                                             # 216613
    ("a hitch bolt came undone, causing the manure spreader to roll down the hill, over 240th St., to a neighboring "
     "field and eventually into Buffalo Creek", "yes", "Buffalo Creek"),                                    # 218499
    ("The manure ran down hill into a tributary of Indian Creek", "yes", "tributary of Indian Creek"),      # 218723
    ("Manure flowed down the hill, through the field, into a ditch, and an unnamed tributary to the Rock River",
     "yes", "unnamed tributary to the Rock River"),                                                         # 195859
    ("Manure flowed north through a culvert and into a small creek that leads to a farm pond", "yes", None),  # 199579
    ("The manure is contained in the farm pond as water levels are below the over flow structures", "yes", None),
    ("Umbilical line wore on an iron fence post and released manure to the road ditch that went to a un-named "
     "tributary of Roff Creek. Manure was contained behind a Missouri Crossing.", "yes",
     "un-named tributary of Roff Creek"),                                                                   # 206517
    # no, from real pages
    ("Manure was spilled to the road and shoulder but did not reach any surface water or drains", "no", None),  # 211772
    ("The manure was washed onto the shoulder. No manure entered a water of the state.", "no", None),       # 210799
    ("The spill is contained with the soil. No waterways were impacted.", "no", None),                      # 219063
    # contained, cleaned up, or where water is: nothing about a water reached
    ("Manure was dry and contained in a shallow ditch.  No water or tile intakes nearby.", "not stated", None),  # 209490
    ("The spill is contained with the soil.", "not stated", None),                                          # 219063
    ("Spilled about 150 gallons of manure in the road ditch. Corn stalks were applied and the manure was cleaned up.",
     "not stated", None),                                                                                   # 219274
    ("No drains, or water ways were located near by", "not stated", None),                                  # 219089
    ("The spilled manure was contained before in reached any surface water or intakes", "no", None),        # 217634
    ("It was determined that none of the floodwater from the facility made its way to a water of the state", "no", None),
    ("I didn't note any evidence that the spill had entered the the creek", "not stated", None),                    # 206583
    ("There were no tile intakes or surface waters impacted", "no", None),                                  # 194065
    ("no visible manure was seen in the creek (likely an unnamed tributary of old mans creek)", "not stated", None),
    ("An unknown amount entered Coon Creek directly. Although she did not observe manure entering Coon Creek, the "
     "fire department had photographs", "yes", "Coon Creek"),                                               # 168125
    ("Manure flowed into a small creek. Two dams were built across the creek to contain manure before it reached the "
     "pond", "yes", None),                                                                                  # 199579
    ("No water was impacted, and they got lucky because the two culverts are essentially plugged", "no", None),  # 213088
    ("Brent reported that no waters involved, no tile intakes", "no", None),                                # 219378
    ("There is some water in the ditch with manure in it", "not stated", None),                             # 218780
    # not stated, from real pages
    ("The manure headed east down hill and ended up in the waterway and tile intake", "not stated", None),  # 218609
    ("Manure traveled into the field south of 220th AVE and stopped approximately 500' from the Turkey River",
     "not stated", None),                                                                                   # 209953
    ("Located north of 230th and G Avenue intersection about 100 yards south of Tipton Creek", "not stated", None),
    ("It traveled north about 1000ft to a dry creek bed and box culvert", "not stated", None),              # 196219
    ("It then flowed under the road and into a ditch which leads to a small private farm pond", "not stated", None),
    ("down below where manure entered the grassed waterway. The berm was built out of a much type material and he "
     "thought it was contained", "not stated", None),                                                       # 218352
    ("The tributary flows into a private farm pond", "not stated", None),
    ("Staff will return to the area to check for impacted waters or fish kills", "not stated", None),
    ("Impact to Richland Creek not observed in this area", "not stated", None),                             # 219194
    ("A metal band broke ... the manure was going to run down and scoop up the puddles", "not stated", None),
    ("Rolled semi hauling liquid swine manure into road ditch.  Manure entered intake.", "not stated", None),  # 219712
])
def test_water_reached_by_fixed_phrases(text, answer, water):
    w = S.water_reached([], [text])
    assert (w["answer"], w["waterbody_text"]) == (answer, water), w


@pytest.mark.parametrize("text,answer,water", [
    # rule 4 (a): a denial holds for the water it names; an entry to another water is yes for that water
    ("Manure did not reach Mud Creek but entered Bear Creek", "yes", "Bear Creek"),
    ("The waste did not reach Mud Creek; manure entered Bear Creek", "yes", "Bear Creek"),
    ("Manure entered Bear Creek. No other waters impacted.", "yes", "Bear Creek"),
    ("Manure did not reach Bear Creek", "no", None),
    ("Manure entered Bear Creek. Manure did not reach Bear Creek.", "not stated", None),
    # rule 4 (b): a denial of something else says nothing about water
    ("No fish kill, but manure reached Bear Creek", "yes", "Bear Creek"),
    ("No fish kill was observed", "not stated", None),
    ("There was no impact to wells", "not stated", None),
    ("No impact to wells. Manure entered a tributary of Bear Creek.", "yes", "tributary of Bear Creek"),
    # rule 4 (c): a hedge either way is not stated
    ("Manure may not have reached Bear Creek", "not stated", None),
    ("Manure may have reached Bear Creek", "not stated", "Bear Creek"),
    ("It is unknown whether manure entered the creek", "not stated", None),
    ("Staff could not determine if manure reached the river", "not stated", None),
    ("Manure possibly entered a tributary", "not stated", None),
    ("No waters of the state or tiles appeared to be impacted", "not stated", None),            # 211408
    # rule 4 (d): an entry of another material is not a farm-waste entry
    ("Diesel entered Bear Creek. Manure was contained on land.", "not stated", None),
    ("Hydraulic oil leaked into the creek", "not stated", None),
    ("Diesel and manure entered Bear Creek", "yes", "Bear Creek"),
    ("The spill entered Bear Creek", "yes", "Bear Creek"),
    # rule 4 (e): an entry and a plain no disagree
    ("Manure entered the creek. No waters of the state were impacted.", "not stated", None),
])
def test_scoped_negation_hedges_materials_and_disagreement(text, answer, water):
    w = S.water_reached([], [text])
    assert (w["answer"], w["waterbody_text"]) == (answer, water), w


@pytest.mark.parametrize("text,answer,water", [
    # rule 2: "no impact(s) to|on <water>" and "no <water> impact(s)" are plain denials, in any case
    ("NO IMPACTS TO WATERWAYS AS EVERYTHING WAS CONTAINED ON THE ROAD", "no", None),
    ("No impacts to waterways as everything was contained on the road.", "no", None),
    ("NO IMPACT TO SURFACE WATER", "no", None),
    ("There were no impacts to waters of the state.", "no", None),
    ("No waterway impacts.", "no", None),
    ("The spill was cleaned up; no surface water impacts.", "no", None),
    ("No impact on Bear Creek.", "no", None),
    ("No impact to the creek", "no", None),
    # a qualifier of knowledge or expectation, before or after: not stated
    ("No known impacts to waterways", "not stated", None),
    ("No impacts to waterways expected", "not stated", None),
    ("No impacts to waterways are anticipated.", "not stated", None),
    ("No impacts to waterways observed", "not stated", None),
    ("No impacts to waterways apparent", "not stated", None),
    ("No impacts to waterways at this time", "not stated", None),
    ("No known surface water impacts", "not stated", None),
    ("No surface water impacts expected", "not stated", None),
    ("No apparent impacts to waterways", "not stated", None),
    # about something that is not a water: not stated
    ("No impact to wells", "not stated", None),
    ("No impacts to the road", "not stated", None),
    ("No impact to groundwater", "not stated", None),
    # the precedence holds: an entry beats a denial of another water; a general denial beside an entry is no "no"
    ("No impact to Mud Creek. Manure entered Bear Creek.", "yes", "Bear Creek"),
    ("Manure entered Bear Creek. No impacts to waterways.", "yes", "Bear Creek"),
    ("Manure may have reached Bear Creek. No surface water impacts.", "not stated", "Bear Creek"),
])
def test_no_impacts_to_a_water_is_a_plain_denial(text, answer, water):
    w = S.water_reached([], [text])
    assert (w["answer"], w["waterbody_text"]) == (answer, water), w


def test_no_impacts_to_waterways_beside_the_surface_water_medium_is_not_stated():
    sw = {"medium": "Surface Water", "farm": True}
    assert S.water_reached([sw], ["No impacts to waterways."])["answer"] == "not stated"
    assert S.water_reached([sw], ["No impact to wells."])["answer"] == "yes"


def test_the_medium_rule_on_every_farm_line_and_against_a_plain_no():
    sw = {"medium": "Surface Water", "farm": True}
    assert S.water_reached([sw], ["Manure tank rollover"])["answer"] == "yes"
    assert S.water_reached([sw], ["No waterways were impacted."])["answer"] == "not stated"    # rule 4 (e)
    assert S.water_reached([dict(sw, farm=False)], ["x"])["answer"] == "not stated"          # a fuel line
    f = S.parse_spill(page("193853"))
    second = dict(f["materials"][0], medium="Surface Water", quantity="2000.00")
    lines = [dict(f["materials"][0], medium="Land"), second, f["materials"][1]]
    r = S.make_record(dict(f, materials=lines, statement="Tanker rolled.", notes=[]), {"sid": "193853"}, AT)
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["water_reached_words"] == "Medium: Surface Water"
    assert r["farm"]["material_as_written"] == "Manure"
    assert r["farm"]["quantity_as_written"] == "5000.00 gal; 2000.00 gal" and r["volume_gal"] == 7000
    litter = dict(second, name="Poultry litter", material_id=S.POULTRY_LITTER, quantity="3.00", unit="ton")
    r = S.make_record(dict(f, materials=[lines[0], litter], statement="x", notes=[]), {"sid": "193853"}, AT)
    assert r["farm"]["material_as_written"] == "Manure; Poultry litter" and r["volume_gal"] is None
    assert r["volume_text"] == "5,000 gallons; 3 tons" and r["farm"]["animal"] == "poultry"


def test_the_animal_by_fixed_words_in_the_material_party_and_site():
    assert S.animal_of("Manure", "Wemark Dairy", None) == ("cattle", 'the responsible party: "Wemark Dairy"')
    assert S.animal_of("Manure", "Iowa Select - Union Sow", None)[0] == "swine"
    assert S.animal_of("Manure", None, "Bladen Pork")[0] == "swine"
    assert S.animal_of("Poultry litter", "Example Dairy", None) == ("poultry", 'the material: "Poultry litter"')
    assert S.animal_of("Manure", "Hog and Dairy Farms", None)[0] == "mixed"
    assert S.animal_of("Manure", "Double H Ag Services", "Hogan Pumping") == ("not stated", None)
    assert S.animal_of("Manure", "Swanson Customs", None) == ("not stated", None)


@pytest.mark.parametrize("statement, animal, basis", [
    # the live statements that printed "Animal: not stated" (staffActionId in the comment)
    ("Rolled semi hauling liquid swine manure into road ditch.", "swine",
     'the incident statement: "swine manure"'),                                                    # 219712
    ("While hauling liquid hog manure, the driver of the tanker lost control.", "swine",
     'the incident statement: "hog manure"'),                                                      # 219133
    ("Approximately 4,000 gallons of confinement cattle manure released into the road ditch.", "cattle",
     'the incident statement: "cattle manure"'),                                                   # 219397
    ("approximately 1,500 gallons of liquid confinement dairy manure was discharged", "cattle",
     'the incident statement: "dairy manure"'),                                                    # 219346
    ("approximately 4,000 gallons of swine manure (nursery) was pumped out", "swine",
     'the incident statement: "swine manure"'),                                                    # 218723
    ("During land application activities at Landsgard Brothers (68531) hog confinement a manure release occurred.",
     "swine", 'the incident statement: "hog confinement"'),                                        # 219092
    ("A tanker of dairy finishing lagoon manure tipped", "cattle",
     'the incident statement: "dairy finishing lagoon manure"'),                                   # three qualifiers
    ("Liquid swine manure and dairy manure were spilled.", "mixed",
     'the incident statement: "swine manure", "dairy manure"'),                                    # two animals
    ("Swine feedlot manure entered the ditch.", "swine", 'the incident statement: "Swine feedlot manure"'),
    # counter-examples: no animal from the statement
    ("Manure stopped approximately 500' from the Turkey River.", "not stated", None),
    ("Manure spilled on Hog Hollow Road near the bridge.", "not stated", None),
    ("The tanker overturned on Dairy Lane.", "not stated", None),
    ("Pumper Dan Farmer reported the spill; John Bull was driving.", "not stated", None),
    ("Cattle were seen in the creek below the spill.", "not stated", None),
    ("Dead fish were found in the creek.", "not stated", None),
    ("The hog barn's neighbour called to report manure on the road.", "not stated", None),
    ("Manure spilled at the corner of Pork Farm Road and 120th St.", "not stated", None),
    ("A tanker of swine, liquid manure and diesel", "not stated", None),                       # another clause part
    ("The swine liquid solid dry confinement manure", "not stated", None),                     # four words between
])
def test_the_animal_from_a_phrase_of_the_incident_statement(statement, animal, basis):
    assert S.animal_of("Manure", None, None, [statement]) == (animal, basis)


@pytest.mark.parametrize("statement, animal, basis", [
    # a neighbour's or an uninvolved operation names no animal
    ("Manure spilled near the neighbour's dairy farm.", "not stated", None),
    ("Manure spilled near the neighbor's dairy farm.", "not stated", None),
    ("The neighboring hog confinement was not involved.", "not stated", None),
    ("The hog confinement was not involved.", "not stated", None),
    ("Manure spilled across the road from a turkey barn.", "not stated", None),
    ("The tanker tipped next to the Smith hog site.", "not stated", None),
    ("Manure spilled 500 feet from a hog barn.", "not stated", None),
    ("Manure ran onto the road north of the dairy barn.", "not stated", None),
    ("The tanker tipped past the Jones dairy farm.", "not stated", None),
    ("Manure pooled on the adjacent hog site.", "not stated", None),
    # the operation the release came from still counts
    ("Manure spilled from the tanker at the hog barn.", "swine", 'the incident statement: "hog barn"'),
    ("A pump failed at the dairy farm.", "cattle", 'the incident statement: "dairy farm"'),
    # "from the" names the source; only a distance or a direction before it makes the operation a landmark
    ("Manure from the hog barn overflowed.", "swine", 'the incident statement: "hog barn"'),
    ("Runoff from the dairy lot reached the ditch.", "cattle", 'the incident statement: "dairy lot"'),
    ("Manure from the turkey building spilled.", "poultry", 'the incident statement: "turkey building"'),
    ("Manure spilled 200 feet from the hog barn.", "not stated", None),
    ("Manure spilled a quarter mile from the dairy barn.", "not stated", None),
    ("Manure spilled half a mile from the dairy farm.", "not stated", None),
    ("Manure spilled north of the hog site.", "not stated", None),
    ("Manure pooled downhill from the hog site.", "not stated", None),
    # a placement word covers the operations joined to the one it places, whatever the capitals
    ("Manure spilled near the dairy barn and hog barn.", "not stated", None),
    ("MANURE SPILLED NEAR THE DAIRY BARN AND HOG BARN.", "not stated", None),
    ("Manure spilled near the Dairy Barn and Hog Barn.", "not stated", None),
    ("Manure spilled near the dairy barn, hog barn and turkey barn.", "not stated", None),
    ("Manure spilled near the dairy barn, and the hog barn overflowed.", "swine", 'the incident statement: "hog barn"'),
    ("MANURE SPILLED NEAR THE DAIRY BARN, AND THE HOG BARN OVERFLOWED.", "swine",
     'the incident statement: "HOG BARN"'),
    ("THE TANKER TIPPED NEXT TO THE SMITH HOG SITE.", "not stated", None),
    ("The hog barn's pit overflowed and the neighbouring dairy farm was not involved.", "not stated", None),
    ("Manure came out of the hog barn, and the neighboring dairy farm was not involved.", "swine",
     'the incident statement: "hog barn"'),
    # a waste phrase counts wherever it stands, unless the clause denies it
    ("Hog manure spilled near the neighbour's dairy farm.", "swine", 'the incident statement: "Hog manure"'),
    ("This was not hog manure.", "not stated", None),
    ("It was not hog manure but dairy manure.", "cattle", 'the incident statement: "dairy manure"'),
    # coordinated animals, layers, runoff
    ("Hog and cattle manure spilled.", "mixed", 'the incident statement: "Hog and cattle manure"'),
    ("swine and dairy manure", "mixed", 'the incident statement: "swine and dairy manure"'),
    ("hog/cattle manure", "mixed", 'the incident statement: "hog/cattle manure"'),
    ("hog and swine manure", "swine", 'the incident statement: "hog and swine manure"'),
    ("layer manure", "poultry", 'the incident statement: "layer manure"'),
    ("dry layer litter was spread", "poultry", 'the incident statement: "layer litter"'),
    ("pullet manure", "poultry", 'the incident statement: "pullet manure"'),
    ("A layer of manure covered the road.", "not stated", None),
    ("feedlot runoff reached the ditch", "cattle", 'the incident statement: "feedlot runoff"'),
    ("dairy runoff", "cattle", 'the incident statement: "dairy runoff"'),
    ("hog lot runoff", "swine", 'the incident statement: "hog lot runoff"'),
    ("Runoff from the road carried manure.", "not stated", None),
])
def test_the_animal_rule_neighbours_coordination_layers_and_runoff(statement, animal, basis):
    assert S.animal_of("Manure", None, None, [statement]) == (animal, basis)


def test_the_statement_comes_after_the_material_and_before_the_names():
    # the statement names one animal and the party's name another: the statement decides
    assert S.animal_of("Manure", "Wemark Dairy", "Example Site", ["liquid hog manure spilled"]) == \
        ("swine", 'the incident statement: "hog manure"')
    # the material decides over the statement
    assert S.animal_of("Poultry litter", None, None, ["liquid hog manure"]) == \
        ("poultry", 'the material: "Poultry litter"')
    # a statement with no phrase: a staff note, then the names, as before
    assert S.animal_of("Manure", None, None, ["Manure spilled.", "The cattle feedlot was inspected."]) == \
        ("cattle", 'a staff note: "cattle feedlot"')
    assert S.animal_of("Manure", "Wemark Dairy", None, ["Cattle were seen in the creek."]) == \
        ("cattle", 'the responsible party: "Wemark Dairy"')
    # the statement decides over a later note naming another animal
    assert S.animal_of("Manure", None, None, ["hog manure", "dairy manure"])[0] == "swine"
    # the call with three arguments (another reader imports it) reads the material and the names only
    assert S.animal_of("Manure", None, None) == ("not stated", None)


def test_a_saved_page_takes_its_animal_from_the_statement():
    r = rec("219092")      # "... Landsgard Brothers (68531) hog confinement a manure release occurred ..."
    assert (r["farm"]["animal"], r["farm"]["animal_basis"]) == ("swine", 'the incident statement: "hog confinement"')


def test_the_sites_state_and_its_out_of_state_mark_as_the_page_gives_them():
    # "Double H Ag Services - 434468821, 11628 320th Ave, Coalville, MN, Out of State"
    site = rec("219712")["raw"]["site"]
    assert site == {"name": "Double H Ag Services", "address": "11628 320th Ave", "city": "Coalville",
                    "county": "Madison", "state": "MN", "out_of_state": True}
    iowa = rec("212039")["raw"]["site"]
    assert iowa["state"] == "IA" and "out_of_state" not in iowa and iowa["city"] == "Story City"
    road = S.parse_spill(page("193853"))["site"]          # "Road Ditch", Out of State, no state chosen
    assert road["state"] is None and road["out_of_state"] is True
    assert rec("219712")["raw"]["responsible"]["state"] == "MN"      # the party's state, kept as before


def test_a_re_read_keeps_a_saved_statement_and_site():
    saved = S.parse_spill(page("219712"))
    with pytest.raises(ValueError, match="incident statement"):
        S.check_against(dict(saved, statement=None), saved)
    with pytest.raises(ValueError, match="no site"):
        S.check_against(dict(saved, site=None), saved)
    S.check_against(saved, dict(saved, site=None, statement=None))        # gaining one is a read


def _site_page(sid: str, edit) -> str:
    text = page(sid)
    i = text.rfind("<input", 0, text.find('name="SpillID"'))
    return edit(text[:i]) + text[i:]


def test_a_re_read_with_no_state_select_keeps_the_saved_state():
    saved = S.parse_spill(page("219712"))
    for edit in (lambda s: re.sub(r'<select\b[^>]*\bname="StateID".*?</select>', "", s, flags=re.S),       # missing
                 lambda s: re.sub(r'(<select\b[^>]*\bname="StateID"[^>]*>).*?(</select>)', r"\1\2", s,
                                  flags=re.S),                                                              # no options
                 lambda s: re.sub(r'(<select\b[^>]*\bname="StateID"[^>]*>.*?)\bselected="selected"\s*', r"\1", s,
                                  flags=re.S)):                                                             # none chosen
        f = S.parse_spill(_site_page("219712", edit))
        assert f["site"]["state"] is None
        S.check_against(f, saved)
        S.keep_saved_site(f, saved)
        assert f["site"]["state"] == "MN" and "StateID" in f["kept_fields"]["site.state"]


def test_a_re_read_whose_header_mark_cannot_be_read_keeps_out_of_state():
    saved = S.parse_spill(page("219712"))
    f = S.parse_spill(_site_page("219712", lambda s: S.SITE_MARK.sub("", s)))
    assert f["site_mark"] is None and "out_of_state" not in f["site"]
    S.keep_saved_site(f, saved)
    assert f["site"]["out_of_state"] is True and "header mark" in f["kept_fields"]["site.out_of_state"]
    # a mark that reads and says otherwise is taken: the site is no longer marked out of state
    f = S.parse_spill(_site_page("219712", lambda s: s.replace(">Out of State<", ">FO 2<")))
    assert f["site_mark"] == "FO 2"
    S.keep_saved_site(f, saved)
    assert "out_of_state" not in f["site"] and "kept_fields" not in f


def test_a_re_read_keeps_each_emptied_site_control_and_takes_a_changed_one():
    saved = S.parse_spill(page("212039"))
    assert saved["site"]["city"] == "Story City"

    def emptied(s):
        s = re.sub(r'(<input\b[^>]*\bname="Name"[^>]*\bvalue=")[^"]*"', r'\1"', s)
        s = re.sub(r'(<input\b[^>]*\bname="Address"[^>]*\bvalue=")[^"]*"', r'\1"', s)
        for sel in ("CityID", "CountyID", "StateID"):
            s = re.sub(rf'(<select\b[^>]*\bname="{sel}"[^>]*>.*?)\bselected="selected"\s*', r"\1", s, flags=re.S)
        return s
    f = S.parse_spill(_site_page("212039", emptied))
    assert all(f["site"][k] is None for k in ("name", "address", "city", "county", "state"))
    S.keep_saved_site(f, saved)
    assert {k: f["site"][k] for k in S.SITE_CONTROLS} == {k: saved["site"][k] for k in S.SITE_CONTROLS}
    assert sorted(f["kept_fields"]) == ["site.address", "site.city", "site.county", "site.name", "site.state"]
    # a page that reads fully and really changed a value is taken: the City select's chosen option moved in the HTML

    def moved(s):
        s = re.sub(r'(<select\b[^>]*\bname="CityID"[^>]*>.*?)\bselected="selected"\s*', r"\1", s, flags=re.S)
        return s.replace('<option value="5273">Ellsworth</option>', '<option selected="selected" value="5273">Ellsworth'
                         '</option>', 1)
    f = S.parse_spill(_site_page("212039", moved))
    assert f["site"]["city"] == "Ellsworth"
    S.check_against(f, saved)
    S.keep_saved_site(f, saved)
    assert f["site"]["city"] == "Ellsworth" and f["site"]["county"] == "Hamilton" and "kept_fields" not in f


def test_a_run_whose_re_read_drops_the_state_keeps_the_saved_state(tmp_path):
    run(tmp_path, "219712")
    broken = _site_page("219712", lambda s: re.sub(r'<select\b[^>]*\bname="StateID".*?</select>', "", s, flags=re.S))
    (tmp_path / "spill-219712-broken.html").write_text(broken, encoding="utf-8")
    code, out, st = run(tmp_path, extra=["--spill-file", f"219712={tmp_path / 'spill-219712-broken.html'}"])
    assert code == 0 and st["spills"]["219712"]["read_at"] == AT
    rec_ = next(x for x in out["records"] if x["source_record_id"] == "219712")
    assert rec_["raw"]["site"]["state"] == "MN" and rec_["raw"]["site"]["out_of_state"] is True
    assert "site.state" in st["spills"]["219712"]["fields"]["kept_fields"]


def test_a_spill_saved_under_an_older_fields_version_is_read_once_more_in_the_backlog():
    assert S.FIELDS_VERSION == 2
    st = _state(5)
    old = {"row": {"received": "2026-06-01"}, "read_at": "2026-12-21T10:00:00Z", "closed": "Closed", "fields": {"x": 1}}
    st["spills"]["800001"] = dict(old, fields_version=1)
    st["spills"]["800002"] = dict(old, read_at="2026-12-20T10:00:00Z")               # no version: version 1
    st["spills"]["800003"] = dict(old, fields_version=S.FIELDS_VERSION)              # current: never
    todo = S.spills_to_read(st, AT, 40)
    hist = [str(100000 + i) for i in range(4, -1, -1)]
    # after retry, new and due: the older-version spills (the longest unread first), then the history
    assert todo[5:] == ["800002", "800001"] + hist and "800003" not in todo
    assert S.spills_to_read(st, AT, 6)[-1] == "800002"                     # the backlog's share goes to them first


def test_an_older_saved_read_gains_the_sites_state_on_its_re_read(tmp_path):
    run(tmp_path, "219712")
    st = json.loads((tmp_path / "state.json").read_text())
    r = st["spills"]["219712"]
    r["fields"]["site"] = {k: v for k, v in r["fields"]["site"].items() if k not in ("state", "out_of_state")}
    r["fields_version"] = 1
    (tmp_path / "state.json").write_text(json.dumps(st))
    code, out, st = run(tmp_path)
    rec_ = next(x for x in out["records"] if x["source_record_id"] == "219712")
    assert "state" not in rec_["raw"]["site"]                               # kept as saved until read again
    assert "219712" in S.spills_to_read(st, AT, 30)
    code, out, st = run(tmp_path, "219712")
    rec_ = next(x for x in out["records"] if x["source_record_id"] == "219712")
    assert rec_["raw"]["site"]["state"] == "MN" and st["spills"]["219712"]["fields_version"] == S.FIELDS_VERSION


# ---------------------------------------------------------------- a drain entered

@pytest.mark.parametrize("text, words", [
    ("Rolled semi hauling liquid swine manure into road ditch.  Manure entered intake.", "Manure entered intake"),
    ("The manure headed east down hill and ended up in the waterway and tile intake.",                     # 218609
     "The manure headed east down hill and ended up in the waterway and tile intake"),
    ("Some manure went down the storm drain.", "Some manure went down the storm drain"),
    ("Manure ran into a tile line.", "Manure ran into a tile line"),
    ("Manure flowed into the storm sewer on Main Street.", "Manure flowed into the storm sewer on Main Street"),
    ("Manure entered a drain tile.", "Manure entered a drain tile"),
    ("No fish kill was observed and manure entered the intake.",
     "No fish kill was observed and manure entered the intake"),
    # counter-examples: never set
    ("No tile intakes in the area and no waters of the state impacted.", None),                            # 219133
    ("Manure was spilled to the road and shoulder but did not reach any surface water or drains.", None),  # 211772
    ("A tile intake is located about 150 yards away from the tanker. The sheriff stated no manure made it to the "
     "intake though.", None),                                                                              # 219270
    ("It was reported an estimated 10 gallons may have entered the intake.", None),                        # 209322
    ("The intake was plugged before manure reached it.", None),
    ("Staff placed bales to keep it out of the intake.", None),
    ("Manure flowed to within 50 feet of an intake.", None),
    ("The applicator built a berm around the downgradient tile intake.", None),                            # 213088
    ("Manure spilled in the ditch and an intake was nearby.", None),
    ("Diesel entered the intake.", None),
    ("Manure entered the road ditch.", None),
    ("Manure ran down the road ditch, through a culvert and into a ravine.", None),
    ("Manure ran into the ditch and to a tile outlet.", None),
    ("Manure entered the grassed waterway and a dry creek bed.", None),
    ("Manure entered the intake. No tile intakes were impacted.", None),       # a denial anywhere on the page
])
def test_a_drain_entered_by_the_sources_words(text, words):
    assert S.drain_entered([text]) == words


@pytest.mark.parametrize("text, words", [
    # a negation covers the drain entries of its own clause, shared predicates included
    ("No manure entered the ditch and then entered the tile.", None),
    ("No manure entered the ditch and entered the tile.", None),
    ("Manure spilled and then entered the intake.", "Manure spilled and then entered the intake"),
    # a denial of something else leaves a confirmed entry elsewhere standing
    ("No fish were seen near the intake. Manure entered the tile intake.", "Manure entered the tile intake"),
    ("No fish kill was observed. Manure entered the intake.", "Manure entered the intake"),
    # a denial after the drain denies it
    ("Manure entered the intake: not confirmed.", None),
    ("Manure flowed toward the intake; the intake was not reached.", None),
    ("The intake was not reached.", None),
    ("Manure reached the intake? No.", None),
    ("Manure entered the intake, not observed in the tile line.", None),
    # a plain denial of waste reaching or entering a drain wins over an entry anywhere on the page
    ("No waterbodies or tile intakes impacted. Manure entered the intake.", None),
    ("Manure entered the intake. The sheriff stated no manure made it to the intake.", None),
    ("Manure entered the intake. Manure did not reach any surface water or drains.", None),
    ("Manure entered the tile. Tile intakes were not impacted.", None),
    # the mover must be the waste; the subject carries across "and then"
    ("Storm water entered the intake.", None),
    ("Rain water ran into the tile.", None),
    ("Runoff from the road entered the intake.", None),
    ("Diesel entered the ditch and then entered the intake.", None),
    ("Fuel ran into the tile line.", None),
    ("Milk entered the intake.", None),
    ("Silage leachate entered the intake.", None),
    ("Feedlot runoff entered the intake.", "Feedlot runoff entered the intake"),
    ("Manure mixed with rain water ran into the tile.", "Manure mixed with rain water ran into the tile"),
    ("The tanker rolled near the water and spilled into the intake.",
     "The tanker rolled near the water and spilled into the intake"),
    ("The spill entered the intake.", "The spill entered the intake"),
    # a tile's outlet is never an entry basis, for every tile word
    ("Manure entered the field tile outlet.", None),
    ("Manure entered the drain tile outlet.", None),
    ("Manure entered the tile line outlet.", None),
    ("Manure entered the outlet of the tile.", None),
    ("Manure flowed to the outlet of the tile.", None),
    ("Manure ran to the tile outlet.", None),
    ("Manure entered the tile line.", "Manure entered the tile line"),
    # the waste found in a drain is in it, under the same checks
    ("Manure was found in the tile.", "Manure was found in the tile"),
    ("manure observed in the intake", "manure observed in the intake"),
    ("Manure present in the tile line.", "Manure present in the tile line"),
    ("No manure was found in the tile.", None),
    ("Manure entered the tile. No manure was found in the tile.", None),
    ("Manure may have been found in the tile.", None),
    ("Dead fish were found in the tile.", None),
    ("Diesel was found in the intake.", None),
    ("Staff checked to keep manure found in the ditch out of the intake.", None),
])
def test_the_drain_rule_scope_mover_outlet_and_presence(text, words):
    assert S.drain_entered([text]) == words


@pytest.mark.parametrize("texts, words", [
    # a negation or a modal travels with the subject across coordinated predicates
    (["Manure has not spilled and entered the intake."], None),
    (["Manure did not leave the field and enter the tile."], None),
    (["Manure was not spilled and then entered the tile."], None),
    (["Manure may have overflowed and entered the intake."], None),
    (["Manure has spilled and entered the intake."], "Manure has spilled and entered the intake"),
    (["Manure spilled and entered the intake."], "Manure spilled and entered the intake"),
    # a qualification of the entry after it withdraws it; a finding about another place does not
    (["Manure entered the intake but this was not confirmed."], None),
    (["Manure entered the tile, although that could not be verified."], None),
    (["Manure entered the intake. This was not confirmed."], None),
    (["Manure entered the intake but did not reach the creek."], "Manure entered the intake but did not reach the creek"),
    (["Manure entered the intake but it was not observed in the creek."],
     "Manure entered the intake but it was not observed in the creek"),
    (["Manure entered the intake. It reached the creek."], "Manure entered the intake"),
    # a negated presence of the waste anywhere on the page denies; one about something else denies nothing
    (["Manure entered the intake.", "Manure was not found in the tile."], None),
    (["Manure entered the intake.", "no manure observed in the intake"], None),
    (["Manure entered the intake.", "Manure wasn't observed in the tile line."], None),
    (["Manure entered the intake.", "No fish were found in the tile."], "Manure entered the intake"),
    (["No fish were found in the tile. Manure entered the intake."], "Manure entered the intake"),
    (["Manure entered the intake.", "No dead fish entered the intake."], "Manure entered the intake"),
    (["Manure entered the intake. No tile intakes impacted."], None),
    (["Manure entered the intake. No manure made it to the intake."], None),
    (["Manure entered the intake. Did not reach any surface water or drains."], None),
    # an outlet, the whole phrase, is never a basis; the drain itself is
    (["Manure entered the tile drain outlet."], None),
    (["Manure entered the tile's outlet."], None),
    (["Manure entered the outlet of the drain tile."], None),
    (["Manure entered the tile line outlet."], None),
    (["Manure ran into the storm drain outlet."], None),
    (["Manure entered the tile drain."], "Manure entered the tile drain"),
    # the sentences that passed before still pass
    (["Manure entered intake"], "Manure entered intake"),
    (["The manure headed east down hill and ended up in the waterway and tile intake."],
     "The manure headed east down hill and ended up in the waterway and tile intake"),
    (["Manure tank rollover at Vail and 320th, some manure entered intake"],
     "Manure tank rollover at Vail and 320th, some manure entered intake"),
    (["Manure was found in the tile."], "Manure was found in the tile"),
    (["No fish were seen near the intake. Manure entered the tile intake."], "Manure entered the tile intake"),
    (["Storm water entered the intake."], None),
])
def test_the_drain_rule_shared_negation_qualification_presence_and_outlets(texts, words):
    assert S.drain_entered(texts) == words


def test_a_drain_denial_in_a_staff_note_wins_over_the_statements_entry():
    assert S.drain_entered(["Manure entered the intake.", "No tile intakes impacted."]) is None
    assert S.drain_entered(["Manure entered the intake.", "No fish were seen near the intake."]) == \
        "Manure entered the intake"


def test_the_drain_words_on_saved_pages_and_never_beside_a_no():
    r = rec("219712")
    assert r["farm"]["water_reached"] == "not stated" and r["farm"]["drain_entered_words"] == "Manure entered intake"
    y = rec("212039")                 # rule 0's example stays yes, its words kept beside it
    assert y["farm"]["water_reached"] == "yes"
    assert y["farm"]["drain_entered_words"] == "Manure tank rollover at Vail and 320th, some manure entered intake"
    f = S.parse_spill(page("210370"))   # a no: the record is final, the words are never written beside it
    f = dict(f, statement="Manure entered intake. No waterbodies impacted.")
    n = S.make_record(f, {"sid": "210370"}, AT)
    assert n["farm"]["water_reached"] == "no" and "drain_entered_words" not in n["farm"]
    for sid in ("210370", "219092", "193853", "219194", "209322", "218352"):
        assert "drain_entered_words" not in rec(sid)["farm"]


# ---------------------------------------------------------------- the listing and the token flow

def test_the_search_answer_lists_every_2026_manure_spill():
    rows = S.parse_listing((FIX / "search-manure-2026.html").read_text(encoding="utf-8"))
    assert len(rows) == 34 and len({r["sid"] for r in rows}) == 34
    assert all(r["received"] >= "2026-01-01" for r in rows)
    one = next(r for r in rows if r["sid"] == "219510")
    assert one == {"sid": "219510", "fac": "434466089", "spill_number": "112926-CB-1230", "location": "22655 G Ave",
                   "county": "Hardin", "responsible_party": "PPP LLC", "staff": "Carl Berg", "received": "2026-11-29",
                   "status": "Closed", "completed": "2026-12-01", "materials": ["Manure"],
                   "quantities": ["1500.00 Gallons"]}
    assert sum(r["status"] == "Open" for r in rows) == 9
    litter = S.parse_listing((FIX / "search-poultry.html").read_text(encoding="utf-8"))
    assert len(litter) == 6 and litter[0]["materials"]
    empty = (FIX / "search-poultry-2026-empty.html").read_text(encoding="utf-8")   # the 2026 answer: no row
    assert S.parse_listing(empty) == []
    with pytest.raises(ValueError):
        S.parse_listing("<html>error</html>")
    changed = (FIX / "search-poultry.html").read_text(encoding="utf-8").replace(">\n                            Quantity", ">Amount")
    with pytest.raises(ValueError):
        S.parse_listing(changed)


class Session:
    """A recorded session: the search page for the GET, the recorded answers for the POSTs."""
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def _resp(self, url, text):
        r = requests.Response()
        r.status_code, r.url, r._content, r.encoding = 200, url, text.encode("utf-8"), "utf-8"
        return r

    def get(self, url, **kw):
        self.calls.append(("GET", url, None, kw.get("headers")))
        return self._resp(url, (FIX / "search-page.html").read_text(encoding="utf-8"))

    def post(self, url, data=None, headers=None, **kw):
        self.calls.append(("POST", url, data, headers))
        return self._resp(url, self.answers[data["MaterialId"]])


def test_the_token_flow_against_a_recorded_answer():
    answers = {S.MANURE: (FIX / "search-manure-2026.html").read_text(encoding="utf-8"),
               S.POULTRY_LITTER: (FIX / "search-poultry.html").read_text(encoding="utf-8")}
    sess = Session(answers)
    rows, n = S.listing(sess, list(S.MATERIALS), "01/01/2026")
    token = S.form_token((FIX / "search-page.html").read_text(encoding="utf-8"))
    assert token == "DUMMY-FORM-TOKEN-FOR-TESTS" and n == 3       # the captured tokens were replaced
    assert [c[0] for c in sess.calls] == ["GET", "POST", "POST"]
    assert sess.calls[0][1] == "https://programs.iowadnr.gov/focomp/Search/Spills"
    for (_, url, data, headers), mid in zip(sess.calls[1:], (S.MANURE, S.POULTRY_LITTER)):
        assert url == "https://programs.iowadnr.gov/focomp/Search/SpillSearch"
        assert headers["XSRF-TOKEN"] == token and headers["X-Requested-With"] == "XMLHttpRequest"
        assert "RequestVerificationToken" not in headers
        assert data == {"MaterialId": mid, "Status": "", "TransferredToCS": "false", "IsTransportation": "false",
                        "IsFishKill": "false", "IsContinuesRelease": "false", "ReceivedDateStart": "01/01/2026"}
    assert len(rows) == 40 and {tuple(r["material_ids"]) for r in rows} == {(S.MANURE,), (S.POULTRY_LITTER,)}
    assert S.search_body(S.MANURE, None) == {k: v for k, v in sess.calls[1][2].items() if k != "ReceivedDateStart"}


# ---------------------------------------------------------------- a run, the budget and the queue

def run(tmp_path, *spills, listing=("search-manure-2026.html", "search-poultry.html"), extra=()):
    args = ["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "events.json"),
            "--raw-dir", str(tmp_path / "raw"), "--budget", "40"]
    for name in listing:
        mid = S.POULTRY_LITTER if "poultry" in name else S.MANURE
        args += ["--listing-file", f"{mid}={FIX / name}"]
    for sid in spills:
        args += ["--spill-file", f"{sid}={FIX / f'spill-{sid}.html'}"]
    code = S.main(args + list(extra))
    return code, json.loads((tmp_path / "events.json").read_text()), json.loads((tmp_path / "state.json").read_text())


def test_an_offline_run_makes_one_record_per_staff_action_id(tmp_path):
    code, out, state = run(tmp_path, "212039", "219092", "219194", "218352")
    assert code == 0 and out["ok"] is True
    ids = sorted(r["event_id"] for r in out["records"])
    assert ids == [f"ia-dnr-focomp-spills:{s}" for s in ("212039", "218352", "219092", "219194")]
    assert len(state["spills"]) == 40 and sum(1 for r in state["spills"].values() if r.get("read_at")) == 4
    r = next(r for r in out["records"] if r["source_record_id"] == "219092")
    assert r["raw"]["county"] == "Clayton County" and r["raw"]["completed_date"] == "2026-11-16"
    assert out["meta"]["spills_unread"] == 36 and out["meta"]["listing"] == "whole"
    assert state["listing"]["full_at"] == AT
    code, out, state = run(tmp_path, listing=("search-manure-2026.html",))      # one material's answer: not whole
    assert out["meta"]["listing"] == "saved answers" and state["listing"]["short_at"] == AT
    assert not (tmp_path / "raw").exists()                           # an offline run saves no raw copy


def test_a_failed_read_keeps_the_saved_record(tmp_path):
    run(tmp_path, "219092")
    broken = tmp_path / "broken.html"
    broken.write_text(page("219092").replace('name="ReceivedDate"', 'name="Received"'), encoding="utf-8")
    code, out, state = run(tmp_path, extra=["--spill-file", f"219092={broken}"])
    assert code == 0 and out["ok"] is False and out.get("partial_at")
    r = next(r for r in out["records"] if r["source_record_id"] == "219092")
    assert r["waterbody_text"] == "Unnamed Tributary to Roberts Creek" and r["raw"]["_read_at"] == AT
    assert state["spills"]["219092"]["retry"] is True and state["spills"]["219092"]["failures"] == 1
    emptied = dict(S.parse_spill(page("219092")), discovered_date="")
    with pytest.raises(ValueError, match="emptied"):
        S.check_against(emptied, S.parse_spill(page("219092")))


def _state(n_old=50):
    sp = {}
    for i in range(n_old):                                    # the unread history, received 2010-01-01 on
        sp[str(100000 + i)] = {"row": {"received": f"{2010 + i // 12:04d}-{1 + i % 12:02d}-01"}}
    sp["900001"] = {"row": {"received": "2026-12-15"}}        # new, unread
    sp["900002"] = {"row": {"received": "2026-12-01"}}        # new, unread
    sp["900003"] = {"row": {"received": "2026-11-01"}, "read_at": "2026-12-20T12:00:00Z", "closed": "Open",
                    "fields": {}}                              # open, read 27 hours ago: due
    sp["900004"] = {"row": {"received": "2026-11-02"}, "read_at": "2026-12-21T12:00:00Z", "closed": "Open",
                    "fields": {}}                              # open, read 3 hours ago: not due
    sp["900005"] = {"row": {"received": "2026-10-01"}, "read_at": "2026-12-01T00:00:00Z", "closed": "Closed",
                    "fields": {}}                              # closed: not read again
    sp["900006"] = {"row": {"received": "2026-10-02"}, "read_at": "2026-12-01T00:00:00Z", "closed": "Closed",
                    "fields": {}, "changed": True}             # its listing row changed: due
    sp["900007"] = {"row": {"received": "2026-09-01"}, "read_at": "2026-12-01T00:00:00Z", "closed": "Open",
                    "fields": {}, "retry": True, "failures": 2, "failed_at": "2026-12-21T10:00:00Z"}   # backoff passed
    sp["900008"] = {"row": {"received": "2026-09-02"}, "read_at": "2026-12-01T00:00:00Z", "closed": "Open",
                    "fields": {}, "retry": True, "failures": 4, "failed_at": "2026-12-21T10:00:00Z"}   # waits 8 hours
    sp["900009"] = {"row": {"received": "2026-09-03"}, "read_at": "2026-12-01T00:00:00Z", "closed": "Open",
                    "fields": {}, "not_reread": "2026-12-10T00:00:00Z", "failures": 5}                # given up
    sp["900010"] = {"row": {"received": "1999-12-01"}}        # before the backfill
    return {"spills": sp}


def test_the_queue_order_and_shares():
    todo = S.spills_to_read(_state(), AT, 12)
    # retry, new (newest first), due (the longest unread first)
    assert todo[:5] == ["900007", "900001", "900002", "900006", "900003"]
    assert todo[5:] == [str(100000 + i) for i in range(49, 42, -1)]            # the history, newest first
    for absent in ("900004", "900005", "900008", "900009", "900010"):
        assert absent not in todo
    small = S.spills_to_read(_state(), AT, 4)
    assert small == ["900007", "900001", "900002", "100049"]                   # the backlog keeps its share
    assert len(S.spills_to_read(_state(), AT, 200)) == 55 and S.spills_to_read(_state(), AT, 0) == []


def test_90_pages_while_the_backlog_remains_else_30_never_more(tmp_path, monkeypatch):
    assert S.page_budget() == S.PAGE_BUDGET == 30 and S.HISTORY_BUDGET == 90
    assert S.WALL_S == 420 and S.PAUSE_S == 1.0                      # the wall limit and the pause stay
    # unread history, an unread page that keeps failing, a large queue: 90 pages at most
    state = _state(200)
    state["spills"]["1"] = {"row": {"received": "2010-01-01"}, "unread_failing": "2026-12-01T00:00:00Z", "failures": 5,
                            "failed_at": "2026-12-01T00:00:00Z"}
    asked = []
    monkeypatch.setattr(S, "spills_to_read", lambda st, at, budget: asked.append(budget) or [])
    monkeypatch.setattr(S, "listing", lambda *a, **k: ([], 0))
    args = ["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "events.json"),
            "--raw-dir", str(tmp_path / "raw")]

    def budgets(st):
        asked.clear()
        for extra in ([], ["--budget", "200"], ["--budget", "12"]):
            (tmp_path / "state.json").write_text(json.dumps(st))
            S.main(args + extra)
        return list(asked)

    assert budgets(state) == [90, 90, 12]
    assert budgets({"spills": {"900001": state["spills"]["900001"]}}) == [30, 30, 12]     # only a new spill unread
    # the history read: new and open spills, an unread page that keeps failing, a closed spill: a normal run
    done = {sid: dict(r, read_at=AT, fields={"x": 1}, fields_version=S.FIELDS_VERSION, closed="Closed")
            for sid, r in state["spills"].items() if (r["row"]["received"] or "") < "2026-11-25"}
    normal = {"spills": {**state["spills"], **done}}
    assert not S.backlog_left(normal, AT) and S.page_budget(normal, AT) == 30
    # one spill saved under an older FIELDS_VERSION is backlog too
    old = copy.deepcopy(normal)
    old["spills"]["100003"]["fields_version"] = 1
    assert S.backlog_left(old, AT) and S.page_budget(old, AT) == 90
    # a spill received in the last NEW_DAYS days is new, not history
    assert all(not r.get("read_at") for sid, r in normal["spills"].items() if sid in ("900001", "900002"))


def test_a_changed_listing_row_marks_a_reread_and_a_whole_listing_marks_the_unlisted():
    state = {"spills": {"1": {"row": {"sid": "1", "status": "Open"}, "read_at": AT, "fields": {}},
                        "2": {"row": {"sid": "2", "status": "Closed"}, "read_at": AT, "fields": {}}}}
    S.fold_listing(state, [{"sid": "1", "status": "Closed"}], AT, whole=False)
    assert state["spills"]["1"]["changed"] is True and "unlisted_since" not in state["spills"]["2"]
    S.fold_listing(state, [{"sid": "1", "status": "Closed"}], AT, whole=True)
    assert state["spills"]["2"]["unlisted_since"] == AT


def test_ids_never_meet_the_bypass_readers_and_it_follows_no_spill_link():
    r = rec("219092")
    assert r["event_id"] == "ia-dnr-focomp-spills:219092" and S.SOURCE_ID != F.SOURCE_ID
    assert not r["event_id"].startswith(F.SOURCE_ID + ":")
    # a facility page that also lists a spill: the bypass reader reads its incoming reports only
    fac = (Path(__file__).resolve().parent / "fixtures" / "ia" / "focomp-facility.html").read_text()
    row = ('<tr><td>12/1/2026</td><td>12/1/2026</td><td><a href="/focomp/Detail/Spill?staffActionId=219510&amp;'
           'stFacID=434466089">Spill - Manure - 219510</a></td></tr>')
    with_spill = fac.replace("</tbody>", row + "</tbody>", 1)
    assert "staffActionId=219510" in with_spill
    assert F.parse_facility(with_spill)["reports"] == F.parse_facility(fac)["reports"]
    src = Path(F.__file__).read_text()
    assert "Detail/Spill" not in src and "staffActionId" not in src
    assert "IncomingReport" not in Path(S.__file__).read_text().replace("Incoming Report pages", "")


# ---------------------------------------------------------------- structure, failures, requests, dates

def test_a_renamed_material_or_note_control_is_a_failed_read_that_keeps_the_saved_fields(tmp_path):
    for old, new in (('name="Materials[0].IsActive"', 'name="Materials[0].Active"'),
                     ('name="ActionComments[0].Note"', 'name="ActionComments[0].Text"'),
                     ('name="Materials[0].MediumTypeID"', 'name="Materials[0].Medium"')):
        with pytest.raises(ValueError, match="partial read"):
            S.parse_spill(page("218352").replace(old, new))
    run(tmp_path, "218352")
    bad = tmp_path / "bad.html"
    bad.write_text(page("218352").replace('name="ActionComments[0].Note"', 'name="ActionComments[0].Text"'),
                   encoding="utf-8")
    code, out, state = run(tmp_path, extra=["--spill-file", f"218352={bad}"])
    r = next(r for r in out["records"] if r["source_record_id"] == "218352")
    assert len(r["raw"]["notes_dated"]) == 6 and out["ok"] is False and out["meta"]["pages_failed"] == 1
    prev = S.parse_spill(page("218352"))
    with pytest.raises(ValueError, match="fewer staff notes"):
        S.check_against(dict(prev, notes=prev["notes"][:2]), prev)
    with pytest.raises(ValueError, match="no manure or poultry litter line"):
        S.check_against(dict(prev, materials=[dict(prev["materials"][0], active=False)]), prev)


def test_a_listing_with_attributes_reads_and_one_missing_its_body_or_rows_fails(tmp_path):
    text = (FIX / "search-manure-2026.html").read_text(encoding="utf-8")
    assert len(S.parse_listing(text.replace("<tbody>", '<tbody class="rows">').replace("<thead>", '<thead class="h">'))) == 34
    with pytest.raises(ValueError, match="no table body"):
        S.parse_listing(text.replace("<tbody>", "<tb>"))
    extra = text.replace("</table>", '</table><a href="/focomp/Detail/Spill?staffActionId=999999">View</a>', 1)
    with pytest.raises(ValueError, match="links 35 spills"):
        S.parse_listing(extra)
    broken = tmp_path / "broken.html"
    broken.write_text(text.replace("<tbody>", "<tb>"), encoding="utf-8")
    run(tmp_path, "219092")
    code, out, state = run(tmp_path, listing=(), extra=["--listing-file", f"{S.MANURE}={broken}"])
    assert out["ok"] is False and out["meta"]["listing_failed"] is True and len(state["spills"]) == 40
    assert any(r["source_record_id"] == "219092" for r in out["records"])          # the saved record stays


def test_a_page_never_read_that_keeps_failing_is_bounded_and_reported():
    r = {"row": {"received": "2010-01-01"}}
    for i in range(S.MAX_READ_FAILURES):
        S.note_failure(r, f"2026-12-{10 + i:02d}T00:00:00Z")
    assert r["unread_failing"] == "2026-12-14T00:00:00Z" and "retry" not in r and r["failures"] == 5
    state = {"spills": {"1": r}}
    assert S.spills_to_read(state, "2026-12-20T00:00:00Z", 30) == []             # within the week
    assert S.spills_to_read(state, "2026-12-21T01:00:00Z", 30) == ["1"]          # once a week, last
    S.note_success(r)
    assert not any(k in r for k in ("unread_failing", "failures", "retry"))
    read = {"row": {}, "read_at": AT, "fields": {}, "closed": "Open"}
    for i in range(S.MAX_READ_FAILURES):
        S.note_failure(read, AT)
    assert read["not_reread"] == AT and "unread_failing" not in read             # the bypass reader's bound


def test_requests_are_counted_when_attempted_failures_included(monkeypatch):
    calls = []

    def fake_http_get(url, get=None, request_budget=None, **kw):
        calls.append(url)
        request_budget.take()                                   # the transport's own further request (a retry)
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(S, "http_get", fake_http_get)
    counter = S.Requests(None)
    with pytest.raises(requests.ConnectionError):
        GET_PAGE(S.detail_url("1", None), counter)
    assert counter.made == 2 and calls == ["https://programs.iowadnr.gov/focomp/Detail/Spill?staffActionId=1"]
    sess = Session({S.MANURE: "<html>error</html>"})
    monkeypatch.setattr(S, "http_get", lambda url, get=None, request_budget=None, **kw: get(url, **kw))
    counter = S.Requests(None)
    with pytest.raises(ValueError):
        S.listing(sess, [S.MANURE, S.POULTRY_LITTER], None, counter)
    assert counter.made == 2                                    # the GET and the POST whose answer failed


@pytest.mark.parametrize("d,t,iso,precision,utc", [
    ("11/10/2026", "", "2026-11-10T00:00:00-06:00", "day", "2026-11-10T06:00:00+00:00"),   # no time: day precision
    ("3/8/2026", "02:30", "2026-03-08T02:30:00-06:00", "minute", "2026-03-08T08:30:00+00:00"),  # a clock that skips
    ("3/8/2026", "03:30", "2026-03-08T03:30:00-05:00", "minute", "2026-03-08T08:30:00+00:00"),
    ("11/1/2026", "01:30", "2026-11-01T01:30:00-05:00", "minute", "2026-11-01T06:30:00+00:00"),  # repeated: first
    ("11/1/2026", "02:30", "2026-11-01T02:30:00-06:00", "minute", "2026-11-01T08:30:00+00:00"),
])
def test_times_are_iowa_local_with_the_precision_given(d, t, iso, precision, utc):
    from datetime import UTC, datetime
    f = S.parse_spill(page("219092"))
    r = S.make_record(dict(f, discovered_date=d, discovered_time=t), {"sid": "219092"}, AT)
    assert (r["started_at"], r["time_precision"]) == (iso, precision)
    assert datetime.fromisoformat(r["started_at"]).astimezone(UTC).isoformat() == utc


def test_a_discovery_after_the_receipt_is_kept_as_given():
    f = S.parse_spill(page("219092"))
    r = S.make_record(dict(f, discovered_date="11/12/2026", discovered_time="09:00"), {"sid": "219092"}, AT)
    assert r["started_at"] == "2026-11-12T09:00:00-06:00" and r["reported_at"] == "2026-11-10T11:15:00-06:00"


# ---------------------------------------------------------------- the water rules, clause by clause (rules 1 to 9)

@pytest.mark.parametrize("text,answer,water", [
    # rule 1: a denial covers its own clause; an entry in another clause is yes for that water
    ("Manure did not enter Mud Creek and instead reached Bear Creek.", "yes", "Bear Creek"),
    ("No fish kill was observed and manure reached Bear Creek.", "yes", "Bear Creek"),
    ("There was no impact to wells and manure entered Bear Creek.", "yes", "Bear Creek"),
    ("Manure did not reach Mud Creek but entered Bear Creek", "yes", "Bear Creek"),
    ("No fish kill, but manure reached Bear Creek", "yes", "Bear Creek"),
    ("Manure entered Bear Creek and no fish kill was observed.", "yes", "Bear Creek"),
    ("No manure entered the ditch and reached the creek.", "no", None),        # one clause: its "no" holds for both
    # rule 2: a plain denial, or stopped short of or prevented from entering; never what was or was not observed
    ("No surface waters were observed to be impacted.", "not stated", None),
    ("No manure was found in Bear Creek.", "not stated", None),
    ("Manure was stopped short of Bear Creek.", "no", None),
    ("Staff prevented manure from entering Bear Creek.", "no", None),
    ("Bear Creek was not impacted.", "no", None),
    ("They damned the ditch to prevent manure from entering a dry creek nearby", "not stated", None),       # 206110
    ("No waters were impacted. Manure may have entered the creek.", "not stated", None),
    # rule 3: a hedge makes its clause not stated
    ("Manure cannot be ruled out as having entered Bear Creek.", "not stated", "Bear Creek"),
    ("It appears manure reached Bear Creek.", "not stated", "Bear Creek"),
    ("Manure may not have reached Bear Creek", "not stated", None),
    ("Manure did not reach Mud Creek. It may have reached Bear Creek.", "not stated", "Bear Creek"),
    ("Pond was likley impacted, but not confirmed.", "not stated", None),                                  # 193280
    ("An unknown amount entered Coon Creek directly", "yes", "Coon Creek"),                                # 168125
    ("On May 5 manure entered Bear Creek.", "yes", "Bear Creek"),
    # rule 4: another material named as what entered
    ("The diesel spill entered Bear Creek. Manure was contained on land.", "not stated", None),
    ("Manure was contained on land and diesel entered Bear Creek.", "not stated", None),
    ("Diesel entered Bear Creek. Manure was contained on land.", "not stated", None),
    ("Manure tanker leaked diesel into the creek", "not stated", None),
    ("Diesel and manure entered Bear Creek", "yes", "Bear Creek"),
    # rule 5: a conduit the record says leads to a named water
    ("Manure entered the road ditch which drains into Bear Creek.", "yes", "Bear Creek"),
    ("Manure entered the ditch. The ditch drains to Bear Creek.", "yes", "Bear Creek"),
    ("Manure entered the road ditch.", "not stated", None),
    ("The ditch drains into Bear Creek.", "not stated", None),
    ("No waters of the state were impacted; however, manure reached the ditch which flows to Bear Creek.",
     "not stated", "Bear Creek"),
    # rule 6: a tributary is a water of its own
    ("Manure entered a tributary of Bear Creek. Manure did not reach Bear Creek.", "yes", "tributary of Bear Creek"),
    # rule 7: tense and spellings, kept as written
    ("Manure reaches Bear Creek through the tile line.", "yes", "Bear Creek"),
    ("Manure enters Bear Creek at the tile outlet.", "yes", "Bear Creek"),
    ("Manure reached Bear Creeek.", "yes", "Bear Creeek"),
    ("Manure entered a tribuary of Bear Creek.", "yes", "tribuary of Bear Creek"),
    ("Manure did not reach Bear Creeek.", "no", None),
    # rule 8: two waters, one denied: yes for the other; a denial that may be of the water entered: not stated
    ("Manure entered Mud Creek and Bear Creek. Manure did not reach Mud Creek.", "yes", "Bear Creek"),
    ("Manure entered Bear Creek. Manure did not reach Bear Creeek.", "not stated", None),
    ("Manure entered the creek. Manure did not reach Bear Creek.", "not stated", None),
    ("Bear Creek was not impacted. Mud Creek was impacted.", "yes", "Mud Creek"),
    ("Manure did not reach the creek, however some entered the pond.", "yes", None),
    # other entries and non-entries
    ("Manure was found in Bear Creek.", "yes", "Bear Creek"),
    ("Dead fish were found in Bear Creek.", "not stated", None),
    ("Manure in the ditch flowed into Bear Creek.", "yes", "Bear Creek"),
    ("Manure ran into the field next to Bear Creek.", "not stated", None),
])
def test_water_rules_clause_by_clause(text, answer, water):
    w = S.water_reached([], [text])
    assert (w["answer"], w["waterbody_text"]) == (answer, water), w


def test_water_rules_on_real_pages_sentences():
    # 183825: a release into the storm drains, which drain into Linn Creek (rule 5, two sentences quoted)
    w = S.water_reached([], ["(06/05/2023) While washing/cleaning out the pens in the hog barn on site, a pump failure "
                             "occurred from 3:00 am to 7:00 am, which caused a release of up to 2,000-gallons of a "
                             "water/manure mixture in to the storm drains on the north side of Marion Street, north of "
                             "the facility. The storm drains into Linn Creek, to the southeast.",
                             "JBS was instructed to flush the storm drains along Marion Street that  drain to Linn "
                             "Creek and capture the water."])
    assert (w["answer"], w["waterbody_text"]) == ("yes", "Linn Creek")
    assert w["words"].endswith("north of the facility. The storm drains into Linn Creek, to the southeast")
    # 218711: the medium decides; the ravine that leads to a tributary names it (rule 5)
    w = S.water_reached([{"medium": "Surface Water", "farm": True}],
                        ["An estimated 6500 gallons of manure was then released into a small ravine that then leads to "
                         "a tributary to Pee Dee Creek."])
    assert (w["answer"], w["waterbody_text"]) == ("yes", "tributary to Pee Dee Creek")
    # 192932: a question whether any reached the river beside a finding that none did: not stated (rule 2)
    w = S.water_reached([], ["It was determined that none of the floodwater from the facility made its way to a water "
                             "of the state.", "Brett Pickar was asked to follow the path of contaminated floodwaters "
                             "and determine if any was reaching the Des Moines River."])
    assert (w["answer"], w["waterbody_text"]) == ("not stated", "Des Moines River")
    # 200400: a dam stopped the flow twenty feet from the creek: a distance, not stated
    w = S.water_reached([], ["A dam was placed, effectively stopping the flow, approximately twenty feet from the "
                             "creek."])
    assert w["answer"] == "not stated"
    # 213088, 219133, 210799: the 2026 denials, each in its own clause
    for text in ("No water was impacted, and they got lucky because the two culverts where the manure stopped flowing "
                 "are essentially plugged, berming up the product.",
                 "Approximately 1/2 of the manure was spilled into the field edge and road ditch. No tile intakes in "
                 "the area and no waters of the state impacted.",
                 "No manure entered a water of the state and no tile intakes were present."):
        assert S.water_reached([], [text])["answer"] == "no", text
    # 219092: the "and" that opens "an unknown amount entered" is a clause; the whole sentence is quoted
    w = S.water_reached([], ["Manure ran from the facility grounds into a road ditch and an unknown amount entered into "
                             "the Unnamed Tributary to Roberts Creek."])
    assert (w["answer"], w["waterbody_text"]) == ("yes", "Unnamed Tributary to Roberts Creek")
    assert S.parts("Manure entered Mud Creek and Bear Creek") == ["Manure entered Mud Creek and Bear Creek"]
    assert S.parts("Manure did not enter Mud Creek and instead reached Bear Creek") == \
        ["Manure did not enter Mud Creek", "reached Bear Creek"]


def test_the_saved_2026_pages_keep_their_answers():
    """The fixtures among the 34 spills of 2026: each answer as read by hand."""
    assert rec("212039")["farm"]["water_reached"] == "yes"
    assert rec("210370")["farm"]["water_reached"] == "no"
    assert (rec("219092")["farm"]["water_reached"], rec("219092")["waterbody_text"]) == \
        ("yes", "Unnamed Tributary to Roberts Creek")
    assert (rec("219194")["farm"]["water_reached"], rec("219194")["waterbody_text"]) == ("not stated", "Richland Creek")
    assert rec("218352")["farm"]["water_reached"] == "not stated"


# ---------------------------------------------------------------- failed reads, redirects, health

def test_a_note_or_material_control_without_its_value_is_a_failed_read(tmp_path):
    text = page("218352")
    note = re.search(r'<input[^>]*name="ActionComments\[0\]\.Note"[^>]*>', text).group(0)
    with pytest.raises(ValueError, match="partial read"):
        S.parse_spill(text.replace(note, note.replace(' value="', ' data-note="')))
    qty = re.search(r'<input[^>]*name="Materials\[0\]\.Quantity"[^>]*>', text).group(0)
    with pytest.raises(ValueError, match="partial read"):
        S.parse_spill(text.replace(qty, qty.replace(' value="', ' data-value="')))
    sel = re.search(r'(<select name="Materials\[0\]\.MediumTypeID"[^>]*>)(.*?)(</select>)', text, re.S)
    with pytest.raises(ValueError, match="partial read"):
        S.parse_spill(text.replace(sel.group(0), sel.group(1) + sel.group(3)))
    run(tmp_path, "218352")
    bad = tmp_path / "bad.html"
    bad.write_text(text.replace(note, note.replace(' value="', ' data-note="')), encoding="utf-8")
    code, out, state = run(tmp_path, extra=["--spill-file", f"218352={bad}"])
    r = next(r for r in out["records"] if r["source_record_id"] == "218352")
    assert all(n["note"] for n in r["raw"]["notes_dated"]) and len(r["raw"]["notes_dated"]) == 6
    assert out["ok"] is False and out["meta"]["pages_failed"] == 1


def test_a_cut_or_short_listing_is_a_failed_read_that_marks_nothing_unlisted(tmp_path):
    text = (FIX / "search-manure-2026.html").read_text(encoding="utf-8")
    cut = text[:text.index("<tbody>") + len("<tbody>")]
    with pytest.raises(ValueError, match="not complete"):
        S.parse_listing(cut)
    with pytest.raises(ValueError, match="not complete"):
        S.parse_listing(text.replace("</tbody>", ""))
    run(tmp_path, "219092")                                       # 40 spills saved, 34 of them manure
    cut_file = tmp_path / "cut.html"
    cut_file.write_text(cut, encoding="utf-8")
    code, out, state = run(tmp_path, listing=(), extra=["--listing-file", f"{S.MANURE}={cut_file}",
                                                        "--listing-file", f"{S.POULTRY_LITTER}={FIX / 'search-poultry.html'}"])
    assert out["meta"]["listing_failed"] is True and out["ok"] is False
    assert not any(r.get("unlisted_since") for r in state["spills"].values())
    # a whole, well-formed listing that holds fewer than half the saved spills: failed, nothing marked unlisted
    rows = S.parse_listing(text)
    few = re.sub(r"<tr\b(?:(?!</tr>).)*staffActionId=(?:218|219)\d{3}(?:(?!</tr>).)*</tr>",
                 "", text, flags=re.S)
    assert len(S.parse_listing(few)) * 2 < len(rows)
    few_file = tmp_path / "few.html"
    few_file.write_text(few, encoding="utf-8")
    saved = json.loads((tmp_path / "state.json").read_text())
    saved.pop("listing")                                          # the whole listing is due: unlisted would be marked
    (tmp_path / "state.json").write_text(json.dumps(saved))
    code, out, state = run(tmp_path, listing=(), extra=["--listing-file", f"{S.MANURE}={few_file}",
                                                        "--listing-file", f"{S.POULTRY_LITTER}={FIX / 'search-poultry.html'}"])
    assert out["meta"]["listing"] == "whole" and out["meta"]["listing_failed"] is True
    assert "lists 19 spills where 40 are saved" in out["error"]
    assert not any(r.get("unlisted_since") for r in state["spills"].values())
    with pytest.raises(ValueError, match="short answer"):
        S.check_listing_size(state, [], None, {S.MANURE})
    S.check_listing_size(state, rows[:17], None, {S.MANURE})        # half of the 34 manure spills is enough
    S.check_listing_size(state, [], "2027-01-01", {S.MANURE})       # none saved for that search


class RedirectSession(Session):
    """The search page for the GET; each POST answers a redirect hop first, then the recorded answer."""
    def __init__(self, answers, hops):
        super().__init__(answers)
        self.hops = hops

    def _hop(self, url, n):
        r = self._resp(url, "")
        r.status_code, r.headers["location"] = 302, f"/focomp/Search/SpillSearch?hop={n}"
        return r

    def post(self, url, data=None, headers=None, **kw):
        self.calls.append(("POST", url, data, headers))
        self.last = data["MaterialId"]
        return self._hop(url, 1) if self.hops else self._resp(url, self.answers[data["MaterialId"]])

    def get(self, url, **kw):
        if "hop=" not in url:
            return super().get(url, **kw)
        self.calls.append(("GET", url, None, kw.get("headers")))
        n = int(url.rsplit("=", 1)[1])
        return self._hop(url, n + 1) if n < self.hops else self._resp(url, self.answers[self.last])


def test_every_redirect_hop_of_a_listing_post_is_counted(monkeypatch):
    monkeypatch.setattr(S, "http_get", lambda url, get=None, request_budget=None, **kw: get(url, **kw))
    answers = {S.MANURE: (FIX / "search-manure-2026.html").read_text(encoding="utf-8"),
               S.POULTRY_LITTER: (FIX / "search-poultry.html").read_text(encoding="utf-8")}
    counter = S.Requests(None)
    rows, n = S.listing(RedirectSession(answers, 1), list(S.MATERIALS), "01/01/2026", counter)
    assert len(rows) == 40 and n == counter.made == 5               # GET, and POST + one hop for each material
    counter = S.Requests(None)
    with pytest.raises(requests.TooManyRedirects):
        S.listing(RedirectSession(answers, S.MAX_REDIRECTS + 1), [S.MANURE], None, counter)
    assert counter.made == 2 + S.MAX_REDIRECTS                      # every hop sent is counted, the failed read too


def test_a_page_that_keeps_failing_keeps_the_feed_marked_until_it_is_read(tmp_path):
    run(tmp_path, "219092")
    state = json.loads((tmp_path / "state.json").read_text())
    state["spills"]["219194"].update(unread_failing="2026-12-20T00:00:00Z", failures=5,
                                     failed_at="2026-12-20T00:00:00Z")
    (tmp_path / "state.json").write_text(json.dumps(state))
    code, out, state = run(tmp_path)                              # within its week: not tried, still marked
    assert out["ok"] is False and any(e.startswith("spill 219194:") for e in out["meta"]["errors"])
    assert out["meta"]["unread_failing"] == ["219194"]
    code, out, state = run(tmp_path, "219194")                    # read at last: the mark goes
    assert out["ok"] is True and "unread_failing" not in state["spills"]["219194"]


@pytest.mark.parametrize("text,answer,water", [
    # a question denies nothing, and what follows it is read on its own
    ("No impacts to waterways? Manure entered Bear Creek.", "yes", "Bear Creek"),
    ("No impacts to waterways?", "not stated", None),
    # a negated denial is no denial
    ("It is not true that there were no impacts to waterways.", "not stated", None),
    ("Staff did not confirm the statement of no impacts to waterways", "not stated", None),
    # a qualifier of knowledge, expectation or time anywhere in the clause
    ("At this time no impacts to waterways.", "not stated", None),
    ("Currently no impacts to surface water.", "not stated", None),
    ("No known Bear Creek impacts.", "not stated", None),
    ("No apparent waterway impacts.", "not stated", None),
    ("There are presently no impacts to the creek.", "not stated", None),
    # an entry in another clause or sentence wins over the impact denial
    ("No impacts to waterways. Manure entered Bear Creek.", "yes", "Bear Creek"),
    ("Manure flowed into Mud Creek; there were no surface water impacts.", "yes", "Mud Creek"),
    # the plain form stays a denial
    ("No impacts to waterways.", "no", None),
])
def test_the_impact_denial_is_read_strictly(text, answer, water):
    w = S.water_reached([], [text])
    assert (w["answer"], w["waterbody_text"]) == (answer, water), w


@pytest.mark.parametrize("text,answer,water,words", [
    ("NO IMPACTS TO WATERWAYS. MANURE ENTERED BEAR CREEK.", "yes", "BEAR CREEK", "MANURE ENTERED BEAR CREEK"),
    ("MANURE DID NOT REACH MUD CREEK. MANURE ENTERED BEAR RUN.", "yes", "BEAR RUN", "MANURE ENTERED BEAR RUN"),
    ("NO KNOWN BEAR CREEK IMPACTS.", "not stated", None, None),
    ("MANURE DID NOT REACH BEAR CREEK.", "no", None, "MANURE DID NOT REACH BEAR CREEK"),
])
def test_a_statement_in_capitals_is_read_through_its_reading_copy(text, answer, water, words):
    w = S.water_reached([], [text])
    assert (w["answer"], w["waterbody_text"], w["words"]) == (answer, water, words), w
    assert S.normalise_caps(text).lower() == text.lower() and len(S.normalise_caps(text)) == len(text)
    assert S.normalise_caps("Manure entered Bear Creek") == "Manure entered Bear Creek"     # mixed case as it is


@pytest.mark.parametrize("material, animal", [
    ("Horse manure", "horses"), ("Horse manure ", "horses"), ("Urine/manure from horses", "horses"),
    ("equine manure", "horses"), ("Cattle/horse contaminated water/unknown", "mixed"), ("Manure", "not stated"),
])
def test_horse_manure_reads_as_horses(material, animal):
    assert S.animal_of(material, None, None, [])[0] == animal


# ---------------------------------------------------------------- a record that is only a third party's account

def test_a_third_partys_account_with_no_finding_is_a_complaint():
    f = S.parse_spill(page("193853"))
    sw = [dict(m, medium="Surface Water") for m in f["materials"]]
    party = dict(f.get("responsible") or {}, company="Example Cattle Co.", contact=None, individual=False)
    r = S.make_record(dict(f, materials=sw, responsible=party,
                           statement="(08/17/2010) Caller reported that Example Cattle Co. is pumping manure out of "
                                     "their lagoon and it's flowing into a ditch and then Bear Creek.",
                           notes=[{"date": "8/17/2010", "note": "Conducted an investigation that night. No evidence "
                                   "to suggest that manure has been pumped out was observed. No further action."}]),
                      {"sid": "193853"}, AT)
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["waterbody_text"] is None and "water_reached_words" not in r["farm"]
    assert r["raw"]["record_kind_basis"].startswith("a third party's account with no finding of the field office")
    # the field office saw it: its record, the water taken
    r = S.make_record(dict(f, materials=sw, responsible=party,
                           statement="(10/01/2020) A complaint was taken of dairy manure in Bear Creek.",
                           notes=[{"date": "9/30/2020", "note": "I visited the location and observed dairy manure "
                                   "flowing into Bear Creek from a tile line."}]), {"sid": "193853"}, AT)
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
    assert r["waterbody_text"] == "Bear Creek" and r["raw"]["record_kind_basis"] == "the field office's spill record"
    # the farm's own call: "caller" alone decides nothing
    r = S.make_record(dict(f, statement="(05/27/2016) Caller reported that the outdoor tank was overflowing.",
                           notes=[]), {"sid": "193853"}, AT)
    assert r["farm"]["record_kind"] == "agency_record"


def _ia(statement: str, notes: list[str], medium: str = "Land", party: str = "Example Farms") -> dict:
    f = S.parse_spill(page("193853"))
    mats = [dict(m, medium=medium) for m in f["materials"]]
    resp = dict(f.get("responsible") or {}, company=party, contact=None, individual=False)
    return S.make_record(dict(f, materials=mats, responsible=resp, statement=statement,
                              notes=[{"date": "1/1/2020", "note": n} for n in notes]), {"sid": "193853"}, AT)


@pytest.mark.parametrize("statement,notes,medium,kind,water", [
    # an official's report: the field office's record of a reported spill; the medium coded on it and a description of
    # where a tile drains make no yes
    ("(07/24/2009) DOT road crew observed water discharging from a drain tile. The drain tile has a strong hog "
     "manure odor. The drain tile discharges to a ditch that flows to an unnamed tributary of the Example River.",
     ["Field office staff investigating."], "Surface Water", "agency_record", "not stated"),
    # a third party's report beside the field office's own finding: the field office's record, its own words decide
    ("(07/24/2009) Anonymous caller reported a manure spill to a creek which flowed to the Example River. Upon "
     "arrival I learned that contractors damaged a pipe carrying manure. The liquid stayed in the cornfield; field "
     "NH3-N tests did not show contamination from this release to the drainage way, creek or Example River.",
     [], "Land", "agency_record", "no"),
    # a witness's account with nothing of the field office's: a complaint
    ("(07/24/2009) Truck had to brake suddenly. The manure slopped out of the side of the dump truck into Bear "
     "Creek. Caller's husband witnessed the incident.", ["Callers husband may have more information."], "Land",
     "complaint", "not stated"),
    # an official's account told later is out of the water reading
    ("(07/30/2012) Tractor pulling a manure tanker rolled over and lost manure into the adjacent ditch. According to "
     "reports from a County Sheriff's Deputy on-scene the ditch has a small amount of water flowing to a tributary.",
     ["After report of potential tributary impact by Sheriff's Deputy a dam was placed."], "Land", "agency_record",
     "not stated"),
    # a neighbour called, the operator speaks: the field office's record of a reported spill
    ("(08/08/2024) Manure reached the fan housing. A neighbor called in and noted some manure in the road ditch. "
     "Exampleson was on site shortly after being notified and called a contractor.", [], "Land", "agency_record",
     "not stated"),
    # a neighbour's call told after the release: the statement up to the field office's own voice is the report as it
    # came in; the field office's own words hold no water
    ("(07/24/2009) Manure pit overflowed. The manure ran directly into Bear Creek. A downstream neighbor called to "
     "report manure in the stream. Field office responded to the call. Ammonia detected at spill site.", [], "Land",
     "agency_record", "not stated"),
    # a complaint from a sheriff's office, validated on site: the field office's record
    ("(07/24/2009) Complaint was received from the Example County Sheriffs office. I asked the deputy to validate the "
     "complaint with an on-site investigation. Manure overflowed onto the gravel road.", [], "Land", "agency_record",
     "not stated"),
])
def test_a_report_that_came_from_someone_else(statement, notes, medium, kind, water):
    r = _ia(statement, notes, medium, party="Exampleson Farms")
    assert (r["farm"]["record_kind"], r["farm"]["water_reached"]) == (kind, water)
    if kind == "complaint":
        assert r["waterbody_text"] is None


def test_a_witness_named_in_the_notes_is_no_finding_of_the_field_office():
    r = _ia("(07/24/2009) Truck had to brake suddenly. The manure slopped out of the dump truck. Caller's husband "
            "witnessed the incident.", ["Callers husband may have more information as he witnessed the incident. NOTE: "
                                        "please call the reporter of the spill before going out."])
    assert r["farm"]["record_kind"] == "complaint"


@pytest.mark.parametrize("notes", [["Unable to find manure in the creek."], ["Manure odor present, creek clear."], []])
def test_a_neighbours_account_alone_is_a_complaint_and_decides_no_water(notes):
    r = _ia("A neighbor called. Manure is flowing into Bear Creek from the Example Farm lagoon.", notes,
            "Surface Water")
    assert (r["farm"]["record_kind"], r["farm"]["water_reached"]) == ("complaint", "not stated")
    assert r["waterbody_text"] is None


def test_an_officials_report_after_a_third_partys_call_is_the_field_offices_record():
    r = _ia("(07/24/2009) Anonymous call reported manure on a city street. Contacted police and fire and they reported "
            "manure from the intersection up the hill. It had not reached any storm sewer intakes.", [])
    assert r["farm"]["record_kind"] == "agency_record"
