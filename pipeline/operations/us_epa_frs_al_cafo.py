"""EPA's Facility Registry Service, Alabama's state file: the registrations with the concentrated animal feeding
operation interest -> data/build/operations/us-epa-frs-al-cafo.json.

Source (registry us-epa-frs-al-cafo; public, no sign-in, no key; U.S. government data)
  ZIP_URL, Alabama's "state combined" archive on EPA's page "EPA State Combined CSV Download Files" (PAGE, "Last updated
  on April 30, 2026", read 2026-12-24), which says: "Complete documentation of the CSV file is included within the zip
  archive." That documentation is the archive's member DOCUMENTATION, "Facility Registry System State CSV Download File
  Descriptions", Version 1.1.1, November 13, 2012 (read 2026-12-24): the field meanings quoted below are its words. The
  Facility Registry Service (FRS) is EPA's registry of facilities, each with a registry identifier (REGISTRY_ID), linked
  to the records the agency's and states' program systems hold for it. Alabama's Department of Environmental
  Management (ADEM) registers concentrated animal feeding operations under its Admin. Code chapter 335-6-7; EPA's
  registry holds a copy of those registrations as records of its NPDES program system (EPA's FRS Data Sources page:
  "The NPDES module of the Compliance Information System (ICIS) tracks surface water permits issued under the Clean
  Water Act"). The list is EPA's copy, and its statuses are the copy's: ADEM's own list sits behind a bot check.

A run, two requests: the change probe asks for the archive's first byte (a range request, PROBE_RANGE) and reads its
Last-Modified; an unchanged date, reader version and last good read mean no read (operations.base). The read is one GET
of the whole archive (24,640,053 bytes on 2026-12-24) through operations.base.fetch, held to MAX_BYTES. EPA's host
answered from two servers on 2026-12-24 whose copies of the archive (24,640,053 bytes each) carry Last-Modified times
1 minute 45 seconds apart (Dec. 8, 2026, 14:27:02 and 14:28:47 GMT): a probe that reaches the other server reads the
archive whole again.
The probe's request that fails on the network is asked once more by operations.base's rule (RETRY_KINDS, RETRY_PAUSE_S,
once in a run, counted in ctx.asked_twice); fetch does the same for the archive.

The archive is opened with zipfile and only the four members below are read, each whole, row by row, so that zipfile
checks its CRC-32 at the member's end (a member whose check sum differs fails the read); a member that is missing,
encrypted, packed in another way or stated larger than MEMBER_MAX fails it too. The contact, organization, mailing
address and alternative name members (and the SIC, supplemental interest and program GIS members) are never opened.
Each member's header must hold every column the reader uses (COLUMNS), and every row the header's number of cells.
  INTEREST  AL_ENVIRONMENTAL_INTEREST_FILE.CSV ("The environmental permits and regulatory programs that apply to the
            facility site"): the rows of INTEREST_TYPE "CONCENTRATED ANIMAL FEEDING OPERATION" ("The environmental
            permit or regulatory program that applies to the facility site") and PGM_SYS_ACRNM "NPDES" ("The
            abbreviated name that represents the name of an information management system for an environmental
            program"). Their distinct PGM_SYS_ID ("The identification number, such as the permit number, assigned by
            an information management system that represents a facility site") are the registrations: the count the
            read is checked against. Rows of the interest under another program system are not read (counted).
  PROGRAM   AL_PROGRAM_FILE.CSV ("The facility data provided by the programs"): the NPDES rows of those ids.
  FACILITY  AL_FACILITY_FILE.CSV ("Basic identification information for a facility site, including the facility
            registry identifier, geographic address, geopolitical descriptors, and geospatial data"): the rows of the
            registrations' REGISTRY_ID.
  NAICS     AL_NAICS_FILE.CSV: the NPDES rows of those ids under the same interest type.

The count check: every distinct id is accounted for, as an operation, a row left out by reason (dropped) or a key
withheld.

Record (operations/schema.py), one per registration id
  source_key  PGM_SYS_ID as written (KEY: two letters and seven letters or digits, "ALA000123" form; 1,693 ALA and six
              digits, 32 ALAD and five digits, 1 ALD and six digits on 2026-12-24). A key outside KEY is left out,
              counted, and never logged.
  name        the program row's PRIMARY_NAME ("The public or commercial name of a facility site"), the name the
              program gives with this id: two registrations that share one registry site (8 sites on 2026-12-24) keep
              their own names. Where the id has no program row or its name is blank, the facility row's PRIMARY_NAME
              (the registry site's name), counted. Owner, operator, contact and organization names are in members that
              are never read.
  address     the program row's LOCATION_ADDRESS ("The address that describes the physical (geographic) location of
              the front door or main entrance of a facility site": address_basis location) and CITY_NAME ("The name of
              the city, town, village or other locality ... within whose boundaries (the majority of) the facility site
              is located"), from the same row as the name. Where the cell ends with the row's own town, state and ZIP
              code (", <CITY_NAME> <STATE_CODE> <POSTAL_CODE>", or with a comma after the town, compared without case
              and with single spaces), the address keeps the street part before them only, counted (TOWN_LEFT_OUT);
              any other cell is kept as written. POSTAL_CODE and STATE_CODE are read for that comparison alone. A cell
              that ends with a town other than CITY_NAME (TOWN_ENDING: ", <town>" or ", <town>,", then AL and a ZIP
              code, the start of one where the cell was cut short, or none; the towns compared without case and with
              single spaces) is kept whole as written and the record has no town, counted (OTHER_TOWN): one town in
              the address line (210 cells on 2026-12-24: 207 with a whole ZIP code, 3 with one cut short or none). An
              address holding no digit, and no road word of ROAD after its first word, is no address: left out,
              counted, the town kept (is_address); the rule reads the street part a record would carry, before any
              closing town (TOWN_ENDING). On 2026-12-24 such cells were people's names written where the address goes, a county's
              name and "SOME WHERE IN THE COUNTY". A placeholder ("UNKNOWN") and an address that receives mail only (a
              post office box) are left out by the shared rules (operations.base check_records), which count them.
  county      the program row's COUNTY_NAME ("The name of the U.S. county or county equivalent in which the facility
              site is physically located") as written, and FIPS_CODE ("The code that represents the county or county
              equivalent and the state", "AL049" form) kept as written in link_ids (county_code). Both are blank on 625
              of 1,726 rows (2026-12-24).
  point       the facility row's LATITUDE83 and LONGITUDE83 (the registry's best coordinate for the facility site,
              NAD83 on every row on 2026-12-24), with the registry's own words: COLLECT_DESC ("The text that describes
              the method used to determine the latitude and longitude coordinates": point_method_as_written) and
              REF_POINT_DESC ("The name that identifies the place for which geographic coordinates were established":
              point_words). point_basis by two fixed tables (point_basis): a method whose words name a centroid (a ZIP
              code's or a county's centre, CENTROID) is not the operation's place: no point, point_basis none, the
              method kept, counted. A reference word outside REF_POINT is not_stated, whatever the method, counted. An
              address matching method (METHOD) is address_match; another method word that says how ("UNKNOWN" says
              nothing: METHOD_UNSTATED) is not_stated, counted; otherwise the reference word decides (REF_POINT: the
              entrance point is entrance, the centre site), and with neither word the point is not_stated. A pair that
              is not two numbers, one number without the other, or 0 and 0, is no point (counted). A point outside the
              state's box is kept and noted (schema.STATE_BOX). The point is the registry site's: where a site holds
              two or more registrations, a registration whose published address differs from the facility row's own
              LOCATION_ADDRESS (each one's street part before any closing town, TOWN_ENDING, compared without case and
              with single spaces) gets no point (point_basis none, no method or reference words), counted
              (SHARED_OTHER); a registration or facility row with no street address to compare keeps the point. The
              facility row's LOCATION_ADDRESS is read for this comparison only and is never kept in a record.
  status      the interest row's ACTIVE_STATUS ("The status of the environmental interest at the facility or site") as
              written, in force or not by STATUS, the values measured 2026-12-24: EFFECTIVE and ADMIN CONTINUED in
              force; PENDING, EXPIRED and TERMINATED not in force; a blank is not stated, with no words. Any other value,
              on any row of the interest, fails the read. The status is EPA's copy's: no status is made from a date.
  dates       the interest row's CREATE_DATE, UPDATE_DATE and LAST_REPORTED_DATE, under the documentation's names for
              them (DATES: "A system-generated value that represents the calendar date and time the corresponding
              information was posted to the database", "... was updated in the database", "The most recent date the
              corresponding environmental interest data was reported to the Source of Data"). The file writes them
              DD-MON-YY ("15-APR-26"); each is written YYYY-MM-DD with the year 20YY where that year is not after the
              read's and the day exists (date_in_words); any other cell is kept as written, counted (DATES_KEPT). On
              2026-12-24 every date was DD-MON-YY with a year from 2015 to 2026; LAST_REPORTED_DATE was blank on every
              row of the interest.
  type        the NAICS rows' CODE_DESCRIPTION ("The text that represents a subdivision of an industry") as written:
              one description is type_as_written; two or more are types_as_written, in the order of their codes.
              norm.family from the codes' industry groups (FAMILY_OF: 1121 cattle, 1122 swine, 1123 poultry, 1124, 1125
              and 1129 other; any other code not stated); two families mixed. No NAICS row: no type, family not stated.
  animals     none: the file holds no animal counts.
  permits     none. EPA's documentation calls the id "The identification number, such as the permit number, assigned
              by an information management system"; it names no permit, registration or other kind for it, so the id
              is the record's key and no permit entry is made. link_ids holds no npdes_permit for the same reason.
  record_url  none: the facility file's detail report address is not read.
  link_ids    frs_id (REGISTRY_ID, "The identification number assigned by the EPA Facility Registry System to uniquely
              identify a facility site": twelve digits), county_code (FIPS_CODE), where each is given.

Rows of one id that disagree in a field the record uses (two interest rows, two program rows, a program row of another
registry site, two facility rows of the site, or one NAICS code with two descriptions) are not published: withheld,
counted, named in the log by id. Repeated identical rows are one.

Contact text: every text cell the record uses that reads as a telephone number or an e-mail address
(operations.schema.reads_as_contact) is left blank and counted (operations.base.blank_contact_cells).

Columns read, and no others: INTEREST REGISTRY_ID, PGM_SYS_ACRNM, PGM_SYS_ID, INTEREST_TYPE, ACTIVE_STATUS,
CREATE_DATE, UPDATE_DATE, LAST_REPORTED_DATE; PROGRAM PGM_SYS_ACRNM, PGM_SYS_ID, REGISTRY_ID, PRIMARY_NAME,
LOCATION_ADDRESS, CITY_NAME, COUNTY_NAME, FIPS_CODE, STATE_CODE, POSTAL_CODE; FACILITY REGISTRY_ID, PRIMARY_NAME,
LOCATION_ADDRESS (for the shared site's comparison only), LATITUDE83, LONGITUDE83, COLLECT_DESC, REF_POINT_DESC; NAICS
PGM_SYS_ACRNM, PGM_SYS_ID, INTEREST_TYPE, NAICS_CODE, CODE_DESCRIPTION. Not kept, among the members read: the
interest's start and end dates and their qualifiers, its federal or state flag and source of data; the program's
supplemental location, standardized address, data quality, refresh and user columns; the facility's address, town and
county (the program row's are kept), conveyor, accuracy, datum and census columns.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
import zlib
from datetime import UTC, date
from email.utils import parsedate_to_datetime

import requests

from common import http_get
from operations.base import (CONTACT_NOTE, HEADERS, NETWORK_ERRORS, PAUSE_S, RETRY_KINDS, RETRY_PAUSE_S, RETRY_STATUS,
                             ReadError, ReadResult, UnknownWord, blank_contact_cells, fetch, raised_at, request_failed)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "us-epa-frs-al-cafo"
STATE = "AL"
VERSION = 2
ZIP_URL = "https://ordsext.epa.gov/FLA/www3/state_files/state_combined_al.zip"
PAGE = "https://www.epa.gov/frs/epa-state-combined-csv-download-files"
DOCUMENTATION = "Facility State File Documentation 11132012_new.pdf"
PROBE_RANGE = "bytes=0-0"
MAX_BYTES = 50_000_000       # the archive, held to this while it is received (24,640,053 bytes on 2026-12-24)
MEMBER_MAX = 200_000_000     # a member unpacked (AL_PROGRAM_FILE.CSV 47,921,672 bytes on 2026-12-24)
INTEREST, PROGRAM, FACILITY, NAICS = ("AL_ENVIRONMENTAL_INTEREST_FILE.CSV", "AL_PROGRAM_FILE.CSV",
                                      "AL_FACILITY_FILE.CSV", "AL_NAICS_FILE.CSV")
CAFO = "CONCENTRATED ANIMAL FEEDING OPERATION"
PROGRAM_SYSTEM = "NPDES"

INTEREST_COLUMNS = ("REGISTRY_ID", "PGM_SYS_ACRNM", "PGM_SYS_ID", "INTEREST_TYPE", "ACTIVE_STATUS", "CREATE_DATE",
                    "UPDATE_DATE", "LAST_REPORTED_DATE")
PROGRAM_COLUMNS = ("PGM_SYS_ACRNM", "PGM_SYS_ID", "REGISTRY_ID", "PRIMARY_NAME", "LOCATION_ADDRESS", "CITY_NAME",
                   "COUNTY_NAME", "FIPS_CODE", "STATE_CODE", "POSTAL_CODE")
FACILITY_COLUMNS = ("REGISTRY_ID", "PRIMARY_NAME", "LOCATION_ADDRESS", "LATITUDE83", "LONGITUDE83", "COLLECT_DESC",
                    "REF_POINT_DESC")
NAICS_COLUMNS = ("PGM_SYS_ACRNM", "PGM_SYS_ID", "INTEREST_TYPE", "NAICS_CODE", "CODE_DESCRIPTION")
COLUMNS = {INTEREST: INTEREST_COLUMNS, PROGRAM: PROGRAM_COLUMNS, FACILITY: FACILITY_COLUMNS, NAICS: NAICS_COLUMNS}

# ACTIVE_STATUS as written -> norm.status (the values measured 2026-12-24; the documentation gives examples only:
# "Active, Inactive, Operating, Proposed for NPL, Deleted from Final NPL, Currently on Final NPL")
STATUS = {"EFFECTIVE": "in_force", "ADMIN CONTINUED": "in_force", "PENDING": "not_in_force",
          "EXPIRED": "not_in_force", "TERMINATED": "not_in_force", "": "not_stated"}
# the interest's dates under the documentation's names for them
DATES = (("CREATE_DATE", "Create date"), ("UPDATE_DATE", "Update date"), ("LAST_REPORTED_DATE", "Last reported date"))
# the file's DD-MON-YY dates (date_in_words)
DAY_MONTH_YEAR = re.compile(r"(\d{2})-([A-Z]{3})-(\d{2})")
MONTHS = {m: n for n, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
                                      "DEC"), start=1)}
# NAICS industry groups (the code's first four digits) -> norm.family
FAMILY_OF = {"1121": "cattle", "1122": "swine", "1123": "poultry", "1124": "other", "1125": "other", "1129": "other"}
NAICS_CODE = re.compile(r"\d{6}")
# the registry's words for how and where a point was taken (point_basis)
METHOD = {"ADDRESS MATCHING-HOUSE NUMBER": "address_match", "ADDRESS MATCHING-BLOCK FACE": "address_match",
          "ADDRESS MATCHING-NEAREST INTERSECTION": "address_match"}
METHOD_UNSTATED = ("UNKNOWN",)
REF_POINT = {"ENTRANCE POINT OF A FACILITY OR STATION": "entrance", "CENTER OF A FACILITY OR STATION": "site"}
CENTROID = re.compile(r"\bCENTROID\b", re.I)
KEY = re.compile(r"[A-Z]{2}[A-Z0-9]{7}")
FRS = re.compile(r"\d{12}")
COUNTY = re.compile(r"[A-Z]{2}\d{3}|\d{5}")
NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)")
DIGIT = re.compile(r"\d")
# an address cell's closing town: ", <town>" or ", <town>,", then AL, then a ZIP code (five digits, or five and four),
# the start of one where the cell was cut short, or none
TOWN_ENDING = re.compile(r",\s*([^,]*?[^\s,])\s*,?\s+AL(?:\s+\d{1,5}(?:-\d{0,4})?)?\s*$", re.I)
# the road words an address cell with no digit must hold to be read as an address (whole words, any case)
ROAD = re.compile(r"\b(?:RD|ROAD|HWY|HIGHWAY|ST|STREET|LN|LANE|DR|DRIVE|AVE|AVENUE|TRL|TRAIL|CIR|CIRCLE|WAY|PKWY|"
                  r"PARKWAY|BLVD|BOULEVARD|CT|COURT|PIKE|LOOP|ROUTE|RT|RTE|CR|PL|PLACE|TER|TERRACE|BEND|ROW|SPUR|"
                  r"TRACE|HIWAY)\b", re.I)

# text cells blanked when one reads as a telephone number or an e-mail address (keys, codes and numbers have rules)
PROGRAM_TEXT = ("PRIMARY_NAME", "LOCATION_ADDRESS", "CITY_NAME", "COUNTY_NAME")
FACILITY_TEXT = ("PRIMARY_NAME", "COLLECT_DESC", "REF_POINT_DESC")
NAICS_TEXT = ("CODE_DESCRIPTION",)
INTEREST_TEXT = ("CREATE_DATE", "UPDATE_DATE", "LAST_REPORTED_DATE")   # the status has its fixed table

NO_ADDRESS = "addresses with no digit and no road word, left out"
TOWN_LEFT_OUT = "addresses that ended with the row's own town, state and ZIP code, kept to the street part"
OTHER_TOWN = "addresses that ended with a town other than the row's, kept whole with no town"
DATES_KEPT = "dates kept as written"
SHARED_OTHER = "registrations sharing a registry site at another address, no point"
OTHER_SYSTEM = "concentrated animal feeding operation interests of another program system, not read"
NAME_FROM_SITE = "names from the registry site's record (no program name)"
NO_PROGRAM = "registrations with no program row"
NO_FACILITY = "registrations with no facility row"
SHARED_SITE = "registrations that share their registry site with another"
CENTROID_NOTE = "points whose method names a centroid (no point)"
REF_OUTSIDE = "reference point words outside the table"
METHOD_OUTSIDE = "point methods outside the table"
NOT_A_PAIR = "points that are not a pair of numbers, or zero"


# ------------------------------------------------------------------ the change probe

def http_time(v) -> str | None:
    """An HTTP date (Last-Modified) as a UTC time, or None."""
    try:
        t = parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        return None
    if t is None or t.tzinfo is None:
        return None
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _probe_key() -> str:
    """The probe's request as asked once more at most in a run (ctx.asked_twice), apart from the archive's GET."""
    return f"{ZIP_URL} {PROBE_RANGE}"


def _probe_once(ctx, again: bool = False) -> str | None:
    """One range request for the archive's first byte through the shared transport, PAUSE_S after the previous one,
    counted: the archive's Last-Modified as a UTC time (None when it gives none). The body is never read."""
    from http_fallback import BotCheck
    if not again and ctx.meter.requests:
        ctx.sleep(PAUSE_S)
    if not ctx.meter.take():
        raise ReadError("budget", "the source's request budget for the run is spent")
    if again:
        ctx.asked_twice.add(_probe_key())       # counted once the second request is taken from the budget
    headers = {**HEADERS, "Accept": "*/*", "Accept-Encoding": "identity", "Range": PROBE_RANGE}
    try:
        r = http_get(ZIP_URL, get=ctx.get or requests.get, source_id=ctx.source_id, headers=headers,
                     timeout=(20, 60), stream=True, allow_redirects=False, request_budget=ctx.meter)
    except BotCheck as e:
        raise ReadError("bot_check", "the host answered a bot check; not retried") from e
    except NETWORK_ERRORS as e:
        raise request_failed(e) from e
    except ReadError:
        raise
    except Exception as e:      # the transport's own fault: a fixed kind of its own, apart from a reader's (error)
        raise ReadError("transport", "the transport stopped on an unexpected error", raised_at(e)) from e
    try:
        if r.is_redirect:
            raise ReadError("refused", "the source answered a redirect")
        if r.status_code in RETRY_STATUS:
            raise ReadError("server_error", f"the source answered HTTP {r.status_code}")
        if r.status_code not in (200, 206):
            raise ReadError("refused", f"the source answered HTTP {r.status_code}")
        return http_time((r.headers.get("Last-Modified") or "").strip() or None)
    finally:
        r.close()


