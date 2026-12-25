"""Complaints to the Texas Commission on Environmental Quality (TCEQ) about animal production operations, handled by its
water programs, as farm waste complaints -> data/build/events/tx-tceq-complaints-livestock.json.

Source (registry tx-tceq-complaints-livestock; public, no sign-in, no token)
  TCEQ's table "Texas Commission on Environmental Quality - Complaints" on the state's open-data portal
  (https://data.texas.gov/dataset/tdzs-qqjn; SODA https://data.texas.gov/resource/tdzs-qqjn.json): "View complaints
  received by the TCEQ with their associated Complaint Number. The information alleged by the complainant is documented
  and associated to that unique number and then further investigated. Note, a complaint may be listed more than once if
  there are multiple associated Customer Names, Released Materials, Media, and/or Effects." (the table's description,
  read 2026-12-23). Update Frequency "Daily"; no licence stated; 245,980 rows, received 2000 to 2026.

What is read (WHERE, the service's own query, its count checked)
  The rows of a complaint received on or after FROM_DAY (2000-01-01; the table's first complaint was received
  2000-03-03) whose NAICS code (naics_cd) begins 112 (animal production: 112112 cattle feedlots, 112120 dairy cattle,
  112210 hogs, 112310 poultry ...) and whose Media (media_cd, "TCEQ organizational unit divided between Air, Waste,
  and Water") is WATER. Complaints handled by the Air and Waste units are not asked for. Media is TCEQ's unit, not
  the medium the complaint is about: the table's own description of the field, "TCEQ organizational unit divided
  between Air, Waste, and Water" (https://data.texas.gov/api/views/tdzs-qqjn.json, read 2026-12-23). So the reader
  reads each complaint's allegation and keeps only those about waste or a release (the class below). Measured 2026-12-23: 985 rows, 854 complaints received 2002-12-11 to 2026-11-23 (none in 2000 or
  2001; 2023 21, 2024 26, 2025 27, 2026 21); a complaint repeats on a second row for a second NAICS code or customer.

Which complaints are kept (complaint_class: fixed words, never a model; the selection's second step; raw.allegation_class)
  A complaint is kept when its class is water_or_release or livestock_waste (KEPT). Every other class is left out and
  counted by class in meta.left_out, with the tracking numbers in meta.left_out_ids.
  The Water unit also takes the complaints about a feeding operation's odour and flies (its permits are water permits)
  and those about the drinking water systems of prison units on prison farms filed under an animal production code.
  Each complaint's class says which, on TCEQ's Program Name and the complainant's allegation (incid_desc, "Brief
  summary of the incident provided by the complainant"), in this order:
    1. Program Name PUBLIC WATER SYSTEM/SUPPLY on every row: drinking_water_system ("The complainant alleges poor
       quality drinking water with an odor and taste", TDCJ Ramsey Unit).
    2. Every NAICS code 1125 (aquaculture): aquaculture.
    3. The allegation names a water or a release (WATER_OR_RELEASE: a discharge, wastewater, runoff, an overflow,
       drainage, dumping, a spill or a leak, a creek, river, stream, bayou, lake, pond, tank or ditch, surface water,
       state water, water quality, groundwater or a well, effluent, leachate, a lagoon or a retention control
       structure): water_or_release ("The complainant alleges a discharge of wastewater into a creek in Hopkins
       County.").
    4. The allegation names manure, slurry, waste, litter or its application and no odour, flies or dust:
       livestock_waste ("alleging improper manure storage").
    5. The allegation names odour, a smell, flies, dust, a vapour or fumes: odour_flies_or_dust.
    6. The allegation names dead cattle or a carcass: carcasses.
    7. Any other allegation: no_waste_or_water_named; no allegation at all: no_allegation.

Records (one per Complaint Tracking Number, incid_track_num; event id tx-tceq-complaints-livestock:<number>;
event_type farm_release, status "unknown", no end)
  - farm.record_kind by who speaks in the row, by the shared who_speaks of ingest/ia_dnr_focomp_spills.py, no pattern
    of the reader's own (kind_of; raw.record_kind_basis quotes the words that decided; the undecided list below
    holds a record by its number). TCEQ's own words are the region's comment (incid_comment) and the action taken
    (incid_action), passed as the agency's own texts; the allegation (incid_desc, TCEQ's "Brief summary of the
    incident provided by the complainant") is the account; the agency's names are "TCEQ",
    "investigator" and the region's office as the row gives it (office_names: "REGION 04 - DFW METROPLEX", "Region 4",
    "DFW METROPLEX Regional Office"). The cases:
      "agency": TCEQ's investigators saw, measured or confirmed the release (staff_finding: "The investigators traced
        the discharge back to the retention control structure"), or TCEQ's own words, the parts that relay another's
        account taken out, say waste reached a water ("A discharge into the creek was observed"): "agency_record";
      "party": the party responsible reported its own release ("Self Reported discharge from an LMU due to equipment
        failure."): "agency_record", TCEQ's record of a reported spill;
      "official": an official who is not TCEQ's staff reports, finds or visits (the shared official_report: "A Smith
        County deputy observed manure from the dairy spilled on County Road 12"; never an official who tells another's
        account or only passes on a caller's): "agency_record", TCEQ's record of a reported spill;
      "other": the complainant's account with no such finding of TCEQ's: "complaint" (complaint, not confirmed);
      none: the row does not say who spoke: "complaint", TCEQ's own name for the record (the table lists complaints).
    Undecided (UNDECIDED, by tracking number, never a pattern): a complaint the shared rules read as TCEQ's record
    whose comment and action, read whole against the allegation, leave it in doubt that TCEQ found the release. It
    stays a "complaint" (no water "yes"), with TCEQ's words and the reason in raw.undecided and its number in
    meta.undecided; an entry the shared rules no longer read as TCEQ's, or whose quoted words TCEQ's texts no longer
    hold, is listed in meta.undecided_to_read_again and still holds the record a complaint. 15707 ("sent to the
    Enforcement Division on February 5, 2003, for unauthorized discharges into Dement Creek": a referral made before
    the complaint was received; its own visit: "There were no discharges into Dement Creek at the time of the
    investigation"); 91871 ("runoff water leaving the facility and entering Big Creek", "minimum impact on the creek",
    the structure "at the point of breaching", no discharge among the violations); 115136 ("Wastewater was observed
    standing in pools across the LMU in a trail leading onto a neighbor's property": on the LMU, its leaving not said).
    Notice Type stays in raw as written: notice_type is "Type of notice the regulated entity received for the incident,
    which will be a Notice of Violation (NOV) or Notice of Enforcement (NOE)" (TCEQ's description of the field). A
    notice says TCEQ found a violation, which may be a release or a paper failing ("failure to amend the permit"): it
    counts only through TCEQ's own words that state the release, as above (raw.notice_type, raw.notice_type_words).
  - farm.water_reached by the shared clause rules on TCEQ's own words only (water_of: water_reached_own over the
    comment and the action, the parts that relay another's account taken out, and the allegation's sentences in which
    TCEQ's staff are the subject of a finding): "yes" with its words quoted (farm.water_reached_words), "no" with
    TCEQ's words of denial, else "not stated". A water the complainant names is never a "yes"; a complaint never takes
    one. The water a "yes" names is the record's waterbody_text (an agency record only); no point (the table has none).
  - The allegation (raw.allegation, as written) is the record's description (pipeline/export/detail.py), with
    raw.description_label saying whose words they are. The regulated entity number (rn) and name stay in raw
    (raw.regulated_entities, every one the rows give, in the rows' order); the first name is
    farm.facility_as_written, as written.
  - reported_at: Complaint Received Date (incid_rcvd_dt, "Date TCEQ was notified of the incident through a filed
    complaint"), day precision: the table gives dates only (every value is midnight). The portal states no time zone,
    so the day is read on Texas's clock (America/Chicago), said on the record (raw.time_note). No started_at: the
    table gives no time of a release. Incident Start Date and Incident End Date stay in raw with the status, the
    investigation's status and their dates: in the complaints of 2023 on they follow the receipt (the investigation's
    visit), and older complaints give dates before it (36559: received 2004-03-17, start 2004-01-20; 23531: received
    2003-07-02, start 1997-05-14), so neither is read as the time of a release.
  - animal: from the NAICS code (NAICS_ANIMAL: 11211x cattle, 11212x dairy cattle, 1122x hogs, 1123x poultry; two
    animals mixed), else the shared words of ingest/ia_dnr_focomp_spills.py animal_of on the entity's name ("WJ DAIRY"
    -> cattle), else "not stated".
  - raw.county "<Name> County" (tx_transforms.county_name) places the record on the state's and the county's lists.
  - source_url: the table's own query for the complaint's number.

Saved state and failed reads (data/build/tx-tceq-complaints-livestock-state.json)
  The query is read whole: the service's count, then pages of PAGE_ROWS (5,000) rows in the order of the tracking
  number until the rows read equal the count (ingest/socrata_query.py read_all). A read is refused, and the saved
  complaints stay (meta.errors, state.table.last_failure; the feed's health false until a read succeeds), when a
  request fails, an answer cannot be used, a page is empty or short before the count is reached, the rows differ from
  the count, the run passes its time limit (WALL_S), a row lacks its tracking number or holds a field the reader reads
  in another form, the rows or the complaints are fewer than SHORT_SHARE (nine tenths) of the last good read's, the
  complaints are fewer than SHORT_SHARE of the saved ones still listed, or a field the reader uses (FILLED) is filled
  on fewer rows than SHORT_SHARE of the last good read's share (a renamed or emptied column). A row a complaint no
  longer holds is kept (raw.rows_from_an_earlier_read) and still read; a complaint a good read no longer holds keeps
  its record: raw.no_longer_listed_since (the day of the first read without it) and raw.last_seen_in_source.

What a run costs (meta.requests)
  Once in CHECK_H (20) hours, counted from each attempt (a failed first read too): the count (one request, a few
  bytes) and one page per 5,000 rows (one page, about 1.4 MB, on 2026-12-23): 2 requests a day, none on the other
  hourly runs. Each answer is held to MAX_BYTES while it is received; a read stops after WALL_S seconds.

Run from pipeline/: python -m ingest.tx_tceq_complaints_livestock [--at ISO] [--state PATH] [--out PATH]
    [--raw-dir DIR] [--file ROWS.json]
  --file reads a saved rows answer (the service's JSON list) instead of the network; its own length stands for the
  service's count.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import BUILD_DIR, EVENTS_DIR, RAW_DIR, error_text, event, now_iso, read_json, stamp, write_events
from common import write_json
from ingest import ia_dnr_focomp_spills as S
from ingest import socrata_query as Q
from ingest import tx_transforms as TXT
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts

SOURCE_ID = "tx-tceq-complaints-livestock"
DATASET = "tdzs-qqjn"
URL = f"https://data.texas.gov/resource/{DATASET}.json"
PAGE = f"https://data.texas.gov/dataset/{DATASET}"
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
AUTHORITY = "Texas Commission on Environmental Quality, complaints"
CREDIT = "Texas Commission on Environmental Quality, Complaints (data.texas.gov)"
FROM_DAY = "2000-01-01"     # the table's first complaint was received 2000-03-03
WHERE = f"starts_with(naics_cd,'112') AND media_cd='WATER' AND incid_rcvd_dt >= '{FROM_DAY}T00:00:00'"
MAX_BYTES = 40_000_000      # one page's answer larger than this is refused (1.4 MB for 985 rows on 2026-12-23)
WALL_S = 300                # a read stops, unused, after this many seconds of the run
CHECK_H = 20                # the table is read once in this many hours (daily on an hourly run)
SHORT_SHARE = 0.9
NEEDED = ("incid_track_num", "rn", "reg_ent_name", "incid_rcvd_dt", "media_cd", "pgm_name", "incid_desc", "county",
          "notice_type", "naics_cd", "start_dt", "end_dt", "inc_status", "incid_status_dt", "invest_status",
          "invest_status_dt", "invest_num", "incid_comment", "incid_action", "region_for_rn")
NOTICE_FIELD = ("Type of notice the regulated entity received for the incident, which will be a Notice of Violation "
                "(NOV) or Notice of Enforcement (NOE)")
NOTICE_WORDS = {"NOV": "Notice of Violation", "NOE": "Notice of Enforcement"}
RECORD_NOTE = ("A complaint received by TCEQ about an animal production operation, handled by its water programs, as "
               "the table records it. The complaint's own words are the complainant's allegation.")
DESCRIPTION_LABEL = "The complainant's allegation, as TCEQ recorded it (Incident Description)"
# record_kind by who speaks in the row (the shared who_speaks; module docstring): TCEQ's names beside the region's office
AGENCY = ("TCEQ", "investigator")
KIND = {"agency": "agency_record", "party": "agency_record", "official": "agency_record", "other": "complaint",
        None: "complaint"}
KIND_BASIS = {
    "agency": "TCEQ's own words record what its investigators saw, measured or confirmed: \"{words}\"",
    "party": "the responsible party's own report of its release, in TCEQ's record: \"{words}\"",
    "official": "an official's own report, in TCEQ's record: \"{words}\"",
    "other": "the complainant's account, with no finding of a release in TCEQ's comment and action: \"{words}\"",
    None: "TCEQ's complaint record with its tracking number; the row does not say who made the complaint",
}
# Complaints the shared rules read as TCEQ's record whose comment and action leave the release in doubt (module
# docstring): tracking number -> (TCEQ's words, each as written in its comment or action; the reason). Each stays a
# complaint.
UNDECIDED = {
    "15707": (("The facility was sent to the Enforcement Division on February 5, 2003, for unauthorized discharges "
               "into Dement Creek",
               "There were no discharges into Dement Creek at the time of the investigation."),
              "TCEQ's words of a release are a referral made before the complaint was received; the investigation of "
              "the complaint found no discharge"),
    "91871": (("made field tests of runoff water leaving the facility and entering Big Creek",
               "the runoff measured had minimum impact on the creek",
               "The RCS was without freeboard and was at the point of breaching the dam.",
               "The violations include; inadequate freeboard, failing to maintain freeboard records and unpolluted "
               "water allowed to flow into the retention structure"),
              "TCEQ names no waste in the runoff it measured, the retention structure had not overflowed, and the "
              "violations name no discharge"),
    "115136": (("Wastewater was observed standing in pools across the LMU in a trail leading onto a neighbor's "
                "property.",
                "This was a repeat violation and was referred to enforcement."),
               "TCEQ places the standing wastewater on the farm's land and does not say it left the property; the "
               "violation is not named"),
}
UNDECIDED_BASIS = "the complainant's account; TCEQ's comment and action leave the release in doubt ({reason}): {words}"
TIME_NOTE = ("The table gives dates without times and states no time zone; each date is read as the day on Texas's "
             "clock ({zone}).")
DATES_NOTE = ("Incident Start Date and Incident End Date are kept as written. In the complaints received since 2023 they "
              "follow the date TCEQ received the complaint; older complaints give dates before it. They are not read "
              "as the time of a release.")

# ---------------------------------------------------------------- the complaint classes (module docstring)
CLASSES = ("water_or_release", "livestock_waste", "no_allegation", "drinking_water_system", "aquaculture",
           "odour_flies_or_dust", "carcasses", "no_waste_or_water_named")
KEPT = ("water_or_release", "livestock_waste")
# the public phrase of each class left out (meta.left_out; the classes stay in meta.left_out_ids and raw)
LEFT_OUT_WORDS = LeftOutLabels({
    "no_allegation": "no allegation written",
    "drinking_water_system": "a drinking water system",
    "aquaculture": "a fish farm (aquaculture)",
    "odour_flies_or_dust": "an odor, flies or dust",
    "carcasses": "dead livestock or a carcass",
    "no_waste_or_water_named": "no waste or water named",
})
ZONE = "America/Chicago"
FILLED = NEEDED             # every field the reader reads is checked for continuity
DRINKING_PROGRAM = "PUBLIC WATER SYSTEM/SUPPLY"
WATER_OR_RELEASE = re.compile(
    r"\b(?:discharg\w*|waste\s*-?\s*waters?|run\s*-?\s*offs?|overflow\w*|drain\w*|dump\w*|spill\w*|leak\w*|creeks?|"
    r"rivers?|streams?|bayous?|lakes?|ponds?|tanks?|ditch(?:es)?|surface\s+waters?|state\s+waters?|waters?\s+of\s+the\s+"
    r"state|water\s+quality|ground\s*water|wells?|effluent|leachate|lagoons?|RCS|retention\s+control\s+structures?|"
    r"playas?)\b", re.I)
LIVESTOCK_WASTE = re.compile(r"\b(?:manure|slurry|wastes?|litter|(?:over)?applications?|appl(?:y|ies|ied|ying))\b", re.I)
ODOUR = re.compile(r"\b(?:odou?rs?|odorous|smell\w*|stench|fl(?:y|ies)|dust|vapou?rs?|fumes)\b", re.I)
CARCASS = re.compile(r"\b(?:dead\s+(?:cattle|cows?|calves|hogs?|pigs?|chickens?|animals?|livestock)|carcass(?:es)?|"
                     r"disposing\s+of\s+(?:the\s+)?(?:cattle|cows?|animals?|livestock))\b", re.I)
# the NAICS code's animal (the 2022 NAICS: 11211 beef cattle ranching and farming, including feedlots; 11212 dairy
# cattle and milk production; 1122 hog and pig farming; 1123 poultry and egg production); any other code names none of
# the animals the site lists
NAICS_ANIMAL = (("11211", "cattle"), ("11212", "cattle"), ("1122", "swine"), ("1123", "poultry"))


def clean(v) -> str | None:
    s = " ".join(str(v).split()) if v is not None else ""
    return s or None


def complaint_class(rows: list[dict]) -> str:
    """The class of a complaint's rows (CLASSES; module docstring)."""
    if rows and all(clean(r.get("pgm_name")) == DRINKING_PROGRAM for r in rows):
        return "drinking_water_system"
    codes = [clean(r.get("naics_cd")) or "" for r in rows]
    if codes and all(c.startswith("1125") for c in codes):
        return "aquaculture"
    text = " ".join(dict.fromkeys(t for t in (clean(r.get("incid_desc")) for r in rows) if t))
    if not text:
        return "no_allegation"
    if WATER_OR_RELEASE.search(text):
        return "water_or_release"
    odour = ODOUR.search(text)
    if LIVESTOCK_WASTE.search(text) and not odour:
        return "livestock_waste"
    if odour:
        return "odour_flies_or_dust"
    if CARCASS.search(text):
        return "carcasses"
    return "no_waste_or_water_named"


