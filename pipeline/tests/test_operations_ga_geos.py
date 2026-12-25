"""The reader of GEOS, the Georgia Environmental Protection Division's online permit system: its public list of
applications for coverage under the general permits for concentrated animal feeding operations, on pages built here in
the form GEOS draws them (read 2026-12-25): the form, the Application list, the grid with its headings, 15 rows a page,
the total line and the pager. The rows are invented (fixtures/operations/ga-geos-rows.json, its facility cells as HTML
source): every name and number in them is invented. Expected mappings are written out here, never read from the
reader's own tables.

Run from pipeline/: python -m pytest tests/test_operations_ga_geos.py -q
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, ga_epd_geos_cafo as GEOS, schema

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-25T16:00:00Z"
ROWS = json.loads((FIX / "ga-geos-rows.json").read_text())
PFX = "ctl00$ctl00$SimpleMainContent$MainContent$ucApplicationSubmitList$"
APP = PFX + "ddlApplication"
GRID = "SimpleMainContent_MainContent_ucApplicationSubmitList_GridView1"
VALUE = "2121"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


# ------------------------------------------------------------------ pages in GEOS's form

def grid_row(a: dict, i: int) -> str:
    date = f"Submitted on: {a['submitted']}  " if a["submitted"] else "Submitted on:   "
    status, application = a["status"], a.get("application", "General Permits for CAFOs")
    return f'''<tr class="{'grdRowAlt' if i % 2 else 'grdRow'}">
        <td align="center"><input type="image" name="{PFX}GridView1$ctl0{i}$btnEditRecord"
            title="View Submitted Application" src="x.gif" /></td><td style="white-space:nowrap;">
            {a["facility"]}
        </td><td align="left">
            <div style="padding: 5px 0;">
                <span style="color: #900; font-weight: bold">{a["submittal"]}</span> - {application}
            </div>
            <div style=" padding-bottom:5px;">
            App Type: <span style="color:#000080; font-weight:bold"><span
                id="{GRID}_lblAppType_{i}">{a["app_type"]}</span></span>
            </div>
        </td><td align="left">
            <img src="pin.gif" alt="pin" />
            Wastewater<br />
            <img src="pin.gif" alt="pin" />
            {date}
        </td><td style="white-space:nowrap;">
           <div style=" padding-bottom:5px;">
            {status}
           </div>
        </td><td style="width:300px;">
            <span id="{GRID}_lblMetadata_{i}"></span>
        </td>
    </tr>'''


def pager(page: int, pages: int) -> str:
    cells = "".join(f"<td><span>{k}</span></td>" if k == page else
                    f"<td><a href=\"javascript:__doPostBack(&#39;{PFX}GridView1&#39;,&#39;Page${k}&#39;)\">{k}</a></td>"
                    for k in range(1, pages + 1))
    return f'<tr class="grdPager"><td colspan="6"><table><tr>{cells}</tr></table></td></tr>'


HEAD = ('<tr class="grdHead"><th scope="col">&nbsp;</th><th scope="col"><a href="#">Facility</a></th><th scope="col">'
        '<a href="#">App Info.</a></th><th scope="col"><a href="#">Type</a></th><th scope="col">Review Status</th>'
        '<th scope="col">Metadata</th></tr>')


def page_html(rows=None, page=None, *, viewstate="VS0", chosen=None, head=HEAD, total=None, shown=None,
              current=None, form=True, options=None) -> bytes:
    """The page; with rows, the search's answer for the page given (rows sliced 15 a page), else the blank form."""
    opts = options if options is not None else [("", "(All)"), ("9901", "Example Other Application"),
                                                (VALUE, "General Permits for CAFOs")]
    sel = "".join(f'<option{" selected=\"selected\"" if v == chosen else ""} value="{v}">{t}</option>' for v, t in opts)
    grid = ""
    if rows is not None and not rows:
        grid = "<div>No items found</div>"
    elif rows is not None:
        n = len(rows) if total is None else total
        pages = math.ceil(len(rows) / 15)
        part = rows[15 * (page - 1):15 * page]
        a, b = 15 * (page - 1) + 1, 15 * (page - 1) + len(part)
        line = (f'<div style="font-size:8pt"><span style="font-weight:bold">{a} - {b}</span> of <span '
                f'style="font-weight:bold">{n if shown is None else shown}</span> displayed, total <span '
                f'style="font-weight:bold">{n}</span> item(s)</div>')
        body = "".join(grid_row(r, i) for i, r in enumerate(part))
        grid = (f'{line}<div><table class="grdTbl" cellspacing="0" id="{GRID}">{head}{body}'
                f'{pager(current or page, pages) if pages > 1 else ""}</table></div>')
    inner = f'''
        <input type="hidden" name="__EVENTTARGET" id="__EVENTTARGET" value="" />
        <input type="hidden" name="__EVENTARGUMENT" id="__EVENTARGUMENT" value="" />
        <input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="{viewstate}" />
        <input type="text" name="{PFX}txtPermitNumber" value="" />
        <input type="checkbox" name="{PFX}chkPermitIssedOnly" />
        <input type="submit" name="{PFX}btnSearch" value="Search" />
        <select name="{APP}">{sel}</select>
        <select name="{PFX}ddlSiteCounty"><option value=""></option><option value="1">Example</option></select>
        {grid}'''
    doc = (f'<!DOCTYPE html><html><head><title>GEOS - Public</title><script>var t = "<table id=\\"{GRID}\\">";'
           f'</script></head><body>' + (f'<form method="post" action="./PublicApplicationList.aspx" id="form1">'
                                        f'{inner}</form>' if form else inner) + '</body></html>')
    return doc.encode("utf-8")


