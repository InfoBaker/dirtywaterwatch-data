"""EPA's ICIS-NPDES permit file, the farm permit set -> data/build/operations/us-epa-icis-cafo.json.

Source (registry us-epa-icis-cafo; public, no sign-in, no key; U.S. government data)
  ZIP_URL, the ICIS-NPDES national download of EPA's Enforcement and Compliance History Online (ECHO). Field meanings
  and codes: "ICIS-NPDES Download Summary and Data Element Dictionary" (DICTIONARY, "Last updated on June 11, 2026",
  read 2026-12-22). The download holds every permit whose current version has a permit status code (the dictionary:
  "Data were selected based on a single criterion: that the ICIS-NPDES Permit Status (PERMIT_STATUS) for the current
  permit version is equal to any non-null value"), so it is not a list of current permits alone (every status is in
  it). The file is national: one read gives every state, the District of Columbia and Puerto Rico, and each record
  carries its own state.

The farm permit set (operations.farm_permits, shared with every reader of the file, so that this list and the records
read from EPA's other members cover the same permits): the permits with the CAFO component, the coverages under a
general permit for feeding operations, and the permits with a livestock industry code that its rules keep; of these,
the NPDES permits are the operations (the rules, their order and their counts are in that module's docstring), and so
are EPA's records of the set's farms without a permit (farm_permits.UNPERMITTED: PERMIT_TYPE_CODE UFT, "Unpermitted
Facility"), each marked as such (below: "EPA's records of operations without a federal discharge permit").

A run reads five members of the archive by HTTP range requests, never the whole archive:
  1. the archive's last TAIL_BYTES (a suffix range): the size, Last-Modified and ETag from the answer's headers, and the
     archive's directory (one more range when the directory begins before the tail). Last-Modified is the change
     probe: an unchanged archive is not read again (operations.base).
  2. NPDES_SICS.csv and NPDES_NAICS.csv, each twice (farm_permits.read_codes): the rows of the livestock, hatchery
     and aquatic codes the farm permit set names, each with its primary flag; then the primary rows of any other code
     of the numbers found.
  3. NPDES_PERM_COMPONENTS.csv: every row of COMPONENT_TYPE_CODE CAF (COMPONENT_TYPE_DESC "CAFO"), and the stormwater
     rows (SWC, SWI) of the livestock-coded numbers.
  4. ICIS_PERMITS.csv: the rows the set needs (farm_permits.Selection.keep_permit), one per permit version: the
     candidates', the coverages' under a master general permit that may be for feeding operations, every master's.
  5. ICIS_FACILITIES.csv: the facility rows of the set's candidates.
  Each member is read in ranges of at most CHUNK_BYTES, streamed through the inflater and the CSV reader row by row
  (only the rows named above are kept in memory), with If-Match (the archive's ETag) or If-Unmodified-Since (its
  Last-Modified), so an archive that changes during the read fails it; every member's CRC-32 and size are checked
  against the directory. Every request goes through the pipeline's shared transport (common.http_get), counted against
  the source's request budget. A request or an answer that fails on the network has the kind operations.base's fetch
  gives it (network_kind: no_connection, timeout, connection_cut or request); an HTTP 500, 502, 503 or 504 is
  server_error. Measured 2026-12-22, with three members: 7 requests, about 180 MB, 299 seconds, under 140 MB of
  memory; the two code members, read twice, add four ranges and about 10.7 MB (3,731,956 and 1,611,554 bytes packed
  on the archive of Dec. 20, 2026); the set built from the real members in one process peaked at 128 MB.
  A range asked once more: after a failure of one of operations.base's RETRY_KINDS (no connection, a timeout, a
  connection cut, server_error), the range is asked once more, RETRY_PAUSE_S later, as fetch asks an address: once
  for one range in a run, the second request taken from the request budget (with none left, the first failure is the
  read's, with no pause) and counted in ctx.asked_twice, which the run's line counts. A request that failed is asked
  again whole. An answer cut while it was read is followed by a request for the rest of the range only, from the
  first byte not yet received to the range's own end, answered 206 with exactly that Content-Range (anything else
  fails the read), so no byte reaches the inflater twice; the rest is asked only with If-Match (a strong ETag) or
  If-Unmodified-Since, so bytes of two versions of the archive are never joined (with neither, the cut is the read's
  failure). Never after a 403, 404, 412 or 429, a bot check, an answer
  longer or shorter than its range that no network error cut, or a failure of content. A whole read's 11 ranges,
  each asked once more, are 22 requests, within MAX_REQUESTS (30).

The count check: every CAF number of the components file and every livestock-coded number of the code files is
decided by the farm permit set (farm_permits.Selection.decide, which also decides the coverages under a general permit
for feeding operations), and every number decided is accounted for, as an operation, a number left out by the set's
verdict or by reason (dropped), or a key withheld; the numbers decided are the count the read states, and the CAF and
coded numbers the rows it read. A CAF permit with no current permit row fails the read.

Record (operations/schema.py), one per permit number
  source_key  NPDES_ID (EXTERNAL_PERMIT_NMBR), the permit's number (KEY: two letters and seven letters or digits).
  state       the facility's STATE_CODE ("the state postal abbreviation for the state in which the facility is
              located"); where the permit has no facility row, the permit number's first two letters. A permit whose
              state is not one of the fifty states, the District of Columbia or Puerto Rico (JURISDICTIONS) is left
              out, counted.
  name        FACILITY_NAME ("the name of the facility"); where the permit has no facility row or the name is blank,
              the current version's PERMIT_NAME ("the name of the facility having the [NPDES] permit"). No owner,
              permittee or contact name: the download's other members are never read.
  address     LOCATION_ADDRESS ("The street address of the facility": address_basis location) and CITY ("the name of
              the city in which the facility is located"). A placeholder (PLACEHOLDER: "UNKNOWN", "TBD", "N/A" and
              the like) is no address and no town. An address that receives mail only (a post office box, a route
              box, general delivery: operations.schema.po_box) is never the operation's place: the address and its
              town are left out, counted. Where the address cell ends with the record's own town, state and ZIP code
              (", <CITY>, <state> <ZIP>": the cell's ending equals them, compared without case and with single
              spaces, and every facility row of the permit gives that ZIP), the address keeps the street part
              before them only, counted (TOWN_LEFT_OUT); any other cell is kept as written.
              SUPPLEMENTAL_ADDRESS_TEXT and ZIP are not kept (ZIP is read for that comparison alone).
  county      not kept as a name: the file gives COUNTY_CODE ("the FIPS county code in which the facility is
              located"), written as the state's two letters and the county's three FIPS digits ("NY001" form on
              2026-12-22), with no county name; the code is kept as written in link_ids (county_code).
  point       GEOCODE_LATITUDE and GEOCODE_LONGITUDE ("The latitude [longitude] of the facility or permit holder as
              maintained in ICIS-NPDES"): point_basis epa_facility, which the site prints as the facility location in
              EPA's permit file, which can be a mailing address. A pair that is not two numbers, or 0 and 0, is no
              point (counted). A point outside its state's box is kept and noted (schema.STATE_BOX). A point beside an
              address left out as mail only is kept (EPA does not say how it was made) and counted.
  status      the current version's PERMIT_STATUS_CODE (VERSION_NMBR 0: "A '0' indicates the most recent or current
              permit version"), in EPA's own words by STATUS: Effective (EFF) and Administratively Continued (ADC) in
              force; Expired (EXP), Not Needed (NON), Pending (PND), Retired (RET) and Terminated (TRM) not in force.
              A blank code gives no status: it has no words and is not stated, whatever the permit's type; never
              counted as not in force (240 records on 2026-12-22, unpermitted facility records among them, below).
              Any other code stops the read, on any version. Earlier versions never decide the status or the type.
  permits     one line: the permit number, its kind in EPA's words for the current version's PERMIT_TYPE_CODE (TYPE),
              and its status in words. Master general permits (NGP "NPDES Master General Permit", SNN "State Issued
              Master General Permit (Non-NPDES)") are permits that others are covered under, never an operation: left
              out, counted. An NPDES permit type is read as an operation with its permit line (FEDERAL: NPD "NPDES
              Individual Permit", GPC "General Permit Covered Facility"), and so is an unpermitted facility record
              (UFT), with none (below); a row of any other type of TYPE (SIN "Individual State Issued Permit
              (Non-NPDES)", IIU "Individual IU Permit (Non-NPDES)", APR "Associated Permit Record") is left out,
              counted by EPA's words for its type, and so is a coverage under an SNN master, which is coverage under
              state law (farm_permits.permit_class; New York's 673 coverages under its "ECL CAFO" permit on the
              archive of Dec. 20, 2026). A code outside TYPE stops the read.
  dates       the current version's dates under EPA's element names in words (DATES), written YYYY-MM-DD from the
              file's MM/DD/YYYY; a date in another form is kept as written and counted.
  receiving water  the current version's STATE_WATER_BODY_NAME ("The state's name for the water body into which the
              effluent is discharged"), as written.
  animals     none: the download holds no table of animals or head counts (its members, read 2026-12-22, are the
              facility, permit, component, feature coordinate, NAICS, SIC, inspection, violation and enforcement
              files). norm.family not_stated; norm.class_as_listed none.
  record_url  none: ECHO's facility report is a page built by script; the ids are in link_ids.
  link_ids    npdes_permit (the permit number), frs_id (FACILITY_UIN, the Facility Registry Service's number),
              master_general_permit (MASTER_EXTERNAL_PERMIT_NMBR, "the Master General Permit for a General Permit
              Covered Facility"), county_code (COUNTY_CODE), where each is given.

EPA's records of operations without a federal discharge permit (UNPERMITTED_ID)
  A number of the farm permit set whose current version's PERMIT_TYPE_CODE is UFT ("Unpermitted Facility": the
  dictionary's word for a facility the file records without a permit; farm_permits.UNPERMITTED) is EPA's record of a
  feeding operation that holds no federal discharge permit. It is a record like any other of the file (name, address,
  town, county code, point, frs_id, by the same cells and rules), with these differences:
    permits      none: it holds no permit, so no permit line.
    type_as_written  EPA's words for its type, "Unpermitted Facility" (TYPE["UFT"]): where the record contract keeps
                 a type when there is no permit line to hold the kind.
    status       not stated (no words; norm.status not_stated), never counted as not in force. Every one on the archive
                 of Dec. 20, 2026 has a blank PERMIT_STATUS_CODE (849 of 849); a UFT row with a status code is left
                 out, counted (UNPERMITTED_WITH_STATUS), since a permit's status has no meaning the dictionary gives for
                 a record that holds no permit.
    link_ids     the number under UNPERMITTED_ID ("unpermitted_facility"), never under npdes_permit: it is not a permit
                 number, and the export ties farm waste records and clears a list shown beside EPA's file by
                 npdes_permit (permit_numbers). frs_id and county_code as for any record.
  The mark: link_ids[UNPERMITTED_ID] is how the export and the site tell such a record from a permit's record
  (unpermitted(rec)) without reading a text field: link_ids is the contract's map of ids under the pipeline's own fixed
  names, so the key is ours and the value is the record's own key; every other field the contract holds is the
  source's text (type_as_written, status_as_written) or a closed list whose values mean something else (norm,
  point_basis, key_basis). The reader's notes count them (UNPERMITTED_NOTE); they are among the operations the count
  check accounts for. On the archive of Dec. 20, 2026: 849 in 36 states, 671 with a point (10 of them outside their
  state's box).

Points for other lists (operations.base POINTS)
  A state list that gives no point of its own but carries federal permit numbers, and whose source file says
  points_from_epa: true (Mississippi's), asks for EPA's facility point of each of those numbers (asked_permits, from
  the list's last accepted read). While the permit and facility members are streamed for the reader's own rows, the
  rows of the numbers asked are read too, and only the permit number, its version and the facility point
  (facility_point, the same cells and rules as a record's point) are kept of them: no name, address or status. A
  number has a point when its current version (VERSION_NMBR 0) is in the file and its facility rows agree on the
  point; else none. The answer is saved beside the read as us-epa-icis-cafo.points.json; the reader's notes count the
  numbers asked and those given a point.

Rows of one permit number that disagree (two current versions, or two facility rows, that differ in a field the
record uses) are not published: counted, named in the log by permit number. Repeated identical rows are one.

Contact text: every text cell the record uses that reads as a telephone number or an e-mail address
(operations.schema.reads_as_contact) is left blank and counted (operations.base.blank_contact_cells).

Fields not kept, and why
  The download's contact, inspection, violation and enforcement members are never read. The two code members and the
  components decide the farm permit set and reach no record; FACILITY_TYPE_INDICATOR is read for the set's sewage
  plant rule alone. Of the permit and facility members:
  ICIS_FACILITY_INTEREST_ID (a system id), FACILITY_TYPE_CODE (the ownership type), SUPPLEMENTAL_ADDRESS_TEXT ("the
  name of the supplemental location": a free name), ZIP, IMPAIRED_WATERS (an ATTAINS class of the receiving water);
  ACTIVITY_ID, MAJOR_MINOR_STATUS_FLAG, the flow numbers, STATE_WATER_BODY (a code),
  AGENCY_TYPE_CODE, ISSUING_AGENCY, the compliance, DMR, RNC, TMDL, eDMR and pretreatment flags, RAD_WBD_HUC12S; the
  earlier permit versions (history: they decide nothing in the record).
"""
from __future__ import annotations

