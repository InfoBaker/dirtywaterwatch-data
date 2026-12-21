"""Iowa DNR field-office spill records of manure and poultry litter (ingest/ia_dnr_focomp_spills.py): farm waste
releases. The pages in fixtures/ia_focomp_spills/ are real reads of programs.iowadnr.gov (2026-12-21), kept whole but
for the form's anti-forgery token, replaced in each by the fixed value DUMMY-FORM-TOKEN-FOR-TESTS: the spill search
page, the search answers for Manure (received in 2026) and Poultry litter (all years, and the empty answer for 2026),
and seven spill pages (the medium Surface Water, a narrative that denies any water, a named creek, two materials, an
open spill, a fish kill, an anonymous report). Run from pipeline/: python -m pytest tests/test_ia_focomp_spills.py -q
"""
from __future__ import annotations

import json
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
SPILLS = ("212039", "210370", "219092", "193853", "219194", "209322", "218352")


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
    assert r["farm"]["animal"] == "not stated" and "animal_basis" not in r["farm"]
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


def test_the_budget_takes_what_the_bypass_reader_left_this_hour(tmp_path):
    f = tmp_path / "bypass.json"
    f.write_text(json.dumps({"fetched_at": "2026-12-21T14:40:00Z", "meta": {"reports_read": 0}}))
    # while the history is unread: 30 pages, with or without the bypass reader's leftovers
    assert S.page_budget(AT, f, state=_state()) == (30, 0) == (S.PAGE_BUDGET, 0)
    assert S.page_budget(AT, f, state={"spills": {"1": {"read_at": AT}, "2": {"unread_failing": AT}}})[0] > 30
    f.write_text(json.dumps({"fetched_at": "2026-12-21T14:40:00Z", "meta": {"reports_read": 12}}))
    assert S.page_budget(AT, f) == (S.PAGE_BUDGET + F.REPORT_BUDGET - 12, F.REPORT_BUDGET - 12)
    f.write_text(json.dumps({"fetched_at": "2026-12-21T11:00:00Z", "meta": {"reports_read": 0}}))   # an older run
    assert S.page_budget(AT, f) == (S.PAGE_BUDGET, 0)
    assert S.page_budget(AT, tmp_path / "none.json") == (S.PAGE_BUDGET, 0)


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
    extra = text.replace("</table>", '<a href="/focomp/Detail/Spill?staffActionId=999999">View</a></table>', 1)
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
