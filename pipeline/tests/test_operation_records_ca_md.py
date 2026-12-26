"""California's and Maryland's inspection and enforcement records in the export (export/operation_records.py): the tie
by WDID on the California list and by MDE's site number on the Maryland list's own key, a number on two listings,
the link to the farm waste record of the same act (by enforcement id and by report id), the source lines of each
state's file, removal requests, and the record sources kept out of the lists. Every name, place, number and request
here is invented; the requests are synthetic.
Run from pipeline/: python -m pytest tests/test_operation_records_ca_md.py -q
"""
from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from build.removal_inputs import ACTIVE
from export import operation_records as R
from export import operations as OPS
from export.removals import RemovalList
from operations import base
from operations import ca_swrcb_enforcement_animal_history as CAH
from operations import md_mde_afo_enforcement as MDE
from operations import md_mde_afo_inspections as MDI
from operations.schema import operation

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data" / "sources"
AT = "2026-12-26T07:41:00Z"
NOW = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
CA_LIST, MD_LIST, EPA = "ca-ciwqs-cafo", "md-mde-afo", "us-epa-icis-cafo"
CAS, MDIS, MDES = CAH.SOURCE_ID, MDI.SOURCE_ID, MDE.SOURCE_ID
LIVE = {"operations": {"live_states": ["CA", "MD"]}}
ROWS = {"CA": {"sources": [CA_LIST]}, "MD": {"sources": [MD_LIST, EPA]}}
REGISTRY = {CA_LIST: {"attribution": "Example board", "name": "Example California list"},
            MD_LIST: {"attribution": "Example department", "name": "Example Maryland list"},
            EPA: {"attribution": "Example federal agency", "name": "Example federal list"},
            CAS: {"attribution": "California State Water Resources Control Board", "name": "Example California records",
                  "role": "operation_records"},
            MDIS: {"attribution": "Maryland Department of the Environment", "name": "Example inspections",
                   "role": "operation_records"},
            MDES: {"attribution": "Maryland Department of the Environment", "name": "Example actions",
                   "role": "operation_records"}}


@pytest.fixture(autouse=True)
def no_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    token = ACTIVE.set(None)
    yield
    ACTIVE.reset(token)


def listing(sid, key, st, **links):
    return operation(sid, key, st, name_as_written=f"Example Farm {key}", address_as_written=None, address_basis=None,
                     town_as_written="Exampleton", lat=None, lon=None, point_basis="none", status_as_written="Active",
                     read_at=AT, link_ids=links,
                     norm={"family": "cattle", "status": "in_force", "class_as_listed": None})


LISTINGS = {
    CA_LIST: [listing(CA_LIST, "800001", "CA", ca_wdid="5S99NC00001"),
              listing(CA_LIST, "800002", "CA", ca_wdid=["5S99NC00002", "5S99NC00003"]),
              listing(CA_LIST, "800003", "CA", ca_wdid="5S99NC00009"),        # the same WDID as the next listing
              listing(CA_LIST, "800004", "CA", ca_wdid="5S99NC00009")],
    MD_LIST: [listing(MD_LIST, "90001", "MD"), listing(MD_LIST, "90002", "MD")],
    EPA: [listing(EPA, "90003", "MD", npdes_permit="MDG019903")],               # its own key is no MDE site number
}


def ca(eid, wdid, **kw):
    rec = {"record_id": f"{CAS}:{eid}", "source_id": CAS, "state": "CA", "number": wdid, "kind": "state_action",
           "kind_as_written": "Notice of Violation", "date": "2026-12-03", "date_kind": "effective",
           "status_as_written": "Active", "same_act_event_ids": [f"ca-swrcb-enforcement-animal:{eid}"],
           "title_as_written": "Example title", "description_as_written": "Example description near Example Creek 4.",
           "record_url": f"https://data.ca.gov/example?eid={eid}", "source_updated_at": "2026-12-24T10:00:00Z",
           "retrieved_at": AT}
    rec.update(kw)
    return rec


def mdi(key, site, report=None, **kw):
    rec = {"record_id": f"{MDIS}:{key}", "source_id": MDIS, "state": "MD", "number": site, "kind": "inspection",
           "kind_as_written": "Animal Feeding Operations (AFO)", "reason_as_written": "Complaint",
           "date": "2026-11-07", "date_kind": "inspection", "outcome_as_written": "Additional Investigation Required",
           "record_url": "https://opendata.maryland.gov/d/jtnq-pm89", "retrieved_at": AT}
    if report:
        rec["same_act_event_ids"] = [f"md-mde-afo-inspections-farm:{report}"]
    rec.update(kw)
    return rec


