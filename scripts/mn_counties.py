"""Minnesota's 87 counties with their outlines, for the county-aware name placement of Minnesota's reports
(pipeline/build/status.py, COUNTY_STATES and COUNTY_FIELD_STATES; pipeline/ingest/waters_from_nhd.py, the names pass).

The Metropolitan Council's spill notices name a city and a water, never a point: the record carries the county the
city lies in (raw.county), so a named pond ("Mud Pond", a name dozens of Minnesota waters share) resolves only to a
record that reaches that county. WLSSD's overflow layer gives points, read against these outlines. The outlines: U.S.
Census Bureau TIGERweb, State_County MapServer layer 1 (counties), state 27, read at full resolution and simplified as
one coverage by scripts/county_coverage.py, because the service's generalised answer holds a self-crossing outline for
Minnesota.

Writes data/reference/mn-counties.json: each county's name, GEOID and outline (coordinates rounded to 5 decimals).

Run from the repository root:
  pipeline/.venv/bin/python scripts/mn_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402


def main(argv) -> int:
    return county_coverage.run("MN", list(argv))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
