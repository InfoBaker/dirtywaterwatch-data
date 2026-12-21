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
    assert [rid for _, rid in F.reports_to_read({"reports": reps}, at, 3)] == ["4", "2", "3"]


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

    def query(sess, url, fields, oid, source):
        calls.append(url)
        if url == B.ARCHIVE_LAYER:
            if calls and isinstance(calls[0], Exception):
                raise calls[0]
            return _archive_features(True)
        raise AssertionError("the current layer is read from --file here")
    monkeypatch.setattr(B, "query", query)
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
