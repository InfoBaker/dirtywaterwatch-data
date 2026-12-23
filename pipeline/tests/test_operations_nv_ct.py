"""The readers of Nevada's concentrated animal feeding operation permits (NDEP's "BWPC Permits" map layer) and of
Connecticut's milk producer licenses (the state's eLicense credential file on CT Open Data), on invented rows
(fixtures/operations/nv-bwpc-rows.json, nv-bwpc-layer.json, ct-milk-producers-rows.json): every name, number, place
and coordinate in them is invented, and every contact cell a dummy. Expected mappings are written out here, never read
from the readers' own tables.

Run from pipeline/: python -m pytest tests/test_operations_nv_ct.py -q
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

from export import operations as OPS
from operations import base, ct_doag_milk_producers as CT, nv_ndep_bwpc_cafo as NV
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-23T07:41:00Z"
NV_ROWS = json.loads((FIX / "nv-bwpc-rows.json").read_text())
NV_LAYER = json.loads((FIX / "nv-bwpc-layer.json").read_text())
CT_ROWS = json.loads((FIX / "ct-milk-producers-rows.json").read_text())
NO = "PERMIT FOR A CONCENTRATED ANIMAL FEEDING OPERATION THAT DOES NOT DISCHARGE WASTEWATER"
YES = "DISCHARGE OF WASTEWATER FROM A CONCENTRATED ANIMAL FEEDING OPERATION"
# every contact value the fixtures carry in a column neither reader asks for
DUMMIES = ("Example Permittee", "Example Contact", "555-555-01", "Example Mail Road", "Mailtown", "MAILTOWN",
           "example.staff@example.org", "00-0000000", "Example Licensee", "Example Trade Name", "06999")


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield k
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def response(url: str, obj, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, json.dumps(obj).encode(), True
    r.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
    return r


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


# ------------------------------------------------------------------ Nevada: a layer answering the reader's clause

def feeding(a: dict) -> bool:
    """The reader's clause on a fixture row: permit type NVCAFO or a fee type naming a feeding operation."""
    return a["permittype"] == "NVCAFO" or "ANIMAL FEEDING" in (a["permitfeetype"] or "")


class Layer:
    """The layer's description, the count and offset pages of the rows the clause asks for, with only the columns
    asked for (every column, when ignore_fields: a server that ignores outFields)."""

    def __init__(self, rows=None, page=None, ignore_fields=False):
        self.layer = dict(NV_LAYER, **({"maxRecordCount": page} if page else {}))
        self.rows = sorted(NV_ROWS if rows is None else rows, key=lambda a: a["objectid"])
        self.fields = {f["name"]: f for f in NV_LAYER["fields"]}
        self.ignore_fields, self.calls = ignore_fields, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        assert url.startswith(NV.LAYER)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, self.layer)
        assert q["where"] == NV.WHERE
        rows = [a for a in self.rows if feeding(a)]
        if q.get("returnCountOnly") == "true":
            return response(url, {"count": len(rows)})
        assert q["orderByFields"] == "objectid ASC"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = list(rows[0]) if self.ignore_fields else q["outFields"].split(",")
        page = [{k: a[k] for k in want} for a in rows[off:off + n]]
        return response(url, {"fields": [self.fields[k] for k in want], "features": [{"attributes": a} for a in page]})


def nv_asked(rows=None):
    """The rows as the layer answers the reader's query: the clause's rows, the object id and COLUMNS only."""
    return [{k: a[k] for k in ("objectid", *NV.COLUMNS)} for a in (NV_ROWS if rows is None else rows) if feeding(a)]


