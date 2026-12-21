"""Iowa FOCOMP reports and North Carolina's algal bloom archive saved under the older rules (text scrubbed, points
rounded to three decimals) are read once more from the source; points are kept as the source gives them and record
ids do not change. Every name, street and number here is invented.
Run from pipeline/: python -m pytest tests/test_ia_nc_saved_reads.py -q
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import common
from ingest import ia_dnr_focomp as F
from ingest import nc_algal_blooms as B
from tests.test_ia_id_review import FFIX, _focomp_run

FIX = Path(__file__).resolve().parent / "fixtures"
FAC_ID = "399999001"


# ------------------------------------------------------------------ Iowa FOCOMP

def test_focomp_a_full_precision_point_and_the_typed_text_are_kept():
    rep = F.parse_report((FFIX / "focomp-report-900002.html").read_text())
    assert (rep["lat"], rep["lon"]) == (41.512345, -93.498765)
    assert "private_home" not in rep
    r = F.make_record(rep, {"st_fac_id": FAC_ID, "name": "x", "city": "Exampleton", "county": "Polk"},
                      {"label": "Wet weather bypass", "fields_version": F.FIELDS_VERSION}, (None, None),
                      "2026-12-21T00:00:00Z", ops={})
    assert (r["lat"], r["lon"]) == (41.512345, -93.498765) and r["coord_precision_m"] is None
    # a record built from fields saved before the version still says its point was rounded
    old = F.make_record(dict(rep, lat=41.512, lon=-93.499), {"st_fac_id": FAC_ID}, {"label": "x"}, (None, None),
                        "2026-12-21T00:00:00Z", ops={})
    assert old["coord_precision_m"] == 150


def _old_fields(rep: dict) -> dict:
    """The report's fields as the reader before 2026-11-25 saved them."""
    return dict(rep, private_home=False, lat=round(rep["lat"], 3), lon=round(rep["lon"], 3),
                address="[house number removed] Example Ave", details="[withheld: the text may name a person]",
                receiving_stream="[withheld: the text may name a person]")


def test_focomp_a_report_saved_under_the_old_rules_is_read_once_more(tmp_path, monkeypatch):
    pages = {rid: (FFIX / f"focomp-report-{rid}.html").read_text() for rid in ("900001", "900002", "900004")}
    pages["100001"] = pages["900004"].replace('value="900004"', 'value="100001"')    # the page's fifth report
    rc, out, recs = _focomp_run(tmp_path, monkeypatch, pages, "2026-11-20T12:00:00Z")
    assert rc == 0 and out.get("ok", True) is not False and set(recs) >= {"900001", "900002"}
    first_ids = {rid: r["event_id"] for rid, r in recs.items()}
    # the state as the older reader left it: no version, scrubbed text, a rounded point, every report closed
    st = json.loads((tmp_path / "state.json").read_text())
    for r in st["reports"].values():
        r.pop("fields_version", None)
        r["closed"] = "Closed"
        if r.get("fields"):
            r["fields"]["closed"] = "Closed"
    st["reports"]["900002"]["fields"] = _old_fields(st["reports"]["900002"]["fields"])
    (tmp_path / "state.json").write_text(json.dumps(st))
    due = F.reports_to_read(st, "2026-12-21T12:00:00Z", 60)
    assert (FAC_ID, "900002") in due
    rc, out, recs = _focomp_run(tmp_path, monkeypatch, pages, "2026-12-21T12:00:00Z")
    assert rc == 0
    r = recs["900002"]
    assert r["event_id"] == first_ids["900002"]                                    # the id is the report's own
    assert (r["lat"], r["lon"], r["coord_precision_m"]) == (41.512345, -93.498765, None)
    assert r["raw"]["incident_address"] == "2468 Example Ave" and "[withheld" not in json.dumps(r["raw"])
    assert r["raw"]["_read_at"] == "2026-12-21T12:00:00Z"
    st = json.loads((tmp_path / "state.json").read_text())
    assert all(v.get("fields_version") == F.FIELDS_VERSION for v in st["reports"].values() if v.get("fields"))
    assert {rid: x["event_id"] for rid, x in recs.items()} == first_ids
    # read once: within REREAD_H no report is due again (an open one is read again after it, as before)
    assert F.reports_to_read(st, "2026-12-21T13:00:00Z", 60) == []


