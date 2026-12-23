"""Mississippi's 82 counties with their outlines, for the county check of the facility points that EPA's permit file
gives the records of Mississippi's list of animal feeding operations (pipeline/export/operations.py, EPA_POINT_COUNTIES).

The department's list gives each operation's county and no point; a record takes the facility location in EPA's
ICIS-NPDES permit file for its permit number only when that point lies in the county the list names. The outlines:
U.S. Census Bureau TIGERweb, State_County MapServer layer 1 (counties), state 28, generalised by the service to 0.001
degree, as scripts/al_counties.py reads Alabama's.

Writes data/reference/ms-counties.json: each county's name, GEOID and outline (coordinates rounded to 4 decimals, as
the other states' county files: public Census boundaries).

Run from the repository root:
  pipeline/.venv/bin/python scripts/ms_counties.py [--file counties.geojson --fetched-at 2026-12-23T00:00:00Z]
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from al_counties import HEADERS, _round  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "reference" / "ms-counties.json"
URL = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
       "?where=STATE%3D%2728%27&outFields=NAME,GEOID,BASENAME&returnGeometry=true&maxAllowableOffset=0.001"
       "&outSR=4326&f=geojson")


def build(doc: dict, fetched_at: str) -> dict:
    feats = sorted(doc["features"], key=lambda f: f["properties"]["GEOID"])
    if len(feats) != 82 or any(not f["properties"]["GEOID"].startswith("28") for f in feats):
        raise SystemExit(f"{len(feats)} counties in the TIGERweb answer, not Mississippi's 82")
    return {"state": "MS",
            "rule": ("A report's county is the county whose outline holds its point, else the county its own record "
                     "names; a water record's counties are those its box, padded by the name-match distance, reaches."),
            "source": {"name": "U.S. Census Bureau TIGERweb, State_County layer 1", "url": URL, "fetched_at": fetched_at},
            "counties": [{"county": f["properties"]["NAME"], "geoid": f["properties"]["GEOID"],
                          "geometry": {"type": f["geometry"]["type"], "coordinates": _round(f["geometry"]["coordinates"])}}
                         for f in feats]}


def main(argv) -> int:
    if "--file" in argv:
        doc = json.loads(Path(argv[argv.index("--file") + 1]).read_text())
        fetched_at = argv[argv.index("--fetched-at") + 1] if "--fetched-at" in argv else "from file"
    else:
        r = requests.get(URL, headers=HEADERS, timeout=(20, 600))
        r.raise_for_status()
        doc = r.json()
        fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.write_text(json.dumps(build(doc, fetched_at), separators=(",", ":")) + "\n")
    print(f"82 counties -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
