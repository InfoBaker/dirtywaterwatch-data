"""The Illinois Emergency Management Agency's hazardous materials incident reports whose material is manure or another
livestock waste, as reported farm waste releases -> data/build/events/il-iema-hazmat-farm.json.

Source
  IEMA's hazardous materials incident reports (https://public.iema.state.il.us/FOIAHazMatSearch/, registry
  il-iema-hazmat-farm): the search links one bulk file, WeeklyDownload/Hazmat-Reports.csv, "all Hazmat report from
  1987 through the previous Sunday" (its ReadMe.txt), re-posted weekly (97,395,462 bytes, Last-Modified 2026-12-21
  09:29:28 GMT, on 2026-12-22), and a page per incident (HazmatDetails.aspx?RptNum=<Incident Number>). No sign-in.
  Each row is IEMA's record of a call to its communications center: a release reported under 35 Ill. Adm. Code
  580.105 by a livestock operation or its manure hauler (routed through IEMA to Illinois EPA), by a road crew or by a
  member of the public, with the agencies IEMA notified.

Reading the file
  The file is comma separated, latin text (cp1252), one header line of 82 names (HEADER; two pairs differ only by a
  trailing space: "Name" is the material, "Name " the responsible party; "Street" the incident's, "Street " the
  party's). It repeats an incident's row once for each agency notified and each material. Its quoting is not
  escaped: a comma or a quote inside a narrative or an agency name splits the row's tail into more fields, and a
  line break inside a field starts a fragment row of a few fields. The six label columns (ANCHORS: "Incident
  Location", "Weather Information", "Materials Involved", "Responsible Party", "Emergency Units Contacted", "Agency or
  Persons Notified") hold their own names on every record row, so columns 0 to 76 are read by name on a row whose
  anchors hold; the tail (Narrative, Follow-Up, Agency Notified Name, Date Time Agency Notified) only on a row of 82
  fields. On another record row the fields from Narrative on are kept as served (raw.row_tails) and read by the clause
  rules as one text joined at the commas the row was cut at; a fragment row after a selected incident's row is kept
  with it (raw.fragments) and read the same way. A fragment that does not follow a selected row is counted
  (stats.fragment_rows) and read no further. A row that opens with an incident number but whose label columns are out
  of place is no fragment of the row before it (stats.broken_rows); when it names a farm material anywhere the read
  is refused, since its incident cannot be read whole.
  The file is read twice from disk as a stream (never whole into memory): the first pass finds the incidents with a
  candidate material and counts the file, the second keeps every row of those incidents. Only the incidents the rules
  keep are saved in state. A read is refused, and the saved records stay (meta.errors, state file.last_failure), when
  the header is not HEADER, a field passes MAX_FIELD characters, the file holds more than MAX_ROWS rows, or it holds
  fewer than SHORT_SHARE (nine tenths) of the rows or incident numbers of the last good read, or fewer kept incidents
  than nine tenths of those saved and still listed (check_read). A failed check or read stays in every run's output
  (ok false, its reason) until a check succeeds. An incident a good read no longer holds keeps its record:
  raw.no_longer_listed_since (the day of the first read without it) and raw.last_seen_in_file (the last read that
  held it). An incident the file still holds that the rules no longer keep is withdrawn (meta.withdrawn). A re-read
  whose rows of a saved incident leave empty a cell the saved rows fill, or
  hold fewer rows, keeps the saved rows whole (state kept_saved, meta.kept_saved_rows): row by row in the file's
  order, any cell the saved row fills that the new row leaves empty, or fewer rows with the fragments counted. The
  saved rows are kept before the rule reads the incident, so such a read never withdraws it.

Which incidents are farm waste (farm_class: fixed words, never a model)
  A material line is read by its material name (the column "Name"), as written.
  - Livestock waste by its name (LIVESTOCK_MATERIAL): manure in its spellings (manure, manuer, manouer), an animal
    word (hog, swine, pig, cattle, cow, dairy, beef, steer, heifer, calf, sheep, lamb, goat, poultry, chicken, turkey,
    livestock, horse) followed within a few words by a waste word (waste, litter, waste water, effluent and its
    misspellings, feces and "fecies", lagoon, slurry, runoff, water, wash, residual, sludge, stuff), a waste word from or of an animal word
    ("EFFLUENT FROM HOG FACILITY"), a feedlot or "lot water": "hog manure", "LIVESTOCK WASTE", "Liquid Hog Waste",
    "swine effulent", "DAIRY WASTE", "pig water", "Poultry litter", "Water and hog fecies", "3rd Stage Dairy Lagoon", "Runoff from a
    cattle feedlot with no cattle in the yard", "Lot Water/Livestock Waste". A material that negates the waste before
    it ("No manure released", "Diesel fuel; no manure") is none; a hedged one ("Suspected liquid hog manure") is kept.
  - A material named by its class (CLASS_MATERIAL): a lagoon, effluent, animal waste or waste water with no animal
    ("lagoon effluent", "LAGOON WATER", "ANIMAL WASTE", "effluent"). It is livestock waste only where the record names
    a livestock source for it: the Area Involved names a livestock place ("OTHER/HOG LAGOON", "pig farm", "Cattle Feed
    Lot", "LIVESTOCK BLDG.", "manure dam": LIVESTOCK_AREA, the agency's own entry for the place, as the Missouri
    reader takes a Property Use), or a clause of the narrative affirms a release of livestock waste or of a livestock
    operation's waste (the Missouri reader's evidence_in, imported: "Lagoon water from the hog farm overflowed into a
    ditch"). The responsible party's name never decides ("Wintizer Pork" alone names no source).
  An incident is kept as a farm_release when a line is livestock waste by its name, or a class line has a livestock
  source, and the record does not tie the waste to a processing or packing plant (processing_basis):
    1. the material itself names processing (PROCESSING_MATERIAL: harvest, butchering, packing, processing, process
       water, rendering, tankage, entrails, guts, blood, fat, grease, by-products, a plant: "Processed Waste Water
       from a Hog Harvest Facility", "Untreated tankage from a Hog Butchering facility");
    2. the caller's or the responsible party's name names a processor (PROCESSOR_PARTY: foods, packers, packing,
       processing, processors, rendering, meats: "Rantoul Foods", whose "hog waste" and "Water and hog fecies" come
       from its plant piping and retention pond), unless the Area Involved is a road, a rail line, a field or a ditch
       (AWAY: a hauler's load spilled there is the load's, whoever called); or the Area Involved names processing
       ("hog processing plant"); or
    3. a clause of the narrative affirms a release of the waste (an evidence verb, a waste word, no negation) and names
       processing in that clause ("A VAT OF WASTE AT A PORK PROCESSING PLANT NAMED MEADOWBROOK FARMS HAD
       OVERFLOWED");
  each unless a clause of the narrative says waste was released from a livestock operation, with no negation and no
  processing word (a release verb and the Missouri reader's LIVESTOCK_SOURCE: "Manure from the hog farm spilled";
  "The hog farm is across the road" says no release; the clause must name the waste: "Diesel from the hog farm
  spilled" is none), or the Area Involved names a livestock place and no processing.
  Not kept (counted in meta.left_out by reason, with the incident numbers; never published as farm waste):
    - processing_or_packing_waste (above);
    - carcasses: a carcass line and no livestock waste line ("Hog Carcasses", "ANIMAL CARCASSES", "NA/ BURNED HOGS");
    - material_class_only: a class line with no livestock source stated ("Lagoon Water" at a farm the record does
      not name as a livestock operation);
    - not_livestock_waste: a candidate line that is neither ("Corn silage", "silage leachate", "Turkey Feed",
      "Dairy Cream (Non-hazmat)");
    - before 2000-01-01 (BACKFILL_FROM), by the Incident Report Date, counted by year.
  A candidate (CANDIDATE) is a line whose material names an animal, manure, a lagoon, effluent, a feedlot, silage or a
  carcass.

Records (one per incident; event id il-iema-hazmat-farm:<Incident Number>, the number's spaces written "-" ("H 2004
1238" -> H-2004-1238; no two numbers of the file meet), the number as written in raw.incident_number; event_type
farm_release, status "unknown"; authority IEMA; source_url the incident's page)
  - farm.record_kind by who speaks (kind_of; fixed rules, never a model; raw.record_kind_basis gives what the record
    gives and the words it rests on). Each row is IEMA's own incident report of a call, entered by its communications
    center and sent to the agencies it lists; who called is in Caller and Caller Represents, beside the Responsible
    Party Name (the column "Name "), all in raw.row. In this order:
    - agency_record, "finding": an official's own finding in the narrative fields (the shared staff_finding, with
      IEMA, IEPA, IDNR, IDOA and IDPH as the agencies' own names);
    - complaint, "third party": a third party who speaks or is the source in the narrative fields (a neighbour,
      a resident or a citizen who called, said or saw; a call or complaint received from one; an anonymous caller or
      complaint, a complaint's words retold, a complaint or report "not been confirmed": [H-2021-0117] "Anonymous
      complaint stated company was pumping it into creek. This has not been confirmed."; another's place as the
      source: a neighbour's farm, next door, across or down the road, the property next to the farm), each unless a
      negation earlier in its part reaches it, then an anonymous Caller; or a Caller Represents that is a third party
      ("Neighbor", "Anonymous", "Resident", a homeowners' body, a complaint);
    - agency_record, "responder": a caller who represents an official body (OFFICIAL_REP: a sheriff, the police, a
      fire department, an emergency management office or ESDA, IDOT, IDNR, IEPA, another state's department, a
      public commission); undecided beside a third party's word in the narrative, or where the Cause of Release or a
      clause naming the release gives it as suspected, possible, probable or "may be" ([H-2012-0765] "Possible
      release from a hog farm");
    - agency_record, "own report": the caller or Caller Represents names the responsible party (same_party; a
      citizen caller only by the whole name), or the narrative says the caller speaks for it (OWN_CALLER: "Caller is
      contractor", "caller's parents property", "Caller will be repairing the leak himself", in a part with no
      negation and no third party's word or place);
    - complaint, "third party": a caller who represents a citizen (CITIZEN_REP), or a caller for himself (SELF_REP)
      or for no one named beside a third party's words in the narrative (the shared OTHER_ACCOUNT, a neighbouring
      farm or property, or the caller telling of others' acts: "He stated they are dumping the material on frozen
      ground"), who is not the responsible party;
    - else agency_record, undecided (raw._record_kind_undecided, meta.record_kind_undecided).
    A complaint reaches no water: a yes the coded medium or the narrative would give stays in raw._water_words and no
    water is named.
  - Times (America/Chicago, by the shared clock helper ia_dnr_focomp.local_time; the file gives no time zone, and
    IEMA's communications center keeps Illinois's clock): started_at the time the incident occurred ("Date Time
    Incident Occurred", else "Date Time Occurred"; raw.started_basis "occurred") unless "Check if Unknown
    (Occurrence)" is marked, else the time it was discovered ("Date Time Discovered", raw.started_basis "discovered")
    unless "Check if Unknown (Discovered)" is marked; reported_at the Incident Report Date. The dates are read in the
    forms the file writes ("2026-11-19 11:30", "10/17/2005 @ 13:00", "08/11/04 @ 13:30", "05/01/2000 1300", "JULY 14
    2003 @ 10:30", "03/09/2001 @ NOON", "11/19/2026 @ 1:30 PM"); a date with no readable time ("@ Unknown", "@ PM") is the day, at day precision; a two-digit year
    is 20YY unless that falls after the report's year; a time of exactly midnight is read as the day (the old system
    stored midnight where no time was entered: "2004-08-30 00:00:00"); seconds are not kept. A text that is no date
    ("Same as Occurred", "Unknown @") gives none. No end: the file has no end field, and Data Input Status
    ("Closed") is the case's state, raw only.
  - water_reached (farm.water_reached, by fixed rules, never a model): the coded medium ("Media or medium into which
    the release occurred") listing Water ("Water", "Ground, Water", "Air, Ground, Water") is "yes", the field quoted in
    water_reached_words. "Ground" alone, "Air", "Unknown" and a blank state nothing: the shared clause rules
    (ia_dnr_focomp_spills.water_reached and drain_entered, imported unchanged; their docstring has each rule with
    examples) read the narrative fields (NARRATIVE_FIELDS: Cause of Release, Narrative, Follow-Up, Containment cleanup
    actions and plans, Public Health Risks and or Precautions Taken), which give yes, no or not stated, the named
    waters (waterbody_text) and the drain words. With the medium's yes the same rules name the waters the narrative
    says were reached, and words that disagree stay in raw._water_words. A Cause of Release that repeats the
    responsible party's street address (the file's rows before 2006 put the address there) is not read and is not the
    cause. The Area Involved ("Waterway", "CREEK/TRIB. TO GREEN RIVER") and the incident type ("Water Involvement")
    stay in raw and decide nothing.
  - material: every material line's name as written; farm.material_as_written the livestock waste lines' names.
    farm.quantity_as_written their Amount Released as written where one holds a digit ("<200 Gallons", "approx
    15,000 gallons"); volume_gal and volume_text only when every such amount is a plain number of gallons ("400
    gallons", "approx 15,000 gallons", "10,000 Gallons (Estimate)"; "<200 Gallons" and "3,000 - 3,400 gals." give
    none); estimate_flag "estimated" when an amount says approx, about, estimated or "~".
  - farm.cause_as_written the Cause of Release; farm.facility_as_written the responsible party's name ("Name ") unless
    it is a placeholder ("Unknown", "N/A", "#5"); farm.animal by the shared animal rule (animal_of): the material,
    then the narrative fields, then the responsible party's name, then Caller Represents; farm.fish_kill by the
    Wisconsin reader's rule (fish_kill_of) on the narrative fields.
  - The point: the file has no latitude or longitude, but IEMA's page for the incident (HazmatDetails.aspx) gives
    "Latitude" and "Longutude" (IEMA's spelling) where the call taker entered them: H-2026-0994 41.15211, -90.21056.
    A kept incident's page is read once it is read whole (read_detail, DETAIL_BUDGET pages a run, newest report
    first): a page cut short, re-laid-out (no Latitude or Longutude cell, a value that is not a plain number) or not
    the incident's own is a failed read, the saved record kept and the page tried again 1, 2, 4 ... up to
    DETAIL_RETRY_H hours later; only a whole page whose cells are blank or zero is read as giving no point. The point
    is carried as given (coord_source "source", the two values
    as written in raw.point_as_written), when the page is the incident's own (its Incident Number) and the point lies
    in Illinois's box (IL_BOX); a blank, a zero or a point outside the box is none. The street, city and county, the
    milepost and the PLSS section, township and range stay in raw (raw.county places the record on the state's
    lists).
  - raw.row: the incident's first record row by its column names, as served; raw.other_rows: for each further row,
    the columns that differ from the first (the agency notified, its time and how, another material's columns);
    raw.agencies_notified: the agencies in the file's order; raw.materials: each material line. The caller, the
    on-scene contact and the facility manager with the telephone number are published as IEMA posts them.

What a run costs (meta.requests)
  One HEAD request for the file's Last-Modified once in CHECK_H (20) hours, counted from each attempt; the file (one
  GET, 97 MB) only when Last-Modified differs from the last good read's or nothing is saved. Its body is written to a
  temporary file as it is received and held to MAX_BYTES (a stated Content-Length over the limit is refused before
  the body is read; a body that passes the limit, or ends short of its stated length, is dropped). So an hourly run
  makes no request, one run a day makes 1 (a few hundred bytes), and the run after the weekly posting 2 (97 MB, and
  two passes over the file: about 15 seconds each on this machine). The incident pages: at most DETAIL_BUDGET (5)
  a run (about 28 KB each), only for kept incidents whose page has not been read, so a run makes none once every
  page is read and about one a week after (a new incident). At most MAX_REQUESTS (7) a run. Both requests go
  directly to IEMA's server, with no redirect followed. Last-Modified is kept as ISO UTC; a header the reader cannot
  read as an HTTP date is a failed check, and its text is never kept or printed.

Run from pipeline/: python -m ingest.il_iema_hazmat [--at ISO] [--state PATH] [--out PATH] [--file CSV]
  --file reads a saved file instead of the network (tests, replays).
"""
from __future__ import annotations

