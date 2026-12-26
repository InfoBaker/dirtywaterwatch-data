"""The inspection and enforcement records of listed feeding operations (export/operation_records.py): the declaration,
the form check, the tie (only a number both records carry, within the record's own state, exactly one listing, on the
lists as read), the counts on the listings, detail_version, the state files, the removal requests' cut and the log.
Every name, place, number and request here is invented; the requests are synthetic.
Run from pipeline/: python -m pytest tests/test_operation_records.py -q
"""
from __future__ import annotations

import copy
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from build.removal_inputs import ACTIVE
from export import operation_links as LINKS
from export import operation_records as R
from export import operations as OPS
from export.operation_counts import CONTRACT_FAILURE, check_operations_shape
from export.removals import RemovalList
from operations import base
from operations import farm_permits as FP
from operations import us_epa_icis_farm_history as M
from operations.schema import operation

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data" / "sources"
AT = "2026-12-22T07:41:00Z"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
SID = M.SOURCE_ID
EPA = "us-epa-icis-cafo"
LIVE = {"operations": {"live_states": ["KS", "ND", "SC", "MT", "TX", "NY", "WA"]}}
ROWS = {"KS": {"sources": [EPA]}, "ND": {"sources": [EPA]}, "SC": {"sources": ["sc-des-livestock"]},
        "MT": {"sources": ["mt-deq-cafo"]}, "TX": {"sources": ["tx-tceq-cafo"]}, "NY": {"sources": ["ny-dec-cafo"]},
        "WA": {"sources": ["wa-wsda-dairies"]}}
REGISTRY = {s: {"attribution": f"Example agency {i}", "name": f"Example list {i}"}
            for i, s in enumerate([EPA, "sc-des-livestock", "mt-deq-cafo", "tx-tceq-cafo", "ny-dec-cafo",
                                   "wa-wsda-dairies"])}
REGISTRY[SID] = {"attribution": "U.S. Environmental Protection Agency", "name": "Example records title",
                 "role": "operation_records"}


@pytest.fixture(autouse=True)
def no_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    token = ACTIVE.set(None)
    yield
    ACTIVE.reset(token)


# ------------------------------------------------------------------ invented listings and records

def listing(sid, key, st, name=None, status="in_force", **links):
    return operation(sid, key, st, name_as_written=name or f"Example Farm {key}", address_as_written=f"{key[-3:]} Example Road",
                     address_basis="location", town_as_written="Exampleton", lat=None, lon=None, point_basis="none",
                     status_as_written="Active" if status == "in_force" else "Expired", read_at=AT,
                     link_ids=links, norm={"family": "cattle", "status": status, "class_as_listed": None})


def record(key, number, st, kind="inspection", date="2025-04-02", **kw):
    rec = {"record_id": f"{SID}:{key}", "source_id": SID, "state": st, "number": number, "kind": kind,
           "kind_as_written": "Evaluation", "agency": "state", "date": date, "date_kind": "inspection_end",
           "record_url": f"https://echo.epa.gov/detailed-facility-report?fid={number}",
           "source_updated_at": "2026-12-20T20:34:43Z", "retrieved_at": AT}
    rec.update(kw)
    return {k: v for k, v in rec.items() if v is not None}


LISTINGS = {
    EPA: [listing(EPA, "KSG990001", "KS", npdes_permit="KSG990001"),
          listing(EPA, "KSG990002", "KS", status="not_in_force", npdes_permit="KSG990002"),
          listing(EPA, "ND0000183", "ND", npdes_permit="ND0000183"),
          listing(EPA, "KSG990003", "KS", npdes_permit="KSG990003", master_general_permit="KSG990000")],
    "sc-des-livestock": [listing("sc-des-livestock", "-1001", "SC", npdes_permit=["ND0000183", "ND0000370"])],
    "mt-deq-cafo": [listing("mt-deq-cafo", "MTG010198", "MT")],
    "tx-tceq-cafo": [listing("tx-tceq-cafo", "RN100000001", "TX", tceq_rn="RN100000001",
                             tceq_permit=["TXG920001", "WQ0001234000", "TX0130001"]),
                     listing("tx-tceq-cafo", "RN100000002", "TX", tceq_rn="RN100000002", tceq_permit="TXG920002"),
                     listing("tx-tceq-cafo", "RN100000003", "TX", tceq_rn="RN100000003", tceq_permit="TXG920002")],
    "ny-dec-cafo": [listing("ny-dec-cafo", "NYA00E001", "NY", spdes_permit="NYA00E001")],
    "wa-wsda-dairies": [listing("wa-wsda-dairies", "5981", "WA", wsda_ag_id="5981", cafo_permit="WAG994001")],
}
RECORDS = [
    record("inspection-KSG990001-1", "KSG990001", "KS", date="2026-05-06",
           comment_as_written=None),
    record("informal-KSG990001-2", "KSG990001", "KS", kind="informal_action", kind_as_written="Notice of Violation",
           date="2026-04-03", date_kind="achieved"),
    record("violation-3", "KSG990001", "KS", kind="violation", kind_as_written="F001C Example code text",
           date="2026-03-10", date_kind="violation", comment_as_written="Records incomplete near Example Ditch 7."),
    record("inspection-KSG990002-4", "KSG990002", "KS"),                       # an undrawn listing
    record("formal-KSG990001-5", "KSG990001", "KS", kind="formal_action", kind_as_written="Example order",
           date=None, date_kind=None, other_numbers=["NE0990002"], amount_assessed=70000, amount_basis="action",
           discharge_finding_ids=["3900000002"]),
    record("formal-NE0990002-5", "NE0990002", "NE", kind="formal_action", kind_as_written="Example order",
           date=None, date_kind=None, other_numbers=["KSG990001"], amount_assessed=70000, amount_basis="action"),
    record("inspection-ND0000183-6", "ND0000183", "ND"),
    record("inspection-ND0000370-7", "ND0000370", "ND"),
    record("inspection-MTG010198-8", "MTG010198", "MT"),
    record("inspection-TXG920001-9", "TXG920001", "TX"),
    record("inspection-TX0130001-10", "TX0130001", "TX"),
    record("inspection-TXG920002-11", "TXG920002", "TX"),
    record("inspection-NYA00E001-12", "NYA00E001", "NY"),
    record("inspection-WAG994001-13", "WAG994001", "WA"),
    record("inspection-KSG990009-14", "KSG990009", "KS"),                      # no listing carries it
    record("inspection-KSG990003-15", "KSG990003", "KS"),
]


