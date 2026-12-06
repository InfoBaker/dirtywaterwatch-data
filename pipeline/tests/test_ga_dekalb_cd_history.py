"""DeKalb County's consent-decree reports before Q3 2023 (ingest/ga_dekalb_cd_quarterly.py, history read 2026-12-06).

Fixture ga_dekalb_cd_history.json: excerpts of real reports, a few rows each, every house number replaced by 100.
"text": the text pypdf reads from rows of the "Table N." reports (Q4 2021 on) whose cells the reader did not read
before (Yes/No flags, "Not sure" and "Not in The PASARP Area", a revised restoration, two rain gauges, "Outside Con").
"sheets": the positioned runs and cell borders cd_report_common.pdf_layout reads from the tracking sheets of 2012 to
Q3 2021 (the County's November 2016 supplement of 2012, Q1 and Q4 2016, Q1 2017, Q1 and Q4 2020, Q3 2021).
"""
import io
import json
from pathlib import Path

import pytest

from ingest import cd_report_common as C
from ingest import ga_dekalb_cd_quarterly as G

FIX = Path(__file__).parent / "fixtures"
H = json.loads((FIX / "ga_dekalb_cd_history.json").read_text())
S, X = H["sheets"], H["text"]
PLACES = {"NANCY CREEK": {"slugs": ["nancy-creek-ga"], "why": "the record of that name in the area"},
          "PANTHERS BRANCH CREEK": {"slugs": ["panthers-branch-ga"], "why": "the record of that name in the area"},
          "NORTH FORK PEACHTREE CREEK": {"slugs": ["north-fork-peachtree-creek-ga"],
                                         "why": "the record of that name in the area"},
          "SOUTH RIVER": {"slugs": ["south-river-ga"], "why": "the record of that name in the area"}}


def sheets(*names):
    """parse_sheets over fixture pages; a Spills page first when only another table is asked for."""
    if not any(S[n]["text"] == "Spill No." for n in names):
        names = ("s2012_spills",) + names
    return G.parse_sheets([S[n]["text"] for n in names], [S[n]["page"] for n in names])


def records(quarter, rep):
    per = G.period_of(quarter)
    rows, _ = G.in_period(rep["rows"], per)
    st = {"reports": {quarter: dict(rep, rows=rows, quarter=quarter, period=per, url=f"https://dekalbcountyga.gov/{quarter}.pdf",
                                    read_at="2026-12-06T12:00:00Z", sha256="x")}}
    out, _ = G.build(st, epd=[], places=PLACES)
    return {r["source_record_id"]: r for r in out}


# ---------------------------------------------------------------- the tracking sheets, read by position

def test_supplement_spills_split_the_description_from_the_receiving_water():
    """The 2016 supplement's tables have no column between the description and the receiving stream: plain text
    runs them together ("GREASE BLOCKED MAIN PANTHERS BRANCH CREEK"); by position each cell is its own."""
    rep = sheets("s2012_spills")
    assert rep["counts"] == {"spill": 3} and rep["not_read"] == {} and rep["layout"] == "tracking sheet"
    r = {x["no"]: x for x in rep["rows"]}
    assert r["1"]["address"] == "100 WINTERS CHAPEL ROAD"          # a cell on two lines, joined
    assert r["1"]["description"] == "GREASE BLOCKED MAIN DOWNSTREAM OF APARTMENTS" and r["1"]["water"] == "NANCY CREEK"
    assert r["2"]["water"] == "PANTHERS BRANCH CREEK" and r["2"]["tributary"] == "N/A" and r["2"]["cause"] == "GR"
    assert r["3"]["water"] == "NORTH FORK PEACHTREE CREEK" and r["3"]["manhole"] == "202-s063"
    recs = records("2012S", rep)
    s1 = recs["spill:2012:1"]
    assert s1["started_at"] == "2012-01-03T08:25:00-05:00" and s1["ended_at"] == "2012-01-03T16:55:00-05:00"
    assert s1["volume_gal"] == 20400 and s1["water_slugs"] == ["nancy-creek-ga"]
    assert s1["waterbody_text"] == "NANCY CREEK (tributary: U)" and s1["outfall_name"] == "100 WINTERS CHAPEL ROAD, DUNWOODY"
    assert s1["raw"]["report_layout"] == "tracking sheet" and s1["raw"]["notice_24h_to_epd"] == "01/04/12"
    assert recs["spill:2012:2"]["water_slugs"] == ["panthers-branch-ga"]


