"""TDEC's complaint pages (page 34251, "Complaint Details") read by ingest/tn_tdec_complaints_animal_waste.py: each
field by its item, the pages a run asks and their limits, the failures, and the kind and the water computed into raw
only (every record stays a complaint with water "not stated"). The farm_release records, their record_kind and the
shared rules (ia_dnr_focomp_spills) they are read by.

fixtures/tn_tdec_complaint_pages/complaint.html is a page built from the items the refresh workflow's probe listed on
two real pages (run 51827770233, 2026-12-25), in the order it listed them, in the APEX theme's display-only markup, with
invented values only: telephone numbers in area code 555, addresses at example.org, names like Pat Example. The list's
answers come from fixtures/tn_tdec_complaints_animal_waste (the host's answers of 2026-12-23).
Run from pipeline/: python -m pytest tests/test_tn_tdec_complaint_pages.py -q
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import common  # noqa: E402
import http_fallback as HF  # noqa: E402
from ingest import tn_tdec_complaints_animal_waste as T  # noqa: E402
from ingest import tn_tdec_page_probe as P  # noqa: E402
from test_http_fallback import PLAIN_403, http  # noqa: E402,F401 (fixture)
from test_http_fallback_residential import streamed  # noqa: E402

PER_RUN = T.PAGES_PER_RUN              # the module's own, before a test's fixture sets another

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "tn_tdec_complaint_pages"
LIST = Path(__file__).resolve().parent / "fixtures" / "tn_tdec_complaints_animal_waste"
AT = "2026-12-26T16:00:00Z"
BASE = "https://dataviewers.tdec.tn.gov/dataviewers/"
FINAL_PAGE = BASE + "f?p=2005:34251:5000000000002::NO:34251:P34251_ROW_ID:{cid}"
FINAL_LIST = BASE + "f?p=2005:34250:1000000000001:::CIR:IR_ROWFILTER:Ag%20%2F%20Animal%20Waste"
FINAL_WINDOW = FINAL_LIST.replace(":::CIR:", ":::RIR:")
NEWEST = ["144777", "144745"]          # the list's two complaints of the last three months, newest first


def page(cid: str = "990001", comments: str | None = None, drop=(), **values) -> str:
    """The fixture page for complaint cid, with other comments, other item values or items taken out."""
    t = (FIX / "complaint.html").read_text(encoding="utf-8").replace('value="990001"', f'value="{cid}"')
    if comments is not None:
        values["P34251_COMMENTS"] = comments
    for item, v in values.items():
        t, n = re.subn(rf'(<span id="{item}_DISPLAY"[^>]*>).*?(</span>)', lambda m: m.group(1) + v + m.group(2), t,
                       count=1, flags=re.S)
        assert n == 1, item
    for item in drop:
        t = t.replace(f'id="{item}_DISPLAY"', 'id="GONE_DISPLAY"').replace(f'id="{item}"', 'id="GONE"') \
             .replace(f'name="{item}"', 'name="GONE"')
    return t


def list_rows() -> list[dict]:
    return T.read_csv((LIST / "complaints.csv").read_bytes(), None)


class Resp:
    def __init__(self, body: bytes, status=200, headers=None, url="", redirect=False, clock=None, step=0.0):
        self.body, self.status_code, self.headers, self.url, self.is_redirect = body, status, headers or {}, url, \
            redirect
        self.clock, self.step, self.closed = clock, step, False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            if self.clock is not None:
                self.clock[0] += self.step
            yield self.body[i:i + n]

    def close(self):
        self.closed = True


class Host:
    """dataviewers.tdec.tn.gov: the list's page and CSV of each mode, and each complaint's page (answer(cid): a Resp
    or an exception, else the fixture page in its own session); each GET kept with its options."""

    def __init__(self, monkeypatch, answer=None, route=None):
        self.seen, self.kw, self.answer, self.route = [], [], answer, route
        self.list_page = (LIST / "page-ag.html").read_text(encoding="utf-8")
        self.window_page = (LIST / "page-window.html").read_text(encoding="utf-8")
        self.csv, self.window_csv = (LIST / "complaints.csv").read_bytes(), (LIST / "window.csv").read_bytes()

        def get(url, *, get=None, source_id=None, request_budget=None, **kw):
            assert source_id == T.SOURCE_ID and kw.get("stream") is True and request_budget is not None
            assert kw["headers"]["User-Agent"].startswith("Mozilla/5.0")
            self.seen.append(url)
            if self.route:                           # the transport's memory of the tier that read the request
                HF._remember_route(T.SOURCE_ID, self.route(url) if callable(self.route) else self.route)
            if ":34251:" not in url:
                assert "residential" not in kw           # the list's reads keep the transport's tiers
            if ":34251:" in url:
                self.kw.append(kw)
                cid = url.rsplit(":", 1)[1]
                a = self.answer(cid) if self.answer else None
                a = a if a is not None else Resp(page(cid).encode(), url=FINAL_PAGE.format(cid=cid))
                if isinstance(a, BaseException):
                    raise a
                return a
            window = ":RIR:" in url
            if ":CSV::" in url:
                return Resp(self.window_csv if window else self.csv, url=url)
            return Resp((self.window_page if window else self.list_page).encode(),
                        url=FINAL_WINDOW if window else FINAL_LIST)
        monkeypatch.setattr(T, "http_get", get)

    def pages(self) -> list[str]:
        return [u.rsplit(":", 1)[1] for u in self.seen if ":34251:" in u]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(T, "http_get", refuse)
    slept = []
    monkeypatch.setattr(T.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(T, "PAGES_PER_RUN", 4)
    # the source file sets the pages off (pages_per_run 0); these tests read them as the reader did, four a run
    monkeypatch.setattr(T, "page_setting", lambda path=None: {"per_run": T.PAGES_PER_RUN, "on_from": None})
    for k in ("WEBSHARE_API", "WEBSHARE_SOCKET"):
        monkeypatch.delenv(k, raising=False)
    HF.take_route(T.SOURCE_ID)
    HF.take_barriers(T.SOURCE_ID)
    yield slept
    HF.take_route(T.SOURCE_ID)
    HF.take_barriers(T.SOURCE_ID)


def run(tmp_path, at=AT, *extra):
    # the list and the pages in one run, as the reader ran them before the pages became a step of their own
    out = tmp_path / "out.json"
    rc = T.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir",
                 str(tmp_path / "raw"), "--with-pages", *extra])
    return rc, json.loads(out.read_text()) if out.exists() else None


def state(tmp_path) -> dict:
    return json.loads((tmp_path / "s.json").read_text())


def by_id(d: dict) -> dict:
    return {r["source_record_id"]: r for r in d["records"]}


# ---------------------------------------------------------------- the fields

def test_each_item_is_read_by_its_name_as_the_page_shows_it():
    f = T.read_detail(page("142154"), "142154")
    assert f["P34251_ROW_ID"] == "142154" and f["P34251_DIVISION"] == "Example Program Area"
    assert f["P34251_DATE_RECEIVED"] == "13-MAR-2026" and f["P34251_HOW_RECEIVED"] == "Telephone"
    assert f["P34251_CONCERNING"] == "Ag / Animal Waste" and f["P34251_CONCERNING_OTHER"] == ""
    assert f["P34251_ASSIGNED_DATE"] == "13-MAR-2026" and f["P34251_LASTUPDATED"] == "20-MAR-2026 09:15AM"
    assert f["P34251_SITE_ID"] == "880001" and f["P34251_STATUS"] == "Example Status"
    assert f["P34251_DATE_INVESTIGATED"] == "14-MAR-2026"
    assert f["P34251_RESPONSIBLE_PARTY"] == "Example Hollow Farm, Pat Example, (555) 555-0142, farm@example.org"
    assert f["P34251_RESPONSIBLE_PARTY_NO"] == "770001" and f["P34251_DATE_COMPLETED"] == "20-MAR-2026"
    assert f["P34251_REFERRED_TO"] == "Example Department" and f["P34251_DATE_REFERRED"] == "15-MAR-2026"
    assert f["P34251_PHOTOS"] == "Yes"
    assert f["P34251_COMMENTS"] == (
        "Complainant states manure from Example Hollow Farm is running into Example Branch. Caller: Lee Placeholder, "
        "(555) 555-0199, lee@example.org.\n\nWe inspected the farm on 14-MAR-2026 and found that the waste lagoon had "
        "overflowed into Example Branch.\nAn NOV was issued to the owner.")
    assert set(f) == {item for item, *_ in T.ITEMS}            # the line and the site region's link are no fields


def test_the_items_are_the_ones_the_probe_listed_in_its_order():
    lines = [x for x in P.page_lines(page()) if x.startswith("item ")]
    order = [re.match(r"item (\w+)", x).group(1) for x in lines]
    assert order == ["P34251_ROW_ID", "P34251_DIVISION", "P34251_DATE_RECEIVED", "P34251_HOW_RECEIVED",
                     "P34251_CONCERNING", "P34251_CONCERNING_OTHER", "P34251_ASSIGNED_DATE", "P34251_LASTUPDATED",
                     "P34251_SITE_ID", "P34031_SITE_ID", "P34251_STATUS", "P34251_DATE_INVESTIGATED",
                     "P34251_RESPONSIBLE_PARTY", "P34251_RESPONSIBLE_PARTY_NO", "P34251_DATE_COMPLETED",
                     "P34251_REFERRED_TO", "P34251_DATE_REFERRED", "P34251_PHOTOS", "P34251_HOR_LINE_4",
                     "P34251_COMMENTS"]
    assert [item for item, *_ in T.ITEMS] == [x for x in order if x not in ("P34031_SITE_ID", "P34251_HOR_LINE_4")]


def test_the_probe_still_prints_no_field_value():
    printed = "\n".join(P.page_lines(page()))
    for v in ("Example Program Area", "Telephone", "Example Status", "Pat Example", "555", "example.org",
              "Example Department", "Complainant", "880001", "770001"):
        assert v not in printed


@pytest.mark.parametrize("raw, text", [
    ("one<br />two", "one\ntwo"),
    ("one<br />\n   two", "one\ntwo"),                       # a break tag and the source's line break: one break
    ("one\n<br>two", "one\ntwo"),
    ("one<br /><br />two", "one\n\ntwo"),                    # two breaks: a paragraph
    ("one<br />\n<br />\ntwo", "one\n\ntwo"),
    ("one\n\n\n\ntwo", "one\n\ntwo"),
    ("<p>one</p><p>two</p>", "one\n\ntwo"),
    ("  one   two  \n  three ", "one two\nthree"),
    ("a &amp; b&nbsp;c", "a & b c"),
])
def test_a_fields_line_breaks_are_kept_and_its_spaces_made_single(raw, text):
    assert T.read_detail(page(comments=raw), "990001")["P34251_COMMENTS"] == text


def test_a_display_element_wins_over_a_hidden_input_of_the_same_item():
    t = page().replace('<span id="P34251_STATUS_DISPLAY"',
                       '<input type="hidden" name="P34251_STATUS" id="P34251_STATUS" value="NOV" />'
                       '<span id="P34251_STATUS_DISPLAY"')
    assert T.read_detail(t, "990001")["P34251_STATUS"] == "Example Status"
    assert T.read_detail(page(), "990001")["P34251_ROW_ID"] == "990001"        # an input alone gives its value


def test_raw_page_carries_the_address_the_day_read_and_the_fields_as_written():
    f = T.read_detail(page("142154"), "142154")
    raw = T.page_raw("142154", {"read_at": AT, "fields": f})
    assert raw["url"] == T.DETAIL_URL.format(cid="142154") and raw["read_at"] == AT
    assert raw["how_received"] == "Telephone" and raw["referred_to"] == "Example Department"
    assert raw["concerning_other"] is None and "complaint_id" not in raw
    assert raw["responsible_party"] == "Example Hollow Farm, Pat Example, (555) 555-0142, farm@example.org"
    assert raw["comments"].startswith("Complainant states manure") and "\n\nWe inspected" in raw["comments"]


# ---------------------------------------------------------------- pages that are not read

def test_a_page_cut_short_is_short():
    t = page()
    with pytest.raises(T.PageError) as e:
        T.read_detail(t[:t.index("</main>")], "990001")
    assert e.value.kind == "short"


@pytest.mark.parametrize("item", ["P34251_ROW_ID", "P34251_STATUS", "P34251_COMMENTS", "P34251_REFERRED_TO",
                                  "P34251_DATE_RECEIVED", "P34251_PHOTOS"])
def test_a_page_without_a_required_item_is_re_laid_out_and_names_it(item):
    with pytest.raises(T.PageError) as e:
        T.read_detail(page(drop=[item]), "990001")
    assert e.value.kind == "re-laid out" and e.value.missing == [item]


@pytest.mark.parametrize("item", ["P34251_SITE_ID", "P34251_RESPONSIBLE_PARTY_NO", "P34251_HOR_LINE_4"])
def test_an_unlabelled_item_may_be_missing(item):
    f = T.read_detail(page(drop=[item]), "990001")
    assert item not in f and f["P34251_STATUS"] == "Example Status"


LABEL_HELD = ('<label for="P34251_COMMENTS_DISPLAY" id="P34251_COMMENTS_LABEL" class="t-Form-label">Comments '
              '<span id="P34251_COMMENTS_DISPLAY" class="display_only apex-item-display-only">We found manure in '
              'Example Creek.</span></label>')


def _comments_in_label() -> str:
    t = page()
    a = t.index('<label for="P34251_COMMENTS_DISPLAY"')
    b = t.index("</span>", t.index('<span id="P34251_COMMENTS_DISPLAY"')) + len("</span>")
    return t[:a] + LABEL_HELD + t[b:]


def test_a_comments_element_inside_its_label_gives_no_value_and_the_page_is_not_read():
    t = _comments_in_label()
    assert "P34251_COMMENTS" in P.read_page(t).shown_items          # an element of the item's name is there
    assert "P34251_COMMENTS" not in P.read_page(t).fields           # but no value of the item's own
    with pytest.raises(T.PageError) as e:
        T.read_detail(t, "990001")
    assert e.value.kind == "re-laid out" and e.value.missing == ["P34251_COMMENTS"]


def _status_select(options: str) -> str:
    return re.sub(r'<span id="P34251_STATUS_DISPLAY"[^>]*>.*?</span>',
                  f'<select id="P34251_STATUS" name="P34251_STATUS" class="selectlist apex-item-select">{options}'
                  '</select>', page(), count=1, flags=re.S)


@pytest.mark.parametrize("options, status", [
    ('<option value="OPEN">Open</option><option value="NOV" selected="selected">NOV</option>'
     '<option value="CLOSED">Closed</option>', "NOV"),
    ('<option value="OPEN">Open<option value="REF" selected>Referred to\n  other Agency<option value="C">Closed',
     "Referred to other Agency"),                     # options the page leaves open end at the next one
    ('<optgroup label="Open"><option value="A" selected>Pending</option></optgroup>', "Pending"),
    ('<option value="">- Select -</option><option value="NOV" selected>NOV</option>'
     '<option value="C" selected>Closed</option>', "NOV"),     # the first option marked selected
])
def test_a_status_shown_as_a_select_list_is_its_selected_option(options, status):
    f = T.read_detail(_status_select(options), "990001")
    assert f["P34251_STATUS"] == status and f["P34251_COMMENTS"].startswith("Complainant states")


@pytest.mark.parametrize("options", [
    '<option value="OPEN">Open</option><option value="NOV">NOV</option>',      # none marked: not guessed
    '',
])
def test_a_status_select_list_with_no_option_selected_is_a_failed_read(options):
    t = _status_select(options)
    assert "P34251_STATUS" in P.read_page(t).shown_items and "P34251_STATUS" not in P.read_page(t).fields
    with pytest.raises(T.PageError) as e:
        T.read_detail(t, "990001")
    assert e.value.kind == "re-laid out" and e.value.missing == ["P34251_STATUS"]


def test_a_selected_option_inside_a_label_or_another_list_gives_no_value():
    t = _status_select('<option value="A">Open</option>').replace(
        '<label for="P34251_PHOTOS_DISPLAY" id="P34251_PHOTOS_LABEL" class="t-Form-label">Photos</label>',
        '<label for="P34251_PHOTOS_DISPLAY" id="P34251_PHOTOS_LABEL" class="t-Form-label">Photos <select '
        'name="P34251_STATUS"><option selected>NOV</option></select></label>'
        '<select name="X_OTHER"><option selected>Closed</option></select>')
    assert "P34251_STATUS" not in P.read_page(t).fields


def test_the_probe_prints_the_same_lines_for_a_select_list_and_a_label_held_value():
    for t in (_status_select('<option value="NOV" selected>NOV</option>'), _comments_in_label()):
        printed = "\n".join(P.page_lines(t))
        assert "NOV" not in printed and "We found" not in printed and "Example Creek" not in printed


def test_a_page_that_does_not_name_itself_complaint_details_is_re_laid_out():
    t = page().replace("<title>Complaint Details</title>", "<title>Sign In</title>") \
        .replace(">Complaint Details</h1>", ">Welcome</h1>")
    with pytest.raises(T.PageError) as e:
        T.read_detail(t, "990001")
    assert e.value.kind == "re-laid out" and e.value.missing == []


def test_another_complaints_page_is_elsewhere():
    with pytest.raises(T.PageError) as e:
        T.read_detail(page("990002"), "990001")
    assert e.value.kind == "elsewhere"


# ---------------------------------------------------------------- the runs

def test_a_first_run_reads_the_list_then_the_newest_pages_a_minute_apart_through_the_readers_route(
        tmp_path, monkeypatch, _isolated):
    h = Host(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 768
    assert h.pages() == NEWEST + h.pages()[2:] and len(h.pages()) == 4
    received = [T.day_of(by_id(d)[c]["raw"]["received_as_written"]) for c in h.pages()]
    assert received == sorted(received, reverse=True)
    assert all(kw["allow_redirects"] is True and kw["timeout"] == T.PAGE_TIMEOUT for kw in h.kw)
    assert all(kw["residential"] is False for kw in h.kw)  # a page never goes through the residential tier
    # the CSV a second after the list's page; each page a minute after the request before it
    assert _isolated == [T.PAUSE_S] + [T.PAGE_EVERY_S] * 4 == [1.0, 60, 60, 60, 60]
    m = d["meta"]["pages"]
    assert m["read"] == 4 and m["asked"] == 4 and m["due"] == 768 and m["left"] == 764 and m["stopped"] == "count"
    assert m["saved"] == 4 and d["meta"]["requests"] == 6 and d["meta"]["list_read"] is True
    s = state(tmp_path)["complaints"]["144777"]["page"]
    assert s["read_at"] == AT and s["status_at_read"] == "Referred to other Agency"
    assert s["fields"]["P34251_ROW_ID"] == "144777"


def test_the_runs_between_list_reads_ask_only_the_pages_due(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-26T21:00:00Z")
    assert rc == 0 and d["ok"] is True and d["meta"]["list_read"] is False and d["meta"]["mode"] is None
    assert all(":34251:" in u for u in h.seen) and len(h.seen) == 4
    assert d["meta"]["pages"]["saved"] == 8 and d["meta"]["requests"] == 4 and len(d["records"]) == 768


def test_a_page_is_read_once_and_again_when_the_lists_status_changes(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 1000)
    run(tmp_path)
    assert len(h.pages()) == 768
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-26T18:00:00Z")        # nothing due and the list not due: nothing asked
    assert rc == 0 and h.seen == []
    h.window_csv = h.window_csv.replace(b",Referred to other Agency,21-DEC-2026", b",Closed,21-DEC-2026", 1)
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-27T17:00:00Z")        # the daily window shows 144777's status changed
    assert h.pages() == ["144777"] and d["meta"]["pages"]["read"] == 1
    assert state(tmp_path)["complaints"]["144777"]["page"]["status_at_read"] == "Closed"


def test_without_a_count_limit_a_run_reads_every_page_due_within_its_byte_budget(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 1000)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and m["read"] == 768 and m["left"] == 0 and m["stopped"] is None
    assert m["bytes"] == sum(len(page(r["ID"]).encode()) for r in list_rows()) and m["bytes"] < T.PAGE_BYTES_RUN


def test_a_runs_pages_stop_at_their_byte_budget(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 1000)
    one = len(page("144777").encode())
    monkeypatch.setattr(T, "PAGE_BYTES_RUN", 3 * one)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert m["read"] == 3 and m["stopped"] == "bytes" and m["bytes"] == 3 * one and m["left"] == 765


class Clock:
    def __init__(self):
        self.now = [0.0]

    def __call__(self):
        return self.now[0]


def test_the_pages_stop_at_their_time_and_an_answer_after_it_is_not_kept(tmp_path, monkeypatch):
    assert T.PAGES_WALL_S == T.RUN_WALL_S - T.PAGES_MARGIN_S == T.RUN_WALL_S - 180
    clock = Clock()
    monkeypatch.setattr(T.time, "monotonic", clock)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 1000)

    def answer(cid):                                     # the third page is received past the pages' time
        n = len([u for u in h.seen if ":34251:" in u])
        if n == 3:
            return Resp(page(cid).encode(), url=FINAL_PAGE.format(cid=cid), clock=clock.now,
                        step=T.PAGES_WALL_S + 1)
        return None
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and d["ok"] is True and m["read"] == 2 and m["asked"] == 3 and m["stopped"] == "time"
    assert "page" not in state(tmp_path)["complaints"][h.pages()[2]]
    h.seen.clear()
    monkeypatch.setattr(T, "PAGES_WALL_S", -1)          # past the pages' time before a page is asked
    rc, d = run(tmp_path, "2026-12-26T21:00:00Z")
    assert h.seen == [] and d["meta"]["pages"]["stopped"] == "time" and d["meta"]["pages"]["asked"] == 0


@pytest.mark.parametrize("left", [30, 500, 0.2])
def test_each_request_of_a_page_waits_a_fixed_time_whatever_is_left_of_the_run(monkeypatch, left):
    from ingest.echo_pacing import Requests
    clock, seen = Clock(), []
    monkeypatch.setattr(T.time, "monotonic", clock)

    def get(url, **kw):
        seen.append(kw["timeout"])
        return Resp(page("990001").encode(), url=FINAL_PAGE.format(cid="990001"))
    monkeypatch.setattr(T, "http_get", get)
    status, headers, final, body = T.get_detail(T.DETAIL_URL.format(cid="990001"), requests.Session(),
                                                Requests(None), left, [0])
    assert seen == [T.PAGE_TIMEOUT] == [(10, 15)] and status == 200 and final.endswith(":990001")
    with pytest.raises(T.RunLimit):
        T.get_detail(T.DETAIL_URL.format(cid="990001"), requests.Session(), Requests(None), -1, [0])


def test_a_page_that_stalls_on_every_tier_ends_before_the_feeds_cap():
    connect, read = T.PAGE_TIMEOUT
    assert connect <= HF.PROXY_CONNECT_S                 # the transport keeps a connect wait within its own limit
    tier = lambda tries: tries * (2 + connect) + read  # noqa: E731 - each proxy try 2 s after the one before, a read
    stalls = 3 * (connect + read)                        # direct, data centre and ISP, one try each (no residential)
    worst = (connect + read) + 2 * tier(HF.TRIES)
    assert stalls == 75 and worst == 127
    cap = int(re.search(r"^export FEED_CAP_ingest_tn_tdec_complaints_animal_waste \?= (\d+)$",
                        (ROOT / "Makefile").read_text(), re.M).group(1))
    assert T.PAGES_WALL_S + worst < T.RUN_WALL_S < cap == 1560


def test_the_state_is_saved_while_pages_are_read(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "SAVE_EVERY_S", 0)

    def answer(cid):                                     # the run is stopped from outside at the third page
        if len([u for u in h.seen if ":34251:" in u]) == 3:
            raise SystemExit(124)
        return None
    h = Host(monkeypatch, answer=answer)
    with pytest.raises(SystemExit):
        run(tmp_path)
    saved = state(tmp_path)["complaints"]
    assert sum(1 for c in saved.values() if c.get("page")) == 2 and len(saved) == 768


# ---------------------------------------------------------------- the pace: one page a minute, ten a run

class Tick(Clock):
    """The run's clock: time.monotonic reads it and time.sleep moves it on; nothing really waits."""

    def sleep(self, s):
        self.now[0] += s


