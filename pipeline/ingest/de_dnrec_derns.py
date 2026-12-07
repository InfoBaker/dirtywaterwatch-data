"""Delaware DNREC's Environmental Release Notification System (DERNS): the sewage and sanitary-wastewater releases of
its public Recent Releases list, as dated sewage reports -> data/build/events/de-dnrec-derns-recent-releases.json

Source
  https://derns.dnrec.delaware.gov/Pub/RecentReleases.aspx (registry de-dnrec-derns-recent-releases): an ASP.NET page
  with no login listing every environmental release reported to DNREC under 7 Del. C. 6028, ten rows a page, newest
  first (columns Notification Issued, Release ID, Location, Substance Released, Extremely Hazardous, Release Time,
  Facility, Status), a search by facility, substance, city or zip (a substring match, paged by postback), and a
  detail page per release reached by an ordinary GET (Pub/ReleaseDetail.aspx?ReleaseID=2026-2671: the query key
  differs from the displayed release number 17751; both are kept and the detail address is the one the list links,
  never built from the number). 7,480 releases of every substance listed on 2026-11-14, from 2002.
  The law: anyone causing an environmental release, which for sewage means 10,000 gallons or more (7 Del. C.
  6002(20)), reports it to DNREC as soon as known, and DNREC posts it on its website no later than one business day
  after the report (6028(a)); discharges in compliance with a permit are exempt, so Wilmington's permitted combined
  sewer overflows are not in it. Smaller sewage releases are posted when they are reported, which the law does not
  require: the list is not every spill.

Which rows are read (rules only; no model)
  - The list holds every substance (fuel oil at homes, gasoline, chemicals). Only rows whose Substance Released names
    sewage or sanitary wastewater (CANDIDATE) are kept at all; every other row is counted and dropped before anything
    is saved.
  - SEWAGE: the substance names sewage, sewer, septic, sanitary waste, grey or gray water, or a plant's mixed liquor:
    a sewage report.
  - WASTEWATER ("WASTEWATER", "WASTE WATER") is DNREC's word for municipal and industrial wastewater alike. It is a
    sewage report when the substance says untreated, raw or partially treated, or when the facility, location or the
    release's own text names a sewer system (a pump or lift station, a manhole, a sewer or force main, a wastewater or
    sewage treatment plant, a county, city or town public works, NOT_INDUSTRIAL aside). It is dropped as industrial
    (reason industrial) when the substance or facility names a process, a poultry or food plant, a chemical or brine
    (INDUSTRIAL), and as unattributed (reason wastewater_unattributed) when nothing ties it to a sewer system: kept in
    meta, never shown. Treated effluent (reason treated_effluent) and grease-trap or oily waste are not sewage reports.
  - meta.counts gives the kept and dropped rows by reason.

Record rules
  - Key: the detail page's query key (2026-2671); raw.release_number is the displayed number (17751).
  - Type: plant_bypass when the facility or location is a treatment plant (TREATMENT_PLANT), cso when the text says
    combined sewer, else sso. raw._type_basis says which.
  - Times, all America/New_York (raw.time_zone): started_at is the Release Date/Time (minute precision; a time of
    exactly midnight is read as the day only, precision day); reported_at the detail's Report Date/Time (when DNREC
    received the report); published_at stays null (DERNS shows no posting time; the law's one business day is the
    latest it may be posted). No end: Release Duration ("Continuous", "2 hours", "Unknown") and DERNS's Status
    ("Final": DNREC's processing state, never an end) are kept in raw only; an end is never derived from them. With no
    end the status build gives the site's caution from the release time, then "end not confirmed".
  - Water: the detail's Released To boxes (Ground, Water, Air) are kept as raw.released_to. A water named in the
    release's own text or location ("into the Christina River", "Calf Run") is waterbody_text (WATER_NAME, never a
    road such as "Creek Road"). When the form marks the release to ground or air only and the text names no water,
    raw.reached_water is false with the reason (kept, listed, placed on no water); a water the text names while the
    form says ground only is placed by the text (raw.reached_water "text": the site's caution only, err on safety).
    No point: DERNS gives none, and a street is never geocoded.
  - County: from the location's ZIP code or town (DE_ZIPS, DE_TOWNS), else null; raw.county is used by the name
    placement and the state page's list.
  - Operator: the facility's or location's words matched against the operators of the registry (OPERATORS); "SPILL
    LOCATION", "ROADWAY" and the like name no operator. A release at a private home (RESIDENCE) names none and keeps
    only its county and town (raw.private_source).
  - Volume: Estimated Quantity when it gives gallons (volume_gal, estimate_flag estimated); a figure in the text when
    the field is empty is kept as volume_text, not as a measurement.
  - advice_text: DNREC's "Precautions" field when it gives one; "None" is not advice.

Lifecycle
  - Each run reads the first PAGES pages of the unfiltered list (the newest releases of every substance) and, when no
    state is kept or with --backfill, every page of each substance search (SEARCH_TERMS). Candidate rows are kept in
    data/build/de-dnrec-derns-state.json (safe fields only) and carried, so a release that leaves the first pages is
    never dropped. Details are read for at most DETAILS_PER_RUN releases a run, newest first, and read again while a
    release is under RECHECK_DAYS old; a changed detail is kept with its earlier version's hash (raw._revisions). A
    detail an older reader saved is read once more (DETAIL_FORMAT, below).
  - A Recent Releases page that cannot be read is ok=False: the previous records stay and nothing is dropped. Every
    requested page of the list must carry rows: an error or consent page in its place fails the run. A substance
    search whose result page is not DERNS's search page (an error or refusal page) is a failed read, never "no
    results": the backfill is not marked done, the terms not read are asked again on the next run, and the run is
    ok=False while it is open (verify P2-1).
  - A detail page that cannot be read does not hold the feed: the readable releases are kept and updated, the
    unreadable one is listed in meta.unread with its reason and last try and asked again on the next run (after
    MAX_DETAIL_FAILURES reads, once every RETRY_HOURS, never given up), and no record is lifted or removed because
    of it (a release whose detail was read before keeps that detail). A run in which a detail page failed, or while a
    failed page is still unread (its retry back-off included), is ok=False and names it, with the records still
    written and updated (the pattern of Baton Rouge's quarterly reports; verify2 P2-4).
  - raw._placement "named_water_only": a release is never geolocated from its street, plant or pump station
    (build/provisional_outfalls.py); only a water its notes name places it.

Public text (decision 57): every field of the detail page is read and kept as DNREC gives it, the Location, the
Facility, the Facility Address and the release's text with their house numbers and names, Health Risks and Medical
Attention. The release's Contact Name, Contact Phone and Contact Email (the reporting party's) are kept in raw and the
downloads and declared under raw_fields.reporter_contact in the source record, so the report page's Record details leave
them out (decision 63). A release at a private home names no operator and no outfall (raw.private_source). A detail
saved by a reader before DETAIL_FORMAT 2 (before 2026-11-25 it lost house numbers and names: "[house number removed]
FRONT ST") is read once more, within DETAILS_PER_RUN after the releases due anyway, the ones carrying a removal marker
first. That re-read compares the page with the saved detail field by field: a field DNREC changed is a revision
(raw._revisions with the fields), a field that fills a removal marker with text of the shape it hid is not. One that
fails keeps the saved detail, is asked again after RETRY_HOURS (on the 14-day recheck too) and does not make the run
unhealthy. Requested removals are applied at export only.

Cadence: hourly (the list is posted within a business day). Run from pipeline/:
  python -m ingest.de_dnrec_derns [--backfill] [--file saved.json] [--pages N]
"""
from __future__ import annotations

