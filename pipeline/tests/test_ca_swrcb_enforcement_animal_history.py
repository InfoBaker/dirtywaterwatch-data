"""The California Water Boards' enforcement actions at animal facilities as inspection and enforcement records
(operations/ca_swrcb_enforcement_animal_history.py), on invented rows served the way data.ca.gov answers the release
reader's requests (its resource_show, count(*) and pages). Every name, place and number is invented. Expected values are
written out here, never read from the reader's own tables.
Run from pipeline/: python -m pytest tests/test_ca_swrcb_enforcement_animal_history.py -q
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
import requests

from ingest import ca_swrcb_enforcement_animal as CA
from operations import base as B
from operations import ca_swrcb_enforcement_animal_history as M
from operations.record_schema import check_records

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-26T07:41:00Z"
LATER = "2027-01-02T07:41:00Z"
MODIFIED = "2026-12-24T10:00:00.123456"
ID = f"{M.SOURCE_ID}:"
NAN = float("nan")


def row(eid, wdid="5S99NC00001", kind="Notice of Violation", day="12/03/2026", status="Active", amount=NAN,
        title="Example enforcement title", description="Example description of the action.", agency="NaN"):
    """An invented row with every column the release reader reads, its blanks as the data set serves them."""
    r = {c: "NaN" for c in CA.COLUMNS}
    r.update({CA.EID: str(eid), "WDID": wdid, "ENFORCEMENT ACTION TYPE": kind, CA.DATE: day,
              "ENF ACTION STATUS": status,
              "TOTAL ASSESSMENT AMOUNT": amount, "TITLE": title, "DESCRIPTION": description,
              "AGENCY ISSUING ENF": agency, "PROGRAM": "ANIWSTCOWS", "FACILITY ID": 900001,
              "FACILITY NAME": "Example Dairy", "PLACE ADDRESS": "100 Example Road"})
    return r


ROWS = [
    row(900101),
    row(900102, kind="Admin Civil Liability", day="04/16/2025", status="Historical", amount=3520.0,
        description="Example liability<CR>Second line as written."),
    row(900103, kind="Staff Enforcement Letter", day="01/05/2010", status="Withdrawn"),
    row(900104, kind="Notice of Violation", day="02/02/2011", status="Superceded", amount=0),
    row(900105, wdid="NaN"),                                     # no WDID: no record
    row(900106, day="NaN", description="NaN"),                   # no date, no description
    row(900107, day="13/45/2019"),                               # unreadable
    row(900108, day="12/30/2026"),                               # after the table's own date
    row(900109, kind="Third Party Action", agency="US EPA Region IX", amount=12500.5),
    row(900110, wdid="5S99NC00002 ", day="10/06/1972", kind="Waste Discharge Requirements", status="Historical"),
]


class Resp:
    def __init__(self, body: bytes, status=200):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, {}, False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """data.ca.gov's answers to the release reader's requests, each one recorded."""

    def __init__(self, monkeypatch, rows=None, modified=MODIFIED, count=None, fail=None, truncated=False, status=200):
        self.rows = list(ROWS if rows is None else rows)
        self.modified, self.count, self.fail, self.truncated, self.status, self.seen = \
            modified, count, fail, truncated, status, []

        def get(url, *, params=None, **kw):
            # the release reader's own request: its transport call with its source id and the run's budget
            assert kw.get("stream") is True and kw.get("allow_redirects") is False
            assert kw.get("source_id") == CA.SOURCE_ID and isinstance(kw.get("request_budget"), B.Meter)
            sql = (params or {}).get("sql", "")
            what = "resource" if url == CA.RESOURCE_URL else "count" if "count(*)" in sql else "page"
            if what != "resource":
                assert url == CA.SQL_URL and CA.SQL_WHERE in sql
            self.seen.append(what)
            if self.fail == what:
                raise requests.ConnectionError("Max retries exceeded with url: /api?sql=secret (Caused by x)")
            if self.status != 200:
                return Resp(b"{}", self.status)
            if what == "resource":
                return Resp(json.dumps({"success": True, "result": {"metadata_modified": self.modified}}).encode())
            if what == "count":
                n = self.count if self.count is not None else len(self.rows)
                return Resp(json.dumps({"success": True, "result": {"records": [{"n": n}]}}).encode())
            offset = int(sql.rsplit("OFFSET", 1)[1])
            result = {"records": self.rows[offset:offset + CA.PAGE]}
            if self.truncated:
                result["records_truncated"] = True
            return Resp(json.dumps({"success": True, "result": result}).encode())
        monkeypatch.setattr(CA, "http_get", get)
        monkeypatch.setattr(CA, "PAUSE_S", 0)


def run(state: Path, at=AT) -> dict:
    ctx = B.Context(source_id=M.SOURCE_ID, read_at=at, meter=B.Meter(M.MAX_REQUESTS), sleep=lambda s: None)
    return B.run_records(M, ctx, state)


def recs(state: Path) -> dict:
    doc = json.loads((state / f"{M.SOURCE_ID}.json").read_text())
    return {r["record_id"][len(ID):]: r for r in doc["records"]}


@pytest.fixture
def first(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    entry = run(tmp_path / "ops")
    return {"entry": entry, "recs": recs(tmp_path / "ops"), "host": h, "state": tmp_path / "ops"}


# ------------------------------------------------------------------ the requests: the release reader's, imported

def test_the_requests_are_the_release_readers_own_code_and_constants():
    assert M.RESOURCE == CA.RESOURCE and M.MAX_REQUESTS == CA.MAX_REQUESTS and M.RUN_LIMIT_S == CA.RUN_WALL_S
    text = (ROOT / "pipeline" / "operations" / "ca_swrcb_enforcement_animal_history.py").read_text()
    text = text.split('"""', 2)[2]                  # the code, past the module's description
    assert "CA.read_table(" in text and "CA.get_json(" in text and "CA.metadata_modified(" in text
    assert "datastore_search_sql" not in text and "http_get" not in text


