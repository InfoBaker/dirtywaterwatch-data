"""New York DEC's spill incidents that name manure or another livestock waste (ingest/ny_dec_spills_farm.py): farm
waste releases from the open dataset u44d-k5fk. fixtures/ny_dec_spills_farm/rows.json is a real answer of
data.ny.gov (2026-12-23) for the reader's WHERE, cut to the spills dated from 2023 on and the older rows that hold the
cases tested here (501 of 1,216 rows; every field of a row as served, with the field list the service sent), with each
facility name's proper names and each street replaced by invented ones; places, waters, materials, dates and amounts
are as served.
Run from pipeline/: python -m pytest tests/test_ny_dec_spills_farm.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from ingest import ny_dec_spills_farm as N  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ny_dec_spills_farm"
AT = "2026-12-23T16:00:00Z"
D = timedelta(days=1)


def answer() -> dict:
    return json.loads((FIX / "rows.json").read_text(encoding="utf-8"))


def row_of(num: str) -> dict:
    return next(r for r in answer()["rows"] if r["spill_number"] == num)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(N, "http_get", refuse)
    monkeypatch.setattr(N.time, "sleep", lambda s: None)

    def no_app(*a, **k):
        import requests
        raise requests.ConnectionError("no network in tests")
    monkeypatch.setattr(N.A.requests, "get", no_app)
    monkeypatch.setattr(N.A.requests, "post", no_app)


@pytest.fixture(scope="module")
def recs():
    state = {}
    N.fold(state, N.saved_answer(str(FIX / "rows.json")), AT)
    out, left = N.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, state


def one(*rows: dict) -> dict | None:
    """The record of one spill made of these rows (copies of real rows with fields changed), or None when it is left
    out."""
    r, _ = N.record(rows[0]["spill_number"], {"lines": list(rows), "first_seen_at": AT, "last_seen_at": AT}, AT)
    return r


@pytest.fixture(scope="module")
def base():
    return row_of("2607322")


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_reads_whole_with_its_left_out_spills_counted(recs):
    out, left, state = recs
    assert len(state["spills"]) == 499
    assert left == {"another animal material (fats, parts, feed, dead animals, a pet's waste)": 40,
                    "feces of no livestock animal": 4, "manure named only as a smell": 1,
                    "milk, whey or another dairy product": 118, "not farm waste": 15,
                    "silage or silage leachate": 6}
    assert len(out) == 315
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" for r in out.values())
    assert all(r["lat"] is None and r["lon"] is None and r["ended_at"] is None for r in out.values())
    assert all(r["event_id"] == f"ny-dec-spills-farm:{k}" for k, r in out.items())


def test_the_records_of_2023_on_match_the_measurement(recs):
    out, _, _ = recs
    years = {}
    manure = {}
    for r in out.values():
        y = r["started_at"][:4]
        if y >= "2023":
            years[y] = years.get(y, 0) + 1
            manure[y] = manure.get(y, 0) + sum("manure" in a["material_name"].lower() for a in r["raw"]["lines"])
    # the measurement's manure rows by spill year (51, 43, 47, 51); the records add animal, dairy and farm waste
    assert manure == {"2023": 51, "2024": 43, "2025": 47, "2026": 51}
    assert years == {"2023": 54, "2024": 45, "2025": 47, "2026": 55}


# ---------------------------------------------------------------- the selection

@pytest.mark.parametrize("material", [
    "manure", "other  -  liquid manure", "other  -  LIQUID MANURE", "other  -  cow manure", "other  -  maneur",
    "other  -  menure", "other  -  water/manuer mix", "other  -  Manure and possible oil", "other  -  Manure run-off (storm)",
    "other  -  flurry- mixture of manure", "animal waste", "other  -  animal feces", "other  -  chicken feces",
    "other  -  chicken waste", "dairy wastes", "other  -  dairy waste", "other  -  DAIRY WASTE WATER", "farm waste",
    "pig sludge", "other  -  chicken manure pellets", "poultry litter"])
def test_a_material_that_names_manure_or_a_livestock_waste_is_kept(base, material):
    r = one({**base, "material_name": material})
    assert r is not None and r["material"] == material and r["farm"]["material_as_written"] == material


@pytest.mark.parametrize("material,reason", [
    ("other  -  manure smell", "manure named only as a smell"),
    ("other  -  Manure Odor", "manure named only as a smell"),
    ("milk", "milk, whey or another dairy product"), ("whey", "milk, whey or another dairy product"),
    ("buttermilk", "milk, whey or another dairy product"),
    ("other  -  dairy by product waste", "milk, whey or another dairy product"),
    ("silage leachate", "silage or silage leachate"), ("lagoon foam", "lagoon foam"),
    ("dead animals", "another animal material (fats, parts, feed, dead animals, a pet's waste)"),
    ("animal oils/fats", "another animal material (fats, parts, feed, dead animals, a pet's waste)"),
    ("other  -  dog waste", "another animal material (fats, parts, feed, dead animals, a pet's waste)"),
    ("other  -  cow", "another animal material (fats, parts, feed, dead animals, a pet's waste)"),
    ("other  -  Human feces", "feces of no livestock animal"),
    ("other  -  waste, feces, urine", "feces of no livestock animal"),
    ("farm chemicals", "not farm waste"), ("other  -  Mushroom Farm", "not farm waste"),
    ("other  -  kitty litter", "not farm waste"), ("other  -  white milky substance", "not farm waste")])
def test_a_near_miss_is_left_out_with_its_reason(base, material, reason):
    a = {**base, "material_name": material}
    r, why = N.record(a["spill_number"], {"lines": [a]}, AT)
    assert r is None and why == reason


def test_the_real_near_misses_are_counted_by_material(recs):
    _, _, state = recs
    m = N.material_counts(state)
    assert m["manure named only as a smell"] == {"other  -  manure smell": 1}
    assert m["milk, whey or another dairy product"]["milk"] > 50
    assert m["silage or silage leachate"]["silage leachate"] == 4
    assert m["farm"]["other  -  maneur"] == 1 and m["farm"]["other  -  menure"] == 1
    assert m["farm"]["other  -  water/manuer mix"] == 1 and m["farm"]["pig sludge"] == 1


def test_a_spill_with_a_farm_line_and_a_near_miss_line_keeps_the_farm_line_and_the_other_as_written(base):
    milk = {**base, "material_name": "milk", "quantity": "50.00", "units": "Gallons"}
    r = one(base, milk)
    assert r["material"] == "manure" and r["raw"]["lines"] == [base] and r["raw"]["other_lines"] == [milk]
    assert r["farm"]["quantity_as_written"] == "2000.00 Pounds"


def test_a_spill_with_two_manure_lines_keeps_both(recs):
    out, _, _ = recs
    r = out["0405840"]
    assert len(r["raw"]["lines"]) == 2 and all(a["material_name"] == "manure" for a in r["raw"]["lines"])
    two = one({**row_of("2607322"), "material_name": "manure"},
              {**row_of("2607322"), "material_name": "other  -  liquid manure"})
    assert two["material"] == "manure; other  -  liquid manure"


def test_road_and_hauler_spills_are_kept_with_the_source_and_cause_as_written(recs):
    out, _, _ = recs
    r = out["2607322"]
    assert r["raw"]["source"] == "Commercial Vehicle" and r["raw"]["contributing_factor"] == "Human Error"
    assert r["farm"]["cause_as_written"] == "Human Error"
    trucks = [r for r in out.values() if r["started_at"] >= "2023" and r["raw"]["source"] in
              ("Commercial Vehicle", "Tank Truck")]
    assert len(trucks) >= 30


def test_an_unknown_cause_gives_no_cause(base):
    r = one({**base, "contributing_factor": "Unknown"})
    assert "cause_as_written" not in r["farm"] and r["raw"]["contributing_factor"] == "Unknown"


# ---------------------------------------------------------------- the kind and the water

def test_a_filled_waterbody_is_decs_record_that_surface_water_is_affected(recs):
    out, _, _ = recs
    r = out["2304099"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
    assert r["raw"]["reached_water"] is True
    assert r["farm"]["water_reached_words"] == (
        'waterbody: "SALMON CRK/LK ONTARI" (DEC\'s description of the column: "Name of surface water body affected '
        'by the spill. Filled in when resource affected is surface water.")')
    assert r["waterbody_text"] == "SALMON CRK/LK ONTARI"


def test_an_empty_waterbody_is_a_complaint_with_the_water_not_stated(recs):
    out, _, _ = recs
    r = out["2607322"]
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert "water_reached_words" not in r["farm"] and r["waterbody_text"] is None
    assert "reached_water" not in r["raw"] or r["raw"]["reached_water"] is None
    assert "unable to field check and verify" in r["raw"]["record_note"]


def test_the_kinds_of_the_fixture(recs):
    out, _, _ = recs
    kinds = [r["farm"]["record_kind"] for r in out.values()]
    assert kinds.count("agency_record") == 74 and kinds.count("complaint") == 241
    assert all((r["farm"]["record_kind"] == "agency_record") == bool(r["raw"]["waterbody_as_written"])
               for r in out.values())


@pytest.mark.parametrize("value", ["UNNAMED", "UNKNOWN", "CREEK", "POND", "STREAM", "WETLANDS", "CULVERT&DITCH",
                                   "ROADSIDE DITCH", "PVT FARM POND", "CLASS C(T) STREAM", "CREEK [NOT GROUNDW]",
                                   "UN NAMED STREAM", "UNK NAMED CREEK", "POND NEAR DAISY BARN", "MAN-MADE DTICH"])
def test_a_value_that_names_no_water_gives_no_name_and_still_says_surface_water(base, value):
    r = one({**base, "waterbody": value})
    assert r["waterbody_text"] is None and r["farm"]["water_reached"] == "yes"
    assert r["farm"]["record_kind"] == "agency_record" and f'"{value}"' in r["farm"]["water_reached_words"]
    assert repr(value) in r["raw"]["water_name_note"] and r["raw"]["waterbody_as_written"] == [value]


@pytest.mark.parametrize("value", ["SALMON CRK/LK ONTARI", "CREEK; SENECA LAKE", "DITCH, CATHERINE CR", "5 MILE CREEK",
                                   "TRIBUTARY TO CHEMUNG", "FLINT CREEK?", "LITTLE SALMON", "TAYLOR BROOK."])
def test_a_value_that_names_a_water_is_kept_as_written(base, value):
    r = one({**base, "waterbody": value})
    assert r["waterbody_text"] == value and "water_name_note" not in r["raw"]


def test_the_real_values_with_no_name_and_the_html_entity(recs):
    out, _, _ = recs
    assert out["2402207"]["waterbody_text"] is None and out["2402207"]["farm"]["water_reached"] == "yes"
    assert out["0175402"]["waterbody_text"] is None                 # POND NEAR DAISY BARN
    assert out["0651355"]["waterbody_text"] == "CREEK; SENECA LAKE"
    assert out["2301805"]["waterbody_text"] == "HOOPE'S POND"         # served as HOOPE&#39;S POND
    assert out["2301805"]["raw"]["lines"][0]["waterbody"] == "HOOPE&#39;S POND"


# ---------------------------------------------------------------- times

def test_the_days_are_new_york_days_with_no_clock(recs):
    out, _, _ = recs
    r = out["2607588"]
    assert r["started_at"] == "2026-11-10T00:00:00-05:00" and r["reported_at"] == "2026-11-13T00:00:00-05:00"
    assert r["time_precision"] == "day" and r["raw"]["started_basis"] == "incident"
    assert out["2502289"]["started_at"] == "2025-06-19T00:00:00-04:00"


def test_no_received_date_is_no_report_time(recs):
    out, _, _ = recs
    r = out["2300219"]
    assert r["reported_at"] is None and r["started_at"] == "2023-04-10T00:00:00-04:00"
    assert r["raw"]["reported_note"]


def test_the_close_date_is_never_an_end(recs):
    out, _, _ = recs
    r = out["2607322"]
    assert r["ended_at"] is None and r["raw"]["case_closed"] == "2026-11-19"
    assert all(r["ended_at"] is None for r in out.values())


# ---------------------------------------------------------------- quantity, place, animal

@pytest.mark.parametrize("q,units,want,gal,text", [
    ("0.00", "Gallons", None, None, None), ("2000.00", "Pounds", "2000.00 Pounds", None, None),
    ("150.00", "Gallons", "150.00 Gallons", 150, "150 gallons"), ("1.00", "Gallons", "1.00 Gallons", 1, "1 gallon"),
    ("2.50", "Gallons", "2.50 Gallons", 2.5, "2.5 gallons"), ("40.00", None, "40.00", None, None)])
def test_a_quantity_only_above_zero_and_with_units(base, q, units, want, gal, text):
    a = {**base, "quantity": q}
    a.pop("units", None)
    if units:
        a["units"] = units
    r = one(a)
    assert r["farm"].get("quantity_as_written") == want and r["volume_gal"] == gal and r["volume_text"] == text


def test_the_recovered_amount_as_written(recs):
    out, _, _ = recs
    assert out["2500775"]["farm"]["recovered_as_written"] == "130.00 Gallons"
    assert out["2500775"]["farm"]["quantity_as_written"] == "150.00 Gallons"
    assert "recovered_as_written" not in out["2607322"]["farm"]


def test_the_place_as_written(recs):
    out, _, _ = recs
    r = out["2607322"]
    row = row_of("2607322")
    assert r["farm"]["facility_as_written"] == row["program_facility_name"]
    assert r["raw"]["county"] == "Livingston" and r["raw"]["locality"] == "GENESEO"
    assert r["raw"]["zip_code"] == "14454" and r["raw"]["street_1"] == row["street_1"]


def test_the_animal_from_the_material_then_the_facility(base):
    assert one({**base, "material_name": "other  -  cow manure"})["farm"]["animal"] == "cattle"
    assert one({**base, "material_name": "other  -  chicken feces"})["farm"]["animal"] == "poultry"
    r = one({**base, "program_facility_name": "EXAMPLE DAIRY FARM"})
    assert r["farm"]["animal"] == "cattle" and "program_facility_name" in r["farm"]["animal_basis"]
    assert one({**base, "program_facility_name": "ROADWAY"})["farm"]["animal"] == "not stated"


def test_the_source_url_opens_the_spills_rows(recs):
    out, _, _ = recs
    assert out["2607322"]["source_url"] == "https://data.ny.gov/resource/u44d-k5fk.json?spill_number=2607322"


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


class Dataset:
    """The service's two answers from the fixture (or given rows), each GET recorded."""

    def __init__(self, monkeypatch, d=None, count=None, spills=None, fields="keep"):
        self.d = d if d is not None else answer()
        self.count, self.spills, self.seen = count, spills, []
        self.fields = self.d.get("fields") if fields == "keep" else fields

        def get(url, **kw):
            params = kw.get("params") or {}
            if params.get("$select", "").startswith("count"):
                self.seen.append("count")
                rows = self.d.get("rows") or []
                n = self.count if self.count is not None else len(rows)
                s = self.spills if self.spills is not None else len({r.get("spill_number") for r in rows if isinstance(r, dict)})
                return Resp(json.dumps([{"n": str(n), "s": str(s)}]).encode())
            self.seen.append("rows")
            h = {} if self.fields is None else {"X-SODA2-Fields": json.dumps(self.fields)}
            return Resp(json.dumps(self.d.get("rows")).encode(), headers=h)
        monkeypatch.setattr(N, "http_get", get)


