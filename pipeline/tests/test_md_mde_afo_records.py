"""Maryland MDE's animal feeding operation inspections and enforcement actions as inspection and enforcement records
(operations/md_mde_afo_inspections.py, operations/md_mde_afo_enforcement.py), on invented rows served the way
opendata.maryland.gov answers (the data set's description, its count and the whole file as CSV). Every name, place and
number is invented. Expected values are written out here, never read from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_md_mde_afo_records.py -q
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from requests.structures import CaseInsensitiveDict

from operations import base as B
from operations import md_mde_afo_enforcement as E
from operations import md_mde_afo_inspections as I
from operations.record_schema import check_records

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-26T07:41:00Z"
LATER = "2027-01-02T07:41:00Z"
UPDATED = 1798017128            # 2026-12-23T09:12:08Z
DOC = "https://mdedataviewer.mde.state.md.us/OpenDataDocuments?ID={}"


def insp(site="90001", report="7700001", day="2026-11-07T10:30:00.000", reason="Routine Scheduled",
         condition="Satisfactory/Compliance", status="Active", actions="Keep the example records current.",
         assist="N", kind="Animal Feeding Operations (AFO)"):
    return {"site_id": site, "inspection_type": kind, "inspection_date": day, "inspection_reason": reason,
            "site_status": status, "site_condition": condition, "recommended_actions": actions,
            "document": DOC.format(report) if report else "", "compliance_assist_": assist}


def action(site="90001", kind="Notice of Violation (Penalty Settlement ID)", number="NOV-LMA-26-AF-901",
           issued="2026-03-02", closed="", reason="", document="", penalty_type="", penalty="Administrative Penalty"):
    return {"site_id": site, "enforcement_action": kind, "enforcement_action_no": number,
            "enforcement_action_issued": issued, "case_closed": closed, "reason": reason, "document": document,
            "penalty_type": penalty_type, "penalty_amount": penalty}


INSPECTIONS = [
    insp(),
    insp(report="7700002", day="2026-10-01T09:00:00.000", reason="Complaint", condition="Noncompliance", assist="Y"),
    insp(report="7700003", day="2026-10-01T13:00:00.000", reason="Follow-up (Non-Compliance)",
         condition="Corrective Actions Required"),
    insp(site="90002", report="7700004", condition="Compliance Assistance Rendered"),
    insp(site="90002", report="7700005", condition="Additional Investigation Required"),
    insp(site="90003", report="7700006", condition=""),
    insp(site="90003", report="", day="2022-03-15T10:00:00.000", reason="Follow-up (Non-Compliance)",
         condition="Noncompliance"),                                          # no link: the published fields
    insp(site="90004", report="7700007", day="", status="Active - No work today"),
    insp(site="90004", report="7700008", day="2026-13-40T10:00:00.000"),      # no date as written
    insp(site="12", report="7700009"),                                       # site number outside its pattern
]
ACTIONS = [
    action(),
    action(kind="Site Complaint", number="SC-O-26-AF-0901", issued="2026-05-01", closed="2026-05-20", penalty=""),
    action(site="90002", kind="Site Complaint", number="SC-O-25-AF-0902", issued="2025-01-24", closed="2025-01-24",
           penalty=""),
    action(site="90002", kind="Site Complaint", number="SC-O-25-AF-0902", issued="2025-01-24", closed="2025-01-24",
           penalty="", penalty_type="Animal Feeding Operations (AFO)"),      # the same action, one cell filled
    action(site="90003", kind="Site Complaint", number="", issued="2025-09-01", penalty=""),
    action(site="90004", kind="Notice of Violation", number="NOV-LMA-24-905", issued="2024-11-12", closed="pending",
           penalty=""),
]


def csv_body(rows: list[dict], columns) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([r[c] for c in columns])
    return buf.getvalue().encode()


def response(url: str, body: bytes, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
    return r


class Socrata:
    """opendata.maryland.gov for one data set: its description, its count and its CSV, each request recorded."""

    def __init__(self, mod, rows, updated=UPDATED, count=None, status=200):
        self.mod, self.rows, self.updated, self.count, self.status = mod, list(rows), updated, count, status
        self.seen = []

    def __call__(self, url, **kw):
        u = urlsplit(url)
        assert u.netloc == "opendata.maryland.gov", "only the data set's own host is asked"
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == f"/api/views/{self.mod.DATASET}.json":
            self.seen.append("description")
            body = json.dumps({"id": self.mod.DATASET, "rowsUpdatedAt": self.updated}).encode()
        elif u.path == f"/resource/{self.mod.DATASET}.json" and q == {"$select": "count(*)"}:
            self.seen.append("count")
            body = json.dumps([{"count": str(self.count if self.count is not None else len(self.rows))}]).encode()
        elif u.path == f"/resource/{self.mod.DATASET}.csv":
            self.seen.append("rows")
            assert q == {"$select": ",".join(self.mod.COLUMNS), "$limit": "10000", "$order": ":id"}
            body = csv_body(self.rows, self.mod.COLUMNS)
        else:
            raise AssertionError("an address the reader never asks")
        return response(url, body, self.status)


def run(mod, state: Path, host, at=AT) -> dict:
    ctx = B.Context(source_id=mod.SOURCE_ID, read_at=at, meter=B.Meter(mod.MAX_REQUESTS), get=host,
                    sleep=lambda s: None)
    return B.run_records(mod, ctx, state)


def recs(mod, state: Path) -> dict:
    doc = json.loads((state / f"{mod.SOURCE_ID}.json").read_text())
    return {r["record_id"].split(":", 1)[1]: r for r in doc["records"]}


@pytest.fixture
def inspections(tmp_path):
    h = Socrata(I, INSPECTIONS)
    entry = run(I, tmp_path / "ops", h)
    return {"entry": entry, "recs": recs(I, tmp_path / "ops"), "host": h, "state": tmp_path / "ops"}


@pytest.fixture
def actions(tmp_path):
    h = Socrata(E, ACTIONS)
    entry = run(E, tmp_path / "ops", h)
    return {"entry": entry, "recs": recs(E, tmp_path / "ops"), "host": h, "state": tmp_path / "ops"}


# ------------------------------------------------------------------ the read: description, count, the whole file

@pytest.mark.parametrize("mod, rows", [(I, INSPECTIONS), (E, ACTIONS)])
def test_a_run_reads_the_description_then_the_count_and_the_whole_file(tmp_path, mod, rows):
    h = Socrata(mod, rows)
    e = run(mod, tmp_path, h)
    assert h.seen == ["description", "count", "rows"] and e["failure"] is None
    assert e["last_run"]["outcome"] == "accepted" and e["last_run"]["requests"] == 3
    assert e["last_run"]["rows_read"] == len(rows) == e["last_run"]["stated_count"]
    assert e["last_good"]["source_updated"] == "2026-12-23T09:12:08Z"


@pytest.mark.parametrize("mod, rows", [(I, INSPECTIONS), (E, ACTIONS)])
def test_an_unchanged_data_set_is_not_read_again_and_a_changed_one_is(tmp_path, mod, rows):
    h = Socrata(mod, rows)
    run(mod, tmp_path, h)
    e = run(mod, tmp_path, h, "2026-12-29T07:41:00Z")
    assert h.seen[3:] == ["description"] and e["last_run"]["outcome"] == "unchanged"
    h.updated += 3600
    e = run(mod, tmp_path, h, LATER)
    assert h.seen[4:] == ["description", "count", "rows"] and e["last_run"]["outcome"] == "accepted"


@pytest.mark.parametrize("mod, rows", [(I, INSPECTIONS), (E, ACTIONS)])
def test_rows_that_differ_from_the_count_fail_the_read_and_keep_the_last_good_one(tmp_path, mod, rows):
    run(mod, tmp_path, Socrata(mod, rows))
    before = recs(mod, tmp_path)
    e = run(mod, tmp_path, Socrata(mod, rows, updated=UPDATED + 60, count=len(rows) + 1), LATER)
    assert e["last_run"]["outcome"] == "failed" and e["failure"]["kind"] == "count_mismatch"
    assert recs(mod, tmp_path) == before
    e = run(mod, tmp_path, Socrata(mod, rows, updated=UPDATED + 120, count=0), LATER)
    assert e["failure"]["kind"] == "malformed" and recs(mod, tmp_path) == before


@pytest.mark.parametrize("mod, rows", [(I, INSPECTIONS), (E, ACTIONS)])
def test_a_short_read_is_held_and_the_last_good_read_kept(tmp_path, mod, rows):
    first = run(mod, tmp_path, Socrata(mod, rows))
    e = run(mod, tmp_path, Socrata(mod, rows[:len(rows) // 2], updated=UPDATED + 60), LATER)
    assert e["last_run"]["outcome"] == "held" and e["last_good"]["count"] == first["last_good"]["count"]


@pytest.mark.parametrize("mod, rows", [(I, INSPECTIONS), (E, ACTIONS)])
def test_a_refusal_or_a_missing_column_fails_the_read(tmp_path, mod, rows):
    e = run(mod, tmp_path, Socrata(mod, rows, status=403))
    assert e["failure"]["kind"] == "refused" and e["last_good"] is None
    cut = [{k: v for k, v in r.items() if k != mod.COLUMNS[-1]} for r in rows]

    class Cut(Socrata):
        def __call__(self, url, **kw):
            if "/resource/" in url and url.split("?")[0].endswith(".csv"):
                self.seen.append("rows")
                return response(url, csv_body(cut, mod.COLUMNS[:-1]))
            return super().__call__(url, **kw)
    e = run(mod, tmp_path / "b", Cut(mod, rows))
    assert e["failure"]["kind"] == "columns"


# ------------------------------------------------------------------ inspections

def test_an_inspection_is_keyed_by_its_report_id(inspections):
    r = inspections["recs"]
    assert r["7700001"] == {
        "record_id": f"{I.SOURCE_ID}:7700001", "source_id": I.SOURCE_ID, "state": "MD", "number": "90001",
        "kind": "inspection", "kind_as_written": "Animal Feeding Operations (AFO)",
        "reason_as_written": "Routine Scheduled", "date": "2026-11-07", "date_kind": "inspection",
        "outcome_as_written": "Satisfactory/Compliance", "site_status_as_written": "Active",
        "same_act_event_ids": ["md-mde-afo-inspections-farm:7700001"],
        "recommended_actions_as_written": "Keep the example records current.",
        "compliance_assistance_as_written": "N", "report_url_as_written": DOC.format("7700001"),
        "record_url": "https://opendata.maryland.gov/d/jtnq-pm89", "source_updated_at": "2026-12-23T09:12:08Z",
        "retrieved_at": AT}
    check_records(list(r.values()), I.SOURCE_ID)


def test_two_inspections_of_one_site_on_one_day_are_two_records(inspections):
    r = inspections["recs"]
    assert r["7700002"]["date"] == r["7700003"]["date"] == "2026-10-01"
    assert (r["7700002"]["reason_as_written"], r["7700003"]["reason_as_written"]) == \
        ("Complaint", "Follow-up (Non-Compliance)")


def test_an_inspection_with_no_report_link_is_keyed_by_its_site_date_and_reason(inspections):
    r = inspections["recs"]
    k = "90003_20220315_Follow.up.Non.Compliance"
    assert k in r and r[k]["number"] == "90003" and r[k]["date"] == "2022-03-15"
    assert "same_act_event_ids" not in r[k] and "report_url_as_written" not in r[k]
    assert inspections["entry"]["notes"][I.NO_LINK] == 1
    assert I.key_of(insp(site="90005", report="", day="", reason="")) == "90005__"


def test_every_site_condition_is_written_alike(inspections):
    r = inspections["recs"]
    by = {r[k]["outcome_as_written"]: r[k] for k in ("7700001", "7700002", "7700003", "7700004", "7700005")}
    assert sorted(by) == ["Additional Investigation Required", "Compliance Assistance Rendered",
                          "Corrective Actions Required", "Noncompliance", "Satisfactory/Compliance"]
    # every value in the same field with the same fields beside it: none is marked or left out
    shapes = {tuple(sorted(rec)) for rec in by.values()}
    assert len(shapes) == 1 and all(rec["kind"] == "inspection" for rec in by.values())
    assert "outcome_as_written" not in r["7700006"]


def test_an_inspection_date_is_its_day_and_the_clock_time_is_not_kept(inspections):
    r = inspections["recs"]
    assert r["7700001"]["date"] == "2026-11-07" and "10:30" not in json.dumps(r["7700001"])
    assert "date" not in r["7700007"] and "date_as_written" not in r["7700007"]
    assert (r["7700008"]["date_as_written"], r["7700008"]["date_kind"]) == ("2026-13-40T10:00:00.000", "inspection")


def test_a_site_number_outside_its_pattern_is_left_out_and_counted(inspections):
    assert "7700009" not in inspections["recs"]
    assert inspections["entry"]["dropped"] == {I.KEY_OUTSIDE: 1}
    assert "12" not in B.records_log_line(inspections["entry"]).split("; ", 1)[1].replace("2026-12", "")


def test_the_report_link_is_never_opened(inspections):
    # the host asserts that only the data set's own host is asked: three requests, none to the report links
    assert inspections["host"].seen == ["description", "count", "rows"]


def test_rows_of_one_report_id_alike_are_one_record_and_rows_that_disagree_are_withheld(tmp_path):
    rows = [insp(), insp(), insp(report="7700002", condition="Noncompliance"),
            insp(report="7700002", condition="Satisfactory/Compliance"), insp(report="7700003", actions=""),
            insp(report="7700003")]
    e = run(I, tmp_path, Socrata(I, rows))
    r = recs(I, tmp_path)
    assert sorted(r) == ["7700001", "7700003"]
    assert r["7700003"]["recommended_actions_as_written"] == "Keep the example records current."
    assert e["withheld_keys"] == [f"{I.SOURCE_ID}:7700002"]
    assert e["notes"][I.DUPLICATES] == 1 and e["notes"][I.FILLED] == 1 and e["dropped"][I.WITHHELD] == 1


# ------------------------------------------------------------------ enforcement actions

def test_an_action_is_keyed_by_its_number(actions):
    r = actions["recs"]
    assert r["NOV-LMA-26-AF-901"] == {
        "record_id": f"{E.SOURCE_ID}:NOV-LMA-26-AF-901", "source_id": E.SOURCE_ID, "state": "MD", "number": "90001",
        "kind": "state_action", "kind_as_written": "Notice of Violation (Penalty Settlement ID)", "date": "2026-03-02",
        "date_kind": "issued", "penalty_amount_as_written": "Administrative Penalty",
        "record_url": "https://opendata.maryland.gov/d/cjxm-kk5w", "source_updated_at": "2026-12-23T09:12:08Z",
        "retrieved_at": AT}
    check_records(list(r.values()), E.SOURCE_ID)


def test_a_site_complaint_is_mdes_enforcement_action_never_marked_a_complaint(actions):
    r = actions["recs"]
    sc = r["SC-O-26-AF-0901"]
    assert sc["kind"] == "state_action" and sc["kind_as_written"] == "Site Complaint"
    assert sc["closed_date"] == "2026-05-20"
    # no field but MDE's own type holds the word, and the record has the fields a notice of violation has
    assert [k for k, v in sc.items() if "omplaint" in str(v) or "omplaint" in k] == ["kind_as_written"]
    assert set(sc) - {"closed_date"} == set(r["NOV-LMA-26-AF-901"]) - {"penalty_amount_as_written"}


def test_the_penalty_amount_column_is_kept_as_written_and_never_read_as_an_amount(actions):
    r = actions["recs"]
    assert r["NOV-LMA-26-AF-901"]["penalty_amount_as_written"] == "Administrative Penalty"
    assert not any(k in rec for rec in r.values() for k in ("amount_assessed", "amount_basis"))


def test_rows_of_one_action_number_that_differ_only_in_a_blank_are_one_record(actions):
    r = actions["recs"]
    assert r["SC-O-25-AF-0902"]["penalty_type_as_written"] == "Animal Feeding Operations (AFO)"
    assert actions["entry"]["notes"][I.FILLED] == 1 and actions["entry"]["last_good"]["count"] == 5


def test_an_action_with_no_number_is_keyed_by_its_site_date_and_type(actions):
    r = actions["recs"]
    assert "90003_20250901_Site.Complaint" in r
    assert actions["entry"]["notes"][E.NO_NUMBER] == 1
    assert E.key_of(action(number="NOV 26/1", issued="")) == "90001__Notice.of.Violation.Penalty.Settlement.ID"


def test_a_case_closed_that_is_no_date_is_kept_as_written(actions):
    r = actions["recs"]
    assert r["NOV-LMA-24-905"]["closed_date_as_written"] == "pending" and "closed_date" not in r["NOV-LMA-24-905"]


def test_the_complaints_data_set_is_not_read():
    for mod in (I, E):
        text = (ROOT / "pipeline" / "operations" / f"{mod.__name__.rsplit('.', 1)[1]}.py").read_text()
        assert "8shx-3frb" not in text.split('"""', 2)[2]


@pytest.mark.parametrize("mod", [I, E])
def test_the_source_file_declares_the_site_number_tie_on_the_maryland_lists_own_key(mod):
    import yaml
    d = yaml.safe_load((ROOT / "data" / "sources" / f"{mod.SOURCE_ID}.yaml").read_text())
    assert d["role"] == "operation_records" and d["states"] == ["MD"]
    assert d["operation_tie"] == {"fields": ["number"], "list_key": "source_key", "sources": ["md-mde-afo"],
                                  "number_name": "MDE site number", "never": []}
