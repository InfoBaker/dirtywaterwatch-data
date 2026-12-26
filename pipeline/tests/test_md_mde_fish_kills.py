"""MDE's yearly fish kill reports (ingest/md_mde_fish_kills.py): the kills MDE attributes to manure or another livestock
waste, as farm waste releases. fixtures/md_mde_fish_kills/<year>.json hold the text pypdf read on 2026-12-23 from the
reports of 2016, 2017, 2018, 2020, 2022, 2023 and 2025 (mde.maryland.gov), page by page, cut to the first page and the pages that
describe kills (every kill entry of the report is on them); they hold no telephone number or e-mail address.
index.html is the fish kill page's links as served on 2026-12-23, in its order, the rest of the page cut. The tests make
PDFs of those page texts with pypdf (make_pdf), so the reader's whole path, PDF to records, runs.
Run from pipeline/: python -m pytest tests/test_md_mde_fish_kills.py -q
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import md_mde_fish_kills as F  # noqa: E402
from ingest.run_limits import Stopped  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "md_mde_fish_kills"
AT = "2026-12-23T15:30:00Z"
BASE = "https://mde.maryland.gov/programs/water/FishandShellfish/Documents/Fish_Kill_Reports/"
FILES = {2018: "2018_FK_ANNUAL_REPORT_FINAL.pdf", 2020: "2020_FK_ANNUAL_REPORT_FINAL.pdf",
         2023: "2023FishKillReportFINAL.pdf", 2025: "2025FishKillReportFINAL.pdf"}
INDEX = (FIX / "index.html").read_text(encoding="utf-8")


def pages(year: int) -> list[str]:
    return list(json.loads((FIX / f"{year}.json").read_text(encoding="utf-8"))["pages"].values())


def make_pdf(texts: list[str]) -> bytes:
    """A PDF whose pages hold the given texts, one line per text line (pypdf)."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica"),
                             NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    for text in texts:
        page = w.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        ops, y = [], 760
        for line in text.splitlines():
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"BT /F1 9 Tf 1 0 0 1 20 {y} Tm ({esc}) Tj ET")
            y -= 11
        s = DecodedStreamObject()
        s.set_data("\n".join(ops).encode("cp1252", errors="replace"))
        page[NameObject("/Contents")] = w._add_object(s)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


PDFS = {y: make_pdf(pages(y)) for y in FILES}
SMALL = make_pdf(["Report", "No kill numbers here."])


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(F, "http_get", refuse)
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    monkeypatch.setattr(F, "stop_on_term", lambda: None)


def saved_run(tmp_path, at=AT, years=FILES, index=INDEX, pdfs=None):
    (tmp_path / "index.html").write_text(index, encoding="utf-8")
    argv = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--index-file", str(tmp_path / "index.html")]
    for y in years:
        p = tmp_path / FILES[y]
        p.write_bytes((pdfs or PDFS)[y])
        argv += ["--report-file", f"{BASE}{FILES[y]}={p}"]
    rc = F.main(argv)
    return rc, json.loads((tmp_path / "out.json").read_text())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    rc, d = saved_run(tmp_path_factory.mktemp("first"))
    return {r["source_record_id"]: r for r in d["records"]}, d


# ---------------------------------------------------------------- the entries of a report

def test_the_2025_report_gives_its_two_manure_kills_with_their_parts():
    p = pages(2025)
    facts = F.report_facts(p)
    assert facts == {"year": 2025, "published_as_written": "February 18, 2026", "published": "2026-02-18"}
    es = {e["number"]: e for e in F.entries(p, facts["year"])}
    assert len(es) == 10
    b = es["2025079"]
    assert (b["day"], b["water"], b["town"], b["county_as_written"]) == ("2025-08-31", "Basin Run", "Colora", "Cecil Co")
    assert b["fish_count_as_written"] == "Approximately 80 fish (four species)" and b["cause_class"] == "livestock_waste"
    assert b["placing_sentence"] == "#2025079 occurred on August 31st in Basin Run in Colora (Cecil Co)."
    assert "Frist Road bridge" in b["account"] and "#2025015" not in b["account"]
    q = es["2025015"]
    assert (q["day"], q["water"], q["town"]) == ("2025-04-08", "private pond", "Whispering Pines")
    assert es["2025016"]["cause_class"] == "other_cause"       # a sewage overflow
    assert es["2025076"]["cause_class"] == "other_cause"       # the largest kill, low dissolved oxygen


