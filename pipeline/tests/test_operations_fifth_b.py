"""The readers of Arizona DEQ's permitted places typed as feeding operations or dairies, Oregon's CAFO permit renewal
notice lists and Vermont's lists of large and medium farm operations, on invented rows in each list's own columns
and value forms (fixtures/operations/az-permits-*.json, or-notice-rows.json, vt-farm-rows.json; Arizona's layer
description is cut to its field names, types and aliases). The two PDF readers are given PDFs built here from the
invented rows, laid out at the positions of the lists' own layouts. Every name, place, number and point in them is
invented. Expected mappings are written out here, never read from the readers' own tables.

The records are checked against the shared box (operations.schema.STATE_BOX).
Run from pipeline/: python -m pytest tests/test_operations_fifth_b.py -q
"""
from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import az_deq_afo as AZ, base, or_oda_cafo as OR, schema, vt_aafm_farms as VT
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-23T07:41:00Z"
AZ_ROWS = json.loads((FIX / "az-permits-rows.json").read_text())
AZ_LAYER = json.loads((FIX / "az-permits-layer.json").read_text())
OR_ROWS = json.loads((FIX / "or-notice-rows.json").read_text())
VT_ROWS = json.loads((FIX / "vt-farm-rows.json").read_text())


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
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


def registry(sid: str) -> dict:
    return yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())


def response(url: str, body: bytes, status: int = 200, ctype: str = "application/json") -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": ctype})
    return r


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


# ================================================================== Arizona

def az_asked(rows):
    """The rows as the layer answers a read that names its columns."""
    return [{k: a[k] for k in AZ.COLUMNS} for a in rows]


def az(rows=None):
    rows = az_asked(AZ_ROWS) if rows is None else rows
    recs, dropped, notes, withheld = AZ.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def az_with(rows, oid, **change):
    return [dict(a, **change) if a["OBJECTID"] == oid else a for a in rows]


class Layer:
    """The layer answering its description, the count and offset pages from the fixture rows, with only the columns
    asked for; count_add states a different count, cut shortens every page."""

    def __init__(self, rows, count_add=0, cut=0):
        self.rows = sorted(rows, key=lambda a: a["OBJECTID"])
        self.fields = {f["name"]: f for f in AZ_LAYER["fields"]}
        self.count_add, self.cut, self.calls = count_add, cut, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(AZ_LAYER).encode())
        assert q["where"] == ("PLACE_TYPE IN ('CAFO - COMMERCIAL ANIMAL FEEDING OPERATION','DAIRY')")
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(self.rows) + self.count_add}).encode())
        assert q["orderByFields"] == "OBJECTID ASC" and q["returnGeometry"] == "false"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = q["outFields"].split(",")
        page = [{k: a[k] for k in want} for a in self.rows[off:off + n]]
        page = page[:len(page) - self.cut] if self.cut else page
        return response(url, json.dumps({"fields": [self.fields[k] for k in want],
                                         "features": [{"attributes": a} for a in page]}).encode())


def test_az_every_row_is_read_and_what_is_left_out_is_counted():
    recs, dropped, notes, withheld = az()
    assert len(AZ_ROWS) == 16
    assert sorted(recs, key=int) == ["9901001", "9901002", "9901004", "9901005", "9901006", "9901007", "9901008",
                                     "9901009", "9901010", "9901011"]
    assert dropped == {"key outside its pattern": 1, "rows of one place that disagree": 2}
    assert withheld == ["9901003"]
    assert notes == {"cells left blank: they read as a telephone number or e-mail address": 1,
                     "permits (rows) of places published": 13,
                     "operations without a point": 1,
                     "points outside the state's box": 1}


def test_az_every_record_passes_the_shared_check_with_the_arizona_box():
    assert schema.STATE_BOX["AZ"] == (-114.87, 31.28, -108.99, 37.06)
    for r in az()[0].values():
        check_operation(r)
        assert list(r) == [k for k in KEYS if k in r]
        assert r["operation_id"] == f"az-deq-afo:{r['source_key']}" and r["state"] == "AZ"