import argparse
import hashlib
import html as htmllib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

import common
from common import (BUILD_DIR, HEADERS, event, now_iso, read_json, save_raw, scrub_text, strip_house_numbers,
                    write_events, write_json)
from common import error_detail, error_text

SOURCE_ID = "de-dnrec-derns-recent-releases"
LIST_URL = "https://derns.dnrec.delaware.gov/Pub/RecentReleases.aspx"
DETAIL_URL = "https://derns.dnrec.delaware.gov/Pub/ReleaseDetail.aspx?ReleaseID={}"
TZ = ZoneInfo("America/New_York")
STATE_PATH = BUILD_DIR / "de-dnrec-derns-state.json"
SAFE_FORMAT = "dww-de-derns-safe/2"
# the reader of a release's saved detail (state rows[key].detail_format): a detail read by an older one is read once
# more (due_for_detail, after the releases due anyway, within DETAILS_PER_RUN). 2: decision 57 (2026-11-25), every field
# of the page as DNREC gives it; a detail saved before then lost house numbers ("[house number removed] FRONT ST") and
# names, and lacked the facility address, contact, health risks and medical attention
DETAIL_FORMAT = 2
AUTHORITY = "Delaware DNREC, Environmental Release Notification System"
TIMEOUT = (60, 300)
PAUSE_S = 1.5
PAGES = 3
DETAILS_PER_RUN = 40
RECHECK_DAYS = 14
MAX_DETAIL_FAILURES = 3   # a detail page that failed this many reads is then retried once every RETRY_HOURS
RETRY_HOURS = 24
P = "ctl00$ctl00$ContentPlaceHolderBody$ContentPlaceHolder1$ucReleaseSearch$"
SEARCH_TERMS = ["SEWAGE", "SEWER", "SANITARY", "SEPTIC", "WASTEWATER", "WASTE WATER", "GREY WATER", "GRAY WATER",
                "EFFLUENT", "MIXED LIQUOR"]

# a substance worth keeping at all (everything else is dropped before anything is saved)
CANDIDATE = re.compile(r"sewage|sewer|sanitary|septic|waste\s*-?\s*water|gr[ae]y\s*water|effluent|mixed\s+liquor|MLSS",
                       re.I)
SEWAGE = re.compile(r"(?<!non-)(?<!non )\b(?:sewage|sewer|sanitary|septic|gr[ae]y\s*water|mixed\s+liquor|MLSS)\b", re.I)
WASTEWATER = re.compile(r"waste\s*-?\s*water", re.I)
UNTREATED = re.compile(r"\b(?:un-?\s*treated|raw|partially\s+treated|partly\s+treated)\b", re.I)
TREATED_EFFLUENT = re.compile(r"\b(?:treated|final|chlorinated|unchlorinated|dechlorinated)\s+(?:effluent|waste\s*water)\b|"
                              r"^\W*effluent\W*$|but\s+unchlorinated", re.I)
INDUSTRIAL = re.compile(r"\b(?:process|poultry|chicken|turkey|cheese|dairy|brine|salt|vinyl|polyvinyl|chloride|leachate|"
                        r"refinery|petroleum|oil|grease\s+trap|grease|hazardous|chemical|brewery|cannery|food|DAF|"
                        r"cooling|boiler|scrubber|landfill|plating|acid|caustic|perdue|mountaire|allen\s+harim|"
                        r"formosa|croda|dupont|chemours|valero|pbf|evraz|amtrak|n\.o\.s)\b", re.I)
SEWER_SYSTEM = re.compile(r"\b(?:pump(?:ing)?\s*station|lift\s*station|PS\s*#?\d|manhole|man\s*hole|sewer|sewage|force\s*main|"
                          r"sanitary|wastewater\s+(?:treatment|facility|plant|division)|waste\s+water\s+(?:treatment|"
                          r"facility|plant)|treatment\s+(?:plant|facility|works)|WWTP|WWTF|STP|water\s+reclamation|"
                          r"public\s+works|special\s+services|county|city\s+of|town\s+of|utilities|artesian|tidewater|"
                          r"collection\s+system|cleanout|clean-out|lateral)\b", re.I)
TREATMENT_PLANT = re.compile(r"\b(?:treatment\s+(?:plant|facility|works)|WWTP|WWTF|water\s+reclamation|regional\s+"
                             r"(?:wastewater|resource)|resource\s+recovery|sewage\s+treatment)\b", re.I)
CSO_WORDS = re.compile(r"\bcombined\s+sewer\b|\bCSO\b", re.I)
RESIDENCE = re.compile(r"\b(?:residen(?:ce|tial)|home\s*owner|homeowner|private\s+(?:home|property|residence|septic)|"
                       r"(?:his|her|their|the)\s+(?:home|house|yard|basement)|in\s+(?:the\s+)?basement|"
                       r"septic\s+(?:tank|system)\s+(?:at|of|behind)|trailer|mobile\s+home)\b", re.I)
NO_OPERATOR = re.compile(r"^\W*(?:spill\s+location|discharge\s+location|roadway|roaway|road\s*way|parking\s+(?:lot|area)|"
                         r"n/?a|unknown|wooded\s+area|storm\s+drain|sewage\s+(?:spill|overflow|discharge)|"
                         r"release\s+location|location|residence|private\s+residence)\W*$", re.I)
