"""Decision 57 (owner, 2026-11-25): public records are published as the source wrote them; record ids stay.

Each reader below once cut house numbers, names, phones or e-mails from its text. The text now comes through as the
source wrote it, and the ids, built by key-only functions that keep the old cut, are pinned from the fixtures: an id is
a public address (/event/<id>/) and must not change.
"""
import json
from pathlib import Path

from ingest.generic import csv_json
from ingest.generic import runner as R

FIX = Path(__file__).parent / "fixtures"
SOURCE_TEXT = "1234 Main St, call Jane Doe 555-123-4567 jdoe@example.com"
FETCHED = "2026-11-07T13:00:00Z"


# ---------------------------------------------------------------- Tennessee TDEC (generic block, free_text_scrub strict)

TDEC_ROW = ('"Knoxville","Knox","Individual","TN0099901","Example Utilities Board","Example Utilities Board - Plant",'
            '"SSO, Wet Weather","25","09/16/2026","","","' + SOURCE_TEXT + '","Knoxville","x@example.com"\r\n')


def tdec_records():
    _, block = R.load_source("tn-tdec-events-report")
    rows = csv_json.parse(block, (FIX / "tn_tdec_events.csv").read_bytes() + TDEC_ROW.encode())
    return R.build("tn-tdec-events-report", block, rows, FETCHED, (), None)[0]


def test_tdec_ids_are_pinned_and_built_from_the_key_row_only():
    ids = sorted(r["source_record_id"] for r in tdec_records())
    assert ids == [
        "sop-99001-20260410-washout-call-phone-removed-near-house-number-removed-example-hollow-rd",
        "tn0020648-20261028-release-sewer-dry-weather-house-number-removed-example-dr",
        "tn0099901-20260915-sso-wet-weather-house-number-removed-example-ln",
        "tn0099901-20260915-sso-wet-weather-house-number-removed-example-ln~2",
        "tn0099901-20260916-sso-wet-weather-house-number-removed-main-st-call-jane-doe-phone-removed-email-removed",
        "tn0099902-20260302-bypass-no-address",
        "tn0099903-20260601-sso-dry-weather-house-number-removed-fixture-rd",
        "tn0099904-20260505-upset-no-address",
        "tn0099905-nodate-unpermitted-discharge-example-ave",
    ]


def test_tdec_address_comes_through_as_written():
    r = [x for x in tdec_records() if x["source_record_id"].startswith("tn0099901-20260916")][0]
    assert r["outfall_name"] == SOURCE_TEXT + ", Knoxville"
    assert r["raw"]["row"]["event_address"] == SOURCE_TEXT
    assert r["raw"]["_outfall_name_basis"] == "Event Address and Event City"
    assert "removed" not in json.dumps({k: v for k, v in r.items() if k not in ("event_id", "source_record_id")})


# ---------------------------------------------------------------- Memphis (suite numbers were cut on read)

def test_memphis_location_is_kept_and_its_id_pinned():
    from ingest import tn_memphis_cd_quarterly as M
    cell = "1234 MAIN ST STE 5, call Jane Doe 555-123-4567 jdoe@example.com"
    assert M.location(cell) == cell
    # the key gives the same street for the text read as written and for the text saved scrubbed before 2026-11-25
    assert M.location_key("1234 MAIN ST STE 5") == M.location_key("[house number removed] MAIN ST ") == "MAINST"
    rep = {"rows": [{"date": "2026-04-02", "time": "12:00", "ampm": "PM", "location": cell, "cause": "GREASE",
                     "volume": "50", "source": "M/L", "duration": "1", "mark": None, "water": None, "flags": None}],
           "notes": {}, "ampm": True, "period": ["2026-04-01", "2026-06-30"], "url": "https://example.org/q.pdf"}
    rec = M.to_records("2026Q2", rep)[0]
    assert rec["outfall_name"] == cell and rec["raw"]["location"] == cell
    assert "removed" not in rec["raw"]["place_note"]
    pages = json.loads((FIX / "tn_memphis_cd_quarterly_pages.json").read_text())
    ids = M.row_ids(M.parse_report(pages["q2_2026"])["rows"])
    assert ids[:3] == ["2026-04-02T1200PM:NCOOPERST", "2026-04-20T0300PM:BYREHOLLOWCV", "2026-04-27T0300PM:PATERD"]
    assert "2026-06-22T0940AM:STILESHEADWORKS" in ids