# ---------------------------------------------------------------- the network

def read_table(counter: Requests, get=None, deadline: float | None = None) -> dict:
    """{count, rows} of the whole query, paged, its count checked (module docstring); QueryError when any part is not
    whole."""
    read = Q.read_all(URL, WHERE, "incid_track_num, :id", counter, SOURCE_ID, MAX_BYTES,
                      deadline if deadline is not None else time.monotonic() + WALL_S, get)
    Q.check_rows(read["rows"], NEEDED, "incid_track_num", "the rows answer")
    return read


def saved_answer(path: str) -> dict:
    rows = Q.check_rows(json.loads(Path(path).read_text(encoding="utf-8")), NEEDED, "incid_track_num",
                        f"saved answer {Path(path).name}")
    return {"count": len(rows), "rows": rows}


# ---------------------------------------------------------------- the state

def by_complaint(rows: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["incid_track_num"].strip(), []).append(r)
    return out


def fold(state: dict, read: dict, at: str) -> None:
    """Merge a whole read into state (fold_groups, keyed on the complaint number)."""
    fold_groups(state, "complaints", by_complaint(read["rows"]), read, at, FILLED, "complaints")


def _row_key(r: dict) -> str:
    return json.dumps(r, sort_keys=True, ensure_ascii=False)


