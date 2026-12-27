"""The export of feeding operations (export/operations.py): out/operations/<st>.json and index.json for the states in
rules.json operations.live_states, from the readers' state; requested removals applied before anything is counted.
The readers' own small fixtures (tests/fixtures/operations/, built by the readers) and invented records; every name,
address, key and point written here is invented.
Run from pipeline/: python -m pytest tests/test_export_operations.py -q
"""
from __future__ import annotations

import copy
import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from build.removal_inputs import ACTIVE
from export import operations as OPS
from export.operation_counts import (CONTRACT_FAILURE, COUNT_KEYS, INDEX_KEYS, STATE_KEYS,
                                     check_operations_shape, operation_counts)
from export.removals import RemovalList
from operations import base, ca_ciwqs_cafo as CA, ia_dnr_afo as IA, mt_deq_cafo as MT
from operations.schema import operation

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures" / "operations"
AT = "2026-12-22T07:41:00Z"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
LIVE = {"operations": {"live_states": ["IA", "CA", "MT"]}}
SOURCE_KEYS = {"source_id", "agency", "title", "gives_no_status", "listed_as", "key_label", "data_date", "data_date_of",
               "all_in_epa_file", "source_updated", "read_at", "probed_at", "last_good", "held", "failure", "mapped",
               "mapped_reason"}
REGISTRY = {"ia-dnr-afo": {"attribution": "Example Iowa Agency", "name": "Example Iowa list"},
            "ca-ciwqs-cafo": {"attribution": "Example California Agency", "name": "Example California list"},
            "mt-deq-cafo": {"attribution": "Example Montana Agency", "name": "Example Montana list"}}


@pytest.fixture(autouse=True)
def no_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")    # the build state's folder, never the repository's
    monkeypatch.setattr(OPS, "COUNTY_DIR", FIX / "counties")      # invented county outlines, never the real files
    token = ACTIVE.set(None)
    yield
    ACTIVE.reset(token)


def fixture_records():
    ia = IA.build(json.loads((FIX / "ia-afo-rows.json").read_text()), AT)[0]
    ca = CA.build(base.csv_rows((FIX / "ca-cafo.csv").read_bytes()), AT, "2026-12-16T00:55:21.305199")[0]
    mt = MT.build(json.loads((FIX / "mt-cafo-rows.json").read_text()), AT, "2026-12-22T03:04:49Z")[0]
    return {"ia-dnr-afo": ("IA", ia, None), "ca-ciwqs-cafo": ("CA", ca, "2026-12-16T00:55:21.305199"),
            "mt-deq-cafo": ("MT", mt, "2026-12-22T03:04:49Z")}


def invented(key, name="Example Hollow Farm", status="in_force", lat=42.01234, lon=-93.56789, **kw):
    fields = dict(name_as_written=name, address_as_written="10 Example Road", address_basis="location",
                  town_as_written="Exampleton", county_as_written="Example", lat=lat, lon=lon,
                  point_basis="site" if lat is not None else "none", status_as_written="Active", read_at=AT,
                  norm={"family": "cattle", "status": status, "class_as_listed": None})
    fields.update(kw)
    return operation("ia-dnr-afo", key, "IA", **fields)


def reader_version(sid: str) -> int:
    """The version the source's reader writes today (1 for a source with no reader here)."""
    import importlib
    for name in base.READERS:
        mod = importlib.import_module(f"operations.{name}")
        if mod.SOURCE_ID == sid:
            return mod.VERSION
    return 1


def write_state(state_dir: Path, sources: dict, read_at=AT, run=None, probed_at=None, versions=None) -> None:
    """sources: {source_id: (state, records, source_updated)}: a whole generation as the readers write it, each saved
    read at its reader's present version unless `versions` {source_id: version} says otherwise."""
    state_dir.mkdir(parents=True, exist_ok=True)
    index = {}
    for sid, (st, records, upd) in sources.items():
        records = sorted(records, key=lambda r: r["operation_id"])
        doc = {"source_id": sid, "read_at": read_at, "count": len(records), "stated_count": len(records),
               "rows_read": len(records), "source_updated": upd,
               "version": (versions or {}).get(sid, reader_version(sid)), "dropped": {}, "notes": {},
               "operations": records}
        (state_dir / f"{sid}.json").write_text(json.dumps(doc))
        index[sid] = {"source_id": sid, "state": st,
                      "last_good": {k: doc[k] for k in base.SUMMARY_KEYS}, "held": None, "failure": None,
                      "last_run": run or {"at": read_at, "outcome": "accepted"}, "read_at": read_at,
                      "probed_at": probed_at}
    (state_dir / "index.json").write_text(json.dumps(index))
    base.validate_generation(index, {f"{s}.json": json.loads((state_dir / f"{s}.json").read_text()) for s in sources})


def run(tmp_path, sources=None, rules=LIVE, now=NOW, registry=REGISTRY, state_dir=None, stage_root=None,
        operation_rows=None, **kw):
    state_dir = state_dir or tmp_path / "state"
    if sources is not None:
        write_state(state_dir, sources, **kw)
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state_dir, rules=rules, registry=registry, now=now, stage_root=stage_root,
                        operation_rows=operation_rows)
    return result, out


def read(out, name):
    return json.loads((out / "operations" / name).read_text())


def ia_only(*records):
    return {"ia-dnr-afo": ("IA", list(records), None)}


# ------------------------------------------------------------------ the gate and the shapes

def test_nothing_is_written_while_live_states_is_empty(tmp_path):
    for rules in ({}, {"operations": {}}, {"operations": {"live_states": []}}, {"operations": {"live_states": "IA"}}):
        result, out = run(tmp_path, fixture_records(), rules=rules)
        assert result["states"] == [] and not (out / "operations").exists()


def test_an_earlier_operations_folder_goes_when_no_state_is_live(tmp_path):
    run(tmp_path, fixture_records())
    assert (tmp_path / "out" / "operations" / "ia.json").exists()
    result, out = run(tmp_path, rules={"operations": {"live_states": []}})
    assert not (out / "operations").exists()


def test_the_repository_rules_name_the_states_whose_lists_were_read_against_the_agencies_records():
    rules = json.loads((ROOT / "data" / "rules.json").read_text())
    assert rules["operations"]["live_states"] == ["AL", "AZ", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"] and OPS.live_states(rules) == ["AL", "AZ", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"]
    # every state named has a list this code reads: its own (data/operation-sources.json status "read") or, where
    # none of its own is read, EPA's permit file ("epa_only")
    rows = {r["state"]: r for r in json.loads((ROOT / "data" / "operation-sources.json").read_text())["jurisdictions"]}
    assert all(rows[st]["status"] in ("read", "epa_only") and rows[st]["sources"] for st in rules["operations"]["live_states"])


def test_only_live_states_are_written_and_the_two_shapes_are_exact(tmp_path):
    result, out = run(tmp_path, fixture_records(), rules={"operations": {"live_states": ["ia", "CA"]}})
    assert sorted(p.name for p in (out / "operations").iterdir()) == ["ca.json", "ia.json", "index.json"]
    index = read(out, "index.json")
    assert set(index) == {"IA", "CA"}
    recs = fixture_records()
    for st, sid in (("IA", "ia-dnr-afo"), ("CA", "ca-ciwqs-cafo")):
        payload = read(out, f"{st.lower()}.json")
        assert set(payload) == STATE_KEYS and payload["state"] == st
        assert set(index[st]) == INDEX_KEYS | {"box", "detail_version"}
        assert payload["sources"] == index[st]["sources"] and [s["source_id"] for s in payload["sources"]] == [sid]
        assert set(payload["sources"][0]) == SOURCE_KEYS
        check_operations_shape(f"operations/{st.lower()}.json", payload)
        # the readers' records as they are, with drawn, detail_cell and releases added (no farm waste record ties
        # here: export/operation_links.py)
        given = {r["operation_id"]: r for r in recs[sid][1]}
        assert [o["operation_id"] for o in payload["operations"]] == sorted(given)
        for o in payload["operations"]:
            assert {k: v for k, v in o.items() if k not in ("drawn", "detail_cell", "releases")} \
                == given[o["operation_id"]]
            assert list(o)[-3:] == ["drawn", "detail_cell", "releases"] and o["releases"] == []
        assert payload["count"] == index[st]["count_listed"] == len(given)
        assert {k: index[st][k] for k in COUNT_KEYS} == operation_counts(payload)
    check_operations_shape("operations/index.json", index)


def test_the_fixture_counts(tmp_path):
    result, out = run(tmp_path, fixture_records())
    index = read(out, "index.json")
    for st in ("IA", "CA", "MT"):
        ops = read(out, f"{st.lower()}.json")["operations"]
        assert index[st]["count_drawn"] == sum(o["drawn"] for o in ops) > 0
        assert index[st]["count_not_in_force"] == sum(o["norm"]["status"] == "not_in_force" for o in ops)
        assert all(o["drawn"] == (o["norm"]["status"] in ("in_force", "not_stated") and o["lat"] is not None)
                   for o in ops)


def test_source_lines_from_the_registry_and_the_readers_index(tmp_path):
    result, out = run(tmp_path, fixture_records())
    src = read(out, "mt.json")["sources"][0]
    assert src == {"source_id": "mt-deq-cafo", "agency": "Example Montana Agency", "title": "Example Montana list",
                   "gives_no_status": False, "listed_as": None, "key_label": None, "data_date": None, "data_date_of": None,
                   "all_in_epa_file": False, "source_updated": "2026-12-22T03:04:49Z", "read_at": AT, "probed_at": None,
                   "last_good": {"read_at": AT}, "held": None, "failure": None, "mapped": True, "mapped_reason": None}


def test_the_registry_files_name_each_source_when_none_is_passed(tmp_path):
    result, out = run(tmp_path, fixture_records(), registry=None)
    for st, sid in (("IA", "ia-dnr-afo"), ("CA", "ca-ciwqs-cafo"), ("MT", "mt-deq-cafo")):
        src = read(out, f"{st.lower()}.json")["sources"][0]
        import yaml
        row = yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())
        assert (src["agency"], src["title"], src["listed_as"]) == (row["attribution"], row["name"], row["listed_as"])
        # in the index's source rows too, the same words
        assert read(out, "index.json")[st]["sources"][0]["listed_as"] == row["listed_as"]


# the agency's own term for an entry of each list, as its registry file gives it (lower case, singular, no article)
LISTED_AS = {"ia-dnr-afo": "animal feeding operation", "ca-ciwqs-cafo": "confined animal facility",
             "mt-deq-cafo": "concentrated animal feeding operation"}


def test_each_registry_file_states_what_its_list_calls_an_entry():
    import yaml
    for sid, words in LISTED_AS.items():
        row = yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())
        assert row["listed_as"] == words and OPS.listed_as(row, sid) == words


def test_every_registry_file_that_gives_listed_as_gives_it_in_its_form():
    import yaml
    seen = 0
    for path in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        row = yaml.safe_load(path.read_text())
        if isinstance(row, dict) and "listed_as" in row:
            seen += 1
            assert OPS.listed_as(row, path.stem) == row["listed_as"]
    assert seen >= len(LISTED_AS)


@pytest.mark.parametrize("value", ["confined animal facility", "animal feeding operation", "feedlot"])
def test_listed_as_is_carried_on_both_source_rows(tmp_path, value):
    reg = {**REGISTRY, "ca-ciwqs-cafo": {**REGISTRY["ca-ciwqs-cafo"], "listed_as": value}}
    result, out = run(tmp_path, fixture_records(), registry=reg)
    assert read(out, "ca.json")["sources"][0]["listed_as"] == value
    assert read(out, "index.json")["CA"]["sources"][0]["listed_as"] == value


def test_a_source_file_without_listed_as_carries_none(tmp_path):
    result, out = run(tmp_path, fixture_records())
    assert read(out, "ca.json")["sources"][0]["listed_as"] is None
    assert read(out, "index.json")["CA"]["sources"][0]["listed_as"] is None


# every value outside the form: capitals, doubled or outer blanks, a hyphen or other mark, an article first or alone,
# and each word a listing never carries
BAD_LISTED_AS = ["Confined animal facility", "a confined animal facility", "the feedlot", "an operation", "a", "the",
                 "confined  animal facility", " confined animal facility", "confined animal facility ", "the-feedlot",
                 "confined-animal facility", "feedlot 2", "", 12, True, ["feedlot"],
                 "polluter", "discharger", "polluting operation", "pollution source", "violation site", "violator",
                 "release site", "spill site", "illegal feedlot", "unpermitted feedlot", "safe feedlot",
                 "clean operation", "contaminated site", "uncontaminated site"]


@pytest.mark.parametrize("value", BAD_LISTED_AS)
def test_a_listed_as_outside_its_form_stops_the_export_naming_the_source_only(tmp_path, value):
    reg = {**REGISTRY, "ca-ciwqs-cafo": {**REGISTRY["ca-ciwqs-cafo"], "listed_as": value}}
    with pytest.raises(ValueError) as e:
        run(tmp_path, fixture_records(), registry=reg)
    assert str(e.value) == "ca-ciwqs-cafo: the source file's listed_as is not in its form"
    assert not (tmp_path / "out" / "operations").exists()        # nothing written: neither source row


@pytest.mark.parametrize("value", BAD_LISTED_AS)
def test_the_source_row_check_refuses_a_bad_listed_as_by_source_id(value):
    with pytest.raises(ValueError, match="^ca-ciwqs-cafo: "):
        OPS.listed_as({"listed_as": value}, "ca-ciwqs-cafo")


# ------------------------------------------------------------------ drawn, by each rule

IA_LIVE = {"operations": {"live_states": ["IA"]}}


def ops_of(out, st="ia"):
    return {o["source_key"]: o for o in read(out, f"{st}.json")["operations"]}


def test_drawn_by_status_and_point(tmp_path):
    recs = [invented("99961"), invented("99962", status="not_stated"), invented("99963", status="not_in_force"),
            invented("99964", lat=None, lon=None)]
    result, out = run(tmp_path, ia_only(*recs), rules=IA_LIVE)
    ops = ops_of(out)
    # Iowa's list holds active and inactive operations: a record with no status is listed, not drawn
    assert {k: o["drawn"] for k, o in ops.items()} == {"99961": True, "99962": False, "99963": False, "99964": False}
    assert ops["99964"]["detail_cell"] is None and ops["99963"]["detail_cell"] == "n42.0_w094.0"
    idx = read(out, "index.json")["IA"]
    assert (idx["count_drawn"], idx["count_listed"], idx["count_not_in_force"]) == (1, 4, 1)


def test_a_stale_list_is_listed_and_not_mapped(tmp_path):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "data_date": "2015-12-03"}}
    result, out = run(tmp_path, ia_only(invented("99961"), invented("99962")), rules=IA_LIVE, registry=reg)
    payload = read(out, "ia.json")
    assert not any(o["drawn"] for o in payload["operations"]) and payload["count"] == 2
    src = payload["sources"][0]
    assert (src["mapped"], src["mapped_reason"], src["data_date"]) == (False, "stale", "2015-12-03")
    assert read(out, "index.json")["IA"]["count_drawn"] == 0 and read(out, "index.json")["IA"]["box"] is None


@pytest.mark.parametrize("days,drawn", [(89, True), (90, False), (91, False)])
def test_a_source_unread_for_90_days_is_listed_and_not_mapped(tmp_path, days, drawn):
    at = datetime(2026, 12, 22, 7, 41, tzinfo=UTC)
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, now=at + timedelta(days=days))
    payload = read(out, "ia.json")
    assert payload["operations"][0]["drawn"] is drawn
    assert payload["sources"][0]["mapped_reason"] == (None if drawn else "unread_90_days")
    assert payload["sources"][0]["read_at"] == AT


# ------------------------------------------------------------------ cells

@pytest.mark.parametrize("lat,lon,want", [
    (42.5, -96.5, "n42.5_w096.5"),               # a corner belongs to the cell it opens
    (42.49999, -96.50001, "n42.0_w097.0"),
    (42.0, -96.0, "n42.0_w096.0"),
    (42.99999, -96.00001, "n42.5_w096.5"),
    (0.0, 0.0, "n00.0_e000.0"),
    (-0.1, -0.1, "s00.5_w000.5"),
    (-33.25, 151.2, "s33.5_e151.0"),
    (5.2, -179.9, "n05.0_w180.0"),
    (7.2, -155.3, "n07.0_w155.5"),               # a small latitude
    (-14.3, -170.3, "s14.5_w170.5"),             # a negative latitude
    (-14.5, -170.5, "s14.5_w170.5"),             # both edges: the cell that starts there
    (13.4, 144.75, "n13.0_e144.5"),              # an eastern longitude
    (42.4999999, -96.5000001, "n42.5_w096.5"),   # rounded to 5 decimals first, then on the edge
    (42.499994, -96.000004, "n42.0_w096.0"),     # -96.000004 rounds to -96.0, the edge of the cell it opens
    (None, -93.5, None),
])
def test_cells_are_half_open_half_degree_boxes_named_by_the_signed_south_west_corner(lat, lon, want):
    assert OPS.cell(lat, lon) == want


def test_a_point_outside_the_states_box_is_listed_with_its_point_and_cell_and_is_not_drawn(tmp_path):
    inside = invented("99961", lat=41.75, lon=-93.25)
    outside = invented("99962", lat=41.2, lon=-97.4)           # west of Iowa's box
    sign_lost = invented("99966", lat=42.1, lon=93.5)           # the longitude without its minus sign
    corner = invented("99967", lat=90.0, lon=180.0)             # a placeholder point
    for r in (outside, sign_lost, corner):
        assert r["point_outside_box"] is True
    result, out = run(tmp_path, ia_only(inside, outside, sign_lost, corner), rules=IA_LIVE)
    ops = ops_of(out)
    assert ops["99962"]["detail_cell"] == "n41.0_w097.5" and ops["99962"]["drawn"] is False
    for key, (lat, lon) in (("99962", (41.2, -97.4)), ("99966", (42.1, 93.5)), ("99967", (90.0, 180.0))):
        o = ops[key]                                             # listed, in the download, point as given, marked
        assert (o["lat"], o["lon"], o["point_outside_box"], o["drawn"]) == (lat, lon, True, False)
    assert ops["99961"]["drawn"] is True
    index = read(out, "index.json")["IA"]
    assert (index["count_drawn"], index["count_listed"]) == (1, 4)
    assert index["box"] == [-93.25, 41.75, -93.25, 41.75]
    assert result["counts"]["IA"]["count_drawn"] == 1


def test_a_saved_read_from_before_a_box_change_exports_with_the_mark_set_from_the_present_box(tmp_path):
    outside = invented("99963", lat=44.5, lon=-93.25)           # north of today's box
    inside = invented("99964", lat=41.75, lon=-93.25)
    assert outside.pop("point_outside_box") is True             # saved without the mark under an earlier box
    inside["point_outside_box"] = True                          # saved with it under an earlier box
    result, out = run(tmp_path, ia_only(outside, inside), rules=IA_LIVE)
    assert "ia-dnr-afo" not in dict(result["failures"])
    ops = ops_of(out)
    assert set(ops) == {"99963", "99964"} and read(out, "ia.json")["count"] == 2


def test_a_saved_read_holding_each_data_sets_time_exports(tmp_path):
    state = tmp_path / "state"
    write_state(state, ia_only(invented("99965")))
    p = state / "ia-dnr-afo.json"
    doc = json.loads(p.read_text())
    doc["source_times"] = {"general": "2026-12-20T10:00:00Z", "individual": "2026-12-21T10:00:00Z"}
    p.write_text(json.dumps(doc))
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state)
    assert "ia-dnr-afo" not in dict(result["failures"]) and set(ops_of(out)) == {"99965"}


# ------------------------------------------------------------------ order and version

# ------------------------------------------------------------------ a source that cannot be read

def test_a_source_with_unreadable_state_contributes_nothing_and_is_named(tmp_path):
    state = tmp_path / "state"
    write_state(state, fixture_records())
    (state / "ca-ciwqs-cafo.json").write_text('{"source_id": "ca-ciwqs-cafo", "operations": [')
    result, out = run(tmp_path, state_dir=state)
    ca = read(out, "ca.json")
    assert ca["count"] == 0 and ca["operations"] == []
    assert ca["sources"][0]["failure"] == {"at": "2026-12-22T09:00:00Z", "kind": "state_unreadable"}
    assert (ca["sources"][0]["mapped"], ca["sources"][0]["mapped_reason"]) == (False, "not_available")
    assert ca["sources"][0]["last_good"] is None
    assert read(out, "index.json")["CA"]["count_listed"] == 0
    assert read(out, "ia.json")["count"] > 0 and read(out, "mt.json")["count"] > 0      # the others go on
    assert result["failures"] == [("ca-ciwqs-cafo", "state_unreadable")]


