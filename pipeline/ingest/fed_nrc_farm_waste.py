"""Reports to the U.S. Coast Guard's National Response Center (NRC) that name manure or another livestock waste, from
its public annual workbooks, as farm waste records -> data/build/events/fed-nrc-farm-waste.json.

Source (registry fed-nrc-farm-waste; public, no sign-in, no token)
  The Center takes reports of oil and chemical releases and other pollution by telephone and online and posts each
  calendar year's reports as one workbook, https://nrc.uscg.mil/FOIAFiles/CY{yy}.xlsx (its home page: the spreadsheets
  "contain INITIAL incident data that has not been validated or investigated by a federal/state response agency").
  The files run from CY90; this reader takes CY00 to the current year (FROM_YEAR, 2000). HEAD of each on 2026-12-25:
  all 27 answered 200; 13.1 to 19.3 MB each (CY00 17,473,727 bytes, CY26 12,398,057), 2000 to 2023 Last-Modified
  2024-04-18, CY24 2025-01-03, CY25 2026-05-21 (a past year is corrected now and then), CY26 2026-12-21. The workbook
  layout is the same in every year read (2000 to 2026): sheets CALLS, INCIDENT_COMMONS, INCIDENT_DETAILS, INCIDENTS
  and MATERIAL_INVOLVED joined by SEQNOS, the report number, exactly as the sewage reader joins them
  (ingest/fed_nrc.py read_workbook, imported, never copied).
  Who called: no column of the five sheets names the caller or the caller's tie to the release. CALLS holds SEQNOS,
  DATE_TIME_RECEIVED, DATE_TIME_COMPLETE, CALLTYPE ("INC" on every candidate), RESPONSIBLE_COMPANY,
  RESPONSIBLE_ORG_TYPE (the responsible party's kind: "PRIVATE ENTERPRISE", "PRIVATE CITIZEN", "UNKNOWN"),
  RESPONSIBLE_CITY, RESPONSIBLE_STATE, RESPONSIBLE_ZIP and SOURCE (the channel: "TELEPHONE", "WEB REPORT", "EMAIL");
  INCIDENT_COMMONS, INCIDENT_DETAILS, INCIDENTS and MATERIAL_INVOLVED hold the incident, its place, the material and
  the response, and nothing on the caller. So the kind is read from the description by the shared rules (below).

How the workbooks are read (run; the sewage reader fed_nrc runs just before this one in the refresh)
  - A year the sewage reader has read is read from its saved copy (data/raw/fed-nrc-incidents/<stamp>.<year>.xlsx),
    with no request, only when that reader's own state (data/build/fed-nrc-incidents-state.json, its years) records
    the year complete with a validator (ETag or Last-Modified) and records the copy it saved of that answer (raw_file,
    bytes, sha256, written beside the validator), and the copy on disk is that file with that size and digest
    (sewage_copy); only when that reader checked the year after this reader last did; and only when the copy differs
    from the one last read here. Its validator is then this reader's too (the rows came from that answer). Any other
    file in the raw area (an older copy, a stray one, one the state does not record) is never read: the year is read
    from the host. A recorded copy refused on reading (short, re-laid out) is no fault of the year here: the year goes
    on to the host as any other.
  - Any other year is read from the host with the sewage reader's own fetch (fed_nrc.fetch_year: ranged parts joined
    only under a strong ETag, retried from where a body stopped, the shared transport), conditional on the ETag and
    Last-Modified of the last read: a year never read; the current year (and the year before, in January) once
    CURRENT_DUE (8 days, a day after the sewage reader's weekly check, so its copy normally comes first) has passed
    since the last read; every other year once RECHECK_DUE (30 days) has passed, since the Center corrects past years
    (CY25 was rewritten on 2026-05-21). A 304 answer is a read with nothing new. Until the Center posts the new
    year's workbook it answers HTTP 404 or, as measured on 2027-01-01, HTTP 200 with a placeholder of three default
    worksheets dated 2024-04-18 and none of the Center's (fed_nrc.not_posted). For the current year, while it has
    never been read complete, either answer means not posted yet: that year is asked again the next day
    (NOT_POSTED_RETRY) and is no fault and no missing year.
  - One request at a time to the host: GAP_SECONDS (fed_nrc's 10) after a workbook, PAUSE_S (1) after a 304. A run
    starts no year after RUN_LIMIT_S (25 minutes) less YEAR_RESERVE_S (2 minutes); the years left follow at the next
    run (the whole history took one run from this Mac: see the source file for the cost).
  - Failures: a connection failure (fed_nrc.transient: a reset, a refused connection, a timeout, HTTP 429 or 5xx) ends
    the run's reading, and the year is tried again at the next run, then with doubling waits up to a day (fed_nrc's
    TRANSIENT_FIRST and TRANSIENT_MAX), never sooner than a valid Retry-After; any other failure (an answer that is not
    a workbook, a 403) waits FAILED_RETRY (a week) and the run goes on to the next year. Refused the same way: a
    workbook whose incident rows fall under nine tenths of the year's last good read; a workbook re-laid out, that
    lacks a column the reader reads (NEEDED_COLUMNS) that the year's last good read had (the state's columns), or one
    of CORE_COLUMNS (DESCRIPTION_OF_INCIDENT, LOCATION_STATE, NAME_OF_MATERIAL, DATE_TIME_RECEIVED) in any read; an
    answer larger than MAX_WORKBOOK_BYTES (64 MiB, over three times the largest workbook, CY06 at 19,251,612 bytes on
    2026-12-25), refused on its declared size before its body is read and while its body is received (RunCost). A
    failed, short or refused read leaves every saved row and record of its year exactly as it was. A read sets the
    year's validators (ETag, Last-Modified) to its own answer's only, none for a file.
  - What is kept: only the joined rows of the candidates (CANDIDATE_MATERIAL, CANDIDATE_TEXT), in the state file
    (data/build/fed-nrc-farm-waste-state.json), empty cells left out. No workbook is saved by this reader. A candidate
    of a re-read year is replaced by its newer row (the earlier row kept in raw.earlier_rows, the last three); a
    candidate the newer workbook no longer lists keeps its record, marked in raw.no_longer_listed_since with the day.

Which reports are farm waste (classify: fixed words, never a model; every candidate classified each run)
  Candidates: a material line (NAME_OF_MATERIAL) or the description (DESCRIPTION_OF_INCIDENT) naming manure, animal or
  livestock waste, a hog, swine, pig, poultry, chicken or cattle waste, litter or feces, a feedlot, digestate or a
  digester, a CAFO, a hog, dairy, poultry, chicken, turkey, pig or cattle farm, or a manure, hog, swine or dairy lagoon,
  pit, pond or storage; a candidate by its material alone is none when every such line names oil, fuel or a sewage,
  municipal or treatment lagoon (the word lists of the 2022 to 2026 reading, kept as they were so its 96 candidates
  are this reader's candidates of those years). "Lagoon" and "slurry" alone are no candidate words.
  Left out, in this order, each counted (meta.left_out; the ids in meta.left_out_ids):
    1. outside: LOCATION_STATE is no U.S. state, the District or a territory (cadence.US_CODES): "CN" for Canada.
    2. continuous: TYPE_OF_INCIDENT "CONTINUOUS", a continuous release report (CERCLA 103(f)): the routine ammonia and
       hydrogen sulfide from hog lagoons and poultry houses, 2000 to 2017 ("CONTINUOUS RELEASE OF AMMONIA FROM SWINE
       LAGOON" [523317]).
    3. potential: the Center's POTENTIAL_FLAG is "Y" and the description says nothing was released (release_said, in
       4): [1471161], a manure pile near drinking wells. The Center flags some reports of real dumping as potential
       ("DUMPING OF RAW HOG MANURE ... ON TO THE CATTLE FIELDS" [909114]); those are read on.
    4. processing: slaughter, meat packing, rendering, food or meat processing, process piping or a processing tank,
       treated poultry wastewater, tallow, offal, guts, hides, trimmings or raw chicken or meat (PROCESSING): "A
       DRAINPIPE AT A SLAUGHTER HOUSE FLOODED" [1463579], "HOG WASTE FROM PIPING AT A FOOD PROCESSING PLANT" [1480247],
       "PARTIALLY TREATED POULTRY WASTE WATER" from an anaerobic treatment pond [542668]; and blood where no livestock
       waste is named (livestock_waste_named, the words of class 9). Blood beside a livestock waste is read on: "THE
       SMELL OF LIVESTOCK WASTE AND BLOOD ENTERING AN UNNAMED CREEK AND INTO THE SALINE RIVER ... THIS IS COMING FROM
       A HOG HOUSE NEARBY", material "BLOOD/ANIMAL WASTE" [1480913], is kept.
    5. air: every material line is a gas, a dust, particles, smoke, fumes or a refrigerant (AIR_MATERIAL: "HYDROGEN
       SULFIDE; GRAIN DUST; PARTICULATES (POWDERED COW MANURE)" [1342602]); or the description names a release to the
       air (AIR_TEXT: "CONTINUOUS AIR RELEASES OF AMMONIA") and the Center's medium is not water; or the description
       names an odour, smoke, burning or fumes (ODOUR), or the Center's medium (MEDIUM_DESC) is "AIR", and the
       description says nothing went to land or water (release_said: a sentence with a release verb, outside "cause of
       release", "potential release" and "no release", whose object is no air word, and no words that the release was
       not seen; or a sentence that names the waste in a water: "A STRONG SMELL OF RAW HOG SEWAGE IN THE LITTLE RIVER"
       [812344] is read on). Left out: "STRONG ODOR ... SMELLS LIKE HORSE MANURE" [1369061], "BELIEVES THEY ARE DUMPING
       MATERIALS, BUT HAS NOT OBSERVED THIS" [1428475], "BURNING HORSE MANURE IN HIS BACK YARD" [1141852]. Read on:
       "THE SRP SPREADS CHICKEN WASTE ON THE FIELD ... THERE IS A STRONG ODOR", coded AIR [600837].
    6. whey_or_milk: whey or milk named and no livestock waste ([1418305], [1468370]).
    7. dead_animals: dead animals or carcasses named and no livestock waste ("A LARGE PILE OF DEAD CHICKENS"
       [1460140]); an animal word inside a dead animal's words is no livestock source ("DEAD CHICKEN AND PIG CARCASES"
       beside birds and squirrels fed [1197181]).
    8. pet_or_human: the only waste named is a person's or a pet's ("HUMAN MANURE" [1376982]; "ANIMAL GROOMING WASTE"
       from a pet company [1392010]).
    Kept:
    9. waste_named: a livestock waste named in a material line or the description, not denied right before it ("no
       manure"), not a person's or a pet's, and not a word that names a vehicle, a tool, a business or a product
       (WASTE_ATTRIBUTE: "LIQUID MANURE SPREADER TRUCK" [801910], "POULTRY LITTER TREATMENT" [959670]) (WASTE_NAMED:
       manure; an animal word before a waste word, "COW MANURE", "HOG FECES WASTEWATER", "PIG WASTE", "HOG SEWAGE";
       poultry or chicken litter; digestate; a manure, hog, swine, dairy or animal waste lagoon, pit or pond); or an
       unnamed animal's waste ("ANIMAL FECES", "ANIMAL WASTE") where the record names a farm, a farm word or a livestock
       animal ("A PIG FARM" [1402798], "CATTLE TO DEFECATE" [1428700], "THE FARM HAS A CREEK" [963773]). Where every
       material line names another material and the waste is named in the description only, a release verb must act
       on the waste (waste_released: "ALSO DUMPING MANURE ONTO THE CALLER'S PROPERTY" [1334436] is kept; "DUMPING JET A
       FUEL ... AND COVERING IT WITH HORSE MANURE" [1004140] is another material).
   10. farm_named: a farm, feedlot or CAFO named as the source (FARM_NAMED: "A WASTE WELL ON A CHICKEN FARM"
       [1428193], "FROM A DAIRY FARMER" [930330]) and no other material named in a material line or the description
       (OTHER_MATERIAL: oil, fuel, a chemical, a fertilizer, potable water: [1159675], [1292006]).
   11. hauled: an unnamed animal's waste carried by a truck, trailer, tanker or spreader (CARRIER: "TRACTOR TRAILER
       TRUCKS ARE DUMPING ANIMAL FECES" [1370505], "FROM A DUMP TRUCK" [1372132]).
   12. animal_waste: an unnamed animal's waste with none of the words below ("ANIMAL WASTE THAT RUNS ONTO THE PROPERTY
       AND INTO BULL RUN CREEK" [1237642]): "animal waste" is a selection word of its own.
    Left out otherwise:
   13. other_material: another material named and no livestock waste ("COPPER SULFATE ... FORMALDEHYDE" dumped at a
       dairy farm [1412227], fertilizer from a cattle farm [1466264]); an unnamed animal's waste beside another material
       in the material lines ("LITHIUM; ANIMAL FECES; UNKNOWN OIL" [1410856]); livestock dumped with car parts and
       diesel [1480484].
   14. no_livestock: no livestock waste named (a digester at a chemical plant [1422351] or at a wastewater treatment
       plant [927859]); an unnamed animal's waste at a home or with pets, wild animals or a
       person (NOT_LIVESTOCK: animal feces around a residence [1344808], geese [1283177], cleaned cages [1269123]).
  A release verb (RELEASE_VERB) is a verb of dumping, spilling, releasing, leaking, discharging, overflowing, running
  off ("RAN OFF INTO A TILE INLET"), washing, draining, flowing, entering, reaching, spraying, pumping, spreading,
  applying, pouring, seeping, emptying or depositing, or "went into".
  The 2022 to 2026 reading by hand (96 candidates, 52 kept) is reproduced but for four reports, each on its words:
  a caller who reports manure dumped on his property beside oil from an auto shop [1334436] is kept (the hand reading
  left it out); a digester basin overflow at a chemical plant [1422351] is left out (the hand reading kept it;
  nothing in it names livestock); possibly chicken manure hauled in and burned, whose "MATERIAL TRAVELS DOWNHILL TO AN
  UNNAMED CREEK" [1445856], is kept (the hand reading left it out); livestock waste and blood from a hog house in the
  Saline River [1480913] is kept (the hand reading left it out as blood). tests/test_fed_nrc_farm_waste.py holds the 96.

Records (one per kept report; event id fed-nrc-farm-waste:<SEQNOS>; event_type farm_release; status "unknown"; no end)
  - farm.record_kind by who speaks in the report (kind_of; the shared rules of ingest/ia_dnr_focomp_spills.py, never
    a pattern set of this reader's own). The workbooks have no field for who called (above), so the description, the
    remedial action and the additional information (DESCRIPTION_OF_INCIDENT, DESC_REMEDIAL_ACTION, ADDITIONAL_INFO) are
    read. A fact of this source comes first: in the Center's texts "RP" is the reporting party, the caller ("THE RP
    REPORTED CHEST AND THROAT PAINS" [1392790]; "RP STATES THIS IS COMING FROM A HOG HOUSE NEARBY" [1480913]), not the
    responsible party (the Center writes "SRP" for the suspected responsible party). The shared rules
    read "RP" as the responsible party (PARTY_REPORT, OPERATOR_SAID), so the copy of each text they read writes the
    Center's abbreviation out as "REPORTING PARTY" (reading_copy); every quote is put back in the Center's words
    (source_words). Then, in this order:
    - who_speaks with no text of the Center's own (the Center records what it is told) and these texts as the
      account: "agency" (an official's own finding: an inspector, investigators, staff or a state agency observed or
      found the release; staff_finding), "party" (the party responsible reports its own release: PARTY_REPORT, "The
      responsible party called to report", "self-reported") or "official" (an official who reports what he or she
      found: a deputy, fire, a road crew; official_report) make the agency's record (agency_record), the Center's
      record of a reported release; "other" (a third party or a private person's own finding: OTHER_ACCOUNT,
      non_staff_finding) makes a caller's report;
    - else log_account's "official" case (the report opens on an official's report or comes from one: "FIRE DEPARTMENT
      REPORTED", "from the County Sheriff"): agency_record;
    - else a caller's report.
    A caller's report is record_kind "complaint" with farm.report_kind "caller_report" (the site prints "caller's
    report, not confirmed"). raw.record_kind_basis says which, with the words it rests on; raw.record_kind_case keeps
    the shared rules' case. A caller's report names a third party only where a third person (the shared THIRD_PERSON)
    speaks in it: a text that opens on that person's call or report (THIRD_PARTY_OPEN: "A NEIGHBOR CALLED ...") or that
    person as the speaker of a verb of speech (SPEECH: "THE COMPLAINANT STATED"); a word that names no one who speaks
    ("CALLER HAS PERSONALLY WITNESSED", "CALLER IS COMPLAINING", "AFFECTING THE RESIDENTS") names none, and the basis is
    "A caller's report. The report does not say who called." (raw._record_kind_undecided).
  - farm.water_reached. On the agency's record: "yes" where a farm material line's IF_REACHED_WATER is "YES", or the
    Center's medium is "WATER" with BODY_OF_WATER filled, each quoted as the Center's field; else the shared clause
    rules (water_reached) on the description, its yes and no quoted; else "not stated" (a coded "NO" alone stays not
    stated). On a caller's report: "not stated" (a field filled on a caller's account is no "yes"); the Center's
    fields and the clause rules' answer stay in raw._water_words.
  - Water named: waterbody_text BODY_OF_WATER as written (TRIBUTARY_OF in raw).
  - Place: LOCATION_STATE (raw.state), LOCATION_COUNTY, LOCATION_NEAREST_CITY, the street (INCIDENT_LOCATION,
    LOCATION_ADDRESS, LOCATION_STREET1, LOCATION_STREET2) as written; the point as the Center gives it in degrees,
    minutes and seconds (fed_nrc.point), coord_source "source", only inside the record's state (its outline where the
    file is here; the status build checks again) and never 0, 0.
  - Times (fed_nrc.source_time, normal_time, stale_start): the workbooks give no time zone, so every time is a calendar
    day (time_precision "day") and the clock values stay in raw (incident_time, report_time, clock_note). started_at
    the incident day only where INCIDENT_DTG is "OCCURRED" (raw.started_basis "occurred"; a discovered or planned time
    is no start) and not more than five years before the report; reported_at the day DATE_TIME_RECEIVED gives. Never an
    end (RELEASE_SECURED and a duration stay in raw).
  - Material and quantity: material and farm.material_as_written the farm material lines' NAME_OF_MATERIAL as written
    (every line where none names the waste); farm.quantity_as_written and volume_text their AMOUNT_OF_MATERIAL and
    UNIT_OF_MEASURE as written, where the amount is above zero (the Center writes 0 or "UNKNOWN AMOUNT" for an unknown
    amount); volume_gal the one farm line's gallons (fed_nrc.amount).
  - farm.cause_as_written INCIDENT_CAUSE; farm.facility_as_written RESPONSIBLE_COMPANY as written (a placeholder such
    as "UNKNOWN" is no name); farm.animal and animal_basis by the shared animal_of (the material, then the
    description, then the responsible company).
  - authority "U.S. Coast Guard National Response Center"; source_url the year's workbook; every cell of the report's
    joined rows in raw (CALLS, INCIDENT_COMMONS, INCIDENT_DETAILS, INCIDENTS, MATERIAL_INVOLVED), as the Center
    published them.
  - Updates: a report whose description says it updates an earlier NRC report it names by number ("UPDATE TO NRC
    REPORT 1455766") is that report's duplicate (fed_nrc.link_records, its NRC update rule). A report the sewage
    reader also keeps (the same SEQNOS in data/build/events/fed-nrc-incidents.json) is the duplicate of that record:
    listed with its page, never counted twice.
"""
from __future__ import annotations