def test_newly_reported_rows_and_unknown_gallons():
    """Rows the County marks * (found by its 2016 review, not reported at the time): the mark is kept, the number
    read without it; "UNK" gallons give no figure."""
    rep = sheets("s2012_spills_new")
    r = {x["no"]: x for x in rep["rows"]}
    assert r["11"]["newly_reported"] is True and r["12"]["newly_reported"] is False
    s = records("2012S", rep)["spill:2012:11"]
    assert "newly reported" in s["raw"]["newly_reported"] and s["volume_gal"] is None and s["volume_text"] is None
    assert s["waterbody_text"] == "PEACHTREE CREEK (tributary: U)"


def test_supplement_overflows_and_two_digit_years():
    """Overflows reach no water; a restoration written with two digits of the year ("01/04/12") reads as 2012; one
    before the time reported gives no end."""
    rep = sheets("s2012_overflows")
    recs = records("2012S", rep)
    o6 = recs["overflow:2012:6"]
    assert o6["ended_at"] == "2012-01-04T21:00:00-05:00" and o6["raw"]["restoration_as_written"] == "01/04/12 21:00"
    assert o6["raw"]["reached_water"] is False and o6["waterbody_text"] is None and o6["volume_gal"] == 100
    o5 = recs["overflow:2012:5"]                    # reported 21:45, restored "0:00" the same day: no end
    assert o5["ended_at"] is None and o5["status"] == "unknown" and "end_note" in o5["raw"]


def test_q1_2016_overflows_have_no_city_cause_or_restoration():
    rep = sheets("q1_2016_overflows")
    assert rep["not_read"] == {}
    recs = records("2016Q1", rep)
    o = recs["overflow:2016:49"]
    assert o["outfall_name"] == "100 ROMAN COURT" and o["raw"]["city"] is None
    assert o["ended_at"] is None and o["status"] == "unknown" and o["started_at"] == "2016-01-13T12:05:00-05:00"
    assert "address in DeKalb County" in o["raw"]["place_note"]


def test_q4_2016_cells_drawn_as_one_line_are_cut_at_the_borders():
    """Q4 2016's rows are drawn as one line of text moved cell by cell (plain text: one string); the pieces' positions
    and the cell borders give the cells."""
    rep = sheets("q4_2016_spills")
    r = {x["no"]: x for x in rep["rows"]}
    assert r["107"]["description"] == "BROKEN 18in MAIN LEAKING INTO SHOAL CREEK" and r["107"]["water"] == "SHOAL CREEK"
    assert r["105"]["cause"] == "CRK BRK" and r["105"]["water"] == "NANCY CREEK"
    assert records("2016Q4", rep)["spill:2016:107"]["volume_gal"] == 181760


def test_q1_2017_sheet_without_city_or_manhole():
    rep = sheets("q1_2017_spills")
    r = {x["no"]: x for x in rep["rows"]}
    assert r["1"]["city"] is None and r["1"]["manhole"] is None and r["1"]["pipe_in"] == "4"
    assert r["1"]["cause"] == "STORM" and r["1"]["water"] == "SUGAR CREEK" and r["1"]["tributary"] == "A"


def test_q3_2021_sheet_with_pasarp_capacity_and_rain_gauge():
    rep = sheets("q3_2021_spills")
    r = {x["no"]: x for x in rep["rows"]}
    assert r["115"]["pasarp"] == "A-IG2" and r["115"]["determination"] == "NON CAPACITY"
    assert r["115"]["rain_gauge"] == "RGNFORK3" and r["115"]["rain_in"] == "0.20"
    assert r["115"]["water"] == "NORTH FORK PEACHTREE CREEK" and r["116"]["pasarp"] == "Not in a PASARP Area"


