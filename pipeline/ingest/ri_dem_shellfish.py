"""Rhode Island DEM shellfish closures: the "Pollution-Related Conditional Area and Emergency Shellfish Closures" table.

Source
  https://dem.ri.gov/shellfish (registry: ri-ridem-shellfish-closure-page), which redirects to DEM's shellfish area
  monitoring page. The Office of Water Resources lists, under the heading above, an "Updated" date, the closure rain
  totals and a three-column table: Location, Status, Scheduled to Reopen ("Upper Bay Conditional Area (Area 1A)",
  "CLOSED", "Noon 11/14"; 2026-11-16: six areas CLOSED, table updated 11/7/2026). R.I. Gen. Laws § 20-8.1-3 makes
  the 24-hour shellfish hotline the primary notice of harvest restrictions; this table is DEM's published copy. In
  Rhode Island a shellfish closure after rain or a sewage release is the one legal public channel that reaches sewage
  releases into the bay. The page answers the pipeline's runner (runner probe 43877571236, 2026-11-16).
  December 2026: the heading reads "... Shellfish Closure", and an excess-rain notice (a heading, paragraphs and lists)
  stands beside the "Updated" line before the table. The notice can name areas the table does not list (2026-12-25:
  Areas 1B, GA3, GA9 and five salt ponds); the reader reads its lists too (Notice closures below).

Record rules
  - One shellfish_closure record per row DEM lists CLOSED, DEM's own closure (status advisory_active, red: the
    authority's window, while DEM lists it). The area is named as DEM names it (the footnote asterisk dropped,
    raw.footnote_mark); the status word and the reopening text are DEM's (raw.status_text, raw.scheduled_reopen).
    A row DEM lists OPEN is no closure and makes no record.
  - Times: DEM's table gives no closure date. started_at is this site's first read that listed the closure
    (time_precision poll, raw.start_basis); the "Updated" date is DEM's publication of the table (published_at and
    source_updated_at, the day as given), never a start. "Scheduled to Reopen" is DEM's stated plan, kept as theirs
    (raw.scheduled_reopen: the text, and the time it names when it names one) and never an end: an area still listed
    CLOSED after its scheduled time stays red (raw.scheduled_reopen_passed says so). Rain totals are kept as DEM wrote
    them (raw.rain_totals_text). DEM gives no cause per area (raw.reason None, raw.reason_basis).
  - End: a closure that a complete healthy read no longer lists CLOSED (its row listed OPEN, or gone from a table
    DEM republished with a new Updated date; a row gone from a table with the same Updated date is an incomplete
    read, Astra review P1-1) ends at that read
    (advisory_lifted, raw.ended_at_precision poll, an upper bound; raw.end_seen_as). A closure listed again later is
    a new record (its key carries the first read's time, to the second). raw._last_seen_in_source is kept with
    raw._poll_confirmed (the status build's rule for a polled list): the colour runs to 14 days after the last read
    that listed the closure, so an end seen late never colours the unread time red, and a long unread gap is shown as
    unconfirmed (common.mark_unread_gaps).
  - The point's source is "area_point" (coord_source): the point is ours, placed inside the area DEM outlines; DEM's
    record names the area and DEM publishes its outline, and gives no point.
  - Placement: a growing area is part of a water. DEM's area codes ("Area 1A", "Areas 8A, 8C") are joined by a
    reviewed table (AREAS) to DEM's own Conditional Closure polygons in the Shellfish Harvest Restrictions layer
    (June 2026; runner probe 43878309194; since 2026-12-28 read from RIGIS's publication of the same layer, as DEM's
    host is down, and cited so in raw.area_polygon): the marker is a point inside the area (the representative point
    of the polygon or of the union of its parts, 0.001 degree), placed on the water whose record holds the area, and
    never colours that whole water (raw._point_extent_only). A row whose codes are not in the table (an emergency closure
    elsewhere) is listed with DEM's words and placed on no water (raw._placement listed_only).
  - A bad read changes nothing: a failed request, a page without its closing tag, the heading, the "Updated" line or
    the table's three headings as expected, a table not read whole or with no row writes ok=False and keeps the
    earlier records. One row that cannot be read (an empty location, a status other than CLOSED or OPEN) is listed in
    meta.unread; the readable rows update, no earlier closure ends on that read (raw._held_unread), health stays false.
    Each unread row is a gap counted in meta.gap_ledger (ingest/standing_gaps.py) and listed in meta.barriers: the run
    exits 1 while the row is new to the unread list and 0 once the same row has been unread for the same reason in
    three consecutive runs; health stays false while any row is unread.
  - A status cell that gives the time DEM closed the area after the word ("CLOSED Noon 11/27", Point Judith Pond on
    2026-11-29) is a closure: the time is kept as DEM wrote it (raw.closed_time: the text, and the time it names,
    in the table's year), and the start rule above is unchanged. Any other words after CLOSED without a separator
    ("CLOSED pending results") stay unread.
  - Notice closures: DEM's emergency-closure notice between the "Updated" line and the table (2026-12-25: the heading
    "EXCESS RAIN EMERGENCY SHELLFISH CLOSURES:", then paragraphs "The following areas will CLOSE at SUNRISE on
    12/25/2026 and are scheduled to reopen at sunrise on 1/4/2027:", each followed by a list of areas, "Upper Bay area
    1B", "Narragansett Bay areas GA3 and GA9"). Each area the notice names and no CLOSED row of the table lists under
    the same code ("GA3" is the table's "3"; "GA10PJ", the pond's open water, is not the table's conditional pair
    "10PJ-N, 10PJ-E") is a shellfish_closure record of its own (raw.listed_by "notice"),
    DEM's closure (advisory_active, red): the area as DEM names it in the list, the notice's heading and paragraph
    quoted, its reason the heading's words (raw.reason "excess rain"). started_at is the day the notice gives for the
    closing (precision day; "at SUNRISE" kept in raw.notice_close_text); a day after the read makes no record yet
    (meta.notice_not_yet). The reopening is DEM's schedule (raw.scheduled_reopen), never an end. The area code keys the
    record (areas-<code>, "GA" dropped), so a table row that later lists the area CLOSED carries the same record. It
    ends at the first complete read whose notice no longer names the area (advisory_lifted, end_seen_as "no longer
    named in DEM's notice", an upper bound). A notice that cannot be read whole (a list item with no area code, a
    paragraph without its dates, a list or a closing paragraph in another form, the closing words with no heading) is
    an unread row: nothing ends on that read. An area in the outline table (AREAS) takes its key, point and water: one
    of the open-water areas the notice of 2026-12-25 closes (1B, GA3, GA9, GA10PP, GA11NG, GA11Q, GA11W: DEM's own
    polygons classed Approved, read from RIGIS's publication of DEM's layer), and GA10PJ, Point Judith Pond's open
    water (polygon 31), an area of its own beside the table's conditional pair; an area not in the table is listed
    with DEM's words and placed on no water. A notice
    that moves a named area's closing to a later day keeps its open record.
  - Privacy: only the heading, the Updated line, the rain totals line, the notice and the table are read (the contact
    paragraph below the table is not). Every field is cleaned before any save; the raw save is the parsed rows as JSON.

Run from pipeline/:  python -m ingest.ri_dem_shellfish [--file saved.html]
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import http_get
from common import EVENTS_DIR, HEADERS, event, now_iso, read_json, save_raw, write_events
from ingest import nv_state_parks_hab as P
from ingest import standing_gaps as G

SOURCE_ID = "ri-ridem-shellfish-closure-page"
URL = "https://dem.ri.gov/shellfish"
AUTHORITY = "Rhode Island Department of Environmental Management (DEM), Office of Water Resources shellfish program"
ZONE = ZoneInfo("America/New_York")
LAYER = "https://risegis.ri.gov/hosting/rest/services/RIDEM/Shellfish_Harvest_Restrictions_FS/FeatureServer/0"

# The heading has been "... Shellfish Closures" and, since December 2026, "... Shellfish Closure".
HEADING = re.compile(r"<h[1-6]\b[^>]*>\s*Pollution-Related\s+Conditional\s+Area\s+and\s+Emergency\s+Shellfish\s+"
                     r"Closures?\s*</h[1-6]>", re.I)
# The "Updated" line: a heading or paragraph anywhere between the closures heading and the table (right after the
# heading until December 2026; DEM has since put an emergency-closure notice beside it).
UPDATED = re.compile(r"<(?P<tag>h[1-6]|p)\b[^>]*>\s*(?:<(?:strong|b|em|span)\b[^>]*>\s*)*Updated:?\s+"
                     r"(?P<date>\d{1,2}/\d{1,2}/\d{4})\s*(?:</(?:strong|b|em|span)>\s*)*</(?P=tag)>", re.I)
RAIN = re.compile(r"<p\b[^>]*>\s*(?P<text>Closure\s+rain\s+totals:[^<]*)</p>", re.I)
TABLE = re.compile(r"<table\b[^>]*>(?P<body>.*?)</table>", re.S | re.I)
EXPECTED_HEAD = ["Location", "Status", "Scheduled to Reopen"]
CODES = re.compile(r"\(\s*Areas?\s+(?P<codes>[^)]+)\)", re.I)
CODE = re.compile(r"^\d{1,2}[A-Z]{0,2}(?:-[A-Z]{1,2})?$")
CLOSED = re.compile(r"^CLOSED(?:\s*[-:–(].*)?$", re.I)
OPEN = re.compile(r"^OPEN$", re.I)
CLOSED_AT = re.compile(r"^CLOSED\s+(?P<when>(?:Noon\s+)?\d{1,2}/\d{1,2}(?:/\d{2,4})?)$", re.I)
REOPEN = re.compile(r"^(?:(?P<when>Noon)\s+)?(?P<m>\d{1,2})/(?P<d>\d{1,2})(?:/(?P<y>\d{2,4}))?$", re.I)
# DEM's emergency-closure notice (December 2026): a heading that names emergency shellfish closures, then paragraphs
# that give the closing and reopening days, each followed by a list of areas
NOTICE_HEADING = re.compile(r"<h[1-6]\b[^>]*>(?P<text>(?:(?!</h[1-6]>).)*?Emergency\s+Shellfish\s+Closures?(?:(?!</h[1-6]>).)*)"
                            r"</h[1-6]>", re.I | re.S)
NOTICE_WORDS = re.compile(r"will\s+CLOSE\s+at|scheduled\s+to\s+reopen", re.I)
NOTICE_PARA = re.compile(r"<p\b[^>]*>(?P<para>(?:(?!</p>).)*?will\s+CLOSE\s+at(?:(?!</p>).)*)</p>\s*<ul\b[^>]*>(?P<items>.*?)</ul>",
                         re.I | re.S)
NOTICE_DATES = re.compile(r"will\s+CLOSE\s+at\s+(?P<close>[A-Za-z]+)\s+on\s+(?P<cday>\d{1,2}/\d{1,2}/\d{4})\s+and\s+are\s+"
                          r"scheduled\s+to\s+reopen\s+at\s+(?P<reopen>[A-Za-z]+)\s+on\s+(?P<rday>\d{1,2}/\d{1,2}/\d{4})", re.I)
NOTICE_AREA = re.compile(r"^(?P<place>.*?)\s+areas?\s+(?P<codes>.+)$", re.I)
NOTICE_CODE = re.compile(r"(?P<code>\b(?:GA)?\d{1,2}[A-Z]{0,2})\b(?:\s*\((?P<name>[^)]+)\))?")
NOTICE_CODE_FORM = re.compile(r"^(?:GA)?\d{1,2}[A-Z]{0,2}$")

# DEM's shellfish restriction areas as published by RIGIS, the State of Rhode Island's geographic data distribution:
# the same layer, fields and polygons as DEM's host (risegis.ri.gov), which reset every connection from GitHub's runner,
# this machine and both proxy plans on 2026-12-28 (host down; last good read 2026-11-16).
SUCCOTASH_NOTE = ("DEM's open-water polygon 'Succotash Pond' in growing area 10 (46.6 acres), between Potter Pond and "
                  "Point Judith Pond, is not drawn: DEM's notice names the two ponds, and DEM's growing-area text "
                  "does not place Succotash Pond in either")
RIGIS = {"layer": "https://services1.arcgis.com/HAt3zp2GOzn12Lxk/arcgis/rest/services/Shellfish_Harvest_Restrictions/"
                  "FeatureServer/0",
         "published_by": "RIGIS", "layer_title": "Shellfishing Restriction Areas (June 2026)",
         "layer_last_edit": "2026-12-23", "read": "2026-12-28"}

# DEM's area codes -> DEM's own Conditional Closure polygons in the Shellfish Harvest Restrictions layer (June 2026
# edition, layer 0; read by the runner 2026-11-16, probe 43878309194), each the only Conditional Closure polygon(s) of
# that growing area. point: the representative point of the polygon (or of the union of its parts), 0.001 degree.
# water: the site's water record that holds the polygon (share of the polygon's area inside the record, checked
# 2026-11-16 against the water records): the water DEM names where the site has a record of it (Mount Hope Bay,
# Point Judith Pond, the Providence River, whose line runs 3.8 km through the area), else the record that holds it
# (Greenwich Bay and the Upper Bay lie in the Narragansett Bay record; the Kickemuit River has no record here and
# 98.6 percent of its area lies in the Mount Hope Bay record).
AREAS = {
    frozenset({"1A"}): {"objectids": [104], "sfcid": "GA1-1", "layer_name": 'Upper Narragansett Bay Area "A"',
                        "point": (41.7, -71.329), "water": "narragansett-bay-ri",
                        "water_basis": "98.6 percent of the area lies in the Narragansett Bay record"},
    frozenset({"16E"}): {"objectids": [113], "sfcid": "GA16-1", "layer_name": "Providence River",
                         "point": (41.731, -71.365), "water": "providence-river-ri",
                         "water_basis": "DEM names the Providence River; its record's line runs 3.8 km through the area"},
    frozenset({"8A", "8C"}): {"objectids": [94], "sfcid": "GA8-5", "layer_name": "Greenwich Bay",
                              "point": (41.676, -71.418), "water": "narragansett-bay-ri",
                              "water_basis": "Greenwich Bay has no record here; 99.4 percent of the area lies in the "
                                             "Narragansett Bay record"},
    frozenset({"17"}): {"objectids": [117], "sfcid": "GA17-1", "layer_name": "Mount Hope Bay",
                        "point": (41.678, -71.231), "water": "mount-hope-bay-ri",
                        "water_basis": "DEM names Mount Hope Bay; 99.6 percent of the area lies in its record"},
    frozenset({"5"}): {"objectids": [70], "sfcid": "GA5-4", "layer_name": "Mount Hope Bay; Kickemuit River and Vicinity",
                       "point": (41.708, -71.247), "water": "mount-hope-bay-ri",
                       "water_basis": "the Kickemuit River has no record here; 98.6 percent of the area lies in the "
                                      "Mount Hope Bay record"},
    frozenset({"10PJ-N", "10PJ-E"}): {"objectids": [110, 111], "sfcid": "GA10-8, GA10-9",
                                      "layer_name": "Point Judith Pond", "point": (41.412, -71.504),
                                      "water": "point-judith-pond-ri",
                                      "water_basis": "DEM names Point Judith Pond; 94 and 91 percent of its two parts "
                                                     "lie in its record"},
    # The areas DEM's emergency-closure notice closes beyond the table (December 2026): normally open waters, each
    # DEM's own polygon classed Approved in the same layer, read from RIGIS's publication of it (RIGIS below: DEM's
    # host reset every connection on 2026-12-28). The six areas above, read again from RIGIS's copy that day, gave the
    # same points and shares (1A and 17 checked). 1B: the only open-water polygon of growing area 1 apart from Area A.
    frozenset({"1B"}): {"objectids": [88], "sfcid": "GA1", "layer_name": "Upper Narragansett Bay",
                        "point": (41.669, -71.341), "water": "narragansett-bay-ri", **RIGIS,
                        "water_basis": "growing area 1's open water outside Area A (DEM's polygon 'Upper Narragansett "
                                       "Bay'); 99.9 percent of it lies in the Narragansett Bay record"},
    frozenset({"3"}): {"objectids": [76], "sfcid": "GA3", "layer_name": "East Middle Bay", "point": (41.619, -71.29),
                       "water": "narragansett-bay-ri", **RIGIS,
                       "water_basis": "East Middle Bay has no record here; 99.8 percent of the area lies in the "
                                      "Narragansett Bay record"},
    frozenset({"9"}): {"objectids": [101], "sfcid": "GA9", "layer_name": "West Middle Bay", "point": (41.623, -71.367),
                       "water": "narragansett-bay-ri", **RIGIS,
                       "water_basis": "West Middle Bay has no record here; 99.9 percent of the area lies in the "
                                      "Narragansett Bay record"},
    # GA10PJ: the notice names "Salt Pond areas GA10PJ (Pt. Judith Pond), GA10PP (Potter Pond), ..." in one list, and
    # Potter Pond's area is its open-water polygon (29), so Point Judith Pond's is its open-water polygon (31), apart
    # from the table's conditional pair (GA10-8, GA10-9). DEM's open-water polygon 25 "Succotash Pond" (growing area
    # 10, 46.6 acres) lies between the two ponds and touches neither (70 m from 29, 96 m from 31); DEM's text (its
    # shellfish closure regulation of May 2026: "Growing Area 10 - Point Judith and Potters Pond") names it under
    # neither pond, so neither area takes it.
    frozenset({"10PJ"}): {"objectids": [31], "sfcid": "GA10", "layer_name": "Point Judith Pond",
                          "point": (41.394, -71.508), "water": "point-judith-pond-ri", **RIGIS,
                          "water_basis": "DEM names Point Judith Pond; 97.3 percent of the area lies in its record",
                          "area_note": SUCCOTASH_NOTE},
    frozenset({"10PP"}): {"objectids": [29], "sfcid": "GA10", "layer_name": "Potter Pond", "point": (41.387, -71.53),
                          "water": "potter-pond-ri", **RIGIS,
                          "water_basis": "DEM names Potter Pond; 98.1 percent of the area lies in its record",
                          "area_note": SUCCOTASH_NOTE},
    frozenset({"11NG"}): {"objectids": [96], "sfcid": "GA11NG", "layer_name": "Ninigret and Greenhill Ponds",
                          "point": (41.362, -71.652), "water": "ninigret-pond-ri", **RIGIS,
                          "water_basis": "DEM names Ninigret and Greenhill Ponds; Green Hill Pond has no record here, "
                                         "and 93.1 percent of the area lies in the Ninigret Pond record"},
    frozenset({"11Q"}): {"objectids": [10], "sfcid": "GA11QW", "layer_name": "Quonochontaug Pond",
                         "point": (41.34, -71.726), "water": "quonochontaug-pond-ri", **RIGIS,
                         "water_basis": "DEM names Quonochontaug Pond; 98.9 percent of the area lies in its record"},
    frozenset({"11W"}): {"objectids": [9], "sfcid": "GA11QW", "layer_name": "Winnapaug Pond",
                         "point": (41.331, -71.789), "water": "winnapaug-pond-ri", **RIGIS,
                         "water_basis": "DEM names Winnapaug Pond; 98.6 percent of the area lies in its record"},
}
START_BASIS = ("this site's first read of DEM's table that listed the closure: DEM's table gives no closure date, and its "
               "'Updated' date is the table's publication, not the closure's start")
END_BASIS = ("the first complete read of DEM's table that no longer listed the area as closed, an upper bound: DEM's "
             "table gives no reopening time")
REOPEN_BASIS = "DEM's stated plan for reopening, as DEM wrote it: not a confirmed reopening, and never used as an end"
CLOSED_TIME_BASIS = ("the time DEM's status cell gives after CLOSED, as DEM wrote it, read in the year of DEM's 'Updated' "
                     "date; the record's start stays this site's first read that listed the closure")
REASON_BASIS = ("DEM's table gives no cause per area; its heading lists conditional-area (rain) closures and emergency "
                "closures (harmful algal blooms, sewage releases) together")
POINT_BASIS = ("a point inside the area: the representative point of DEM's own polygon for it (Shellfish Harvest "
               "Restrictions layer, June 2026), 0.001 degree; the marker of a part of the water, which is never "
               "coloured whole")


def area_polygon(area: dict) -> dict:
    """raw.area_polygon: DEM's polygon for the area, cited where it was read (DEM's host, or RIGIS's publication)."""
    out = {"layer": area.get("layer", LAYER), "objectids": area["objectids"], "sfcid": area["sfcid"],
           "layer_name": area["layer_name"], "edition": "June 2026"}
    if area.get("published_by"):
        out.update(published_by=area["published_by"], layer_title=area["layer_title"],
                   layer_last_edit=area["layer_last_edit"], read=area["read"])
    return out