def test_the_older_numbers_and_the_two_section_entries_are_read():
    es = {e["number"]: e for e in F.entries(pages(2018), 2018)}
    k = es["218078"]
    assert k["number_as_written"] == "#218078" and k["day"] == "2018-10-09" and k["year_basis"] == "the report's year"
    assert k["water"] == "Cattail Branch, a tributary of the Monocacy River" and k["town"] == "Emmetsburg"
    assert k["county_as_written"] == "Frederick County" and k["cause_class"] == "livestock_waste"
    assert sum(e["cause_class"] == "livestock_waste" for e in es.values()) == 1
    es = {e["number"]: e for e in F.entries(pages(2020), 2020)}
    assert es["220033"]["water"] == "unnamed tributary of Cattail Branch, a tributary of the Monocacy River"
    assert es["220033"]["cause_class"] == "livestock_waste"


def test_a_number_as_written_with_a_digit_missing_takes_the_reports_year():
    es = {e["number"]: e for e in F.entries(pages(2023), 2023)}
    assert es["202316"]["day"] == "2023-05-27" and es["202316"]["water"] == "Roland Run"
    assert es["2023009"]["year_basis"] == "the kill number"
    # "Nutrient, BOD, pesticide, and chlorine samples all yielded unremarkable results": no cause named
    assert es["2023039"]["cause_class"] == "other_cause"
    assert not any(e["cause_class"] in F.KEPT for e in es.values())


@pytest.mark.parametrize("account,cls", [
    ("Approximately 80 fish died due to a manure spill.", "livestock_waste"),
    ("Cow manure was spread onto nearby fields, and a rain event caused it to run off into the private pond.",
     "livestock_waste"),
    ("About 50 fish died after a discharge from a dairy farm.", "livestock_waste"),
    ("Fish died after a hog lagoon failed.", "livestock_waste"),
    ("Poultry litter washed into the creek.", "livestock_waste"),
    ("Fish died after agricultural runoff entered the stream.", "agriculture"),
    ("Approximately 1,000 fish died immediately after an herbicide was introduced to control algae.",
     "fertilizer_or_pesticide"),
    ("Fish died after a fertilizer spill from a farm supply truck.", "fertilizer_or_pesticide"),
    ("Fish died after a wastewater treatment lagoon overflowed.", "other_cause"),
    ("Manure was ruled out as a cause.", "other_cause"),
    ("Samples for manure, pesticide and chlorine were unremarkable.", "other_cause"),
    ("No manure was found in the stream.", "other_cause"),
    ("The fish died in a farm pond of low dissolved oxygen.", "other_cause"),
    ("The fish died of low dissolved oxygen in a pond on a dairy farm.", "other_cause"),
    ("Goat waste washed into the stream and killed the fish.", "livestock_waste"),
    ("Fish died after turkey litter washed into the creek.", "livestock_waste"),
    ("Fish died after runoff from a hog farm entered the creek.", "livestock_waste"),
    ("Manure killed 30 fish.", "livestock_waste"),
    ("Sow waste flowed into the stream and killed the fish.", "livestock_waste"),
    ("Goat litter washed into the creek.", "livestock_waste"),
    ("Fish died due to low oxygen in a pond on a dairy farm.", "other_cause"),
    ("Fish died in a pond downstream from a dairy farm.", "other_cause"),
    ("The pond is owned by a dairy farm; the fish died of low oxygen.", "other_cause"),
])
def test_the_cause_rule_both_ways(account, cls):
    assert F.cause_class(account) == cls