def test_clock_times_with_seconds_revisions_and_overflowing_cells():
    """"12:17:00 PM(12:15)": 12:17 reported, revised to 12:15 (the start); a date and time written past the date
    cell's border into the time cell ("3/2/2020 9 :50:00 AM(09:3" "0)") read whole; the County's words kept."""
    recs = records("2020Q4", sheets("q4_2020_spill_ampm"))
    s = recs["spill:2020:240"]
    assert s["started_at"] == "2020-10-11T12:15:00-04:00"
    assert s["raw"]["reported_to_dwm_as_written"] == "10/11/2020 12:17:00 PM"
    assert s["raw"]["reported_to_dwm_revised_as_written"] == "12:15"
    assert s["ended_at"] is None                    # restored 1:15, before the time reported
    rep = sheets("q1_2020_spill_time")
    assert rep["not_read"] == {}
    s95 = records("2020Q1", rep)["spill:2020:95"]
    assert s95["started_at"] == "2020-03-02T09:30:00-05:00" and s95["ended_at"] == "2020-03-02T09:42:00-05:00"


def test_a_row_without_a_clock_time_is_dated_to_the_day():
    page = json.loads(json.dumps(S["q1_2017_spills"]["page"]))
    for r in page["runs"]:
        if r[3] == "9:21":
            r[3] = "UNK"
    rep = G.parse_sheets(["Spill No."], [page])
    s = records("2017Q1", rep)["spill:2017:1"]
    assert s["time_precision"] == "day" and s["started_at"] == "2017-01-03" and s["raw"]["reported_to_dwm_as_written"] == "1/3/2017 UNK"


def test_a_page_whose_columns_do_not_map_is_counted_not_read():
    """A page that lost a column (here the receiving stream's cells) is not guessed: its rows are counted, never
    read, and the page is named."""
    page = json.loads(json.dumps(S["q4_2016_spills"]["page"]))
    page["runs"] = [r for r in page["runs"] if not r[3].endswith("CREEK") or r[3].startswith("BROKEN")]
    rep = G.parse_sheets(["Spill No."], [page])
    assert rep["rows"] == [] and rep["not_read"] == {"spill": 3}
    assert rep["pages_not_mapped"][0]["page"] == 1 and rep["pages_not_mapped"][0]["table"] == "spill"


def test_page_kinds_follow_the_column_labels():
    assert G.page_kinds(["Spill No.\n1 1/3/2012", "2 1/4/2012", "Overflow\nNo. Date Overflow", "Building\nBack-up\nNo.",
                         "Lateral\nIssue No. Date"]) == ["spill", "spill", "overflow", "backup", "lateral"]
    assert G.page_kinds(["Spill No. ... Overflow No."]) == [None]


def test_a_report_with_no_spills_table_or_no_text():
    with pytest.raises(G.ReadError):
        G.parse_sheets(["Overflow No."], [S["s2012_overflows"]["page"]])
    with pytest.raises(G.NoTextLayer):
        G.parse_any(["", " ", ""], b"")


# ---------------------------------------------------------------- the "Table N." reports: cells read since 2026-12-06

def test_table_rows_with_yes_no_flags_and_other_pasarp_words():
    r = G.parse_report(X["q4_2021_yes_no"])["rows"][0]
    assert r["fish_kill"] == "No" and r["major_spill"] == "Yes" and r["water"] == "Peavine Creek"
    assert G.parse_report(X["q4_2021_not_sure"])["rows"][0]["pasarp"] == "Not sure"
    assert G.parse_report(X["q3_2022_the_pasarp"])["rows"][0]["pasarp"] == "Not in The PASARP Area"
    assert G.parse_report(X["q1_2024_outside_con"])["rows"][0]["cause"] == "Outside Con"


