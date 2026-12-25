"""Oregon DEQ's OERS spill archive, the reports of manure or another livestock waste (ingest/or_deq_oers_spills_farm.py).
fixtures/or_deq_oers_spills_farm/incidents.json holds the rows of the real answer of services.arcgis.com (2026-12-23,
the whole layer, 13,337 rows) that belong to a candidate incident: every row (314) of the 291 incidents with an Animal
Waste row or a title or narrative that holds a word the selection reads, every field as served, with each telephone
number and e-mail address replaced by a dummy of the same form (555-01xx, @example.org).
Run from pipeline/: python -m pytest tests/test_or_deq_oers_spills_farm.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as SB  # noqa: E402
from ingest import or_deq_oers_spills as SEWAGE  # noqa: E402
from ingest import or_deq_oers_spills_farm as O  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "or_deq_oers_spills_farm" / "incidents.json"
AT = "2026-12-23T15:40:00Z"
EDIT = 1743526797067
D = timedelta(days=1)

# the incidents the rule keeps
KEPT = {"2014-2153", "2015-1381", "2015-1616", "2015-1998", "2016-0805", "2016-0812", "2016-1903", "2016-2570",
        "2017-0720", "2017-1173", "2017-2801", "2018-0291", "2018-0439", "2018-1301", "2018-1673", "2019-0822",
        "2019-0990", "2019-1800", "2019-3150", "2020-0330", "2020-0637", "2020-1042", "2020-2368", "2020-2406",
        "2021-0688", "2021-1367", "2021-1974", "2022-2014", "2023-0823", "2023-1018", "2023-1305", "2024-0971",
        "2024-2518"}
# the complaints by who speaks in DEQ's row, each kept incident read by hand against DEQ's title and narrative: a
# citizen's, a neighbour's, an anonymous or a complainant's account, a private person's finding, or DEQ's title
# "Complaint"; 2015-1381, a citizen's call that a city official went out to and found, is the agency's record
COMPLAINTS = {"2015-1616", "2015-1998", "2016-0805", "2018-0291", "2018-0439", "2018-1301", "2018-1673",
              "2019-3150", "2020-0637", "2020-1042", "2020-2368", "2020-2406", "2021-0688", "2021-1367", "2022-2014",
              "2023-0823", "2023-1018", "2024-0971"}


def answer() -> dict:
    return json.loads(FIX.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(O, "http_get", refuse)
    monkeypatch.setattr(O.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    O.fold(state, O.saved_answer(str(FIX)), AT, EDIT)
    out, left = O.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, state


def rows_of(state: dict, no: str) -> list[dict]:
    return copy.deepcopy(state["incidents"][no]["rows"])


def one(rows: list[dict], sewer=frozenset()) -> dict | None:
    r, _ = O.record(O.clean(rows[0]["OERS_No"]), {"rows": rows, "first_seen_at": AT, "last_seen_at": AT}, AT, sewer)
    return r


def text_row(base: dict, name: str, situation: str, **kw) -> list[dict]:
    return [{**base, "Name": name, "Situation": situation, **kw}]


@pytest.fixture
def base(recs):
    return rows_of(recs[2], "2024-2518")[0]


# ---------------------------------------------------------------- the selection

def test_the_fixture_reads_whole_and_keeps_the_incidents_the_audit_keeps(recs):
    out, left, state = recs
    assert len(state["incidents"]) == 291 and set(out) == KEPT
    assert {k for k, r in out.items() if r["farm"]["record_kind"] == "complaint"} == COMPLAINTS
    assert sum(left.values()) == 291 - len(KEPT) and set(left) <= set(O.REASONS.values())


def test_the_animal_waste_rows_are_classified_as_the_audit_reads_them(recs):
    _, _, state = recs
    animal = {no for no, x in state["incidents"].items() if any(O.clean(r["Material"]) == "Animal Waste"
                                                                for r in x["rows"])}
    assert len(animal) == 44
    assert len(animal & KEPT) == 27
    # the agency releases from 2023, as the measurement lists them
    out, _, _ = recs
    assert sorted(k for k, r in out.items() if r["reported_at"] >= "2023" and r["farm"]["record_kind"] ==
                  "agency_record") == ["2023-1305", "2024-2518"]


@pytest.mark.parametrize("no,reason", [
    ("2014-0655", "meat processing, blood or fat"), ("2014-1714", "meat processing, blood or fat"),
    ("2016-0108", "meat processing, blood or fat"), ("2014-1314", "meat processing, blood or fat"),
    ("2020-1949", "a dead animal or carcass"), ("2021-1098", "a dead animal or carcass"),
    ("2023-2076", "a dead animal or carcass"), ("2016-2964", "a dead animal or carcass"),
    ("2023-3184", "pets"), ("2024-1576", "pets"),
    ("2020-0592", "septic, sewer or human waste"), ("2023-3205", "septic, sewer or human waste"),
    ("2018-1471", "septic, sewer or human waste"),
    ("2017-3148", "a release to the air"), ("2023-1099", "a release to the air"), ("2020-0944", "a release to the air"),
    ("2024-1739", "manure named only as a smell"),
    ("2019-0910", "milk, dairy products or a dairy plant's wash water"), ("2022-0176", "milk, dairy products or a "
                                                                          "dairy plant's wash water"),
    ("2023-0937", "no livestock waste named"), ("2017-2558", "a release to the air"),
    ("2016-0380", "no livestock waste named"), ("2019-0364", "no livestock waste named"),
    ("2019-0485", "no livestock waste named"), ("2020-2648", "meat processing, blood or fat"),
    ("2014-1702", "no livestock waste named"),
    ("2024-1402", "no livestock waste named"), ("2021-3117", "no livestock waste named")])
def test_the_real_left_out_incidents_by_reason(recs, no, reason):
    _, _, state = recs
    r, why = O.record(no, state["incidents"][no], AT)
    assert r is None and O.REASONS[why] == reason


@pytest.mark.parametrize("name,situation,kept", [
    ("Manure to ditch", "A truck spilled manure.", True),
    ("Spill", "Caller reported 500 gallons of liquid manure to the road.", True),
    ("Spill", "Horse waste was dumped into the creek.", True),
    ("Spill", "A nearby farm is releasing animal waste into the river.", True),
    ("Spill", "The waste from the cows runs into the creek.", True),
    ("Complaint - Dairy farm waste", "Caller reported improper dumping.", True),
    ("Spill", "Animal feces from the goats wash into the ditch.", True),
    ("Spill", "The creek smelled like manure.", False),
    ("Burning", "A neighbor is burning large amounts of horse manure.", False),
    ("Spill", "A dead cow lies near the creek.", False),
    ("Spill", "Chicken blood was washed to a storm drain.", False),
    ("Spill", "Cat litter and animal feces were dumped.", False),
    ("Spill", "A sewage overflow from a manhole reached Dairy Creek.", False),
    ("Sewage - Example", "Sewage reached Dairy Creek.", False),
    ("Spill", "No livestock or other animals are on the property; the creek has waste in it.", False),
    ("Complaint", "Waste tires are stored on the Example Feed Lot property with 500 head of cattle.", False),
    ("Spill", "A dairy reported 150 gallons of chlorinated wash water to a catch basin.", False),
    ("Spill", "A truck spilled milk.", False),
    ("Spill", "No manure spilled; diesel entered the creek.", False),
    ("Spill", "Diesel leaked from the manure truck's tank.", False),
    ("Spill", "Dog feces from the farm washed into the creek.", False),
    ("Spill", "Goose droppings at the farm pond.", False),
    ("Spill", "Horse feces and dog feces were dumped into the creek.", True),
    ("Spill", "Runoff from the hog lot reached the ditch.", True),
    ("Spill", "Runoff from the ranch's fertilizer pile reached the ditch.", False),
    ("Spill", "A sewage release at the Example Farms septic yard.", False),
    ("Spill", "Waste water from egg manufacturing crossed the road.", False),
    ("Spill", "Diesel from a cattle manure truck reached the ditch.", False),
    ("Spill", "The dairy manure management plan was updated after a diesel spill.", False),
    ("Spill", "Dog manure from the farm washed into Oak Creek.", False),
    ("Spill", "Layer litter spilled into Oak Creek.", True)])
def test_the_selection_both_ways(base, name, situation, kept):
    rows = text_row(base, name, situation, MediaAffected="Soil", Affected_Waterway="NULL", Material="Animal Waste")
    assert (one(rows) is not None) == kept, situation


def test_a_row_of_an_unnamed_material_gives_its_amount_to_the_waste_its_narrative_names(base):
    rows = [{**base, "Material": "Other", "Situation": "600 gallons of horse waste spilled.", "Quantity_Released": 600,
             "UOM": "Gallons", "Q_released_gal": 600, "Quantity_Unknown": "No"}]
    r = one(rows)
    assert r["farm"]["quantity_as_written"] == "600 Gallons" and r["volume_gal"] == 600
    rows[0]["Material"] = None                               # a row with no material is an unnamed one
    r = one([{**rows[0], "Situation": "Horse waste spilled.", "Quantity_Released": 0.5, "Q_released_gal": 0.5}])
    assert r["farm"]["quantity_as_written"] == "0.5 Gallons" and r["volume_gal"] == 0.5
    rows[0]["Material"] = "Oil - Diesel"                     # a named material's amount is its own
    r = one(rows)
    assert "quantity_as_written" not in r["farm"] and r["volume_gal"] is None


def test_an_incident_of_another_material_is_kept_on_its_narrative_and_gives_no_quantity(recs):
    out, _, _ = recs
    r = out["2016-1903"]                                     # diesel and lube rows; the narrative names manure
    assert r["material"] == "Oil - Diesel; Oil - Lube" and r["farm"]["material_as_written"] == "manure"
    assert "quantity_as_written" not in r["farm"] and r["volume_gal"] is None
    assert "no row's Material is Animal Waste" in r["raw"]["material_basis"]
    r = out["2014-2153"]                                     # an Animal Waste row and a diesel row
    assert r["material"] == "Animal Waste; Oil - Diesel" and r["farm"]["quantity_as_written"] == "5000 Gallons"


# ---------------------------------------------------------------- complaint or record

@pytest.mark.parametrize("name,situation,kind", [
    # 3. another person's account: DEQ's title, or the shared third-party words in the narrative
    ("Complaint - Manure", "Caller reported manure in the creek.", "complaint"),
    ("Manure Dumping Complaint, Clear Lake", "NRC report of a citizen dumping manure.", "complaint"),
    ("animal waste complaint Nehalam", "Workers spray animal waste from a dairy farm.", "complaint"),
    ("Spill", "Caller reported that a neighbor is spraying manure on a field.", "complaint"),
    ("Spill", "Caller reports that his neighbor who runs a dairy spreads manure.", "complaint"),
    ("Animal Waste to Example Creek", "Citizen reports animal by products contamination into Example Creek. Home owner "
     "has horses and animal by products piled nearby and are spilling into water.", "complaint"),
    ("Spill", "A private citizen called on behalf of his wife about a truck spilling manure.", "complaint"),
    ("Spill", "Caller had an anonymous report that a nearby farm is releasing animal waste into Example River.",
     "complaint"),
    # the faults the reviews of the shared rules list: a denial after the finding verb, a finding verb with no official
    # as its subject, staff retelling a caller, a doubt or a forecast read as an entry, another agency's finding
    ("Spill", "A neighbor called about cow manure. DEQ staff found no release into Oak Creek.", "complaint"),
    ("Spill", "A neighbor called about cow manure. DEQ staff were unable to confirm a discharge into Oak Creek.",
     "complaint"),
    ("Spill", "The neighbor observed manure flowing into Oak Creek.", "complaint"),
    ("Spill", "Manure was observed flowing into Oak Creek by the neighbor.", "complaint"),
    ("Spill", "DEQ staff reported that the neighbor said manure was flowing into Oak Creek.", "complaint"),
    ("Spill", "A citizen called. DEQ staff observed manure that may be flowing into Oak Creek.", "complaint"),
    ("Spill", "A citizen called. DEQ staff will observe whether manure is flowing into Oak Creek.", "complaint"),
    # another agency's staff who saw it: an official's own report, the agency's record (never DEQ's staff finding)
    ("Spill", "A citizen called. ODA staff observed manure flowing into Oak Creek.", "agency_record"),
    # 1. DEQ's staff saw it
    ("Spill", "A neighbor called. DEQ staff observed manure flowing into Oak Creek.", "agency_record"),
    # 2. the party responsible reports its own release
    ("Spill", "The operator called to report a spill of manure into Oak Creek.", "agency_record"),
    ("Spill", "A neighbor called about a spill. The operator called to report a spill of manure into Bear Creek.",
     "agency_record"),
    # 4. the row does not say who reported: a caller, a smell or a person named who only reports decides nothing
    ("Spill", "Caller reported that 600 gallons of dairy manure was released at the location. Release made it into "
     "Oak Creek.", "agency_record"),
    ("Spill", "The caller reported that the manure has a strong odor.", "agency_record"),
    ("Spill", "Mr. Example reported cow waste in the creek, which smelled strongly of cow manure.", "agency_record"),
    ("Spill", "The dairy reported manure entering Oak Creek. The manure has a strong odor.", "agency_record"),
    ("Spill", "The dairy reported manure to the ditch; there was no smell.", "agency_record"),
    ("Spill", "The caller reported manure to the ditch; there was no smell.", "agency_record"),
    ("Konyn Dairy manure release", "", "agency_record"),
    # "complains" is a third party's word; a third-party word the text denies is none
    ("Spill", "The caller complains about manure on the road.", "complaint"),
    ("Spill", "Caller reported manure entering Oak Creek. No complaints were received.", "agency_record"),
    ("Spill", "Caller reported manure entering Oak Creek. There have not been any complaints from the residents.",
     "agency_record"),
    ("Spill", "Caller reported manure entering Oak Creek. There were no complaints, but a neighbor called.", "complaint")])
def test_complaint_or_agency_record(base, name, situation, kind):
    r = one(text_row(base, name, situation, Material="Animal Waste"))
    assert r["farm"]["record_kind"] == kind, (name, situation)


@pytest.mark.parametrize("situation,kind,said", [
    # guard 1: a verb of finding whose subject is a person who is not DEQ's staff is that person's account
    ("Mr. Example observed manure flowing into Oak Creek.", "complaint", "Mr. Example observed"),
    ("Manure was observed flowing into Oak Creek by Mr. Example.", "complaint",
     "observed flowing into Oak Creek by Mr. Example"),
    ("The caller I spoke with observed manure flowing into Oak Creek.", "complaint",
     "The caller I spoke with observed"),
    ("The caller I spoke with observed manure in the ditch and noted manure entering Oak Creek.", "complaint",
     "The caller I spoke with observed"),
    ("DEQ staff reported that the caller observed manure flowing into Oak Creek.", "complaint", "the caller observed"),
    ("The caller reported a manure spill at the dairy. Mr. Example observed a hose running from the dairy to the "
     "creek.", "complaint", "Mr. Example observed"),
    # DEQ's own staff as the subject make the agency's record, by name too, and beside a private person's finding
    ("DEQ staff observed manure flowing into Oak Creek.", "agency_record", None),
    ("Ms. Example of DEQ observed manure flowing into Oak Creek.", "agency_record", None),
    ("Mr. Example observed manure flowing into Mill Creek. DEQ staff observed manure flowing into Oak Creek.",
     "agency_record", None)])
def test_a_finder_who_is_not_deqs_staff_gives_that_persons_account(base, situation, kind, said):
    r = one(text_row(base, "Spill", situation, Material="Animal Waste", MediaAffected=None, Affected_Waterway=None))
    assert r["farm"]["record_kind"] == kind, situation
    if said:
        assert r["raw"]["record_kind_basis"] == f'another person\'s account, in DEQ\'s narrative (Situation): "{said}"'
        assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None
    else:
        assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Oak Creek", situation


@pytest.mark.parametrize("name,situation,kind,said", [
    # guard 2: the farm's own people report: the party's own report, whatever third-party word names a place
    ("Pig Farm Runoff", "Pat Example is an employee of the pig farm and was instructed to make an OERS report. The "
     "farm's water drains off on to the neighbor's property.", "agency_record",
     "employee of the pig farm and was instructed to make an OERS report"),
    ("Spill", "Example Dairy reported manure entering Bear Creek. Neighbors complained of the smell.", "agency_record",
     "Example Dairy reported"),
    ("Spill", "The dairy reported manure entering Oak Creek. A resident called too.", "agency_record",
     "The dairy reported"),
    ("Spill", "The dairy reported manure entering Oak Creek. No complaints were received.", "agency_record",
     "The dairy reported"),
    # a neighbour's report, or the farm's report told by a third party, is another person's account
    ("Spill", "Pat Example is a neighbor of the pig farm and was instructed to make an OERS report of the manure "
     "runoff.", "complaint", None),
    ("Spill", "A citizen said that an employee of the dairy called to report manure in Oak Creek.", "complaint", None),
    # a person named only as a place's owner is no person speaking; the neighbour who speaks of it is, and so is a
    # person named by the report itself
    ("Pig Farm Runoff", "The farm's manure water drains on to the neighbor's property.", "agency_record", None),
    # the neighbour's farm is the operation the waste came from: the one who speaks of it is that farm's neighbour
    ("Spill", "Manure from the neighbor's farm runs into the ditch.", "complaint", None),
    ("Spill", "The neighbor reported that manure water drains on to her property.", "complaint", None),
    ("Spill", "The neighbor near the dairy's barn reported manure running into the ditch.", "complaint", None),
    ("Spill", "Manure ran on to the complainant's property.", "complaint", None)])
def test_the_farms_own_report_is_the_partys_and_a_neighbours_is_not(base, name, situation, kind, said):
    r = one(text_row(base, name, situation, Material="Animal Waste"))
    assert r["farm"]["record_kind"] == kind, situation
    if said:
        assert r["raw"]["record_kind_basis"] == ('the responsible party\'s own report, in DEQ\'s narrative '
                                                 f'(Situation): "{said}"')
    elif kind == "agency_record":
        assert r["raw"]["record_kind_basis"] == "an OERS report DEQ verified, as the layer's name says"


@pytest.mark.parametrize("name,situation,basis", [
    ("Spill", "A neighbor called. DEQ staff observed manure flowing into Oak Creek.",
     'what DEQ\'s staff saw, measured or confirmed, in DEQ\'s narrative (Situation): "DEQ staff observed manure '
     'flowing into Oak Creek"'),
    ("Spill", "The operator called to report a spill of manure into Oak Creek.",
     'the responsible party\'s own report, in DEQ\'s narrative (Situation): "The operator called"'),
    ("Spill", "An anonymous caller reported manure in the creek.",
     'another person\'s account, in DEQ\'s narrative (Situation): "anonymous caller"'),
    ("Complaint - Manure", "A citizen reported manure in the creek.", 'DEQ\'s title (Name): "Complaint - Manure"'),
    # the deciding word inside a longer word of the title is no word of the title
    ("Residential spill", "Resident called about manure on the road.",
     'another person\'s account, in DEQ\'s narrative (Situation): "Resident"'),
    ("Spill", "Caller reported manure in the creek.", "an OERS report DEQ verified, as the layer's name says")])
def test_the_kind_basis_names_the_case_and_quotes_its_words(base, name, situation, basis):
    assert one(text_row(base, name, situation, Material="Animal Waste"))["raw"]["record_kind_basis"] == basis


def test_the_kind_follows_who_speaks_in_deqs_rows(recs):
    out, _, _ = recs
    said = 'another person\'s account, in DEQ\'s narrative (Situation): "Citizen"'
    for no in ("2016-0805", "2018-0291", "2020-2406"):    # "Citizen reported that a business next to her"
        assert out[no]["farm"]["record_kind"] == "complaint" and out[no]["raw"]["record_kind_basis"] == said
    assert out["2021-1367"]["raw"]["record_kind_basis"] == 'DEQ\'s title (Name): "Complaint - Manure"'
    assert out["2017-1173"]["raw"]["record_kind_basis"] == ('the responsible party\'s own report, in DEQ\'s narrative '
                                                            '(Situation): "company reported"')
    assert out["2021-1974"]["raw"]["record_kind_basis"] == ('the responsible party\'s own report, in DEQ\'s narrative '
                                                            '(Situation): "Santiam Dairy reported"')
    assert out["2024-2518"]["raw"]["record_kind_basis"] == "an OERS report DEQ verified, as the layer's name says"
    for no in ("2016-0805", "2020-2406"):                   # the media name surface water: a complaint reads no answer
        assert out[no]["farm"]["water_reached"] == "not stated" and "water_reached_words" not in out[no]["farm"]


def test_deq_visited_none_of_the_kept_incidents(recs):
    # the premise of the kind rule: the narrative is the report as OERS took it, with no visit of DEQ's behind it
    out, _, _ = recs
    assert {row["Site_Visit"] for r in out.values() for row in r["raw"]["rows"]} == {"No"}


def test_a_private_persons_finding_is_a_complaint_and_the_pig_farms_report_the_partys(recs):
    out, _, _ = recs
    # 2015-1616: a man named by name "reported a sewage release that was suspected from a dairy farm", and "Mr. ...
    # observed a blue, four-inch diameter hose running from the dairy farm to the creek": his account, no water read
    r = out["2015-1616"]
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["waterbody_text"] is None and "water_reached_words" not in r["farm"]
    assert re.fullmatch(r'another person\'s account, in DEQ\'s narrative \(Situation\): "Mr\. \w+ observed"',
                        r["raw"]["record_kind_basis"])
    # 2020-0330: "... is an employee of the pig farm and was instructed to make an OERS report by ODA. The farm's
    # water drains off on to the neighbor's property.": the party's own report; its yes is the media DEQ coded on it
    r = out["2020-0330"]
    assert r["farm"]["record_kind"] == "agency_record" and r["raw"]["record_kind_basis"] == (
        'the responsible party\'s own report, in DEQ\'s narrative (Situation): "employee of the pig farm and was '
        'instructed to make an OERS report"')
    assert (r["farm"]["water_reached"], r["farm"]["water_reached_words"]) == ("yes", 'MediaAffected: "Soil, Surface '
                                                                                     'Water"')
    assert r["raw"]["water_basis"] == "the media affected (MediaAffected) or the water named (Affected_Waterway)"


def test_a_city_officials_finding_beside_a_citizens_call(recs):
    # 2015-1381: "Citizen ... reported that a truck ... left a 100' trail ..." and "... of BES was checking the site
    # out. He found that the material left a stain for about two blocks": an official of a city's environmental
    # services went out and found the release, an official's own report (the finding, never the visit); the water is
    # read on DEQ's words without the citizen's account ("He didn't see any evidence that the material made it to any
    # storm drain")
    out, _, _ = recs
    r = out["2015-1381"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    assert re.fullmatch(r'an official\'s own report, in DEQ\'s narrative \(Situation\): "\w+ \w+ of BES \.\.\. He found"',
                        r["raw"]["record_kind_basis"])


@pytest.mark.parametrize("situation,kind,basis", [
    # third-party words read as the operator's own report (who_speaks reads PARTY_REPORT in a relayed part)
    ("The neighbor stated that the operator called to report a spill of manure into Bear Creek.", "complaint", None),
    ("The operator reported a release of manure into Bear Creek, the neighbor said.", "complaint", None),
    # OERS's duty officer "I" read as DEQ's staff, on a caller's photographs
    ("I observed manure flowing into Oak Creek in the photos the caller sent.", "agency_record",
     "an OERS report DEQ verified, as the layer's name says"),
    # an official's report that rests on a motorist's call in the row is the motorist's account; an official's own
    # report, no one else's call beside it, is the agency's record of a reported spill
    ("ODOT reported manure spilled into Bear Creek. A motorist called it in.", "complaint",
     'another person\'s account, in DEQ\'s narrative (Situation): "motorist"'),
    ("ODOT reported manure spilled into Bear Creek.", "agency_record",
     'an official\'s own report, in DEQ\'s narrative (Situation): "ODOT reported"'),
    # near neighbours that must not move: an official who tells a citizen's account, or is still on the way
    ("The sheriff reported that a citizen saw manure in Bear Creek.", "complaint", None),
    ("ODOT incident response is en route. A motorist called about manure on the road.", "complaint", None),
    # the caller's photographs are the caller's; a finding of DEQ's own in its words stays DEQ's
    ("DEQ staff observed manure flowing into Oak Creek.", "agency_record",
     'what DEQ\'s staff saw, measured or confirmed, in DEQ\'s narrative (Situation): "DEQ staff observed manure '
     'flowing into Oak Creek"'),
    # the operator's own report beside a neighbour who is only a place, and a named dairy's beside a neighbour's word
    ("The operator called to report manure ran into Bear Creek near the neighbor's house.", "agency_record",
     'the responsible party\'s own report, in DEQ\'s narrative (Situation): "The operator called"'),
    ("The caller, a neighboring property owner, reported manure running into the creek.", "complaint",
     'another person\'s account, in DEQ\'s narrative (Situation): "neighboring property owner"')])
def test_the_shared_rules_cases(base, situation, kind, basis):
    r = one(text_row(base, "Spill", situation, Material="Animal Waste"))
    assert r["farm"]["record_kind"] == kind
    assert basis is None or r["raw"]["record_kind_basis"] == basis


# ---------------------------------------------------------------- times

def test_the_report_time_in_oregons_clock_with_no_start_and_no_end(recs, base):
    out, _, _ = recs
    r = out["2024-2518"]
    assert r["reported_at"] == "2024-09-25T14:32:00-07:00" and r["time_precision"] == "minute"
    assert r["started_at"] is None and r["ended_at"] is None
    assert out["2015-1616"]["reported_at"] == "2015-07-21T18:31:00-06:00"      # Malheur County: Mountain time
    assert out["2015-1616"]["raw"]["time_zone"] == "America/Denver"
    r = one([{**base, "Time": None}])
    assert r["reported_at"] == "2024-09-25T00:00:00-07:00" and r["time_precision"] == "day"
    r = one([{**base, "Time": "25:32:07"}])                  # no such clock time: the day, and no seconds
    assert r["reported_at"] == "2024-09-25T00:00:00-07:00" and r["time_precision"] == "day"
    assert "times_to_the_second" not in r["raw"]
    r = one([{**base, "Time": "14:32:07"}])
    assert r["reported_at"] == "2024-09-25T14:32:00-07:00"
    assert r["raw"]["times_to_the_second"] == {"reported": "2024-09-25T14:32:07-07:00"}
    assert "times_to_the_second" not in one([base])["raw"]


# ---------------------------------------------------------------- water

def test_the_real_water_answers(recs):
    out, _, _ = recs
    yes = {k for k, r in out.items() if r["farm"]["water_reached"] == "yes"}
    # each from the media DEQ coded on an agency record
    assert yes == {"2017-0720", "2019-0822", "2019-1800", "2020-0330", "2024-2518"}
    assert all(out[k]["farm"]["water_reached_words"].startswith("MediaAffected") for k in yes)
    assert out["2024-2518"]["farm"]["water_reached_words"].startswith('MediaAffected: "Sediment, Surface Water"')
    assert out["2024-2518"]["waterbody_text"] == "Oak Creek"
    assert out["2019-0822"]["waterbody_text"] == "Applegate River"           # from DEQ's narrative
    assert {k for k, r in out.items() if r["farm"]["water_reached"] == "no"} == {"2014-2153", "2016-1903"}
    assert out["2014-2153"]["raw"]["_no_water_reason"].startswith("DEQ's narrative says")
    assert all(r["farm"]["water_reached"] == "not stated" for k, r in out.items() if k in COMPLAINTS)


def test_a_storm_drain_alone_is_traced_on_the_sources_words(recs):
    out, _, _ = recs
    r = out["2023-1305"]
    assert r["farm"]["water_reached"] == "not stated" and r["farm"]["drain_entered_words"] == 'MediaAffected: "Storm Drain"'
    assert SB.farm_drain_entered(r) == 'The report says the waste entered a drain: "MediaAffected: "Storm Drain"".'
    assert "drain_entered_words" not in out["2018-0291"]["farm"]                # a complaint is never traced


@pytest.mark.parametrize("media,waterway,answer", [
    ("Surface Water", "NULL", "yes"), ("Marine Water", "None", "yes"), ("Soil", "Example Creek", "yes"),
    ("Soil", "NULL", "not stated"), ("Pavement", "Unknown", "not stated"), ("Groundwater", "None", "not stated"),
    ("Sediment", "NULL", "not stated")])
def test_water_reached_from_the_media_and_the_waterway_never_a_no_from_dry_media(base, media, waterway, answer):
    r = one([{**base, "MediaAffected": media, "Affected_Waterway": waterway, "Situation": "Manure spilled."}])
    assert r["farm"]["water_reached"] == answer, (media, waterway)
    assert r["raw"].get("reached_water") is (True if answer == "yes" else None)


def test_the_field_decides_first_and_a_complaint_reads_no_words(base):
    r = one([{**base, "MediaAffected": "Surface Water", "Affected_Waterway": "NULL",
              "Situation": "Manure spilled. No waterways were impacted."}])
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["water_reached_words"] == 'MediaAffected: "Surface Water"'
    assert r["raw"]["_water_words"] == "No waterways were impacted"
    r = one([{**base, "MediaAffected": "Surface Water", "Affected_Waterway": "NULL",
              "Situation": "Manure entered the storm drain and reached Oak Creek."}])
    assert r["farm"]["water_reached"] == "yes" and "storm drain" in r["farm"]["drain_entered_words"]
    r = one([{**base, "Name": "Complaint - Manure", "MediaAffected": "Surface Water",
              "Situation": "Manure entered Example Creek."}])
    assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] == "Oak Creek"


@pytest.mark.parametrize("situation,answer,water", [
    # DEQ's finding beside a citizen's call: the citizen's water and the fields filled on the call decide nothing
    ("A citizen reported manure in Mill Creek. DEQ staff observed manure flowing into the ditch.", "not stated", None),
    ("Citizen reported a spill. Manure ran into Mill Creek. DEQ staff observed manure flowing into Bear Creek.", "yes",
     "Bear Creek"),
    # the party's own report beside a neighbour's words: the party's words decide
    ("A neighbor called about a spill. The operator called to report a spill of manure into Bear Creek.", "yes",
     "Bear Creek"),
    ("Neighbor says manure from the dairy flowed into Mill Creek. The responsible party called to report the spill.",
     "not stated", None),
    # DEQ's finding or the party's report first, another person's account after it: the first words decide
    ("DEQ staff observed manure flowing into Bear Creek. A neighbor called about it earlier.", "yes", "Bear Creek"),
    ("DEQ staff observed manure flowing into Bear Creek. Earlier, a passerby reported the spill.", "yes", "Bear Creek"),
    ("The operator called to report a spill of manure into Bear Creek. A neighbor saw manure entering Mill Creek.",
     "yes", "Bear Creek"),
    ("The operator called to report a spill of manure into Bear Creek. A witness reported the spill.", "yes",
     "Bear Creek"),
    ("The operator called to report a spill of manure into Bear Creek. The spill was reported by a neighbor.", "yes",
     "Bear Creek"),
    ("Example Dairy reported manure entering Bear Creek. Mr. Example observed manure entering Mill Creek.", "yes",
     "Bear Creek"),
    # the part that holds the party's own report stays, whatever person it names
    ("The operator called to report manure entering Bear Creek near the complainant's home.", "yes", "Bear Creek")])
def test_an_agency_record_beside_another_persons_account_reads_water_on_the_other_words(base, situation, answer,
                                                                                         water):
    r = one(text_row(base, "Spill", situation, Material="Animal Waste", MediaAffected="Surface Water",
                     Affected_Waterway="Mill Creek"))
    assert r["farm"]["record_kind"] == "agency_record"
    assert (r["farm"]["water_reached"], r["waterbody_text"]) == (answer, water), situation
    assert "are not read on such a record" in r["raw"]["water_basis"] and r["raw"]["affected_waterway"] == "Mill Creek"
    assert "Mill Creek" not in str(r["farm"].get("water_reached_words"))
    # the same words with no other person in the row: the fields decide first, as before
    r = one(text_row(base, "Spill", "The operator called to report a spill of manure.", Material="Animal Waste",
                     MediaAffected="Surface Water", Affected_Waterway="Mill Creek"))
    assert (r["farm"]["water_reached"], r["waterbody_text"]) == ("yes", "Mill Creek")


@pytest.mark.parametrize("situation", [
    # a neighbour or a resident named only as a place's owner beside the party's own report
    "The operator called to report manure ran into Bear Creek near the neighbor's house.",
    "The dairy reported manure ran past the neighbor's house into Bear Creek.",
    "The operator called to report manure entering Bear Creek near a resident's home.",
    "Example Dairy reported manure entering Bear Creek beside the neighbor's barn."])
def test_a_person_named_only_as_a_places_owner_leaves_the_partys_report_and_its_water(base, situation):
    r = one(text_row(base, "Spill", situation, Material="Animal Waste", MediaAffected="Surface Water",
                     Affected_Waterway="Bear Creek"))
    assert r["farm"]["record_kind"] == "agency_record" and r["raw"]["record_kind_basis"].startswith(
        "the responsible party's own report")
    assert (r["farm"]["water_reached"], r["waterbody_text"]) == ("yes", "Bear Creek"), situation


@pytest.mark.parametrize("media,waterway,basis", [
    ("Surface Water", "Mill Creek", "DEQ's narrative (Situation), with another person's account set aside; the media "
     "affected and the water named are not read on such a record"),
    ("Soil", None, "DEQ's narrative (Situation), with another person's account set aside; the media affected and the "
     "water named are not read on such a record"),
    (None, "Mill Creek", "DEQ's narrative (Situation), with another person's account set aside; the media affected and "
     "the water named are not read on such a record"),
    (None, None, "DEQ's narrative (Situation), with another person's account set aside")])
def test_the_water_basis_beside_another_persons_account(base, media, waterway, basis):
    r = one(text_row(base, "Spill", "A neighbor called. DEQ staff observed manure flowing into Bear Creek.",
                     Material="Animal Waste", MediaAffected=media, Affected_Waterway=waterway))
    assert r["raw"]["water_basis"] == basis
    assert (r["farm"]["water_reached"], r["waterbody_text"]) == ("yes", "Bear Creek")


# ---------------------------------------------------------------- quantity, point, link, duplicate

@pytest.mark.parametrize("q,uom,gal,unknown,quantity,vol,text", [
    (600, "Gallons", 600, "No", "600 Gallons", 600, "600 gallons"),
    (3, "Cubic Yards", 605.92, "No", "3 Cubic Yards", 605.92, "3 Cubic Yards"),
    (0.5, "Gallons", 0.5, "No", "0.5 Gallons", 0.5, "0.5 gallons"),
    (600, "Gallons", 600, "Yes", None, None, None),
    (1, "NULL", None, "No", None, None, None),
    (0, "Gallons", 0, "No", None, None, None),
    (None, "Gallons", None, "Yes", None, None, None)])
def test_the_quantity_as_written_and_deqs_gallons(base, q, uom, gal, unknown, quantity, vol, text):
    r = one([{**base, "Quantity_Released": q, "UOM": uom, "Q_released_gal": gal, "Quantity_Unknown": unknown}])
    assert r["farm"].get("quantity_as_written") == quantity and r["volume_gal"] == vol and r["volume_text"] == text


def test_the_point_as_given_inside_oregon(base, recs):
    out, _, _ = recs
    assert (out["2024-2518"]["lat"], out["2024-2518"]["lon"]) == (44.57118, -123.31226)
    for lat, lon in ((0, 0), (47.6, -122.3), (46.3, -123.0), (41.9, -121.0)):   # Washington's shore, California
        r = one([{**base, "Lat_DD": lat, "Lon_DD": lon}])
        assert r["lat"] is None and r["raw"]["_coords_rejected"] == [lat, lon]


def test_no_point_when_oregons_outline_cannot_be_read(base, monkeypatch):
    monkeypatch.setattr(O, "_oregon", lambda: None)
    r = one([base])
    assert r["lat"] is None and r["raw"]["_coords_rejected"] == [44.57118, -123.31226]


def test_the_link_opens_the_incident(recs):
    out, _, _ = recs
    url = out["2024-2518"]["source_url"]
    assert url.startswith(f"{O.LAYER}/query?where=") and unquote(url).count("OERS_No='2024-2518'") == 1


def test_an_incident_with_a_sewage_row_in_the_sewage_file_is_its_duplicate(recs, tmp_path):
    _, _, state = recs
    rows = rows_of(state, "2020-2368")
    want = f"{SEWAGE.SOURCE_ID}:2020-2368"
    r = one(rows, {want})
    assert r["duplicate_of"] == want and "Sewage" in r["raw"]["duplicate_basis"]
    assert one(rows)["duplicate_of"] is None
    assert one(rows_of(state, "2024-2518"), {f"{SEWAGE.SOURCE_ID}:2024-2518"})["duplicate_of"] is None
    bad = tmp_path / "bad.json"
    bad.write_text("[1]")
    assert O.sewage_ids(bad) is None and O.sewage_ids(tmp_path / "missing.json") is None


def test_the_record_keeps_deqs_rows_and_names_no_operation_of_its_own(recs):
    out, _, _ = recs
    r = out["2016-0812"]
    assert r["raw"]["name"] == "Konyn Dairy manure release" and r["raw"]["rows"][0]["Material"] == "Animal Waste"
    assert "facility_as_written" not in r["farm"] and r["farm"]["animal"] == "cattle"
    assert r["farm"]["animal_basis"] == 'DEQ\'s title (Name): "Dairy manure"'


# ---------------------------------------------------------------- the network, the frozen archive, saved records

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Layer:
    """The layer's answers to the reader's own requests, from the fixture's rows, each request counted."""

    def __init__(self, monkeypatch, doc=None, edit=EDIT, counts=None):
        self.doc, self.edit, self.counts, self.seen = doc if doc is not None else answer(), edit, counts or {}, []

        def select(where):
            assert where == O.WHOLE
            return "layer", [f["attributes"] for f in self.doc["features"]]

        def get(url, *, params, **kw):
            assert kw.get("stream") is True and kw.get("allow_redirects") is False
            if url == O.LAYER:
                self.seen.append("meta")
                return Resp(json.dumps({"name": "x", "hasStaticData": True,
                                        "editingInfo": {"lastEditDate": self.edit}}).encode())
            what, rows = select(params["where"])
            if params.get("returnCountOnly") == "true":
                self.seen.append(f"count:{what}")
                return Resp(json.dumps({"count": self.counts.get(what, len(rows))}).encode())
            self.seen.append(f"rows:{what}")
            off = int(params["resultOffset"])
            feats = [{"attributes": a} for a in rows[off:off + int(params["resultRecordCount"])]]
            return Resp(json.dumps({"fields": self.doc["fields"], "features": feats}).encode())
        monkeypatch.setattr(O, "http_get", get)