# ---------------------------------------------------------------- Knoxville KUB and Jefferson County (street keys)

def test_kub_ids_are_pinned_and_a_location_is_kept():
    from ingest import tn_kub_sso_log as K
    doc = json.loads((FIX / "tn_kub_sso_log.json").read_text())
    items = doc["customerSsoLog"]
    rows, _ = K.parse({"meta": {"start": 0, "total": len(items)}, "customerSsoLog": items})
    ids = [rid for rid, _ in K.keyed(rows)]
    for rid in ("2026-09-15T1421:SSEVENTEENTHSTWHITEAVE", "2026-10-07T1345:PINEGROVERD", "2005-01-05Tday:CHATHAMCIR"):
        assert rid in ids
    row = {**items[0], "location": SOURCE_TEXT}
    got, _ = K.parse({"meta": {"start": 0, "total": 1}, "customerSsoLog": [row]})
    assert got[0]["location"] == SOURCE_TEXT
    scrubbed = {**got[0], "location": "[house number removed] Main St, call Jane Doe [phone removed] [email removed]"}
    assert K.row_key(got[0]) == K.row_key(scrubbed)


def test_jefferson_county_ids_are_pinned_and_the_street_is_kept():
    from ingest import al_jefferson_county_soa as JC
    rows, _ = JC.parse_csv((FIX / "al_jefferson_county_soa.csv").read_text())
    ids = [rid for rid, _ in JC.keyed(rows)]
    for rid in ("2013-02-22T0859:25THSTS", "2013-03-29T0927:PARKBROOKCIR", "2022-06-08T0938:SHERBROOKEDR"):
        assert rid in ids
    r = JC.safe_row({**rows[0], "location": SOURCE_TEXT})
    assert r["location"] == SOURCE_TEXT
    assert JC.street_key(SOURCE_TEXT) == JC.street_key(
        "[house number removed] Main St, call Jane Doe [phone removed] [email removed]")


# ---------------------------------------------------------------- DC Water (the id hashes street names only)

def test_dc_water_ids_are_pinned():
    import test_ingest_dc_water_reports as DT
    from ingest import dc_water_sso as S
    rows, _ = S.parse(DT.SSO_CSV)
    assert sorted(S.row_id(r) for r in rows) == [
        "2023-05-08T11:54:00-5115433d", "2024-01-12T09:24:00-824eee44", "2024-01-12T09:24:00-b28bba01",
        "2024-04-03T13:30:00-9556990c", "2025-10-20T09:08:29.73-a094b842", "2026-01-20T00:44:24.607-05cea368"]


# ---------------------------------------------------------------- Baltimore (carried records lost two fields)

def test_baltimore_carried_records_keep_every_field_as_saved():
    from ingest import md_baltimore_sso as B
    prev = [{"event_id": "md-baltimore-sso:1", "outfall_name": SOURCE_TEXT, "lat": "39.3", "lon": "-76.6",
             "raw": {"OBJECTID": 1, "LOCATION": SOURCE_TEXT, "WAIVER_REASON": "Jane Doe asked, 555-123-4567",
                     "COMMENT_RELIEF_REQUEST_TYPE": "jdoe@example.com", "DURATION": "2 hrs"}}]
    out = B.carried(prev)[0]
    assert out["outfall_name"] == SOURCE_TEXT and out["raw"]["LOCATION"] == SOURCE_TEXT
    assert out["raw"]["WAIVER_REASON"] == "Jane Doe asked, 555-123-4567"
    assert out["raw"]["COMMENT_RELIEF_REQUEST_TYPE"] == "jdoe@example.com"
    assert out["raw"]["_address_match_sha256"] and out["lat"] == 39.3


# ---------------------------------------------------------------- Florida (a rounding note on an exact point)

def test_florida_citizen_point_is_exact_and_carries_no_rounding_note():
    import test_fl_dep_pnp as FT
    from ingest import fl_dep_pnp as P
    comp = FT._row(5, INCIDENT_NUMBER=202611401, OBJECTID=41, LATITUDE=27.951234, LONGITUDE=-82.456789,
                   INCIDENT_NAME="Manhole near " + SOURCE_TEXT,
                   INCIDENT_REPORT="Sewage from the manhole near " + SOURCE_TEXT + " runs into my yard.")
    recs, _ = P.build([comp], "2026-11-04T00:00:00Z", [], permits={})
    r = recs[0]
    assert (r["lat"], r["lon"]) == (27.951234, -82.456789) and "_coords_note" not in r["raw"]
    assert SOURCE_TEXT in r["raw"]["INCIDENT_REPORT"] and SOURCE_TEXT in r["raw"]["INCIDENT_NAME"]


