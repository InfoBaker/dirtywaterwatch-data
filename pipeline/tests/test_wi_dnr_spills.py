"""Wisconsin DNR's spill records of manure (ingest/wi_dnr_spills.py): farm waste releases from the BRRTS bulk file,
the activity pages and the open spill list. The files in fixtures/wi_dnr_spills/ are real reads of apps.dnr.wi.gov
(2026-12-21): bulk.zip holds the real rows (bytes as DNR wrote them, CRLF line breaks inside fields included) of 14 of
the file's manure activities in its five members read, with an actions.txt of one header line in place of the 195 MB
member; the activity pages, the open list's CSV and the bulk page are whole. E-mail addresses are replaced by dummy
ones (personNN@example.org) in every file. Run from pipeline/: python -m pytest tests/test_wi_dnr_spills.py -q
"""
from __future__ import annotations

import copy
import io
import json
import sys
import tracemalloc
import zipfile
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ia_dnr_focomp_spills as IA  # noqa: E402
from ingest import wi_dnr_spills as W  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "wi_dnr_spills"
AT = "2026-12-21T21:00:00Z"
PAGES = ("599127", "598621", "600327", "599457", "600198", "599831", "599982", "599813", "600046", "599060")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError(f"no network in tests: {a}")
    monkeypatch.setattr(W, "http_get", refuse)
    monkeypatch.setattr(W.requests, "post", refuse)
    monkeypatch.setattr(W.time, "sleep", lambda s: None)