def test_the_index_gives_the_reports_on_the_host_and_their_years():
    links = F.report_links(INDEX)
    assert [x["year"] for x in links] == [2026, 2016, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017]
    assert all(x["url"].startswith(BASE) and x["url"].endswith(".pdf") for x in links)
    assert links[0]["label"] == "July 2026 Potomac River Fish Kill Investigation"
    assert not any("karlo" in x["url"] or "dnr.maryland.gov" in x["url"] for x in links)
    moved = ('<a href="/programs/water/FishandShellfish/Documents/2026FishKillReportFINAL.pdf">2026</a>'
             '<a href="/programs/water/FishandShellfish/Documents/karlofactsheetfinal032017.pdf">Karlodinium '
             'veneficum and fish kills</a><a href="/programs/water/Other/2026FishKillReport.pdf">x</a>')
    assert [x["url"] for x in F.report_links(moved)] == [
        "https://mde.maryland.gov/programs/water/FishandShellfish/Documents/2026FishKillReportFINAL.pdf"]
    other = '<a href="https://mde.maryland.gov.example.org/programs/water/FishandShellfish/Documents/' \
            'Fish_Kill_Reports/2019x.pdf">x</a><a href="/programs/water/FishandShellfish/Documents/Fish_Kill_Reports/' \
            'a.pdf?x=1">y</a><a href="http://mde.maryland.gov/programs/water/FishandShellfish/Documents/' \
            'Fish_Kill_Reports/2019.pdf">z</a>'
    assert F.report_links(other) == []


def test_a_file_that_is_no_pdf_or_too_long_is_refused(monkeypatch):
    with pytest.raises(ValueError, match="not a PDF"):
        F.pdf_pages(b"<html>error</html>")
    with pytest.raises(ValueError, match="cannot be read"):
        F.pdf_pages(b"%PDF-1.7 broken")
    monkeypatch.setattr(F, "MAX_PAGES", 3)
    with pytest.raises(ValueError, match="more than 3 pages"):
        F.pdf_pages(PDFS[2025])


def test_the_run_limit_is_twenty_five_minutes():
    assert F.RUN_LIMIT_S == 25 * 60


# ---------------------------------------------------------------- the records

def test_four_kills_are_kept_and_the_rest_counted(first):
    recs, d = first
    assert sorted(recs) == ["2025015", "2025079", "218078", "220033"]
    m = d["meta"]
    assert m["by_year"] == {"2018": 1, "2020": 1, "2025": 2}
    assert m["left_out"] == {"a fish kill with fertilizer or a pesticide named as the cause": 0,
                             "a fish kill with another cause or no cause named": 36}
    assert d["ok"] is True and m["index"]["reports_linked"] == 11


def test_a_record_is_mdes_investigation_of_a_kill_in_the_water_it_names(first):
    recs, _ = first
    r = recs["2025079"]
    assert r["event_id"] == "md-mde-fish-kills-farm:2025079" and r["event_type"] == "farm_release"
    assert r["started_at"] == "2025-08-31T00:00:00-04:00" and r["time_precision"] == "day"
    assert r["reported_at"] is None and r["ended_at"] is None and r["published_at"] is None
    assert r["raw"]["started_basis"] == "fish kill observed"
    assert r["raw"]["report_published"] == "2026-02-18" and r["raw"]["report_published_as_written"] == "February 18, 2026"
    assert r["waterbody_text"] == "Basin Run" and r["lat"] is None and r["lon"] is None
    f = r["farm"]
    assert f["record_kind"] == "agency_record" and f["water_reached"] == "yes" and f["fish_kill"] is True
    assert f["water_reached_words"] == "#2025079 occurred on August 31st in Basin Run in Colora (Cecil Co)."
    assert f["material_as_written"] == "manure" and f["animal"] == "cattle"
    assert f["cause_as_written"].startswith("Approximately 80 fish (four species) died due to a manure spill.")
    assert r["raw"]["fish_count_as_written"] == "Approximately 80 fish (four species)"
    assert r["raw"]["county"] == "Cecil County" and r["raw"]["county_as_written"] == "Cecil Co"
    assert r["raw"]["reached_water"] is True and r["source_url"] == BASE + FILES[2025]
    p = recs["2025015"]
    assert p["waterbody_text"] == "private pond" and p["farm"]["material_as_written"] == "Cow manure"
    assert recs["218078"]["raw"]["county"] == "Frederick County"


def test_a_second_run_neither_duplicates_nor_loses(tmp_path):
    _, a = saved_run(tmp_path)
    rc, b = saved_run(tmp_path, at="2026-12-24T15:30:00Z")
    assert rc == 0 and [r["event_id"] for r in a["records"]] == [r["event_id"] for r in b["records"]]


# ---------------------------------------------------------------- failed and changed reads keep the saved records

