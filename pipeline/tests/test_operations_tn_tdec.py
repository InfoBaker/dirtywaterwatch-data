"""The reader of the Tennessee Division of Water Resources' permits of concentrated animal feeding operations
(operations/tn_tdec_cafo.py): the DataViewer's "Permits" report (an Oracle APEX interactive report: its page, then
its CSV in the page's session) and the division's own points (its "Water Resources Permits" map layer), on invented
rows in the list's own columns and value forms (fixtures/operations/tn-permits.csv, tn-permits-layer.json,
tn-permits-points.json, agency-counties/tn-counties.json). Every name, place and number in them is invented.
Expected mappings are written out here, never read from the reader's own tables.
Run from pipeline/: python -m pytest tests/test_operations_tn_tdec.py -q
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from export import operations as export_ops
from operations import agency_points as AP, base, counties as CO, schema, tn_tdec_cafo as TN
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-22T07:41:00Z"
LATER = "2026-12-29T07:41:00Z"
TN_CSV = (FIX / "tn-permits.csv").read_bytes()
TN_LAYER = json.loads((FIX / "tn-permits-layer.json").read_text())
TN_POINTS = json.loads((FIX / "tn-permits-points.json").read_text())
SESSION = "4242424242424"
CSV_ROWS = 16                # the fixture's rows (the page's count)


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.setattr(CO, "COUNTY_DIR", FIX / "agency-counties")     # invented squares, never the real files


def response(url: str, body: bytes, status: int = 200, kind: str = "text/html") -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": kind})
    return r


def page(count=CSV_ROWS, filters=(("Row text contains 'CAFO'", True),), session=SESSION, main=True,
         label="{a} - {b} of {n}", region="DWR_PERMITS", instance=True) -> bytes:
    """The report page in the viewer's own markup: the settings with its filters, the pagination label twice, the
    session's p_instance."""
    items = "".join(
        f'<li class="a-IRR-controls-item a-IRR-controls-item--filter"><span class="a-IRR-controls-cell">'
        f'<input class="a-IRR-controlsCheckbox" data-setting="filter" data-filter-id="9{i}" type="checkbox" '
        f'id="control_9{i}"{" checked=" + chr(34) + "checked" + chr(34) if on else ""} /></span>'
        f'<span class="a-IRR-controls-cell a-IRR-controls-cell--label"><button type="button" '
        f'data-setting="filter" data-filter-id="9{i}"><span aria-hidden="true" id="control_text_9{i}">'
        f'{html.escape(text)}</span></button></span></li>'
        for i, (text, on) in enumerate(filters))
    pag = label.format(a=1, b=min(50, count), n=f"{count:,}")
    body = (f'<html><body><form><input type="hidden" name="p_flow_id" value="2005" id="pFlowId" />'
            + (f'<input type="hidden" name="p_instance" value="{session}" id="pInstance" />' if instance else "")
            + '<main id="main">'
            f'<div class="a-IRR-container"><div class="a-MediaBlock a-IRR-controlsContainer" id="{region}_control_panel">'
            f'<div class="a-MediaBlock-content"><ul role="none" class="a-IRR-controls">{items}</ul></div></div>'
            f'<div id="{region}_data_panel"><table class="a-IRR-table"><tr><td>x</td></tr></table>'
            f'<span class="a-IRR-pagination-label">{pag}</span></div>'
            f'<span class="a-IRR-pagination-label">{pag}</span></div>'
            + ("</main>" if main else "") + "</form></body></html>")
    return body.encode()


class PermitLayer:
    """The division's map layer: its description, the count and offset pages of the fixture rows of the types a where
    names, with only the columns asked for."""

    def __init__(self, rows=None, layer=None, count_offset=0, extra_field=None):
        self.rows = TN_POINTS if rows is None else rows
        self.layer = TN_LAYER if layer is None else layer
        self.count_offset, self.extra_field, self.queries = count_offset, extra_field, []

    def matching(self, where: str) -> list:
        m = re.fullmatch(r"PERMIT_TYPE IN \(((?:'[A-Za-z-]+',?)+)\)", where)
        assert m, where
        types = set(re.findall(r"'([A-Za-z-]+)'", m.group(1)))
        return sorted((f for f in self.rows if f["attributes"]["PERMIT_TYPE"] in types),
                      key=lambda f: f["attributes"]["OBJECTID"])

    def __call__(self, url, **kw):
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer).encode(), kind="application/json")
        self.queries.append(q)
        feats = self.matching(q["where"])
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(feats) + self.count_offset}).encode(),
                            kind="application/json")
        assert q["orderByFields"] == "OBJECTID ASC" and q["returnGeometry"] == "false"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = q["outFields"].split(",") + ([self.extra_field] if self.extra_field else [])
        fields = {f["name"]: f for f in self.layer["fields"]}
        page_ = [{"attributes": {k: f["attributes"][k] for k in want}} for f in feats[off:off + n]]
        return response(url, json.dumps({"fields": [fields[k] for k in want if k in fields], "features": page_}).encode(),
                        kind="application/json")


