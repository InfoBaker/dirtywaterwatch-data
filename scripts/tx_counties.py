"""Texas's 254 counties with their outlines, for the county-aware name placement of Texas's reports
(pipeline/build/status.py, COUNTY_STATES; pipeline/ingest/waters_from_nhd.py, the names pass).

TCEQ's Sanitary Sewer Overflows table gives every report its county but no point, so a report's county is its own
county field (raw.county); a water record's counties are those its box (padded by the name-match distance) reaches.
The outlines: U.S. Census Bureau TIGERweb, State_County MapServer layer 1 (counties), state 48, read at full resolution
and simplified as one coverage by scripts/county_coverage.py, because the service's generalised answer holds
self-crossing outlines for Texas.

Writes data/reference/tx-counties.json: each county's name, GEOID and outline (coordinates rounded to 5 decimals).

Run from the repository root:
  pipeline/.venv/bin/python scripts/tx_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402

RULE = ("A report's county is its own county field (TCEQ's table gives no point); a water record's counties are those "
        "its box, padded by the name-match distance, reaches.")


def main(argv) -> int:
    return county_coverage.run("TX", list(argv), RULE)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