import csv
import html
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, now_iso, read_json, write_events, write_json
from ingest import ia_dnr_focomp as F
from ingest import ia_dnr_focomp_spills as S
from ingest import mo_dnr_merlin as M
from ingest import wi_dnr_spills as W
from ingest.echo_pacing import Requests

SOURCE_ID = "il-iema-hazmat-farm"
SEARCH_URL = "https://public.iema.state.il.us/FOIAHazMatSearch/"
URL = "https://public.iema.state.il.us/FOIAHazMatSearch/WeeklyDownload/Hazmat-Reports.csv"
DETAIL_URL = "https://public.iema.state.il.us/FOIAHazMatSearch/HazmatDetails.aspx?RptNum={num}"
STATE_PATH = BUILD_DIR / "il-iema-hazmat-farm-state.json"
TZ_NAME = F.TZ_NAME                     # America/Chicago
AUTHORITY = "Illinois Emergency Management Agency, hazardous materials incident reports"
ENCODING = "cp1252"
CHECK_H = 20                # the file's Last-Modified is asked once in this many hours
MAX_BYTES = 400_000_000     # a file larger than this is refused (97 MB on 2026-12-22)
DETAIL_BUDGET = 5           # incident pages read a run (the point), newest report first
DETAIL_RETRY_H = 24         # a failed page read is tried again after this many hours
MAX_DETAIL_BYTES = 2_000_000    # an incident page larger than this is refused (about 28 KB)
MAX_REQUESTS = 2 + DETAIL_BUDGET    # a run's requests: the HEAD, the file and the incident pages
IL_BOX = (36.9, 42.6, -91.6, -87.0)     # Illinois's latitudes and longitudes, a little wide: a point outside is none
MAX_FIELD = 1_000_000       # characters in one field (the longest narrative is far shorter)
MAX_ROWS = 2_000_000        # rows of the file (101,567 on 2026-12-22)
BACKFILL_FROM = "2000-01-01"
SHORT_SHARE = 0.9           # a read with fewer rows, incidents or kept incidents than this share of the last is short
PAUSE_S = 1.0

HEADER = [
    "Incident Number", "Incident Report Date", "Street Address of Incident Location", "Incident Location City",
    "Incident Location County", "Entered By", "Date Entered", "Data Input Status",
    "Leaking Underground Storage Tank (LUST)?", "Caller", "Caller Represents", "Hazmat Incident Type  HAZMAT",
    "Incident Location", "Date Time Occurred", "Street", "City", "State", "County", "Milepost", "Section", "Township",
    "Range", "Area Involved", "Media or medium into which the release occurred", "Weather Information", "Temp", "Wind",
    "Materials Involved", "Name", "Type", "CHRIS CODE", "CAS#", "UN NA #",
    "Is this a 302(a) Extremely Hazardous Substance?", "Is this a RCRA Hazardous Waste?",
    "Is this a RCRA regulated facility?", "Container Type", "Container Size", "Amount Released", "Rate of Release min",
    "Duration of Release", "Cause of Release", "Estimated Spill Extent", "Spill Extent Units",
    "Date Time Incident Occurred ", "Check if Unknown (Occurrence)", "Date Time Discovered",
    "Check if Unknown (Discovered)", "WhereTaken", "On Scene Contact", "Public Health Risks and or Precautions Taken",
    "Number of People Evacuated", "Assistance needed from State Agencies", "Containment cleanup actions and plans",
    "Responsible Party", "Name ", "Facility Manager ", "Facility Manager Phone # ", "Street ",
    "Emergency Units Contacted", "Contacted ESDA?", "ESDA on Scene?", "Specific ESDA Agency Contacted",
    "Contacted Fire Department?", "Fire Department on Scene?", "Name of Fire Department Contacted",
    "Contacted Police Department?", "Police Department on Scene?", "Name of Police Department Contacted",
    "Sheriff Police Department?", "Sheriff Department on Scene?", "Name of Sheriff Department Contacted",
    "Was an Agency Other than ESDA", "Fire Police or Sheriff Contacted?", "Was this Other Agency On Scene?",
    "Name of Other Agency Contacted", "Agency or Persons Notified", "Narrative", "Follow-Up", "Agency Notified Name",
    "Date Time Agency Notified", "Column 81"]