def response(url: str, body: bytes, status: int = 200, headers=None) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": "text/html; charset=utf-8", **(headers or {})})
    return r


class Geos:
    """GEOS's host, as a session: get answers the blank form, post the search and each page asked. answers: a map of a
    request's label ("GET", "search", "Page$2") to a list of answers to give first (an exception, a response or a
    function of the form), then the page."""

    def __init__(self, rows=None, answers=None, **page_kw):
        self.rows = copy.deepcopy(ROWS if rows is None else rows)
        self.answers = {k: list(v) for k, v in (answers or {}).items()}
        self.page_kw = page_kw
        self.calls = []

    def _given(self, label, url, data):
        queue = self.answers.get(label)
        if queue:
            x = queue.pop(0)
            if isinstance(x, BaseException):
                raise x
            return x(data) if callable(x) else x
        return None

    def get(self, url, **kw):
        self.calls.append(("GET", url, None, kw))
        given = self._given("GET", url, None)
        return given if given is not None else response(url, page_html(options=self.page_kw.get("options")))

    def post(self, url, data=None, **kw):
        data = dict(data or {})
        label = "search" if data.get(PFX + "btnSearch") == "Search" else data.get("__EVENTARGUMENT")
        self.calls.append(("POST", url, data, kw))
        given = self._given(label, url, data)
        if given is not None:
            return given
        page = 1 if label == "search" else int(label.split("$")[1])
        return response(url, page_html(self.rows, page, viewstate=f"VS{page}", chosen=data.get(APP),
                                       **self.page_kw))


def ctx_of(web, at=AT, meter=None) -> base.Context:
    return base.Context(source_id=GEOS.SOURCE_ID, read_at=at, meter=meter or base.Meter(), get=web.get,
                        sleep=lambda s: None)


def run(web, state: Path, at=AT) -> dict:
    return base.run_source(GEOS, ctx_of(web, at), state)


def read(web, **kw) -> base.ReadResult:
    return GEOS.read(ctx_of(web, **kw), {})


def records(web=None) -> dict:
    """The read's records by facility name (one record a facility)."""
    res = read(web or Geos())
    got = {r["name_as_written"]: r for r in base.check_records(res.records)}
    assert len(got) == len(res.records)
    return got


def key(folded: str) -> str:
    """The key of a facility name folded by hand: "f" and 16 hexadecimal digits of its SHA-256."""
    return "f" + hashlib.sha256(folded.encode("utf-8")).hexdigest()[:16]


