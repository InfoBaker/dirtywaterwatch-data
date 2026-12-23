"""North Carolina DEQ's quarterly lists of complaints about animal feeding operations with a violation determined
(ingest/nc_deq_afo_complaints.py): farm waste complaints. fixtures/nc_deq_afo_complaints/ holds the department's page
as served on 2026-12-23 (index.html) and three of its lists as served that day: Nov. 1, 2018 to April 30, 2019 (a
two-page PDF), July 1 to Sept. 30, 2024 and July 1 to Sept. 30, 2026 (Word files). Other layouts are built here as
small PDFs (pdf_of) and Word files (docx_of) in the lists' own form. Run from pipeline/:
python -m pytest tests/test_nc_deq_afo_complaints.py -q
"""
from __future__ import annotations

import copy
import io
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from ingest import nc_deq_afo_complaints as M  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "nc_deq_afo_complaints"
INDEX = (FIX / "index.html").read_bytes()
PDF_2018 = (FIX / "list-2018-11-01.pdf").read_bytes()
DOCX_2024 = (FIX / "list-2024-07-01.docx").read_bytes()
DOCX_2026 = (FIX / "list-2026-07-01.docx").read_bytes()
U2018 = "https://www.deq.nc.gov/list-complaints-nov2018-thru-april-2019-data-final2/download"
U2024 = "https://www.deq.nc.gov/water-resources/animalops/afocomplaintreportsjul-sept2024/open"
U2026 = "https://www.deq.nc.gov/water-resources/animalops/afocomplaintreport7-1to9-30/open"
AT = "2026-12-23T15:00:00Z"
LATER = "2026-12-24T12:00:00Z"      # past CHECK_H
SOON = "2026-12-23T20:00:00Z"       # within CHECK_H
HEAD = ["Incident or Enforcement No.", "Date Received", "Number of complaints with violations", "County", "Region",
        "Address", "Permit #"]
WIDTHS = [110, 60, 66, 53, 64, 220, 70]


# ---------------------------------------------------------------- lists built in the department's own form

def _esc(t: str) -> str:
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_of(pages: list[list[list]], widths=WIDTHS, x0=72.0, loose: dict | None = None) -> bytes:
    """A PDF whose table cells are drawn as Word draws them: each cell's text clipped to the cell's rectangle (q re W*
    n, then the text). pages: rows of cells; a cell is a text or a list of lines (a wrapped cell), None for a cell with
    no text; a row of one cell spans the table. loose: {page number: [(x, y, text)]} drawn with no cell clipping."""
    streams = []
    for pno, rows in enumerate(pages):
        out = ["q 0 0 792 612 re W* n BT /F1 10 Tf 1 0 0 1 72 560 Tm (N.C. Department of Environmental Quality) Tj "
               "ET Q"]
        y = 540.0
        for row in rows:
            lines = max(len(c) if isinstance(c, list) else 1 for c in row)
            h = 12.7 * lines
            y -= h
            x = x0
            cells = row if len(row) > 1 else [row[0]]
            ws = widths if len(row) > 1 else [sum(widths)]
            for c, w in zip(cells, ws):
                if c is not None:
                    out.append(f"q {x:.2f} {y:.2f} {w:.2f} {h:.2f} re W* n")
                    for i, line in enumerate(c if isinstance(c, list) else [c]):
                        top = y + h - 10 - 12.7 * i
                        out.append(f"BT /F1 9 Tf 1 0 0 1 {x + 5:.2f} {top:.2f} Tm ({_esc(line)}) Tj ET")
                    out.append("Q")
                x += w
        out += [f"BT /F1 9 Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({_esc(t)}) Tj ET" for x, y, t in (loose or {}).get(pno, [])]
        streams.append("\n".join(out).encode("latin-1"))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            ("<< /Type /Pages /Kids [" + " ".join(f"{3 + 2 * i} 0 R" for i in range(len(streams))) +
             f"] /Count {len(streams)} >>").encode()]
    font = 3 + 2 * len(streams)
    for i, s in enumerate(streams):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 792 612] /Contents {4 + 2 * i} 0 R "
                    f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode())
        objs.append(f"<< /Length {len(s)} >>\nstream\n".encode() + s + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    body, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, o in enumerate(objs, 1):
        offsets.append(len(body))
        body += f"{n} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(body)
    body += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    body += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    body += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(body)


def docx_of(rows: list[list]) -> bytes:
    """A Word file with one table: rows of cells, a cell a text (paragraphs split on "\\n") or (text, grid span)."""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    trs = []
    for row in rows:
        tcs = []
        for c in row:
            text, span = c if isinstance(c, tuple) else (c, 1)
            pr = f"<w:tcPr><w:gridSpan w:val=\"{span}\"/></w:tcPr>" if span > 1 else ""
            paras = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(p)}</w:t></w:r></w:p>"
                            for p in (text or "").split("\n"))
            tcs.append(f"<w:tc>{pr}{paras}</w:tc>")
        trs.append(f"<w:tr>{''.join(tcs)}</w:tr>")
    doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{w}"><w:body>'
           f"<w:p><w:r><w:t>N.C. Department of Environmental Quality</w:t></w:r></w:p><w:tbl>{''.join(trs)}</w:tbl>"
           "</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


ROW_A = ["NOV-2025-DV-0321", "10/27/2025", "1", "Sampson", "Fayetteville", "off Rogers Mill Rd. Delway, Magnolia",
         "AWS820728"]
ROW_B = ["NOV-2025-PC-0158", "5/27/2025", "1", "Bladen", "Fayetteville", "3415 FI McDaniel Rd, Garland, NC28441",
         "AWS090182"]
ROW_C = ["NOV-2021-PC-0201", "2/26/2021", "1", "Duplin", "Wilmington", "Morrell Farm, 34.984385, -77.708060",
         "AWS310587"]
TITLE = ["List of Complaints Where A Violation was Determined - October 1, 2025 - December 31, 2025"]


def page_with(*rows, title=True):
    return ([TITLE] if title else []) + [HEAD] + [list(r) for r in rows]


# ---------------------------------------------------------------- the page

def test_the_page_links_nineteen_lists_in_order_and_six_periods_with_none():
    got = M.parse_index(INDEX.decode("utf-8"))
    assert len(got["lists"]) == 19 and got["odd"] == []
    assert got["lists"][0] == {"url": U2018,
                               "label": "List of Complaints in Table Format: Nov. 1, 2018 to April 30, 2019",
                               "period_as_written": "Nov. 1, 2018 to April 30, 2019", "period_from": "2018-11-01",
                               "period_to": "2019-04-30"}
    assert [x["url"] for x in got["lists"]][-1] == U2026 and U2024 in [x["url"] for x in got["lists"]]
    assert all(x["period_from"] and x["period_to"] for x in got["lists"])
    assert [(x["period_from"], x["period_to"]) for x in got["none"]] == [
        ("2023-07-01", "2023-09-30"), ("2023-10-01", "2023-12-31"), ("2024-01-01", "2024-03-31"),
        ("2024-10-01", "2024-12-31"), ("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30")]
    # the summary tables beside the lists are not lists
    assert not any("summary" in x["url"].lower() for x in got["lists"])