def write_state(state_dir: Path, sources: dict, records: list | None, records_dir: Path | None = None) -> Path:
    """The lists' generation in state_dir and the record reader's in its own folder beside it (records_dir, by default
    base.records_dir_beside(state_dir)), as the weekly run writes them; returns the records' folder."""
    import importlib
    state_dir.mkdir(parents=True, exist_ok=True)
    records_dir = records_dir or base.records_dir_beside(state_dir)
    versions = {importlib.import_module(f"operations.{n}").SOURCE_ID: importlib.import_module(f"operations.{n}").VERSION
                for n in base.READERS}
    index = {}
    for sid, recs in sources.items():
        recs = sorted(recs, key=lambda r: r["operation_id"])
        st = "US" if sid == EPA else recs[0]["state"]
        doc = {"source_id": sid, "read_at": AT, "count": len(recs), "stated_count": len(recs), "rows_read": len(recs),
               "source_updated": None, "version": versions[sid], "dropped": {}, "notes": {}, "operations": recs}
        (state_dir / f"{sid}.json").write_text(json.dumps(doc))
        index[sid] = {"source_id": sid, "state": st, "last_good": {k: doc[k] for k in base.SUMMARY_KEYS},
                      "held": None, "failure": None, "last_run": {"at": AT, "outcome": "accepted"}, "read_at": AT,
                      "probed_at": None}
    (state_dir / "index.json").write_text(json.dumps(index))
    if records is not None:
        records_dir.mkdir(parents=True, exist_ok=True)
        recs = sorted(records, key=lambda r: r["record_id"])
        doc = {"source_id": SID, "read_at": AT, "count": len(recs), "stated_count": None, "rows_read": 99,
               "source_updated": "2026-12-20T20:34:43Z", "version": M.VERSION, "dropped": {}, "notes": {},
               "withheld": [], "source_times": {"npdes_downloads.zip": "2026-12-20T20:34:43Z",
                                                "case_downloads.zip": "2026-12-19T23:06:45Z"},
               "archives": {"npdes_downloads.zip": {"size": 99, "etag": '"i-1"', "last_modified": "x",
                                                    "read_at": "2026-12-15T07:41:00Z"},
                            "case_downloads.zip": {"size": 98, "etag": '"c-1"', "last_modified": "y",
                                                   "read_at": AT}},
               "records": recs}
        (records_dir / f"{SID}.json").write_text(json.dumps(doc))
        rindex = {SID: {"source_id": SID, "state": "US", "last_good": {k: doc[k] for k in base.SUMMARY_KEYS},
                        "held": None, "failure": None, "last_run": {"at": AT, "outcome": "accepted"}, "read_at": AT,
                        "probed_at": None}}
        (records_dir / "index.json").write_text(json.dumps(rindex))
    return records_dir


def req(i, **kw):
    return {"id": f"req-{i}", "added": "2026-12-25", **kw}


def export_path(tmp_path, requests=(), listings=None, records=None, written=None):
    """The export's own order: every input registered, the operations prepared with the requests, the records tied
    and counted (export/operation_records.py) and written, the operations files written, then the removal code's own
    last pass over what was written. Returns ({ST: state file}, {operation_id: listing as written}, linker, lines,
    warnings, the operations index)."""
    state, out = tmp_path / "state", tmp_path / "out"
    rdir = write_state(state, copy.deepcopy(listings if listings is not None else LISTINGS),
                       copy.deepcopy(records if records is not None else RECORDS))
    policy = RemovalList(list(requests))
    for p in sorted([*state.iterdir(), *rdir.iterdir()]):
        policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        prep = OPS.prepare(state_dir=state, rules=LIVE, registry=REGISTRY, now=NOW, operation_rows=ROWS)
        linker, lines, warnings = R.export(prep, out, policy, written or [], {}, state_dir=rdir, sources_dir=SOURCES,
                                           registry=REGISTRY, now=NOW)
        OPS.finish(prep, out, farm_ids=set())
        policy.publish(out)
        policy.enforce(out)
    finally:
        ACTIVE.reset(token)
    files = {p.stem.upper(): json.loads(p.read_text()) for p in (out / "operation-records").iterdir()}
    ops = {o["operation_id"]: o for p in (out / "operations").glob("??.json")
           for o in json.loads(p.read_text())["operations"]}
    index = json.loads((out / "operations" / "index.json").read_text())
    return files, ops, linker, lines, warnings, index


def ids(files, st):
    return [r["record_id"][len(SID) + 1:] for r in files[st]["records"]]


@pytest.fixture
def plain(tmp_path):
    return export_path(tmp_path)


# ------------------------------------------------------------------ the rule

def test_a_record_ties_to_the_one_listing_that_carries_its_number(plain):
    files, ops, linker, *_ = plain
    assert ids(files, "KS") == ["inspection-KSG990001-1", "informal-KSG990001-2", "violation-3", "formal-KSG990001-5",
                                "inspection-KSG990002-4", "inspection-KSG990003-15"]
    first = files["KS"]["records"][0]
    assert first == {"record_id": f"{SID}:inspection-KSG990001-1", "operation_id": f"{EPA}:KSG990001",
                     "number_name": "permit number", "number": "KSG990001", "kind": "inspection",
                     "kind_as_written": "Evaluation", "agency": "state", "date": "2026-05-06",
                     "date_kind": "inspection_end",
                     "record_url": "https://echo.epa.gov/detailed-facility-report?fid=KSG990001",
                     "source_updated_at": "2026-12-20T20:34:43Z", "retrieved_at": AT}
    assert files["KS"]["count"] == 6 and files["KS"]["state"] == "KS"
    assert ops[f"{EPA}:KSG990001"]["records_count"] == 4
    assert ops[f"{EPA}:KSG990001"]["records_by_kind"] == {"inspection": 1, "informal_action": 1, "formal_action": 1,
                                                          "violation": 1}
    c = linker.counts()[SID]
    assert (c["tied"], c["listings gaining a record"], c["two or more listings"], c["no listing"], c[R.CUT]) == \
        (11, 8, 1, 3, 0)


