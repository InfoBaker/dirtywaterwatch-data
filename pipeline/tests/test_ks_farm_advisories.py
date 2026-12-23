"""Kansas: KDHE's stream advisories after a feeding-operation release (ingest/ks_kdhe_stream_advisories.py). The cause
rule in both directions on the saved feed items and on KDHE's own wordings, the second category (raw._also_categories
["farm"]) through the status build, the facts kept as written, and saved records made again at the next run.
Synthetic feeds, shaped on the real ones. No network."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

import pytest

import json

from ingest import ks_kdhe_stream_advisories as A
from tests.test_ingest_ks import FIX, _feed, _mo_ks_build

AT = "2026-11-14T18:00:00Z"


# ---------------------------------------------------------------- the cause rule

@pytest.mark.parametrize("text, cause", [
    # KDHE's wordings after feeding-operation releases
    ("KDHE has issued a stream advisory for McIntyre Creek after a wastewater discharge from a confined feeding "
     "facility.", "livestock waste"),
    ("a wastewater discharge from a confined animal feeding facility", "livestock waste"),
    ("water contamination from a confined animal feeding facility", "livestock waste"),
    ("for E. coli after rain over feedlots", "livestock waste"),
    ("Feedlot contamination leads to fish kill, Nemaha River stream advisory issued", "livestock waste"),
    ("a release from a CAFO", "livestock waste"),
    ("runoff from a feed yard", "livestock waste"),
    ("a discharge from a dairy", "livestock waste"),
    ("a release from a hog operation", "livestock waste"),
    ("a release from a swine farm", "livestock waste"),
    ("a release from a cattle operation", "livestock waste"),
    ("a release from a poultry operation", "livestock waste"),
    ("manure entered the creek", "livestock waste"),
    ("after a livestock waste discharge", "livestock waste"),
    ("animal waste reached the river", "livestock waste"),
    # the counter-examples stay as they were
    ("after sewage from the City of Joplin entered Shoal Creek", "sewage"),
    ("after a ruptured sewer pipe discharged wastewater", "sewage"),
    ("wastewater from a lagoon at the Kansas Turnpike service area", "sewage"),
    ("a discharge from the Lyons Creek wastewater treatment plant", "sewage"),
    ("a bypass at the city's treatment plant", "sewage"),
    ("an overflow from the district's collection system", "sewage"),
    ("KDHE has issued a stream advisory for Example Creek.", "not stated"),
    # the word wastewater alone decides nothing
    ("after 100,000 gallons of wastewater were discharged", "not stated"),
    ("Wastewater.", "not stated"),
])
def test_the_cause_rule_reads_feeding_operations_as_livestock_waste_and_wastewater_alone_as_nothing(text, cause):
    assert A.cause_of(text) == cause


@pytest.mark.parametrize("text, cause, facility", [
    # "confined feeding" and "confined animal feeding" before any word, or none, name a feeding operation
    ("a discharge at a confined feeding site", "livestock waste", "a confined feeding site"),
    ("runoff from a confined animal feeding area", "livestock waste", "a confined animal feeding area"),
    ("a release from a confined animal feeding lot", "livestock waste", "a confined animal feeding lot"),
    ("runoff from an animal feeding area reached the creek", "livestock waste", "an animal feeding area"),
    ("KDHE traced the bacteria to confined feeding in the watershed.", "livestock waste", None),
    ("a wastewater discharge from a CAFO", "livestock waste", "a CAFO"),
    # a city's or a plant's wastewater stays sewage, and the word feeding alone names nothing
    ("a discharge from the City of Lyons wastewater treatment plant", "sewage", None),
    ("an overflow at the city's wastewater lagoon near a confined feeding site", "sewage", None),
    ("a release of wastewater after a feeding pump failed", "not stated", None),
    ("the fish feeding area of the lake", "not stated", None)])
def test_confined_feeding_before_any_word_is_a_feeding_operation_and_a_city_plant_stays_sewage(text, cause, facility):
    assert A.cause_of(text) == cause
    raw = {}
    A.set_cause(raw, text)
    assert raw.get("_also_categories") == (["farm"] if cause == "livestock waste" else None)
    assert raw.get("facility_as_written") == facility


def test_sewage_named_beside_a_feeding_operation_stays_sewage():
    assert A.cause_of("sewage from the city's plant and runoff from a feedlot") == "sewage"


def test_the_saved_feed_items_keep_their_causes_and_only_the_livestock_one_is_also_farm():
    recs, _ = A.run((FIX / "kdhe_feed.xml").read_bytes(), [], AT)
    by = {r["source_record_id"]: r for r in recs}
    assert {k: r["raw"]["cause"] for k, r in by.items()} == {
        "9101-examplecreek": "sewage", "9101-sampleriver": "sewage", "9104-manurecreek": "livestock waste"}
    assert by["9104-manurecreek"]["raw"]["_also_categories"] == ["farm"]
    assert "_also_categories" not in by["9101-examplecreek"]["raw"]
    assert by["9104-manurecreek"]["event_type"] == "beach_advisory"


# ---------------------------------------------------------------- the record and its facts

MCINTYRE = ("Stream Advisory Issued for McIntyre Creek in Pottawatomie County", "2205", "Wed, 07 Oct 2026 15:00:00 -0500",
            "KDHE has issued a stream advisory for McIntyre Creek after a wastewater discharge from a confined feeding "
            "facility.")
NEMAHA = ("Stream Advisory Issued for South Fork Nemaha River in Nemaha County", "1500", "Thu, 13 Jul 2023 15:00:00 -0500",
          "KDHE issued a stream advisory after water contamination from a confined animal feeding facility caused a fish "
          "kill; an estimated 50,000 gallons reached the river.")


def test_a_feeding_operation_advisory_stays_kdhes_advisory_and_is_also_farm_waste():
    lift = ("Stream Advisory Rescinded for McIntyre Creek in Pottawatomie County", "2230",
            "Thu, 29 Oct 2026 12:27:00 -0500", "KDHE has rescinded its stream advisory for McIntyre Creek.")
    recs, _ = A.run(_feed(MCINTYRE, lift), [], "2026-10-29T20:00:00Z")
    assert len(recs) == 1
    r = recs[0]
    assert r["event_type"] == "beach_advisory" and r["status"] == "advisory_lifted"
    assert r["started_at"] == "2026-10-07T15:00:00-05:00" and r["ended_at"] == "2026-10-29T12:27:00-05:00"
    assert r["raw"]["cause"] == "livestock waste" and r["raw"]["_also_categories"] == ["farm"]
    assert r["raw"]["facility_as_written"] == "a confined feeding facility"
    assert "quantity_as_written" not in r["raw"] and "fish_kill" not in r["raw"]
    # KDHE's description advises nothing: the advice is empty, never a sentence of this site's
    assert r["advice_text"] is None


def test_the_operation_the_volume_and_a_fish_kill_are_kept_as_written():
    recs, _ = A.run(_feed(NEMAHA), [], "2023-07-13T21:00:00Z")
    raw = recs[0]["raw"]
    assert raw["facility_as_written"] == "a confined animal feeding facility"
    assert raw["quantity_as_written"] == "an estimated 50,000 gallons" and raw["fish_kill"] is True


def test_a_hand_row_reads_its_facts_from_kdhes_words_never_from_the_note():
    url = "https://www.kdhe.ks.gov/m/NewsFlash/Home/Detail/2004"
    row = {"release": "2004", "url": "https://www.kdhe.ks.gov/CivicAlerts.aspx?aid=2004", "title": None,
           "advice": None, "excerpts": [{"text": "The source of the elevated bacteria is due to an intense precipitation "
                                                 "event over confined feeding facilities in the watershed.", "url": url}],
           "published": "2026-06-25", "entered": "2026-11-15", "entered_from": "the release",
           "county": "Scott County", "waters": ["Ladder Creek", "Scott Lake"], "cause": "livestock waste",
           "note": "Summary: for E. coli after rain over feedlots"}
    recs, _ = A.run(_feed(), [], AT, [row])
    assert len(recs) == 2
    for r in recs:
        assert r["raw"]["_also_categories"] == ["farm"]
        assert r["raw"]["facility_as_written"] == "confined feeding facilities"      # KDHE's words, not "feedlots"
        assert r["advice_text"] is None and r["raw"]["source_excerpts"] == row["excerpts"]


def test_the_real_hand_rows_quote_only_kdhes_words_with_their_address():
    """The live records printed "KDHE stream advisory for Scott Lake in Scott County after a livestock waste discharge:
    avoid contact ..." in quotation marks as KDHE's advice; KDHE wrote no such sentence. Every hand row's quoted field
    is KDHE's words with the address it was read at, and the advice is empty where KDHE's advice was not read."""
    rows = A.hand_rows()
    for row in rows:
        A.hand_quotes(row)
        for k in A.QUOTED:
            v = row.get(k)
            for q in (v if isinstance(v, list) else [v] if v else []):
                assert q["url"].startswith("https://www.kdhe.ks.gov/") and q["text"].strip()
    recs, _ = A.run(_feed(), [], AT, rows)
    by = {r["source_record_id"]: r for r in recs}
    for rid in ("2004-laddercreek", "2004-scottlake"):
        r = by[rid]
        assert r["advice_text"] is None
        assert "livestock waste discharge" not in json.dumps(r)
        assert r["raw"]["facility_as_written"] == "confined feeding facilities"
        assert r["raw"]["reported_at_precision"] == r["raw"]["published_at_precision"] == "day"
        assert r["reported_at"] == r["published_at"] == r["started_at"] == "2026-06-25"
        assert r["raw"]["source_excerpts"][0]["url"] == "https://www.kdhe.ks.gov/m/NewsFlash/Home/Detail/2004"


@pytest.mark.parametrize("bad", [
    {"advice": "Avoid contact with the water."},                                   # a bare string: no address
    {"advice": {"text": "Avoid contact with the water."}},                         # no address
    {"title": {"text": "Stream Advisory Issued", "url": "kdhe"}},                  # not an address
    {"excerpts": [{"text": "", "url": "https://www.kdhe.ks.gov/x"}]},              # empty words
    {"excerpts": {"text": "words", "url": "https://www.kdhe.ks.gov/x"}},           # not a list
])
def test_a_hand_row_with_a_quoted_field_and_no_address_is_refused(bad):
    row = {"release": "9", "url": "https://www.kdhe.ks.gov/CivicAlerts.aspx?aid=9", "published": "2026-06-25",
           "entered": "2026-12-22", "county": "Scott County", "waters": ["Example Creek"], **bad}
    with pytest.raises(ValueError):
        A.hand_records(row)


@pytest.mark.parametrize("desc, advice", [
    ("KDHE has issued a stream advisory for McIntyre Creek after a wastewater discharge from a confined feeding "
     "facility.", None),
    ("KDHE has issued a stream advisory for Example Creek. The public should avoid contact with the water. Pets "
     "should not drink it.", "The public should avoid contact with the water. Pets should not drink it."),
    ("KDHE recommends no swimming in Example Lake until further notice.",
     "KDHE recommends no swimming in Example Lake until further notice."),
    ("KDHE will lift the advisory once follow-up testing confirms the water is safe for recreational contact.", None),
])
def test_the_advice_is_kdhes_own_sentences_letter_for_letter_or_nothing(desc, advice):
    assert A.advice_in(desc) == advice


def test_the_real_hand_file_row_is_also_farm_waste():
    recs, _ = A.run(_feed(), [], AT, A.hand_rows())
    assert recs and all(r["raw"]["_also_categories"] == ["farm"] for r in recs)


def test_a_release_reworded_without_the_operation_drops_the_second_category():
    first, _ = A.run(_feed(MCINTYRE), [], "2026-10-07T21:00:00Z")
    reworded = MCINTYRE[:3] + ("KDHE has issued a stream advisory for McIntyre Creek after a sewage discharge.",)
    again, _ = A.run(_feed(reworded), first, "2026-10-08T21:00:00Z")
    raw = again[0]["raw"]
    assert raw["cause"] == "sewage" and "_also_categories" not in raw and "facility_as_written" not in raw


def test_a_record_saved_under_the_old_rule_is_made_again_from_its_saved_text_at_the_next_run():
    first, _ = A.run(_feed(MCINTYRE), [], "2026-10-07T21:00:00Z")
    old = copy.deepcopy(first)
    raw = old[0]["raw"]
    for k in A.FARM_FACTS:
        raw.pop(k, None)
    raw["cause"] = "sewage"                                     # the class the earlier rule gave it (wastewater)
    old[0]["advice_text"] = ("KDHE stream advisory for McIntyre Creek in Pottawatomie County after a sewage or "
                             "wastewater discharge: avoid contact with the water until KDHE rescinds it.")
    later, _ = A.run(_feed(), old, "2026-11-20T18:00:00Z")      # the feed no longer holds the release
    r = later[0]
    assert r["raw"]["cause"] == "livestock waste" and r["raw"]["_also_categories"] == ["farm"]
    assert r["advice_text"] is None                             # the built sentence is gone at the next run
    assert r["started_at"] == first[0]["started_at"] and r["status"] == "advisory_active"


# ---------------------------------------------------------------- through the status build

def _lake(slug, name, x0):
    ring = [[x0, 38.6], [x0 + .01, 38.6], [x0 + .01, 38.61], [x0, 38.61], [x0, 38.6]]
    return slug, {"slug": slug, "name": name, "kind": "lake", "state": "KS", "source": "nhd", "gnis_id": "1",
                  "area_km2": 0.5, "bbox": [x0, 38.6, x0 + .01, 38.61],
                  "geometry": {"type": "Polygon", "coordinates": [ring]}}


def test_on_its_water_the_advisory_takes_the_farm_headline_once_in_kdhes_red(tmp_path):
    from build import status as S
    farm = ("Lake Advisory Issued for Example Lake in Scott County", "2004", "Thu, 25 Jun 2026 15:00:00 -0500",
            "KDHE has issued a lake advisory after rain over feedlots.")
    other = ("Lake Advisory Issued for Other Lake in Scott County", "2010", "Thu, 25 Jun 2026 15:00:00 -0500",
             "KDHE has issued a lake advisory after a wastewater discharge.")
    recs, _ = A.run(_feed(farm, other), [], "2026-06-25T21:00:00Z")
    waters = dict([_lake("example-lake-ks", "Example Lake", -100.9), _lake("other-lake-ks", "Other Lake", -100.7)])
    st = _mo_ks_build(tmp_path, {A.SOURCE_ID: recs}, waters, now="2026-06-26T12:00:00Z")
    w = st["waters"]["example-lake-ks"]
    assert w["status"] == "red"
    assert w["headline"] == {"category": "farm", "status": "red", "label": "Farm waste"}
    assert w["status_by_category"] == {"sewage": "grey", "farm": "red", "beach": "red", "bloom": "grey"}
    eid = f"{A.SOURCE_ID}:2004-examplelake"
    mine = [r for r in w["reasons"] if r["event_id"] == eid]
    assert len(mine) == 1                                                   # listed once
    assert mine[0]["category"] == "beach" and mine[0]["also_categories"] == ["farm"]
    assert mine[0]["rule"] == "advisory_active" and mine[0]["authority"] == A.AUTHORITY
    assert w["reasons"][0]["event_id"] == eid
    # the advisory whose cause is not stated (wastewater, no source named) keeps KDHE's red under the beach headline,
    # its reason read from the release's description, and carries no second category
    assert recs and {r["raw"]["cause"] for r in recs if r["raw"]["release"] == "2010"} == {"not stated"}
    o = st["waters"]["other-lake-ks"]
    assert o["headline"] == {"category": "beach", "status": "red", "label": "Beach advisory"}
    assert o["status_by_category"]["farm"] == "grey"
    assert all("also_categories" not in r for r in o["reasons"])
    # one record, counted once under its own category in the build's counts
    ids = [r["event_id"] for x in st["waters"].values() for r in x["reasons"]]
    assert ids.count(eid) == 1


def test_the_hours_of_the_advisory_are_farm_letters_and_the_window_is_kdhes():
    from build import status as S
    farm = ("Lake Advisory Issued for Example Lake in Scott County", "2004", "Thu, 25 Jun 2026 15:00:00 -0500",
            "KDHE has issued a lake advisory after rain over feedlots.")
    lift = ("Lake Advisory Rescinded for Example Lake in Scott County", "2020", "Mon, 29 Jun 2026 15:00:00 -0500",
            "Rescinded.")
    recs, _ = A.run(_feed(farm, lift), [], "2026-06-29T21:00:00Z")
    now = datetime(2026, 7, 1, tzinfo=timezone.utc)
    ivs = S.event_intervals(recs[0], "KS", now)
    red = [iv for iv in ivs if iv["color"] == "red"]
    assert [(iv["start"], iv["end"]) for iv in red] == [(datetime(2026, 6, 25, 20, tzinfo=timezone.utc),
                                                         datetime(2026, 6, 29, 20, tzinfo=timezone.utc))]
    assert all(iv["category"] == "beach" and iv["also_categories"] == ["farm"] for iv in ivs)
    h0 = datetime(2026, 6, 25, tzinfo=timezone.utc)
    strip = S.paint(ivs, h0, h0 + timedelta(hours=144), 144)
    assert set(strip[24:92]) == {"F"} and "R" not in strip
    # a beach advisory that is also a bloom (the Wisconsin reason) keeps its beach letter
    bloom = [dict(iv, also_categories=["bloom"]) for iv in ivs]
    assert "R" in S.paint(bloom, h0, h0 + timedelta(hours=144), 144)
    assert S.counted_categories({"category": "beach", "color": "red", "also_categories": ["bloom"]}) == ["beach"]
    assert S.counted_categories({"category": "beach", "color": "red", "also_categories": ["farm"]}) == ["beach", "farm"]


# ---------------------------------------------------------------- a feeding operation's own system; a corrected release

@pytest.mark.parametrize("text, cause", [
    ("Wastewater escaped from the collection system of a confined animal feeding facility", "livestock waste"),
    ("The feedlot's lagoon overflowed into Example Creek", "livestock waste"),
    ("a sewer line at a dairy failed", "livestock waste"),
    ("sewage from the city's collection system", "sewage"),
    ("a sewer line at a dairy and the city's sewer overflowed", "sewage"),
])
def test_a_feeding_operations_own_system_is_livestock_waste(text, cause):
    assert A.cause_of(text) == cause


def test_a_release_corrected_to_sewage_stays_sewage_when_it_leaves_the_feed():
    first, _ = A.run(_feed(MCINTYRE), [], "2026-10-07T21:00:00Z")
    corrected = MCINTYRE[:3] + ("KDHE has issued a stream advisory for McIntyre Creek after a sewage discharge.",)
    again, _ = A.run(_feed(corrected), first, "2026-10-08T21:00:00Z")
    assert again[0]["raw"]["description"] == corrected[3]
    later, _ = A.run(_feed(), again, "2026-11-20T18:00:00Z")      # the feed no longer holds the release
    assert later[0]["raw"]["cause"] == "sewage" and "_also_categories" not in later[0]["raw"]


def test_a_description_ending_for_e_coli_names_only_its_waters():
    d = "KDHE has issued a stream and lake advisory for Example Creek and Example Lake for E. coli after rain over feedlots."
    assert A.desc_waters(d) == ["Example Creek", "Example Lake"]
    feed = _feed(("Stream and Lake Advisory Issued for Example Creek and Example Lake in Scott County", "2004",
                  "Thu, 25 Jun 2026 15:00:00 -0500", d))
    recs, _ = A.run(feed, [], "2026-06-25T21:00:00Z")
    assert sorted(r["waterbody_text"] for r in recs) == ["Example Creek", "Example Lake"]
    assert A.desc_waters("KDHE has issued a stream advisory for McIntyre Creek, Tuttle Creek Reservoir, the Big Blue "
                         "River, and the Kansas River.") == ["McIntyre Creek", "Tuttle Creek Reservoir", "Big Blue River",
                                                             "Kansas River"]


@pytest.mark.parametrize("text, cause", [
    ("The feedlot's wastewater collection system discharged manure", "livestock waste"),
    ("The city's wastewater collection system overflowed near a feedlot", "sewage"),
])
def test_a_farm_owned_system_named_in_full_is_set_aside_whole(text, cause):
    assert A.cause_of(text) == cause


def test_the_advice_is_one_passage_with_everything_between_its_first_and_last_advising_sentences():
    text = "Avoid swimming. This applies only near the outfall. Pets should not drink the water."
    assert A.advice_in(text) == text                                        # the qualification stays
    assert A.advice_in("KDHE issued an advisory. Avoid swimming. This applies only near the outfall. Pets should not "
                       "drink the water. Testing continues.") == text
    assert A.advice_in("KDHE issued an advisory.\n Avoid   swimming.") == "Avoid   swimming."      # as written
    raw = "KDHE issued an advisory. Avoid   swimming.\nThis applies only near the outfall.  Pets should not drink it."
    assert A.advice_in(raw) == "Avoid   swimming.\nThis applies only near the outfall.  Pets should not drink it."
    assert A.advice_in(raw) in raw