import hashlib
import re
import sys
import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

from cadence import US_CODES
from common import BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, read_json, write_events, write_json
from ingest import fed_nrc as N
from ingest import ia_dnr_focomp_spills as S
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "fed-nrc-farm-waste"
AUTHORITY = "U.S. Coast Guard National Response Center"
HOME = "https://nrc.uscg.mil/"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
SEWAGE_EVENTS = EVENTS_DIR / f"{N.SOURCE_ID}.json"
SEWAGE_STATE = BUILD_DIR / f"{N.SOURCE_ID}-state.json"
FROM_YEAR = 2000
RUN_LIMIT_S = 25 * 60         # a run starts no year after this many seconds (less YEAR_RESERVE_S)
YEAR_RESERVE_S = 120          # the time a year's read takes at most on a slow day, kept back from the limit
GAP_SECONDS = N.GAP_SECONDS   # after a whole workbook (the host resets connections after several large files)
PAUSE_S = 1.0                 # after an answer with no body (304)
CURRENT_DUE = timedelta(days=8)
NOT_POSTED_RETRY = N.NOT_POSTED_RETRY   # the new year's workbook before the Center posts it (one day)
RECHECK_DUE = timedelta(days=30)
SHORT_SHARE = 0.9             # a workbook with fewer incident rows than this share of the last good read is refused
EARLIER_KEPT = 3
AGENCY = ("NRC",)
# The largest answer taken for one year's workbook: over three times the largest workbook of CY99 to CY26 (CY06,
# 19,251,612 bytes; HEAD 2026-12-25), counted over every part and retry of the year (RunCost).
MAX_WORKBOOK_BYTES = 64 * 1024 * 1024
RECEIVE_CHUNK = 1024 * 1024
# The columns the rules and the record read, by sheet. A read that lacks one the year's last good read had is refused;
# CORE_COLUMNS are refused missing in any read (every year from 2000 has them: the description, the state, the
# material and the received time of every record). The layout of CY14 to CY26 is one (2026-12-25).
NEEDED_COLUMNS = {
    "CALLS": ("DATE_TIME_RECEIVED", "RESPONSIBLE_COMPANY"),
    "INCIDENT_COMMONS": ("DESCRIPTION_OF_INCIDENT", "TYPE_OF_INCIDENT", "POTENTIAL_FLAG", "LOCATION_STATE",
                         "LOCATION_COUNTY", "LOCATION_NEAREST_CITY", "INCIDENT_DATE_TIME", "INCIDENT_DTG",
                         "INCIDENT_CAUSE"),
    "INCIDENT_DETAILS": ("MEDIUM_DESC", "BODY_OF_WATER", "DESC_REMEDIAL_ACTION", "ADDITIONAL_INFO"),
    "MATERIAL_INVOLVED": ("NAME_OF_MATERIAL", "IF_REACHED_WATER", "AMOUNT_OF_MATERIAL", "UNIT_OF_MEASURE"),
}
CORE_COLUMNS = ("CALLS.DATE_TIME_RECEIVED", "INCIDENT_COMMONS.DESCRIPTION_OF_INCIDENT",
                "INCIDENT_COMMONS.LOCATION_STATE", "MATERIAL_INVOLVED.NAME_OF_MATERIAL")