def test_a_missing_file_a_disagreeing_index_and_a_failing_record_each_have_their_word(tmp_path):
    state = tmp_path / "state"
    write_state(state, fixture_records())
    (state / "mt-deq-cafo.json").unlink()
    index = json.loads((state / "index.json").read_text())
    index["ca-ciwqs-cafo"]["last_good"]["count"] += 1
    (state / "index.json").write_text(json.dumps(index))
    doc = json.loads((state / "ia-dnr-afo.json").read_text())
    doc["operations"][0]["name_as_written"] = "Example Farm 515 555 0101"      # reads as a telephone number
    (state / "ia-dnr-afo.json").write_text(json.dumps(doc))
    result, out = run(tmp_path, state_dir=state)
    assert dict(result["failures"]) == {"mt-deq-cafo": "state_missing", "ca-ciwqs-cafo": "state_unreadable",
                                        "ia-dnr-afo": "record_check"}
    for st in ("ia", "ca", "mt"):
        assert read(out, f"{st}.json")["operations"] == []
    assert b"555 0101" not in b"".join(p.read_bytes() for p in (out / "operations").iterdir())


def test_an_unreadable_index_or_no_state_at_all_never_stops_the_export(tmp_path):
    state = tmp_path / "state"
    write_state(state, fixture_records())
    (state / "index.json").write_text("{")
    result, out = run(tmp_path, state_dir=state)
    assert dict(result["failures"]) == dict.fromkeys(("ia-dnr-afo", "ca-ciwqs-cafo", "mt-deq-cafo"),
                                                     "state_unreadable")
    result, out = run(tmp_path, state_dir=tmp_path / "nothing")
    assert dict(result["failures"]) == dict.fromkeys(("ia-dnr-afo", "ca-ciwqs-cafo", "mt-deq-cafo"), "state_missing")
    assert read(out, "index.json")["IA"]["count_listed"] == 0


def test_the_export_never_changes_the_readers_state(tmp_path):
    state = tmp_path / "state"
    write_state(state, fixture_records())
    (tmp_path / "state.next").mkdir()                           # an unfinished swap is the readers' to recover
    before = {p.name: p.read_bytes() for p in state.iterdir()}
    run(tmp_path, state_dir=state)
    assert {p.name: p.read_bytes() for p in state.iterdir()} == before and (tmp_path / "state.next").exists()


# ------------------------------------------------------------------ the contract

@pytest.mark.parametrize("bad", [
    lambda p, i: p["IA"].__setitem__("rows", [["99961", 42.0, -93.5]]),
    lambda p, i: p["IA"].__setitem__("operations", {"99961": {"name": "Example Hollow Farm"}}),
    lambda p, i: i["IA"].__setitem__("detail", {"99961": {"name": "Example Hollow Farm"}}),
    lambda p, i: i["IA"].__setitem__("detail_version", "NOT-HEX"),
])
def test_a_payload_outside_the_published_shape_fails_the_export_and_writes_nothing(tmp_path, monkeypatch, bad):
    real = OPS.build

    def broken(*a, **kw):
        payloads, index, unmapped = real(*a, **kw)
        bad(payloads, index)
        return payloads, index, unmapped
    monkeypatch.setattr(OPS, "build", broken)
    with pytest.raises(ValueError) as err:
        run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE)
    assert str(err.value) == CONTRACT_FAILURE
    assert not (tmp_path / "out" / "operations").exists()


# ------------------------------------------------------------------ the removal gate, end to end

GONE_ID, GONE_TEXT_KEY, ADDRESS_KEY, POINT_KEY = "99971", "99972", "99973", "99974"
PLANTED = "Example Quillwort Holdings"
ADDRESS = "4321 Example Fernbrook Lane"
LAT, LON = 42.87654, -91.23456


def gate_records():
    return [
        invented(GONE_ID, name="Example Cedarvale Farm", lat=42.11111, lon=-93.11111),
        invented(GONE_TEXT_KEY, name="Example Juniperhill Farm", lat=42.22222, lon=-93.22222),
        invented(ADDRESS_KEY, name="Example Larchmont Farm", address_as_written=ADDRESS, lat=42.33333, lon=-93.33333),
        invented(POINT_KEY, name="Example Maplecrest Farm", lat=LAT, lon=LON),
        invented("99975", name=f"{PLANTED} North", lat=42.55555, lon=-93.55555),
        invented("99976", name="Example Oakridge Farm", point_words=f"barn of {PLANTED}", lat=42.66666,
                 lon=-93.66666),
        invented("99977", name="Example Pinegrove Farm", lat=42.77777, lon=-93.77777),
        invented("99978", name="Example Quince Farm", status="not_stated", lat=42.88888, lon=-93.88888),
    ]


def gate_requests():
    return [
        {"id": "gate-1", "added": "2026-12-22", "kind": "record", "match": f"ia-dnr-afo:{GONE_ID}"},
        {"id": "gate-2", "added": "2026-12-22", "kind": "record", "match": "Example Juniperhill Farm"},
        {"id": "gate-3", "added": "2026-12-22", "kind": "field", "match": "address_as_written",
         "scope": {"operation_id": f"ia-dnr-afo:{ADDRESS_KEY}"}},
        {"id": "gate-4", "added": "2026-12-22", "kind": "field", "match": "lat",
         "scope": {"operation_id": f"ia-dnr-afo:{POINT_KEY}"}},
        {"id": "gate-5", "added": "2026-12-22", "kind": "text", "match": PLANTED},
    ]


def removed_forms(key):
    oid = f"ia-dnr-afo:{key}"
    return [oid, oid.upper(), oid.replace(":", "%3A"), oid.replace(":", "%3a"), oid.replace(":", "~3A"),
            oid.replace(":", "~3a"), key]


def export_with_requests(tmp_path, records, requests, earlier=True, broken_ca=True):
    """The export's own path: the inputs registered (as build/removal_inputs.publication_inputs registers every file
    under data/, the readers' state included), the operations export, coverage's farm_operations written beside it,
    then the removal code's publish and enforce over everything written. Before it: an earlier generation published
    without the requests, a leftover of an interrupted run beside it and in the staging folder. Returns the folder,
    the bytes of every file as the export first wrote them, and the lines it logged."""
    from export import coverage as cov
    state = tmp_path / "state"
    others = {k: v for k, v in fixture_records().items() if k != "ia-dnr-afo"}
    write_state(state, {"ia-dnr-afo": ("IA", records, None), **others})
    out = tmp_path / "out"
    if earlier:
        OPS.export(out, state_dir=state, rules=LIVE, registry=REGISTRY, now=NOW)       # no request yet
        import shutil
        shutil.copytree(out / "operations", out / ".operations.4242.old")             # an interrupted run's copy
        shutil.copytree(out / "operations", (OPS.BUILD_DIR / OPS.LEGACY_STAGING) / "old")
    if broken_ca:
        doc = json.loads((state / "ca-ciwqs-cafo.json").read_text())
        doc["operations"][0]["state"] = []                                            # breaks California's reader
        (state / "ca-ciwqs-cafo.json").write_text(json.dumps(doc))
    policy = RemovalList(requests)
    for p in sorted(state.iterdir()):
        policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        result = OPS.export(out, state_dir=state, rules=LIVE, registry=REGISTRY, now=NOW)
        log = [OPS.summary(result)]
        index = json.loads((out / "operations" / "index.json").read_text())
        rows = {st: {"state": st, "sources": [], "status": "read"} for st in ("IA", "CA", "MT")}
        (out / "coverage.json").write_text(json.dumps({"states": {
            st: {"farm_operations": b} for st, b in cov.farm_operations(rows, LIVE, index).items()}}))
        first = {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}
        policy.publish(out)
        policy.enforce(out)
        policy.check_operations_contract(out)
    finally:
        ACTIVE.reset(token)
    return out, first, log


def test_the_removal_gate_end_to_end(tmp_path):
    fixture_ia = IA.build(json.loads((FIX / "ia-afo-rows.json").read_text()), AT)[0]
    out, first, log = export_with_requests(tmp_path, gate_records() + fixture_ia, gate_requests())
    # every file left anywhere under out/, hidden ones included; nothing staged under out/ or left in staging
    files = sorted(p for p in out.rglob("*") if p.is_file())
    assert [p.relative_to(out).as_posix() for p in files] == ["coverage.json", "operations/ca.json",
                                                              "operations/ia.json", "operations/index.json",
                                                              "operations/mt.json"]
    assert sorted(first) == [p.relative_to(out).as_posix() for p in files]
    assert not (OPS.BUILD_DIR / OPS.LEGACY_STAGING).exists()
    for blob in [b"\n".join(p.read_bytes() for p in files), b"\n".join(first.values()), "\n".join(log).encode()]:
        for key in (GONE_ID, GONE_TEXT_KEY):
            for form in removed_forms(key):
                assert form.encode() not in blob, form
        for text in ("Example Cedarvale Farm", "Example Juniperhill Farm", PLANTED, ADDRESS, str(LAT), str(LON),
                     "4321", "Fernbrook", "Quillwort"):
            assert text.encode() not in blob, text
    ia = read(out, "ia.json")
    ops = {o["source_key"]: o for o in ia["operations"]}
    assert GONE_ID not in ops and GONE_TEXT_KEY not in ops
    # the field requests: the address gone from its own record, the point gone whole: listed, not drawn
    assert "address_as_written" not in ops[ADDRESS_KEY] and ops[ADDRESS_KEY]["drawn"] is True
    assert "lat" not in ops[POINT_KEY] and "lon" not in ops[POINT_KEY]
    assert ops[POINT_KEY]["drawn"] is False and ops[POINT_KEY]["detail_cell"] is None
    assert ops["99975"]["name_as_written"] == "[removed on request] North"
    assert ops["99976"]["point_words"] == "barn of [removed on request]"
    assert ops["99978"]["drawn"] is False                                  # no status on a list with statuses
    # a broken California record leaves California out whole; the others go on
    assert read(out, "ca.json")["operations"] == [] and read(out, "ca.json")["sources"][0]["failure"]["kind"] \
        == "record_check"
    # counts equal the records that remain, and no count from before the requests is left in a source line
    index = read(out, "index.json")
    cover = json.loads((out / "coverage.json").read_text())["states"]
    assert ia["count"] == len(ia["operations"]) == len(gate_records()) - 2 + len(fixture_ia)
    for st in ("IA", "CA", "MT"):
        payload = read(out, f"{st.lower()}.json")
        counts = {k: index[st][k] for k in ("count_drawn", "count_listed", "count_not_in_force")}
        assert counts == {k: v for k, v in operation_counts(payload).items() if k in counts} \
            == cover[st]["farm_operations"]["counts"]
        assert index[st]["count_epa_unpermitted"] == operation_counts(payload)["count_epa_unpermitted"] == 0
        for src in payload["sources"] + index[st]["sources"] + cover[st]["farm_operations"]["lists"]:
            assert list(_numbers(src)) == []
    assert index["IA"]["count_drawn"] == sum(o["drawn"] for o in ia["operations"])
    # the version is everything the popup prints, as published
    assert index["IA"]["detail_version"] == OPS.detail_version(ia["operations"], ia["sources"])


def test_without_requests_the_same_path_writes_the_same_bytes(tmp_path):
    a, first, log = export_with_requests(tmp_path / "a", gate_records(), [], broken_ca=False)
    token = ACTIVE.set(None)
    try:
        write_state(tmp_path / "b" / "state", {"ia-dnr-afo": ("IA", gate_records(), None),
                                               **{k: v for k, v in fixture_records().items() if k != "ia-dnr-afo"}})
        OPS.export(tmp_path / "b" / "out", state_dir=tmp_path / "b" / "state", rules=LIVE, registry=REGISTRY, now=NOW)
    finally:
        ACTIVE.reset(token)
    for name in ("ia.json", "index.json"):
        assert (a / "operations" / name).read_bytes() == (tmp_path / "b" / "out" / "operations" / name).read_bytes()


@pytest.mark.parametrize("name,payload", [
    ("operations/points.json", {"IA": [["99977", 42.77777, -93.77777]]}),
    ("operations/ia.json", {"source_id": "ia-dnr-afo", "rows": [["99977", 42.77777, -93.77777]]}),
    ("operations/detail.json", {"IA": {"ia-dnr-afo": {"99977": {"name": "Example Pinegrove Farm"}}}}),
])
def test_a_payload_outside_the_contract_beside_the_export_fails_it(tmp_path, name, payload):
    state = tmp_path / "state"
    write_state(state, ia_only(*gate_records()))
    policy = RemovalList(gate_requests())
    for p in sorted(state.iterdir()):
        policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        out = tmp_path / "out"
        OPS.export(out, state_dir=state, rules=IA_LIVE, registry=REGISTRY, now=NOW)
        (out / name).write_text(json.dumps(payload))
        with pytest.raises(ValueError) as err:
            policy.publish(out)
        assert str(err.value) == CONTRACT_FAILURE
    finally:
        ACTIVE.reset(token)


# ------------------------------------------------------------------ the wiring

def test_the_export_prepares_the_operations_before_the_event_files_and_writes_them_once_beside_the_registry_files():
    # prepared (the requests applied) before any event file is written, so each farm waste record is tied as its file
    # is written (export/operation_links.py); written once, with the ties, after the outfalls
    text = (ROOT / "pipeline" / "export" / "build.py").read_text()
    assert "operations_mod.export(" not in text
    assert text.count("operations_mod.prepare(") == text.count("operations_mod.finish(") == 1
    assert text.index("[filtered(v) for v in inputs]") < text.index("operations_mod.prepare(") \
        < text.index("write_event(OUT_DIR / rec[\"file\"]") < text.index('phase_done("outfalls")') \
        < text.index("linker.apply(") < text.index("operations_mod.finish(") < text.index("removals.publish(OUT_DIR)")


