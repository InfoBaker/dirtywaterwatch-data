"""EPA's single-event violations at animal feeding operations' permits that the recording agency entered as a
discharge finding, as farm waste releases -> data/build/events/us-epa-icis-farm-sev.json.

Source (registry us-epa-icis-farm-sev; public, no sign-in, no key; U.S. government data)
  ZIP_URL, the ICIS-NPDES national download of EPA's Enforcement and Compliance History Online (ECHO), the archive the
  feeding operation list (operations/us_epa_icis_cafo.py) reads. Its member NPDES_SE_VIOLATIONS.csv holds the single
  event violations that state agencies, EPA and others record at NPDES permits: one row per violation
  (NPDES_VIOLATION_ID, "a unique identifier for violations in ICIS-NPDES"), with the permit (NPDES_ID), the violation's
  code and EPA's description of it (VIOLATION_CODE, VIOLATION_DESC), its date (SINGLE_EVENT_VIOLATION_DATE, "The date
  of a single event violation (MM/DD/YYYY)"), the end date ("If the Single Event Violation occurred over multiple
  days, the date the occurrence ended"), the agency's comment (SINGLE_EVENT_VIOLATION_COMMENT, "Comments about the
  Single Event Violation", up to 4,000 characters) and the type of organization that recorded it
  (SINGLE_EVENT_AGENCY_TYPE_CODE). Field meanings: DICTIONARY ("ICIS-NPDES Download Summary and Data Element
  Dictionary", "Last updated on June 11, 2026"). The archive is rebuilt weekly (Last-Modified Sunday Dec. 20, 2026
  20:34:43 GMT, the ICIS extract of Dec. 18).

Which permits: the farm permit set, by import (operations.farm_permits.read_farm_permits, never a selection of this
reader's own), so the records and the feeding operations listed from the same file (us-epa-icis-cafo) cover the same
permits and tie by the permit number. The set keeps every permit with EPA's CAFO component, racetracks and equestrian
centres among them (horses count under 40 CFR 122.23(b)(4)), so a record names the facility as EPA's file does: an
animal feeding operation, with EPA's own name for it as written. Of the set's classes (farm_permits.permit_class),
three are read:
  npdes        an NPDES permit or a coverage under one ("the permitted animal feeding operation <name>");
  state        a permit under state law (a "State Issued" permit or a coverage under a state-issued general permit, New
               York's "ECL CAFO" coverages among them) ("the animal feeding operation <name>, permitted under state
               law");
  unpermitted  EPA's record of an unpermitted facility (UFT) ("<name>, an animal feeding operation EPA's file lists
               without a permit").
Master general permits (master) and the other permit records (other: IIU, APR) are no operation: their rows are counted
in meta.read_counts, never read as records.

Which violations (fixed codes, never a model): FINDINGS, the codes whose description EPA writes as a discharge or a
release at a feeding operation, and on a farm permit the general codes of a discharge, a spill, a bypass, an effluent
violation or a reported fish kill. Every other code at a farm permit (records, plans, reports, management practices,
monitoring, fees) belongs to an operation's history: counted by code in meta.read_counts.other_codes and left out
(LEFT_OUT "other"). A finding dated before FROM_DAY (2000-01-01) is left out, counted ("before"); one whose date is
empty or unreadable stays, with no start. A permit whose facility is in none of the fifty states, the District of
Columbia or Puerto Rico (us_epa_icis_cafo.JURISDICTIONS) is left out, counted ("outside").

A run (every request through the shared transport, one at a time, operations.base.PAUSE_S apart; us_epa_icis_cafo's
range reads, with its checks: If-Match or If-Unmodified-Since on every range, each member's CRC-32 and size against
the archive's directory, a range asked once more after a failure of the network)
  The change probe, once in PROBE_EVERY_H hours counted from each attempt (RETRY_H after a failure): the archive's last
  bytes (us_epa_icis_cafo.archive_info: the size, ETag and Last-Modified, and the directory; one range, two when the
  directory begins before them). The attempt's time is saved before the probe, with the attempt marked as a failure
  (CUT_WORDS) until it ends: a run stopped from outside (the feed's cap) is an attempt that failed, tried again RETRY_H
  after it. An archive whose size, ETag and Last-Modified are those of the last good read asks nothing more. Any other
  archive is read whole, once its directory holds every member the read needs (MEMBERS):
  1. the farm permit set (read_farm_permits): NPDES_SICS.csv and NPDES_NAICS.csv twice each, NPDES_PERM_COMPONENTS.csv
     and ICIS_PERMITS.csv, the rows the set needs;
  2. NPDES_SE_VIOLATIONS.csv, the rows of every permit number the set decides and of every saved violation id;
  3. ICIS_FACILITIES.csv, the facility rows of the permits the records name.
  A run starts no request after RUN_LIMIT_S (25 minutes); the feed's cap in the Makefile is above it.
  A read fails, and nothing of it is folded (the saved records stay; meta.errors and state.read.last_failure; the
  feed's health is false until a read succeeds), on any failure of us_epa_icis_cafo's reads (a request, a range, a
  member, a column, a quoting fault), on a permit type the set does not know, when the set or the findings are empty,
  and when the read is short: fewer than SHORT_SHARE (nine tenths) of the last good read's farm permits or findings.
  A failure in the archive's content is the archive's own (CONTENT_KINDS: a member missing from the directory, a
  column missing, a member over the reader's limits; a permit type the set does not know; an empty read; a row with no
  violation id; a malformed member on a second read of the same archive): state.read.failed_archive keeps that
  archive's size, ETag and Last-Modified, and it is not read again; EPA's next archive is read. A failure of the
  network, the request budget or the run's time is tried again RETRY_H after it.
  A short read waits (state.read.short_answer: its archive, counts and time) and its archive is not read again. A
  later archive is taken when it is read at least SHORT_REPEAT_H (24) hours after the waiting answer and is as short or
  shorter in every count: a real drop persists (state.read.accepted_short records it). A later archive read sooner and
  as short leaves the waiting answer's time and counts as they are; one with a count above the waiting answer's waits
  in its place.
  A saved state that cannot be read stops the run before any request: the state file and the saved records stay.

Records (state.records keeps each finding row as written, by NPDES_VIOLATION_ID)
  - One record per permit and day: an agency often enters one occurrence under several codes on one day (D0A11 beside
    A0019, D0011 beside A0022 or F004C; 25 permit-days held 53 findings on the archive of Dec. 20, 2026). The record's
    id is the lowest violation id of its day (source_record_id); raw.violations lists every violation of the day (its
    id, code, EPA's description, the agency's comment, the row as written); raw.violation_ids and raw.violation_codes
    list them in id order. A finding with no readable date is a record of its own.
  - event_type farm_release, status "unknown", no end. SINGLE_EVENT_END_DATE stays in raw (source_end_date): it is the
    end of the recorded violation, never the end of a discharge.
  - record_kind agency_record: the recording agency's own finding, as entered in EPA's database. raw.record_kind_basis
    quotes the agency type, the day, the facility as EPA's file names it, each code and EPA's description. The
    authority is the agency by its type code in the dictionary's words (AGENCY_WORDS), a state agency named from the
    permit's state (the permit number's letters, the permitting authority's state).
  - Times: started_at the violation's date, a day (time_precision "day"), at midnight in the facility's clock
    (zones.zone_for: its state, and in a state of two zones the facility's point in EPA's file); raw.started_basis
    "violation". A date after the day the row was first read is a placeholder: it dates nothing and is quoted in
    raw.start_not_used. No report or publication time: the file gives none.
  - water_reached (group_water): "yes" where a violation's code is one whose description EPA writes as a discharge to
    a water (WATER_CODES: F004C, F005C, F017C), quoting that description, unless an agency's comment of the day reads
    "no" by the shared rules (then "not stated", both kept in raw._water_words); else "yes" where the shared clause
    rules read yes on a comment of the day (ia_dnr_focomp_spills.water_reached_own: its own parts; a relayed account's
    yes stays in raw._water_words); else the comments' "no"; else "not stated". Before the rules read a comment, EPA's
    abbreviation "w/o" (and "w/out") is written out as "without" (ABBREVIATIONS); every word kept or printed quotes the
    comment as the agency wrote it. The type's name alone never says yes: a discharge without a permit can reach the
    ground or groundwater (Michigan's general permit MIG010000 prohibits "any discharge to the groundwaters of the
    state" beside its surface-water discharges). waterbody_text the waters the comments name by the same rules, none
    for a no. drain_entered_words by the shared drain rule.
  - fish_kill true when a violation of the day has code A0016 ("Effluent Violations - Reported Fish Kill").
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the comments, then the facility's name.
  - Place: the permit's facility as EPA's facility file gives it (FACILITY_NAME as farm.facility_as_written; the
    location address, the city and the state in raw; COUNTY_CODE, the state's letters and the county's FIPS digits,
    as written in raw.county_code); the state from the facility's STATE_CODE, else the permit number's letters. EPA's
    facility point stays in raw.facility_point (with raw.facility_point_note), never lat and lon: it is the
    facility's location in EPA's permit file, not the place of the discharge.
  - Ties: raw.npdes_id, the permit number, which data/sources/us-epa-icis-farm-sev.yaml declares as the number a
    record shares with a listed operation (us-epa-icis-cafo's link_ids.npdes_permit). npdes_permit and discharger
    stay empty (a farm is no sewer operator). A record at a permit and day that the Michigan Department of Environment,
    Great Lakes, and Energy's own reader (mi-egle-nsite-cafo-compliance) also holds is that record's duplicate
    (link_egle, run after the feeds by ingest/us_epa_icis_farm_sev_link.py).
  - A violation a good read no longer holds as a finding keeps its place in its record: its entry in raw.violations
    carries no_longer_listed_since (the day) and no_longer_listed_reason (the violation is out of EPA's file, or its
    code changed to one that is no finding, quoted); a record all of whose violations are so marked carries
    raw.no_longer_listed_since and raw.no_longer_listed_reason. A later read that lists it again clears the marks. A
    changed finding row replaces the saved one; a row whose code changed to one that is no finding leaves the finding's
    row as it was read.
  - A violation whose permit leaves the farm set (its class is no longer npdes, state or unpermitted) leaves the
    published records: state.records keeps it with left_set_at (the time of the read that found it outside) and
    left_set_class (the set's class and words for the permit), and meta.left_out counts it (LEFT_OUT "left_set"). A
    later read that finds the permit in the set again publishes it again.
  - source_url: ECHO's detailed facility report of the permit.

Run from pipeline/: python -m ingest.us_epa_icis_farm_sev [--at ISO] [--state PATH] [--out PATH] [--force]
  --force probes now whatever the last attempt's time.
"""
from __future__ import annotations

