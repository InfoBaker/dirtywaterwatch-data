"""What the requested removals did, kept private (not a feed): data/build/removal-counts.json, in the build state that
is saved with the private state and never published (the dataset release zips out/; the site publishes out/). Per kind
("events", "operation_listings"): this run's time and the count before and after the filter, and the run before's, so
a change shows to us. Counts only: no id, no source, no entry of the list, and nothing printed (the run log is public:
a number there beside the public sources would let a reader tie a request to a record)."""
from __future__ import annotations

import json
from pathlib import Path

from common import BUILD_DIR, now_iso

PATH = BUILD_DIR / "removal-counts.json"


def record(kind: str, before: int, after: int, path: Path | None = None, at: str | None = None) -> None:
    path = Path(path or PATH)
    try:
        doc = json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    last = doc.get(kind) if isinstance(doc.get(kind), dict) else None
    doc[kind] = {"at": at or now_iso(), "in": int(before), "out": int(after),
                 "previous": {k: last.get(k) for k in ("at", "in", "out")} if last else None}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=1))
    tmp.replace(path)
