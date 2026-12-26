"""The second readers of feeding-operation lists: Minnesota MPCA's feedlots, South Carolina DES's livestock permits and
Nebraska DWEE's livestock waste control facilities, on invented rows in each layer's own columns and value forms
(fixtures/operations/; the layer descriptions are cut to their field names and types). Every name, place, number,
telephone number and e-mail address in them is invented. Expected mappings are written out here, never read from the
readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_second_a.py -q
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from requests.structures import CaseInsensitiveDict

from operations import base, mn_mpca_feedlots as MN, ne_dwee_lwc as NE, sc_des_livestock as SC
from operations.schema import EMAIL, KEYS, PHONE, STATE_BOX, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-22T07:41:00Z"
MN_ROWS = json.loads((FIX / "mn-feedlots-rows.json").read_text())
MN_LAYER = json.loads((FIX / "mn-feedlots-layer.json").read_text())
SC_ROWS = json.loads((FIX / "sc-livestock-rows.json").read_text())
SC_LAYER = json.loads((FIX / "sc-livestock-layer.json").read_text())
SC_FAC_ROWS = json.loads((FIX / "sc-facilities-rows.json").read_text())
SC_FAC_LAYER = json.loads((FIX / "sc-facilities-layer.json").read_text())
NE_ROWS = json.loads((FIX / "ne-lwc-rows.json").read_text())
NE_LAYER = json.loads((FIX / "ne-lwc-layer.json").read_text())
# Nebraska's facilities service (one row per facility and program; tests/test_operations_ne_facilities.py)
NE_FAC_ROWS = json.loads((FIX / "ne-facilities-rows.json").read_text())
NE_FAC_LAYER = json.loads((FIX / "ne-facilities-layer.json").read_text())
# every contact value the fixtures carry in a column no reader reads
DUMMIES = ("Example Owner", "Example Contact", "555-555-0101", "555-555-0102", "555-555-0103", "Example Mail Road",
           "Mailtown", "example.staff@example.org", "Example registration title", "Example permit title",
           "Example Permittee", "Example Integrator", "epermitting.des.sc.gov", "permits/edit", "Example disposal",
           "68999-0001")
# South Carolina: each invented site id (the siteId of the row's permitting-system link) and the permit number(s) at
# that site, written out here; the dairy's site holds two numbers
SC_SITE = {"ND9900001": "-9100000000000000001", "ND9900002": "9100000000000000002", "ND9900003": "-9100000000000000003",
           "ND9900004": "9100000000000000004", "ND9900005": "-9100000000000000005",
           "ND9900006": "9100000000000000006", "ND9900007": "-9100000000000000007",
           "ND9900008": "9100000000000000008", "ND9900009": "-9100000000000000009",
           "ND9900014": "9100000000000000014"}
SC_NUMBER = {site: num for num, site in SC_SITE.items()}


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def asked(rows, mod, oid, columns=None):
    """The rows as the layer answers a read that names its columns (the object id and COLUMNS, or columns)."""
    return [{k: a[k] for k in (oid, *(mod.COLUMNS if columns is None else columns))} for a in rows]


def mn(rows=None):
    rows = asked(MN_ROWS, MN, "objectid") if rows is None else rows
    recs, dropped, notes, withheld = MN.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def sc(rows=None, facilities=None):
    """South Carolina's records keyed by the first permit number at their site (SC_NUMBER), for reading the tests."""
    recs, dropped, notes, withheld = sc_sites(rows, facilities)
    return {SC_NUMBER[k]: r for k, r in recs.items()}, dropped, notes, withheld


def sc_sites(rows=None, facilities=None):
    """South Carolina's records keyed by site id, from layer 17's rows and layer 28's (the fixture's by default)."""
    rows = asked(SC_ROWS, SC, "OBJECTID") if rows is None else rows
    facilities = asked(SC_FAC_ROWS, SC, "OBJECTID", SC.FACILITY_COLUMNS) if facilities is None else facilities
    recs, dropped, notes, withheld = SC.build(copy.deepcopy(rows), AT, "OBJECTID", copy.deepcopy(facilities))
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def ne(rows=None):
    rows = asked(NE_ROWS, NE, "OID") if rows is None else rows
    recs, dropped, notes, withheld = NE.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def with_row(rows, key, field, **change):
    return [dict(a, **change) if a[field] == key else a for a in rows]


def without_column(rows, col):
    return [{k: v for k, v in a.items() if k != col} for a in rows]


def response(url: str, obj, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, json.dumps(obj).encode(), True
    r.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
    return r


def program_rows(where, a) -> bool:
    """Nebraska's facilities service answering the reader's clause (Program = '<word>'); any other clause, every row."""
    m = re.fullmatch(r"Program = '(\w+)'", where or "")
    return m is None or a["Program"] == m.group(1)


class Layer:
    """An ArcGIS layer answering its description, the count and offset pages from the fixture rows, with only the
    columns asked for (or every column, when ignore_fields: a server that ignores outFields). where, when given, keeps
    the rows the query's clause asks for. facilities answers by address: a request to South Carolina's layer 28 (an
    address ending in /MapServer/28) when it is given, and a request to Nebraska's facilities service (NE.FACILITIES),
    by default a Layer of that service's fixture rows (False: none), never by this layer's rows."""

    def __init__(self, rows, layer, page=None, ignore_fields=False, where=None, facilities=None):
        self.layer = dict(layer, **({"maxRecordCount": page} if page else {}))
        self.oid = next(f["name"] for f in layer["fields"] if f["type"] == "esriFieldTypeOID")
        self.rows = sorted(rows, key=lambda a: a[self.oid])
        self.fields = {f["name"]: f for f in layer["fields"]}
        self.ignore_fields, self.calls = ignore_fields, []
        self.where, self.facilities = where, facilities

    def __call__(self, url, **kw):
        if self.facilities is not False and url.startswith(NE.FACILITIES):
            return (self.facilities or ne_facilities())(url, **kw)
        self.calls.append(url)
        parts = urlsplit(url)
        if self.facilities is not None and parts.path.rstrip("/").removesuffix("/query").endswith("/MapServer/28"):
            return self.facilities(url, **kw)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, self.layer)
        rows = [a for a in self.rows if self.where is None or self.where(q.get("where"), a)]
        if q.get("returnCountOnly") == "true":
            return response(url, {"count": len(rows)})
        assert q["orderByFields"] == f"{self.oid} ASC"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = list(rows[0]) if self.ignore_fields or q["outFields"] == "*" else q["outFields"].split(",")
        page = [{k: a[k] for k in want} for a in rows[off:off + n]]
        return response(url, {"fields": [self.fields[k] for k in want], "features": [{"attributes": a} for a in page]})


def ne_facilities(rows=None, **kw) -> Layer:
    """Nebraska's facilities service: its fixture rows (fixtures/operations/ne-facilities-rows.json), answering the
    reader's where clause."""
    return Layer(NE_FAC_ROWS if rows is None else rows, NE_FAC_LAYER, where=program_rows, facilities=False, **kw)


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


def facilities(reader="sc", rows=None, **kw):
    """South Carolina's layer 28 for a fake service (None for another reader)."""
    return Layer(SC_FAC_ROWS if rows is None else rows, SC_FAC_LAYER, **kw) if reader == "sc" else None


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ------------------------------------------------------------------ Minnesota

def test_minnesota_reads_every_row_and_counts_the_blanked_cell():
    recs, dropped, notes, withheld = mn()
    assert len(MN_ROWS) == 10 and len(recs) == 10 and dropped == {} and withheld == []
    assert notes == {"cells left blank: they read as a telephone number or e-mail address": 1,
                     "reference words outside the table": 1, "points that are a ZIP code centre, not mapped": 1}


MN_STATUS = {"99001-AREA90001": ("active", "in_force"), "99003-AREA90004": ("inactive", "not_in_force"),
             "99009-AREA90010": ("active", "in_force")}


@pytest.mark.parametrize("key", sorted(MN_STATUS))
def test_minnesota_status_maps_as_written_out_here(key):
    r = mn()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == MN_STATUS[key]


def test_minnesota_an_unknown_status_word_fails_the_read():
    with pytest.raises(base.UnknownWord):
        mn(with_row(asked(MN_ROWS, MN, "objectid"), "99002-AREA90003", "item_id", status_fdlt="pending"))