def test_az_one_place_with_three_permits_is_one_record_with_its_permits_by_issue_date():
    r = az()[0]["9901001"]
    assert r["name_as_written"] == "EXAMPLE MESA FEEDERS"
    assert (r["address_as_written"], r["address_basis"]) == ("1200 W EXAMPLE RD", "location")
    assert (r["town_as_written"], r["county_as_written"]) == ("EXAMPLETON", "MARICOPA")
    assert (r["lat"], r["lon"], r["point_basis"]) == (33.40001, -112.30001, "not_stated")
    assert r["type_as_written"] == "CAFO - COMMERCIAL ANIMAL FEEDING OPERATION"
    assert r["status_as_written"] == "ISSUED"
    # the layer's one word for the place's type is its type; no class repeats it
    assert r["norm"] == {"family": "not_stated", "status": "in_force", "class_as_listed": None}
    assert all(o["norm"]["class_as_listed"] is None for o in az()[0].values())
    assert r["permits"] == [
        {"kind_as_written": "Composting Registration", "type_as_written": "SOLID WASTE PROGRAMS",
         "status_as_written": "ISSUED", "dates_as_written": {"Issue date": "2023-03-01"}},
        {"kind_as_written": "Class II administrative amendment", "type_as_written": "AIR PROGRAMS",
         "status_as_written": "ISSUED", "dates_as_written": {"Issue date": "2023-05-01",
                                                             "Expiration date": "2028-05-01"}},
        {"kind_as_written": "AZPDES, Stormwater Construction General Permit Greater than 5 Acres",
         "type_as_written": "SURFACE WATER", "status_as_written": "ISSUED",
         "dates_as_written": {"Issue date": "2026-02-23", "Expiration date": "2030-02-23"}}]
    assert r["link_ids"] == {"adeq_place_id": "9901001", "adeq_ltf_ids": ["990003", "990002", "990001"]}
    assert r["animals_as_written"] == [] and r["dates_as_written"] == {} and r["record_url"] is None


def test_az_status_table_written_out():
    recs = az()[0]
    # ISSUED: in force; every permit PENDING: not in force; one ISSUED among PENDING: in force; no word: not stated
    assert (recs["9901002"]["status_as_written"], recs["9901002"]["norm"]["status"]) == ("ISSUED", "in_force")
    assert (recs["9901004"]["status_as_written"], recs["9901004"]["norm"]["status"]) == ("PENDING", "not_in_force")
    assert (recs["9901010"]["status_as_written"], recs["9901010"]["norm"]["status"]) == ("ISSUED", "in_force")
    assert [p["status_as_written"] for p in recs["9901010"]["permits"]] == ["ISSUED", "PENDING"]
    assert (recs["9901011"]["status_as_written"], recs["9901011"]["norm"]["status"]) == (None, "not_stated")
    assert "status_as_written" not in recs["9901011"]["permits"][0]


@pytest.mark.parametrize("oid", [101, 105])          # a published place's row, and a withheld place's row
def test_az_an_unknown_status_word_stops_the_read(oid):
    with pytest.raises(base.UnknownWord):
        az(az_with(az_asked(AZ_ROWS), oid, PERMIT_STATUS="REVOKED"))


def test_az_an_expired_issued_permit_keeps_the_layers_word():
    # the status is the layer's own column, never computed from the expiration date
    rows = az_with(az_asked(AZ_ROWS), 104, EXPIRE_DT=1577836800000)          # 2020-01-01
    r = az(rows)[0]["9901002"]
    assert r["norm"]["status"] == "in_force"
    assert r["permits"][0]["dates_as_written"] == {"Issue date": "2011-05-01", "Expiration date": "2020-01-01"}


def test_az_placeholders_mail_only_addresses_and_no_address():
    recs = az()[0]
    assert (recs["9901007"]["address_as_written"], recs["9901007"]["address_basis"],
            recs["9901007"]["town_as_written"]) == (None, None, None)          # "TBD", "Unknown"
    assert (recs["9901006"]["address_as_written"], recs["9901006"]["address_basis"],
            recs["9901006"]["town_as_written"]) == (None, None, "EXAMPLE JUNCTION")   # "PO BOX 12"
    assert (recs["9901002"]["address_as_written"], recs["9901002"]["address_basis"],
            recs["9901002"]["town_as_written"]) == (None, None, None)          # the layer gives none
    rows = az_with(az_asked(AZ_ROWS), 104, ADDRESS="Rural Route", CITY="N/A")
    r = az(rows)[0]["9901002"]
    assert (r["address_as_written"], r["town_as_written"]) == (None, None)


def test_az_points_as_given_outside_the_box_marked_and_none_without_one():
    recs = az()[0]
    assert recs["9901008"]["point_outside_box"] is True and recs["9901008"]["lat"] == 36.50001
    assert (recs["9901009"]["lat"], recs["9901009"]["lon"], recs["9901009"]["point_basis"]) == (None, None, "none")
    assert all(r["point_basis"] in ("not_stated", "none") for r in recs.values())