COL = {h: i for i, h in enumerate(HEADER)}
# the label columns that hold their own names on every record row
ANCHORS = {12: "Incident Location", 24: "Weather Information", 27: "Materials Involved", 54: "Responsible Party",
           59: "Emergency Units Contacted", 76: "Agency or Persons Notified"}
TAIL = COL["Narrative"]                 # the fields from here on are in their columns only on a row of 82 fields
# the columns of one material line (the file repeats the row for each material)
MATERIAL_COLS = ("Name", "Type", "CHRIS CODE", "CAS#", "UN NA #", "Container Type", "Container Size",
                 "Amount Released", "Rate of Release min", "Duration of Release")
NARRATIVE_FIELDS = ("Cause of Release", "Narrative", "Follow-Up", "Containment cleanup actions and plans",
                    "Public Health Risks and or Precautions Taken")
NUMBER = re.compile(r"^(?:E-)?H[- ]\d{4}[- ]\d{4}[A-Z]?$|^[A-Za-z]?\d{5,8}$")

# ---------------------------------------------------------------- the words of the farm rule
_ANIMAL = (r"hogs?|swine|pigs?|cattle|cows?|dair(?:y|ies)|beef|steers?|heifers?|calf|calves|sheep|lambs?|goats?|"
           r"poultry|chickens?|"
           r"turkeys?|broilers?|livestock|horses?")
_MANURE = r"man(?:ure|uer|ouer)s?"
_WASTE = (r"wastes?|litter|waste\s*-?\s*waters?|effl?uents?|effulents?|afluents?|fec(?:i?e)s|lagoons?|slurry|run-?offs?|"
          r"waters?|wash(?:\s*water)?|residuals?|sludge|stuff")
LIVESTOCK_MATERIAL = re.compile(
    rf"\b(?:{_MANURE})\b|\b(?:{_ANIMAL})\b(?:[\s\w&/,()'-]{{0,30}}?)\b(?:{_WASTE})\b|"
    rf"\b(?:{_WASTE})\s+(?:from|of)\s+(?:(?:an?|the)\s+)?(?:{_ANIMAL})\b|\bfeed\s*-?\s*lots?\b|\blot\s+water\b", re.I)
CLASS_MATERIAL = re.compile(r"\blagoons?\b|\beffl?uents?\b|\banimal\s+wastes?\b|\bwaste\s*-?\s*waters?\b", re.I)
CARCASS_MATERIAL = re.compile(rf"\bcarcass(?:es)?\b|\b(?:dead|burned|burnt)\s+(?:{_ANIMAL}|animals?)\b|\bguts\b|"
                              r"\bentrails\b", re.I)
PROCESSING_MATERIAL = re.compile(r"\b(?:harvest\w*|butcher\w*|slaughter\w*|packers?|packing|processing|processed|"
                                 r"process\s+water|render\w*|tankage|entrails|guts|blood|fats?|grease|"
                                 r"by-?\s*products?|plants?)\b", re.I)
CANDIDATE = re.compile(rf"\b(?:{_ANIMAL}|animals?|{_MANURE}|lagoons?|effl?uents?|effulents?|afluents?|"
                       r"feed\s*-?\s*lots?|silage|carcass(?:es)?)\b", re.I)
# the Area Involved that names a livestock place: an animal word, manure, a feedlot, a confinement or a CAFO
LIVESTOCK_AREA = re.compile(rf"\b(?:{_ANIMAL}|{_MANURE}|manue|feed\s*-?\s*lots?|confine?ments?|confinment|cafos?)\b",
                            re.I)
PROCESSOR_PARTY = re.compile(r"\b(?:foods?|packers?|packing|processing|processors?|rendering|meats?)\b", re.I)
PROCESSING_WORD = M.PROCESSING_WORD
# an Area Involved away from a plant: a road, a rail line, a field (a hauler's load spilled there is the load's)
AWAY = re.compile(r"\b(?:highway|road(?:way)?|rd|street|rail\w*|acreage|fields?|pasture|ditch)\b", re.I)
# a waste word in a clause that says a release happened (the processing rule 3)
WASTE_WORD = re.compile(rf"\b(?:{_MANURE}|wastes?|waste\s*-?\s*waters?|effluents?|lagoons?|sludge|feces|fecies)\b",
                        re.I)
PLACEHOLDER = re.compile(r"^\W*(?:unknown\b.*|unk\.?|n/?a|none|not\s+applicable|#?\d*|self|citizen|private\s+citizen)"
                         r"\W*$", re.I)
UNKNOWN_BOX = re.compile(r"^\s*(?:v|true|x|yes|√)\s*$", re.I)
WATER_MEDIUM = re.compile(r"\bwater\b", re.I)


# ---------------------------------------------------------------- reading the file

def clean(v) -> str:
    """A served text with runs of spaces closed and the ends trimmed ("" for none)."""
    return " ".join(str(v if v is not None else "").split())


def broken_row(row: list) -> bool:
    """A row that opens with an incident number but whose label columns are not in place: no fragment of the row
    before it, and no record of its own."""
    return bool(row) and bool(NUMBER.match(row[0].strip())) and not record_row(row)


def record_row(row: list) -> bool:
    """Whether a parsed row is an incident's record row: its six label columns hold their own names and its first
    field is an incident number."""
    return len(row) > TAIL and all(row[i] == name for i, name in ANCHORS.items()) and bool(
        NUMBER.match(row[0].strip()))


def full_row(row: list) -> bool:
    """A record row whose tail is in its columns (82 fields)."""
    return len(row) == len(HEADER)


def record_id(number: str) -> str:
    """The event's record id: the incident number with its spaces written "-" ("H 2004 1238" -> "H-2004-1238")."""
    return re.sub(r"\s+", "-", number.strip())


def _open(path):
    return open(path, newline="", encoding=ENCODING, errors="replace")


def _rows(f):
    """The rows of an open file, bounded: ValueError past MAX_ROWS rows or for a field over MAX_FIELD characters."""
    old = csv.field_size_limit()
    csv.field_size_limit(MAX_FIELD)
    try:
        for n, row in enumerate(csv.reader(f)):
            if n > MAX_ROWS:
                raise ValueError(f"the hazmat file holds more than {MAX_ROWS} rows: not read")
            yield row
    except csv.Error as e:
        raise ValueError("the hazmat file has a row the reader cannot parse: a damaged file, not read") from e
    finally:
        csv.field_size_limit(old)


def read_file(path) -> tuple[dict, dict]:
    """({record id: {"number", "rows"}}, stats) of the candidate incidents of the file at path, reported from
    BACKFILL_FROM on: two passes over the file as a stream (module docstring). ValueError when the file cannot be
    read as the hazmat file."""
    stats = {"rows": 0, "record_rows": 0, "short_tail_rows": 0, "fragment_rows": 0, "broken_rows": 0, "incidents": 0,
             "candidates": 0, "before": {"from": BACKFILL_FROM, "by_year": {}, "count": 0}}
    numbers, cand, early = set(), set(), {}
    with _open(path) as f:
        rows = _rows(f)
        head = next(rows, None)
        if head is None or [h.lstrip("﻿") for h in head] != HEADER:
            raise ValueError("the hazmat file's header is not the 82 columns read: a changed file, not read")
        for row in rows:
            stats["rows"] += 1
            if broken_row(row):
                stats["broken_rows"] += 1
                if CANDIDATE.search(",".join(row)):
                    raise ValueError("the hazmat file holds an incident row whose columns are out of place and that "
                                     "names a farm material: a changed file, not read")
                continue
            if not record_row(row):
                stats["fragment_rows"] += 1
                continue
            stats["record_rows"] += 1
            if not full_row(row):
                stats["short_tail_rows"] += 1
            num = row[0].strip()
            numbers.add(num)
            if CANDIDATE.search(row[COL["Name"]] or ""):
                day = report_day(row[COL["Incident Report Date"]])
                if day and day < BACKFILL_FROM:
                    early[num] = day[:4]
                else:
                    cand.add(num)
    stats["incidents"] = len(numbers)
    for num, year in early.items():
        if num not in cand:
            stats["before"]["by_year"][year] = stats["before"]["by_year"].get(year, 0) + 1
            stats["before"]["count"] += 1
    stats["before"]["by_year"] = dict(sorted(stats["before"]["by_year"].items()))
    kept: dict[str, dict] = {}
    with _open(path) as f:
        rows = _rows(f)
        next(rows, None)
        last = None
        for row in rows:
            if record_row(row):
                num = row[0].strip()
                last = num if num in cand else None
                if last:
                    kept.setdefault(record_id(num), {"number": num, "rows": []})["rows"].append(row)
            elif broken_row(row):
                last = None
            elif last:
                kept[record_id(last)]["rows"].append(row)      # a fragment of the selected row before it
    stats["candidates"] = len(kept)
    return kept, stats


def report_day(v: str | None) -> str | None:
    """"YYYY-MM-DD" of an Incident Report Date, or None."""
    t, _ = parse_time(v)
    return t[:10] if t else None


# ---------------------------------------------------------------- dates

MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"), 1)}
ISO_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$")
US_DATE = re.compile(r"^(\d{1,2})/+(\d{1,2})/+(\d{4}|\d{2})\s*(?:@\s*)?(?P<rest>.*)$")
NAMED_DATE = re.compile(r"^([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})\s*(?:@\s*)?(?P<rest>.*)$")
CLOCK = re.compile(r"^(\d{1,2}):?(\d{2})(?::\d{2})?(?:\s*(?P<ap>[AP])\.?\s*M\.?)?$", re.I)
NOON = re.compile(r"^noon\w?$", re.I)


def _year(yy: str, ref_year: int | None) -> int:
    y = int(yy)
    if len(yy) == 4:
        return y
    y += 2000
    return y - 100 if ref_year and y > ref_year else y