@pytest.mark.parametrize("key,basis,words", [
    ("99001-AREA90001", "site", "General Location"),                    # digitized, general location
    ("99001-AREA90002", "address_match", "General Location"),           # Address Matching House Number
    ("99002-AREA90003", "section", "General Location"),                 # Public Land Survey-Two Quarter
    ("99003-AREA90004", "site", "Center of Feature Represented"),
    ("99005-AREA90006", "entrance", "Primary Entrance"),                # a GPS method decides nothing
    ("99006-AREA90007", "entrance", "Driveway at Street"),
    ("99007-AREA90008", "not_stated", "Location of Associated Delta Site"),   # a word outside the table, kept
    ("99009-AREA90010", "section", "General Location"),                 # Public Land Survey - Section
])
def test_minnesota_point_basis_follows_the_agencys_own_words(key, basis, words):
    r = mn()[0][key]
    a = next(x for x in MN_ROWS if x["item_id"] == key)
    assert (r["point_basis"], r["point_words"]) == (basis, words)
    assert (r["lat"], r["lon"]) == (a["latitude"], a["longitude"])
    assert r["point_method_as_written"] == a["method_desc"]


@pytest.mark.parametrize("ref", ["General Location", "Copied from Agency Interest", None])
def test_minnesota_a_zip_code_centre_is_no_point_and_is_counted(ref):
    rows = with_row(asked(MN_ROWS, MN, "objectid"), "99004-AREA90005", "item_id", ref_desc=ref)
    recs, _dropped, notes, _withheld = mn(rows)
    r = recs["99004-AREA90005"]
    assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
    assert r["point_method_as_written"] == "Zip Code Centroid" and r["point_words"] == ref
    assert "point_outside_box" not in r and "point_not_a_coordinate" not in r
    assert notes["points that are a ZIP code centre, not mapped"] == 1
    assert "Zip Code Centroid" not in MN.METHOD


@pytest.mark.parametrize("method", [None, "", "   ", "example.staff@example.org"])
def test_minnesota_a_row_with_no_method_or_one_blanked_as_contact_text_is_read(method):
    rows = with_row(asked(MN_ROWS, MN, "objectid"), "99004-AREA90005", "item_id", method_desc=method)
    recs, _dropped, notes, _withheld = mn(rows)
    r = recs["99004-AREA90005"]
    assert r.get("point_method_as_written") is None and "points that are a ZIP code centre, not mapped" not in notes


def test_minnesota_a_point_with_another_method_keeps_its_point():
    r = mn()[0]["99001-AREA90001"]
    assert r["lat"] is not None and r["point_basis"] == "site"


def test_minnesota_every_not_stated_point_carries_the_lists_words():
    for r in mn()[0].values():
        if r["point_basis"] == "not_stated":
            assert r["point_words"] and r["point_words"] not in MN.REF_POINT


@pytest.mark.parametrize("type_reg,kind,typ", [
    ("Feedlot Registration Update", "Feedlot Registration Update", None),
    ("Feedlot Registration New", "Feedlot Registration New", None),
    (None, "Registration", None),
    ("", "Registration", None),
    ("Permit Issuance", "Registration", "Permit Issuance"),
    ("Coverage Issuance", "Registration", "Coverage Issuance"),
    ("Coverage Change-Major", "Registration", "Coverage Change-Major"),
])
def test_minnesota_a_registration_number_is_entered_as_a_registration(type_reg, kind, typ):
    rows = with_row(asked(MN_ROWS, MN, "objectid"), "99001-AREA90001", "item_id", type_reg=type_reg)
    reg = mn(rows)[0]["99001-AREA90001"]["permits"][0]
    a = next(x for x in MN_ROWS if x["item_id"] == "99001-AREA90001")
    assert reg["number"] == a["num_reg"]
    assert (reg["kind_as_written"], reg.get("type_as_written")) == (kind, typ)


def test_minnesota_a_permit_entry_keeps_its_own_kind():
    rows = with_row(asked(MN_ROWS, MN, "objectid"), "99001-AREA90001", "item_id", type_reg="")
    entries = mn(rows)[0]["99001-AREA90001"]["permits"]
    a = next(x for x in MN_ROWS if x["item_id"] == "99001-AREA90001")
    if a["num_per"]:
        per = next(p for p in entries if p["number"] == a["num_per"])
        assert per.get("kind_as_written") == a["type_per"]


def test_minnesota_a_placeholder_address_and_town_are_null():
    rows = with_row(asked(MN_ROWS, MN, "objectid"), "99001-AREA90001", "item_id", addr_p_feedlot="Address Unknown",
                    city_p_feedlot="TBD")
    r = mn(rows)[0]["99001-AREA90001"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"]) == (None, None, None)
    assert r["county_as_written"] == "Example"


def test_minnesota_gives_no_record_link():
    assert all(r["record_url"] is None for r in mn()[0].values())


def test_minnesota_text_is_the_sources_own_and_the_address_is_the_feedlots_physical_one():
    r = mn()[0]["99001-AREA90001"]
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"],
            r["county_as_written"]) == ("Example Valley Dairy", "10 Example Trail", "location", "Exampletown", "Example")
    assert (r["type_as_written"], r["norm"]["class_as_listed"], r["animal_units_as_written"]) == (
        "Permitted feedlot with current registration", "CAFO", 644.0)
    blank = mn()[0]["99009-AREA90010"]
    assert blank["address_as_written"] is None and blank["address_basis"] is None and blank["town_as_written"] is None


def test_minnesota_one_agency_interest_with_two_sites_is_two_records_with_one_link_id():
    recs = mn()[0]
    a, b = recs["99001-AREA90001"], recs["99001-AREA90002"]
    assert a["operation_id"] != b["operation_id"]
    assert a["link_ids"] == b["link_ids"] == {"mn_ai_id": "99001"}


def test_minnesota_animals_are_the_metadatas_words_with_the_label_number_of_animals():
    recs = mn()[0]
    assert recs["99001-AREA90001"]["animals_as_written"] == [
        {"label": "Number of animals", "kind": "Dairy cattle - heifers", "count": 120.0},
        {"label": "Number of animals", "kind": "Dairy cattle greater than 1000 pounds", "count": 400.0}]
    assert recs["99002-AREA90003"]["animals_as_written"] == [
        {"label": "Number of animals", "kind": "Turkeys greater than 5 pounds", "count": 30000.0}]
    assert recs["99004-AREA90005"]["animals_as_written"] == [
        {"label": "Number of animals", "kind": "Horses", "count": 12.0},
        {"label": "Number of animals", "kind": "Goats", "count": 4.0}]
    assert recs["99003-AREA90004"]["animals_as_written"] == []


def test_minnesota_every_head_column_has_its_kind_written_out_here():
    expected = {
        "cattle_dl": "Dairy cattle less than 1000 pounds", "heifer_d": "Dairy cattle - heifers",
        "calf_d": "Dairy cattle - calves", "cattle_db": "Dairy cattle greater than 1000 pounds",
        "steer_b": "Beef cattle - slaughter/stock", "heifer_b": "Beef cattle - feeder/heifer",
        "cow_calf_b": "Beef cattle - cow/calf pairs", "calf_b": "Beef cattle - calves", "bull_mature": "Bulls",
        "veal_calf": "Veal calves", "swine_big": "Swine greater than 300 pounds",
        "swine_medium": "Swine 55-300 pounds", "swine_little": "Swine less than 55 pounds", "horse": "Horses",
        "sheep": "Sheep or lambs", "chx_lm": "Chickens - liquid manure",
        "chx_b_big": "Chickens - broilers greater than 5 pounds",
        "chx_b_little": "Chickens - broilers less than 5 pounds",
        "chx_l_big": "Chickens - layers greater than 5 pounds", "chx_l_little": "Chickens - layers less than 5 pounds",
        "turkey_big": "Turkeys greater than 5 pounds", "turkey_little": "Turkeys less than 5 pounds",
        "duck": "Ducks - dry manure", "duck_lm": "Ducks - liquid manure", "alpacas": "Alpacas",
        "bison": "Bison/buffalo", "bison_calf": "Bison calf", "camels": "Camels", "deer": "Deer",
        "donkey_mule": "Donkeys/mules", "elk": "Elk", "emus_ostriches": "Emus/ostriches", "peacocks": "Peacocks",
        "fowl": "Fowl", "foxes": "Foxes", "geese": "Geese", "goats": "Goats", "goats_small": "Small goats",
        "ponies": "Horses - mini horses/ponies", "llamas": "Llamas", "mink": "Mink", "rabbits": "Rabbits",
        "reindeer_caribou": "Reindeer/caribou", "unknown": "All other types of animals"}
    assert MN.KIND == expected
    layer_heads = {f["name"] for f in MN_LAYER["fields"]} & set(expected)
    assert layer_heads == set(expected)          # every head-count column of the layer is read


@pytest.mark.parametrize("key,family", [
    ("99001-AREA90001", "cattle"), ("99001-AREA90002", "swine"), ("99002-AREA90003", "poultry"),
    ("99003-AREA90004", "not_stated"), ("99004-AREA90005", "other"), ("99005-AREA90006", "mixed"),
    ("99007-AREA90008", "poultry"), ("99008-AREA90009", "other")])