# In the Center's texts "RP" is the reporting party, the caller (module docstring): written out in the copy the shared
# rules read.
RP = re.compile(r"\bRP\b")
RP_WRITTEN = "REPORTING PARTY"

# ---------------------------------------------------------------- candidates (the 2022 to 2026 reading's word lists)
CANDIDATE_MATERIAL = re.compile(
    r"manure|animal waste|animal excrement|livestock|\bhog\b|swine|pig waste|dairy waste|dairy wastewater|"
    r"dairy lagoon|poultry waste|poultry litter|chicken (?:waste|manure|feces|litter)|turkey litter|cattle|feedlot|"
    r"digestate|animal feces|cow (?:waste|feces)|whey", re.I)
CANDIDATE_TEXT = re.compile(
    r"manure|animal waste|livestock waste|hog waste|swine|poultry litter|chicken litter|poultry waste|chicken waste|"
    r"cattle waste|feedlot|feed lot|digestate|\bdigest[eo]r\b|\bCAFO\b|hog farm|dairy farm|poultry farm|chicken farm|"
    r"turkey farm|pig farm|cattle farm|(?:manure|hog|swine|dairy) (?:lagoon|pit|pond|storage)", re.I)
MATERIAL_ONLY_NOT = re.compile(r"sewage lagoon|wastewater lagoon|municipal lagoon|treatment lagoon|cat litter|"
                               r"kitty litter|oil|biosolid|fuel|diesel|gasoline", re.I)

# ---------------------------------------------------------------- the classes
PROCESSING = re.compile(
    r"\b(?:slaughter\w*|abattoirs?|meat\s*pack\w*|packing\s+(?:plants?|houses?|facilit\w*)|rendering|renderers?|"
    r"(?:food|meat|poultry|chicken|pork|beef|seafood|fish)\s+process\w*|processing\s+(?:plants?|facilit\w*)|"
    r"process\s+pip\w*|processing\s+tanks?|processed\s+(?:chicken|poultry|meat)|"
    r"raw\s+(?:chicken|poultry)\s+(?:material|meat|parts?)|raw\s+meat|(?:partially\s+|primary\s+)?treated\s+"
    r"(?:poultry|chicken)\s+waste\s*water|tallow|offal|trimmings?|guts|entrails|viscera|hides)\b", re.I)
# blood: processing waste only where no livestock waste is named (classify, livestock_waste_named)
BLOOD = re.compile(r"\bblood\b", re.I)
AIR_MATERIAL = re.compile(r"\b(?:hydrogen\s+sulfide|h2s|ammonia|anhydrous|methane|dust|particulat\w*|particles?|powder\w*|smoke|"
                          r"odou?rs?|fumes?|refrigerants?|vapou?rs?|gas(?:es)?)\b", re.I)
ODOUR = re.compile(r"\b(?:odou?rs?|smell\w*|stench|stink\w*|fumes?|smoke|burn(?:s|ed|ing|t)?|noxious|"
                   r"air\s+quality)\b", re.I)
RELEASE_VERB = re.compile(
    r"\b(?:dump\w*(?!\s+trucks?)|spill\w*|releas\w*|leak\w*|discharg\w*|overflow\w*|overtop\w*|"
    r"run(?:s|ning)?[\s-]?off|runoff|ran[\s-]?off|wash\w*|drain(?:s|ed|ing)|flow\w*|enter\w*|reach\w*|travel\w*|"
    r"migrat\w*|spray\w*|pump\w*|spread\w*|appl(?:y|ies|ied|ying)|pour\w*|seep\w*|empt\w*|deposit\w*|"
    r"(?:went|go(?:es|ing)?|gets?|got|getting)\s+(?:in)?to)\b", re.I)
AIR_TEXT = re.compile(r"\b(?:air\s+(?:releases?|emissions?)|continuous\s+(?:\w+\s+)?(?:releases?|emissions?)|"
                      r"(?:releas\w*|emi(?:ts?|tted|tting|ssions?))\s+(?:[\w,-]+\s+){0,5}?(?:to|into)\s+(?:the\s+)?"
                      r"(?:air|atmosphere)|volatili[sz]\w*)\b", re.I)
# a release named as no release: its cause, a potential or threatened one, none
CAUSE_OF_RELEASE = re.compile(r"\b(?:cause\s+of\s+(?:the\s+)?|potential\s+(?:to\s+|for\s+(?:a\s+)?)?|"
                              r"threat(?:ened)?\s+(?:of\s+(?:a\s+)?)?|no\s+)(?:release|discharge|spill)\w*", re.I)
AIR_OBJECT = re.compile(r"^\W*(?:[\w'-]+\s+){0,3}?(?:smoke|odou?rs?|fumes?|gas(?:es)?|vapou?rs?|stench|smells?|air|"
                        r"atmosphere|ammonia|hydrogen\s+sulfide|dust|particulat\w*|particles?)\b", re.I)
NOT_SEEN = re.compile(r"\b(?:not|never)\s+(?:been\s+|personally\s+)?(?:observed|seen|witnessed|confirmed|verified)\b|"
                      r"\bnot\s+observ\w*", re.I)