def test_out_rules_carries_the_operations_switch_only_once_a_state_is_on_it():
    from export.build import live_rules
    rules = json.loads((ROOT / "data" / "rules.json").read_text())
    rules["operations"] = {"live_states": []}
    assert "operations" not in live_rules(rules, {"IA"})
    rules["operations"] = {"live_states": ["IA"]}
    assert live_rules(rules, {"IA"})["operations"] == {"live_states": ["IA"]}
    # as the repository's rules stand
    rules = json.loads((ROOT / "data" / "rules.json").read_text())
    assert live_rules(rules, {"AL", "AZ", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"})["operations"]["live_states"] == ["AL", "AZ", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "SC", "SD", "TN", "TX", "UT", "VA", "VT", "WA", "WI", "WV", "WY"]


# ------------------------------------------------------------------ the hourly refresh restores the lists read only

def refresh_steps():
    import yaml
    w = yaml.safe_load((ROOT / ".github" / "workflows" / "refresh.yml").read_text())
    return w["jobs"]["refresh"]["steps"]


def test_the_refresh_restores_the_operations_read_only_after_its_build_state():
    steps = refresh_steps()
    names = [s.get("name", "") for s in steps]
    rb = names.index("Restore pipeline state from R2")
    ra = next(i for i, n in enumerate(names) if n.startswith("Restore the state assessments"))
    ro = next(i for i, n in enumerate(names) if n.startswith("Restore the feeding operations"))
    assert rb < ra < ro < next(i for i, n in enumerate(names) if n.startswith("Refresh ("))
    script = steps[ro]["run"]
    # one attempt, within the optional cap that keeps the state save's reserve: never the three 300-second tries
    assert 'fetch("state/operations.tar.gz", Path("operations.tar.gz"), tries=1,' in script
    assert 'budget_s=s.optional_budget("marker")' in script
    assert "state_paths.py fetch state/operations.tar.gz" not in script
    assert "-m operations.base restore ../operations.tar.gz" in script
    assert "exit 1" not in script                                        # never stops the refresh
    assert steps[ro]["if"] == steps[ra]["if"]
    assert "state/operations" not in (ROOT / ".github/workflows/refresh.yml").read_text().split(
        "Restore the feeding operations")[1].split("rm -f operations.tar.gz")[1]   # restored only, never saved
    assert "operations" not in (ROOT / "scripts" / "upload-current.sh").read_text()


KS_KEY = "state/ks-sos-register-kdhe-livestock.tar.gz"


def test_the_refresh_merges_the_kansas_read_after_the_operations_restore_read_only_and_never_fails():
    steps = refresh_steps()
    names = [s.get("name", "") for s in steps]
    ro = next(i for i, n in enumerate(names) if n.startswith("Restore the feeding operations"))
    mk = next(i for i, n in enumerate(names) if n.startswith("Merge the Kansas Register read"))
    # after the restore that replaces data/build/operations whole, before the export
    assert ro < mk < next(i for i, n in enumerate(names) if n.startswith("Refresh ("))
    step = steps[mk]
    script = step["run"]
    assert step["if"] == steps[ro]["if"]
    assert "continue-on-error" not in step
    # never stops the refresh: no exit, and the merge's failure is a warning
    assert "exit " not in script and "set -e" not in script
    merge = next(line for line in script.splitlines() if "operations.base merge-delivered" in line)
    follow = script.split(merge, 1)[1].lstrip().splitlines()[0]
    assert follow.startswith('|| echo "::warning::')
    fetch = next(line for line in script.splitlines() if "s.fetch(" in line)
    assert f's.fetch("{KS_KEY}"' in fetch and "tries=1" in fetch and fetch.rstrip().endswith("|| rc=$?")
    # read only: the key is fetched in this step alone and never put, saved or deleted anywhere in the workflow
    text = (ROOT / ".github/workflows/refresh.yml").read_text()
    for i, s in enumerate(steps):
        if i != mk:
            assert KS_KEY not in (s.get("run") or "") and "ks-sos-register" not in (s.get("run") or "")
    commands = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    for word in ("put", "save", "upload", "delete", "wrangler r2 object"):
        assert word not in commands, word
    assert set(step["env"]) == {"CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"}
    assert "ks-sos-register" not in (ROOT / "scripts" / "upload-current.sh").read_text()
    assert text.count(KS_KEY) == 4      # the header's note, the step's name, its fetch and its warning


def _refresh(tmp_path, monkeypatch, archive: bytes | None, copy_in_build_state: bool, r2: dict | None = None,
             records: bytes | None = None):
    import shutil
    import test_state_workflows as TSW
    TSW.checkout(tmp_path)
    for key, body in (r2 or {}).items():            # other objects in R2 (key: bytes)
        (tmp_path / "r2" / key).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "r2" / key).write_bytes(body)
    shutil.copytree(ROOT / "pipeline" / "operations", tmp_path / "pipeline" / "operations",
                    ignore=shutil.ignore_patterns("__pycache__"))
    if copy_in_build_state:                     # the copy an earlier run left inside the build state
        write_state(tmp_path / "data" / "build" / "operations", ia_only(invented("99961")))
    if archive is not None:
        (tmp_path / "r2" / "state").mkdir(parents=True, exist_ok=True)
        (tmp_path / "r2" / "state" / "operations.tar.gz").write_bytes(archive)
    if records is not None:
        (tmp_path / "r2" / "state").mkdir(parents=True, exist_ok=True)
        (tmp_path / "r2" / "state" / "operation-records.tar.gz").write_bytes(records)
    return TSW.simulate("refresh.yml", tmp_path)


def _archive(tmp_path) -> bytes:
    root = tmp_path / "packroot"
    write_state(root / "data" / "build" / "operations", ia_only(invented("99961"), invented("99962")))
    assert base.pack(tmp_path / "ops.tar.gz", root=root) == 0
    return (tmp_path / "ops.tar.gz").read_bytes()


def _restored_keys(tmp_path):
    doc = json.loads((tmp_path / "run" / "data" / "build" / "operations" / "ia-dnr-afo.json").read_text())
    return [o["source_key"] for o in doc["operations"]]


def test_the_refreshs_kansas_merge_says_not_read_yet_or_warns_and_never_fails(tmp_path, monkeypatch):
    # nothing delivered: "not read yet"; a cut archive: the warning, and the state keeps what it held
    (tmp_path / "run").mkdir()
    r = _refresh(tmp_path / "run", monkeypatch, _archive(tmp_path), copy_in_build_state=False)
    assert not r["failed"], r["log"]
    assert "ks-sos-register-kdhe-livestock: not read yet (no read delivered from the Mac's runner)" in r["log"]
    (tmp_path / "cut" / "run").mkdir(parents=True)
    r = _refresh(tmp_path / "cut" / "run", monkeypatch, _archive(tmp_path), copy_in_build_state=False,
                 r2={KS_KEY: b"\x1f\x8b not a whole archive"})
    assert not r["failed"], r["log"]
    assert "the Kansas Register read the Mac delivered could not be merged; the state keeps what it held" in r["log"]
    assert _restored_keys(tmp_path / "cut") == ["99961", "99962"]


def test_the_refresh_restores_this_weeks_lists_over_the_build_states_copy(tmp_path, monkeypatch):
    archive = _archive(tmp_path)
    (tmp_path / "run").mkdir()
    r = _refresh(tmp_path / "run", monkeypatch, archive, copy_in_build_state=True)
    assert not r["failed"], r["log"]
    assert _restored_keys(tmp_path) == ["99961", "99962"]


@pytest.mark.parametrize("archive", [None, b"\x1f\x8b not a whole archive"])
def test_a_missing_or_unreadable_archive_keeps_the_copy_and_never_fails_the_refresh(tmp_path, monkeypatch, archive):
    (tmp_path / "run").mkdir()
    r = _refresh(tmp_path / "run", monkeypatch, archive, copy_in_build_state=True)
    assert not r["failed"], r["log"]
    assert _restored_keys(tmp_path) == ["99961"]
    if archive is not None:
        assert "state/operations.tar.gz could not be read; the export uses the copy in the build state" in r["log"]


def test_the_refresh_restores_the_record_readers_state_read_only_beside_the_lists():
    steps = refresh_steps()
    names = [s.get("name", "") for s in steps]
    ro = next(i for i, n in enumerate(names) if n.startswith("Restore the feeding operations"))
    rr = next(i for i, n in enumerate(names) if n.startswith("Restore the operation records"))
    assert ro < rr < next(i for i, n in enumerate(names) if n.startswith("Refresh ("))
    script = steps[rr]["run"]
    assert 'fetch("state/operation-records.tar.gz", Path("operation-records.tar.gz"), tries=1,' in script
    assert 'budget_s=s.optional_budget("marker")' in script
    assert "-m operations.base restore --records ../operation-records.tar.gz" in script
    assert "exit 1" not in script and steps[rr]["if"] == steps[ro]["if"]
    text = (ROOT / ".github/workflows/refresh.yml").read_text()
    assert "object put dirtywaterwatch-data/state/operation-records" not in text      # restored only, never saved
    assert "operation-records" not in (ROOT / "scripts" / "upload-current.sh").read_text()


def _records_archive(tmp_path) -> bytes:
    from test_operations_base import syn_records
    root = tmp_path / "recroot"
    syn_records(root / "data" / "build" / "operation-records")
    assert base.pack(tmp_path / "rec.tar.gz", root=root, records=True) == 0
    return (tmp_path / "rec.tar.gz").read_bytes()


@pytest.mark.parametrize("records", ["whole", None, "unreadable"])
def test_the_refresh_restores_the_records_beside_the_lists_and_never_fails_without_them(tmp_path, monkeypatch,
                                                                                     records):
    archive = _archive(tmp_path)
    given = {"whole": _records_archive(tmp_path), None: None, "unreadable": b"\x1f\x8b not a whole archive"}[records]
    (tmp_path / "run").mkdir()
    r = _refresh(tmp_path / "run", monkeypatch, archive, copy_in_build_state=False, records=given)
    assert not r["failed"], r["log"]
    assert _restored_keys(tmp_path) == ["99961", "99962"]                  # the lists, whatever the records
    restored = tmp_path / "run" / "data" / "build" / "operation-records" / "us-epa-icis-farm-history.json"
    assert restored.exists() == (records == "whole")
    if records == "unreadable":
        assert "state/operation-records.tar.gz could not be read; the export uses the copy in the build state" in r["log"]
    if records is None:
        assert "no operation records in R2 yet" in r["log"]


def test_a_source_of_a_state_that_is_not_live_is_never_read(tmp_path, monkeypatch):
    state = tmp_path / "state"
    write_state(state, fixture_records())
    seen = []
    real = OPS.read_source
    monkeypatch.setattr(OPS, "read_source", lambda d, sid, e, older=None: seen.append(sid) or real(d, sid, e, older))
    result, out = run(tmp_path, state_dir=state, rules=IA_LIVE)
    assert seen == ["ia-dnr-afo"] and result["failures"] == []


def test_animal_entries_stay_exactly_as_the_readers_write_them(tmp_path):
    animals = [{"label": "Head", "kind": "Example cattle", "count": 120}, {"label": "Animal units", "kind": None,
                                                                          "count": 84.5}]
    result, out = run(tmp_path, ia_only(invented("99961", animals_as_written=animals)), rules=IA_LIVE)
    assert read(out, "ia.json")["operations"][0]["animals_as_written"] == animals
    recs = fixture_records()
    result, out = run(tmp_path / "f", recs)
    given = {r["operation_id"]: r["animals_as_written"] for r in recs["ca-ciwqs-cafo"][1]}
    assert {o["operation_id"]: o["animals_as_written"] for o in read(out, "ca.json")["operations"]} == given


@pytest.mark.parametrize("kind,published", [("count_mismatch", "count_mismatch"), ("state_write", "state_write"),
                                            ("Example Secret Orchard", "unknown"), (["bot_check"], "unknown"),
                                            ({"kind": "request"}, "unknown"), (7, "unknown")])
def test_a_held_read_and_a_reader_failure_are_named_by_time_and_fixed_word_only(tmp_path, kind, published):
    state = tmp_path / "state"
    write_state(state, ia_only(invented("99960")))
    index = json.loads((state / "index.json").read_text())
    index["ia-dnr-afo"]["held"] = {"read_at": "2026-12-29T07:41:00Z", "count": 1}
    index["ia-dnr-afo"]["failure"] = {"at": "Example Secret Time", "kind": kind,
                                      "text": "4 rows read where the layer states 5", "barrier": "example barrier"}
    (state / "index.json").write_text(json.dumps(index))
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state)
    src = read(out, "ia.json")["sources"][0]
    assert src["held"] == {"read_at": "2026-12-29T07:41:00Z"}
    assert src["failure"] == {"at": None, "kind": published}
    blob = b"".join(p.read_bytes() for p in (out / "operations").iterdir()) + OPS.summary(result).encode()
    for text in (b"layer states", b"example barrier", b"Secret"):
        assert text not in blob
    assert result["failures"] == [("ia-dnr-afo", published)]


@pytest.mark.parametrize("kind", ["error", "transport"])
def test_the_class_and_place_of_an_unexpected_error_never_reach_an_exported_file(tmp_path, kind):
    state = tmp_path / "state"
    write_state(state, ia_only(invented("99959")))
    index = json.loads((state / "index.json").read_text())
    index["ia-dnr-afo"]["failure"] = {"at": "2026-12-29T07:41:00Z", "kind": kind,
                                      "text": "the reader stopped on an unexpected error",
                                      "raised": "KeyError at us_epa_icis_cafo.py:538"}
    (state / "index.json").write_text(json.dumps(index))
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state)
    src = read(out, "ia.json")["sources"][0]
    assert src["failure"] == {"at": "2026-12-29T07:41:00Z", "kind": kind}
    blob = b"".join(p.read_bytes() for p in out.rglob("*") if p.is_file()) + OPS.summary(result).encode()
    for text in (b"KeyError", b"us_epa_icis_cafo.py", b":538", b"raised"):
        assert text not in blob
    assert result["failures"] == [("ia-dnr-afo", kind)]


def test_a_source_id_the_index_names_without_a_registry_file_is_never_read(tmp_path):
    state = tmp_path / "state"
    write_state(state, {**ia_only(invented("99960")), "ia-example-list": ("IA", [
        operation("ia-example-list", "1", "IA", name_as_written="Example Hollow Farm", read_at=AT, lat=42.1,
                  lon=-93.1, point_basis="site",
                  norm={"family": "cattle", "status": "in_force", "class_as_listed": None})], None)})
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state)
    assert [s["source_id"] for s in read(out, "ia.json")["sources"]] == ["ia-dnr-afo"]
    reg = {**REGISTRY, "ia-example-list": {"name": "Example list"}}
    # with its registry file and a row that does not name it: read, and exported nowhere
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state, registry=reg)
    assert [s["source_id"] for s in read(out, "ia.json")["sources"]] == ["ia-dnr-afo"]
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state, registry=reg,
                      operation_rows={"IA": {"state": "IA", "sources": ["ia-dnr-afo", "ia-example-list"]}})
    assert [s["source_id"] for s in read(out, "ia.json")["sources"]] == ["ia-dnr-afo", "ia-example-list"]


@pytest.mark.parametrize("flag,drawn", [(True, True), (False, False), ("true", False), (1, False), (None, False)])
def test_no_status_is_drawn_only_on_a_list_of_current_permits(tmp_path, flag, drawn):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], **({} if flag is None else {"lists_only_current": flag})}}
    result, out = run(tmp_path, ia_only(invented("99961", status="not_stated"), invented("99962")), rules=IA_LIVE,
                      registry=reg)
    assert ops_of(out)["99961"]["drawn"] is drawn
    assert read(out, "index.json")["IA"]["count_drawn"] == 1 + drawn


def test_only_the_lists_without_a_status_column_declare_a_flag_and_any_declaration_is_true_or_absent():
    import yaml
    current, no_status = set(), set()
    for name in base.READERS:
        sid = __import__(f"operations.{name}", fromlist=["SOURCE_ID"]).SOURCE_ID
        row = yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())
        assert not ("lists_only_current" in row and "gives_no_status" in row), sid
        if "lists_only_current" in row:
            assert row["lists_only_current"] is True, sid          # true or absent, never false or a word
            assert row["lists_only_current_basis"]["quote"], sid   # the agency's own sentence, quoted
            current.add(sid)
        if "gives_no_status" in row:
            assert row["gives_no_status"] is True, sid
            no_status.add(sid)
        assert OPS.no_status_kind(row, sid) == ("current" if sid in current else "no_status" if sid in no_status
                                                else None)
        assert row.get("data_date") is None or OPS.data_date(row, sid)[1] is not None
    # New York's, Indiana's and Illinois' layers and North Carolina's and Mississippi's lists have no status column,
    # Pennsylvania's report, Georgia's list of covered facilities, Idaho's feedlot layer and Utah's layer of permit
    # sites neither, nor Kansas' notices of proposed permits, and no agency says its list holds current permits only;
    # Washington's layer says it holds every active dairy (Idaho's dairy layer gives status letters: neither flag)
    assert current == {"wa-wsda-dairies"} and no_status == {"in-idem-cfo", "ny-dec-cafo", "nc-deq-afo", "il-iepa-afo",
                                                             "ms-mdeq-afo", "or-oda-cafo", "vt-aafm-lfo-mfo",
                                                             "pa-dep-cafo", "ga-epd-gag930000", "id-isda-feedlots",
                                                             "ut-ugrc-updes-cafo", "ks-sos-register-kdhe-livestock"}


# ------------------------------------------------------------------ a list that gives no status

def test_is_drawn_for_the_three_kinds_of_source():
    from export.operation_counts import is_drawn
    rec = {"source_id": "ia-dnr-afo", "lat": 42.0, "lon": -93.0, "norm": {"status": "not_stated"}}
    assert is_drawn(rec) is False                                                  # a list with a status column
    assert is_drawn(rec, set(), {"ia-dnr-afo"}) is True                            # a list of current permits
    assert is_drawn(rec, set(), set(), {"ia-dnr-afo"}) is True                     # a list that gives no status
    assert is_drawn(rec, {"ia-dnr-afo"}, set(), {"ia-dnr-afo"}) is False           # not mapped
    assert is_drawn({**rec, "lat": None}, set(), set(), {"ia-dnr-afo"}) is False   # no point
    assert is_drawn(rec, set(), set(), {"other-list"}) is False                    # another source's flag
    assert is_drawn({**rec, "point_outside_box": True}, set(), set(), {"ia-dnr-afo"}) is False  # outside the box
    for status, drawn in (("in_force", True), ("not_in_force", False)):
        assert is_drawn({**rec, "norm": {"status": status}}, set(), set(), {"ia-dnr-afo"}) is drawn


@pytest.mark.parametrize("flag,drawn", [(True, True), (False, False), ("true", False), (1, False), (None, False)])
def test_no_status_is_drawn_on_a_list_that_gives_no_status_and_the_source_line_says_so(tmp_path, flag, drawn):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], **({} if flag is None else {"gives_no_status": flag})}}
    recs = [invented("99961", status="not_stated"), invented("99962"), invented("99963", status="not_stated",
                                                                                   lat=None, lon=None)]
    recs = [{**r, "status_as_written": None} for r in recs]       # a list that gives no status writes none
    result, out = run(tmp_path, ia_only(*recs), rules=IA_LIVE, registry=reg)
    assert ops_of(out)["99961"]["drawn"] is drawn and ops_of(out)["99963"]["drawn"] is False
    idx = read(out, "index.json")["IA"]
    assert (idx["count_drawn"], idx["count_listed"], idx["count_not_in_force"]) == (1 + drawn, 3, 0)
    assert read(out, "ia.json")["sources"][0]["gives_no_status"] is drawn
    assert idx["sources"][0]["gives_no_status"] is drawn


def test_the_counts_check_reads_a_list_that_gives_no_status():
    from export.operation_counts import check_operation_counts, recount_operations
    op = {"operation_id": "ia-dnr-afo:1", "source_id": "ia-dnr-afo", "source_key": "1", "lat": 42.0, "lon": -93.0,
          "norm": {"status": "not_stated"}, "drawn": True}
    payloads = {"IA": {"state": "IA", "sources": [], "count": 0, "operations": [op]}}
    index = {"IA": {"count_drawn": 0, "count_listed": 0, "count_not_in_force": 0, "sources": []}}
    recount_operations(payloads, index, (), (), {"ia-dnr-afo"})
    assert {k: index["IA"][k] for k in ("count_drawn", "count_listed", "count_not_in_force")} == {
        "count_drawn": 1, "count_listed": 1, "count_not_in_force": 0}
    check_operation_counts(payloads, index, (), (), {"ia-dnr-afo"})
    # without the flag the drawn mark and the count disagree with the rule
    with pytest.raises(ValueError, match="drawn mark"):
        check_operation_counts(payloads, index)
    with pytest.raises(ValueError, match="index counts"):
        check_operation_counts({"IA": {**payloads["IA"], "operations": [{**op, "drawn": False}]}}, index)


@pytest.mark.parametrize("both", [(True, True), (True, False), (False, True)])
def test_a_source_file_that_sets_both_flags_stops_the_export_naming_the_source_only(tmp_path, both):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "lists_only_current": both[0], "gives_no_status": both[1]}}
    with pytest.raises(ValueError) as e:
        run(tmp_path, ia_only(invented("99961", status="not_stated")), rules=IA_LIVE, registry=reg)
    assert str(e.value) == "ia-dnr-afo: the source file sets both lists_only_current and gives_no_status"
    assert not (tmp_path / "out" / "operations").exists()


@pytest.mark.parametrize("where", ["record", "permit"])
def test_a_list_that_gives_no_status_holding_a_status_stops_the_export_naming_the_source_only(tmp_path, where):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "gives_no_status": True}}
    quiet = invented("99961", status="not_stated", status_as_written=None)
    if where == "record":
        loud = invented("99962", status="not_stated", status_as_written="Example Word")
    else:
        loud = invented("99962", status="not_stated", status_as_written=None,
                        permits=[{"number": "EX9999", "status_as_written": "Example Word"}])
    with pytest.raises(ValueError) as e:
        run(tmp_path, ia_only(quiet, loud), rules=IA_LIVE, registry=reg)
    assert str(e.value) == "ia-dnr-afo: the source file sets gives_no_status and a record gives a status"
    assert "Example Word" not in str(e.value) and not (tmp_path / "out" / "operations").exists()
    # the same records on a list with a status column, or with the record's status gone, export
    run(tmp_path / "a", ia_only(quiet, loud), rules=IA_LIVE)
    run(tmp_path / "b", ia_only(quiet), rules=IA_LIVE, registry=reg)
    assert read(tmp_path / "b" / "out", "ia.json")["sources"][0]["gives_no_status"] is True


def test_new_york_and_indiana_fixtures_are_drawn_from_their_source_files(tmp_path):
    from operations import in_idem_cfo as IN, ny_dec_cafo as NY
    inr = IN.build(json.loads((FIX / "in-cfo-rows.json").read_text()), AT, "2026-04-19T20:00:00Z")[0]
    nyr = NY.build(json.loads((FIX / "ny-cafo-rows.json").read_text()), AT)[0]
    sources = {"in-idem-cfo": ("IN", inr, "2026-04-19T20:00:00Z"), "ny-dec-cafo": ("NY", nyr, None)}
    result, out = run(tmp_path, sources, rules={"operations": {"live_states": ["IN", "NY"]}}, registry=None)
    for st, recs in (("in", inr), ("ny", nyr)):
        payload = read(out, f"{st}.json")
        assert payload["sources"][0]["gives_no_status"] is True
        drawn = [o for o in payload["operations"] if o["drawn"]]
        assert len(drawn) == sum(1 for r in recs if r["lat"] is not None and not r.get("point_outside_box")) > 0
        assert read(out, "index.json")[st.upper()]["count_not_in_force"] == 0
    assert result["counts"]["IN"]["count_drawn"] == 7 and result["counts"]["NY"]["count_drawn"] == 3


@pytest.mark.parametrize("data_date,stale", [("2023-12-22", False), ("2023-12-21", True), ("2026-01-01", False),
                                             # a year or a month: judged by the last day of the period it states
                                             ("2023", False), ("2022", True), ("2017", True), ("2023-12", False),
                                             ("2023-11", True), ("2024-02", False), ("2020-02", True)])
def test_the_three_year_rule_reads_the_lists_own_date_against_the_export(tmp_path, data_date, stale):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "data_date": data_date}}
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, registry=reg)
    src = read(out, "ia.json")["sources"][0]
    assert src["mapped_reason"] == ("stale" if stale else None)
    assert src["data_date"] == data_date                    # as the source file states it, never widened to a day


@pytest.mark.parametrize("data_date,end", [("2017", date(2017, 12, 31)), ("2017-06", date(2017, 6, 30)),
                                           ("2024-02", date(2024, 2, 29)), ("2023-02", date(2023, 2, 28)),
                                           ("2017-06-15", date(2017, 6, 15))])
def test_a_lists_date_is_judged_by_the_last_day_of_the_period_it_states(data_date, end):
    assert OPS.data_date({"data_date": data_date}, "ia-dnr-afo") == (data_date, end)
    assert OPS.data_date({}, "ia-dnr-afo") == OPS.data_date({"data_date": None}, "ia-dnr-afo") == (None, None)


BAD_DATA_DATE = ["", "17", "20171", "2017-6", "2017-13", "2017-00", "2017-02-30", "2017-06-31", "0000", "2017/06",
                 "June 2017", "2017-06-15T00:00:00Z", " 2017", "2017 ", "2017-06-15 ", 2017, 2017.0, True,
                 date(2017, 6, 15), ["2017"], {"year": "2017"}, "\uff12\uff10\uff11\uff17", "\u0662\u0660\u0661\u0667-\u0660\u0662"]