def fold_groups(state: dict, name: str, got: dict[str, list[dict]], read: dict, at: str, filled: tuple[str, ...],
                noun: str) -> None:
    """Merge a whole read, grouped by key, into state[name]; QueryError, before anything is folded, when it holds no
    row, fewer rows or groups than SHORT_SHARE of the last good read's, fewer groups than SHORT_SHARE of the saved
    ones still listed, or fills a field the reader uses on fewer rows than the last good read did (Q.check_fill).
    A row a group no longer holds is kept (earlier_rows) and still read; a group gone keeps its record."""
    saved = state.setdefault(name, {})
    listed = [k for k, c in saved.items() if not c.get("gone_at")]
    t = state.get("table") or {}
    last, last_rows = t.get(noun) or 0, t.get("rows") or 0
    rows = read["rows"]
    if not got:
        raise Q.QueryError(f"the query answered no row: the saved {noun} stay")
    if len(rows) < SHORT_SHARE * last_rows:
        raise Q.QueryError(f"the query holds {len(rows)} rows where the last read held {last_rows}: a short answer, "
                           f"the saved {noun} stay")
    if len(got) < SHORT_SHARE * last:
        raise Q.QueryError(f"the query holds {len(got)} {noun} where the last read held {last}: a short answer, the "
                           f"saved {noun} stay")
    if len(got) < SHORT_SHARE * len(listed):
        raise Q.QueryError(f"the query holds {len(got)} {noun} where {len(listed)} are saved: a short answer, the "
                           f"saved {noun} stay")
    shares = Q.fill_shares(rows, filled)
    Q.check_fill(t.get("filled"), shares, "the rows answer")
    for k, new in got.items():
        c = saved.setdefault(k, {"first_seen_at": at})
        have = {_row_key(r) for r in new}
        kept = [r for r in (c.get("rows") or []) + (c.get("earlier_rows") or []) if _row_key(r) not in have]
        c["rows"] = new
        if kept:
            c["earlier_rows"] = list({_row_key(r): r for r in kept}.values())
        c["last_seen_at"] = at
        c.pop("gone_at", None)
    for k, c in saved.items():
        if k not in got and not c.get("gone_at"):
            c["gone_at"] = at
    t = state.setdefault("table", {})
    t.pop("last_failure", None)
    t.update({"read_at": at, "count": read["count"], "rows": len(rows), noun: len(got), "filled": shares})