def archive_date(ctx) -> str | None:
    """_probe_once, asked once more after a request that failed on the network (operations.base's rule)."""
    try:
        return _probe_once(ctx)
    except ReadError as e:
        if e.kind not in RETRY_KINDS or _probe_key() in ctx.asked_twice or ctx.meter.spent:
            raise
    ctx.sleep(RETRY_PAUSE_S)
    return _probe_once(ctx, again=True)


# ------------------------------------------------------------------ the archive

def open_archive(body: bytes) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(body))
    except (zipfile.BadZipFile, ValueError, OSError, EOFError) as e:
        raise ReadError("malformed", "the archive could not be read") from e


def member_rows(z: zipfile.ZipFile, name: str, keep) -> tuple[list[dict], int]:
    """(rows kept as {column: cell} of the member's COLUMNS, rows read): every row of the member is read whole, so
    zipfile checks its CRC-32 at the end (quoting strict, each row with the header's cells); keep(row) chooses."""
    columns = COLUMNS[name]
    try:
        zi = z.getinfo(name)
    except KeyError:
        raise ReadError("columns", "the archive holds no member the reader reads") from None
    if zi.flag_bits & 0x1 or zi.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ReadError("malformed", "a member is packed in a form the reader does not read")
    if zi.file_size > MEMBER_MAX:
        raise ReadError("too_large", "a member unpacked is larger than the reader's limit")
    kept, n = [], 0
    try:
        with z.open(zi) as f:
            reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""), strict=True)
            head = next(reader, None)
            if not head or not all(head) or len(set(head)) != len(head):
                raise ReadError("columns", "a member's header has a blank or repeated column")
            if not set(columns) <= set(head):
                raise ReadError("columns", "a column the reader uses is missing")
            at = [head.index(c) for c in columns]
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
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError) as e:
        raise ReadError("malformed", "a member's packed data or check sum is not the archive's") from e
    return kept, n


