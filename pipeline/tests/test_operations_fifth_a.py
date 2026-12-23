"""Readers of two lists without points: Pennsylvania DEP's report of concentrated animal feeding operations (a CSV
export of a report, with the department's own points from its facility layer) and Wisconsin DNR's search of its
concentrated animal feeding operation permits (a JSON search service answered by HTML tables), on invented rows in
each list's own columns and value forms (fixtures/operations/pa-cafo.csv, pa-wpcf-rows.json, pa-wpcf-layer.json,
agency-counties/pa-counties.json, wi-cafo-rows.json). Every name, place and number in them is invented. Expected
mappings are written out here, never read from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_fifth_a.py -q
"""
from __future__ import annotations

import copy
import html
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from export import operations as export_ops
from operations import agency_points as AP, base, counties as CO, schema, pa_dep_cafo as PA, wi_dnr_cafo as WI
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-22T07:41:00Z"
LATER = "2026-12-29T07:41:00Z"
PA_CSV = (FIX / "pa-cafo.csv").read_bytes()
PA_LAYER = json.loads((FIX / "pa-wpcf-layer.json").read_text())
PA_POINTS = json.loads((FIX / "pa-wpcf-rows.json").read_text())
WI_ROWS = json.loads((FIX / "wi-cafo-rows.json").read_text())


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.setattr(CO, "COUNTY_DIR", FIX / "agency-counties")     # invented squares, never the real files


def response(url: str, body: bytes, status: int = 200, kind: str = "text/csv") -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": kind})
    return r


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def registry(sid: str) -> dict:
    return yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())


# ------------------------------------------------------------------ Pennsylvania

class DepLayer:
    """The department's facility layer: its description, the count and offset pages of the fixture rows for the ids
    and kind a where names, with only the columns asked for and the geometry only when asked for. rows, layer and the
    keyword arguments change the answer for a fault."""

    def __init__(self, rows=None, layer=None, sr=4326, count_offset=0, extra_field=None):
        self.rows = PA_POINTS if rows is None else rows
        self.layer = PA_LAYER if layer is None else layer
        self.sr, self.count_offset, self.extra_field, self.wheres = sr, count_offset, extra_field, []

    def matching(self, where: str) -> list:
        m = re.fullmatch(r"PRIMARY_FACILITY_KIND = '([A-Z ]+)' AND PRIMARY_FACILITY_ID IN \(([\d,]+)\)", where)
        assert m, where
        ids = {float(i) for i in m.group(2).split(",")}
        return sorted((f for f in self.rows if f["attributes"]["PRIMARY_FACILITY_KIND"] == m.group(1)
                       and f["attributes"]["PRIMARY_FACILITY_ID"] in ids), key=lambda f: f["attributes"]["OBJECTID"])

    def __call__(self, url, **kw):
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer).encode(), kind="application/json")
        self.wheres.append(q["where"])
        feats = self.matching(q["where"])
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(feats) + self.count_offset}).encode(), kind="application/json")
        assert q["orderByFields"] == "OBJECTID ASC" and q["outSR"] == "4326" and q["returnGeometry"] == "true"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = q["outFields"].split(",") + ([self.extra_field] if self.extra_field else [])
        fields = {f["name"]: f for f in self.layer["fields"]}
        page = []
        for f in feats[off:off + n]:
            feat = {"attributes": {k: f["attributes"][k] for k in want}}
            if f["geometry"] is not None:
                feat["geometry"] = f["geometry"]
            page.append(feat)
        body = {"fields": [fields[k] for k in want], "spatialReference": {"wkid": self.sr}, "features": page}
        return response(url, json.dumps(body).encode(), kind="application/json")


class Report:
    """The report server (a GET of REPORT answers the CSV export) and the department's facility layer (DepLayer)."""

    def __init__(self, body: bytes = PA_CSV, status: int = 200, layer=None):
        self.body, self.status, self.calls = body, status, []
        self.layer = layer or DepLayer()

    def __call__(self, url, **kw):
        self.calls.append((url, "data" in kw or "json" in kw))
        if url.startswith(PA.POINT_LAYER):
            return self.layer(url, **kw)
        assert url == PA.REPORT
        return response(url, self.body, self.status)


def pa_rows(body: bytes = PA_CSV) -> list[dict]:
    return PA.table(body)