def all_rows(c: dict) -> list[dict]:
    """A saved group's rows: the last read's, then the rows an earlier read held that it no longer does."""
    return (c.get("rows") or []) + (c.get("earlier_rows") or [])


# ---------------------------------------------------------------- the record

def day_of(v) -> str | None:
    """YYYY-MM-DD of a SODA calendar date ("2024-10-09T00:00:00.000"), or None."""
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?)?", str(v or "").strip())
    if not m:
        return None
    try:
        datetime.strptime(m.group(1), "%Y-%m-%d")
    except ValueError:
        return None
    return m.group(1)


def local_day(day: str | None, zone: str) -> str | None:
    """The ISO of a day's start on the zone's clock (precision day)."""
    if not day:
        return None
    y, mo, d = (int(x) for x in day.split("-"))
    return datetime(y, mo, d, tzinfo=ZoneInfo(zone)).isoformat()


def animal_from(rows: list[dict], name: str | None) -> tuple[str, str | None]:
    """(animal, basis) from the NAICS codes (NAICS_ANIMAL), else the entity's name by the shared words, never a
    model."""
    codes = list(dict.fromkeys(c for c in (clean(r.get("naics_cd")) for r in rows) if c))
    found = list(dict.fromkeys(a for c in codes for p, a in NAICS_ANIMAL if c.startswith(p)))
    if found:
        words = ", ".join(f'"{c}"' for c in codes)
        return ("mixed" if len(found) > 1 else found[0]), f"the NAICS code: {words}"
    animal, basis = S.animal_of(None, None, name)
    return animal, basis