def test_az_a_contact_cell_is_blanked_and_the_zip_code_is_never_asked_for():
    recs = az()[0]
    assert recs["9901005"]["name_as_written"] is None
    assert "ZIP_CODE" not in AZ.COLUMNS and "MYDEQ" not in AZ.COLUMNS and "GENERATED" not in AZ.COLUMNS
    for r in recs.values():
        for s in strings(r):
            assert not re.fullmatch(r"\d{5}", s), "a ZIP code reached a record"
            assert not schema.reads_as_contact(s)


def test_az_a_place_id_with_a_fraction_fails_the_read_and_zero_is_outside_the_pattern():
    with pytest.raises(base.ReadError) as e:
        az(az_with(az_asked(AZ_ROWS), 104, PLACE_ID=9901002.5))
    assert e.value.kind == "columns"
    assert az()[1]["key outside its pattern"] == 1          # PLACE_ID 0


def test_az_a_row_of_another_place_type_fails_the_read():
    with pytest.raises(base.ReadError) as e:
        az(az_with(az_asked(AZ_ROWS), 104, PLACE_TYPE="FARM/RANCH"))
    assert e.value.kind == "malformed"


def test_az_a_missing_or_retyped_column_fails_the_read():
    rows = [{k: v for k, v in a.items() if k != "PERMIT_STATUS"} for a in az_asked(AZ_ROWS)]
    with pytest.raises(base.ReadError) as e:
        az(rows)
    assert e.value.kind == "columns"
    with pytest.raises(base.ReadError):
        az(az_with(az_asked(AZ_ROWS), 101, ISSUE_DT="2023-05-01"))


def test_az_ids_and_records_are_stable_across_row_order():
    a = az()[0]
    b = az(list(reversed(az_asked(AZ_ROWS))))[0]
    assert a == b


def test_az_a_whole_run_through_the_layer(tmp_path):
    web = Layer(AZ_ROWS)
    e = run(AZ, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (16, 16, 10)
    assert e["last_run"]["requests"] == 3
    assert e["last_good"]["source_updated"] == "2026-12-22T10:13:54Z"
    pages = [u for u in web.calls if "resultOffset" in u]
    assert pages and all("ZIP_CODE" not in u and "MYDEQ" not in u for u in pages)
    # unchanged data date: the next run only probes
    e2 = run(AZ, Layer(AZ_ROWS), tmp_path, at="2026-12-24T07:41:00Z")
    assert e2["last_run"]["outcome"] == "unchanged" and e2["last_run"]["requests"] == 1


@pytest.mark.parametrize("kw, kind", [({"count_add": -1}, "count_mismatch"), ({"count_add": 1}, "page_short"), ({"cut": 1}, "page_short")])
def test_az_a_count_mismatch_or_a_short_page_fails_and_keeps_nothing(tmp_path, kw, kind):
    e = run(AZ, Layer(AZ_ROWS, **kw), tmp_path)
    assert e["failure"]["kind"] == kind and e["last_good"] is None


def test_az_registry_file():
    reg = registry("az-deq-afo")
    assert reg["id"] == AZ.SOURCE_ID and reg["states"] == ["AZ"] and reg["url"] == AZ.LAYER
    assert reg["listed_as"] == "permitted location"
    assert "gives_no_status" not in reg and "lists_only_current" not in reg and "points_from_epa" not in reg
    note = reg["note"]
    assert len(note) <= 220 and note.endswith(".") and note.count(". ") == 0
    assert "safe" not in (reg["description"] + note).lower()


# ================================================================== PDF lists (Oregon, Vermont)

def pdf(runs, pages: int = 1, width: int = 792, height: int = 612) -> bytes:
    """A PDF whose first page draws each (x, y, text) run at its position, in Helvetica (the other pages blank)."""
    def esc(t):
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = "".join(f"BT /F1 8 Tf 1 0 0 1 {x} {y} Tm ({esc(t)}) Tj ET\n" for x, y, t in runs).encode("latin-1")
    stream_no = 4 + pages
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + i} 0 R" for i in range(pages)) + f"] /Count {pages} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for i in range(pages):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
                    f"/Resources << /Font << /F1 3 0 R >> >>" + (f" /Contents {stream_no} 0 R" if i == 0 else "")
                    + " >>")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    offsets.append(len(out))
    out += f"{stream_no} 0 obj\n<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {stream_no + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {stream_no + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


