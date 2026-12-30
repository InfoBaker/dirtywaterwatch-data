"""Ohio EPA's spill cases with a manure product (ingest/oh_epa_spills_manure.py): farm waste releases from the
Spills2_OpenData layers. The files in fixtures/oh_epa_spills_manure/ are real answers of geo.epa.ohio.gov (2026-12-21),
whole: each layer's rows for UPPER(reportedproduct) LIKE '%MANURE%' (35 and 292), its count for the same clause, and
the other product lines of the cases those rows belong to (1 and 11). The layers hold no telephone number or e-mail
address. Run from pipeline/: python -m pytest tests/test_oh_epa_spills_manure.py -q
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
from ingest import oh_epa_spills_manure as O  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, H, ev, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import FAR, _ma, queued  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "oh_epa_spills_manure"
AT = "2026-12-21T21:00:00Z"
D = timedelta(days=1)


def load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError(f"no network in tests: {a}")
    monkeypatch.setattr(O, "http_get", refuse)
    monkeypatch.setattr(O.requests, "post", refuse)
    monkeypatch.setattr(O.time, "sleep", lambda s: None)


def answers() -> dict:
    out = {L: {"count": load(f"layer{L}-count.json"), "rows": load(f"layer{L}-rows.json"),
               "other": load(f"layer{L}-other.json")} for L in O.LAYERS}
    for L in O.LAYERS:
        out[L]["other_count"] = {"count": len(out[L]["other"]["features"])}
    return out


class Service:
    """The layers' answers, served by the reader's own get_query and post_query, every request counted."""

    def __init__(self, monkeypatch, data=None):
        self.data, self.seen = data or answers(), []

        def get(layer, params, counter, service=O.SERVICE):
            O.take(counter)
            kind = "count" if params.get("returnCountOnly") == "true" else "rows"
            layer = layer if service == O.SERVICE else "sib"
            self.seen.append((layer, kind))
            assert params["where"] == O.WHERE
            got = self.data[layer][kind]
            if isinstance(got, Exception):
                raise got
            return copy.deepcopy(got)

        def post(layer, data, counter, session=None, service=O.SERVICE):
            O.take(counter)
            kind = "other_count" if data.get("returnCountOnly") == "true" else "other"
            layer = layer if service == O.SERVICE else "sib"
            self.seen.append((layer, kind))
            assert data["where"].startswith("casenumber IN ('") and data["where"].endswith(f"AND NOT ({O.WHERE})")
            got = self.data[layer][kind]
            if isinstance(got, Exception):
                raise got
            return copy.deepcopy(got)
        monkeypatch.setattr(O, "get_query", get)
        monkeypatch.setattr(O, "post_query", post)


SEWER_IDS = ["oh-epa-spills-opendata:2607EPA0001310", "oh-epa-spills-opendata:2212EPA0001854"]


def sewage_file(tmp_path, ids=SEWER_IDS) -> Path:
    p = tmp_path / "sewage.json"
    p.write_text(json.dumps({"source_id": "oh-epa-spills-opendata", "ok": True,
                             "records": [{"event_id": i} for i in ids]}))
    return p


def run(tmp_path, at=AT, sewage=None):
    if sewage is None:
        sewage = sewage_file(tmp_path)
    args = ["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "e.json"),
            "--raw-dir", str(tmp_path / "raw"), "--sewage-events", str(sewage)]
    code = O.main(args)
    return code, json.loads((tmp_path / "e.json").read_text())


@pytest.fixture(scope="module")
def recs():
    st: dict = {}
    for L in O.LAYERS:
        O.fold_layer(st, L, {"count": load(f"layer{L}-count.json")["count"],
                             "rows": load(f"layer{L}-rows.json")["features"],
                             "other": load(f"layer{L}-other.json")["features"]}, AT)
    out, left = O.records(st, AT, set(SEWER_IDS))
    return {r["source_record_id"]: r for r in out}, left, st


# ---------------------------------------------------------------- the records

def test_one_record_per_case_and_the_left_out_classes_counted(recs):
    by, left, st = recs
    assert len(st["cases"]) == 314 and len(by) == 289
    assert left == {"Ohio EPA's finding: food products or wastes": 2,
                    "Ohio EPA's finding: no spill, no release or no evidence": 15,
                    "Ohio EPA's finding: sewage": 1, "an odour call (AIR ODOR MANURE)": 7}
    assert sum(1 for r in by.values() if r["reported_at"].startswith("2026")) == 30
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" and r["started_at"] is None
               and r["ended_at"] is None and r["farm"]["record_kind"] == "agency_record" for r in by.values())
    assert all("facility_as_written" not in r["farm"] and "cause_as_written" not in r["farm"] for r in by.values())


def test_a_case_with_three_manure_lines_is_one_record_listing_each(recs):
    r = recs[0]["2307EPA0001293"]
    assert r["event_id"] == "oh-epa-spills-manure:2307EPA0001293"
    assert [x["reportedproduct"] for x in r["raw"]["lines"]] == ["MANURE NOS (NOT SPECIFIED)"] * 3
    assert r["raw"]["findings"] == ["Other", "Sewage", "Manure"]      # one line says sewage: the others keep it
    assert r["material"] == "MANURE NOS (NOT SPECIFIED)" and r["waterbody_text"] == "Little Bear Creek"


def test_the_findings_leave_out_and_keep_in_both_directions(recs):
    by, _, _ = recs
    for gone in ("2610EPA0002017", "2502EPA0000189", "2611EPA0002093", "2508EPA0001396", "2005EPA0000680"):
        assert gone not in by                       # no spill, food products or wastes, sewage
    for kept, finding in (("2611EPA0002198", "Manure"), ("2608EPA0001404", "Other"), ("2408EPA0001440", "Leachate"),
                          ("2310EPA0001751", "Unknown/Undetermined"), ("1907EPA0001286", None),
                          ("2205EPA0000714", "Crude Oil")):
        assert finding in by[kept]["raw"]["findings"], kept
    # Sewage and Leachate on two lines of one case: not every line is a finding that leaves it out
    assert by["2601EPA0000012"]["raw"]["findings"] == ["Sewage", "Leachate"]
    # the odour call alone is left out; beside a manure line it is listed among the case's other products
    assert "2603EPA0000536" not in by and "2106EPA0000913" not in by
    r = by["2104EPA0000551"]
    assert "AIR ODOR MANURE" in r["material"] and "AIR ODOR MANURE" not in r["farm"]["material_as_written"]


def test_left_out_reason_reads_every_manure_line():
    def row(product, finding):
        return {"attributes": {"reportedproduct": product.ljust(75), "recovproducttype": finding}}
    nospill = "No Spill/No release/No Evidence"
    assert O.left_out_reason([row("MANURE DAIRY", nospill)], []) == "Ohio EPA's finding: no spill, no release or no evidence"
    assert O.left_out_reason([row("MANURE DAIRY", nospill), row("MANURE DAIRY", "Manure")], []) is None
    assert O.left_out_reason([row("MANURE DAIRY", nospill), row("MANURE DAIRY", "NULL")], []) is None
    assert O.left_out_reason([row("MANURE DAIRY", "Sewage  "), row("MANURE SWINE", "Food Products / Wastes")], []) == \
        "Ohio EPA's finding: sewage; Ohio EPA's finding: food products or wastes"
    assert O.left_out_reason([], [row("AIR ODOR MANURE", "Manure")]) == "an odour call (AIR ODOR MANURE)"
    for kept in ("Manure", "Other", "Leachate", "Unknown/Undetermined", None, "", "NULL"):
        assert O.left_out_reason([row("MANURE DAIRY", kept)], []) is None


def test_the_animal_from_the_coded_product(recs):
    by, _, _ = recs
    for case, animal in (("2611EPA0002142", "cattle"), ("2611EPA0002150", "swine"), ("2610EPA0001914", "poultry"),
                         ("1804EPA0000774", "poultry"), ("2302EPA0000253", "not stated"),
                         ("2611EPA0002198", "not stated"), ("2405EPA0000839", "mixed")):
        assert by[case]["farm"]["animal"] == animal, case
    r = by["2302EPA0000253"]
    assert r["farm"]["material_as_written"] == "MANURE HORSE"
    assert r["farm"]["animal_basis"] == 'the reported product (REPORTED PRODUCT): "MANURE HORSE"'
    assert O.animal_from(["MANURE DAIRY", "MANURE NOS (NOT SPECIFIED)"])[0] == "cattle"
    assert O.animal_from(["MANURE CATTLE", "MANURE DAIRY"])[0] == "cattle"
    assert O.animal_from(["MANURE SWINE", "MANURE TURKEY"])[0] == "mixed"


def test_quantity_only_for_an_amount_above_zero_with_a_unit(recs):
    by, _, _ = recs
    r = by["2310EPA0001749"]
    assert r["farm"]["quantity_as_written"] == "6500 GAL" and r["volume_gal"] == 6500
    assert r["volume_text"] == "6,500 gallons" and r["estimate_flag"] == "estimated"
    t = by["2603EPA0000328"]
    assert t["farm"]["quantity_as_written"] == "4 TON" and t["volume_gal"] is None and t["volume_text"] is None
    assert by["2202EPA0000185"]["farm"]["quantity_as_written"] == "3 ACRE"
    none = by["2611EPA0002198"]                      # 0 UNK
    assert "quantity_as_written" not in none["farm"] and none["volume_gal"] is None
    assert none["estimate_flag"] == "unknown"
    assert "quantity_as_written" not in by["2611EPA0002150"]["farm"]          # 0 and the text "NULL"
    rec = by["2610EPA0001985"]
    assert rec["farm"]["quantity_as_written"] == "1000 GAL" and rec["farm"]["recovered_as_written"] == "600 GAL"
    assert "recovered_as_written" not in by["2611EPA0002150"]["farm"]         # 0 UNK recovered
    assert O.quantity([{"attributes": {"reportedamount": 2.5, "reporteduom": "GAL "}}]) == \
        {"quantity_as_written": "2.5 GAL", "volume_gal": 2.5, "volume_text": "2.5 gallons"}


def test_the_waterway_names_a_water_and_never_says_it_was_reached(recs):
    by, _, _ = recs
    named = by["2104EPA0000573"]
    assert named["waterbody_text"] == "Middle Fork Sugar Creek"
    assert named["raw"]["waterway"] == "38 - Middle Fork Sugar Creek"            # the prefix stays in raw
    assert named["farm"]["water_reached"] == "not stated" and "reached_water" not in named["raw"]
    assert "water_reached_words" not in named["farm"]
    assert named["raw"]["waterway_note"].startswith("the layer's waterway field (WATERWAY) names this water")
    assert by["2603EPA0000282"]["waterbody_text"] == "Town Creek"
    un = by["2611EPA0002150"]
    assert un["waterbody_text"] is None and un["raw"]["waterway"] == "99 - UNNAMED"
    assert un["raw"]["waterway_note"] == "the layer's waterway field reads '99 - UNNAMED': a water with no name"
    assert by["2212EPA0001854"]["waterbody_text"] is None and by["2212EPA0001854"]["raw"]["waterway"] == "UNNAMED"
    null = by["2611EPA0002198"]
    assert null["waterbody_text"] is None and null["raw"]["waterway"] is None
    assert null["raw"]["waterway_note"] == "the layer's waterway field is empty (NULL)"
    assert {r["farm"]["water_reached"] for r in by.values()} == {"not stated"}
    assert sum(1 for r in by.values() if r["waterbody_text"]) == 60


def test_the_point_as_given_and_what_the_source_says_of_it(recs):
    r = recs[0]["2611EPA0002198"]
    assert (r["lat"], r["lon"], r["coord_source"]) == (40.815852, -84.415704, "source")
    assert '"the location"' in r["raw"]["point_basis"] and "does not say whether" in r["raw"]["point_basis"]
    assert r["raw"]["lines"][0]["_geometry"] == {"x": -84.41570399999995, "y": 40.81585200000006}
    assert r["raw"]["county"] == "Van Wert" and r["raw"]["city_twn"] == "81/WASHINGTON TWP"
    assert r["raw"]["state"] == "OH" and r["raw"]["district"] == "NWDO"


def test_the_report_time_is_the_wall_clock_of_the_call_and_no_start(recs):
    by, _, _ = recs
    r = by["2611EPA0002198"]
    assert r["reported_at"] == "2026-11-25T21:36:00-05:00" and r["time_precision"] == "minute"
    assert r["raw"]["reporteddate_ms"] == 1795642560000 and r["raw"]["time_zone"] == "America/New_York"
    assert r["raw"]["time_note"].startswith("The service gives no time zone for REPORTED DATE.")
    assert "started_basis" not in r["raw"] and r["started_at"] is None
    assert by["2303EPA0000345"]["time_precision"] == "day"          # a value at midnight exactly is a date


def test_a_fish_kill_product_line_and_the_other_products_as_written(recs):
    by, _, st = recs
    r = by["2104EPA0000573"]
    assert r["farm"]["fish_kill"] is True and r["material"] == "MANURE NOS (NOT SPECIFIED); FISH KILL"
    assert r["raw"]["fish_kill_basis"] == "a product line of the case is FISH KILL"
    assert [x["reportedproduct"] for x in r["raw"]["other_lines"]] == ["FISH KILL"]
    assert "fish_kill" not in by["2611EPA0002198"]["farm"]                     # says nothing of fish: absent
    assert by["2310EPA0001751"]["material"] == "MANURE DAIRY; MATERIAL UNKNOWN"
    assert O.other_products(st)["MILK"] == 1


def test_a_case_the_sewage_reader_also_publishes_is_its_duplicate(recs):
    by, _, _ = recs
    r = by["2607EPA0001310"]
    assert r["duplicate_of"] == "oh-epa-spills-opendata:2607EPA0001310"
    assert "SEWAGE HUMAN" in r["raw"]["duplicate_basis"]
    assert by["2212EPA0001854"]["duplicate_of"] == "oh-epa-spills-opendata:2212EPA0001854"
    assert sum(1 for r in by.values() if r["duplicate_of"]) == 2
    from ingest import oh_epa_spills as SEW
    assert r["duplicate_of"].split(":", 1)[0] == SEW.SOURCE_ID


# ---------------------------------------------------------------- the runs

def test_a_first_run_reads_both_layers_and_a_second_within_a_day_only_layer_0(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    code, out = run(tmp_path)
    assert code == 0 and out["ok"] is True and out["count"] == 289
    one = ["count", "rows", "other_count", "other"]
    assert svc.seen == [("0", k) for k in one] + [("1", k) for k in one]
    assert out["meta"]["requests"] == 8 and out["meta"]["request_budget"] == 12
    assert out["meta"]["left_out"]["an odour call (AIR ODOR MANURE)"] == 7
    assert list((tmp_path / "raw").iterdir())
    svc.seen.clear()
    code, out = run(tmp_path, "2026-12-21T22:00:00Z")
    assert svc.seen == [("0", k) for k in one] and out["meta"]["requests"] == 4
    assert out["count"] == 289 and out["meta"]["layers"]["1"]["note"] == "not due"
    svc.seen.clear()
    run(tmp_path, "2026-12-22T18:00:00Z")
    assert [k for _, k in svc.seen] == one * 2


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    Service(monkeypatch)
    monkeypatch.setattr(O, "MAX_REQUESTS", 4)
    code, out = run(tmp_path)
    assert out["meta"]["requests"] == 4
    assert out["meta"]["layers"]["0"]["note"].startswith("read") and out["meta"]["layers"]["1"]["note"] == "failed"
    assert "request budget is spent" in out["error"] and out["ok"] is False
    assert out["count"] == 30            # layer 0's cases, kept and published as a partial read


@pytest.mark.parametrize("what", ["short", "fields", "limit", "error", "nocase", "count"])
def test_a_failed_short_or_relaid_answer_keeps_the_saved_records(tmp_path, monkeypatch, what):
    svc = Service(monkeypatch)
    run(tmp_path)
    data = answers()
    if what == "short":
        data["1"]["rows"]["features"] = data["1"]["rows"]["features"][:-1]
    elif what == "fields":
        data["1"]["rows"]["fields"] = [f for f in data["1"]["rows"]["fields"] if f["name"] != "waterway"]
    elif what == "limit":
        data["1"]["rows"]["exceededTransferLimit"] = True
    elif what == "error":
        data["1"]["other"] = O.LayerError("the layer answered an error")
    elif what == "nocase":
        data["1"]["rows"]["features"][3]["attributes"]["casenumber"] = "   "
    elif what == "count":
        data["1"]["count"] = {"count": 4000}
    svc.data = data
    before = json.loads((tmp_path / "s.json").read_text())["cases"]
    code, out = run(tmp_path, "2026-12-22T18:00:00Z")
    assert out["ok"] is False and out["count"] == 289 and out["meta"]["layers"]["1"]["note"] == "failed"
    after = json.loads((tmp_path / "s.json").read_text())
    assert {k: c["by_layer"].get("1") for k, c in after["cases"].items()} == \
        {k: c["by_layer"].get("1") for k, c in before.items()}
    assert after["layers"]["1"]["last_failure"]["at"] == "2026-12-22T18:00:00Z"
    assert not any(c.get("gone") for c in after["cases"].values())


def test_an_empty_previous_years_layer_is_a_failed_read(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path)
    data = answers()
    data["1"]["rows"]["features"], data["1"]["count"] = [], {"count": 0}
    svc.data = data
    code, out = run(tmp_path, "2026-12-22T18:00:00Z")
    assert out["ok"] is False and out["count"] == 289
    assert "holds 0 manure cases where 280 are saved" in out["meta"]["errors"][0]


def test_the_new_years_empty_current_layer_is_read_and_its_cases_move_to_layer_1(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path, "2026-12-31T20:00:00Z")
    data = answers()
    moved = data["0"]["rows"]["features"]
    data["0"]["rows"]["features"], data["0"]["count"] = [], {"count": 0}
    svc.data = data
    code, out = run(tmp_path, "2027-01-01T06:00:00Z")          # layer 1 not due: the cases keep layer 0's rows
    assert out["ok"] is True and out["count"] == 289 and svc.seen[-2:] == [("0", "count"), ("0", "rows")]
    r = next(x for x in out["records"] if x["source_record_id"] == "2611EPA0002198")
    assert r["raw"]["_not_in_layer_since"] == "2027-01-01T06:00:00Z" and r["raw"]["layer"] == "Spills_CurrentYear"
    assert len(out["meta"]["not_in_layer"]) == 30
    data["1"]["rows"]["features"] = data["1"]["rows"]["features"] + moved
    data["1"]["count"] = {"count": len(data["1"]["rows"]["features"])}
    data["1"]["other"]["features"] += answers()["0"]["other"]["features"]
    data["1"]["other_count"] = {"count": len(data["1"]["other"]["features"])}
    code, out = run(tmp_path, "2027-01-02T06:00:00Z")
    r = next(x for x in out["records"] if x["source_record_id"] == "2611EPA0002198")
    assert "_not_in_layer_since" not in r["raw"] and r["raw"]["layer"] == "Spills_PreviousYears"
    assert out["count"] == 289 and out["meta"]["not_in_layer"] == []


def test_a_case_a_good_read_drops_keeps_its_record(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path)
    data = answers()
    data["0"]["rows"]["features"] = [f for f in data["0"]["rows"]["features"]
                                     if f["attributes"]["casenumber"] != "2611EPA0002198"]
    data["0"]["count"] = {"count": 34}
    svc.data = data
    code, out = run(tmp_path, "2026-12-21T22:00:00Z")
    r = next(x for x in out["records"] if x["source_record_id"] == "2611EPA0002198")
    assert out["ok"] is True and r["raw"]["_not_in_layer_since"] == "2026-12-21T22:00:00Z"


def test_an_offline_run_on_the_saved_answers_makes_no_request(tmp_path):
    args = ["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "e.json"),
            "--sewage-events", str(sewage_file(tmp_path))]
    for L in O.LAYERS:
        args += [f"--file{L}", str(FIX / f"layer{L}-rows.json"), f"--other{L}", str(FIX / f"layer{L}-other.json")]
    assert O.main(args) == 0
    out = json.loads((tmp_path / "e.json").read_text())
    assert out["ok"] is True and out["count"] == 289 and out["meta"]["requests"] == 0


def test_the_other_lines_clause_quotes_each_case():
    assert O.other_where(["2611EPA0002198", "O'X"]) == \
        "casenumber IN ('2611EPA0002198','O''X') AND NOT (UPPER(reportedproduct) LIKE '%MANURE%')"


def test_the_reader_runs_in_the_ingest_step_list_and_its_files_name_it():
    root = Path(__file__).resolve().parents[2]
    assert "oh_epa_spills_manure (Ohio EPA's spill cases with a manure product" in (root / "Makefile").read_text()
    y = (root / "data" / "sources" / f"{O.SOURCE_ID}.yaml").read_text()
    assert f'id: "{O.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["OH"]' in y
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["OH"]["read_by_site"] == [O.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "oh.json").read_text())
    rows = reg["channels"] if isinstance(reg, dict) else reg
    assert any(O.SOURCE_ID in (r.get("sources") or []) for r in rows)


# ---------------------------------------------------------------- the status build

def moved(r: dict, **kw) -> dict:
    """A record of the reader moved onto the status tests' Massachusetts map, its farm block and times unchanged."""
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update({"lat": FAR["lat"], "lon": FAR["lon"], **kw})
    return out