def test_minnesota_family_from_the_head_counts(key, family):
    assert mn()[0][key]["norm"]["family"] == family


def test_minnesota_registration_and_permit_with_their_dates():
    r = mn()[0]["99001-AREA90001"]
    assert r["permits"] == [
        {"number": "099-90001", "kind_as_written": "Feedlot Registration Update",
         "dates_as_written": {"Start date": "2019-03-04", "End date": "2023-12-31"}},
        {"number": "MNG440999", "kind_as_written": "Coverage Issuance", "type_as_written": "General Permit",
         "dates_as_written": {"Start date": "2021-01-15", "End date": "2026-01-31"}}]
    old = mn()[0]["99003-AREA90004"]
    assert old["dates_as_written"] == {"Date feedlot last had animals": "2012-05-01"}
    assert len(old["permits"]) == 1


def test_minnesota_the_owner_and_contact_columns_are_never_asked_for(tmp_path):
    web = Layer(MN_ROWS, MN_LAYER)
    e = run(MN, web, tmp_path)
    assert e["failure"] is None and e["last_good"]["count"] == 10
    pages = [u for u in web.calls if "resultOffset" in u]
    asked_for = set(parse_qs(urlsplit(pages[0]).query)["outFields"][0].split(","))
    assert asked_for == {"objectid", *MN.COLUMNS}
    assert not asked_for & set(MN.NEVER_ASKED)
    assert set(MN.NEVER_ASKED) <= {f["name"] for f in MN_LAYER["fields"]}      # the layer carries every one
    text = (tmp_path / "mn-mpca-feedlots.json").read_text()
    for d in DUMMIES:
        assert d not in text


def test_minnesota_a_server_that_returns_the_contact_columns_fails_the_read(tmp_path):
    e = run(MN, Layer(MN_ROWS, MN_LAYER, ignore_fields=True), tmp_path)
    assert e["failure"]["kind"] == "columns" and e["last_good"] is None
    assert not (tmp_path / "mn-mpca-feedlots.json").exists()


def test_minnesota_a_name_holding_a_telephone_number_or_e_mail_is_left_blank_and_the_rest_kept():
    r = mn()[0]["99008-AREA90009"]
    assert r["name_as_written"] is None
    assert r["town_as_written"] == "Exampletown" and r["animals_as_written"][0]["count"] == 40.0
    for s in strings(r):
        assert not PHONE.search(s) and not EMAIL.search(s)


@pytest.mark.parametrize("col", ["item_id", "status_fdlt", "latitude", "cattle_db", "addr_p_feedlot", "ref_desc"])
def test_minnesota_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        mn(without_column(asked(MN_ROWS, MN, "objectid"), col))
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("latitude", "45.1"), ("cattle_db", "400"), ("name", 12), ("ai_id", "x"),
                                       ("start_d_reg", "2019-03-04")])
def test_minnesota_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        mn(with_row(asked(MN_ROWS, MN, "objectid"), "99002-AREA90003", "item_id", **{col: value}))
    assert e.value.kind == "columns"


def mn_pair(**second):
    rows = asked(MN_ROWS, MN, "objectid")
    a = next(x for x in rows if x["item_id"] == "99002-AREA90003")
    return rows + [dict(a, objectid=99, **second)]


def test_minnesota_rows_of_one_item_id_that_agree_are_one_operation():
    recs, _, notes, withheld = mn(mn_pair())
    assert "99002-AREA90003" in recs and withheld == []
    assert notes["rows folded into another row's operation"] == 1


@pytest.mark.parametrize("change", [{"status_fdlt": "inactive"}, {"latitude": 46.5}, {"name": "Another Farm"},
                                    {"turkey_big": 1.0}])
def test_minnesota_rows_of_one_item_id_that_differ_are_not_published(change):
    recs, dropped, _, withheld = mn(mn_pair(**change))
    assert "99002-AREA90003" not in recs and withheld == ["99002-AREA90003"]
    assert dropped == {"rows of one item id that disagree": 2}


@pytest.mark.parametrize("key", ["owner@example.org", "555-555-0101", "AREA90001", "99001-AREA", "99001-AREA9 "])
def test_minnesota_a_key_outside_its_pattern_is_not_published(key):
    recs, dropped, _, withheld = mn(with_row(asked(MN_ROWS, MN, "objectid"), "99002-AREA90003", "item_id",
                                             item_id=key))
    assert key not in recs and dropped == {"key outside its pattern": 1} and withheld == []


# ------------------------------------------------------------------ South Carolina

def test_south_carolina_folds_versions_and_counts_what_is_left_out():
    recs, dropped, notes, withheld = sc_sites()
    assert len(SC_ROWS) == 19 and sorted(recs) == sorted(SC_SITE.values()) and withheld == []
    assert dropped == {"manure broker or land applier": 1, "integrator": 1, "composting": 1,
                       "agricultural wastewater": 1}
    assert notes == {"permit versions folded into another row's operation": 5,
                     "sites holding more than one permit number": 1, "points outside the state's box": 1,
                     SC.WITH_COUNT: 7, SC.NO_COUNT: 2, SC.NO_PERMIT: 3}


def test_south_carolina_the_key_is_the_agencys_site_id_from_the_permit_link():
    r = sc_sites()[0]["-9100000000000000001"]
    assert r["operation_id"] == "sc-des-livestock:-9100000000000000001"
    assert r["record_url"] is None and r["link_ids"] == {}
    assert SC.site_id('<a href="https://epermitting.des.sc.gov/int/ncore/site/permits/edit/123/detail?siteId=-45">'
                      'Download</a>') == "-45"
    for link in (None, "", "Download", '<a href="https://epermitting.des.sc.gov/int/ncore/site/permits/edit/1/detail'
                 '?siteId=">Download</a>', '<a href="https://example.org/permits/edit/1/detail?siteId=5">Download</a>',
                 '<a href="https://epermitting.des.sc.gov/int/ncore/site/permits/edit/1/detail?siteId=05">'
                 'Download</a>'):
        assert SC.site_id(link) is None


def test_south_carolina_two_permit_numbers_at_one_site_are_one_operation_with_both_permits():
    r = sc()[0]["ND9900003"]
    assert r["source_key"] == "-9100000000000000003" and r["status_as_written"] == "In Effect"
    assert [(p["number"], p["status_as_written"]) for p in r["permits"]] == [
        ("ND9900003", "In Effect"), ("ND9900015", "Expired"), ("ND9900003", "Superseded")]   # latest issue first
    assert "ND9900015" not in json.dumps([k for k in sc_sites()[0]])


def sc_link(row, site):
    return dict(row, PrmtPrmturl='<a href="https://epermitting.des.sc.gov/int/ncore/site/permits/edit/-1/detail'
                                 f'?siteId={site}">Download</a>')


def test_south_carolina_a_permit_number_at_two_sites_withholds_both_sites():
    rows = [sc_link(a, "777") if a["OBJECTID"] == 1 else a for a in asked(SC_ROWS, SC, "OBJECTID")]
    recs, dropped, _, withheld = sc_sites(rows)
    assert withheld == ["-9100000000000000001", "777"] and not set(withheld) & set(recs)
    assert dropped["rows of a site whose permit number also stands elsewhere"] == 3


def test_south_carolina_a_row_without_a_site_id_is_counted_and_its_permits_site_withheld():
    rows = [dict(a, PrmtPrmturl="Download") if a["OBJECTID"] == 19 else a for a in asked(SC_ROWS, SC, "OBJECTID")]
    recs, dropped, _, withheld = sc_sites(rows)
    assert dropped["no site id in the permit link"] == 1
    # ND9900015's only row has no site id; the dairy's site keeps ND9900003 and is published without it
    assert "-9100000000000000003" in recs and withheld == []
    assert {p["number"] for p in recs["-9100000000000000003"]["permits"]} == {"ND9900003"}
    rows = [dict(a, PrmtPrmturl=None) if a["OBJECTID"] == 3 else a for a in asked(SC_ROWS, SC, "OBJECTID")]
    recs, dropped, _, withheld = sc_sites(rows)
    assert withheld == ["-9100000000000000001"] and dropped["no site id in the permit link"] == 1
    assert dropped["rows of a site whose permit number also stands elsewhere"] == 2


@pytest.mark.parametrize("change", [{"SiteName": "Example Other Farm"}, {"SiteLatitude": 34.2},
                                    {"SiteLongitude": -82.5}, {"SiteAddr": "1 Other Road"}, {"SiteCnty": "Other"}])
