"""Virginia DEQ's pollution reports that name manure, as reported farm waste releases ->
data/build/events/va-deq-prep-manure.json.

Source (registry va-deq-prep-manure; public, no sign-in, no token)
  The Pollution Response Program's (PReP) table of every pollution report DEQ has logged,
  https://gisdata.deq.virginia.gov/arcgis/rest/services/public/PREP_REPORT_EXPORTALL/MapServer/0 ("PRP_REPORT_EXPORTALL",
  a table with no geometry; 118,370 reports on 2026-12-21). A report is a call from the public or a permittee that DEQ
  logged, with DEQ's follow-up: the ORIGINAL_REPORT_* fields hold what the caller said, the other fields DEQ's own
  entries. The sewage-related reports of the same program are read by ingest/va_deq_prep.py. DEQ's statement for
  redistributed data (va_deq_prep.ATTRIBUTION) is kept in meta.attribution.

Requests (each counted in meta.requests; at most MAX_REQUESTS a run; PAUSE_S between two)
  Each run: the service's own count of the reports WHERE selects (returnCountOnly), then the rows (outFields=*, one
  page: the service's maxRecordCount is 2,000). WHERE is UPPER(MATERIALS_INVOLVED) LIKE '%MANURE%' (246 reports,
  847,806 bytes on 2026-12-21). Both GETs go through the shared transport with a browser user agent (the sewage reader's
  headers for the same host), each answer held to MAX_BYTES while it is received. So a run makes 2 requests.

Failed reads (the saved reports stay; meta.errors, state table.last_failure; the feed's health is false)
  A read fails, and nothing of it is folded, when a request fails or answers an error or a redirect; when an answer
  passes MAX_BYTES or is not JSON; when the count is not a number or is above one page; when the rows lack a field the
  table serves (NEEDED: a re-laid-out table), or a row lacks one of them, holds a date that is not an epoch from 1900
  to 2100 or any other field not of the table's type (DATES, FIGURES, WHOLE, TEXTS), has no received time or no IR_NUMBER, repeats
  another row's IR_NUMBER or names no manure in MATERIALS_INVOLVED; when the answer says the transfer limit was
  exceeded; when the rows are fewer than the service's own count; when the answer holds no row; or when it holds
  fewer than SHORT_SHARE
  (nine tenths) of the reports the last good read held or of the saved reports still listed. A report a good read no
  longer holds keeps its record: raw.no_longer_listed_since (the day of the first read without it) and
  raw.last_seen_in_source (the day of the last read that held it). A failed read stays in every run's output until a
  read succeeds.

Selection
  MATERIALS_INVOLVED is a comma list ("Manure, Sediment"). Its manure materials are the items that name manure. A
  report whose manure materials are only an odour or burning ("Manure Odor", "Burning Manure"; "Tires, Manure Odor":
  a material whose every word is manure, an odour, smell or burning word or an animal word, SMELL_ONLY, whatever
  the punctuation: "Manure (odor)", "Sheep Manure Odor") is left out, counted in meta.left_out with its reason,
  unless DEQ's WATERBODY_STATUS is "Impacted" or "Threatened": then it is kept under the rules of any other report
  (316013 "Manure Odor" and 46196 "Burning Manure", both Impacted); "Manure runoff and odor" is a release material. A report with any other
  manure material is kept, whatever else it lists: "Manure, Manure Odor", "Chicken Manure, Odor" and "Manure, fire"
  are kept.

Records (one per IR_NUMBER; event id va-deq-prep-manure:<IR_NUMBER>; event_type farm_release, status "unknown", no
end, no point: the table has none)
  - record_kind agency_record when DEQ's own fields record a finding: WATERBODY_STATUS "Impacted" or "Threatened",
    DEQ's INCIDENT_TYPES coding a fish kill ("Fish Kill (FKL)": 324717), DEQ's follow-up summary saying its own staff
    saw it (STAFF_SAW: "BRRO WQM staff observed while on monitoring run", 326565; an investigation alone, a team that is
    not DEQ's or a line that denies it says nothing), or a CLOSURE_REASON that states a violation, enforcement or a compliance or corrective action DEQ verified
    (FINDING_CLOSURES: "Appropriate compliance actions completed and verified by DEQ." and "Corrective actions
    taken by Resp. Party. Verified complete by DEQ. No additional actions required.", each an action DEQ verified,
    which presupposes a release DEQ found; or a clause with FINDING_WORDS and no denial: "No violation observed." and "Violation ruled
    out." state none); otherwise complaint (a
    report from the public that DEQ logged: listed, never coloured, never traced). The closure reasons that leave a
    report a complaint are in NOT_FINDING_CLOSURES; a reason
    in neither list is a complaint and is counted in meta.closure_reasons_not_known.
  - water_reached "yes" only for WATERBODY_STATUS "Impacted" (farm.water_reached_words quotes the field).
    "Threatened" is "not stated", the status kept in raw.waterbody_status. Otherwise, for an agency record, the shared
    clause rules (ia_dnr_focomp_spills.water_reached and drain_entered, imported unchanged) read DEQ's follow-up summary
    (FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS) only, never the caller's description: a no quotes its words in
    raw._no_water_reason. A complaint is "not stated". ORIGINAL_REPORT_IMPACTED_THREATENED_WATERBODY is the caller's
    claim and stays in raw.row only.
  - The water's name: DEQ's WATERBODY, else the caller's ORIGINAL_REPORT_WATERBODY (raw.water_name_basis says which); a
    value that names no water ("N/A", "Unknown", "None") is none. OTHER_WATERBODY_RECEPTOR stays in raw.row.
  - Times: the table's epochs hold Virginia's wall clock plus five hours all year (the layer's own time reference is
    Etc/GMT+5 with no daylight saving), decoded by the sewage reader's va_deq_prep.export_time (pinned there on PReP
    report 324738: the program's API gives 19:16:57 local for the epoch 1785889017000) and read as America/New_York.
    started_at the INCIDENT_DATE_TIME (raw.started_basis "incident"), reported_at the RECEIVED_DATE_TIME; seconds kept
    as given; a time of exactly midnight is a date (precision day): the table stores a date-only entry as midnight,
    and reading it as 00:00 would invent a time. A report with no incident time has no start. The
    case's closure (IR_DESCRIPTION_STATUS, CLOSURE_DATE, CLOSURE_REASON, CLOSURE_COMMENTS) is raw only, never an end.
  - Quantity: LOW_QUANTITY_TO_WATER and HIGH_QUANTITY_TO_WATER with QUANTITY_UNITS, DEQ's low and high estimates of the
    quantity to water, only when both figures are above zero (-1 is DEQ's "unknown") and the unit is a real one (not
    blank, not "Unknown" or "N/A"): one figure when the two are equal ("2000 Gallons"), else the range as written ("5
    to 25 Gallons"). volume_gal and volume_text only for one figure in gallons. A figure alone is kept in raw.row only.
  - material: MATERIALS_INVOLVED as written; farm.material_as_written its manure materials. farm.facility_as_written the
    caller's ORIGINAL_REPORT_FACILITY_NAME as written ("N/A" and the like are none). animal by the shared rule
    (ia_dnr_focomp_spills.animal_of): the manure materials ("Chicken Manure" -> poultry), DEQ's follow-up summary,
    then the facility's name.
  - fish_kill true when DEQ's INCIDENT_TYPES lists a fish kill ("Fish Kill", "Fish Kill (FKL)"); else absent.
  - A report DEQ marks sewage-related (SEWAGE_RELATED "Y") whose record va-deq-prep:<IR_NUMBER> is in the sewage
    reader's events file (--sewage-events) is that record's duplicate (duplicate_of, raw.duplicate_basis), listed and
    colouring nothing, only while that record is one the sewage reader publishes as a typed report: a record it holds
    for review (event_type "unknown" or a parse_error: "not a sewer-overflow category ... kept for review", 324717, a
    dairy's manure fish kill DEQ marks sewage-related) is no record to yield to, so the farm record is the one
    published and placed, and the sewage reader marks its held record the farm record's duplicate
    (va_deq_prep.yield_to_farm); the link is saved with the report (and dropped when a usable file no longer holds the record or
    the report is now left out). A file that is missing, cannot be read or is not an events file changes no link: a
    link saved from an earlier run stands whatever the row now says, no new one is made, and the feed's health is
    false with a fixed message.
  - source_url opens the report itself: the layer's own query for its IR_NUMBER in the service's HTML form
    (record_url), never the layer's front page.
  - The county or city (FIPS_CITY_COUNTY "019/Bedford County" -> raw.county "Bedford County"), the address, DEQ's
    region and every other field as served stay in raw.row; raw.state VA.

Run from pipeline/: python -m ingest.va_deq_prep_manure [--at ISO] [--state PATH] [--out PATH] [--raw-dir DIR]
    [--sewage-events PATH] [--file ANSWER]
  --file reads a saved rows answer instead of the network (tests, replays); its own length stands for the count.
"""
from __future__ import annotations

