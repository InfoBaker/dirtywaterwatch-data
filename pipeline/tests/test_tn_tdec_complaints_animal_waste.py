"""TDEC Division of Water Resources complaints filed under "Ag / Animal Waste" (ingest/tn_tdec_complaints_animal_waste.py).

fixtures/tn_tdec_complaints_animal_waste/ holds the host's answers of 2026-12-23: complaints.csv, the CSV of the
report's row search for "Ag / Animal Waste" as served (768 complaints, 2009 to 2026); page-ag.html, the report page with
that row search (the <main> part: "Row text contains 'Ag / Animal Waste'", "1 - 50 of 768"); page-default.html, the page
as it opens (its filter "Received is in the last 3 months", 543 rows); page-cap.html, the page with its filters cleared
("1 - 50 of more than 10,000"); page-window.html and window.csv, the report reset to its default view with the row
search (the last three months: "1 - 2 of 2"); page-window-none.html, the same view with a row search that matched
nothing (the report's message for no rows; its words "Ag / Animal Waste zz", which a test puts back to the concern's).
In the pages the session ids, checksums and nonces are replaced by dummies and the help
desk's telephone number and e-mail address by 555-01xx and @example.org forms; the rest is as served.
Run from pipeline/: python -m pytest tests/test_tn_tdec_complaints_animal_waste.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from ingest import tn_tdec_complaints_animal_waste as T  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "tn_tdec_complaints_animal_waste"
AT = "2026-12-23T16:00:00Z"
D = timedelta(days=1)
FINAL = ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:1000000000001:::CIR:IR_ROWFILTER:"
         "Ag%20%2F%20Animal%20Waste")
FINAL_WINDOW = FINAL.replace(":::CIR:", ":::RIR:")


def page(name: str = "page-ag.html") -> str:
    return (FIX / name).read_text(encoding="utf-8")


def csv_bytes() -> bytes:
    return (FIX / "complaints.csv").read_bytes()


def csv_text() -> str:
    return csv_bytes().decode("utf-8")


def counted(text: str, n: int) -> str:
    """The row search's page with its count changed to n."""
    return text.replace(" of                  768<", f" of {n}<")


def window_none() -> str:
    """The default view with the row search for the concern, no rows (the served page's search words put back)."""
    return page("page-window-none.html").replace("Ag &#x2F; Animal Waste zz&#x27;", "Ag &#x2F; Animal Waste&#x27;")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(T, "http_get", refuse)
    monkeypatch.setattr(T.time, "sleep", lambda s: None)
    # the list's tests: no complaint page is asked (the pages: tests/test_tn_tdec_complaint_pages.py)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 0)


def rows_of(text: str | None = None) -> list[dict]:
    return T.read_csv((text if text is not None else csv_text()).encode("utf-8"), None)


def row(cid: str) -> dict:
    return next(r for r in rows_of() if r["ID"] == cid)


def rec(cid: str, **cells) -> dict:
    r = {**row(cid), **cells}
    saved = {"row": r, "first_seen_at": AT, "listed_at": AT,
             "statuses": [{"status": r["Status"], "first_seen": AT[:10]}]}
    return T.make_record(cid, saved, AT)


# ---------------------------------------------------------------- the page

def test_the_row_search_page_counts_768_with_the_row_search_its_one_filter():
    assert T.page_filters(page()) == [("Row text contains 'Ag / Animal Waste'", True)]
    assert T.read_page(page()) == 768


@pytest.mark.parametrize("name, why", [
    ("page-default.html", "not the row search alone"),          # "Received is in the last 3 months"
    ("page-cap.html", "no row search"),                          # filters cleared: "of more than 10,000"
])
def test_the_page_as_it_opens_and_the_page_cleared_of_filters_are_refused(name, why):
    with pytest.raises(T.ReadError, match=why):
        T.read_page(page(name))


def test_the_page_with_its_default_filter_counts_543_and_is_never_taken():
    assert T.page_count(page("page-default.html")) == 543
    assert T.page_filters(page("page-default.html")) == [("Received is in the last 3 months", True)]


def test_a_count_past_the_reports_cap_or_at_it_is_refused():
    with pytest.raises(T.ReadError, match="its cap"):
        T.page_count(page("page-cap.html"))
    capped = page().replace(" of                  768<", " of more than 10,000<")
    with pytest.raises(T.ReadError, match="its cap"):
        T.read_page(capped)
    with pytest.raises(T.ReadError, match="its cap"):
        T.read_page(counted(page(), 10_000))


def test_a_page_without_its_count_or_with_two_counts_is_refused():
    with pytest.raises(T.ReadError, match="no count"):
        T.read_page(re.sub(r'class="a-IRR-pagination-label"', 'class="x"', page()))
    two = page().replace(" of                  768<", " of 767<", 1)
    with pytest.raises(T.ReadError, match="no count"):
        T.read_page(two)


def test_another_active_filter_beside_the_row_search_is_refused_and_an_unchecked_one_is_not():
    li = re.search(r'<li class="a-IRR-controls-item a-IRR-controls-item--search".*?</li>', page(), re.S).group(0)
    other = (li.replace("19977066545241517747", "19977066545241517748")
             .replace("Row text contains &#x27;Ag &#x2F; Animal Waste&#x27;", "Status = &#x27;NOV&#x27;"))
    with pytest.raises(T.ReadError, match="not the row search alone"):
        T.read_page(page().replace(li, li + other))
    off = other.replace(' checked="checked"', "")
    assert T.read_page(page().replace(li, li + off)) == 768
    unchecked = li.replace(' checked="checked"', "")
    with pytest.raises(T.ReadError, match="not the row search alone"):
        T.read_page(page().replace(li, unchecked))