def test_records_are_newest_first_on_each_listing_with_an_undated_one_last(plain):
    files = plain[0]
    on = [r["record_id"].rsplit(":", 1)[1] for r in files["KS"]["records"] if r["operation_id"] == f"{EPA}:KSG990001"]
    assert on == ["inspection-KSG990001-1", "informal-KSG990001-2", "violation-3", "formal-KSG990001-5"]


def test_an_undrawn_listing_ties_and_its_records_are_in_the_state_file(plain):
    files, ops = plain[0], plain[1]
    assert ops[f"{EPA}:KSG990002"]["drawn"] is False and ops[f"{EPA}:KSG990002"]["records_count"] == 1
    assert "inspection-KSG990002-4" in ids(files, "KS")


def test_an_act_under_two_permits_ties_to_each_listing_with_the_other_number(plain):
    files = plain[0]
    r = next(r for r in files["KS"]["records"] if r["record_id"].endswith("formal-KSG990001-5"))
    assert r["other_numbers"] == ["NE0990002"] and r["amount_assessed"] == 70000
    # Nebraska is not live here: its record of the act ties nowhere, and the act's amount counts once in a total
    assert "NE" not in files
    assert R.amount_total(RECORDS) == 70000


def test_the_own_state_guard_a_number_ties_only_within_the_records_state(plain):
    files, ops = plain[0], plain[1]
    # two South Carolina state permit numbers equal North Dakota NPDES ids (ND0000183, ND0000370): North Dakota's
    # records tie to North Dakota's listing only, never to South Carolina's, and ND0000370 names no North Dakota
    # listing at all
    assert ids(files, "ND") == ["inspection-ND0000183-6"]
    assert files["ND"]["records"][0]["operation_id"] == f"{EPA}:ND0000183"
    assert files["SC"]["records"] == [] and ops["sc-des-livestock:-1001"]["records_count"] == 0


def test_the_declared_keys_of_the_named_lists(plain):
    files = plain[0]
    assert ids(files, "MT") == ["inspection-MTG010198-8"]                      # Montana's list key
    assert ids(files, "NY") == ["inspection-NYA00E001-12"]                     # New York's SPDES number
    assert ids(files, "WA") == ["inspection-WAG994001-13"]                     # Washington's WAG number
    # Texas: a TXG9 coverage ties; another number on the list (an individual permit, a WQ state permit) never does,
    # and a coverage two listings carry ties none
    assert ids(files, "TX") == ["inspection-TXG920001-9"]


def test_a_number_on_two_listings_or_on_none_ties_nothing_and_is_counted(plain):
    linker = plain[2]
    assert linker.counts()[SID]["two or more listings"] == 1 and linker.counts()[SID]["no listing"] == 3


def test_a_listings_own_key_and_a_master_general_permit_never_tie_where_not_declared(tmp_path):
    listings = copy.deepcopy(LISTINGS)
    listings["sc-des-livestock"] = [listing("sc-des-livestock", "-1001", "SC")]
    listings[EPA].append(listing(EPA, "KSG990004", "KS", npdes_permit=["KSG990004", "MIG010000"]))
    recs = [record("inspection-KSG990000-1", "KSG990000", "KS"), record("inspection-MIG010000-2", "MIG010000", "KS"),
            record("inspection-KSG990004-3", "KSG990004", "KS")]
    files = export_path(tmp_path, listings=listings, records=recs)[0]
    assert ids(files, "KS") == ["inspection-KSG990004-3"]


def test_values_are_compared_after_trimming_only():
    prep = {"states": ["KS"], "as_read": {"KS": [(f"{EPA}:KSG990001", "KSG990001", {"npdes_permit": " KSG990001 "})]},
            "payloads": {"KS": {"operations": [{"operation_id": f"{EPA}:KSG990001", "state": "KS"}]}}}
    ties = R.load_declarations(SOURCES)
    linker = R.RecordLinker(prep, ties)
    assert linker.link(SID, ties[SID], record("a-1", "KSG990001", "KS")) is not None
    assert linker.link(SID, ties[SID], record("a-2", "ksg990001", "KS")) is None
    assert linker.link(SID, ties[SID], record("a-3", "KSG990001 ", "KS")) is not None


def test_a_record_of_a_state_not_live_ties_nowhere_and_is_counted_nowhere(plain):
    linker = plain[2]
    c = linker.counts()[SID]
    # 16 records: 11 tied, 1 on two listings, 3 on none; the Nebraska record of the act is in no live state
    assert c["tied"] + c["two or more listings"] + c["no listing"] + c[R.CUT] == len(RECORDS) - 1


# ------------------------------------------------------------------ the farm waste link, detail_version, the files

def test_an_action_linked_to_a_written_farm_waste_record_names_it(tmp_path):
    written = [{"event_id": "us-epa-icis-farm-sev:3900000002", "source_id": "us-epa-icis-farm-sev",
                "category": "farm", "raw": {"violation_ids": ["3900000002", "3900000008"]}},
               {"event_id": "us-epa-icis-farm-sev:3900000009", "source_id": "us-epa-icis-farm-sev",
                "category": "farm", "raw": {"violation_ids": ["3900000009"]}}]
    files = export_path(tmp_path / "a", written=written)[0]
    r = next(r for r in files["KS"]["records"] if r["record_id"].endswith("formal-KSG990001-5"))
    assert r["release_event_id"] == "us-epa-icis-farm-sev:3900000002" and "discharge_finding_ids" not in r
    recs = copy.deepcopy(RECORDS)
    recs[4]["discharge_finding_ids"] = ["3900000008", "3900000009"]
    files = export_path(tmp_path / "b", records=recs, written=written)[0]
    r = next(r for r in files["KS"]["records"] if r["record_id"].endswith("formal-KSG990001-5"))
    assert r["release_event_ids"] == ["us-epa-icis-farm-sev:3900000002", "us-epa-icis-farm-sev:3900000009"]
    # a finding the export did not write gives no link
    files = export_path(tmp_path / "c")[0]
    assert not any("release_event_id" in r or "release_event_ids" in r for r in files["KS"]["records"])