_WATER_WORD = r"(?:River|Creek|Run|Branch|Pond|Lake|Bay|Canal|Ditch|Gut|Prong|Marsh|Inlet|Tax\s+Ditch|Millpond|Mill\s+Pond)"
_NOT_ROAD = (r"(?![ \t]+(?:Rd|Road|Dr|Drive|Ln|Lane|Blvd|Boulevard|Ave|Avenue|St|Street|Pike|Way|Ct|Court|Cir|Circle|"
             r"Pkwy|Parkway|Hwy|Highway|Plaza|Apartments?|Apts|Village|Estates|Farms?|Park|Pump|Lift|PS|Station|"
             r"Interceptor|Sewer|Elementary|School|Shopping|Center|Golf|Crossing|Commons|Development)\b)")
_NOT_NAME_WORD = (r"(?!(?:and|or|the|into|in|to|from|near|nearby|of|at|on|by|onto|a|an|road|rd|street|drive|dr|lane|"
                  r"ln|avenue|ave|blvd|pike|way|court|ct|highway|hwy|route|rt|DE|Delaware|then|which|that|entered|"
                  r"reached|flowed|discharged|released|spilled|went|ran|traveled|travelled)\b)")
WATER_NAME = re.compile(rf"\b((?:{_NOT_NAME_WORD}(?:[A-Z][A-Za-z'’.]+|St\.?)[ \t]+){{1,3}}{_WATER_WORD})\b{_NOT_ROAD}",
                        re.I)
NOT_A_WATER = re.compile(r"^(?:the|a|an|into|to|from|near|nearby|of|and|in|at|on|storm|unnamed|small|local|tidal|"
                         r"drainage|retention|detention|stormwater|storm\s+water|farm|irrigation|fire|fish|sediment|"
                         r"holding|lagoon|sludge|equalization|aeration|include|includes|including|adjacent|adajcent|"
                         r"reaching|reached|reach|did|enter|entering|entered|is|was|discharge|wastewater|sewage|station|"
                         r"no|named|community's|water|artesian|existing|nearest|towards?|camden|possibly|then|"
                         r"flowing|flowed|went|caused|bridge|over|private|dupont\w*|wilmington|newark|dover)\b", re.I)
NO_WATER_FORM = "DNREC's release form marks the release to {} only, and the release's text names no water"

# the ZIP codes of Kent County (the rest of 199xx is Sussex; 197xx and 198xx are New Castle); 19963 (Milford) and
# 19977 (Smyrna) straddle a county line and give no county (US Census ZIP code tabulation areas)
KENT_ZIPS = {"19901", "19902", "19903", "19904", "19905", "19906", "19934", "19936", "19938", "19943", "19946",
             "19952", "19953", "19954", "19955", "19961", "19962", "19964", "19979", "19980"}
SPLIT_ZIPS = {"19963", "19977"}
DE_TOWNS = {
    "New Castle": ["wilmington", "newark", "new castle", "middletown", "bear", "glasgow", "claymont", "hockessin",
                   "townsend", "odessa", "delaware city", "elsmere", "newport", "pike creek", "edgemoor", "kirkwood",
                   "st. georges", "saint georges", "port penn", "talleyville", "greenville", "yorklyn", "montchanin",
                   "rockland", "christiana", "ardentown", "arden", "bellefonte", "minquadale", "brookside", "stanton",
                   "marshallton", "north star", "chapel hill", "boothwyn"],
    "Kent": ["dover", "smyrna", "camden", "wyoming", "clayton", "hartly", "marydel", "cheswold", "kenton", "leipsic",
             "little creek", "magnolia", "felton", "frederica", "harrington", "houston", "viola", "woodside",
             "bowers", "bowers beach", "rising sun", "kitts hummock", "farmington", "dover air force base"],
    "Sussex": ["georgetown", "lewes", "rehoboth", "rehoboth beach", "dewey beach", "milton", "millsboro", "seaford",
               "laurel", "delmar", "selbyville", "frankford", "dagsboro", "millville", "ocean view", "bethany beach",
               "south bethany", "fenwick island", "bridgeville", "greenwood", "ellendale", "lincoln", "harbeson",
               "nassau", "long neck", "angola", "bethel", "blades", "gumboro", "slaughter beach", "broadkill beach",
               "primehook", "prime hook", "oak orchard", "lewis", "selbyvile"],
}
_TOWN_COUNTY = {t: c for c, ts in DE_TOWNS.items() for t in ts}
_TOWN_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(t) for t in _TOWN_COUNTY), key=len, reverse=True)) + r")\b", re.I)

# operator rows of data/dischargers.json (scripts/add_de_operators.py): (rule on the facility or location words, id)
OPERATORS = [
    (r"new\s+castle\s+county|\bNCC\b|special\s+services", "de-new-castle-county"),
    (r"kent\s+county", "de-kent-county"),
    (r"sussex\s+county", "de-sussex-county"),
    (r"city\s+of\s+wilmington|wilmington\s+(?:sewage|waste\s*water|wwtp|regional|treatment)|"
     r"wilmington\s+(?:dept|department)\s+of\s+public\s+works", "de-de0020320"),
    (r"city\s+of\s+dover|dover\s+public\s+works", "de-city-of-dover"),
    (r"millsboro", "de-millsboro"),
    (r"city\s+of\s+newark|newark\s+public\s+works", "de-city-of-newark"),
    (r"town\s+of\s+middletown|middletown\s+(?:public\s+works|waste\s*water|wwtp|sewer)", "de-town-of-middletown"),
    (r"town\s+of\s+laurel|laurel\s+(?:waste\s*water|wwtp|sewer|treatment)", "de-de0020125"),
    (r"(?:city\s+of\s+)?seaford\s+(?:waste\s*water|wwtp|sewer|treatment)|city\s+of\s+seaford", "de-de0020265"),
    (r"howard\s+(?:h\.?\s+)?seymour|lewes\s+(?:waste\s*water|wwtp|treatment|board)|lewis\s+waste", "de-de0021512"),
    (r"rehoboth\s+(?:beach\s+)?(?:waste\s*water|wwtp|treatment)|city\s+of\s+rehoboth", "de-de0020028"),
    (r"selbyville", "de-de0020010"),
    (r"south\s+coastal", "de-de0050008"),
    (r"town\s+of\s+milton|milton\s+(?:waste\s*water|wwtp)", "de-de0021491"),
    (r"town\s+of\s+smyrna|smyrna\s+(?:waste\s*water|public\s+works)", "de-town-of-smyrna"),
    (r"artesian", "de-artesian-wastewater"),
    (r"tidewater\s+(?:utilities|environmental)", "de-tidewater-environmental"),
]
_OPERATOR_RES = [(re.compile(p, re.I), i) for p, i in OPERATORS]


# ---------------------------------------------------------------- page parsing

