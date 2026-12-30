"""What a source says about one report beyond the common fields, as named and typed fields, and the later
records of the same event (owner, 2026-11-17: "we would want to share as much detail as we had available
from the source"; site docs/decisions.md item 31).

    detail_of(e)         -> dict   the record's `detail`: only the fields in FIELDS, each read from a source key
                                    named in SOURCES (a key nobody named stays out), public source text preserved
    links_of(events)     -> {event_id: {"later_volume": {...}, "linked_records": [...]}}
    cell_detail(detail)  -> dict   the subset the report tables carry (events.json, waters/<slug>.json)
    enrich(events)       -> None   both, written onto each record in place (the export calls it on the public
                                    records; `python -m export.detail <out>` applies it to an existing
                                    out/ directory, for a check against a real export)

FIELDS (every value is the source's own, never converted; a field the source does not give is left out):
  report_kind           the source's name for this kind of record ("Verified Data Report", "Public Notification
                        Report, Initial-Ceased", NY-Alert "Close", EPA "Sewer Overflow/Bypass Event Report")
  cause                 the cause in the source's words
  weather               the weather in the source's words ("Rain 1-2\" per hour", "Dry")
  rainfall_in           rainfall the source reports, in inches (each mapped field is an inch field), as written
  rainfall_label        what that rainfall figure is, in the source's terms ("Rainfall", "Total rainfall",
                        "Rainfall before the event")
  duration_text         the duration as the source gives it ("0 hours, 20 minutes", "30 Minutes - Ended", "19.00 hours")
  volume_qualifier      how the source says the volume was found, one of QUALIFIERS, set only where the source or
                        the law behind it says so (SOURCES: MassDEP notices estimate by statute, Verified Data
                        Reports are the permittee's verified figure; NEORSD models its volumes)
  volume_method         how the volume was determined, in the source's words ("Best Professional Judgement",
                        "flow meter")
  volume_to_water_gal   gallons the source says reached a water (a number, as the source gives it)
  water_reach           whether the source says the overflow reached a waterway, in its domain words
  overflow_point        where the sewage came out, in the source's words ("Manhole", "Gravity Mainline")
  town                  the city or town the source names for the report
  resolution            how the source says the incident was resolved, in its words (CT DEEP's "How incident was
                        resolved": "Rain event ended", "Line jetted and cleared"); a sentence, never an end time
  notes                 the source's free-text remarks on the report, in its words (MassDEP's "Additional
                        information", a form's "Comments"); program boilerplate a source puts in every row is left out

Public source text is preserved. Explicit requested removals apply to every payload at the end of export;
see docs/requested-removals.md. The raw record retains the source text until that publication step.

  description           the discharge as the source describes it ("Sanitary sewer overflowing into storm sewer")
  location_description  the place as the source describes it ("Manhole is in the street at the intersection of ...");
                        house numbers preserved
  toxin                 the agency's named toxin (not a concentration)
  release_url           the agency's health-advisory link, apart from the record's source URL
  result_source_url     the layer supplying the named toxin/link
  result_observed_at    our observation time for that layer detail, not publication or sample time
  sample_results        typed source observations: analyte, value/text, units, qualifier, sample date/text,
                        source field/URL/record and observation time; missing counts/units stay null
  rate                  a rate the source states in place of a volume, as a value (export/estimates.py rate_of):
                        {text, unit, low, high, bound?, qualifier?}; the source's own figure, never a volume
  average_volume        the operator's average volume per overflow at the outlet, as its notice or map gives it
                        (raw.average_volume): {gallons, text?, years?, method?, note?}; method is the source's own
                        sentence, note is ours; never the volume of this discharge (volume_gal stays empty unless the
                        source also reports one). Holyoke's e-mail notices and Springfield's CSO map.

Our own figures, apart from the source's (export/estimates.py; site docs/decisions.md items 47 and 48), are written
beside `detail`, never inside it: `volume_estimate` (rate x duration, both from the record) and `end_estimate` (the
record's start plus the duration it states, where it gives no end), each with its basis and inputs. A stated total
wins: a record whose later record of the same event gives a volume (`later_volume`) gets no computed volume.

The later record of the same event (links_of): records are one event only where the pipeline's own rules linked
them (parent_event_id within one source: MassDEP's Ceased updates and Verified Data Reports to their notice,
NY-Alert's notices of one chain; Georgia EPD's row to the EPA eRule report it was paired with, raw._epa_record; a
row of Houston's monthly SSO table to TCEQ's record of the same overflow, raw._other_source_record).
Nothing here pairs records itself. `later_volume` on a discharge record: the volume of the latest record of its
family published after it, with that record's qualifier and publication time, when it differs from the record's
own figure or qualifier. `linked_records`: its parent, its direct children and the other source's record, each with
the relation and the record's report_kind.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import (HOUSE_NUMBER_REMOVED, NAME_KEYS, PERSONAL_KEYS, ROUTE_BEFORE, VOLUME_RATE,  # noqa: E402
                    _BEFORE_STREET_WORD, drop_house_numbers, scrub_names, scrub_residence_numbers, scrub_text,
                    strip_house_numbers)
from export import estimates as estimates_mod  # noqa: E402

LIFT_FIELDS = ('confirmation_method', 'source_end_date', 'source_end_text', 'source_status', 'sample_analyte', 'sample_result_text', 'sample_unit', 'sample_qualifier', 'sample_date')

FIELDS = ("report_kind", "cause", "weather", "rainfall_in", "rainfall_label", "duration_text", "volume_qualifier",
          "volume_method", "volume_to_water_gal", "water_reach", "overflow_point", "town", "resolution", "notes",
          "description", "location_description", "rate", "average_volume") + LIFT_FIELDS + ("toxin", "release_url", "result_source_url", "result_observed_at", "sample_results")
NUMBER_FIELDS = {"volume_to_water_gal"}
QUALIFIERS = ("estimated", "measured", "modeled", "verified by the operator")
# fields whose values describe places (their source text is preserved)
ADDRESS_FIELDS = {"location_description", "description", "overflow_point"}
# fields whose value is an object the reader builds and checks itself (not a source string)
OBJECT_FIELDS = {"rate", "average_volume"}
# the fields the report tables carry (slim rows): the cell's cause, description and duration, the qualifier of its
# volume, a rate given in place of a volume and the operator's average per overflow
CELL_FIELDS = ("cause", "description", "duration_text", "volume_qualifier", "rate", "average_volume") + LIFT_FIELDS + ("toxin", "release_url", "result_source_url", "result_observed_at", "sample_results")
DISCHARGE_TYPES = {"cso", "sso", "bypass", "blended", "plant_bypass", "unknown"}
MAX_TEXT = 300          # a field longer than this is cut at a word with "…" (the record's raw keeps the whole text)
MAX_LINKED = 12
# values that say the source gave nothing
EMPTY = re.compile(r"^(?:|n/?a|none|null|-+|unknown/not reported|not reported|not applicable)$", re.I)
PLAIN_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")


def _get(raw: dict, path: str):
    """raw at a dotted path ("row.cause"); a list on the way joins its members' values ("sewage[].causes")."""
    cur = [raw]
    for part in path.split("."):
        many = part.endswith("[]")
        key = part[:-2] if many else part
        nxt = []
        for c in cur:
            v = c.get(key) if isinstance(c, dict) else None
            if many and isinstance(v, list):
                nxt.extend(v)
            elif v is not None:
                nxt.append(v)
        cur = nxt
    flat = []
    for v in cur:
        flat.extend(v if isinstance(v, list) else [v])
    return flat


