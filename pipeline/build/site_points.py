"""Cited points for the places advisories name but give no point of (build/status.py, the site-point marker).

Some agencies name the place an advisory is for and give no coordinates: Wyoming's bulletins ("Wind River: Lower
Campground"), Nevada's Office of State Epidemiology ("Eagle Wash and Placer Cove" of Lake Mohave), Long Beach's
station table ("B-14 Alamitos-Bay Shore Float"), Orange County's notices ("Seal Beach - ... of 14th Street"). On a bay,
a river, a lake of 50 km2 or more, or for part of a water (status.part_of_water), such an advisory is drawn only at its
own point, so without one it showed nothing (found 2026-12-10). This table gives each such place a point from a public
source that names the same place: the agency's own station list in the State Water Board's Beach Watch table, a USGS
GNIS feature, an agency's access point, or an OpenStreetMap feature. The point is ours, labelled with its source; the
record keeps the fields as the source wrote them (lat and lon stay empty), and the marker says how it was placed.

An entry matches a record of its source when every `match` field of the record's raw equals the entry's (case and
spacing ignored; a dotted name reads a nested field) and every `contains` pattern is found in its field. `near` is
checked by the status build: the point must lie within SITE_POINT_M of each water it marks, so a record placed on
another water of the name never gets this marker. `off_water` marks a place that is not on the water the record is
placed on: Orange County's ocean advisory at Aliso Creek's mouth is placed on the creek by name, and its marker is for
the beach, never the creek (reaches, not whole rivers: a shore notice is never a point along a creek's line).

Read 2026-12-10: Beach Watch's station list (data.ca.gov package beach-water-quality-postings-and-closures, resource
d5cd6a23-829c-426d-a63e-689a55a3db9c, Station_UpperLat/Station_UpperLon as the agency entered them, ODC-By); The
National Map's geonames service (carto.nationalmap.gov, layers Other Hydrographic Features and Streams (Mouth));
Wyoming Game and Fish Department's river access points (All_River_Access_Points); OpenStreetMap (ODbL) through the
Overpass API and the OSM API. A place no public source names (Boysen's Brannon, Cottonwood, Fremont Bay, Marina,
Sandy Hills and South Muddy campgrounds and North Swim Beach; Pathfinder's Diabase Marina; Colorado Lagoon's two
stations, whose Beach Watch names differ from the city's table) has no entry and stays listed with its water.
"""
from __future__ import annotations

import re

SITE_POINT_M = 1000          # the most a site point may lie from a water it marks (box or outline), in metres

# each basis reads after "the marker is at" (status.SITE_POINT_WHY), the text a map popup shows
BEACH_WATCH = ("station {sid}, “{name}”{beach}, as {agency} entered it in the State Water Board's Beach Watch station "
               "list (data.ca.gov)")
LB_AGENCY = "the City of Long Beach Health and Human Services"
OC_AGENCY = "the Orange County Environmental Health Division"
BOYSEN_PAGE = ("Boysen State Park's page lists “{name}” among its toxin advisory locations")


def _lb(sid: str, name: str, lat: float, lon: float, bw_name: str | None = None) -> dict:
    """A Long Beach station: matched by the city's station id and the name the city's table gives it (a station whose
    Beach Watch name differs from the city's has no entry); the basis quotes Beach Watch's name."""
    return {"match": {"station_id": sid, "row.name": name}, "lat": lat, "lon": lon,
            "basis": BEACH_WATCH.format(agency=LB_AGENCY, sid=sid, name=bw_name or name, beach="")}


