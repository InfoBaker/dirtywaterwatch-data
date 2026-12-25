"""Three more feeding-operation readers: Indiana IDEM's confined feeding operations layer, New York DEC's CAFO layer
and Maryland MDE's animal feeding operation permits on Maryland Open Data. Fixtures (fixtures/operations/in-*, ny-*,
md-*) are invented rows in each list's own columns and value forms: every name, place, number and id is invented,
and Maryland's mailing columns hold dummy values. Expected mappings are written out here, never read from the readers'
own tables. The readers are imported directly; nothing here depends on the base's list of readers.
Run from pipeline/: python -m pytest tests/test_operations_second_b.py -q
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, schema
from operations import in_idem_cfo as IN, md_mde_afo as MD, ny_dec_cafo as NY
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources"
AT = "2026-12-22T07:41:00Z"
IN_ROWS = json.loads((FIX / "in-cfo-rows.json").read_text())
IN_LAYER = json.loads((FIX / "in-cfo-layer.json").read_text())
NY_ROWS = json.loads((FIX / "ny-cafo-rows.json").read_text())
NY_LAYER = json.loads((FIX / "ny-cafo-layer.json").read_text())
MD_BYTES = (FIX / "md-afo.csv").read_bytes()
MD_ROWS = base.csv_rows(MD_BYTES)
MD_VIEW = json.loads((FIX / "md-afo-view.json").read_text())


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


@pytest.mark.parametrize("name", base.READERS)
def test_every_reader_has_its_states_box_and_a_source_file(name):
    mod = base.load(name)
    # a national reader (EPA's permit file): every jurisdiction its records can be of
    for st in getattr(mod, "JURISDICTIONS", None) if mod.STATE == "US" else (mod.STATE,):
        assert st in schema.STATE_BOX
        w, s, e, n = schema.STATE_BOX[st]
        assert w < e and s < n
    assert (SOURCES / f"{mod.SOURCE_ID}.yaml").is_file()


def in_(rows=IN_ROWS):
    recs, dropped, notes, withheld = IN.build(copy.deepcopy(rows), AT, "2026-04-19T20:00:00Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def ny(rows=NY_ROWS):
    recs, dropped, notes, withheld = NY.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def md(rows=MD_ROWS):
    recs, dropped, notes, withheld = MD.build(copy.deepcopy(rows), AT, "2026-12-21T14:07:06Z")
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def with_row(rows, key, field, **change):
    return [dict(a, **change) if str(a[field]) == key else a for a in rows]


def without_column(rows, col):
    return [{k: v for k, v in a.items() if k != col} for a in rows]


def registry(sid):
    return yaml.safe_load((SOURCES / f"{sid}.yaml").read_text())


# ------------------------------------------------------------------ fake services

def response(url: str, body: bytes, status: int = 200, ctype: str = "application/json") -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": ctype})
    return r


class Layer:
    """An ArcGIS layer: its description, its count and offset pages of rows ordered by order."""

    def __init__(self, rows, layer, order, count=None, short_page=None):
        self.rows, self.layer, self.order = sorted(rows, key=lambda a: a[order]), layer, order
        self.count, self.short_page, self.calls = count, short_page, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer).encode())
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(self.rows) if self.count is None else self.count}).encode())
        assert q["orderByFields"] == f"{self.order} ASC"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        page = self.rows[off:off + n]
        if self.short_page is not None and off // n == self.short_page:
            page = page[:-1]
        return response(url, json.dumps({"fields": self.layer["fields"],
                                         "features": [{"attributes": a} for a in page]}).encode())


class Socrata:
    """Maryland Open Data: the view's description, the SoQL count and the CSV file."""

    def __init__(self, body=MD_BYTES, count=None, view=MD_VIEW):
        self.body, self.count, self.view, self.calls = body, count, view, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        if parts.path == "/api/views/s4e3-7tuu.json":
            return response(url, json.dumps(self.view).encode())
        if parts.path == "/resource/s4e3-7tuu.json":
            assert parse_qs(parts.query) == {"$select": ["count(*)"]}
            n = len(base.csv_rows(self.body)) if self.count is None else self.count
            return response(url, json.dumps([{"count": str(n)}]).encode())
        if parts.path == "/resource/s4e3-7tuu.csv":
            assert parse_qs(parts.query) == {"$limit": ["10000"], "$order": [":id"]}
            return response(url, self.body, ctype="text/csv")
        return response(url, b"{}", status=404)


def run(mod, get, state: Path, at=AT) -> dict:
    c = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=get, sleep=lambda s: None)
    return base.run_source(mod, c, state)


# ------------------------------------------------------------------ Indiana

def test_indiana_reads_every_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = in_()
    assert len(IN_ROWS) == 13 and len(recs) == 9
    assert dropped == {"key outside its pattern": 1, "rows of one site id that disagree": 2}
    assert withheld == ["100010"]
    assert notes == {"rows folded into another row's operation": 1, "operations without a point": 1,
                     "points outside the state's box": 1}


def test_indiana_has_no_status_column_so_every_record_is_not_stated_on_a_list_that_gives_no_status():
    from export.operation_counts import is_drawn
    from export.operations import gives_no_status, lists_only_current, no_status_kind
    recs = in_()[0]
    assert {(r["status_as_written"], r["norm"]["status"]) for r in recs.values()} == {(None, "not_stated")}
    reg = registry("in-idem-cfo")
    assert reg["gives_no_status"] is True and gives_no_status(reg) and not lists_only_current(reg)
    assert "lists_only_current" not in reg and "lists_only_current_basis" not in reg
    assert no_status_kind(reg, "in-idem-cfo") == "no_status"
    # what was read: the layer's description quoted with its address, no status column, the last edit, and IDEM's
    # separate list of issued permits with the voided approvals the layer still lists
    basis = reg["gives_no_status_basis"]
    assert basis["read"] == "2026-12-22" and basis["status_column"] == "none" and basis["last_edit"] == "2026-04-19"
    assert basis["layer_description"]["url"] == "https://gisdata.in.gov/portal/sharing/rest/content/items/" \
                                                "3ee9d7dc77374fddaf8a01adc3c56d0a?f=json"
    assert basis["layer_description"]["quote"].startswith("This dataset consists of Confined Feeding Operations") \
        and "that IDEM regulates" in basis["layer_description"]["quote"]
    issued = basis["issued_permits"]
    assert issued["page"] == "https://www.in.gov/idem/cfo/resources/pending-and-issued-cfo-permits"
    assert issued["file"].startswith("https://www.in.gov/") and issued["file"].split("?")[0].endswith(".xls")
    assert issued["listed_sites_whose_latest_project_is_an_approval_voidance"] == 68
    # every fixture operation with a point inside the state's box is drawn on this list
    drawn = [k for k, r in recs.items() if is_drawn(r, set(), set(), {"in-idem-cfo"})]
    assert sorted(drawn) == sorted(k for k, r in recs.items()
                                   if r["lat"] is not None and not r.get("point_outside_box")) and len(drawn) == 7


def test_indiana_names_that_differ_only_in_runs_of_blanks_are_one_operation():
    rows = [dict(a, alternate_ai_name="Example  Split  Farm ") if a["objectid"] == 11 else a for a in IN_ROWS]
    rows = [dict(a, alternate_ai_id="610") if a["objectid"] == 11 else a for a in rows]
    recs, dropped, notes, withheld = in_(rows)
    assert "100010" in recs and withheld == [] and "rows of one site id that disagree" not in dropped
    assert notes["rows folded into another row's operation"] == 2
    # the name published is one row's as written, the same whichever order the layer returns the rows in
    assert recs["100010"]["name_as_written"] in ("Example Split Farm", "Example  Split  Farm")
    assert in_(list(reversed(rows)))[0]["100010"] == recs["100010"]
    # a name that differs in a letter is still withheld
    rows = [dict(a, alternate_ai_name="Example Split Farms") if a["objectid"] == 11 else a for a in IN_ROWS]
    assert "100010" not in in_(rows)[0] and in_(rows)[3] == ["100010"]