@pytest.fixture
def tick(monkeypatch):
    t = Tick()
    monkeypatch.setattr(T.time, "monotonic", t)
    monkeypatch.setattr(T.time, "sleep", t.sleep)
    monkeypatch.setattr(T, "PAGES_PER_RUN", PER_RUN)
    return t


def run_line(capsys) -> str:
    return [x for x in capsys.readouterr().out.splitlines() if x.startswith(T.SOURCE_ID + ":")][-1]


def test_the_pace_is_one_page_a_minute_and_ten_a_run():
    assert PER_RUN == 10 and T.PAGE_EVERY_S == 60 and T.PAUSE_S == 1.0


def test_ten_pages_a_minute_apart_in_one_run(tmp_path, monkeypatch, tick, capsys):
    asked = []

    def answer(cid):                                     # each page takes 2 s to come in
        asked.append(tick.now[0])
        return Resp(page(cid).encode(), url=FINAL_PAGE.format(cid=cid), clock=tick.now, step=2.0)
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and len(h.pages()) == 10 and m["asked"] == m["read"] == 10 and m["left"] == 758
    assert m["stopped"] == "count" and m["wait"] is None and m["every_s"] == 60 and m["per_run"] == 10
    assert asked[0] == T.PAUSE_S + 60                    # the list's page at 0, its CSV a second on, a minute after it
    assert [b - a for a, b in zip(asked, asked[1:])] == [62.0] * 9     # a minute after the page before ended
    assert tick.now[0] == asked[-1] + 2 == T.PAUSE_S + 60 + 9 * 62 + 2 == 621    # about ten minutes
    assert tick.now[0] < T.PAGES_WALL_S
    line = run_line(capsys)
    assert line.endswith("pages, one every 60 s and at most 10 a run: 10 read, 0 failed, 758 due (stopped: count; "
                         "about 12 days to the end at 10 every 3.5 hours); 12 requests")
    values = [v for v in T.read_detail(page("144777"), "144777").values() if len(v.strip()) > 4]
    assert values and not any(v in line for v in values)          # the line never carries a page's value
    h.seen.clear()
    asked.clear()
    rc, d = run(tmp_path, "2026-12-26T21:00:00Z")        # the next run past the page clock: ten more, the first at once
    assert len(h.pages()) == 10 and d["meta"]["pages"]["left"] == 748 and asked[0] == tick.now[0] - 9 * 62 - 2
    assert [b - a for a, b in zip(asked, asked[1:])] == [62.0] * 9