def firsts(rows: list[dict], field: str) -> str | None:
    return next((v for v in (clean(r.get(field)) for r in rows) if v), None)


def every(rows: list[dict], *fields: str) -> list[str]:
    """Every distinct value of the fields over the rows, in order (a complaint repeats on rows)."""
    return list(dict.fromkeys(t for r in rows for t in (clean(r.get(f)) for f in fields) if t))


def tceq_texts(rows: list[dict]) -> list[str]:
    """TCEQ's own words: the region's comment (incid_comment) and the action taken (incid_action)."""
    return every(rows, "incid_comment", "incid_action")


def allegation_texts(rows: list[dict]) -> list[str]:
    """The complainant's allegation as TCEQ recorded it (incid_desc)."""
    return every(rows, "incid_desc")


def office_names(rows: list[dict]) -> tuple[str, ...]:
    """The agency's names for the row (who_speaks's agency): "TCEQ", "investigator" and the region's office as the rows
    give it (region_for_rn "REGION 04 - DFW METROPLEX": the field, "REGION 04", "Region 4", and the place's office as
    TCEQ writes it, "DFW METROPLEX Regional Office", "... Region Office", "... Office")."""
    out = list(AGENCY)
    for v in every(rows, "region_for_rn"):
        out.append(v)
        m = re.fullmatch(r"(?i)(region)\s+0*(\d+)(?:\s*-\s*(.+))?", v)
        if not m:
            continue
        out += [f"{m.group(1)} {m.group(2).zfill(2)}", f"Region {m.group(2)}"]
        if m.group(3):
            out += [f"{m.group(3)} {w}" for w in ("Regional Office", "Region Office", "Office")]
    return tuple(dict.fromkeys(out))


