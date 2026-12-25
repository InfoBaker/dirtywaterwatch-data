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
    # a name after its kind is read ("Lake Example"); what would happen keeps it as a water that may have been reached,
    # as "Manure typically runs into Bear Creek" does
    ("During a rain event, it would flow into Lake Example.", ("not stated", "Lake Example")),
    ("Police will be sending me photos documenting unpermitted discharges into waters of the state.",
     ("not stated", None)),
    ("Manure run-off will drain to ditch to Lake Example.", ("not stated", "Lake Example")),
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
    # an official's own report: the agency's record of a reported spill, never this agency's staff finding
    assert S.who_speaks(["TPWD observed dead fish and a discharge in Bear Creek."], [], ("TCEQ",))[0] == "official"
    assert S.staff_finding(["TPWD observed dead fish and a discharge in Bear Creek."], ("TCEQ",)) is None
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
    # a named drain is a water (the drain's course names no water reached); an unnamed drain is a conduit
    ("Settlement for corral runoff entering Example Drain, which flows to Example Creek and then into the Example River.",
     ("yes", "Example Drain")),
    ("Settlement for corral runoff entering the drain, which flows to Example Creek and then into the Example River.",
     ("not stated", None)),
    ("NOV issued for an unpermitted manure wastewater discharge from the dairy into Example Creek.",
     ("yes", "Example Creek")),
    ("Discharge of manure wastewater to surface waters.", ("yes", None)),
])
def test_a_rules_words_and_a_drains_course_are_no_release(text, expected):
    assert answer(text) == expected


# ---------------------------------------------------------------- who speaks: the gaps met on real rows
@pytest.mark.parametrize("texts,case,words", [
    # a verb of finding whose subject is a private person, a caller or a third person is that person's account
    (["Mr. Example observed a blue hose running from the dairy farm to the creek."], "other", "Mr. Example observed"),
    (["The caller I spoke with observed manure flowing into Bear Creek."], "other", "The caller I spoke with observed"),
    (["DEQ staff reported that the caller observed manure flowing into Bear Creek."], "other", "the caller observed"),
    (["Manure was observed flowing into Bear Creek by Mr. Example."], "other",
     "observed flowing into Bear Creek by Mr. Example"),
    # the agency's staff, by its words, its initials or a named member, saw it
    (["DEQ staff observed manure flowing into Bear Creek."], "agency", None),
    (["Ms. Example of DEQ observed manure flowing into Bear Creek."], "agency", None),
    (["Pat Example with the MoDNR observed manure flowing into Bear Creek."], "agency", None),
    (["Dr. Example, the DEQ inspector, observed manure flowing into Bear Creek."], "agency", None),
    (["The DEQ inspector observed manure flowing into Bear Creek."], "agency", None),
    (["I observed manure flowing into Bear Creek."], "agency", None),
    # a finding in a caller's photographs is the caller's; a person who only reports decides nothing
    (["I observed manure flowing into Bear Creek in the photos the caller sent."], None, None),
    (["Mr. Example reported cow waste in the creek."], None, None),
    # an owner of a neighbouring place is no party, and is a third party
    (["The caller, a neighboring property owner, reported manure running into the creek."], "other",
     "neighboring property owner"),
    (["The owner reported manure running into the creek."], "party", "The owner reported"),
    (["The property owner called to report manure running into the creek."], "party", "owner called"),
    # a pond's owner is a third person
    (["The pond owner reported manure in the pond."], "other", "pond owner"),
    # the farm's own people and a named operation report as the party
    (["Pat Example is an employee of the pig farm and was instructed to make an OERS report."], "party",
     "employee of the pig farm and was instructed to make an OERS report"),
    (["Example Dairy reported manure entering Bear Creek. Neighbors complained of the smell."], "party",
     "Example Dairy reported"),
    (["Pat Example is a neighbor of the pig farm and was instructed to make an OERS report."], "other", "neighbor"),
    # the party's report told by another, or after a third person in its sentence, is that person's account
    (["The neighbor stated that the operator called to report a spill of manure into Bear Creek."], "other", "neighbor"),
    (["The operator reported a release of manure into Bear Creek, the neighbor said."], "other", "neighbor"),
    (["A citizen said that an employee of the dairy called to report manure in Bear Creek."], "other", "citizen"),
    # a neighbour named only as the owner of the place the waste went to is no person speaking
    (["The operator called to report manure ran into Bear Creek near the neighbor's house."], "party",
     "The operator called"),
    (["The farm's water drains off on to the neighbor's property."], None, None),
    (["Manure ran on to the complainant's property."], "other", "complainant"),
    (["Manure from the neighbor's farm runs into the ditch."], "other", "neighbor"),
    # "complains" is a third party's word; a third-party word the text denies is none
    (["The caller complains about manure on the road."], "other", "complains"),
    (["Caller reported manure entering Bear Creek. No complaints were received."], None, None),
    (["There have not been any complaints from the nearby residents."], None, None),
    (["There were no complaints, but a neighbor called."], "other", "neighbor"),
    # an official who reports or finds: the agency's record of a reported spill; on scene or visiting, none
    # an official whose report rests on a motorist's call in the row passes that call on
    (["ODOT reported manure spilled into Bear Creek. A motorist called it in."], "other", "motorist"),
    (["ODOT reported manure spilled into Bear Creek."], "official", "ODOT reported"),
    (["A citizen called. ODA staff observed manure flowing into Bear Creek."], "official", "ODA staff observed"),
    (["A citizen reported manure on the street. Sam Example of BES was checking the site out."], "other", "citizen"),
    (["Sam Example of BES found manure in the ditch."], "official", "Sam Example of BES found"),
    (["The deputy found manure flowing into the ditch."], "official", "deputy found"),
    # never an official who tells another's account, denies, or is still on the way
    (["The sheriff reported that a citizen saw manure in Bear Creek."], "other", "citizen"),
    (["The deputy found no manure in the ditch. A neighbor called."], "other", "neighbor"),
    (["ODOT incident response is en route. A motorist called about manure on the road."], "other", "motorist"),
    (["THE NRC REPORTED MANURE IN THE DITCH."], None, None),
])
def test_who_speaks_reads_the_speaker_of_each_part(texts, case, words):
    got = S.who_speaks([], texts, ("DEQ",))
    assert got[0] == case, texts
    if words:
        assert got[1] == words