def page(dsn: str) -> str:
    return (FIX / f"activity-{dsn}.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def bulk():
    return W.read_bulk(FIX / "bulk.zip")


def state_of(bulk, pages=PAGES) -> dict:
    acts, stats = bulk
    st: dict = {}
    W.fold_bulk(st, copy.deepcopy(acts), stats, {"update_date": "12/1/2026 8:40:18 AM"}, AT)
    for d in pages:
        st["activities"][d].update(page=W.parse_detail(page(d)), page_read_at=AT)
    return st


def rec(bulk, dsn, with_page=True) -> dict:
    st = state_of(bulk, PAGES if with_page else ())
    return W.brrts_record(dsn, st["activities"][dsn], AT)


# ---------------------------------------------------------------- the bulk file

def test_the_bulk_file_keeps_the_manure_activities_and_joins_lines_broken_inside_a_field(bulk):
    acts, stats = bulk
    assert set(acts) == {"599127", "598621", "600327", "599751", "599457", "600198", "599831", "599982", "599813",
                         "600046", "559642", "596372", "600324", "599060"}
    # a spill_comment with CRLF line breaks is one field of one record, its stray quote marks kept as text
    c = acts["599457"]["spill"]["spill_comment"]
    assert c.startswith('" 4/11/26 - MANURE SPILL') and "\r\n\r\n4/13/26 DNR ON-SITE IDENTIFIED" in c and c.endswith('"')
    assert acts["599457"]["spill"]["dnr_investigator"] == "" and "_shape" not in acts["599457"]["spill"]
    assert stats["spilldetails.txt"]["joined_lines"] > 50
    # no spilldetails row: the six of 2026 (two kept here) and an older one
    assert acts["600327"]["spill"] is None and acts["600324"]["spill"] is None and acts["596372"]["spill"] is None


def test_a_record_with_a_tab_inside_a_free_text_field_keeps_that_span_unsplit(bulk):
    s = bulk[0]["559642"]["spill"]
    assert s["_shape"] == "long" and "\t" in s["_unsplit"]
    assert s["incident_time"] and s["detail_seq_no"] == "559642" and s["spill_comment"] == ""
    assert bulk[1]["spilldetails.txt"]["long"] == 1


def test_short_rows_and_stray_quotes_are_read_as_written():
    head = "\t".join(W.MEMBER_FIELDS["impacts.txt"])
    body = (head + "\r\n1\t07\tSurface Water Contamination\t\"CREEK\r\n2\t05\tSoil Contamination\r\n3\t07\tSurface Water Contamination\t"
            "A \"QUOTED\" WORD\tN\r\n").encode("cp1252")
    rows = list(W.member_records(io.BytesIO(body), "impacts.txt"))
    # a line that starts like a record starts one; the lines after it continue it
    assert [r["detail_seq_no"] for r in rows] == ["1", "2", "3"]
    assert rows[0]["impact_comment"] == '"CREEK' and rows[0]["potential_flag"] == "" and rows[0]["_shape"] == "short"
    assert rows[1]["impact_desc"] == "Soil Contamination" and rows[1]["potential_flag"] == "" and \
        rows[1]["_shape"] == "short"
    assert rows[2]["impact_comment"] == 'A "QUOTED" WORD' and rows[2]["potential_flag"] == "N"


def test_windows_1252_bytes_are_decoded_and_an_undefined_byte_keeps_the_line():
    assert W._decode(b"SANDER\x92S CREEK") == "SANDER’S CREEK"
    assert W._decode(b"A\x81B") == "A\x81B"


def test_a_changed_header_or_a_missing_member_is_a_failed_read(tmp_path):
    bad = "\t".join(W.MEMBER_FIELDS["impacts.txt"][:-1]).encode() + b"\r\n"
    with pytest.raises(ValueError):
        list(W.member_records(io.BytesIO(bad), "impacts.txt"))
    with pytest.raises(ValueError):
        W.read_bulk(b"not a zip")


def test_history_from_2000_and_what_is_left_out_is_counted(bulk):
    st = state_of(bulk, ())
    assert "596372" not in st["activities"]            # occurred 1998-11-01
    assert st["bulk"]["left_out"] == {"before": "2000-01-01", "by_year": {"1998": 1}, "count": 1}


def test_a_short_file_is_a_failed_read_and_an_activity_the_file_drops_keeps_its_record(bulk):
    st = state_of(bulk, ())
    acts, stats = bulk
    with pytest.raises(ValueError):
        W.fold_bulk(st, {k: acts[k] for k in ("599127",)}, stats, {"update_date": "3/1/2027 8:00:00 AM"}, AT)
    fewer = {k: v for k, v in acts.items() if k != "599813"}
    W.fold_bulk(st, copy.deepcopy(fewer), stats, {"update_date": "3/1/2027 8:00:00 AM"}, "2027-03-02T12:00:00Z")
    r = st["activities"]["599813"]
    assert r["left_file_at"] == "2027-03-02T12:00:00Z" and r["file"]
    assert W.brrts_record("599813", r, AT)["raw"]["_not_in_file_since"] == "2027-03-02T12:00:00Z"


def test_the_bulk_page_gives_the_update_date():
    assert W.bulk_update_date((FIX / "bulk-page.html").read_text(encoding="utf-8")) == \
        {"update_date": "12/1/2026 8:40:18 AM", "size_mb": "34.7"}
    with pytest.raises(ValueError):
        W.bulk_update_date("<html><table></table></html>")


# ---------------------------------------------------------------- the activity page

def test_every_page_is_whole_and_parses():
    for d in PAGES:
        text = page(d)
        assert text.rstrip().endswith("</html>") and len(text) > 30_000
        f = W.parse_detail(text)
        assert f["dsn"] == d and f["serts_id"] and f["substances"] and f["lat"]


def test_a_page_that_lacks_a_control_is_a_failed_read():
    text = page("599127").replace('name="SpillDetail.SpillOccurredDateTime"', 'name="Other"')
    with pytest.raises(ValueError):
        W.parse_detail(text)
    with pytest.raises(ValueError):
        W.parse_detail("<html>Service unavailable</html>")


# ---------------------------------------------------------------- the records: water reached

def test_an_actual_surface_water_impact_is_yes_with_the_water_its_comment_names(bulk):
    r = rec(bulk, "599127")
    f = r["farm"]
    assert f["water_reached"] == "yes" and r["raw"]["water_rule"] == "impact code, actual"
    assert f["water_reached_words"].startswith("Impact: Surface Water Contamination; impact comment: LITTLE WOLF RIVER")
    assert r["waterbody_text"] == "LITTLE WOLF RIVER" and r["raw"]["reached_water"] is True
    # an actual impact whose comment names no water ("UNNAMED CREEK"): yes, the narrative's words quoted
    u = rec(bulk, "599060")
    assert u["farm"]["water_reached"] == "yes" and u["waterbody_text"] is None
    assert "DISCHARGED INTO AN UNNAMED STREAM" in u["farm"]["water_reached_words"]


def test_a_potential_surface_water_impact_is_not_stated_and_keeps_the_code(bulk):
    r = rec(bulk, "598621")
    assert r["farm"]["water_reached"] == "not stated" and r["raw"]["water_rule"] == "impact code, potential"
    assert r["raw"]["_water_words"].startswith("Impact: Surface Water Contamination, marked potential")
    assert r["waterbody_text"] == "RIO CREEK" and "reached_water" not in r["raw"]
    assert "water_reached_words" not in r["farm"]


def test_a_denial_in_capitals_is_no_with_the_words_as_written(bulk):
    r = rec(bulk, "600198")
    assert r["farm"]["water_reached"] == "no" and r["raw"]["water_rule"] == "narrative"
    assert "THERE WAS NO SURFACE WATER IMPACTED" in r["farm"]["water_reached_words"]
    assert r["raw"]["_no_water_reason"].startswith('the report says: "') and r["raw"]["reached_water"] is False
    # from the file alone: "THE MANURE HAD NOT IMPACTED SANDER’S CREEK" (Windows-1252 apostrophe)
    s = rec(bulk, "599751", with_page=False)
    assert s["farm"]["water_reached"] == "no" and "SANDER’S CREEK" in s["farm"]["water_reached_words"]
    assert s["waterbody_text"] is None


def test_no_impacts_to_waterways_is_a_plain_denial(bulk):
    # 600327: "NO IMPACTS TO WATERWAYS AS EVERYTHING WAS CONTAINED ON THE ROAD" is no by the shared rules (rule 2), in
    # capitals and in mixed case alike, those words quoted
    r = rec(bulk, "600327")
    assert r["farm"]["water_reached"] == "no" and r["raw"]["water_rule"] == "narrative"
    assert "NO IMPACTS TO WATERWAYS AS EVERYTHING WAS CONTAINED ON THE ROAD" in r["farm"]["water_reached_words"]
    assert r["raw"]["_no_water_reason"].startswith('the report says: "') and r["raw"]["reached_water"] is False
    assert IA.water_reached([], ["No impacts to waterways as everything was contained on the road."])["answer"] == "no"
    # a qualifier of knowledge or expectation is no denial
    for t in ("NO KNOWN IMPACTS TO WATERWAYS", "NO IMPACTS TO WATERWAYS EXPECTED AT THIS TIME"):
        w = W.water_answer({"file": {"activity": {}, "spill": {"spill_comment": t}, "impacts": [], "substances": []}})
        assert w["answer"] == "not stated", t


def test_a_narrative_that_names_a_creek_is_yes_and_states_a_fish_kill(bulk):
    r = rec(bulk, "599457")
    f = r["farm"]
    assert f["water_reached"] == "yes" and r["waterbody_text"] == "WHITE CREEK"
    assert r["raw"]["water_rule"] == "type of location"            # the coded Type of Location, then the narrative
    assert "AND INTO WHITE CREEK (WBIC 1691700)" in f["water_reached_words"]
    assert f["fish_kill"] is True
    assert "fish_kill" not in rec(bulk, "600198")["farm"]


def test_the_capitals_copy_names_waters_and_the_answer_quotes_the_source():
    n = W.normalise_caps("MANURE HAD FLOWED INTO WHITE CREEK (WBIC 1691700) WHICH IS A TRIBUTARY OF DOUGLAS CREEK")
    assert n == "manure had flowed into White Creek (wbic 1691700) which is a tributary of Douglas Creek"
    assert W.normalise_caps("RAN DOWN TO THE CREEK") == "ran down to the creek"
    assert W.normalise_caps("SURFACE WATER- EAST RIVER") == "surface water- East River"
    assert W.normalise_caps("A UT TO MUD CREEK") == "a UT to Mud Creek"
    assert W.normalise_caps("Manure entered Bear Creek") == "Manure entered Bear Creek"       # mixed case as it is
    for t in ("MANURE ENTERED BEAR CREEK", "SPILLED INTO THE RETENTION POND"):
        assert len(W.normalise_caps(t)) == len(t)
    r = {"file": {"activity": {}, "spill": {"spill_comment": "MANURE ENTERED BEAR CREEK. NO OTHER WATERS IMPACTED."},
                  "impacts": [], "substances": []}}
    w = W.water_answer(r)
    assert w["answer"] == "yes" and w["waterbody_text"] == "BEAR CREEK" and w["words"] == "MANURE ENTERED BEAR CREEK"


def _text(t: str, **spill) -> dict:
    return {"file": {"activity": {}, "spill": {"spill_comment": t, **spill}, "impacts": [], "substances": []}}


def test_the_capitals_copy_knows_every_kind_of_named_water_and_any_horizontal_space():
    # the shared rules' kinds (Run, Branch, Fork ...), never a second list
    assert W.normalise_caps("MANURE ENTERED BEAR RUN") == "manure entered Bear Run"
    w = W.water_answer(_text("MANURE DID NOT REACH MUD CREEK. MANURE ENTERED BEAR RUN."))
    assert (w["answer"], w["waterbody_text"], w["words"]) == ("yes", "BEAR RUN", "MANURE ENTERED BEAR RUN")
    assert W.water_answer(_text("MANURE FLOWED INTO TURKEY FORK"))["waterbody_text"] == "TURKEY FORK"
    # a tab between the words of a name, or before it, hides nothing
    assert W.normalise_caps("MANURE ENTERED BEAR\tCREEK") == "manure entered Bear\tCreek"
    for t in ("MANURE ENTERED\tBEAR CREEK", "MANURE ENTERED BEAR\tCREEK"):
        assert W.water_answer(_text(t))["answer"] == "yes", t
    # counter-examples: a verb "run" after a stop word names no water
    assert W.normalise_caps("THE PUMP WOULD RUN ALL NIGHT") == "the pump would run all night"
    assert W.water_answer(_text("THE PUMP WOULD RUN ALL NIGHT. NO SURFACE WATER IMPACTED."))["answer"] == "no"


SURFACE = "Surface Water (Lake/Harbor/Marina/River/Stream/Pond/Wetlnd)"


def test_the_type_of_location_surface_water_is_yes_as_iowas_medium(bulk):
    w = W.water_answer(_text("MANURE SPILLED ON THE ROAD", spill_source_desc=SURFACE))
    assert w["answer"] == "yes" and w["rule"] == "type of location"
    assert w["words"] == f"Type of Location: {SURFACE}"
    # a denial of a named water leaves the code standing; a plain denial of water in general is not stated, never no
    assert W.water_answer(_text("MANURE DID NOT REACH MUD CREEK", spill_source_desc=SURFACE))["answer"] == "yes"
    d = W.water_answer(_text("NO SURFACE WATER IMPACTED", spill_source_desc=SURFACE))
    assert d["answer"] == "not stated" and d["hedged_words"] == f"Type of Location: {SURFACE}. NO SURFACE WATER IMPACTED"
    # the page's Type of Location (in capitals) when the file has no spilldetails row
    p = W.water_answer({"file": {"activity": {}, "spill": None, "impacts": [], "substances": []},
                        "page": {"location_type": SURFACE.upper(), "incident": "MANURE SPILLED"}})
    assert p["answer"] == "yes" and p["words"] == f"Type of Location: {SURFACE.upper()}"
    # 599457: the code and the narrative's entry, both quoted, the creek named
    r = rec(bulk, "599457")
    assert r["farm"]["water_reached"] == "yes" and r["raw"]["water_rule"] == "type of location"
    assert r["farm"]["water_reached_words"].startswith(f"Type of Location: {SURFACE}. 4/13/26 DNR ON-SITE")
    assert r["waterbody_text"] == "WHITE CREEK"
    # an actual impact row still comes first (599060)
    assert rec(bulk, "599060")["raw"]["water_rule"] == "impact code, actual"
    # another location is no evidence
    assert W.water_answer(_text("MANURE SPILLED", spill_source_desc="Farmstead/Farm Field/Open Rural Upland"))[
        "answer"] == "not stated"


def test_the_iowa_rules_answer_the_same_on_a_mixed_case_text():
    for t in ("Manure entered Bear Creek.", "No waterways were impacted.", "It appears manure reached Bear Creek.",
              "Manure entered the road ditch which drains into Bear Creek."):
        r = {"file": {"activity": {}, "spill": {"spill_comment": t}, "impacts": [], "substances": []}}
        w, ia = W.water_answer(r), IA.water_reached([], [t])
        assert (w["answer"], w["waterbody_text"]) == (ia["answer"], ia["waterbody_text"])


def test_a_drain_entered_is_quoted_from_the_source(bulk):
    r = {"file": {"activity": {}, "spill": {"spill_comment": "MANURE PONDED & FLOWED INTO DRAIN TILE"},
                  "impacts": [], "substances": []}}
    assert W.water_answer(r)["drain_words"] == "MANURE PONDED & FLOWED INTO DRAIN TILE"


# ---------------------------------------------------------------- the records: the rest

def test_times_from_the_page_and_from_the_file(bulk):
    r = rec(bulk, "600046")
    assert r["started_at"] == "2026-08-11T10:00:00-05:00" and r["time_precision"] == "minute"
    assert r["reported_at"] == "2026-08-11T10:36:00-05:00" and r["ended_at"] is None
    assert r["raw"]["fields_from"]["started_at"] == "page" and r["raw"]["case_closed"]
    f = rec(bulk, "600046", with_page=False)              # the file writes the date at midnight: a day
    assert f["started_at"] == "2026-08-11T00:00:00-05:00" and f["time_precision"] == "day"
    assert f["raw"]["fields_from"]["started_at"] == "file"
    assert (r["raw"]["started_basis"], f["raw"]["started_basis"]) == ("occurred", "occurred")


def test_an_activity_with_no_spilldetails_row(bulk):
    # from the file alone: no start, the day DNR was notified as the report time, at day precision
    r = rec(bulk, "600324", with_page=False)
    assert r["started_at"] is None and r["reported_at"] == "2026-11-19T00:00:00-06:00" and r["time_precision"] == "day"
    assert r["raw"]["reported_basis"].startswith("the day DNR was notified")
    assert r["raw"]["serts_id"] == "20261119WC17-1" and r["raw"]["serts_id_basis"].startswith("the activity comment")
    # with its page: the page's times, descriptions and SERTS ID
    p = rec(bulk, "600327")
    assert p["started_at"] == "2026-11-18T17:00:00-06:00" and p["reported_at"] == "2026-11-18T18:54:00-06:00"
    assert p["raw"]["serts_id"] == "20261118NE31-1" and p["raw"]["serts_id_basis"] == "the activity page's SERTS Spill ID"
    assert p["farm"]["cause_as_written"].startswith("OPERATOR ERROR. PTO WAS FORGOT")
    assert p["farm"]["facility_as_written"] == "BAUDHUINS GRANDVIEW DAIRY LLC SPILL"
    assert p["farm"]["animal"] == "cattle" and p["farm"]["animal_basis"].startswith("the activity's name:")


def test_two_substances_one_record_with_both_listed(bulk):
    r = rec(bulk, "599831")
    assert r["material"] == "Manure; Dairy Products" and r["farm"]["material_as_written"] == "Manure"
    assert r["farm"]["quantity_as_written"] == "5 Gal" and r["volume_gal"] == 5.0


def test_a_ton_or_a_pound_quantity_is_written_and_never_gallons(bulk):
    t = rec(bulk, "599982")
    assert t["farm"]["quantity_as_written"] == "25 Ton" and t["volume_text"] == "25 tons" and t["volume_gal"] is None
    lb = rec(bulk, "599813")
    assert lb["farm"]["quantity_as_written"] == "300 lb" and lb["volume_text"] == "300 pounds" and lb["volume_gal"] is None


def test_point_parties_and_the_block(bulk):
    r = rec(bulk, "599127")
    assert r["lat"] == 44.651738099 and r["lon"] < -88 and r["coord_source"] == "source"
    assert r["raw"]["county"] and r["raw"]["state"] == "WI" and r["raw"]["parties"]
    assert r["farm"]["record_kind"] == "agency_record" and r["status"] == "unknown"
    assert r["source_url"] == "https://apps.dnr.wi.gov/rrbotw/botw-activity-detail?dsn=599127"
    assert r["event_id"] == "wi-dnr-brrts-manure-spills:599127"


# ---------------------------------------------------------------- the open list

def open_rows():
    return W.manure_rows(W.parse_open((FIX / "open-spills.csv").read_text(encoding="utf-8")))


def test_the_open_list_keeps_the_rows_that_name_manure():
    rows = W.parse_open((FIX / "open-spills.csv").read_text(encoding="utf-8"))
    assert len(rows) == 278 and len(open_rows()) == 17
    assert any(r["SERTS ID"].endswith("+") for r in rows)              # "20261005NE24-2+" as DNR writes it
    with pytest.raises(ValueError):
        W.parse_open("SERTS ID,Date\n1,2\n")


def test_an_open_row_is_a_record_with_no_point_no_water_and_its_county():
    st: dict = {}
    W.fold_open(st, open_rows(), AT)
    r = W.open_record("20260507NO03-1", st["open"]["20260507NO03-1"], AT, None)
    assert r["event_id"] == "wi-dnr-open-spills-manure:20260507NO03-1" and r["status"] == "unknown"
    assert r["started_at"] == "2026-05-07T00:00:00-05:00" and r["time_precision"] == "day" and r["reported_at"] is None
    assert r["lat"] is None and r["waterbody_text"] is None and r["volume_gal"] is None
    assert r["raw"]["started_basis"] == "incident"                       # the open list's Incident Date
    assert r["raw"]["county"] == "Barron County" and r["raw"]["municipality"] == "MAPLE GROVE, TOWNSHIP OF"
    assert r["farm"] == {"record_kind": "agency_record", "material_as_written": "Manure", "animal": "not stated",
                         "water_reached": "not stated", "cause_as_written": "Equipment Failure"}


def test_an_open_row_with_an_unknown_date_has_no_time():
    st: dict = {}
    W.fold_open(st, open_rows(), AT)
    r = W.open_record("20261113WC42-1", st["open"]["20261113WC42-1"], AT, None)
    assert r["started_at"] is None and r["reported_at"] is None and r["time_precision"] is None
    assert r["raw"]["incident_date_as_written"] == "UNKNOWN" and "UNKNOWN" in r["raw"]["date_note"]


def test_a_row_that_leaves_the_list_keeps_its_record():
    st: dict = {}
    W.fold_open(st, open_rows(), AT)
    W.fold_open(st, [r for r in open_rows() if r["SERTS ID"] != "20260507NO03-1"], "2026-12-22T21:00:00Z")
    r = st["open"]["20260507NO03-1"]
    assert r["off_list_since"] == "2026-12-22T21:00:00Z" and r["last_listed_at"] == AT
    rec_ = W.open_record("20260507NO03-1", r, AT, None)
    assert rec_["raw"]["_off_list_since"] and rec_["raw"]["_last_seen_in_source"] == AT and rec_["ended_at"] is None


def test_an_open_row_later_matched_by_serts_id_is_the_closed_records_duplicate(bulk):
    st = state_of(bulk)
    W.fold_open(st, open_rows(), AT)
    # a later bulk file carries the open incident 20261116SC28-1 as a closed activity (its SERTS ID in the activity
    # comment, as DNR's file writes it)
    a = st["activities"]["599813"]
    a["file"]["activity"]["activity_comment"] = "*** AUTO-POPULATED FROM SERTS ID: 20261116SC28-1 ***"
    a.pop("page")
    brrts, opens, counts = W.records(st, AT)
    by = {r["source_record_id"]: r for r in opens}
    assert by["20261116SC28-1"]["duplicate_of"] == "wi-dnr-brrts-manure-spills:599813" and counts["tied"] == 1
    assert by["20261116SC28-1"]["raw"]["duplicate_basis"]
    # a row that only shares a county and a date with a closed activity is not tied
    assert sum(1 for r in opens if r["duplicate_of"]) == 1


def test_the_two_sources_ids_never_meet(bulk):
    st = state_of(bulk)
    W.fold_open(st, open_rows(), AT)
    brrts, opens, _ = W.records(st, AT)
    assert {r["source_id"] for r in brrts} == {"wi-dnr-brrts-manure-spills"}
    assert {r["source_id"] for r in opens} == {"wi-dnr-open-spills-manure"}
    assert not {r["event_id"] for r in brrts} & {r["event_id"] for r in opens}
    assert len({r["event_id"] for r in brrts + opens}) == len(brrts) + len(opens)


# ---------------------------------------------------------------- the budget, the order and the run

def test_the_page_queue_newest_first_within_the_budget(bulk):
    st = state_of(bulk, ())
    q = W.pages_to_read(st, AT, 30)
    # the spills of the last 400 days, those with no spilldetails row and 559642 (2012), whose row's fields cannot be
    # told apart (a tab inside a free-text field): queued, last (the oldest)
    assert q[:3] == ["600324", "600327", "600198"] and q[-1] == "559642" and len(q) == 13
    assert W.pages_to_read(st, AT, 5) == q[:5]
    st["activities"]["600324"]["page_read_at"] = AT
    assert "600324" not in W.pages_to_read(st, AT, 30)


def test_a_failed_page_keeps_the_record_and_waits_before_it_is_tried_again(bulk, tmp_path, monkeypatch):
    st = state_of(bulk, ())
    sp = tmp_path / "state.json"
    sp.write_text(json.dumps(st))
    calls = []

    def fake_get(url, counter):
        counter.take()
        calls.append(url)
        if url.endswith("dsn=600324"):
            raise requests.ConnectionError("refused")
        dsn = url.rsplit("=", 1)[1]
        return page(dsn) if (FIX / f"activity-{dsn}.html").exists() else "<html>Service unavailable</html>"
    monkeypatch.setattr(W, "get_text", fake_get)
    monkeypatch.setattr(W, "post_open", lambda counter, session=None: (counter.take(),
                        (FIX / "open-spills.csv").read_text(encoding="utf-8"))[1])
    st["bulk"]["checked_at"] = AT
    sp.write_text(json.dumps(st))
    out_b, out_o = tmp_path / "b.json", tmp_path / "o.json"
    args = ["--at", AT, "--state", str(sp), "--out-brrts", str(out_b), "--out-open", str(out_o),
            "--raw-dir", str(tmp_path / "raw")]
    assert W.main(args) == 0
    saved = json.loads(sp.read_text())
    r = saved["activities"]["600324"]
    assert r["failures"] == 1 and "page" not in r and r["file"]
    b = json.loads(out_b.read_text())
    assert b["ok"] is False and any(x["source_record_id"] == "600324" for x in b["records"])
    # 600324 refused, 599751 and 559642 (no page saved here) answer no activity page: three failed reads
    assert b["meta"]["pages_read"] == 10 and b["meta"]["pages_failed"] == 3
    # 13 pages and the open list: 14 requests, the bulk page not due
    assert b["meta"]["requests"] == 14 and len(calls) == 13
    o = json.loads(out_o.read_text())
    assert o["ok"] is True and o["count"] == 17
    # the next hour: the failed page waits (1 hour after one failure), the read ones are not read again
    calls.clear()
    W.main(["--at", "2026-12-21T21:30:00Z"] + args[2:])
    assert not any(u.endswith("dsn=600324") for u in calls)
    assert all(not u.endswith(f"dsn={d}") for d in PAGES for u in calls)


def test_the_bulk_file_is_downloaded_only_when_its_update_date_changes(tmp_path, monkeypatch):
    zip_bytes = (FIX / "bulk.zip").read_bytes()
    bulk_page = (FIX / "bulk-page.html").read_text(encoding="utf-8")
    seen = []

    def fake_get(url, counter):
        counter.take()
        seen.append("page" if url == W.BULK_PAGE else "detail")
        if url == W.BULK_PAGE:
            return bulk_page
        return page(url.rsplit("=", 1)[1]) if (FIX / f"activity-{url.rsplit('=', 1)[1]}.html").exists() else "x"

    def fake_bulk(counter):
        counter.take()
        seen.append("zip")
        return zip_bytes
    monkeypatch.setattr(W, "get_text", fake_get)
    monkeypatch.setattr(W, "get_bulk", fake_bulk)
    monkeypatch.setattr(W, "post_open", lambda counter, session=None: (counter.take(), "SERTS ID,Incident Date,County,"
                        "Municipality,Substance(s),Cause,Spill Coordinator\n")[1])
    monkeypatch.setattr(W, "PAGE_BUDGET", 0)
    sp = tmp_path / "s.json"
    args = ["--state", str(sp), "--out-brrts", str(tmp_path / "b.json"), "--out-open", str(tmp_path / "o.json"),
            "--raw-dir", str(tmp_path / "raw")]
    W.main(["--at", AT] + args)
    assert seen == ["page", "zip"]
    b = json.loads((tmp_path / "b.json").read_text())
    assert b["meta"]["requests"] == 3 and b["count"] == 13      # the page, the ZIP and the list
    seen.clear()
    W.main(["--at", "2026-12-22T05:00:00Z"] + args)             # 8 hours on: the page is not due
    assert seen == []
    seen.clear()
    W.main(["--at", "2026-12-22T18:00:00Z"] + args)             # a day on, the same Update Date: no download
    assert seen == ["page"]
    seen.clear()
    bulk_page = bulk_page.replace("12/1/2026 8:40:18 AM", "3/1/2027 8:40:18 AM")
    W.main(["--at", "2026-12-24T18:00:00Z"] + args)             # a new file
    assert seen == ["page", "zip"]
    assert json.loads(sp.read_text())["bulk"]["update_date"] == "3/1/2027 8:40:18 AM"


def test_an_offline_run_on_the_saved_files_makes_no_request(tmp_path):
    args = ["--at", AT, "--state", str(tmp_path / "s.json"), "--out-brrts", str(tmp_path / "b.json"),
            "--out-open", str(tmp_path / "o.json"), "--bulk-file", str(FIX / "bulk.zip"),
            "--bulk-page", str(FIX / "bulk-page.html"), "--open-file", str(FIX / "open-spills.csv")]
    for d in PAGES:
        args += ["--detail-file", f"{d}={FIX / f'activity-{d}.html'}"]
    assert W.main(args) == 0
    b, o = json.loads((tmp_path / "b.json").read_text()), json.loads((tmp_path / "o.json").read_text())
    assert b["ok"] is True and b["count"] == 13 and b["meta"]["requests"] == 0 and b["meta"]["pages_read"] == 10
    assert o["ok"] is True and o["count"] == 17
    assert all(r["event_type"] == "farm_release" and r["farm"]["record_kind"] == "agency_record"
               for r in b["records"] + o["records"])


def test_the_reader_runs_in_the_ingest_step_list():
    root = Path(__file__).resolve().parents[2]
    assert "wi_dnr_spills (DNR's spill records of manure" in (root / "Makefile").read_text()
    for sid in (W.SOURCE_BRRTS, W.SOURCE_OPEN):
        y = (root / "data" / "sources" / f"{sid}.yaml").read_text()
        assert f'id: "{sid}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["WI"]' in y


# ---------------------------------------------------------------- reading safely

def rezip(edits: dict) -> bytes:
    """The fixture ZIP with members replaced (name -> bytes, or a function of the member's bytes)."""
    out = io.BytesIO()
    with zipfile.ZipFile(FIX / "bulk.zip") as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for i in src.infolist():
            data = src.read(i.filename)
            e = edits.get(i.filename.rsplit("/", 1)[-1])
            dst.writestr(i.filename, e(data) if callable(e) else data if e is None else e)
    return out.getvalue()


def header_only(data: bytes) -> bytes:
    return data.split(b"\r\n", 1)[0] + b"\r\n"


def test_a_page_without_a_narrative_control_is_a_failed_read_and_the_file_text_stays(bulk):
    # a page whose description of the cause is missing from the form
    for name in ("SpillDetail.CauseComment", "SpillDetail.CleanupComment"):
        with pytest.raises(ValueError):
            W.parse_detail(page("599127").replace(f'name="{name}"', 'name="Other"'))
    # a page read whose description of the cause is empty never discards the file's
    st = state_of(bulk, ())
    a = st["activities"]["599457"]
    a["file"]["spill"]["spill_cause"] = "MANURE ENTERED BEAR CREEK"
    p = W.parse_detail(page("599457"))
    p["cause_comment"] = ""
    a.update(page=p, page_read_at=AT)
    texts = dict(W.narratives(a))
    assert texts["the description of the cause"] == "MANURE ENTERED BEAR CREEK"


def test_a_header_only_or_short_member_never_replaces_the_saved_fields(bulk):
    st = state_of(bulk, ())
    before = copy.deepcopy(st)
    for edits in ({"spilldetails.txt": header_only}, {"impacts.txt": header_only}, {"who.txt": header_only},
                  {"facility-activity.txt": header_only}):
        acts, stats = W.read_bulk(rezip(edits))
        with pytest.raises(ValueError):
            W.fold_bulk(st, acts, stats, {"update_date": "3/1/2027 8:00:00 AM"}, AT)
        assert st == before, edits
    # a member far short of the last good read's count (here: spilldetails with 3 of its records)
    def three(data: bytes) -> bytes:
        acts_ = W.member_records(io.BytesIO(data), "spilldetails.txt")
        keep = {r["detail_seq_no"] for r in list(acts_)[:3]}
        return b"\r\n".join([data.split(b"\r\n", 1)[0]] + [
            ln for ln in data.split(b"\r\n")[1:] if ln.split(b"\t", 1)[0].decode("latin-1") in keep] + [b""])
    acts, stats = W.read_bulk(rezip({"spilldetails.txt": three}))
    with pytest.raises(ValueError, match="spilldetails"):
        W.fold_bulk(st, acts, stats, {"update_date": "3/1/2027 8:00:00 AM"}, AT)
    assert st == before


def test_a_refused_bulk_file_keeps_the_state_and_records_the_reason_in_meta(bulk, tmp_path, monkeypatch):
    st = state_of(bulk, ())
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(st))
    bad = rezip({"spilldetails.txt": header_only})
    monkeypatch.setattr(W, "get_text", lambda url, counter: (counter.take(), (FIX / "bulk-page.html").read_text(
        encoding="utf-8").replace("12/1/2026 8:40:18 AM", "3/1/2027 8:40:18 AM"))[1])
    monkeypatch.setattr(W, "get_bulk", lambda counter: (counter.take(), bad)[1])
    monkeypatch.setattr(W, "post_open", lambda counter, session=None: (counter.take(), (FIX / "open-spills.csv")
                        .read_text(encoding="utf-8"))[1])
    monkeypatch.setattr(W, "PAGE_BUDGET", 0)
    out = tmp_path / "b.json"
    W.main(["--at", AT, "--state", str(sp), "--out-brrts", str(out), "--out-open", str(tmp_path / "o.json"),
            "--raw-dir", str(tmp_path / "raw")])
    saved = json.loads(sp.read_text())
    assert saved["activities"]["599457"]["file"]["spill"] == st["activities"]["599457"]["file"]["spill"]
    assert saved["bulk"]["update_date"] == "12/1/2026 8:40:18 AM"
    m = json.loads(out.read_text())["meta"]
    assert "spilldetails.txt holds no records" in m["bulk"]["last_failure"]["reason"]
    assert any("spilldetails.txt" in e for e in m["errors"])