def mde(key, site, **kw):
    rec = {"record_id": f"{MDES}:{key}", "source_id": MDES, "state": "MD", "number": site, "kind": "state_action",
           "kind_as_written": "Site Complaint", "date": "2026-05-01", "date_kind": "issued",
           "record_url": "https://opendata.maryland.gov/d/cjxm-kk5w", "retrieved_at": AT}
    rec.update(kw)
    return rec


RECORDS = {
    CAS: [ca("900101", "5S99NC00001"), ca("900102", "5S99NC00001", date="2025-04-16", amount_assessed=3520,
                                           amount_basis="total_assessment"),
          ca("900103", "5S99NC00003", status_as_written="Withdrawn"),
          ca("900104", "5S99NC00009"), ca("900105", "5S99NC00009"), ca("900106", "5S99NC00009"),
          ca("900107", "5S99NC00009"),                                           # 4 actions under the shared WDID
          ca("900108", "5S99NC00099")],                                          # no listing
    MDIS: [mdi("7700001", "90001", report="7700001"), mdi("7700002", "90001", report="7700002", date="2026-10-01"),
           mdi("90002_20220315_Follow.up.Non.Compliance", "90002", date="2022-03-15"),
           mdi("7700003", "90003", report="7700003")],                          # 90003 is no Maryland list key
    MDES: [mde("SC-O-26-AF-0901", "90001"), mde("NOV-LMA-26-AF-901", "90002",
                                                kind_as_written="Notice of Violation (Penalty Settlement ID)",
                                                penalty_amount_as_written="Administrative Penalty")],
}


def write_state(state_dir: Path, sources: dict, records: dict) -> Path:
    """The lists' generation in state_dir and the record readers' in its own folder beside it, as the weekly run
    writes them; returns the records' folder."""
    import importlib
    state_dir.mkdir(parents=True, exist_ok=True)
    records_dir = base.records_dir_beside(state_dir)
    records_dir.mkdir(parents=True, exist_ok=True)
    versions = {importlib.import_module(f"operations.{n}").SOURCE_ID:
                importlib.import_module(f"operations.{n}").VERSION for n in (*base.READERS, *base.RECORD_READERS)}
    index = {}
    for sid, recs in sources.items():
        recs = sorted(recs, key=lambda r: r["operation_id"])
        doc = {"source_id": sid, "read_at": AT, "count": len(recs), "stated_count": len(recs), "rows_read": len(recs),
               "source_updated": None, "version": versions[sid], "dropped": {}, "notes": {}, "operations": recs}
        (state_dir / f"{sid}.json").write_text(json.dumps(doc))
        index[sid] = {"source_id": sid, "state": "US" if sid == EPA else recs[0]["state"],
                      "last_good": {k: doc[k] for k in base.SUMMARY_KEYS}, "held": None, "failure": None,
                      "last_run": {"at": AT, "outcome": "accepted"}, "read_at": AT, "probed_at": None}
    (state_dir / "index.json").write_text(json.dumps(index))
    index = {}
    for sid, recs in records.items():
        recs = sorted(recs, key=lambda r: r["record_id"])
        doc = {"source_id": sid, "read_at": AT, "count": len(recs), "stated_count": len(recs), "rows_read": len(recs),
               "source_updated": "2026-12-25T09:12:08Z", "version": versions[sid], "dropped": {}, "notes": {},
               "withheld": [], "source_times": {"example-data-set": "2026-12-25T09:12:08Z"}, "archives": {},
               "records": recs}
        (records_dir / f"{sid}.json").write_text(json.dumps(doc))
        index[sid] = {"source_id": sid, "state": recs[0]["state"], "last_good": {k: doc[k] for k in base.SUMMARY_KEYS},
                      "held": None, "failure": None, "last_run": {"at": AT, "outcome": "accepted"}, "read_at": AT,
                      "probed_at": None}
    (records_dir / "index.json").write_text(json.dumps(index))
    return records_dir


def req(i, **kw):
    return {"id": f"req-{i}", "added": "2026-12-26", **kw}


def export_path(tmp_path, requests=(), records=None, written=None):
    """The export's own order (as tests/test_operation_records.py): the operations prepared with the requests, the
    records tied, counted and written, the operations files written, then the removal code's last pass."""
    state, out = tmp_path / "state", tmp_path / "out"
    rdir = write_state(state, copy.deepcopy(LISTINGS), copy.deepcopy(records if records is not None else RECORDS))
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
    return files, ops, linker, lines, warnings, prep


def on(files, st, oid):
    return [r["record_id"] for r in files[st]["records"] if r["operation_id"] == oid]