# ---------------------------------------------------------------- Houston (notes that said a number was removed)

def test_houston_street_and_notes():
    import test_ingest_tx_houston_sso as HT
    from ingest import tx_houston_sso_monthly as H
    assert H.street_of(SOURCE_TEXT) == SOURCE_TEXT
    for r in H.to_records("2026-09", HT.rep("2026-09")):
        assert "removed" not in r["raw"]["place_note"] and r["source_record_id"] == r["raw"]["sso_id"]


# ---------------------------------------------------------------- review 2026-12-07 (Luna): order, versions, Delaware

def _tdec_row(address, day="10/01/2026"):
    return ('"Knoxville","Knox","Individual","TN0099909","Example Utilities Board","Example Utilities Board - Plant",'
            '"SSO, Wet Weather","25","' + day + '","","","' + address + '","Knoxville",""\r\n')


def test_tdec_repeats_keep_their_suffix_by_the_order_tdec_lists_them():
    # three spills on one street, permit, day and type, at three house numbers: the key collapses the numbers, so the
    # ids are the key, ~2 and ~3 in TDEC's order; each id stays with its own row (a swap would move a public URL)
    _, block = R.load_source("tn-tdec-events-report")
    head = (FIX / "tn_tdec_events.csv").read_bytes().splitlines(keepends=True)[0]
    addresses = ["100 Sample Ln", "250 Sample Ln", "7 Sample Ln"]
    rows = csv_json.parse(block, head + "".join(_tdec_row(a) for a in addresses).encode())
    got = {r["raw"]["row"]["event_address"]: r["source_record_id"]
           for r in R.build("tn-tdec-events-report", block, rows, FETCHED, (), None)[0]}
    key = "tn0099909-20261001-sso-wet-weather-house-number-removed-sample-ln"
    assert got == {"100 Sample Ln": key, "250 Sample Ln": key + "~2", "7 Sample Ln": key + "~3"}


def test_houston_months_read_by_an_older_parser_are_read_again():
    from ingest import tx_houston_sso_monthly as H
    links = H.report_links((FIX / "tx_houston_sso_index.html").read_text())
    old = sorted(links)[0]
    state = {"reports": {m: {"url": v["url"], "parser_version": H.PARSER_VERSION} for m, v in links.items()}}
    newest = set(sorted(m for m in links if m >= H.BACKFILL_FROM)[-H.NEWEST:])
    assert H.PARSER_VERSION >= 2
    assert old not in H.due(state, links, backfill=False) or old in newest
    state["reports"][old]["parser_version"] = 1                 # read before decision 57's text change
    assert old in H.due(state, links, backfill=False) or old < H.BACKFILL_FROM


def test_memphis_quarters_read_by_an_older_parser_are_read_again():
    from ingest import tn_memphis_cd_quarterly as M
    links = M.report_links((FIX / "tn_memphis_cd_index.html").read_text())
    state = {"reports": {q: {"url": v["url"], "parser_version": M.PARSER_VERSION} for q, v in links.items()}}
    assert M.PARSER_VERSION >= 3 and M.due(state, links, backfill=False) == []
    state["reports"]["2023Q1"]["parser_version"] = 2            # read while suite numbers were cut
    assert M.due(state, links, backfill=False) == ["2023Q1"]


def test_delaware_keeps_an_advisory_reason_and_type_as_dnrec_wrote_them():
    from ingest import de_dnrec_recwater as W
    rows = W.safe_rows([{"advisoryid": "9", "advreason": "Contact Jane Doe 302-555-0142", "advtype": "Odd notice",
                         "advcomment": SOURCE_TEXT}])
    assert rows[0]["advreason"] == "Contact Jane Doe 302-555-0142" and rows[0]["advtype"] == "Odd notice"
    assert rows[0]["advcomment"] == SOURCE_TEXT
    assert not hasattr(W, "UNLISTED_REASON") and not hasattr(W, "UNLISTED_TYPE")
