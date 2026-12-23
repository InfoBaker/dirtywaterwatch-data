"""Points from an agency's own map service for a list that gives none, by the list's own ids.

Some lists name each operation by the agency's id and give no coordinates, while the same agency publishes, in a
public ArcGIS layer of its own, a latitude and longitude for those ids. A reader of such a list, after reading the
list, asks the layer for its records' ids and takes each id's point under these rules (each a fixed word, counted in
the reader's notes):

Requests (through the shared transport, counted and paused like every request: operations.base.fetch). Each is one
POST of a form to the layer's query address, with the ids in lists of at most CHUNK joined by OR
(`ID in (...) OR ID in (...)`: a single list of more than 1,000 ids is refused by some services):
  1. the layer's own count of rows for those ids (returnCountOnly);
  2. the rows themselves: ONLY the id, the latitude, the longitude and the county field (outFields; no geometry).
     A row that holds any other column fails the read; nothing else of the layer is ever requested or kept.
The rows must be exactly the layer's count for the ids and the answer must not say it was cut short
(exceededTransferLimit): any difference fails the read with the fixed count failure (count_mismatch). A row whose
id is not one of those asked for, or is not a whole number, or that lacks one of the fields asked for (a field
present with a null is kept: no coordinate, counted), fails the read (malformed); a retyped field, or a field
missing from the answer's field list, fails it too (columns).

The join, per record (POINT_CASES):
  - an id with exactly one row, or several rows that give the same pair, takes that row's latitude and longitude;
  - an id with no row (NO_ROW) or with several rows that disagree (SEVERAL_ROWS) gets no point;
  - a pair that is no coordinate (a null, a zero, a latitude beyond 90 or a longitude beyond 180 degrees) is no point
    (NOT_A_COORDINATE);
  - the point is kept only inside the county the list names or within 500 m of its outline (operations.counties:
    the export's rule for EPA's point, with the same words), else no point;
  - a kept point carries the point_basis and point_method_as_written the reader names for the layer; point_words is
    the row's own word for what the point marks where a reader gives its rows one (a row's "words": Pennsylvania's
    sub-facility type, operations/pa_dep_cafo.py) and every row of the id gives the same, else null (Kentucky's and
    Mississippi's layers give no word of their own for a row's point).
A record that gets no point keeps point_basis none. The layer's county field is compared with the record's county
(folded as the county rule folds names) and only counted (COUNTY_DIFFERS); it never decides a point.
The log carries counts only, never an id, a name or a coordinate.
"""
from __future__ import annotations

import dataclasses
import json
import math

import requests

from operations import counties as COUNTIES
from operations.base import ReadError, check_fields, fetch
from operations.schema import operation

CHUNK = 900
NO_POINT = "operations without a point"         # the readers' own note, recounted once the points are given
KEPT = "points kept from the agency's map service"
NO_ROW = "ids without a row in the agency's map service"
SEVERAL_ROWS = "ids with rows that disagree in the agency's map service"
NOT_A_COORDINATE = "points in the agency's map service that are no coordinate"
COUNTY_DIFFERS = "ids whose county in the agency's map service differs from the list's"
# a point the county rule leaves out is counted under the county rule's own words (operations.counties), each
# prefixed so the reader's line says which point it was
PREFIX = "agency's point: "
POINT_CASES = (KEPT, NO_ROW, SEVERAL_ROWS, NOT_A_COORDINATE, *(PREFIX + w for w in COUNTIES.CASES))


@dataclasses.dataclass(frozen=True)
class Layer:
    """One agency layer: its query address and the names of the four fields asked for."""
    url: str                        # the layer's address (…/MapServer/0 or …/FeatureServer/0)
    id_field: str
    lat_field: str
    lon_field: str
    county_field: str
    id_kind: str = "int"            # the id field's declared kind (operations.base.ESRI): int, or number for a double

    @property
    def fields(self) -> tuple[str, ...]:
        return (self.id_field, self.lat_field, self.lon_field, self.county_field)

    @property
    def columns(self) -> dict:
        return {self.id_field: (self.id_kind, False), self.lat_field: ("number", True),
                self.lon_field: ("number", True), self.county_field: ("text", True)}


def where(layer: Layer, ids) -> str:
    """`ID in (…) OR ID in (…)`, the ids as whole numbers in lists of at most CHUNK, in ascending order."""
    nums = sorted({int(i) for i in ids})
    if not nums:
        raise ReadError("empty", "no ids to ask the map service for")
    return " OR ".join(f"{layer.id_field} in ({','.join(str(n) for n in nums[i:i + CHUNK])})"
                       for i in range(0, len(nums), CHUNK))


def post_form(ctx, url: str, data: dict) -> bytes:
    """One POST of a form through the shared transport (base.fetch: counted, paused, size-held, bot check recorded);
    a POST is sent once and never retried through a proxy."""
    send = ctx.get or requests.post

    def poster(u, **kw):
        return send(u, data=data, **kw)
    return fetch(dataclasses.replace(ctx, get=poster), url)


