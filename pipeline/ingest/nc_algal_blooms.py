"""NC DEQ Division of Water Resources algal bloom reports -> data/build/events/nc-dwr-algal-bloom-reports.json
(and, with --backfill, data/build/events/nc-fish-kill-algal-bloom.json).

Source
  NC DEQ Division of Water Resources fish kill and algal bloom reports, public ArcGIS layers in the DEQ
  organisation, queried as JSON with points in WGS84:
    - current: North_Carolina_Fish_Kills_and_Algal_Blooms_Public_Reports/FeatureServer/0 ("Fish Kill and Algal
      Bloom Incidents"; 260 reports on 2026-11-04, January to November 2026, edited daily): incident_id,
      report_type (Algal Bloom / Fish Kill / Fish Kill and Algal Bloom), observation_date ("Date Incident First
      Observed"), waterbody, county, regional_office, area_impacted and units, investigation_status (Received /
      In Progress / Completed), final_investigation_comments ("Final Investigation Public Comments"), lab_id.
    - archive (--backfill, or once more when the saved copy is of an older ARCHIVE_VERSION):
      Fish_Kill_Algal_Bloom_Public_View/FeatureServer/0 (1,364 reports, 2020 to 2026-03-10, no longer edited): probid,
      category (AlgalBloom / FishKill / BothFKAB), EventDate, Waterbody, County, RO, Confirmed (Yes / No / blank),
      CreationDate ("Submitted On").
  These are reports to DWR (many from the public) and DWR's findings, not advisories: DWR posts no advisory
  status. No licence; credit NC DEQ Division of Water Resources.

Record rules
  - Only reports that include an algal bloom become records (event_type hab_advisory, category bloom); fish kill
    reports alone are counted in meta.fish_kill_reports and are not events. A negative finding in DWR's final
    public comment or archive Confirmed=No is kept as an unknown record quoting the finding
    only when the complete text is unambiguous and contains no advice or contrary finding.
    Otherwise the report keeps its caution. Saved records are reevaluated by the same guard.
  - status "unknown" (a report, not an advisory): the status build shows a report for 7 days from the
    observation date as an unconfirmed bloom advisory, never red. started_at is the observation date
    (time_precision minute); no end. reported_at is the submission time where the layer has one (archive).
  - event_id nc-dwr-algal-bloom-reports:<incident_id> (else the globalid); archive nc-fish-kill-algal-bloom:<probid>
    (else the GlobalID). Reports that leave the current layer are kept. The two layers overlap in January to
    March 2026: an archive report with the same incident id, or the same observation minute and county, is
    duplicate_of the current record.
  - advice_text: the sentence of DWR's public comment that advises the public ("... avoid contact ..."), when
    there is one; the whole public comment stays in raw.
  - waterbody_text as given; water_slugs empty (no North Carolina water records yet).

Published fields
  All returned attributes and source coordinates are retained. Reporter contact keys are declared per source
  for omission from the site's Record details, while remaining in downloads.

Saved archive
  The archive's events file carries meta.archive_version (ARCHIVE_VERSION). A copy read before 2026-11-25 (no version)
  has its points rounded to three decimals (about 100 m); when the saved copy is older, the next run reads the archive
  layer once more (one query of its 1,364 rows) and writes it again with DWR's own points. Record ids (probid, else the
  GlobalID) do not change. A failed or incomplete read (no rows, the transfer limit still exceeded, fewer rows
  than the layer's own count, or far fewer bloom reports than are saved) keeps the saved copy and its version and
  is tried again at the next run.

Cadence: daily (reports arrive a few a week in season). Run from pipeline/:
  python -m ingest.nc_algal_blooms [--file layer.json] [--backfill [--backfill-file archive.json]]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import http_get
from common import EVENTS_DIR, HEADERS, event, now_iso, path_notes_to_meta, read_json, save_raw, write_events
from common import error_detail, error_text

SOURCE_ID = "nc-dwr-algal-bloom-reports"
ARCHIVE_ID = "nc-fish-kill-algal-bloom"
ORG = "https://services2.arcgis.com/kCu40SDxsCGcuUWO/arcgis/rest/services"
LAYER = f"{ORG}/North_Carolina_Fish_Kills_and_Algal_Blooms_Public_Reports/FeatureServer/0"
ARCHIVE_LAYER = f"{ORG}/Fish_Kill_Algal_Bloom_Public_View/FeatureServer/0"
PAGE_URL = "https://www.deq.nc.gov/about/divisions/water-resources/water-sciences-section/algal-blooms"
TZ = ZoneInfo("America/New_York")
AUTHORITY = "NC DEQ Division of Water Resources (fish kill and algal bloom reports)"
FIELDS = ["objectid", "globalid", "incident_id", "report_type", "fish_kill_number", "observation_date", "area_impacted",
          "area_units", "regional_office", "county", "waterbody", "investigation_status", "final_investigation_comments",
          "lab_id"]
ARCHIVE_FIELDS = ["OBJECTID", "probid", "category", "GlobalID", "CreationDate", "County", "Waterbody", "ApproxArea",
                  "AreaUnits", "Duration", "EventDate", "RO", "Confirmed", "fkCount", "SubmitDate"]
BASIS = ("A report to NC DEQ of an algal bloom, with DWR's investigation status and public comment; not an advisory. "
         "The point is as published by DWR.")
# the saved archive's version (meta.archive_version): 2, the points as DWR gives them; a copy with none (1: points
# rounded to three decimals) is read again once by the next run (archive_due)
ARCHIVE_VERSION = 2
ADVICE_RE = re.compile(r"[^.\n]*\b(avoid contact|stay out|keep (children|pets)|prevent children)[^.\n]*\.", re.I)

# Only complete, affirmative incident findings can suppress a report. Every sentence must
# qualify: an unrecognized clause, advice, positive result or pending test keeps the caution.
_BLOOM = r"(?:(?:active|algal|cyanobacterial)\s+)*bloom"
_TOXIN = r"(?:microcystins?|cyanotoxins?|toxins?)"
NEGATIVE_SENTENCE = re.compile(
    rf"no\s+{_BLOOM}(?: and algae accumulation)?\s+(?:(?:was|were)\s+)?(?:found|observed|detected)|"
    rf"(?:an? |the |this ){_BLOOM}\s+(?:was|is)\s+not\s+(?:observed|found|detected)|"
    r"upon further investigation it was determined this is duck weed and not an algal bloom|"
    rf"no\s+{_TOXIN}(?:\s+\(toxin\))?\s+(?:(?:was|were)\s+)?(?:found|observed|detected)(?: in samples)?|"
    rf"(?:{_TOXIN}(?: test strip sample| test results?)?|Abraxis microcystic test results) "
    r"(?:was|were) (?:negative|below (?:the )?detection limits?)|"
    r"ARO staff ran the Abraxis strip test for microcystins and reported negative|"
    r"(?:the algae|these (?:green )?algae) (?:are|were) not (?:harmful or )?toxic|"
    r"all samples were not toxin[- ]producing", re.I)


def negative_finding(raw: dict) -> dict | None:
    comment = clean(raw.get("final_investigation_comments"))
    sentences = [s.strip() for s in comment.split(".") if s.strip()]
    if sentences and not all(NEGATIVE_SENTENCE.fullmatch(s) for s in sentences):
        return None
    confirmed = clean(raw.get("Confirmed")).lower()
    if confirmed == "yes":
        return None
    if confirmed == "no":
        return {"field": "Confirmed", "value": clean(raw["Confirmed"])}
    if sentences:
        return {"field": "final_investigation_comments", "value": comment}
    return None


def apply_finding(record: dict) -> dict:
    raw = record.get("raw") or {}
    previous = raw.get("_negative_finding")
    if previous:
        # Reevaluate saved classifications made by the former fragment-based guard.
        label = "Confirmed" if previous["field"] == "Confirmed" else "Final investigation public comments"
        old_quote = f"NC DEQ Division of Water Resources, {label}: “{previous['value']}”"
        if not record.get("advice_text") or record["advice_text"] == old_quote:
            record["advice_text"] = advice(raw.get("final_investigation_comments"))
        raw.pop("_negative_finding")
        raw["_basis"] = BASIS
        record.update(event_type="hab_advisory", status="unknown")
    finding = negative_finding(raw) if not record.get("advice_text") else None
    if finding:
        raw.update(_negative_finding=finding,
                   _basis="DWR's negative investigation finding, retained as a listing.")
        label = "Confirmed" if finding["field"] == "Confirmed" else "Final investigation public comments"
        record.update(event_type="unknown", status="unknown",
                      advice_text=f"NC DEQ Division of Water Resources, {label}: “{finding['value']}”")
    return record


def ms_iso(v) -> str | None:
    if v in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(float(v) / 1000, UTC).astimezone(TZ).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def clean(v) -> str:
    return " ".join(str(v if v is not None else "").split())


def advice(comment) -> str | None:
    m = ADVICE_RE.search(str(comment or ""))
    return clean(m.group(0)) if m else None


def point(g: dict) -> tuple[float | None, float | None]:
    try:
        return float(g["y"]), float(g["x"])
    except (KeyError, TypeError, ValueError):
        return None, None


def query(sess: requests.Session, url: str, fields: list[str], oid: str, source: str,
          info: dict | None = None) -> list[dict]:
    """Every feature of the layer, page by page. info (optional) receives exceeded_transfer_limit: True when the last
    page still said the layer holds more rows than were returned (an answer cut short)."""
    feats, offset = [], 0
    while True:
        r = http_get(f"{url}/query", get=sess.get, params={"where": "1=1", "outFields": "*", "outSR": 4326, "f": "json",
                                              "orderByFields": oid, "resultOffset": offset, "resultRecordCount": 2000},
                     timeout=(15, 90))
        r.raise_for_status()
        d = r.json()
        if "error" in d:
            raise RuntimeError(f"ArcGIS error: {d['error']}")
        got = d.get("features") or []
        feats += got
        if not d.get("exceededTransferLimit") or not got:
            if info is not None:
                info["exceeded_transfer_limit"] = bool(d.get("exceededTransferLimit"))
            break
        offset += len(got)
    save_raw(source, json.dumps({"layer": url, "features": feats}, ensure_ascii=False), "json")
    return feats


def keep(a: dict, fields: list[str]) -> dict:
    return dict(a)


def is_bloom(kind) -> bool:
    s = clean(kind).lower().replace(" ", "")
    return "algal" in s or s == "bothfkab"


def current_record(f: dict, fetched_at: str) -> dict:
    a = keep(f.get("attributes") or {}, FIELDS)
    lat, lon = point(f.get("geometry") or {})
    rid = clean(a.get("incident_id")) or clean(a.get("globalid")).strip("{}").lower()
    comment = a.get("final_investigation_comments")
    raw = {**a, "_basis": BASIS, "_layer": LAYER}
    return apply_finding(event(
        source_id=SOURCE_ID, source_record_id=rid, event_type="hab_advisory", status="unknown",
        waterbody_text=clean(a.get("waterbody")) or None, water_slugs=[], water_match="none",
        lat=lat, lon=lon, coord_source="source" if lat is not None else None,
        coord_precision_m=None,
        started_at=ms_iso(a.get("observation_date")), time_precision="minute" if a.get("observation_date") else None,
        fetched_at=fetched_at, material=None, authority=AUTHORITY, advice_text=advice(comment),
        source_url=f"{LAYER}/query?where=objectid%3D{a.get('objectid')}&outFields=*&f=json", raw=raw,
        parse_error=None if a.get("observation_date") else "no observation date",
    ))


def archive_record(f: dict, fetched_at: str) -> dict:
    a = keep(f.get("attributes") or {}, ARCHIVE_FIELDS)
    lat, lon = point(f.get("geometry") or {})
    rid = clean(a.get("probid")) or clean(a.get("GlobalID")).strip("{}").lower()
    conf = clean(a.get("Confirmed")).lower()
    raw = {**a, "_basis": BASIS, "_layer": ARCHIVE_LAYER}
    if conf in ("yes", "no"):
        raw["_confirmed"] = conf == "yes"
    return apply_finding(event(
        source_id=ARCHIVE_ID, source_record_id=rid, event_type="hab_advisory", status="unknown",
        waterbody_text=clean(a.get("Waterbody")) or None, water_slugs=[], water_match="none",
        lat=lat, lon=lon, coord_source="source" if lat is not None else None,
        coord_precision_m=None,
        started_at=ms_iso(a.get("EventDate")), time_precision="minute" if a.get("EventDate") else None,
        reported_at=ms_iso(a.get("CreationDate")), fetched_at=fetched_at, authority=AUTHORITY,
        source_url=f"{ARCHIVE_LAYER}/query?where=OBJECTID%3D{a.get('OBJECTID')}&outFields=*&f=json", raw=raw,
        parse_error=None if a.get("EventDate") else "no event date",
    ))


def build(features: list[dict], fetched_at: str, prev_records: list[dict], archive: bool = False) -> tuple[list[dict], dict]:
    kind_field = "category" if archive else "report_type"
    make = archive_record if archive else current_record
    records, fish_only, kinds = {}, 0, Counter()
    for f in features:
        a = f.get("attributes") or {}
        kinds[clean(a.get(kind_field))] += 1
        if not is_bloom(a.get(kind_field)):
            fish_only += 1
            continue
        rec = make(f, fetched_at)
        if rec["event_id"] in records:
            rec["event_id"] += f":{a.get('OBJECTID') or a.get('objectid')}"
        records[rec["event_id"]] = rec
    kept = 0
    for p in prev_records:
        if p["event_id"] not in records:
            p.setdefault("raw", {})
            p["raw"]["_missing_from_layer_since"] = p["raw"].get("_missing_from_layer_since") or fetched_at
            records[p["event_id"]] = apply_finding(p)
            kept += 1
    out = sorted(records.values(), key=lambda r: (r.get("started_at") or "", r["event_id"]), reverse=True)
    stats = {"layer_rows": len(features), "bloom_reports": len(out) - kept, "kept_from_earlier_runs": kept,
             "fish_kill_reports": fish_only, "report_types": dict(kinds),
             "negative_findings": sum(bool((r.get("raw") or {}).get("_negative_finding")) for r in out),
             "with_coordinates": sum(1 for r in out if r.get("lat") is not None)}
    return out, stats


def mark_duplicates(archive: list[dict], current: list[dict]) -> int:
    """An archive report that the current layer also holds (the same incident id, or the same observation minute
    in the same county) is duplicate_of the current record."""
    by_id = {r["source_record_id"]: r["event_id"] for r in current}
    by_when = {(r.get("started_at"), clean((r.get("raw") or {}).get("county")).lower()): r["event_id"]
               for r in current if r.get("started_at")}
    n = 0
    for r in archive:
        hit = by_id.get(r["source_record_id"]) or by_when.get(
            (r.get("started_at"), clean((r.get("raw") or {}).get("County")).lower())) if r.get("started_at") else \
            by_id.get(r["source_record_id"])
        if hit:
            r["duplicate_of"] = hit
            r["raw"]["_duplicate_basis"] = "the current reports layer holds the same report"
            n += 1
    return n


def archive_due(path: Path | None = None) -> bool:
    """True when a saved copy of the archive exists and is of an older ARCHIVE_VERSION (its points rounded): the run
    reads the archive layer once more. No saved copy: the archive is read only with --backfill."""
    doc = read_json(path or EVENTS_DIR / f"{ARCHIVE_ID}.json", {}) or {}
    if not doc.get("records"):
        return False
    return ((doc.get("meta") or {}).get("archive_version") or 1) < ARCHIVE_VERSION


def layer_count(sess: requests.Session, url: str) -> int:
    """The number of rows the layer holds, by its own count (returnCountOnly)."""
    r = http_get(f"{url}/query", get=sess.get, params={"where": "1=1", "returnCountOnly": "true", "f": "json"},
                 timeout=(15, 90))
    r.raise_for_status()
    d = r.json()
    if "error" in d or not isinstance(d.get("count"), int):
        raise RuntimeError(f"ArcGIS count: {d.get('error') or 'no count in the answer'}")
    return d["count"]


# a re-read that returns fewer than this share of the saved archive's records is not a complete answer
SAVED_SHARE = 0.95


def archive_shortfall(rows: int, records: int, layer_rows: int | None, exceeded: bool, saved: int) -> str | None:
    """Why an answer from the archive layer is not complete enough to replace the saved copy, else None: no rows, the
    transfer limit still exceeded, fewer rows than the layer's own count (layer_rows; None for a saved file), or far
    fewer bloom records than are saved (a frozen archive does not shrink)."""
    if rows == 0:
        return "the archive layer returned no rows"
    if exceeded:
        return f"the archive layer returned {rows} rows and still reported more (transfer limit exceeded)"
    if layer_rows is not None and rows < layer_rows:
        return f"the archive layer returned {rows} of the {layer_rows} rows it counts"
    if saved and records < saved * SAVED_SHARE:
        return f"the archive layer gave {records} bloom reports where {saved} are saved"
    return None


def _features(path: str) -> list[dict]:
    d = json.loads(Path(path).read_text())
    return d.get("features") or []


def main(argv=None) -> int:
    from build import redact
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", help="a saved query response of the current layer")
    ap.add_argument("--backfill", action="store_true", help="also read the 2020 - March 2026 archive layer once")
    ap.add_argument("--backfill-file", help="a saved query response of the archive layer")
    args = ap.parse_args(argv)
    fetched_at = now_iso()
    sess = requests.Session()
    sess.headers.update(HEADERS)
    try:
        feats = _features(args.file) if args.file else query(sess, LAYER, FIELDS, "objectid", SOURCE_ID)
    except Exception as e:  # noqa: BLE001
        write_events(SOURCE_ID, [], ok=False, error=f"{error_text(e)}")
        print(f"{SOURCE_ID}: FAILED {error_detail(e)}", file=sys.stderr)
        return 1
    prev = (read_json(EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}).get("records", [])
    records, stats = build(feats, fetched_at, prev)
    records = redact.redact_events(records)
    meta = {**stats, "layer": LAYER, "page": PAGE_URL, "statewide": True, "registry_ids": [SOURCE_ID],
            "credit": "NC DEQ Division of Water Resources, fish kill and algal bloom reports"}
    path_notes_to_meta(records, meta)
    path = write_events(SOURCE_ID, records, ok=True, meta=meta)
    print(f"{SOURCE_ID}: {stats['bloom_reports']} bloom reports, {stats['fish_kill_reports']} fish kill only, "
          f"{stats['kept_from_earlier_runs']} kept -> {path}")
    asked = bool(args.backfill or args.backfill_file)
    if asked or archive_due():
        info: dict = {}
        try:
            if args.backfill_file:
                af, counted = _features(args.backfill_file), None
            else:
                counted = layer_count(sess, ARCHIVE_LAYER)
                af = query(sess, ARCHIVE_LAYER, ARCHIVE_FIELDS, "OBJECTID", ARCHIVE_ID, info=info)
        except Exception as e:  # noqa: BLE001
            write_events(ARCHIVE_ID, [], ok=False, error=f"{error_text(e)}")
            print(f"{ARCHIVE_ID}: FAILED {error_detail(e)}", file=sys.stderr)
            # the saved copy stays (write_events keeps it on a failed read); a re-read the run made by itself is tried
            # again next run and does not fail the current layer's run
            return 1 if asked else 0
        arecs, astats = build(af, fetched_at, [], archive=True)
        saved = len((read_json(EVENTS_DIR / f"{ARCHIVE_ID}.json", {}) or {}).get("records") or [])
        short = archive_shortfall(len(af), len(arecs), counted, bool(info.get("exceeded_transfer_limit")), saved)
        if short:
            # an incomplete answer never replaces the saved copy: the saved records and their version stay, the read
            # is marked failed, and the archive is read again at the next run
            write_events(ARCHIVE_ID, [], ok=False, error=short)
            print(f"{ARCHIVE_ID}: FAILED {short}", file=sys.stderr)
            return 1 if asked else 0
        astats["duplicate_of_current"] = mark_duplicates(arecs, records)
        arecs = redact.redact_events(arecs)
        ameta = {**astats, "layer": ARCHIVE_LAYER, "page": PAGE_URL, "frozen": True, "statewide": True,
                 "archive_version": ARCHIVE_VERSION,
                 "registry_ids": [ARCHIVE_ID], "credit": "NC DEQ Division of Water Resources, fish kill and algal bloom reports"}
        path_notes_to_meta(arecs, ameta)
        ap_ = write_events(ARCHIVE_ID, arecs, ok=True, meta=ameta)
        print(f"{ARCHIVE_ID}: {astats['bloom_reports']} bloom reports, {astats['fish_kill_reports']} fish kill only -> {ap_}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
