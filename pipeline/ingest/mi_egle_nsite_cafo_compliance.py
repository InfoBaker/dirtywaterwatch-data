"""Michigan EGLE's discharge violations at animal feeding operations and their land application fields, from the
MiEnviro map explorer, as farm waste releases -> data/build/events/mi-egle-nsite-cafo-compliance.json.

Source (registry mi-egle-nsite-cafo-compliance; public, no sign-in, no key; no licence statement)
  The Michigan Department of Environment, Great Lakes, and Energy (EGLE) shows the compliance records of every site it
  regulates in its MiEnviro map explorer (nSITE, https://mienviro.michigan.gov/nsite/default/map): per site, the
  evaluations (inspections, reconnaissance visits and others), the violations each evaluation recorded, the
  compliance actions and the documents. The explorer's own Export button reads an open CSV service,
  GET /nsite/ss/explorersiteexports?responseContentType=text/csv&includeMetadataInResponse=false&loadChildren=true
  &queryParams=<JSON {"filter":[{reportId, the map's box, modeId "DEFAULT", filterValuesJson, ...}]}>&filterString=,
  with the map page as Referer (ingest/mi_egle_beaches.py reads the same service in its BEACH mode). The reports of the
  DEFAULT mode (its settings, /nsite/api/settings/getWslSettings?environment=default) used here: 2720 "Violations" ("A
  list of Violation information and resolution status for Sites returned in your search results"), 2716 "Sites" and
  2715 "Permits". filterValuesJson is the filter list as the page sends it: the JSON text of
  [{"attributeName", "attributeValue"}, ...], URI-encoded inside the query JSON (a list in its place answers 400). On
  2026-12-24 the violations export held, for the 208 sites read one by one through the per-site profile route
  (/nsite/ss/api/nsite-explorer/default-mode/profiles/3-compliance/2-violations), the same 2,315 rows, with no
  difference in site, evaluation, type, start day or comments; the export adds the site's name and number and the
  program area. Unlike the map's site search (/nsite/ss/explorersites), which clusters the points of a statewide
  answer and lists 103 of 332 farm sites, an export lists every site the filter selects.

Which sites (fixed rule, never a model)
  The site-type filter ("1H_Site Type") matches a whole value: EGLE writes a site's types as one comma-joined value
  ("Concentrated Animal Feeding Operation,Anaerobic Digester"), and a filter on "Concentrated Animal Feeding
  Operation" alone misses those sites (Z-Star-CAFO in Huron County, 2026-12-24). Several values of the attribute in one
  filter are read as "any of" (Huron: 37 + 1 = 38). So each run reads the live filter list (/nsite/ss/explorersitefilter,
  577 site-type values on 2026-12-24) and takes every value one of whose comma-separated parts is in FARM_TYPES:
  "Concentrated Animal Feeding Operation" (14 values), "Animal Feeding Operation" (EGLE's farms below the CAFO size it
  has inspected; 5 values, one of them holding both) or "CAFO Land Application Site" (the fields where a CAFO spreads
  its waste; 5 values, one of them holding the CAFO part too), 23 values on 2026-12-24. The server refuses a query
  string much over 2,000 characters (a URL of 14 values, 3,401 characters, answered 404; one of 7, 1,943, answered
  200), so the values are packed in order into groups whose URL stays under URL_MAX characters (4 groups on
  2026-12-24).

A run (each request through the shared transport, one at a time, PAUSE_S apart, counted in meta.requests)
  Once in READ_EVERY_H hours counted from each attempt (RETRY_H after an attempt that failed in whole or in part); the
  runs between rebuild the records from the saved state with no request. A read is: the filter list (1); per group,
  the service's own counts for the filter (/nsite/ss/explorersitefiltercounts, the same query: "1H_Site Type" counts
  each value's sites), the violations export and the permits export (3); per value, the sites export (1), so each site
  carries its site type. 36 requests on 2026-12-24 (1.43 MB as received, 0.29 MB on the wire, about two minutes). A run
  starts no request after RUN_LIMIT_S (25 minutes).
  A read fails, and nothing of it is folded (the saved records stay; meta.errors and state.read.last_failure; the
  feed's health is false until a read succeeds), when a request fails or answers an error, a redirect or anything but
  the expected type (text/csv for an export, JSON otherwise); when an answer passes MAX_BYTES while it is received; when
  the filter list lacks the site-type attribute or the value "Concentrated Animal Feeding Operation"; when an export's
  header differs from its expected columns (VIOLATION_COLUMNS, SITE_COLUMNS, PERMIT_COLUMNS) or a row differs from the
  header in width; when a row lacks its site id, or a violation row its type; when the read holds no site or no
  violation; and when it is short as a whole: fewer than SHORT_SHARE (nine tenths) of the last good read's sites,
  violation rows (over all groups) or discharge rows, or every group short (below).
  A short group: each site is counted in one group, the first whose values hold a type the sites exports listed it
  under (a site no sites export listed: the group whose violations export listed its rows), and the state keeps the
  rows each site held at the last good read (state.read.rows_by_site), so a site whose type changed carries what it
  held to its new group and a site no longer listed is expected nowhere. A group whose sites hold fewer than
  SHORT_SHARE of the rows those same sites held (an export with its header only among them) is a failed group: its
  sites' rows are not folded and their saved records stay exactly as they were (none marked no longer listed); the
  other groups are folded. The run's health is then false (write_events ok false, partial true, the records written
  with the good groups' updates), meta.errors and state.read.last_failure name the group's values and counts, and the
  whole read is tried again RETRY_H hours later.
  A short answer repeated: a short read or group whose answer is unchanged on two reads at least RETRY_H hours apart
  (the same rows by id, for the whole read with the same sites listed, or the same count of rows at each site) is
  taken as the source's own change (a site removed or re-typed for good, violations the department took out): it is
  folded as a good read, the rows it no longer lists stay in their records, marked (below), and
  state.read.accepted_short (shown in meta.read) records when, what, the counts and why. A short answer waiting for its
  repeat is kept in state.read.short_answers (its counts and the two digests).
  A value whose sites export lists fewer sites than the service counts for it is a shortfall, named in meta.shortfall;
  the read is used (an export never listed fewer on 2026-12-24), and no site is marked no longer listed by that read.

Selection (fixed rules on EGLE's own fields and words, never a model)
  A violation row is a release row:
  - by its type, when the type states a discharge: DISCHARGE_TYPES, "Unpermitted Discharge (Inspection)" and
    "Unauthorized Discharge";
  - by its comment, for a row of any other type, when a sentence of EGLE's comment (the shared sentence cutter,
    ia_dnr_focomp_spills.clauses, then its clause cutter, parts) states a release in EGLE's words (comment_release):
    discharge, discharged or discharging; overflowed or an overflow (an "overflow ditch", "overflow pipe" and the like
    name a structure); overtopped; spilled, or a spill or spillage in, into, to or onto a water, a drain, a ditch, a
    wetland, a tile or storm system, the ground or a road; leaked from a storage structure, lagoon, pit, tank or pond;
    released; or flowed, drained or ran off into, to or onto a water, a drain, a ditch, a wetland, a tile or storm
    system, or off the property or site; enter, entered or entering such a place ("Manure entered the tile line");
    and, with water or a farm's waste named before the verb, goes, went, runs or drains in, into, to, onto or down such
    a place ("rinse water goes down a drain and eventually to a storm ditch"). Left out:
    - a sentence that holds potential, threat, could, if, in the event, might, would, should, shall, must, capable,
      risk, require, prohibit (a permit condition quoted), CNMP or NMP, or "may" as a modal before a verb (in lower
      case; "May 3, 2019" is the month);
    - a release word a negation governs: right before it, its auxiliary or a few filler words ("No discharge was
      observed", "did not flow", "no evidence of a discharge"), before a verb of allowing ("not allow leachate to enter
      the drain"), or opening the clause whose verb it is ("No manure was discharged"); a negation elsewhere in the
      clause governs nothing ("Manure from a field with no setback ran off into the creek" is a release);
    - a release word that "report", "prevent" or "plan" governs ("Reporting of Overflows and Discharges", "to prevent
      a discharge", "a plan for overflows", "an overflow plan"), but not after a duty not done ("failed to report the
      discharge", "failed to prevent manure from flowing into the ditch" state a release);
    - a near miss ("within 2 inches of overflowing", "close to overflowing", "nearly overtopped");
    - a program's, a document's or a facility type's name ("National Pollutant Discharge Elimination System",
      "discharge permit", "discharge monitoring", "Discharge Management", "prohibited discharges", "zero discharge"),
      and a release from an order or a permit ("released from the consent order").
    Measured 2026-12-24 over every other-type row with a comment: 10 rows brought in (Dynasty Dairy 2014, Kurncz Farms
    2011, Rathmourne Dairy Medina 2007 and 2009, Crooked Creek Farm 2013, BMF Dairy 2018, Prairie View Dairy 2008,
    Garlomar Farms 2026 three times); left out: VDS Farms 2006 "Manure spillage, silage, ..." (no place), Rathmourne
    Pewamo 2013 "No discharge was observed", Preston Farms 2010 (a permit condition: "shall", "if", "capable"), BMF
    Dairy 2016 ("Reporting of Overflows and Discharges"), Oomen 2015 (the NPDES program's name), Goma Dairy 2014
    ("overflow ditch", "may"); with the flow verbs "goes" and "entered", an eleventh: Garlomar Farms 2026, "rinse water
    goes down a drain and eventually to a storm ditch".
  Every distinct violation type is counted in meta.types and rows brought in by a comment in
  meta.read_counts.rows_selected_by_comment. A release row of a construction evaluation (EGLE's evaluation type names
  construction storm water or soil erosion: "Stormwater Construction Recon", and names no CAFO or AFO evaluation) is
  no farm waste: left out and counted (meta.left_out). EGLE's category alone decides nothing: Zimba Farms E-84439-2
  ("CAFO Recon", category "Inspection - SESC/CSW") and T and T Dairy E-45556-3 ("CAFO Recon", "Part 21") are records. A
  release row that began before FROM_DAY (2000-01-01, and from FIRST_YEAR) is left out and counted; a row whose start
  is a placeholder (below) stays.

Records (one per evaluation: its release rows)
  - Key: "<site id>_<evaluation number>": the release rows of one evaluation are one record, whatever their start days
    (11 of 409 evaluations hold discharge rows on more than one day; E-66621-2 holds "8/16/2024" beside "8/16/2027", a
    start EGLE typed in error). A release row with no evaluation number (none on 2026-12-24) is keyed
    "<site id>_noeval-<12 hex>", a hash of its type, category, comment, program area and evaluation type, so neither a
    corrected start day nor a changed status makes a second record. EGLE's rows carry no id of their own: within a
    record a row is identified by every column but its Status; a row served twice is kept once and counted
    (raw.repeated_rows); a row that a later good read lists with a changed start day only is the same row (the first
    start kept in its raw.violations entry, _start_first_listed); a status change updates the row and its
    _status_history (each status with the day it was first seen), and never marks it no longer listed. A row a good
    read no longer holds stays, marked (raw.violations_no_longer_listed); a record with no row left keeps its record
    (raw.no_longer_listed_since, raw.last_seen_in_source). The evaluation's other violation types are named in
    raw.same_evaluation_other_types (context; they select nothing).
  - event_type farm_release, status "unknown", no end: the violations' statuses (Active, Inactive - Resolved ...) stay
    in raw.statuses, never an end.
  - record_kind agency_record: the department's own violation record; raw.record_kind_basis quotes the types, the
    evaluation number and type, and the comment sentence of a row brought in by its comment.
  - Times: started_at the earliest valid Non Compliance Start Date of the record's release rows, a day. The export
    writes it at 12:00:00 AM with no zone (the profile route writes the same day at midnight with Eastern offsets,
    -04:00 or -05:00, on every row): the day in Michigan's clock (America/Detroit), time_precision "day". A row's start
    after the day that row was first read (state: its first_seen_at, in Michigan), before FIRST_YEAR (1990) or
    unreadable is a placeholder ("8/16/2027 12:00:00 AM" read on 2026-12-24; an earlier read saw 2106): it dates
    nothing, the value is quoted in raw.start_not_used, and it stays a placeholder after that day has come. No report
    time: the export gives none (reported_at and published_at empty).
  - Place: the site's name, address, city, ZIP code and county as EGLE's sites export gives them, its site type
    (raw.site_type: the filter value that listed it), its site number and site id. The site's map point is EGLE's point
    for the farm or field, not for the discharge: it stays in raw.site_point (with raw.site_point_note), never lat and
    lon, and the record carries no point. A point is two numbers inside MI_BOX, never (0, 0).
  - Ties: the site id and the permit numbers EGLE's permits export lists for the site (raw.permits, each with its
    program, category, type and status as written; raw.permit_numbers, the NPDES program's numbers, MIG01... and
    MI00..., as written), which data/sources/mi-egle-nsite-cafo-compliance.yaml declares as the number a record shares
    with a listed operation.
  - water_reached by the shared clause rules (ingest/ia_dnr_focomp_spills.water_reached and drain_entered, imported
    unchanged) over EGLE's comments on the release rows ("Citation Comments"): "Manure hauling tractor crashed and
    spilled manure into the Pigeon River." The type's name alone never says yes: the CAFO general permit MIG010000
    defines a discharge as an addition "to any surface water of the state" (Part II.A), but its Part I.A.3 prohibits
    "any discharge to the groundwaters of the state" too, and EGLE files groundwater discharges under the same two types
    (Program Area "WRD - Groundwater"; comments "unpermitted discharge to GW", "Part 22", "Part II.E.1", the permit's
    "Discharge to the Groundwaters"). Most comments cite a permit part only ("Part I.A.3"): not stated. waterbody_text
    the named waters the rules give; none for a no.
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on EGLE's comments, then the site's name ("Bad Axe Dairy
    LLC-CAFO" -> cattle). farm.facility_as_written the site's name as written. No material and no quantity: the rows
    name neither.
  - source_url: the site's page in the map explorer (SITE_PAGE), whose Compliance tab lists the violations.

Run from pipeline/: python -m ingest.mi_egle_nsite_cafo_compliance [--at ISO] [--state PATH] [--out PATH] [--force]
  --force reads now whatever the last attempt's time.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, http_get, now_iso, read_json, write_events
from common import write_json
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests

SOURCE_ID = "mi-egle-nsite-cafo-compliance"
BASE = "https://mienviro.michigan.gov/nsite"
MAP_PAGE = f"{BASE}/default/map"
FILTER_URL = f"{BASE}/ss/explorersitefilter"
COUNTS_URL = f"{BASE}/ss/explorersitefiltercounts"
EXPORT_URL = f"{BASE}/ss/explorersiteexports"
SITE_PAGE = f"{BASE}/default/map/results/detail/{{site}}/detail"
REPORT_VIOLATIONS, REPORT_SITES, REPORT_PERMITS = 2720, 2716, 2715
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
AUTHORITY = "Michigan Department of Environment, Great Lakes, and Energy (a discharge violation the department recorded)"
TZ_NAME = "America/Detroit"
TZ = ZoneInfo(TZ_NAME)
TYPE_ATTR = "1H_Site Type"
CAFO_TYPE = "Concentrated Animal Feeding Operation"
FARM_TYPES = (CAFO_TYPE, "Animal Feeding Operation", "CAFO Land Application Site")
# the map's box around Michigan, as the explorer sends it (isIncludeUnmappable takes the sites with no point too)
BOX = {"latitudeMin": 41.4, "latitudeMax": 48.7, "longitudeMin": -91.7, "longitudeMax": -81.0}
MI_BOX = (41.6, 48.4, -90.5, -82.1)     # a site point inside Michigan (lat min, lat max, lon min, lon max)
URL_MAX = 1900              # characters of one request's address (the server refuses about 2,048 and more)
DISCHARGE_TYPES = ("Unpermitted Discharge (Inspection)", "Unauthorized Discharge")
# a construction evaluation: its type names construction storm water or soil erosion, and no CAFO or AFO evaluation
CONSTRUCTION_EVALUATION = re.compile(r"\b(?:Stormwater\s+Construction|Construction\s+Storm\s*water|SESC|CSW)\b", re.I)
FARM_EVALUATION = re.compile(r"\b(?:CAFO|AFO)\b")
FROM_DAY = "2000-01-01"
FIRST_YEAR = 1990           # a start before this year is a placeholder
READ_EVERY_H = 24 - 0.5     # once a day, counted from each attempt (less the pipeline's 30 minutes of slack)
RETRY_H = 3                 # after an attempt that failed in whole or in part
PAUSE_S = 1.0               # between two requests to the host
RUN_LIMIT_S = 25 * 60       # a run starts no request after this many seconds
MAX_BYTES = 40_000_000      # an answer held to this while it is received (the largest, 2026-12-24: 0.8 MB)
SHORT_SHARE = 0.9
MAX_REQUESTS = 200          # a run's budget: a read is about 36 requests, and the transport's further routes count too
VIOLATION_COLUMNS = ["Site Name", "Site Number", "Site ID", "Category", "Type", "Status", "Non Compliance Start Date",
                     "Citation Comments", "Program Area", "Source Evaluation Number", "Source Evaluation Type"]
START = "Non Compliance Start Date"
# a row's identity within its record: every column but its status; LOOSE_COLUMNS leave out its start day too
ROW_COLUMNS = [c for c in VIOLATION_COLUMNS if c != "Status"]
LOOSE_COLUMNS = [c for c in ROW_COLUMNS if c != START]
NOEVAL_COLUMNS = ("Type", "Category", "Citation Comments", "Program Area", "Source Evaluation Type")
SITE_COLUMNS = ["Site Name", "Site Number", "Addr Line 1", "Addr Line 2", "City", "Zip", "State Code", "Latitude",
                "Longitude", "County", "Entity Category", "Site ID"]
PERMIT_COLUMNS = ["Site Name", "Site Number", "Site ID", "Address Street", "Address Line 2", "Address City",
                  "Address State", "Address PostalCode", "County", "Program", "Permit Number",
                  "Alternative Permit Number", "Permit Category", "Permit Type", "Status", "Effective Date",
                  "Expiration Date", "Termination Date", "Permittee"]
# the permits export's fields a record keeps (the permittee's name is not needed for a release record)
PERMIT_KEPT = {"Program": "program", "Permit Number": "number", "Alternative Permit Number": "alternative_number",
               "Permit Category": "category", "Permit Type": "type", "Status": "status",
               "Effective Date": "effective", "Expiration Date": "expiration", "Termination Date": "termination"}
NPDES_PROGRAM = "WRD - NPDES"
SITE_ID = re.compile(r"-?\d{1,19}")
EVALUATION = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,40}")
DATE = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AP]M)?)?\s*$", re.I)
TIME_NOTE = ("EGLE's list gives the day each violation began, with no time of day. The day is Michigan's "
             "(America/Detroit).")
RECORD_NOTE = ("The record holds the discharge violations the Michigan Department of Environment, Great Lakes, and "
               "Energy recorded from one evaluation of the site, as its MiEnviro map explorer lists them. Its date is "
               "the earliest day one of them began.")
SITE_POINT_NOTE = ("The department's map point for the site in its list of sites (the site's location, not the place "
                   "of the discharge).")
STARTED_BASIS = "the earliest Non Compliance Start Date of the record's violations"
CONSTRUCTION_LEFT = "a construction evaluation (EGLE's evaluation type)"
EARLY_LEFT = f"began before {FROM_DAY}"

# ---------------------------------------------------------------- a release stated in EGLE's comment (module docstring)
_PLACE = (rf"(?:{S.WATER}|drains?|ditch(?:es)?|wetlands?|tiles?(?:\s+(?:lines?|systems?|drains?))?|"
          r"(?:clean\s+)?storm\s*(?:water\s+)?(?:systems?|sewers?|drains?|ditch(?:es)?)|sewers?|culverts?|ground|"
          r"roads?|roadways?)")
_TO_PLACE = rf"\b(?:in|into|to|onto)\s+(?:the\s+|a\s+|an\s+)?(?:[\w'-]+\s+){{0,3}}?{_PLACE}\b"
_FLOW_TO = rf"\b(?:in|into|to|onto|down)\s+(?:the\s+|a\s+|an\s+)?(?:[\w'-]+\s+){{0,3}}?{_PLACE}\b"
_OFF = r"\boff\s+(?:the\s+)?(?:property|site|farm)\b"
_STORAGE = (r"(?:storage|structures?|WSS|WSF|lagoons?|pits?|tanks?|ponds?|basins?|impoundments?)")
# what flows: water or a farm's waste named before the verb ("rinse water goes down a drain")
_WASTE = (r"(?:water|wastewater|washwater|rinse|manure|wastes?|leachate|runoff|run-off|effluent|whey|milk|liquids?|"
          r"slurry|silage|digestate|sludge)")
COMMENT_RELEASE = [
    re.compile(r"\bdischarg(?:e|es|ed|ing)\b", re.I),
    re.compile(r"\boverflow(?:s|ed|ing)?\b(?!\s+(?:ditch(?:es)?|pipes?|structures?|volume|capacity|levels?|elevation|"
               r"markers?|spillways?|devices?|protection|ponds?|outlets?|risers?|alarms?)\b)", re.I),
    re.compile(r"\bovertop(?:s|ped|ping)?\b", re.I),
    re.compile(r"\bspill(?:ed|ing)\b", re.I),
    re.compile(rf"\bspill(?:s|age)?\b(?=[^.;]{{0,40}}?{_TO_PLACE})", re.I),
    re.compile(rf"\bleak(?:s|ed|ing|age)?\b(?=[^.;]{{0,60}}?\bfrom\s+(?:the\s+|a\s+|an\s+)?(?:[\w'-]+\s+){{0,2}}?"
               rf"{_STORAGE}\b)", re.I),
    re.compile(r"\breleas(?:e|es|ed|ing)\b", re.I),
    re.compile(rf"\b(?:flow(?:s|ed|ing)?|drain(?:ed|ing)|r[au]n(?:ning)?(?:\s+off)?)\b"
               rf"(?=[^.;]{{0,80}}?(?:{_FLOW_TO}|{_OFF}))", re.I),
    # verbs that also describe a layout ("the tile line runs to the ditch") count with water or waste before them
    re.compile(rf"\b{_WASTE}\b[^.;]{{0,60}}?\b(?P<w>go(?:es|ing|ne)?|went|runs|drains)\b"
               rf"(?=[^.;]{{0,80}}?(?:{_FLOW_TO}|{_OFF}))", re.I),
    re.compile(rf"\benter(?:s|ed|ing)?\s+(?:into\s+)?(?:the\s+|a\s+|an\s+)?(?:[\w'-]+\s+){{0,3}}?{_PLACE}\b", re.I),
]
# a program's, a document's or a facility type's name that holds a release word, and a release from an order or a
# permit, taken out before the words are read
COMMENT_NAMES = re.compile(r"\bNational\s+Pollutant\s+Discharge\s+Elimination\s+System\b|\bdischarge\s+(?:permits?|"
                           r"monitoring|management|elimination|points?)\b|\bgroundwater\s+discharge\s+permits?\b|"
                           r"\bprohibited\s+discharges?\b|\bdischarge\s+prohibitions?\b|\bzero[\s-]+discharge\b|"
                           r"\breleas(?:e|es|ed|ing)\s+from\s+(?:(?:the|a|an|its|their|this|that)\s+)?"
                           r"(?:[\w'-]+\s+){0,2}?(?:orders?|permits?|coverage|agreements?|decrees?|obligations?|"
                           r"requirements?)\b", re.I)
# a sentence that holds a hedge, a condition or a permit's own words states no release
COMMENT_EXCLUDE = re.compile(r"\b(?:potential(?:ly)?|threat\w*|could|if|in\s+the\s+event|might|would|should|shall|"
                             r"must|capable|risk\w*|requir\w*|prohibit\w*|CNMP|NMP)\b", re.I)
# "may" as a modal before a verb, never the month ("On May 3, 2019 manure discharged to the creek")
COMMENT_MAY = re.compile(r"\bmay\s+(?!of\b)[a-z]|\b(?:May|MAY)\s+(?i:be|have|not|also|cause|result|reach|enter|flow|"
                         r"overflow|discharge|run|leak|spill|contain|occur|need|impact|affect|pose)\b")
# a negation governs a release word when it stands right before it, its auxiliary or a few filler words ("No discharge
# was observed", "did not flow", "has never overflowed", "no evidence of a discharge"), before a verb of allowing that
# governs it ("not allow leachate to enter the drain"), or when it opens the clause and the release word is the clause's
# own verb ("No manure was discharged to the creek"); "with no setback" or "Without a cover," earlier in the clause
# governs nothing
_NEG = r"(?:\b(?:no|not|never|none|without)\b|n't)"
_NEG_FILL = (r"(?:a|an|any|the|of|evidence|signs?|indications?|proof|visible|apparent|observed|seen|noted|found|"
             r"further|actual|actually|been|be|being|have|has|had|was|were|is|are|did|do|does|ever|yet|longer|to|"
             r"appear\w*|seem\w*)")
NEGATED_NEAR = re.compile(rf"{_NEG}(?:\s+{_NEG_FILL}){{0,4}}\s+$", re.I)
NEGATED_ALLOW = re.compile(rf"{_NEG}\s+(?:allow\w*|let\w*|permit\w*)\s+(?:[\w'-]+\s+){{0,3}}?(?:to\s+)?$", re.I)
NEGATED_EVIDENCE = re.compile(rf"{_NEG}\s+(?:evidence|signs?|indications?|proof)\s+(?:of|that)\s+(?P<np>[^,;:]*)$",
                              re.I)
NEGATED_OPENING = re.compile(r"^\W*(?:there\s+(?:was|were|is|are|has\s+been|have\s+been|had\s+been)\s+)?(?:no|none)\b"
                             r"(?P<np>[^,;:]*)$", re.I)
_AUX = {"was", "were", "is", "are", "has", "have", "had", "did", "does"}
_CLAUSE_BREAK = re.compile(r"\b(?:so|then|because|after|when|while|until|since|as|but)\b", re.I)
# "report", "prevent" and "plan" leave a release word out only when they govern it ("Reporting of Overflows and
# Discharges", "Report any discharge", "to prevent manure from flowing into the ditch", "a plan for overflows", "an
# overflow plan"), never after a duty not done ("failed to report the discharge", "did not prevent manure from flowing
# into the ditch": the release happened)
_GOVERNOR = re.compile(r"\b(?:(?P<report>report(?:s|ing)?)|(?P<prevent>prevent(?:s|ed|ing|ion|ive)?)|"
                       r"(?P<plan>plans?))\b", re.I)
_GOVERNED_TAIL = {
    "report": re.compile(r"\s+(?:(?:of|on|any|all|the|a|an|such|these|those)\s+)?(?:[\w'/-]+\s+){0,3}", re.I),
    "prevent": re.compile(r"\s+(?:(?:of|the|a|an|any|all)\s+)?(?:[\w'/-]+\s+){0,4}", re.I),
    "plan": re.compile(r"\s+(?:to|for|of|on|addressing)\s+(?:[\w'/-]+\s+){0,4}", re.I)}
_GOVERNED_AFTER = re.compile(r"^\w+\s+(?:prevention|plans?|reports?|reporting)\b", re.I)
_DUTY_NOT_DONE = re.compile(r"(?:\bfail(?:s|ed|ing|ure)?\s+to|\bnot|\bnever|n't)\s+$", re.I)
# a near miss: "within 2 inches of overflowing", "close to overflowing", "nearly overtopped"
COMMENT_NEAR = re.compile(r"(?:\bwithin\s+(?:[\w.,'\"/-]+\s+){1,4}?of|\bclose\s+to|\bnear(?:ly)?|\balmost|\babout\s+to|"
                          r"\bon\s+the\s+verge\s+of|\bin\s+danger\s+of|\bat\s+the\s+point\s+of)\s+(?:being\s+)?$", re.I)


class ReadFailed(ValueError):
    """A read that cannot be folded (module docstring)."""


def _norm(v) -> str:
    return " ".join(str(v or "").split())


# ---------------------------------------------------------------- the site types and the requests

def farm_values(answer) -> list[str]:
    """The site-type values of the filter list one of whose comma-separated parts is in FARM_TYPES, in the list's
    order; ReadFailed when the list has no site-type attribute or lacks CAFO_TYPE itself."""
    rows = answer.get("queryResults") if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        raise ReadFailed("the filter list is not {queryResults}")
    attr = next((r for r in rows if isinstance(r, dict) and r.get("id") == TYPE_ATTR), None)
    values = attr.get("filterValues") if isinstance(attr, dict) else None
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ReadFailed("the filter list gives no site types: a changed list")
    if CAFO_TYPE not in values:
        raise ReadFailed("the filter list lacks the concentrated animal feeding operation site type: a changed list")
    out = []
    for v in values:
        if any(p.strip() in FARM_TYPES for p in v.split(",")) and v not in out:
            out.append(v)
    return out


def _filter_json(values: list[str]) -> str:
    """filterValuesJson as the explorer's page sends it in an export (encodeURIComponent of the JSON list)."""
    rows = [{"attributeName": TYPE_ATTR, "attributeValue": v} for v in values]
    return quote(json.dumps(rows, separators=(",", ":"), ensure_ascii=False), safe="-_.!~*'()")


