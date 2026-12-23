"""Tennessee's Eastern-time counties, with their outlines, for the Tennessee time-zone rule (pipeline/zones.py,
tennessee_zone).

The rule's public records
  - The zone boundary: 49 CFR 71.5(d), "Boundary line between eastern and central zones", which in Tennessee follows
    county lines from the Kentucky line to the Georgia line, leaving East Tennessee in the Eastern zone
    (https://www.law.cornell.edu/cfr/text/49/71.5, read 2026-11-07).
  - Read with the county map, the line leaves thirty counties wholly in the Eastern zone (EASTERN_COUNTIES below) and
    splits none. Checked against the U.S. Department of Transportation's time-zone layer (NTAD Time Zones,
    https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/NTAD_Time_Zones/FeatureServer/0, read
    2026-11-07): each of the thirty lies wholly in its Eastern polygon, and no other Tennessee county more than 1%.
  - The outlines: U.S. Census Bureau TIGERweb, State_County MapServer layer 1 (counties), state 47, read at full
    resolution and simplified as one coverage by scripts/county_coverage.py, because the service's generalised answer
    holds self-crossing outlines for Tennessee. Both files are written from the same outlines, so an Eastern county's
    line is the same in each.

Writes data/reference/tn-eastern-time-counties.json: the thirty counties' names, GEOIDs and outlines (coordinates
rounded to 5 decimals). The other sixty-five counties keep Central time. Also writes data/reference/tn-counties.json,
all ninety-five counties in the shape of tx-counties.json, for the status build's county-aware name placement
(build/status.py COUNTY_STATES).

Run from the repository root:
  pipeline/.venv/bin/python scripts/tn_eastern_time_counties.py [--file counties.geojson --fetched-at ISO]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import county_coverage  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "reference" / "tn-eastern-time-counties.json"
ALL_OUT = ROOT / "data" / "reference" / "tn-counties.json"
EASTERN_COUNTIES = ("Anderson", "Blount", "Bradley", "Campbell", "Carter", "Claiborne", "Cocke", "Grainger", "Greene",
                    "Hamblen", "Hamilton", "Hancock", "Hawkins", "Jefferson", "Johnson", "Knox", "Loudon", "McMinn",
                    "Meigs", "Monroe", "Morgan", "Polk", "Rhea", "Roane", "Scott", "Sevier", "Sullivan", "Unicoi",
                    "Union", "Washington")
CFR = "49 CFR 71.5(d)"
CFR_URL = "https://www.law.cornell.edu/cfr/text/49/71.5"


def build(doc: dict, fetched_at: str, rows: list, pinched: list) -> dict:
    """The Eastern-time file: the thirty EASTERN_COUNTIES' rows (county_coverage.counties) in that order."""
    geoids = {f["properties"]["BASENAME"]: f["properties"]["GEOID"] for f in doc["features"]}
    missing = [n for n in EASTERN_COUNTIES if n not in geoids]
    if missing:
        raise SystemExit(f"counties missing from the TIGERweb answer: {missing}")
    by = {r["geoid"]: r for r in rows}
    return {
        "state": "TN",
        "zone": "America/New_York",
        "other_zone": "America/Chicago",
        "rule": (f"The Eastern-Central boundary in Tennessee ({CFR}) follows county lines from Kentucky to Georgia; the "
                 "thirty counties listed (East Tennessee) lie wholly east of it, in the Eastern zone. The other "
                 "sixty-five keep Central time; no county is split."),
        "law": {"cite": CFR, "url": CFR_URL, "read": "2026-11-07"},
        "checked_against": {"name": "U.S. DOT NTAD Time Zones",
                            "url": "https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/NTAD_Time_Zones/FeatureServer/0",
                            "read": "2026-11-07"},
        "source": county_coverage.source("TN", fetched_at, pinched),
        "counties": [by[geoids[n]] for n in EASTERN_COUNTIES],
    }


def all_counties(fetched_at: str, rows: list, pinched: list) -> dict:
    """The ninety-five counties' file, in name order."""
    return {"state": "TN",
            "rule": ("A report's county is the county its point lies in, or its own county field (TDEC's Events Report "
                     "gives no point); a water record's counties are those its box, padded by the name-match distance, "
                     "reaches."),
            "source": county_coverage.source("TN", fetched_at, pinched),
            "counties": sorted(rows, key=lambda r: r["county"])}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    doc, fetched_at = county_coverage.answer("TN", argv)
    rows, pinched = county_coverage.counties("TN", doc)
    county_coverage.write(OUT, build(doc, fetched_at, rows, pinched))
    county_coverage.write(ALL_OUT, all_counties(fetched_at, rows, pinched))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
