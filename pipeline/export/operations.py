"""out/operations/<st>.json and out/operations/index.json: the feeding operations the state agencies list, for the
states named in data/rules.json `operations.live_states` (none while that list is empty: then nothing is written and
an earlier out/operations/ folder is removed).

Input: the weekly readers' state (data/build/operations/, pipeline/operations/base.py), read and never changed here.
A source contributes its last good read only when that read is whole: its index entry, its file and the index's
summary agree and every record passes the record check (operations/schema.py). A source whose state is missing or
unreadable, or whose records fail the check, contributes nothing and is named in its state's `sources` with the
failure word state_missing, state_unreadable or record_check. A list is written whole or not at all, and the export
never stops because a list could not be read. Only fixed words and pipeline times are copied from the readers' index
(a failure kind outside operations.base.FAILURE_KINDS is "unknown"; a source id must have a registry file). A saved
read whose version is below its source's MIN_SAVED_VERSION (made by an older reader that printed something untrue) is
a read that is missing (state_missing), and the log line names the source.

Whose records a state's file carries is decided by the state's row of data/operation-sources.json alone: the sources
its `sources` names, and only those. A reader of a state's own list whose source the row does not name is read each
week and its records are written nowhere (a list read before its state changes over to it). A national source (a
reader whose STATE is NATIONAL, "US": EPA's permit file) holds records of many states, each with its own `state`. It
is read once and split by each record's state, and a state's file carries its records exactly where that state's row
names it; in every other state its records are never written. A row names both a source of the state's own and the
national one only where that source's registry file says beside_epa: true (tests/test_operation_sources.py refuses
any other such row), so an operation is never shown twice. A state's sources are in that order: the national ones,
then the state's own.

A list beside EPA's permit file. A list whose registry file says beside_epa: true, in a state whose row names it and
EPA's file, is exported without every record of its own that carries a federal permit number (link_ids.npdes_permit,
operations/us_epa_icis_cafo.py permit_numbers) that is the number of one of EPA's records of the same state as EPA's
saved read holds them; the list's records are compared as their own saved read holds them, and the removal requests
are applied to the records that remain (so a request that removes EPA's record, or the list's record's ids, never
brings the list's record of the same number into view): EPA's record is the one kept. A record with no federal permit number is kept,
and so is every record when EPA's file has no read to export. EPA's unpermitted facility records hold their number
under a link id of their own (operations/us_epa_icis_cafo.py UNPERMITTED_ID), never under npdes_permit, so a list's
record that carries such a number as its federal permit number is kept beside EPA's record (counted under
BESIDE_UNPERMITTED): the comparison reads npdes_permit alone. Nothing else of the list or of EPA's records changes,
and the counts are counted from the records that remain like every count. The log line counts each of the list's
records of its saved read per state under one fixed word (BESIDE_CASES), as it counts EPA's facility points. A list
whose saved read holds at least one record and every one of them is left out so (EPA's file has a read to export) is
marked on its source line, all_in_epa_file true: a flag, never a count, so the site can say the list gives the state
no listing of its own.

EPA's facility points. A list whose source file says points_from_epa: true gives no point of its own but carries
federal permit numbers (link_ids.npdes_permit). Before the removal requests are applied, each of its records that has
no point of its own and exactly one such number, for which EPA's saved points file (operations/base.py POINTS,
data/build/operations/us-epa-icis-cafo.points.json) holds a point inside the record's state's box (schema.STATE_BOX),
is exported with that point: point_basis epa_facility, point_words null, no point method. A record with a point of
its own is never changed. Every other case leaves the record without a point: no number, two or more numbers, a
number the file does not answer, a number EPA gives no point for, a point outside the box, a point neither inside
the county the record names (county_as_written, matched by name in the state's county file under data/reference)
nor within 500 m of its outline, a county name the file does not hold once, a record that names no county, a state
with no county file, and a points file that is
missing, unreadable, older than EPA's MIN_SAVED_VERSION or not of EPA's accepted read (the points file is used only
when EPA's saved read is one this export would export and the file's read_at and version are that read's own:
load_epa_points); the log line counts each case per state (counts and fixed words only: POINT_CASES). The saved read is never changed; the drawn rule is the same for such a record as for any.

Removal requests (export/removals.py) are applied to each source's records, and to each source line, before anything
is counted or derived; then the counts are set from the records that remain (export/operation_counts.py
recount_operations) and checked (check_operation_counts), and every payload is checked against the published shape
(check_operations_shape) before it is written, whether or not any request exists. No count from before the requests
is published: a source line carries times only.

Staging. The files are written in a folder made by tempfile in the system's temporary directory (never under out/ or
data/build/, whose state is packed and saved: a staging path inside either is refused with SWAP_FAILURE), checked
there against the published shape, then out/operations/ is removed and the checked files are put in its place (moved
where the file system allows, else copied), read back through the same check, and the temporary folder is removed.
A run that stops at a point leaves:
  - while writing or checking the staged files: the old out/operations/ untouched (this run's export fails, so
    nothing is published);
  - after removing out/operations/: none, or a partial one while placing; the placed files are checked against the
    staged list and the shape in the same run, which fails on any difference (and removes what it placed), and the
    next run's start removes out/operations/ before it places anything;
  - the temporary folder is always removed when the process lives to finish its step; a folder left by a killed
    process sits in the system's temporary directory, outside everything the site, the release and the build state
    carry. The old staging folder data/build/operations-export and hidden .operations* entries under out/ (earlier
    versions of this export) are removed at every start.

out/operations/<st>.json  {state, sources, count, operations}
  operations  the readers' records as they are, sorted by operation_id, each with two fields added by fixed rule:
              drawn        true when the record has a point (lat and lon) not marked outside its state's box
                           (point_outside_box: listed and downloadable with its point and the mark, never drawn,
                           since a point outside the state's extent is not where the operation is), its source is
                           mapped, and norm.status is
                           in_force, or not_stated on a source whose registry file says lists_only_current: true (a
                           list of current permits alone) or gives_no_status: true (a list with no status column
                           whose agency does not say it holds current permits only: every record's status is not
                           stated, and the source line says so), or not_stated on EPA's unpermitted facility record
                           (the reader's mark, operations/us_epa_icis_cafo.py unpermitted: it holds no permit, so "in
                           force" does not apply, and it is drawn like a listing whose list gives it no status)
                           (operation_counts.is_drawn). A registry file that
                           sets both keys stops the export, naming the source id (BOTH_FLAGS); so does a source whose
                           file says gives_no_status: true while one of its records gives a status as written, of
                           its own or on any of its permits (NO_STATUS_GIVEN). A record whose norm carries a term of
                           ours (operations/schema.py NORM_TERM_KEYS: the Kansas Register) is drawn only while that
                           term runs on the export's own day (term_basis "notice" and term_end after that day):
                           otherwise it is listed with its last notice date and marked outside_term true (below).
              outside_term only on a record whose norm carries a term: true when the term does not run on the export's
                           day (past its term_end, a proposed termination, or no notice that issues or reissues the
                           permit); never drawn (operation_counts.is_drawn); absent while the term runs.
              detail_cell  the half-open 0.5 degree cell holding the point rounded to 5 decimals, named by its signed
                           south-west corner ("n42.5_w096.5": latitude two digits, longitude three, one decimal
                           each); null with no point. A point outside its state's box keeps its own cell.
                           And a third, by the agencies' numbers (export/operation_links.py):
              releases     the event ids of the farm waste records tied to the listing because both agencies'
                           records carry the same number (the record's source declares the number in its source file,
                           operation_tie; a record ties only to a listing of its own state, and only when its number
                           names exactly one listing), the newest record first by its start (else its report,
                           publication or sample time), then by event id; [] when none. Each id is a farm waste record
                           the export wrote (operation_counts.check_operations_shape with farm_ids). A tie a removal
                           request touched on either side is not made. The record carries the tie as listed_operation
                           (export/build.py, events/<f>.json).
  sources     per source of the state: source_id; agency and title as the source's registry file
              (data/sources/<source_id>.yaml attribution and name) gives them; gives_no_status, true when the
              registry file says gives_no_status: true, else false; listed_as, the agency's own term for
              an entry of its list as the registry file gives it (lower case, singular, no article: "animal feeding
              operation", "confined animal facility"; null when the file gives none; any other form stops the
              export, naming the source id: LISTED_AS, LISTED_AS_NEVER); note, one sentence of ours on what the list
              holds, from the registry file (absent when the file gives none; its form: note(), else the export stops
              naming the source id); key_label, the agency's own word for the number the list's records are keyed by
              as the registry file gives it ("Registration"; null when the file gives none; any other form stops the
              export, naming the source id: KEY_LABEL); data_date
              (the list's own date where the registry file declares one, in the form the file states it, as the
              source gives it: a year "2017", a month "2017-06" or a day "2017-06-30"; any other form stops the
              export, naming the source id: data_date); data_date_of, what that date is: "list", the list's own date
              (the default), or "newest_entry", the newest entry's date among the rows read, where the registry
              file says so (null with no data_date; another word, or the key without a data_date, stops the export:
              DATA_DATE_OF); all_in_epa_file (true for a list beside EPA's permit file whose every record EPA's file
              lists too, above; else false); source_updated (the source's own update time as the reader
              read it); read_at (the last whole read, whose records are listed) and last_good {read_at}; probed_at
              (the last time the change probe found the list unchanged); held {read_at} or null; failure {at, kind}
              or null (the latest run's, or the export's own word); mapped (false when the whole source is listed
              and not drawn) and mapped_reason: stale (the last day of the period the list's own date states is more
              than three years before the export: a list dated 2017 is stale once Dec. 31, 2017, is more than three
              years past), unread_90_days (neither a whole read nor an unchanged probe in the 90 days before the
              export) or not_available (no records could be read); null when mapped; count_outside_term (only on
              a source whose records carry a term of ours: how many of its records are marked outside_term, counted
              from the records that remain, operation_counts.recount_operations).
out/operations/index.json  {ST: {count_drawn, count_listed, count_not_in_force, count_epa_unpermitted, sources, box,
                           detail_version}}
  count_epa_unpermitted  the state's listings that are EPA's records of an operation without a federal discharge permit
                  (operation_counts.epa_unpermitted), drawn or not: 0 where there are none
  box             [west, south, east, north] of the state's drawn points (a point outside the state's box is never
                  drawn), null when none is drawn
  detail_version  a short hash of everything a popup prints: the state's operations (their releases included) and its
                  source lines, and each tied farm waste record's times, time precision and kind (agency record or
                  complaint): it changes when a listing's ties change or a tied record's start or kind changes

The export runs in two halves: prepare() builds every payload with the requests applied (before the event files are
written), the farm waste records are tied to the listings as each record's file is written (export/build.py,
export/operation_links.py), and finish() writes the files with their releases. export() is both halves with no tie.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import re
import shutil
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from build.removal_inputs import filtered
from common import BUILD_DIR, DATA_DIR, OUT_DIR
from export.operation_counts import (check_operation_counts, check_operations_shape, data_date_end, is_drawn,
                                     outside_term_count, recount_operations)
from operations import counties as COUNTIES

STATE_DIR = BUILD_DIR / "operations"
LEGACY_STAGING = "operations-export"           # under data/build: earlier versions staged here; removed at start
STALE_YEARS = 3
UNREAD_DAYS = 90
FAILURES = ("state_missing", "state_unreadable", "record_check")
UNKNOWN = "unknown"                             # a failure word the readers never write
MAPPED_REASONS = ("stale", "unread_90_days", "not_available")
VERSION_LENGTH = 12
SWAP_FAILURE = "operations files could not be replaced whole"
TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
# the forms the readers write a time in: the pipeline's UTC time (read_at, probed_at, failure times, ArcGIS edit dates),
# a UTC time with its fraction of a second (California's CKAN last_modified, whole, with its zone), a zone-less time
# (a read kept from before California's reader wrote the zone) and a calendar date
TIME_FORMS = ((re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"), "%Y-%m-%dT%H:%M:%SZ"),
              (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{1,6}Z"), "%Y-%m-%dT%H:%M:%S.%fZ"),
              (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{1,6}"), "%Y-%m-%dT%H:%M:%S.%f"),
              (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"), "%Y-%m-%dT%H:%M:%S"),
              (re.compile(r"\d{4}-\d{2}-\d{2}"), "%Y-%m-%d"))
SOURCE_ID = re.compile(r"[a-z]{2}-[a-z0-9-]+")
NATIONAL = "US"                                 # the STATE of a reader whose records are of many states
# a state's row of data/operation-sources.json that names a source of another state, or an id that is no source id,
# stops the export
FOREIGN_SOURCE = "the row names a source of another state or no source id:"
# a registry file's listed_as: lower-case words (letters only), single-spaced, with no article first
LISTED_AS = re.compile(r"(?!(?:a|an|the)(?: |$))[a-z]+(?: [a-z]+)*")
# words a listing never carries: a list's entry is named by the agency's own term, never by a charge or a verdict
# The lowest version of a source's reader whose saved read may be exported, by source id (the saved document's
# `version`, operations/base.py). A saved read made by an older reader that printed something untrue is treated as a
# read that is missing: its state's file forms without that source's records, and the log line names the source.
#   mo-dnr-afo 2: version 1 wrote a permit kind with "NPDES" on Missouri's state (non-NPDES) permits.
#   us-epa-icis-cafo 3: versions 1 and 2 read permits whose type is not an NPDES permit (a state-issued permit, an
#     unpermitted facility) as operations, which the site describes as holding a federal discharge permit.
#   id-isda-feedlots 2: version 1 kept the layer's address column (FACILITY_A), which the layer does not define and
#     which on many rows is not the feedlot's place, as each feedlot's address, and took it into the key's hash.
#   id-isda-dairies 2: version 1 took the layer's GEOSRC as the point's method; ut-ugrc-updes-cafo 2: version 1 took
#     the layer's text coordinates (three without their minus sign) and its LOCATION column.
MIN_SAVED_VERSION = {"mo-dnr-afo": 2, "us-epa-icis-cafo": 3, "id-isda-feedlots": 2, "id-isda-dairies": 2,
                     "ut-ugrc-updes-cafo": 2}
OLDER_READ = "saved read older than the reader, not exported"
# EPA's facility points for the lists that give none (operations/base.py POINTS; the module docstring's "EPA's
# facility points"): the saved file, and the fixed words the log counts each record under
EPA_SOURCE = "us-epa-icis-cafo"
EPA_POINTS_SOURCE = EPA_SOURCE
POINT_GIVEN = "given EPA's facility point"
POINT_CASES = ("given EPA's facility point", "no permit number", "two or more permit numbers",
               "permit number not looked up", "no point in EPA's file", "EPA's point outside the state's box",
               "own point not a coordinate", "points file missing", "points file unreadable",
               "points file older than the reader", "points file not of EPA's accepted read",
               "EPA's point outside the county the list names", "county name not found",
               "no county outlines for the state", "the list names no county",
               "the named county's outline is not usable")
POINTS_NOT_OF_READ = "points file not of EPA's accepted read"
# a list shown beside EPA's permit file (the module docstring's "A list beside EPA's permit file"): the fixed words the
# log counts each of its records under, per state
BESIDE_DROPPED = "listed in EPA's file too"
BESIDE_UNPERMITTED = "number of an unpermitted facility record in EPA's file"
BESIDE_CASES = ("listed in EPA's file too", "not in EPA's file", "no federal permit number", "EPA's file not read",
                "number of an unpermitted facility record in EPA's file")
# EPA's point must lie in the county the list names (or within COUNTY_PAD_M of its outline): the county outlines are
# the state's county file, COUNTY_DIR/<st>-counties.json (Census TIGERweb, read by build.status.county_outlines); a
# state with no such file gives no EPA point at all
# (the rule, its words and its helpers are operations/counties.py's, shared with the readers that take an agency's
# own point: only the word for a point outside the county names EPA's point here)
COUNTY_DIR = COUNTIES.COUNTY_DIR
COUNTY_PAD_M = COUNTIES.COUNTY_PAD_M
OUTSIDE_COUNTY = "EPA's point outside the county the list names"
COUNTY_NOT_FOUND = COUNTIES.COUNTY_NOT_FOUND
NO_COUNTY_FILE = COUNTIES.NO_COUNTY_FILE
NO_COUNTY_NAMED = COUNTIES.NO_COUNTY_NAMED
NO_USABLE_OUTLINE = COUNTIES.NO_USABLE_OUTLINE
# a source file's note: one sentence of ours on what the list holds (NOTE_MAX characters at most, a closing full stop,
# no markup, never the site's own words for a listing)
NOTE_MAX = 220
NOTE_MARKUP = re.compile(r"[<>*_`#|\[\]{}\\]|https?:|\s{2}")
NOTE_NEVER = "(not a report of a release)"
# a control character inside a note: C0 (a tab, a carriage return, a line feed, U+0000, U+001B ...), DEL, C1, and the
# line and paragraph separators
NOTE_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]")
# the abbreviations a sentence may carry before its end (AP months; "U.S.")
NOTE_ABBREVIATIONS = re.compile(r"\b(?:Jan|Feb|Aug|Sept|Oct|Nov|Dec)\. |\bU\.S\. ")
LISTED_AS_NEVER = frozenset({"discharger", "polluter", "polluting", "pollution", "violation", "violator", "release",
                             "spill", "illegal", "unpermitted", "safe", "clean", "contaminated", "uncontaminated"})
# what a source file's data_date is: the list's own date (the default), or the date of the newest entry among the rows
# read, where the list states no date of its own (Utah's coverages: the newest issue or effective date)
DATA_DATE_OF = ("list", "newest_entry")
DATA_DATE_OF_FORM = "the source file's data_date_of is not one of its words, or it is given without a data_date"
# a source file's key_label: the agency's own word for the number its records are keyed by, printed before the key
# in a popup whose record holds no permit line ("Registration" for Alabama's registrations): one to four words of
# letters, each starting with a capital letter, 40 characters at most, never a word of LISTED_AS_NEVER
KEY_LABEL = re.compile(r"[A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*){0,3}")
KEY_LABEL_MAX = 40
KEY_LABEL_FORM = "the source file's key_label is not in its form"


def live_states(rules: dict | None) -> list[str]:
    """data/rules.json operations.live_states as upper-case postal codes; anything malformed is no state."""
    ops = (rules or {}).get("operations")
    states = ops.get("live_states") if isinstance(ops, dict) else None
    if not isinstance(states, list):
        return []
    return sorted({s.upper() for s in states if isinstance(s, str) and len(s) == 2 and s.isalpha()})


def cell(lat, lon) -> str | None:
    """The 0.5 degree cell holding the point: [corner, corner + 0.5) on each axis, named by its signed south-west
    corner. None without a point."""
    if not (_number(lat) and _number(lon)):
        return None
    # from the point as the site's files carry it (5 decimals), so the export and the site name the same cell
    k_lat, k_lon = math.floor(round(lat, 5) * 2), math.floor(round(lon, 5) * 2)
    return (f"{'s' if k_lat < 0 else 'n'}{abs(k_lat) / 2:04.1f}"
            f"_{'w' if k_lon < 0 else 'e'}{abs(k_lon) / 2:05.1f}")


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def published_time(v) -> str | None:
    """A time as published: the value itself when it is a real date or date and time in one of TIME_FORMS, else
    None (free text, an impossible date such as 30 February, or anything not a string is never published)."""
    if not isinstance(v, str):
        return None
    for rx, fmt in TIME_FORMS:
        if rx.fullmatch(v):
            try:
                datetime.strptime(v, fmt)
            except ValueError:
                return None
            return v
    return None


def _stamp(v) -> str | None:
    """A UTC time the pipeline wrote ("2026-12-22T07:41:00Z") that is a real date and time, or None."""
    return v if isinstance(v, str) and TIME.fullmatch(v) and published_time(v) else None


def _time(v) -> datetime | None:
    s = _stamp(v)
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) if s else None


DATA_DATE_FORM = "the source file's data_date is not a year, a month or a day"


def data_date(reg: dict, sid: str) -> tuple[str | None, date | None]:
    """(the registry file's data_date as it states it, the last day of the period it states), (None, None) when the
    file gives none. The date is a year ("2017": Dec. 31, 2017), a month ("2017-06": June 30, 2017) or a day
    ("2017-06-30"), as the source gives it; any other value (not text, another form, a month or day that does not
    exist) stops the export: the message names the source id, never the value."""
    v = reg.get("data_date")
    if v is None:
        return None, None
    end = data_date_end(v)
    if end is None:
        raise ValueError(f"{sid}: {DATA_DATE_FORM}")
    return v, end


def data_date_of(reg: dict, sid: str) -> str | None:
    """What the registry file's data_date is (DATA_DATE_OF): "list", the list's own date (the default), or
    "newest_entry", the date of the newest entry among the rows read where the list states no date of its own; None
    when the file gives no data_date. A word outside DATA_DATE_OF, or data_date_of without a data_date, stops the
    export: the message names the source id, never the value."""
    v = reg.get("data_date_of")
    if reg.get("data_date") is None:
        if v is not None:
            raise ValueError(f"{sid}: {DATA_DATE_OF_FORM}")
        return None
    if v is None:
        return DATA_DATE_OF[0]
    if v not in DATA_DATE_OF:
        raise ValueError(f"{sid}: {DATA_DATE_OF_FORM}")
    return v


def key_label(reg: dict, sid: str) -> str | None:
    """The registry file's key_label (KEY_LABEL: the agency's own word for the number the list's records are keyed
    by); None when the file gives none. Any other form, or a word of LISTED_AS_NEVER, stops the export: the message
    names the source id, never the value."""
    v = reg.get("key_label")
    if v is None:
        return None
    if not (isinstance(v, str) and len(v) <= KEY_LABEL_MAX and KEY_LABEL.fullmatch(v)
            and not LISTED_AS_NEVER.intersection(v.lower().split(" "))):
        raise ValueError(f"{sid}: {KEY_LABEL_FORM}")
    return v


def _years_before(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:                       # 29 February
        return d.replace(year=d.year - years, day=28)


def failure_word(v) -> str | None:
    """A failure kind copied from the readers' index: one of their fixed words (operations.base.FAILURE_KINDS) or
    this export's own; anything else is UNKNOWN."""
    from operations import base
    if v is None:
        return None
    return v if isinstance(v, str) and (v in base.FAILURE_KINDS or v in FAILURES) else UNKNOWN