def parse_time(v: str | None, ref_year: int | None = None) -> tuple[str | None, str | None]:
    """(ISO in Illinois's time, precision "minute" or "day") of a date as the file writes it (module docstring), or
    (None, None). A time of exactly midnight is the day."""
    t = clean(v)
    if not t:
        return None, None
    m = ISO_DATE.match(t)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh, mm = m.group(4), m.group(5)
    else:
        m = US_DATE.match(t) or NAMED_DATE.match(t)
        if not m:
            return None, None
        if m.re is US_DATE:
            mo, d, y = int(m.group(1)), int(m.group(2)), _year(m.group(3), ref_year)
        else:
            mo = MONTHS.get(m.group(1).lower())
            if not mo:
                mo = next((n for k, n in MONTHS.items() if len(m.group(1)) >= 3 and k.startswith(m.group(1).lower())),
                          None)
            if not mo:
                return None, None
            d, y = int(m.group(2)), int(m.group(3))
        rest = m.group("rest").strip()
        c = CLOCK.match(rest)
        hh, mm = (c.group(1), c.group(2)) if c else ("12", "00") if NOON.match(rest) else (None, None)
        if c and c.group("ap"):
            h = int(hh)
            if not 1 <= h <= 12:
                return None, None
            hh = str(h % 12 + (12 if c.group("ap").upper() == "P" else 0))
    try:
        datetime(y, mo, d)
    except ValueError:
        return None, None
    clock = None
    if hh is not None and int(hh) < 24 and int(mm) < 60 and (int(hh), int(mm)) != (0, 0):
        clock = f"{int(hh):02d}:{mm}"
    return F.local_time(f"{mo:02d}/{d:02d}/{y:04d}", clock)


# ---------------------------------------------------------------- the farm rule

def as_dict(row: list) -> dict:
    """A record row by its column names: every column on a row of 82 fields; on another, the columns before the
    Narrative (the rest is the row's tail)."""
    n = len(HEADER) if full_row(row) else TAIL
    return {HEADER[i]: row[i] for i in range(n)}


def tail_text(row: list) -> str | None:
    """The tail of a record row whose fields from the Narrative on are not in their columns, joined at the commas it
    was cut at."""
    if full_row(row) or len(row) <= TAIL:
        return None
    return ",".join(row[TAIL:]).strip() or None


def split_rows(rows: list[list]) -> tuple[list[list], list[list]]:
    """(record rows, fragment rows) of a saved incident."""
    rec = [r for r in rows if record_row(r)]
    return rec, [r for r in rows if not record_row(r)]


def street_cause(d: dict) -> bool:
    """Whether the Cause of Release repeats the responsible party's street address (the rows before 2006)."""
    c = clean(d.get("Cause of Release")).upper()
    return bool(c) and c == clean(d.get("Street ")).upper()


def narrative(rows: list[list]) -> list[tuple[str, str]]:
    """[(field, text)] of the incident's narrative fields (NARRATIVE_FIELDS) in the file's order, each distinct text
    once; then the tails of rows not in their columns and the fragments, as "the row's tail"."""
    rec, frags = split_rows(rows)
    out, seen = [], set()

    def add(label, text):
        k = clean(text).lower()
        if k and k not in seen:
            seen.add(k)
            out.append((label, str(text).strip()))
    for r in rec:
        d = as_dict(r)
        for f in NARRATIVE_FIELDS:
            if f == "Cause of Release" and street_cause(d):
                continue
            if f in d:
                add(f, d[f])
    for r in rec:
        add("the row's tail", tail_text(r))
    for r in frags:
        add("the row's tail", ",".join(r))
    return out


def material_lines(rows: list[list]) -> list[dict]:
    """The incident's distinct material lines ({column: value} of MATERIAL_COLS), in the file's order."""
    out, seen = [], set()
    for r in split_rows(rows)[0]:
        d = as_dict(r)
        line = {c: d.get(c, "") for c in MATERIAL_COLS}
        k = tuple(clean(v).lower() for v in line.values())
        if k not in seen:
            seen.add(k)
            out.append(line)
    return out


def line_kind(material: str) -> str | None:
    """"livestock", "class", "carcass", "processing" or "other" for a candidate material, None for another."""
    m = material or ""
    if not CANDIDATE.search(m):
        return None
    if PROCESSING_MATERIAL.search(m):
        return "processing"
    # each part of a list read on its own; "No. 2" is a number: "No hog manure; chicken litter" is livestock waste,
    # "No manure released" and "Diesel fuel; no manure" are none
    parts = [M.NUMBER_SIGN.sub("number ", x) for x in re.split(r"[;/]", m)]
    hits = [(x, LIVESTOCK_MATERIAL.search(x)) for x in parts]
    if any(h and not S.NEGATION.search(x[:h.start()]) for x, h in hits):
        return "livestock"
    if any(h for _, h in hits):
        return "other"
    if CARCASS_MATERIAL.search(m):
        return "carcass"
    if CLASS_MATERIAL.search(m):
        return "class"
    return "other"


def _affirmed(clause: str) -> bool:
    return not S.NEGATION.search(M.NUMBER_SIGN.sub("number ", clause))


def farm_class(rows: list[list]) -> dict:
    """{kept, rule, reason, words, lines} of an incident by the rule of "Which incidents are farm waste", never a model.
    lines: the material lines that are livestock waste (by name, or a class line with its source)."""
    lines = material_lines(rows)
    first = as_dict(split_rows(rows)[0][0])
    kinds = [(ln, line_kind(ln["Name"])) for ln in lines]
    texts = [t for _, t in narrative(rows)]
    clauses = [c for t in texts for c in M.own_clauses(t)]
    area = clean(first.get("Area Involved"))
    area_source = [] if processing_area(area) else LIVESTOCK_AREA.findall(area)
    evidence = [e for c in clauses for e in [M.evidence_in(c)] if e and not e["processing"]]
    # a clause that says livestock waste or a livestock operation's waste was released ("Manure from the hog farm
    # spilled"); a clause that only names an operation ("The hog farm is across the road") is none
    source_clauses = [c for c in clauses if M.LIVESTOCK_SOURCE.search(c) and
                      any(e for e in [M.evidence_in(c)] if e and not e["processing"])]
    by_name = [ln for ln, k in kinds if k == "livestock"]
    by_class = [ln for ln, k in kinds if k == "class"]
    farm_lines, words, rule = list(by_name), [ln["Name"].strip() for ln in by_name], "livestock waste"
    if not by_name and by_class and (area_source or evidence):
        farm_lines = by_class
        rule = "class with a livestock source"
        words = [ln["Name"].strip() for ln in by_class] + (
            [f"Area Involved: {area}"] if area_source else [w for e in evidence for w in e["words"]])
    party = " | ".join(x for x in (clean(first.get("Caller Represents")), clean(first.get("Name "))) if x)
    proc = processing_basis(kinds, clauses, party, area)
    if farm_lines:
        if proc and not (source_clauses or area_source):
            return {"kept": False, "rule": None, "reason": "processing_or_packing_waste", "words": proc, "lines": []}
        return {"kept": True, "rule": rule, "reason": None, "words": list(dict.fromkeys(words)), "lines": farm_lines}
    if any(k == "carcass" for _, k in kinds):
        return {"kept": False, "rule": None, "reason": "carcasses", "lines": [],
                "words": [ln["Name"].strip() for ln, k in kinds if k == "carcass"]}
    if proc:
        return {"kept": False, "rule": None, "reason": "processing_or_packing_waste", "words": proc, "lines": []}
    if by_class:
        return {"kept": False, "rule": None, "reason": "material_class_only", "lines": [],
                "words": [ln["Name"].strip() for ln in by_class]}
    return {"kept": False, "rule": None, "reason": "not_livestock_waste", "lines": [],
            "words": [ln["Name"].strip() for ln, k in kinds if k]}


def processing_area(area: str) -> bool:
    """Whether the Area Involved names processing ("hog processing plant", "hog butchering facility")."""
    return bool(PROCESSING_WORD.search(area) or PROCESSING_MATERIAL.search(area))


def processing_basis(kinds: list, clauses: list[str], party: str, area: str = "") -> list[str]:
    """The words that tie the incident's waste to a processing or packing plant (rules 1 to 3 of the module
    docstring), or []. A processor's name does not count where the Area Involved is a road, a rail line, a field or a
    ditch: a hauler's spill there is the load's, whoever called. An Area Involved that names processing counts."""
    out = [f"material: {ln['Name'].strip()}" for ln, k in kinds if k == "processing"]
    if processing_area(area):
        out.append(f"area: {area}")
    if PROCESSOR_PARTY.search(party) and not AWAY.search(area):
        out.append(f"party: {party}")
    for c in clauses:
        if _affirmed(c) and M.EVIDENCE_VERB.search(c) and WASTE_WORD.search(c) and PROCESSING_WORD.search(c):
            out.append(f"narrative: {clean(c)}")
    return out


# ---------------------------------------------------------------- the record

def water_answer(medium: str, texts: list[str]) -> dict:
    """{answer, words, waterbody_text, hedged_words, drain_words} (module docstring): the coded medium listing Water is
    yes, quoted; otherwise the shared clause rules on the narrative fields (a text in capitals read through its
    reading copy and quoted in the source's own words)."""
    coded = bool(WATER_MEDIUM.search(medium or ""))
    w = S.water_reached([{"medium": "Surface Water", "farm": True}] if coded else [], texts)
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    if coded:
        said = f"Media or medium into which the release occurred: {clean(medium)}"
        shared = "Medium: Surface Water"
        words = [said] + [x for x in (w.get("words") or "").split(". ") if x and x != shared] if \
            w["answer"] == "yes" else [said]
        hedged = [x for x in (w.get("hedged_words") or "").split(". ") if x and x != shared]
        return {"answer": "yes", "words": ". ".join(words), "waterbody_text": w.get("waterbody_text"),
                "hedged_words": ". ".join(hedged) or None,
                "drain_words": S._restore(S.drain_entered(norm), sentences)}
    drain = S._restore(S.drain_entered(norm), sentences) if w["answer"] != "no" else None
    return {**w, "drain_words": drain}


# Who speaks in an incident report (kind_of, module docstring "record_kind"): the file names the caller (Caller), whom
# the caller represents (Caller Represents) and the responsible party (Responsible Party Name, the column "Name ")
_THIRD = S.THIRD_PARTY
# a Caller Represents value that is a third party itself, and one that is a citizen (then the caller is the party
# only by the whole name)
THIRD_REP = re.compile(r"\b(?:neighbou?rs?|anonymous|residents?|homeowners?|complainants?|complaint)\b", re.I)
CITIZEN_REP = re.compile(r"^\W*(?:private\s+|concerned\s+)?citizen\b|\bindependent\s+individual\b", re.I)
SELF_REP = re.compile(r"^\W*\(?(?:caller\s+is\s+(?:a\s+)?)?(?:self(?:[-\s]employed)?|himself|herself|"
                      r"calling\s+on\s+(?:his|her)\s+own\s+behalf|property\s+owner|land\s?owner|farmer)\W*$", re.I)