def _json(body: bytes) -> dict:
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the map service did not answer JSON") from e
    if not isinstance(d, dict):
        raise ReadError("not_json", "the map service's answer is not an object")
    if "error" in d:
        raise ReadError("refused", "the map service answered an error")
    return d


def _id(v) -> str | None:
    """A whole-number id as text ("2324" from 2324 or 2324.0), or None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v != int(v) or v < 1:
        return None
    return str(int(v))


def fetch_rows(ctx, layer: Layer, ids) -> tuple[list[dict], int]:
    """(the layer's rows for the ids, the layer's own count for them): two POSTs, checked (module docstring)."""
    w = where(layer, ids)
    query = f"{layer.url}/query"
    n = _json(post_form(ctx, query, {"where": w, "returnCountOnly": "true", "f": "json"})).get("count")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise ReadError("count_mismatch", "the map service's count is not a number")
    d = _json(post_form(ctx, query, {"where": w, "outFields": ",".join(layer.fields), "returnGeometry": "false",
                                     "f": "json"}))
    feats = d.get("features")
    if not isinstance(feats, list):
        raise ReadError("not_json", "the map service's answer holds no features list")
    check_fields(d.get("fields"), layer.columns)
    if d.get("exceededTransferLimit"):
        raise ReadError("count_mismatch", "the map service's answer says it was cut short")
    asked = {str(int(i)) for i in ids}
    rows = []
    for f in feats:
        a = f.get("attributes") if isinstance(f, dict) else None
        if not isinstance(a, dict):
            raise ReadError("not_json", "a row of the map service has no attributes")
        if not set(a) <= set(layer.fields):
            raise ReadError("columns", "a row of the map service holds a column the reader did not ask for")
        if not set(layer.fields) <= set(a):     # a key missing is no null: never read as "no coordinate"
            raise ReadError("malformed", "a row of the map service lacks a field the reader asked for")
        key = _id(a.get(layer.id_field))
        if key is None or key not in asked:
            raise ReadError("malformed", "a row of the map service is of an id the reader did not ask for")
        rows.append({"id": key, "lat": a.get(layer.lat_field), "lon": a.get(layer.lon_field),
                     "county": a.get(layer.county_field)})
    if len(rows) != n:
        raise ReadError("count_mismatch", f"{len(rows)} rows from the map service where it states {n}")
    return rows, n


def coordinate(lat, lon) -> bool:
    """A pair that is a coordinate: two finite numbers, neither zero, latitude within 90 and longitude within 180."""
    ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v != 0
             for v in (lat, lon))
    return ok and -90 <= lat <= 90 and -180 <= lon <= 180


def give_points(records: list, rows: list[dict], basis: str, method=None) -> tuple[list, dict]:
    """(the records, each with the layer's point where the rules of the module docstring give one; the counts by
    fixed word). A record that already has a point is kept as it is."""
    from build.status import county_key
    by_id: dict[str, list] = {}
    for row in rows:
        by_id.setdefault(row["id"], []).append(row)
    tally: dict[str, int] = {}
    cache: dict = {}

    def count(word):
        tally[word] = tally.get(word, 0) + 1
    out = []
    for r in records:
        got = by_id.get(r["source_key"], [])
        if got and any(isinstance(g["county"], str) and g["county"].strip() for g in got) and r.get("county_as_written"):
            if any(county_key(g["county"]) != county_key(r["county_as_written"]) for g in got):
                count(COUNTY_DIFFERS)
        if r.get("lat") is not None:
            out.append(r)
            continue
        pairs = {(g["lat"], g["lon"]) for g in got}
        if not got:
            count(NO_ROW)
        elif len(pairs) > 1:
            count(SEVERAL_ROWS)
        else:
            lat, lon = pairs.pop()
            if not coordinate(lat, lon):
                count(NOT_A_COORDINATE)
            elif (miss := COUNTIES.county_miss(r["state"], r.get("county_as_written"), lat, lon, cache)) is not None:
                count(PREFIX + miss)
            else:
                fields = {k: v for k, v in r.items() if k not in ("operation_id", "source_id", "source_key", "state",
                                                                  "point_outside_box", "point_not_a_coordinate")}
                words = {g.get("words") for g in got}
                fields.update(lat=lat, lon=lon, point_basis=basis, point_words=words.pop() if len(words) == 1 else None,
                              point_method_as_written=method)
                out.append(operation(r["source_id"], r["source_key"], r["state"], **fields))
                count(KEPT)
                continue
        out.append(r)
    return out, tally


def with_points(ctx, layer: Layer, basis: str, records: list, notes: dict, method=None) -> tuple[list, dict]:
    """A reader's records with the layer's points (fetch_rows, give_points), and its notes with the counts of the
    join and NO_POINT recounted: the operations left without a point."""
    got, _n = fetch_rows(ctx, layer, [r["source_key"] for r in records])
    records, tally = give_points(records, got, basis, method)
    notes = {**{k: v for k, v in notes.items() if k != NO_POINT}, **tally,
             NO_POINT: sum(1 for r in records if r["lat"] is None)}
    return records, {k: n for k, n in notes.items() if n}