def query_url(url: str, values: list[str], report_id: int | None, content_type: str) -> str:
    """The address of one request: an export (report_id) or the filter counts (report_id None) for these values."""
    flt = {"displayHeight": 900, "displayWidth": 1400, "filterValuesJson": _filter_json(values),
           "isIncludeUnmappable": True, "reportId": report_id, **BOX, "modeId": "DEFAULT", "searchTerm": ""}
    q = {"responseContentType": content_type, "includeMetadataInResponse": "false", "loadChildren": "true",
         "queryParams": json.dumps({"filter": [flt]}, separators=(",", ":"), ensure_ascii=False), "filterString": ""}
    return f"{url}?{urlencode(q)}"


def export_url(report_id: int, values: list[str]) -> str:
    return query_url(EXPORT_URL, values, report_id, "text/csv")


def counts_url(values: list[str]) -> str:
    return query_url(COUNTS_URL, values, None, "application/json")


def filter_url() -> str:
    q = {"responseContentType": "application/json", "includeMetadataInResponse": "false", "loadChildren": "true",
         "queryParams": json.dumps({"filter": [{"ModeId": "DEFAULT"}]}, separators=(",", ":")), "filterString": ""}
    return f"{FILTER_URL}?{urlencode(q)}"


def pack(values: list[str]) -> list[list[str]]:
    """The values in order, in groups whose longest address (an export's, every report id having four digits, or the
    filter counts') stays under URL_MAX; ReadFailed for a value too long for an address of its own."""
    def longest(vs):
        return max(len(export_url(REPORT_VIOLATIONS, vs)), len(counts_url(vs)))
    groups: list[list[str]] = []
    for v in values:
        if longest([v]) > URL_MAX:
            raise ReadFailed("a site-type value is too long for one request")
        if groups and longest(groups[-1] + [v]) <= URL_MAX:
            groups[-1].append(v)
        else:
            groups.append([v])
    return groups