def big(n: int) -> list[dict]:
    return [{"facility": f"EXAMPLE FARM {k}", "submittal": str(980000 + k), "app_type": "CAFO - Terminate",
             "submitted": "01/02/2024", "status": "Technical Review"} for k in range(n)]


def app(facility: str, submittal: str, app_type: str, submitted: str, status: str) -> dict:
    return {"facility": facility, "submittal": submittal, "app_type": app_type, "submitted": submitted,
            "status": status}


RENEW = "Concentrated Animal Feeding Operation (CAFO) - Renew"
MODIFY = "Concentrated Animal Feeding Operation (CAFO) - Modify"
TERMINATE = "CAFO - Terminate"
KEY_BASIS = "facility name, case, spacing and punctuation folded"


# ------------------------------------------------------------------ the rows as written

def test_every_facility_is_one_record_read_as_written():
    got = records()
    # 17 applications, 16 facilities: SAMPLE HOLSTEINS is named in two
    assert len(got) == 16 and sorted(got) == sorted({a["facility"].replace("&amp;", "&") for a in ROWS})
    r = got["EXAMPLE CREEK DAIRY, LLC"]
    assert r["source_key"] == key("examplecreekdairyllc") and r["key_basis"] == KEY_BASIS
    assert r["operation_id"] == "ga-epd-geos-cafo:" + key("examplecreekdairyllc") and r["state"] == "GA"
    assert r["type_as_written"] == "Concentrated Animal Feeding Operation (CAFO) - New"
    assert r["status_as_written"] == "Admin Review Start"
    assert r["dates_as_written"] == {"Submitted on (Submittal No. 990117)": "2026-12-21"}
    assert r["link_ids"] == {"geos_submittal": "990117"}
    assert got["EXAMPLE PINES DAIRY FARM INC."]["type_as_written"] == "CAFO - Terminate"
    assert "SAMPLE & EXAMPLE DAIRY" in got                                      # the page's entity, as shown
    assert "EXAMPLE STATION- SAMPLE RESEARCH CENTER" in got
    oaks = got["SAMPLE OAKS DAIRY"]                                              # "Submitted on:" with no date
    assert oaks["dates_as_written"] == {} and oaks["link_ids"] == {"geos_submittal": "990102"}
    h = got["SAMPLE HOLSTEINS"]
    assert h["source_key"] == key("sampleholsteins")
    assert h["link_ids"] == {"geos_submittal": ["990110", "990108"]}
    assert list(h["dates_as_written"].items()) == [("Submitted on (Submittal No. 990110)", "2025-07-15"),
                                                   ("Submitted on (Submittal No. 990108)", "2024-06-21")]
    assert (h["type_as_written"], h["status_as_written"]) == (MODIFY, "Engineering Review")


def test_a_record_is_a_facility_with_no_place_permit_or_status_in_force():
    for r in records().values():
        schema.check_operation(r)
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
        assert r["address_as_written"] is r["town_as_written"] is r["county_as_written"] is None
        assert r["permits"] == [] and set(r["link_ids"]) == {"geos_submittal"} and r["record_url"] is None
        assert r["animals_as_written"] == [] and r["source_updated"] is None and r["read_at"] == AT
        # a review status is the application's: never in force or not in force, "Permit Issued" included
        assert r["norm"] == {"family": "not_stated", "status": "not_stated", "class_as_listed": None}
    assert records()["SAMPLE FLATS DAIRY, LLC"]["status_as_written"] == "Permit Issued"


def test_the_notes_count_what_the_rows_lack():
    res = read(Geos())
    assert (res.stated_count, res.rows_read, len(res.records)) == (17, 17, 16)
    assert res.notes == {"applications with no submitted date": 1, "operations without a point": 16,
                         "applications folded into another application's facility record": 1,
                         "facilities named in more than one application": 1}
    assert res.dropped == {}
    rows = copy.deepcopy(ROWS)
    rows[0]["status"] = ""
    res = read(Geos(rows))
    assert res.notes["applications with no review status"] == 1
    assert {r["name_as_written"]: r for r in res.records}["EXAMPLE CREEK DAIRY, LLC"]["status_as_written"] is None