import csv
import io
import re
import struct
import zipfile
import zlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import requests

from common import http_get
from operations.base import (CONTACT_NOTE, HEADERS, NETWORK_ERRORS, PAUSE_S, RETRY_KINDS, RETRY_PAUSE_S, RETRY_STATUS,
                             ReadError, ReadResult, UnknownWord, blank_contact_cells, raised_at, request_failed)
from operations import farm_permits
from operations.schema import STATE_BOX, as_written, operation, po_box

SOURCE_ID = "us-epa-icis-cafo"
STATE = "US"                 # national: each record carries its own state (JURISDICTIONS)
VERSION = 7                  # 3: only NPDES permit types are read as operations (FEDERAL); 4: an address that ends
                             # with the record's own town, state and ZIP keeps its street part (street_part); 5: the
                             # farm permit set (operations.farm_permits), no longer the CAFO component alone; 6: EPA's
                             # unpermitted facility records of the set, marked (UNPERMITTED_ID), with no permit line;
                             # 7: three more permits of other businesses in farm_permits.NOT_FARMS
ZIP_URL = "https://echo.epa.gov/files/echodownloads/npdes_downloads.zip"
DICTIONARY = "https://echo.epa.gov/tools/data-downloads/icis-npdes-download-summary"
TAIL_BYTES = 262_144         # the archive's directory sits in its last bytes (about 2 KB on 2026-12-22)
CHUNK_BYTES = 50_000_000     # one range answer (operations.base.MAX_BYTES is 60,000,000)
LOCAL_EXTRA_MAX = 4_096      # a member's local header's extra field, at most (20 bytes on 2026-12-22)
ARCHIVE_MAX = 2_000_000_000
MEMBER_MAX = 2_000_000_000   # a member unpacked (ICIS_PERMITS.csv 393 MB on 2026-12-22)
COMPONENTS, PERMITS, FACILITIES = "NPDES_PERM_COMPONENTS.csv", "ICIS_PERMITS.csv", "ICIS_FACILITIES.csv"
CAFO = "CAF"

