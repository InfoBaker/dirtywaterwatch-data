"""TDEC Division of Water Resources complaints filed under "Ag / Animal Waste", as farm waste complaints ->
data/build/events/tn-tdec-complaints-animal-waste.json.

Source (registry tn-tdec-complaints-animal-waste; public, no sign-in)
  "DWR Complaints", an Oracle APEX interactive report of the Tennessee Department of Environment and Conservation's
  Division of Water Resources (https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250; APEX 24.2, region
  DWR_COMPLAINTS). Its page help says: "This report summarizes all complaint-related activities and information
  collected by the DWR staff. The records are presented in a descending order of date when complaint was received."
  The page states no disclaimer and no meaning for its status codes. Its CSV gives eleven columns: ID, Site ID,
  Site, EFO (the field office), County, Permit No, Concerning (a coded subject: 37 values, one of them "Ag / Animal
  Waste"), Status (coded), Received, Investigated, Completed (dates, DD-MON-YYYY). No narrative, no water, no point,
  no quantity and no time of day. Each complaint has a public page (page 34251, "Complaint Details") that the record
  links to and that the reader reads once (Complaint pages, below).

The whole history and the window (measured 2026-12-23)
  The report's default view filters "Received is in the last 3 months", and the report gives at most 10,000 rows
  (its maxRowCount): cleared of its filters (CIR) it gave the first 10,000 of the query's own order, which skipped
  most of 2014 to 2025. A column filter in the address (IR_Concerning, IREQ_CONCERNING) is ignored: the columns are
  mixed-case quoted names. The report's row search is honoured in the address: IR_ROWFILTER with the words
  "Ag / Animal Waste" gives "Row text contains 'Ag / Animal Waste'". With the filters cleared (CIR) it lists the whole
  history, 768 complaints received 2009 to 2026, every year present (2014 49, 2020 28, 2024 21), far under the cap;
  with the report reset to its default (RIR) it lists the concern's complaints of the last three months (2 on
  2026-12-23). The row search matches the words in any column, so the reader keeps a row only when its Concerning is
  exactly the concern (CONCERN, outer spaces aside); any other row the search brings is counted by its Concerning in
  meta.left_out and kept nowhere.

Reads (MODES)
  - "whole" (CIR and the row search): the first run, and again once WHOLE_EVERY_DAYS (7) have passed since the last
    good whole read, so a complaint older than three months whose status TDEC changes, or that TDEC removes or files
    under another concern, is brought up to date within a week.
  - "window" (RIR and the row search): every other daily read, the default view's three months.

Requests (one at a time, PAUSE_S between the two; every GET through the shared transport, common.http_get, with a
browser's headers, the source id and the run's request counter)
  1. The page (page_url(mode); f?p=2005:34250:::NO:CIR:IR_ROWFILTER:Ag%20%2F%20Animal%20Waste for a whole read).
     The host opens a session and redirects to the page in it; the final address holds the session id (SESSION).
     The page must reach the close of its main part; the active filters in its settings (the element
     DWR_COMPLAINTS_control_panel, nothing outside it) must be exactly the mode's (FILTERS: the row search alone for a
     whole read; the row search and "Received is in the last 3 months" for the window), and it must give its row
     count ("1 - 50 of 768"; "of more than 10,000", the report's cap, is a failed read) or, in its data panel read
     whole, the report's own message for no rows, NO_DATA_TEXT (a count of 0). A page that fails these checks ends the
     read before the CSV is asked for.
  2. The CSV (csv_url(mode, session)) in that session with the same items in its own address, no redirect followed,
     asked only when the page counts a row. It must hold exactly COLUMNS, end with a line break, give eleven cells a
     row, a numeric ID on every row and no ID twice, a date in the list's form (25-JUN-2026) or nothing in Received,
     Investigated and Completed, and as many rows as the page counted.
  The host refuses the runner (plain 403); the transport reads it through its proxy tiers, the residential one
  included (data/residential-proxy-hosts.json, "session": true: the page's exit address and cookies carry the CSV).
  Through the residential tier a file is read at most once in the host's 24 hours (no ETag, no Last-Modified): within
  that interval the transport raises Deferred and the run keeps the saved records and writes nothing. Each answer is
  held to MAX_PAGE_BYTES or MAX_CSV_BYTES while it is received (the transport's proxy tiers buffer an answer within
  their own byte budgets before the reader sees it). The run's time limit, RUN_WALL_S (25 minutes), is checked before
  each request, while an answer is received, when it is whole and closed, and before the read is folded: past it
  nothing of the read is folded and the read is made at the next run. After a good read the next is made EVERY_HOURS
  later (daily).
  Cost (2026-12-23): a whole read, the first run's and the weekly one, is the page (about 82 KB) and the CSV (94 KB,
  growing by about 5 KB a year): two requests, about 0.18 MB; a window read is the page (about 39 KB) and a CSV of a
  few rows (365 bytes for 2), or the page alone when the window is empty: about 0.04 MB. The transport's tries of the
  tiers before the one that answers come on top as requests, without bodies.

Failed reads (the saved complaints stay; state.last_failure; the events file ok false with the error)
  A failed request, a bot check (the transport's own words), a redirect on the CSV, an answer over its bound, a page
  without the mode's filters or its count, a CSV that is HTML, re-laid out, cut short, holds a date in another form
  or disagrees with the page's count, and a whole read with no complaint under the concern fold nothing. A whole read
  with fewer complaints than SHORT_SHARE (nine tenths) of the last good whole read, or of the saved complaints still
  listed, is a short answer and refused; a few short is taken. A complaint a good whole read no longer lists under the
  concern keeps its record (raw.no_longer_listed_since, raw.last_seen_in_source). A window read adds and updates
  complaints and never marks one no longer listed (a quiet three months lists none). A cell a later read gives
  empty keeps the saved value (raw.kept_from_an_earlier_read). A first read that fails writes no records; a later
  failed read writes the saved complaints with the feed's health false.

Complaint pages (page 34251, DETAIL_URL: it opens with no session; refresh.yml probe run 51827770233, 2026-12-25)
  The page shows a complaint's items (ITEMS, in the page's order): the DWR program area, the dates received,
  assigned, investigated, completed and referred, how the complaint came in, the concern (and its "Other" text), when
  the record was last updated, the status, the responsible party (and its number), where it was referred, the photos
  item and the comments (the complaint's description and the division's write-up, typed by the division's staff).
  The values are read by item name with the probe's parser (tn_tdec_page_probe.read_page, its fields: the item's
  _DISPLAY element, the element whose id is its name, the value of an input of that name, or the option marked
  selected in a select list of that name; line breaks kept). A page is read only when every REQUIRED item has a value
  there (an empty one where the item's own element is empty); an element of the item's name inside its label, or a
  select list with no option marked selected, gives none.
  - Which pages: each saved complaint's page once, newest received first; again only when the list's Status differs
    from the Status the list gave when the page was read (page.status_at_read). A run reads them after the list read,
    or alone in the hourly runs between daily list reads, until none is due.
  - The pace, the host's own limit kept to (refresh 51868699424, 2026-12-26: asked a second apart, the fourth page
    met AWS WAF's challenge): one page a minute, asked PAGE_EVERY_S after the request before it ended (the list's,
    when the list is read in the run, or the page before), and at most PAGES_PER_RUN (10) pages a run. A page is
    the transport's requests for it (up to about three: the tiers tried before the ISP opens the session, or a
    redirect hop); the minute is between pages. The history's 768 pages take about 77 hourly runs (three to four
    days); then the pages of new complaints and of status changes, a few a week. Each answer is held to
    MAX_DETAIL_BYTES while it is received and a run's pages to PAGE_BYTES_RUN bytes.
  - The time: ten pages a minute apart take about ten minutes (nine minutes of waits, ten with the list read before
    them, and a few seconds a page), inside PAGES_WALL_S (22 minutes of the run): no page is asked whose minute would
    end after it, and an answer that ends after it is not kept. Each request waits at most PAGE_TIMEOUT (10 s to
    connect, 15 s between two parts of the answer) whatever is left of the run: through the pages' three tiers
    (direct, data centre, ISP) a page that stalls everywhere takes about 75 s, and about 130 s when every proxy also
    fails to connect (three tries a tier, 2 s apart), so a page asked at 22 minutes ends by about 24, before
    RUN_WALL_S (25 minutes) and the feed's cap a minute after it (the Makefile's 1560 s). The state is saved every
    SAVE_EVERY_S while pages are read, so a run stopped at the feed's cap keeps every page it read.
  - The route: the transport's, as for the list (the host's exit and cookies kept for the feed's later requests),
    without its residential tier: every page is asked with residential=False, so a page the data-centre and ISP
    tiers refuse is a refusal, and no request is tried again on another address or proxy plan. On the runner the
    route is the ISP tier: the run's first request to the host goes direct, then to the data centre, then to the
    ISP, which opens the session, and every later request of the feed in the run, each page's included, goes
    straight to that ISP exit with its cookies (the transport tries no other route there). The pages' bytes come from
    the run's proxy budget (WEBSHARE_MAX_BYTES). The residential tier's caps (6 MB a run, 20 MB a day) are left to
    TDEC's Events Report, read through that tier once a day (about 2.2 MB). A run whose list read went through the
    residential tier (take_route) asks no page ("residential": that run's pages only, with no day's wait): the data
    centre and the ISP refused the host, and the session is the residential one. A page the transport says the tier
    carried, or held back by its interval (Deferred), ends the run's pages the same way (a guard: neither can happen
    with residential=False). Cost (pages of about 43 KB on the runner, 2026-12-25): ten pages about 0.4 MB a run; the
    history's 768 about 33 MB in all.
  - A page that fails keeps the saved complaint and its saved page as they were, is counted by kind in meta.pages
    and is tried again after RETRY_H hours (after MAX_PAGE_FAILURES failures, SLOW_RETRY_H). By its kind:
    - ends the run's pages at once, with no other route tried, and sets the day's wait (below): a challenge (the
      transport's bot check, a 202, or any answer but the page after the transport noted a bot check on any tier in
      the run), a sign-in page (a password field, the application's sign-in address) or the host's refusal, a 401,
      403 or 429 ("refused", REFUSED_STATUS);
    - ends the run's pages at once with no day's wait (END_KINDS; the next hourly run asks again at the same pace):
      the host's error, 500 and over ("host error"), and an answer the transport cut short, a 200 cut mid-body or a
      redirect then a lost connection ("incomplete");
    - counts toward STOP_AFTER failed pages in a row, which end the run's pages and set the day's wait: a page not
      found, 404 or 410 ("not found"); another status ("other status"); a failed request; another page of the
      application or another complaint's page ("elsewhere"); a page cut short before </html> ("short"); a page that
      does not name itself Complaint Details or gives no value for one of the REQUIRED items ("re-laid out", the
      missing items counted by name in meta.pages.items_missing); an answer over its bound ("too large") or not text.
  - On or off (2026-12-28): the source file sets the pages (pages_per_run: pages a run asks, 0 or absent none;
    page_setting), and a challenge met by the pages switches them off for good in the state (state.pages_off;
    pages_switched_off): nothing asks a page again by itself, and only the source file turns them on (pages_on_from,
    a time after the switch-off). The pages met the host's challenge after three pages on 2026-12-26, 27 and 28, and
    the pace made no difference; after the challenge the transport asked the host nothing more in that run, so that
    run's read of the sewage Events Report was not made (the next run read it). From 2026-12-28 the pages are read
    in a step of their own (--pages-only, ingest/tn_tdec_complaint_pages_step.py in INGEST_SNAPSHOTS), after the
    generic feeds and so after the Events Report, two a minute apart, and only when PAGE_GAP_H (3 h 30 min) have passed
    since a page was last asked (page_clock): the challenge follows complaint pages (PAGE_GAP_H's note). Newest
    received first, a page due again for a status change in its place by that date (pages_due). The list's own run
    asks no page. The first challenge switches them off for good, and that ends it: no further trial and no other
    pace. The run line gives the days to the end at this pace (about 14 pages a day). No page is asked before the
    source file's pages_on_from (pages_not_yet), so a challenge is always met at or after that time and the same time
    never turns the pages on again. The barrier is in meta.barriers (pages_barrier), which the source tally lists
    under the barriers inside collected feeds: the challenge, the pace and the pages still to read.
  - The wait (WAIT_REASONS): after a challenge, a sign-in page, the host's refusal or STOP_AFTER failed pages in a
    row (a list read that meets a bot check too), no page is asked for PAGES_WAIT_H hours (state.pages_wait_until and
    pages_wait_reason; meta.pages.wait_until, wait_reason, and wait for the run's own); the first run after it reads
    again at the same pace. The wait is kept in the state a refresh saves; a refresh that fails saves none, so the
    next run asks one page again and stops at the first challenge. The host is the one TDEC's sewage Events Report is
    read from, and the transport bars a host that answered a bot check, and remembers one every tier refused, for the
    rest of a run: a page asked every hour against a challenge or a refusal would leave the Events Report unread
    every hour.
  - The run's line gives the pages' status and counts only: read, failed, due, the pace, the stop and the wait;
    never a page's value.
  - Saved (state complaints.<ID>.page): the day and time read, the list's status then, and every item's value as the
    page shows it. In each record's raw.page, with the page's address and the day it was read, as TDEC wrote them.
  - The kind and the water (page_reading): no run computes them, and no record, meta or state field holds them; every
    record stays a complaint with water "not stated", and raw.page holds the page's words as TDEC wrote them.
    page_reading is a pure function of a saved page's fields and the complaint's field office (fields_of_page gives
    the fields from a published record's raw.page), by the shared functions of ia_dnr_focomp_spills, for a reading of
    the saved pages that is checked by hand before any record's kind or water changes. who_speaks(own, account,
    agency): the account is the comments; own is TDEC's own words: the page's Status and Referred To, and the
    comments' sentences TDEC's staff write in the first person. The page is TDEC's record and its comments are
    entered by TDEC's staff (complaint 28282's page: "We found that over the weekend a waste lagoon had overflowed"),
    so a sentence with a part of the division's own (the shared relayed_parts on the whole comments, a relayed passage
    left out) that opens on "I" or "we" (the shared OWN_SUBJECT, a preamble of time or place allowed; FIRST_PERSON
    keeps its first-person words) is TDEC's. The agency's names (AGENCY): TDEC, DWR, the Division, the field office
    and each of TDEC's eight field offices by the name the list's EFO column gives it (EFOS: "Columbia EFO",
    "Johnson City Environmental Field Office"), whichever office the complaint is filed under. The case "agency"
    (TDEC's staff saw or found the release), "party" (the responsible party's own report) and "official" (an
    official's own report) are an agency record; "other" (another person's account) and a page that does not say are
    a complaint. The water: water_reached_own on TDEC's own words (own, and the comments' sentences in which the
    shared staff_finding finds); a water's name only for an agency record, and a complaint's "yes" is "not stated"
    (its words kept as hedged_words). A notice of violation in the status alone states no release.

Records (one per complaint ID; event id tn-tdec-complaints-animal-waste:<ID>; event_type farm_release, status
"unknown", no start, no end, no point, no water, no quantity)
  - record_kind "complaint" for every row: TDEC's complaint list, listed and never coloured or traced.
    water_reached "not stated" (no column says whether waste reached a water); no water's name.
  - reported_at is Received, the day's start in the county's zone (time_precision "day"): Eastern in the thirty East
    Tennessee counties of 49 CFR 71.5(d), Central elsewhere and where no county is given (zones.tennessee_zone, as the
    Events Report reader does; raw.time_zone, raw.timezone_note). Investigated and Completed stay in raw, as written
    and as days; neither is ever a start or an end.
  - farm.case_status_as_written is Status as written. "NOV" is TDEC's notice of violation: raw.status_meaning says
    "TDEC issued a notice of violation", and nothing reads it as a release or as waste reaching a water. The other
    statuses ("Referred to other Agency", "No Problem Found", "Closed" ...) are kept as written. Each status seen is
    kept with the day it was first seen (raw.status_history).
  - farm.facility_as_written is Site with its spaces and line breaks made single spaces; raw.site keeps it as
    written. Site ID, EFO, county and Permit No as written (raw); a permit number is kept for a later tie to a
    permit's point and places nothing.
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the site's name, after taking out an animal word
    that names a place (ANIMAL_PLACE: "Turkey Creek", "Horse Creek", "Hog Hollow Road"); the basis quotes the name as
    written.
  - source_url is the complaint's public page (DETAIL_URL, which opens with no session).
  - raw.page once the complaint's page is read (Complaint pages): the page's words as TDEC wrote them, nothing
    computed from them.

Run from pipeline/: python -m ingest.tn_tdec_complaints_animal_waste [--at ISO] [--state PATH] [--out PATH]
    [--raw-dir DIR] [--force] [--page-file page.html --csv-file complaints.csv]
  [--mode whole|window] [--complaint-page ID=page.html ...]
  --page-file and --csv-file read saved answers instead of the network (tests, replays), as a whole read unless
  --mode says window; --force reads within EVERY_HOURS; --mode whole makes a run's read a whole one;
  --complaint-page reads a saved complaint page for a saved complaint instead of the network (no page is asked).
"""
from __future__ import annotations