def point_basis(area: dict) -> str:
    """raw.point_basis: POINT_BASIS, with RIGIS's publication named where the polygon was read there."""
    if not area.get("published_by"):
        return POINT_BASIS
    return ("a point inside the area: the representative point of DEM's own polygon for it (DEM's shellfish "
            f"restriction areas as published by RIGIS, '{area['layer_title']}', last edited {area['layer_last_edit']}, "
            f"read {area['read']}), 0.001 degree; the marker of a part of the water, which is never coloured whole")
# the point's source: a point we place inside the area DEM outlines (the representative point of DEM's polygon), not a
# point DEM's record gives; no precision is stated, as the closure covers the whole area and the point stands for it
COORD_SOURCE = "area_point"
LISTED_ONLY_NOTE = ("an area this site has no outline for: listed with DEM's words and placed on no water, so it "
                    "colours none")
NOTICE_START_BASIS = ("the day DEM's emergency-closure notice gives for the area's closing, as DEM wrote it; the notice "
                      "gives no clock time")
NOTICE_END_BASIS = ("the first complete read of DEM's page whose notice no longer names the area, an upper bound: the "
                    "notice gives no reopening time")
NOTICE_REASON_BASIS = "the heading of DEM's notice, which names the cause for every area it lists"


def text_of(fragment: str) -> str:
    return P.text_of(fragment).replace(" ", " ").strip()