# ------------------------------------------------------------------ the readers' state, read only

def known_sources(index: dict | None, registry_ids=None) -> dict[str, str]:
    """{source_id: state} of every reader (operations.base.READERS), and of a source the state index names when its id
    has the form of a source id, its registry file exists and its state is a postal code. A record reader's source
    (operations.base.RECORD_SOURCES: inspection and enforcement records, export/operation_records.py) is never a list,
    whatever its state."""
    from operations import base
    out = {}
    for name in base.READERS:
        mod = importlib.import_module(f"operations.{name}")
        out[mod.SOURCE_ID] = mod.STATE
    for sid, e in (index or {}).items():
        if sid in out or sid in base.RECORD_SOURCES or not isinstance(sid, str) or not SOURCE_ID.fullmatch(sid) \
                or not isinstance(e, dict):
            continue
        st = e.get("state")
        known = sid in registry_ids if registry_ids is not None else (DATA_DIR / "sources" / f"{sid}.yaml").is_file()
        if known and isinstance(st, str) and len(st) == 2 and st.isalpha() and st.isupper():
            out[sid] = st
    return out


def _read_json(path: Path):
    try:
        return json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return ...


def saved_too_old(sid: str, doc) -> bool:
    """True when the saved read's version is below MIN_SAVED_VERSION for its source (a version that is not a whole
    number counts as below it)."""
    least = MIN_SAVED_VERSION.get(sid)
    if least is None:
        return False
    v = doc.get("version") if isinstance(doc, dict) else None
    return not (isinstance(v, int) and not isinstance(v, bool) and v >= least)