def test_a_report_the_index_no_longer_links_keeps_its_records(tmp_path):
    saved_run(tmp_path)
    cut = INDEX.replace('2018_FK_ANNUAL_REPORT_FINAL.pdf', '2018_moved.txt')
    rc, d = saved_run(tmp_path, at="2026-12-24T15:30:00Z", years=[2020, 2023, 2025], index=cut)
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert recs["218078"]["raw"]["no_longer_listed_since"] == "2026-12-24"
    assert "no_longer_listed_since" not in recs["2025079"]["raw"]


def test_an_index_with_no_report_or_far_fewer_is_refused(tmp_path):
    saved_run(tmp_path)
    rc, d = saved_run(tmp_path, at="2026-12-24T15:30:00Z", index="<html><body>moved</body></html>")
    assert d["ok"] is False and "links no report" in d["error"] and len(d["records"]) == 4
    few = "\n".join(x for x in INDEX.splitlines() if "2025Fish" in x or "2024Fish" in x)
    rc, d = saved_run(tmp_path, at="2026-12-25T15:30:00Z", index=few)
    assert d["ok"] is False and "links 2 reports where the last read linked 11" in d["error"]
    assert len(d["records"]) == 4


def test_a_re_read_with_far_fewer_entries_is_refused_and_one_fewer_is_taken(tmp_path):
    saved_run(tmp_path)
    p = pages(2025)
    short = [p[0], p[1].split("The second largest kill")[0]]
    rc, d = saved_run(tmp_path, at="2026-12-24T15:30:00Z", years=[2025], pdfs={2025: make_pdf(short)})
    assert d["ok"] is False and "kill entries where its last read held 10" in d["error"]
    assert {"2025079", "2025015"} <= {r["source_record_id"] for r in d["records"]}
    one_fewer = [x.replace("#2025049 occurred", "it occurred") for x in p]
    rc, d = saved_run(tmp_path, at="2026-12-25T15:30:00Z", years=[2025], pdfs={2025: make_pdf(one_fewer)})
    assert d["ok"] is True and len(d["records"]) == 4


def test_a_kill_its_report_drops_or_no_longer_attributes_to_manure_keeps_its_record(tmp_path):
    saved_run(tmp_path)
    p = pages(2025)
    gone = [x.replace("#2025015 occurred", "A kill occurred") for x in p]
    rc, d = saved_run(tmp_path, at="2026-12-24T15:30:00Z", years=[2025], pdfs={2025: make_pdf(gone)})
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert recs["2025015"]["raw"]["no_longer_listed_since"] == "2026-12-24"
    other = [x.replace("died due to a manure spill", "died due to a chlorine spill")
             .replace("the pollution was a dairy farm", "the pollution was a pool") for x in p]
    rc, d = saved_run(tmp_path, at="2026-12-25T15:30:00Z", years=[2025], pdfs={2025: make_pdf(other)})
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert recs["2025079"]["raw"]["cause_not_read_since"] == "2026-12-25"
    assert "manure" in recs["2025079"]["farm"]["material_as_written"] and d["meta"]["cause_not_read"] == ["#2025079"]
    assert "no_longer_listed_since" not in recs["2025015"]["raw"]


def _hyphenated(p):
    return [x.replace("died due to a manure spill.", "died due to a ma-\nnure spill.")
            .replace("the pollution was a dairy farm", "the pollution was a dai-\nry farm")
            .replace("because of a manure spill.", "because of a ma-\nnure spill.") for x in p]


def test_a_word_broken_at_a_line_end_is_read_whole(tmp_path):
    p = _hyphenated(pages(2025))
    assert "ma-\nnure" in "".join(p)
    es = {e["number"]: e for e in F.entries(F.pdf_pages(make_pdf(p)), 2025)}
    assert es["2025079"]["cause_class"] == es["2025015"]["cause_class"] == "livestock_waste"
    assert "manure spill" in es["2025079"]["account"] and "\u00ad" not in es["2025079"]["account"]
    saved_run(tmp_path)
    rc, d = saved_run(tmp_path, at="2026-12-24T15:30:00Z", years=[2025], pdfs={2025: make_pdf(p)})
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert d["ok"] is True and "cause_not_read_since" not in recs["2025079"]["raw"]
    assert recs["2025079"]["farm"]["cause_as_written"].startswith("Approximately 80 fish (four species) died due to a "
                                                                  "manure spill.")


