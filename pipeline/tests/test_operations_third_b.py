"""Readers of feeding-operation lists, third wave (b): North Carolina DEQ's List of Permitted Animal Facilities (an XLSX
file), New Mexico's dairy groundwater discharge permits layer and Ohio EPA's CAFO permit layer, on invented rows in
each list's own columns and value forms (fixtures/operations/nc-afo-rows.json, nm-dairy-*.json, oh-cafo-*.json; the
layer descriptions are cut to their field names and types; the XLSX file is built here from the rows). Every name,
place, number, telephone number and e-mail address in them is invented. Expected mappings are written out here, never
read from the readers' own tables.
Run from pipeline/: python -m pytest tests/test_operations_third_b.py -q
"""
from __future__ import annotations

import copy
import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, nc_deq_afo as NC, nm_env_dairy as NM, oh_epa_cafo as OH
from operations import schema
from operations.schema import KEYS, REQUIRED, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data" / "sources"
AT = "2026-12-22T07:41:00Z"
NC_FILE = json.loads((FIX / "nc-afo-rows.json").read_text())
NM_ROWS = json.loads((FIX / "nm-dairy-rows.json").read_text())
NM_LAYER = json.loads((FIX / "nm-dairy-layer.json").read_text())
OH_ROWS = json.loads((FIX / "oh-cafo-rows.json").read_text())
OH_LAYER = json.loads((FIX / "oh-cafo-layer.json").read_text())
# contact and other values the fixtures carry in columns no reader reads
NEVER = ("Example Owner", "Example Mail Road", "Mailtown", "289990000", "Exampleville", "Example Contact",
         "555-555-0101", "Exampletown", "900 Example Dairy Road", "PO Box 9010", "gal/day", "50000", "BGS",
         "Tannery", "43999", "CDO", "INDUSTRIAL", "01-02-2026")


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


# ------------------------------------------------------------------ helpers

def xlsx(title=NC_FILE["title"], header=NC_FILE["header"], rows=None, *, extra=b"", blank_rows=1) -> bytes:
    """An XLSX workbook as DEQ's file lays it out: the title in A1, blank rows, the header, one row per dict."""
    rows = NC_FILE["rows"] if rows is None else rows
    shared, index = [], {}

    def s(v):
        if v not in index:
            index[v] = len(shared)
            shared.append(v)
        return index[v]

    def col(i):
        out = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            out = chr(65 + r) + out
        return out

    def row(n, cells):
        cs = []
        for i, v in enumerate(cells):
            ref = f"{col(i)}{n}"
            if v is None:
                cs.append(f'<c r="{ref}" s="3"/>')
            elif isinstance(v, str):
                cs.append(f'<c r="{ref}" t="s"><v>{s(v)}</v></c>')
            else:
                cs.append(f'<c r="{ref}"><v>{v!r}</v></c>')
        return f'<row r="{n}">{"".join(cs)}</row>'

    lines = [row(1, [title])]
    n = 1
    for _ in range(blank_rows):
        n += 1
        lines.append(f'<row r="{n}"/>')
    n += 1
    lines.append(row(n, header))
    for r in rows:
        n += 1
        lines.append(row(n, [r.get(h) for h in header] if isinstance(r, dict) else r))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    sheet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n{extra.decode()}<worksheet {ns}>'
             f'<sheetData>{"".join(lines)}</sheetData></worksheet>')
    sst = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<sst {ns}>'
           + "".join(f"<si><t>{escape(v)}</t></si>" for v in shared) + "</sst>")
    book = (f'<?xml version="1.0" encoding="UTF-8"?><workbook {ns} '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Report1" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships '
            'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", book)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", sst)
    return buf.getvalue()


def nc(rows=None, body=None):
    rows_, listed = NC.list_rows(NC.xlsx_table(body if body is not None else xlsx(rows=rows)))
    recs, dropped, notes, withheld = NC.build(copy.deepcopy(rows_), AT, listed, listed)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def asked(rows, mod, oid):
    """The rows as the layer answers a read that names its columns (the object id and COLUMNS)."""
    return [{k: a[k] for k in (oid, *mod.COLUMNS)} for a in rows]


def nm(rows=None):
    rows = asked(NM_ROWS, NM, "OBJECTID") if rows is None else rows
    recs, dropped, notes, withheld = NM.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def oh(rows=None):
    rows = asked(OH_ROWS, OH, "objectid") if rows is None else rows
    recs, dropped, notes, withheld = OH.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def nc_row(key, **change):
    return [dict(r, **change) if r["Permit Number"] == key else r for r in NC_FILE["rows"]]


def with_row(rows, key, field, **change):
    return [dict(a, **change) if a[field] == key else a for a in rows]


def response(url: str, body, status: int = 200, ctype="application/json") -> requests.Response:
    r = requests.Response()
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    r.status_code, r.url, r._content, r._content_consumed = status, url, data, True
    r.headers = CaseInsensitiveDict({"Content-Type": ctype})
    return r


class Layer:
    """An ArcGIS layer answering its description, the count and offset pages from the fixture rows, with only the
    columns asked for (or every column, when ignore_fields: a server that ignores outFields)."""

    def __init__(self, rows, layer, page=None, ignore_fields=False, short=False, count=None):
        self.layer = dict(layer, **({"maxRecordCount": page} if page else {}))
        self.oid = next(f["name"] for f in layer["fields"] if f["type"] == "esriFieldTypeOID")
        self.rows = sorted(rows, key=lambda a: a[self.oid])
        self.fields = {f["name"]: f for f in layer["fields"]}
        self.ignore_fields, self.short, self.count, self.calls = ignore_fields, short, count, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, self.layer)
        if q.get("returnCountOnly") == "true":
            return response(url, {"count": len(self.rows) if self.count is None else self.count})
        assert q["orderByFields"] == f"{self.oid} ASC"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = list(self.rows[0]) if self.ignore_fields or q["outFields"] == "*" else q["outFields"].split(",")
        page = [{k: a[k] for k in want} for a in self.rows[off:off + n]]
        if self.short:
            page = page[:-1]
        return response(url, {"fields": [self.fields[k] for k in want], "features": [{"attributes": a} for a in page]})