@pytest.mark.parametrize("value", BAD_DATA_DATE)
def test_a_data_date_outside_its_forms_stops_the_export_naming_the_source_only(tmp_path, value):
    reg = {**REGISTRY, "ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "data_date": value}}
    with pytest.raises(ValueError) as e:
        run(tmp_path, fixture_records(), registry=reg)
    assert str(e.value) == "ia-dnr-afo: the source file's data_date is not a year, a month or a day"
    assert not (tmp_path / "out" / "operations").exists()


def dated_payloads(value):
    """A state file and an index whose one source line carries the date given."""
    sources = [{"source_id": "ia-dnr-afo", "data_date": value}]
    return (("operations/ia.json", {"state": "IA", "count": 0, "operations": [], "sources": sources}),
            ("operations/index.json", {"IA": {"count_drawn": 0, "count_listed": 0, "count_not_in_force": 0,
                                              "count_epa_unpermitted": 0, "sources": sources}}))


@pytest.mark.parametrize("value", ["2017", "2017-06", "2017-06-30", None])
def test_the_published_shape_takes_a_source_lines_date_of_a_year_a_month_or_a_day(value):
    for path, payload in dated_payloads(value):
        check_operations_shape(path, payload)


@pytest.mark.parametrize("value", BAD_DATA_DATE)
def test_the_published_shape_refuses_a_source_lines_date_of_another_form(value):
    for path, payload in dated_payloads(value):
        with pytest.raises(ValueError, match=CONTRACT_FAILURE):
            check_operations_shape(path, payload)


def test_a_list_turns_stale_by_the_export_date_even_while_its_last_read_is_newer(tmp_path):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "data_date": "2023-12-22"}}
    later = datetime(2027, 4, 1, 9, 0, tzinfo=UTC)
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, registry=reg, now=later,
                      probed_at="2027-03-30T07:41:00Z")
    assert read(out, "ia.json")["sources"][0]["mapped_reason"] == "stale"


@pytest.mark.parametrize("probed_at,mapped", [("2027-03-20T07:41:00Z", True), (None, False),
                                              ("2026-12-29T07:41:00Z", False), ("Example Time", False)])
def test_an_unchanged_probe_within_90_days_keeps_the_list_mapped(tmp_path, probed_at, mapped):
    later = datetime(2027, 4, 1, 9, 0, tzinfo=UTC)                      # 100 days after the whole read
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, now=later, probed_at=probed_at)
    src = read(out, "ia.json")["sources"][0]
    assert (src["read_at"], src["mapped"]) == (AT, mapped)
    assert src["probed_at"] == (probed_at if probed_at and probed_at.startswith("20") else None)


@pytest.mark.parametrize("change", [
    lambda r: r.__setitem__("state", []),
    lambda r: r.__setitem__("lat", "Example"),
    lambda r: r.__setitem__("norm", ["in_force"]),
    lambda r: r.__setitem__("permits", {"number": 1}),
    lambda r: r.__setitem__("animals_as_written", [["Head", 1]]),
    "not an object",
])
def test_a_record_that_breaks_its_reader_leaves_out_its_source_only(tmp_path, change):
    state = tmp_path / "state"
    write_state(state, fixture_records())
    doc = json.loads((state / "ia-dnr-afo.json").read_text())
    if callable(change):
        change(doc["operations"][1])
    else:
        doc["operations"][1] = change
    (state / "ia-dnr-afo.json").write_text(json.dumps(doc))
    result, out = run(tmp_path, state_dir=state)
    assert dict(result["failures"]) == {"ia-dnr-afo": "record_check"}
    assert read(out, "ia.json")["operations"] == [] and read(out, "index.json")["IA"]["count_listed"] == 0
    assert read(out, "ca.json")["count"] > 0 and read(out, "mt.json")["count"] > 0


def test_sorting_and_the_detail_version_are_stable_and_follow_the_content(tmp_path):
    recs = [invented(k, lat=42.0 + i / 10) for i, k in enumerate(("99965", "99961", "99963"))]
    run(tmp_path / "a", ia_only(*recs), rules=IA_LIVE)
    run(tmp_path / "b", ia_only(*reversed(copy.deepcopy(recs))), rules=IA_LIVE)
    a, b = tmp_path / "a" / "out" / "operations", tmp_path / "b" / "out" / "operations"
    assert (a / "ia.json").read_bytes() == (b / "ia.json").read_bytes()
    assert (a / "index.json").read_bytes() == (b / "index.json").read_bytes()
    assert [o["source_key"] for o in json.loads((a / "ia.json").read_text())["operations"]] == ["99961", "99963",
                                                                                                  "99965"]
    version = json.loads((a / "index.json").read_text())["IA"]["detail_version"]
    assert len(version) == 12 and int(version, 16) >= 0
    changed = copy.deepcopy(recs)
    changed[1]["town_as_written"] = "Exampleburg"
    run(tmp_path / "c", ia_only(*changed), rules=IA_LIVE)
    assert json.loads((tmp_path / "c" / "out" / "operations" / "index.json").read_text())["IA"]["detail_version"] \
        != version


@pytest.mark.parametrize("field,value", [("name", "Example Iowa list, second edition"),
                                         ("attribution", "Example Iowa Agency, Records Office"),
                                         ("data_date", "2026-10-01")])
def test_the_detail_version_follows_the_source_lines_a_popup_prints(tmp_path, field, value):
    recs = [invented("99961")]
    run(tmp_path / "a", ia_only(*recs), rules=IA_LIVE)
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], field: value}}
    run(tmp_path / "b", ia_only(*recs), rules=IA_LIVE, registry=reg)
    versions = [json.loads((tmp_path / x / "out" / "operations" / "index.json").read_text())["IA"]["detail_version"]
                for x in "ab"]
    assert versions[0] != versions[1]
    assert json.loads((tmp_path / "a" / "out" / "operations" / "ia.json").read_text())["operations"] == \
        json.loads((tmp_path / "b" / "out" / "operations" / "ia.json").read_text())["operations"]


def _numbers(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _numbers(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for v in obj:
            yield from _numbers(v, path)
    elif isinstance(obj, int) and not isinstance(obj, bool):
        yield path, obj


@pytest.mark.parametrize("gone", [["99981"], ["99981", "99982"]])
def test_no_file_holds_a_count_from_before_the_requests(tmp_path, gone):
    recs = [invented("99981", name="Example Aspen Farm", lat=42.1, lon=-93.1),
            invented("99982", name="Example Birch Farm", lat=42.2, lon=-93.2)]
    requests = [{"id": f"count-{k}", "added": "2026-12-22", "kind": "record", "match": f"ia-dnr-afo:{k}"}
                for k in gone]
    out, first, log = export_with_requests(tmp_path, recs, requests, broken_ca=False)
    for name, data in [*first.items(), *((p.relative_to(out).as_posix(), p.read_bytes())
                                         for p in out.rglob("*") if p.is_file())]:
        doc = json.loads(data)
        if name in ("operations/ia.json", "coverage.json") or name == "operations/index.json":
            ia_part = doc if name == "operations/ia.json" else (doc.get("IA") if name == "operations/index.json"
                                                                 else doc["states"]["IA"])
            assert 2 not in [n for _, n in _numbers(ia_part)], name
    ia = read(out, "ia.json")
    assert ia["count"] == 2 - len(gone) and read(out, "index.json")["IA"]["count_listed"] == 2 - len(gone)
    assert "2 drawn" not in log[0] and f"IA {2 - len(gone)} drawn of {2 - len(gone)}" in log[0]


def test_an_earlier_generation_and_an_interrupted_runs_leftovers_are_retired(tmp_path):
    out = tmp_path / "out"
    run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE)
    (out / ".operations.77.old").mkdir()
    (out / ".operations.77.old" / "index.json").write_text('{"IA": {"box": [-93.5, 42.0, -93.5, 42.0]}}')
    (out / ".operations.78.tmp").write_text("x")
    ((OPS.BUILD_DIR / OPS.LEGACY_STAGING) / "new").mkdir(parents=True)
    run(tmp_path, ia_only(invented("99962")), rules=IA_LIVE)
    assert sorted(p.name for p in out.iterdir()) == ["operations"] and not (OPS.BUILD_DIR / OPS.LEGACY_STAGING).exists()
    assert [o["source_key"] for o in read(out, "ia.json")["operations"]] == ["99962"]


def test_a_leftover_that_cannot_be_removed_stops_the_export_with_a_fixed_message(tmp_path, monkeypatch):
    run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE)
    (tmp_path / "out" / ".operations.77.old").mkdir()
    monkeypatch.setattr(OPS.shutil, "rmtree", lambda *a, **kw: None)
    with pytest.raises(ValueError) as err:
        run(tmp_path, ia_only(invented("99962")), rules=IA_LIVE)
    assert str(err.value) == OPS.SWAP_FAILURE
    with pytest.raises(ValueError):
        run(tmp_path, rules={"operations": {"live_states": []}})


def test_the_restores_fetch_is_one_attempt_within_its_cap(tmp_path, monkeypatch):
    """The step's own fetch line run against state_paths.fetch: one attempt, its timeout at most the cap."""
    import importlib.util
    import re as _re
    spec = importlib.util.spec_from_file_location("state_paths_for_test", ROOT / "scripts" / "state_paths.py")
    sp = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(__import__("sys").modules, spec.name, sp)
    spec.loader.exec_module(sp)
    script = next(s for s in refresh_steps() if s.get("name", "").startswith("Restore the feeding operations"))["run"]
    line = _re.search(r"python3 -I -c '([^']*)'", script).group(1)
    calls = []
    monkeypatch.setattr(sp, "run_killable", lambda cmd, timeout: calls.append(timeout) or (1, "network down"))
    monkeypatch.setenv("STATE_FETCH_RETRY_S", "0")
    monkeypatch.chdir(tmp_path)
    code = line.replace("import state_paths as s", "s = SP").replace("sys.exit(", "RESULT = (")
    scope = {"SP": sp}
    exec(code, scope)
    assert scope["RESULT"] == sp.FAILED and len(calls) == 1 and calls[0] <= sp.OPTIONAL_CAP_S["marker"]


# ------------------------------------------------------------------ times copied from the index

def test_free_text_in_a_time_field_is_published_nowhere(tmp_path):
    from export import coverage as cov
    state = tmp_path / "state"
    write_state(state, ia_only(invented("99961", name="Example Willow Farm"), invented("99962")))
    doc = json.loads((state / "ia-dnr-afo.json").read_text())
    index = json.loads((state / "index.json").read_text())
    for target in (doc, index["ia-dnr-afo"]["last_good"]):
        target["source_updated"] = "Example Willow Farm"
    index["ia-dnr-afo"]["probed_at"] = "Example Willow Farm"
    index["ia-dnr-afo"]["held"] = {"read_at": "Example Willow Farm", "count": 1}
    (state / "ia-dnr-afo.json").write_text(json.dumps(doc))
    (state / "index.json").write_text(json.dumps(index))
    policy = RemovalList([{"id": "w-1", "added": "2026-12-22", "kind": "record", "match": "Example Willow Farm"}])
    for p in sorted(state.iterdir()):
        policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        out = tmp_path / "out"
        result = OPS.export(out, state_dir=state, rules=IA_LIVE, registry=REGISTRY, now=NOW)
        idx = json.loads((out / "operations" / "index.json").read_text())
        (out / "coverage.json").write_text(json.dumps(cov.farm_operations({"IA": {"state": "IA"}}, IA_LIVE, idx)))
        policy.publish(out)
        policy.enforce(out)
    finally:
        ACTIVE.reset(token)
    blob = b"".join(p.read_bytes() for p in out.rglob("*") if p.is_file()) + OPS.summary(result).encode()
    assert b"Willow" not in blob
    src = read(out, "ia.json")["sources"][0]
    assert (src["source_updated"], src["probed_at"], src["held"]) == (None, None, {"read_at": None})


@pytest.mark.parametrize("value,published", [
    ("2026-12-16T00:55:21.305199", "2026-12-16T00:55:21.305199"),     # a zone-less time kept from an earlier read
    ("2026-12-16T00:55:21Z", "2026-12-16T00:55:21Z"),                 # a UTC time to the second
    ("2026-12-16T00:55:21.305199Z", "2026-12-16T00:55:21.305199Z"),   # California's list time, whole, with its zone
    ("2026-12-16T00:55:21.3Z", "2026-12-16T00:55:21.3Z"),
    ("2026-12-16T00:55:21.Z", None), ("2026-12-16T00:55:21.3051991Z", None),
    ("2026-12-22T03:04:49Z", "2026-12-22T03:04:49Z"),                 # the pipeline's own form
    ("2026-12-22", "2026-12-22"),
    ("2026-02-30T00:00:00Z", None), ("2026-13-01", None), ("Dec. 22, 2026", None), ("", None), (20261222, None),
])
def test_only_the_readers_time_forms_are_published(tmp_path, value, published):
    assert OPS.published_time(value) == published


def test_californias_whole_list_time_is_published_and_read_as_utc(tmp_path):
    whole = CA.updated("2026-12-16T00:55:21.305199")
    sources = fixture_records()
    sources["ca-ciwqs-cafo"] = ("CA", sources["ca-ciwqs-cafo"][1], whole)
    result, out = run(tmp_path, sources)
    for row in (read(out, "ca.json")["sources"][0], read(out, "index.json")["CA"]["sources"][0]):
        assert row["source_updated"] == "2026-12-16T00:55:21.305199Z"
        t = datetime.fromisoformat(row["source_updated"].replace("Z", "+00:00"))
        assert t.utcoffset() == timedelta(0) and (t - timedelta(hours=8)).date().isoformat() == "2026-12-15"
    assert {o["source_updated"] for o in read(out, "ca.json")["operations"]} == {"2026-12-16T00:55:21.305199Z"}


@pytest.mark.parametrize("field", ["probed_at", "read_at"])
def test_a_time_that_is_no_calendar_date_is_absent_and_never_stops_the_export(tmp_path, field):
    state = tmp_path / "state"
    write_state(state, ia_only(invented("99961")))
    index = json.loads((state / "index.json").read_text())
    index["ia-dnr-afo"][field] = "2026-02-30T00:00:00Z"
    index["ia-dnr-afo"]["failure"] = {"at": "2026-02-30T00:00:00Z", "kind": "request"}
    (state / "index.json").write_text(json.dumps(index))
    result, out = run(tmp_path, rules=IA_LIVE, state_dir=state)
    src = read(out, "ia.json")["sources"][0]
    assert src["failure"] == {"at": None, "kind": "request"} and src["mapped"] is True
    assert src["probed_at"] is None


def test_a_time_after_the_exports_clock_never_counts_as_fresh(tmp_path):
    later = datetime(2027, 4, 1, 9, 0, tzinfo=UTC)                       # 100 days after a December read
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, now=later, probed_at="2037-01-01T00:00:00Z")
    src = read(out, "ia.json")["sources"][0]
    assert (src["mapped"], src["mapped_reason"]) == (False, "unread_90_days")
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, read_at="2037-01-01T00:00:00Z")
    assert read(out, "ia.json")["sources"][0]["mapped_reason"] == "unread_90_days"


# ------------------------------------------------------------------ staging

def test_staging_lives_in_the_systems_temporary_folder_and_is_removed(tmp_path, monkeypatch):
    import tempfile
    made = []
    real = tempfile.mkdtemp
    monkeypatch.setattr(OPS.tempfile, "mkdtemp", lambda **kw: made.append(real(**kw)) or made[-1])
    run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE)
    assert len(made) == 1 and Path(made[0]).parent == Path(tempfile.gettempdir())
    assert not Path(made[0]).exists()
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["operations"]


@pytest.mark.parametrize("where", ["out", "build"])
def test_a_staging_folder_inside_out_or_the_build_state_is_refused(tmp_path, monkeypatch, where):
    out = tmp_path / "out"
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    stage = (out if where == "out" else tmp_path / "build") / "stage"
    with pytest.raises(ValueError) as err:
        run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, stage_root=stage)
    assert str(err.value) == OPS.SWAP_FAILURE
    assert not (out / "operations").exists() and not stage.exists()


def test_a_failure_while_placing_leaves_no_staged_copy_anywhere(tmp_path, monkeypatch):
    run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE)
    made = []
    real = OPS.tempfile.mkdtemp
    monkeypatch.setattr(OPS.tempfile, "mkdtemp", lambda **kw: made.append(real(**kw)) or made[-1])

    def broken(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(OPS.shutil, "move", broken)
    with pytest.raises(ValueError) as err:
        run(tmp_path, ia_only(invented("99962")), rules=IA_LIVE)
    assert str(err.value) == OPS.SWAP_FAILURE and not Path(made[0]).exists()
    assert not (tmp_path / "out" / "operations").exists()                # none: no copy of either generation
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == []


def test_a_leftover_from_the_old_staging_folder_in_the_build_state_is_removed(tmp_path, monkeypatch):
    legacy = tmp_path / "build" / "operations-export" / "old"
    legacy.mkdir(parents=True)
    (legacy / "index.json").write_text("{}")
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE)
    assert not (tmp_path / "build" / "operations-export").exists()


def test_the_third_lists_fixtures_export_with_their_eight_states_live(tmp_path):
    """Florida, Michigan, Missouri, North Carolina, New Mexico, Ohio, Texas and Washington: each reader's fixture
    records, read from the real registry files, form an index and a state file in the published shape."""
    import test_operations_third_a as A
    import test_operations_third_b as B
    import test_operations_third_c as C
    built = {"fl-dep-afo": ("FL", A.fl()), "mi-egle-cafo": ("MI", A.mi()), "mo-dnr-afo": ("MO", A.mo()),
             "nc-deq-afo": ("NC", B.nc()), "nm-env-dairy": ("NM", B.nm()), "oh-epa-cafo": ("OH", B.oh()),
             "tx-tceq-cafo": ("TX", C.tx()), "wa-wsda-dairies": ("WA", C.wa())}
    sources = {sid: (st, list(got[0].values()), None) for sid, (st, got) in built.items()}
    states = sorted(st for st, _ in built.values())
    result, out = run(tmp_path, sources, rules={"operations": {"live_states": states}}, registry=None)
    index = read(out, "index.json")
    assert sorted(index) == states and sorted(p.name for p in (out / "operations").iterdir()) == sorted(
        [f"{st.lower()}.json" for st in states] + ["index.json"])
    for sid, (st, recs, _) in sources.items():
        payload = read(out, f"{st.lower()}.json")
        assert payload["state"] == st and [s["source_id"] for s in payload["sources"]] == [sid]
        assert payload["sources"][0]["mapped"] is True
        assert payload["sources"][0]["gives_no_status"] is (sid == "nc-deq-afo")
        assert index[st]["count_listed"] == len(recs) == len(payload["operations"]) > 0
        assert index[st]["count_drawn"] == sum(1 for o in payload["operations"] if o["drawn"])
        assert index[st]["count_drawn"] > 0 and index[st]["box"] is not None
        assert {o["operation_id"] for o in payload["operations"]} == {r["operation_id"] for r in recs}
    # North Carolina's list gives no status: each operation with a point inside the state's box is drawn;
    # Washington's holds current dairies only: each one with a point inside the box is drawn
    for st in ("NC", "WA"):
        ops = read(out, f"{st.lower()}.json")["operations"]
        assert [o["drawn"] for o in ops] == [o["lat"] is not None and not o.get("point_outside_box") for o in ops]


# ------------------------------------------------------------------ a national source: EPA's permit file

EPA_ID = "us-epa-icis-cafo"
EPA_REGISTRY = {**REGISTRY, EPA_ID: {"attribution": "Example Federal Agency", "name": "Example national list"}}


def epa_records():
    """The EPA reader's own fixture records (invented), of CO, DE, FL, KS, NE, NY, OK, PR, TX, VA and WY."""
    import test_operations_epa as E
    return list(E.build()[0].values())


def epa_run(tmp_path, live, rows, extra=None):
    sources = {EPA_ID: ("US", epa_records(), None), **(extra or {})}
    write_state(tmp_path / "state", sources)
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=tmp_path / "state", rules={"operations": {"live_states": live}},
                        registry=EPA_REGISTRY, now=NOW, operation_rows=rows)
    return result, out


def test_a_national_source_is_split_by_each_records_state_where_the_row_names_it(tmp_path):
    rows = {"KS": {"state": "KS", "sources": [EPA_ID]}, "CO": {"state": "CO", "sources": [EPA_ID]},
            "PR": {"state": "PR", "sources": [EPA_ID]}, "WY": {"state": "WY", "sources": []}}
    result, out = epa_run(tmp_path, ["KS", "CO", "PR", "WY"], rows)
    by_state = {}
    for r in epa_records():
        by_state.setdefault(r["state"], []).append(r["operation_id"])
    for st in ("KS", "CO", "PR"):
        payload = read(out, f"{st.lower()}.json")
        assert [o["operation_id"] for o in payload["operations"]] == sorted(by_state[st])
        assert all(o["state"] == st and o["source_id"] == EPA_ID for o in payload["operations"])
        assert [s["source_id"] for s in payload["sources"]] == [EPA_ID]
        assert payload["count"] == len(by_state[st]) == read(out, "index.json")[st]["count_listed"]
    # Kansas' permit is in force with a point: drawn; Colorado's is not in force; Puerto Rico's in force with a point
    assert read(out, "index.json")["KS"]["count_drawn"] == 1 and read(out, "index.json")["CO"]["count_drawn"] == 0
    assert read(out, "index.json")["CO"]["count_not_in_force"] == 1 and read(out, "index.json")["PR"]["count_drawn"] == 1
    # a row that does not name the source: none of the file's records, and no source line
    wy = read(out, "wy.json")
    assert wy["operations"] == [] and wy["sources"] == [] and by_state["WY"]
    assert result["failures"] == []


