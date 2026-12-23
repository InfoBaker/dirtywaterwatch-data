"""KDHE's reported spill locations whose material or KDHE's text names livestock waste (ingest/ks_kdhe_spills_farm.py).
fixtures/ks_kdhe_spills_farm/part1.json and part2.json are real answers of maps.kdhe.ks.gov (2026-12-23) to the reader's
two filter parts, cut to the rows whose spill time is from 1998 on (282 and 23 of 334 and 24 rows, 296 spills; every
field of a row as served), with each telephone number replaced by a dummy of the same form (555-01xx).
Run from pipeline/: python -m pytest tests/test_ks_kdhe_spills_farm.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as SB  # noqa: E402
from ingest import ks_kdhe_spills_farm as K  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ks_kdhe_spills_farm"
PARTS = [str(FIX / "part1.json"), str(FIX / "part2.json")]
AT = "2026-12-23T15:30:00Z"
D = timedelta(days=1)

# the candidates from 2000 that the rule keeps
KEPT = {"KDHE-15778", "KDHE-19332", "KDHE-20883", "KDHE-28243", "KDHE-32462", "41532", "41545", "41562", "43219",
        "43977", "44863", "45099", "46076", "50925", "51153", "51192", "51234", "25-00459", "26-00049"}


def answer(n: int) -> dict:
    return json.loads((FIX / f"part{n}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(K, "http_get", refuse)
    monkeypatch.setattr(K.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    K.fold(state, K.saved_answer(PARTS), AT)
    out, left = K.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, state


def row_of(state: dict, sid: str) -> dict:
    return copy.deepcopy(state["spills"][sid]["row"])


def one(row: dict, **kw) -> dict | None:
    """The record of one row (a copy of a real row with fields changed), or None when it is left out."""
    a = {**row, **kw}
    r, _ = K.record(K.clean(a["SPILL_ID"]), {"row": a, "first_seen_at": AT, "last_seen_at": AT}, AT)
    return r


@pytest.fixture
def base(recs):
    return row_of(recs[2], "51192")


# ---------------------------------------------------------------- the selection

def test_the_fixture_reads_whole_and_keeps_the_candidates_the_audit_keeps(recs):
    out, left, state = recs
    assert set(out) == KEPT
    assert len(state["spills"]) == 296                      # 282 and 23 rows, 9 of them in both parts
    assert sum(left.values()) == 296 - len(KEPT)
    assert left["reported before 2000"] == 5
    assert {k for k in left} <= set(K.REASONS.values())


def test_the_records_from_2023_match_the_measurement_but_one(recs):
    out, _, _ = recs
    got = sorted((r["started_at"][:10], sid) for sid, r in out.items() if r["started_at"] >= "2023")
    # the measurement's list also holds 24-00345 (Laudermann Farms LLC), which names no livestock operation
    # and the rule keeps 50925 (St. Francis Auction Market, a livestock market's "Animal by-product waste")
    assert got == [("2023-05-17", "50925"), ("2023-07-21", "51153"), ("2023-07-26", "51192"), ("2023-08-10", "51234"),
                   ("2024-11-11", "25-00459"), ("2026-02-03", "26-00049")]


@pytest.mark.parametrize("sid,reason", [
    ("24-00345", "waste, wastewater or sewage with no livestock operation named"),     # Laudermann Farms LLC
    ("45730", "waste, wastewater or sewage with no livestock operation named"),        # Prairie Valley Farms
    ("47114", "waste, wastewater or sewage with no livestock operation named"),
    ("43015", "waste, wastewater or sewage with no livestock operation named"),        # Dairy Farmers of America
    ("26-00423", "waste, wastewater or sewage with no livestock operation named"),     # a padded id, a shop's lagoon
    ("KDHE-35414", "rendering or slaughter by-products, blood or processing water"),   # animal waste from slaughter
    ("KDHE-34845", "rendering or slaughter by-products, blood or processing water"),   # cattle process water
    ("42371", "carcasses or live animals"), ("42690", "carcasses or live animals"), ("45093", "carcasses or live animals"),
    ("51468", "another material that is not livestock waste"),                         # hydrostatic test water
    ("42246", "feed, grain or food"), ("44599", "feed, grain or food"),                 # cattle feed, cattle finisher
    ("43520", "fuel, oil or a chemical"), ("26-00433", "fuel, oil or a chemical"),      # diesel at a cattle operation
    ("51467", "animal or vegetable oil, fat or grease"), ("50412", "animal or vegetable oil, fat or grease"),
    ("51497", "feed, grain or food"), ("KDHE-26926", "milk or dairy products")])
def test_the_real_left_out_rows_by_reason(recs, sid, reason):
    _, _, state = recs
    r, why = K.record(sid, state["spills"][sid], AT)
    assert r is None and K.REASONS[why] == reason


@pytest.mark.parametrize("material,cls,discharger,kept", [
    ("Manure", "Other", "Anyone", True),
    ("paunch manure", "others", "Anyone", False),
    ("animal waste", "animal product/waste", "Example Farm", True),
    ("animal waste from slaughter house", "animal product/waste", "Example Trucking", False),
    ("hog waste", "others", "Example Farm", True),
    ("swine waste liquid", "others", "Example Farm", True),
    ("Commercial Sow Lagoon Waste", "Animal by-product waste", "Example, Inc.", True),
    ("feedlot lagoon waste", "contaminated/waste water", "Example", True),
    ("CAFO Wastewater", "Sewage, sanitary/animal", "Example", True),
    ("Livestock Waste (solid)", "Other", "Example", True),
    ("Animal by-product waste", "Animal by-product waste", "Example Feeders", True),
    ("Animal by-product waste", "Animal by-product waste", "Example Trucking LLC", False),
    ("Animal by-product waste", "Animal by-product waste", "Example Farms", False),
    ("Animal by-product waste", "Animal by-product waste", "Example Auction Market", True),
    ("Animal by-product waste", "Animal by-product waste", "Example Sale Barn", True),
    ("Animal by-product waste", "Animal by-product waste", "Example Livestock Market", True),
    ("Animal by-product waste", "Animal by-product waste", "Example Stockyards", True),
    ("Sewage, sanitary/animal", "Sewage, sanitary/animal", "Example Stock Yard", True),
    ("Animal by-product waste", "Animal by-product waste", "Example Farmers' Market", False),
    ("Sewage, sanitary/animal", "Sewage, sanitary/animal", "Example Equipment Auction", False),
    ("Contaminated waste water", "Contaminated waste water", "Example Market", False),
    ("Sewage, sanitary/animal", "Sewage, sanitary/animal", "Example Dairy", True),
    ("Sewage, sanitary/animal", "Sewage, sanitary/animal", "City of Example", False),
    ("Contaminated waste water", "Contaminated waste water", "Dairy Farmers of America", False),
    ("Contaminated waste water", "Contaminated waste water", "Example Feed Yards Inc.", True),
    (None, "Animal by-product waste", "Example Pork", True),
    (None, "Sewage, sanitary/animal", "Example Farms LLC", False),
    ("Hogs in a traffic accident", "Animal by-product waste", "Example Foods", False),
    ("Dead Pigs", "Other", "Example Transportation", False),
    ("Liquid Cattle Feed", "Other", "Example", False),
    ("Diesel Fuel", "Fuels (refined or semi-refined petroleum)", "Example Cattle Co", False),
    ("Beef Tallow", "Animal by-product waste", "Example Feeders", False),
    ("Milk", "Other", "Example Dairy", False),
    ("Blood", "Animal by-product waste", "Example Feeders", False)])
def test_the_selection_both_ways(base, material, cls, discharger, kept):
    combo = f"100 Gallons Unknown Units{material or ''}"
    r = one(base, MATERIAL_COMBO=combo, MATERIAL_TYPE=cls, DISCHARGER=discharger)
    assert (r is not None) == kept, (material, discharger)


def test_kdhes_text_naming_livestock_waste_keeps_a_waste_line_and_its_absence_does_not(base):
    row = {**base, "MATERIAL_COMBO": "100 Gallons Unknown UnitsContaminated waste water",
           "MATERIAL_TYPE": "Contaminated waste water", "DISCHARGER": "Example Co"}
    assert one(row, SPILLER_ACTION_TAKEN="The manure lagoon berm failed.") is not None
    assert one(row, SPILLER_ACTION_TAKEN="The plant's tank failed.") is None


@pytest.mark.parametrize("material,cls,action,kept", [
    ("Diesel from a manure truck", "Fuels (refined or semi-refined petroleum)", "", False),
    ("Manure from a manure truck", "Other", "", True),
    ("Unknown liquid", "Other", "Manure spilled into Example Creek.", True),
    ("Unknown liquid", "Other", "No manure was involved; it was rinse water.", False),
    ("Unknown liquid", "Other", "The diesel tank of the manure spreader leaked.", False),
    ("Hydrostatic Test Water", "Other", "Clean well water. A release form went to the CAFO program.", False),
    ("Contaminated waste water", "Contaminated waste water", "Cattle waste spilled from the pen.", True),
    ("Contaminated waste water", "Contaminated waste water", "The plant's tank failed.", False),
    ("Unknown liquid", "Other", "The feedlot reported diesel entering Oak Creek.", False),
    ("Contaminated waste water", "Contaminated waste water", "The feedlot reported the spill.", False),
    ("Dog manure", "Other", "", False),
    ("Unknown liquid", "Other", "Feedlot runoff reached the ditch.", True)])
def test_kdhes_own_words_keep_a_line_of_another_or_no_named_material_both_ways(base, material, cls, action, kept):
    r = one(base, MATERIAL_COMBO=f"100 Gallons Unknown Units{material}", MATERIAL_TYPE=cls, DISCHARGER="Example Co",
            SPILLER_ACTION_TAKEN=action, OTHER_SOURCE="", OTHER_CAUSE="")
    assert (r is not None) == kept, (material, action)


def test_a_denied_operation_word_names_no_operation(base):
    row = {**base, "MATERIAL_COMBO": "100 Gallons Unknown UnitsContaminated waste water",
           "MATERIAL_TYPE": "Contaminated waste water", "DISCHARGER": "Example Co", "SPILLER_ACTION_TAKEN": ""}
    assert one(row, OTHER_SOURCE="No cattle waste spilled.") is None
    assert one(row, OTHER_SOURCE="Cattle pen runoff") is not None


def test_a_spill_with_a_farm_line_keeps_its_other_lines_as_written(recs):
    out, _, _ = recs
    r = out["26-00049"]
    assert r["material"] == "5 Gallons Unknown UnitsDiesel Fuel; 30000 Pounds Unknown UnitsLivestock Waste (solid)"
    assert r["farm"]["material_as_written"] == "Livestock Waste (solid)"
    assert r["raw"]["other_lines"] == ["5 Gallons Unknown UnitsDiesel Fuel"]


def test_a_spill_before_2000_is_left_out_and_one_reported_from_2000_is_read(base):
    old = 946684800000 + 6 * 3600 * 1000 - 60_000          # 1999-12-31 23:59 Central
    assert one(base, INCIDENT_DATE=old - 3_600_000, SPILL_DATE=old) is None
    assert one(base, INCIDENT_DATE=old + 120_000, SPILL_DATE=old + 3_600_000) is not None
    r = one(base, INCIDENT_DATE=old, SPILL_DATE=old + 3_600_000)         # spilled in 1999, reported in 2000
    assert r is not None and r["started_at"] == "1999-12-31T23:59:00-06:00"
    r = one(base, INCIDENT_DATE=old - 14 * 365 * 86_400_000, SPILL_DATE=1452520800000)   # a mistyped spill year
    assert r is not None and r["reported_at"].startswith("2016-01-11")
    assert one(base, INCIDENT_DATE=None, SPILL_DATE=old) is None


def test_a_spill_time_after_the_report_time_is_kept_as_given_with_a_note(base):
    r = one(base, INCIDENT_DATE=1690611300000 + 3_600_000)
    assert r["started_at"] == "2023-07-29T02:15:00-05:00" and r["reported_at"] == "2023-07-29T01:15:00-05:00"
    assert "later than its reported time" in r["raw"]["time_order_note"]
    assert "time_order_note" not in one(base)["raw"]


# ---------------------------------------------------------------- times

def test_kdhes_spill_time_is_the_start_and_its_reported_time_the_report(recs):
    out, _, _ = recs
    r = out["51192"]                                        # KDHE's report: Spill 07/26/23 5:01 AM, Reported 07/29/2023
    assert r["started_at"] == "2023-07-26T05:01:00-05:00" and r["reported_at"] == "2023-07-29T01:15:00-05:00"
    assert r["time_precision"] == "minute" and r["raw"]["started_basis"] == "spill"
    assert r["ended_at"] is None and r["raw"]["time_zone"] == "America/Chicago"
    assert out["KDHE-28243"]["started_at"] == "2004-07-15T16:00:00-05:00"     # standard and daylight time
    assert out["26-00049"]["started_at"] == "2026-02-03T20:30:00-06:00"


def test_midnight_is_a_date_and_seconds_are_not_kept(base):
    midnight = 1690347600000                                # 2023-07-26 00:00 Central
    r = one(base, INCIDENT_DATE=midnight)
    assert r["started_at"] == "2023-07-26T00:00:00-05:00" and r["time_precision"] == "day"
    r = one(base, INCIDENT_DATE=midnight + 3_723_000)       # 01:02:03
    assert r["started_at"] == "2023-07-26T01:02:00-05:00" and r["time_precision"] == "minute"


def test_a_time_with_seconds_keeps_them_in_raw(base):
    r = one(base, INCIDENT_DATE=1690351323000)              # 01:02:03 Central
    assert r["started_at"] == "2023-07-26T01:02:00-05:00"
    assert r["raw"]["times_to_the_second"] == {"spill": "2023-07-26T01:02:03-05:00"}
    assert "times_to_the_second" not in one(base)["raw"]


def test_the_case_closure_is_never_an_end_and_a_mistyped_year_reads_as_no_date(recs, base):
    out, _, _ = recs
    r = out["46076"]
    assert r["ended_at"] is None and r["raw"]["case"]["closed"] == "2019-09-09T16:15:00-05:00"
    r = one(base, CLOSED_DATE=-57571927764000)
    assert r["raw"]["case"]["closed"] is None and r["raw"]["row"]["CLOSED_DATE"] == -57571927764000
    r = one(base, INCIDENT_DATE=None)
    assert r["started_at"] is None and r["raw"]["start_note"] and r["time_precision"] == "minute"


# ---------------------------------------------------------------- quantity

@pytest.mark.parametrize("combo,quantity,gal,text", [
    ("150000 Gallons Unknown UnitsManure", "150000 Gallons", 150000, "150,000 gallons"),
    ("3000000 gallons of FEEDLOT WASTEWATER", "3000000 gallons", 3000000, "3,000,000 gallons"),
    ("1111111 Gallons Unknown UnitsManure", None, None, None),
    ("111111 Gallons Unknown UnitsManure", None, None, None),
    ("11111 Gallons Unknown UnitsManure", None, None, None),
    ("0.1111111 Gallons Unknown UnitsManure", None, None, None),
    ("1111111.00 Gallons Unknown UnitsManure", None, None, None),
    ("1111.11 Pounds Unknown UnitsManure", "1111.11 Pounds", None, None),
    ("111111.000 Gallons Unknown UnitsManure", None, None, None),
    ("0 Gallons Unknown UnitsManure", None, None, None),
    ("pounds of hog waste", None, None, None),
    ("1111 Gallons Unknown UnitsManure", "1111 Gallons", 1111, "1,111 gallons"),
    ("30000 Pounds Unknown UnitsManure", "30000 Pounds", None, None),
    ("2.5 Gallons Unknown UnitsManure", "2.5 Gallons", 2.5, "2.5 gallons")])
def test_the_quantity_as_written_and_kdhes_placeholders(base, combo, quantity, gal, text):
    r = one(base, MATERIAL_COMBO=combo, MATERIAL_TYPE="Other")
    assert r["farm"].get("quantity_as_written") == quantity and r["volume_gal"] == gal and r["volume_text"] == text
    if quantity is None and "11111" in combo:
        assert "placeholder" in r["raw"]["quantity_note"]


# ---------------------------------------------------------------- water

@pytest.mark.parametrize("medium,other,answer", [
    (" Soil, Water", "", "yes"), ("Water", "", "yes"), ("soil,surface water", None, "yes"),
    ("Groundwater, Soil", "", "not stated"), (" Soil", "", "not stated"), ("Air", "", "not stated"),
    ("Other,Soil (Other: Surface Water at Lake Shawnee)", "Surface Water at Lake Shawnee", "yes"),
    (" Other, Soil (Other: Soil, Dry Rock Stream Bed)", "Soil, Dry Rock Stream Bed", "not stated"),
    ("Other: Water in dispenser containment", "", "yes"),
    ("Other,Soil (Other: Possible Impact to Adjacent Stream)", "Possible Impact to Adjacent Stream", "not stated"),
    ("ground water,soil", None, "not stated")])
def test_water_reached_from_the_medium_never_a_no_from_soil(base, medium, other, answer):
    r = one(base, MEDIUM_AFFECTED=medium, OTHER_MEDIUM=other, SPILLER_ACTION_TAKEN="", CLEANUP_METHOD="")
    assert r["farm"]["water_reached"] == answer, medium
    if answer == "yes":
        assert r["farm"]["water_reached_words"].startswith(("MEDIUM_AFFECTED: ", "OTHER_MEDIUM: "))
        assert r["raw"]["reached_water"] is True
    else:
        assert "reached_water" not in r["raw"]


def test_the_real_yes_answers_quote_the_medium(recs):
    out, _, _ = recs
    assert {sid for sid, r in out.items() if r["farm"]["water_reached"] == "yes"} == {
        "KDHE-15778", "KDHE-20883", "KDHE-32462", "41532", "41545", "41562", "46076", "51153"}
    assert out["51153"]["farm"]["water_reached_words"] == 'MEDIUM_AFFECTED: " Soil, Water"'
    assert out["51192"]["farm"]["water_reached"] == "not stated"        # soil and a dry rock stream bed


def test_kdhes_text_decides_with_no_water_medium_and_the_medium_decides_first(base):
    r = one(base, MEDIUM_AFFECTED=" Soil", OTHER_MEDIUM="", SPILLER_ACTION_TAKEN="The manure did not reach any "
            "surface water.")
    assert r["farm"]["water_reached"] == "no" and r["raw"]["reached_water"] is False
    assert r["raw"]["_no_water_reason"].startswith("KDHE's text says")
    r = one(base, MEDIUM_AFFECTED=" Soil", OTHER_MEDIUM="", SPILLER_ACTION_TAKEN="Manure entered Example Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"
    r = one(base, MEDIUM_AFFECTED=" Soil, Water", OTHER_MEDIUM="", SPILLER_ACTION_TAKEN="No waterways were impacted.")
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["water_reached_words"] == 'MEDIUM_AFFECTED: " Soil, Water"'
    assert r["raw"]["_water_words"] == "No waterways were impacted"
    r = one(base, MEDIUM_AFFECTED="Water", OTHER_MEDIUM="", SPILLER_ACTION_TAKEN="Manure entered Example Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"
    r = one(base, MEDIUM_AFFECTED=" Soil", OTHER_MEDIUM="", SPILLER_ACTION_TAKEN="Manure entered the tile intake.")
    assert r["farm"]["water_reached"] == "not stated" and r["farm"]["drain_entered_words"]
    r = one(base, MEDIUM_AFFECTED="Water", OTHER_MEDIUM="",
            SPILLER_ACTION_TAKEN="Manure entered the storm drain and reached Oak Creek.")
    assert r["farm"]["water_reached"] == "yes" and "storm drain" in r["farm"]["drain_entered_words"]


def test_the_water_name_as_written_and_na_names_nothing(recs, base):
    out, _, _ = recs
    assert out["KDHE-19332"]["waterbody_text"] == "Nemaha River"
    assert out["KDHE-19332"]["farm"]["water_reached"] == "not stated"
    for v in ("NA", "N/A", "None", "", None, "Unknown"):
        r = one(base, WATER_WAY_NAME=v)
        assert r["waterbody_text"] is None and r["farm"]["water_reached"] != "no"


# ---------------------------------------------------------------- the rest of the record

def test_the_agency_record_its_operation_cause_and_animal(recs):
    out, _, _ = recs
    assert all(r["farm"]["record_kind"] == "agency_record" and r["event_type"] == "farm_release"
               and r["status"] == "unknown" for r in out.values())
    r = out["51192"]
    assert r["farm"]["facility_as_written"] == "Pro Max, Inc." and r["farm"]["cause_as_written"] == "Equipment Failure"
    assert r["farm"]["animal"] == "swine" and "Commercial Sow Lagoon Waste" in r["farm"]["animal_basis"]
    assert out["51153"]["farm"]["animal"] == "cattle" and "Spandet Dairy" in out["51153"]["farm"]["animal_basis"]
    assert out["51234"]["farm"]["animal"] == "poultry"
    assert out["26-00049"]["farm"]["animal"] == "not stated"
    assert r["raw"]["county"] == "Butler County" and r["raw"]["case"]["status"] == "Referred"


def test_the_point_as_given_with_zero_far_and_outside_points_none(recs, base):
    out, _, _ = recs
    assert out["51192"]["lat"] is None and out["51192"]["raw"]["_coords_rejected"] == [0.0, 0.0]
    assert out["43219"]["lat"] is None and "outside Morton County" in out["43219"]["raw"]["_coords_rejected_reason"]
    assert out["41562"]["lat"] == 37.990254 and out["41562"]["coord_source"] == "source"   # 0.8 km over the line
    r = one(base, LATITUDE=39.211599, LONGITUDE=-97.228544, COUNTY="Clay")
    assert (r["lat"], r["lon"]) == (39.211599, -97.228544)
    for lat, lon in ((41.5, -97.2), (39.05, -94.59), (39.0, -102.2)):       # Nebraska, Missouri, Colorado
        r = one(base, LATITUDE=lat, LONGITUDE=lon, COUNTY="Clay")
        assert r["lat"] is None and "outside Kansas" in r["raw"]["_coords_rejected_reason"], (lat, lon)


def test_no_point_when_the_county_outlines_cannot_be_read(base, monkeypatch):
    def broken(*a, **k):
        raise OSError("no file")
    monkeypatch.setattr(K.zones, "ks_point_county", broken)
    r = one(base, LATITUDE=39.05, LONGITUDE=-94.59, COUNTY="Wyandotte")
    assert r["lat"] is None and "could not be read" in r["raw"]["_coords_rejected_reason"]


def test_the_link_opens_the_spill_and_the_detail_report_stays_in_the_row(recs):
    out, _, _ = recs
    r = out["51192"]
    assert r["source_url"] == f"{K.LAYER}/query?where=SPILL_ID%3D%2751192%27&outFields=*&f=html"
    assert "esriuk" not in r["source_url"] and "esriuk" in r["raw"]["row"]["DETAIL_REPORT"]


# ---------------------------------------------------------------- whole answers, saved records

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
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


class Layer:
    """The layer's answers to the reader's own requests (by part), each one counted."""

    def __init__(self, monkeypatch, parts=None, counts=None):
        self.parts = parts if parts is not None else [answer(1), answer(2)]
        self.counts, self.seen = counts, []

        def get(url, *, params, **kw):
            assert url == f"{K.LAYER}/query" and kw.get("stream") is True and kw.get("allow_redirects") is False
            n = K.PARTS.index(params["where"])
            feats = self.parts[n].get("features") or []
            if params.get("returnCountOnly") == "true":
                self.seen.append(f"count{n + 1}")
                c = self.counts[n] if self.counts is not None else len(feats)
                return Resp(json.dumps({"count": c}).encode())
            off, size = int(params["resultOffset"]), int(params["resultRecordCount"])
            self.seen.append(f"rows{n + 1}@{off}")
            page = dict(self.parts[n], features=feats[off:off + size])
            return Resp(json.dumps(page).encode())
        monkeypatch.setattr(K, "http_get", get)


def run(tmp_path, at=AT, clock=None):
    out = tmp_path / "out.json"
    rc = K.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out),
                 "--raw-dir", str(tmp_path / "raw")], clock=clock)
    return rc, json.loads(out.read_text())


def test_a_daily_read_makes_four_requests_and_the_hours_between_none(tmp_path, monkeypatch):
    t = Layer(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and t.seen == ["count1", "rows1@0", "count2", "rows2@0"]
    assert d["meta"]["requests"] == 4 and len(d["records"]) == len(KEPT)
    first = {r["event_id"] for r in d["records"]}
    rc, d = run(tmp_path, "2026-12-24T10:00:00Z")               # 18.5 hours on: not due
    assert len(t.seen) == 4 and d["meta"]["requests"] == 0 and {r["event_id"] for r in d["records"]} == first
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")               # 20.5 hours on: read again, no duplicate, no loss
    assert len(t.seen) == 8 and d["ok"] is True and {r["event_id"] for r in d["records"]} == first


def test_a_part_larger_than_a_page_is_read_to_its_end(tmp_path, monkeypatch):
    t = Layer(monkeypatch)
    monkeypatch.setattr(K, "PAGE", 100)
    rc, d = run(tmp_path)
    assert t.seen == ["count1", "rows1@0", "rows1@100", "rows1@200", "count2", "rows2@0"]
    assert d["ok"] is True and len(d["records"]) == len(KEPT)


def test_the_run_stops_asking_at_its_25_minute_limit(tmp_path, monkeypatch):
    assert K.RUN_WALL_S == 25 * 60
    t = Layer(monkeypatch)

    class Late:
        def __init__(self):
            self.calls = 0

        def now(self):
            self.calls += 1
            return 0 if self.calls <= 2 else K.RUN_WALL_S + 1
    rc, d = run(tmp_path, clock=Late())
    assert t.seen == ["count1", "rows1@0"] and d["ok"] is False and "limit" in d["error"]
    assert json.loads((tmp_path / "s.json").read_text())["layer"]["last_failure"]


def _cut(d, n):
    d = copy.deepcopy(d)
    d["features"] = d["features"][:n]
    return d


def _bad(field, value):
    def f(d):
        d = copy.deepcopy(d)
        d["features"][-1]["attributes"][field] = value
        return d
    return f


def _text_as_object(d):
    d = copy.deepcopy(d)
    d["features"][-1]["attributes"]["MATERIAL_COMBO"] = {"unexpected": "format"}
    return d


def _point_as_text(d):
    d = copy.deepcopy(d)
    d["features"][-1]["attributes"]["LATITUDE"] = "39.1"
    return d


def _dropped_field(d):
    d = copy.deepcopy(d)
    d["fields"] = [f for f in d["fields"] if f["name"] != "MEDIUM_AFFECTED"]
    return d


def _repeat(d):
    d = copy.deepcopy(d)
    d["features"].append(copy.deepcopy(d["features"][0]))
    return d


@pytest.mark.parametrize("what,part1,counts", [
    ("fewer rows than counted", lambda d: d, [400, 24]),
    ("more rows than counted", lambda d: d, [100, 24]),
    ("no count", lambda d: d, ["x", 24]),
    ("a date as text", _bad("SPILL_DATE", "1690611300000"), None),
    ("no SPILL_ID", _bad("SPILL_ID", "  "), None),
    ("a field dropped from the layer", _dropped_field, None),
    ("a text field as an object", _text_as_object, None),
    ("a point as text", _point_as_text, None),
    ("a point that is no number", lambda d: _bad("LATITUDE", float("inf"))(d), None),
    ("a repeated object id", _repeat, None)])
def test_a_failed_short_or_relaid_answer_keeps_the_saved_records(tmp_path, monkeypatch, what, part1, counts):
    Layer(monkeypatch)
    rc, good = run(tmp_path)
    assert good["ok"] is True
    Layer(monkeypatch, [part1(answer(1)), answer(2)], counts)
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")
    assert d["ok"] is False, what
    assert {r["event_id"] for r in d["records"]} == {r["event_id"] for r in good["records"]}, what
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"]), what
    state = json.loads((tmp_path / "s.json").read_text())
    assert state["layer"]["last_failure"]["at"] == "2026-12-24T12:00:00Z"


def test_a_first_read_that_fails_writes_no_records_and_fails(tmp_path, monkeypatch):
    Layer(monkeypatch, [_cut(answer(1), 0), _cut(answer(2), 0)])
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and d["records"] == []


def test_a_read_under_nine_tenths_is_refused_and_a_few_rows_short_is_taken(tmp_path, monkeypatch):
    Layer(monkeypatch)
    run(tmp_path)
    Layer(monkeypatch, [_cut(answer(1), 240), answer(2)])      # 255 of 296 candidates: under nine tenths
    rc, d = run(tmp_path, "2026-12-24T12:00:00Z")
    assert d["ok"] is False and len(d["records"]) == len(KEPT)
    p1 = answer(1)
    kept_rows = [f for f in p1["features"] if K.clean(f["attributes"]["SPILL_ID"]) in KEPT]
    gone = K.clean(kept_rows[-1]["attributes"]["SPILL_ID"])
    p1["features"] = [f for f in p1["features"] if K.clean(f["attributes"]["SPILL_ID"]) != gone]
    Layer(monkeypatch, [p1, answer(2)])
    rc, d = run(tmp_path, "2026-12-25T09:00:00Z")
    assert d["ok"] is True
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert set(recs) == KEPT and recs[gone]["raw"]["no_longer_listed_since"] == "2026-12-25"
    assert recs[gone]["raw"]["last_seen_in_source"] == "2026-12-23" and d["meta"]["no_longer_listed"] == [gone]
    Layer(monkeypatch)
    rc, d = run(tmp_path, "2026-12-26T09:00:00Z")
    assert not any(r["raw"].get("no_longer_listed_since") for r in d["records"])


def test_a_redirect_an_oversized_or_unreadable_answer_is_a_failed_read(monkeypatch):
    for resp in (Resp(b"", 302, redirect=True), Resp(b"{}", headers={"Content-Length": str(K.MAX_BYTES + 1)}),
                 Resp(b"x" * 10), Resp(b"[1]"), Resp(b"", 503), Resp(b'{"error": {"message": "secret text"}}')):
        monkeypatch.setattr(K, "http_get", lambda url, **kw: resp)
        with pytest.raises(Exception) as e:
            K.read_layer(K.Requests(None), K.Clock())
        assert "x" * 10 not in str(e.value) and "secret text" not in str(e.value)
    monkeypatch.setattr(K, "MAX_BYTES", 100)
    monkeypatch.setattr(K, "http_get", lambda url, **kw: Resp(b"{" + b" " * 200 + b"}"))
    with pytest.raises(K.LayerError, match="passed 100 bytes"):
        K.read_layer(K.Requests(None), K.Clock())


def test_each_filter_part_stays_well_under_the_hosts_limit_on_a_query():
    from urllib.parse import urlencode
    for where in K.PARTS:
        q = urlencode({"where": where, "outFields": "*", "outSR": "4326", "orderByFields": "objectid",
                       "returnGeometry": "true", "resultOffset": "0", "resultRecordCount": "5000", "f": "json"})
        assert len(q) < 5000
    words = " ".join(K.PARTS)
    assert all(f"UPPER({f}) LIKE '%{w}%'" in words for f in K.FIELDS for w in K.WORDS)


# ---------------------------------------------------------------- the status build

def build(records, monkeypatch):
    monkeypatch.setattr(SB, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return SB.build(now=NOW, write=False, state_outlines=_ma(), **w)


def test_status_a_yes_on_a_named_water_takes_the_farm_caution(recs, monkeypatch):
    out, _, _ = recs
    r = copy.deepcopy(out["46076"])
    r.update(started_at=iso(NOW - 2 * D), reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"],
             water_match="name", lat=None, lon=None)
    r["raw"] = {**r["raw"], "state": "MA"}
    st, hist = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_the_law_entry_the_register_row_and_the_step_list_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{K.SOURCE_ID}.yaml").read_text()
    assert f'id: "{K.SOURCE_ID}"' in src and 'event_types: ["farm_release"]' in src and 'states: ["KS"]' in src
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert K.SOURCE_ID in law["KS"]["read_by_site"]
    reg = json.loads((root / "data" / "notice-channels" / "ks.json").read_text())
    rows = reg["channels"] if isinstance(reg, dict) else reg
    assert any(K.SOURCE_ID in (r.get("sources") or []) for r in rows)
    assert "ks_kdhe_spills_farm (KDHE's reported spills" in (root / "Makefile").read_text()