def test_the_window_page_counts_its_rows_with_the_default_filter_and_the_row_search():
    assert sorted(T.page_filters(page("page-window.html"))) == [("Received is in the last 3 months", True),
                                                                 ("Row text contains 'Ag / Animal Waste'", True)]
    assert T.read_page(page("page-window.html"), "window") == 2
    assert T.read_page(window_none(), "window") == 0


@pytest.mark.parametrize("name, mode, why", [
    ("page-window.html", "whole", "not the row search alone"),        # the window is never the whole history
    ("page-ag.html", "window", "not the row search and the default three months"),
    ("page-default.html", "window", "not the row search and the default three months"),
    ("page-cap.html", "window", "no row search"),
])
def test_a_page_whose_filters_are_another_modes_is_refused(name, mode, why):
    with pytest.raises(T.ReadError, match=why):
        T.read_page(page(name), mode)


def test_the_no_rows_message_counts_zero_only_in_the_reports_data_panel():
    assert T.page_count(window_none()) == 0
    moved = window_none().replace('id="DWR_COMPLAINTS_data_panel"', 'id="OTHER_data_panel"')
    with pytest.raises(T.ReadError, match="no count"):
        T.page_count(moved)


def test_a_filter_list_outside_the_reports_settings_is_never_read():
    ul = re.search(r'<ul role="none" class="a-IRR-controls">.*?</ul>', page(), re.S).group(0)
    emptied = page().replace(ul, '<ul role="none" class="a-IRR-x"></ul>')
    settings = T.element(emptied, "DWR_COMPLAINTS_control_panel")
    sibling = emptied.replace(settings, settings + ul)          # the same list, beside the settings instead of in them
    assert T.page_filters(sibling) == []
    with pytest.raises(T.ReadError, match="no row search"):
        T.read_page(sibling)
    assert T.read_page(emptied.replace(settings, settings.replace('<ul role="none" class="a-IRR-x"></ul>', ul))) == 768


def test_the_settings_and_data_panels_are_read_whole_or_not_at_all():
    assert T.element(page(), "DWR_COMPLAINTS_control_panel").endswith("</div>")
    cut = page()[:page().index('id="DWR_COMPLAINTS_control_panel"') + 400]
    assert T.element(cut, "DWR_COMPLAINTS_control_panel") is None and T.page_filters(cut) == []
    assert T.element(page(), "NO_SUCH_PANEL") is None


@pytest.mark.parametrize("change, why", [
    (lambda t: t[:t.index('class="a-IRR-noDataMsg"') + len('class="a-IRR-noDataMsg"')], "cut short"),
    (lambda t: t[:t.index('class="a-IRR-noDataMsg"') + len('class="a-IRR-noDataMsg"')] + "></div></main>", "no count"),
    (lambda t: t.replace("did not match any records", "did not match any rows"), "no count"),
    (lambda t: re.sub(r'<span class="a-IRR-noDataMsg-text">.*?</span></div>', "</div>", t, flags=re.S), "no count"),
])
def test_a_no_rows_page_cut_short_or_with_other_words_is_refused(change, why):
    assert T.read_page(window_none(), "window") == 0
    with pytest.raises(T.ReadError, match=why):
        T.read_page(change(window_none()), "window")


def test_a_row_search_for_other_words_is_refused():
    with pytest.raises(T.ReadError, match="not the row search alone"):
        T.read_page(page().replace("Ag &#x2F; Animal Waste&#x27;</span>", "Fish Kill&#x27;</span>"))


@pytest.mark.parametrize("url, sid", [
    (FINAL, "1000000000001"),
    ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:12345678901234:", "12345678901234"),
])
def test_the_session_comes_from_the_pages_final_address(url, sid):
    assert T.session_of(url) == sid


@pytest.mark.parametrize("url", [
    "https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:::NO:CIR",           # no session
    "https://example.org/dataviewers/f?p=2005:34250:1000000000001:",                   # another host
    "https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34140:1000000000001:",       # another page
    "",
])
def test_a_final_address_without_the_session_is_refused(url):
    with pytest.raises(T.ReadError, match="no session"):
        T.session_of(url)


def test_the_addresses_ask_for_the_row_search_cleared_for_the_whole_history_and_reset_for_the_window():
    assert T.PAGE_URL == T.page_url("whole") == ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:::NO:CIR:"
                                                 "IR_ROWFILTER:Ag%20%2F%20Animal%20Waste")
    assert T.csv_url("whole", "1") == ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:1:CSV::"
                                       "CIR:IR_ROWFILTER:Ag%20%2F%20Animal%20Waste")
    assert T.WINDOW_URL == T.page_url("window") == ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:::NO:"
                                                    "RIR:IR_ROWFILTER:Ag%20%2F%20Animal%20Waste")
    assert T.csv_url("window", "1") == ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34250:1:CSV::"
                                        "RIR:IR_ROWFILTER:Ag%20%2F%20Animal%20Waste")
    assert T.DETAIL_URL.format(cid="142154") == ("https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34251:::NO:"
                                                 "34251:P34251_ROW_ID:142154")


# ---------------------------------------------------------------- the CSV

def test_the_csv_reads_every_row_as_written_and_agrees_with_the_page():
    rows = T.read_csv(csv_bytes(), 768)
    assert len(rows) == 768 and rows[0]["ID"] == "144777" and rows[-1]["Received"].endswith("2009")
    assert {r["Concerning"] for r in rows} == {"Ag / Animal Waste"}
    assert next(r for r in rows if r["ID"] == "13090")["Site"] == \
        "farm across from 990 Gravel Wood Road\n950 Yellow Springs Rd"
    assert sum(1 for r in rows for v in r.values() if v != v.strip()) == 10        # outer spaces as served