def test_a_non_staff_finding_relays_its_account():
    text = "Mr. Example observed manure flowing into Bear Creek."
    assert S.water_reached([], [text])["answer"] == "yes"
    assert S.water_reached_own([], [text])["answer"] == "not stated"
    assert S.staff_finding([text], ("DEQ",)) is None
    # the finding carries to a bare verb of finding after it, and stops at the agency's own subject
    parts = S.relayed_parts("The caller I spoke with observed manure in the ditch and noted manure entering Bear Creek. "
                            "DEQ staff observed manure entering Mill Creek.")
    assert [r for _, r in parts] == [True, True, False]
    # the agency's own named staff relay nothing; a person who reports is no finder (his report relays by its verb)
    assert not S.relays("Ms. Example of DEQ observed manure flowing into Bear Creek")
    assert S.non_staff_finding("Mr. Example reported cow waste in the creek") is None


def test_the_shared_place_and_denial_rules_of_third_party():
    assert S.third_party("The farm's water drains off on to the neighbor's property.") is None
    assert S.third_party("Manure ran past a resident's home into the ditch.") is None
    assert S.third_party("No complaints were received.") is None
    assert S.third_party("The neighbor reported that manure water drains on to her property.") == "neighbor"
    assert S.third_party("A witness's photos show manure in the ditch.") == "witness"


# ---------------------------------------------------------------- the clause rules: the gaps met on real rows
@pytest.mark.parametrize("text,expected", [
    # an either-or that does not say a water was reached (an order's words, California 235540); two waters do
    ("CAO issued pursuant to Section 13304 of the California Water Code to clean up and abate, forthwith, the discharge "
     "of manure wastewater to surface waters or property not under your control.", ("not stated", None)),
    ("Manure flowed into the creek or onto the field.", ("not stated", None)),
    ("Manure flowed into Bear Creek or Mud Creek.", ("yes", "Bear Creek")),
    ("Discharge of manure wastewater to surface waters.", ("yes", None)),
    # noun forms of a release: runoff, spillage, an overflow
    ("Production area runoff to Example Creek.", ("yes", "Example Creek")),
    ("Land application runoff to Example Creek and Example River.", ("yes", "Example Creek; Example River")),
    ("Improper land application of manure resulted in runoff to waterbody.", ("yes", None)),
    ("Failure to meet freeboard and spillage of waste to wetland.", ("yes", None)),
    ("Overflow of the front runoff pond into Example Drain.", ("yes", "Example Drain")),
    ("Clean runoff to Example Creek is diverted around the lot.", ("not stated", None)),
    ("The runoff into the creek was stopped by a berm.", ("not stated", None)),
    ("The overflow pipe to Example Creek was capped.", ("not stated", None)),
    ("The overflow event carried a large amount of duckweed into the creek.", ("not stated", None)),
    ("A rain event caused manure to runoff the feedlot into Example Creek.", ("yes", "Example Creek")),
    # a name that goes on to a kind in another case is the whole name
    ("Runoff of manure to ditch to South Fork Example RIver", ("yes", "South Fork Example RIver")),
    ("The runoff goes into my pond, Example Creek that flows into the Example River.", ("yes", "Example Creek")),
    # a bayou, a canal, receiving waters, waters of the United States, a named drain are waters
    ("Discharge of dairy waste into Example Bayou.", ("yes", "Example Bayou")),
    ("Leaky valve discharging wastewater into MID canal.", ("yes", None)),
    ("Wastewater discharged to adjacent freshwater canal.", ("yes", None)),
    ("Discharge of manure to receiving waters as a result of land application.", ("yes", None)),
    ("Discharge of pollutants to a water of the United States without a permit.", ("yes", None)),
    ("Discharge of pollutants to a water of the State in violation of a Basin Plan prohibition.", ("yes", None)),
    ("Discharge of manure to South Example Drain.", ("yes", "South Example Drain")),
    ("Discharge of wastewater into Example Drain 5 and 5B, waters of the United States.", ("yes", "Example Drain")),
    # never a storm drain, a tile drain, a permit's or a rule's discharge
    ("Manure entered the storm drain.", ("not stated", None)),
    ("Manure Entered The Storm Drain Near The Barn.", ("not stated", None)),
    ("Manure entered the Storm Drain.", ("not stated", None)),
    ("The discharge of wastewater to surface waters from cropland is prohibited.", ("not stated", None)),
    ("The facility's discharge to Example Creek is permitted under NPDES.", ("not stated", None)),
    # hedges: unsure, a conditional if, unable to observe
    ("It is about 200 feet to the Example River, but complainant is unsure if pollution reaches the river.",
     ("not stated", None)),
    ("COMPLAINANT WAS UNABLE TO OBSERVE IF WASTE HAS ENTERED POND.", ("not stated", None)),
    ("We discussed the requirements IF the lagoon is leaking to ground water or discharging to surface water.",
     ("not stated", None)),
    ("If manure reaches Example Creek, call the office.", ("not stated", "Example Creek")),
    ("We observed manure entering Example Creek, if not more.", ("yes", "Example Creek")),
    # sediment, soil or mud with no waste named before it is another material; after the waste it is its load
    ("FLOOD IRRIGATES THE LAND AND CAUSES LARGE AMOUNTS OF SEDIMENT FROM THE FIELD TO ENTER AN UNNAMED TRIBUTARY.",
     ("not stated", None)),
    ("Mud washed into Example Creek.", ("not stated", None)),
    ("Manure and mud washed into Example Creek.", ("yes", "Example Creek")),
    ("Sediment and manure entered Example Creek.", ("yes", "Example Creek")),
    # a conduit the waste went on into that impacts or is connected to a named water
    ("Manure went into a roadside ditch and into a culvert that impacts the Example River.", ("yes", "Example River")),
    ("Manure went into a roadside ditch that is connected to the Example River.", ("yes", "Example River")),
    ("Diesel went into a roadside ditch and into a culvert that impacts the Example River.", ("not stated", None)),
    ("The culvert impacts the Example River.", ("not stated", None)),
    # a named water a coordination passes over is reached too
    ("Manure flowed into Mud Creek and Bear Creek.", ("yes", "Mud Creek; Bear Creek")),
])
def test_the_clause_rules_on_the_gaps_met(text, expected):
    assert answer(text) == expected, text