def test_focomp_old_reports_wait_behind_new_due_and_retried_ones():
    at = "2026-12-21T12:00:00Z"
    reps = {
        "1": {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-10-01T00:00:00Z", "closed": "Closed",
              "fields": {"x": 1}},                                                  # old version, closed
        "2": {"fac": "a", "label": "Wet weather bypass", "listed": "2026-12-20"},     # unread
        "3": {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-12-19T00:00:00Z", "closed": "Open",
              "fields": {"x": 1}, "fields_version": F.FIELDS_VERSION},              # open, due a re-read
        "4": {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-12-20T00:00:00Z", "closed": "Closed",
              "fields": {"x": 1}, "retry": True, "fields_version": F.FIELDS_VERSION},
        "5": {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-09-01T00:00:00Z", "closed": "Closed",
              "fields": {"x": 1}},                                                  # old version, read longer ago
        "6": {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-12-01T00:00:00Z", "closed": "Closed",
              "fields": {"x": 1}, "fields_version": F.FIELDS_VERSION},              # current, closed: never
        "7": {"fac": "a", "label": "WW Upset", "read_at": "2026-09-01T00:00:00Z", "closed": "Closed",
              "fields": {"x": 1}},                                                  # not a kept type
    }
    assert [rid for _, rid in F.reports_to_read({"reports": reps}, at, 60)] == ["4", "2", "3", "5", "1"]
    # a budget of three: one failed re-read, one new report, and one slot kept for the older-version backlog
    assert [rid for _, rid in F.reports_to_read({"reports": reps}, at, 3)] == ["4", "2", "5"]


def _rep(rid: str, **kw) -> tuple[str, dict]:
    return rid, {"fac": "a", "label": "Wet weather bypass", **kw}


def test_focomp_failing_rereads_cannot_take_the_whole_budget():
    at = "2026-12-21T12:00:00Z"
    reps = dict(_rep(f"r{i:03}", read_at="2026-12-01T00:00:00Z", closed="Closed", fields={"x": 1},
                     fields_version=F.FIELDS_VERSION, retry=True, failures=1, failed_at="2026-12-21T10:00:00Z")
                for i in range(80))
    reps.update(_rep(f"n{i:02}", listed="2026-12-20") for i in range(10))
    got = [rid for _, rid in F.reports_to_read({"reports": reps}, at, 60)]
    assert len(got) == 60 and {f"n{i:02}" for i in range(10)} <= set(got)
    assert sum(rid.startswith("r") for rid in got) == 50                           # the rest of the budget, unused else
    reps.update(_rep(f"m{i:03}", listed="2026-12-19") for i in range(100))
    got = [rid for _, rid in F.reports_to_read({"reports": reps}, at, 60)]
    assert sum(rid.startswith("r") for rid in got) == int(60 * F.RETRY_SHARE)       # retries capped
    assert sum(not rid.startswith("r") for rid in got) == 60 - int(60 * F.RETRY_SHARE)


def test_focomp_a_failed_reread_backs_off_and_stops_after_the_bound():
    r = {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-10-01T00:00:00Z", "closed": "Closed",
         "fields": {"x": 1}}                                                        # an older-version backlog report
    at = "2026-12-21T00:00:00Z"
    for n in range(1, F.MAX_READ_FAILURES):
        F.note_failure(r, at)
        assert r["retry"] is True and r["failures"] == n and "not_reread" not in r
        wait = F.retry_wait_h(n)
        assert F.reports_to_read({"reports": {"1": r}}, at, 60) == []                 # not before its backoff
        at = _later(at, wait)
        assert F.reports_to_read({"reports": {"1": r}}, at, 60) == [("a", "1")]
    F.note_failure(r, at)
    assert "retry" not in r and r["not_reread"] == at and r["fields"] == {"x": 1}  # saved fields kept
    assert F.reports_to_read({"reports": {"1": r}}, _later(at, 1000), 60) == []      # left out from now on
    assert [F.retry_wait_h(n) for n in range(1, 8)] == [1, 2, 4, 8, 16, 24, 24]