def area_codes(location: str) -> list[str]:
    """'Pt Judith Pond Conditional Areas (Areas 10PJ-N, 10PJ-E)' -> ['10PJ-N', '10PJ-E']."""
    m = CODES.search(location or "")
    if not m:
        return []
    # 'Area 1A including Mill Gut in Colt State Park' (December 2026): a place inside the area, named after its code
    codes = re.split(r"\s+including\s+", m.group("codes"), maxsplit=1, flags=re.I)[0]
    return [c.strip().upper() for c in re.split(r"\s*,\s*|\s+and\s+|\s*&\s*", codes) if c.strip()]


def us_date(s: str) -> date:
    m, d, y = (int(x) for x in s.split("/"))
    return date(y + 2000 if y < 100 else y, m, d)


def scheduled(text: str, updated: date) -> dict:
    """DEM's 'Scheduled to Reopen' text as theirs, with the time it names: 'Noon 11/14' -> 12:00 local on the 14th of
    November of the table's year (the next year when the month is well before the table's), precision hour; a date alone
    -> the day; anything else -> the text only."""
    out = {"text": text or None, "basis": REOPEN_BASIS}
    m = REOPEN.match(text or "")
    if not m:
        return out
    try:
        y = us_date(f"1/1/{m.group('y')}").year if m.group("y") else updated.year
        if not m.group("y") and int(m.group("m")) < updated.month - 6:
            y += 1
        day = date(y, int(m.group("m")), int(m.group("d")))
    except ValueError:
        return out
    if m.group("when"):
        out.update(at=datetime(day.year, day.month, day.day, 12, tzinfo=ZONE).isoformat(), precision="hour")
    else:
        out.update(at=day.isoformat(), precision="day")
    return out