def test_a_revised_restoration_is_the_end():
    """"1/4/2023 (1/5/2023) 12:00": the County revised the restoration date as it revises the time reported."""
    rep = G.parse_report(X["q1_2023_revised_restoration"])
    s = records("2023Q1", rep)["spill:2023:20"]
    assert s["started_at"] == "2023-01-04T03:00:00-05:00" and s["ended_at"] == "2023-01-05T12:00:00-05:00"
    assert s["raw"]["restoration_as_written"] == "1/4/2023 12:00" and s["raw"]["restoration_revised_as_written"] == "1/5/2023"
    assert "revised" in s["raw"]["ended_at_basis"]


def test_two_rain_gauges():
    r = G.parse_report(X["q1_2022_two_gauges"])["rows"][0]
    assert (r["rain_gauge"], r["rain_in"], r["rain_gauge_2"], r["rain_in_2"]) == ("RGINTREN11", "0.70", "RGSHO3", "0.93")
    assert r["water"] == "Doolittle Creek"


# ---------------------------------------------------------------- records across reports

def test_two_spills_under_one_year_and_number_are_both_kept():
    """Q4 2021's spills 212 to 221 are dated January 2022 (the County's 2021 numbers carried on) and Q4 2022 numbers its
    own 212 on: both are records, the older under its report's quarter; a row a newer report repeats is one record."""
    a = dict(G.parse_report(X["q4_2021_yes_no"])["rows"][0], no="212", date="1/3/2022", date_revised=None)
    b = dict(a, date="12/5/2022", address="100 Martina Way")
    rep = lambda q, row: {"rows": [row], "quarter": q, "period": G.period_of(q), "url": q, "read_at": "t"}
    out, _ = G.build({"reports": {"2021Q4": rep("2021Q4", a), "2022Q4": rep("2022Q4", b)}}, epd=[], places=PLACES)
    by = {r["source_record_id"]: r for r in out}
    assert set(by) == {"spill:2022:212", "spill:2022:212:2021Q4"}
    assert by["spill:2022:212"]["outfall_name"].startswith("100 Martina Way")
    out, _ = G.build({"reports": {"2021Q4": rep("2021Q4", a), "2022Q1": rep("2022Q1", dict(a, gallons="99"))}},
                     epd=[], places=PLACES)
    assert [r["volume_gal"] for r in out] == [99]


def test_a_date_reported_a_year_from_the_period_is_a_typo_not_read():
    row = G.parse_report(X["q3_2022_the_pasarp"])["rows"][0]
    keep, out = G.in_period([row, dict(row, date="5/26/3022"), dict(row, date="6/25/29")], G.period_of("2022Q3"))
    assert keep == [row] and len(out) == 2


# ---------------------------------------------------------------- the index, the supplement and the scans

def test_index_lists_the_supplement_and_the_2016_q2_report():
    page = ('<a href="/f/a.pdf">DeKalb County Supplement Cover Letter, Introduction, and 2012 Combined Quarterly Reports</a>'
            '<a href="/f/b.pdf">DeKalb County 2013 Combined Quarterly Reports</a>'
            '<a href="/f/c.pdf">DeKalb County 2012-2015 Quarterly Reports</a>'
            '<a href="/f/d.pdf">2nd Quarter 2016 and Cover Letter</a>'
            '<a href="/f/e.pdf">1st Quarter Report 2012</a><a href="/f/f.pdf">2014 Semi-Annual Report (January - June)</a>')
    links = G.report_links(page)
    assert set(links) == {"2012S", "2013S", "2016Q2", "2012Q1"}
    assert G.listed_quarters(links) == ["2012S", "2013S", "2016Q2"]     # 2012 Q1 is restated by the supplement
    assert G.period_of("2013S") == ["2013-01-01", "2013-12-31"]
    assert G.due({}, links, "2026-12-06T12:00:00Z", True) == ["2012S", "2013S", "2016Q2"]


class Resp:
    def __init__(self, text=None, content=None, status=200):
        self.text, self.content, self.status_code = text, content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code), response=self)