PAGE_HTML = ('<html><body><a href="https://www.deq.nc.gov/listpermittedanimalfacilities{d}xlsx/open">'
             'List of Permitted Animal Facilities - 04-23-2026</a></body></html>')


class Site:
    """DEQ's page linking one list file (or the links given) and the file itself."""

    def __init__(self, body=None, links=("20260423",)):
        self.body = xlsx() if body is None else body
        self.links, self.calls = links, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        if url == NC.PAGE:
            return response(url, "".join(PAGE_HTML.format(d=d) for d in self.links).encode(), ctype="text/html")
        if re.search(r"/listpermittedanimalfacilities\d{8}xlsx/open$", url):
            return response(url, self.body, ctype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return response(url, b"not found", 404, "text/html")


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


def saved(state: Path, sid: str) -> dict:
    return json.loads((state / f"{sid}.json").read_text())


def registry(sid):
    return yaml.safe_load((SOURCES / f"{sid}.yaml").read_text())


READERS = {"nc": (nc, None), "nm": (nm, None), "oh": (oh, None)}


# ------------------------------------------------------------------ North Carolina

def test_north_carolina_reads_every_row_one_operation_a_permit():
    recs, dropped, notes, withheld = nc()
    assert sorted(recs) == ["ADC990008", "AWC990002", "AWI990003", "AWI990007", "AWP990005", "AWS990001",
                            "AWS990006", "AWS990009", "AWS990010", "AWS990011", "NCA990004"]
    assert dropped == {} and withheld == []
    assert notes == {"rows folded into another row's operation": 4,
                     "points outside the state's box": 1,
                     "permit types with a code the list does not define": 9,
                     "permits whose expiration date is before the list's date": 1}
    rows, listed = NC.list_rows(NC.xlsx_table(xlsx()))
    assert len(rows) == 15 and listed == "2026-04-23"
    assert set(rows[0]) == set(NC.COLUMNS)          # nothing else of a row is carried past the file


def test_north_carolina_has_no_status_column_so_its_list_gives_no_status_and_is_drawn():
    from export.operation_counts import is_drawn
    from export.operations import check_no_status_given, gives_no_status, lists_only_current, no_status_kind
    recs, *_ = nc()
    for r in recs.values():
        assert r["status_as_written"] is None and r["norm"]["status"] == "not_stated"
        assert all(p.get("status_as_written") is None for p in r["permits"])
    reg = registry("nc-deq-afo")
    assert "lists_only_current" not in reg and "lists_only_current_basis" not in reg
    assert reg["gives_no_status"] is True and gives_no_status(reg) and not lists_only_current(reg)
    assert no_status_kind(reg, "nc-deq-afo") == "no_status"
    basis = reg["gives_no_status_basis"]
    assert basis["read"] == "2026-12-22" and basis["status_column"] == "none"
    assert basis["list_title"]["quote"] == "List of Permitted Animal Facilities: April 23, 2026"
    assert basis["list_title"]["url"] == reg["url"]
    assert basis["permits_whose_expiration_date_is_before_the_lists_date"] == 99
    check_no_status_given(list(recs.values()), "nc-deq-afo")          # no record gives a status
    drawn = [k for k, r in recs.items() if is_drawn(r, set(), set(), {"nc-deq-afo"})]
    assert sorted(drawn) == sorted(k for k, r in recs.items()
                                   if r["lat"] is not None and not r.get("point_outside_box")) and drawn
    assert not [k for k, r in recs.items() if is_drawn(r)]          # without the flag none is drawn


def test_north_carolina_a_permits_record_as_the_list_writes_it():
    recs, *_ = nc()
    r = recs["AWC990002"]
    assert r["operation_id"] == "nc-deq-afo:AWC990002" and r["state"] == "NC"
    assert r["name_as_written"] == "Example Dairy" and r["county_as_written"] == "Exampleton"
    assert r["address_as_written"] is None and r["town_as_written"] is None and r["address_basis"] is None
    assert r["animals_as_written"] == [                  # in the order of the activity's words, as written
        {"label": "Allowable Count", "kind": "Catlle - Other", "count": 10},
        {"label": "Allowable Count", "kind": "Cattle - Dairy Heifer", "count": 120},
        {"label": "Allowable Count", "kind": "Cattle - Milk Cow", "count": 300}]
    assert r["type_as_written"] == "Cattle State COC"
    assert r["permits"] == [{"number": "AWC990002", "type_as_written": "Cattle State COC"}]
    assert r["dates_as_written"] == {"Issued Date": "2024-05-31", "Effective Date": "2024-05-31",
                                     "Expiration Date": "2028-09-30"}
    assert (r["lat"], r["lon"], r["point_basis"]) == (35.5002, -80.5002, "not_stated")
    assert r["point_words"] is None and "point_method_as_written" not in r
    assert r["record_url"] is None and r["link_ids"] == {"nc_permit": "AWC990002"}
    assert recs["NCA990004"]["link_ids"] == {"nc_permit": "NCA990004", "npdes_permit": "NCA990004"}
    assert recs["AWI990003"]["type_as_written"] == "Animal Individual State"           # trailing blank trimmed
    assert recs["AWS990006"]["name_as_written"] == "Example Horse Barn"
    assert recs["AWI990007"]["animals_as_written"] == [{"label": "Allowable Count",
                                                        "kind": "Agricultural Animal Waste"}]


def test_north_carolina_family_from_the_regulated_operation_written_out_here():
    recs, *_ = nc()
    assert {k: r["norm"]["family"] for k, r in recs.items()} == {
        "AWS990001": "swine", "AWC990002": "cattle", "AWI990003": "mixed", "NCA990004": "cattle",
        "AWP990005": "poultry", "AWS990006": "other", "AWI990007": "not_stated", "ADC990008": "cattle",
        "AWS990009": "other", "AWS990010": "other", "AWS990011": "swine"}
    assert all(r["norm"]["class_as_listed"] is None for r in recs.values())


@pytest.mark.parametrize("word", ["Goats", "Dry Poultry", "swine"])
def test_north_carolina_an_unknown_regulated_operation_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        nc(nc_row("AWS990009", **{"Regulated Operation": word}))


def test_north_carolina_a_point_outside_the_box_is_kept_and_marked():
    recs, *_ = nc()
    r = recs["AWS990011"]
    assert (r["lat"], r["lon"], r["point_outside_box"]) == (37.2011, -79.3011, True)
    assert sum(1 for x in recs.values() if x.get("point_outside_box")) == 1


def test_north_carolina_a_row_without_a_point_is_listed_not_mapped():
    recs, _d, notes, _w = nc(nc_row("AWS990009", **{"Location Lat Num": None, "Location Long Num": None}))
    assert recs["AWS990009"]["lat"] is None and recs["AWS990009"]["point_basis"] == "none"
    assert notes["operations without a point"] == 1


def test_north_carolina_the_owner_address_and_office_columns_never_reach_a_record():
    rows = [dict(r, **{"Combined Owner": "Example Owner 919-555-0101", "Address 1": "PO Box 12",
                       "Zip": "owner@example.org"}) for r in NC_FILE["rows"]]
    recs, dropped, notes, withheld = nc(rows)
    text = json.dumps([recs, dropped, notes, withheld])
    for v in NEVER + ("919-555-0101", "owner@example.org", "PO Box 12"):
        assert v not in text
    assert base.CONTACT_NOTE not in notes


def test_north_carolina_rows_of_one_permit_that_disagree_are_withheld():
    for change in ({"Facility Name": "Example Swine Farm Two"}, {"Location Lat Num": 35.0101},
                   {"Expiration Date": 47027}, {"Permit Type": "Swine NPDES COC"}):
        rows = [dict(r, **change) if r["Regulated Activity"] == "Swine - Wean to Feeder" else r
                for r in NC_FILE["rows"]]
        recs, dropped, _n, withheld = nc(rows)
        assert "AWS990001" not in recs and withheld == ["AWS990001"]
        assert dropped == {"rows of one permit that disagree": 2}


def test_north_carolina_one_activity_twice_with_two_counts_is_withheld_and_an_exact_repeat_is_folded():
    one = next(r for r in NC_FILE["rows"] if r["Permit Number"] == "AWP990005")
    recs, _d, notes, withheld = nc(NC_FILE["rows"] + [dict(one, **{"Allowable Count": 5})])
    assert "AWP990005" not in recs and withheld == ["AWP990005"]
    recs, _d, notes, withheld = nc(NC_FILE["rows"] + [dict(one)])
    assert recs["AWP990005"]["animals_as_written"] == [{"label": "Allowable Count", "kind": "Wet Poultry - Layers",
                                                        "count": 100000}]
    assert withheld == [] and notes["rows folded into another row's operation"] == 5


@pytest.mark.parametrize("key", ["", "AWQ12345", "aws990001", "AWQ9900011", "AWS-990001", "555-555-0101"])
def test_north_carolina_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, notes, withheld = nc(nc_row("AWP990005", **{"Permit Number": key or None}))
    assert "AWP990005" not in recs and dropped == {"key outside its pattern": 1}
    assert (key or "None") not in json.dumps([sorted(recs), dropped, notes, withheld])


@pytest.mark.parametrize("change,kind", [
    ({"Allowable Count": "many"}, "columns"), ({"Location Lat Num": "35.1"}, "columns"),
    ({"Issued Date": 45443.5}, "columns"), ({"Expiration Date": "2028-09-30"}, "columns"),
    ({"Facility Name": 12}, "columns")])
def test_north_carolina_a_cell_of_another_kind_fails_the_read(change, kind):
    with pytest.raises(base.ReadError) as e:
        nc(nc_row("AWP990005", **change))
    assert e.value.kind == kind


@pytest.mark.parametrize("make,kind", [
    (lambda: b"not a workbook", "malformed"),
    (lambda: xlsx(title="Permitted Facilities"), "malformed"),
    (lambda: xlsx(title="List of Permitted Animal Facilities: Smarch 40, 2026"), "malformed"),
    (lambda: xlsx(header=NC_FILE["header"][:-1] + ["ZIP Code"]), "columns"),
    (lambda: xlsx(header=NC_FILE["header"][1:] + NC_FILE["header"][:1]), "columns"),
    (lambda: xlsx(rows=[]), "empty"),
    (lambda: xlsx(rows=[[None] * 20 + ["extra"]]), "malformed"),
    (lambda: xlsx(extra=b'<!DOCTYPE worksheet [<!ENTITY a "aaaa">]>'), "malformed")])
def test_north_carolina_a_file_that_is_not_the_list_fails_the_read(make, kind):
    with pytest.raises(base.ReadError) as e:
        NC.list_rows(NC.xlsx_table(make()))
    assert e.value.kind == kind


def with_sheet(body: bytes, member: str, old: bytes, new: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(body)) as src, zipfile.ZipFile(out, "w") as z:
        for i in src.infolist():
            data = src.read(i.filename)
            if i.filename == member:
                assert old in data
                data = data.replace(old, new, 1)
            z.writestr(i.filename, data)
    return out.getvalue()


@pytest.mark.parametrize("ref", ["U5", "ZZZ4", "XFD9"])
def test_north_carolina_a_cell_beyond_the_lists_columns_fails_before_the_row_is_laid_out(ref):
    body = with_sheet(xlsx(), "xl/worksheets/sheet1.xml", b'<c r="G5">', f'<c r="{ref}">'.encode())
    with pytest.raises(base.ReadError) as e:
        NC.xlsx_table(body)
    assert e.value.kind == "malformed" and str(e.value) == "a cell lies beyond the list's columns"


def test_north_carolina_a_sheet_over_its_row_or_cell_bound_fails(monkeypatch):
    monkeypatch.setattr(NC, "MAX_ROWS", 10)
    with pytest.raises(base.ReadError) as e:
        NC.xlsx_table(xlsx())
    assert e.value.kind == "too_large" and "rows" in str(e.value)
    monkeypatch.setattr(NC, "MAX_ROWS", 100_000)
    monkeypatch.setattr(NC, "MAX_CELLS", 50)
    with pytest.raises(base.ReadError) as e:
        NC.xlsx_table(xlsx())
    assert e.value.kind == "too_large" and "cells" in str(e.value)


@pytest.mark.parametrize("value, fails", [("1", True), ("true", True), ("0", False), ("false", False)])
def test_north_carolina_a_workbook_in_the_1904_date_system_fails_and_is_never_converted(value, fails):
    body = with_sheet(xlsx(), "xl/workbook.xml", b"<sheets>", f'<workbookPr date1904="{value}"/><sheets>'.encode())
    if not fails:
        assert len(NC.list_rows(NC.xlsx_table(body))[0]) == 15
        return
    with pytest.raises(base.ReadError) as e:
        NC.xlsx_table(body)
    assert e.value.kind == "malformed" and str(e.value) == "the workbook's dates are not in the 1900 date system"


def test_north_carolina_an_error_cell_fails_and_blank_rows_between_are_skipped():
    body = xlsx(blank_rows=3)
    rows, _listed = NC.list_rows(NC.xlsx_table(body))
    assert len(rows) == 15
    bad = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx())) as src, zipfile.ZipFile(bad, "w") as out:
        for i in src.infolist():
            data = src.read(i.filename)
            if i.filename.endswith("sheet1.xml"):
                data = data.replace(b'<c r="G5"><v>', b'<c r="G5" t="e"><v>', 1)
            out.writestr(i.filename, data)
    with pytest.raises(base.ReadError) as e:
        NC.xlsx_table(bad.getvalue())
    assert e.value.kind == "malformed"


