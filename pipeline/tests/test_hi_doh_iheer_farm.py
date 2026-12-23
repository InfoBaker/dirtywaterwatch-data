"""Hawaii Department of Health, Hazard Evaluation and Emergency Response Office: the incidents whose own words name
livestock waste (ingest/hi_doh_iheer_farm.py).
fixtures/hi_doh_iheer_farm/incidents.json is a real answer of the service's whole list (2026-12-23) cut to 53 of its
17,555 incidents (every incident the farm rule reads a farm word in, the near misses, and 30 others at random), with
its count set to the incidents kept; the notes (never read) taken out, the staff and caller fields and the telephone
numbers in the summaries replaced by invented ones (555-01xx, @example.org); every other field as served.
Run from pipeline/: python -m pytest tests/test_hi_doh_iheer_farm.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as ST  # noqa: E402
from ingest import hi_doh_cwb_events as H  # noqa: E402
from ingest import hi_doh_cwb_farm as F  # noqa: E402
from ingest import hi_doh_iheer_farm as I  # noqa: E402
from tests.test_status import NOW, iso  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
AT = "2026-12-23T16:00:00Z"
D = timedelta(days=1)


def answer() -> dict:
    return json.loads((FIX / "hi_doh_iheer_farm" / "incidents.json").read_text(encoding="utf-8"))


def inc(i: int) -> dict:
    return copy.deepcopy(next(e for e in answer()["list"] if e["id"] == i))


def cwb_records() -> list[dict]:
    state = {}
    d = json.loads((FIX / "hi_doh_cwb_farm" / "sewage_spill.json").read_text(encoding="utf-8"))
    F.fold(state, F.check_answer(d, "Sewage Spill"), AT)
    return F.records(state, AT, H.Waters([], {}))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(I, "http_get", refuse)
    monkeypatch.setattr(I.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    left = I.fold(state, I.check_answer(answer()), AT)
    return {r["source_record_id"]: r for r in I.records(state, AT, cwb_records())}, left, state


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_keeps_two_incidents_since_2000_and_counts_the_rest(recs):
    out, left, state = recs
    assert sorted(out) == ["1965", "9190"]
    assert left == {"a dairy named with no livestock waste": 4, "livestock waste named only as a smell": 1,
                    "livestock waste or a farm named with no release": 10, "no livestock waste named": 33,
                    "reported before 2000-01-01": 2,
                    "livestock waste or a farm named beside another material's release, or as equipment or a place": 1}
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" for r in out.values())
    assert all(r["farm"]["record_kind"] == "agency_record" and r["ended_at"] is None for r in out.values())


def test_a_release_named_only_in_the_summary_is_kept_with_its_point(recs):
    out, _, _ = recs
    r = out["9190"]
    assert r["farm"]["material_as_written"] == "Pig Waste" and r["farm"]["animal"] == "swine"
    assert r["farm"]["water_reached"] == "yes"
    assert r["farm"]["water_reached_words"] == "Area contaminated by Pig Waste discharging into waterways"
    assert (r["lat"], r["lon"], r["coord_source"]) == (21.418351, -158.158566, "source")
    assert r["raw"]["point_basis"] == "the office's location for the incident (RL, Reported Location)"
    assert r["source_url"] == "https://eha-cloud.doh.hawaii.gov/iheer/#!/incident/9190/details/view"


def test_the_times_are_utc_written_in_hawaii_and_midnight_in_hawaii_is_a_day(recs):
    out, _, _ = recs
    r = out["9190"]
    assert r["reported_at"] == "2004-03-04T14:00:00-10:00"              # 2004-03-05T00:00:00 UTC; case 20040304-1400
    assert r["started_at"] == "2004-03-03T00:00:00-10:00"               # 2004-03-03T10:00:00 UTC: the day alone
    assert r["time_precision"] == "day" and r["raw"]["reported_precision"] == "minute"
    assert r["raw"]["started_basis"] == "actualReleaseOn"
    assert r["raw"]["case_closed"] == "2004-11-04"                      # closedOn: a day, never an end
    s = out["1965"]
    assert s["reported_at"] == "2019-02-24T07:35:04-10:00" and s["started_at"] is None   # case 20190224-0735
    assert s["raw"]["case_closed"] == "2019-02-24"


def test_the_dairy_lagoon_incident_is_the_clean_water_branch_advisorys_copy(recs):
    out, _, _ = recs
    r = out["1965"]
    assert r["duplicate_of"] == "hi-doh-cwb-farm:938"
    # "discharge to the ocean": the shared rules name no water in it; the office's medium (Ocean) stays in raw
    assert r["farm"]["water_reached"] == "not stated" and r["raw"]["incident"]["primaryMediaImpacted"] == "Ocean"
    assert r["farm"]["material_as_written"] == "wastewater"
    assert r["farm"]["facility_as_written"] == "Big Island Dairy" and r["farm"]["animal"] == "cattle"


def test_no_copy_without_a_referral_another_island_another_week_or_another_place():
    cwb = cwb_records()
    e = I.keep_row(inc(1965))
    assert I.cwb_duplicate(e, cwb) == "hi-doh-cwb-farm:938"
    # another farm at another place, the same island, day and referral: no copy
    other = {**e, "releaseName": "Example Ranch Wastewater Discharge", "location": "Example Road, Honokaa, HI 96727",
             "waterBody": "Another Stream"}
    assert I.cwb_duplicate(other, cwb) is None
    assert I.cwb_duplicate({**e, "summary": "Due to heavy rain, wastewater lagoons overflow.", "statusComment": None},
                           cwb) is None
    assert I.cwb_duplicate({**e, "island": {"name": "Maui"}}, cwb) is None
    assert I.cwb_duplicate({**e, "reportedOn": "2019-03-04T17:35:04.1570000"}, cwb) is None
    assert I.cwb_duplicate(e, []) is None


def test_the_floor_and_the_notes_callers_and_staff_never_read(recs):
    out, _, state = recs
    assert "15146" not in out and "6494" not in out and "16555" not in out       # 1997, 1996, 1992
    for s in state["incidents"].values():
        assert not {"notes", "callerName", "callerPhone", "assignedSosc", "createdBy", "updatedBy"} & set(s["row"])
    assert "example.org" not in json.dumps(state) and "555-01" not in json.dumps([r for r in out.values()])


# ---------------------------------------------------------------- the rule over the office's words

@pytest.mark.parametrize("i,why", [
    (8310, "no livestock waste named"),              # "former feedlot at end of Olai": a landmark of tar balls
    (7135, "livestock waste or a farm named with no release"),     # a piggery named, pigs buried
    (5652, "livestock waste or a farm named with no release"),     # manure applied, an odour complaint
    (17178, "livestock waste or a farm named with no release"),    # manure added to oiled soil
    (16159, "livestock waste or a farm named with no release"),    # "Pig farm stinks."
    (867, "livestock waste named only as a smell"),
    (2739, "a dairy named with no livestock waste"),
    (7684, "a dairy named with no livestock waste"),               # diesel at a dairy
])
def test_the_real_near_misses_are_left_out_with_their_reason(i, why):
    r = F.farm_rule(I.texts_of(inc(i)))
    assert not r["kept"] and F.REASONS[r["reason"]] == why


def test_a_landmark_operation_is_no_mention_and_a_source_operation_is():
    assert not F.farm_rule(["Tar balls washed up at the former feedlot at end of Olai."])["kept"]
    assert not F.farm_rule(["Oil spilled on the road near the piggery."])["kept"]
    assert F.farm_rule(["Wastewater from the piggery discharged into the stream."])["kept"]


def test_the_shared_rules_decide_the_water_and_the_incidents_medium_never_does():
    e = I.keep_row(inc(9190))
    # the medium is the whole incident's: a stream medium beside a plain denial of the waste's reaching water is no yes
    assert I.reached({**e, "primaryMediaImpacted": "Stream",
                      "summary": "Pig waste spilled. No surface waters were impacted."})["answer"] == "no"
    assert I.reached({**e, "primaryMediaImpacted": "Stream",
                      "summary": "Diesel entered the stream. Pig waste spilled on the road."})["answer"] == "not stated"
    assert I.reached({**e, "primaryMediaImpacted": "Soil",
                      "summary": "Pig waste discharged into Example Creek."})["answer"] == "yes"


def test_a_point_only_from_a_public_location_inside_hawaii_in_the_kinds_order():
    e = I.keep_row(inc(9190))
    loc = e["locations"][0]
    assert I.point({**e, "locations": [{**loc, "isPublic": False}]}) == (None, None, None)
    assert I.point({**e, "locations": [{**loc, "geometry": "POINT (-70.1 44.2)"}]}) == (None, None, None)
    two = [{**loc, "locationType": "AL", "geometry": "POINT (-158.1 21.4)"},
           {**loc, "locationType": "RS", "geometry": "POINT (-158.2 21.5)"}]
    assert I.point({**e, "locations": two}) == (21.5, -158.2, "RS")


# ---------------------------------------------------------------- the network and the saved state

class Resp:
    def __init__(self, body: bytes, status: int = 200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Service:
    def __init__(self, monkeypatch, d=None, **kw):
        self.d = d if d is not None else answer()
        self.seen = []

        def get(url, **k):
            self.seen.append(k.get("params"))
            return Resp(json.dumps(self.d).encode(), **kw)
        monkeypatch.setattr(I, "http_get", get)


def run(tmp_path, at=AT):
    out = tmp_path / "out.json"
    cwb = tmp_path / "cwb.json"
    if not cwb.exists():
        cwb.write_text(json.dumps({"records": cwb_records()}))
    rc = I.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--cwb", str(cwb)])
    return rc, json.loads(out.read_text())


def test_a_run_reads_the_whole_list_once_a_week(tmp_path, monkeypatch):
    s = Service(monkeypatch)
    rc, doc = run(tmp_path)
    assert rc == 0 and doc["ok"] and sorted(r["source_record_id"] for r in doc["records"]) == ["1965", "9190"]
    assert s.seen == [{"maxResults": "40000"}]
    run(tmp_path, "2026-12-29T16:00:00Z")                 # six days later: no request
    assert len(s.seen) == 1
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")       # a week later: one request, the same records
    assert len(s.seen) == 2 and len(doc["records"]) == 2 and doc["meta"]["duplicates"] == ["1965"]


@pytest.mark.parametrize("what", ["count", "id", "max", "empty", "short", "redirect", "big", "error", "twice",
                                  "nofield"])
def test_a_failed_or_short_answer_keeps_the_saved_records(tmp_path, monkeypatch, what):
    Service(monkeypatch)
    run(tmp_path)
    d, kw = answer(), {}
    if what == "count":
        d["totalResultsCount"] = 54
    elif what == "id":
        d["list"][0]["id"] = "x"
    elif what == "max":
        d["totalResultsCount"] = I.MAX_RESULTS
    elif what == "empty":
        d = {"page": 0, "totalResultsCount": 0, "list": []}
    elif what == "short":
        d["list"] = d["list"][:47]
        d["totalResultsCount"] = 47
    elif what == "twice":                       # the first incident repeated: a whole count of one incident
        d["list"] = [d["list"][0]] * len(d["list"])
    elif what == "nofield":
        del d["list"][5]["summary"]
    elif what == "redirect":
        kw = {"status": 302, "redirect": True}
    elif what == "big":
        kw = {"headers": {"Content-Length": str(I.MAX_BYTES + 1)}}
    elif what == "error":
        kw = {"status": 500}
    Service(monkeypatch, d=d, **kw)
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    assert not doc["ok"] and len(doc["records"]) == 2, what


def test_an_incident_gone_from_a_whole_read_keeps_its_record(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    d = answer()
    d["list"] = [e for e in d["list"] if e["id"] != 9190]
    d["totalResultsCount"] = len(d["list"])
    Service(monkeypatch, d=d)
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "9190")
    assert doc["ok"] and r["raw"]["no_longer_listed_since"] == "2026-12-30"
    assert r["raw"]["last_seen_in_source"] == "2026-12-23"


def test_the_run_limit_is_25_minutes_and_no_request_starts_after_it(tmp_path, monkeypatch):
    assert I.RUN_LIMIT_S == 25 * 60
    s = Service(monkeypatch)
    monkeypatch.setattr(I, "RUN_LIMIT_S", 0)
    rc, doc = run(tmp_path)
    assert s.seen == [] and not doc["ok"] and rc == 1


def test_a_failed_read_is_tried_again_six_hours_later(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    s = Service(monkeypatch, status=503)
    run(tmp_path, "2026-12-30T16:00:00Z")
    run(tmp_path, "2026-12-30T21:00:00Z")
    assert len(s.seen) == 1
    s2 = Service(monkeypatch)
    rc, doc = run(tmp_path, "2026-12-30T22:00:00Z")
    assert len(s2.seen) == 1 and doc["ok"]


# ---------------------------------------------------------------- the status build

def test_status_the_copy_colours_nothing_and_the_2004_release_is_traced_only_as_a_release(recs):
    out, _, _ = recs
    r = copy.deepcopy(out["9190"])
    r["reported_at"], r["started_at"] = iso(NOW - 2 * D), iso(NOW - 3 * D)
    ivs = ST.event_intervals(r, "HI", NOW)
    assert ivs and all(iv["category"] == "farm" for iv in ivs)
    assert all(iv["color"] != "green" for iv in ivs)


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_the_register_row_and_the_step_list_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{I.SOURCE_ID}.yaml").read_text()
    assert f'id: "{I.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["HI"]["read_by_site"] == ["hi-doh-cwb-farm", I.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "hi.json").read_text())
    assert any(I.SOURCE_ID in (r.get("sources") or []) for r in reg["channels"])
    mk = (root / "Makefile").read_text()
    assert "hi_doh_iheer_farm" in mk and mk.index("hi_doh_cwb_farm") < mk.index("hi_doh_iheer_farm")


def test_a_field_a_later_answer_blanks_keeps_its_saved_value(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    d = answer()
    e = next(x for x in d["list"] if x["id"] == 9190)
    e["actualReleaseOn"], e["locations"] = None, []
    Service(monkeypatch, d=d)
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "9190")
    assert doc["ok"] and r["started_at"] == "2004-03-03T00:00:00-10:00" and r["lat"] == 21.418351
    assert r["raw"]["missing_from_source"] == {"actualReleaseOn": "2026-12-30", "locations": "2026-12-30"}


def test_a_slow_answer_past_the_run_limit_is_refused_while_it_is_received(tmp_path, monkeypatch):
    clock = iter(range(0, 1000000, 800))
    monkeypatch.setattr(I.time, "monotonic", lambda: next(clock))
    Service(monkeypatch)
    rc, doc = run(tmp_path)
    assert not doc["ok"] and doc["records"] == [] and "time limit" in doc["error"]


def test_a_point_outside_hawaiis_outline_is_no_point(monkeypatch):
    from shapely.geometry import box
    monkeypatch.setitem(I._OUTLINES, "HI", box(-158.3, 21.2, -157.6, 21.8))        # a stand-in outline: Oahu
    e = I.keep_row(inc(9190))
    assert I.point(e)[2] == "RL"
    loc = {**e["locations"][0], "geometry": "POINT (-156.3 20.8)"}                   # Maui, outside the stand-in
    assert I.point({**e, "locations": [loc]}) == (None, None, None)


def test_a_water_kind_alone_is_no_shared_place():
    cwb = cwb_records()
    e = I.keep_row(inc(1965))
    other = {**e, "location": "Alpha Stream", "city": None, "waterBody": "Alpha Stream"}
    cwb2 = copy.deepcopy(cwb)
    r938 = next(r for r in cwb2 if r["source_record_id"] == "938")
    r938["raw"]["row"] = {**r938["raw"]["row"], "title": "Wastewater Discharge at Beta Stream",
                          "locationName": "Beta Stream", "description": "Water within Beta Stream was contaminated."}
    assert I.cwb_duplicate(other, cwb2) is None
    assert I.place_words("Alpha Stream") == {"alpha"}


def test_a_blanked_geometry_keeps_the_saved_point(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    for at in ("2026-12-30T16:00:00Z", "2027-01-06T16:00:00Z"):
        d = answer()
        e = next(x for x in d["list"] if x["id"] == 9190)
        e["locations"][0]["geometry"] = None
        Service(monkeypatch, d=d)
        rc, doc = run(tmp_path, at)
        r = next(r for r in doc["records"] if r["source_record_id"] == "9190")
        assert doc["ok"] and r["lat"] == 21.418351 and r["raw"]["missing_from_source"]["locations"] == "2026-12-30"


@pytest.mark.parametrize("what", ["status_comment", "location_field"])
def test_an_incident_without_its_status_comment_or_a_location_field_is_a_changed_answer(tmp_path, monkeypatch, what):
    Service(monkeypatch)
    run(tmp_path)
    d = answer()
    e = next(x for x in d["list"] if x["id"] == 9190)
    if what == "status_comment":
        del e["statusComment"]
    else:
        del e["locations"][0]["geometry"]
    Service(monkeypatch, d=d)
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    assert not doc["ok"] and len(doc["records"]) == 2


def test_a_blanked_status_comment_keeps_the_saved_referral_and_the_copy(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    d = answer()
    e = next(x for x in d["list"] if x["id"] == 1965)
    e["statusComment"] = None
    e["summary"] = "Due to heavy rain, wastewater lagoons overflow led to discharge to the ocean."
    Service(monkeypatch, d=d)
    rc, doc = run(tmp_path, "2026-12-30T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "1965")
    assert r["duplicate_of"] == "hi-doh-cwb-farm:938" and r["raw"]["missing_from_source"]["statusComment"]