def test_indiana_text_is_the_sources_own_and_the_address_is_the_physical_one():
    r = in_()[0]["100002"]
    assert r["operation_id"] == "in-idem-cfo:100002" and r["state"] == "IN"
    assert r["name_as_written"] == "Example Dairy"                  # trailing blanks trimmed, nothing else
    assert (r["address_as_written"], r["address_basis"]) == ("200 Example Road", "location")
    assert (r["town_as_written"], r["county_as_written"]) == ("Exampleburg", "Example")
    assert r["size_as_written"] == "CAFO" and r["type_as_written"] is None
    assert r["source_updated"] == "2026-04-19T20:00:00Z"


def test_indiana_the_second_address_line_zip_and_office_fields_are_not_kept():
    r = in_()[0]["100008"]
    text = json.dumps(r)
    for kept_out in ("CR 10 & CR 20 E", "47000", "30N", "05E", "Completed"):
        assert kept_out not in text
    assert "Completed" not in json.dumps(in_()[0]["100012"])


INDIANA_KINDS = [("nursery_pigs", "Nursery pigs", "swine"), ("finishers", "Finishers", "swine"),
                 ("sows", "Sows", "swine"), ("boars", "Boars", "swine"), ("beef_cattle", "Beef cattle", "cattle"),
                 ("beef_calves", "Beef calves", "cattle"), ("dairy_cattle", "Dairy cattle", "cattle"),
                 ("dairy_calves", "Dairy calves", "cattle"), ("veal_calves", "Veal calves", "cattle"),
                 ("diary_heifers", "Dairy heifers", "cattle"), ("layers", "Layers", "poultry"),
                 ("pullets", "Pullets", "poultry"), ("broilers", "Broilers", "poultry"),
                 ("poults", "Poults", "poultry"), ("turkeys", "Turkeys", "poultry"), ("ducks", "Ducks", "poultry"),
                 ("sheep", "Sheep", "other"), ("horses", "Horses", "other")]


def test_indiana_each_head_column_has_its_kind_in_words_and_idems_label():
    assert [c for c, _, _ in INDIANA_KINDS] == list(IN.HEADS)
    counts = {c: 11 + i for i, (c, _, _) in enumerate(INDIANA_KINDS)}
    r = in_(with_row(IN_ROWS, "100001", "master_ai_id", **counts))[0]["100001"]
    assert r["animals_as_written"] == [{"label": "Number of animals handled", "kind": k, "count": counts[c]}
                                       for c, k, _ in INDIANA_KINDS]
    assert r["norm"]["family"] == "mixed"


@pytest.mark.parametrize("col,kind,family", INDIANA_KINDS)
def test_indiana_one_column_alone_gives_its_own_kind_count_and_family(col, kind, family):
    alone = {c: (37 if c == col else 0) for c, _, _ in INDIANA_KINDS}
    r = in_(with_row(IN_ROWS, "100001", "master_ai_id", **alone))[0]["100001"]
    assert r["animals_as_written"] == [{"label": "Number of animals handled", "kind": kind, "count": 37}]
    assert r["norm"]["family"] == family


def test_indiana_family_rule_one_family_two_and_none():
    recs = in_()[0]
    assert recs["100001"]["norm"]["family"] == "swine"           # one kind
    assert recs["100002"]["norm"]["family"] == "cattle"          # three cattle kinds
    assert recs["100004"]["norm"]["family"] == "mixed"           # swine and cattle
    assert recs["100006"]["norm"]["family"] == "other"           # sheep and horses
    none = {c: 0 for c, _, _ in INDIANA_KINDS}
    r = in_(with_row(IN_ROWS, "100001", "master_ai_id", **none))[0]["100001"]
    assert r["animals_as_written"] == [] and r["norm"]["family"] == "not_stated"
    assert recs["100012"]["animals_as_written"] == [{"label": "Number of animals handled", "kind": "Ducks",
                                                     "count": 40000}]         # a zero column is no entry


FARM = "Farm ID #"
APPROVAL = "CFO Approval"
FARM_IDS = lambda n: [{"label": FARM, "number": n}]


def test_indiana_permits_ids_and_dates():
    recs = in_()[0]
    # IDEM's farm id under IDEM's own heading as an id of the farm, never a permit; the approval number as a permit
    # whose kind is IDEM's name for it
    assert recs["100001"]["ids_as_written"] == FARM_IDS("601")
    assert recs["100001"]["permits"] == [{"number": "9001", "kind_as_written": APPROVAL}]
    assert recs["100001"]["dates_as_written"] == {"Approval date": "2018-06-01", "Effective date": "2018-06-15"}
    assert recs["100002"]["ids_as_written"] == FARM_IDS("602")
    assert recs["100002"]["permits"] == [
        {"number": "9002", "kind_as_written": APPROVAL},
        {"number": "INA009991", "kind_as_written": "NPDES Individual Coverage",
         "dates_as_written": {"NPDES issued date": "2020-02-03"}}]
    assert recs["100002"]["link_ids"] == {"npdes_permit": "INA009991"}
    assert recs["100004"]["permits"] == [{"number": "9004", "kind_as_written": APPROVAL},
                                         {"kind_as_written": "NPDES General Construction"}]
    assert recs["100004"]["link_ids"] == {}
    # no approval number and no federal permit: the farm id alone, and no permit entry
    assert recs["100005"]["ids_as_written"] == FARM_IDS("605") and recs["100005"]["permits"] == []
    for r in recs.values():
        schema.check_operation(r)


def test_indiana_the_general_npdes_number_stays_as_it_is_beside_the_farm_id():
    r = in_()[0]["100003"]
    assert r["ids_as_written"] == FARM_IDS("603")
    assert r["permits"] == [{"number": "9003", "kind_as_written": APPROVAL},
                            {"number": "ING809991", "kind_as_written": "NPDES General Renewal",
                             "dates_as_written": {"NPDES issued date": "2021-05-06"}}]
    assert r["link_ids"] == {"npdes_permit": "ING809991"}


def test_indiana_no_permit_entry_carries_an_id_heading_and_every_numbered_one_names_its_permit():
    """The farm id is never a permit's number: no permit entry carries it or IDEM's heading for it, and every permit
    entry with a number names the permit (IDEM's approval, or the federal permit's type)."""
    for r in in_()[0].values():
        for p in r["permits"]:
            assert p.get("kind_as_written") and p["kind_as_written"] != FARM, r["source_key"]
        numbered = [p["kind_as_written"] for p in r["permits"] if "number" in p and not p["number"].startswith("IN")]
        assert set(numbered) <= {APPROVAL}
        assert all(e["label"] == FARM for e in r.get("ids_as_written", []))


def test_indiana_a_row_with_no_farm_id_keeps_what_it_has():
    r = in_(with_row(IN_ROWS, "100002", "master_ai_id", alternate_ai_id=None))[0]["100002"]
    assert "ids_as_written" not in r
    assert r["permits"] == [{"number": "9002", "kind_as_written": APPROVAL},
                            {"number": "INA009991", "kind_as_written": "NPDES Individual Coverage",
                             "dates_as_written": {"NPDES issued date": "2020-02-03"}}]
    r = in_(with_row(IN_ROWS, "100005", "master_ai_id", alternate_ai_id="  "))[0]["100005"]
    assert r["permits"] == [] and "ids_as_written" not in r       # a blank is no number
    schema.check_operation(r)


def test_indiana_the_farm_id_is_as_written_with_trailing_blanks_trimmed_and_two_equal_numbers_stay_two():
    r = in_(with_row(IN_ROWS, "100001", "master_ai_id", alternate_ai_id="425 "))[0]["100001"]
    assert r["ids_as_written"] == FARM_IDS("425")
    r = in_(with_row(IN_ROWS, "100001", "master_ai_id", alternate_ai_id="9001"))[0]["100001"]
    assert r["ids_as_written"] == FARM_IDS("9001") and r["permits"] == [{"number": "9001", "kind_as_written": APPROVAL}]
    r = in_(with_row(IN_ROWS, "100001", "master_ai_id", alternate_ai_id="0042"))[0]["100001"]
    assert r["ids_as_written"][0]["number"] == "0042"            # never read as a number


