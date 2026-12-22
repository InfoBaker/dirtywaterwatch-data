"""The shared sentence cut of the farm readers (ingest/ia_dnr_focomp_spills.py, clauses): a full stop after an
abbreviation joins the words after it only where the abbreviation plainly belongs to them; anywhere else it ends the
sentence, so a negation is never carried into the next sentence. Run from pipeline/: python -m pytest
tests/test_farm_clauses.py -q"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ia_dnr_focomp_spills as S  # noqa: E402


def test_a_title_before_a_name_keeps_the_sentence_and_its_water():
    t = "Manure from Mr. Jones' farm entered Bear Creek."
    assert S.clauses(t) == ["Manure from Mr. Jones' farm entered Bear Creek"]
    w = S.water_reached([], [t])
    assert (w["answer"], w["waterbody_text"]) == ("yes", "Bear Creek")


def test_a_saint_in_a_water_name_keeps_the_denial_whole():
    w = S.water_reached([], ["No manure reached St. Mary's Creek."])
    assert w["answer"] == "no" and w["words"] == "No manure reached St. Mary's Creek"


@pytest.mark.parametrize("text, cut", [
    ("Mrs. Smith and Ms. Lee called. Manure entered the ditch.", 2),
    ("Dr. Hall called. Manure entered the ditch.", 2),
    ("The spill was on Hwy. 63 near Co. Rd. 12. Manure entered the ditch.", 3),      # "Co." before "Rd." cuts
    ("Example Farms Inc. Jr. and Sr. staff responded. Manure entered the ditch.", 3),  # "Inc." before "Jr." cuts
    ("An est. 500 gallons, approx. half of the load, spilled. Manure entered the ditch.", 2),
    ("Lagoon No. 2 overflowed. Manure entered the ditch.", 2),
    ("J. Smith called. Manure entered the ditch.", 2),
    ("U.S. 30 east of town. Manure entered the ditch.", 3),     # "U.S." is none of the joins: it cuts
    ("The answer was no. Manure entered the ditch.", 2),
    ("MR. JONES CALLED. MANURE ENTERED THE DITCH.", 2),
])
def test_abbreviations_cut_as_the_joins_say(text, cut):
    assert len(S.clauses(text)) == cut, S.clauses(text)


def test_a_full_stop_at_a_line_end_still_cuts():
    assert S.clauses("Called by Mr.\nManure entered the ditch.") == ["Called by Mr", "Manure entered the ditch"]


def test_a_text_in_capitals_and_its_reading_copy_cut_alike():
    t = "MANURE FROM MR. JONES' FARM ENTERED BEAR CREEK. NO OTHER WATERS IMPACTED."
    assert len(S.clauses(S.normalise_caps(t))) == len(S.clauses(t)) == 2
    w = S.water_reached([], [t])
    assert w["answer"] == "yes" and w["words"] == "MANURE FROM MR. JONES' FARM ENTERED BEAR CREEK"


# ---------------------------------------------------------------- each join, and the same words where it cuts

@pytest.mark.parametrize("text, joined", [
    # a title before a capitalised name joins; before a lower-case word or a digit it cuts
    ("Dr. Smith reported manure in the creek.", ["Dr. Smith reported manure in the creek"]),
    ("Mrs. Lee and Ms. Hall called.", ["Mrs. Lee and Ms. Hall called"]),
    ("The call came from the Dr. manure entered the creek.", ["The call came from the Dr", "manure entered the creek"]),
    # "St." as Saint: before a capitalised name and not after a capitalised word or a number
    ("Manure reached St. Mary's Creek.", ["Manure reached St. Mary's Creek"]),
    ("St. Joseph's farm reported manure.", ["St. Joseph's farm reported manure"]),
    # "St." after a capitalised word or a number is Street and ends the sentence
    ("No water was impacted on Main St. Manure entered Bear Creek.",
     ["No water was impacted on Main St", "Manure entered Bear Creek"]),
    ("The spill was at 100 5th St. No water was impacted.", ["The spill was at 100 5th St", "No water was impacted"]),
    # "No." before a digit joins; before a word it ends the sentence
    ("Lagoon No. 2 overflowed.", ["Lagoon No. 2 overflowed"]),
    ("The answer was No. Manure entered the ditch.", ["The answer was No", "Manure entered the ditch"]),
    # "approx." and "est." before a digit or a lower-case word join; before a capitalised word they cut
    ("An est. 500 gallons spilled, approx. half of the load.", ["An est. 500 gallons spilled, approx. half of the load"]),
    ("The volume was approx. Manure entered the ditch.", ["The volume was approx", "Manure entered the ditch"]),
    # a single capital initial before a capitalised surname joins, unless the surname's word opens a clause of its own
    ("J. Smith reported manure in the ditch.", ["J. Smith reported manure in the ditch"]),
    ("The spill was reported by J. Smith of Ames.", ["The spill was reported by J. Smith of Ames"]),
    ("The spill was reported by J. Manure entered the creek.",
     ["The spill was reported by J", "Manure entered the creek"]),
    # "Rd.", "Ave.", "Hwy.", "Co.", "Inc.", "Jr.", "Sr." join before a lower-case word or a digit, cut before a capital
    ("Manure spilled on Hwy. 20 near the creek.", ["Manure spilled on Hwy. 20 near the creek"]),
    ("The barn of Smith Farms Inc. of Ames overflowed.", ["The barn of Smith Farms Inc. of Ames overflowed"]),
    ("The barn is owned by Smith Farms Inc. No water was impacted.",
     ["The barn is owned by Smith Farms Inc", "No water was impacted"]),
    ("Manure spilled on Oak Ave. No water was impacted.", ["Manure spilled on Oak Ave", "No water was impacted"]),
])
def test_each_join_and_its_cut(text, joined):
    assert S.clauses(text) == joined


def test_a_denial_before_a_street_is_not_carried_into_the_next_sentence():
    # the entry is read in a sentence of its own: never "no"; beside the plain "No water was impacted" the shared rule
    # makes it not stated, with Bear Creek named
    w = S.water_reached([], ["No water was impacted on Main St. Manure entered Bear Creek."])
    assert w["answer"] == "not stated" and w["waterbody_text"] == "Bear Creek"
    w = S.water_reached([], ["The spill was on Main St. Manure entered Bear Creek."])
    assert (w["answer"], w["waterbody_text"], w["words"]) == ("yes", "Bear Creek", "Manure entered Bear Creek")


def test_a_denial_after_a_company_name_is_a_sentence_of_its_own():
    w = S.water_reached([], ["The barn is owned by Smith Farms Inc. No water was impacted."])
    assert (w["answer"], w["words"]) == ("no", "No water was impacted")
    w = S.water_reached([], ["No water was impacted near Smith Farms Inc. Manure entered Bear Creek."])
    assert w["answer"] != "no" and w["waterbody_text"] == "Bear Creek"


def test_an_initial_that_ends_a_clause_cuts_before_the_entry():
    w = S.water_reached([], ["No water was reported by J. Manure entered the creek."])
    assert w["answer"] != "no" and "Manure entered the creek" in (w.get("words") or w.get("hedged_words") or "")


def test_a_text_in_capitals_is_cut_as_written_and_its_reading_copy_alike():
    # in capitals every word is capitalised: "ST." after a word is Street, "INC." before a word ends the sentence
    for t, n in (("NO WATER WAS IMPACTED ON MAIN ST. MANURE ENTERED BEAR CREEK.", 2),
                 ("OWNED BY SMITH FARMS INC. NO WATER WAS IMPACTED.", 2),
                 ("NO WATER WAS IMPACTED ON COUNTY RD. MANURE ENTERED BEAR CREEK.", 2),
                 ("SPILL ON HWY. 20 NEAR THE CREEK.", 1),
                 ("MR. JONES CALLED. MANURE ENTERED THE DITCH.", 2)):
        copy = S.normalise_caps(t)
        assert copy != t and len(S.clauses(t)) == len(S.clauses(copy)) == n, (S.clauses(t), S.clauses(copy))
    w = S.water_reached([], ["NO WATER WAS IMPACTED ON COUNTY RD. MANURE ENTERED BEAR CREEK."])
    assert w["answer"] != "no" and w["waterbody_text"] == "BEAR CREEK"


@pytest.mark.parametrize("text, joined", [
    # "Dr." is the title before a capitalised name and not after a capitalised word or a number
    ("Dr. Smith reported that manure entered the creek.", ["Dr. Smith reported that manure entered the creek"]),
    ("Manure was reported by Dr. Smith of Ames.", ["Manure was reported by Dr. Smith of Ames"]),
    # after a capitalised word or a number it is Drive and may end the sentence
    ("No water was impacted near Oak Dr. Manure entered Bear Creek.",
     ["No water was impacted near Oak Dr", "Manure entered Bear Creek"]),
    ("The spill was at 12 Mill Dr. No water bodies impacted.", ["The spill was at 12 Mill Dr", "No water bodies impacted"]),
])
def test_doctor_or_drive(text, joined):
    assert S.clauses(text) == joined


def test_a_denial_before_a_drive_is_not_carried_into_the_entry():
    w = S.water_reached([], ["No water was impacted near Oak Dr. Manure entered Bear Creek."])
    assert w["answer"] != "no" and w["waterbody_text"] == "Bear Creek"
    w = S.water_reached([], ["at 12 Mill Dr. No water bodies impacted."])
    assert (w["answer"], w["words"]) == ("no", "No water bodies impacted")
    w = S.water_reached([], ["Dr. Smith reported that manure entered the creek."])
    assert w["answer"] == "yes"


# ---------------------------------------------------------------- a water said harmed (the affirmative forms)

VA_324717 = ("- at the bridge on Dairy View Road\n- BRRO WQM investigated while sampling in area\n- river heavily "
             "impacted, dead fish observed from bridge\n- PREP responded, traced discharge to farm ditch\n- PREP returning "
             "Wednesday, 8/5, to observe satellite lagoon")


def test_virginia_deqs_follow_up_on_324717_is_a_yes_in_its_own_words():
    """Virginia DEQ's own follow-up on report 324717 (a dairy's manure, a fish kill on the Banister River): "river
    heavily impacted, dead fish observed from bridge". The record said "not stated"."""
    w = S.water_reached([], [VA_324717])
    assert w["answer"] == "yes" and w["words"] == "- river heavily impacted, dead fish observed from bridge"