def test_no_page_is_asked_whose_minute_would_end_past_the_pages_time(tmp_path, monkeypatch, tick):
    monkeypatch.setattr(T, "PAGES_WALL_S", 3 * 60 + T.PAUSE_S)   # room for three minutes after the list's CSV
    h = Host(monkeypatch)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and len(h.pages()) == 3 and m["read"] == 3 and m["stopped"] == "time"
    assert tick.now[0] == T.PAUSE_S + 3 * 60                     # no fourth minute was waited


def test_a_challenge_on_the_fourth_page_switches_the_pages_off_until_the_source_file_turns_them_on(
        tmp_path, monkeypatch, tick, capsys):
    asked, challenge = [], [4]

    def answer(cid):
        asked.append(tick.now[0])
        if challenge and len(asked) == challenge[0]:   # AWS WAF's answer, as the runner met it on 2026-12-26
            return Resp(b"", 202, {"x-amzn-waf-action": "challenge"}, url=FINAL_PAGE.format(cid=cid))
        return None
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    fourth = h.pages()[3]
    assert rc == 0 and len(h.pages()) == 4 and m["read"] == 3 and m["failed"] == {"challenge": 1}
    assert m["stopped"] == m["wait"] == m["wait_reason"] == "challenge" and m["wait_until"] == "2026-12-27T16:00:00Z"
    assert [b - a for a, b in zip(asked, asked[1:])] == [60.0] * 3
    assert run_line(capsys).endswith("3 read, 1 failed, 764 due (stopped: challenge; off since 2026-12-26T16:00:00Z "
                                     "(challenge; the source file turns them on)); 6 requests")
    assert state(tmp_path)["pages_off"] == {"at": AT, "reason": "challenge"}
    c = state(tmp_path)["complaints"][fourth]
    assert "page" not in c and c["page_failure"] == {"kind": "challenge", "at": AT, "count": 1}
    for at in ("2026-12-26T17:00:00Z", "2026-12-27T15:00:00Z"):  # within the day: no page (the list read at 15:00)
        h.seen.clear()
        rc, d = run(tmp_path, at)
        assert rc == 0 and h.pages() == []
    assert run_line(capsys).endswith("(off since 2026-12-26T16:00:00Z (challenge; the source file turns them on)); "
                                     "2 requests")
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-27T15:30:00Z")        # the list not due, the pages off: nothing asked
    assert rc == 0 and h.seen == [] and run_line(capsys).endswith(
        "the next read after 20 hours; pages: off since 2026-12-26T16:00:00Z (challenge; the source file turns them on)")
    challenge.clear()
    asked.clear()
    for at in ("2026-12-27T17:00:00Z", "2026-12-29T17:00:00Z"):    # a day on, and two: still off, nothing by itself
        h.seen.clear()
        rc, d = run(tmp_path, at)
        assert rc == 0 and h.pages() == []
    # a person turns them on in the source file, with a time after the switch-off: ten pages, the fourth first
    monkeypatch.setattr(T, "page_setting", lambda path=None: {"per_run": T.PAGES_PER_RUN,
                                                              "on_from": "2026-12-30T00:00:00Z"})
    asked.clear()
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-30T17:00:00Z")
    m = d["meta"]["pages"]
    assert rc == 0 and h.pages()[0] == fourth and len(h.pages()) == 10 and m["read"] == 10
    assert [b - a for a, b in zip(asked, asked[1:])] == [60.0] * 9 and m["stopped"] == "count" and m["wait"] is None
    assert "page_failure" not in state(tmp_path)["complaints"][fourth]
    assert run_line(capsys).endswith("10 read, 0 failed, 755 due (stopped: count; about 12 days to the end at 10 "
                                     "every 3.5 hours); 12 requests")


# ---------------------------------------------------------------- failed pages

def _first_due() -> str:
    return NEWEST[0]


@pytest.mark.parametrize("answer, kind", [
    (lambda cid: HF.BotCheck("bot check at dataviewers.tdec.tn.gov"), "challenge"),
    (lambda cid: Resp(b"", 202, {"x-amzn-waf-action": "challenge"}, url=FINAL_PAGE.format(cid=cid)), "challenge"),
    (lambda cid: Resp(b"", 202, url=FINAL_PAGE.format(cid=cid)), "challenge"),
    (lambda cid: HF.ProxyFetchError("HTTP 202 at dataviewers.tdec.tn.gov"), "challenge"),
])
def test_a_challenge_ends_the_runs_pages_at_once_with_no_other_route(tmp_path, monkeypatch, answer, kind):
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and h.pages() == [_first_due()] and m["failed"] == {kind: 1} and m["stopped"] == "challenge"
    c = state(tmp_path)["complaints"][_first_due()]
    assert "page" not in c and c["page_failure"]["kind"] == "challenge" and c["page_failure"]["count"] == 1


SIGN_IN = (b'<!DOCTYPE html><html><head><title>Sign In</title></head><body><form>'
           b'<input type="text" name="P9999_USERNAME"><input type="password" name="P9999_PASSWORD"></form></body></html>')


def _refused_after_a_bot_check(cid):
    HF._note_barrier(T.SOURCE_ID, "bot check at dataviewers.tdec.tn.gov")      # a tier the transport tried
    return Resp(b"", 403, url=FINAL_PAGE.format(cid=cid))