def test_a_record_whose_free_text_cannot_be_told_apart_is_queued_and_kept(bulk):
    # an old row with a tab inside its narrative
    head = "\t".join(W.MEMBER_FIELDS["spilldetails.txt"])
    body = (head + "\r\n7\t1\t4/1/2010 00:00:00\t4/1/2010 00:00:00\t\t\t\t\t\tSPILL\t\t\t\t\t\tMANURE ENTERED\tBEAR CREEK"
            "\t\tPERSON\r\n").encode("cp1252")
    r = list(W.member_records(io.BytesIO(body), "spilldetails.txt"))[0]
    assert r["_shape"] == "long" and "MANURE ENTERED\tBEAR CREEK" in r["_unsplit"]
    st = state_of(bulk, ())
    a = st["activities"]["559642"]                     # the fixture's own such row (2012)
    assert a["file"]["spill"]["_shape"] == "long"
    assert "559642" in W.pages_to_read(st, AT, 30)
    rec_ = W.brrts_record("559642", a, AT)
    assert rec_["raw"]["spill"]["_unsplit"] and rec_["raw"]["spill"]["_shape"] == "long"   # kept in raw
    # within the budget, never beyond it
    assert len(W.pages_to_read(st, AT, 2)) == 2


def test_the_open_list_is_parsed_strictly():
    head = ",".join(W.OPEN_HEAD) + "\r\n"
    good = head + '20261005NE24-2+,10/5/2026,Kewaunee,"LUXEMBURG, TOWN OF",Manure,Equipment Failure,person01@example.org\r\n'
    assert len(W.parse_open(good)) == 1
    # an export that ends inside a quoted field: rejected before any saved row is touched
    cut = head + '20261005NE24-2+,10/5/2026,Kewaunee,"LUXEMBURG, TOWN OF",Manure,Equipment Failure,"person01@exam'
    with pytest.raises(ValueError):
        W.parse_open(cut)
    with pytest.raises(ValueError):
        W.parse_open(good.split("\r\n", 1)[1])          # no header
    with pytest.raises(ValueError):
        W.parse_open(head + '1,"a"b,c,d,e,f,g\r\n')       # a quote out of place


