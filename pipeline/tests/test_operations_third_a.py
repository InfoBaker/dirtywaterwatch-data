"""The third readers of feeding-operation lists, part a: Florida DEP's animal feeding operations in its wastewater
facility layer, Michigan EGLE's yearly CAFO layer and Missouri DNR's NPDES animal feeding operations, on invented rows
in each layer's own columns and value forms (fixtures/operations/; the layer descriptions are cut to the fixtures'
fields). Every name, place, number, telephone number and e-mail address in them is invented. Expected mappings are
written out here, never read from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_third_a.py -q
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from export.operation_counts import is_drawn
from operations import base, schema
from operations import fl_dep_afo as FL, mi_egle_cafo as MI, mo_dnr_afo as MO
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
SOURCES = Path(__file__).resolve().parents[2] / "data" / "sources"
AT = "2026-12-22T07:41:00Z"
FL_FEATURES = json.loads((FIX / "fl-wafr-afo-rows.json").read_text())
FL_LAYER = json.loads((FIX / "fl-wafr-afo-layer.json").read_text())
MI_ROWS = json.loads((FIX / "mi-cafo-rows.json").read_text())
MI_LAYER = json.loads((FIX / "mi-cafo-layer.json").read_text())
MO_FEATURES = json.loads((FIX / "mo-afo-rows.json").read_text())
MO_LAYER = json.loads((FIX / "mo-afo-layer.json").read_text())
# every value the fixtures carry in a column no reader reads (owners, contacts, staff, mailing addresses)
DUMMIES = ("EXAMPLE_STAFF", "Example Permittee", "1 Example Mail Road", "Mailtown", "Example Owner", "Example Contact",
           "PO Box 99", "5555550101", "100 Example Lane", "Exampletown", "65999", "49999", "49998", "Example District")


@pytest.fixture(autouse=True)
def _boxes_and_direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def with_points(features):
    """A layer's features as the reader holds them: the attributes asked for and the point (X, Y)."""
    out = []
    for f in features:
        g = f["geometry"] or {}
        out.append({**f["attributes"], MO.X: g.get("x"), MO.Y: g.get("y")})
    return out


def asked(rows, mod, oid="OBJECTID", point=False):
    keep = (oid, *mod.COLUMNS, *((MO.X, MO.Y) if point else ()))
    return [{k: a[k] for k in keep} for a in rows]


FL_ROWS = asked(with_points(FL_FEATURES), FL, point=True)
MO_ROWS = asked(with_points(MO_FEATURES), MO, point=True)
MI_ASKED = asked(MI_ROWS, MI)


def keyed(build, rows):
    recs, dropped, notes, withheld = build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def fl(rows=None):
    return keyed(FL.build, FL_ROWS if rows is None else rows)


def mi(rows=None):
    return keyed(MI.build, MI_ASKED if rows is None else rows)


def mo(rows=None):
    return keyed(MO.build, MO_ROWS if rows is None else rows)


def with_row(rows, field, key, **change):
    return [dict(a, **change) if a[field] == key else a for a in rows]


def response(url: str, obj, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, json.dumps(obj).encode(), True
    r.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
    return r


class Layer:
    """An ArcGIS layer answering its description, the count and offset pages of the fixture rows (features with a
    geometry, or attributes alone), with only the columns asked for and the geometry only when asked for."""

    def __init__(self, rows, layer, page=None, sr=4326, ignore_fields=False):
        self.layer = dict(layer, **({"maxRecordCount": page} if page else {}))
        feats = [r if "attributes" in r else {"attributes": r, "geometry": None} for r in rows]
        self.feats = sorted(feats, key=lambda f: f["attributes"]["OBJECTID"])
        self.fields = {f["name"]: f for f in layer["fields"]}
        self.sr, self.ignore_fields, self.calls = sr, ignore_fields, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, self.layer)
        if q.get("returnCountOnly") == "true":
            return response(url, {"count": len(self.feats)})
        assert q["orderByFields"] == "OBJECTID ASC"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = list(self.feats[0]["attributes"]) if self.ignore_fields else q["outFields"].split(",")
        page = []
        for f in self.feats[off:off + n]:
            feat = {"attributes": {k: f["attributes"][k] for k in want}}
            if q.get("returnGeometry") == "true" and f["geometry"] is not None:
                feat["geometry"] = f["geometry"]
            page.append(feat)
        body = {"fields": [self.fields[k] for k in want], "features": page}
        if q.get("returnGeometry") == "true":
            body["spatialReference"] = {"wkid": self.sr}
        return response(url, body)


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


def saved(mod, state: Path) -> dict:
    return json.loads((state / f"{mod.SOURCE_ID}.json").read_text())


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ------------------------------------------------------------------ Florida

FL_STATUS = {"A": ("Active", "in_force"), "X": ("Active Unpermitted Discharge", "in_force"),
             "N": ("Active Permit not Required", "in_force"), "T": ("Permitted but not operating", "not_stated"),
             "U": ("Under Construction", "not_stated"), "C": ("Closed But Monitored", "not_in_force"),
             "P": ("Plugged and Abandoned (UIC)", "not_in_force")}


def test_florida_reads_every_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = fl()
    assert sorted(recs) == [f"FLA99000{i}" for i in range(1, 9)]
    assert dropped == {} and withheld == []
    assert notes == {"points the list gives as a ZIP code centroid (not mapped)": 1,
                     "method codes the list does not define": 1, "proximity codes the list does not define": 7,
                     "NPDES codes the list does not define": 1, "record links not of the fixed form": 1,
                     "placeholders left blank": 1, "operations without a point": 2,
                     "points outside the state's box": 1}


@pytest.mark.parametrize("code", sorted(FL_STATUS))
def test_florida_every_status_code_is_deps_words_and_maps_as_written_out_here(code):
    recs, *_ = fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990001", FACILITY_STATUS=code))
    words, status = FL_STATUS[code]
    assert recs["FLA990001"]["status_as_written"] == words and recs["FLA990001"]["norm"]["status"] == status


@pytest.mark.parametrize("code", ["Z", "a", "", None, "Active"])
def test_florida_a_status_code_dep_does_not_define_stops_the_read(code):
    with pytest.raises(base.UnknownWord):
        fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990002", FACILITY_STATUS=code))