@pytest.fixture
def plain(tmp_path):
    return export_path(tmp_path)


# ------------------------------------------------------------------ the tie

def test_a_california_action_ties_by_its_wdid_to_the_one_listing_that_carries_it(plain):
    files, ops, linker, *_ = plain
    assert on(files, "CA", f"{CA_LIST}:800001") == [f"{CAS}:900101", f"{CAS}:900102"]
    assert on(files, "CA", f"{CA_LIST}:800002") == [f"{CAS}:900103"]       # one of the listing's two WDIDs
    r = files["CA"]["records"][0]
    assert (r["operation_id"], r["number_name"], r["number"]) == (f"{CA_LIST}:800001", "WDID", "5S99NC00001")
    assert ops[f"{CA_LIST}:800001"]["records_count"] == 2
    assert ops[f"{CA_LIST}:800001"]["records_by_kind"] == {"state_action": 2}


def test_a_wdid_on_two_listings_ties_none_of_its_actions(plain):
    files, ops, linker, *_ = plain
    c = linker.counts()[CAS]
    assert (c["tied"], c["listings gaining a record"], c["two or more listings"], c["no listing"]) == (3, 2, 4, 1)
    assert on(files, "CA", f"{CA_LIST}:800003") == [] == on(files, "CA", f"{CA_LIST}:800004")
    assert ops[f"{CA_LIST}:800003"]["records_count"] == 0


def test_a_withdrawn_california_action_ties_and_keeps_the_boards_status(plain):
    r = next(r for r in plain[0]["CA"]["records"] if r["record_id"] == f"{CAS}:900103")
    assert r["status_as_written"] == "Withdrawn" and r["kind"] == "state_action"


def test_a_maryland_record_ties_by_site_number_to_the_maryland_lists_own_key_only(plain):
    files, ops, linker, *_ = plain
    # newest first, the two sources together
    assert on(files, "MD", f"{MD_LIST}:90001") == [f"{MDIS}:7700001", f"{MDIS}:7700002", f"{MDES}:SC-O-26-AF-0901"]
    assert on(files, "MD", f"{MD_LIST}:90002") == [f"{MDES}:NOV-LMA-26-AF-901",
                                                   f"{MDIS}:90002_20220315_Follow.up.Non.Compliance"]
    # the federal list's own key holds the same digits as a site number, and is not the Maryland list's key
    assert on(files, "MD", f"{EPA}:90003") == [] and linker.counts()[MDIS]["no listing"] == 1
    assert ops[f"{MD_LIST}:90001"]["records_by_kind"] == {"inspection": 2, "state_action": 1}
    r = next(r for r in files["MD"]["records"] if r["record_id"] == f"{MDES}:SC-O-26-AF-0901")
    assert (r["number_name"], r["number"], r["kind_as_written"]) == ("MDE site number", "90001", "Site Complaint")


def test_the_same_act_event_ids_are_never_published(plain):
    files = plain[0]
    assert not any("same_act_event_ids" in r for f in files.values() for r in f["records"])
    assert not any("source_id" in r or "state" in r for f in files.values() for r in f["records"])


# ------------------------------------------------------------------ the farm waste record of the same act

def test_the_release_link_by_enforcement_id_and_by_report_id(tmp_path):
    written = [{"event_id": "ca-swrcb-enforcement-animal:900102", "source_id": "ca-swrcb-enforcement-animal",
                "category": "farm"},
               {"event_id": "md-mde-afo-inspections-farm:7700002", "source_id": "md-mde-afo-inspections-farm",
                "category": "farm", "raw": {"ai_id": "90001"}},
               {"event_id": "ca-swrcb-enforcement-animal:900101", "source_id": "ca-swrcb-enforcement-animal",
                "category": "sewage"}]                                          # not a farm waste record
    files = export_path(tmp_path, written=written)[0]
    by = {r["record_id"]: r for f in files.values() for r in f["records"]}
    assert by[f"{CAS}:900102"]["release_event_id"] == "ca-swrcb-enforcement-animal:900102"
    assert by[f"{MDIS}:7700002"]["release_event_id"] == "md-mde-afo-inspections-farm:7700002"
    linked = sorted(k for k, r in by.items() if "release_event_id" in r or "release_event_ids" in r)
    assert linked == [f"{CAS}:900102", f"{MDIS}:7700002"]