# the fifty states, the District of Columbia and Puerto Rico
JURISDICTIONS = ("AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS",
                 "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC",
                 "ND", "OH", "OK", "OR", "PA", "PR", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI",
                 "WY")

# PERMIT_STATUS_CODE in EPA's words (DICTIONARY: "ICIS-NPDES designates a permit as Effective (EFF), Administratively
# Continued (ADC), Expired (EXP), Not Needed (NON), Pending (PND), Retired (RET), or Terminated (TRM)") -> norm.status
STATUS = {"EFF": ("Effective", "in_force"), "ADC": ("Administratively Continued", "in_force"),
          "EXP": ("Expired", "not_in_force"), "NON": ("Not Needed", "not_in_force"),
          "PND": ("Pending", "not_in_force"), "RET": ("Retired", "not_in_force"),
          "TRM": ("Terminated", "not_in_force"), "": (None, "not_stated")}
# PERMIT_TYPE_CODE in EPA's words (DICTIONARY, PERMIT_TYPE_DESC's valid values), the master general permit types and
# the types that are an NPDES (federal discharge) permit or coverage under one: operations.farm_permits, shared with
# every reader of the file. By the dictionary's words, "NPDES Individual Permit" and "General Permit Covered Facility"
# (coverage under a general permit) are federal; every other type is not an NPDES permit: "(Non-NPDES)" in its own
# words (SIN, IIU), no permit (UFT "Unpermitted Facility") or a record associated with a permit and not itself one
# (APR "Associated Permit Record"); and a coverage under a "State Issued Master General Permit (Non-NPDES)" (SNN) is
# coverage under state law. The site says of a record of this file that it holds a federal discharge permit unless it
# carries the mark of an unpermitted facility record (UNPERMITTED_ID), so a row of another type, or such a coverage, is
# left out, counted by its words (farm_permits.permit_class); an unpermitted facility record (UFT) is kept, marked.
TYPE, MASTER, FEDERAL, NOT_FEDERAL = (farm_permits.TYPE, farm_permits.MASTER_TYPES, farm_permits.FEDERAL,
                                      farm_permits.NOT_FEDERAL)
# the current version's dates, under EPA's element names in words
DATES = (("ORIGINAL_ISSUE_DATE", "Original issue date"), ("ISSUE_DATE", "Issue date"),
         ("EFFECTIVE_DATE", "Effective date"), ("EXPIRATION_DATE", "Expiration date"),
         ("RETIREMENT_DATE", "Retirement date"), ("TERMINATION_DATE", "Termination date"))
US_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
KEY = farm_permits.KEY
FRS = re.compile(r"\d{12}")
COUNTY = re.compile(r"[A-Z]{2}\d{3}|\d{5}")   # "NY001": the state's letters and the county's FIPS digits
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)")
PLACEHOLDER = re.compile(r"(?:address\s+)?(?:unknown|unk|tbd|n/?a|none|not\s+available|not\s+applicable|"
                         r"no\s+address|[-.?0]+)", re.IGNORECASE)

COMPONENT_COLUMNS = ("EXTERNAL_PERMIT_NMBR", "COMPONENT_TYPE_CODE", "COMPONENT_TYPE_DESC")
PERMIT_COLUMNS = ("EXTERNAL_PERMIT_NMBR", "VERSION_NMBR", "PERMIT_TYPE_CODE", "PERMIT_STATUS_CODE", "PERMIT_NAME",
                  "STATE_WATER_BODY_NAME", "MASTER_EXTERNAL_PERMIT_NMBR", *(c for c, _ in DATES),
                  "FACILITY_TYPE_INDICATOR")    # the last for the farm permit set's sewage plant rule alone, never kept
FACILITY_COLUMNS = ("NPDES_ID", "FACILITY_UIN", "FACILITY_NAME", "LOCATION_ADDRESS", "CITY", "COUNTY_CODE",
                    "STATE_CODE", "GEOCODE_LATITUDE", "GEOCODE_LONGITUDE")
# read beside them for one comparison only (street_part), never kept; facility rows that differ in it alone still agree
FACILITY_ZIP = "ZIP"
# text cells blanked when one reads as a telephone number or an e-mail address (keys, codes and numbers have rules)
PERMIT_TEXT = ("PERMIT_NAME", "STATE_WATER_BODY_NAME")
FACILITY_TEXT = ("FACILITY_NAME", "LOCATION_ADDRESS", "CITY")