@pytest.mark.parametrize("key", ["", "12", "owner@example.org"])
def test_florida_an_unknown_status_code_on_a_row_with_a_blank_or_invalid_key_stops_the_read(key):
    rows = with_row(FL_ROWS, "FACILITY_ID", "FLA990002", FACILITY_STATUS="Z")
    with pytest.raises(base.UnknownWord):
        fl(with_row(rows, "FACILITY_ID", "FLA990002", FACILITY_ID=key))


@pytest.mark.parametrize("ftype", ["IW", "DW", "afo", None])
def test_florida_a_type_other_than_the_two_feeding_types_stops_the_read(ftype):
    with pytest.raises(base.UnknownWord):
        fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990001", FACILITY_TYPE=ftype))


def test_florida_types_are_deps_words():
    recs, *_ = fl()
    assert recs["FLA990001"]["type_as_written"] == "Concentrated Animal Feeding Operation"
    assert recs["FLA990002"]["type_as_written"] == "Animal Feeding Operation"


def test_florida_text_is_the_sources_own_with_no_address_or_town_and_a_placeholder_county_left_blank():
    recs, *_ = fl()
    r = recs["FLA990002"]
    assert r["name_as_written"] == "Example Poultry Farm" and r["county_as_written"] == "Example"
    assert all(x["address_as_written"] is None and x["town_as_written"] is None for x in recs.values())
    assert recs["FLA990006"]["county_as_written"] is None
    assert r["animals_as_written"] == [] and r["norm"]["family"] == "not_stated"
    assert r["link_ids"] == {"facility_id": "FLA990002"} and r["norm"]["class_as_listed"] is None


def test_florida_points_by_method_a_zip_centroid_is_no_point_and_undefined_codes_are_kept_as_written():
    recs, *_ = fl()
    r1 = recs["FLA990001"]
    assert (r1["lat"], r1["lon"], r1["point_basis"]) == (29.50101, -82.50101, "not_stated")
    assert r1["point_words"] == "CENTR" and r1["point_method_as_written"] == "Digital Aerial Photography"
    r2 = recs["FLA990002"]
    assert r2["point_basis"] == "address_match" and r2["point_method_as_written"] == "Address Matching"
    r3 = recs["FLA990003"]                     # ZIPC: the list itself says the point is a ZIP code centroid
    assert r3["lat"] is None and r3["lon"] is None and r3["point_basis"] == "none"
    assert r3["point_method_as_written"] == "Zip Code Centroid" and "point_not_a_coordinate" not in r3
    r4 = recs["FLA990004"]                     # UNKN: a method code DEP's table does not define
    assert r4["point_basis"] == "not_stated" and r4["point_method_as_written"] == "UNKN" and r4["lat"] is not None
    r7 = recs["FLA990007"]
    assert r7["point_outside_box"] is True and (r7["lat"], r7["lon"]) == (32.5, -86.0)
    r8 = recs["FLA990008"]
    assert r8["lat"] is None and r8["point_basis"] == "none"


@pytest.mark.parametrize("method,basis,words", [("AGPS", "not_stated", "Autonomous GPS"),
                                                ("GGPS", "not_stated",
                                                 "Geodetic Quality Global Positioning System (GPS)"),
                                                ("UNVR", "not_stated", "Unverified"),
                                                ("ZIP4", "not_stated", "ZIP4"), (None, "not_stated", None),
                                                ("ADDM", "address_match", "Address Matching")])
def test_florida_each_method_code_gives_its_basis_and_its_words(method, basis, words):
    recs, *_ = fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990001", CMCD_COORDINATE_METHOD_ID=method))
    r = recs["FLA990001"]
    assert r["point_basis"] == basis and r.get("point_method_as_written") == words


@pytest.mark.parametrize("value", ["850-555-0101", "gis@example.org"])
def test_florida_a_method_code_that_reads_as_contact_text_is_blanked_and_counted(value):
    recs, _d, notes, _w = fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990001", CMCD_COORDINATE_METHOD_ID=value))
    r = recs["FLA990001"]
    assert r["point_basis"] == "not_stated" and "point_method_as_written" not in r and r["lat"] is not None
    assert notes[base.CONTACT_NOTE] == 1 and value not in json.dumps(list(recs.values()))


def test_florida_a_record_link_is_kept_only_in_its_fixed_form_for_the_rows_own_id():
    recs, *_ = fl()
    assert recs["FLA990001"]["record_url"] == (
        "https://prodenv.dep.state.fl.us/DepNexus/public/facilitysearch?pagination=true&facility.id=FLA990001")
    assert recs["FLA990005"]["record_url"] is None          # its link names another facility
    for link in ("http://prodenv.dep.state.fl.us/DepNexus/public/facilitysearch?pagination=true&facility.id=FLA990002",
                 "https://example.org/?facility.id=FLA990002", "", None):
        recs, *_ = fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990002", DOCUMENTS=link))
        assert recs["FLA990002"]["record_url"] is None


def test_florida_npdes_y_is_a_permit_entry_in_deps_words_and_n_or_another_code_adds_none():
    recs, *_ = fl()
    assert recs["FLA990001"]["permits"] == [{"kind_as_written": "National Pollution Discharge Elimination System"}]
    assert recs["FLA990002"]["permits"] == [] and recs["FLA990005"]["permits"] == []


def test_florida_drawn_are_the_active_codes_with_a_point():
    recs, *_ = fl()
    assert sorted(k for k, r in recs.items() if is_drawn(r)) == ["FLA990001", "FLA990002", "FLA990006"]


@pytest.mark.parametrize("key", ["FLA99000", "FLA9900011", "fla990001", "XXA990001", "owner@example.org",
                                 "850-555-0101", ""])
def test_florida_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, *_ = fl(with_row(FL_ROWS, "FACILITY_ID", "FLA990004", FACILITY_ID=key))
    assert "FLA990004" not in recs and dropped == {"key outside its pattern": 1}