# an official body: a sheriff, the police, a fire department, an emergency management or ESDA office, IDOT, IDNR,
# IEPA, another state's department, a public commission ("Ohio River Valley Water Sanitation Commission"; a livestock
# commission company is none)
OFFICIAL_REP = re.compile(r"\b(?:sheriff\S*|police|fire\s+(?:department|dept\.?|district|protection)|"
                          r"emergency\s+management|(?-i:EMA|ESDA|IDOT|IDNR|IEPA|DNR|ISP)|dep(?:artmen)?t\.?\s+of|"
                          r"state\s+police|(?:water|sanitation|river|conservation|highway|road|county|state|public)\s+"
                          r"(?:[\w-]+\s+){0,2}?commiss?ion)\b", re.I)
# a third party who speaks or is the source: an anonymous caller or complaint, a complaint's words retold, a report
# or complaint "not been confirmed", a third party who called, said or saw, a call or complaint received from one;
# never one who was told or advised ("the homeowners were advised to make a report if it happened again")
ANONYMOUS = re.compile(r"\banonymous\w*|\bcomplaint\s+(?:stated|said|says|reported|alleged|claimed)\b", re.I)
UNCONFIRMED = re.compile(r"\b(?:has|have|had)\s+not\s+been\s+(?:confirmed|verified)\b", re.I)
TOLD_WORD = re.compile(r"\b(?:complain\w*|reports?|reported|allegations?|alleg\w*|anonymous\w*)\b", re.I)
SPEAKER = re.compile(rf"\b(?:(?:a|an|the|one)\s+)?(?:{_THIRD})\s+(?!(?:was|were|been|is|are)\s+(?:advised|told|informed)\b)"
                     r"(?:[\w-]+\s+)?(?:called|calls|reported|reports|said|"
                     r"says|stated|states|told|saw|complained|noticed|observed|contacted|advised|claims?|claimed)\b|"
                     r"\b(?:received|took|got)\s+(?:a|an)\s+(?:call|complaint|report|tip)\s+(?:from|of|about)\s+"
                     rf"(?:(?:a|an|the)\s+)?(?:[\w-]+\s+)?(?:{_THIRD})\b|\bcaller\s+is\s+(?:a|an|the)\s+(?:{_THIRD})\b",
                     re.I)
# another's place as the source: the farm across the road or next door, a neighbour's farm, the property next to the
# farm, the neighbour the caller works for; a neighbouring farm or property (NEAR_PLACE) may be only where the waste
# went ("water used to wash ditch and neighboring property") and counts only with the loose reading
NEAR_PLACE = re.compile(r"\bneighbou?ring\s+(?:[\w-]+\s+){0,2}?(?:farms?|propert\w*|operations?|facilit\w*)\b", re.I)
OTHER_PLACE = re.compile(r"\bneighbou?r(?:'s|’s|s'|s’)\s+|\bnext\s+door\b|\bacross\s+the\s+(?:road|street)\b|"
                         r"\bdown\s+the\s+road\b|\b(?:property|land|house|home)\s+next\s+to\b|\bnext\s+to\s+the\b|"
                         r"\b(?:working|works)\s+for\s+(?:a|an|the)\b", re.I)
# the caller speaks of others' acts: "He stated they are dumping the material on frozen ground"
OF_OTHERS = re.compile(r"\b(?:he|she|caller)\s+(?:stated|said|says|reported|advised)\s+(?:that\s+)?they\s+"
                       r"(?:are|were|have|had|keep)\b", re.I)
# the caller speaks for the party: its contractor, consultant, farmer, owner or operator; the caller's family's place;
# the caller's own repair or clean-up
OWN_CALLER = re.compile(r"\bcaller\s+is\s+(?:the\s+|a\s+)?(?:contractor|consultant|farmer|owner|operator|manager|"
                        r"employee|hauler)\b|\bcaller(?:'s|’s)\s+(?:parents?|father|mother|family)(?:'s|’s)?\s+property\b|"
                        r"\bcaller\s+(?:will\s+be\s+|is\s+|was\s+|will\s+)?(?:repairing|cleaning\s+up|doing\s+(?:own\s+)?"
                        r"clean|do(?:ing)?\s+the\s+clean|handle\s+(?:the\s+)?clean|handling\s+(?:the\s+)?clean|"
                        r"repair|did\s+(?:the\s+)?clean)\w*", re.I)
SUSPECTED = re.compile(r"\bsuspect\w*|\bpossibl[ey]\b|\bprobabl[ey]\b|\bmay\s+be\b|\bmaybe\b|\bmight\s+be\b|"
                       r"\bunconfirmed\b|\bbelieved?\s+to\s+be\b", re.I)
RELEASE_WORD = re.compile(r"\b(?:releas\w*|discharg\w*|spill\w*|overflow\w*|leak\w*|run-?off|dump\w*|pump\w*|from\s+"
                          r"(?:a|an|the)\s+(?:hog|swine|dairy|cattle|poultry|livestock)\b)", re.I)
NEGATED = re.compile(r"\b(?:no|not|never|nor|none|without|non)\b|n't", re.I)
NAME_WORD = re.compile(r"[A-Za-z]{4,}")
NOT_A_NAME = {"farm", "farms", "pork", "dairy", "swine", "hogs", "cattle", "company", "brothers", "bros", "family",
              "incorporated", "limited", "corporation", "corp", "enterprises", "group", "partnership", "services",
              "unknown", "self", "citizen", "private", "himself", "herself", "calling", "behalf", "feed", "feedlot",
              "feedlots", "ranch", "pumping", "custom", "livestock", "trucking", "estate", "land", "owner", "property",
              "association", "homeowners", "concerned", "independent", "individual", "resident", "neighbor"}
# place words name a place, not a party ("Spring Lake Homeowners Association", "Spring Lake Pork")
PLACE_WORD = {"spring", "springs", "lake", "lakes", "river", "creek", "valley", "hill", "hills", "prairie", "ridge",
              "grove", "county", "north", "south", "east", "west", "central", "illinois", "mississippi", "meadow",
              "meadows", "view", "point", "park", "city", "town", "road", "route", "highway", "pond", "rock", "oak",
              "cedar", "pine", "pines", "maple", "forest", "woods", "bluff", "bluffs", "bottom", "bottoms"}
KIND_BASIS = {
    "finding": "IEMA's record, with an official's finding",
    "responder": "IEMA's record of an official's report",
    "own report": "IEMA's record of the responsible party's own report",
    "third party": "Complaint. The record gives a third party's account",
    "undecided": "IEMA's record of a call"}


def _names(v: str | None) -> set[str]:
    return {w.lower() for w in NAME_WORD.findall(v or "")} - NOT_A_NAME - PLACE_WORD


FORM_WORD = re.compile(r"\b(?:the|inc|llc|ltd|incorporated|limited|corp|corporation|co|company)\b\.?", re.I)


def _letters(v: str) -> str:
    return re.sub(r"[^a-z0-9]", "", FORM_WORD.sub(" ", v.lower()))


def same_party(a: str | None, b: str | None, whole: bool = False) -> bool:
    """Whether two names as the file writes them name the same party: the same letters and digits once the business
    form words are dropped ("E3X LLC", "E3X"; "Sample Spreading", "SampleSpreading"), one held whole in the other
    ("PAT EXAMPLE/EXAMPLE PORK FARM", "EXAMPLE PORK FARM"), or (unless whole) every name word of the shorter in the
    longer, one of them no place word ("SAMPLE RIDGE AB FARMS INC.", "SAMPLE RIDGE PRIMARY AB FARMS"), or a name word of four letters or more in
    common that is no business or place word ("Toby Example", "Tony Example"; "Spring Lake Homeowners Association"
    and "Spring Lake Pork" share only place words); a placeholder ("Unknown", "#3", "self") names no party."""
    if not a or not b or PLACEHOLDER.match(a) or PLACEHOLDER.match(b):
        return False
    x, y = _letters(a), _letters(b)
    if x and x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x)):
        return True
    if whole:
        return False
    wa, wb = (set(re.findall(r"[a-z0-9]{2,}", FORM_WORD.sub(" ", v.lower()))) - NOT_A_NAME for v in (a, b))
    short, long_ = sorted((wa, wb), key=len)
    if short and short <= long_ and short - PLACE_WORD:
        return True                     # "CEDAR RIDGE SPF FARMS INC." in "CEDAR RIDGE PRIMARY SPF FARMS"
    return bool(_names(a) & _names(b))


def _clauses(texts: list[str]) -> list[str]:
    return [p for t in texts for c in S.clauses(t or "") for p in (S.parts(c) or [c]) if p.strip()]


def _denied(before: str) -> bool:
    """Whether a negation earlier in the part reaches the word: none of a comma, semicolon or "but" stands between
    ("Caller did not see the spill himself, a man down the road told him ..." keeps "down the road")."""
    m = None
    for m in NEGATED.finditer(before):
        pass
    return bool(m) and not re.search(r"[,;]|\bbut\b", before[m.end():], re.I)


def _undenied(part: str, rx: re.Pattern) -> str | None:
    """Every match of rx in a part, the first that no negation earlier in the part denies ("There have been no
    complaints" denies; "Caller does not wish to remain anonymous" denies)."""
    for m in rx.finditer(part):
        if not _denied(part[:m.start()]):
            return m.group(0)
    return None


def _third_clause(parts: list[str], loose: bool = False) -> str | None:
    """The first part that gives a third party speaking or as the source (SPEAKER, ANONYMOUS, an unconfirmed
    complaint or report, another's place), not denied; with loose, also a third-party word that is a person speaking
    (the shared third_party: not denied, not only a place's owner) or the caller speaking of others' acts
    (OF_OTHERS)."""
    for p in parts:
        if _undenied(p, ANONYMOUS) or _undenied(p, SPEAKER) or _undenied(p, OTHER_PLACE) or \
                (UNCONFIRMED.search(p) and TOLD_WORD.search(p)):
            return p.strip()
        if loose and (S.third_party(p) or _undenied(p, NEAR_PLACE) or OF_OTHERS.search(p)):
            return p.strip()
    return None