def text(*paths: str, join: str = "; ", cut: re.Pattern | None = None, drop: re.Pattern | None = None):
    """The first path that gives a value: its strings joined (each once, in order), else None. cut: a pattern
    removed from each value first (a row counter the source puts before its words); drop: values that say nothing
    of their own (a form's placeholder, a template sentence in every row), matched on the whole value. A value that
    is only its own field's name (a header row read as a record: "Cause of Bypass" under "Cause of Bypass") is
    never a value."""
    def read(raw: dict):
        for p in paths:
            vals = []
            label = p.rsplit(".", 1)[-1].removesuffix("[]").casefold()
            for v in _get(raw, p):
                if isinstance(v, dict):         # a coded list's entry ({"code", "desc"}): its description, a string only
                    v = v.get("desc") if isinstance(v.get("desc"), str) else v.get("description")
                if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                    continue                    # a nested container never becomes text (review P1: unnamed fields)
                s = " ".join(str(v).split())
                if cut is not None:
                    s = cut.sub("", s).strip()
                if (drop is not None and drop.fullmatch(s)) or s.casefold() == label:
                    continue
                if s and not EMPTY.match(s) and s not in vals:
                    vals.append(s)
            if vals:
                return join.join(vals)
        return None
    return read


def joined(*readers, join: str = "; "):
    """Several readers' values in order, each once (letter case aside): a coded cause and the source's own
    explanation of it ("Other; Blockage in private lateral"), never reworded."""
    def read(raw: dict):
        vals: list[str] = []
        for r in readers:
            v = r(raw)
            if isinstance(v, str) and v and v.casefold() not in {x.casefold() for x in vals}:
                vals.append(v)
        return join.join(vals) or None
    return read


def number(*paths: str):
    def read(raw: dict):
        for p in paths:
            for v in _get(raw, p):
                s = str(v).replace(",", "").strip()
                if PLAIN_NUMBER.match(s):
                    f = float(s)
                    return int(f) if f == int(f) else f
        return None
    return read


def plain_inches(*paths: str):
    """A rainfall field in inches: kept only when it is a plain number of zero or more, as written."""
    def read(raw: dict):
        v = text(*paths)(raw)
        return v if v and re.fullmatch(r"\d*\.?\d+", v) else None
    return read


def with_unit(path: str, unit: str, singular: str | None = None):
    """A bare number from a field whose unit is in its name ("duration_hours"): the number as written and the unit."""
    def read(raw: dict):
        v = text(path)(raw)
        if not v:
            return None
        if re.fullmatch(r"\d*\.?\d+", v):
            return f"{v} {singular if singular and float(v) == 1 else unit}"
        return v
    return read


def const(value):
    return lambda raw: value


def _ma_duration(raw: dict):
    h, m = text("hours")(raw), text("minutes")(raw)
    if h is None and m is None:
        return None
    if not all(x is None or re.fullmatch(r"\d+", x) for x in (h, m)):
        return None
    h, m = h or "0", m or "0"
    return f"{h} hour{'' if h == '1' else 's'}, {m} minute{'' if m == '1' else 's'}"


def _ma_kind(raw: dict):
    cls = text("reporterClass", "_report_class")(raw)
    rtype = text("reportingType")(raw)
    return ", ".join(x for x in (cls, rtype) if x) or None


def _ma_qualifier(raw: dict):
    if text("volumnOfEvent")(raw) is None:
        return None
    cls = text("reporterClass", "_report_class")(raw)
    if cls == "Verified Data Report":
        return "verified by the operator"
    if cls == "Public Notification Report":
        return "estimated"          # M.G.L. c. 21 s. 43A(b): a notice estimates from the prior three years' average
    return None


def _md_duration(raw: dict):
    parts = [(text(f"row.duration_{k}")(raw), k) for k in ("day", "hour", "minute")]
    if not any(v for v, _ in parts) or not all(v is None or re.fullmatch(r"\d+", v) for v, _ in parts):
        return None
    return ", ".join(f"{v} {k}{'' if v == '1' else 's'}" for v, k in parts if v is not None)


def _ny_qualifier(raw: dict):
    q = text("row.quantity")(raw) or ""
    return "estimated" if re.search(r"\bestimated\b", q, re.I) else "measured" if re.search(r"\bmeasured\b", q, re.I) else None


def _va_duration(raw: dict):
    hs = [str(s.get("duration_h")) for s in raw.get("sewage") or [] if isinstance(s, dict) and s.get("duration_h") not in (None, "")]
    return "; ".join(f"{h} hours" for h in hs) or None


def _neorsd_qualifier(raw: dict):
    return "modeled" if re.search(r"\bmodell?ed\b", str(raw.get("measurement") or ""), re.I) else None


def _nc_duration(raw: dict):
    v = text("dwr_duration_5d")(raw)
    return f"{v} (hours:minutes)" if v and re.fullmatch(r"\d+:\d{2}", v) else v


def _beach_reason_pattern() -> re.Pattern:
    """The beach rule's reason pattern (data/rules.json beach_reason.reason_pattern, decision 40); a pattern that
    matches nothing when the rule is off."""
    from build import beach_reason, status as status_mod     # here: build.status reads the rules at import
    cfg = beach_reason.config(status_mod.load_rules()) or {}
    return re.compile(cfg.get("reason_pattern") or r"(?!x)x")


def beach_comment(path: str, want: str):
    """A beach program's one comment field, which states the reason for most advisories ("Heavy rainfall over 1 inch
    in the last 24 hours.") and something else for some ("placed under advisory in error"): `cause` when the beach
    rule reads a water-quality reason in it (the same reading that colours the record), else `notes`. Words as written."""
    def read(raw: dict):
        v = text(path)(raw)
        if not v:
            return None
        stated = bool(_beach_reason_pattern().search(v))
        return v if stated == (want == "cause") else None
    return read


# CT DEEP's forms: an explanation that says nothing of its own (punctuation only, "Same as above") and a note that is
# only a number (a volume with no unit typed into "Notes") are left out
CT_NOTHING = re.compile(r"[\W_]+|same as above\.?", re.I)
CT_BARE_NUMBER = re.compile(r"[\d,.]+")
CT = {
    "report_kind": text("Report Type"),
    # the coded cause, then the form's "Other Explanation" in the filer's words
    "cause": joined(text("Cause of Bypass", "BYPASS_CAUSE"), text("Cause of Bypass Other Explanation", drop=CT_NOTHING)),
    "weather": text("Weather Conditions", "WEATHER_CONDITION"),
    "rainfall_in": plain_inches("Total Rainfall"), "rainfall_label": lambda raw: "Total rainfall" if plain_inches("Total Rainfall")(raw) else None,
    "volume_method": text("Describe how final volume was determined", "How was estimated quantity or rate determined",
                          "How was estimated Quantity or Rate Determined"),
    "overflow_point": text("Location of Bypass", "BYPASS_LOCATION"),
    "town": text("Municipality", "Muncipality", "CSO Town", "CSO_TOWN", "REPORTING_TOWN"),
    "resolution": text("How incident was resolved", drop=CT_NOTHING),
    # the annual workbooks' and the archive layer's free-text columns
    "notes": text("Comments", "Notes", "COMMENTS", "NOTES", drop=CT_BARE_NUMBER),
}
# New Jersey's incident rows (ingest/nj_beaches.run_raw): the form's "Other ... Please specify in the Description
# field" is a placeholder, not a reason; "[Day #3] - " counts the rows of one incident; two sentences are the
# program's template in every row
NJ_PLACEHOLDER = re.compile(r"other[\s-]*please specify in the description field\.?", re.I)
NJ_DAY = re.compile(r"^\[Day #\d+\]\s*-\s*", re.I)
NJ_TEMPLATE = re.compile(r"first result that triggered an incident\.?|incident continues; text to be updated\.?", re.I)
NJ = {
    # the reason, the indicator and the pollution source the program names (raw.cause: its source codes other than
    # UNKNOWN), in that order
    "cause": joined(text("incident_rows[].Beach_Reason_Type_Desc", drop=NJ_PLACEHOLDER),
                    text("incident_rows[].Beach_Indicator_Type_Desc", drop=NJ_PLACEHOLDER), text("cause")),
    "notes": text("incident_rows[].Incident_Additional_Comments", cut=NJ_DAY, drop=NJ_TEMPLATE),
}
def _ny_own_number(raw: dict) -> list[tuple[str, str | None]]:
    """The notice's own street number and the first word of its street ([("749", "Colvin")]), from the workbook row
    or the web message's "Discharge location", so a description that repeats the address loses the number
    (common.drop_house_numbers)."""
    row = raw.get("row") if isinstance(raw.get("row"), dict) else {}
    num, street = str(row.get("streetNumber") or "").strip(), str(row.get("streetName") or row.get("sprtkStreetName") or "").strip()
    if not num:
        parsed = raw.get("parsed") if isinstance(raw.get("parsed"), dict) else {}
        m = re.match(r"\s*(\d{1,6}[A-Za-z]?(?:-\d{1,6}[A-Za-z]?)?)\s+((?:[NSEW]\.?\s+)?[\w']+)", str(parsed.get("discharge_location") or ""))
        num, street = (m.group(1), m.group(2)) if m else ("", "")
    if not re.fullmatch(r"\d{1,6}[A-Za-z]?(?:-\d{1,6}[A-Za-z]?)?", num):
        return []
    word = street.split()[0] if street.split() else None
    return [(num, word)] if word else []