def read_source(state_dir: Path, sid: str, entry, older: set | None = None) -> tuple[list | None, str | None]:
    """(records, None) for a whole last good read, or (None, failure word). Whatever a record holds, its source is
    left out whole (record_check), never the export stopped and never part of a list kept. A saved read older than
    MIN_SAVED_VERSION is a read that is missing (state_missing), and its source id is added to `older`."""
    from operations import base
    if not isinstance(entry, dict) or not isinstance(entry.get("last_good"), dict):
        return None, "state_missing"
    path = Path(state_dir) / f"{sid}.json"
    if not path.is_file():
        return None, "state_missing"
    doc = _read_json(path)
    if doc is not ... and saved_too_old(sid, doc):
        if older is not None:
            older.add(sid)
        return None, "state_missing"
    try:
        if (doc is ... or not isinstance(doc, dict) or not base.doc_keys_ok(doc) or doc.get("source_id") != sid
                or not isinstance(doc.get("operations"), list) or doc.get("count") != len(doc["operations"])
                or set(entry["last_good"]) != set(base.SUMMARY_KEYS)
                or any(entry["last_good"][k] != doc.get(k) for k in base.SUMMARY_KEYS)):
            return None, "state_unreadable"
    except Exception:
        return None, "state_unreadable"
    try:
        records = base.check_records(doc["operations"])
        if any(r["source_id"] != sid for r in records):
            return None, "record_check"
    except Exception:
        return None, "record_check"
    return records, None