def closed_time(text: str, updated: date) -> dict | None:
    """'Noon 11/27' after CLOSED -> DEM's closing time: 12:00 local on that day of the table's year (the year before
    when the month is well after the table's), precision hour; a date alone -> the day; None when it cannot be read."""
    m = REOPEN.match(text or "")
    if not m:
        return None
    try:
        y = us_date(f"1/1/{m.group('y')}").year if m.group("y") else updated.year
        if not m.group("y") and int(m.group("m")) > updated.month + 6:
            y -= 1
        day = date(y, int(m.group("m")), int(m.group("d")))
    except ValueError:
        return None
    if m.group("when"):
        return {"text": text, "at": datetime(day.year, day.month, day.day, 12, tzinfo=ZONE).isoformat(),
                "precision": "hour", "basis": CLOSED_TIME_BASIS}
    return {"text": text, "at": day.isoformat(), "precision": "day", "basis": CLOSED_TIME_BASIS}


def parse(page: str, fetched: str | None = None) -> dict:
    """{updated, rain_totals_text, rows, unread}; ValueError for a page that is not a complete reading."""
    if not re.search(r"</html\s*>", page or "", re.I):
        raise ValueError("the page is not complete (no closing html tag)")
    hs = list(HEADING.finditer(page))
    if len(hs) != 1:
        raise ValueError("the closures heading is not on the page once")
    after = page[hs[0].end():]
    t = TABLE.search(after)
    if not t:
        raise ValueError("the closures table is not complete")
    section = after[:t.start()]
    ups = list(UPDATED.finditer(section))
    if len(ups) != 1:
        raise ValueError("the 'Updated' line is not between the closures heading and the table once")
    up = ups[0]
    try:
        updated = us_date(up.group("date"))
    except ValueError:
        raise ValueError("the 'Updated' date cannot be read") from None
    fetched_day = (datetime.fromisoformat(fetched.replace("Z", "+00:00")).astimezone(ZONE).date()
                   if fetched else date.today())
    if updated > fetched_day + timedelta(days=1):
        raise ValueError("the 'Updated' date is after the read")
    rain = RAIN.search(section)
    notice = parse_notice(section)
    body = t.group("body")
    if len(re.findall(r"<table\b", body, re.I)):
        raise ValueError("a table inside the closures table")
    head = [text_of(x) for x in re.findall(r"<th\b[^>]*>(.*?)</th>", body, re.S | re.I)]
    if head != EXPECTED_HEAD:
        raise ValueError("the closures table's headings are not Location, Status, Scheduled to Reopen")
    tb = re.search(r"<tbody\b[^>]*>(.*?)</tbody>", body, re.S | re.I)
    if not tb:
        raise ValueError("the closures table has no body")
    trs = re.findall(r"<tr\b[^>]*>(.*?)</tr>", tb.group(1), re.S | re.I)
    if len(re.findall(r"<tr\b", tb.group(1), re.I)) != len(trs) or not trs:
        raise ValueError("the closures table's rows are not completely readable")
    rows, unread = [], []
    for n, tr in enumerate(trs, start=1):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)
        if len(cells) != 3 or len(re.findall(r"<td\b", tr, re.I)) != 3:
            raise ValueError("a row of the closures table does not have three cells")
        loc_raw, status, reopen = (text_of(c) for c in cells)
        mark = "*" in loc_raw
        loc = re.sub(r"\s*\*+\s*", " ", loc_raw).strip()
        loc = re.sub(r"\s+", " ", loc)
        if not loc:
            unread.append({"row": n, "reason": "a row with no location"})
            continue
        if CODES.search(loc) and not all(CODE.match(c) for c in area_codes(loc)):
            # only DEM's code form is read ("1A", "10PJ-N"): other text in the brackets is never kept (Astra P1-3)
            unread.append({"row": n, "location": P.clean_field(loc, "place"), "reason": "area codes the reader cannot take"})
            continue
        closed_at = CLOSED_AT.match(status)
        when = closed_time(P.clean_field(closed_at.group("when"), "place"), updated) if closed_at else None
        if CLOSED.match(status) or when:
            kind = "closed"
        elif OPEN.match(status):
            kind = "open"
        else:
            unread.append({"row": n, "location": P.clean_field(loc, "place"), "area_key": key_of(
                {"codes": area_codes(loc), "location": P.clean_field(loc, "place")}),
                           "reason": "a status the reader does not take (not CLOSED or OPEN)"})
            continue
        rows.append({"row": n, "location": P.clean_field(loc, "place"), "footnote_mark": mark,
                     "codes": area_codes(loc), "status_text": P.clean_field(status, "place"), "kind": kind,
                     "scheduled_reopen": scheduled(P.clean_field(reopen, "place"), updated),
                     **({"closed_time": when} if when else {})})
    return {"updated": updated.isoformat(), "rain_totals_text": P.clean_text(text_of(rain.group("text")))[0]
            if rain else None, "rows": rows, "unread": unread + notice.pop("unread"), "notice": notice}