def test_a_cut_open_list_leaves_the_saved_rows(tmp_path, monkeypatch):
    st: dict = {}
    W.fold_open(st, open_rows(), AT)
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(st))
    text = (FIX / "open-spills.csv").read_text(encoding="utf-8")
    cut = text[:text.index("@example.org") - 3]
    monkeypatch.setattr(W, "post_open", lambda counter, session=None: (counter.take(), cut)[1])
    monkeypatch.setattr(W, "get_text", lambda url, counter: (_ for _ in ()).throw(requests.ConnectionError("x")))
    W.main(["--at", "2026-12-22T21:00:00Z", "--state", str(sp), "--out-brrts", str(tmp_path / "b.json"),
            "--out-open", str(tmp_path / "o.json"), "--raw-dir", str(tmp_path / "raw")])
    assert json.loads(sp.read_text())["open"] == st["open"]
    assert json.loads((tmp_path / "o.json").read_text())["ok"] is False


class FakeAnswer:
    def __init__(self, pieces, length=None):
        self.headers = {"Content-Length": str(length)} if length is not None else {}
        self.pieces, self.read, self.closed = pieces, 0, False

    def iter_content(self, size):
        for p in self.pieces:
            self.read += 1
            yield p

    def close(self):
        self.closed = True

    def raise_for_status(self):
        return None

    @property
    def content(self):
        return self._content