def _text(s: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def hidden_fields(page: str) -> dict:
    return {m.group(1): htmllib.unescape(m.group(2))
            for m in re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', page)}


def list_rows(page: str) -> list[dict]:
    """The grid's rows: {key, notify, release_number, location, substance, extremely_hazardous, release_time,
    facility, status} as the page shows them (the caller keeps only the candidates, as DNREC gives them)."""
    out = []
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        link = re.search(r"ReleaseDetail\.aspx\?ReleaseID=([0-9A-Za-z-]+)", r)
        if not link:
            continue
        cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
        if len(cells) < 9:
            continue
        out.append({"key": link.group(1), "notify": cells[1], "release_number": cells[2], "location": cells[3],
                    "substance": cells[4], "extremely_hazardous": cells[5], "release_time": cells[6],
                    "facility": cells[7], "status": cells[8]})
    return out


def is_search_page(page: str) -> bool:
    """A page that is DERNS's own release search (its form state and its release grid), so an empty grid on it is a
    real zero-result answer; an error or refusal page lacks them."""
    return bool(re.search(r'id="__VIEWSTATE"', page) and re.search(r"ucReleaseSearch", page)
                and re.search(r"grvReleases", page))


def page_count(page: str) -> int:
    sel = re.search(r'<select[^>]*ddlPageSelector[^>]*>(.*?)</select>', page, re.S)
    return len(re.findall(r"<option", sel.group(1))) if sel else 1


DETAIL_SPANS = {"release_time": "lblReleaseDateTime", "report_time": "lblReportDateTime",
                "location": "lblReleaseLocation", "facility": "lblFacIDName", "substance": "lblSubstanceReleased",
                "duration": "lblReleaseDuration", "quantity": "lblEstQuantity", "text": "lblComments",
                "precautions": "lblPrecautions", "notify_public": "lblNotifyPublic", "status": "lblStatusDesc",
                "extremely_hazardous": "lblExtremelyHazardous", "facility_address": "lblFacAddress",
                "health_risks": "lblHealthRisks", "medical_attention": "lblMedicalAttention",
                "contact_name": "lblContactName", "contact_phone": "lblContactPhone",
                "contact_email": "lblContactEmail"}
# the release's contact (the reporting party's): kept in raw and the downloads, and declared in the source record's
# raw_fields.reporter_contact, so the report page's Record details leave it out (decision 63)
CONTACT_FIELDS = ("contact_name", "contact_phone", "contact_email")
DETAIL_RAW = ("facility_address", "health_risks", "medical_attention", *CONTACT_FIELDS)


def parse_detail(page: str) -> dict | None:
    """The safe fields of a detail page (DETAIL_SPANS) and the Released To boxes that are ticked; None when the page
    is not a release detail."""
    if "lblReleaseDateTime" not in page:
        return None
    d = {}
    for k, span in DETAIL_SPANS.items():
        m = re.search(rf'id="[^"]*_{span}"[^>]*>(.*?)</span>', page, re.S)
        d[k] = _text(m.group(1)) if m else None
    boxes = re.search(r'id="[^"]*cblReleasedTo"(.*?)</table>|id="[^"]*cblReleasedTo"(.*?)</td>', page, re.S)
    ticked = []
    if boxes:
        seg = boxes.group(1) or boxes.group(2) or ""
        for m in re.finditer(r'<input[^>]*id="([^"]*cblReleasedTo_\d+)"([^>]*)/?>\s*<label[^>]*>(.*?)</label>', seg, re.S):
            if "checked" in m.group(2):
                ticked.append(_text(m.group(3)))
    d["released_to"] = ticked
    fac = d.pop("facility") or ""
    m = re.match(r"(\d+)\s+(.*)", fac)
    d["facility_id"], d["facility"] = (m.group(1), m.group(2)) if m else (None, fac)
    return d


# ---------------------------------------------------------------- privacy

# a person named after a verb of contact or an honorific in DNREC's notes ("Call Pat Example at ...", "spoke with
# Ms. Example"): the name is cut (the blocklist and the export's redactor run again on every record)
_HON = r"(?:Mr|Mrs|Ms|Miss|Dr)\.?"
NAMED_PERSON = re.compile(rf"\b((?:[Cc]all(?:ed)?|[Cc]ontact(?:ed)?|[Ss]poke\s+(?:with|to)|[Tt]alked\s+(?:with|to)|"
                          rf"[Rr]eported\s+by|[Cc]aller|[Pp]er|[Ii]nspector|[Oo]fficer|[Oo]wner|[Rr]esident|[Hh]omeowner)"
                          rf"[:,]?\s+)(?:{_HON}\s+)?[A-Z][a-z]+(?:\s+[A-Z]\.)?(?:\s+[A-Z][a-z'-]+)?|\b{_HON}\s+[A-Z][a-z'-]+")
NOT_A_NAME = re.compile(r"^(?:the|a|an|DNREC|New|Kent|Sussex|City|Town|County|Public|Works|Special|Delaware|Artesian|"
                        r"Tidewater|DelDOT|Dover|Newark|Wilmington)\b", re.I)


def _cut_name(m: re.Match) -> str:
    lead = m.group(1) or ""
    rest = m.group(0)[len(lead):]
    return m.group(0) if (lead and NOT_A_NAME.match(rest)) else lead + "[name removed]"


def scrub(v: str | None) -> str | None:
    """Preserve the source public record (decision 57)."""
    return v


def scrub_facility(v: str | None) -> str | None:
    if not v:
        return v
    from common import scrub_discharger
    return scrub_discharger({"discharger_name": scrub(v)})["discharger_name"]


def safe_list_row(r: dict) -> dict:
    return {"key": r["key"], "release_number": r["release_number"], "notify": r["notify"],
            "location": scrub(r["location"]), "substance": (r["substance"] or "")[:160],
            "extremely_hazardous": r["extremely_hazardous"], "release_time": r["release_time"],
            "facility": scrub_facility(r["facility"]), "status": r["status"]}


def safe_detail(d: dict) -> dict:
    out = dict(d)
    for k in ("location", "text", "precautions"):
        out[k] = scrub(d.get(k))
    out["facility"] = scrub_facility(d.get("facility"))
    out["substance"] = (d.get("substance") or "")[:160]
    return out


# ---------------------------------------------------------------- fetching

class Client:
    def __init__(self, session=None, pause=PAUSE_S):
        self.s = session or requests.Session()
        self.s.headers.update(HEADERS)
        self.pause = pause

    def get(self, url):
        time.sleep(self.pause)
        r = self.s.get(url, timeout=TIMEOUT)
        r.raise_for_status()
        return r.text

    def post(self, data):
        time.sleep(self.pause)
        r = self.s.post(LIST_URL, data=data, timeout=TIMEOUT)
        r.raise_for_status()
        return r.text

    def recent(self, pages: int) -> list[dict]:
        page = self.get(LIST_URL)
        rows = list_rows(page)
        if not rows:
            raise RuntimeError("the Recent Releases list showed no rows")
        for i in range(1, min(pages, page_count(page))):
            page = self.post(self._next(page, None))
            got = list_rows(page)
            if not got:          # an error or consent page in place of a requested page is never accepted
                raise RuntimeError(f"Recent Releases page {i + 1}: no release rows on the page")
            rows += got
        return rows

    def search(self, term: str) -> list[dict]:
        page = self.get(LIST_URL)
        d = hidden_fields(page)
        d.update({P + "rblSearchField": "SubstanceReleased", P + "txtSearchValue": term, P + "btnSearch": "Search",
                  P + "txtSortExpression": "", P + "txtSortDirection": ""})
        page = self.post(d)
        n = page_count(page)
        rows = list_rows(page)
        if not rows and not is_search_page(page):
            # an error, refusal or consent page in place of the results is a failed read, never "no results"
            raise RuntimeError(f"search {term!r}: the result page is not DERNS's search page")
        for _ in range(1, n):
            page = self.post(self._next(page, term))
            got = list_rows(page)
            if not got:
                raise RuntimeError(f"search {term!r}: an empty page before the last")
            rows += got
        return rows

    @staticmethod
    def _next(page: str, term: str | None) -> dict:
        d = hidden_fields(page)
        if term is not None:
            d.update({P + "rblSearchField": "SubstanceReleased", P + "txtSearchValue": term})
        d.update({P + "txtSortExpression": "", P + "txtSortDirection": ""})
        btn = re.search(r'name="([^"]*btnNext)"', page)
        if not btn:
            raise RuntimeError("no Next button on the list page")
        d[btn.group(1)] = "   Next    "
        sel = re.search(r'name="([^"]*ddlPageSelector)"', page)
        cur = re.search(r'<option selected="selected" value="(\d+)"', page)
        if sel and cur:
            d[sel.group(1)] = cur.group(1)
        return d

    def detail(self, key: str) -> dict | None:
        return parse_detail(self.get(DETAIL_URL.format(key)))


# ---------------------------------------------------------------- classification

def classify(row: dict, detail: dict | None) -> tuple[str, str]:
    """(kind, basis): kind sewage | industrial | treated_effluent | wastewater_unattributed | pending (a wastewater row
    whose detail is not read yet and whose list fields do not decide it) | not_candidate."""
    sub = (detail or {}).get("substance") or row.get("substance") or ""
    if not CANDIDATE.search(sub):
        return "not_candidate", "the substance names no sewage or wastewater"
    where = " ".join(x or "" for x in (row.get("facility"), row.get("location"), (detail or {}).get("facility"),
                                       (detail or {}).get("location")))
    text = (detail or {}).get("text") or ""
    if TREATED_EFFLUENT.search(sub) and not UNTREATED.search(sub):
        return "treated_effluent", f"the substance is treated effluent ('{sub[:60]}')"
    if SEWAGE.search(sub) and not INDUSTRIAL.search(sub):
        return "sewage", f"the substance names sewage ('{sub[:60]}')"
    if INDUSTRIAL.search(sub) or (INDUSTRIAL.search(where) and not SEWAGE.search(sub)):
        return "industrial", f"industrial or commercial wastewater ('{sub[:60]}')"
    if SEWAGE.search(sub):
        return "sewage", f"the substance names sewage ('{sub[:60]}')"
    if WASTEWATER.search(sub) or re.search(r"effluent", sub, re.I):
        if UNTREATED.search(sub):
            return "sewage", f"untreated or partially treated wastewater ('{sub[:60]}')"
        m = SEWER_SYSTEM.search(where) or SEWER_SYSTEM.search(text)
        if m:
            return "sewage", f"wastewater from a sewer system ('{m.group(0)}' in the facility, location or text)"
        if detail is None:
            return "pending", "wastewater; the release's detail is not read yet"
        return "wastewater_unattributed", "wastewater that nothing ties to a sewer system"
    return "wastewater_unattributed", "no rule decides it"


def county_of(*texts: str | None) -> str | None:
    t = " ".join(x for x in texts if x)
    for z in re.findall(r"\b(19[7-9]\d\d)\b", t):
        if z in SPLIT_ZIPS:
            continue
        if z.startswith(("197", "198")):
            return "New Castle"
        return "Kent" if z in KENT_ZIPS else "Sussex"
    m = _TOWN_RE.search(t)
    return _TOWN_COUNTY[m.group(1).lower()] if m else None


def town_of(*texts: str | None) -> str | None:
    m = _TOWN_RE.search(" ".join(x for x in texts if x))
    return m.group(1).title() if m else None


def waters_named(*texts: str | None) -> list[str]:
    out = []
    for t in texts:
        for m in WATER_NAME.finditer(t or ""):
            name = re.sub(r"\s+", " ", m.group(1)).strip()
            words = name.split(" ")
            while words and NOT_A_WATER.match(words[0]):
                words = words[1:]
            if len(words) < 2:
                continue
            name = " ".join(w if w.isupper() is False else w.title() for w in words)
            name = " ".join(w[:1].upper() + w[1:] for w in name.split(" "))
            name = re.sub(r"^St\.?\s", "St. ", name)
            if name.lower() not in {o.lower() for o in out}:
                out.append(name)
    return out


def operator_of(*texts: str | None) -> str | None:
    t = " ".join(x for x in texts if x)
    for rx, did in _OPERATOR_RES:
        if rx.search(t):
            return did
    return None


def parse_time(s: str | None) -> tuple[str | None, str | None]:
    """(ISO time in America/New_York, precision) of a DERNS time ('10/23/2026 8:00:00 AM')."""
    if not s:
        return None, None
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%m/%d/%Y"):
        try:
            dt = datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
        if fmt == "%m/%d/%Y" or (dt.hour, dt.minute, dt.second) == (0, 0, 0):
            return dt.date().isoformat(), "day"
        return dt.replace(tzinfo=TZ).isoformat(), "minute"
    return None, None


_NUM = r"(?<![\d,.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_GAL = r"(\s*\+)?\s*(?:gal\b|gallons?\b|gals?\b)"
GALLONS = re.compile(_NUM + _GAL, re.I)
# "1,000-2,000 gallons", "1,000 to 2,000 gallons": a range, never one figure
GALLON_RANGE = re.compile(_NUM + r"\s*(?:gal\w*\s*)?(?:-|–|—|to)\s*" + _NUM + _GAL, re.I)
# "Less Than 1,000 gallons", "> 500 gal": a bound, never a measured figure
# "< 1,000", "<= 1,000", "> 1,000", ">= 1,000" (and the one-character signs): symbolic bounds, verify P2-4
BOUND_WORDS = re.compile(r"(?:\b(?:(less|fewer)\s+than|under|below|up\s+to|(greater|more)\s+than|over|in\s+excess\s+of|"
                         r"at\s+least)|<=?|>=?|\u2264|\u2265)\s*$", re.I)
# "50 gallons per minute": a rate, never a volume
RATE = re.compile(_GAL + r"\s*(?:per|/|a|an)\s*(?:min|minute|hour|hr|day|second|sec)\b", re.I)


def _n(s: str) -> float:
    return float(s.replace(",", ""))


def volume_parts(q: str) -> tuple[float | None, dict | None]:
    """(gallons, bounds) of a DERNS quantity: one complete figure (commas and decimals kept whole) is gallons; a range,
    a "less than" / "greater than" figure or a rate is no figure but structured bounds (re-review P2-4)."""
    m = GALLON_RANGE.search(q)
    if m:
        lo, hi = sorted((_n(m.group(1)), _n(m.group(2))))
        return None, {"kind": "range", "min_gal": lo, "max_gal": hi}
    m = GALLONS.search(q)
    if not m:
        return None, None
    if RATE.search(q[m.start(0):]):
        return None, {"kind": "rate", "text": q[m.start(0):].strip()[:80]}
    if m.group(2):                       # "1,000+ gallons": at least that figure
        return None, {"kind": "lower_bound", "min_gal": _n(m.group(1))}
    b = BOUND_WORDS.search(q[:m.start(0)])
    if b:
        upper = bool(re.search(r"less|fewer|under|below|up\s+to|<|\u2264", b.group(0), re.I))
        return None, {"kind": "upper_bound" if upper else "lower_bound",
                      ("max_gal" if upper else "min_gal"): _n(m.group(1))}
    if len(GALLONS.findall(q)) > 1:
        return None, {"kind": "several_figures"}
    return _n(m.group(1)), None


def volume(detail: dict | None) -> tuple[float | None, str | None, str]:
    q = (detail or {}).get("quantity") or ""
    if GALLONS.search(q):
        gal, _ = volume_parts(q)
        return (gal, q, "estimated") if gal is not None else (None, q, "unknown")
    if q and q.upper() not in ("N/A", "NA", "UNKNOWN", "NONE", ""):
        return None, q, "unknown"
    m = GALLONS.search((detail or {}).get("text") or "")
    if m:
        return None, f"{m.group(0)} (in the release's text)", "unknown"
    return None, None, "unknown"


def volume_bounds(detail: dict | None) -> dict | None:
    """The quantity's structured bounds (raw.volume_bounds) when it is a range, a bound or a rate."""
    q = (detail or {}).get("quantity") or ""
    return volume_parts(q)[1] if GALLONS.search(q) else None


# ---------------------------------------------------------------- records

def build_record(entry: dict, fetched_at: str) -> dict | None:
    row, det = entry["list"], entry.get("detail")
    kind, basis = classify(row, det)
    if kind != "sewage":
        return None
    d = det or {}
    location = d.get("location") or row.get("location")
    facility = d.get("facility") or row.get("facility")
    text = d.get("text")
    started_at, prec = parse_time(d.get("release_time") or row.get("release_time"))
    reported_at, _ = parse_time(d.get("report_time"))
    county = county_of(location, facility)
    town = town_of(location)
    private = bool(RESIDENCE.search(" ".join(x or "" for x in (location, facility, text))))
    did = None if private else operator_of(facility, location, text if not NO_OPERATOR.match(facility or "") else None)
    where = " ".join(x or "" for x in (facility, location))
    if CSO_WORDS.search(where + " " + (text or "")):
        etype, tbasis = "cso", "the release's text says combined sewer"
    elif TREATMENT_PLANT.search(where):
        etype, tbasis = "plant_bypass", "the facility or location is a treatment plant"
    else:
        etype, tbasis = "sso", "a release from the sewer system (DERNS gives no type; the default)"
    names = waters_named(text, location, facility)
    released = d.get("released_to")
    raw = {"state": "DE", "time_zone": "America/New_York", "release_number": row.get("release_number"),
           "_placement": "named_water_only",
           "query_key": entry["key"], "substance": d.get("substance") or row.get("substance"),
           "_class_basis": basis, "_type_basis": tbasis, "derns_status": d.get("status") or row.get("status"),
           "notification_issued": row.get("notify"), "notify_public": d.get("notify_public"),
           "release_duration": d.get("duration"), "released_to": released, "county": county, "town": town,
           "facility_id": d.get("facility_id"), "detail_read": det is not None,
           "first_seen_at": entry.get("first_seen_at"), "_last_seen_in_list": entry.get("last_seen_at"),
           "start_basis": "the Release Date/Time DNREC's form gives (local time)",
           "end_basis": "DERNS gives no end; Release Duration and Status ('Final') are kept as given and never read as an end"}
    if entry.get("revisions"):
        raw["_revisions"] = entry["revisions"]
    if private:
        raw["private_source"] = True
    raw["location_text"] = location
    raw["facility_text"] = facility
    if text:
        raw["release_text"] = text
    for k in DETAIL_RAW:
        if d.get(k):
            raw[k] = d[k]
    if released is not None and released and "Water" not in released and not names:
        raw["reached_water"] = False
        raw["_no_water_reason"] = NO_WATER_FORM.format(" and ".join(x.lower() for x in released))
    elif released is not None and released and "Water" not in released and names:
        raw["reached_water"] = "text"
        raw["_reached_water_basis"] = ("the release's text names this water; DNREC's form marks the release to "
                                       + " and ".join(x.lower() for x in released) + " only")
    elif released and "Water" in released:
        raw["reached_water"] = True
    vol, vtext, flag = volume(det)
    if volume_bounds(det):
        raw["volume_bounds"] = volume_bounds(det)
    precautions = d.get("precautions")
    advice = precautions if precautions and precautions.strip().lower() not in ("none", "n/a", "na", "unknown") else None
    rec = event(source_id=SOURCE_ID, source_record_id=entry["key"], event_type=etype, status="unknown",
                discharger_id=did, waterbody_text="; ".join(names) or None,
                started_at=started_at, time_precision=prec, reported_at=reported_at,
                fetched_at=entry.get("last_seen_at") or fetched_at,
                material="sewage", volume_gal=vol, volume_text=vtext, estimate_flag=flag,
                authority=AUTHORITY, advice_text=advice, source_url=DETAIL_URL.format(entry["key"]),
                outfall_name=None if private else (facility if facility and not NO_OPERATOR.match(facility) else None),
                raw=raw)
    return rec


def merge(state: dict, rows: list[dict], now: str) -> dict:
    """Candidate rows into the state (safe fields only); counts by reason in the returned dict."""
    n = {"rows_read": len(rows), "not_candidate": 0, "candidates": 0}
    seen = set()
    for r in rows:
        if r["key"] in seen:
            continue
        seen.add(r["key"])
        if not CANDIDATE.search(r.get("substance") or ""):
            n["not_candidate"] += 1
            continue
        n["candidates"] += 1
        e = state["rows"].setdefault(r["key"], {"key": r["key"], "first_seen_at": now, "detail": None})
        e["list"] = safe_list_row(r)
        e["last_seen_at"] = now
    return n


def retry_due(e: dict, now_dt: datetime) -> bool:
    """A detail that failed MAX_DETAIL_FAILURES reads is retried once every RETRY_HOURS, never given up."""
    last = e.get("detail_failed_at")
    if not last:
        return True
    return now_dt - datetime.fromisoformat(last.replace("Z", "+00:00")) >= timedelta(hours=RETRY_HOURS)


def unresolved_details(state: dict) -> list[str]:
    """Candidate releases whose detail page has failed and never been read (listed in meta.unread, retried)."""
    return sorted(k for k, e in state.get("rows", {}).items()
                  if e.get("detail") is None and e.get("detail_failures", 0) > 0)


def stale_detail(e: dict) -> bool:
    """A detail saved by a reader older than DETAIL_FORMAT (decision 57): read once more."""
    return e.get("detail") is not None and int(e.get("detail_format") or 1) < DETAIL_FORMAT


def due_for_detail(state: dict, now_dt: datetime, limit: int) -> list[str]:
    """New and failed releases and those under RECHECK_DAYS old, newest first; then, while the limit allows, those
    whose detail an older reader saved (stale_detail), the ones carrying a removal marker first."""
    def started(e):
        t, _ = parse_time(e["list"].get("release_time"))
        return t or ""
    out = []
    for e in sorted(state["rows"].values(), key=started, reverse=True):
        kind, _ = classify(e["list"], e.get("detail"))
        if kind in ("not_candidate", "industrial", "treated_effluent") and e.get("detail") is not None:
            continue
        if e.get("detail") is None:
            if e.get("detail_failures", 0) < MAX_DETAIL_FAILURES or retry_due(e, now_dt):
                out.append(e["key"])
            continue
        t, _ = parse_time(e["list"].get("release_time"))
        try:
            d = datetime.fromisoformat(t)
            d = d if d.tzinfo else d.replace(tzinfo=TZ)
        except (TypeError, ValueError):
            continue
        if now_dt - d < timedelta(days=RECHECK_DAYS) and (e.get("detail_read_at") or "") < (now_dt - timedelta(hours=20)).isoformat():
            # an older reader's detail whose re-read failed keeps its old detail_read_at: its back-off holds here too
            if stale_detail(e) and not retry_due(e, now_dt):
                continue
            out.append(e["key"])
    out = out[:limit]
    stale = [e for e in sorted(state["rows"].values(), key=started, reverse=True)
             if e["key"] not in out and stale_detail(e) and retry_due(e, now_dt)
             and classify(e["list"], e.get("detail"))[0] not in ("not_candidate", "industrial", "treated_effluent")]
    stale.sort(key=lambda e: not common.has_removal_marker(json.dumps([e.get("detail"), e.get("list")])))
    return out + [e["key"] for e in stale[:max(0, limit - len(out))]]


def changed_fields(saved: dict, fresh: dict) -> list[str]:
    """The fields of a detail an older reader saved that DNREC's page now gives otherwise: a field the old reader did
    not read is no change, nor is one whose saved text carries a removal marker that the page's text fills with text of
    the shape that marker's scrub cut (common.saved_with_markers; what the marker hid cannot be compared)."""
    out = []
    for k, old in saved.items():
        new = fresh.get(k)
        if k not in fresh or old == new:
            continue
        if isinstance(old, str) and isinstance(new, str) and (" ".join(old.split()) == " ".join(new.split())
                                                              or common.saved_with_markers(old, new)):
            continue
        out.append(k)
    return sorted(out)


def read_details(client: Client, state: dict, keys: list[str], now: str) -> dict:
    n = {"details_read": 0, "details_changed": 0, "details_failed": 0}
    for k in keys:
        try:
            d = client.detail(k)
        except requests.RequestException as e:
            n["details_failed"] += 1
            state["rows"][k]["detail_failures"] = state["rows"][k].get("detail_failures", 0) + 1
            state["rows"][k]["detail_failed_at"] = now
            state["rows"][k]["detail_error"] = f"{error_text(e)}"[:200]
            n.setdefault("failed_keys", []).append(k)
            print(f"{SOURCE_ID}: detail {k}: {error_detail(e)}", file=sys.stderr)
            continue
        if d is None:
            n["details_failed"] += 1
            e = state["rows"][k]
            e["detail_failures"] = e.get("detail_failures", 0) + 1
            e["detail_failed_at"] = now
            e["detail_error"] = "the page carries no release fields (an error or refusal page)"
            n.setdefault("failed_keys", []).append(k)
            continue
        d = safe_detail(d)
        h = hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]
        e = state["rows"][k]
        if stale_detail(e):
            # an older reader's copy: a field DNREC changed since is a revision; a field that now fills a removal
            # marker the old reader wrote (common.saved_with_markers), or one the old reader did not read, is not
            n["details_read_again"] = n.get("details_read_again", 0) + 1
            changed = changed_fields(e.get("detail") or {}, d)
            if changed:
                e.setdefault("revisions", []).append({"seen_at": now, "previous_hash": e.get("detail_hash"),
                                                      "fields_changed": changed})
                n["details_changed"] += 1
        elif e.get("detail_hash") and e["detail_hash"] != h:
            e.setdefault("revisions", []).append({"seen_at": now, "previous_hash": e["detail_hash"]})
            n["details_changed"] += 1
        e.update(detail=d, detail_hash=h, detail_read_at=now, detail_format=DETAIL_FORMAT)
        e.pop("detail_failed_at", None)
        e.pop("detail_error", None)
        e.pop("detail_failures", None)
        n["details_read"] += 1
    return n


def rescrub(state: dict) -> dict:
    """The saved rows through today's safe_list_row and safe_detail (both keep DNREC's text as given since decision
    57): a detail saved with a removal marker before then keeps it until it is read again (stale_detail)."""
    for e in state.get("rows", {}).values():
        if e.get("list"):
            e["list"] = {**e["list"], "location": scrub(e["list"].get("location")),
                         "facility": scrub_facility(e["list"].get("facility"))}
        if e.get("detail"):
            e["detail"] = safe_detail(e["detail"])
    return state


def build(state: dict, fetched_at: str) -> tuple[list[dict], dict]:
    recs, reasons = [], {}
    for e in state["rows"].values():
        kind, _ = classify(e["list"], e.get("detail"))
        reasons[kind] = reasons.get(kind, 0) + 1
        if kind == "sewage":
            r = build_record(e, fetched_at)
            if r:
                recs.append(r)
    recs.sort(key=lambda r: (r.get("started_at") or "", r["event_id"]), reverse=True)
    return recs, reasons


META = {"credit": "Delaware Department of Natural Resources and Environmental Control, DERNS Recent Releases",
        "license": "No licence statement on the site",
        "caveat": ("DNREC lists every environmental release reported under 7 Del. C. 6028; sewage must be reported from "
                   "10,000 gallons, permitted discharges (Wilmington's combined sewer overflows) are exempt, and smaller "
                   "releases appear only when reported. DERNS gives no end time."),
        "time_basis": "Release and report times are Eastern local times as DNREC's form gives them."}


def run(args) -> int:
    now = now_iso()
    now_dt = datetime.fromisoformat(now.replace("Z", "+00:00"))
    if args.file:
        state = rescrub(json.loads(open(args.file).read()))
        recs, reasons = build(state, now)
        write_events(SOURCE_ID, recs, meta={**META, "counts": reasons}, path=args.out)
        print(f"{SOURCE_ID}: {len(recs)} records from {args.file}")
        return 0
    state = rescrub(read_json(STATE_PATH, None) or {"format": SAFE_FORMAT, "rows": {}})
    client = Client()
    counts, errors = {}, []
    try:
        rows = client.recent(args.pages)
    except (requests.RequestException, RuntimeError) as e:
        write_events(SOURCE_ID, [], ok=False, error=f"{error_text(e)}", meta=META)
        print(f"{SOURCE_ID}: FAILED {error_detail(e)}", file=sys.stderr)
        return 1
    if args.backfill or not state.get("backfilled_at"):
        # each substance search is read whole or not at all; a term that failed is asked again on the next run and
        # the backfill is marked done only when every term was read (verify P2-1)
        done = set() if args.backfill else set(state.get("backfill_terms_done") or [])
        for term in SEARCH_TERMS:
            if term in done:
                continue
            try:
                rows += client.search(term)
                done.add(term)
            except (requests.RequestException, RuntimeError) as e:
                errors.append(f"search {term!r} not read ({error_text(e)})")
        if done >= set(SEARCH_TERMS):
            state["backfilled_at"] = now
            state.pop("backfill_terms_done", None)
        else:
            state["backfill_terms_done"] = sorted(done)
    counts.update(merge(state, rows, now))
    keys = due_for_detail(state, now_dt, args.details)
    stale = {k for k in keys if stale_detail(state["rows"][k])}
    counts.update(read_details(client, state, keys, now))
    failed_keys = counts.pop("failed_keys", [])
    # an older reader's detail that could not be read again is kept and asked again after RETRY_HOURS: the feed's
    # health does not rest on it (the release's detail is on file)
    counts["details_not_read_again"] = len([k for k in failed_keys if k in stale])
    failed_keys = [k for k in failed_keys if k not in stale]
    state["format"], state["updated_at"] = SAFE_FORMAT, now
    write_json(STATE_PATH, state)
    save_raw(SOURCE_ID, json.dumps(state, indent=1, sort_keys=True), "json")
    recs, reasons = build(state, now)
    meta = {**META, "counts": {**counts, **reasons}, "unread": unread(state)}
    if state.get("backfill_terms_done") is not None:
        meta["backfill_terms_not_read"] = [t for t in SEARCH_TERMS if t not in state["backfill_terms_done"]]
    if failed_keys:
        errors.append(f"{len(failed_keys)} release detail page(s) not read this run "
                      f"({', '.join(sorted(failed_keys)[:10])}); listed in meta.unread and asked again next run")
    waiting = [k for k in meta["unread"] if k not in failed_keys]
    if waiting:
        # a failed detail page still unread, not asked this run (its retry back-off): the feed stays not ok on every
        # run until it is read, while the readable releases are still written (verify2 P2-4)
        errors.append(f"{len(waiting)} release detail page(s) still unread after a failed read "
                      f"({', '.join(waiting[:10])}); waiting for the retry, listed in meta.unread")
    if errors:
        # the readable releases are written and updated; the run says what it could not read (ok=False). No record
        # is lifted or removed for an unread page: the state keeps every release and every detail read before.
        path = common.EVENTS_DIR / f"{SOURCE_ID}.json"
        write_json(path, {"source_id": SOURCE_ID, "fetched_at": now_iso(), "ok": False, "error": "; ".join(errors),
                          "last_ok_at": (read_json(path, {}) or {}).get("last_ok_at"), "meta": meta,
                          "count": len(recs), "records": [common.scrub_discharger(r) for r in recs]})
        print(f"{SOURCE_ID}: {len(recs)} sewage records, NOT OK: {'; '.join(errors)}", file=sys.stderr)
        return 1
    write_events(SOURCE_ID, recs, meta=meta)
    print(f"{SOURCE_ID}: {len(recs)} sewage records; {counts}; {reasons}; unread {len(meta['unread'])}")
    return 0


def unread(state: dict) -> dict:
    """The candidate releases whose detail page has never been read: why, when last tried, how many tries."""
    out = {}
    for k in unresolved_details(state):
        e = state["rows"][k]
        out[k] = {"release_number": (e.get("list") or {}).get("release_number"),
                  "last_tried": e.get("detail_failed_at"), "tries": e.get("detail_failures", 0),
                  "reason": e.get("detail_error") or "the detail page could not be read",
                  "retry": f"next run, then once every {RETRY_HOURS} h after {MAX_DETAIL_FAILURES} failed reads"}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--file", help="a saved state (safe rows) to build from, no network")
    ap.add_argument("--out", help="write the events here instead of data/build/events")
    ap.add_argument("--backfill", action="store_true", help="read every page of each substance search")
    ap.add_argument("--pages", type=int, default=PAGES)
    ap.add_argument("--details", type=int, default=DETAILS_PER_RUN)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