def build(records, monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return S.build(now=NOW, write=False, state_outlines=_ma(), **w)


def test_status_a_named_water_takes_the_farm_caution_from_the_report_time(recs, monkeypatch):
    r = moved(recs[0]["2104EPA0000573"], reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"],
              water_match="name", lat=None, lon=None, coord_source=None)
    ivs = S.event_intervals(r, "MA", NOW)
    assert ivs[0]["rule"] == "no_end" and ivs[0]["start"] == NOW - 2 * D and ivs[0]["category"] == "farm"
    st, hist = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"
    assert hist["waters"]["other-pond-ma"][-1] == "W"
    assert not st["placements"][r["event_id"]].get("no_receiving_water")


def test_status_an_unnamed_water_is_traced_from_the_point_as_our_estimate_never_as_reached(recs, monkeypatch):
    r = moved(recs[0]["2611EPA0002150"], reported_at=iso(NOW - 2 * D), water_slugs=[])
    assert r["waterbody_text"] is None and "reached_water" not in r["raw"]
    st, _ = build([r], monkeypatch)
    assert queued(st)[r["event_id"]]["basis"] == S.POINT_TRACE_NEAR


def test_status_the_duplicate_of_a_sewage_record_colours_nothing(recs, monkeypatch):
    r = moved(recs[0]["2607EPA0001310"], reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"])
    sso = ev("x", source_id="oh-epa-spills-opendata", event_type="sso", status="unknown",
             started_at=iso(NOW - 3 * D), water_slugs=["test-river-ma"])
    sso.update(event_id="oh-epa-spills-opendata:2607EPA0001310", raw={"state": "MA"})
    st, _ = build([r, sso], monkeypatch)
    assert st["placements"][r["event_id"]]["duplicate_of"] == sso["event_id"]
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"


# ---------------------------------------------------------------- whole answers, health, digits, times

def test_a_row_without_a_needed_attribute_makes_the_answer_a_failed_read(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path)
    data = answers()
    row = next(f for f in data["0"]["rows"]["features"] if f["attributes"]["casenumber"] == "2611EPA0002198")
    del row["attributes"]["reportedproduct"]
    svc.data = data
    code, out = run(tmp_path, "2026-12-21T22:00:00Z")
    assert out["ok"] is False and out["count"] == 289 and out["meta"]["layers"]["0"]["note"] == "failed"
    assert any(r["source_record_id"] == "2611EPA0002198" for r in out["records"])


def test_an_incomplete_other_product_answer_keeps_the_saved_lines_and_marks(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path)
    data = answers()
    data["1"]["other"]["features"] = []                 # the service counts 11 such lines
    svc.data = data
    code, out = run(tmp_path, "2026-12-22T18:00:00Z")
    by = {r["source_record_id"]: r for r in out["records"]}
    assert out["ok"] is False and out["meta"]["layers"]["1"]["note"] == "failed"
    assert by["2104EPA0000573"]["farm"]["fish_kill"] is True
    assert by["2212EPA0001854"]["duplicate_of"] == "oh-epa-spills-opendata:2212EPA0001854"


def test_a_line_of_a_case_not_asked_for_is_a_failed_read(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    data = answers()
    data["0"]["other"]["features"][0]["attributes"]["casenumber"] = "2601EPA9999999"
    svc.data = data
    code, out = run(tmp_path)
    assert out["meta"]["layers"]["0"]["note"] == "failed" and out["meta"]["layers"]["1"]["note"].startswith("read")


def test_the_sewage_duplicate_needs_the_sewage_record(tmp_path, monkeypatch):
    Service(monkeypatch)
    code, out = run(tmp_path, sewage=tmp_path / "absent.json")
    r = next(x for x in out["records"] if x["source_record_id"] == "2607EPA0001310")
    assert r["duplicate_of"] is None and "duplicate_basis" not in r["raw"]
    code, out = run(tmp_path, "2026-12-21T22:00:00Z", sewage=sewage_file(tmp_path, SEWER_IDS[:1]))
    by = {x["source_record_id"]: x for x in out["records"]}
    assert by["2607EPA0001310"]["duplicate_of"] == SEWER_IDS[0] and by["2212EPA0001854"]["duplicate_of"] is None


def test_status_a_case_whose_sewage_record_is_absent_takes_its_own_colour(tmp_path, monkeypatch):
    Service(monkeypatch)
    code, out = run(tmp_path, sewage=tmp_path / "absent.json")
    r = next(x for x in out["records"] if x["source_record_id"] == "2607EPA0001310")
    r = moved(r, reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name", lat=None, lon=None,
              coord_source=None)
    st, _ = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"


def test_a_repeated_object_id_is_a_failed_read(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path)
    data = answers()
    feats = data["0"]["rows"]["features"]
    twice = next(f for f in feats if f["attributes"]["casenumber"] == "2610EPA0001985")
    i = next(i for i, f in enumerate(feats) if f["attributes"]["casenumber"] == "2611EPA0002198")
    feats[i] = copy.deepcopy(twice)
    svc.data = data
    code, out = run(tmp_path, "2026-12-21T22:00:00Z")
    r = next(x for x in out["records"] if x["source_record_id"] == "2610EPA0001985")
    assert out["ok"] is False and out["meta"]["layers"]["0"]["note"] == "failed"
    assert r["volume_gal"] == 1000 and r["farm"]["quantity_as_written"] == "1000 GAL"


def test_a_failed_layer_keeps_the_health_failed_until_it_reads_well(tmp_path, monkeypatch):
    svc = Service(monkeypatch)
    run(tmp_path)
    good = svc.data
    bad = answers()
    bad["1"]["rows"] = O.LayerError("the layer answered an error")
    svc.data = bad
    code, out = run(tmp_path, "2026-12-22T18:00:00Z")
    assert out["ok"] is False
    svc.data = good
    code, out = run(tmp_path, "2026-12-22T19:00:00Z")          # layer 1 not due within the interval
    assert out["meta"]["layers"]["1"]["note"] == "not due"
    assert out["ok"] is False and "layer 1" in out["error"]
    svc.data = good
    code, out = run(tmp_path, "2026-12-23T15:00:00Z")
    assert out["ok"] is True and "last_failure" not in out["meta"]["layers"]["1"]


def test_a_quantity_keeps_the_digits_the_source_gives():
    q = O.quantity([{"attributes": {"reportedamount": 0.001, "reporteduom": "GAL "}}])
    assert q == {"quantity_as_written": "0.001 GAL", "volume_gal": 0.001, "volume_text": "0.001 gallons"}
    q = O.quantity([{"attributes": {"reportedamount": 0.1, "reporteduom": "GAL"}},
                    {"attributes": {"reportedamount": 0.2, "reporteduom": "GAL"}}])
    assert q["volume_gal"] == 0.3 and q["volume_text"] == "0.3 gallons"
    q = O.quantity([{"attributes": {"reportedamount": 1234567.25, "reporteduom": "GAL"}}])
    assert q["volume_text"] == "1,234,567.25 gallons" and q["quantity_as_written"] == "1234567.25 GAL"


@pytest.mark.parametrize("ms, want", [
    (1795642560000, ("2026-11-25T21:36:00-05:00", "minute")),      # November: Eastern standard time
    (1784374740000, ("2026-07-18T11:39:00-04:00", "minute")),      # July: daylight time
    (1795007399663, ("2026-11-18T13:09:00-05:00", "minute")),      # seconds and milliseconds are not kept
    (1677628800000, ("2023-03-01T00:00:00-05:00", "day")),         # midnight exactly: a date
    (1772937000000, ("2026-03-08T02:30:00-05:00", "minute")),      # the clock the spring change skips
    (1793496600000, ("2026-11-01T01:30:00-04:00", "minute")),      # the clock the fall change repeats: the first
])
def test_the_report_time_is_ohios_wall_clock(ms, want):
    assert O.report_time(ms) == want


# ---------------------------------------------------------------- the sewage file, ids across the two answers

@pytest.mark.parametrize("body", ["{", "[]", "{}", '{"records": {"a": 1}}', '{"records": [{"event_id": 3}]}',
                                  '{"records": [{"source_id": "oh-epa-spills-opendata"}]}', "missing"])
def test_a_sewage_file_that_cannot_be_used_marks_no_duplicate_and_the_update_is_published(tmp_path, monkeypatch,
                                                                                          body):
    svc = Service(monkeypatch)
    sewage = tmp_path / "sewage-bad.json"
    if body != "missing":
        sewage.write_text(body)
    run(tmp_path)                                              # a first run with a usable sewage file
    data = answers()
    row = next(f for f in data["0"]["rows"]["features"] if f["attributes"]["casenumber"] == "2610EPA0001985")
    row["attributes"]["reportedamount"] = 2000.0
    svc.data = data
    code, out = run(tmp_path, "2026-12-21T22:00:00Z", sewage=sewage)
    by = {r["source_record_id"]: r for r in out["records"]}
    assert by["2610EPA0001985"]["volume_gal"] == 2000 and by["2610EPA0001985"]["farm"]["quantity_as_written"] == "2000 GAL"
    assert out["count"] == 289 and not any(r["duplicate_of"] for r in out["records"])
    assert out["ok"] is False and out["error"] == ("sewage events file: could not be used, so no case is marked as "
                                                   "the duplicate of a sewage record")
    saved = json.loads((tmp_path / "s.json").read_text())["cases"]["2610EPA0001985"]["by_layer"]["0"]["rows"]
    assert saved[0]["attributes"]["reportedamount"] == 2000.0       # what is published is what is saved


@pytest.mark.parametrize("how", ["repeated in the other answer", "shared with a manure row"])
def test_an_object_id_served_twice_across_one_cases_answers_is_a_failed_read(tmp_path, monkeypatch, how):
    """One case with several product lines is one record listing each line; a line whose object id the layer already
    served is not a second line: the whole layer read is refused and the saved cases stay."""
    svc = Service(monkeypatch)
    run(tmp_path)
    before = json.loads((tmp_path / "s.json").read_text())["cases"]
    data = answers()
    other = data["1"]["other"]["features"]
    if how == "repeated in the other answer":
        other[1] = copy.deepcopy(other[0])
    else:
        fk = next(f for f in other if f["attributes"]["casenumber"] == "2104EPA0000573")
        manure = next(f for f in data["1"]["rows"]["features"] if f["attributes"]["casenumber"] == "2104EPA0000573")
        fk["attributes"]["objectid"] = manure["attributes"]["objectid"]
    svc.data = data
    code, out = run(tmp_path, "2026-12-22T18:00:00Z")
    after = json.loads((tmp_path / "s.json").read_text())["cases"]
    assert out["ok"] is False and out["meta"]["layers"]["1"]["note"] == "failed"
    assert {k: c["by_layer"].get("1") for k, c in after.items()} == {k: c["by_layer"].get("1") for k, c in before.items()}
    by = {r["source_record_id"]: r for r in out["records"]}
    assert by["2104EPA0000573"]["farm"]["fish_kill"] is True and out["count"] == 289


def test_the_original_notice_opens_the_case_itself():
    """"Read the original notice" opened the service's front page, from which a reader cannot reach the case; it is now
    the layer's own query for the case number, in HTML (2611EPA0002142 read this way 2026-12-22: its MANURE DAIRY row)."""
    assert O.case_url("2611EPA0002142", "0") == (
        "https://geo.epa.ohio.gov/arcgis/rest/services/EmergResponse/Spills2_OpenData/MapServer/0/query?"
        "where=casenumber%3D%272611EPA0002142%27&outFields=*&f=html")
    assert O.case_url("2611EPA0002142", None) == O.SERVICE


def test_every_record_links_its_own_case(recs):
    out = recs[0] if isinstance(recs, tuple) else recs
    rows = out.values() if isinstance(out, dict) else out
    for r in rows:
        assert r["source_url"] == O.case_url(r["source_record_id"], {"Spills_CurrentYear": "0",
                                                                     "Spills_PreviousYears": "1"}[r["raw"]["layer"]])
