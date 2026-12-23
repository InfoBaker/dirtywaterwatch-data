"""The reader of Illinois EPA's animal feeding operations inventory, on invented rows in the layer's own columns and
value forms (fixtures/operations/il-afo-*.json; the layer description is cut to its field names, types and aliases).
Every identifier, county, code and point in them is invented. Expected mappings are written out here, never read
from the reader's own tables.

The records are checked against the shared box (operations.schema.STATE_BOX).
Run from pipeline/: python -m pytest tests/test_operations_fourth_b.py -q
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, il_iepa_afo as IL, schema
from operations.schema import EMAIL, KEYS, PHONE, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-22T07:41:00Z"
ROWS = json.loads((FIX / "il-afo-rows.json").read_text())
LAYER = json.loads((FIX / "il-afo-layer.json").read_text())


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def asked(rows):
    """The rows as the layer answers a read that names its columns."""
    return [{k: a[k] for k in IL.COLUMNS} for a in rows]


def il(rows=None):
    rows = asked(ROWS) if rows is None else rows
    recs, dropped, notes, withheld = IL.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def with_row(rows, oid, **change):
    return [dict(a, **change) if a["OBJECTID"] == oid else a for a in rows]


def response(url: str, obj, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, json.dumps(obj).encode(), True
    r.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
    return r


class Layer:
    """The layer answering the count and offset pages from the fixture rows, with only the columns asked for (or
    every column, when ignore_fields); count_add states a different count, cut shortens every page."""

    def __init__(self, rows, ignore_fields=False, count_add=0, cut=0):
        self.rows = sorted(rows, key=lambda a: a["OBJECTID"])
        self.fields = {f["name"]: f for f in LAYER["fields"]}
        self.ignore_fields, self.count_add, self.cut, self.calls = ignore_fields, count_add, cut, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, LAYER)
        if q.get("returnCountOnly") == "true":
            return response(url, {"count": len(self.rows) + self.count_add})
        assert q["orderByFields"] == "OBJECTID ASC" and q["returnGeometry"] == "false"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = list(self.rows[0]) if self.ignore_fields else q["outFields"].split(",")
        page = [{k: a[k] for k in want} for a in self.rows[off:off + n]]
        page = page[:len(page) - self.cut] if self.cut else page
        return response(url, {"fields": [self.fields[k] for k in want], "features": [{"attributes": a} for a in page]})


def run(web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=IL.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(IL, ctx, state)


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ------------------------------------------------------------------ the whole fixture

def test_every_row_is_read_and_what_is_left_out_is_counted():
    recs, dropped, notes, withheld = il()
    assert len(ROWS) == 16
    assert sorted(recs) == ["W9900000001", "W9900000002", "W9900000003", "W9900000004", "W9900000005",
                            "W9900000006", "W9900000007", "W9900000009", "W9900000010", "W9900000011",
                            "W9900000012"]
    assert dropped == {"rows of one id that disagree": 2} and withheld == ["W9900000008"]
    assert notes == {"cells left blank: they read as a telephone number or e-mail address": 1,
                     "rows folded into another row's operation": 3,
                     "counties left out (placeholder)": 1,
                     "points outside the state's box": 1}


def test_every_record_passes_the_shared_check_with_the_illinois_box():
    for r in il()[0].values():
        check_operation(r)
        assert list(r) == [k for k in KEYS if k in r]


def test_without_an_illinois_box_the_shared_check_refuses_the_record(monkeypatch):
    """The shared check refuses a state with no box."""
    r = il()[0]["W9900000001"]
    monkeypatch.delitem(schema.STATE_BOX, "IL")
    with pytest.raises(schema.OperationError, match="state has no box"):
        check_operation(r)


def test_a_record_is_the_layers_own_fields_with_no_name_address_status_or_permit():
    r = il()[0]["W9900000001"]
    assert r["operation_id"] == "il-iepa-afo:W9900000001" and r["state"] == "IL"
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"]) == (
        None, None, None, None)
    assert r["county_as_written"] == "Example"
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"]) == (40.111111, -89.222222, "not_stated", None)
    assert r["animals_as_written"] == [{"label": "Species/Types", "kind": "Swine", "count": None}]
    assert (r["status_as_written"], r["norm"]) == (None, {"family": "swine", "status": "not_stated",
                                                           "class_as_listed": None})
    assert r["permits"] == [] and r["dates_as_written"] == {} and r["record_url"] is None
    assert r["link_ids"] == {"il_bow_id": "W9900000001"}
    assert r["source_updated"] is None and r["read_at"] == AT


def test_no_record_gives_a_status():
    assert {r["norm"]["status"] for r in il()[0].values()} == {"not_stated"}
    assert all(r["status_as_written"] is None for r in il()[0].values())


def test_the_registry_file_does_not_claim_a_list_of_current_operations():
    reg = yaml.safe_load((ROOT / "data" / "sources" / "il-iepa-afo.yaml").read_text())
    assert reg["id"] == IL.SOURCE_ID and reg["states"] == ["IL"]
    assert "lists_only_current" not in reg
    assert reg["listed_as"] == "animal feeding operation"
    assert reg["url"] == IL.LAYER


# ------------------------------------------------------------------ kinds of animal

@pytest.mark.parametrize("key,kind,family", [
    ("W9900000001", "Swine", "swine"),                    # the layer writes "Swine " with a trailing blank
    ("W9900000002", "Dairy", "cattle"),
    ("W9900000003", "Cattle", "cattle"),
    ("W9900000004", "Turkeys", "poultry"),
    ("W9900000005", "Layer (Dry System)", "poultry"),
    ("W9900000006", "Chickens (Dry System)", "poultry")])
def test_each_kind_of_animal_is_kept_as_written_with_its_family(key, kind, family):
    r = il()[0][key]
    assert r["animals_as_written"] == [{"label": "Species/Types", "kind": kind, "count": None}]
    assert r["norm"]["family"] == family


def test_the_family_table_is_written_out_here():
    assert IL.FAMILY_OF == {"Swine": "swine", "Dairy": "cattle", "Cattle": "cattle", "Turkeys": "poultry",
                            "Layer (Dry System)": "poultry", "Chickens (Dry System)": "poultry"}


@pytest.mark.parametrize("word", ["Horses", "swine", "Beef", "Swine/Dairy"])
def test_an_unknown_kind_of_animal_fails_the_read(word):
    with pytest.raises(base.UnknownWord):
        il(with_row(asked(ROWS), 3, Species_Types=word))


def test_an_unknown_kind_on_a_row_set_aside_still_fails_the_read():
    with pytest.raises(base.UnknownWord):
        il(with_row(asked(ROWS), 10, Species_Types="Goats"))


def test_a_blank_kind_is_no_animal_entry_and_family_not_stated():
    r = il(with_row(asked(ROWS), 3, Species_Types="  "))[0]["W9900000003"]
    assert r["animals_as_written"] == [] and r["norm"]["family"] == "not_stated"


# ------------------------------------------------------------------ repeated identifiers

def test_two_rows_of_one_id_that_agree_are_one_operation():
    recs = il()[0]
    assert recs["W9900000007"]["county_as_written"] == "Sampleton"


def test_three_rows_of_one_id_that_agree_are_one_operation():
    recs = il()[0]
    assert recs["W9900000009"]["animals_as_written"][0]["kind"] == "Dairy"


def test_rows_of_one_id_whose_points_differ_are_not_published():
    recs, dropped, _, withheld = il()
    assert "W9900000008" not in recs and withheld == ["W9900000008"]
    assert dropped["rows of one id that disagree"] == 2


def test_rows_of_one_id_that_differ_only_in_the_watershed_code_are_one_operation():
    rows = with_row(copy.deepcopy(ROWS), 8, HUC12="999900000099")      # every column, HUC12 included
    recs, _, notes, withheld = il(rows)
    assert "W9900000007" in recs and withheld == ["W9900000008"]
    assert "HUC12" not in IL.COLUMNS and not any("999900000099" in s for s in strings(list(recs.values())))


@pytest.mark.parametrize("change", [{"County": "Sample"}, {"Species_Types": "Dairy"}, {"Latitude": 40.6},
                                    {"Longitude": -90.4}])
def test_rows_of_one_id_that_differ_in_any_field_used_are_withheld(change):
    recs, dropped, _, withheld = il(with_row(asked(ROWS), 8, **change))
    assert "W9900000007" not in recs and withheld == ["W9900000007", "W9900000008"]
    assert dropped == {"rows of one id that disagree": 4}


def test_records_and_ids_are_the_same_in_any_row_order():
    a = il()
    b = il(list(reversed(asked(ROWS))))
    assert a == b


@pytest.mark.parametrize("key", ["owner@example.org", "555-555-0101", "9900000001", "W990000000", "W99000000011",
                                 "w9900000001", "W9900000001 X"])
def test_a_key_outside_its_pattern_is_not_published(key):
    recs, dropped, _, withheld = il(with_row(asked(ROWS), 3, BOWID=key))
    assert "W9900000003" not in recs and key.strip() not in recs
    assert dropped == {"rows of one id that disagree": 2, "key outside its pattern": 1}


def test_a_key_with_a_trailing_blank_is_the_same_key():
    recs = il(with_row(asked(ROWS), 3, BOWID="W9900000003 "))[0]
    assert recs["W9900000003"]["source_key"] == "W9900000003"


# ------------------------------------------------------------------ counties, points, contact text

@pytest.mark.parametrize("word", ["Unknown", "UNKNOWN", "N/A", "TBD", "Not Available", "None"])
def test_a_placeholder_county_is_no_county_and_is_counted(word):
    recs, _, notes, _ = il(with_row(asked(ROWS), 3, County=word))
    assert recs["W9900000003"]["county_as_written"] is None
    assert notes["counties left out (placeholder)"] == 2          # this row and the fixture's own "Unknown"


def test_the_fixtures_placeholder_county_is_left_out_and_the_rest_kept():
    r = il()[0]["W9900000011"]
    assert r["county_as_written"] is None and r["lat"] == 39.5 and r["animals_as_written"][0]["kind"] == "Swine"


def test_a_point_outside_the_state_box_is_kept_and_marked():
    r = il()[0]["W9900000010"]
    assert (r["lat"], r["lon"], r["point_outside_box"], r["point_basis"]) == (43.2, -89.5, True, "not_stated")


def test_a_row_with_no_point_is_listed_with_no_point():
    recs, _, notes, _ = il(with_row(asked(ROWS), 3, Latitude=None))
    r = recs["W9900000003"]
    assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
    assert notes["operations without a point"] == 1


def test_a_pair_that_is_no_coordinate_is_not_mapped_and_counted():
    recs, _, notes, _ = il(with_row(asked(ROWS), 3, Latitude=-91.5, Longitude=40.1))
    r = recs["W9900000003"]
    assert (r["lat"], r["point_basis"], r["point_not_a_coordinate"]) == (None, "none", True)
    assert notes["points that are not coordinates"] == 1


def test_a_county_that_reads_as_a_telephone_number_is_left_blank():
    r = il()[0]["W9900000012"]
    assert r["county_as_written"] is None and r["lat"] == 39.6
    for recs in (il()[0],):
        for s in strings(list(recs.values())):
            assert not PHONE.search(s) and not EMAIL.search(s)


# ------------------------------------------------------------------ columns

@pytest.mark.parametrize("col", ["BOWID", "County", "Species_Types", "Latitude", "Longitude"])
def test_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        il([{k: v for k, v in a.items() if k != col} for a in asked(ROWS)])
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("Latitude", "40.1"), ("BOWID", 9900000003), ("County", 12),
                                       ("Species_Types", 1)])
def test_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        il(with_row(asked(ROWS), 3, **{col: value}))
    assert e.value.kind == "columns"


# ------------------------------------------------------------------ a whole run through the base

def test_a_run_reads_the_count_then_one_page_of_the_named_columns(tmp_path):
    web = Layer(ROWS)
    e = run(web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (16, 16, 11)
    assert e["last_run"]["requests"] == 2 and e["withheld_keys"] == ["W9900000008"]
    page = [u for u in web.calls if "resultOffset" in u]
    assert len(page) == 1
    assert set(parse_qs(urlsplit(page[0]).query)["outFields"][0].split(",")) == {
        "OBJECTID", "BOWID", "County", "Species_Types", "Latitude", "Longitude"}
    saved = json.loads((tmp_path / "il-iepa-afo.json").read_text())
    assert saved["count"] == 11 and saved["stated_count"] == 16
    line = base.log_line(e)
    assert "rows read 16 of 16 stated" in line and "W9900000008" in line
    assert "Example" not in line and "Sample" not in line


def test_a_server_that_returns_columns_not_asked_for_fails_the_read(tmp_path):
    e = run(Layer(ROWS, ignore_fields=True), tmp_path)
    assert e["failure"]["kind"] == "columns" and e["last_good"] is None
    assert not (tmp_path / "il-iepa-afo.json").exists()


def test_a_count_that_differs_from_the_rows_fails_the_read(tmp_path):
    e = run(Layer(ROWS, count_add=-1), tmp_path)
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"] is None


def test_a_page_cut_short_fails_the_read(tmp_path):
    e = run(Layer(ROWS, cut=1), tmp_path)
    assert e["failure"]["kind"] == "page_short" and e["last_good"] is None


def test_a_failed_read_keeps_the_last_good(tmp_path):
    assert run(Layer(ROWS), tmp_path)["failure"] is None
    e = run(Layer(ROWS, cut=1), tmp_path, at="2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"]["count"] == 11


def test_the_layer_fixture_has_the_columns_the_reader_uses_with_their_types():
    declared = {f["name"]: f["type"] for f in LAYER["fields"]}
    for name, (kind, _n) in IL.COLUMNS.items():
        assert declared[name] in base.ESRI[kind]
    assert {f["name"]: f["alias"] for f in LAYER["fields"]}["Species_Types"] == "Species/Types"
