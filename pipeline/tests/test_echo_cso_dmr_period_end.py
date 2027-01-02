"""echo_cso_dmr_monthly and a MonitoringPeriodEndDate in another form than dd-Mon-yy: the row is counted for its
request, the request fails with the count and none of its rows is used, the run is not ok and keeps the previous
records, and meta.last_odd_period_end keeps the most recent run that met such rows, carried forward by later runs.
No host is asked: fetch is replaced by canned answers.
Run from pipeline/: python -m pytest tests/test_echo_cso_dmr_period_end.py -q
"""
from __future__ import annotations

import json

import pytest

import common
from ingest import echo_cso_dmr_monthly as dmr

PREV = {"source_id": dmr.SOURCE_ID, "fetched_at": "2026-11-07T00:00:00Z", "ok": True, "error": None,
        "last_ok_at": "2026-11-07T00:00:00Z", "meta": {"m": 1}, "count": 1, "records": [{"event_id": "prev:1"}]}
ODD_REQ = "MA0101630:51484"
TEXT = "failed (1 rows with a period end in another form)"
T1, T2, T3 = "2027-01-01T10:00:00Z", "2027-01-01T11:00:00Z", "2027-01-01T12:00:00Z"


def row(pend, value="2"):
    return {"MonitoringPeriodEndDate": pend, "DMRValueNmbr": value, "DMRUnitDesc": "occur/mo",
            "StatisticalBaseDesc": "MO TOTAL", "ValueReceivedDate": "10-DEC-26", "LimitSetScheduleId": "1"}


def answer(rows):
    return {"Message": "Success", "CWPName": "EXAMPLE WPCF",
            "PermFeatures": [{"PermFeatureNmbr": "001",
                              "Parameters": [{"MonitoringLocationDesc": "Effluent Gross", "ParameterDesc": "P",
                                              "DischargeMonitoringReports": rows}]}]}


def usual():
    return [row("31-OCT-26"), row("30-NOV-26", "3")]


class Env:
    def __init__(self, path):
        self.path, self.answers, self.down, self.clock = path, {}, False, T1


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(dmr.time, "sleep", lambda s: None)
    e = Env(tmp_path / f"{dmr.SOURCE_ID}.json")
    e.path.write_text(json.dumps(PREV))
    monkeypatch.setattr(common, "now_iso", lambda: e.clock)
    monkeypatch.setattr(dmr, "now_iso", lambda: e.clock)

    def fetch(permit, code, since, budget=None):
        if e.down:
            return None, "failed (HTTPError: 503)"
        return answer(e.answers.get(f"{permit}:{code}", usual())), "live"
    monkeypatch.setattr(dmr, "fetch", fetch)
    return e


def run(env, capsys):
    code = dmr.main([])
    err = capsys.readouterr().err
    return code, json.loads(env.path.read_text()), err


@pytest.mark.parametrize("odd, kept", [
    ("2026-11-30", "2026-11-30"),
    ("\x00\x07é" + "A" * 57, "???" + "A" * 37),
])
def test_a_period_end_in_another_form_fails_its_request_and_keeps_the_previous_records(env, capsys, odd, kept):
    env.answers[ODD_REQ] = usual() + [row(odd)]
    code, doc, err = run(env, capsys)
    assert code == 1
    assert doc["ok"] is False and doc["records"] == PREV["records"] and doc["last_ok_at"] == PREV["last_ok_at"]
    fetch_log = doc["meta"]["fetch"]
    assert fetch_log[ODD_REQ] == TEXT
    assert {k: v for k, v in fetch_log.items() if k != ODD_REQ} == {
        f"{p}:{c}": "live" for p in dmr.PERMITS for c in dmr.PARAMS if f"{p}:{c}" != ODD_REQ}
    assert doc["meta"]["last_odd_period_end"] == {"request": ODD_REQ, "rows": 1, "first": kept, "seen_at": T1}
    assert doc["fetched_at"] == T1
    assert len(kept) <= 40 and all(" " <= c <= "~" for c in kept)
    assert f"run not ok (requests failed: {ODD_REQ} {TEXT})" in err
    assert odd not in err and kept not in err and kept not in doc["error"] and odd[:10] not in err


@pytest.mark.parametrize("odd, kept", [(0, "0"), (False, "False"), ([], "[]")])
def test_a_zero_false_or_empty_list_is_a_period_end_in_another_form(env, capsys, odd, kept):
    env.answers[ODD_REQ] = usual() + [row(odd)]
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["ok"] is False and doc["records"] == PREV["records"]
    assert doc["meta"]["fetch"][ODD_REQ] == TEXT
    assert doc["meta"]["last_odd_period_end"] == {"request": ODD_REQ, "rows": 1, "first": kept, "seen_at": T1}


def test_the_rows_are_counted_over_the_run_and_the_first_value_is_kept(env, capsys):
    env.answers["MA0101613:81381"] = usual() + [row(20261130)]
    env.answers[ODD_REQ] = [row("Nov 2026"), row("30-NOV-2026x"), row("31-OCT-26")]
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["records"] == PREV["records"]
    assert doc["meta"]["fetch"]["MA0101613:81381"] == TEXT
    assert doc["meta"]["fetch"][ODD_REQ] == "failed (2 rows with a period end in another form)"
    assert doc["meta"]["last_odd_period_end"] == {"request": "MA0101613:81381", "rows": 3, "first": "20261130",
                                                  "seen_at": T1}
    assert "Traceback" not in err