WHEY_MILK = re.compile(r"\b(?:whey|milk)\b", re.I)
_DEAD_ANIMAL = (r"(?:animals?|livestock|chickens?|birds?|poultry|turkeys?|cows?|cattle|hogs?|pigs?|swine|calf|calves|"
                r"horses?|sheep|goats?|deer)")
DEAD = re.compile(rf"\b(?:dead\s+(?:\w+\s+)?{_DEAD_ANIMAL}(?:\s+(?:and|&|or)\s+{_DEAD_ANIMAL})?(?:\s+carcas\w*)?|"
                  rf"(?:{_DEAD_ANIMAL}\s+)?carcas\w*|mortalit\w*|animal\s+(?:bod(?:y|ies)|parts?))\b", re.I)
PERSON_OR_PET = re.compile(r"\b(?:human|people|person|pets?|dogs?|puppy|puppies|cats?|kennels?|groom\w*|"
                           r"veterinar\w*)\b", re.I)
_ANIMAL = (r"(?:livestock|farm\s+animals?|hogs?|pigs?|swine|sows?|poultry|chickens?|turkeys?|broilers?|layers?|"
           r"cattle|cows?|dairy|beef|calf|calves|steers?|heifers?|horses?|equine|goats?|sheep|feed\s*lots?|"
           r"barn\s*yards?)")
_WASTE = (r"(?:wastes?|waste\s*water|feces|faeces|fecal|excrement|droppings|litter|manure|effluent|run-?off|slurry|"
          r"urine|dung|sewage)")
WASTE_NAMED = re.compile(
    rf"\bmanure[sd]?\b|\b{_ANIMAL}(?:'s|s')?\s+(?:[\w/-]+\s+)?{_WASTE}\b|\b(?:poultry|chicken|turkey|broiler)\s+litter\b|"
    rf"\bdigestate\b|\b(?:manure|hog|swine|pig|dairy|cattle|livestock|animal\s+waste)\s+(?:lagoons?|pits?|ponds?|"
    r"basins?|storage)\b", re.I)
ANIMAL_GENERIC = re.compile(rf"\banimal\s+{_WASTE}\b", re.I)
LIVESTOCK_ANIMAL = re.compile(rf"\b{_ANIMAL}\b", re.I)
FARM_NAMED = re.compile(
    r"\b(?:c?afos?|concentrated\s+animal\s+feeding|animal\s+feeding\s+operations?|feed\s*lots?|"
    r"(?:hog|pig|swine|dairy|poultry|chicken|turkey|cattle|cow|livestock|egg|broiler|horse)\s+(?:farms?|farmers?|operations?|"
    r"barns?|houses?|facilit(?:y|ies)|confinements?|ranch(?:es)?)|(?:manure|hog|swine|dairy)\s+(?:lagoons?|pits?|"
    r"ponds?|storage))\b", re.I)
# where an unnamed animal's waste comes from a farm ("THE FARM HAS A CREEK THAT IS BEING POLLUTED WITH ANIMAL WASTE"), and
# where it is no livestock's (a home, a pet, wild animals, a person)
FARM_CONTEXT = re.compile(r"\b(?:farm(?:s|ers?|land|ing)?|ranch(?:es|ers?)?|barns?|barn\s*yards?|pastures?|stables?|"
                          r"corrals?|pens?|lagoons?|feed\s*(?:lots?|yards?)|dair(?:y|ies)|c?afos?|livestock)\b", re.I)
NOT_LIVESTOCK = re.compile(r"\b(?:residen(?:ce|ces|t|ts|tial)|homes?|houses?|apartments?|backyards?|yards?|tenants?|"
                           r"neighbou?rhoods?|pets?|dogs?|cats?|cages?|kennels?|zoos?|birds?|geese|goose|ducks?|"
                           r"squirrels?|rodents?|rats?|mice|raccoons?|deer|wildlife|bod(?:y|ies)|bodily|died)\b", re.I)
OTHER_MATERIAL = re.compile(
    r"\b(?:oils?|fuels?|diesel|gasoline|kerosene|chemicals?|fertili[sz]\w*|acids?|ammonia|chlorine|pesticid\w*|"
    r"herbicid\w*|insecticid\w*|paints?|solvents?|antifreeze|glycol|batter(?:y|ies)|lithium|copper|formaldehyde|"
    r"peroxide|nitrites?|nitrates?|sulf\w*|propane|hydraulic|asphalt|tar|concrete|cement|trash|tires?|debris|"
    r"potable|jet|mace|pepper\s+spray|hazardous|manufactur\w*)\b", re.I)
CARRIER = re.compile(r"\b(?:trucks?|semi-?trucks?|semis|trailers?|tankers?|spreaders?|18-wheelers?)\b"
                     r"(?!\s+(?:batter\w*|parts?|tires?|wash\w*|stops?))", re.I)
# a waste word that names a vehicle, a tool, a business or a product, not the waste ("LIQUID MANURE SPREADER TRUCK",
# "POULTRY LITTER TREATMENT", "MANURE HAULING COMPANY")
WASTE_ATTRIBUTE = re.compile(r"^\s+(?:spreaders?|trucks?|tankers?|trailers?|wagons?|haulers?|hauling|pumps?|equipment|"
                             r"compan(?:y|ies)|business(?:es)?|applicators?|treatments?|amendments?|additives?)\b", re.I)
DENIED_BEFORE = re.compile(r"\b(?:no|not|non)\s+(?:[\w-]+\s+)?$", re.I)
PERSON_BEFORE = re.compile(r"\b(?:human|people|person|pets?|dogs?|puppy|puppies|cats?|kennels?|grooming)\s+(?:[\w-]+\s+)?$",
                           re.I)

KEPT = ("waste_named", "farm_named", "hauled", "animal_waste")
LEFT_OUT = ("outside", "continuous", "potential", "processing", "air", "whey_or_milk", "dead_animals", "pet_or_human",
            "other_material", "no_livestock")
# the public phrase of each left-out reason (meta.left_out; the codes stay in meta.left_out_ids)
LEFT_OUT_WORDS = LeftOutLabels({
    "outside": "a place outside the United States and its territories",
    "continuous": "a continuous release report (a routine, ongoing release)",
    "potential": "a release the Center marks as potential",
    "processing": "slaughter, meat or food processing waste",
    "air": "an odor, smoke or a release to the air",
    "whey_or_milk": "whey or milk",
    "dead_animals": "dead animals",
    "pet_or_human": "a person's or a pet's waste",
    "other_material": "another material, with no livestock waste named",
    "no_livestock": "no livestock waste named",
})

PLACEHOLDER = re.compile(r"^\W*(?:unknown|unk|n/?a|none|not\s+(?:known|given|provided)|other|private|\?+)?\W*$", re.I)
UNKNOWN_UNIT = re.compile(r"\bunknown\b", re.I)
RECORD_NOTE = "A report to the U.S. Coast Guard National Response Center, as the Center recorded and published it."
TIME_NOTE = ("The Center's workbooks give no time zone. We keep each clock value as written and use calendar days only.")
COORD_NOTE = ("We convert the Center's degrees, minutes and seconds: degrees + minutes/60 + seconds/3600, signed by "
              "quadrant.")
KIND_BASIS = {
    "agency": "The Center's record of an official's report of what he or she found: \"{words}\"",
    "party": "The Center's record of the responsible party's own report: \"{words}\"",
    "official": "The Center's record of an official's report: \"{words}\"",
    "other": "A caller's report. The description names a third party (\"{words}\").",
    None: "A caller's report. The report does not say who called.",
}
UNDECIDED = "the report does not say who called"
SEWAGE_BASIS = "The same NRC report (the same SEQNOS) is listed among the Center's sewage and wastewater reports."


def text(v) -> str:
    return N.text(v)


# ---------------------------------------------------------------- selection

def materials(row: dict) -> list[str]:
    return [text(m.get("NAME_OF_MATERIAL")) for m in row.get("MATERIAL_INVOLVED") or []]


def description(row: dict) -> str:
    return text((row.get("INCIDENT_COMMONS") or {}).get("DESCRIPTION_OF_INCIDENT"))


def candidate(row: dict) -> bool:
    """A report one of whose material lines or whose description names a farm word (CANDIDATE_MATERIAL,
    CANDIDATE_TEXT); by a material line alone, not when every such line names oil, fuel or a sewage lagoon."""
    hits = [m for m in materials(row) if CANDIDATE_MATERIAL.search(m)]
    if CANDIDATE_TEXT.search(description(row)):
        return True
    return bool(hits) and not all(MATERIAL_ONLY_NOT.search(m) for m in hits)


def _sentences(value: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.!?;\n]+", value or "") if s.strip()]


def release_said(desc: str) -> str | None:
    """The first sentence of the description that says something was released to land or water (module docstring,
    class 4), or None."""
    for s in _sentences(desc):
        if NOT_SEEN.search(s):
            continue
        if IN_WATER.search(s) and (_waste_in(s)[0] or _waste_in(s, ANIMAL_GENERIC)[0]):
            return s                    # the waste named in a water ("A STRONG SMELL OF RAW HOG SEWAGE IN THE LITTLE RIVER")
        clean = CAUSE_OF_RELEASE.sub(" ", s)
        for m in RELEASE_VERB.finditer(clean):
            if not AIR_OBJECT.match(clean[m.end():]):
                return s
    return None


