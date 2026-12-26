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