def load_state(state_dir: Path = STATE_DIR, states=None, registry_ids=None, national=frozenset(),
               older: set | None = None) -> tuple[dict, dict]:
    """(index, {source_id: (records or None, failure word or None)}) for every known source of the given states (all
    states when None) and for the national sources named in `national`; a source of another state is never read.
    `older` collects the sources whose saved read is older than MIN_SAVED_VERSION (read_source)."""
    raw = _read_json(Path(state_dir) / "index.json") if (Path(state_dir) / "index.json").is_file() else None
    index = raw if isinstance(raw, dict) else {}
    out = {}
    for sid, st in known_sources(index, registry_ids).items():
        if states is not None and st not in states and not (st == NATIONAL and sid in national):
            continue
        if raw is ...:
            out[sid] = (None, "state_unreadable")
        else:
            out[sid] = read_source(state_dir, sid, index.get(sid), older)
    return index, out


# ------------------------------------------------------------------ sources

def registry_row(sid: str, registry: dict | None) -> dict:
    if registry is not None:
        row = registry.get(sid)
        return row if isinstance(row, dict) else {}
    try:
        import yaml
        row = yaml.safe_load((DATA_DIR / "sources" / f"{sid}.yaml").read_text(encoding="utf-8"))
    except Exception:                        # unreadable or malformed: the source is still listed, unnamed
        return {}
    return filtered(row) if isinstance(row, dict) else {}


def _text(v) -> str | None:
    return v.strip() or None if isinstance(v, str) else None


def listed_as(reg: dict, sid: str) -> str | None:
    """The registry file's listed_as; None when the file gives none. A value outside the form of LISTED_AS, or with a
    word of LISTED_AS_NEVER, stops the export: the message names the source id, never the value."""
    v = reg.get("listed_as")
    if v is None:
        return None
    if not (isinstance(v, str) and LISTED_AS.fullmatch(v) and not LISTED_AS_NEVER.intersection(v.split(" "))):
        raise ValueError(f"{sid}: the source file's listed_as is not in its form")
    return v


def lists_only_current(reg: dict) -> bool:
    """True only when the source's registry file says lists_only_current: true (a list of current permits alone, so
    an operation with no status is current)."""
    return reg.get("lists_only_current") is True


def gives_no_status(reg: dict) -> bool:
    """True only when the source's registry file says gives_no_status: true (the list has no status column and the
    agency does not say it holds current permits only, so an operation with no status is drawn and the site says the
    list gives no status)."""
    return reg.get("gives_no_status") is True


def note(reg: dict, sid: str) -> str | None:
    """The source file's note: one sentence of ours on what the list holds; None when the file gives none. A note that
    is not text, is blank or padded, is longer than NOTE_MAX, does not end with a full stop, holds more than one
    sentence, carries markup, a web address or a control character (NOTE_CONTROL: a line break, a tab, any C0 or C1
    control, a line or paragraph separator), or carries the site's own words for a listing stops the export: the
    message names the source id, never the value."""
    v = reg.get("note")
    if v is None:
        return None
    bad = ValueError(f"{sid}: the source file's note is not in its form")
    if not isinstance(v, str) or not v or v != v.strip() or len(v) > NOTE_MAX or not v.endswith("."):
        raise bad
    if NOTE_MARKUP.search(v) or NOTE_NEVER in v.lower() or NOTE_CONTROL.search(v):
        raise bad
    if ". " in NOTE_ABBREVIATIONS.sub("", v) or "? " in v or "! " in v:
        raise bad
    return v


def points_from_epa(reg: dict) -> bool:
    """True only when the source's registry file says points_from_epa: true (a list that gives no point of its own,
    whose records are given EPA's facility point for their permit number)."""
    return reg.get("points_from_epa") is True


