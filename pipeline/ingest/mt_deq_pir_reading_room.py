"""Montana Department of Environmental Quality complaints about manure and other livestock waste, from DEQ's statewide
complaint export as released to public records requests and posted in the state's public records reading room, as
farm waste complaints -> data/build/events/mt-deq-pir-reading-room.json.

Source (registry mt-deq-pir-reading-room; public, no sign-in)
  Montana's Office of Public Information Requests runs a records portal (ArkCase) whose reading room posts the files
  released to answered requests: https://mt-pir.arkcase.us/pir/portal/reading-room. Filing a request needs an
  account; the reading room and its files open without one. DEQ's Enforcement Program releases its whole complaint
  database as one workbook to requesters who ask for it (a "Hazardous Material Spills Report", a list of complaints),
  several times a year: on 2026-12-24 the room held 20260123_Qry_ENF_Complaints.xlsx (26-PIR-0127),
  20260722_Qry_ENF_Complaints-EscCase.xlsx inside 26-PIR-1509-Release.zip, 26-PIR-1682Release_ and
  26-PIR-1749Release_20260729_Qry_ENF_Complaints.xlsx, and 20261015_Qry_ENF_Complaints.xlsx (26-PIR-2505, posted
  2026-10-21, and 26-PIR-2577, posted 2026-10-22; 16,222,924 bytes). The workbook's sheet "Qry_ENF_Complaints" holds
  one row per complaint, pollutant, complainant and responsible party (50 columns, 30,307 rows, 27,992 complaints, the
  CVID numbering them); its sheet "About" says it holds "Data for Environmental Complaints/Spills received from 1989 to
  10/15/2026" and that it "is a static export; actual DEQ Enforcement Program data is continually updated in the
  database. Data errors do exist, and reporting/data collection policies have adapted over time." Each file is a
  snapshot as of the day in its name.

Finding the newest export (requests; each counted in meta.requests, PAUSE_S before each, one at a time)
  1. The room's list, once in CHECK_H (20) hours: GET LIST_URL with contentSearch set to the phrase SEARCH
     ('"Qry_ENF_Complaints"', quoted; publicDescription empty). The room searches the requests' words and the
     released files' contents and answers a JSON array of at most 500 requests, with no total and no order; the
     phrase answered 8 on 2026-12-24 (5,893 bytes): the five workbooks above, named for the export, and three zips
     whose contents hold the phrase (26-PIR-1509, and two coal mining program requests, 26-PIR-1977 and 26-PIR-0228).
     Without the quotes the room answered its cap of 500 requests of every agency; its agency filter
     (requestAgencies=DepartmentOfEnvQuality) left the five workbooks out. The answer is read whole and held to
     MAX_LIST_BYTES; an answer that is not a list of requests, or that holds 500 (the cap: a search that no longer
     narrows), is a failed read.
  2. A request is a candidate when it is DEQ's (requestAgencies names "DEQ - ...") and its file's name ends with an
     export's name (NAME: the export's day as YYYYMMDD, "_Qry_ENF_Complaints", an optional suffix such as
     "-EscCase", ".xlsx"; a prefix such as "26-PIR-1682Release_" is allowed), or its file is a zip. A zip's members are
     known only by opening it: a zip is downloaded only when it was posted after both the newest named export and the
     export last read (it may hold a newer one), each zip once (state.zips keeps its file id, its members matching
     NAME and the newest one's day), at most MAX_ZIPS a run.
  3. The newest export is the one with the latest day in its name, then the latest posting, then the highest file id.
     Its file (GET FILE_URL, one request) is read only when that day is later than the day of the export last read:
     two postings of one export (26-PIR-2505 and 26-PIR-2577) are read once. A file whose contents the reader refuses
     (below, Reading the workbook) is remembered in state.room.refused with its request, file id, name, posting, day,
     size and reason, and never asked for again while the room lists the same file (file id, name and posting); the
     next newest export later than the one read is tried in the same run, at most MAX_FILES (2) a run. The run's error
     names each file it refused; meta.refused_files keeps them all.
  The time of the check is saved (state.room.checked_at) before the first request, so a run stopped on the way (the
  feed's cap, FEED_CAP_ingest_mt_deq_pir_reading_room, above RUN_LIMIT_S) never makes the next hour ask again.
  Every answer goes through the shared transport (common.http_get) with a browser's headers, the source id and the
  run's request counter, no redirect followed; the room answered GitHub's runner directly on 2026-12-23. A file is
  written to a scratch file as it is received and held to MAX_BYTES (a stated length over it is refused before the
  body); it has no ETag and no Last-Modified (its file id is its identity). A zip's member is read in memory by its
  name, held to MAX_MEMBER, and never written to a path from the archive. The run's time limit, RUN_LIMIT_S (25
  minutes), is checked before each request, while an answer is received, while the workbook is read and before the
  read is folded: past it nothing of the read is folded and the read is made at the next run.
  Cost (measured from a Mac, 2026-12-24): a day with no new export is one request of about 6 KB; a new export is one
  more request of about 16 MB (1.3 s) and a read of the workbook (its sheet expands to 78 MB).

Reading the workbook (read_export)
  Bounded while it is read: its members' stated sizes at most MAX_UNZIPPED in all, at most MAX_STRINGS shared
  strings, MAX_CELL characters a cell, MAX_ROWS rows. The sheet read is the first whose header holds every column of
  REQUIRED (the 1509 export adds "RELATED CASE FID"; other added columns are kept as written). A read is refused, and
  the saved records stay (state.room.last_failure; the events file's health false), when the file is not an xlsx
  workbook or a zip holding one, passes a bound, has no such sheet, a cell has no readable reference or names a
  missing shared string, a column of NEEDED is empty or filled on fewer than SHORT_SHARE (nine tenths) of the last
  good read's share of rows, the file holds fewer than SHORT_SHARE of the last good read's rows or candidate
  complaints or of the saved complaints still listed, or its newest received day is older than the last good read's.
  A file a few rows shorter is taken. A file the library cannot open is a refused read with fixed words too: an
  encrypted member (RuntimeError), a compression method it lacks such as deflate64 (NotImplementedError), and every
  other error of FILE_ERRORS; the exception's own text never reaches a log line or an error field. A failure on the
  way (Transient: the run's time limit or request budget, a redirect, an answer cut short or no file at all) is no
  refusal: the file is asked for at the next check.

One complaint, several rows (measured 2026-12-24)
  The export joins each complaint's complainants, pollutants and responsible parties: 1,549 complaints span 3,864
  rows (109 of them exact copies). One record per CVID: raw.row is the complaint's first row whole, raw.other_rows the
  cells of each further distinct row that differ from it (the same row again adds nothing). Its pollutants, complainants
  and responsible parties are the distinct values over its rows.

Selection (fixed rules on DEQ's coded fields and the complaint's own words, never a model; classify)
  A complaint is a candidate when one of its rows has POLLUTANT_TYPE "Manure/Nutrients" or its COMPLAINT_TYPE is
  "Animal Feedlot Operation" or "Concentrated Animal Feedlot Operation" (FEEDLOT_TYPES). Candidates received before
  BACKFILL_FROM (2000-01-01, the received day in Montana) are counted by year in meta.left_out.before_by_year and not
  kept. The words read are the complaint's DESCRIPTION and its rows' POLLUTANT_COMMENTS (DEQ's "Water Body:" lines and
  the 2002 migration notes taken out), with an animal word that names a place taken out first ("Cow Creek", "Horse
  Prairie", "Buffalo Trail", "Dairy Queen", "Fox Farm Rd": PLACE; such a word is never the animal or the source).
  "Manure/Nutrients" also covers nutrients that are no livestock waste (on the export of 2026-10-15: dog waste, a
  person urinating in the Yellowstone River, greenhouse wastewater, ethanol mash, urea pellets, grass clippings, an
  algae bloom, a milk tanker, slaughterhouse blood), so a complaint is kept only when its words or its type tie it to
  livestock waste:
    kept, "manure_named": the words name manure (MANURE: "manure" and its misspellings);
    kept, "livestock_named": the words name a farm animal or a livestock operation (the shared animal words,
      ia_dnr_focomp_spills.ANIMAL_WORDS: dairy, beef, cattle, cows, calves, heifers, steers, feedlots, hogs, swine,
      pigs, sows, poultry, chickens, turkeys, hens, horses; and LIVESTOCK: livestock, stock pens, corrals, barnyards,
      feedlots, CAFO, AFO, confined animals, animal waste, sheep, goats, bison, llamas, a game farm, bovine, "Feeders"
      as in a feedlot's name, an animal farm or ranch, "a commercial turkey farm", "a hog farm" (ANIMAL_FARM), and
      mink or a fur farm's animal, "a fox farm" (_FUR_ANIMAL), whose manure is farm animal waste: the animal stays
      "not stated" in the shared list and raw.animal_as_written names it, "mink"), or DEQ's own texts name manure or a
      LIVESTOCK word ("It is a permitted CAFO site"). A name (the site's, the responsible party's) never ties:
      "COUNTRY CLASSIC DAIRIES INC" beside a milk tanker's spill;
    kept, "animals_named": a row's POLLUTANT_TYPE is "Manure/Nutrients" (DEQ's own coding of the pollutant) and the
      words name animals with no pet among them ("RP allows animals from his property to access the creek");
    kept, "feedlot_type": the complaint is filed under a feedlot type, or a row cites a CAFO general permit number in
      PERMIT, FACILITY or the texts (CAFO_PERMIT: "MTG010047", "PERMIT#MTG010047"), and its words name no other
      material (below).
  Left out and counted by reason (meta.left_out.by_reason), checked in this order (a word under a negation earlier in
  its clause, "There are no septic systems or dog walking areas", or read as a smell, "smells of sewage", decides
  nothing: _first):
    "pet_or_human_waste" where a pet names the manure's animal ("cleaning up dog manure in her yard and throwing it
      into Bozeman Creek": PET_MANURE) and the words name no livestock: every manure word of it is the pet's;
    "slaughter_or_processing" where an animal word ties it and a slaughter, packing or processing context unties that
      word ("number of cattle processed weekly at the plant": SLAUGHTER), unless manure ties it too or it is a farm's
      own complaint: a feedlot type, a CAFO general permit number, or an operation word (OPERATION: feedlot, CAFO,
      corral, stock pens, an animal farm or ranch) in its words or DEQ's. The exclusion is for packing plants and
      butchers ("butchering animals outside and rinses the waste into the local sewer system"); a farm's butchering
      waste is farm waste ("R.P. operates a commercial turkey farm and pumps the waste water from the butchering
      operation into a coulee");
    with no livestock named (a feedlot type or a CAFO permit number alone included): "fertilizer" (fertilizer, urea,
      anhydrous ammonia), "pet_or_human_waste" (dogs, kennels, pets, a person's waste), "septic_or_sewage" (septic,
      septage, sewage, a drain field, an outhouse), "chemicals" (pesticides, herbicides, lawn chemicals, hazardous
      materials), "milk" (a milk tanker's spill; never the Milk River), "slaughter_or_processing" (never a farm's own
      complaint, above);
    with or without livestock named, where the words name no water (WATER_WORDS: creek, river, ditch, water, pond,
      spring, well, aquifer, drainage, coulee, runoff ...), no release (RELEASE_WORDS: discharge, spill, overflow,
      leak, leach, seep, dump, flow, wash, drain, pipe, pump, enter, reach) and no waste leaving the farm
      (left_the_farm: waste, manure, spray, liquid or runoff drifting, "drift from the sprinkler gun is coming onto
      their property", or carried onto someone's land or a road, "The rain is causing the waste to go onto road";
      never a smell or smoke drifting or carried there, "Hog odor drifts onto their property", nor spreading on a
      field, frozen or not): "odour_only", "flies_only", "dust_only";
    with or without livestock named, where the words name dead animals or carcasses (DEAD; never "dead fish", a sign
      of a release) and no animal waste (WASTE: manure, feces, urine, lagoon, slurry, effluent, animal or livestock
      waste), and, the dead animals taken out (DEAD_PHRASE: "dead cows", "animals have died", "a cow carcass"), name
      no livestock and no animals and say no waste left the farm: "dead_animals_alone" ("12-20 Dead cows are
      stockpiled along Baker Creek"; "a feedlot ... Two winters ago a cow carcass was left" is kept);
    with no livestock named and no feedlot type: "no_livestock_waste_named" (greenhouse wastewater, an algae bloom,
      wood chips and the like).
  Every candidate is kept in the state with its reason, so a change of rule applies to every saved complaint at the
  next run. On the export of 2026-10-15, of the 512 candidates from 2000: 445 kept and 67 left out (counts in
  meta.left_out.by_reason and the source file).

What a record is (farm.record_kind; raw.record_kind_case; by who speaks in the row)
  1. "department_finding": DEQ's staff saw, measured or confirmed the release or found a violation for it, in DEQ's own
     texts ACTION_TAKEN, CLOSURE_COMMENTS or CLEANUP_SUMMARY (DEQ_TEXTS): "agency_record", the sentence quoted in
     raw.record_kind_basis. ACTION_TAKEN is empty on every candidate row of the export of 2026-10-15; CLEANUP_SUMMARY
     is DEQ's dated log of its response ("SENT WL TO RP", "Sent Violation Letter to RP"), so it is read with the two
     named fields. STATUS_TYP holds no finding ("Closed", "Closed No Violation", "Closed By Program", "Closed
     Referred", "Closed Referred to Program", "Active", "Closed Not Enough Info", "Enforcement Request") and is never
     one alone; a related enforcement case (RELATED CASE FID, FILE_CODE "ENF CASE FID ...") and a statute in
     VIOLATION_LIST are kept in raw and are never a finding alone. The findings (finding_in), read sentence by sentence
     (the shared sentence cutter, ia_dnr_focomp_spills.clauses, with initials such as "R.P." read as one word:
     sentences), a sentence that retells someone else's account left out (RETOLD: "complainant stated", "RP said",
     "who said", "per the county"), a finding with a negation or a hedge in it or before it in its sentence left out
     (the shared NEGATION and HEDGE words, and future or advice words: will, should, recommend, need, to be, to
     confirm):
       a. DEQ sent or issued a violation letter or a notice of violation (VIOLATION_LETTER: "Sent Violation Letter to
          RP", "Sent WQ violation letter", "BILL ISSUES A WQA VIOLATION LETTER", "They sent a violation letter from the
          program"; and DEQ's own abbreviations in capitals, "VL" as its notes use it, "They sent a VL from the
          program", "Sent VL/CL": 208 of the export's 773 note fields that hold "VL" say one was sent or issued; and
          "NOV", never the month: never before a day or a year, "Nov. 12, 2005", "NOV, 2004", nor after "in" or "of",
          "Sent closure letter in NOV."). An instruction is no finding ("Issue VL", "Send WQA VL"). A warning
          letter is not one: DEQ's warning letters ask for a permit or warn of what would be a
          violation ("CAFO PERMIT WARNING LETTER", "Warning Letter stating that it is unlawful to place wastes where
          they will cause pollution");
       b. a violation observed, documented, confirmed, found, identified or verified (VIOLATION_FOUND: "violations were
          documented"; never "no violation was observed", "potential violation");
       c. a discharge observed, documented, confirmed, verified or witnessed by DEQ (DISCHARGE_SEEN; never "observed
          that the discharge had stopped", "has since stopped", "was no longer occurring", "verified discharge to be
          storm water", "was from a neighbor's septic": discharge_not);
       d. the shared clause rules (ia_dnr_focomp_spills.water_reached) over DEQ's texts give "yes" in a sentence that
          names livestock waste (WASTE), with no negation or hedge in it, and the status is not "Closed No Violation".
     A complaint whose status is "Closed No Violation" takes no finding from a or b either (DEQ's status says it found
     none).
  2. "self_report": the party responsible reported its own release, where the row's own field says so (self_report):
     COMPLAINANT "SELF REPORT" on any of the complaint's rows (the export's COMPLAINANT column holds the complainant's
     name, "ANONYMOUS" or "SELF REPORT"; 2,375 rows of the whole export, 7 candidate rows of 2026-10-15):
     "agency_record", DEQ's record of a reported spill, raw.record_kind_basis "the department's record of a report by
     the party responsible: COMPLAINANT: \"SELF REPORT\"". The description's words never decide it ("has been asked
     to self-report", "The contractor was notified to self-report the incident").
  3. "complaint": anyone else's account: "complaint" (listed, never coloured or traced; the site prints "complaint,
     not confirmed").

Water reached (farm.water_reached; never a model; a "no" only from the shared rules' own denials; water_answer)
  IMPACT_TO is the medium the intake coded from the account it took. A complaint (case 3) is "not stated": IMPACT_TO
  is kept in raw as the complaint's own field (raw.impact_to, raw.impact_to_words 'IMPACT_TO: "Surface Water"',
  raw.intake_note) and never makes a "yes", and the complainant's words make neither a "yes" nor a "no". A record of
  DEQ's own finding (case 1) takes DEQ's own words only: IMPACT_TO, the complainant's account, stays in raw (9617:
  "not stated"). A self report (case 2):
  1. a sentence of DEQ's texts or of the DESCRIPTION that says it is not known, unknown, uncertain or not determined
     whether waste reached a water (unknown_reach: UNKNOWN_REACH beside WATER_WORDS; an unknown amount, name, cause or
     time is no such sentence) makes "not stated" whatever else is said, the sentence quoted in raw._water_words:
     "It is not known whether the creek was reached.", "Also unknown if any of the contents discharged into the
     Little Bighorn River" (25161);
  2. else the shared clause rules (ia_dnr_focomp_spills.water_reached) over DEQ's texts (retold sentences out), then
     over the DESCRIPTION (the party's own words as DEQ recorded them): a "yes" decides, quoted;
  3. else "yes" where a farm row's IMPACT_TO is "Surface Water" (the party's own report as DEQ coded it):
     water_reached_words 'IMPACT_TO: "Surface Water"', the export's own label and value; unless the words leave it
     unknown or uncertain (the shared rules' hedged words, or a "yes" set aside below);
  4. a "no" of the words decides where IMPACT_TO does not say "Surface Water"; beside it, the two disagree: "not
     stated".
  A "yes" of the shared rules is set aside (raw.yes_set_aside, the words and the word that set it aside) where its
  quoted sentences hold a future, a condition, a doubt or a concern, or name sediment (YES_FAILS: will, would, could,
  may, might, if, whether, unsure, unable, concerned, worried, potential, possible, eventually, threat, sediment): the rules
  were written for spill records, and a report tells what may happen ("will eventually run into the creek"), what no
  one saw ("was unable to observe if waste has entered pond") and what is unsure ("unsure if pollution reaches the
  river").
  5. Else "not stated"; hedged words stay in raw._water_words. IMPACT_TO "Soil", "Ground Water" or "Air" is never a
     "no": it names the medium of one pollutant, not that no water was reached.
  The water's name (waterbody_text) only from DEQ's fields, on every record (a complaint's as the complainant gave it):
  NEAR_WATER (empty in the whole export of 2026-10-15), else the "Water Body:" line DEQ's intake writes into
  POLLUTANT_COMMENTS ("Water Body: Dugout Coulee", "Water Body Impact: Clark's Fork of the Yellowstone River"; 278 of
  700 candidate rows), the farm rows' first; a line that names no particular water (NO_WATER_NAME: "Unnamed Drainage",
  "Unknown", "Irrigation Ditch", "Groundwater", "Freshwater Emergent Wetland") gives none; else, beside an agency
  record's "yes" of the shared rules, the waters they say were reached (water_reached rule 9).

Times (America/Denver; raw.time_zone, raw.time_note)
  - reported_at: RECEIVED_DT, an Excel day number (epoch 1899-12-30) whose fraction is the clock time DEQ logged (601 of
    700 candidate rows carry one; across the export the hours run from 7 to 17 most of all, so they are real clock
    times), minute precision; a whole number is a day, day precision. The workbook gives no zone: read as Montana's
    clock. A clock the spring change skips keeps the standard offset; one the fall change repeats is the first.
  - started_at: OBSERVED_DT, which this export writes as text: a whole date "MM/DD/YYYY" or "DD-MON-YY" (a two-digit
    year in the century that puts it no later than the year after the complaint was received) is the day observed,
    day precision, raw.started_basis "observed". A month, a year, a range or words ("ongoing", "April 2003", "1998",
    "~8/28/2003") give no start; the text stays in raw.observed_as_written. An Excel day number in the cell is read
    as a day too. A day after the day received gives no start (a later observation is not the release's start): the
    text stays in raw.observed_as_written, with raw.observed_note (12550, 11986, 7123).
  - No end: CLOSED_DT is the day DEQ closed the complaint, kept in raw, never an end.
  - time_precision is the coarser of the two.

Place, names and numbers
  - lat/lon: LATITUDE and LONGITUDE as given, only inside Montana (MONTANA_BOX, then the state's outline where the
    status build's outline file is on the machine); coord_source "source", raw.coord_note. Others stay in raw.row.
  - raw.county: COUNTY in title case, with "County" ("MCCONE" -> "McCone County"), raw.county_as_written as written;
    raw.location LOCATION as written; raw.city CITY.
  - farm.facility_as_written: SITE_NAME as written (DEQ's name for the site, often its address).
  - DESCRIPTION, COMPLAINANT, ANONYMOUS, RESP_PARTY and SITE_CONTACT are kept as DEQ released them (raw.description,
    raw.complainants, raw.anonymous, raw.responsible_parties, raw.site_contacts; the source file declares the
    complainants as the reporter fields and the responsible parties and site contacts as the customer fields).
  - PERMIT, FACILITY and SITE_ID as written (raw.permits, raw.facility_numbers, raw.site_ids): the agency's own numbers,
    for a tie by number only; no name is matched.
  - farm.case_status_as_written: STATUS_TYP as written.
  - material and farm.material_as_written: the farm rows' POLLUTANT_TYPE values; farm.quantity_as_written
    POLLUTANT_AMT and POLLUTANT_UNIT where the amount is a number above zero and the unit an amount's (QUANTITY_UNITS:
    gallons, pounds, tons, cubic yards; "MG/L", "GPM" and "UNITS" are a concentration, a rate and a count, kept in
    raw); volume_gal when the unit is gallons.
  - animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the pollutant comments (its basis label "the
    material"), the description ("the narrative"), the responsible party and the site's name.

Saved state and a newer export (data/build/mt-deq-pir-reading-room-state.json)
  Complaints are kept by CVID; nothing saved is deleted. A newer export replaces each CVID's rows, and each CVID keeps
  the identity of the export it was last read from (its request, file id, file name, member, day and posting), which
  its record cites (raw.export, raw.file_url, raw.lookup). A CVID a newer export no longer holds keeps its record:
  raw.no_longer_listed_since, the day of the export that dropped it, and raw.last_seen_in_export, the day of the
  export that last held it. A CVID a newer export holds with no candidate row (DEQ refiled its pollutant or type)
  keeps its saved rows and record: raw.no_longer_a_candidate_since, the day of that export, and raw.refiled_note
  (meta.refiled). A kept CVID a newer export still holds as a candidate but the selection leaves out (DEQ rewrote
  its words, changed its type or its notes: fold's kept) keeps its record as the earlier export gave it, citing that
  export: raw.no_longer_selected_since, the day of the export that took it out, and raw.no_longer_selected_note
  (meta.no_longer_selected); the newer rows are saved too, so a later export or rule that selects them again
  publishes them. A failed or refused read folds nothing.

Run from pipeline/: python -m ingest.mt_deq_pir_reading_room [--at ISO] [--state PATH] [--out PATH] [--force]
    [--list-file room.json] [--export-file FILE --export-name NAME]
  --list-file reads a saved list answer; --export-file reads a saved workbook or zip as the file named NAME (tests,
  replays); --force checks the room within CHECK_H.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import sys
import tempfile
import time
import zipfile
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import requests

from common import (BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, http_get, now_iso, parse_volume_gal,
                    read_json, write_events, write_json)
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.ny_sprtk import NS, RNS

SOURCE_ID = "mt-deq-pir-reading-room"
HOST = "mt-pir.arkcase.us"
ROOM_URL = f"https://{HOST}/pir/portal/reading-room"
LIST_URL = f"https://{HOST}/arkcase/external-portal/rest/request/readingroom"
FILE_URL = LIST_URL + "/document?downloadFileName={name}&id={fid}"
SEARCH = '"Qry_ENF_Complaints"'
STATE_PATH = BUILD_DIR / "mt-deq-pir-reading-room-state.json"
TZ_NAME = "America/Denver"
TZ = ZoneInfo(TZ_NAME)
AUTHORITY = "Montana Department of Environmental Quality, Enforcement Program"
CHECK_H = 20                 # the room's list is asked once in this many hours
RUN_LIMIT_S = 25 * 60        # a run starts no request, and folds no read, after this many seconds
PAUSE_S = 1.0                # before each request to the host
MAX_ZIPS = 2                 # zips opened a run (each zip once)
MAX_FILES = 2                # exports a run tries (the next newest after one the run refuses)
MAX_REQUESTS = 1 + MAX_ZIPS + MAX_FILES     # the list, the zips, the exports
MAX_LIST_BYTES = 2_000_000   # the list answer (5,893 bytes for 8 requests; 425,113 for the 500 of an unquoted search)
LIST_CAP = 500               # the room's own cap on a search's answer
MAX_BYTES = 120_000_000      # a released file (16,222,924 bytes on 2026-10-21; 14,931,411 for 26-PIR-1509's zip)
MAX_MEMBER = 120_000_000     # a workbook inside a released zip, read in memory
MAX_UNZIPPED = 800_000_000   # a workbook's members expanded (78 MB on 2026-10-15)
MAX_STRINGS = 3_000_000      # shared strings (151,006 on 2026-10-15)
MAX_CELL = 32_767            # Excel's own limit for a cell
MAX_ROWS = 1_048_576         # Excel's own limit for a sheet
MAX_COLUMNS = 16_384
BACKFILL_FROM = "2000-01-01"
SHORT_SHARE = 0.9
DEADLINE_EVERY = 2000        # rows read between two checks of the run's time limit
MONTANA_BOX = (-116.06, 44.35, -104.03, 49.01)     # lon0, lat0, lon1, lat1

NAME = re.compile(r"(?:^|[^0-9])(?P<day>(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))_Qry_ENF_Complaints"
                  r"(?:-[A-Za-z0-9]+)?\.xlsx$", re.I)
DEQ_AGENCY = re.compile(r"^DEQ\b")
REQUIRED = ("CVID", "RECEIVED_DT", "OBSERVED_DT", "DESCRIPTION", "COMPLAINT_TYPE", "POLLUTANT_TYPE", "POLLUTANT_AMT",
            "POLLUTANT_UNIT", "POLLUTANT_COMMENTS", "IMPACT_TO", "NEAR_WATER", "COUNTY", "LOCATION", "LATITUDE",
            "LONGITUDE", "ACTION_TAKEN", "CLOSURE_COMMENTS", "CLEANUP_SUMMARY", "STATUS_TYP", "COMPLAINANT",
            "ANONYMOUS", "RESP_PARTY", "SITE_NAME", "PERMIT", "FACILITY")
# the columns that must hold values at about the rate of the last good read (a column found empty is a failed read)
NEEDED = ("CVID", "RECEIVED_DT", "DESCRIPTION", "COMPLAINT_TYPE", "POLLUTANT_TYPE", "POLLUTANT_COMMENTS", "IMPACT_TO",
          "COUNTY", "LATITUDE", "CLOSURE_COMMENTS", "CLEANUP_SUMMARY", "STATUS_TYP")
MANURE_TYPE = "Manure/Nutrients"
FEEDLOT_TYPES = ("Animal Feedlot Operation", "Concentrated Animal Feedlot Operation")
DEQ_TEXTS = (("ACTION_TAKEN", "the action taken"), ("CLOSURE_COMMENTS", "the closure comments"),
             ("CLEANUP_SUMMARY", "the cleanup summary"))
NO_VIOLATION_STATUS = "Closed No Violation"
QUANTITY_UNITS = {"GALLONS": "GALLONS", "GALLON": "GALLONS", "GAL": "GALLONS", "POUNDS": "POUNDS", "LBS": "POUNDS",
                  "TONS": "TONS", "TON": "TONS", "CUBIC YARDS": "CUBIC YARDS", "CY": "CUBIC YARDS"}

RECORD_NOTE = ("A complaint or report to the Montana Department of Environmental Quality, as its Enforcement "
               "Program's export records it, released to a public records request and posted in the state's public "
               "records reading room.")
TIME_NOTE = "The export gives no time zone. We read its times as Montana's clock time (America/Denver)."
DATE_BASIS = ("RECEIVED_DT is when the department received the complaint; OBSERVED_DT is the day the complaint says "
              "it was observed. The export gives no end.")
COORD_NOTE = "The export gives these as LATITUDE and LONGITUDE."
DESCRIPTION_LABEL = "The complaint's description, as the department recorded it"
DEQ_LABEL = "The department's own text in the export"
SELF_REPORT = re.compile(r"self[\s-]*report(?:ed)?", re.I)
SELF_REPORT_BASIS = "the department's record of a report by the party responsible"
INTAKE_NOTE = "The complainant's account fills a complaint's IMPACT_TO and Water Body fields at intake."
COMPLAINT_BASIS = "a complaint to the department; its notes in the export record no finding"
OBSERVED_NOTE = ("The department wrote an observed day later than the day it received the complaint, so we give no "
                 "start.")
REFILED_NOTE = "The department's newer export lists this complaint under another pollutant or complaint type."
UNSELECTED_NOTE = ("The department's newer export changes this complaint and takes it out of our selection. The record "
                   "shows the complaint as the earlier export gave it.")

# ---------------------------------------------------------------- the words of the selection (module docstring)
_MANURE = r"manure[sd]?|manuer|manuere|manurer|manoure|maniure"
MANURE = re.compile(rf"\b(?:{_MANURE})\b", re.I)
# the animals of a fur farm (mink, fox, chinchilla and the like), whose manure is farm animal waste
_FUR_ANIMAL = r"mink|fox(?:es)?|chinchillas?|sables?|nutrias?|ferrets?|fitch(?:es)?|raccoon\s+dogs?"
# the animals a farm or ranch is named for: "a commercial turkey farm", "a hog farm", "a fox farm"
_FARM_ANIMAL = (r"cattle|cows?|dairy|beef|calf|calves|steers?|heifers?|bulls?|hogs?|pigs?|swine|sows?|turkeys?|"
                r"chickens?|poultry|hens?|broilers?|eggs?|ducks?|geese|goose|sheep|lambs?|goats?|horses?|bison|"
                rf"buffalo|elk|deer|game|llamas?|alpacas?|rabbits?|emus?|ostrich(?:es)?|livestock|stock|fur|"
                rf"{_FUR_ANIMAL}")
ANIMAL_FARM = rf"(?:{_FARM_ANIMAL})[\s-]+(?:farms?|ranch(?:es)?)"
LIVESTOCK = re.compile(
    r"\b(?:livestock|stock\s*(?:pens?|yards?|ponds?|tanks?)|stockyards?|corral\w*|barn\s*yards?|barnyards?|"
    r"feed\s*lots?|cafo'?s?|afo'?s?|confined\s+animals?|animal\s+(?:feeding|confinement|units?|wastes?|feces|"
    r"manure|pens?|enclosures?)|confinement\s+(?:areas?|operations?|facilit(?:y|ies)|pens?)|sheep|lambs?|ewes?|"
    r"goats?|bison|llamas?|alpacas?|mules?|donkeys?|game\s+farms?|elk\s+(?:ranch|farm)\w*|bovine|equine|porcine|"
    rf"(?<!bird\s)feeders|mink|fur\s+animals?|{ANIMAL_FARM})\b", re.I)
# a fur farm's animal, named as the complaint writes it (the shared animal list has no fur animal: animal "not stated")
FUR_ANIMAL = re.compile(rf"\b(?:{_FUR_ANIMAL})\b(?=[^.\n]{{0,40}}\b(?:farms?|ranch(?:es)?|feces|fecal|manure|waste|"
                        r"buildings?|sheds?|pens?|cages?)\b)", re.I)
# the operation words of LIVESTOCK, which a slaughter or processing context leaves standing (an animal word it unties)
OPERATION = re.compile(r"\b(?:feed\s*lots?|cafo'?s?|afo'?s?|corral\w*|barn\s*yards?|barnyards?|"
                       r"stock\s*(?:pens?|yards?)|"
                       r"stockyards?|confined\s+animals?|animal\s+(?:feeding|confinement)|dairy\s+(?:farm|barn|"
                       rf"lagoon)s?|{ANIMAL_FARM})\b", re.I)
# a Montana CAFO general permit number as DEQ writes it ("MTG010047", "MTG-010137", "MT-G010140", "PERMIT#MTG010047")
CAFO_PERMIT = re.compile(r"\bMT[\s-]?G[\s-]?01\d{4}\b", re.I)
SLAUGHTER = re.compile(r"\b(?:slaughter\w*|packing\s+(?:plant|co\w*|house)|meat\s+(?:processing|packing|plant)|"
                       r"butcher\w*|processed|processing\s+plant|rendering)\b", re.I)
MILK = re.compile(r"\bmilk\b(?!\s+(?:of\s+magnesia|river|creek|coulee|lake)\b)", re.I)
# a pet that names the manure's animal ("dog manure", "her dogs waste")
PET_MANURE = re.compile(rf"\b(?:dogs?|pupp(?:y|ies)|canines?|cats?|pets?)(?:'s|s'|’s)?\s+(?:{_MANURE}|wastes?|feces|"
                        r"poop|droppings|excrement)\b", re.I)
ANIMALS = re.compile(r"\banimals?\b", re.I)
_PLACE_ANIMAL = (r"cows?|cattle|calf|calves|bulls?|steers?|heifers?|dairy|beef|hogs?|pigs?|swine|sows?|turkeys?|"
                 rf"chickens?|hens?|horses?|sheep|goats?|buffalo|bison|elk|mules?|lambs?|{_FARM_ANIMAL}")
# an animal word in a place's name, "Farm" or "Ranch" between them or not ("Cow Creek", "Fox Farm Rd", "Hog Hollow")
PLACE = re.compile(rf"\b(?:{_PLACE_ANIMAL})\s+(?:(?:farms?|ranch(?:es)?)\s+)?(?:creek|river|coulee|gulch|lake|road|"
                   r"rd|lane|ln|trail|tr|mountains?|mtn|butte|hills?|prairie|canyon|springs?|drive|dr|street|st|avenue|"
                   r"ave|way|pass|flats?|basin|hollow|park|gap|ridge|point|bay|island|heaven|camp|loop|court|ct)\b\.?|"
                   r"\bdairy\s+queen\b", re.I)
WATER_WORDS = re.compile(r"\b(?:creeks?|rivers?|streams?|ditch(?:es)?|canals?|waters?|waterways?|lakes?|ponds?|"
                         r"reservoirs?|springs?|wells?|groundwater|drainages?|coulees?|wetlands?|sloughs?|"
                         r"tributar(?:y|ies)|irrigation|riparian|flood\s*plains?|run[\s-]?offs?|runoffs?|"
                         r"aquifers?)\b", re.I)
RELEASE_WORDS = re.compile(r"\b(?:discharg\w*|spill\w*|overflow\w*|leak\w*|leach\w*|seep\w*|dump\w*|flow\w*|wash\w*|"
                           r"drain\w*|"
                           r"pip(?:e|es|ed|ing)|pump\w*|enter\w*|reach\w*|(?:run|runs|running|ran)\s+(?:off|into|onto|"
                           r"to|down))\b", re.I)
ODOUR = re.compile(r"\b(?:odou?rs?|smell\w*|stench|stink\w*|ammonia)\b", re.I)
FLIES = re.compile(r"\b(?:flies|fly\s+(?:problems?|infestations?))\b", re.I)
DUST = re.compile(r"\bdust\w*", re.I)
# waste that left the farm: waste, manure, spray, liquid or runoff drifting or carried onto someone's land or a road
# (an odour, dust or flies reason never stands beside it); a smell drifting moves no waste, and spreading on a field,
# frozen or not, moves nothing off the farm
DRIFT = re.compile(r"\bdrift\w*", re.I)
CARRIED_ONTO = re.compile(r"\b(?:onto|on\s+to|into)\s+(?:the\s+)?(?:(?:their|his|her|our|my|neighbou?r'?s?|"
                          r"complainant'?s?|adjacent|nearby|county)\s+)?(?:propert(?:y|ies)|land|yards?|roads?|highway|"
                          r"street|driveway)\b", re.I)
SMOKE_OR_DUST = re.compile(r"\b(?:smoke|dust)\b", re.I)
_CARRIED = rf"{_MANURE}|wastes?|sludge|slurry|effluent|spray\w*|sprinkler\w*|liquids?|run[\s-]?offs?"
WASTE_CARRIED = re.compile(rf"\b(?:{_CARRIED})\b", re.I)
# a waste word that names a smell ("manure odor", "the smell of manure") moves nothing
SMELL_OF = re.compile(rf"\b(?:{_CARRIED})\s+(?:odou?rs?|smells?|stench|stink)\b|"
                      rf"\b(?:odou?rs?|smells?|stench|stink)\s+(?:of|from)\s+(?:the\s+)?(?:[\w'-]+\s+){{0,2}}?"
                      rf"(?:{_CARRIED})\b", re.I)
# a word read as a smell or under a negation decides nothing ("smells of sewage", "There are no septic systems or dog
# walking areas")
AS_A_SMELL = re.compile(r"\b(?:smell\w*|odou?rs?|stinks?)\s+(?:of|like)\s+(?:\w+\s+){0,2}$", re.I)
NEGATED = re.compile(r"\b(?:no|not|never|nor|without)\b(?:[^.;\n]{0,40})$", re.I)
# dead livestock (never "dead fish": a fish kill is a sign of a release)
DEAD = re.compile(r"\b(?:(?:dead|died|dying)\b(?!\s+(?:fish|trout|minnows?)\b)|carcass\w*|rendering|bone\s*piles?)",
                  re.I)
_DEAD_ANIMAL = (r"animals?|cows?|cattle|calf|calves|bulls?|steers?|heifers?|horses?|sheep|lambs?|goats?|pigs?|hogs?|"
                r"swine|sows?|chickens?|turkeys?|poultry|livestock|stock|deer|elk|bison|buffalo")
DEAD_PHRASE = re.compile(rf"\b(?:dead|died|dying)\s+(?:[\w'-]+\s+){{0,2}}?(?:{_DEAD_ANIMAL})\b|"
                         rf"\b(?:{_DEAD_ANIMAL})\s+(?:(?:have|has|had|that)\s+)?(?:died|dying)\b|"
                         rf"\b(?:{_DEAD_ANIMAL})?\s*carcass\w*", re.I)
WASTE = re.compile(rf"\b(?:{_MANURE}|feces|fecal|excrement|urine|lagoons?|slurry|effluent|"
                   r"(?:animal|livestock|cattle|cow|hog|pig|swine|horse|dairy|feedlot|corral|barn|poultry|chicken)\s+"
                   r"wastes?)\b", re.I)
FERTILIZER = re.compile(r"\b(?:fertili[sz]\w*|urea|anhydrous)\b", re.I)
PET_OR_HUMAN = re.compile(r"\b(?:dogs?|pupp(?:y|ies)|canines?|kennels?|cats?|pets?|human\s+(?:waste|feces|excrement)|"
                          r"relieved\s+(?:him|her)self|urinat\w*)\b", re.I)
SEPTIC = re.compile(r"\b(?:septic|septage|sewage|sewer\w*|drain\s*fields?|lift\s+stations?|outhouses?|"
                    r"porta[\s-]?(?:potty|potties|johns?)|latrines?)\b", re.I)
CHEMICALS = re.compile(r"\b(?:pesticid\w*|herbicid\w*|insecticid\w*|fungicid\w*|chemicals?|weed\s*killers?|"
                       r"lawn\s+(?:chemicals?|care|treatments?|sprays?)|hazardous|haz\s*-?\s*mat)\b", re.I)
KEPT = ("manure_named", "livestock_named", "animals_named", "feedlot_type")
LEFT_OUT = ("fertilizer", "pet_or_human_waste", "septic_or_sewage", "chemicals", "milk", "slaughter_or_processing",
            "odour_only", "flies_only", "dust_only", "dead_animals_alone", "no_livestock_waste_named")
WATER_BODY_LINE = re.compile(r"^\s*Water\s+Body(?:\s+Impact|\s+Name)?\s*:\s*(?P<w>.*?)\s*$", re.I | re.M)
MIGRATED = re.compile(r"\s*\bMigrated by ENF_MIGR on \d{1,2}/\d{1,2}/\d{4}\b\.?", re.I)
NO_WATER_NAME = re.compile(
    r"^(?:(?:un-?named|unknown|unk|none|no|n/?a|not\s+(?:known|applicable|stated))\b(?!.*\b(?:of|to)\b).*|"
    r"(?:the\s+)?(?:ground\s*water|groundwater|surface\s+waters?|waters?(?:\s+of\s+the\s+state)?|"
    r"(?:irrigation\s+|drainage\s+|road\s*side\s+|roadside\s+)?(?:ditch(?:es)?|canals?)|drainages?|wetlands?|creeks?|"
    r"rivers?|streams?|ponds?|lakes?|springs?|coulees?|sloughs?|wells?)|"
    r"(?:freshwater\s+)?(?:emergent\s+|forested\s+|scrub[-\s]shrub\s+|shrub\s+)?wetlands?|[\W_\d]*)$", re.I)

# ---------------------------------------------------------------- the words of a finding (module docstring)
RETOLD = re.compile(
    r"\b(?:complainants?|callers?|reporters?|rp'?s?|neighbou?rs?|residents?|landowners?|owners?|they|he|she|who|"
    r"county|sanitarian|warden|deputy|attorney|lawyer)\b[^.;]{0,40}?\b(?:stated|states|said|says|reported|reports|"
    r"indicated|indicates|alleged|alleges|claimed|claims|told|explained|believes?|thinks?|described|mentioned|"
    r"complained|called|admitted|informed)\b|\baccording\s+to\b|\bper\s+(?:the\s+)?(?:complainant|caller|rp|county)\b|"
    r"\balleg\w*\b", re.I)
NOT_DONE = re.compile(r"\b(?:will|would|should|shall|could|may|might|must|recommend\w*|suggest\w*|need\w*|plan\w*|"
                      r"propos\w*|consider\w*|intend\w*|to\s+be|if|whether|determine|assess\w*|verify|validate|"
                      r"confirm)\b", re.I)
# a violation letter or notice of violation; "VL" and "NOV" are the department's own abbreviations, read in capitals
# only and "NOV" never as the month: never before a day or a year, with or without a comma ("Nov. 12, 2005", "NOV
# 2004", "NOV, 2004"), and never after "in" or "of" ("closure letter in NOV.")
_LETTER = (r"(?:violation\s+letter|notice\s+of\s+violation|(?-i:VL)|"
           r"(?<!\bin\s)(?<!\bin\s\s)(?<!\bof\s)(?<!\bof\s\s)(?-i:NOV)(?!\.?,?\s*'?\d))")
VIOLATION_LETTER = re.compile(
    rf"\b(?:sent|issued|issues|wrote|mailed|signed)\b(?:\s+[\w'.-]+){{0,4}}?\s+(?:an?\s+|the\s+)?"
    rf"(?:(?:WQA|WQ|water\s+quality(?:\s+act)?)\s+)?{_LETTER}\b|"
    rf"\b{_LETTER}\b\s+(?:was\s+|were\s+)?(?:sent|issued|mailed)\b", re.I)
VIOLATION_FOUND = re.compile(
    r"\bviolations?\b(?:\s+[\w'.-]+){0,3}?\s+(?:was|were|has\s+been|have\s+been|had\s+been)\s+(?:observed|documented|"
    r"confirmed|found|identified|verified|noted)\b|\b(?:observed|documented|confirmed|found|identified|verified|"
    r"noted)\s+(?:an?\s+|the\s+|a\s+clear\s+)?(?:[\w'-]+\s+){0,2}?violations?\b", re.I)
DISCHARGE_SEEN = re.compile(
    r"\b(?:observed|documented|confirmed|verified|witnessed)\s+(?:an?\s+|the\s+)?(?:[\w'-]+\s+){0,2}?"
    r"discharg(?:e|es|ing)\b|\bdischarg(?:e|es)\b\s+(?:was|were|has\s+been|had\s+been)\s+(?:observed|documented|"
    r"confirmed|verified|witnessed)\b", re.I)
# what follows a discharge seen in its sentence that makes it no observation of a release: the discharge found
# stopped, said of the discharge itself ("observed that the discharge had stopped", "has since stopped", "had already
# stopped", "was no longer occurring"; never another's stop: "and the RP has stopped the pump"), or traced to another
# source ("was from a neighbor's septic", "VERIFIED DISCHARGE TO BE STORM WATER FROM PARKING AREA")
_OTHER_SOURCE = (r"septic|sewers?|sewage|storm\s*water|stormwater|storm\s+drains?|rain\w*|snow\s*melt|irrigation|"
                 r"springs?|ground\s*water|water\s+(?:lines?|mains?)|(?:another|other|a\s+different|a\s+separate)\s+"
                 r"(?:sources?|propert(?:y|ies)|facilit(?:y|ies)|operations?|sites?|part(?:y|ies)|locations?)")
DISCHARGE_STOPPED = re.compile(
    r"^\s*(?:(?:from|to|into|at|of|on|in)\s+(?:[\w'’.-]+\s+){0,4}?)?,?\s*(?:(?:but|and|which|that|it)\s+)*"
    r"(?:(?:(?:had|has|have|was|were|is)\s+)?(?:(?:already|since|now|been)\s+)*(?:stopped|ceased|ended|quit|halted|"
    r"dried\s+up)|(?:(?:had|has|was|were|is)\s+)?no\s+longer)\b|"
    r"^\s*(?:was\s+|were\s+)?to\s+be\s+(?:only\s+)?(?:storm|rain|clean|irrigation)", re.I)
DISCHARGE_ELSEWHERE = re.compile(
    r"\b(?:(?:was|were|is|are|came|comes|coming|originat\w*)\s+(?:[\w'-]+\s+){0,2}?from|(?:traced|attributed|due)"
    r"\s+to)\s+(?:(?:an?|the|its|their|his|her)\s+)?(?:[\w-]+(?:'s|’s|s')\s+)?(?:[\w-]+\s+)?"
    rf"(?:{_OTHER_SOURCE})\b", re.I)


def discharge_not(rest: str) -> bool:
    """The words after a discharge seen in its sentence find it stopped or from another source (DISCHARGE_STOPPED,
    DISCHARGE_ELSEWHERE)."""
    return bool(DISCHARGE_STOPPED.search(rest) or DISCHARGE_ELSEWHERE.search(rest))


class ReadError(ValueError):
    """A read refused: the saved records stay (state.room.last_failure)."""


class Transient(ReadError):
    """A read that failed on the way (the run's time limit, its request budget, a redirect, an answer cut short or no
    file at all): the file is asked for again at the next check."""


# what a released file can raise while it is opened or read: each is a refused read with fixed words (an encrypted
# member raises RuntimeError, a compression method the library lacks, such as deflate64, NotImplementedError)
FILE_ERRORS = (zipfile.BadZipFile, zipfile.LargeZipFile, KeyError, SyntaxError, EOFError, zlib.error, IndexError,
               ET.ParseError, NotImplementedError, RuntimeError, OSError, UnicodeDecodeError, ValueError,
               OverflowError, TypeError, AttributeError)


# ---------------------------------------------------------------- cells, days and clocks

def cell_text(v) -> str | None:
    """A cell as text: the workbook's escaped characters (_x000D_) decoded, line breaks kept as "\\n", the ends
    trimmed; None for an empty cell."""
    if v is None:
        return None
    t = re.sub(r"_x([0-9A-Fa-f]{4})_", lambda m: chr(int(m.group(1), 16)), str(v))
    t = t.replace("\r\n", "\n").replace("\r", "\n").strip()
    return t or None


def serial_parts(v) -> tuple[date | None, tuple[int, int] | None]:
    """(day, (hour, minute) or None) of an Excel day number ("46279.659027777801" is 2026-09-13 15:49); (None, None)
    for a cell that is no day number or a day before 1950 or after 2099. A clock that rounds to 24:00 is the next
    day's midnight, kept as a clock."""
    t = str(v or "").strip()
    if not re.fullmatch(r"\d{4,6}(?:\.\d+)?", t):
        return None, None
    try:
        whole, frac = divmod(float(t), 1)
        d = date(1899, 12, 30) + timedelta(days=int(whole))
    except (ValueError, OverflowError):
        return None, None
    if not 1950 <= d.year <= 2099:
        return None, None
    if not frac:
        return d, None
    mins = round(frac * 1440)
    if mins >= 1440:
        return d + timedelta(days=1), (0, 0)
    return d, divmod(mins, 60)


_MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
                                       "DEC"), 1)}


def observed_day(v, received: date | None) -> date | None:
    """The day of an OBSERVED_DT cell: "MM/DD/YYYY" (or M/D/YYYY), "DD-MON-YY" (the century that puts the day no later
    than the year after the received day; 2000s when no received day) or an Excel day number; None for anything else
    (a month, a year, a range, words)."""
    t = str(v or "").strip()
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    try:
        if m:
            d = date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
            return d if 1950 <= d.year <= 2099 else None
        m = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{2})", t)
        if m and m.group(2).upper() in _MONTHS:
            yy = int(m.group(3))
            limit = (received.year + 1) if received else 2099
            year = 2000 + yy if 2000 + yy <= limit else 1900 + yy
            return date(year, _MONTHS[m.group(2).upper()], int(m.group(1)))
    except ValueError:
        return None
    d, _ = serial_parts(t)
    return d


def local_iso(d: date | None, hm: tuple[int, int] | None) -> tuple[str | None, str | None]:
    """(ISO with Montana's offset, precision) of a day and an optional clock; fold 0 (a skipped clock keeps the
    standard offset, a repeated clock is the first)."""
    if d is None:
        return None, None
    if hm:
        return datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=TZ).isoformat(), "minute"
    return datetime(d.year, d.month, d.day, tzinfo=TZ).isoformat(), "day"