# ---------------------------------------------------------------- the network

class Reader:
    """One run's reads: the budget, the deadline, the pause and the cost (requests, bytes as received, bytes on the
    wire where the transport tells them)."""

    def __init__(self, deadline: float, get=None):
        self.counter = Requests(MAX_REQUESTS)
        self.deadline = deadline
        self.get = get
        self.bytes = 0
        self.wire = 0

    def fetch(self, url: str, accept: str) -> bytes:
        if time.monotonic() + PAUSE_S >= self.deadline:
            raise ReadFailed("the run's time limit is reached")
        time.sleep(PAUSE_S)
        if not self.counter.take():
            raise ReadFailed("the run's request budget is spent")
        r = http_get(url, get=self.get or requests.get, source_id=SOURCE_ID,
                     headers={**HEADERS, "Accept": accept, "Referer": MAP_PAGE},
                     timeout=(20, max(1.0, min(300.0, self.deadline - time.monotonic()))), stream=True,
                     allow_redirects=False, request_budget=self.counter)
        try:
            if r.is_redirect:
                raise ReadFailed("the explorer answered with a redirect")
            r.raise_for_status()
            kind = str(r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if kind != accept:
                raise ReadFailed(f"the explorer answered {kind or 'no type'} where {accept} was asked")
            body = self._body(r)
        finally:
            r.close()
        return _gunzip(body)

    def _body(self, r) -> bytes:
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > MAX_BYTES:
            raise ReadFailed(f"the answer states more than {MAX_BYTES} bytes: not read")
        out, n = [], 0
        for piece in r.iter_content(1 << 16):
            n += len(piece)
            if n > MAX_BYTES:
                raise ReadFailed(f"the answer passed {MAX_BYTES} bytes: not read")
            if time.monotonic() > self.deadline:
                raise ReadFailed("the run's time limit was reached while the answer was received")
            out.append(piece)
        self.bytes += n
        tell = getattr(getattr(r, "raw", None), "tell", None)
        try:
            wire = tell() if callable(tell) else None
        except Exception:                       # a transport that cannot tell: the decoded size stands for it
            wire = None
        self.wire += wire if isinstance(wire, int) and not isinstance(wire, bool) and wire > 0 else n
        return b"".join(out)

    def json(self, url: str):
        try:
            return json.loads(self.fetch(url, "application/json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            if isinstance(e, ReadFailed):
                raise
            raise ReadFailed("the explorer did not answer JSON") from e

    def csv(self, url: str, columns: list[str], what: str) -> list[dict]:
        try:
            text = self.fetch(url, "text/csv").decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise ReadFailed(f"the {what} export is not text") from e
        return parse_csv(text, columns, what)


def _gunzip(body: bytes) -> bytes:
    """A body gzip-compressed twice (the transport undoes one): expanded, held to MAX_BYTES."""
    if body[:2] != b"\x1f\x8b":
        return body
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = d.decompress(body, MAX_BYTES + 1)
    except zlib.error as e:
        raise ReadFailed("the answer is not readable gzip") from e
    if len(out) > MAX_BYTES or d.unconsumed_tail:
        raise ReadFailed(f"the answer expands past {MAX_BYTES} bytes: not read")
    return out


def parse_csv(text: str, columns: list[str], what: str) -> list[dict]:
    """The rows of an export, each as {column: text}; ReadFailed when the header is not the expected one or a row is
    wider or narrower than it."""
    rd = csv.DictReader(io.StringIO(text, newline=""), restkey="__extra__", restval=None)
    if [c.strip() for c in (rd.fieldnames or [])] != columns:
        raise ReadFailed(f"the {what} export's columns changed")
    rows = []
    for r in rd:
        if "__extra__" in r or any(r.get(c) is None for c in columns):
            raise ReadFailed(f"a row of the {what} export differs from its header in width")
        rows.append({c: r[c] for c in columns})
    return rows


def _site_id(row: dict, what: str) -> str:
    sid = _norm(row.get("Site ID"))
    if not SITE_ID.fullmatch(sid):
        raise ReadFailed(f"a row of the {what} export has no site id")
    return sid


def service_counts(answer, values: list[str]) -> dict[str, int]:
    """{value: the service's count of its sites} from a filter counts answer ("1H_Site Type"); a value it does not
    list counts none."""
    rows = answer.get("queryResults") if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        raise ReadFailed("the filter counts are not {queryResults}")
    attr = next((r for r in rows if isinstance(r, dict) and r.get("id") == TYPE_ATTR), None)
    if not isinstance(attr, dict) or not isinstance(attr.get("filterValues"), list):
        raise ReadFailed("the filter counts give no site types: a changed answer")
    out = {v: 0 for v in values}
    for x in attr["filterValues"]:
        if isinstance(x, dict) and x.get("id") in out:
            c = x.get("count")
            if isinstance(c, bool) or not isinstance(c, int) or c < 0:
                raise ReadFailed("a filter count is not a whole number")
            out[x["id"]] = c
    return out


def home_groups(groups: list[list[str]], sites: dict, from_export: dict[str, int]) -> dict[str, int]:
    """{site id: the index of the group it is counted in}: the first group whose values hold a type the sites exports
    listed the site under, so a site whose type changed is counted in its new group; a site no sites export listed, the
    group whose violations export listed its rows."""
    index = {v: i for i, g in enumerate(groups) for v in g}
    out = {}
    for sid, s in sites.items():
        found = [index[v] for v in s["types"] if v in index]
        if found:
            out[sid] = min(found)
    for sid, i in from_export.items():
        out.setdefault(sid, i)
    return out


def read_all(reader: Reader) -> dict:
    """A whole read (module docstring, A run): {values, groups, counts, listed, shortfall, sites, rows, permits, home}:
    rows every violation row in the groups' order (a site's rows from the first group's export that lists it), home
    the group each site is counted in. Whether it is short is judge's."""
    values = farm_values(reader.json(filter_url()))
    groups = pack(values)
    counts: dict[str, int] = {}
    rows_all: list[dict] = []
    from_export: dict[str, int] = {}
    permits: dict[str, list[dict]] = {}
    seen_sites: set[str] = set()
    for gi, g in enumerate(groups):
        counts.update(service_counts(reader.json(counts_url(g)), g))
        rows = reader.csv(export_url(REPORT_VIOLATIONS, g), VIOLATION_COLUMNS, "violations")
        group_sites = set()
        for r in rows:
            sid = _site_id(r, "violations")
            if not _norm(r["Type"]):
                raise ReadFailed("a violation row lacks its type: a changed export")
            if sid in seen_sites:               # a site another group listed already: its rows came with it
                continue
            group_sites.add(sid)
            from_export.setdefault(sid, gi)
            rows_all.append(r)
        for r in reader.csv(export_url(REPORT_PERMITS, g), PERMIT_COLUMNS, "permits"):
            sid = _site_id(r, "permits")
            if sid in seen_sites:
                continue
            permits.setdefault(sid, []).append(r)
            group_sites.add(sid)
        seen_sites |= group_sites
    sites: dict[str, dict] = {}
    listed: dict[str, int] = {}
    for v in values:
        ids = set()
        for r in reader.csv(export_url(REPORT_SITES, [v]), SITE_COLUMNS, "sites"):
            sid = _site_id(r, "sites")
            ids.add(sid)
            s = sites.setdefault(sid, {"row": r, "types": []})
            if v not in s["types"]:
                s["types"].append(v)
        listed[v] = len(ids)
    shortfall = {v: {"service_count": counts.get(v, 0), "listed": listed.get(v, 0)} for v in values
                 if listed.get(v, 0) < counts.get(v, 0)}
    return {"values": values, "groups": groups, "counts": counts, "listed": listed, "shortfall": shortfall,
            "sites": sites, "rows": rows_all, "permits": permits, "home": home_groups(groups, sites, from_export)}


# ---------------------------------------------------------------- days

def parse_day(value) -> tuple[str | None, bool]:
    """(the day YYYY-MM-DD of EGLE's date "4/29/2014 12:00:00 AM", whether it carries a clock time other than
    midnight); (None, False) when it cannot be read."""
    m = DATE.match(str(value or ""))
    if not m:
        return None, False
    try:
        day = datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).date().isoformat()
    except ValueError:
        return None, False
    h, mi, s, ap = m.group(4), m.group(5), m.group(6), (m.group(7) or "").upper()
    clock = h is not None and not (int(h) in (0, 12) and int(mi) == 0 and int(s or 0) == 0 and ap != "PM")
    return day, clock


def local_day(at: str) -> str:
    """A time's own day in Michigan."""
    return datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(TZ).date().isoformat()


def start_of(value, first_read_at: str) -> tuple[str | None, str | None]:
    """(the start day, None) or (None, the reason the value is a placeholder): unreadable, before FIRST_YEAR, or after
    the day the row was first read (in Michigan). Judged against that first read, never the current run, so a start in
    the future when EGLE served it stays a placeholder after its day has come."""
    day, _ = parse_day(value)
    if day is None:
        return None, "unreadable" if _norm(value) else "empty"
    if int(day[:4]) < FIRST_YEAR:
        return None, f"before {FIRST_YEAR}"
    if day > local_day(first_read_at):
        return None, "after the day it was read"
    return day, None


# ---------------------------------------------------------------- selection and keys

def is_discharge(row: dict) -> bool:
    return _norm(row.get("Type")) in DISCHARGE_TYPES


def _verbs(text: str) -> bool:
    """Whether a stretch of a clause holds a verb other than an auxiliary, or a word that opens another clause."""
    return any(v.lower() not in _AUX for v in S.CLAUSE_VERB.findall(text)) or bool(_CLAUSE_BREAK.search(text))


def negated(before: str) -> bool:
    """Whether a negation governs the release word that follows `before`, the clause's words before it."""
    if NEGATED_NEAR.search(before) or NEGATED_ALLOW.search(before):
        return True
    for rx, words in ((NEGATED_EVIDENCE, 8), (NEGATED_OPENING, 10)):
        m = rx.search(before)
        if m and len(m.group("np").split()) <= words and not _verbs(m.group("np")):
            return True
    return False


def governed(before: str, after: str) -> bool:
    """Whether "report", "prevent" or "plan" governs the release word that starts `after`."""
    if _GOVERNED_AFTER.match(after):
        return True
    for g in _GOVERNOR.finditer(before):
        tail = _GOVERNED_TAIL[g.lastgroup].fullmatch(before[g.end():])
        if tail and not _verbs(before[g.end():]) and not _DUTY_NOT_DONE.search(before[:g.start()]):
            return True
    return False


def _states_release(part: str) -> bool:
    for rx in COMMENT_RELEASE:
        for m in rx.finditer(part):
            at = m.start("w") if "w" in rx.groupindex else m.start()
            before = part[:at]
            if not (negated(before) or governed(before, part[at:]) or COMMENT_NEAR.search(before)):
                return True
    return False


def comment_release(text) -> list[str]:
    """The sentences of an EGLE comment that state a release in EGLE's words (module docstring, Selection), each as
    written; [] when none does."""
    out = []
    for sentence in S.clauses(_norm(text)):
        if COMMENT_EXCLUDE.search(sentence) or COMMENT_MAY.search(sentence):
            continue
        read = COMMENT_NAMES.sub(lambda m: " " * len(m.group(0)), sentence)
        if any(_states_release(part) for part in S.parts(read) or [read]):
            out.append(sentence)
    return out


def selected_by(row: dict) -> str | None:
    """"type" (a type that states a discharge), "comment" (another type whose comment states a release) or None."""
    if is_discharge(row):
        return "type"
    return "comment" if comment_release(row.get("Citation Comments")) else None


def is_construction(row: dict) -> bool:
    """A row of a construction evaluation: its evaluation type names construction storm water or soil erosion and
    no CAFO or AFO evaluation. EGLE's category alone decides nothing."""
    t = str(row.get("Source Evaluation Type") or "")
    return bool(CONSTRUCTION_EVALUATION.search(t)) and not FARM_EVALUATION.search(t)


def _key_part(evaluation: str) -> str:
    e = _norm(evaluation)
    return e if EVALUATION.fullmatch(e) else "x" + hashlib.sha1(e.encode("utf-8")).hexdigest()[:12]


def group_key(row: dict) -> str:
    """<site id>_<evaluation number>; with no evaluation number <site id>_noeval-<a hash of the row's type, category,
    comment, program area and evaluation type> (module docstring, Records)."""
    sid, ev = _norm(row["Site ID"]), _norm(row.get("Source Evaluation Number"))
    if ev:
        return f"{sid}_{_key_part(ev)}"
    h = hashlib.sha1("|".join(_norm(row.get(c)) for c in NOEVAL_COLUMNS).encode("utf-8")).hexdigest()[:12]
    return f"{sid}_noeval-{h}"


def row_id(row: dict) -> str:
    """A violation row's identity within its record: every column but its status, blanks folded."""
    return "|".join(_norm(row.get(c)) for c in ROW_COLUMNS)


def loose_id(row: dict) -> str:
    """A row's identity without its start day: a row listed again with a changed start day is the same row."""
    return "|".join(_norm(row.get(c)) for c in LOOSE_COLUMNS)


# ---------------------------------------------------------------- the saved state

def _digest(lines) -> str:
    return hashlib.sha1("\n".join(sorted(lines)).encode("utf-8")).hexdigest()[:20]


def _answer(what: str, values, sids, rows: list[dict], n: int, last_n: int, extra=()) -> dict:
    """A short answer as the state keeps it: its size and two digests, the rows by id (with `extra`, the sites listed,
    for the whole read) and the count of rows at each of its sites."""
    per = {s: 0 for s in sids}
    for r in rows:
        sid = _norm(r["Site ID"])
        per[sid] = per.get(sid, 0) + 1
    return {"what": what, "values": values, "rows": n, "last_rows": last_n, "sites": len(per),
            "row_ids": _digest([row_id(r) for r in rows] + [f"site {s}" for s in extra]),
            "per_site": _digest(f"{s}:{c}" for s, c in per.items())}


def _what(entry: dict) -> str:
    if entry["what"] == "read":
        return "the whole read"
    return f"the violations of {len(entry['values'])} site types ({', '.join(entry['values'])})"


def judge(state: dict, read: dict, at: str) -> dict:
    """Whether a read is short (module docstring, A run), its sizes returned. Sets read["violations"] (the rows of
    the groups not failed), read["failed_groups"], read["accepted_short"] and state.read's rows_by_site,
    short_answers and accepted_short; ReadFailed when the read holds no site or violation, or is short as a whole and
    is not the repeat of a short answer."""
    rd = state.setdefault("read", {})
    last = rd.get("rows_by_site") if isinstance(rd.get("rows_by_site"), dict) else {}
    pending = [p for p in rd.get("short_answers") or [] if isinstance(p, dict)]
    rows, home, groups = read["rows"], read["home"], read["groups"]
    at_site: dict[str, list[dict]] = {}
    for r in rows:
        at_site.setdefault(_norm(r["Site ID"]), []).append(r)
    sizes = {"sites": len(read["sites"]), "violation_rows": len(rows),
             "discharge_rows": sum(1 for r in rows if is_discharge(r))}
    if not sizes["sites"] or not sizes["violation_rows"]:
        raise ReadFailed("the explorer listed no site or no violation: the saved records stay")
    prev_sizes = rd.get("sizes") or {}
    short_sizes = [(k, sizes[k], prev_sizes[k]) for k in sizes
                   if isinstance(prev_sizes.get(k), int) and prev_sizes[k] and sizes[k] < SHORT_SHARE * prev_sizes[k]]
    short_groups = []
    for gi, g in enumerate(groups):
        sids = sorted(s for s, i in home.items() if i == gi)
        got = sum(len(at_site.get(s, [])) for s in sids)
        expected = sum(int(last.get(s) or 0) for s in sids)
        if expected and got < SHORT_SHARE * expected:
            short_groups.append({"values": g, "sids": sids, "rows": got, "last_rows": expected})
    new_pending: list[dict] = []
    accepted: list[dict] = []

    def repeated(entry: dict) -> bool:
        """Whether a short answer repeats one first seen at least RETRY_H hours earlier (then it is taken)."""
        p = next((p for p in pending if p.get("what") == entry["what"] and
                  (p.get("row_ids") == entry["row_ids"] or p.get("per_site") == entry["per_site"])), None)
        entry["first_at"] = (p or {}).get("first_at") or at
        if p and _hours_since(entry["first_at"], at) >= RETRY_H:
            same = ("the same rows by id" if p.get("row_ids") == entry["row_ids"]
                    else "the same count of rows at each site")
            accepted.append({"at": at, "what": _what(entry), "rows": entry["rows"], "last_rows": entry["last_rows"],
                             "first_short_at": entry["first_at"],
                             "why": f"the same short answer on two reads {_hours_since(entry['first_at'], at):.1f} "
                                    f"hours apart ({same}): taken as the source's own change; the rows it no longer "
                                    "lists stay in their records, marked as no longer listed"})
            return True
        new_pending.append(entry)
        return False

    if short_sizes or (short_groups and len(short_groups) == len(groups)):
        sids = sorted(set(read["sites"]) | set(at_site))
        entry = _answer("read", None, sids, rows, sizes["violation_rows"], int(prev_sizes.get("violation_rows") or 0),
                        extra=sorted(read["sites"]))
        if not repeated(entry):
            rd["short_answers"] = new_pending
            if short_sizes:
                k, n, prev = short_sizes[0]
                raise ReadFailed(f"the read holds {n} {k.replace('_', ' ')} where the last good read held {prev}: a "
                                 "short read, the saved records stay")
            raise ReadFailed("every group's violations answered fewer rows than its sites held at the last good read: "
                             "a short read, the saved records stay")
        short_groups = []
    failed = [x for x in short_groups
              if not repeated(_answer("group", x["values"], x["sids"],
                                      [r for s in x["sids"] for r in at_site.get(s, [])], x["rows"], x["last_rows"]))]
    rd["short_answers"] = new_pending
    if accepted:
        rd["accepted_short"] = ((rd.get("accepted_short") or []) + accepted)[-10:]
    failed_sids = {s for x in failed for s in x["sids"]}
    read["violations"] = [r for r in rows if _norm(r["Site ID"]) not in failed_sids]
    read["failed_groups"] = [{"values": x["values"], "rows": x["rows"], "last_rows": x["last_rows"]} for x in failed]
    read["accepted_short"] = accepted
    # each site's rows at this read; a failed group's sites keep the last good read's, and while a group failed a site
    # no longer counted anywhere keeps its count too
    expect = {s: n for s, n in last.items() if s in failed_sids or (failed and s not in home)}
    for s, i in home.items():
        if s not in failed_sids and at_site.get(s):
            expect[s] = len(at_site[s])
    rd["rows_by_site"] = dict(sorted(expect.items()))
    rd.pop("rows_by_value", None)
    return sizes


def _statuses(copies: list[dict]) -> str:
    return "; ".join(sorted({_norm(c.get("Status")) for c in copies if _norm(c.get("Status"))}))


def _seen(x: dict, copies: list[dict], at: str) -> dict:
    """A saved row listed again: its served row and copies now, its status history extended when the status changed."""
    status = _statuses(copies)
    hist = list(x.get("status_history") or [])
    if not hist or hist[-1]["status"] != status:
        hist.append({"status": status, "seen": local_day(at)})
    out = {**x, "row": copies[0], "copies": len(copies), "status_history": hist, "last_seen_at": at}
    out.pop("gone_at", None)
    return out


def match_rows(saved: list[dict], rows: list[dict], at: str) -> list[dict]:
    """The saved rows of a record matched to a good read's rows (module docstring, Records): by every column but the
    status, then a row listed with a changed start day only; a saved row left over is marked gone, a read row left
    over is new."""
    distinct: dict[str, list[dict]] = {}
    for r in rows:
        distinct.setdefault(row_id(r), []).append(r)
    old: dict[str, list[dict]] = {}
    for x in saved:
        old.setdefault(row_id(x["row"]), []).append(x)
    out, unmatched = [], []
    for i, copies in distinct.items():
        if old.get(i):
            out.append(_seen(old[i].pop(0), copies, at))
        else:
            unmatched.append(copies)
    left = [x for xs in old.values() for x in xs]
    for copies in unmatched:
        j = next((n for n, x in enumerate(left) if loose_id(x["row"]) == loose_id(copies[0])), None)
        if j is None:
            out.append({"row": copies[0], "copies": len(copies), "first_seen_at": at, "last_seen_at": at,
                        "status_history": [{"status": _statuses(copies), "seen": local_day(at)}]})
            continue
        x = left.pop(j)
        x.setdefault("start_first_listed", x["row"].get(START))
        out.append(_seen(x, copies, at))
    for x in left:
        out.append({**x, "gone_at": x.get("gone_at") or at})
    return out


def fold(state: dict, read: dict, at: str) -> dict:
    """Merge a good read (in whole or but for its failed groups) into state (judge first). Returns the read's
    counts for meta."""
    sizes = judge(state, read, at)
    failed_values = {v for f in read.get("failed_groups") or [] for v in f["values"]}
    types: dict[str, int] = {}
    left: dict[str, int] = {}
    by_group: dict[str, list[dict]] = {}
    others: dict[str, dict[str, int]] = {}
    by_comment, clocks = 0, 0
    for r in read["violations"]:
        t = _norm(r["Type"])
        types[t] = types.get(t, 0) + 1
        k = group_key(r)
        how = selected_by(r)
        if how is None:
            others.setdefault(k, {})
            others[k][t] = others[k].get(t, 0) + 1
            continue
        if parse_day(r[START])[1]:
            clocks += 1
        if is_construction(r):
            left[CONSTRUCTION_LEFT] = left.get(CONSTRUCTION_LEFT, 0) + 1
            continue
        day, _ = parse_day(r[START])
        if day is not None and int(day[:4]) >= FIRST_YEAR and day < FROM_DAY:
            left[EARLY_LEFT] = left.get(EARLY_LEFT, 0) + 1
            continue
        by_comment += how == "comment"
        by_group.setdefault(k, []).append(r)
    saved = state.setdefault("groups", {})
    sites = state.setdefault("sites", {})
    # the sites of a failed group: their saved records stay exactly as they were
    protected = {sid for sid, s in read["sites"].items() if set(s["types"]) & failed_values}
    failed_lists = [f["values"] for f in read.get("failed_groups") or []]
    protected |= {sid for sid, i in read["home"].items() if read["groups"][i] in failed_lists}
    protected |= {sid for sid, s in sites.items() if set(s.get("types") or []) & failed_values}
    for k, rows in by_group.items():
        g = saved.setdefault(k, {"first_seen_at": at})
        g.update(site_id=_norm(rows[0]["Site ID"]), rows=match_rows(g.get("rows") or [], rows, at),
                 repeated_rows=len(rows) - len({row_id(r) for r in rows}),
                 other_types=dict(sorted(others.get(k, {}).items())), last_seen_at=at)
        g.pop("gone_at", None)
    for k, g in saved.items():
        if k not in by_group and not g.get("gone_at") and g["site_id"] not in protected:
            g["gone_at"] = at
    # the sites of the saved records: a read that lists a site again replaces its fields; one that lists it no more
    # keeps the saved fields (gone_at marks since when, unless a value's export fell short of the service's count)
    wanted = {g["site_id"] for g in saved.values()}
    for sid in wanted:
        s = sites.setdefault(sid, {"first_seen_at": at})
        got = read["sites"].get(sid)
        if got:
            s.update(row=got["row"], types=got["types"], last_seen_at=at)
            s.pop("gone_at", None)
        elif s.get("row") and not s.get("gone_at") and not read["shortfall"] and sid not in protected:
            s["gone_at"] = at
        if sid in read["permits"]:
            s["permits"] = [{v: _norm(p.get(c)) or None for c, v in PERMIT_KEPT.items()} for p in read["permits"][sid]]
        if not s.get("row"):                    # a site the sites export never listed: its name from a violation row
            r = next(x["row"] for g in saved.values() if g["site_id"] == sid for x in g["rows"])
            s["from_violation"] = {"Site Name": r["Site Name"], "Site Number": r["Site Number"]}
    for sid in [x for x in sites if x not in wanted]:
        del sites[sid]
    by_year: dict[str, int] = {}
    for r in read["violations"]:
        if is_discharge(r):
            y = (parse_day(r[START])[0] or "none")[:4]
            by_year[y] = by_year.get(y, 0) + 1
    return {"sizes": sizes, "types": dict(sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))),
            "left_out": dict(sorted(left.items())), "rows_selected_by_comment": by_comment,
            "discharge_rows_by_start_year": dict(sorted(by_year.items())),
            "start_values_with_a_clock": clocks, "site_type_values": read["values"],
            "groups": [len(g) for g in read["groups"]], "service_counts": read["counts"], "listed": read["listed"],
            "shortfall": read["shortfall"], "failed_groups": read.get("failed_groups") or [],
            "accepted_short": read.get("accepted_short") or [],
            "sites_in_violations_not_listed": len({_norm(r["Site ID"]) for r in read["violations"]}
                                                   - set(read["sites"]))}


