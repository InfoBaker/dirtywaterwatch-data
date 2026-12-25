"""Tie EPA's farm violation records to the Michigan department's own records after every feed has run (not a feed; no
network reads).

A record of us-epa-icis-farm-sev at a permit and start day that the Michigan Department of Environment, Great Lakes,
and Energy's own reader (mi-egle-nsite-cafo-compliance) also holds, by a permit number the department gives for its
site and the same day, is the duplicate of the department's record (us_epa_icis_farm_sev.link_egle). Run from the
Makefile's INGEST_SNAPSHOTS, as fed_nrc_link and pa_dep_link tie their sources, so both files are this run's. The
counts go to meta.links_to_egle; the file's health and read times stay as the reader wrote them.

Run from pipeline/: python -m ingest.us_epa_icis_farm_sev_link [--events-dir PATH]
"""
from __future__ import annotations

import sys
from pathlib import Path

from common import EVENTS_DIR, read_json, write_json
from ingest.us_epa_icis_farm_sev import EGLE_SOURCE, SOURCE_ID, link_egle


def run(events_dir: Path = EVENTS_DIR) -> int:
    path = events_dir / f"{SOURCE_ID}.json"
    doc = read_json(path, {}) or {}
    if not doc.get("records"):
        return 0
    egle = read_json(events_dir / f"{EGLE_SOURCE}.json", {}) or {}
    counts = link_egle(doc["records"], egle.get("records") or [])
    counts["egle_file"] = "read" if egle else "none"
    doc.setdefault("meta", {})["links_to_egle"] = counts
    write_json(path, doc)
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    d = Path(argv[argv.index("--events-dir") + 1]) if "--events-dir" in argv else EVENTS_DIR
    raise SystemExit(run(d))