def run(tmp_path, at=AT):
    out = tmp_path / "out.json"
    rc = N.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir",
                 str(tmp_path / "raw")])
    return rc, json.loads(out.read_text())


def test_a_run_makes_two_requests_a_run_within_the_day_none_and_neither_duplicates_nor_loses(tmp_path, monkeypatch):
    t = Dataset(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and t.seen == ["count", "rows"] and d["meta"]["requests"] == 2
    first = {r["event_id"] for r in d["records"]}
    rc, d = run(tmp_path, "2026-12-24T15:00:00Z")          # 23 hours on: not due
    assert d["ok"] is True and t.seen == ["count", "rows"] and d["meta"]["requests"] == 0
    assert {r["event_id"] for r in d["records"]} == first and len(d["records"]) == 315
    rc, d = run(tmp_path, "2026-12-24T15:30:00Z")          # 23.5 hours on: read again
    assert t.seen == ["count", "rows"] * 2 and {r["event_id"] for r in d["records"]} == first


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    t = Dataset(monkeypatch)
    monkeypatch.setattr(N, "MAX_REQUESTS", 1)
    rc, d = run(tmp_path)
    assert t.seen == ["count"] and d["ok"] is False and "budget" in d["error"]


def _cut(d, n):
    d = copy.deepcopy(d)
    d["rows"] = d["rows"][:n]
    return d


def _bad(i, field, value):
    def f(d):
        d = copy.deepcopy(d)
        d["rows"][i][field] = value
        return d
    return f


def _drop(i, field):
    def f(d):
        d = copy.deepcopy(d)
        del d["rows"][i][field]
        return d
    return f


@pytest.mark.parametrize("what,rows,kw", [
    ("short of its count", lambda d: _cut(d, 495), {"count": 501}),
    ("short of its spills", lambda d: d, {"spills": 500}),
    ("empty", lambda d: _cut(d, 0), {"count": 0, "spills": 0}),
    ("a count of one answer or more", lambda d: d, {"count": 50000}),
    ("no field list", lambda d: d, {"fields": None}),
    ("a field gone from the list", lambda d: d, {"fields": [f for f in answer()["fields"] if f != "waterbody"]}),
    ("a field the reader does not know", _bad(3, "latitude", "42.1"), {}),
    ("a spill number not seven digits", _bad(0, "spill_number", "12345"), {}),
    ("no spill date", _drop(2, "spill_date"), {}),
    ("a date with a clock", _bad(2, "received_date", "2026-11-17T10:15:00.000"), {}),
    ("a date as text", _bad(2, "close_date", "17 Nov 2026"), {}),
    ("a quantity as text", _bad(4, "quantity", "five"), {}),
    ("a region as text", _bad(4, "dec_region", "Region 8"), {}),
    ("a number where text is served", _bad(5, "waterbody", 5), {}),
    ("a row naming none of the words", _bad(0, "material_name", "diesel"), {}),
    ("a row before 2000", _bad(0, "spill_date", "1999-12-31T00:00:00.000"), {}),
    ("a row that is not an object", lambda d: {**d, "rows": d["rows"] + ["x"]}, {})])
def test_a_failed_short_or_relaid_answer_keeps_the_saved_records(tmp_path, monkeypatch, what, rows, kw):
    Dataset(monkeypatch)
    rc, good = run(tmp_path)
    assert good["ok"] is True
    before = json.loads((tmp_path / "s.json").read_text())["spills"]
    Dataset(monkeypatch, rows(answer()), **kw)
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert d["ok"] is False, what
    assert {r["event_id"] for r in d["records"]} == {r["event_id"] for r in good["records"]}, what
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"]), what
    state = json.loads((tmp_path / "s.json").read_text())
    assert state["table"]["last_failure"]["at"] == "2026-12-24T16:00:00Z"
    assert state["spills"] == before, what                  # nothing of the bad read folded


def test_a_failed_read_stays_in_every_run_until_a_read_succeeds(tmp_path, monkeypatch):
    Dataset(monkeypatch)
    run(tmp_path)
    Dataset(monkeypatch, answer(), count=7)
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert d["ok"] is False
    rc, d = run(tmp_path, "2026-12-24T16:30:00Z")              # within the hour: no request, still failed
    assert d["ok"] is False and d["meta"]["requests"] == 0 and len(d["records"]) == 315
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z")              # an hour after the failure: tried again
    assert d["ok"] is False and d["meta"]["requests"] == 2
    Dataset(monkeypatch)
    rc, d = run(tmp_path, "2026-12-25T13:00:00Z")
    assert d["ok"] is True


def test_an_error_answer_keeps_its_text_out(tmp_path, monkeypatch):
    Dataset(monkeypatch)
    run(tmp_path)
    monkeypatch.setattr(N, "http_get", lambda url, **kw: Resp(json.dumps(
        {"error": True, "message": "secret text of the answer"}).encode()))
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert d["ok"] is False and "secret text" not in json.dumps(d)
    assert "secret text" not in (tmp_path / "s.json").read_text()
    monkeypatch.setattr(N, "http_get", lambda url, **kw: Resp(b"", 503))
    rc, d = run(tmp_path, "2026-12-25T16:00:00Z")
    assert d["ok"] is False and "secret text" not in json.dumps(d)


def test_a_first_read_that_fails_writes_no_records_and_fails(tmp_path, monkeypatch):
    Dataset(monkeypatch, _cut(answer(), 0), count=0, spills=0)
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and d["records"] == []


def test_a_read_under_nine_tenths_of_the_last_is_refused_and_a_few_spills_short_is_taken(tmp_path, monkeypatch):
    Dataset(monkeypatch)
    run(tmp_path)
    Dataset(monkeypatch, _cut(answer(), 440))            # about 438 of 499 spills: under nine tenths
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")
    assert d["ok"] is False and len(d["records"]) == 315
    rows = answer()
    keep = rows["rows"][:-4]
    gone = {r["spill_number"] for r in rows["rows"][-4:]} - {r["spill_number"] for r in keep}
    Dataset(monkeypatch, {**rows, "rows": keep})            # a few spills short: taken
    rc, d = run(tmp_path, "2026-12-25T16:00:00Z")
    assert d["ok"] is True
    recs = {r["source_record_id"]: r for r in d["records"]}
    marked = {k for k, r in recs.items() if r["raw"].get("no_longer_listed_since")}
    assert marked and marked <= gone and len(recs) == 315
    k = next(iter(marked))
    assert recs[k]["raw"]["no_longer_listed_since"] == "2026-12-25"
    assert recs[k]["raw"]["last_seen_in_source"] == "2026-12-23"
    Dataset(monkeypatch)                                    # listed again: the mark goes
    rc, d = run(tmp_path, "2026-12-26T16:00:00Z")
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"])


def test_a_redirect_an_oversized_or_unreadable_answer_is_a_failed_read(monkeypatch):
    for resp in (Resp(b"", 302, redirect=True), Resp(b"[]", headers={"Content-Length": str(N.MAX_BYTES + 1)}),
                 Resp(b"x" * 10), Resp(b"{}"), Resp(b"", 503)):
        monkeypatch.setattr(N, "http_get", lambda url, **kw: resp)
        with pytest.raises(Exception) as e:
            N.read_dataset(N.Requests(2))
        assert "x" * 10 not in str(e.value)
    monkeypatch.setattr(N, "MAX_BYTES", 100)
    monkeypatch.setattr(N, "http_get", lambda url, **kw: Resp(b"[" + b" " * 200 + b"]"))
    with pytest.raises(N.DatasetError, match="passed 100 bytes"):
        N.read_dataset(N.Requests(2))


def test_the_query_asks_for_the_words_and_the_days_from_2000():
    assert "spill_date >= '2000-01-01T00:00:00'" in N.WHERE
    for w in ("manur", "maneur", "menur", "manuer", "milk", "whey", "silage", "lagoon"):
        assert f"lower(material_name) like '%{w}%'" in N.WHERE


# ---------------------------------------------------------------- the status build

def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def build(records, monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return S.build(now=NOW, write=False, state_outlines=_ma(), **w)


def test_status_decs_surface_water_record_on_a_named_water_takes_the_farm_caution(recs, monkeypatch):
    out, _, _ = recs
    r = moved(out["2304099"], started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D),
              water_slugs=["other-pond-ma"], water_match="name")
    st, hist = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"


def test_status_a_complaint_colours_nothing(recs, monkeypatch):
    out, _, _ = recs
    r = moved(out["2607322"], started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D),
              water_slugs=["other-pond-ma"], water_match="name")
    assert S.event_intervals(r, "MA", NOW) == []
    st, _ = build([r], monkeypatch)
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_and_the_register_row_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{N.SOURCE_ID}.yaml").read_text()
    assert f'id: "{N.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src
    assert "unable to field check and verify all reported information" in src
    assert "typically within 72 hours" in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["NY"]["read_by_site"] == [N.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "ny.json").read_text())
    rows = reg["channels"] if isinstance(reg, dict) else reg
    assert any(N.SOURCE_ID in (r.get("sources") or []) for r in rows)
    assert "ny_dec_spills_farm" in (root / "Makefile").read_text()


