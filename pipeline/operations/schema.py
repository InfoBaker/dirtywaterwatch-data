"""The feeding-operation record and its check.

One record per operation per source, kept in the operations state (data/build/operations/<source_id>.json, not in
git). A reader builds its records with `operation()` and every record passes `check_operation()` before a read is
kept; a record that fails stops the read (the last good read stays).

The record
  operation_id        "<source_id>:<source_key>", the source's own key, never a row number
  source_id, source_key, state (the list's state, two letters); source_key is not blank, has no blanks around it
                      and holds no line break (blanks inside it are kept: "21661 - 31041")
  name_as_written, address_as_written, town_as_written, county_as_written
                      text exactly as the source wrote it: trailing blanks trimmed, nothing else changed; a blank
                      field (or the source's own blank marker, named by the reader) is null
  address_basis       "location" when the source labels the address as the operation's own place, "not_stated" when
                      it does not say whose address it is; null with no address
                      An address that receives mail only (a post office box or drawer, a private mailbox, a lock
                      box, a route box, general delivery) is never an operation's place (po_box): every reader's
                      records pass through without_po_box where records are checked (operations.base.check_records),
                      which leaves such an address and its address_basis null and keeps the town and county; the
                      check refuses one. Each read counts the addresses left out (operations.base.run_source).
                      A placeholder for a missing address or town ("Address Unknown", "TBD", "N/A", "(Unknown City)",
                      "Confidential": PLACEHOLDERS, with or without parentheses around the whole value) is
                      no address and no town: without_placeholders leaves it null where records are checked, and the
                      check refuses one. So is an address that is only "Rural Route", "RR" or "Route" with no number
                      (route_alone): no address, with its address_basis null.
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
  ids_as_written      only for a list that gives a number of the operation's that is not a permit's (a farm's or a
                      program's id): [{"label", "number", "kind_as_written", "status_as_written"}] (ID_KEYS), the label
                      the agency's own heading for the number ("Farm ID #", "Program ID"), the number as written, and
                      the program the number belongs to and its status, each as written, where the list gives them
  status_as_written, dates_as_written ({the source's own label: the date as written, or as a UTC date for a service
                      that gives epoch milliseconds})
  receiving_water_as_written, record_url (the agency's own page for the operation: an http or https address only),
                      link_ids ({name: id or [ids]}), source_updated (with its zone when the source gives a time),
                      read_at
  norm                {"family", "status", "class_as_listed"}: for filtering only (FAMILIES, STATUSES); a list read
                      with a permit term of ours from the state's rule (the Kansas Register) adds all four of
                      NORM_TERM_KEYS: term_basis "notice" (term_from a notice's date YYYY-MM-DD, term_years 5 or 10,
                      term_end term_from plus those years, add_years), "termination" (term_end null; term_from and
                      term_years both a value or both null) or "none" (all three null). The export draws such a
                      record only while its term runs (export/operations.py).
  key_basis           only for a source whose key is not a field of its own (none of the first readers)

Owner and contact fields a list carries beside the operation's own (a contact person, a title, a mailing address, a
telephone number, an e-mail address) are never part of the record: no key holds them, and a value that reads as a
telephone number or an e-mail address fails the check.
"""
from __future__ import annotations

import math
import re
from datetime import date
from urllib.parse import unquote_plus, urlsplit

POINT_BASIS = ("site", "entrance", "feature", "address_match", "section", "epa_facility", "not_stated", "none")
FAMILIES = ("cattle", "swine", "poultry", "other", "mixed", "not_stated")
STATUSES = ("in_force", "not_in_force", "not_stated")
ADDRESS_BASIS = ("location", "not_stated")