# ------------------------------------------------------------------ records

def coordinate(v: str):
    v = (v or "").strip()
    if not v:
        return None
    if not NUMBER.fullmatch(v):
        return ...
    return float(v)


def facility_point(f: dict) -> tuple[tuple[float, float] | None, bool]:
    """(the facility's point as (lat, lon) or None, True when the cells are no point): a pair that is not two numbers,
    one number without the other, or 0 and 0."""
    la, lo = coordinate(f["LATITUDE83"]), coordinate(f["LONGITUDE83"])
    if la is ... or lo is ... or (la is None) != (lo is None) or (la == 0 and lo == 0):
        return None, True
    return (None, False) if la is None else ((la, lo), False)


def point_basis(method: str | None, ref: str | None) -> str:
    """The point's basis from the registry's method and reference words (module docstring): none for a centroid."""
    if method and CENTROID.search(method):
        return "none"
    if ref and ref not in REF_POINT:            # a reference word outside the table: not stated, whatever the method
        return "not_stated"
    if method in METHOD:
        return METHOD[method]
    if method and method not in METHOD_UNSTATED:
        return "not_stated"
    return REF_POINT.get(ref, "not_stated")


def street_part(address: str | None, town: str | None, state: str | None, zip_code: str | None) -> str | None:
    """The street part of an address cell that ends with the row's own town, state and ZIP code (", <town> <state>
    <ZIP>" or ", <town>, <state> <ZIP>", compared without case and with single spaces) with something before it, kept
    as written; None for any other cell (it is kept as written)."""
    if not (address and town and town.strip() and state and state.strip() and zip_code and zip_code.strip()):
        return None
    ends = {_folded(f", {town} {state} {zip_code}"), _folded(f", {town}, {state} {zip_code}")}
    for i, ch in enumerate(address):
        if ch == "," and _folded(address[i:]) in ends:
            return address[:i].rstrip() or None     # the cell's own text before the comma that begins the ending
    return None