@pytest.mark.parametrize("label,want", [
    ("List of Complaints, Oct. 1 to Dec. 31, 2024: No violations determined", ("2024-10-01", "2024-12-31")),
    ("List of Complaints in Table Format, Jan. 1 2025 to March 31, 2025", ("2025-01-01", "2025-03-31")),
    ("List of Complaints, July 1, 2026 to Sept. 30, 2026", ("2026-07-01", "2026-09-30")),
    ("List of Complaints, Nov. 1 to Feb. 28, 2026", ("2025-11-01", "2026-02-28")),
    ("List of Complaints in Table Format: August 1, 2021 to December 1, 2021", ("2021-08-01", "2021-12-01")),
])
def test_a_list_lines_period(label, want):
    p = M.period_of(label)
    assert (p["period_from"], p["period_to"]) == want


def test_a_line_with_no_period_has_none_and_a_link_off_the_host_is_odd():
    assert M.period_of("List of Complaints: Fourth quarter") == {}
    page = ('<p><a href="https://example.org/list.pdf">List of Complaints in Table Format: Jan. 1, 2025 to March 31, '
            '2025</a><br><a href="/x/open">List of Complaints, April 1, 2025 to June 30, 2025</a></p>')
    got = M.parse_index(page)
    assert [x["url"] for x in got["lists"]] == ["https://www.deq.nc.gov/x/open"] and len(got["odd"]) == 1


def test_a_page_with_few_links_or_fewer_lines_than_the_last_read_is_refused():
    got = M.parse_index(INDEX.decode("utf-8"))
    M.check_index({}, got)
    few = {"lists": got["lists"][:4], "none": got["none"], "odd": []}
    with pytest.raises(ValueError, match="fewer than 5"):
        M.check_index({}, few)
    short = {"lists": got["lists"][:12], "none": got["none"][:2], "odd": []}
    with pytest.raises(ValueError, match="short page"):
        M.check_index({"index": {"lines": 25}}, short)
    M.check_index({"index": {"lines": 25}}, {"lists": got["lists"][:18], "none": got["none"][:5], "odd": []})


# ---------------------------------------------------------------- reading the lists

def test_the_first_list_reads_every_row_of_its_two_pages():
    rows, st = M.read_list(PDF_2018)
    assert st["kind"] == "pdf" and st["pages"] == 2 and len(rows) == 37
    assert st["total_rows"] == 1 and st["total_as_written"] == "62"
    assert st["notes"] == ["Multiple: Complaints where violations were determined and were received on multiple "
                           "dates during this timeframe."]
    by = {r["incident"]: r for r in rows}
    assert by["NOV-2019-PC-0172"]["_row"] == {
        "Incident or Enforcement No.": "NOV-2019-PC-0172", "Date Received": "2/21/2019",
        "Number of Complaints with Violations Determined": "1", "County": "Polk", "Region": "ARO",
        "Address": "611 White Oak Farm Rd", "Permit #": "AWI750004"}
    # a date Word wrapped inside its cell ("12/10/201" then "8") reads whole
    assert by["TBD"]["date_received"] == "12/10/2018"
    assert by["201900458 , 201900506, 201900559"]["address"] == (
        "Complaint concerning possible litter piles in Jones and Lenoir Co. Four different sites.")
    assert by["201900458 , 201900506, 201900559"]["county"] == "Lenoir/Jones"
    assert by["Enf. Case DV-2019-0074"]["permit"] == "AWI640074"
    assert sum(1 for r in rows if r["date_received"] == "Multiple") == 15


def test_the_word_lists_read_by_their_grid_and_keep_an_empty_cell_empty():
    rows, st = M.read_list(DOCX_2026)
    assert st["kind"] == "docx" and [r["incident"] for r in rows] == ["NOV-2026-WQ-0004", "NOV-2026-DV-0262"]
    assert rows[0]["complaints"] == "" and rows[0]["permit"] == "" and rows[0]["county"] == "Duplin"
    assert rows[1]["date_received"] == "10/14/26" and rows[1]["permit"] == "AWS090199"
    rows, _ = M.read_list(DOCX_2024)
    by = {r["incident"]: r for r in rows}
    assert set(by) == {"NOV-2024-WQ-0001", "PC-2024-0028", "NOV-2024-PC-0528", "NOV-2024-DV-0370"}
    assert by["NOV-2024-PC-0528"]["address"] == "" and by["NOV-2024-PC-0528"]["permit"] == "AWI090005"
    assert by["NOV-2024-WQ-0001"]["permit"] == ""


def test_a_pdf_cell_with_no_text_is_an_empty_column_never_the_next_one():
    row = ["NOV-2022-DV-0087", "2/23/2022", "1", "Duplin", "Wilmington", None, "AWS310794"]
    rows, _ = M.read_list(pdf_of([page_with(row)]))
    assert rows[0]["address"] == "" and rows[0]["permit"] == "AWS310794" and rows[0]["region"] == "Wilmington"


def test_wrapped_cells_join_as_drawn_and_blank_and_total_rows_are_left_out():
    wrapped = ["TBD", ["12/10/201", "8"], "1", "Duplin", "WiRO", ["1061 E NC 24 Hwy, ", "Kenansville, NC"], "AWS310413"]
    blank = [" "] * 7          # a row of empty cells, as the January to March 2025 list draws three
    total = ["TOTAL", None, "62", None, None, None, None]
    rows, st = M.read_list(pdf_of([page_with(wrapped, blank, ROW_A, total)]))
    assert [r["incident"] for r in rows] == ["TBD", "NOV-2025-DV-0321"]
    assert rows[0]["date_received"] == "12/10/2018" and rows[0]["address"] == "1061 E NC 24 Hwy, Kenansville, NC"
    assert st["blank_rows"] == 1 and st["total_rows"] == 1


def test_a_row_carried_over_a_page_break_joins_the_row_before_it():
    first = ["NOV-2020-PC-0375", "8/4/2020", "1", "Jones", "Washington", "Stockpiled litter off Wyse Fork Road",
             "N/A"]
    rest = [None, None, None, None, None, "in Jones Co.", None]
    rows, st = M.read_list(pdf_of([page_with(first), [rest, ROW_A]]))
    assert len(rows) == 2 and st["continued_rows"] == 1
    assert rows[0]["address"] == "Stockpiled litter off Wyse Fork Road in Jones Co."
    assert rows[0]["_row"]["Address"] == rows[0]["address"]
    # the same row in the middle of a page is a row of its own (a row with no number and no date)
    rows, st = M.read_list(pdf_of([page_with(first, rest)]))
    assert len(rows) == 2 and st["continued_rows"] == 0


def test_a_changed_list_is_refused():
    with pytest.raises(ValueError, match="no header row"):
        M.read_list(pdf_of([[TITLE, ROW_A]]))
    with pytest.raises(ValueError, match="no rows"):
        M.read_list(pdf_of([page_with()]))
    other = ["Incident", "Date Received", "Number of complaints", "County", "Region", "Address", "Facility"]
    with pytest.raises(ValueError, match="no header row"):
        M.read_list(docx_of([other, ROW_A]))
    with pytest.raises(ValueError, match="outside the list's columns"):
        M.read_list(docx_of([HEAD, ["NOV-2025-DV-0321", ("10/27/2025 1", 2), "Sampson", "Fayetteville", "x", "y"]]))
    with pytest.raises(ValueError, match="neither a PDF nor a Word file"):
        M.read_list(b"<html>Loading</html>")
    with pytest.raises(ValueError, match="PDF cannot be read whole"):
        M.read_list(b"%PDF-1.4\n" + b"\x00" * 50)
    with pytest.raises(ValueError, match="not a Word file"):
        M.read_list(b"PK\x03\x04" + b"\x00" * 20)