# [west, south, east, north] in degrees: each state's, the District of Columbia's and Puerto Rico's extent in the U.S.
# Census Bureau's cartographic boundary file of states, 2023 vintage at 1:500,000 (cb_2023_us_state_500k), widened by
# 0.05 degree for points on a border and rounded outward to two decimals. Alaska's extent crosses the 180th meridian;
# its box holds the part at west longitudes (west edge -180), so a point on the western Aleutian islands, at east
# longitudes, lies outside the box: kept as given, marked, and not drawn.
# A box never shrinks: for the ten states that had a box before this file was used (IA, CA, MT, MN, MO, SC, NE, IN,
# MD, NY; their earlier boxes came from TIGER/Line, which holds coastal water), each edge is the wider of the earlier
# box's and the file's, so California's west edge (-124.53), South Carolina's east edge (-78.45) and Maryland's south
# edge (37.84) keep their earlier values. A saved read is also marked against the present box when it is loaded
# (mark_outside_box), so a box change never makes a saved read unreadable.
STATE_BOX = {
    "AK": (-180.00, 51.16, -129.92, 71.44),
    "AL": (-88.53, 30.17, -84.83, 35.06),
    "AR": (-94.67, 32.95, -89.59, 36.55),
    "AZ": (-114.87, 31.28, -108.99, 37.06),
    "CA": (-124.53, 32.48, -114.08, 42.06),
    "CO": (-109.12, 36.94, -101.99, 41.06),
    "CT": (-73.78, 40.93, -71.73, 42.11),
    "DC": (-77.17, 38.74, -76.85, 39.05),
    "DE": (-75.84, 38.40, -74.99, 39.89),
    "FL": (-87.69, 24.47, -79.98, 31.06),
    "GA": (-85.66, 30.30, -80.79, 35.06),
    "HI": (-178.39, 18.86, -154.75, 28.46),
    "IA": (-96.69, 40.32, -90.09, 43.56),
    "ID": (-117.30, 41.93, -110.99, 49.06),
    "IL": (-91.57, 36.92, -87.44, 42.56),
    "IN": (-88.15, 37.72, -84.73, 41.82),
    "KS": (-102.11, 36.94, -94.53, 40.06),
    "KY": (-89.63, 36.44, -81.91, 39.20),
    "LA": (-94.10, 28.87, -88.76, 33.07),
    "MA": (-73.56, 41.18, -69.87, 42.94),
    "MD": (-79.54, 37.84, -74.99, 39.78),
    "ME": (-71.14, 42.92, -66.89, 47.51),
    "MI": (-90.47, 41.64, -82.36, 48.29),
    "MN": (-97.29, 43.44, -89.44, 49.44),
    "MO": (-95.83, 35.94, -89.04, 40.67),
    "MS": (-91.71, 30.12, -88.04, 35.05),
    "MT": (-116.10, 44.30, -103.98, 49.06),
    "NC": (-84.38, 33.79, -75.41, 36.64),
    "ND": (-104.10, 45.88, -96.50, 49.06),
    "NE": (-104.11, 39.94, -95.25, 43.06),
    "NH": (-72.61, 42.64, -70.56, 45.36),
    "NJ": (-75.61, 38.87, -73.84, 41.41),
    "NM": (-109.11, 31.28, -102.95, 37.06),
    "NV": (-120.06, 34.95, -113.98, 42.06),
    "NY": (-79.82, 40.44, -71.80, 45.07),
    "OH": (-84.88, 38.35, -80.46, 42.03),
    "OK": (-103.06, 33.56, -94.38, 37.06),
    "OR": (-124.62, 41.94, -116.41, 46.35),
    "PA": (-80.57, 39.66, -74.63, 42.32),
    "PR": (-68.00, 17.83, -65.17, 18.57),
    "RI": (-71.92, 41.09, -71.07, 42.07),
    "SC": (-83.41, 31.98, -78.45, 35.27),
    "SD": (-104.11, 42.42, -96.38, 46.00),
    "TN": (-90.37, 34.93, -81.59, 36.73),
    "TX": (-106.70, 25.78, -93.45, 36.56),
    "UT": (-114.11, 36.94, -108.99, 42.06),
    "VA": (-83.73, 36.49, -75.19, 39.52),
    "VT": (-73.49, 42.67, -71.41, 45.07),
    "WA": (-124.82, 45.49, -116.86, 49.06),
    "WI": (-92.94, 42.44, -86.75, 47.14),
    "WV": (-82.70, 37.15, -77.66, 40.69),
    "WY": (-111.11, 40.94, -104.00, 45.06),
}