ADDRESS_MAIL_ONLY = "addresses that receive mail only, left out with their town"
BY_CODE = "operations by a livestock industry code (no CAFO component)"
BY_MASTER = "operations by a general permit for feeding operations (no CAFO component)"
TOWN_LEFT_OUT = "addresses that ended with the record's own town, state and ZIP code, kept to the street part"
# EPA's records of operations without a federal discharge permit (the module docstring): the link id that marks them,
# the reader's note that counts them, and the words a UFT row with a status code is left out under
UNPERMITTED_ID = "unpermitted_facility"
UNPERMITTED_NOTE = "operations without a federal discharge permit (EPA's unpermitted facility records)"
UNPERMITTED_WITH_STATUS = "unpermitted facility records with a permit status code"


# ------------------------------------------------------------------ the archive by ranges

def _url(archive: dict | None, url: str | None = None) -> str:
    """The archive's address: the one given, else the one its directory was read from, else ZIP_URL (another
    reader of EPA's downloads reads a second archive, EPA's case download, with the same code)."""
    return url or (archive or {}).get("url") or ZIP_URL


def _range_key(start: int, end: int | None, url: str = ZIP_URL) -> str:
    """The range as first asked, which is asked once more at most in a run (ctx.asked_twice)."""
    return f"{url} bytes=-{start}" if end is None else f"{url} bytes={start}-{end}"


def _may_ask_again(ctx, key: str, failure: ReadError) -> bool:
    """True when a range may be asked once more after this failure: a failure of the network (RETRY_KINDS), the range
    not asked again before in the run, and a request left in the budget (else the first failure is the read's, with no
    pause)."""
    return failure.kind in RETRY_KINDS and key not in ctx.asked_twice and not ctx.meter.spent


def _condition(archive: dict | None) -> dict:
    """The header that makes a range request fail when the archive changed: If-Match with the archive's ETag (a strong
    one only), else If-Unmodified-Since with its Last-Modified; {} when it gives neither."""
    if archive and archive.get("etag") and not archive["etag"].startswith("W/"):
        return {"If-Match": archive["etag"]}
    if archive and archive.get("last_modified"):
        return {"If-Unmodified-Since": archive["last_modified"]}
    return {}


def _get(ctx, start: int, end: int | None, archive: dict | None = None, again: str | None = None,
         url: str | None = None):
    """One range request through the shared transport, PAUSE_S after the previous one, counted. end None asks for the
    archive's last `start` bytes (a suffix range). again: the range's key (_range_key) when this is the range's second
    request, which follows RETRY_PAUSE_S (the caller's) instead and is counted in ctx.asked_twice. url: the archive's
    address (_url)."""
    from http_fallback import BotCheck
    if again is None and ctx.meter.requests:
        ctx.sleep(PAUSE_S)
    if not ctx.meter.take():
        raise ReadError("budget", "the source's request budget for the run is spent")
    if again is not None:
        ctx.asked_twice.add(again)      # counted once the second request is taken from the budget
    headers = {**HEADERS, "Accept": "*/*", "Accept-Encoding": "identity",
               "Range": f"bytes=-{start}" if end is None else f"bytes={start}-{end}", **_condition(archive)}
    try:
        r = http_get(_url(archive, url), get=ctx.get or requests.get, source_id=ctx.source_id, headers=headers,
                     timeout=(20, 300), stream=True, allow_redirects=False, request_budget=ctx.meter)
    except BotCheck as e:
        raise ReadError("bot_check", "the host answered a bot check; not retried") from e
    except NETWORK_ERRORS as e:
        raise request_failed(e) from e
    except ReadError:
        raise
    except Exception as e:      # the transport's own fault: a fixed kind of its own, apart from a reader's (error)
        raise ReadError("transport", "the transport stopped on an unexpected error", raised_at(e)) from e
    if r.status_code == 412:
        r.close()
        raise ReadError("refused", "the archive changed during the read")
    if r.status_code in RETRY_STATUS:
        r.close()
        raise ReadError("server_error", f"the source answered HTTP {r.status_code} to a range request")
    if r.status_code != 206:
        r.close()
        raise ReadError("refused", f"the source answered HTTP {r.status_code} to a range request")
    return r


def _ask(ctx, start: int, end: int | None, archive: dict | None = None, url: str | None = None):
    """_get, and the range asked once more, whole, after a request that failed on the network (_may_ask_again)."""
    key = _range_key(start, end, _url(archive, url))
    try:
        return _get(ctx, start, end, archive, url=url)
    except ReadError as e:
        if not _may_ask_again(ctx, key, e):
            raise
    ctx.sleep(RETRY_PAUSE_S)
    return _get(ctx, start, end, archive, again=key, url=url)


def _content_range(r) -> tuple[int, int, int]:
    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", (r.headers.get("Content-Range") or "").strip())
    if not m:
        raise ReadError("malformed", "the range answer names no byte range")
    a, b, size = (int(x) for x in m.groups())
    if not (0 <= a <= b < size <= ARCHIVE_MAX):
        raise ReadError("malformed", "the range answer's byte range is not within the archive")
    return a, b, size


def _exactly(r, start: int, end: int, size: int):
    """The answer r when its Content-Range is exactly start-end of an archive of `size` bytes; else it is closed and
    the read fails."""
    try:
        if _content_range(r) != (start, end, size):
            raise ReadError("malformed", "the range answer is not the range asked for")
    except ReadError:
        r.close()
        raise
    return r


def _received(ctx, r, start: int, end: int, size: int, archive: dict, key: str, piece_size: int):
    """The bytes of the range start-end, as they are received from the answer r, each byte once. When the answer is
    cut on the network (RETRY_KINDS) and the range may be asked once more (_may_ask_again), the rest is asked for
    after RETRY_PAUSE_S: from the first byte not yet received to the range's own end, an answer that must be exactly
    that range; its failure is the read's. The rest is asked only with a condition that fails it when the archive
    changed (_condition: a strong ETag or a Last-Modified), so bytes of two versions are never joined; with neither,
    the cut is the read's failure. An answer longer than its range fails the read; one that ends short without a
    network error ends here (the caller judges it)."""
    got = 0
    while True:
        try:
            try:
                for piece in r.iter_content(piece_size):
                    if got + len(piece) > end - start + 1:
                        raise ReadError("malformed", "the range answer is longer than the range")
                    got += len(piece)
                    ctx.meter.bytes += len(piece)
                    yield piece
                return
            finally:
                r.close()
        except NETWORK_ERRORS as e:     # cut or timed out while the answer was read
            cut = request_failed(e)
            if start + got > end or not _condition(archive) or not _may_ask_again(ctx, key, cut):
                raise cut from e
        ctx.sleep(RETRY_PAUSE_S)
        r = _exactly(_get(ctx, start + got, end, archive, again=key), start + got, end, size)