def ny_place_text(*paths: str):
    """A NY-Alert description that can repeat the notice's address: the text without the notice's own house number."""
    def read(raw: dict):
        v = text(*paths)(raw)
        return drop_house_numbers(v, _ny_own_number(raw)) if v else None
    return read


def _ny_component(raw: dict, e: dict):
    """Where the sewage came out, as NY-Alert's form gives it: the system component picked from its list (each once,
    "CSO Outfall,CSO Outfall -" read as "CSO Outfall"), and the notifier's component description after it when it is
    not already the record's outlet name."""
    comp = text("row.systemComponent")(raw) or ""
    picked = []
    for x in re.split(r"\s*,\s*", comp.split(" - ", 1)[0].rstrip(" -")):
        if x and x != "-" and x not in picked:
            picked.append(x)
    desc = ny_place_text("row.componentDescription")(raw)
    if desc and _same(desc, e.get("outfall_name")):
        desc = None
    out = " - ".join(x for x in (", ".join(picked), desc) if x)
    return out or None


_ny_component.with_record = True


def _rate(source_id: str):
    """The rate the source states (export/estimates.py rate_of), read from the record's raw as the export holds it."""
    return lambda raw: estimates_mod.rate_of({"source_id": source_id, "raw": raw})


NY = {
    "report_kind": text("row.notificationStatus"), "cause": text("row.dischargeReason"),
    "duration_text": text("row.dischargeDuration"), "volume_qualifier": _ny_qualifier, "town": text("row.city"),
    "overflow_point": _ny_component, "description": ny_place_text("row.dischargeDescription"),
    "location_description": ny_place_text("row.addressDescription"), "rate": _rate("ny-dec-sprtk"),
}
# the NY-Alert web page as ny_sprtk_web reads it (raw.parsed)
NY_WEB = {
    "report_kind": text("parsed.word"), "cause": text("parsed.reason"), "duration_text": text("parsed.duration"),
    "volume_qualifier": lambda raw: _ny_qualifier({"row": {"quantity": text("parsed.volume")(raw)}}),
    "description": ny_place_text("parsed.discharge_description"), "location_description": ny_place_text("parsed.location_details"),
    "rate": _rate("ny-dec-sprtk-web"),
}


def _ny_history_qualifier(raw: dict):
    """The older SPRTK workbook's estimate column in each layout's words ("Estimated", "(Estimated)", "Estimate", or the
    flag 1); "Actual" is not taken for measured, as in the newer workbook."""
    row = raw.get("row") if isinstance(raw.get("row"), dict) else {}
    word = str(row.get("estimated indicator") or row.get("Estimate/Actual") or row.get("Estimate or Actual") or "")
    if re.match(r"\W*estimat", word, re.I) or str(row.get("estimated_ind") or "").strip() == "1":
        return "estimated"
    return None


# the older workbook, Sewage_Discharge_Reports.xlsx, as ny_sprtk_history reads it: raw.row in each tab's own columns
# (four layouts; the narrative columns are never read), raw._notice_kind.word the headline's UPDATE or ENDED,
# raw._duration_text the duration with its units
NY_HISTORY = {
    "report_kind": text("_notice_kind.word"),
    "cause": text("row.reasons for discharge", "row.reason for discharge1", "row.reason for discharge",
                  "row.Reason for Discharge", "row.Reason For Discharge", cut=re.compile(r"[;,\s]+$")),
    "duration_text": text("_duration_text"), "volume_qualifier": _ny_history_qualifier,
    "town": text("row.city", "row.Town/City"),
}

# source id -> {field: reader of the record's raw}. A source not listed gets no detail (its raw stays on the page as
# the source data); add a source here with the source key named.
def _id_toxin(raw):
    from ingest.id_deq_cyanohab import TOXINS
    return raw.get("dhw_toxin") if raw.get("dhw_toxin") in TOXINS else None


def _id_release(raw):
    from ingest.id_deq_cyanohab import release_url
    return release_url(raw.get("dhw_release_url"))


def _mt_density(raw, record):
    from ingest.mt_deq_hab_map import density_results
    return [dict(result, source_record_id=record.get("source_record_id"), observed_at=record.get("fetched_at"))
            for result in density_results(raw)] or None


_mt_density.with_record = True