import csv
import hashlib
import math
import html
import io
import json
import re
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import requests
from requests.structures import CaseInsensitiveDict

import zones
from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.generic.csv_json import decode_csv
from ingest.tn_transforms import ZONE_NOTE, county_name

SOURCE_ID = "tn-tdec-complaints-animal-waste"
HOST = "dataviewers.tdec.tn.gov"
BASE = f"https://{HOST}/dataviewers/"
CONCERN = "Ag / Animal Waste"
SEARCH = "IR_ROWFILTER:" + quote(CONCERN, safe="")
MODES = {"whole": "CIR", "window": "RIR"}        # the report cleared of its filters, or reset to its default view
REPORT_URL = BASE + "f?p=2005:34250"
DETAIL_URL = BASE + "f?p=2005:34251:::NO:34251:P34251_ROW_ID:{cid}"
SESSION = re.compile(r"[?&]p=2005:34250:(\d{6,20})(?::|&|$)")
CONTROL = f"Row text contains '{CONCERN}'"
WINDOW_FILTER = "Received is in the last 3 months"        # the report's default filter
FILTERS = {"whole": [CONTROL], "window": sorted([CONTROL, WINDOW_FILTER])}
HELP_QUOTE = ("This report summarizes all complaint-related activities and information collected by the DWR staff. "
              "The records are presented in a descending order of date when complaint was received.")
