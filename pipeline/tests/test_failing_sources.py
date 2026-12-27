"""A feed whose last three due reads failed is listed in the export's meta (failing_sources), beside stale_sources:
common.write_events counts the failed reads since the last good one, the status build carries the count into the
source's health, and export.build.failing_sources lists the feeds at or past FAILING_READS."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import common  # noqa: E402
from build import status as S  # noqa: E402
from export import build as B  # noqa: E402


def header(p: Path) -> dict:
    return json.loads(p.read_text())


def test_a_failed_read_adds_one_and_a_good_read_resets_the_count(tmp_path):
    p = tmp_path / "x.json"
    common.write_events("x", [{"event_id": "a"}], ok=True, path=p)
    assert header(p)["failed_reads"] == 0 and "failing_since" not in header(p)
    common.write_events("x", [], ok=False, error="down", path=p)
    first = header(p)
    assert first["failed_reads"] == 1 and first["failing_since"] == first["fetched_at"]
    common.write_events("x", [], ok=False, error="down", path=p)
    common.write_events("x", [], ok=False, error="down", path=p)
    third = header(p)
    assert third["failed_reads"] == 3 and third["failing_since"] == first["failing_since"]
    assert [r["event_id"] for r in third["records"]] == ["a"]           # the records stay, as before
    common.write_events("x", [{"event_id": "a"}], ok=True, path=p)
    assert header(p)["failed_reads"] == 0 and "failing_since" not in header(p)


def test_a_partial_read_leaves_the_count_as_it_was(tmp_path):
    p = tmp_path / "x.json"
    common.write_events("x", [{"event_id": "a"}], ok=True, path=p)
    common.write_events("x", [], ok=False, error="down", path=p)
    since = header(p)["failing_since"]
    common.write_events("x", [{"event_id": "a"}], ok=False, error="one page failed", path=p, partial=True)
    assert header(p)["failed_reads"] == 1 and header(p)["failing_since"] == since
    common.write_events("x", [{"event_id": "a"}], ok=False, error="one page failed", path=p, partial=True)
    assert header(p)["failed_reads"] == 1


def test_a_file_from_before_the_field_counts_from_its_next_failed_read(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-20T00:00:00Z", "ok": False, "error": "down",
                             "last_ok_at": "2026-12-13T00:00:00Z", "records": []}))
    common.write_events("x", [], ok=False, error="down", path=p)
    assert header(p)["failed_reads"] == 1 and header(p)["last_ok_at"] == "2026-12-13T00:00:00Z"


def test_the_source_health_carries_the_count():
    now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
    f = {"ok": False, "error": "down", "fetched_at": "2026-12-26T11:00:00Z", "last_ok_at": "2026-12-13T02:00:00Z",
         "records": 10, "fixture": False, "failed_reads": 4, "failing_since": "2026-12-13T06:00:00Z", "meta": {}}
    h = S.source_health("x", f, {}, now)
    assert h["failed_reads"] == 4 and h["failing_since"] == "2026-12-13T06:00:00Z" and h["stale"] is True
    h = S.source_health("y", {**f, "failed_reads": None, "failing_since": None}, {}, now)
    assert h["failed_reads"] is None


def test_failing_sources_lists_three_or_more_failed_reads_and_never_a_sample_feed():
    health = {
        "a": {"source_id": "a", "failed_reads": 3, "last_ok_at": "2026-12-20T00:00:00Z", "failing_since": "2026-12-25T00:00:00Z"},
        "b": {"source_id": "b", "failed_reads": 2, "last_ok_at": "2026-12-25T00:00:00Z"},           # two: not yet
        "c": {"source_id": "c", "failed_reads": 0, "last_ok_at": "2026-12-26T00:00:00Z"},
        "d": {"source_id": "d", "failed_reads": None, "last_ok_at": None},                          # before the field
        "e": {"source_id": "e", "failed_reads": 40, "last_ok_at": "2026-12-13T00:00:00Z", "failing_since": "2026-12-13T06:00:00Z"},
        "f": {"source_id": "f", "failed_reads": 9, "fixture": True},                                 # sample data
    }
    out = B.failing_sources(health)
    assert [x["source_id"] for x in out] == ["e", "a"]
    assert out[1] == {"source_id": "a", "last_ok_at": "2026-12-20T00:00:00Z", "failed_reads": 3,
                      "failing_since": "2026-12-25T00:00:00Z"}
    assert B.FAILING_READS == 3


def test_a_streak_that_follows_a_failed_read_from_before_the_count_has_no_failing_since(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-26T12:00:00Z", "ok": False, "error": "down",
                             "last_ok_at": "2026-12-13T00:00:00Z", "records": [{"event_id": "a"}]}))
    for n in (1, 2, 3):
        common.write_events("x", [], ok=False, error="down", path=p)
        h = header(p)
        assert h["failed_reads"] == n and "failing_since" not in h and h["last_ok_at"] == "2026-12-13T00:00:00Z"
    common.write_events("x", [{"event_id": "a"}], ok=False, error="one page failed", path=p, partial=True)
    assert header(p)["failed_reads"] == 3 and "failing_since" not in header(p)
    common.write_events("x", [{"event_id": "a"}], ok=True, path=p)
    common.write_events("x", [], ok=False, error="down", path=p)
    h = header(p)
    assert h["failed_reads"] == 1 and h["failing_since"] == h["fetched_at"]   # after a recorded good read


def test_a_streak_that_follows_a_good_read_from_before_the_count_starts_at_its_first_failure(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-20T00:00:00Z", "ok": True, "error": None,
                             "last_ok_at": "2026-12-20T00:00:00Z", "records": []}))
    common.write_events("x", [], ok=False, error="down", path=p)
    h = header(p)
    assert h["failed_reads"] == 1 and h["failing_since"] == h["fetched_at"]
    q = tmp_path / "new.json"                    # a feed with no file before: its first read is the start
    common.write_events("new", [], ok=False, error="down", path=q)
    assert header(q)["failing_since"] == header(q)["fetched_at"]


def test_a_time_the_first_rule_wrote_without_a_good_read_since_the_count_is_left_out(tmp_path):
    old = {"failed_reads": 14, "failing_since": "2026-12-26T14:40:01Z", "last_ok_at": "2026-12-13T02:03:03Z"}
    assert common.failing_since(old) is None
    assert common.failing_since({**old, "last_ok_at": None}) is None
    kept = {"failed_reads": 8, "failing_since": "2026-12-26T23:14:52Z", "last_ok_at": "2026-12-26T21:56:35Z"}
    assert common.failing_since(kept) == "2026-12-26T23:14:52Z"          # its good read was counted
    assert common.failing_since({**old, "failing_since_checked": True}) == "2026-12-26T14:40:01Z"   # this rule's
    assert common.failing_since({**kept, "failed_reads": 0}) is None
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-27T12:00:00Z", "ok": False, "error": "down",
                             "records": [], **old}))
    common.write_events("x", [], ok=False, error="down", path=p)
    assert header(p)["failed_reads"] == 15 and "failing_since" not in header(p)


def test_a_partial_write_of_saved_records_after_a_whole_failure_counts(tmp_path):
    p = tmp_path / "x.json"
    common.write_events("x", [{"event_id": "a"}], ok=True, path=p)
    common.write_events("x", [{"event_id": "a"}], ok=False, error="down", path=p, partial=True, read_failed=True)
    h = header(p)
    assert h["failed_reads"] == 1 and h["failing_since"] == h["fetched_at"] and h["partial_at"] == h["fetched_at"]
    common.write_events("x", [{"event_id": "a"}], ok=False, error="down", path=p, partial=True, read_failed=True)
    assert header(p)["failed_reads"] == 2 and header(p)["failing_since"] == h["failing_since"]
    assert [r["event_id"] for r in header(p)["records"]] == ["a"]


def test_the_status_build_and_the_export_leave_an_unknown_start_out(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    (d / "x.json").write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-27T12:00:00Z", "ok": False,
                                          "error": "down", "last_ok_at": "2026-12-13T02:03:03Z", "failed_reads": 14,
                                          "failing_since": "2026-12-26T14:40:01Z", "records": []}))
    files, _events, _problems = S.load_events(d)
    assert files["x"]["failing_since"] is None and files["x"]["failed_reads"] == 14
    health = {"x": {"source_id": "x", "failed_reads": 14, "last_ok_at": "2026-12-13T02:03:03Z", "failing_since": None}}
    assert B.failing_sources(health) == [{"source_id": "x", "last_ok_at": "2026-12-13T02:03:03Z", "failed_reads": 14}]


def test_a_start_this_rule_writes_stays_for_the_streak_whatever_the_last_good_read(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-20T00:00:00Z", "ok": True, "error": None,
                             "last_ok_at": "2026-12-20T00:00:00Z", "records": []}))
    common.write_events("x", [], ok=False, error="down", path=p)
    since = header(p)["failing_since"]
    assert header(p)["failing_since_checked"] is True
    common.write_events("x", [], ok=False, error="down", path=p, partial=True)
    common.write_events("x", [], ok=False, error="down", path=p)
    h = header(p)
    assert h["failed_reads"] == 2 and h["failing_since"] == since and common.failing_since(h) == since


def test_a_partial_read_after_a_good_read_from_before_the_count_keeps_a_known_zero(tmp_path):
    p = tmp_path / "x.json"
    p.write_text(json.dumps({"source_id": "x", "fetched_at": "2026-12-20T00:00:00Z", "ok": True, "error": None,
                             "last_ok_at": "2026-12-20T00:00:00Z", "records": []}))
    common.write_events("x", [], ok=False, error="one page failed", path=p, partial=True)
    assert header(p)["failed_reads"] == 0
    common.write_events("x", [], ok=False, error="down", path=p)
    h = header(p)
    assert h["failed_reads"] == 1 and h["failing_since"] == h["fetched_at"]
    q = tmp_path / "new.json"                    # no file, then a partial read, then a failed one
    common.write_events("new", [], ok=False, error="one page failed", path=q, partial=True)
    common.write_events("new", [], ok=False, error="down", path=q)
    assert header(q)["failed_reads"] == 1 and header(q)["failing_since"] == header(q)["fetched_at"]


def test_the_shared_refusal_writer_counts_a_failed_read(tmp_path, monkeypatch):
    from ingest import nv_state_parks_hab as P
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)     # write_refused writes to the events folder
    p = tmp_path / "x.json"
    common.write_events("x", [{"event_id": "a"}], ok=True, path=p)
    for n in (1, 2, 3):
        P.write_refused("x", "HTTPError: 403", tmp_path)
        assert header(p)["failed_reads"] == n and [r["event_id"] for r in header(p)["records"]] == ["a"]