def test_the_detail_version_moves_when_a_tied_record_changes(tmp_path):
    a = export_path(tmp_path / "a")[5]
    recs = copy.deepcopy(RECORDS)
    recs[0]["date"] = "2026-05-07"
    b = export_path(tmp_path / "b", records=recs)[5]
    assert a["KS"]["detail_version"] != b["KS"]["detail_version"]
    assert a["MT"]["detail_version"] == b["MT"]["detail_version"]
    c = export_path(tmp_path / "c", records=RECORDS[:-1])[5]          # one record fewer on a KS listing
    assert c["KS"]["detail_version"] != a["KS"]["detail_version"]


# ------------------------------------------------------------------ schedule events

def schedule(vid, event, code, kind="report_schedule", **kw):
    """A schedule violation record of New York's listing NYA00E001 (EPA's file: one per status code of an event)."""
    kw = {"date": "2022-03-31", **kw}
    rec = record(f"violation-{vid}", "NYA00E001", "NY", kind=kind, kind_as_written=f"{code} Example schedule text",
                 kind_code=code, agency=None, date_kind="due", schedule_item_code="PR003",
                 schedule_item_as_written="CAFO Annual Report", received_date="2022-05-09", **kw)
    if event:
        rec["schedule_event_id"] = event
    return rec


SCHEDULES = [schedule(999, "7000001", "C40"), schedule(1000, "7000001", "C10"), schedule(1001, "7000001", "C30"),
             schedule(1002, "7000002", "C40", date="2021-03-31"),
             schedule(5, "7000001", "C10", kind="order_schedule"),             # the same id on an order's schedule
             schedule(6, None, "C40", date="2020-03-31")]                       # no event id: a record of its own


def test_a_schedule_event_is_counted_once_and_its_last_entered_record_is_marked(tmp_path):
    files, ops, *_ = export_path(tmp_path, records=RECORDS + SCHEDULES)
    ny = {r["record_id"].rsplit(":", 1)[1]: r for r in files["NY"]["records"]}
    # the file keeps every record
    assert sorted(ny) == ["inspection-NYA00E001-12", "violation-1000", "violation-1001", "violation-1002",
                          "violation-5", "violation-6", "violation-999"]
    assert files["NY"]["count"] == 7
    # of each event, the record with the highest violation id, compared as a number (1001 above 999)
    marked = sorted(k for k, r in ny.items() if r.get(R.LAST) is True)
    assert marked == ["violation-1001", "violation-1002", "violation-5"]
    assert not any(R.LAST in r for k, r in ny.items() if k not in marked)
    assert ny["violation-1001"]["schedule_event_id"] == "7000001"
    assert list(ny["violation-1001"]).index("schedule_event_id") + 1 == list(ny["violation-1001"]).index(R.LAST)
    # the listing counts acts: the inspection, three events (a report event of two ids, an order's event of the same
    # id) and the schedule record that names no event
    o = ops["ny-dec-cafo:NYA00E001"]
    assert o["records_count"] == 5
    assert o["records_by_kind"] == {"inspection": 1, "report_schedule": 3, "order_schedule": 1}
    # with no event ids every record is an act, as before
    plain = [{k: v for k, v in r.items() if k != "schedule_event_id"} for r in SCHEDULES]
    files, ops, *_ = export_path(tmp_path / "none", records=RECORDS + plain)
    assert ops["ny-dec-cafo:NYA00E001"]["records_count"] == 7
    assert not any(R.LAST in r for r in files["NY"]["records"])


def test_a_removed_last_record_hands_the_mark_to_the_events_next_record(tmp_path):
    gone = [req(0, kind="record", match=f"{SID}:violation-1001")]
    files, ops, *_ = export_path(tmp_path, gone, records=RECORDS + SCHEDULES)
    ny = {r["record_id"].rsplit(":", 1)[1]: r for r in files["NY"]["records"]}
    assert "violation-1001" not in ny and files["NY"]["count"] == 6
    assert sorted(k for k, r in ny.items() if r.get(R.LAST) is True) == ["violation-1000", "violation-1002",
                                                                        "violation-5"]
    assert ops["ny-dec-cafo:NYA00E001"]["records_count"] == 5
    # a field request on the event id leaves each of its records an act of its own
    files, ops, *_ = export_path(tmp_path / "field", [req(1, kind="field", match="schedule_event_id",
                                                          scope={"source_id": SID})], records=RECORDS + SCHEDULES)
    assert ops["ny-dec-cafo:NYA00E001"]["records_count"] == 7
    assert not any(R.LAST in r or "schedule_event_id" in r for r in files["NY"]["records"])


def test_the_mark_is_the_exports_never_a_readers():
    from operations.record_schema import RecordError, check_record
    check_record(schedule(1, "7000001", "C10"))
    with pytest.raises(RecordError):
        check_record({**schedule(1, "7000001", "C10"), R.LAST: True})
    with pytest.raises(RecordError):
        check_record({**schedule(1, "7000001", "C10"), "schedule_event_id": ""})
    assert R.last_entered([schedule(9, "1", "C10"), schedule(10, "1", "C40"), schedule(8, None, "C20")]) == \
        {f"{SID}:violation-10"}


def test_every_live_state_has_its_file_with_the_source_line(plain):
    files = plain[0]
    assert sorted(files) == ["KS", "MT", "ND", "NY", "SC", "TX", "WA"]
    line = files["SC"]["sources"][0]
    assert line == {"source_id": SID, "agency": "U.S. Environmental Protection Agency", "title": "Example records title",
                    "source_updated": "2026-12-20T20:34:43Z",
                    "source_times": {"case_downloads.zip": "2026-12-19T23:06:45Z",
                                     "npdes_downloads.zip": "2026-12-20T20:34:43Z"},
                    "read_at": AT,
                    # the case archive read after the ICIS archive: each read's own time, apart
                    "read_times": {"case_downloads.zip": AT, "npdes_downloads.zip": "2026-12-15T07:41:00Z"},
                    "probed_at": None, "held": None, "failure": None}