import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

from common import BUILD_DIR, EVENTS_DIR, error_text, event, now_iso, read_json, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.left_out_words import LeftOutLabels, public_counts
from operations import base as B
from operations import farm_permits as FP
from operations import us_epa_icis_cafo as EPA
import zones

SOURCE_ID = "us-epa-icis-farm-sev"
ZIP_URL = EPA.ZIP_URL
DICTIONARY = EPA.DICTIONARY
DFR_URL = "https://echo.epa.gov/detailed-facility-report?fid={permit}"
SE_MEMBER = "NPDES_SE_VIOLATIONS.csv"
SE_COLUMNS = ("NPDES_ID", "NPDES_VIOLATION_ID", "VIOLATION_TYPE_CODE", "VIOLATION_CODE", "VIOLATION_DESC",
              "SINGLE_EVENT_VIOLATION_DATE", "SINGLE_EVENT_END_DATE", "SINGLE_EVENT_VIOLATION_COMMENT",
              "SINGLE_EVENT_AGENCY_TYPE_CODE", "RNC_DETECTION_CODE", "RNC_DETECTION_DESC", "RNC_DETECTION_DATE",
              "RNC_RESOLUTION_CODE", "RNC_RESOLUTION_DESC", "RNC_RESOLUTION_DATE")
FACILITY_COLUMNS = EPA.FACILITY_COLUMNS
# every member a whole read takes, checked in the archive's directory before the first member range
MEMBERS = (FP.SICS, FP.NAICS, EPA.COMPONENTS, EPA.PERMITS, SE_MEMBER, EPA.FACILITIES)
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
STATE_VERSION = 1
PROBE_EVERY_H = 6 - 0.5      # the archive is rebuilt weekly; four probes a day (less the pipeline's 30 minutes)
RETRY_H = 3                  # after an attempt that failed
SHORT_REPEAT_H = 24          # a short answer is taken when a later archive, this many hours on, is as short or shorter
RUN_LIMIT_S = 25 * 60        # a run starts no request after this many seconds
MAX_REQUESTS = 40            # a whole read is about 12 ranges, each asked once more at most
FROM_DAY = "2000-01-01"
SHORT_SHARE = 0.9
FARM_CLASSES = (FP.NPDES, FP.STATE, FP.UNPERMITTED)
# the failures of an archive's own content (the module docstring, A run); "malformed" counts on a second read of the
# same archive (a cut or damaged answer of the network reads as malformed once)
CONTENT_KINDS = ("columns", "too_large")
CUT_WORDS = "the run stopped before the read ended"

# The findings: the code and EPA's description of it as the file writes it on the archive of Dec. 20, 2026 (the
# description rides in every row and is quoted from the row; these are for reading and tests).
CAFO_FINDINGS = {
    "A0019": "WW CAFO - Production Area Runoff",
    "A0A12": "WW CAFO - Numeric effluent violation",
    "A0A22": "WW CAFO - Narrative effluent violation",
    "D0A11": "WW CAFO - Discharge without a permit",
    "F004C": "Evidence of unauthorized discharge of pollutants from production area to a water of the U.S.",
    "F005C": "Evidence of unauthorized discharge of pollutants from land application area to a water of the U.S.",
    "F017C": "Evidence of discharges to waters of the U.S. without an NPDES permit",
    "B0038": "WW CAFO - Direct Animal Contact with Waters of US",
    "F011C": "Failure to prevent direct contact of confined animals with waters of the U.S.",
}
GENERAL_FINDINGS = {
    "A0011": "Effluent Violations - Unapproved Bypass",
    "A0012": "Effluent Violations - Numeric effluent violation",
    "A0015": "Effluent Violations - Unauthorized Discharge",
    "A0016": "Effluent Violations - Reported Fish Kill",
    "A0022": "Effluent Violations - Narrative Effluent Violation",
    "A0023": "Effluent Violations - Industrial Spill",
    "D0011": "Permit Violations - Discharge Without a Valid Permit",
}
FINDINGS = {**CAFO_FINDINGS, **GENERAL_FINDINGS}
FISH_KILL_CODES = frozenset({"A0016"})
# the codes whose description EPA writes as a discharge to a water ("to a water of the U.S.", "to waters of the U.S.")
WATER_CODES = frozenset({"F004C", "F005C", "F017C"})
# EPA's comments abbreviate "without" ("spill w/o impacts to a waterway"): written out before the shared rules read a
# comment, and quoted back as the agency wrote it
ABBREVIATIONS = re.compile(r"\b([Ww])/(?:[Oo][Uu][Tt]|[Oo])\b")