def test_a_re_read_that_lays_out_the_date_and_place_anew_keeps_the_saved_fields(tmp_path):
    saved_run(tmp_path)
    p = [x.replace("occurred on August 31st in Basin Run in Colora (Cecil Co).",
                   "occurred on the last day of August at Basin Run near Colora.") for x in pages(2025)]
    rc, d = saved_run(tmp_path, at="2026-12-24T15:30:00Z", years=[2025], pdfs={2025: make_pdf(p)})
    r = {r["source_record_id"]: r for r in d["records"]}["2025079"]
    assert r["started_at"] == "2025-08-31T00:00:00-04:00" and r["waterbody_text"] == "Basin Run"
    assert r["raw"]["county"] == "Cecil County"
    assert r["raw"]["cells_from_an_earlier_read"]["day"] == "2026-12-23"


def test_a_report_whose_kill_numbers_the_reader_cannot_read_is_refused(tmp_path):
    p = [x.replace("#2025079 occurred on August 31st in", "#2025079: August 31,") for x in pages(2025)]
    with pytest.raises(ValueError, match="does not read"):
        F.fold_report({}, {"url": BASE + FILES[2025]}, F.pdf_pages(make_pdf(p)), {}, AT)
    q = [x.replace(" occurred", " was found") for x in pages(2023)]
    with pytest.raises(ValueError, match="holds no kill entry"):
        F.fold_report({}, {"url": BASE + FILES[2023]}, F.pdf_pages(make_pdf(q)), {}, AT)
    rc, d = saved_run(tmp_path, years=[2025], pdfs={2025: make_pdf(p)})
    st = json.loads((tmp_path / "state.json").read_text())
    assert d["ok"] is False and "stats" not in st["documents"][BASE + FILES[2025]]


def test_a_number_written_again_in_a_form_the_reader_does_not_read_is_refused():
    text = ("2025 Fish Kill Summary\nFebruary 18, 2026\n", "Pollution-Caused Events\n#2025001 occurred May 1 in Mud "
            "Creek in Elkton (Cecil Co). About 9 fish died of low oxygen.\n#2025002 occurred May 2 in Bear Creek in "
            "Elkton (Cecil Co). About 8 fish died of low oxygen.\n#2025001: manure spilled into Mud Creek.\n")
    p = F.pdf_pages(make_pdf(list(text)))
    es = F.entries(p, 2025)
    assert [e["number"] for e in es] == ["2025001", "2025002"]
    with pytest.raises(ValueError, match="does not read"):
        F.fold_report({}, {"url": BASE + "x.pdf"}, p, {}, AT)


def test_a_word_of_the_entry_broken_at_a_line_end_is_read():
    p = F.pdf_pages(make_pdf(["2025 Fish Kill Summary\nFebruary 18, 2026", "#2025001 oc-\ncurred May 1 in Mud Creek "
                                                                       "in Elkton (Cecil Co). Fish died due to ma-\nnure."]))
    es = F.entries(p, 2025)
    assert es[0]["number"] == "2025001" and es[0]["day"] == "2025-05-01" and es[0]["cause_class"] == "livestock_waste"
    F.check_numbers(p, es, 2025)


def test_a_saved_day_keeps_its_year_basis(tmp_path):
    first = ("2025 Fish Kill Summary\nFebruary 18, 2026\n", "#2025001 occurred on December 31, 2024 in Mud Creek in "
             "Elkton (Cecil Co). Approximately 30 fish died due to a manure spill.\n")
    later = ("2025 Fish Kill Summary\nFebruary 18, 2026\n", "#2025001 occurred at the year's end in Mud Creek in "
             "Elkton (Cecil Co). Approximately 30 fish died due to a manure spill.\n")
    state, link = {}, {"url": BASE + "x.pdf"}
    F.fold_report(state, link, F.pdf_pages(make_pdf(list(first))), {}, AT)
    F.fold_report(state, link, F.pdf_pages(make_pdf(list(later))), {}, "2026-12-24T15:30:00Z")
    e = state["kills"]["2025001"]["entry"]
    assert (e["day"], e["year_basis"], e["date_as_written"]) == ("2024-12-31", "the date as written",
                                                                  "on December 31, 2024")
    r = F.make_record("2025001", state["kills"]["2025001"], AT)
    assert r["started_at"] == "2024-12-31T00:00:00-05:00" and r["raw"]["year_basis"] == "the date as written"
    assert r["raw"]["cells_from_an_earlier_read"]["year_basis"] == "2026-12-23"