def test_a_source_with_no_read_is_named_with_its_failure_word_and_ties_nothing(tmp_path):
    state, out = tmp_path / "state", tmp_path / "out"
    rdir = write_state(state, copy.deepcopy(LISTINGS), None)
    assert not rdir.exists()                       # no records state yet: the first run
    prep = OPS.prepare(state_dir=state, rules=LIVE, registry=REGISTRY, now=NOW, operation_rows=ROWS)
    linker, lines, warnings = R.export(prep, out, None, [], {}, state_dir=rdir, sources_dir=SOURCES,
                                       registry=REGISTRY, now=NOW)
    doc = json.loads((out / "operation-records" / "ks.json").read_text())
    assert doc["records"] == [] and doc["sources"][0]["failure"]["kind"] == "state_missing"
    assert all(o["records_count"] == 0 and o["records_by_kind"] == {} for o in prep["payloads"]["KS"]["operations"])


def test_no_live_state_removes_the_folder(tmp_path):
    (tmp_path / "out" / "operation-records").mkdir(parents=True)
    (tmp_path / "out" / "operation-records" / "ks.json").write_text("{}")
    R.export({"states": []}, tmp_path / "out", sources_dir=SOURCES)
    assert not (tmp_path / "out" / "operation-records").exists()


@pytest.mark.parametrize("change", ["count", "state", "a record without operation_id", "a nested listing",
                                    "a key too many", "a record twice"])
def test_the_shape_check_refuses_a_file_out_of_its_shape(plain, change):
    doc = copy.deepcopy(plain[0]["KS"])
    if change == "count":
        doc["count"] += 1
    elif change == "state":
        doc["state"] = "MT"
    elif change == "a record without operation_id":
        doc["records"][0].pop("operation_id")
    elif change == "a nested listing":
        doc["records"][0]["kind_code"] = {"operation_id": f"{EPA}:KSG990001"}
    elif change == "a key too many":
        doc["extra"] = []
    else:
        doc["records"].append(doc["records"][0])
        doc["count"] += 1
    with pytest.raises(ValueError) as err:
        R.check_records_shape("operation-records/ks.json", doc)
    assert str(err.value) == CONTRACT_FAILURE


def test_the_shape_check_takes_a_listing_key_with_blanks_as_the_operations_files_do(plain):
    doc = copy.deepcopy(plain[0]["WA"])
    doc["records"][0]["operation_id"] = "wa-wsda-dairies:21661 - 31041"
    R.check_records_shape("operation-records/wa.json", doc)


def test_the_listings_with_their_counts_keep_the_operations_shape(plain):
    ops = plain[1]
    for o in ops.values():
        assert isinstance(o["records_count"], int) and isinstance(o["records_by_kind"], dict)
    check_operations_shape("operations/ks.json", {"state": "KS", "sources": [], "count": 1,
                                                  "operations": [ops[f"{EPA}:KSG990001"]]})


# ------------------------------------------------------------------ removal requests

REQUESTS = {
    "a record request on the operation": [{"kind": "record", "match": f"{EPA}:KSG990001"}],
    "a record request on an operation record": [{"kind": "record", "match": f"{SID}:violation-3"}],
    "a field request on the records' source": [{"kind": "field", "match": "comment_as_written",
                                               "scope": {"source_id": SID}}],
    "a field request on the listing": [{"kind": "field", "match": "address_as_written",
                                        "scope": {"operation_id": f"{EPA}:KSG990001"}}],
    "a text request in a record": [{"kind": "text", "match": "Example Ditch 7"}],
    "a text request in the listing": [{"kind": "text", "match": "Example Farm KSG990001"}],
    "a field request naming the tie on the records": [{"kind": "field", "match": "operation_id",
                                                       "scope": {"source_id": SID}}],
}
ALL_FOUR = ["inspection-KSG990001-1", "informal-KSG990001-2", "violation-3", "formal-KSG990001-5"]
LEFT = {  # what each request leaves of the KSG990001 listing's four records
    "a record request on the operation": None,
    "a record request on an operation record": ["inspection-KSG990001-1", "informal-KSG990001-2", "formal-KSG990001-5"],
    "a field request on the records' source": ALL_FOUR,
    "a field request on the listing": ALL_FOUR,
    "a text request in a record": ALL_FOUR,
    "a text request in the listing": ALL_FOUR,
    "a field request naming the tie on the records": [],
}


@pytest.mark.parametrize("case", sorted(REQUESTS))
def test_each_removal_request_removes_what_it_names_and_the_counts_follow(tmp_path, case):
    requests = [req(i, **r) for i, r in enumerate(REQUESTS[case])]
    files, ops, linker, *_ = export_path(tmp_path, requests)
    on = [r["record_id"].rsplit(":", 1)[1] for r in files["KS"]["records"] if r["operation_id"] == f"{EPA}:KSG990001"]
    if LEFT[case] is None:
        assert f"{EPA}:KSG990001" not in ops and on == []
    else:
        assert on == LEFT[case]
        assert ops[f"{EPA}:KSG990001"]["records_count"] == len(on)
        assert sum(ops[f"{EPA}:KSG990001"]["records_by_kind"].values()) == len(on)
    assert files["KS"]["count"] == len(files["KS"]["records"])
    by = {r["record_id"].rsplit(":", 1)[1]: r for r in files["KS"]["records"]}
    if case == "a field request on the records' source":
        # the field goes from the record, which stays tied
        assert "comment_as_written" not in by["violation-3"]
        assert by["violation-3"]["kind_as_written"] == "F001C Example code text"
    if case == "a text request in a record":
        assert "Example Ditch 7" not in json.dumps(files) and by["violation-3"]["comment_as_written"] == \
            "Records incomplete near [removed on request]."
    if case in ("a field request on the listing", "a text request in the listing"):
        # the listing loses what the request names; its number, and so its records, stay as they are
        listing = ops[f"{EPA}:KSG990001"]
        if case == "a field request on the listing":
            assert listing.get("address_as_written") is None
        else:
            assert "Example Farm KSG990001" not in json.dumps(listing)
        unchanged = {r["record_id"].rsplit(":", 1)[1]: r for r in plain_records(tmp_path / "plain")}
        assert [by[k] for k in ALL_FOUR] == [unchanged[k] for k in ALL_FOUR]
    if case == "a field request on the records' source":
        c = linker.counts()[SID]
        assert c[R.CUT] == 0 and c["tied"] == 11
    if case == "a field request naming the tie on the records":
        # it reaches every record of the source: none is left in any state
        assert all(f["records"] == [] for f in files.values())
    else:
        # the other listings' records are untouched
        assert ids(files, "MT") == ["inspection-MTG010198-8"] and ids(files, "ND") == ["inspection-ND0000183-6"]
        assert "inspection-KSG990002-4" in ids(files, "KS")
    # a cut is counted under no printed word
    assert all("cut" not in line and "request" not in line for line in linker.summary())