# SINGLE_EVENT_AGENCY_TYPE_CODE in the dictionary's words ("The type of organization issuing or granting the Single
# Event Violation. The list of codes includes: ...")
AGENCY_CODES = {"EP6": "U.S. EPA", "ST6": "State", "OT6": "Other - State", "OTH": "Other", "TR6": "Tribal",
                "CT6": "County", "MN6": "Municipal", "CR6": "Contractor", "EO6": "Other - EPA",
                "SE6": "Senior Environmental Employment (SEE) Inspector", "EC6": "EPA Contractor"}
# code -> (the record's authority, the subject of its sentence): {state} the permit's state by name, {an} its article
EPA_NAME = "U.S. Environmental Protection Agency"
AGENCY_WORDS = {
    "EP6": (EPA_NAME, f"The {EPA_NAME}"),
    "ST6": ("{state} state agency", "{an} {state} state agency"),
    "CT6": ("{state} county agency", "{an} {state} county agency"),
    "MN6": ("{state} municipal agency", "{an} {state} municipal agency"),
    "TR6": ("Tribal agency in {state}", "A tribal agency in {state}"),
    "OT6": ("{state} state agency (EPA's file gives its type as Other - State)", "{an} {state} state agency"),
    "EO6": (f"{EPA_NAME} (EPA's file gives its type as Other - EPA)", f"The {EPA_NAME}"),
    "EC6": (f"Contractor for the {EPA_NAME}", f"A contractor for the {EPA_NAME}"),
    "SE6": (f"Senior Environmental Employment (SEE) inspector for the {EPA_NAME}",
            f"A Senior Environmental Employment (SEE) inspector for the {EPA_NAME}"),
    "CR6": ("Contractor in {state}", "A contractor in {state}"),
    "OTH": ("Agency in {state} (EPA's file gives its type as Other)", "An agency in {state}"),
}
NOT_STATES = ("DC", "PR")
OTHER_AGENCY = ("Agency in {state} (EPA's file gives its type code as {code})", "An agency in {state}")
BLANK_AGENCY = ("Agency in {state} (EPA's file gives no agency type)", "An agency in {state}")
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota",
    "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}

LEFT_OUT = LeftOutLabels({
    "other": "other violations at the permits of animal feeding operations (records, plans, reports and practices)",
    "before": "violations dated before 2000",
    "outside": "violations at permits outside the fifty states, the District of Columbia and Puerto Rico",
    "left_set": "a permit no longer among the permits of animal feeding operations",
})
EPA_DB = "EPA's ICIS-NPDES database"
TIME_NOTE = ("EPA's file gives the day of each violation, with no time of day. The day is read in the facility's local "
             "time.")
END_NOTE = "The end date of the recorded violation, as entered in EPA's database."
END_NOTE_MANY = "The end dates of the recorded violations, as entered in EPA's database."
FACILITY_POINT_NOTE = ("EPA's point for the facility in its permit file (the facility's location, not the place of "
                       "the discharge).")
# the facility in a record's sentence, by the permit's class: {name} EPA's own name for it as written
CLASS_PLACE = {FP.NPDES: "the permitted animal feeding operation {name}",
               FP.STATE: "the animal feeding operation {name}, permitted under state law",
               FP.UNPERMITTED: "{name}, an animal feeding operation EPA's file lists without a permit"}
# the same with no facility row in EPA's file: the permit number names it
CLASS_PLACE_NO_NAME = {FP.NPDES: "the permitted animal feeding operation of permit {permit}",
                       FP.STATE: "the animal feeding operation of permit {permit}, permitted under state law",
                       FP.UNPERMITTED: "the animal feeding operation EPA's file lists without a permit under number {permit}"}
GONE_FILE = "the violation is no longer in EPA's file"
STARTED_BASIS = "violation"
DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
EGLE_SOURCE = "mi-egle-nsite-cafo-compliance"
EGLE_NAME = "the Michigan Department of Environment, Great Lakes, and Energy"


class ReadFailed(ValueError):
    """A read that cannot be folded (module docstring): a fault of the archive's content."""


class ShortRead(ReadFailed):
    """A short read (module docstring): it waits for a later archive (judge)."""


UNREADABLE_STATE = "the saved state cannot be read: nothing was read, the saved records and the state stay"


class StateUnreadable(ValueError):
    """The saved state is not this reader's state: nothing is read, nothing is written over."""


def _norm(v) -> str:
    return " ".join(str(v or "").split())


def _id_key(vid: str) -> tuple:
    """Violation ids in their numeric order (all of EPA's are digits); any other id after them, as text."""
    return (0, int(vid), "") if vid.isdigit() else (1, 0, vid)


# ---------------------------------------------------------------- agencies, days, places

def state_of(permit: str, facility: dict | None) -> str:
    """The facility's STATE_CODE, else the permit number's first two letters."""
    st = _norm((facility or {}).get("STATE_CODE")).upper()
    return st or permit[:2].upper()


def permit_state(permit: str, facility: dict | None) -> str:
    """The permit's state, the permitting authority's: the permit number's first two letters when they name a state,
    the District of Columbia or Puerto Rico; else the facility's state."""
    st = permit[:2].upper()
    return st if st in STATE_NAMES else state_of(permit, facility)


def agency_words(code: str, state: str) -> tuple[str, str]:
    """(authority, the subject of the record's sentence) for an agency type code (AGENCY_WORDS, from the dictionary's
    words) and the permit's state; a blank code and a code the dictionary does not list are said so."""
    c = _norm(code).upper()
    name = STATE_NAMES.get(state, state)
    an = "An" if name[:1] in "AEIO" else "A"
    if not c:
        authority, subject = BLANK_AGENCY
    else:
        authority, subject = AGENCY_WORDS.get(c, OTHER_AGENCY)
    if state in NOT_STATES and c in ("ST6", "OT6"):
        # the District of Columbia and Puerto Rico are named, never called states
        authority, subject = (authority.replace("{state} state agency", "{state} agency"),
                              subject.replace("{state} state agency", "{state} agency"))
    return authority.format(state=name, code=c, an=an), subject.format(state=name, code=c, an=an)