@pytest.mark.parametrize("change, why", [
    (lambda t: "<!DOCTYPE html><html><body>Session expired</body></html>", "HTML page"),
    (lambda t: "", "empty"),
    (lambda t: t[:-40], "cut short"),
    (lambda t: t.replace("Permit No,", "Permit Number,", 1), "columns changed"),
    (lambda t: t.replace(",Completed\n", ",Completed,Notes\n", 1), "columns changed"),
    (lambda t: t.replace("ID,Site ID,Site,", "Site ID,ID,Site,", 1), "columns changed"),
    (lambda t: t.replace("144777,,South Tatum", "144777,South Tatum", 1), "10 cells"),
    (lambda t: t.replace("144777,", "A144777,", 1), "numeric ID"),
    (lambda t: t.replace("144745,", "144777,", 1), "ID twice"),
    (lambda t: t.replace(",21-DEC-2026,21-DEC-2026,21-DEC-2026", ",2026-12-21,21-DEC-2026,21-DEC-2026", 1), "form"),
    (lambda t: t.replace(",21-DEC-2026,21-DEC-2026,21-DEC-2026", ",21-DEC-2026,12/21/2026,21-DEC-2026", 1), "form"),
    (lambda t: t.replace(",21-DEC-2026,21-DEC-2026,21-DEC-2026", ",21-DEC-2026,21-DEC-2026,31-FEB-2026", 1), "form"),
])
def test_a_csv_that_is_html_empty_cut_relaid_or_repeats_an_id_is_refused(change, why):
    with pytest.raises(T.ReadError, match=why):
        T.read_csv(change(csv_text()).encode("utf-8"), None)


def test_an_empty_answer_is_no_rows_only_where_the_page_counts_none():
    assert T.read_csv(b"", 0) == []
    with pytest.raises(T.ReadError, match="empty"):
        T.read_csv(b"", 2)
    assert [r["ID"] for r in T.read_csv((FIX / "window.csv").read_bytes(), 2)] == ["144777", "144745"]


def test_a_csv_that_disagrees_with_the_pages_count_is_refused():
    with pytest.raises(T.ReadError, match="767 rows where the page counts 768"):
        T.read_csv(csv_text().replace(csv_text().splitlines(keepends=True)[1], "", 1).encode("utf-8"), 768)


def test_a_stray_windows_byte_is_read_as_windows_1252():
    b = csv_bytes().replace(b"Reith Resort & Trailer Park", b"Reith Resort\xa0& Trailer Park", 1)
    assert T.read_csv(b, 768)[1]["Site"] == "Reith Resort & Trailer Park"


@pytest.mark.parametrize("concern, kept", [
    ("Ag / Animal Waste", True),
    (" Ag / Animal Waste ", True),           # outer spaces aside
    ("ag / animal waste", False),
    ("Ag/Animal Waste", False),
    ("Ag / Animal Waste (Other)", False),
    ("Fish Kill", False),
    ("Dead Animals / Garbage in Creek", False),
    ("", False),
])
def test_the_concern_is_kept_only_where_concerning_is_exactly_it(concern, kept):
    r = {**row("142154"), "Concerning": concern}
    got, other = T.select([r])
    assert (got == [r]) is kept and (other == ({} if kept else {concern: 1}))


# ---------------------------------------------------------------- the records

def test_every_record_is_a_complaint_with_no_water_no_point_no_start_and_no_end():
    rs = [T.make_record(r["ID"], {"row": r, "listed_at": AT}, AT) for r in rows_of()]
    assert len(rs) == 768
    for r in rs:
        assert r["event_type"] == "farm_release" and r["status"] == "unknown"
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
        assert r["waterbody_text"] is None and r["lat"] is None and r["lon"] is None
        assert r["started_at"] is None and r["ended_at"] is None and "reached_water" not in r["raw"]
        assert r["discharger_id"] is None and r["npdes_permit"] is None and r["outfall_id"] is None
        assert r["volume_gal"] is None and r["volume_text"] is None and r["material"] is None


def test_received_is_the_report_day_in_the_countys_zone_and_investigated_and_completed_stay_in_raw():
    r = rec("142154")                               # Bedford County: Central
    assert r["reported_at"] == "2026-06-25T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["raw"]["time_zone"] == "America/Chicago" and r["raw"]["county"] == "Bedford County"
    assert r["raw"]["investigated"] == "2026-06-25" and r["raw"]["completed"] == "2026-07-07"
    assert r["raw"]["completed_as_written"] == "07-JUL-2026" and r["ended_at"] is None and r["started_at"] is None
    k = rec("142421")                               # Knox County, July: Eastern daylight time
    assert k["reported_at"] == "2026-07-13T00:00:00-04:00" and k["raw"]["time_zone"] == "America/New_York"
    w = rec("139663")                               # Grainger County, January: Eastern standard time
    assert w["reported_at"] == "2026-01-12T00:00:00-05:00"
    assert "Eastern time (Grainger County" in w["raw"]["timezone_note"]


def test_a_row_with_no_county_is_read_in_central_time_and_says_so():
    blank = [r for r in rows_of() if not r["County"].strip()]
    assert len(blank) == 1
    r = T.make_record(blank[0]["ID"], {"row": blank[0], "listed_at": AT}, AT)
    assert r["raw"]["time_zone"] == "America/Chicago" and "county not given" in r["raw"]["timezone_note"]
    assert r["raw"]["county"] is None