def kind_of(rows: list[dict]) -> tuple[str, str | None, str | None]:
    """(record_kind, case, words) by the shared who_speaks (module docstring): TCEQ's comment and action as the agency's
    own texts, the allegation as the account, the office's names as the agency."""
    case, words = S.who_speaks(tceq_texts(rows), allegation_texts(rows), office_names(rows))
    return KIND[case], case, words


def held_of(key: str, rows: list[dict], kind: str) -> dict | None:
    """raw.undecided of a complaint in UNDECIDED (module docstring), else None: TCEQ's words and the reason, whether
    TCEQ's texts still hold the words and whether the shared rules read the record as TCEQ's."""
    if key not in UNDECIDED:
        return None
    words, reason = UNDECIDED[key]
    own = " ".join(tceq_texts(rows))
    return {"tceq_words": list(words), "reason": reason, "words_found": all(w in own for w in words),
            "read_as_tceqs_record": kind == "agency_record"}


def staff_texts(rows: list[dict]) -> list[str]:
    """TCEQ's own texts, then the allegation's sentences in which TCEQ's staff are the subject of a finding (the shared
    staff_finding: "Investigators responded to the complaint and observed wastewater entering the creek")."""
    names = office_names(rows)
    return tceq_texts(rows) + [c for t in allegation_texts(rows) for c in S.clauses(t) if S.staff_finding([c], names)]