# ---------------------------------------------------------------- cases a later answer can bring

def test_a_spill_whose_manure_row_goes_while_its_milk_row_stays_keeps_its_record(tmp_path, monkeypatch, base):
    manure = {**base, "spill_number": "2699901"}
    milk = {**manure, "material_name": "milk"}
    d = answer()
    Dataset(monkeypatch, {**d, "rows": d["rows"] + [manure, milk]})
    rc, first = run(tmp_path)
    assert "2699901" in {r["source_record_id"] for r in first["records"]}
    Dataset(monkeypatch, {**d, "rows": d["rows"] + [milk]})
    rc, second = run(tmp_path, "2026-12-24T16:00:00Z")
    r = {x["source_record_id"]: x for x in second["records"]}["2699901"]
    assert second["ok"] is True and r["material"] == "manure"
    assert r["raw"]["earlier_lines"] == [{"row": manure, "no_longer_listed_since": "2026-12-24"}]
    assert r["raw"]["other_lines"] == [milk]
    Dataset(monkeypatch, {**d, "rows": d["rows"] + [manure, milk]})     # listed again: the mark goes
    rc, third = run(tmp_path, "2026-12-25T16:00:00Z")
    r = {x["source_record_id"]: x for x in third["records"]}["2699901"]
    assert "earlier_lines" not in r["raw"] and r["raw"]["lines"] == [manure]