def _own_caller(parts: list[str]) -> str | None:
    for p in parts:
        if OWN_CALLER.search(p) and not NEGATED.search(p) and not S.third_party(p) and \
                not OTHER_PLACE.search(p) and not NEAR_PLACE.search(p):
            return p.strip()
    return None


def kind_of(first: dict, texts: list[str]) -> dict:
    """{kind, rule, words, undecided} of an incident by who speaks (module docstring "record_kind"), by fixed rules in
    this order: an official's own finding in the narrative (the shared staff_finding, "finding"); a third party
    speaking or as the source in the narrative, then an anonymous caller ("third party", a complaint); a Caller
    Represents that is a third party; a caller who represents an official body ("responder"; undecided beside a
    third-party word, or where the release is given as suspected); a caller or Caller Represents that names the
    responsible party, or a caller the narrative says speaks for the party ("own report"); a citizen caller, or a
    caller for himself beside a third party's words, who is not the responsible party ("third party"); else IEMA's
    record, undecided."""
    caller, rep, party = clean(first.get("Caller")), clean(first.get("Caller Represents")), clean(first.get("Name "))
    cause = "" if street_cause(first) else clean(first.get("Cause of Release"))
    said = [f"Caller: {caller}"] if caller else []
    said += [f"Caller Represents: {rep}"] if rep else []
    said += [f"Responsible Party Name: {party}"] if party else []
    who = "; ".join(said)
    parts = _clauses(texts)
    found = S.staff_finding(texts, ("IEMA", "IEPA", "IDNR", "IDOA", "IDPH"))
    if found:
        return {"kind": "agency_record", "rule": "finding", "words": found, "undecided": None}
    third = _third_clause(parts)
    if third or _undenied(caller, ANONYMOUS):
        return {"kind": "complaint", "rule": "third party", "words": third or who, "undecided": None}
    if rep and THIRD_REP.search(rep) and not NEGATED.search(rep):
        return {"kind": "complaint", "rule": "third party", "words": who, "undecided": None}
    if rep and OFFICIAL_REP.search(rep):
        loose = _third_clause(parts, loose=True)
        if loose:
            return {"kind": "agency_record", "rule": "responder", "words": f"{who}. {loose}",
                    "undecided": "an official's report beside a third party's words"}
        hedged = next((p.strip() for p in ([cause] if cause else []) + parts
                       if SUSPECTED.search(p) and (RELEASE_WORD.search(p) or p == cause)), None)
        if hedged:
            return {"kind": "agency_record", "rule": "responder", "words": f"{who}. {hedged}",
                    "undecided": "an official's report of a release given as suspected or possible"}
        return {"kind": "agency_record", "rule": "responder", "words": who, "undecided": None}
    citizen = bool(rep and CITIZEN_REP.search(rep))
    if same_party(caller, party, whole=citizen) or (not citizen and same_party(rep, party)):
        return {"kind": "agency_record", "rule": "own report", "words": who, "undecided": None}
    own = _own_caller(parts)
    if own:
        return {"kind": "agency_record", "rule": "own report", "words": own, "undecided": None}
    if citizen:
        return {"kind": "complaint", "rule": "third party", "words": who, "undecided": None}
    if not rep or SELF_REP.match(rep):
        loose = _third_clause(parts, loose=True)
        if loose:
            return {"kind": "complaint", "rule": "third party", "words": f"{who}. {loose}".lstrip(". "),
                    "undecided": None}
    return {"kind": "agency_record", "rule": "undecided", "words": None,
            "undecided": "the record does not say whether the caller is the responsible party"}


GALLONS = re.compile(r"^(?:(?P<est>approx(?:imately|\.)?|about|around|est(?:imated|\.)?|~)\s*)?"
                     r"(?P<n>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(?:gal(?:lon)?s?\.?)"
                     r"(?:\s*\(?(?P<est2>est(?:imate[d]?|\.)?)\)?)?$", re.I)
ESTIMATE = re.compile(r"\b(?:approx\w*|about|around|est\w*|estimate[sd]?)\b|~|\babt\b", re.I)


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text, estimated} of the farm lines' Amount Released (module
    docstring)."""
    amounts = [clean(ln.get("Amount Released")) for ln in lines]
    if not any(re.search(r"\d", a) for a in amounts):
        return {}
    out = {"quantity_as_written": "; ".join(a for a in amounts if a),
           "estimated": any(ESTIMATE.search(a) for a in amounts)}
    found = [GALLONS.match(a) for a in amounts]
    if found and all(found):
        try:
            total = sum((Decimal(m.group("n").replace(",", "")) for m in found), Decimal(0))
        except InvalidOperation:
            return out
        if total > 0:
            out["volume_gal"] = float(total)
            whole = total == total.to_integral_value()
            n = f"{int(total):,}" if whole else f"{total.normalize():,f}"
            out["volume_text"] = f"{n} {'gallon' if total == 1 else 'gallons'}"
    return out


def animal_from(lines: list[dict], texts: list[tuple[str, str]], party: str | None,
                caller: str | None) -> tuple[str, str | None]:
    """(animal, basis) by the shared animal rule (ia_dnr_focomp_spills.animal_of), never a model: the material, then
    each narrative field, then the responsible party's name, then Caller Represents."""
    material = "; ".join(ln["Name"].strip() for ln in lines)
    a, b = S.animal_of(material, None, None, [])
    if a != "not stated":
        return a, b
    for label, text in texts:
        a, b = S.animal_of(None, None, None, [text])
        if a != "not stated":
            return a, (b or "").replace("the incident statement", f'the field "{label}"' if label in NARRATIVE_FIELDS
                                        else label, 1)
    for label, name in (("the responsible party", party), ("Caller Represents", caller)):
        if name and not PLACEHOLDER.match(name):
            a, _ = S.animal_of(None, name, None, [])
            if a != "not stated":
                return a, f'{label}: "{name}"'
    return "not stated", None


def times(first: dict) -> dict:
    """{started_at, started_basis, precision, start_basis, reported_at, reported_precision} (module docstring)."""
    reported, rp = parse_time(first.get("Incident Report Date"))
    ref = int(reported[:4]) if reported else None
    out = {"reported_at": reported, "reported_precision": rp, "started_at": None, "precision": None,
           "started_basis": None, "start_basis": None}
    occ_unknown = bool(UNKNOWN_BOX.match(first.get("Check if Unknown (Occurrence)") or ""))
    disc_unknown = bool(UNKNOWN_BOX.match(first.get("Check if Unknown (Discovered)") or ""))
    if not occ_unknown:
        for col in ("Date Time Incident Occurred ", "Date Time Occurred"):
            t, p = parse_time(first.get(col), ref)
            if t:
                out.update(started_at=t, precision=p, started_basis="occurred", start_basis=f'"{col.strip()}"')
                return out
    if not disc_unknown:
        t, p = parse_time(first.get("Date Time Discovered"), ref)
        if t:
            why = " (the occurrence is marked unknown)" if occ_unknown else " (the report gives no occurrence time)"
            out.update(started_at=t, precision=p, started_basis="discovered",
                       start_basis=f'"Date Time Discovered"{why}')
    return out


def _diff(first: list, row: list) -> dict:
    """The columns of a further record row that differ from the first row (its tail as served when either row's tail
    is not in its columns)."""
    a, b = as_dict(first), as_dict(row)
    out = {k: v for k, v in b.items() if a.get(k) != v}
    if not full_row(row):
        out["_tail"] = row[TAIL:]
    return out


def agencies(rec_rows: list[list]) -> list[dict]:
    """[{name, notified_at, how}] of the agencies notified, in the file's order, from the rows whose tail is in its
    columns."""
    out, seen = [], set()
    for r in rec_rows:
        if not full_row(r):
            continue
        d = as_dict(r)
        item = {"name": d["Agency Notified Name"].strip() or None, "notified_at": d["Date Time Agency Notified"].strip()
                or None, "how": d["Fire Police or Sheriff Contacted?"].strip() or None}
        k = tuple(item.values())
        if item["name"] and k not in seen:
            seen.add(k)
            out.append(item)
    return out


LIMITS = ("A call reported to IEMA's communications center and sent to the agencies listed. The file gives the times "
          "of the call, the incident and its discovery, the material and amount as reported, the medium the release "
          "entered, the place by address and county, and the caller's and responsible party's names. It holds no map "
          "point and no end time.")
TIME_NOTE = ("The file's times are read as Illinois (Central) time; the file states no time zone. Times are kept to "
             "the minute. A time of exactly midnight, or a date with no readable time, is read as the day.")


