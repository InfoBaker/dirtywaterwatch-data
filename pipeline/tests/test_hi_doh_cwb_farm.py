"""Hawaii Department of Health, Clean Water Branch: the sewage spill advisories whose own words name livestock waste
(ingest/hi_doh_cwb_farm.py), and the sewage reader leaving those events to the farm reader.
fixtures/hi_doh_cwb_farm/sewage_spill.json is a real answer of the service for type Sewage Spill (2026-12-23), cut to
38 of its 332 events (the five that name a dairy, the 25 newest and a spread of older ones) with its count set to the
events kept; every field of an event as served, the staff fields the sewage reader never reads taken out.
Run from pipeline/: python -m pytest tests/test_hi_doh_cwb_farm.py -q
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
from tests.test_status import NOW, iso  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "hi_doh_cwb_farm"
AT = "2026-12-23T16:00:00Z"
D = timedelta(days=1)
NO_WATERS = H.Waters([], {})


def answer() -> dict:
    return json.loads((FIX / "sewage_spill.json").read_text(encoding="utf-8"))


def ev(i: int) -> dict:
    return copy.deepcopy(next(e for e in answer()["list"] if e["id"] == i))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(F, "http_get", refuse)
    monkeypatch.setattr(F.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    left = F.fold(state, F.check_answer(answer(), "Sewage Spill"), AT)
    return {r["source_record_id"]: r for r in F.records(state, AT, NO_WATERS)}, left, state


def rule(*texts) -> dict:
    return F.farm_rule(list(texts))


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_keeps_the_four_dairy_advisories_and_counts_the_rest(recs):
    out, left, state = recs
    assert sorted(out, key=int) == ["631", "734", "880", "938"]
    assert left == {"a dairy named with no livestock waste": 1, "no livestock waste named": 33}
    assert all(r["event_type"] == "farm_release" and r["farm"]["record_kind"] == "agency_record" for r in out.values())
    assert all(r["lat"] is None and r["lon"] is None for r in out.values())
    assert all(r["event_id"] == f"hi-doh-cwb-farm:{k}" for k, r in out.items())
    assert state["table"]["events"] == 38 and state["table"]["kept"] == 4


def test_the_departments_window_posted_to_closed_in_hawaii_time(recs):
    out, _, _ = recs
    r = out["631"]
    assert r["status"] == "advisory_lifted"
    assert r["started_at"] == "2018-04-13T16:09:51-10:00" == r["published_at"]     # postedDate 2018-04-14T02:09:51 UTC
    assert r["ended_at"] == "2018-09-05T15:18:19-10:00"                            # closedDate 2018-09-06T01:18:19 UTC
    assert r["reported_at"] is None and r["time_precision"] == "minute"
    assert r["raw"]["started_basis"] == "postedDate" and r["raw"]["time_zone"] == "Pacific/Honolulu"
    assert r["advice_window_basis"] == "the Department keeps the advisory until it cancels it"
    assert r["source_url"] == "https://eha-cloud.doh.hawaii.gov/cwb/#!/event/631/details/view"


def test_the_water_is_named_from_the_place_fields_and_reached_by_the_departments_words(recs):
    out, _, _ = recs
    assert out["631"]["waterbody_text"] == "Alaialoa Gulch"
    assert {out[k]["waterbody_text"] for k in ("734", "880", "938")} == {"Kaohaoha Gulch"}
    for k in ("631", "734", "880", "938"):
        f = out[k]["farm"]
        assert f["water_reached"] == "yes" and out[k]["raw"]["reached_water"] is True
        assert f["water_reached_words"].startswith("Water within ")
        assert "was contaminated with animal waste" in f["water_reached_words"]


def test_the_shared_rules_alone_leave_the_departments_sentence_not_stated():
    # the reason for the reader's own rule: Gulch is none of the shared rules' water kinds
    from ingest import ia_dnr_focomp_spills as S
    said = "Water within Alaialoa Gulch was contaminated with animal waste due to an accidental spill."
    assert S.water_reached([], [said])["answer"] == "not stated"
    assert F.reached(said)["answer"] == "yes"


def test_the_material_animal_quantity_cause_and_facility_as_written(recs):
    out, _, _ = recs
    f = out["631"]["farm"]
    assert f["material_as_written"] == "animal waste; cow manure" == out["631"]["material"]
    assert f["animal"] == "cattle"
    assert f["quantity_as_written"] == "approximately 300 gallons of cow manure"
    assert out["631"]["volume_gal"] == 300 and out["631"]["estimate_flag"] == "estimated"
    assert f["cause_as_written"] == "Accidental discharge"
    assert f["facility_as_written"] == "Big Island Dairy"
    g = out["734"]["farm"]
    assert g["material_as_written"] == "animal waste"
    assert g["animal"] == "cattle" and g["animal_basis"] == "the Department's description: \"Dairy facility\""
    assert "quantity_as_written" not in g                      # "Volume: undetermined"
    assert g["cause_as_written"] == "rainfall  from Hurricane Lane"     # the field says "Unconfirmed"
    assert "facility_as_written" not in g


# ---------------------------------------------------------------- the farm rule, both ways

@pytest.mark.parametrize("text", [
    "Water within Kaohaoha Gulch was contaminated with animal waste due to an overflowing retention pond.",
    "Owners reported approximately 300 gallons of cow manure was spilled.",
    "Liquid manure overflowed into the stream.",
    "Area contaminated by Pig Waste discharging into waterways.",
    "Wastewater from a piggery discharged into the stream.",
    "A feedlot's runoff entered Example Stream.",
])
def test_livestock_waste_with_a_release_is_kept(text):
    assert rule(text)["kept"], text


@pytest.mark.parametrize("text,why", [
    ("The public is advised to stay out of flood waters due to possible overflowing cesspools, sewer, manholes, "
     "pesticides, animal fecal matter, dead animals, pathogens.", "none"),
    ("A sewage spill on Hoghway Road reached the stream.", "none"),
    ("Wastewater overflowed at Houghtailing Street.", "none"),
    ("CWB was notified of a wastewater discharge from Meadow Gold Dairy at 826 Cedar Street.", "dairy"),
    ("Bacteria may have come from possible animal waste upstream and entered the bay.", "hedged"),
    ("Neighbors complained of a manure odor.", "smell"),
    ("The property is used as a piggery.", "no_release"),
])
def test_a_near_miss_is_left_out_with_its_reason(text, why):
    r = rule(text)
    assert not r["kept"] and r["reason"] == why, text


def test_a_dairy_counts_with_its_lagoon_or_retention_pond_and_a_release():
    assert rule("Big Island Dairy Wastewater Discharge",
                "Due to heavy rain, wastewater lagoons overflow led to discharge to the ocean.")["kept"]
    assert rule("Big Island Dairy Wastewater Discharge",
                "Due to heavy rain, wastewater lagoons overflow led to discharge to the ocean.")["words"] == \
        ["wastewater"]
    assert not rule("Meadow Gold Dairy", "A wastewater discharge reached Kewalo Basin.")["kept"]


def test_only_sewage_spill_events_are_read_and_the_other_types_hold_no_farm_event():
    assert F.READ_TYPES == ("Sewage Spill",)
    brown = {"id": 1, "type": "Brown Water Advisory", "title": "Brown Water Advisory", "description":
             "Stay out of waters that appear brown due to possible runoff containing pesticides and other chemicals, "
             "animal fecal matter, dead animals, pathogens, and debris."}
    assert not F.kept_event(brown)
    spill = {**ev(631), "type": "Brown Water Advisory"}
    assert not F.kept_event(spill)                    # a type the farm reader does not read stays the sewage reader's
    assert F.kept_event(ev(631))


# ---------------------------------------------------------------- water reached

def test_a_denial_beside_the_departments_statement_is_not_stated():
    plain = "Water within Example Gulch was contaminated with animal waste. The spill did not reach any surface water."
    assert F.reached(plain)["answer"] == "not stated"


@pytest.mark.parametrize("text", [
    "No water within Example Gulch was contaminated with animal waste.",
    "It is believed water within Example Gulch was contaminated with animal waste.",
    "Water within Example Gulch was contaminated with diesel.",
])
def test_a_negated_hedged_or_other_material_statement_is_no_yes(text):
    assert F.reached(text)["answer"] != "yes"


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
        self.kw = kw

        def get(url, **k):
            self.seen.append(k.get("params"))
            return Resp(json.dumps(self.d).encode(), **self.kw)
        monkeypatch.setattr(F, "http_get", get)


def run(tmp_path, at=AT):
    out = tmp_path / "out.json"
    rc = F.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out)], waters=NO_WATERS)
    return rc, json.loads(out.read_text())


def test_a_run_reads_once_a_day_and_neither_duplicates_nor_loses(tmp_path, monkeypatch):
    s = Service(monkeypatch)
    rc, doc = run(tmp_path)
    assert rc == 0 and doc["ok"] and len(doc["records"]) == 4
    assert s.seen == [{"type": "Sewage Spill", "maxResults": "5000"}]
    rc, doc2 = run(tmp_path, "2026-12-24T10:00:00Z")          # 18 hours later: no request
    assert len(s.seen) == 1 and [r["event_id"] for r in doc2["records"]] == [r["event_id"] for r in doc["records"]]
    rc, doc3 = run(tmp_path, "2026-12-24T16:00:00Z")          # a day later: one request, the same records
    assert len(s.seen) == 2 and len(doc3["records"]) == 4


def short(d: dict, keep: int) -> dict:
    out = copy.deepcopy(d)
    out["list"] = out["list"][:keep]
    out["totalResultsCount"] = keep
    return out


@pytest.mark.parametrize("what", ["count", "type", "id", "max", "empty", "notjson", "redirect", "big", "error",
                                  "twice", "nofield"])
def test_a_failed_or_short_answer_keeps_the_saved_records(tmp_path, monkeypatch, what):
    Service(monkeypatch)
    run(tmp_path)
    d = answer()
    kw = {}
    if what == "count":
        d["totalResultsCount"] = 39
    elif what == "type":
        d["list"][0]["type"] = "Beach Advisory"
    elif what == "id":
        d["list"][0]["id"] = None
    elif what == "max":
        d["totalResultsCount"] = F.MAX_RESULTS
    elif what == "empty":
        d = {"page": 0, "totalResultsCount": 0, "list": []}
    elif what == "redirect":
        kw = {"status": 302, "redirect": True}
    elif what == "big":
        kw = {"headers": {"Content-Length": str(F.MAX_BYTES + 1)}}
    elif what == "error":
        kw = {"status": 500}
    elif what == "twice":                       # the first event repeated: a whole count of one event
        d["list"] = [d["list"][0]] * len(d["list"])
    elif what == "nofield":
        del d["list"][3]["description"]
    s = Service(monkeypatch, d=d, **kw)
    if what == "notjson":
        monkeypatch.setattr(F, "http_get", lambda url, **k: Resp(b"<html>snapshot</html>"))
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    assert not doc["ok"] and len(doc["records"]) == 4, what
    assert "snapshot" not in json.dumps(doc)
    state = json.loads((tmp_path / "s.json").read_text())
    assert state["table"]["last_failure"]["at"] == "2026-12-24T16:00:00Z"
    assert s is not None


def test_a_read_under_nine_tenths_is_refused_and_one_a_few_events_short_is_taken(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    Service(monkeypatch, d=short(answer(), 34))               # 34 of 38: under nine tenths (34.2)
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    assert not doc["ok"] and len(doc["records"]) == 4
    Service(monkeypatch, d=short(answer(), 35))               # 35 of 38: taken
    rc, doc = run(tmp_path, "2026-12-24T17:00:00Z")           # the retry an hour after the failure
    assert doc["ok"]


def test_a_failed_read_is_tried_again_an_hour_later_and_stays_in_every_run_until_a_read_succeeds(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    s = Service(monkeypatch, status=503)
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    rc, doc = run(tmp_path, "2026-12-24T16:30:00Z")           # within the hour: no request, still failed
    assert len(s.seen) == 1 and not doc["ok"]
    s2 = Service(monkeypatch)
    rc, doc = run(tmp_path, "2026-12-24T17:00:00Z")
    assert len(s2.seen) == 1 and doc["ok"]


def test_an_event_gone_from_a_whole_read_keeps_its_record_and_an_open_one_its_end_not_confirmed(tmp_path, monkeypatch):
    d = answer()
    open_ = next(e for e in d["list"] if e["id"] == 734)
    open_["status"], open_["closedDate"] = "Open", None
    Service(monkeypatch, d=d)
    run(tmp_path)
    d2 = copy.deepcopy(d)
    d2["list"] = [e for e in d2["list"] if e["id"] not in (631, 734)]
    d2["totalResultsCount"] = len(d2["list"])
    Service(monkeypatch, d=d2)
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    by = {r["source_record_id"]: r for r in doc["records"]}
    assert doc["ok"] and len(by) == 4
    assert by["631"]["raw"]["no_longer_listed_since"] == "2026-12-24"
    assert by["631"]["raw"]["last_seen_in_source"] == "2026-12-23"
    assert "_end_not_confirmed" not in by["631"]["raw"]                    # closed: the Department's end stands
    assert by["734"]["status"] == "advisory_active"
    assert by["734"]["raw"]["_unlisted_since"] == "2026-12-24T16:00:00Z"
    assert by["734"]["raw"]["_end_not_confirmed"] is True
    assert by["734"]["raw"]["_last_seen_in_source"] == AT


def test_the_run_limit_is_25_minutes_and_no_request_starts_after_it(tmp_path, monkeypatch):
    assert F.RUN_LIMIT_S == 25 * 60
    s = Service(monkeypatch)
    monkeypatch.setattr(F, "RUN_LIMIT_S", 0)
    rc, doc = run(tmp_path)
    assert s.seen == [] and not doc["ok"] and rc == 1


def test_an_error_text_never_reaches_the_output(tmp_path, monkeypatch):
    import requests

    def boom(url, **k):
        raise requests.ConnectionError("HTTPSConnectionPool(host='eha-cloud.doh.hawaii.gov', port=443): Max retries "
                                       "exceeded with url: /cwb/api/events?token=abc123")
    monkeypatch.setattr(F, "http_get", boom)
    rc, doc = run(tmp_path)
    assert "abc123" not in json.dumps(doc) and "abc123" not in (tmp_path / "s.json").read_text()
    assert "ConnectionError" in doc["error"]


# ---------------------------------------------------------------- the status build

def test_status_the_departments_window_is_red_and_a_lifted_advisory_takes_no_caution_of_ours(recs):
    out, _, _ = recs
    r = copy.deepcopy(out["631"])
    r["started_at"], r["published_at"], r["ended_at"] = iso(NOW - 5 * D), iso(NOW - 5 * D), iso(NOW - 2 * D)
    ivs = ST.event_intervals(r, "HI", NOW)
    reds = [iv for iv in ivs if iv["color"] == "red"]
    assert reds and reds[0]["rule_applied"]["rule"] == "red.authority_advisory"
    assert all(iv["color"] != "yellow" for iv in ivs)


# ---------------------------------------------------------------- the sewage reader

def test_the_sewage_reader_leaves_the_farm_events_to_the_farm_reader():
    recs, meta = H.build(answer(), AT, [], NO_WATERS)
    ids = {r["source_record_id"] for r in recs}
    assert not ids & {"631", "734", "880", "938"}
    assert "855" in ids                                         # a dairy with no livestock waste stays a sewage spill
    assert meta["left_to_farm_reader"] == ["631", "734", "880", "938"]


def test_the_sewage_reader_drops_a_carried_farm_event_too():
    recs, _ = H.build(answer(), AT, [], NO_WATERS)
    farm_row = H.safe_row(ev(631))
    carried = H.to_record(farm_row, AT, NO_WATERS)
    later = {"page": 0, "totalResultsCount": 1, "list": [ev(855)]}
    recs2, meta2 = H.build(later, "2026-12-24T16:00:00Z", recs + [carried], NO_WATERS)
    assert "631" not in {r["source_record_id"] for r in recs2}
    assert meta2["left_to_farm_reader"] == ["631"]


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_the_register_row_and_the_step_list_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{F.SOURCE_ID}.yaml").read_text()
    assert f'id: "{F.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert F.SOURCE_ID in law["HI"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "hi.json").read_text())
    assert any(F.SOURCE_ID in (r.get("sources") or []) for r in reg["channels"])
    assert "hi_doh_cwb_farm" in (root / "Makefile").read_text()


# ---------------------------------------------------------------- a release said in the negative, or another material's

@pytest.mark.parametrize("text", [
    "Manure did not spill.",
    "No manure was released.",
    "Manure will be released next week.",
    "Oil spilled from a manure truck.",
    "Diesel spilled from a tank at a pig farm.",
    "Oil leaked onto the manure pile.",
])
def test_no_release_of_the_waste_is_no_farm_event(text):
    assert not rule(text)["kept"], text


@pytest.mark.parametrize("text", [
    "Poultry litter spilled into the stream.",
    "Diesel and manure spilled into the stream.",
    "A manure lagoon overflowed into the stream.",
    "Turkey litter washed into Example Stream.",
])
def test_the_waste_released_with_or_without_another_material_is_kept(text):
    assert rule(text)["kept"], text


@pytest.mark.parametrize("text", [
    "Water within Example Gulch was contaminated with oil, not animal waste.",
    "Water within Example Ditch was contaminated with animal waste.",
    "Water within Example Gulch was contaminated with diesel and animal waste.",
])
def test_the_departments_sentence_is_a_yes_only_for_the_waste_in_a_water(text):
    assert F.reached(text)["answer"] != "yes", text


def test_a_closing_a_later_answer_leaves_out_keeps_its_saved_value_and_an_open_event_drops_it(tmp_path, monkeypatch):
    Service(monkeypatch)
    run(tmp_path)
    d = answer()
    e = next(x for x in d["list"] if x["id"] == 631)
    del e["closedDate"]
    e["status"] = ""
    Service(monkeypatch, d=d)
    rc, doc = run(tmp_path, "2026-12-24T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "631")
    assert doc["ok"] and r["status"] == "advisory_lifted" and r["ended_at"] == "2018-09-05T15:18:19-10:00"
    assert r["raw"]["missing_from_source"] == {"status": "2026-12-24", "closedDate": "2026-12-24"}
    d2 = answer()
    e2 = next(x for x in d2["list"] if x["id"] == 631)
    del e2["closedDate"]
    e2["status"] = "Open"                       # opened again: the department's closing is no longer its window
    Service(monkeypatch, d=d2)
    rc, doc = run(tmp_path, "2026-12-25T16:00:00Z")
    r = next(r for r in doc["records"] if r["source_record_id"] == "631")
    assert r["status"] == "advisory_active" and r["ended_at"] is None


def test_a_slow_answer_past_the_run_limit_is_refused_while_it_is_received(tmp_path, monkeypatch):
    clock = iter(range(0, 1000000, 800))
    monkeypatch.setattr(F.time, "monotonic", lambda: next(clock))
    Service(monkeypatch)
    rc, doc = run(tmp_path)
    assert not doc["ok"] and doc["records"] == [] and "time limit" in doc["error"]


@pytest.mark.parametrize("text,kept", [
    ("Oil spilled beside the manure lagoon.", False),
    ("Manure will eventually be released tomorrow.", False),
    ("Manure and oil overflowed into the stream.", True),
    ("The truck spilled oil and manure into the stream.", True),
])
def test_a_place_after_the_verb_a_distant_future_and_joined_materials(text, kept):
    assert rule(text)["kept"] is kept, text


def test_the_departments_sentence_needs_the_waste_to_lead_its_material():
    assert F.reached("Water within Example Gulch was contaminated with sand and animal waste.")["answer"] != "yes"
    assert F.reached("Water within Example Gulch was contaminated with the animal waste.")["answer"] == "yes"