import json
import re
import sys
import time
from decimal import Decimal
from pathlib import Path

import requests

from common import BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso, read_json
from common import stamp, write_events, write_json
from ingest import ia_dnr_focomp_spills as S
from ingest import va_deq_prep as SEWAGE
from ingest.echo_pacing import Requests

SOURCE_ID = "va-deq-prep-manure"
LAYER = "https://gisdata.deq.virginia.gov/arcgis/rest/services/public/PREP_REPORT_EXPORTALL/MapServer/0"
STATE_PATH = BUILD_DIR / "va-deq-prep-manure-state.json"
AUTHORITY = "Virginia Department of Environmental Quality, Pollution Response Program (a pollution report)"
WHERE = "UPPER(MATERIALS_INVOLVED) LIKE '%MANURE%'"
PAGE_MAX = 2000             # the service's maxRecordCount: a count above it is a failed read, never a partial one
MAX_REQUESTS = 2            # a run's budget: the count and the rows
MAX_BYTES = 16_000_000      # an answer held to this while it is received (847,806 bytes for 246 rows on 2026-12-21)
SHORT_SHARE = 0.9           # a read with fewer reports than this share of the last good read's, or of the saved, is short
PAUSE_S = 1.0               # between two requests to the host
TZ_NAME = "America/New_York"
HEADERS = {**BROWSER_HEADERS, "Accept": "application/json, text/plain, */*"}
# every field the table serves (its field list on 2026-12-21): an answer that lacks one is a changed table, so a saved
# row is never replaced by a row with fields missing
NEEDED = ("OBJECTID", "DEQ_REGION", "FIPS_CITY_COUNTY", "IR_DESCRIPTION_STATUS", "IR_NUMBER", "LEGACY_IR_NUMBER",
          "ASSOCIATED_IR", "INCIDENT_DATE_TIME", "RECEIVED_DATE_TIME", "INCIDENT_NAME",
          "FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS", "INCIDENT_ADDRESS_1", "INCIDENT_ADDRESS_2", "INCIDENT_CITY",
          "INCIDENT_STATE", "INCIDENT_ZIP_CODE", "DETAILED_LOCATION_DESCRIPTION", "CLOSURE_DATE", "CLOSURE_REASON",
          "CLOSURE_COMMENTS", "WATERBODY_STATUS", "WATERBODY", "LOW_QUANTITY_TO_WATER", "HIGH_QUANTITY_TO_WATER",
          "QUANTITY_UNITS", "OTHER_WATERBODY_RECEPTOR", "EPA_ID", "SSORS_ID", "VDEM_NUMBER", "NRC_ID", "SEWAGE_RELATED",
          "WEATHER_EVENT", "RELEASE_ORIGIN", "MEDIA_TYPE", "INCIDENT_TYPES", "MATERIALS_INVOLVED",
          "MEDIA_SPECIFIC_INFORMATION", "PARTICIPATING_PROGRAM", "OTHER_AGENCIES", "ORIGINAL_REPORT_INCIDENT_DATE_TIME",
          "ORIGINAL_REPORT_INCIDENT_DATE_UNKNOWN", "ORIGINAL_REPORT_RECEIVED_DATE_TIME",
          "ORIGINAL_REPORT_IS_INCIDENT_STILL_OCCURING", "ORIGINAL_REPORT_NOTIFIED_OTHER_AGENCIES",
          "ORIGINAL_REPORT_AGENCIES_NOTIFIED", "ORIGINAL_REPORT_REPORTED_DESCRIPTION_OF_INCIDENT",
          "ORIGINAL_REPORT_INCIDENT_ADDRESS_1", "ORIGINAL_REPORT_INCIDENT_ADDRESS_2", "ORIGINAL_REPORT_INCIDENT_CITY",
          "ORIGINAL_REPORT_INCIDENT_STATE", "ORIGINAL_REPORT_INCIDENT_ZIP_CODE", "ORIGINAL_REPORT_LOCATION_DESCRIPTION",
          "ORIGINAL_REPORT_IMPACTED_THREATENED_WATERBODY", "ORIGINAL_REPORT_IS_NAME_OF_WATERBODY_UNKNOWN",
          "ORIGINAL_REPORT_WATERBODY", "ORIGINAL_REPORT_PERMITTED", "ORIGINAL_REPORT_FACILITY_NAME",
          "ORIGINAL_REPORT_PERMIT_NUMBER", "ORIGINAL_REPORT_EPA_ID", "ORIGINAL_REPORT_SSORS_ID",
          "ORIGINAL_REPORT_VDEM_NUMBER", "ORIGINAL_REPORT_NRC_ID", "ORIGINAL_REPORT_SEWAGE_RELATED",
          "SEWAGE_INFO_DURATION_OF_EVENT_HRS", "SEWAGE_INFO_IMPACTS", "SEWAGE_INFO_STEPS_TAKEN",
          "SEWAGE_INFO_SYSTEM_STRUCTURE", "SEWAGE_INFO_OTHER_TYPE_OF_STRUCTURE", "SEWAGE_INFO_CAUSE_OF_EVENT",
          "SEWAGE_INFO_CORRECTIVE_ACTION_TAKEN", "SEWAGE_INFO_WET_WEATHER_EVENT", "SEWAGE_INFO_PRECIPITATION_INCHES",
          "SEWAGE_INFO_DISCHARGE_TREATED", "SEWAGE_INFO_DISCHARGE_VOLUMN_GALLONS")
