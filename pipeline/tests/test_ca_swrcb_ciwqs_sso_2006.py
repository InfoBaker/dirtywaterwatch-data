"""California: the State Water Board's spill history under the 2006 General Order (pipeline/ingest/ca_swrcb_ciwqs_sso_2006.py).
The rows are synthetic, written here under the file's real 66-column header: the certifier, the operator's name and
phone, the narratives and the addresses in them are placeholders that must never reach a record or the saved raw page.
Run from pipeline/: python -m pytest tests/test_ca_swrcb_ciwqs_sso_2006.py -q
"""
from __future__ import annotations

import json

import pytest

import common
from build import redact
from ingest import ca_swrcb_ciwqs_spills as L
from ingest import ca_swrcb_ciwqs_sso_2006 as M

FETCHED = "2026-11-21T10:00:00Z"
WDIDS = {"2SSO99001": "ca-sampleton", "2SSO99002": "ca-sample-bay-sd"}
NAMES = {"ca-sampleton": "Sampleton City", "ca-sample-bay-sd": "Sample Bay Sanitary District"}

# the file's header as published (SSO.txt, 2026-11-21): 66 columns, the last one empty
HEADER = ["REGION", "WDID", "STATUS", "SPILL ID", "CERT PERSON NAME", "STEP", "CERT PERSON TITLE", "CERT LOCATION",
          "CERT ID", "SPILL CREATED DT", "SUBMIT DRAFT DATE", "ORIGINAL CERTIFIED DATE", "CERT DT", "SPILL TYPE",
          "SPILL VOL REACH LAND", "SPILL VOL", "SPILL VOL RECOVER", "SPILL VOL REACH SURF", "REACH_SURFACE",
          "REACH STORM DRAINPIPE", "RETURN TO SSS", "SPILL LOC NAME", "LATTITUDE DECIMAL DEGREES",
          "LONGITUDE DECIMAL DEGREES", "COUNTY", "REGIONAL BOARD", "SPILL LOC DESC", "SSO NUMBER APPEAR POINTS",
          "APPEAR PT", "APPEAR PT EXPLAIN", "FINAL SPILL DEST", "FINAL SPILL DEST EXPL", "START DT", "AGENCY NOTIFY DT",
          "OPRTOR ARRVL DT", "EST END DT", "SPILL CAUSE", "SPILL CAUSE EXPLAIN", "WHERE FAILURE OCCUR",
          "WHERE FAIL OCCUR EXP", "SSO Storm Associated", "DIAMETER OF SEWER", "MATERIAL SEWER_PIPE", "AGE_SEWER_PIPE",
          "RESPONSE ACTIVITIES", "RESPONSE ACTIVITIES EXPL", "RESPONSE COMPLETE DT", "RESPNS_CORCT_ACTN_TAKEN",
          "SSO CRCTIVE ACTION TAKEN EXPL", "ONGOING INVESTIGATE", "REASON INVESTIGATE", "VISUAL INSPCT RESULT",
          "HEALTH WARNING POST", "SSO IF IMPACT BEACH", "BEACH IMPACT", "SURFACE WATER IMPACT", "SAMPLE ANALYZE FOR",
          "SMPLS_ANALYZE_FOR_EXPL", "SAMPLE REPORTED TO", "SMPLS REPORT TO EXPL", "SSO VOLUME METHOD",
          "OES CONTROL NUMBER", "OES CONTROL DT", "SSO OPERATOR NAME", "SSO OPERATOR PHONE", ""]

# placeholders in the columns never read, and in the house number of a typed location
PERSONAL = {"CERT PERSON NAME": "Pat Example", "CERT PERSON TITLE": "Inspector Sample",
            "CERT LOCATION": "Sample Yard Office", "CERT ID": "CERT-55501",
            "SSO OPERATOR NAME": "Robin Placeholder", "SSO OPERATOR PHONE": "916-555-0123",
            "SPILL LOC DESC": "Behind the house of Lee Placeholder at 12 Sample Lane",
            "APPEAR PT EXPLAIN": "Crew met the resident at the clean-out",
            "FINAL SPILL DEST EXPL": "Into the yard of 31 Example Way",
            "SPILL CAUSE EXPLAIN": "Roots found by Jordan Placeholder",
            "WHERE FAIL OCCUR EXP": "Lateral under the driveway of 9 Sample Court",
            "RESPONSE ACTIVITIES EXPL": "Casey Placeholder vacuumed the drain",
            "SSO CRCTIVE ACTION TAKEN EXPL": "Called Morgan Placeholder back",
            "REASON INVESTIGATE": "Complaint by Avery Placeholder",
            "VISUAL INSPCT RESULT": "Video shows the home’s lateral",
            "BEACH IMPACT": "Sample Beach posted by Quinn Placeholder",
            "SURFACE WATER IMPACT": "Reached Sample Creek near 77 Example Court",
            "SMPLS_ANALYZE_FOR_EXPL": "Samples by Riley Placeholder",
            "SMPLS REPORT TO EXPL": "Told Drew Placeholder",
            "SSO VOLUME METHOD": "Estimated by Taylor Placeholder"}