def test_a_run_reads_the_resource_then_the_count_and_the_pages(first):
    assert first["host"].seen == ["resource", "count", "page"]
    e = first["entry"]
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and e["last_run"]["requests"] == 3
    assert e["last_run"]["rows_read"] == 10 and e["last_run"]["stated_count"] == 10 and e["last_good"]["count"] == 9


def test_the_pages_follow_the_count(tmp_path, monkeypatch):
    monkeypatch.setattr(CA, "PAGE", 3)
    h = Host(monkeypatch)
    e = run(tmp_path)
    assert h.seen == ["resource", "count", "page", "page", "page", "page"] and e["last_good"]["count"] == 9


def test_an_unchanged_table_is_not_read_again_and_a_changed_one_is(first, monkeypatch):
    h = first["host"]
    e = run(first["state"], "2026-12-29T07:41:00Z")
    assert h.seen[3:] == ["resource"] and e["last_run"]["outcome"] == "unchanged"
    h.modified = "2026-12-30T08:00:00.5"
    e = run(first["state"], LATER)
    assert h.seen[4:] == ["resource", "count", "page"] and e["last_run"]["outcome"] == "accepted"
    assert e["last_good"]["source_updated"] == "2026-12-30T08:00:00Z"


@pytest.mark.parametrize("change, kind", [
    ({"count": 11}, "count_mismatch"),
    ({"truncated": True}, "page_short"),
    ({"count": CA.MAX_ROWS + 1}, "count_mismatch"),
    ({"fail": "page"}, None),
    ({"status": 403}, "refused"),
])
def test_a_refused_read_keeps_the_last_good_read(first, monkeypatch, change, kind):
    before = recs(first["state"])
    Host(monkeypatch, modified="2026-12-30T08:00:00", **change)
    e = run(first["state"], LATER)
    assert e["last_run"]["outcome"] == "failed" and e["failure"]["kind"] in B.FAILURE_KINDS
    if kind:
        assert e["failure"]["kind"] == kind
    assert "http" not in e["failure"]["text"] and "sql" not in e["failure"]["text"]
    assert recs(first["state"]) == before and e["last_good"]["count"] == 9


def test_a_short_read_is_held_and_the_last_good_read_kept(first, monkeypatch):
    Host(monkeypatch, rows=ROWS[:8], modified="2026-12-30T08:00:00")
    e = run(first["state"], LATER)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] == 7 and e["last_good"]["count"] == 9


def test_a_second_request_fails_with_the_budget_when_none_is_left(tmp_path, monkeypatch):
    Host(monkeypatch)
    ctx = B.Context(source_id=M.SOURCE_ID, read_at=AT, meter=B.Meter(1), sleep=lambda s: None)
    e = B.run_records(M, ctx, tmp_path)
    assert e["failure"]["kind"] == "budget" and e["last_good"] is None


# ------------------------------------------------------------------ the records

def test_one_record_per_eid_with_the_wdid_as_its_number(first):
    r = first["recs"]
    assert sorted(r) == ["900101", "900102", "900103", "900104", "900106", "900107", "900108", "900109", "900110"]
    assert r["900101"] == {
        "record_id": f"{ID}900101", "source_id": M.SOURCE_ID, "state": "CA", "number": "5S99NC00001",
        "kind": "state_action", "kind_as_written": "Notice of Violation", "date": "2026-12-03",
        "date_kind": "effective", "status_as_written": "Active",
        "same_act_event_ids": ["ca-swrcb-enforcement-animal:900101"], "title_as_written": "Example enforcement title",
        "description_as_written": "Example description of the action.",
        "record_url": CA.row_url("900101"), "source_updated_at": "2026-12-24T10:00:00Z", "retrieved_at": AT}
    assert r["900110"]["number"] == "5S99NC00002" and r["900110"]["date"] == "1972-10-06"
    check_records(list(r.values()), M.SOURCE_ID)


