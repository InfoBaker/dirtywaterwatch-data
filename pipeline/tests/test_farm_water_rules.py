"""The shared water rules of the farm readers (ingest/ia_dnr_focomp_spills.py) on agency investigation prose, each
rule in both directions: the true yes kept, the false yes refused. Whose words a record holds (relayed_parts,
water_reached_own, staff_finding, who_speaks, account_only). Run from pipeline/: python -m pytest
tests/test_farm_water_rules.py -q"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ia_dnr_focomp_spills as S  # noqa: E402


def answer(*texts: str, materials: list[dict] | None = None) -> tuple[str, str | None]:
    w = S.water_reached(materials or [], list(texts))
    return w["answer"], w.get("waterbody_text")


# ---------------------------------------------------------------- a landowner's pond is a water
@pytest.mark.parametrize("text,expected", [
    ("At the property we found evidence of swine manure and water discharging onto the complainant's property and "
     "eventually flowing into the complainant's pond.", ("yes", None)),
    ("Landowner discovered manure leaving north pits while doing chores. Followed the flow to his private pond.",
     ("yes", None)),
    ("Manure flowed into the neighbors' creek.", ("yes", None)),
    ("Manure flowed into Smith's Creek.", ("yes", "Smith's Creek")),        # a name keeps its owner
    ("Manure flowed into the complainant's yard.", ("not stated", None)),
    ("Manure did not reach the neighbor's pond.", ("no", None)),
    # a facility's own pond may be its waste system's
    ("Manure flowed into the facility's pond.", ("not stated", None)),
    ("Manure flowed into the operator's pond.", ("not stated", None)),
])
def test_a_water_with_a_landowner_before_it(text, expected):
    assert answer(text) == expected


# ---------------------------------------------------------------- a pond of the waste system is no water
@pytest.mark.parametrize("text,expected", [
    ("Wastewater from Pond 1 was not flowing over the spillway into Pond 2.", ("not stated", None)),
    ("Manure overflowed from the holding pond into the lagoon.", ("not stated", None)),
    ("The investigation revealed a sediment pond that is draining to an unnamed tributary.", ("not stated", None)),
    ("Manure overflowed into the farm pond.", ("yes", None)),
    ("Manure did not reach the pond.", ("no", None)),
])
def test_a_waste_pond_is_no_water(text, expected):
    assert answer(text) == expected


def test_the_public_water_words_keep_every_pond_for_selection():
    assert S.re.search(S.WATER_NOUN, "the manure ponds", S.re.I)
    assert not S.re.search(S.REACHED_WATER_NOUN, "the manure ponds", S.re.I)


# ---------------------------------------------------------------- a discharge, the noun
@pytest.mark.parametrize("text,expected", [
    ("Coupler broke causing manure discharge into Example Creek.", ("yes", "Example Creek")),
    ("Discharge to water of the state occurred.", ("yes", None)),
    ("Ongoing discharge observed from the lagoon into the adjacent wetlands and waterway.", ("yes", None)),
    ("The only permitted discharge to Bear Creek is non-contact boiler blow-down water.", ("not stated", None)),
    ("The only permitted discharges to Bear Creek are boiler blow-down water.", ("not stated", None)),
    ("The discharge pipe to Bear Creek was capped.", ("not stated", None)),
    ("The discharge structure to the unnamed tributary was closed.", ("not stated", None)),
    ("The lagoon has a designed discharge to Bear Creek in a 25-year storm.", ("not stated", None)),
    ("The facility's discharge to Bear Creek is permitted under NPDES.", ("not stated", None)),
    ("The facility has an NPDES permit which authorizes discharges to Bear Creek.", ("not stated", None)),
    ("The facility is authorized to discharge into Bear Creek.", ("not stated", None)),
    ("There was no discharge to Bear Creek.", ("not stated", None)),
    ("Ongoing discharge observed from the silage leachate bunkers into the adjacent wetlands.", ("not stated", None)),
])
def test_a_discharge_noun_into_a_water(text, expected):
    assert answer(text) == expected


def test_a_distance_before_a_coordination_is_no_entry():
    # an inspection's words: the discharge reached the ground beside the wetland, not the wetland
    assert answer("Ongoing discharge observed from the Leachate BMP into adjacent to a wetland and waterway leading "
                  "to the facilities stormwater pond.") == ("not stated", None)
    assert answer("Manure flowed into a ditch and Bear Creek.") == ("yes", "Bear Creek")


# ---------------------------------------------------------------- a person or an animal going somewhere
@pytest.mark.parametrize("text,expected", [
    ("1:31 PM: I went to the stream at the crossing on Example Road.", ("not stated", None)),
    ("We went upstream to the Example Springs boat ramp down to Example Creek Marina.", ("not stated", None)),
    ("We noted multiple areas where cattle are entering the creek.", ("not stated", None)),
    ("I then went to Bear Creek.", ("not stated", None)),
    ("The operator spilled manure into Bear Creek.", ("yes", "Bear Creek")),
    ("I went to the creek. Manure was found in Bear Creek.", ("yes", "Bear Creek")),
    ("Manure went into Bear Creek.", ("yes", "Bear Creek")),
    ("5/16/2008 14:01 LMJ- Some product went into a small stream.", ("yes", None)),     # initials, not a subject
])
def test_a_person_or_an_animal_going_is_no_entry(text, expected):
    assert answer(text) == expected


# ---------------------------------------------------------------- what would, will or should happen
@pytest.mark.parametrize("text,expected", [
    ("During a rain event, it would flow into Lake Example.", ("not stated", None)),
    ("Police will be sending me photos documenting unpermitted discharges into waters of the state.",
     ("not stated", None)),
    ("Manure run-off will drain to ditch to Lake Example.", ("not stated", None)),
    ("Berm up the area where the manure would flow from the waterway to the creek.", ("not stated", None)),
    ("Manure typically runs into Bear Creek.", ("not stated", "Bear Creek")),
    ("We will issue an NOV because manure entered Bear Creek.", ("yes", "Bear Creek")),
    ("We would estimate that 500 gallons entered Bear Creek.", ("yes", "Bear Creek")),
    ("The manure that entered Bear Creek will be removed.", ("yes", "Bear Creek")),
    ("There is cattle below, it will continue to go into the Example River.", ("yes", "Example River")),
])
def test_a_future_or_a_habit_is_no_entry(text, expected):
    assert answer(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("Washwater from it would not make it to the wetland about 100 yards away.", ("not stated", None)),
    ("That should not affect fish taken out of the River.", ("not stated", None)),
    ("He feels that manure will not make it to the creek.", ("no", None)),            # "will not" keeps its denial
    ("Will get vac truck, no impact to surface water or wetlands.", ("no", None)),
    ("Manure did not reach Bear Creek.", ("no", None)),
])
def test_a_future_denial_is_no_denial(text, expected):
    assert answer(text) == expected


# ---------------------------------------------------------------- what moved: storm water, a hose bib
@pytest.mark.parametrize("text,expected", [
    ("There was also evidence of storm water travelling to the creek from the roadway ditches.", ("not stated", None)),
    ("There was an obvious leak in a hose bib that was running down the edge of the pasture and into an unnamed "
     "tributary of Example Creek.", ("not stated", None)),
    ("Stormwater mixed with manure ran into Bear Creek.", ("yes", "Bear Creek")),
    ("Storm water from the open feedlot ran into Bear Creek.", ("yes", "Bear Creek")),
    ("Rain water from the cattle lot flowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Manure from the barn and water from the hose bib ran into Bear Creek.", ("yes", "Bear Creek")),
    ("The RP ran a hose into Bear Creek.", ("yes", "Bear Creek")),
    ("We documented evidence of combined wastewater and stormwater runoff entering waters of the State.",
     ("yes", None)),
    ("Manure and sediment washed into Bear Creek.", ("yes", "Bear Creek")),
    ("Noted dark water running in the roadway ditch flowing into an un-named creek.", ("yes", None)),
    ("Oil Creek was impacted.", ("yes", "Oil Creek")),               # a material word in a water's name
])
def test_what_moved(text, expected):
    assert answer(text) == expected


# ---------------------------------------------------------------- a place's own course
@pytest.mark.parametrize("text,expected", [
    ("The tributary passes through a large wetland area prior to reaching the river.", ("not stated", None)),
    ("There were seven boars on an area that had a drainage area that drained to a culvert and to Example Creek.",
     ("not stated", None)),
    ("The ditch continues to flow into Example Lake where there is evidence of manure floating in the lake.",
     ("yes", "Example Lake")),
    ("Manure in the ditch flowed into Bear Creek.", ("yes", "Bear Creek")),
])
def test_where_a_place_goes_is_no_entry(text, expected):
    assert answer(text) == expected


def test_a_drainageway_is_a_conduit_that_leads_on():
    assert answer("Some mixed with snow melt and was flowing down a storm drainageway that discharges to the Example "
                  "River.") == ("yes", "Example River")
    assert answer("A storm drainageway discharges to the Example River.") == ("not stated", None)


# ---------------------------------------------------------------- "prior to", "no evidence ... and"
@pytest.mark.parametrize("text,expected", [
    ("Staff placed a plug in the tile outlet prior to manure reaching the creek.", ("no", None)),
    ("Prior to DNR arrival, manure had flowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Staff found no evidence of runoff from the field and noted manure entering Bear Creek from the barnyard.",
     ("yes", "Bear Creek")),
    ("There was no evidence the litter had reached the road ditch and entered any waters of the State.",
     ("not stated", None)),
    ("No fish kill was observed and manure reached Bear Creek.", ("yes", "Bear Creek")),
])
def test_a_negation_before_the_entry(text, expected):
    assert answer(text) == expected


# ---------------------------------------------------------------- texts typed with every word capitalised
def test_a_title_case_text_is_read_through_a_reading_copy():
    t = "There Was A 3 Inch Rain The Night Before And It Was Clear Waste Was Entering Example Creek."
    assert S.title_text(t) and not S.title_text("Manure entered Bear Creek near the barn today.")
    w = S.water_reached([], [t])
    assert (w["answer"], w["waterbody_text"]) == ("yes", "Example Creek") and w["words"].startswith("There Was")
    assert answer("Example Base Is Discharging Into This Creek From South Outfall.") == ("not stated", None)
    assert str(S.normalise_caps("Manure entered Bear Creek.")) == "Manure entered Bear Creek."


def test_caps_reading_stops_a_name_at_a_verb():
    # "WITH RUN OF TO PREVENT FURTHER RUN OFF": "Prevent Further Run" is no water
    assert answer("NO IMPACTS TO CREEK. STATED THEY MADE 2 TO 3 PASSES IN THE EDGE OF THE FIELD WITH RUN OF TO "
                  "PREVENT FURTHER RUN OFF EVENTS FROM OCCURRING.") == ("no", None)


# ---------------------------------------------------------------- whose words: relayed parts
@pytest.mark.parametrize("text,answer_,water", [
    ("Contacted complainant; they indicated that the neighboring property is allowing pig waste to run into a "
     "nearby creek.", "not stated", None),
    ("Ann texted Cora that a waterline broke causing manure to flow off the dairy into the creek.", "not stated",
     None),
    ("I met with Mr. Example to investigate the complaint of a CAFO operation that had washed the hog feces off his "
     "property and in to the nearby creek.", "not stated", None),
    ("The complainant reported the following:\nManure entered Bear Creek.", "not stated", None),
    ("The complainant reported the following:\nIt rained.\n\nManure entered Bear Creek.", "yes", "Bear Creek"),
    ("We investigated the complaint about manure in Bear Creek and observed manure entering Bear Creek.", "yes",
     "Bear Creek"),
    ("The caller stated that manure entered Mud Creek and we observed manure entering Bear Creek.", "yes",
     "Bear Creek"),
    ("The complainant stated that no manure entered Bear Creek.", "not stated", None),
])
def test_water_reached_own_reads_the_agencys_own_parts(text, answer_, water):
    w = S.water_reached_own([], [text])
    assert (w["answer"], w["waterbody_text"]) == (answer_, water)


def test_a_relayed_yes_is_marked():
    w = S.water_reached_own([], ["The caller reports manure entering Mud Creek."])
    assert w["answer"] == "not stated" and w["relayed"] and w["waterbody_text"] is None
    assert "Mud Creek" in w["hedged_words"]
    assert S.water_reached([], ["The caller reports manure entering Mud Creek."])["answer"] == "yes"


# ---------------------------------------------------------------- who speaks: the three cases
@pytest.mark.parametrize("own,account,case", [
    # 1. the agency's staff saw, measured or confirmed it
    (["The investigators documented slurry application to the field and the discharge into the ditch."], [],
     "agency"),
    (["We observed discharge of milking equipment area washout."], ["A neighbor called."], "agency"),
    (["There was an estimated 2000 gallons of the manure entered into Example Creek."], [], "agency"),
    (["I photographed two unpermitted discharges."], ["Complaint about the dairy."], "agency"),
    # 2. the responsible party reports its own release
    ([], ["The responsible party called to report a spill of manure."], "party"),
    ([], ["The operator called to report the spill at the dairy."], "party"),
    ([], ["The facility self-reported the overflow."], "party"),
    # 3. anyone else
    (["Referred to the Region Water Section to be handled as a complaint."], [], "other"),
    ([], ["Ann Example, a private citizen, called with an initial notification of a spill."], "other"),
    ([], ["An anonymous caller reported manure in the creek."], "other"),
    (["The investigator did not observe any discharge."], ["A neighbor called."], "other"),
    (["Complainant: manure was observed discharging into the creek."], [], "other"),
    (["Manure was observed flowing into Bear Creek by the neighbor."], [], "other"),
    (["The responsible party was contacted about the spill."], ["A citizen called."], "other"),
    ([], ["A citizen called."], "other"),
    ([], ["Investigators responded to a complaint and noted manure entering Bear Creek."], "agency"),
    (["I observed a mixture of manure and hay stockpiled near the barn."], ["A neighbor called."], "other"),
    # the row does not say
    (["The incident information has been referred to the Water Section."],
     ["Ms. Ann Example called with an initial notification of a spill."], None),
])
def test_who_speaks(own, account, case):
    assert S.who_speaks(own, account)[0] == case


def test_another_agencys_finding_is_no_finding_of_this_one():
    assert S.who_speaks(["TPWD observed dead fish and a discharge in Bear Creek."], [], ("TCEQ",))[0] is None
    assert S.who_speaks(["TCEQ investigators observed a discharge of manure into Bear Creek."], [], ("TCEQ",))[0] == \
        "agency"


# ---------------------------------------------------------------- a spill log's record that is a third party's account
@pytest.mark.parametrize("texts,names,only", [
    (["(08/17/2010) Caller repored that Example Cattle Co. is pumping manure out of their lagoon and it's flowing "
      "into a ditch and then a creek.",
      "Per Ann Example - Conducted an investigation that night. No evidence to suggest that manure has been pumped "
      "out was observed. The pumps were not running. No further action."], ["Example Cattle Co."], True),
    (["(12/26/2012) A Fisherman contacted the Sheriff's Department and said manure was flowing in the North Example "
      "River. Source Unknown.", "Inspected site. Obtained field screening of ammonia - zero, did not look or smell "
      "like manure. No dead fish. Live fish observed."], [], True),
    (["(11/23/2009) Per Ann Example, an anonymous caller reported that the finishing site has manure spilled in the "
      "driveway and the pumps are still running. The caller hung up."], [], True),
    # the field office saw it, or the operator spoke: the field office's record
    (["(10/01/2020) A complaint was taken of dairy manure in a tributary of the Example River.",
      "I visited the location and observed dairy manure flowing into a small tributary."], [], False),
    (["(10/24/2013) Anonymous caller stated manure was leaking out of the fan. Owner stated dirt was not properly "
      "backfilled against the building. Manure leaked out of the pit fan."], [], False),
    # the caller is the farm: "caller" alone decides nothing
    (["(05/27/2016) Caller reported that the outdoor tank was overflowing."], ["Example Finishing Site"], False),
    (["Manure tanker overturned in the ditch. The driver called the spill line."], [], False),
])
def test_account_only(texts, names, only):
    assert bool(S.account_only(texts, names)) is only


def test_a_stopped_denial_outranks_a_coded_medium():
    sw = [{"medium": "Surface Water", "farm": True}]
    w = S.water_reached(sw, ["Pump failure resulted in manure entering a tile intake.",
                             "Staff placed a plug in the tile outlet to Example Creek prior to manure reaching the creek."])
    assert w["answer"] == "no"
    assert S.water_reached(sw, ["No waterways were impacted."])["answer"] == "not stated"     # rule 8 unchanged
    assert S.water_reached(sw, ["Manure tank rollover."])["answer"] == "yes"


@pytest.mark.parametrize("text,expected", [
    ("The liquid stayed in the cornfield; field NH3-N tests did not show contamination from this release to the "
     "drainage way, creek or Example River.", ("no", None)),
    ("Unable to find manure in the creek.", ("not stated", None)),
    ("Manure odor present, creek clear.", ("not stated", None)),
])
def test_a_measured_denial(text, expected):
    assert answer(text) == expected


def test_a_marsh_with_a_word_of_its_kind_is_a_water():
    assert answer("THE MAJORITY OF THE MANURE FLOWED TO THE NORTH THROUGH THE FARMERS FIELD THEN ONTO THE NEIGHBORS "
                  "PROPERTY/FIELD AND THEN INTO A HAY MARSH.") == ("yes", None)
    assert answer("Manure flowed into a hay field.") == ("not stated", None)


def test_title_case_needs_its_small_words_capitalised_and_keeps_a_name_after_its_kind():
    assert not S.title_text("Manure entered Bear Creek near the Example Farm Road Bridge At Main")
    t = "Hog Waste Entered Lake Of The Ozarks Near The Farm"
    assert S.title_text(t) and "Lake Of The Ozarks" in str(S.normalise_caps(t))
    assert answer("Hog Waste Entered The Little River Near The Farm") == ("yes", "Little River")


# ---------------------------------------------------------------- relays: whose subject
@pytest.mark.parametrize("text,answer_", [
    ("Sample results indicated manure entered Bear Creek.", "yes"),
    ("Staff reported manure entered Bear Creek.", "yes"),
    ("The trip report says manure entered Bear Creek.", "yes"),
    ("We observed manure entering Bear Creek, if not more.", "yes"),
    ("EPD staff observed manure entering Bear Creek, as the complainant had said.", "yes"),
    ("Example reported that the manure entered Bear Creek.", "not stated"),
    ("Complainant: manure is entering Bear Creek.", "not stated"),
    ("Received photos from the complainant showing manure entering Bear Creek.", "not stated"),
    ("I met with Mr. Example at his property to investigate the complaint of a CAFO operation that had flooded from "
     "all of the recent rain and washed the hog feces off his property and in to the nearby creek.", "not stated"),
])
def test_a_verb_of_speech_relays_only_another_persons_words(text, answer_):
    assert S.water_reached_own([], [text])["answer"] == answer_


def test_a_relayed_part_names_no_water_and_denies_nothing():
    w = S.water_reached_own([], ["There had been a report of a suspect discharge into Example Creek. The discharge "
                                 "was determined to be returning creek water and not a concern."])
    assert w["waterbody_text"] is None
    assert S.water_reached_own([], ["The complainant stated that no manure entered Bear Creek."])["answer"] == \
        "not stated"


@pytest.mark.parametrize("text,expected", [
    ("Water from the hogs ran into Bear Creek.", ("yes", "Bear Creek")),
    ("The hogs ran into Bear Creek.", ("not stated", None)),
    ("Before DNR arrived, manure entered Bear Creek.", ("yes", "Bear Creek")),
    ("The runoff flowed across a vegetated area before entering the unnamed tributary.", ("yes", None)),
    ("The spilled manure was contained before in reached any surface water.", ("no", None)),
    ("Bermed ravine before getting to river.", ("no", None)),
    ("The waterline to the barn broke, washing manure into Bear Creek.", ("yes", "Bear Creek")),
])
def test_an_order_of_events_is_no_denial_and_a_subjects_place_decides(text, expected):
    assert answer(text) == expected


@pytest.mark.parametrize("own,case", [
    (["Mr. Example, the owner, reported the spill."], "party"),
    (["The farm manager called to report a release."], "party"),
    (["Spill reported by the owner."], None),                # the party is no subject of the report
])
def test_the_party_reports_in_the_active_voice(own, case):
    assert S.who_speaks(own, [])[0] == case


def test_before_entering_needs_the_waste_moving_before_it():
    assert answer("Observable white material seen in drainage ditch before entering creek.") == ("not stated", None)
    assert answer("Manure flowed approximately 150 feet before entering an unnamed tributary of Example Creek.") == \
        ("yes", "unnamed tributary of Example Creek")
    assert answer("The complainant spoke of litter washing into Example Creek.")[0] == "yes"     # water_reached reads all
    assert S.water_reached_own([], ["The complainant spoke of litter washing into Example Creek."])["answer"] == \
        "not stated"
    w = S.water_reached_own([], ["Spoke With Ms. Example. This Complaint Was Investigated By The County. Manure Is "
                                 "Washing Into Her Pond And Into State Waters."])
    assert w["answer"] == "not stated"


@pytest.mark.parametrize("text,expected", [
    ("The order states: The discharge of wastewater to surface waters from cropland is prohibited.", ("not stated", None)),
    ("Settlement for corral runoff entering Example Drain, which flows to Example Creek and then into the Example River.",
     ("not stated", None)),
    ("NOV issued for an unpermitted manure wastewater discharge from the dairy into Example Creek.",
     ("yes", "Example Creek")),
    ("Discharge of manure wastewater to surface waters.", ("yes", None)),
])
def test_a_rules_words_and_a_drains_course_are_no_release(text, expected):
    assert answer(text) == expected
