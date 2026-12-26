"""County outlines for the eleven states whose generalised TIGERweb answer holds self-crossing outlines: Colorado,
Idaho, Louisiana, Minnesota, Montana, New York, North Dakota, Oklahoma, South Carolina, Tennessee and Texas; and for
the twelve states whose county files only the farm name test reads (FARM_STATES, scripts/farm_counties.py).

The source is the U.S. Census Bureau's TIGERweb, State_County MapServer layer 1 (counties), read at full resolution
(no maxAllowableOffset), one request a state. The checks: the Census county count; every GEOID five digits, unique and
beginning with the state's FIPS; every outline as received valid and not empty; the state's outlines a valid coverage
(no overlap, every shared line matched) whose union is one polygon with no hole (an enclosed gap of any size, or a
county apart from the rest, stops the script), save the parts APART names for a state (New York County's Liberty
Island and its part of Ellis Island, in New Jersey's waters; California's Channel and Farallon Islands) and the holes
GAPS names (those two islands in New Jersey's union). The union check cannot see a notch open to the outside
along the state line; only the state's own outline could show one. A failed check stops the script. The one exception
is an outline whose only fault is one ring touching itself at one point (Tennessee's Roane County): it is written as
the same area in valid form, a shell and a hole touching it at that point, when the two differ by less than 1 square
metre, and the file's source says so.

The outlines are then simplified together by GEOS's coverage simplification at 0.0002 degree, so each line two
counties share is simplified once and both keep it, and rounded to 5 decimals (at 4, outlines in Colorado, Idaho,
Minnesota and Montana become invalid again). The rounded outlines are checked again, and their union must cover the
area received within 0.05%.

The state scripts call it: mountain_counties.py (CO, MT), id_counties.py, la_counties.py, mn_counties.py,
nd_counties.py, ny_counties.py, nv_ok_counties.py (OK), sc_counties.py, tn_eastern_time_counties.py and
tx_counties.py. Run with a state code, it runs that state's script, so each file has one writer.

Run from the repository root:
  pipeline/.venv/bin/python scripts/county_coverage.py CO|ID|LA|MN|MT|ND|NY|OK|SC|TN|TX [--file counties.geojson
      --fetched-at ISO]
"""
from __future__ import annotations

import importlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from al_counties import HEADERS  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATES = {"CO": ("08", 64), "ID": ("16", 44), "LA": ("22", 64), "MN": ("27", 87), "MT": ("30", 56),
          "ND": ("38", 53), "NY": ("36", 62), "OK": ("40", 77), "SC": ("45", 46), "TN": ("47", 95), "TX": ("48", 254)}
# the twelve states whose county files the farm name test alone reads (scripts/farm_counties.py): FIPS and the Census
# county count (Virginia's 133 are its 95 counties and 38 independent cities)
FARM_STATES = {"CA": ("06", 58), "GA": ("13", 159), "IL": ("17", 102), "MA": ("25", 14), "MD": ("24", 24),
               "MI": ("26", 83), "NC": ("37", 100), "NE": ("31", 93), "NJ": ("34", 21), "VA": ("51", 133),
               "VT": ("50", 14), "WA": ("53", 39)}
STATES.update(FARM_STATES)
# parts of a state's counties apart from the rest, by the Census outlines: New York County's Liberty Island and its part
# of Ellis Island lie in New Jersey's waters
APART = {"NY": 2, "CA": 6}         # California: the Channel Islands of four counties and San Francisco's Farallon Islands
# enclosed gaps in a state's union, by the Census outlines: New Jersey's waters hold New York County's Liberty Island and
# its part of Ellis Island (the two parts APART names for New York)
GAPS = {"NJ": 2}
# the script that writes each state's file, and the arguments that name the state to it
SCRIPTS = {"CO": ("mountain_counties", ["CO"]), "MT": ("mountain_counties", ["MT"]), "ID": ("id_counties", []),
           "LA": ("la_counties", []), "MN": ("mn_counties", []), "ND": ("nd_counties", []), "NY": ("ny_counties", []),
           "OK": ("nv_ok_counties", ["ok"]), "SC": ("sc_counties", []), "TN": ("tn_eastern_time_counties", []),
           "TX": ("tx_counties", []), **{st: ("farm_counties", [st]) for st in FARM_STATES}}