# ---------------------------------------------------------------- who speaks in a complaint register's own texts
@pytest.mark.parametrize("own,case", [
    # a finding in the passive or with no subject in the agency's own texts is the agency's
    (["In response to a complaint an investigation was conducted. A discharge was observed and sampled."], "agency"),
    (["During the investigation, evidence of a discharge of feedlot wastewater from the pond was observed."], "agency"),
    # never one denied, done by another, of a relative clause or of the past
    (["No discharge was observed at the time of the investigation. A neighbor called."], "other"),
    (["A discharge was observed by the neighbor."], "other"),
    (["The investigator mentioned the ditches that run into Example Creek, where discharges were documented in the "
      "past."], None),
    # a staff subject after a preamble of time or place
    (["Upon arrival in the area (17:30) the investigator observed manure had been spilled along County Road 130."],
     "agency"),
    (["Upon investigation of the dairy, investigators found the retention control structure to be overflowing and "
      "entering a nearby creek."], "agency"),
    (["During the investigation, the investigator discovered a discharge from the dairy."], "agency"),
    # staff the agency's texts name: their finding is the agency's, even by a title and a surname
    (["The investigator, Pat Example, contacted Environmental Investigator, Sam Sample. Mr. Sample observed wastewater "
      "flowing into Example Creek."], "agency"),
    (["Pat Example and Sam Sample of the TCEQ Example Region Office investigated. Mr. Example observed wastewater "
      "flowing into Example Creek."], "agency"),
    # a person the texts do not name as staff stays a private person
    (["Mr. Example observed wastewater flowing into Example Creek."], "other"),
    # in capitals, "THE" is no other agency's initials
    (["THE INVESTIGATORS OBSERVED MANURE FLOWING INTO THE CREEK."], "agency"),
])
def test_the_agencys_own_texts_in_a_complaint_register(own, case):
    assert S.who_speaks(own, [], ("TCEQ", "investigator"))[0] == case, own


@pytest.mark.parametrize("account,case", [
    # the party's report names a release, or is the report itself
    (["The operator reported that the tear was to be repaired the day of the investigation."], None),
    (["The consultant for the facility contacted the office and stated the property had been removed."], None),
    (["The operator reported a spill of manure from the lagoon."], "party"),
    (["Pat Example, owner/operator of Example Dairy, called the Region Office to notify the TCEQ of a discharge from an "
      "irrigation line."], "party"),
    # a complaint's content told with words between: the complaint's
    (["A complaint was phoned into the Region Office regarding the pumping of dairy waste into a lake."], "other"),
])
def test_the_party_and_the_complaint_in_a_complaint_register(account, case):
    assert S.who_speaks([], account, ("TCEQ",))[0] == case, account


@pytest.mark.parametrize("text,expected", [
    # a place named for a water is no water reached; a water is
    ("The investigator was returning from traveling west along US Highway 377 to the Example Creek Bridge.",
     ("not stated", None)),
    ("Manure flowed west along the road to Example Creek.", ("yes", "Example Creek")),
    # an animal kept from a water
    ("The creek was fenced off to prohibit the cows from entering the creek.", ("not stated", None)),
    # a milk barn is a place, its wash water the dairy's waste; milk is another material
    ("The retention control structure designed to catch the wash water from the milk barn was overflowing and "
     "entering a nearby creek.", ("yes", None)),
    ("Milk from the tanker entered Example Creek.", ("not stated", None)),
    # a typographic apostrophe denies as a straight one does
    ("He didn’t see any evidence that the material made it to Example Creek.", ("not stated", None)),
    ("Manure didn’t reach Example Creek.", ("no", None)),
])
def test_places_animals_and_apostrophes(text, expected):
    assert answer(text) == expected, text


def test_a_typographic_apostrophe_denies_a_drain_entry():
    assert S.drain_entered([S.normalise_caps("He didn’t see any evidence that the material made it to any storm "
                                             "drain.")]) is None
    assert S.drain_entered([S.normalise_caps("Manure made it to the storm drain.")]) == \
        "Manure made it to the storm drain"


@pytest.mark.parametrize("own,case", [
    # a line that runs is no release; what a report says is no finding
    (["The investigator noted a line running across the road from the pond to the neighbor's field."], None),
    (["This complaint was in regard to the end gun spraying across the fence. Also reported was tail-water run-off "
      "from the field was noted."], "other"),
    # a third-party word that names a place's owner leaves the staff's finding standing
    (["Investigators arrived and observed wastewater flowing from the dairy under the county road and on to an "
      "adjacent landowners property."], "agency"),
])
def test_what_a_finding_needs(own, case):
    assert S.who_speaks(own, [], ("TCEQ", "investigator"))[0] == case, own


# ---------------------------------------------------------------- a finding in the passive: a release beyond the farm
@pytest.mark.parametrize("own,case", [
    # the farm's own application, and a finding the agency's texts deny, are no finding of a release
    (["The wastewater was noted to be flowing south and west from the point of application."], None),
    (["The wastewater was observed flowing across the field. No discharge was observed."], None),
    (["The wastewater was noted to be flowing south and west from the point of application. No conclusive evidence of "
      "a discharge from LMU1 was found."], None),
    (["The wastewater was observed flowing across the field. A complainant called."], "other"),
    # a release beyond it: a discharge, a spill, or the waste off the property, into a ditch, onto a road
    (["A discharge was observed and sampled."], "agency"),
    (["Wastewater was observed flowing off the property into the bar ditch."], "agency"),
    (["Wastewater was observed flowing onto County Road 130."], "agency"),
    (["It was discovered that manure had been spilled from a truck leaving the property."], "agency"),
    (["Wastewater was observed flowing into Example Creek."], "agency"),
    # a denial of a discharge cancels a passive finding of one in the same row
    (["A discharge was observed at the pond. No discharge was observed."], None),
    # "no discharge was occurring" at the time denies nothing found
    (["Evidence of a discharge was noted. No discharge was occurring at the time of the investigation."], "agency"),
])
def test_a_passive_finding_needs_a_release_beyond_the_farms_application(own, case):
    assert S.who_speaks(own, [], ("TCEQ", "investigator"))[0] == case, own