def test_contact_text_in_a_cell_is_blanked_and_counted_and_its_application_names_no_facility():
    rows = copy.deepcopy(ROWS)
    rows[1]["facility"] = "SAMPLE RIDGE FARMS 404-555-0100"
    res = read(Geos(rows))
    got = base.check_records(res.records)
    assert res.notes[base.CONTACT_NOTE] == 1 and res.dropped == {"applications that name no facility": 1}
    assert len(got) == 15 and all(r["name_as_written"] and "990116" not in json.dumps(r) for r in got)
    # blanked before the fold: the text is in no key
    assert key("sampleridgefarms4045550100") not in {r["source_key"] for r in got}
    rows[1]["facility"] = ""                                    # a blank Facility cell: no facility either
    res = read(Geos(rows))
    assert res.dropped == {"applications that name no facility": 1} and len(res.records) == 15


# ------------------------------------------------------------------ one record per facility

def three_applications() -> list[dict]:
    return [app("EXAMPLE MILL DAIRY", "990201", RENEW, "03/01/2023", "Permit Issued"),
            app("EXAMPLE MILL DAIRY", "990202", MODIFY, "05/02/2024", "Technical Review"),
            app("EXAMPLE MILL DAIRY", "990203", TERMINATE, "11/20/2025", "Engineering Review"),
            app("SAMPLE KNOLL FARM", "990204", RENEW, "06/06/2024", "Technical Review")]


def test_a_facility_named_in_three_applications_is_one_record_read_from_the_latest():
    got = records(Geos(three_applications()))
    assert sorted(got) == ["EXAMPLE MILL DAIRY", "SAMPLE KNOLL FARM"]
    r = got["EXAMPLE MILL DAIRY"]
    assert r["source_key"] == key("examplemilldairy") and r["key_basis"] == KEY_BASIS
    assert (r["type_as_written"], r["status_as_written"]) == (TERMINATE, "Engineering Review")
    assert r["link_ids"] == {"geos_submittal": ["990203", "990202", "990201"]}
    assert list(r["dates_as_written"].items()) == [("Submitted on (Submittal No. 990203)", "2025-11-20"),
                                                   ("Submitted on (Submittal No. 990202)", "2024-05-02"),
                                                   ("Submitted on (Submittal No. 990201)", "2023-03-01")]
    # the rows in the reverse order give the same record
    assert records(Geos(list(reversed(three_applications())))) == got
    res = read(Geos(three_applications()))
    assert res.notes["applications folded into another application's facility record"] == 2
    assert res.notes["facilities named in more than one application"] == 1


def test_names_that_differ_only_in_case_spacing_and_punctuation_are_one_facility():
    rows = [app("EXAMPLE GULLY DAIRY, LLC", "990301", RENEW, "10/13/2021", "Renewal Archived"),
            app("Example  Gully Dairy L.L.C.", "990302", MODIFY, "02/03/2024", "Technical Review"),
            app("EXAMPLE GULLY DAIRY LLC", "990303", RENEW, "01/05/2023", "Permit Issued")]
    got = records(Geos(rows))
    # one record, its name the latest application's as the page shows it (white space made single)
    assert list(got) == ["Example Gully Dairy L.L.C."]
    r = got["Example Gully Dairy L.L.C."]
    assert r["source_key"] == key("examplegullydairyllc")
    assert r["link_ids"] == {"geos_submittal": ["990302", "990303", "990301"]}
    assert GEOS.fold("Example  Gully Dairy, L.L.C.") == GEOS.fold("EXAMPLE GULLY DAIRY LLC") == "examplegullydairyllc"


def test_names_that_differ_by_a_word_stay_two_facilities():
    rows = [app("EXAMPLE GULLY DAIRY", "990311", RENEW, "10/13/2021", "Permit Issued"),
            app("EXAMPLE GULLY DAIRY FARM", "990312", RENEW, "10/14/2021", "Permit Issued"),
            app("EXAMPLE GULLY DAIRIES", "990313", RENEW, "10/15/2021", "Permit Issued"),
            app("EXAMPLE GULLY DAIRY INC.", "990314", RENEW, "10/16/2021", "Permit Issued")]
    got = records(Geos(rows))
    assert len(got) == 4 and all(isinstance(r["link_ids"]["geos_submittal"], str) for r in got.values())