TEXT_KEYS = ("name_as_written", "address_as_written", "town_as_written", "county_as_written", "point_words",
             "point_method_as_written", "size_as_written", "type_as_written", "status_as_written",
             "receiving_water_as_written", "record_url", "source_updated")
KEYS = ("operation_id", "source_id", "source_key", "state", "name_as_written", "address_as_written", "address_basis",
        "town_as_written", "county_as_written", "lat", "lon", "point_basis", "point_words", "point_method_as_written",
        "point_outside_box", "animals_as_written", "animal_units_as_written", "size_as_written", "type_as_written",
        "permits", "status_as_written", "dates_as_written", "receiving_water_as_written", "record_url", "link_ids",
        "source_updated", "read_at", "norm", "key_basis", "point_not_a_coordinate", "types_as_written",
        "ids_as_written")
OPTIONAL = ("point_outside_box", "key_basis", "point_method_as_written", "point_not_a_coordinate", "types_as_written",
            "ids_as_written")
REQUIRED = tuple(k for k in KEYS if k not in OPTIONAL)
PERMIT_KEYS = ("number", "type_as_written", "kind_as_written", "status_as_written", "dates_as_written", "measure_id",
               "order_number_as_written", "npdes_number_as_written")
ANIMAL_KEYS = ("label", "kind", "count")
ID_KEYS = ("label", "number", "kind_as_written", "status_as_written")
NORM_KEYS = ("family", "status", "class_as_listed")
NORM_TERM_KEYS = ("term_basis", "term_from", "term_years", "term_end")
TERM_BASES = ("notice", "termination", "none")
TERM_YEARS = (5, 10)

# Contact text: a value that reads as an e-mail address or a telephone number in any of the forms below is never part
# of a record (check_operation fails it; operations.base.blank_contact_cells blanks such a cell before a reader maps
# it). One place for every reader: email_in(), phone_in() and reads_as_contact().
# an e-mail address, the at sign with or without blanks round it and round each dot of the domain
EMAIL = re.compile(r"[\w.+-]+\s*@\s*[\w-]+(?:\s*\.\s*[\w-]+)+")
_AT = r"(?:[(\[{<]\s*at\s*[)\]}>])"
_DOT = r"(?:[(\[{<]\s*dot\s*[)\]}>]|\s+dot\s+)"
# an e-mail address written in words: the at sign, "(at)" or [at] with a dot or a dot word ("owner @ example (dot)
# org"), or " at " with a dot word ("owner at example dot org")
EMAIL_WORDS = re.compile(
    rf"[\w.+-]+\s*(?:@|{_AT})\s*[\w-]+(?:\s*(?:\.|{_DOT})\s*[\w-]+)+"
    rf"|[\w.+-]+\s+at\s+[\w-]+(?:\s*\.\s*[\w-]+)*\s*{_DOT}\s*[\w-]+", re.IGNORECASE)
# a North American telephone number in any common written form: ten digits run together or split by any run of
# blanks, dots, hyphens or slashes, the area code in parentheses with or without blanks, a leading 1 or +1; digits
# that run on from letters (an agency's site id such as AREA0000000001) are not read as one. A run of ten digits
# inside a name is taken for a telephone number: the cell is blanked and counted, whatever the digits were meant to be
PHONE = re.compile(r"(?<![\dA-Za-z+])(?:\+?1[\s./-]*)?(?:\(\s*\d{3}\s*\)[\s./-]*|\d{3}[\s./-]*)\d{3}[\s./-]*\d{4}(?!\d)")
# a seven-digit local number with a separator (555-0101, 555.0101, 555 0101, or any run of blanks: 555  0101), or
# with its first three digits in parentheses ((555) 0101, (555)0101), an extension after it or not; never a part of a
# longer run of digits, letters, hyphens or slashes (a ZIP+4 code, a date, a permit number). A year or a road number
# in a name ("Farm 1999", "County Road 555 Farm") has no such second part and is kept
PHONE_LOCAL = re.compile(r"(?<![\w+./-])(?:\d{3}(?:-|\.|[^\S\r\n]+)|\(\s*\d{3}\s*\)[^\S\r\n]*[./-]?[^\S\r\n]*)"
                         r"\d{4}(?![\w/]|[.-]\d)")