VFC = ("https://ecm.idem.in.gov/cs/idcplg?IdcService=GET_SEARCH_RESULTS&QueryText=xAIID+%3Cmatches%3E+%60{}%60+"
       "%3CAND%3E+xProgram+%3Cmatches%3E+%60Confined+Feeding%60&SortField=xDocumentDate&SortOrder=Desc&ResultCount=50")


def test_indiana_each_record_links_the_file_cabinets_search_for_its_sites_confined_feeding_documents():
    recs = in_()[0]
    assert recs and all(r["record_url"] == VFC.format(k) for k, r in recs.items())
    url = recs["100001"]["record_url"]
    parts = urlsplit(url)
    assert (parts.scheme, parts.hostname, parts.path) == ("https", "ecm.idem.in.gov", "/cs/idcplg")
    q = parse_qs(parts.query)
    assert q == {"IdcService": ["GET_SEARCH_RESULTS"],
                 "QueryText": ["xAIID <matches> `100001` <AND> xProgram <matches> `Confined Feeding`"],
                 "SortField": ["xDocumentDate"], "SortOrder": ["Desc"], "ResultCount": ["50"]}
    assert schema.web_address(url)
    # the address is made from the key alone: nothing else of the row reaches it
    other = in_(with_row(IN_ROWS, "100001", "master_ai_id", alternate_ai_name="Example Other Farm",
                         alternate_ai_id="777"))[0]["100001"]
    assert other["record_url"] == url


@pytest.mark.parametrize("key", ["12", "12345678", "0123", "1234 ", "1234&x=1", "", None, 1234])
def test_indiana_the_record_link_is_made_only_from_a_key_of_its_pattern(key):
    assert IN.record_url(key) is None
    assert IN.record_url("2290") == VFC.format("2290") and IN.record_url("128519") == VFC.format("128519")


def test_indiana_points_are_not_stated_none_without_a_pair_and_outside_the_box_kept_and_marked():
    recs = in_()[0]
    r = recs["100001"]
    assert (r["lat"], r["lon"], r["point_basis"]) == (40.101, -86.201, "not_stated") and "point_outside_box" not in r
    assert (recs["100006"]["lat"], recs["100006"]["point_basis"]) == (None, "none")
    out = recs["100007"]
    assert (out["lat"], out["lon"], out["point_outside_box"]) == (42.4, -86.5, True)
    assert recs["100006"]["size_as_written"] is None


def test_indiana_rows_of_one_id_that_agree_on_the_record_are_one_operation():
    recs, dropped, notes, _ = in_()
    assert "100008" in recs and notes["rows folded into another row's operation"] == 1


@pytest.mark.parametrize("change", [{"alternate_ai_name": "Another Farm"}, {"y_coord_standard_value": 40.5},
                                    {"broilers": 90001}, {"approval_number": "1"}, {"effective_date": 1},
                                    {"alternate_ai_id": "1"}])
def test_indiana_rows_of_one_id_that_differ_are_not_published(change):
    rows = [dict(a, **change) if a["objectid"] == 9 else a for a in IN_ROWS]
    recs, dropped, _, withheld = in_(rows)
    assert "100008" not in recs and withheld == ["100008", "100010"]
    assert dropped["rows of one site id that disagree"] == 4


@pytest.mark.parametrize("key", [12, 99999999, 1234567890])
def test_indiana_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    rows = with_row(IN_ROWS, "100001", "master_ai_id", master_ai_id=key)
    recs, dropped, notes, withheld = in_(rows)
    assert "100001" not in recs and dropped["key outside its pattern"] == 2
    assert str(key) not in json.dumps([dropped, notes, withheld])


@pytest.mark.parametrize("col", ["master_ai_id", "alternate_ai_name", "y_coord_standard_value", "farm_size_desc",
                                 "approval_date", "npdes_type", "sows", "diary_heifers", "alternate_ai_id"])
def test_indiana_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        in_(without_column(IN_ROWS, col))
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("y_coord_standard_value", "40.1"), ("sows", "300"), ("master_ai_id", "100001"),
                                       ("approval_date", "2018-06-01"), ("alternate_ai_name", 12),
                                       ("alternate_ai_id", 601)])
def test_indiana_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError):
        in_(with_row(IN_ROWS, "100001", "master_ai_id", **{col: value}))