def ne_list():
    return {"ne-dwee-lwc": ("NE", [operation(
        "ne-dwee-lwc", "99001", "NE", name_as_written="Example Prairie Farm", lat=41.4, lon=-99.1,
        point_basis="not_stated", status_as_written="Active", read_at=AT,
        norm={"family": "cattle", "status": "in_force", "class_as_listed": None})], None)}


def test_a_states_records_come_from_the_sources_its_row_names_and_only_those(tmp_path):
    """Nebraska's row names its own list: EPA's Nebraska record is never written."""
    rows = {"NE": {"state": "NE", "sources": ["ne-dwee-lwc"]}, "KS": {"state": "KS", "sources": [EPA_ID]}}
    assert any(r["state"] == "NE" for r in epa_records())
    result, out = epa_run(tmp_path, ["NE", "KS"], rows, ne_list())
    payload = read(out, "ne.json")
    assert [o["operation_id"] for o in payload["operations"]] == ["ne-dwee-lwc:99001"]
    assert [s["source_id"] for s in payload["sources"]] == ["ne-dwee-lwc"]
    assert EPA_ID not in json.dumps(read(out, "index.json")["NE"])
    # with the state's own list missing from the readers' state, its row still decides: EPA's record stays out
    result, out = epa_run(tmp_path / "again", ["NE"], rows)
    assert read(out, "ne.json")["operations"] == [] and result["failures"] == [("ne-dwee-lwc", "state_missing")]


def test_a_reader_whose_source_the_row_does_not_name_is_exported_nowhere(tmp_path):
    """A state whose row names EPA's file only keeps EPA's records while a reader of its own list is registered and
    read (the change-over is the row's): the reader's records are written nowhere, and no state is left empty."""
    rows = {"NE": {"state": "NE", "sources": [EPA_ID]}}
    sources_of = {"ne-dwee-lwc": "NE", EPA_ID: OPS.NATIONAL}
    assert OPS.own_sources_of("NE", sources_of, rows) == [] and OPS.national_sources_of("NE", sources_of, rows) == [
        EPA_ID]
    epa_ne = sorted(r["operation_id"] for r in epa_records() if r["state"] == "NE")
    for name, extra in (("read", ne_list()), ("unread", None)):
        result, out = epa_run(tmp_path / name, ["NE"], rows, extra)
        payload = read(out, "ne.json")
        assert [o["operation_id"] for o in payload["operations"]] == epa_ne and epa_ne
        assert [s["source_id"] for s in payload["sources"]] == [EPA_ID]
        assert "ne-dwee-lwc" not in json.dumps(read(out, "index.json")) and result["failures"] == []
    # a state with no row shows nothing
    result, out = epa_run(tmp_path / "norow", ["NE"], {}, ne_list())
    assert read(out, "ne.json")["operations"] == [] and read(out, "ne.json")["sources"] == []


def test_a_national_source_is_read_only_when_a_live_states_row_names_it(tmp_path, monkeypatch):
    seen = []
    real = OPS.read_source
    monkeypatch.setattr(OPS, "read_source", lambda d, sid, e, older=None: seen.append(sid) or real(d, sid, e, older))
    epa_run(tmp_path, ["WY"], {"WY": {"state": "WY", "sources": []}})
    assert EPA_ID not in seen
    epa_run(tmp_path / "again", ["WY"], {"WY": {"state": "WY", "sources": [EPA_ID]}})
    assert seen.count(EPA_ID) == 1


def test_the_repository_rows_decide_each_states_sources():
    """Each row names either sources of the state's own or EPA's file, never both, but for a list whose registry file
    declares beside_epa (Georgia's, Nevada's, Connecticut's, Idaho's and Utah's); the export carries exactly what the
    row names. Wisconsin, Oregon and Tennessee name their own lists, so EPA's records of them are not exported."""
    import yaml
    from export.coverage import load_operation_sources
    rows = load_operation_sources()
    sources_of = OPS.known_sources({})
    named = {st for st, r in rows.items() if EPA_ID in r.get("sources", [])}
    assert named and not {"WI", "OR"} & named
    assert sources_of["wi-dnr-cafo"] == "WI" and sources_of["or-oda-cafo"] == "OR"
    for st, r in rows.items():
        own = OPS.own_sources_of(st, sources_of, rows)
        national = OPS.national_sources_of(st, sources_of, rows)
        assert not (own and national) or all(OPS.beside_epa(yaml.safe_load(
            (ROOT / "data" / "sources" / f"{s}.yaml").read_text())) for s in own), st
        assert national == ([EPA_ID] if st in named else [])
    for st, own in (("GA", ["ga-epd-gag930000", "ga-epd-geos-cafo"]), ("NV", ["nv-ndep-bwpc-cafo"]),
                    ("CT", ["ct-doag-milk-producers"]),
                    ("ID", ["id-isda-dairies", "id-isda-feedlots"]), ("UT", ["ut-ugrc-updes-cafo"]),
                    ("AL", ["us-epa-frs-al-cafo"])):
        assert (OPS.own_sources_of(st, sources_of, rows), OPS.national_sources_of(st, sources_of, rows)) == (
            own, [EPA_ID]), st
    assert (OPS.own_sources_of("TN", sources_of, rows), OPS.national_sources_of("TN", sources_of, rows)) == (
        ["tn-tdec-cafo"], [])
    assert OPS.own_sources_of("WI", sources_of, rows) == ["wi-dnr-cafo"]
    assert OPS.own_sources_of("OR", sources_of, rows) == ["or-oda-cafo"]


# ------------------------------------------------------------------ EPA's saved read missing, held, failed or stale

EPA_ROWS = {"KS": {"state": "KS", "sources": [EPA_ID]}, "CO": {"state": "CO", "sources": [EPA_ID]},
            "IA": {"state": "IA", "sources": ["ia-dnr-afo"]}}
EPA_LIVE = ["CO", "IA", "KS"]


def epa_state(tmp_path):
    """EPA's read and Iowa's own list, whole, as the readers write them; returns the state folder."""
    ia = fixture_records()["ia-dnr-afo"]
    write_state(tmp_path / "state", {EPA_ID: ("US", epa_records(), None), "ia-dnr-afo": ia})
    return tmp_path / "state"


def epa_export(tmp_path, state, now=NOW):
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": EPA_LIVE}}, registry=EPA_REGISTRY,
                        now=now, operation_rows=EPA_ROWS)
    return result, out


def iowa_untouched(out, result):
    ia = read(out, "ia.json")
    assert ia["operations"] and [s["source_id"] for s in ia["sources"]] == ["ia-dnr-afo"]
    assert ia["sources"][0]["failure"] is None and ia["sources"][0]["mapped"] is True
    assert result["counts"]["IA"]["count_listed"] == len(ia["operations"])
    for name in ("ia.json", "ks.json", "co.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


@pytest.mark.parametrize("how", ["no_entry", "no_file", "unreadable_file", "bad_record_state", "no_state_record"])
def test_epas_read_missing_or_broken_never_stops_the_export_and_the_log_names_it(tmp_path, how):
    state = epa_state(tmp_path)
    index = json.loads((state / "index.json").read_text())
    if how == "no_entry":
        del index[EPA_ID]
        (state / "index.json").write_text(json.dumps(index))
        (state / f"{EPA_ID}.json").unlink()
    elif how == "no_file":
        (state / f"{EPA_ID}.json").unlink()
    elif how == "unreadable_file":
        (state / f"{EPA_ID}.json").write_text("{not json")
    else:
        doc = json.loads((state / f"{EPA_ID}.json").read_text())
        if how == "bad_record_state":
            doc["operations"][0]["state"] = "Kansas"
        else:
            del doc["operations"][0]["state"]
        (state / f"{EPA_ID}.json").write_text(json.dumps(doc))
    result, out = epa_export(tmp_path, state)
    iowa_untouched(out, result)
    word = {"no_entry": "state_missing", "no_file": "state_missing", "unreadable_file": "state_unreadable"}.get(
        how, "record_check")
    for st in ("KS", "CO"):
        payload = read(out, f"{st.lower()}.json")
        assert payload["operations"] == [] and payload["count"] == 0
        assert [(s["source_id"], s["failure"]["kind"], s["read_at"]) for s in payload["sources"]] == [
            (EPA_ID, word, None)]
    line = OPS.summary(result)
    assert f"failures {EPA_ID} {word}" in line
    assert f"written without the records of {EPA_ID} in CO, {EPA_ID} in KS" in line


def test_epas_held_read_lists_the_last_good_read_never_the_held_one_and_the_log_names_it(tmp_path):
    state = epa_state(tmp_path)
    index = json.loads((state / "index.json").read_text())
    index[EPA_ID]["held"] = {"read_at": "2026-12-29T07:41:00Z", "count": 1}
    (state / "index.json").write_text(json.dumps(index))
    result, out = epa_export(tmp_path, state, now=datetime(2026, 12, 29, 9, 0, tzinfo=UTC))
    iowa_untouched(out, result)
    ks = read(out, "ks.json")
    assert [o["operation_id"] for o in ks["operations"]] == sorted(
        r["operation_id"] for r in epa_records() if r["state"] == "KS")
    assert ks["sources"][0]["held"] == {"read_at": "2026-12-29T07:41:00Z"}
    assert ks["sources"][0]["read_at"] == AT                       # the last good read, not the held one
    assert f"held, last good read listed {EPA_ID}" in OPS.summary(result)


def test_epas_failed_read_keeps_its_last_good_read_and_the_log_names_the_failure(tmp_path):
    state = epa_state(tmp_path)
    index = json.loads((state / "index.json").read_text())
    index[EPA_ID]["failure"] = {"at": "2026-12-29T07:41:00Z", "kind": "refused"}
    (state / "index.json").write_text(json.dumps(index))
    result, out = epa_export(tmp_path, state, now=datetime(2026, 12, 29, 9, 0, tzinfo=UTC))
    iowa_untouched(out, result)
    ks = read(out, "ks.json")
    assert ks["operations"] and ks["sources"][0]["failure"] == {"at": "2026-12-29T07:41:00Z", "kind": "refused"}
    assert f"failures {EPA_ID} refused" in OPS.summary(result)


def test_epas_stale_read_is_listed_and_never_drawn_and_the_log_names_it(tmp_path):
    state = epa_state(tmp_path)
    later = datetime(2027, 4, 1, 9, 0, tzinfo=UTC)                 # more than 90 days after the last read
    result, out = epa_export(tmp_path, state, now=later)
    ks = read(out, "ks.json")
    assert ks["operations"] and not any(o["drawn"] for o in ks["operations"])
    assert (ks["sources"][0]["mapped"], ks["sources"][0]["mapped_reason"]) == (False, "unread_90_days")
    assert read(out, "index.json")["KS"]["count_drawn"] == 0 and read(out, "index.json")["KS"]["box"] is None
    for name in ("ia.json", "ks.json", "co.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))
    line = OPS.summary(result)
    assert "listed, not drawn " in line and f"{EPA_ID} unread_90_days" in line.split("listed, not drawn ")[1]


def test_a_request_to_remove_an_epa_record_of_one_state_leaves_the_other_states_records(tmp_path):
    state = epa_state(tmp_path)
    ks_ids = sorted(r["operation_id"] for r in epa_records() if r["state"] == "KS")
    co_ids = sorted(r["operation_id"] for r in epa_records() if r["state"] == "CO")
    assert ks_ids and co_ids
    policy = RemovalList([{"id": "epa-1", "added": "2026-12-22", "kind": "record", "match": ks_ids[0]}])
    for p in sorted(state.iterdir()):
        policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        result, out = epa_export(tmp_path, state)
    finally:
        ACTIVE.reset(token)
    assert ks_ids[0] not in json.dumps(read(out, "ks.json")) and ks_ids[0] not in OPS.summary(result)
    assert [o["operation_id"] for o in read(out, "ks.json")["operations"]] == ks_ids[1:]
    assert [o["operation_id"] for o in read(out, "co.json")["operations"]] == co_ids
    assert read(out, "index.json")["KS"]["count_listed"] == len(ks_ids) - 1
    iowa_untouched(out, result)


# ------------------------------------------------------------------ a saved read made by an older reader

def test_the_lowest_saved_read_versions_that_may_be_exported():
    from operations import id_isda_feedlots as FL, mo_dnr_afo as MO, us_epa_icis_cafo as EPA
    assert OPS.MIN_SAVED_VERSION == {"mo-dnr-afo": 2, "us-epa-icis-cafo": 3, "id-isda-feedlots": 2,
                                     "id-isda-dairies": 2, "ut-ugrc-updes-cafo": 2}
    # EPA's reader of version 4 read the CAFO component alone: a smaller set, every record of it still an NPDES
    # permit's where a state shows EPA's file (its coverages under a state-issued master general permit are New
    # York's, whose page shows the state's own list), so a saved read of version 3 or 4 may still be exported
    # Version 5 read the farm permit set and version 6 its unpermitted facility records too, each marked (its link id),
    # so a saved read of version 3, 4 or 5 holds none of them and may still be exported
    assert MO.VERSION >= OPS.MIN_SAVED_VERSION["mo-dnr-afo"] and EPA.VERSION == 7
    # Idaho's feedlot reader of version 1 kept the layer's address column as each feedlot's address
    assert FL.VERSION == OPS.MIN_SAVED_VERSION[FL.SOURCE_ID] == 2
    from operations import id_isda_dairies as DL, ut_ugrc_updes_cafo as UT
    assert DL.VERSION == OPS.MIN_SAVED_VERSION[DL.SOURCE_ID] == 2 and UT.VERSION == OPS.MIN_SAVED_VERSION[UT.SOURCE_ID] == 2
    assert OPS.MIN_SAVED_VERSION[EPA_ID] == 3       # a read saved by version 3 (addresses as written) is still exported


@pytest.mark.parametrize("version,exported", [(1, False), (2, True)])
def test_a_missouri_read_saved_by_an_older_reader_is_a_missing_read_and_the_other_states_export(tmp_path, version,
                                                                                               exported):
    import test_operations_third_a as A
    mo = list(A.mo()[0].values())
    sources = {"mo-dnr-afo": ("MO", mo, None), "ia-dnr-afo": ("IA", [invented("99961")], None)}
    state = tmp_path / "state"
    write_state(state, sources, versions={"mo-dnr-afo": version})
    result, out = run(tmp_path, rules={"operations": {"live_states": ["IA", "MO"]}}, registry=None, state_dir=state)
    assert set(ops_of(out, "ia")) == {"99961"}                       # the other state is written whole
    payload = read(out, "mo.json")
    src = payload["sources"][0]
    assert src["source_id"] == "mo-dnr-afo"
    line = OPS.summary(result)
    if exported:
        assert len(payload["operations"]) == len(mo) > 0 and src["read_at"] == AT and src["failure"] is None
        assert result["older_reads"] == [] and OPS.OLDER_READ not in line
    else:
        assert payload["operations"] == [] and payload["count"] == 0
        assert src["read_at"] is None and src["failure"]["kind"] == "state_missing"
        assert src["mapped_reason"] == "not_available"
        assert result["older_reads"] == ["mo-dnr-afo"]
        assert f"{OPS.OLDER_READ}: mo-dnr-afo" in line and ("MO", "mo-dnr-afo") in result["without_records"]


@pytest.mark.parametrize("version,exported", [(2, False), (3, True), (4, True)])
def test_an_epa_read_saved_before_the_federal_permit_rule_is_not_exported(tmp_path, version, exported):
    sources = {EPA_ID: ("US", epa_records(), None)}
    write_state(tmp_path / "state", sources, versions={EPA_ID: version})
    result = OPS.export(tmp_path / "out", state_dir=tmp_path / "state",
                        rules={"operations": {"live_states": ["KS"]}}, registry=EPA_REGISTRY, now=NOW,
                        operation_rows={"KS": {"state": "KS", "sources": [EPA_ID]}})
    ks = read(tmp_path / "out", "ks.json")
    assert bool(ks["operations"]) is exported
    assert result["older_reads"] == ([] if exported else [EPA_ID])


# ------------------------------------------------------------------ EPA's facility point for a list that gives none

MS_ID = "ms-mdeq-afo"
MS_LIVE = {"operations": {"live_states": ["MS"]}}
MS_ROWS = {"MS": {"state": "MS", "sources": [MS_ID]}}
MS_REGISTRY = {**REGISTRY, MS_ID: {"attribution": "Example Mississippi Agency", "name": "Example Mississippi list",
                                   "gives_no_status": True, "points_from_epa": True}}
GIVEN_LAT, GIVEN_LON = 32.51234, -89.71234
MS_POINTS = {"MSG990201": [GIVEN_LAT, GIVEN_LON], "MSG990202": [32.6, -89.6], "MSG990203": [32.7, -89.5],
             "MSG990204": None, "MSG990205": [36.5, -87.0]}


def ms_op(key, numbers=None, **kw):
    links = {"ms_ai_id": key}
    if numbers:
        links["npdes_permit"] = numbers[0] if len(numbers) == 1 else list(numbers)
    fields = dict(name_as_written=f"Example Hen House {key}", town_as_written="Exampleville",
                  county_as_written="Example", lat=None, lon=None, point_basis="none", link_ids=links, read_at=AT,
                  norm={"family": "poultry", "status": "not_stated", "class_as_listed": None})
    fields.update(kw)
    return operation(MS_ID, key, "MS", **fields)


def ms_records():
    return [ms_op("99801", ["MSG990201"]),                       # given
            ms_op("99802", ["MSG990202", "MSG990203"]),          # two numbers
            ms_op("99803", ["MSG990204"]),                       # EPA gives no point
            ms_op("99804", ["MSG990205"]),                       # EPA's point outside Mississippi's box
            ms_op("99805"),                                      # no number
            ms_op("99806", ["MSG990206"]),                       # a number the file does not answer
            ms_op("99807", ["MSG990201"], lat=32.9, lon=-89.9, point_basis="site")]   # a point of its own


def points_file(state, points=None, version=None, raw=None):
    """EPA's points file, written by the accepted read of EPA's reader at its present version unless `version` says
    otherwise."""
    doc = {"source_id": EPA_ID, "read_at": AT, "source_updated": "2026-12-20T20:34:43Z",
           "version": reader_version(EPA_ID) if version is None else version,
           "points": MS_POINTS if points is None else points}
    (state / "us-epa-icis-cafo.points.json").write_text(raw if raw is not None else json.dumps(doc))


def ms_export(tmp_path, registry=MS_REGISTRY, records=None, **points):
    """Mississippi's saved read, EPA's accepted read (whose read_at and version the points file carries) and the
    points file."""
    state = tmp_path / "state"
    write_state(state, {MS_ID: ("MS", records or ms_records(), None), EPA_ID: ("US", epa_records(), None)})
    if points.pop("absent", False) is False:
        points_file(state, **points)
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state, rules=MS_LIVE, registry=registry, now=NOW,
                        operation_rows=MS_ROWS)
    return result, out, state


def test_a_record_with_no_point_and_one_permit_number_is_given_epas_facility_point(tmp_path):
    result, out, state = ms_export(tmp_path)
    ops = ops_of(out, "ms")
    given = ops["99801"]
    assert (given["lat"], given["lon"], given["point_basis"]) == (GIVEN_LAT, GIVEN_LON, "epa_facility")
    assert given["point_words"] is None and "point_method_as_written" not in given
    assert "point_outside_box" not in given and given["drawn"] is True
    assert given["detail_cell"] == OPS.cell(GIVEN_LAT, GIVEN_LON)
    for key in ("99802", "99803", "99804", "99805", "99806"):
        assert (ops[key]["lat"], ops[key]["lon"], ops[key]["point_basis"], ops[key]["drawn"]) == (
            None, None, "none", False), key
    # a point of its own is never replaced
    assert (ops["99807"]["lat"], ops["99807"]["lon"], ops["99807"]["point_basis"]) == (32.9, -89.9, "site")
    # counted per state, by fixed words only
    assert result["epa_points"] == {"MS": {
        "EPA's point outside the state's box": 1, "given EPA's facility point": 1, "no permit number": 1,
        "no point in EPA's file": 1, "permit number not looked up": 1, "two or more permit numbers": 1}}
    line = OPS.summary(result)
    assert "EPA facility points MS: " in line and "given EPA's facility point 1" in line
    assert "MSG99" not in line and "Example" not in line and str(GIVEN_LAT) not in line
    index = read(out, "index.json")["MS"]
    assert index["count_drawn"] == 2 and index["box"] == [-89.9, GIVEN_LAT, GIVEN_LON, 32.9]
    for name in ("ms.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))
    # the saved read is not changed: it keeps no point
    saved = {r["source_key"]: r for r in json.loads((state / f"{MS_ID}.json").read_text())["operations"]}
    assert saved["99801"]["lat"] is None and saved["99801"]["point_basis"] == "none"


def test_a_list_whose_source_file_does_not_ask_is_never_given_a_point(tmp_path):
    reg = {**MS_REGISTRY, MS_ID: {k: v for k, v in MS_REGISTRY[MS_ID].items() if k != "points_from_epa"}}
    result, out, _state = ms_export(tmp_path, registry=reg)
    assert all(o["lat"] is None or o["source_key"] == "99807" for o in ops_of(out, "ms").values())
    assert result["epa_points"] == {}
    reg = {**MS_REGISTRY, MS_ID: {**MS_REGISTRY[MS_ID], "points_from_epa": "true"}}     # only true itself asks
    result, out, _state = ms_export(tmp_path / "again", registry=reg)
    assert ops_of(out, "ms")["99801"]["lat"] is None


def test_two_numbers_with_the_same_point_are_still_two_numbers(tmp_path):
    pts = {**MS_POINTS, "MSG990203": [32.6, -89.6]}
    result, out, _state = ms_export(tmp_path, points=pts)
    assert ops_of(out, "ms")["99802"]["lat"] is None
    assert result["epa_points"]["MS"]["two or more permit numbers"] == 1


@pytest.mark.parametrize("how,case", [
    ("missing", "points file missing"), ("not_json", "points file unreadable"),
    ("bad_shape", "points file unreadable"), ("older", "points file older than the reader"),
])
def test_a_points_file_missing_unreadable_or_older_gives_no_point_and_is_counted(tmp_path, how, case):
    kw = {"missing": {"absent": True}, "not_json": {"raw": '{"source_id": '},
          "bad_shape": {"points": {"MSG990201": [GIVEN_LAT]}}, "older": {"version": 2}}[how]
    result, out, _state = ms_export(tmp_path, **kw)
    ops = ops_of(out, "ms")
    assert all(o["lat"] is None for k, o in ops.items() if k != "99807")
    assert read(out, "index.json")["MS"]["count_drawn"] == 1                # the record with its own point
    assert result["epa_points"] == {"MS": {case: 6}}
    assert f"EPA facility points MS: {case} 6" in OPS.summary(result)


@pytest.mark.parametrize("how", ["no_epa_read", "last_good_null", "other_read_at", "other_version",
                                 "epa_read_older", "epa_read_record_check"])
def test_a_points_file_not_of_epas_accepted_read_gives_no_point_and_is_counted(tmp_path, how):
    """The points file is used only when EPA's saved read is one this export would export and the file's read_at and
    version are that read's own."""
    state = tmp_path / "state"
    sources = {MS_ID: ("MS", ms_records(), None)}
    if how != "no_epa_read":
        sources[EPA_ID] = ("US", epa_records(), None)
    write_state(state, sources, versions={EPA_ID: 2} if how == "epa_read_older" else None)
    points_file(state, **{"other_version": {"version": reader_version(EPA_ID) + 1}}.get(how, {}))
    if how == "other_read_at":
        doc = json.loads((state / "us-epa-icis-cafo.points.json").read_text())
        (state / "us-epa-icis-cafo.points.json").write_text(json.dumps({**doc, "read_at": "2026-12-15T07:41:00Z"}))
    elif how == "last_good_null":                  # EPA's read failed and no accepted read is kept
        index = json.loads((state / "index.json").read_text())
        index[EPA_ID].update(last_good=None, failure={"at": AT, "kind": "refused"},
                             last_run={"at": AT, "outcome": "failed"})
        (state / "index.json").write_text(json.dumps(index))
        (state / f"{EPA_ID}.json").unlink()
    elif how == "epa_read_record_check":
        doc = json.loads((state / f"{EPA_ID}.json").read_text())
        doc["operations"][0]["state"] = "Kansas"
        (state / f"{EPA_ID}.json").write_text(json.dumps(doc))
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state, rules=MS_LIVE, registry=MS_REGISTRY, now=NOW,
                        operation_rows=MS_ROWS)
    ops = ops_of(out, "ms")
    assert all(o["lat"] is None for k, o in ops.items() if k != "99807")
    assert read(out, "index.json")["MS"]["count_drawn"] == 1                # the record with its own point
    assert result["epa_points"] == {"MS": {OPS.POINTS_NOT_OF_READ: 6}}
    assert OPS.POINTS_NOT_OF_READ in OPS.POINT_CASES
    assert f"EPA facility points MS: {OPS.POINTS_NOT_OF_READ} 6" in OPS.summary(result)


def test_an_archive_without_a_points_file_restores_validates_and_exports_with_no_point_given(tmp_path):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    write_state(state, {MS_ID: ("MS", ms_records(), None), EPA_ID: ("US", epa_records(), None)})
    assert base.pack(tmp_path / "ops.tar.gz", root) == 0
    other = tmp_path / "other"
    assert base.restore(tmp_path / "ops.tar.gz", other) == 0
    restored = other / "data/build/operations"
    index, docs = base.load_generation(restored)
    assert "us-epa-icis-cafo.points.json" not in docs and index[EPA_ID]["last_good"]
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=restored, rules=MS_LIVE, registry=MS_REGISTRY, now=NOW,
                        operation_rows=MS_ROWS)
    ops = ops_of(out, "ms")
    assert len(ops) == 7 and all(o["lat"] is None for k, o in ops.items() if k != "99807")
    assert result["epa_points"] == {"MS": {"points file missing": 6}}
    for name in ("ms.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


def test_epas_own_records_are_never_given_a_point_from_the_points_file(tmp_path):
    recs = epa_records()
    for r in recs:
        if r["state"] == "KS":
            r.update(lat=None, lon=None, point_basis="none")
            r.pop("point_outside_box", None)
    state = tmp_path / "state"
    write_state(state, {EPA_ID: ("US", recs, None), "ia-dnr-afo": fixture_records()["ia-dnr-afo"]})
    points_file(state, points={n: [38.5, -98.5] for r in recs for n in OPS._permit_numbers(r)})
    reg = {**EPA_REGISTRY, EPA_ID: {**EPA_REGISTRY[EPA_ID], "points_from_epa": True}}
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": EPA_LIVE}}, registry=reg,
                        now=NOW, operation_rows=EPA_ROWS)
    no_point = [o for o in read(out, "ks.json")["operations"] if o["lat"] is None]
    assert no_point and result["epa_points"] == {}