def plain_records(tmp_path) -> list:
    """The KS records written with no request, in the file's order."""
    return export_path(tmp_path)[0]["KS"]["records"]


def test_a_removed_farm_waste_record_takes_the_release_link_and_leaves_the_record(tmp_path):
    written = [{"event_id": "us-epa-icis-farm-sev:3900000002", "source_id": "us-epa-icis-farm-sev",
                "category": "farm", "raw": {"violation_ids": ["3900000002"]}},
               {"event_id": "us-epa-icis-farm-sev:3900000009", "source_id": "us-epa-icis-farm-sev",
                "category": "farm", "raw": {"violation_ids": ["3900000009"]}}]
    gone = [req(0, kind="record", match="us-epa-icis-farm-sev:3900000002")]
    files, ops, linker, *_ = export_path(tmp_path / "a", gone, written=written)
    r = next(r for r in files["KS"]["records"] if r["record_id"].endswith("formal-KSG990001-5"))
    assert "release_event_id" not in r and "release_event_ids" not in r
    assert (r["amount_assessed"], r["operation_id"]) == (70000, f"{EPA}:KSG990001")
    assert ops[f"{EPA}:KSG990001"]["records_count"] == 4 and linker.counts()[SID][R.CUT] == 0
    # an act in two farm waste records keeps the one no request removed
    recs = copy.deepcopy(RECORDS)
    recs[4]["discharge_finding_ids"] = ["3900000002", "3900000009"]
    files = export_path(tmp_path / "b", gone, records=recs, written=written)[0]
    r = next(r for r in files["KS"]["records"] if r["record_id"].endswith("formal-KSG990001-5"))
    assert r["release_event_id"] == "us-epa-icis-farm-sev:3900000009" and "release_event_ids" not in r


def test_a_number_a_field_request_removes_goes_from_its_own_record_only(tmp_path):
    # the listing has four records; an amount of 4 removed from one record leaves the listing's records_count of 4 and
    # the other records' numbers as they are
    recs = copy.deepcopy(RECORDS)
    recs[4]["amount_assessed"] = 4
    recs[4]["comment_as_written"] = "Example penalty of 4 agreed."
    recs[2]["comment_as_written"] = "Example note 4 of 9."
    files, ops, linker, *_ = export_path(tmp_path, [req(0, kind="field", match="amount_assessed",
                                                         scope={"source_id": SID})], records=recs)
    by = {r["record_id"].rsplit(":", 1)[1]: r for r in files["KS"]["records"]}
    assert "amount_assessed" not in by["formal-KSG990001-5"] and by["formal-KSG990001-5"]["amount_basis"] == "action"
    # the record's own copy of the number goes; another record's equal number stays
    assert by["formal-KSG990001-5"]["comment_as_written"] == "Example penalty of [removed on request] agreed."
    assert by["violation-3"]["comment_as_written"] == "Example note 4 of 9."
    assert ops[f"{EPA}:KSG990001"]["records_count"] == 4
    assert ops[f"{EPA}:KSG990001"]["records_by_kind"] == {"inspection": 1, "informal_action": 1, "formal_action": 1,
                                                          "violation": 1}


def test_a_request_that_changes_the_listings_number_cuts_its_ties(tmp_path):
    # a field request on the value that carries the number on the listing (its link_ids key) or a text request naming
    # the number: the listing stays, its record goes
    tx = "tx-tceq-cafo:RN100000001"
    for i, request in enumerate([{"kind": "field", "match": "link_ids.tceq_permit", "scope": {"operation_id": tx}},
                                 {"kind": "text", "match": "TXG920001"}]):
        files, ops, linker, *_ = export_path(tmp_path / str(i), [req(0, **request)])
        assert tx in ops and ops[tx]["records_count"] == 0 and ops[tx]["records_by_kind"] == {}
        assert ids(files, "TX") == [] and linker.counts()[SID][R.CUT] == 1
        assert ids(files, "MT") == ["inspection-MTG010198-8"]


def test_the_listing_side_cut_reads_only_the_value_that_carried_the_number():
    ties = R.load_declarations(SOURCES)
    oid = "tx-tceq-cafo:RN100000001"
    read = {"tceq_rn": "RN100000001", "tceq_permit": ["TXG920001", "WQ0001234000"]}

    def linked(published_links, changed=True):
        prep = {"states": ["TX"], "as_read": {"TX": [(oid, "RN100000001", read)]},
                "changed": {oid} if changed else set(),
                "payloads": {"TX": {"operations": [{"operation_id": oid, "state": "TX", "source_key": "RN100000001",
                                                    "link_ids": published_links}]}}}
        linker = R.RecordLinker(prep, ties)
        return linker.link(SID, ties[SID], record("inspection-TXG920001-9", "TXG920001", "TX")), linker
    # a listing a request changed elsewhere (its name, another key) keeps the tie
    assert linked(dict(read))[0] is not None
    assert linked({"tceq_permit": ["TXG920001", "WQ0001234000"]})[0] is not None
    # the value that carried the number changed or removed: cut
    for links in ({"tceq_rn": "RN100000001", "tceq_permit": ["[removed on request]", "WQ0001234000"]},
                  {"tceq_rn": "RN100000001"}, {}):
        got, linker = linked(links)
        assert got is None and linker.counts()[SID][R.CUT] == 1
    # a listing no request changed is taken as read
    assert linked({}, changed=False)[0] is not None