# ---------------------------------------------------------------- Michigan's county drains
@pytest.mark.parametrize("text,expected", [
    ("Discharge to county drain due to failed pipe system.", ("yes", None)),
    ("Fish kill resulting from discharge of milkhouse wastewater to culvert to county drain.", ("yes", None)),
    ("Manure entered the intercounty drain.", ("yes", None)),
    ("Discharge to county drain due to failed pipe system. Farm cleaned up ditch and stopped any further discharge "
     "downstream in Example Drain. Discharge was considered to a waters of the state and not authorized.",
     ("yes", "Example Drain")),
    ("Discharge was considered to a waters of the state and not authorized.", ("yes", None)),
    ("After rain event, the emergency float valve failed to shut off, allowing manure to backflow into the stormwater "
     "discharge and out the line to Example Drain.", ("yes", "Example Drain")),
    # never a county drain's tile, a permit's words or a rule's
    ("Manure entered the county drain tile.", ("not stated", None)),
    ("Discharges to the county drain are not authorized under the permit.", ("not stated", None)),
    ("The permit allowing discharge to Example Creek was renewed.", ("not stated", None)),
    ("Manure did not reach the county drain.", ("no", None)),
])
def test_a_county_drain_is_a_water(text, expected):
    assert answer(text) == expected, text


# ---------------------------------------------------------------- an official's own report, and the constant
@pytest.mark.parametrize("texts,case", [
    (["A motorist called it in. ODOT reported manure spilled into Bear Creek."], "other"),
    (["ODOT reported manure spilled into Bear Creek. A complaint was received from a citizen."], "other"),
    (["No citizen called. ODOT reported manure spilled into Bear Creek."], "official"),
    # an official who found or saw reports what he or she saw, whoever called; one who only visited reports nothing
    (["A motorist called. The deputy found manure flowing into Bear Creek."], "official"),
    (["A citizen reported manure on the street. Sam Example of BES was checking the site out."], "other"),
])
def test_an_official_who_passes_on_a_call_is_that_persons_account(texts, case):
    assert S.who_speaks([], texts, ("DEQ",))[0] == case, texts


@pytest.mark.parametrize("official,texts,case", [
    (True, ["ODOT reported manure spilled into Bear Creek."], "official"),
    (True, ["A citizen called. ODA staff observed manure flowing into Bear Creek."], "official"),
    (True, ["The deputy found manure flowing into the ditch."], "official"),
    (False, ["ODOT reported manure spilled into Bear Creek."], None),
    (False, ["A citizen called. ODA staff observed manure flowing into Bear Creek."], "other"),
    (False, ["The deputy found manure flowing into the ditch."], None),
])
def test_the_official_case_is_one_constant(monkeypatch, official, texts, case):
    monkeypatch.setattr(S, "OFFICIAL_CASE", official)
    assert S.who_speaks([], texts, ("DEQ",))[0] == case, texts


# ---------------------------------------------------------------- an either-or, a conditional, runoff as a noun
@pytest.mark.parametrize("text,expected", [
    # two waters: a water reached
    ("Manure flowed into the river or the creek.", ("yes", None)),
    ("Manure flowed to Bear Creek or a tributary of Bear Creek.", ("yes", "Bear Creek")),
    ("Manure flowed to Bear Creek or its tributaries.", ("yes", "Bear Creek")),
    # a water and land, in either order: not stated
    ("Manure flowed into Bear Creek or onto the field.", ("not stated", "Bear Creek")),
    ("Manure flowed onto the field or into Bear Creek.", ("not stated", "Bear Creek")),
    ("Discharge of manure wastewater to property not under your control or surface waters.", ("not stated", None)),
    # a conditional "if"; never "even if", "as if" or "if not more"
    ("Manure flowed into Bear Creek if not stopped.", ("not stated", "Bear Creek")),
    ("Manure flowed into Bear Creek, even if the farm denies it.", ("yes", "Bear Creek")),
    ("Manure flowed into Bear Creek as if from a pipe.", ("yes", "Bear Creek")),
    ("We observed manure entering Bear Creek, if not more than 500 gallons.", ("yes", "Bear Creek")),
    # "as if" is no condition, and "going to" before a verb is what is to come
    ("Manure is piled beside the creek as if they are going to push it into the creek again.", ("not stated", None)),
    ("Manure is going to flow into Bear Creek.", ("not stated", "Bear Creek")),
    ("Manure was going to Bear Creek.", ("yes", "Bear Creek")),
    ("Manure was going into Bear Creek.", ("yes", "Bear Creek")),
    # runoff as a noun: with a waste or a production area named, never bare, storm water's or a roof's
    ("Stormwater runoff to Bear Creek from the roof.", ("not stated", None)),
    ("Runoff to Bear Creek.", ("not stated", None)),
    ("Roof runoff to Bear Creek from the feedlot barns.", ("not stated", None)),
    ("Feedlot runoff to Bear Creek.", ("yes", "Bear Creek")),
    ("Manure runoff to Bear Creek.", ("yes", "Bear Creek")),
    ("Stormwater runoff to Bear Creek from the feedlot.", ("yes", "Bear Creek")),
    # what a place has as a rule is no record of what it did
    ("The lot has runoff to Bear Creek during storms.", ("not stated", "Bear Creek")),
])
def test_either_or_if_and_runoff(text, expected):
    assert answer(text) == expected, text