def test_the_zip_limit_is_enforced_while_the_answer_is_received(monkeypatch):
    monkeypatch.setattr(W, "MAX_ZIP_BYTES", 1000)
    # a stated length over the limit: refused before any of the body is read
    big = FakeAnswer([b"x" * 600] * 5, length=3000)
    monkeypatch.setattr(W.requests, "get", lambda url, **kw: big)
    with pytest.raises(ValueError):
        W.bounded_get("https://example.org/z")
    assert big.read == 0 and big.closed
    # no stated length: read in pieces, dropped once it passes the limit
    stream = FakeAnswer([b"x" * 600] * 10)
    monkeypatch.setattr(W.requests, "get", lambda url, **kw: (kw.get("stream") is True or pytest.fail()) and stream)
    with pytest.raises(ValueError):
        W.bounded_get("https://example.org/z")
    assert stream.read == 2 and stream.closed
    # under the limit: the body whole
    small = FakeAnswer([b"PK" + b"x" * 100])
    monkeypatch.setattr(W.requests, "get", lambda url, **kw: small)
    assert W.bounded_get("https://example.org/z").content == b"PK" + b"x" * 100
    # get_bulk goes through the shared transport with this getter
    seen = {}

    def transport(url, get=None, **kw):
        seen["get"] = get
        return get(url)
    monkeypatch.setattr(W, "http_get", transport)
    assert W.get_bulk(W.Requests(None)).startswith(b"PK") and seen["get"] is W.bounded_get