def parse_day(value) -> str | None:
    """YYYY-MM-DD of an MM/DD/YYYY date, or None."""
    m = DATE.fullmatch(_norm(value))
    if not m:
        return None
    mm, dd, yyyy = m.groups()
    try:
        return datetime(int(yyyy), int(mm), int(dd)).date().isoformat()
    except ValueError:
        return None


def zone_of(state: str, point: dict | None) -> str:
    lat, lon = (point or {}).get("lat"), (point or {}).get("lon")
    return zones.zone_for(state, lat, lon) or zones.STATE_ZONES.get(state) or zones.EASTERN


def local_day(at: str, tz: str) -> str:
    from zoneinfo import ZoneInfo
    return datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(ZoneInfo(tz)).date().isoformat()


def facility_point(f: dict | None, state: str) -> dict | None:
    """EPA's facility point (us_epa_icis_cafo.facility_point) inside the state's box, else None."""
    if not f:
        return None
    pair, bad = EPA.facility_point(f)
    if bad or not pair:
        return None
    box = EPA.STATE_BOX.get(state)
    lat, lon = pair
    if box and not (box[0] <= lon <= box[2] and box[1] <= lat <= box[3]):
        return None
    return {"lat": lat, "lon": lon}


def day_words(day: str) -> str:
    """"Feb. 9, 2023": the day in AP style."""
    d = datetime.fromisoformat(day)
    month = ("Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec.")[d.month - 1]
    return f"{month} {d.day}, {d.year}"