COLUMNS = ["ID", "Site ID", "Site", "EFO", "County", "Permit No", "Concerning", "Status", "Received", "Investigated",
           "Completed"]
DATE_COLUMNS = ("Received", "Investigated", "Completed")
STATE_PATH = BUILD_DIR / "tn-tdec-complaints-animal-waste-state.json"
AUTHORITY = "Tennessee Department of Environment and Conservation, Division of Water Resources (DWR Complaints)"
MAX_ROWS = 10_000            # the report's own cap (maxRowCount): a count at or past it is not the whole history
MAX_PAGE_BYTES = 2_000_000   # the page, held to this while it is received (about 82 KB)
MAX_CSV_BYTES = 5_000_000    # the CSV (94 KB for 768 rows; 10,000 rows would be about 1.2 MB)
SHORT_SHARE = 0.9
PAUSE_S = 1.0                # between the list's page and its CSV (the pages: PAGE_EVERY_S)
RUN_WALL_S = 25 * 60         # the run's time limit: past it nothing of the read is folded; read at the next run
EVERY_HOURS = 20             # after a good read, the next read is this many hours later (a daily read)
WHOLE_EVERY_DAYS = 7         # a whole read again after this many days; the window's read on the days between
HEADERS = {**BROWSER_HEADERS, "Accept": "text/html,application/xhtml+xml,text/csv;q=0.9,*/*;q=0.8"}
# TDEC's own abbreviation among the statuses, in plain words; every other status is kept as written
STATUS_MEANING = {"NOV": "TDEC issued a notice of violation"}
# an animal word that names a place in a site's name ("Turkey Creek near Holladay, TN", "UNT to Horse Creek", "Hog
# Hollow Road"): taken out before the shared animal rule reads the name; "horse arena in Sale Creek" keeps its horse
PLACE_WORDS = (r"(?:Creek|Branch|River|Fork|Hollow|Holler|Run|Lake|Pond|Springs?|Road|Rd|Lane|Ln|Pike|Highway|Hwy|"
               r"Ridge|Mountain|Mtn|Valley|Bend|Island|Bottom|Gap|Cove|Street|St|Drive|Dr|Trail|Avenue|Ave|Circle|"
               r"Cir|Way|Court|Ct|Hills?|Knob|Bluff)")
ANIMAL_PLACE = re.compile(rf"\b(?:{'|'.join(S._ANIMAL_ALT.values())})\s+{PLACE_WORDS}\b\.?", re.I)
LIMITS = ("A complaint to TDEC's Division of Water Resources filed under \"Ag / Animal Waste\", with the division's "
          "status for it. The list gives the day the division received it, the site, the county and field office "
          "and a permit number where one applies; it gives no time of a release, no water, no point and no "
          "quantity.")
TIME_NOTE = ("Received as the list gives it, a date only, read in the county's zone (Eastern in East Tennessee, "
             "Central elsewhere).")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}

# ---- the complaint pages (module docstring, Complaint pages)
# the items of page 34251 in the page's order: (APEX item, key in raw.page, the page's label or None, required)
ITEMS = (
    ("P34251_ROW_ID", "complaint_id", None, True),
    ("P34251_DIVISION", "program_area", "DWR Program Area", True),
    ("P34251_DATE_RECEIVED", "date_received", "Date Received", True),
    ("P34251_HOW_RECEIVED", "how_received", "How Received", True),
    ("P34251_CONCERNING", "concerning", "Concerning", True),
    ("P34251_CONCERNING_OTHER", "concerning_other", "Concerning (Other)", True),
    ("P34251_ASSIGNED_DATE", "assigned_on", "Assigned on", True),
    ("P34251_LASTUPDATED", "record_last_updated", "Record Last Updated", True),
    ("P34251_SITE_ID", "site_id", None, False),
    ("P34251_STATUS", "status", "Status", True),
    ("P34251_DATE_INVESTIGATED", "date_investigated", "Date Investigated", True),
    ("P34251_RESPONSIBLE_PARTY", "responsible_party", "Responsible Party", True),
    ("P34251_RESPONSIBLE_PARTY_NO", "responsible_party_no", None, False),
    ("P34251_DATE_COMPLETED", "completed_on", "Completed on", True),
    ("P34251_REFERRED_TO", "referred_to", "Referred To", True),
    ("P34251_DATE_REFERRED", "referred_on", "Referred on", True),
    ("P34251_PHOTOS", "photos", "Photos", True),
    ("P34251_COMMENTS", "comments", None, True),
)
REQUIRED = tuple(item for item, _, _, need in ITEMS if need)
MAX_DETAIL_BYTES = 1_000_000     # a complaint's page, held to this while it is received (about 43 KB)
PAGES_PER_RUN = 10               # complaint pages a run asks at most (the history is 768: about 77 hourly runs)
PAGE_GAP_H = 3.5                 # the page step asks pages only this long after the last page was asked (page_clock):
# the host's challenge follows complaint pages, not requests: the fourth page in a run met it on 2026-12-26, 27 and 28
# whatever the spacing (1 s or 60 s), and four pages within 1 h 39 min across two runs met it (2026-12-25, 22:00 and
# 23:39Z), while four within 3 h 17 min (18:43 and 22:00Z) did not; 3 h 30 min keeps a little in hand
PAGE_EVERY_S = 60                # a page is asked this long after the request before it ended (one a minute)
PAGE_BYTES_RUN = 40_000_000      # bytes of complaint pages a run reads at most (ten pages are about 0.4 MB)
# each request of a page waits at most 10 s to connect and 15 s between two parts of the answer, whatever is left of
# the run; through the pages' three tiers (direct, data centre, ISP; never the residential tier) a page that stalls
# everywhere takes about 75 s, and about 130 s when every proxy also fails to connect (three tries a tier, 2 s
# apart): no page is asked whose minute would end past PAGES_WALL_S, PAGES_MARGIN_S before the run limit, and the
# feed's cap is a minute after it, so a page that stalls ends before the cap (module docstring, Complaint pages)
PAGE_TIMEOUT = (10, 15)
PAGES_MARGIN_S = 180
PAGES_WALL_S = RUN_WALL_S - PAGES_MARGIN_S   # a run asks no page after this many seconds (22 minutes)
PAGES_WAIT_H = 24                # no page for this many hours after one of WAIT_REASONS
# why no page is asked for PAGES_WAIT_H hours (state.pages_wait_reason): a challenge, a sign-in page, the host's
# refusal (REFUSED_STATUS) or STOP_AFTER failed pages in a row. TDEC's sewage Events Report is read from the same
# host, and a bot check or a refusal there marks the host barred or refused for the rest of a run
WAIT_REASONS = ("challenge", "sign-in", "refused", "failures")
REFUSED_STATUS = (401, 403, 429)  # the host's refusal of a page: the run's pages end and none is asked for a day
# a page's answer of these kinds ends the run's pages with no day's wait (the host's error, an answer cut short)
END_KINDS = ("host error", "incomplete")
# the kinds of an answer that is not the page, by its HTTP status (status_kind); after a bot check the transport noted
# in the run, each is a challenge
STATUS_KINDS = ("refused", "not found", "host error", "other status", "incomplete")
RETRY_H = 24                     # a page that failed is tried again after this many hours
MAX_PAGE_FAILURES = 3            # and after this many failures in a row, once in SLOW_RETRY_H hours
SLOW_RETRY_H = 7 * 24
STOP_AFTER = 3                   # failed pages in a row that end a run's pages
SAVE_EVERY_S = 60                # the state is saved this often while pages are read
RESIDENTIAL = "proxy-residential"
TIER_RANK = {"direct": 0, "proxy-datacenter": 1, "proxy-isp": 2, RESIDENTIAL: 3}
# TDEC's environmental field offices, as the list's EFO column writes them: each is TDEC's staff on every complaint
EFOS = ("Chattanooga", "Columbia", "Cookeville", "Jackson", "Johnson City", "Knoxville", "Memphis", "Nashville")
# TDEC's names for itself in its comments (the agency of the shared who_speaks): the department, the division and
# every field office
AGENCY = ("TDEC", "DWR", "Division", "Division of Water Resources", "EFO", "Environmental Field Office",
          "Field Office") + tuple(f"{e} {office}" for e in EFOS
                                  for office in ("EFO", "Environmental Field Office", "Field Office"))
# the first-person words of the shared OWN_SUBJECT: a sentence of TDEC's staff in the first person (module docstring)
FIRST_PERSON = re.compile(r"\b(?:I|we)(?:\s+staff)?\s*$", re.I)


class ReadError(ValueError):
    """An answer that cannot be folded (module docstring, Failed reads)."""


class RunLimit(Exception):
    """The run's time limit passed: nothing of the read is folded; it is made at the next run."""


def page_url(mode: str) -> str:
    return BASE + f"f?p=2005:34250:::NO:{MODES[mode]}:{SEARCH}"


def csv_url(mode: str, session: str) -> str:
    return BASE + f"f?p=2005:34250:{session}:CSV::{MODES[mode]}:{SEARCH}"


PAGE_URL = page_url("whole")
WINDOW_URL = page_url("window")


# ---------------------------------------------------------------- the page

def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())