def test_substance_rows_are_filtered_while_streaming():
    # 50,000 rows of another substance: never held (two streamed passes over substances.txt)
    extra = b"".join(b"%d\tDiesel Fuel\t10\tGal\r\n" % (900000 + i) for i in range(50_000))
    data = rezip({"substances.txt": lambda d: d + extra})
    tracemalloc.start()
    try:
        acts, stats = W.read_bulk(data)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert len(acts) == 14 and stats["substances.txt"]["seen"] >= 50_000
    assert stats["substances.txt"]["records"] == sum(len(a["substances"]) for a in acts.values())
    assert peak < 12_000_000, peak


def test_a_failing_bulk_page_is_tried_again_only_after_the_interval(bulk, tmp_path, monkeypatch):
    st = state_of(bulk, ())
    st["bulk"]["checked_at"] = "2026-12-20T00:00:00Z"
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(st))
    calls = []

    def failing(url, counter):
        counter.take()
        calls.append(url)
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(W, "get_text", failing)
    monkeypatch.setattr(W, "post_open", lambda counter, session=None: (counter.take(), (FIX / "open-spills.csv")
                        .read_text(encoding="utf-8"))[1])
    monkeypatch.setattr(W, "PAGE_BUDGET", 0)
    args = ["--state", str(sp), "--out-brrts", str(tmp_path / "b.json"), "--out-open", str(tmp_path / "o.json"),
            "--raw-dir", str(tmp_path / "raw")]
    W.main(["--at", AT] + args)
    W.main(["--at", "2026-12-21T22:00:00Z"] + args)            # an hour on: not again
    assert calls == [W.BULK_PAGE]
    assert json.loads(sp.read_text())["bulk"]["checked_at"] == AT
    W.main(["--at", "2026-12-22T17:00:00Z"] + args)            # 20 hours on: again
    assert calls == [W.BULK_PAGE, W.BULK_PAGE]