def notice_code(code: str) -> str:
    """DEM's notice code in the table's form: 'GA10PP' -> '10PP', '1B' -> '1B'."""
    c = code.upper()
    return c[2:] if c.startswith("GA") else c


def notice_codes(table_code: str) -> list[str]:
    """The table's codes for a notice code: those of the outline table's (AREAS) entry that holds the code, else the
    code alone. The record's key is then the one a table row for the same area gives (key_of), so a closure keeps its
    record as DEM moves it between notice and table. Only the same code is the same area: the notice's GA10PJ ('Pt.
    Judith Pond', the pond's open water) is not the table's conditional pair 10PJ-N and 10PJ-E."""
    for group in AREAS:
        if table_code in group:
            return sorted(group)
    return [table_code]


def notice_born(raw: dict) -> bool:
    """A record the notice's own area keys: listed by the notice under the key its notice code maps to now. A record
    of a table area the notice carried under an earlier rule (2026-12-28: GA10PJ once took the key of the table's
    pair 10PJ-N and 10PJ-E) is the table's: it is held on a table that drops it with the same Updated date, and ends as
    no longer listed, never as no longer named in the notice."""
    if raw.get("listed_by") != "notice" or not raw.get("notice_code"):
        return False
    return raw.get("area_key") == key_of({"codes": notice_codes(notice_code(raw["notice_code"]))})