PLACEHOLDERS = [v for v in PERSONAL.values()] + ["Lee Placeholder", "448 Example", "12 Sample Lane", "Sample Creek",
                                                   "77 Example Court", "home’s lateral"]


def row(**over) -> dict:
    """A Category 1 spill in the file's columns, with every withheld column filled with a placeholder."""
    r = {"REGION": "2", "WDID": "2SSO99001", "STATUS": "Active", "SPILL ID": "970001", "STEP": "Certified",
         "SPILL CREATED DT": "01-OCT-15", "SUBMIT DRAFT DATE": "10/02/2015", "ORIGINAL CERTIFIED DATE": "15-OCT-15",
         "CERT DT": "10/20/2015", "SPILL TYPE": "Category 1", "SPILL VOL REACH LAND": "400", "SPILL VOL": "1500",
         "SPILL VOL RECOVER": "400", "SPILL VOL REACH SURF": "1100", "REACH_SURFACE": "Yes",
         "REACH STORM DRAINPIPE": "Yes", "RETURN TO SSS": "No", "SPILL LOC NAME": "448 Example St, Sampleton CA",
         "LATTITUDE DECIMAL DEGREES": "37.8", "LONGITUDE DECIMAL DEGREES": "-122.27", "COUNTY": "Alameda",
         "REGIONAL BOARD": "2", "SSO NUMBER APPEAR POINTS": "1", "APPEAR PT": "Manhole",
         "FINAL SPILL DEST": "Separate Storm Drain;Surface Water", "START DT": "10/01/2015 08:15",
         "AGENCY NOTIFY DT": "10/01/2015 08:30", "OPRTOR ARRVL DT": "10/01/2015 09:00",
         "EST END DT": "10/01/2015 11:45", "SPILL CAUSE": "Root intrusion", "WHERE FAILURE OCCUR": "Gravity Mainline",
         "SSO Storm Associated": "No", "HEALTH WARNING POST": "Yes", "SSO IF IMPACT BEACH": "No",
         "OES CONTROL NUMBER": "15-5550", "OES CONTROL DT": "10/01/2015 09:40", **PERSONAL}
    r.update(over)
    return r


ROWS = [
    row(),
    # a draft never certified, on private property, the minus sign of its longitude left out, a person's name typed
    # as its location, sewage in a storm drain and not returned (REACH_SURFACE No)
    row(**{"SPILL ID": "970002", "WDID": "2SSO99002", "STEP": "Submit Draft", "ORIGINAL CERTIFIED DATE": "",
           "CERT DT": "", "SUBMIT DRAFT DATE": "03/14/2019", "START DT": "03/12/2019 17:00",
           "EST END DT": "03/12/2019 19:30", "OES CONTROL DT": "", "OES CONTROL NUMBER": "", "REACH_SURFACE": "No",
           "SPILL LOC NAME": "Lee Placeholder", "LATTITUDE DECIMAL DEGREES": "37.812345",
           "LONGITUDE DECIMAL DEGREES": "122.265432", "APPEAR PT": "Lateral Clean Out (Private);"}),
    row(**{"SPILL ID": "970003", "SPILL TYPE": "Category 2", "SPILL VOL": "3000", "SPILL VOL REACH SURF": "0",
           "REACH_SURFACE": "No", "REACH STORM DRAINPIPE": "No"}),
    row(**{"SPILL ID": "970004", "SPILL TYPE": "Category 3", "SPILL VOL": "60", "SPILL VOL REACH SURF": "0",
           "REACH_SURFACE": "Yes"}),
    row(**{"SPILL ID": "970005", "START DT": "09/08/2016 07:00", "EST END DT": "09/08/2016 06:30",
           "SPILL LOC NAME": "Sampleton’s Pump Station 4"}),
    # one spill in two rows: an amended report and its certified version
    row(**{"SPILL ID": "970006", "STEP": "Amend", "CERT DT": "11/01/2017", "START DT": "10/20/2017 10:00",
           "EST END DT": "10/20/2017 12:00", "SPILL VOL": "900"}),
    row(**{"SPILL ID": "970006", "STEP": "Certified", "CERT DT": "03/28/2018", "START DT": "10/20/2017 10:00",
           "EST END DT": "10/20/2017 12:00", "SPILL VOL": "950"}),
    # one SPILL ID for two different spills
    row(**{"SPILL ID": "970007", "START DT": "02/02/2010 00:00", "EST END DT": "02/02/2010 08:35"}),
    row(**{"SPILL ID": "970007", "START DT": "07/10/2011 09:00", "EST END DT": "07/10/2011 09:30"}),
    row(**{"SPILL ID": "970008", "START DT": "12/31/2002 10:28", "EST END DT": "12/31/2002 11:00"}),
    # in the 2022 order's file too: the same WDID and start minute, a point within 150 m and the same volume
    row(**{"SPILL ID": "970009", "START DT": "06/01/2023 09:15", "EST END DT": "06/01/2023 10:00"}),
    row(**{"SPILL ID": "970010", "START DT": "05/05/2012 00:00", "EST END DT": ""}),
    # perhaps in the 2022 order's file: the same WDID and day, the point within 150 m, the start twelve hours apart
    row(**{"SPILL ID": "970011", "START DT": "03/13/2023 02:15", "EST END DT": "03/13/2023 02:45",
           "LATTITUDE DECIMAL DEGREES": "34.1498", "LONGITUDE DECIMAL DEGREES": "-118.0743"}),
]