TOLERANCE = 0.0002
DECIMALS = 5
PINCH_M2 = 1.0
AREA_CHANGE = 0.0005        # the state's area after simplification and rounding: within 0.05% of the area received
SOURCE_NAME = "U.S. Census Bureau TIGERweb, State_County layer 1"
GENERALISED = ("The full outlines, simplified by shapely's coverage simplification at 0.0002 degree (each line two "
               "counties share simplified once), coordinates rounded to 5 decimals.")
RULE = ("A report's county is the county whose outline holds its point, else the county its own record names; a water "
        "record's counties are those its box, padded by the name-match distance, reaches.")


def url(fips: str) -> str:
    """The full-resolution query of one state's counties (no maxAllowableOffset)."""
    return ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
            f"?where=STATE%3D%27{fips}%27&outFields=NAME,GEOID,BASENAME&returnGeometry=true&outSR=4326&f=geojson")


def answer(st: str, argv: list) -> tuple[dict, str]:
    """(the state's TIGERweb answer, its fetch time): from --file with --fetched-at, else one request."""
    if "--file" in argv:
        if "--fetched-at" not in argv:
            raise SystemExit("--file needs --fetched-at, the time the answer was read")
        doc = json.loads(Path(argv[argv.index("--file") + 1]).read_text())
        return doc, argv[argv.index("--fetched-at") + 1]
    import requests
    r = requests.get(url(STATES[st][0]), headers=HEADERS, timeout=(20, 900))
    r.raise_for_status()
    return r.json(), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _round(coords):
    if isinstance(coords[0], (int, float)):
        return [round(coords[0], DECIMALS), round(coords[1], DECIMALS)]
    return [_round(c) for c in coords]


def _position(p) -> bool:
    return (isinstance(p, (list, tuple)) and len(p) >= 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in p))


def _shape(label: str, geometry: dict):
    """The outline as a shapely geometry; SystemExit when it is not a polygon or a multipolygon, when it or one of its
    parts has no ring, or when a ring is not closed, has fewer than four positions or holds a position that is not a
    pair of numbers."""
    from shapely.geometry import shape
    if not isinstance(geometry, dict) or geometry.get("type") not in ("Polygon", "MultiPolygon"):
        raise SystemExit(f"{label}: the outline is not a polygon")
    c = geometry.get("coordinates")
    polygons = [c] if geometry["type"] == "Polygon" else c
    if not isinstance(polygons, list) or not polygons or any(not isinstance(p, list) or not p for p in polygons):
        raise SystemExit(f"{label}: the outline or a part of it is empty")
    for ring in (r for p in polygons for r in p):
        if (not isinstance(ring, list) or len(ring) < 4 or not all(_position(p) for p in ring)
                or list(ring[0]) != list(ring[-1])):
            raise SystemExit(f"{label}: a ring of the outline is not closed, has fewer than four positions or holds a "
                             "position that is not a pair of numbers")
    try:
        g = shape(geometry)
    except (ValueError, TypeError, IndexError) as e:
        raise SystemExit(f"{label}: the outline cannot be read ({e})")
    if g.is_empty:
        raise SystemExit(f"{label}: the outline is empty")
    return g


def _polygons(g) -> list:
    """The polygons of a polygon or multipolygon."""
    return list(getattr(g, "geoms", [g]))


def _positions(ring) -> list:
    """A ring's positions, its closing one left out."""
    import shapely
    return [tuple(p) for p in shapely.get_coordinates(ring).tolist()][:-1]


def _one_touch(ring):
    """(the position, the two rings) where the ring touches itself, when that is the ring's one fault: exactly one
    position appears twice and no other more than once, and the ring split there gives two closed rings, each with at
    least four positions, an area and no fault of its own. None otherwise (two touches, an out-and-back spike, a
    retraced segment, a crossing)."""
    from collections import Counter

    from shapely.geometry import LinearRing, Polygon
    pts = _positions(ring)
    seen = Counter(pts)
    twice = [p for p, n in seen.items() if n > 1]
    if len(twice) != 1 or seen[twice[0]] != 2:
        return None
    i, j = [k for k, p in enumerate(pts) if p == twice[0]]
    parts = (pts[i:j] + [pts[i]], pts[j:] + pts[:i] + [pts[j]])
    for part in parts:
        if len(part) < 4:
            return None
        r = LinearRing(part)
        if not (r.is_valid and r.is_simple) or Polygon(r).area == 0:
            return None
    return twice[0], parts