IN_WATER = re.compile(r"\b(?:in|into)\s+(?:the\s+|a\s+|an\s+)?(?:[\w'-]+\s+){0,3}?(?:rivers?|creeks?|streams?|brooks?|"
                      r"ponds?|lakes?|bayous?|swamps?|marsh(?:es)?|wetlands?|ditch(?:es)?|canals?|bays?|harbou?rs?|"
                      r"springs?|waters?|waterways?)\b", re.I)


VERB_BEFORE_WORDS = 6      # a release verb at most this many words before the waste words acts on them
VERB_AFTER_WORDS = 25      # or at most this many words after them, the waste its subject


def waste_released(desc: str) -> str | None:
    """The first sentence of the description in which a release verb acts on the waste words (WASTE_NAMED): the verb at
    most VERB_BEFORE_WORDS words before them ("DUMPING MANURE ONTO THE CALLER'S PROPERTY") or VERB_AFTER_WORDS after
    them ("THE MANURE FROM THE CATTLE ... IS WASHING INTO A NEARBY SURFACE DITCH"); never a verb that acts on another
    material ("DUMPING JET A FUEL ONTO THE GROUND AND COVERING IT WITH HORSE MANURE"); or None."""
    for x in _sentences(desc):
        if NOT_SEEN.search(x):
            continue
        clean = CAUSE_OF_RELEASE.sub(lambda m: " " * len(m.group(0)), x)
        for w in WASTE_NAMED.finditer(clean):
            if not _waste_in(w.group(0))[0] or DENIED_BEFORE.search(clean[:w.start()]):
                continue
            before = re.findall(r"\S+", clean[:w.start()])[-VERB_BEFORE_WORDS:]
            after = re.findall(r"\S+", clean[w.end():])[:VERB_AFTER_WORDS + 1]
            if RELEASE_VERB.search(" ".join(before)) or RELEASE_VERB.search(" ".join(after)):
                return x
    return None


def _waste_in(value: str, rx: re.Pattern = WASTE_NAMED) -> tuple[str | None, str | None]:
    """(waste words, a person's or pet's waste words) of a text: the first match not denied right before it, and the
    first that a person or a pet owns."""
    kept = owned = None
    for m in rx.finditer(value or ""):
        before = value[:m.start()]
        if DENIED_BEFORE.search(before) or WASTE_ATTRIBUTE.match(value[m.end():]):
            continue
        if PERSON_BEFORE.search(before):
            owned = owned or m.group(0)
            continue
        kept = kept or m.group(0)
    return kept, owned


def livestock_waste_named(mats: list[str], desc: str) -> str | None:
    """The words that name a livestock waste in the material lines or the description (class 9's words: WASTE_NAMED,
    or an unnamed animal's waste beside a farm word or a livestock animal), or None."""
    both = "\n".join(mats + [desc])
    for v in mats + [desc]:
        w = _waste_in(v)[0]
        if w:
            return w
    living = DEAD.sub(" ", both)
    near = FARM_NAMED.search(both) or LIVESTOCK_ANIMAL.search(living) or FARM_CONTEXT.search(living)
    for v in mats + [desc]:
        g = _waste_in(v, ANIMAL_GENERIC)[0]
        if g and near:
            return f"{g}; {near.group(0)}"
    return None


def classify(row: dict) -> tuple[str, str | None]:
    """(class, words) of a candidate by the fixed rules of the module docstring: one of KEPT or LEFT_OUT, with the
    words or the field that decided."""
    c = row.get("INCIDENT_COMMONS") or {}
    d = row.get("INCIDENT_DETAILS") or {}
    mats = [m for m in materials(row) if m]
    desc = description(row)
    both = "\n".join(mats + [desc])
    st = text(c.get("LOCATION_STATE")).upper()
    if st not in US_CODES:
        return "outside", f"LOCATION_STATE: {st or '(blank)'}"
    if text(c.get("TYPE_OF_INCIDENT")).upper() == "CONTINUOUS":
        return "continuous", "TYPE_OF_INCIDENT: CONTINUOUS"
    if text(c.get("POTENTIAL_FLAG")).upper() in ("Y", "YES") and not release_said(desc):
        return "potential", "POTENTIAL_FLAG: Y"
    m = PROCESSING.search(both)
    if m:
        return "processing", m.group(0)
    blood = BLOOD.search(both)
    if blood and not livestock_waste_named(mats, desc):
        return "processing", blood.group(0)
    if mats and all(AIR_MATERIAL.search(x) for x in mats):
        return "air", "; ".join(mats)
    air = AIR_TEXT.search(desc)
    if air and text(d.get("MEDIUM_DESC")).upper() != "WATER" and not _yes_field(row.get("MATERIAL_INVOLVED") or []):
        return "air", air.group(0)
    odour = ODOUR.search(desc)
    medium_air = text(d.get("MEDIUM_DESC")).upper() == "AIR"
    if (odour or medium_air) and not release_said(desc):
        return "air", odour.group(0) if odour else "MEDIUM_DESC: AIR"
    waste = owned = None
    for v in mats + [desc]:
        w, o = _waste_in(v)
        waste, owned = waste or w, owned or o
    generic, generic_owned = None, None
    for v in mats + [desc]:
        w, o = _waste_in(v, ANIMAL_GENERIC)
        generic, generic_owned = generic or w, generic_owned or o
    farm = FARM_NAMED.search(both)
    living = DEAD.sub(" ", both)
    animal = LIVESTOCK_ANIMAL.search(living) or FARM_CONTEXT.search(living)
    if not waste and not (generic and (farm or animal)):
        if WHEY_MILK.search(both):
            return "whey_or_milk", WHEY_MILK.search(both).group(0)
        dead = DEAD.search(both)
        if dead:
            return "dead_animals", dead.group(0)
        if owned or generic_owned or (generic and PERSON_OR_PET.search(both)):
            return "pet_or_human", owned or generic_owned or generic
    if waste and mats and all(OTHER_MATERIAL.search(x) for x in mats) and \
            not any(_waste_in(x)[0] or _waste_in(x, ANIMAL_GENERIC)[0] for x in mats) and not waste_released(desc):
        return "other_material", mats[0]
    if waste:
        return "waste_named", waste
    if generic and (farm or animal):
        return "waste_named", f"{generic}; {(farm or animal).group(0)}"
    other = next((x for x in mats if OTHER_MATERIAL.search(x)), None) or \
        (OTHER_MATERIAL.search(desc).group(0) if OTHER_MATERIAL.search(desc) else None)
    if farm and not other:
        return "farm_named", farm.group(0)
    if generic:
        carrier = CARRIER.search(desc)
        if carrier:
            return "hauled", f"{generic}; {carrier.group(0)}"
        elsewhere = NOT_LIVESTOCK.search(both)
        if elsewhere:
            return "no_livestock", f"{generic}; {elsewhere.group(0)}"
        listed = next((x for x in mats if OTHER_MATERIAL.search(x)), None)
        if listed:
            return "other_material", listed
        return "animal_waste", generic
    if other:
        return "other_material", other
    return "no_livestock", None


# ---------------------------------------------------------------- the record's fields

def farm_lines(row: dict) -> list[dict]:
    """The material lines that name the waste (WASTE_NAMED or an animal's waste), else every line."""
    lines = row.get("MATERIAL_INVOLVED") or []
    farm = [m for m in lines if _waste_in(text(m.get("NAME_OF_MATERIAL")))[0]
            or _waste_in(text(m.get("NAME_OF_MATERIAL")), ANIMAL_GENERIC)[0]]
    return farm or list(lines)


def account_texts(row: dict) -> list[str]:
    """The texts of the report as the caller gave it: the description, the remedial action, the additional
    information."""
    c, d = row.get("INCIDENT_COMMONS") or {}, row.get("INCIDENT_DETAILS") or {}
    out = [text(c.get("DESCRIPTION_OF_INCIDENT")), text(d.get("DESC_REMEDIAL_ACTION")), text(d.get("ADDITIONAL_INFO"))]
    return [t.replace("_x000D_", "") for t in out if t]


def reading_copy(value: str) -> str:
    """The copy of a text the shared rules read: the Center's "RP" (the reporting party, the caller) written out
    (module docstring). The record keeps the Center's words."""
    return RP.sub(RP_WRITTEN, value or "")


def source_words(words: str | None, originals: list[str]) -> str | None:
    """Words quoted from a reading copy, in the Center's own words: "RP" put back where the copy wrote it out."""
    if not words or RP_WRITTEN not in words or any(words in t for t in originals):
        return words
    return words.replace(RP_WRITTEN, "RP")


def third_person_speaks(texts: list[str]) -> str | None:
    """The words in which a third person (the shared THIRD_PERSON) speaks in a report, or None: a text that opens on
    that person's call or report (THIRD_PARTY_OPEN: "A NEIGHBOR CALLED ..."), or that person as the speaker of a verb of
    speech (SPEECH, the speaker as the shared rules find it: "THE COMPLAINANT STATED"). A word that names no one who
    speaks ("WITNESSED", "COMPLAINING", "AFFECTING THE RESIDENTS") is none."""
    for t in texts:
        cl = S.clauses(t)
        opened = S.THIRD_PARTY_OPEN.search(cl[0]) if cl else None
        if opened and S.THIRD_PERSON.search(opened.group(0)):
            return opened.group(0).strip()
        for c in cl:
            for p in S.parts(c) or [c]:
                for v in S.SPEECH.finditer(p):
                    who = S._speaker_word(p[:v.start()])
                    if who and S.THIRD_PERSON.fullmatch(who):
                        return p[p.rfind(who, 0, v.start()):v.end()].strip()
    return None