def test_south_carolina_rows_of_one_site_that_disagree_are_withheld_never_split(change):
    rows = [dict(a, **change) if a["OBJECTID"] == 19 else a for a in asked(SC_ROWS, SC, "OBJECTID")]
    recs, dropped, _, withheld = sc_sites(rows)
    assert withheld == ["-9100000000000000003"] and "-9100000000000000003" not in recs
    assert dropped["rows of one site that disagree on the site"] == 3
    assert len(recs) == 9


SC_STATUS = {"ND9900001": ("In Effect", "in_force"), "ND9900002": ("Closed", "not_in_force"),
             "ND9900003": ("In Effect", "in_force"), "ND9900004": ("Extended", "in_force"),
             "ND9900005": ("Stayed", "not_stated"), "ND9900006": ("In Process", "not_stated"),
             "ND9900007": ("Termination in Process", "in_force"),
             "ND9900008": ("Expired (Inactive)", "not_in_force"),
             "ND9900009": ("Issued (Not In Effect)", "not_in_force"), "ND9900014": ("Terminated", "not_in_force")}


@pytest.mark.parametrize("key", sorted(SC_STATUS))
def test_south_carolina_status_maps_as_written_out_here(key):
    r = sc()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == SC_STATUS[key]


@pytest.mark.parametrize("word,status", [("Superseded", "not_in_force"), ("Not Issued", "not_in_force"),
                                         ("Expired", "not_in_force"), ("Closed", "not_in_force")])
def test_south_carolina_the_other_words_of_the_table(word, status):
    r = sc(with_row(asked(SC_ROWS, SC, "OBJECTID"), "ND9900014", "PrmtPrmtNum", PrmtRefPrmtStatDescr=word))[0]
    assert (r["ND9900014"]["status_as_written"], r["ND9900014"]["norm"]["status"]) == (word, status)


def test_south_carolina_an_unknown_word_fails_the_read():
    rows = asked(SC_ROWS, SC, "OBJECTID")
    for change in ({"PrmtRefPrmtStatDescr": "Pending"}, {"PrmtPrmtTypeDescr": "Hatchery"},
                   {"PrmtRefPrmtCatgDescr": "WTR-Something New"}):
        with pytest.raises(base.UnknownWord):
            sc(with_row(rows, "ND9900014", "PrmtPrmtNum", **change))
    with pytest.raises(base.UnknownWord):           # a dropped row's status is checked too
        sc(with_row(rows, "ND9900010", "PrmtPrmtNum", PrmtRefPrmtStatDescr="Pending"))


def test_south_carolina_a_permit_in_force_decides_and_each_version_keeps_its_own_words():
    r = sc()[0]["ND9900001"]
    assert r["status_as_written"] == "In Effect" and r["type_as_written"] == "Poultry"
    assert [p["status_as_written"] for p in r["permits"]] == ["In Effect", "Superseded", "Superseded"]
    assert r["permits"][0] == {"number": "ND9900001", "kind_as_written": "WTR-Agricultural Facility (Non-Swine)",
                               "type_as_written": "Poultry", "status_as_written": "In Effect",
                               "dates_as_written": {"Issue date": "2020-02-01", "Effective date": "2020-03-01"}}
    assert [p["dates_as_written"]["Issue date"] for p in r["permits"]] == ["2020-02-01", "2015-02-01", "2010-02-01"]


def test_south_carolina_among_versions_not_in_force_the_latest_issue_decides():
    rows = with_row(asked(SC_ROWS, SC, "OBJECTID"), 4, "OBJECTID", PrmtRefPrmtStatDescr="Terminated")
    r = sc(rows)[0]["ND9900002"]
    assert r["status_as_written"] == "Closed"          # the 2008 version, not the 2001 one
    rows = with_row(asked(SC_ROWS, SC, "OBJECTID"), 5, "OBJECTID", PrmtRefPrmtStatDescr="Terminated")
    assert sc(rows)[0]["ND9900002"]["status_as_written"] == "Terminated"
    rows = with_row(asked(SC_ROWS, SC, "OBJECTID"), 4, "OBJECTID", PrmtRefPrmtStatDescr="Stayed")
    assert sc(rows)[0]["ND9900002"]["status_as_written"] == "Stayed"      # not stated before not in force


def test_south_carolina_types_that_differ_are_listed_never_joined():
    rows = with_row(asked(SC_ROWS, SC, "OBJECTID"), 7, "OBJECTID", PrmtRefPrmtStatDescr="In Effect")
    r = sc(rows)[0]["ND9900003"]                   # two versions in force, two types
    assert r["type_as_written"] is None and r["types_as_written"] == ["Dairy", "Other Than Swine"]
    assert r["norm"]["family"] == "cattle"


@pytest.mark.parametrize("word", ["Superseded", "Not Issued", "Closed"])
def test_south_carolina_a_type_only_a_version_not_in_force_carries_is_on_its_own_permit_line_alone(word):
    rows = with_row(asked(SC_ROWS, SC, "OBJECTID"), 7, "OBJECTID", PrmtRefPrmtStatDescr=word)
    r = sc(rows)[0]["ND9900003"]
    assert r["type_as_written"] == "Dairy" and "types_as_written" not in r
    assert {p["type_as_written"] for p in r["permits"] if p["status_as_written"] == word} == {"Other Than Swine"}
    assert r["norm"]["family"] == "cattle"


def test_south_carolina_with_no_version_in_force_the_deciding_version_gives_the_type():
    rows = asked(SC_ROWS, SC, "OBJECTID")
    rows = with_row(rows, 6, "OBJECTID", PrmtRefPrmtStatDescr="Closed")       # Dairy, issued 2019
    rows = with_row(rows, 7, "OBJECTID", PrmtRefPrmtStatDescr="Not Issued")   # Other Than Swine, issued 2005
    r = sc(rows)[0]["ND9900003"]
    assert r["status_as_written"] == "Closed" and r["type_as_written"] == "Dairy" and "types_as_written" not in r
    rows = with_row(rows, 6, "OBJECTID", PrmtRefPrmtStatDescr="Stayed")
    r = sc(rows)[0]["ND9900003"]
    assert r["status_as_written"] == "Stayed" and r["type_as_written"] == "Dairy"
    rows = with_row(rows, 6, "OBJECTID", PrmtRefPrmtStatDescr="Not Issued")
    rows = with_row(rows, 7, "OBJECTID", PrmtRefPrmtStatDescr="In Process")
    r = sc(rows)[0]["ND9900003"]
    assert r["status_as_written"] == "In Process" and r["type_as_written"] == "Other Than Swine"
    assert r["norm"]["family"] == "not_stated"


def test_south_carolina_the_permit_kind_keeps_the_agencys_prefix_as_written():
    kinds = {p["kind_as_written"] for r in sc()[0].values() for p in r["permits"]}
    assert kinds and all(k.startswith("WTR-Agricultural Facility (") for k in kinds)


@pytest.mark.parametrize("key,family", [("ND9900001", "poultry"), ("ND9900002", "swine"), ("ND9900006", "not_stated"),
                                        ("ND9900007", "other"), ("ND9900008", "cattle"), ("ND9900009", "other")])
def test_south_carolina_family_from_the_type_word(key, family):
    assert sc()[0][key]["norm"]["family"] == family


def test_south_carolina_text_and_point_are_the_sites_own():
    r = sc()[0]["ND9900002"]
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["county_as_written"]) == (
        "Example Hog Farm", "200 Example Lane, Hogtown, SC, 29998", "location", "Sample")
    assert (r["lat"], r["lon"], r["point_basis"], r["town_as_written"]) == (33.50001, -80.50001, "site", None)
    assert r["norm"]["class_as_listed"] is None
    assert r["animals_as_written"] == [{"label": "Design count", "kind": "SWINE (FINISHING HOGS)", "count": 1489.0}]


def test_south_carolina_a_point_outside_the_state_is_kept_and_marked():
    r = sc()[0]["ND9900004"]
    assert (r["lat"], r["lon"]) == (32.70001, -78.30001) and r["point_outside_box"] is True


def test_south_carolina_versions_that_disagree_on_the_site_are_not_published():
    rows = with_row(asked(SC_ROWS, SC, "OBJECTID"), 3, "OBJECTID", SiteLatitude=34.2)
    recs, dropped, _, withheld = sc(rows)
    assert "ND9900001" not in recs and withheld == ["-9100000000000000001"]
    assert dropped["rows of one site that disagree on the site"] == 3


def test_south_carolina_word_for_word_repeats_are_one_version():
    rows = asked(SC_ROWS, SC, "OBJECTID")
    rows.append(dict(next(a for a in rows if a["OBJECTID"] == 6), OBJECTID=60))
    r = sc(rows)[0]["ND9900003"]
    assert len(r["permits"]) == 3