# ---------------------------------------------------------------- owners and operators of another place
@pytest.mark.parametrize("texts,case,words", [
    (["Property owner called about manure runoff from the farm next door into her pond."], "other", "owner called"),
    (["The owner called to report manure from the dairy across the road entering Bear Creek."], "other",
     "The owner called"),
    (["The owner reported manure from the neighboring hog farm entering Bear Creek."], "other", "The owner reported"),
    # a plant's operator is no party (and no third-party word: such a call is often what sent the agency's staff out)
    (["The treatment plant operator called to report manure in the creek."], None, None),
    (["The homeowner reported that manure flowed into Bear Creek."], "other", "homeowner"),
    (["The house owner reported that manure flowed into Bear Creek."], "other", "house owner"),
    (["The owner of the adjacent farm reported manure flowed into Bear Creek."], "other", "owner of the adjacent farm"),
    # the owner of the neighbouring dairy who reports its own lagoon's overflow is no third person
    (["The owner of the neighboring dairy called to report its lagoon overflowed into Bear Creek."], None, None),
    # the operation's own owner or operator, its own lagoon or dairy the source, is the party
    (["The owner called to report manure from the lagoon entering Bear Creek."], "party", "The owner called"),
    (["The operator called to report a spill from the dairy."], "party", "The operator called"),
])
def test_an_owner_of_another_place_is_no_party(texts, case, words):
    assert S.who_speaks([], texts, ("DEQ",)) == (case, words), texts
    assert case == "party" or S.party_report(texts) is None


# ---------------------------------------------------------------- staff and the party named in the row
@pytest.mark.parametrize("texts,case", [
    (["Jim Example, TCEQ investigator, arrived. Mr. Example observed wastewater discharging into Bear Creek."], "agency"),
    (["The complaint was investigated by Jim Example, a TCEQ Example Region water quality investigator. Mr. Example "
      "observed wastewater discharging into Bear Creek."], "agency"),
    # a person the row does not name stays a private person; the party the row names finds as the party
    (["Mr. Example observed wastewater discharging into Bear Creek."], "other"),
    (["The dairy is owned and operated by Mr. Jakob 'Jack' Example. Mr. Example observed wastewater discharging into "
      "Bear Creek."], "party"),
    (["Pat Example, the owner, met the investigator. Mr. Example observed wastewater discharging into Bear Creek."],
     "party"),
    (["Pat Example, the neighboring property owner, met the investigator. Mr. Example observed wastewater discharging "
      "into Bear Creek."], "other"),
])
def test_staff_and_the_party_named_in_the_row(texts, case):
    assert S.who_speaks([], texts, ("TCEQ", "investigator"))[0] == case, texts


def test_united_states_is_no_verb_of_speech():
    text = ("Discharge of pollutants to a water of the United States without a National Pollutant Discharge Elimination "
            "Permit.")
    assert not S.relays(text)
    assert S.water_reached_own([], [text])["answer"] == "yes"
    assert S.relays("The neighbor states that manure entered Bear Creek.")


# ---------------------------------------------------------------- names, drains, mud from a lot
@pytest.mark.parametrize("text,expected", [
    # a name after its kind
    ("Manure was discharged into Bayou Example.", ("yes", "Bayou Example")),
    ("Manure flowed into Lake Example near the farm.", ("yes", "Lake Example")),
    ("Manure flowed into Lake Example Creek.", ("yes", "Lake Example Creek")),
    # a name spelt one letter apart from one already taken is left out; a short one is a name of its own
    ("Manure entered Example Creek. Manure ran into Exammple Creek.", ("yes", "Example Creek")),
    ("Manure entered Bear Creek. Manure ran into Beer Creek.", ("yes", "Bear Creek; Beer Creek")),
    # a named drain's tile, line or pipe is a conduit; a generic word is no name
    ("Manure was discharged to the Example Drain tile.", ("not stated", None)),
    ("Wastewater was discharged to the Ag Drain.", ("not stated", None)),
    ("Wastewater was discharged to the Example Drain.", ("yes", "Example Drain")),
    # mud or silt a barnyard, a feedlot, a lot or a pen sends is the waste's load; other sediment is not
    ("Mud from the barnyard ran into Bear Creek.", ("yes", "Bear Creek")),
    ("Silt entered Bear Creek from the feedlot.", ("yes", "Bear Creek")),
    ("Feedlot mud washed into Bear Creek.", ("yes", "Bear Creek")),
    ("Sediment from the construction pad entered Bear Creek.", ("not stated", None)),
    ("Sediment from the corral entered Bear Creek.", ("not stated", None)),
    ("Mud from the field washed into Bear Creek.", ("not stated", None)),
])
def test_names_drains_and_mud_from_a_lot(text, expected):
    assert answer(text) == expected, text


def test_a_name_spelt_one_letter_apart():
    assert S.near_same_name("DANUSER CREEK", "DANEUSER CREEK")
    assert not S.near_same_name("Bear Creek", "Beer Creek")
    assert not S.near_same_name("Example Creek", "Example River")
    assert S.distinct_names(["Example Creek", "Exammple Creek", "Example River"]) == ["Example Creek", "Example River"]


def test_a_non_staff_finder_carries_to_the_next_pronoun():
    text = "Mr. Example observed manure in the ditch. He noted manure entering Example Creek."
    assert [r for _, r in S.relayed_parts(text)] == [True, True]
    assert S.water_reached_own([], [text])["answer"] == "not stated"
    assert S.who_speaks([text], [], ("DEQ",))[0] == "other"
    # the agency's own staff carry nothing
    staff = "DEQ staff observed manure in the ditch. He noted manure entering Example Creek."
    assert [r for _, r in S.relayed_parts(staff)] == [False, False]
    assert S.who_speaks([staff], [], ("DEQ",))[0] == "agency"