@pytest.mark.parametrize("text", [
    "river heavily impacted, dead fish observed from bridge",
    "Bear Creek heavily impacted.",
    "Bear Creek was heavily impacted.",
    "The creek was badly affected by the manure.",
    "Bear Creek contaminated with manure.",
    "The stream polluted by manure runoff.",
    "Bear Creek was polluted.",
    "The pond severely affected and fish dead.",
])
def test_a_water_said_impacted_affected_contaminated_or_polluted_is_a_yes(text):
    assert S.water_reached([], [text])["answer"] == "yes"


@pytest.mark.parametrize("text", [
    "river possibly impacted",                          # a hedge
    "The creek may have been impacted.",
    "Unclear whether the creek was impacted.",
    "The creek was reportedly impacted.",               # hearsay
    "river allegedly polluted",
    "Bear Creek presumably affected.",
    "The field was heavily impacted.",                  # not a water
    "The ditch heavily impacted.",
    "The area was contaminated with manure.",
    "The river impacted the lake.",                     # a water as the subject of an active verb
    "river not impacted",                               # negated
    "Diesel contaminated Bear Creek.",                  # another material
])
def test_hedges_hearsay_things_that_are_not_waters_and_negations_are_never_a_yes(text):
    assert S.water_reached([], [text])["answer"] != "yes"


