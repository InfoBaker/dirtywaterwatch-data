"""South Carolina's 46 counties with their outlines, for the county-aware name placement of South Carolina's reports
(pipeline/build/status.py, COUNTY_STATES and COUNTY_FIELD_STATES; pipeline/ingest/waters_from_nhd.py, the names pass).

Florence's overflow notices give no point and name the creek (Jeffries Creek, Florence County: raw.county); DES's beach
stations and bloom delineations carry points. A report's county is the county whose outline holds its point, else the
county its own record names; a water record's counties are those its box (padded by the name-match distance) reaches.
The outlines: U.S. Census Bureau TIGERweb, State_County MapServer layer 1 (counties), state 45, read at full resolution
and simplified as one coverage by scripts/county_coverage.py, because the service's generalised answer holds
self-crossing outlines for South Carolina.

Writes data/reference/sc-counties.json: each county's name, GEOID and outline (coordinates rounded to 5 decimals).

Run from the repository root:
  pipeline/.venv/bin/python scripts/sc_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402


def main(argv) -> int:
    return county_coverage.run("SC", list(argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
