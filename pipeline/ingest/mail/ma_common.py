"""The record a Massachusetts operator's e-mail notice makes (not a feed): the shape of ingest.ma_massdep's records,
placed with its lookups (the MassDEP CSOs layer, the ECHO outfall registry, the portal waterbody crosswalk).

Placement is a step of its own (apply_place), since 2026-11-18: the private mail job reads and parses the mail with
ctx None (no placement; it has none of the lookups), and the public refresh places each record with ma_massdep's
lookups of that run (ingest.operator_mail.build_list). ma_record with a ctx places at once, as before; both give the
same record (tests/test_mail_feed_split.py).

An average is not a volume (2026-12-30): a figure the notice calls the outlet's average per overflow (Holyoke's
"calculated by taking the total overflow volume for the last 3 years and dividing by the total number of overflow
event ...") is moved by apply_average_volume to raw.average_volume, on the refresh side like placement, and the
record's volume_gal and volume_text are left empty.

A Ceased time is not a start (2027-01-01): a Ceased notice whose time line gives its time for the Ceased state
("[Ceased] ACTIVATED at", Holyoke's CSO 009) has that time moved to ended_at by apply_ceased_time, on the refresh side
in the same way."""
from __future__ import annotations

import re
from datetime import datetime

from common import event, parse_volume_gal, strip_personal

from .message import PLACE_SHAPE, VOLUME_SHAPE, Mail, clean_text, iso_utc

ADVICE_RE = re.compile(r"(?i)(Avoid (?:all )?contact with (?:these|the affected|affected) water ?bod(?:y|ies)[^.]*?"
                       r"(?:for|at least) (\d+) hours[^.]*\.)")
MATERIAL_RE = re.compile(r"(?i)The discharge (?:consists of|contains|may contain) ([^.]+)\.")


def place(ctx: dict, spec: dict, permit: str, num: int, suffix: str, water: str | None):
    """The outfall's point and water, trying the portal's spellings of the outfall (HOL018, HOL02, SPR015A) with the
    list's outfall_prefix; the town (the list's) narrows a name match."""
    from ingest import ma_massdep as M
    prefix = spec.get("outfall_prefix") or ""
    lay = echo = None
    for cand in (f"{prefix}{num:03d}{suffix}", f"{prefix}{num:03d}", f"{prefix}{num:02d}{suffix}",
                 f"{prefix}{num:02d}", f"{prefix}{num}{suffix}", f"{prefix}{num}"):
        lay = lay or M.layer_lookup(ctx.get("layer") or {}, cand)
        echo = echo or M.echo_lookup(ctx.get("echo") or {}, permit, cand, lay)
        if lay and echo:
            break
    texts = [("notice", water), ("outfall layer", (lay or {}).get("receiving_water"))]
    slugs, wmatch, wnote = M.resolve_water(texts, spec.get("town"), echo,
                                           ctx.get("crosswalk") or {}, ctx.get("waters") or {})
    return lay, echo, slugs, wmatch, wnote


def ma_record(mail: Mail, spec: dict, ctx: dict | None, n: int, *, permit: str, org: str | None, location: str,
              num: int, suffix: str, state: str, start: datetime | None, end: datetime | None,
              vol_text: str | None, water: str | None, block: str, event_type: str = "cso",
              extra_raw: dict | None = None) -> dict:
    """state: active | update | ceased. start and end are what the notice states (never the receipt time). ctx None:
    the record is not placed (apply_place does it later with the lookups). Every
    text taken from the notice passes clean_text; one that does not (a contact line under an empty label, an address,
    a phone) is set aside and only its field's name is noted (raw._fields_set_aside)."""
    aside = []

    def keep(name, v, **kw):
        out = clean_text(v, **kw)
        if v is not None and str(v).strip() and out is None:
            aside.append(name)
        return out
    vol_text = keep("volume", vol_text, shape=VOLUME_SHAPE, maxlen=40)
    water = keep("water", water, shape=PLACE_SHAPE, maxlen=80, water=True)
    volume_gal, _ = parse_volume_gal(vol_text) if vol_text else (None, "unknown")
    am, mm = ADVICE_RE.search(block), MATERIAL_RE.search(block)
    advice = keep("advice", am.group(1), maxlen=400) if am else None
    material = keep("material", mm.group(1), shape=r"[A-Za-z ,;'()/-]+", maxlen=120) if mm else None
    for k in ("volume_method", "affected_communities"):
        if k in (extra_raw or {}):
            extra_raw[k] = keep(k, extra_raw[k], maxlen=300, shape=None if k == "volume_method" else PLACE_SHAPE)
    raw = {
        "_channel": "email", "_list": mail.list_id, "_inbound_id": mail.inbound_id,
        "_received_at": mail.received_at, "_sent_at": mail.sent_at, "_notice_state": state,
        "_outfall_key": num, "_outfall_suffix": suffix, "location": location,
        "_tz_assumed": "America/New_York (the notice's local clock)",
        **(extra_raw or {}),
    }
    if aside:
        raw["_fields_set_aside"] = sorted(set(aside))
    name = org or spec.get("operator_name") or None
    rec = event(
        source_id=spec["source_id"], source_record_id=f"{mail.inbound_id}:{n}",
        event_type=event_type, status="ongoing" if state in ("active", "update") else "ended",
        discharger_id=spec.get("operator"), discharger_name=name, npdes_permit=permit,
        outfall_id=location, waterbody_text=water,
        started_at=iso_utc(start), ended_at=iso_utc(end), time_precision="minute",
        reported_at=None, published_at=mail.received_at,
        material=material,
        volume_gal=volume_gal, volume_text=vol_text, estimate_flag="estimated" if vol_text else "unknown",
        authority=f"{name or 'the operator'} (e-mail notice)",
        advice_text=advice,
        advice_window_hours=int(am.group(2)) if advice else None,
        advice_window_basis="the notice (314 CMR 16.04(10)(g))" if advice else None,
        source_url=spec.get("source_url"), raw=raw,
    )
    if ctx is not None:
        apply_place(rec, spec, ctx)
        apply_average_volume(rec)       # the one-step read gives the record the refresh makes (build_list)
        apply_ceased_time(rec)
    return rec