def test_a_scanned_report_is_a_standing_gap_and_not_fetched_every_day(tmp_path, monkeypatch):
    """A report whose pages hold no text, not among the recorded scans (here a made-up Q1 2019 scan): kept out of pending, listed in meta.unread and
    meta.barriers as a gap confirmed at the source; new in its first run (exit 1, partial), standing from the second
    (exit 0, health true); fetched again only for a new address or a new parser."""
    index = ('<a href="/f/q1.pdf">DeKalb County 2019 1st Quarterly Report</a>'
             '<a href="/f/q3.pdf">DeKalb County 2022 3rd Quarterly Report</a>')
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: ((["", ""], 0) if content == b"scan"
                                                           else (X["q3_2022_the_pasarp"], 0)))
    calls = []

    def get(u):
        calls.append(u)
        if u == G.INDEX:
            return Resp(text=index)
        return Resp(content=b"scan" if u.endswith("q1.pdf") else b"text")
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    assert G.run("2026-12-06T12:00:00Z", st, out, get=get, backfill=True, epd=[], places=PLACES) == 1
    doc = json.loads(out.read_text())
    assert doc["ok"] is False and "Q1 2019" in doc["error"] and doc["count"] == 1
    assert doc["meta"]["unread"] == {"2019Q1": "the report is a scanned image with no text layer"}
    assert doc["meta"]["pending"] == {} and doc["meta"]["barriers"][0]["barrier"] == "scanned image, no text layer"
    calls.clear()
    assert G.run("2026-12-06T13:00:00Z", st, out, get=get, backfill=True, epd=[], places=PLACES) == 0
    doc = json.loads(out.read_text())
    assert doc["ok"] is True and doc["meta"]["standing_gaps"] == 1 and not any(u.endswith("q1.pdf") for u in calls)
    assert doc["meta"]["barriers"][0]["items"][0]["standing"] is True


def test_a_newest_report_in_an_unknown_layout_keeps_the_run_partial(tmp_path, monkeypatch):
    index = '<a href="/f/q3.pdf">DeKalb County 2026 3rd Quarterly Report</a>'
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (["Some other table " * 10] * 3, 0))
    monkeypatch.setattr(G.C, "pdf_layout", lambda content: ([None, None, None], 3))
    get = lambda u: Resp(text=index) if u == G.INDEX else Resp(content=b"x")
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    for at in ("2026-12-06T12:00:00Z", "2026-12-06T13:00:00Z", "2026-12-06T14:00:00Z", "2026-12-06T15:00:00Z"):
        assert G.run(at, st, out, get=get, epd=[], places=PLACES) == 1
    doc = json.loads(out.read_text())
    assert doc["ok"] is False and "the 2026Q3 report is not read" in doc["error"]
    assert doc["meta"]["unread"]["2026Q3"] == "no Spills table in the report"


# ---------------------------------------------------------------- cd_report_common.pdf_layout on a real PDF