def beside_epa(reg: dict) -> bool:
    """True only when the source's registry file says beside_epa: true (a list of the state's own shown beside EPA's
    permit file, without the records EPA's file lists too)."""
    return reg.get("beside_epa") is True


def beside_epa_records(records: list, epa_numbers: set | None, tally: dict,
                       unpermitted_numbers=frozenset()) -> list:
    """The records of a list shown beside EPA's permit file, without each one that carries a federal permit number
    that is in epa_numbers (the permit numbers of EPA's records of the same state, None when EPA's file has no read
    to export). Called on the list's saved read, before the removal requests (build), so a request that removes a
    record's ids never brings it into view beside EPA's record. tally counts each record under one fixed word
    (BESIDE_CASES). unpermitted_numbers: the numbers of EPA's unpermitted facility records of the state, which are no
    permit numbers (epa_numbers never holds them): a record that carries one is kept, counted under
    BESIDE_UNPERMITTED."""
    from operations.us_epa_icis_cafo import permit_numbers

    def count(case):
        tally[case] = tally.get(case, 0) + 1
    out = []
    for r in records:
        nums = permit_numbers(r)
        if epa_numbers is None:
            count("EPA's file not read")
        elif not nums:
            count("no federal permit number")
        elif epa_numbers.intersection(nums):
            count(BESIDE_DROPPED)
            continue
        elif unpermitted_numbers and set(unpermitted_numbers).intersection(nums):
            count(BESIDE_UNPERMITTED)
        else:
            count("not in EPA's file")
        out.append(r)
    return out


def load_epa_points(state_dir: Path, index: dict | None = None,
                    loaded: dict | None = None) -> tuple[dict | None, str | None]:
    """(EPA's saved points {permit number: [lat, lon] or None}, None), or (None, the case word) when the file is
    missing, unreadable (not whole JSON, or not in its shape: operations.base.points_doc_ok) or older than EPA's
    MIN_SAVED_VERSION, or when it is not of EPA's accepted read: EPA's saved read is not one this export would export
    (read_source gives no records: no index entry, no last good, a file missing, unreadable or older than
    MIN_SAVED_VERSION, a record that fails the check), or the points file's read_at and version are not that read's
    own (operations.base.points_belong). index: the readers' index (read from the state folder when None); loaded:
    load_state's result, whose EPA read is used when it holds one."""
    from operations import base
    state_dir = Path(state_dir)
    path = state_dir / base.points_name(EPA_POINTS_SOURCE)
    if not path.is_file():
        return None, "points file missing"
    doc = _read_json(path)
    if doc is ... or not base.points_doc_ok(doc, EPA_POINTS_SOURCE):
        return None, "points file unreadable"
    if saved_too_old(EPA_POINTS_SOURCE, doc):
        return None, "points file older than the reader"
    if index is None:
        raw = _read_json(state_dir / "index.json") if (state_dir / "index.json").is_file() else None
        index = raw if isinstance(raw, dict) else {}
    entry = index.get(EPA_POINTS_SOURCE) if isinstance(index, dict) else None
    got = (loaded or {}).get(EPA_POINTS_SOURCE) or read_source(state_dir, EPA_POINTS_SOURCE, entry)
    read = _read_json(state_dir / f"{EPA_POINTS_SOURCE}.json") if got[0] is not None else None
    if got[0] is None or not base.points_belong(doc, read):
        return None, POINTS_NOT_OF_READ
    return doc["points"], None


def give_epa_points(records: list, points: dict | None, why: str | None, tally: dict) -> list:
    """The records of a list whose source file says points_from_epa: true, each record that has no point of its own
    and exactly one federal permit number, for which EPA's saved points hold a point inside the record's state's box
    and in the county the record names (county_miss), as a copy with that point: point_basis epa_facility, point_words null, no point method. Every other record as it
    is. tally counts each record that has no point of its own under one fixed word (POINT_CASES)."""
    from operations.schema import STATE_BOX, OperationError, check_operation, in_box
    from operations.us_epa_icis_cafo import permit_numbers

    def count(case):
        tally[case] = tally.get(case, 0) + 1
    counties: dict = {}
    out = []
    for r in records:
        if not isinstance(r, dict) or r.get("lat") is not None or r.get("lon") is not None:
            out.append(r)                       # a point of its own is never replaced
            continue
        if r.get("point_not_a_coordinate"):
            count("own point not a coordinate")
            out.append(r)
            continue
        if why:
            count(why)
            out.append(r)
            continue
        nums = permit_numbers(r)
        pair = points.get(nums[0]) if len(nums) == 1 else None
        if not nums:
            count("no permit number")
        elif len(nums) > 1:
            count("two or more permit numbers")
        elif nums[0] not in points:
            count("permit number not looked up")
        elif pair is None:
            count("no point in EPA's file")
        elif r.get("state") not in STATE_BOX or not in_box(r["state"], pair[0], pair[1]):
            count("EPA's point outside the state's box")
        elif (miss := county_miss(r, pair, counties)) is not None:
            count(miss)
        else:
            given = {**r, "lat": pair[0], "lon": pair[1], "point_basis": "epa_facility", "point_words": None}
            given.pop("point_method_as_written", None)
            given.pop("point_outside_box", None)
            try:
                check_operation(given)
            except OperationError:
                count("no point in EPA's file")
                out.append(r)
                continue
            count(POINT_GIVEN)
            out.append(given)
            continue
        out.append(r)
    return out


def county_miss(r: dict, pair, counties: dict) -> str | None:
    """None when EPA's point may be given to the record as far as its county goes, else the fixed word it is counted
    under: the state has no county file (NO_COUNTY_FILE: no point, whatever the record names); the record names a
    county that no county of the file, or two, is (COUNTY_NOT_FOUND); the point lies neither inside that county's
    outline nor within COUNTY_PAD_M of it (OUTSIDE_COUNTY); the record names no county (null, empty, blank, or blanked
    by its reader as contact text: NO_COUNTY_NAMED); the named county's outline is invalid (build.status.county_outlines
    gives it as None: NO_USABLE_OUTLINE). The rule is operations.counties.county_miss, with this module's COUNTY_DIR.
    counties caches each state's outlines for one export."""
    return COUNTIES.county_miss(r.get("state"), r.get("county_as_written"), pair[0], pair[1], counties,
                                county_dir=COUNTY_DIR, outside=OUTSIDE_COUNTY)


BOTH_FLAGS = "the source file sets both lists_only_current and gives_no_status"
NO_STATUS_GIVEN = "the source file sets gives_no_status and a record gives a status"


def no_status_kind(reg: dict, sid: str) -> str | None:
    """"current" (lists_only_current), "no_status" (gives_no_status) or None; a registry file that sets both keys, in
    any value, stops the export: the message names the source id only."""
    if "lists_only_current" in reg and "gives_no_status" in reg:
        raise ValueError(f"{sid}: {BOTH_FLAGS}")
    return "current" if lists_only_current(reg) else "no_status" if gives_no_status(reg) else None


def check_no_status_given(records: list, sid: str) -> None:
    """A source whose registry file says gives_no_status: true holds no record with a status as written, of its own
    or on any of its permits; one that does stops the export: the message names the source id only."""
    for r in records:
        permits = r.get("permits") if isinstance(r.get("permits"), list) else []
        if r.get("status_as_written") is not None or any(
                isinstance(p, dict) and p.get("status_as_written") is not None for p in permits):
            raise ValueError(f"{sid}: {NO_STATUS_GIVEN}")


