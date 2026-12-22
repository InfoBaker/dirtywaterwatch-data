"""The feeding-operation record and its check.

One record per operation per source, kept in the operations state (data/build/operations/<source_id>.json, not in
git). A reader builds its records with `operation()` and every record passes `check_operation()` before a read is
kept; a record that fails stops the read (the last good read stays).

The record
  operation_id        "<source_id>:<source_key>", the source's own key, never a row number
  source_id, source_key, state (the list's state, two letters)
  name_as_written, address_as_written, town_as_written, county_as_written
                      text exactly as the source wrote it: trailing blanks trimmed, nothing else changed; a blank
                      field (or the source's own blank marker, named by the reader) is null
  address_basis       "location" when the source labels the address as the operation's own place, "not_stated" when
                      it does not say whose address it is; null with no address
  lat, lon            the source's point, both or neither, numbers as the source gives them
  point_basis         what the point marks, from the source's own field or documentation (POINT_BASIS)
  point_words         the source's own words for the reference point, as written (null when it has none)
  point_method_as_written  the source's own words for how the point was made, as written
  point_outside_box   true when the point lies outside the state's box (STATE_BOX): kept as the source gives it and
                      counted in the reader's log, never moved
  point_not_a_coordinate  true when the source's pair is no coordinate (a latitude beyond 90 degrees): the record
                      has no point (point_basis none) and is counted in the reader's log; the pair is never repaired
  types_as_written    only when the source's rows for the operation give different types: each as written (and
                      type_as_written null); a single type is type_as_written alone
  animals_as_written  [{"label", "kind", "count"}]: the source's own label for the number, the kind as written, the
                      number as the source gives it
  animal_units_as_written, size_as_written, type_as_written
  permits             [{"number", "kind_as_written", "status_as_written", "dates_as_written", ...}] (PERMIT_KEYS)
  status_as_written, dates_as_written ({the source's own label: the date as written, or as a UTC date for a service
                      that gives epoch milliseconds})
  receiving_water_as_written, record_url, link_ids ({name: id or [ids]}), source_updated, read_at
  norm                {"family", "status", "class_as_listed"}: for filtering only (FAMILIES, STATUSES)
  key_basis           only for a source whose key is not a field of its own (none of the first readers)

Owner and contact fields a list carries beside the operation's own (a contact person, a title, a mailing address, a
telephone number, an e-mail address) are never part of the record: no key holds them, and a value that reads as a
telephone number or an e-mail address fails the check.
"""
from __future__ import annotations

import math
import re

POINT_BASIS = ("site", "entrance", "feature", "address_match", "section", "epa_facility", "not_stated", "none")
FAMILIES = ("cattle", "swine", "poultry", "other", "mixed", "not_stated")
STATUSES = ("in_force", "not_in_force", "not_stated")
ADDRESS_BASIS = ("location", "not_stated")

# [west, south, east, north] in degrees, each state's extent (U.S. Census Bureau TIGER/Line state boundaries) widened
# by 0.05 degree for points on a border. A state is added here with its first reader.
STATE_BOX = {
    "IA": (-96.69, 40.32, -90.09, 43.55),
    "CA": (-124.53, 32.48, -114.08, 42.06),
    "MT": (-116.10, 44.31, -103.99, 49.05),
    "MN": (-97.29, 43.45, -89.44, 49.43),
    "MO": (-95.82, 35.94, -89.05, 40.66),
}

TEXT_KEYS = ("name_as_written", "address_as_written", "town_as_written", "county_as_written", "point_words",
             "point_method_as_written", "size_as_written", "type_as_written", "status_as_written",
             "receiving_water_as_written", "record_url", "source_updated")
KEYS = ("operation_id", "source_id", "source_key", "state", "name_as_written", "address_as_written", "address_basis",
        "town_as_written", "county_as_written", "lat", "lon", "point_basis", "point_words", "point_method_as_written",
        "point_outside_box", "animals_as_written", "animal_units_as_written", "size_as_written", "type_as_written",
        "permits", "status_as_written", "dates_as_written", "receiving_water_as_written", "record_url", "link_ids",
        "source_updated", "read_at", "norm", "key_basis", "point_not_a_coordinate", "types_as_written")