def test_a_year_written_with_the_date_decides():
    e = F.parse_entry("2025001", "#2025001 occurred on December 31, 2024 in Mud Creek in Elkton (Cecil Co). "
                                 "Approximately 30 fish died due to a manure spill.", 2025)
    assert e["day"] == "2024-12-31" and e["year_basis"] == "the date as written" and e["water"] == "Mud Creek"
    e = F.parse_entry("216065", "(#216065) began December 18th in three contiguous tributaries in the upper Gunpowder "
                                "River (Baltimore and Harford Counties).", 2016)
    assert e["day"] == "2016-12-18"


def test_the_exclusions_of_2016_2017_and_2022_are_read_from_their_reports():
    got = {}
    for y in (2016, 2017, 2022):
        for e in F.entries(pages(y), y):
            got[e["number"]] = e["cause_class"]
    assert {n for n, c in got.items() if c == "fertilizer_or_pesticide"} == {"216058", "217030", "222015", "222031"}
    assert not any(c in F.KEPT for c in got.values())
    assert got["216065"] == "other_cause" and got["217035"] == "other_cause"      # entries that "began"
    # #222031 is written twice (the largest kills and the pollution-caused kills): one kill, the cause its accounts name
    s = F.fold_report({}, {"url": BASE + "2022.pdf"}, pages(2022), {}, AT)
    assert s["fertilizer_or_pesticide"] == ["#222015", "#222031"] and s["entries"] == 9


# ---------------------------------------------------------------- the network

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """mde.maryland.gov's answers: the index and the reports of FILES (the other links answer a small PDF with no
    entry), each with an ETag and a Last-Modified, a 304 when both are sent back unchanged."""

    def __init__(self, monkeypatch, fail=None, body=None):
        self.seen, self.fail, self.body = [], fail or {}, body or {}
        self.lm = {}

        def get(url, *, headers=None, **kw):
            assert kw.get("stream") is True and kw.get("allow_redirects") is False and kw.get("request_budget")
            name = url.rsplit("/", 1)[-1]
            cond = bool((headers or {}).get("If-None-Match"))
            self.seen.append((name, cond))
            if name in self.fail:
                return self.fail[name]
            if url == F.INDEX_URL:
                return Resp(INDEX.encode())
            year = next((y for y, f in FILES.items() if f == name), None)
            body = self.body.get(name) or (PDFS[year] if year else SMALL)
            lm = self.lm.get(name, "Fri, 27 Mar 2026 21:11:05 GMT")
            tag = f'"{name}-{len(body)}-{lm}"'
            if cond and headers.get("If-None-Match") == tag:
                return Resp(b"", status=304)
            return Resp(body, headers={"Content-Length": str(len(body)), "ETag": tag, "Last-Modified": lm})
        monkeypatch.setattr(F, "http_get", get)


def live(tmp_path, at=AT, clock=None):
    out = tmp_path / "out.json"
    kw = {"clock": clock} if clock else {}
    rc = F.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out)], **kw)
    return rc, json.loads(out.read_text())