class Documents:
    """The host answering each list's address with its PDF (or another status)."""

    def __init__(self, bodies: dict, status: dict | None = None):
        self.bodies, self.status, self.calls = bodies, status or {}, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        if url in self.status:
            return response(url, b"", self.status[url], "text/html")
        return response(url, self.bodies[url], 200, "application/pdf")


# ------------------------------------------------------------------ Oregon

SEP, OCT = "2026-09-03", "2026-10-20"
# the two lists' layouts as the department's files draw them (positions read from the files on 2026-12-23):
# title, headings (text, x, y) and each column's x (MA# and the ZIP code are right-aligned: their x is their end)
OR_LAYOUT = {
    SEP: {"title": ("OREGON CAFO NPDES GENERAL PERMIT #01-2026 - RENEWAL LIST FOR 9/3/2026 PUBLIC NOTICE", 168.8, 583.2),
          "headings": [("MA#", 32.0, 570.4), ("Name of Operation", 168.8, 570.4), ("Facility City Name", 354.4, 570.4),
                       ("Facility County Name", 437.6, 570.4), ("Facility Zip Code", 523.2, 570.4),
                       ("Animal Type", 658.4, 571.2)],
          "x": {"ma": 33.6, "name": 68.8, "city": 342.4, "county": 438.4, "zip": 563.2, "animal": 592.0},
          "top": 558.4, "step": 11.2, "legend": (274.4, 104.0, "SUBSTANTIAL CHANGES - All four facilites are adding land")},
    OCT: {"title": ("OREGON CAFO NPDES GENERAL PERMIT #01-2026 - RENEWAL LIST FOR 10/20/2026 PUBLIC NOTICE", 105.0, 545.0),
          "headings": [("MA#", 71.0, 529.0), ("Name of Operation", 152.0, 529.0), ("Facility City", 300.0, 529.0),
                       ("Facility County ", 386.0, 529.0), ("Facility Zip Code", 474.0, 529.0),
                       ("Animal Type", 619.0, 530.0)],
          "x": {"ma": 78.0, "name": 115.0, "city": 280.0, "county": 380.0, "zip": 529.0, "animal": 561.0},
          "top": 515.0, "step": 17.0, "legend": (53.0, 226.0, "SUBSTANTIAL CHANGES - Adding Land Application Areas")},
}


def or_runs(notice: str, rows: list[dict], legend: bool = True) -> list:
    lay = OR_LAYOUT[notice]
    runs = [(lay["title"][1], lay["title"][2], lay["title"][0])]
    runs += [(x, y, t) for t, x, y in lay["headings"]]
    for i, a in enumerate(rows):
        y = round(lay["top"] - i * lay["step"], 1)
        runs += [(lay["x"][c], y, a[c]) for c in OR.COLS if a.get(c)]
    if legend:
        runs.append((lay["legend"][0], lay["legend"][1], lay["legend"][2]))
    return runs


def or_doc(notice: str, rows=None, **kw) -> bytes:
    rows = [a for a in OR_ROWS if a["notice"] == notice] if rows is None else rows
    return pdf(or_runs(notice, rows, **kw))


def or_url(notice: str) -> str:
    return next(d["url"] for d in OR.DOCUMENTS if d["notice"] == notice)


def or_table(notice: str, body: bytes) -> list:
    return OR.table_rows(body, next(d for d in OR.DOCUMENTS if d["notice"] == notice))


def orr(rows=None):
    rows = (or_table(SEP, or_doc(SEP)) + or_table(OCT, or_doc(OCT))) if rows is None else rows
    recs, dropped, notes, withheld = OR.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def test_or_the_layouts_are_the_lists_own():
    # the reader's layout for each list, written out: title, headings and their positions
    sep, octo = OR.DOCUMENTS
    assert (sep["notice"], sep["title"]) == (SEP, OR_LAYOUT[SEP]["title"][0])
    assert (octo["notice"], octo["title"]) == (OCT, OR_LAYOUT[OCT]["title"][0])
    assert sep["url"] == "https://www.oregon.gov/oda/Documents/Publications/NaturalResources/CAFOList%20of%20Operations.pdf"
    assert octo["url"] == ("https://www.oregon.gov/oda/natural-resources/Documents/CAFOPublicNotices/2026/"
                           "Noticed-Facilities-102026.pdf")
    assert [t for t, _x in octo["headings"]] == ["MA#", "Name of Operation", "Facility City", "Facility County",
                                                 "Facility Zip Code", "Animal Type"]