def _split_form(g, at: tuple, parts: tuple):
    """The outline with the one ring at `at` ((polygon, ring): ring 0 is the shell) replaced by its two parts, every
    other ring kept in its role. A shell's two parts become a shell and a hole when one lies inside the other, else two
    polygons touching at the point, each keeping the holes it covers (a hole inside neither stays with the first, where
    it leaves the outline invalid); a hole's two parts become two holes."""
    from shapely.geometry import MultiPolygon, Polygon
    out = []
    for pi, p in enumerate(_polygons(g)):
        shell, holes = list(p.exterior.coords), [list(h.coords) for h in p.interiors]
        if pi != at[0]:
            out.append(Polygon(shell, holes))
        elif at[1] > 0:
            out.append(Polygon(shell, holes[:at[1] - 1] + list(parts) + holes[at[1]:]))
        else:
            a, b = Polygon(parts[0]), Polygon(parts[1])
            if a.covers(b):
                out.append(Polygon(parts[0], [parts[1]] + holes))
            elif b.covers(a):
                out.append(Polygon(parts[1], [parts[0]] + holes))
            else:
                in_b = [b.covers(Polygon(h)) for h in holes]
                out.append(Polygon(parts[0], [h for h, x in zip(holes, in_b) if not x]))
                out.append(Polygon(parts[1], [h for h, x in zip(holes, in_b) if x]))
    return out[0] if len(out) == 1 else MultiPolygon(out)


def _pinch(label: str, g):
    """(the outline in valid form, the point) when the received outline's one fault is one ring touching itself at one
    position (_one_touch). The valid form is built from that split alone (_split_form) and must itself be valid, so a
    hole outside its shell or across it, or any other fault, still stops the script. As a cross-check, the valid form
    must cover the same area as the received outline (the difference of the two areas as their rings give them) and as
    GEOS's own repair (make_valid, method "structure"; the symmetric difference), each under PINCH_M2 in a local metre
    frame. When GEOS's repair holds exactly the split form's rings, it is the one returned (the same outline, its rings
    in GEOS's order). SystemExit otherwise."""
    import shapely
    from shapely.errors import GEOSException
    why = shapely.is_valid_reason(g)
    if not why.startswith("Ring Self-intersection"):
        raise SystemExit(f"{label}: the outline as received is invalid ({why})")
    rings = [((pi, ri), r) for pi, p in enumerate(_polygons(g)) for ri, r in enumerate((p.exterior, *p.interiors))]
    faulty = [(at, r) for at, r in rings if not (r.is_valid and r.is_simple)]
    touch = _one_touch(faulty[0][1]) if len(faulty) == 1 else None
    if touch is None:
        raise SystemExit(f"{label}: the outline as received is invalid ({why}), and its fault is not one ring touching "
                         "itself at one point")
    point, parts = touch
    built = _split_form(g, faulty[0][0], parts)
    if built.is_empty or not built.is_valid:
        raise SystemExit(f"{label}: the outline as received touches itself ({why}), and written with that touch split "
                         f"it is still invalid ({shapely.is_valid_reason(built)})")
    fixed = shapely.make_valid(g, method="structure")
    try:
        diff = shapely.symmetric_difference(built, fixed)
    except GEOSException as e:
        raise SystemExit(f"{label}: the outline as received touches itself ({why}); its valid form cannot be compared "
                         f"({e})")
    lat = (g.bounds[1] + g.bounds[3]) / 2
    sy = 111_000.0
    m2 = max(diff.area, abs(built.area - g.area)) * sy * sy * math.cos(math.radians(lat))
    if m2 >= PINCH_M2:
        raise SystemExit(f"{label}: the outline as received touches itself ({why}); its valid form differs by "
                         f"{m2:.1f} square metres")
    # GEOS's repair, when it is ring for ring the split form, is written in its own ring order and starting points
    same = shapely.equals_exact(shapely.normalize(fixed), shapely.normalize(built), 0)
    return (fixed if same else built), f"{point[0]!r} {point[1]!r}"


def _one_area(st: str, geoms, when: str) -> float:
    """The area of the union of the state's outlines (a valid coverage), when that union is one polygon with no hole,
    or one polygon and the parts APART names for the state, with the holes GAPS names for it; SystemExit otherwise: an
    enclosed gap of any size leaves a hole, and counties that do not meet leave two parts."""
    import shapely
    u = shapely.coverage_union_all(geoms)
    parts = list(getattr(u, "geoms", [u]))
    holes = sum(len(p.interiors) for p in parts if p.geom_type == "Polygon")
    if len(parts) != 1 + APART.get(st, 0) or any(p.geom_type != "Polygon" for p in parts) or holes != GAPS.get(st, 0):
        raise SystemExit(f"{st}'s outlines {when} do not make one area: their union has {len(parts)} part(s) and "
                         f"{holes} enclosed gap(s)")
    return u.area