def test_south_carolina_the_permittee_and_the_details_are_never_asked_for(tmp_path):
    fac = facilities()
    web = Layer(SC_ROWS, SC_LAYER, facilities=fac)
    e = run(SC, web, tmp_path)
    assert e["failure"] is None and e["last_good"]["count"] == 10 and e["last_good"]["rows_read"] == 19
    pages = [u for u in web.calls if "resultOffset" in u and "/MapServer/17/" in u]
    asked_for = set(parse_qs(urlsplit(pages[0]).query)["outFields"][0].split(","))
    assert asked_for == {"OBJECTID", *SC.COLUMNS}
    assert not asked_for & {"PrmtPrmt", "AgFacPrmtSummary", "DtlsIntgrt"}
    assert "PrmtPrmturl" in asked_for                   # read for its site id; the link is never kept
    # layer 28: its four columns and the object id, never its names, comments, editors or point
    fpages = [u for u in fac.calls if "resultOffset" in u]
    assert fpages and all("/MapServer/28/query" in u for u in fpages)
    for u in fpages:
        q = parse_qs(urlsplit(u).query)
        assert set(q["outFields"][0].split(",")) == {"OBJECTID", "NPDES", "STRUCTURE", "OPERATION", "DSGNCNT_N"}
        assert q["returnGeometry"] == ["false"]
    text = (tmp_path / "sc-des-livestock.json").read_text()
    for d in DUMMIES:
        assert d not in text
    assert "Design count" in text and "43000" in text
    assert run(SC, Layer(SC_ROWS, SC_LAYER, ignore_fields=True, facilities=facilities()),
               tmp_path / "b")["failure"]["kind"] == "columns"
    # a layer 28 that answers columns not asked for fails the read too
    assert run(SC, Layer(SC_ROWS, SC_LAYER, facilities=facilities(ignore_fields=True)),
               tmp_path / "c")["failure"]["kind"] == "columns"


@pytest.mark.parametrize("key", ["ND99", "nd9900001", "owner@example.org", "803-555-0101", ""])
def test_south_carolina_a_key_outside_its_pattern_is_not_published(key):
    recs, dropped, _, _ = sc(with_row(asked(SC_ROWS, SC, "OBJECTID"), "ND9900014", "PrmtPrmtNum", PrmtPrmtNum=key))
    assert "ND9900014" not in recs and dropped["key outside its pattern"] == 1


@pytest.mark.parametrize("col", ["PrmtPrmtNum", "PrmtRefPrmtStatDescr", "SiteLatitude", "SiteAddr", "PrmtIssueDate"])
def test_south_carolina_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        sc(without_column(asked(SC_ROWS, SC, "OBJECTID"), col))
    assert e.value.kind == "columns"


# ------------------------------------------------------------------ South Carolina: layer 28's design counts

def fac_rows(*extra, change=None):
    """Layer 28's rows as the reader asks for them, with rows changed ({object id: fields}) and rows added."""
    rows = [dict(a, **(change or {}).get(a["OBJECTID"], {})) for a in SC_FAC_ROWS] + list(extra)
    return asked(rows, SC, "OBJECTID", SC.FACILITY_COLUMNS)


def fac_row(oid, number, structure, operation, count):
    return {"OBJECTID": oid, "NPDES": number, "STRUCTURE": structure, "OPERATION": operation, "DSGNCNT_N": count}


def design(kind, count, permit=None):
    return {"label": "Design count" + (f", permit {permit}" if permit else ""), "kind": kind, "count": count}


SC_ANIMALS = {
    "ND9900001": [design("POULTRY (BROILERS)", 43000.0)],        # two building rows of 43,000: one entry, never a sum
    "ND9900002": [design("SWINE (FINISHING HOGS)", 1489.0)],
    "ND9900003": [design("DAIRY", 200.0, "ND9900003"), design("DAIRY", 150.0, "ND9900015")],   # two permits, two counts
    "ND9900004": [design("TURKEY (BROODERS)", 12000.0), design("TURKEY (GROWOUTS)", 40000.0)],
    "ND9900005": [],                                             # a count of zero
    "ND9900006": [],                                             # no count
    "ND9900007": [design("HORSE", 40.0)],
    "ND9900008": [],                                             # no row in layer 28
    "ND9900009": [design("QUAIL", 240000.0)],
    "ND9900014": [design("POULTRY (BROILERS)", 90000.0)],        # the layer's number with a trailing blank
}


def test_south_carolina_animals_are_the_design_counts_of_the_animal_houses_of_the_records_permits():
    recs = sc()[0]
    assert {k: r["animals_as_written"] for k, r in recs.items()} == SC_ANIMALS


def test_south_carolina_a_design_count_repeated_on_structure_rows_is_never_added():
    more = [fac_row(40, "ND9900001", "BLDG", "POULTRY (BROILERS)", 43000.0),
            fac_row(41, "ND9900001", "MUA", "POULTRY (BROILERS)", 99000.0),
            fac_row(42, "ND9900001", "BURIAL", "POULTRY (BROILERS)", 7.0),
            fac_row(43, "ND9900001", "MSP", "TURKEY", 5.0)]
    recs, _d, notes, _w = sc(facilities=fac_rows(*more))
    assert recs["ND9900001"]["animals_as_written"] == [design("POULTRY (BROILERS)", 43000.0)]
    counts = {a["count"] for r in recs.values() for a in r["animals_as_written"]}
    assert not counts & {86000.0, 129000.0, 99000.0, 7.0, 5.0}
    assert not any("sum" in a["label"] for r in recs.values() for a in r["animals_as_written"])


def test_south_carolina_one_count_on_every_permit_of_a_site_is_one_entry():
    recs = sc(facilities=fac_rows(change={9: {"DSGNCNT_N": 200.0}}))[0]
    assert recs["ND9900003"]["animals_as_written"] == [design("DAIRY", 200.0)]


def test_south_carolina_a_permit_whose_rows_give_a_kind_two_counts_adds_no_entry_and_is_counted():
    recs, _d, notes, _w = sc(facilities=fac_rows(fac_row(40, "ND9900002", "BLDG", "SWINE (FINISHING HOGS)", 1600.0)))
    assert recs["ND9900002"]["animals_as_written"] == [] and notes[SC.DISAGREE] == 1
    assert SC.DISAGREE not in sc()[2]
    # at a site of two permits the other permit's count stays, under its own permit's label
    recs, _d, notes, _w = sc(facilities=fac_rows(fac_row(40, "ND9900003", "BLDG", "DAIRY", 300.0)))
    assert recs["ND9900003"]["animals_as_written"] == [design("DAIRY", 150.0, "ND9900015")]
    assert notes[SC.DISAGREE] == 1


@pytest.mark.parametrize("change", [{"DSGNCNT_N": 0.0}, {"DSGNCNT_N": None}, {"STRUCTURE": "MUA"},
                                    {"OPERATION": "DAIRY (HEIFERS)"}, {"NPDES": "ND9900098"}])
def test_south_carolina_a_count_of_one_permit_of_a_site_keeps_its_permits_label_where_another_gives_none(change):
    # the dairy's site holds ND9900003 and ND9900015: with no dairy count of ND9900003's own, ND9900015's count is
    # that permit's, never the site's
    recs = sc(facilities=fac_rows(change={8: change}))[0]
    dairy = [a for a in recs["ND9900003"]["animals_as_written"] if a["kind"] == "DAIRY"]
    assert dairy == [design("DAIRY", 150.0, "ND9900015")]
    # a site whose permits all give the kind one count, or a site of one permit, has the plain label
    assert sc(facilities=fac_rows(change={9: {"DSGNCNT_N": 200.0}}))[0]["ND9900003"]["animals_as_written"] == [
        design("DAIRY", 200.0)]
    assert SC.animals(["ND9900001"], {"ND9900001": {"HORSE": {4.0}}}) == ([design("HORSE", 4.0)], 0)
    assert SC.animals(["ND9900001", "ND9900002"], {"ND9900001": {"HORSE": {4.0}}}) == (
        [design("HORSE", 4.0, "ND9900001")], 0)


@pytest.mark.parametrize("count", [0.0, None, -5.0, float("nan"), float("inf")])
def test_south_carolina_a_row_with_no_count_above_zero_adds_no_entry_and_is_counted(count):
    recs, _d, notes, _w = sc(facilities=fac_rows(change={14: {"DSGNCNT_N": count}}))
    assert recs["ND9900007"]["animals_as_written"] == [] and notes[SC.NO_COUNT] == 3


def test_south_carolina_a_row_of_a_permit_no_published_record_holds_is_counted_only():
    recs, _d, notes, _w = sc()
    text = json.dumps(recs)
    assert notes[SC.NO_PERMIT] == 3 and "50000" not in text and "MANURE BROKER" not in text
    # a withheld site's permits are no published record's: their rows are counted, their counts never kept
    rows = [dict(a, SiteName="Example Other Farm") if a["OBJECTID"] == 3 else a for a in asked(SC_ROWS, SC, "OBJECTID")]
    recs, _d, notes, withheld = sc_sites(rows)
    assert withheld == ["-9100000000000000001"] and notes[SC.NO_PERMIT] == 3 + 5
    assert "43000" not in json.dumps(recs)