def test_or_every_row_is_read_and_what_is_left_out_is_counted():
    rows = or_table(SEP, or_doc(SEP)) + or_table(OCT, or_doc(OCT))
    assert len(rows) == 14
    assert rows[0] == {"ma": "99001", "name": "EXAMPLE DAIRY LLC", "city": "EXAMPLEVILLE", "county": "MARION",
                       "zip": "97000", "animal": "Dairy cattle and milk production", "notice": SEP}
    assert rows[3]["city"] is None and rows[3]["zip"] is None          # a row with no city and no ZIP code
    recs, dropped, notes, withheld = orr(rows)
    assert sorted(recs, key=int) == ["99001", "99004", "99005", "99006", "99007", "99009", "99011", "99012",
                                     "990002", "9900003"]
    assert dropped == {"key outside its pattern": 1, "rows of one number that disagree": 2}
    assert withheld == ["99010"]
    assert notes == {"cells left blank: they read as a telephone number or e-mail address": 1,
                     "rows folded into another row's operation": 1,
                     "operations in more than one list": 1,
                     "operations without a point": 10,
                     "rows in the list of 2026-09-03": 11,
                     "rows in the list of 2026-10-20": 3}


def test_or_every_record_passes_the_shared_check_and_has_no_point_no_status_no_address():
    for r in orr()[0].values():
        check_operation(r)
        assert list(r) == [k for k in KEYS if k in r]
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
        assert r["status_as_written"] is None and r["norm"]["status"] == "not_stated"
        assert r["address_as_written"] is None and r["permits"] == [] and r["record_url"] is None
        assert all(not p.get("status_as_written") for p in r["permits"])


def test_or_one_record_written_out():
    r = orr()[0]["990002"]
    assert r["operation_id"] == "or-oda-cafo:990002"
    assert r["name_as_written"] == "SAMPLE, JANE & JOHN"          # the list's own operation name, a person's form
    assert (r["town_as_written"], r["county_as_written"]) == ("SAMPLE CITY", "LINN")
    assert r["animals_as_written"] == [{"label": "Animal Type", "kind": "Cattle Feedlots, Fattening Cattle",
                                        "count": None}]
    assert r["dates_as_written"] == {"Renewal public notice": "2026-09-03"}
    assert r["link_ids"] == {"oda_ma_number": "990002"}
    assert r["norm"] == {"family": "cattle", "status": "not_stated", "class_as_listed": None}


def test_or_families_written_out():
    recs = orr()[0]
    fam = {k: r["norm"]["family"] for k, r in recs.items()}
    assert fam == {"99001": "cattle", "990002": "cattle", "9900003": "poultry", "99004": "other", "99005": "swine",
                   "99006": "mixed", "99007": "cattle", "99009": "cattle", "99011": "cattle", "99012": "cattle"}
    assert recs["99005"]["animals_as_written"][0]["kind"] == "Hog and Pig Farming"      # trailing blank trimmed


def test_or_an_unknown_animal_type_stops_the_read():
    rows = or_table(SEP, or_doc(SEP))
    rows[0]["animal"] = "Sheep Farming"
    with pytest.raises(base.UnknownWord):
        orr(rows)


def test_or_one_number_in_both_lists_takes_the_later_notice_and_a_disagreeing_one_is_withheld():
    recs, _d, _n, withheld = orr()
    assert recs["99009"]["dates_as_written"] == {"Renewal public notice": "2026-10-20"}
    assert "99010" in withheld and "99010" not in recs


def test_or_placeholder_town_contact_text_and_zip_code():
    recs = orr()[0]
    assert recs["99011"]["town_as_written"] is None                     # "Unknown"
    assert recs["99007"]["name_as_written"] is None                     # a name holding a telephone number
    for r in recs.values():
        for s in strings(r):
            assert not re.fullmatch(r"970\d\d", s), "a ZIP code reached a record"
            assert not schema.reads_as_contact(s)


@pytest.mark.parametrize("change", ["title", "heading", "outside", "twice", "no_county", "pages", "not_pdf",
                                    "two_legends"])