def test_the_latest_application_is_by_date_then_the_higher_number_and_an_undated_one_is_the_earliest():
    rows = [app("EXAMPLE FORD DAIRY", "990405", RENEW, "", "Permit Issued"),               # no date, highest number
            app("EXAMPLE FORD DAIRY", "990402", MODIFY, "05/23/2024", "Engineering Review"),
            app("EXAMPLE FORD DAIRY", "990401", TERMINATE, "05/29/2024", "Engineering Review"),  # latest date
            app("SAMPLE BEND FARM", "990403", RENEW, "03/18/2024", "Technical Review"),
            app("SAMPLE BEND FARM", "990404", MODIFY, "03/18/2024", "Admin Review Start")]  # same date, higher number
    got = records(Geos(rows))
    ford, bend = got["EXAMPLE FORD DAIRY"], got["SAMPLE BEND FARM"]
    assert ford["type_as_written"] == TERMINATE and ford["link_ids"]["geos_submittal"] == ["990401", "990402", "990405"]
    assert list(ford["dates_as_written"]) == ["Submitted on (Submittal No. 990401)",
                                              "Submitted on (Submittal No. 990402)"]
    assert (bend["type_as_written"], bend["status_as_written"]) == (MODIFY, "Admin Review Start")
    assert bend["link_ids"]["geos_submittal"] == ["990404", "990403"]


def test_an_unknown_status_in_an_earlier_application_fails_the_read():
    rows = three_applications()
    rows[0]["status"] = "Example Unknown Status"
    with pytest.raises(base.ReadError) as e:
        read(Geos(rows))
    assert e.value.kind == "unknown_word"


def test_records_do_not_depend_on_the_rows_order():
    a = records()
    b = records(Geos(list(reversed(ROWS))))
    assert a == b


# ------------------------------------------------------------------ the form's requests

def test_the_read_is_the_page_the_search_and_each_further_page_in_one_session():
    web = Geos()
    meter = base.Meter()
    res = read(web, meter=meter)
    assert [(c[0], c[2] and (c[2].get(PFX + "btnSearch"), c[2]["__EVENTARGUMENT"])) for c in web.calls] == [
        ("GET", None), ("POST", ("Search", "")), ("POST", (None, "Page$2"))]
    assert all(c[1] == GEOS.PAGE for c in web.calls)
    search, page2 = web.calls[1][2], web.calls[2][2]
    # the search: the page's own fields, the Application chosen by its option's text, the button; no box unchecked
    assert search[APP] == VALUE and search["__VIEWSTATE"] == "VS0" and search[PFX + "txtPermitNumber"] == ""
    assert PFX + "chkPermitIssedOnly" not in search and search[PFX + "ddlSiteCounty"] == ""
    # a further page: the last answer's fields and the grid's pager event
    assert page2["__VIEWSTATE"] == "VS1" and page2["__EVENTTARGET"] == PFX + "GridView1"
    assert PFX + "btnSearch" not in page2 and page2[APP] == VALUE
    for c in web.calls[1:]:
        assert c[3]["allow_redirects"] is False and c[3]["stream"] is True and c[3]["headers"]["Referer"] == GEOS.PAGE
    assert meter.requests == 3 and res.rows_read == 17


def test_a_long_list_reads_every_page_and_counts_its_requests():
    web = Geos(big(46))
    meter = base.Meter()
    res = read(web, meter=meter)
    assert res.rows_read == res.stated_count == 46 and len(res.records) == 46
    assert [c[2]["__EVENTARGUMENT"] for c in web.calls[2:]] == ["Page$2", "Page$3", "Page$4"]
    assert meter.requests == 1 + 4