@pytest.mark.parametrize("answer, reason, asked", [
    (lambda cid: HF.BotCheck("bot check at dataviewers.tdec.tn.gov"), "challenge", 1),
    (lambda cid: Resp(b"", 202, {"x-amzn-waf-action": "challenge"}, url=FINAL_PAGE.format(cid=cid)), "challenge", 1),
    (_refused_after_a_bot_check, "challenge", 1),
    (lambda cid: Resp(SIGN_IN, url=FINAL_PAGE.format(cid=cid)), "sign-in", 1),
    (lambda cid: Resp(page(cid).encode(), url=BASE + "f?p=2005:LOGIN_DESKTOP:5000000000002"), "sign-in", 1),
    (lambda cid: Resp(b"", 403, url=FINAL_PAGE.format(cid=cid)), "refused", 1),
    (lambda cid: requests.ConnectionError("no connection"), "failures", 3),
    (lambda cid: Resp(page(cid)[:3000].encode(), url=FINAL_PAGE.format(cid=cid)), "failures", 3),
])
def test_after_a_challenge_a_sign_in_a_refusal_or_three_failures_no_page_is_asked_for_a_day(tmp_path, monkeypatch,
                                                                                             answer, reason, asked):
    # a challenge switches the pages off for good (test_a_challenge_on_the_fourth_page...); the others wait a day
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and len(h.pages()) == asked and m["stopped"] == reason and m["read"] == 0
    assert m["wait"] == m["wait_reason"] == reason and m["wait_until"] == "2026-12-27T16:00:00Z"
    assert reason in T.WAIT_REASONS
    s = state(tmp_path)
    assert s["pages_wait_until"] == "2026-12-27T16:00:00Z" and s["pages_wait_reason"] == reason
    for at in ("2026-12-26T17:00:00Z", "2026-12-26T18:00:00Z"):     # the next two hourly runs ask nothing
        h.seen.clear()
        rc, _ = run(tmp_path, at)
        assert rc == 0 and h.seen == []
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-27T15:00:00Z")                  # the list's daily read, still within the day
    pg = d["meta"]["pages"]
    assert rc == 0 and h.pages() == [] and d["meta"]["list_read"] is True
    assert pg.get("stopped") == reason or (reason == "challenge" and pg["off"]["reason"] == "challenge")
    h.answer, h.seen = None, []
    rc, d = run(tmp_path, "2026-12-27T17:00:00Z")                  # a day later
    m = d["meta"]["pages"]
    if reason == "challenge":                                     # a challenge: off for good, nothing asked
        assert h.pages() == [] and m["off"]["reason"] == "challenge" and s["pages_off"]["reason"] == "challenge"
        assert state(tmp_path)["pages_off"]["reason"] == "challenge"
    else:                                                          # the others: asked again after the day
        assert len(h.pages()) == 4 and m["read"] == 4 and m["wait"] is None and m["wait_reason"] == reason
        assert "pages_off" not in state(tmp_path)


def _host_error_after_a_bot_check(cid):
    HF._note_barrier(T.SOURCE_ID, "bot check at dataviewers.tdec.tn.gov")
    return Resp(b"", 503, url=FINAL_PAGE.format(cid=cid))


@pytest.mark.parametrize("answer, kind", [
    (lambda cid: Resp(SIGN_IN, url=FINAL_PAGE.format(cid=cid)), "sign-in"),
    (_refused_after_a_bot_check, "challenge"),
    (_host_error_after_a_bot_check, "challenge"),
])
def test_a_sign_in_page_or_a_bot_check_noted_before_a_refusal_ends_the_pages_at_once(tmp_path, monkeypatch, answer,
                                                                                     kind):
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    assert h.pages() == [NEWEST[0]] and d["meta"]["pages"]["failed"] == {kind: 1}
    assert state(tmp_path)["complaints"][NEWEST[0]]["page_failure"] == {"kind": kind, "at": AT, "count": 1}


def test_a_refusal_with_no_bot_check_noted_is_a_refusal_and_ends_the_runs_pages_at_once(tmp_path, monkeypatch):
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", 403, url=FINAL_PAGE.format(cid=cid))
             if len(h.pages()) == 1 else None)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert m["failed"] == {"refused": 1} and m["read"] == 0 and m["stopped"] == "refused" and m["wait"] == "refused"
    assert len(h.pages()) == 1 and state(tmp_path)["pages_wait_reason"] == "refused"


@pytest.mark.parametrize("status", [401, 403, 429, "HTTP 403 at", "HTTP 429 at"])
def test_a_refusal_after_pages_were_read_ends_the_runs_pages_and_waits_a_day(tmp_path, monkeypatch, status):
    def answer(cid):
        if len(h.pages()) != 3:
            return None
        if isinstance(status, str):                     # the transport's fixed words for the status it ended on
            return HF.ProxyFetchError(f"{status} dataviewers.tdec.tn.gov")
        return Resp(b"", status, url=FINAL_PAGE.format(cid=cid))
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert len(h.pages()) == 3 and m["read"] == 2 and m["failed"] == {"refused": 1} and m["stopped"] == "refused"
    assert m["wait"] == "refused" and state(tmp_path)["pages_wait_until"] == "2026-12-27T16:00:00Z"
    for at in ("2026-12-26T17:00:00Z", "2026-12-26T18:00:00Z"):
        h.seen.clear()
        run(tmp_path, at)
        assert h.seen == []


@pytest.mark.parametrize("answer, kind", [
    (lambda cid: Resp(b"", 500, url=FINAL_PAGE.format(cid=cid)), "host error"),
    (lambda cid: Resp(b"", 502, url=FINAL_PAGE.format(cid=cid)), "host error"),
    (lambda cid: Resp(b"", 503, url=FINAL_PAGE.format(cid=cid)), "host error"),
    (lambda cid: Resp(b"", 504, url=FINAL_PAGE.format(cid=cid)), "host error"),
    (lambda cid: HF.ProxyFetchError("HTTP 503 at dataviewers.tdec.tn.gov"), "host error"),
    # an answer the transport cut short: a 200 cut mid-body, and a pinned session's redirect then a lost connection
    (lambda cid: HF.ProxyFetchError("HTTP 200 at dataviewers.tdec.tn.gov; incomplete response"), "incomplete"),
    (lambda cid: HF.ProxyFetchError("HTTP 302 at dataviewers.tdec.tn.gov"), "incomplete"),
])
def test_a_host_error_or_an_answer_cut_short_ends_the_runs_pages_with_no_days_wait(tmp_path, monkeypatch, answer,
                                                                                  kind):
    once = [True]                                        # the third page asked in the first run only

    def first_run_third(cid):
        if once and len(h.pages()) == 3:
            once.clear()
            return answer(cid)
        return None
    h = Host(monkeypatch, answer=first_run_third)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    third = h.pages()[2]
    assert rc == 0 and len(h.pages()) == 3 and m["read"] == 2 and m["failed"] == {kind: 1} and m["stopped"] == kind
    assert m["wait"] is None and m["wait_until"] is None and "pages_wait_until" not in state(tmp_path)
    assert state(tmp_path)["complaints"][third]["page_failure"] == {"kind": kind, "at": AT, "count": 1}
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-26T21:00:00Z")        # past the page clock: pages again; that page after a day
    assert rc == 0 and len(h.pages()) == 4 and third not in h.pages() and d["meta"]["pages"]["read"] == 4


@pytest.mark.parametrize("status, kind", [(404, "not found"), (410, "not found"), (400, "other status"),
                                          (204, "other status")])
def test_a_page_not_found_or_another_status_counts_toward_three_in_a_row_with_no_stop_of_its_own(
        tmp_path, monkeypatch, status, kind):
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", status, url=FINAL_PAGE.format(cid=cid))
             if len(h.pages()) == 2 else None)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert len(h.pages()) == 4 and m["read"] == 3 and m["failed"] == {kind: 1} and m["stopped"] == "count"
    assert m["wait"] is None and "pages_wait_until" not in state(tmp_path)


@pytest.mark.parametrize("bot", ["raised", "noted before a refusal"])
def test_a_list_read_that_meets_a_bot_check_asks_no_page_for_a_day(tmp_path, monkeypatch, bot):
    Host(monkeypatch)
    run(tmp_path)
    seen = []

    def get(url, **kw):
        seen.append(url)
        if bot == "raised":
            raise HF.BotCheck("bot check at dataviewers.tdec.tn.gov")
        HF._note_barrier(T.SOURCE_ID, "bot check at dataviewers.tdec.tn.gov")
        return Resp(b"", 403, url=url)
    monkeypatch.setattr(T, "http_get", get)
    rc, d = run(tmp_path, "2026-12-27T17:00:00Z")
    assert rc == 1 and len(seen) == 1 and ":34250" in seen[0] and d["meta"]["pages"]["asked"] == 0
    assert d["meta"]["pages"]["wait_reason"] == "challenge" and d["meta"]["pages"]["wait_until"] == \
        "2026-12-28T17:00:00Z"
    h = Host(monkeypatch)
    rc, d = run(tmp_path, "2026-12-27T18:00:00Z")                  # the list is read again; no page within the day
    assert rc == 0 and h.pages() == [] and d["meta"]["list_read"] is True


@pytest.mark.parametrize("answer, kind", [
    (lambda cid: Resp(b"", 404, url=FINAL_PAGE.format(cid=cid)), "not found"),
    (lambda cid: Resp(b"", 405, url=FINAL_PAGE.format(cid=cid)), "other status"),
    (lambda cid: requests.ConnectionError("no connection"), "failed"),
    (lambda cid: Resp(page(cid).encode(), url=BASE + "f?p=2005:1:5000000000002"), "elsewhere"),
    (lambda cid: Resp(page("990009").encode(), url=FINAL_PAGE.format(cid=cid)), "elsewhere"),
    (lambda cid: Resp(page(cid)[:3000].encode(), url=FINAL_PAGE.format(cid=cid)), "short"),
    (lambda cid: Resp(page(cid, drop=["P34251_COMMENTS"]).encode(), url=FINAL_PAGE.format(cid=cid)), "re-laid out"),
    (lambda cid: Resp(b"\xff\xfe" + b"x" * 100, url=FINAL_PAGE.format(cid=cid)), "not text"),
    (lambda cid: Resp(b"x" * (T.MAX_DETAIL_BYTES + 1), url=FINAL_PAGE.format(cid=cid)), "too large"),
    (lambda cid: Resp(b"x", headers={"Content-Length": str(T.MAX_DETAIL_BYTES + 1)},
                      url=FINAL_PAGE.format(cid=cid)), "too large"),
])
def test_a_failed_page_is_counted_kept_unread_and_three_in_a_row_end_the_runs_pages(tmp_path, monkeypatch, answer,
                                                                                     kind):
    h = Host(monkeypatch, answer=answer)
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and d["ok"] is True and len(h.pages()) == T.STOP_AFTER and m["failed"] == {kind: T.STOP_AFTER}
    assert m["stopped"] == "failures" and m["read"] == 0 and m["failing"] == T.STOP_AFTER
    assert all("page" not in c for c in state(tmp_path)["complaints"].values())
    assert all(r["farm"]["record_kind"] == "complaint" and "page" not in r["raw"] for r in d["records"])


def test_a_re_laid_out_page_names_its_missing_items_in_meta(tmp_path, monkeypatch):
    Host(monkeypatch, answer=lambda cid: Resp(page(cid, drop=["P34251_PHOTOS", "P34251_STATUS"]).encode(),
                                              url=FINAL_PAGE.format(cid=cid)))
    rc, d = run(tmp_path)
    assert d["meta"]["pages"]["items_missing"] == {"P34251_STATUS": 3, "P34251_PHOTOS": 3}


