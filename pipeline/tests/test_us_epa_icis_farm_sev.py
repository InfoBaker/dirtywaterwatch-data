"""EPA's single-event violations at farm permits (ingest/us_epa_icis_farm_sev.py), on invented rows: the feeding
operation list's fixture members (fixtures/operations/epa-icis-*.csv) and an invented violation member
(fixtures/us_epa_icis_farm_sev/epa-se-violations.csv), packed into a ZIP archive and served by range requests the way
EPA's host answers them (tests/test_operations_epa.Host). Every name, place, number and permit number is invented.
Expected values are written out here, never read from the reader's own tables.
Run from pipeline/: python -m pytest tests/test_us_epa_icis_farm_sev.py -q
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from export.detail import detail_of
from ingest import ia_dnr_focomp_spills as S
from ingest import us_epa_icis_farm_sev as M
from ingest import us_epa_icis_farm_sev_link as LINK
from ingest.left_out_words import label_fault
from operations import base as B
from operations import farm_permits as FP
from operations import us_epa_icis_cafo as EPA
from tests.test_operations_epa import ETAG, FIX as OPS_FIX, MEMBERS as OPS_MEMBERS, Host, archive, ctx

ROOT = Path(__file__).resolve().parents[2]
SE = Path(__file__).parent / "fixtures" / "us_epa_icis_farm_sev" / "epa-se-violations.csv"
AT = "2026-12-25T20:00:00Z"
LATER = "2026-12-26T03:00:00Z"
EID = "us-epa-icis-farm-sev:"
LEFT_SET = "a permit no longer among the permits of animal feeding operations"
OTHER = "other violations at the permits of animal feeding operations (records, plans, reports and practices)"


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def members(se: bytes | None = None, replace: dict | None = None) -> dict:
    out = {n: (OPS_FIX / f).read_bytes() for n, f in OPS_MEMBERS.items()}
    out[M.SE_MEMBER] = SE.read_bytes() if se is None else se
    out.update(replace or {})
    return out


def se_without(*vids: str) -> bytes:
    lines = SE.read_bytes().splitlines(keepends=True)
    return b"".join(x for x in lines if not any(f'"{v}"'.encode() in x for v in vids))


def se_with(*rows: str) -> bytes:
    return SE.read_bytes() + "".join(r + "\n" for r in rows).encode()


def run(tmp_path, host, at=AT, *extra, **kw) -> tuple[int, dict, dict]:
    code = M.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "events.json"),
                   *extra], get=host, sleep=kw.pop("sleep", lambda s: None), **kw)
    doc = json.loads((tmp_path / "events.json").read_text())
    return code, doc, {r["source_record_id"]: r for r in doc["records"]}


def saved(tmp_path) -> dict:
    return json.loads((tmp_path / "state.json").read_text())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("first")
    host = Host(archive(members()))
    code, doc, recs = run(tmp, host)
    return {"code": code, "doc": doc, "recs": recs, "host": host, "tmp": tmp}


# ---------------------------------------------------------------- the findings and the farm set

def test_the_findings_are_the_discharge_codes_written_out():
    assert sorted(M.FINDINGS) == sorted(["A0019", "A0A12", "A0A22", "D0A11", "F004C", "F005C", "F017C", "B0038",
                                         "F011C", "A0011", "A0012", "A0015", "A0016", "A0022", "A0023", "D0011"])
    assert M.FISH_KILL_CODES == {"A0016"}
    assert M.WATER_CODES == {"F004C", "F005C", "F017C"}
    assert M.FARM_CLASSES == ("npdes", "state", "unpermitted")


def test_the_farm_set_is_the_shared_set_read_by_import():
    c = ctx(Host(archive(members())), cap=40)
    arch = EPA.archive_info(c)
    read = M.read_all(c, arch, set())
    c2 = ctx(Host(archive(members())), cap=40)
    assert read["classes"] == FP.read_farm_permits(c2, EPA.archive_info(c2))
    assert {k for k, (cls, _w) in read["classes"].items() if cls in M.FARM_CLASSES} == {
        "COG990003", "FLG990015", "GUG990008", "KSG990001", "MDG990011", "NE0990002", "NYG990010", "OK0990004",
        "PAG990009", "PRG990007", "TXG990005", "VAG990012", "WYG990006", "SD0990016", "KS0990017"}
    # rows of numbers the set never decides are not kept (AK0990099: a seafood cannery's code)
    assert "AK0990099" not in {r["NPDES_ID"] for r in read["rows"]}


def test_one_record_per_permit_and_day_and_the_rest_counted(first):
    assert first["code"] == 0 and first["doc"]["ok"] is True
    assert sorted(first["recs"]) == ["3600000001", "3600000003", "3600000004", "3600000005", "3600000006",
                                     "3600000007", "3600000013", "3600000014", "3600000015", "3600000016",
                                     "3600000017"]
    meta = first["doc"]["meta"]
    assert meta["left_out"] == {
        OTHER: 1,
        "violations dated before 2000": 1,
        "violations at permits outside the fifty states, the District of Columbia and Puerto Rico": 1,
        LEFT_SET: 0}
    rc = meta["read_counts"]
    assert rc["repeated_rows"] == 1 and rc["ids_with_differing_rows"] == 0
    assert rc["se_rows_kept_by_class"]["master"] == 1 and rc["se_rows_kept_by_class"]["other"] == 1
    assert rc["other_codes"] == {"B0A41 WW CAFO - Failure to Maintain Records or Meet Record Keeping Requirements": 1}
    assert meta["by_permit_class"] == {"npdes": 9, "state": 1, "unpermitted": 1}
    assert meta["violations"] == 11 and meta["records_of_several_violations"] == 0


def test_the_record_is_the_agency_s_finding_as_entered(first):
    r = first["recs"]["3600000001"]
    assert r["event_id"] == EID + "3600000001" and r["event_type"] == "farm_release" and r["status"] == "unknown"
    assert r["farm"]["record_kind"] == "agency_record" and r["authority"] == "Kansas state agency"
    assert r["raw"]["record_kind_basis"] == (
        'A Kansas state agency recorded this violation on May 14, 2024, at the permitted animal feeding operation '
        'Example Prairie Feedyard: "WW CAFO - Production Area Runoff" (code A0019 in EPA\'s ICIS-NPDES database).')
    assert r["npdes_permit"] is None and r["discharger_id"] is None and r["lat"] is None and r["lon"] is None
    assert r["raw"]["npdes_id"] == "KSG990001" and r["raw"]["state"] == "KS"
    assert r["raw"]["violation_ids"] == ["3600000001"] and r["raw"]["violation_codes"] == ["A0019"]
    assert r["source_url"] == "https://echo.epa.gov/detailed-facility-report?fid=KSG990001"
    assert r["farm"]["facility_as_written"] == "Example Prairie Feedyard" and r["raw"]["city"] == "Exampleton"
    assert r["raw"]["county_code"] == "KS999" and r["raw"]["facility_address"] == "1200 Example Road"
    assert r["raw"]["facility_point"] == {"lat": 38.12345, "lon": -98.54321, "list": "EPA's ICIS-NPDES facility file"}
    epa = first["recs"]["3600000003"]
    assert epa["authority"] == "U.S. Environmental Protection Agency"
    assert epa["raw"]["record_kind_basis"].startswith("The U.S. Environmental Protection Agency recorded this violation")


@pytest.mark.parametrize("code,state,authority,subject", [
    ("EP6", "MI", "U.S. Environmental Protection Agency", "The U.S. Environmental Protection Agency"),
    ("ST6", "MI", "Michigan state agency", "A Michigan state agency"),
    ("CT6", "PA", "Pennsylvania county agency", "A Pennsylvania county agency"),
    ("MN6", "OK", "Oklahoma municipal agency", "An Oklahoma municipal agency"),
    ("TR6", "SD", "Tribal agency in South Dakota", "A tribal agency in South Dakota"),
    ("OTH", "IL", "Agency in Illinois (EPA's file gives its type as Other)", "An agency in Illinois"),
    ("OT6", "KS", "Kansas state agency (EPA's file gives its type as Other - State)", "A Kansas state agency"),
    ("EO6", "KS", "U.S. Environmental Protection Agency (EPA's file gives its type as Other - EPA)",
     "The U.S. Environmental Protection Agency"),
    ("EC6", "KS", "Contractor for the U.S. Environmental Protection Agency",
     "A contractor for the U.S. Environmental Protection Agency"),
    ("SE6", "KS", "Senior Environmental Employment (SEE) inspector for the U.S. Environmental Protection Agency",
     "A Senior Environmental Employment (SEE) inspector for the U.S. Environmental Protection Agency"),
    ("CR6", "KS", "Contractor in Kansas", "A contractor in Kansas"),
    ("", "MD", "Agency in Maryland (EPA's file gives no agency type)", "An agency in Maryland"),
    ("XX9", "MD", "Agency in Maryland (EPA's file gives its type code as XX9)", "An agency in Maryland"),
    ("ST6", "PR", "Puerto Rico agency", "A Puerto Rico agency"),
    ("ST6", "DC", "District of Columbia agency", "A District of Columbia agency"),
    ("OT6", "PR", "Puerto Rico agency (EPA's file gives its type as Other - State)", "A Puerto Rico agency"),
])
def test_the_agency_by_its_type_in_the_dictionary_s_words(code, state, authority, subject):
    assert M.agency_words(code, state) == (authority, subject)


@pytest.mark.parametrize("state,subject", [("IL", "An Illinois state agency"), ("UT", "A Utah state agency"),
                                           ("OH", "An Ohio state agency"), ("MI", "A Michigan state agency")])
def test_the_article_before_a_state_s_name(state, subject):
    assert M.agency_words("ST6", state)[1] == subject


def test_the_facility_is_an_animal_feeding_operation_by_epa_s_own_name(first):
    assert first["recs"]["3600000006"]["raw"]["record_kind_basis"] == (
        "A South Dakota state agency recorded this violation on June 15, 2023, at the animal feeding operation of "
        'permit SD0990016, permitted under state law: "WW CAFO - Discharge without a permit" (code D0A11 in EPA\'s '
        "ICIS-NPDES database).")
    assert first["recs"]["3600000007"]["raw"]["record_kind_basis"] == (
        "The U.S. Environmental Protection Agency recorded this violation on Sept. 10, 2020, at the animal feeding "
        'operation EPA\'s file lists without a permit under number KS0990017: "WW CAFO - Discharge without a permit" '
        "(code D0A11 in EPA's ICIS-NPDES database).")
    # no day: the place follows the verb
    assert first["recs"]["3600000014"]["raw"]["record_kind_basis"] == (
        "A New York state agency recorded this violation at the permitted animal feeding operation Example Hills "
        'Dairy 555-555-0101: "Effluent Violations - Numeric effluent violation" (code A0012 in EPA\'s ICIS-NPDES '
        "database).")
    row = {"VIOLATION_DESC": "Permit Violations - Discharge Without a Valid Permit", "VIOLATION_CODE": "D0011"}
    subject = M.agency_words("ST6", "MI")[1]
    assert M.kind_basis(subject, M.place_words("npdes", "EXAMPLE DAIRY LLC", "MIG019999"), "2023-02-09", [row]) == (
        'A Michigan state agency recorded this violation on Feb. 9, 2023, at the permitted animal feeding operation '
        'EXAMPLE DAIRY LLC: "Permit Violations - Discharge Without a Valid Permit" (code D0011 in EPA\'s ICIS-NPDES '
        'database).')
    assert M.kind_basis(subject, M.place_words("state", "EXAMPLE DAIRY LLC", "MIG019999"), "2023-02-09", [row]) == (
        'A Michigan state agency recorded this violation on Feb. 9, 2023, at the animal feeding operation EXAMPLE '
        'DAIRY LLC, permitted under state law: "Permit Violations - Discharge Without a Valid Permit" (code D0011 in '
        'EPA\'s ICIS-NPDES database).')
    assert M.kind_basis(subject, M.place_words("unpermitted", "EXAMPLE DAIRY LLC", "MIG019999"), None, [row]) == (
        'A Michigan state agency recorded this violation at EXAMPLE DAIRY LLC, an animal feeding operation EPA\'s '
        'file lists without a permit: "Permit Violations - Discharge Without a Valid Permit" (code D0011 in EPA\'s '
        'ICIS-NPDES database).')


def test_no_record_calls_the_facility_a_farm(first, tmp_path):
    _c, _d, merged = run(tmp_path, Host(archive(members(se_with(
        '"KSG990001","3600000020","S","D0A11","WW CAFO - Discharge without a permit","05/14/2024",,,"ST6",,,,,,')))))
    for r in [*first["recs"].values(), *merged.values()]:
        name = r["farm"].get("facility_as_written") or ""
        ours = [r["raw"]["record_kind_basis"].replace(name, " "), r["authority"], r["raw"]["time_note"],
                r["raw"].get("facility_point_note") or "", r["raw"].get("source_end_note") or ""]
        for t in ours:
            assert not re.search(r"\bfarms?\b", t, re.I), t
    for t in (*M.CLASS_PLACE.values(), *M.CLASS_PLACE_NO_NAME.values(), M.TIME_NOTE, M.FACILITY_POINT_NOTE):
        assert not re.search(r"\bfarms?\b", t, re.I), t


# ---------------------------------------------------------------- times

def test_the_day_in_the_facility_s_local_time_and_the_end_date_raw_only(first):
    r = first["recs"]["3600000001"]
    assert r["started_at"] == "2024-05-14T00:00:00-05:00" and r["time_precision"] == "day" and r["ended_at"] is None
    assert r["raw"]["started_basis"] == "violation" and r["raw"]["time_zone"] == "America/Chicago"
    assert r["raw"]["source_end_date"] == "05/20/2024" and r["reported_at"] is None and r["published_at"] is None
    assert r["raw"]["source_end_note"] == "The end date of the recorded violation, as entered in EPA's database."
    assert first["recs"]["3600000003"]["started_at"] == "2021-03-02T00:00:00-07:00"      # Colorado: Mountain


def test_no_date_no_start_and_a_date_after_the_first_read_dates_nothing(first):
    assert first["recs"]["3600000014"]["started_at"] is None
    r = first["recs"]["3600000015"]
    assert r["started_at"] is None and r["raw"]["start_not_used"] == {"value": "12/31/2099",
                                                                      "reason": "after the day it was first read"}


# ---------------------------------------------------------------- water, the animal, the fish kill

def test_water_yes_from_the_code_of_a_discharge_to_a_water_quoting_its_description(first):
    r = first["recs"]["3600000003"]
    assert r["farm"]["water_reached"] == "yes" and r["raw"]["water_basis"] == "code"
    assert r["farm"]["water_reached_words"] == ("Evidence of unauthorized discharge of pollutants from production "
                                                "area to a water of the U.S.")
    assert first["recs"]["3600000015"]["farm"]["water_reached"] == "yes"          # F017C
    # F005C with a hedged named water in the comment: yes by the code, the water named (err on safety)
    t = first["recs"]["3600000016"]
    assert t["farm"]["water_reached"] == "yes" and t["waterbody_text"] == "Example Lake"


def row(code, comment="", desc=None):
    return {"VIOLATION_CODE": code, "VIOLATION_DESC": desc if desc is not None else M.FINDINGS.get(code, "x"),
            "SINGLE_EVENT_VIOLATION_COMMENT": comment}


@pytest.mark.parametrize("r,answer", [
    (row("F004C"), "yes"), (row("F005C"), "yes"), (row("F017C"), "yes"),
    # the text of a description says nothing by itself: the code does
    (row("A0019", desc="Evidence of unauthorized discharge of pollutants from production area to a water of the U.S."),
     "not stated"),
    (row("F004C", desc="No discharge to waters of the U.S. observed"), "yes"),
    (row("D0A11"), "not stated"), (row("B0038"), "not stated"), (row("F011C"), "not stated"),
])
def test_water_yes_is_keyed_on_the_codes(r, answer):
    w = M.group_water([r])
    assert w["answer"] == answer
    if answer == "yes":
        assert w["words"] == r["VIOLATION_DESC"] and w["basis"] == "code"


def test_a_comment_that_denies_water_takes_the_yes_from_the_code():
    w = M.group_water([row("F004C", "Manure did not reach any surface water.")])
    assert w["answer"] == "not stated" and w["words"] is None
    assert w["hedged_words"] == ("Evidence of unauthorized discharge of pollutants from production area to a water of "
                                 "the U.S.. Manure did not reach any surface water")
    assert M.group_water([row("A0019", "No impacts to waters of the state.")])["answer"] == "no"


def test_water_from_the_agency_s_own_comment_by_the_shared_rules(first):
    r = first["recs"]["3600000001"]
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"
    assert r["raw"]["water_basis"] == "comment"
    no = first["recs"]["3600000004"]
    assert no["farm"]["water_reached"] == "no" and no["waterbody_text"] is None
    assert no["raw"]["_no_water_reason"] == 'The agency\'s comment says: "Manure did not reach any surface water"'
    # a caller's account the agency relays is no yes of the agency's own
    relayed = first["recs"]["3600000005"]
    assert relayed["farm"]["water_reached"] == "not stated" and relayed["raw"].get("water_words_relayed") is True
    assert first["recs"]["3600000017"]["farm"]["drain_entered_words"] == "Manure was observed in the tile intake"
    assert first["recs"]["3600000006"]["farm"]["water_reached"] == "not stated"     # no comment
    # the conduit rule: a road ditch that drains into a named water
    assert first["recs"]["3600000013"]["farm"]["water_reached"] == "yes"
    assert first["recs"]["3600000013"]["waterbody_text"] == "Example Run"


def test_the_water_answer_of_one_comment_is_the_shared_rules_own():
    text = "Manure entered Example Creek. Manure did not reach Example Pond."
    w = M.group_water([row("A0019", text)])
    own = S.water_reached_own([], [text])
    assert (w["answer"], w["words"], w["waterbody_text"]) == (own["answer"], own["words"], own["waterbody_text"])


def test_w_o_is_read_as_without_and_quoted_as_the_agency_wrote_it():
    # a spill without impacts to a waterway: the shared rules read no entry (with "w/o" as written they read yes)
    spill = "Compliance reminder sent 8-15-23 for production area spill w/o impacts to a waterway"
    assert S.water_reached_own([], [spill])["answer"] == "yes"
    assert M.group_water([row("A0019", spill)])["answer"] == "not stated"
    w = M.comment_water("The operator applied manure w/o incorporation and manure entered Example Creek.")
    assert w["answer"] == "yes" and w["waterbody_text"] == "Example Creek"
    assert w["words"] == "The operator applied manure w/o incorporation and manure entered Example Creek"
    w = M.comment_water("MANURE ENTERED EXAMPLE CREEK AFTER THE OPERATOR APPLIED IT W/O INCORPORATION.")
    assert w["words"] == "MANURE ENTERED EXAMPLE CREEK AFTER THE OPERATOR APPLIED IT W/O INCORPORATION"
    d = M.comment_water("Manure entered the tile intake after the operator applied it w/o incorporation.")
    assert d["drain_words"] == "Manure entered the tile intake after the operator applied it w/o incorporation"
    assert M._written_out("a w/o b W/O c W/out d")[0] == "a without b WITHOUT c Without d"


def test_a_record_with_w_o_keeps_the_comment_as_written(tmp_path):
    spill = "Compliance reminder sent 8-15-23 for production area spill w/o impacts to a waterway"
    _c, _d, recs = run(tmp_path, Host(archive(members(se_with(
        f'"OK0990004","3600000030","S","A0019","WW CAFO - Production Area Runoff","08/15/2023",,"{spill}","ST6",,,,,,'
    )))))
    r = recs["3600000030"]
    assert r["farm"]["water_reached"] == "not stated" and r["raw"]["comments"] == [spill]
    assert "without" not in json.dumps(r["raw"]).replace("without a permit", "").replace("Without a Valid", "")


def test_the_fish_kill_code_and_the_animal(first):
    assert first["recs"]["3600000005"]["farm"]["fish_kill"] is True
    assert "fish_kill" not in first["recs"]["3600000001"]["farm"]
    assert first["recs"]["3600000004"]["farm"]["animal"] == "swine"                  # "Liquid hog manure"
    assert first["recs"]["3600000004"]["farm"]["animal_basis"] == 'the agency\'s comment: "hog manure"'
    assert first["recs"]["3600000003"]["farm"]["animal"] == "cattle"                 # "Example Dairy"
    assert first["recs"]["3600000003"]["farm"]["animal_basis"] == 'the site\'s name: "Example Dairy"'


def test_names_and_contact_words_in_a_comment_are_published_as_written(first):
    r = first["recs"]["3600000007"]
    assert "Call 555-555-0123 or write to inspector@example.org." in r["raw"]["comments"][0]
    assert first["recs"]["3600000016"]["raw"]["comments"][0].startswith("Inspector Sam Example noted")


def test_the_agency_is_named_from_the_permit_s_state_and_the_place_from_the_facility_s(first):
    r = first["recs"]["3600000017"]        # an MD permit whose facility is in Delaware
    assert r["raw"]["state"] == "DE" and r["raw"]["permit_state"] == "MD"
    assert r["authority"] == "Agency in Maryland (EPA's file gives no agency type)"
    assert r["raw"]["record_kind_basis"].startswith("An agency in Maryland recorded this violation on June 1, 2018, ")
    assert r["raw"]["time_zone"] == "America/New_York"
    assert M.permit_state("NN0990001", {"STATE_CODE": "AZ"}) == "AZ"     # letters that name no state: the facility's


# ---------------------------------------------------------------- one record per permit and day

KS_D0A11 = '"KSG990001","3600000020","S","D0A11","WW CAFO - Discharge without a permit","05/14/2024","05/16/2024",,"ST6",,,,,,'
CO_A0016 = ('"COG990003","3600000021","S","A0016","Effluent Violations - Reported Fish Kill","03/02/2021",,'
            '"Dead fish were found below the outfall.","EP6",,,,,,')


def test_several_codes_on_one_day_are_one_record_with_every_violation(tmp_path):
    _c, doc, recs = run(tmp_path, Host(archive(members(se_with(KS_D0A11, CO_A0016)))))
    assert sorted(recs) == sorted(["3600000001", "3600000003", "3600000004", "3600000005", "3600000006",
                                   "3600000007", "3600000013", "3600000014", "3600000015", "3600000016",
                                   "3600000017"])
    r = recs["3600000001"]
    assert r["raw"]["violation_ids"] == ["3600000001", "3600000020"]
    assert r["raw"]["violation_codes"] == ["A0019", "D0A11"]
    assert [v["violation_id"] for v in r["raw"]["violations"]] == ["3600000001", "3600000020"]
    assert r["raw"]["violations"][1]["row"]["VIOLATION_CODE"] == "D0A11"
    assert r["raw"]["record_kind_basis"] == (
        'A Kansas state agency recorded these violations on May 14, 2024, at the permitted animal feeding operation '
        'Example Prairie Feedyard: "WW CAFO - Production Area Runoff" and "WW CAFO - Discharge without a permit" '
        "(codes A0019 and D0A11 in EPA's ICIS-NPDES database).")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"     # the comment's yes
    assert r["raw"]["source_end_date"] == "05/20/2024; 05/16/2024"
    assert r["raw"]["source_end_note"] == "The end dates of the recorded violations, as entered in EPA's database."
    co = recs["3600000003"]
    assert co["raw"]["violation_codes"] == ["F004C", "A0016"] and co["farm"]["fish_kill"] is True
    assert co["farm"]["water_reached"] == "yes" and co["raw"]["water_basis"] == "code"
    assert co["raw"]["comments"] == ["Dead fish were found below the outfall."]
    assert doc["meta"]["violations"] == 13 and doc["meta"]["records_of_several_violations"] == 2
    assert doc["meta"]["violations_in_them"] == 4 and doc["meta"]["by_code"]["D0A11"] == 3
    # the merged-away ids are no record of their own, and the state keeps each violation
    assert "3600000020" not in recs and "3600000021" not in recs
    assert {"3600000020", "3600000021"} <= set(saved(tmp_path)["records"])
    d = detail_of(r)
    assert d["report_kind"] == "WW CAFO - Production Area Runoff; WW CAFO - Discharge without a permit"
    assert d["description"] == "Staff observed manure runoff from the production area entering Example Creek."


def test_the_record_s_id_is_the_lowest_violation_id_whatever_the_file_s_order(tmp_path):
    lines = se_with(KS_D0A11).splitlines(keepends=True)
    body = lines[0] + b"".join(reversed(lines[1:]))
    _c, _d, recs = run(tmp_path, Host(archive(members(body))))
    assert recs["3600000001"]["raw"]["violation_ids"] == ["3600000001", "3600000020"]
    assert recs["3600000001"]["raw"]["row"]["NPDES_VIOLATION_ID"] == "3600000001"


def test_any_code_of_a_discharge_to_a_water_and_any_comment_s_yes_answer_for_the_day():
    rows = [row("A0019", "Manure was spread on frozen ground."), row("F017C")]
    w = M.group_water(rows)
    assert w["answer"] == "yes" and w["words"] == M.FINDINGS["F017C"]
    rows = [row("D0A11", "The lagoon was full."), row("A0019", "Manure entered Example Creek.")]
    w = M.group_water(rows)
    assert w["answer"] == "yes" and w["waterbody_text"] == "Example Creek" and w["basis"] == "comment"
    assert M.group_water([row("D0A11", "The lagoon was full."), row("A0019")])["answer"] == "not stated"


def test_a_violation_gone_from_a_day_stays_in_its_record_marked(tmp_path):
    run(tmp_path, Host(archive(members(se_with(KS_D0A11)))))
    _c, doc, recs = run(tmp_path, Host(archive(members()), etag='"next"'), LATER)
    r = recs["3600000001"]
    assert r["raw"]["violation_ids"] == ["3600000001", "3600000020"]
    assert r["raw"]["violations"][1]["no_longer_listed_since"] == "2026-12-26"
    assert "no_longer_listed_since" not in r["raw"] and "no_longer_listed_since" not in r["raw"]["violations"][0]


# ---------------------------------------------------------------- a permit that leaves the farm set

def without_permit(monkeypatch, *permits, words=FP.NOT_A_FARM):
    real = FP.read_farm_permits

    def fake(c, a):
        out = real(c, a)
        out.update({p: ("out", words) for p in permits})
        return out
    monkeypatch.setattr(M.FP, "read_farm_permits", fake)


def test_a_record_whose_permit_leaves_the_farm_set_leaves_the_records(tmp_path, monkeypatch):
    run(tmp_path, Host(archive(members())))
    with monkeypatch.context() as m:
        without_permit(m, "KSG990001")
        _c, doc, recs = run(tmp_path, Host(archive(members()), etag='"next"'), LATER)
    assert doc["ok"] is True and "3600000001" not in recs and len(recs) == 10
    assert doc["meta"]["left_out"][LEFT_SET] == 1 and doc["meta"]["left_the_farm_set"] == 1
    kept = saved(tmp_path)["records"]["3600000001"]
    assert kept["left_set_at"] == LATER and kept["left_set_class"] == ["out", FP.NOT_A_FARM]
    assert "gone_at" not in kept
    # a later read that holds the permit in the set again lists the record again, its marks cleared
    _c, doc, recs = run(tmp_path, Host(archive(members()), etag='"third"'), "2026-12-26T10:00:00Z")
    assert "3600000001" in recs and doc["meta"]["left_out"][LEFT_SET] == 0
    assert "left_set_at" not in saved(tmp_path)["records"]["3600000001"]


def test_a_row_gone_from_the_file_at_a_permit_out_of_the_set_leaves_the_records_too(tmp_path, monkeypatch):
    run(tmp_path, Host(archive(members())))
    with monkeypatch.context() as m:
        without_permit(m, "KSG990001")
        _c, doc, recs = run(tmp_path, Host(archive(members(se_without("3600000001"))), etag='"next"'), LATER)
    assert doc["ok"] is True and "3600000001" not in recs and len(recs) == 10
    assert doc["meta"]["left_out"][LEFT_SET] == 1
    assert "gone_at" not in saved(tmp_path)["records"]["3600000001"]


def test_a_row_gone_from_the_file_at_a_permit_of_the_set_keeps_its_record(tmp_path):
    run(tmp_path, Host(archive(members())))
    _code, doc, recs = run(tmp_path, Host(archive(members(se_without("3600000004"))), etag='"next"'), LATER)
    assert len(recs) == 11 and doc["ok"] is True
    gone = recs["3600000004"]["raw"]
    assert gone["no_longer_listed_since"] == "2026-12-26" and gone["no_longer_listed_reason"] == \
        "the violation is no longer in EPA's file"
    assert gone["last_seen_in_source"] == "2026-12-25"
    _code, doc, recs = run(tmp_path, Host(archive(members()), etag='"third"'), "2026-12-26T10:00:00Z")
    assert "no_longer_listed_since" not in recs["3600000004"]["raw"] and len(recs) == 11


def test_a_code_changed_to_one_that_is_no_finding_is_said_so(tmp_path):
    run(tmp_path, Host(archive(members())))
    body = SE.read_bytes().replace(b'"3600000004","S","D0011","Permit Violations - Discharge Without a Valid Permit"',
                                   b'"3600000004","S","B0019","Management Practice Violations - Best Management '
                                   b'Practice Deficiencies"')
    _c, _d, recs = run(tmp_path, Host(archive(members(body)), etag='"next"'), LATER)
    assert recs["3600000004"]["raw"]["no_longer_listed_reason"] == (
        'the violation\'s code is now B0019 "Management Practice Violations - Best Management Practice Deficiencies", '
        "which is no discharge finding")
    assert recs["3600000004"]["raw"]["row"]["VIOLATION_CODE"] == "D0011"            # the finding's row as read


# ---------------------------------------------------------------- runs: unchanged, changed, short, failed

def test_a_run_with_the_archive_unchanged_asks_only_the_probe(tmp_path):
    host = Host(archive(members()))
    run(tmp_path, host)
    n = len(host.calls)
    assert n == 9           # the tail, the two code members twice each, the components, the permits, the violations
    #                         and the facilities: one range each in a small archive
    code, doc, recs = run(tmp_path, host, LATER)
    assert len(host.calls) == n + 1 and doc["meta"]["read"]["note"] == "unchanged archive" and len(recs) == 11
    assert doc["ok"] is True and "last_failure" not in saved(tmp_path)["read"]
    code, doc, _ = run(tmp_path, host, "2026-12-26T04:00:00Z")
    assert len(host.calls) == n + 1 and doc["meta"]["read"]["note"] == "not due"


def test_the_requests_are_a_second_apart(tmp_path):
    pauses = []
    host = Host(archive(members()))
    run(tmp_path, host, sleep=pauses.append)
    assert pauses == [B.PAUSE_S] * (len(host.calls) - 1) and B.PAUSE_S == 1.0


def test_a_read_neither_duplicates_nor_loses(tmp_path):
    run(tmp_path, Host(archive(members())))
    _code, doc, recs = run(tmp_path, Host(archive(members()), etag='"next"'), LATER)
    assert len(recs) == 11 and len(doc["records"]) == 11 and doc["ok"] is True


def test_a_short_read_keeps_the_saved_records_and_its_archive_is_not_read_again(tmp_path):
    run(tmp_path, Host(archive(members())))
    short = members(se_without("3600000001", "3600000003"))
    host = Host(archive(short), etag='"short"')
    _c, doc, recs = run(tmp_path, host, LATER)
    assert doc["ok"] is False and len(recs) == 11 and "short read" in doc["error"]
    assert all("no_longer_listed_since" not in r["raw"] for r in recs.values())
    n = len(host.calls)
    _c, doc, _r = run(tmp_path, host, "2026-12-26T07:00:00Z")
    assert len(host.calls) == n + 1 and doc["meta"]["read"]["note"] == "archive refused as short earlier: not read again"
    assert doc["ok"] is False


NINE, EIGHT = ("3600000001", "3600000003"), ("3600000001", "3600000003", "3600000004")


@pytest.mark.parametrize("third", [EIGHT, NINE], ids=["9, 8, 8", "9, 8, 9"])
def test_a_drop_that_persists_a_day_on_is_taken(tmp_path, third):
    run(tmp_path, Host(archive(members())))                                         # 11 findings
    _c, doc, _r = run(tmp_path, Host(archive(members(se_without(*NINE))), etag='"a"'), LATER)
    assert doc["ok"] is False and "holds 9 findings" in doc["error"]
    # 8 findings six hours on: as short, but sooner than a day: it waits, the first answer's time and counts kept
    _c, doc, _r = run(tmp_path, Host(archive(members(se_without(*EIGHT))), etag='"b"'), "2026-12-26T09:00:00Z")
    assert doc["ok"] is False and "holds 8 findings" in doc["error"]
    waiting = saved(tmp_path)["read"]["short_answer"]
    assert waiting["at"] == LATER and waiting["sizes"]["findings"] == 9
    # a day after the first short answer, as short or shorter than it: taken
    _c, doc, recs = run(tmp_path, Host(archive(members(se_without(*third))), etag='"c"'), "2026-12-27T04:00:00Z")
    assert doc["ok"] is True
    acc = doc["meta"]["read"]["accepted_short"][0]
    assert acc["sizes"]["findings"] == 11 - len(third) and acc["first_short_sizes"]["findings"] == 9
    assert recs["3600000001"]["raw"]["no_longer_listed_since"] == "2026-12-27"
    assert ("no_longer_listed_since" in recs["3600000004"]["raw"]) is (third == EIGHT)
    # the next archive is judged against the taken counts
    _c, doc, _r = run(tmp_path, Host(archive(members(se_without(*EIGHT))), etag='"d"'), "2026-12-27T08:00:00Z")
    assert doc["ok"] is True and "short_answer" not in saved(tmp_path)["read"]


def test_a_short_answer_that_rises_waits_again(tmp_path):
    run(tmp_path, Host(archive(members())))
    _c, doc, _r = run(tmp_path, Host(archive(members(se_without(*EIGHT))), etag='"a"'), LATER)
    assert doc["ok"] is False
    # a day on, 9 findings: above the waiting 8, so it waits in its place
    _c, doc, _r = run(tmp_path, Host(archive(members(se_without(*NINE))), etag='"b"'), "2026-12-27T04:00:00Z")
    assert doc["ok"] is False and saved(tmp_path)["read"]["short_answer"]["sizes"]["findings"] == 9
    assert saved(tmp_path)["read"]["short_answer"]["at"] == "2026-12-27T04:00:00Z"
    _c, doc, _r = run(tmp_path, Host(archive(members(se_without(*NINE))), etag='"c"'), "2026-12-28T05:00:00Z")
    assert doc["ok"] is True


def test_a_failed_request_keeps_the_saved_records_and_is_tried_again(tmp_path):
    run(tmp_path, Host(archive(members())))
    _c, doc, recs = run(tmp_path, Host(archive(members()), etag='"x"', status=503), LATER)
    assert doc["ok"] is False and len(recs) == 11
    assert doc["error"].startswith("archive: the read of 2026-12-26T03:00:00Z failed (server_error: ")
    assert "failed_archive" not in saved(tmp_path)["read"]
    host = Host(archive(members()), etag='"x"')
    _c, doc, _r = run(tmp_path, host, "2026-12-26T06:00:00Z")
    assert doc["ok"] is True and len(host.calls) == 9


def test_an_archive_that_changes_during_the_read_is_tried_again(tmp_path):
    class Moving(Host):
        def __call__(self, url, headers=None, **kw):
            r = super().__call__(url, headers=headers, **kw)
            self.etag = '"moved"'
            return r
    run(tmp_path, Host(archive(members())))
    _c, doc, _r = run(tmp_path, Moving(archive(members()), etag='"x"'), LATER)
    assert doc["ok"] is False and "refused: the archive changed during the read" in doc["error"]
    assert "failed_archive" not in saved(tmp_path)["read"]


def _content_case(tmp_path, bad: dict, expect: str):
    run(tmp_path, Host(archive(members())))
    host = Host(archive(bad), etag='"bad"')
    _c, doc, recs = run(tmp_path, host, LATER)
    assert doc["ok"] is False and len(recs) == 11 and expect in doc["error"]
    failed = saved(tmp_path)["read"]["failed_archive"]
    assert failed["archive"]["etag"] == '"bad"' and failed["at"] == LATER
    n = len(host.calls)
    _c, doc, _r = run(tmp_path, host, "2026-12-26T07:00:00Z")
    assert len(host.calls) == n + 1 and doc["ok"] is False
    assert doc["meta"]["read"]["note"] == "archive failed on its content earlier: not read again"
    assert expect in doc["error"]
    # EPA's next archive is read
    _c, doc, _r = run(tmp_path, Host(archive(members()), etag='"next"'), "2026-12-26T11:00:00Z")
    assert doc["ok"] is True and "failed_archive" not in saved(tmp_path)["read"]
    return n


def test_a_missing_member_is_the_archive_s_and_found_in_its_directory_first(tmp_path):
    bad = members()
    del bad[M.SE_MEMBER]
    n = _content_case(tmp_path, bad, "the archive's directory holds no NPDES_SE_VIOLATIONS.csv")
    assert n == 1           # the tail only: no member is read


def test_a_dropped_column_is_the_archive_s(tmp_path):
    lines = SE.read_text().splitlines()
    cut = "\n".join(",".join(c.split(",")[:8]) for c in lines[:1]) + "\n"
    _content_case(tmp_path, members(cut.encode()), "columns: a column the reader uses is missing")


def test_an_unknown_permit_type_is_the_archive_s(tmp_path):
    permits = (OPS_FIX / OPS_MEMBERS[EPA.PERMITS]).read_bytes().replace(b",SD0990016,0,NON-POTW,SIN,",
                                                                        b",SD0990016,0,NON-POTW,ZZZ,")
    _content_case(tmp_path, members(replace={EPA.PERMITS: permits}), "permit type code")


def test_a_malformed_member_is_the_archive_s_on_its_second_read(tmp_path):
    run(tmp_path, Host(archive(members())))
    host = Host(archive(members(se_with('"KSG990001","3600000040","S"'))), etag='"bad"')
    _c, doc, _r = run(tmp_path, host, LATER)
    assert "malformed" in doc["error"] and "failed_archive" not in saved(tmp_path)["read"]
    _c, doc, _r = run(tmp_path, host, "2026-12-26T06:00:00Z")
    assert saved(tmp_path)["read"]["failed_archive"]["archive"]["etag"] == '"bad"'
    n = len(host.calls)
    _c, doc, _r = run(tmp_path, host, "2026-12-26T09:00:00Z")
    assert len(host.calls) == n + 1 and doc["meta"]["read"]["note"] == "archive failed on its content earlier: not read again"


def test_a_run_stopped_from_outside_leaves_its_attempt_saved(tmp_path):
    run(tmp_path, Host(archive(members())))
    inner = Host(archive(members()), etag='"x"')

    def stopped(url, headers=None, **kw):
        if len(inner.calls) == 4:
            raise KeyboardInterrupt     # the feed's cap ends the process in the middle of the read
        return inner(url, headers=headers, **kw)
    with pytest.raises(KeyboardInterrupt):
        M.main(["--at", LATER, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "events.json")],
               get=stopped, sleep=lambda s: None)
    rd = saved(tmp_path)["read"]
    assert rd["checked_at"] == LATER and rd["last_failure"] == {"at": LATER, "reason": M.CUT_WORDS}
    host = Host(archive(members()), etag='"x"')
    _c, doc, recs = run(tmp_path, host, "2026-12-26T04:00:00Z")        # an hour on: not due, nothing asked
    assert host.calls == [] and doc["meta"]["read"]["note"] == "not due" and len(recs) == 11
    assert "the run stopped before the read ended" in doc["error"]
    _c, doc, _r = run(tmp_path, host, "2026-12-26T06:30:00Z")          # RETRY_H on: read whole
    assert len(host.calls) == 9 and doc["ok"] is True


def test_a_read_with_no_finding_fails_and_writes_none(tmp_path):
    body = b"\n".join(SE.read_bytes().splitlines()[:1]) + b"\n"
    code, doc, recs = run(tmp_path, Host(archive(members(body))))
    assert code == 1 and doc["ok"] is False and recs == {}
    assert "no farm permit or no finding" in doc["error"]


def test_an_unreadable_state_stops_the_run_before_any_request(tmp_path):
    (tmp_path / "state.json").write_text("{not json")
    host = Host(archive(members()))
    code, doc, _r = run(tmp_path, host)
    assert code == 1 and host.calls == [] and doc["ok"] is False
    assert (tmp_path / "state.json").read_text() == "{not json"


def test_the_run_limit_is_25_minutes_and_a_read_that_passes_it_keeps_the_saved_records(tmp_path):
    assert M.RUN_LIMIT_S == 25 * 60
    run(tmp_path, Host(archive(members())))
    t = iter([0.0, 0.0] + [2000.0] * 50)
    _c, doc, recs = run(tmp_path, Host(archive(members()), etag='"y"'), LATER, clock=lambda: next(t))
    assert doc["ok"] is False and "time limit" in doc["error"] and len(recs) == 11
    assert "failed_archive" not in saved(tmp_path)["read"]


def test_the_feed_cap_is_above_the_run_limit():
    make = (ROOT / "Makefile").read_text()
    m = re.search(r"^export FEED_CAP_ingest_us_epa_icis_farm_sev \?= (\d+)$", make, re.M)
    assert m and int(m.group(1)) > M.RUN_LIMIT_S


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "MAX_REQUESTS", 3)
    host = Host(archive(members()))
    _c, doc, _r = run(tmp_path, host)
    assert len(host.calls) == 3 and doc["ok"] is False and "budget" in doc["error"]


def test_every_range_asks_with_the_archive_s_etag():
    host = Host(archive(members()))
    c = ctx(host, cap=40)
    M.read_all(c, EPA.archive_info(c), set())
    assert all(h.get("If-Match") == ETAG for h in host.calls[1:])


# ---------------------------------------------------------------- the tie to EGLE's own records

def egle(eid, permits, started, days=None):
    raw = {"permit_numbers": permits}
    if days:
        raw["start_days"] = days
    return {"source_id": M.EGLE_SOURCE, "event_id": f"{M.EGLE_SOURCE}:{eid}", "started_at": started, "raw": raw}


def sev(vid, permit, started):
    return {"event_id": EID + vid, "started_at": started, "duplicate_of": None, "raw": {"npdes_id": permit}}


def test_a_record_egle_also_holds_at_the_permit_and_day_links_to_egle_s_record():
    recs = [sev("1", "MIG019001", "2021-07-28T00:00:00-04:00"), sev("2", "MIG019002", "2022-03-01T00:00:00-05:00"),
            sev("3", "MIG019003", "2023-05-02T00:00:00-04:00"), sev("4", "MIG019004", None),
            sev("5", "MIG019005", "2024-08-17T00:00:00-04:00")]
    others = [egle("a", ["MIG019001", "MI0099999"], "2021-07-28T00:00:00-04:00"),
              egle("b", ["MIG019002"], "2022-03-02T00:00:00-05:00"),                  # another day
              egle("c", ["MIG019003"], "2023-05-02T00:00:00-04:00"), egle("d", ["MIG019003"], "2023-05-02T00:00:00-04:00"),
              egle("e", ["MIG019005"], "2024-08-16T00:00:00-04:00", ["2024-08-16", "2024-08-17"])]
    counts = M.link_egle(recs, others)
    assert recs[0]["duplicate_of"] == f"{M.EGLE_SOURCE}:a"
    assert recs[0]["raw"]["duplicate_basis"] == (
        "The Michigan Department of Environment, Great Lakes, and Energy lists its own violation record at the same "
        "permit, MIG019001, on the same day, July 28, 2021.")
    assert recs[1]["duplicate_of"] is None and recs[3]["duplicate_of"] is None
    assert recs[2]["duplicate_of"] is None and recs[2]["raw"]["possible_matches"] == [f"{M.EGLE_SOURCE}:c",
                                                                                       f"{M.EGLE_SOURCE}:d"]
    assert recs[4]["duplicate_of"] == f"{M.EGLE_SOURCE}:e"          # a later release row of EGLE's record
    assert counts == {"egle_records": 5, "linked": 2, "several_candidates": 1}
    # a second link starts clean
    M.link_egle(recs, [])
    assert all(r["duplicate_of"] is None and "duplicate_basis" not in r["raw"] for r in recs)


def test_the_link_step_runs_after_the_feeds_and_keeps_the_file_s_health(tmp_path, first):
    doc = dict(first["doc"], records=[dict(r) for r in first["doc"]["records"]])
    ks = next(r for r in doc["records"] if r["source_record_id"] == "3600000001")
    ks["raw"] = dict(ks["raw"], npdes_id="MIG019001")
    (tmp_path / f"{M.SOURCE_ID}.json").write_text(json.dumps(doc))
    (tmp_path / f"{M.EGLE_SOURCE}.json").write_text(json.dumps(
        {"records": [egle("a", ["MIG019001"], "2024-05-14T00:00:00-04:00")]}))
    assert LINK.run(tmp_path) == 0
    out = json.loads((tmp_path / f"{M.SOURCE_ID}.json").read_text())
    linked = [r for r in out["records"] if r.get("duplicate_of")]
    assert [r["source_record_id"] for r in linked] == ["3600000001"]
    assert out["meta"]["links_to_egle"] == {"egle_records": 1, "linked": 1, "several_candidates": 0,
                                            "egle_file": "read"}
    assert out["ok"] is True and out["fetched_at"] == first["doc"]["fetched_at"]
    assert detail_of(linked[0])["notes"].endswith("on the same day, May 14, 2024.")
    make = (ROOT / "Makefile").read_text()
    line = next(x for x in make.splitlines() if x.startswith("INGEST_SNAPSHOTS ="))
    assert re.search(r"\bus_epa_icis_farm_sev_link\b", line)
    assert "not a feed" in (ROOT / "pipeline" / "ingest" / "us_epa_icis_farm_sev_link.py").read_text()


# ---------------------------------------------------------------- the source file, the step list, the words

def test_the_source_file_and_the_step_list_name_the_reader():
    y = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text())
    assert y["id"] == M.SOURCE_ID and y["name"] == "Discharge findings at permitted animal feeding operations" and y["level"] == "federal"
    assert y["event_types"] == ["farm_release"] and y["role"] == "events" and y["enabled"] is True
    assert y["operation_tie"] == {"fields": ["raw.npdes_id"], "list_key": "npdes_permit",
                                  "number_name": "permit number", "never": []}
    assert set(y["states"]) == set(EPA.JURISDICTIONS)
    assert y["access_detail"].startswith("EPA's ICIS-NPDES database holds the violations that state agencies, EPA "
                                         "and other agencies record at permitted animal feeding operations.")
    assert not re.search(r"\bfarms?\b", y["access_detail"], re.I)
    assert "us_epa_icis_farm_sev (the single-event violations of EPA's ICIS-NPDES" in (ROOT / "Makefile").read_text()


def test_our_sentences_say_what_the_record_is_in_the_positive(first):
    y = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text())
    texts = [M.TIME_NOTE, M.END_NOTE, M.END_NOTE_MANY, M.FACILITY_POINT_NOTE, *M.CLASS_PLACE.values(),
             *M.CLASS_PLACE_NO_NAME.values(), *M.LEFT_OUT.values(), y["access_detail"], y["notes"],
             *(w for pair in M.AGENCY_WORDS.values() for w in pair), *M.OTHER_AGENCY, *M.BLANK_AGENCY,
             *(r["raw"]["record_kind_basis"] for r in first["recs"].values())]
    for s in texts:
        # one parenthesis may hold the distinction a reader needs; EPA's own words in quotes are EPA's
        outside = re.sub(r'"[^"]*"', " ", re.sub(r"\([^()]*\)", " ", s, count=1))
        assert not {"safe", "clean", "never", "not"} & set(re.findall(r"[a-z]+", outside.lower())), s
        assert not {"safe", "clean", "never"} & set(re.findall(r"[a-z]+", re.sub(r'"[^"]*"', " ", s).lower())), s
        assert len(re.findall(r"\(", re.sub(r'"[^"]*"', " ", s))) <= 1, s
    for v in M.LEFT_OUT.values():
        assert label_fault(v) is None


def test_the_left_out_counts_reach_the_meta_in_their_public_words(first):
    assert set(first["doc"]["meta"]["left_out"]) == set(M.LEFT_OUT.values())