DATES = ("INCIDENT_DATE_TIME", "RECEIVED_DATE_TIME", "CLOSURE_DATE", "ORIGINAL_REPORT_INCIDENT_DATE_TIME",
         "ORIGINAL_REPORT_RECEIVED_DATE_TIME")
# the table's field types (its field list on 2026-12-21): the other fields are text
FIGURES = ("LOW_QUANTITY_TO_WATER", "HIGH_QUANTITY_TO_WATER", "SEWAGE_INFO_DURATION_OF_EVENT_HRS",
           "SEWAGE_INFO_PRECIPITATION_INCHES")
WHOLE = ("OBJECTID", "RELEASE_ORIGIN", "SEWAGE_INFO_DISCHARGE_VOLUMN_GALLONS")
TEXTS = tuple(n for n in NEEDED if n not in DATES + FIGURES + WHOLE)
EPOCH_MIN, EPOCH_MAX = -2_208_988_800_000, 4_102_444_800_000     # 1900-01-01 and 2100-01-01: a date the reader reads
MANURE = re.compile(r"manure", re.I)
ODOUR_OR_BURNING = re.compile(r"\b(?:odou?rs?|burn\w*)\b", re.I)
# the words a material that names manure only as an odour or as burning may hold: "Manure Odor", "Burning Manure",
# "Chicken Manure Odor"; any other word ("Manure runoff and odor", "Manure (not burning)") makes it a release material
SMELL_ONLY = re.compile(r"(?:manures?|odou?rs?|smells?|burn(?:s|ing|ed|t)?|chickens?|poultry|hogs?|pigs?|swine|dairy|"
                        r"dairies|cows?|cattle|beef|horses?|turkeys?|sheep|goats?|broilers?|livestock|animals?)", re.I)
NO_VALUE = re.compile(r"^\s*(?:n\s*/?\s*a|none|unknown|not\s+known|not\s+applicable)\s*\.?\s*$", re.I)
FISH_KILL = re.compile(r"\bfish\s+kill\b", re.I)
NO_UNIT = {"", "UNKNOWN"}
IMPACTED, THREATENED = "Impacted", "Threatened"
# CLOSURE_REASON values (DEQ's closing entry, as written) that record DEQ's finding: a compliance or corrective action
# on the report that DEQ verified presupposes a release DEQ found
FINDING_CLOSURES = {
    "appropriate compliance actions completed and verified by deq.",
    "corrective actions taken by resp. party. verified complete by deq. no additional actions required.",
}
# a closure reason with these words states a violation or an enforcement step
FINDING_WORDS = re.compile(r"\b(?:violations?|enforcement|consent\s+order|notice\s+of\s+violation|NOV)\b", re.I)
# a reason that denies or qualifies those words ("No violation observed.", "Not referred to enforcement.") states none
FINDING_DENIED = re.compile(r"\b(?:no|not|none|never|without|nor|unfounded|unsubstantiated|ruled\s+out|dismissed|"
                            r"cleared|withdrawn|disproven|false)\b|n't", re.I)