def make_record(rid: str, saved: dict, at: str, detail: dict | None = None) -> dict | None:
    """The farm_release record of a saved incident, or None when the rule does not keep it. detail: what IEMA's page
    for the incident gave (state details; read_detail)."""
    rows = saved.get("rows") or []
    rec_rows, frags = split_rows(rows)
    if not rec_rows:
        return None
    cls = farm_class(rows)
    if not cls["kept"]:
        return None
    first = as_dict(rec_rows[0])
    texts = narrative(rows)
    plain = [t for _, t in texts]
    medium = clean(first.get("Media or medium into which the release occurred"))
    w = water_answer(medium, plain)
    kind = kind_of(first, plain)
    if kind["kind"] == "complaint" and w["answer"] == "yes":
        # a third party's account reaches no water, coded or told: its words stay in raw._water_words
        w = {**w, "answer": "not stated", "words": None, "waterbody_text": None, "drain_words": None,
             "hedged_words": ". ".join(x for x in (w.get("words"), w.get("hedged_words")) if x) or None}
    t = times(first)
    lines = cls["lines"]
    q = quantity(lines)
    party = clean(first.get("Name ")) or None
    caller_rep = clean(first.get("Caller Represents")) or None
    animal, basis = animal_from(lines, texts, party, caller_rep)
    cause = None if street_cause(first) else (clean(first.get("Cause of Release")) or None)
    farm = {"record_kind": kind["kind"],
            "material_as_written": "; ".join(dict.fromkeys(ln["Name"].strip() for ln in lines)),
            "animal": animal, "water_reached": w["answer"]}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if cause and not PLACEHOLDER.match(cause):
        farm["cause_as_written"] = cause
    if party and not PLACEHOLDER.match(party):
        farm["facility_as_written"] = party
    fish = W.fish_kill_of(plain)
    if fish is not None:
        farm["fish_kill"] = fish
    county = clean(first.get("Incident Location County")) or clean(first.get("County")) or None
    raw = {"incident_number": saved.get("number") or rid, "state": "IL", "county": county,
           "city": clean(first.get("Incident Location City")) or clean(first.get("City")) or None,
           "street": clean(first.get("Street Address of Incident Location")) or clean(first.get("Street")) or None,
           "state_as_written": clean(first.get("State")) or None,
           "area_involved": clean(first.get("Area Involved")) or None, "medium": medium or None,
           "incident_type": clean(first.get("Hazmat Incident Type  HAZMAT")) or None,
           "data_input_status": clean(first.get("Data Input Status")) or None,
           "milepost": clean(first.get("Milepost")) or None,
           "plss": {k.lower(): clean(first.get(k)) or None for k in ("Section", "Township", "Range")},
           "caller": clean(first.get("Caller")) or None, "caller_represents": caller_rep,
           "responsible_party": party,
           "times_as_written": {k.strip(): clean(first.get(k)) or None for k in (
               "Incident Report Date", "Date Entered", "Date Time Occurred", "Date Time Incident Occurred ",
               "Check if Unknown (Occurrence)", "Date Time Discovered", "Check if Unknown (Discovered)")},
           "start_basis": t["start_basis"], "reported_at_precision": t["reported_precision"], "time_zone": TZ_NAME,
           "time_note": TIME_NOTE,
           "date_basis": ("Incident Report Date is when IEMA took the call; the incident's start is the time it "
                          "occurred, else the time it was discovered, as IEMA entered them; Central time"),
           "materials": material_lines(rows), "agencies_notified": agencies(rec_rows),
           "narrative": "\n\n".join(f"{label}: {text}" for label, text in texts) or None,
           "row": as_dict(rec_rows[0]),
           "other_rows": [_diff(rec_rows[0], r) for r in rec_rows[1:]],
           "farm_rule": {"rule": cls["rule"], "words": cls["words"]},
           "point_basis": "The file gives the place by street, county and survey section (PLSS), with no latitude or "
                          "longitude.",
           "limits": LIMITS, "first_seen_at": saved.get("first_seen_at"), "_read_at": saved.get("last_in_file_at")
           or at}
    raw["record_kind_basis"] = KIND_BASIS[kind["rule"]] + (f': "{kind["words"]}".' if kind.get("words") else ".")
    if kind["undecided"]:
        raw["_record_kind_undecided"] = kind["undecided"]
    if any(not full_row(r) for r in rec_rows):
        raw["row_tails"] = [r[TAIL:] for r in rec_rows if not full_row(r)]
    if frags:
        raw["fragments"] = frags
    if street_cause(first):
        raw["cause_note"] = ("Cause of Release holds the responsible party's street address, as in the file's rows "
                             "before 2006; the record gives no cause.")
    if t["started_at"]:
        raw["started_basis"] = t["started_basis"]       # the source's word for the time used as the start
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the report says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if saved.get("left_file_at"):
        raw["_not_in_file_since"] = saved["left_file_at"]
        raw["no_longer_listed_since"] = saved["left_file_at"][:10]
        raw["last_seen_in_file"] = (saved.get("last_in_file_at") or "")[:10] or None
    material = "; ".join(dict.fromkeys(ln["Name"].strip() for ln in material_lines(rows) if ln["Name"].strip()))
    lat = lon = None
    page = detail if isinstance(detail, dict) else {}
    if page.get("lat") is not None and page.get("lon") is not None:
        lat, lon = page["lat"], page["lon"]
        raw["point_as_written"] = page.get("as_written")
        raw["point_basis"] = (f"IEMA's page for the incident gives Latitude {page['as_written']['Latitude']} and "
                              f"Longutude {page['as_written']['Longutude']} (read {page['read_at'][:10]}); the point "
                              "is carried as given")
    elif page.get("read_at"):
        raw["point_basis"] = ("The file gives the place by street, county and survey section (PLSS), with no latitude "
                              "or longitude; IEMA's page for the incident gives none either.")
    return event(source_id=SOURCE_ID, source_record_id=rid, event_type="farm_release", status="unknown",
                 waterbody_text=w.get("waterbody_text"), lat=lat, lon=lon,
                 coord_source="source" if lat is not None else None,
                 started_at=t["started_at"], ended_at=None, time_precision=t["precision"] or t["reported_precision"],
                 reported_at=t["reported_at"], published_at=None, source_updated_at=None,
                 fetched_at=saved.get("last_in_file_at") or at, material=material or None,
                 volume_gal=q.get("volume_gal"), volume_text=q.get("volume_text"),
                 estimate_flag="estimated" if q.get("estimated") else "unknown", authority=AUTHORITY,
                 source_url=DETAIL_URL.format(num=quote(saved.get("number") or rid)), raw=raw,
                 parse_error=None if (t["started_at"] or t["reported_at"]) else "no date the reader can read",
                 farm=farm)


# ---------------------------------------------------------------- the state

def classify(kept: dict) -> tuple[dict, dict]:
    """({record id: incident} the rule keeps, {reason: [incident numbers]} it leaves out)."""
    keep, left = {}, {}
    for rid, inc in kept.items():
        cls = farm_class(inc["rows"])
        if cls["kept"]:
            keep[rid] = inc
        else:
            left.setdefault(cls["reason"], []).append(inc["number"])
    return keep, {k: sorted(v) for k, v in sorted(left.items())}


def check_read(state: dict, keep: dict, stats: dict) -> None:
    """ValueError (the saved records stay) when the read is short of the last good one (module docstring)."""
    prev = (state.get("file") or {}).get("stats") or {}
    if not stats.get("record_rows") or not keep:
        raise ValueError("the hazmat file holds no farm waste incident: a damaged file, the saved records stay")
    for k, what in (("record_rows", "rows"), ("incidents", "incident numbers")):
        if prev.get(k) and stats[k] < SHORT_SHARE * prev[k]:
            raise ValueError(f"the hazmat file holds {stats[k]} {what} where the last read held {prev[k]}: a short "
                             "file, the saved records stay")
    listed = [r for r in (state.get("incidents") or {}).values() if not r.get("left_file_at")]
    if listed and len(keep) < SHORT_SHARE * len(listed):
        raise ValueError(f"the hazmat file holds {len(keep)} farm waste incidents where {len(listed)} are saved: a short "
                         "file, the saved records stay")


def _cells(row: list) -> list[tuple[int, str]]:
    """The filled cells of a row as (position, column), a row's tail and a fragment counted as filled text."""
    if record_row(row):
        out = [(i, h) for i, (h, v) in enumerate(as_dict(row).items()) if clean(v)]
        return out + ([(TAIL, "Narrative")] if tail_text(row) else [])
    return [(0, "fragment")] if clean(",".join(row)) else []


def lost_values(saved: list[list], new: list[list]) -> list[str]:
    """What a re-read of a saved incident loses, row by row in the file's order: every column a saved row fills that
    the new row at the same place leaves empty, and "rows" when the new rows (fragments included) are fewer."""
    if not saved:
        return []
    lost = []
    if len(new) < len(saved):
        lost.append("rows")
    for old, cur in zip(saved, new):
        have = {c for _, c in _cells(cur)}
        lost += [c for _, c in _cells(old) if c not in have]
    return list(dict.fromkeys(lost))


def fold(state: dict, kept: dict, stats: dict, head: dict, at: str) -> None:
    """Merge a good read into state (check_read first): each kept incident replaces its saved rows; a saved incident the
    file no longer holds keeps its record (left_file_at); one the file holds that the rule no longer keeps is
    withdrawn."""
    saved = state.setdefault("incidents", {})
    kept_saved = []
    for rid, inc in kept.items():
        r = saved.get(rid)
        lost = lost_values((r or {}).get("rows") or [], inc["rows"])
        if lost:
            # a re-read that empties a value the saved rows hold keeps the saved rows whole, before the rule reads them
            r["kept_saved"] = {"at": at, "columns": lost}
            kept_saved.append(rid)
            inc["rows"] = r["rows"]
            inc["held"] = True
    keep, left = classify(kept)
    stats["left_out"] = {"by_reason": {k: len(v) for k, v in left.items()}, "incidents": left,
                         "before": stats.pop("before", None)}
    check_read(state, keep, stats)
    gone = sorted(rid for rid in saved if rid in kept and rid not in keep)
    for rid in gone:
        del saved[rid]
    stats["withdrawn"] = gone
    for rid, inc in keep.items():
        r = saved.setdefault(rid, {"first_seen_at": at})
        if not inc.get("held"):
            r["number"] = inc["number"]
            r["rows"] = inc["rows"]
            r.pop("kept_saved", None)
        r["last_in_file_at"] = at
        r.pop("left_file_at", None)
    for rid, r in saved.items():
        if rid not in keep and not r.get("left_file_at"):
            r["left_file_at"] = at
    f = state.setdefault("file", {})
    f.pop("last_failure", None)
    f.update({k: v for k, v in head.items() if v is not None})
    f["read_at"] = at
    stats["kept_saved"] = sorted(kept_saved)
    f["stats"] = stats


def records(state: dict, at: str) -> tuple[list[dict], list[str]]:
    """(records, withdrawn): one record per saved incident the rule keeps, newest report first; a saved incident the
    rule no longer keeps is withdrawn here too, before the next read removes it."""
    out, off = [], []
    details = state.get("details") or {}
    for rid, saved in sorted((state.get("incidents") or {}).items()):
        rec = make_record(rid, saved, at, details.get(rid))
        if rec is None:
            off.append(rid)
        else:
            out.append(rec)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, off


# ---------------------------------------------------------------- the network

def _take(counter: Requests) -> None:
    if not counter.take():
        raise ValueError("the run's request budget is spent")


