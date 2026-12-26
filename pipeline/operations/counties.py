"""The county rule for a point a list does not give itself: the point is used only inside the county the list names.

A list that names each operation's county and gives no point of its own may be given a point from another source: the
facility location in EPA's permit file (export/operations.py, give_epa_points) or the agency's own map service of the
same ids (operations/agency_points.py). Either point is used only when it lies inside the outline of the county the
record names (county_as_written, matched by name in the state's county file under data/reference,
COUNTY_DIR/<st>-counties.json: U.S. Census TIGERweb outlines) or within COUNTY_PAD_M (500 m) of it. Every other case
gives no point and is counted under one fixed word:
  NO_COUNTY_FILE     the state has no county file (no point, whatever the record names)
  NO_COUNTY_NAMED    the record names no county (null, empty, blank, or blanked by its reader as contact text)
  COUNTY_NOT_FOUND   the named county is no county of the file, or two are
  NO_USABLE_OUTLINE  the named county's outline is invalid (build.status.county_outlines gives it as None)
  OUTSIDE_COUNTY     the point lies neither inside that county's outline nor within COUNTY_PAD_M of it
The outlines, the name fold and the distance are build/status.py's (county_outlines, county_named_in, near_outline).
"""
from __future__ import annotations

from pathlib import Path

from common import DATA_DIR

COUNTY_DIR = DATA_DIR / "reference"
REFERENCE_DIR = DATA_DIR / "reference"     # the repository's own folder, whatever COUNTY_DIR is set to
# The states whose county files this rule reads in the repository's folder (REFERENCE_DIR): the files there written for
# these lists and the status build's county states. The folder also holds county files that only the status build's
# farm name test reads (scripts/farm_counties.py: CA GA IL MA MD MI NC NE NJ VA VT WA); for those states, as for any
# state not listed, the rule gives NO_COUNTY_FILE, as it did before those files were written. Another folder (a test's
# invented outlines) is read as it is.
OPERATION_COUNTY_STATES = frozenset({"AL", "AR", "CO", "DE", "IA", "ID", "IN", "KS", "KY", "LA", "MN", "MO", "MS",
                                     "MT", "ND", "NV", "NY", "OH", "OK", "OR", "PA", "SC", "TN", "TX", "UT", "WI",
                                     "WY"})
COUNTY_PAD_M = 500
OUTSIDE_COUNTY = "point outside the county the list names"
COUNTY_NOT_FOUND = "county name not found"
NO_COUNTY_FILE = "no county outlines for the state"
NO_COUNTY_NAMED = "the list names no county"
NO_USABLE_OUTLINE = "the named county's outline is not usable"
CASES = (OUTSIDE_COUNTY, COUNTY_NOT_FOUND, NO_COUNTY_FILE, NO_COUNTY_NAMED, NO_USABLE_OUTLINE)


def county_miss(state, county_name, lat, lon, cache: dict, county_dir: Path | None = None,
                outside: str = OUTSIDE_COUNTY) -> str | None:
    """None when the point (lat, lon) may be given to a record of `state` that names `county_name`, as far as its
    county goes; else the fixed word it is counted under (the module docstring; `outside` is the word for a point
    outside the county, which a caller may name in its own terms). cache holds each state's outlines for one run;
    county_dir is COUNTY_DIR unless a caller names its own."""
    from build.status import county_named_in, county_outlines, near_outline
    folder = Path(county_dir) if county_dir is not None else COUNTY_DIR
    st = str(state or "")
    key = (st, str(folder))
    if key not in cache:
        path = folder / f"{st.lower()}-counties.json"
        listed = st.upper() in OPERATION_COUNTY_STATES or folder.resolve() != REFERENCE_DIR.resolve()
        cache[key] = county_outlines(path) if st and listed and path.is_file() else []
    if not cache[key]:
        return NO_COUNTY_FILE
    if not (isinstance(county_name, str) and county_name.strip()):
        return NO_COUNTY_NAMED
    hit = county_named_in(cache[key], county_name)
    if hit is None:
        return COUNTY_NOT_FOUND
    if hit[2] is None:
        return NO_USABLE_OUTLINE
    return None if near_outline(hit[2], lat, lon, COUNTY_PAD_M) else outside