def test_indiana_a_whole_run_reads_the_layer_by_its_object_id_in_pages_and_skips_an_unchanged_layer(tmp_path):
    layer = dict(IN_LAYER, maxRecordCount=5)
    web = Layer(IN_ROWS, layer, "objectid")
    e = run(IN, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert len(web.calls) == 1 + 1 + 3                          # the probe, the count, 13 rows in pages of 5
    assert e["last_good"]["count"] == 9 and e["last_good"]["rows_read"] == e["last_good"]["stated_count"] == 13
    assert e["last_good"]["source_updated"] == "2026-04-19T01:00:00Z"
    again = Layer(IN_ROWS, layer, "objectid")
    e2 = run(IN, again, tmp_path, "2026-12-29T07:41:00Z")
    assert e2["last_run"]["outcome"] == "unchanged" and len(again.calls) == 1


def test_indiana_a_page_cut_short_or_a_count_that_differs_fails_and_keeps_the_last_good(tmp_path):
    layer = dict(IN_LAYER, maxRecordCount=5)
    first = run(IN, Layer(IN_ROWS, layer, "objectid"), tmp_path)
    changed = dict(layer, editingInfo={"lastEditDate": 1797000000000})
    e = run(IN, Layer(IN_ROWS, changed, "objectid", short_page=1), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"] == first["last_good"]
    e = run(IN, Layer(IN_ROWS, changed, "objectid", count=12), tmp_path, "2027-01-05T07:41:00Z")
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"] == first["last_good"]


# ------------------------------------------------------------------ New York

def test_new_york_reads_every_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = ny()
    assert len(NY_ROWS) == 8 and len(recs) == 4
    assert dropped == {"key outside its pattern": 1, "rows of one permit that disagree": 2}
    assert withheld == ["NYA00E906"]
    assert notes == {"rows folded into another row's operation": 1, "points outside the state's box": 1}


def test_new_york_has_no_status_column_so_every_record_with_a_point_is_drawn_on_a_list_that_gives_no_status():
    from export.operation_counts import is_drawn
    from export.operations import gives_no_status, lists_only_current, no_status_kind
    recs = ny()[0]
    assert {(r["status_as_written"], r["norm"]["status"]) for r in recs.values()} == {(None, "not_stated")}
    reg = registry("ny-dec-cafo")
    assert "lists_only_current" not in reg and "lists_only_current_basis" not in reg
    assert not lists_only_current(reg) and gives_no_status(reg) and reg["gives_no_status"] is True
    assert no_status_kind(reg, "ny-dec-cafo") == "no_status"
    no_status = {"ny-dec-cafo"} if gives_no_status(reg) else set()
    assert not any(is_drawn(r, set(), set()) for r in recs.values())          # without the flag: listed only
    drawn = [k for k, r in recs.items() if is_drawn(r, set(), set(), no_status)]
    assert len(drawn) == 3 and sorted(drawn) == sorted(k for k, r in recs.items()
                                                       if r["lat"] is not None and not r.get("point_outside_box"))
    # DEC's sentence is a definition of the program, said so in the source file
    text = re.sub(r"\s*\n#\s*", " ", (SOURCES / "ny-dec-cafo.yaml").read_text())
    assert '"CAFOs are covered under the CAFO General Permit"' in text and "a definition of the program" in text


def test_new_york_record_holds_name_size_permit_and_point_and_nothing_it_lacks():
    r = ny()[0]["NYA00E902"]
    assert r["operation_id"] == "ny-dec-cafo:NYA00E902" and r["state"] == "NY"
    assert r["name_as_written"] == "Example Hill Farm"               # trailing blank trimmed
    assert r["size_as_written"] == "Medium" and r["norm"]["class_as_listed"] is None
    assert r["permits"] == [{"number": "NYA00E902"}] and r["link_ids"] == {"spdes_permit": "NYA00E902"}
    assert (r["lat"], r["lon"], r["point_basis"]) == (42.502, -76.502, "not_stated")
    assert r["address_as_written"] is None and r["address_basis"] is None
    assert r["town_as_written"] is None and r["county_as_written"] is None
    assert r["animals_as_written"] == [] and r["norm"]["family"] == "not_stated"
    assert r["record_url"].startswith("https://dec.ny.gov/") and r["dates_as_written"] == {}
    assert "Region Example" not in json.dumps(ny()[0]["NYA00E904"])     # DEC's region is not kept


def test_new_york_a_point_outside_the_box_is_kept_and_marked():
    r = ny()[0]["NYA00E903"]
    assert (r["lat"], r["lon"], r["point_outside_box"]) == (45.3, -74.0, True)


def test_new_york_rows_of_one_permit_that_differ_only_in_the_region_are_one_operation():
    assert "NYA00E904" in ny()[0]


@pytest.mark.parametrize("key", ["NY-0000", "nya00e901", "NYA00E9011", "owner@example.org", "315-555-0101", ""])
def test_new_york_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    rows = with_row(NY_ROWS, "NYA00E901", "SPDES_ID", SPDES_ID=key)
    recs, dropped, notes, withheld = ny(rows)
    assert "NYA00E901" not in recs and dropped["key outside its pattern"] == 2
    assert key not in json.dumps([dropped, notes, withheld]) or key == ""


@pytest.mark.parametrize("col", ["SPDES_ID", "FACILITY_NAME", "FACILITY_SIZE", "LAT", "LON", "MOREINFO"])
def test_new_york_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        ny(without_column(NY_ROWS, col))
    assert e.value.kind == "columns"


def test_new_york_a_whole_run_is_the_count_and_one_page(tmp_path):
    web = Layer(NY_ROWS, NY_LAYER, "OBJECTID")
    e = run(NY, web, tmp_path)
    assert e["failure"] is None and len(web.calls) == 2
    assert e["last_good"]["count"] == 4 and e["last_good"]["stated_count"] == 8
    bad = Layer(NY_ROWS, dict(NY_LAYER, fields=[f for f in NY_LAYER["fields"] if f["name"] != "FACILITY_SIZE"]),
                "OBJECTID")
    assert run(NY, bad, tmp_path, "2026-12-29T07:41:00Z")["failure"]["kind"] == "columns"


class Pages(Layer):
    """New York's layer read in pages of three (NY.PAGE patched): mode "short" cuts the second page by a row,
    "repeat" answers the second page's request with the first page, "count" states one row more than it holds."""

    def __init__(self, rows, layer, order, mode=None):
        super().__init__(rows, layer, order, count=len(rows) + 1 if mode == "count" else None,
                         short_page=1 if mode == "short" else None)
        self.mode = mode

    def __call__(self, url, **kw):
        if self.mode == "repeat":
            url = url.replace("resultOffset=3&", "resultOffset=0&")
        return super().__call__(url, **kw)


def test_new_york_reads_more_than_one_page_and_each_page_fault_keeps_the_last_good(tmp_path, monkeypatch):
    monkeypatch.setattr(NY, "PAGE", 3)
    web = Pages(NY_ROWS, NY_LAYER, "OBJECTID")
    good = run(NY, web, tmp_path)
    assert good["failure"] is None and good["last_good"]["rows_read"] == 8
    assert sum("resultOffset" in u for u in web.calls) == 3                     # 8 rows in pages of 3
    for i, (mode, kind) in enumerate((("short", "page_short"), ("repeat", "count_mismatch"),
                                      ("count", "page_short"))):
        e = run(NY, Pages(NY_ROWS, NY_LAYER, "OBJECTID", mode), tmp_path, f"2026-12-2{3 + i}T07:41:00Z")
        assert e["failure"]["kind"] == kind and e["last_good"] == good["last_good"], mode
    assert json.loads((tmp_path / "ny-dec-cafo.json").read_text())["count"] == good["last_good"]["count"]


def test_indiana_a_repeated_page_fails_and_keeps_the_last_good(tmp_path):
    layer = dict(IN_LAYER, maxRecordCount=5)
    first = run(IN, Layer(IN_ROWS, layer, "objectid"), tmp_path)
    changed = dict(layer, editingInfo={"lastEditDate": 1797000000000})

    class Repeat(Layer):
        def __call__(self, url, **kw):
            return super().__call__(url.replace("resultOffset=5&", "resultOffset=0&"), **kw)
    e = run(IN, Repeat(IN_ROWS, changed, "objectid"), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"] == first["last_good"]


# ------------------------------------------------------------------ Maryland

def test_maryland_reads_every_row():
    recs, dropped, notes, withheld = md()
    assert len(MD_ROWS) == 10 and len(recs) == 10 and dropped == {} and withheld == []
    assert notes == {"operations without a point": 1, "points outside the state's box": 1}


MD_STATUS = {"10001": ("Issued", "in_force"), "10002": ("Expired", "not_in_force"), "10003": ("Issued", "in_force")}


@pytest.mark.parametrize("key", sorted(MD_STATUS))
def test_maryland_every_status_word_maps_as_written_out_here(key):
    r = md()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == MD_STATUS[key]
    assert r["permits"][0]["status_as_written"] == MD_STATUS[key][0]


@pytest.mark.parametrize("word", ["Active", "issued", "Withdrawn", ""])
def test_maryland_an_unknown_status_word_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        md(with_row(MD_ROWS, "10001", "ai_id", permit_status=word))


@pytest.mark.parametrize("key", ["", "12", "A10001"])
def test_maryland_an_unknown_status_word_on_a_row_with_a_blank_or_invalid_key_stops_the_read(key):
    bad = dict(MD_ROWS[0], ai_id=key, permit_status="New status word")
    with pytest.raises(base.UnknownWord):
        md(MD_ROWS + [bad])
    assert md(MD_ROWS + [dict(bad, permit_status="Issued")])[1] == {"key outside its pattern": 1}


def test_maryland_keeps_no_street_address_or_town_the_agency_only_labels_the_column():
    recs = md()[0]
    assert all(r["address_as_written"] is None and r["address_basis"] is None and r["town_as_written"] is None
               for r in recs.values())
    assert all("Example Lane" not in json.dumps(r) and "Exampletown" not in json.dumps(r) for r in recs.values())
    text = (SOURCES / "md-mde-afo.yaml").read_text()
    assert "https://opendata.maryland.gov/api/views/s4e3-7tuu.json" in text and '"STREET ADDRESS"' in text
    assert "column description is" in text and "neither street_address nor city_state_zip" in \
        re.sub(r"\s*\n#\s*", " ", text)


def test_maryland_is_not_a_list_of_current_permits_alone():
    assert "lists_only_current" not in registry("md-mde-afo")


def test_maryland_text_address_and_dates():
    r = md()[0]["10001"]
    assert r["operation_id"] == "md-mde-afo:10001" and r["state"] == "MD"
    assert r["name_as_written"] == "Example Poultry Farm"
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, None)
    assert r["county_as_written"] == "Example"
    assert r["dates_as_written"] == {"Permit start date": "2021-03-01", "Permit end date": "2027-02-28"}
    assert md()[0]["10002"]["dates_as_written"] == {"Permit start date": "2021-03-01", "Permit end date": "2021-02-28",
                                                   "Withdrawn date": "2020-09-30"}
    assert md()[0]["10004"]["county_as_written"] is None           # the column's own blank, UNKNOWN
    assert r["source_updated"] == "2026-12-21T14:07:06Z"


def test_maryland_a_date_with_a_time_other_than_midnight_stays_as_written():
    r = md(with_row(MD_ROWS, "10001", "ai_id", effective_start_date="2021-03-01T08:30:00.000"))[0]["10001"]
    assert r["dates_as_written"]["Permit start date"] == "2021-03-01T08:30:00.000"


def test_maryland_permits_registration_npdes_and_their_blank_markers():
    recs = md()[0]
    cafo = "Concentrated Animal Feeding Operation (Renew)"
    assert recs["10001"]["permits"] == [{"number": "17-AFO-0001", "kind_as_written": cafo,
                                         "status_as_written": "Issued", "npdes_number_as_written": "MDG010001"}]
    assert recs["10001"]["link_ids"] == {"npdes_permit": "MDG010001"}
    assert recs["10004"]["permits"] == [{"number": "17-AFO-0004", "kind_as_written": cafo,
                                         "status_as_written": "Issued"}]       # N/A is the column's blank
    assert recs["10004"]["link_ids"] == {}
    # no registration number: the NPDES number stands as the permit's number, unless it is a blank marker too
    assert recs["10005"]["permits"] == [{"kind_as_written": cafo, "status_as_written": "Issued"}]
    assert recs["10006"]["permits"] == [{"kind_as_written": "Maryland Animal Feeding Operation (New)",
                                         "status_as_written": "Issued"}]
    rows = with_row(MD_ROWS, "10005", "ai_id", npdes="MDG019995")
    assert md(rows)[0]["10005"]["permits"][0]["number"] == "MDG019995"


@pytest.mark.parametrize("kind,want", [
    ("CAFO (New)", "Concentrated Animal Feeding Operation (New)"),
    ("CAFO (Renew)", "Concentrated Animal Feeding Operation (Renew)"),
    ("CAFO (Transfer)", "Concentrated Animal Feeding Operation (Transfer)"),
    ("CAFO (Modify)", "Concentrated Animal Feeding Operation (Modify)"),
    ("MAFO (New)", "Maryland Animal Feeding Operation (New)"),
    ("MAFO (Renew)", "Maryland Animal Feeding Operation (Renew)"),
    ("COC (New)", "COC (New)"),                           # not defined by the agency: as written
    ("CAFO (Example)", "CAFO (Example)"),                 # outside the table: as written, and counted
])
def test_maryland_the_permit_kind_in_the_agencys_words_where_it_defines_the_abbreviation(kind, want):
    recs, _dropped, notes, _withheld = md(with_row(MD_ROWS, "10001", "ai_id", permit_type=kind))
    assert recs["10001"]["permits"][0]["kind_as_written"] == want
    assert notes.get("permit kinds outside the table, kept as written", 0) == (kind not in MD.PERMIT_KIND)


def test_maryland_every_permit_kind_the_list_held_is_in_the_table_and_the_source_file_cites_the_page():
    assert set(MD.PERMIT_KIND) == {"CAFO (New)", "CAFO (Renew)", "CAFO (Transfer)", "CAFO (Modify)", "MAFO (New)",
                                   "MAFO (Renew)", "COC (New)"}
    text = re.sub(r"\s*\n#\s*", " ", (SOURCES / "md-mde-afo.yaml").read_text())
    assert "Pages/AFOInfo.aspx" in text and "read 2026-12-22" in text and '"COC (New)"' in text


@pytest.mark.parametrize("doc", ["", "https://mdedataviewer.mde.state.md.us/OpenDataDocuments?ID=1234567",
                                 "https://mde.maryland.gov/example"])
def test_maryland_gives_no_record_link_and_keeps_the_document_id(doc):
    r = md(with_row(MD_ROWS, "10001", "ai_id", document=doc))[0]["10001"]
    assert r["record_url"] is None
    want = {"npdes_permit": "MDG010001", **({"md_document_id": "1234567"} if "ID=" in doc else {})}
    assert r["link_ids"] == want
    assert all(x["record_url"] is None for x in md()[0].values())
    text = re.sub(r"\s*\n#\s*", " ", (SOURCES / "md-mde-afo.yaml").read_text())
    assert "The link you requested is not valid" in text and "2026-12-22" in text


@pytest.mark.parametrize("marker", ["N/A", "NA", "0", "00", "0000", "000000", "00000000", "000-000-000"])
def test_maryland_every_npdes_blank_marker_is_null(marker):
    r = md(with_row(MD_ROWS, "10001", "ai_id", npdes=marker))[0]["10001"]
    assert "npdes_number_as_written" not in r["permits"][0] and r["link_ids"] == {}


def test_maryland_points_not_stated_none_without_a_pair_and_outside_the_box_kept_and_marked():
    recs = md()[0]
    assert (recs["10001"]["lat"], recs["10001"]["lon"], recs["10001"]["point_basis"]) == (38.201, -75.601, "not_stated")
    assert (recs["10003"]["lat"], recs["10003"]["lon"], recs["10003"]["point_basis"]) == (None, None, "none")
    assert recs["10008"]["point_outside_box"] is True and recs["10008"]["lat"] == 39.9


MARYLAND_KINDS = [("chickens_not_laying_hens", "Chickens other than laying hens, dry manure", "poultry"),
                  ("laying_hens_dry_manure", "Laying hens, dry manure", "poultry"),
                  ("chickens_liquid_manure", "Chickens, liquid manure", "poultry"),
                  ("dairy_cattle", "Dairy cattle", "cattle"),
                  ("cattle_includes_heifers", "Cattle, including heifers", "cattle"),
                  ("veal", "Veal calves", "cattle"), ("sheep_and_lambs", "Sheep and lambs", "other"),
                  ("ducks_dry_manure", "Ducks, dry manure", "poultry"),
                  ("ducks_liquid_manure", "Ducks, liquid manure", "poultry"), ("horses", "Horses", "other"),
                  ("swine_55_lbs", "Swine 55 pounds or more", "swine"),
                  ("swine_55_lbs_1", "Swine under 55 pounds", "swine"), ("turkeys", "Turkeys", "poultry")]


def test_maryland_each_head_column_has_its_heading_in_words_as_label_and_kind():
    assert [c for c, _, _ in MARYLAND_KINDS] == list(MD.HEADS)
    counts = {c: str(11 + i) for i, (c, _, _) in enumerate(MARYLAND_KINDS)}
    r = md(with_row(MD_ROWS, "10001", "ai_id", **counts))[0]["10001"]
    assert r["animals_as_written"] == [{"label": k, "kind": k, "count": int(counts[c])} for c, k, _ in MARYLAND_KINDS]
    assert r["norm"]["family"] == "mixed"


@pytest.mark.parametrize("col,kind,family", MARYLAND_KINDS)
def test_maryland_one_column_alone_gives_its_own_kind_count_and_family(col, kind, family):
    alone = {c: ("37" if c == col else "") for c, _, _ in MARYLAND_KINDS}
    r = md(with_row(MD_ROWS, "10001", "ai_id", **alone))[0]["10001"]
    assert r["animals_as_written"] == [{"label": kind, "kind": kind, "count": 37}]
    assert r["norm"]["family"] == family


def test_maryland_counts_are_the_cells_numbers_and_no_animals_is_not_stated():
    recs = md()[0]
    assert recs["10009"]["animals_as_written"][-1] == {"label": "Turkeys", "kind": "Turkeys", "count": 12.5}
    assert recs["10007"]["animals_as_written"] == [] and recs["10007"]["norm"]["family"] == "not_stated"
    assert recs["10006"]["norm"]["family"] == "swine" and recs["10004"]["norm"]["family"] == "cattle"
    zero = md(with_row(MD_ROWS, "10001", "ai_id", chickens_not_laying_hens="0"))[0]["10001"]
    assert zero["animals_as_written"] == []


@pytest.mark.parametrize("col,value", [("latitude", "about 38"), ("longitude", "-75,6"), ("dairy_cattle", "450 head"),
                                       ("turkeys", "1e5")])
def test_maryland_a_number_column_with_another_kind_of_value_fails(col, value):
    with pytest.raises(base.ReadError) as e:
        md(with_row(MD_ROWS, "10001", "ai_id", **{col: value}))
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col", ["ai_id", "farm_name", "county", "permit_status", "latitude", "npdes",
                                 "registration_no", "effective_end_date", "turkeys"])