def nv(rows=None):
    recs, dropped, notes, withheld = NV.build(copy.deepcopy(nv_asked() if rows is None else rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def with_nv(oid, **change):
    return [dict(a, **change) if a["objectid"] == oid else a for a in nv_asked()]


def test_nevada_one_record_a_permit_number_and_the_rows_left_out_counted():
    recs, dropped, notes, withheld = nv()
    assert sorted(recs) == ["NS9990001", "NS9990002", "NS9990003", "NV9990004", "NV9990005", "NV9990006"]
    assert dropped == {"fish hatchery (aquatic animal production)": 1, "key outside its pattern": 1,
                       "rows of permits whose latest rows tie and disagree": 2}
    assert withheld == ["NS9990008"]
    assert notes == {"permit terms folded into another row's operation": 4,
                     "permits whose rows give more than one name or county (the latest row's kept)": 1,
                     "permits whose rows give more than one point (the latest row's kept)": 1,
                     "operations with a federal permit number": 3}


def test_nevada_every_record_has_every_key_in_order_and_passes_the_check():
    for r in nv()[0].values():
        check_operation(r)
        assert [k for k in KEYS if k in r] == list(r)
        assert r["state"] == "NV" and r["operation_id"] == f"nv-ndep-bwpc-cafo:{r['source_key']}"


def test_nevada_the_latest_term_gives_the_record_and_each_term_its_own_line():
    r = nv()[0]["NS9990001"]
    assert (r["name_as_written"], r["address_as_written"], r["address_basis"], r["town_as_written"],
            r["county_as_written"]) == ("EXAMPLE DAIRY", "100 EXAMPLE LANE", "location", "EXAMPLETON", "EXAMPLE")
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"]) == (39.25, -118.75, "not_stated", None)
    assert r["status_as_written"] == "PERMIT ISSUED" and r["norm"] == {"family": "not_stated", "status": "in_force",
                                                                        "class_as_listed": None}
    assert r["permits"] == [
        {"number": "NS9990001", "kind_as_written": YES, "status_as_written": "PERMIT ISSUED",
         "dates_as_written": {"Effective date": "2022-11-01", "Expiration date": "2027-10-31"}},
        {"number": "NS9990001", "kind_as_written": NO, "status_as_written": "PERMIT ISSUED",
         "dates_as_written": {"Effective date": "2016-01-01", "Expiration date": "2020-12-31"}}]
    assert r["dates_as_written"] == {} and r["type_as_written"] is None and r["animals_as_written"] == []
    assert r["record_url"] is None and r["source_updated"] is None and r["link_ids"] == {}


def test_nevada_rows_of_one_effective_date_are_decided_by_the_later_time_stamp():
    r = nv()[0]["NS9990002"]
    assert r["name_as_written"] == "EXAMPLE RENAMED DAIRY FARMS"
    # the two rows of the latest term read the same on every permit line: one line for the term
    assert [p["dates_as_written"]["Effective date"] for p in r["permits"]] == ["2024-03-12", "2015-04-18"]
    # the order the rows arrive in decides nothing
    again = nv(list(reversed(nv_asked())))
    assert again[0] == nv()[0] and again[1:] == nv()[1:]


def test_nevada_latest_rows_that_tie_and_agree_are_one_operation():
    rows = with_nv(14, facility_description="EXAMPLE TIED DAIRY")
    recs, dropped, _notes, withheld = nv(rows)
    assert "NS9990008" in recs and withheld == [] and "rows of permits whose latest rows tie and disagree" not in dropped
    assert len(recs["NS9990008"]["permits"]) == 1


def test_nevada_two_points_keep_the_latest_terms_and_a_route_box_is_no_address():
    r = nv()[0]["NS9990003"]
    assert (r["lat"], r["lon"]) == (38.85, -115.25)
    assert r["address_as_written"] is None and r["address_basis"] is None and r["town_as_written"] == "EXAMPLETON"


def test_nevada_status_is_the_layers_word_and_never_made_from_a_date():
    recs = nv()[0]
    # a term that ended in 2021 and still reads PERMIT ISSUED: in force, its expiration date on its line
    old = recs["NV9990004"]
    assert old["status_as_written"] == "PERMIT ISSUED" and old["norm"]["status"] == "in_force"
    assert old["permits"][0]["dates_as_written"]["Expiration date"] == "2021-05-10"
    gone = recs["NV9990005"]
    assert gone["status_as_written"] == "PERMIT TERMINATED" and gone["norm"]["status"] == "not_in_force"


@pytest.mark.parametrize("field,value", [("descriptivepermitstatus", "PERMIT EXPIRED"),
                                         ("descriptivepermitstatus", "permit issued"),
                                         ("permitfeetype", "OTHER PERMITTED DISCHARGES")])
def test_nevada_a_word_the_reader_does_not_know_fails_the_read(field, value):
    # on a row that would be set aside too (a tied row): every row's words are checked first
    with pytest.raises(base.UnknownWord):
        nv(with_nv(14, **{field: value}))


def test_nevada_only_an_nv_number_is_a_federal_permit_number():
    recs = nv()[0]
    assert {k: r["link_ids"] for k, r in recs.items()} == {
        "NS9990001": {}, "NS9990002": {}, "NS9990003": {}, "NV9990004": {"npdes_permit": "NV9990004"},
        "NV9990005": {"npdes_permit": "NV9990005"}, "NV9990006": {"npdes_permit": "NV9990006"}}


def test_nevada_beside_epas_file_the_list_keeps_its_state_permits_and_what_epa_lacks():
    recs = sorted(nv()[0].values(), key=lambda r: r["operation_id"])
    tally = {}
    kept = OPS.beside_epa_records(recs, {"NV9990004", "NV9990006"}, tally)
    assert [r["source_key"] for r in kept] == ["NS9990001", "NS9990002", "NS9990003", "NV9990005"]
    assert tally == {"no federal permit number": 3, "listed in EPA's file too": 2, "not in EPA's file": 1}


def test_nevada_a_name_holding_a_telephone_number_is_left_blank_and_counted():
    recs, _d, notes, _w = nv(with_nv(10, facility_description="EXAMPLE HORSE CENTER 555-555-0199"))
    assert recs["NV9990006"]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 1


@pytest.mark.parametrize("col", ["facility_description", "permitfeetype", "permiteffdt", "dts", "latitude"])
def test_nevada_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        nv([{k: v for k, v in a.items() if k != col} for a in nv_asked()])
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col,value", [("permiteffdt", "2022-11-01"), ("latitude", "39.25"), ("county", 7)])
def test_nevada_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        nv(with_nv(1, **{col: value}))
    assert e.value.kind == "columns"


def test_nevada_a_whole_run_asks_three_requests_and_never_a_contact_column(tmp_path):
    web = Layer()
    e = run(NV, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (14, 14, 6)
    assert e["last_run"]["requests"] == 3 and len(web.calls) == 3
    asked = parse_qs(urlsplit(web.calls[-1]).query)["outFields"][0].split(",")
    assert asked == ["objectid", *NV.COLUMNS]
    for never in ("businessname", "billingcontactname", "billingcontactphone", "billingaddress", "federaltaxid",
                  "businesscontactname", "businesscontactphone", "businessemail", "facilitycontactname",
                  "facilitycontactphone", "amountdue", "debtcollectionflag", "assignedtouser", "permittypedesc"):
        assert never not in asked
    doc = json.loads((tmp_path / "nv-ndep-bwpc-cafo.json").read_text())
    assert doc["version"] == 1 and doc["source_updated"] is None
    text = json.dumps(doc)
    assert not [d for d in DUMMIES if d in text]
    line = base.log_line(e)
    assert "EXAMPLE" not in line and "keys withheld (rows disagree) NS9990008" in line


def test_nevada_a_server_that_returns_the_contact_columns_fails_the_read(tmp_path):
    e = run(NV, Layer(ignore_fields=True), tmp_path)
    assert e["failure"]["kind"] == "columns" and e["last_good"] is None


def test_nevada_a_page_cut_short_fails_and_keeps_the_last_good(tmp_path):
    good = run(NV, Layer(page=5), tmp_path)
    assert good["failure"] is None and good["last_run"]["requests"] == 5

    class Short(Layer):
        def __call__(self, url, **kw):
            r = super().__call__(url, **kw)
            if "resultOffset=5" in url:
                d = json.loads(r.content)
                d["features"] = d["features"][:-1]
                return response(url, d)
            return r
    e = run(NV, Short(page=5), tmp_path, "2026-12-30T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["last_good"] == good["last_good"]


def test_nevada_a_layer_with_no_feeding_operation_fails_the_read(tmp_path):
    e = run(NV, Layer(rows=[a for a in NV_ROWS if not feeding(a)]), tmp_path)
    assert e["failure"]["kind"] == "empty"


# ------------------------------------------------------------------ Connecticut: a SoQL resource

class Resource:
    """The data set answering the reader's two SoQL queries: count(*) of the clause, then its rows with only the
    columns asked for (a null cell left out of the row, as Socrata answers), ordered and limited. extra: a column
    every row also carries (a server that answers more than it was asked)."""

    def __init__(self, rows=None, extra=None, answer=None):
        self.rows = [a for a in (CT_ROWS if rows is None else rows) if a["credential"] == "MILK PRODUCER"]
        self.extra, self.answer, self.calls = extra, answer, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        assert url.startswith(CT.RESOURCE + "?")
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert q["$where"] == CT.WHERE
        if self.answer is not None:
            return response(url, self.answer)
        if q["$select"] == "count(*)":
            return response(url, [{"count": str(len(self.rows))}])
        cols = q["$select"].split(",")
        rows = sorted(self.rows, key=lambda a: a[q["$order"]])[:int(q["$limit"])]
        out = [{c: a[c] for c in cols + ([self.extra] if self.extra else []) if a.get(c) is not None} for a in rows]
        return response(url, out)


def ct_rows(rows=None):
    """The rows as the data set answers the reader's query: the clause's rows, the columns of SELECT only, a null left
    out."""
    return [{c: a[c] for c in CT.SELECT if a.get(c) is not None}
            for a in (CT_ROWS if rows is None else rows) if a["credential"] == "MILK PRODUCER"]


def ct(rows=None):
    recs, dropped, notes, withheld, updated = CT.build(copy.deepcopy(ct_rows() if rows is None else rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld, updated


def test_connecticut_one_record_a_license_with_its_line_and_no_place():
    recs, dropped, notes, withheld, updated = ct()
    assert sorted(recs) == ["901", "902", "903", "904", "905"] and dropped == {} and withheld == []
    assert updated == "2026-12-22"
    assert notes == {"operations without a point": 5, "licenses with no expiration date": 1}
    r = recs["901"]
    assert r["name_as_written"] == "EXAMPLE DAIRY FARM" and r["status_as_written"] == "ACTIVE"
    assert r["permits"] == [{"number": "901", "kind_as_written": "MILK PRODUCER", "status_as_written": "ACTIVE",
                             "dates_as_written": {"Issue date": "2010-07-06", "Effective date": "2026-07-01",
                                                  "Expiration date": "2027-06-30"}}]
    assert r["dates_as_written"] == {} and r["link_ids"] == {"ct_credential_code": "MPD.000901"}
    assert r["source_updated"] == "2026-12-22" and r["norm"] == {"family": "not_stated", "status": "in_force",
                                                                  "class_as_listed": None}
    for rec in recs.values():
        assert (rec["address_as_written"], rec["town_as_written"], rec["county_as_written"], rec["lat"],
                rec["point_basis"]) == (None, None, None, None, "none")
        check_operation(rec)
        assert [k for k in KEYS if k in rec] == list(rec)


def test_connecticut_status_by_the_table_written_out_here():
    recs = ct()[0]
    assert {k: (r["status_as_written"], r["norm"]["status"]) for k, r in recs.items()} == {
        "901": ("ACTIVE", "in_force"), "902": ("ACTIVE", "in_force"), "903": ("INACTIVE", "not_in_force"),
        "904": ("INACTIVE", "not_in_force"), "905": ("ACTIVE", "in_force")}
    # a license with no dates keeps a line with its number, kind and status
    assert recs["904"]["permits"] == [{"number": "904", "kind_as_written": "MILK PRODUCER",
                                       "status_as_written": "INACTIVE"}]
    assert "Issue date" not in recs["902"]["permits"][0]["dates_as_written"]


@pytest.mark.parametrize("field,value", [("status", "SUSPENDED"), ("status", "Active"),
                                         ("credential", "RETAIL RAW MILK PRODUCER")])
def test_connecticut_a_word_the_reader_does_not_know_fails_the_read(field, value):
    rows = ct_rows()
    rows[2][field] = value
    with pytest.raises(base.UnknownWord):
        ct(rows)


@pytest.mark.parametrize("value", ["2026-07-01", "2026-07-01T12:00:00.000", "07/01/2026"])
def test_connecticut_a_date_of_another_form_fails_the_read(value):
    rows = ct_rows()
    rows[0]["effectivedate"] = value
    with pytest.raises(base.ReadError) as e:
        ct(rows)
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col", ["name", "address", "city", "zip", "dba", "credentialid"])
def test_connecticut_a_row_holding_a_column_not_asked_for_fails_the_read(col):
    rows = ct_rows()
    rows[0][col] = "x"
    with pytest.raises(base.ReadError) as e:
        ct(rows)
    assert e.value.kind == "columns"


@pytest.mark.parametrize("col", ["credentialnumber", "credential", "status"])
def test_connecticut_a_row_without_its_number_credential_or_status_fails_the_read(col):
    rows = ct_rows()
    del rows[1][col]
    with pytest.raises(base.ReadError) as e:
        ct(rows)
    assert e.value.kind == "columns"


def test_connecticut_rows_of_one_number_that_agree_are_one_and_that_differ_are_withheld():
    rows = ct_rows()
    same = dict(rows[0], recordrefreshedon="2026-12-01T00:00:00.000")
    recs, _d, notes, withheld, _u = ct(rows + [same])
    assert "901" in recs and withheld == [] and notes["rows folded into another row's operation"] == 1
    other = dict(rows[0], businessname="EXAMPLE OTHER FARM")
    recs, dropped, _n, withheld, _u = ct(rows + [other])
    assert "901" not in recs and withheld == ["901"] and dropped == {"rows of one license number that disagree": 2}


def test_connecticut_a_number_outside_its_pattern_is_counted_and_never_named():
    rows = ct_rows()
    rows[4]["credentialnumber"] = "EX-905"
    recs, dropped, *_ = ct(rows)
    assert "905" not in recs and dropped == {"key outside its pattern": 1}


def test_connecticut_records_are_stable_across_row_order():
    assert ct(list(reversed(ct_rows())))[0] == ct()[0]


def test_connecticut_a_whole_run_asks_the_count_then_the_columns_read(tmp_path):
    web = Resource()
    e = run(CT, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (5, 5, 5)
    assert e["last_run"]["requests"] == 2
    count, rows = (parse_qs(urlsplit(u).query) for u in web.calls)
    assert count == {"$select": ["count(*)"], "$where": [CT.WHERE]}
    assert rows["$select"] == [",".join(CT.SELECT)] and rows["$limit"] == ["6"] and rows["$order"] == ["credentialnumber"]
    for never in ("name", "address", "city", "zip", "state", "dba", "type", "statusreason", "active"):
        assert never not in CT.SELECT
    doc = json.loads((tmp_path / "ct-doag-milk-producers.json").read_text())
    assert doc["version"] == 1 and doc["source_updated"] == "2026-12-22"
    assert not [d for d in DUMMIES if d in json.dumps(doc)]
    assert "EXAMPLE" not in base.log_line(e)


def test_connecticut_a_server_that_answers_a_column_not_asked_for_fails_the_read(tmp_path):
    e = run(CT, Resource(extra="city"), tmp_path)
    assert e["failure"]["kind"] == "columns" and e["last_good"] is None


def test_connecticut_rows_that_differ_from_the_count_fail_the_read(tmp_path):
    class Grown(Resource):
        def __call__(self, url, **kw):
            r = super().__call__(url, **kw)
            if "count" not in url:
                d = json.loads(r.content)
                return response(url, d + [dict(d[0], credentialnumber="999")])
            return r
    e = run(CT, Grown(), tmp_path)
    assert e["failure"]["kind"] == "count_mismatch"


@pytest.mark.parametrize("answer,kind", [({"error": True, "message": "x"}, "refused"), ([{"count": "x"}], "count_mismatch"),
                                         ([], "count_mismatch"), ([{"count": "0"}], "empty")])
def test_connecticut_an_answer_out_of_form_fails_the_read(answer, kind, tmp_path):
    e = run(CT, Resource(answer=answer), tmp_path)
    assert e["failure"]["kind"] == kind


def test_connecticut_a_name_holding_an_e_mail_address_is_left_blank_and_counted():
    rows = ct_rows()
    rows[0]["businessname"] = "EXAMPLE DAIRY FARM owner@example.org"
    recs, _d, notes, _w, _u = ct(rows)
    assert recs["901"]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 1


# ------------------------------------------------------------------ registered, and their registry files

def registry(sid: str) -> dict:
    return yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())


@pytest.mark.parametrize("name,sid", [("nv_ndep_bwpc_cafo", "nv-ndep-bwpc-cafo"),
                                      ("ct_doag_milk_producers", "ct-doag-milk-producers")])
def test_the_readers_are_registered_before_epas_and_named_in_the_workflow(name, sid):
    assert name in base.READERS and base.READERS.index(name) < base.READERS.index("us_epa_icis_cafo")
    assert sid in (ROOT / ".github" / "workflows" / "operations.yml").read_text()


def test_nevadas_registry_file():
    reg = registry("nv-ndep-bwpc-cafo")
    assert reg["id"] == NV.SOURCE_ID and reg["states"] == ["NV"] and reg["url"] == NV.LAYER
    assert reg["attribution"] == "Nevada Division of Environmental Protection"
    assert reg["listed_as"] == "concentrated animal feeding operation"
    assert OPS.listed_as(reg, NV.SOURCE_ID) == reg["listed_as"]
    assert reg["note"] == ("The list holds the division's permits for concentrated animal feeding operations, each "
                           "with its status and term dates.")
    assert OPS.note(reg, NV.SOURCE_ID) == reg["note"]
    assert reg["beside_epa"] is True and OPS.beside_epa(reg)
    for key in ("data_date", "lists_only_current", "gives_no_status", "points_from_epa"):
        assert key not in reg
    assert reg["description"].endswith("It does not record releases.")
    assert reg["checked"] == "2026-12-23" and reg["enabled"] is True and reg["role"] == "permits"


def test_connecticuts_registry_file():
    reg = registry("ct-doag-milk-producers")
    assert reg["id"] == CT.SOURCE_ID and reg["states"] == ["CT"] and reg["url"] == CT.RESOURCE
    assert reg["attribution"] == "Connecticut Department of Agriculture"
    assert reg["listed_as"] == "milk producer" and OPS.listed_as(reg, CT.SOURCE_ID) == "milk producer"
    assert reg["note"] == ("The list holds the Department of Agriculture's active and inactive milk producer licenses "
                           "for dairy farms, by business name and license number.")
    assert reg["legal_basis"] == ("Connecticut General Statutes, chapter 430 (milk and milk products), section 22-172 "
                                  "(registration of producers, permits)")
    assert OPS.note(reg, CT.SOURCE_ID) == reg["note"]
    assert reg["beside_epa"] is True and OPS.beside_epa(reg)
    for key in ("data_date", "lists_only_current", "gives_no_status", "points_from_epa"):
        assert key not in reg
    assert reg["description"].endswith("It does not record releases.")
    # the source file's comment: the two agencies' records of one farm are different records, none drawn twice
    text = (ROOT / "data" / "sources" / "ct-doag-milk-producers.yaml").read_text()
    assert "The lists are of different records" in text and "no record is drawn twice" in text


def test_the_fixtures_hold_invented_names_and_numbers_only():
    for a in NV_ROWS:
        assert a["facility_description"].startswith("EXAMPLE") and a["businessname"] == "Example Permittee"
        assert re.fullmatch(r"N[SV]999\d{4}|EXAMPLE-\d+", a["permit_number"])
        assert a["billingcontactphone"].startswith("555-555-01") and a["businessemail"].endswith("@example.org")
    for a in CT_ROWS:
        assert a["businessname"].startswith("EXAMPLE") and a["name"] == "Example Licensee"
        assert a["credentialnumber"].startswith("90") and a["address"] == "1 Example Mail Road"