def _pdf(content: bytes) -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter()
    page = w.add_blank_page(width=400, height=200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica"),
                             NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    s = DecodedStreamObject()
    s.set_data(content)
    page[NameObject("/Contents")] = w._add_object(s)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def test_pdf_layout_reads_pieces_rules_and_cells():
    """Two rows drawn as one text line each, moved cell by cell (Td), with the cell borders as thin rectangles: the
    runs stop at a border even where the gap is small, and table_rows gives each row its cells."""
    rules = b"".join(b"%d 40 0.5 120 re f\n" % x for x in (10, 30, 80, 150, 230, 300, 330, 360, 380))
    rules += b"10 159.75 370 0.5 re f\n10 139.75 370 0.5 re f\n10 119.75 370 0.5 re f\n"
    text = (b"BT /F1 6 Tf 1 0 0 1 12 148 Tm (1) Tj 20 0 Td (1/3/2012) Tj 50 0 Td (GREASE BLOCKED) Tj 70 0 Td "
            b"(NANCY CREEK) Tj ET\n"
            b"BT /F1 6 Tf 1 0 0 1 12 128 Tm (2*) Tj 20 0 Td (1/4/2012) Tj 50 0 Td (ROOTS) Tj 70 0 Td (SHOAL) Tj ET\n")
    import logging
    level = logging.getLogger("pypdf").level
    pages, bad = C.pdf_layout(_pdf(rules + text))
    assert logging.getLogger("pypdf").level == level        # pypdf's warnings quieted for the read only
    assert bad == 0 and len(pages[0]["hrules"]) == 3 and len(pages[0]["vrules"]) == 9
    texts = [r[3] for r in pages[0]["runs"]]
    assert "GREASE BLOCKED" in texts and "NANCY CREEK" in texts
    anchors, rows, how = C.table_rows(pages[0])
    assert how == "rules+vrules" and [a[3] for a in anchors] == ["1", "2*"]
    assert rows[0][:4] == ["1", "1/3/2012", "GREASE BLOCKED", "NANCY CREEK"]
    assert rows[1][:4] == ["2*", "1/4/2012", "ROOTS", "SHOAL"]


# ---------------------------------------------------------------- fix round (review 2026-12-06)

PAGE2_TEXT = ("Spill No.\n4 1/8/2012 14:10 N N 1,120 100 DELANO DRIVE DECATUR 183-s023 8 GRDB\n"
              "5 1/12/2012 21:25 N N 2,600 100 SIGMAN STREET STONE MOUNTAIN 074-s036 8 GRDB")


def test_a_table_page_whose_layout_fails_is_a_page_not_mapped():
    """P1: pdf_layout gives None for a page it could not read; a Spills page so lost counts its rows not read (as
    many as its text starts), is named, and is counted in layout_pages_not_read."""
    rep = G.parse_sheets(["Spill No.", PAGE2_TEXT], [S["s2012_spills"]["page"], None])
    assert len(rep["rows"]) == 3 and rep["not_read"] == {"spill": 2} and rep["layout_pages_not_read"] == 1
    assert rep["pages_not_mapped"] == [{"page": 2, "table": "spill", "rows": 2, "why": "the page's layout could not be read"}]


def test_rows_the_text_starts_that_position_does_not_find_are_counted():
    text = "Spill No.\n" + "\n".join(f"{n} 1/{n}/2012 8:25 N N 100" for n in (1, 2, 3, 4))
    rep = G.parse_sheets([text], [S["s2012_spills"]["page"]])
    assert len(rep["rows"]) == 3 and rep["not_read"] == {"spill": 1}
    assert rep["pages_not_mapped"][0]["why"] == "4 rows in the page's text, 3 found by position"
    assert rep["layout_pages_not_read"] == 0


def test_a_report_with_a_failed_layout_page_stays_pending_and_the_run_partial(tmp_path, monkeypatch):
    """P1: the read is kept (it loses no saved row), the report stays pending and is tried again every RETRY_H hours,
    and the run is partial until a read takes every page."""
    index = '<a href="/f/a.pdf">DeKalb County Supplement Cover Letter, Introduction, and 2012 Combined Quarterly Reports</a>'
    whole = {"ok": False}
    monkeypatch.setattr(G.C, "pdf_pages", lambda content: (["Spill No.", PAGE2_TEXT], 0))
    monkeypatch.setattr(G.C, "pdf_layout", lambda content: (
        [S["s2012_spills"]["page"], S["s2012_spills_new"]["page"] if whole["ok"] else None], 0 if whole["ok"] else 1))
    calls = []

    def get(u):
        calls.append(u)
        return Resp(text=index) if u == G.INDEX else Resp(content=b"x")
    out, st = tmp_path / "ev.json", tmp_path / "st.json"
    assert G.run("2026-12-06T12:00:00Z", st, out, get=get, backfill=True, epd=[], places=PLACES) == 1
    doc = json.loads(out.read_text())
    assert doc["ok"] is False and doc["count"] == 3 and "2012S" in doc["error"] and "1 page unread" in doc["error"]
    assert doc["meta"]["pending"]["2012S"]["pages_not_read"] == 1
    assert doc["meta"]["reports_read"]["2012S"]["pages_not_mapped"][0]["page"] == 2
    calls.clear()
    assert G.run("2026-12-06T13:00:00Z", st, out, get=get, backfill=True, epd=[], places=PLACES) == 1
    assert not [u for u in calls if u != G.INDEX] and json.loads(out.read_text())["ok"] is False
    whole["ok"] = True                  # the page reads on the retry a day later
    assert G.run("2026-12-07T13:00:00Z", st, out, get=get, backfill=True, epd=[], places=PLACES) == 0
    doc = json.loads(out.read_text())
    assert doc["ok"] is True and doc["meta"]["pending"] == {} and doc["count"] == 5


def test_a_date_cell_on_two_centred_lines_with_words_starts_its_row():
    """A row whose date cell reads "4/4/2019 (spill" "date 3/28/2019)" on two centred lines, its first line drawn
    right of the second: the row is found and the date in the parentheses is the County's revised date."""
    page = json.loads(json.dumps(S["q4_2016_spills"]["page"]))
    r = next(x for x in page["runs"] if x[3] == "10/4/2016")
    page["runs"].remove(r)
    page["runs"] += [[r[0] + 2.0, r[1] + 12, r[2] + 2.4, "10/4/2016 (spill", r[4]],
                     [r[0] - 1.0, r[1] + 10, r[2] - 2.4, "date 10/3/2016)", r[4]]]
    rep = G.parse_sheets(["Spill No."], [page])
    assert rep["not_read"] == {} and len(rep["rows"]) == 3
    s = records("2016Q4", rep)["spill:2016:105"]
    assert s["started_at"] == "2016-10-03T11:29:00-04:00"
    assert s["raw"]["reported_to_dwm_revised_as_written"] == "spill date 10/3/2016"


def _two_reports(*seq):
    """build() over reports given as (quarter, row) in reading order."""
    reps = {q: {"rows": [row], "quarter": q, "period": G.period_of(q), "url": q, "read_at": "t"} for q, row in seq}
    out, _ = G.build({"reports": reps}, epd=[], places=PLACES)
    return {r["source_record_id"]: r for r in out}


def test_a_repeat_after_a_number_collision_is_still_one_record():
    """P2: Q4 2021's spill 212 (1/3/2022, Thrasher Circle) and Q4 2022's different spill 212 (Martina Way); a later
    report repeating either one updates that record, never adds a third."""
    t = dict(G.parse_report(X["q4_2021_yes_no"])["rows"][0], no="212", date="1/3/2022", date_revised=None,
             address="100 Thrasher Circle", gallons="1,000")
    m = dict(t, date="12/5/2022", address="100 Martina Way", gallons="2,000")
    by = _two_reports(("2021Q4", t), ("2022Q4", m), ("2023Q1", dict(t, gallons="1,500")))
    assert set(by) == {"spill:2022:212", "spill:2022:212:2021Q4"}
    assert by["spill:2022:212:2021Q4"]["volume_gal"] == 1500 and by["spill:2022:212"]["volume_gal"] == 2000
    by = _two_reports(("2021Q4", t), ("2022Q4", m), ("2023Q1", dict(m, gallons="2,500")))
    assert set(by) == {"spill:2022:212", "spill:2022:212:2021Q4"} and by["spill:2022:212"]["volume_gal"] == 2500
    by = _two_reports(("2021Q4", t), ("2022Q1", dict(t, gallons="1,500")), ("2022Q4", m))
    assert set(by) == {"spill:2022:212", "spill:2022:212:2021Q4"}       # the quarter that first listed it
    assert by["spill:2022:212:2021Q4"]["volume_gal"] == 1500


ONE = "the record of that name in the area"
SPELL = json.loads((Path(__file__).resolve().parents[2] / "research" / "ga" / "dekalb-spellings-check.json").read_text())


@pytest.fixture(scope="module")
def dekalb():
    return G.area_waters()


def test_each_kept_spelling_fits_the_addresses_of_the_reports_that_use_it(dekalb):
    """P3: every misspelling the reader reads (SPELLINGS, added 2026-12-06) was checked against the reports that use
    it (research/ga/dekalb-spellings-check.json): it places on its record, and each traced address lies near that
    record's line and drains to it (USGS NLDI), the two South Fork addresses at the edge of its basin named there."""
    import math
    from shapely.geometry import Point, shape
    kept = [e for e in SPELL["spellings"] if e["decision"] == "kept"]
    assert {e["spelling"] for e in kept} | {"Cobb Creek", "Lucky Shoal Creek", "Panthers Branch Creek", "Barbashela",
                                            "Lower Snapfinger Creek", "Upper Snapfinger Creek", "Upper Crooked Creek",
                                            "Marsh Creek"} == {n for v in G.SPELLINGS.values() for n in v}
    for e in kept:
        assert e["spelling"] in G.SPELLINGS[e["slug"]] and dekalb.match(e["spelling"]) == ([e["slug"]], ONE)
        rec = next(w for w in dekalb.by_name[C._name_key(e["spelling"])] if w["slug"] == e["slug"])
        assert str(rec["gnis_id"]) == str(e["gnis_id"])
        line = shape(rec["geometry"])
        traced = [r for r in e["reports"] if r.get("point")]
        assert traced, e["spelling"]
        for r in traced:
            km = line.distance(Point(r["point"][1], r["point"][0])) * 111 * math.cos(math.radians(33.8))
            assert abs(km - r["km_to_record"]) < 0.05, r["record"]
            if r["fits"]:
                assert str(e["gnis_id"]) in r["downstream_gnis"] and km < 2.5, r["record"]
        misses = [r["record"] for r in traced if not r["fits"]]
        assert len(misses) < len(traced) / 2 and all(m in e["finding"] for m in misses), e["spelling"]
    for e in SPELL["spellings"]:
        if e["decision"] == "dropped":
            assert e["spelling"] not in {n for v in G.SPELLINGS.values() for n in v}
    # Luna's example: supplement 2012 spill 45 (Carthage Road, Tucker) drains to the South Fork
    s45 = next(r for e in kept for r in e["reports"] if r["record"] == "spill:2012:45")
    assert s45["fits"] and s45["downstream"][0] == "South Fork Peachtree Creek"


def test_date_cells_with_a_revision_in_parentheses():
    for cell, d, r in (("1/3/2019- (12/28/18)", "1/3/2019", "12/28/18"), ("10/11/2020(10/10 /2020)", "10/11/2020", "10/10 /2020"),
                       ("2/7/2020 (spill date 2/6/2020)", "2/7/2020", "spill date 2/6/2020")):
        m = G.DATE_REV.match(cell)
        assert (m.group("d"), m.group("r")) == (d, r), cell
    assert C.CELL_DATE_START.match("1/3/2019- (12/28/18)") and not C.CELL_DATE_START.match("1/3/20190")


def test_a_revised_date_with_an_overlong_year_is_no_date():
    from ingest import ga_dekalb_cd_quarterly as G
    found = lambda text: (m.group(0) if (m := G.REVISED_DATE.search(text)) else None)
    assert found("(spill started date 12/28/20214)") is None
    assert found("(spill date 2/6/2020)") == "2/6/2020"
    assert found("(10/10 /2020)") is None or found("(10/10 /2020)").replace(" ", "") == "10/10/2020"
    assert found("- (12/28/18)") == "12/28/18"
    assert found("(spill started date 8/14/2019)") == "8/14/2019"
    assert found("(1/3/219)") is None


def test_the_recorded_2018_scan_stands_from_its_first_run_and_another_scan_does_not():
    from ingest import ga_dekalb_cd_quarterly as G
    from ingest import standing_gaps as SG
    scan = {"url": "https://example.org/2018q1.pdf", "cause": "no-text-layer", "reason": "a scanned image"}
    first = SG.reconcile(None, [G.unread_gap("2018Q1", scan)], "2026-12-06T16:00:00Z")
    assert first.exit_code == 0 and first.standing == ["2018Q1"]
    other = SG.reconcile(None, [G.unread_gap("2019Q2", scan)], "2026-12-06T16:00:00Z")
    assert other.exit_code == 1
    layout = SG.reconcile(None, [G.unread_gap("2018Q1", dict(scan, cause="layout-check"))], "2026-12-06T16:00:00Z")
    assert layout.exit_code == 1