def parse_notice(section: str) -> dict:
    """DEM's emergency-closure notice before the table: {heading, areas, unread}. Each area: its code, the table's form
    of it, the list's place and name, the location as DEM's list names it, and the notice's closing and reopening words
    and days. A notice that cannot be read whole leaves unread entries (nothing ends on that read)."""
    out = {"heading": None, "areas": [], "unread": []}
    hs = list(NOTICE_HEADING.finditer(section))
    if not hs:
        if NOTICE_WORDS.search(text_of(section)):
            out["unread"].append({"row": None, "reason": "DEM's closing words with no notice heading"})
        return out
    if len(hs) > 1:
        out["unread"].append({"row": None, "reason": "DEM's notice heading is on the page twice"})
        return out
    out["heading"] = P.clean_field(text_of(hs[0].group("text")), "place")
    body = section[hs[0].end():]
    paras = list(NOTICE_PARA.finditer(body))
    # every list of the notice and every paragraph that speaks of closing or reopening is one the reader took: a list
    # or a paragraph in another form would drop its areas, and their closures would end on a read that missed them
    worded = [x for x in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.S | re.I)
              if re.search(r"\bclos(?:e|ed|es|ing|ure|ures)\b|\breopen", text_of(x), re.I)]
    if not paras or len(re.findall(r"<ul\b", body, re.I)) != len(paras) or len(worded) != len(paras) \
            or len(re.findall(r"<li\b", body, re.I)) != sum(len(re.findall(r"<li\b", m.group("items"), re.I))
                                                             for m in paras):
        out["unread"].append({"row": None, "reason": "a list of DEM's notice the reader cannot take"})
        return out
    seen = set()
    for m in paras:
        para = re.sub(r"\s+", " ", text_of(m.group("para"))).strip()
        dm = NOTICE_DATES.search(para)
        try:
            cday, rday = us_date(dm.group("cday")), us_date(dm.group("rday"))
        except (AttributeError, ValueError):
            out["unread"].append({"row": None, "reason": "a paragraph of DEM's notice without its closing and reopening days"})
            continue
        items = re.findall(r"<li\b[^>]*>(.*?)</li>", m.group("items"), re.S | re.I)
        if not items or len(re.findall(r"<li\b", m.group("items"), re.I)) != len(items):
            out["unread"].append({"row": None, "reason": "a list of DEM's notice the reader cannot take"})
            continue
        for it in items:
            t = re.sub(r"\s+", " ", text_of(it)).strip()
            am = NOTICE_AREA.match(t)
            codes = list(NOTICE_CODE.finditer(am.group("codes"))) if am else []
            rest = NOTICE_CODE.sub("", am.group("codes")) if am else t
            if not codes or not re.fullmatch(r"[\s,;&]*(?:and[\s,;&]*)*", rest):
                out["unread"].append({"row": None, "location": P.clean_field(t, "place"),
                                      "reason": "an area of DEM's notice with no code the reader can take"})
                continue
            place = am.group("place").strip()
            for c in codes:
                code, name = c.group("code").upper(), (c.group("name") or "").strip() or None
                if code in seen:
                    out["unread"].append({"row": None, "location": P.clean_field(t, "place"),
                                          "reason": "an area named twice in DEM's notice"})
                    continue
                seen.add(code)
                out["areas"].append({
                    "code": code, "table_code": notice_code(code), "place": P.clean_field(place, "place"),
                    "name": P.clean_field(name, "place") if name else None,
                    "location": P.clean_field(f"{place} area {code}" + (f" ({name})" if name else ""), "place"),
                    "item_text": P.clean_field(t, "place"), "paragraph": P.clean_field(para, "place"),
                    "close_text": f"{dm.group('close')} on {dm.group('cday')}", "close_day": cday.isoformat(),
                    "reopen_text": f"{dm.group('reopen')} on {dm.group('rday')}", "reopen_day": rday.isoformat()})
    return out


def notice_reason(heading: str | None) -> str | None:
    """The cause the notice's heading names: 'EXCESS RAIN EMERGENCY SHELLFISH CLOSURES:' -> 'excess rain'."""
    m = re.match(r"^\s*(?P<cause>.*?)\s*Emergency\s+Shellfish\s+Closures?\b", heading or "", re.I)
    cause = m.group("cause").strip(" :-").lower() if m else ""
    return cause or None


def key_of(row: dict) -> str:
    return "areas-" + "-".join(P.slug(c) for c in sorted(row["codes"])) if row["codes"] else P.slug(row["location"])


def saved_form(parsed: dict) -> str:
    """What the raw save keeps: the parsed table as JSON; never the page's markup."""
    return json.dumps(P.deep_clean({"url": URL, **parsed}), ensure_ascii=False, indent=1)


