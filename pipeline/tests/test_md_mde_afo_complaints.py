"""MDE's animal feeding operation complaints (ingest/md_mde_afo_complaints.py), as complaints.
fixtures/md_mde_afo_complaints/rows.json is the whole answer of opendata.maryland.gov for the data set 8shx-3frb
(14 rows, 2026-12-26), every field as served; it holds no telephone number, e-mail address or street address.
Run from pipeline/: python -m pytest tests/test_md_mde_afo_complaints.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import md_mde_afo_complaints as C  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "md_mde_afo_complaints"
AT = "2026-12-26T03:00:00Z"
ROWS = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(C, "http_get", refuse)
    monkeypatch.setattr(C.time, "sleep", lambda s: None)


def run(tmp_path, rows=None, at=AT):
    out = tmp_path / "out.json"
    src = tmp_path / "rows.json"
    src.write_text(json.dumps(ROWS if rows is None else rows), encoding="utf-8")
    rc = C.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out), "--rows", str(src)])
    return rc, json.loads(out.read_text())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    rc, d = run(tmp_path_factory.mktemp("first"))
    assert rc == 0 and d["ok"] is True
    return {r["source_record_id"]: r for r in d["records"]}, d


def test_every_complaint_is_a_complaint_with_water_not_stated(first):
    recs, d = first
    assert len(recs) == 11
    for r in recs.values():
        assert r["farm"]["record_kind"] == "complaint"
        assert r["farm"]["water_reached"] == "not stated" and r["farm"]["animal"] == "not stated"
        assert r["waterbody_text"] is None and r["lat"] is None and r["lon"] is None
        assert r["started_at"] is None and r["ended_at"] is None and r["event_type"] == "farm_release"


def test_an_odor_complaint_is_counted_apart(first):
    recs, d = first
    assert "242527" not in recs
    assert d["meta"]["left_out"] == {"an odor complaint": 1}


def test_the_received_day_is_the_report_time_and_the_incident_date_is_never_a_start(first):
    recs, _ = first
    r = recs["242480"]
    assert r["reported_at"] == "2024-04-11T00:00:00-04:00" and r["started_at"] is None
    assert r["raw"]["incident_date"] == "2023-06-07" and r["raw"]["closed_date"] == "2023-06-09"
    assert r["raw"]["date_basis"].startswith("recieved_date")
    assert r["farm"]["case_status_as_written"] == "Incident Closed - No further action"


def test_the_complaint_date_is_kept_under_mdes_own_title_and_claims_no_start(first):
    recs, _ = first
    r = recs["242480"]
    assert r["farm"]["complaint_date"] == "2023-06-07" and r["farm"]["complaint_date_title"] == "COMPLAINT DATE"
    assert r["started_at"] is None and r["reported_at"] == "2024-04-11T00:00:00-04:00"
    assert "never the start of a release" in r["raw"]["incident_date_note"]
    assert all(x["farm"].get("complaint_date_title") in (None, "COMPLAINT DATE") for x in recs.values())


def test_the_county_places_the_record_and_mdes_type_and_status_are_kept(first):
    recs, _ = first
    r = recs["333638"]
    assert r["raw"]["county"] == "Wicomico County" and r["raw"]["zip"] == "21801"
    assert r["raw"]["complaint_type"] == "Agricultural" and r["raw"]["status"] == "Under Investigation"
    assert recs["222129"]["raw"]["complaint_type"] == "Possible Permit Violation"
    assert r["source_url"] == f"{C.ROWS_URL}?complaint=333638"


def test_a_number_served_twice_is_one_record(first):
    recs, d = first
    assert recs["242409"]["raw"]["repeated_rows"] == 1 and len(recs["242409"]["raw"]["rows"]) == 1
    two = recs["222131"]
    assert len(two["raw"]["rows"]) == 2 and two["reported_at"] == "2024-02-12T00:00:00-05:00"
    assert d["meta"]["by_year"] == {"2022": 1, "2024": 9, "2025": 1}


def test_a_complaint_the_list_no_longer_holds_keeps_its_record(tmp_path):
    run(tmp_path)
    rc, d = run(tmp_path, rows=[r for r in ROWS if r["complaint"] != "333638"], at="2026-12-27T03:00:00Z")
    r = {x["source_record_id"]: x for x in d["records"]}["333638"]
    assert r["raw"]["no_longer_listed_since"] == "2026-12-27"


def test_a_short_read_keeps_the_saved_records(tmp_path):
    run(tmp_path)
    rc, d = run(tmp_path, rows=ROWS[:3], at="2026-12-27T03:00:00Z")
    assert d["ok"] is False and len(d["records"]) == 11


def test_left_out_labels_are_public_words():
    from ingest.left_out_words import label_fault
    assert all(label_fault(v) is None for v in C.LEFT_OUT_WORDS.values())


def test_the_types_are_counted_as_mde_writes_them(first):
    _, d = first
    assert d["meta"]["types"] == {"Agricultural": 10, "Odor": 1, "Possible Permit Violation": 1}
