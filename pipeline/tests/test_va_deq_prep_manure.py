"""Virginia DEQ's pollution reports that name manure (ingest/va_deq_prep_manure.py): farm waste releases from the
PReP table PREP_REPORT_EXPORTALL. fixtures/va_deq_prep_manure/rows.json is a real answer of gisdata.deq.virginia.gov
(2026-12-21) for UPPER(MATERIALS_INVOLVED) LIKE '%MANURE%', cut to the reports received from 2023 on and fifteen older
ones that hold the cases tested here (83 of 246 rows; every field of a row as served), with each telephone number
and e-mail address replaced by a dummy of the same form (555-01xx, @example.org).
Run from pipeline/: python -m pytest tests/test_va_deq_prep_manure.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from ingest import va_deq_prep_manure as V  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "va_deq_prep_manure"
AT = "2026-12-21T21:00:00Z"
D = timedelta(days=1)


def answer() -> dict:
    return json.loads((FIX / "rows.json").read_text(encoding="utf-8"))


def by_ir(d: dict) -> dict:
    return {f["attributes"]["IR_NUMBER"]: f["attributes"] for f in d["features"]}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(V, "http_get", refuse)
    monkeypatch.setattr(V.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    V.fold(state, V.saved_answer(str(FIX / "rows.json")), AT)
    out, left = V.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, state


def one(row: dict, **kw) -> dict | None:
    """The record of one row (a copy of a real row with fields changed), or None when it is left out."""
    a = {**row, **kw}
    r, _ = V.record(a["IR_NUMBER"], {"row": a, "first_seen_at": AT, "last_seen_at": AT}, AT)
    return r


@pytest.fixture(scope="module")
def base():
    return by_ir(answer())["323456"]


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_reads_whole_with_its_left_out_reports_counted(recs):
    out, left, state = recs
    assert len(state["reports"]) == 83
    assert left == {"manure named only as an odour": 8, "manure named only as burning": 3}
    assert len(out) == 72
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" for r in out.values())
    assert all(r["lat"] is None and r["lon"] is None and r["ended_at"] is None for r in out.values())
    assert all(r["event_id"] == f"va-deq-prep-manure:{k}" for k, r in out.items())


def test_the_records_of_2023_on_match_the_measurement(recs):
    out, _, _ = recs
    kinds = {}
    for r in out.values():
        if r["reported_at"] >= "2023":
            kinds[r["farm"]["record_kind"]] = kinds.get(r["farm"]["record_kind"], 0) + 1
    assert kinds == {"agency_record": 18, "complaint": 39}


# ---------------------------------------------------------------- selection

@pytest.mark.parametrize("materials,reason", [
    ("Manure Odor", "manure named only as an odour"), ("Burning Manure", "manure named only as burning"),
    ("Tires, Manure Odor", "manure named only as an odour"), ("Dust, Manure Odor", "manure named only as an odour"),
    ("Burning Manure, Manure Odor", "manure named only as an odour and as burning"),
    ("Chicken Manure Odor", "manure named only as an odour"), ("Burned Poultry Manure", "manure named only as burning"),
    ("Manure (odor)", "manure named only as an odour"), ("Sheep Manure Odor", "manure named only as an odour"),
    ("Manure Odors", "manure named only as an odour")])
def test_a_report_whose_manure_is_only_an_odour_or_burning_is_left_out(base, materials, reason):
    assert V.left_out_reason({"MATERIALS_INVOLVED": materials}) == reason
    assert one(base, MATERIALS_INVOLVED=materials) is None


@pytest.mark.parametrize("status", ["Impacted", "Threatened"])
@pytest.mark.parametrize("materials", ["Manure Odor", "Burning Manure", "Tires, Manure Odor"])
def test_an_odour_or_burning_report_deq_marks_impacted_or_threatened_is_kept(base, status, materials):
    assert V.left_out_reason({"MATERIALS_INVOLVED": materials, "WATERBODY_STATUS": status}) is None
    r = one(base, MATERIALS_INVOLVED=materials, WATERBODY_STATUS=status)
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["farm"]["water_reached"] == ("yes" if status == "Impacted" else "not stated")
    assert r["farm"]["material_as_written"] == materials.replace("Tires, ", "")


@pytest.mark.parametrize("status", [None, "Unknown"])
def test_an_odour_report_with_no_finding_status_is_still_left_out(base, status):
    assert one(base, MATERIALS_INVOLVED="Manure Odor", WATERBODY_STATUS=status) is None


@pytest.mark.parametrize("materials,manure", [
    ("Manure", "Manure"), ("Manure, Manure Odor", "Manure"), ("Chicken Manure, Odor", "Chicken Manure"),
    ("Manure, fire", "Manure"), ("fire, Manure", "Manure"), ("Diesel, Manure", "Manure"),
    ("Manure, POULTRY LITTER", "Manure"), ("Liquid Pig Manure", "Liquid Pig Manure"),
    ("Manure runoff and odor", "Manure runoff and odor"), ("Manure (not burning)", "Manure (not burning)"),
    ("Tires, Manure runoff, odor", "Manure runoff")])
def test_any_other_manure_material_is_kept_with_the_materials_as_written(base, materials, manure):
    r = one(base, MATERIALS_INVOLVED=materials)
    assert r["material"] == materials and r["farm"]["material_as_written"] == manure


def test_the_real_odour_and_burning_reports_are_left_out(recs):
    out, _, state = recs
    for ir, saved in state["reports"].items():
        mats = saved["row"]["MATERIALS_INVOLVED"]
        gone = ir not in out
        smell = mats in ("Manure Odor", "Burning Manure", "Tires, Manure Odor", "Dust, Manure Odor")
        found = saved["row"]["WATERBODY_STATUS"] in ("Impacted", "Threatened")
        assert gone == (smell and not found), ir
    assert out["316013"]["farm"]["record_kind"] == "agency_record" and out["316013"]["farm"]["water_reached"] == "yes"
    assert out["316013"]["farm"]["water_reached_words"] == 'WATERBODY_STATUS: "Impacted"'
    assert out["316013"]["farm"]["material_as_written"] == "Manure Odor"


# ---------------------------------------------------------------- record kind

def test_impacted_is_an_agency_record_and_the_one_yes(recs):
    out, _, _ = recs
    r = out["323681"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
    assert r["farm"]["water_reached_words"] == 'WATERBODY_STATUS: "Impacted"'
    assert r["raw"]["reached_water"] is True and r["waterbody_text"] == "Reed Creek"
    assert r["raw"]["water_name_basis"] == "DEQ's waterbody (WATERBODY)"


def test_threatened_is_an_agency_record_with_the_water_not_stated_and_the_status_kept(recs):
    out, _, _ = recs
    r = out["324288"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    assert r["raw"]["waterbody_status"] == "Threatened" and "reached_water" not in r["raw"]
    assert "water_reached_words" not in r["farm"]


def test_threatened_stays_not_stated_whatever_the_summary_says(base):
    r = one(base, WATERBODY_STATUS="Threatened",
            FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS="No waterways were affected.")
    assert r["farm"]["water_reached"] == "not stated"


@pytest.mark.parametrize("reason", sorted(V.FINDING_CLOSURES))
def test_a_closure_reason_that_records_a_finding_makes_an_agency_record(base, reason):
    r = one(base, WATERBODY_STATUS=None, CLOSURE_REASON=reason[0].upper() + reason[1:])
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["record_kind_basis"].startswith("DEQ's closure reason (CLOSURE_REASON)")


@pytest.mark.parametrize("reason", ["Notice of Violation issued.", "Referred to enforcement.",
                                    "Violation documented; consent order.",
                                    "Violation confirmed; no fish were killed."])
def test_a_closure_reason_naming_a_violation_or_enforcement_makes_an_agency_record(base, reason):
    assert one(base, WATERBODY_STATUS=None, CLOSURE_REASON=reason)["farm"]["record_kind"] == "agency_record"


@pytest.mark.parametrize("reason", sorted(V.NOT_FINDING_CLOSURES) + [
    None, "Some new reason.", "No violation observed.", "Not referred to enforcement.", "Violation unsubstantiated.",
    "No NOV issued.", "Violation ruled out.", "Enforcement dismissed."])
@pytest.mark.parametrize("status", [None, "Unknown"])
def test_any_other_closure_reason_or_none_leaves_a_complaint(base, reason, status):
    r = one(base, WATERBODY_STATUS=status, CLOSURE_REASON=reason)
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"


def test_a_closure_reason_in_neither_list_is_counted():
    state = {"reports": {"1": {"row": {"CLOSURE_REASON": "Some new reason."}},
                         "2": {"row": {"CLOSURE_REASON": "No release observed."}}}}
    assert V.closure_counts(state)[1] == ["Some new reason."]


# ---------------------------------------------------------------- water reached

def test_a_complaint_never_reads_the_words_for_an_answer(base):
    for field in ("FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS", "ORIGINAL_REPORT_REPORTED_DESCRIPTION_OF_INCIDENT"):
        for words in ("Manure entered Bear Creek.", "No waterways were affected."):
            r = one(base, WATERBODY_STATUS=None, CLOSURE_REASON="No release observed.", **{field: words})
            assert r["farm"]["water_reached"] == "not stated", (field, words)


def test_an_agency_record_reads_deqs_summary_only(base):
    finding = "Appropriate compliance actions completed and verified by DEQ."
    r = one(base, WATERBODY_STATUS=None, CLOSURE_REASON=finding,
            FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS="Manure entered Bear Creek from the stockpile.")
    assert r["farm"]["water_reached"] == "yes" and "Bear Creek" in r["farm"]["water_reached_words"]
    r = one(base, WATERBODY_STATUS=None, CLOSURE_REASON=finding,
            FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS="No waterways were affected.")
    assert r["farm"]["water_reached"] == "no" and r["raw"]["reached_water"] is False
    assert r["raw"]["_no_water_reason"] == 'DEQ\'s follow-up summary says: "No waterways were affected"'
    # the caller's words never decide
    r = one(base, WATERBODY_STATUS=None, CLOSURE_REASON=finding, FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS="Site visit.",
            ORIGINAL_REPORT_REPORTED_DESCRIPTION_OF_INCIDENT="Manure entered Bear Creek.",
            ORIGINAL_REPORT_IMPACTED_THREATENED_WATERBODY="Y")
    assert r["farm"]["water_reached"] == "not stated" and "reached_water" not in r["raw"]


def test_the_real_noes_quote_deqs_summary(recs):
    out, _, _ = recs
    assert out["292079"]["farm"]["water_reached"] == "no"
    assert out["292079"]["raw"]["_no_water_reason"] == 'DEQ\'s follow-up summary says: "NO WATERWAYS WERE AFFECTED"'
    assert out["291036"]["farm"]["water_reached"] == "no"


def test_the_callers_claim_stays_in_the_row_only(recs):
    out, _, _ = recs
    claimed = [r for r in out.values() if r["raw"]["row"]["ORIGINAL_REPORT_IMPACTED_THREATENED_WATERBODY"] == "Y"
               and r["raw"]["waterbody_status"] != "Impacted"]
    assert claimed and all(r["farm"]["water_reached"] != "yes" for r in claimed)


# ---------------------------------------------------------------- the water's name

def test_the_water_name_is_deqs_else_the_callers_with_the_basis_said(base):
    r = one(base, WATERBODY="Reed Creek", ORIGINAL_REPORT_WATERBODY="Mill Run")
    assert r["waterbody_text"] == "Reed Creek" and r["raw"]["water_name_basis"] == "DEQ's waterbody (WATERBODY)"
    r = one(base, WATERBODY=None, ORIGINAL_REPORT_WATERBODY="Mill Run")
    assert r["waterbody_text"] == "Mill Run"
    assert r["raw"]["water_name_basis"] == "the caller's waterbody (ORIGINAL_REPORT_WATERBODY)"


@pytest.mark.parametrize("value", ["N/A", "NA", "Unknown", "none", " n/a ", "Not applicable"])
def test_a_value_that_names_no_water_is_none(base, value):
    r = one(base, WATERBODY=value, ORIGINAL_REPORT_WATERBODY=value)
    assert r["waterbody_text"] is None and r["raw"]["water_name_basis"] is None


def test_the_narratives_stay_in_raw_as_written(recs):
    out, _, state = recs
    row = state["reports"]["323456"]["row"]
    r = out["323456"]
    assert r["raw"]["follow_up_summary"] == row["FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS"].strip()
    assert r["raw"]["caller_description"] == row["ORIGINAL_REPORT_REPORTED_DESCRIPTION_OF_INCIDENT"].strip()
    assert r["raw"]["row"] == row


# ---------------------------------------------------------------- times

def test_the_tables_clock_less_five_hours_is_virginias_wall_clock(base):
    # PReP 324738: the program's API gives 19:16:57 local for the export's 1785889017000 (summer)
    r = one(base, INCIDENT_DATE_TIME=1785889017000, RECEIVED_DATE_TIME=1785889017000)
    assert r["started_at"] == "2026-08-04T19:16:57-04:00" and r["reported_at"] == "2026-08-04T19:16:57-04:00"
    assert r["raw"]["started_basis"] == "incident" and r["time_precision"] == "minute"
    r = one(base, INCIDENT_DATE_TIME=1768064400000)              # winter: 2026-01-10 17:00 in the table's clock
    assert r["started_at"] == "2026-01-10T12:00:00-05:00"


def test_a_real_row_reads_its_incident_and_received_times(recs):
    out, _, _ = recs
    r = out["326565"]
    assert r["started_at"] == "2026-12-03T13:55:00-05:00" and r["reported_at"] == "2026-12-03T13:55:00-05:00"


def test_midnight_is_a_date_and_no_incident_time_is_no_start(base):
    r = one(base, INCIDENT_DATE_TIME=1306818000000, RECEIVED_DATE_TIME=1306818000000)   # 2011-05-31 00:00
    assert r["started_at"] == "2011-05-31T00:00:00-04:00" and r["time_precision"] == "day"
    assert r["raw"]["reported_precision"] == "day"
    r = one(base, INCIDENT_DATE_TIME=None)
    assert r["started_at"] is None and "started_basis" not in r["raw"]
    assert r["raw"]["start_note"] == "the table gives no incident time" and r["reported_at"]


def test_the_closure_is_never_an_end(recs):
    out, _, _ = recs
    closed = [r for r in out.values() if r["raw"]["case"]["closed"]]
    assert closed and all(r["ended_at"] is None for r in closed)


# ---------------------------------------------------------------- quantity, animal, fish kill, facility

@pytest.mark.parametrize("lo,hi,unit,want,gal,text", [
    (2000, 2000, "Gallons", "2000 Gallons", 2000, "2,000 gallons"),
    (1, 1, "Gallons", "1 Gallons", 1, "1 gallon"),
    (5, 25, "Gallons", "5 to 25 Gallons", None, None),
    (864000, 1008000, "Gallons", "864000 to 1008000 Gallons", None, None),
    (100, 150, "Ton", "100 to 150 Ton", None, None),
    (2.5, 2.5, "Gallons", "2.5 Gallons", 2.5, "2.5 gallons"),
    (-1, 40000, "Gallons", None, None, None), (None, 13500, "Gallons", None, None, None),
    (1, -1, "Unknown", None, None, None), (-1, -1, "Unknown", None, None, None), (5, 5, None, None, None, None),
    (5, 5, "Unknown", None, None, None), (0, 0, "Gallons", None, None, None), (5, 5, "N/A", None, None, None),
    (5, 5, "none", None, None, None)])
def test_a_quantity_only_from_both_figures_and_a_real_unit(base, lo, hi, unit, want, gal, text):
    r = one(base, LOW_QUANTITY_TO_WATER=lo, HIGH_QUANTITY_TO_WATER=hi, QUANTITY_UNITS=unit)
    assert r["farm"].get("quantity_as_written") == want
    assert r["volume_gal"] == gal and r["volume_text"] == text
    assert r["estimate_flag"] == ("estimated" if want else "unknown")


def test_the_real_quantities(recs):
    out, _, _ = recs
    assert out["39821"]["farm"]["quantity_as_written"] == "2000 Gallons" and out["39821"]["volume_gal"] == 2000
    assert out["157074"]["farm"]["quantity_as_written"] == "5 to 25 Gallons" and out["157074"]["volume_gal"] is None
    assert "quantity_as_written" not in out["9818"]["farm"] and "quantity_as_written" not in out["55927"]["farm"]


@pytest.mark.parametrize("materials,animal", [("Chicken Manure", "poultry"), ("Liquid Pig Manure", "swine"),
                                              ("Manure", "not stated")])
def test_the_animal_from_the_manure_materials(base, materials, animal):
    r = one(base, MATERIALS_INVOLVED=materials, FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS=None,
            ORIGINAL_REPORT_FACILITY_NAME=None)
    assert r["farm"]["animal"] == animal


def test_the_animal_from_deqs_summary_then_the_facility_never_the_callers_words(base):
    r = one(base, MATERIALS_INVOLVED="Manure", FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS="Liquid dairy manure ran off.",
            ORIGINAL_REPORT_FACILITY_NAME=None)
    assert r["farm"]["animal"] == "cattle" and r["farm"]["animal_basis"].startswith("DEQ's follow-up summary")
    r = one(base, MATERIALS_INVOLVED="Manure", FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS=None,
            ORIGINAL_REPORT_FACILITY_NAME="Example Hog Farm",
            ORIGINAL_REPORT_REPORTED_DESCRIPTION_OF_INCIDENT="dairy manure")
    assert r["farm"]["animal"] == "swine" and r["farm"]["facility_as_written"] == "Example Hog Farm"
    assert r["farm"]["animal_basis"] == 'the facility the report names: "Example Hog Farm"'


@pytest.mark.parametrize("value", ["N/A", "Unknown", "none"])
def test_a_facility_value_that_names_nothing_is_none(base, value):
    r = one(base, ORIGINAL_REPORT_FACILITY_NAME=value)
    assert "facility_as_written" not in r["farm"]


def test_the_real_facility_na_is_none(recs):
    out, _, state = recs
    assert state["reports"]["292079"]["row"]["ORIGINAL_REPORT_FACILITY_NAME"] == "N/A"
    assert "facility_as_written" not in out["292079"]["farm"]


@pytest.mark.parametrize("status,reason", [(None, None), ("Unknown", "No release observed."),
                                           ("Unknown", "Not within DEQ jurisdiction. Referred to external agency or "
                                                       "locality for management.")])
def test_a_fish_kill_coded_by_deq_is_an_agency_record_whatever_the_status_and_closure(base, status, reason):
    r = one(base, INCIDENT_TYPES="Fish Kill (FKL), Risk Tier 3 (RT3)", WATERBODY_STATUS=status, CLOSURE_REASON=reason,
            FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS="Manure entered Bear Creek.")
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["fish_kill"] is True
    assert r["farm"]["water_reached"] == "yes"            # DEQ's summary, by the shared clause rules
    r = one(base, INCIDENT_TYPES="Animal Waste Storage (AWS)", WATERBODY_STATUS=status, CLOSURE_REASON=reason)
    assert r["farm"]["record_kind"] == "complaint" and "fish_kill" not in r["farm"]


def test_the_real_odour_burning_and_fish_kill_reports():
    state = {}
    V.fold(state, V.saved_answer(str(FIX / "rows.json")), AT)
    out, _ = V.records(state, AT)
    out = {r["source_record_id"]: r for r in out}
    assert out["324717"]["farm"]["record_kind"] == "agency_record" and out["324717"]["farm"]["fish_kill"] is True
    assert out["324717"]["farm"]["water_reached"] == "not stated"


@pytest.mark.parametrize("types,kill", [("Fish Kill (FKL), Risk Tier 3 (RT3)", True),
                                        ("Agriculture, Fish Kill, Overflow, Water", True),
                                        ("Animal Waste Storage (AWS)", None), (None, None)])
def test_a_fish_kill_only_from_deqs_incident_types(base, types, kill):
    assert one(base, INCIDENT_TYPES=types)["farm"].get("fish_kill") is kill


def test_the_county_from_the_fips_field(recs):
    out, _, _ = recs
    assert out["326565"]["raw"]["county"] == "Bedford County" and out["326565"]["raw"]["state"] == "VA"


# ---------------------------------------------------------------- the sewage reader's copy

def test_a_sewage_related_report_in_the_sewage_file_is_its_duplicate(recs):
    _, _, state = recs
    saved = state["reports"]["44230"]
    assert saved["row"]["SEWAGE_RELATED"] == "Y"
    r, _ = V.record("44230", saved, AT, {"va-deq-prep:44230"})
    assert r["duplicate_of"] == "va-deq-prep:44230" and r["raw"]["duplicate_basis"]
    r, _ = V.record("44230", saved, AT, set())
    assert r["duplicate_of"] is None
    other = copy.deepcopy(state["reports"]["326565"])
    assert other["row"]["SEWAGE_RELATED"] == "N"
    assert V.record("326565", other, AT, {"va-deq-prep:326565"})[0]["duplicate_of"] is None


def test_a_saved_duplicate_link_stands_while_the_sewage_file_cannot_be_used(tmp_path):
    state = {}
    V.fold(state, V.saved_answer(str(FIX / "rows.json")), AT)
    out, _ = V.records(state, AT, {"va-deq-prep:44230"})
    assert {r["source_record_id"]: r for r in out}["44230"]["duplicate_of"] == "va-deq-prep:44230"
    out, _ = V.records(state, AT, None)                  # the file cannot be used: the link stands
    assert {r["source_record_id"]: r for r in out}["44230"]["duplicate_of"] == "va-deq-prep:44230"
    out, _ = V.records(state, AT, set())                 # a usable file without the record: the link goes
    assert {r["source_record_id"]: r for r in out}["44230"]["duplicate_of"] is None
    out, _ = V.records(state, AT, None)
    assert {r["source_record_id"]: r for r in out}["44230"]["duplicate_of"] is None


def test_a_saved_link_stands_whatever_the_row_says_while_the_file_cannot_be_used():
    state = {}
    V.fold(state, V.saved_answer(str(FIX / "rows.json")), AT)
    V.records(state, AT, {"va-deq-prep:44230"})
    state["reports"]["44230"]["row"]["SEWAGE_RELATED"] = None
    out, _ = V.records(state, AT, None)
    assert {r["source_record_id"]: r for r in out}["44230"]["duplicate_of"] == "va-deq-prep:44230"


def test_a_usable_file_drops_the_link_of_a_report_now_left_out():
    state = {}
    V.fold(state, V.saved_answer(str(FIX / "rows.json")), AT)
    V.records(state, AT, {"va-deq-prep:44230"})
    row = state["reports"]["44230"]["row"]
    row["MATERIALS_INVOLVED"], row["WATERBODY_STATUS"] = "Manure Odor", None
    out, _ = V.records(state, AT, set())
    assert "44230" not in {r["source_record_id"] for r in out}
    assert "duplicate_of" not in state["reports"]["44230"]
    row["MATERIALS_INVOLVED"] = "Manure"
    out, _ = V.records(state, AT, None)
    assert {r["source_record_id"]: r for r in out}["44230"]["duplicate_of"] is None


def test_a_saved_link_stands_across_runs_of_main(tmp_path, monkeypatch):
    Table(monkeypatch)
    (tmp_path / "sew.json").write_text(json.dumps({"records": [{"event_id": "va-deq-prep:44230"}]}))
    rc, d = run(tmp_path)
    assert {r["source_record_id"]: r for r in d["records"]}["44230"]["duplicate_of"] == "va-deq-prep:44230"
    (tmp_path / "sew.json").write_text("not json")
    rc, d = run(tmp_path, "2026-12-21T22:00:00Z")
    assert d["ok"] is False and V.SEWAGE_UNUSABLE in d["error"]
    assert {r["source_record_id"]: r for r in d["records"]}["44230"]["duplicate_of"] == "va-deq-prep:44230"


def test_a_sewage_file_that_cannot_be_used_marks_nothing_and_says_so(tmp_path):
    out = tmp_path / "out.json"
    rc = V.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(out), "--file",
                 str(FIX / "rows.json"), "--sewage-events", str(tmp_path / "missing.json")])
    d = json.loads(out.read_text())
    assert rc == 0 and d["ok"] is False and V.SEWAGE_UNUSABLE in d["error"]
    assert len(d["records"]) == 72 and not any(r["duplicate_of"] for r in d["records"])


# ---------------------------------------------------------------- whole answers, saved records

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        self.closed = True


class Table:
    """The table's answers to the reader's own requests, each one counted."""

    def __init__(self, monkeypatch, rows=None, count=None):
        self.rows = rows if rows is not None else answer()
        self.count, self.seen = count, []

        def get(url, *, params, **kw):
            assert url == f"{V.LAYER}/query" and kw.get("stream") is True and kw.get("allow_redirects") is False
            if params.get("returnCountOnly") == "true":
                self.seen.append("count")
                n = self.count if self.count is not None else len(self.rows.get("features") or [])
                return Resp(json.dumps({"count": n}).encode())
            self.seen.append("rows")
            return Resp(json.dumps(self.rows).encode())
        monkeypatch.setattr(V, "http_get", get)


def run(tmp_path, *extra):
    sew = tmp_path / "sew.json"
    if not sew.exists():
        sew.write_text(json.dumps({"records": []}))
    out = tmp_path / "out.json"
    rc = V.main(["--at", extra[0] if extra else AT, "--state", str(tmp_path / "s.json"), "--out", str(out),
                 "--raw-dir", str(tmp_path / "raw"), "--sewage-events", str(sew)])
    return rc, json.loads(out.read_text())


def test_a_run_makes_two_requests_and_a_second_neither_duplicates_nor_loses(tmp_path, monkeypatch):
    t = Table(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and t.seen == ["count", "rows"] and d["meta"]["requests"] == 2
    first = {r["event_id"]: r for r in d["records"]}
    rc, d = run(tmp_path, "2026-12-21T22:00:00Z")
    assert d["ok"] is True and {r["event_id"] for r in d["records"]} == set(first) and len(d["records"]) == 72
    assert d["meta"]["agency_records"] + d["meta"]["complaints"] == 72


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    t = Table(monkeypatch)
    monkeypatch.setattr(V, "MAX_REQUESTS", 1)
    rc, d = run(tmp_path)
    assert t.seen == ["count"] and d["ok"] is False and "budget" in d["error"]


def _cut(d, n):
    d = copy.deepcopy(d)
    d["features"] = d["features"][:n]
    return d


def _relaid(d):
    d = copy.deepcopy(d)
    d["fields"] = [f for f in d["fields"] if f["name"] != "WATERBODY_STATUS"]
    return d


def _row_without(d):
    d = copy.deepcopy(d)
    del d["features"][3]["attributes"]["FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS"]
    return d


def _repeat(d):
    d = copy.deepcopy(d)
    d["features"].append(copy.deepcopy(d["features"][0]))
    return d


def _not_manure(d):
    d = copy.deepcopy(d)
    d["features"][0]["attributes"]["MATERIALS_INVOLVED"] = "Diesel"
    return d


def _bad(field, value):
    def f(d):
        d = copy.deepcopy(d)
        d["features"][2]["attributes"][field] = value
        return d
    return f


def _dropped_field(d):
    d = copy.deepcopy(d)
    d["fields"] = [f for f in d["fields"] if f["name"] != "INCIDENT_ADDRESS_1"]
    for f in d["features"]:
        del f["attributes"]["INCIDENT_ADDRESS_1"]
    return d


def _limit(d):
    return {**copy.deepcopy(d), "exceededTransferLimit": True}


def _no_ir(d):
    d = copy.deepcopy(d)
    d["features"][0]["attributes"]["IR_NUMBER"] = " "
    return d


@pytest.mark.parametrize("what,rows,count", [
    ("short of its count", lambda d: _cut(d, 80), 83),
    ("empty", lambda d: _cut(d, 0), 0),
    ("re-laid out", _relaid, None), ("a row without a field", _row_without, None),
    ("a repeated IR_NUMBER", _repeat, None), ("a row naming no manure", _not_manure, None),
    ("cut at the transfer limit", _limit, None), ("a row without an IR_NUMBER", _no_ir, None),
    ("an error", lambda d: {"error": {"code": 400, "message": "secret text of the answer"}}, None),
    ("a count above one page", lambda d: d, 2001),
    ("a date as text", _bad("INCIDENT_DATE_TIME", "1785889017000"), None),
    ("a date past 2100", _bad("INCIDENT_DATE_TIME", 10 ** 25), None),
    ("a date as a boolean", _bad("CLOSURE_DATE", True), None),
    ("no received time", _bad("RECEIVED_DATE_TIME", None), None),
    ("a figure as text", _bad("LOW_QUANTITY_TO_WATER", "5"), None),
    ("a text as a number", _bad("WATERBODY", 5), None),
    ("a field dropped from the table", _dropped_field, None),
    ("an address as a number", _bad("INCIDENT_ADDRESS_1", 17), None),
    ("a sewage duration as text", _bad("SEWAGE_INFO_DURATION_OF_EVENT_HRS", "five"), None),
    ("an object id as text", _bad("OBJECTID", "7"), None)])
def test_a_failed_short_or_relaid_answer_keeps_the_saved_records(tmp_path, monkeypatch, what, rows, count):
    Table(monkeypatch)
    rc, good = run(tmp_path)
    assert good["ok"] is True
    Table(monkeypatch, rows(answer()), count)
    rc, d = run(tmp_path, "2026-12-21T22:00:00Z")
    assert d["ok"] is False, what
    assert {r["event_id"] for r in d["records"]} == {r["event_id"] for r in good["records"]}, what
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"]), what
    assert "secret text" not in json.dumps(d) and "secret text" not in (tmp_path / "s.json").read_text()
    state = json.loads((tmp_path / "s.json").read_text())
    assert state["table"]["last_failure"]["at"] == "2026-12-21T22:00:00Z"


def test_a_changed_early_row_beside_a_bad_later_row_changes_nothing_saved(tmp_path, monkeypatch):
    Table(monkeypatch)
    run(tmp_path)
    before = json.loads((tmp_path / "s.json").read_text())["reports"]
    d = answer()
    first = d["features"][0]["attributes"]
    first["WATERBODY"] = "Changed Creek"
    d["features"][-1]["attributes"]["INCIDENT_DATE_TIME"] = "bad"
    Table(monkeypatch, d)
    rc, out = run(tmp_path, "2026-12-21T22:00:00Z")
    assert out["ok"] is False
    after = json.loads((tmp_path / "s.json").read_text())["reports"]
    assert after == before
    assert all(r["waterbody_text"] != "Changed Creek" for r in out["records"])


def test_a_first_read_that_fails_writes_no_records_and_fails(tmp_path, monkeypatch):
    Table(monkeypatch, _cut(answer(), 0), 0)
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and d["records"] == []


def test_a_read_under_nine_tenths_of_the_last_is_refused_and_a_few_rows_short_is_taken(tmp_path, monkeypatch):
    Table(monkeypatch)
    run(tmp_path)
    Table(monkeypatch, _cut(answer(), 74))            # 74 of 83: under nine tenths
    rc, d = run(tmp_path, "2026-12-21T22:00:00Z")
    assert d["ok"] is False and len(d["records"]) == 72
    rows = answer()
    gone = rows["features"][-1]["attributes"]["IR_NUMBER"]
    Table(monkeypatch, _cut(rows, 80))                # 80 of 83: taken
    rc, d = run(tmp_path, "2026-12-22T01:00:00Z")
    assert d["ok"] is True
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert len(recs) == 72 and recs[gone]["raw"]["no_longer_listed_since"] == "2026-12-22"
    assert recs[gone]["raw"]["last_seen_in_source"] == "2026-12-21"
    assert sorted(d["meta"]["no_longer_listed"]) == sorted(
        f["attributes"]["IR_NUMBER"] for f in rows["features"][80:]
        if f["attributes"]["MATERIALS_INVOLVED"] not in ("Manure Odor", "Burning Manure", "Tires, Manure Odor",
                                                         "Dust, Manure Odor"))
    Table(monkeypatch)                                # listed again: the mark goes
    rc, d = run(tmp_path, "2026-12-22T02:00:00Z")
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"])


def test_a_redirect_an_oversized_or_unreadable_answer_is_a_failed_read(tmp_path, monkeypatch):
    for resp in (Resp(b"", 302, redirect=True), Resp(b"{}", headers={"Content-Length": str(V.MAX_BYTES + 1)}),
                 Resp(b"x" * 10), Resp(b"[1]"), Resp(b"", 503)):
        monkeypatch.setattr(V, "http_get", lambda url, **kw: resp)
        with pytest.raises((V.TableError, Exception)) as e:
            V.read_table(V.Requests(2))
        assert "x" * 10 not in str(e.value)
    monkeypatch.setattr(V, "MAX_BYTES", 100)
    monkeypatch.setattr(V, "http_get", lambda url, **kw: Resp(b"{" + b" " * 200 + b"}"))
    with pytest.raises(V.TableError, match="passed 100 bytes"):
        V.read_table(V.Requests(2))


# ---------------------------------------------------------------- the status build

def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def build(records, monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return S.build(now=NOW, write=False, state_outlines=_ma(), **w)


def test_status_an_impacted_report_on_a_named_water_takes_the_farm_caution(recs, monkeypatch):
    out, _, _ = recs
    r = moved(out["323681"], started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D),
              water_slugs=["other-pond-ma"], water_match="name")
    st, hist = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"
    assert hist["waters"]["other-pond-ma"][-1] == "W"


def test_status_a_complaint_on_a_named_water_colours_nothing(recs, monkeypatch):
    out, _, _ = recs
    c = next(r for r in out.values() if r["farm"]["record_kind"] == "complaint" and r["waterbody_text"])
    r = moved(c, started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"],
              water_match="name")
    assert S.event_intervals(r, "MA", NOW) == []
    st, _ = build([r], monkeypatch)
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"


def test_status_a_no_from_deqs_summary_is_listed_with_no_receiving_water(recs, monkeypatch):
    out, _, _ = recs
    r = moved(out["292079"], started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D))
    st, _ = build([r], monkeypatch)
    assert st["placements"][r["event_id"]].get("no_receiving_water")


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_and_the_register_row_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{V.SOURCE_ID}.yaml").read_text()
    assert f'id: "{V.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["VA"]["read_by_site"] == [V.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "va.json").read_text())
    rows = reg["channels"] if isinstance(reg, dict) else reg
    assert any(V.SOURCE_ID in (r.get("sources") or []) for r in rows)
    assert "va_deq_prep_manure" in (root / "Makefile").read_text()