SOURCES: dict[str, dict] = {
    # Arkansas DEQ's complaints: the division's own word for the record ("Complaint") and the complainant's description
    "ar-deq-complaints-livestock": {"report_kind": text("form_type"), "description": text("complainant_description")},
    # TCEQ's complaints: the complainant's allegation as TCEQ recorded it (Incident Description)
    "tx-tceq-complaints-livestock": {"description": text("allegation")},
    "ca-swrcb-esmr": {"duration_text": text("duration_text"), "notes": text("comments"),
                      "description": text("date_basis"),
                      "location_description": text("location_description")},
    "ca-ventura-beach": {"cause": text("cause"), "location_description": text("row.attributes.Descriptio", "row.section"), "source_status": text("source_status"), "result_observed_at": text("observed_since")},
    "ca-santa-barbara-beach": {"cause": text("cause"), "location_description": text("row.attributes.Descriptio", "row.section"), "source_status": text("source_status"), "result_observed_at": text("observed_since"), "notes": text("no_recent_samples_note")},
    "ca-slo-beach": {"cause": text("cause"), "location_description": text("row.attributes.Descriptio", "row.section"), "source_status": text("source_status"), "result_observed_at": text("observed_since"), "notes": text("no_recent_samples_note")},
    "ca-san-mateo-beach": {"cause": text("cause"), "location_description": text("row.attributes.Descriptio", "row.section"), "source_status": text("source_status"), "result_observed_at": text("observed_since"), "notes": text("no_recent_samples_note")},
    "pa-dcnr-swimming": {"cause": text("cause"),
                          "location_description": joined(text("park_name"), text("beach_name"))},
    "ca-sdcounty-beachinfo": {"cause": text("cause"),
                               "town": text("row.City.Label"),
                               "location_description": text("row.Site.LocationName")},
    "ca-ocbeachinfo": {"cause": text("cause", "reason"),
                       "location_description": joined(text("row.extent"), text("phases[].area")),
                       "volume_to_water_gal": number("volume_to_water_gal")},
    "mo-dnr-hab-map": {
        "confirmation_method": text("confirmation_method"),
        "source_end_date": text("dissolved_on"),
        "source_status": text("source_fields.BloomStat"),
    },
    "wi-dnr-beach-health": {
        "source_end_date": text("source_end_observation.date"),
        "source_end_text": text("source_end_observation.text"),
        "source_status": lambda raw: (joined(text("action"), text("map_status"))(raw["source_end_observation"])
                                      if raw.get("source_end_observation") else
                                      joined(text("beach_action"), text("map_status"))(raw)),
        "sample_analyte": text("sample_result.analyte"),
        "sample_result_text": text("sample_result.text"),
        "sample_unit": text("sample_result.unit"),
        "sample_qualifier": text("sample_result.qualifier"),
        "sample_date": text("sample_result.sampled_at"),
    },
    "id-deq-cyanohab-risk-table": {"toxin": _id_toxin, "release_url": _id_release,
                                  "result_source_url": text("dhw_detail_source_url"),
                                  "result_observed_at": text("dhw_detail_observed_at")},
    "mt-deq-hab-map": {"sample_results": _mt_density},
    "ma-massdep": {
        "report_kind": _ma_kind, "rainfall_in": plain_inches("rainfallData"),
        "rainfall_label": lambda raw: "Rainfall" if plain_inches("rainfallData")(raw) else None,
        "duration_text": _ma_duration, "volume_qualifier": _ma_qualifier, "town": text("municipality"),
        "notes": text("additionalInformation"),                # the portal's "Additional information", free text
    },
    "mi-egle-mienviro-cso-sso-list": {
        "weather": text("precipitationType"), "rainfall_in": plain_inches("precipitationAmount"),
        "rainfall_label": lambda raw: "Precipitation" if plain_inches("precipitationAmount")(raw) else None,
    },
    "tx-tceq-sso-opendata": {"cause": text("_cause", "cause")},
    "in-evansville-releases": {"report_kind": const("SSO/CSSR Event"),
                              "cause": text("CauseDescription")},
    # Houston's monthly SSO table (ingest/tx_houston_sso_monthly.py): its columns as written; "Est. Volume (Gallons)"
    # is an estimate, and a "0" is no figure (the City's note, kept as raw.volume_note)
    "tx-houston-sso-monthly": {"report_kind": lambda raw: raw.get("report_kind") or "Monthly SSO Report",
                               "cause": text("cause", "structure_and_cause_as_written"),
                               "overflow_point": text("structure_type"), "town": text("city"),
                               "volume_qualifier": lambda raw: "estimated" if not raw.get("volume_note") else None,
                               "volume_method": text("volume_note", "volume_method"),
                               "duration_text": with_unit("duration_minutes", "minutes"),
                               "notes": text("system_note", "system")},
    # the notice's own form fields as the ingester reads them from its text (fl_dep_pnp.template_fields: "Cause:")
    "fl-dep-pnp": {"cause": text("_template.cause"), "town": text("FACILITY_CITY")},
    # County codes as published (no domain labels); recovered gallons remain separate from discharged gallons.
    "fl-miami-dade-sso": {"cause": joined(text("DISCCAUSECAT"), text("DISCHARGECAUSE")),
                           "volume_qualifier": const("estimated"),
                           "notes": with_unit("ESTGALRECOVER", "gallons recovered (estimated)")},
    "ct-deep": CT, "ct-deep-annual": CT,
    "ct-deep-archive": {**CT, "duration_text": lambda raw: with_unit(
        "CSO_DURATION" if "CSO_DURATION" in raw else "DURATION", "hours", singular="hour")(raw)},
    "ny-dec-sprtk": NY, "ny-dec-sprtk-web": NY_WEB, "ny-dec-sprtk-2013-2021": NY_HISTORY,
    "md-mde-overflows": {"cause": text("row.overflow_cause"), "duration_text": _md_duration},
    "md-baltimore-sso": {"cause": text("_cause_text"), "duration_text": text("_duration_text"),
                         "water_reach": text("_water_reach"),
                         "notes": lambda r: " ".join(filter(None, (r.get("_water_reach_conflict"),
                                                                  r.get("_time_uncertainty")))) or None,
                         "volume_qualifier": lambda r: "estimated" if r.get("EST_VOLUME") is not None else None},
    "nc-dwr-sso-2022-2025": {"cause": text("incident_cause"), "volume_to_water_gal": number("volume_reach_water"),
                             "town": text("city")},
    # the five-day report's fields first, then the 24-hour report's (nc_dwr_sso keeps either naming)
    "nc-dwr-sso-2026": {"cause": text("dwr_cause_5d", "dwr_cause", "cause"), "weather": text("dwr_weather_5d", "dwr_weather", "weather"),
                        "duration_text": _nc_duration,
                        "volume_to_water_gal": number("dwr_volume_waterbody_5d", "dwr_volume_waterbody", "volume_waterbody"),
                        "town": text("deq_municipality", "municipality")},
    "pa-dep-wms-violations": {
        "report_kind": text("row.VIOLATION_TYPE_DESCRIPTION"),
        "source_end_date": text("source_end_date"),
        "source_end_text": text("source_end_text"),
        "town": text("row.MUNICIPALITY"),
        "notes": joined(text("note"), text("time_basis"), text("water_basis"),
                        text("count_basis"), text("_duplicate_basis")),
    },
    "pa-dep-edmr": {
        "report_kind": lambda raw: "Monthly CSO monitoring report",
        "duration_text": text("duration_text"),
        "notes": joined(text("note"), text("time_basis"), text("water_basis"),
                        text("volume_conversion"), text("conflicts[]")),
    },
    # EPA's single-event violations at farm permits, one record per permit and day: EPA's description of each
    # violation, the agency's comments, the violations' own end dates (never a discharge's end), the reader's note on
    # the time and the tie to the Michigan department's own record
    "us-epa-icis-farm-sev": {
        "report_kind": text("violation_descriptions[]"),
        "description": text("comments[]"),
        "source_end_date": text("source_end_date"),
        "source_end_text": text("source_end_note"),
        "notes": joined(text("time_note"), text("duplicate_basis")),
    },
    "pa-echo-violations": {
        "report_kind": text("row.VIOLATION_DESC"),
        "description": text("row.SINGLE_EVENT_VIOLATION_COMMENT"),
        "overflow_point": text("overflow_point"),
        "source_end_date": text("source_end_date"),
        "source_end_text": text("source_end_text"),
        "notes": joined(text("note"), text("time_basis"), text("source_updated_at_basis"),
                        text("count_basis"), text("_duplicate_basis")),
    },
    "echo-sewer-overflow": {
        "report_kind": text("program_report_npdes_data_group_desc"), "cause": text("causes[]"),
        "duration_text": with_unit("sewer_overflow_bypass_duration_hours", "hours"),
        "volume_method": text("discharge_quantification_method_desc"),
        "overflow_point": text("sewer_overflow_structure_type_desc"),
    },
    "va-deq-prep": {"cause": text("sewage[].causes"), "duration_text": _va_duration,
                    "rainfall_in": plain_inches("sewage[].precipitation_in"),
                    "rainfall_label": lambda raw: "Precipitation" if plain_inches("sewage[].precipitation_in")(raw) else None,
                    "overflow_point": text("sewage[].component"), "town": text("report.city")},
    "ga-epd-spills": {"cause": text("row.cause"), "overflow_point": text("row.spill_source"), "town": text("row.city")},
    "wa-ecology-sewage-spills": {"duration_text": with_unit("row.final_event_duration_hours", "hours", singular="hour")},
    "oh-euclid-cso-notification": {
        "location_description": joined(text("source.dischargeLocation"), text("source.publicAccessArea")),
        "notes": joined(text("time_note"), text("status_time_basis"), text("source_time_issue"))},
    "oh-defiance-cso": {
        "notes": joined(text("time_note"), text("status_time_basis"), text("source_time_issue"))},
    "oh-sandusky-cso-notices": {
        "cause": text("cause"), "report_kind": text("notice_kind"),
        "duration_text": with_unit("duration_hours", "hours", singular="hour"),
        "location_description": text("public_access_areas"),
        "notes": joined(text("time_note"), text("status_time_basis"), text("source_time_issue"), text("outfall_scope"))},
    "oh-bowling-green-cso-events": {"rainfall_in": plain_inches("row.RAINFALL_BEFORE_EVENT"),
                                    "rainfall_label": lambda raw: "Rainfall before the event" if plain_inches("row.RAINFALL_BEFORE_EVENT")(raw) else None},
    "oh-clyde-cso-notification": {"cause": text("row.cause"), "rainfall_in": plain_inches("row.rain_total_in"),
                                  "rainfall_label": lambda raw: "Total rainfall" if plain_inches("row.rain_total_in")(raw) else None},
    "oh-operator-sso-reports": {
        "report_kind": text("report_label"), "cause": text("cause"),
        "duration_text": with_unit("duration_h", "hours", singular="hour"),
        "notes": text("time_note")},
    "oh-akron-cso-notifications": {
        "report_kind": text("report_label"),
        "cause": joined(text("cause"), text("dry_weather_reports[].cause"),
                        text("daily_reports[].dry_weather_reports[].cause")),
        "duration_text": with_unit("duration_h", "hours", singular="hour"),
        "notes": joined(text("time_note"), text("daily_report_summary"))},
    "oh-toledo-cso": {
        "report_kind": text("report_label"), "cause": text("cause"),
        "duration_text": lambda raw: (str(raw["duration_minutes"]) + (" minute" if str(raw["duration_minutes"]) == "1" else " minutes")) if raw.get("duration_minutes") is not None else None,
        "volume_method": text("volume_note"), "location_description": text("location_description"),
        "notes": text("time_note")},
    "oh-msdgc-cso-activity-map": {"source_status": text("source_status"),
                                     "confirmation_method": text("confirmation_method"),
                                     "notes": text("source_words")},
    "oh-neorsd-cso-notification-map": {"volume_qualifier": _neorsd_qualifier,
                                      "duration_text": with_unit("duration_h", "hours", singular="hour")},
    "va-richmond-cso": {"rainfall_in": plain_inches("rain_in"),
                        "rainfall_label": lambda raw: "Rainfall" if plain_inches("rain_in")(raw) else None,
                        "duration_text": with_unit("overflow_duration_hours", "hours")},
    "nh-permittees": {"duration_text": with_unit("duration_min", "minutes")},
    # the flat file's "spill volume that reached surface water", gallons as the operator reports them
    "fed-nrc-incidents": {"report_kind": text("CALLS.CALLTYPE"),
                          "cause": text("INCIDENT_COMMONS.INCIDENT_CAUSE"),
                          "description": text("INCIDENT_COMMONS.DESCRIPTION_OF_INCIDENT"),
                          "location_description": joined(text("INCIDENT_COMMONS.INCIDENT_LOCATION"),
                              text("INCIDENT_COMMONS.LOCATION_ADDRESS"), text("INCIDENT_COMMONS.LOCATION_STREET1"),
                              text("INCIDENT_COMMONS.LOCATION_STREET2")),
                          "town": text("INCIDENT_COMMONS.LOCATION_NEAREST_CITY"),
                          "water_reach": text("MATERIAL_INVOLVED[].IF_REACHED_WATER"),
                          "duration_text": text("duration_text"),
                          "resolution": text("INCIDENT_DETAILS.DESC_REMEDIAL_ACTION"),
                          "notes": text("clock_note")},
    # the Center's farm waste reports: the caller's description and the place as the Center recorded them (its
    # IF_REACHED_WATER is filled from a caller's account and stays in raw: the farm block holds the water answer)
    "fed-nrc-farm-waste": {"cause": text("INCIDENT_COMMONS.INCIDENT_CAUSE"),
                           "description": text("INCIDENT_COMMONS.DESCRIPTION_OF_INCIDENT"),
                           "location_description": joined(text("INCIDENT_COMMONS.INCIDENT_LOCATION"),
                               text("INCIDENT_COMMONS.LOCATION_ADDRESS"), text("INCIDENT_COMMONS.LOCATION_STREET1"),
                               text("INCIDENT_COMMONS.LOCATION_STREET2")),
                           "town": text("INCIDENT_COMMONS.LOCATION_NEAREST_CITY"),
                           "duration_text": text("duration_text"),
                           "resolution": text("INCIDENT_DETAILS.DESC_REMEDIAL_ACTION")},
    "ca-caloes-spill-reports": {"report_kind": text("Original/Update"),
                                 "cause": joined(text("CAUSE"), text("CAUSE_Other")),
                                 "description": text("Description"), "location_description": text("Location"),
                                 "town": text("City"), "water_reach": text("Water?", "Water")},
    "ca-swrcb-ciwqs-plps": {"cause": joined(text("causes"), text("cause_explanation")),
                              "description": text("receiving_water_narrative"),
                              "volume_to_water_gal": number("volume_to_surface_water_gal")},
    "ca-swrcb-ciwqs-plsd": {"cause": joined(text("causes"), text("cause_explanation")),
                              "description": text("receiving_water_narrative"),
                              "volume_to_water_gal": number("volume_to_surface_water_gal")},
    "ca-ibwc-transboundary-notices": {"cause": text("cause"), "duration_text": text("duration_text"),
                                      "notes": joined(text("notes"), text("placement_note"))},
    "ca-swrcb-ciwqs-spills-flatfile": {"report_kind": text("spill_type"), "cause": text("causes"),
                                       "overflow_point": text("appearance_points"),
                                       "volume_to_water_gal": number("volume_to_surface_water_gal")},
    "ca-swrcb-ciwqs-sso-2006-order": {"report_kind": text("spill_type"), "cause": text("causes"),
                                      "overflow_point": text("appearance_points")},
    "or-deq-oers-spills-2013-2025": {"cause": text("cause")},
    "ca-beachwatch-advisories": {"cause": text("cause")},
    # a map station the county shows with no recent samples while its advisory is open says so in the notes
    "ca-lacounty-beach": {"cause": text("cause"), "location_description": text("extent"),
                           "source_status": text("source_status"), "notes": text("no_recent_samples_note"),
                           "source_end_date": text("closure_lifted_at"),
                           "source_end_text": text("end_basis")},
    "ca-long-beach-water-quality": {"cause": text("cause"), "source_status": text("source_status"),
                                    "notes": joined(text("no_recent_samples_note"), text("row.status_definition"))},
    "oh-odh-beachguard": {"cause": text("cause", "reason")},
    "nj-beaches": NJ,
    "hi-doh-cwb-events-api": {"cause": text("row.cause")},
    "me-healthy-beaches": {"cause": beach_comment("comment", "cause"), "notes": beach_comment("comment", "notes")},
    # ADEM's live layer gives the cause; its history layer gives none (ingest/al_adem_sso.py keeps the live row)
    "al-adem-sso-history": {"cause": text("live.cause_of_discharge")},
    # EPA's BEACON archive (ingest/fed_beacon_beach_actions.py): BEACON's action type, and the state's own reason
    # comment where it wrote one (the coded reason stays in the record and the CSV)
    "fed-beacon-beach-actions": {"report_kind": text("action_type"), "cause": text("reason_comments")},
    # feeds built after the 2026-11-14 export (fields as their ingesters keep them)
    "ar-deq-overflow-incidents": {"cause": text("cause", "row.cause")},
    "wy-deq-spill-list": {"cause": text("CauseDescription", "row.CauseDescription")},
    "sc-florence-sso-notices": {"cause": text("cause_text")},
    "sc-des-overflow-list": {"cause": text("dischargeDescription")},     # "the type and the cause", the module says
    "tn-memphis-cd-quarterly": {"cause": text("cause")},
    "la-baton-rouge-quarterly": {"cause": text("cause")},
    "tx-saws-spill-notices": {"cause": text("cause")},                  # the notice form's suspected cause
    "ia-waterloo-sso-notices": {"cause": text("cause")},                # "... was the result of <cause>."
    "al-jefferson-county-soa": {"cause": text("reason")},               # the list's Reason column
    # Somerville's discharge table (ingest/ma_somerville_cso.py): the cells as written; the page calls its volumes
    # "estimated" ("their estimated discharge duration and volume")
    "ma-somerville-cso-table": {"rainfall_in": plain_inches("row.rainfall_in"),
                                "rainfall_label": lambda raw: "Event rainfall" if plain_inches("row.rainfall_in")(raw) else None,
                                "duration_text": text("row.duration"),
                                "volume_qualifier": lambda raw: "estimated" if text("row.volume_mg")(raw) else None},
    # Springfield's CSO map (ingest/ma_springfield_aquasight.py): no volume of the event; the outfall's three-year
    # average per event, the commission's estimate for its notice, carried apart with our note; the log's remarks
    "ma-springfield-aquasight": {"average_volume": lambda raw: raw.get("average_volume"), "notes": text("row.remarks")},
    # Holyoke's e-mail notices (ingest/mail/holyoke.py, ingest/mail/ma_common.apply_average_volume): the figure each
    # notice prints is the outlet's three-year average per overflow, with the notice's own sentence
    "ma-holyoke-everbridge": {"average_volume": lambda raw: raw.get("average_volume")},
    # Springfield's monthly CSO reports, 2019 to 2023 (ingest/ma_springfield_archive.py): the duration as printed under
    # the report's own heading; for October 2021 (no report online) where the figure is printed and why no outfall
    "ma-springfield-archive": {"report_kind": text("report_kind"), "duration_text": text("duration_text"),
                               "notes": text("public_note")},
}


