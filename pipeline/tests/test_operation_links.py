"""The tie between a farm waste record and a listed feeding operation (export/operation_links.py): a record ties to a
listing only when both agencies' records carry the same number; listed_operation on the record, releases on the
listing, the removal requests' cut, detail_version and the shape check. Every name, place, number and request here is
invented; the requests are synthetic.
Run from pipeline/: python -m pytest tests/test_operation_links.py -q
"""
from __future__ import annotations

import copy
import csv as std_csv
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from build.removal_inputs import ACTIVE, filtered
from export import operation_links as L
from export import operations as OPS
from export.operation_counts import CONTRACT_FAILURE, check_operations_shape
from export.removals import RemovalList
from operations import base
from operations.schema import operation

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-22T07:41:00Z"
NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
IA, MD = "ia-example-spills", "md-example-violations"
NC, TX = "nc-example-releases", "tx-example-incidents"
TIES = {
    IA: {"fields": ["raw.site"], "list_key": "ia_st_fac_id", "number_name": "site number", "never": []},
    MD: {"fields": ["raw.site"], "list_key": "source_key", "number_name": "site number", "never": []},
    NC: {"fields": ["raw.permits"], "list_key": "nc_permit", "number_name": "permit number",
         "never": ["AWG100000"]},
    TX: {"fields": ["raw.rows.rn"], "list_key": "tceq_rn", "number_name": "regulated entity number", "never": [],
         "never_where": {"reg_ent_name": "GENERIC INCIDENT"}},
}
REGISTRY = {"ia-dnr-afo": {"attribution": "Example Iowa Agency", "name": "Example Iowa list",
                           "listed_as": "animal feeding operation"},
            "md-mde-afo": {"attribution": "Example Maryland Agency", "name": "Example Maryland list"},
            **{sid: {"id": sid, "event_types": ["farm_release"], "operation_tie": tie} for sid, tie in TIES.items()}}
ROWS = {"IA": {"sources": ["ia-dnr-afo"]}, "MD": {"sources": ["md-mde-afo"]}}
LIVE = {"operations": {"live_states": ["IA", "MD"]}}


@pytest.fixture(autouse=True)
def no_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")    # the build state's folder, never the repository's
    token = ACTIVE.set(None)
    yield
    ACTIVE.reset(token)


# ------------------------------------------------------------------ invented records

def listing(key, st="IA", sid="ia-dnr-afo", name="Example Hollow Farm", status="in_force", written="Active",
            lat=42.01234, lon=-93.56789, address="10 Example Road", **links):
    return operation(sid, key, st, name_as_written=name, address_as_written=address,
                     address_basis="location", town_as_written="Exampleton", county_as_written="Example",
                     lat=lat, lon=lon, point_basis="site" if lat is not None else "none", status_as_written=written,
                     read_at=AT, link_ids={k: v for k, v in links.items()},
                     norm={"family": "cattle", "status": status, "class_as_listed": None})


def record(n, site, sid=IA, st="IA", kind="agency_record", started="2025-05-28T00:00:00-05:00", **kw):
    raw = {"site": site, "county": "Example County", "narrative": "Manure reached a ditch near Exampleton."}
    raw.update(kw.pop("raw", {}))
    rec = {"event_id": f"{sid}:{n}", "source_id": sid, "source_record_id": str(n), "event_type": "farm_release",
           "category": "farm", "state": st, "status": "unknown", "started_at": started, "reported_at": None,
           "published_at": None, "sampled_at": None, "time_precision": "day", "set_aside": None,
           "superseded": None, "duplicate_of": None, "water_slugs": [],
           "farm": {"record_kind": kind, "facility_as_written": "Example Hollow Farm"}, "raw": raw}
    rec.update(kw)
    return rec


def prepared(*listings_, states=("IA", "MD")):
    """The operations as prepare() gives them, built by hand: each listing drawn by the export's own rule."""
    payloads, index = {}, {}
    for st in states:
        ops = [dict(o) for o in listings_ if o["state"] == st]
        for o in ops:
            o["drawn"] = o["norm"]["status"] == "in_force" and o.get("lat") is not None
            o["detail_cell"] = OPS.cell(o.get("lat"), o.get("lon"))
            o["releases"] = []
        payloads[st] = {"state": st, "sources": [], "count": len(ops), "operations": ops}
        index[st] = {"detail_version": OPS.detail_version(ops, [])}
    return {"states": list(states), "payloads": payloads, "index": index, "changed": set()}


def link_all(prep, records, changed=()):
    linker = L.Linker(prep, L.declarations(REGISTRY), set(changed))
    out = {}
    for rec in records:
        tie = linker.link(rec)
        if tie:
            rec = {**rec, "listed_operation": tie}
        out[rec["event_id"]] = rec
    linker.apply(prep)
    return out, linker


def releases(prep, st="IA"):
    return {o["operation_id"]: o["releases"] for o in prep["payloads"][st]["operations"]}


# ------------------------------------------------------------------ the rule

def test_an_exact_number_ties_the_record_to_its_one_listing_and_the_listing_to_the_record():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"), listing("90002", ia_st_fac_id="310000002"))
    out, linker = link_all(prep, [record(1, "310000001")])
    assert out[f"{IA}:1"]["listed_operation"] == {
        "operation_id": "ia-dnr-afo:90001", "state": "IA", "number_name": "site number", "number": "310000001",
        "drawn": True, "status_as_written": "Active"}
    assert releases(prep) == {"ia-dnr-afo:90001": [f"{IA}:1"], "ia-dnr-afo:90002": []}
    assert linker.counts()[IA] == {"tied": 1, "listings": 1, "two or more listings": 0, "no listing": 0,
                                   "no number": 0, L.CUT: 0}