OPTIONAL = ("point_outside_box", "key_basis", "point_method_as_written", "point_not_a_coordinate", "types_as_written")
REQUIRED = tuple(k for k in KEYS if k not in OPTIONAL)
PERMIT_KEYS = ("number", "type_as_written", "kind_as_written", "status_as_written", "dates_as_written", "measure_id",
               "order_number_as_written", "npdes_number_as_written")
ANIMAL_KEYS = ("label", "kind", "count")
NORM_KEYS = ("family", "status", "class_as_listed")

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# a North American telephone number in any common written form: ten digits run together or split by any run of
# blanks, dots, hyphens or slashes, the area code in parentheses with or without blanks, a leading 1 or +1; digits
# that run on from letters (an agency's site id such as AREA0000000001) are not read as one
PHONE = re.compile(r"(?<![\dA-Za-z+])(?:\+?1[\s./-]*)?(?:\(\s*\d{3}\s*\)[\s./-]*|\d{3}[\s./-]*)\d{3}[\s./-]*\d{4}(?!\d)")
TIME_KEYS = ("read_at", "source_updated")     # times the pipeline writes; every other string is checked, ids included
SOURCE_ID = re.compile(r"[a-z]{2}-[a-z0-9-]+")
READ_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


class OperationError(ValueError):
    """A record that fails the check; its message names the field and the rule, never a value."""


def as_written(v):
    """Text as the source wrote it: trailing blanks trimmed, nothing else; a blank is None; a number stays a number."""
    if v is None:
        return None
    if isinstance(v, str):
        v = v.rstrip()
        return v or None
    return v


def in_box(state: str, lat: float, lon: float) -> bool:
    w, s, e, n = STATE_BOX[state]
    return w <= lon <= e and s <= lat <= n


