"""The requested removals' counts are kept in the private build state only (export/removal_counts.py): the run log
and every published path hold no trace of them, since a number beside the public sources would tie a request to a
record."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build.removal_inputs import ACTIVE, filtered  # noqa: E402
from common import BUILD_DIR  # noqa: E402
from export import build as X  # noqa: E402
from export import removal_counts as RC  # noqa: E402
from test_requested_removals import entry, policy  # noqa: E402


def test_the_counts_go_to_the_build_state_with_the_run_before_and_nothing_is_printed(tmp_path, capsys):
    p = policy(entry("record", "x:example-1", {"source_id": "x"}))
    events = [{"event_id": "x:example-1", "source_id": "x", "note": "Example words"},
              {"event_id": "x:example-2", "source_id": "x", "note": "other words"}]
    p.register(events)
    token = ACTIVE.set(p)
    try:
        kept = filtered(events)
    finally:
        ACTIVE.reset(token)
    f = tmp_path / "removal-counts.json"
    RC.record("events", 2, 0, path=f, at="2026-12-28T01:00:00Z")       # an earlier run
    RC.record("events", len(events), len(kept), path=f, at="2026-12-28T02:00:00Z")
    doc = json.loads(f.read_text())
    assert doc == {"events": {"at": "2026-12-28T02:00:00Z", "in": 2, "out": 1,
                              "previous": {"at": "2026-12-28T01:00:00Z", "in": 2, "out": 0}}}
    text = f.read_text()
    for word in ("x:example", "example-1", "Example", "source", "request", "entry"):
        assert word not in text                                         # counts only
    assert capsys.readouterr().out == ""                                # nothing in the run log


def test_a_run_with_no_list_writes_zeros_removed(tmp_path):
    events = [{"event_id": "x:1", "source_id": "x"}]
    kept = filtered(events)                                             # no list active: unchanged
    f = tmp_path / "c.json"
    RC.record("operation_listings", len(events), len(kept), path=f, at="2026-12-28T02:00:00Z")
    assert json.loads(f.read_text())["operation_listings"] == {"at": "2026-12-28T02:00:00Z", "in": 1, "out": 1,
                                                               "previous": None}


def test_the_file_is_build_state_never_a_published_path():
    assert RC.PATH.parent == BUILD_DIR and RC.PATH.name == "removal-counts.json"
    out = getattr(X, "OUT_DIR", None)
    assert out is not None and not RC.PATH.resolve().is_relative_to(Path(out).resolve())
    wf = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "refresh.yml").read_text()
    assert "(cd out && zip -qr ../dataset.zip . -x 'csv/*')" in wf          # the public release is out/ only
    src = Path(X.__file__).read_text() + (Path(X.__file__).parent / "operations.py").read_text()
    assert "left out by requested removals" not in src and "removal_counts.record(" in src