SITE_POINTS: dict[str, list[dict]] = {
    "wy-deq-hcb-bulletins": [
        {"match": {"water": "Wind River", "location": "Lower Campground"}, "lat": 43.44095, "lon": -108.17259,
         "basis": "Lower Wind River Campground, Boysen State Park (OpenStreetMap way 246554972, its center); "
                  + BOYSEN_PAGE.format(name="Wind River Lower Campground")},
        {"match": {"water": "Wind River", "location": "Upper Campground"}, "lat": 43.43144, "lon": -108.17875,
         "basis": "Upper Wind River Campground, Boysen State Park (OpenStreetMap way 246554991, its center); "
                  + BOYSEN_PAGE.format(name="Wind River Upper Campground")},
        {"match": {"water": "Wind River", "location": "Below Dam"}, "lat": 43.42237, "lon": -108.17910,
         "basis": "the Wyoming Game and Fish Department's river access point “Below Boysen Dam” (BHW1); "
                  + BOYSEN_PAGE.format(name="Wind River Below Dam")},
        {"match": {"water": "Boysen Reservoir", "location": "Tamarask Campground"}, "lat": 43.39207,
         "lon": -108.16026,
         "basis": "Tamarask Campground, Boysen State Park (OpenStreetMap way 246554990, its center)"},
        {"match": {"water": "Boysen Reservoir", "location": "Tough Creek Campground"}, "lat": 43.32800,
         "lon": -108.14831,
         "basis": "Tough Creek Campground, Boysen State Park (OpenStreetMap relation 22989788, its center)"},
        {"match": {"water": "Granite Reservoir", "location": "West Causeway"}, "lat": 41.17699, "lon": -105.24541,
         "basis": "the west causeway, where Granite Springs Road runs along the reservoir's west end between Curt Gowdy "
                  "State Park's South Causeway and North Causeway campgrounds (OpenStreetMap way 1359674161, its point "
                  "nearest the water; ways 1184843592 and 1184843602); the park's page posts the advisory at "
                  "“Granite Springs Reservoir: West Causeway”"},
    ],
    "nv-ose-hab-reports": [
        {"match": {"water": "Lake Mohave", "part": "Placer Cove"}, "lat": 35.70555, "lon": -114.70665,
         "basis": "Placer Cove, USGS GNIS feature 863704 (bay, Clark County, Nevada)"},
        {"match": {"water": "Lake Mohave", "part": "Eagle Wash"}, "lat": 35.70777, "lon": -114.70804,
         "basis": "the mouth of Eagle Wash, USGS GNIS feature 840252 (stream, Clark County, Nevada)"},
        # the county's other Cottonwood Cove (GNIS 849327, 36.297 -114.373) is on Lake Mead
        {"match": {"water": "Lake Mohave", "part": "Cottonwood Cove"}, "lat": 35.49250, "lon": -114.68332,
         "basis": "Cottonwood Cove, USGS GNIS feature 839736 (bay, Clark County, Nevada)"},
    ],
    "ca-long-beach-water-quality": [
        _lb("B-5", "5th Place-Beach", 33.76393, -118.17843),
        _lb("B-56", "10th Place-Beach", 33.76345, -118.17362),
        _lb("B-60", "Molino Ave-Beach", 33.76135, -118.16245),
        _lb("B-7", "Coronado Ave-Beach", 33.75956, -118.15494),
        _lb("B-8", "W/Side of Belmont Pier", 33.75786, -118.14852, "W/side of Belmont Pier"),
        _lb("B-9", "Prospect Ave-Beach", 33.75641, -118.14418),
        _lb("B-64", "Granada Ave-Beach", 33.75500, -118.14038),
        _lb("B-10", "55th Place-Beach", 33.75012, -118.12993),
        _lb("B-11", "72nd Place-Beach", 33.74454, -118.11916),
        _lb("B-31", "56th Place-On Bayside", 33.75119, -118.12645),
        _lb("B-14", "Alamitos-Bay Shore Float", 33.75447, -118.13204, "Alamitos-Bay shore Float"),
        _lb("B-67", "2nd St Bridge & Bayshore", 33.75806, -118.13022),
        _lb("B-22", "Mothers' Beach", 33.75965, -118.11916),
    ],
    "ca-ocbeachinfo": [
        # the notice's own text, "Seal Beach – 150 feet upcoast and 150 feet downcoast of 14th Street" (raw.area is
        # written only since 2026-12-10, so a record read before then is matched by its text too)
        {"match": {}, "contains": {"row.extent": r"^Seal Beach\s+[–—-]\s+.*\b14th Street\b"},
         "lat": 33.73664, "lon": -118.10214,
         "basis": BEACH_WATCH.format(agency=OC_AGENCY, sid="OSB04", name="14th Street", beach=" at Seal Beach Surfside")},
        {"match": {}, "contains": {"row.extent": r"^Laguna Beach\s+[–—-]\s+.*\bAliso Creek\b"},
         "lat": 33.51051, "lon": -117.75286, "off_water": True,
         "basis": BEACH_WATCH.format(agency=OC_AGENCY, sid="C1", name="Aliso Creek Mouth",
                                     beach=" at Aliso County Beach")},
    ],
}


def _field(raw, path: str):
    for k in path.split("."):
        raw = raw.get(k) if isinstance(raw, dict) else None
    return raw


def _norm(v) -> str:
    return " ".join(str(v or "").replace("’", "'").casefold().split())


def site_point(ev: dict) -> dict | None:
    """The table's entry for the place an advisory names, or None (no entry, or a record of another source)."""
    raw = ev.get("raw") if isinstance(ev.get("raw"), dict) else {}
    for e in SITE_POINTS.get(ev.get("source_id"), ()):
        if all(_norm(_field(raw, k)) == _norm(v) for k, v in e["match"].items()) and all(
                re.search(p, str(_field(raw, k) or ""), re.I) for k, p in (e.get("contains") or {}).items()):
            return e
    return None