# A house number in a source's words: one number, a range ("12-14") or a number with a half ("12 1/2")
_HOUSE_NUMBER = r"(?<![\w.,/:-])\d{1,6}[A-Za-z]?(?:[ ]?[-–][ ]?\d{1,6}[A-Za-z]?(?![\w/])|[ ]\d/\d)?"
# ... before the words of a street and its street word ("180 West Putnam Avenue", "12-14 Main Street")
_STREET_NUMBER = re.compile(rf"({_HOUSE_NUMBER})(?={_BEFORE_STREET_WORD})")
# ... or after "at", "near", "behind" and the like, before a capitalised name with no street word ("at 180 Broadway")
_AT_NUMBER = re.compile(rf"(\b(?i:at|near|behind|outside|across from|in front of)[ ]{{1,2}})({_HOUSE_NUMBER})"
                        rf"(?=[ ]{{1,2}}(?:[NSEW]\.?[ ]{{1,2}})?[A-Z][a-z]+)")
# a count, a measure or a time of day, never a house number: "2 hours on Main Street" (units in any case), "2 pumps
# run", "12 manholes along Ocean Ave", "3 Pump Station", "11 AM"; any lower-case plural after a number is a count. The
# things counted are lower case only, so "12 Main Street" and "40 Station Rd" stay addresses.
_QUANTITY = re.compile(
    r"[ ]{1,2}(?:(?i:hours?|hrs?|minutes?|mins?|seconds?|secs?|days?|weeks?|months?|years?|gallons?|gals?|liters?|"
    r"litres?|feet|foot|ft|inch(?:es)?|miles?|yards?|meters?|metres?|percent)\b"
    r"|(?:pumps?|manholes?|crews?|trucks?|units?|times|people|homes?|houses?|buildings?|lines?|mains?|laterals?|"
    r"locations?|sites?|outfalls?|stations?|structures?|blocks?|lanes?|[PLMO](?:umps?|ift|anholes?|utfalls?))\b"
    r"|(?i:[ap]\.?m\b\.?)|[a-z]+s\b)")