def source_entry(sid: str, entry, failure: str | None, has_records: bool, reg: dict, now: datetime,
                 all_in_epa_file: bool = False) -> dict:
    """The source's line as published: names from its registry file, times and fixed words from the readers' index.
    No count: every count published is counted from the records that remain. all_in_epa_file: the list is shown
    beside EPA's permit file and every record of its saved read is left out as one EPA's file lists too
    (beside_epa_records), so the list gives the state no listing of its own."""
    entry = entry if isinstance(entry, dict) else {}
    lg = entry.get("last_good") if isinstance(entry.get("last_good"), dict) else {}
    held = entry.get("held") if isinstance(entry.get("held"), dict) else None
    reader_failure = entry.get("failure") if isinstance(entry.get("failure"), dict) else None
    read_at = _stamp(lg.get("read_at")) if has_records else None          # the last whole read
    probed_at = _stamp(entry.get("probed_at")) if has_records else None   # the last probe that found no change
    # a time after the export's own clock is no evidence of a read
    seen = [t for t in (_time(read_at), _time(probed_at)) if t and t <= now]
    stated, last_day = data_date(reg, sid)
    reason = None
    if not has_records:
        reason = "not_available"
    elif last_day and last_day < _years_before(now.date(), STALE_YEARS):
        reason = "stale"
    elif not seen or now - max(seen) >= timedelta(days=UNREAD_DAYS):
        reason = "unread_90_days"
    if failure:
        fail = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": failure}
    elif reader_failure:
        fail = {"at": _stamp(reader_failure.get("at")), "kind": failure_word(reader_failure.get("kind"))}
    else:
        fail = None
    updated = published_time(lg.get("source_updated")) if has_records else None
    words = note(reg, sid)
    return {
        "source_id": sid,
        "agency": _text(reg.get("attribution")),
        "title": _text(reg.get("name")),
        "gives_no_status": gives_no_status(reg),
        "listed_as": listed_as(reg, sid),
        "key_label": key_label(reg, sid),
        "data_date": stated,
        "data_date_of": data_date_of(reg, sid),
        "all_in_epa_file": all_in_epa_file is True,
        "source_updated": updated,
        "read_at": read_at,
        "probed_at": probed_at,
        "last_good": {"read_at": read_at} if read_at else None,
        "held": {"read_at": _stamp(held.get("read_at"))} if held else None,
        "failure": fail,
        "mapped": reason is None,
        "mapped_reason": reason,
        **({"note": words} if words is not None else {}),
    }


# ------------------------------------------------------------------ payloads

def detail_version(operations: list, sources: list | None = None, releases: dict | None = None,
                   records: dict | None = None) -> str:
    """A short hash of everything a popup prints: the operations (their releases and record counts included) and their
    source lines (agency, title, dates); where farm waste records tie to a listing, each tied record's times and kind
    (releases: {event id: {...}}, export/operation_links.py), which the popup prints beside the record's id; and where
    inspection and enforcement records tie, each of them as written (records: {record_id: record},
    export/operation_records.py)."""
    doc = {"operations": operations, "sources": sources or []}
    if releases:
        doc["releases"] = releases
    if records:
        doc["records"] = records
    text = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:VERSION_LENGTH]


def box_of(operations: list) -> list | None:
    pts = [(o["lon"], o["lat"]) for o in operations if o.get("drawn") and not o.get("point_outside_box")]
    if not pts:
        return None
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]


def named_sources(st: str, rows: dict | None) -> set[str]:
    """The source ids a state's row of data/operation-sources.json names in `sources` (none without a row)."""
    row = (rows or {}).get(st)
    named = row.get("sources") if isinstance(row, dict) and isinstance(row.get("sources"), list) else []
    return {s for s in named if isinstance(s, str)}


def own_sources_of(st: str, sources_of: dict[str, str], rows: dict | None, registry: dict | None = None) -> list[str]:
    """The sources of the state's own lists whose records its file carries: those its row names, and only those. A
    reader whose source the row does not name is read each week and its records are exported nowhere. A source the
    row names that is neither a reader's nor in the readers' index is listed too, as a read that is missing
    (state_missing: no records), never left out in silence; one that is another state's (a reader's STATE, an index
    entry's state, or its registry file's one `states` value) stops the export, naming the state and the source id
    (FOREIGN_SOURCE)."""
    out = []
    for s in sorted(named_sources(st, rows)):
        home = sources_of.get(s)
        if home is None and not SOURCE_ID.fullmatch(s):
            raise ValueError(f"{st}: {FOREIGN_SOURCE} {s[:40]!r}")
        if home is None:
            states = registry_row(s, registry).get("states")
            home = states[0] if isinstance(states, list) and len(states) == 1 and isinstance(states[0], str) else st
        if home == NATIONAL:
            continue
        if home != st:
            raise ValueError(f"{st}: {FOREIGN_SOURCE} {s}")
        out.append(s)
    return out


def national_sources_of(st: str, sources_of: dict[str, str], rows: dict | None) -> list[str]:
    """The national sources whose records a state's file carries: exactly those its row names (the registry holds no
    row that names both a source of the state's own and a national one, but for a source whose registry file says
    beside_epa: true: tests/test_operation_sources.py)."""
    return sorted(s for s in named_sources(st, rows) if sources_of.get(s) == NATIONAL)


def national_wanted(states, sources_of: dict[str, str], rows: dict | None) -> set[str]:
    """The national sources some live state's file carries (national_sources_of)."""
    return {sid for st in states for sid in national_sources_of(st, sources_of, rows)}


def mark_term(o: dict, day: date) -> None:
    """outside_term on a record whose norm carries a term (operations/schema.py NORM_TERM_KEYS): true unless its
    term_basis is "notice" and its term_end is after `day` (the term runs from the notice's date to term_end, no
    margin); a record with no term keys is left as it is."""
    n = o.get("norm") if isinstance(o.get("norm"), dict) else {}
    if "term_basis" not in n:
        o.pop("outside_term", None)
        return
    end = n.get("term_end")
    running = n.get("term_basis") == "notice" and isinstance(end, str) and end > day.isoformat()
    if running:
        o.pop("outside_term", None)
    else:
        o["outside_term"] = True