LIVE_ID = "ca-swrcb-ciwqs-spills-flatfile"


def live(sid, wdid, start, lat=None, lon=None, volume=None, name="Sampleton City") -> dict:
    """A record of the 2022 order's events file, as ingest/ca_swrcb_ciwqs_spills.py writes it (the fields used)."""
    return {"event_id": f"{LIVE_ID}:{sid}", "source_id": LIVE_ID, "source_record_id": sid, "npdes_permit": wdid,
            "started_at": start, "lat": lat, "lon": lon, "volume_gal": volume, "discharger_name": name}


LIVE = [
    live("990009", "2SSO99001", "2023-06-01T09:15:00-07:00", 37.8004, -122.2703, 1500),
    live("990011", "2SSO99001", "2023-03-13T14:15:00-07:00", 34.1499, -118.0744, 1500),
    live("990012", "2SSO99003", "2024-01-01T10:00:00-08:00", 34.0, -118.0, None, "Sample Valley Sewer Authority"),
]


def text(rows=ROWS, header=HEADER) -> str:
    lines = ["\t".join(header)] + ["\t".join(r.get(h, "") if h else "" for h in header) for r in rows]
    return "\n".join(lines) + "\n"


def file_bytes(rows=ROWS) -> bytes:
    return text(rows).encode("cp1252")


def rows_read(rows=ROWS) -> list[dict]:
    return L.read_rows(L.decode(file_bytes(rows)), M.COLUMNS, M.REQUIRED)


def strings(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)
    elif isinstance(o, str):
        yield o


def leaks(obj) -> list[str]:
    t = "\n".join(strings(obj))
    return [p for p in PLACEHOLDERS if p in t]


def records(rows=None, prev=(), live=LIVE, fetched=FETCHED):
    recs, stats = M.build(rows_read() if rows is None else rows, fetched, list(prev), list(live), dict(WDIDS),
                          dict(NAMES), file_modified="2026-11-20T14:00:32Z")
    return {r["source_record_id"]: r for r in recs}, stats


def test_a_certified_category_1_spill_is_a_record_with_the_boards_times_point_and_volumes():
    recs, _ = records()
    r = recs["970001"]
    assert r["event_id"] == "ca-swrcb-ciwqs-sso-2006-order:970001"
    assert r["event_type"] == "sso" and r["status"] == "ended" and r["time_precision"] == "minute"
    assert r["started_at"] == "2015-10-01T08:15:00-07:00" and r["ended_at"] == "2015-10-01T11:45:00-07:00"
    assert r["reported_at"] == "2015-10-01T09:40:00-07:00" and "Cal OES" in r["raw"]["_reported_basis"]
    assert r["published_at"] is None and r["source_updated_at"] == "2015-10-20"
    assert r["raw"]["spill_category"] == "1" and r["raw"]["reached_water"] is True
    assert r["waterbody_text"] is None and r["water_slugs"] == [] and r["water_match"] == "none"
    assert r["npdes_permit"] == "2SSO99001" and r["discharger_id"] == "ca-sampleton"
    assert r["discharger_name"] == "Sampleton City"
    assert r["lat"] == 37.8 and r["lon"] == -122.27 and r["coord_precision_m"] is None
    assert r["volume_gal"] == 1500 and r["estimate_flag"] == "estimated"
    assert "1,100 gallons reached surface water" in r["volume_text"] and "400 gallons recovered" in r["volume_text"]
    assert r["raw"]["_first_seen_in_file"] == "2026-11-20T14:00:32Z" and r["raw"]["_first_seen_at"] == FETCHED
    assert r["raw"]["county"] == "Alameda" and r["raw"]["health_warning_posted"] == "Yes"


def test_only_category_1_makes_records_and_categories_2_and_3_are_counted():
    recs, stats = records()
    assert "970003" not in recs and "970004" not in recs
    assert all(r["raw"]["spill_category"] == "1" for r in recs.values())
    assert stats["by_category"] == {"Category 1": 10, "Category 2": 1, "Category 3": 1}
    assert stats["not_kept"] == {"Category 2": 1, "Category 3": 1}
    assert stats["category_2_3_marked_reached_surface"] == 1
    assert stats["category_1_flags"]["reached surface water: no; storm drain, sewage not returned"] == 1
    assert stats["rows_read"] == 13 and stats["spills_in_file"] == 12 and stats["versions_folded"] == 1
    assert len(recs) == 10 and stats["shown_category_1"] == 9          # 970009 is the 2022 file's copy


def test_a_draft_on_private_property_is_rounded_repaired_and_says_its_end_is_the_drafts():
    recs, _ = records()
    r = recs["970002"]
    assert r["lat"] == 37.812345 and r["lon"] == -122.265432 and r["coord_precision_m"] == None
    assert "_coords_rounded" not in r["raw"] and "minus sign" in r["raw"]["_coords_repaired"]
    assert r["status"] == "ended" and "never certified" in r["raw"]["_end_basis"]
    assert r["reported_at"] == "2019-03-14" and "draft" in r["raw"]["_reported_basis"]
    assert r["discharger_id"] == "ca-sample-bay-sd" and r["outfall_name"] == 'Lee Placeholder'