def test_the_denials_keep_their_reading_of_reportedly():
    # "No intakes or other waters of the state were reportedly impacted" stays the denial it was
    assert S.water_reached([], ["No waterbodies or other waters of the state were reportedly impacted."])["answer"] == "no"


@pytest.mark.parametrize("text, answer", [
    # North Carolina DEQ on B&L Farms (July 16, 2020): a yes in its own words
    ("DWR staff inspected B&L Farms, collected water samples and determined the lagoon failure resulted in wastewater "
     "and solids/sludge spreading from the lagoon into farms, wetlands, and into an unnamed tributary in the Cape Fear "
     "River Basin.", "yes"),
    ("Manure spread into Bear Creek.", "yes"),
    ("Manure was spread on the field.", "not stated"),        # land application names no water
    ("Manure was spread near Bear Creek.", "not stated"),     # near a water is not into it
    ("Manure did not spread into Bear Creek.", "not stated"),
])
def test_waste_spreading_into_a_water_is_an_entry(text, answer):
    assert S.water_reached([], [text])["answer"] == answer


@pytest.mark.parametrize("text, answer", [
    # the water must be the clause's subject, never a word inside a name or something near a water
    ("Soil near the creek heavily impacted.", "not stated"),
    ("The company Millcreek affected.", "not stated"),
    # a condition, an attribution, a field label with its own answer, a question, a purpose, a withdrawal
    ("If the creek heavily impacted, call DEQ.", "not stated"),
    ("The caller said the creek heavily impacted.", "not stated"),
    ("Creek impacted: No.", "not stated"),
    ("The creek heavily impacted, or only the soil?", "not stated"),
    ("To keep the creek protected, the creek contaminated soil was removed.", "not stated"),
    ("The creek heavily impacted, but this was not confirmed.", "not stated"),
    ("The creek heavily impacted. This was not confirmed.", "not stated"),
    # a place or time word after the participle still makes an entry
    ("The creek contaminated downstream.", "yes"),
    ("Bear Creek polluted for two miles.", "yes"),
    ("Creek impacted: Yes.", "yes"),
    # the plain denials of the same forms
    ("The pond was not polluted.", "no"),
    ("the creek was not impacted", "no"),
    ("Bear Creek not contaminated.", "no"),
    ("Soil near the creek was not polluted.", "not stated"),       # the soil's, not the creek's
    # a denial and an entry of the same water disagree: not stated, as the denial forms already rule
    ("Bear Creek was not polluted. Manure entered Bear Creek.", "not stated"),
])
def test_a_water_said_harmed_or_not_harmed_in_both_directions(text, answer):
    assert S.water_reached([], [text])["answer"] == answer


@pytest.mark.parametrize("text, answer", [
    ("Soil near the creek was impacted.", "not stated"),
    ("Soil near the creek was affected.", "not stated"),
    ("Soil near the creek was contaminated.", "not stated"),
    ("Soil near the creek was polluted.", "not stated"),
    ("Bear Creek was impacted.", "yes"),
    # a withdrawal belongs to the sentence it follows
    ("The creek was polluted. This was not confirmed. The creek was polluted.", "yes"),
    ("The creek was polluted. This was not confirmed.", "not stated"),
])
def test_the_subject_rule_holds_for_every_verb_with_its_auxiliary_and_a_withdrawal_by_position(text, answer):
    assert S.water_reached([], [text])["answer"] == answer