def water_of(rows: list[dict], kind: str) -> dict:
    """{answer, words, waterbody_text, hedged_words} on TCEQ's own words (staff_texts) by the shared water_reached_own:
    a part that relays another's account decides nothing. A complaint takes no "yes": its words are kept as hedged."""
    w = S.water_reached_own([], staff_texts(rows))
    if kind == "complaint" and w["answer"] == "yes":
        return {"answer": "not stated", "words": None, "waterbody_text": None, "hedged_words": w.get("words")}
    return w


def record(key: str, c: dict, at: str) -> tuple[dict | None, str]:
    """(the farm_release record of a saved complaint or None, its class)."""
    rows = all_rows(c)
    cls = complaint_class(rows)
    if cls not in KEPT:
        return None, cls
    entities = list(dict.fromkeys((clean(r.get("rn")), clean(r.get("reg_ent_name"))) for r in rows
                                  if clean(r.get("rn")) or clean(r.get("reg_ent_name"))))
    name = next((n for _, n in entities if n), None)
    county_raw = firsts(rows, "county")
    county = TXT.county_name(county_raw)
    zone = ZONE
    received = day_of(firsts(rows, "incid_rcvd_dt"))
    animal, basis = animal_from(rows, name)
    kind, case, case_words = kind_of(rows)
    held = held_of(key, rows, kind)
    if held:
        kind = "complaint"
    w = water_of(rows, kind)
    farm = {"record_kind": kind, "animal": animal, "water_reached": w["answer"]}
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if basis:
        farm["animal_basis"] = basis
    if name:
        farm["facility_as_written"] = name
    notices = list(dict.fromkeys(n for n in (clean(r.get("notice_type")) for r in rows) if n))
    raw = {"complaint_number": key, "state": "TX", "county_as_written": county_raw,
           "regulated_entities": [{"rn": rn, "name": n} for rn, n in entities],
           "naics_codes": list(dict.fromkeys(x for x in (clean(r.get("naics_cd")) for r in rows) if x)),
           "media": firsts(rows, "media_cd"), "program": firsts(rows, "pgm_name"),
           "allegation": firsts(rows, "incid_desc"), "allegation_basis": ("Incident Description, TCEQ's \"Brief "
                                                                          "summary of the incident provided by the "
                                                                          "complainant\""),
           "description_label": DESCRIPTION_LABEL,
           "record_kind_basis": (UNDECIDED_BASIS.format(reason=held["reason"], words="; ".join(
               f'"{t}"' for t in held["tceq_words"])) if held and held["read_as_tceqs_record"]
                                 else KIND_BASIS[case].format(words=case_words)),
           "region_comment": firsts(rows, "incid_comment"), "action": firsts(rows, "incid_action"),
           "region": firsts(rows, "region_for_rn"), "status": firsts(rows, "inc_status"),
           "status_date": day_of(firsts(rows, "incid_status_dt")),
           "investigation_status": firsts(rows, "invest_status"),
           "investigation_status_date": day_of(firsts(rows, "invest_status_dt")),
           "investigation_number": firsts(rows, "invest_num"),
           "incident_start_date": day_of(firsts(rows, "start_dt")), "incident_end_date": day_of(firsts(rows, "end_dt")),
           "dates_note": DATES_NOTE, "received_date": received, "allegation_class": cls,
           "record_note": RECORD_NOTE, "time_zone": zone, "time_note": TIME_NOTE.format(zone=zone),
           "rows": c.get("rows") or [], "first_seen_at": c.get("first_seen_at"), "_last_seen_in_source": c.get("last_seen_at")}
    if county:
        raw["county"] = county
    if notices:
        raw["notice_type"] = "; ".join(notices)
        raw["notice_type_words"] = "; ".join(NOTICE_WORDS.get(n.upper(), n) for n in notices)
        raw["notice_type_field"] = NOTICE_FIELD
    if w["answer"] == "no":
        raw["_no_water_reason"] = w.get("words")
    elif w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    if held:
        raw["undecided"] = held
    if c.get("earlier_rows"):
        raw["rows_from_an_earlier_read"] = c["earlier_rows"]
    if c.get("gone_at"):
        raw["no_longer_listed_since"] = c["gone_at"][:10]
        raw["last_seen_in_source"] = (c.get("last_seen_at") or "")[:10] or None
    water = w.get("waterbody_text") if kind == "agency_record" and w["answer"] == "yes" else None
    rec = event(source_id=SOURCE_ID, source_record_id=key, event_type="farm_release", status="unknown",
                waterbody_text=water, lat=None, lon=None, coord_source=None, started_at=None, ended_at=None,
                time_precision="day" if received else None, reported_at=local_day(received, zone), published_at=None,
                source_updated_at=None, fetched_at=c.get("last_seen_at") or at, material=None, volume_gal=None,
                volume_text=None, estimate_flag="unknown", authority=AUTHORITY,
                source_url=f"{URL}?incid_track_num={key}", raw=raw,
                parse_error=None if received else "no Complaint Received Date the reader can read", farm=farm)
    return rec, cls