# ---------------------------------------------------------------- the records

def site_point(row: dict | None) -> dict | None:
    """EGLE's point for the site from its sites export row: two numbers inside MI_BOX, never (0, 0)."""
    if not row:
        return None
    try:
        lat, lon = float(_norm(row.get("Latitude"))), float(_norm(row.get("Longitude")))
    except ValueError:
        return None
    if (lat, lon) == (0.0, 0.0) or not (MI_BOX[0] <= lat <= MI_BOX[1] and MI_BOX[2] <= lon <= MI_BOX[3]):
        return None
    return {"lat": lat, "lon": lon}


def water_answer(texts: list[str]) -> dict:
    """{answer, words, hedged_words, waterbody_text, drain_words} of the shared clause rules over EGLE's comments."""
    w = S.water_reached([], texts)
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), sentences) if w["answer"] != "no" else None
    return {**w, "drain_words": drain}


def _quoted(items: list[str]) -> str:
    q = [f'"{x}"' for x in items]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " and " + q[-1]


def kind_basis(rows: list[dict], evaluation: str, eval_types: list[str]) -> str:
    """raw.record_kind_basis: the types, the evaluation, and the sentence of each row brought in by its comment."""
    by_type = list(dict.fromkeys(_norm(r["Type"]) for r in rows if is_discharge(r)))
    commented = [(_norm(r["Type"]), s) for r in rows if not is_discharge(r)
                 for s in comment_release(r["Citation Comments"])]
    named = by_type or list(dict.fromkeys(t for t, _ in commented))
    said = f", {_quoted(eval_types)}" if eval_types else ""
    out = f"the department's violation record: {_quoted(named)} (evaluation {evaluation or 'not given'}{said})"
    for t, s in dict.fromkeys(commented):
        out += f'; the department\'s comment on "{t}": "{s}"'
    return out