# The operator's own sentence that its figure is an average per overflow, not this discharge's volume (Holyoke: "The
# estimated volume is calculated by taking the total overflow volume for the last 3 years and dividing by the total
# number of overflow event for the last 3 years."; 534 of 534 notices on 2026-12-30)
AVERAGE_METHOD_RE = re.compile(
    r"(?i)calculated by taking the total (?:overflow )?volume for the (?:last|past) (\d{1,2}) years? and dividing by "
    r"the total number of (?:overflow )?events?")


def apply_average_volume(rec: dict) -> str | None:
    """A notice the notice itself says gives an average per overflow (raw.volume_method holds the sentence,
    AVERAGE_METHOD_RE) carries no volume of this discharge: volume_gal and volume_text become None and estimate_flag
    "unknown", whatever its figure. The figure goes to raw.average_volume = {gallons, text, years, method} (method the
    notice's sentence as kept, years the N it names) only when it is a finite number above zero; a zero, missing or
    unreadable figure is not carried, and the notice's own words for it stay in raw._average_figure_text.
    raw.volume_method stays as the notice gave it. Idempotent.

    Applied by the refresh to every e-mail record of a list (ingest.operator_mail.build_list), afresh each run, on the
    records the inbox already holds: no parser VERSION changes, so no stored message is read again; and by ma_record
    when it places at once, so a one-step read and the private read plus the refresh give the same record.

    Returns "average" when the record carries an average (moved now or before), "average_no_figure" when the sentence
    is there without a usable figure (Astra 2026-12-30 P2-7), "volume" when it carries a figure without the sentence
    (it stays a volume and is counted: a change in the operator's wording is seen), else None."""
    from common import checked_average_volume
    raw = rec.get("raw") if isinstance(rec.get("raw"), dict) else None
    if raw is None:
        return None
    method = raw.get("volume_method")
    m = AVERAGE_METHOD_RE.search(method) if isinstance(method, str) else None
    gal, text = rec.get("volume_gal"), rec.get("volume_text")
    if m is None:
        return "volume" if gal is not None or text else None
    if gal is None and not text:
        rec["estimate_flag"] = "unknown"
        return "average" if checked_average_volume(raw.get("average_volume")) else "average_no_figure"
    av = checked_average_volume({"gallons": gal, "text": text, "years": int(m.group(1)), "method": method})
    if av:
        raw["average_volume"] = av
    else:
        raw.pop("average_volume", None)
        if text or gal is not None:
            raw["_average_figure_text"] = str(text if text else gal)
    rec.update(volume_gal=None, volume_text=None, estimate_flag="unknown")
    return "average" if av else "average_no_figure"
    if rec.get("volume_gal") is None and not rec.get("volume_text"):
        return None
    method = raw.get("volume_method")
    m = AVERAGE_METHOD_RE.search(method) if isinstance(method, str) else None
    gal = rec.get("volume_gal")
    if m is None or not isinstance(gal, (int, float)) or isinstance(gal, bool) or gal <= 0:
        return "volume"
    raw["average_volume"] = {"gallons": gal, "text": rec.get("volume_text"), "years": int(m.group(1)),
                             "method": method}
    rec.update(volume_gal=None, volume_text=None, estimate_flag="unknown")
    return "average"


