"""Readers of the Idaho Department of Environmental Quality's feedlot and dairy layers (Idaho State Department of
Agriculture data) and of the Utah Geospatial Resource Center's layer of UPDES permit sites (the coverages under the
general permit UTG080000), on invented rows in each layer's own columns and value forms (fixtures/operations/
id-feedlots-*, id-dairies-*, ut-updes-*); and the three lists exported beside EPA's permit file. Every name, address,
number and id in them is invented. Expected mappings are written out here, never read from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_id_ut.py -q
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from build.removal_inputs import ACTIVE
from export import operations as OPS
from operations import base, schema
from operations import id_isda_dairies as DL, id_isda_feedlots as FL, ut_ugrc_updes_cafo as UT
from operations.schema import operation

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures" / "operations"
SOURCES = ROOT / "data" / "sources"
AT = "2026-12-23T21:30:00Z"
FL_ROWS = json.loads((FIX / "id-feedlots-rows.json").read_text())
FL_LAYER = json.loads((FIX / "id-feedlots-layer.json").read_text())
DL_ROWS = json.loads((FIX / "id-dairies-rows.json").read_text())
DL_LAYER = json.loads((FIX / "id-dairies-layer.json").read_text())
UT_ROWS = json.loads((FIX / "ut-updes-rows.json").read_text())
UT_LAYER = json.loads((FIX / "ut-updes-layer.json").read_text())
# values of columns no reader keeps or asks for: none may reach a record
FL_LEFT = ("Contaminant", "Example.Person", "° 30'", "Example Road", "Sample Lane", "Example Hwy", "Box",
           "Sampletown", "Exampleville", "Exampleburg", "Examplecity")
DL_LEFT = ("Example Mail", "Mailtown", "83999", "09S99E", "2400000", "12.5", "3.25", "6/1/2016", "Contaminant",
           "IDEQ")
UT_LEFT = ("PERMIT HOLDER", "OFFICIAL PERSON", "PO BOX 1", "560 EXAMPLE ST", "EXAMPLETOWN", "OTHERTOWN", "84999",
           "SUPPLY", "0241", "400000", "4500000", "12 EXAMPLE RD", "P.O. BOX 9", "41.524412", "+41.6611")
NEVER_ASKED = {FL: {"FACILITY_A", "CITY", "CONTAMINANT", "Override", "RuleID", "LAT_DMS", "LONG_DMS"},
               DL: {"COMP_ADDRE", "COMP_CITY", "ZIP", "STATE", "GEOSRC", "NITRATE", "ISOTOPE", "SAMPLE_DAT", "CONTAMINANT",
                    "Override", "RuleID", "TRS", "TRSQQ", "EASTING", "NORTHING"},
               UT: {"PERMITEE", "OFFICIAL", "PHONE", "ADDRESS", "CITY", "STATE", "ZIP", "SUPP_ADDR", "SUPP_CITY",
                    "SUP_STATE", "SUP_ZIP", "STUDY", "PRIM_CODE", "NAD83UTM_X", "NAD83UTM_Y", "LOCATION", "LAT_DEG",
                    "LONG_DEG"}}


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def asked(mod, rows):
    """The rows as the reader's page loop gives them: the columns asked for, and for Utah the geometry's point."""
    out = [{k: a[k] for k in ("OBJECTID", *mod.COLUMNS)} for a in rows]
    if mod is UT:
        for a, b in zip(rows, out):
            g = a["geometry"] or {}
            b.update({UT.X: g.get("x"), UT.Y: g.get("y")})
    return out


def built(mod, rows=None, upd="2024-01-29T21:18:33Z"):
    rows = asked(mod, {FL: FL_ROWS, DL: DL_ROWS, UT: UT_ROWS}[mod]) if rows is None else rows
    recs, dropped, notes, withheld = mod.build(copy.deepcopy(rows), AT, upd)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def with_row(rows, oid, **change):
    return [dict(a, **change) if a["OBJECTID"] == oid else a for a in rows]


def registry(sid):
    return yaml.safe_load((SOURCES / f"{sid}.yaml").read_text())


def fl_key(name, county, point):
    """The feedlot key written out: the folded name, the folded county and the point as "lat lon"."""
    return "f" + hashlib.sha256("\n".join((name, county, point)).encode()).hexdigest()[:16]


def response(url: str, body: bytes, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
    return r


class Layer:
    """A layer answering its description, the count and offset pages, with only the columns asked for (and checking
    that every page is asked with the reader's WHERE); Utah's pages with each row's geometry in the reference sr, as
    the reader asks (returnGeometry, outSR 4326)."""

    def __init__(self, mod, rows=None, layer=None, sr=4326):
        self.mod, self.sr = mod, sr
        self.layer = layer or {FL: FL_LAYER, DL: DL_LAYER, UT: UT_LAYER}[mod]
        rows = {FL: FL_ROWS, DL: DL_ROWS, UT: UT_ROWS}[mod] if rows is None else rows
        self.rows = sorted(rows, key=lambda a: a["OBJECTID"])
        self.fields = {f["name"]: f for f in self.layer["fields"]}
        self.calls = []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        assert url.startswith(self.mod.LAYER)
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer).encode())
        assert q["where"] == self.mod.WHERE
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(self.rows)}).encode())
        assert q["orderByFields"] == "OBJECTID ASC"
        want = q["outFields"].split(",")
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        geometry = self.mod is UT
        assert (q["returnGeometry"], q.get("outSR")) == (("true", "4326") if geometry else ("false", None))
        feats = []
        for a in self.rows[off:off + n]:
            f = {"attributes": {k: a[k] for k in want}}
            if geometry and a["geometry"] is not None:
                f["geometry"] = a["geometry"]
            feats.append(f)
        body = {"fields": [self.fields[k] for k in want], "features": feats}
        if geometry:
            body["spatialReference"] = {"wkid": self.sr}
        return response(url, json.dumps(body).encode())


def run(mod, get, state: Path, at=AT) -> dict:
    c = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=get, sleep=lambda s: None)
    return base.run_source(mod, c, state)


# ------------------------------------------------------------------ all three

@pytest.mark.parametrize("mod", [FL, DL, UT])
def test_every_record_has_every_required_key_and_passes_the_shared_check(mod):
    for r in built(mod)[0].values():
        assert [k for k in schema.KEYS if k in r] == list(r)
        schema.check_operation(r)
        assert r["state"] == mod.STATE and r["record_url"] is None


@pytest.mark.parametrize("mod", [FL, DL, UT])
def test_a_whole_run_asks_only_the_columns_read_and_the_layers_count_and_skips_an_unchanged_layer(mod, tmp_path):
    get = Layer(mod)
    e = run(mod, get, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and len(get.calls) == 3
    assert e["last_run"]["rows_read"] == e["last_run"]["stated_count"] == len(get.rows)
    pages = [u for u in get.calls if "/query" in u and "returnCountOnly" not in u]
    asked_cols = set(parse_qs(urlsplit(pages[0]).query)["outFields"][0].split(","))
    assert asked_cols == {"OBJECTID", *mod.COLUMNS} and not asked_cols & NEVER_ASKED[mod]
    assert NEVER_ASKED[mod] <= set(Layer(mod).fields)               # each left-out column is the layer's own
    again = Layer(mod)
    assert run(mod, again, tmp_path, at="2026-12-30T21:30:00Z")["last_run"]["outcome"] == "unchanged"
    assert len(again.calls) == 1


@pytest.mark.parametrize("mod,left", [(FL, FL_LEFT), (DL, DL_LEFT), (UT, UT_LEFT)])
def test_no_value_of_a_column_not_read_reaches_a_record(mod, left, tmp_path):
    run(mod, Layer(mod), tmp_path)
    text = (tmp_path / f"{mod.SOURCE_ID}.json").read_text()
    for v in left:
        assert v not in text, v


@pytest.mark.parametrize("mod", [FL, DL, UT])
def test_records_are_stable_across_row_order_and_a_renumbered_layer(mod):
    rows = asked(mod, {FL: FL_ROWS, DL: DL_ROWS, UT: UT_ROWS}[mod])
    renumbered = [dict(a, OBJECTID=a["OBJECTID"] + 5000) for a in reversed(rows)]
    assert built(mod, rows)[0] == built(mod, renumbered)[0]


@pytest.mark.parametrize("mod,cols", [(FL, ["FACILITY_N", "COUNTY"]), (DL, ["COMPANY"]), (UT, ["FACILITY"])])
def test_a_telephone_number_or_e_mail_address_in_a_kept_field_is_blanked_and_counted(mod, cols):
    rows = asked(mod, {FL: FL_ROWS, DL: DL_ROWS, UT: UT_ROWS}[mod])
    oid = rows[0]["OBJECTID"]
    for c in cols:
        recs, _d, notes, _w = built(mod, with_row(rows, oid, **{c: "Example Place (208) 555-0101"}))
        assert notes[base.CONTACT_NOTE] == 1
        assert "555-0101" not in json.dumps(recs)


@pytest.mark.parametrize("mod,col", [(FL, "DD_LAT"), (FL, "OPR_TYPE"), (DL, "DAIRYID"), (DL, "CAFO_AU"),
                                     (UT, "NPDES_ID"), (UT, "ISSUE_DATE"), (UT, "COUNTY")])
def test_a_missing_or_retyped_column_fails_the_read(mod, col):
    rows = asked(mod, {FL: FL_ROWS, DL: DL_ROWS, UT: UT_ROWS}[mod])
    with pytest.raises(base.ReadError):
        built(mod, [{k: v for k, v in a.items() if k != col} for a in rows])
    with pytest.raises(base.ReadError):
        built(mod, with_row(rows, rows[0]["OBJECTID"], **{col: [1]}))


@pytest.mark.parametrize("mod,data_date", [(FL, "2023-09-20"), (DL, "2017"), (UT, "2008-12-01")])
def test_the_source_file_declares_the_lists_own_date_beside_epas_file_and_its_note(mod, data_date):
    reg = registry(mod.SOURCE_ID)
    assert reg["id"] == mod.SOURCE_ID and reg["url"] == mod.LAYER and reg["states"] == [mod.STATE]
    assert reg["data_date"] == mod.DATA_DATE == data_date
    assert reg["beside_epa"] is True and "lists_only_current" not in reg
    assert OPS.note(reg, mod.SOURCE_ID) == reg["note"] and OPS.listed_as(reg, mod.SOURCE_ID) == reg["listed_as"]
    assert reg["description"].endswith("It does not record releases.")
    # the export's stale rule lists the list and draws none of its points
    entry = OPS.source_entry(mod.SOURCE_ID, {"last_good": {"read_at": AT}}, None, True, reg,
                             datetime(2026, 12, 23, 22, 0, tzinfo=UTC))
    assert (entry["mapped"], entry["mapped_reason"], entry["data_date"]) == (False, "stale", data_date)


def test_the_readers_are_registered_before_epas_and_named_in_the_workflow():
    text = (ROOT / ".github" / "workflows" / "operations.yml").read_text()
    for mod in (FL, DL, UT):
        name = mod.__name__.rsplit(".", 1)[1]
        assert base.READERS.index(name) < base.READERS.index("us_epa_icis_cafo")
        assert mod.SOURCE_ID in text


# ------------------------------------------------------------------ Idaho feedlots

def test_feedlots_one_record_a_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = built(FL)
    assert len(recs) == 9 and dropped == {} and withheld == []
    assert notes == {"rows folded into another row's operation": 1}


def test_feedlots_the_record_is_the_layers_own_text_type_capacity_size_and_point():
    key = fl_key("example ranch", "twin falls", "42.51 -114.51")
    r = built(FL)[0][key]
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"],
            r["county_as_written"]) == ("Example Ranch", None, None, None, "Twin Falls")
    assert (r["type_as_written"], r["size_as_written"], r["animals_as_written"]) == (
        "Backgrounding", "300-999", [{"label": "Animal capacity", "kind": None, "count": 500}])
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"]) == (42.51, -114.51, "not_stated", None)
    assert "point_method_as_written" not in r
    assert (r["permits"], r["link_ids"], r["status_as_written"], r["dates_as_written"]) == ([], {}, None, {})
    assert r["norm"] == {"family": "not_stated", "status": "not_stated", "class_as_listed": None}
    assert r["key_basis"] == ("facility name and county, case and punctuation folded, and the map point as the layer "
                              "gives it")
    assert r["source_updated"] == "2024-01-29T21:18:33Z" and r["operation_id"] == f"id-isda-feedlots:{key}"


@pytest.mark.parametrize("word,family", [("Backgrounding", "not_stated"), ("Finishing", "not_stated"),
                                         ("Adult Cattle", "cattle"), ("Winter Feeding", "not_stated"),
                                         ("Dairy Heifer", "cattle"), ("Mixed", "not_stated"), (None, "not_stated")])
def test_feedlots_each_type_word_is_kept_as_written_with_its_family(word, family):
    rows = with_row(asked(FL, FL_ROWS), 9106, OPR_TYPE=word)
    r = built(FL, rows)[0][fl_key("example feedlot", "lemhi", "44.91 -113.91")]
    assert (r["type_as_written"], r["norm"]["family"]) == (word, family)


@pytest.mark.parametrize("word", ["Dairy", "backgrounding", "Feedlot", "Unknown"])
def test_feedlots_an_unknown_type_word_fails_the_read(word):
    with pytest.raises(base.UnknownWord) as e:
        built(FL, with_row(asked(FL, FL_ROWS), 9103, OPR_TYPE=word))
    assert str(e.value) == "a type (OPR_TYPE) the reader does not know" and word not in str(e.value)


@pytest.mark.parametrize("datum", ["WGS84", "NAD27", None])
def test_feedlots_a_point_on_another_datum_or_none_named_fails_the_read(datum):
    with pytest.raises(base.UnknownWord):
        built(FL, with_row(asked(FL, FL_ROWS), 9103, DATUM=datum))


def test_feedlots_the_key_folds_case_and_punctuation_and_two_sites_of_one_name_are_two_records():
    rows = with_row(asked(FL, FL_ROWS), 9102, FACILITY_N="EXAMPLE CATTLE CO.", COUNTY="JEROME ")
    assert fl_key("example cattle co", "jerome", "42.71 -114.41") in built(FL, rows)[0]
    recs = built(FL)[0]
    assert {fl_key("example feedlot", "lemhi", "44.91 -113.91"),
            fl_key("example feedlot", "lemhi", "44.92 -113.92")} <= set(recs)


@pytest.mark.parametrize("lon,point", [(-116, "44.04 -116.0"), (-116.0, "44.04 -116.0"), (-116.62, "44.04 -116.62"),
                                       (None, "")])
def test_feedlots_the_keys_point_is_the_number_the_layer_gives_written_as_a_float(lon, point):
    r = built(FL, with_row(asked(FL, FL_ROWS), 9108, DD_LONG=lon))[0]
    assert fl_key("example late entry", "payette", point) in r


def test_feedlots_the_key_takes_published_values_only_and_the_address_and_town_never_reach_a_record(tmp_path):
    """The layer's address and town columns are never asked for: a layer whose every address and town differ gives the
    same saved read, keys included."""
    other = [dict(a, FACILITY_A=f"{a['OBJECTID']} Other Example Street", CITY="Othertown") for a in FL_ROWS]
    run(FL, Layer(FL), tmp_path / "a")
    run(FL, Layer(FL, rows=other), tmp_path / "b")
    a, b = (json.loads((tmp_path / x / f"{FL.SOURCE_ID}.json").read_text()) for x in ("a", "b"))
    assert a["operations"] == b["operations"] and len(a["operations"]) == 9
    assert "Other Example Street" not in json.dumps(b) and "Othertown" not in json.dumps(b)
    assert all(r["address_as_written"] is None and r["town_as_written"] is None for r in a["operations"])


def test_feedlots_rows_of_one_key_that_differ_are_not_published_and_named_by_key_only():
    rows = with_row(asked(FL, FL_ROWS), 9110, CAPACTY=700)
    recs, dropped, _n, withheld = built(FL, rows)
    key = fl_key("example ranch", "twin falls", "42.51 -114.51")
    assert key not in recs and withheld == [key] and dropped == {"rows of one key that disagree": 2}


def test_feedlots_a_missing_type_size_or_capacity_stays_missing():
    recs = built(FL)[0]
    late = recs[fl_key("example late entry", "payette", "44.04 -116.62")]
    open_lot = recs[fl_key("example open lot", "payette", "44.05 -116.63")]
    assert (late["type_as_written"], late["size_as_written"]) == (None, "8000")
    assert (open_lot["animals_as_written"], open_lot["size_as_written"]) == ([], None)


def test_feedlots_the_whole_run_counts_what_it_folds_and_logs_no_row_text(tmp_path):
    e = run(FL, Layer(FL), tmp_path)
    assert e["last_run"]["count"] == 9
    assert e["last_run"]["notes"] == {"rows folded into another row's operation": 1}
    assert "addresses_left_out" not in e["last_run"]
    line = base.log_line(e)
    assert "Example" not in line and "Sample" not in line


@pytest.mark.parametrize("credit", [
    "ID Dept of Agriculture, Example.Person Dec 3, 2015\n\nDEQ GIS Group - Updates 3/1/26",
    "ID Dept of Agriculture, Example.Person Dec 3, 2016\n\nDEQ GIS Group - Updates 9/20/23",
    "ID Dept of Agriculture, Example 2024 Dec 3, 2015\n\nDEQ GIS Group - Updates 9/20/23",
    "DEQ GIS Group - Updates 9/20/23", "", None])
def test_feedlots_a_credit_line_of_other_dates_or_words_fails_the_read_and_keeps_the_last_good(credit, tmp_path):
    assert run(FL, Layer(FL), tmp_path)["failure"] is None
    e = run(FL, Layer(FL, layer=dict(FL_LAYER, copyrightText=credit)), tmp_path, at="2026-12-30T21:30:00Z")
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["count"] == 9


def test_feedlots_the_credit_lines_blanks_and_the_contact_persons_name_may_change():
    for credit in ("ID Dept of Agriculture, Another.Name Dec 3, 2015 DEQ GIS Group - Updates 9/20/23",
                   "ID Dept of Agriculture, Example.Person  Dec 3, 2015\r\n\r\nDEQ GIS Group - Updates 9/20/23"):
        assert FL.check_dates(dict(FL_LAYER, copyrightText=credit)) == "2024-01-29T21:18:33Z"


def test_feedlots_an_edit_after_the_known_date_fails_the_read(tmp_path):
    assert run(FL, Layer(FL), tmp_path)["failure"] is None
    later = dict(FL_LAYER, editingInfo={"dataLastEditDate": 1706563113158 + 1000})
    e = run(FL, Layer(FL, layer=later), tmp_path, at="2026-12-30T21:30:00Z")
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["count"] == 9
    assert FL.check_dates(dict(FL_LAYER, editingInfo={"dataLastEditDate": 1706563113158 - 1000})) is not None


@pytest.mark.parametrize("mod", [FL, DL])
@pytest.mark.parametrize("info", [None, {}, {"schemaLastEditDate": 1706563113158}, {"dataLastEditDate": "2024-01-29"}])
def test_idaho_a_layer_that_gives_no_edit_date_fails_the_read_and_keeps_the_last_good(mod, info, tmp_path):
    layer = {FL: FL_LAYER, DL: DL_LAYER}[mod]
    without = {k: v for k, v in layer.items() if k != "editingInfo"} if info is None else dict(layer, editingInfo=info)
    with pytest.raises(base.ReadError) as e:
        mod.check_dates(without)
    assert e.value.kind == "unknown_word"
    first = run(mod, Layer(mod), tmp_path)
    assert first["failure"] is None
    again = run(mod, Layer(mod, layer=without), tmp_path, at="2026-12-30T21:30:00Z")
    assert again["failure"]["kind"] == "unknown_word" and again["last_good"] == first["last_good"]


def test_feedlots_the_list_gives_no_status_so_the_source_file_says_so():
    reg = registry(FL.SOURCE_ID)
    assert reg["gives_no_status"] is True and reg["gives_no_status_basis"]["status_column"] == "none"
    assert all(r["status_as_written"] is None and not r["permits"] for r in built(FL)[0].values())
    assert (reg["attribution"], reg["listed_as"]) == ("Idaho Department of Environmental Quality", "feedlot")
    assert reg["note"] == "The list holds the state agriculture department's 2015 feedlot locations, updated in 2023."


# ------------------------------------------------------------------ Idaho dairies

def dl_key(dairy_id, company):
    """The dairy key written out: the id, a hyphen and 8 hexadecimal digits of the folded name's SHA-256."""
    return f"{dairy_id}-" + hashlib.sha256(company.encode()).hexdigest()[:8]


ONE = dl_key("DY16990001", "example dairy llc")


def test_dairies_one_record_a_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = built(DL, upd="2024-01-29T21:19:49Z")
    assert len(recs) == 6 and withheld == []
    assert dropped == {"key outside its pattern": 1}
    assert notes == {DL.SHARED_NOTE: 2, "dairy ids on more than one row": 1}
    assert "X-99" not in json.dumps([recs, dropped, notes, withheld])


def test_dairies_the_record_is_the_layers_own_name_county_units_status_and_point():
    r = built(DL, upd="2024-01-29T21:19:49Z")[0][ONE]
    assert (r["name_as_written"], r["county_as_written"], r["animal_units_as_written"], r["status_as_written"]) == (
        "EXAMPLE DAIRY LLC", "Gooding", 1000, "A")
    assert (r["address_as_written"], r["town_as_written"], r["address_basis"]) == (None, None, None)
    assert (r["lat"], r["lon"], r["point_basis"]) == (42.91, -114.71, "not_stated")
    assert "point_method_as_written" not in r
    assert r["link_ids"] == {"isda_dairy_id": "DY16990001"}
    assert r["key_basis"] == "dairy id and facility name, the name case and punctuation folded"
    assert r["norm"] == {"family": "not_stated", "status": "not_stated", "class_as_listed": None}
    assert (r["permits"], r["animals_as_written"], r["type_as_written"]) == ([], [], None)


def test_dairies_each_row_of_a_shared_id_is_its_own_facility_with_the_id_in_its_links():
    recs = built(DL)[0]
    a, b = dl_key("DY16990002", "example ridge dairy"), dl_key("DY16990002", "example ridge dairy 2")
    assert "DY16990002" not in recs
    assert (recs[a]["name_as_written"], recs[a]["animal_units_as_written"]) == ("EXAMPLE RIDGE DAIRY", 3000)
    assert (recs[b]["name_as_written"], recs[b]["animal_units_as_written"]) == ("EXAMPLE RIDGE DAIRY #2", 800)
    for k in (a, b):
        assert recs[k]["link_ids"] == {"isda_dairy_id": "DY16990002"}
        assert recs[k]["key_basis"] == DL.KEY_BASIS


def test_dairies_rows_of_a_shared_id_and_one_name_fold_when_they_agree_and_are_withheld_when_they_differ():
    rows = asked(DL, DL_ROWS)
    same = rows + [dict(rows[1], OBJECTID=99)]
    recs, _d, notes, withheld = built(DL, same)
    assert notes["rows folded into another row's operation"] == 1 and withheld == []
    differ = rows + [dict(rows[1], OBJECTID=99, CAFO_AU=5)]
    recs, dropped, _n, withheld = built(DL, differ)
    key = dl_key("DY16990002", "example ridge dairy")
    assert key not in recs and withheld == [key] and dropped["rows of one key that disagree"] == 2


def test_dairies_a_record_keeps_its_key_when_its_id_gains_or_loses_a_second_row():
    rows = asked(DL, DL_ROWS)
    alone = built(DL, rows)[0]
    gained = built(DL, rows + [dict(rows[0], OBJECTID=99, COMPANY="EXAMPLE DAIRY NORTH", CAFO_AU=40)])[0]
    assert gained[ONE] == alone[ONE] and dl_key("DY16990001", "example dairy north") in gained
    lost = built(DL, [a for a in rows if a["OBJECTID"] != 3])[0]
    a = dl_key("DY16990002", "example ridge dairy")
    assert lost[a] == built(DL, rows)[0][a]


@pytest.mark.parametrize("letter", ["A", "C", "I", "P", None])
def test_dairies_each_status_letter_is_kept_as_written_and_decides_nothing(letter):
    r = built(DL, with_row(asked(DL, DL_ROWS), 1, STATUS=letter))[0][ONE]
    assert (r["status_as_written"], r["norm"]["status"]) == (letter, "not_stated")


@pytest.mark.parametrize("letter", ["Active", "X", "a", "T"])
def test_dairies_an_unknown_status_letter_fails_the_read(letter):
    with pytest.raises(base.UnknownWord) as e:
        built(DL, with_row(asked(DL, DL_ROWS), 7, STATUS=letter))
    assert str(e.value) == "a status (STATUS) the reader does not know"


@pytest.mark.parametrize("key", ["DY16990001", "DY 16990009", "DY16990009b", "DEQ2099009", "DQ16999991",
                                 "DEQ020210811", "DY1699001"])
def test_dairies_the_id_forms_the_layer_writes_are_keys(key):
    recs = built(DL, with_row(asked(DL, DL_ROWS), 1, DAIRYID=key))[0]
    assert recs[dl_key(key, "example dairy llc")]["link_ids"] == {"isda_dairy_id": key}


@pytest.mark.parametrize("key", ["X-99", "DY-16990001", "16990001", "DY16990001ab", "", None, " DY16990001"])
def test_dairies_an_id_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, notes, withheld = built(DL, with_row(asked(DL, DL_ROWS), 1, DAIRYID=key))
    assert dropped["key outside its pattern"] == 2 and "EXAMPLE DAIRY LLC" not in json.dumps(recs)
    assert key not in withheld and (not key or key not in json.dumps([dropped, notes]))


@pytest.mark.parametrize("datum", ["WGS84", None])
def test_dairies_a_point_on_another_datum_or_none_named_fails_the_read(datum):
    with pytest.raises(base.UnknownWord):
        built(DL, with_row(asked(DL, DL_ROWS), 4, DATUM=datum))


def test_dairies_zero_animal_units_stay_as_written_and_no_record_gives_a_point_method():
    recs = built(DL)[0]
    assert recs[dl_key("DY 16990003", "example holsteins")]["animal_units_as_written"] == 0
    assert not [r for r in recs.values() if "point_method_as_written" in r]
    assert "GEOSRC" not in DL.COLUMNS


@pytest.mark.parametrize("change", [{"copyrightText": "ISDA  --  2019 w/ 2018 Final Inspection data."},
                                    {"copyrightText": "ISDA"}, {"copyrightText": None},
                                    {"editingInfo": {"dataLastEditDate": 1706563189781 + 1000}}])
def test_dairies_a_credit_line_of_other_dates_or_a_later_edit_fails_the_read(change, tmp_path):
    assert run(DL, Layer(DL), tmp_path)["failure"] is None
    e = run(DL, Layer(DL, layer=dict(DL_LAYER, **change)), tmp_path, at="2026-12-30T21:30:00Z")
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["count"] == 6


def test_dairies_the_source_file_keeps_the_status_letters_and_the_layers_display_note():
    reg = registry(DL.SOURCE_ID)
    assert "gives_no_status" not in reg and "lists_only_current" not in reg
    assert (reg["attribution"], reg["listed_as"]) == ("Idaho Department of Environmental Quality", "dairy")
    text = (SOURCES / f"{DL.SOURCE_ID}.yaml").read_text()
    assert "Not to be displayed At scales below 1:100,000" in text
    assert reg["note"] == "The list holds the state agriculture department's 2017 dairy locations."
    # the records give a status as written: a declaration that the list gives none would stop the export
    recs = list(built(DL)[0].values())
    assert any(r["status_as_written"] for r in recs)
    with pytest.raises(ValueError):
        OPS.check_no_status_given(recs, DL.SOURCE_ID)


# ------------------------------------------------------------------ Utah

def test_utah_one_record_a_permit_number_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = built(UT, upd="2026-11-19T00:09:19Z")
    assert sorted(recs) == ["UTG089901", "UTG089902", "UTG089903", "UTG089904", "UTG089905", "UTG089907",
                            "UTG089908"]
    assert withheld == ["UTG089906"] and dropped == {"rows of one permit that disagree": 2}
    assert notes == {"rows folded into another row's operation": 1, "operations with a federal permit number": 7,
                     "operations without a point": 2}


def test_utah_the_record_is_the_facility_its_permit_line_and_its_federal_number():
    r = built(UT)[0]["UTG089901"]
    assert (r["name_as_written"], r["county_as_written"], r["address_as_written"], r["town_as_written"]) == (
        "EXAMPLE DAIRY, LLC", "Box Elder", None, None)
    assert r["permits"] == [{"number": "UTG089901",
                             "kind_as_written": "General Permit – Concentrated Animal Feeding Operations",
                             "dates_as_written": {"Issue date": "2001-02-16", "Effective date": "2001-02-16",
                                                  "Expiration date": "2008-09-30"}}]
    assert r["link_ids"] == {"npdes_permit": "UTG089901", "master_general_permit": "UTG080000"}
    assert (r["status_as_written"], r["dates_as_written"], r["receiving_water_as_written"]) == (None, {}, None)
    assert r["norm"] == {"family": "not_stated", "status": "not_stated", "class_as_listed": None}
    assert (r["lat"], r["lon"], r["point_basis"]) == (41.52441, -112.17121, "not_stated")


def test_utah_rows_of_one_permit_that_differ_only_in_the_permittees_address_are_one_operation():
    r = built(UT)[0]["UTG089902"]
    assert (r["name_as_written"], r["lat"], r["lon"]) == ("EXAMPLE FARMS", 41.66111, -111.89331)


def test_utah_no_record_has_an_address_or_town_and_the_location_column_is_never_read():
    recs = built(UT)[0]
    for k in ("UTG089903", "UTG089905"):
        assert (recs[k]["address_as_written"], recs[k]["address_basis"], recs[k]["town_as_written"]) == (None, None,
                                                                                                         None)
    assert recs["UTG089903"]["receiving_water_as_written"] == "Example River"
    assert "LOCATION" not in UT.COLUMNS and "LOCATION" not in UT.TEXT


def test_utah_the_point_is_the_layers_geometry_and_the_text_columns_are_never_read():
    recs = built(UT)[0]
    # the text gives "112.5" without its minus sign; the geometry gives the point inside the state's box
    assert (recs["UTG089904"]["lat"], recs["UTG089904"]["lon"]) == (39.30001, -112.50001)
    assert "point_outside_box" not in recs["UTG089904"]
    assert (recs["UTG089907"]["lat"], recs["UTG089907"]["point_basis"]) == (None, "none")      # no geometry
    assert (recs["UTG089908"]["lat"], recs["UTG089908"]["point_basis"]) == (None, "none")      # x and y null
    assert not {"LAT_DEG", "LONG_DEG"} & set(UT.COLUMNS)


@pytest.mark.parametrize("geometry,point", [({"x": -111.7, "y": 40.1}, (40.1, -111.7)),
                                            ({"x": -111, "y": 40}, (40, -111)), (None, (None, None)),
                                            ({"x": "-111.7", "y": 40.1}, (None, None)), ({"y": 40.1}, (None, None)),
                                            ({"x": True, "y": 40.1}, (None, None)),
                                            ({"points": [[-111.7, 40.1]]}, (None, None))])
def test_utah_a_geometry_of_two_numbers_is_the_point_and_any_other_is_no_point(geometry, point, tmp_path):
    rows = with_row(UT_ROWS, 201, geometry=geometry)
    run(UT, Layer(UT, rows=rows), tmp_path)
    doc = json.loads((tmp_path / f"{UT.SOURCE_ID}.json").read_text())
    r = [o for o in doc["operations"] if o["source_key"] == "UTG089901"][0]
    assert (r["lat"], r["lon"]) == point


def test_utah_a_page_whose_points_are_in_another_reference_fails_the_read(tmp_path):
    e = run(UT, Layer(UT, sr=26912), tmp_path)
    assert e["failure"]["kind"] == "malformed" and e["last_good"] is None


def test_utah_rows_of_one_permit_whose_points_differ_are_not_published():
    rows = with_row(asked(UT, UT_ROWS), 203, **{UT.X: -111.9})
    recs, dropped, _n, withheld = built(UT, rows)
    assert "UTG089902" not in recs and "UTG089902" in withheld and dropped["rows of one permit that disagree"] == 4


@pytest.mark.parametrize("col,ms", [("ISSUE_DATE", 1230789600000), ("EFFEC_DATE", 1230789600000),
                                    ("ISSUE_DATE", 915174000000)])
def test_utah_a_date_after_the_lists_date_or_before_its_first_fails_the_read(col, ms, tmp_path):
    rows = with_row(asked(UT, UT_ROWS), 201, **{col: ms})
    with pytest.raises(base.UnknownWord):
        built(UT, rows)
    assert run(UT, Layer(UT), tmp_path)["failure"] is None
    e = run(UT, Layer(UT, rows=with_row(UT_ROWS, 201, **{col: ms}),
                      layer=dict(UT_LAYER, editingInfo={"dataLastEditDate": 1797046959841})), tmp_path,
            at="2026-12-30T21:30:00Z")
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["count"] == 7


def test_utah_an_expiration_date_after_the_lists_date_is_kept_as_written():
    r = built(UT, with_row(asked(UT, UT_ROWS), 201, EXP_DATE=1246341600000))[0]["UTG089901"]
    assert r["permits"][0]["dates_as_written"]["Expiration date"] == "2009-06-30"


@pytest.mark.parametrize("key", ["UTG130021", "UTG08990", "UTG0899011", "utg089901", ""])
def test_utah_a_number_outside_the_general_permits_form_is_not_published_and_never_named(key):
    recs, dropped, notes, withheld = built(UT, with_row(asked(UT, UT_ROWS), 201, NPDES_ID=key))
    assert dropped["key outside its pattern"] == 1 and "UTG089901" not in recs
    assert key not in withheld and (not key or key not in json.dumps([dropped, notes]))


def test_utah_the_list_gives_no_status_so_the_source_file_says_so():
    reg = registry(UT.SOURCE_ID)
    assert reg["gives_no_status"] is True and reg["gives_no_status_basis"]["status_column"] == "none"
    for r in built(UT)[0].values():
        assert r["status_as_written"] is None and all("status_as_written" not in p for p in r["permits"])
    assert (reg["attribution"], reg["listed_as"], reg["license"]) == ("Utah Geospatial Resource Center", "facility",
                                                                      "CC BY 4.0")
    assert reg["note"] == ("The list holds coverages issued from 2000 to 2008 under Utah's general permit for "
                           "concentrated animal feeding operations.")
    assert UT.WHERE == "NPDES_ID LIKE 'UTG08%'" and UT.GENERAL_PERMIT == "UTG080000"


# ------------------------------------------------------------------ the export, beside EPA's permit file

EPA_ID = "us-epa-icis-cafo"
NOW = datetime(2026, 12, 23, 22, 0, tzinfo=UTC)
ROWS = {"ID": {"state": "ID", "sources": [EPA_ID, FL.SOURCE_ID, DL.SOURCE_ID]},
        "UT": {"state": "UT", "sources": [EPA_ID, UT.SOURCE_ID]}}


def epa(key, st, status="in_force", words="Effective", lat=None, lon=None):
    return operation(EPA_ID, key, st, name_as_written=f"Example {key} Farm", lat=lat, lon=lon,
                     point_basis="epa_facility" if lat is not None else "none", status_as_written=words, read_at=AT,
                     link_ids={"npdes_permit": key}, norm={"family": "not_stated", "status": status,
                                                          "class_as_listed": None})


def write_state(state_dir: Path, sources: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    index = {}
    for sid, (st, records, upd, version) in sources.items():
        records = sorted(records, key=lambda r: r["operation_id"])
        doc = {"source_id": sid, "read_at": AT, "count": len(records), "stated_count": len(records),
               "rows_read": len(records), "source_updated": upd, "version": version, "dropped": {}, "notes": {},
               "operations": records}
        (state_dir / f"{sid}.json").write_text(json.dumps(doc))
        index[sid] = {"source_id": sid, "state": st, "last_good": {k: doc[k] for k in base.SUMMARY_KEYS},
                      "held": None, "failure": None, "last_run": {"at": AT, "outcome": "accepted"}, "read_at": AT,
                      "probed_at": None}
    (state_dir / "index.json").write_text(json.dumps(index))


@pytest.fixture
def exported(tmp_path, monkeypatch):
    from operations import us_epa_icis_cafo as EPA
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    token = ACTIVE.set(None)
    state = tmp_path / "state"
    write_state(state, {
        FL.SOURCE_ID: ("ID", base.check_records(FL.build(asked(FL, FL_ROWS), AT, "2024-01-29T21:18:33Z")[0]),
                       "2024-01-29T21:18:33Z", FL.VERSION),
        DL.SOURCE_ID: ("ID", base.check_records(DL.build(asked(DL, DL_ROWS), AT, "2024-01-29T21:19:49Z")[0]),
                       "2024-01-29T21:19:49Z", DL.VERSION),
        UT.SOURCE_ID: ("UT", base.check_records(UT.build(asked(UT, UT_ROWS), AT, "2026-11-19T00:09:19Z")[0]),
                       "2026-11-19T00:09:19Z", UT.VERSION),
        EPA_ID: ("US", [epa("IDG019901", "ID", "not_in_force", "Terminated", 43.1, -116.1),
                        epa("UTG089901", "UT", "not_in_force", "Terminated", 41.5, -112.1),
                        epa("UTG089903", "UT", "in_force", "Effective", 39.2, -112.4)],
                 "2026-12-20T20:34:43Z", EPA.VERSION)})
    reg = {sid: registry(sid) for sid in (FL.SOURCE_ID, DL.SOURCE_ID, UT.SOURCE_ID)}
    reg[EPA_ID] = {"attribution": "Example Federal Agency", "name": "Example national list"}
    out = tmp_path / "out"
    try:
        result = OPS.export(out, state_dir=state, rules={"operations": {"live_states": ["ID", "UT"]}}, registry=reg,
                            now=NOW, operation_rows=ROWS)
    finally:
        ACTIVE.reset(token)
    return result, out


def test_the_lists_are_listed_beside_epas_file_stale_and_none_of_their_points_drawn(exported):
    result, out = exported
    got = {st: json.loads((out / "operations" / f"{st}.json").read_text()) for st in ("id", "ut")}
    index = json.loads((out / "operations" / "index.json").read_text())
    # Idaho: EPA's record and every record of both layers (no layer record carries a federal permit number)
    assert [s["source_id"] for s in got["id"]["sources"]] == [EPA_ID, DL.SOURCE_ID, FL.SOURCE_ID]
    assert index["ID"]["count_listed"] == 1 + 6 + 9 and index["ID"]["count_drawn"] == 0
    assert index["ID"]["count_not_in_force"] == 1
    # Utah: the layer's records of the numbers EPA's file holds are left out, EPA's kept; the Effective one drawn
    ut_ids = {o["operation_id"] for o in got["ut"]["operations"]}
    assert f"{UT.SOURCE_ID}:UTG089901" not in ut_ids and f"{UT.SOURCE_ID}:UTG089903" not in ut_ids
    assert {f"{EPA_ID}:UTG089901", f"{EPA_ID}:UTG089903", f"{UT.SOURCE_ID}:UTG089902"} <= ut_ids
    assert index["UT"]["count_listed"] == 2 + 5 and index["UT"]["count_drawn"] == 1
    assert result["beside_epa"] == {"ID": {"no federal permit number": 15},
                                    "UT": {"listed in EPA's file too": 2, "not in EPA's file": 5}}
    for st in ("id", "ut"):
        for s in got[st]["sources"]:
            if s["source_id"] != EPA_ID:
                assert (s["mapped"], s["mapped_reason"]) == (False, "stale"), s["source_id"]
                assert s["note"] == registry(s["source_id"])["note"]
        assert not [o for o in got[st]["operations"] if o["source_id"] != EPA_ID and o["drawn"]]
    assert {s["source_id"]: s["data_date"] for s in got["id"]["sources"]} == {
        EPA_ID: None, FL.SOURCE_ID: "2023-09-20", DL.SOURCE_ID: "2017"}
    line = OPS.summary(result)
    assert "ID 0 drawn of 16" in line and "UT 1 drawn of 7" in line
    assert f"{FL.SOURCE_ID} stale" in line and f"{DL.SOURCE_ID} stale" in line and f"{UT.SOURCE_ID} stale" in line
    assert "beside EPA's file UT: listed in EPA's file too 2, not in EPA's file 5" in line


def test_a_name_that_reads_as_a_contact_is_no_part_of_either_idaho_key():
    # the record leaves such a name blank, so the key holds "" for it: a key holds only what the record publishes
    fl = built(FL, with_row(asked(FL, FL_ROWS), 9108, FACILITY_N="208-555-0142"))[0]
    assert fl_key("", "payette", "44.04 -116.62") in fl
    dl = built(DL, with_row(asked(DL, DL_ROWS), 1, COMPANY="208-555-0142"))[0]
    assert dl_key("DY16990001", "") in dl