def kind_of(row: dict) -> dict:
    """{kind, report_kind, case, words, basis, third_party} of a report by who speaks (module docstring)."""
    originals = account_texts(row)
    texts = [reading_copy(t) for t in originals]
    case, words = S.who_speaks([], texts, AGENCY)
    if case not in ("agency", "party", "official", "other"):
        a = S.log_account(texts, [text((row.get("CALLS") or {}).get("RESPONSIBLE_COMPANY"))])
        case, words = ("official", a["words"]) if a["case"] == "official" else (None, None)
    words = source_words(words, originals)
    if case in ("agency", "party", "official"):
        return {"kind": "agency_record", "report_kind": None, "case": case, "words": words, "third_party": None,
                "basis": KIND_BASIS[case].format(words=words)}
    speaker = source_words(third_person_speaks(texts), originals) if case == "other" else None
    basis = KIND_BASIS["other"].format(words=speaker) if speaker else KIND_BASIS[None]
    return {"kind": "complaint", "report_kind": "caller_report", "case": case, "words": words, "third_party": speaker,
            "basis": basis}


def _yes_field(lines: list[dict]) -> list[str]:
    return [m for m in lines if text(m.get("IF_REACHED_WATER")).upper() in ("Y", "YES")]


def water_answer(row: dict, kind: str) -> dict:
    """{answer, words, said, hedged} (module docstring): said quotes the Center's fields and the clause rules' words
    that bear on it."""
    d = row.get("INCIDENT_DETAILS") or {}
    lines = farm_lines(row)
    body = text(d.get("BODY_OF_WATER"))
    medium = text(d.get("MEDIUM_DESC")).upper()
    fields = []
    if _yes_field(lines):
        fields.append(f"IF_REACHED_WATER: {text(_yes_field(lines)[0].get('IF_REACHED_WATER'))}")
    if medium == "WATER" and body:
        fields.append(f"MEDIUM_DESC: {text(d.get('MEDIUM_DESC'))}, BODY_OF_WATER: {body}")
    desc = description(row)
    w = dict(S.water_reached([], [reading_copy(desc)])) if desc else {"answer": "not stated"}
    for k in ("words", "hedged_words"):
        if w.get(k):
            w[k] = source_words(w[k], [desc])
    if kind == "agency_record":
        if fields:
            return {"answer": "yes", "words": "; ".join(fields)}
        if w["answer"] == "yes":
            return {"answer": "yes", "words": w.get("words")}
        if w["answer"] == "no":
            return {"answer": "no", "words": w.get("words")}
        return {"answer": "not stated", "hedged": w.get("hedged_words")}
    said = fields + [x for x in (w.get("words"), w.get("hedged_words")) if x]
    coded = [f"IF_REACHED_WATER: {text(m.get('IF_REACHED_WATER'))}" for m in lines if text(m.get("IF_REACHED_WATER"))]
    return {"answer": "not stated", "hedged": "; ".join(dict.fromkeys(said or coded)) or None}


def quantity(lines: list[dict]) -> dict:
    """{quantity_as_written, volume_gal} of the farm lines: an amount above zero with its unit as written; an amount of
    0 or an unknown unit is no amount (the Center's mark for an unknown amount)."""
    said, gallons = [], []
    for m in lines:
        amt, unit = text(m.get("AMOUNT_OF_MATERIAL")), text(m.get("UNIT_OF_MEASURE"))
        try:
            positive = float(amt.replace(",", "")) > 0
        except ValueError:
            positive = False
        if not positive or UNKNOWN_UNIT.search(unit):
            continue
        said.append(" ".join(x for x in (amt, unit) if x))
        g = N.amount(m)
        if g is not None:
            gallons.append(g)
    out = {}
    if said:
        out["quantity_as_written"] = "; ".join(said)
    if len(lines) == 1 and len(gallons) == 1:
        out["volume_gal"] = gallons[0]
    return out


_OUTLINES: dict = {}


def _outline(st: str):
    if st not in _OUTLINES:
        try:
            from ingest import waters_extra as WX
            from ingest import waters_from_nhd as WFN
            _OUTLINES[st] = WFN.read_state_outlines({st}, zip_path=WX.states_zip(download=False)).get(st)
        except Exception:               # no outline file here: the status build checks the point again
            _OUTLINES[st] = None
    return _OUTLINES[st]


def point(row: dict, st: str) -> tuple[float | None, float | None]:
    """The Center's point (fed_nrc.point), never 0, 0, and only inside the record's state where its outline is here."""
    lat, lon = N.point(row.get("INCIDENT_COMMONS") or {})
    if lat is None or (abs(lat) < 1e-9 and abs(lon) < 1e-9):
        return None, None
    g = _outline(st)
    if g is not None:
        from build import provisional_outfalls as P
        if P.coord_problem(lat, lon, st, {st: g}) is not None:
            return None, None
    return lat, lon


def name_of(v) -> str | None:
    s = text(v)
    return None if not s or PLACEHOLDER.match(s) else s


def make_record(seq: str, saved: dict, at: str) -> dict:
    """The record of a kept report from its saved joined row."""
    row = saved["row"]
    year = int(saved["file_year"])
    c, d, call = row.get("INCIDENT_COMMONS") or {}, row.get("INCIDENT_DETAILS") or {}, row.get("CALLS") or {}
    st = text(c.get("LOCATION_STATE")).upper()
    cls, cls_words = classify(row)
    kind = kind_of(row)
    w = water_answer(row, kind["kind"])
    lines = farm_lines(row)
    material = "; ".join(dict.fromkeys(text(m.get("NAME_OF_MATERIAL")) for m in lines if text(m.get("NAME_OF_MATERIAL"))))
    q = quantity(lines)
    company = name_of(call.get("RESPONSIBLE_COMPANY"))
    animal, animal_basis = S.animal_of(material or None, company, None, [reading_copy(description(row))])
    if animal_basis and animal_basis.startswith("the incident statement"):
        animal_basis = "the description of the incident" + animal_basis[len("the incident statement"):]
    farm = {"record_kind": kind["kind"], "animal": animal, "water_reached": w["answer"]}
    if kind["report_kind"]:
        farm["report_kind"] = kind["report_kind"]
    if material:
        farm["material_as_written"] = material
    if animal_basis:
        farm["animal_basis"] = animal_basis
    if w["answer"] == "yes" and w.get("words"):
        farm["water_reached_words"] = w["words"]
    if q.get("quantity_as_written"):
        farm["quantity_as_written"] = q["quantity_as_written"]
    if name_of(c.get("INCIDENT_CAUSE")):
        farm["cause_as_written"] = text(c.get("INCIDENT_CAUSE"))
    if company:
        farm["facility_as_written"] = company
    it, rt = N.source_time(c.get("INCIDENT_DATE_TIME")), N.source_time(call.get("DATE_TIME_RECEIVED"))
    occurred = text(c.get("INCIDENT_DTG")).upper() == "OCCURRED"
    lat, lon = point(row, st)
    street = "; ".join(dict.fromkeys(text(c.get(k)) for k in ("INCIDENT_LOCATION", "LOCATION_ADDRESS",
                                                              "LOCATION_STREET1", "LOCATION_STREET2") if text(c.get(k))))
    raw = deepcopy(row)
    raw.update(state=st, county=c.get("LOCATION_COUNTY"), municipality=c.get("LOCATION_NEAREST_CITY"),
               street=street or None, tributary_of=d.get("TRIBUTARY_OF"), incident_time=it, report_time=rt,
               file_year=year, file_url=N.url(year), time_basis=N.NOTE, time_note=TIME_NOTE,
               record_note=RECORD_NOTE, record_kind_basis=kind["basis"], record_kind_case=kind["case"],
               selection={"class": cls, "words": cls_words}, release_secured=d.get("RELEASE_SECURED"),
               duration_text=" ".join(filter(None, [text(d.get("ESTIMATED_DURATION_OF_RELEASE")),
                                                    text(d.get("DURATION_UNIT"))])) or None,
               lookup=f"the Center's workbook CY{year % 100:02d}.xlsx ({N.url(year)}), SEQNOS {seq}",
               first_seen_at=saved.get("first_seen_at"), _read_at=saved.get("last_seen_at") or at)
    raw["clock_note"] = (f"Incident time ({text(c.get('INCIDENT_DTG'))}): {it['wall_time'] or it['text']}; "
                         f"report received: {rt['wall_time'] or rt['text']}. {N.NOTE}")
    if kind["kind"] == "complaint" and not kind["third_party"]:
        raw["_record_kind_undecided"] = UNDECIDED
    if occurred and it["wall_time"]:
        raw["started_basis"] = "occurred"
    if lat is not None:
        raw["coordinate_basis"] = COORD_NOTE
    if w["answer"] == "no" and w.get("words"):
        raw["_no_water_reason"] = f'the report says: "{w["words"]}"'
    elif w["answer"] == "not stated" and w.get("hedged"):
        raw["_water_words"] = w["hedged"]
    if saved.get("earlier"):
        raw["earlier_rows"] = saved["earlier"]
    if saved.get("gone_at"):
        raw["no_longer_listed_since"] = saved["gone_at"][:10]
    rec = event(source_id=SOURCE_ID, source_record_id=seq, event_type="farm_release", status="unknown",
                waterbody_text=name_of(d.get("BODY_OF_WATER")), lat=lat, lon=lon,
                coord_source="source" if lat is not None else None,
                started_at=N.normal_time(it) if occurred else None, ended_at=None,
                time_precision="day" if (occurred and it["wall_time"]) or rt["wall_time"] else None,
                reported_at=N.normal_time(rt), fetched_at=saved.get("last_seen_at") or at,
                material=material or None, volume_gal=q.get("volume_gal"),
                volume_text=q.get("quantity_as_written"), authority=AUTHORITY, source_url=N.url(year), raw=raw,
                parse_error=None if rt["wall_time"] else "the report's received time could not be read", farm=farm)
    rec = N.stale_start(rec)
    if not rec.get("started_at"):
        rec["raw"].pop("started_basis", None)
        if rec.get("reported_at"):
            rec["time_precision"] = "day"     # the received day stands when an old incident time is set aside
    return rec