def test_a_removed_value_inside_a_records_identifier_cuts_that_tie_and_the_export_goes_on(tmp_path):
    # a field request whose value stands in record ids as a whole word ("inspection-..."): those records cannot be
    # published under another identifier, so their ties go; every other record keeps its place without the field
    recs = copy.deepcopy(RECORDS)
    recs[0]["kind_as_written"] = "inspection"
    files, ops, linker, *_ = export_path(tmp_path, [req(0, kind="field", match="kind_as_written",
                                                         scope={"source_id": SID})], records=recs)
    assert ids(files, "KS") == ["informal-KSG990001-2", "violation-3", "formal-KSG990001-5"]
    assert not any("kind_as_written" in r for f in files.values() for r in f["records"])
    assert ops[f"{EPA}:KSG990001"]["records_count"] == 3
    assert all(R.RECORD_ID.fullmatch(r["record_id"]) for f in files.values() for r in f["records"])


def test_the_counts_and_detail_version_follow_the_records_as_the_last_pass_leaves_them(tmp_path):
    a = export_path(tmp_path / "a")[5]
    b = export_path(tmp_path / "b", [req(0, kind="text", match="Example Ditch 7")])[5]
    assert a["KS"]["detail_version"] != b["KS"]["detail_version"]
    assert a["MT"]["detail_version"] == b["MT"]["detail_version"]


def test_a_request_that_changes_neither_side_cuts_nothing(tmp_path, plain):
    files, ops, linker, *_ = export_path(tmp_path, [req(0, kind="text", match="Nowhere Example Phrase"),
                                                    req(1, kind="record", match=f"{SID}:violation-999")])
    assert files == plain[0] and linker.counts()[SID][R.CUT] == 0


def test_a_record_request_on_a_record_id_removes_it_in_the_last_pass_too():
    policy = RemovalList([req(0, kind="record", match=f"{SID}:violation-3")])
    payload = {"state": "KS", "sources": [], "count": 2,
               "records": [{"record_id": f"{SID}:violation-3", "operation_id": f"{EPA}:KSG990001", "number": "K"},
                           {"record_id": f"{SID}:violation-4", "operation_id": f"{EPA}:KSG990001", "number": "K"}]}
    out = policy.apply(payload)
    assert [r["record_id"] for r in out["records"]] == [f"{SID}:violation-4"] and out["count"] == 1


def test_a_request_never_makes_a_tie_from_a_number_two_listings_carry(tmp_path):
    for i, requests in enumerate([[], [req(0, kind="record", match="tx-tceq-cafo:RN100000002")],
                                  [req(0, kind="field", match="link_ids", scope={"operation_id":
                                                                                 "tx-tceq-cafo:RN100000003"})]]):
        files, ops, linker, *_ = export_path(tmp_path / str(i), requests)
        assert "inspection-TXG920002-11" not in ids(files, "TX")
        assert linker.counts()[SID]["two or more listings"] == 1


def test_the_removal_sentence_is_in_the_requested_removals_document():
    text = (ROOT / "docs" / "requested-removals.md").read_text()
    assert ("A request that removes an inspection or enforcement record or the listed operation that carries the same "
            "number, or that changes the number that ties them or either record's identifier, removes the link "
            "between them: the record's place in the operation's list of records and in the state's download. A field "
            "or text request removes what it names from the record, which keeps its place. A request that removes a "
            "farm waste record removes it from the link of the record of the same act; that record keeps its "
            "place.") in text


# ------------------------------------------------------------------ the declarations and the form check

def test_the_repository_declares_the_record_tie():
    ties = R.load_declarations(SOURCES)
    assert sorted(ties) == ["ca-swrcb-enforcement-animal-history", "md-mde-afo-enforcement", "md-mde-afo-inspections",
                            SID]
    assert sorted(ties) == sorted(base.RECORD_SOURCES)
    t = ties[SID]
    assert (t["fields"], t["list_key"], t["number_name"]) == (["number"], "npdes_permit", "permit number")
    assert t["never"] == set(FP.FARM_MASTERS)
    assert t["keys"] == [("npdes_permit", None, None), ("spdes_permit", frozenset({"ny-dec-cafo"}), None),
                         ("tceq_permit", frozenset({"tx-tceq-cafo"}), "TXG9"),
                         ("source_key", frozenset({"mt-deq-cafo"}), None),
                         ("cafo_permit", frozenset({"wa-wsda-dairies"}), "WAG"),
                         ("facility_id", frozenset({"fl-dep-afo"}), None)]
    # the farm waste records' tie never reads a record source's declaration
    assert SID not in LINKS.load_declarations(SOURCES)


@pytest.mark.parametrize("tie", [
    {"fields": ["number"], "list_key": "npdes_permit", "number_name": "permit number"},
    {"fields": ["number"], "list_key": "npdes_permit", "number_name": "permit number", "never": [], "extra": 1},
    {"fields": ["number"], "list_key": "npdes_permit", "number_name": "permit number", "never": [],
     "list_keys": [{"list_key": "spdes_permit"}]},
    {"fields": ["number"], "list_key": "npdes_permit", "number_name": "permit number", "never": [],
     "list_keys": [{"list_key": "tceq_permit", "sources": ["tx-tceq-cafo"], "starts_with": "tx g"}]},
    {"fields": ["number"], "list_key": "npdes_permit", "number_name": "permit number", "never": [],
     "not_tied": [{"list_key": "permit", "sources": ["mo-dnr-afo"]}]},
    {"fields": ["number"], "list_key": "npdes_permit", "number_name": "permit number", "never": [],
     "not_tied": [{"list_key": "permit", "sources": ["mo-dnr-afo"], "reason": "no"}]},
    {"fields": ["number"], "list_key": "Npdes", "number_name": "permit number", "never": []},
])
def test_a_declaration_out_of_its_form_stops_the_export_naming_the_source_only(tie):
    with pytest.raises(ValueError) as err:
        R.declaration({"operation_tie": tie}, "us-example-records")
    assert str(err.value) == f"us-example-records: {R.DECLARATION}"