# A time line whose bracket before "ACTIVATED at" names the Ceased state (Holyoke's CSO 009, the "Partly Treated"
# location: "ed].[Ceased] ACTIVATED at 12/24/26 21:20:00 EST"; its Active notices read "[Active CSO] ACTIVATED at",
# its updates "[Active for 8 hours] ACTIVATED at"; the bracket agrees with the status line on all 33, 2027-01-01)
CEASED_BRACKET_RE = re.compile(r"(?i)\[\s*ceased\s*\]\s*activated\s+at\b")
ACTIVATED_RE = re.compile(r"(?i)\bactivated\s+at\b")
LINE_TIME_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})(?!\d)\s+(\d{1,2}):(\d{2})")   # holyoke.TIME_RE's date and time
CEASED_STATE_BASIS = 'the notice gives this time for its "Ceased" state'


def apply_ceased_time(rec: dict) -> str | None:
    """A Ceased notice whose time line gives its time for the Ceased state ("[Ceased] ACTIVATED at", case and spacing
    free; the line holding exactly one "ACTIVATED at" and exactly one date and time, after it, so the bracket governs
    the time the parser read: Astra 2027-01-01 P2-5) states the time the discharge ceased, not a start: the parser (ingest/mail/holyoke.py, which reads
    "ACTIVATED at" as a start) left it in started_at with no end; that time becomes ended_at, started_at None,
    raw._time_note goes and raw._ended_at_basis is CEASED_STATE_BASIS. Only a record with raw._notice_state "ceased",
    no ended_at and a start is changed. Idempotent.

    Applied like apply_average_volume: by the refresh to every e-mail record of a list before linking
    (ingest.operator_mail.build_list), to a list's records kept after a failed read (operator_mail.kept_record), and
    by ma_record when it places at once; no parser VERSION changes, so no stored message is read again.

    Returns "ceased_time" when the record carries a Ceased time taken from its state line (now or before),
    "activated_other" for a Ceased notice whose time line reads "ACTIVATED at" after another bracket or none, or
    holds two "ACTIVATED at" clauses or two times (left as it is, counted), else None."""
    raw = rec.get("raw") if isinstance(rec.get("raw"), dict) else None
    if raw is None or raw.get("_notice_state") != "ceased":
        return None
    if raw.get("_ended_at_basis") == CEASED_STATE_BASIS and rec.get("ended_at"):
        return "ceased_time"
    line = raw.get("_time_line")
    line = line if isinstance(line, str) else ""
    if not ACTIVATED_RE.search(line):
        return None
    acts, times = list(ACTIVATED_RE.finditer(line)), list(LINE_TIME_RE.finditer(line))
    brk = CEASED_BRACKET_RE.search(line)
    if len(acts) != 1 or len(times) != 1 or brk is None or brk.end() != acts[0].end() \
            or times[0].start() < acts[0].end():
        return "activated_other"
    own = raw.get("_notice_time") or rec.get("started_at")
    if rec.get("ended_at") or not own:
        return None
    rec["ended_at"] = own
    rec["started_at"] = None
    for k in ("_time_note", "_notice_time", "_started_at_basis"):
        raw.pop(k, None)
    raw["_ended_at_basis"] = CEASED_STATE_BASIS
    return "ceased_time"


PLACE_RAW = ("_water", "_fields_set_aside", "_coords")      # the raw notes placement writes, in ma_record's order


def apply_place(rec: dict, spec: dict, ctx: dict) -> dict:
    """Place a record ma_record made (with or without a ctx) with the lookups in ctx: the outfall's point and name, its
    water's slugs and how it was matched, raw._water and raw._coords. Everything placement sets is set again, so a
    record placed under other lookups comes out as ma_record would make it under these. The inputs are what the
    notice said and ma_record kept: the permit, the outfall number and suffix (raw._outfall_key, _outfall_suffix) and
    the water (waterbody_text). Changes rec in place and returns it."""
    raw = rec.get("raw") or {}
    lay, echo, slugs, wmatch, wnote = place(ctx, spec, rec.get("npdes_permit"), raw.get("_outfall_key"),
                                            raw.get("_outfall_suffix"), rec.get("waterbody_text"))
    lat = lon = coord_source = coords = None
    if lay and lay.get("lat") is not None:
        lat, lon, coord_source = round(lay["lat"], 6), round(lay["lon"], 6), "outfall_layer"
        coords = f"MassDEP CSOs layer DEP_OUTFL_ {lay['dep_id']} (locations are estimates)"
    elif echo and echo.get("lat") is not None:
        lat, lon, coord_source = echo["lat"], echo["lon"], "outfall_layer"
        coords = f"EPA ECHO CSO inventory {echo['npdes_permit']} outfall {echo['outfall']}"
    new = {k: v for k, v in raw.items() if k not in PLACE_RAW}
    for k, v in (("_water", wnote or None), ("_fields_set_aside", raw.get("_fields_set_aside")), ("_coords", coords)):
        if v:
            new[k] = v if k == "_fields_set_aside" else strip_personal(v)    # as common.event scrubs raw
    rec["raw"] = new
    rec.update(outfall_name=(lay or {}).get("address"), water_slugs=slugs, water_match=wmatch, lat=lat, lon=lon,
               coord_source=coord_source)
    return rec