def test_a_failed_page_is_tried_again_after_a_day_and_after_three_failures_once_a_week(tmp_path, monkeypatch):
    bad = {_first_due()}
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", 500, url=FINAL_PAGE.format(cid=cid)) if cid in bad else None)
    run(tmp_path)
    assert h.pages()[0] == _first_due() and state(tmp_path)["complaints"][_first_due()]["page_failure"]["count"] == 1
    for at, asked in (("2026-12-27T10:00:00Z", False), ("2026-12-27T17:00:00Z", True),
                      ("2026-12-28T17:00:00Z", True), ("2026-12-29T17:00:00Z", False),
                      ("2027-01-04T17:00:00Z", True)):
        h.seen.clear()
        run(tmp_path, at)
        assert (_first_due() in h.pages()) is asked, at
    bad.clear()
    h.seen.clear()
    run(tmp_path, "2027-01-11T17:00:00Z")
    c = state(tmp_path)["complaints"][_first_due()]
    assert c["page"]["read_at"] == "2027-01-11T17:00:00Z" and "page_failure" not in c


def test_a_re_read_that_fails_keeps_the_saved_page(tmp_path, monkeypatch):
    fail = []
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", 503, url=FINAL_PAGE.format(cid=cid)) if fail else None)
    run(tmp_path)
    before = state(tmp_path)["complaints"]["144777"]["page"]
    fail.append(1)
    h.window_csv = h.window_csv.replace(b",Referred to other Agency,21-DEC-2026", b",Closed,21-DEC-2026", 1)
    rc, d = run(tmp_path, "2026-12-27T17:00:00Z")
    c = state(tmp_path)["complaints"]["144777"]
    assert c["page"] == before and c["page_failure"]["kind"] == "host error"
    assert by_id(d)["144777"]["raw"]["page"]["read_at"] == AT


# ---------------------------------------------------------------- the residential tier

def test_a_page_the_residential_tier_carried_ends_the_runs_pages_with_no_days_wait(tmp_path, monkeypatch):
    h = Host(monkeypatch, route=lambda url: "proxy-residential" if ":34251:" in url else "proxy-isp")
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert h.pages() == [NEWEST[0]] and m["read"] == 1 and m["stopped"] == "residential"
    assert m["route"] == "proxy-residential" and m["wait_until"] is None and m["wait"] is None
    assert d["meta"]["fetch_route"] == "proxy-residential" and "pages_wait_until" not in state(tmp_path)
    h.seen.clear()
    h.route = "proxy-isp"
    rc, d = run(tmp_path, "2026-12-26T21:00:00Z")        # the next run past the page clock asks pages again
    assert rc == 0 and len(h.pages()) == 4


def test_a_list_read_through_the_residential_tier_asks_no_page_that_run_only(tmp_path, monkeypatch):
    h = Host(monkeypatch, route="proxy-residential")
    rc, d = run(tmp_path)
    m = d["meta"]["pages"]
    assert rc == 0 and h.pages() == [] and m["stopped"] == "residential" and m["asked"] == 0 and m["left"] == 768
    assert m["wait"] is None and "pages_wait_until" not in state(tmp_path)
    h.seen.clear()
    h.route = "proxy-isp"
    rc, d = run(tmp_path, "2026-12-26T17:00:00Z")        # the next hourly run: the pages are free
    assert rc == 0 and len(h.pages()) == 4 and d["meta"]["pages"]["read"] == 4


def test_a_list_read_through_the_isp_tier_holds_no_page(tmp_path, monkeypatch):
    h = Host(monkeypatch, route="proxy-isp")
    rc, d = run(tmp_path)
    assert rc == 0 and len(h.pages()) == 4 and d["meta"]["pages"]["stopped"] == "count"


def test_a_page_deferred_by_the_residential_tier_ends_the_runs_pages_with_no_wait_or_failure(tmp_path, monkeypatch):
    h = Host(monkeypatch, answer=lambda cid: HF.Deferred("not read this run at dataviewers.tdec.tn.gov"))
    rc, d = run(tmp_path)
    assert h.pages() == [NEWEST[0]] and d["meta"]["pages"]["stopped"] == "residential"
    assert "page_failure" not in state(tmp_path)["complaints"][NEWEST[0]] and "pages_wait_until" not in state(tmp_path)


# ---------------------------------------------------------------- the wait and the saved state

def test_the_wait_is_kept_in_the_saved_state_and_a_run_without_it_stops_at_the_first_challenge(tmp_path, monkeypatch):
    challenge = lambda cid: Resp(b"", 202, {"x-amzn-waf-action": "challenge"},  # noqa: E731
                                 url=FINAL_PAGE.format(cid=cid))
    h = Host(monkeypatch)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 0)
    run(tmp_path)                                        # the list, read in its own run
    monkeypatch.setattr(T, "PAGES_PER_RUN", 4)
    before = (tmp_path / "s.json").read_text()
    h.answer = challenge
    run(tmp_path, "2026-12-26T17:00:00Z")
    assert state(tmp_path)["pages_wait_until"] == "2026-12-27T17:00:00Z"
    h.seen.clear()
    run(tmp_path, "2026-12-26T18:00:00Z")                # the saved state keeps the wait: nothing asked
    assert h.seen == []
    (tmp_path / "s.json").write_text(before)             # a refresh that failed saved no state
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-26T18:00:00Z")        # one page again, and the first challenge stops it
    assert len(h.pages()) == 1 and d["meta"]["pages"]["stopped"] == "challenge"


def test_the_isp_route_is_the_feeds_route(tmp_path, monkeypatch):
    Host(monkeypatch, route="proxy-isp")
    rc, d = run(tmp_path)
    assert d["meta"]["fetch_route"] == "proxy-isp" and d["meta"]["pages"]["route"] == "proxy-isp"
    assert d["meta"]["pages"]["read"] == 4


# ---------------------------------------------------------------- the one route, through the shared transport

TDEC_COOKIE = "ORA_WWV_APP_2005=ORA_WWV-synthetic"


class TdecPages(requests.adapters.BaseAdapter):
    """dataviewers.tdec.tn.gov behind the shared transport as the runner met it: the runner's own address and the data
    centre refused with a plain 403; through the ISP tier a complaint's page opens its session (a redirect setting its
    cookie) and answers. The page asked challenge_at-th answers AWS WAF's challenge (an empty 202); with isp_refuses
    the ISP tier refuses too. Every request is kept: (route, address, cookie, the run's clock)."""

    def __init__(self, clock, challenge_at=None, isp_refuses=False):
        self.calls, self.clock, self.asked = [], clock, 0
        self.challenge_at, self.isp_refuses = challenge_at, isp_refuses

    def send(self, request, **kwargs):
        proxy = str((kwargs.get("proxies") or {}).get("https"))
        through = "isp" if proxy.endswith(":18889") else "data centre" if proxy.endswith(":18888") else \
            "residential" if "p.webshare.io" in proxy else "direct"
        self.calls.append((through, request.url, request.headers.get("Cookie"), self.clock.now[0]))
        if through != "isp" or self.isp_refuses:
            return streamed(request, 403, PLAIN_403)
        cid = request.url.rsplit(":", 1)[1]
        if ":34251:::NO:" in request.url:                # the page's own address: the host opens its session
            self.asked += 1
            if self.asked == self.challenge_at:
                return streamed(request, 202, b"", {"x-amzn-waf-action": "challenge"})
            return streamed(request, 302, b"", {"Location": FINAL_PAGE.format(cid=cid),
                                                "Set-Cookie": TDEC_COOKIE + "; Path=/; Secure"})
        return streamed(request, 200, page(cid).encode(), {"Content-Type": "text/html; charset=utf-8"})

    def close(self):
        pass


@pytest.fixture
def transport(http, monkeypatch, tmp_path, tick):
    """The shared transport with its data-centre and ISP proxies, and a residential plan that allows the host (as
    data/residential-proxy-hosts.json does): the pages must not use it. The list is read first, by the fake Host."""
    h, proxies = http
    proxies.residential_login = ("synthbase", "synth-res-pass")
    hosts = tmp_path / "hosts.json"
    hosts.write_text(json.dumps({"hosts": {T.HOST: {"reason": "an APEX report refused by both tiers (synthetic)",
                                                    "session": True, "min_interval_hours": 24}}}))
    monkeypatch.setattr(h, "RESIDENTIAL_HOSTS", hosts)
    monkeypatch.setattr(h.ProxyState, "_webshare_today", lambda self: 0)
    monkeypatch.setattr(h, "_announced_here", set())
    h._hosts_cache.clear()
    monkeypatch.setattr(T.time, "sleep", tick.sleep)    # the transport's fixture set its own
    Host(monkeypatch)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 0)
    run(tmp_path)                                        # the list, read in its own run
    monkeypatch.setattr(T, "PAGES_PER_RUN", PER_RUN)
    monkeypatch.setattr(T, "http_get", common.http_get)
    return h


def run_through(tmp_path, monkeypatch, adapter, at):
    monkeypatch.setattr(requests.Session, "get_adapter", lambda self, url: adapter)

    def session():
        s = requests.Session()
        s.trust_env = False
        return s
    out = tmp_path / "out.json"
    rc = T.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir",
                 str(tmp_path / "raw"), "--with-pages"], get_session=session)
    return rc, json.loads(out.read_text())


def test_the_pages_keep_to_the_isp_session_and_after_a_challenge_no_other_tier_or_route_is_tried(
        tmp_path, monkeypatch, transport, tick, capsys):
    h = transport
    adapter = TdecPages(tick, challenge_at=4)
    rc, d = run_through(tmp_path, monkeypatch, adapter, "2026-12-26T17:00:00Z")
    m = d["meta"]["pages"]
    assert rc == 0 and m["read"] == 3 and m["failed"] == {"challenge": 1} and m["stopped"] == "challenge"
    assert m["wait_until"] == "2026-12-27T17:00:00Z" and m["route"] == d["meta"]["fetch_route"] == "proxy-isp"
    first, second = (T.DETAIL_URL.format(cid=c) for c in NEWEST)
    calls = [(through, url) for through, url, cookie, t in adapter.calls]
    # the first page: the runner's address and the data centre refused, the ISP opened the session
    assert calls[:4] == [("direct", first), ("data centre", first), ("isp", first),
                         ("isp", FINAL_PAGE.format(cid=NEWEST[0]))]
    # every later page straight to that ISP exit with its cookie; the fourth met the challenge, and nothing followed
    assert [through for through, url in calls[4:]] == ["isp"] * 5 and len(calls) == 9
    assert all(cookie == TDEC_COOKIE for through, url, cookie, t in adapter.calls[4:])
    assert calls[4] == ("isp", second) and calls[-1][1].startswith(T.BASE + "f?p=2005:34251:::NO:")
    asked = [t for through, url, cookie, t in adapter.calls if ":34251:::NO:" in url and through != "direct"
             and through != "data centre"]
    assert [b - a for a, b in zip(asked, asked[1:])] == [60.0] * 3       # a minute apart through the transport
    assert not any(through == "residential" for through, *rest in adapter.calls)
    assert not (h.RESIDENTIAL_DIR / "ledger.json").exists()
    out = capsys.readouterr().out
    assert "fallback: dataviewers.tdec.tn.gov session; proxy-isp bot check; ended unread" in out
    adapter.calls.clear()
    rc, d = run_through(tmp_path, monkeypatch, adapter, "2026-12-27T10:00:00Z")   # within the day: nothing asked
    assert rc == 0 and adapter.calls == []