def test_a_first_run_writes_nothing_from_a_request_with_such_a_row(env, capsys):
    env.path.unlink()
    env.answers = {f"{p}:{c}": [] for p in dmr.PERMITS for c in dmr.PARAMS}
    env.answers[ODD_REQ] = [row("31-OCT-26"), row("2026-11-30")]
    env.answers["MA0101613:51484"] = [row("30-NOV-26", "3")]
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["ok"] is False
    assert [r["source_record_id"] for r in doc["records"]] == ["MA0101613:001:2026-11"]
    assert not any(r["npdes_permit"] == "MA0101630" for r in doc["records"])
    assert "MA0101630|001" not in doc["meta"]["latest_month_by_outfall"]
    assert doc["meta"]["last_odd_period_end"]["request"] == ODD_REQ


def test_every_request_with_such_a_row_keeps_the_records_and_the_value(env, capsys):
    for p in dmr.PERMITS:
        for c in dmr.PARAMS:
            env.answers[f"{p}:{c}"] = usual() + [row("11/30/2026")]
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["ok"] is False and doc["records"] == PREV["records"]
    assert doc["meta"]["last_odd_period_end"] == {"request": "MA0101613:51484", "rows": 9, "first": "11/30/2026",
                                                  "seen_at": T1}
    assert "all requests failed; the previous records are kept" in err and "11/30/2026" not in err
    assert "11/30/2026" not in doc["error"]
    # a later run where every request fails by HTTP carries it forward
    env.answers, env.down, env.clock = {}, True, T2
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["records"] == PREV["records"]
    assert doc["meta"]["last_odd_period_end"]["seen_at"] == T1


def test_the_value_outlives_the_next_good_run_and_a_later_odd_run_replaces_it(env, capsys):
    env.answers[ODD_REQ] = usual() + [row("2026-11-30")]
    assert run(env, capsys)[0] == 1
    first = {"request": ODD_REQ, "rows": 1, "first": "2026-11-30", "seen_at": T1}
    env.answers, env.clock = {}, T2
    code, doc, err = run(env, capsys)
    assert code == 0 and doc["ok"] is True and doc["fetched_at"] == T2
    assert doc["count"] == 2 * len(dmr.PERMITS) and doc["records"] != PREV["records"]
    assert doc["meta"]["last_odd_period_end"] == first
    assert "2026-11-30" not in err
    env.answers, env.clock = {"MA0101508:82220": usual() + [row("30.11.26"), row("30.11.26")]}, T3
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["count"] == 2 * len(dmr.PERMITS)          # the good run's records are kept
    assert doc["meta"]["last_odd_period_end"] == {"request": "MA0101508:82220", "rows": 2, "first": "30.11.26",
                                                  "seen_at": T3}


def test_the_value_outlives_a_run_that_fails_by_http(env, capsys):
    env.answers[ODD_REQ] = usual() + [row("2026-11-30")]
    assert run(env, capsys)[0] == 1
    env.answers, env.down, env.clock = {}, True, T2
    code, doc, err = run(env, capsys)
    assert code == 1 and doc["ok"] is False and doc["records"] == PREV["records"]
    assert "all requests failed" in err
    assert doc["meta"]["last_odd_period_end"] == {"request": ODD_REQ, "rows": 1, "first": "2026-11-30",
                                                  "seen_at": T1}


def test_every_answer_in_the_usual_form_writes_the_records(env, capsys):
    code, doc, err = run(env, capsys)
    assert code == 0 and doc["ok"] is True
    assert "last_odd_period_end" not in doc["meta"]
    assert set(doc["meta"]["fetch"].values()) == {"live"}
    assert sorted(r["source_record_id"] for r in doc["records"]) == sorted(
        f"{p}:001:{m}" for p in dmr.PERMITS for m in ("2026-10", "2026-11"))
    r = next(r for r in doc["records"] if r["source_record_id"] == "MA0101613:001:2026-11")
    assert (r["started_at"], r["ended_at"], r["time_precision"]) == ("2026-11-01", "2026-11-30", "month")


def test_a_missing_or_empty_period_end_is_skipped_and_not_counted(env, capsys):
    missing = row("31-OCT-26")
    del missing["MonitoringPeriodEndDate"]
    env.answers[ODD_REQ] = usual() + [row(""), row(None), missing]
    code, doc, err = run(env, capsys)
    assert code == 0 and doc["ok"] is True
    assert "last_odd_period_end" not in doc["meta"]
    assert doc["meta"]["fetch"][ODD_REQ] == "live"
    assert len(doc["records"]) == 2 * len(dmr.PERMITS)


def test_month_bounds_keeps_its_reading():
    assert dmr.month_bounds("30-NOV-26") == ("2026-11-01", "2026-11-30", "2026-11")
    assert dmr.period_end_reads("30-NOV-26") and dmr.period_end_reads("01-feb-25")
    assert not dmr.period_end_reads("2026-11-30") and not dmr.period_end_reads(20261130)
    assert not dmr.period_end_reads(0) and not dmr.period_end_reads([])