# CLOSURE_REASON values that record no finding about the report: it stays a complaint
NOT_FINDING_CLOSURES = {
    "not within deq jurisdiction. referred to external agency or locality for management.",
    "no compliance issue observed.",
    "pollution report being managed by a media-specific program.",
    "joint jurisdiction. notified and worked with external agency or locality.",
    "no release observed.",
    "no additional action required by deq (water).",
    "duplicate pollution report.",
    "no regulatory authority identified.",
    "insufficient info provided in report. contact deq regional office to provide additional info.",
}
TIME_NOTE = ("The table's times are Virginia's clock time plus five hours all year (the layer's time reference is "
             "Etc/GMT+5, with no daylight saving): five hours are taken off and the result is read as Eastern time. A "
             "time of exactly midnight is read as a date with no time.")
LIMITS = ("A pollution report DEQ logged that names manure among its materials. The table gives the incident and "
          "received times, the materials, the caller's description and DEQ's follow-up, the address and the name of a "
          "water when one was entered; it gives no point and no end of the release.")
# DEQ's follow-up summary saying its own staff saw the release: a line that opens with DEQ's names for itself and its
# offices and programs as its follow-up summaries write them (DEQ_NAMES: in the 72 saved reports DEQ 27 times, PREP 6,
# BRRO 2, WQM 2, VRO 2, VPA 1), up to three of them, then staff, an inspector or an investigator if named, then a verb
# of seeing ("BRRO WQM staff observed while on monitoring run", 326565). A team DEQ does not name itself by ("FARM staff
# observed"), an investigation alone ("DEQ investigated the complaint"), a denial before the verb ("No BRRO staff
# observed") and a sighting that is not of the release say nothing: what follows the verb must name the release by the
# shared rules' material words or a release word (RELEASE_SEEN: "observed manure in the ditch", "saw the discharge";
# never "observed clear water" or "observed while on monitoring run"), with no denial or other reporter before it
# (STAFF_NOT_RELEASE: "observed no discharge", "observed the caller reporting manure")
DEQ_NAMES = r"(?:DEQ|PREP|PReP|BRRO|WQM|VRO|VPA)"
STAFF_SAW = re.compile(rf"^\W*(?-i:{DEQ_NAMES})(?:\s+(?-i:{DEQ_NAMES})){{0,2}}\s+(?:(?:staff|inspectors?|investigators?)\s+)?"
                       r"(?:observed|saw|witnessed)\b", re.I)
STAFF_DENIED = re.compile(r"\b(?:no|not|never|nor|without|unable|cannot)\b|n't", re.I)
RELEASE_SEEN = re.compile(rf"{S.MATERIAL_WORD.pattern}|\b(?:wastes?|waste\s*water|discharg\w*|releas\w*|run-?off|"
                          r"spill\w*|overflow\w*)\b", re.I)
STAFF_NOT_RELEASE = re.compile(r"^\s*(?:(?:no|none|nothing|not|neither|nor)\b|n't|"
                               r"(?:the|a|an)\s+(?:caller|complainant|reporter|resident|neighbou?r|citizen)s?\b)|"
                               r"\breport(?:ing|ed|s)?\b", re.I)


def staff_saw(summary: str | None) -> str | None:
    """The line of DEQ's follow-up summary that says DEQ's staff saw the release (STAFF_SAW, then RELEASE_SEEN), as
    written, or None; a denial (STAFF_DENIED) before the verb, or a denial or another reporter (STAFF_NOT_RELEASE)
    between the verb and the release word, says nothing."""
    for line in re.split(r"[\n.;]+", summary or ""):
        m = STAFF_SAW.search(line)
        if not m or STAFF_DENIED.search(line[:m.end()]):
            continue
        tail = line[m.end():]
        seen = RELEASE_SEEN.search(tail)
        if seen and seen.groupdict().get("other") is None and not STAFF_NOT_RELEASE.search(tail[:seen.start()]):
            return line.strip(" -\t")
    return None


def record_url(ir: str) -> str:
    """The layer's own query for one report (its IR_NUMBER, a text field), in the service's HTML form: an address that
    opens that report's row."""
    from urllib.parse import quote
    where = quote("IR_NUMBER='" + ir + "'", safe="")
    return f"{LAYER}/query?where={where}&outFields=*&f=html"


SEWAGE_UNUSABLE = ("sewage events file: could not be used, so no new duplicate of a sewage record is marked; the "
                   "links saved earlier stand")


def clean(v) -> str | None:
    """A served text with its ends trimmed; None for an empty one. Inner line breaks are kept."""
    s = str(v).strip() if v is not None else ""
    return s or None


def key(v) -> str:
    return " ".join(str(v or "").split()).lower()


# ---------------------------------------------------------------- the network

class TableError(ValueError):
    """A table read that cannot be folded (module docstring, Failed reads)."""


def _take(counter: Requests) -> None:
    if not counter.take():
        raise TableError("the run's request budget is spent")