def test_or_a_list_not_in_the_form_the_reader_knows_fails_the_read(change):
    rows = [a for a in OR_ROWS if a["notice"] == SEP]
    runs = or_runs(SEP, rows)
    if change == "title":
        runs[0] = (runs[0][0], runs[0][1], runs[0][2].replace("9/3/2026", "9/4/2026"))
    elif change == "heading":
        runs[2] = (runs[2][0] + 20, runs[2][1], runs[2][2])
    elif change == "outside":
        runs.append((720.0, 558.4, "EXTRA"))
    elif change == "twice":
        runs.append((100.0, 558.4, "SECOND NAME"))
    elif change == "no_county":
        runs = [r for r in runs if r[2] != "MARION"]
    elif change == "two_legends":
        runs.append((274.4, 90.0, "SUBSTANTIAL CHANGES - again"))
    body = {"pages": pdf(runs, pages=2), "not_pdf": b"<html>Just a moment...</html>"}.get(change, None) or pdf(runs)
    with pytest.raises(base.ReadError) as e:
        or_table(SEP, body)
    assert e.value.kind in ("malformed", "columns")


def test_or_ids_and_records_are_stable_across_row_order():
    rows = or_table(SEP, or_doc(SEP)) + or_table(OCT, or_doc(OCT))
    assert orr(rows)[0] == orr(list(reversed(rows)))[0]