# ---------------------------------------------------------------- plain water, a stream's own course, a stop short
@pytest.mark.parametrize("text,expected", [
    # plain water as what moved, no waste named in its part, is no release of waste
    ("Water was still flowing to the stream.", ("not stated", None)),
    ("A small amount of water was discharging from the end of the trench into Example Creek.", ("not stated", None)),
    ("When open, the water from the open sluice gate flows to an unnamed ditch and enters Example Creek near FM 442.",
     ("not stated", None)),
    # water the part ties to the waste, a lot, the operation or its waste system, or words of colour, stays the waste's
    ("When open, manure from the lot flows to an unnamed ditch and enters Example Creek near FM 442.",
     ("yes", "Example Creek")),
    ("Water from the hog barn flowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Waters from the farm flowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Dark water was flowing into Bear Creek.", ("yes", "Bear Creek")),
    ("Water and manure were flowing into Bear Creek.", ("yes", "Bear Creek")),
    ("Water was observed spilling around a tailwater control structure and flowed into Bear Creek.",
     ("yes", "Bear Creek")),
    # "the water" alone is the water already named
    ("The discharged water flowed down gradient into the right-of-way. The water flowed into an unnamed tributary to "
     "Willow Creek.", ("yes", "unnamed tributary to Willow Creek")),
    # a branch's, a tributary's or a ditch's own course is no entry, its subject in the part before it
    ("Mr. Example and the investigator also observed a branch that originates on Mr. Example's property and enters "
     "Kickapoo Creek.", ("not stated", None)),
    ("The investigator observed a branch that enters Kickapoo Creek.", ("not stated", None)),
    ("The tributary flows through the farm and enters Bear Creek.", ("not stated", None)),
    ("The first location sampled was upstream of the complainant's property where a ditch crossing Example's property "
     "enters Example Creek.", ("not stated", None)),
    ("Manure entered a branch that originates on the property and enters Kickapoo Creek.", ("yes", "Kickapoo Creek")),
    ("Manure flowed into the ditch crossing the property and entered Example Creek.", ("yes", "Example Creek")),
    ("Manure did not enter Mud Creek and instead reached Bear Creek.", ("yes", "Bear Creek")),
    # a conduit's course to a named water is rule 5's link
    ("Manure entered the ditch. The investigator followed a ditch that runs along the road and enters Bear Creek.",
     ("yes", "Bear Creek")),
    ("The investigator followed a ditch that runs along the road and enters Bear Creek.", ("not stated", None)),
    # what evaporated or soaked in before it reached a water stopped short of it
    ("Rather, waters from the farm flowed through the open gate into the trench where they evaporated before reaching "
     "the creek.", ("no", None)),
    ("Manure flowed into the trench where it soaked in before reaching the creek.", ("no", None)),
    ("The runoff flowed across a vegetated area before entering the unnamed tributary.", ("yes", None)),
    # a person who followed the flow found where it went only with the waste named before
    ("The investigators went with Mr. Example to the site and followed the flow down to the tributary in question.",
     ("not stated", None)),
    ("Staff followed the manure flow down to Bear Creek.", ("yes", "Bear Creek")),
    # a name that holds the word "Water" keeps its kind ("Water Hole Creek" is a creek): rule 8 with "the creek"
    ("Manure entered Water Hole Creek. Manure did not reach the creek.", ("not stated", None)),
    ("Manure entered Water Hole Creek.", ("yes", "Water Hole Creek")),
    # a fresh water pond is a water; a pond of the waste system is not
    ("Wastewater was observed entering a fresh water pond.", ("yes", None)),
    ("Wastewater was observed entering a freshwater pond.", ("yes", None)),
    ("Manure flowed into the wastewater pond.", ("not stated", None)),
    # the amount unknown is no hedge of the entry; a hedge beside it still is
    ("The amount of wastewater that entered the creek is unknown.", ("yes", None)),
    ("The amount of manure that may have entered the creek is unknown.", ("not stated", None)),
    ("It is unknown whether wastewater entered the creek.", ("not stated", None)),
    # "appeared to have entered" stays a hedge (rule 3)
    ("A path of recently irrigated animal waste was observed leaving the dairy property and appeared to have entered "
     "a creek on an adjacent property.", ("not stated", None)),
])
def test_plain_water_a_streams_course_and_a_stop_short(text, expected):
    assert answer(text) == expected, text


# ---------------------------------------------------------------- whose finding: clean water, an application, a path
@pytest.mark.parametrize("own,case", [
    # roof runoff and clean runoff are no release; with a waste named they are
    (["The investigators determined this pipe was runoff from the roofed area of the freestall barns."], None),
    (["The investigators observed clean water running from the roof gutters into the ditch."], None),
    (["The investigators determined this pipe was runoff from the open lots."], "agency"),
    (["The investigators observed roof runoff mixed with manure discharging from the pipe."], "agency"),
    # a release of plain water is none; of the waste, or with a lot named, it is
    (["Upon arrival at the site, a water discharge was observed from the storm drainage ditch at the sluice gates."],
     None),
    (["Water was observed flowing into the creek."], None),
    (["Upon arrival at the site, a wastewater discharge was observed from the ditch."], "agency"),
    (["Upon arrival at the site, a stormwater discharge from the pens was observed entering the ditch."], "agency"),
    # the farm's own application is no release unless it left the field or reached a water, a ditch or a road
    (["The investigator arrived and observed wastewater flowing from a pivot in LMU 1A. The pivot appeared to "
      "operating properly."], None),
    (["The investigator observed wastewater flowing from a pivot onto County Road 5."], "agency"),
    (["The investigator observed wastewater from the pivot flowing into Bear Creek."], "agency"),
    (["The investigator observed tailwater runoff from the irrigated field."], "agency"),
    (["The investigator observed wastewater flowing from a broken pipe."], "agency"),
    # the agency's inquiry finds; the complainant's place in the possessive is a place
    (["The investigation found tailwater run-off leaving the LMU and running into the yard beside the complainant's "
      "house."], "agency"),
    (["The investigator observed manure flowing onto the complainant's property."], "agency"),
    (["The investigation was conducted on May 5."], None),
    # the waste or a flow found on its way beyond the farm; never what is only near a road
    (["Wastewater was observed standing in pools across the LMU in a trail leading onto a neighbor's property."],
     "agency"),
    (["Evidence of recent flow from the trench into Example Creek was noted."], "agency"),
    (["Wastewater was observed standing in pools across the LMU."], None),
    (["Some slurry was noted too close to the road from when the wagon turned around at the end of the row."], None),
    # a fire department that came to a fire reports no spill; one that came to the spill does
    (["The Example Fire Department arrived at 10:00 am, approximately 20 minutes after the fire was first observed by "
      "the investigator."], None),
    (["The fire department responded to the manure spill on County Road 5."], None),
])
def test_what_a_finding_needs_of_the_release(own, case):
    assert S.who_speaks(own, [], ("TCEQ", "investigator"))[0] == case, own


def test_the_complainant_observes_for_the_complainant():
    assert S.who_speaks(["The complainant observed manure flowing onto the property."], [], ("TCEQ",))[0] == "other"