def _body(ctx, r, start: int, end: int, size: int, archive: dict, key: str) -> bytes:
    """The whole answer of a small range (the tail, the directory): exactly its bytes, start to end (_received)."""
    data = b"".join(_received(ctx, r, start, end, size, archive, key, 1 << 16))
    if len(data) != end - start + 1:
        raise ReadError("malformed", "the range answer is shorter than the range")
    return data


def http_time(v) -> str | None:
    """An HTTP date (Last-Modified) as a UTC time, or None."""
    try:
        t = parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        return None
    if t is None or t.tzinfo is None:
        return None
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Tail(io.RawIOBase):
    """The archive as zipfile sees it: its size, with only the bytes from `offset` on known."""

    def __init__(self, size: int, offset: int, data: bytes):
        self.size, self.offset, self.data, self.pos = size, offset, data, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def readinto(self, b):
        if self.pos >= self.size:
            return 0
        if self.pos < self.offset:
            raise _Before(self.pos)
        piece = self.data[self.pos - self.offset:self.pos - self.offset + len(b)]
        b[:len(piece)] = piece
        self.pos += len(piece)
        return len(piece)


class _Before(Exception):
    def __init__(self, pos):
        super().__init__("before the tail")
        self.pos = pos


def directory(size: int, offset: int, data: bytes) -> dict:
    """{member name: ZipInfo} from the archive's last bytes; _Before(pos) when the directory begins before them."""
    try:
        with zipfile.ZipFile(_Tail(size, offset, data)) as z:
            return {i.filename: i for i in z.infolist()}
    except _Before:
        raise
    except (zipfile.BadZipFile, ValueError, OSError, struct.error, EOFError) as e:
        raise ReadError("malformed", "the archive's directory could not be read") from e


def archive_info(ctx, url: str = ZIP_URL) -> dict:
    """{size, etag, last_modified, source_updated, members, url}: one suffix range (two when the directory is longer).
    url: the archive's address (ZIP_URL, the ICIS-NPDES download, unless another is given)."""
    r = _ask(ctx, TAIL_BYTES, None, url=url)
    try:
        a, b, size = _content_range(r)
        if b != size - 1:
            raise ReadError("malformed", "the suffix range does not end at the archive's end")
        info = {"size": size, "etag": (r.headers.get("ETag") or "").strip() or None,
                "last_modified": (r.headers.get("Last-Modified") or "").strip() or None, "url": url}
        if not (info["etag"] or info["last_modified"]):     # before the body: the rest of a cut tail is asked by it
            raise ReadError("malformed", "the archive gives neither an ETag nor a Last-Modified date")
    except ReadError:
        r.close()
        raise
    data = _body(ctx, r, a, b, size, info, _range_key(TAIL_BYTES, None, url))
    try:
        members = directory(size, a, data)
    except _Before as before:
        if a - before.pos > CHUNK_BYTES:
            raise ReadError("too_large", "the archive's directory is larger than one range") from None
        r2 = _exactly(_ask(ctx, before.pos, a - 1, info), before.pos, a - 1, size)
        data = _body(ctx, r2, before.pos, a - 1, size, info, _range_key(before.pos, a - 1, url)) + data
        try:
            members = directory(size, before.pos, data)
        except _Before:
            raise ReadError("malformed", "the archive's directory could not be read") from None
    info["members"] = members
    info["source_updated"] = http_time(info["last_modified"])
    return info


class _Stream(io.RawIOBase):
    """Bytes from a generator, for io.TextIOWrapper."""

    def __init__(self, gen):
        self.gen, self.rest = gen, b""

    def readable(self):
        return True

    def readinto(self, b):
        while not self.rest:
            try:
                self.rest = next(self.gen)
            except StopIteration:
                return 0
        n = min(len(b), len(self.rest))
        b[:n] = self.rest[:n]
        self.rest = self.rest[n:]
        return n


def member_bytes(ctx, archive: dict, name: str):
    """The member unpacked, piece by piece, from ranges of at most CHUNK_BYTES; its CRC-32 and size checked."""
    zi = archive["members"].get(name)
    if zi is None:
        raise ReadError("columns", "the archive holds no member the reader reads")
    if zi.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED) or zi.flag_bits & 0x1:
        raise ReadError("malformed", "a member is packed in a form the reader does not read")
    if zi.file_size > MEMBER_MAX:
        raise ReadError("too_large", "a member unpacked is larger than the reader's limit")
    start = zi.header_offset
    stop = min(start + 30 + len(zi.orig_filename.encode("utf-8")) + LOCAL_EXTRA_MAX + zi.compress_size,
               archive["size"]) - 1
    inflate = zlib.decompressobj(-15) if zi.compress_type == zipfile.ZIP_DEFLATED else None
    head, data_at, left = b"", None, zi.compress_size
    crc, out = 0, 0
    pos = start
    while pos <= stop and left > 0:
        end = min(pos + CHUNK_BYTES - 1, stop)
        r = _exactly(_ask(ctx, pos, end, archive), pos, end, archive["size"])
        # the range's bytes in order, each once, a cut answer followed by the rest of the range (_received): what was
        # passed to the inflater is never passed again
        pieces = _received(ctx, r, pos, end, archive["size"], archive, _range_key(pos, end, _url(archive)), 1 << 20)
        got = 0
        try:
            for piece in pieces:
                got += len(piece)
                if data_at is None:
                    head += piece
                    if len(head) < 30:
                        continue
                    sig, n_name, n_extra = struct.unpack("<I22xHH", head[:30])
                    if sig != 0x04034B50:
                        raise ReadError("malformed", "a member's local header is not where the directory says")
                    if n_extra > LOCAL_EXTRA_MAX:
                        raise ReadError("malformed", "a member's local header is longer than the reader reads")
                    data_at = 30 + n_name + n_extra
                    if len(head) < data_at:
                        data_at = None
                        continue
                    piece, head = head[data_at:], b""
                piece = piece[:left]
                left -= len(piece)
                if not piece:
                    continue
                chunk = inflate.decompress(piece) if inflate else piece
                if chunk:
                    crc, out = zlib.crc32(chunk, crc), out + len(chunk)
                    if out > zi.file_size:
                        raise ReadError("malformed", "a member unpacks to more than its stated size")
                    yield chunk
        except zlib.error as e:
            raise ReadError("malformed", "a member could not be unpacked") from e
        finally:
            pieces.close()
        if got != end - pos + 1 and left > 0:
            raise ReadError("malformed", "the range answer is shorter than the range")
        pos = end + 1
    if inflate:
        try:
            tail = inflate.flush()
        except zlib.error as e:
            raise ReadError("malformed", "a member could not be unpacked") from e
        if tail:
            crc, out = zlib.crc32(tail, crc), out + len(tail)
            yield tail
        if not inflate.eof:
            raise ReadError("malformed", "a member's packed data ends early")
    if left or out != zi.file_size or crc != zi.CRC:
        raise ReadError("malformed", "a member's size or check sum differs from the archive's directory")