def build(page: str, fetched: str, previous: list[dict]) -> tuple[list[dict], dict]:
    parsed = parse(page, fetched)
    unread = parsed["unread"]
    open_prev = {}
    for p in previous:
        raw = p.get("raw") or {}
        if p.get("status") == "advisory_active" and raw.get("area_key"):
            open_prev[raw["area_key"]] = p
    now = datetime.fromisoformat(fetched.replace("Z", "+00:00"))
    records: dict[str, dict] = {}
    opened = 0
    seen_keys = set()
    for row in parsed["rows"]:
        k = key_of(row)
        if row["kind"] != "closed":
            continue
        if k in seen_keys:
            unread.append({"row": row["row"], "location": row["location"], "reason": "an area listed twice"})
            continue
        seen_keys.add(k)
        prev = open_prev.get(k)
        praw = (prev or {}).get("raw") or {}
        srid = prev["source_record_id"] if prev else f"{k}:{P.episode_stamp(fetched)}"
        opened += prev is None
        sr = row["scheduled_reopen"]
        passed = None
        if sr.get("at"):
            at = datetime.fromisoformat(sr["at"]) if "T" in sr["at"] else \
                datetime.fromisoformat(sr["at"]).replace(tzinfo=ZONE) + timedelta(days=1)
            passed = at <= now
        updates = list(praw.get("table_updates") or [])
        if not updates or updates[-1].get("updated") != parsed["updated"] \
                or updates[-1].get("scheduled_reopen") != sr.get("text"):
            updates.append({"updated": parsed["updated"], "scheduled_reopen": sr.get("text"), "seen_at": fetched})
        area = AREAS.get(frozenset(row["codes"])) if row["codes"] else None
        # a closure DEM's notice named first keeps its start's basis at every later read of the table
        by_notice = praw.get("listed_by") == "notice" or praw.get("start_basis") == NOTICE_START_BASIS
        raw = {"area_key": k, "location": row["location"], "area_codes": row["codes"],
               "footnote_mark": row["footnote_mark"], "status_text": row["status_text"],
               "scheduled_reopen": sr, "scheduled_reopen_passed": passed, "table_updated": parsed["updated"],
               "table_updates": P.deep_clean(updates), "rain_totals_text": parsed["rain_totals_text"],
               "reason": None, "reason_basis": REASON_BASIS,
               "start_basis": praw.get("start_basis") if by_notice else START_BASIS, "time_zone": "America/New_York",
               "_first_seen_at": praw.get("_first_seen_at") or fetched, "_last_seen_in_source": fetched,
               "_poll_confirmed": True, "page_url": URL, "state": "RI"}
        if row.get("closed_time"):
            raw["closed_time"] = row["closed_time"]
        if by_notice and praw.get("notice_close_text"):
            raw["notice_close_text"] = praw["notice_close_text"]
        if passed:
            raw["scheduled_reopen_note"] = ("DEM's scheduled reopening has passed and DEM's table still lists the area "
                                            "CLOSED: shown as DEM lists it")
        if area:
            lat, lon = area["point"]
            raw.update(_point_extent_only=True, point_basis=point_basis(area),
                       area_polygon=area_polygon(area),
                       water_basis=area["water_basis"],
                       **({"area_note": area["area_note"]} if area.get("area_note") else {}))
            slugs, match = [area["water"]], "geometry"
        else:
            lat = lon = None
            raw.update(_placement="listed_only", placement_note=LISTED_ONLY_NOTE)
            slugs, match = [], "none"
        reopen = (f" Scheduled to reopen: {sr['text']} (DEM's schedule, not a confirmed reopening)." if sr.get("text")
                  else "")
        records[srid] = event(
            source_id=SOURCE_ID, source_record_id=srid, event_type="shellfish_closure", status="advisory_active",
            waterbody_text=row["location"], water_slugs=slugs, water_match=match,
            lat=lat, lon=lon, coord_source=COORD_SOURCE if lat is not None else None, coord_precision_m=None,
            started_at=prev["started_at"] if prev else fetched,
            time_precision=(prev.get("time_precision") or "poll") if prev else "poll",
            published_at=parsed["updated"], source_updated_at=parsed["updated"], fetched_at=fetched,
            authority=AUTHORITY, source_url=URL, raw=raw,
            advice_text=(f"Shellfish harvest closure (Rhode Island DEM): {row['location']}, {row['status_text']}."
                         f"{reopen} DEM's table updated {parsed['updated']}."))
    # DEM's notice: each area no CLOSED row of the table lists is a closure record of its own
    notice = parsed.get("notice") or {}
    table_codes = {c for r in parsed["rows"] if r["kind"] == "closed" for c in r["codes"]}
    reason = notice_reason(notice.get("heading"))
    today = now.astimezone(ZONE).date()
    not_yet, named = [], set()
    for a in notice.get("areas") or []:
        codes = notice_codes(a["table_code"])
        k = key_of({"codes": codes})
        named.add(k)
        if a["table_code"] in table_codes or k in seen_keys:
            continue                            # the table lists it: its row is the record
        prev = open_prev.get(k)
        if prev is None and date.fromisoformat(a["close_day"]) > today:
            not_yet.append(a["code"])           # announced for a later day: no record before it
            continue
        seen_keys.add(k)
        praw = (prev or {}).get("raw") or {}
        srid = prev["source_record_id"] if prev else f"{k}:{P.episode_stamp(fetched)}"
        opened += prev is None
        reopen_day = date.fromisoformat(a["reopen_day"])
        sr = {"text": a["reopen_text"], "at": a["reopen_day"], "precision": "day", "basis": REOPEN_BASIS}
        passed = datetime(reopen_day.year, reopen_day.month, reopen_day.day, tzinfo=ZONE) + timedelta(days=1) <= now
        close_day = date.fromisoformat(a["close_day"])
        started = datetime(close_day.year, close_day.month, close_day.day, tzinfo=ZONE).isoformat()
        raw = {"area_key": k, "location": a["location"], "area_codes": codes, "notice_code": a["code"],
               "listed_by": "notice", "notice_heading": notice.get("heading"), "notice_paragraph": a["paragraph"],
               "notice_item": a["item_text"], "notice_close_text": a["close_text"], "scheduled_reopen": sr,
               "scheduled_reopen_passed": passed, "table_updated": parsed["updated"],
               "rain_totals_text": parsed["rain_totals_text"], "reason": reason, "reason_basis": NOTICE_REASON_BASIS,
               "start_basis": (praw.get("start_basis") or START_BASIS) if prev else NOTICE_START_BASIS,
               "time_zone": "America/New_York",
               "_first_seen_at": praw.get("_first_seen_at") or fetched, "_last_seen_in_source": fetched,
               "_poll_confirmed": True, "page_url": URL, "state": "RI"}
        if passed:
            raw["scheduled_reopen_note"] = ("DEM's scheduled reopening has passed and DEM's notice still names the area: "
                                            "shown as DEM lists it")
        area = AREAS.get(frozenset(codes))
        if area:                                # a grouped area of the table (Point Judith Pond): its outline's point
            lat, lon = area["point"]
            raw.update(_point_extent_only=True, point_basis=point_basis(area),
                       area_polygon=area_polygon(area),
                       water_basis=area["water_basis"],
                       **({"area_note": area["area_note"]} if area.get("area_note") else {}))
            slugs, match = [area["water"]], "geometry"
        else:
            lat = lon = None
            raw.update(_placement="listed_only", placement_note=LISTED_ONLY_NOTE)
            slugs, match = [], "none"
        cause = f", for {reason}" if reason else ""
        records[srid] = event(
            source_id=SOURCE_ID, source_record_id=srid, event_type="shellfish_closure", status="advisory_active",
            waterbody_text=a["location"], water_slugs=slugs, water_match=match, lat=lat, lon=lon,
            coord_source=COORD_SOURCE if lat is not None else None, coord_precision_m=None,
            started_at=prev["started_at"] if prev else started,
            time_precision=(prev.get("time_precision") or "poll") if prev else "day", published_at=parsed["updated"],
            source_updated_at=parsed["updated"], fetched_at=fetched, authority=AUTHORITY, source_url=URL, raw=raw,
            advice_text=(f"Shellfish harvest closure (Rhode Island DEM's emergency closure notice{cause}): "
                         f"{a['location']}. DEM's notice gives the closing as {a['close_text'].lower()} and the "
                         f"reopening as {a['reopen_text'].lower()} (DEM's schedule, not a confirmed reopening). DEM's "
                         f"page updated {parsed['updated']}."))
    listed_open = {key_of(r) for r in parsed["rows"] if r["kind"] == "open"}
    listed_closed = {key_of(r) for r in parsed["rows"] if r["kind"] == "closed"}
    for p in previous:
        raw = p.get("raw") or {}
        if p.get("status") == "advisory_active" and not notice_born(raw) \
                and raw.get("area_key") not in listed_closed | listed_open | named \
                and raw.get("area_key") not in {u.get("area_key") for u in unread} \
                and raw.get("table_updated") == parsed["updated"]:
            # an area gone from a table DEM has not republished is not a reopening: the read is not complete (Astra
            # P1-1); a table with a new Updated date that no longer lists it, or a row listed OPEN, ends it
            unread.append({"row": None, "location": raw.get("location"),
                           "reason": "a closed area is missing from a table with the same Updated date"})
    lifted = held = kept = 0
    for p in previous:
        sid = p.get("source_record_id")
        if sid in records:
            continue
        p = P.recleaned(p)
        raw = dict(p.get("raw") or {})
        if p.get("status") == "advisory_active":
            if unread:          # a partial read ends nothing: every earlier closure is held as it was
                raw["_held_unread"] = "the read was partial (" + str(len(unread)) + " row(s) unread): held as it was"
                held += 1
            else:
                by_notice = notice_born(raw)
                p.update(status="advisory_lifted", ended_at=fetched)
                raw.update(ended_at_precision="poll", end_basis=NOTICE_END_BASIS if by_notice else END_BASIS,
                           _unlisted_since=fetched,
                           end_seen_as="listed OPEN" if raw.get("area_key") in listed_open else
                           "no longer named in DEM's notice" if by_notice else "no longer listed")
                lifted += 1
        p["raw"] = raw
        records[sid] = p
        kept += 1
    out = sorted(records.values(), key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "table_updated": parsed["updated"],
            "rain_totals_text": parsed["rain_totals_text"], "rows": len(parsed["rows"]) + len(parsed["unread"]),
            "closed": sum(1 for r in parsed["rows"] if r["kind"] == "closed"),
            "open": sum(1 for r in parsed["rows"] if r["kind"] == "open"), "unread": unread, "opened": opened,
            "lifted_this_read": lifted, "held_unread": held, "kept_from_previous": kept - lifted - held,
            "listed_only": sorted({r["raw"]["location"] for r in out if r["status"] == "advisory_active"
                                   and (r.get("raw") or {}).get("_placement") == "listed_only"}),
            "advisory_active": sum(1 for r in out if r["status"] == "advisory_active"),
            "notice_heading": notice.get("heading"), "notice_areas": [a["code"] for a in notice.get("areas") or []],
            "notice_records": sum(1 for r in out if r["status"] == "advisory_active"
                                  and (r.get("raw") or {}).get("listed_by") == "notice"),
            "notice_not_yet": not_yet,
            "cadence": "page read every run; DEM updates the table after each closure and reopening",
            "coverage": "Rhode Island statewide: every conditional-area and emergency shellfish closure DEM's table "
                        "lists"}
    return out, meta