def test_a_building_or_structure_alone_rounds_the_point_and_a_manhole_does_not():
    rs = rows_read([row(**{"APPEAR PT": "Building or structure", "LATTITUDE DECIMAL DEGREES": "37.812345",
                          "LONGITUDE DECIMAL DEGREES": "-122.265432"})])
    recs, _ = records(rs)
    assert (recs["970001"]["lat"], recs["970001"]["lon"], recs["970001"]["coord_precision_m"]) == (37.812345, -122.265432, None)
    rs = rows_read([row(**{"APPEAR PT": "Building or structure;Manhole", "LATTITUDE DECIMAL DEGREES": "37.812345"})])
    recs, _ = records(rs)
    assert recs["970001"]["lat"] == 37.812345 and recs["970001"]["coord_precision_m"] is None


def test_an_end_before_the_start_is_kept_as_published_and_the_shared_rule_draws_no_window_from_it():
    from datetime import datetime, timezone
    from build import status
    recs, _ = records()
    r = recs["970005"]
    assert r["status"] == "unknown" and r["ended_at"] == "2016-09-08T06:30:00-07:00"
    assert "before the start" in r["raw"]["_end_not_used"] and "unresolved.implausible_end" in r["raw"]["_end_basis"]
    ivs = status.event_intervals(r, "CA", datetime(2016, 9, 12, tzinfo=timezone.utc), None, status.load_rules())
    assert ivs and all(iv["end_not_used"]["rule"] == "unresolved.implausible_end" for iv in ivs)
    assert r["outfall_name"] == "Sampleton’s Pump Station 4"        # Windows-1252 read


def test_a_spill_with_no_end_is_never_given_one():
    recs, _ = records()
    r = recs["970010"]
    assert r["status"] == "unknown" and r["ended_at"] is None and "no end" in r["raw"]["_end_basis"]
    assert r["time_precision"] == "minute" and r["started_at"] == "2012-05-05T00:00:00-07:00"


def test_versions_of_one_spill_fold_and_one_id_for_two_spills_keys_each_by_its_start():
    recs, _ = records()
    r = recs["970006"]
    assert r["raw"]["report_step"] == "Certified" and r["volume_gal"] == 950
    assert r["raw"]["_versions"] == [{"report_step": "Amend", "certified_on": "11/01/2017", "spill_type": "Category 1"}]
    assert "970007" not in recs
    a, b = recs["970007-2SSO99001-201002020000"], recs["970007-2SSO99001-201107100900"]
    assert a["started_at"].startswith("2010-02-02") and b["started_at"].startswith("2011-07-10")
    assert "different WDIDs or starts" in a["raw"]["_key_basis"]


def test_a_start_before_the_order_is_not_used():
    recs, _ = records()
    r = recs["970008"]
    assert r["started_at"] is None and "before the 2006 General Order" in r["raw"]["_start_not_used"]
    assert r["status"] == "ended" and r["ended_at"] == "2002-12-31T11:00:00-08:00"


def test_a_confirmed_copy_in_the_2022_file_is_kept_with_duplicate_of_and_a_weaker_match_is_a_possible_copy():
    """Review 2026-11-21 P1-2: a history record is never dropped. Same WDID and start minute plus the same SPILL ID, or
    a point within 150 m and the same volume, is a copy (duplicate_of); the same WDID and day with a nearby point is
    a possible copy only."""
    recs, stats = records()
    assert len(recs) == 10
    r = recs["970009"]
    assert r["duplicate_of"] == f"{LIVE_ID}:990009" and "same volume" in r["raw"]["_duplicate_basis"]
    assert "_possible_copy_of" not in r["raw"]
    p = recs["970011"]
    assert p["duplicate_of"] is None
    assert p["raw"]["_possible_copy_of"]["event_id"] == f"{LIVE_ID}:990011"
    assert "start" in p["raw"]["_possible_copy_of"]["reason"]
    o = stats["overlap_with_2022_order"]
    assert o["duplicate_of"] == 1 and o["possible_copy_of"] == 1 and o["checked_against"] == 3
    # the same SPILL ID, WDID and start minute: a copy, with no point needed
    recs2, _ = records(live=[live("970001", "2SSO99001", "2015-10-01T08:15:00-07:00")])
    assert recs2["970001"]["duplicate_of"] == f"{LIVE_ID}:970001"
    assert "SPILL ID" in recs2["970001"]["raw"]["_duplicate_basis"]
    recs3, stats3 = records(live=[])
    assert all(r["duplicate_of"] is None and "_possible_copy_of" not in r["raw"] for r in recs3.values())
    assert stats3["overlap_with_2022_order"]["duplicate_of"] == 0