def test_a_word_list_with_a_note_row_and_a_document_type_declaration():
    rows, st = M.read_list(docx_of([HEAD, ROW_A, [("Multiple: received on several dates.", 7)]]))
    assert len(rows) == 1 and st["notes"] == ["Multiple: received on several dates."]
    z = zipfile.ZipFile(io.BytesIO(docx_of([HEAD, ROW_A])))
    doc = z.read("word/document.xml").replace(b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                                              b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        out.writestr("word/document.xml", doc)
    with pytest.raises(ValueError, match="document type"):
        M.read_list(buf.getvalue())


def test_the_bounds_of_a_list_file(monkeypatch):
    monkeypatch.setattr(M, "MAX_PAGES", 1)
    with pytest.raises(ValueError, match="more than 1 pages"):
        M.read_list(PDF_2018)
    monkeypatch.setattr(M, "MAX_UNZIPPED", 1000)
    with pytest.raises(ValueError, match="expands past 1000"):
        M.read_list(DOCX_2026)


# ---------------------------------------------------------------- keys, dates, codes, points

@pytest.mark.parametrize("cell,key", [
    ("NOV-2025-DV-0321", "NOV-2025-DV-0321"), ("NOD-2019-PC-0218", "NOD-2019-PC-0218"),
    ("Enf. Case DV-2019-0074", "DV-2019-0074"), ("PC-2024-0028", "PC-2024-0028"), ("201900854", "201900854"),
    ("201900458 , 201900506, 201900559", "201900458+201900506+201900559"),
    ("NOV-2021-2T-0001", "NOV-2021-2T-0001"),
])
def test_a_rows_key_is_its_numbers(cell, key):
    assert M.row_key({"incident": cell}, "2018-11-01") == key


def test_a_row_with_no_number_keys_on_its_lists_first_day_and_its_cells():
    a = {"incident": "Letter", "date_received": "Multiple", "complaints": "3", "county": "Gaston", "region": "MRO",
         "address": "107 Short Road, Cherryville NC", "permit": "N/A"}
    k = M.row_key(a, "2018-11-01")
    assert k.startswith("row-20181101-") and len(k) == len("row-20181101-") + 8
    assert M.row_key(dict(a, address="2702 Tryon Courthouse Rd"), "2018-11-01") != k


@pytest.mark.parametrize("text,want", [("10/14/26", "2026-10-14"), ("12/06/18", "2018-12-06"),
                                       ("4/20/2022", "2022-04-20"), ("Multiple", None), ("", None),
                                       ("13/40/2022", None), ("10/27/2025 ", "2025-10-27")])
def test_date_received(text, want):
    d = M.day_of(text)
    assert (d.isoformat() if d else None) == want


def test_the_codes_take_the_departments_words_and_2t_stands_alone():
    t = {x["code"]: x for x in M.violation_types(["NOV-2025-DV-0321", "NOV-2021-2T-0001", "PC-2024-0028",
                                                   "201900854"])}
    assert t["DV"]["words"] == "Discharge Violations" and t["PC"]["words"] == "Permit Conditions Violations"
    assert t["2T"]["words"] is None and t["2T"]["note"] == M.NO_WORDS
    assert set(t) == {"DV", "2T", "PC"}
    assert M.CODE_WORDS["WQ"] == "Other Water Quality Violations" and M.CODE_WORDS["SS"] == "Stream Standard Violations"


def test_a_point_written_in_the_address_cell_inside_the_state():
    assert M.point_in_cell("Morrell Farm, 34.984385, -77.708060") == (34.984385, -77.70806)
    assert M.point_in_cell("Johnson Parker Road, Rose Hill, NC 34.8733, -78.0219") == (34.8733, -78.0219)
    assert M.point_in_cell("34.956100, 77.722600") is None              # east of 0: outside the state
    assert M.point_in_cell("40.123, -77.123") is None                    # north of the state
    assert M.point_in_cell("34230 George Rd, Albemarle NC 28001") is None


def ops_file(tmp_path, ops):
    p = tmp_path / "nc-deq-afo.json"
    p.write_text(json.dumps({"source_id": "nc-deq-afo", "read_at": "2026-12-23T14:50:16Z", "operations": ops}))
    return p


def test_the_permit_point_comes_from_the_departments_permit_list(tmp_path):
    p = ops_file(tmp_path, [{"source_key": "AWS090199", "lat": 34.70, "lon": -78.60},
                            {"source_key": "AWS820728", "lat": 50.0, "lon": -78.6, "point_outside_box": True},
                            {"source_key": "AWS090182", "lat": None, "lon": None}])
    pts, note, read_at = M.permit_points(p)
    assert pts == {"AWS090199": (34.70, -78.60)} and "2026-12-23T14:50:16Z" in note
    assert read_at == "2026-12-23T14:50:16Z"
    none = ({}, "the permitted animal facility list is not available to this run", None)
    assert M.permit_points(tmp_path / "missing.json") == none
    cut = tmp_path / "cut.json"
    cut.write_text('{"operations": [{"source_key": "AWS0')
    assert M.permit_points(cut) == none


# ---------------------------------------------------------------- runs

class Host:
    """The department's host as served: the page and the lists by address; a list answers 304 to its own
    validators. Counts the requests and keeps their headers."""

    def __init__(self, lists: dict, page: bytes = INDEX):
        self.page, self.lists, self.asked = page, dict(lists), []

    def __call__(self, url, headers):
        self.asked.append((url, dict(headers)))
        if url == M.INDEX_URL:
            return 200, self.page, {}
        if url not in self.lists:
            raise requests.HTTPError("HTTP 404 at www.deq.nc.gov")
        body = self.lists[url]
        etag = f'"{len(body)}"'
        if headers.get("If-None-Match") == etag:
            return 304, b"", {"ETag": etag}
        return 200, body, {"ETag": etag, "Last-Modified": "Fri, 23 Oct 2026 16:52:16 GMT"}


def three_list_page():
    """The page with three of its lists linked (and its six periods with none)."""
    page = INDEX.decode("utf-8")
    got = M.parse_index(page)
    for x in got["lists"]:
        if x["url"] not in (U2018, U2024, U2026):
            page = page.replace(x["url"].replace("https://www.deq.nc.gov", ""), "/gone")
    return page.encode()


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(M, "MIN_LISTS", 3)
    return {U2018: PDF_2018, U2024: DOCX_2024, U2026: DOCX_2026}


def gone_ok(host):
    host.lists["https://www.deq.nc.gov/gone"] = docx_of([HEAD, ROW_B])
    return host


def test_a_first_run_reads_the_page_and_every_list_and_a_later_one_asks_with_validators(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    st = M.run(state, host, AT)
    assert st["errors"] == [] and st["lists_read"] == 4 and st["index"] == "read"
    # the page's order
    assert [u for u, _ in host.asked] == [M.INDEX_URL, U2018, "https://www.deq.nc.gov/gone", U2024, U2026]
    assert all(h == {} for _, h in host.asked)
    n = len(state["records"])
    assert n == 37 + 4 + 2 + 1
    # within CHECK_H: no request
    host.asked.clear()
    st = M.run(state, host, SOON)
    assert host.asked == [] and st["index"] == "not due" and st["errors"] == []
    assert not M.due(state, SOON) and M.due(state, LATER)
    # after CHECK_H: the page, then each list with its validators, each answering 304
    st = M.run(state, host, LATER)
    assert st["lists_unchanged"] == 4 and st["lists_read"] == 0
    assert all(h.get("If-None-Match") and h.get("If-Modified-Since") for u, h in host.asked if u != M.INDEX_URL)
    assert len(state["records"]) == n


def test_a_list_replaced_with_the_same_bytes_is_unchanged_and_a_new_one_is_read_again(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)

    def no_validators(url, headers):
        return host(url, {})
    st = M.run(state, no_validators, LATER)
    assert st["lists_unchanged"] == 4 and st["lists_read"] == 0
    host.lists[U2026] = docx_of([HEAD, ["NOV-2026-WQ-0004", "9/2/26", "", "Duplin", "Wilmington",
                                        "Intersection of Kitty Noecker Rd and Cleon Smith Rd", ""],
                                 ["NOV-2026-DV-0262", "10/14/26", "3", "Bladen", "Fayetteville",
                                  "353 Pig Palace Ln, Clarkton, NC28433", "AWS090199"],
                                 ["NOV-2026-PC-0300", "9/20/26", "1", "Wayne", "Washington", "1 Example Rd", ""]])
    st = M.run(state, host, "2026-12-25T12:00:00Z")
    assert st["lists_read"] == 1 and "NOV-2026-PC-0300" in state["records"]


def test_the_run_stops_at_its_time_limit_and_the_next_run_goes_on_without_the_page(small):
    assert M.RUN_LIMIT_S == 25 * 60
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    calls = []
    M.run(state, host, AT, out_of_time=lambda: calls.append(1) or len(calls) > 1)
    assert [u for u, _ in host.asked] == [M.INDEX_URL, U2018]
    assert state["cycle"]["todo"] == ["https://www.deq.nc.gov/gone", U2024, U2026]
    assert M.due(state, SOON)
    host.asked.clear()
    st = M.run(state, host, SOON)
    assert [u for u, _ in host.asked] == ["https://www.deq.nc.gov/gone", U2024, U2026] and st["lists_read"] == 3
    assert state["cycle"]["todo"] == []


def test_a_failed_short_or_emptied_list_keeps_its_saved_rows(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    before = copy.deepcopy(state["records"])
    # a failed read
    del host.lists[U2018]
    st = M.run(state, host, LATER)
    assert st["lists_failed"] == 1
    assert any(e.startswith("list 2018-11-01 to 2019-04-30: HTTPError") for e in st["errors"])
    assert set(state["records"]) == set(before)
    assert not any(r.get("left_list_at") for r in state["records"].values())
    # it stays in the errors of a run that asks for nothing
    st = M.run(state, host, "2026-12-24T13:00:00Z")
    assert any("the attempt at 2026-12-24T12:00:00Z failed" in e for e in st["errors"])
    # a short list: one row of thirty-seven
    host.lists[U2018] = pdf_of([page_with(["NOV-2019-PC-0172", "2/21/2019", "1", "Polk", "ARO",
                                           "611 White Oak Farm Rd", "AWI750004"])])
    st = M.run(state, host, "2026-12-25T13:00:00Z")
    assert any("a short list" in e for e in st["errors"]) and len(state["files"][U2018]["rows"]) == 37
    # a list whose permit column is empty on every row
    host.lists[U2026] = docx_of([HEAD, ["NOV-2026-WQ-0004", "9/2/26", "", "Duplin", "Wilmington", "x", ""],
                                 ["NOV-2026-DV-0262", "10/14/26", "3", "Bladen", "Fayetteville", "y", ""]])
    st = M.run(state, host, "2026-12-26T13:00:00Z")
    assert any("cells lost" in e for e in st["errors"])
    assert state["files"][U2026]["rows"][1]["permit"] == "AWS090199"


def test_a_cell_a_later_read_empties_keeps_the_saved_value_with_its_day(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    host.lists[U2024] = docx_of([HEAD, ["NOV-2024-WQ-0001", "7/1/2024", "1", "Stanly", "Mooresville", "", ""],
                                 ["PC-2024-0028", "8/7/2024", "1", "Sampson", "Fayetteville",
                                  "4107 Wrye Branch Rd, Newton Grove, NC28366", "AWS820601"],
                                 ["NOV-2024-PC-0528", "8/16/2024", "1", "Bladen", "Fayetteville", "", "AWI090005"],
                                 ["NOV-2024-DV-0370", "9/9/2024", "1", "Bladen", "Fayetteville",
                                  "9615 Lisbon Rd, Clarkton, NC28433", "AWS090140"]])
    M.run(state, host, LATER)
    recs, _ = M.records(state, LATER)
    r = next(x for x in recs if x["source_record_id"] == "NOV-2024-WQ-0001")
    assert r["raw"]["address"] == "34230 George Rd, Albemarle NC 28001"
    assert r["raw"]["cells_from_an_earlier_read"] == {"address": "2026-12-23"}
    assert r["raw"]["row"]["Address"] == "34230 George Rd, Albemarle NC 28001"


def test_a_list_gone_from_the_page_keeps_its_records_marked_no_longer_listed(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    host.page = host.page.replace(U2026.replace("https://www.deq.nc.gov", "").encode(), b"/gone")
    st = M.run(state, host, LATER)
    assert st["errors"] == []
    recs, counts = M.records(state, LATER)
    r = next(x for x in recs if x["source_record_id"] == "NOV-2026-DV-0262")
    assert r["raw"]["no_longer_listed_since"] == "2026-12-24" and r["raw"]["last_seen_in_list"] == "2026-12-23"
    assert counts["not_in_list"] == 2 and counts["records"] == 44
    assert state["files"][U2026]["in_index"] is False


def test_a_failed_page_changes_nothing_and_says_so_until_it_reads(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    before = copy.deepcopy(state)
    st = M.run(state, Host(small, b"<html><body>Loading</body></html>"), LATER)
    assert st["index"] == "failed" and st["errors"][0].startswith("page: ValueError: the page links 0 lists")
    assert state["records"] == before["records"] and state["files"] == before["files"]
    st = M.run(state, host, "2026-12-24T13:00:00Z")
    assert any(e.startswith("page: the attempt at 2026-12-24T12:00:00Z failed") for e in st["errors"])


def test_the_same_number_in_two_lists_or_twice_in_one_is_one_record(small):
    state = {}
    dup = pdf_of([page_with(["NOV-2022-PC-0237", "3/16/2022", "1", "Union", "Mooresville", "5914 Medlin Rd",
                             "AWD900075"],
                            ["NOV-2022-PC-0237", "3/25/2022", "1", "Union", "Mooresville", None, "AWD900075"])])
    host = Host({**small, "https://www.deq.nc.gov/gone": dup}, three_list_page())
    host.lists[U2026] = docx_of([HEAD, ["NOV-2022-PC-0237", "9/2/26", "1", "Union", "Mooresville", "5914 Medlin Rd",
                                        "AWD900075"], list(ROW_A)])
    M.run(state, host, AT)
    recs, _ = M.records(state, AT)
    r = next(x for x in recs if x["source_record_id"] == "NOV-2022-PC-0237")
    assert len(r["raw"]["rows"]) == 3 and r["raw"]["report_date"] == "2022-03-16"
    assert r["raw"]["changed"]["date_received"] == ["3/16/2022", "3/25/2022", "9/2/26"]
    assert r["raw"]["changed"]["address"] == ["5914 Medlin Rd", "", "5914 Medlin Rd"]
    assert sum(1 for x in recs if x["source_record_id"] == "NOV-2022-PC-0237") == 1


# ---------------------------------------------------------------- the records

def run_all(tmp_path, small, ops=None):
    state = {}
    M.run(state, gone_ok(Host(small, three_list_page())), AT)
    pts, _note, read_at = M.permit_points(ops_file(tmp_path, ops or []))
    M.fold_permit_points(state, pts, read_at)
    return {r["source_record_id"]: r for r in M.records(state, AT)[0]}


def test_every_record_is_a_complaint_with_no_water_no_start_and_no_end(tmp_path, small):
    recs = run_all(tmp_path, small)
    for r in recs.values():
        assert r["event_type"] == "farm_release" and r["status"] == "unknown"
        assert r["farm"] == {"record_kind": "complaint", "animal": "not stated", "water_reached": "not stated"}
        assert r["started_at"] is None and r["ended_at"] is None and r["waterbody_text"] is None
        assert r["material"] is None and r["volume_gal"] is None
        assert S.farm_complaint(r) and S.farm_water(r) == "not stated"
        assert r["authority"] == M.AUTHORITY and r["raw"]["state"] == "NC"
    r = recs["NOV-2026-DV-0262"]
    assert r["reported_at"] == "2026-10-14T00:00:00-04:00" and r["time_precision"] == "day"
    assert r["raw"]["violation_types"] == [{"number": "NOV-2026-DV-0262", "code": "DV",
                                            "words": "Discharge Violations"}]
    assert r["raw"]["violation_words_source"]["url"] == M.CODES_URL
    assert r["source_url"] == U2026 and r["event_id"] == "nc-deq-afo-complaints-violations:NOV-2026-DV-0262"
    assert r["raw"]["complaints_with_violations_as_written"] == "3"


def test_a_date_outside_the_lists_period_is_kept_and_marked(tmp_path, small):
    recs = run_all(tmp_path, small)
    r = recs["NOV-2026-DV-0262"]
    assert r["raw"]["outside_list_period"] is True and r["raw"]["outside_list_period_note"] == M.OUTSIDE_PERIOD
    assert "outside_list_period" not in recs["NOV-2026-WQ-0004"]["raw"]


def test_multiple_is_no_date_with_the_lists_own_footnote(tmp_path, small):
    recs = run_all(tmp_path, small)
    multiple = [r for r in recs.values() if r["raw"]["date_received_as_written"] == "Multiple"]
    assert len(multiple) == 15
    for r in multiple:
        assert r["reported_at"] is None and r["time_precision"] is None and r["parse_error"] is None
        assert r["raw"]["date_received_note"].startswith("Multiple: Complaints where violations were determined")
        assert r["source_record_id"].startswith("row-20181101-")


def test_an_unreadable_date_is_a_parse_error(tmp_path, small):
    small[U2026] = docx_of([HEAD, ["NOV-2026-WQ-0004", "9/31/26", "1", "Duplin", "Wilmington", "x", ""]])
    recs = run_all(tmp_path, small)
    r = recs["NOV-2026-WQ-0004"]
    assert r["reported_at"] is None and r["parse_error"] == "a Date Received the reader cannot read"
    assert r["raw"]["date_received_as_written"] == "9/31/26"


def test_a_point_comes_from_the_address_cell_only_and_the_permit_lists_point_stays_in_raw(tmp_path, small):
    small[U2026] = docx_of([HEAD, list(ROW_C), ["NOV-2026-DV-0262", "10/14/26", "3", "Bladen", "Fayetteville",
                                                "353 Pig Palace Ln, Clarkton, NC28433", "AWS090199"],
                            ["NOV-2026-WQ-0004", "9/2/26", "", "Duplin", "Wilmington", "x", "N/A"]])
    recs = run_all(tmp_path, small, [{"source_key": "AWS090199", "lat": 34.70, "lon": -78.60},
                                     {"source_key": "AWS310587", "lat": 34.9, "lon": -77.7}])
    a = recs["NOV-2021-PC-0201"]          # coordinates in its address cell: its point
    assert (a["lat"], a["lon"], a["coord_source"]) == (34.984385, -77.70806, "source")
    assert a["raw"]["point_basis"] == M.POINT_IN_CELL
    assert a["raw"]["permit_list_point"]["permit"] == "AWS310587"        # the permit list's point beside it, in raw
    b = recs["NOV-2026-DV-0262"]          # a permit only: no point; the permit list's point in raw only
    assert (b["lat"], b["lon"], b["coord_source"]) == (None, None, None) and "point_basis" not in b["raw"]
    assert b["raw"]["permit_list_point"] == {"permit": "AWS090199", "lat": 34.70, "lon": -78.60, "list": M.PERMIT_LIST,
                                             "list_read": "2026-12-23"}
    c = recs["NOV-2026-WQ-0004"]
    assert c["lat"] is None and c["coord_source"] is None and c["raw"]["permit"] is None
    assert c["raw"]["permit_as_written"] == "N/A" and "point_basis" not in c["raw"]
    assert "permit_list_point" not in c["raw"]


def test_the_2t_code_is_kept_alone(tmp_path, small):
    small[U2026] = docx_of([HEAD, ["NOV-2021-2T-0001", "1/13/2021", "1", "Iredell", "Mooresville",
                                   "174 Seed House Rd, Statesville, NC", "AWC490008"]])
    r = run_all(tmp_path, small)["NOV-2021-2T-0001"]
    assert r["raw"]["violation_types"] == [{"number": "NOV-2021-2T-0001", "code": "2T", "words": None,
                                            "note": M.NO_WORDS}]


# ---------------------------------------------------------------- the network

class Answer:
    def __init__(self, status=200, body=b"", headers=None):
        self.status_code, self.body, self.headers = status, body, headers or {}
        self.is_redirect = status in (301, 302, 303, 307, 308)
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code} at www.deq.nc.gov")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        self.closed = True


def wire(monkeypatch, answers):
    sent, slept = [], []

    def fake(url, **kw):
        sent.append((url, kw))
        return answers.pop(0)
    monkeypatch.setattr(M, "http_get", fake)
    monkeypatch.setattr(M.time, "sleep", lambda s: slept.append(s))
    return sent, slept


def test_a_get_is_paced_counted_and_bounded(monkeypatch):
    sent, slept = wire(monkeypatch, [Answer(200, b"x" * 10, {"Content-Length": "10"}),
                                     Answer(200, b"x" * 10, {"Content-Length": "999"}),
                                     Answer(200, b"x" * 50, {}), Answer(304, b"", {"ETag": '"1"'})])
    c = M.Requests(None)
    assert M.get("https://www.deq.nc.gov/a", c, None, 100, first=True)[0] == 200 and slept == []
    with pytest.raises(ValueError, match="over the limit of 100"):
        M.get("https://www.deq.nc.gov/a", c, None, 100)
    with pytest.raises(ValueError, match="passed the limit of 20"):
        M.get("https://www.deq.nc.gov/a", c, None, 20)
    assert M.get("https://www.deq.nc.gov/a", c, {"If-None-Match": '"1"'}, 100) == (304, b"", {"ETag": '"1"'})
    assert slept == [M.PAUSE_S] * 3 and c.made == 4
    assert sent[3][1]["headers"]["If-None-Match"] == '"1"' and sent[0][1]["source_id"] == M.SOURCE_ID
    assert sent[0][1]["allow_redirects"] is False and sent[0][1]["request_budget"] is c


def test_a_short_body_and_a_redirect_off_the_host_are_refused(monkeypatch):
    wire(monkeypatch, [Answer(200, b"x" * 5, {"Content-Length": "10"}),
                       Answer(302, b"", {"location": "https://example.org/list.pdf"}),
                       Answer(302, b"", {"location": "/next"}), Answer(200, b"ok", {})])
    c = M.Requests(None)
    with pytest.raises(ValueError, match="ended after 5 of its 10 bytes"):
        M.get("https://www.deq.nc.gov/a", c, None, 100)
    with pytest.raises(ValueError, match="off the department's host"):
        M.get("https://www.deq.nc.gov/a", c, None, 100)
    assert M.get("https://www.deq.nc.gov/a", c, None, 100) == (200, b"ok", {}) and c.made == 4


def test_main_replays_saved_copies_and_writes_the_events_file(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "MIN_LISTS", 3)
    page = tmp_path / "index.html"
    page.write_bytes(three_list_page())
    files = {}
    for u, b in ((U2018, PDF_2018), (U2024, DOCX_2024), (U2026, DOCX_2026),
                 ("https://www.deq.nc.gov/gone", docx_of([HEAD, ROW_B]))):
        p = tmp_path / f"{len(files)}.bin"
        p.write_bytes(b)
        files[u] = p
    out, state = tmp_path / "events.json", tmp_path / "state.json"
    argv = ["--at", AT, "--state", str(state), "--out", str(out), "--index-file", str(page),
            "--operations", str(ops_file(tmp_path, [{"source_key": "AWS090199", "lat": 34.7, "lon": -78.6}]))]
    for u, p in files.items():
        argv += ["--list-file", f"{u}={p}"]
    assert M.main(argv) == 0
    doc = json.loads(out.read_text())
    assert doc["ok"] is True and doc["count"] == 44 and doc["meta"]["registry_ids"] == [M.SOURCE_ID]
    assert doc["meta"]["by_year"] == {"2018": 7, "2019": 15, "2024": 4, "2025": 1, "2026": 2, "no date": 15}
    assert doc["meta"]["with_point"] == {"source": 0} and doc["meta"]["permit_list_point_in_raw"] == 1
    assert doc["meta"]["requests"] == 0
    assert len(doc["meta"]["no_violations_determined"]) == 6


# ---------------------------------------------------------------- moved lists, lists leaving the page, joined numbers

def moved(page: bytes, old: str, new: str) -> bytes:
    path = lambda u: u.replace("https://www.deq.nc.gov", "").encode()        # noqa: E731
    return page.replace(path(old), path(new))


def test_a_list_moved_to_a_new_address_keeps_its_saved_cells_and_is_held_to_its_last_read(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    new = "https://www.deq.nc.gov/water-resources/animalops/afocomplaintreportsjul-sept2024-revised/open"
    rows = [["NOV-2024-WQ-0001", "7/1/2024", "1", "Stanly", "Mooresville", "", ""],
            ["PC-2024-0028", "8/7/2024", "1", "Sampson", "Fayetteville", "4107 Wrye Branch Rd, Newton Grove, NC28366",
             "AWS820601"],
            ["NOV-2024-PC-0528", "8/16/2024", "1", "Bladen", "Fayetteville", "", "AWI090005"],
            ["NOV-2024-DV-0370", "9/9/2024", "1", "Bladen", "Fayetteville", "9615 Lisbon Rd, Clarkton, NC28433",
             "AWS090140"]]
    host.lists[new] = docx_of([HEAD] + rows)
    host.page = moved(host.page, U2024, new)
    st = M.run(state, host, LATER)
    assert st["errors"] == [] and state["files"][U2024]["in_index"] is False
    r = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}["NOV-2024-WQ-0001"]
    assert r["raw"]["address"] == "34230 George Rd, Albemarle NC 28001"
    assert r["raw"]["cells_from_an_earlier_read"] == {"address": "2026-12-23"} and r["source_url"] == new
    assert "rows" not in r["raw"]          # the moved list is the same list: one row, no copy of it
    # a moved list that is short of the list it replaces is refused
    newer = new.replace("revised", "second")
    host.lists[newer] = docx_of([HEAD, rows[1]])
    host.page = moved(host.page, new, newer)
    state["files"][new]["rows"] = []       # as if the moved list had never been read
    st = M.run(state, host, "2026-12-25T12:00:00Z")
    assert any("a short list" in e for e in st["errors"])


def test_a_number_in_a_list_that_leaves_the_page_keeps_its_earlier_row(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    host.lists[U2024] = docx_of([HEAD, ["NOV-2026-DV-0262", "10/27/2024", "1", "Bladen", "Fayetteville",
                                        "1 Earlier Rd", "AWS090199"]])
    M.run(state, host, AT)
    r = {x["source_record_id"]: x for x in M.records(state, AT)[0]}["NOV-2026-DV-0262"]
    assert r["raw"]["report_date"] == "2024-10-27" and len(r["raw"]["rows"]) == 2
    host.page = moved(host.page, U2024, "https://www.deq.nc.gov/gone")
    M.run(state, host, LATER)
    r = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}["NOV-2026-DV-0262"]
    assert r["raw"]["report_date"] == "2024-10-27" and r["reported_at"] == "2024-10-27T00:00:00-04:00"
    assert r["raw"]["address"] == "1 Earlier Rd" and len(r["raw"]["rows"]) == 2
    assert r["raw"]["rows"][0]["no_longer_listed_since"] == "2026-12-24" and "no_longer_listed_since" not in r["raw"]
    assert r["raw"]["changed"]["date_received"] == ["10/27/2024", "10/14/26"]


def test_a_row_that_names_one_number_of_a_saved_record_joins_it(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    host.lists[U2026] = docx_of([HEAD, ["201900458", "2/1/2019", "1", "Lenoir", "Washington", "x", "AWD520086"],
                                 *[list(r) for r in (["NOV-2026-WQ-0004", "9/2/26", "", "Duplin", "Wilmington",
                                                      "Intersection of Kitty Noecker Rd and Cleon Smith Rd", ""],
                                                     ["NOV-2026-DV-0262", "10/14/26", "3", "Bladen", "Fayetteville",
                                                      "353 Pig Palace Ln, Clarkton, NC28433", "AWS090199"])]])
    M.run(state, host, LATER)
    recs = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}
    assert "201900458" not in recs
    r = recs["201900458+201900506+201900559"]
    assert len(r["raw"]["rows"]) == 2 and r["raw"]["numbers"] == ["201900458", "201900506", "201900559"]


def test_a_row_with_no_number_keeps_its_key_when_a_cell_is_emptied(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    key = next(k for k, r in state["records"].items() if r["rows"][0]["address"] == "107 Short Road, Cherryville NC")
    n = len(state["records"])
    rows, _ = M.read_list(PDF_2018)
    for r in rows:
        if r["address"] == "107 Short Road, Cherryville NC":
            r["address"] = ""
    entry = state["files"][U2018]
    M.fold_list(entry, rows, {}, {}, LATER)
    M.fold_records(state, LATER)
    assert len(state["records"]) == n and not state["records"][key].get("left_list_at")
    rec = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}[key]
    assert rec["raw"]["address"] == "107 Short Road, Cherryville NC"
    assert rec["raw"]["cells_from_an_earlier_read"] == {"address": "2026-12-23"}
    # and a numbered row whose number is emptied keeps its record
    rows, _ = M.read_list(PDF_2018)
    for r in rows:
        if r["incident"] == "NOV-2019-PC-0172":
            r["incident"] = ""
    M.fold_list(entry, rows, {}, {}, "2026-12-25T12:00:00Z")
    M.fold_records(state, "2026-12-25T12:00:00Z")
    assert len(state["records"]) == n and not state["records"]["NOV-2019-PC-0172"].get("left_list_at")


def test_a_page_read_with_its_list_failed_confirms_nothing_of_that_list(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    del host.lists[U2026]
    M.run(state, host, LATER)                      # the page reads, the list fails
    assert state["records"]["NOV-2026-DV-0262"]["last_listed_at"] == AT
    assert state["records"]["NOV-2019-PC-0172"]["last_listed_at"] == LATER       # answered unchanged
    host.page = moved(host.page, U2026, "https://www.deq.nc.gov/gone")
    M.run(state, host, "2026-12-25T12:00:00Z")
    r = {x["source_record_id"]: x for x in M.records(state, "2026-12-25T12:00:00Z")[0]}["NOV-2026-DV-0262"]
    assert r["raw"]["last_seen_in_list"] == "2026-12-23" and r["raw"]["no_longer_listed_since"] == "2026-12-25"


# ---------------------------------------------------------------- the page's links, stray text, saved points, the clock

def test_a_link_in_single_quotes_is_a_list_and_a_line_the_reader_cannot_place_refuses_the_page():
    page = INDEX.decode("utf-8").replace(f'href="{U2026}"', f"href='{U2026}'")
    got = M.parse_index(page)
    assert len(got["lists"]) == 19 and got["odd"] == [] and got["lists"][-1]["url"] == U2026
    bare = INDEX.decode("utf-8").replace(f'href="{U2026}"', f"href={U2026}")
    assert M.parse_index(bare)["lists"][-1]["url"] == U2026
    odd = page.replace("List of Complaints, January 1, 2026 to March 31, 2026: No Violations determined",
                       "List of Complaints, January 1, 2026 to March 31, 2026: pending")
    got = M.parse_index(odd)
    assert got["odd"] == ["List of Complaints, January 1, 2026 to March 31, 2026: pending"]
    with pytest.raises(ValueError, match="cannot place"):
        M.check_index({}, got)


def test_rows_drawn_outside_the_cells_refuse_the_list():
    assert len(M.read_list(pdf_of([page_with(ROW_A, ROW_B), [ROW_C]]))[0]) == 3
    # the second page's row drawn with no cell clipping: its text is all there, outside every cell
    loose = {1: [(77, 400, "NOV-2021-PC-0201"), (187, 400, "2/26/2021"), (500, 400, "Morrell Farm")]}
    with pytest.raises(ValueError, match="outside its table's cells"):
        M.read_list(pdf_of([page_with(ROW_A, ROW_B), [[" "] * 7]], loose=loose))
    # a page's heading and page number outside the cells are no row
    assert len(M.read_list(pdf_of([page_with(ROW_A)], loose={0: [(369, 54, "Page 1 of 2")]}))[0]) == 1
    with pytest.raises(ValueError, match="outside its table"):
        M.read_list(docx_with_paragraph("NOV-2025-PC-0158 5/27/2025"))


def docx_with_paragraph(text: str) -> bytes:
    z = zipfile.ZipFile(io.BytesIO(docx_of([HEAD, ROW_A])))
    doc = z.read("word/document.xml").replace(b"</w:tbl>", f"</w:tbl><w:p><w:r><w:t>{text}</w:t></w:r></w:p>".encode())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        out.writestr("word/document.xml", doc)
    return buf.getvalue()


def test_a_saved_permit_point_stays_when_the_permit_list_is_missing_or_drops_the_permit(tmp_path, small):
    state = {}
    M.run(state, gone_ok(Host(small, three_list_page())), AT)
    pts, _n, read_at = M.permit_points(ops_file(tmp_path, [{"source_key": "AWS090199", "lat": 34.7, "lon": -78.6}]))
    M.fold_permit_points(state, pts, read_at)
    assert state["permit_points"] == {"AWS090199": {"lat": 34.7, "lon": -78.6, "list_read_at": "2026-12-23T14:50:16Z"}}
    M.fold_permit_points(state, *M.permit_points(tmp_path / "missing.json")[::2])
    M.fold_permit_points(state, {}, "2026-12-30T00:00:00Z")
    r = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}["NOV-2026-DV-0262"]
    assert (r["lat"], r["lon"], r["coord_source"]) == (None, None, None)
    assert (r["raw"]["permit_list_point"]["lat"], r["raw"]["permit_list_point"]["lon"]) == (34.7, -78.6)
    assert r["raw"]["permit_list_point"]["list_read"] == "2026-12-23"


def test_main_keeps_the_saved_points_when_the_permit_list_is_gone(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "MIN_LISTS", 3)
    page = tmp_path / "index.html"
    page.write_bytes(three_list_page())
    argv = ["--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "events.json"), "--index-file", str(page)]
    for i, (u, b) in enumerate(((U2018, PDF_2018), (U2024, DOCX_2024), (U2026, DOCX_2026),
                                ("https://www.deq.nc.gov/gone", docx_of([HEAD, ROW_B])))):
        p = tmp_path / f"{i}.bin"
        p.write_bytes(b)
        argv += ["--list-file", f"{u}={p}"]
    ops = ops_file(tmp_path, [{"source_key": "AWS090199", "lat": 34.7, "lon": -78.6}])
    assert M.main(argv + ["--at", AT, "--operations", str(ops)]) == 0
    assert M.main(argv + ["--at", LATER, "--operations", str(tmp_path / "missing.json")]) == 0
    doc = json.loads((tmp_path / "events.json").read_text())
    r = next(x for x in doc["records"] if x["source_record_id"] == "NOV-2026-DV-0262")
    assert (r["lat"], r["lon"]) == (None, None) and doc["ok"] is True
    assert (r["raw"]["permit_list_point"]["lat"], r["raw"]["permit_list_point"]["lon"]) == (34.7, -78.6)


class Slow(Answer):
    def iter_content(self, n):
        for b in (b"x" * 10, b"x" * 10):
            self.clock[0] += 100
            yield b


def test_the_time_limit_holds_while_an_answer_is_received_and_the_list_waits_for_the_next_run(monkeypatch, small):
    clock = [0.0]
    monkeypatch.setattr(M.time, "monotonic", lambda: clock[0])
    slow = Slow(200, b"", {})
    slow.clock = clock
    wire(monkeypatch, [slow])
    with pytest.raises(M.OutOfTime):
        M.get("https://www.deq.nc.gov/a", M.Requests(None), None, 100, first=True, deadline=150)
    # in a run: the list cut by the clock is the first of the next run's queue
    state = {}
    host = gone_ok(Host(small, three_list_page()))

    def fetch(url, headers):
        if url == U2024:
            raise M.OutOfTime("the run's time limit passed: asked for again at the next run")
        return host(url, headers)
    st = M.run(state, fetch, AT)
    assert state["cycle"]["todo"] == [U2024, U2026] and st["lists_failed"] == 0 and st["errors"] == []
    st = M.run(state, host, SOON)
    assert st["lists_read"] == 2 and state["cycle"]["todo"] == []


def test_the_source_file_quotes_the_page_on_what_the_lists_hold():
    path = Path(__file__).resolve().parents[2] / "data" / "sources" / "nc-deq-afo-complaints-violations.yaml"
    text = " ".join(x.lstrip("#").strip() for x in path.read_text().splitlines())
    assert ('"The second set of tables below include a list of complaints about agricultural operations where a '
            'violation related to the complaint has been determined."') in text
    assert "name no material" not in text


# ---------------------------------------------------------------- occurrences, ownership, moved lists, the clock

TWICE = [["NOV-2022-PC-0237", "3/16/2022", "1", "Union", "Mooresville", "5914 Medlin Rd", "AWD900075"],
         ["NOV-2022-PC-0237", "3/25/2022", "1", "Union", "Mooresville", "", "AWD900075"]]
OTHERS = [[f"NOV-2022-PC-{n:04d}", "2/18/2022", "1", "Union", "Mooresville", f"{n} Example Rd", ""]
          for n in range(300, 308)]


def test_one_of_two_rows_of_a_number_removed_from_a_list_keeps_its_date(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    host.lists[U2024] = docx_of([HEAD] + TWICE + OTHERS)
    M.run(state, host, AT)
    host.lists[U2024] = docx_of([HEAD, TWICE[1]] + OTHERS)          # nine of ten rows: taken
    st = M.run(state, host, LATER)
    assert st["errors"] == []
    r = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}["NOV-2022-PC-0237"]
    assert r["raw"]["report_date"] == "2022-03-16" and len(r["raw"]["rows"]) == 2
    gone = [x for x in r["raw"]["rows"] if x.get("no_longer_listed_since")]
    assert len(gone) == 1 and gone[0]["row"]["Date Received"] == "3/16/2022"


def test_a_number_gained_through_a_joined_row_stays_with_its_record(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    lst = lambda cell: docx_of([HEAD, [cell, "2/1/2019", "1", "Lenoir", "Washington", "x", ""]])     # noqa: E731
    host.lists[U2024] = lst("201900777")
    M.run(state, host, AT)
    host.lists[U2024] = lst("201900777 , 201900778")
    M.run(state, host, LATER)
    host.lists[U2024] = lst("201900778")
    M.run(state, host, "2026-12-25T12:00:00Z")
    recs = {x["source_record_id"] for x in M.records(state, "2026-12-25T12:00:00Z")[0]}
    assert "201900777" in recs and "201900778" not in recs and "201900777+201900778" not in recs


def test_an_emptied_number_beside_a_second_row_of_that_number_keeps_its_record(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    host.lists[U2024] = docx_of([HEAD] + TWICE + OTHERS)
    M.run(state, host, AT)
    n = len(state["records"])
    host.lists[U2024] = docx_of([HEAD, ["", "3/16/2022", "1", "Union", "Mooresville", "5914 Medlin Rd", "AWD900075"],
                                 TWICE[1]] + OTHERS)
    M.run(state, host, LATER)
    assert len(state["records"]) == n
    r = {x["source_record_id"]: x for x in M.records(state, LATER)[0]}["NOV-2022-PC-0237"]
    assert sorted(x["row"]["Date Received"] for x in r["raw"]["rows"]) == ["3/16/2022", "3/25/2022"]
    assert not any(x.get("no_longer_listed_since") for x in r["raw"]["rows"])


@pytest.mark.parametrize("text", ["Letter Multiple 1 Bladen Fayetteville 2 Example Rd N/A",
                                  "Verbal Warnings Multiple 2 Catawba MRO"])
def test_a_stray_line_with_multiple_or_na_refuses_the_list(text):
    with pytest.raises(ValueError, match="outside its table's cells"):
        M.read_list(pdf_of([page_with(ROW_A)], loose={0: [(77, 200, text)]}))
    with pytest.raises(ValueError, match="outside its table"):
        M.read_list(docx_with_paragraph(text))
    # the footnote's own words are no row
    assert len(M.read_list(docx_with_paragraph("Multiple: Complaints where violations were determined.."))[0]) == 1


def test_a_paragraph_in_a_content_control_outside_the_table_refuses_the_list():
    z = zipfile.ZipFile(io.BytesIO(docx_of([HEAD, ROW_A])))
    doc = z.read("word/document.xml").replace(
        b"</w:tbl>", b"</w:tbl><w:sdt><w:sdtContent><w:p><w:r><w:t>201900506 2/1/2019</w:t></w:r></w:p></w:sdtContent>"
                     b"</w:sdt>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        out.writestr("word/document.xml", doc)
    with pytest.raises(ValueError, match="outside its table"):
        M.read_list(buf.getvalue())


def test_a_title_with_dates_written_with_slashes_is_no_row():
    title = "List of Complaints: 1/1/2019 to 3/31/2019"
    assert len(M.read_list(pdf_of([page_with(ROW_A)], loose={0: [(72, 580, title)]}))[0]) == 1
    words = [(72 + 30 * i, 580, w) for i, w in enumerate(title.split())]      # drawn word by word
    assert len(M.read_list(pdf_of([page_with(ROW_A)], loose={0: words}))[0]) == 1
    assert len(M.read_list(docx_with_paragraph(title))[0]) == 1


@pytest.mark.parametrize("answer", ["eof", "304", "timeout"])
def test_past_the_deadline_an_answer_a_304_or_an_error_is_out_of_time(monkeypatch, answer):
    clock = [0.0]
    monkeypatch.setattr(M.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(M.time, "sleep", lambda s: None)

    class EndsLate(Answer):
        def iter_content(self, n):
            yield b"x" * 10             # the last piece comes in time; the end of the answer at 200 seconds
            clock[0] = 200

    def late(url, **kw):
        if answer == "eof":
            return EndsLate(200, b"", {})
        clock[0] = 200                  # the answer comes at 200 seconds; the deadline is 150
        if answer == "timeout":
            raise requests.ReadTimeout("timed out")
        return Answer(304, b"", {})
    monkeypatch.setattr(M, "http_get", late)
    with pytest.raises(M.OutOfTime):
        M.get("https://www.deq.nc.gov/a", M.Requests(None), None, 100, first=True, deadline=150)
    clock[0] = 0
    if answer != "timeout":             # the same answer within the deadline is taken
        assert M.get("https://www.deq.nc.gov/a", M.Requests(None), None, 100, first=True, deadline=300)[0] in (200, 304)


def test_a_moved_list_whose_first_read_is_refused_keeps_the_old_rows_listed(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    M.run(state, host, AT)
    new = U2026.replace("7-1to9-30", "7-1to9-30-revised")
    host.lists[new] = docx_of([HEAD, ["NOV-2026-DV-0262", "10/14/26", "3", "Bladen", "Fayetteville",
                                      "353 Pig Palace Ln, Clarkton, NC28433", "AWS090199"]])       # one row of two
    host.page = moved(host.page, U2026, new)
    st = M.run(state, host, LATER)
    assert any("a short list" in e for e in st["errors"])
    for k in ("NOV-2026-WQ-0004", "NOV-2026-DV-0262"):
        assert not state["records"][k].get("left_list_at") and state["records"][k]["last_listed_at"] == AT


def test_last_listed_never_goes_back(small):
    state = {}
    host = gone_ok(Host(small, three_list_page()))
    host.lists[U2024] = docx_of([HEAD, ["NOV-2026-DV-0262", "10/27/2024", "1", "Bladen", "Fayetteville", "1 Earlier Rd",
                                        "AWS090199"]])
    M.run(state, host, AT)
    del host.lists[U2026]
    M.run(state, host, LATER)                  # U2024 confirmed the 24th, U2026 failed
    assert state["records"]["NOV-2026-DV-0262"]["last_listed_at"] == LATER
    host.page = moved(host.page, U2024, "https://www.deq.nc.gov/gone")
    M.run(state, host, "2026-12-25T12:00:00Z")    # U2024 leaves the page; U2026 fails again
    assert state["records"]["NOV-2026-DV-0262"]["last_listed_at"] == LATER


def test_a_link_with_no_address_refuses_the_page():
    page = INDEX.decode("utf-8").replace(f'href="{U2026}"', 'href=""')
    got = M.parse_index(page)
    assert len(got["lists"]) == 18 and len(got["odd"]) == 1
    with pytest.raises(ValueError, match="cannot place"):
        M.check_index({}, got)