def records(state: dict, at: str) -> tuple[list[dict], dict, dict]:
    """(records, the complaints left out counted by class, their tracking numbers by class), newest first."""
    out, left, ids = [], {}, {}
    for key, c in sorted((state.get("complaints") or {}).items()):
        r, cls = record(key, c, at)
        if r is None:
            left[cls] = left.get(cls, 0) + 1
            ids.setdefault(cls, []).append(key)
        else:
            out.append(r)
    out.sort(key=lambda r: (r["reported_at"] or "", r["event_id"]), reverse=True)
    return out, dict(sorted(left.items())), dict(sorted(ids.items()))


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def main(argv=None, get=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    raw_dir = Path(_arg(argv, "--raw-dir") or RAW_DIR / SOURCE_ID)
    saved_file = _arg(argv, "--file")
    state = read_json(state_path, {}) or {}
    t = state.setdefault("table", {})
    counter, errors, note, read = Requests(None), [], "not due", None
    if saved_file or hours_since(t.get("checked_at"), at) >= CHECK_H:
        if not saved_file:
            t["checked_at"] = at        # the attempt: a read that fails is tried again after the interval
        try:
            read = saved_answer(saved_file) if saved_file else read_table(counter, get)
            fold(state, read, at)
            note = f"read: {read['count']} rows"
        except (requests.RequestException, ValueError, OSError) as e:
            read, note = None, "failed"
            errors.append(f"table: {error_text(e)}")
            t["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = (state.get("table") or {}).get("last_failure")
    if lf and not errors:
        errors.append(f"table: the read of {lf.get('at')} failed ({lf.get('reason')}); the next read is due "
                      f"{CHECK_H} hours after it")
    if read and not saved_file:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "count": read["count"],
                                                             "rows": read["rows"]}))
    write_json(state_path, state)
    recs, left, left_ids = records(state, at)
    held = [r for r in recs if r["raw"].get("undecided")]
    by_year: dict = {}
    for r in recs:
        y = (r["raw"].get("received_date") or "")[:4]
        by_year[y] = by_year.get(y, 0) + 1
    meta = {"registry_ids": [SOURCE_ID], "url": URL, "page": PAGE, "where": WHERE, "credit": CREDIT,
            "requests": counter.made, "time_limit_s": WALL_S,
            "table": {"note": note, **(state.get("table") or {})},
            "complaints_saved": len(state.get("complaints") or {}), "records": len(recs), "complaints": len(recs),
            "record_kinds": {k: sum(1 for r in recs if r["farm"]["record_kind"] == k)
                             for k in ("agency_record", "complaint")},
            "water_reached": {a: sum(1 for r in recs if r["farm"]["water_reached"] == a)
                              for a in ("yes", "no", "not stated")},
            "kept_classes": {k: sum(1 for r in recs if r["raw"]["allegation_class"] == k) for k in KEPT},
            "left_out": public_counts(left, LEFT_OUT_WORDS), "left_out_ids": left_ids, "by_year": dict(sorted(by_year.items())),
            "no_longer_listed": sorted(r["source_record_id"] for r in recs if r["raw"].get("no_longer_listed_since")),
            "undecided": sorted((r["source_record_id"] for r in held), key=int),
            "undecided_to_read_again": sorted((r["source_record_id"] for r in held if not (
                r["raw"]["undecided"]["words_found"] and r["raw"]["undecided"]["read_as_tceqs_record"])), key=int),
            "time_reading": "dates only, on Texas's clock (America/Chicago)",
            "errors": errors[:10], "cadence": f"the count and the rows, paged, once in {CHECK_H} hours"}
    if not state.get("complaints"):
        write_events(SOURCE_ID, [], ok=False, error="; ".join(errors[:5]) or "no table read yet", meta=meta, path=out)
    elif errors:
        write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
    else:
        write_events(SOURCE_ID, recs, meta=meta, path=out)
    kinds = meta["record_kinds"]
    print(f"{SOURCE_ID}: table {note}; {len(recs)} records ({kinds['agency_record']} agency records, "
          f"{kinds['complaint']} complaints), {sum(left.values())} complaints left out; {counter.made} requests")
    return 0 if state.get("complaints") else 1


if __name__ == "__main__":
    sys.exit(main())