# the numbers listed before a removed one ("backups at 7343 and [house number removed] Thompson Rd")
_LISTED_BEFORE = re.compile(rf"(?<![\w.,/:-])(?:\d{{1,6}}[A-Za-z]?[ ]{{0,2}}(?:,[ ]{{0,2}}(?:(?:and|&)[ ]{{1,2}})?|"
                            rf"[ ]{{1,2}}(?:and|&)[ ]{{1,2}}))+(?={re.escape(HOUSE_NUMBER_REMOVED)})")


def scrub_street_numbers(v: str) -> str:
    """Keep source address numbers (decision 57)."""
    return v


# a hyphenated house number or a range of them before a street word ("123-45 Example Avenue", "12-14 Sample Road"),
# which common.strip_house_numbers does not take (review 1)
HYPHEN_NUMBER_RE = re.compile(rf"(?<![\w.,/:-])\d{{1,6}}[A-Za-z]?[ ]?-[ ]?\d{{1,6}}[A-Za-z]?(?={_BEFORE_STREET_WORD})")


def _clean(v, address: bool = False):
    """Keep source text verbatim; requested removals run across all export payloads."""
    return v


# fields the record's outlet name can already hold (NY-Alert's outlet name is its component or address description):
# left out where they say the same, so the page says it once
SAME_AS_OUTLET = {"location_description", "description"}


def _same(a, b) -> bool:
    """Whether two source strings say the same, ignoring spacing, case and a house number removed from one."""
    norm = lambda v: re.sub(r"[^a-z]+", " ", str(v or "").replace(HOUSE_NUMBER_REMOVED, " ").lower()).strip()   # noqa: E731
    return bool(norm(a)) and norm(a) == norm(b)


def detail_of(e: dict, *, clean=None) -> dict:
    """The named detail fields of one record (FIELDS, in that order), empty when its source is not mapped."""
    spec = SOURCES.get(e.get("source_id") or "")
    raw = e.get("raw") if isinstance(e.get("raw"), dict) else {}
    if not spec or not raw:
        return {}
    clean = clean or _clean
    out = {}
    for f in FIELDS:
        fn = spec.get(f)
        if fn is None:
            continue
        try:
            v = fn(raw, e) if getattr(fn, "with_record", False) else fn(raw)
        except Exception:  # noqa: BLE001 - a source's odd value never stops the export; the field is left out
            v = None
        if v is None or v == "":
            continue
        if f in SAME_AS_OUTLET and _same(v, e.get("outfall_name")):
            continue
        if f in NUMBER_FIELDS:
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
                continue
        elif f == "volume_qualifier":
            if v not in QUALIFIERS:
                continue
        elif f == "sample_results":
            # The source-specific reader constructs typed, scrubbed observations; never stringify the list.
            if not isinstance(v, list) or not v:
                continue
        elif f in OBJECT_FIELDS:
            v = _rate_checked(v) if f == "rate" else _average_checked(v)
            if not v:
                continue
        else:
            v = clean(str(v), address=f in ADDRESS_FIELDS)
        out[f] = v
    if "rainfall_in" not in out:
        out.pop("rainfall_label", None)
    if out.get("volume_qualifier") and e.get("volume_gal") is None and (not e.get("volume_text") or out.get("rate")):
        out.pop("volume_qualifier")       # a qualifier with no volume says nothing (a rate carries its own)
    assert not any(PERSONAL_KEYS.search(k) or NAME_KEYS.search(k) for k in out), "a detail field name reads as personal"
    return out