def sewage_ids(path: Path = SEWAGE_EVENTS) -> dict[str, str]:
    """{SEQNOS: event id} of the sewage reader's records that stand (no withdrawal)."""
    doc = read_json(path, {}) or {}
    return {text(r.get("source_record_id")): r["event_id"] for r in doc.get("records") or []
            if isinstance(r, dict) and r.get("event_id") and not (r.get("raw") or {}).get("_nrc_withdrawal")}


def records(state: dict, at: str, sewage: dict[str, str] | None = None) -> tuple[list[dict], dict]:
    """(records, counts): one record per saved candidate the rules keep (classify), NRC updates linked to the report
    they update, a report the sewage reader keeps linked to its record."""
    out, left, left_ids = [], {c: 0 for c in LEFT_OUT}, {c: [] for c in LEFT_OUT}
    for seq, saved in sorted((state.get("candidates") or {}).items(), key=lambda kv: int(kv[0])):
        cls, _ = classify(saved["row"])
        if cls not in KEPT:
            left[cls] += 1
            left_ids[cls].append(seq)
            continue
        out.append(make_record(seq, saved, at))
    N.link_records(out, [])
    for r in out:
        r["raw"].pop("_placement", None)        # the sewage reader's placement mark: a farm record is placed as one
    for r in out:
        seq = r["source_record_id"]
        if sewage and seq in sewage and not r.get("duplicate_of"):
            r["duplicate_of"] = sewage[seq]
            r["raw"].update(_other_source_record=sewage[seq], _duplicate_basis=SEWAGE_BASIS)
    out.sort(key=lambda r: (r.get("reported_at") or "", r["event_id"]), reverse=True)
    counts = {"records": len(out), "agency_records": 0, "callers_reports": 0, "by_year": {}, "by_year_kind": {},
              "water_reached": {}, "undecided": 0, "duplicates_of_updates": 0, "duplicates_of_sewage": 0}
    for r in out:
        y = (r.get("reported_at") or "")[:4] or "unknown"
        k = "agency_records" if r["farm"]["record_kind"] == "agency_record" else "callers_reports"
        counts[k] += 1
        counts["by_year"][y] = counts["by_year"].get(y, 0) + 1
        counts["by_year_kind"].setdefault(y, {"agency_records": 0, "callers_reports": 0})[k] += 1
        a = r["farm"]["water_reached"]
        counts["water_reached"][a] = counts["water_reached"].get(a, 0) + 1
        counts["undecided"] += bool(r["raw"].get("_record_kind_undecided"))
        if r.get("duplicate_of"):
            counts["duplicates_of_sewage" if r["duplicate_of"].startswith(N.SOURCE_ID + ":")
                   else "duplicates_of_updates"] += 1
    counts["by_year"] = dict(sorted(counts["by_year"].items()))
    counts["by_year_kind"] = dict(sorted(counts["by_year_kind"].items()))
    return out, {"counts": counts, "left_out": left, "left_out_ids": {k: v for k, v in left_ids.items() if v}}


# ---------------------------------------------------------------- the workbooks

def slim(row: dict) -> dict:
    """A joined row with its empty cells left out."""
    out = {}
    for k, v in row.items():
        if isinstance(v, list):
            out[k] = [{a: b for a, b in m.items() if text(b)} for m in v]
        elif isinstance(v, dict):
            out[k] = {a: b for a, b in v.items() if text(b)}
    return out


def fold(state: dict, year: int, joined: list[dict], at: str) -> dict:
    """Fold one year's joined rows into the saved candidates: a new candidate saved, a saved one replaced by its newer
    row (the earlier kept), a saved one of this year that the workbook no longer lists marked gone. Returns counts."""
    cands = state.setdefault("candidates", {})
    seen, new, changed = set(), 0, 0
    for row in joined:
        seq = text((row.get("INCIDENT_COMMONS") or {}).get("SEQNOS"))
        if seq not in cands and not candidate(row):
            continue
        seen.add(seq)
        s = slim(row)
        saved = cands.get(seq)
        if saved is None:
            cands[seq] = {"row": s, "file_year": year, "first_seen_at": at, "last_seen_at": at}
            new += 1
            continue
        if saved["row"] != s:
            saved["earlier"] = ([{"row": saved["row"], "until": at}] + (saved.get("earlier") or []))[:EARLIER_KEPT]
            saved["row"] = s
            changed += 1
        saved.update(file_year=year, last_seen_at=at)
        saved.pop("gone_at", None)
    gone = 0
    for seq, saved in cands.items():
        if int(saved.get("file_year") or 0) == year and seq not in seen and not saved.get("gone_at"):
            saved["gone_at"] = at
            gone += 1
    return {"candidates": len(seen), "new": new, "changed": changed, "gone": gone}


def sewage_copy(year: int, sewage: dict, cache: dict, raw_dir: Path | None = None) -> tuple[bytes, dict] | None:
    """(content, validators) of the sewage reader's saved copy of a year (module docstring), or None. sewage: that
    reader's state of the year (its years[year]); cache: this reader's. The copy is the file the state records
    (raw_file), with the recorded size (bytes) and digest (sha256), each that is recorded checked and one of them at
    least; the state records the year complete with a validator, checked after this reader last checked it. The
    validators are the state's, of the answer the copy holds, where its digest is recorded and matched; else none."""
    validator = {"ETag": sewage.get("etag"), "Last-Modified": sewage.get("last_modified")}
    name = text(sewage.get("raw_file"))
    if not (sewage.get("complete") and any(validator.values()) and name and Path(name).name == name
            and name.endswith(f".{year}.xlsx") and (sewage.get("bytes") or sewage.get("sha256"))):
        return None
    theirs, ours = _when(sewage.get("checked_at")), _when(cache.get("checked_at"))
    if cache.get("complete") and (theirs is None or (ours is not None and theirs <= ours)):
        return None                     # this reader checked the host since: its read is the newer
    p = Path(raw_dir or RAW_DIR / N.SOURCE_ID) / name
    if not p.is_file() or (sewage.get("bytes") is not None and p.stat().st_size != sewage["bytes"]):
        return None
    content = p.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if sewage.get("sha256") and digest != sewage["sha256"]:
        return None
    return content, ({k: v for k, v in validator.items() if v} if sewage.get("sha256") else {})