def _folded(v: str) -> str:
    return " ".join(v.split()).casefold()


def town_ending(text: str | None) -> tuple[str, str] | None:
    """(the cell's text before its closing town, that town), both as written, for a cell that ends with a town
    (TOWN_ENDING); None for any other cell."""
    m = TOWN_ENDING.search(text or "")
    return (text[:m.start()].rstrip(), m.group(1)) if m else None


def street_of(text: str | None) -> str | None:
    """The street part of an address, before any closing town (TOWN_ENDING), folded for comparison (case and spacing);
    None where that part is no street address (is_address, or the shared rules' placeholder or mail-only address)."""
    ending = town_ending(text)
    street = ending[0] if ending else (text or "")
    if not is_address(street) or _shared_rule(street):
        return None
    return _folded(street)


def date_in_words(v: str | None, year: int) -> tuple[str | None, bool]:
    """(the date as YYYY-MM-DD, True) from the file's DD-MON-YY where the year 20YY is not after `year` (the read's) and
    the day exists; (as written, False) for any other cell; (None, True) for none."""
    v = as_written(v)
    if v is None:
        return None, True
    m = DAY_MONTH_YEAR.fullmatch(v)
    if m and m.group(2) in MONTHS and 2000 + int(m.group(3)) <= year:
        try:
            return date(2000 + int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))).isoformat(), True
        except ValueError:
            pass
    return v, False


