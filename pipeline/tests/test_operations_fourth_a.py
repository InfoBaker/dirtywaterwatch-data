"""Readers of two lists without points: Mississippi MDEQ's active general permit coverages for animal feeding operations
(a search form answered by HTML tables) and Kentucky's issued agriculture approvals (a JSON search service), on invented
rows in each list's own columns and value forms (fixtures/operations/ms-afo-*, ky-approvals-rows.json), and the points
each agency's own map service gives the same ids (operations/agency_points.py), on invented ids, coordinates and
county squares (KY_POINTS, MS_POINTS, fixtures/operations/agency-counties). Every name, place and number in them is
invented. Expected mappings are written out here, never read from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_fourth_a.py -q
"""
from __future__ import annotations

import copy
import html
import json
from pathlib import Path

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import agency_points as AP, base, counties as CO, schema, ky_eec_kndop as KY, ms_mdeq_afo as MS
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-22T07:41:00Z"
LATER = "2026-12-29T07:41:00Z"
MS_FORM = (FIX / "ms-afo-form.html").read_bytes()
MS_ROWS = json.loads((FIX / "ms-afo-rows.json").read_text())
KY_ROWS = json.loads((FIX / "ky-approvals-rows.json").read_text())
CAFO, PAFO, DRY = "General Permit - CAFO", "General Permit - Poultry AFO", "General Permit - Dry Litter Poultry AFO"
NEW, RENEWAL, MOD, CONSTRUCTION = ("KNDOP Agriculture New", "KNDOP Agriculture Renewal", "KNDOP Agriculture Mod",
                                   "Agriculture Construction")


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.setattr(CO, "COUNTY_DIR", FIX / "agency-counties")     # invented squares, never the real files


# ------------------------------------------------------------------ the agencies' map services (invented rows)

# Kentucky's fixture counties: Sample County is the square -86..-85 by 37..38, Demo County -85..-84 by 37..38
KY_POINTS = [
    {"MASTER_AI_ID": 9001, "LATITUDE": 37.5, "LONGITUDE": -85.5, "COUNTY": "Sample"},       # inside its county
    {"MASTER_AI_ID": 9002, "LATITUDE": 38.003, "LONGITUDE": -85.5, "COUNTY": "Sample"},     # about 330 m outside
    {"MASTER_AI_ID": 9003, "LATITUDE": 37.5, "LONGITUDE": -85.5, "COUNTY": "Demo"},         # in the other county
    # 9004: no row
    {"MASTER_AI_ID": 9005, "LATITUDE": 37.5, "LONGITUDE": -84.5, "COUNTY": "Demo"},         # two rows that disagree
    {"MASTER_AI_ID": 9005, "LATITUDE": 37.6, "LONGITUDE": -84.5, "COUNTY": "Demo"},
    {"MASTER_AI_ID": 9006, "LATITUDE": 37.25, "LONGITUDE": -85.25, "COUNTY": "Sample"},     # two rows that agree
    {"MASTER_AI_ID": 9006, "LATITUDE": 37.25, "LONGITUDE": -85.25, "COUNTY": "Sample"},
    {"MASTER_AI_ID": 9007, "LATITUDE": 0, "LONGITUDE": 0, "COUNTY": "Sample"},              # zero: no coordinate
    {"MASTER_AI_ID": 9008, "LATITUDE": None, "LONGITUDE": -84.5, "COUNTY": "Demo"},         # null: no coordinate
    {"MASTER_AI_ID": 9009, "LATITUDE": 37.75, "LONGITUDE": -85.75, "COUNTY": "Otherplace"},  # county field differs
    {"MASTER_AI_ID": 9010, "LATITUDE": 37.5, "LONGITUDE": -84.5, "COUNTY": "Demo"},
]
# Mississippi's fixture counties: Sample County -90..-89 by 32..33, Demo County -89..-88.1 by 32..33
MS_POINTS = [
    {"master_ai_id": 31.0, "latitude": 32.5, "longitude": -89.5, "county_desc": "Sample"},
    {"master_ai_id": 1001.0, "latitude": 32.4, "longitude": -89.4, "county_desc": "Sample"},
    {"master_ai_id": 1002.0, "latitude": 32.5, "longitude": -88.5, "county_desc": "Sample"},    # in the other county
    {"master_ai_id": 2001.0, "latitude": 32.5, "longitude": -88.5, "county_desc": "Demo"},
    {"master_ai_id": 2002.0, "latitude": None, "longitude": None, "county_desc": "Demo"},       # no pair
    {"master_ai_id": 2003.0, "latitude": 32.6, "longitude": -88.6, "county_desc": "Demo"},
    # 2004: no row
]
ESRI_TYPE = {"MASTER_AI_ID": "esriFieldTypeInteger", "master_ai_id": "esriFieldTypeDouble",
             "COUNTY": "esriFieldTypeString", "county_desc": "esriFieldTypeString"}


class Points:
    """An agency layer's query: a POST answers its count for the ids its where names (returnCountOnly), or those rows
    with the fields asked for. count, cut, extra and fields change the answer for a fault."""

    def __init__(self, layer, rows, count=None, cut=False, extra=None, fields=None, error=False):
        self.layer, self.rows, self.count, self.cut, self.extra, self.fields = layer, rows, count, cut, extra, fields
        self.error, self.calls = error, []

    def owns(self, url) -> bool:
        return url == f"{self.layer.url}/query"

    def __call__(self, url, **kw):
        data = kw.get("data")
        self.calls.append(copy.deepcopy(data))
        if self.error:
            return response(url, b'{"error": {"code": 400, "message": "Failed to execute query."}}', kind="application/json")
        ids = {int(x) for part in data["where"].split(" OR ") for x in part.split("(")[1].rstrip(")").split(",")}
        got = [dict(a) for a in self.rows if a[self.layer.id_field] in ids]
        if data.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(got) if self.count is None else self.count}).encode(),
                            kind="application/json")
        asked = data["outFields"].split(",")
        feats = [{"attributes": {**{k: a.get(k) for k in asked}, **(self.extra or {})}} for a in got]
        fields = self.fields or [{"name": k, "type": ESRI_TYPE.get(k, "esriFieldTypeDouble")} for k in asked]
        d = {"fields": fields, "features": feats}
        if self.cut:
            d["exceededTransferLimit"] = True
        return response(url, json.dumps(d).encode(), kind="application/json")