def counties(st: str, doc: dict) -> tuple[list, list]:
    """([{"county", "geoid", "geometry"}] in GEOID order, the names of the counties whose outline as received touched
    itself at one point and is written in valid form). SystemExit when a check fails."""
    import shapely
    from shapely.geometry import mapping
    fips, count = STATES[st]
    feats = sorted(doc.get("features") or [], key=lambda f: str((f.get("properties") or {}).get("GEOID")))
    if len(feats) != count:
        raise SystemExit(f"{len(feats)} counties in the TIGERweb answer, not {st}'s {count}")
    geoids = [(f.get("properties") or {}).get("GEOID") for f in feats]
    wrong = [g for g in geoids if not (isinstance(g, str) and len(g) == 5 and g.isdigit() and g.startswith(fips))]
    if wrong:
        raise SystemExit(f"GEOIDs that are not five digits beginning {fips} in {st}'s answer: {wrong}")
    if len(set(geoids)) != len(geoids):
        raise SystemExit(f"a GEOID given twice in {st}'s answer")
    names = [f["properties"].get("NAME") for f in feats]
    if not all(isinstance(n, str) and n.strip() for n in names):
        raise SystemExit(f"a county with no name in {st}'s answer")
    geoms, pinched = [], []
    for f, name, geoid in zip(feats, names, geoids):
        label = f"{name} ({geoid})"
        g = _shape(label, f.get("geometry"))
        if not g.is_valid:
            g, point = _pinch(label, g)
            print(f"{label}: the outline as received touches itself at one point ({point}); written as the same area "
                  "in valid form")
            pinched.append(name)
        geoms.append(g)
    if not shapely.coverage_is_valid(geoms):
        raise SystemExit(f"{st}'s outlines as received are not a valid coverage (an overlap or an unmatched shared line)")
    before = _one_area(st, geoms, "as received")
    rows = []
    for name, geoid, g in zip(names, geoids, shapely.coverage_simplify(geoms, TOLERANCE)):
        m = mapping(g)
        rows.append({"county": name, "geoid": geoid,
                     "geometry": {"type": m["type"], "coordinates": _round(m["coordinates"])}})
    rebuilt = []
    for r in rows:
        label = f"{r['county']} ({r['geoid']})"
        g = _shape(label, r["geometry"])
        if not g.is_valid:
            raise SystemExit(f"{label}: the simplified, rounded outline is invalid ({shapely.is_valid_reason(g)})")
        rebuilt.append(g)
    if not shapely.coverage_is_valid(rebuilt):
        raise SystemExit(f"{st}'s simplified, rounded outlines are not a valid coverage")
    after = _one_area(st, rebuilt, "simplified and rounded")
    if abs(after - before) > AREA_CHANGE * before:
        raise SystemExit(f"{st}'s simplified, rounded outlines cover {after / before - 1:+.4%} of the area received, "
                         f"more than {AREA_CHANGE:.2%} apart")
    return rows, pinched


def source(st: str, fetched_at: str, pinched: list) -> dict:
    """The file's source block: the query read, its fetch time, how the outlines were simplified and, when one was,
    which outline was written in valid form."""
    out = {"name": SOURCE_NAME, "url": url(STATES[st][0]), "fetched_at": fetched_at, "generalised": GENERALISED}
    if pinched:
        out["as_received"] = " ".join(f"{n}'s outline as received touches itself at one point; it is written as the "
                                      "same area in valid form." for n in pinched)
    return out


def document(st: str, doc: dict, fetched_at: str, rule: str = RULE) -> dict:
    """The state's county file: {"state", "rule", "source", "counties"}, counties in GEOID order."""
    rows, pinched = counties(st, doc)
    return {"state": st, "rule": rule, "source": source(st, fetched_at, pinched), "counties": rows}


def write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(f"{len(doc['counties'])} counties -> {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


def run(st: str, argv: list, rule: str = RULE) -> int:
    """Read the state's answer (--file and --fetched-at, else one request), build its file and write it."""
    doc, fetched_at = answer(st, argv)
    write(ROOT / "data" / "reference" / f"{st.lower()}-counties.json", document(st, doc, fetched_at, rule))
    return 0


def main(argv) -> int:
    st = (argv[0] if argv else "").upper()
    if st not in SCRIPTS:
        raise SystemExit(f"a state code, one of {' '.join(SCRIPTS)}")
    module, args = SCRIPTS[st]
    return importlib.import_module(module).main(args + list(argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