class Timed(Geos):
    """GEOS's host, writing each request and each pause in the order they come."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.order = []

    def get(self, url, **kw):
        self.order.append("GET")
        return super().get(url, **kw)

    def post(self, url, data=None, **kw):
        self.order.append("POST")
        return super().post(url, data=data, **kw)

    def sleep(self, s):
        self.order.append(s)


def test_the_read_pauses_between_its_requests():
    """One request a second: PAUSE_S before each POST (the search and every page), none before the page's GET."""
    web = Timed(big(46))
    ctx = base.Context(source_id=GEOS.SOURCE_ID, read_at=AT, meter=base.Meter(), get=web.get, sleep=web.sleep)
    GEOS.read(ctx, {})
    assert base.PAUSE_S >= 1
    # 5 requests (the page, the search, pages 2 to 4): a pause before each but the first
    assert web.order == ["GET"] + [base.PAUSE_S, "POST"] * 4


def test_a_list_longer_than_the_request_budget_fails_the_read():
    with pytest.raises(base.ReadError) as e:
        read(Geos(big(15 * 30)))
    assert e.value.kind == "budget"


def test_the_application_is_chosen_by_its_text_and_must_be_offered_once():
    web = Geos(options=[("", "(All)"), ("7777", "General Permits for CAFOs")])
    read(web)
    assert web.calls[1][2][APP] == "7777"
    for opts in ([("", "(All)")], [("1", "General Permits for CAFOs"), ("2", "General Permits for CAFOs")]):
        web = Geos(answers={"GET": [response(GEOS.PAGE, page_html(options=opts))]})
        with pytest.raises(base.ReadError) as e:
            read(web)
        assert e.value.kind == "columns" and [c[0] for c in web.calls] == ["GET"]


def test_a_post_that_fails_on_the_network_is_asked_once_more():
    pauses = []
    web = Geos(answers={"Page$2": [requests.ConnectTimeout("x")]})
    ctx = base.Context(source_id=GEOS.SOURCE_ID, read_at=AT, meter=base.Meter(), get=web.get, sleep=pauses.append)
    res = GEOS.read(ctx, {})
    assert res.rows_read == 17 and ctx.meter.requests == 4
    assert base.RETRY_PAUSE_S in pauses and len(ctx.asked_twice) == 1
    # twice on the network: the second failure is the read's
    web = Geos(answers={"search": [requests.ReadTimeout("x"), requests.ReadTimeout("x")]})
    with pytest.raises(base.ReadError) as e:
        read(web)
    assert e.value.kind == "timeout" and len(web.calls) == 3


@pytest.mark.parametrize("status,kind,tries", [(500, "server_error", 2), (503, "server_error", 2), (403, "refused", 1),
                                               (404, "refused", 1), (429, "refused", 1)])
def test_a_post_answered_with_another_status_fails_the_read(status, kind, tries):
    web = Geos(answers={"search": [response(GEOS.PAGE, b"", status)] * 2})
    with pytest.raises(base.ReadError) as e:
        read(web)
    assert e.value.kind == kind and len([c for c in web.calls if c[0] == "POST"]) == tries


def test_a_post_answered_with_a_redirect_or_too_much_fails_the_read():
    web = Geos(answers={"search": [response(GEOS.PAGE, b"", 302, {"Location": "/elsewhere"})]})
    with pytest.raises(base.ReadError) as e:
        read(web)
    assert e.value.kind == "refused"
    web = Geos(answers={"search": [response(GEOS.PAGE, b"x", 200, {"Content-Length": str(GEOS.MAX_PAGE_BYTES + 1)})]})
    with pytest.raises(base.ReadError) as e:
        read(web)
    assert e.value.kind == "too_large"
    web = Geos(answers={"search": [response(GEOS.PAGE, b"x" * (GEOS.MAX_PAGE_BYTES + 1))]})
    with pytest.raises(base.ReadError) as e:
        read(web)
    assert e.value.kind == "too_large"