def _later(at: str, hours: float) -> str:
    from datetime import datetime, timedelta
    t = datetime.fromisoformat(at.replace("Z", "+00:00")) + timedelta(hours=hours)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_focomp_an_open_report_past_the_retry_bound_is_not_read_again():
    at = "2026-12-21T00:00:00Z"
    r = {"fac": "a", "label": "Wet weather bypass", "read_at": "2026-12-01T00:00:00Z", "closed": "Open",
         "fields": {"x": 1}, "fields_version": F.FIELDS_VERSION}
    for _ in range(F.MAX_READ_FAILURES):
        F.note_failure(r, at)
    assert r["not_reread"] == at and "retry" not in r
    for later in (1, 24, 48, 1000):                                               # due by REREAD_H, still left out
        assert F.reports_to_read({"reports": {"1": r}}, _later(at, later), 60) == []
    old = dict(r, fields_version=None)                                             # an older-version one likewise
    assert F.reports_to_read({"reports": {"1": old}}, _later(at, 48), 60) == []


def test_focomp_old_version_open_reports_are_migrated_under_steady_new_traffic():
    """Open reports saved under an older FIELDS_VERSION sit in the reserved backlog share, so a budget filled by new
    reports every run still migrates them all within a bounded number of runs."""
    at = "2026-12-21T00:00:00Z"
    reps = dict(_rep(f"o{i:03}", read_at="2026-12-01T00:00:00Z", closed="Open", fields={"x": 1}) for i in range(40))
    state = {"reports": reps}
    share = int(F.REPORT_BUDGET * F.BACKLOG_SHARE)
    for run in range(1, 40 // share + 2):
        reps.update(_rep(f"n{run:03}-{i:02}", listed="2026-12-20") for i in range(F.REPORT_BUDGET + 10))
        got = F.reports_to_read(state, at, F.REPORT_BUDGET)
        for _, rid in got:
            reps[rid].update(read_at=at, closed=reps[rid].get("closed") or "Closed", fields={"x": 2},
                             fields_version=F.FIELDS_VERSION)
        at = _later(at, 1)
    assert all(reps[f"o{i:03}"].get("fields_version") == F.FIELDS_VERSION for i in range(40))


def test_focomp_steady_new_reports_still_drain_the_backlog_to_zero():
    """Each hourly run lists more new reports than the whole budget; the older-version backlog still shrinks every run
    and reaches zero."""
    at = "2026-12-21T00:00:00Z"
    reps = dict(_rep(f"o{i:03}", read_at="2026-10-01T00:00:00Z", closed="Closed", fields={"x": 1})
                for i in range(95))
    state = {"reports": reps}
    left, runs = 95, 0
    while left:
        runs += 1
        reps.update(_rep(f"n{runs:03}-{i:02}", listed="2026-12-20") for i in range(70))
        got = F.reports_to_read(state, at, F.REPORT_BUDGET)
        assert len(got) == F.REPORT_BUDGET
        olds = [rid for _, rid in got if rid.startswith("o")]
        assert len(olds) == min(left, int(F.REPORT_BUDGET * F.BACKLOG_SHARE))
        for _, rid in got:                                                         # every read succeeds
            reps[rid].update(read_at=at, closed="Closed", fields={"x": 2}, fields_version=F.FIELDS_VERSION)
        left -= len(olds)
        at = _later(at, 1)
        assert runs < 20
    assert not [r for r in reps.values() if r.get("fields") and (r.get("fields_version") or 1) < F.FIELDS_VERSION]


# ------------------------------------------------------------------ North Carolina bloom archive

def _archive_features(precise: bool) -> list[dict]:
    feats = copy.deepcopy(json.loads((FIX / "nc_blooms_archive.json").read_text())["features"])
    for i, f in enumerate(feats):
        x, y = -78.312345678 - i, 35.781234567 + i / 10
        f["geometry"] = {"x": x, "y": y} if precise else {"x": round(x, 3), "y": round(y, 3)}
    return feats


def _nc_env(tmp_path, monkeypatch, calls):
    ev = tmp_path / "events"
    monkeypatch.setattr(common, "EVENTS_DIR", ev)
    monkeypatch.setattr(B, "EVENTS_DIR", ev)
    monkeypatch.setattr(B, "save_raw", lambda *a, **k: None)

    answer = {"features": None, "count": None, "exceeded": False}

    def query(sess, url, fields, oid, source, info=None):
        calls.append(url)
        if url == B.ARCHIVE_LAYER:
            if calls and isinstance(calls[0], Exception):
                raise calls[0]
            if info is not None:
                info["exceeded_transfer_limit"] = answer["exceeded"]
            return _archive_features(True) if answer["features"] is None else answer["features"]
        raise AssertionError("the current layer is read from --file here")

    def layer_count(sess, url):
        assert url == B.ARCHIVE_LAYER
        return len(_archive_features(True)) if answer["count"] is None else answer["count"]
    monkeypatch.setattr(B, "query", query)
    monkeypatch.setattr(B, "layer_count", layer_count)
    _nc_env.answer = answer
    return ev


def _save_old_archive(ev: Path) -> dict:
    """The archive's events file as the reader before 2026-11-25 wrote it: points rounded, no archive_version."""
    recs, stats = B.build(_archive_features(False), "2026-11-10T00:00:00Z", [], archive=True)
    ev.mkdir(parents=True, exist_ok=True)
    common.write_events(B.ARCHIVE_ID, recs, meta={**stats, "frozen": True, "registry_ids": [B.ARCHIVE_ID]},
                        path=ev / f"{B.ARCHIVE_ID}.json")
    return {r["event_id"]: r for r in recs}


def test_nc_archive_due_only_for_a_saved_older_copy(tmp_path):
    p = tmp_path / "a.json"
    assert B.archive_due(p) is False                                               # never read: only --backfill
    p.write_text(json.dumps({"records": [{"event_id": "x"}], "meta": {}}))
    assert B.archive_due(p) is True
    p.write_text(json.dumps({"records": [{"event_id": "x"}], "meta": {"archive_version": B.ARCHIVE_VERSION}}))
    assert B.archive_due(p) is False


def test_nc_a_saved_rounded_archive_is_read_once_more_with_its_ids(tmp_path, monkeypatch):
    calls = []
    ev = _nc_env(tmp_path, monkeypatch, calls)
    old = _save_old_archive(ev)
    assert {(r["lat"], r["lon"]) for r in old.values()} <= {(35.781, -78.312), (35.881, -79.312)}
    cur = str(FIX / "nc_blooms_current.json")
    assert B.main(["--file", cur]) == 0
    assert calls == [B.ARCHIVE_LAYER]
    doc = json.loads((ev / f"{B.ARCHIVE_ID}.json").read_text())
    assert doc["meta"]["archive_version"] == B.ARCHIVE_VERSION and doc["ok"] is True
    new = {r["event_id"]: r for r in doc["records"]}
    assert set(new) == set(old)                                                    # ids unchanged
    assert {(r["lat"], r["lon"]) for r in new.values()} == {(35.781234567, -78.312345678),
                                                            (35.881234567, -79.312345678)}
    # read once: the next run leaves the archive alone
    assert B.main(["--file", cur]) == 0
    assert calls == [B.ARCHIVE_LAYER]


def test_nc_a_failed_forced_reread_keeps_the_saved_archive_and_the_run(tmp_path, monkeypatch):
    calls = [B.requests.ConnectionError("refused")]
    ev = _nc_env(tmp_path, monkeypatch, calls)
    old = _save_old_archive(ev)
    assert B.main(["--file", str(FIX / "nc_blooms_current.json")]) == 0
    doc = json.loads((ev / f"{B.ARCHIVE_ID}.json").read_text())
    assert doc["ok"] is False and {r["event_id"] for r in doc["records"]} == set(old)
    assert B.archive_due(ev / f"{B.ARCHIVE_ID}.json") is True                      # tried again next run


@pytest.mark.parametrize("argv", [["--backfill"]])
def test_nc_an_asked_backfill_that_fails_still_fails_the_run(tmp_path, monkeypatch, argv):
    calls = [B.requests.ConnectionError("refused")]
    _nc_env(tmp_path, monkeypatch, calls)
    assert B.main(["--file", str(FIX / "nc_blooms_current.json"), *argv]) == 1


def _incomplete(tmp_path, monkeypatch, **answer):
    calls = []
    ev = _nc_env(tmp_path, monkeypatch, calls)
    _nc_env.answer.update(answer)
    old = _save_old_archive(ev)
    before = json.loads((ev / f"{B.ARCHIVE_ID}.json").read_text())
    assert B.main(["--file", str(FIX / "nc_blooms_current.json")]) == 0            # the current layer's run stands
    doc = json.loads((ev / f"{B.ARCHIVE_ID}.json").read_text())
    assert doc["ok"] is False and doc["error"]
    assert doc["records"] == before["records"] and set(old) == {r["event_id"] for r in doc["records"]}
    assert "archive_version" not in doc["meta"]                                     # the old version stays
    assert B.archive_due(ev / f"{B.ARCHIVE_ID}.json") is True                      # read again next run
    _nc_env.answer.update(features=None, count=None, exceeded=False)
    assert B.main(["--file", str(FIX / "nc_blooms_current.json")]) == 0             # the next run completes it
    doc = json.loads((ev / f"{B.ARCHIVE_ID}.json").read_text())
    assert doc["ok"] is True and doc["meta"]["archive_version"] == B.ARCHIVE_VERSION
    assert {r["event_id"] for r in doc["records"]} == set(old)
    return doc


def test_nc_an_empty_archive_answer_keeps_the_saved_copy(tmp_path, monkeypatch):
    _incomplete(tmp_path, monkeypatch, features=[])


def test_nc_a_partial_archive_answer_keeps_the_saved_copy(tmp_path, monkeypatch):
    _incomplete(tmp_path, monkeypatch, features=_archive_features(True)[:1])     # one of the three rows it counts


def test_nc_an_answer_cut_at_the_transfer_limit_keeps_the_saved_copy(tmp_path, monkeypatch):
    _incomplete(tmp_path, monkeypatch, exceeded=True)


def test_nc_an_answer_with_far_fewer_reports_than_saved_keeps_the_saved_copy(tmp_path, monkeypatch):
    # the layer's own count agrees with its short answer, but the saved archive holds more bloom reports
    feats = [f for f in _archive_features(True) if f["attributes"].get("category") != "AlgalBloom"] + \
        _archive_features(True)[:1]
    _incomplete(tmp_path, monkeypatch, features=feats, count=len(feats))


def test_nc_an_answer_one_row_short_of_the_layer_count_keeps_the_saved_copy(tmp_path, monkeypatch):
    # every saved bloom report is in the answer; only a fish kill row is missing, so the layer's own count alone
    # tells the answer is short
    feats = [f for f in _archive_features(True) if f["attributes"].get("category") == "AlgalBloom"]
    assert len(feats) == len(_archive_features(True)) - 1
    _incomplete(tmp_path, monkeypatch, features=feats)


def test_nc_archive_shortfall():
    assert B.archive_shortfall(0, 0, 0, False, 5)
    assert B.archive_shortfall(1364, 900, 1364, True, 900)
    assert B.archive_shortfall(1000, 700, 1364, False, 900)
    assert B.archive_shortfall(1364, 500, 1364, False, 900)
    assert B.archive_shortfall(1364, 900, 1364, False, 900) is None                 # complete
    assert B.archive_shortfall(3, 2, None, False, 0) is None                        # a saved file, nothing saved yet


def test_nc_query_reports_an_answer_cut_short(monkeypatch):
    class R:
        def __init__(self, d):
            self.d = d

        def raise_for_status(self):
            pass

        def json(self):
            return self.d
    pages = [{"features": [{"attributes": {"OBJECTID": 1}}], "exceededTransferLimit": True},
             {"features": [], "exceededTransferLimit": True}]
    monkeypatch.setattr(B, "http_get", lambda url, **kw: R(pages.pop(0)))
    monkeypatch.setattr(B, "save_raw", lambda *a, **k: None)
    info = {}
    assert len(B.query(B.requests.Session(), "u", [], "OBJECTID", "s", info=info)) == 1
    assert info["exceeded_transfer_limit"] is True
    monkeypatch.setattr(B, "http_get", lambda url, **kw: R({"count": 1364}))
    assert B.layer_count(B.requests.Session(), "u") == 1364