def operation(source_id: str, source_key: str, state: str, **fields) -> dict:
    """A record with every key of KEYS in order (absent ones null, lists and maps empty) and the point checked against
    the state's box (point_outside_box set when it lies outside)."""
    rec = {k: None for k in KEYS}
    rec.update(animals_as_written=[], permits=[], dates_as_written={}, link_ids={})
    rec.update(fields)
    rec.update(source_id=source_id, source_key=source_key, state=state, operation_id=f"{source_id}:{source_key}")
    for k in TEXT_KEYS:
        rec[k] = as_written(rec.get(k))
    lat, lon = rec["lat"], rec["lon"]
    if lat is not None or lon is not None:
        if not (_number(lat) and _number(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
            # a pair that is no coordinate (Iowa's three rows with latitude and longitude exchanged): not mapped,
            # never repaired by us; the record says so
            rec.update(lat=None, lon=None, point_basis="none", point_not_a_coordinate=True)
        elif state in STATE_BOX and not in_box(state, lat, lon):
            rec["point_outside_box"] = True
    for k in OPTIONAL:
        if rec[k] is None:
            del rec[k]
    return rec


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)


def _trimmed(v) -> bool:
    return not isinstance(v, str) or (v == v.rstrip() and v != "")


def check_operation(rec) -> None:
    """Raise OperationError when the record breaks a rule of the module docstring."""
    def bad(why):
        raise OperationError(why)
    if not isinstance(rec, dict):
        bad("a record is not an object")
    extra = [k for k in rec if k not in KEYS]
    if extra:
        bad(f"unknown keys: {', '.join(sorted(extra))}")
    missing = [k for k in REQUIRED if k not in rec]
    if missing:
        bad(f"missing keys: {', '.join(missing)}")
    sid, key = rec["source_id"], rec["source_key"]
    if not isinstance(sid, str) or not SOURCE_ID.fullmatch(sid):
        bad("source_id is not a source id")
    if not isinstance(key, str) or not key or key != key.strip():
        bad("source_key is blank or padded")
    if rec["operation_id"] != f"{sid}:{key}":
        bad("operation_id is not source_id:source_key")
    if rec["state"] not in STATE_BOX:
        bad("state has no box")
    for k in TEXT_KEYS:
        if rec.get(k) is not None and not isinstance(rec[k], str):
            bad(f"{k} is not text")
        if not _trimmed(rec.get(k)):
            bad(f"{k} is blank or keeps trailing blanks")
    if rec["address_basis"] not in ((None,) if rec["address_as_written"] is None else ADDRESS_BASIS):
        bad("address_basis is not one of its values")
    lat, lon = rec["lat"], rec["lon"]
    if (lat is None) != (lon is None):
        bad("lat and lon: one without the other")
    if lat is None:
        if rec["point_basis"] != "none":
            bad("a record with no point has point_basis none")
        if "point_outside_box" in rec:
            bad("point_outside_box on a record with no point")
        if rec.get("point_not_a_coordinate", True) is not True:
            bad("point_not_a_coordinate is not true")
    else:
        if not (_number(lat) and _number(lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            bad("lat or lon is not a coordinate")
        if "point_not_a_coordinate" in rec:
            bad("point_not_a_coordinate on a record with a point")
        if rec["point_basis"] not in POINT_BASIS or rec["point_basis"] == "none":
            bad("point_basis is not one of its values")
        inside = in_box(rec["state"], lat, lon)
        if inside and "point_outside_box" in rec:
            bad("point_outside_box on a point inside the state's box")
        if not inside and rec.get("point_outside_box") is not True:
            bad("a point outside the state's box is not marked")
    for a in rec["animals_as_written"] if isinstance(rec["animals_as_written"], list) else bad("animals is not a list"):
        if not isinstance(a, dict) or set(a) - set(ANIMAL_KEYS) or not a.get("label"):
            bad("an animals entry is not {label, kind, count}")
        if not _trimmed(a.get("kind")) or isinstance(a.get("count"), bool):
            bad("an animals entry's kind or count is malformed")
    for p in rec["permits"] if isinstance(rec["permits"], list) else bad("permits is not a list"):
        if not isinstance(p, dict) or set(p) - set(PERMIT_KEYS):
            bad("a permits entry has an unknown key")
        if not isinstance(p.get("dates_as_written", {}), dict):
            bad("a permit's dates are not a map")
        if not all(_trimmed(p.get(k)) for k in PERMIT_KEYS if k != "dates_as_written"):
            bad("a permits entry keeps blank text or trailing blanks")
    if not isinstance(rec["dates_as_written"], dict):
        bad("dates_as_written is not a map")
    links = rec["link_ids"]
    if not isinstance(links, dict) or not all(
            isinstance(v, str) and v or (isinstance(v, list) and v and all(isinstance(x, str) and x for x in v))
            for v in links.values()):
        bad("link_ids is not a map of ids")
    if not isinstance(rec["read_at"], str) or not READ_AT.fullmatch(rec["read_at"]):
        bad("read_at is not a UTC time")
    norm = rec["norm"]
    if not isinstance(norm, dict) or set(norm) != set(NORM_KEYS):
        bad("norm is not {family, status, class_as_listed}")
    if norm["family"] not in FAMILIES:
        bad("norm.family is not one of its values")
    if norm["status"] not in STATUSES:
        bad("norm.status is not one of its values")
    if not _trimmed(norm["class_as_listed"]) or (norm["class_as_listed"] is not None
                                                 and not isinstance(norm["class_as_listed"], str)):
        bad("norm.class_as_listed is not text")
    if "key_basis" in rec and not (isinstance(rec["key_basis"], str) and rec["key_basis"]):
        bad("key_basis is blank")
    if "types_as_written" in rec:
        t = rec["types_as_written"]
        if rec["type_as_written"] is not None or not isinstance(t, list) or len(t) < 2 \
                or not all(isinstance(x, str) and _trimmed(x) for x in t):
            bad("types_as_written is not a list of two or more types with no single type")
    for s in _strings({k: v for k, v in rec.items() if k not in TIME_KEYS}):
        if EMAIL.search(s):
            bad("a value reads as an e-mail address")
        if PHONE.search(s):
            bad("a value reads as a telephone number")


def family_of(families) -> str:
    """norm.family from the families found (a set): one is that family, two or more mixed, none not_stated."""
    fs = {f for f in families if f}
    if not fs:
        return "not_stated"
    return fs.pop() if len(fs) == 1 else "mixed"