def element(page: str, ident: str) -> str | None:
    """The whole <div> element whose id is ident, its descendants included (div tags counted to its own close); None
    when the page has no such element or it never closes (a page cut short)."""
    m = re.search(rf'<div\b[^>]*\bid="{re.escape(ident)}"[^>]*>', page)
    if not m:
        return None
    depth = 0
    for t in re.finditer(r"<div\b[^>]*>|</div\s*>", page[m.start():]):
        depth += -1 if t.group(0).startswith("</") else 1
        if depth == 0:
            return page[m.start():m.start() + t.end()]
    return None


def page_filters(page: str) -> list[tuple[str, bool]]:
    """[(label, checked)] of the report's filters in its settings, the element DWR_COMPLAINTS_control_panel and
    nothing outside it (the row search included); highlights left out."""
    settings = element(page, "DWR_COMPLAINTS_control_panel")
    panel = re.search(r'<ul\b[^>]*class="a-IRR-controls"[^>]*>(.*?)</ul>', settings or "", re.S)
    if not panel:
        return []
    out = []
    for li in re.findall(r"<li\b[^>]*>.*?</li>", panel.group(1), re.S):
        box = re.search(r'<input\b[^>]*data-setting="filter"[^>]*>', li)
        if not box:
            continue
        fid = re.search(r'data-filter-id="([^"]+)"', box.group(0))
        label = re.search(rf'<span\b[^>]*id="control_text_{re.escape(fid.group(1))}"[^>]*>(.*?)</span>', li, re.S) \
            if fid else None
        on = re.search(r'\schecked(?:\s*=\s*"checked"|\s|/|>)', box.group(0)) is not None
        out.append((_text(label.group(1)) if label else "", on))
    return out


NO_DATA_TEXT = "Your search criteria did not match any records in the database."     # the report's own message


def no_rows(page: str) -> bool:
    """Whether the report's data panel, whole, holds the report's message for no rows (NO_DATA_TEXT) and no table."""
    panel = element(page, "DWR_COMPLAINTS_data_panel")
    if panel is None or "a-IRR-table" in panel:
        return False
    m = re.search(r'<div\b[^>]*class="a-IRR-noDataMsg"[^>]*>.*?<span\b[^>]*class="a-IRR-noDataMsg-text"[^>]*>(.*?)'
                  r'</span>\s*</div>', panel, re.S)
    return bool(m) and _text(m.group(1)) == NO_DATA_TEXT


def page_count(page: str) -> int:
    """The report's row count from its pagination ("1 - 50 of 768"), 0 where the report's data panel holds its message
    for no rows ("Your search criteria did not match any records in the database."); ReadError when the page gives
    neither or says "of more than 10,000" (the report's cap)."""
    labels = [_text(x) for x in re.findall(r'class="a-IRR-pagination-label"[^>]*>(.*?)</span>', page, re.S)]
    counts = set()
    for t in labels:
        m = re.fullmatch(r"(\d[\d,]*) - (\d[\d,]*) of (more than )?(\d[\d,]*)", t)
        if not m:
            continue
        if m.group(3):
            raise ReadError("the report counts more rows than it gives (its cap): not the whole history")
        counts.add(int(m.group(4).replace(",", "")))
    if not counts and not labels and no_rows(page):
        return 0
    if len(counts) != 1:
        raise ReadError("the page gives no count of its rows")
    return counts.pop()


def read_page(page: str, mode: str = "whole") -> int:
    """The row count of the report page, after checking its active filters are exactly the mode's (FILTERS);
    ReadError otherwise, and for a page cut short before its main part closes."""
    if "</main>" not in page:
        raise ReadError("the page ends before its main part closes: cut short")
    filters = page_filters(page)
    if not filters:
        raise ReadError("the page shows no row search: not the concern's complaints")
    active = sorted(label for label, on in filters if on)
    if active != FILTERS[mode]:
        raise ReadError("the page's filters are not the row search alone" if mode == "whole" else
                        "the page's filters are not the row search and the default three months")
    n = page_count(page)
    if n >= MAX_ROWS:
        raise ReadError("the report counts as many rows as it can give (its cap): not the whole history")
    return n


def session_of(url: str) -> str:
    """The APEX session id in the page's final address; ReadError when the host or the session is missing."""
    parts = urlsplit(url or "")
    m = SESSION.search("?" + parts.query) if parts.netloc.lower() == HOST else None
    if not m:
        raise ReadError("no session in the page's final address: the handshake changed")
    return m.group(1)


# ---------------------------------------------------------------- the CSV

def read_csv(content: bytes, expected: int | None) -> list[dict]:
    """The rows of the CSV as written ({column: cell}); ReadError for an answer that is HTML, re-laid out, cut short,
    holds an ID twice or disagrees with the page's count (expected; None in a replay without the page)."""
    text = decode_csv(content, {"csv": {"encoding": "utf-8-sig", "invalid_bytes": "cp1252"}})
    if "<html" in text[:500].lower() or "<!doctype" in text[:500].lower():
        raise ReadError("an HTML page, not the CSV")
    if not text.strip():
        if expected == 0:
            return []
        raise ReadError("an empty CSV")
    if not text.endswith(("\n", "\r")):
        raise ReadError("the CSV ends inside a row: cut short")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows or rows[0] != COLUMNS:
        raise ReadError("the CSV's columns changed")
    out, seen = [], set()
    for cells in rows[1:]:
        if len(cells) != len(COLUMNS):
            raise ReadError(f"a CSV row of {len(cells)} cells where the report has {len(COLUMNS)}")
        row = dict(zip(COLUMNS, cells))
        cid = row["ID"].strip()
        if not cid.isdigit():
            raise ReadError("a CSV row without a numeric ID")
        if cid in seen:
            raise ReadError("an ID twice in the CSV")
        if any(row[k].strip() and day_of(row[k]) is None for k in DATE_COLUMNS):
            raise ReadError("a date in a form the list does not use (25-JUN-2026): the list's layout changed")
        seen.add(cid)
        out.append(row)
    if expected is not None and len(out) != expected:
        raise ReadError(f"the CSV gives {len(out)} rows where the page counts {expected}")
    if len(out) >= MAX_ROWS:
        raise ReadError("the CSV gives as many rows as the report can give (its cap): not the whole history")
    return out


def select(rows: list[dict]) -> tuple[list[dict], dict]:
    """(the rows whose Concerning is the concern, {other Concerning: count}): the fixed rule of the source."""
    kept, other = [], {}
    for r in rows:
        c = r.get("Concerning") or ""
        if c.strip() == CONCERN:
            kept.append(r)
        else:
            other[c] = other.get(c, 0) + 1
    return kept, other


# ---------------------------------------------------------------- the records