RATE_KEYS = ("text", "unit", "low", "high", "bound", "qualifier")


def _rate_checked(v) -> dict | None:
    """A rate object with its known keys only, its text scrubbed, its figures numbers of zero or more."""
    if not isinstance(v, dict) or not isinstance(v.get("text"), str) or not isinstance(v.get("unit"), str):
        return None
    out = {}
    for k in RATE_KEYS:
        x = v.get(k)
        if x is None:
            continue
        if k in ("low", "high"):
            if not isinstance(x, (int, float)) or isinstance(x, bool) or x < 0:
                return None
        elif not isinstance(x, str):
            return None
        out[k] = _clean(x) if k == "text" else x
    return out if ("low" in out or "high" in out) else None


AVERAGE_KEYS = ("gallons", "text", "years", "method", "note")


def _average_checked(v) -> dict | None:
    """An average-volume object with its known keys only: gallons a positive number, years a positive whole number
    or absent, text, method and note strings (as the source wrote them; our note is ours)."""
    if not isinstance(v, dict):
        return None
    g = v.get("gallons")
    if not isinstance(g, (int, float)) or isinstance(g, bool) or not g > 0:
        return None
    out = {"gallons": g}
    y = v.get("years")
    if y is not None:
        if not isinstance(y, int) or isinstance(y, bool) or y <= 0:
            return None
        out["years"] = y
    for k in ("text", "method", "note"):
        x = v.get(k)
        if x is None or x == "":
            continue
        if not isinstance(x, str):
            return None
        out[k] = _clean(x)
    return {k: out[k] for k in AVERAGE_KEYS if k in out}


def cell_detail(d: dict | None) -> dict:
    return {k: d[k] for k in CELL_FIELDS if isinstance(d, dict) and d.get(k) not in (None, "")}


# feeds whose records the pipeline links across the two (ny_sprtk_web gives a newer web notice the workbook chain's
# latest record as its parent): one NY-Alert notice chain
LINKED_FEEDS = ({"ny-dec-sprtk", "ny-dec-sprtk-web"},)


def same_feed(a: dict, b: dict) -> bool:
    sa, sb = a.get("source_id"), b.get("source_id")
    return sa == sb or any({sa, sb} == pair for pair in LINKED_FEEDS)


def _t(e: dict) -> float | None:
    """The record's publication (else report) time as an instant, for ordering; None when it has none."""
    from build import status as status_mod        # here: build.status reads the rules at import
    for k in ("published_at", "reported_at"):
        t = status_mod.parse_time(e.get(k)) if e.get(k) else None
        if t:
            return t.timestamp()
    return None


def _kind(e: dict) -> str | None:
    return (e.get("detail") or {}).get("report_kind") or detail_of(e).get("report_kind")


def _qualifier(e: dict) -> str | None:
    q = (e.get("detail") or {}).get("volume_qualifier") or detail_of(e).get("volume_qualifier")
    if q:
        return q
    return {"estimated": "estimated", "measured": "measured"}.get(e.get("estimate_flag") or "")


def _families(by_id: dict[str, dict]):
    """(children, family_of): each record's direct children within one feed, and the records joined to it by parent
    links within one feed (union-find), or None for a record in no family."""
    children = defaultdict(list)
    for e in by_id.values():
        p = e.get("parent_event_id")
        if p and p != e["event_id"] and p in by_id and same_feed(by_id[p], e):
            children[p].append(e)
    root = {}

    def find(x):
        while root.get(x, x) != x:
            root[x] = root.get(root[x], root[x])
            x = root[x]
        return x
    for p, cs in children.items():
        for c in cs:
            a, b = find(p), find(c["event_id"])
            if a != b:
                root[b] = a
    family = defaultdict(list)
    for eid in by_id:
        if eid in root or eid in children:
            family[find(eid)].append(by_id[eid])
    return children, (lambda eid: family.get(find(eid)) if (eid in root or eid in children) else None)


def states_total(e: dict) -> bool:
    """Whether a record states a total volume: a figure (volume_gal), or words with a figure that are not a rate
    ("more than 830,010 Gallons Estimated", "between 10,000 and 20,000 Gallons")."""
    if isinstance(e.get("volume_gal"), (int, float)) and not isinstance(e.get("volume_gal"), bool):
        return True
    vt = e.get("volume_text")
    return (isinstance(vt, str) and bool(re.search(r"\d", vt)) and not VOLUME_RATE.search(vt.lower())
            and not (isinstance(e.get("raw"), dict) and estimates_mod.rate_of(e)))


def _latest_in_families(by_id, family_of, times, eligible):
    """Latest eligible member per family, retaining input order for equal publication times.

    All recipients ask for the same maximum; rescanning a family per recipient makes a long
    notice history quadratic. The lists returned by family_of are shared within this call.
    """
    latest = {}
    for eid in by_id:
        family = family_of(eid)
        if family is None or id(family) in latest:
            continue
        best = None
        for e in family:
            t = times[e["event_id"]]
            if t is not None and eligible(e) and (best is None or t > times[best["event_id"]]):
                best = e
        latest[id(family)] = best
    return latest


def later_totals(events: list[dict], duplicates: set[str] | frozenset = frozenset()) -> set[str]:
    """event ids of the records a later record of the same event (linked as links_of links them) gives a total for, as
    a figure or in words: our computed volume yields to it (a stated total wins; review 6). A record carrying
    `_states_total` (the applier's light copies) is read from that flag."""
    by_id = {e["event_id"]: e for e in events if e.get("event_id")}
    dup = lambda x: bool(x.get("duplicate_of")) or x["event_id"] in duplicates   # noqa: E731
    _children, family_of = _families(by_id)
    times = {eid: _t(e) for eid, e in by_id.items() if family_of(eid)}
    latest = _latest_in_families(
        by_id, family_of, times,
        lambda x: not dup(x) and (x["_states_total"] if "_states_total" in x else states_total(x)))
    out = set()
    for eid, e in by_id.items():
        fam = family_of(eid)
        mine = times.get(eid)
        x = latest.get(id(fam))
        if x is not None and mine is not None and times[x["event_id"]] > mine:
            out.add(eid)
    return out


