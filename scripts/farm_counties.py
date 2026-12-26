"""County outlines for the farm name test of twelve states the status build has no county file for: California,
Georgia, Illinois, Maryland, Massachusetts, Michigan, Nebraska, New Jersey, North Carolina, Vermont, Virginia and
Washington (pipeline/build/status.py farm_county_outlines, Resolver.farm_name_place).

A farm waste record that names its water and gives no point is placed on a water of that name only inside the county
its record gives; these outlines say which counties a water record's box reaches. They are read by that test alone: the
operations county rule keeps its own state list (pipeline/operations/counties.py OPERATION_COUNTY_STATES), and none of
these states is a county state of the status build (COUNTY_STATES). The outlines: U.S. Census Bureau TIGERweb,
State_County MapServer layer 1 (counties), read at full resolution and simplified as one coverage by
scripts/county_coverage.py (FARM_STATES), as New York's are.

Writes data/reference/<st>-counties.json for each state named, one request a second: each county's name, GEOID and
outline.

Run from the repository root:
  pipeline/.venv/bin/python scripts/farm_counties.py [ST ...]  (all twelve when none is named)
  pipeline/.venv/bin/python scripts/county_coverage.py ST [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402

RULE = ("A farm record's county is the county its own record names; a water record's counties are those its box, "
        "padded by the name-match distance, reaches.")


def main(argv) -> int:
    states = [a.upper() for a in argv if a.upper() in county_coverage.FARM_STATES]
    rest = [a for a in argv if a.upper() not in county_coverage.FARM_STATES]
    for i, st in enumerate(states or sorted(county_coverage.FARM_STATES)):
        if i:
            time.sleep(1.0)
        county_coverage.run(st, rest, RULE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