@pytest.mark.parametrize("word", ["LAGOON", "bldg", "Building"])
def test_south_carolina_an_unknown_structure_word_fails_the_read(word):
    with pytest.raises(base.UnknownWord):
        sc(facilities=fac_rows(change={3: {"STRUCTURE": word}}))
    with pytest.raises(base.UnknownWord):                # on a row of no published permit too
        sc(facilities=fac_rows(change={17: {"STRUCTURE": word}}))


def test_south_carolina_a_row_with_no_structure_word_gives_no_entry():
    recs = sc(facilities=fac_rows(change={14: {"STRUCTURE": None}}))[0]
    assert recs["ND9900007"]["animals_as_written"] == []


def test_south_carolina_an_operation_word_that_reads_as_a_contact_is_blanked_and_counted():
    before = sc()[2].get(base.CONTACT_NOTE, 0)
    recs, _d, notes, _w = sc(facilities=fac_rows(change={14: {"OPERATION": "HORSE call 555-555-0101"}}))
    assert recs["ND9900007"]["animals_as_written"] == [design(None, 40.0)]
    assert notes[base.CONTACT_NOTE] == before + 1 and "555" not in json.dumps(recs)


@pytest.mark.parametrize("col", ["NPDES", "STRUCTURE", "OPERATION", "DSGNCNT_N"])
def test_south_carolina_a_missing_layer_28_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        sc(facilities=without_column(fac_rows(), col))
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("DSGNCNT_N", "40"), ("NPDES", 9900007), ("OPERATION", 4), ("STRUCTURE", 1)])
def test_south_carolina_a_retyped_layer_28_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        sc(facilities=fac_rows(change={14: {col: value}}))
    assert e.value.kind == "columns"


def test_south_carolina_the_design_counts_do_not_depend_on_row_order_and_no_layer_28_reads_no_animals():
    one = sc_sites(facilities=fac_rows())
    two = sc_sites(list(reversed(asked(SC_ROWS, SC, "OBJECTID"))), list(reversed(fac_rows())))
    assert one == two
    recs = SC.build(asked(SC_ROWS, SC, "OBJECTID"), AT)[0]
    assert all(r["animals_as_written"] == [] for r in recs)


def test_south_carolina_the_points_and_family_stay_layer_17s():
    with_counts = sc()[0]
    without = {SC_NUMBER[r["source_key"]]: r for r in SC.build(asked(SC_ROWS, SC, "OBJECTID"), AT)[0]}
    for k, r in with_counts.items():
        assert (r["lat"], r["lon"], r["point_basis"], r["norm"]) == (without[k]["lat"], without[k]["lon"],
                                                                     without[k]["point_basis"], without[k]["norm"])


def test_south_carolina_a_whole_run_reads_layer_28_after_layer_17_and_a_layer_28_fault_keeps_the_last_good(tmp_path):
    fac = facilities(page=10)
    web = Layer(SC_ROWS, SC_LAYER, facilities=fac)
    e = run(SC, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["requests"] == 2 + 2 + 1 + 2
    assert [urlsplit(u).path.rsplit("/MapServer/", 1)[1] for u in web.calls] == [
        "17", "28", "17/query", "17/query", "28/query", "28/query", "28/query"]
    assert e["last_run"]["notes"][SC.WITH_COUNT] == 7

    class Miscount(Layer):
        def __call__(self, url, **kw):
            if "returnCountOnly=true" in url:
                return response(url, {"count": len(self.rows) + 1})
            return super().__call__(url, **kw)

    class Short(Layer):
        def __call__(self, url, **kw):
            r = super().__call__(url, **kw)
            if "resultOffset=10" in url:
                d = json.loads(r.content)
                d["features"] = d["features"][:-1]
                return response(url, d)
            return r
    for i, bad in enumerate((Miscount(SC_FAC_ROWS, SC_FAC_LAYER, page=10), Short(SC_FAC_ROWS, SC_FAC_LAYER, page=10))):
        e2 = run(SC, Layer(SC_ROWS, SC_LAYER, facilities=bad), tmp_path, f"2026-12-2{9 - i}T07:41:00Z")
        assert e2["failure"]["kind"] in ("count_mismatch", "page_short") and e2["last_good"] == e["last_good"]


# ------------------------------------------------------------------ Nebraska

def test_nebraska_reads_every_row():
    recs, dropped, notes, withheld = ne()
    assert len(recs) == len(NE_ROWS) == 6 and dropped == {} and notes == {} and withheld == []


NE_STATUS = {"99001": ("Active", "in_force"), "99003": ("Inactive", "not_in_force"),
             "99005": ("Inactive", "not_in_force"), "999": ("Active", "in_force")}


@pytest.mark.parametrize("key", sorted(NE_STATUS))
def test_nebraska_status_maps_as_written_out_here(key):
    r = ne()[0][key]
    assert (r["status_as_written"], r["norm"]["status"]) == NE_STATUS[key]


def test_nebraska_an_unknown_status_word_fails_the_read():
    with pytest.raises(base.UnknownWord):
        ne(with_row(asked(NE_ROWS, NE, "OID"), 99002, "FACILITY_ID", ACTIVITY_STATUS="Pending"))


def test_nebraska_the_class_is_carried_once_as_written_without_the_layers_padding():
    recs = ne()[0]
    assert {k: (r["size_as_written"], r["norm"]["class_as_listed"]) for k, r in recs.items()} == {
        "99001": (None, "Large"), "99002": (None, "Medium"), "99003": (None, "Small"),
        "99004": (None, "Class I"), "99005": (None, None), "999": (None, "Class II")}


def test_nebraska_text_and_point_are_the_facilitys_own_and_no_animals_are_made():
    r = ne()[0]["99001"]
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"],
            r["county_as_written"]) == ("Example Feedyard", "99999 Example Road", "location", "Exampleburg", "Example")
    assert (r["lat"], r["lon"], r["point_basis"]) == (41.10001, -99.10001, "not_stated")
    assert r["animals_as_written"] == [] and r["permits"] == [] and r["norm"]["family"] == "not_stated"
    blank = ne()[0]["99005"]
    assert blank["address_as_written"] is None and blank["address_basis"] is None


def test_nebraska_the_zip_code_and_state_are_never_asked_for(tmp_path):
    web = Layer(NE_ROWS, NE_LAYER, page=4)
    e = run(NE, web, tmp_path)
    assert e["failure"] is None and e["last_good"]["count"] == 6
    assert len(web.calls) == 1 + 1 + 2                # description, count, two pages of four
    asked_for = set(parse_qs(urlsplit(web.calls[2]).query)["outFields"][0].split(","))
    assert asked_for == {"OID", *NE.COLUMNS} and "FACILITY_ZIPCODE" not in asked_for
    assert "68999-0001" not in (tmp_path / "ne-dwee-lwc.json").read_text()


@pytest.mark.parametrize("key", [None, 0, -5, 1_000_000_000])
def test_nebraska_a_key_outside_its_pattern_is_not_published(key):
    recs, dropped, _, _ = ne(with_row(asked(NE_ROWS, NE, "OID"), 99002, "FACILITY_ID", FACILITY_ID=key))
    assert "99002" not in recs and dropped == {"key outside its pattern": 1}


def test_nebraska_rows_of_one_facility_that_differ_are_not_published_and_agreeing_rows_fold():
    rows = asked(NE_ROWS, NE, "OID")
    a = next(x for x in rows if x["FACILITY_ID"] == 99002)
    recs, _, notes, withheld = ne(rows + [dict(a, OID=60)])
    assert "99002" in recs and notes == {"rows folded into another row's operation": 1}
    recs, dropped, _, withheld = ne(rows + [dict(a, OID=60, ACTIVITY_STATUS="Inactive")])
    assert "99002" not in recs and withheld == ["99002"] and dropped == {"rows of one facility id that disagree": 2}


@pytest.mark.parametrize("col,value", [("LATITUDE", "41.1"), ("FACILITY_ID", "99001"), ("COUNTY", 5)])
def test_nebraska_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        ne(with_row(asked(NE_ROWS, NE, "OID"), 99001, "FACILITY_ID", **{col: value}))
    assert e.value.kind == "columns"


# ------------------------------------------------------------------ every reader of this set

READERS = {"mn": (MN, MN_ROWS, MN_LAYER, "objectid"), "sc": (SC, SC_ROWS, SC_LAYER, "OBJECTID"),
           "ne": (NE, NE_ROWS, NE_LAYER, "OID")}