@pytest.mark.parametrize("text,relayed,own_answer", [
    # a complaint's account goes on into the next sentence until the agency's own voice
    ("The complaint was received at approximately 11:00 stating the facility had run their reel gun all day and night. "
     "Tailwater was leaving the property, entering the complainant's yard, crossing the road and going into a lake. "
     "The investigation found tailwater run-off leaving the LMU and running into the yard beside the complainant's "
     "house. A small pond was approximately 100 yards from the culvert, but the run-off had not entered the pond.",
     [True, True, False, False, False], "no"),
    ("A complaint was received stating manure was in the ditch. Manure was entering Bear Creek at the culvert.",
     [True, True], "not stated"),
    # a complainant's statement, or the staff's telling of a complaint, relays its own sentence only
    ("The complainant reported manure in the ditch. Manure was entering Bear Creek at the culvert.", [True, False],
     "yes"),
    ("Pat explained a complaint was filed about his pig pen. Mr. Example cleans the pen by washing pig waste with a "
     "hose into the creek.", [True, False], "yes"),
    ("The complainant reported manure in the ditch. Staff observed manure entering Bear Creek.", [True, False], "yes"),
    ("The complainant reported manure in the ditch. Manure was observed entering Bear Creek.", [True, False], "yes"),
    ("The complainant reported manure in the ditch.\n\nManure was entering Bear Creek at the culvert.", [True, False],
     "yes"),
    # a caller alone decides nothing (the caller of a spill log is usually the farm or its hauler)
    ("Caller reported manure spilled at the dairy. Manure entered Bear Creek.", [True, False], "yes"),
    # "related to" is no verb of speech: "the following" opens no passage
    ("The following is a timeline of events related to uncontained lots at Example Feeders. A referral for formal "
     "enforcement for a discharge into waters of the state will be initiated.", [False, False], "yes"),
    ("The neighbor related that manure entered Bear Creek.", [True], "not stated"),
])
def test_a_complaints_account_goes_on_until_the_agency_speaks(text, relayed, own_answer):
    assert [r for _, r in S.relayed_parts(text)] == relayed, text
    assert S.water_reached_own([], [text])["answer"] == own_answer, text


def test_the_agencys_finding_survives_the_complaint_told_before_it():
    text = ("The complaint was received at approximately 11:00 stating the facility had run their reel gun all day and "
            "night. Tailwater was leaving the property, entering the complainant's yard, crossing the road and going "
            "into a lake. The investigation found tailwater run-off leaving the LMU and running into the yard beside "
            "the complainant's house.")
    case, words = S.who_speaks([text], [], ("TCEQ", "investigator"))
    assert case == "agency" and words.startswith("The investigation found")
    assert S.water_reached_own([], [text])["answer"] == "not stated"


def test_a_capitals_staff_subject_is_the_agencys():
    assert S.who_speaks(["THE INVESTIGATORS OBSERVED MANURE ENTERING BEAR CREEK."], [], ("TCEQ",))[0] == "agency"


# ---------------------------------------------------------------- a number sign, a partial stop, a waste system's pond
@pytest.mark.parametrize("text,expected", [
    # "No." before a number, "No" before a digit and "#" are a number sign, never a negation
    ("Manure from Lagoon No. 3 overflowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Manure from Lagoon No 3 overflowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Manure from Lagoon No.#3 overflowed into Bear Creek.", ("yes", "Bear Creek")),
    ("The investigator observed wastewater discharging from RCS No. 2 into Bear Creek.", ("yes", "Bear Creek")),
    ("Wastewater from RCS No 2 entered Bear Creek.", ("yes", "Bear Creek")),
    ("Wastewater from Pond #2 overflowed into Bear Creek.", ("yes", "Bear Creek")),
    # a "no" that is a negation stays one
    ("No manure entered Bear Creek.", ("no", None)),
    ("Manure from Lagoon No. 3 did not reach Bear Creek.", ("no", None)),
    ("No manure from RCS No. 1 reached Bear Creek.", ("no", None)),
    # a stop verb denies only the waste it governs in its own clause, never a part of it
    ("The wastewater ran across the pasture, where some of it infiltrated, before entering Bear Creek.",
     ("yes", "Bear Creek")),
    ("The wastewater ran across the pasture, where some of it infiltrated before entering Bear Creek.",
     ("yes", "Bear Creek")),
    ("Most of the wastewater evaporated before reaching the creek.", ("not stated", None)),
    ("Wastewater flowed across the field, most of which evaporated before reaching the creek.", ("yes", None)),
    ("Wastewater flowed into the trench, which evaporated before reaching the creek.", ("no", None)),
    ("The wastewater evaporated before reaching the creek.", ("no", None)),
    ("The wastewater from the pivot soaked into the ground before reaching Bear Creek.", ("no", None)),
    ("Manure flowed into the trench where it soaked in before reaching the creek.", ("no", None)),
    # a pond of the waste system that overflows or discharges releases the waste; a water's own course is no entry
    ("The retention pond overflowed and entered Bear Creek.", ("yes", "Bear Creek")),
    ("The holding pond overflowed and entered Bear Creek.", ("yes", "Bear Creek")),
    ("The settling pond overflowed and discharged into Bear Creek.", ("yes", "Bear Creek")),
    ("The evaporation pond overflowed and entered Bear Creek.", ("yes", "Bear Creek")),
    ("The holding pond overflowed into Bear Creek.", ("yes", "Bear Creek")),
    ("The retention pond discharged into Bear Creek.", ("yes", "Bear Creek")),
    ("The holding pond drains to Bear Creek.", ("not stated", None)),
    ("The facility has a holding pond that drains to Bear Creek.", ("not stated", None)),
    ("The pond overflowed and entered Bear Creek.", ("not stated", None)),
    ("The tributary flows through the farm and enters Bear Creek.", ("not stated", None)),
    ("Manure flowed into the retention pond.", ("not stated", None)),
    # water from a place of the waste system is the waste's; plain water is not
    ("Water was overflowing from the holding pond into Bear Creek.", ("yes", "Bear Creek")),
    ("Water was overflowing from the retention pond into Bear Creek.", ("yes", "Bear Creek")),
    ("Water from the playa lake was discharging into Bear Creek.", ("yes", "Bear Creek")),
    ("Water was flowing out of the pit into Bear Creek.", ("yes", "Bear Creek")),
    ("Water from the milking parlor ran into Bear Creek.", ("yes", "Bear Creek")),
    ("Water from the freestall flowed into Bear Creek.", ("yes", "Bear Creek")),
    ("Water from the gravel pit flowed into Bear Creek.", ("not stated", None)),
    ("Water was flowing into Bear Creek.", ("not stated", None)),
])
def test_a_number_sign_a_partial_stop_and_the_waste_systems_ponds(text, expected):
    assert answer(text) == expected, text