def test_maryland_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        md(without_column(MD_ROWS, col))
    assert e.value.kind == "columns"


def test_maryland_the_mailing_address_and_site_name_columns_never_reach_a_record():
    rows = [dict(a, mailing_street_address="Box 1, call 410-555-0101", mailing_city_state_zip="owner@example.org",
                 agency_interest="Example Owner Person") for a in MD_ROWS]
    recs = md(rows)[0]
    text = json.dumps(recs)
    for gone in ("Mailroute", "Mailtown", "410-555-0101", "owner@example.org", "Example Owner Person"):
        assert gone not in text
    assert all(check_operation(r) is None for r in recs.values())


@pytest.mark.parametrize("key", ["12", "12345678", "A10001", "owner@example.org", "410-555-0101", ""])
def test_maryland_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, notes, withheld = md(with_row(MD_ROWS, "10001", "ai_id", ai_id=key))
    assert "10001" not in recs and dropped == {"key outside its pattern": 1}
    assert key not in json.dumps([dropped, notes, withheld]) or key == ""


def test_maryland_rows_of_one_id_that_differ_are_not_published_and_rows_that_agree_are_one():
    same = MD_ROWS + [dict(MD_ROWS[0], mailing_street_address="Another Mail Road")]
    recs, dropped, notes, withheld = md(same)
    assert "10001" in recs and notes["rows folded into another row's operation"] == 1
    differ = MD_ROWS + [dict(MD_ROWS[0], farm_name="Example Other Farm")]
    recs, dropped, notes, withheld = md(differ)
    assert "10001" not in recs and withheld == ["10001"] and dropped == {"rows of one site id that disagree": 2}


