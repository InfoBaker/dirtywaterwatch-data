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
    named in DEM's notice", an upper bound). Each closing paragraph of the notice in the form above with its list
    (an empty paragraph between them is no part of it) is a part, taken on its own only when it is whole: both days,
    a list of items only, inline markup only, every item's area code read, no area twice (an area named in two
    parts, or in words of the notice not taken, leaves every part that names it untaken).
    A part not taken, and every other word of the notice (another list, a paragraph or text in another form, the
    closing words with no heading), is an unread row that keeps DEM's words (meta.unread text, part "notice"): the
    barrier "part of DEM's notice in a form we do not read yet" quotes them in each item's label (cut at 240
    characters, the cut shown) and in its note, which the source tally shows; the run's log keeps counts only. The
    parts taken are read, nothing ends on that read, and no record takes a day from a part not taken. The "Updated"
    line and the rain totals line are read wherever they stand. An area in the outline table
    (AREAS) takes its key, point and water: one
    of the open-water areas the notice of 2026-12-25 closes (1B, GA3, GA9, GA10PP, GA11NG, GA11Q, GA11W: DEM's own
    polygons classed Approved, read from RIGIS's publication of DEM's layer), and GA10PJ, Point Judith Pond's open
    water (polygon 31), an area of its own beside the table's conditional pair; an area not in the table is listed
    with DEM's words and placed on no water. A notice
    that moves a named area's closing to a later day keeps its open record.
    DEM's later form of the same notice (2026-12-28: "The following areas are CLOSED and are scheduled to reopen at
    sunrise on 1/1/2027:", with the same lists) gives the reopening day and no closing day. A part in that form is
    taken under the same tests. An area it names that an open record holds keeps that record's start, its precision
    and DEM's earlier closing words (raw.notice_close_text), and takes DEM's current paragraph, item and scheduled
    reopening (a changed day is DEM's schedule, never an end, so no start or end moves). An area no open record holds
    starts at our first read that listed it (time_precision poll, raw.start_basis), with no closing words and no day
    from the page's "Updated" date. DEM's earlier paragraphs and items are kept in raw.notice_updates, each with DEM's
    "Updated" date and our first read of it. A reopening day before the start of the closure it would continue (for
    an area no open record holds, before the day of the read) leaves the whole part unread. In either form, an area
    a CLOSED row of the table lists under another grouping of codes leaves the part unread, so no closure that the
    notice still names ends.
    DEM's third form (2027-01-01: "In addition to the conditional closures listed below, the following areas are
    CLOSED due to excess rain on 12/24/2026 and are scheduled to reopen at sunrise on 1/4/2027:", with its list) is a
    part in the "are CLOSED" form, taken under the same tests. The day after "due to ... on" is the day of the cause,
    as DEM's sentence reads: never a closing day and never a start. DEM's cause words and that day are kept as DEM
    wrote them (raw.notice_cause_text, "excess rain on 12/24/2026", and in raw.notice_updates). A cause in words other
    than letters and spaces, a cause with the word "and" in it, a cause day that cannot be read as a date, or one
    after the day of the read leaves the part unread.
  - Privacy: only the heading, the Updated line, the rain totals line, the notice and the table are read (the contact
    paragraph below the table is not). Every field is cleaned before any save; the raw save is the parsed rows as JSON.

Run from pipeline/:  python -m ingest.ri_dem_shellfish [--file saved.html]
"""
from __future__ import annotations

import hashlib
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
# a paragraph with no words (DEM's editor leaves "<p>&nbsp;</p>" between a paragraph and its list) is no part of the
# notice
EMPTY_PARAS = r"(?:<p\b[^>]*>(?:\s|&nbsp;|&#160;|<br\s*/?>)*</p>\s*)*"
# a closing paragraph in any of DEM's three forms: "will CLOSE at ..." (2026-12-25), "are CLOSED and are scheduled to
# reopen ..." (2026-12-28, the same notice once the closing day has passed) and "are CLOSED due to <cause> on <day> and
# are scheduled to reopen ..." (2027-01-01)
NOTICE_LEAD = r"(?:will\s+CLOSE\s+at|are\s+CLOSED\s+and\s+are\s+scheduled\s+to\s+reopen|are\s+CLOSED\s+due\s+to\b)"
NOTICE_PARA = re.compile(r"<p\b[^>]*>(?P<para>(?:(?!</p>).)*?" + NOTICE_LEAD + r"(?:(?!</p>).)*)</p>\s*" + EMPTY_PARAS +
                         r"<ul\b[^>]*>(?P<items>.*?)</ul>", re.I | re.S)
# any other list of the notice, with the paragraph right before it when there is one: a part the reader cannot take
NOTICE_PART = re.compile(r"(?:<p\b[^>]*>(?P<para>(?:(?!</p>).)*)</p>\s*" + EMPTY_PARAS + r")?<(?P<tag>ul|ol)\b[^>]*>"
                         r"(?P<items>.*?)</(?P=tag)>", re.I | re.S)
NOTICE_WORDED = re.compile(r"\bclos(?:e|ed|es|ing|ure|ures)\b|\breopen", re.I)
# a notice part not taken: the barrier's label (ours), each item's reason, and the cut of DEM's words in the item's
# label and in the barrier's note (the source tally shows the note)
NOTICE_BARRIER = "part of DEM's notice in a form we do not read yet"
NOTICE_GAP_REASON = "No earlier closure ends on this read."
WORDS_LABEL_MAX = 240
NOTE_MAX = 240
# the markup a whole part may carry inside its paragraph and its items: inline only
INLINE_TAGS = {"a", "b", "strong", "em", "i", "u", "span", "br", "sup", "sub", "font", "abbr"}
NOTICE_DATES = re.compile(r"will\s+CLOSE\s+at\s+(?P<close>[A-Za-z]+)\s+on\s+(?P<cday>\d{1,2}/\d{1,2}/\d{4})\s+and\s+are\s+"
                          r"scheduled\s+to\s+reopen\s+at\s+(?P<reopen>[A-Za-z]+)\s+on\s+(?P<rday>\d{1,2}/\d{1,2}/\d{4})", re.I)
NOTICE_CLOSED_DATES = re.compile(r"are\s+CLOSED\s+and\s+are\s+scheduled\s+to\s+reopen\s+at\s+(?P<reopen>[A-Za-z]+)\s+on\s+"
                                 r"(?P<rday>\d{1,2}/\d{1,2}/\d{4})", re.I)
# DEM's form of 2027-01-01: the cause and its day, then the reopening. The cause is letters and spaces only; its day is
# the day of the cause (the rain), never a closing day
NOTICE_CAUSE_DATES = re.compile(r"are\s+CLOSED\s+due\s+to\s+(?P<cause>[A-Za-z]+(?: [A-Za-z]+)*)\s+on\s+"
                                r"(?P<causeday>\d{1,2}/\d{1,2}/\d{4})\s+and\s+are\s+scheduled\s+to\s+reopen\s+at\s+"
                                r"(?P<reopen>[A-Za-z]+)\s+on\s+(?P<rday>\d{1,2}/\d{1,2}/\d{4})", re.I)
# a whole paragraph gives no more than one closing statement and one scheduled reopening (one with none lacks its days)
NOTICE_CLOSINGS = re.compile(r"\bwill\s+CLOSE\b|\bare\s+CLOSED\b", re.I)
NOTICE_REOPENS = re.compile(r"\bscheduled\s+to\s+reopen\b", re.I)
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
NOTICE_FIRST_READ_BASIS = ("our first read of DEM's notice that listed the closure: the notice in this form gives no "
                           "closing day, and its 'Updated' date is the page's publication, not the closure's start")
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


def parse(page: str, fetched: str | None = None, starts: dict | None = None) -> dict:
    """{updated, rain_totals_text, rows, unread}; ValueError for a page that is not a complete reading. starts: the open
    records, area key to the local day each started (parse_notice)."""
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
    closed = [r for r in rows if r["kind"] == "closed"]
    notice = parse_notice(section, starts, {c for r in closed for c in r["codes"]}, {key_of(r) for r in closed},
                          fetched_day.isoformat())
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


def notice_words(fragment: str) -> str:
    """DEM's words of a part of the notice, as DEM wrote them, with the markup and runs of spaces taken out."""
    return P.clean_field(re.sub(r"\s+", " ", text_of(fragment or "")).strip(), "place")


def part_words(para: str | None, items: str | None) -> str:
    """DEM's words of a paragraph and the list after it: the paragraph, then every word of the list, each item begun
    with " | " (an item without its closing tag, or text between items, is kept too)."""
    listed = notice_words(re.sub(r"<li\b[^>]*>", " | ", items or "", flags=re.I)).strip(" |")
    return " ".join(w for w in (notice_words(para or ""), listed) if w)


def notice_part(para: str, items_html: str) -> tuple[list[dict] | None, str | None]:
    """One closing paragraph and its list, taken only when whole: (areas, None), else (None, the reason). Whole: one
    closing statement and one "scheduled to reopen" in the paragraph, with both days ("will CLOSE at ...") or, in
    DEM's form for a closing day past ("are CLOSED and are scheduled to reopen at ..."), the reopening day (form
    "closed", no closing day: parse_notice checks the day against the closure's start); a list of items only, each item's text one place and the area
    codes the reader takes, no code twice. DEM's form "are CLOSED due to <cause> on <day> and are scheduled to reopen
    at ..." is form "closed" too: the cause words and their day are kept as DEM wrote them (cause_text, cause_day),
    and that day is never a closing day."""
    text = re.sub(r"\s+", " ", text_of(para)).strip()
    if len(NOTICE_CLOSINGS.findall(text)) > 1 or len(NOTICE_REOPENS.findall(text)) > 1:
        return None, "a paragraph of DEM's notice with more than one closing or scheduled reopening"
    dm, cm = NOTICE_DATES.search(text), NOTICE_CLOSED_DATES.search(text)
    cause_text = cause_day = None
    if re.search(r"\bare\s+CLOSED\s+due\s+to\b", text, re.I):
        xm = NOTICE_CAUSE_DATES.search(text)
        try:
            cause_day = us_date(xm.group("causeday")) if xm else None
        except ValueError:
            cause_day = None
        # a cause with the word "and" ("excess rain and runoff") may join a second statement: not taken
        if cause_day is None or re.search(r"\band\b", xm.group("cause"), re.I):
            return None, "a paragraph of DEM's notice whose cause the reader cannot take"
        cause_text = f"{xm.group('cause')} on {xm.group('causeday')}"
        dm = cm = xm
    try:
        if cm:
            cday, rday, form = None, us_date(cm.group("rday")), "closed"
            dm = cm
        else:
            cday, rday, form = us_date(dm.group("cday")), us_date(dm.group("rday")), "close"
    except (AttributeError, ValueError):
        return None, ("a paragraph of DEM's notice without its reopening day" if re.search(r"\bare\s+CLOSED\b", text, re.I)
                      else "a paragraph of DEM's notice without its closing and reopening days")
    items = re.findall(r"<li\b[^>]*>(.*?)</li>", items_html, re.S | re.I)
    between = re.sub(r"<li\b[^>]*>.*?</li>", " ", items_html, flags=re.S | re.I)
    tags = {t.lower() for t in re.findall(r"</?\s*([A-Za-z][A-Za-z0-9]*)", para + "".join(items))}
    if not items or len(re.findall(r"<li\b", items_html, re.I)) != len(items) or between.strip() \
            or tags - INLINE_TAGS:
        return None, "a list of DEM's notice the reader cannot take"
    areas = []
    for it in items:
        t = re.sub(r"\s+", " ", text_of(it)).strip()
        am = NOTICE_AREA.match(t)
        codes = list(NOTICE_CODE.finditer(am.group("codes"))) if am else []
        left = NOTICE_CODE.sub("", am.group("codes")) if am else t
        if not codes or not re.fullmatch(r"[\s,;&]*(?:and[\s,;&]*)*", left):
            return None, "an area of DEM's notice with no code the reader can take"
        place = am.group("place").strip()
        for c in codes:
            code, name = c.group("code").upper(), (c.group("name") or "").strip() or None
            areas.append({
                "code": code, "table_code": notice_code(code), "place": P.clean_field(place, "place"),
                "name": P.clean_field(name, "place") if name else None,
                "location": P.clean_field(f"{place} area {code}" + (f" ({name})" if name else ""), "place"),
                "item_text": P.clean_field(t, "place"), "paragraph": P.clean_field(text, "place"), "form": form,
                "close_text": f"{dm.group('close')} on {dm.group('cday')}" if cday else None,
                "close_day": cday.isoformat() if cday else None,
                "reopen_text": f"{dm.group('reopen')} on {dm.group('rday')}", "reopen_day": rday.isoformat(),
                **({"cause_text": P.clean_field(cause_text, "place"), "cause_day": cause_day.isoformat()}
                   if cause_text else {})})
    if len({area_key_of(a["code"]) for a in areas}) != len(areas):
        return None, "an area named twice in DEM's notice"
    return areas, None


def area_key_of(code: str) -> str:
    """The record key a notice code takes ('GA1B' and '1B' are one area)."""
    return key_of({"codes": notice_codes(notice_code(code.upper()))})


def mentioned_keys(words: str | None) -> set[str]:
    """The area keys that DEM's words of a part not taken may name: each code with a letter ('1B', 'GA3', '10PJ') and
    each number right after "area" or "areas"; a part taken that names one of them is not taken either."""
    t = words or ""
    codes = set(re.findall(r"\b(?:GA)?\d{1,2}[A-Z]{1,2}\b|\bGA\d{1,2}\b", t))
    for m in re.finditer(r"\bareas?\s+((?:(?:GA)?\d{1,2}[A-Z]{0,2}\b(?:\s*\([^)]*\))?[\s,;&]*(?:and\s+)?)+)", t, re.I):
        codes |= {c.group("code") for c in NOTICE_CODE.finditer(m.group(1))}
    return {area_key_of(c) for c in codes}


def part_checks(areas: list[dict], starts: dict | None, table_codes: set, table_keys: set, read_day: str) -> str | None:
    """The checks a whole part meets against the read and the records: None, else the reason it is not taken. An area
    a CLOSED row of the table lists under another grouping of codes (the row's key is not the notice's) is not taken,
    in either form: the notice's record would end while the notice still names it. In DEM's "are CLOSED" form, a
    reopening day before the start of the closure the area continues (starts: area key to the local day an open record
    started, the table's rows included; an area no open record holds starts at this read, read_day) is not taken. A
    cause day after the day of the read is not taken."""
    for a in areas:
        k = key_of({"codes": notice_codes(a["table_code"])})
        if a["table_code"] in table_codes and k not in table_keys:
            return "an area of DEM's notice the table lists in another group of areas"
    if read_day and any(a.get("cause_day") and a["cause_day"] > read_day for a in areas):
        return "a day of DEM's notice after the read"
    for a in areas:
        k = key_of({"codes": notice_codes(a["table_code"])})
        if a["form"] != "closed":
            continue
        if a["reopen_day"] < ((starts or {}).get(k) or read_day):
            return "a reopening day of DEM's notice before the closure's start"
    return None


def parse_notice(section: str, starts: dict | None = None, table_codes: set = frozenset(),
                 table_keys: set = frozenset(), read_day: str = "") -> dict:
    """DEM's emergency-closure notice before the table: {heading, areas, unread}. Each area: its code, the table's form
    of it, the list's place and name, the location as DEM's list names it, and the notice's closing and reopening words
    and days. Each closing paragraph ("will CLOSE at ... scheduled to reopen at ...", or "are CLOSED and are scheduled
    to reopen at ...") with its list is a part, taken when it is whole (notice_part) and meets part_checks (starts:
    the open records, area key to the local day each started; table_codes and table_keys: the table's CLOSED rows;
    read_day: the local day of the read). A part is taken
    on its own when it is whole (notice_part); an area named in two parts, or in words not taken (mentioned_keys),
    leaves every part that names it untaken. Every part not taken,
    and every other word of the notice (another list, a paragraph or any text in another form; the "Updated" line and
    the rain totals line are read as such), is an unread entry that keeps DEM's words (part "notice", text): nothing
    ends on that read, and no record takes a day from a part not taken."""
    out = {"heading": None, "areas": [], "unread": []}
    unread = out["unread"]

    def not_taken(reason: str, words: str | None):
        unread.append({"row": None, "part": "notice", "text": words or None, "reason": reason})

    hs = list(NOTICE_HEADING.finditer(section))
    words = notice_words(RAIN.sub(" ", UPDATED.sub(" ", section)))     # every word but the Updated and rain lines
    if not hs:
        if NOTICE_WORDS.search(text_of(section)):
            not_taken("DEM's closing words with no notice heading", words)
        return out
    if len(hs) > 1:
        not_taken("DEM's notice heading is on the page twice", words)
        return out
    out["heading"] = P.clean_field(text_of(hs[0].group("text")), "place")
    body = section[hs[0].end():]
    taken = []
    for m in NOTICE_PARA.finditer(body):
        areas, why = notice_part(m.group("para"), m.group("items"))
        if not why:
            why = part_checks(areas, starts, table_codes, table_keys, read_day)
        if why:
            not_taken(why, part_words(m.group("para"), m.group("items")))
        else:
            taken.append((m, areas))
    # every other word of the notice is a part the reader does not take: listed unread with DEM's words, as a list or a
    # paragraph in another form would drop its areas, and their closures would end on a read that missed them
    rest = NOTICE_PARA.sub(" ", body)
    for m in NOTICE_PART.finditer(rest):
        not_taken("a list of DEM's notice the reader cannot take", part_words(m.group("para"), m.group("items")))
    rest = RAIN.sub(" ", UPDATED.sub(" ", NOTICE_PART.sub(" ", rest)))   # the Updated and rain lines are read as such
    for x in re.findall(r"<p\b[^>]*>(.*?)</p>", rest, re.S | re.I):
        if notice_words(x):
            not_taken("a paragraph of DEM's notice the reader cannot take", notice_words(x))
    left = notice_words(re.sub(r"<p\b[^>]*>.*?</p>", " ", rest, flags=re.S | re.I))
    if left:
        not_taken("words of DEM's notice in a form the reader cannot take", left)
    # an area named in two parts taken, or in DEM's words of anything not taken, leaves every part taken that names it
    # untaken, so no record takes a day from a notice that names the area twice (until nothing more changes)
    named = [area_key_of(a["code"]) for _, areas in taken for a in areas]
    blocked = {k for k in named if named.count(k) > 1}
    for u in unread:
        blocked |= mentioned_keys(u.get("text"))
    while True:
        moved = [(m, areas) for m, areas in taken if blocked & {area_key_of(a["code"]) for a in areas}]
        if not moved:
            break
        for m, areas in moved:
            taken.remove((m, areas))
            not_taken("an area named twice in DEM's notice", part_words(m.group("para"), m.group("items")))
            blocked |= {area_key_of(a["code"]) for a in areas}
    for _, areas in taken:
        out["areas"].extend(areas)
    if not out["areas"] and not unread:
        not_taken("a list of DEM's notice the reader cannot take", out["heading"])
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


def starts_of(previous: list[dict]) -> dict:
    """The open records: area key to the local day each started (the record build() continues for that key)."""
    out = {}
    for p in previous:
        raw = p.get("raw") or {}
        if p.get("status") == "advisory_active" and raw.get("area_key") and p.get("started_at"):
            at = datetime.fromisoformat(p["started_at"].replace("Z", "+00:00"))
            out[raw["area_key"]] = (at.astimezone(ZONE) if at.tzinfo else at).date().isoformat()
    return out


def notice_entry(raw: dict) -> dict:
    """DEM's notice words a record holds, as one entry of raw.notice_updates. Our first read of them is the record's
    first read only when DEM's notice started the record; otherwise it is not on record (None)."""
    born = raw.get("start_basis") in (NOTICE_START_BASIS, NOTICE_FIRST_READ_BASIS)
    return {"updated": raw.get("table_updated"), "paragraph": raw.get("notice_paragraph"),
            "item": raw.get("notice_item"), "scheduled_reopen": (raw.get("scheduled_reopen") or {}).get("text"),
            **({"cause": raw["notice_cause_text"]} if raw.get("notice_cause_text") else {}),
            "seen_at": raw.get("_first_seen_at") if born else None}


def notice_updates(praw: dict, a: dict, updated: str, fetched: str) -> list[dict] | None:
    """DEM's words for a record of the notice, each paragraph and item in turn with DEM's "Updated" date and the first
    read that showed them; None while the words have not changed."""
    ups = list(praw.get("notice_updates") or [])
    now = {"updated": updated, "paragraph": a["paragraph"], "item": a["item_text"], "scheduled_reopen": a["reopen_text"],
           **({"cause": a["cause_text"]} if a.get("cause_text") else {}), "seen_at": fetched}
    if not ups and praw.get("notice_paragraph") and \
            (praw["notice_paragraph"], praw.get("notice_item")) != (a["paragraph"], a["item_text"]):
        ups.append(notice_entry(praw))
    if ups and (ups[-1]["paragraph"], ups[-1]["item"]) != (now["paragraph"], now["item"]):
        ups.append(now)
    return P.deep_clean(ups) if ups else None


def build(page: str, fetched: str, previous: list[dict]) -> tuple[list[dict], dict]:
    parsed = parse(page, fetched, starts_of(previous))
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
        by_notice = praw.get("listed_by") == "notice" or \
            praw.get("start_basis") in (NOTICE_START_BASIS, NOTICE_FIRST_READ_BASIS)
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
        if praw.get("notice_updates") or praw.get("notice_paragraph"):     # DEM's notice words, kept as the table takes over
            raw["notice_updates"] = P.deep_clean(list(praw.get("notice_updates") or [notice_entry(praw)]))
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
        if prev is None and a["close_day"] and date.fromisoformat(a["close_day"]) > today:
            not_yet.append(a["code"])           # announced for a later day: no record before it
            continue
        seen_keys.add(k)
        praw = (prev or {}).get("raw") or {}
        srid = prev["source_record_id"] if prev else f"{k}:{P.episode_stamp(fetched)}"
        opened += prev is None
        reopen_day = date.fromisoformat(a["reopen_day"])
        sr = {"text": a["reopen_text"], "at": a["reopen_day"], "precision": "day", "basis": REOPEN_BASIS}
        passed = datetime(reopen_day.year, reopen_day.month, reopen_day.day, tzinfo=ZONE) + timedelta(days=1) <= now
        started = None
        if a["close_day"]:
            close_day = date.fromisoformat(a["close_day"])
            started = datetime(close_day.year, close_day.month, close_day.day, tzinfo=ZONE).isoformat()
        # DEM's closing words: this part's, or, in the "are CLOSED" form, those the record kept from DEM's earlier notice
        close_text = a["close_text"] or praw.get("notice_close_text")
        raw = {"area_key": k, "location": a["location"], "area_codes": codes, "notice_code": a["code"],
               "listed_by": "notice", "notice_heading": notice.get("heading"), "notice_paragraph": a["paragraph"],
               "notice_item": a["item_text"], "notice_close_text": close_text,
               **({"notice_cause_text": a["cause_text"]} if a.get("cause_text") else {}), "scheduled_reopen": sr,
               "scheduled_reopen_passed": passed, "table_updated": parsed["updated"],
               "rain_totals_text": parsed["rain_totals_text"], "reason": reason, "reason_basis": NOTICE_REASON_BASIS,
               "start_basis": (praw.get("start_basis") or START_BASIS) if prev else
               NOTICE_START_BASIS if a["close_day"] else NOTICE_FIRST_READ_BASIS,
               "time_zone": "America/New_York",
               "_first_seen_at": praw.get("_first_seen_at") or fetched, "_last_seen_in_source": fetched,
               "_poll_confirmed": True, "page_url": URL, "state": "RI"}
        history = notice_updates(praw, a, parsed["updated"], fetched)
        if history:
            raw["notice_updates"] = history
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
        reopens = a["reopen_text"].lower()
        if a["close_text"]:
            said = f"DEM's notice gives the closing as {a['close_text'].lower()} and the reopening as {reopens}"
        elif close_text:
            said = f"DEM's notice gave the closing as {close_text.lower()} and now gives the reopening as {reopens}"
        else:
            said = f"DEM's notice lists the area as CLOSED and gives the reopening as {reopens}"
        records[srid] = event(
            source_id=SOURCE_ID, source_record_id=srid, event_type="shellfish_closure", status="advisory_active",
            waterbody_text=a["location"], water_slugs=slugs, water_match=match, lat=lat, lon=lon,
            coord_source=COORD_SOURCE if lat is not None else None, coord_precision_m=None,
            started_at=prev["started_at"] if prev else (started or fetched),
            time_precision=(prev.get("time_precision") or "poll") if prev else "day" if started else "poll",
            published_at=parsed["updated"],
            source_updated_at=parsed["updated"], fetched_at=fetched, authority=AUTHORITY, source_url=URL, raw=raw,
            advice_text=(f"Shellfish harvest closure (Rhode Island DEM's emergency closure notice{cause}): "
                         f"{a['location']}. {said} (DEM's schedule, not a confirmed reopening). DEM's "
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
    """The ledger key of an unread entry: the area's key or its name, else a digest of DEM's words of the notice part
    (two parts that differ anywhere are two gaps; an unchanged part keeps its history)."""
    if u.get("area_key"):
        return u["area_key"]
    if u.get("location"):
        return P.slug(u["location"])
    if u.get("text"):
        return "notice " + hashlib.sha256(u["text"].encode("utf-8")).hexdigest()[:16]
    return f"row {u.get('row')}"


def quoted(t: str, n: int) -> str:
    """DEM's words in quotation marks, cut at n characters with the cut shown (" ...")."""
    return f'"{t}"' if len(t) <= n else f'"{t[:n].rstrip()} ..."'


def words_label(u: dict) -> str | None:
    """The public label of an unread entry: the area as DEM names it, else DEM's words of the notice part, quoted and
    cut at WORDS_LABEL_MAX characters (the label says so; the whole text is in meta.unread)."""
    if u.get("location"):
        return u["location"]
    t = u.get("text")
    if not t:
        return None
    return quoted(t, WORDS_LABEL_MAX) + (f" (first {WORDS_LABEL_MAX} characters)" if len(t) > WORDS_LABEL_MAX else "")


def notice_note(unread: list[dict]) -> str | None:
    """The barrier's note for the notice parts not taken, shown in the source tally: DEM's words of each part, quoted,
    cut evenly to fit NOTE_MAX characters."""
    words = list(dict.fromkeys(u["text"] for u in unread if u.get("part") == "notice" and u.get("text")))
    if not words:
        return None
    head = "DEM's words: "
    for k in range(len(words), 0, -1):          # as many parts as fit with at least 20 characters each
        left = len(words) - k
        more = f" | {left} more part{'s' if left > 1 else ''}" if left else ""
        room = (NOTE_MAX - len(head) - len(more) - 3 * (k - 1)) // k - 6
        if room >= 20 or k == 1:
            return head + " | ".join(quoted(t, room) for t in words[:k]) + more
    return None


def unread_cause(reason: str) -> str:
    """The stable class of an unread row's reason, for the standing-gap ledger."""
    r = (reason or "").lower()
    if "status" in r and "not take" in r:
        return "unknown-status"
    return re.sub(r"[^a-z0-9]+", "-", r).strip("-")[:60] or "unread"


def unread_gap(u: dict) -> dict:
    cause = unread_cause(u.get("reason"))
    if u.get("part") == "notice":
        return {"key": unread_key(u), "url": URL, "cause": cause, "unit": "row", "label": words_label(u),
                "barrier": NOTICE_BARRIER, "reason": NOTICE_GAP_REASON}
    return {"key": unread_key(u), "url": URL, "cause": cause, "unit": "row", "label": words_label(u),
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
            save_raw(SOURCE_ID, saved_form(parse(page, fetched, starts_of(prev))), "json")   # the parsed table only
    except Exception as e:  # noqa: BLE001 (any failure keeps the previous records)
        P.write_refused(SOURCE_ID, P.safe_error(e), EVENTS_DIR)
        print(f"{SOURCE_ID}: FAILED {P.safe_error(e)}", file=sys.stderr)
        return 1
    prev_meta = prev_doc.get("meta") or {}
    verdict = G.reconcile(prev_meta, [unread_gap(u) for u in meta["unread"]], fetched,
                          legacy={unread_key(u): unread_cause(u.get("reason")) for u in prev_meta.get("unread") or []
                                  if isinstance(u, dict)}, legacy_seen=prev_doc.get("fetched_at"))
    note = notice_note(meta["unread"])
    meta.update(G.meta_fields(verdict, notes={NOTICE_BARRIER: note} if note else None))
    if meta["unread"]:
        why = "; ".join(f"DEM's notice: {u['reason']}" if u.get("part") == "notice"
                        else f"row {u['row']}: {u['reason']}" for u in meta["unread"])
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