def test_a_number_sign_is_no_negation():
    for t in ("RCS No. 1", "Lagoon No 3", "Pond No.#2", "Pond #2"):
        assert not S.NEGATION.search(t) and not S.NEGATION_W.search(t), t
    for t in ("No manure entered the creek", "There was no discharge", "Answer: No"):
        assert S.NEGATION.search(t) and S.NEGATION_W.search(t), t


@pytest.mark.parametrize("own,case", [
    # the agency's finding of a discharge from a numbered structure
    (["During the investigation, evidence of a discharge of feedlot wastewater and storm water from the order buying "
      "pond (Retention Control Structure, RCS No. 1) and the hospital pond (RCS No. 2) was observed."], "agency"),
    (["The investigator observed wastewater discharging from RCS No. 2 into Bear Creek."], "agency"),
    (["The investigator observed that no discharge from RCS No. 1 was occurring."], None),
    # a flow found on its way beyond the farm is the waste's only from a source of the waste system
    (["Clean water flow from the roof gutters into the ditch was observed."], None),
    (["Evidence of flow from the culvert onto the road was noted."], None),
    (["Water flow into the creek was observed."], None),
    (["Roof runoff was observed flowing into the ditch."], None),
    (["The investigators observed roof runoff flowing into the ditch."], None),
    (["Evidence of recent flow from the trench into Example Creek was noted."], "agency"),
    (["Evidence of flow from the pens onto the road was noted."], "agency"),
    (["Flow from the lagoon into the creek was observed."], "agency"),
    (["Roof runoff mixed with manure was observed flowing into the ditch."], "agency"),
])
def test_a_number_sign_and_a_flow_in_a_finding(own, case):
    assert S.who_speaks(own, [], ("TCEQ", "investigator"))[0] == case, own


@pytest.mark.parametrize("text,relayed,own_answer", [
    # "related to" a person who hears what follows is speech
    ("The neighbor related to staff that manure entered Bear Creek.", [True], "not stated"),
    ("Mr. Example related to the investigator that manure had entered Bear Creek.", [True], "not stated"),
    ("The owner related to the investigator that manure overflowed into Bear Creek.", [True], "not stated"),
    ("The caller related to DNR that manure entered Bear Creek.", [True], "not stated"),
    # "related to" anything else names a subject or a cause
    ("The following is a timeline of events related to uncontained lots at Example Feeders. A referral for formal "
     "enforcement for a discharge into waters of the state will be initiated.", [False, False], "yes"),
    ("The violations related to the lagoon that overflowed into Bear Creek were cited.", [False], "yes"),
])
def test_related_to_a_person_is_speech(text, relayed, own_answer):
    assert [r for _, r in S.relayed_parts(text)] == relayed, text
    assert S.water_reached_own([], [text])["answer"] == own_answer, text


def test_the_neighbors_account_related_to_staff_is_the_neighbors():
    assert S.who_speaks(["The neighbor related to staff that manure entered Bear Creek."], [], ("TCEQ",))[0] == "other"


# ---------------------------------------------------------------- an official on scene reports nothing
@pytest.mark.parametrize("texts,case,words", [
    # an official on scene, responding or arriving beside a caller's account: the caller's
    (["CALLER STATED A TRACTOR TRAILER ROLLED OVER AND RELEASED CHICKEN WASTE ONTO THE ROADWAY.",
      "POLICE AND FIRE WERE ONSCENE."], None, None),
    (["POLICE AND FIRE WERE ONSCENE."], None, None),
    (["The deputy responded to the scene of the manure spill."], None, None),
    (["Police were on scene and a caller reported manure on the road."], None, None),
    (["The deputy arrived. Manure was in the ditch."], None, None),
    # an official as the subject of a report or a finding of the release
    (["THE FIRE DEPARTMENT REPORTED MANURE IN THE DITCH."], "official", "FIRE DEPARTMENT REPORTED"),
    (["Fire personnel observed manure entering the creek."], "official", "Fire personnel observed"),
    (["The deputy reported manure on the road."], "official", "deputy reported"),
    (["The deputy arrived and found manure flowing into the ditch."], "official", "deputy arrived and found"),
    (["The deputy arrived on scene and observed manure entering the creek."], "official",
     "deputy arrived on scene and observed"),
    (["The deputy arrived and found no manure in the ditch."], None, None),
    # the official the sentence before is about is the "he" or "she" who finds in the next
    (["A citizen reported a trail of spilled liquid that smelled like manure. As of 15:00, Sam Example of BES was "
      "checking the site out. He found that the material left a stain for about two blocks."], "official",
     "Sam Example of BES ... He found"),
    (["The deputy arrived on scene. He observed manure flowing into the ditch."], "official", "deputy ... He observed"),
    (["As of 15:00, Sam Example of BES was checking the site out. He did not find manure in the ditch."], None, None),
    (["The deputy arrived on scene. She said a neighbor saw manure in the ditch."], "other", "neighbor"),
    (["The neighbor said the deputy arrived. He found manure in the ditch."], "other", "neighbor"),
    # initials are a whole word: "OF THE SPILL" names no agency
    (["the description of the incident: EXAMPLE TRIBE WAS NOTIFIED OF THE SPILL AND CONFIRMED THAT MANURE HAD MADE IT "
      "TO THE SEDIMENT POND."], None, None),
])
def test_an_official_on_scene_reports_nothing(texts, case, words):
    got = S.who_speaks([], texts, ("DEQ",))
    assert got[0] == case, texts
    if words:
        assert got[1] == words, texts