def test_maryland_a_whole_run_is_the_probe_the_count_and_the_file_and_an_unchanged_set_reads_nothing(tmp_path):
    web = Socrata()
    e = run(MD, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and len(web.calls) == 3
    assert e["last_good"] == {"read_at": AT, "count": 10, "stated_count": 10, "rows_read": 10,
                              "source_updated": "2026-12-21T14:07:06Z"}
    again = Socrata()
    e2 = run(MD, again, tmp_path, "2026-12-29T07:41:00Z")
    assert e2["last_run"]["outcome"] == "unchanged" and len(again.calls) == 1


@pytest.mark.parametrize("stated", [9, 11])
def test_maryland_a_count_that_differs_from_the_file_fails_and_keeps_the_last_good(tmp_path, stated):
    first = run(MD, Socrata(), tmp_path)
    view = dict(MD_VIEW, rowsUpdatedAt=1797900000)
    e = run(MD, Socrata(count=stated, view=view), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"] == first["last_good"]


def test_maryland_a_file_cut_short_fails_the_read(tmp_path):
    e = run(MD, Socrata(body=MD_BYTES[:-40]), tmp_path)
    assert e["failure"]["kind"] in ("malformed", "count_mismatch") and e["last_good"] is None


@pytest.mark.parametrize("answer", [b'[{"count":"many"}]', b'[]', b'{"count":"10"}', b'[{"count":"0"}]',
                                    b'[{"count":"10001"}]'])
def test_maryland_a_count_that_is_not_a_whole_number_in_range_fails(answer):
    with pytest.raises(base.ReadError):
        MD.count_of(answer)


@pytest.mark.parametrize("value,expected", [(1797862026, "2026-12-21T14:07:06Z"), (None, None), ("1797862026", None),
                                            (True, None), (-5, None)])
def test_maryland_the_change_probe_reads_rows_updated_at(value, expected):
    assert MD.updated({"rowsUpdatedAt": value}) == expected


# ------------------------------------------------------------------ all three

READERS = {"in": (lambda x: in_(x)[0], IN_ROWS), "ny": (lambda x: ny(x)[0], NY_ROWS), "md": (lambda x: md(x)[0], MD_ROWS)}


@pytest.mark.parametrize("reader", sorted(READERS))
def test_ids_and_records_are_stable_across_two_reads_in_a_different_row_order(reader):
    build, rows = READERS[reader]
    a, b = build(rows), build(list(reversed(copy.deepcopy(rows))))
    assert list(a) == list(b) and a == b


@pytest.mark.parametrize("reader", sorted(READERS))
def test_every_record_has_every_required_key_in_order_and_passes_the_check(reader):
    build, rows = READERS[reader]
    for r in build(rows).values():
        assert [k for k in KEYS if k in r] == list(r)
        check_operation(r)


PHONES = ["3175550101", "(317)555-0101", "(317) 555-0101", "317/555/0101", "317.555.0101", "317 555 0101",
          "+1 317 555 0101", "1-317-555-0101"]


# a kept field's column, the record field it fills, and the row it is changed on
KEPT = [(in_, IN_ROWS, "100001", "master_ai_id", "alternate_ai_name", "name_as_written"),
        (ny, NY_ROWS, "NYA00E901", "SPDES_ID", "FACILITY_NAME", "name_as_written"),
        (md, MD_ROWS, "10001", "ai_id", "farm_name", "name_as_written"),
        (md, MD_ROWS, "10001", "ai_id", "county", "county_as_written")]


def blanked_and_counted(build, rows, key, field, col, rec_field, value):
    """The cell is blank in the record, counted once, the value in no record, and every other record unchanged."""
    before = build(rows)[0]
    recs, _dropped, notes, _withheld = build(with_row(rows, key, field, **{col: value}))
    assert recs[key][rec_field] is None and notes[base.CONTACT_NOTE] == 1, (col, value)
    assert value not in json.dumps(recs)
    assert {k: r for k, r in recs.items() if k != key} == {k: r for k, r in before.items() if k != key}
    assert {k: v for k, v in recs[key].items() if k != rec_field} == \
        {k: v for k, v in before[key].items() if k != rec_field}


@pytest.mark.parametrize("phone", PHONES)
def test_a_telephone_number_in_a_kept_field_is_blanked_and_counted_by_every_reader(phone):
    for build, rows, key, field, col, rec_field in KEPT[:3]:
        blanked_and_counted(build, rows, key, field, col, rec_field, f"Example Farm {phone}")


# the forms of a contact that the shared check (operations.schema.reads_as_contact) catches; through these three
# readers a kept field holding one is blanked and counted (operations.base.blank_contact_groups) before any record is
# made, so one such cell never stops a read
CONTACT_FORMS = ["Example Farm owner @ example.org", "Example Farm owner@ example . org",
                 "Example Farm owner (at) example (dot) org", "Example Farm owner(at)example.org",
                 "Example Farm owner [at] example.org", "Example Farm owner at example dot org",
                 "https://example.org/?email=owner%40example.org", "https://example.org/?e=owner%2540example.org",
                 "Example Farm 555-0101", "Example Farm 555.0101", "Example Farm 555 0101 ext. 23",
                 "Example Farm phone 555-0101 ext. 23", "Example Farm tel 5550101", "Example Farm call 5550",
                 "Example Farm fax: (555) 0101", "Example Farm cell # 55501", "Example Farm ext. 23",
                 "Example Farm parcel 1234567890",
                 "Example Farm 555  0101", "Example Farm 555   0101 ext. 23", "Example Farm (555) 0101",
                 "Example Farm (555)0101", "Example Farm owner @ example (dot) org",
                 "Example Farm owner @ example dot org", "Example Farm owner at example (dot) org"]


@pytest.mark.parametrize("form", CONTACT_FORMS)
def test_a_contact_in_any_form_in_a_kept_field_is_blanked_and_counted_by_every_reader(form):
    for build, rows, key, field, col, rec_field in KEPT:
        blanked_and_counted(build, rows, key, field, col, rec_field, form)


@pytest.mark.parametrize("name", ["Farm 1999", "Route 66 Dairy", "County Road 555 Farm", "Example Farm 1999 Road 555"])
def test_a_name_holding_a_year_or_a_road_number_is_kept_by_every_reader(name):
    for build, rows, key, field, col, rec_field in KEPT[:3]:
        recs, _dropped, notes, _withheld = build(with_row(rows, key, field, **{col: name}))
        assert recs[key][rec_field] == name and base.CONTACT_NOTE not in notes


@pytest.mark.parametrize("link", ["https://dec.ny.gov/example?email=owner%40example.org",
                                  "https://dec.ny.gov/example?contact=owner%2540example.org",
                                  "https://dec.ny.gov/example/owner@example.org"])
def test_an_e_mail_address_inside_a_record_link_is_blanked_and_counted(link):
    blanked_and_counted(ny, NY_ROWS, "NYA00E901", "SPDES_ID", "MOREINFO", "record_url", link)
    blanked_and_counted(md, MD_ROWS, "10001", "ai_id", "document", "record_url",
                        link.replace("dec.ny.gov", "mde.maryland.gov"))


def test_every_source_file_that_declares_a_current_only_list_quotes_the_agencys_sentence():
    declared = []
    for path in sorted(SOURCES.glob("*.yaml")):
        reg = yaml.safe_load(path.read_text())
        assert not (isinstance(reg, dict) and "lists_only_current" in reg and "gives_no_status" in reg), path.name
        if not isinstance(reg, dict) or "lists_only_current" not in reg:
            assert "lists_only_current_basis" not in (reg or {}), path.name
            continue
        declared.append(reg["id"])
        assert reg["lists_only_current"] is True, path.name
        basis = reg.get("lists_only_current_basis")
        assert isinstance(basis, dict) and set(basis) == {"url", "read", "quote"}, path.name
        assert basis["url"].startswith("https://") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", basis["read"]), path.name
        assert isinstance(basis["quote"], str) and len(basis["quote"].split()) >= 8, path.name
    assert declared == ["wa-wsda-dairies"]


MACHINE = re.compile(r"\bMac\b|\brunner\b|\bproxy\b|http_fallback|\bmachine\b|\blaptop\b|"
                     r"developer|\bhelper\b|connection (?:is )?reset", re.IGNORECASE)


@pytest.mark.parametrize("name,sid", [("mn_mpca_feedlots", "mn-mpca-feedlots"),
                                      ("sc_des_livestock", "sc-des-livestock"), ("ne_dwee_lwc", "ne-dwee-lwc"),
                                      ("in_idem_cfo", "in-idem-cfo"), ("md_mde_afo", "md-mde-afo"),
                                      ("ny_dec_cafo", "ny-dec-cafo")])
def test_the_readers_and_their_source_files_state_the_services_behaviour_only(name, sid):
    pipeline = Path(__file__).resolve().parents[1]
    for path in (pipeline / "operations" / f"{name}.py", SOURCES / f"{sid}.yaml"):
        text = path.read_text().replace("machine_readable", "")
        assert not MACHINE.search(text), (path.name, MACHINE.search(text).group(0))


CODE = re.compile(r"[a-z][A-Z]|_")


@pytest.mark.parametrize("reader", ["in", "md"])
def test_every_animal_entry_is_words_with_the_three_keys_only(reader):
    build, rows = READERS[reader]
    seen = 0
    for r in build(rows).values():
        for a in r["animals_as_written"]:
            seen += 1
            assert set(a) == {"label", "kind", "count"}
            for w in (a["label"], a["kind"]):
                assert isinstance(w, str) and w == w.strip() and not CODE.search(w) and w[0].isupper()
                assert w.upper() != w                                  # never the heading in capitals
            assert isinstance(a["count"], (int, float)) and not isinstance(a["count"], bool)
    assert seen >= 8


def test_every_point_basis_the_three_readers_give_is_not_stated_or_none():
    seen = {r["point_basis"] for b, rows in READERS.values() for r in b(rows).values()}
    assert seen == {"not_stated", "none"}


@pytest.mark.parametrize("sid,state,agency", [("in-idem-cfo", "IN", "Indiana Department of Environmental Management"),
                                              ("ny-dec-cafo", "NY", "New York State Department of Environmental Conservation"),
                                              ("md-mde-afo", "MD", "Maryland Department of the Environment")])
def test_each_source_file_names_its_reader_state_agency_and_status_table(sid, state, agency):
    reg = registry(sid)
    mod = {"in-idem-cfo": IN, "ny-dec-cafo": NY, "md-mde-afo": MD}[sid]
    assert reg["id"] == mod.SOURCE_ID == sid and reg["states"] == [mod.STATE] == [state]
    assert reg["attribution"] == agency and reg["role"] == "permits" and reg["event_types"] == []
    text = (SOURCES / f"{sid}.yaml").read_text()
    assert "# Status table" in text and "does not record releases" in reg["description"].replace("do not", "does not")
    assert f"pipeline/operations/{mod.__name__.rsplit('.', 1)[1]}.py" in text


def test_every_fixture_row_is_invented():
    names = [a["alternate_ai_name"] for a in IN_ROWS] + [a["FACILITY_NAME"] for a in NY_ROWS] + \
            [r["farm_name"] for r in MD_ROWS] + [r["agency_interest"] for r in MD_ROWS]
    assert all(n.startswith("Example") for n in names)
    assert {a["physical_address_municipallity"] for a in IN_ROWS} == {"Exampleburg"}
    assert all("Example" in a["physical_address_line_1"] for a in IN_ROWS)
    assert all("Example" in r["street_address"] and r["city_state_zip"] == "Exampletown, MD 21999" for r in MD_ROWS)
    assert {r["mailing_street_address"] for r in MD_ROWS} == {"PO Box 900 Mailroute Way"}
    assert {r["mailing_city_state_zip"] for r in MD_ROWS} == {"Mailtown, MD 21998"}
    assert all(re.fullmatch(r"NYA00E9\d\d|NY-0000", a["SPDES_ID"]) for a in NY_ROWS)
    assert all(str(a["master_ai_id"]).startswith("1000") or a["master_ai_id"] == 12 for a in IN_ROWS)
    assert all(r["ai_id"].startswith("1000") or r["ai_id"] == "999" for r in MD_ROWS)


# ------------------------------------------------------------------ rows compared as written, before any cell is blanked

def two_rows(build, rows, field, key, col, oid, first, second):
    """The rows with the key's first row's col set to first and a copy of it (a new object id) set to second."""
    one = next(a for a in rows if str(a[field]) == key)
    rows = [dict(a, **{col: first}) if a is one else a for a in rows]
    return build(rows + [dict(one, **({oid: 999} if oid else {}), **{col: second})])


GROUPED = {"in": (in_, IN_ROWS, "master_ai_id", "100001", "alternate_ai_name", "objectid"),
           "ny": (ny, NY_ROWS, "SPDES_ID", "NYA00E901", "FACILITY_NAME", "OBJECTID"),
           "md": (md, MD_ROWS, "ai_id", "10001", "farm_name", None)}


@pytest.mark.parametrize("reader", sorted(GROUPED))
def test_rows_of_one_key_naming_different_contacts_are_withheld_and_nothing_of_them_is_kept(reader):
    build, rows, field, key, col, oid = GROUPED[reader]
    recs, dropped, notes, withheld = two_rows(build, rows, field, key, col, oid,
                                              "Example Farm owner @ example.org", "Example Farm other @ example.org")
    assert key not in recs and key in withheld and base.CONTACT_NOTE not in notes
    assert "example.org" not in json.dumps([recs, dropped, notes, withheld])
    recs, dropped, notes, withheld = two_rows(build, rows, field, key, col, oid,
                                              "Example Farm owner @ example.org", "Example Farm owner @ example.org")
    assert recs[key]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 2 and key not in withheld


# ------------------------------------------------------------------ reader versions

def test_every_reader_of_the_second_wave_is_at_its_version():
    from operations import mn_mpca_feedlots, ne_dwee_lwc, sc_des_livestock
    # Indiana 3: names that differ only in runs of blanks are one operation, so a withheld operation is published;
    # 4: IDEM's farm id first among the permits, the approval number under its column's name; 5: the farm id an id of
    # the farm (ids_as_written), the approval's kind IDEM's "CFO Approval"
    # Nebraska 3: the program ids, their status and the animal kinds from the department's facilities service; 4: a
    # program id that is not a federal permit number an id under the service's label
    assert {m.SOURCE_ID: m.VERSION for m in (IN, MD, NY, mn_mpca_feedlots, ne_dwee_lwc, sc_des_livestock)} == {
        "in-idem-cfo": 5, "md-mde-afo": 3, "ny-dec-cafo": 2, "mn-mpca-feedlots": 3, "ne-dwee-lwc": 4,
        "sc-des-livestock": 4}


def saved(state: Path, sid: str) -> dict:
    return json.loads((state / f"{sid}.json").read_text())


def test_maryland_an_older_version_on_an_unchanged_list_date_reads_again_and_drops_the_address(tmp_path):
    run(MD, Socrata(), tmp_path)
    doc = saved(tmp_path, "md-mde-afo")
    doc["version"] = 1                                    # a read kept by the reader that kept the address
    for r in doc["operations"]:
        r.update(address_as_written="1 Example Lane", address_basis="location", town_as_written="Exampletown, MD 21999")
    (tmp_path / "md-mde-afo.json").write_text(json.dumps(doc))
    web = Socrata()                                       # the same rowsUpdatedAt
    e = run(MD, web, tmp_path, "2026-12-23T07:41:00Z")
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and len(web.calls) == 3
    text = (tmp_path / "md-mde-afo.json").read_text()
    assert "1 Example Lane" not in text and "Exampletown, MD" not in text and saved(tmp_path, "md-mde-afo")["version"] == MD.VERSION


def test_indiana_an_older_version_on_an_unchanged_layer_date_reads_again(tmp_path):
    run(IN, Layer(IN_ROWS, IN_LAYER, "objectid"), tmp_path)
    doc = saved(tmp_path, "in-idem-cfo")
    doc["version"] = 1
    (tmp_path / "in-idem-cfo.json").write_text(json.dumps(doc))
    e = run(IN, Layer(IN_ROWS, IN_LAYER, "objectid"), tmp_path, "2026-12-23T07:41:00Z")
    assert e["last_run"]["outcome"] == "accepted" and saved(tmp_path, "in-idem-cfo")["version"] == 5
    first = saved(tmp_path, "in-idem-cfo")["operations"][0]
    assert first["ids_as_written"][0]["label"] == FARM and first["permits"][0]["kind_as_written"] == APPROVAL


# ------------------------------------------------------------------ a saved read the record check now refuses

REFUSED = "Example Farm owner @ example.org"
WEB = {"in": (IN, lambda: Layer(IN_ROWS, IN_LAYER, "objectid"), "100001"),
       "md": (MD, lambda: Socrata(), "10001"),
       "ny": (NY, lambda: Layer(NY_ROWS, NY_LAYER, "OBJECTID"), "NYA00E901")}


def refuse_one(state: Path, sid: str, key: str) -> int:
    """Put REFUSED in one saved record's name, as a read kept under an older check would hold it; the count saved."""
    doc = saved(state, sid)
    next(r for r in doc["operations"] if r["source_key"] == key)["name_as_written"] = REFUSED
    (state / f"{sid}.json").write_text(json.dumps(doc))
    return doc["count"]


def everything(state: Path) -> str:
    return "".join(p.read_text() for p in state.iterdir())


@pytest.mark.parametrize("reader", sorted(WEB))
def test_a_saved_read_the_record_check_refuses_is_set_aside_and_the_source_read_whole(reader, tmp_path):
    mod, web, key = WEB[reader]
    omod, oweb, _ = WEB["md" if reader != "md" else "ny"]
    run(mod, web(), tmp_path)
    run(omod, oweb(), tmp_path)
    n = refuse_one(tmp_path, mod.SOURCE_ID, key)
    other_doc = (tmp_path / f"{omod.SOURCE_ID}.json").read_bytes()
    other_entry = json.loads((tmp_path / "index.json").read_text())[omod.SOURCE_ID]
    e = run(mod, web(), tmp_path, "2026-12-23T07:41:00Z")       # the list itself unchanged: read whole all the same
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and e["saved"] is True
    assert e["set_aside_now"] == {mod.SOURCE_ID: n} and e["last_good"]["read_at"] == "2026-12-23T07:41:00Z"
    line = base.log_line(e)
    assert f"saved read set aside (record check): {mod.SOURCE_ID} {n} operations" in line
    index = json.loads((tmp_path / "index.json").read_text())
    assert "set_aside" not in index[mod.SOURCE_ID]
    assert (tmp_path / f"{omod.SOURCE_ID}.json").read_bytes() == other_doc and index[omod.SOURCE_ID] == other_entry
    assert REFUSED not in everything(tmp_path) and "example.org" not in line


@pytest.mark.parametrize("reader", sorted(WEB))
def test_another_source_runs_while_a_refused_saved_read_waits_and_the_export_lists_nothing_of_it(reader, tmp_path):
    from export import operations as OPS
    mod, web, key = WEB[reader]
    omod, oweb, _ = WEB["md" if reader != "md" else "ny"]
    run(mod, web(), tmp_path)
    run(omod, oweb(), tmp_path)
    n = refuse_one(tmp_path, mod.SOURCE_ID, key)
    _index, out = OPS.load_state(tmp_path)
    assert out[mod.SOURCE_ID] == (None, "record_check") and out[omod.SOURCE_ID][0]
    e = run(omod, oweb(), tmp_path, "2026-12-23T07:41:00Z")
    assert e["failure"] is None and e["set_aside_now"] == {mod.SOURCE_ID: n}
    assert f"saved read set aside (record check): {mod.SOURCE_ID} {n} operations" in base.log_line(e)
    index = json.loads((tmp_path / "index.json").read_text())
    entry = index[mod.SOURCE_ID]
    assert entry["last_good"] is None and entry["held"] is None and entry["set_aside"] == {"count": n}
    assert not (tmp_path / f"{mod.SOURCE_ID}.json").exists() and REFUSED not in everything(tmp_path)
    _index, out = OPS.load_state(tmp_path)                         # not available until a new read is accepted
    assert out[mod.SOURCE_ID] == (None, "state_missing") and out[omod.SOURCE_ID][0]
    reg = {"attribution": "Example agency", "name": "Example list"}
    line = OPS.source_entry(mod.SOURCE_ID, entry, "state_missing", False, reg,
                            datetime(2026, 12, 23, 8, 0, tzinfo=UTC))
    assert line["mapped"] is False and line["mapped_reason"] == "not_available" and line["read_at"] is None
    again = run(mod, web(), tmp_path, "2026-12-24T07:41:00Z")
    assert again["last_run"]["outcome"] == "accepted" and "set_aside" not in again
    _index, out = OPS.load_state(tmp_path)
    assert out[mod.SOURCE_ID][0] and REFUSED not in everything(tmp_path)


def test_a_saved_read_refused_for_anything_but_contact_text_is_still_unreadable_state(tmp_path):
    run(IN, Layer(IN_ROWS, IN_LAYER, "objectid"), tmp_path)
    doc = saved(tmp_path, "in-idem-cfo")
    doc["operations"][0]["lat"] = None                   # a point with one half: a broken file, not an older check
    (tmp_path / "in-idem-cfo.json").write_text(json.dumps(doc))
    e = run(IN, Layer(IN_ROWS, IN_LAYER, "objectid"), tmp_path, "2026-12-23T07:41:00Z")
    assert e["failure"]["kind"] == "state_unreadable" and e["saved"] is False