def _when(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def due(year: int, cache: dict, now: datetime) -> bool:
    """Whether a year is read from the host this run (module docstring)."""
    retry = _when(cache.get("retry_after"))
    if retry and now < retry and not N.saved_before_not_posted(cache, year, now):
        return False
    if not cache.get("complete"):
        return True
    checked = _when(cache.get("checked_at"))
    if checked is None or checked > now:
        return True
    current = year == now.year or (year == now.year - 1 and now.month == 1)
    return now - checked >= (CURRENT_DUE if current else RECHECK_DUE)


class WorkbookTooLarge(ValueError):
    """An answer for one year's workbook larger than MAX_WORKBOOK_BYTES."""


class RunCost:
    """One run's requests and bytes, and the bound on one year's answer (MAX_WORKBOOK_BYTES): a declared size (a
    whole answer's Content-Length, a part's Content-Range total) over it is refused before the body is read, and a body
    is received in chunks, the year's bytes counted over every part and retry (begin starts a year), and refused when
    they pass it."""

    def __init__(self, limit: int = MAX_WORKBOOK_BYTES):
        self.requests = 0
        self.bytes = 0
        self.year_bytes = 0
        self.limit = limit

    def begin(self):
        self.year_bytes = 0

    def _too_large(self, what: str) -> WorkbookTooLarge:
        return WorkbookTooLarge(f"NRC workbook answer larger than {self.limit} bytes ({what})")

    def _declared(self, response, *args, **kwargs):
        span = N._span(response) if response.status_code == 206 else None
        size = span[2] if span else None
        if size is None and response.status_code == 200:
            try:
                size = int(response.headers.get("Content-Length") or 0) or None
            except ValueError:
                size = None
        if size is not None and size > self.limit:
            response.close()
            raise self._too_large("declared")
        return response

    def wrap(self, get):
        def counted(*a, **k):
            self.requests += 1
            hooks = dict(k.get("hooks") or {})
            prior = hooks.get("response") or []
            hooks["response"] = [*([prior] if callable(prior) else list(prior)), self._declared]
            r = get(*a, **{**k, "hooks": hooks, "stream": True})
            body = bytearray()
            try:
                for chunk in r.iter_content(RECEIVE_CHUNK):
                    body += chunk
                    self.bytes += len(chunk)
                    self.year_bytes += len(chunk)
                    if self.year_bytes > self.limit:
                        raise self._too_large("received")
            finally:
                r.close()
            r._content, r._content_consumed = bytes(body), True
            return r
        return counted


def columns_of(joined: list[dict]) -> set[str]:
    """The NEEDED_COLUMNS a workbook's joined rows carry ("SHEET.COLUMN")."""
    seen = set()
    for r in joined:
        for sheet, cols in NEEDED_COLUMNS.items():
            v = r.get(sheet)
            for x in (v if isinstance(v, list) else [v] if v else []):
                seen.update(f"{sheet}.{c}" for c in cols if c in x)
    return seen


def read_year(state: dict, year: int, content: bytes, at: str, headers: dict, origin: str) -> dict:
    """Join a workbook (fed_nrc.read_workbook), refuse it when short or re-laid out, fold it; the year's cache updated,
    its validators those of headers only (an answer's own; none for a file)."""
    cache = state["years"].setdefault(str(year), {})
    joined = N.read_workbook(content)
    last = int(cache.get("incident_rows") or 0)
    if last and len(joined) < SHORT_SHARE * last:
        raise ValueError("NRC workbook holds fewer incident rows than nine tenths of the last good read")
    seen = columns_of(joined)
    lacking = sorted((set(CORE_COLUMNS) | set(cache.get("columns") or [])) - seen)
    if lacking:
        raise ValueError(f"NRC workbook lacks columns the reader reads: {', '.join(lacking)}")
    got = fold(state, year, joined, at)
    modified = headers.get("Last-Modified")
    needed = {f"{sheet}.{c}" for sheet, cols in NEEDED_COLUMNS.items() for c in cols}
    cache.update(complete=True, incident_rows=len(joined), checked_at=at, read_from=origin,
                 sha256=hashlib.sha256(content).hexdigest(), etag=headers.get("ETag"), last_modified=modified,
                 columns=sorted(seen), columns_missing=sorted(needed - seen), **got)
    cache.pop("document_modified_at", None)
    if modified:
        try:
            cache["document_modified_at"] = parsedate_to_datetime(modified).astimezone(UTC).isoformat()
        except (TypeError, ValueError):
            pass
    for k in ("retry_after", "error", "transport_failures", "not_posted_at", "worksheets_found"):
        cache.pop(k, None)
    return got


def note_failure(cache: dict, exc: Exception, now: datetime, at: str) -> bool:
    """The year's retry clock after a failure (fed_nrc's rules); True for a connection failure."""
    soon = N.transient(exc)
    try:
        failures = max(0, int(cache.get("transport_failures") or 0)) + 1 if soon else 0
    except (TypeError, ValueError):
        failures = 1
    wait = (min(N.TRANSIENT_FIRST * 2 ** min(failures - 1, N.TRANSIENT_EXPONENT_MAX), N.TRANSIENT_MAX) if soon
            else N.FAILED_RETRY)
    later = getattr(exc, "retry_after", None)
    if soon and later:
        wait = max(wait, timedelta(seconds=later))
    cache.update(last_attempt_at=at, error=error_text(exc), retry_after=(now + wait).isoformat())
    if soon:
        cache["transport_failures"] = failures
    else:
        cache.pop("transport_failures", None)
    N.note_worksheets(cache, exc)
    return soon


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def run(argv=None, *, fetch=None, now=None, out_path=None, state_path=None, raw_dir=None, sewage_path=None,
        sewage_state_path=None, sleep=time.sleep, clock=time.monotonic, counter: RunCost | None = None) -> int:
    """One run (module docstring). --from-dir DIR reads CYyy.xlsx files from a folder (no request) for every year it
    holds. Returns 0 when every year from FROM_YEAR is read and none failed."""
    argv = list(sys.argv[1:] if argv is None else argv)
    counter = counter or RunCost()
    if fetch is None and "--from-dir" not in argv:
        with requests.Session() as session:
            get = counter.wrap(session.get)

            def one_year(y, h):
                counter.begin()
                return N.fetch_year(y, h, get=get, sleep=sleep)
            return run(argv, fetch=one_year, now=now, out_path=out_path, state_path=state_path, raw_dir=raw_dir,
                       sewage_path=sewage_path, sewage_state_path=sewage_state_path, sleep=sleep, clock=clock,
                       counter=counter)
    from_dir = _arg(argv, "--from-dir")
    start = clock()
    now = now or datetime.now(UTC)
    at = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    out_path = Path(out_path or EVENTS_DIR / f"{SOURCE_ID}.json")
    state_path = Path(state_path or STATE_PATH)
    state = read_json(state_path, {}) or {}
    years = state.setdefault("years", {})
    state.setdefault("candidates", {})
    sewage_years = (read_json(Path(sewage_state_path or SEWAGE_STATE), {}) or {}).get("years") or {}
    wanted = list(range(FROM_YEAR, now.year + 1))
    read, copies, refused, stopped, errors, attempted, last_body = [], [], [], False, [], False, False
    for year in sorted(wanted, key=lambda y: (y != now.year, y)):
        cache = years.setdefault(str(year), {})
        try:
            if from_dir:
                p = Path(from_dir) / f"CY{year % 100:02d}.xlsx"
                if not p.is_file():
                    continue
                read_year(state, year, p.read_bytes(), at, {}, "file")
                read.append(year)
                write_json(state_path, state)
                continue
            copy = sewage_copy(year, sewage_years.get(str(year)) or {}, cache, raw_dir)
            if copy is not None and hashlib.sha256(copy[0]).hexdigest() != cache.get("sha256"):
                try:
                    read_year(state, year, copy[0], at, copy[1], "the sewage reader's copy")
                except Exception as exc:        # refused (short, re-laid out): the year goes on to the host
                    refused.append(f"{year}: {error_text(exc)}")
                else:
                    copies.append(year)
                    write_json(state_path, state)
                    continue
            if not due(year, cache, now):
                continue
            if clock() - start > RUN_LIMIT_S - YEAR_RESERVE_S:
                stopped = True
                break
            if attempted:
                sleep(GAP_SECONDS if last_body else PAUSE_S)
            attempted = True
            headers = {}
            if cache.get("complete") and cache.get("etag"):
                headers["If-None-Match"] = cache["etag"]
            if cache.get("complete") and cache.get("last_modified"):
                headers["If-Modified-Since"] = cache["last_modified"]
            code, content, response_headers = fetch(year, headers)
            last_body = code != 304
            if code == 304:
                if not cache.get("complete"):
                    raise ValueError("NRC answered unchanged without a complete saved read")
                cache["checked_at"] = at
                for k in ("retry_after", "error", "transport_failures"):
                    cache.pop(k, None)
            else:
                read_year(state, year, content, at, response_headers, "host")
                read.append(year)
            write_json(state_path, state)
        except Exception as exc:
            if N.not_posted(exc, year, cache, now):
                # the new year's workbook is not posted yet: asked again the next day, no fault of the source
                N.mark_not_posted(cache, now, at)
                write_json(state_path, state)
                continue
            soon = note_failure(cache, exc, now, at)
            errors.append(f"{year}: {cache['error']}")
            write_json(state_path, state)
            if soon:
                break                   # the host is not answering: the other years wait for the next run
    seconds = round(clock() - start, 1)
    # A year with a current error is missing, whatever it answered before.
    waiting = [y for y in [now.year] if not years.get(str(y), {}).get("complete")
               and years.get(str(y), {}).get("not_posted_at") and not years.get(str(y), {}).get("error")]
    missing = [y for y in wanted if not years.get(str(y), {}).get("complete") and y not in waiting]
    recs, found = records(state, at, sewage_ids(Path(sewage_path or SEWAGE_EVENTS)))
    errors = [f"{y}: {c['error']}" for y, c in sorted(years.items()) if c.get("error")]
    state["last_run"] = {"at": at, "requests": counter.requests, "bytes": counter.bytes, "seconds": seconds,
                         "years_read": read, "years_from_copies": copies, "copies_refused": refused,
                         "stopped_at_limit": stopped}
    write_json(state_path, state)
    shown = {y: {k: v for k, v in c.items() if k not in ("sha256", "columns")} for y, c in sorted(years.items())}
    meta = {"registry_ids": [SOURCE_ID], "home": HOME, "years": shown,
            **found["counts"], "left_out": public_counts(found["left_out"], LEFT_OUT_WORDS),
            "left_out_ids": found["left_out_ids"], "candidates": len(state["candidates"]),
            "from_year": FROM_YEAR, "missing_years": missing, "last_run": state["last_run"],
            "time_basis": TIME_NOTE, "record_note": RECORD_NOTE}
    problems = errors + ([f"{len(missing)} annual files not read yet"] if missing else [])
    if problems:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(problems[:5]), meta=meta, path=out_path)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: {len(recs)} records ({found['counts']['callers_reports']} callers' reports); years read "
          f"{read}, from the sewage reader's copies {copies}; {counter.requests} requests, {counter.bytes} bytes, "
          f"{seconds} s; {len(missing)} years missing{''.join(f'; {y} not posted yet' for y in waiting)}"
          f"{'; stopped at the run limit' if stopped else ''}")
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(run())