def test_a_getter_with_no_session_to_post_fails_the_read_after_the_page():
    web = Geos()
    ctx = base.Context(source_id=GEOS.SOURCE_ID, read_at=AT, meter=base.Meter(),
                       get=lambda url, **kw: web.get(url, **kw), sleep=lambda s: None)
    with pytest.raises(base.ReadError) as e:
        GEOS.read(ctx, {})
    assert e.value.kind == "request" and [c[0] for c in web.calls] == ["GET"]


def test_the_runs_session_is_a_requests_session_whose_post_sends_the_form():
    ctx = base.session_context(base.Context(source_id=GEOS.SOURCE_ID, read_at=AT, meter=base.Meter()))
    post = GEOS.poster(ctx)
    assert isinstance(post.__self__, requests.Session) and post.__self__ is ctx.get.__self__


# ------------------------------------------------------------------ answers the reader does not know fail the read

def failing(**answers):
    return Geos(answers={k: [v] for k, v in answers.items()})


@pytest.mark.parametrize("name,web,kind", [
    ("no items", lambda: failing(search=response(GEOS.PAGE, page_html([], chosen=VALUE))), "empty"),
    ("a server error page", lambda: failing(search=response(GEOS.PAGE, b"<html><title>Runtime Error</title></html>")),
     "malformed"),
    ("no form", lambda: failing(search=response(GEOS.PAGE, page_html(ROWS, 1, chosen=VALUE, form=False))), "malformed"),
    ("no grid", lambda: failing(search=response(GEOS.PAGE, page_html(None, chosen=VALUE))), "malformed"),
    ("other headings", lambda: failing(search=response(GEOS.PAGE, page_html(ROWS, 1, chosen=VALUE,
                                                                            head=HEAD.replace("Facility", "Site"))),
                                       ), "columns"),
    ("another search", lambda: failing(search=response(GEOS.PAGE, page_html(ROWS, 1, chosen="9901"))), "refused"),
    ("the first page again", lambda: failing(**{"Page$2": response(GEOS.PAGE, page_html(ROWS, 2, chosen=VALUE,
                                                                                         current=1))}), "page_short"),
    ("a total that moved", lambda: failing(**{"Page$2": response(GEOS.PAGE, page_html(ROWS + big(1), 2,
                                                                                     chosen=VALUE))}),
     "count_mismatch"),
    ("a total line that disagrees", lambda: Geos(shown=99), "count_mismatch"),
    ("a short page", lambda: failing(search=response(GEOS.PAGE, page_html(ROWS[:14], 1, chosen=VALUE, total=17))),
     "page_short"),
    ("the GET refused", lambda: failing(GET=response(GEOS.PAGE, b"", 403)), "refused"),
])
def test_an_answer_the_reader_does_not_know_fails_the_read(name, web, kind):
    with pytest.raises(base.ReadError) as e:
        read(web())
    assert e.value.kind == kind, name


def test_a_submittal_read_twice_fails_the_read():
    rows = copy.deepcopy(ROWS)
    rows[16]["submittal"] = rows[0]["submittal"]          # the list moved while it was read
    with pytest.raises(base.ReadError) as e:
        read(Geos(rows))
    assert e.value.kind == "count_mismatch"


@pytest.mark.parametrize("change,kind", [
    ({"application": "Example Other Application"}, "columns"),
    ({"submitted": "13/40/2024"}, "malformed"),
    ({"submitted": "2024-01-02"}, "columns"),
    ({"app_type": "CAFO - Terminate</span></span></div><div>Example second line"}, "columns"),
    ({"status": "Example Unknown Status"}, "unknown_word"),
])
def test_a_row_of_another_form_fails_the_read(change, kind):
    rows = copy.deepcopy(ROWS)
    rows[3].update(change)
    with pytest.raises(base.ReadError) as e:
        read(Geos(rows))
    assert e.value.kind == kind


def test_every_status_word_of_the_pages_list_is_known_and_kept_as_written():
    words = ["Admin Review Completed", "Admin Review Start", "Approved", "Certificate Issued", "Complete Submittal",
             "Engineering Review", "Final Technical Review", "On Hold", "Partial Submittal", "Permit Issued",
             "Pre- Application Review Complete", "Public Comment Period Closed", "Public Comment Period Open",
             "ReAssignSubmittalType", "Renewal Archived", "Revision Archived", "Technical Review",
             "Technical Review Completed", "WLA Review"]
    rows = [dict(a, status=w) for a, w in zip(big(len(words)), words)]
    got = {r["status_as_written"] for r in read(Geos(rows)).records}
    assert got == set(words) == set(GEOS.STATUS_WORDS)