def test_north_carolina_a_whole_run_reads_the_page_and_the_file_and_an_unchanged_link_reads_nothing(tmp_path):
    site = Site()
    entry = run(NC, site, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["outcome"] == "accepted"
    assert entry["last_run"]["requests"] == 2 and entry["last_run"]["rows_read"] == 15
    assert entry["last_run"]["stated_count"] == 15 and entry["last_run"]["count"] == 11
    doc = saved(tmp_path, "nc-deq-afo")
    assert doc["source_updated"] == "2026-04-23" and doc["count"] == 11
    line = base.log_line(entry)
    assert "Example" not in line and "AWS99" not in line
    site2 = Site()
    entry = run(NC, site2, tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["last_run"]["outcome"] == "unchanged" and site2.calls == [NC.PAGE]
    site3 = Site(links=("20260801",))
    entry = run(NC, site3, tmp_path, at="2027-01-05T07:41:00Z")
    assert entry["last_run"]["outcome"] == "accepted" and len(site3.calls) == 2


@pytest.mark.parametrize("links", [(), ("20260423", "20260501"), ("20261341",)])
def test_north_carolina_a_page_without_exactly_one_dated_link_fails_and_keeps_the_last_good(tmp_path, links):
    run(NC, Site(), tmp_path)
    entry = run(NC, Site(links=links), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "malformed" and entry["last_good"]["count"] == 11


def test_north_carolina_a_file_cut_short_fails_and_keeps_the_last_good(tmp_path):
    run(NC, Site(), tmp_path)
    entry = run(NC, Site(body=xlsx()[:-200], links=("20260501",)), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "malformed" and entry["last_good"]["count"] == 11


def test_north_carolina_day_numbers_are_calendar_dates():
    assert NC.day(45443) == "2024-05-31" and NC.day(45443.0) == "2024-05-31" and NC.day(None) is None
    assert NC.day(1) == "1899-12-31"
    for v in (0, -5, 3_000_000, 45443.25, True):
        with pytest.raises(base.ReadError):
            NC.day(v)


# ------------------------------------------------------------------ New Mexico

NM_STATUS = {"9901": "in_force", "9902": "not_in_force", "9903": "not_in_force", "9904": "not_in_force",
             "9905": "not_in_force", "9906": "not_in_force", "9907": "not_in_force", "9908": "not_in_force",
             "9909": "in_force", "99": "in_force", "9911": "in_force"}


def test_new_mexico_reads_every_row_and_maps_every_status_word_as_written_out_here():
    recs, dropped, notes, withheld = nm()
    assert {k: r["norm"]["status"] for k, r in recs.items()} == NM_STATUS
    assert recs["9908"]["status_as_written"] == "combined with Example Mesa Dairy"
    assert recs["9906"]["status_as_written"] == "DP Pending" and recs["9907"]["status_as_written"] == "In Closure"
    assert dropped == {} and withheld == []
    assert notes == {"points outside the state's box": 1, "counties the layer gives as none": 1,
                     "facility types with a code the bureau does not define": 11}


@pytest.mark.parametrize("word", ["Active", "expired", "combined with", "combined with ", None, "pending"])
def test_new_mexico_an_unknown_status_word_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        nm(with_row(asked(NM_ROWS, NM, "OBJECTID"), "9903", "PERMIT_NUMBER", STATUS=word))


@pytest.mark.parametrize("value", ["combined with Example Mesa Dairy 575-555-0101",
                                   "combined with dairy@example.org"])
def test_new_mexico_a_status_that_reads_as_contact_text_is_blanked_and_still_decides_in_force(value):
    recs, _d, notes, _w = nm(with_row(asked(NM_ROWS, NM, "OBJECTID"), "9903", "PERMIT_NUMBER", STATUS=value))
    r = recs["9903"]
    assert r["status_as_written"] is None and r["norm"]["status"] == "not_in_force"
    assert notes[base.CONTACT_NOTE] == 1 and value not in json.dumps(list(recs.values()))
    assert {k: x["norm"]["status"] for k, x in recs.items() if k != "9903"} == {
        k: v for k, v in NM_STATUS.items() if k != "9903"}


def test_new_mexico_a_record_holds_name_county_type_permit_and_point_and_no_address():
    recs, *_ = nm()
    r = recs["9902"]
    assert r["operation_id"] == "nm-env-dairy:9902" and r["name_as_written"] == "Example Valley Dairy"
    assert r["address_as_written"] is None and r["town_as_written"] is None and r["address_basis"] is None
    assert r["county_as_written"] == "Example" and r["type_as_written"] == "AGS-Dairy"
    assert r["permits"] == [{"number": "9902"}] and r["link_ids"] == {"nm_discharge_permit": "9902"}
    assert r["animals_as_written"] == [] and r["norm"]["family"] == "cattle"
    assert (r["lat"], r["lon"], r["point_basis"]) == (34.4002, -103.4002, "not_stated")
    assert r["record_url"] is None and r["dates_as_written"] == {}
    assert recs["9909"]["county_as_written"] is None                     # "No corresponding county"
    assert recs["9911"]["point_outside_box"] is True and recs["9911"]["lat"] == 37.5011


def test_new_mexico_address_city_and_the_discharge_columns_are_never_asked_for_or_kept(tmp_path):
    layer = Layer(NM_ROWS, NM_LAYER)
    entry = run(NM, layer, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["requests"] == 3
    pages = [u for u in layer.calls if "outFields" in u]
    assert len(pages) == 1
    asked_for = parse_qs(urlsplit(pages[0]).query)["outFields"][0].split(",")
    assert set(asked_for) == {"OBJECTID", *NM.COLUMNS}
    for c in ("ADDRESS", "CITY", "PERMITTED_AMOUNT", "PERMITTED_UNIT", "DEPTH_TO_WATER", "DEPTH_UNIT"):
        assert c not in asked_for
    text = json.dumps(saved(tmp_path, "nm-env-dairy"))
    for v in NEVER:
        assert v not in text


def test_new_mexico_a_server_that_answers_every_column_fails_the_read(tmp_path):
    entry = run(NM, Layer(NM_ROWS, NM_LAYER, ignore_fields=True), tmp_path)
    assert entry["failure"]["kind"] == "columns" and entry["last_good"] is None


def test_new_mexico_a_page_cut_short_or_a_count_that_differs_fails_and_keeps_the_last_good(tmp_path):
    run(NM, Layer(NM_ROWS, NM_LAYER), tmp_path)
    entry = run(NM, Layer(NM_ROWS, NM_LAYER, short=True), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "page_short" and entry["last_good"]["count"] == 11
    entry = run(NM, Layer(NM_ROWS, NM_LAYER, count=10), tmp_path, at="2027-01-05T07:41:00Z")
    assert entry["failure"]["kind"] == "count_mismatch" and entry["last_good"]["count"] == 11


def test_new_mexico_reads_more_than_one_page_in_object_id_order(tmp_path):
    layer = Layer(NM_ROWS, NM_LAYER, page=4)
    entry = run(NM, layer, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["requests"] == 5 and entry["last_run"]["count"] == 11


@pytest.mark.parametrize("key", ["", "0", "09901", "999999", "DP-9901", "A1"])
def test_new_mexico_a_key_outside_its_pattern_is_not_published_and_never_named(key):
    recs, dropped, notes, withheld = nm(with_row(asked(NM_ROWS, NM, "OBJECTID"), "9903", "PERMIT_NUMBER",
                                                 PERMIT_NUMBER=key))
    assert "9903" not in recs and dropped == {"key outside its pattern": 1}
    if len(key) > 2:
        assert key not in json.dumps([sorted(recs), dropped, notes, withheld])


def test_new_mexico_rows_of_one_permit_that_disagree_are_withheld_and_rows_that_agree_are_one():
    rows = asked(NM_ROWS, NM, "OBJECTID")
    one = next(a for a in rows if a["PERMIT_NUMBER"] == "9901")
    recs, dropped, notes, withheld = nm(rows + [dict(one, OBJECTID=99)])
    assert "9901" in recs and notes["rows folded into another row's operation"] == 1
    recs, dropped, notes, withheld = nm(rows + [dict(one, OBJECTID=99, STATUS="terminated")])
    assert "9901" not in recs and withheld == ["9901"] and dropped == {"rows of one permit that disagree": 2}


@pytest.mark.parametrize("col", ["PERMIT_NUMBER", "STATUS", "LAT", "FACILITY_TYPE"])
def test_new_mexico_a_missing_column_fails_the_read(col):
    with pytest.raises(base.ReadError) as e:
        nm([{k: v for k, v in a.items() if k != col} for a in asked(NM_ROWS, NM, "OBJECTID")])
    assert e.value.kind == "columns"


def test_new_mexico_in_force_with_a_point_is_what_the_export_would_draw():
    recs, *_ = nm()
    assert sorted(k for k, r in recs.items() if r["lat"] is not None and r["norm"]["status"] == "in_force") == \
        ["99", "9901", "9909", "9911"]


# ------------------------------------------------------------------ Ohio

def test_ohio_reads_every_row_keyed_by_the_permits_base_number():
    recs, dropped, notes, withheld = oh()
    assert sorted(recs) == ["2IK99902", "2IK99904", "4IK99901", "4IK99903", "4IK99905", "4IK99906"]
    assert dropped == {} and withheld == []
    assert notes == {"points outside the state's box": 1, "point source words the agency does not define": 6,
                     "point source words outside the reader's table": 1,
                     "addresses or towns that are placeholders": 2,
                     "permit links not given (not the permit's own document)": 1}


def test_ohio_a_record_as_the_layer_writes_it():
    recs, *_ = oh()
    r = recs["2IK99902"]
    assert r["operation_id"] == "oh-epa-cafo:2IK99902" and r["name_as_written"] == "Example Pullet Farm"
    assert (r["address_as_written"], r["address_basis"], r["town_as_written"], r["county_as_written"]) == \
        ("100 Example Pike", "location", "Exampleburg", "Example")
    # the layer's permit type is the permit's kind (an individual permit), never the operation's type
    assert r["type_as_written"] is None and r["status_as_written"] == "ACTIVE"
    assert r["norm"] == {"family": "not_stated", "status": "in_force", "class_as_listed": None}
    assert r["permits"] == [{"number": "2IK99902*CD", "kind_as_written": "INDIVIDUAL", "status_as_written": "ACTIVE",
                             "dates_as_written": {"Effective date": "2023-05-01", "Expiration date": "2023-03-01"}}]
    assert r["dates_as_written"] == {"Effective date": "2023-05-01", "Expiration date": "2023-03-01"}
    assert (r["lat"], r["lon"], r["point_basis"], r["point_words"]) == (40.5002, -83.4002, "not_stated", "FAC_COORDS")
    assert r["record_url"] == "https://epa.ohio.gov/static/Portals/35/permits/doc/2IK99902.pdf"
    assert r["link_ids"] == {"oh_permit": "2IK99902", "npdes_permit": "OH0999901"}
    assert r["animals_as_written"] == []


def test_ohio_placeholders_are_no_address_and_no_town_and_a_mail_only_address_is_left_out():
    recs, *_ = oh()
    r = recs["4IK99903"]
    assert r["address_as_written"] is None and r["address_basis"] is None and r["town_as_written"] is None
    for word in ("Address Unknown", "TBD", "N/A", "NA", "Not Available", "None", "unknown"):
        assert OH.placeholder(word)
    assert not OH.placeholder("100 Unknown Road")
    rows = with_row(asked(OH_ROWS, OH, "objectid"), "4IK99901*BD", "ohio_epa_no", facility_addr="PO Box 77")
    recs, *_ = oh(rows)
    assert recs["4IK99901"]["address_as_written"] is None and recs["4IK99901"]["town_as_written"] == "Exampleburg"


def test_ohio_point_words_outside_the_table_are_not_stated_and_counted_and_outside_the_box_kept():
    recs, *_ = oh()
    assert recs["2IK99904"]["point_basis"] == "not_stated" and recs["2IK99904"]["point_words"] == "GPS"
    assert recs["4IK99906"]["point_outside_box"] is True
    assert {r["point_basis"] for r in recs.values()} == {"not_stated"}


def test_ohio_a_link_is_given_only_for_the_permits_own_document_and_npdes_only_in_its_form():
    recs, *_ = oh()
    assert recs["4IK99905"]["record_url"] is None
    assert recs["4IK99905"]["link_ids"] == {"oh_permit": "4IK99905"}
    rows = with_row(asked(OH_ROWS, OH, "objectid"), "4IK99901*BD", "ohio_epa_no",
                    plink="https://epa.ohio.gov/static/Portals/35/permits/doc/4IK99999.pdf")
    recs, *_ = oh(rows)
    assert recs["4IK99901"]["record_url"] is None


@pytest.mark.parametrize("word", ["EXPIRED", "Active", None, "TERMINATED"])
def test_ohio_an_unknown_status_word_stops_the_read(word):
    with pytest.raises(base.UnknownWord):
        oh(with_row(asked(OH_ROWS, OH, "objectid"), "4IK99903*AD", "ohio_epa_no", permit_status=word))


def test_ohio_the_version_in_force_gives_the_status_and_older_versions_keep_their_own_kind(monkeypatch):
    monkeypatch.setitem(OH.STATUS, "EXPIRED", "not_in_force")
    rows = asked(OH_ROWS, OH, "objectid")
    one = next(a for a in rows if a["ohio_epa_no"] == "4IK99901*BD")
    old = dict(one, objectid=99, ohio_epa_no="4IK99901*AD", permit_status="EXPIRED", permit_type_descrip="GENERAL",
               effective_date=1388552400000, expiration_date=1546318800000)
    for order in ([*rows, old], [old, *rows]):
        recs, dropped, notes, withheld = oh(order)
        r = recs["4IK99901"]
        assert r["type_as_written"] is None and r["status_as_written"] == "ACTIVE"
        assert r["norm"]["status"] == "in_force"
        assert r["dates_as_written"] == {"Effective date": "2023-05-01", "Expiration date": "2028-04-26"}
        assert r["permits"] == [
            {"number": "4IK99901*AD", "kind_as_written": "GENERAL", "status_as_written": "EXPIRED",
             "dates_as_written": {"Effective date": "2014-01-01", "Expiration date": "2019-01-01"}},
            {"number": "4IK99901*BD", "kind_as_written": "INDIVIDUAL", "status_as_written": "ACTIVE",
             "dates_as_written": {"Effective date": "2023-05-01", "Expiration date": "2028-04-26"}}]
        assert notes["older versions kept as permit lines"] == 1 and withheld == []


def test_ohio_versions_that_disagree_on_the_place_or_with_no_single_one_in_force_are_withheld(monkeypatch):
    monkeypatch.setitem(OH.STATUS, "EXPIRED", "not_in_force")
    rows = asked(OH_ROWS, OH, "objectid")
    one = next(a for a in rows if a["ohio_epa_no"] == "4IK99901*BD")
    for extra in (dict(one, objectid=99, ohio_epa_no="4IK99901*CD"),                     # two in force
                  dict(one, objectid=99, ohio_epa_no="4IK99901*AD", permit_status="EXPIRED",
                       facility_name="Example Egg Farm Two"),                          # the place differs
                  dict(one, objectid=99)):                                             # one version twice
        recs, dropped, _n, withheld = oh(rows + [extra])
        assert "4IK99901" not in recs and withheld == ["4IK99901"]
        assert dropped == {"rows of one permit that disagree": 2}
    both_old = [dict(one, permit_status="EXPIRED"),
                dict(one, objectid=99, ohio_epa_no="4IK99901*AD", permit_status="EXPIRED")]
    recs, _d, _n, withheld = oh([a for a in rows if a is not one] + both_old)
    assert "4IK99901" not in recs and withheld == ["4IK99901"]


@pytest.mark.parametrize("num", ["4IK99901", "4IK9990*BD", "4ik99901*bd", "4IK99901*B", "OH0999901", ""])
def test_ohio_a_number_outside_its_form_is_not_published_and_never_named(num):
    recs, dropped, notes, withheld = oh(with_row(asked(OH_ROWS, OH, "objectid"), "4IK99901*BD", "ohio_epa_no",
                                                 ohio_epa_no=num or None))
    assert "4IK99901" not in recs and dropped == {"key outside its pattern": 1}
    if num:
        assert num not in json.dumps([sorted(recs), dropped, notes, withheld])


def test_ohio_the_contact_columns_are_never_fetched_and_never_kept(tmp_path):
    layer = Layer(OH_ROWS, OH_LAYER)
    entry = run(OH, layer, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["requests"] == 3 and entry["last_run"]["count"] == 6
    page = next(u for u in layer.calls if "outFields" in u)
    asked_for = parse_qs(urlsplit(page).query)["outFields"][0].split(",")
    assert "facility_contact_person" not in asked_for and "faciliy_phone" not in asked_for
    assert set(asked_for) == {"objectid", *OH.COLUMNS}
    text = json.dumps(saved(tmp_path, "oh-epa-cafo"))
    for v in NEVER:
        assert v not in text
    entry = run(OH, Layer(OH_ROWS, OH_LAYER, ignore_fields=True), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "columns" and entry["last_good"]["count"] == 6


@pytest.mark.parametrize("col,value", [("effective_date", "2023-05-01"), ("facility_latitude", "40.1"),
                                       ("ohio_epa_no", 4)])
def test_ohio_a_retyped_column_fails_the_read(col, value):
    with pytest.raises(base.ReadError) as e:
        oh(with_row(asked(OH_ROWS, OH, "objectid"), "4IK99903*AD", "ohio_epa_no", **{col: value}))
    assert e.value.kind == "columns"


# ------------------------------------------------------------------ every reader

BUILDS = {"nc": lambda: nc(), "nm": lambda: nm(), "oh": lambda: oh()}


@pytest.mark.parametrize("reader", sorted(BUILDS))
def test_every_record_has_every_required_key_in_order_and_passes_the_check(reader):
    recs, *_ = BUILDS[reader]()
    assert recs
    for r in recs.values():
        check_operation(r)
        assert [k for k in KEYS if k in r] == list(r) and all(k in r for k in REQUIRED)


def _shuffled(reader):
    if reader == "nc":
        return nc(list(reversed(NC_FILE["rows"])))
    if reader == "nm":
        return nm(list(reversed(asked(NM_ROWS, NM, "OBJECTID"))))
    return oh(list(reversed(asked(OH_ROWS, OH, "objectid"))))


@pytest.mark.parametrize("reader", sorted(BUILDS))
def test_ids_and_records_are_stable_across_two_reads_in_a_different_row_order(reader):
    assert BUILDS[reader]() == _shuffled(reader)


KEPT = {"nc": (lambda name: nc(nc_row("AWS990009", **{"Facility Name": name})), "AWS990009"),
        "nm": (lambda name: nm(with_row(asked(NM_ROWS, NM, "OBJECTID"), "9903", "PERMIT_NUMBER",
                                        FACILITY_NAME=name)), "9903"),
        "oh": (lambda name: oh(with_row(asked(OH_ROWS, OH, "objectid"), "4IK99903*AD", "ohio_epa_no",
                                        facility_name=name)), "4IK99903")}


@pytest.mark.parametrize("reader", sorted(KEPT))
@pytest.mark.parametrize("name", ["Example Farm 919-555-0101", "Example Farm (919) 555 0101",
                                  "Example Farm owner@example.org", "Example Farm owner (at) example (dot) org"])
def test_a_contact_in_a_kept_name_is_blanked_and_counted_by_every_reader(reader, name):
    build, key = KEPT[reader]
    recs, _d, notes, _w = build(name)
    assert recs[key]["name_as_written"] is None and notes[base.CONTACT_NOTE] == 1
    assert "555" not in json.dumps(recs) and "example.org" not in json.dumps(recs)


@pytest.mark.parametrize("reader", sorted(KEPT))
@pytest.mark.parametrize("name", ["Example Farm 1999", "Example County Road 555 Farm"])
def test_a_name_holding_a_year_or_a_road_number_is_kept_by_every_reader(reader, name):
    build, key = KEPT[reader]
    recs, _d, notes, _w = build(name)
    assert recs[key]["name_as_written"] == name and base.CONTACT_NOTE not in notes


@pytest.mark.parametrize("reader", sorted(BUILDS))
def test_every_animal_entry_is_words_with_the_label_kind_and_count_only(reader):
    recs, *_ = BUILDS[reader]()
    for r in recs.values():
        for a in r["animals_as_written"]:
            assert set(a) <= {"label", "kind", "count"} and a["label"] == "Allowable Count"
            assert isinstance(a["kind"], str) and a["kind"] == a["kind"].strip()


def test_every_fixture_row_is_invented():
    assert all(r["Facility Name"].startswith("Example") for r in NC_FILE["rows"])
    assert all(re.fullmatch(r"[A-Z]{3}99\d{4}", r["Permit Number"]) for r in NC_FILE["rows"])
    assert {r["Combined Owner"] for r in NC_FILE["rows"]} == {"Example Owner"}
    assert {r["Address 1"] for r in NC_FILE["rows"]} == {"100 Example Mail Road"}
    assert all(a["FACILITY_NAME"].startswith("Example") and a["PERMIT_NUMBER"].startswith("99") for a in NM_ROWS)
    assert all(a["facility_name"].startswith("Example") and "99" in a["ohio_epa_no"] for a in OH_ROWS)
    assert {a["faciliy_phone"] for a in OH_ROWS} == {"555-555-0101"}
    assert {a["facility_contact_person"] for a in OH_ROWS} == {"Example Contact"}


MACHINE = re.compile(r"\bMac\b|\brunner\b|\bproxy\b|http_fallback|\bmachine\b|\blaptop\b|"
                     r"developer|\bhelper\b|connection (?:is )?reset", re.IGNORECASE)


@pytest.mark.parametrize("name,sid,state,agency", [
    ("nc_deq_afo", "nc-deq-afo", "NC", "North Carolina Department of Environmental Quality"),
    ("nm_env_dairy", "nm-env-dairy", "NM", "New Mexico Environment Department"),
    ("oh_epa_cafo", "oh-epa-cafo", "OH", "Ohio Environmental Protection Agency")])
def test_each_source_file_names_its_reader_state_agency_and_status_table(name, sid, state, agency):
    reg = registry(sid)
    mod = {"nc-deq-afo": NC, "nm-env-dairy": NM, "oh-epa-cafo": OH}[sid]
    assert reg["id"] == mod.SOURCE_ID == sid and reg["states"] == [mod.STATE] == [state]
    assert reg["attribution"] == agency and reg["role"] == "permits" and reg["event_types"] == []
    assert reg["enabled"] is True and "lists_only_current" not in reg
    text = (SOURCES / f"{sid}.yaml").read_text()
    assert "# Status table" in text and "does not record releases" in reg["description"]
    assert f"pipeline/operations/{name}.py" in text
    for path in (ROOT / "pipeline" / "operations" / f"{name}.py", SOURCES / f"{sid}.yaml"):
        body = path.read_text().replace("machine_readable", "")
        assert not MACHINE.search(body), (path.name, MACHINE.search(body).group(0))


def test_new_mexicos_source_file_says_the_list_holds_dairies_only_in_the_agencys_words():
    reg = registry("nm-env-dairy")
    text = (SOURCES / "nm-env-dairy.yaml").read_text()
    assert "The list holds dairies only." in reg["description"]
    assert '"Dairies are considered to be agricultural ground water discharge permits."' in text
    assert reg["listed_as"] == "dairy"


def test_the_readers_versions():
    assert (NC.VERSION, NM.VERSION, OH.VERSION) == (1, 1, 2)      # Ohio 2: the permit type is the permit's kind