def ms_requests_export(tmp_path, requests):
    state = tmp_path / "state"
    write_state(state, {MS_ID: ("MS", ms_records(), None), EPA_ID: ("US", epa_records(), None)})
    points_file(state)
    policy = RemovalList(requests)
    for p in sorted(state.iterdir()):
        policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        out = tmp_path / "out"
        result = OPS.export(out, state_dir=state, rules=MS_LIVE, registry=MS_REGISTRY, now=NOW,
                            operation_rows=MS_ROWS)
        policy.publish(out)
        policy.enforce(out)
        policy.check_operations_contract(out)
    finally:
        ACTIVE.reset(token)
    return result, out


def test_a_request_naming_the_record_removes_it_and_its_given_point(tmp_path):
    result, out = ms_requests_export(tmp_path, [{"id": "ms-1", "added": "2026-12-22", "kind": "record",
                                                 "match": f"{MS_ID}:99801"}])
    blob = b"".join(p.read_bytes() for p in out.rglob("*") if p.is_file()) + OPS.summary(result).encode()
    assert b"99801" not in blob and str(GIVEN_LAT).encode() not in blob and str(GIVEN_LON).encode() not in blob
    assert "99801" not in ops_of(out, "ms") and read(out, "index.json")["MS"]["count_drawn"] == 1


def test_a_request_naming_the_records_coordinates_removes_the_given_point(tmp_path):
    """The point is given before the requests are applied: a coordinates request on the record takes it away."""
    result, out = ms_requests_export(tmp_path, [{"id": "ms-2", "added": "2026-12-22", "kind": "field", "match": "lat",
                                                 "scope": {"operation_id": f"{MS_ID}:99801"}}])
    rec = ops_of(out, "ms")["99801"]
    assert "lat" not in rec and "lon" not in rec and rec["drawn"] is False and rec["detail_cell"] is None
    blob = b"".join(p.read_bytes() for p in out.rglob("*") if p.is_file())
    assert str(GIVEN_LAT).encode() not in blob and str(GIVEN_LON).encode() not in blob
    assert read(out, "index.json")["MS"]["count_drawn"] == 1


def test_wisconsins_list_takes_epas_point_and_epas_own_wisconsin_record_is_not_exported(tmp_path):
    """Wisconsin's list gives no point and asks for EPA's (its source file). With a registry row that names its own
    list only (as the repository's row does since the list was read on the weekly run), a Current permit given
    EPA's point is drawn; an Expired one is given the point and not drawn; EPA's own record of the same permit, in
    EPA's read, is never written."""
    import yaml
    import test_operations_fifth_a as F
    from export.coverage import load_operation_sources
    wi_id = "wi-dnr-cafo"
    wi_reg = yaml.safe_load((ROOT / "data" / "sources" / f"{wi_id}.yaml").read_text())
    assert wi_reg["points_from_epa"] is True and "gives_no_status" not in wi_reg
    assert load_operation_sources()["WI"]["sources"] == [wi_id]           # the repository's row names the list
    row = {**load_operation_sources()["WI"], "status": "read", "sources": [wi_id], "status_text": None}
    wi = F.wi()[0]
    current, expired = wi["0099101"], wi["0099103"]
    assert (current["norm"]["status"], expired["norm"]["status"]) == ("in_force", "not_in_force")
    assert all(r["lat"] is None and r["point_basis"] == "none" for r in wi.values())
    epa = copy.deepcopy([r for r in epa_records() if r["source_key"] == "KSG990001"][0])
    epa.update(operation_id=f"{EPA_ID}:WI0099101", source_key="WI0099101", state="WI", lat=44.5, lon=-89.5,
               permits=[{**epa["permits"][0], "number": "WI0099101"}],
               link_ids={"npdes_permit": "WI0099101", "frs_id": "110099999101"})
    state = tmp_path / "state"
    write_state(state, {wi_id: ("WI", list(wi.values()), None), EPA_ID: ("US", [*epa_records(), epa], None)})
    points_file(state, points={"WI0099101": [44.51234, -89.51234], "WI0099103": [44.61234, -89.61234],
                               "WI0099102": None})
    out = tmp_path / "out"
    reg = {**EPA_REGISTRY, wi_id: wi_reg}
    result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": ["WI"]}}, registry=reg, now=NOW,
                        operation_rows={"WI": row})
    payload = read(out, "wi.json")
    ops = {o["source_key"]: o for o in payload["operations"]}
    assert (ops["0099101"]["lat"], ops["0099101"]["lon"], ops["0099101"]["point_basis"], ops["0099101"]["drawn"]) == (
        44.51234, -89.51234, "epa_facility", True)
    assert (ops["0099103"]["lat"], ops["0099103"]["lon"], ops["0099103"]["point_basis"], ops["0099103"]["drawn"]) == (
        44.61234, -89.61234, "epa_facility", False)
    assert (ops["0099102"]["lat"], ops["0099102"]["drawn"]) == (None, False)
    # EPA's own Wisconsin record: not in the state's file, and EPA's file is no source of Wisconsin's
    assert all(o["source_id"] == wi_id for o in payload["operations"]) and "WI0099101" not in ops
    assert [s["source_id"] for s in payload["sources"]] == [wi_id]
    assert payload["sources"][0]["note"] == wi_reg["note"]
    index = read(out, "index.json")["WI"]
    assert index["count_drawn"] == 1 and index["count_listed"] == len(wi)
    assert EPA_ID not in json.dumps(index)
    counts = result["epa_points"]["WI"]
    assert counts["given EPA's facility point"] == 2 and counts["no point in EPA's file"] == 1
    for name in ("wi.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


# ------------------------------------------------------------------ EPA's point and the county the list names
# The fixture county files (tests/fixtures/operations/counties) are invented squares: Mississippi's Example County is
# longitude -90 to -89, latitude 32 to 33; Sample County lies east of it (-89 to -88); St. Exampleton County north of
# it (latitude 33 to 34). The line between Example and Sample is longitude -89.0.

KM_LON_AT_32_5 = 111.0 * math.cos(math.radians(32.5))      # kilometres per degree of longitude at latitude 32.5


def one_ms(county, lat, lon, tmp_path):
    rec = ms_op("99811", ["MSG990211"], county_as_written=county)
    result, out, _state = ms_export(tmp_path, records=[rec], points={"MSG990211": [lat, lon]})
    return ops_of(out, "ms")["99811"], result


def east_of_line(km):
    return -89.0 + km / KM_LON_AT_32_5


def test_epas_point_inside_the_named_county_is_given(tmp_path):
    op, result = one_ms("Example", 32.5, -89.5, tmp_path)
    assert (op["lat"], op["lon"], op["point_basis"]) == (32.5, -89.5, "epa_facility")
    assert result["epa_points"] == {"MS": {"given EPA's facility point": 1}}


def test_epas_point_five_km_into_the_next_county_is_not_given(tmp_path):
    op, result = one_ms("Example", 32.5, east_of_line(5), tmp_path)
    assert (op["lat"], op["lon"], op["point_basis"], op["drawn"]) == (None, None, "none", False)
    assert result["epa_points"] == {"MS": {OPS.OUTSIDE_COUNTY: 1}}
    # the same point is given to a record naming the county it lies in
    op, _ = one_ms("Sample", 32.5, east_of_line(5), tmp_path / "sample")
    assert op["point_basis"] == "epa_facility"


def test_epas_point_300_m_over_the_line_is_given_and_700_m_is_not(tmp_path):
    op, result = one_ms("Example", 32.5, east_of_line(0.3), tmp_path)
    assert op["point_basis"] == "epa_facility" and op["lon"] == east_of_line(0.3)
    assert result["epa_points"] == {"MS": {"given EPA's facility point": 1}}
    op, result = one_ms("Example", 32.5, east_of_line(0.7), tmp_path / "far")
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.OUTSIDE_COUNTY: 1}}


@pytest.mark.parametrize("written", ["Saint Exampleton", "ST EXAMPLETON", "St. Exampleton County", "st exampleton",
                                     "Saint Exampleton Parish"])
def test_a_county_written_with_saint_matches_the_files_st(tmp_path, written):
    op, result = one_ms(written, 33.5, -89.5, tmp_path)
    assert op["point_basis"] == "epa_facility"
    assert result["epa_points"] == {"MS": {"given EPA's facility point": 1}}


@pytest.mark.parametrize("written", ["Nowhere", "Examples", "Sample Example"])
def test_a_county_name_not_in_the_file_gives_no_point(tmp_path, written):
    op, result = one_ms(written, 32.5, -89.5, tmp_path)
    assert (op["lat"], op["point_basis"]) == (None, "none")
    assert result["epa_points"] == {"MS": {OPS.COUNTY_NOT_FOUND: 1}}


def test_a_county_name_two_counties_of_the_file_carry_gives_no_point(tmp_path, monkeypatch):
    doc = json.loads((FIX / "counties" / "ms-counties.json").read_text())
    doc["counties"].append({**doc["counties"][1], "county": "Example Parish", "geoid": "28997"})
    (tmp_path / "counties").mkdir()
    (tmp_path / "counties" / "ms-counties.json").write_text(json.dumps(doc))
    monkeypatch.setattr(OPS, "COUNTY_DIR", tmp_path / "counties")
    op, result = one_ms("Example", 32.5, -89.5, tmp_path / "run")
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.COUNTY_NOT_FOUND: 1}}


def test_a_record_naming_no_county_is_given_no_epa_point(tmp_path):
    for i, county in enumerate((None, "", "  ")):
        op, result = one_ms(county, 32.5, -89.5, tmp_path / str(i))
        assert (op["lat"], op["point_basis"]) == (None, "none")
        assert result["epa_points"] == {"MS": {OPS.NO_COUNTY_NAMED: 1}}
    assert OPS.NO_COUNTY_NAMED in OPS.POINT_CASES


def test_a_county_blanked_by_the_reader_as_contact_text_gives_no_epa_point(tmp_path):
    from operations import ms_mdeq_afo as MS
    row = {"AI ID": "99831", "Agency Interest Name": "Example Hen House", "Permit #": "MSG990231",
           "Permit Type": "General Permit - CAFO", "City": "Exampleville", "County": "601-555-0100"}
    recs = MS.build([row], AT)[0]
    assert len(recs) == 1 and recs[0]["county_as_written"] is None
    result, out, _state = ms_export(tmp_path, records=recs, points={"MSG990231": [32.5, -89.5]})
    op = ops_of(out, "ms")["99831"]
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.NO_COUNTY_NAMED: 1}}


def test_a_state_with_no_county_file_is_given_no_epa_point(tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    monkeypatch.setattr(OPS, "COUNTY_DIR", tmp_path / "empty")
    result, out, _state = ms_export(tmp_path / "run")
    ops = ops_of(out, "ms")
    assert all(o["point_basis"] != "epa_facility" for o in ops.values())
    assert ops["99803"]["lat"] is None
    # whether or not the record names a county; the other cases keep their own words
    assert result["epa_points"]["MS"][OPS.NO_COUNTY_FILE] == 1
    assert "given EPA's facility point" not in result["epa_points"]["MS"]
    op, result = one_ms(None, 32.5, -89.5, tmp_path / "unnamed")
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.NO_COUNTY_FILE: 1}}


def test_the_log_line_counts_each_county_case_by_fixed_words(tmp_path):
    recs = [ms_op("99821", ["MSG990221"], county_as_written="Example"),          # given
            ms_op("99822", ["MSG990222"], county_as_written="Example"),          # 5 km into Sample County
            ms_op("99823", ["MSG990223"], county_as_written="Example"),          # 20 km into Sample County
            ms_op("99824", ["MSG990224"], county_as_written="Nowhere"),          # not in the file
            ms_op("99825", ["MSG990225"], county_as_written="Saint Exampleton")]  # given
    pts = {"MSG990221": [32.4, -89.4], "MSG990222": [32.5, east_of_line(5)], "MSG990223": [32.5, east_of_line(20)],
           "MSG990224": [32.5, -89.5], "MSG990225": [33.5, -89.5]}
    result, out, _state = ms_export(tmp_path, records=recs, points=pts)
    assert result["epa_points"] == {"MS": {"given EPA's facility point": 2, OPS.OUTSIDE_COUNTY: 2,
                                           OPS.COUNTY_NOT_FOUND: 1}}
    line = OPS.summary(result)
    assert ("EPA facility points MS: EPA's point outside the county the list names 2, county name not found 1, "
            "given EPA's facility point 2") in line
    assert "Nowhere" not in line and "Exampleton" not in line and "MSG99" not in line
    assert {OPS.OUTSIDE_COUNTY, OPS.COUNTY_NOT_FOUND, OPS.NO_COUNTY_FILE} <= set(OPS.POINT_CASES)
    assert read(out, "index.json")["MS"]["count_drawn"] == 2


def test_the_repositorys_county_files_of_the_asking_lists_states():
    """Mississippi's file holds its 82 counties, every one a TIGERweb county of state 28; the states whose lists ask
    for EPA's point and have no county file give none."""
    doc = json.loads((ROOT / "data" / "reference" / "ms-counties.json").read_text())
    assert doc["state"] == "MS" and len(doc["counties"]) == 82
    assert all(c["geoid"].startswith("28") and len(c["geoid"]) == 5 for c in doc["counties"])
    assert len({c["geoid"] for c in doc["counties"]}) == 82
    assert doc["source"]["url"].endswith("where=STATE%3D%2728%27&outFields=NAME,GEOID,BASENAME&returnGeometry=true"
                                         "&maxAllowableOffset=0.001&outSR=4326&f=geojson")