def is_address(text: str | None) -> bool:
    """An address with a digit, or with a road word (ROAD) after its first word ("PROMISE LANE"; "DR" opening a name
    is a title); a blank is none."""
    if not text:
        return False
    rest = text.split(None, 1)
    return bool(DIGIT.search(text) or (len(rest) == 2 and ROAD.search(rest[1])))


def family(codes) -> str:
    return family_of(FAMILY_OF.get(c[:4]) if NAICS_CODE.fullmatch(c) else None for c in codes)


def _count(counts: dict, what: str, n: int = 1) -> None:
    counts[what] = counts.get(what, 0) + n


def record(key: str, i: dict, p: dict | None, f: dict | None, naics: list[dict], read_at: str,
           source_updated: str | None, counts: dict, shared: bool = False) -> dict:
    """One registration's record; `shared` when its registry site holds two or more registrations."""
    status = STATUS[i["ACTIVE_STATUS"]]
    name = as_written(p["PRIMARY_NAME"]) if p else None
    if name is None:
        name = as_written(f["PRIMARY_NAME"]) if f else None
        if name is not None:
            _count(counts, NAME_FROM_SITE)
    address = town = county = None
    links = {}
    if FRS.fullmatch(i["REGISTRY_ID"] or ""):
        links["frs_id"] = i["REGISTRY_ID"]
    if p:
        address, town, county = (as_written(p[c]) for c in ("LOCATION_ADDRESS", "CITY_NAME", "COUNTY_NAME"))
        street = street_part(address, town, p["STATE_CODE"], p["POSTAL_CODE"])
        kept = address if street is None else street        # the text a record would carry
        ending = town_ending(kept)
        if street is None and ending and town and _folded(ending[1]) != _folded(town):
            town = None                     # the cell names another town: kept whole, one town in the line
            _count(counts, OTHER_TOWN)
        if kept is not None and not is_address(ending[0] if ending else kept) and not _shared_rule(kept):
            address = None                  # a name or a word written where the address goes: no address
            _count(counts, NO_ADDRESS)
        elif street is not None:
            address = street
            _count(counts, TOWN_LEFT_OUT)
        if COUNTY.fullmatch(p["FIPS_CODE"] or ""):
            links["county_code"] = p["FIPS_CODE"]
    lat = lon = None
    basis, words, method = "none", None, None
    if f:
        pair, bad = facility_point(f)
        m, ref = as_written(f["COLLECT_DESC"]), as_written(f["REF_POINT_DESC"])
        here = street_of(address)
        site = street_of(as_written(f["LOCATION_ADDRESS"]))
        if bad:
            _count(counts, NOT_A_PAIR)
        elif pair:
            b = point_basis(m, ref)
            if b == "none":
                method = m                  # the method's words stay; the point is not the operation's place
                _count(counts, CENTROID_NOTE)
            elif shared and here and site and here != site:
                _count(counts, SHARED_OTHER)    # the site's point is its own address's, another than this one's
            else:
                lat, lon = pair
                basis, words, method = b, ref, m
                if ref and ref not in REF_POINT:
                    _count(counts, REF_OUTSIDE)
                elif m and m not in METHOD and m not in METHOD_UNSTATED:
                    _count(counts, METHOD_OUTSIDE)
    codes = sorted({n["NAICS_CODE"] for n in naics})
    by_code = {n["NAICS_CODE"]: as_written(n["CODE_DESCRIPTION"]) for n in naics}
    types = list(dict.fromkeys(by_code[c] for c in codes if by_code[c]))
    dates = {}
    for col, label in DATES:
        d, ok = date_in_words(i[col], int(read_at[:4]))
        if d is not None:
            dates[label] = d
            if not ok:
                _count(counts, DATES_KEPT)
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=name, address_as_written=address, address_basis="location" if address else None,
        town_as_written=town, county_as_written=county,
        lat=lat, lon=lon, point_basis=basis if lat is not None else "none", point_words=words,
        point_method_as_written=method,
        type_as_written=types[0] if len(types) == 1 else None,
        types_as_written=types if len(types) > 1 else None,
        status_as_written=as_written(i["ACTIVE_STATUS"]), dates_as_written=dates, record_url=None, link_ids=links,
        source_updated=source_updated, read_at=read_at,
        norm={"family": family(codes), "status": status, "class_as_listed": None})