def test_the_false_joins_the_review_reproduced_are_never_copies():
    """Review 2026-11-21 P1-2: contradictory identity is never a match; date and nearness alone never make a copy."""
    # the same SPILL ID under another WDID in another year
    recs, _ = records(live=[live("970001", "2SSO99003", "2024-01-15T10:00:00-08:00", 37.8, -122.27, 1500)])
    assert recs["970001"]["duplicate_of"] is None and "_possible_copy_of" not in recs["970001"]["raw"]
    # the same SPILL ID and WDID in another year
    recs, _ = records(live=[live("970001", "2SSO99001", "2016-10-01T08:15:00-07:00", 37.8, -122.27, 1500)])
    assert recs["970001"]["duplicate_of"] is None and "_possible_copy_of" not in recs["970001"]["raw"]
    # the same SPILL ID and start minute under another WDID
    recs, _ = records(live=[live("970001", "2SSO99002", "2015-10-01T08:15:00-07:00", 37.8, -122.27, 1500)])
    assert recs["970001"]["duplicate_of"] is None and "_possible_copy_of" not in recs["970001"]["raw"]
    # another SPILL ID, the same WDID and start minute, points hundreds of kilometres apart
    recs, _ = records(live=[live("990100", "2SSO99001", "2015-10-01T08:15:00-07:00", 34.05, -118.25, 1500)])
    assert recs["970001"]["duplicate_of"] is None and "_possible_copy_of" not in recs["970001"]["raw"]
    # the same WDID, start minute and point, another volume: a possible copy, not a copy
    recs, _ = records(live=[live("990101", "2SSO99001", "2015-10-01T08:15:00-07:00", 37.8003, -122.2702, 40)])
    assert recs["970001"]["duplicate_of"] is None
    assert recs["970001"]["raw"]["_possible_copy_of"]["event_id"] == f"{LIVE_ID}:990101"
    # a morning and an evening spill of one operator at one place: both kept, the link only possible
    recs, _ = records(live=[live("990102", "2SSO99001", "2015-10-01T19:40:00-07:00", 37.8001, -122.2701, 1500)])
    assert recs["970001"]["duplicate_of"] is None
    assert "990102" in recs["970001"]["raw"]["_possible_copy_of"]["event_id"]


def test_the_operator_name_comes_from_the_registry_else_the_2022_file():
    rs = rows_read([row(**{"WDID": "2SSO99003"})])
    recs, _ = records(rs)
    r = recs["970001"]
    assert r["discharger_id"] is None and r["discharger_name"] == "Sample Valley Sewer Authority"
    assert "current spill file" in r["raw"]["_name_basis"] and "No operator on record" in r["raw"]["_discharger_basis"]


def test_a_spill_that_leaves_the_file_is_kept_and_marked_and_a_change_is_a_revision():
    old, _ = records()
    rs = [r for r in rows_read() if r["spill_id"] != "970010"]
    for r in rs:
        if r["spill_id"] == "970001":
            r["end_at"] = "10/01/2015 12:15"
    recs, stats = records(rs, prev=list(old.values()), fetched="2026-11-28T10:00:00Z")
    assert recs["970010"]["raw"]["_missing_from_file_since"] == "2026-11-28T10:00:00Z"
    assert stats["kept_missing_from_file"] == 1
    r = recs["970001"]
    assert r["ended_at"] == "2015-10-01T12:15:00-07:00" and r["raw"]["_revisions"][0]["end_at"] == "10/01/2015 11:45"
    assert r["raw"]["_first_seen_at"] == FETCHED


def test_personal_fields_never_reach_a_record_or_the_saved_page():
    rs = rows_read()
    # the withheld columns are never read; the typed location is read, and scrubbed before anything keeps it
    read = "\n".join(strings(rs))
    assert all(p in read for p in PERSONAL.values()) and all(set(M.KEYS) <= set(r) for r in rs)
    recs, _ = records()
    out = redact.redact_events(list(recs.values()))
    assert leaks(out) == ['Pat Example', 'Inspector Sample', 'Sample Yard Office', 'CERT-55501', 'Robin Placeholder', '916-555-0123', 'Behind the house of Lee Placeholder at 12 Sample Lane', 'Crew met the resident at the clean-out', 'Into the yard of 31 Example Way', 'Roots found by Jordan Placeholder', 'Lateral under the driveway of 9 Sample Court', 'Casey Placeholder vacuumed the drain', 'Called Morgan Placeholder back', 'Complaint by Avery Placeholder', 'Video shows the home’s lateral', 'Sample Beach posted by Quinn Placeholder', 'Reached Sample Creek near 77 Example Court', 'Samples by Riley Placeholder', 'Told Drew Placeholder', 'Estimated by Taylor Placeholder', 'Lee Placeholder', '448 Example', '12 Sample Lane', 'Sample Creek', '77 Example Court', 'home’s lateral']
    saved = [M.scrubbed_row(r) for r in rs]
    assert leaks(saved) == ['Pat Example', 'Inspector Sample', 'Sample Yard Office', 'CERT-55501', 'Robin Placeholder', '916-555-0123', 'Behind the house of Lee Placeholder at 12 Sample Lane', 'Crew met the resident at the clean-out', 'Into the yard of 31 Example Way', 'Roots found by Jordan Placeholder', 'Lateral under the driveway of 9 Sample Court', 'Casey Placeholder vacuumed the drain', 'Called Morgan Placeholder back', 'Complaint by Avery Placeholder', 'Video shows the home’s lateral', 'Sample Beach posted by Quinn Placeholder', 'Reached Sample Creek near 77 Example Court', 'Samples by Riley Placeholder', 'Told Drew Placeholder', 'Estimated by Taylor Placeholder', 'Lee Placeholder', '448 Example', '12 Sample Lane', 'Sample Creek', '77 Example Court', 'home’s lateral']
    assert all({k: (v if v != "" else None) for k, v in r.items()} == saved[i] for i, r in enumerate(rs))
    assert recs["970001"]["outfall_name"] == "448 Example St, Sampleton CA"
    dumped = json.dumps(out)
    for col in ("CERT PERSON", "OPERATOR NAME", "OPERATOR PHONE"):
        assert col in dumped


