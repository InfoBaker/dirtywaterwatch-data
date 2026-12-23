"""North Dakota's 53 counties with their outlines, for the county-aware name placement of North Dakota's reports
(pipeline/build/status.py, COUNTY_STATES and COUNTY_FIELD_STATES; pipeline/ingest/waters_from_nhd.py, the names pass)
and the clock of a record that gives a point and no county (pipeline/zones.py, north_dakota_zone).

The Department of Environmental Quality's bloom listing names each lake with its county ("Clear Lake", Pierce County;
North Dakota has more than one Clear Lake), and its archive of incidents gives a county and a point. The outlines:
U.S. Census Bureau TIGERweb, State_County MapServer layer 1 (counties), state 38, read at full resolution and
simplified as one coverage by scripts/county_coverage.py, because the service's generalised answer holds self-crossing
outlines for North Dakota.

Writes data/reference/nd-counties.json: each county's name, GEOID and outline (coordinates rounded to 5 decimals).

Run from the repository root:
  pipeline/.venv/bin/python scripts/nd_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402


def main(argv) -> int:
    return county_coverage.run("ND", list(argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