# a number after a telephone word: phone, telephone, tel, cell, mobile, fax, call, ext, extension (two digits or more)
PHONE_WORD = re.compile(r"\b(?:tele)?phone|\b(?:tel|cell|mobile|fax|call|ext|extension)\b", re.IGNORECASE)
PHONE_WORD_NUMBER = re.compile(r"\s*(?:no\.?|number|#)?\s*[.:#]?\s*\(?\+?\d[\d\s().-]*\d")


def _forms(s: str) -> tuple[str, ...]:
    """The value and its web-address decoding (an e-mail address inside a link, percent-encoded once or twice)."""
    once = unquote_plus(s)
    return (s, once, unquote_plus(once)) if once != s else (s,)


def email_in(s: str) -> bool:
    """True when the text reads as an e-mail address in any form above, inside a web address included."""
    return any(EMAIL.search(v) or EMAIL_WORDS.search(v) for v in _forms(s))


def phone_in(s: str) -> bool:
    """True when the text reads as a telephone number in any form above."""
    for v in _forms(s):
        if PHONE.search(v) or PHONE_LOCAL.search(v):
            return True
        if any(PHONE_WORD_NUMBER.match(v, m.end()) for m in PHONE_WORD.finditer(v)):
            return True
    return False


def reads_as_contact(s) -> bool:
    """True when a text value reads as an e-mail address or a telephone number (the one check every reader uses)."""
    return isinstance(s, str) and (email_in(s) or phone_in(s))


TIME_KEYS = ("read_at", "source_updated")     # times the pipeline writes; every other string is checked, ids included
SOURCE_ID = re.compile(r"[a-z]{2}-[a-z0-9-]+")
READ_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


# An address that receives mail only. Anywhere in the text: a post office box ("P.O. Box 12", "PO BOX 12", "P O Box
# 12", "POBox12", "PO Bx 12", "Post Office Box 12", "Post Office Bx 12", "POB 12"), a post office drawer or a drawer
# with its number or letter ("Post Office Drawer 5", "PO Drawer 5", "Drawer 5", "Drawer A"), a private mailbox ("PMB
# 12", "PMB A12", "Private Mailbox 12"), a lock box ("Lock Box 5", "Lockbox 5") or general delivery (not a road named
# "General Delivery Rd"). Opening the text: "Box 12" or "Bx 12", after a rural route, a highway
# contract or a star route or not ("RR 2 Box 12", "R.R. 2 - Box 12", "Rural Route 2 Box 12", "Route 2 Box 12", "Rt 3
# Box 7", "RFD 2, Box 12", "HC 61 Box 5", "HCR 61 Box 5", "Highway Contract 61 Box 5", "Star Route 2 Box 5"). A street
# whose name holds one of these words ("12 Boxelder Rd", "Box Canyon Rd", "Box Elder Rd", "12 Boxwood", "Boxcar Ln",
# "Box Butte Ave", "5 Post Office Rd", "12 Drawbridge Rd", "Lockwood Dr", "1200 Example Avenue Box 3") is a place and
# is kept.
# A box's, drawer's or mailbox's own number: digits, or a letter alone or before digits ("12", "12A", "A", "A12"); a
# word that goes on ("Drawer Ln", "Box Elder") is a street's name. General delivery is mail-only unless a street word
# follows it ("General Delivery Rd" is a road).
_ID = r"(?:\d|[A-Z](?:\d|\b))"
_STREET = r"(?:Rd|Road|St|Street|Ave|Avenue|Ln|Lane|Dr|Drive|Blvd|Boulevard|Way|Ct|Court|Hwy|Highway|Pkwy|Parkway|Pl|Place|Trl|Trail|Cir|Circle|Ter|Terrace)"
PO_BOX = re.compile(
    r"\b(?:P\.?\s*O\.?\s*(?:B(?:o?x(?![a-z])|\.?\s*#?\s*\d)|Drawer(?![a-z]))"
    r"|Post\s+Office\s+(?:Bo?x|Drawer)(?![a-z])"
    r"|Drawer\s*#?\s*" + _ID +
    r"|P\.?\s*M\.?\s*B\.?\s*#?\s*" + _ID + r"|Private\s+Mail\s*box(?![a-z])"
    r"|Lock\s*Box\s*#?\s*" + _ID +
    r"|General\s+Delivery(?![a-z])(?!\s+" + _STREET + r"\b))", re.I)