def test_a_page_both_proxy_tiers_refuse_is_never_read_through_the_residential_tier(tmp_path, monkeypatch, transport,
                                                                                  tick, capsys):
    h = transport
    adapter = TdecPages(tick, isp_refuses=True)
    rc, d = run_through(tmp_path, monkeypatch, adapter, "2026-12-26T17:00:00Z")
    m = d["meta"]["pages"]
    first = T.DETAIL_URL.format(cid=NEWEST[0])
    assert [(through, url) for through, url, *rest in adapter.calls] == [("direct", first), ("data centre", first),
                                                                         ("isp", first)]
    assert rc == 0 and m["failed"] == {"refused": 1} and m["stopped"] == m["wait"] == "refused" and m["read"] == 0
    assert not (h.RESIDENTIAL_DIR / "ledger.json").exists()
    assert h._state.refused(T.HOST) is None             # no verdict on the host: its other readers keep every tier
    assert ("fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; ended unread"
            in capsys.readouterr().out)


# ---------------------------------------------------------------- step 1 changes no record

# what a computed reading would leave in a record, its meta or the state (page_reading's keys and words)
READING_KEYS = ("kind_from_page", "water_from_page", "case_from_page", "agency_records_from_page_by_year",
                "hedged_words", "agency_record")
AGENCY_PAGE = "We found that over the weekend a waste lagoon had overflowed into Example Creek."


def test_step_one_changes_no_records_kind_or_water(tmp_path, monkeypatch):
    agency = page(comments=AGENCY_PAGE)
    h = Host(monkeypatch)
    monkeypatch.setattr(T, "PAGES_PER_RUN", 0)
    run(tmp_path)
    before = by_id(json.loads((tmp_path / "out.json").read_text()))
    monkeypatch.setattr(T, "PAGES_PER_RUN", 1000)
    h.answer = lambda cid: Resp(agency.replace('value="990001"', f'value="{cid}"').encode(),
                                url=FINAL_PAGE.format(cid=cid))
    rc, d = run(tmp_path, "2026-12-26T17:00:00Z")
    after = by_id(d)
    assert d["meta"]["pages"]["read"] == 768 and d["meta"]["agency_records"] == 0
    assert T.page_reading(T.read_detail(page("1", comments=AGENCY_PAGE), "1"), "Columbia")[0]["record_kind"] == \
        "agency_record"                                   # what the pages' words would give, were it computed
    for cid, r in after.items():
        assert r["farm"] == before[cid]["farm"] and r["farm"]["record_kind"] == "complaint"
        assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None
        assert r["status"] == before[cid]["status"] == "unknown"
        assert r["raw"]["page"]["comments"] == AGENCY_PAGE
        rest = {k: v for k, v in r["raw"].items() if k != "page"}
        assert rest == before[cid]["raw"]