def links_of(events: list[dict], duplicates: set[str] | frozenset = frozenset()) -> dict[str, dict]:
    """{event_id: {"later_volume": ..., "linked_records": [...]}} for every record with a link (see the docstring).
    duplicates: records the status build marks duplicate_of (its placements), which neither give nor take a later
    volume, besides the records' own duplicate_of."""
    by_id = {e["event_id"]: e for e in events if e.get("event_id")}
    dup = lambda x: bool(x.get("duplicate_of")) or x["event_id"] in duplicates   # noqa: E731
    times = {eid: _t(e) for eid, e in by_id.items()}
    # families: the records joined by parent links within one source (union-find)
    children, family_of = _families(by_id)
    latest = _latest_in_families(
        by_id, family_of, times, lambda x: isinstance(x.get("volume_gal"), (int, float)) and not dup(x))
    # another source's record of the same event, as the pipeline paired them (Georgia EPD and EPA's eRule report)
    other = defaultdict(set)
    for e in by_id.values():
        raw = e.get("raw") if isinstance(e.get("raw"), dict) else {}
        x = raw.get("_epa_record") or raw.get("_other_source_record")
        for y in ([x] if isinstance(x, str) else x if isinstance(x, list) else []):   # one EPA report, or several
            if isinstance(y, str) and y in by_id and y != e["event_id"]:
                other[e["event_id"]].add(y)
                other[y].add(e["event_id"])

    def ref(x: dict, relation: str) -> dict:
        # no figure here: a figure without its words and qualifier would read as unqualified (review P1); the
        # later figure of the same event is later_volume, with its qualifier
        r = {"event_id": x["event_id"], "relation": relation, "source_id": x.get("source_id"),
             "report_kind": _kind(x), "published_at": x.get("published_at")}
        return {k: v for k, v in r.items() if v is not None}

    out: dict[str, dict] = {}
    for eid, e in by_id.items():
        linked = []
        p = e.get("parent_event_id")
        if p in by_id and same_feed(by_id[p], e) and p != eid:
            linked.append(ref(by_id[p], "earlier"))
        for c in sorted(children.get(eid, []), key=lambda c: (times[c["event_id"]] is None, times[c["event_id"]] or 0)):
            linked.append(ref(c, "later"))
        for o in sorted(other.get(eid, ())):
            linked.append(ref(by_id[o], "other_source"))
        add = {}
        if linked:
            add["linked_records"] = linked[:MAX_LINKED]
        fam = family_of(eid)
        if fam and e.get("event_type") in DISCHARGE_TYPES and not dup(e):
            mine = times[eid]
            x = latest.get(id(fam))
            if x is not None and mine is not None and times[x["event_id"]] > mine:
                q = _qualifier(x)
                if not (x["volume_gal"] == e.get("volume_gal") and q == _qualifier(e)):
                    add["later_volume"] = {k: v for k, v in {
                        "event_id": x["event_id"], "volume_gal": x["volume_gal"], "volume_text": x.get("volume_text"),
                        "volume_qualifier": q, "report_kind": _kind(x), "published_at": x.get("published_at"),
                    }.items() if v is not None}
        if add:
            out[eid] = add
    # NRC figures are carried only over links established by the source linker.
    # Preserve another later record's figure, and never replace the target's own total.
    from ingest.fed_nrc import detail_links
    for eid, extra in detail_links(events).items():
        existing = out.setdefault(eid, {})
        refs = {r["event_id"]: r for r in existing.get("linked_records", [])}
        refs.update({r["event_id"]: r for r in extra.pop("linked_records", [])})
        existing["linked_records"] = list(refs.values())[:MAX_LINKED]
        for key, value in extra.items():
            existing.setdefault(key, value)
    return out


ESTIMATE_KEYS = ("volume_estimate", "end_estimate", "ended_at_ours")


def estimates(e: dict, later_total: bool) -> dict:
    """Our figures for one record (export/estimates.py), without a computed volume where a later record of the same
    event states a total (a stated total wins: later_totals)."""
    out = estimates_mod.estimates_of(e)
    if later_total:
        out.pop("volume_estimate", None)
    return out


def estimate_cell(v: dict | None) -> dict | None:
    """The report tables' copy of one of our figures: the figure and its basis (the record's own file has the inputs)."""
    if not isinstance(v, dict):
        return None
    out = {k: v[k] for k in ("gallons", "low", "high", "bound", "at", "precision", "basis", "basis_short") if v.get(k) is not None}
    return out or None


def enrich(events: list[dict], duplicates: set[str] | frozenset = frozenset()) -> None:
    """Writes `detail` (only when the source gives a mapped field), `later_volume`, `linked_records`, and our own
    `volume_estimate` and `end_estimate` (export/estimates.py) onto each record in place. duplicates: as links_of."""
    # Source labels and reasons recur across history files. The scrub is a pure text transform;
    # bound its memo and discard it after this pass, without retaining records or changing raw.
    clean = lru_cache(maxsize=4096)(_clean)
    for e in events:
        d = detail_of(e, clean=clean)
        if d:
            e["detail"] = d
        else:
            e.pop("detail", None)
    links = links_of(events, duplicates)
    later = later_totals(events, duplicates)
    for e in events:
        e.pop("later_volume", None)
        e.pop("linked_records", None)
        e.update(links.get(e["event_id"], {}))
        for k in ESTIMATE_KEYS:
            e.pop(k, None)
        e.update(estimates(e, e["event_id"] in later or bool(e.get("later_volume"))))


LIGHT = ("event_id", "source_record_id", "source_url", "source_id", "event_type", "parent_event_id", "volume_gal", "volume_text", "estimate_flag",
         "published_at", "reported_at", "duplicate_of", "started_at", "ended_at", "time_precision", "fetched_at")


def _main(out_dir: str) -> None:
    """Adds the fields to an existing export (out/events/*.json, events.json, waters/*.json), for a check of the
    site against a real export before the next refresh writes them itself. Reads each record twice rather than
    holding the whole export in memory. The CSV downloads are not rewritten here: the full export (build.py) writes
    them from the same records."""
    out = Path(out_dir)
    files = sorted((out / "events").glob("*.json"))
    light = []
    for p in files:
        e = json.loads(p.read_text())
        x = {k: e.get(k) for k in LIGHT}
        d = detail_of(e)
        if d:
            x["detail"] = d
        raw = e.get("raw") if isinstance(e.get("raw"), dict) else {}
        keep = {k: raw[k] for k in ("_epa_record", "_other_source_record") if raw.get(k)}
        if keep:
            x["raw"] = keep
        ours = estimates_mod.estimates_of(e)
        if ours:
            x["_ours"] = ours
        x["_states_total"] = states_total(e)
        light.append(x)
    links = links_of(light)
    later = later_totals(light)
    add = {}
    for x in light:
        lk = links.get(x["event_id"], {})
        ours = dict(x.get("_ours") or {})
        if lk.get("later_volume") or x["event_id"] in later:
            ours.pop("volume_estimate", None)          # a stated total wins
        add[x["event_id"]] = {**({"detail": x["detail"]} if x.get("detail") else {}), **lk, **ours}
    for p, x in zip(files, light):
        a = add[x["event_id"]]
        e = json.loads(p.read_text())
        removed = [k for k in ("detail", "later_volume", "linked_records", *ESTIMATE_KEYS) if e.pop(k, None) is not None]
        if a or removed:                               # a field gone since the last run is removed from the file too
            e.update(a)
            p.write_text(json.dumps(e, separators=(",", ":"), ensure_ascii=False))

    def slim(r: dict) -> None:
        a = add.get(r.get("event_id")) or {}
        for k in ("detail", "later_volume", *ESTIMATE_KEYS):
            r.pop(k, None)
        c = cell_detail(a.get("detail"))
        if c:
            r["detail"] = c
        if a.get("later_volume"):
            r["later_volume"] = a["later_volume"]
        for k in ESTIMATE_KEYS:
            c = estimate_cell(a.get(k))
            if c:
                r[k] = c
    slim_path = out / "events.json"
    doc = json.loads(slim_path.read_text())
    for r in doc.get("events") or []:
        slim(r)
    slim_path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    flags = {x["event_id"]: x.get("estimate_flag") for x in light}
    for wp in sorted((out / "waters").glob("*.json")):
        w = json.loads(wp.read_text())
        for r in w.get("events") or []:
            slim(r)
            if flags.get(r.get("event_id")):
                r["estimate_flag"] = flags[r["event_id"]]
        wp.write_text(json.dumps(w, separators=(",", ":"), ensure_ascii=False))
    print(f"detail: {sum(1 for x in light if x.get('detail'))} records with detail, "
          f"{sum(1 for a in add.values() if a.get('later_volume'))} with a later volume, "
          f"{sum(1 for a in add.values() if a.get('volume_estimate'))} with our computed volume, "
          f"{sum(1 for a in add.values() if a.get('end_estimate'))} with our estimated end, of {len(light)}")


if __name__ == "__main__":
    _main(sys.argv[1])