def test_pennsylvanias_county_file_holds_its_67_counties():
    """Pennsylvania's list asks for EPA's point (its reader is registered): its county file holds the state's 67
    counties, every one a TIGERweb county of state 42, so EPA's point can be checked against the county the list names."""
    doc = json.loads((ROOT / "data" / "reference" / "pa-counties.json").read_text())
    assert doc["state"] == "PA" and len(doc["counties"]) == 67
    assert all(c["geoid"].startswith("42") and len(c["geoid"]) == 5 for c in doc["counties"])
    assert len({c["geoid"] for c in doc["counties"]}) == 67
    assert doc["source"]["url"].endswith("where=STATE%3D%2742%27&outFields=NAME,GEOID,BASENAME&returnGeometry=true"
                                         "&maxAllowableOffset=0.001&outSR=4326&f=geojson")
    from build import status as S
    outlines = S.county_outlines(ROOT / "data" / "reference" / "pa-counties.json")
    assert len(outlines) == 67 and all(o[2] is not None for o in outlines)


# ------------------------------------------------------------------ a note on a list

def test_a_source_files_note_is_carried_to_the_source_line_of_the_state_file_and_the_index(tmp_path):
    text = "The entries are farms named in public notices as of Dec. 22, 2026, in the U.S. state's list."
    reg = {**REGISTRY, "ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "note": text}}
    result, out = run(tmp_path, fixture_records(), registry=reg)
    assert read(out, "ia.json")["sources"][0]["note"] == text
    assert read(out, "index.json")["IA"]["sources"][0]["note"] == text
    # a source whose file gives none carries no note, never an empty one
    assert "note" not in read(out, "ca.json")["sources"][0] and "note" not in read(out, "index.json")["CA"]["sources"][0]


@pytest.mark.parametrize("value", [
    "", " Padded.", "Padded. ", "No closing full stop", "One sentence. And another.", "A question? Then this.",
    "x" * 220 + ".", "Has <b>markup</b>.", "Has *stars*.", "Has [a link](x).", "See https://example.org now.",
    "A listing of a farm (not a report of a release).", "A listing of a farm (Not a report of a release).",
    "Two\nlines.", "Two  spaces.", 5, ["A list."], {"text": "A map."},
])
def test_a_note_out_of_its_form_stops_the_export_naming_the_source(tmp_path, value):
    reg = {**REGISTRY, "ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "note": value}}
    with pytest.raises(ValueError) as err:
        run(tmp_path, fixture_records(), registry=reg)
    assert str(err.value) == "ia-dnr-afo: the source file's note is not in its form"


def test_mississippis_note_says_the_counts_its_two_readings_of_the_operation_pages_support():
    """The pages read are recorded by id per reading; the note's counts are those of the two readings together, an
    operation read twice counted once."""
    import yaml
    reg = yaml.safe_load((ROOT / "data" / "sources" / "ms-mdeq-afo.yaml").read_text())
    basis = reg["gives_no_status_basis"]
    readings = basis["operation_pages"]
    assert [r["read"] for r in readings] == ["2026-12-22", "2026-12-23"]
    read = set().union(*(r["ai"] for r in readings))
    ending = set().union(*(r["poultry_coverage_ending_2026_10_31"] for r in readings))
    assert all(set(r["poultry_coverage_ending_2026_10_31"]) <= set(r["ai"]) for r in readings)
    assert (len(read), len(ending)) == (14, 7)
    assert (basis["operation_pages_read"], basis["operation_pages_with_an_end_date_before_the_read"]) == (14, 7)
    words = {7: "seven"}
    said = f"own pages for {len(read)} operations, read Dec. 22 and 23, 2026, {words[len(ending)]} poultry"
    assert said in reg["note"]
    assert OPS.note(reg, reg["id"]) == reg["note"]


@pytest.mark.parametrize("control", ["\t", "\r", "\n", "\x00", "\x1b", "\x01", "\x1f", "\x7f", "\x80", "\x85",
                                     "\x9b", "\x9f", "\u2028", "\u2029"])
def test_a_control_character_inside_a_note_is_refused(control):
    with pytest.raises(ValueError) as err:
        OPS.note({"note": f"The list names{control}each farm."}, "ia-dnr-afo")
    assert str(err.value) == "ia-dnr-afo: the source file's note is not in its form"
    assert OPS.note({"note": "The list names each farm."}, "ia-dnr-afo") == "The list names each farm."


def test_a_note_of_the_longest_length_is_kept():
    v = "x" * 219 + "."
    assert OPS.note({"note": v}, "ia-dnr-afo") == v and OPS.note({}, "ia-dnr-afo") is None


def test_the_repository_notes_are_the_sentences_written_and_in_their_form():
    import yaml
    want = {
        "ms-mdeq-afo": "The department's search lists active permits and coverages; on its own pages for 14 "
                       "operations, read Dec. 22 and 23, 2026, seven poultry coverages the search listed carried an "
                       "end date of Oct. 31, 2026.",
        "de-dnrec-cafo-notices": "The entries are farms named in public notices since Jan. 30, 2019, as having applied "
                                 "for coverage under the state's general permits for concentrated animal feeding "
                                 "operations.",
        "il-iepa-afo": "The inventory gives each operation's map point, county and kind of animal, and no operation "
                       "name.",
        "az-deq-afo": "The department types these places as commercial animal feeding operations or dairies; the "
                      "layer lists their permits of every program, among them air, drinking water, groundwater and "
                      "stormwater.",
        "or-oda-cafo": "The lists name only the operations whose permit renewals the department put out for public "
                       "comment on Sept. 3 and Oct. 20, 2026.",
        "wi-dnr-cafo": "Wisconsin's list names each permit by its permittee, the person or company that holds it.",
        "vt-aafm-lfo-mfo": "The large farm list is dated March 3, 2025, and the medium farm list Sept. 16, 2024.",
        "ga-epd-gag930000": "The list names the facilities covered under the general permit when the division reissued "
                            "it in November 2022.",
        "ga-epd-geos-cafo": "The entries are facilities named in applications filed through the division's online "
                            "permit system since 2020 for coverage under its general permits for concentrated animal "
                            "feeding operations.",
        "tn-tdec-cafo": "The list holds every feeding operation permit in the division's permit viewer, active and "
                        "inactive.",
        "nv-ndep-bwpc-cafo": "The list holds the division's permits for concentrated animal feeding operations, each "
                             "with its status and term dates.",
        "ct-doag-milk-producers": "The list holds the Department of Agriculture's active and inactive milk producer "
                                  "licenses for dairy farms, by business name and license number.",
        "id-isda-feedlots": "The list holds the state agriculture department's 2015 feedlot locations, updated in 2023.",
        "id-isda-dairies": "The list holds the state agriculture department's 2017 dairy locations.",
        "ut-ugrc-updes-cafo": "The list holds coverages issued from 2000 to 2008 under Utah's general permit for "
                              "concentrated animal feeding operations.",
        "us-epa-frs-al-cafo": "The list is EPA's registry copy of the Alabama Department of Environmental Management's "
                              "feeding operation registrations, with the status EPA's copy records.",
        "ks-sos-register-kdhe-livestock": "The list holds the state livestock permits the Kansas Department of Health "
                                          "and Environment noticed in the Kansas Register since July 5, 2001, each "
                                          "from its latest notice, leaving out archive issues that are page scans.",
    }
    found = {}
    for path in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        reg = yaml.safe_load(path.read_text())
        if isinstance(reg, dict) and "note" in reg:
            found[reg["id"]] = OPS.note(reg, reg["id"])
    assert found == want
    flagged = sorted(yaml.safe_load(p.read_text()).get("id") for p in (ROOT / "data" / "sources").glob("*.yaml")
                     if (yaml.safe_load(p.read_text()) or {}).get("points_from_epa") is True)
    assert flagged == ["ms-mdeq-afo", "wi-dnr-cafo"]          # Pennsylvania's records take the department's point


# ------------------------------------------------------------------ a row naming a source with no reader and no read

def test_a_row_naming_a_source_with_no_reader_and_no_saved_read_reports_it_missing(tmp_path):
    reg = {**MS_REGISTRY, "pa-example-afo": {"attribution": "Example Pennsylvania Agency", "name": "Example PA list",
                                          "states": ["PA"], "points_from_epa": True}}
    assert "pa-example-afo" not in OPS.known_sources({}, set(reg))
    state = tmp_path / "state"
    write_state(state, {MS_ID: ("MS", ms_records(), None)})
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": ["PA"]}}, registry=reg, now=NOW,
                        operation_rows={"PA": {"state": "PA", "sources": ["pa-example-afo"]}})
    payload = read(out, "pa.json")
    assert [s["source_id"] for s in payload["sources"]] == ["pa-example-afo"]
    src = payload["sources"][0]
    assert src["failure"]["kind"] == "state_missing" and src["read_at"] is None and not src["mapped"]
    assert read(out, "index.json")["PA"]["sources"] == payload["sources"]
    assert result["failures"] == [("pa-example-afo", "state_missing")]
    assert ("PA", "pa-example-afo") in result["without_records"]
    line = OPS.summary(result)
    assert "failures pa-example-afo state_missing" in line and "written without the records of pa-example-afo in PA" in line
    for name in ("pa.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


@pytest.mark.parametrize("named", [MS_ID, "pa-dep-cafo", "Not a source"])
def test_a_row_naming_a_source_of_another_state_stops_the_export(tmp_path, named):
    reg = {**MS_REGISTRY, "pa-dep-cafo": {"attribution": "Example Pennsylvania Agency", "name": "Example PA list",
                                          "states": ["PA"]}}
    state = tmp_path / "state"
    write_state(state, {MS_ID: ("MS", ms_records(), None)})
    points_file(state)
    out = tmp_path / "out"
    with pytest.raises(ValueError) as err:
        OPS.export(out, state_dir=state, rules={"operations": {"live_states": ["MS", "WY"]}}, registry=reg, now=NOW,
                   operation_rows={**MS_ROWS, "WY": {"state": "WY", "sources": [named]}})
    assert OPS.FOREIGN_SOURCE in str(err.value) and str(err.value).startswith("WY: ")
    assert not (out / "operations" / "wy.json").exists() and not (out / "operations" / "ms.json").exists()


# ------------------------------------------------------------------ an invalid county outline is never used

def test_an_invalid_county_outline_is_not_used_and_gives_no_point(tmp_path, monkeypatch):
    from shapely.geometry import box, mapping
    from build import status as S
    shell = list(box(-90, 32, -89, 33).exterior.coords)
    hole = list(box(-88.5, 32.2, -88.2, 32.8).exterior.coords)         # a hole outside its shell
    bad = {"type": "Polygon", "coordinates": [shell, hole]}
    doc = {"state": "MS", "counties": [{"county": "Example County", "geoid": "28991", "geometry": bad},
                                       {"county": "Sample County", "geoid": "28993",
                                        "geometry": mapping(box(-89, 32, -88, 33))}]}
    (tmp_path / "counties").mkdir()
    (tmp_path / "counties" / "ms-counties.json").write_text(json.dumps(doc))
    loaded = S.county_outlines(tmp_path / "counties" / "ms-counties.json")
    assert loaded[0][2] is None and loaded[1][2] is not None and loaded[1][2].is_valid
    monkeypatch.setattr(OPS, "COUNTY_DIR", tmp_path / "counties")
    # the point lies on the invalid outline's stray hole: never taken as inside Example County
    op, result = one_ms("Example", 32.5, -88.5, tmp_path / "run")
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.NO_USABLE_OUTLINE: 1}}
    op, result = one_ms("Example", 32.5, -89.5, tmp_path / "inside")
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.NO_USABLE_OUTLINE: 1}}
    # the valid county beside it is used as before
    op, result = one_ms("Sample", 32.5, -88.5, tmp_path / "valid")
    assert op["point_basis"] == "epa_facility"
    assert OPS.NO_USABLE_OUTLINE in OPS.POINT_CASES



# ------------------------------------------------------------------ county names fold spacing

def spaced_counties(tmp_path, monkeypatch):
    from shapely.geometry import box, mapping
    names = [("DeSoto County", (-90, 32, -89, 33)), ("La Crosse County", (-89, 32, -88, 33)),
             ("Fond du Lac County", (-90, 33, -89, 34)), ("Twin Oak County", (-89, 33, -88, 34)),
             ("Twinoak County", (-88, 33, -87, 34))]
    doc = {"state": "MS", "counties": [{"county": n, "geoid": f"2899{i}", "geometry": mapping(box(*b))}
                                       for i, (n, b) in enumerate(names)]}
    (tmp_path / "counties").mkdir()
    (tmp_path / "counties" / "ms-counties.json").write_text(json.dumps(doc))
    monkeypatch.setattr(OPS, "COUNTY_DIR", tmp_path / "counties")


@pytest.mark.parametrize("written,lat,lon", [("De Soto", 32.5, -89.5), ("DeSoto", 32.5, -89.5),
                                             ("DESOTO COUNTY", 32.5, -89.5), ("La Crosse", 32.5, -88.5),
                                             ("LaCrosse", 32.5, -88.5), ("Fond du Lac", 33.5, -89.5),
                                             ("Fond Du Lac County", 33.5, -89.5), ("FondduLac", 33.5, -89.5)])
def test_a_county_name_written_with_or_without_a_space_matches(tmp_path, monkeypatch, written, lat, lon):
    spaced_counties(tmp_path, monkeypatch)
    op, result = one_ms(written, lat, lon, tmp_path / "run")
    assert op["point_basis"] == "epa_facility"
    assert result["epa_points"] == {"MS": {"given EPA's facility point": 1}}


@pytest.mark.parametrize("written", ["Twin Oak", "Twinoak", "TWIN OAK COUNTY"])
def test_a_folded_name_two_counties_share_gives_no_point(tmp_path, monkeypatch, written):
    spaced_counties(tmp_path, monkeypatch)
    op, result = one_ms(written, 33.5, -88.5, tmp_path / "run")
    assert op["lat"] is None and result["epa_points"] == {"MS": {OPS.COUNTY_NOT_FOUND: 1}}


# ------------------------------------------------------------------ a list beside EPA's permit file

GA_ID = "ga-epd-gag930000"
GA_ROWS = {"GA": {"state": "GA", "sources": [EPA_ID, GA_ID]}, "KS": {"state": "KS", "sources": [EPA_ID]}}
GA_LIVE = ["GA", "KS"]


def ga_registry(beside=True):
    entry = {"attribution": "Example Georgia Agency", "name": "Example Georgia list", "gives_no_status": True}
    return {**EPA_REGISTRY, GA_ID: {**entry, "beside_epa": True} if beside else entry}


def epa_ga(key, status="in_force", words="Effective", lat=33.1, lon=-83.2):
    return operation(EPA_ID, key, "GA", name_as_written=f"Example {key} Dairy", lat=lat, lon=lon,
                     point_basis="epa_facility", status_as_written=words, read_at=AT,
                     link_ids={"npdes_permit": key}, norm={"family": "not_stated", "status": status,
                                                          "class_as_listed": None})


def ga_listed(key, numbers=None):
    numbers = [key] if numbers is None else numbers
    links = {} if not numbers else {"npdes_permit": numbers[0] if len(numbers) == 1 else numbers}
    return operation(GA_ID, key, "GA", name_as_written=f"Example Covered Dairy {key[-2:]}", point_basis="none",
                     permits=[{"number": n, "kind_as_written": "Example general permit"} for n in numbers],
                     link_ids=links, read_at=AT,
                     norm={"family": "not_stated", "status": "not_stated", "class_as_listed": None})


def ga_sources(epa=True):
    """EPA's read (its own fixture records and two Georgia permits: one in force, one expired) and Georgia's list of
    six: two numbers EPA's file holds (one written as a list of one), two it lacks, one of another number's form and
    one record with no federal permit number."""
    listed = [ga_listed("GAG939901"), ga_listed("GAG939902", ["GAG939902"]), ga_listed("GAG939961"),
              ga_listed("GAG939962"), ga_listed("GAG939963", ["NOT-A-NUMBER"]), ga_listed("X1", [])]
    listed[1]["link_ids"]["npdes_permit"] = ["GAG939902"]
    out = {GA_ID: ("GA", listed, None)}
    if epa:
        out[EPA_ID] = ("US", epa_records() + [epa_ga("GAG939901"),
                                              epa_ga("GAG939902", "not_in_force", "Expired", 33.2, -83.3)], None)
    return out


def ga_export(tmp_path, registry=None, sources=None, requests=None):
    state = tmp_path / "state"
    write_state(state, ga_sources() if sources is None else sources)
    out = tmp_path / "out"
    policy = RemovalList(requests) if requests is not None else None
    if policy is not None:
        for p in sorted(state.iterdir()):
            policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    try:
        result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": GA_LIVE}},
                            registry=ga_registry() if registry is None else registry, now=NOW,
                            operation_rows=GA_ROWS)
    finally:
        ACTIVE.reset(token)
    return result, out


def test_a_list_beside_epas_file_keeps_what_epas_file_lacks_and_drops_the_rest_counted(tmp_path):
    result, out = ga_export(tmp_path)
    ga = read(out, "ga.json")
    ids = [o["operation_id"] for o in ga["operations"]]
    assert ids == sorted([f"{EPA_ID}:GAG939901", f"{EPA_ID}:GAG939902", f"{GA_ID}:GAG939961", f"{GA_ID}:GAG939962",
                          f"{GA_ID}:GAG939963", f"{GA_ID}:X1"])
    # EPA's line first, then the state's own list
    assert [s["source_id"] for s in ga["sources"]] == [EPA_ID, GA_ID]
    assert read(out, "index.json")["GA"]["sources"] == ga["sources"]
    assert result["beside_epa"] == {"GA": {"listed in EPA's file too": 2, "not in EPA's file": 2,
                                           "no federal permit number": 2}}
    line = OPS.summary(result)
    assert ("beside EPA's file GA: listed in EPA's file too 2, no federal permit number 2, not in EPA's file 2"
            in line)
    assert "Example" not in line and "GAG9399" not in line
    for name in ("ga.json", "ks.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


def test_epas_records_are_unchanged_beside_the_list(tmp_path):
    result, out = ga_export(tmp_path)
    alone, alone_out = ga_export(tmp_path / "alone", sources={EPA_ID: ga_sources()[EPA_ID]},
                                 registry=ga_registry())
    epa_beside = [o for o in read(out, "ga.json")["operations"] if o["source_id"] == EPA_ID]
    epa_alone = [o for o in read(alone_out, "ga.json")["operations"] if o["source_id"] == EPA_ID]
    assert epa_beside == epa_alone and len(epa_beside) == 2
    assert read(out, "ks.json") == read(alone_out, "ks.json")
    saved = {r["operation_id"]: r for r in ga_sources()[EPA_ID][1]}
    for o in epa_beside:
        assert {k: v for k, v in o.items() if k not in ("drawn", "detail_cell", "releases")} == saved[o["operation_id"]]


def test_the_counts_are_the_sum_of_what_is_kept(tmp_path):
    result, out = ga_export(tmp_path)
    ga, index = read(out, "ga.json"), read(out, "index.json")["GA"]
    ops = ga["operations"]
    assert ga["count"] == index["count_listed"] == len(ops) == 6
    # EPA's permit in force with a point is drawn; the list's records have no point; the list gives no status
    assert index["count_drawn"] == sum(o["drawn"] for o in ops) == 1
    assert index["count_not_in_force"] == sum(o["norm"]["status"] == "not_in_force" for o in ops) == 1
    assert result["counts"]["GA"] == {"count_drawn": 1, "count_listed": 6, "count_not_in_force": 1,
                                      "count_epa_unpermitted": 0}


def test_a_record_with_no_federal_permit_number_is_kept(tmp_path):
    result, out = ga_export(tmp_path)
    kept = {o["source_key"] for o in read(out, "ga.json")["operations"] if o["source_id"] == GA_ID}
    assert {"X1", "GAG939963"} <= kept                    # no number, and a number not of the federal form
    assert {"GAG939961", "GAG939962"} <= kept and not {"GAG939901", "GAG939902"} & kept


def test_without_the_declaration_the_list_is_exported_whole(tmp_path):
    """The rule is the declaration's: a list whose registry file does not say beside_epa: true loses no record (a row
    naming it beside EPA's file is refused by tests/test_operation_sources.py, never by the export)."""
    result, out = ga_export(tmp_path, registry=ga_registry(beside=False))
    listed = [o for o in read(out, "ga.json")["operations"] if o["source_id"] == GA_ID]
    assert len(listed) == 6 and result["beside_epa"] == {}
    assert "beside EPA's file" not in OPS.summary(result)


def test_with_no_read_of_epas_file_the_list_is_kept_whole_and_counted(tmp_path):
    result, out = ga_export(tmp_path, sources=ga_sources(epa=False))
    ga = read(out, "ga.json")
    assert [o["source_id"] for o in ga["operations"]] == [GA_ID] * 6
    assert result["beside_epa"] == {"GA": {"EPA's file not read": 6}}
    assert result["failures"] == [(EPA_ID, "state_missing")]


def test_a_row_without_epas_file_leaves_a_declared_list_whole(tmp_path):
    state = tmp_path / "state"
    write_state(state, ga_sources())
    out = tmp_path / "out"
    result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": ["GA"]}}, registry=ga_registry(),
                        now=NOW, operation_rows={"GA": {"state": "GA", "sources": [GA_ID]}})
    ga = read(out, "ga.json")
    assert [o["source_id"] for o in ga["operations"]] == [GA_ID] * 6 and result["beside_epa"] == {}
    assert [s["source_id"] for s in ga["sources"]] == [GA_ID]