def pa(body: bytes = PA_CSV):
    recs, dropped, notes, withheld = PA.build(pa_rows(body), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def csv_with(change) -> bytes:
    """The fixture with its rows changed by change(list of rows as lists of cells)."""
    import csv
    import io
    text = PA_CSV.decode("utf-8-sig")
    rows = [r for r in csv.reader(io.StringIO(text, newline=""), strict=True) if r]
    rows = change(rows)
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\r\n").writerows(rows)
    return ("﻿" + buf.getvalue() + "\r\n").encode()


COL = {c: i for i, c in enumerate(PA.COLUMNS)}


def test_pennsylvania_reads_one_get_of_the_whole_file(tmp_path):
    web = Report()
    e = run(PA, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    # the report first, then the layer's description, one list of ids' count and its rows: GETs only
    assert [u for u, _post in web.calls] == [PA.REPORT, f"{PA.POINT_LAYER}?f=json", *[web.calls[i][0] for i in (2, 3)]]
    assert not any(post for _u, post in web.calls)
    assert all(u.startswith(f"{PA.POINT_LAYER}/query?") for u, _ in web.calls[2:])
    # the report server's URL access over plain http, the address the department's CAFO page links; no redirect
    assert PA.REPORT == ("http://cedatareporting.pa.gov/ReportServer?/Public/DEP/CW/SSRS/WMS_CAFO_Details_Ext"
                         "&rs:Command=Render&rs:Format=CSV")
    r = e["last_run"]
    assert (r["rows_read"], r["stated_count"], r["count"], r["requests"]) == (17, 17, 7, 4)
    assert r["dropped"] == {"rows of one id that disagree": 2}
    assert e["withheld_keys"] == ["900107"]
    line = base.log_line(e)
    assert "rows read 17 of 17 stated" in line and "EXAMPLE" not in line and "Example" not in line


def test_pennsylvania_records_by_field():
    recs, dropped, notes, withheld = pa()
    assert sorted(recs) == ["900101", "900102", "900103", "900104", "900105", "900106", "900108"]
    r = recs["900101"]
    assert r["operation_id"] == "pa-dep-cafo:900101" and r["state"] == "PA"
    assert r["name_as_written"] == "EXAMPLE RIDGE FARM CAFO"
    assert (r["address_as_written"], r["address_basis"]) == ("100 EXAMPLE RD", "location")
    assert (r["town_as_written"], r["county_as_written"]) == ("Example Twp", "Sample")
    assert r["animals_as_written"] == [{"label": "Animal types", "kind": "Beef - Calf (0-8 mos)", "count": None},
                                       {"label": "Animal types", "kind": "Beef - Finishing (8-24 mos)", "count": None}]
    assert r["animal_units_as_written"] == "819.75"
    assert r["type_as_written"] == "PAG-12 Concentrated Animal Feed Operations" and "types_as_written" not in r
    assert r["permits"] == [{"number": "PAG129901", "kind_as_written": "PAG-12 CAFO Permit",
                             "dates_as_written": {"Latest permit issue date": "2026-07-21"}}]
    assert r["dates_as_written"] == {"Latest permit issue date": "2026-07-21"}
    assert r["link_ids"] == {"pa_primary_facility_id": "900101", "npdes_permit": "PAG129901"}
    assert r["record_url"] is None
    assert r["norm"] == {"family": "cattle", "status": "not_stated", "class_as_listed": None}
    i = recs["900102"]
    assert i["permits"][0]["kind_as_written"] == "CAFO Individual Permit"
    assert i["link_ids"]["npdes_permit"] == "PA0299902"
    assert [a["kind"] for a in i["animals_as_written"]] == ["Swine - Boar", "Swine - Grow finish"]
    assert i["norm"]["family"] == "swine"


def test_pennsylvania_gives_no_status_and_not_issued_is_the_issue_date_columns_value():
    """The report has no status column: no record or permit carries a status as written, every record's status is
    not stated; NOT ISSUED, written in the latest permit issue date column, is that column's value, kept as written
    under the column's own label."""
    recs, _, notes, _ = pa()
    assert {k: (r["status_as_written"], r["norm"]["status"]) for k, r in recs.items()} == {
        k: (None, "not_stated") for k in ("900101", "900102", "900103", "900104", "900105", "900106", "900108")}
    assert not any("status_as_written" in p for r in recs.values() for p in r["permits"])
    n = recs["900104"]
    assert n["dates_as_written"] == {"Latest permit issue date": "NOT ISSUED"}
    assert n["permits"] == [{"number": "PAG129904", "kind_as_written": "PAG-12 CAFO Permit",
                             "dates_as_written": {"Latest permit issue date": "NOT ISSUED"}}]
    assert n["type_as_written"] is None
    assert notes["operations whose permit is not issued"] == 1
    assert PA.NOT_ISSUED == "NOT ISSUED" and not hasattr(PA, "STATUS")
    reg = registry(PA.SOURCE_ID)
    assert reg["gives_no_status"] is True and reg["gives_no_status_basis"]["status_column"] == "none"
    assert "lists_only_current" not in reg
    assert export_ops.no_status_kind(reg, PA.SOURCE_ID) == "no_status"


@pytest.mark.parametrize("word", ["ISSUED", "Not Issued", "PENDING", "2026-07-21", "7/21/2026"])
def test_pennsylvania_another_word_or_date_form_in_the_issue_date_stops_the_build(word):
    body = csv_with(lambda rows: rows + [rows[1][:COL["LATEST_PERMIT_ISSUE_DATE"]] + [word]
                                         + rows[1][COL["LATEST_PERMIT_ISSUE_DATE"] + 1:]])
    with pytest.raises(base.UnknownWord):
        pa(body)


def test_pennsylvania_two_permit_types_are_both_kept_and_rows_fold_to_one_operation():
    recs, _, notes, _ = pa()
    r = recs["900103"]
    assert r["type_as_written"] is None
    assert r["types_as_written"] == ["Manure Storage and Wastewater Impoundments",
                                     "PAG-12 Concentrated Animal Feed Operations"]
    assert [a["kind"] for a in r["animals_as_written"]] == ["Dairy - Holstein/Brown Swiss - Cow",
                                                             "Dairy - Holstein/Brown Swiss - Heifer (1-2 yr)"]
    assert len(r["permits"]) == 1
    assert notes["operations with two permit types"] == 1


def test_pennsylvania_the_kind_leaves_out_the_standard_weight():
    recs, _, notes, _ = pa()
    assert [a["kind"] for a in recs["900105"]["animals_as_written"]] == ["Beef - Bull", "Goats, meat - Doe", "Other"]
    assert recs["900105"]["norm"]["family"] == "mixed"
    assert [a["kind"] for a in recs["900104"]["animals_as_written"]] == ["Poultry - Chickens - Layer (18-90 wks)"]
    # the weight range as written reads as a telephone number to the shared check: never in a record, never blanked
    assert schema.reads_as_contact("Beef - Finishing (8-24 mos) - 950 lbs (500-1400)")
    assert base.CONTACT_NOTE not in notes
    for r in recs.values():
        assert not any("lbs" in s or "1400" in s for s in strings(r))
    assert PA.kind_of("Swine - Boar - 450 lbs ") == "Swine - Boar"
    assert PA.kind_of("Other") == "Other"
    assert PA.kind_of("Poultry - Duck, layer  - 4.5 lbs") == "Poultry - Duck, layer"


def test_pennsylvania_family_by_first_part_written_out():
    expected = {"Swine": "swine", "Dairy": "cattle", "Beef": "cattle", "Poultry": "poultry",
                "Light Horses & Mules": "other", "Draft Horses": "other", "Ponies & Donkeys": "other",
                "Miniature Horses & Miniature Donkeys": "other", "Goats, meat": "other", "Goats, dairy": "other",
                "Sheep, larger breed": "other", "Sheep, medium breed": "other", "Sheep, smaller breed": "other",
                "Deer": "other", "Other": "other"}
    for part, fam in expected.items():
        kind = part if part == "Other" else f"{part} - Example - 100 lbs"
        body = csv_with(lambda rows: [rows[0], rows[1][:COL["ANIMAL_TYPES"]] + [kind]])
        r = pa(body)[0]["900101"]
        assert r["norm"]["family"] == fam, part


def test_pennsylvania_an_unknown_animal_group_stops_the_build():
    body = csv_with(lambda rows: rows + [rows[1][:COL["ANIMAL_TYPES"]] + ["Alpacas - Adult - 150 lbs"]])
    with pytest.raises(base.UnknownWord):
        pa(body)


def test_pennsylvania_mail_only_and_placeholder_addresses_are_no_address():
    recs, _, _, _ = pa()
    assert (recs["900106"]["address_as_written"], recs["900106"]["address_basis"]) == (None, None)
    assert recs["900106"]["town_as_written"] == "Example Twp"
    assert (recs["900108"]["address_as_written"], recs["900108"]["address_basis"]) == (None, None)
    assert recs["900104"]["town_as_written"] is None             # a municipality cell of one blank


def test_pennsylvania_rows_of_one_id_that_disagree_are_withheld_and_a_repeat_is_one():
    recs, dropped, notes, withheld = pa()
    assert "900107" not in recs and withheld == ["900107"]
    assert dropped == {"rows of one id that disagree": 2}
    assert notes["rows repeated word for word"] == 1
    assert len(recs["900108"]["animals_as_written"]) == 1


def test_pennsylvania_the_permittee_and_contact_values_never_reach_a_record():
    recs, _, notes, _ = pa()
    for r in recs.values():
        for s in strings(r):
            assert "Example Owner" not in s and "example.org" not in s and "555-0101" not in s
            assert "900001" != s and "17000" not in s and "SCRO" != s and "100.5" != s
    body = csv_with(lambda rows: [rows[0]] + [r[:1] + ["EXAMPLE FARM 555-555-0102"] + r[2:] if r[0] == "900102" else r
                                              for r in rows[1:]])
    recs, _, notes, _ = pa(body)
    assert recs["900102"]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 2


def test_pennsylvania_federal_numbers_in_link_ids_and_another_form_counted():
    recs, _, notes, _ = pa()
    assert {k: r["link_ids"].get("npdes_permit") for k, r in recs.items()} == {
        "900101": "PAG129901", "900102": "PA0299902", "900103": "PAG129903", "900104": "PAG129904",
        "900105": "PAG129905", "900106": "PAG129906", "900108": "PA0299908"}
    assert notes["operations with a federal permit number"] == 7
    body = csv_with(lambda rows: [rows[0]] + [r[:2] + ["WQM-0101"] + r[3:] if r[0] == "900105" else r
                                              for r in rows[1:]])
    recs, _, notes, _ = pa(body)
    assert "npdes_permit" not in recs["900105"]["link_ids"] and recs["900105"]["permits"][0]["number"] == "WQM-0101"
    assert notes["permit numbers not in the federal form"] == 1


def test_pennsylvania_the_report_gives_no_point_of_its_own():
    recs, _, notes, _ = pa()
    for r in recs.values():
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
    assert notes["operations without a point"] == 7


def pa_read(tmp_path, layer=None):
    """A whole read through run_source; (the saved records by id, the run's index entry)."""
    e = run(PA, Report(layer=layer), tmp_path)
    if e["failure"] is not None:
        return None, e
    doc = json.loads((tmp_path / f"{PA.SOURCE_ID}.json").read_text())
    return {r["source_key"]: r for r in doc["operations"]}, e


def test_pennsylvania_takes_the_departments_point_by_the_sub_facility_order(tmp_path):
    recs, e = pa_read(tmp_path)
    got = {k: (r["lat"], r["lon"], r["point_basis"], r["point_words"]) for k, r in recs.items()}
    assert got == {
        "900101": (40.5, -76.5, "not_stated", "PRODUCTION SERVICE UNIT"),   # before a storage unit of a lower id
        "900102": (40.3, -76.3, "not_stated", "STORAGE UNIT"),     # the lowest storage unit with a point (205)
        "900103": (40.5, -75.5, "not_stated", "DISCHARGE POINT"),  # the one type it has, in its own county
        "900104": (None, None, "none", None),                      # a row of another kind only
        "900105": (None, None, "none", None),                      # the chosen point lies in another county
        "900106": (None, None, "none", None),                      # zero is no coordinate
        "900108": (None, None, "none", None),                      # two rows of the chosen sub-facility disagree
    }
    for r in recs.values():
        assert r.get("point_method_as_written") is None and "point_outside_box" not in r
    notes = e["last_run"]["notes"]
    assert {k: notes[k] for k in notes if k.startswith(("points kept", "ids ", "agency's point", "operations without"))
            or k == AP.NOT_A_COORDINATE} == {
        AP.KEPT: 3, AP.NO_ROW: 1, AP.SEVERAL_ROWS: 1, AP.NOT_A_COORDINATE: 1, AP.PREFIX + CO.OUTSIDE_COUNTY: 1,
        "points kept at the department's production service unit": 1,
        "points kept at the department's storage unit": 1,
        "points kept at the department's discharge point": 1,
        "operations without a point": 4}


def test_pennsylvania_the_sub_facility_order_is_written_out():
    assert PA.SUB_TYPES == ("PRODUCTION SERVICE UNIT", "STORAGE UNIT", "TREATMENT PLANT", "MANURE MANAGEMENT",
                            "AGRICULTURAL ACTIVITIES", "PUMP STATION", "INTERNAL MONITORING POINT", "LAND DISCHARGE",
                            "DISCHARGE POINT", "GROUNDWATER MONITORING POINT")
    # each type before every later one, whatever the sub-facility ids and the rows' order
    for i, first in enumerate(PA.SUB_TYPES):
        for later in PA.SUB_TYPES[i + 1:]:
            rows = [{"OBJECTID": 1, "PRIMARY_FACILITY_ID": 900101.0, "SUB_FACILITY_ID": 9.0,
                     "SUB_FACILITY_TYPE": later, "_x": -76.1, "_y": 40.1},
                    {"OBJECTID": 2, "PRIMARY_FACILITY_ID": 900101.0, "SUB_FACILITY_ID": 99.0,
                     "SUB_FACILITY_TYPE": first, "_x": -76.2, "_y": 40.2}]
            for order in (rows, rows[::-1]):
                assert [(c["words"], c["lat"]) for c in PA.chosen(order)] == [(first, 40.2)]


def test_pennsylvania_a_sub_facility_type_outside_the_table_stops_the_read(tmp_path):
    assert run(PA, Report(), tmp_path)["failure"] is None
    rows = copy.deepcopy(PA_POINTS)
    rows[2]["attributes"]["SUB_FACILITY_TYPE"] = "EXAMPLE NEW TYPE"
    e = run(PA, Report(layer=DepLayer(rows)), tmp_path, LATER)
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["read_at"] == AT


@pytest.mark.parametrize("layer,kind", [
    (lambda: DepLayer(count_offset=1), "page_short"),               # fewer rows than the layer's count
    (lambda: DepLayer(sr=3857), "malformed"),                       # points not in WGS84 degrees
    (lambda: DepLayer(extra_field="CLIENT_NAME"), "columns"),       # a column not asked for
    (lambda: DepLayer(layer={**PA_LAYER, "fields": [{**f, "type": "esriFieldTypeString"}
                                                     if f["name"] == "PRIMARY_FACILITY_ID" else f
                                                     for f in PA_LAYER["fields"]]}), "columns"),
    (lambda: DepLayer(layer={**PA_LAYER, "maxRecordCount": 0}), "malformed"),
    (lambda: DepLayer(rows=[dict(f, attributes={**f["attributes"], "SUB_FACILITY_ID": 100.5})
                            if f["attributes"]["OBJECTID"] == 11 else f for f in PA_POINTS]), "malformed"),
])
def test_pennsylvania_a_fault_of_the_layer_keeps_the_last_good(tmp_path, layer, kind):
    assert run(PA, Report(), tmp_path)["failure"] is None
    e = run(PA, Report(layer=layer()), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["read_at"] == AT and e["last_good"]["count"] == 7


def test_pennsylvania_a_row_of_an_id_not_asked_for_stops_the_read(tmp_path):
    class Stray(DepLayer):
        def matching(self, where):                  # the layer's count and pages both hold the stray row
            got = super().matching(where)
            return got + [f for f in self.rows if f["attributes"]["PRIMARY_FACILITY_ID"] == 900199.0]

    e = run(PA, Report(layer=Stray()), tmp_path)
    assert e["failure"]["kind"] == "malformed"


def test_pennsylvania_the_layer_is_asked_for_the_reports_ids_and_three_fields_only(tmp_path):
    web = Report()
    assert run(PA, web, tmp_path)["failure"] is None
    asked = [parse_qs(urlsplit(u).query) for u, _ in web.calls if "/query?" in u]
    assert {a["where"][0] for a in asked} == {
        "PRIMARY_FACILITY_KIND = 'CONCENTRATED ANIMAL FEED OPERATION' AND PRIMARY_FACILITY_ID IN "
        "(900101,900102,900103,900104,900105,900106,900108)"}             # the withheld 900107 is never asked for
    rows = [a for a in asked if "returnCountOnly" not in a]
    assert [a["outFields"][0] for a in rows] == ["OBJECTID,PRIMARY_FACILITY_ID,SUB_FACILITY_ID,SUB_FACILITY_TYPE"]
    saved = (tmp_path / f"{PA.SOURCE_ID}.json").read_text()
    for word in ("Example Permittee", "Example Organization", "Example Site", "EXAMPLE LAYER FARM", "900199"):
        assert word not in saved


def test_pennsylvania_the_ids_are_asked_in_lists_that_keep_each_get_short():
    ids = [str(517384 + 7 * i) for i in range(493)]
    wheres = PA.point_wheres(ids)
    from urllib.parse import urlencode
    assert len(wheres) == 4 and all(len(urlencode({"where": w})) <= PA.POINT_WHERE_MAX for w in wheres)
    got = [int(x) for w in wheres for x in re.search(r"IN \(([\d,]+)\)", w).group(1).split(",")]
    assert got == sorted(int(i) for i in ids)
    # the longest ids the report's key allows still give a GET under 2,048 characters with every other parameter
    q = {"outFields": "OBJECTID,PRIMARY_FACILITY_ID,SUB_FACILITY_ID,SUB_FACILITY_TYPE", "returnGeometry": "true",
         "outSR": "4326", "orderByFields": "OBJECTID ASC", "resultOffset": 999999, "resultRecordCount": 10000,
         "f": "json"}
    for w in PA.point_wheres([str(999_999_999 - i) for i in range(300)]):
        assert len(urlencode({"where": w, **q})) < 2048
    with pytest.raises(base.ReadError):
        PA.point_wheres([])


def test_give_points_carries_a_rows_own_words_only_when_every_row_gives_the_same():
    rec = schema.operation("pa-dep-cafo", "900101", "PA", name_as_written="EXAMPLE FARM", county_as_written="Sample",
                           point_basis="none", read_at=AT,
                           norm={"family": "not_stated", "status": "not_stated", "class_as_listed": None})
    row = {"id": "900101", "lat": 40.5, "lon": -76.5, "county": None}
    out, tally = AP.give_points([rec], [{**row, "words": "STORAGE UNIT"}], "not_stated")
    assert out[0]["point_words"] == "STORAGE UNIT" and tally == {AP.KEPT: 1}
    out, _ = AP.give_points([rec], [row], "not_stated")                  # Kentucky's and Mississippi's rows: none
    assert out[0]["point_words"] is None and out[0]["lat"] == 40.5
    out, _ = AP.give_points([rec], [{**row, "words": "STORAGE UNIT"}, {**row, "words": "PUMP STATION"}], "not_stated")
    assert out[0]["point_words"] is None and out[0]["lat"] == 40.5


@pytest.mark.parametrize("body,kind", [
    (PA_CSV.replace(b"PRIMARY_FACILITY_ID,", b"FACILITY_ID,", 1), "columns"),
    (PA_CSV.replace(b",ANIMAL_TYPES", b"", 1), "malformed"),
    (PA_CSV.replace(b"\r\n", b"\r\n\r\n", 2), "malformed"),          # an empty line inside the file
    (PA_CSV[:-200], "malformed"),                                     # a file cut short
    (PA_CSV.replace(b",819.75,", b",about 800,"), "columns"),
    (b"\xef\xbb\xbf" + PA_CSV.split(b"\r\n")[0] + b"\r\n\r\n", "empty"),
])
def test_pennsylvania_each_fault_keeps_the_last_good(tmp_path, body, kind):
    assert run(PA, Report(), tmp_path)["failure"] is None
    e = run(PA, Report(body), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_run"]["outcome"] == "failed"
    assert e["last_good"]["count"] == 7 and e["last_good"]["read_at"] == AT


def test_pennsylvania_the_one_empty_line_at_the_end_is_no_row():
    assert len(PA.table(PA_CSV)) == 17
    assert len(PA.table(PA_CSV[:-2])) == 17                   # a file without it reads the same


@pytest.mark.parametrize("status,kind", [(500, "server_error"), (403, "refused")])
def test_pennsylvania_a_refused_answer_keeps_the_last_good(tmp_path, status, kind):
    assert run(PA, Report(), tmp_path)["failure"] is None
    e = run(PA, Report(b"Server Error", status), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["count"] == 7


def test_pennsylvania_a_read_far_below_the_last_good_is_held(tmp_path):
    assert run(PA, Report(), tmp_path)["last_good"]["count"] == 7
    body = csv_with(lambda rows: [r for r in rows if r[0] not in ("900101", "900102")])
    e = run(PA, Report(body), tmp_path, LATER)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] == 5 and e["last_good"]["count"] == 7


def test_pennsylvania_ids_and_records_are_independent_of_row_order():
    a = pa()[0]
    b = pa(csv_with(lambda rows: [rows[0]] + list(reversed(rows[1:]))))[0]
    assert a == b


# ------------------------------------------------------------------ Wisconsin

def wi_table(rows, header=WI.COLUMNS, link="/swampereporting/cafo/detail/{}") -> str:
    """A search's table in the service's own markup: a header row, one row a permit, its last cell a link."""
    head = "".join(f"<th>{html.escape(h)}</th>" for h in header)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(a[c])}</td>" for c in WI.COLUMNS[:-1])
        + f'<td><a href="{link.format(a["detail"])}" class="ui button">Detail</a></td></tr>' for a in rows)
    return f'<table class="ui table scrolling"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def wi_answer(content: str, has=True, output="Table", success=True) -> bytes:
    return json.dumps({"success": success, "message": "", "action": None, "seqno": None,
                       "data": {"hasResult": has, "content": content, "filename": None, "mimeType": "text/plain",
                                "reportOutput": output}}).encode()


REGIONS = (("WC", "West Central Region"), ("SC", "South Central Region"), ("NO", "Northern Region"),
           ("NE", "Northeast Region"), ("SE", "Southeast Region"))


def wi_region(rows, extra=None, header=WI.REGION_COLUMNS) -> bytes:
    """The count by status in the service's own markup, counted from the rows by region."""
    th = "".join(f'<th class="center aligned">{h}</th>' for h in header)
    trs = []
    for code, name in REGIONS:
        cur = sum(1 for a in rows if a["Region"] == code and a["status"] == "Current")
        exp = sum(1 for a in rows if a["Region"] == code and a["status"] == "Expired")
        tot = cur + exp + (extra or {}).get(code, 0)
        trs.append(f'<tr><td class="center aligned">{name}</td><td class="center aligned">{cur}</td>'
                   f'<td class="center aligned">{exp}</td><td class="center aligned">{tot}</td></tr>')
    table = f'<table class="ui table"><thead><tr>{th}</tr></thead><tbody>{"".join(trs)}</tbody></table>'
    return json.dumps({"success": True, "message": "", "action": None, "seqno": None, "data": table}).encode()


class Service:
    """The search service: RegionStatus answers the count by status, Search the table of the status asked for."""

    def __init__(self, rows=None, region=None, search=None):
        self.rows = WI_ROWS if rows is None else rows
        self.region, self.search, self.calls = region, search, []

    def __call__(self, url, **kw):
        body = kw.get("json")
        self.calls.append((url, copy.deepcopy(body), "data" in kw))
        if url == WI.REGION_STATUS:
            return response(url, self.region(self.rows) if self.region else wi_region(self.rows), kind="application/json")
        got = [a for a in self.rows if a["status"] == body["PermitStatus"]]
        if self.search:
            return self.search(url, body, got)
        return response(url, wi_answer(wi_table(got), has=bool(got)), kind="application/json")


def wi(rows=None):
    rows = copy.deepcopy(WI_ROWS if rows is None else rows)
    recs, dropped, notes, withheld = WI.build(rows, AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def test_wisconsin_reads_the_count_then_one_post_a_status(tmp_path):
    web = Service()
    e = run(WI, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert [u for u, _, _ in web.calls] == [WI.REGION_STATUS, WI.SEARCH, WI.SEARCH]
    assert web.calls[0][1] == {}
    blank = {"ShowAll": False, "ReportOutput": "Table", "Region": "", "County": "", "Animal": "", "PermitteeName": "",
             "FIN": "", "PermitNumber": ""}
    assert [b for _, b, _ in web.calls[1:]] == [{**blank, "PermitStatus": "Current"},
                                                {**blank, "PermitStatus": "Expired"}]
    assert not any(form for _, _, form in web.calls)
    r = e["last_run"]
    assert (r["rows_read"], r["stated_count"], r["count"], r["requests"]) == (10, 10, 7, 3)
    assert e["withheld_keys"] == ["0099106"]
    assert "Example" not in base.log_line(e)


def test_wisconsin_records_by_field():
    recs, dropped, notes, withheld = wi()
    assert sorted(recs) == ["0099101", "0099102", "0099103", "0099104", "0099105", "0099107", "0099108"]
    r = recs["0099101"]
    assert r["operation_id"] == "wi-dnr-cafo:0099101" and r["state"] == "WI"
    assert r["name_as_written"] == "Example Dairy LLC"
    assert (r["address_as_written"], r["town_as_written"], r["county_as_written"]) == (None, None, "Sample")
    assert r["animals_as_written"] == [{"label": "Animal Type", "kind": "Dairy", "count": None}]
    assert r["permits"] == [{"number": "0099101-04-0", "status_as_written": "Current"}]
    assert (r["status_as_written"], r["norm"]["status"]) == ("Current", "in_force")
    assert r["record_url"] == "https://apps.dnr.wi.gov/swampereporting/cafo/detail/190101"
    assert r["link_ids"] == {"wi_wpdes_permit": "0099101", "wi_dnr_permit_detail": "190101",
                             "npdes_permit": "WI0099101"}
    assert r["norm"]["family"] == "cattle" and r["type_as_written"] is None
    assert recs["0099104"]["name_as_written"] == "Example Heifer Farm"
    assert recs["0099104"]["animals_as_written"] == [] and recs["0099104"]["norm"]["family"] == "not_stated"
    assert recs["0099108"]["name_as_written"] == "Example Duck & Goose Farm"
    assert notes["operations with a federal permit number"] == 7


def test_wisconsin_status_and_animal_come_from_the_version_in_force():
    recs, _, notes, _ = wi()
    r = recs["0099105"]
    assert (r["status_as_written"], r["norm"]["status"]) == ("Current", "in_force")
    assert r["animals_as_written"] == [{"label": "Animal Type", "kind": "Dairy", "count": None}]
    assert r["permits"] == [{"number": "0099105-02-0", "status_as_written": "Expired"},
                            {"number": "0099105-03-0", "status_as_written": "Current"}]
    assert r["record_url"].endswith("/190115") and r["link_ids"]["wi_dnr_permit_detail"] == "190115"
    assert notes["operations with two or more permit versions"] == 1
    # the order rows arrive in never changes the version in force
    assert wi(list(reversed(WI_ROWS)))[0] == recs


def test_wisconsin_a_modification_number_breaks_a_tie_of_reissuance():
    rows = [dict(WI_ROWS[0], **{"Permit #": "0099101-04-0", "status": "Expired", "detail": "190201"}),
            dict(WI_ROWS[0], **{"Permit #": "0099101-04-1", "status": "Current", "detail": "190202"})]
    r = wi(rows)[0]["0099101"]
    assert r["norm"]["status"] == "in_force" and r["link_ids"]["wi_dnr_permit_detail"] == "190202"


def test_wisconsin_every_status_word_mapped_written_out():
    expected = {"Current": "in_force", "Expired": "not_in_force"}
    for word, status in expected.items():
        r = wi([dict(WI_ROWS[0], status=word)])[0]["0099101"]
        assert (r["status_as_written"], r["norm"]["status"]) == (word, status)
    with pytest.raises(base.UnknownWord):
        wi([dict(WI_ROWS[0], status="Pending")])


def test_wisconsin_family_by_animal_type_written_out():
    expected = {"Dairy": "cattle", "Beef": "cattle", "Veal Calves": "cattle", "Swine": "swine", "Chickens": "poultry",
                "Turkeys": "poultry", "Ducks": "poultry", "Sheep": "other", "Horses": "other"}
    for word, fam in expected.items():
        r = wi([dict(WI_ROWS[0], **{"Animal Type": word})])[0]["0099101"]
        assert r["norm"]["family"] == fam and r["animals_as_written"][0]["kind"] == word
    with pytest.raises(base.UnknownWord):
        wi([dict(WI_ROWS[0], **{"Animal Type": "Goats"})])


def test_wisconsin_rows_of_one_number_that_disagree_are_withheld():
    recs, dropped, _, withheld = wi()
    assert "0099106" not in recs and withheld == ["0099106"]
    assert dropped == {"rows of one permit number that disagree": 2}
    # two rows of the version in force that differ in anything withhold the number too
    rows = [WI_ROWS[0], dict(WI_ROWS[0], status="Expired", detail="190301"), WI_ROWS[1]]
    recs, _, _, withheld = wi(rows)
    assert sorted(recs) == ["0099102"] and withheld == ["0099101"]


def test_wisconsin_a_repeated_row_is_one_and_a_key_outside_its_pattern_is_dropped():
    recs, dropped, notes, _ = wi(WI_ROWS + [WI_ROWS[0], dict(WI_ROWS[1], **{"Permit #": "99102-02-1"})])
    assert notes["rows repeated word for word"] == 1 and len(recs) == 7
    assert dropped["key outside its pattern"] == 1


def test_wisconsin_placeholders_and_contact_values_never_reach_a_record():
    rows = [dict(a, County="Unknown") if a["detail"] == "190102" else
            dict(a, **{"Permittee Name": "Example Farm 555-555-0103"}) if a["detail"] == "190103" else
            dict(a, County="owner@example.org") if a["detail"] == "190107" else a for a in WI_ROWS]
    recs, _, notes, _ = wi(rows)
    assert recs["0099102"]["county_as_written"] is None
    assert recs["0099103"]["name_as_written"] is None and recs["0099107"]["county_as_written"] is None
    assert notes[base.CONTACT_NOTE] == 2
    for r in recs.values():
        assert not any("555-0103" in s or "example.org" in s for s in strings(r))


def test_wisconsin_the_region_never_reaches_a_record():
    recs, _, _, _ = wi()
    for r in recs.values():
        assert not any(s in ("WC", "SC", "NO", "NE", "SE") for s in strings(r))


def test_wisconsin_has_no_point_and_is_listed_not_mapped():
    recs, _, notes, _ = wi()
    for r in recs.values():
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
    assert notes["operations without a point"] == 7


def test_wisconsin_a_status_with_no_permits_and_no_table_is_no_rows(tmp_path):
    rows = [a for a in WI_ROWS if a["status"] == "Current"]

    def search(url, body, got):
        return response(url, wi_answer("" if not got else wi_table(got), has=bool(got)))
    e = run(WI, Service(rows=rows, search=search), tmp_path)
    assert e["failure"] is None and e["last_run"]["rows_read"] == 7


@pytest.mark.parametrize("change,kind", [
    (dict(region=lambda rows: wi_region(rows + [dict(WI_ROWS[0], Region="NE")])), "count_mismatch"),
    (dict(region=lambda rows: wi_region(rows, extra={"NE": 1})), "count_mismatch"),
    (dict(region=lambda rows: wi_region(rows, header=("Region", "Active", "Expired", "Total"))), "columns"),
    (dict(region=lambda rows: b"<html>Example</html>"), "not_json"),
    (dict(search=lambda url, body, got: response(url, wi_answer(wi_table(got, header=(
        "Permittee", "Permit #", "Animal Type", "County", "Region", "Actions"))))), "columns"),
    (dict(search=lambda url, body, got: response(url, wi_answer(wi_table(got, link="/other/{}")))), "malformed"),
    (dict(search=lambda url, body, got: response(url, wi_answer(wi_table(got), output="Xlsx"))), "malformed"),
    (dict(search=lambda url, body, got: response(url, wi_answer(wi_table(got), success=False))), "not_json"),
    (dict(search=lambda url, body, got: response(url, wi_answer(wi_table(got[:-1])))), "count_mismatch"),
    (dict(search=lambda url, body, got: response(url, b"Forbidden", 403)), "refused"),
])
def test_wisconsin_each_fault_keeps_the_last_good(tmp_path, change, kind):
    assert run(WI, Service(), tmp_path)["failure"] is None
    e = run(WI, Service(**change), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_run"]["outcome"] == "failed"
    assert e["last_good"]["count"] == 7 and e["last_good"]["read_at"] == AT


def test_wisconsin_a_refused_post_is_sent_once(tmp_path):
    web = Service(region=lambda rows: b"")

    def refuse(url, **kw):
        web.calls.append((url, kw.get("json"), "data" in kw))
        return response(url, b"Forbidden", 403)
    e = run(WI, refuse, tmp_path)
    assert e["failure"]["kind"] == "refused" and len(web.calls) == 1


def test_wisconsin_a_bot_check_is_recorded_and_ends_the_read(tmp_path):
    from http_fallback import BotCheck
    calls = []

    def web(url, **kw):
        calls.append(url)
        raise BotCheck("bot check at the host")
    e = run(WI, web, tmp_path)
    assert e["failure"]["kind"] == "bot_check" and calls == [WI.REGION_STATUS]


def test_wisconsin_a_read_far_below_the_last_good_is_held(tmp_path):
    assert run(WI, Service(), tmp_path)["last_good"]["count"] == 7
    rows = [a for a in WI_ROWS if a["detail"] not in ("190101", "190102")]
    e = run(WI, Service(rows=rows), tmp_path, LATER)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] == 5 and e["last_good"]["count"] == 7


# ------------------------------------------------------------------ both

@pytest.mark.parametrize("mod", [PA, WI])
def test_records_pass_the_shared_check_with_every_key(mod):
    recs = pa()[0] if mod is PA else wi()[0]
    for r in recs.values():
        check_operation(r)
        assert set(KEYS) - set(schema.OPTIONAL) <= set(r)


@pytest.mark.parametrize("mod", [PA, WI])
def test_source_files_name_the_reader_and_ask_for_epa_points(mod):
    reg = registry(mod.SOURCE_ID)
    assert reg["id"] == mod.SOURCE_ID and reg["states"] == [mod.STATE] and reg["role"] == "permits"
    assert reg["cadence"] == "weekly" and reg["enabled"] is True
    assert reg["checked"] == ("2026-12-23" if mod is PA else "2026-12-22")
    assert "does not record releases" in reg["description"] and "no map location" in reg["description"]
    assert not any(w in reg["name"] for w in ("page", "search", "Search", "API", "report", "SSRS"))
    # Wisconsin's records take EPA's point; Pennsylvania's take the department's own, one point source
    assert reg.get("points_from_epa") is (None if mod is PA else True)
    assert reg["url"] == (PA.REPORT if mod is PA else reg["url"])
    assert "lists_only_current" not in reg
    # Wisconsin's list gives a status (Current, Expired); Pennsylvania's report has no status column
    assert ("gives_no_status" in reg) is (mod is PA)
    assert export_ops.listed_as(reg, mod.SOURCE_ID) == "concentrated animal feeding operation"
    note = reg.get("note")
    assert note is None or (len(note) <= 220 and note.endswith("."))


def test_pennsylvanias_source_file_and_reader_say_nothing_of_where_they_were_measured_from():
    """The public files name the source, its measurements and their dates; never the machine a measurement was made
    from."""
    text = (ROOT / "data" / "sources" / "pa-dep-cafo.yaml").read_text() + (PA.__doc__ or "")
    for word in ("this Mac", " Mac ", "Mac's", "laptop", "this machine", "locally", "proxy helper"):
        assert word not in text, word


def test_fixtures_hold_invented_names_only():
    rows = PA.table(PA_CSV)
    for r in rows:
        assert r["FACILITY_NAME"].startswith("EXAMPLE ") and r["CLIENT_NAME"].startswith(("Example ", "owner@"))
    for r in WI_ROWS:
        assert r["Permittee Name"].startswith("Example ")