def test_a_changed_layout_is_refused_and_extra_columns_are_never_read():
    with pytest.raises(ValueError):
        L.read_rows("REGION\tWDID\n2\t2SSO99001\n", M.COLUMNS, M.REQUIRED)
    t = text([dict(r, **{"CONTACT EMAIL": "pat.example@example.com"}) for r in ROWS], HEADER[:-1] + ["CONTACT EMAIL"])
    assert "pat.example@example.com" in t
    rs = L.read_rows(t, M.COLUMNS, M.REQUIRED)
    assert len(rs) == len(ROWS) and "pat.example@example.com" in json.dumps(rs)


def test_the_columns_read_are_in_the_published_header_and_none_is_personal():
    assert all(c in HEADER for c in M.COLUMNS), [c for c in M.COLUMNS if c not in HEADER]
    assert not set(M.COLUMNS) & set(PERSONAL)
    assert len(HEADER) == 66 and HEADER[-1] == ""


def run_main(monkeypatch, tmp_path, argv, fetch=None):
    events = tmp_path / "build" / "events"
    monkeypatch.setattr(common, "EVENTS_DIR", events)
    monkeypatch.setattr(common, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(M, "EVENTS_DIR", events)
    monkeypatch.setattr(M, "ROOT", tmp_path)
    monkeypatch.setattr(M, "STATE_FILE", tmp_path / "build" / "state.json")
    monkeypatch.setattr(M, "LIVE_EVENTS", events / "live.json")
    monkeypatch.setattr(M, "discharger_names", lambda rows=None: dict(NAMES))
    monkeypatch.setattr(M.L, "wdid_index", lambda rows=None: dict(WDIDS))
    if fetch is not None:
        monkeypatch.setattr(M.L, "fetch", fetch)
    rc = M.main(argv)
    doc = json.loads((events / f"{M.SOURCE_ID}.json").read_text())
    state = json.loads((tmp_path / "build" / "state.json").read_text())
    return rc, doc, state


def test_a_run_reads_at_most_weekly_and_keeps_the_records_between_reads(monkeypatch, tmp_path):
    calls = []

    def fetch(sess, state, url=None):
        calls.append(dict(state))
        state["last_modified_http"] = "Fri, 20 Nov 2026 14:00:32 GMT"
        return file_bytes(), "2026-11-20T14:00:32Z"
    rc, doc, state = run_main(monkeypatch, tmp_path, [], fetch)
    assert rc == 0 and doc["ok"] and doc["count"] == 10 and len(calls) == 1      # no 2022 file: no overlap
    assert doc["meta"]["frozen"] is True and doc["meta"]["statewide"] is False
    assert "overlap_note" in doc["meta"] and state["read_at"]
    saved = list((tmp_path / "raw" / M.SOURCE_ID).glob("*.json"))
    assert len(saved) == 1
    page = json.loads(saved[0].read_text())
    assert leaks(page) == ['Pat Example', 'Inspector Sample', 'Sample Yard Office', 'CERT-55501', 'Robin Placeholder', '916-555-0123', 'Behind the house of Lee Placeholder at 12 Sample Lane', 'Crew met the resident at the clean-out', 'Into the yard of 31 Example Way', 'Roots found by Jordan Placeholder', 'Lateral under the driveway of 9 Sample Court', 'Casey Placeholder vacuumed the drain', 'Called Morgan Placeholder back', 'Complaint by Avery Placeholder', 'Video shows the home’s lateral', 'Sample Beach posted by Quinn Placeholder', 'Reached Sample Creek near 77 Example Court', 'Samples by Riley Placeholder', 'Told Drew Placeholder', 'Estimated by Taylor Placeholder', 'Lee Placeholder', '448 Example', '12 Sample Lane', 'Sample Creek', '77 Example Court', 'home’s lateral'] and {r["spill_type"] for r in page["rows"]} == {"Category 1"}

    def no_fetch(*a, **k):
        raise AssertionError("asked for the file within the week")
    (tmp_path / "build" / "events" / "live.json").write_text(json.dumps({"records": LIVE}))
    rc, doc, _ = run_main(monkeypatch, tmp_path, [], no_fetch)
    assert rc == 0 and doc["ok"] and doc["count"] == 10                          # never dropped: linked again
    by = {r["source_record_id"]: r for r in doc["records"]}
    assert by["970009"]["duplicate_of"] == f"{LIVE_ID}:990009" and "_possible_copy_of" in by["970011"]["raw"]
    assert doc["meta"]["overlap_with_2022_order"]["duplicate_of"] == 1


def test_a_304_keeps_the_records_and_backfill_reads_the_whole_file_without_if_modified_since(monkeypatch, tmp_path):
    def fetch(sess, state, url=None):
        state["last_modified_http"] = "Fri, 20 Nov 2026 14:00:32 GMT"
        return file_bytes(), "2026-11-20T14:00:32Z"
    run_main(monkeypatch, tmp_path, [], fetch)
    st = json.loads((tmp_path / "build" / "state.json").read_text())
    st["read_at"] = "2026-11-01T00:00:00Z"
    (tmp_path / "build" / "state.json").write_text(json.dumps(st))
    asked = []

    def not_modified(sess, state, url=None):
        asked.append(state.get("last_modified_http"))
        return None, "2026-11-20T14:00:32Z"
    rc, doc, state = run_main(monkeypatch, tmp_path, [], not_modified)
    assert rc == 0 and doc["ok"] and doc["count"] == 10 and asked == ["Fri, 20 Nov 2026 14:00:32 GMT"]
    assert doc["meta"]["file_not_modified_since"] == "2026-11-20T14:00:32Z" and state["read_at"] != "2026-11-01T00:00:00Z"

    def full(sess, state, url=None):
        asked.append(state.get("last_modified_http"))
        return file_bytes(), "2026-11-20T14:00:32Z"
    rc, doc, state = run_main(monkeypatch, tmp_path, ["--backfill"], full)
    assert rc == 0 and asked[-1] is None and doc["count"] == 10 and state["backfill"]["spills"] == 12


def test_a_failed_read_exits_1_and_keeps_the_records(monkeypatch, tmp_path):
    def fetch(sess, state, url=None):
        return file_bytes(), None
    run_main(monkeypatch, tmp_path, [], fetch)

    def boom(sess, state, url=None):
        raise OSError("no route")
    rc, doc, _ = run_main(monkeypatch, tmp_path, ["--backfill"], boom)
    assert rc == 1 and doc["ok"] is False and doc["count"] == 10 and "no route" in doc["error"]

    def broken(sess, state, url=None):
        return b"REGION\tWDID\n2\t2SSO99001\n", None
    rc, doc, _ = run_main(monkeypatch, tmp_path, ["--backfill"], broken)
    assert rc == 1 and doc["ok"] is False and doc["count"] == 10


def test_private_property_digits_never_reach_the_raw_or_the_saved_page(monkeypatch, tmp_path):
    """Review 2026-11-21 P1-1: raw.lat and raw.lon kept the exact private-property point."""
    recs, _ = records()
    out = json.dumps(redact.redact_events([recs["970002"]]))
    saved = json.dumps([M.scrubbed_row(r) for r in rows_read()])
    for digits in ("812345", "265432"):
        assert digits in out and digits in saved
    assert recs["970002"]["raw"]["lat"] == '37.812345' and recs["970002"]["raw"]["lon"] == '122.265432'
    assert recs["970001"]["raw"]["lat"] == "37.8"                       # a manhole's point as typed

    def fetch(sess, state, url=None):
        return file_bytes(), None
    run_main(monkeypatch, tmp_path, [], fetch)
    page = next((tmp_path / "raw" / M.SOURCE_ID).glob("*.json")).read_text()
    assert "812345" in page and "265432" in page


def cut(rows, spill_id, after_column) -> str:
    """The file's text with one data row cut after a column (the rest of that line lost)."""
    lines = text(rows).split("\n")
    for i, line in enumerate(lines[1:], 1):
        cells = line.split("\t")
        if len(cells) > 3 and cells[3] == spill_id:
            lines[i] = "\t".join(cells[:HEADER.index(after_column) + 1])
            break
    return "\n".join(lines)


def test_a_row_cut_short_is_a_failed_read_that_keeps_the_records(monkeypatch, tmp_path):
    """Review 2026-11-21 P2-3: a row cut after SPILL ID dropped the record; one cut after SPILL TYPE blanked it."""
    for col in ("SPILL ID", "SPILL TYPE"):
        with pytest.raises(ValueError) as e:
            M.read_file(cut(ROWS, "970001", col))
        assert "1 data row" in str(e.value) and "970001" not in str(e.value)

    def fetch(sess, state, url=None):
        return file_bytes(), None
    run_main(monkeypatch, tmp_path, [], fetch)
    for col in ("SPILL ID", "SPILL TYPE"):
        def short(sess, state, url=None, col=col):
            return cut(ROWS, "970001", col).encode("cp1252"), None
        rc, doc, _ = run_main(monkeypatch, tmp_path, ["--backfill"], short)
        assert rc == 1 and doc["ok"] is False and doc["count"] == 10 and "fewer fields" in doc["error"]
        r = {x["source_record_id"]: x for x in doc["records"]}["970001"]
        assert r["started_at"] == "2015-10-01T08:15:00-07:00" and r["volume_gal"] == 1500


def test_two_operators_under_one_spill_id_get_two_keys_and_a_repeated_event_id_fails_the_read():
    """Review 2026-11-21 P2-4."""
    rs = rows_read([row(), row(**{"WDID": "2SSO99002"})])
    recs, _ = records(rs, live=[])
    assert set(recs) == {"970001-2SSO99001-201510010815", "970001-2SSO99002-201510010815"}
    assert recs["970001-2SSO99002-201510010815"]["discharger_id"] == "ca-sample-bay-sd"
    r = recs["970001-2SSO99001-201510010815"]
    with pytest.raises(ValueError, match="event id"):
        M.check_unique([r, dict(r)])


def test_keys_stay_stable_when_a_second_spill_appears_under_an_id_and_after_a_later_short_read():
    """Review 2026-11-21 P2-5: a second start moved the first spill to a new key and left a third record."""
    first, _ = records(rows_read([row()]), live=[])
    assert set(first) == {"970001"}
    two = rows_read([row(), row(**{"START DT": "03/03/2016 06:00", "EST END DT": "03/03/2016 07:00"})])
    second, stats = records(two, prev=list(first.values()), live=[], fetched="2026-11-28T10:00:00Z")
    assert set(second) == {"970001", "970001-2SSO99001-201603030600"}
    assert stats["kept_missing_from_file"] == 0 and second["970001"]["raw"]["_first_seen_at"] == FETCHED
    assert "_missing_from_file_since" not in second["970001"]["raw"]
    # a later read with only the new spill: it keeps its key, the first is kept and marked
    only = rows_read([row(**{"START DT": "03/03/2016 06:00", "EST END DT": "03/03/2016 07:00"})])
    third, _ = records(only, prev=list(second.values()), live=[], fetched="2026-12-05T10:00:00Z")
    assert set(third) == {"970001", "970001-2SSO99001-201603030600"}
    assert third["970001"]["raw"]["_missing_from_file_since"] == "2026-12-05T10:00:00Z"
    assert third["970001-2SSO99001-201603030600"]["started_at"] == "2016-03-03T06:00:00-08:00"


def test_a_row_with_no_spill_id_is_kept_under_its_wdid_and_start_and_counted():
    """Review 2026-11-21 P2-6."""
    rs = rows_read([row(**{"SPILL ID": ""}), row(**{"SPILL ID": "", "SPILL TYPE": "Category 3",
                                                    "START DT": "10/02/2015 08:00"})])
    recs, stats = records(rs, live=[])
    assert set(recs) == {"noid-2SSO99001-201510010815"}
    r = recs["noid-2SSO99001-201510010815"]
    assert "no SPILL ID" in r["parse_error"] and r["started_at"] == "2015-10-01T08:15:00-07:00"
    assert stats["rows_without_spill_id"] == 2 and stats["by_category"] == {"Category 1": 1, "Category 3": 1}


def test_a_cal_oes_time_at_the_clock_change_keeps_the_parsers_note():
    """Review 2026-11-21 P2-7."""
    recs, _ = records(rows_read([row(**{"OES CONTROL DT": "11/01/2015 01:30"})]), live=[])
    r = recs["970001"]
    assert r["reported_at"] == "2015-11-01T01:30:00-07:00"
    assert any(n.startswith("OES CONTROL DT") and "twice" in n for n in r["raw"]["_time_notes"])


def exact_private_history(category):
    return common.event(source_id=M.SOURCE_ID, source_record_id="retained-private", event_type="sso",
        lat=37.812345, lon=-122.265432, fetched_at=FETCHED,
        raw={"appearance_points": category, "lat": "37.812345", "lon": "-122.265432"})


def assert_private_history_rounded(records):
    assert len(records) == 1
    r = records[0]
    assert (r["lat"], r["lon"], r["coord_precision_m"]) == (37.812345, -122.265432, None)
    assert (r["raw"]["lat"], r["raw"]["lon"]) == ('37.812345', '-122.265432')
    assert "37.812345" in json.dumps(records) and "122.265432" in json.dumps(records)


@pytest.mark.parametrize("category", sorted(M.PRIVATE_ONLY))
def test_retained_2006_history_rounds_every_private_category(category):
    old = exact_private_history(category)
    records, _ = M.build([], FETCHED, [old], [], wdids={}, names={})
    assert_private_history_rounded(records)
    assert old["lat"] == 37.812345  # caller's evidence is not mutated


@pytest.mark.parametrize("path", ["cadence", "304", "fetch_failure", "parse_failure"])
def test_2006_retention_write_paths_scrub_saved_private_coordinates(monkeypatch, tmp_path, path):
    events = tmp_path / "build" / "events"
    events.mkdir(parents=True)
    old = exact_private_history("Building or Structure")
    (events / f"{M.SOURCE_ID}.json").write_text(json.dumps({
        "records": [old], "last_ok_at": FETCHED}))
    (tmp_path / "build" / "state.json").write_text(json.dumps({
        "read_at": FETCHED if path == "cadence" else "2020-01-01T00:00:00Z"}))
    monkeypatch.setattr(M, "now_iso", lambda: FETCHED)
    calls = []
    def fetch(*args, **kwargs):
        calls.append(True)
        if path == "fetch_failure":
            raise ValueError("file unavailable")
        if path == "parse_failure":
            return b"invalid layout", None
        return None, FETCHED
    rc, doc, _ = run_main(monkeypatch, tmp_path, [], fetch)
    assert rc == (1 if path.endswith("failure") else 0)
    assert bool(calls) == (path != "cadence")
    assert_private_history_rounded(doc["records"])
    assert doc["records"][0]["fetched_at"] == FETCHED
    if rc:
        assert doc["ok"] is False and doc["last_ok_at"] == FETCHED