def received_day(row: dict) -> date | None:
    return serial_parts(row.get("RECEIVED_DT"))[0]


# ---------------------------------------------------------------- the workbook

def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    out: list[str] = []
    if "xl/sharedStrings.xml" not in z.namelist():
        return out
    with z.open("xl/sharedStrings.xml") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag == NS + "si":
                t = "".join(x.text or "" for x in el.iter(NS + "t"))
                if len(t) > MAX_CELL:
                    raise ReadError(f"the export holds a cell of {len(t)} characters, over the limit of {MAX_CELL}")
                out.append(t)
                el.clear()
                if len(out) > MAX_STRINGS:
                    raise ReadError(f"the export holds more than {MAX_STRINGS} shared strings")
    return out


def _sheets(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = []
    for s in wb.iter(NS + "sheet"):
        target = rels.get(s.get(RNS + "id"))
        if not target:
            continue
        t = target.lstrip("/")
        out.append((s.get("name"), t if t.startswith("xl/") else "xl/" + t))
    return out


_REF = re.compile(r"([A-Z]{1,3})([1-9]\d{0,6})")


def _col(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _rows(z: zipfile.ZipFile, path: str, ss: list[str]):
    """The rows of a sheet as lists (rows with no value skipped), bounded while they are parsed."""
    seen = 0
    with z.open(path) as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag != NS + "row":
                continue
            seen += 1
            if seen > MAX_ROWS:
                raise ReadError(f"the export's sheet holds more than {MAX_ROWS} rows")
            vals = {}
            for c in el.iter(NS + "c"):
                t, v = c.get("t"), c.find(NS + "v")
                ref = _REF.fullmatch(c.get("r") or "")
                if not ref or _col(ref.group(1)) >= MAX_COLUMNS:
                    raise ReadError("the export holds a cell with no readable reference")
                if t == "s" and v is not None:
                    if not re.fullmatch(r"\d{1,9}", (v.text or "").strip()) or int(v.text) >= len(ss):
                        raise ReadError("the export holds a cell whose shared string cannot be found")
                    val = ss[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(NS + "t"))
                else:
                    val = v.text if v is not None else None
                if val is not None and len(val) > MAX_CELL:
                    raise ReadError(f"the export holds a cell of {len(val)} characters, over the limit of {MAX_CELL}")
                if val is not None and str(val).strip() != "":
                    vals[_col(ref.group(1))] = str(val)
            el.clear()
            if vals:
                yield [vals.get(i) for i in range(max(vals) + 1)]


def _header(z: zipfile.ZipFile, path: str, ss: list[str]) -> list[str] | None:
    for values in _rows(z, path, ss):
        return [cell_text(h) or "" for h in values]
    return None


def is_candidate(row: dict) -> bool:
    return row.get("POLLUTANT_TYPE") == MANURE_TYPE or row.get("COMPLAINT_TYPE") in FEEDLOT_TYPES


def read_export(src, deadline: float | None = None) -> dict:
    """The candidate complaints of a workbook (a path, bytes or a binary file), from BACKFILL_FROM on, with the read's
    counts: {"complaints": {cvid: {"rows": [...]}}, "present": set of every CVID, "stats": {...}}. ReadError when the
    file cannot be read whole or fails a bound (module docstring)."""
    if isinstance(src, (bytes, bytearray)):
        src = io.BytesIO(src)
    try:
        z = zipfile.ZipFile(src)
    except FILE_ERRORS as e:
        raise ReadError("the export is not an xlsx workbook") from e
    try:
        with z:
            return _read(z, deadline)
    except ReadError:
        raise
    except FILE_ERRORS as e:
        raise ReadError("the export cannot be read whole: a damaged, encrypted or unsupported file") from e


def _read(z: zipfile.ZipFile, deadline: float | None) -> dict:
    expanded = sum(i.file_size for i in z.infolist())
    if expanded > MAX_UNZIPPED:
        raise ReadError(f"the export expands to {expanded} bytes, over the limit of {MAX_UNZIPPED}")
    ss = _shared_strings(z)
    sheet = head = None
    for name, path in _sheets(z):
        h = _header(z, path, ss)
        if h and all(c in h for c in REQUIRED):
            sheet, head = (name, path), h
            break
    if sheet is None:
        raise ReadError("the export has no sheet with the complaint columns: a changed file")
    stats = {"sheet": sheet[0], "columns": len(head), "header": head, "rows": 0, "long_rows": 0, "no_cvid": 0,
             "no_received_day": 0, "first_received": None, "last_received": None, "complaints": 0,
             "candidate_rows": 0, "candidate_complaints": 0, "filled": {c: 0 for c in NEEDED},
             "before_by_year": {}, "before": 0}
    cand: dict[str, list[dict]] = {}
    others: dict[str, list[dict]] = {}
    present: set[str] = set()
    rows = _rows(z, sheet[1], ss)
    next(rows, None)                                    # the header
    for values in rows:
        if deadline is not None and stats["rows"] % DEADLINE_EVERY == 0 and time.monotonic() > deadline:
            raise Transient("the run's time limit was reached while the export was read")
        stats["rows"] += 1
        if len(values) > len(head):
            stats["long_rows"] += 1
        row = {h: cell_text(values[i]) if i < len(values) else None for i, h in enumerate(head) if h}
        for c in NEEDED:
            if row.get(c):
                stats["filled"][c] += 1
        cvid = row.get("CVID")
        if not cvid:
            stats["no_cvid"] += 1
            continue
        present.add(cvid)
        day = received_day(row)
        if day is None:
            stats["no_received_day"] += 1
        else:
            iso = day.isoformat()
            stats["first_received"] = min(stats["first_received"] or iso, iso)
            stats["last_received"] = max(stats["last_received"] or iso, iso)
        if is_candidate(row):
            stats["candidate_rows"] += 1
            cand.setdefault(cvid, []).append(row)
    # a second pass for the candidate complaints' other rows (another pollutant of the same complaint): only their
    # rows are kept, never the whole sheet's
    rows = _rows(z, sheet[1], ss)
    next(rows, None)
    seen = 0
    for values in rows:
        seen += 1
        if deadline is not None and seen % DEADLINE_EVERY == 0 and time.monotonic() > deadline:
            raise Transient("the run's time limit was reached while the export was read")
        row = {h: cell_text(values[i]) if i < len(values) else None for i, h in enumerate(head) if h}
        if row.get("CVID") in cand and not is_candidate(row):
            others.setdefault(row["CVID"], []).append(row)
    # the candidate complaints, each with its candidate rows first (in the sheet's order) and then its other rows
    out: dict[str, dict] = {}
    for cvid, rs in cand.items():
        allrows = _distinct(rs + others.get(cvid, []))
        day = min((d for d in (received_day(r) for r in allrows) if d), default=None)
        if day is not None and day.isoformat() < BACKFILL_FROM:
            y = str(day.year)
            stats["before_by_year"][y] = stats["before_by_year"].get(y, 0) + 1
            stats["before"] += 1
            continue
        out[cvid] = {"rows": allrows}
    stats["complaints"] = len(present)
    stats["candidate_complaints"] = len(cand)
    stats["kept_complaints"] = len(out)
    stats["before_by_year"] = dict(sorted(stats["before_by_year"].items()))
    return {"complaints": out, "present": present, "stats": stats}


def _distinct(rows: list[dict]) -> list[dict]:
    """The rows in their order, each distinct row once."""
    seen, out = set(), []
    for r in rows:
        k = json.dumps(r, sort_keys=True)
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def export_member(zf: zipfile.ZipFile) -> zipfile.ZipInfo | None:
    """The member of a released zip that is a complaint export by its name (NAME on its base name), the newest by the
    day in its name; None when none is."""
    found = []
    for info in zf.infolist():
        base = re.split(r"[\\/]", info.filename)[-1]
        m = NAME.search(base)
        if m and not info.is_dir():
            found.append((m.group("day"), base, info))
    return max(found, key=lambda x: (x[0], x[1]))[2] if found else None


def member_bytes(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """A member read in memory by its name, held to MAX_MEMBER while it is expanded (ReadError past it)."""
    if info.file_size > MAX_MEMBER:
        raise ReadError(f"the release's workbook states {info.file_size} bytes, over the limit of {MAX_MEMBER}")
    buf, n = io.BytesIO(), 0
    try:
        with zf.open(info) as f:
            while True:
                piece = f.read(1 << 20)
                if not piece:
                    break
                n += len(piece)
                if n > MAX_MEMBER:
                    raise ReadError(f"the release's workbook passed {MAX_MEMBER} bytes while expanded")
                buf.write(piece)
    except ReadError:
        raise
    except FILE_ERRORS as e:
        raise ReadError("the release's workbook cannot be read: a damaged, encrypted or unsupported member") from e
    return buf.getvalue()


def workbook_of(path: Path, file_name: str) -> tuple[bytes | Path, str | None]:
    """(the workbook, the member's name or None) of a released file: the file itself when it is named as an export,
    else the export member of the zip it is. ReadError when it is neither."""
    if NAME.search(file_name):
        return path, None
    try:
        with zipfile.ZipFile(path) as zf:
            info = export_member(zf)
            if info is None:
                raise ReadError("the release holds no complaint export")
            return member_bytes(zf, info), re.split(r"[\\/]", info.filename)[-1]
    except ReadError:
        raise
    except FILE_ERRORS as e:
        raise ReadError("the release is not a zip file the reader can open") from e


# ---------------------------------------------------------------- the room's list

def parse_list(text: str) -> list[dict]:
    """The requests of a list answer: [{request_id, file_id, file_name, published, agencies, title}]. ReadError when
    the answer is not a JSON list of requests or holds the room's cap (LIST_CAP)."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ReadError("the room's list is not JSON") from e
    if not isinstance(data, list):
        raise ReadError("the room's list is not a list of requests")
    if len(data) >= LIST_CAP:
        raise ReadError(f"the room's search answered its cap of {LIST_CAP} requests: a search that no longer narrows")
    out = []
    for x in data:
        if not isinstance(x, dict):
            raise ReadError("the room's list holds an entry that is not a request")
        f = x.get("file") if isinstance(x.get("file"), dict) else {}
        fid, name = str(f.get("fileId") or "").strip(), str(f.get("fileName") or "").strip()
        rid = str(x.get("requestId") or "").strip()
        pub = str(x.get("publishedDate") or "").strip()
        ags = [a for a in (x.get("requestAgencies") or []) if isinstance(a, str)]
        if not (rid and re.fullmatch(r"\d{1,12}", fid) and name):
            continue
        out.append({"request_id": rid, "file_id": fid, "file_name": name, "published": pub, "agencies": ags,
                    "title": (x.get("requestTitle") or "").strip() if isinstance(x.get("requestTitle"), str) else None})
    return out


def name_day(name: str | None) -> str | None:
    """The export's day in a file name (NAME), as an ISO date ("20261015_Qry_ENF_Complaints.xlsx" -> "2026-10-15")."""
    m = NAME.search(name or "")
    if not m:
        return None
    d = m.group("day")
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


def candidates(entries: list[dict]) -> tuple[list[dict], list[dict]]:
    """(named exports, zips) of DEQ's requests in a list: a named export carries its day."""
    named, zips = [], []
    for e in entries:
        if not any(DEQ_AGENCY.match(a) for a in e["agencies"]):
            continue
        if NAME.search(e["file_name"]):
            named.append(dict(e, day=name_day(e["file_name"])))
        elif e["file_name"].lower().endswith(".zip"):
            zips.append(e)
    return named, zips


def _order(e: dict) -> tuple:
    return (e.get("day") or "", e.get("published") or "", int(e.get("file_id") or 0))


def zips_to_open(named: list[dict], zips: list[dict], state: dict) -> list[dict]:
    """The zips a run opens: posted after the newest named export and after the export last read, never opened
    before; the newest first, at most MAX_ZIPS."""
    known = max([e["published"] for e in named] + [(state.get("export") or {}).get("published") or ""], default="")
    seen = state.get("zips") or {}
    todo = [z for z in zips if z["file_id"] not in seen and z["published"] > known]
    return sorted(todo, key=lambda z: (z["published"], int(z["file_id"])), reverse=True)[:MAX_ZIPS]


def newest(named: list[dict], state: dict) -> dict | None:
    """The newest export the list names or an opened zip holds (module docstring), or None."""
    pool = list(named)
    for fid, z in (state.get("zips") or {}).items():
        if z.get("day"):
            pool.append({"request_id": z.get("request_id"), "file_id": fid, "file_name": z.get("file_name"),
                         "published": z.get("published"), "day": z["day"], "member": z.get("member")})
    return max(pool, key=_order) if pool else None


# ---------------------------------------------------------------- the network

def _sleep_or_stop(deadline: float) -> None:
    if time.monotonic() + PAUSE_S >= deadline:
        raise Transient("the run's time limit is reached")
    time.sleep(PAUSE_S)


def _get(url: str, counter: Requests, deadline: float, get=None, accept: str | None = None):
    _sleep_or_stop(deadline)
    if not counter.take():
        raise Transient("the run's request budget is spent")
    headers = dict(BROWSER_HEADERS, **({"Accept": accept} if accept else {}))
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers=headers,
                 timeout=(20, max(1.0, min(300.0, deadline - time.monotonic()))), stream=True, allow_redirects=False,
                 request_budget=counter)
    if r.is_redirect:
        r.close()
        raise Transient("the room answered with a redirect")
    try:
        r.raise_for_status()
    except requests.HTTPError:
        r.close()
        raise
    return r


def _stream(r, limit: int, deadline: float, write) -> int:
    try:
        try:
            stated = int(r.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            stated = 0
        if stated > limit:
            raise ReadError(f"an answer states {stated} bytes, over the limit of {limit}")
        n = 0
        for piece in r.iter_content(1 << 16):
            n += len(piece)
            if n > limit:
                raise ReadError(f"an answer passed {limit} bytes")
            if time.monotonic() > deadline:
                raise Transient("the run's time limit was reached while an answer was received")
            write(piece)
        if stated and n != stated:
            raise Transient(f"an answer ended after {n} of its {stated} bytes")
        return n
    finally:
        r.close()


def list_url() -> str:
    return LIST_URL + "?" + urlencode({"contentSearch": SEARCH, "publicDescription": ""})


def file_url(e: dict) -> str:
    return FILE_URL.format(name=quote(e["file_name"], safe=""), fid=e["file_id"])


def fetch_list(counter: Requests, deadline: float, get=None) -> tuple[list[dict], int]:
    r = _get(list_url(), counter, deadline, get, accept="application/json")
    buf = bytearray()
    n = _stream(r, MAX_LIST_BYTES, deadline, buf.extend)
    try:
        text = bytes(buf).decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("the room's list is not text") from e
    return parse_list(text), n


def fetch_file(e: dict, dest: Path, counter: Requests, deadline: float, get=None) -> int:
    r = _get(file_url(e), counter, deadline, get)
    with open(dest, "wb") as f:
        n = _stream(r, MAX_BYTES, deadline, f.write)
    with open(dest, "rb") as f:
        if f.read(2) != b"PK":
            raise Transient("the room did not answer with a workbook or a zip")
    return n


# ---------------------------------------------------------------- checks and the state

def check_read(state: dict, read: dict) -> None:
    """ReadError (the saved records stay) when the read is short of, older than or lighter than the last good one
    (module docstring)."""
    st = read["stats"]
    prev = (state.get("export") or {}).get("stats") or {}
    if not st["rows"] or not st["candidate_complaints"]:
        raise ReadError("the export holds no complaint about manure or a feedlot: a damaged file")
    for k, what in (("rows", "rows"), ("candidate_complaints", "candidate complaints")):
        if prev.get(k) and st[k] < SHORT_SHARE * prev[k]:
            raise ReadError(f"the export holds {st[k]} {what} where the last read held {prev[k]}: a short file")
    listed = [k for k, c in (state.get("complaints") or {}).items()
              if not c.get("gone_at") and not c.get("refiled_at")]
    if listed and st["kept_complaints"] < SHORT_SHARE * len(listed):
        raise ReadError(f"the export holds {st['kept_complaints']} candidate complaints from 2000 where "
                        f"{len(listed)} are saved: a short file")
    if prev.get("last_received") and (st.get("last_received") or "") < prev["last_received"]:
        raise ReadError(f"the export's newest complaint was received {st.get('last_received')}, before the last "
                        f"read's {prev['last_received']}: an older file")
    empty = [c for c in NEEDED if not st["filled"].get(c)]
    if empty:
        raise ReadError(f"the export's columns {', '.join(empty)} hold no value: cells lost")
    was = prev.get("filled") or {}
    if prev.get("rows") and was:
        lost = [c for c in NEEDED if was.get(c) and st["filled"].get(c, 0) / st["rows"]
                < SHORT_SHARE * was[c] / prev["rows"]]
        if lost:
            raise ReadError(f"the export's columns {', '.join(lost)} are filled on fewer rows than the last read's: "
                            "cells lost")


EXPORT_KEYS = ("request_id", "file_id", "file_name", "member", "day", "published")


def fold(state: dict, read: dict, export: dict, at: str) -> dict:
    """Merge a good read (check_read first); returns {"added", "updated", "gone", "refiled", "unselected"}. Nothing
    saved is deleted: a CVID the export no longer holds is marked with the day of that export (gone_day); one it holds
    under another pollutant or type keeps its saved rows, marked the same way (refiled_day); one whose newer rows the
    selection leaves out where its saved rows were kept (a rewritten text, another type) keeps those saved rows, the
    export they came from and the day of the export that changed them (kept: rows, export, read_at, until_day). Each
    CVID keeps the identity of the export it was last read from (export)."""
    check_read(state, read)
    saved = state.setdefault("complaints", {})
    out = {"added": 0, "updated": 0, "gone": 0, "refiled": [], "unselected": []}
    ident = {k: export.get(k) for k in EXPORT_KEYS}
    for cvid, c in read["complaints"].items():
        r = saved.get(cvid)
        if r is None:
            r = saved[cvid] = {"first_seen_at": at}
            out["added"] += 1
        elif r.get("rows") != c["rows"]:
            out["updated"] += 1
            if classify(c["rows"])[0] in KEPT:
                r.pop("kept", None)
            elif not r.get("kept") and classify(r["rows"])[0] in KEPT:
                # the newer rows take a kept complaint out of the selection: its record stays as it was
                r["kept"] = {"rows": r["rows"], "export": r.get("export"), "read_at": r.get("last_seen_at"),
                             "until_day": export["day"]}
                out["unselected"].append(cvid)
        r["rows"] = c["rows"]
        r["export_day"] = export["day"]
        r["export"] = ident
        r["last_seen_at"] = at
        for k in ("gone_at", "gone_day", "refiled_at", "refiled_day"):
            r.pop(k, None)
    for cvid in list(saved):
        if cvid in read["complaints"]:
            continue
        r = saved[cvid]
        if cvid in read["present"]:
            # still in the export with no candidate row: DEQ refiled its pollutant or type; the record stays
            r.pop("gone_at", None)
            r.pop("gone_day", None)
            if not r.get("refiled_at"):
                r["refiled_at"], r["refiled_day"] = at, export["day"]
                out["refiled"].append(cvid)
        elif not r.get("gone_at"):
            r["gone_at"], r["gone_day"] = at, export["day"]
            out["gone"] += 1
    stats = dict(read["stats"])
    stats.pop("header", None)
    state["export"] = {**{k: export.get(k) for k in ("request_id", "file_id", "file_name", "member", "day",
                                                       "published", "bytes")},
                       "read_at": at, "stats": stats, "header": read["stats"].get("header")}
    return out


# ---------------------------------------------------------------- selection, finding, water

def _texts(rows: list[dict]) -> list[str]:
    """The complaint's own words: its DESCRIPTION and its rows' POLLUTANT_COMMENTS without the Water Body lines and the
    2002 migration notes, each distinct text once."""
    out = []
    for r in rows:
        for k in ("DESCRIPTION", "POLLUTANT_COMMENTS"):
            t = r.get(k) or ""
            if k == "POLLUTANT_COMMENTS":
                t = MIGRATED.sub("", WATER_BODY_LINE.sub("", t)).strip(" .\n")
            if t and t not in out:
                out.append(t)
    return out


def _named(text: str) -> str | None:
    """The first word of a text that names manure or livestock (MANURE, LIVESTOCK, the shared ANIMAL_WORDS), or None."""
    m = MANURE.search(text) or LIVESTOCK.search(text)
    if m:
        return m.group(0)
    return next((m.group(0) for rx in S.ANIMAL_WORDS.values() for m in [rx.search(text)] if m), None)


def _first(rx: re.Pattern, text: str) -> re.Match | None:
    """The first match of rx in text that neither a negation earlier in its clause ("There are no septic systems or dog
    walking areas") nor a smell ("smells of sewage") governs (NEGATED, AS_A_SMELL)."""
    for m in rx.finditer(text):
        before = re.split(r"[.;\n]", text[max(0, m.start() - 80):m.start()])[-1]
        if NEGATED.search(before) or AS_A_SMELL.search(before):
            continue
        return m
    return None


def left_the_farm(text: str) -> str | None:
    """The sentence that says waste left the farm, or None: waste, manure, spray, liquid or runoff (WASTE_CARRIED)
    drifting ("drift from the sprinkler gun is coming onto their property"; never smoke or dust) or carried onto
    someone's land or a road ("The rain is causing the waste to go onto road"); never a smell drifting or carried there
    ("Hog odor drifts onto their property", "the manure smell drifts onto the road": SMELL_OF), nor a visitor ("welcome
    to come onto his property")."""
    for c in S.clauses(text):
        moved = WASTE_CARRIED.search(SMELL_OF.sub(" ", c))
        if DRIFT.search(c) and moved and not SMOKE_OR_DUST.search(c):
            return c
        if CARRIED_ONTO.search(c) and moved:
            return c
    return None


def _word(m: re.Match | None) -> str | None:
    return m.group(0) if m else None


def cafo_permit(rows: list[dict], *texts: str) -> str | None:
    """The first CAFO general permit number (CAFO_PERMIT) a row's PERMIT or FACILITY or the given texts cite, as
    written, or None."""
    for t in [r.get(c) or "" for r in rows for c in ("PERMIT", "FACILITY")] + list(texts):
        m = CAFO_PERMIT.search(t)
        if m:
            return m.group(0)
    return None


def classify(rows: list[dict]) -> tuple[str, str | None]:
    """(class, the words that decided it) of a candidate complaint's rows (module docstring, Selection): a class of
    KEPT or of LEFT_OUT. The complaint's own words decide; the department's own texts also tie it by manure or an
    operation word of LIVESTOCK ("It is a permitted CAFO site"), and a CAFO general permit number cited in a row ties
    it as a feedlot type does; a name (the site's, the responsible party's) never ties. A farm's own complaint (a
    feedlot type, a CAFO permit number, or an animal farm or ranch named as the source: "R.P. operates a commercial
    turkey farm") is never left out as slaughter or processing: its butchering waste is farm waste."""
    own = PLACE.sub(" ", "\n".join(_texts(rows)))
    first = rows[0]
    deq = PLACE.sub(" ", "\n".join(first.get(c) or "" for c, _ in DEQ_TEXTS))
    typed = any(r.get("COMPLAINT_TYPE") in FEEDLOT_TYPES for r in rows)
    manure_typed = any(r.get("POLLUTANT_TYPE") == MANURE_TYPE for r in rows)
    permit = cafo_permit(rows, own, deq)
    farm = typed or permit or OPERATION.search(own) or OPERATION.search(deq)
    deq_tie = _word(MANURE.search(deq) or LIVESTOCK.search(deq))
    livestock = _word(LIVESTOCK.search(own)) or next((m.group(0) for rx in S.ANIMAL_WORDS.values()
                                                       for m in [rx.search(own)] if m), None)
    # a pet that names the manure's animal ("dog manure"): every manure word of the complaint is that pet's unless it
    # names livestock too
    pet_manure = _first(PET_MANURE, own)
    if pet_manure and not livestock and not deq_tie:
        return "pet_or_human_waste", pet_manure.group(0)
    named = _word(MANURE.search(own)) or livestock or deq_tie
    # a slaughter or processing context unties an animal word ("number of cattle processed weekly at the plant"):
    # manure, a farm (feedlot type, CAFO permit number, operation word) or the department's livestock word still ties
    slaughter = _first(SLAUGHTER, own)
    if named and slaughter and not (MANURE.search(own) or MANURE.search(deq) or LIVESTOCK.search(deq) or farm):
        return "slaughter_or_processing", slaughter.group(0)
    pet = _first(PET_OR_HUMAN, own)
    animals = _word(ANIMALS.search(DEAD_PHRASE.sub(" ", own))) if manure_typed and not pet and not named else None
    if not named and not animals:
        for cls, rx in (("fertilizer", FERTILIZER), ("pet_or_human_waste", PET_OR_HUMAN),
                        ("septic_or_sewage", SEPTIC), ("chemicals", CHEMICALS), ("milk", MILK),
                        ("slaughter_or_processing", SLAUGHTER)):
            if cls == "slaughter_or_processing" and farm:
                continue
            m = _first(rx, own)
            if m:
                return cls, m.group(0)
    moved = left_the_farm(own)
    if not (WATER_WORDS.search(own) or RELEASE_WORDS.search(own) or moved):
        for cls, rx in (("odour_only", ODOUR), ("flies_only", FLIES), ("dust_only", DUST)):
            if rx.search(own):
                return cls, _word(rx.search(own))
    if DEAD.search(own) and not WASTE.search(own):
        # dead animals alone: the complaint's words, the dead animals taken out (DEAD_PHRASE), name no livestock and no
        # animals of a manure complaint, and say no waste left the farm
        rest = DEAD_PHRASE.sub(" ", own)
        if not (_named(rest) or moved or (manure_typed and ANIMALS.search(rest))):
            return "dead_animals_alone", _word(DEAD.search(own))
    if MANURE.search(own):
        return "manure_named", _word(MANURE.search(own))
    if named:
        return "livestock_named", named
    if animals:
        return "animals_named", animals
    if typed:
        return "feedlot_type", next(r.get("COMPLAINT_TYPE") for r in rows if r.get("COMPLAINT_TYPE") in FEEDLOT_TYPES)
    if permit:
        return "feedlot_type", permit
    return "no_livestock_waste_named", None


INITIALS = re.compile(r"\b(?:[A-Za-z]\.){2,}")


def sentences(text: str | None) -> list[str]:
    """The sentences of a text by the shared sentence cutter (ia_dnr_focomp_spills.clauses), with initials written
    with full stops ("R.P.", "F.I.") read as one word: the cut is made on a copy with those full stops masked, and
    each sentence is taken from the text as written."""
    t = str(text or "")
    masked = INITIALS.sub(lambda m: m.group(0).replace(".", "_"), t)
    out, at = [], 0
    for c in S.clauses(masked):
        i = masked.find(c, at)
        if i < 0:                       # never expected: the cutter returns pieces of its text
            return S.clauses(t)
        out.append(t[i:i + len(c)])
        at = i + len(c)
    return out


def deq_sentences(row: dict) -> list[tuple[str, str]]:
    """(label, sentence) of DEQ's own texts (DEQ_TEXTS), each sentence once, those that retell another's account
    (RETOLD) left out."""
    out, seen = [], set()
    for col, label in DEQ_TEXTS:
        for s in sentences(row.get(col)):
            if s in seen or RETOLD.search(s):
                continue
            seen.add(s)
            out.append((label, s))
    return out


def _clean_before(sentence: str, start: int) -> bool:
    """No negation, hedge, future or advice word before a finding in its sentence."""
    before = sentence[:start]
    return not (S.NEGATION.search(before) or S.HEDGE.search(before) or NOT_DONE.search(before))


def finding_in(row: dict) -> tuple[str, str, str] | None:
    """(rule, label, sentence) of the first finding in DEQ's texts (module docstring, What a record is), or None."""
    status = (row.get("STATUS_TYP") or "").strip()
    sents = deq_sentences(row)
    if status != NO_VIOLATION_STATUS:
        for rule, rx in (("violation_letter", VIOLATION_LETTER), ("violation_found", VIOLATION_FOUND)):
            for label, s in sents:
                m = rx.search(s)
                if m and _clean_before(s, m.start()) and not S.HEDGE.search(m.group(0)) and \
                        not S.NEGATION.search(m.group(0)):
                    return rule, label, s
    for label, s in sents:
        m = DISCHARGE_SEEN.search(s)
        if m and _clean_before(s, m.start()) and not S.HEDGE.search(m.group(0)) and \
                not S.NEGATION.search(m.group(0)) and not discharge_not(s[m.end():]):
            return "discharge_seen", label, s
    if status != NO_VIOLATION_STATUS and sents:
        w = S.water_reached([], [s for _, s in sents])
        if w["answer"] == "yes" and w.get("words"):
            for label, s in sents:
                if s in w["words"] and WASTE.search(s) and not S.NEGATION.search(s) and not S.HEDGE.search(s):
                    return "release_seen", label, s
    return None


def self_report(rows: list[dict]) -> str | None:
    """The field that says the party responsible reported its own release (module docstring, What a record is),
    quoted, or None: a row's COMPLAINANT "SELF REPORT". The description's words never decide it ("has been asked to
    self-report", "The contractor was notified to self-report the incident")."""
    for r in rows:
        v = (r.get("COMPLAINANT") or "").strip()
        if SELF_REPORT.fullmatch(v):
            return f'COMPLAINANT: "{v}"'
    return None


def record_kind(rows: list[dict]) -> tuple[str, str, str, str | None]:
    """(farm.record_kind, case, raw.record_kind_basis, finding rule or None): the department's own finding
    ("department_finding"), the party's report of its own release ("self_report"), or anyone else's account
    ("complaint")."""
    found = finding_in(rows[0])
    if found:
        return "agency_record", "department_finding", f"the department's {found[1][4:]}: \"{found[2]}\"", found[0]
    said = self_report(rows)
    if said:
        return "agency_record", "self_report", f"{SELF_REPORT_BASIS}: {said}", None
    return "complaint", "complaint", COMPLAINT_BASIS, None


def water_name(rows: list[dict], farm_rows: list[dict]) -> str | None:
    """The water's name from DEQ's fields (module docstring, Water reached), or None."""
    for r in farm_rows + rows:
        nw = (r.get("NEAR_WATER") or "").strip()
        if nw and not NO_WATER_NAME.fullmatch(nw):
            return nw
    for r in farm_rows + rows:
        for m in WATER_BODY_LINE.finditer(r.get("POLLUTANT_COMMENTS") or ""):
            w = m.group("w").strip()
            if w and not NO_WATER_NAME.fullmatch(w):
                return w
    return None


# a "yes" of the shared rules over a text stands only where none of its quoted sentences holds a future, a condition, a
# doubt or a concern, or names sediment (yes_fails): the rules were written for spill records, and a
# complaint tells what may happen ("will eventually run into the creek"), what no one saw ("was unable to observe if
# waste has entered the pond") and what is unsure ("unsure if pollution reaches the river")
YES_FAILS = re.compile(r"\b(?:will|would|could|may|might|if|whether|unsure|unable|concern\w*|worr\w*|fears?|feared|"
                       r"potential\w*|possibl[ey]|eventually|threat\w*|sediment)\b", re.I)


def yes_fails(words: str | None) -> str | None:
    """The word that sets a "yes" aside (YES_FAILS), or None."""
    m = YES_FAILS.search(words or "")
    return m.group(0) if m else None


# a statement that it is not known whether waste reached a water: an unknown or doubt word in a sentence that names a
# water ("It is not known whether the creek was reached.", "Also unknown if any of the contents discharged into the
# river"); an unknown amount, name, cause, source or time is no such statement ("An unknown amount entered Example
# Creek")
UNKNOWN_REACH = re.compile(
    r"\b(?:(?:unknown|unsure|uncertain|unclear|undetermined)(?!\s+(?:(?:of|about|as\s+to)\s+(?:the\s+)?)?(?:amount|"
    r"quantity|volume|number|gallons?|name|cause|source|reason|time|date|duration|origin|how\s+(?:much|many|long))\b)|"
    r"not\s+(?:yet\s+)?(?:known|certain|clear|sure|determined|confirmed|verified|established)|"
    r"(?:has|have|had)\s+not\s+(?:yet\s+)?been\s+(?:determined|confirmed|verified|established)|"
    r"unable\s+to\s+(?:determine|tell|confirm|verify|see|observe|say)|"
    r"(?:can\s*not|can't|could\s+not|couldn't)\s+(?:be\s+)?(?:determined?|tell|confirm(?:ed)?|verif(?:y|ied)|say)|"
    r"(?:do|does|did)\s+not\s+know|(?:don't|doesn't|didn't)\s+know)", re.I)


def unknown_reach(texts: list[str]) -> str | None:
    """The first sentence of the texts that says it is not known whether waste reached a water (UNKNOWN_REACH beside
    WATER_WORDS), or None."""
    for t in texts:
        for s in sentences(t):
            if UNKNOWN_REACH.search(s) and WATER_WORDS.search(s):
                return s
    return None


def water_answer(rows: list[dict], farm_rows: list[dict], case: str) -> dict:
    """{answer, words, waterbody_text, said_by, hedged_words, set_aside} by the rules of the module docstring (Water
    reached): a complaint is "not stated"; a record of the department's own finding takes the department's own words
    only; a party's report of its own release takes the department's words, then the party's own words, then IMPACT_TO
    (the party's report as the department coded it) unless the words leave it unknown or uncertain."""
    blank = {"answer": "not stated", "words": None, "waterbody_text": None, "said_by": None, "set_aside": []}
    if case == "complaint":
        return blank
    hedged, set_aside = [], []
    first = rows[0]
    own = [first.get("DESCRIPTION")] if case == "self_report" and first.get("DESCRIPTION") else []
    impact = case == "self_report" and any((r.get("IMPACT_TO") or "").strip().lower() == "surface water"
                                           for r in farm_rows)
    deq_texts = [s for _, s in deq_sentences(first)]
    if case == "self_report":
        # the party's report or the department's words leave open whether waste reached a water: not stated, whatever
        # IMPACT_TO or another sentence says
        doubt = unknown_reach(deq_texts + own)
        if doubt:
            return {**blank, "hedged_words": doubt, "set_aside": []}
    for said_by, texts in (("deq", deq_texts), ("description", own)):
        if not texts:
            continue
        w = S.water_reached([], texts)
        if w["answer"] == "yes" and yes_fails(w.get("words")):
            set_aside.append({"words": w["words"], "word": yes_fails(w["words"]), "said_by": said_by})
            hedged.append(w["words"])
            continue
        if w["answer"] == "yes":
            return {**w, "said_by": said_by, "set_aside": set_aside}
        if w["answer"] == "no":
            if impact:
                # the party's coded medium and the words disagree: not stated, both kept
                hedged.append(w["words"])
                continue
            return {**w, "said_by": said_by, "set_aside": set_aside}
        if w.get("hedged_words"):
            hedged.append(w["hedged_words"])
    if impact and not hedged:
        return {"answer": "yes", "words": 'IMPACT_TO: "Surface Water"', "waterbody_text": None, "said_by": "IMPACT_TO",
                "set_aside": set_aside}
    return {**blank, "hedged_words": " ".join(dict.fromkeys(hedged)) or None, "set_aside": set_aside}


# ---------------------------------------------------------------- records

def _county(v: str | None) -> str | None:
    c = re.sub(r"\s+", " ", v or "").strip()
    if not c:
        return None
    c = " ".join(w if w.lower() not in ("and", "of") else w.lower() for w in c.title().split())
    c = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), c)          # MCCONE -> McCone
    return c if re.search(r"\bcounty$", c, re.I) else f"{c} County"


_OUTLINE: dict = {}


def _outline():
    if "MT" not in _OUTLINE:
        try:
            from ingest import waters_extra as WX
            from ingest import waters_from_nhd as WFN
            _OUTLINE["MT"] = WFN.read_state_outlines({"MT"}, zip_path=WX.states_zip(download=False)).get("MT")
        except Exception:                   # no outline file here: the box alone, and the status build checks again
            _OUTLINE["MT"] = None
    return _OUTLINE["MT"]


def point(row: dict) -> tuple[float | None, float | None]:
    """LATITUDE and LONGITUDE as given, only inside Montana (MONTANA_BOX, then its outline where the file is here)."""
    try:
        lat, lon = float(row.get("LATITUDE") or ""), float(row.get("LONGITUDE") or "")
    except ValueError:
        return None, None
    x0, y0, x1, y1 = MONTANA_BOX
    if not (x0 <= lon <= x1 and y0 <= lat <= y1):
        return None, None
    g = _outline()
    if g is not None:
        from build import provisional_outfalls as P
        if P.coord_problem(lat, lon, "MT", {"MT": g}) is not None:
            return None, None
    return lat, lon


def quantity(farm_rows: list[dict]) -> dict:
    """{quantity_as_written, volume_gal, volume_text, estimate_flag} of the first farm row whose amount is a number
    above zero in an amount's unit (QUANTITY_UNITS); {} when none."""
    for r in farm_rows:
        amt, unit = (r.get("POLLUTANT_AMT") or "").strip(), re.sub(r"\s+", " ", r.get("POLLUTANT_UNIT") or "").strip()
        try:
            n = float(amt.replace(",", ""))
        except ValueError:
            continue
        if n <= 0 or unit.upper() not in QUANTITY_UNITS:
            continue
        q = f"{amt} {unit}"
        out = {"quantity_as_written": q}
        if QUANTITY_UNITS[unit.upper()] == "GALLONS":
            gal, flag = parse_volume_gal(f"{amt} gallons")
            if gal:
                out.update(volume_gal=gal, volume_text=q, estimate_flag=flag)
        return out
    return {}


def _distinct_values(rows: list[dict], col: str) -> list[str]:
    return list(dict.fromkeys(r[col] for r in rows if r.get(col)))


def animal_of(comments: list[str], party: str | None, site: str | None, description: str | None) -> tuple[str,
                                                                                                         str | None]:
    """(farm.animal, farm.animal_basis) by the shared rule (ia_dnr_focomp_spills.animal_of) on the pollutant comments,
    the description, the responsible party and the site's name, each read with the animal words that name a place
    taken out (PLACE: "Cow Creek Ranch", "113 Fox Farm Rd"); a basis that quotes the comments or a name quotes them as
    written."""
    def bare(v: str | None) -> str | None:
        return PLACE.sub(" ", v) if v else v
    material = "; ".join(dict.fromkeys(comments)) or None
    animal, basis = S.animal_of(bare(material), bare(party), bare(site), [bare(description)] if description else None)
    if basis:
        for label, text in (("the material", material), ("the responsible party", party), ("the site's name", site)):
            if text and basis == f'{label}: "{bare(text)}"':
                basis = f'{label}: "{text}"'
        # the labels the site knows (lib/farm.ts ANIMAL_BASIS_LABELS): the pollutant comments describe the material,
        # the complaint's description is the narrative; the responsible party and the site's name keep theirs
        basis = basis.replace("the incident statement", "the narrative", 1)
    return animal, basis


def make_record(cvid: str, saved: dict, export: dict, at: str) -> dict:
    """The record of a saved complaint; it cites the export it was last read from (saved["export"]; the state's export
    for a complaint saved before that was kept)."""
    export = saved.get("export") or export
    rows = saved["rows"]
    first = rows[0]
    farm_rows = [r for r in rows if r.get("POLLUTANT_TYPE") == MANURE_TYPE] or rows
    cls, cls_words = classify(rows)
    rday, rhm = serial_parts(first.get("RECEIVED_DT"))
    reported, rp = local_iso(rday, rhm)
    oday = observed_day(first.get("OBSERVED_DT"), rday)
    # a day observed after the day received is no start of the release (raw.observed_note)
    later = bool(rday and oday and oday > rday)
    started, sp = local_iso(None if later else oday, None)
    kind, case, basis, rule = record_kind(rows)
    w = water_answer(rows, farm_rows, case)
    name = water_name(rows, farm_rows) or (w.get("waterbody_text") if w["answer"] == "yes" else None)
    materials = _distinct_values(farm_rows, "POLLUTANT_TYPE")
    material = "; ".join(materials) or None
    q = quantity(farm_rows)
    comments = [c for c in (MIGRATED.sub("", WATER_BODY_LINE.sub("", r.get("POLLUTANT_COMMENTS") or "")).strip(" .\n")
                            for r in farm_rows) if c]
    parties = _distinct_values(rows, "RESP_PARTY")
    animal, animal_basis = animal_of(comments, parties[0] if parties else None, first.get("SITE_NAME"),
                                     first.get("DESCRIPTION"))
    farm = {"record_kind": kind, "animal": animal, "water_reached": w["answer"]}
    if material:
        farm["material_as_written"] = material
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w["answer"] == "yes" and w.get("words"):
        farm["water_reached_words"] = w["words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if first.get("SITE_NAME"):
        farm["facility_as_written"] = first["SITE_NAME"]
    if first.get("STATUS_TYP"):
        farm["case_status_as_written"] = first["STATUS_TYP"]
    lat, lon = point(first)
    other_rows = [{k: v for k, v in r.items() if v != first.get(k)} for r in rows[1:]]
    for r, d in zip(rows[1:], other_rows):
        for k in first:
            if k not in r and first.get(k) is not None:
                d[k] = None
    raw = {"cvid": cvid, "state": "MT", "county": _county(first.get("COUNTY")),
           "county_as_written": first.get("COUNTY"),
           "location": first.get("LOCATION"), "city": first.get("CITY"), "site_name": first.get("SITE_NAME"),
           "complaint_type": first.get("COMPLAINT_TYPE"), "pollutant_types": _distinct_values(rows, "POLLUTANT_TYPE"),
           "impact_to": _distinct_values(farm_rows, "IMPACT_TO"),
           "description": first.get("DESCRIPTION"), "description_label": DESCRIPTION_LABEL,
           "deq_text_label": DEQ_LABEL, "closure_comments": first.get("CLOSURE_COMMENTS"),
           "cleanup_summary": first.get("CLEANUP_SUMMARY"), "action_taken": first.get("ACTION_TAKEN"),
           "status": first.get("STATUS_TYP"), "closed_day": (serial_parts(first.get("CLOSED_DT"))[0] or None),
           "violation_list": first.get("VIOLATION_LIST"), "file_code": first.get("FILE_CODE"),
           "related_case_fid": first.get("RELATED CASE FID"),
           "complainants": _distinct_values(rows, "COMPLAINANT"), "anonymous": _distinct_values(rows, "ANONYMOUS"),
           "responsible_parties": parties, "site_contacts": _distinct_values(rows, "SITE_CONTACT"),
           "permits": _distinct_values(rows, "PERMIT"), "facility_numbers": _distinct_values(rows, "FACILITY"),
           "site_ids": _distinct_values(rows, "SITE_ID"),
           "record_kind_basis": basis, "record_note": RECORD_NOTE, "selection": {"class": cls, "words": cls_words},
           "time_zone": TZ_NAME, "time_note": TIME_NOTE, "date_basis": DATE_BASIS,
           "reported_precision": rp, "started_precision": sp, "observed_as_written": first.get("OBSERVED_DT"),
           "row": first,
           "export": {k: export.get(k) for k in EXPORT_KEYS},
           "file_url": file_url(export) if export.get("file_id") and export.get("file_name") else None,
           "lookup": (f"the reading room ({ROOM_URL}), request {export.get('request_id')}, file "
                      f"{export.get('member') or export.get('file_name')}, CVID {cvid}"),
           "first_seen_at": saved.get("first_seen_at"), "last_seen_in_export": saved.get("export_day"),
           "_read_at": saved.get("last_seen_at") or at}
    if raw["closed_day"]:
        raw["closed_day"] = raw["closed_day"].isoformat()
    if other_rows:
        raw["other_rows"] = other_rows
    raw["record_kind_case"] = case
    if rule:
        raw["finding_rule"] = rule
    imp = _distinct_values(farm_rows, "IMPACT_TO")
    if imp:
        # the intake's coded medium as written: the complainant's account on a complaint and on a record of the
        # department's own finding, the party's own report on a self report
        raw["impact_to_words"] = "; ".join(f'IMPACT_TO: "{v}"' for v in imp)
        if case != "self_report":
            raw["intake_note"] = INTAKE_NOTE
    if started:
        raw["started_basis"] = "observed"
    if later:
        raw["observed_note"] = OBSERVED_NOTE
    if animal == "not stated":
        fur = FUR_ANIMAL.search(PLACE.sub(" ", "\n".join(_texts(rows))))
        if fur:
            raw["animal_as_written"] = fur.group(0)
    if lat is not None:
        raw["coord_note"] = COORD_NOTE
    if w["answer"] == "no" and w.get("words"):
        who = "the department's text" if w.get("said_by") == "deq" else "the party's own report"
        raw["_no_water_reason"] = f'{who} says: "{w["words"]}"'
    elif w["answer"] == "not stated" and w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if w.get("set_aside"):
        raw["yes_set_aside"] = w["set_aside"]
    if w["answer"] == "yes":
        raw["water_reached_said_by"] = {"IMPACT_TO": "the export's IMPACT_TO column", "deq": "the department's text",
                                        "description": "the party's own report, as the department recorded it"}[
            w["said_by"]]
    if saved.get("gone_at"):
        # the day of the export that no longer holds it, and the day of the read
        raw["no_longer_listed_since"] = saved.get("gone_day") or saved["gone_at"][:10]
        raw["no_longer_listed_read_at"] = saved["gone_at"]
    if saved.get("refiled_at"):
        raw["no_longer_a_candidate_since"] = saved.get("refiled_day") or saved["refiled_at"][:10]
        raw["refiled_note"] = REFILED_NOTE
    if saved.get("unselected_day"):
        raw["no_longer_selected_since"] = saved["unselected_day"]
        raw["no_longer_selected_note"] = UNSELECTED_NOTE
    return event(source_id=SOURCE_ID, source_record_id=cvid, event_type="farm_release", status="unknown",
                 waterbody_text=name, lat=lat, lon=lon, coord_source="source" if lat is not None else None,
                 started_at=started, ended_at=None, time_precision="day" if "day" in (rp, sp) else (rp or sp),
                 reported_at=reported, published_at=None, source_updated_at=None,
                 fetched_at=saved.get("last_seen_at") or at, material=material, volume_gal=q.get("volume_gal"),
                 volume_text=q.get("volume_text"), estimate_flag=q.get("estimate_flag") or "unknown",
                 authority=AUTHORITY, advice_text=None, source_url=ROOM_URL, raw=raw,
                 parse_error=None if reported else "no RECEIVED_DT the reader can read", farm=farm)


def shown(saved: dict) -> dict | None:
    """The saved complaint as its record shows it: its rows where the selection keeps them; else, where a newer export
    took a kept complaint out of the selection (fold: kept), its earlier rows, the export they came from and the day of
    the export that changed them (unselected_day); None where neither is kept."""
    if classify(saved["rows"])[0] in KEPT:
        return saved
    k = saved.get("kept")
    if k and classify(k["rows"])[0] in KEPT:
        return {**saved, "rows": k["rows"], "export": k.get("export") or saved.get("export"),
                "last_seen_at": k.get("read_at") or saved.get("last_seen_at"), "unselected_day": k["until_day"]}
    return None


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved complaint the selection keeps, or kept before a newer export took it
    out (shown), the newest received first."""
    export = state.get("export") or {}
    out, by_reason = [], {c: 0 for c in LEFT_OUT}
    for cvid, saved in (state.get("complaints") or {}).items():
        view = shown(saved)
        if view is None:
            by_reason[classify(saved["rows"])[0]] += 1
            continue
        out.append(make_record(cvid, view, export, at))
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    kinds = [r["farm"]["record_kind"] for r in out]
    counts = {"records": len(out), "complaints": kinds.count("complaint"),
              "agency_records": kinds.count("agency_record"), "left_out_by_reason": by_reason,
              "by_year": {}, "water_reached": {}}
    for r in out:
        y = (r["reported_at"] or "")[:4]
        counts["by_year"][y] = counts["by_year"].get(y, 0) + 1
        a = r["farm"]["water_reached"]
        counts["water_reached"][a] = counts["water_reached"].get(a, 0) + 1
    counts["by_year"] = dict(sorted(counts["by_year"].items()))
    return out, counts


# ---------------------------------------------------------------- the run

def _hours_since(a: str | None, b: str) -> float:
    try:
        x = datetime.fromisoformat(str(a).replace("Z", "+00:00"))
        y = datetime.fromisoformat(str(b).replace("Z", "+00:00"))
    except ValueError:
        return float("inf")
    if x.tzinfo is None or y.tzinfo is None:
        return float("inf")
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def refused_key(e: dict) -> str:
    """A file's identity for the refused list: its file id, name and posting (a different file is a new one)."""
    return f"{e.get('file_id')}|{e.get('file_name')}|{e.get('published')}"


def check_room(state: dict, at: str, counter: Requests, deadline: float, tmp: Path, get=None,
               list_text: str | None = None) -> tuple[str, list[str]]:
    """One check of the room and, when it names a newer export, its read: (the note, the files refused). A file whose
    contents fail (not a workbook the reader can open, a bound, a check of check_read) is refused: it is remembered in
    state.room.refused (request, file id, name, posting, day, size, reason) and never asked for again, and the next
    newest export the room names is tried (at most MAX_FILES a run). A failure on the way (Transient, a network error)
    raises and folds nothing; the file is asked for at the next check."""
    room = state.setdefault("room", {})
    if list_text is None:
        entries, n = fetch_list(counter, deadline, get)
        room["list_bytes"] = n
    else:
        entries = parse_list(list_text)
    named, zips = candidates(entries)
    room["listed"] = sorted(({"request_id": e["request_id"], "file_id": e["file_id"], "file_name": e["file_name"],
                              "published": e["published"], "day": e.get("day")} for e in named + zips),
                            key=lambda e: (e["published"], int(e["file_id"])), reverse=True)
    refused = room.setdefault("refused", {})
    refusals: list[str] = []

    def refuse(e: dict, size, err: ReadError) -> None:
        refused[refused_key(e)] = {"request_id": e.get("request_id"), "file_id": e.get("file_id"),
                                   "file_name": e.get("file_name"), "published": e.get("published"),
                                   "day": e.get("day"), "bytes": size, "reason": error_text(err), "at": at}
        refusals.append(f"{e.get('request_id')} {e.get('file_name')} (file id {e.get('file_id')}): {error_text(err)}")

    opened: dict[str, Path] = {}
    zs = state.setdefault("zips", {})
    for z in zips_to_open(named, zips, state):
        dest = tmp / f"zip-{z['file_id']}.bin"
        fetch_file(z, dest, counter, deadline, get)
        try:
            try:
                with zipfile.ZipFile(dest) as zf:
                    info = export_member(zf)
            except FILE_ERRORS as e:
                raise ReadError("a released zip cannot be opened") from e
        except ReadError as e:
            zs[z["file_id"]] = {"request_id": z["request_id"], "file_name": z["file_name"],
                                "published": z["published"], "member": None, "day": None, "opened_at": at,
                                "refused": error_text(e)}
            continue
        base = re.split(r"[\\/]", info.filename)[-1] if info else None
        zs[z["file_id"]] = {"request_id": z["request_id"], "file_name": z["file_name"], "published": z["published"],
                            "member": base, "day": name_day(base), "opened_at": at}
        opened[z["file_id"]] = dest
    read_day = (state.get("export") or {}).get("day") or ""
    pool = [e for e in newer_exports(named, state) if refused_key(e) not in refused]
    if not pool:
        best = newest(named, state)
        if best is None:
            raise ReadError("the room's search names no complaint export")
        left = sorted((r for r in refused.values() if (r.get("day") or "") > read_day),
                      key=lambda r: (r.get("day") or "", r.get("published") or ""), reverse=True)
        if left:
            r = left[0]
            return (f"no newer export read: {r['request_id']} {r['file_name']} (day {r['day']}) was refused on "
                    f"{r['at'][:10]}; read {read_day}"), refusals
        return f"no newer export (newest {best['file_name']}, day {best['day']}; read {read_day})", refusals
    for best in pool[:MAX_FILES]:
        size = None
        if best["file_id"] in opened:
            path = opened[best["file_id"]]
            size = path.stat().st_size
        else:
            path = tmp / f"file-{best['file_id']}.bin"
            size = fetch_file(best, path, counter, deadline, get)
        try:
            src, member = workbook_of(path, best["file_name"])
            read = read_export(src, deadline)
            check_read(state, read)
        except Transient:
            raise
        except ReadError as e:
            refuse(best, size, e)
            continue
        if time.monotonic() > deadline:
            raise Transient("the run's time limit was reached before the read was folded")
        done = fold(state, read, dict(best, member=member or best.get("member"), bytes=size), at)
        state["room"]["last_fold"] = done
        return (f"read {best['request_id']} {member or best['file_name']} (day {best['day']}): "
                f"{read['stats']['kept_complaints']} candidate complaints from 2000, {done['added']} new, "
                f"{done['updated']} changed, {done['gone']} no longer listed, {len(done['refiled'])} refiled, "
                f"{len(done['unselected'])} no longer selected"), refusals
    return "the newer exports the room names were refused", refusals


def newer_exports(named: list[dict], state: dict) -> list[dict]:
    """The exports the list names or an opened zip holds whose day is later than the day of the export read, the
    newest first (_order)."""
    read_day = (state.get("export") or {}).get("day") or ""
    pool = list(named)
    for fid, z in (state.get("zips") or {}).items():
        if z.get("day"):
            pool.append({"request_id": z.get("request_id"), "file_id": fid, "file_name": z.get("file_name"),
                         "published": z.get("published"), "day": z["day"], "member": z.get("member")})
    return sorted((e for e in pool if e["day"] > read_day), key=_order, reverse=True)


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    list_file, export_file = _arg(argv, "--list-file"), _arg(argv, "--export-file")
    export_name = _arg(argv, "--export-name")
    state = read_json(state_path, {}) or {}
    room = state.setdefault("room", {})
    counter = Requests(MAX_REQUESTS)
    deadline = time.monotonic() + RUN_LIMIT_S
    note, refusals = "not due", []
    due = "--force" in argv or _hours_since(room.get("checked_at"), at) >= CHECK_H
    if export_file or list_file or due:
        tmp = Path(tempfile.mkdtemp(prefix="mt-pir-"))
        try:
            if export_file:
                name = export_name or Path(export_file).name
                src, member = workbook_of(Path(export_file), name)
                read = read_export(src, deadline)
                done = fold(state, read, {"request_id": _arg(argv, "--request-id") or "saved file", "file_id": None,
                                          "file_name": name, "member": member,
                                          "day": name_day(member or name) or at[:10], "published": None,
                                          "bytes": Path(export_file).stat().st_size}, at)
                note = f"read (saved file {name}): {read['stats']['kept_complaints']} candidate complaints from 2000"
                room["last_fold"] = done
            else:
                if not list_file:
                    # the attempt, saved before the first request: a run stopped on the way (the feed's cap, a
                    # crash) never makes the next hour ask again
                    room["checked_at"] = at
                    write_json(state_path, state)
                text = Path(list_file).read_text(encoding="utf-8") if list_file else None
                note, refusals = check_room(state, at, counter, deadline, tmp, get, text)
            room.pop("last_failure", None)
        except (requests.RequestException, *FILE_ERRORS) as e:
            note = "failed"
            room["last_failure"] = {"at": at, "reason": error_text(e)}
        except Exception as e:                  # never expected: its class only, never its text
            note = "failed"
            room["last_failure"] = {"at": at, "reason": f"an unexpected {type(e).__name__} in the reader"}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    errors = [f"refused: {x}; it is not asked for again until the room posts another file" for x in refusals]
    lf = room.get("last_failure")
    if lf:
        errors.append(f"room: the check of {lf.get('at')} failed ({lf.get('reason')}); the next is due {CHECK_H} "
                      "hours after it")
    write_json(state_path, state)
    recs, counts = records(state, at)
    export = state.get("export") or {}
    st = export.get("stats") or {}
    meta = {"registry_ids": [SOURCE_ID], "url": LIST_URL, "page": ROOM_URL, "search": SEARCH,
            "requests": counter.made, "note": note,
            "room": {k: v for k, v in room.items() if k not in ("listed", "refused")},
            "listed": room.get("listed") or [],
            "export": {k: v for k, v in export.items() if k not in ("stats", "header")},
            "export_counts": {k: v for k, v in st.items() if k not in ("before_by_year",)},
            "left_out": {"before": BACKFILL_FROM, "before_by_year": st.get("before_by_year") or {},
                         "by_reason": counts.pop("left_out_by_reason")},
            "not_in_export": sorted(k for k, c in (state.get("complaints") or {}).items() if c.get("gone_at")),
            "refiled": sorted(k for k, c in (state.get("complaints") or {}).items() if c.get("refiled_at")),
            "no_longer_selected": sorted(k for k, c in (state.get("complaints") or {}).items()
                                         if c.get("kept") and (v := shown(c)) is not None and v is not c),
            "refused_files": list((room.get("refused") or {}).values()), **counts,
            "backfill_from": BACKFILL_FROM, "run_limit_s": RUN_LIMIT_S, "errors": errors[:5],
            "time_reading": "RECEIVED_DT and OBSERVED_DT read as Montana's clock (America/Denver)",
            "cadence": f"the room's list once in {CHECK_H} hours (one request); the newest export when one newer than "
                       "the last read is posted (one request)"}
    if not state.get("export"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no export read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: {note}; {len(recs)} records ({counts['complaints']} complaints, "
          f"{counts['agency_records']} agency records); {counter.made} requests")
    return 0 if state.get("export") else 1


if __name__ == "__main__":
    sys.exit(main())