def test_the_listings_name_is_never_copied_onto_the_record():
    prep = prepared(listing("90001", name="Example Hollow Farm North", ia_st_fac_id="310000001"))
    out, _ = link_all(prep, [record(1, "310000001")])
    assert "Example Hollow Farm North" not in json.dumps(out[f"{IA}:1"]["listed_operation"])
    assert set(out[f"{IA}:1"]["listed_operation"]) == {"operation_id", "state", "number_name", "number", "drawn",
                                                       "status_as_written"}


def test_numbers_are_compared_after_trimming_only_with_leading_zeros_and_case_kept():
    prep = prepared(listing("90001", ia_st_fac_id="0012345"), listing("90002", ia_st_fac_id=" 12346 "),
                    listing("90003", ia_st_fac_id="ab777"))
    recs = [record(1, "12345"), record(2, " 0012345 "), record(3, "12346"), record(4, "AB777")]
    out, linker = link_all(prep, recs)
    assert "listed_operation" not in out[f"{IA}:1"]                       # the zeros are part of the number
    assert out[f"{IA}:2"]["listed_operation"]["number"] == "0012345"     # trimmed, the zeros kept
    assert out[f"{IA}:3"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90002"
    assert "listed_operation" not in out[f"{IA}:4"]                       # letter case is kept
    assert linker.counts()[IA]["tied"] == 2 and linker.counts()[IA]["no listing"] == 2


def test_a_number_in_never_never_ties_and_the_general_permit_alone_is_no_number():
    prep = prepared(listing("90001", st="IA", nc_permit="AWG100000"), states=("IA",))
    nc = [record(1, None, sid=NC, st="IA", raw={"permits": ["AWG100000"]})]
    out, linker = link_all(prep, nc)
    assert "listed_operation" not in out[f"{NC}:1"]
    assert linker.counts()[NC]["no number"] == 1 and linker.counts()[NC]["tied"] == 0
    assert L.record_values(nc[0], L.declaration(REGISTRY[NC], NC)) == []


def test_one_number_on_two_listings_ties_nothing_and_is_counted():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"), listing("90002", ia_st_fac_id=["310000009",
                                                                                               "310000001"]))
    out, linker = link_all(prep, [record(1, "310000001")])
    assert "listed_operation" not in out[f"{IA}:1"]
    assert all(r == [] for r in releases(prep).values())
    assert linker.counts()[IA]["two or more listings"] == 1 and linker.counts()[IA]["tied"] == 0


def test_a_number_no_listing_carries_ties_nothing_and_is_counted():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    out, linker = link_all(prep, [record(1, "310000555"), record(2, None), record(3, "   ")])
    assert not any("listed_operation" in r for r in out.values())
    assert linker.counts()[IA]["no listing"] == 1 and linker.counts()[IA]["no number"] == 2


def test_a_mistyped_second_copy_of_a_permit_beside_the_right_one_still_ties():
    prep = prepared(listing("90001", st="IA", nc_permit="AWS990006"), states=("IA",))
    rec = record(1, None, sid=NC, st="IA", raw={"permits": ["AWS990006", "AWS99006"]})
    out, linker = link_all(prep, [rec])
    assert out[f"{NC}:1"]["listed_operation"]["number"] == "AWS990006"
    assert out[f"{NC}:1"]["listed_operation"]["number_name"] == "permit number"
    # but two right numbers that name two listings tie nothing
    prep = prepared(listing("90001", st="IA", nc_permit="AWS990006"), listing("90002", st="IA", nc_permit="AWS99006"),
                    states=("IA",))
    out, linker = link_all(prep, [copy.deepcopy(rec)])
    assert "listed_operation" not in out[f"{NC}:1"] and linker.counts()[NC]["two or more listings"] == 1


def test_a_listing_the_map_does_not_draw_ties_with_drawn_false_and_its_status_as_listed():
    prep = prepared(listing("90001", status="not_in_force", written="Inactive", ia_st_fac_id="310000001"),
                    listing("90002", lat=None, lon=None, ia_st_fac_id="310000002"))
    out, _ = link_all(prep, [record(1, "310000001"), record(2, "310000002")])
    assert {k: out[f"{IA}:1"]["listed_operation"][k] for k in ("drawn", "status_as_written")} == \
        {"drawn": False, "status_as_written": "Inactive"}
    assert {k: out[f"{IA}:2"]["listed_operation"][k] for k in ("drawn", "status_as_written")} == \
        {"drawn": False, "status_as_written": "Active"}