def response(url: str, body: bytes, status: int = 200, kind: str = "text/html") -> requests.Response:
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


# ------------------------------------------------------------------ Mississippi

def ms_table(rows, count=None, header=MS.COLUMNS, link=None) -> bytes:
    """An answer of the search in the page's own markup: the count above the table, a header row of sort links, one
    row a coverage with its id linked to the operation's page."""
    count = len(rows) if count is None else count
    head = "".join(f'<td class="resultheader"><a href="javascript:__doPostBack(\'uxGrid$ctl01$ctl0{i}\',\'\')">'
                   f"{html.escape(h)}</a></td>" for i, h in enumerate(header))
    body = []
    for i, a in enumerate(rows):
        style = ' style="background-color:#EEEEEE;"' if i % 2 else ""
        href = (link or "ai_info.aspx?ai={}").format(a["AI ID"])
        body.append(f'<tr{style}>\n\t\t\t<td class="results" align="center" valign="top" style="white-space:nowrap;">'
                    f'<a href="{href}">{html.escape(a["AI ID"])}</a></td>'
                    f'<td>{html.escape(a["Agency Interest Name"])}</td>'
                    f'<td style="white-space:nowrap;">{html.escape(a["Permit #"])}</td>'
                    f'<td style="white-space:nowrap;">{html.escape(a["Permit Type"])}</td>'
                    f'<td style="white-space:nowrap;">{html.escape(a["City"])}</td>'
                    f'<td class="results" style="white-space:nowrap;">{html.escape(a["County"])}</td>\n\t\t</tr>')
    grid = ('<table class="resultbox" cellspacing="0" cellpadding="4" rules="all" border="1" id="uxGrid" '
            f'style="border-collapse:collapse;">\n\t\t<tr>\n\t\t\t{head}\n\t\t</tr>{"".join(body)}\n\t</table>')
    page = ('<html><body><table class="header"><tr><td>Example</td></tr></table>'
            '<div id="uxResultHeader"><table id="uxTableResultHeader" cellpadding="4" border="0"><tr>'
            f'<td align="left" style="width:50%;"> Results: <span id="uxCount">{count}</span></td>'
            '<td align="right"><a id="uxExport" href="javascript:void(0)">EXPORT</a></td></tr></table></div><br>'
            f"{grid}</body></html>")
    return page.encode()


class Search:
    """The search form: a GET answers the form, a POST the table of the permit type asked for, from the rows."""

    def __init__(self, rows=None, form=MS_FORM, table=None, post=None, points=None):
        self.rows = MS_ROWS if rows is None else rows
        self.form, self.table, self.post = form, table or ms_table, post
        self.points = points or Points(MS.POINT_LAYER, MS_POINTS)
        self.calls = []

    def __call__(self, url, **kw):
        data = kw.get("data")
        self.calls.append(("POST" if data is not None else "GET", url, copy.deepcopy(data)))
        if self.points.owns(url):
            return self.points(url, **kw)
        if data is None:
            return response(url, self.form)
        if self.post:
            return self.post(url, data)
        return response(url, self.table([a for a in self.rows if a["Permit Type"] == data["uxPermitType"]]))


