"""EPA's inspection, enforcement, violation and schedule records at farm permits (operations/us_epa_icis_farm_history.py),
on invented rows: the feeding operation list's fixture members for the farm permit set (fixtures/operations/epa-icis-*)
and invented record and case members (fixtures/us_epa_icis_farm_history/), packed into two ZIP archives and served by
range requests the way EPA's host answers them (tests/test_operations_epa.Host). Every name, place and number is
invented. Expected values are written out here, never read from the reader's own tables.
Run from pipeline/: python -m pytest tests/test_us_epa_icis_farm_history.py -q
"""
from __future__ import annotations

import io
import json
import re
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

from ingest import us_epa_icis_farm_sev as SEV
from operations import base as B
from operations import record_schema as RS
from operations import us_epa_icis_farm_history as M
from tests.test_operations_epa import FIX as OPS_FIX, MEMBERS as OPS_MEMBERS, Host

ROOT = Path(__file__).resolve().parents[2]
FX = Path(__file__).parent / "fixtures" / "us_epa_icis_farm_history"
AT = "2026-12-22T07:41:00Z"
LATER = "2026-12-29T07:41:00Z"
ID = "us-epa-icis-farm-history:"
UPDATED = "2026-12-20T20:34:43Z"
CASE_MODIFIED = "Sat, 19 Dec 2026 23:06:45 GMT"
RECORD_MEMBERS = (M.INSPECTIONS, M.INFORMAL, M.FORMAL, M.SE, M.PS, M.CS, M.LINKS)


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def zipped(members: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in members.items():
            z.writestr(name, body)
    return buf.getvalue()


def npdes(replace: dict | None = None, drop=()) -> bytes:
    out = {n: (OPS_FIX / f).read_bytes() for n, f in OPS_MEMBERS.items()}
    out.update({n: (FX / n).read_bytes() for n in RECORD_MEMBERS})
    out.update(replace or {})
    return zipped({k: v for k, v in out.items() if k not in drop})


def cases(replace: dict | None = None, drop=()) -> bytes:
    out = {n: (FX / n).read_bytes() for n in (M.CASE_MEMBER, M.CONCLUSIONS)}
    out.update(replace or {})
    return zipped({k: v for k, v in out.items() if k not in drop})


class Two:
    """EPA's host for both archives: the ICIS download and the case download, by address."""

    def __init__(self, icis: Host, case: Host):
        self.icis, self.case, self.calls = icis, case, []

    def __call__(self, url, headers=None, **kw):
        self.calls.append((url, dict(headers or {}).get("Range")))
        return (self.case if url == M.CASE_URL else self.icis)(url, headers=headers, **kw)


def host(icis: bytes | None = None, case: bytes | None = None, icis_etag='"i-1"', case_etag='"c-1"', **kw) -> Two:
    return Two(Host(icis if icis is not None else npdes(), etag=icis_etag, **kw),
               Host(case if case is not None else cases(), etag=case_etag, modified=CASE_MODIFIED))


def run(state: Path, h, at=AT, cap=M.MAX_REQUESTS, clock=None) -> dict:
    ctx = B.Context(source_id=M.SOURCE_ID, read_at=at, meter=B.Meter(cap), get=h, sleep=lambda s: None)
    return B.run_records(M, ctx, state, **({"clock": clock} if clock else {}))


def saved(state: Path) -> dict:
    return json.loads((state / f"{M.SOURCE_ID}.json").read_text())


def recs(state: Path) -> dict:
    return {r["record_id"][len(ID):]: r for r in saved(state)["records"]}


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    import os
    os.environ.pop("WEBSHARE_API", None)
    state = tmp_path_factory.mktemp("first") / "ops"
    h = host()
    entry = run(state, h)
    return {"entry": entry, "recs": recs(state), "doc": saved(state), "host": h, "state": state}


def base_fields(permit, state, kind, rid):
    return {"record_id": ID + rid, "source_id": M.SOURCE_ID, "state": state, "number": permit, "kind": kind,
            "record_url": f"https://echo.epa.gov/detailed-facility-report?fid={permit}", "source_updated_at": UPDATED,
            "retrieved_at": AT}


# ---------------------------------------------------------------- one record per act

def test_the_read_is_accepted_with_its_counts(first):
    e = first["entry"]
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert e["last_run"]["archives_read"] == ["npdes_downloads.zip", "case_downloads.zip"]
    assert e["last_run"]["by_kind"] == {"inspection": 10, "informal_action": 4, "formal_action": 9, "violation": 2,
                                        "report_schedule": 3, "order_schedule": 1}
    assert first["doc"]["count"] == 29 and first["doc"]["version"] == M.VERSION
    assert first["doc"]["source_times"] == {"npdes_downloads.zip": UPDATED, "case_downloads.zip": "2026-12-19T23:06:45Z"}


def test_an_inspection_is_one_record_with_its_fields_as_written(first):
    assert first["recs"]["inspection-KSG990001-3600000001"] == {
        **base_fields("KSG990001", "KS", "inspection", "inspection-KSG990001-3600000001"),
        "kind_as_written": "Evaluation", "kind_code": "CEI", "agency": "state", "date": "2026-05-06",
        "date_kind": "inspection_end"}
    # no end date: the begin date, said so; the outcome as written
    r = first["recs"]["inspection-NE0990002-3600000003"]
    assert (r["date"], r["date_kind"], r["outcome_as_written"]) == ("2025-03-02", "inspection_begin", "No Violation")


def test_an_inspection_with_two_types_is_one_record_with_its_types_joined(first):
    r = first["recs"]["inspection-KSG990001-3600000002"]
    assert (r["kind_as_written"], r["kind_code"], r["agency"]) == (
        "Evaluation; Reconnaissance without Sampling", "CEI; REC", "epa")
    assert [k for k in first["recs"] if k.startswith("inspection-KSG990001-3600000002")] == [
        "inspection-KSG990001-3600000002"]
    assert first["doc"]["notes"]["NPDES_INSPECTIONS.csv: acts entered under two or more types, types joined"] == 1


def test_a_doubled_informal_row_is_one_record_and_counted(first):
    assert first["recs"]["informal-KSG990001-3700000001"] == {
        **base_fields("KSG990001", "KS", "informal_action", "informal-KSG990001-3700000001"),
        "kind_as_written": "Notice of Violation", "kind_code": "NOV", "agency": "state", "date": "2026-04-03",
        "date_kind": "achieved"}
    assert first["doc"]["notes"]["NPDES_INFORMAL_ENFORCEMENT_ACTIONS.csv: rows repeating another in every column read, read once"] == 1


def test_an_act_under_two_permits_is_a_record_under_each_naming_the_other(first):
    ks, ne = first["recs"]["formal-KSG990001-3800000001"], first["recs"]["formal-NE0990002-3800000001"]
    assert (ks["other_numbers"], ne["other_numbers"]) == (["NE0990002"], ["KSG990001"])
    assert (ks["state"], ne["state"]) == ("KS", "NE")
    assert ks["amount_assessed"] == ne["amount_assessed"] == 70000
    # an amount counts once per act in any total
    from export.operation_records import amount_total
    assert amount_total([ks, ne]) == 70000
    assert amount_total([ks, ne, first["recs"]["formal-NYG990010-3800000003"]]) == 73520
    assert first["recs"]["informal-KSG990001-3700000003"]["other_numbers"] == ["NE0990002"]


def test_a_case_joins_the_epa_order_that_names_it_and_is_never_a_record(first):
    r = first["recs"]["formal-KSG990001-3800000001"]
    assert {k: r.get(k) for k in ("case_number", "status_as_written", "outcome_as_written", "title_as_written",
                                  "description_as_written", "amount_basis")} == {
        "case_number": "07-2025-0099", "status_as_written": "Closed", "outcome_as_written": "Final Order With Penalty",
        "title_as_written": "EXAMPLE PRAIRIE FEEDYARD", "description_as_written": "Example summary of the order.",
        "amount_basis": "action"}
    # no record of a case: every record is an act at a permit
    assert all(not k.startswith("case") for k in first["recs"])
    assert "05-2020-0001" not in json.dumps(first["doc"])          # a case no farm order names is never kept
    # an order with no amount takes the case conclusions' penalties, said so
    r = first["recs"]["formal-COG990003-3800000002"]
    assert (r["amount_assessed"], r["amount_basis"], r["status_as_written"]) == (7500, "case_conclusions",
                                                                                 "Final Order Issued")
    # a case whose rows disagree joins nothing; an order whose case the file lacks keeps its case number only
    assert "status_as_written" not in first["recs"]["formal-COG990003-3800000005"]
    r = first["recs"]["formal-NYG990010-3800000007"]
    assert r["case_number"] == "02-2019-0042" and "status_as_written" not in r and "amount_assessed" not in r
    assert first["doc"]["notes"]["EPA actions joined to their case"] == 3
    assert first["doc"]["notes"]["cases whose rows disagree, joined to nothing"] == 1


def test_a_state_order_carries_no_case_number_and_its_own_penalty_column(first):
    r = first["recs"]["formal-NYG990010-3800000003"]
    assert (r["agency"], r["amount_assessed"], r["amount_basis"], "case_number" in r) == ("state", 3520, "action",
                                                                                          False)
    assert first["recs"]["formal-NYG990010-3800000004"]["amount_assessed"] == 80000
    assert "federal_amount_assessed" not in first["recs"]["formal-NYG990010-3800000004"]
    # a state order whose two columns differ: the state column is its own amount, the federal one under its own name
    r = first["recs"]["formal-NYG990010-3800000008"]
    assert (r["agency"], r["amount_assessed"], r["amount_basis"], r["federal_amount_assessed"]) == (
        "state", 2500, "action", 1000)
    assert "state_local_amount_assessed" not in r and "case_number" not in r
    # both columns with different amounts: the action's own, and the other column's under its own name
    r = first["recs"]["formal-COG990003-3800000005"]
    assert (r["amount_assessed"], r["state_local_amount_assessed"]) == (633334, 1399667)
    # an amount of 0 is no amount, counted
    assert "amount_assessed" not in first["recs"]["formal-KSG990001-3800000006"]
    assert first["doc"]["notes"]["penalty amounts of 0, written as no amount"] == 1


def test_a_c40_row_with_and_without_a_received_date(first):
    got = first["recs"]["violation-4000000001"]
    assert got == {**base_fields("NYG990010", "NY", "report_schedule", "violation-4000000001"),
                   "kind_as_written": "C40 Schedule Event unachieved and not reported", "kind_code": "C40",
                   "schedule_item_as_written": "CAFO Annual Report", "schedule_item_code": "PR003",
                   "schedule_event_id": "5000001", "date": "2020-03-31", "date_kind": "due",
                   "received_date": "2020-08-10"}
    without = first["recs"]["violation-4000000002"]
    assert without["kind_code"] == "C40" and "received_date" not in without and "received_date_as_written" not in without
    assert first["recs"]["violation-4100000001"]["kind"] == "order_schedule"
    assert (first["recs"]["violation-4100000001"]["done_date"], first["recs"]["violation-4100000001"]["received_date"]) \
        == ("2024-05-20", "2024-05-20")


def test_each_schedule_record_carries_its_schedule_events_own_id_and_no_other_record_does(first):
    # PERM_SCHEDULE_EVENT_ID on a permit schedule record, COMP_SCHEDULE_EVENT_ID on an order schedule record
    got = {k: r.get("schedule_event_id") for k, r in first["recs"].items() if r["kind"].endswith("_schedule")}
    assert got == {"violation-4000000001": "5000001", "violation-4000000002": "5000002",
                   "violation-4000000003": "5000003", "violation-4100000001": "6000001"}
    assert not any("schedule_event_id" in r for r in first["recs"].values() if not r["kind"].endswith("_schedule"))
    assert M.VERSION == 2


def test_the_violation_records_of_one_schedule_event_are_each_a_record_sharing_the_events_id(tmp_path):
    # EPA's file enters one schedule event under a violation record per status code as the event's status changes
    ps = (FX / M.PS).read_text() + \
        '"NYG990010","4000000009","5000001","P","C10","Schedule Event reported late","PR003","CAFO Annual Report",' \
        '"03/31/2020","","","","","","","08/10/2020","08/10/2020"\n'
    cs = (FX / M.CS).read_text() + \
        '"COG990003","4100000002","C","6000001","1","C20","Schedule Event achieved late but reported","CS010",' \
        '"Status/Progress Report","05/01/2024","05/20/2024","","","","","","","05/20/2024"\n' + \
        '"COG990003","4100000003","C","6000002","1","C10","Schedule Event reported late","CS010",' \
        '"Status/Progress Report","06/01/2024","06/20/2024","","","","","","","06/20/2024"\n'
    state = tmp_path / "ops"
    e = run(state, host(icis=npdes({M.PS: ps.encode(), M.CS: cs.encode()})))
    assert e["failure"] is None and saved(state)["count"] == 32
    got = recs(state)
    assert (got["violation-4000000009"]["schedule_event_id"], got["violation-4000000009"]["kind_code"]) == \
        ("5000001", "C10")
    assert got["violation-4000000001"]["schedule_event_id"] == "5000001"
    # an order schedule's event id is its own column's, never the permit schedule's
    assert [got[f"violation-41000000{i:02d}"]["schedule_event_id"] for i in (1, 2, 3)] == \
        ["6000001", "6000001", "6000002"]
    for r in got.values():
        RS.check_record(r)


def test_a_blank_date_gives_no_date_and_a_malformed_one_is_kept_as_written_apart(first):
    blank = first["recs"]["inspection-COG990003-3600000004"]
    assert not {"date", "date_as_written", "date_kind"} & set(blank)
    for rid, written in (("inspection-COG990003-3600000005", "03/16/0187"),     # before 1970
                         ("inspection-NYG990010-3600000006", "13/45/2020"),     # unreadable
                         ("inspection-NYG990010-3600000007", "01/05/2027")):    # after the file's own date
        r = first["recs"][rid]
        assert (r.get("date"), r["date_as_written"], r["date_kind"]) == (None, written, "inspection_end")
    assert first["recs"]["violation-4000000003"]["received_date_as_written"] == "02/30/2022"
    assert first["recs"]["violation-4000000003"]["done_date"] == "2022-07-15"
    assert first["doc"]["notes"]["records with no date"] == 1
    assert first["doc"]["notes"]["records whose date is kept as written (no date)"] == 3


@pytest.mark.parametrize("cell,expected", [("", (None, None)), ("  ", (None, None)), ("12/31/1969", (None, "12/31/1969")),
                                           ("01/01/1970", ("1970-01-01", None)), ("12/20/2026", ("2026-12-20", None)),
                                           ("12/21/2026", (None, "12/21/2026")), ("2026-01-01", (None, "2026-01-01")),
                                           ("02/29/2025", (None, "02/29/2025"))])
def test_dates_against_the_files_own_date(cell, expected):
    assert M.day_of(cell, M.file_day(UPDATED)) == expected


def test_the_discharge_codes_are_left_out_and_counted(first):
    assert M.FINDINGS is SEV.FINDINGS
    assert "violation-3900000002" not in first["recs"] and "violation-3900000003" not in first["recs"]
    assert all(r.get("kind_code") not in SEV.FINDINGS for r in first["recs"].values())
    assert first["doc"]["notes"]["discharge findings (farm waste records, never records here)"] == 2
    v = first["recs"]["violation-3900000001"]
    assert (v["kind_as_written"], v["comment_as_written"], v["agency"]) == (
        "F001C Failure to maintain records necessary to show proper management of MLPW",
        "Records incomplete at the example yard.", "state")
    assert first["recs"]["violation-3900000004"]["agency_as_written"] == "Other - State"


def test_an_action_linked_to_a_finding_at_its_permit_carries_the_findings_id(first):
    assert first["recs"]["informal-NE0990002-3700000003"]["discharge_finding_ids"] == ["3900000003"]
    assert first["recs"]["formal-KSG990001-3800000001"]["discharge_finding_ids"] == ["3900000002"]
    # the act's record at the other permit, an action linked to a violation that is no finding, and a finding that is
    # at no farm permit carry none
    for rid in ("informal-KSG990001-3700000003", "formal-NE0990002-3800000001", "informal-KSG990001-3700000001",
                "informal-NYG990010-3700000002"):
        assert "discharge_finding_ids" not in first["recs"][rid]
    assert first["doc"]["notes"]["actions linked to a discharge finding"] == 2


def test_only_the_farm_sets_classes_make_records(first):
    numbers = {r["number"] for r in first["recs"].values()}
    # a stormwater permit, the master general permits, an associated permit record and a number the set never decides
    assert not numbers & {"KSR990013", "KSG990000", "IAG990014", "OH0990018", "AK0990099"}
    # a permit under state law and EPA's record of a farm without a permit are read
    assert {"SD0990016", "KS0990017"} <= numbers
    assert first["doc"]["notes"]["farm_permits"] == 15


def test_the_records_state_is_the_facilitys_else_the_permit_numbers_letters(first):
    assert first["recs"]["inspection-MDG990011-3600000011"]["state"] == "DE"      # the facility row says DE
    assert first["recs"]["inspection-SD0990016-3600000012"]["state"] == "SD"      # no facility row: the letters
    assert "inspection-GUG990008-3600000014" not in first["recs"]                 # outside the jurisdictions
    assert first["doc"]["notes"]["records outside the fifty states, the District of Columbia and Puerto Rico"] == 1


def test_rows_of_one_act_that_disagree_are_withheld_by_record_id(first):
    assert "inspection-KSG990001-3600000016" not in first["recs"]
    assert first["doc"]["withheld"] == [ID + "inspection-KSG990001-3600000016"]
    assert first["doc"]["dropped"] == {"acts whose rows disagree, withheld": 1}


def test_every_saved_record_passes_the_record_check(first):
    assert RS.check_records(first["doc"]["records"], M.SOURCE_ID) == first["doc"]["records"]


# ---------------------------------------------------------------- the run: probe, archives, failures

def test_unchanged_archives_read_nothing_more(first, tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    h = host()
    e = run(state, h, at=LATER)
    assert e["last_run"]["outcome"] == "unchanged" and e["failure"] is None
    assert [u for u, _r in h.calls] == [M.ZIP_URL, M.CASE_URL] and e["last_run"]["requests"] == 2
    assert saved(state)["read_at"] == AT


def test_a_changed_case_archive_alone_reads_the_case_members_and_joins_them_anew(tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    text = (FX / M.CASE_MEMBER).read_text().replace('"Closed","08/01/2025","EPA"', '"Closed Superseded","08/01/2025","EPA"')
    h = host(case=cases({M.CASE_MEMBER: text.encode()}), case_etag='"c-2"')
    e = run(state, h, at=LATER)
    assert e["last_run"]["outcome"] == "accepted" and e["last_run"]["archives_read"] == ["case_downloads.zip"]
    assert {u for u, _r in h.calls[1:]} == {M.CASE_URL}                       # the ICIS archive: its probe only
    got = recs(state)
    assert got["formal-KSG990001-3800000001"]["status_as_written"] == "Closed Superseded"
    assert got["inspection-NE0990002-3600000003"]["outcome_as_written"] == "No Violation"
    assert got["formal-COG990003-3800000002"]["amount_basis"] == "case_conclusions"
    assert got["inspection-KSG990001-3600000001"]["retrieved_at"] == AT     # the act was read then
    assert saved(state)["archives"]["case_downloads.zip"]["etag"] == '"c-2"'
    # the case read's own time is kept apart from the ICIS read's, which the records' retrieved_at keeps
    doc = saved(state)
    assert doc["read_at"] == LATER
    assert doc["archives"]["case_downloads.zip"]["read_at"] == LATER
    assert doc["archives"]["npdes_downloads.zip"]["read_at"] == AT
    assert M.whole_read_at(doc) == AT


def test_the_whole_read_clock_counts_from_the_last_read_of_the_icis_archive(tmp_path):
    # a read of the case archive alone a week after the whole read leaves the clock at the whole read: four weeks after
    # it the next run reads both archives, though the saved read itself is three weeks old
    state = tmp_path / "ops"
    run(state, host())
    run(state, host(case_etag='"c-2"'), at=LATER)
    e = run(state, host(case_etag='"c-2"'), at="2027-01-18T07:41:00Z")       # 27 days after the whole read
    assert e["last_run"]["outcome"] == "unchanged"
    e = run(state, host(case_etag='"c-2"'), at="2027-01-19T07:41:00Z")       # 28 days after it
    assert e["last_run"]["archives_read"] == ["npdes_downloads.zip", "case_downloads.zip"]
    assert saved(state)["archives"]["npdes_downloads.zip"]["read_at"] == "2027-01-19T07:41:00Z"


def test_a_changed_icis_archive_reads_both(tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    h = host(icis_etag='"i-2"')
    e = run(state, h, at=LATER)
    assert e["last_run"]["archives_read"] == ["npdes_downloads.zip", "case_downloads.zip"]
    assert recs(state)["inspection-KSG990001-3600000001"]["retrieved_at"] == LATER


def test_a_failed_read_keeps_the_last_good_read(tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    e = run(state, host(icis_etag='"i-2"', status=503), at=LATER)
    assert e["failure"]["kind"] == "server_error" and e["last_run"]["outcome"] == "failed"
    assert saved(state)["read_at"] == AT and saved(state)["count"] == 29


class RefusedMembers(Host):
    """EPA's host answering the archive's directory, then refusing every member range."""

    def __call__(self, url, headers=None, **kw):
        if self.calls:
            self.status = 403
        return super().__call__(url, headers=headers, **kw)


EPA_CASE_ACTIONS = ["formal-COG990003-3800000002", "formal-COG990003-3800000005", "formal-KSG990001-3800000001",
                    "formal-NE0990002-3800000001", "formal-NYG990010-3800000007"]


@pytest.mark.parametrize("where", ["the directory", "a member range"])
def test_a_refused_case_archive_keeps_the_new_icis_records_without_their_cases_and_fails_only_the_join(tmp_path,
                                                                                                     where):
    state = tmp_path / "ops"
    case = (Host(cases(), etag='"c-1"', modified=CASE_MODIFIED, status=403) if where == "the directory"
            else RefusedMembers(cases(), etag='"c-1"', modified=CASE_MODIFIED))
    e = run(state, Two(Host(npdes(), etag='"i-1"'), case))
    # the ICIS records are saved; the case join is the read's failure, named in the index and the log
    assert e["last_run"]["outcome"] == "accepted" and e["failure"]["kind"] == "refused"
    assert e["failure"]["text"].startswith("the case archive: ") and "kept without their cases" in e["failure"]["text"]
    assert "; failure refused" in B.records_log_line(e)
    doc = saved(state)
    assert doc["count"] == 29 and doc["archives"]["case_downloads.zip"] is None
    assert doc["source_times"] == {"npdes_downloads.zip": UPDATED}
    got = recs(state)
    assert sorted(k for k, r in got.items() if r.get("case_number")) == EPA_CASE_ACTIONS
    assert not any(set(M.CASE_FIELDS) & set(got[k]) for k in EPA_CASE_ACTIONS)
    assert got["formal-KSG990001-3800000001"]["amount_assessed"] == 70000          # the action's own column stays
    assert "amount_assessed" not in got["formal-COG990003-3800000002"]             # the case's sum needs the case
    assert doc["notes"][M.CASES_UNREAD] == 5 and M.CASES_JOINED not in doc["notes"]
    # the next run reads the case archive alone and joins it; the failure goes
    h = host()
    e = run(state, h, at=LATER)
    assert e["failure"] is None and e["last_run"]["archives_read"] == ["case_downloads.zip"]
    got = recs(state)
    assert got["formal-KSG990001-3800000001"]["status_as_written"] == "Closed"
    assert got["formal-COG990003-3800000002"]["amount_basis"] == "case_conclusions"
    assert M.CASES_UNREAD not in saved(state)["notes"] and saved(state)["notes"][M.CASES_JOINED] == 3
    assert saved(state)["archives"]["npdes_downloads.zip"]["read_at"] == AT


def test_a_refused_case_archive_with_the_icis_archive_unchanged_fails_the_read_and_keeps_the_last_good(tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    case = Host(cases(), etag='"c-2"', modified=CASE_MODIFIED, status=403)
    e = run(state, Two(Host(npdes(), etag='"i-1"'), case), at=LATER)
    assert e["last_run"]["outcome"] == "failed" and e["failure"]["kind"] == "refused"
    assert saved(state)["read_at"] == AT and recs(state)["formal-KSG990001-3800000001"]["status_as_written"] == "Closed"


def test_a_member_missing_from_the_directory_fails_before_any_member_range(tmp_path):
    h = host(icis=npdes(drop=(M.LINKS,)))
    e = run(tmp_path / "ops", h)
    assert e["failure"]["kind"] == "columns" and len(h.calls) == 2


def test_a_member_whose_check_sum_differs_fails_the_read(tmp_path):
    data = bytearray(npdes())
    z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    zi = z.getinfo(M.INSPECTIONS)
    at = zi.header_offset + 30 + len(zi.filename) + len(zi.extra) + 5
    data[at] ^= 0xFF
    e = run(tmp_path / "ops", host(icis=bytes(data)))
    assert e["failure"]["kind"] == "malformed"


def test_a_short_read_is_held_and_the_last_good_read_kept(tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    few = "\n".join((FX / M.INSPECTIONS).read_text().splitlines()[:3]) + "\n"
    e = run(state, host(icis=npdes({M.INSPECTIONS: few.encode()}), icis_etag='"i-2"'), at=LATER)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] < 29
    assert saved(state)["read_at"] == AT and (state / f"{M.SOURCE_ID}.held.json").exists()


def test_the_run_limit_starts_no_request_after_it(tmp_path):
    t = iter(range(0, 10_000, 400))
    e = run(tmp_path / "ops", host(), clock=lambda: next(t))
    assert e["failure"]["kind"] == "budget" and e["failure"]["text"] == "the run's time limit is reached"


def test_the_request_budget(tmp_path):
    e = run(tmp_path / "ops", host(), cap=5)
    assert e["failure"]["kind"] == "budget" and e["last_run"]["requests"] == 5


def test_the_records_generation_packs_and_restores_whole_as_its_own_state(first, tmp_path):
    root = tmp_path / "root"
    target = root / "data" / "build" / "operation-records"
    target.mkdir(parents=True)
    for p in first["state"].iterdir():
        (target / p.name).write_bytes(p.read_bytes())
    assert B.pack(tmp_path / "rec.tar.gz", root, records=True) == 0
    with tarfile.open(tmp_path / "rec.tar.gz") as t:
        assert sorted(t.getnames()) == ["data/build/operation-records/index.json",
                                        f"data/build/operation-records/{M.SOURCE_ID}.json"]
    back = tmp_path / "back"
    assert B.restore(tmp_path / "rec.tar.gz", back, records=True) == 0
    assert json.loads((back / "data/build/operation-records" / f"{M.SOURCE_ID}.json").read_text()) == first["doc"]
    assert not (back / "data/build/operations").exists()
    # never the lists' state: the lists' archive keeps the form the earlier code reads
    assert B.restore(tmp_path / "rec.tar.gz", tmp_path / "lists") == 1 and not (tmp_path / "lists").exists()


@pytest.mark.parametrize("change", ["no records", "a record of another kind", "a key too many", "count"])
def test_a_records_file_out_of_its_shape_is_state_that_cannot_be_read(first, change):
    doc = json.loads(json.dumps(first["doc"]))
    if change == "no records":
        doc["records"], doc["count"] = [], 0
    elif change == "a record of another kind":
        doc["records"][0]["kind"] = "release"
    elif change == "a key too many":
        doc["extra"] = 1
    else:
        doc["count"] += 1
    with pytest.raises(B.StateError):
        B._check_records_doc(doc, M.SOURCE_ID)


def test_the_weekly_run_reads_the_record_readers_before_the_lists():
    assert B.RECORD_READERS[0] == "us_epa_icis_farm_history"
    assert B.RECORD_SOURCES == {B.load(n).SOURCE_ID for n in B.RECORD_READERS} and M.SOURCE_ID in B.RECORD_SOURCES
    assert M.SOURCE_ID not in {B.load(n).SOURCE_ID for n in B.READERS}
    text = (ROOT / "pipeline" / "operations" / "base.py").read_text()
    assert "(*RECORD_READERS, *READERS)" in text      # minutes at most, so the lists' time never keeps them from starting
    wf = (ROOT / ".github" / "workflows" / "operations.yml").read_text()
    assert M.SOURCE_ID in wf


def test_the_log_line_holds_counts_ids_and_fixed_words_only(first):
    line = B.records_log_line(first["entry"])
    assert line.startswith(f"{M.SOURCE_ID}: accepted; archives read npdes_downloads.zip, case_downloads.zip; ")
    assert "records 29 (inspection 10, informal_action 4, formal_action 9, violation 2, report_schedule 3, " \
           "order_schedule 1)" in line
    assert "EXAMPLE" not in line and "Example" not in line and "example" not in line
    assert re.search(r"records withheld \(rows disagree\) us-epa-icis-farm-history:inspection-KSG990001-3600000016",
                     line)


# ---------------------------------------------------------------- the record shape and the source file

@pytest.mark.parametrize("change", [
    {"record_id": "us-epa-icis-farm-history:"}, {"source_id": "us-epa-other"}, {"state": "Kansas"},
    {"kind": "release"}, {"date": "2026-02-30"}, {"date_kind": "reported"}, {"agency": "county"},
    {"amount_assessed": -1}, {"amount_assessed": 5}, {"other_numbers": []}, {"record_url": "echo.epa.gov/x"},
    {"date_as_written": "03/16/0187"}, {"note": "x"}, {"kind_as_written": "Evaluation "}])
def test_the_record_check_refuses_a_record_out_of_its_shape(first, change):
    rec = {**first["recs"]["inspection-KSG990001-3600000001"], **change}
    with pytest.raises(RS.RecordError):
        RS.check_record(rec)


def test_the_source_file_names_the_two_archives_and_the_records_role():
    reg = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text())
    assert reg["id"] == M.SOURCE_ID and reg["role"] == "operation_records" and reg["event_types"] == []
    # the name prints in every EPA block's source line: a listing is a feeding operation
    assert reg["name"] == "EPA ICIS-NPDES inspection and enforcement records at animal feeding operation permits"
    assert "farm" not in reg["name"].lower() and "missed" not in reg["description"]
    assert reg["url"] == M.ZIP_URL == "https://echo.epa.gov/files/echodownloads/npdes_downloads.zip"
    assert M.CASE_URL == "https://echo.epa.gov/files/echodownloads/case_downloads.zip"
    assert M.CASE_URL in json.dumps(reg) or "case_downloads.zip" in (ROOT / "data" / "sources" /
                                                                    f"{M.SOURCE_ID}.yaml").read_text()


def test_the_penalty_columns_carry_epas_words_assessed_or_agreed_to():
    assert '"assessed or agreed to"' in " ".join(RS.__doc__.split())
    text = " ".join(line.lstrip("# ") for line in (ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
                    .splitlines())
    assert 'civil penalties "assessed or agreed to" at a formal enforcement action' in text


def test_an_act_whose_id_is_outside_its_form_is_left_out_and_counted(tmp_path):
    rows = (FX / M.INSPECTIONS).read_text() + \
        '"110099999001","KSG990001","36 000/01","INS","CEI","Evaluation","S","","08/01/2024","",""\n'
    state = tmp_path / "ops"
    e = run(state, host(icis=npdes({M.INSPECTIONS: rows.encode()})))
    assert e["failure"] is None and saved(state)["count"] == 29
    assert saved(state)["notes"][M.ID_OUTSIDE] == 1


def test_a_saved_read_out_of_its_shape_is_set_aside_and_read_whole_again_the_lists_untouched(tmp_path):
    state = tmp_path / "ops"
    run(state, host())
    doc = saved(state)
    doc["records"][0]["kind"] = "release"
    (state / f"{M.SOURCE_ID}.json").write_text(json.dumps(doc))
    index, docs = B.load_generation(state, aside := {})
    assert aside == {M.SOURCE_ID: 29} and index[M.SOURCE_ID]["set_aside"] == {"count": 29}
    with pytest.raises(B.StateError):
        B.load_generation(state)                      # never packed so
    e = run(state, host(), at=LATER)
    assert e["last_run"]["outcome"] == "accepted" and e["set_aside_now"] == {M.SOURCE_ID: 29}
    assert "saved read set aside (record check): us-epa-icis-farm-history 29 records" in B.records_log_line(e)
    assert saved(state)["read_at"] == LATER and "set_aside" not in json.loads((state / "index.json").read_text())[
        M.SOURCE_ID]
