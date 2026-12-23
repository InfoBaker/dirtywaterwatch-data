"""Louisiana's 64 parishes with their outlines, for the county-aware name placement of Louisiana's reports
(pipeline/build/status.py, COUNTY_STATES and COUNTY_FIELD_STATES; pipeline/ingest/waters_from_nhd.py, the names pass).

Baton Rouge's quarterly reports give no point, only the receiving water's name and the City-Parish's permits; each
record carries raw.county "East Baton Rouge Parish", so a name is placed only on a water record whose box reaches that
parish (Louisiana has many same-named bayous and creeks: a Ward Creek or a Jones Creek elsewhere in the state is not
the City-Parish's). The outlines: U.S. Census Bureau TIGERweb, State_County MapServer layer 1, state 22, read at full
resolution and simplified as one coverage by scripts/county_coverage.py, because the service's generalised answer
holds self-crossing outlines for Louisiana.

Writes data/reference/la-counties.json: each parish's name, GEOID and outline (coordinates rounded to 5 decimals).

Run from the repository root:
  pipeline/.venv/bin/python scripts/la_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402


def main(argv) -> int:
    return county_coverage.run("LA", list(argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