@pytest.mark.parametrize("field", ["waterbody", "received_date", "close_date", "program_facility_name"])
def test_an_answer_that_blanks_a_field_on_every_row_is_refused(tmp_path, monkeypatch, field):
    Dataset(monkeypatch)
    rc, good = run(tmp_path)
    before = json.loads((tmp_path / "s.json").read_text())["spills"]
    d = answer()
    for a in d["rows"]:
        a.pop(field, None)
    Dataset(monkeypatch, d)
    rc, out = run(tmp_path, "2026-12-24T16:00:00Z")
    assert out["ok"] is False and field in out["error"]
    assert json.loads((tmp_path / "s.json").read_text())["spills"] == before
    kinds = [r["farm"]["record_kind"] for r in out["records"]]
    assert kinds.count("agency_record") == 74


def test_a_few_rows_losing_a_value_is_taken(tmp_path, monkeypatch):
    Dataset(monkeypatch)
    run(tmp_path)
    d = answer()
    for a in [a for a in d["rows"] if a.get("waterbody")][:3]:
        del a["waterbody"]
    Dataset(monkeypatch, d)
    rc, out = run(tmp_path, "2026-12-24T16:00:00Z")
    assert out["ok"] is True


@pytest.mark.parametrize("material", ["other  -  manure smell only", "other  -  strong manure odor",
                                      "other  -  bad manure smell in the area"])
