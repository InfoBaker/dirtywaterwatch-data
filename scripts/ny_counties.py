"""New York's 62 counties with their outlines, for the county check of the points in DEC's spill archive
(pipeline/ingest/ny_dec_spills_farm.py, point_of).

DEC's spill records name each spill's county (the open dataset's county column) and the archive gives a Lattitude and a
Longitude; a record takes that point only when it lies in the county the record names, read as given or, where the
pair as given falls outside New York, in the other order. This file is loaded by that reader alone: New York is not one
of the status build's county states (pipeline/build/status.py COUNTY_STATES). The outlines: U.S. Census Bureau
TIGERweb, State_County MapServer layer 1 (counties), state 36, read at full resolution and simplified as one coverage
by scripts/county_coverage.py, because the service's generalised answer holds self-crossing outlines for New York
(Onondaga and Oswego on 2026-12-25). The five boroughs are the counties of their Census names (New York, Kings, Queens,
Bronx, Richmond); New York County's Liberty Island and its part of Ellis Island are parts apart from the rest.

Writes data/reference/ny-counties.json: each county's name, GEOID and outline (coordinates rounded to 5 decimals).

Run from the repository root:
  pipeline/.venv/bin/python scripts/ny_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402

RULE = ("A point from DEC's spill archive is used only when it lies in the county the spill's record names, inside its "
        "outline or within the pad of operations/counties.py.")


def main(argv) -> int:
    return county_coverage.run("NY", list(argv), RULE)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