def build(states: list[str], loaded: dict, index: dict, registry: dict | None, now: datetime,
          sources_of: dict[str, str], rows: dict | None = None, epa_points: tuple | None = None,
          point_tally: dict | None = None, beside_tally: dict | None = None,
          changed: set | None = None, as_read: dict | None = None) -> tuple[dict, dict, set]:
    """({ST: state payload}, index payload, unmapped source ids) for the live states. rows: data/operation-sources.json
    {ST: row}, whose `sources` alone decide whose records a state's file carries (own_sources_of,
    national_sources_of), the national sources first. epa_points: what
    load_epa_points gave ((None, "points file missing") when not given); point_tally collects, per state, the count
    of each case of give_epa_points; beside_tally, per state, the count of each case of beside_epa_records; changed
    collects the operation ids whose record a removal request changed (operation_links.changed_operations: the
    record after the requests differs from its form before them); as_read collects, per state, each listing as read,
    before the requests, as (operation_id, source_key, link_ids): a farm waste record's tie is decided on the lists
    as read, so a request never makes one (export/operation_links.py). Every listing's releases is [] here
    (export/operation_links.py sets them)."""
    listed_in = left_out = 0                # listings before the requested removals, and those they left out
    payloads, out_index, unmapped, current, no_status = {}, {}, set(), set(), set()
    kept_of, read_of, all_in_of = {}, {}, {}
    from operations.base import mac_source_ids
    mac_sources = mac_source_ids()
    pts, why = epa_points if epa_points is not None else (None, "points file missing")
    for st in states:
        own = own_sources_of(st, sources_of, rows, registry)
        national = national_sources_of(st, sources_of, rows)
        ops, sources = [], []
        # the permit numbers of EPA's records of this state as EPA's saved read holds them (before the requests), for
        # a list shown beside EPA's file; None when the row names EPA's file and it has no read to export
        epa_records = loaded.get(EPA_SOURCE, (None, None))[0] if EPA_SOURCE in national else None
        epa_numbers = None if epa_records is None else {
            n for o in epa_records if isinstance(o, dict) and o.get("state") == st for n in _permit_numbers(o)}
        # and the numbers of its unpermitted facility records, which are no permit numbers (counted, never compared)
        epa_unpermitted_numbers = frozenset() if epa_records is None else frozenset(
            o["link_ids"][UNPERMITTED_LINK] for o in epa_records
            if isinstance(o, dict) and o.get("state") == st and _unpermitted(o))
        for sid in national + own:
            records, failure = loaded.get(sid, (None, "state_missing"))
            reg = registry_row(sid, registry)
            if sid not in kept_of:
                if records is not None and sid not in national and points_from_epa(reg):
                    # EPA's point first, then the requests: a request that names the record or its point removes
                    # the given point like any other
                    tally = (point_tally if point_tally is not None else {}).setdefault(st, {})
                    records = give_epa_points(records, pts, why, tally)
                if records is not None and sid not in national and EPA_SOURCE in national and beside_epa(reg):
                    # a list shown beside EPA's file: without the records EPA's file lists too, judged on both saved
                    # reads before the requests (a request that removes a record's ids never shows it twice)
                    tally = (beside_tally if beside_tally is not None else {}).setdefault(st, {})
                    whole = len(records)
                    records = beside_epa_records(records, epa_numbers, tally, epa_unpermitted_numbers)
                    # every record of the list's saved read is one EPA's file lists too: the list gives the state
                    # no listing of its own, and its source line says so (a flag, never a count)
                    all_in_of[sid] = epa_numbers is not None and whole > 0 and not records
                read_of[sid] = records          # as read: before the requests
                # requests first: nothing is counted or derived from a removed record or field
                kept = filtered(records) if records is not None else None
                kept_of[sid] = [o for o in kept or [] if isinstance(o, dict)] if kept is not None else None
                if records is not None:          # a list the filter withdrew whole (None) counts every listing
                    listed_in += len(records)
                    left_out += max(len(records) - len(kept_of[sid] or []), 0)
                if changed is not None and records is not None and kept is not records:
                    # a listing a request changed ties to no farm waste record (export/operation_links.py)
                    from export.operation_links import changed_operations
                    changed.update(changed_operations(records, kept_of[sid]))
            kept = kept_of[sid]
            if as_read is not None:
                # this state's listings of the source as read (a national source's: this state's records only)
                as_read.setdefault(st, []).extend(
                    (o.get("operation_id"), o.get("source_key"), o.get("link_ids") or {})
                    for o in read_of.get(sid) or []
                    if isinstance(o, dict) and (sid not in national or o.get("state") == st))
            if kept is not None and sid in national:
                # a national source: this state's records only, each a copy (a record's drawn mark is set per file)
                kept = [dict(o) for o in kept if o.get("state") == st]
            kind = no_status_kind(reg, sid)
            if kind == "no_status":
                check_no_status_given(kept or [], sid)
            if failure == "state_missing" and index.get(sid) is None and sid in mac_sources:
                failure = None      # a source read on the Mac's runner with nothing delivered yet: not read yet
            src = filtered(source_entry(sid, index.get(sid), failure, kept is not None, reg, now,
                                        all_in_epa_file=all_in_of.get(sid, False)))
            if not src["mapped"]:
                unmapped.add(sid)
            if kind == "current":
                current.add(sid)
            elif kind == "no_status":
                no_status.add(sid)
            sources.append(src)
            ops.extend(kept or [])
        for o in ops:
            mark_term(o, now.date())
            o["drawn"] = is_drawn(o, unmapped, current, no_status)
            o["detail_cell"] = cell(o.get("lat"), o.get("lon"))
            o["releases"] = []
        ops.sort(key=lambda o: str(o.get("operation_id")))
        payloads[st] = {"state": st, "sources": sources, "count": 0, "operations": ops}
        out_index[st] = {"count_drawn": 0, "count_listed": 0, "count_not_in_force": 0, "count_epa_unpermitted": 0,
                         "sources": sources,
                         "box": box_of(ops), "detail_version": detail_version(ops, sources)}
    recount_operations(payloads, out_index, unmapped, current, no_status)
    check_operation_counts(payloads, out_index, unmapped, current, no_status)
    from export import removal_counts           # private build state only (export/removal_counts.py); no log line
    removal_counts.record("operation_listings", listed_in, listed_in - left_out)
    return payloads, out_index, unmapped


def _permit_numbers(rec: dict) -> list[str]:
    from operations.us_epa_icis_cafo import permit_numbers
    return permit_numbers(rec)


UNPERMITTED_LINK = "unpermitted_facility"      # operations/us_epa_icis_cafo.py UNPERMITTED_ID (a test pins the two)


def _unpermitted(rec: dict) -> bool:
    from operations.us_epa_icis_cafo import unpermitted
    return unpermitted(rec)


def _inside(path: Path, folder: Path) -> bool:
    path, folder = Path(path).resolve(), Path(folder).resolve()
    return path == folder or folder in path.parents


def retire(out_dir: Path) -> None:
    """Remove what earlier versions of this export left (hidden .operations* entries under out/, the old staging
    folder under data/build); stop with SWAP_FAILURE when one cannot be removed."""
    out_dir = Path(out_dir)
    leftovers = [BUILD_DIR / LEGACY_STAGING] + [p for p in (out_dir.iterdir() if out_dir.is_dir() else [])
                                                 if p.name.startswith(".operations")]
    for p in leftovers:
        _remove(p)


def _remove(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p, ignore_errors=True)
    elif p.exists() or p.is_symlink():
        try:
            p.unlink()
        except OSError:
            pass
    if p.exists() or p.is_symlink():
        raise ValueError(SWAP_FAILURE)


def _check_folder(folder: Path, names: list[str], farm_ids: set | None = None) -> None:
    """The folder holds exactly these files, each whole JSON in its published shape."""
    if sorted(x.name for x in folder.iterdir()) != sorted(names):
        raise ValueError(SWAP_FAILURE)
    for name in names:
        try:
            payload = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ValueError(SWAP_FAILURE) from None
        check_operations_shape(f"operations/{name}", payload, farm_ids)