def test_a_manure_smell_in_other_words_is_left_out_whatever_the_waterbody(base, material):
    a = {**base, "material_name": material, "waterbody": "SENECA LAKE"}
    r, why = N.record(a["spill_number"], {"lines": [a]}, AT)
    assert r is None and why == "manure named only as a smell"


@pytest.mark.parametrize("material", ["other  -  manure runoff and odor", "other  -  liquid manure, smell"])
def test_a_manure_release_with_an_odour_word_is_kept(base, material):
    # "runoff" and "liquid" are no smell words: the material names a release
    assert one({**base, "material_name": material}) is not None


@pytest.mark.parametrize("material", ["other  -  dairy wastewater", "other  -  dairy waste-water", "other  -  animal-waste",
                                      "other  -  farm wastewater", "other  -  cow-waste"])
def test_waste_written_as_one_word_or_with_a_hyphen_is_kept(base, material):
    assert one({**base, "material_name": material}) is not None


@pytest.mark.parametrize("value", ["RETENTION POND", "DRAINAGE CANAL", "STORAGE LAGOON", "FIELD TILE", "DETENTION BASIN"])
def test_more_values_that_name_no_water(base, value):
    r = one({**base, "waterbody": value})
    assert r["waterbody_text"] is None and r["farm"]["water_reached"] == "yes"