def member_rows(ctx, archive: dict, name: str, columns: tuple, keep):
    """(rows kept as {column: cell} of `columns`, rows read): every row of the member is read (quoting strict, each
    row with the header's cells); keep(row) chooses the rows kept."""
    text = io.TextIOWrapper(io.BufferedReader(_Stream(member_bytes(ctx, archive, name)), 1 << 20),
                            encoding="utf-8-sig", newline="")
    try:
        reader = csv.reader(text, strict=True)
        head = next(reader, None)
        if not head or not all(head) or len(set(head)) != len(head):
            raise ReadError("columns", "a member's header has a blank or repeated column")
        if not set(columns) <= set(head):
            raise ReadError("columns", "a column the reader uses is missing")
        at = [head.index(c) for c in columns]
        kept, n = [], 0
        for cells in reader:
            if len(cells) != len(head):
                raise ReadError("malformed", "a row's cells do not match the header")
            n += 1
            row = {c: cells[i] for c, i in zip(columns, at)}
            if keep(row):
                kept.append(row)
    except csv.Error as e:
        raise ReadError("malformed", "a member's quoting is malformed") from e
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "a member is not UTF-8 text") from e
    return kept, n


# ------------------------------------------------------------------ records

def date_in_words(v: str) -> tuple[str | None, bool]:
    """(the date as YYYY-MM-DD, True) from MM/DD/YYYY; (as written, False) for another form; (None, True) for none."""
    v = as_written(v)
    if v is None:
        return None, True
    m = US_DATE.fullmatch(v)
    if m:
        mm, dd, yyyy = m.groups()
        try:
            datetime(int(yyyy), int(mm), int(dd))
            return f"{yyyy}-{mm}-{dd}", True
        except ValueError:
            pass
    return v, False


def place(v: str) -> str | None:
    """An address or town as written; a placeholder is none."""
    v = as_written(v)
    return None if v is None or PLACEHOLDER.fullmatch(v.strip()) else v


def _folded(v: str) -> str:
    return " ".join(v.split()).casefold()


def street_part(address: str | None, town: str | None, state: str, zip_code: str | None) -> str | None:
    """The street part of an address cell that ends with the record's own town, state and ZIP code: the cell, compared
    without case and with single spaces, ends with ", <town>, <state> <ZIP>" and something comes before it; that part is
    kept as written. None for any other cell (it is kept as written)."""
    if not (address and town and state and zip_code and zip_code.strip()):
        return None
    end = _folded(f", {town}, {state} {zip_code}")
    for i, ch in enumerate(address):
        if ch == "," and _folded(address[i:]) == end:
            return address[:i].rstrip() or None      # the cell's own text before the comma that begins the ending
    return None


def coordinate(v: str):
    v = (v or "").strip()
    if not v:
        return None
    if not NUMBER.fullmatch(v):
        return ...
    return float(v)


def facility_point(f: dict) -> tuple[tuple[float, float] | None, bool]:
    """(the facility's point as (lat, lon) or None, True when the cells are no point): GEOCODE_LATITUDE and
    GEOCODE_LONGITUDE, a pair that is not two numbers, or 0 and 0, being no point. Every point this reader keeps, of
    its own records or for another list (POINTS), comes from here."""
    la, lo = coordinate(f["GEOCODE_LATITUDE"]), coordinate(f["GEOCODE_LONGITUDE"])
    if la is ... or lo is ... or (la is None) != (lo is None) or (la == 0 and lo == 0):
        return None, True
    return (None, False) if la is None else ((la, lo), False)


def record(key: str, state: str, p: dict, f: dict | None, read_at: str, source_updated: str | None,
           counts: dict, unpermitted: bool = False) -> dict:
    """The record of a permit (an NPDES permit type), or with unpermitted True of EPA's unpermitted facility record (the
    module docstring: no permit line, EPA's type words as its type, no status, the number under UNPERMITTED_ID)."""
    words, status = (None, "not_stated") if unpermitted else STATUS[p["PERMIT_STATUS_CODE"]]
    kind = TYPE[p["PERMIT_TYPE_CODE"]]
    name = (as_written(f["FACILITY_NAME"]) if f else None) or as_written(p["PERMIT_NAME"])
    address = town = None
    lat = lon = None
    links = {UNPERMITTED_ID: key} if unpermitted else {"npdes_permit": key}
    if f:
        address, town = place(f["LOCATION_ADDRESS"]), place(f["CITY"])
        street = street_part(address, town, state, f.get(FACILITY_ZIP))
        if street is not None:
            address = street
            counts[TOWN_LEFT_OUT] = counts.get(TOWN_LEFT_OUT, 0) + 1
        if po_box(address):
            address = town = None
            counts[ADDRESS_MAIL_ONLY] = counts.get(ADDRESS_MAIL_ONLY, 0) + 1
            counts["points beside an address that receives mail only"] = (
                counts.get("points beside an address that receives mail only", 0)
                + bool(as_written(f["GEOCODE_LATITUDE"])))
        pair, bad = facility_point(f)
        if bad:
            counts["points that are not a pair of numbers, or zero"] = (
                counts.get("points that are not a pair of numbers, or zero", 0) + 1)
        elif pair:
            lat, lon = pair
        if FRS.fullmatch(f["FACILITY_UIN"] or ""):
            links["frs_id"] = f["FACILITY_UIN"]
        if COUNTY.fullmatch(f["COUNTY_CODE"] or ""):
            links["county_code"] = f["COUNTY_CODE"]
    master = as_written(p["MASTER_EXTERNAL_PERMIT_NMBR"])
    if master and KEY.fullmatch(master):
        links["master_general_permit"] = master
    dates = {}
    for col, label in DATES:
        d, ok = date_in_words(p[col])
        if d is not None:
            dates[label] = d
            if not ok:
                counts["dates kept as written (not MM/DD/YYYY)"] = counts.get("dates kept as written (not MM/DD/YYYY)", 0) + 1
    has_point = lat is not None
    box = STATE_BOX.get(state)                 # a state with no box: the shared record check refuses the record
    outside = bool(box) and has_point and -90 <= lat <= 90 and -180 <= lon <= 180 and not (
        box[0] <= lon <= box[2] and box[1] <= lat <= box[3])
    rec = operation(
        SOURCE_ID, key, state,
        name_as_written=name, address_as_written=address, address_basis="location" if address else None,
        town_as_written=town, county_as_written=None,
        lat=lat, lon=lon, point_basis="epa_facility" if has_point else "none",
        point_outside_box=True if outside else None,
        permits=[] if unpermitted else [
            {k: v for k, v in {"number": key, "kind_as_written": kind, "status_as_written": words}.items() if v}],
        type_as_written=kind if unpermitted else None,
        status_as_written=words, dates_as_written=dates,
        receiving_water_as_written=p["STATE_WATER_BODY_NAME"], record_url=None, link_ids=links,
        source_updated=source_updated, read_at=read_at,
        norm={"family": "not_stated", "status": status, "class_as_listed": None})
    return rec