class Viewer:
    """The DataViewer (the page, which opens a session, and the CSV in it) and the division's map layer."""

    def __init__(self, body: bytes = TN_CSV, page_body: bytes | None = None, status: int = 200, layer=None,
                 csv_status: int = 200):
        self.body, self.status, self.csv_status = body, status, csv_status
        self.page = page() if page_body is None else page_body
        self.layer = layer or PermitLayer()
        self.calls = []

    def __call__(self, url, **kw):
        self.calls.append((url, kw.get("allow_redirects"), "data" in kw or "json" in kw))
        if url.startswith(TN.POINT_LAYER):
            return self.layer(url, **kw)
        if url == TN.PAGE_URL:
            return response(TN.BASE + f"f?p=2005:34001:{SESSION}:", self.page, self.status)
        assert url == TN.csv_url(SESSION), url
        return response(url, self.body, self.csv_status, kind="text/csv")


def run(web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=TN.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(TN, ctx, state)


def saved(state: Path) -> dict:
    return {r["source_key"]: r for r in json.loads((state / "tn-tdec-cafo.json").read_text())["operations"]}


def rows_of(body: bytes = TN_CSV) -> list[dict]:
    return TN.table(body, CSV_ROWS)


def build(body: bytes = TN_CSV):
    recs, dropped, notes, withheld = TN.build(rows_of(body), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def csv_with(change, rows_expected=None) -> bytes:
    """The fixture with its rows (lists of cells, the header first) changed by change()."""
    rows = list(csv.reader(io.StringIO(TN_CSV.decode("utf-8"), newline=""), strict=True))
    rows = change(rows)
    buf = io.StringIO(newline="")
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue().encode()


COL = {c: i for i, c in enumerate(TN.COLUMNS)}


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ------------------------------------------------------------------ the read

def test_reads_the_page_then_the_csv_in_its_session_then_the_divisions_points(tmp_path):
    web = Viewer()
    e = run(web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    urls = [u for u, _r, _p in web.calls]
    # the page (the report reset and cleared, the row search "CAFO"), following the redirect into its session; the
    # CSV in that session with the same items, no redirect followed; then the layer's description, count and rows
    assert urls[:2] == [TN.BASE + "f?p=2005:34001:::NO:RIR,CIR:IR_ROWFILTER:CAFO",
                        TN.BASE + f"f?p=2005:34001:{SESSION}:CSV::RIR,CIR:IR_ROWFILTER:CAFO"]
    assert [r for _u, r, _p in web.calls[:2]] == [True, False]
    assert urls[2] == f"{TN.POINT_LAYER}?f=json" and all(u.startswith(f"{TN.POINT_LAYER}/query?") for u in urls[3:])
    assert len(urls) == 5 and not any(p for _u, _r, p in web.calls)            # GETs only
    assert e["last_run"]["rows_read"] == e["last_run"]["stated_count"] == CSV_ROWS
    assert e["last_run"]["requests"] == 5


def test_the_page_and_the_csv_go_through_one_requests_session(tmp_path, monkeypatch):
    """With no getter of a test's, the read hands the transport one requests.Session's get for the page and the CSV,
    so the session's cookies go with the CSV and the transport keeps a proxied session's exit for it."""
    getters, web = [], Viewer()

    def http_get(url, get=None, **kw):
        getters.append((url, get))
        return web(url, **kw)
    monkeypatch.setattr(base, "http_get", http_get)
    ctx = base.Context(source_id=TN.SOURCE_ID, read_at=AT, meter=base.Meter(), get=None, sleep=lambda s: None)
    e = base.run_source(TN, ctx, tmp_path)
    assert e["failure"] is None
    (u1, g1), (u2, g2) = getters[:2]
    assert (u1, u2) == (TN.PAGE_URL, TN.csv_url(SESSION))
    assert isinstance(getattr(g1, "__self__", None), requests.Session) and g1.__self__ is g2.__self__
    assert ctx.meter.requests == 5          # the read's requests counted on the run's own meter


@pytest.mark.parametrize("body,kind", [
    (page(count=CSV_ROWS + 1), "count_mismatch"),                                      # rows differ from the count
    (page(filters=(("Row text contains 'CAFO'", True), ("Status not in 'Inactive, Withdrawn'", True))), "refused"),
    (page(filters=(("Status not in 'Inactive, Withdrawn'", True),)), "refused"),
    (page(filters=()), "refused"),                                                      # no row search shown
    (page(main=False), "malformed"),                                                    # cut short
    (page(label="{a} - {b} of more than {n}"), "count_mismatch"),                       # the report's cap
    (page(label="{a} - {b}"), "count_mismatch"),                                        # no count
    (page(count=100_000), "count_mismatch"),
    (page(instance=False), "refused"),                                                  # no session
    (page(region="DWR_OTHER"), "refused"),                                              # another report's settings
])
def test_a_page_that_fails_its_checks_keeps_the_last_good(tmp_path, body, kind):
    assert run(Viewer(), tmp_path)["failure"] is None
    e = run(Viewer(page_body=body), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["read_at"] == AT, kind


def test_the_unchecked_filter_does_not_count_as_active():
    n, s = TN.read_page(page(filters=(("Row text contains 'CAFO'", True), ("Status not in 'Inactive, Withdrawn'", False))))
    assert (n, s) == (CSV_ROWS, SESSION)


@pytest.mark.parametrize("body,kind", [
    (TN_CSV.replace(b"Permit Type", b"Permit Kind", 1), "columns"),                    # a heading changed
    (TN_CSV.replace(b"Permittee Name,", b"", 1), "malformed"),                         # a column gone
    (TN_CSV[:-1], "malformed"),                                                         # no line break at the end
    (TN_CSV[: TN_CSV.rindex(b"\n", 0, len(TN_CSV) - 1) + 1], "count_mismatch"),        # a row short of the count
    (b"<!DOCTYPE html><html><body>session expired</body></html>\n", "refused"),        # a page, not the CSV
    (b"", "malformed"),
])
def test_a_csv_that_fails_its_checks_keeps_the_last_good(tmp_path, body, kind):
    assert run(Viewer(), tmp_path)["failure"] is None
    e = run(Viewer(body=body), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["read_at"] == AT, kind


@pytest.mark.parametrize("status,kind", [(500, "server_error"), (403, "refused"), (202, "refused")])
def test_a_refused_answer_keeps_the_last_good(tmp_path, status, kind):
    assert run(Viewer(), tmp_path)["failure"] is None
    e = run(Viewer(status=status), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["count"] == 11


def test_a_read_far_below_the_last_good_is_held(tmp_path):
    assert run(Viewer(), tmp_path)["failure"] is None
    body = csv_with(lambda rows: rows[:3])
    e = run(Viewer(body=body, page_body=page(count=2)), tmp_path, LATER)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] == 2 and e["last_good"]["count"] == 11


# ------------------------------------------------------------------ rows and records

def test_records_by_field():
    recs, dropped, notes, withheld = build()
    r = recs["TNA009901"]
    assert r["operation_id"] == "tn-tdec-cafo:TNA009901" and r["state"] == "TN"
    assert r["name_as_written"] == "Example Ridge Poultry"
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"], r["county_as_written"]) == (
        "100 Example Road", "location", "Exampleton", "Sample")
    assert r["permits"] == [{"number": "TNA009901", "kind_as_written": "CAFO"}]
    assert r["status_as_written"] == "Active" and r["norm"] == {"family": "not_stated", "status": "in_force",
                                                                "class_as_listed": None}
    assert r["dates_as_written"] == {"Issued Date": "2021-03-01", "Effective Date": "2021-04-01",
                                     "Expiration Date": "2026-03-31"}
    assert r["type_as_written"] is None and r["animals_as_written"] == [] and r["record_url"] is None
    assert r["link_ids"] == {"npdes_permit": "TNA009901"}
    assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")         # before the points are given
    assert recs["SOPC09903"]["permits"] == [{"number": "SOPC09903", "kind_as_written": "CAFO-NoD"}]
    assert recs["SOPCD9905"]["dates_as_written"] == {}                             # blank dates are no entry
    assert recs["TN0099912"]["name_as_written"] == "  Example Space Farm"           # as written, leading blanks kept


def test_one_record_a_permit_number_and_the_rows_left_out_are_counted():
    recs, dropped, notes, withheld = build()
    assert sorted(recs) == ["SOP-09906", "SOPC09903", "SOPC09907", "SOPC09910", "SOPC09911", "SOPCD9905",
                            "SOPCE9904", "TN0099902", "TN0099912", "TNA009901", "TNA009908"]
    # the general permit itself (County Statewide) and a number outside the division's forms are no operation
    assert dropped == {"the general permits themselves (County Statewide)": 1, "key outside its pattern": 1,
                       "rows of one number that disagree": 2}
    assert withheld == ["TNA009909"]                         # two rows of one number that disagree: not published
    assert notes["rows repeated word for word"] == 1        # a row repeated word for word is one


@pytest.mark.parametrize("number,ok", [
    ("TN0012345", True), ("TNA001234", True), ("TNU123456", False), ("SOPC00123", True), ("SOPCD0032", True),
    ("SOPCE0001", True), ("SOP-09031", True), ("TEST2013", False), ("TN001234", False), ("TNA0012345", False),
    ("SOPC0012", False), ("SOP09031", False), ("tn0012345", False), ("TNR123456", False), (" TN0012345", True)])
def test_the_permit_number_forms(number, ok):
    body = csv_with(lambda rows: [rows[0], [number, *rows[1][1:]]])
    recs, dropped, _notes, _w = TN.build(TN.table(body, 1), AT)
    assert (len(recs) == 1) is ok and (dropped == {} if ok else dropped == {"key outside its pattern": 1})


def test_the_federal_number_forms_alone_go_to_link_ids():
    recs = build()[0]
    with_npdes = sorted(k for k, r in recs.items() if "npdes_permit" in r["link_ids"])
    # TN0 and six digits (an individual NPDES permit) and TNA and six digits (a coverage under the general NPDES
    # permit); the state operating permits (SOPC, SOPCD, SOPCE, SOP-) are not NPDES permits
    assert with_npdes == ["TN0099902", "TN0099912", "TNA009901", "TNA009908"]
    assert build()[2]["operations with a federal permit number"] == 4
    for k in with_npdes:
        assert recs[k]["link_ids"]["npdes_permit"] == k and base.PERMIT_NUMBER.fullmatch(k)


def test_every_status_word_mapped_written_out():
    # Active and Reissuance in force (a permit continued while it is reissued); Inactive not; Denial (a proposal: a
    # permit being reissued may still be continued), New (a proposed permit whose dates may show it issued) and
    # Incomplete (the division: it "may be in effect") not stated
    assert TN.STATUS == {"Active": "in_force", "Reissuance": "in_force", "Inactive": "not_in_force",
                         "Denial": "not_stated", "New": "not_stated", "Incomplete": "not_stated"}
    recs = build()[0]
    seen = {r["status_as_written"]: r["norm"]["status"] for r in recs.values()}
    assert seen == TN.STATUS


@pytest.mark.parametrize("word", ["Withdrawn", "Expired", "active", "Pending", ""])
def test_another_status_word_stops_the_read(tmp_path, word):
    assert run(Viewer(), tmp_path)["failure"] is None
    body = csv_with(lambda rows: [*rows[:2], [*rows[2][:COL["Status"]], word, *rows[2][COL["Status"] + 1:]],
                                  *rows[3:]])
    e = run(Viewer(body=body), tmp_path, LATER)
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"]["read_at"] == AT


def test_the_permit_types_kept_and_the_others():
    assert TN.TYPES == ("CAFO", "CAFO-I", "CAFO-Individual", "CAFO-NoD", "CAFO-NoDE", "CAFO-SOP")
    recs = build()[0]
    assert {r["permits"][0]["kind_as_written"] for r in recs.values()} == set(TN.TYPES)


@pytest.mark.parametrize("word", ["AFO", "Cafo", "CAFO-X", "", "Example Type"])
def test_a_permit_type_the_viewer_does_not_define_stops_the_read(word):
    body = csv_with(lambda rows: [rows[0], [*rows[1][:COL["Permit Type"]], word, *rows[1][COL["Permit Type"] + 1:]]])
    with pytest.raises(base.UnknownWord):
        TN.build(TN.table(body, 1), AT)


@pytest.mark.parametrize("value", ["2026-06-09", "6/9/2026", "09-Jun-2026", "31-FEB-2026", "9-JUN-2026"])
def test_a_date_in_another_form_stops_the_read(value):
    body = csv_with(lambda rows: [rows[0], [*rows[1][:COL["Issued Date"]], value, *rows[1][COL["Issued Date"] + 1:]]])
    with pytest.raises(base.ReadError) as e:
        TN.build(TN.table(body, 1), AT)
    assert e.value.kind == "columns"


def test_mail_only_placeholder_and_contact_values_are_no_address_and_never_reach_a_record():
    recs, _d, notes, _w = build()
    r = recs["SOPC09910"]
    assert r["address_as_written"] is None and r["address_basis"] is None and r["town_as_written"] is None
    assert r["name_as_written"] is None and notes["operations without a name"] == 1
    assert recs["SOPC09911"]["address_as_written"] is None and notes[base.CONTACT_NOTE] == 1
    for rec in recs.values():
        check_operation(rec)


def test_the_permittee_project_rating_and_field_office_never_reach_a_record(tmp_path):
    assert run(Viewer(), tmp_path)["failure"] is None
    text = (tmp_path / "tn-tdec-cafo.json").read_text()
    for word in ("Example Holder", "Example Former Name Farm", "Example Project Farm", "Minor", "N/A",
                 "Example Field Office", "Example Layer Holder", "1 Example Layer Road", "Demo site"):
        assert word not in text, word
    for r in saved(tmp_path).values():
        assert not any(schema.reads_as_contact(s) for s in strings(r))


def test_ids_and_records_are_independent_of_row_order():
    rows = rows_of()
    a = TN.build(rows, AT)
    b = TN.build(list(reversed(rows)), AT)
    assert sorted(a[0], key=lambda r: r["operation_id"]) == sorted(b[0], key=lambda r: r["operation_id"])
    assert a[1:] == b[1:]


# ------------------------------------------------------------------ the division's own points

def test_the_divisions_point_inside_the_county_the_list_names(tmp_path):
    web = Viewer()
    e = run(web, tmp_path)
    recs = saved(tmp_path)
    r = recs["TNA009901"]
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"]) == (36.0, -86.5, "not_stated", None)
    assert "point_method_as_written" not in r
    assert recs["SOPC09903"]["lat"] == 35.75
    # the list names Other County; the layer's point lies in Sample County: no point
    assert recs["TN0099902"]["lat"] is None and recs["TN0099902"]["point_basis"] == "none"
    assert recs["SOPCD9905"]["lat"] is None                                  # the layer gives no coordinate
    assert recs["SOPC09907"]["lat"] == 35.9                                  # inside Other County
    notes = e["last_run"]["notes"]
    assert notes[AP.KEPT] == 3 and notes[AP.NOT_A_COORDINATE] == 1
    assert notes[AP.PREFIX + CO.OUTSIDE_COUNTY] == 1 and notes[AP.NO_ROW] == 6
    assert notes[AP.NO_POINT] == 8
    # the general permit's row and the withheld number's row are of no record: counted, unused
    assert notes[TN.LAYER_UNUSED] == 2


def test_the_layer_is_asked_for_the_kept_types_and_five_columns_only(tmp_path):
    web = Viewer()
    run(web, tmp_path)
    qs = web.layer.queries
    assert [q.get("returnCountOnly") for q in qs] == ["true", None]
    assert {q["where"] for q in qs} == {"PERMIT_TYPE IN ('CAFO','CAFO-I','CAFO-Individual','CAFO-NoD','CAFO-NoDE',"
                                        "'CAFO-SOP')"}
    assert qs[1]["outFields"].split(",") == ["OBJECTID", "PERMIT_NUMBER", "PERMIT_TYPE", "LATITUDE", "LONGITUDE",
                                             "COUNTY"]
    assert "PERMITTEE_NAME" not in json.dumps(qs)


@pytest.mark.parametrize("layer,kind", [
    (PermitLayer(count_offset=1), "page_short"),                    # fewer rows than the count
    (PermitLayer(extra_field="PERMITTEE_NAME"), "columns"),               # a column not asked for
    (PermitLayer(layer={**TN_LAYER, "maxRecordCount": 0}), "malformed"),
    (PermitLayer(layer={**TN_LAYER, "fields": [f for f in TN_LAYER["fields"] if f["name"] != "LATITUDE"]}),
     "columns"),
])
def test_a_fault_of_the_layer_keeps_the_last_good(tmp_path, layer, kind):
    assert run(Viewer(), tmp_path)["failure"] is None
    e = run(Viewer(layer=layer), tmp_path, LATER)
    assert e["failure"]["kind"] == kind and e["last_good"]["read_at"] == AT, kind


def test_a_row_of_a_type_not_asked_for_or_without_a_number_stops_the_read(tmp_path):
    other = json.loads(json.dumps(TN_POINTS))
    other[0]["attributes"]["PERMIT_TYPE"] = "SOP"

    class Odd(PermitLayer):
        def matching(self, where):
            return sorted(self.rows, key=lambda f: f["attributes"]["OBJECTID"])
    e = run(Viewer(layer=Odd(rows=other)), tmp_path)
    assert e["failure"]["kind"] == "malformed"
    blank = json.loads(json.dumps(TN_POINTS))
    blank[0]["attributes"]["PERMIT_NUMBER"] = None
    e = run(Viewer(layer=PermitLayer(rows=blank)), tmp_path)
    assert e["failure"]["kind"] == "malformed"


# ------------------------------------------------------------------ the shared check, the source file, the fixtures

def test_records_pass_the_shared_check_with_every_key(tmp_path):
    run(Viewer(), tmp_path)
    for r in saved(tmp_path).values():
        check_operation(r)
        assert set(KEYS) - set(schema.OPTIONAL) <= set(r)


def registry() -> dict:
    return yaml.safe_load((ROOT / "data" / "sources" / "tn-tdec-cafo.yaml").read_text())


def test_the_source_file_names_the_reader_its_status_table_and_its_counts():
    reg = registry()
    assert reg["id"] == TN.SOURCE_ID and reg["states"] == ["TN"] and reg["role"] == "permits"
    assert reg["cadence"] == "weekly" and reg["enabled"] is True and reg["kind"] == "csv"
    assert "does not record releases" in reg["description"]
    assert not any(w in reg["name"] for w in ("page", "search", "API", "report", "APEX", "DataViewer"))
    assert reg.get("points_from_epa") is None and "lists_only_current" not in reg and "gives_no_status" not in reg
    assert reg.get("data_date") is None
    assert export_ops.listed_as(reg, TN.SOURCE_ID) == "concentrated animal feeding operation"
    note = export_ops.note(reg, TN.SOURCE_ID)
    assert note and len(note) <= 220 and note.endswith(".")
    assert reg["status_table"] == {w: s for w, s in TN.STATUS.items()}
    assert set(reg["status_basis"]) == set(TN.STATUS) | {"read", "viewer_page", "division_page"}
    assert reg["url"] == TN.REPORT_URL


def test_the_source_file_and_reader_say_nothing_of_where_they_were_measured_from():
    text = (ROOT / "data" / "sources" / "tn-tdec-cafo.yaml").read_text() + (TN.__doc__ or "")
    for word in ("this Mac", " Mac ", "Mac's", "laptop", "this machine", "locally", "proxy helper"):
        assert word not in text, word


def test_fixtures_hold_invented_names_only():
    for r in rows_of():
        assert r["Site Name"].strip() == "" or r["Site Name"].strip().startswith("Example ")
        assert r["Permittee Name"].startswith(("Example ", "General Example "))
    for f in TN_POINTS:
        assert f["attributes"]["PERMITTEE_NAME"].startswith("Example ")


def test_a_row_of_another_permit_type_the_search_brings_is_counted_and_kept_nowhere():
    # the row search matches "CAFO" in any column: a row of one of the viewer's other types is no operation
    body = csv_with(lambda rows: [rows[0], [rows[1][0], "Example CAFO Road Site", *rows[1][2:4], "Biosolids",
                                            *rows[1][5:]]])
    recs, dropped, _notes, _w = TN.build(TN.table(body, 1), AT)
    assert not recs and dropped == {"rows of permit type Biosolids": 1}


def test_a_type_or_status_with_a_leading_blank_is_not_one_of_the_tables_words():
    for col, word in ((4, " CAFO"), (5, " Active")):
        body = csv_with(lambda rows, c=col, w=word: [rows[0], [*rows[1][:c], w, *rows[1][c + 1:]]])
        with pytest.raises(base.ReadError):
            TN.build(TN.table(body, 1), AT)