# ------------------------------------------------------------------ a whole run

def test_a_whole_run_counts_the_applications_read_and_the_records_written(tmp_path):
    web = Geos()
    e = run(web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    # 17 applications read of the 17 the list states; 16 records, one application folded into its facility's
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (17, 17, 16)
    assert e["last_run"]["requests"] == 3
    doc = json.loads((tmp_path / "ga-epd-geos-cafo.json").read_text())
    assert doc["version"] == 2 and doc["source_updated"] is None and doc["count"] == 16 and doc["rows_read"] == 17
    line = base.log_line(e)
    assert "EXAMPLE" not in line and "SAMPLE" not in line and "9901" not in line
    assert "rows read 17 of 17 stated (count check passed), operations 16" in line
    assert "applications folded into another application's facility record 1" in line
    assert "facilities named in more than one application 1" in line and "operations without a point 16" in line


def test_a_run_with_a_post_asked_twice_says_so_in_its_line(tmp_path):
    e = run(Geos(answers={"Page$2": [requests.ConnectTimeout("x")]}), tmp_path)
    assert e["last_run"]["outcome"] == "accepted" and e["last_run"]["asked_twice"] == 1
    assert base.log_line(e).endswith("requests asked twice 1")


def test_a_page_that_is_gone_keeps_nothing(tmp_path):
    e = run(failing(GET=response(GEOS.PAGE, b"", 404)), tmp_path)
    assert e["failure"]["kind"] == "refused" and e["last_good"] is None


# ------------------------------------------------------------------ registered, and its registry file

def registry() -> dict:
    return yaml.safe_load((ROOT / "data" / "sources" / "ga-epd-geos-cafo.yaml").read_text())


def test_the_reader_is_registered_before_epas_and_named_in_the_workflow():
    assert "ga_epd_geos_cafo" in base.READERS
    assert base.READERS.index("ga_epd_geos_cafo") < base.READERS.index("us_epa_icis_cafo")
    text = (ROOT / ".github" / "workflows" / "operations.yml").read_text()
    assert "ga-epd-geos-cafo" in text


def test_the_registry_file():
    reg = registry()
    assert reg["id"] == GEOS.SOURCE_ID and reg["states"] == ["GA"] and reg["url"] == GEOS.PAGE
    assert reg["name"] == "Georgia EPD GEOS submitted applications: General Permits for CAFOs"
    assert reg["attribution"] == "Georgia Environmental Protection Division"
    assert reg["listed_as"] == "facility"                  # the grid's heading, a term the site knows
    # the list gives a review status: neither flag; no permit number, so no EPA point is asked for
    assert "gives_no_status" not in reg and "lists_only_current" not in reg and "points_from_epa" not in reg
    assert "data_date" not in reg
    assert reg["beside_epa"] is True
    assert reg["note"] == ("The entries are facilities named in applications filed through the division's online "
                           "permit system since 2020 for coverage under its general permits for concentrated animal "
                           "feeding operations.")
    assert "Each entry is a facility named in its applications for coverage under the division's general permits" \
        in reg["description"]
    assert "one entry for each application" not in reg["description"]
    assert reg["description"].endswith("It does not record releases.")
    assert reg["cadence"] == "weekly" and reg["checked"] == "2026-12-25" and reg["enabled"] is True
    assert reg["role"] == "permits" and reg["kind"] == "html" and reg["level"] == "state"
    assert "391-3-6-.21" in reg["legal_basis"] and "40 CFR 122.23" in reg["legal_basis"]


def test_the_fixture_holds_invented_names_and_numbers_only():
    for a in ROWS:
        assert re.search(r"EXAMPLE|SAMPLE", a["facility"]) and a["submittal"].startswith("9901")