# A rural route may also be written "R#2 Box 5", "R #2 Box 5" or "R# 2, Box 5" (an R and the number sign); with no
# box after it ("RR 2", "R#2") it is the list's own location text and is kept.
ROUTE_BOX = re.compile(
    r"\s*(?:(?:R\.?\s*R\.?|Rural\s+Route|Route|Rte\.?|Rt\.?|R\.?\s*F\.?\s*D\.?|R(?=\s*#)|H\.?\s*C\.?\s*R?\.?"
    r"|Highway\s+Contract(?:\s+Route)?|Star\s+Route)\s*#?\s*\d+\s*[-,]?\s*)?"
    r"Bo?x\s*#?\s*" + _ID, re.I)


def po_box(text) -> bool:
    """True when an address's text receives mail only: a post office box or drawer, a private mailbox, a lock box, a
    route or highway contract box, general delivery (PO_BOX, ROUTE_BOX)."""
    return isinstance(text, str) and bool(PO_BOX.search(text) or ROUTE_BOX.match(text))


def without_po_box(rec: dict) -> dict:
    """The record with an address that is a post office box left out (no address, no address_basis); the town and
    county stay. Changed in place and returned."""
    if isinstance(rec, dict) and po_box(rec.get("address_as_written")):
        rec["address_as_written"] = None
        rec["address_basis"] = None
    return rec


# A placeholder a list writes where it has no address or no town: the whole value, in any letter case, blanks and a
# closing full stop aside, with or without parentheses around it ("(UNKNOWN ADDRESS)", "(Unknown City)"), is one of
# these. One closed list for every reader. A longer text that holds one of the words ("12 Unknown Rd", "Confidential
# Farm Road") is an address and is kept.
PLACEHOLDERS = frozenset({"address unknown", "unknown", "tbd", "n/a", "na", "none", "not available",
                          "not applicable", "unknown address", "unknown city", "confidential"})


def placeholder(text) -> bool:
    """True when a text is a placeholder for a missing address or town (PLACEHOLDERS), with or without parentheses
    around the whole value."""
    if not isinstance(text, str):
        return False
    t = " ".join(text.split()).lower().removesuffix(".").rstrip()
    if t.startswith("(") and t.endswith(")"):
        t = t[1:-1].strip().removesuffix(".").rstrip()
    return t in PLACEHOLDERS


# A mail route with nothing after it: the whole address is "Rural Route", "RR" (or "R.R.") or "Route", in any letter
# case, blanks and a closing full stop aside. It names no route number and no place, so it is no address, like a
# placeholder. A route with its number ("RR 2", "Route 66") is the list's own location text and is kept; a route or a
# street followed by a box receives mail only (po_box).
ROUTE_ALONE = re.compile(r"(?:Rural\s+Route|R\.?\s*R|Route)\.?", re.I)


def route_alone(text) -> bool:
    """True when an address is only "Rural Route", "RR" or "Route", with no number (ROUTE_ALONE)."""
    return isinstance(text, str) and bool(ROUTE_ALONE.fullmatch(" ".join(text.split())))


def no_address(text) -> bool:
    """True when an address is a placeholder (placeholder) or a mail route with nothing after it (route_alone)."""
    return placeholder(text) or route_alone(text)


def without_placeholders(rec: dict) -> dict:
    """The record with a placeholder address or a bare mail route (no_address; and its address_basis) or a
    placeholder town left out. Changed in place and returned."""
    if isinstance(rec, dict):
        if no_address(rec.get("address_as_written")):
            rec["address_as_written"] = None
            rec["address_basis"] = None
        if placeholder(rec.get("town_as_written")):
            rec["town_as_written"] = None
    return rec


def web_address(v) -> bool:
    """True for an http or https address with a host and no blank."""
    if not isinstance(v, str) or any(c.isspace() for c in v):
        return False
    try:
        parts = urlsplit(v)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:                       # an address the parser cannot read ("http://[::1")
        return False


