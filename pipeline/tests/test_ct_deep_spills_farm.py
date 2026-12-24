"""DEEP's spill log rows that name manure or other livestock waste (ingest/ct_deep_spills_farm.py): farm waste
complaints. fixtures/ct_deep_spills_farm/rows.json is the whole answer of data.ct.gov (2026-12-23) to the reader's query
of the newer table ffju-s5c5 (312 rows), and old_rows.json is cut from its answer for the older table wr2a-rnsg (600
rows): every farm row and every fifth other (144 rows); every field of a row as served, with each telephone number and
e-mail address replaced by a dummy of the same form (555-01xx, @example.org).
Run from pipeline/: python -m pytest tests/test_ct_deep_spills_farm.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from ingest import ct_deep_spills_farm as T  # noqa: E402
from ingest import socrata_query as Q  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, iso, tmp_events, world  # noqa: E402
from tests.test_tx_tceq_complaints_livestock import REAL_RULES, Answer, serve  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ct_deep_spills_farm"
AT = "2026-12-23T16:00:00Z"
ROWS = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))
OLD = json.loads((FIX / "old_rows.json").read_text(encoding="utf-8"))
KEPT = {"202303123", "202400385", "202400584", "202400642", "202401100", "202401777", "202402751", "202500952",
        "202502728", "202503492", "202600889", "202601383", "202602342", "202602776"}
META = json.dumps({"rowsUpdatedAt": 1796227784, "name": "Spill Incidents"}).encode()
OLD_META = json.dumps({"rowsUpdatedAt": 1792076719, "name": "Spill Incidents 1996"}).encode()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(Q, "http_get", refuse)
    monkeypatch.setattr(Q.time, "sleep", lambda s: None)


@pytest.fixture(scope="module")
def recs():
    state = {}
    T.fold(state, T.saved_answer(str(FIX / "rows.json")), AT, None)
    T.fold(state, T.saved_answer(str(FIX / "old_rows.json"), "old"), AT, None, "old")
    out, left, ids, before = T.records(state, AT)
    return {r["source_record_id"]: r for r in out}, left, ids, state


def row_of(key: str) -> dict:
    return next(r for r in ROWS if r["incident_id"] == key)


def one(r: dict, ds: str = "new", **kw) -> dict | None:
    a = {k: v for k, v in {**r, **kw}.items() if v is not None}
    key = a["incident_id"] if ds == "new" else a["caseno"]
    rec, _ = T.record(key, {"row": a, "dataset": ds, "first_seen_at": AT, "last_seen_at": AT}, AT)
    return rec


def old_of(key: str) -> dict:
    return next(r for r in OLD if r["caseno"] == key)


# ---------------------------------------------------------------- the fixture, whole

def test_the_fixture_keeps_the_farm_waste_rows_of_both_tables(recs):
    out, left, ids, state = recs
    assert len(state["rows"]) == 456 and left == 415
    new = {k for k, r in out.items() if r["raw"]["dataset"] == "ffju-s5c5"}
    assert new == KEPT and len(out) == 37
    years = {}
    for k in new:
        years[out[k]["reported_at"][:4]] = years.get(out[k]["reported_at"][:4], 0) + 1
    assert years == {"2023": 1, "2024": 6, "2025": 3, "2026": 4}
    assert min(r["reported_at"] for r in out.values()) == "2001-01-04T00:00:00-05:00"
    assert T.records(state, AT)[3] == {"1996": 1, "1997": 1, "1998": 2}


def test_an_older_row_keeps_its_reporter_and_water_fields_as_written(recs):
    out, _, _, _ = recs
    r = out["201602053"]
    assert r["raw"]["dataset"] == "wr2a-rnsg" and r["farm"]["record_kind"] == "complaint"
    assert r["farm"]["water_reached"] == "not stated" and r["raw"]["waterbody"] == "Lake Waramaug Brook"
    # the two water fields hold the name and the type the other way round from DEEP's descriptions of them
    assert r["raw"]["waterbodiesaffected"] == "Stream/Brook"
    assert r["raw"]["reportedby"] == "craig nelson" and r["raw"]["representing"].startswith("first selectman")
    assert r["started_at"] == r["reported_at"] == "2016-04-21T18:00:00-04:00" and r["time_precision"] == "minute"
    d = out["201601189"]
    assert d["reported_at"] == "2016-03-07T00:00:00-05:00" and d["time_precision"] == "day"
    assert r["source_url"] == f"{T.OLD_URL}?caseno=201602053"
    assert r["raw"]["limits"] == "CT DEEP is unable to field check and verify all reported information."
    q = out["201601189"]
    assert q["farm"]["quantity_as_written"] == "6000.00 gallons" and q["volume_gal"] == 6000
    assert out["200803882"]["farm"]["quantity_as_written"] == "8.00 cubic yards" and out["200803882"]["volume_gal"] is None
    # a water in the older table's own field is kept in raw; the name comes only from the description's words
    r = out["200101628"]
    assert r["raw"]["waterbodiesaffected"] and r["waterbody_text"] is None


def test_an_id_in_both_tables_is_refused(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    moved = [{**OLD[0], "caseno": "202401100"}] + OLD[1:]
    with pytest.raises(Q.QueryError, match="other table"):
        T.fold(st, {"count": len(moved), "rows": moved}, AT, None, "old")
    assert st == state


def test_every_record_is_a_complaint_with_water_not_stated_and_no_point(recs):
    out, _, _, _ = recs
    for r in out.values():
        assert r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
        assert r["lat"] is None and r["lon"] is None and "reached_water" not in r["raw"]
        assert r["raw"]["limits"] in ("CT DEEP idoes not field check and verify all reported information.",
                                      "CT DEEP is unable to field check and verify all reported information.")


def test_the_times_on_connecticuts_clock_to_the_minute(recs):
    out, _, _, _ = recs
    r = out["202401100"]
    assert r["started_at"] == r["reported_at"] == "2024-04-22T13:02:00-04:00"
    assert r["time_precision"] == "minute" and r["raw"]["started_basis"] == "incident"
    assert out["202400584"]["reported_at"] == "2024-03-04T14:03:00-05:00"
    r = one(row_of("202401100"), incident_date="2024/04/21 11:15 PM")
    assert r["started_at"] == "2024-04-21T23:15:00-04:00" and r["reported_at"] == "2024-04-22T13:02:00-04:00"
    r = one(row_of("202401100"), incident_date=None)
    assert r["started_at"] is None and "started_basis" not in r["raw"] and r["parse_error"] is None
    r = one(row_of("202401100"), incident_date="April 21")
    assert r["started_at"] is None and r["parse_error"] == "the Incident Date cannot be read"
    assert T.clock("2015-05-17T16:30:00.000") == ("2015-05-17T16:30:00-04:00", "minute")
    assert T.clock("2015-05-17T00:00:00.000") == ("2015-05-17T00:00:00-04:00", "day")
    # 2:30 on the second Sunday of March keeps the standard offset as typed; 1:30 on the first Sunday of November is
    # the first one
    assert T.clock("2025/03/09 02:30 AM")[0] == "2025-03-09T02:30:00-05:00"
    assert T.clock("2025/11/02 01:30 AM")[0] == "2025-11-02T01:30:00-04:00"
    assert T.clock("2025/11/02 13:30 PM") == (None, None)


def test_the_water_name_only_by_the_shared_naming_rule(recs):
    out, _, _, _ = recs
    assert {k for k, r in out.items() if r["waterbody_text"]} == {"202401100"}
    assert out["202401100"]["waterbody_text"] == "Blackberry River"
    assert out["202401100"]["raw"]["water_name_basis"].endswith("Manure is being discharged into the Blackberry River")
    # a water said to be brown names none; the description stays in raw as written
    assert out["202400584"]["waterbody_text"] is None
    assert out["202400584"]["raw"]["description"] == "Caller reporting the Pease Brook is brown and smells like manure."


def test_the_material_and_quantity_as_written(recs):
    out, _, _, _ = recs
    r = out["202602342"]
    assert r["material"] == "Processed Manure - 39000 Gals"
    assert r["farm"]["material_as_written"] == "Processed Manure - 39000 Gals"
    assert r["farm"]["quantity_as_written"] == "39000 Gals" and r["volume_gal"] == 39000
    r = out["202401777"]
    assert r["farm"]["material_as_written"] == "MANURE - 2000 Gals" and r["volume_gal"] == 2000
    assert r["material"].startswith("MANURE - 2000 Gals; Hydraulic")
    # an amount of 0 is no quantity; a row kept by its description alone has no material line of livestock waste
    assert "quantity_as_written" not in out["202402751"]["farm"] and out["202402751"]["volume_gal"] is None
    assert "material_as_written" not in out["202401100"]["farm"] and out["202401100"]["material"] == "Sewage - 0"
    assert out["202401100"]["raw"]["farm_class"]["words"] == ["Manure"]


def test_a_comma_is_read_only_as_a_thousands_mark():
    assert T.quantity(["Manure - 1,2 gallons"]) == {}
    assert T.quantity(["Manure - 2,000 Gals"])["volume_gal"] == 2000


def test_an_older_field_emptied_in_a_reread_refuses_it(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    rows = [{k: v for k, v in r.items() if k != "emergencymeasures"} for r in OLD]
    with pytest.raises(Q.QueryError, match="fills emergencymeasures on fewer rows"):
        T.fold(st, {"count": len(rows), "rows": rows}, "2026-12-24T16:00:00Z", None, "old")
    assert st == state


def test_the_town_places_the_record(recs):
    out, _, _, _ = recs
    assert out["202602342"]["raw"]["town"] == "Somers" and out["202602342"]["raw"]["state"] == "CT"


# ---------------------------------------------------------------- which rows are farm waste

@pytest.mark.parametrize("description,chemicals,kept", [
    ("Dump truck roll over, load of manure", None, True),
    ("Caller reporting the Pease Brook is brown and smells like manure.", "unknown - 0", True),
    ("ILLEGAL DUMPING OF ANIMAL WASTE AND UNLICENSED SLAUGHTERHOUSE", "Sewage - 0", True),
    ("Neighbor dug a swale from his horse pasture that leads to a small stream.", None, True),
    ("chicken manure spread all over the road", "liquid manure", True),
    ("Public concern for well water from a stock pile.", "horse manure - 0", True),
    ("Spill of cow waste into the brook.", None, True),
    ("1/2 cup #2 Fuel onto concrete floor at 30 Hope Farm Rd., Greenwich.", "#2 Fuel Oil for heating", False),
    ("Less than 6 gallons Jet A Fuel onto concrete at Menzie's Fuel Farm at Bradley Airport.", "Aviation jet fuel", False),
    ("Consumer protection reports there was dairy spillage on the highway.", "Milk - 1 Gals", False),
    ("275G tank let go outside. This is a commercial cow farm.", "#2 Fuel Oil for heating - 100 Gals", False),
    ("a unoccupied home that had dead animals, and animal waste in it.", None, False),
    ("Unknown white residue traced to the catch basin of Stani Dairy.", "Rinse water containing dairy - 0", False),
    ("Chicken Coop Fire. FD extinguishing with water.", "UNKNOWN - 0", False),
    ("mva motor oil into storm drain at 88 Cow Hill Rd", "Motor Oil - 5 Gals", False),
    ("No manure was involved; diesel only.", "Diesel - 10 Gals", False),
    ("a farm using bio solids which are outlawed.", "Unknown", False),
    ("cleaned with kitty litter.", "Motor Oil", False),
    ("No cow manure was released.", None, False),
    ("No animal waste was released.", None, False),
    ("Cow manure was not released; diesel only.", None, False),
    ("Diesel spilled on Manure Road.", "Diesel - 10 Gals", False),
    ("Diesel spilled at 4 Manure Rd.", None, False),
    ("Animal excrement spilled into Bear Creek from the barn.", None, True),
    ("Animal excrement spilled into Bear Creek.", None, False),
    ("drum bulging in the storage area.", "AC COOLING TOWER SLUDGE - WATER/SOIL/ANIMAL FECES", False),
    ("Hen waste ran into the brook.", None, True),
    ("Animal waste not released.", None, False),
    ("No liquid cow manure was released.", None, False),
    ("Diesel spilled on Animal Waste Road.", None, False),
    ("Liquid cow manure spilled into the brook.", None, True),
    ("Steer waste ran into the brook.", None, True),
])
def test_farm_class_both_ways(description, chemicals, kept):
    r = {"incident_id": "1", "incident_description": description}
    if chemicals:
        r["chemicals"] = chemicals
    assert T.farm_class(r)["kept"] is kept


def test_the_real_left_out_rows_hold_no_farm_word_the_rules_take(recs):
    _, _, ids, _ = recs
    for k in ("202603485", "202603484", "202601987", "202600093", "202601821", "202502506", "202300233",
              "202402643", "200102385", "200904292"):
        assert k in ids


def test_every_word_the_rule_takes_is_one_the_query_asks_for():
    from ingest import ia_dnr_focomp_spills as SH
    from ingest import il_iema_hazmat as IL
    for alt in list(SH._ANIMAL_ALT.values()) + [IL._ANIMAL]:
        for w in alt.split("|"):
            word = w.replace("?", "").replace("\\w*", "")
            c = T.farm_class({"incident_id": "1", "incident_description": f"{word} manure into the brook"})
            assert c["kept"] and T.covered(c["words"])
    for alt in SH._ANIMAL_ALT.values():
        for w in alt.split("|"):
            word = w.replace("?", "").replace("\\w*", "")
            for text in (f"{word} waste into the brook", f"The {word} waste into the brook"):
                c = T.farm_class({"incident_id": "1", "incident_description": text})
                t = text.lower()
                asked = any(x in t for x in T.CANDIDATE_WORDS) or \
                    any(t.startswith(x.lstrip()) for x in T.CANDIDATE_WORDS if x.startswith(" "))
                assert not c["kept"] or asked, text
    assert all(f"lower(emergencymeasures) like '%{w}%'" in T.OLD_WHERE for w in T.CANDIDATE_WORDS)
    assert all(f"lower(chemicals) like '%{w}%'" in T.WHERE for w in T.CANDIDATE_WORDS)


# ---------------------------------------------------------------- saved state, cadence and failed reads

def test_a_short_answer_is_refused_and_a_gone_row_keeps_its_record(recs):
    _, _, _, state = recs
    st = copy.deepcopy(state)
    with pytest.raises(Q.QueryError, match="short answer"):
        T.fold(st, {"count": 100, "rows": ROWS[:100]}, "2026-12-24T16:00:00Z", None)
    with pytest.raises(Q.QueryError, match="short answer"):
        T.fold(st, {"count": 100, "rows": OLD[:100]}, "2026-12-24T16:00:00Z", None, "old")
    assert st == state
    with pytest.raises(Q.QueryError, match="repeats"):
        T.fold(st, {"count": 2, "rows": [ROWS[0], ROWS[0]]}, "2026-12-24T16:00:00Z", None)
    renamed = [{("reported" if k == "reported_date" else k): v for k, v in r.items()} for r in ROWS]
    with pytest.raises(Q.QueryError, match="fills reported_date on fewer rows"):
        T.fold(st, {"count": len(renamed), "rows": renamed}, "2026-12-24T16:00:00Z", None)
    assert st == state
    T.fold(st, {"count": 311, "rows": [r for r in ROWS if r["incident_id"] != "202602342"]}, "2026-12-24T16:00:00Z",
           None)
    out = {r["source_record_id"]: r for r in T.records(st, AT)[0]}
    assert out["202602342"]["raw"]["no_longer_listed_since"] == "2026-12-24" and len(out) == 37
    # a read of the newer table never marks the older table's rows gone
    assert "no_longer_listed_since" not in out["201602053"]["raw"]


def run(tmp_path, at):
    T.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "o.json"), "--raw-dir",
            str(tmp_path / "raw")])
    return json.loads((tmp_path / "o.json").read_text())


def test_the_rows_are_read_only_when_the_tables_update_time_moves(tmp_path, monkeypatch):
    body, old = (FIX / "rows.json").read_bytes(), (FIX / "old_rows.json").read_bytes()
    calls = serve(monkeypatch, [Answer(META), Answer(b'[{"n":"312"}]'), Answer(body),
                                Answer(OLD_META), Answer(b'[{"n":"144"}]'), Answer(old)])
    out = run(tmp_path, AT)
    assert out["ok"] is True and len(out["records"]) == 37 and out["meta"]["requests"] == 6
    # the public phrase on the Sources page; the reason code stays on the ids
    assert list(out["meta"]["left_out"]) == ["no livestock waste named"]
    assert list(out["meta"]["left_out_ids"]) == ["not_livestock_waste"]
    assert calls[0][0] == T.META_URL and calls[3][0] == T.OLD_META_URL and calls[4][0] == T.OLD_URL
    assert out["meta"]["tables"]["ffju-s5c5"]["rows_updated_at"] == "2026-12-02T16:09:44Z"
    out = run(tmp_path, "2026-12-23T20:00:00Z")
    assert out["meta"]["requests"] == 0
    serve(monkeypatch, [Answer(META), Answer(OLD_META)])
    out = run(tmp_path, "2026-12-24T17:00:00Z")
    assert out["meta"]["requests"] == 2 and out["ok"] is True
    assert out["meta"]["tables"]["wr2a-rnsg"]["note"].startswith("unchanged")
    moved = json.dumps({"rowsUpdatedAt": 1798819200}).encode()
    serve(monkeypatch, [Answer(moved), Answer(b'[{"n":"312"}]'), Answer(body), Answer(OLD_META)])
    out = run(tmp_path, "2026-12-25T18:00:00Z")
    assert out["meta"]["requests"] == 4
    assert out["meta"]["tables"]["ffju-s5c5"]["rows_updated_at"] == "2027-01-01T16:00:00Z"
    serve(monkeypatch, [Answer(b'{"name": "x"}'), Answer(OLD_META)])
    out = run(tmp_path, "2026-12-26T19:00:00Z")
    assert out["ok"] is False and "rowsUpdatedAt" in out["error"] and len(out["records"]) == 37
    serve(monkeypatch, [Answer(json.dumps({"rowsUpdatedAt": 1798905600}).encode()), Answer(b'[{"n":"313"}]'),
                        Answer(body), Answer(OLD_META)])
    out = run(tmp_path, "2026-12-27T20:00:00Z")
    assert out["ok"] is False and "short answer" in out["error"] and len(out["records"]) == 37


def test_a_failed_first_read_waits_its_interval(tmp_path, monkeypatch):
    serve(monkeypatch, [Answer(b"", status=500), Answer(b"", status=500)])
    out = run(tmp_path, AT)
    assert out["ok"] is False and out["meta"]["requests"] == 2
    out = run(tmp_path, "2026-12-23T17:00:00Z")
    assert out["meta"]["requests"] == 0 and out["ok"] is False


# ---------------------------------------------------------------- the status build

CT_OUTLINE = {"CT": __import__("shapely.geometry", fromlist=["box"]).box(-73.8, 40.9, -71.7, 42.1)}


def build(records, monkeypatch):
    rules = copy.deepcopy(TEST_RULES)
    rules["yellow"]["by_event_type"]["farm_release"] = REAL_RULES["yellow"]["by_event_type"]["farm_release"]
    rules["farm"] = REAL_RULES["farm"]
    rules["live_states"] = ["MA", "CT"]
    monkeypatch.setattr(S, "_RULES", rules)
    w = world(tmp_events(records))
    return S.build(now=NOW, write=False, state_outlines=CT_OUTLINE, **w)


def test_status_a_report_is_listed_as_a_complaint_never_coloured_or_traced(recs, monkeypatch):
    out, _, _, _ = recs
    evs = [{**out[k], "reported_at": iso(NOW - 2 * H), "started_at": iso(NOW - 3 * H), "_fixture": False}
           for k in ("202401100", "202602342")]
    st, _ = build(evs, monkeypatch)
    assert not any(n["event_id"].startswith(f"{T.SOURCE_ID}:") for n in st["needs_reach"])
    for e in evs:
        assert S.event_intervals(e, "CT", NOW) == []
        pl = st["placements"][e["event_id"]]
        assert pl["unconfirmed_complaint"]["label"] == "complaint, not confirmed" and "reach" not in pl


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{T.SOURCE_ID}.yaml").read_text()
    assert f'id: "{T.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["CT"]' in y
    assert "idoes not field check and verify all reported information" in y and "about a month old" in y
    assert "ct_deep_spills_farm (DEEP's spill log" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["CT"]["read_by_site"] == [T.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "ct.json").read_text())["channels"]
    rows = [c for c in reg if T.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["ct-deep-spill-log-farm"] and rows[0]["feed_source_id"] == T.SOURCE_ID
    assert "farm waste complaint" in rows[0]["note"]