def _series(items: list[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    return items[0] if len(items) < 2 else f"{', '.join(items[:-1])} and {items[-1]}"


# ---------------------------------------------------------------- the read

class Run:
    """One run's transport context: the request budget, the deadline and the pause (checked before each request
    but the first)."""

    def __init__(self, at: str, get=None, sleep=time.sleep, clock=time.monotonic, limit_s: float = RUN_LIMIT_S):
        self.clock, self.deadline, self._sleep = clock, clock() + limit_s, sleep
        self.ctx = B.Context(source_id=SOURCE_ID, read_at=at, meter=B.Meter(MAX_REQUESTS), get=get, sleep=self.sleep)
        self.started = clock()

    def sleep(self, s: float) -> None:
        if self.clock() + s >= self.deadline:
            raise B.ReadError("budget", "the run's time limit is reached")
        self._sleep(s)


def check_members(archive: dict) -> None:
    """ReadFailed when the archive's directory lacks a member the read takes (MEMBERS), before any member range."""
    for name in MEMBERS:
        if name not in (archive.get("members") or {}):
            raise ReadFailed(f"the archive's directory holds no {name}")


def read_all(ctx, archive: dict, saved_ids: set) -> dict:
    """A whole read (module docstring, A run): the classes of the farm permit set, the violation rows of every number
    it decides and of every saved violation id, and the facility rows of the permits the findings name."""
    check_members(archive)
    classes = FP.read_farm_permits(ctx, archive)
    keep = lambda r: r["NPDES_ID"] in classes or r["NPDES_VIOLATION_ID"] in saved_ids  # noqa: E731
    rows, n = EPA.member_rows(ctx, archive, SE_MEMBER, SE_COLUMNS, keep)
    farm = {k for k, (cls, _w) in classes.items() if cls in FARM_CLASSES}
    want = {r["NPDES_ID"] for r in rows if (r["NPDES_ID"] in farm and _norm(r["VIOLATION_CODE"]) in FINDINGS)
            or r["NPDES_VIOLATION_ID"] in saved_ids}
    facilities, _n = EPA.member_rows(ctx, archive, EPA.FACILITIES, FACILITY_COLUMNS, lambda f: f["NPDES_ID"] in want)
    fac: dict[str, list[dict]] = {}
    for f in facilities:
        fac.setdefault(f["NPDES_ID"], []).append(f)
    return {"classes": classes, "rows": rows, "se_rows_read": n, "facilities": fac}


def one_facility(rows: list[dict] | None) -> tuple[dict | None, bool]:
    """(the facility row, whether the rows disagree): the first of identical rows; rows that differ in a field the
    record uses give the first row and True (raw.facility_rows_differ)."""
    if not rows:
        return None, False
    distinct = {tuple(_norm(r.get(c)) for c in FACILITY_COLUMNS) for r in rows}
    return dict(rows[0]), len(distinct) > 1


def select(read: dict) -> tuple[dict, dict]:
    """(findings {violation id: {row, permit, class, class_words}}, counts) of a read (module docstring)."""
    classes = read["classes"]
    by_class = {c: 0 for c in (*FARM_CLASSES, FP.MASTER, FP.OTHER, "out")}
    other_codes: dict[str, int] = {}
    left = {k: 0 for k in ("other", "before", "outside")}
    by_code: dict[str, int] = {}
    agency: dict[str, int] = {}
    found: dict[str, dict] = {}
    repeated = differing = 0
    rows_on_farm = 0
    for r in read["rows"]:
        k = r["NPDES_ID"]
        cls, words = classes.get(k, ("out", None))
        by_class[cls if cls in by_class else "out"] = by_class.get(cls if cls in by_class else "out", 0) + 1
        if cls not in FARM_CLASSES:
            continue
        rows_on_farm += 1
        code = _norm(r["VIOLATION_CODE"])
        if code not in FINDINGS:
            key = f"{code} {_norm(r['VIOLATION_DESC'])}".strip()
            other_codes[key] = other_codes.get(key, 0) + 1
            left["other"] += 1
            continue
        day = parse_day(r["SINGLE_EVENT_VIOLATION_DATE"])
        if day and day < FROM_DAY:
            left["before"] += 1
            continue
        if state_of(k, one_facility(read["facilities"].get(k))[0]) not in EPA.JURISDICTIONS:
            left["outside"] += 1
            continue
        vid = _norm(r["NPDES_VIOLATION_ID"])
        if not vid:
            raise ReadFailed("a violation row has no violation id: a changed file")
        if vid in found:
            if found[vid]["row"] == r:
                repeated += 1
            else:
                differing += 1
                found[vid].setdefault("other_rows", []).append(dict(r))
            continue
        found[vid] = {"row": dict(r), "permit": k, "class": cls, "class_words": words}
        by_code[code] = by_code.get(code, 0) + 1
        a = _norm(r["SINGLE_EVENT_AGENCY_TYPE_CODE"]) or "blank"
        agency[a] = agency.get(a, 0) + 1
    farm_permits = sum(1 for cls, _w in classes.values() if cls in FARM_CLASSES)
    counts = {"farm_permits": farm_permits, "permits_decided": len(classes), "se_rows_read": read["se_rows_read"],
              "se_rows_kept_by_class": by_class, "se_rows_on_farm_permits": rows_on_farm,
              "findings": len(found), "findings_by_code": dict(sorted(by_code.items())),
              "findings_by_agency_type": dict(sorted(agency.items())),
              "other_codes": dict(sorted(other_codes.items(), key=lambda kv: (-kv[1], kv[0]))),
              "left_out": left, "repeated_rows": repeated, "ids_with_differing_rows": differing}
    return found, counts


def _identity(archive: dict) -> dict:
    return {k: archive.get(k) for k in ("size", "etag", "last_modified")}


def judge(state: dict, counts: dict, archive: dict, at: str) -> list[dict]:
    """Whether a read is short (module docstring); ReadFailed when it is empty, ShortRead when it is short and not
    taken. Returns the accepted short answers (empty for a whole read)."""
    rd = state.setdefault("read", {})
    sizes = {"farm_permits": counts["farm_permits"], "findings": counts["findings"]}
    if not sizes["farm_permits"] or not sizes["findings"]:
        raise ReadFailed("the read holds no farm permit or no finding: the saved records stay")
    prev = rd.get("sizes") or {}
    short = [(k, sizes[k], prev[k]) for k in sizes
             if isinstance(prev.get(k), int) and prev[k] and sizes[k] < SHORT_SHARE * prev[k]]
    if not short:
        rd.pop("short_answer", None)
        return []
    ident = _identity(archive)
    last = rd.get("short_answer")
    waiting = isinstance(last, dict) and isinstance(last.get("sizes"), dict) and last.get("archive") != ident
    persists = waiting and all(isinstance(last["sizes"].get(k), int) and sizes[k] <= last["sizes"][k] for k in sizes)
    if persists and _hours_since(last.get("at"), at) >= SHORT_REPEAT_H:
        rd.pop("short_answer", None)
        accepted = {"at": at, "sizes": sizes, "last_good": prev, "first_short_at": last.get("at"),
                    "first_short_sizes": last["sizes"],
                    "why": f"a later archive read at least {SHORT_REPEAT_H} hours after the first short answer is as "
                           "short or shorter: taken as EPA's own change"}
        rd["accepted_short"] = ((rd.get("accepted_short") or []) + [accepted])[-10:]
        return [accepted]
    if persists:
        # read sooner: the waiting answer keeps its time and counts; this archive is not read again
        rd["short_answer"] = {**last, "archive": ident, "last_at": at, "last_sizes": sizes}
    else:
        rd["short_answer"] = {"at": at, "archive": ident, "sizes": sizes}
    k, n, p = short[0]
    raise ShortRead(f"the read holds {n} {k.replace('_', ' ')} where the last good read held {p}: a short read, the "
                    "saved records stay")


def gone_reason(r: dict | None) -> str:
    """Why a saved finding at a permit of the set is not among a good read's findings: out of EPA's file, its code
    changed to one that is no finding (quoted), its date moved before FROM_DAY, or its facility outside the
    jurisdictions."""
    if r is None:
        return GONE_FILE
    if _norm(r["VIOLATION_CODE"]) not in FINDINGS:
        return (f'the violation\'s code is now {_norm(r["VIOLATION_CODE"])} "{_norm(r["VIOLATION_DESC"])}", which '
                "is no discharge finding")
    day = parse_day(r["SINGLE_EVENT_VIOLATION_DATE"])
    if day and day < FROM_DAY:
        return f"the violation's date is now {_norm(r['SINGLE_EVENT_VIOLATION_DATE'])}, before 2000"
    return "the violation's facility is outside the fifty states, the District of Columbia and Puerto Rico"


def fold(state: dict, read: dict, archive: dict, at: str) -> dict:
    """Merge a good read into state (judge first); returns the read's counts for meta."""
    found, counts = select(read)
    accepted = judge(state, counts, archive, at)
    recs = state.setdefault("records", {})
    in_file = {_norm(r["NPDES_VIOLATION_ID"]): r for r in read["rows"]}
    for vid, x in found.items():
        saved = recs.get(vid) or {}
        f, differ = one_facility(read["facilities"].get(x["permit"]))
        entry = {"row": x["row"], "permit": x["permit"], "class": x["class"], "class_words": x["class_words"],
                 "facility": f if f is not None else saved.get("facility"),
                 "first_seen_at": saved.get("first_seen_at") or at, "last_seen_at": at}
        if differ:
            entry["facility_rows_differ"] = True
        if x.get("other_rows"):
            entry["other_rows"] = x["other_rows"]
        recs[vid] = entry
    left_set = 0
    for vid, saved in recs.items():
        if vid in found:
            continue
        row = in_file.get(vid)
        permit = row["NPDES_ID"] if row else saved.get("permit")
        cls, words = read["classes"].get(permit, ("out", None))
        if cls not in FARM_CLASSES:
            # the permit left the farm set: the violation leaves the published records, kept here
            if not saved.get("left_set_at"):
                saved.update(left_set_at=at, left_set_class=[cls, words])
            left_set += 1
            continue
        saved.pop("left_set_at", None)
        saved.pop("left_set_class", None)
        if saved.get("gone_at"):
            continue
        saved.update(gone_at=at, gone_reason=gone_reason(row))
    counts["left_out"]["left_set"] = left_set
    counts["accepted_short"] = accepted
    state["read"]["sizes"] = {"farm_permits": counts["farm_permits"], "findings": counts["findings"]}
    return counts


# ---------------------------------------------------------------- the water

def _written_out(text: str) -> tuple[str, list[tuple[int, int, int, int]]]:
    """(the text with EPA's abbreviations written out, its segments (expanded start, end, original start, end)): each
    piece of the copy with the piece of the agency's text it stands for."""
    out, segs, pos, at = [], [], 0, 0
    for m in ABBREVIATIONS.finditer(text):
        if m.start() > pos:
            out.append(text[pos:m.start()])
            segs.append((at, at + m.start() - pos, pos, m.start()))
            at += m.start() - pos
        word = "without" if m.group(1) == "w" else ("WITHOUT" if m.group(0).isupper() else "Without")
        out.append(word)
        segs.append((at, at + len(word), m.start(), m.end()))
        at += len(word)
        pos = m.end()
    out.append(text[pos:])
    segs.append((at, at + len(text) - pos, pos, len(text)))
    return "".join(out), segs


def _original_at(segs, i: int, end: bool = False) -> int:
    """The agency's text's offset for an offset of the written-out copy (an abbreviation's piece maps whole)."""
    for a, b, oa, ob in segs:
        if a <= i < b or (end and i == b):
            if b - a == ob - oa:
                return oa + (i - a)
            return ob if end else oa
    return segs[-1][3]


def _quoted_back(value: str | None, copy: str, text: str, segs) -> str | None:
    """A value built from the copy's sentences in the agency's own words: each sentence of the copy replaced by the
    part of the agency's text it was written out from."""
    if not value or copy == text:
        return value
    pairs, pos = [], 0
    for c in S.clauses(copy):
        i = copy.find(c, pos)
        if i < 0:
            continue
        pos = i + len(c)
        pairs.append((c, text[_original_at(segs, i):_original_at(segs, pos, end=True)]))
    return S._restore(value, pairs)


def _names_back(names: str | None, copy: str, text: str, segs) -> str | None:
    """'; '-joined water names from the copy, each as the agency wrote it."""
    if not names or copy == text:
        return names
    out = []
    for name in names.split("; "):
        m = re.compile(r"\s+".join(re.escape(x) for x in name.split())).search(copy)
        out.append(text[_original_at(segs, m.start()):_original_at(segs, m.end(), end=True)] if m else name)
    return "; ".join(dict.fromkeys(out))


def comment_water(comment: str) -> dict:
    """The shared rules over one agency comment ({answer, words, waterbody_text, hedged_words, relayed, drain_words}),
    EPA's abbreviations written out first and every word quoted back as the agency wrote it."""
    copy, segs = _written_out(comment)
    w = dict(S.water_reached_own([], [copy]))
    for k in ("words", "hedged_words"):
        w[k] = _quoted_back(w.get(k), copy, comment, segs)
    w["waterbody_text"] = _names_back(w.get("waterbody_text"), copy, comment, segs)
    drain = None
    if w["answer"] != "no":
        norm = S.normalise_caps(copy)
        drain = S._restore(S.drain_entered([norm]), list(zip(S.clauses(norm), S.clauses(copy))))
        drain = _quoted_back(drain, copy, comment, segs)
    w["drain_words"] = drain
    return w


def _joined(xs) -> str | None:
    return ". ".join(dict.fromkeys(x for x in xs if x)) or None


def _names(xs) -> str | None:
    return "; ".join(dict.fromkeys(n for x in xs if x for n in x.split("; "))) or None


def group_water(rows: list[dict]) -> dict:
    """{answer, words, waterbody_text, hedged_words, drain_words, relayed, basis} of one permit's day (module
    docstring, water_reached): a code that states a discharge to a water, else a comment's yes, else a comment's no."""
    coded = [r for r in rows if _norm(r.get("VIOLATION_CODE")) in WATER_CODES]
    comments = list(dict.fromkeys(c for c in (str(r.get("SINGLE_EVENT_VIOLATION_COMMENT") or "").strip()
                                              for r in rows) if c))
    ws = [comment_water(c) for c in comments]
    yes = [w for w in ws if w["answer"] == "yes"]
    no = [w for w in ws if w["answer"] == "no"]
    drain = _joined(w.get("drain_words") for w in ws if w["answer"] != "no")
    relayed = any(w.get("relayed") for w in ws)
    code_words = _joined(_norm(r.get("VIOLATION_DESC")) for r in coded)
    other_words = [w.get("hedged_words") for w in ws] + [w.get("words") for w in ws if w["answer"] == "not stated"]
    if coded and not no:
        return {"answer": "yes", "words": code_words, "basis": "code",
                "waterbody_text": _names(w.get("waterbody_text") for w in ws),
                "hedged_words": _joined(other_words), "drain_words": drain, "relayed": relayed}
    if yes:
        return {"answer": "yes", "words": _joined(w["words"] for w in yes), "basis": "comment",
                "waterbody_text": _names(w.get("waterbody_text") for w in yes),
                "hedged_words": _joined([w.get("words") for w in no] + other_words),
                "drain_words": drain, "relayed": relayed}
    if coded:
        # EPA's code states a discharge to a water; an agency comment of the day denies one: the two disagree
        return {"answer": "not stated", "words": None, "basis": "code and comment",
                "waterbody_text": _names(w.get("waterbody_text") for w in ws if w["answer"] != "no"),
                "hedged_words": _joined([code_words] + [w.get("words") for w in no] + other_words),
                "drain_words": drain, "relayed": relayed}
    if no:
        return {"answer": "no", "words": _joined(w["words"] for w in no), "basis": "comment", "waterbody_text": None,
                "hedged_words": _joined(other_words), "drain_words": None, "relayed": relayed}
    return {"answer": "not stated", "words": None, "basis": "comment" if comments else None,
            "waterbody_text": _names(w.get("waterbody_text") for w in ws), "hedged_words": _joined(other_words),
            "drain_words": drain, "relayed": relayed}


# ---------------------------------------------------------------- the records

def place_words(cls: str, name: str | None, permit: str) -> str:
    """The facility in a record's sentence (CLASS_PLACE): EPA's own name for it as written, else its permit number."""
    return CLASS_PLACE[cls].format(name=name) if name else CLASS_PLACE_NO_NAME[cls].format(permit=permit)


def kind_basis(subject: str, place: str, day: str | None, rows: list[dict]) -> str:
    """raw.record_kind_basis: the agency, the day, the facility, each code and EPA's description, as entered."""
    seen = list(dict.fromkeys((_norm(r["VIOLATION_CODE"]), _norm(r["VIOLATION_DESC"])) for r in rows))
    descs = list(dict.fromkeys(f'"{d}"' for _c, d in seen))
    codes = list(dict.fromkeys(c for c, _d in seen))
    what = "this violation" if len(rows) == 1 else "these violations"
    when = f" on {day_words(day)}," if day else ""
    return (f"{subject} recorded {what}{when} at {place}: {_series(descs)} "
            f"({'code' if len(codes) == 1 else 'codes'} {_series(codes)} in {EPA_DB}).")


def make_record(members: list[tuple[str, dict]], at: str) -> dict:
    """The record of one permit's day: members [(violation id, saved entry)], the lowest id first."""
    vid, px = members[0]
    rows = [x["row"] for _v, x in members]
    newest = max((x for _v, x in members), key=lambda x: x.get("last_seen_at") or "")
    permit = px["permit"]
    f = newest.get("facility") or next((x.get("facility") for _v, x in members if x.get("facility")), None)
    st = state_of(permit, f)
    pt = facility_point(f, st)
    tz = zone_of(st, pt)
    first = min(x.get("first_seen_at") or at for _v, x in members)
    last = max(x.get("last_seen_at") or at for _v, x in members)
    written = _norm(px["row"]["SINGLE_EVENT_VIOLATION_DATE"])
    day = parse_day(written)
    not_used = None
    if day and day > local_day(first, tz):
        day, not_used = None, {"value": written, "reason": "after the day it was first read"}
    elif not day and written:
        not_used = {"value": written, "reason": "unreadable"}
    codes = [_norm(r["SINGLE_EVENT_AGENCY_TYPE_CODE"]) for r in rows]
    ast = permit_state(permit, f)
    agencies = [agency_words(c, ast) for c in dict.fromkeys(codes)]
    authority = "; ".join(a for a, _s in agencies)
    subject = _series([s for _a, s in agencies][:1] + [s[:1].lower() + s[1:] if s.startswith("The ") else s
                                                      for _a, s in agencies[1:]])
    cls = newest.get("class") or px["class"]
    name = _norm((f or {}).get("FACILITY_NAME")) or None
    comments = list(dict.fromkeys(c for c in (str(r.get("SINGLE_EVENT_VIOLATION_COMMENT") or "").strip()
                                              for r in rows) if c))
    w = group_water(rows)
    animal, basis = S.animal_of(None, None, name, comments)
    if basis:
        basis = basis.replace("the incident statement", "the agency's comment", 1)
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": w["answer"]}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if name:
        farm["facility_as_written"] = name
    vcodes = [_norm(r["VIOLATION_CODE"]) for r in rows]
    if FISH_KILL_CODES & set(vcodes):
        farm["fish_kill"] = True
    violations = []
    for v, x in members:
        r = x["row"]
        e = {"violation_id": v, "code": _norm(r["VIOLATION_CODE"]), "description": _norm(r["VIOLATION_DESC"]),
             "comment": str(r.get("SINGLE_EVENT_VIOLATION_COMMENT") or "").strip() or None,
             "agency_type_code": _norm(r["SINGLE_EVENT_AGENCY_TYPE_CODE"]) or None,
             "source_end_date": _norm(r["SINGLE_EVENT_END_DATE"]) or None,
             "first_seen_at": x.get("first_seen_at"), "last_seen_in_source": (x.get("last_seen_at") or at)[:10],
             "row": r}
        if x.get("gone_at"):
            e["no_longer_listed_since"] = x["gone_at"][:10]
            e["no_longer_listed_reason"] = x.get("gone_reason")
        if x.get("other_rows"):
            e["other_rows_with_this_id"] = x["other_rows"]
        if x.get("facility_rows_differ"):
            e["facility_rows_differ"] = True
        violations.append(e)
    ends = list(dict.fromkeys(e["source_end_date"] for e in violations if e["source_end_date"]))
    type_codes = list(dict.fromkeys(c for c in codes if c))
    raw = {"npdes_id": permit, "violation_id": vid, "violation_ids": [v for v, _x in members],
           "violation_codes": vcodes, "violation_descriptions": list(dict.fromkeys(e["description"] for e in violations)),
           "violations": violations, "row": px["row"], "state": st, "permit_state": ast,
           "permit_class": cls, "permit_class_words": newest.get("class_words", px.get("class_words")),
           "agency_type_code": "; ".join(type_codes) or None,
           "agency_type_words": "; ".join(AGENCY_CODES.get(c.upper(), c) for c in type_codes) or None,
           "comments": comments,
           "record_kind_basis": kind_basis(subject, place_words(cls, name, permit), day, rows),
           "started_basis": STARTED_BASIS if day else None, "start_as_written": written or None,
           "source_end_date": "; ".join(ends) or None,
           "source_end_note": (END_NOTE if len(ends) == 1 else END_NOTE_MANY) if ends else None,
           "time_zone": tz, "time_note": TIME_NOTE, "water_basis": w.get("basis"),
           "first_seen_at": first, "last_seen_in_source": last[:10]}
    if f:
        raw.update(facility_name=name, facility_address=_norm(f.get("LOCATION_ADDRESS")) or None,
                   city=EPA.place(f.get("CITY")), county_code=_norm(f.get("COUNTY_CODE")) or None,
                   state_code_as_written=_norm(f.get("STATE_CODE")) or None,
                   frs_id=_norm(f.get("FACILITY_UIN")) or None)
    else:
        raw["facility_row"] = "none in EPA's facility file"
    if any(x.get("facility_rows_differ") for _v, x in members):
        raw["facility_rows_differ"] = True
    if pt:
        raw["facility_point"] = {**pt, "list": "EPA's ICIS-NPDES facility file"}
        raw["facility_point_note"] = FACILITY_POINT_NOTE
    if not_used:
        raw["start_not_used"] = not_used
    if w["answer"] == "no" and w.get("words"):
        raw["_no_water_reason"] = f'The agency\'s comment says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if w.get("relayed"):
        raw["water_words_relayed"] = True
    if all(x.get("gone_at") for _v, x in members):
        raw["no_longer_listed_since"] = max(x["gone_at"] for _v, x in members)[:10]
        raw["no_longer_listed_reason"] = "; ".join(dict.fromkeys(x.get("gone_reason") or GONE_FILE
                                                                 for _v, x in members))
    started = (datetime.fromisoformat(day).replace(tzinfo=_zi(tz)).isoformat() if day else None)
    water = None if w["answer"] == "no" else (w.get("waterbody_text") or None)
    return event(source_id=SOURCE_ID, source_record_id=vid, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=None, lon=None, coord_source=None, started_at=started, ended_at=None,
                 time_precision="day", reported_at=None, published_at=None, source_updated_at=None,
                 fetched_at=last, material=None, volume_gal=None, volume_text=None,
                 estimate_flag="unknown", authority=authority, source_url=DFR_URL.format(permit=permit), raw=raw,
                 parse_error=None, farm=farm)


def _zi(tz: str):
    from zoneinfo import ZoneInfo
    return ZoneInfo(tz)


def groups(state: dict) -> tuple[list[list[tuple[str, dict]]], int]:
    """(the saved findings by permit and day, the lowest id first in each, groups in id order; the count of saved
    findings whose permit left the farm set). A finding with no readable date is a group of its own."""
    by: dict[tuple, list] = {}
    left = 0
    for vid, x in (state.get("records") or {}).items():
        if x.get("left_set_at"):
            left += 1
            continue
        day = parse_day(x["row"]["SINGLE_EVENT_VIOLATION_DATE"])
        by.setdefault((x["permit"], day or f"id {vid}"), []).append((vid, x))
    out = [sorted(ms, key=lambda m: _id_key(m[0])) for ms in by.values()]
    return sorted(out, key=lambda ms: _id_key(ms[0][0])), left


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per permit and day of the saved findings, the newest start first (a record with
    no start last)."""
    gs, left = groups(state)
    out = [make_record(ms, at) for ms in gs]
    out.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    count = lambda vals: dict(sorted(_tally(vals).items()))  # noqa: E731
    several = [r for r in out if len(r["raw"]["violation_ids"]) > 1]
    return out, {"violations": sum(len(r["raw"]["violation_ids"]) for r in out),
                 "records_of_several_violations": len(several),
                 "violations_in_them": sum(len(r["raw"]["violation_ids"]) for r in several),
                 "left_the_farm_set": left,
                 "by_year": count(r["started_at"][:4] if r["started_at"] else "no start" for r in out),
                 "by_state": count(r["raw"]["state"] for r in out),
                 "by_code": count(c for r in out for c in r["raw"]["violation_codes"]),
                 "by_agency_type": count(r["raw"]["agency_type_code"] or "blank" for r in out),
                 "by_permit_class": count(r["raw"]["permit_class"] for r in out),
                 "water_reached": {a: sum(1 for r in out if r["farm"]["water_reached"] == a)
                                   for a in ("yes", "no", "not stated")},
                 "with_facility_point": sum(1 for r in out if r["raw"].get("facility_point")),
                 "with_comment": sum(1 for r in out if r["raw"].get("comments")),
                 "no_start": sorted(r["source_record_id"] for r in out if not r["started_at"]),
                 "not_listed": sorted(r["source_record_id"] for r in out if r["raw"].get("no_longer_listed_since"))}


def _tally(vals) -> dict:
    out: dict = {}
    for v in vals:
        out[v] = out.get(v, 0) + 1
    return out


# ---------------------------------------------------------------- the tie to EGLE's own records

def egle_index(egle_records: list[dict]) -> dict[tuple[str, str], list[str]]:
    """{(permit number, day): EGLE event ids}: each EGLE record under every permit number the department gives for
    its site (raw.permit_numbers) and each start day of its release rows (its start, raw.start_days), the day in
    Michigan's clock as EGLE's reader writes it."""
    out: dict[tuple[str, str], list[str]] = {}
    for e in egle_records:
        if e.get("source_id") != EGLE_SOURCE or e.get("duplicate_of"):
            continue
        raw = e.get("raw") or {}
        days = ({e["started_at"][:10]} if e.get("started_at") else set()) | set(raw.get("start_days") or [])
        for p in raw.get("permit_numbers") or []:
            for d in days:
                ids = out.setdefault((_norm(p).upper(), d), [])
                if e["event_id"] not in ids:
                    ids.append(e["event_id"])
    return out


def link_egle(records: list[dict], egle_records: list[dict]) -> dict:
    """Each record at a permit and start day that one EGLE record also holds (egle_index) is that record's duplicate:
    duplicate_of EGLE's record, raw.duplicate_basis the tie in words. Several EGLE records at the permit and day tie
    none (raw.possible_matches lists them). Returns the counts."""
    index = egle_index(egle_records)
    counts = {"egle_records": len(egle_records), "linked": 0, "several_candidates": 0}
    for r in records:
        raw = r.setdefault("raw", {})
        r["duplicate_of"] = None
        for k in ("duplicate_basis", "possible_matches"):
            raw.pop(k, None)
        if not r.get("started_at"):
            continue
        day = r["started_at"][:10]
        ids = index.get((_norm(raw.get("npdes_id")).upper(), day)) or []
        if len(ids) == 1:
            r["duplicate_of"] = ids[0]
            raw["duplicate_basis"] = (f"{EGLE_NAME[:1].upper()}{EGLE_NAME[1:]} lists its own violation record at "
                                      f"the same permit, {raw['npdes_id']}, on the same day, {day_words(day)}.")
            counts["linked"] += 1
        elif ids:
            raw["possible_matches"] = sorted(ids)
            counts["several_candidates"] += 1
    return counts


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def load_state(path: Path) -> dict:
    """The saved state; {} when there is none; StateUnreadable when the file is not this reader's state."""
    if not path.exists():
        return {}
    try:
        state = read_json(path, None)
    except (ValueError, OSError) as e:
        raise StateUnreadable("the saved state cannot be read") from e
    if state is None:
        return {}
    if not isinstance(state, dict) or not isinstance(state.get("records", {}), dict) or \
            not isinstance(state.get("read", {}), dict) or state.get("version", STATE_VERSION) != STATE_VERSION:
        raise StateUnreadable("the saved state is not this reader's state")
    return state


def failure_words(e: BaseException) -> str:
    """The failure in the pipeline's own words: a ReadError's kind and fixed message (with the class and place of an
    unexpected one), else common.error_text."""
    if isinstance(e, B.ReadError):
        return f"{e.kind}: {e}" + (f" ({e.raised})" if getattr(e, "raised", None) else "")
    return error_text(e)


def content_failure(e: BaseException, rd: dict, ident: dict | None) -> bool:
    """Whether a failure is the archive's own content (module docstring, A run): CONTENT_KINDS, a permit type the set
    does not know, a ReadFailed that is no short read; a malformed member when the same archive was malformed before."""
    if isinstance(e, ShortRead):
        return False
    if isinstance(e, (ReadFailed, FP.UnknownType)):
        return True
    if isinstance(e, B.ReadError) and e.kind in CONTENT_KINDS:
        return True
    return isinstance(e, B.ReadError) and e.kind == "malformed" and ident is not None and \
        rd.get("malformed_archive") == ident


def main(argv=None, get=None, sleep=time.sleep, clock=time.monotonic) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    try:
        state = load_state(state_path)
    except StateUnreadable:
        write_events(SOURCE_ID, [], ok=False, error=UNREADABLE_STATE, meta={"registry_ids": [SOURCE_ID]}, path=out)
        print(f"{SOURCE_ID}: {UNREADABLE_STATE}; nothing read", file=sys.stderr)
        return 1
    state["version"] = STATE_VERSION
    rd = state.setdefault("read", {})
    run = Run(at, get=get, sleep=sleep, clock=clock)
    errors, note, stats = [], "not due", None
    h = _hours_since(rd.get("checked_at"), at)
    due = "--force" in argv or not (0 <= h < (RETRY_H if rd.get("last_failure") else PROBE_EVERY_H))
    if due:
        before = rd.get("last_failure")
        # the attempt, saved before the first request: a run stopped from outside is a failed attempt, tried again
        # RETRY_H after it
        rd["checked_at"] = at
        rd["last_failure"] = {"at": at, "reason": CUT_WORDS}
        write_json(state_path, state)
        ident = None
        try:
            archive = EPA.archive_info(run.ctx)
            ident = _identity(archive)
            if ident == rd.get("archive") and state.get("records"):
                note = "unchanged archive"
                rd.pop("last_failure", None)
            elif ident == (rd.get("short_answer") or {}).get("archive"):
                note = "archive refused as short earlier: not read again"
                rd["last_failure"] = before or {"at": at, "reason": "a short read waits for a later archive"}
            elif ident == (rd.get("failed_archive") or {}).get("archive"):
                note = "archive failed on its content earlier: not read again"
                rd["last_failure"] = before or {"at": rd["failed_archive"].get("at"),
                                                "reason": rd["failed_archive"].get("reason")}
            else:
                read = read_all(run.ctx, archive, set(state.get("records") or {}))
                stats = fold(state, read, archive, at)
                rd.update(archive=ident, read_at=at, source_updated=archive.get("source_updated"), stats=stats)
                for k in ("last_failure", "failed_archive", "malformed_archive"):
                    rd.pop(k, None)
                note = f"read: {stats['findings']} findings at {stats['farm_permits']} permits of animal feeding operations"
        except (B.ReadError, ReadFailed, FP.UnknownType, requests.RequestException, ValueError, OSError) as e:
            note = "failed"
            rd["last_failure"] = {"at": at, "reason": failure_words(e)}
            if ident is not None and content_failure(e, rd, ident):
                rd["failed_archive"] = {"archive": ident, "at": at, "reason": failure_words(e)}
                rd.pop("malformed_archive", None)
            elif ident is not None and isinstance(e, B.ReadError) and e.kind == "malformed":
                rd["malformed_archive"] = ident
    lf = rd.get("last_failure")
    if lf:
        errors.append(f"archive: the read of {lf.get('at')} failed ({lf.get('reason')})")
    seconds = round(run.clock() - run.started, 1)
    if due:
        rd["last_cost"] = {"requests": run.ctx.meter.requests, "bytes": run.ctx.meter.bytes, "seconds": seconds,
                           "asked_twice": len(run.ctx.asked_twice)}
    write_json(state_path, state)
    recs, counts = records(state, at)
    stats = rd.get("stats") or {}
    left_out = {**(stats.get("left_out") or {}), "left_set": counts["left_the_farm_set"]}
    meta = {"registry_ids": [SOURCE_ID], "url": ZIP_URL, "member": SE_MEMBER, "dictionary": DICTIONARY,
            "requests": run.ctx.meter.requests, "request_budget": MAX_REQUESTS, "run_limit_s": RUN_LIMIT_S,
            "read": {"note": note, **{k: v for k, v in rd.items() if k != "stats"}},
            "read_counts": {k: v for k, v in stats.items() if k != "left_out"},
            "left_out": public_counts(left_out, LEFT_OUT) if stats.get("left_out") else None,
            "records": len(recs), "agency_records": len(recs), **counts,
            "time_reading": TIME_NOTE, "errors": errors[:5],
            "cadence": f"the archive's directory once in {PROBE_EVERY_H} hours (one range); the members when the "
                       "archive changes (weekly, about 12 ranges)"}
    if not state.get("records"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: archive {note}; {len(recs)} records; {run.ctx.meter.requests} requests")
    return 0 if state.get("records") else 1


if __name__ == "__main__":
    sys.exit(main())