@pytest.mark.parametrize("reader", sorted(READERS))
def test_ids_and_records_are_stable_across_two_reads_in_a_different_row_order(reader):
    mod, rows, _layer, oid = READERS[reader]
    first = mod.build(asked(rows, mod, oid), AT)
    second = mod.build(list(reversed(asked(rows, mod, oid))), AT)
    key = lambda out: sorted(out[0], key=lambda r: r["operation_id"])
    assert key(first) == key(second) and first[1:] == second[1:]


@pytest.mark.parametrize("reader", sorted(READERS))
def test_every_record_has_every_key_in_order_and_passes_the_check(reader):
    mod, rows, _layer, oid = READERS[reader]
    for r in mod.build(asked(rows, mod, oid), AT)[0]:
        check_operation(r)
        assert [k for k in KEYS if k in r] == list(r)
        assert r["state"] == mod.STATE and r["operation_id"].startswith(mod.SOURCE_ID + ":")


@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_page_cut_short_or_a_count_that_differs_fails_and_keeps_the_last_good(reader, tmp_path):
    mod, rows, layer, _oid = READERS[reader]
    good = run(mod, Layer(rows, layer, page=4, facilities=facilities(reader)), tmp_path)
    assert good["failure"] is None

    class Short(Layer):
        def __call__(self, url, **kw):
            r = super().__call__(url, **kw)
            if "resultOffset=4" in url:
                d = json.loads(r.content)
                d["features"] = d["features"][:-1]
                return response(url, d)
            return r
    e = run(mod, Short(rows, layer, page=4, facilities=facilities(reader)), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"] == good["last_good"]


def test_every_fixture_row_is_invented_and_every_contact_cell_a_dummy():
    for a in MN_ROWS:
        assert a["owner"] == "Example Owner" and a["contact"] == "Example Contact"
        assert a["phone_owner"].startswith("555-555-01") and a["phone_contact"].startswith("555-555-01")
        assert "Example Mail Road" in a["addr_m_owner"] and "Example Mail Road" in a["addr_m_contact"]
        assert a["name"].startswith("Example") and a["county_name"] == "Example"
    for a in SC_ROWS:
        assert a["PrmtPrmt"] == "Example Permittee" and a["SiteName"].startswith("Example")
        assert a["PrmtPrmtNum"].startswith("ND99")
    for a in SC_FAC_ROWS:
        assert a["FACILITY"] == "Example Owner" and a["APPLICATOR"] == "Example Contact"
        assert a["NPDES"] is None or a["NPDES"].startswith("ND99")
    for a in NE_ROWS:
        assert a["FACILITY_NAME"].startswith("Example") and str(a["FACILITY_ID"]).startswith("99")


def test_the_state_boxes_hold_the_new_states():
    assert {MN.STATE, SC.STATE, NE.STATE} <= set(STATE_BOX)
    for st, (lat, lon) in (("SC", (34.0, -81.0)), ("NE", (41.5, -99.5)), ("MN", (46.0, -94.5))):
        w, s, e, n = STATE_BOX[st]
        assert w < lon < e and s < lat < n


def test_blank_contact_cells_blanks_only_text_that_reads_as_a_contact_and_keeps_the_key():
    rows = [{"k": "555-555-0101", "name": "Farm owner@example.org", "town": "Exampletown", "n": 5551234567},
            {"k": "1", "name": "2716 380th Street", "town": "(555) 555-0101", "n": None}]
    out, n = base.blank_contact_cells(rows, ["k", "name", "town", "n"], keep=("k",))
    assert n == 2 and rows[0]["name"] == "Farm owner@example.org"         # the input is never changed
    assert out == [{"k": "555-555-0101", "name": None, "town": "Exampletown", "n": 5551234567},
                   {"k": "1", "name": "2716 380th Street", "town": None, "n": None}]


def test_nebraska_every_point_is_not_stated_the_layers_name_says_nothing_of_what_it_marks():
    assert {r["point_basis"] for r in ne()[0].values()} == {"not_stated"}
    text = (ROOT / "data" / "sources" / "ne-dwee-lwc.yaml").read_text()
    assert "so the point basis is not stated" in text and "read as the facility's site" not in text


# a contact written in any of these forms never reaches a record: through these three readers the cell is blanked
# and counted (operations.base.blank_contact_cells, on operations.schema.reads_as_contact)
CONTACT_FORMS = ["Example Farm owner @ example.org", "Example Farm owner@ example . org",
                 "Example Farm owner (at) example (dot) org", "Example Farm owner(at)example.org",
                 "Example Farm owner [at] example.org", "Example Farm owner at example dot org",
                 "https://example.org/?email=owner%40example.org", "https://example.org/?e=owner%2540example.org",
                 "Example Farm 555-0101", "Example Farm 555.0101", "Example Farm 555 0101 ext. 23",
                 "Example Farm phone 555-0101 ext. 23", "Example Farm tel 5550101", "Example Farm call 5550",
                 "Example Farm fax: (555) 0101", "Example Farm cell # 55501", "Example Farm ext. 23",
                 "Example Farm parcel 1234567890"]
NAME_COLUMN = {"mn": ("name", "item_id", "99002-AREA90003"), "sc": ("SiteName", "OBJECTID", 9),
               "ne": ("FACILITY_NAME", "FACILITY_ID", 99002)}
BUILD = {"mn": lambda rows: mn(rows), "sc": lambda rows: sc(rows), "ne": lambda rows: ne(rows)}
KEY_OF = {"mn": "99002-AREA90003", "sc": "ND9900005", "ne": "99002"}


@pytest.mark.parametrize("form", CONTACT_FORMS)
@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_contact_in_any_form_is_blanked_counted_and_never_reaches_a_record(reader, form):
    mod, rows, _layer, oid = READERS[reader]
    col, field, key = NAME_COLUMN[reader]
    base_rows = asked(rows, mod, oid)
    before = BUILD[reader](base_rows)[2].get(base.CONTACT_NOTE, 0)
    recs, _dropped, notes, _w = BUILD[reader](with_row(base_rows, key, field, **{col: form}))
    r = recs[KEY_OF[reader]]
    assert r["name_as_written"] is None and notes[base.CONTACT_NOTE] == before + 1
    assert form not in json.dumps(recs)


@pytest.mark.parametrize("text", ["Example Farm", "2716 380th Street", "Example Farm at Main St.", "ND9900001",
                                  "Exampletown, SC 29999-1234", "Swine 55-300 pounds", "Class II", "Call Farms",
                                  "Highway 30 and 120th Ave", "Rt 5 Box 12", "12345-AREA67890", "17-AFO-0001"])
def test_text_that_is_not_a_contact_is_kept(text):
    from operations.schema import reads_as_contact
    assert not reads_as_contact(text)


def test_a_ten_digit_run_in_a_name_is_taken_for_a_telephone_number():
    from operations.schema import reads_as_contact
    assert reads_as_contact("Example Farm parcel 1234567890")
    assert "A run of ten digits" in (ROOT / "pipeline" / "operations" / "schema.py").read_text()


UNKNOWN_ON_A_SET_ASIDE_ROW = {
    "mn": ("status_fdlt", {"item_id": None}, {"item_id": "not-a-key"}),
    "sc": ("PrmtRefPrmtStatDescr", {"PrmtPrmtNum": None}, {"PrmtPrmtNum": "nd99"}),
    "ne": ("ACTIVITY_STATUS", {"FACILITY_ID": None}, {"FACILITY_ID": 0})}


@pytest.mark.parametrize("which", [1, 2])
@pytest.mark.parametrize("reader", sorted(READERS))
def test_an_unknown_status_word_on_a_row_with_a_blank_or_invalid_key_stops_the_read(reader, which):
    mod, rows, _layer, oid = READERS[reader]
    status_col, *keys = UNKNOWN_ON_A_SET_ASIDE_ROW[reader]
    good = asked(rows, mod, oid)
    bad = dict(good[0], **keys[which - 1], **{status_col: "New status word", oid: 999})
    with pytest.raises(base.UnknownWord):
        mod.build(good + [bad], AT)
    # the same row with a known word is set aside and counted
    ok = dict(bad, **{status_col: good[0][status_col]})
    assert mod.build(good + [ok], AT)[1]["key outside its pattern"] == 1


@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_repeated_page_or_a_count_that_differs_fails_and_keeps_the_last_good(reader, tmp_path):
    mod, rows, layer, _oid = READERS[reader]
    good = run(mod, Layer(rows, layer, page=4, facilities=facilities(reader)), tmp_path)
    assert good["failure"] is None

    class Repeat(Layer):
        def __call__(self, url, **kw):
            return super().__call__(url.replace("resultOffset=4&", "resultOffset=0&"), **kw)

    class Miscount(Layer):
        def __call__(self, url, **kw):
            if "returnCountOnly=true" in url:
                return response(url, {"count": len(self.rows) + 1})
            return super().__call__(url, **kw)
    e = run(mod, Repeat(rows, layer, page=4, facilities=facilities(reader)), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"] == good["last_good"]
    e = run(mod, Miscount(rows, layer, page=4, facilities=facilities(reader)), tmp_path, "2027-01-05T07:41:00Z")
    assert e["failure"]["kind"] in ("count_mismatch", "page_short") and e["last_good"] == good["last_good"]


# ------------------------------------------------------------------ the shared files

def test_the_three_readers_are_registered_with_their_registry_files_and_registry_rows():
    assert {"mn_mpca_feedlots", "sc_des_livestock", "ne_dwee_lwc"} <= set(base.READERS)
    rows = {r["state"]: r for r in json.loads((ROOT / "data" / "operation-sources.json").read_text())["jurisdictions"]}
    import yaml
    for mod in (MN, SC, NE):
        assert rows[mod.STATE]["status"] == "read" and rows[mod.STATE]["sources"] == [mod.SOURCE_ID]
        assert rows[mod.STATE]["status_text"] is None
        reg = yaml.safe_load((ROOT / "data" / "sources" / f"{mod.SOURCE_ID}.yaml").read_text())
        assert reg["id"] == mod.SOURCE_ID and reg["states"] == [mod.STATE] and reg["url"] == mod.LAYER
        assert "lists_only_current" not in reg            # each list carries inactive operations too


def test_the_workflow_names_every_reader_as_a_source_to_read_by_hand():
    import yaml
    d = yaml.safe_load((ROOT / ".github" / "workflows" / "operations.yml").read_text())
    text = d[True]["workflow_dispatch"]["inputs"]["source"]["description"]
    import importlib
    for name in base.READERS:
        mod = importlib.import_module(f"operations.{name}")
        # a reader read on the Mac's runner (READ_ON) is read by hand there, never named here
        assert (mod.SOURCE_ID in text) is (base.read_on(mod) is None)


def test_the_source_files_state_each_status_table():
    for mod, words in ((MN, ("active -> in force", "inactive -> not in force")),
                       (NE, ("Active -> in force", "Inactive -> not in force")),
                       (SC, ("In Effect, Extended, Termination in Process -> in force", "Stayed, In Process -> not stated",
                             "Closed, Terminated, Superseded, Not Issued, Expired, Expired (Inactive), Issued (Not In "
                             "Effect) -> not in force"))):
        text = re.sub(r"\s*\n#\s*", " ", (ROOT / "data" / "sources" / f"{mod.SOURCE_ID}.yaml").read_text())
        for w in words:
            assert w in text, (mod.SOURCE_ID, w)
        assert set(mod.STATUS) == {x.strip() for w in words for x in w.split(" -> ")[0].split(", ")}


# ------------------------------------------------------------------ further contact forms; rows compared as written

# two or more blanks between a number's parts, an area code or exchange in parentheses before the four digits, and
# an e-mail address whose dot is a word after an at sign or the word "at"
MORE_FORMS = ["Example Farm 555  0101", "Example Farm 555   0101 ext. 23", "Example Farm (555) 0101",
              "Example Farm (555)0101", "Example Farm owner @ example (dot) org", "Example Farm owner @ example dot org",
              "Example Farm owner at example dot org", "Example Farm owner at example (dot) org"]
# a name that holds a year or a road number is no contact
PINNED_NAMES = ["Farm 1999", "Route 66 Dairy", "County Road 555 Farm", "Example Farm 1999 Road 555",
                "Example Farm at Route 66"]


@pytest.mark.parametrize("form", MORE_FORMS)
@pytest.mark.parametrize("reader", sorted(READERS))
def test_the_further_contact_forms_are_blanked_counted_and_never_reach_a_record(reader, form):
    test_a_contact_in_any_form_is_blanked_counted_and_never_reaches_a_record(reader, form)


@pytest.mark.parametrize("name", PINNED_NAMES)
@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_name_holding_a_year_or_a_road_number_is_kept_as_written(reader, name):
    mod, rows, _layer, oid = READERS[reader]
    col, field, key = NAME_COLUMN[reader]
    before = BUILD[reader](asked(rows, mod, oid))[2].get(base.CONTACT_NOTE, 0)
    recs, _dropped, notes, _w = BUILD[reader](with_row(asked(rows, mod, oid), key, field, **{col: name}))
    assert recs[KEY_OF[reader]]["name_as_written"] == name and notes.get(base.CONTACT_NOTE, 0) == before


def sc_site_names(names: dict):
    """South Carolina's rows with the site name of the given object ids changed."""
    return [dict(a, SiteName=names[a["OBJECTID"]]) if a["OBJECTID"] in names else a for a in asked(SC_ROWS, SC, "OBJECTID")]


def test_south_carolina_a_site_whose_rows_name_different_contacts_is_withheld_never_folded_blank():
    # the dairy's site (rows 6, 7 and 19): two rows name one contact, the third another; blanked, all three would agree
    rows = sc_site_names({6: "Example Dairy owner @ example.org", 7: "Example Dairy owner @ example.org",
                          19: "Other Farm other @ example.org"})
    recs, dropped, notes, withheld = sc_sites(rows)
    assert "-9100000000000000003" not in recs and withheld == ["-9100000000000000003"]
    assert dropped["rows of one site that disagree on the site"] == 3
    assert base.CONTACT_NOTE not in notes                       # nothing of a withheld site is blanked or counted
    out = json.dumps([recs, dropped, notes, withheld])
    assert "example.org" not in out and "Example Dairy" not in out and "Other Farm" not in out


def test_south_carolina_a_site_whose_rows_agree_on_one_contact_is_published_with_the_cell_blank():
    rows = sc_site_names({6: "Example Dairy owner @ example.org", 7: "Example Dairy owner @ example.org",
                          19: "Example Dairy owner @ example.org"})
    recs, _dropped, notes, withheld = sc_sites(rows)
    r = recs["-9100000000000000003"]
    assert r["name_as_written"] is None and notes[base.CONTACT_NOTE] == 3 and withheld == []
    assert "example.org" not in json.dumps(recs)


def test_south_carolina_a_withheld_site_names_nothing_but_its_id_in_the_log(tmp_path):
    rows = [dict(a, SiteName="Other Farm other @ example.org") if a["OBJECTID"] == 19 else a for a in SC_ROWS]
    e = run(SC, Layer(rows, SC_LAYER, facilities=facilities()), tmp_path)
    line = base.log_line(e)
    assert e["failure"] is None and "keys withheld (rows disagree) -9100000000000000003" in line
    assert "example.org" not in line and "Other Farm" not in line and "Example Dairy" not in line
    assert "example.org" not in "".join(p.read_text() for p in tmp_path.iterdir())


@pytest.mark.parametrize("reader", ["mn", "ne"])
def test_rows_of_one_key_naming_different_contacts_are_withheld(reader):
    mod, rows, _layer, oid = READERS[reader]
    col, field, key = NAME_COLUMN[reader]
    rows = asked(rows, mod, oid)
    one = next(a for a in rows if a[field] == key)
    two = dict(one, **{oid: 999, col: "Example Farm other @ example.org"})
    rows = with_row(rows, key, field, **{col: "Example Farm owner @ example.org"}) + [two]
    recs, dropped, notes, withheld = BUILD[reader](rows)
    before = BUILD[reader](asked(READERS[reader][1], mod, oid))[2].get(base.CONTACT_NOTE, 0)
    assert KEY_OF[reader] not in recs and withheld == [KEY_OF[reader]]
    assert notes.get(base.CONTACT_NOTE, 0) == before and "example.org" not in json.dumps([recs, dropped, notes, withheld])
    # the same contact on both rows: one operation, the cell blank, both cells counted
    rows = [dict(a, **{col: "Example Farm owner @ example.org"}) if a[field] == key else a for a in rows]
    recs, dropped, notes, withheld = BUILD[reader](rows)
    assert recs[KEY_OF[reader]]["name_as_written"] is None and notes[base.CONTACT_NOTE] == before + 2
    assert withheld == []


def test_blank_contact_groups_blanks_only_the_groups_given_and_counts_the_cells():
    groups = {"a": [{"k": "a", "name": "Farm owner@example.org"}, {"k": "a", "name": "Farm owner@example.org"}],
              "b": [{"k": "b", "name": "Example Farm"}]}
    out, n = base.blank_contact_groups(groups, ["k", "name"], keep=("k",))
    assert n == 2 and out == {"a": [{"k": "a", "name": None}, {"k": "a", "name": None}],
                              "b": [{"k": "b", "name": "Example Farm"}]}
    assert groups["a"][0]["name"] == "Farm owner@example.org"           # the input is never changed