def test_no_record_meta_or_state_carries_a_computed_reading(tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("step 1 computes no kind or water")
    for name in ("page_reading", "first_person", "agency_of"):
        monkeypatch.setattr(T, name, never)
    for name in ("who_speaks", "water_reached_own", "staff_finding"):
        monkeypatch.setattr(T.S, name, never)
    Host(monkeypatch, answer=lambda cid: Resp(page(cid, comments=AGENCY_PAGE).encode(),
                                              url=FINAL_PAGE.format(cid=cid)))
    rc, d = run(tmp_path)
    assert rc == 0 and d["meta"]["pages"]["read"] == 4
    st = state(tmp_path)
    for blob in [json.dumps(d["meta"]), json.dumps(st)] + [json.dumps(r) for r in d["records"]]:
        assert not any(f'"{k}"' in blob for k in READING_KEYS)       # as a key or a value
    for r in d["records"]:
        page_words = r["raw"].get("page", {}).get("comments") or ""
        text = json.dumps({**r, "raw": {k: v for k, v in r["raw"].items() if k != "page"}})
        assert "Example Creek" not in text and "TDEC's own words" not in text and "staff saw or found" not in text
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
        assert set(r["raw"].get("page", {})) <= {"url", "read_at", *(key for _, key, *_ in T.ITEMS)}
        assert page_words in ("", AGENCY_PAGE)
    saved = [c["page"] for c in st["complaints"].values() if c.get("page")]
    assert len(saved) == 4 and all(set(p) == {"read_at", "status_at_read", "fields"} for p in saved)


def test_offline_saved_pages_replay_into_raw(tmp_path):
    out, st = tmp_path / "o.json", tmp_path / "s.json"
    T.main(["--at", AT, "--state", str(st), "--out", str(out), "--page-file", str(LIST / "page-ag.html"),
            "--csv-file", str(LIST / "complaints.csv")])
    saved = tmp_path / "p.html"
    saved.write_text(page("142154"), encoding="utf-8")
    rc = T.main(["--at", "2026-12-26T17:00:00Z", "--state", str(st), "--out", str(out), "--complaint-page",
                 f"142154={saved}"])
    d = json.loads(out.read_text())
    r = by_id(d)["142154"]
    assert rc == 0 and d["meta"]["requests"] == 0 and d["meta"]["pages"]["read"] == 1
    assert r["raw"]["page"]["how_received"] == "Telephone" and r["farm"]["record_kind"] == "complaint"


# ---------------------------------------------------------------- the kind and the water (the shared functions)

def reading(comments: str, efo: str = "Columbia", status: str = "Example Status", referred: str = "") -> tuple:
    k, w = T.page_reading({"P34251_COMMENTS": comments, "P34251_STATUS": status, "P34251_REFERRED_TO": referred},
                          efo)
    return k["record_kind"], k["case"], w["water_reached"], w.get("waterbody_text")


@pytest.mark.parametrize("comments, expected", [
    # TDEC's staff in the first person: TDEC's finding
    ("We found that over the weekend a waste lagoon had overflowed.", ("agency_record", "agency", "not stated", None)),
    ("Upon arrival, I observed manure flowing into Example Creek from the lagoon.",
     ("agency_record", "agency", "yes", "Example Creek")),
    # another person's account, a water named on it: a complaint, no yes
    ("Complainant states manure is running into Example Creek from the dairy.",
     ("complaint", "other", "not stated", None)),
    ("Mr. Example observed manure flowing into Example Creek.", ("complaint", "other", "not stated", None)),
    # the complainant's own words in the first person, told after a colon: theirs
    ("Complainant stated the following:\nWe see manure in our creek every week.\nIt comes from the dairy.",
     ("complaint", "other", "not stated", None)),
    # the division and its field office
    ("The Division observed a discharge of manure to Example Creek.",
     ("agency_record", "agency", "yes", "Example Creek")),
    ("Columbia EFO staff observed manure entering Example Creek.", ("agency_record", "agency", "yes", "Example Creek")),
    # the responsible party's own report
    ("The owner called to report that the lagoon overflowed into the field.",
     ("agency_record", "party", "not stated", None)),
    # TDEC's own denial is a no; what it did not find settles nothing
    ("We confirmed that manure did not reach Example Creek.", ("complaint", None, "no", None)),
    ("We found no evidence that manure reached Example Creek.", ("complaint", None, "not stated", None)),
    # a page with no comments says nothing
    ("", ("complaint", None, "not stated", None)),
])
def test_the_kind_and_the_water_come_from_the_shared_functions(comments, expected):
    assert reading(comments) == expected


@pytest.mark.parametrize("office", T.EFOS)
@pytest.mark.parametrize("efo", ["Jackson", "Columbia", "", None])
def test_every_field_office_of_tdec_is_tdecs_own_on_every_complaint(office, efo):
    assert reading(f"{office} EFO staff observed manure entering Example Creek.", efo=efo) == \
        ("agency_record", "agency", "yes", "Example Creek")


def test_the_eight_field_offices_are_named_as_the_list_writes_them():
    assert T.EFOS == ("Chattanooga", "Columbia", "Cookeville", "Jackson", "Johnson City", "Knoxville", "Memphis",
                      "Nashville")
    listed = {r["EFO"].strip() for r in list_rows() if r["EFO"].strip()}
    assert listed == set(T.EFOS)
    for e in T.EFOS:
        assert {f"{e} EFO", f"{e} Environmental Field Office", f"{e} Field Office"} <= set(T.AGENCY)
    assert T.agency_of("Jackson") == T.AGENCY and T.agency_of(None) == T.AGENCY
    assert T.agency_of("Example Office")[-3:] == ("Example Office EFO", "Example Office Environmental Field Office",
                                                  "Example Office Field Office")


def test_a_notice_of_violation_in_the_status_alone_states_no_release():
    assert reading("Complainant states manure is running into Example Creek.", status="NOV") == \
        ("complaint", "other", "not stated", None)
    assert reading("We found that the waste lagoon had overflowed into Example Creek.", status="NOV") == \
        ("agency_record", "agency", "yes", "Example Creek")


def test_only_first_person_sentences_of_tdecs_own_are_own():
    text = ("Anonymous caller reported hog waste in Example Branch. We investigated and found the lagoon full.\n"
            "Complainant stated the following:\nWe see manure in our creek.")
    assert T.first_person(text) == ["We investigated and found the lagoon full"]


def test_the_kind_quotes_the_deciding_words_and_the_water_its_sentences_with_no_wording_of_its_own():
    k, w = T.page_reading({"P34251_COMMENTS": "Upon arrival, I observed manure flowing into Example Creek."}, None)
    assert k == {"record_kind": "agency_record", "case": "agency",
                 "words": "Upon arrival, I observed manure flowing into Example Creek"}
    assert w == {"water_reached": "yes", "words": "Upon arrival, I observed manure flowing into Example Creek",
                 "waterbody_text": "Example Creek"}
    assert not hasattr(T, "KIND_BASIS") and not hasattr(T, "WATER_BASIS")


def test_the_reading_is_a_pure_function_of_the_page_and_reads_a_published_raw_page_alike():
    fields = T.read_detail(page("142154", comments=AGENCY_PAGE, P34251_STATUS="NOV"), "142154")
    kept = json.loads(json.dumps(fields))
    first = T.page_reading(fields, "Columbia")
    assert T.page_reading(fields, "Columbia") == first and fields == kept
    published = json.loads(json.dumps(T.page_raw("142154", {"read_at": AT, "fields": fields})))
    again = T.fields_of_page(published)
    assert T.page_reading(again, "Columbia") == first
    assert again["P34251_CONCERNING_OTHER"] == "" and again["P34251_COMMENTS"] == AGENCY_PAGE
    assert "P34251_ROW_ID" not in again and set(again) == set(fields) - {"P34251_ROW_ID"}


def test_a_complaints_yes_is_not_stated_and_names_no_water(monkeypatch):
    monkeypatch.setattr(T.S, "who_speaks", lambda own, account, agency: ("other", "complainant"))
    k, w = T.page_reading({"P34251_COMMENTS": "We observed manure flowing into Example Creek."}, None)
    assert k["record_kind"] == "complaint" and w["water_reached"] == "not stated" and "waterbody_text" not in w
    assert w["hedged_words"] == "We observed manure flowing into Example Creek"


# ---------------------------------------------------------------- the files beside the reader

def test_the_feed_cap_is_above_the_run_limit():
    mk = (ROOT / "Makefile").read_text()
    cap = int(re.search(r"^export FEED_CAP_ingest_tn_tdec_complaints_animal_waste \?= (\d+)$", mk, re.M).group(1))
    assert cap == T.RUN_WALL_S + 60 and T.PAGES_WALL_S < T.RUN_WALL_S < cap


def test_the_source_file_names_what_the_pages_add():
    y = (ROOT / "data" / "sources" / f"{T.SOURCE_ID}.yaml").read_text()
    assert "page.comments" in y.splitlines()[0]
    assert "Each complaint's page adds how the complaint came in" in y


def test_the_fixture_carries_invented_contacts_only():
    t = (FIX / "complaint.html").read_text(encoding="utf-8")
    assert all(m.endswith("@example.org") for m in re.findall(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", t))
    assert all(m.startswith("(555)") for m in re.findall(r"\(\d{3}\)\s*\d{3}-\d{4}", t))
    assert not re.findall(r"2005(?::|&#x3A;)\d+(?::|&#x3A;)(?!4000000000001)\d{6,}", t)


# ---------------------------------------------------------------- the source file's setting (2026-12-28)

ON_FROM = "2026-12-28T19:50:49Z"       # the source file's pages_on_from


def test_the_source_file_turns_two_pages_on_after_the_switch_off_and_a_later_challenge_holds():
    got = _real_setting()
    assert got == {"per_run": 2, "on_from": ON_FROM}
    old = {"pages_off": {"at": "2026-12-28T01:46:39Z", "reason": "challenge"}}
    assert T.pages_switched_off(old, got) is None                     # the switch-off before it no longer holds
    for at in (ON_FROM, "2026-12-29T09:10:00Z"):                      # a challenge at or after it holds for good
        later = {"pages_off": {"at": at, "reason": "challenge"}}
        assert T.pages_switched_off(later, got) == later["pages_off"], at
    assert T.pages_not_yet(got, "2026-12-28T19:50:48Z") == ON_FROM     # no page before it
    assert T.pages_not_yet(got, ON_FROM) is None and T.pages_not_yet(got, "2026-12-29T02:00:00Z") is None
    assert T.pages_not_yet({"per_run": 2, "on_from": None}, AT) is None


def _two_runs(tmp_path, at=AT):
    out = tmp_path / "out.json"
    args = ["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir", str(tmp_path / "raw")]
    return args, out


def test_the_lists_run_asks_no_page_and_the_page_step_reads_no_list(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(T, "PAGES_PER_RUN", 2)
    h = Host(monkeypatch)
    args, out = _two_runs(tmp_path)
    assert T.main(args) == 0                                   # the list's run, among the modules
    assert h.pages() == [] and json.loads(out.read_text())["meta"]["list_read"] is True
    listed = len(h.seen)
    h.seen.clear()
    from ingest import tn_tdec_complaint_pages_step as step
    assert step.run(args[:]) == 0                              # the page step, after the generic feeds
    d = json.loads(out.read_text())
    assert len(h.pages()) == 2 and len(h.seen) == 2 and listed == 2     # two pages, no list request
    assert d["meta"]["pages"]["read"] == 2 and d["count"] == 768
    assert run_line(capsys).endswith("2 read, 0 failed, 766 due (stopped: count; about 56 days to the end at 2 every "
                                     "3.5 hours); 2 requests")


def test_the_page_step_runs_after_the_generic_feeds_in_the_makefile():
    mk = (Path(__file__).resolve().parents[2] / "Makefile").read_text()
    snaps = re.search(r"^INGEST_SNAPSHOTS = (.*)$", mk, re.M).group(1).split("#")[0].split()   # a comment is no module
    assert "tn_tdec_complaint_pages_step" in snaps
    body = mk[mk.index("\ningest:"):]
    assert body.index("ingest.generic $$g") < body.index("for m in $(INGEST_SNAPSHOTS)")


def test_after_a_challenge_the_page_step_asks_nothing_and_the_list_run_goes_on(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "PAGES_PER_RUN", 2)
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", 202, {"x-amzn-waf-action": "challenge"},
                                                  url=FINAL_PAGE.format(cid=cid)))
    args, out = _two_runs(tmp_path)
    T.main(args)
    from ingest import tn_tdec_complaint_pages_step as step
    step.run(args[:])
    assert state(tmp_path)["pages_off"]["reason"] == "challenge" and len(h.pages()) == 1
    h.seen.clear()
    later = ["--at", "2026-12-29T16:00:00Z"] + args[2:]
    step.run(later[:])
    assert h.pages() == []                                     # off for good: no further trial
    assert T.main(later) == 0 and json.loads(out.read_text())["meta"]["list_read"] is True


def test_page_setting_reads_the_file_and_refuses_what_is_not_a_count(tmp_path):
    f = tmp_path / "s.yaml"
    for text, want in (("pages_per_run: 10\npages_on_from: '2026-12-30T00:00:00Z'\n", (10, "2026-12-30T00:00:00Z")),
                       ("pages_per_run: 0\n", (0, None)), ("id: x\n", (0, None)), ("pages_per_run: -3\n", (0, None)),
                       ("pages_per_run: true\n", (0, None)), ("pages_per_run: '5'\n", (0, None)), (": [\n", (0, None))):
        f.write_text(text)
        got = _real_setting(f)
        assert (got["per_run"], got["on_from"]) == want, text
    assert _real_setting(tmp_path / "missing.yaml") == {"per_run": 0, "on_from": None}
    for text, want in (("- pages_per_run: 3\n", (0, None)), ("true\n", (0, None)),          # not a mapping
                       ("pages_per_run: 2\npages_on_from: 2026-12-28T02:00:00Z\n", (2, "2026-12-28T02:00:00Z")),
                       ("pages_per_run: 2\npages_on_from: '2026-12-28T02:00:00+02:00'\n", (2, "2026-12-28T00:00:00Z")),
                       ("pages_per_run: 2\npages_on_from: 2026-12-29\n", (2, "2026-12-29T00:00:00Z")),
                       ("pages_per_run: 2\npages_on_from: true\n", (2, None)),
                       ("pages_per_run: 2\npages_on_from: 'soon'\n", (2, None)),
                       ("pages_per_run: 0\npages_on_from: '0001-01-01T00:00:00+01:00'\n", (0, None))):
        f.write_text(text)
        got = _real_setting(f)
        assert (got["per_run"], got["on_from"]) == want, text


def test_the_switch_on_time_is_compared_as_a_time():
    off = {"pages_off": {"at": "2026-12-28T01:46:39Z", "reason": "challenge"}}
    for on, held in (("2026-12-28T02:00:00Z", False), ("2026-12-28T02:00:00+02:00", True),
                     ("2026-12-28T01:46:39Z", True), (None, True), ("2026-12-28T01:46:39.500Z", False),
                     ("0001-01-01T00:00:00+01:00", True)):
        assert (T.pages_switched_off(off, {"per_run": 3, "on_from": on}) is not None) is held, on


def test_an_older_states_day_wait_for_a_challenge_counts_as_switched_off():
    old = {"pages_wait_until": "2026-12-29T01:46:39Z", "pages_wait_reason": "challenge"}
    off = T.pages_switched_off(old, {"per_run": 10, "on_from": None})
    assert off == {"at": "2026-12-28T01:46:39Z", "reason": "challenge"}
    assert T.pages_switched_off(old, {"per_run": 10, "on_from": "2026-12-28T02:00:00Z"}) is None
    assert T.pages_switched_off({"pages_wait_until": "2026-12-29T01:00:00Z", "pages_wait_reason": "refused"},
                                {"per_run": 10, "on_from": None}) is None


_real_setting = T.page_setting


def test_the_page_step_keeps_a_failed_list_reads_health(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "PAGES_PER_RUN", 2)
    h = Host(monkeypatch)
    args, out = _two_runs(tmp_path)
    T.main(args)                                               # a good list read: the complaints saved
    doc = json.loads(out.read_text())
    doc.update(ok=False, error="ValueError: the CSV's header is not the list's", failed_reads=1,
               failing_since="2026-12-26T16:00:00Z")
    out.write_text(json.dumps(doc))                            # as a later failed list read left the file
    from ingest import tn_tdec_complaint_pages_step as step
    h.seen.clear()
    assert step.run(["--at", "2026-12-26T17:00:00Z"] + args[2:]) == 0
    after = json.loads(out.read_text())
    assert len(h.pages()) == 2 and after["meta"]["pages"]["read"] == 2
    for k in ("ok", "error", "last_ok_at", "failed_reads", "failing_since", "fetched_at"):
        assert after.get(k) == doc.get(k), k
    assert sum(1 for r in after["records"] if (r.get("raw") or {}).get("page")) == 2


def test_the_page_step_with_no_saved_list_asks_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(T, "PAGES_PER_RUN", 2)
    h = Host(monkeypatch)
    args, out = _two_runs(tmp_path)
    from ingest import tn_tdec_complaint_pages_step as step
    assert step.run(args[:]) == 0 and h.seen == [] and not out.exists()
    assert "page step" in capsys.readouterr().out


def test_the_page_step_asks_two_pages_only_3_h_30_min_after_the_last_page(tmp_path, monkeypatch, tick):
    monkeypatch.setattr(T, "PAGES_PER_RUN", 2)
    h = Host(monkeypatch)
    args, out = _two_runs(tmp_path)
    T.main(args)                                               # the list
    from ingest import tn_tdec_complaint_pages_step as step
    at0 = "2026-12-26T16:10:00Z"
    step.run(["--at", at0] + args[2:])
    # the clock is the second page's own time: a minute after the step began (the fake clock)
    assert len(h.pages()) == 2 and state(tmp_path)["pages_last_asked_at"] == "2026-12-26T16:11:00Z"
    first = h.pages()[:]
    for at, n in (("2026-12-26T17:35:00Z", 0), ("2026-12-26T19:40:00Z", 0), ("2026-12-26T19:41:00Z", 2)):
        h.seen.clear()
        assert step.run(["--at", at] + args[2:]) == 0
        assert len(h.pages()) == n, at
    assert state(tmp_path)["pages_last_asked_at"] == "2026-12-26T19:42:00Z"
    # newest received first: the later pages are older complaints than the first two
    assert first == T.pages_due({"complaints": {k: {**v, "page": None} for k, v in
                                                state(tmp_path)["complaints"].items()}}, at0)[:2]


def test_a_state_from_before_the_clock_reads_it_from_its_saved_pages():
    st = {"complaints": {"1": {"page": {"read_at": "2026-12-28T01:46:39Z"}},
                         "2": {"page_failure": {"kind": "challenge", "at": "2026-12-28T01:49:47Z", "count": 1}},
                         "3": {}}}
    assert T.page_clock(st) == "2026-12-28T01:49:47Z"
    assert T.page_clock({**st, "pages_last_asked_at": "2026-12-28T05:00:00Z"}) == "2026-12-28T05:00:00Z"
    assert T.page_clock({"complaints": {}}) is None
    mixed = {"complaints": {"1": {"page": {"read_at": "2026-12-28T05:00:00+02:00"}},
                            "2": {"page_failure": {"kind": "challenge", "at": "2026-12-28T04:00:00Z", "count": 1}}}}
    assert T.page_clock(mixed) == "2026-12-28T04:00:00Z"               # 04:00Z is later than 03:00Z


# ---------------------------------------------------------------- turned on again from pages_on_from (2026-12-28)

def _as_left(tmp_path, args):
    """The list read, then the saved state as the challenge of 2026-12-28 left it: switched off at 01:46:39Z with a
    day's wait, the fourth page failed at 01:49:47Z (an old complaint here), no page clock of its own."""
    assert T.main(args) == 0
    st = state(tmp_path)
    oldest = sorted(st["complaints"],
                    key=lambda k: (T.day_of(st["complaints"][k]["row"].get("Received")) or "", int(k)))[0]
    st.update(pages_off={"at": "2026-12-28T01:46:39Z", "reason": "challenge"},
              pages_wait_until="2026-12-29T01:46:39Z", pages_wait_reason="challenge")
    st["complaints"][oldest]["page_failure"] = {"kind": "challenge", "at": "2026-12-28T01:49:47Z", "count": 1}
    (tmp_path / "s.json").write_text(json.dumps(st))
    return oldest


def test_from_pages_on_from_two_pages_every_3_h_30_min_newest_first_until_a_challenge_ends_them_for_good(
        tmp_path, monkeypatch, tick, capsys):
    f = tmp_path / "source.yaml"
    f.write_text(f"pages_per_run: 2\npages_on_from: '{ON_FROM}'\n")
    monkeypatch.setattr(T, "page_setting", lambda path=None: _real_setting(f))
    challenge = []
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", 202, {"x-amzn-waf-action": "challenge"},
                                                  url=FINAL_PAGE.format(cid=cid)) if challenge else None)
    args, out = _two_runs(tmp_path, "2026-12-28T00:30:00Z")
    _as_left(tmp_path, args)
    from ingest import tn_tdec_complaint_pages_step as step

    def at(when):
        h.seen.clear()
        assert step.run(["--at", when] + args[2:]) == 0
        return h.pages()
    assert at("2026-12-28T19:00:00Z") == []                         # before pages_on_from: none, and why
    assert run_line(capsys).endswith(f"pages: off until {ON_FROM} (pages_on_from in the source file)")
    assert at("2026-12-28T20:00:00Z") == []                         # on, but the challenge's day's wait holds
    assert run_line(capsys).endswith("pages: none asked until 2026-12-29T01:46:39Z (challenge)")
    order = T.pages_due(state(tmp_path), "2026-12-29T02:00:00Z")
    assert order[:2] == NEWEST
    assert at("2026-12-29T02:00:00Z") == order[:2]                  # two, newest received first
    assert state(tmp_path)["pages_last_asked_at"] == "2026-12-29T02:01:00Z"
    d = json.loads(out.read_text())
    assert d["meta"]["pages"]["on_from"] == ON_FROM and d["meta"]["pages"]["off"] is None
    assert d["meta"]["barriers"] == [{"barrier": "Complaint pages: the host's challenge", "documents": 766,
                                      "first_seen": "2026-12-25", "note": (
        "On Dec. 26, 27 and 28, the host's challenge met the fourth complaint page asked in a run. Two pages are "
        "read a minute apart, then none for 3 hours 30 minutes: about 14 a day, newest received first.")}]
    assert run_line(capsys).endswith("2 read, 0 failed, 766 due (stopped: count; about 56 days to the end at 2 every "
                                     "3.5 hours); 2 requests")
    assert at("2026-12-29T05:30:00Z") == []                         # the clock across runs: 3 h 29 min after
    assert at("2026-12-29T05:31:00Z") == order[2:4]                 # 3 h 30 min after the last page: the next two
    assert state(tmp_path)["pages_last_asked_at"] == "2026-12-29T05:32:00Z"
    challenge.append(True)
    assert len(at("2026-12-29T09:10:00Z")) == 1                     # the challenge: off for good at that run's time
    assert state(tmp_path)["pages_off"] == {"at": "2026-12-29T09:10:00Z", "reason": "challenge"}
    challenge.clear()
    for when in ("2026-12-30T09:10:00Z", "2027-01-05T09:10:00Z"):   # the same pages_on_from turns nothing on again
        assert at(when) == [], when
    assert run_line(capsys).endswith("pages: off since 2026-12-29T09:10:00Z (challenge; the source file turns them on)")
    d = json.loads(out.read_text())
    assert d["meta"]["pages"]["off"] == {"at": "2026-12-29T09:10:00Z", "reason": "challenge"}
    assert d["meta"]["barriers"][0]["note"] == ("The host's challenge met a complaint page again on 2026-12-29. The "
                                                "pages are off until another route is found; the list is read as "
                                                "before.")
    h.seen.clear()
    assert T.main(["--at", "2027-01-05T09:20:00Z"] + args[2:]) == 0  # the list's run goes on, asking no page
    assert h.pages() == [] and json.loads(out.read_text())["meta"]["list_read"] is True