def test_a_report_of_the_same_visit_links_to_the_visits_farm_waste_record(tmp_path):
    # MDE's report reader keeps one record per visit under its earliest report id and lists the visit's other reports
    def visit(event_id, source, reports):
        return {"event_id": event_id, "source_id": source, "category": "farm",
                "raw": {"ai_id": "90001", "same_visit": [{"report_id": r, "tie": "same_day"} for r in reports]}}
    farm = "md-mde-afo-inspections-farm"
    files = export_path(tmp_path / "a", written=[visit(f"{farm}:7700001", farm, ["7700002"])])[0]
    by = {r["record_id"]: r for f in files.values() for r in f["records"]}
    assert by[f"{MDIS}:7700001"]["release_event_id"] == f"{farm}:7700001"          # the record's own key
    assert by[f"{MDIS}:7700002"]["release_event_id"] == f"{farm}:7700001"          # listed in raw.same_visit
    assert "release_event_ids" not in by[f"{MDIS}:7700002"]
    # a report the visit's record does not list links to nothing
    files = export_path(tmp_path / "b", written=[visit(f"{farm}:7700001", farm, ["7700009"])])[0]
    by = {r["record_id"]: r for f in files.values() for r in f["records"]}
    assert "release_event_id" not in by[f"{MDIS}:7700002"] and by[f"{MDIS}:7700001"]["release_event_id"]
    # another source's record that lists the same report id names no Maryland visit
    other = visit("ca-swrcb-enforcement-animal:900199", "ca-swrcb-enforcement-animal", ["7700002"])
    files = export_path(tmp_path / "c", written=[other])[0]
    assert not any("release_event_id" in r for r in files["MD"]["records"])
    assert R.farm_events([visit(f"{farm}:7700001", farm, ["7700002", "7700003"])]) == {
        f"{farm}:7700001": f"{farm}:7700001", f"{farm}:7700002": f"{farm}:7700001",
        f"{farm}:7700003": f"{farm}:7700001"}


def test_no_release_link_where_the_export_wrote_no_farm_waste_record(plain):
    assert not any("release_event_id" in r or "release_event_ids" in r
                   for f in plain[0].values() for r in f["records"])


# ------------------------------------------------------------------ the files and their source lines

def test_each_states_file_carries_the_lines_of_the_sources_that_cover_it(plain):
    files = plain[0]
    ca_lines = [s["source_id"] for s in files["CA"]["sources"]]
    md_lines = [s["source_id"] for s in files["MD"]["sources"]]
    assert ca_lines == [CAS, "us-epa-icis-farm-history"]
    assert md_lines == [MDES, MDIS, "us-epa-icis-farm-history"]
    line = files["MD"]["sources"][1]
    assert line == {"source_id": MDIS, "agency": "Maryland Department of the Environment",
                    "title": "Example inspections", "source_updated": "2026-12-25T09:12:08Z",
                    "source_times": {"example-data-set": "2026-12-25T09:12:08Z"}, "read_at": AT, "read_times": {},
                    "probed_at": None, "held": None, "failure": None}
    assert files["CA"]["sources"][1]["failure"]["kind"] == "state_missing"
    for st, f in files.items():
        R.check_records_shape(f"operation-records/{st.lower()}.json", f)


def test_the_record_sources_are_never_read_as_lists(plain):
    prep = plain[5]
    listed = {o["source_id"] for p in prep["payloads"].values() for o in p["operations"]}
    assert listed == {CA_LIST, MD_LIST, EPA}
    index = {CAS: {"state": "CA"}, MDIS: {"state": "MD"}, MDES: {"state": "MD"}}
    assert not set(OPS.known_sources(index, set(REGISTRY))) & set(index)


def test_the_log_names_each_record_source_with_its_counts(plain):
    lines = plain[3]
    assert f"operation records, {CAS}: records read state_action 8; tied 3, listings gaining a record 2, two or more " \
           "listings 4, no listing 1" in lines
    assert f"operation records, {MDIS}: records read inspection 4; tied 3, listings gaining a record 2, two or more " \
           "listings 0, no listing 1" in lines


# ------------------------------------------------------------------ removal requests

def test_a_record_request_removes_a_california_and_a_maryland_record_and_the_counts_follow(tmp_path, plain):
    files, ops, linker, *_ = export_path(tmp_path, [req(0, kind="record", match=f"{CAS}:900101"),
                                                    req(1, kind="record", match=f"{MDIS}:7700001")])
    assert on(files, "CA", f"{CA_LIST}:800001") == [f"{CAS}:900102"]
    assert on(files, "MD", f"{MD_LIST}:90001") == [f"{MDIS}:7700002", f"{MDES}:SC-O-26-AF-0901"]
    assert ops[f"{CA_LIST}:800001"]["records_count"] == 1 and ops[f"{MD_LIST}:90001"]["records_count"] == 2
    assert files["CA"]["count"] == plain[0]["CA"]["count"] - 1 and files["MD"]["count"] == plain[0]["MD"]["count"] - 1
    assert linker.counts()[CAS][R.CUT] == 1 and linker.counts()[MDIS][R.CUT] == 1