def _shared_rule(address: str) -> bool:
    """An address the shared rules leave out themselves (a placeholder, a bare route, mail only): left as it is, so
    operations.base counts it under its own words."""
    from operations.schema import no_address, po_box
    return no_address(address) or po_box(address)


def _agree(rows: list[dict], columns) -> bool:
    return len({tuple(as_written(r[c]) for c in columns) for r in rows}) == 1


def build(interest: list[dict], program: list[dict], facility: list[dict], naics: list[dict], read_at: str,
          source_updated: str | None = None) -> tuple[list[dict], dict, dict, list, int]:
    """(records, dropped by reason, notes, withheld keys, stated count) from the members' rows (each member's rows
    of any interest, program system or id: chosen here); independent of row order. Raises UnknownWord for a status
    outside STATUS on any row of the interest."""
    mine = [r for r in interest if r["INTEREST_TYPE"] == CAFO]
    for r in mine:                              # every row's status first, a row that decides nothing included
        if r["ACTIVE_STATUS"] not in STATUS:
            raise UnknownWord("status word (ACTIVE_STATUS)")
    counts = {}
    other = sum(1 for r in mine if r["PGM_SYS_ACRNM"] != PROGRAM_SYSTEM)
    if other:
        _count(counts, OTHER_SYSTEM, other)
    rows = {}
    for r in mine:
        if r["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM:
            rows.setdefault(r["PGM_SYS_ID"], []).append(r)
    progs, sites, kinds = {}, {}, {}
    for p in program:
        if p["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM and p["PGM_SYS_ID"] in rows:
            progs.setdefault(p["PGM_SYS_ID"], []).append(p)
    regs = {r["REGISTRY_ID"] for rs in rows.values() for r in rs}
    for f in facility:
        if f["REGISTRY_ID"] in regs:
            sites.setdefault(f["REGISTRY_ID"], []).append(f)
    for n in naics:
        if n["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM and n["INTEREST_TYPE"] == CAFO and n["PGM_SYS_ID"] in rows:
            kinds.setdefault(n["PGM_SYS_ID"], []).append(n)
    dropped, withheld, out = {}, [], []
    used_i = ("REGISTRY_ID", "ACTIVE_STATUS", *(c for c, _ in DATES))
    used_p = tuple(c for c in PROGRAM_COLUMNS if c not in ("PGM_SYS_ACRNM", "PGM_SYS_ID"))
    used_f = FACILITY_COLUMNS
    per_site = {}
    for k, rs in rows.items():
        per_site[rs[0]["REGISTRY_ID"]] = per_site.get(rs[0]["REGISTRY_ID"], 0) + 1
    for k in sorted(rows):
        if not KEY.fullmatch(k):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        rs, ps = rows[k], progs.get(k, [])
        if not _agree(rs, used_i) or (ps and not _agree(ps, used_p)):
            withheld.append(k)
            continue
        i, p = dict(rs[0]), (dict(ps[0]) if ps else None)
        if p is not None and p["REGISTRY_ID"] != i["REGISTRY_ID"]:
            withheld.append(k)                  # the program row names another registry site
            continue
        fs = sites.get(i["REGISTRY_ID"], [])
        if fs and not _agree(fs, used_f):
            withheld.append(k)
            continue
        ns = kinds.get(k, [])
        if len({n["NAICS_CODE"] for n in ns}) != len({(n["NAICS_CODE"], as_written(n["CODE_DESCRIPTION"])) for n in ns}):
            withheld.append(k)                  # one code with two descriptions
            continue
        f = dict(fs[0]) if fs else None
        if p is None:
            _count(counts, NO_PROGRAM)
        if f is None:
            _count(counts, NO_FACILITY)
        if per_site[i["REGISTRY_ID"]] > 1:
            _count(counts, SHARED_SITE)
        (i,), n_i = blank_contact_cells([i], INTEREST_TEXT)
        pb, n_p = blank_contact_cells([p], PROGRAM_TEXT) if p else ([None], 0)
        fb, n_f = blank_contact_cells([f], FACILITY_TEXT) if f else ([None], 0)
        nb, n_n = blank_contact_cells(ns, NAICS_TEXT)
        _count(counts, CONTACT_NOTE, n_i + n_p + n_f + n_n)
        out.append(record(k, i, pb[0], fb[0], nb, read_at, source_updated, counts, per_site[i["REGISTRY_ID"]] > 1))
    if withheld:
        dropped["registrations whose rows disagree"] = len(withheld)
    notes = {**counts, "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box"))}
    return out, dropped, {k: n for k, n in notes.items() if n}, sorted(withheld), len(rows)


# ------------------------------------------------------------------ the reader

def probe(ctx) -> dict:
    """The archive's Last-Modified (the change probe)."""
    return {"source_updated": archive_date(ctx)}


def read(ctx, probed: dict) -> ReadResult:
    z = open_archive(fetch(ctx, ZIP_URL, max_bytes=MAX_BYTES))
    interest, _n = member_rows(z, INTEREST, lambda r: r["INTEREST_TYPE"] == CAFO)
    ids = {r["PGM_SYS_ID"] for r in interest if r["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM}
    if not ids:
        raise ReadError("empty", "the interest file names no concentrated animal feeding operation")
    regs = {r["REGISTRY_ID"] for r in interest if r["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM}
    program, _n = member_rows(z, PROGRAM, lambda r: r["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM and r["PGM_SYS_ID"] in ids)
    facility, _n = member_rows(z, FACILITY, lambda r: r["REGISTRY_ID"] in regs)
    naics, _n = member_rows(z, NAICS, lambda r: r["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM and r["PGM_SYS_ID"] in ids
                            and r["INTEREST_TYPE"] == CAFO)
    source_updated = probed.get("source_updated")
    records, dropped, notes, withheld, stated = build(interest, program, facility, naics, ctx.read_at, source_updated)
    accounted = len(records) + sum(dropped.values())
    if accounted != stated:
        raise ReadError("count_mismatch", f"{accounted} registrations accounted for where the file names {stated}")
    rows_read = sum(1 for r in interest if r["PGM_SYS_ACRNM"] == PROGRAM_SYSTEM)
    return ReadResult(records=records, stated_count=stated, rows_read=rows_read, dropped=dropped,
                      source_updated=source_updated, notes=notes, withheld=withheld)