@pytest.mark.parametrize("value", ["SPRING CREEK", "ERIE CANAL", "MILL POND", "BEAVER BASIN"])
def test_named_counterparts_keep_their_name(base, value):
    assert one({**base, "waterbody": value})["waterbody_text"] == value


def test_a_real_quantity_with_no_units_is_the_figure_alone(recs):
    out, _, _ = recs
    for k in ("2209339", "2300253"):
        r = out[k]
        q = next(a["quantity"] for a in r["raw"]["lines"])
        assert r["farm"]["quantity_as_written"] == q and r["volume_gal"] is None


def test_one_of_two_rows_of_one_material_gone_keeps_its_quantity_and_water(tmp_path, monkeypatch, base):
    a = {**base, "spill_number": "2699902", "quantity": "10.00", "units": "Gallons", "waterbody": "SENECA LAKE"}
    b = {**base, "spill_number": "2699902", "quantity": "20.00", "units": "Gallons"}
    b.pop("waterbody", None)
    d = answer()
    Dataset(monkeypatch, {**d, "rows": d["rows"] + [a, b]})
    run(tmp_path)
    Dataset(monkeypatch, {**d, "rows": d["rows"] + [b]})
    rc, out = run(tmp_path, "2026-12-24T16:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["2699902"]
    assert r["raw"]["earlier_lines"] == [{"row": a, "no_longer_listed_since": "2026-12-24"}]
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "SENECA LAKE"
    assert r["farm"]["quantity_as_written"] == "20.00 Gallons; 10.00 Gallons"
    edited = {**a, "close_date": "2026-12-20T00:00:00.000"}      # the row back, edited: it takes the missing line
    Dataset(monkeypatch, {**d, "rows": d["rows"] + [edited, b]})
    rc, out = run(tmp_path, "2026-12-25T16:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["2699902"]
    assert "earlier_lines" not in r["raw"] and r["raw"]["lines"] == [edited, b]


def test_missing_lines_keeps_the_first_missing_day():
    a = {"material_name": "manure", "quantity": "1"}
    milk = {"material_name": "milk"}
    first = N.missing_lines([a, milk], [], [milk], "2026-12-24T16:00:00Z")
    assert first == [{"row": a, "no_longer_listed_since": "2026-12-24"}]
    assert N.missing_lines([milk], first, [milk], "2026-12-25T16:00:00Z") == first
    assert N.missing_lines([a, milk], [], [a, milk], "2026-12-24T16:00:00Z") == []


@pytest.mark.parametrize("material", ["other  -  strong cow manure odor", "other  -  dairy manure smell",
                                      "other  -  hog farm manure odor complaint"])
def test_a_smell_of_an_animals_manure_is_left_out(base, material):
    a = {**base, "material_name": material, "waterbody": "SENECA LAKE"}
    r, why = N.record(a["spill_number"], {"lines": [a]}, AT)
    assert r is None and why == "manure named only as a smell"


@pytest.mark.parametrize("material", ["other  -  cow manure", "other  -  dairy manure runoff, odor"])
def test_an_animals_manure_with_no_smell_or_a_release_word_is_kept(base, material):
    assert one({**base, "material_name": material}) is not None


def _state_with_waterbody(n_filled: int) -> dict:
    rows = []
    for i in range(12):
        a = {**row_of("2607322"), "spill_number": f"26990{i:02d}"}
        a.pop("waterbody", None)
        if i < n_filled:
            a["waterbody"] = "SENECA LAKE"
        rows.append(a)
    return {"count": len(rows), "spills": len(rows), "fields": answer()["fields"], "rows": rows}


@pytest.mark.parametrize("before,after,taken", [(10, 8, False), (10, 9, True), (9, 0, True), (12, 0, False)])
def test_the_filled_share_at_its_boundaries(before, after, taken):
    state = {}
    N.fold(state, _state_with_waterbody(before), AT)
    saved = copy.deepcopy(state["spills"])
    later = "2026-12-24T16:00:00Z"
    if taken:
        N.fold(state, _state_with_waterbody(after), later)
        assert all(r["last_seen_at"] == later for r in state["spills"].values())
    else:
        with pytest.raises(N.DatasetError, match="waterbody"):
            N.fold(state, _state_with_waterbody(after), later)
        assert state["spills"] == saved


def test_a_state_with_no_filled_counts_still_guards_the_saved_water():
    state = {}
    N.fold(state, _state_with_waterbody(10), AT)
    state["table"].pop("filled")
    with pytest.raises(N.DatasetError, match="waterbody"):
        N.fold(state, _state_with_waterbody(0), "2026-12-24T16:00:00Z")