# ---------------------------------------------------------------- times, quantity, fish kill

def test_clocks_at_the_daylight_changes_are_read_as_the_iowa_helper_reads_them():
    from ingest import ia_dnr_focomp as F
    # a clock the spring change skips keeps the standard offset as typed; a repeated one is the first
    assert W.page_time("2026-03-08 0230") == ("2026-03-08T02:30:00-06:00", "minute") == \
        F.local_time("3/8/2026", "02:30")
    assert W.page_time("2026-11-01 0130") == ("2026-11-01T01:30:00-05:00", "minute") == \
        F.local_time("11/1/2026", "01:30")
    assert W.file_time("3/8/2026 02:30:00") == W.page_time("2026-03-08 0230")
    assert W.file_time("11/1/2026 01:30:00") == W.page_time("2026-11-01 0130")
    # midnight is a date, in the file and on the page (the page clock 0000 cannot be told from an empty one)
    assert W.page_time("2026-07-15 0000") == ("2026-07-15T00:00:00-05:00", "day") == W.file_time("7/15/2026 00:00:00")
    assert W.day_time("2026-11-19") == ("2026-11-19T00:00:00-06:00", "day")
    assert W.page_time("2026-02-30 1000") == (None, None) and W.file_time("") == (None, None)


def test_the_quantity_as_written_is_kept_whatever_the_amount():
    q = W.quantity([{"substance_desc": "Manure", "spill_released_amt": "100-200", "spill_released_unit_code": "Gal"}])
    assert q == {"quantity_as_written": "100-200 Gal"}
    q = W.quantity([{"spill_released_amt": "UNKNOWN", "spill_released_unit_code": "Gal"},
                    {"spill_released_amt": "500", "spill_released_unit_code": "Gal"}])
    assert q == {"quantity_as_written": "UNKNOWN Gal; 500 Gal"}
    assert W.quantity([{"spill_released_amt": "0", "spill_released_unit_code": "Gal"}]) == {}
    assert W.quantity([{"spill_released_amt": "1,500", "spill_released_unit_code": "Gal"}]) == \
        {"quantity_as_written": "1,500 Gal", "volume_gal": 1500.0, "volume_text": "1,500 gallons"}


@pytest.mark.parametrize("text,fish", [
    ("TWELVE TROUT DECEASED TROUT WERE COLLECTED", True),
    ("APPROX 350 DECEASED FISH COLLECTED OF A", True),
    # a negation after the phrase is never true; a statement of what was seen is no denial
    ("FISH KILL WAS NOT OBSERVED.", None),
    ("DEAD FISH WERE NOT FOUND.", None),
    ("NO FISH KILL WAS OBSERVED", None),
    ("NO DEAD FISH WERE OBSERVED", None),
    # plain denials: false
    ("NO FISH KILL", False),
    ("THERE WAS NO FISH KILL.", False),
    ("NO DEAD FISH", False),
    ("FISH WERE NOT KILLED", False),
    ("THE SPILL DID NOT RESULT IN A FISH KILL", False),
    ("A FISH KILL DID NOT OCCUR", False),
    # hedged, meant, or nothing of fish: absent
    ("MANURE MAY HAVE KILLED FISH", None),
    ("BOOM PLACED TO PREVENT A FISH KILL", None),
    ("MANURE ENTERED THE CREEK", None),
    ("NO RISK OF A FISH KILL", None),
])
def test_a_fish_kill_needs_a_statement_and_false_a_plain_denial(text, fish):
    assert W.fish_kill_of([text]) is fish


def test_a_stated_fish_kill_wins_over_a_denial_elsewhere():
    assert W.fish_kill_of(["NO FISH KILL IN THE POND.", "12 DEAD FISH IN THE CREEK."]) is True
    r = {"file": {"activity": {}, "spill": {"spill_comment": "MANURE SPILLED. NO FISH KILL."}, "impacts": [],
                  "substances": [{"substance_desc": "Manure", "spill_released_amt": "100-200",
                                  "spill_released_unit_code": "Gal"}]}}
    rec_ = W.brrts_record("1", r, AT)
    assert rec_["farm"]["fish_kill"] is False and rec_["farm"]["quantity_as_written"] == "100-200 Gal"
    assert rec_["volume_gal"] is None and rec_["volume_text"] is None


# ---------------------------------------------------------------- identity by SERTS ID

def _with_serts(st, dsn, sid):
    a = st["activities"][dsn]
    a.pop("page", None)
    a["file"]["activity"]["activity_comment"] = f"*** AUTO-POPULATED FROM SERTS ID: {sid} ***"


def test_a_starred_or_plus_marked_serts_id_ties_only_as_written(bulk):
    st = state_of(bulk)
    W.fold_open(st, open_rows(), AT)
    plus = next(r["SERTS ID"] for r in open_rows() if r["SERTS ID"].endswith(("+", "*"))) \
        if any(r["SERTS ID"].endswith(("+", "*")) for r in open_rows()) else None
    sid = plus or "20261116SC28-1"
    if not plus:                                   # make the open row's ID carry a "+" as DNR writes some
        st["open"][sid + "+"] = st["open"].pop(sid)
        st["open"][sid + "+"]["row"]["SERTS ID"] = sid + "+"
        sid += "+"
    assert W.serts_of({"file": {"activity": {"activity_comment": f"*** AUTO-POPULATED FROM SERTS ID: {sid} ***"}}}) == \
        (sid, "the activity comment in DNR's bulk file")
    _with_serts(st, "599813", sid.rstrip("+*"))     # the bare ID: not the same as written
    _, opens, counts = W.records(st, AT)
    assert {r["source_record_id"]: r for r in opens}[sid]["duplicate_of"] is None and counts["tied"] == 0
    _with_serts(st, "599813", sid)                  # the same ID with its mark: tied
    _, opens, counts = W.records(st, AT)
    assert {r["source_record_id"]: r for r in opens}[sid]["duplicate_of"] == "wi-dnr-brrts-manure-spills:599813"
    starred = "20261001NE01-1*"
    assert W.SERTS_ID.match(starred)
    assert W.SERTS_IN_COMMENT.search(f"*** AUTO-POPULATED FROM SERTS ID: {starred} ***").group(1) == starred


def test_two_closed_activities_with_one_serts_id_tie_the_open_row_to_neither(bulk):
    st = state_of(bulk)
    W.fold_open(st, open_rows(), AT)
    _with_serts(st, "599813", "20261116SC28-1")
    _with_serts(st, "599831", "20261116SC28-1")
    _, opens, counts = W.records(st, AT)
    r = {x["source_record_id"]: x for x in opens}["20261116SC28-1"]
    assert r["duplicate_of"] is None and "duplicate_basis" not in r["raw"]
    assert counts["tied"] == 0 and counts["serts_on_several"] == 1