def test_the_form_check_names_a_list_whose_values_have_epas_form_neither_declared_nor_excluded():
    ties = R.load_declarations(SOURCES)
    as_read = {"XX": [("xx-example-list:1", "1", {"permit_no": "XX1234567", "local_id": "12345"}),
                      ("xx-example-list:2", "2", {"npdes_permit": "XX7654321"})],
               "MO": [("mo-dnr-afo:MOGS10001", "MOGS10001", {"permit": "MOGS10001"})]}
    assert R.form_findings(as_read, ties) == [("xx-example-list", "permit_no")]
    assert R.form_findings({}, ties) == [] and R.form_findings(as_read, {}) == []


def test_the_export_warns_with_fixed_words_when_the_form_check_finds_a_list(tmp_path):
    listings = copy.deepcopy(LISTINGS)
    listings["mt-deq-cafo"] = [listing("mt-deq-cafo", "MTG010198", "MT", mt_other_number="MTX123456")]
    warnings = export_path(tmp_path, listings=listings)[4]
    assert warnings == [f"operation records: {R.FORM_WORDS}: mt-deq-cafo mt_other_number"]


# the list keys whose values have EPA's permit form, measured on the export of Dec. 23, 2026 and read from the readers'
# own descriptions of their link_ids: each is declared or excluded with its reason
MEASURED = {
    EPA: ["source_key", "npdes_permit", "master_general_permit", "unpermitted_facility"],
    "fl-dep-afo": ["source_key", "facility_id"], "in-idem-cfo": ["npdes_permit"], "md-mde-afo": ["npdes_permit"],
    "me-dep-cafo": ["source_key", "npdes_permit"], "mi-egle-cafo": ["source_key", "npdes_permit"],
    "mo-dnr-afo": ["source_key", "permit", "npdes_permit"], "ms-mdeq-afo": ["npdes_permit"],
    "mt-deq-cafo": ["source_key"], "nc-deq-afo": ["source_key", "nc_permit", "npdes_permit"],
    "ny-dec-cafo": ["source_key", "spdes_permit"], "oh-epa-cafo": ["npdes_permit"], "tx-tceq-cafo": ["tceq_permit"],
    "wa-wsda-dairies": ["cafo_permit"], "wi-dnr-cafo": ["npdes_permit"], "wv-dep-cafo": ["source_key", "npdes_permit"],
    "pa-dep-cafo": ["npdes_permit"], "tn-tdec-cafo": ["source_key", "npdes_permit"],
    "ga-epd-gag930000": ["source_key", "npdes_permit", "master_general_permit"],
    "ut-ugrc-updes-cafo": ["source_key", "npdes_permit", "master_general_permit"],
    "nv-ndep-bwpc-cafo": ["source_key", "npdes_permit"], "ne-dwee-lwc": ["npdes_permit"],
}


def test_every_list_measured_with_numbers_of_epas_form_is_declared_or_excluded_with_its_reason():
    ties = R.load_declarations(SOURCES)
    as_read = {"XX": [(f"{sid}:K{i}", "AB1234567" if "source_key" in keys else f"K{i}",
                       {k: "AB1234567" for k in keys if k != "source_key"})
                      for i, (sid, keys) in enumerate(MEASURED.items())]}
    assert R.form_findings(as_read, ties) == []
    t = ties[SID]
    for (sid, key), reason in t["not_tied"].items():
        assert key in MEASURED.get(sid, []), (sid, key)
        assert reason.endswith(".") and len(reason) > 20
    # nothing is both declared and excluded
    assert not [p for p in t["not_tied"] if R.declared(t, *p)]


# ------------------------------------------------------------------ the log and the export's order

def test_the_log_line_holds_counts_under_fixed_words_and_nothing_from_the_records(plain):
    lines = [line for line in plain[3] if line.startswith(f"operation records, {SID}:")]
    assert lines == [f"operation records, {SID}: records read inspection 12, informal_action 1, formal_action 2, "
                     "violation 1; tied 11, listings gaining a record 8, two or more listings 1, no listing 3"]
    # one line per record source, a source with no read among them
    assert [line.split(":", 1)[0] for line in plain[3]] == [f"operation records, {s}"
                                                             for s in sorted(base.RECORD_SOURCES)]
    words = re.sub(r"\d+", "", lines[0]).replace(SID, "")
    assert set(re.findall(r"[a-z_]+", words)) <= {"operation", "records", "read", "inspection", "informal_action",
                                                  "formal_action", "violation", "report_schedule", "order_schedule",
                                                  "state_action", "tied", "listings", "gaining", "a", "record", "two",
                                                  "or", "more", "no", "listing", "none"}


def test_the_export_counts_the_records_on_the_listings_before_the_operations_files_are_written():
    text = (ROOT / "pipeline" / "export" / "build.py").read_text()
    step = text[text.index("linker.apply(operations_ready)"):text.index('phase_done("operations")')]
    assert step.index("linker.apply(operations_ready)") < step.index("records_mod.export(") \
        < step.index("operations_mod.finish(")
    assert "csv_events" in step[step.index("records_mod.export("):step.index("operations_mod.finish(")]


def test_a_request_scoped_to_an_event_never_reaches_an_operation_record():
    policy = RemovalList([req(0, kind="text", match="Example Ditch 7", scope={"event_id": "ia-example-spills:1"})])
    rec = {"record_id": f"{SID}:violation-3", "comment_as_written": "Near Example Ditch 7."}
    assert not policy.changes(rec) and not policy.changes({**rec, "operation_id": f"{EPA}:KSG990001"})
    policy = RemovalList([req(0, kind="text", match="Example Ditch 7", scope={"source_id": SID})])
    assert policy.changes(rec) and policy.changes({**rec, "operation_id": f"{EPA}:KSG990001"})