def test_a_challenge_in_a_run_before_pages_on_from_cannot_happen_and_one_at_it_holds(tmp_path, monkeypatch, tick):
    f = tmp_path / "source.yaml"
    f.write_text("pages_per_run: 2\npages_on_from: '2026-12-30T00:00:00Z'\n")     # a time ahead of the run
    monkeypatch.setattr(T, "page_setting", lambda path=None: _real_setting(f))
    h = Host(monkeypatch, answer=lambda cid: Resp(b"", 202, {"x-amzn-waf-action": "challenge"},
                                                  url=FINAL_PAGE.format(cid=cid)))
    args, out = _two_runs(tmp_path, "2026-12-29T12:00:00Z")
    T.main(args)
    from ingest import tn_tdec_complaint_pages_step as step
    step.run(["--at", "2026-12-29T12:00:00Z"] + args[2:])
    assert h.pages() == [] and "pages_off" not in state(tmp_path)    # nothing asked before the time
    step.run(["--at", "2026-12-30T00:00:00Z"] + args[2:])
    assert len(h.pages()) == 1 and state(tmp_path)["pages_off"]["at"] == "2026-12-30T00:00:00Z"
    h.seen.clear()
    step.run(["--at", "2027-01-02T00:00:00Z"] + args[2:])
    assert h.pages() == []                                           # a challenge at the time itself holds


@pytest.mark.parametrize("per_run, off, not_yet, words", [
    (2, None, None, "about 14 a day, newest received first"),
    (2, {"at": "2026-12-29T09:10:00Z", "reason": "challenge"}, None, "again on 2026-12-29"),
    (0, None, None, "off in the source file"),
    (2, None, "2026-12-30T00:00:00Z", "off in the source file"),
])
def test_the_barrier_fits_the_tallys_line_and_says_the_pace_or_why_the_pages_are_off(per_run, off, not_yet, words):
    (b,) = T.pages_barrier(per_run, off, not_yet, 766)
    assert len(b["barrier"]) <= 60 and len(b["note"]) <= 240 and words in b["note"]      # the tally's clips
    assert b["documents"] == 766 and b["first_seen"] == "2026-12-25"
    assert b["note"].endswith(".") and not re.search(r"[_/]|\.(py|yaml|json|md)\b", b["note"] + b["barrier"])  # no file


def test_with_pages_keeps_the_page_clock_too(tmp_path, monkeypatch, tick):
    monkeypatch.setattr(T, "PAGES_PER_RUN", 2)
    h = Host(monkeypatch)
    assert run(tmp_path)[0] == 0 and len(h.pages()) == 2                # the list and two pages
    last = state(tmp_path)["pages_last_asked_at"]
    h.seen.clear()
    assert run(tmp_path, T._later(last, 1 / 60))[0] == 0 and h.pages() == []      # a minute on: no page
    assert run(tmp_path, T._later(last, 3.5))[0] == 0 and len(h.pages()) == 2      # 3 h 30 min on: two


def test_the_runs_time_is_read_as_an_instant_against_the_days_wait(tmp_path, monkeypatch, tick, capsys):
    f = tmp_path / "source.yaml"
    f.write_text(f"pages_per_run: 2\npages_on_from: '{ON_FROM}'\n")
    monkeypatch.setattr(T, "page_setting", lambda path=None: _real_setting(f))
    h = Host(monkeypatch)
    args, out = _two_runs(tmp_path, "2026-12-28T00:30:00Z")
    _as_left(tmp_path, args)
    from ingest import tn_tdec_complaint_pages_step as step
    h.seen.clear()
    assert step.run(["--at", "2026-12-29T02:00:00+02:00"] + args[2:]) == 0   # 00:00Z, inside the day's wait
    assert h.pages() == [] and run_line(capsys).endswith("pages: none asked until 2026-12-29T01:46:39Z (challenge)")
    assert step.run(["--at", "2026-12-29T03:50:00+02:00"] + args[2:]) == 0   # 01:50Z, after it
    assert len(h.pages()) == 2 and state(tmp_path)["pages_last_asked_at"] == "2026-12-29T01:51:00Z"
    assert step.run(["--at", "soon"] + args[2:]) == 2                          # a time or nothing


def test_the_barrier_counts_a_failed_page_waiting_for_its_retry():
    st = {"complaints": {"1": {"row": {"Status": "Closed"},
                               "page_failure": {"kind": "challenge", "at": "2026-12-29T09:10:00Z", "count": 1}},
                         "2": {"row": {"Status": "Closed"}, "page": {"status_at_read": "Closed"}},
                         "3": {"row": {"Status": "NOV"}, "page": {"status_at_read": "Closed"}}}}
    assert T.pages_due(st, "2026-12-29T09:11:00Z") == ["3"]                    # the failed page waits a day
    assert T.pages_outstanding(st) == 2                                        # still to read: 1 and 3