def make_record(key: str, g: dict, site: dict | None, at: str) -> dict:
    listed = [x for x in g.get("rows") or [] if not x.get("gone_at")]
    use = listed or g.get("rows") or []
    rows = [x["row"] for x in use]
    first = rows[0]
    sid = g["site_id"]
    srow = (site or {}).get("row")
    name = _norm((srow or {}).get("Site Name")) or _norm(first.get("Site Name")) or None
    types = list(dict.fromkeys(_norm(r["Type"]) for r in rows))
    comments = list(dict.fromkeys(_norm(r["Citation Comments"]) for r in rows if _norm(r["Citation Comments"])))
    evaluation = _norm(first.get("Source Evaluation Number"))
    eval_types = list(dict.fromkeys(_norm(r["Source Evaluation Type"]) for r in rows
                                    if _norm(r["Source Evaluation Type"])))
    days, not_used = [], []
    for x in use:
        d, why = start_of(x["row"].get(START), x.get("first_seen_at") or g.get("first_seen_at") or at)
        if d:
            days.append(d)
        else:
            not_used.append({"value": _norm(x["row"].get(START)) or None, "reason": why})
    day = min(days) if days else None
    w = water_answer(comments)
    water = None if w["answer"] == "no" else (w.get("waterbody_text") or None)
    animal, basis = S.animal_of(None, None, name, comments)
    if basis:
        basis = (basis.replace("the incident statement", "the department's comments", 1)
                 .replace("a staff note", "the department's comments", 1))
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": w["answer"]}
    if basis:
        farm["animal_basis"] = basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if name:
        farm["facility_as_written"] = name
    permits = (site or {}).get("permits") or []
    numbers = sorted({p["number"] for p in permits if p.get("number") and p.get("program") == NPDES_PROGRAM})
    pt = site_point(srow)

    def entry(x):
        e = {**x["row"], "_selected_by": selected_by(x["row"]), "_first_seen_at": x.get("first_seen_at")}
        if x.get("copies", 1) > 1:
            e["_copies"] = x["copies"]
        if len(x.get("status_history") or []) > 1:
            e["_status_history"] = x["status_history"]
        if x.get("start_first_listed") and _norm(x["start_first_listed"]) != _norm(x["row"].get(START)):
            e["_start_first_listed"] = x["start_first_listed"]
        return e

    commented = [{"type": _norm(r["Type"]), "words": s} for r in rows if not is_discharge(r)
                 for s in comment_release(r["Citation Comments"])]
    raw = {"site_id": sid, "site_number": _norm((srow or {}).get("Site Number")) or _norm(first.get("Site Number")) or None,
           "site_name": name, "site_type": ((site or {}).get("types") or [None])[0],
           "site_types": (site or {}).get("types") or [],
           "address": _norm((srow or {}).get("Addr Line 1")) or None,
           "address_2": _norm((srow or {}).get("Addr Line 2")) or None,
           "city": _norm((srow or {}).get("City")) or None, "zip": _norm((srow or {}).get("Zip")) or None,
           "county": _norm((srow or {}).get("County")) or None, "state": "MI",
           "state_code_as_written": _norm((srow or {}).get("State Code")) or None,
           "evaluation_number": evaluation or None, "evaluation_types": eval_types, "types": types,
           "statuses": list(dict.fromkeys(s for r in rows for s in _statuses([r]).split("; ") if s)),
           "categories": list(dict.fromkeys(_norm(r["Category"]) for r in rows)),
           "program_areas": list(dict.fromkeys(_norm(r["Program Area"]) for r in rows if _norm(r["Program Area"]))),
           "comments": comments, "violations": [entry(x) for x in use],
           "record_kind_basis": kind_basis(rows, evaluation, eval_types),
           "record_note": RECORD_NOTE, "start_as_written": next((_norm(x["row"].get(START)) for x in use
                                                                  if start_of(x["row"].get(START),
                                                                              x.get("first_seen_at") or at)[0] == day),
                                                                 None) if day else None,
           "started_basis": STARTED_BASIS if day else None, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "permits": permits, "permit_numbers": numbers,
           "first_seen_at": g.get("first_seen_at"), "last_seen_in_source": (g.get("last_seen_at") or "")[:10] or None,
           "_read_at": g.get("last_seen_at") or at}
    if len(set(days)) > 1:
        raw["start_days"] = sorted(set(days))
    if not_used:
        raw["start_not_used"] = not_used
    if commented:
        raw["selected_by_comment"] = commented
    if g.get("other_types"):
        raw["same_evaluation_other_types"] = g["other_types"]
    if g.get("repeated_rows"):
        raw["repeated_rows"] = g["repeated_rows"]
    gone = [{**x["row"], "_no_longer_listed_since": x["gone_at"][:10]} for x in g.get("rows") or [] if x.get("gone_at")]
    if gone and listed:
        raw["violations_no_longer_listed"] = gone
    if g.get("gone_at"):
        raw["no_longer_listed_since"] = g["gone_at"][:10]
    if (site or {}).get("gone_at"):
        raw["site_no_longer_listed_since"] = site["gone_at"][:10]
    if not srow and (site or {}).get("from_violation"):
        raw["site_from_violation_row"] = True
    if w["answer"] == "no" and w.get("words"):
        raw["_no_water_reason"] = f'EGLE\'s comment says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if pt:
        raw["site_point"] = {"site_id": sid, **pt, "list": "the department's MiEnviro list of sites"}
        raw["site_point_note"] = SITE_POINT_NOTE
    started = datetime.fromisoformat(day).replace(tzinfo=TZ).isoformat() if day else None
    return event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                 waterbody_text=water, lat=None, lon=None, coord_source=None, started_at=started, ended_at=None,
                 time_precision="day", reported_at=None, published_at=None, source_updated_at=None,
                 fetched_at=g.get("last_seen_at") or at, material=None, volume_gal=None, volume_text=None,
                 estimate_flag="unknown", authority=AUTHORITY, source_url=SITE_PAGE.format(site=sid), raw=raw,
                 parse_error=None, farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved group, the newest start first (a record with no start last)."""
    sites = state.get("sites") or {}
    out = [make_record(k, g, sites.get(g["site_id"]), at) for k, g in sorted((state.get("groups") or {}).items())
           if g.get("rows")]
    out.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    by_year: dict[str, int] = {}
    for r in out:
        y = r["started_at"][:4] if r["started_at"] else "no start"
        by_year[y] = by_year.get(y, 0) + 1
    return out, {"by_year": dict(sorted(by_year.items())),
                 "water_reached": {a: sum(1 for r in out if r["farm"]["water_reached"] == a)
                                   for a in ("yes", "no", "not stated")},
                 "with_site_point": sum(1 for r in out if r["raw"].get("site_point")),
                 "with_permit_number": sum(1 for r in out if r["raw"].get("permit_numbers")),
                 "with_a_row_selected_by_comment": sum(1 for r in out if r["raw"].get("selected_by_comment")),
                 "no_start": sorted(r["source_record_id"] for r in out if not r["started_at"]),
                 "by_site_type": _count(r["raw"].get("site_type") or "none" for r in out)}


def _count(vals) -> dict:
    out: dict[str, int] = {}
    for v in vals:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _failed_groups_text(failed: list[dict]) -> str:
    return "; ".join(f"the violations of {len(f['values'])} site types ({', '.join(f['values'])}) answered {f['rows']} "
                     f"rows where the last good read held {f['last_rows']}: their saved records stay" for f in failed)


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    try:
        state = read_json(state_path, {}) or {}
    except ValueError:
        state = {}
    rd = state.setdefault("read", {})
    started = time.monotonic()
    reader = Reader(started + RUN_LIMIT_S, get)
    errors, note, stats = [], "not due", None
    h = _hours_since(rd.get("checked_at"), at)
    due = "--force" in argv or not (0 <= h < (RETRY_H if rd.get("last_failure") else READ_EVERY_H))
    if due:
        rd["checked_at"] = at           # the attempt: a read that fails is tried again RETRY_H after it
        try:
            read = read_all(reader)
            stats = fold(state, read, at)
            rd.update(read_at=at, stats=stats)
            if read["failed_groups"]:
                note = f"read in part: {len(read['failed_groups'])} of {len(read['groups'])} groups failed"
                rd["last_failure"] = {"at": at, "reason": _failed_groups_text(read["failed_groups"])}
            else:
                rd["sizes"] = stats["sizes"]
                rd.pop("last_failure", None)
                note = f"read: {stats['sizes']['violation_rows']} violation rows at {stats['sizes']['sites']} sites"
            if read["accepted_short"]:
                note += f"; {len(read['accepted_short'])} short answer(s) taken on their repeat"
        except (requests.RequestException, ValueError, OSError, csv.Error) as e:
            note = "failed"
            rd["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = rd.get("last_failure")
    if lf:
        errors.append(f"explorer: the read of {lf.get('at')} failed ({lf.get('reason')})")
    seconds = round(time.monotonic() - started, 1)
    if due:
        rd["last_cost"] = {"requests": reader.counter.made, "bytes_received": reader.bytes,
                           "bytes_on_the_wire": reader.wire, "seconds": seconds}
    write_json(state_path, state)
    recs, counts = records(state, at)
    meta = {"registry_ids": [SOURCE_ID], "export": EXPORT_URL, "map": MAP_PAGE,
            "reports": {"violations": REPORT_VIOLATIONS, "sites": REPORT_SITES, "permits": REPORT_PERMITS},
            "requests": reader.counter.made, "request_budget": MAX_REQUESTS,
            "read": {"note": note, **{k: v for k, v in rd.items()
                                      if k not in ("stats", "rows_by_site", "rows_by_value")}},
            "read_counts": rd.get("stats"), "records": len(recs), "agency_records": len(recs),
            "by_year": counts["by_year"], "water_reached": counts["water_reached"],
            "with_site_point": counts["with_site_point"], "with_permit_number": counts["with_permit_number"],
            "with_a_row_selected_by_comment": counts["with_a_row_selected_by_comment"],
            "by_site_type": counts["by_site_type"], "no_start": counts["no_start"],
            "not_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": TIME_NOTE, "errors": errors[:5],
            "cadence": f"the explorer's exports once in {READ_EVERY_H} hours (about 36 requests); none between"}
    if not state.get("groups"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: explorer {note}; {len(recs)} records; {reader.counter.made} requests")
    return 0 if state.get("groups") else 1


if __name__ == "__main__":
    sys.exit(main())