def _bounded_json(r) -> dict:
    """The answer's JSON, its body held to MAX_BYTES while it is received (a stated length over it is refused first)."""
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > MAX_BYTES:
        raise TableError(f"the table's answer states more than {MAX_BYTES} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > MAX_BYTES:
            raise TableError(f"the table's answer passed {MAX_BYTES} bytes: not read")
        body.append(piece)
    try:
        d = json.loads(b"".join(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise TableError("the table did not answer JSON") from e
    if not isinstance(d, dict):
        raise TableError("the table's answer is not an object")
    if "error" in d:
        raise TableError("the table answered an error")
    return d


def get_query(params: dict, counter: Requests, get=None) -> dict:
    """One GET of the table's query by the shared transport, counted; a redirect is a failed read."""
    time.sleep(PAUSE_S)
    _take(counter)
    r = http_get(f"{LAYER}/query", get=get or requests.get, source_id=SOURCE_ID, headers=HEADERS,
                 timeout=(20, 180), params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise TableError("the table answered with a redirect")
        r.raise_for_status()
        return _bounded_json(r)
    finally:
        r.close()


def check_answer(d: dict, what: str) -> list[dict]:
    """The rows (attributes) of an answer; TableError when a needed field is missing (a re-laid-out table), the
    transfer limit was exceeded, a row lacks a needed attribute or an IR_NUMBER, repeats an IR_NUMBER or names no
    manure."""
    names = {f.get("name") for f in d.get("fields") or [] if isinstance(f, dict)}
    missing = [n for n in NEEDED if n not in names]
    if missing:
        raise TableError(f"{what} lacks the fields {', '.join(missing)}: a changed table, not read")
    if d.get("exceededTransferLimit"):
        raise TableError(f"{what} was cut at the transfer limit")
    feats = d.get("features")
    if not isinstance(feats, list):
        raise TableError(f"{what} has no features list")
    rows, seen = [], set()
    for f in feats:
        a = f.get("attributes") if isinstance(f, dict) else None
        if not isinstance(a, dict):
            raise TableError(f"{what} has a row without attributes")
        lacks = [n for n in NEEDED if n not in a]
        if lacks:
            raise TableError(f"{what} has a row without {', '.join(lacks)}: a changed table, not read")
        bad = [n for n in DATES if a[n] is not None and not (isinstance(a[n], int) and not isinstance(a[n], bool)
                                                             and EPOCH_MIN <= a[n] <= EPOCH_MAX)]
        bad += [n for n in FIGURES if a[n] is not None and (isinstance(a[n], bool) or not isinstance(a[n], (int, float))
                                                            or a[n] != a[n] or abs(a[n]) > 1e15)]
        bad += [n for n in WHOLE if a[n] is not None and (isinstance(a[n], bool) or not isinstance(a[n], int))]
        bad += [n for n in TEXTS if a[n] is not None and not isinstance(a[n], str)]
        if a["RECEIVED_DATE_TIME"] is None:
            bad.append("RECEIVED_DATE_TIME")
        if bad:
            raise TableError(f"{what} has a row whose {', '.join(dict.fromkeys(bad))} the reader cannot read: a changed "
                             "table, not read")
        ir = clean(a.get("IR_NUMBER"))
        if not ir:
            raise TableError(f"{what} has a row without an IR_NUMBER")
        if ir in seen:
            raise TableError(f"{what} repeats an IR_NUMBER: not read")
        if not MANURE.search(str(a.get("MATERIALS_INVOLVED") or "")):
            raise TableError(f"{what} holds a row that names no manure: not the rows asked for")
        seen.add(ir)
        rows.append(a)
    return rows


def read_table(counter: Requests, get=None) -> dict:
    """{count, rows}: the service's count and the rows WHERE selects; TableError when either is not whole."""
    c = get_query({"where": WHERE, "returnCountOnly": "true", "f": "json"}, counter, get)
    count = c.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise TableError("the table gave no count")
    if count > PAGE_MAX:
        raise TableError(f"the table counts {count} reports, more than one page")
    d = get_query({"where": WHERE, "outFields": "*", "orderByFields": "OBJECTID", "returnGeometry": "false",
                   "f": "json"}, counter, get)
    rows = check_answer(d, "the table's rows")
    if len(rows) != count:
        raise TableError(f"the table answered {len(rows)} rows where it counts {count}: a short answer")
    return {"count": count, "rows": rows}


def saved_answer(path: str) -> dict:
    """A read from a saved rows answer (the service's JSON); its own length stands for the count."""
    rows = check_answer(json.loads(Path(path).read_text(encoding="utf-8")), f"saved answer {Path(path).name}")
    return {"count": len(rows), "rows": rows}


# ---------------------------------------------------------------- the state

def fold(state: dict, read: dict, at: str) -> None:
    """Merge a whole read into state; TableError, before anything is folded, when it holds no row or fewer than
    SHORT_SHARE of the last good read's reports or of the saved reports still listed."""
    rows = {clean(a["IR_NUMBER"]): a for a in read["rows"]}
    saved = state.setdefault("reports", {})
    listed = [k for k, r in saved.items() if not r.get("gone_at")]
    last = (state.get("table") or {}).get("rows") or 0
    if not rows:
        raise TableError("the table answered no row: the saved reports stay")
    if len(rows) < SHORT_SHARE * last:
        raise TableError(f"the table holds {len(rows)} reports where the last read held {last}: a short answer, the "
                         "saved reports stay")
    if len(rows) < SHORT_SHARE * len(listed):
        raise TableError(f"the table holds {len(rows)} reports where {len(listed)} are saved: a short answer, the "
                         "saved reports stay")
    for ir, a in rows.items():
        r = saved.setdefault(ir, {"first_seen_at": at})
        r["row"] = a
        r["last_seen_at"] = at
        r.pop("gone_at", None)
    for ir, r in saved.items():
        if ir not in rows and not r.get("gone_at"):
            r["gone_at"] = at
    t = state.setdefault("table", {})
    t.pop("last_failure", None)
    t.update(read_at=at, count=read["count"], rows=len(rows))


# ---------------------------------------------------------------- the record's rules

def materials(text: str | None) -> list[str]:
    return [m.strip() for m in str(text or "").split(",") if m.strip()]


def manure_materials(text: str | None) -> tuple[list[str], list[str]]:
    """(the manure materials that are a release, the odour or burning ones) of MATERIALS_INVOLVED."""
    m = [x for x in materials(text) if MANURE.search(x)]
    smell = [x for x in m if ODOUR_OR_BURNING.search(x) and all(SMELL_ONLY.fullmatch(w) for w in re.findall(r"\w+", x))]
    return [x for x in m if x not in smell], smell


def left_out_reason(row: dict) -> str | None:
    """Why a report is left out, or None: its manure materials are only an odour or burning and DEQ's waterbody status
    is neither Impacted nor Threatened (such a report is kept under the rules of any other)."""
    release, smell = manure_materials(row.get("MATERIALS_INVOLVED"))
    if release or (smell and clean(row.get("WATERBODY_STATUS")) in (IMPACTED, THREATENED)):
        return None
    if smell:
        burning = [x for x in smell if re.search(r"\bburn", x, re.I)]
        odour = [x for x in smell if x not in burning]
        return ("manure named only as an odour and as burning" if burning and odour else
                "manure named only as burning" if burning else "manure named only as an odour")
    return "no manure material"


def finding_words(reason: str) -> bool:
    """Whether a closure reason states a violation or an enforcement step: a clause of it (split at . ; , and "but")
    with FINDING_WORDS and no denial (FINDING_DENIED) in that clause."""
    return any(FINDING_WORDS.search(c) and not FINDING_DENIED.search(c)
               for c in re.split(r"[.;,:]|\bbut\b", reason))


def finding(row: dict) -> str | None:
    """The words of DEQ's own fields that record a finding (record_kind agency_record), or None."""
    status = clean(row.get("WATERBODY_STATUS"))
    if status in (IMPACTED, THREATENED):
        return f'DEQ\'s waterbody status (WATERBODY_STATUS): "{status}"'
    types = clean(row.get("INCIDENT_TYPES"))
    if types and FISH_KILL.search(types):
        return f'DEQ\'s incident types (INCIDENT_TYPES): "{types}"'
    saw = staff_saw(clean(row.get("FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS")))
    if saw:
        return f'DEQ\'s follow-up summary (FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS): "{saw}"'
    reason = clean(row.get("CLOSURE_REASON"))
    if reason and (key(reason) in FINDING_CLOSURES or finding_words(reason)):
        return f'DEQ\'s closure reason (CLOSURE_REASON): "{reason}"'
    return None


def water_name(row: dict) -> tuple[str | None, str | None]:
    """(name, basis): DEQ's WATERBODY, else the caller's ORIGINAL_REPORT_WATERBODY; a value that names no water is
    none."""
    for field, who in (("WATERBODY", "DEQ's waterbody (WATERBODY)"),
                       ("ORIGINAL_REPORT_WATERBODY", "the caller's waterbody (ORIGINAL_REPORT_WATERBODY)")):
        v = clean(row.get(field))
        if v and not NO_VALUE.match(v):
            return v, who
    return None, None


def water_answer(row: dict, kind: str) -> dict:
    """{answer, words, hedged_words, drain_words, basis} (module docstring): WATERBODY_STATUS first, then, for an agency
    record, the shared clause rules on DEQ's follow-up summary only."""
    status = clean(row.get("WATERBODY_STATUS"))
    if status == IMPACTED:
        return {"answer": "yes", "words": f'WATERBODY_STATUS: "{status}"',
                "basis": "DEQ's waterbody status (WATERBODY_STATUS)"}
    if status == THREATENED:
        return {"answer": "not stated", "basis": "DEQ's waterbody status (WATERBODY_STATUS) is \"Threatened\""}
    if kind != "agency_record":
        return {"answer": "not stated", "basis": "a complaint: the caller's words are not read for an answer"}
    summary = clean(row.get("FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS"))
    if not summary:
        return {"answer": "not stated", "basis": "DEQ's follow-up summary is empty"}
    texts = [summary]
    w = S.water_reached([], texts)
    norm = [S.normalise_caps(t) for t in texts]
    sentences = [(a, b) for n, o in zip(norm, texts) for a, b in zip(S.clauses(n), S.clauses(o))]
    drain = S._restore(S.drain_entered(norm), sentences) if w["answer"] != "no" else None
    return {**w, "drain_words": drain,
            "basis": "DEQ's follow-up summary (FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS), by the shared clause rules"}


def figure(v) -> Decimal | None:
    """A quantity figure above zero, or None (blank, 0, and DEQ's -1 for unknown)."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return None
    d = Decimal(repr(float(v)))
    return d if d > 0 else None


def number(d: Decimal) -> str:
    return format(d.to_integral_value(), "f") if d == d.to_integral_value() else format(d.normalize(), "f")


def quantity(row: dict) -> dict:
    """{quantity_as_written, volume_gal, volume_text} of the low and high figures and the unit (module docstring)."""
    lo, hi = figure(row.get("LOW_QUANTITY_TO_WATER")), figure(row.get("HIGH_QUANTITY_TO_WATER"))
    unit = clean(row.get("QUANTITY_UNITS")) or ""
    if lo is None or hi is None or unit.upper() in NO_UNIT or NO_VALUE.match(unit):
        return {}
    if lo == hi:
        out = {"quantity_as_written": f"{number(lo)} {unit}"}
        if unit.lower() in ("gallon", "gallons", "gal"):
            whole = lo == lo.to_integral_value()
            out["volume_gal"] = int(lo) if whole else float(lo)
            n = f"{int(lo):,}" if whole else f"{lo.normalize():,f}"
            out["volume_text"] = f"{n} {'gallon' if lo == 1 else 'gallons'}"
        return out
    return {"quantity_as_written": f"{number(lo)} to {number(hi)} {unit}"}


def when(ms) -> tuple[str | None, str | None]:
    """(ISO in Virginia's time, precision) of a table epoch by the sewage reader's export_time; exactly midnight is a
    date (precision day)."""
    if not isinstance(ms, (int, float)) or isinstance(ms, bool):
        return None, None
    t = SEWAGE.export_time(ms)
    return SEWAGE.iso(t), "day" if (t.hour, t.minute, t.second, t.microsecond) == (0, 0, 0, 0) else "minute"


def county_of(v) -> str | None:
    s = clean(v)
    if not s:
        return None
    return clean(s.split("/", 1)[1]) if "/" in s else s


def record(ir: str, saved: dict, at: str,
           sewer: set | frozenset | None = frozenset()) -> tuple[dict | None, str | None]:
    """(the farm_release record of a saved report, None) or (None, why it is left out). sewer: the sewage reader's
    event ids, or None when its file cannot be used (then a duplicate link saved from an earlier run stands)."""
    row = saved.get("row") or {}
    why = left_out_reason(row)
    if why:
        return None, why
    release, smell = manure_materials(row.get("MATERIALS_INVOLVED"))
    release = release or smell              # an odour or burning report kept for DEQ's waterbody status
    found = finding(row)
    kind = "agency_record" if found else "complaint"
    w = water_answer(row, kind)
    name, name_basis = water_name(row)
    summary = clean(row.get("FOLLOW_UP_SUMMARY_OF_INCIDENT_DETAILS"))
    facility = clean(row.get("ORIGINAL_REPORT_FACILITY_NAME"))
    facility = None if facility and NO_VALUE.match(facility) else facility
    animal, animal_basis = S.animal_of(", ".join(release), None, facility, [summary] if summary else [])
    if animal_basis:
        animal_basis = (animal_basis.replace("the material", "the manure materials (MATERIALS_INVOLVED)", 1)
                        .replace("the incident statement", "DEQ's follow-up summary", 1)
                        .replace("the site's name", "the facility the report names", 1))
    q = quantity(row)
    farm = {"record_kind": kind, "material_as_written": ", ".join(release), "animal": animal,
            "water_reached": w["answer"]}
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w.get("words") and w["answer"] != "not stated":
        farm["water_reached_words"] = w["words"]
    if w.get("drain_words") and w["answer"] != "no":
        farm["drain_entered_words"] = w["drain_words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if facility:
        farm["facility_as_written"] = facility
    types = clean(row.get("INCIDENT_TYPES"))
    if types and FISH_KILL.search(types):
        farm["fish_kill"] = True
    started, sp = when(row.get("INCIDENT_DATE_TIME"))
    reported, rp = when(row.get("RECEIVED_DATE_TIME"))
    closed, _ = when(row.get("CLOSURE_DATE"))
    raw = {"ir_number": ir, "state": "VA", "county": county_of(row.get("FIPS_CITY_COUNTY")),
           "city": clean(row.get("INCIDENT_CITY")), "incident_name": clean(row.get("INCIDENT_NAME")),
           "record_kind_basis": found or "no field of DEQ's records a finding: a report DEQ logged",
           "waterbody_status": clean(row.get("WATERBODY_STATUS")), "water_basis": w["basis"],
           "water_name_basis": name_basis,
           "follow_up_summary": summary,
           "caller_description": clean(row.get("ORIGINAL_REPORT_REPORTED_DESCRIPTION_OF_INCIDENT")),
           "case": {"status": clean(row.get("IR_DESCRIPTION_STATUS")), "closed": closed,
                    "closure_reason": clean(row.get("CLOSURE_REASON")),
                    "closure_comments": clean(row.get("CLOSURE_COMMENTS"))},
           "row": row, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "date_basis": ("INCIDENT_DATE_TIME, the incident time DEQ entered, and RECEIVED_DATE_TIME, when DEQ "
                          "received the report; the closure of the case is not the end of a release"),
           "limits": LIMITS, "first_seen_at": saved.get("first_seen_at"),
           "last_seen_in_source": (saved.get("last_seen_at") or "")[:10] or None,
           "_read_at": saved.get("last_seen_at") or at}
    if started:
        raw["started_basis"] = "incident"         # the source's word for the time used as the start
    else:
        raw["start_note"] = "the table gives no incident time"
    if reported and rp == "day":
        raw["reported_precision"] = "day"
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'DEQ\'s follow-up summary says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if q.get("quantity_as_written"):
        raw["quantity_basis"] = ("LOW_QUANTITY_TO_WATER and HIGH_QUANTITY_TO_WATER with QUANTITY_UNITS, DEQ's low and "
                                 "high estimates of the quantity to water")
    if farm.get("fish_kill"):
        raw["fish_kill_basis"] = f'DEQ\'s incident types (INCIDENT_TYPES): "{types}"'
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    dup = None
    want = f"{SEWAGE.SOURCE_ID}:{ir}"
    if (sewer is None and saved.get("duplicate_of") == want) or (
            sewer is not None and clean(row.get("SEWAGE_RELATED")) == "Y" and want in sewer):
        dup = want
        raw["duplicate_basis"] = ("DEQ marks the report sewage-related; the sewage reader of the same program "
                                  "publishes it under the same report number")
    return event(source_id=SOURCE_ID, source_record_id=ir, event_type="farm_release", status="unknown",
                 waterbody_text=name, lat=None, lon=None, coord_source=None,
                 started_at=started, ended_at=None, time_precision=sp if started else rp, reported_at=reported,
                 published_at=None, source_updated_at=None, fetched_at=saved.get("last_seen_at") or at,
                 material=clean(row.get("MATERIALS_INVOLVED")), volume_gal=q.get("volume_gal"),
                 volume_text=q.get("volume_text"), estimate_flag="estimated" if q else "unknown",
                 authority=AUTHORITY, advice_text=None, source_url=record_url(ir), raw=raw, parse_error=None, farm=farm,
                 duplicate_of=dup), None


def yields_to(rec: dict) -> bool:
    """Whether a farm record yields to this sewage record of the same report: a record read whole
    (SEWAGE.held_for_review false) always; a held record only while it is typed, so it colours, and has not yet marked
    itself the farm record's duplicate (the sewage reader reads the farm file of the run before, so on the run a report
    first appears the held record still stands): then the farm record yields for that run and the held one yields at
    the next. A held record with no type colours nothing, so the farm record stands. One of the two always colours,
    never both."""
    if not SEWAGE.held_for_review(rec):
        return True
    return rec.get("event_type") != "unknown" and not (rec.get("duplicate_of") or "").startswith(f"{SOURCE_ID}:")


def sewage_ids(path: Path) -> set | None:
    """The event ids of the sewage reader's events file that a farm record yields to (yields_to), or None when the
    file is missing, cannot be read or is not an object whose records are a list of objects that each carry an event
    id."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    recs = doc.get("records") if isinstance(doc, dict) else None
    if not isinstance(recs, list) or not all(isinstance(r, dict) and isinstance(r.get("event_id"), str)
                                             and r["event_id"] for r in recs):
        return None
    return {r["event_id"] for r in recs if yields_to(r)}


def records(state: dict, at: str, sewer: set | frozenset | None = frozenset()) -> tuple[list[dict], dict]:
    """(records, left-out counts) of every saved report, newest report first. A duplicate link is saved on the report
    when the sewage file is usable, so a run whose file cannot be used keeps the link last established."""
    out, left = [], {}
    for ir, saved in sorted((state.get("reports") or {}).items()):
        r, why = record(ir, saved, at, sewer)
        if sewer is not None:
            if r is not None and r["duplicate_of"]:
                saved["duplicate_of"] = r["duplicate_of"]
            else:
                saved.pop("duplicate_of", None)
        if r is None:
            left[why] = left.get(why, 0) + 1
            continue
        out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items()))


def closure_counts(state: dict) -> tuple[dict, list]:
    """({closure reason: reports}, the reasons in neither list) of the saved reports."""
    n, unknown = {}, set()
    for r in (state.get("reports") or {}).values():
        reason = clean((r.get("row") or {}).get("CLOSURE_REASON")) or "(none)"
        n[reason] = n.get(reason, 0) + 1
        k = key(reason)
        if reason != "(none)" and k not in FINDING_CLOSURES and k not in NOT_FINDING_CLOSURES \
                and not finding_words(reason):
            unknown.add(reason)
    return dict(sorted(n.items())), sorted(unknown)


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    sewage_path = Path(_arg(argv, "--sewage-events") or EVENTS_DIR / f"{SEWAGE.SOURCE_ID}.json")
    saved_file = _arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    counter, errors, note, read = Requests(MAX_REQUESTS), [], "failed", None
    try:
        read = saved_answer(saved_file) if saved_file else read_table(counter, get)
        fold(state, read, at)
        note = f"read: {read['count']} reports"
    except (requests.RequestException, ValueError, OSError) as e:
        read = None
        errors.append(f"table: {error_text(e)}")
        state.setdefault("table", {})["last_failure"] = {"at": at, "reason": error_text(e)}
    if read and not saved_file:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "count": read["count"],
                                                             "rows": read["rows"]}))
    sewer = sewage_ids(sewage_path)
    if sewer is None:
        errors.append(SEWAGE_UNUSABLE)
    recs, left = records(state, at, sewer)
    write_json(state_path, state)
    reasons, unknown = closure_counts(state)
    kinds = [r["farm"]["record_kind"] for r in recs]
    meta = {"registry_ids": [SOURCE_ID], "layer": LAYER, "where": WHERE, "attribution": SEWAGE.ATTRIBUTION,
            "limits": LIMITS, "requests": counter.made, "request_budget": MAX_REQUESTS,
            "table": {"note": note, **(state.get("table") or {})},
            "reports_saved": len(state.get("reports") or {}), "records": len(recs),
            "agency_records": kinds.count("agency_record"), "complaints": kinds.count("complaint"),
            "left_out": left, "closure_reasons": reasons, "closure_reasons_not_known": unknown,
            "duplicates_of_sewage_records": sum(1 for r in recs if r.get("duplicate_of")),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "time_reading": "the table's clock less five hours, read as Virginia's (America/New_York)",
            "errors": errors[:10], "cadence": "each run: the count and the rows (2 requests)"}
    if not state.get("reports"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no table read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: table {note}; {len(recs)} records ({kinds.count('complaint')} complaints), "
          f"{sum(left.values())} reports left out; {counter.made} requests")
    return 0 if state.get("reports") else 1


if __name__ == "__main__":
    sys.exit(main())