def composed(text: str) -> str:
    """A label a reader composes, its inner white space made single blanks. Never for a source's own text."""
    return " ".join(text.split())


class OperationError(ValueError):
    """A record that fails the check; its message names the field and the rule, never a value."""


class ContactText(OperationError):
    """A record whose every other rule holds and one of whose values reads as a telephone number or an e-mail address
    (the last rule check_operation applies): operations.base sets such a saved read aside rather than stop."""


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


def mark_outside_box(rec: dict) -> None:
    """Set point_outside_box from the state's present box: true for a point outside it, absent for a point inside it.
    A record with no coordinate pair or a state with no box is left as it is (check_operation judges it)."""
    lat, lon, state = rec.get("lat"), rec.get("lon"), rec.get("state")
    if not (_number(lat) and _number(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        return
    if not isinstance(state, str) or state not in STATE_BOX:
        return
    if in_box(state, lat, lon):
        rec.pop("point_outside_box", None)
    else:
        rec["point_outside_box"] = True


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
        else:
            mark_outside_box(rec)
    for k in OPTIONAL:
        if rec.get(k) is None:
            rec.pop(k, None)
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
    if "\n" in key or "\r" in key:
        # an operation's identifier is one line wherever it is published (export/operation_records.py OPERATION_ID)
        bad("source_key holds a line break")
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
    if po_box(rec["address_as_written"]):
        bad("address_as_written is a post office box")
    if no_address(rec["address_as_written"]) or placeholder(rec["town_as_written"]):
        bad("address_as_written or town_as_written is a placeholder")
    if rec["record_url"] is not None and not web_address(rec["record_url"]):
        bad("record_url is not an http or https address")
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
    if "ids_as_written" in rec:
        ids = rec["ids_as_written"]
        if not isinstance(ids, list) or not ids:
            bad("ids_as_written is not a list of ids")
        for e in ids:
            if not isinstance(e, dict) or set(e) - set(ID_KEYS):
                bad("an ids entry has an unknown key")
            if not all(isinstance(e.get(k), str) and e[k] for k in ("label", "number")):
                bad("an ids entry has no label or number")
            if not all(e.get(k) is None or isinstance(e[k], str) for k in ID_KEYS) or not all(
                    _trimmed(e.get(k)) for k in ID_KEYS):
                bad("an ids entry keeps blank text or trailing blanks")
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
    if not isinstance(norm, dict) or set(norm) not in (set(NORM_KEYS), set(NORM_KEYS) | set(NORM_TERM_KEYS)):
        bad("norm is not {family, status, class_as_listed}")
    if "term_basis" in norm and not term_ok(norm):
        bad("norm's term is not in its form")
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
    for s in _strings({k: v for k, v in rec.items() if k not in TIME_KEYS}):     # the last rule (ContactText)
        if email_in(s):
            raise ContactText("a value reads as an e-mail address")
        if phone_in(s):
            raise ContactText("a value reads as a telephone number")


def add_years(d: date, years: int) -> date:
    """The same day `years` later; Feb. 29 becomes Feb. 28 in a year with no Feb. 29."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return d.replace(year=d.year + years, day=28)


def _iso_day(v) -> date | None:
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        return None


def term_ok(norm: dict) -> bool:
    """norm's term keys in their form (module docstring, norm)."""
    basis, start, years, end = (norm.get(k) for k in NORM_TERM_KEYS)
    yr_ok = years is None or (isinstance(years, int) and not isinstance(years, bool) and years in TERM_YEARS)
    if basis not in TERM_BASES or not yr_ok or (start is not None and _iso_day(start) is None):
        return False
    if basis == "notice":
        return (start is not None and years is not None and _iso_day(end) is not None
                and add_years(_iso_day(start), years) == _iso_day(end))
    if basis == "termination":
        return end is None and (start is None) == (years is None)
    return start is None and years is None and end is None


def family_of(families) -> str:
    """norm.family from the families found (a set): one is that family, two or more mixed, none not_stated."""
    fs = {f for f in families if f}
    if not fs:
        return "not_stated"
    return fs.pop() if len(fs) == 1 else "mixed"