def test_a_request_removing_epas_record_never_brings_the_lists_record_into_view(tmp_path):
    requests = [{"id": "ga-1", "added": "2026-12-23", "kind": "record", "match": f"{EPA_ID}:GAG939901"}]
    result, out = ga_export(tmp_path, requests=requests)
    ids = {o["operation_id"] for o in read(out, "ga.json")["operations"]}
    assert f"{EPA_ID}:GAG939901" not in ids and f"{GA_ID}:GAG939901" not in ids
    assert read(out, "index.json")["GA"]["count_listed"] == 5
    assert result["beside_epa"]["GA"]["listed in EPA's file too"] == 2


def test_the_beside_words_are_fixed():
    assert OPS.BESIDE_CASES == ("listed in EPA's file too", "not in EPA's file", "no federal permit number",
                                "EPA's file not read", "number of an unpermitted facility record in EPA's file")
    assert OPS.BESIDE_UNPERMITTED == OPS.BESIDE_CASES[4]
    assert OPS.BESIDE_DROPPED == OPS.BESIDE_CASES[0]
    assert OPS.beside_epa({"beside_epa": True}) and not OPS.beside_epa({"beside_epa": "true"})
    assert not OPS.beside_epa({})


@pytest.mark.parametrize("fields", [("link_ids", "permits"), ("link_ids.npdes_permit",)])
def test_a_request_removing_the_lists_ids_never_shows_its_record_twice(tmp_path, fields):
    """A field request that takes link_ids, its permit number (which also takes the number out of the record's id) or
    the permit lines off the list's record of a number EPA's file lists: the list's saved read is compared before the
    requests, so the record stays out of view."""
    requests = [{"id": f"ga-{i}", "added": "2026-12-23", "kind": "field", "match": f,
                 "scope": {"operation_id": f"{GA_ID}:GAG939901"}} for i, f in enumerate(fields, 2)]
    result, out = ga_export(tmp_path, requests=requests)
    payload = read(out, "ga.json")
    ids = [o["operation_id"] for o in payload["operations"]]
    assert f"{EPA_ID}:GAG939901" in ids and len(ids) == 6
    assert [o["source_id"] for o in payload["operations"]].count(GA_ID) == 4
    assert not any(o["source_id"] == GA_ID and o["name_as_written"] == "Example Covered Dairy 01"
                   for o in payload["operations"])
    assert result["beside_epa"] == {"GA": {"listed in EPA's file too": 2, "not in EPA's file": 2,
                                           "no federal permit number": 2}}


# ------------------------------------------------------------------ EPA's unpermitted facility records

def epa_with_unpermitted(**facility):
    """EPA's fixture records with the fixtures' unpermitted facility record (KS0990017) given a facility row: in Kansas,
    with EPA's point unless `facility` changes it."""
    import test_operations_epa as E
    c, p, f = E.fixture_rows()
    return list(E.build(f=f + [{**E.UFT_FACILITY, **facility}])[0].values())


def uft_run(tmp_path, records=None, rows=None, live=("KS", "CO"), registry=EPA_REGISTRY, requests=None, extra=None):
    state = tmp_path / "state"
    write_state(state, {EPA_ID: ("US", epa_with_unpermitted() if records is None else records, None), **(extra or {})})
    policy = RemovalList(requests) if requests is not None else None
    if policy is not None:
        for p in sorted(state.iterdir()):
            policy.register(json.loads(p.read_text()))
    token = ACTIVE.set(policy)
    out = tmp_path / "out"
    try:
        result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": list(live)}}, registry=registry,
                            now=NOW, operation_rows=rows or {"KS": {"state": "KS", "sources": [EPA_ID]},
                                                             "CO": {"state": "CO", "sources": [EPA_ID]}})
    finally:
        ACTIVE.reset(token)
    return result, out


def test_epas_unpermitted_facility_record_is_drawn_like_a_listing_with_no_status_and_counted(tmp_path):
    """It holds no permit, so "in force" does not apply: with a point inside its state's box on a mapped source it is
    drawn, like a listing whose list gives it no status; never counted as not in force; counted per state."""
    result, out = uft_run(tmp_path)
    ks, idx = ops_of(out, "ks"), read(out, "index.json")
    r = ks["KS0990017"]
    assert r["norm"]["status"] == "not_stated" and r["permits"] == [] and r["drawn"] is True
    assert r["link_ids"]["unpermitted_facility"] == "KS0990017" and "npdes_permit" not in r["link_ids"]
    assert r["detail_cell"] == OPS.cell(38.3, -98.2)
    assert (idx["KS"]["count_drawn"], idx["KS"]["count_listed"], idx["KS"]["count_not_in_force"],
            idx["KS"]["count_epa_unpermitted"]) == (2, 2, 0, 1)
    assert idx["CO"]["count_epa_unpermitted"] == 0
    assert idx["KS"]["box"] == [-98.54321, 38.12345, -98.2, 38.3]
    assert result["counts"]["KS"]["count_epa_unpermitted"] == 1
    line = OPS.summary(result)
    assert "KS 2 drawn of 2 (1 EPA unpermitted facility records)" in line and "CO 0 drawn of 1;" in line
    assert "Example" not in line and "KS0990017" not in line
    for name in ("ks.json", "co.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


@pytest.mark.parametrize("facility,why", [({"GEOCODE_LATITUDE": "", "GEOCODE_LONGITUDE": ""}, "no point"),
                                          ({"GEOCODE_LATITUDE": "45.0", "GEOCODE_LONGITUDE": "-98.2"}, "outside")])
def test_epas_unpermitted_facility_record_with_no_point_or_outside_the_box_is_listed_not_drawn(tmp_path, facility, why):
    result, out = uft_run(tmp_path, records=epa_with_unpermitted(**facility))
    r = ops_of(out, "ks")["KS0990017"]
    assert r["drawn"] is False and read(out, "index.json")["KS"]["count_epa_unpermitted"] == 1
    assert (r["lat"] is None) is (why == "no point") and (r.get("point_outside_box") is True) is (why == "outside")


def test_epas_unpermitted_facility_record_on_a_stale_or_unmapped_source_is_not_drawn(tmp_path):
    reg = {**EPA_REGISTRY, EPA_ID: {**EPA_REGISTRY[EPA_ID], "data_date": "2015-12-03"}}
    result, out = uft_run(tmp_path, registry=reg)
    assert ops_of(out, "ks")["KS0990017"]["drawn"] is False
    idx = read(out, "index.json")["KS"]
    assert idx["count_drawn"] == 0 and idx["count_epa_unpermitted"] == 1


def test_is_drawn_reads_the_readers_mark_of_an_unpermitted_facility_record():
    from export.operation_counts import epa_unpermitted, is_drawn
    rec = {"source_id": EPA_ID, "lat": 38.3, "lon": -98.2, "norm": {"status": "not_stated"},
           "link_ids": {"unpermitted_facility": "KS0990017"}}
    assert epa_unpermitted(rec) and is_drawn(rec) is True
    assert is_drawn(rec, {EPA_ID}) is False                                         # not mapped
    assert is_drawn({**rec, "point_outside_box": True}) is False
    assert is_drawn({**rec, "lat": None}) is False
    # an EPA record with no status and no mark (a permit of blank status), and another source's record with the id name
    assert is_drawn({**rec, "link_ids": {"npdes_permit": "KS0990017"}}) is False
    assert is_drawn({**rec, "source_id": "ia-dnr-afo"}) is False
    assert is_drawn({**rec, "link_ids": {"unpermitted_facility": "not a key"}}) is False
    # a record marked and given a status by any means is judged by that status
    assert is_drawn({**rec, "norm": {"status": "not_in_force"}}) is False
    assert OPS.UNPERMITTED_LINK == __import__("operations.us_epa_icis_cafo", fromlist=["x"]).UNPERMITTED_ID


def test_the_index_counts_epas_unpermitted_facility_records_and_the_shape_requires_the_count(tmp_path):
    from export.operation_counts import check_operation_counts
    result, out = uft_run(tmp_path)
    index, ks = read(out, "index.json"), read(out, "ks.json")
    assert set(index["KS"]) == INDEX_KEYS | {"box", "detail_version"} and "count_epa_unpermitted" in INDEX_KEYS
    assert operation_counts(ks)["count_epa_unpermitted"] == 1
    bad = {"KS": {k: v for k, v in index["KS"].items() if k != "count_epa_unpermitted"}}
    with pytest.raises(ValueError, match="outside the published shape"):
        check_operations_shape("operations/index.json", bad)
    wrong = {"KS": {**index["KS"], "count_epa_unpermitted": 0}}
    with pytest.raises(ValueError, match="index counts"):
        check_operation_counts({"KS": ks}, wrong)


def test_a_request_that_removes_the_records_ids_takes_it_off_the_map_and_out_of_the_count(tmp_path):
    """The mark is the record's link id: a request that removes link_ids from it leaves a record with no status and
    no mark, which is listed and not drawn (nothing then reads it as a permit's record on the map)."""
    requests = [{"id": "ks-1", "added": "2026-12-25", "kind": "field", "match": "link_ids",
                 "scope": {"operation_id": f"{EPA_ID}:KS0990017"}}]
    result, out = uft_run(tmp_path, requests=requests)
    r = ops_of(out, "ks")["KS0990017"]
    assert "link_ids" not in r or r["link_ids"] in ({}, None)
    assert r["drawn"] is False and read(out, "index.json")["KS"]["count_epa_unpermitted"] == 0


def test_a_list_beside_epas_file_keeps_its_record_of_an_unpermitted_facility_records_number(tmp_path):
    """The beside rule compares federal permit numbers (npdes_permit) alone: EPA's unpermitted facility record holds
    its number under its own link id, so a state list's record that carries that number is kept, counted under its
    own word, and EPA's record is shown beside it."""
    uft = epa_with_unpermitted(STATE_CODE="GA", GEOCODE_LATITUDE="33.05", GEOCODE_LONGITUDE="-83.25")
    ga_uft = next(r for r in uft if r["source_key"] == "KS0990017")
    assert ga_uft["state"] == "GA"
    sources = ga_sources()
    sources[EPA_ID] = ("US", [r for r in sources[EPA_ID][1] if r["source_key"] != "KS0990017"] + [ga_uft], None)
    sources[GA_ID] = ("GA", sources[GA_ID][1] + [ga_listed("KS0990017")], None)
    result, out = ga_export(tmp_path, sources=sources)
    ids = {o["operation_id"] for o in read(out, "ga.json")["operations"]}
    assert {f"{EPA_ID}:KS0990017", f"{GA_ID}:KS0990017"} <= ids
    assert f"{GA_ID}:GAG939901" not in ids                      # a permit number EPA's file lists: dropped as before
    assert result["beside_epa"]["GA"] == {"listed in EPA's file too": 2, "not in EPA's file": 2,
                                          "no federal permit number": 2,
                                          "number of an unpermitted facility record in EPA's file": 1}
    idx = read(out, "index.json")["GA"]
    assert idx["count_epa_unpermitted"] == 1 and idx["count_listed"] == 8
    # Kansas lost the record to Georgia (its facility's state): nothing of it is left in Kansas' file
    assert read(out, "index.json")["KS"]["count_epa_unpermitted"] == 0


def test_beside_epa_records_counts_an_unpermitted_facility_records_number_and_keeps_the_record():
    tally = {}
    rec = ga_listed("GAG939970")
    kept = OPS.beside_epa_records([rec], {"GAG939901"}, tally, frozenset({"GAG939970"}))
    assert kept == [rec] and tally == {OPS.BESIDE_UNPERMITTED: 1}
    tally = {}
    assert OPS.beside_epa_records([rec], {"GAG939970"}, tally, frozenset({"GAG939970"})) == []
    assert tally == {OPS.BESIDE_DROPPED: 1}


# ------------------------------------------------------------------ a list whose every record EPA's file lists too

def test_a_list_whose_every_record_epas_file_lists_is_marked_on_its_source_line_with_no_count(tmp_path):
    """Georgia's roster of ten, every one of its permit numbers in EPA's file: the list gives the state no listing of
    its own, and its source line says so as a flag (the site prints one sentence for it); EPA's line and every other
    list's stay false."""
    listed = [ga_listed("GAG939901"), ga_listed("GAG939902")]
    sources = {**ga_sources(), GA_ID: ("GA", listed, None)}
    result, out = ga_export(tmp_path, sources=sources)
    for doc in (read(out, "ga.json"), read(out, "index.json")["GA"]):
        line = {s["source_id"]: s for s in doc["sources"]}
        assert line[GA_ID]["all_in_epa_file"] is True and line[EPA_ID]["all_in_epa_file"] is False
        assert 2 not in [v for v in line[GA_ID].values() if type(v) is int]   # a flag, never a count
    assert not [o for o in read(out, "ga.json")["operations"] if o["source_id"] == GA_ID]
    assert result["beside_epa"] == {"GA": {"listed in EPA's file too": 2}}
    assert read(out, "ks.json")["sources"][0]["all_in_epa_file"] is False
    for name in ("ga.json", "ks.json", "index.json"):
        OPS.check_operations_shape(f"operations/{name}", read(out, name))


@pytest.mark.parametrize("case", ["some kept", "no read of EPA's file", "no read of the list", "not beside"])
def test_a_list_that_gives_the_state_a_listing_or_was_not_compared_is_not_marked(tmp_path, case):
    """The flag is true only when the list's saved read holds at least one record and EPA's file lists every one:
    a list with a record EPA's file lacks, a list read while EPA's file has no read to export, a list with no read
    to export and a list without the declaration stay false."""
    sources, registry = ga_sources(), ga_registry()
    if case == "no read of EPA's file":
        sources = {GA_ID: ("GA", [ga_listed("GAG939901")], None)}
    elif case == "no read of the list":
        sources = {EPA_ID: sources[EPA_ID]}
    elif case == "not beside":
        sources, registry = {**sources, GA_ID: ("GA", [ga_listed("GAG939901")], None)}, ga_registry(beside=False)
    result, out = ga_export(tmp_path, sources=sources, registry=registry)
    line = {s["source_id"]: s for s in read(out, "ga.json")["sources"]}
    assert line[GA_ID]["all_in_epa_file"] is False


def test_a_request_removing_the_lists_records_leaves_the_mark_as_the_saved_reads_give_it(tmp_path):
    """The comparison is made on the saved reads before the requests: a request that removes the list's record or
    EPA's leaves the mark as the two files give it, so the flag never tells what a request removed."""
    listed = [ga_listed("GAG939901"), ga_listed("GAG939902")]
    sources = {**ga_sources(), GA_ID: ("GA", listed, None)}
    requests = [{"id": "ga-9", "added": "2026-12-25", "kind": "record", "match": f"{GA_ID}:GAG939901"},
                {"id": "ga-10", "added": "2026-12-25", "kind": "record", "match": f"{EPA_ID}:GAG939902"}]
    result, out = ga_export(tmp_path, sources=sources, requests=requests)
    line = {s["source_id"]: s for s in read(out, "ga.json")["sources"]}
    assert line[GA_ID]["all_in_epa_file"] is True


# ------------------------------------------------------------------ what a list's date is, and the word for its key

def test_a_lists_date_is_the_lists_own_unless_its_source_file_says_it_is_the_newest_entrys(tmp_path):
    for given, want in ((None, "list"), ("list", "list"), ("newest_entry", "newest_entry")):
        extra = {} if given is None else {"data_date_of": given}
        reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "data_date": "2008-12-01", **extra}}
        result, out = run(tmp_path / str(given), ia_only(invented("99961")), rules=IA_LIVE, registry=reg)
        for src in (read(out, "ia.json")["sources"][0], read(out, "index.json")["IA"]["sources"][0]):
            assert src["data_date"] == "2008-12-01" and src["data_date_of"] == want
            assert src["mapped_reason"] == "stale"                  # the three-year rule reads the date either way
    result, out = run(tmp_path / "none", ia_only(invented("99961")), rules=IA_LIVE)
    assert read(out, "ia.json")["sources"][0]["data_date_of"] is None     # no date, nothing said of it


@pytest.mark.parametrize("value,date_given", [("newest entry", True), ("Newest_entry", True), ("oldest_entry", True),
                                              ("", True), (True, True), (["list"], True), ("list", False),
                                              ("newest_entry", False)])
def test_a_data_date_of_outside_its_words_or_without_a_date_stops_the_export_naming_the_source_only(tmp_path, value,
                                                                                                    date_given):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "data_date_of": value,
                          **({"data_date": "2008-12-01"} if date_given else {})}}
    with pytest.raises(ValueError) as e:
        run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, registry=reg)
    assert str(e.value) == f"ia-dnr-afo: {OPS.DATA_DATE_OF_FORM}"
    assert not (tmp_path / "out" / "operations").exists()


def test_utahs_date_is_its_newest_coverages_and_every_file_that_says_what_its_date_is_says_it_in_form():
    import yaml
    seen = {}
    for path in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        row = yaml.safe_load(path.read_text())
        if isinstance(row, dict) and "data_date_of" in row:
            seen[path.stem] = OPS.data_date_of(row, path.stem)
    assert seen == {"ut-ugrc-updes-cafo": "newest_entry"}
    ut = yaml.safe_load((ROOT / "data" / "sources" / "ut-ugrc-updes-cafo.yaml").read_text())
    assert ut["data_date"] == "2008-12-01"


def test_a_key_label_is_carried_on_both_source_rows(tmp_path):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "key_label": "Registration"}}
    result, out = run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, registry=reg)
    assert read(out, "ia.json")["sources"][0]["key_label"] == "Registration"
    assert read(out, "index.json")["IA"]["sources"][0]["key_label"] == "Registration"
    result, out = run(tmp_path / "b", ia_only(invented("99961")), rules=IA_LIVE)
    assert read(out, "ia.json")["sources"][0]["key_label"] is None


BAD_KEY_LABEL = ["registration", "Registration:", "Registration number #", " Registration", "Registration ",
                 "Two  Words", "One Two Three Four Five", "Reg-istration", "Registration 2", "", "A" * 41, 7, True,
                 ["Registration"], "Violation Number", "Unpermitted Facility", "Release Id", "Spill Number",
                 "Polluter Id"]


@pytest.mark.parametrize("value", BAD_KEY_LABEL)
def test_a_key_label_outside_its_form_stops_the_export_naming_the_source_only(tmp_path, value):
    reg = {"ia-dnr-afo": {**REGISTRY["ia-dnr-afo"], "key_label": value}}
    with pytest.raises(ValueError) as e:
        run(tmp_path, ia_only(invented("99961")), rules=IA_LIVE, registry=reg)
    assert str(e.value) == f"ia-dnr-afo: {OPS.KEY_LABEL_FORM}"
    assert not (tmp_path / "out" / "operations").exists()


def test_alabamas_registrations_name_their_key_and_every_file_that_names_one_names_it_in_form():
    import yaml
    seen = {}
    for path in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        row = yaml.safe_load(path.read_text())
        if isinstance(row, dict) and "key_label" in row:
            seen[path.stem] = OPS.key_label(row, path.stem)
    assert seen == {"us-epa-frs-al-cafo": "Registration"}