def test_a_first_run_reads_every_report_and_a_day_later_each_answers_unchanged(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    rc, d = live(tmp_path)
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 4 and d["meta"]["requests"] == 12
    assert h.seen[0] == ("mdfishkills.aspx", False) and all(not c for _, c in h.seen)
    rc, d = live(tmp_path, "2026-12-23T20:00:00Z")            # within CHECK_H: no request
    assert len(h.seen) == 12 and d["meta"]["requests"] == 0 and len(d["records"]) == 4
    rc, d = live(tmp_path, "2026-12-24T12:00:00Z")            # due: the index, then 304 for each report
    assert [c for _, c in h.seen[13:]] == [True] * 11 and d["meta"]["run"]["unchanged"] and not d["meta"]["run"]["read"]
    h.lm[FILES[2025]] = "Mon, 04 Jan 2027 10:00:00 GMT"       # a changed report is read again
    rc, d = live(tmp_path, "2026-12-25T12:00:00Z")
    assert d["meta"]["run"]["read"] == [FILES[2025]] and d["ok"] is True


def test_a_report_that_fails_keeps_the_saved_records_and_the_run_reads_the_others(tmp_path, monkeypatch):
    Host(monkeypatch)
    live(tmp_path)
    h = Host(monkeypatch, fail={FILES[2025]: Resp(b"", status=503)})
    h.lm = {FILES[2018]: "Mon, 04 Jan 2027 10:00:00 GMT"}
    rc, d = live(tmp_path, "2026-12-24T12:00:00Z")
    assert d["ok"] is False and "2025FishKillReportFINAL.pdf" in d["error"] and len(d["records"]) == 4
    assert d["meta"]["run"]["read"] == [FILES[2018]] and FILES[2025] in d["meta"]["run"]["failed"]


@pytest.mark.parametrize("bad,why", [
    (Resp(b"<html>sign in</html>", headers={"Content-Type": "text/html"}), "not a PDF"),
    (Resp(b"", status=302, redirect=True), "redirect"),
    (Resp(b"%PDF-1.7 abc", headers={"Content-Length": "999"}), "ended after"),
])
def test_an_answer_that_is_no_whole_pdf_is_a_failed_report(tmp_path, monkeypatch, bad, why):
    Host(monkeypatch, fail={FILES[2025]: bad})
    rc, d = live(tmp_path)
    assert d["ok"] is False and why in d["meta"]["reports"][BASE + FILES[2025]]["last_failure"]["reason"]
    assert sorted(r["source_record_id"] for r in d["records"]) == ["218078", "220033"]


def test_a_report_over_the_size_limit_is_refused_while_it_is_received(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(F, "MAX_BYTES", 1000)
    rc, d = live(tmp_path)
    assert d["ok"] is False and d["records"] == []
    assert "more than 1000 bytes" in d["meta"]["reports"][BASE + FILES[2025]]["last_failure"]["reason"]


def test_the_run_stops_at_its_time_limit_and_the_rest_wait(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    t = [0.0]

    def clock():
        t[0] += 400.0          # each look at the clock is 400 s later: the limit passes after a few reports
        return t[0]
    rc, d = live(tmp_path, clock=clock)
    run = d["meta"]["run"]
    assert run["unread"] and len(run["checked"]) + len(run["unread"]) == 11
    assert d["ok"] is False and "wait for the next run" in d["error"]
    # the next hourly run, within the daily interval, checks the reports left, and only those
    seen = len(h.seen)
    rc, d = live(tmp_path, "2026-12-23T16:30:00Z")
    assert [n for n, _ in h.seen[seen:]] == run["unread"] and FILES[2025] in run["unread"]
    assert d["ok"] is True and len(d["records"]) == 4 and d["meta"]["index"]["note"].startswith("continued")
    assert json.loads((tmp_path / "state.json").read_text())["index"]["unread"] == []


def test_a_stop_signal_saves_what_was_read(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    calls = [0]
    real = F.http_get

    def stop_on_third(url, **kw):
        calls[0] += 1
        if calls[0] == 4:
            raise Stopped("stopped by a signal")
        return real(url, **kw)
    monkeypatch.setattr(F, "http_get", stop_on_third)
    rc, d = live(tmp_path)
    assert rc == 1 and "stopped" in d["error"]
    st = json.loads((tmp_path / "state.json").read_text())
    assert len(st["documents"]) == 2 and h.seen
    # the report being asked when the stop came, and the rest, wait for the next run
    assert st["index"]["unread"][0] == BASE + FILES[2025] and len(st["index"]["unread"]) == 9


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    monkeypatch.setattr(F, "READS_PER_DOCUMENT", 0)
    rc, d = live(tmp_path)
    assert h.seen == [] and d["ok"] is False and "budget" in d["error"]


# ---------------------------------------------------------------- the registry, the step list, the law, the register

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{F.SOURCE_ID}.yaml").read_text()
    assert f'id: "{F.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["MD"]' in y
    assert "Feb. 18, 2026" in y
    assert "md_mde_fish_kills (MDE's yearly fish kill" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["MD"]["read_by_site"][:2] == ["md-mde-afo-violations-farm", F.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "md.json").read_text())["channels"]
    row = [c for c in reg if F.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in row] == ["md-mde-fish-kill-reports"] and row[0]["feed_source_id"] == F.SOURCE_ID