def unread_key(u: dict) -> str:
    return u.get("area_key") or (P.slug(u["location"]) if u.get("location") else f"row {u.get('row')}")


def unread_cause(reason: str) -> str:
    """The stable class of an unread row's reason, for the standing-gap ledger."""
    r = (reason or "").lower()
    if "status" in r and "not take" in r:
        return "unknown-status"
    return re.sub(r"[^a-z0-9]+", "-", r).strip("-")[:60] or "unread"


def unread_gap(u: dict) -> dict:
    cause = unread_cause(u.get("reason"))
    return {"key": unread_key(u), "url": URL, "cause": cause, "unit": "row", "label": u.get("location") or None,
            "barrier": "status in a wording we do not read yet" if cause == "unknown-status" else "row we could not read",
            "reason": ("DEM's table gives this area's status in a wording we do not read yet, so it makes no record and "
                       "no earlier closure ends on this read." if cause == "unknown-status" else
                       "This row of DEM's table could not be read, so no earlier closure ends on this read.")}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    fetched = now_iso()
    prev_doc = read_json(EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}
    try:
        if "--file" in argv:
            page = Path(argv[argv.index("--file") + 1]).read_text(errors="replace")
        else:
            r = http_get(URL, get=requests.get, headers=HEADERS, timeout=(30, 120))
            r.raise_for_status()
            page = r.text
        prev = (read_json(EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}).get("records", [])
        recs, meta = build(page, fetched, prev)
        if "--file" not in argv:
            save_raw(SOURCE_ID, saved_form(parse(page, fetched)), "json")   # the parsed table only, never the page
    except Exception as e:  # noqa: BLE001 (any failure keeps the previous records)
        P.write_refused(SOURCE_ID, P.safe_error(e), EVENTS_DIR)
        print(f"{SOURCE_ID}: FAILED {P.safe_error(e)}", file=sys.stderr)
        return 1
    prev_meta = prev_doc.get("meta") or {}
    verdict = G.reconcile(prev_meta, [unread_gap(u) for u in meta["unread"]], fetched,
                          legacy={unread_key(u): unread_cause(u.get("reason")) for u in prev_meta.get("unread") or []
                                  if isinstance(u, dict)}, legacy_seen=prev_doc.get("fetched_at"))
    meta.update(G.meta_fields(verdict))
    if meta["unread"]:
        why = "; ".join(f"row {u['row']}: {u['reason']}" for u in meta["unread"])
        path = write_events(SOURCE_ID, recs, ok=False, partial=True, error=f"unread rows: {why}", meta=meta)
        print(f"{SOURCE_ID}: PARTIAL {len(meta['unread'])} row(s) unread ({verdict.summary()}) -> {path}",
              file=sys.stderr)
        return verdict.exit_code
    path = write_events(SOURCE_ID, recs, meta=meta)
    print(f"{SOURCE_ID}: table updated {meta['table_updated']}, {meta['closed']} closed, {meta['open']} open; "
          f"{len(recs)} records, {meta['advisory_active']} active -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