def day_of(s: str | None) -> str | None:
    """'25-JUN-2026' -> '2026-06-25'; None when it is not such a date."""
    m = re.fullmatch(r"\s*(\d{1,2})-([A-Za-z]{3})-(\d{4})\s*", s or "")
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return datetime(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def one_line(s: str | None) -> str | None:
    t = " ".join((s or "").split())
    return t or None


def animal_of_site(site: str | None) -> tuple[str, str | None]:
    """(animal, basis) from the site's name by the shared rule, with an animal word that names a place taken out
    first (ANIMAL_PLACE); the basis quotes the name as written."""
    if not site:
        return "not stated", None
    animal, basis = S.animal_of(None, None, ANIMAL_PLACE.sub(" ", site))
    return animal, (f'the site\'s name: "{site}"' if basis else None)


def make_record(cid: str, saved: dict, at: str) -> dict:
    row = saved.get("row") or {}
    site = one_line(row.get("Site"))
    county = county_name(row.get("County"))
    zone = zones.tennessee_zone(county) if county else zones.CENTRAL
    received = day_of(row.get("Received"))
    reported = datetime.fromisoformat(received).replace(tzinfo=ZoneInfo(zone)).isoformat() if received else None
    status = (row.get("Status") or "").strip() or None
    animal, basis = animal_of_site(site)
    farm = {"record_kind": "complaint", "animal": animal, "water_reached": "not stated"}
    if basis:
        farm["animal_basis"] = basis
    if site:
        farm["facility_as_written"] = site
    if status:
        farm["case_status_as_written"] = status
    cell = lambda k: (row.get(k) or "").strip() or None  # noqa: E731
    raw = {"complaint_id": cid, "state": "TN", "site_id": cell("Site ID"), "site": row.get("Site") or None,
           "efo": cell("EFO"), "county": county, "county_as_written": cell("County"), "permit_no": cell("Permit No"),
           "concerning": cell("Concerning"), "status": status,
           "received_as_written": cell("Received"),
           "investigated": day_of(row.get("Investigated")), "investigated_as_written": cell("Investigated"),
           "completed": day_of(row.get("Completed")), "completed_as_written": cell("Completed"),
           "time_zone": zone,
           "timezone_note": ZONE_NOTE.format(zone="Eastern" if zone == zones.EASTERN else "Central",
                                             county=county or "county not given: the state's larger part"),
           "time_note": TIME_NOTE, "start_note": "the list gives no time of a release",
           "record_kind_basis": "a complaint to TDEC's Division of Water Resources, as its complaint list files it",
           "water_basis": "the list has no field for whether waste reached a water",
           "limits": LIMITS, "scope": {"quote": HELP_QUOTE, "url": REPORT_URL},
           "status_history": saved.get("statuses") or [],
           "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("listed_at") or "")[:10] or None}
    if status in STATUS_MEANING:
        raw["status_meaning"] = STATUS_MEANING[status]
    if received is None:
        raw["received_note"] = "the list gives no Received date: no report time"
    if saved.get("kept"):
        raw["kept_from_an_earlier_read"] = saved["kept"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    if saved.get("page"):
        raw["page"] = page_raw(cid, saved["page"])        # TDEC's words as written; nothing is computed from them here
    return event(source_id=SOURCE_ID, source_record_id=cid, event_type="farm_release", status="unknown",
                 waterbody_text=None, lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                 time_precision="day" if reported else None, reported_at=reported, published_at=None,
                 source_updated_at=None, fetched_at=saved.get("listed_at") or at, material=None, volume_gal=None,
                 volume_text=None, estimate_flag="unknown", authority=AUTHORITY, advice_text=None,
                 source_url=DETAIL_URL.format(cid=cid), raw=raw, parse_error=None, farm=farm)


def records(state: dict, at: str) -> list[dict]:
    out = [make_record(cid, c, at) for cid, c in (state.get("complaints") or {}).items()]
    out.sort(key=lambda r: (r["reported_at"] or "", int(r["source_record_id"])), reverse=True)
    return out


# ---------------------------------------------------------------- the state

def fold(state: dict, rows: list[dict], at: str, mode: str = "whole") -> int:
    """Merge a read's rows of the concern into state. A whole read: ReadError, before anything is folded, for a read
    with no complaint or a short one; a saved complaint it does not list is marked no longer listed. A window read
    adds and updates only. Returns the new complaints."""
    saved = state.setdefault("complaints", {})
    listed = [k for k, c in saved.items() if not c.get("gone_at")]
    last = state.get("last_total") or 0
    n = len(rows)
    whole = mode == "whole"
    if whole and n == 0:
        raise ReadError("the row search lists no complaint under the concern: the saved complaints stay")
    if whole and n < SHORT_SHARE * last:
        raise ReadError(f"the list gives {n} complaints where the last read gave {last}: a short answer, the saved "
                        "complaints stay")
    if whole and n < SHORT_SHARE * len(listed):
        raise ReadError(f"the list gives {n} complaints where {len(listed)} are saved: a short answer, the saved "
                        "complaints stay")
    added, seen, day = 0, set(), at[:10]
    for row in rows:
        cid = row["ID"].strip()
        seen.add(cid)
        c = saved.get(cid)
        status = (row.get("Status") or "").strip()
        if c is None:
            saved[cid] = {"row": dict(row), "first_seen_at": at, "listed_at": at,
                          "statuses": [{"status": status, "first_seen": day}] if status else []}
            added += 1
            continue
        old, new, kept = c.get("row") or {}, dict(row), list(c.get("kept") or [])
        for k in COLUMNS:
            if not (new.get(k) or "").strip() and (old.get(k) or "").strip():
                new[k] = old[k]                       # a cell given empty keeps the saved value
                if k not in kept:
                    kept.append(k)
            elif (new.get(k) or "").strip() and k in kept:
                kept.remove(k)
        if kept:
            c["kept"] = kept
        else:
            c.pop("kept", None)
        hist = c.setdefault("statuses", [])
        now_status = (new.get("Status") or "").strip()
        if now_status and (not hist or hist[-1].get("status") != now_status):
            hist.append({"status": now_status, "first_seen": day})
        c.update(row=new, listed_at=at)
        c.pop("gone_at", None)
    if whole:
        for cid, c in saved.items():
            if cid not in seen and not c.get("gone_at"):
                c["gone_at"] = at
        state.update(last_whole_at=at, last_total=n)
    else:
        state["last_window_at"] = at
    state.pop("last_failure", None)
    state["last_read_at"] = at
    return added


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    t = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
    return (t(b) - t(a)).total_seconds() / 3600


# ---------------------------------------------------------------- the network

def _past(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise RunLimit()


def get_answer(url: str, sess, counter, limit: int, follow: bool, deadline: float = float("inf")) -> tuple[str, bytes]:
    """(the final address, the body) of one GET by the shared transport in the run's session, counted; the body held
    to limit bytes while it is received. A redirect where none is followed, a status of 400 or more, or an answer
    over limit is a failed read; RunLimit when the deadline passes before the request, while the answer is received or
    by the time it is whole and closed."""
    _past(deadline)
    _take(counter)
    r = http_get(url, get=sess.get, source_id=SOURCE_ID, headers=HEADERS, timeout=(20, 120), stream=True,
                 allow_redirects=follow, request_budget=counter)
    try:
        _past(deadline)
        if r.is_redirect:
            raise ReadError("the host answered with a redirect")
        r.raise_for_status()
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > limit:
            raise ReadError(f"the answer states more than {limit} bytes: not read")
        body, n = [], 0
        for piece in r.iter_content(1 << 16):
            n += len(piece)
            if n > limit:
                raise ReadError(f"the answer passed {limit} bytes: not read")
            body.append(piece)
            _past(deadline)
        final = str(r.url or "")
    finally:
        r.close()
    _past(deadline)                                   # the answer's end and its close count too
    return final, b"".join(body)


def _take(counter) -> None:
    if not counter.take():
        raise ReadError("the run's request budget is spent")


def fetch(mode: str, counter, deadline: float, sess=None) -> tuple[int, bytes]:
    """(the page's row count, the CSV's bytes, b"" when the page counts none) of one read in the mode; ReadError for a
    page that fails its checks (the CSV is then not asked for); RunLimit past the run's time limit."""
    sess = sess or requests.Session()
    sess.headers.update(HEADERS)
    final, body = get_answer(page_url(mode), sess, counter, MAX_PAGE_BYTES, True, deadline)
    try:
        page = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("the page is not text") from e
    total = read_page(page, mode)
    session = session_of(final)
    if total == 0:
        return 0, b""
    time.sleep(PAUSE_S)
    return total, get_answer(csv_url(mode, session), sess, counter, MAX_CSV_BYTES, False, deadline)[1]


# ---------------------------------------------------------------- the complaint pages

class PageError(ValueError):
    """A complaint page that is not read (module docstring, Complaint pages): its kind and the missing items."""

    def __init__(self, kind: str, words: str, missing=()):
        super().__init__(words)
        self.kind, self.missing = kind, list(missing)


def read_detail(page: str, cid: str) -> dict:
    """{item: its value as the page shows it} for the items of ITEMS a complaint's page shows (the probe's read_page,
    its fields); PageError for a page cut short ("short"), one that does not name itself Complaint Details or gives no
    value for a REQUIRED item ("re-laid out", the items named) and another complaint's page ("elsewhere"). An item
    has a value only where the page shows it in the item's own element, its display element, an input of its name or
    the selected option of a select list of its name (an empty value where that element is empty): an element of the
    item's name inside its label, or a select list with no option selected, gives none, and the page is not read."""
    from ingest import tn_tdec_page_probe as P
    if not re.search(r"</html\s*>", page, re.I):
        raise PageError("short", "the page ends before its close: cut short")
    fields = P.read_page(page).fields
    missing = [item for item in REQUIRED if item not in fields]
    if missing or not P.named_complaint_details(page):
        raise PageError("re-laid out", "the page is not the complaint's details in their known layout", missing)
    if (fields.get("P34251_ROW_ID") or "").strip() != cid:
        raise PageError("elsewhere", "another complaint's page answered")
    return {item: fields[item] for item, *_ in ITEMS if item in fields}


def _retry_h(fail: dict) -> float:
    return SLOW_RETRY_H if int(fail.get("count") or 0) >= MAX_PAGE_FAILURES else RETRY_H


def page_due(c: dict, at: str) -> bool:
    """Whether a saved complaint's page is due: never read, or the list's Status differs from the one it gave when the
    page was read; a page that failed waits RETRY_H hours (SLOW_RETRY_H after MAX_PAGE_FAILURES failures)."""
    fail = c.get("page_failure")
    if fail and _hours_since(fail.get("at"), at) < _retry_h(fail):
        return False
    page = c.get("page")
    if not page:
        return True
    return ((c.get("row") or {}).get("Status") or "").strip() != (page.get("status_at_read") or "")


def pages_due(state: dict, at: str) -> list[str]:
    """The IDs of the due pages (page_due), newest received first."""
    comps = state.get("complaints") or {}
    due = [cid for cid, c in comps.items() if page_due(c, at)]
    return sorted(due, key=lambda k: (day_of((comps[k].get("row") or {}).get("Received")) or "",
                                      int(k) if k.isdigit() else 0), reverse=True)


def pages_outstanding(state: dict) -> int:
    """The complaints whose page is still to read (never read, or the list's Status changed since), a failed page
    waiting for its retry included: the barrier's documents (pages_barrier)."""
    return sum(1 for c in (state.get("complaints") or {}).values()
               if not c.get("page")
               or ((c.get("row") or {}).get("Status") or "").strip() != (c["page"].get("status_at_read") or ""))


def page_clock(state: dict) -> str | None:
    """When a page was last asked: state.pages_last_asked_at, or for a state from before the clock the latest time a
    saved page was read or failed (2026-12-28: the pages asked 01:46 to 01:49Z)."""
    if state.get("pages_last_asked_at"):
        return state["pages_last_asked_at"]
    times = [t for c in (state.get("complaints") or {}).values()
             for t in ((c.get("page") or {}).get("read_at"), (c.get("page_failure") or {}).get("at")) if t]
    parsed = [(_instant_time(t), t) for t in times]
    parsed = [(d, t) for d, t in parsed if d is not None]
    return max(parsed)[1] if parsed else None           # the latest instant, whatever zone each time is written in


def _later_than(a: str | None, b: str | None) -> bool:
    """Whether time a is later than time b, compared as instants (a time with no zone read as UTC); False when either
    is missing or not a time."""
    ta, tb = _instant_time(a), _instant_time(b)
    return bool(ta and tb and ta > tb)


def _later(at: str, hours: float) -> str:
    t = datetime.fromisoformat(at.replace("Z", "+00:00")) + timedelta(hours=hours)
    return t.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_detail(url: str, sess, counter, deadline: float, meter: list) -> tuple[int, CaseInsensitiveDict, str, bytes]:
    """(status, headers, final address, body) of one complaint page by the shared transport in the run's session,
    redirects followed (the page opens its own session), never through the residential tier, counted; the body of an
    answer under 400 held to MAX_DETAIL_BYTES while it is received (meter[0] the bytes received); each request's wait
    fixed (PAGE_TIMEOUT), and RunLimit when the deadline passes before the request, while the answer is received or
    by its close."""
    _past(deadline)
    _take(counter)
    r = http_get(url, get=sess.get, source_id=SOURCE_ID, headers=HEADERS, timeout=PAGE_TIMEOUT, stream=True,
                 allow_redirects=True, request_budget=counter, residential=False)
    try:
        status = int(r.status_code)
        headers = CaseInsensitiveDict(dict(r.headers or {}))
        body = []
        if status < 400:
            try:
                stated = int(headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                stated = 0
            if stated > MAX_DETAIL_BYTES:
                raise PageError("too large", f"the answer states more than {MAX_DETAIL_BYTES} bytes: not read")
            for piece in r.iter_content(1 << 16):
                meter[0] += len(piece)
                if meter[0] > MAX_DETAIL_BYTES:
                    raise PageError("too large", f"the answer passed {MAX_DETAIL_BYTES} bytes: not read")
                body.append(piece)
                _past(deadline)
        final = str(r.url or "")
    finally:
        r.close()
    _past(deadline)
    return status, headers, final, b"".join(body)


def _text_of(body: bytes) -> str:
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise PageError("not text", "the page is not text") from e


def _higher(a: str | None, b: str | None) -> str | None:
    return b if b and (a is None or TIER_RANK.get(b, 0) > TIER_RANK.get(a, 0)) else a


def _bot_check_noted() -> bool:
    """Whether the transport noted a bot check for this feed in this run, on any tier (its barrier notes, read as the
    probe reads them and left in place: the feed's write takes them, and taking them here would end its session)."""
    import http_fallback as HF
    notes = HF._barriers.get() or {}
    return any(str(n).startswith("bot check") for n in (notes.get(SOURCE_ID) or notes.get(None) or ()))


def _wait(state: dict, at: str, reason: str) -> None:
    """No page is asked for PAGES_WAIT_H hours, for the reason (WAIT_REASONS); a challenge switches the pages off for
    good (state.pages_off): only the source file turns them on again (page_setting)."""
    # a failed refresh saves no state, so the next run asks one page again and stops at the first challenge
    state.update(pages_wait_until=_later(at, PAGES_WAIT_H), pages_wait_reason=reason)
    if reason == "challenge":
        state["pages_off"] = {"at": at, "reason": reason}


SOURCE_FILE = Path(__file__).resolve().parents[2] / "data" / "sources" / f"{SOURCE_ID}.yaml"


def page_setting(path: Path | None = None) -> dict:
    """The complaint pages as the source file sets them: pages_per_run (pages a run asks; 0 or absent: none) and
    pages_on_from (an ISO time a person writes when turning the pages on again: a switch-off by a challenge before it
    no longer holds). A file that cannot be read asks no page."""
    import yaml
    try:
        d = yaml.safe_load(Path(path or SOURCE_FILE).read_text()) or {}
    except (OSError, ValueError, yaml.YAMLError):
        return {"per_run": 0, "on_from": None}
    if not isinstance(d, dict):                       # a file that parses to a list or a word: no page
        return {"per_run": 0, "on_from": None}
    n = d.get("pages_per_run")
    return {"per_run": n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 0,
            "on_from": _instant(d.get("pages_on_from"))}


def _instant(v) -> str | None:
    """pages_on_from as a UTC time (YYYY-MM-DDTHH:MM:SS[.ffffff]Z): a time with its zone (YAML's own or an ISO text), a
    time with none read as UTC, a day as its start in UTC; anything else (true, a number, a bad or out-of-range text)
    is none."""
    t = _instant_time(v)
    return t.isoformat().replace("+00:00", "Z") if t else None


def _instant_time(v) -> datetime | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        if isinstance(v, datetime):
            t = v
        elif isinstance(v, date):
            t = datetime(v.year, v.month, v.day)
        elif isinstance(v, str):
            t = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        else:
            return None
        return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def pages_switched_off(state: dict, setting: dict) -> dict | None:
    """The switch-off that holds ({at, reason}), or None: a challenge met by the pages (state.pages_off, or an older
    state's day's wait for a challenge) holds until the source file's pages_on_from is later than it."""
    off = state.get("pages_off")
    if not off and state.get("pages_wait_reason") == "challenge" and state.get("pages_wait_until"):
        off = {"at": _later(state["pages_wait_until"], -PAGES_WAIT_H), "reason": "challenge"}
    if not off:
        return None
    on, at = _instant_time(setting.get("on_from")), _instant_time(off.get("at"))
    return None if on and at and on > at else off


def pages_not_yet(setting: dict, at: str) -> str | None:
    """The source file's pages_on_from while the run (at) is before it, else None: no page is asked before that time,
    so a challenge is always met at or after it, its switch-off is never earlier than it, and the same pages_on_from
    never turns the pages on again (pages_switched_off)."""
    on, now = _instant_time(setting.get("on_from")), _instant_time(at)
    return setting["on_from"] if on and now and now < on else None


def pages_word(per_run: int, off: dict | None, not_yet: str | None = None) -> str:
    """The run line's word for pages switched off: by a challenge (for good), by the source file's setting, or until
    the source file's pages_on_from."""
    if off:
        return f"off since {off['at']} ({off['reason']}; the source file turns them on)"
    if per_run > 0 and not_yet:
        return f"off until {not_yet} (pages_on_from in the source file)"
    return "off (pages_per_run 0 in the source file)"


BARRIER = "Complaint pages: the host's challenge"
NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
BARRIER_SINCE = "2026-12-25"       # four pages within 1 h 39 min across two runs met the challenge (PAGE_GAP_H's note)


def pages_barrier(per_run: int, off: dict | None, not_yet: str | None, left: int) -> list[dict]:
    """meta.barriers for the source tally (scripts/gen_source_tally.py, the barriers inside collected feeds): the
    challenge the complaint pages meet, the pages still to read as its documents (pages_outstanding), and a note in
    plain words: the pace while the pages are on, or why they are off."""
    if off:
        note = (f"The host's challenge met a complaint page again on {str(off.get('at'))[:10]}. The pages are off "
                "until another route is found; the list is read as before.")
    elif per_run <= 0 or not_yet:
        note = "The complaint pages are off in the source file; the list is read as before."
    else:
        hours, minutes = int(PAGE_GAP_H), round((PAGE_GAP_H - int(PAGE_GAP_H)) * 60)
        gap = f"{hours} hours" + (f" {minutes} minutes" if minutes else "")
        count = NUMBER_WORDS.get(per_run, str(per_run))
        some = f"{count.capitalize()} {'page is' if per_run == 1 else 'pages are'} read a minute apart"
        note = (f"On Dec. 26, 27 and 28, the host's challenge met the fourth complaint page asked in a run. {some}, "
                f"then none for {gap}: about {round(per_run * 24 / PAGE_GAP_H)} a day, newest received first.")
    return [{"barrier": BARRIER, "documents": int(left), "first_seen": BARRIER_SINCE, "note": note}]


def status_kind(code: int) -> str:
    """The kind of a page's answer that is not the page, by its HTTP status (module docstring, Complaint pages): a 202
    is AWS WAF's challenge; 401, 403 and 429 the host's refusal (REFUSED_STATUS); 404 and 410 a page not found;
    another 4xx or a status under 400 but 200 another status; 500 and over the host's error."""
    if code == 202:
        return "challenge"
    if code in REFUSED_STATUS:
        return "refused"
    if code in (404, 410):
        return "not found"
    return "host error" if code >= 500 else "other status"


def failure_kind(e: BaseException) -> str:
    """The kind of a transport failure (the probe's failure, its fixed words only): a status the transport ended on by
    status_kind, an answer it cut short "incomplete", any other failure "failed"."""
    from ingest import tn_tdec_page_probe as P
    kind, code, sub = P.failure(e)
    if kind == "failed":
        return "incomplete" if sub == "incomplete" else "failed"
    return status_kind(code) if kind == "refused" and code is not None else kind


def read_pages(state: dict, at: str, counter, deadline: float, sess, asked: bool, save=None,
               files: dict | None = None, hold: str | None = None, per_run: int = PAGES_PER_RUN) -> dict:
    """Read the due complaint pages into state (module docstring, Complaint pages), or with files ({ID: saved page})
    those pages instead of the network; returns the run's tally for meta.pages. hold: the reason this run asks no
    page (a list read through the residential tier), with no day's wait."""
    from http_fallback import BotCheck, Deferred, RequestBudgetSpent, take_route
    from ingest import tn_tdec_page_probe as P
    comps = state.get("complaints") or {}
    due = [cid for cid in files if cid in comps] if files is not None else pages_due(state, at)
    tally = {"due": len(due), "asked": 0, "read": 0, "failed": {}, "items_missing": {}, "bytes": 0, "route": None,
             "stopped": None, "wait": None}
    if files is None and _later_than(state.get("pages_wait_until"), at):
        reason = state.get("pages_wait_reason") or "waiting"
        tally.update(stopped=reason, wait=reason, left=len(due))
        return tally
    if files is None and hold:
        tally.update(stopped=hold, left=len(due))
        return tally
    in_row, saved_at = 0, time.monotonic()
    began = saved_at                                    # a page's ask time is at plus the time since the pages began
    for cid in due:
        if files is None:
            # one page a minute: PAGE_EVERY_S after the request before it (the list's or the page's) ended; no page
            # whose minute would end past the pages' time
            pause = PAGE_EVERY_S if asked else 0
            stop = "count" if tally["asked"] >= per_run else "bytes" if tally["bytes"] >= PAGE_BYTES_RUN \
                else "time" if time.monotonic() + pause > deadline else None
            if stop:
                tally["stopped"] = stop
                break
            if pause:
                time.sleep(pause)
            asked = True
        tally["asked"] += 1
        if files is None:
            # the page step's clock (page_clock): the time this page is asked, not the step's start
            state["pages_last_asked_at"] = _later(at, (time.monotonic() - began) / 3600)
        kind, fields, missing, meter, late = None, None, [], [0], False
        try:
            if files is not None:
                text = Path(files[cid]).read_text(encoding="utf-8")
            else:
                status, headers, final, body = get_detail(DETAIL_URL.format(cid=cid), sess, counter, deadline, meter)
                kind = P.verdict(status, headers, final, body)
                kind = status_kind(status) if kind == "refused" else kind      # any status but 200, by its kind
                text = None if kind else _text_of(body)
            if kind is None:
                fields = read_detail(text, cid)
        except RunLimit:
            late = True
        except BotCheck:
            kind = "challenge"
        except Deferred:
            kind = "deferred"
        except RequestBudgetSpent:
            kind = "budget"
        except PageError as e:
            kind, missing = e.kind, e.missing
        except (requests.RequestException, OSError, ValueError) as e:
            kind = failure_kind(e)
        if kind in STATUS_KINDS and files is None and _bot_check_noted():
            kind = "challenge"                        # a tier met a bot check before the answer came back
        route = (take_route(SOURCE_ID) or "direct") if files is None else None
        tally["route"] = _higher(tally["route"], route)
        tally["bytes"] += meter[0]
        # a guard: a page is asked with residential=False, so neither should happen; if one does, the run's pages end
        # (no day's wait)
        residential = route == RESIDENTIAL or kind == "deferred"
        if late:                                      # the answer came after the run's time: not kept
            tally["stopped"] = "time"
            break
        c = comps[cid]
        if kind is None:
            c["page"] = {"read_at": at, "status_at_read": ((c.get("row") or {}).get("Status") or "").strip(),
                         "fields": fields}
            c.pop("page_failure", None)
            tally["read"] += 1
            in_row = 0
        else:
            tally["failed"][kind] = tally["failed"].get(kind, 0) + 1
            for item in missing:
                tally["items_missing"][item] = tally["items_missing"].get(item, 0) + 1
            if kind not in ("deferred", "budget"):
                count = int((c.get("page_failure") or {}).get("count") or 0) + 1
                c["page_failure"] = {"kind": kind, "at": at, "count": count}
            in_row += 1
        # a challenge, a sign-in page, the host's refusal, its error or an answer cut short ends the run's pages at
        # once, and no other route is tried; a page not found, another status and the page failures count in a row
        stop = kind if kind in ("challenge", "sign-in", "refused") + END_KINDS else "residential" if residential \
            else kind if kind == "budget" else "failures" if in_row >= STOP_AFTER else None
        if stop:
            tally["stopped"] = stop
            break
        if save and time.monotonic() - saved_at >= SAVE_EVERY_S:
            save()
            saved_at = time.monotonic()
    if files is None:
        # a challenge, a sign-in page, the host's refusal or STOP_AFTER failures in a row: no page for a day
        reason = tally["stopped"] if tally["stopped"] in WAIT_REASONS else None
        if reason:
            _wait(state, at, reason)
        if _later_than(state.get("pages_wait_until"), at):
            tally["wait"] = state.get("pages_wait_reason") or "waiting"
    tally["left"] = len(pages_due(state, at))
    return tally


# ---------------------------------------------------------------- the kind and the water from a page

def agency_of(efo: str | None) -> tuple[str, ...]:
    """TDEC's names for itself (AGENCY: the department, the division and its eight field offices), with the
    complaint's own field office as the list writes it where it is not one of those."""
    e = " ".join((efo or "").split())
    own = tuple(f"{e} {office}" for office in ("EFO", "Environmental Field Office", "Field Office")) if e else ()
    return AGENCY + tuple(a for a in own if a not in AGENCY)


def first_person(comments: str) -> list[str]:
    """The comments' sentences (the shared clauses) with a part of TDEC's own (the shared relayed_parts on the whole
    comments) that opens on "I" or "we" (the shared OWN_SUBJECT; FIRST_PERSON): its staff writing in the first
    person (module docstring)."""
    sentences, out = S.clauses(comments), []
    for part, relayed in S.relayed_parts(comments):
        m = None if relayed else S.OWN_SUBJECT.search(part)
        if m and FIRST_PERSON.search(m.group(0)):
            s = next((s for s in sentences if part in s), part)
            if s not in out:
                out.append(s)
    return out


def page_reading(fields: dict, efo: str | None) -> tuple[dict, dict]:
    """(the kind, the water) a saved page's words give by the shared functions (module docstring, Complaint pages):
    a pure function of the page's fields ({item: value}; fields_of_page gives them from a record's raw.page) and the
    complaint's field office. No run calls it: no record, meta or state field holds what it gives."""
    comments = fields.get("P34251_COMMENTS") or ""
    agency = agency_of(efo)
    tdec = [v.strip() for v in (fields.get("P34251_STATUS"), fields.get("P34251_REFERRED_TO")) if v and v.strip()]
    own = first_person(comments) + tdec
    case, words = S.who_speaks(own, [comments] if comments.strip() else [], agency)
    kind = "complaint" if case in ("other", None) else "agency_record"
    found = {"record_kind": kind, "case": case, "words": words}
    staff = [c for c in S.clauses(comments) if S.staff_finding([c], agency)]
    texts = list(dict.fromkeys(own + staff))
    w = S.water_reached_own([], texts) if texts else {"answer": "not stated"}
    answer = w.get("answer") or "not stated"
    water = {"water_reached": answer}
    if kind == "complaint" and answer == "yes":       # a complaint names no water of the record
        water.update(water_reached="not stated", hedged_words=w.get("words"))
        return found, water
    for k in ("words", "hedged_words"):
        if w.get(k):
            water[k] = w[k]
    if kind == "agency_record" and answer != "no" and w.get("waterbody_text"):
        water["waterbody_text"] = w["waterbody_text"]
    return found, water


def page_raw(cid: str, page: dict) -> dict:
    """raw.page: the page's address, the day and time it was read and its items as TDEC wrote them."""
    fields = page.get("fields") or {}
    out = {"url": DETAIL_URL.format(cid=cid), "read_at": page.get("read_at")}
    out.update({key: (fields.get(item) or None) for item, key, *_ in ITEMS
                if item in fields and item != "P34251_ROW_ID"})
    return out


def fields_of_page(page: dict) -> dict:
    """A record's raw.page as the page's fields ({item: value}, an item given as null an empty value), for
    page_reading over published records."""
    return {item: page.get(key) or "" for item, key, *_ in ITEMS if key in page}


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _years(recs: list[dict]) -> dict:
    out: dict[str, int] = {}
    for r in recs:
        y = (r["raw"].get("received_as_written") or "")[-4:]
        out[y or "none"] = out.get(y or "none", 0) + 1
    return dict(sorted(out.items()))


def _files(argv, flag) -> dict[str, str]:
    """{ID: path} of each "flag ID=path" in argv."""
    out = {}
    for i, a in enumerate(argv[:-1]):
        if a == flag and "=" in argv[i + 1]:
            k, v = argv[i + 1].split("=", 1)
            out[k.strip()] = v
    return out


def main(argv=None, get_session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    if _instant_time(at) is None:
        print(f"{SOURCE_ID}: --at is a time (YYYY-MM-DDTHH:MM:SSZ)", file=sys.stderr)
        return 2
    at = _instant(at).split(".")[0].removesuffix("Z") + "Z"   # the run's time in UTC, to the second
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    page_file, csv_file = _arg(argv, "--page-file"), _arg(argv, "--csv-file")
    detail_files = _files(argv, "--complaint-page")
    list_offline = bool(page_file or csv_file)
    offline = list_offline or bool(detail_files)
    # the pages are their own step (--pages-only, ingest/tn_tdec_complaint_pages_step.py in INGEST_SNAPSHOTS, after the
    # generic feeds): the list's run asks no page, so a challenge on a page never costs the Events Report its read
    pages_only = "--pages-only" in argv
    with_pages = pages_only or "--with-pages" in argv or bool(detail_files)
    state = read_json(state_path, {}) or {}
    list_due = not pages_only and (list_offline or (not offline and (
        "--force" in argv or not out.exists() or _hours_since(state.get("last_read_at"), at) >= EVERY_HOURS)))
    setting = page_setting()
    per_run = setting["per_run"]
    off = pages_switched_off(state, setting)
    not_yet = pages_not_yet(setting, at)
    # the page clock holds for every page asked from the host (the step, and --with-pages); saved pages read offline
    # ask nothing
    clock_ok = offline or _hours_since(page_clock(state), at) >= PAGE_GAP_H
    pages_on = with_pages and not offline and per_run > 0 and not off and not not_yet \
        and not _later_than(state.get("pages_wait_until"), at) and clock_ok and bool(pages_due(state, at))
    if not offline and not list_due and not pages_on:
        until = state.get("pages_wait_until") if _later_than(state.get("pages_wait_until"), at) else None
        print(f"{SOURCE_ID}: {'page step' if pages_only else 'read at ' + str(state.get('last_read_at'))}; "
              f"the next read after {EVERY_HOURS} hours"
              + (f"; pages: {pages_word(per_run, off, not_yet)}" if per_run <= 0 or off or not_yet else
                 f"; pages: none asked until {until} ({state.get('pages_wait_reason') or 'waiting'})" if until else ""))
        return 0
    from http_fallback import BotCheck, Deferred, take_barriers, take_route
    from ingest.echo_pacing import Requests
    counter, errors, t0, hold = Requests(None), [], time.monotonic(), None
    added, total, left_out, body, mode, routes, challenged, pages = 0, None, {}, None, None, [], False, None
    sess = None
    if not offline:
        sess = (get_session() if get_session else None) or requests.Session()
        sess.headers.update(HEADERS)
    if list_due:
        if list_offline:
            mode = _arg(argv, "--mode") or "whole"
        else:
            whole_due = _hours_since(state.get("last_whole_at"), at) >= WHOLE_EVERY_DAYS * 24
            mode = "whole" if whole_due or _arg(argv, "--mode") == "whole" else "window"
        if mode not in MODES:
            print(f"{SOURCE_ID}: --mode is whole or window", file=sys.stderr)
            return 2
        try:
            if list_offline:
                page = Path(page_file).read_text(encoding="utf-8") if page_file else None
                total = read_page(page, mode) if page is not None else None
                body = Path(csv_file).read_bytes() if csv_file else b""
            else:
                total, body = fetch(mode, counter, t0 + RUN_WALL_S, sess)
            rows = read_csv(body, total)
            kept, left_out = select(rows)
            if not list_offline:
                _past(t0 + RUN_WALL_S)                # nothing is folded after the run's time limit
            added = fold(state, kept, at, mode)
        except Deferred:
            # the residential proxy read this source within its interval and the host gives no validator to ask with:
            # not a failure; the events file stays as the last run wrote it (http_fallback's docstring)
            take_route(SOURCE_ID)
            take_barriers(SOURCE_ID)
            print(f"{SOURCE_ID}: not read this run (read through the residential proxy within its interval); "
                  f"{len(state.get('complaints') or {})} complaints kept from the last read")
            return 0
        except RunLimit:
            take_route(SOURCE_ID)
            take_barriers(SOURCE_ID)
            print(f"{SOURCE_ID}: the run's time limit passed during the read; nothing of it is kept, and it is made "
                  "at the next run")
            return 0
        except (requests.RequestException, ValueError, OSError) as e:
            challenged = not list_offline and (isinstance(e, BotCheck) or _bot_check_noted())
            errors.append(error_text(e))
            state["last_failure"] = {"at": at, "reason": error_text(e)}
        if not list_offline:
            routes.append(take_route(SOURCE_ID) or "direct")
            if challenged:                            # no page for a day after a bot check (WAIT_REASONS)
                _wait(state, at, "challenge")
            elif routes[-1] == RESIDENTIAL:           # this run's pages only: they never use the residential tier
                hold = "residential"
    if detail_files:
        pages = read_pages(state, at, counter, float("inf"), None, False, files=detail_files)
    elif with_pages and not offline and per_run > 0 and not off and not not_yet and clock_ok and not challenged:
        pages = read_pages(state, at, counter, t0 + PAGES_WALL_S, sess, counter.made > 0,
                           save=lambda: write_json(state_path, state), hold=hold, per_run=per_run)
        routes.append(pages["route"])
    if not errors and list_due and not list_offline and body:
        digest = hashlib.sha256(body).hexdigest()
        if digest != state.get("csv_sha256"):         # a copy of each CSV that differs from the last one kept
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / f"{stamp()}.csv").write_bytes(body)
            state["csv_sha256"] = digest
    write_json(state_path, state)
    recs = records(state, at)
    comps = state.get("complaints") or {}
    statuses: dict[str, int] = {}
    for r in recs:
        s = r["raw"].get("status") or "none"
        statuses[s] = statuses.get(s, 0) + 1
    off_now = pages_switched_off(state, setting)            # after this run's pages: a challenge in it holds already
    left_now = (pages or {}).get("left", len(pages_due(state, at)))
    meta = {"registry_ids": [SOURCE_ID], "url": REPORT_URL, "read_url": page_url(mode) if mode else None,
            "mode": mode, "list_read": list_due,
            "concern": CONCERN, "search": CONTROL, "scope": {"quote": HELP_QUOTE, "url": REPORT_URL}, "limits": LIMITS,
            "last_whole_at": state.get("last_whole_at"), "last_list_read_at": state.get("last_read_at"),
            "whole_every_days": WHOLE_EVERY_DAYS, "rows_counted": total,
            "left_out": left_out, "new_complaints": added, "complaints_saved": len(comps),
            "records": len(recs), "complaints": len(recs), "agency_records": 0,
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "by_year_received": _years(recs), "by_status": dict(sorted(statuses.items())),
            "requests": counter.made, "run_limit_s": RUN_WALL_S, "every_hours": EVERY_HOURS,
            "time_reading": "Received, a date only, in the county's zone (America/New_York in East Tennessee, "
                            "America/Chicago elsewhere)",
            "errors": errors[:20],
            "pages": {**(pages or {"asked": 0, "read": 0}), "saved": sum(1 for c in comps.values() if c.get("page")),
                      "failing": sum(1 for c in comps.values() if c.get("page_failure")),
                      "wait_until": state.get("pages_wait_until"), "wait_reason": state.get("pages_wait_reason"),
                      "per_run": per_run, "off": off_now, "on_from": setting["on_from"],
                      "last_switch_off": state.get("pages_off"), "every_s": PAGE_EVERY_S,
                      "bytes_per_run": PAGE_BYTES_RUN,
                      "wall_s": PAGES_WALL_S, "timeout_s": list(PAGE_TIMEOUT)},
            "barriers": pages_barrier(per_run, off_now, not_yet, pages_outstanding(state)),
            "cadence": ("once a day: the report page and its CSV, the concern's complaints of the last three months, "
                        "and every complaint under the concern in the first run and once a week"
                        + ("; each complaint's page once, and again when its status changes"
                           if per_run > 0 and not off_now and not not_yet else ""))}
    route = None
    for r in routes:
        route = _higher(route, r)
    if route and route != "direct":
        meta["fetch_route"] = route
    if pages_only:
        # the page step keeps the list read's health as that read wrote it (ok, error, last_ok_at, the failed-read
        # count): it writes the records with their pages and the pages' meta, and nothing of the feed's health
        prev = read_json(out, {}) or {}
        if prev:
            write_json(out, {**prev, "meta": {**(prev.get("meta") or {}), "pages": meta["pages"],
                                              "barriers": meta["barriers"]},
                             "count": len(recs), "records": recs})
    elif errors and comps:
        # the saved complaints are the records (a lost events file is written again from them); health stays false
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    p = pages or {}
    said = (f"{mode} read, {total if total is not None else 'no'} rows counted" if list_due else
            f"list read at {state.get('last_read_at')}")
    # the pages' status and counts only (module docstring, Complaint pages): never a page's value
    until = state.get("pages_wait_until") if _later_than(state.get("pages_wait_until"), at) else None
    off = off_now
    stop = [f"stopped: {p['stopped']}"] if p.get("stopped") else []
    stop += [pages_word(per_run, off, not_yet)] if per_run <= 0 or off or not_yet else \
        [f"none asked until {until}"] if until else []
    left = left_now
    if per_run > 0 and not off and not not_yet and left:   # the time to every page at this pace, for the log's reader
        per_day = per_run * 24 / PAGE_GAP_H
        stop += [f"about {math.ceil(left / per_day)} days to the end at {per_run} every {PAGE_GAP_H:g} hours"]
    print(f"{SOURCE_ID}: {said}, {len(recs)} complaints ({added} new, {len(meta['no_longer_listed'])} no longer "
          f"listed); pages, one every {PAGE_EVERY_S:g} s and at most {per_run} a run: {p.get('read', 0)} read, "
          f"{sum((p.get('failed') or {}).values())} failed, {p.get('left', len(pages_due(state, at)))} due"
          + (f" ({'; '.join(stop)})" if stop else "") + f"; {counter.made} requests"
          + (f"; failed: {errors[0]}" if errors else ""))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