def http_date(v: str) -> str | None:
    """An HTTP date ("Mon, 21 Dec 2026 09:29:28 GMT") as ISO UTC ("2026-12-21T09:29:28Z"), or None: the header's own
    text is never kept or printed."""
    try:
        t = parsedate_to_datetime(v)
    except (TypeError, ValueError, IndexError):
        return None
    if t is None or t.tzinfo is None:
        return None
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def head_file(counter: Requests, session=None) -> dict:
    """{last_modified (ISO UTC), content_length} of the file by one HEAD request, counted; a redirect or an answer with no
    Last-Modified is a failed read."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).head(URL, headers=HEADERS, timeout=(20, 60), allow_redirects=False)
    if r.is_redirect:
        raise ValueError("the hazmat file's address answered with a redirect")
    r.raise_for_status()
    lm = http_date((r.headers.get("Last-Modified") or "").strip())
    if not lm:
        raise ValueError("the hazmat file's address gave no Last-Modified the reader can read")
    try:
        size = int(r.headers.get("Content-Length") or 0) or None
    except (TypeError, ValueError):
        size = None
    return {"last_modified": lm, "content_length": size}


def download_file(counter: Requests, dest: Path, session=None) -> int:
    """The file by one GET, counted, written to dest as it is received and held to MAX_BYTES: a stated Content-Length
    over the limit is refused before the body is read; a body that passes the limit or ends short of its stated length
    is dropped. Returns the bytes written. ValueError on any of these."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).get(URL, headers=HEADERS, timeout=(20, 600), stream=True, allow_redirects=False)
    try:
        if r.is_redirect:
            raise ValueError("the hazmat file's address answered with a redirect")
        r.raise_for_status()
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > MAX_BYTES:
            raise ValueError(f"the hazmat file states {stated} bytes, over the limit of {MAX_BYTES}: not read")
        n = 0
        with open(dest, "wb") as f:
            for piece in r.iter_content(1 << 20):
                n += len(piece)
                if n > MAX_BYTES:
                    raise ValueError(f"the hazmat file passed the limit of {MAX_BYTES} bytes: dropped")
                f.write(piece)
        if stated and n != stated:
            raise ValueError(f"the hazmat file ended after {n} of its {stated} bytes: dropped")
        return n
    finally:
        r.close()


# ---------------------------------------------------------------- the incident pages (the point)

# a labelled cell of the page and the cell after it, whatever markup the value is wrapped in
PAGE_FIELD = re.compile(r"(?is)>\s*(Incident Number|Latitude|Longutude|Longitude)\s*:\s*</td>\s*<td[^>]*>(.*?)</td>")
PAGE_END = re.compile(r"(?i)</html>\s*$")
NUMBER_TEXT = re.compile(r"^-?\d{1,3}(?:\.\d+)?$")


def detail_point(body: str, number: str) -> dict:
    """{lat, lon, as_written} from IEMA's page for an incident, or {} when the page is whole and gives no point: the
    Latitude and Longutude cells are there and blank or zero, or the point lies outside IL_BOX. ValueError (a failed
    read: the saved record stays and the page is read again) when the page is cut short (no closing </html>), is not
    the incident's own (its Incident Number), lacks the Latitude or Longutude cell, or holds a value that is not a
    plain number."""
    if not PAGE_END.search(body or ""):
        raise ValueError("the incident page ends before its close")
    got = {}
    for m in PAGE_FIELD.finditer(body or ""):
        value = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        got.setdefault(m.group(1).title().replace("Longitude", "Longutude"), " ".join(value.split()))
    if (got.get("Incident Number") or "").replace(" ", "-") != number.replace(" ", "-"):
        raise ValueError("the incident page does not name the incident asked for")
    if "Latitude" not in got or "Longutude" not in got:
        raise ValueError("the incident page lacks its Latitude or Longutude cell")
    la, lo = got["Latitude"], got["Longutude"]
    if any(v and not NUMBER_TEXT.match(v) for v in (la, lo)):
        # a cell that is not blank and not a number ("unavailable", "41 deg N"), even beside a blank one: a failed read
        raise ValueError("the incident page's Latitude or Longutude is not a plain number")
    if not la or not lo:
        return {}
    lat, lon = float(la), float(lo)
    if lat == 0 or lon == 0:
        return {}
    s, n, w, e = IL_BOX
    if not (s <= lat <= n and w <= lon <= e):
        return {}
    return {"lat": lat, "lon": lon, "as_written": {"Latitude": la, "Longutude": lo}}


def detail_due(state: dict, recs: list[dict], at: str) -> list[str]:
    """The kept incidents whose page has not been read (or whose last read failed DETAIL_RETRY_H hours ago or more),
    newest report first."""
    details = state.get("details") or {}
    due = []
    for r in recs:                      # records() order: newest report first
        d = details.get(r["source_record_id"]) or {}
        if d.get("read_at"):
            continue
        wait = min(DETAIL_RETRY_H, 2 ** max(int(d.get("failures") or 1) - 1, 0))     # 1, 2, 4 ... 24 hours
        if d.get("failed_at") and _hours_since(d["failed_at"], at) < wait:
            continue
        due.append(r["source_record_id"])
    return due


def read_detail(counter: Requests, number: str, session=None) -> str:
    """One incident page by one GET, counted, held to MAX_DETAIL_BYTES; no redirect followed."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = (session or requests).get(DETAIL_URL.format(num=quote(number)), headers=HEADERS, timeout=(20, 60),
                                  stream=True, allow_redirects=False)
    try:
        if r.is_redirect:
            raise ValueError("the incident page answered with a redirect")
        r.raise_for_status()
        body = b""
        for piece in r.iter_content(1 << 16):
            body += piece
            if len(body) > MAX_DETAIL_BYTES:
                raise ValueError("the incident page passed its size limit")
        return body.decode("utf-8", errors="replace")
    finally:
        r.close()


def read_details(state: dict, recs: list[dict], counter: Requests, at: str, session=None) -> tuple[int, list[str]]:
    """Up to DETAIL_BUDGET incident pages (detail_due), each saved in state details: the point or that the page gives
    none, or the failure. Returns (pages read, errors)."""
    details = state.setdefault("details", {})
    numbers = {r["source_record_id"]: r["raw"]["incident_number"] for r in recs}
    n, errors = 0, []
    for rid in detail_due(state, recs, at)[:DETAIL_BUDGET]:
        if counter.spent:
            break                       # the run's budget is spent: the page waits for the next run
        try:
            point = detail_point(read_detail(counter, numbers[rid], session), numbers[rid])
        except (requests.RequestException, ValueError) as e:
            prev = details.get(rid) or {}
            details[rid] = {**prev, "failed_at": at, "failures": int(prev.get("failures") or 0) + 1}
            errors.append(f"incident page {numbers[rid]}: {error_text(e)}")
            continue
        details[rid] = {"read_at": at, **point}           # a whole page: its point, or that it gives none
        n += 1
    return n, errors


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    saved_file = _arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    info = state.setdefault("file", {})
    counter, errors, note, size = Requests(MAX_REQUESTS), [], "not due", None
    try:
        if saved_file:
            kept, stats = read_file(saved_file)
            fold(state, kept, stats, {"last_modified": "saved file"}, at)
            note = "read (saved file)"
        elif _hours_since(info.get("checked_at"), at) >= CHECK_H:
            info["checked_at"] = at          # the attempt: a check that fails is tried again after the interval
            head = head_file(counter, session)
            if head["last_modified"] != info.get("last_modified") or not state.get("incidents"):
                fd, tmp = tempfile.mkstemp(prefix="il-iema-", suffix=".csv")
                os.close(fd)
                try:
                    size = download_file(counter, Path(tmp), session)
                    kept, stats = read_file(tmp)
                finally:
                    Path(tmp).unlink(missing_ok=True)
                fold(state, kept, stats, head, at)
                note = f"read, Last-Modified {head['last_modified']}"
            else:
                note = f"unchanged, Last-Modified {head['last_modified']}"
                info.pop("last_failure", None)
    except (requests.RequestException, ValueError, OSError) as e:
        note = "failed"
        errors.append(f"file: {error_text(e)}")
        state.setdefault("file", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = (state.get("file") or {}).get("last_failure")
    if note == "not due" and lf:
        # the failed check stays in every run's output until a check succeeds
        errors.append(f"file: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check is due "
                      f"{CHECK_H} hours after it")
    recs, off = records(state, at)
    pages = 0
    if not saved_file and "--no-pages" not in argv:
        pages, page_errors = read_details(state, recs, counter, at, session)
        if pages or page_errors:
            recs, off = records(state, at)
        # a page that cannot be read is tried again the next day; it is noted, never a failed feed
        page_note = page_errors[:3]
    else:
        page_note = []
    write_json(state_path, state)
    info = state.get("file") or {}
    st = info.get("stats") or {}
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "requests": counter.made, "bytes": size,
            "incident_pages": {"read_this_run": pages, "read": sum(1 for d in (state.get("details") or {}).values()
                                                                    if d.get("read_at")),
                               "with_point": sum(1 for r in recs if r.get("lat") is not None),
                               "not_read": page_note},
            "file": {"note": note, **{k: v for k, v in info.items() if k != "stats"}},
            "file_counts": {k: v for k, v in st.items() if k not in ("left_out", "withdrawn")},
            "left_out": st.get("left_out"), "withdrawn": sorted(set(st.get("withdrawn") or []) | set(off)),
            "incidents_saved": len(state.get("incidents") or {}), "records": len(recs),
            "kept_saved_rows": st.get("kept_saved") or [],
            "not_in_file": sorted(k for k, r in (state.get("incidents") or {}).items() if r.get("left_file_at")),
            "water_reached": {a: sum(1 for r in recs if r["farm"]["water_reached"] == a)
                              for a in ("yes", "no", "not stated")},
            "record_kinds": {k: sum(1 for r in recs if r["farm"]["record_kind"] == k)
                             for k in ("agency_record", "complaint")},
            "record_kind_undecided": sorted(r["source_record_id"] for r in recs
                                            if r["raw"].get("_record_kind_undecided")),
            "backfill_from": BACKFILL_FROM, "time_reading": "Illinois's clock (America/Chicago)",
            "errors": errors[:5],
            "cadence": f"the file's Last-Modified once in {CHECK_H} hours (one HEAD request), the file when it changes "
                       f"(one GET, about weekly), and up to {DETAIL_BUDGET} incident pages a run until each kept "
                       "incident's page is read"}
    if not state.get("incidents"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no file read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: file {note}; {len(recs)} records; {counter.made} requests")
    return 0 if state.get("incidents") else 1


if __name__ == "__main__":
    sys.exit(main())
