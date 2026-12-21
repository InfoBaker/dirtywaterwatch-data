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