def _agree(rows: list[dict], columns) -> bool:
    return len({tuple(as_written(r[c]) for c in columns) for r in rows}) == 1


def build(components: list[dict], permits: list[dict], facilities: list[dict], read_at: str,
          source_updated: str | None = None, codes: dict | None = None) -> tuple[list[dict], dict, dict, list, dict]:
    """(records, dropped by reason, notes, withheld keys, per-state counts) from the members' rows of the farm permit
    set (operations.farm_permits: the CAFO component, coverages under general permits for feeding operations, and the
    livestock-coded permits it keeps; codes from farm_permits.industry_codes, none for the component alone);
    independent of row order. Raises when a CAF permit has no current version, or a status or type code is unknown."""
    for p in permits:                # every version's codes first: a version that decides nothing included
        if p["PERMIT_STATUS_CODE"] not in STATUS:
            raise UnknownWord("status code (PERMIT_STATUS_CODE)")
        if p["PERMIT_TYPE_CODE"] not in TYPE:
            raise UnknownWord("permit type code (PERMIT_TYPE_CODE)")
    sel = farm_permits.Selection(components, codes)
    verdicts = sel.decide(permits)
    ids = {k for k, v in verdicts.items() if v is None}
    dropped, counts, withheld = {}, {}, []

    def drop(why, n=1):
        dropped[why] = dropped.get(why, 0) + n

    for v in verdicts.values():
        if v is not None:
            drop(v)
    current, earlier = {}, 0
    for p in permits:
        k = p["EXTERNAL_PERMIT_NMBR"]
        if k not in ids:
            continue
        if p["VERSION_NMBR"].strip() == "0":
            current.setdefault(k, []).append(p)
        else:
            earlier += 1
    fac = {}
    for f in facilities:
        if f["NPDES_ID"] in ids:
            fac.setdefault(f["NPDES_ID"], []).append(f)
    missing = ids - set(current)
    if missing:
        raise ReadError("count_mismatch", f"{len(missing)} CAFO permits have no current version in the permit file")
    out = []
    p_used = ("PERMIT_TYPE_CODE", "PERMIT_STATUS_CODE", "PERMIT_NAME", "STATE_WATER_BODY_NAME",
              "MASTER_EXTERNAL_PERMIT_NMBR", *(c for c, _ in DATES))
    for k in sorted(ids):
        if not KEY.fullmatch(k):
            drop("key outside its pattern")
            continue
        ps, fs = current[k], fac.get(k, [])
        if not _agree(ps, p_used) or (fs and not _agree(fs, FACILITY_COLUMNS)):
            withheld.append(k)
            continue
        p, f = ps[0], (dict(fs[0]) if fs else None)
        if f is not None and len({_folded(x.get(FACILITY_ZIP) or "") for x in fs}) != 1:
            f[FACILITY_ZIP] = None              # the rows give different ZIP codes: none to compare an address with
        cls, words = farm_permits.permit_class(p, sel.master_type(p["MASTER_EXTERNAL_PERMIT_NMBR"]))
        unpermitted = cls == farm_permits.UNPERMITTED
        if unpermitted and p["PERMIT_STATUS_CODE"].strip():
            drop(UNPERMITTED_WITH_STATUS)
            continue
        if cls != farm_permits.NPDES and not unpermitted:
            drop(words)            # EPA's fixed words for the type (TYPE), never a raw cell
            continue
        st = (f["STATE_CODE"].strip() if f else "") or k[:2]
        if st not in JURISDICTIONS:
            drop("outside the fifty states, the District of Columbia and Puerto Rico")
            continue
        if f and st != k[:2]:
            counts["facility state differs from the permit number's letters"] = (
                counts.get("facility state differs from the permit number's letters", 0) + 1)
        if not f:
            counts["permits with no facility row (state from the permit number)"] = (
                counts.get("permits with no facility row (state from the permit number)", 0) + 1)
        (p,), n_p = blank_contact_cells([p], PERMIT_TEXT)
        fb, n_f = blank_contact_cells([f], FACILITY_TEXT) if f else ([None], 0)
        counts[CONTACT_NOTE] = counts.get(CONTACT_NOTE, 0) + n_p + n_f
        out.append(record(k, st, p, fb[0], read_at, source_updated, counts, unpermitted))
        if unpermitted:
            counts[UNPERMITTED_NOTE] = counts.get(UNPERMITTED_NOTE, 0) + 1
        if k not in sel.caf:
            why = BY_CODE if k in sel.coded and not sel.farm_master(p["MASTER_EXTERNAL_PERMIT_NMBR"].strip()) else BY_MASTER
            counts[why] = counts.get(why, 0) + 1
    if withheld:
        drop("permits whose rows disagree", len(withheld))
    notes = {**counts, "earlier permit versions not kept": earlier,
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, sorted(withheld), by_state(out)


def by_state(records: list[dict]) -> dict:
    """{state: {"permits", "in_force", "not_in_force", "not_stated", "with_point", "in_force_with_point",
    "unpermitted", "unpermitted_with_point"}}: "permits" counts every record, the unpermitted facility records among
    them (unpermitted)."""
    t = {}
    for r in records:
        s = t.setdefault(r["state"], {"permits": 0, "in_force": 0, "not_in_force": 0, "not_stated": 0,
                                       "with_point": 0, "in_force_with_point": 0, "unpermitted": 0,
                                       "unpermitted_with_point": 0})
        s["permits"] += 1
        s["unpermitted"] += unpermitted(r)
        s["unpermitted_with_point"] += unpermitted(r) and r["lat"] is not None
        live = r["norm"]["status"] == "in_force"
        s[r["norm"]["status"]] += 1
        s["with_point"] += r["lat"] is not None
        s["in_force_with_point"] += live and r["lat"] is not None
    return dict(sorted(t.items()))


# ------------------------------------------------------------------ points for other lists' permit numbers

# The lists that give no point of their own and whose source file says points_from_epa: true (data/sources/<id>.yaml)
# ask this reader for EPA's facility point of each federal permit number their last accepted read holds
# (link_ids.npdes_permit). Of EPA's rows for those numbers only these cells are kept, nothing else: the permit number and
# its version (to find the current version, VERSION_NMBR 0, as for the reader's own records) and the facility's point
# (facility_point). operations.base saves the answer as us-epa-icis-cafo.points.json; the export gives the point to a
# record with no point of its own (export/operations.py, epa_points).
ASKED_PERMIT_COLUMNS = ("EXTERNAL_PERMIT_NMBR", "VERSION_NMBR")
ASKED_FACILITY_COLUMNS = ("NPDES_ID", "GEOCODE_LATITUDE", "GEOCODE_LONGITUDE")
ASKED_NOTE = "permit numbers asked for by lists that give no point"
ANSWERED_NOTE = "permit numbers asked for given a point"


def asking_sources(sources_dir=None) -> list[str]:
    """The source ids of the readers (operations.base.READERS) whose source file says points_from_epa: true."""
    import importlib

    import yaml

    from common import DATA_DIR
    from operations import base
    folder = sources_dir or DATA_DIR / "sources"
    out = []
    for name in base.READERS:
        sid = importlib.import_module(f"operations.{name}").SOURCE_ID
        if sid == SOURCE_ID:
            continue
        try:
            reg = yaml.safe_load((folder / f"{sid}.yaml").read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            continue
        if isinstance(reg, dict) and reg.get("points_from_epa") is True:
            out.append(sid)
    return sorted(out)


def unpermitted(rec) -> bool:
    """True for EPA's record of an operation without a federal discharge permit: a record of this source whose link_ids
    holds its number under UNPERMITTED_ID (the module docstring). The export's count and drawing rule and the site read
    this mark; no text field decides it."""
    links = rec.get("link_ids") if isinstance(rec, dict) else None
    return (isinstance(links, dict) and rec.get("source_id") == SOURCE_ID
            and isinstance(links.get(UNPERMITTED_ID), str) and bool(KEY.fullmatch(links[UNPERMITTED_ID])))


def permit_numbers(rec) -> list[str]:
    """A record's federal permit numbers (link_ids.npdes_permit, one or a list), each of the federal form."""
    v = (rec.get("link_ids") or {}).get("npdes_permit") if isinstance(rec, dict) and isinstance(
        rec.get("link_ids"), dict) else None
    vs = [v] if isinstance(v, str) else v if isinstance(v, list) else []
    return list(dict.fromkeys(n for n in vs if isinstance(n, str) and KEY.fullmatch(n)))


def asked_permits(docs: dict, sources=None) -> frozenset:
    """The permit numbers held by the last accepted read (<source_id>.json) of each asking list; a list with no saved
    read asks for nothing."""
    out = set()
    for sid in (asking_sources() if sources is None else sources):
        doc = docs.get(f"{sid}.json")
        if isinstance(doc, dict) and isinstance(doc.get("operations"), list):
            for r in doc["operations"]:
                out.update(permit_numbers(r))
    return frozenset(out)


def epa_points(asked, permits: list[dict], facilities: list[dict]) -> dict:
    """{permit number: [lat, lon] or None} for every number asked: the facility point of a permit that has a current
    version (VERSION_NMBR 0) and whose facility rows agree on the point; None where EPA gives none."""
    current = {p["EXTERNAL_PERMIT_NMBR"] for p in permits if p["VERSION_NMBR"].strip() == "0"}
    fac = {}
    for f in facilities:
        fac.setdefault(f["NPDES_ID"], []).append(f)
    out = {}
    for k in sorted(asked):
        fs = fac.get(k, [])
        pair = None
        if k in current and fs and _agree(fs, ASKED_FACILITY_COLUMNS):
            pair, _bad = facility_point(fs[0])
        out[k] = [pair[0], pair[1]] if pair and -90 <= pair[0] <= 90 and -180 <= pair[1] <= 180 else None
    return out


# ------------------------------------------------------------------ the reader

def probe(ctx) -> dict:
    """The archive's Last-Modified (the change probe) and its directory, kept for the read."""
    info = archive_info(ctx)
    return {"source_updated": info["source_updated"], "archive": info}


def read(ctx, probed: dict) -> ReadResult:
    archive = probed.get("archive") or archive_info(ctx)
    # the farm permit set first (operations.farm_permits): the two code members (twice each), then the components
    codes = farm_permits.read_codes(ctx, archive, member_rows)
    numbers = farm_permits.coded(codes)
    components, _n = member_rows(ctx, archive, COMPONENTS, COMPONENT_COLUMNS,
                                 lambda c: farm_permits.keep_component(c, numbers))
    sel = farm_permits.Selection(components, codes)
    if not sel.caf:
        raise ReadError("empty", "the components file names no CAFO permit")
    asked = ctx.asked
    asked_p, asked_f = [], []

    def keep_permit(p):
        if asked and p["EXTERNAL_PERMIT_NMBR"] in asked:      # only the number and its version (POINTS)
            asked_p.append({c: p[c] for c in ASKED_PERMIT_COLUMNS})
        return sel.keep_permit(p)

    permits, _n = member_rows(ctx, archive, PERMITS, PERMIT_COLUMNS, keep_permit)
    verdicts = sel.decide(permits)
    # every CAF number of the components file and every livestock-coded number is decided, once
    if not (sel.caf <= verdicts.keys() and sel.coded <= verdicts.keys()):
        raise ReadError("count_mismatch", "a number of the components or the code files is not decided")
    ids = {k for k, v in verdicts.items() if v is None}

    def keep_facility(f):
        if asked and f["NPDES_ID"] in asked:                  # only the number and the point (POINTS)
            asked_f.append({c: f[c] for c in ASKED_FACILITY_COLUMNS})
        return f["NPDES_ID"] in ids

    facilities, _n = member_rows(ctx, archive, FACILITIES, (*FACILITY_COLUMNS, FACILITY_ZIP), keep_facility)
    records, dropped, notes, withheld, _states = build(components, permits, facilities, ctx.read_at,
                                                      archive["source_updated"], codes)
    accounted = len(records) + sum(dropped.values())
    if accounted != len(verdicts):
        raise ReadError("count_mismatch", f"{accounted} permits accounted for where the set names {len(verdicts)}")
    points = None
    if asked is not None:
        points = epa_points(asked, asked_p, asked_f)
        notes = {**notes, ASKED_NOTE: len(points), ANSWERED_NOTE: sum(1 for v in points.values() if v)}
    return ReadResult(records=records, stated_count=len(verdicts), rows_read=len(sel.caf | sel.coded), dropped=dropped,
                      source_updated=archive["source_updated"], notes=notes, withheld=withheld, points=points)