def run(tmp_path, at=AT, clock=None):
    sew = tmp_path / "sew.json"
    if not sew.exists():
        sew.write_text(json.dumps({"records": []}))
    out = tmp_path / "out.json"
    rc = O.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir", str(tmp_path / "raw"),
                 "--sewage-events", str(sew)], clock=clock)
    return rc, json.loads(out.read_text())


def test_a_first_run_reads_the_history_and_later_runs_the_metadata_only(tmp_path, monkeypatch):
    t = Layer(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and set(r["source_record_id"] for r in d["records"]) == KEPT
    assert t.seen == ["meta", "count:layer", "rows:layer"]
    assert d["meta"]["requests"] == 3 and d["meta"]["frozen"] is True
    assert d["meta"]["layer_last_edit"] == "2025-04-01T16:59:57Z"
    # the fixture holds the candidate rows only: 63 of the live layer's 70 text-query rows are among them (the other 7
    # hold a query word inside another word, "Hogan Rd.", "Washogal")
    assert d["meta"]["layer_read"]["counts"] == {"layer_rows": 314, "animal_waste": 44, "text_query_rows": 63,
                                                 "candidate_incidents": 291, "candidate_rows": 314}
    first = {r["event_id"] for r in d["records"]}
    rc, d = run(tmp_path, "2026-12-24T08:00:00Z")            # 16 hours on: nothing asked
    assert len(t.seen) == 3 and d["meta"]["requests"] == 0 and {r["event_id"] for r in d["records"]} == first
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")            # a day on: the metadata, unchanged
    assert t.seen[3:] == ["meta"] and d["ok"] is True and {r["event_id"] for r in d["records"]} == first
    t.edit = EDIT + 1000                                     # DEQ edits the layer: the rows are read again
    rc, d = run(tmp_path, "2026-12-25T12:00:00Z")
    assert t.seen[4:] == ["meta", "count:layer", "rows:layer"] and d["meta"]["frozen"] is False
    assert {r["event_id"] for r in d["records"]} == first


def test_a_read_saved_under_an_older_version_is_read_once_more(tmp_path, monkeypatch):
    t = Layer(monkeypatch)
    run(tmp_path)
    state = json.loads((tmp_path / "s.json").read_text())
    state["layer"]["read_version"] = 1
    (tmp_path / "s.json").write_text(json.dumps(state))
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")
    assert t.seen[3:] == ["meta", "count:layer", "rows:layer"] and d["ok"] is True
    assert json.loads((tmp_path / "s.json").read_text())["layer"]["read_version"] == O.READ_VERSION
    rc, d = run(tmp_path, "2026-12-25T12:00:00Z")
    assert t.seen[6:] == ["meta"]


def test_every_incident_the_rules_keep_is_read_whatever_its_words(tmp_path, monkeypatch):
    doc = answer()
    extra = copy.deepcopy(doc["features"][0])
    extra["attributes"].update(OBJECTID=999001, OERS_No="2024-9001", Material="Other", Name="Spill",
                               Situation="Layer litter spilled into Oak Creek.")
    farm = copy.deepcopy(doc["features"][0])
    farm["attributes"].update(OBJECTID=999002, OERS_No="2024-9002", Material="Other", Name="Spill", Source="Farm",
                              Situation="Feces washed into the creek.")
    doc["features"] += [extra, farm]
    Layer(monkeypatch, doc)
    rc, d = run(tmp_path)
    got = {r["source_record_id"] for r in d["records"]}
    assert {"2024-9001", "2024-9002"} <= got


def test_the_run_stops_asking_at_its_25_minute_limit(tmp_path, monkeypatch):
    assert O.RUN_WALL_S == 25 * 60
    t = Layer(monkeypatch)

    class Late:
        def __init__(self):
            self.calls = 0

        def now(self):
            self.calls += 1
            return 0 if self.calls <= 3 else O.RUN_WALL_S + 1
    monkeypatch.setattr(SEWAGE, "PAGE", 100)
    rc, d = run(tmp_path, clock=Late())
    assert t.seen == ["meta", "count:layer", "rows:layer"] and d["ok"] is False and "limit" in d["error"]


def test_the_whole_layer_is_read_page_by_page_to_its_count(tmp_path, monkeypatch):
    t = Layer(monkeypatch)
    monkeypatch.setattr(SEWAGE, "PAGE", 100)
    rc, d = run(tmp_path)
    assert t.seen == ["meta", "count:layer"] + ["rows:layer"] * 4 and d["ok"] is True
    assert {r["source_record_id"] for r in d["records"]} == KEPT


def _without(doc, no):
    d = copy.deepcopy(doc)
    d["features"] = [f for f in d["features"] if f["attributes"]["OERS_No"] != no]
    return d


def _cut(doc, n):
    d = copy.deepcopy(doc)
    keep = sorted({f["attributes"]["OERS_No"] for f in d["features"]})[:n]
    d["features"] = [f for f in d["features"] if f["attributes"]["OERS_No"] in keep]
    return d


def _bad(field, value):
    def f(doc):
        d = copy.deepcopy(doc)
        d["features"][-1]["attributes"][field] = value
        return d
    return f


def _repeat(doc):
    d = copy.deepcopy(doc)
    d["features"][-1]["attributes"]["OBJECTID"] = d["features"][0]["attributes"]["OBJECTID"]
    return d


def _dropped(doc):
    d = copy.deepcopy(doc)
    d["fields"] = [f for f in d["fields"] if f["name"] != "Situation"]
    return d


@pytest.mark.parametrize("what,doc,counts", [
    ("a count above its rows", lambda d: d, {"layer": 400}),
    ("a count under its rows", lambda d: d, {"layer": 10}),
    ("no OERS_No", _bad("OERS_No", " "), {}),
    ("a date that is no date", _bad("Date2", "bad-date"), {}),
    ("a date with no such month", _bad("Date2", "2024-99-25"), {}),
    ("a text field as an object", _bad("Situation", {"unexpected": "format"}), {}),
    ("a point as text", _bad("Lat_DD", "44.5"), {}),
    ("a figure that is no number", _bad("Q_released_gal", float("inf")), {}),
    ("a field dropped", _dropped, {}),
    ("a repeated OBJECTID", _repeat, {})])
def test_a_failed_or_relaid_read_keeps_the_saved_records(tmp_path, monkeypatch, what, doc, counts):
    t = Layer(monkeypatch)
    rc, good = run(tmp_path)
    t.doc, t.counts, t.edit = doc(answer()), counts, EDIT + 1
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")
    assert d["ok"] is False, what
    assert {r["event_id"] for r in d["records"]} == {r["event_id"] for r in good["records"]}, what
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"]), what


def test_a_short_read_is_refused_and_an_incident_gone_keeps_its_record(tmp_path, monkeypatch):
    t = Layer(monkeypatch)
    run(tmp_path)
    t.doc, t.edit = _cut(answer(), 90), EDIT + 1               # 90 of 109 incidents: under nine tenths
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")
    assert d["ok"] is False and len(d["records"]) == len(KEPT)
    t.doc, t.edit = _without(answer(), "2024-2518"), EDIT + 2
    rc, d = run(tmp_path, "2026-12-25T12:00:00Z")
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert d["ok"] is True and set(recs) == KEPT
    assert recs["2024-2518"]["raw"]["no_longer_listed_since"] == "2026-12-25"
    assert d["meta"]["no_longer_listed"] == ["2024-2518"]


def test_a_redirect_an_oversized_or_unreadable_answer_is_a_failed_read(monkeypatch):
    for resp in (Resp(b"", 302, redirect=True), Resp(b"{}", headers={"Content-Length": str(O.MAX_BYTES + 1)}),
                 Resp(b"x" * 10), Resp(b"[1]"), Resp(b"", 503), Resp(b'{"error": {"message": "secret text"}}')):
        monkeypatch.setattr(O, "http_get", lambda url, **kw: resp)
        with pytest.raises(Exception) as e:
            O.read_layer(O.Requests(None), O.Clock())
        assert "x" * 10 not in str(e.value) and "secret text" not in str(e.value)


def test_the_sewage_reader_sends_the_same_request():
    assert SEWAGE.query_params(SEWAGE.WHERE, 0) == {"where": SEWAGE.WHERE, "outFields": "*", "orderByFields": "OBJECTID",
                                                    "returnGeometry": "false", "resultOffset": 0,
                                                    "resultRecordCount": SEWAGE.PAGE, "f": "json"}


# ---------------------------------------------------------------- the status build

def build(records, monkeypatch):
    monkeypatch.setattr(SB, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return SB.build(now=NOW, write=False, state_outlines=_ma(), **w)


def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def test_status_a_yes_on_a_named_water_takes_the_farm_caution_and_a_complaint_colours_nothing(recs, monkeypatch):
    out, _, _ = recs
    r = moved(out["2024-2518"], reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name",
              lat=None, lon=None)
    st, _ = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"
    c = moved(out["2023-1018"], reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name",
              lat=None, lon=None)
    assert SB.event_intervals(c, "MA", NOW) == []


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_the_register_row_and_the_step_list_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{O.SOURCE_ID}.yaml").read_text()
    assert f'id: "{O.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src and 'states: ["OR"]' in src
    assert "March 27, 2025" in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert O.SOURCE_ID in law["OR"]["read_by_site"]
    assert law["OR"]["published_text"].endswith("public archive of individual spill reports ends March 27, 2025.")
    assert any(x["url"] == O.LAYER for x in law["OR"]["sources"])
    reg = json.loads((root / "data" / "notice-channels" / "or.json").read_text())
    rows = reg["channels"] if isinstance(reg, dict) else reg
    assert any(O.SOURCE_ID in (r.get("sources") or []) for r in rows)
    assert "or_deq_oers_spills_farm (DEQ's OERS spill archive" in (root / "Makefile").read_text()