def test_an_action_with_no_wdid_makes_no_record_and_is_counted(first):
    assert "900105" not in first["recs"]
    assert first["entry"]["dropped"] == {M.NO_NUMBER: 1}


def test_a_withdrawn_or_superseded_action_is_a_record_with_the_boards_status_as_written(first):
    r = first["recs"]
    assert r["900103"]["status_as_written"] == "Withdrawn" and r["900103"]["kind"] == "state_action"
    assert r["900104"]["status_as_written"] == "Superceded"
    # nothing else of the record says it is withdrawn: the same fields as an active action's
    keys = set(r["900101"]) - {"amount_assessed", "amount_basis"}
    assert set(r["900103"]) == keys


def test_the_total_assessment_is_the_amount_assessed_with_its_basis(first):
    r = first["recs"]
    assert (r["900102"]["amount_assessed"], r["900102"]["amount_basis"]) == (3520, "total_assessment")
    assert r["900109"]["amount_assessed"] == 12500.5
    assert "amount_assessed" not in r["900104"] and "amount_assessed" not in r["900101"]     # 0 and blank
    assert first["entry"]["notes"][M.ZERO_AMOUNTS] == 1
    assert not any("paid" in k for rec in r.values() for k in rec)


def test_dates_blank_unreadable_and_after_the_tables_own_date(first):
    r = first["recs"]
    assert "date" not in r["900106"] and "date_as_written" not in r["900106"] and "date_kind" not in r["900106"]
    assert (r["900107"]["date_as_written"], r["900107"]["date_kind"]) == ("13/45/2019", "effective")
    assert r["900108"]["date_as_written"] == "12/30/2026" and "date" not in r["900108"]
    assert first["entry"]["notes"][M.NO_DATE] == 1 and first["entry"]["notes"][M.DATE_AS_WRITTEN] == 2


def test_title_and_description_as_written_and_the_agency_where_the_row_names_one(first):
    r = first["recs"]
    assert r["900102"]["description_as_written"] == "Example liability<CR>Second line as written."
    assert "description_as_written" not in r["900106"]
    assert r["900109"]["agency_as_written"] == "US EPA Region IX" and "agency" not in r["900109"]
    assert "agency_as_written" not in r["900101"]


def test_no_name_or_address_of_the_row_is_in_a_record(first):
    text = json.dumps(list(first["recs"].values()))
    assert "Example Dairy" not in text and "Example Road" not in text and "900001" not in text


def test_the_log_line_names_counts_and_fixed_words(first):
    line = B.records_log_line(first["entry"])
    assert line.startswith(f"{M.SOURCE_ID}: accepted; archives read {CA.RESOURCE}; rows read 10, records 9 "
                           "(state_action 9); dropped actions with no WDID")
    assert "Example" not in line


def test_the_utc_time_of_ckans_metadata_modified():
    assert M.utc("2026-12-24T10:00:00.123456") == "2026-12-24T10:00:00Z" and M.utc("2026-12-24T10:00:00") == \
        "2026-12-24T10:00:00Z"
    assert M.utc("yesterday") is None and M.utc(None) is None


def test_an_amount_that_is_no_number_is_left_out_and_counted():
    notes = {}
    assert M.amount_of("about 5000", notes) is None and M.amount_of(-5.0, notes) is None
    assert M.amount_of(math.inf, notes) is None and notes == {M.NOT_AMOUNTS: 3}
    assert M.amount_of("2500", notes) == 2500 and M.amount_of(NAN, notes) is None


def test_the_source_file_declares_the_wdid_tie_on_the_california_list():
    import yaml
    d = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text())
    assert d["role"] == "operation_records" and d["states"] == ["CA"]
    assert d["operation_tie"] == {"fields": ["number"], "list_key": "ca_wdid", "sources": ["ca-ciwqs-cafo"],
                                  "number_name": "WDID", "never": []}


def test_an_action_another_agency_issued_carries_that_agency_for_the_row_to_print(first):
    # the table holds actions EPA issued ("US EPA Region IX" on 12 of Dec. 24, 2026, 11 with a WDID): each is a
    # state_action of the table, as written, with agency_as_written set and no agency flag, and the published record
    # keeps the agency so a row prints it as the issuer, never the Water Boards' name
    from export.operation_records import ORDER, PUBLIC_DROP
    r = first["recs"]["900109"]
    assert (r["kind"], r["kind_as_written"], r["agency_as_written"]) == ("state_action", "Third Party Action",
                                                                         "US EPA Region IX")
    assert "agency" not in r
    assert "agency_as_written" in ORDER and "agency_as_written" not in PUBLIC_DROP
    issued = [k for k, v in first["recs"].items() if v.get("agency_as_written")]
    assert issued == ["900109"]
    text = " ".join(line.lstrip("# ") for line in (ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
                    .splitlines())
    assert "a row that shows the record must print that agency (agency_as_written) as the issuer" in text