def test_florida_rows_of_one_id_that_agree_are_one_and_rows_that_differ_are_withheld():
    twin = dict(FL_ROWS[0], OBJECTID=99)
    recs, dropped, notes, withheld = fl(FL_ROWS + [twin])
    assert len(recs) == 8 and notes["rows folded into another row's operation"] == 1
    recs, dropped, notes, withheld = fl(FL_ROWS + [dict(twin, FACILITY_NAME="Another Farm")])
    assert "FLA990001" not in recs and withheld == ["FLA990001"]
    assert dropped == {"rows of one facility id that disagree": 2}


@pytest.mark.parametrize("col", sorted(FL.COLUMNS))
def test_florida_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        fl([{k: v for k, v in a.items() if k != col} for a in FL_ROWS])
    assert e.value.kind == "columns"


def test_florida_a_whole_run_is_the_description_the_count_and_one_page_with_points_in_degrees(tmp_path):
    web = Layer(FL_FEATURES, FL_LAYER)
    e = run(FL, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and e["last_run"]["requests"] == 3
    assert e["last_run"]["rows_read"] == 8 and e["last_run"]["count"] == 8
    q = {k: v[0] for k, v in parse_qs(urlsplit(web.calls[2]).query).items()}
    assert q["where"] == "FACILITY_TYPE IN ('AFO','CFO')" and q["returnGeometry"] == "true" and q["outSR"] == "4326"
    assert q["outFields"].split(",") == ["OBJECTID", *FL.COLUMNS]
    doc = saved(FL, tmp_path)
    assert not any(d in s for s in strings(doc) for d in DUMMIES)


def test_florida_points_in_another_reference_fail_the_read_and_keep_the_last_good(tmp_path):
    run(FL, Layer(FL_FEATURES, FL_LAYER), tmp_path)
    e = run(FL, Layer(FL_FEATURES, FL_LAYER, sr=3086), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "malformed" and e["last_good"]["count"] == 8


# ------------------------------------------------------------------ Michigan

MI_STATUS = {"In Effect": "in_force", "Extended": "in_force", "Expired": "not_in_force"}
MI_KINDS = [("MatureDairyCattle", "Mature dairy cattle", "cattle"),
            ("CattleAllExceptMatureDairyCattl", "Cattle other than mature dairy cattle", "cattle"),
            ("VealCalves", "Veal calves", "cattle"), ("SwineOver55lbs", "Swine over 55 pounds", "swine"),
            ("SwineUnder55lbs", "Swine under 55 pounds", "swine"),
            ("ChickensAllExceptLayers", "Chickens other than egg layers", "poultry"),
            ("ChickenLayers", "Egg layer chickens", "poultry"), ("Turkeys", "Turkeys", "poultry"),
            ("Horses", "Horses", "other")]


def test_michigan_reads_every_row_with_what_is_left_out_counted():
    recs, dropped, notes, withheld = mi()
    assert sorted(recs) == ["MI0099002", *[f"MIG99000{i}" for i in (1, 3, 4, 5, 6, 7, 8)]]
    assert dropped == {} and withheld == []
    assert notes == {"placeholders left blank": 2, "operations without a point": 1, "points outside the state's box": 1}


@pytest.mark.parametrize("word", sorted(MI_STATUS))
def test_michigan_every_status_word_maps_as_written_out_here(word):
    recs, *_ = mi(with_row(MI_ASKED, "PermitNumber", "MIG990001", PermitStatus=word))
    r = recs["MIG990001"]
    assert r["status_as_written"] == word and r["norm"]["status"] == MI_STATUS[word]
    assert r["permits"][0]["status_as_written"] == word


@pytest.mark.parametrize("word", ["Terminated", "in effect", "", None])
def test_michigan_an_unknown_status_word_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        mi(with_row(MI_ASKED, "PermitNumber", "MIG990003", PermitStatus=word))


def test_michigan_the_site_address_town_and_county_are_the_sites_and_placeholders_and_a_box_are_no_place():
    recs, *_ = mi()
    r = recs["MIG990001"]
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"], r["county_as_written"]) == \
        ("100 Example Road", "location", "Exampleville", "Example")
    r4 = recs["MIG990004"]                     # "Address Unknown" and "Unknown"
    assert r4["address_as_written"] is None and r4["address_basis"] is None and r4["town_as_written"] is None
    r5 = recs["MIG990005"]                     # a post office box: the town and county stay
    assert r5["address_as_written"] is None and r5["address_basis"] is None and r5["town_as_written"] == "Exampleville"


@pytest.mark.parametrize("word", ["Address Unknown", "UNKNOWN", "TBD", "N/A", "Not Available", "None", " unknown "])
def test_michigan_every_placeholder_is_no_address_and_no_town(word):
    recs, _d, notes, _w = mi(with_row(MI_ASKED, "PermitNumber", "MIG990001", SiteAddress=word, SiteCity=word))
    r = recs["MIG990001"]
    assert r["address_as_written"] is None and r["town_as_written"] is None and r["address_basis"] is None
    assert notes["placeholders left blank"] == 4


def test_michigan_name_type_permit_dates_and_link():
    recs, *_ = mi()
    r = recs["MI0099002"]
    assert r["name_as_written"] == "Example Hog Farm" and r["type_as_written"] == "Concentrated Animal Feeding Operation"
    assert r["permits"] == [{"number": "MI0099002", "kind_as_written": "NPDES Individual Permit",
                             "status_as_written": "In Effect"}]
    assert recs["MIG990001"]["permits"] == [{"number": "MIG990001", "kind_as_written":
                                             "NPDES Certificate of Coverage under General Permit (COC)",
                                             "type_as_written": "CAFO", "status_as_written": "Extended"}]
    assert r["dates_as_written"] == {"First permit issued": "2017-07-14", "Most recent permit issued": "2017-07-15",
                                     "Most recent permit effective": "2017-07-16",
                                     "Most recent permit expires": "2020-09-13"}
    assert r["link_ids"] == {"npdes_permit": "MI0099002"} and r["record_url"] is None
    assert recs["MIG990005"]["type_as_written"] == "Concentrated Animal Feeding Operation; Construction Site"


def test_michigan_animals_are_the_maximum_number_in_the_report_year_with_each_kind_in_words():
    recs, *_ = mi()
    assert recs["MIG990001"]["animals_as_written"] == [
        {"label": "Maximum number at the site in 2024", "kind": "Mature dairy cattle", "count": 900},
        {"label": "Maximum number at the site in 2024", "kind": "Cattle other than mature dairy cattle", "count": 200}]


@pytest.mark.parametrize("col,kind,family", MI_KINDS)
def test_michigan_one_column_alone_gives_its_own_kind_count_and_family(col, kind, family):
    zero = {c: 0 for c, _k, _f in MI_KINDS}
    recs, *_ = mi(with_row(MI_ASKED, "PermitNumber", "MIG990001", **{**zero, col: 77}))
    r = recs["MIG990001"]
    assert [(a["kind"], a["count"]) for a in r["animals_as_written"]] == [(kind, 77)]
    assert r["norm"]["family"] == family


def test_michigan_family_from_heads_else_from_the_majority_animal_type():
    recs, *_ = mi()
    assert recs["MIG990007"]["norm"]["family"] == "mixed"          # horses and veal calves
    assert recs["MIG990004"]["norm"]["family"] == "mixed"          # no heads; AnimalType "Mixed"
    zero = {c: 0 for c, _k, _f in MI_KINDS}
    recs, *_ = mi(with_row(MI_ASKED, "PermitNumber", "MIG990001", **zero, AnimalType="Swine"))
    assert recs["MIG990001"]["norm"]["family"] == "swine" and recs["MIG990001"]["animals_as_written"] == []
    with pytest.raises(base.UnknownWord):
        mi(with_row(MI_ASKED, "PermitNumber", "MIG990001", AnimalType="Bison"))


def test_michigan_points_are_the_sites_kept_outside_the_box_and_none_without_a_pair():
    recs, *_ = mi()
    assert (recs["MIG990001"]["lat"], recs["MIG990001"]["lon"], recs["MIG990001"]["point_basis"]) == \
        (43.01, -85.01, "site")
    assert recs["MIG990006"]["point_outside_box"] is True
    assert recs["MIG990007"]["lat"] is None and recs["MIG990007"]["point_basis"] == "none"


def test_michigan_drawn_are_permits_in_effect_or_extended_with_a_point():
    recs, *_ = mi()
    assert sorted(k for k, r in recs.items() if is_drawn(r)) == \
        ["MI0099002", "MIG990001", "MIG990004", "MIG990005", "MIG990008"]      # MIG990006 is outside the box


@pytest.mark.parametrize("key", ["MIG99000", "MIG9900011", "MI009900", "mig990001", "owner@example.org",
                                 "517-555-0101", ""])
def test_michigan_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, *_ = mi(with_row(MI_ASKED, "PermitNumber", "MIG990008", PermitNumber=key))
    assert "MIG990008" not in recs and dropped == {"key outside its pattern": 1}


def test_michigan_rows_of_one_permit_that_differ_are_withheld():
    twin = dict(MI_ASKED[0], OBJECTID=99)
    recs, _d, notes, _w = mi(MI_ASKED + [twin])
    assert "MIG990001" in recs and notes["rows folded into another row's operation"] == 1
    recs, dropped, _n, withheld = mi(MI_ASKED + [dict(twin, Latitude=43.5)])
    assert "MIG990001" not in recs and withheld == ["MIG990001"] and dropped == {"rows of one permit that disagree": 2}


@pytest.mark.parametrize("col", sorted(MI.COLUMNS))
def test_michigan_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        mi([{k: v for k, v in a.items() if k != col} for a in MI_ASKED])
    assert e.value.kind == "columns"


def test_michigan_a_whole_run_asks_only_for_its_columns_so_the_permittees_are_never_fetched(tmp_path):
    web = Layer(MI_ROWS, MI_LAYER)
    e = run(MI, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["requests"] == 3 and e["last_run"]["count"] == 8
    assert e["last_run"]["addresses_left_out"] == ["mi-egle-cafo:MIG990005"]
    q = {k: v[0] for k, v in parse_qs(urlsplit(web.calls[2]).query).items()}
    assert not any(c.startswith("Permittee") for c in q["outFields"].split(","))
    assert not any(d in s for s in strings(saved(MI, tmp_path)) for d in DUMMIES)


def test_michigan_a_server_that_answers_every_column_fails_the_read(tmp_path):
    e = run(MI, Layer(MI_ROWS, MI_LAYER, ignore_fields=True), tmp_path)
    assert e["failure"]["kind"] == "columns" and e["last_good"] is None


def test_michigan_reads_pages_and_a_page_fault_keeps_the_last_good(tmp_path):
    e = run(MI, Layer(MI_ROWS, MI_LAYER, page=3), tmp_path)
    assert e["failure"] is None and e["last_run"]["requests"] == 5
    short = Layer(MI_ROWS, MI_LAYER, page=3)
    short.feats = short.feats[:7]
    short_count = short.__call__

    def lying(url, **kw):            # states 8, serves 7
        r = short_count(url, **kw)
        if "returnCountOnly" in url:
            return response(url, {"count": 8})
        return r
    e = run(MI, lying, tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"]["count"] == 8


# ------------------------------------------------------------------ Missouri

MO_KINDS = [("BEEF", "Beef cattle, feeder cows or cow-calf pairs", "cattle"), ("DAIRY", "Mature dairy cows", "cattle"),
            ("BROILERS", "Broilers, pullets or turkey poults on dry litter", "poultry"),
            ("LAYERS", "Laying hens or broilers on a wet system", "poultry"), ("PULLETS", "Pullets", "poultry"),
            ("TURKEYS", "Turkeys in the growout phase", "poultry"), ("SW_OVR_55", "Swine over 55 pounds", "swine"),
            ("SW_UND_55", "Swine under 55 pounds", "swine"), ("GOAT", "Sheep, lambs or goats", "other"),
            ("HORSE", "Horses", "other")]


def test_missouri_one_operation_a_permit_at_its_primary_feature_with_the_other_features_counted():
    recs, dropped, notes, withheld = mo()
    assert sorted(recs) == ["MO0099902", "MOG019901", "MOGS19903", "MOGS19904", "MOGS19905", "MOGS19906",
                            "MOGS19907"]
    assert withheld == ["MOGS19908"]
    assert dropped == {"features other than the permit's primary feature (Land Application Site)": 1,
                       "features other than the permit's primary feature (Outfall)": 1,
                       "features other than the permit's primary feature (Other)": 1,
                       "permits with no primary feature": 2}
    assert notes == {"placeholders left blank": 1, "operations without a point": 1,
                     "points outside the state's box": 1, "reference words outside the table": 1,
                     "method words outside the table": 1}


@pytest.mark.parametrize("value", ["555-0101", "Call 555 0101", "Lagoon"])
def test_missouri_counts_a_feature_type_outside_the_layers_words_under_one_fixed_label(value):
    recs, dropped, *_ = mo(with_row(MO_ROWS, "OBJECTID", 3, PF_TYPE=value))
    assert sorted(recs) == ["MO0099902", "MOG019901", "MOGS19903", "MOGS19904", "MOGS19905", "MOGS19906",
                            "MOGS19907"]
    assert dropped["features other than the permit's primary feature (another feature type)"] == 1
    assert "features other than the permit's primary feature (Outfall)" not in dropped
    assert not any(value in why for why in dropped)
    assert set(MO.FEATURE_TYPES) == {"Land Application Site", "Other", "Outfall"}


@pytest.mark.parametrize("word,status", [("Effective", "in_force"), ("Expired", "not_in_force")])
def test_missouri_every_status_word_maps_as_written_out_here(word, status):
    recs, *_ = mo(with_row(MO_ROWS, "PERMIT_ID", "MOG019901", STATUS=word))
    r = recs["MOG019901"]
    assert r["status_as_written"] == word and r["norm"]["status"] == status
    assert r["permits"][0]["status_as_written"] == word


@pytest.mark.parametrize("word", ["Active", "effective", "", None])
def test_missouri_an_unknown_status_word_on_any_feature_stops_the_read(word):
    rows = [dict(a, STATUS=word) if a["OBJECTID"] == 3 else a for a in MO_ROWS]      # a non-primary feature
    with pytest.raises(base.UnknownWord):
        mo(rows)


@pytest.mark.parametrize("word", ["GP", "site", None])
def test_missouri_an_unknown_permit_type_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        mo(with_row(MO_ROWS, "PERMIT_ID", "MOGS19904", P_TYPE=word))


def mo_method(ref, method):
    return f"Place Coordinates Were Established: {ref}; Method Used to Determine Coordinates: {method}"


def test_missouri_the_point_is_the_primary_features_and_its_basis_comes_from_the_reference_and_method():
    recs, *_ = mo()
    want = {"MOG019901": ("feature", "Land Application Site", mo_method("Outfall Pipe", "Interpolation from map"),
                          38.501, -92.501),
            "MO0099902": ("site", "Center of Operations",
                          mo_method("Center of Operations", "GPS, Carrier Phase, Static Mode (SA Off)"),
                          38.502, -92.502),
            "MOGS19903": ("feature", "Land Application Site",
                          mo_method("Wastewater Lagoon", "Interpolation from photography"), 38.503, -92.503),
            "MOGS19904": ("not_stated", "Gate Post", mo_method("Gate Post", "Interpolation from map"), 38.504, -92.504),
            "MOGS19905": ("not_stated", "Outfall Pipe", mo_method("Outfall Pipe", "Estimated"), 38.505, -92.505),
            "MOGS19907": ("site", "Center of Facility or Site",
                          mo_method("Center of Facility or Site", "Interpolation from map"), 38.507, -97.0)}
    for key, (basis, words, method, lat, lon) in want.items():
        r = recs[key]
        assert (r["point_basis"], r["point_words"], r["point_method_as_written"], r["lat"], r["lon"]) == \
            (basis, words, method, lat, lon), key
    assert recs["MOGS19907"]["point_outside_box"] is True
    assert recs["MOGS19906"]["lat"] is None and recs["MOGS19906"]["point_basis"] == "none"


@pytest.mark.parametrize("ftype", ["Land Application Site", "Other", "Outfall", "Receiving Water Monitoring",
                                   "Storm Water Outfall"])
def test_missouri_a_feature_point_is_named_by_the_features_own_type_not_by_where_its_coordinates_were_set(ftype):
    recs, _d, notes, _w = mo(with_row(MO_ROWS, "OBJECTID", 1, PF_TYPE=ftype))
    r = recs["MOG019901"]
    assert (r["point_basis"], r["point_words"]) == ("feature", ftype)
    assert "Outfall Pipe" in r["point_method_as_written"] and "feature types outside the table" not in notes
    assert set(MO.POINT_FEATURE_TYPES) == {"Land Application Site", "Other", "Outfall", "Receiving Water Monitoring",
                                           "Storm Water Outfall"}


@pytest.mark.parametrize("ftype", ["Lagoon", "outfall", "Feed Bunk"])
def test_missouri_a_feature_type_outside_the_layers_words_is_not_stated_kept_and_counted(ftype):
    recs, dropped, notes, _w = mo(with_row(MO_ROWS, "OBJECTID", 1, PF_TYPE=ftype))
    r = recs["MOG019901"]
    assert (r["point_basis"], r["point_words"]) == ("not_stated", ftype)
    assert notes["feature types outside the table"] == 1
    assert not any(ftype in why for why in (*dropped, *notes))


def test_missouri_a_feature_with_no_type_or_a_contact_in_its_type_has_no_word():
    for value in (None, "Call 573-555-0101"):
        recs, _d, notes, _w = mo(with_row(MO_ROWS, "OBJECTID", 1, PF_TYPE=value))
        r = recs["MOG019901"]
        assert (r["point_basis"], r["point_words"]) == ("feature", None), value
        assert "feature types outside the table" not in notes
    # a site's point keeps the reference words whatever the feature's type
    recs, *_ = mo(with_row(MO_ROWS, "OBJECTID", 4, PF_TYPE="Lagoon"))
    assert (recs["MO0099902"]["point_basis"], recs["MO0099902"]["point_words"]) == ("site", "Center of Operations")


MO_LABEL = "Total number of animals for the permitted feature"


def test_missouri_animals_are_every_features_numbers_with_dnrs_label_a_repeat_said_once_and_no_total_made():
    recs, *_ = mo()
    r = recs["MOG019901"]          # feature 002 repeats 001's herd; feature 003 lists 9,000 swine under 55 pounds
    assert r["animals_as_written"] == [
        {"label": MO_LABEL, "kind": "Swine over 55 pounds", "count": 3000},
        {"label": MO_LABEL, "kind": "Swine under 55 pounds", "count": 2000},
        {"label": MO_LABEL, "kind": "Swine under 55 pounds", "count": 9000}]
    assert r["animal_units_as_written"] == 1400
    assert recs["MOGS19905"]["animals_as_written"] == [] and recs["MOGS19905"]["animal_units_as_written"] is None
    assert recs["MOGS19905"]["norm"]["family"] == "not_stated"
    assert recs["MOGS19906"]["norm"]["family"] == "other" and recs["MOGS19907"]["norm"]["family"] == "poultry"


def test_missouri_the_primary_features_animals_come_first_then_the_others_by_dnrs_feature_number():
    zero = {c: 0 for c, _k, _f in MO_KINDS}
    rows = with_row(MO_ROWS, "OBJECTID", 2, **{**zero, "BEEF": 40, "P_FEAT_ID": "009"})
    rows = with_row(rows, "OBJECTID", 3, **{**zero, "DAIRY": 50, "P_FEAT_ID": "004"})
    r = mo(rows)[0]["MOG019901"]
    assert [(a["kind"], a["count"]) for a in r["animals_as_written"]] == [
        ("Swine over 55 pounds", 3000), ("Swine under 55 pounds", 2000), ("Mature dairy cows", 50),
        ("Beef cattle, feeder cows or cow-calf pairs", 40)]
    assert r["norm"]["family"] == "mixed"
    assert mo(list(reversed(rows)))[0]["MOG019901"] == r


def test_missouri_a_primary_feature_with_no_animals_shows_the_other_features():
    zero = {c: 0 for c, _k, _f in MO_KINDS}
    other = dict(next(a for a in MO_ROWS if a["OBJECTID"] == 8), OBJECTID=99, PRIMARY_PF="N", PF_TYPE="Other",
                 P_FEAT_ID="002", **{**zero, "SW_OVR_55": 7000})
    recs, dropped, *_ = mo([*MO_ROWS, other])
    r = recs["MOGS19905"]
    assert r["animals_as_written"] == [{"label": MO_LABEL, "kind": "Swine over 55 pounds", "count": 7000}]
    assert r["norm"]["family"] == "swine" and r["animal_units_as_written"] is None
    assert r["lat"] == 38.505                                         # still drawn at its primary feature
    assert dropped["features other than the permit's primary feature (Other)"] == 2


@pytest.mark.parametrize("col,kind,family", MO_KINDS)
def test_missouri_one_column_alone_gives_its_own_kind_count_and_family(col, kind, family):
    zero = {c: 0 for c, _k, _f in MO_KINDS}
    rows = [dict(a, **{**zero, col: 77}) if a["PERMIT_ID"] == "MOGS19904" else a for a in MO_ROWS]
    r = mo(rows)[0]["MOGS19904"]
    assert [(a["kind"], a["count"]) for a in r["animals_as_written"]] == [(kind, 77)]
    assert r["norm"]["family"] == family


def test_missouri_permit_dates_class_receiving_water_and_links():
    recs, *_ = mo()
    r = recs["MO0099902"]
    assert r["name_as_written"] == "Example Broiler Farm" and r["county_as_written"] == "Example"
    assert r["permits"] == [{"number": "MO0099902", "kind_as_written": "NPDES Site Specific",
                             "type_as_written": "Site-Specific CAFO (IA)", "status_as_written": "Effective"}]
    assert recs["MOG019901"]["permits"][0]["kind_as_written"] == "NPDES General Permit Covered Facility (GPCF)"
    assert r["dates_as_written"] == {"Date permit first issued": "2017-07-14", "Date permit issued": "2017-07-15",
                                     "Date permit expires": "2020-09-13"}
    assert r["norm"]["class_as_listed"] == "Class IA" and r["size_as_written"] is None
    assert r["receiving_water_as_written"] == "Tributary to Example Creek"
    assert r["link_ids"] == {"permit": "MO0099902", "npdes_permit": "MO0099902", "modnr_id": "990002"}
    assert recs["MOG019901"]["link_ids"]["npdes_permit"] == "MOG019901"
    assert "npdes_permit" not in recs["MOGS19903"]["link_ids"]       # a state permit's number
    assert all(x["record_url"] is None and x["type_as_written"] is None for x in recs.values())


MO_STATE_GENERAL = "General Operating Permit, State No-Discharge Concentrated Animal Feeding Operation (CAFO)"


def test_missouri_the_permit_kind_follows_the_type_and_the_numbers_series():
    recs, _d, notes, _w = mo()
    kinds = {k: r["permits"][0]["kind_as_written"] for k, r in recs.items()}
    assert kinds == {"MOG019901": "NPDES General Permit Covered Facility (GPCF)", "MO0099902": "NPDES Site Specific",
                     **{k: MO_STATE_GENERAL for k in ("MOGS19903", "MOGS19904", "MOGS19905", "MOGS19906",
                                                     "MOGS19907")}}
    assert not any("NPDES" in kinds[k] for k in kinds if k.startswith("MOGS"))
    assert "permits whose type and number series the kind table does not hold" not in notes


@pytest.mark.parametrize("key,code", [("MOGS19904", "SITE"), ("MO0099902", "GPCF"), ("MOG019901", "SITE")])
def test_missouri_a_type_and_series_the_table_does_not_hold_keeps_the_code_and_is_counted(key, code):
    recs, _d, notes, _w = mo(with_row(MO_ROWS, "PERMIT_ID", key, P_TYPE=code))
    assert recs[key]["permits"][0]["kind_as_written"] == code
    assert notes["permits whose type and number series the kind table does not hold"] == 1


@pytest.mark.parametrize("code,number,npdes", [("GPCF", "MOG019901", True), ("GPCF", "MOGS19903", False),
                                               ("SITE", "MO0099902", True)])
def test_missouri_the_kind_says_npdes_exactly_where_the_number_is_an_npdes_number(code, number, npdes):
    assert set(MO.PERMIT_KIND) == {("GPCF", "MOG0"), ("GPCF", "MOGS1"), ("SITE", "MO0")}
    assert ("NPDES" in MO.permit_kind(code, number)) is npdes
    assert bool(MO.NPDES.fullmatch(number)) is npdes
    for (c, ser), words in MO.PERMIT_KIND.items():       # every pair of the table, by a number of its series
        sample = {"MOG0": "MOG012345", "MOGS1": "MOGS12345", "MO0": "MO0123456"}[ser]
        assert ("NPDES" in words) is bool(MO.NPDES.fullmatch(sample)), (c, ser)


def test_missouri_keeps_no_address_or_town_and_a_placeholder_county_is_left_blank():
    recs, *_ = mo()
    assert all(r["address_as_written"] is None and r["town_as_written"] is None for r in recs.values())
    assert recs["MOGS19903"]["county_as_written"] is None


def test_missouri_drawn_are_effective_permits_with_a_point():
    recs, *_ = mo()
    assert sorted(k for k, r in recs.items() if is_drawn(r)) == \
        ["MO0099902", "MOG019901", "MOGS19904", "MOGS19905"]                   # MOGS19907 is outside the box


def test_missouri_a_permit_with_two_primary_features_or_features_that_disagree_is_withheld():
    rows = [dict(a, PRIMARY_PF="Y") if a["OBJECTID"] == 2 else a for a in MO_ROWS]
    recs, dropped, _n, withheld = mo(rows)
    assert "MOG019901" not in recs and "MOG019901" in withheld
    assert dropped["permits with more than one primary feature"] == 3
    for col, value in (("FAC_NAME", "Another Farm"), ("STATUS", "Expired"), ("AFOCLASS", "Class IB"),
                       ("PF_EXPIRE", 1700000000000), ("FAC_COUNTY", "Another")):
        rows = [dict(a, **{col: value}) if a["OBJECTID"] == 3 else a for a in MO_ROWS]
        recs, dropped, _n, withheld = mo(rows)
        assert "MOG019901" not in recs and dropped["rows of one permit that disagree"] == 3, col


def test_missouri_features_that_differ_only_in_their_own_fields_are_one_permit():
    rows = [dict(a, PF_ACTIVE=1, REC_STREAM="Another Creek", HCOLLTEXT="Estimated") if a["OBJECTID"] == 3 else a
            for a in MO_ROWS]
    assert mo(rows)[0]["MOG019901"] == mo()[0]["MOG019901"]


@pytest.mark.parametrize("key", ["MOG01990", "MOGS199031", "MO009990", "mog019901", "owner@example.org",
                                 "573-555-0101", ""])
def test_missouri_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, *_ = mo(with_row(MO_ROWS, "PERMIT_ID", "MOGS19904", PERMIT_ID=key))
    assert "MOGS19904" not in recs and dropped["key outside its pattern"] == 1


@pytest.mark.parametrize("col", sorted(MO.COLUMNS))
def test_missouri_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        mo([{k: v for k, v in a.items() if k != col} for a in MO_ROWS])
    assert e.value.kind == "columns"


def test_missouri_a_whole_run_asks_for_its_columns_and_the_point_in_degrees(tmp_path):
    web = Layer(MO_FEATURES, MO_LAYER)
    e = run(MO, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["requests"] == 3
    assert e["last_run"]["rows_read"] == 12 and e["last_run"]["count"] == 7
    assert e["withheld_keys"] == ["MOGS19908"]
    q = {k: v[0] for k, v in parse_qs(urlsplit(web.calls[2]).query).items()}
    assert q["outSR"] == "4326" and q["returnGeometry"] == "true"
    asked_cols = q["outFields"].split(",")
    assert not any(c.startswith(("OWN_", "CA_")) or c in ("FAC_PHONE", "FAC_ADD1", "FAC_CITY") for c in asked_cols)
    assert not any(d in s for s in strings(saved(MO, tmp_path)) for d in DUMMIES)


def test_missouri_reads_pages_and_each_page_fault_keeps_the_last_good(tmp_path):
    e = run(MO, Layer(MO_FEATURES, MO_LAYER, page=5), tmp_path)
    assert e["failure"] is None and e["last_run"]["requests"] == 5

    def repeat(url, **kw):           # every page is the first page
        return Layer(MO_FEATURES, MO_LAYER, page=5)(re.sub(r"resultOffset=\d+", "resultOffset=0", url), **kw)
    e = run(MO, repeat, tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"]["count"] == 7
    web = Layer(MO_FEATURES, MO_LAYER, page=5)
    inner = web.__call__

    def one_more(url, **kw):
        return response(url, {"count": 13}) if "returnCountOnly" in url else inner(url, **kw)
    e = run(MO, one_more, tmp_path, "2026-12-30T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"]["count"] == 7


def test_missouri_a_page_without_its_reference_or_with_a_column_not_asked_for_fails(tmp_path):
    def no_reference(url, **kw):
        r = Layer(MO_FEATURES, MO_LAYER)(url, **kw)
        body = json.loads(r._content)
        body.pop("spatialReference", None)
        return response(url, body)
    assert run(MO, no_reference, tmp_path)["failure"]["kind"] == "malformed"
    assert run(MO, Layer(MO_FEATURES, MO_LAYER, ignore_fields=True), tmp_path)["failure"]["kind"] == "columns"


def test_a_geometry_that_is_no_number_is_no_point(tmp_path):
    feats = copy.deepcopy(MO_FEATURES)
    feats[0]["geometry"] = {"x": "NaN", "y": 38.5}
    run(MO, Layer(feats, MO_LAYER), tmp_path)
    r = {o["source_key"]: o for o in saved(MO, tmp_path)["operations"]}["MOG019901"]
    assert r["lat"] is None and r["point_basis"] == "none"


# ------------------------------------------------------------------ all three

READERS = {"fl": (fl, FL_ROWS, "FACILITY_ID", "FLA990001", "FACILITY_NAME"),
           "mi": (mi, MI_ASKED, "PermitNumber", "MIG990001", "SiteName"),
           "mo": (mo, MO_ROWS, "PERMIT_ID", "MOG019901", "FAC_NAME")}


@pytest.mark.parametrize("reader", sorted(READERS))
def test_ids_and_records_are_stable_across_two_reads_in_a_different_row_order(reader):
    build, rows, *_ = READERS[reader]
    assert build(rows)[0] == build(list(reversed(rows)))[0]


@pytest.mark.parametrize("reader", sorted(READERS))
def test_every_record_has_every_required_key_in_order_and_passes_the_check(reader):
    build, rows, *_ = READERS[reader]
    for r in build(rows)[0].values():
        assert [k for k in KEYS if k in r] == list(r)
        check_operation(r)
        assert r["operation_id"] == f"{r['source_id']}:{r['source_key']}"


@pytest.mark.parametrize("value", ["Example Farm 3175550101", "Example Farm (317) 555-0101", "Example Farm 555-0101",
                                   "Example Farm owner@example.org", "Example Farm owner (at) example (dot) org"])
@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_contact_in_the_name_is_blanked_and_counted_and_nothing_else_changes(reader, value):
    build, rows, field, key, col = READERS[reader]
    before = build(rows)[0]
    recs, _d, notes, _w = build(with_row(rows, field, key, **{col: value}))
    assert recs[key]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 1
    assert value not in json.dumps(recs)
    assert {k: v for k, v in recs[key].items() if k != "name_as_written"} == \
        {k: v for k, v in before[key].items() if k != "name_as_written"}


@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_name_holding_a_year_or_a_road_number_is_kept(reader):
    build, rows, field, key, col = READERS[reader]
    recs = build(with_row(rows, field, key, **{col: "Example Farm 1999 Road 555"}))[0]
    assert recs[key]["name_as_written"] == "Example Farm 1999 Road 555"


@pytest.mark.parametrize("mod", [FL, MI, MO])
def test_the_reader_asks_only_for_the_columns_it_uses_and_none_holds_a_contact(mod):
    contact = re.compile(r"OWN_|CA_|PHONE|Permittee|USERNAME|ADD1|ADD2|_CITY$|ZIP", re.IGNORECASE)
    assert not [c for c in mod.COLUMNS if contact.search(c)]


def test_every_animal_entry_is_words_with_the_three_keys_only():
    code = re.compile(r"[a-z][A-Z]|_")
    for build, rows, *_ in READERS.values():
        for r in build(rows)[0].values():
            for a in r["animals_as_written"]:
                assert set(a) == {"label", "kind", "count"} and isinstance(a["count"], int)
                assert not code.search(a["label"]) and not code.search(a["kind"])


def test_every_fixture_row_is_invented():
    names = [f["attributes"]["FACILITY_NAME"] for f in FL_FEATURES] + [a["SiteName"] for a in MI_ROWS] + \
        [f["attributes"]["FAC_NAME"] for f in MO_FEATURES]
    assert names and all(n.startswith("Example ") for n in names)
    ids = [f["attributes"]["FACILITY_ID"] for f in FL_FEATURES] + [a["PermitNumber"] for a in MI_ROWS] + \
        [f["attributes"]["PERMIT_ID"] for f in MO_FEATURES]
    assert all(re.search(r"99\d{2,4}$", i) for i in ids)
    for path in ("fl-wafr-afo-rows.json", "mi-cafo-rows.json", "mo-afo-rows.json"):
        text = (FIX / path).read_text()
        phones = re.findall(r'"(\d{10})"', text)          # a telephone number written as a text cell
        assert all(p[3:6] == "555" for p in phones), path


SOURCE_FILES = {"fl-dep-afo": ("fl_dep_afo", "FL", "Florida Department of Environmental Protection"),
                "mi-egle-cafo": ("mi_egle_cafo", "MI", "Michigan Department of Environment, Great Lakes, and Energy"),
                "mo-dnr-afo": ("mo_dnr_afo", "MO", "Missouri Department of Natural Resources")}
MACHINE = re.compile(r"\bMac\b|\brunner\b|\bproxy\b|http_fallback|\bmachine\b|\blaptop\b|"
                     r"developer|\bhelper\b|connection (?:is )?reset|\breview|\baudit|\bdecision|\bbrief\b|"
                     r"\bsession\b|\bagent\b|\bowner'?s? (?:call|rule)|/Users/", re.IGNORECASE)


@pytest.mark.parametrize("sid", sorted(SOURCE_FILES))
def test_each_source_file_names_its_reader_state_agency_and_status_table_and_claims_no_current_only_list(sid):
    module, state, agency = SOURCE_FILES[sid]
    text = (SOURCES / f"{sid}.yaml").read_text()
    reg = yaml.safe_load(text)
    assert reg["id"] == sid and reg["states"] == [state] and reg["attribution"] == agency
    assert reg["description"].startswith(f"The {agency}") and "does not record releases" in reg["description"]
    assert f"pipeline/operations/{module}.py" in text and "Status table" in text
    assert "lists_only_current" not in reg and "lists_only_current_basis" not in reg
    mod = {"fl": FL, "mi": MI, "mo": MO}[sid[:2]]
    assert mod.SOURCE_ID == sid and mod.STATE == state and reg["url"] == mod.LAYER


def test_missouri_the_source_is_named_by_dnrs_title_of_the_layer_without_npdes():
    reg = yaml.safe_load((SOURCES / "mo-dnr-afo.yaml").read_text())
    assert reg["name"] == "Missouri DNR Concentrated Animal Feeding Operations"
    assert MO_LAYER["name"] == "Concentrated Animal Feeding Operations"
    assert "NPDES" not in reg["name"] and "federal or state operating permits" in reg["description"]


@pytest.mark.parametrize("sid", sorted(SOURCE_FILES))
def test_the_readers_and_their_source_files_state_the_services_behaviour_only(sid):
    module = SOURCE_FILES[sid][0]
    pipeline = Path(__file__).resolve().parents[1]
    for path in (pipeline / "operations" / f"{module}.py", SOURCES / f"{sid}.yaml"):
        text = path.read_text().replace("machine_readable", "")
        assert not MACHINE.search(text), (path.name, MACHINE.search(text).group(0))