def test_an_open_row_first_seen_after_its_closed_activity_is_tied(bulk):
    st = state_of(bulk)
    _with_serts(st, "599813", "20261116SC28-1")
    _, opens, _ = W.records(st, AT)
    assert not opens                                # the closed activity first, no open row yet
    W.fold_open(st, open_rows(), "2026-12-22T21:00:00Z")
    _, opens, counts = W.records(st, "2026-12-22T21:00:00Z")
    r = {x["source_record_id"]: x for x in opens}["20261116SC28-1"]
    assert r["duplicate_of"] == "wi-dnr-brrts-manure-spills:599813" and counts["tied"] == 1
    assert r["raw"]["first_listed_at"] == "2026-12-22T21:00:00Z"


# ---------------------------------------------------------------- strict reads of the denial, the counts, the list,
# the fish kill and the clocks

def test_the_impact_denial_in_capitals_is_read_strictly():
    for t, answer in (("NO KNOWN BEAR CREEK IMPACTS.", "not stated"),
                      ("AT THIS TIME NO IMPACTS TO WATERWAYS.", "not stated"),
                      ("NO IMPACTS TO WATERWAYS? MANURE ENTERED BEAR CREEK.", "yes"),
                      ("NO IMPACTS TO WATERWAYS. MANURE ENTERED BEAR CREEK.", "yes"),
                      ("NO IMPACTS TO WATERWAYS.", "no")):
        w = W.water_answer(_text(t))
        assert w["answer"] == answer, t
        if answer == "yes":
            assert w["waterbody_text"] == "BEAR CREEK" and w["words"].endswith("MANURE ENTERED BEAR CREEK")
    # the shared names stay importable from this module
    assert W.normalise_caps is IA.normalise_caps and W._restore_names is IA._restore_names


def _saved_without_counts(bulk) -> dict:
    st = state_of(bulk, ())
    st["bulk"].pop("stats")                             # a state saved before the member counts were kept
    return st


def test_with_no_saved_count_the_saved_rows_are_the_count(bulk):
    # 15 impact rows saved for the activities kept; a file that gives 6 of them is short
    st = _saved_without_counts(bulk)
    before = copy.deepcopy(st)
    assert sum(len(a["file"]["impacts"]) for a in st["activities"].values()) == 15

    def one_each(member: str, n: int):
        """the member with one row for each of n saved activities (enough of them to pass the per-activity check)"""
        def edit(data: bytes) -> bytes:
            head, *rest = data.split(b"\r\n")
            out, seen = [head], set()
            for ln in rest:
                t = ln.decode("latin-1")
                dsn = t.split("\t", 1)[0]
                if W.RECORD_START[member].match(t) and dsn in st["activities"] and dsn not in seen and len(seen) < n:
                    seen.add(dsn)
                    out.append(ln)
            return b"\r\n".join(out + [b""])
        return edit
    acts, stats = W.read_bulk(rezip({"impacts.txt": one_each("impacts.txt", 6)}))
    with pytest.raises(ValueError, match="impacts.txt gives 6 rows"):
        W.fold_bulk(st, acts, stats, {"update_date": "3/1/2027 8:00:00 AM"}, AT)
    assert st == before
    # who.txt with one row for 7 of the 13 saved activities: the same
    acts, stats = W.read_bulk(rezip({"who.txt": one_each("who.txt", 7)}))
    with pytest.raises(ValueError, match="who.txt gives 7 rows"):
        W.fold_bulk(st, acts, stats, {"update_date": "3/1/2027 8:00:00 AM"}, AT)
    assert st == before
    # the whole file again folds
    acts, stats = W.read_bulk(FIX / "bulk.zip")
    W.fold_bulk(st, copy.deepcopy(acts), stats, {"update_date": "3/1/2027 8:00:00 AM"}, AT)


def test_the_open_list_must_end_with_a_complete_record(tmp_path, monkeypatch):
    head = ",".join(W.OPEN_HEAD) + "\r\n"
    # a list cut inside its last, unquoted field
    with pytest.raises(ValueError):
        W.parse_open(head + "20261005NE24-2+,10/5/2026,Kewaunee,LUXEMBURG,Manure,Equipment Failure,person01@exam")
    # a last row with no line end, even when its fields are whole
    with pytest.raises(ValueError):
        W.parse_open(head + "20261005NE24-2+,10/5/2026,Kewaunee,LUXEMBURG,Manure,Equipment Failure,"
                     "person01@example.org")
    # a last row that lacks its fields
    with pytest.raises(ValueError):
        W.parse_open(head + "20261005NE24-2+,10/5/2026,Kewaunee\r\n")
    # in a run: the saved rows stay listed
    st: dict = {}
    W.fold_open(st, open_rows(), AT)
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(st))
    text = (FIX / "open-spills.csv").read_text(encoding="utf-8")
    cut = text[:text.rindex("@example.org")]
    monkeypatch.setattr(W, "post_open", lambda counter, session=None: (counter.take(), cut)[1])
    monkeypatch.setattr(W, "get_text", lambda url, counter: (_ for _ in ()).throw(requests.ConnectionError("x")))
    W.main(["--at", "2026-12-22T21:00:00Z", "--state", str(sp), "--out-brrts", str(tmp_path / "b.json"),
            "--out-open", str(tmp_path / "o.json"), "--raw-dir", str(tmp_path / "raw")])
    saved = json.loads(sp.read_text())["open"]
    assert saved == st["open"] and not any(r.get("off_list_since") for r in saved.values())


@pytest.mark.parametrize("text,fish", [
    ("FISH KILL: NO.", False),
    ("FISH KILL OBSERVATIONS: NONE.", None),
    ("FISH KILL - NONE OBSERVED", None),
    ("FISH KILL: N/A", False),
    ("FISH KILL: YES. 40 DEAD FISH IN THE CREEK.", True),
])
def test_a_fish_kill_followed_by_an_answer_of_no_is_no_fish_kill(text, fish):
    assert W.fish_kill_of([text]) is fish


def test_a_clock_that_is_not_a_time_is_no_clock(bulk):
    # the page's date at day precision; the raw text stays in raw
    for clock in ("2460", "9999", "ab12", "12:75"):
        assert W.page_time(f"2026-07-15 {clock}") == ("2026-07-15T00:00:00-05:00", "day"), clock
    assert W.file_time("7/15/2026 24:00:00") == ("2026-07-15T00:00:00-05:00", "day")
    assert W.file_time("7/15/2026 12:30:75") == ("2026-07-15T00:00:00-05:00", "day")
    assert W.file_time("7/15/2026 xx:yy:zz") == ("2026-07-15T00:00:00-05:00", "day")
    assert W.page_time("2026-07-15 1015") == ("2026-07-15T10:15:00-05:00", "minute")
    st = state_of(bulk)
    a = st["activities"]["600046"]
    a["page"]["occurred"] = "2026-08-11 ab:cd"
    r = W.brrts_record("600046", a, AT)
    assert r["started_at"] == "2026-08-11T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["raw"]["fields_from"]["started_at"] == "page" and r["raw"]["page"]["occurred"] == "2026-08-11 ab:cd"
    # a page date that cannot be read leaves the file's value
    a["page"]["occurred"] = "Unknown"
    assert W.brrts_record("600046", a, AT)["raw"]["fields_from"]["started_at"] == "file"