def ms(rows=None):
    rows = copy.deepcopy(MS_ROWS if rows is None else rows)
    recs, dropped, notes, withheld = MS.build(rows, AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def test_mississippi_reads_the_form_then_one_post_a_permit_type(tmp_path):
    web = Search()
    e = run(MS, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    layer = f"{MS.POINT_LAYER.url}/query"
    assert [(m, u) for m, u, _ in web.calls] == [("GET", MS.PAGE)] + [("POST", MS.PAGE)] * 3 + [("POST", layer)] * 2
    asked = [d["uxPermitType"] for _, _, d in web.calls[1:4]]
    assert asked == [CAFO, PAFO, DRY]
    for _, _, d in web.calls[1:4]:
        # the page's own state fields go back with every search, every other field blank or "all"
        assert d["__VIEWSTATE"] == "/wEPDwUKExampleViewState00000000000000000000"
        assert d["__VIEWSTATEGENERATOR"] == "00000000"
        assert d["__EVENTVALIDATION"] == "/wEdAAExampleEventValidation0000000000"
        assert (d["uxCity$uxCity"], d["uxCounty$uxCounty"], d["uxBasin$uxBasin"]) == ("$$$", "$$$", "$$")
        assert (d["uxName"], d["uxSIC"], d["uxPermitNumber"], d["uxSort"], d["uxSubmit"]) == ("", "", "", "PNUMBER",
                                                                                              "SEARCH")
    r = e["last_run"]
    assert (r["rows_read"], r["stated_count"], r["count"], r["requests"]) == (8, 8, 7, 6)
    doc = json.loads((tmp_path / "ms-mdeq-afo.json").read_text())
    assert doc["count"] == 7 and doc["source_updated"] is None
    line = base.log_line(e)
    assert "rows read 8 of 8 stated" in line and "Example" not in line


def test_mississippi_never_reads_an_operation_page(tmp_path):
    web = Search()
    run(MS, web, tmp_path)
    assert all("ai_info" not in u for _, u, _ in web.calls)


def test_mississippi_records_by_field():
    recs, dropped, notes, withheld = ms()
    assert sorted(recs, key=int) == ["31", "1001", "1002", "2001", "2002", "2003", "2004"]
    assert dropped == {} and withheld == []
    r = recs["1001"]
    assert r["operation_id"] == "ms-mdeq-afo:1001" and r["state"] == "MS"
    assert (r["name_as_written"], r["town_as_written"], r["county_as_written"]) == ("Example Hog Farm", "Exampleton",
                                                                                    "Sample")
    assert r["address_as_written"] is None and r["address_basis"] is None
    assert r["permits"] == [{"number": "MSG220901", "kind_as_written": CAFO}]
    assert r["type_as_written"] == CAFO and "types_as_written" not in r
    assert r["animals_as_written"] == [] and r["dates_as_written"] == {}
    assert r["record_url"] == "https://opcgis.deq.state.ms.us/ensearchonline/ai_info.aspx?ai=1001"
    assert r["link_ids"] == {"ms_ai_id": "1001", "npdes_permit": "MSG220901"}
    assert recs["31"]["town_as_written"] == "D'Example"            # an entity in the page is the character written


def test_mississippis_list_itself_gives_no_point():
    recs, _, notes, _ = ms()
    for r in recs.values():
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
        assert "point_outside_box" not in r and "point_words" in r and r["point_words"] is None
    assert notes["operations without a point"] == 7


def test_mississippi_status_is_not_stated_and_the_list_is_not_declared_current():
    recs, _, _, _ = ms()
    assert {r["norm"]["status"] for r in recs.values()} == {"not_stated"}
    assert {r["status_as_written"] for r in recs.values()} == {None}
    assert all("status_as_written" not in p for r in recs.values() for p in r["permits"])
    reg = registry("ms-mdeq-afo")
    assert "lists_only_current" not in reg and "lists_only_current_basis" not in reg


def test_mississippi_family_by_permit_type_written_out():
    recs, _, _, _ = ms()
    expected = {"1001": "not_stated", "1002": "not_stated", "2001": "poultry", "2002": "poultry", "2003": "poultry",
                "2004": "poultry", "31": "poultry"}
    assert {k: r["norm"]["family"] for k, r in recs.items()} == expected
    assert {r["norm"]["class_as_listed"] for r in recs.values()} == {None}


def test_mississippi_two_coverages_of_one_operation_are_one_record():
    recs, _, notes, _ = ms()
    r = recs["2003"]
    assert r["permits"] == [{"number": "MSG200903", "kind_as_written": PAFO},
                            {"number": "MSG200903", "kind_as_written": DRY}]
    assert r["type_as_written"] is None and r["types_as_written"] == [PAFO, DRY]
    assert r["link_ids"] == {"ms_ai_id": "2003", "npdes_permit": "MSG200903"}
    assert notes["operations with two or more coverages"] == 1
    # the same in the other row order
    again, _, _, _ = ms(list(reversed(MS_ROWS)))
    assert again == recs


def test_mississippi_rows_of_one_id_that_disagree_are_withheld():
    rows = [dict(a, City="Otherton") if a["AI ID"] == "2003" and a["Permit Type"] == DRY else a for a in MS_ROWS]
    recs, dropped, _, withheld = ms(rows)
    assert "2003" not in recs and withheld == ["2003"]
    assert dropped == {"rows of one id that disagree": 2}


def test_mississippi_placeholders_are_no_town_and_no_number():
    recs, _, notes, _ = ms()
    r = recs["2004"]
    assert r["town_as_written"] is None and r["county_as_written"] == "Sample"
    assert r["permits"] == [{"kind_as_written": PAFO}]
    assert "npdes_permit" not in r["link_ids"]
    assert notes["coverages whose permit number is a placeholder"] == 1
    for word in ("Address Unknown", "UNKNOWN", "TBD", "N/A", "NA", "Not Available", "None"):
        rows = [dict(a, County=word) if a["AI ID"] == "1002" else a for a in MS_ROWS]
        assert ms(rows)[0]["1002"]["county_as_written"] is None, word


def test_mississippi_key_outside_its_pattern_is_dropped_and_never_logged():
    rows = MS_ROWS + [dict(MS_ROWS[0], **{"AI ID": "0123"}), dict(MS_ROWS[0], **{"AI ID": "12345678"})]
    recs, dropped, _, _ = ms(rows)
    assert dropped == {"key outside its pattern": 2} and len(recs) == 7


def test_mississippi_a_contact_value_never_reaches_a_record():
    rows = [dict(a, **{"Agency Interest Name": "Example Farm call 555-555-0101"}) if a["AI ID"] == "2001" else
            dict(a, City="owner@example.org") if a["AI ID"] == "2002" else a for a in MS_ROWS]
    recs, _, notes, _ = ms(rows)
    assert recs["2001"]["name_as_written"] is None and recs["2002"]["town_as_written"] is None
    assert notes[base.CONTACT_NOTE] == 2
    for r in recs.values():
        assert not any("555-0101" in s or "@" in s for s in strings(r))


def test_mississippi_an_unknown_permit_type_stops_the_build():
    rows = MS_ROWS + [dict(MS_ROWS[0], **{"AI ID": "4001", "Permit Type": "General Permit - Swine CAFO"})]
    with pytest.raises(base.UnknownWord):
        ms(rows)


def test_mississippi_an_answer_holding_exactly_the_search_maximum_is_never_whole(tmp_path, monkeypatch):
    assert run(MS, Search(), tmp_path)["failure"] is None
    kind = max(sorted({a["Permit Type"] for a in MS_ROWS}), key=lambda t: sum(a["Permit Type"] == t for a in MS_ROWS))
    full = [a for a in MS_ROWS if a["Permit Type"] == kind]
    most = len(full)
    monkeypatch.setattr(MS, "LIMIT", most)          # the largest answer holds exactly the search's maximum
    with pytest.raises(base.ReadError) as e:
        MS.table(ms_table(full), kind)
    assert e.value.kind == "count_mismatch"
    e = run(MS, Search(), tmp_path, LATER)
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"]["count"] == 7
    monkeypatch.setattr(MS, "LIMIT", most + 1)
    assert MS.table(ms_table(full), kind)[1] == most


@pytest.mark.parametrize("change,kind", [
    (dict(table=lambda rows: ms_table(rows, count=len(rows) + 1)), "count_mismatch"),
    (dict(table=lambda rows: ms_table(rows, header=("AI ID", "Name", "Permit #", "Permit Type", "City", "County"))),
     "columns"),
    (dict(table=lambda rows: ms_table(rows, link="ai_info.aspx?ai=9{}")), "malformed"),
    (dict(table=lambda rows: ms_table([dict(a, **{"Permit Type": DRY}) for a in rows] if rows and rows[0][
        "Permit Type"] == CAFO else rows)), "malformed"),
    (dict(table=lambda rows: ms_table(rows).replace(b'id="uxCount"', b'id="uxOther"')), "count_mismatch"),
    (dict(form=MS_FORM.replace(b'name="__EVENTVALIDATION"', b'name="__OTHER"')), "malformed"),
    (dict(form=MS_FORM.replace(b'<option value="General Permit - CAFO">', b'<option value="Other">')), "columns"),
    (dict(post=lambda url, data: response(url, b"Forbidden", 403)), "refused"),
])
def test_mississippi_each_fault_keeps_the_last_good(tmp_path, change, kind):
    assert run(MS, Search(), tmp_path)["failure"] is None
    e = run(MS, Search(**change), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_run"]["outcome"] == "failed"
    assert e["last_good"]["count"] == 7 and e["last_good"]["read_at"] == AT


def test_mississippi_a_refused_post_is_sent_once(tmp_path):
    web = Search(post=lambda url, data: response(url, b"Forbidden", 403))
    e = run(MS, web, tmp_path)
    assert e["failure"]["kind"] == "refused"
    assert [m for m, _, _ in web.calls] == ["GET", "POST"]


def test_mississippi_a_bot_check_is_recorded_and_ends_the_read(tmp_path):
    from http_fallback import BotCheck

    def post(url, data):
        raise BotCheck("bot check at the host")
    web = Search(post=post)
    e = run(MS, web, tmp_path)
    assert e["failure"]["kind"] == "bot_check"
    assert [m for m, _, _ in web.calls] == ["GET", "POST"]


def test_mississippi_a_read_far_below_the_last_good_is_held(tmp_path):
    assert run(MS, Search(), tmp_path)["last_good"]["count"] == 7
    e = run(MS, Search(rows=[a for a in MS_ROWS if a["Permit Type"] != PAFO]), tmp_path, LATER)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] == 4 and e["last_good"]["count"] == 7


def test_mississippi_an_answer_with_no_coverages_and_no_table_is_empty(tmp_path):
    def table(rows):
        return b'<html><body>Results: <span id="uxCount">0</span></body></html>' if not rows else ms_table(rows)
    rows = [a for a in MS_ROWS if a["Permit Type"] != CAFO]
    e = run(MS, Search(rows=rows, table=table), tmp_path)
    assert e["failure"] is None and e["last_run"]["count"] == 5


# ------------------------------------------------------------------ Kentucky

class Service:
    """The issued approvals search: a POST answers the approvals of the type its JSON body asks for."""

    def __init__(self, rows=None, answer=None, points=None):
        self.rows = KY_ROWS if rows is None else rows
        self.answer, self.calls = answer, []
        self.points = points or Points(KY.POINT_LAYER, KY_POINTS)

    def __call__(self, url, **kw):
        body = kw.get("json")
        self.calls.append((url, copy.deepcopy(body), "data" in kw))
        if self.points.owns(url):
            return self.points(url, **kw)
        if self.answer:
            return self.answer(url, body)
        got = [a for a in self.rows if a["ActivityType"] == body["ActivityType"]]
        return response(url, json.dumps(got).encode(), kind="application/json")


def ky(rows=None):
    rows = copy.deepcopy(KY_ROWS if rows is None else rows)
    recs, dropped, notes, withheld = KY.build(rows, AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def test_kentucky_reads_one_post_an_approval_type(tmp_path):
    web = Service()
    e = run(KY, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    layer = f"{KY.POINT_LAYER.url}/query"
    assert [u for u, _, _ in web.calls] == [KY.SEARCH] * 4 + [layer] * 2
    assert [b for _, b, _ in web.calls[:4]] == [
        {"AgencyId": None, "LastIssuedDays": None, "ActivityType": t, "AgencyName": None, "County": None,
         "Municipality": None, "Program": None} for t in (NEW, RENEWAL, MOD, CONSTRUCTION)]
    assert not any(form for _, _, form in web.calls[:4]) and all(form for _, _, form in web.calls[4:])
    r = e["last_run"]
    assert (r["rows_read"], r["stated_count"], r["count"], r["requests"]) == (18, 18, 10, 6)
    assert "Example" not in base.log_line(e)


def test_kentucky_records_by_field():
    recs, dropped, notes, withheld = ky()
    assert sorted(recs) == [str(k) for k in range(9001, 9011)]
    assert dropped == {} and withheld == []
    r = recs["9001"]
    assert r["operation_id"] == "ky-eec-kndop:9001" and r["state"] == "KY"
    assert (r["name_as_written"], r["town_as_written"], r["county_as_written"]) == ("Example Dairy Farm", "Exampleton",
                                                                                    "Sample")
    assert r["address_as_written"] is None and r["type_as_written"] is None
    assert r["permits"] == [
        {"kind_as_written": NEW, "status_as_written": "Approval Issued",
         "dates_as_written": {"Issued Date": "2005-03-14", "Milestone Date": "2005-03-14"}},
        {"kind_as_written": RENEWAL, "status_as_written": "Approval Issued",
         "dates_as_written": {"Issued Date": "2011-06-01", "Milestone Date": "2011-06-01"}},
        {"kind_as_written": RENEWAL, "status_as_written": "Approval Issued",
         "dates_as_written": {"Issued Date": "2016-09-20", "Milestone Date": "2016-09-20"}}]
    assert r["dates_as_written"] == {"Issued Date": "2016-09-20", "Milestone Date": "2016-09-20"}
    assert r["record_url"] == "https://dep.gateway.ky.gov/eSearch/agencydetails?agencyid=9001"
    assert r["link_ids"] == {"ky_ai_id": "9001"}
    assert r["animals_as_written"] == [] and r["norm"]["family"] == "not_stated"


def test_kentucky_status_comes_from_the_version_in_force():
    recs, _, notes, _ = ky()
    expected = {  # key: (status as written, norm.status)
        "9001": ("Approval Issued", "in_force"),             # three versions, the latest issued
        "9002": ("Terminated", "not_in_force"),              # an earlier version still reads Approval Issued
        "9003": ("Authorization Inactivated", "not_in_force"),
        "9004": (None, "not_stated"),                        # construction approvals only
        "9005": ("Approval Issued", "in_force"),             # issued again after a termination
        "9006": ("Permit Terminated", "not_in_force"),
        "9007": ("No Approval Required", "not_in_force"),
        "9008": ("Application Withdrawn", "not_in_force"),
        "9009": ("Approval Issued", "in_force"),             # a later construction approval does not set the status
        "9010": (None, "not_stated"),
    }
    assert {k: (r["status_as_written"], r["norm"]["status"]) for k, r in recs.items()} == expected
    assert notes["operations with construction approvals only"] == 2
    assert recs["9002"]["dates_as_written"] == {"Issued Date": "2015-05-05", "Milestone Date": "2019-07-01"}
    assert recs["9004"]["dates_as_written"] == {}
    assert [p["status_as_written"] for p in recs["9004"]["permits"]] == ["Approval Issued", "Construction Completed"]


def test_kentucky_every_status_word_mapped_written_out():
    expected = {"Approval Issued": "in_force", "Authorization Inactivated": "not_in_force",
                "Terminated": "not_in_force", "Permit Terminated": "not_in_force",
                "No Approval Required": "not_in_force", "Application Withdrawn": "not_in_force"}
    for word, status in expected.items():
        rows = [dict(KY_ROWS[0], CurrentMilestone=word)]
        r = ky(rows)[0]["9001"]
        assert (r["status_as_written"], r["norm"]["status"]) == (word, status), word
    for word in ("Approval Issued", "Construction Completed", "No Approval Required", "Terminated",
                 "Application Withdrawn"):
        r = ky([dict(KY_ROWS[6], CurrentMilestone=word)])[0]["9004"]
        assert (r["status_as_written"], r["norm"]["status"]) == (None, "not_stated"), word


def _tied(num_a, num_b, year_b=2026):
    base_row = dict(KY_ROWS[0], AgencyId=9001, ActivityType=RENEWAL, IssuedDate="2099-12-01T00:00:00",
                    MilestoneDate="2099-12-01T00:00:00")
    return [dict(base_row, ActivityYear=2026, ActivityNum=num_a, CurrentMilestone="Approval Issued"),
            dict(base_row, ActivityYear=year_b, ActivityNum=num_b, CurrentMilestone="Terminated",
                 MilestoneDate="2099-12-02T00:00:00")]


def test_kentucky_tied_latest_approvals_with_a_missing_number_are_withheld_in_any_order():
    rows = [r for r in KY_ROWS if r["AgencyId"] != 9001] + _tied(None, 0)
    for order in (rows, list(reversed(rows))):
        recs, dropped, _n, withheld = ky(order)
        assert "9001" not in recs and "9001" in withheld
        assert dropped["rows of ids whose latest approvals tie and disagree"] == 2


def test_kentucky_tied_latest_approvals_are_told_apart_by_year_then_number_where_both_give_them():
    rows = [r for r in KY_ROWS if r["AgencyId"] != 9001]
    for tied, status in ((_tied(1, 2), "not_in_force"), (_tied(2, 1), "in_force"),
                         (_tied(5, 1, year_b=2025), "in_force")):
        for order in (rows + tied, list(reversed(rows + tied))):
            r = ky(order)[0]["9001"]
            assert r["norm"]["status"] == status


def test_kentucky_ids_and_records_are_independent_of_row_order():
    a = ky()[0]
    b = ky(list(reversed(KY_ROWS)))[0]
    assert a == b


def test_kentuckys_list_itself_gives_no_point():
    recs, _, notes, _ = ky()
    for r in recs.values():
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
    assert notes["operations without a point"] == 10
    assert "lists_only_current" not in registry("ky-eec-kndop")


@pytest.mark.parametrize("row,what", [
    (dict(KY_ROWS[0], CurrentMilestone="Approval Pending"), "unknown"),
    (dict(KY_ROWS[0], CurrentMilestone="Construction Completed"), "unknown"),   # a construction word on a KNDOP row
    (dict(KY_ROWS[6], CurrentMilestone="Authorization Inactivated"), "unknown"),
    (dict(KY_ROWS[0], ActivityType="KNDOP Agriculture Transfer"), "unknown"),
    (dict(KY_ROWS[0], IssuedDate="03/14/2005"), "columns"),
    (dict(KY_ROWS[0], MilestoneDate="2005-03-14T10:30:00"), "columns"),
    (dict(KY_ROWS[0], AgencyId="9001"), "columns"),
    ({k: v for k, v in KY_ROWS[0].items() if k != "County"}, "columns"),
])
def test_kentucky_a_word_or_column_the_reader_does_not_know_stops_the_build(row, what):
    with pytest.raises(base.ReadError) as e:
        ky(KY_ROWS + [row])
    assert e.value.kind == ("unknown_word" if what == "unknown" else "columns")


def test_kentucky_rows_of_one_id_that_disagree_are_withheld():
    rows = [dict(a, Municipality="Otherton") if a["AgencyId"] == 9002 and a["ActivityType"] == RENEWAL else a
            for a in KY_ROWS]
    recs, dropped, _, withheld = ky(rows)
    assert "9002" not in recs and withheld == ["9002"] and dropped == {"rows of one id that disagree": 2}


def test_kentucky_a_repeated_approval_is_one_and_a_differing_repeat_withholds():
    recs, _, notes, withheld = ky(KY_ROWS + [KY_ROWS[0]])
    assert len(recs["9001"]["permits"]) == 3 and notes["approvals repeated word for word"] == 1 and withheld == []
    recs, _, _, withheld = ky(KY_ROWS + [dict(KY_ROWS[0], CurrentMilestone="Terminated")])
    assert "9001" not in recs and withheld == ["9001"]


def test_kentucky_placeholders_and_contact_values_never_reach_a_record():
    rows = [dict(a, Municipality="Unknown") if a["AgencyId"] == 9003 else
            dict(a, AgencyName="Example Farm 555-555-0102") if a["AgencyId"] == 9006 else
            dict(a, County="owner (at) example (dot) org") if a["AgencyId"] == 9007 else a for a in KY_ROWS]
    recs, _, notes, _ = ky(rows)
    assert recs["9003"]["town_as_written"] is None
    assert recs["9006"]["name_as_written"] is None and recs["9007"]["county_as_written"] is None
    assert notes[base.CONTACT_NOTE] == 2
    for r in recs.values():
        assert not any("555-0102" in s or "example (dot)" in s for s in strings(r))


def test_kentucky_columns_never_read_stay_out_of_records():
    rows = [dict(a, Program="Example program 555-555-0103", DetailRows=7.0) for a in KY_ROWS]
    recs, _, notes, _ = ky(rows)
    assert base.CONTACT_NOTE not in notes
    for r in recs.values():
        assert not any("Example program" in s or "Wastewater" in s or "APE" == s for s in strings(r))


def test_kentucky_a_key_outside_its_pattern_is_dropped():
    recs, dropped, _, _ = ky(KY_ROWS + [dict(KY_ROWS[0], AgencyId=0), dict(KY_ROWS[0], AgencyId=12345678)])
    assert dropped == {"key outside its pattern": 2} and len(recs) == 10


@pytest.mark.parametrize("answer,kind", [
    (lambda url, body: response(url, b'{"Message": "error"}', kind="application/json"), "not_json"),
    (lambda url, body: response(url, b"<html>Example</html>"), "not_json"),
    (lambda url, body: response(url, json.dumps([dict(KY_ROWS[0], ActivityType=MOD)]).encode()), "malformed"),
    (lambda url, body: response(url, b"Server Error", 500), "server_error"),     # asked twice, then the read's
    (lambda url, body: response(url, b"Not Found", 404), "refused"),
])
def test_kentucky_each_fault_keeps_the_last_good(tmp_path, answer, kind):
    assert run(KY, Service(), tmp_path)["failure"] is None
    e = run(KY, Service(answer=answer), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["count"] == 10 and e["last_good"]["read_at"] == AT


def test_kentucky_a_refused_post_is_sent_once(tmp_path):
    web = Service(answer=lambda url, body: response(url, b"Forbidden", 403))
    e = run(KY, web, tmp_path)
    assert e["failure"]["kind"] == "refused" and len(web.calls) == 1


# ------------------------------------------------------------------ both

@pytest.mark.parametrize("mod", [MS, KY])
def test_records_pass_the_shared_check_with_every_key(mod):
    recs = ms()[0] if mod is MS else ky()[0]
    for r in recs.values():
        check_operation(r)
        assert set(KEYS) - set(schema.OPTIONAL) <= set(r)


@pytest.mark.parametrize("mod", [MS, KY])
def test_source_files_name_the_reader(mod):
    reg = registry(mod.SOURCE_ID)
    assert reg["id"] == mod.SOURCE_ID and reg["states"] == [mod.STATE] and reg["role"] == "permits"
    assert reg["cadence"] == "weekly" and reg["enabled"] is True and reg["checked"] == "2026-12-22"
    assert "does not record releases" in reg["description"]
    assert not any(w in reg["name"] for w in ("eSearch", "enSearch", "page", "search", "API"))


def test_fixtures_hold_invented_names_only():
    for r in MS_ROWS:
        assert r["Agency Interest Name"].startswith("Example ")
    for r in KY_ROWS:
        assert r["AgencyName"].startswith("Example ")


def test_mississippi_asks_for_epas_facility_point_and_its_source_file_says_so():
    reg = registry("ms-mdeq-afo")
    assert reg["points_from_epa"] is True
    assert "The list gives no location" in reg["description"]
    assert ("Where that layer gives none, the point shown is the facility location in EPA's permit file for the same "
            "permit number.") in reg["description"]
    text = (ROOT / "data" / "sources" / "ms-mdeq-afo.yaml").read_text()
    assert "points_from_epa: true asks" in text and "No point is taken from another source" not in text
    # the list itself gives no point: the reader's point is the department's layer's, and EPA's comes second
    assert all(r["lat"] is None and r["point_basis"] == "none" for r in ms()[0].values())


# ------------------------------------------------------------------ the agencies' own points

def saved(state: Path, sid: str) -> dict:
    return {r["source_key"]: r for r in json.loads((state / f"{sid}.json").read_text())["operations"]}


def test_kentucky_asks_the_cabinets_layer_for_the_lists_ids_count_first_then_only_four_fields(tmp_path):
    web = Service()
    e = run(KY, web, tmp_path)
    assert e["failure"] is None
    count, rows = web.points.calls
    ids = "9001,9002,9003,9004,9005,9006,9007,9008,9009,9010"
    assert count == {"where": f"MASTER_AI_ID in ({ids})", "returnCountOnly": "true", "f": "json"}
    assert rows == {"where": f"MASTER_AI_ID in ({ids})", "outFields": "MASTER_AI_ID,LATITUDE,LONGITUDE,COUNTY",
                    "returnGeometry": "false", "f": "json"}
    assert KY.POINT_LAYER.url == ("https://watermaps.ky.gov/arcgis/rest/services/WebMapServices/Agency_Interests/"
                                  "MapServer/0")


def test_mississippi_asks_the_departments_layer_for_the_lists_ids_with_only_four_fields(tmp_path):
    web = Search()
    assert run(MS, web, tmp_path)["failure"] is None
    count, rows = web.points.calls
    assert count["where"] == "master_ai_id in (31,1001,1002,2001,2002,2003,2004)"
    assert rows["outFields"] == "master_ai_id,latitude,longitude,county_desc" and rows["returnGeometry"] == "false"
    assert MS.POINT_LAYER.url == ("https://mgis19.mdeq.ms.gov/arcgis/rest/services/Hosted/Current_ENSITE_Data/"
                                  "FeatureServer/0")


def test_ids_are_asked_in_lists_of_at_most_900_joined_by_or():
    w = AP.where(KY.POINT_LAYER, [str(i) for i in range(1901, 0, -1)])
    parts = w.split(" OR ")
    assert len(parts) == 3 and all(p.startswith("MASTER_AI_ID in (") for p in parts)
    assert [len(p.split("(")[1].rstrip(")").split(",")) for p in parts] == [900, 900, 101]
    assert parts[0].startswith("MASTER_AI_ID in (1,2,3,") and parts[2].endswith(",1901)")


def test_kentucky_points_by_rule(tmp_path):
    e = run(KY, Service(), tmp_path)
    recs = saved(tmp_path, KY.SOURCE_ID)
    pts = {k: (r["lat"], r["lon"]) for k, r in recs.items() if r["lat"] is not None}
    assert pts == {"9001": (37.5, -85.5),          # one row, inside its county
                   "9002": (38.003, -85.5),        # within 500 m of its county's outline
                   "9006": (37.25, -85.25),        # two rows that agree
                   "9009": (37.75, -85.75),        # the layer's county field differs: counted only
                   "9010": (37.5, -84.5)}
    for k, r in recs.items():
        if k in pts:
            assert (r["point_basis"], r["point_words"]) == ("not_stated", None)
            assert "point_method_as_written" not in r and "point_outside_box" not in r
        else:
            assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
            assert "point_not_a_coordinate" not in r
    assert e["last_run"]["notes"] == {
        "operations with construction approvals only": 2,
        AP.KEPT: 5, AP.NO_ROW: 1, AP.SEVERAL_ROWS: 1, AP.NOT_A_COORDINATE: 2,
        AP.PREFIX + CO.OUTSIDE_COUNTY: 1, AP.COUNTY_DIFFERS: 1,
        "operations without a point": 5}
    line = base.log_line(e)
    assert "37.5" not in line and "9001" not in line and "Example" not in line


def test_mississippi_points_by_rule_and_the_records_without_one_keep_their_permits(tmp_path):
    e = run(MS, Search(), tmp_path)
    recs = saved(tmp_path, MS.SOURCE_ID)
    assert {k: (r["lat"], r["lon"]) for k, r in recs.items() if r["lat"] is not None} == {
        "31": (32.5, -89.5), "1001": (32.4, -89.4), "2001": (32.5, -88.5), "2003": (32.6, -88.6)}
    assert {r["point_basis"] for r in recs.values() if r["lat"] is not None} == {"not_stated"}
    assert recs["1002"]["lat"] is None and recs["2002"]["lat"] is None and recs["2004"]["lat"] is None
    assert recs["1001"]["link_ids"] == {"ms_ai_id": "1001", "npdes_permit": "MSG220901"}
    n = e["last_run"]["notes"]
    assert (n[AP.KEPT], n[AP.NO_ROW], n[AP.NOT_A_COORDINATE], n[AP.PREFIX + CO.OUTSIDE_COUNTY]) == (4, 1, 1, 1)
    assert AP.COUNTY_DIFFERS not in n and n["operations without a point"] == 3


def test_every_record_with_the_layers_point_passes_the_shared_check(tmp_path):
    for mod, web in ((KY, Service()), (MS, Search())):
        assert run(mod, web, tmp_path)["failure"] is None
        for r in saved(tmp_path, mod.SOURCE_ID).values():
            check_operation(r)
            assert list(r)[:len(KEYS)] == [k for k in KEYS if k in r][:len(KEYS)]


@pytest.mark.parametrize("pair", [(0, -85.5), (37.5, 0), (None, None), (91.0, -85.5), (37.5, -181.0),
                                  (float("nan"), -85.5), (True, -85.5), ("37.5", "-85.5")])
def test_a_pair_that_is_no_coordinate_is_no_point(pair):
    rec = ky()[0]["9001"]
    out, tally = AP.give_points([rec], [{"id": "9001", "lat": pair[0], "lon": pair[1], "county": None}], "not_stated")
    assert out[0]["lat"] is None and out[0]["point_basis"] == "none" and tally == {AP.NOT_A_COORDINATE: 1}


@pytest.mark.parametrize("county,word", [
    (None, CO.NO_COUNTY_NAMED), ("  ", CO.NO_COUNTY_NAMED), ("Nowhere", CO.COUNTY_NOT_FOUND),
    ("Demo", CO.OUTSIDE_COUNTY)])
def test_the_county_rule_gives_no_point_and_counts_its_word(county, word):
    rec = dict(ky()[0]["9001"], county_as_written=county)
    out, tally = AP.give_points([rec], [{"id": "9001", "lat": 37.5, "lon": -85.5, "county": None}], "not_stated")
    assert out[0]["lat"] is None and tally == {AP.PREFIX + word: 1}


def test_the_county_rule_matches_names_as_the_export_does():
    for name in ("Sample", "SAMPLE COUNTY", "sample county"):
        rec = dict(ky()[0]["9001"], county_as_written=name)
        out, tally = AP.give_points([rec], [{"id": "9001", "lat": 37.999, "lon": -85.5, "county": None}], "x")
        assert out[0]["lat"] == 37.999 and tally == {AP.KEPT: 1}, name


def test_a_point_just_past_500_m_of_the_county_is_left_out():
    rec = ky()[0]["9001"]
    inside, _ = AP.give_points([rec], [{"id": "9001", "lat": 38.004, "lon": -85.5, "county": None}], "not_stated")
    outside, tally = AP.give_points([rec], [{"id": "9001", "lat": 38.0046, "lon": -85.5, "county": None}],
                                    "not_stated")
    assert inside[0]["lat"] == 38.004 and outside[0]["lat"] is None
    assert tally == {AP.PREFIX + CO.OUTSIDE_COUNTY: 1}


def test_a_state_with_no_county_file_or_an_unusable_outline_gives_no_point(tmp_path, monkeypatch):
    rec = ky()[0]["9001"]
    row = [{"id": "9001", "lat": 37.5, "lon": -85.5, "county": None}]
    monkeypatch.setattr(CO, "COUNTY_DIR", tmp_path)
    assert AP.give_points([rec], row, "not_stated")[1] == {AP.PREFIX + CO.NO_COUNTY_FILE: 1}
    doc = json.loads((FIX / "agency-counties" / "ky-counties.json").read_text())
    doc["counties"][0]["geometry"]["coordinates"] = [[[-86, 37], [-85, 38], [-85, 37], [-86, 38], [-86, 37]]]
    (tmp_path / "ky-counties.json").write_text(json.dumps(doc))      # a self-crossing ring
    out, tally = AP.give_points([rec], row, "not_stated")
    assert out[0]["lat"] is None and tally == {AP.PREFIX + CO.NO_USABLE_OUTLINE: 1}


def test_the_reader_and_the_export_share_one_county_rule(monkeypatch):
    from export import operations as OPS
    calls = []
    monkeypatch.setattr(CO, "county_miss", lambda *a, **k: calls.append((a, k)) or "x")
    rec = dict(ky()[0]["9001"])
    assert OPS.county_miss(rec, (37.5, -85.5), {}) == "x"
    assert AP.give_points([rec], [{"id": "9001", "lat": 37.5, "lon": -85.5, "county": None}], "s")[1] == {
        AP.PREFIX + "x": 1}
    assert [a[:4] for a, _ in calls] == [("KY", "Sample", 37.5, -85.5)] * 2
    assert calls[0][1]["outside"] == OPS.OUTSIDE_COUNTY and calls[0][1]["county_dir"] == OPS.COUNTY_DIR
    assert (OPS.NO_COUNTY_FILE, OPS.COUNTY_NOT_FOUND, OPS.NO_COUNTY_NAMED, OPS.NO_USABLE_OUTLINE) == (
        CO.NO_COUNTY_FILE, CO.COUNTY_NOT_FOUND, CO.NO_COUNTY_NAMED, CO.NO_USABLE_OUTLINE)


@pytest.mark.parametrize("change,kind", [
    (dict(count=12), "count_mismatch"),                               # the layer's count differs from its rows
    (dict(cut=True), "count_mismatch"),                               # the answer says it was cut short
    (dict(extra={"MASTER_AI_NAME": "Example Name"}), "columns"),      # a column not asked for
    (dict(fields=[{"name": "MASTER_AI_ID", "type": "esriFieldTypeString"}]), "columns"),
    (dict(error=True), "refused"),
])
def test_a_fault_of_the_layer_fails_the_read_and_keeps_the_last_good(tmp_path, change, kind):
    assert run(KY, Service(), tmp_path)["failure"] is None
    e = run(KY, Service(points=Points(KY.POINT_LAYER, KY_POINTS, **change)), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_run"]["outcome"] == "failed"
    assert e["last_good"]["read_at"] == AT


def test_a_row_of_an_id_not_asked_for_fails_the_read(tmp_path):
    class Other(Points):
        def __call__(self, url, **kw):
            r = super().__call__(url, **kw)
            if kw["data"].get("returnCountOnly") != "true":
                d = json.loads(r.content)
                d["features"][0]["attributes"]["MASTER_AI_ID"] = 99999
                r._content = json.dumps(d).encode()
            return r
    e = run(KY, Service(points=Other(KY.POINT_LAYER, KY_POINTS)), tmp_path)
    assert e["failure"]["kind"] == "malformed"


def test_mississippis_double_ids_are_read_as_whole_numbers():
    assert AP._id(2324.0) == "2324" and AP._id(2324) == "2324"
    assert AP._id(2324.5) is None and AP._id(0) is None and AP._id("2324") is None and AP._id(True) is None


def test_versions_raised_and_an_older_saved_read_stays_exportable():
    from export import operations as OPS
    assert (KY.VERSION, MS.VERSION) == (3, 3)
    for sid in (KY.SOURCE_ID, MS.SOURCE_ID):
        assert not OPS.saved_too_old(sid, {"version": 2})


def test_the_repositorys_kentucky_county_file():
    doc = json.loads((ROOT / "data" / "reference" / "ky-counties.json").read_text())
    assert doc["state"] == "KY" and len(doc["counties"]) == 120
    assert all(c["geoid"].startswith("21") and len(c["geoid"]) == 5 for c in doc["counties"])
    assert len({c["geoid"] for c in doc["counties"]}) == 120
    assert doc["source"]["url"].endswith("where=STATE%3D%2721%27&outFields=NAME,GEOID,BASENAME&returnGeometry=true"
                                         "&maxAllowableOffset=0.001&outSR=4326&f=geojson")


def test_source_files_say_where_the_point_comes_from_and_what_the_layer_says_of_it():
    ky_reg, ms_reg = registry(KY.SOURCE_ID), registry(MS.SOURCE_ID)
    ky_text = (ROOT / "data" / "sources" / "ky-eec-kndop.yaml").read_text()
    ms_text = (ROOT / "data" / "sources" / "ms-mdeq-afo.yaml").read_text()
    assert "Agency Interests" in ky_reg["description"] and "county the list names" in ky_reg["description"]
    assert '"Location of active agency interests in Tempo with a lat/long.' in ky_text
    assert KY.POINT_LAYER.url in ky_text and MS.POINT_LAYER.url in ms_text
    assert "does not say what" in ms_reg["description"] and "county the list names" in ms_reg["description"]
    # EPA's point stays the second choice, and the source file says which comes first
    assert ms_reg["points_from_epa"] is True and "comes first" in ms_text
    assert ms_reg["note"].startswith("The department's search lists active permits and coverages;")
    for text in (ky_text, ms_text):
        assert "No point is taken from another source" not in text


class Missing(Points):
    """The layer's rows with one attribute key left out of some rows (all when keys is None), the count and the field
    list unchanged."""

    def __init__(self, layer, rows, drop, keys=None):
        super().__init__(layer, rows)
        self.drop, self.keys = drop, keys

    def __call__(self, url, **kw):
        r = super().__call__(url, **kw)
        if kw["data"].get("returnCountOnly") != "true":
            d = json.loads(r.content)
            for f in d["features"]:
                a = f["attributes"]
                if self.keys is None or a[self.layer.id_field] in self.keys:
                    a.pop(self.drop)
            r._content = json.dumps(d).encode()
        return r


@pytest.mark.parametrize("mod,web,layer,rows,drop,one", [
    (KY, Service, KY.POINT_LAYER, KY_POINTS, "LATITUDE", 9001),
    (MS, Search, MS.POINT_LAYER, MS_POINTS, "latitude", 31.0),
])
@pytest.mark.parametrize("which", ["one", "every"])
def test_a_row_lacking_a_field_asked_for_fails_the_read_and_keeps_the_last_good(tmp_path, mod, web, layer, rows,
                                                                                drop, one, which):
    first = run(mod, web(), tmp_path)
    assert first["failure"] is None
    kept = saved(tmp_path, mod.SOURCE_ID)
    e = run(mod, web(points=Missing(layer, rows, drop, [one] if which == "one" else None)), tmp_path, LATER)
    assert e["failure"]["kind"] == "malformed" and e["last_run"]["outcome"] == "failed"
    assert e["last_good"]["read_at"] == AT and saved(tmp_path, mod.SOURCE_ID) == kept


@pytest.mark.parametrize("mod,web,layer,rows,lat,one", [
    (KY, Service, KY.POINT_LAYER, KY_POINTS, "LATITUDE", 9001),
    (MS, Search, MS.POINT_LAYER, MS_POINTS, "latitude", 31.0),
])
def test_an_explicit_null_latitude_is_accepted_as_no_coordinate_and_counted(tmp_path, mod, web, layer, rows, lat, one):
    base_n = run(mod, web(), tmp_path / "a")["last_run"]["notes"].get(AP.NOT_A_COORDINATE, 0)
    nulled = [dict(a, **{lat: None}) if a[layer.id_field] == one else a for a in rows]
    e = run(mod, web(points=Points(layer, nulled)), tmp_path / "b")
    assert e["failure"] is None and e["last_run"]["notes"][AP.NOT_A_COORDINATE] == base_n + 1
    assert saved(tmp_path / "b", mod.SOURCE_ID)[str(int(one))]["lat"] is None
