"""TCEQ's complaints about animal production operations handled by its water programs
(ingest/tx_tceq_complaints_livestock.py): farm waste complaints. fixtures/tx_tceq_complaints_livestock/rows.json is cut
from the answer of data.texas.gov (2026-12-23) to the reader's query (985 rows, 854 complaints received 2002 to 2026):
every row of the complaints received from 2023 on, of four older ones (23531, 25520, 36559, 37594) and of every tenth
other complaint (214 rows, 175 complaints; every field of a row as served), with each telephone number and e-mail
address replaced by a dummy of the same form (555-01xx, @example.org).
Run from pipeline/: python -m pytest tests/test_tx_tceq_complaints_livestock.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from common import DATA_DIR  # noqa: E402
from ingest import socrata_query as Q  # noqa: E402
from ingest import tx_tceq_complaints_livestock as T  # noqa: E402
from ingest.echo_pacing import Requests  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, iso, tmp_events, world  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "tx_tceq_complaints_livestock"
AT = "2026-12-23T16:00:00Z"
ROWS = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(Q, "http_get", refuse)
    monkeypatch.setattr(Q.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    T.fold(state, T.saved_answer(str(FIX / "rows.json")), AT)
    out, left, ids = T.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, ids, state


def rows_of(key: str) -> list[dict]:
    return [r for r in ROWS if r["incid_track_num"] == key]


def one(rows: list[dict], **kw) -> dict | None:
    rs = [{**r, **kw} for r in rows]
    r, _ = T.record(rs[0]["incid_track_num"], {"rows": rs, "first_seen_at": AT, "last_seen_at": AT}, AT)
    return r


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_reads_whole_and_keeps_the_complaints_about_waste_or_a_release(recs):
    out, left, ids, state = recs
    assert len(state["complaints"]) == 175 and state["table"]["rows"] == 214
    assert len(out) == 71 and sum(1 for r in out.values() if r["raw"]["received_date"] >= "2023") == 24
    assert left == {"aquaculture": 4, "carcasses": 3, "drinking_water_system": 24, "no_allegation": 3,
                    "no_waste_or_water_named": 21, "odour_flies_or_dust": 49}
    assert {r["raw"]["allegation_class"] for r in out.values()} == {"water_or_release", "livestock_waste"}
    assert sum(len(v) for v in ids.values()) == 104
    assert all(r["event_id"] == f"tx-tceq-complaints-livestock:{k}" for k, r in out.items())


def test_no_point_no_start_and_a_complaint_names_no_water(recs):
    out, _, _, _ = recs
    kinds = {k: (r["farm"]["record_kind"], r["farm"]["water_reached"]) for k, r in out.items()}
    assert sum(1 for v in kinds.values() if v[0] == "agency_record") == 4
    assert sum(1 for v in kinds.values() if v == ("agency_record", "yes")) == 2
    assert kinds["41837"] == ("agency_record", "no") and kinds["131995"] == ("complaint", "not stated")
    assert kinds["15707"] == ("complaint", "not stated")      # undecided (T.UNDECIDED)
    for r in out.values():
        assert r["event_type"] == "farm_release" and r["status"] == "unknown"
        assert r["lat"] is None and r["lon"] is None
        assert r["started_at"] is None and r["ended_at"] is None and r["time_precision"] == "day"
        if r["farm"]["record_kind"] == "complaint":
            assert r["farm"]["water_reached"] != "yes" and r["waterbody_text"] is None
            assert "water_reached_words" not in r["farm"] and "reached_water" not in r["raw"]
        elif r["farm"]["water_reached"] == "yes":
            assert r["raw"]["reached_water"] is True and r["farm"]["water_reached_words"]
        assert r["raw"]["record_kind_basis"]


def test_the_received_date_is_the_day_on_texas_clock(recs):
    out, _, _, _ = recs
    assert out["432437"]["reported_at"] == "2024-10-09T00:00:00-05:00"
    assert out["451640"]["reported_at"] == "2026-01-12T00:00:00-06:00"
    assert out["432437"]["raw"]["time_zone"] == "America/Chicago"
    # the start and end dates follow the receipt: raw only, never a time of the release
    assert out["432437"]["raw"]["incident_start_date"] == "2024-10-10" and out["432437"]["started_at"] is None


def test_every_county_reads_texas_clock_america_chicago():
    r = one(rows_of("432437"), county="EL PASO")
    assert r["reported_at"] == "2024-10-09T00:00:00-05:00" and r["raw"]["time_zone"] == "America/Chicago"
    assert r["raw"]["county"] == "El Paso County"


def test_older_complaints_read_as_the_newer_ones(recs):
    out, _, _, _ = recs
    r = out["36559"]
    assert r["reported_at"] == "2004-03-17T00:00:00-06:00" and r["started_at"] is None
    assert r["raw"]["incident_start_date"] == "2004-01-20" and r["raw"]["notice_type_words"] == "Notice of Violation"
    assert r["farm"]["facility_as_written"] == "OMAR AVILEZ FARM" and r["raw"]["county"] == "Erath County"
    assert out["23531"]["raw"]["incident_start_date"] == "1997-05-14" and out["23531"]["started_at"] is None
    assert len(out["37594"]["raw"]["rows"]) == 2 and "notice_type" not in out["37594"]["raw"]


# ---------------------------------------------------------------- which complaints are kept

@pytest.mark.parametrize("text,cls", [
    ("The complainant alleges a discharge of wastewater into a creek in Hopkins County.", "water_or_release"),
    ("The complainant alleges that the facility's ponds are overflowing into a nearby ditch.", "water_or_release"),
    ("Complainant alleges RCS/Lagoon overflowing and polluting surface water.", "water_or_release"),
    ("Complainant alleges wastewater running across County Road 344.", "water_or_release"),
    ("Multiple complainants alleged facilities are causing an odor nuisance.  One complainant alleged odor nuisance "
     "and water quality concerns.", "water_or_release"),
    ("alleging improper manure storage.", "livestock_waste"),
    ("Complainant alleges improper waste application to fields.", "livestock_waste"),
    ("Complainant alleges strong odors from animal feeding operation.", "odour_flies_or_dust"),
    ("a complaint was received alleging strong odors from slurry application.", "odour_flies_or_dust"),
    ("The complainants alleged a manure odor is causing an odor nuisance.", "odour_flies_or_dust"),
    ("Complainant alleged excessive flies at the facility.", "odour_flies_or_dust"),
    ("The complainant alleges an excessive amount of dust is being produced by the feedyard.", "odour_flies_or_dust"),
    ("The complainant alleges the feedyard is putting dead cattle in a pit.", "carcasses"),
    ("The complainant alleges that the facility is not properly disposing of cattle.", "carcasses"),
    ("received a complaint alleging unauthorized activity.", "no_waste_or_water_named"),
    ("The complainant alleges that the feedlot is overcrowded.", "no_waste_or_water_named"),
])
def test_the_class_of_an_allegation(text, cls):
    row = {"pgm_name": "WATER QUALITY - HIGH LEVEL", "naics_cd": "112120", "incid_desc": text}
    assert T.complaint_class([row]) == cls


@pytest.mark.parametrize("key,cls", [("427634", "drinking_water_system"), ("442489", "aquaculture"),
                                     ("464412", "carcasses"), ("393977", "no_waste_or_water_named"),
                                     ("398646", "odour_flies_or_dust")])
def test_a_complaint_of_another_class_is_left_out_and_counted(recs, key, cls):
    out, _, ids, _ = recs
    assert key not in out and key in ids[cls]
    assert one(rows_of(key)) is None


def test_the_same_words_under_the_water_quality_program_are_kept():
    rows = [{**r, "pgm_name": "WATER QUALITY - HIGH LEVEL"} for r in rows_of("427634")]
    assert T.complaint_class(rows) == "water_or_release" and one(rows) is not None


def test_a_complaint_with_no_allegation_is_left_out(recs):
    out, _, ids, _ = recs
    assert "449922" not in out and "449922" in ids["no_allegation"]
    assert T.complaint_class([{"naics_cd": "112120", "pgm_name": "WATER QUALITY - HIGH LEVEL"}]) == "no_allegation"


# ---------------------------------------------------------------- the record's fields

def test_a_notice_of_violation_alone_stays_a_complaint_with_tceqs_words(recs):
    out, _, _, _ = recs
    r = out["467598"]
    assert r["farm"]["record_kind"] == "complaint"
    assert r["raw"]["notice_type"] == "NOV" and r["raw"]["notice_type_words"] == "Notice of Violation"
    assert r["raw"]["notice_type_field"].startswith("Type of notice the regulated entity received")
    noe = one(rows_of("467598"), notice_type="NOE")
    assert noe["farm"]["record_kind"] == "complaint" and noe["raw"]["notice_type_words"] == "Notice of Enforcement"
    assert "notice_type" not in out["432437"]["raw"]


# ---------------------------------------------------------------- the record kind, by who speaks (shared who_speaks)
# the rows of 432437 (a complaint of 2024, Region 5) with the allegation, TCEQ's comment and action written for the case

ALLEGES = "The complainant alleges a discharge of wastewater into Example Creek from the dairy."
NOTHING = "No violations were documented during the investigation."


def made(desc: str = ALLEGES, comment: str | None = NOTHING, action: str | None = None, **kw) -> dict:
    return one(rows_of("432437"), incid_desc=desc, incid_comment=comment, incid_action=action, **kw)


def kind(r: dict) -> tuple:
    return r["farm"]["record_kind"], r["farm"]["water_reached"], r["waterbody_text"]


def test_tceqs_own_finding_is_the_agencys_record(recs):
    out, _, _, _ = recs
    r = out["80577"]            # TCEQ's investigator: "The water flowed into an unnamed tributary to Willow Creek ..."
    assert kind(r) == ("agency_record", "yes", "unnamed tributary to Willow Creek")
    assert r["raw"]["record_kind_basis"].startswith("TCEQ's own words record what its investigators saw")
    assert "unnamed tributary to Willow Creek" in r["farm"]["water_reached_words"]
    r = made(action="Upon arrival the investigators observed wastewater discharging from the RCS into Example Creek.")
    assert kind(r) == ("agency_record", "yes", "Example Creek")
    r = made(action="The investigators traced the discharge back to the retention control structure.")
    assert kind(r) == ("agency_record", "not stated", None)
    assert "traced the discharge" in r["raw"]["record_kind_basis"]


def test_tceqs_finding_of_tailwater_off_the_lmu_with_its_denial_of_the_pond_is_the_agencys_record_and_a_no(recs):
    out, _, _, _ = recs
    r = out["41837"]            # the complaint told in TCEQ's comment ("... going into a lake") decides nothing
    assert kind(r) == ("agency_record", "no", None)
    assert "The investigation found tailwater run-off leaving the LMU" in r["raw"]["record_kind_basis"]
    assert r["farm"]["water_reached_words"] == r["raw"]["_no_water_reason"] == "the run-off had not entered the pond"


def test_stormwater_through_a_sluice_gate_with_no_wastewater_stays_a_complaint(recs):
    out, _, _, _ = recs
    # TCEQ: "the source of the water was stormwater ... No wastewater appeared to be in the water"
    r = out["131995"]
    assert kind(r) == ("complaint", "not stated", None) and "undecided" not in r["raw"]
    assert r["raw"]["record_kind_basis"].startswith("the complainant's account, with no finding of a release")
    assert "No wastewater appeared to be in the water" in r["raw"]["action"]


# (allegation, comment, action) of three complaints as written, whole or the sentences that decide (data.texas.gov,
# read 2026-12-25), which the shared rules read as TCEQ's record and which UNDECIDED holds as complaints
HELD = {
    "15707": ("In the letter received on 02/11/03, the complainant alleges that one of the dairies is polluting the "
              "water in Dement Creek.",
              "The facility was sent to the Enforcement Division on February 5, 2003, for unauthorized discharges "
              "into Dement Creek as well as several other violations.   No violations will be added at this time.  "
              "The Enforcement Division will order corrective actions.",
              "On March 4, 2003, the investigator walked up Dement Creek from the freshwater pond to the property line "
              "near CR 4453.  There were no discharges into Dement Creek at the time of the investigation."),
    "91871": ("THE LAGOON OVERFLOWED AND DISCHARGED INTO BIG CREEK SEVERAL TIMES THE WEEK OF 05/21/07.",
              "An NOV will be mailed to the facility. The violations include; inadequate freeboard, failing to "
              "maintain freeboard records and unpolluted water allowed to flow into the retention structure( "
              "gutters on a freestall barn flow into the RCS).",
              "The RCS was without freeboard and was at the point of breaching the dam. A heavy rain was falling "
              "during the investigation. Rob Cook, with the SWQM program made field tests of runoff water leaving "
              "the facility and entering Big Creek. The parameters recorded at the time of the investigation "
              "indicated that the runoff measured had minimum impact on the creek."),
    "115136": ("ALLEGES VEREECKEN  DAIRY WHILE IRRIGATING AN LMU ALLOWED DAIRY WASTE TO DISCHARGE FROM THE PROPERTY "
               "AND DRAIN INTO STOCK POND.",
               None,
               "An investigation was conducted on 09/25/2008. LMUs of question were observed. Wastewater was observed "
               "standing in pools across the LMU in a trail leading onto a neighbor's property.\n\nThis was a repeat "
               "violation and was referred to enforcement."),
}


@pytest.mark.parametrize("key", sorted(HELD))
def test_an_undecided_complaint_stays_a_complaint_with_tceqs_words_and_the_reason(key):
    desc, comment, action = HELD[key]
    rows = [{**rows_of("432437")[0], "incid_desc": desc, "incid_comment": comment, "incid_action": action}]
    # the shared rules read it as TCEQ's record: under another number it is one
    other = one(rows)
    assert other["farm"]["record_kind"] == "agency_record" and "undecided" not in other["raw"]
    r = one([{**rows[0], "incid_track_num": key}])
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] != "yes"
    assert r["waterbody_text"] is None and "water_reached_words" not in r["farm"]
    words, reason = T.UNDECIDED[key]
    assert r["raw"]["undecided"] == {"tceq_words": list(words), "reason": reason, "words_found": True,
                                     "read_as_tceqs_record": True}
    assert r["raw"]["record_kind_basis"].startswith("the complainant's account; TCEQ's comment and action leave")
    assert all(f'"{w}"' in r["raw"]["record_kind_basis"] for w in words)
    assert r["raw"]["allegation"] == T.clean(desc) and r["raw"]["description_label"] == T.DESCRIPTION_LABEL


def test_the_fixtures_undecided_complaint_is_held_on_tceqs_rows(recs):
    out, _, _, _ = recs
    r = out["15707"]            # TCEQ's rows as served: the shared rules read a referral made before the complaint
    assert T.kind_of(rows_of("15707"))[:2] == ("agency_record", "agency")
    assert kind(r) == ("complaint", "not stated", None) and r["raw"]["undecided"]["words_found"] is True
    assert "Dement Creek" in r["raw"]["_water_words"]


def test_an_undecided_entry_the_row_no_longer_bears_out_is_read_again_and_still_held(tmp_path):
    desc, comment, action = HELD["91871"]
    base = {**rows_of("432437")[0], "incid_track_num": "91871", "incid_desc": desc}
    # TCEQ rewrites its comment: the quoted words are gone, the record stays a complaint and is listed to read again
    r = one([{**base, "incid_comment": "An NOV will be mailed to the facility.", "incid_action": action}])
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["undecided"]["words_found"] is False
    # the shared rules no longer read it as TCEQ's: still listed, the shared rules' basis kept
    rows = [{**base, "incid_comment": comment, "incid_action": None}]
    r = one(rows)
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["undecided"]["read_as_tceqs_record"] is False
    _, case, words = T.kind_of(rows)
    assert case in ("other", None) and r["raw"]["record_kind_basis"] == T.KIND_BASIS[case].format(words=words)
    rows = [{**base, "incid_comment": "An NOV will be mailed to the facility.", "incid_action": action},
            {**rows_of("432437")[0], "incid_track_num": "15707", "incid_desc": HELD["15707"][0],
             "incid_comment": HELD["15707"][1], "incid_action": HELD["15707"][2]}]
    (tmp_path / "rows.json").write_text(json.dumps(rows))
    assert T.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "o.json"),
                   "--raw-dir", str(tmp_path / "raw"), "--file", str(tmp_path / "rows.json")]) == 0
    meta = json.loads((tmp_path / "o.json").read_text())["meta"]
    assert meta["undecided"] == ["15707", "91871"] and meta["undecided_to_read_again"] == ["91871"]
    assert meta["record_kinds"] == {"agency_record": 0, "complaint": 2}


def test_the_undecided_list_is_numbers_and_words_never_a_pattern():
    assert set(T.UNDECIDED) == {"15707", "91871", "115136"}
    for key, (words, reason) in T.UNDECIDED.items():
        assert key.isdigit() and words and all(isinstance(w, str) and w for w in words) and reason


def test_the_complainants_account_alone_is_a_complaint_and_its_water_no_yes():
    r = made()
    assert kind(r) == ("complaint", "not stated", None) and "water_reached_words" not in r["farm"]
    assert r["raw"]["record_kind_basis"].startswith("the complainant's account, with no finding of a release")
    # the complainant's words told again in TCEQ's comment decide nothing
    r = made(comment="The complainant stated wastewater was entering Example Creek from the dairy.")
    assert kind(r) == ("complaint", "not stated", None)
    # a finding the investigators did not make is none
    r = made(action="The investigator did not observe any discharge into Example Creek.")
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] != "yes"


def test_a_complaint_never_takes_a_yes():
    rows = [{**rows_of("432437")[0], "incid_action": "Investigators observed wastewater entering Example Creek."}]
    assert T.water_of(rows, "agency_record")["answer"] == "yes"
    w = T.water_of(rows, "complaint")
    assert w["answer"] == "not stated" and w["waterbody_text"] is None and "Example Creek" in w["hedged_words"]


def test_a_staff_sentence_of_the_allegation_is_tceqs_and_a_complainants_is_not():
    r = made("Investigators responded to the complaint and observed wastewater entering Example Creek.", None)
    assert kind(r) == ("agency_record", "yes", "Example Creek")
    r = made("The complainant observed wastewater entering Example Creek from the dairy.", None)
    assert kind(r) == ("complaint", "not stated", None)


def test_the_partys_own_report_is_the_agencys_record(recs):
    out, _, _, _ = recs
    r = out["102137"]           # "Self Reported discharge from an LMU due to equipment failure."
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["record_kind_basis"] == ("the responsible party's own report of its release, in TCEQ's record: "
                                             "\"Self Reported\"")
    r = made("The operator called to report a discharge of wastewater from the lagoon.", None)
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    r = made("The complainant called to report a discharge of wastewater from the lagoon.", None)
    assert r["farm"]["record_kind"] == "complaint"


def test_an_officials_own_report_is_the_agencys_record_and_a_relayed_one_a_complaint():
    # the shared official_report decides: an official who is not TCEQ's staff reports what he or she saw
    r = made("A Smith County deputy observed manure from the dairy spilled on County Road 12.")
    assert kind(r) == ("agency_record", "not stated", None)
    assert r["raw"]["record_kind_basis"] == "an official's own report, in TCEQ's record: \"County deputy observed\""
    assert T.kind_of([{"incid_comment": "The county road crew observed wastewater flowing from the dairy onto County "
                                        "Road 12."}])[:2] == ("agency_record", "official")
    assert made("TxDOT reported manure spilled on FM 219 from a truck leaving the dairy.")["farm"]["record_kind"] == (
        "agency_record")
    # an official who tells another's account, or passes on a caller's, is no official's own report
    r = made("The sheriff reported that a citizen saw manure entering the creek.")
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["record_kind_basis"].startswith("the complainant's")
    r = made("TxDOT reported manure spilled into Bear Creek. A motorist called it in.")
    assert kind(r) == ("complaint", "not stated", None)
    assert set(T.KIND) == set(T.KIND_BASIS) >= {"agency", "party", "official", "other", None}


def test_a_notice_counts_only_through_tceqs_words_of_the_release():
    r = made(comment="An NOV will be issued for failure to amend the permit.", notice_type="NOV")
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["notice_type"] == "NOV"
    r = made(comment="Due to the serious nature of the violation, the matter will be referred for enforcement.",
             action="Investigators found the RCS overflowing into Example Creek.", notice_type="NOE")
    assert kind(r) == ("agency_record", "yes", "Example Creek")


def test_a_row_that_does_not_say_who_spoke_stays_a_complaint():
    r = made("Notification of a discharge was received in the regional office.", None)
    assert kind(r) == ("complaint", "not stated", None)
    assert r["raw"]["record_kind_basis"] == T.KIND_BASIS[None]


def test_the_regions_office_is_the_agency():
    rows = [{"region_for_rn": "REGION 05 - TYLER"}]
    assert T.office_names(rows) == ("TCEQ", "investigator", "REGION 05 - TYLER", "REGION 05", "Region 5",
                                    "TYLER Regional Office", "TYLER Region Office", "TYLER Office")
    assert T.office_names([{"region_for_rn": None}]) == T.AGENCY
    found = "The Tyler Regional Office documented a discharge from the retention control structure."
    assert made(action=found)["farm"]["record_kind"] == "agency_record"
    # another region's office is no subject of TCEQ's for this row
    assert made(action=found, region_for_rn="REGION 04 - DFW METROPLEX")["farm"]["record_kind"] == "complaint"


def test_the_allegation_is_the_records_description_labelled_the_complainants(recs):
    from export import detail as D
    out, _, _, _ = recs
    for k in ("80577", "432437"):
        r = out[k]
        assert r["raw"]["allegation"] and r["raw"]["description_label"] == T.DESCRIPTION_LABEL
        assert D.detail_of(r)["description"] == r["raw"]["allegation"]
    assert D.detail_of(out["432437"]) == {"description": "The complainant alleges a discharge of wastewater into a "
                                                         "creek in Hopkins County."}
    assert D.detail_of({**out["432437"], "raw": {**out["432437"]["raw"], "allegation": None}}) == {}


def test_the_operation_as_written_and_every_entity_in_raw(recs):
    out, _, _, _ = recs
    r = out["432437"]
    assert r["farm"]["facility_as_written"] == "WJ DAIRY"
    assert r["raw"]["regulated_entities"] == [{"rn": "RN102336575", "name": "WJ DAIRY"}]
    assert r["raw"]["allegation"] == "The complainant alleges a discharge of wastewater into a creek in Hopkins County."
    assert r["discharger_name"] is None and r["npdes_permit"] is None
    two = one(rows_of("432437") + [{**rows_of("432437")[0], "rn": "RN100000001", "reg_ent_name": "SECOND NAME"}])
    assert two["farm"]["facility_as_written"] == "WJ DAIRY"
    assert [e["name"] for e in two["raw"]["regulated_entities"]] == ["WJ DAIRY", "SECOND NAME"]
    # a complaint with no entity names none
    none = one(rows_of("467021"))
    assert "facility_as_written" not in none["farm"] and none["raw"]["regulated_entities"] == []


def test_a_complaint_on_two_rows_for_two_naics_codes_is_one_record(recs):
    out, _, _, _ = recs
    r = out["397914"]
    assert len(r["raw"]["rows"]) == 2 and r["raw"]["naics_codes"] == ["112210", "11221"]
    assert r["farm"]["animal"] == "swine" and r["farm"]["animal_basis"] == 'the NAICS code: "112210", "11221"'


@pytest.mark.parametrize("codes,animal", [(["112120"], "cattle"), (["112112"], "cattle"), (["11221"], "swine"),
                                          (["112310"], "poultry"), (["112120", "112310"], "mixed"),
                                          (["112990"], "not stated")])
def test_the_animal_from_the_naics_code(codes, animal):
    rows = [{"naics_cd": c} for c in codes]
    assert T.animal_from(rows, None)[0] == animal


def test_the_animal_from_the_name_when_the_code_names_none():
    assert T.animal_from([{"naics_cd": "112990"}], "EXAMPLE DAIRY")[0] == "cattle"


# ---------------------------------------------------------------- saved state

def test_a_second_read_neither_duplicates_nor_loses(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    T.fold(st, T.saved_answer(str(FIX / "rows.json")), "2026-12-24T16:00:00Z")
    out, _, _ = T.records(st, "2026-12-24T16:00:00Z")
    assert len(st["complaints"]) == 175 and len(out) == 71
    assert not any(c.get("earlier_rows") for c in st["complaints"].values())


def test_a_complaint_gone_from_the_table_keeps_its_record(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    later = "2026-12-24T16:00:00Z"
    T.fold(st, {"count": 213, "rows": [r for r in ROWS if r["incid_track_num"] != "432437"]}, later)
    out = {r["source_record_id"]: r for r in T.records(st, later)[0]}
    assert out["432437"]["raw"]["no_longer_listed_since"] == "2026-12-24"
    assert out["432437"]["raw"]["last_seen_in_source"] == "2026-12-23"
    T.fold(st, T.saved_answer(str(FIX / "rows.json")), "2026-12-25T16:00:00Z")
    assert "no_longer_listed_since" not in {r["source_record_id"]: r for r in T.records(st, AT)[0]}["432437"]["raw"]


def test_a_row_a_complaint_no_longer_holds_is_kept_and_read(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    rows = [r for r in ROWS if not (r["incid_track_num"] == "397914" and r["naics_cd"] == "11221")]
    T.fold(st, {"count": len(rows), "rows": rows}, "2026-12-24T16:00:00Z")
    r = {x["source_record_id"]: x for x in T.records(st, AT)[0]}["397914"]
    assert [x["naics_cd"] for x in r["raw"]["rows_from_an_earlier_read"]] == ["11221"]
    assert r["raw"]["naics_codes"] == ["112210", "11221"]


def test_a_short_answer_is_refused_and_the_saved_complaints_stay(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    keep = sorted({r["incid_track_num"] for r in ROWS})[:140]
    with pytest.raises(Q.QueryError, match="short answer"):
        T.fold(st, {"count": 1, "rows": [r for r in ROWS if r["incid_track_num"] in keep]}, "2026-12-24T16:00:00Z")
    assert st == state
    with pytest.raises(Q.QueryError, match="no row"):
        T.fold(st, {"count": 0, "rows": []}, "2026-12-24T16:00:00Z")
    # the same complaints on fewer rows: the rows are counted too
    one_each = list({r["incid_track_num"]: r for r in ROWS}.values())
    with pytest.raises(Q.QueryError, match="rows where the last read held 214"):
        T.fold(st, {"count": len(one_each), "rows": one_each}, "2026-12-24T16:00:00Z")
    assert st == state
    # a few complaints fewer than the last read is taken
    keep = sorted({r["incid_track_num"] for r in ROWS})[:170]
    T.fold(st, {"count": 1, "rows": [r for r in ROWS if r["incid_track_num"] in keep]}, "2026-12-24T16:00:00Z")
    assert sum(1 for c in st["complaints"].values() if c.get("gone_at")) == 5


@pytest.mark.parametrize("field", ["incid_rcvd_dt", "media_cd", "naics_cd", "incid_desc", "pgm_name"])
def test_a_renamed_or_emptied_column_is_refused(recs, field):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    rows = [{(f"{k}_new" if k == field else k): v for k, v in r.items()} for r in ROWS]
    with pytest.raises(Q.QueryError, match=f"fills {field} on fewer rows"):
        T.fold(st, {"count": len(rows), "rows": rows}, "2026-12-24T16:00:00Z")
    assert st == state


# ---------------------------------------------------------------- the network

class Answer:
    def __init__(self, body: bytes, status: int = 200, redirect: bool = False, headers: dict | None = None):
        self.body, self.status_code, self.is_redirect = body, status, redirect
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error: secret text for url")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


def serve(monkeypatch, answers: list):
    calls = []

    def get(url, **kw):
        calls.append((url, kw.get("params")))
        return answers.pop(0)
    monkeypatch.setattr(Q, "http_get", get)
    return calls


def test_a_read_asks_the_count_then_every_page(monkeypatch):
    body = (FIX / "rows.json").read_bytes()
    calls = serve(monkeypatch, [Answer(b'[{"n":"214"}]'), Answer(body)])
    counter = Requests(None)
    read = T.read_table(counter)
    assert read["count"] == 214 and len(read["rows"]) == 214 and counter.made == 2
    assert calls[0][1] == {"$select": "count(*) AS n", "$where": T.WHERE}
    assert calls[1][1] == {"$where": T.WHERE, "$order": "incid_track_num, :id", "$limit": "5000", "$offset": "0"}
    assert "starts_with(naics_cd,'112')" in T.WHERE and "media_cd='WATER'" in T.WHERE
    assert "incid_rcvd_dt >= '2000-01-01T00:00:00'" in T.WHERE


def test_a_query_longer_than_a_page_is_read_page_by_page(monkeypatch):
    monkeypatch.setattr(Q, "PAGE_ROWS", 100)
    pages = [ROWS[:100], ROWS[100:200], ROWS[200:]]
    calls = serve(monkeypatch, [Answer(b'[{"n":"214"}]')] + [Answer(json.dumps(p).encode()) for p in pages])
    read = T.read_table(Requests(None))
    assert len(read["rows"]) == 214 and [c[1]["$offset"] for c in calls[1:]] == ["0", "100", "200"]
    serve(monkeypatch, [Answer(b'[{"n":"214"}]'), Answer(json.dumps(ROWS[:100]).encode()),
                        Answer(json.dumps(ROWS[100:150]).encode())])
    with pytest.raises(Q.QueryError, match="short answer"):
        T.read_table(Requests(None))
    serve(monkeypatch, [Answer(b'[{"n":"150"}]'), Answer(json.dumps(ROWS[:100]).encode()),
                        Answer(json.dumps(ROWS[100:200]).encode())])
    with pytest.raises(Q.QueryError, match="changed answer"):
        T.read_table(Requests(None))


def test_a_read_past_the_time_limit_is_not_used(monkeypatch):
    serve(monkeypatch, [Answer(b'[{"n":"214"}]'), Answer((FIX / "rows.json").read_bytes())])
    with pytest.raises(Q.QueryError, match="time limit"):
        T.read_table(Requests(None), deadline=0.0)


@pytest.mark.parametrize("answers,words", [
    ([Answer(b'[{"n":"215"}]'), Answer((FIX / "rows.json").read_bytes())], "short answer"),
    ([Answer(b'[{"n":"x"}]')], "holds no count"),
    ([Answer(b'{"error": true, "code": "query.soql.no-such-column", "message": "secret text"}')],
     "an error (query.soql.no-such-column)"),
    ([Answer(b"<html>secret text</html>")], "did not answer JSON"),
    ([Answer(b"", status=302, redirect=True)], "redirect"),
    ([Answer(b'[{"n":"1"}]'), Answer(b'[{"incid_track_num": "1", "incid_desc": 5}]')], "cannot read"),
    ([Answer(b'[{"n":"1"}]'), Answer(b'[{"incid_desc": "x"}]')], "without its incid_track_num"),
    ([Answer(b'[{"n":"1"}]'), Answer(b"[]", headers={"Content-Length": str(T.MAX_BYTES + 1)})], "more than"),
])
def test_an_answer_that_cannot_be_used_is_a_failed_read(monkeypatch, answers, words):
    serve(monkeypatch, answers)
    with pytest.raises(Q.QueryError) as e:
        T.read_table(Requests(None))
    assert words in str(e.value) and "secret" not in str(e.value)


@pytest.mark.parametrize("code", ["confidentialCredential123", "query.soql.Secret", "abc", "query." + "x" * 40])
def test_an_error_code_of_another_form_is_not_repeated(monkeypatch, code):
    serve(monkeypatch, [Answer(json.dumps({"error": True, "code": code, "message": "m"}).encode())])
    with pytest.raises(Q.QueryError) as e:
        T.read_table(Requests(None))
    assert str(e.value) == "the table answered an error"


def test_an_answer_still_arriving_at_the_time_limit_is_not_used(monkeypatch):
    clock = iter([0.0, 0.0, 0.0, 1000.0, 1000.0, 1000.0, 1000.0])
    monkeypatch.setattr(Q.time, "monotonic", lambda: next(clock, 1000.0))
    serve(monkeypatch, [Answer(b'[{"n":"214"}]'), Answer((FIX / "rows.json").read_bytes())])
    with pytest.raises(Q.QueryError, match="time limit"):
        T.read_table(Requests(None), deadline=10.0)


def test_a_body_that_passes_the_limit_while_it_is_received_is_dropped(monkeypatch):
    monkeypatch.setattr(T, "MAX_BYTES", 1000)
    serve(monkeypatch, [Answer(b'[{"n":"214"}]'), Answer((FIX / "rows.json").read_bytes())])
    with pytest.raises(Q.QueryError, match="passed 1000 bytes"):
        T.read_table(Requests(None))


def run(tmp_path, at, answers=None, monkeypatch=None):
    if answers is not None:
        serve(monkeypatch, answers)
    code = T.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
                   "--raw-dir", str(tmp_path / "raw")])
    return code, json.loads((tmp_path / "out.json").read_text())


def test_a_run_reads_once_a_day_and_a_failure_keeps_the_records(tmp_path, monkeypatch):
    body = (FIX / "rows.json").read_bytes()
    code, out = run(tmp_path, AT, [Answer(b'[{"n":"214"}]'), Answer(body)], monkeypatch)
    assert code == 0 and out["ok"] is True and len(out["records"]) == 71 and out["meta"]["requests"] == 2
    assert out["meta"]["by_year"]["2003"] == 5 and out["meta"]["left_out"]["an odor, flies or dust"] == 49
    assert out["meta"]["kept_classes"] == {"water_or_release": 62, "livestock_waste": 9}
    assert out["meta"]["record_kinds"] == {"agency_record": 4, "complaint": 67}
    assert out["meta"]["water_reached"] == {"yes": 2, "no": 1, "not stated": 68}
    assert out["meta"]["undecided"] == ["15707"] and out["meta"]["undecided_to_read_again"] == []
    code, out = run(tmp_path, "2026-12-23T20:00:00Z", [], monkeypatch)
    assert out["meta"]["requests"] == 0 and out["meta"]["table"]["note"] == "not due" and len(out["records"]) == 71
    code, out = run(tmp_path, "2026-12-24T17:00:00Z", [Answer(b"", status=500)], monkeypatch)
    assert out["ok"] is False and len(out["records"]) == 71 and "secret" not in json.dumps(out)
    code, out = run(tmp_path, "2026-12-24T18:00:00Z", [], monkeypatch)
    assert out["ok"] is False and "failed" in out["error"] and len(out["records"]) == 71


def test_a_failed_first_read_waits_its_interval(tmp_path, monkeypatch):
    code, out = run(tmp_path, AT, [Answer(b"", status=500)], monkeypatch)
    assert code == 1 and out["ok"] is False and out["meta"]["requests"] == 1
    code, out = run(tmp_path, "2026-12-23T17:00:00Z", [], monkeypatch)
    assert out["meta"]["requests"] == 0 and out["ok"] is False


# ---------------------------------------------------------------- the status build

TX_OUTLINE = {"TX": __import__("shapely.geometry", fromlist=["box"]).box(-106.7, 25.8, -93.5, 36.6)}
REAL_RULES = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))


def _build(records, monkeypatch):
    rules = copy.deepcopy(TEST_RULES)
    rules["yellow"]["by_event_type"]["farm_release"] = REAL_RULES["yellow"]["by_event_type"]["farm_release"]
    rules["farm"] = REAL_RULES["farm"]
    rules["live_states"] = ["MA", "TX"]
    monkeypatch.setattr(S, "_RULES", rules)
    w = world(tmp_events(records))
    return S.build(now=NOW, write=False, state_outlines=TX_OUTLINE, **w)


def test_status_a_complaint_is_listed_never_coloured_or_traced(recs, monkeypatch):
    out, _, _, _ = recs
    evs = [{**out[k], "reported_at": iso(NOW - 2 * H), "_fixture": False} for k in ("432437", "451955")]
    st, _ = _build(evs, monkeypatch)
    assert not any(n["event_id"].startswith(f"{T.SOURCE_ID}:") for n in st["needs_reach"])
    for e in evs:
        assert S.event_intervals(e, "TX", NOW) == []
        pl = st["placements"][e["event_id"]]
        assert pl["unconfirmed_complaint"]["label"] == "complaint, not confirmed" and "reach" not in pl
    assert st["counts"]["unconfirmed_complaint"] == 2


def test_status_tceqs_own_record_is_no_complaint(recs, monkeypatch):
    out, _, _, _ = recs
    evs = [{**out[k], "reported_at": iso(NOW - 2 * H), "_fixture": False} for k in ("80577", "432437")]
    st, _ = _build(evs, monkeypatch)
    assert "unconfirmed_complaint" not in st["placements"][evs[0]["event_id"]]
    assert "unconfirmed_complaint" in st["placements"][evs[1]["event_id"]]
    assert st["counts"]["unconfirmed_complaint"] == 1


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{T.SOURCE_ID}.yaml").read_text()
    assert f'id: "{T.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["TX"]' in y
    assert T.URL in y and "Notice of Violation (NOV)" in y and "farm waste complaint" in y
    assert "TCEQ organizational unit divided between Air, Waste, and Water" in y and "tdzs-qqjn.json" in y
    assert "tx_tceq_complaints_livestock (TCEQ's complaints" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert T.SOURCE_ID in law["TX"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "tx.json").read_text())["channels"]
    rows = [c for c in reg if T.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["tx-tceq-complaints"] and rows[0]["feed_source_id"] == T.SOURCE_ID
    assert "farm waste complaint" in rows[0]["note"]