def write(out_dir: Path, payloads: dict, index: dict, stage_root: Path | None = None,
          farm_ids: set | None = None) -> list[Path]:
    """Every payload checked against the published shape, written and checked in a temporary folder outside out/ and
    data/build/, then put in place of out/operations/ and checked again there (module docstring: Staging). farm_ids:
    the event ids of the farm waste records the export wrote; given, every listing must carry releases and each id
    in it must be one of them (operation_counts.check_operations_shape)."""
    for st, payload in payloads.items():
        check_operations_shape(f"operations/{st.lower()}.json", payload, farm_ids)
    check_operations_shape("operations/index.json", index)
    out_dir = Path(out_dir)
    final = out_dir / "operations"
    if stage_root is not None and (_inside(stage_root, out_dir) or _inside(stage_root, BUILD_DIR)):
        raise ValueError(SWAP_FAILURE)
    retire(out_dir)
    stage = Path(tempfile.mkdtemp(prefix="dww-operations-", **({"dir": stage_root} if stage_root else {})))
    try:
        if _inside(stage, out_dir) or _inside(stage, BUILD_DIR):
            raise ValueError(SWAP_FAILURE)
        files = {f"{st.lower()}.json": payload for st, payload in sorted(payloads.items())}
        files["index.json"] = index
        try:
            for name, payload in files.items():
                (stage / name).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                                          encoding="utf-8")
        except OSError:
            raise ValueError(SWAP_FAILURE) from None
        _check_folder(stage, list(files), farm_ids)
        _remove(final)
        try:
            final.mkdir(parents=True)
            for name in files:
                shutil.move(stage / name, final / name)
            _check_folder(final, list(files), farm_ids)
        except (OSError, ValueError):
            shutil.rmtree(final, ignore_errors=True)
            raise ValueError(SWAP_FAILURE) from None
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return [final / name for name in files]


def prepare(state_dir: Path = STATE_DIR, rules: dict | None = None, registry: dict | None = None,
            now: datetime | None = None, operation_rows: dict | None = None) -> dict:
    """The export's first half: the live states' payloads and index, built from the readers' state with the requests
    applied and counted, not yet written. {states, payloads, index, unmapped, changed (the operation ids a request
    changed), as_read (per state, each listing as read before the requests: build), older, tally, beside}; states []
    and nothing else when no state is live. The farm waste records are tied
    to these listings (export/operation_links.py) before finish() writes them."""
    if rules is None:
        try:
            rules = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rules = {}
    now = now or datetime.now(UTC)
    states = live_states(rules)
    if not states:
        return {"states": []}
    if operation_rows is None:
        from export.coverage import load_operation_sources
        operation_rows = load_operation_sources()
    ids = set(registry) if registry is not None else None
    raw = _read_json(Path(state_dir) / "index.json") if (Path(state_dir) / "index.json").is_file() else None
    sources_of = known_sources(raw if isinstance(raw, dict) else {}, ids)
    national = national_wanted(states, sources_of, operation_rows)
    older, changed, as_read = set(), set(), {}
    index, loaded = load_state(state_dir, set(states), ids, national, older)
    tally, beside = {}, {}
    payloads, out_index, unmapped = build(states, loaded, index, registry, now, sources_of, operation_rows,
                                          load_epa_points(state_dir, index, loaded), tally, beside, changed, as_read)
    return {"states": states, "payloads": payloads, "index": out_index, "unmapped": unmapped, "changed": changed,
            "as_read": as_read, "older": older, "tally": tally, "beside": beside}


def export(out_dir: Path = OUT_DIR, state_dir: Path = STATE_DIR, rules: dict | None = None,
           registry: dict | None = None, now: datetime | None = None, stage_root: Path | None = None,
           operation_rows: dict | None = None) -> dict:
    """Write the operations files for the live states with no farm waste record tied (every releases []); returns a
    summary of counts (no record content). operation_rows: data/operation-sources.json as {ST: row} (read from the
    file when None). The site's export (export/build.py) calls prepare(), ties the farm waste records and then
    finish()."""
    return finish(prepare(state_dir, rules, registry, now, operation_rows), out_dir, stage_root)


def finish(prepared: dict, out_dir: Path = OUT_DIR, stage_root: Path | None = None,
           farm_ids: set | None = None) -> dict:
    """The export's second half: write what prepare() built (with each listing's releases as the join set them) and
    return the summary of counts; with no live state, remove out/operations/. farm_ids: the event ids of the farm
    waste records the export wrote (write)."""
    states = prepared.get("states") or []
    if not states:
        retire(out_dir)
        _remove(Path(out_dir) / "operations")
        return {"states": [], "files": 0}
    payloads, out_index = prepared["payloads"], prepared["index"]
    older, tally, beside = prepared["older"], prepared["tally"], prepared["beside"]
    files = write(out_dir, payloads, out_index, stage_root, farm_ids)
    return {"states": states, "files": len(files),
            "counts": {st: {k: out_index[st][k] for k in ("count_drawn", "count_listed", "count_not_in_force",
                                                          "count_epa_unpermitted")}
                       for st in states},
            "failures": sorted({s["source_id"]: s["failure"]["kind"] for p in payloads.values()
                                for s in p["sources"] if s["failure"]}.items()),
            "held": sorted({s["source_id"] for p in payloads.values() for s in p["sources"] if s["held"]}),
            "unmapped": sorted({s["source_id"]: s["mapped_reason"] for p in payloads.values()
                                for s in p["sources"] if not s["mapped"]}.items()),
            "without_records": sorted({(st, s["source_id"]) for st, p in payloads.items() for s in p["sources"]
                                       if s["read_at"] is None}),
            "older_reads": sorted(older),
            "epa_points": {st: dict(sorted(t.items())) for st, t in sorted(tally.items()) if t},
            "beside_epa": {st: dict(sorted(t.items())) for st, t in sorted(beside.items()) if t}}


def summary(result: dict) -> str:
    """One log line from the summary: postal codes, counts, source ids and fixed words only. It names every source
    that failed (its failure word), every state written without a source's records (no whole read to list), every
    source whose saved read is older than the lowest version that may be exported (MIN_SAVED_VERSION), every
    source whose newer read is held (its last good read is listed) and every source listed and not drawn (its
    reason: stale, unread_90_days, not_available); and, per state, the cases of EPA's facility points and of a list
    shown beside EPA's file."""
    if not result["states"]:
        return "no state is live for feeding operations; nothing written"
    parts = [f"{st} {c['count_drawn']} drawn of {c['count_listed']}"
             + (f" ({c['count_epa_unpermitted']} EPA unpermitted facility records)" if c.get("count_epa_unpermitted")
                else "") for st, c in result["counts"].items()]
    if result["failures"]:
        parts.append("failures " + ", ".join(f"{s} {k}" for s, k in result["failures"]))
    if result.get("without_records"):
        parts.append("written without the records of " + ", ".join(f"{s} in {st}"
                                                                    for st, s in result["without_records"]))
    if result.get("older_reads"):
        parts.append(f"{OLDER_READ}: " + ", ".join(result["older_reads"]))
    if result.get("held"):
        parts.append("held, last good read listed " + ", ".join(result["held"]))
    if result.get("unmapped"):
        parts.append("listed, not drawn " + ", ".join(f"{s} {k}" for s, k in result["unmapped"]))
    for st, t in (result.get("epa_points") or {}).items():
        parts.append(f"EPA facility points {st}: " + ", ".join(f"{k} {n}" for k, n in t.items()))
    for st, t in (result.get("beside_epa") or {}).items():
        parts.append(f"beside EPA's file {st}: " + ", ".join(f"{k} {n}" for k, n in t.items()))
    return "feeding operations: " + "; ".join(parts)