def test_investigated_before_received_is_kept_as_written_and_moves_no_time():
    early = [r for r in rows_of() if T.day_of(r["Investigated"]) and T.day_of(r["Investigated"]) < T.day_of(r["Received"])]
    assert len(early) == 33
    r = T.make_record(early[0]["ID"], {"row": early[0], "listed_at": AT}, AT)
    assert r["reported_at"].startswith(T.day_of(early[0]["Received"])) and r["started_at"] is None


def test_a_complaint_with_no_received_date_gives_no_report_time_and_says_so():
    r = rec("142154", Received="")
    assert r["reported_at"] is None and r["time_precision"] is None and "no report time" in r["raw"]["received_note"]
    assert r["raw"]["received_as_written"] is None


@pytest.mark.parametrize("text, day", [("25-JUN-2026", "2026-06-25"), ("1-feb-2010", "2010-02-01"),
                                       ("31-FEB-2010", None), ("25-JUNE-2026", None), ("2026-06-25", None), ("", None)])
def test_a_day_is_read_only_in_the_lists_form(text, day):
    assert T.day_of(text) == day


def test_nov_is_tdecs_notice_of_violation_and_never_a_release_that_reached_water():
    r = rec("142488")                               # Williams property, Status NOV
    assert r["farm"]["case_status_as_written"] == "NOV"
    assert r["raw"]["status_meaning"] == "TDEC issued a notice of violation"
    assert r["farm"]["water_reached"] == "not stated" and r["farm"]["record_kind"] == "complaint"
    assert r["waterbody_text"] is None and "reached_water" not in r["raw"]
    other = rec("142154")
    assert other["farm"]["case_status_as_written"] == "Referred to other Agency" and "status_meaning" not in other["raw"]


def test_the_site_county_office_and_permit_are_kept_as_written():
    r = rec("139663")
    assert r["farm"]["facility_as_written"] == "Southeastern Provision, LLC"
    assert r["raw"]["permit_no"] == "TNR058032" and r["raw"]["site_id"] == "34225" and r["raw"]["efo"] == "Knoxville"
    assert r["raw"]["county_as_written"] == "Grainger" and r["raw"]["concerning"] == "Ag / Animal Waste"
    m = rec("13090")
    assert m["raw"]["site"] == "farm across from 990 Gravel Wood Road\n950 Yellow Springs Rd"
    assert m["farm"]["facility_as_written"] == "farm across from 990 Gravel Wood Road 950 Yellow Springs Rd"


def test_the_record_links_the_complaints_own_page_and_names_the_division():
    r = rec("142154")
    assert r["source_url"] == T.DETAIL_URL.format(cid="142154")
    assert r["authority"] == T.AUTHORITY and r["event_id"] == "tn-tdec-complaints-animal-waste:142154"
    assert r["raw"]["scope"] == {"quote": T.HELP_QUOTE, "url": T.REPORT_URL}


@pytest.mark.parametrize("site, animal", [
    ("Kelly Dairy Farm", "cattle"),
    ("South Tatum Creek Road pig complaint", "swine"),
    ("Mack Branch Rd hog complaint", "swine"),
    ("Hickman Poultry Farm", "poultry"),
    ("horse arena in Sale Creek", "horses"),
    ("Tunnel Hill Road cow and horse farm", "mixed"),
    ("Turkey Creek near Holladay, TN", "not stated"),
    ("James Wayne Clayton, stream crossing on UNT to Horse Creek", "not stated"),
    ("Hog Hollow Road", "not stated"),
    ("Turkey Creek Dairy", "cattle"),
    ("Clem Creek Manure", "not stated"),
    ("", "not stated"),
])
def test_the_animal_comes_from_the_sites_name_and_never_from_a_place_named_for_one(site, animal):
    got, basis = T.animal_of_site(site)
    assert got == animal
    assert (basis == f'the site\'s name: "{site}"') if animal != "not stated" else basis is None


def test_the_records_animal_quotes_the_site_as_the_list_gives_it():
    r = rec("142154", Site="Kelly Dairy Farm")
    assert r["farm"]["animal"] == "cattle" and r["farm"]["animal_basis"] == 'the site\'s name: "Kelly Dairy Farm"'


# ---------------------------------------------------------------- runs

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False, url="", clock=None, step=0.0):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect
        self.url, self.clock, self.step = url, clock, step

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            if self.clock is not None:
                self.clock[0] += self.step             # time passing while the answer is received
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """dataviewers.tdec.tn.gov's answers: the page of each mode (its final address with a session) and its CSV; each
    GET kept with its options."""

    def __init__(self, monkeypatch, page_text=None, csv=None, fail=()):
        self.page = page_text if page_text is not None else page()
        self.csv = csv if csv is not None else csv_bytes()
        self.window_page, self.window_csv = page("page-window.html"), (FIX / "window.csv").read_bytes()
        self.fail, self.seen = set(fail), []

        def get(url, *, get=None, source_id=None, request_budget=None, **kw):
            assert source_id == T.SOURCE_ID and kw.get("stream") is True
            assert request_budget is not None and kw["headers"]["User-Agent"].startswith("Mozilla/5.0")
            self.seen.append((url, kw.get("allow_redirects")))
            mode = "window" if ":RIR:" in url else "whole"
            kind = ("csv" if ":CSV::" in url else "page") + ("" if mode == "whole" else "-window")
            if kind in self.fail:
                raise requests.ConnectionError("refused")
            if kind == "page":
                return Resp(self.page.encode(), url=FINAL)
            if kind == "page-window":
                return Resp(self.window_page.encode(), url=FINAL_WINDOW)
            return Resp(self.csv if mode == "whole" else self.window_csv, url=url)
        monkeypatch.setattr(T, "http_get", get)