def test_a_text_request_in_a_california_description_removes_the_phrase_and_keeps_the_record(tmp_path):
    recs = copy.deepcopy(RECORDS)
    recs[CAS][1]["description_as_written"] = "Example liability near Example Pond 9."
    files, ops, linker, *_ = export_path(tmp_path, [req(0, kind="text", match="Example Pond 9")], records=recs)
    assert on(files, "CA", f"{CA_LIST}:800001") == [f"{CAS}:900101", f"{CAS}:900102"]
    r = next(r for r in files["CA"]["records"] if r["record_id"] == f"{CAS}:900102")
    assert r["description_as_written"] == "Example liability near [removed on request]."
    assert ops[f"{CA_LIST}:800001"]["records_count"] == 2 and linker.counts()[CAS][R.CUT] == 0


def test_a_field_request_on_the_maryland_records_removes_the_field_and_keeps_them_tied(tmp_path):
    files, ops, linker, *_ = export_path(tmp_path, [req(0, kind="field", match="reason_as_written",
                                                         scope={"source_id": MDIS})])
    assert on(files, "MD", f"{MD_LIST}:90001") == [f"{MDIS}:7700001", f"{MDIS}:7700002", f"{MDES}:SC-O-26-AF-0901"]
    assert not any("reason_as_written" in r for r in files["MD"]["records"])
    assert ops[f"{MD_LIST}:90001"]["records_by_kind"] == {"inspection": 2, "state_action": 1}


def test_a_request_on_the_maryland_listing_takes_its_records_with_it(tmp_path):
    files, ops, *_ = export_path(tmp_path, [req(0, kind="record", match=f"{MD_LIST}:90001")])
    assert f"{MD_LIST}:90001" not in ops and on(files, "MD", f"{MD_LIST}:90001") == []
    assert on(files, "MD", f"{MD_LIST}:90002") != []


# ------------------------------------------------------------------ the declaration

def test_the_repository_declares_the_california_and_maryland_ties():
    ties = R.load_declarations(SOURCES)
    assert ties[CAS]["keys"] == [("ca_wdid", frozenset({CA_LIST}), None)] and ties[CAS]["number_name"] == "WDID"
    for sid in (MDIS, MDES):
        assert ties[sid]["keys"] == [("source_key", frozenset({MD_LIST}), None)]
        assert ties[sid]["number_name"] == "MDE site number" and ties[sid]["states"] == {"MD"}
    assert ties[CAS]["states"] == {"CA"}
    # a tie read on one list's own key leaves the form check of every other list's own key as it was
    assert not R.declared(ties[MDIS], "mo-dnr-afo", "source_key") and R.declared(ties[MDIS], MD_LIST, "source_key")


@pytest.mark.parametrize("sources", [[], ["MD-MDE-AFO"], "md-mde-afo", [1]])
def test_a_declaration_whose_sources_are_out_of_their_form_stops_the_export(sources):
    tie = {"fields": ["number"], "list_key": "source_key", "sources": sources, "number_name": "site number",
           "never": []}
    with pytest.raises(ValueError) as err:
        R.declaration({"operation_tie": tie}, "md-example-records")
    assert str(err.value) == f"md-example-records: {R.DECLARATION}"


# ------------------------------------------------------------------ the record's new fields

def test_the_record_check_takes_the_fields_of_these_sources_and_refuses_them_out_of_form():
    from operations.record_schema import RecordError, check_record
    good = mde("SC-O-26-AF-0901", "90001", closed_date="2026-05-20", penalty_type_as_written="Example type",
               penalty_amount_as_written="Administrative Penalty", reason_as_written="Example reason",
               report_url_as_written="https://example.org/doc?ID=1", same_act_event_ids=["md-example-farm:1"])
    check_record(good)
    check_record(mdi("7700001", "90001", site_status_as_written="Active", recommended_actions_as_written="Example.",
                     compliance_assistance_as_written="Y"))
    check_record(ca("900102", "5S99NC00001", amount_assessed=3520, amount_basis="total_assessment"))
    for change in ({"same_act_event_ids": ["no event id"]}, {"same_act_event_ids": []},
                   {"closed_date_as_written": "pending"}, {"closed_date": "2026-02-30"},
                   {"penalty_amount_as_written": ""}, {"date_kind": "closed"},
                   {"amount_assessed": 5, "amount_basis": "settlement"}):
        with pytest.raises(RecordError):
            check_record({**good, **change})