def test_a_complaint_ties_and_keeps_its_kind():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    complaint = record(1, "310000001", kind="complaint", unconfirmed_complaint=True)
    out, linker = link_all(prep, [complaint])
    assert out[f"{IA}:1"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90001"
    assert out[f"{IA}:1"]["farm"]["record_kind"] == "complaint" and out[f"{IA}:1"]["unconfirmed_complaint"] is True
    assert linker.tied["ia-dnr-afo:90001"][0][2]["kind"] == "complaint"


@pytest.mark.parametrize("field,value", [("duplicate_of", f"{IA}:9"), ("superseded", f"revised by {IA}:9")])
def test_a_duplicate_or_a_superseded_record_never_ties(field, value):
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    out, linker = link_all(prep, [record(1, "310000001", **{field: value})])
    assert "listed_operation" not in out[f"{IA}:1"] and releases(prep)["ia-dnr-afo:90001"] == []
    assert sum(linker.counts()[IA].values()) == 0                  # no record of its own: counted under no case
    assert f"{IA}:1" in linker.farm_ids                            # still a farm waste record the export wrote


def test_a_duplicate_yields_to_the_record_it_duplicates_which_ties():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    out, _ = link_all(prep, [record(1, "310000001"), record(2, "310000001", duplicate_of=f"{IA}:1")])
    assert out[f"{IA}:1"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90001"
    assert "listed_operation" not in out[f"{IA}:2"] and releases(prep)["ia-dnr-afo:90001"] == [f"{IA}:1"]


def test_a_record_whose_waters_the_placement_guard_set_aside_is_published_and_ties():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    aside = [{"water_slug": "example-creek-ia", "reason": "name match too far"}]
    out, linker = link_all(prep, [record(1, "310000001", set_aside=aside)])
    assert out[f"{IA}:1"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90001"
    assert releases(prep)["ia-dnr-afo:90001"] == [f"{IA}:1"] and linker.counts()[IA]["tied"] == 1


def test_only_farm_waste_records_of_a_declaring_source_tie():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    sewage = record(1, "310000001", category="sewage", event_type="sso")
    other = record(2, "310000001", sid="ia-example-other")
    out, linker = link_all(prep, [sewage, other])
    assert not any("listed_operation" in r for r in out.values())
    assert linker.farm_ids == {"ia-example-other:2"}


def test_a_record_of_a_state_not_live_for_operations_never_ties():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"), states=("IA",))
    prep["states"] = ["MD"]                                        # the operations' live states, without Iowa
    out, linker = link_all(prep, [record(1, "310000001")])
    assert "listed_operation" not in out[f"{IA}:1"] and sum(linker.counts()[IA].values()) == 0
    # and a record ties to a listing of its own state only
    prep = prepared(listing("90001", ia_st_fac_id="310000001"), states=("IA", "MD"))
    out, _ = link_all(prep, [record(2, "310000001", st="MD")])
    assert "listed_operation" not in out[f"{IA}:2"]


def test_a_listings_own_key_ties_by_source_key():
    prep = prepared(listing("66001", st="MD", sid="md-mde-afo", lat=39.1, lon=-76.8),
                    listing("66002", st="MD", sid="md-mde-afo", lat=39.2, lon=-76.9))
    out, _ = link_all(prep, [record(1, "66002", sid=MD, st="MD"), record(2, "6600", sid=MD, st="MD")])
    assert out[f"{MD}:1"]["listed_operation"]["operation_id"] == "md-mde-afo:66002"
    assert out[f"{MD}:1"]["listed_operation"]["state"] == "MD"
    assert "listed_operation" not in out[f"{MD}:2"]


def test_a_tie_by_a_listings_own_key_never_lands_on_a_record_without_a_permit():
    prep = prepared(listing("66003", st="MD", sid="md-mde-afo", lat=39.1, lon=-76.8, unpermitted_facility="66003"),
                    listing("66004", st="MD", sid="md-mde-afo", lat=39.2, lon=-76.9))
    out, _ = link_all(prep, [record(1, "66003", sid=MD, st="MD"), record(2, "66004", sid=MD, st="MD")])
    assert "listed_operation" not in out[f"{MD}:1"]
    assert out[f"{MD}:2"]["listed_operation"]["operation_id"] == "md-mde-afo:66004"


def test_a_placeholder_entitys_number_never_ties():
    prep = prepared(listing("RN100000001", st="IA", tceq_rn="RN100000001"),
                    listing("RN100000002", st="IA", tceq_rn="RN100000002"), states=("IA",))
    generic = record(1, None, sid=TX, st="IA", raw={"rows": [{"rn": "RN100000001",
                                                               "reg_ent_name": " generic  incident ZIP CODE 75000"}]})
    real = record(2, None, sid=TX, st="IA", raw={"rows": [{"rn": "RN100000001", "reg_ent_name": "GENERIC INCIDENT"},
                                                          {"rn": "RN100000002", "reg_ent_name": "Example Dairy"}]})
    out, linker = link_all(prep, [generic, real])
    assert "listed_operation" not in out[f"{TX}:1"] and linker.counts()[TX]["no number"] == 1
    assert out[f"{TX}:2"]["listed_operation"]["number"] == "RN100000002"


def test_the_values_read_through_lists_and_take_text_or_whole_numbers_only():
    tie = L.declaration({"operation_tie": {"fields": ["raw.a", "raw.b.c"], "list_key": "k", "number_name": "site number",
                                           "never": ["9"]}}, "ia-example")
    rec = {"raw": {"a": [" 1 ", 2, 2.5, True, None, "", "9"], "b": [{"c": "3"}, {"c": ["4", "1"]}, {"d": "5"}]}}
    assert L.record_values(rec, tie) == ["1", "2", "3", "4"]


# ------------------------------------------------------------------ releases and detail_version

def test_releases_list_the_newest_record_first_then_by_id():
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    recs = [record(1, "310000001", started="2023-01-02T00:00:00-06:00"),
            record(2, "310000001", started="2025-06-01T00:00:00-05:00"),
            record(4, "310000001", started=None, reported_at="2024-03-01T00:00:00-06:00"),
            record(3, "310000001", started="2025-06-01T00:00:00-05:00"),
            record(5, "310000001", started=None)]
    link_all(prep, recs)
    assert releases(prep)["ia-dnr-afo:90001"] == [f"{IA}:2", f"{IA}:3", f"{IA}:4", f"{IA}:1", f"{IA}:5"]


def _version(recs, *listings_):
    prep = prepared(*listings_)
    link_all(prep, [copy.deepcopy(r) for r in recs])
    return prep["index"]["IA"]["detail_version"]


def test_the_detail_version_moves_with_a_tie_a_tied_records_start_and_its_kind():
    one = [listing("90001", ia_st_fac_id="310000001")]
    base_version = _version([record(1, "310000001")], *one)
    assert len(base_version) == 12
    assert base_version == _version([record(1, "310000001")], *one)                         # stable
    assert base_version != _version([record(1, "310000555")], *one)                         # no tie
    assert base_version != _version([record(1, "310000001", started="2024-05-28T00:00:00-05:00")], *one)
    assert base_version != _version([record(1, "310000001", kind="complaint")], *one)
    # a record that ties to nothing changes nothing a popup prints
    assert _version([record(1, "310000555")], *one) == _version([record(2, "310000556")], *one)


# ------------------------------------------------------------------ the shape check

def test_the_shape_check_refuses_a_releases_id_that_names_no_exported_farm_record():
    op = {**listing("90001", ia_st_fac_id="310000001"), "drawn": True, "detail_cell": None,
          "releases": [f"{IA}:1"]}
    payload = {"state": "IA", "sources": [], "count": 1, "operations": [op]}
    check_operations_shape("operations/ia.json", payload, {f"{IA}:1", f"{IA}:2"})
    check_operations_shape("operations/ia.json", payload)
    for farm_ids, releases_ in (({f"{IA}:2"}, [f"{IA}:1"]), (set(), [f"{IA}:1"]),
                                ({f"{IA}:1"}, [f"{IA}:1", f"{IA}:1"]), ({f"{IA}:1"}, [""]),
                                ({f"{IA}:1"}, [{"event_id": f"{IA}:1"}]), ({f"{IA}:1"}, f"{IA}:1")):
        bad = copy.deepcopy(payload)
        bad["operations"][0]["releases"] = releases_
        with pytest.raises(ValueError) as err:
            check_operations_shape("operations/ia.json", bad, farm_ids)
        assert str(err.value) == CONTRACT_FAILURE
    missing = copy.deepcopy(payload)
    del missing["operations"][0]["releases"]
    check_operations_shape("operations/ia.json", missing)               # the removal code's check: optional
    with pytest.raises(ValueError):
        check_operations_shape("operations/ia.json", missing, {f"{IA}:1"})   # the exporter's own: always present


def test_the_exporter_writes_no_file_when_a_releases_id_names_no_record_it_wrote(tmp_path):
    write_state(tmp_path / "state", {"ia-dnr-afo": ("IA", [listing("90001", ia_st_fac_id="310000001")])})
    prep = OPS.prepare(state_dir=tmp_path / "state", rules=LIVE, registry=REGISTRY, now=NOW, operation_rows=ROWS)
    prep["payloads"]["IA"]["operations"][0]["releases"] = [f"{IA}:404"]
    with pytest.raises(ValueError) as err:
        OPS.finish(prep, tmp_path / "out", farm_ids={f"{IA}:1"})
    assert str(err.value) == CONTRACT_FAILURE and not (tmp_path / "out" / "operations").exists()


# ------------------------------------------------------------------ the export's path, with removal requests

def write_state(state_dir: Path, sources: dict) -> None:
    """sources: {source_id: (state, records)}: a whole generation as the readers write it."""
    import importlib
    state_dir.mkdir(parents=True, exist_ok=True)
    versions = {importlib.import_module(f"operations.{n}").SOURCE_ID: importlib.import_module(f"operations.{n}").VERSION
                for n in base.READERS}
    index = {}
    for sid, (st, records) in sources.items():
        records = sorted(records, key=lambda r: r["operation_id"])
        doc = {"source_id": sid, "read_at": AT, "count": len(records), "stated_count": len(records),
               "rows_read": len(records), "source_updated": None, "version": versions[sid], "dropped": {},
               "notes": {}, "operations": records}
        (state_dir / f"{sid}.json").write_text(json.dumps(doc))
        index[sid] = {"source_id": sid, "state": st, "last_good": {k: doc[k] for k in base.SUMMARY_KEYS},
                      "held": None, "failure": None, "last_run": {"at": AT, "outcome": "accepted"}, "read_at": AT,
                      "probed_at": None}
    (state_dir / "index.json").write_text(json.dumps(index))


PAIRS = [("90001", "310000001", 1), ("90002", "310000002", 2)]


def req(i, **kw):
    return {"id": f"req-{i}", "added": "2026-12-23", **kw}


def export_path(tmp_path, requests=(), records=None, listings_=None):
    """The export's own order: every input registered (as build/removal_inputs.publication_inputs registers the files
    under data/), the records as read kept, the requests applied to the farm records (changed_records) and to the
    listings (prepare), each record linked as its files would be written (its event file and its CSV row), the
    releases set and the operations files written; then the removal code's own last pass over what was written.
    Returns ({event_id: record as written}, {operation_id: listing as written}, the linker, {event_id: CSV row})."""
    listings_ = listings_ if listings_ is not None else [
        listing(k, name=f"Example Farm {k}", address=f"{k} Example Road", ia_st_fac_id=v) for k, v, _ in PAIRS]
    records = records if records is not None else [
        record(n, v, farm={"record_kind": "agency_record", "facility_as_written": f"Example Farm {k}"},
               raw={"narrative": f"Manure reached Example Ditch {n}."}) for k, v, n in PAIRS]
    state, out = tmp_path / "state", tmp_path / "out"
    write_state(state, {"ia-dnr-afo": ("IA", listings_)})
    ties = L.declarations(REGISTRY)
    policy = RemovalList(list(requests))
    for p in sorted(state.iterdir()):
        policy.register(json.loads(p.read_text()))
    policy.register(copy.deepcopy(records))
    token = ACTIVE.set(policy)
    try:
        before = copy.deepcopy(records)
        as_read = L.records_as_read(before, ties)
        after = filtered(before)
        changed = L.changed_records(before, {}, after, {}, ties)
        prep = OPS.prepare(state_dir=state, rules=LIVE, registry=REGISTRY, now=NOW, operation_rows=ROWS)
        linker = L.Linker(prep, ties, changed, as_read, policy)
        (out / "events").mkdir(parents=True)
        (out / "csv").mkdir(parents=True)
        rows = []
        for rec in after or []:
            tie = linker.link(rec)
            if tie:
                rec["listed_operation"] = tie
            (out / "events" / f"{rec['event_id'].replace(':', '~3A')}.json").write_text(json.dumps(rec))
            rows.append(L.record_forms(rec)[2])
        if rows:
            with (out / "csv" / "all-reports-2025.csv").open("w", newline="", encoding="utf-8") as f:
                writer = std_csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        linker.apply(prep)
        OPS.finish(prep, out, farm_ids=linker.farm_ids)
        policy.publish(out)
        policy.enforce(out)
    finally:
        ACTIVE.reset(token)
    written = {}
    for p in (out / "events").iterdir():
        doc = json.loads(p.read_text())
        if isinstance(doc, dict):
            written[doc["event_id"]] = doc
    ops = {o["operation_id"]: o for o in json.loads((out / "operations" / "ia.json").read_text())["operations"]}
    csv_rows = {}
    if (out / "csv" / "all-reports-2025.csv").exists():
        with (out / "csv" / "all-reports-2025.csv").open(newline="", encoding="utf-8") as f:
            csv_rows = {r["event_id"]: r for r in std_csv.DictReader(f)}
    return written, ops, linker, csv_rows


def test_with_no_request_both_pairs_tie_on_the_export_path(tmp_path):
    recs, ops, linker, rows = export_path(tmp_path)
    assert recs[f"{IA}:1"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90001"
    assert recs[f"{IA}:2"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90002"
    assert ops["ia-dnr-afo:90001"]["releases"] == [f"{IA}:1"] and ops["ia-dnr-afo:90002"]["releases"] == [f"{IA}:2"]
    assert (rows[f"{IA}:1"]["listed_operation_id"], rows[f"{IA}:1"]["listed_operation_number"]) == \
        ("ia-dnr-afo:90001", "310000001")
    assert linker.counts()[IA]["tied"] == 2


REQUESTS = {
    "a record request on the record": [{"kind": "record", "match": f"{IA}:1"}],
    "a record request on the listing": [{"kind": "record", "match": "ia-dnr-afo:90001"}],
    "a field request on the record": [{"kind": "field", "match": "raw.narrative", "scope": {"event_id": f"{IA}:1"}}],
    "a field request on the listing": [{"kind": "field", "match": "address_as_written",
                                        "scope": {"operation_id": "ia-dnr-afo:90001"}}],
    "a text request that changes the record": [{"kind": "text", "match": "Example Ditch 1"}],
    "a text request that changes the listing": [{"kind": "text", "match": "90001 Example Road"}],
    "a text request that changes both": [{"kind": "text", "match": "Example Farm 90001"}],
    # requests that change a side only in what the export writes
    "a field request naming listed_operation on the record": [{"kind": "field", "match": "listed_operation",
                                                               "scope": {"event_id": f"{IA}:1"}}],
    "a field request naming the link's number on the record": [{"kind": "field", "match": "listed_operation.number",
                                                                "scope": {"event_id": f"{IA}:1"}}],
    "a field request naming releases on the listing": [{"kind": "field", "match": "releases",
                                                        "scope": {"operation_id": "ia-dnr-afo:90001"}}],
    "a field request naming a CSV column on the record": [{"kind": "field", "match": "farm_facility",
                                                           "scope": {"event_id": f"{IA}:1"}}],
}


@pytest.mark.parametrize("case", sorted(REQUESTS))
def test_any_request_that_changes_either_side_cuts_the_tie(tmp_path, case):
    requests = [req(i, **r) for i, r in enumerate(REQUESTS[case])]
    recs, ops, linker, rows = export_path(tmp_path, requests)
    assert "listed_operation" not in recs.get(f"{IA}:1", {})
    assert f"{IA}:1" not in json.dumps(list(ops.values()))
    if "ia-dnr-afo:90001" in ops:
        assert ops["ia-dnr-afo:90001"].get("releases", []) == []
    if f"{IA}:1" in rows:
        assert (rows[f"{IA}:1"]["listed_operation_id"], rows[f"{IA}:1"]["listed_operation_number"]) == ("", "")
    counts = linker.counts()[IA]
    # the other pair is untouched and ties, in every form
    assert recs[f"{IA}:2"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90002"
    assert ops["ia-dnr-afo:90002"]["releases"] == [f"{IA}:2"]
    assert rows[f"{IA}:2"]["listed_operation_id"] == "ia-dnr-afo:90002"
    if case == "a record request on the record":
        assert f"{IA}:1" not in recs and counts["tied"] == 1 and counts[L.CUT] == 0
    else:
        if case == "a record request on the listing":
            assert "ia-dnr-afo:90001" not in ops
        assert counts[L.CUT] == 1 and counts["tied"] == 1 and counts["no listing"] == 0
    if case == "a field request naming a CSV column on the record":
        # the last pass removes the record's facility name from its copies; the tie that would show it is cut
        assert "Example Farm 90001" not in json.dumps(recs[f"{IA}:1"]["farm"])
        assert ops["ia-dnr-afo:90001"]["name_as_written"] == "Example Farm 90001"


def test_a_request_that_changes_neither_side_cuts_nothing(tmp_path):
    requests = [req(0, kind="text", match="Nowhere Example Phrase"), req(1, kind="record", match="ia-example-other:7")]
    recs, ops, linker, rows = export_path(tmp_path, requests)
    assert linker.counts()[IA]["tied"] == 2 and linker.counts()[IA][L.CUT] == 0
    assert ops["ia-dnr-afo:90001"]["releases"] == [f"{IA}:1"]


SHARED = [listing("90001", name="Example Farm A", address="1 Example Lane", ia_st_fac_id="310000001"),
          listing("90002", name="Example Farm B", address="2 Example Lane", ia_st_fac_id="310000001")]


@pytest.mark.parametrize("requests", [
    [],
    [req(0, kind="record", match="ia-dnr-afo:90001")],
    [req(0, kind="field", match="link_ids", scope={"operation_id": "ia-dnr-afo:90001"})],
    [req(0, kind="field", match="link_ids.ia_st_fac_id", scope={"operation_id": "ia-dnr-afo:90001"})],
])
def test_a_request_never_makes_a_tie_from_a_number_two_listings_carry(tmp_path, requests):
    recs, ops, linker, _ = export_path(tmp_path, requests, records=[record(1, "310000001")],
                                       listings_=copy.deepcopy(SHARED))
    assert "listed_operation" not in recs[f"{IA}:1"]
    assert all(o.get("releases", []) == [] for o in ops.values())
    assert linker.counts()[IA]["two or more listings"] == 1 and linker.counts()[IA]["tied"] == 0


def test_a_duplicate_whose_kept_record_a_request_removed_stays_untied(tmp_path):
    kept, copy_ = record(1, "310000001"), record(3, "310000001", duplicate_of=f"{IA}:1")
    recs, ops, linker, _ = export_path(tmp_path / "a", records=[copy.deepcopy(kept), copy.deepcopy(copy_)])
    assert recs[f"{IA}:1"]["listed_operation"]["operation_id"] == "ia-dnr-afo:90001"
    assert "listed_operation" not in recs[f"{IA}:3"]
    recs, ops, linker, _ = export_path(tmp_path / "b", [req(0, kind="record", match=f"{IA}:1")],
                                       records=[copy.deepcopy(kept), copy.deepcopy(copy_)])
    # the copy names the removed record's id, so the request removes it too; untied either way
    assert f"{IA}:1" not in recs and "listed_operation" not in recs.get(f"{IA}:3", {})
    assert ops["ia-dnr-afo:90001"]["releases"] == [] and linker.counts()[IA]["tied"] == 0
    # and where the copy stays published without its mark (the status build ran with the request), the mark as read
    # keeps it untied
    prep = prepared(listing("90001", ia_st_fac_id="310000001"))
    as_read = L.records_as_read([kept, copy_], L.declarations(REGISTRY))
    linker = L.Linker(prep, L.declarations(REGISTRY), set(), as_read)
    assert linker.link({**copy_, "duplicate_of": None}) is None and sum(linker.counts()[IA].values()) == 0


def test_a_record_whose_revision_a_request_removed_stays_untied(tmp_path):
    parent = record(1, "310000001")
    child = record(4, None, started="2025-06-02T00:00:00-05:00", parent_event_id=f"{IA}:1")
    recs, ops, linker, _ = export_path(tmp_path, [req(0, kind="record", match=f"{IA}:4")],
                                       records=[parent, child])
    assert f"{IA}:4" not in recs and "listed_operation" not in recs[f"{IA}:1"]
    assert ops["ia-dnr-afo:90001"]["releases"] == [] and linker.counts()[IA]["tied"] == 0


def test_records_as_read_mark_the_readers_duplicates_and_the_superseded_records():
    recs = [record(1, "1"), record(2, "1", duplicate_of=f"{IA}:1"),
            record(3, "1", started="2025-07-01T00:00:00-05:00", parent_event_id=f"{IA}:1"),
            record(5, "1", sid="ia-example-other")]
    read = L.records_as_read(recs, L.declarations(REGISTRY))
    assert set(read) == {f"{IA}:1", f"{IA}:2", f"{IA}:3"}
    assert [read[f"{IA}:{n}"]["duplicate"] for n in (1, 2, 3)] == [False, True, False]
    assert [read[f"{IA}:{n}"]["superseded"] for n in (1, 2, 3)] == [True, False, False]
    assert read[f"{IA}:1"]["category"] == "farm" and read[f"{IA}:1"]["record"] is recs[0]


# ------------------------------------------------------------------ the removal code reads the link as the record's

def test_a_late_removal_takes_the_link_away_and_keeps_the_record_and_its_csv_row(tmp_path):
    from export import csv as C
    out = tmp_path / "out"
    (out / "events").mkdir(parents=True)
    (out / "csv").mkdir(parents=True)
    link = {"operation_id": "ia-dnr-afo:90001", "state": "IA", "number_name": "state facility ID",
            "number": "310000001", "drawn": True, "status_as_written": "Active"}
    rec = {**record(1, "310000001"), "listed_operation": link}
    other = record(2, "310000002")
    for r in (rec, other):
        (out / "events" / f"{r['event_id'].replace(':', '~3A')}.json").write_text(json.dumps(r))
    header = ["event_id", "source_id", "farm_facility", "listed_operation_id", "listed_operation_number"]
    with (out / "csv" / "all-reports-2025.csv").open("w", newline="", encoding="utf-8") as f:
        w = std_csv.writer(f)
        w.writerow(header)
        w.writerow([rec["event_id"], IA, "Example Hollow Farm", "ia-dnr-afo:90001", "310000001"])
        w.writerow([other["event_id"], IA, "Example Hollow Farm", "", ""])
    policy = RemovalList([req(0, kind="record", match="ia-dnr-afo:90001")])
    policy.register({"operation_id": "ia-dnr-afo:90001", "source_id": "ia-dnr-afo", "source_key": "90001"})
    token = ACTIVE.set(policy)
    try:
        policy.publish(out)
        policy.enforce(out)
    finally:
        ACTIVE.reset(token)
    with (out / "csv" / "all-reports-2025.csv").open(newline="", encoding="utf-8") as f:
        rows = {r["event_id"]: r for r in std_csv.DictReader(f)}
    assert set(rows) == {f"{IA}:1", f"{IA}:2"}                                  # no farm record's row is withdrawn
    assert rows[f"{IA}:1"] == {"event_id": f"{IA}:1", "source_id": IA, "farm_facility": "Example Hollow Farm",
                               "listed_operation_id": "", "listed_operation_number": ""}
    kept = json.loads((out / "events" / f"{IA}~3A1.json").read_text())
    assert kept == record(1, "310000001")                                        # the record, without its link
    assert C.COLUMNS[-7:-5] == ["listed_operation_id", "listed_operation_number"]    # the average columns follow


def test_the_link_is_the_records_own_field_for_every_request():
    link = {"operation_id": "ia-dnr-afo:90001", "state": "IA", "number_name": "state facility ID",
            "number": "310000001", "drawn": True, "status_as_written": "Active"}
    rec = {**record(1, "310000001"), "listed_operation": link}
    # a request scoped to the record reaches inside the link, and takes the whole link away
    policy = RemovalList([req(0, kind="field", match="listed_operation.number", scope={"event_id": f"{IA}:1"})])
    policy.register(copy.deepcopy(rec))
    out = policy.apply(copy.deepcopy(rec))
    assert "listed_operation" not in out and out["event_id"] == f"{IA}:1" and policy.changes(rec)
    # a request scoped to the operation never reaches the record's link
    policy = RemovalList([req(0, kind="field", match="number_name", scope={"operation_id": "ia-dnr-afo:90001"})])
    policy.register(copy.deepcopy(rec))
    assert policy.apply(copy.deepcopy(rec)) == rec and not policy.changes(rec)
    # a record request by literal text never reads the link
    policy = RemovalList([req(0, kind="record", match="state facility ID")])
    policy.register(copy.deepcopy(rec))
    assert f"{IA}:1" not in policy.removed_ids and policy.apply(copy.deepcopy(rec)) == rec
    # the probe changes nothing: no id withdrawn, nothing learned
    policy = RemovalList([req(0, kind="field", match="listed_operation", scope={"event_id": f"{IA}:1"})])
    before = (set(policy.removed_ids), {k: set(v) for k, v in policy.field_texts.items()})
    assert policy.changes(rec) and policy.changes([rec])
    assert (set(policy.removed_ids), {k: set(v) for k, v in policy.field_texts.items()}) == before
    assert not RemovalList([]).changes(rec)


# ------------------------------------------------------------------ a request never reaches the declarations

def test_a_request_inside_a_declaration_never_changes_it_or_stops_the_export(tmp_path):
    src = tmp_path / "sources"
    src.mkdir()
    (src / "ia-example-spills.yaml").write_text(yaml.safe_dump({"id": IA, "event_types": ["farm_release"],
                                                                "operation_tie": TIES[IA]}))
    (src / "broken.yaml").write_text("id: [unclosed\n")
    requests = [req(0, kind="text", match="st_fac"), req(1, kind="text", match="site num"),
                req(2, kind="field", match="list_key"), req(3, kind="field", match="operation_tie")]
    policy = RemovalList(requests)
    token = ACTIVE.set(policy)
    try:
        ties = L.load_declarations(src)
        assert ties == L.declarations({IA: {"operation_tie": TIES[IA]}})
        # the same requests over the registry's filtered copy would have rewritten it
        assert filtered({"operation_tie": TIES[IA]}) != {"operation_tie": TIES[IA]}
        prep = prepared(listing("90001", ia_st_fac_id="310000001"))
        linker = L.Linker(prep, ties, set(), None, policy)
        # the link would carry "site number", which a request rewrites: the tie is cut, and nothing stops
        assert linker.link(record(1, "310000001")) is None and linker.counts()[IA][L.CUT] == 1
    finally:
        ACTIVE.reset(token)
    text = (ROOT / "pipeline" / "export" / "build.py").read_text()
    assert 'links_mod.load_declarations(DATA_DIR / "sources")' in text and "links_mod.declarations(" not in text


def test_changed_records_compares_the_record_and_its_placement():
    a = record(1, "310000001")
    assert L.changed_records([a], {}, [a], {}, {IA}) == set()                     # the filter gave back the same
    same = copy.deepcopy(a)
    assert L.changed_records([a], {}, [same], {}, {IA}) == set()
    assert L.changed_records([a], {}, [{**same, "raw": {**same["raw"], "site": "[removed on request]"}}], {},
                             {IA}) == {f"{IA}:1"}
    assert L.changed_records([a], {f"{IA}:1": {"note": "on Example Creek"}}, [same],
                             {f"{IA}:1": {"note": "on [removed on request]"}}, {IA}) == {f"{IA}:1"}
    assert L.changed_records([a], {}, [{**same, "event_id": f"{IA}:r0123"}], {}, {IA}) == {f"{IA}:r0123"}
    assert L.changed_records([a], {}, [{**same, "raw": {}}], {}, {"other-source"}) == set()
    o = listing("90001", ia_st_fac_id="310000001")
    assert L.changed_operations([o], [copy.deepcopy(o)]) == set()
    assert L.changed_operations([o], [{**o, "name_as_written": "[removed on request]"}]) == {"ia-dnr-afo:90001"}


# ------------------------------------------------------------------ the declarations

@pytest.mark.parametrize("tie", [
    "raw.site", {"fields": [], "list_key": "k", "number_name": "site number", "never": []},
    {"fields": ["raw.site"], "list_key": "k", "number_name": "site number"},
    {"fields": ["raw.site"], "list_key": "K", "number_name": "site number", "never": []},
    {"fields": ["raw.site"], "list_key": "k", "number_name": "Site Number", "never": []},
    {"fields": ["raw.site"], "list_key": "k", "number_name": "site number", "never": [" AWG1 "]},
    {"fields": ["raw..site"], "list_key": "k", "number_name": "site number", "never": []},
    {"fields": ["raw.site"], "list_key": "k", "number_name": "site number", "never": [], "never_where": {"a.b": "X"}},
    {"fields": ["raw.site"], "list_key": "k", "number_name": "site number", "never": [], "extra": 1},
])
def test_a_declaration_out_of_its_form_stops_the_export_naming_the_source_only(tie):
    with pytest.raises(ValueError) as err:
        L.declaration({"operation_tie": tie}, "ia-example-spills")
    assert str(err.value) == f"ia-example-spills: {L.DECLARATION}"


def test_the_repository_declares_the_proven_ties():
    found = {}
    for p in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        # a record source's declaration is export/operation_records.py's (tests/test_operation_records.py pins it)
        if isinstance(d, dict) and "operation_tie" in d and d.get("role") != L.RECORD_ROLE:
            tie = L.declaration(d, d["id"])
            assert "farm_release" in d["event_types"]
            found[d["id"]] = (tie["fields"], tie["list_key"], tie["number_name"], sorted(tie["never"]),
                              tie["never_where"])
    assert {k: (v["fields"], v["list_key"], v["number_name"], sorted(v["never"]), v["never_where"])
            for k, v in L.load_declarations(ROOT / "data" / "sources").items()} == found
    assert found == {
        "ca-swrcb-enforcement-animal": (["raw.facility_id"], "source_key", "facility ID", [], {}),
        "ia-dnr-focomp-spills": (["raw.st_fac_id"], "ia_st_fac_id", "state facility ID", [], {}),
        "md-mde-afo-inspections-farm": (["raw.ai_id"], "source_key", "site number", [], {}),
        "md-mde-afo-violations-farm": (["raw.ai_id"], "source_key", "site number", [], {}),
        "mi-egle-nsite-cafo-compliance": (["raw.permit_numbers"], "npdes_permit", "permit number", ["MIG010000"], {}),
        "mn-mpca-incidents-farm": (["raw.row.AI_ID_source", "raw.row.AI_ID_Location"], "mn_ai_id",
                                   "agency interest ID", [], {}),
        "mt-deq-pir-reading-room": (["raw.permits", "raw.facility_numbers"], "source_key", "permit number",
                                    ["MTG010000"], {}),
        "nc-deq-afo-complaints-violations": (["raw.permit"], "nc_permit", "permit number", ["AWG100000"], {}),
        "nc-deq-press-releases-animal-waste": (["raw.permits"], "nc_permit", "permit number", ["AWG100000"], {}),
        "tn-tdec-complaints-animal-waste": (["raw.permit_no"], "npdes_permit", "permit number", [], {}),
        "tx-tceq-complaints-livestock": (["raw.regulated_entities.rn"], "tceq_rn", "regulated entity number", [],
                                         {"name": "generic incident"}),
        "tx-tceq-spills-farm": (["raw.rows.rn"], "tceq_rn", "regulated entity number", [],
                                {"reg_ent_name": "generic incident"}),
        "us-epa-icis-farm-sev": (["raw.npdes_id"], "npdes_permit", "permit number", [], {}),
    }


# ------------------------------------------------------------------ the log and the downloads

def test_the_log_line_holds_counts_under_fixed_words_and_nothing_from_the_records():
    prep = prepared(listing("90001", name="Example Hollow Farm", ia_st_fac_id="310000001"))
    _, linker = link_all(prep, [record(1, "310000001"), record(2, "310000555"), record(3, None)])
    lines = linker.summary()
    assert len(lines) == len(TIES)
    line = next(x for x in lines if f", {IA}:" in x)
    assert line == (f"farm records tied to a listed operation, {IA}: tied 1, listings 1, two or more listings 0, "
                    "no listing 1, no number 1")
    words = re.sub(r"\d+", "", "".join(lines))
    for sid in TIES:
        words = words.replace(sid, "")
    assert set(re.findall(r"[a-z]+", words)) <= {"farm", "records", "tied", "to", "a", "listed", "operation",
                                                  "listings", "two", "or", "more", "no", "listing", "number"}


def test_the_log_line_never_tells_that_a_request_cut_a_tie(tmp_path):
    _, _, cut, _ = export_path(tmp_path / "a", [req(0, kind="field", match="listed_operation",
                                                    scope={"event_id": f"{IA}:1"})])
    _, _, kept, _ = export_path(tmp_path / "b")
    line = next(x for x in cut.summary() if f", {IA}:" in x)
    assert cut.counts()[IA][L.CUT] == 1 and "cut" not in line and "request" not in line
    assert line.replace("tied 1", "tied 2").replace("listings 1", "listings 2") == \
        next(x for x in kept.summary() if f", {IA}:" in x)


def test_the_csv_carries_the_listed_operation_and_its_number_on_a_tied_record_only(tmp_path, monkeypatch):
    from build import status as S
    from common import event
    from export import csv as C
    monkeypatch.setattr(S, "_STATES", {"IA"})
    rows = []
    for rid, tie in (("1", {"operation_id": "ia-dnr-afo:90001", "state": "IA", "number_name": "site number",
                            "number": "0310000001", "drawn": True, "status_as_written": "Active"}), ("2", None)):
        e = event(source_id="ia-test", source_record_id=rid, event_type="farm_release", status="unknown",
                  started_at="2026-10-20T10:00:00-05:00", water_slugs=[], farm={"record_kind": "agency_record"})
        e["fixture"] = False
        if tie:
            e["listed_operation"] = tie
        rows.append(e)
    C.write_csvs(rows, [], [], tmp_path / "csv", page_ids=set(), as_of="2026-11-03T12:00:00Z")
    with (tmp_path / "csv" / "all-reports-2026.csv").open(newline="", encoding="utf-8") as f:
        got = {r["record_id"]: r for r in std_csv.DictReader(f)}
    assert (got["1"]["listed_operation_id"], got["1"]["listed_operation_number"]) == ("ia-dnr-afo:90001", "0310000001")
    assert (got["2"]["listed_operation_id"], got["2"]["listed_operation_number"]) == ("", "")


def test_the_export_ties_each_record_before_its_file_and_its_copies_are_written():
    text = (ROOT / "pipeline" / "export" / "build.py").read_text()
    loop = text[text.index("rec = public_record(e, pl, redactor"):text.index('phase_done("per_event_files")')]
    assert loop.index("linker.link(rec)") < loop.index('rec["listed_operation"] = tie') \
        < loop.index("write_event(OUT_DIR / rec[\"file\"]") < loop.index("csv_events.append(rec)") \
        < loop.index("out_events.append(slim_event(rec))")
    # the records' changes are read right after the requests are applied, before anything else changes them
    assert text.index("[filtered(v) for v in inputs]") < text.index("links_mod.changed_records(") \
        < text.index("detail_mod.enrich(events")