def test_or_a_whole_run_and_a_list_that_is_gone(tmp_path):
    web = Documents({or_url(SEP): or_doc(SEP), or_url(OCT): or_doc(OCT)})
    e = run(OR, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (14, 14, 10)
    assert e["last_run"]["requests"] == 2 and web.calls == [or_url(SEP), or_url(OCT)]
    gone = Documents({or_url(SEP): or_doc(SEP)}, status={or_url(OCT): 404})
    e2 = run(OR, gone, tmp_path, at="2026-12-30T07:41:00Z")
    assert e2["failure"]["kind"] == "refused" and e2["last_good"]["count"] == 10


def test_or_registry_file():
    reg = registry("or-oda-cafo")
    assert reg["id"] == OR.SOURCE_ID and reg["states"] == ["OR"]
    assert reg["listed_as"] == "operation" and reg["gives_no_status"] is True
    assert "lists_only_current" not in reg and "points_from_epa" not in reg
    assert reg["data_date"] == "2026-09-03"
    note = reg["note"]
    assert len(note) <= 220 and note.endswith(".")
    assert "Sept. 3 and Oct. 20, 2026" in note
    assert [d["url"] for d in reg["gives_no_status_basis"]["lists"]] == [d["url"] for d in OR.DOCUMENTS]


# ------------------------------------------------------------------ Vermont

VT_LAYOUT = {   # positions read from the agency's files on 2026-12-23
    "lfo": {"title": ("Farms Permitted as Large Farm Operations in Vermont", 97.6, 733.7),
            "date": ("March 3, 2025", 220.7, 711.0), "headings": [("LFO Name", 38.4, 690.2), (" Town", 281.5, 690.2)],
            "x": {"name": 38.4, "town": 281.5}, "top": 675.0, "step": 15.2},
    "mfo": {"title": ("Farms Permitted as Medium Farm Operations in Vermont", 58.9, 744.0),
            "date": ("September 16, 2024", 112.8, 733.8), "headings": [("MFO Name", 37.7, 722.9), (" Town", 158.4, 722.9)],
            "x": {"name": 37.6, "town": 158.4}, "top": 715.0, "step": 6.8},
}


def vt_runs(lst: str, rows: list[dict]) -> list:
    lay = VT_LAYOUT[lst]
    runs = [(lay["title"][1], lay["title"][2], lay["title"][0]), (lay["date"][1], lay["date"][2], lay["date"][0])]
    runs += [(x, y, t) for t, x, y in lay["headings"]]
    for i, a in enumerate(rows):
        y = round(lay["top"] - i * lay["step"], 1)
        runs += [(lay["x"][c], y, " " + a[c]) for c in ("name", "town") if a.get(c)]     # the lists' leading blank
    return runs


def vt_doc(lst: str, rows=None) -> bytes:
    rows = [a for a in VT_ROWS if a["list"] == lst] if rows is None else rows
    return pdf(vt_runs(lst, rows), width=612, height=792)


def vt_url(lst: str) -> str:
    return next(d["url"] for d in VT.DOCUMENTS if d["list"] == lst)


def vt_table(lst: str, body: bytes) -> list:
    return VT.table_rows(body, next(d for d in VT.DOCUMENTS if d["list"] == lst))


def vt(rows=None):
    rows = (vt_table("lfo", vt_doc("lfo")) + vt_table("mfo", vt_doc("mfo"))) if rows is None else rows
    recs, dropped, notes, withheld = VT.build(copy.deepcopy(rows), AT)
    return {r["name_as_written"] or r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def test_vt_every_row_is_read_and_what_is_left_out_is_counted():
    rows = vt_table("lfo", vt_doc("lfo")) + vt_table("mfo", vt_doc("mfo"))
    assert len(rows) == 10
    assert rows[0] == {"name": "Example Hill Farm, LLC", "town": "Exampleton", "list": "lfo"}    # blanks trimmed
    recs, dropped, notes, withheld = vt(rows)
    assert len(recs) == 6 and "Example Valley Farm" not in recs          # two rows written alike: neither
    assert dropped == {"rows of one name and town that differ": 2, VT.REPEATED: 2}
    assert withheld == [VT.key_of({"list": "mfo", "name": "Example Twin Farm", "town": "Example Junction"})]
    assert notes == {"cells left blank: they read as a telephone number or e-mail address": 1,
                     "operations without a point": 6,
                     "rows in the LFO list of 2025-03-03": 3,
                     "rows in the MFO list of 2024-09-16": 7}


def test_vt_every_record_passes_the_shared_check_and_one_is_written_out():
    recs = vt()[0]
    for r in recs.values():
        check_operation(r)
        assert list(r) == [k for k in KEYS if k in r]
        assert (r["lat"], r["point_basis"], r["status_as_written"], r["norm"]["status"]) == (None, "none", None,
                                                                                            "not_stated")
        assert r["key_basis"] == "list, farm name and town (case, apostrophes, punctuation and blanks folded)"
        assert r["address_as_written"] is None and r["county_as_written"] is None and r["link_ids"] == {}
        assert re.fullmatch(r"(?:lfo|mfo)[0-9a-f]{16}", r["source_key"])
    r = recs["Example Hill Farm, LLC"]
    assert r["town_as_written"] == "Exampleton"
    assert r["dates_as_written"] == {"Date of the list": "2025-03-03"}
    assert r["norm"] == {"family": "not_stated", "status": "not_stated", "class_as_listed": "Large Farm Operation"}
    m = recs["Example Brook Farm"]
    assert m["dates_as_written"] == {"Date of the list": "2024-09-16"}
    assert m["norm"]["class_as_listed"] == "Medium Farm Operation"
    assert recs["Sample Jane & John"]["town_as_written"] == "Sampleburg"      # the list's own name, a person's form


def test_vt_rows_of_one_list_written_alike_are_withheld_and_counted_and_a_name_on_both_lists_is_kept_on_each():
    one = {"list": "mfo", "name": "Example Valley Farm", "town": "Example Center"}
    recs, dropped, notes, withheld = vt([dict(one), dict(one), dict(one), {**one, "name": "Example Other Farm"}])
    assert list(recs) == ["Example Other Farm"] and dropped == {VT.REPEATED: 3} and withheld == []
    line = json.dumps([dropped, notes, withheld])
    assert "Valley" not in line and VT.key_of(one) not in line                  # a count only
    both, dropped, _n, _w = VT.build([dict(one), {**one, "list": "lfo"}], AT)  # one row on each list: one a list
    assert dropped == {} and sorted(r["norm"]["class_as_listed"] for r in base.check_records(both)) == [
        "Large Farm Operation", "Medium Farm Operation"]


def test_vt_the_key_is_the_list_and_the_folded_name_and_town():
    import hashlib
    want = "lfo" + hashlib.sha256("example hill farm llc\nexampleton".encode()).hexdigest()[:16]
    assert VT.key_of({"list": "lfo", "name": "Example Hill Farm, LLC", "town": "Exampleton"}) == want
    assert VT.key_of({"list": "lfo", "name": "EXAMPLE HILL FARM LLC", "town": "Exampleton "}) == want
    assert VT.fold("Example Meadow's  Farm, Inc.") == "example meadows farm inc"
    assert VT.key_of({"list": "mfo", "name": "Example Hill Farm, LLC", "town": "Exampleton"}) != want  # other list
    assert VT.key_of({"list": "lfo", "name": "Example Hill Farms, LLC", "town": "Exampleton"}) != want  # renamed


def test_vt_contact_text_is_blanked():
    recs = vt()[0]
    blanked = [r for r in recs.values() if r["name_as_written"] is None]
    assert len(blanked) == 1 and blanked[0]["town_as_written"] == "Example Corners"
    for r in recs.values():
        assert not any(schema.reads_as_contact(s) for s in strings(r))


def test_vt_ids_and_records_are_stable_across_row_order():
    rows = vt_table("lfo", vt_doc("lfo")) + vt_table("mfo", vt_doc("mfo"))
    assert vt(rows)[0] == vt(list(reversed(rows)))[0]


@pytest.mark.parametrize("change", ["date", "heading", "outside", "no_town", "pages"])
def test_vt_a_list_not_in_the_form_the_reader_knows_fails_the_read(change):
    runs = vt_runs("lfo", [a for a in VT_ROWS if a["list"] == "lfo"])
    if change == "date":
        runs[1] = (runs[1][0], runs[1][1], "March 4, 2025")
    elif change == "heading":
        runs[2] = (runs[2][0], runs[2][1], "Farm Name")
    elif change == "outside":
        runs.append((560.0, 675.0, "EXTRA"))
    elif change == "no_town":
        runs = [r for r in runs if r[2] != " Sampleburg"]
    with pytest.raises(base.ReadError) as e:
        vt_table("lfo", pdf(runs, pages=2 if change == "pages" else 1, width=612, height=792))
    assert e.value.kind in ("malformed", "columns")


def test_vt_a_whole_run(tmp_path):
    web = Documents({vt_url("lfo"): vt_doc("lfo"), vt_url("mfo"): vt_doc("mfo")})
    e = run(VT, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (10, 10, 6)
    assert e["last_run"]["requests"] == 2


def test_vt_registry_file():
    reg = registry("vt-aafm-lfo-mfo")
    assert reg["id"] == VT.SOURCE_ID and reg["states"] == ["VT"]
    assert reg["listed_as"] == "farm" and reg["gives_no_status"] is True
    assert "lists_only_current" not in reg and "points_from_epa" not in reg
    assert reg["data_date"] == "2024-09-16"
    assert [d["url"] for d in reg["gives_no_status_basis"]["lists"]] == [d["url"] for d in VT.DOCUMENTS]


# each month as AP style writes it in a date, and as the lists write it
AP_MONTHS = {"Jan.": 1, "Feb.": 2, "March": 3, "April": 4, "May": 5, "June": 6, "July": 7, "Aug.": 8, "Sept.": 9,
             "Oct.": 10, "Nov.": 11, "Dec.": 12}
MONTHS = {"January": 1, "February": 2, "March": 3, "April": 4, "May": 5, "June": 6, "July": 7, "August": 8,
          "September": 9, "October": 10, "November": 11, "December": 12}


def day_of(text: str, months: dict) -> str:
    m = re.fullmatch(r"(\S+) (\d{1,2}), (\d{4})", text)
    assert m and m.group(1) in months, text
    return date(int(m.group(3)), months[m.group(1)], int(m.group(2))).isoformat()


def test_vt_the_note_gives_each_lists_own_date_as_the_reader_checks_it():
    from export import operations as OPS
    reg = registry("vt-aafm-lfo-mfo")
    assert OPS.note(reg, reg["id"]) == reg["note"]
    m = re.fullmatch(r"The large farm list is dated (?P<lfo>\S+ \d{1,2}, \d{4}), and the medium farm list "
                     r"(?P<mfo>\S+ \d{1,2}, \d{4})\.", reg["note"])
    assert m
    docs = {d["list"]: d for d in VT.DOCUMENTS}
    assert {k: d["class"] for k, d in docs.items()} == {"lfo": "Large Farm Operation", "mfo": "Medium Farm Operation"}
    for lst, d in docs.items():
        # the date the reader finds on the list, the date its records carry and the note's date are one day
        assert day_of(d["date"][0], MONTHS) == d["day"] == day_of(m.group(lst), AP_MONTHS), lst


# ------------------------------------------------------------------ all three

@pytest.mark.parametrize("mod", [AZ, OR, VT])
def test_the_module_and_its_registry_file_agree(mod):
    reg = registry(mod.SOURCE_ID)
    assert reg["attribution"]
    assert reg["description"].endswith(("It does not record releases.", "They do not record releases."))
    assert reg["checked"] == "2026-12-23" and reg["enabled"] is True and reg["role"] == "permits"
    assert mod.STATE == reg["states"][0] and mod.VERSION == 1


def test_fixtures_hold_invented_names_only():
    for path in ("az-permits-rows.json", "or-notice-rows.json", "vt-farm-rows.json"):
        text = (FIX / path).read_text()
        names = re.findall(r'"(?:NAME|name)": "([^"]*)"', text)
        assert names and all(re.search(r"(?i)example|sample|pending", n) for n in names)