WHOLE = [(T.PAGE_URL, True), (T.csv_url("whole", "1000000000001"), False)]
WINDOW = [(T.WINDOW_URL, True), (T.csv_url("window", "1000000000001"), False)]


def run(tmp_path, at=AT, *extra):
    out = tmp_path / "out.json"
    rc = T.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir",
                 str(tmp_path / "raw"), *extra])
    return rc, json.loads(out.read_text()) if out.exists() else None


def test_a_first_run_reads_the_whole_history_page_then_csv_in_the_pages_session_a_second_apart(tmp_path,
                                                                                                monkeypatch):
    h, slept = Host(monkeypatch), []
    monkeypatch.setattr(T.time, "sleep", lambda s: slept.append(s))
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 768 and d["meta"]["mode"] == "whole"
    assert h.seen == WHOLE
    assert slept == [T.PAUSE_S] and d["meta"]["requests"] == 2 and d["meta"]["rows_counted"] == 768
    assert d["meta"]["by_year_received"]["2014"] == 49 and d["meta"]["by_year_received"]["2024"] == 21
    assert d["meta"]["complaints"] == 768 and d["meta"]["agency_records"] == 0 and d["meta"]["left_out"] == {}


def test_later_days_read_the_three_month_window_and_a_whole_read_comes_again_after_seven_days(tmp_path,
                                                                                                monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    for day in range(24, 30):                       # Dec. 24 to 29: the window
        h.seen.clear()
        rc, d = run(tmp_path, f"2026-12-{day}T17:00:00Z")
        assert rc == 0 and h.seen == WINDOW and d["meta"]["mode"] == "window" and d["meta"]["rows_counted"] == 2
        assert len(d["records"]) == 768 and d["meta"]["no_longer_listed"] == [] and d["ok"] is True
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-30T17:00:00Z")   # seven days after the first: the whole history again
    assert h.seen == WHOLE and d["meta"]["mode"] == "whole" and len(d["records"]) == 768
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-31T17:00:00Z", "--mode", "whole")
    assert h.seen == WHOLE


def test_a_second_run_within_a_day_asks_nothing_and_one_a_day_later_reads_again(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-24T11:00:00Z")
    assert rc == 0 and h.seen == [] and d["meta"]["requests"] == 2          # the file of the first run, untouched
    rc, d2 = run(tmp_path, "2026-12-24T11:00:00Z", "--force")
    assert h.seen == WINDOW and len(d2["records"]) == 768
    h.seen.clear()
    rc, d3 = run(tmp_path, "2026-12-25T08:00:00Z")
    assert h.seen == WINDOW
    assert [r["event_id"] for r in d3["records"]] == [r["event_id"] for r in d["records"]]   # no duplicate, none lost


def test_a_run_with_no_events_file_reads_even_within_a_day(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    (tmp_path / "out.json").unlink()
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-23T18:00:00Z")
    assert len(h.seen) == 2 and len(d["records"]) == 768


def test_a_window_adds_and_updates_and_never_marks_an_older_complaint_gone(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    new = ("144800,,Example Road hog complaint,Columbia,Maury,,Ag / Animal Waste,Open,22-DEC-2026,,\n")
    h.window_csv = (FIX / "window.csv").read_bytes().replace(b",Referred to other Agency,21-DEC-2026",
                                                             b",Closed,21-DEC-2026", 1) + new.encode()
    h.window_page = re.sub(r" of\s+2<", " of 3<", page("page-window.html"))
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z")
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 769 and d["meta"]["new_complaints"] == 1
    ids = {r["source_record_id"]: r for r in d["records"]}
    assert ids["144800"]["farm"]["animal"] == "swine" and ids["144777"]["farm"]["case_status_as_written"] == "Closed"
    assert d["meta"]["no_longer_listed"] == [] and ids["142154"]["raw"]["last_seen_in_source"] == "2026-12-23"


def test_an_empty_window_asks_for_no_csv_and_changes_nothing(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.window_page = window_none()
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z")
    assert rc == 0 and d["ok"] is True and h.seen == WINDOW[:1] and d["meta"]["rows_counted"] == 0
    assert len(d["records"]) == 768 and d["meta"]["no_longer_listed"] == []


def test_an_empty_whole_read_is_refused(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.page = window_none().replace("Received is in the last 3 months", "x")
    h.page = re.sub(r'<li class="a-IRR-controls-item a-IRR-controls-item--filter".*?</li>', "", h.page, flags=re.S)
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert rc == 1 and d["ok"] is False and "lists no complaint" in d["error"] and len(d["records"]) == 768
    assert h.seen == WHOLE[:1] and d["meta"]["no_longer_listed"] == []


class Clock:
    def __init__(self):
        self.now = [0.0]

    def __call__(self):
        return self.now[0]


def test_the_run_limit_is_25_minutes_and_holds_before_and_during_each_answer(tmp_path, monkeypatch):
    assert T.RUN_WALL_S == 25 * 60
    h, clock = Host(monkeypatch), Clock()
    monkeypatch.setattr(T.time, "monotonic", clock)
    base = T.http_get

    def slow(url, **kw):                             # the CSV takes past the limit while it is received
        r = base(url, **kw)
        if ":CSV::" in url:
            r.clock, r.step = clock.now, T.RUN_WALL_S / 2 + 1
        return r
    monkeypatch.setattr(T, "http_get", slow)
    rc, d = run(tmp_path)
    assert rc == 0 and d is None and h.seen == WHOLE and not (tmp_path / "s.json").exists()
    h.seen.clear()
    clock.now[0] = 0.0

    def late(url, **kw):                             # the page returns after the limit (a transport's slow tiers)
        r = base(url, **kw)
        clock.now[0] = T.RUN_WALL_S + 1
        return r
    monkeypatch.setattr(T, "http_get", late)
    rc, d = run(tmp_path)
    assert rc == 0 and d is None and h.seen == WHOLE[:1]          # the CSV is never asked for


class Ending(Resp):
    """An answer whose last chunk comes in time and whose end, or close, comes after the run's limit."""

    def __init__(self, body, url, clock, at_end=True):
        super().__init__(body, url=url)
        self.now, self.at_end = clock, at_end

    def iter_content(self, n):
        yield from super().iter_content(n)
        if self.at_end:
            self.now[0] = T.RUN_WALL_S + 1

    def close(self):
        if not self.at_end:
            self.now[0] = T.RUN_WALL_S + 1


@pytest.mark.parametrize("at_end", [True, False])
def test_a_csv_whose_end_or_close_comes_after_the_limit_is_never_folded(tmp_path, monkeypatch, at_end):
    h, clock = Host(monkeypatch), Clock()
    monkeypatch.setattr(T.time, "monotonic", clock)
    base = T.http_get

    def get(url, **kw):
        r = base(url, **kw)
        return Ending(r.body, r.url, clock.now, at_end) if ":CSV::" in url else r
    monkeypatch.setattr(T, "http_get", get)
    rc, d = run(tmp_path)
    assert rc == 0 and d is None and h.seen == WHOLE and not (tmp_path / "s.json").exists()


def test_nothing_is_folded_once_the_limit_has_passed_after_the_answers(tmp_path, monkeypatch):
    Host(monkeypatch)
    clock = Clock()
    monkeypatch.setattr(T.time, "monotonic", clock)
    real = T.select

    def late(rows):                                  # parsing ends after the limit
        clock.now[0] = T.RUN_WALL_S + 1
        return real(rows)
    monkeypatch.setattr(T, "select", late)
    rc, d = run(tmp_path)
    assert rc == 0 and d is None and not (tmp_path / "s.json").exists()


def test_a_complaint_gone_from_a_whole_read_keeps_its_record_marked(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    lines = csv_text().splitlines(keepends=True)
    gone = [x for x in lines if x.startswith("142154,")][0]
    h.csv, h.page = csv_text().replace(gone, "").encode(), counted(page(), 767)
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 768 and d["meta"]["no_longer_listed"] == ["142154"]
    r = next(x for x in d["records"] if x["source_record_id"] == "142154")
    assert r["raw"]["no_longer_listed_since"] == "2026-12-24" and r["raw"]["last_seen_in_source"] == "2026-12-23"
    h.csv, h.page = csv_bytes(), page()
    rc, d = run(tmp_path, "2026-12-25T17:00:00Z", "--mode", "whole")
    r = next(x for x in d["records"] if x["source_record_id"] == "142154")
    assert "no_longer_listed_since" not in r["raw"] and d["meta"]["no_longer_listed"] == []


@pytest.mark.parametrize("n, taken", [(700, True), (692, True), (691, False), (100, False)])
def test_a_whole_read_a_few_short_is_taken_and_under_nine_tenths_refused(tmp_path, monkeypatch, n, taken):
    h = Host(monkeypatch)
    run(tmp_path)
    lines = csv_text().splitlines(keepends=True)
    h.csv, h.page = "".join(lines[:n + 1]).encode(), counted(page(), n)
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert len(d["records"]) == 768
    assert (d["ok"] is True) is taken and (rc == 0) is taken
    if taken:
        assert len(d["meta"]["no_longer_listed"]) == 768 - n
    else:
        assert "a short answer" in d["error"] and d["meta"]["no_longer_listed"] == []
        assert json.loads((tmp_path / "s.json").read_text())["last_failure"]["at"] == "2026-12-24T17:00:00Z"


def test_a_whole_read_with_no_complaint_under_the_concern_is_refused(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.csv = csv_text().replace("Ag / Animal Waste", "Agriculture").encode()
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert rc == 1 and d["ok"] is False and "lists no complaint" in d["error"] and len(d["records"]) == 768


def test_rows_of_other_concerns_the_search_brings_are_counted_and_kept_nowhere(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    h.csv = csv_text().replace("Hales Bar Marina & Resort,Chattanooga,Marion,,Ag / Animal Waste",
                               "Hales Bar Marina & Resort,Chattanooga,Marion,,Fish Kill", 1).encode()
    rc, d = run(tmp_path)
    assert len(d["records"]) == 767 and d["meta"]["left_out"] == {"Fish Kill": 1}
    assert "139314" not in {r["source_record_id"] for r in d["records"]}


def test_a_cell_a_later_read_gives_empty_keeps_the_saved_value_and_a_status_change_is_kept(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    t = csv_text().replace("142154,,Clem Creek Manure,Columbia,Bedford,,Ag / Animal Waste,Referred to other Agency,"
                           "25-JUN-2026,25-JUN-2026,07-JUL-2026",
                           "142154,,Clem Creek Manure,Columbia,,,Ag / Animal Waste,Closed,25-JUN-2026,,07-JUL-2026")
    h.csv = t.encode()
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    r = next(x for x in d["records"] if x["source_record_id"] == "142154")
    assert r["raw"]["county"] == "Bedford County" and r["raw"]["investigated_as_written"] == "25-JUN-2026"
    assert r["raw"]["kept_from_an_earlier_read"] == ["County", "Investigated"]
    assert r["farm"]["case_status_as_written"] == "Closed"
    assert r["raw"]["status_history"] == [{"status": "Referred to other Agency", "first_seen": "2026-12-23"},
                                          {"status": "Closed", "first_seen": "2026-12-24"}]
    h.csv = csv_bytes()
    rc, d = run(tmp_path, "2026-12-25T17:00:00Z", "--mode", "whole")
    r = next(x for x in d["records"] if x["source_record_id"] == "142154")
    assert "kept_from_an_earlier_read" not in r["raw"] and r["farm"]["case_status_as_written"] == "Referred to other Agency"


def test_a_received_date_in_another_form_keeps_every_saved_date(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.csv = csv_text().replace("144777,,South Tatum Creek Road pig complaint,Columbia,Hickman,,Ag / Animal Waste,"
                               "Referred to other Agency,21-DEC-2026", "144777,,South Tatum Creek Road pig complaint,"
                               "Columbia,Hickman,,Ag / Animal Waste,Referred to other Agency,2026-12-21").encode()
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert rc == 1 and d["ok"] is False and "form the list does not use" in d["error"]
    r = next(x for x in d["records"] if x["source_record_id"] == "144777")
    assert r["reported_at"] == "2026-12-21T00:00:00-06:00"
    s = json.loads((tmp_path / "s.json").read_text())
    assert s["complaints"]["144777"]["row"]["Received"] == "21-DEC-2026"


@pytest.mark.parametrize("change, why", [
    (lambda h: h.fail.add("page"), "refused"),
    (lambda h: h.fail.add("csv"), "refused"),
    (lambda h: setattr(h, "page", page("page-default.html")), "not the row search alone"),
    (lambda h: setattr(h, "page", page("page-cap.html")), "no row search"),
    (lambda h: setattr(h, "csv", b"<html><body>Your session has expired</body></html>"), "HTML page"),
    (lambda h: setattr(h, "csv", csv_bytes()[:-500]), "cut short"),
    (lambda h: setattr(h, "page", counted(page(), 769)), "768 rows where the page counts 769"),
])
def test_a_failed_whole_read_keeps_the_saved_complaints_and_says_why(tmp_path, monkeypatch, change, why):
    h = Host(monkeypatch)
    run(tmp_path)
    change(h)
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert rc == 1 and d["ok"] is False and why in d["error"] and len(d["records"]) == 768
    assert d["records"][0]["raw"]["last_seen_in_source"] == "2026-12-23"
    s = json.loads((tmp_path / "s.json").read_text())
    assert s["last_read_at"] == AT and why in s["last_failure"]["reason"]


@pytest.mark.parametrize("change, why", [
    (lambda h: h.fail.add("page-window"), "refused"),
    (lambda h: setattr(h, "window_page", page("page-ag.html")), "not the row search and the default three months"),
    (lambda h: setattr(h, "window_csv", b"ID,Site ID\n"), "columns changed"),
])
def test_a_failed_window_read_keeps_the_saved_complaints_and_says_why(tmp_path, monkeypatch, change, why):
    h = Host(monkeypatch)
    run(tmp_path)
    change(h)
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z")
    assert rc == 1 and d["ok"] is False and why in d["error"] and len(d["records"]) == 768
    assert d["meta"]["mode"] == "window"


def test_a_page_that_fails_its_checks_ends_the_read_before_the_csv(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    h.page = page("page-default.html")
    rc, d = run(tmp_path)
    assert rc == 1 and h.seen == WHOLE[:1]


def test_a_saved_state_rewrites_a_lost_events_file_when_a_read_fails(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    (tmp_path / "out.json").unlink()
    h.fail.update({"page", "page-window"})
    rc, d = run(tmp_path, "2026-12-24T17:00:00Z")
    assert rc == 1 and d["ok"] is False and len(d["records"]) == 768


def test_a_first_read_that_fails_writes_no_records_and_fails(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    h.fail.add("page")
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and d["records"] == []


def test_a_bot_check_fails_the_read_with_the_transports_words(tmp_path, monkeypatch):
    from http_fallback import BotCheck

    def get(*a, **k):
        raise BotCheck("bot check at dataviewers.tdec.tn.gov")
    monkeypatch.setattr(T, "http_get", get)
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and "bot check at dataviewers.tdec.tn.gov" in d["error"]


def test_a_read_the_residential_tier_defers_keeps_the_last_file_and_state(tmp_path, monkeypatch):
    from http_fallback import Deferred
    h = Host(monkeypatch)
    run(tmp_path)
    before = ((tmp_path / "out.json").read_text(), (tmp_path / "s.json").read_text())

    def get(*a, **k):
        raise Deferred("not read this run at dataviewers.tdec.tn.gov: read through the residential proxy within 24 hours")
    monkeypatch.setattr(T, "http_get", get)
    rc, _ = run(tmp_path, "2026-12-24T17:00:00Z")
    assert rc == 0 and ((tmp_path / "out.json").read_text(), (tmp_path / "s.json").read_text()) == before
    assert h.seen == WHOLE


@pytest.mark.parametrize("resp, why", [
    (Resp(b"", 302, {"Location": "f?p=2005:1"}, redirect=True), "redirect"),
    (Resp(b"x" * 10, 200, {"Content-Length": "9000000"}), "states more than"),
    (Resp(b"x" * (T.MAX_CSV_BYTES + 1)), "passed"),
    (Resp(b"", 503), "HTTP 503"),
])
def test_a_redirect_an_oversized_answer_or_an_error_status_is_a_failed_read(monkeypatch, resp, why):
    monkeypatch.setattr(T, "http_get", lambda *a, **k: resp)
    from ingest.echo_pacing import Requests
    with pytest.raises((T.ReadError, requests.HTTPError), match=why):
        T.get_answer(T.csv_url("whole", "1"), requests.Session(), Requests(None), T.MAX_CSV_BYTES, False)


def test_a_page_that_is_not_text_is_a_failed_read(tmp_path, monkeypatch):
    seen = []

    def get(url, **kw):
        seen.append(url)
        return Resp(b"\xff\xfe\xfa", url=FINAL)
    monkeypatch.setattr(T, "http_get", get)
    rc, d = run(tmp_path)
    assert d["ok"] is False and "not text" in d["error"] and seen == [T.PAGE_URL]


def test_a_copy_of_the_csv_is_kept_only_when_it_changes(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    assert len(list((tmp_path / "raw").glob("*.csv"))) == 1
    run(tmp_path, "2026-12-24T17:00:00Z", "--mode", "whole")
    assert len(list((tmp_path / "raw").glob("*.csv"))) == 1
    h.csv = csv_text().replace("Referred to other Agency,21-DEC-2026", "Closed,21-DEC-2026", 1).encode()
    monkeypatch.setattr(T, "stamp", lambda: "20261225T170000Z")
    run(tmp_path, "2026-12-25T17:00:00Z", "--mode", "whole")
    assert len(list((tmp_path / "raw").glob("*.csv"))) == 2


def test_offline_files_replay_a_run(tmp_path):
    out = tmp_path / "o.json"
    rc = T.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(out), "--page-file",
                 str(FIX / "page-ag.html"), "--csv-file", str(FIX / "complaints.csv")])
    d = json.loads(out.read_text())
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 768 and d["meta"]["requests"] == 0
    rc = T.main(["--at", "2026-12-24T17:00:00Z", "--state", str(tmp_path / "s.json"), "--out", str(out),
                 "--mode", "window", "--page-file", str(FIX / "page-window.html"), "--csv-file",
                 str(FIX / "window.csv")])
    d = json.loads(out.read_text())
    assert rc == 0 and d["meta"]["mode"] == "window" and d["meta"]["rows_counted"] == 2 and len(d["records"]) == 768


def test_the_2026_complaints_are_the_22_the_list_gives():
    rs = [r for r in rows_of() if r["Received"].endswith("2026")]
    assert len(rs) == 22
    assert sorted({r["Status"] for r in rs}) == ["Issue Resolved", "NOV", "No Jurisdiction", "No Problem Found",
                                                 "Referred to other Agency"]


# ---------------------------------------------------------------- status

def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def test_status_a_complaint_on_a_named_water_colours_nothing_nov_included(monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)
    for cid in ("142154", "142488"):
        r = moved(rec(cid), reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name")
        assert S.event_intervals(r, "MA", NOW) == []
        w = world(tmp_events([r]))
        w["reaches"] = {}
        st, _ = S.build(now=NOW, write=False, state_outlines=_ma(), **w)
        assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"
        assert st["placements"][r["event_id"]]["unconfirmed_complaint"]["label"] == "complaint, not confirmed"


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_step_list_law_register_and_proxy_list_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{T.SOURCE_ID}.yaml").read_text()
    assert f'id: "{T.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["TN"]' in y
    assert "farm waste complaint" in y and "This report summarizes all complaint-related activities and information " \
                                           "collected by the DWR staff." in y
    assert 'A status of \\"NOV\\" means the division issued a notice of violation.' in y
    assert "tn_tdec_complaints_animal_waste (TDEC's DWR Complaints" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["TN"]["read_by_site"] == [T.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "tn.json").read_text())["channels"]
    rows = [c for c in reg if T.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["tn-tdec-dwr-complaints"]
    assert rows[0]["feed_source_id"] == T.SOURCE_ID and "farm waste complaint" in rows[0]["note"]
    hosts = json.loads((root / "data" / "residential-proxy-hosts.json").read_text())["hosts"]
    entry = hosts[T.HOST]
    assert T.SOURCE_ID in entry["sources"] and entry["session"] is True


def test_the_fixtures_carry_no_real_contact_and_no_session_or_token():
    for p in FIX.iterdir():
        t = p.read_text(encoding="utf-8")
        assert all(m.endswith("@example.org") for m in re.findall(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", t)), p.name
        assert all(re.fullmatch(r"\(615\) 555-01\d\d", m) for m in re.findall(r"\(\d{3}\)\s*\d{3}-\d{4}", t)), p.name
        assert not re.search(r"\b\d{3}[-.]\d{3}[-.]\d{4}\b", t), p.name
        assert not re.findall(r"2005(?::|&#x3A;)\d+(?::|&#x3A;)(?!1000000000001)\d{6,}", t), p.name
        assert not re.search(r"cs(?:=|&#x3D;)(?!DUMMY-CHECKSUM)[A-Za-z0-9_-]{8,}", t), p.name
        assert not re.search(r'nonce="(?!DUMMY-NONCE")', t), p.name


def test_the_complaint_reader_runs_after_the_generic_feeds_and_so_after_the_events_report():
    import re as _re
    mk = (Path(__file__).resolve().parents[2] / "Makefile").read_text()
    snaps = _re.search(r"^INGEST_SNAPSHOTS = (.*)$", mk, _re.M).group(1).split("#")[0].split()
    assert snaps[0] == "tn_tdec_complaints_animal_waste"               # first of the snapshots
    body = mk[mk.index("\ningest:"):]
    assert body.index("ingest.generic $$g") < body.index("for m in $(INGEST_SNAPSHOTS)")
    # the module loop leaves the snapshots out, so the reader runs once, after the generic feeds
    assert "$(filter-out $(INGEST_SKIP) $(INGEST_PRE) $(INGEST_SNAPSHOTS),$(INGEST_MODULES))" in body
