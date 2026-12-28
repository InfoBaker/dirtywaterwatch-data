"""The one-off probe of two TDEC complaint pages (ingest/tn_tdec_page_probe.py) and its place in refresh.yml.

fixtures/tn_tdec_page_probe/complaint-page.html is a page built from the field labels of TDEC's Complaint Details page
(page 34251) in the markup of the APEX theme it uses, with invented values only (VALUES: names like Pat Example,
telephone numbers in 555, addresses at example.org), and traps a probe must not print from: a region title made from a
value, a list whose terms are values, row headers that are values (one left open), a label with a digit, a script and
a noscript naming values, an image whose title is a name and whose address names an item and its value.
Run from pipeline/: python -m pytest tests/test_tn_tdec_page_probe.py -q
"""
from __future__ import annotations

import io
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import http_fallback as HF  # noqa: E402
from ingest import tn_tdec_complaints_animal_waste as R  # noqa: E402
from ingest import tn_tdec_page_probe as P  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "tn_tdec_page_probe" / "complaint-page.html"
WORKFLOW = ROOT / ".github" / "workflows" / "refresh.yml"
HOST = "https://dataviewers.tdec.tn.gov/dataviewers/"
FINAL = HOST + "f?p=2005:34251:5000000000002::NO:34251:P34251_ROW_ID:{cid}"
URLS = [R.DETAIL_URL.format(cid="28282"), R.DETAIL_URL.format(cid="10094")]
# every value the fixture shows (each checked to be in it), none of which may be printed
VALUES = ["990001", "Example Program", "3/13/2026", "Carrier pigeon", "Example Concern Kind", "13-MAR-2026",
          "09:15AM", "Exampleville Field Office", "Example Hollow Farm", "Example Branch below the barn", "Exampleton",
          "99999", "Suite Example", "An invented example barn", "Pat Example", "(555) 555-0142", "555-0142",
          "Sam Sample", "100 Example Road", "farm@example.org", "Example Status Word", "3/14/2026", "3/20/2026",
          "Example Department", "Invented account", "(555) 555-0199", "https://www.example.org/photo",
          "Second invented line", "Lee Placeholder", "lee@example.org", "Robin Invented", "(555) 555-0177",
          "Dana Madeup", "200 Sample Lane", "example-pond-photo.jpg", "03/14/2026", "880001",
          "Photo of the example pond", "4000000000001", "DUMMYSUBMISSIONIDVALUE", "DUMMYSALTVALUE",
          "DUMMYPROTECTEDVALUE", "enable your browser's scripts", "Complaint at Example Hollow Farm"]
SECRET = "user:pw-secret-words"
EXPECTED = [
    "region",
    "item P34251_ROW_ID (no label)",
    "item P34251_COMPLAINT_NO: Complaint Number",
    "item P34251_PROGRAM_AREA: DWR Program Area",
    "item P34251_RECEIVED: Date Received",
    "item P34251_HOW_RECEIVED: How Received",
    "item P34251_CONCERNING: Concerning",
    "item P34251_LAST_UPDATED: Record Last Updated",
    "item P34251_EFO: EFO",
    "item P34251_SITE: Site",
    "item P34251_LOCATION: Location",
    "item P34251_SITE_CITY: Site City",
    "item P34251_ZIP: Zip",
    "item P34251_ADDRESS_2: [withheld: holds a digit]",
    "item P34251_DESCRIPTION: Description",
    "item P34251_SITE_OWNER: Site Owner",
    "item P34251_RESPONSIBLE: Responsible Party",
    "item P34251_STATUS: Status",
    "item P34251_INVESTIGATED: Date Investigated",
    "item P34251_COMPLETED: Completed on",
    "item P34251_REFERRED_TO: Referred To",
    "item P34251_REFERRED_ON: Referred on",
    "region",
    "item P34251_WRITEUP (no label)",
    "region",
    "region",
    "column",
    "column",
    "column",
    "item P34251_PHOTO_ID (no label)",
]


def page() -> str:
    return FIX.read_text(encoding="utf-8")


class Resp:
    def __init__(self, body: bytes = b"", status: int = 200, headers=None, url: str = ""):
        self.body, self.status_code, self.headers, self.url = body, status, headers or {}, url
        self.closed = False

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        self.closed = True


def good(cid: str) -> Resp:
    return Resp(page().encode("utf-8"), url=FINAL.format(cid=cid))


class Host:
    """The shared transport as the probe calls it (P.http_get): one answer per call, a Resp or an exception; each
    call kept with its options."""

    def __init__(self, monkeypatch, *answers, before=None):
        self.answers, self.calls = list(answers), []

        def get(url, *, get=None, source_id=None, request_budget=None, **kw):
            self.calls.append({"url": url, "get": get, "source_id": source_id, "budget": request_budget, **kw})
            if before:
                before(source_id)
            a = self.answers.pop(0)
            if isinstance(a, BaseException):
                raise a
            return a
        monkeypatch.setattr(P, "http_get", get)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """No network (Requests' own adapter refuses), no proxy service, no pause, and the transport's memory of the
    source's route and barriers empty before and after."""
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", refuse)
    monkeypatch.setattr(requests, "get", refuse)
    for k in ("WEBSHARE_API", "WEBSHARE_SOCKET"):
        monkeypatch.delenv(k, raising=False)
    slept = []
    monkeypatch.setattr(P.time, "sleep", lambda s: slept.append(s))
    HF.take_route(R.SOURCE_ID)
    HF.take_barriers(R.SOURCE_ID)
    yield slept
    HF.take_route(R.SOURCE_ID)
    HF.take_barriers(R.SOURCE_ID)


def run(capsys) -> tuple[int, list[str]]:
    rc = P.main([])
    return rc, capsys.readouterr().out.splitlines()


def no_value_printed(lines: list[str]) -> None:
    """No value of the fixture in any printed line, and no digit once the status, the byte and request counts, the
    page ordinals and the item names are taken out."""
    out = "\n".join(lines)
    for v in VALUES:
        assert v not in out and v.casefold() not in out.casefold(), v
    assert "555" not in out and "@" not in out and "example" not in out.casefold() and SECRET not in out
    rest = re.sub(r"\(page 34251, Complaint Details\)|HTTP \d{3}|\d+ bytes|requests made: \d+|page \d of \d|"
                  r"\d of \d pages|\d+ labels and item names|\bP\d+_[A-Z0-9_]+", "", out)
    assert not re.search(r"\d", rest), [ln for ln in rest.splitlines() if re.search(r"\d", ln)]


# ---------------------------------------------------------------- the labels

def test_every_value_listed_is_in_the_fixture():
    text = page()
    for v in VALUES:
        assert v in text or v.replace("'", "&#x27;") in text, v


def test_the_fixture_pages_labels_and_item_names_in_the_pages_order():
    assert P.page_lines(page()) == EXPECTED
    assert P.named_complaint_details(page())


@pytest.mark.parametrize("text,values,printed", [
    ("Site", set(), "Site"),
    ("Address Line 2", set(), "[withheld: holds a digit]"),
    ("Received 3/13/2026", set(), "[withheld: holds a digit]"),
    ("farm@example.org", set(), "[withheld: holds an address]"),
    ("See www.example.org", set(), "[withheld: holds an address]"),
    ("Photos at example.org", set(), "[withheld: holds an address]"),
    ("A label of far too many words for any field on this page", set(), "[withheld: too long for a label]"),
    ("X" * 61, set(), "[withheld: too long for a label]"),
    ("Site\x1bc", set(), "[withheld: holds a control character]"),
    ("Site\u202eetiS", set(), "[withheld: holds a control character]"),
    ("Complaint at Example Hollow Farm", {"example hollow farm"}, "[withheld: holds a value the page shows]"),
    ("Phone", {"phone"}, "[withheld: holds a value the page shows]"),
    ("Site", {"site city"}, "Site"),                 # a value holding the label's word withholds nothing
    ("Sites", {"site"}, "Sites"),                    # a value only part of one of the label's words neither
    ("", set(), "(empty)"),
])
def test_a_label_is_printed_only_when_it_holds_no_digit_address_value_or_length(text, values, printed):
    assert P.shown(text, values) == printed


@pytest.mark.parametrize("html,lines", [
    ('<dl class="t-AVPList"><dt class="t-AVPList-label">Pat Example</dt><dd>Lee Placeholder</dd></dl>', []),
    ('<table><tr><th scope="row">Pat Example</th><td>Lee Placeholder</td></tr></table>', []),
    ('<table><tr><th>Pat Example</th><td>Lee Placeholder</td></tr></table>', []),
    ('<table><thead><tr><th class="t-Report-colHead">Site<td>Pat Example</td></tr></thead></table>',
     ["column"]),
    ('<table><thead><tr><th>Site<td>Pat Example</td></tr></thead></table>', ["column"]),
    ('<table><thead><tr><th class="t-Report-colHead">Pat Example</th></tr></thead><tbody><tr><td>Pat Example</td>'
     '</tr></tbody></table>', ["column"]),
    ('<script>var x = "<label>Pat Example</label>";</script><style>label{}</style>', []),
    ('<title>Pat Example</title><noscript><label>Pat Example</label></noscript>', []),
    ('<label for="P1_X">Pat Example', ["item P1_X (no label)"]),
    ('<label for="P1_X_DISPLAY">Site</label><span id="P1_X_DISPLAY" class="display_only">Pat Example</span>',
     ["item P1_X: Site"]),
    ('<label for="P1_X">Site</label><span class="display_only">Pat Example</span>', ["item P1_X: " + P.NOT_TOLD]),
    ('<input id="p1_x" value="Pat Example"><span id="P1_x">Pat Example</span>', []),
    ('<a href="f?p=2005:34251:1::NO::P34251_ROW_ID:28282">Pat Example</a>', ["item P34251_ROW_ID (no label)"]),
    ('<h2 class="t-Region-title">Pat Example</h2><input type="hidden" value="Pat Example">',
     ["region"]),
    ('<span id="P1_SITE_LABEL" class="t-Form-label">Site</span><textarea id="P1_SITE">Pat Example</textarea>',
     ["item P1_SITE: Site"]),
])
def test_values_are_never_printed_from_lists_rows_cells_scripts_the_title_or_addresses(html, lines):
    got = P.page_lines(html)
    assert got == lines
    assert "Pat Example" not in "\n".join(got) and "28282" not in "\n".join(got)


# names that pages below carry where a label, a header or a region title stands; none may be printed
NAMES = ["Smith", "Jane", "Doe", "John", "Mary", "Dairy", "Hog", "LLC", "Roe", "MAR-JAN", "Five", "Jo ", "Jo\n",
         "jane.info", "example", "Other"]


def no_name(lines: list[str]) -> None:
    out = "\n".join(lines) + "\n"
    for n in NAMES:
        assert n.casefold() not in out.casefold(), n


@pytest.mark.parametrize("html,lines", [
    ('<div class="t-Region-title">Smith Family Hog Farm</div>', ["region"]),
    ('<h2 class="t-Region-title">Smith Farm LLC</h2><span class="display_only">Smith Farm, LLC</span>', ["region"]),
    ('<div class="t-Region-title">Jane Doe Dairy</div><div id="P34251_SITE">Jane Doe Dairy</div>',
     ["region", "item P34251_SITE (no label)"]),
    ('<h2 class="t-Region-title">J&#111;hn &amp; Mary Sm&#105;th</h2>', ["region"]),
    ('<h2 class="t-HeroRegion-title">Smith Family Hog Farm</h2>', ["region"]),
    ('<h2 class="t-Region-title">' + "Word " * 7 + "</h2>", ["region"]),
    # a region's title counts as a value: a label repeating it is withheld
    ('<h2 class="t-Region-title">Smith Farm</h2><label for="P1_OWNER">Smith Farm</label><input id="P1_OWNER">',
     ["region", "item P1_OWNER: " + P.HOLDS_VALUE]),
])
def test_a_region_title_is_never_printed_only_the_word_region(html, lines):
    got = P.page_lines(html)
    assert got == lines
    no_name(got)
    assert "Word" not in "\n".join(got) and "Farm" not in "\n".join(got)


@pytest.mark.parametrize("html,lines", [
    # a label or header the page does not tell from a value: no item it shows, no item, no theme class
    ('<label for="P34251_X">John Smith</label>', ["item P34251_X: " + P.NOT_TOLD]),
    ('<div id="P34251_NAME_LABEL">Jane Doe</div>', ["item P34251_NAME: " + P.NOT_TOLD]),
    ('<table><thead><tr><th>Jane Doe</th></tr></thead></table>', ["column"]),
    ('<thead><th>Jane Doe</th>', ["column"]),
    ('<table><tr><th scope="col">Jane Doe</th></tr></table>', ["column"]),
    ('<label>Jane Roe</label>', ["label: " + P.NOT_TOLD]),
    ('<label for="P34251_D">MAR-JAN</label>', ["item P34251_D: " + P.NOT_TOLD]),
    ('<label>Five Five Five</label>', ["label: " + P.NOT_TOLD]),
    ('<label for="P34251_X">Smith Hog Farm</label><span class="display_only">Other</span>',
     ["item P34251_X: " + P.NOT_TOLD]),
    # an element inside a label is a value: the label holding it is withheld, however short the value
    ('<label for="P34251_X">Name <span>Jane Doe</span></label>', ["item P34251_X: " + P.HOLDS_VALUE]),
    ('<label for="P34251_X">Name <span>Jane Doe</span></label><input id="P34251_X">',
     ["item P34251_X: " + P.HOLDS_VALUE]),
    ('<label for="P1_X">Name <b>Jo</b></label><input id="P1_X">', ["item P1_X: " + P.HOLDS_VALUE]),
    ('<label>Name <span>Jane Doe</span></label>', ["label: " + P.HOLDS_VALUE]),
    ('<label>Name<td>Jane Doe</td></label>', ["label: " + P.HOLDS_VALUE]),
    ('<label for=P34251_A>Jane <b>Doe</label></b><input id="P34251_A">', ["item P34251_A: " + P.HOLDS_VALUE]),
    ('<table><thead><tr><th class="t-Report-colHead">Name <span id="P1_X">Jane Doe</span></th></tr></thead></table>',
     ["column", "item P1_X (no label)"]),
    # the theme's hint inside a label is the label's own words
    ('<label for="P1_X">Site <span class="u-VisuallyHidden">(Value Required)</span></label><input id="P1_X">',
     ["item P1_X: Site (Value Required)"]),
    # an element whose id is an item's name or the name and _DISPLAY is a value, whatever its class
    ('<label for="P34251_SITE">Site</label><div id="P34251_SITE">Jane Doe Dairy</div>'
     '<label for="P34251_X">Jane Doe Dairy</label><span id="P34251_X_DISPLAY">Other</span>',
     ["item P34251_SITE: Site", "item P34251_X: " + P.HOLDS_VALUE]),
    ('<label for="P1_X_DISPLAY">Site</label><span id="P1_X_DISPLAY">Jane Doe</span>'
     '<label for="P1_Y">Jane Doe</label><input id="P1_Y">', ["item P1_X: Site", "item P1_Y: " + P.HOLDS_VALUE]),
    # a label standing inside a value (a radio group's choice) is withheld
    ('<span id="P1_X_LABEL" class="t-Form-label">Choice</span><div id="P1_X"><input type="radio" id="P1_X_0" '
     'name="P1_X"><label for="P1_X_0">Jane Doe</label></div>', ["item P1_X: Choice", "item P1_X_0: " + P.HOLDS_VALUE]),
    # a field of the item's name shows it too
    ('<label for="P1_Z">Zone</label><select name="P1_Z"><option>Jane Doe</option></select>', ["item P1_Z: Zone"]),
])
def test_a_label_or_header_not_told_from_a_value_is_withheld_in_fixed_words(html, lines):
    got = P.page_lines(html)
    assert got == lines
    no_name(got)


@pytest.mark.parametrize("text", ["jane at example dot org", "Jane AT Example DOT org", "see jane.info",
                                  "jane [at] example [dot] org", "Mail (at) Example", "Site.Name", "Photos at x.info"])
def test_any_dotted_word_or_at_dot_form_is_an_address(text):
    assert P.shown(text, set()) == "[withheld: holds an address]"


@pytest.mark.parametrize("text", ["Complaint No.", "Located at", "Dot Matrix", "Lat. Long."])
def test_a_label_with_a_full_stop_or_at_alone_is_not_an_address(text):
    assert P.shown(text, set()) == text


def test_names_where_labels_and_titles_stand_print_nowhere_in_a_run(monkeypatch, capsys):
    html = ('<html><body><div class="t-Region-title">Smith Family Hog Farm</div>'
            '<h2 class="t-Region-title">Smith Farm LLC</h2><span class="display_only">Smith Farm, LLC</span>'
            '<div class="t-Region-title">Jane Doe Dairy</div><div id="P34251_SITE">Jane Doe Dairy</div>'
            '<label for="P34251_X">John Smith</label><div id="P34251_NAME_LABEL">Jane Doe</div>'
            '<table><thead><tr><th>Jane Doe</th></tr></thead></table>'
            '<label for="P34251_Y">Name <span>Jane Doe</span></label>'
            '<label>jane at example dot org</label><label>see jane.info</label></body></html>')
    Host(monkeypatch, Resp(html.encode(), url=FINAL.format(cid="28282")),
         Resp(html.encode(), url=FINAL.format(cid="10094")))
    rc, lines = run(capsys)
    assert rc == 0
    printed = [ln[len("tn-page-probe:   "):] for ln in lines if ln.startswith("tn-page-probe:   ")]
    # "Jane Doe" inside the last label is a value the page shows, so the label and header repeating it say so
    once = ["region", "region", "region", "item P34251_SITE (no label)", "item P34251_X: " + P.NOT_TOLD,
            "item P34251_NAME: " + P.HOLDS_VALUE, "column", "item P34251_Y: " + P.HOLDS_VALUE,
            "label: [withheld: holds an address]", "label: [withheld: holds an address]"]
    assert printed == once + once
    no_name(lines)
    no_value_printed(lines)


# ---------------------------------------------------------------- two pages read

def test_two_pages_read_print_status_size_route_and_labels_and_no_value_of_the_fixture(monkeypatch, capsys):
    Host(monkeypatch, good("28282"), good("10094"))
    rc, lines = run(capsys)
    size = len(page().encode("utf-8"))
    head = [f"tn-page-probe: page {i} of 2: HTTP 200, {size} bytes, route direct, whole page yes, "
            "Complaint Details yes" for i in (1, 2)]
    body = [f"tn-page-probe:   {x}" for x in EXPECTED]
    count = [f"tn-page-probe: page {i} of 2: {len(EXPECTED)} labels and item names in the page's order"
             for i in (1, 2)]
    assert rc == 0
    assert lines == [
        "tn-page-probe: two complaint pages of dataviewers.tdec.tn.gov (page 34251, Complaint Details) by the hourly "
        "reader's route; labels and item names only",
        "tn-page-probe: proxy service: no",
        head[0], count[0], *body, head[1], count[1], *body,
        "tn-page-probe: done: 2 of 2 pages read; requests made: 2; the report page not asked"]
    no_value_printed(lines)


def test_the_probe_asks_the_two_pages_by_the_readers_route_and_nothing_else(monkeypatch, capsys, _isolated):
    h = Host(monkeypatch, good("28282"), good("10094"))
    rc, _ = run(capsys)
    assert rc == 0 and [c["url"] for c in h.calls] == URLS
    sessions = {id(c["get"].__self__) for c in h.calls}
    for c in h.calls:
        # the reader's call (tn_tdec_complaints_animal_waste.get_answer): a session's get, its source id, its
        # headers and timeout, streamed, redirects followed (the page opens its own session), a request budget
        assert isinstance(c["get"].__self__, requests.Session) and c["get"].__name__ == "get"
        assert c["source_id"] == R.SOURCE_ID and c["headers"] == R.HEADERS
        assert c["timeout"] == (20, 120) and c["stream"] is True and c["allow_redirects"] is True
        assert c["budget"] is h.calls[0]["budget"] and c["budget"].limit == P.MAX_REQUESTS
        assert c["get"].__self__.headers["User-Agent"] == R.HEADERS["User-Agent"]
        assert c["residential"] is False          # never the residential tier, as the reader's pages
        assert set(c) == {"url", "get", "source_id", "budget", "headers", "timeout", "stream", "allow_redirects",
                          "residential"}
    assert len(sessions) == 1                # one session: the transport keeps the first page's exit and cookies
    assert _isolated == [R.PAUSE_S]          # a second between the two pages; the report page never asked


# ---------------------------------------------------------------- stops

CF_PAGE = (b"<html><head><title>Just a moment...</title></head><body>Enable JavaScript and cookies to continue"
           b"</body></html>")
SIGN_IN = (b"<html><head><title>Sign In</title></head><body><main><label for='P9999_USERNAME'>Username</label>"
           b"<input id='P9999_USERNAME'><input type='password' id='P9999_PASSWORD'></main></body></html>")


@pytest.mark.parametrize("answer,stop,status,kind", [
    (HF.BotCheck("bot check at dataviewers.tdec.tn.gov"), "challenge", None, ""),
    (Resp(b"", 202), "challenge", 202, ""),
    (Resp(b"  \n", 202), "challenge", 202, ""),
    (Resp(b"<html>gokuProps</html>", 202, {"x-amzn-waf-action": "challenge"}), "challenge", 202, ""),
    (Resp(b"", 405, {"X-Amzn-Waf-Action": "captcha"}), "challenge", 405, ""),
    (Resp(b"", 403, {"cf-mitigated": "challenge"}), "challenge", 403, ""),
    (Resp(CF_PAGE, 200, url=FINAL.format(cid="28282")), "challenge", 200, ""),
    (HF.ProxyFetchError("HTTP 202 at dataviewers.tdec.tn.gov"), "challenge", 202, ""),
    (Resp(b"", 403), "refused", 403, ""),
    (Resp(b"", 404), "refused", 404, ""),
    (Resp(b"", 500), "refused", 500, ""),
    (Resp(page().encode(), 203, url=FINAL.format(cid="28282")), "refused", 203, ""),
    (HF.ProxyFetchError("HTTP 403 at dataviewers.tdec.tn.gov"), "refused", 403, ""),
    (HF.ProxyFetchError("HTTP 429 at dataviewers.tdec.tn.gov"), "refused", 429, ""),
    (HF.ProxyFetchError("HTTP 503 at dataviewers.tdec.tn.gov"), "refused", 503, ""),
    # an answer the transport cut short is no refusal: a 200 cut mid-body, a redirect then a lost connection
    (HF.ProxyFetchError("HTTP 200 at dataviewers.tdec.tn.gov; incomplete response"), "failed", 200, "incomplete"),
    (HF.ProxyFetchError("HTTP 302 at dataviewers.tdec.tn.gov"), "failed", 302, "incomplete"),
    (Resp(SIGN_IN, 200, url=FINAL.format(cid="28282")), "sign-in", 200, ""),
    (Resp(page().encode(), 200, url=HOST + "f?p=2005:LOGIN_DESKTOP:5000000000002:::::"), "sign-in", 200, ""),
    (Resp(page().encode(), 200, url=HOST + "f?p=2005:101:5000000000002"), "sign-in", 200, ""),
    (Resp(page().encode(), 200, url=HOST + "r/dwr/login?session=5000000000002"), "sign-in", 200, ""),
    (Resp(page().encode(), 200, url=HOST + "f?p=2005:1:5000000000002:::::"), "elsewhere", 200, ""),
    (Resp(page().encode(), 200, url="https://other.invalid/dataviewers/f?p=2005:34251:5"), "elsewhere", 200, ""),
    (Resp(page().encode(), 200, url=""), "elsewhere", 200, ""),
    (HF.Deferred("not read this run at dataviewers.tdec.tn.gov"), "deferred", None, ""),
    (HF.RequestBudgetSpent("request budget spent at dataviewers.tdec.tn.gov"), "budget", None, ""),
    (Resp(b"x" * (R.MAX_PAGE_BYTES + 1), 200, url=FINAL.format(cid="28282")), "too large", None, ""),
    (requests.ConnectionError(f"https://{SECRET}@dataviewers.tdec.tn.gov/x?token=abc Max retries exceeded"),
     "failed", None, None),
    (requests.ReadTimeout(f"{SECRET} read timed out"), "failed", None, "timeout"),
    (HF.ProxyFetchError(f"proxy values in the answer at {SECRET}"), "failed", None, None),
    (OSError(f"{SECRET} broken pipe"), "failed", None, None),
])
def test_a_challenge_sign_in_or_refusal_stops_the_probe_in_fixed_words_and_nothing_is_asked_again(
        monkeypatch, capsys, answer, stop, status, kind):
    h = Host(monkeypatch, answer, good("10094"))
    rc, lines = run(capsys)
    assert rc == 1 and [c["url"] for c in h.calls] == URLS[:1]      # the second page is never asked
    if kind is None:                                                  # the failure's fixed kind, never its words
        kind = P.failure(answer)[2]
        assert kind in (*P.CATEGORIES, "failed")
    want = P.STOPS[stop].format(kind=kind or "failed")
    assert lines[-2:] == [
        "tn-page-probe: page 1 of 2: " + (f"HTTP {status}: " if status else "") + "stopped: " + want,
        "tn-page-probe: stopped: 0 of 2 pages read; requests made: 1; the report page not asked"]
    assert len(lines) == 4
    no_value_printed(lines)


def test_a_refusal_for_which_the_transport_noted_a_bot_check_is_a_challenge(monkeypatch, capsys):
    # after a plain direct 403, the transport hands on that 403 when a later tier answers a bot check, with a note
    Host(monkeypatch, Resp(b"", 403), before=lambda sid: HF._note_barrier(sid, "bot check at dataviewers.tdec.tn.gov"))
    rc, lines = run(capsys)
    assert rc == 1 and lines[-2] == "tn-page-probe: page 1 of 2: HTTP 403: stopped: " + P.STOPS["challenge"]
    assert HF.take_barriers(R.SOURCE_ID) == []                       # taken: the session ends with the stop


def test_a_refusal_once_the_request_budget_is_spent_says_so(monkeypatch, capsys):
    def spend(sid):
        while h.calls[0]["budget"].take():
            pass
    h = Host(monkeypatch, Resp(b"", 403), before=spend)
    rc, lines = run(capsys)
    assert rc == 1 and lines[-2] == "tn-page-probe: page 1 of 2: HTTP 403: stopped: " + P.STOPS["budget"]


def test_a_stop_on_the_second_page_comes_after_the_first_pages_labels(monkeypatch, capsys, _isolated):
    h = Host(monkeypatch, good("28282"), Resp(b"", 403))
    rc, lines = run(capsys)
    assert rc == 1 and [c["url"] for c in h.calls] == URLS
    assert f"tn-page-probe:   {EXPECTED[0]}" in lines
    assert lines[-2:] == ["tn-page-probe: page 2 of 2: HTTP 403: stopped: " + P.STOPS["refused"],
                          "tn-page-probe: stopped: 1 of 2 pages read; requests made: 2; the report page not asked"]
    no_value_printed(lines)


def test_a_page_that_cannot_be_read_for_labels_says_so_in_fixed_words(monkeypatch, capsys):
    Host(monkeypatch, good("28282"), good("10094"))

    def broken(text):
        raise ValueError(f"{SECRET} Pat Example")
    monkeypatch.setattr(P, "page_lines", broken)
    rc, lines = run(capsys)
    assert rc == 0 and "tn-page-probe: page 1 of 2: the page could not be read for labels" in lines
    no_value_printed(lines)


def test_the_probe_takes_no_arguments(capsys):
    assert P.main(["--page", "1"]) == 2
    assert capsys.readouterr().out == "tn-page-probe: takes no arguments but columns\n"


def test_an_unexpected_error_prints_fixed_words_and_no_traceback(monkeypatch, capsys):
    import common

    def boom(*a, **k):
        raise RuntimeError(f"{SECRET} Pat Example")
    monkeypatch.setattr(common, "http_get", boom)                     # the module run anew imports this one
    monkeypatch.setattr(sys, "argv", ["tn_tdec_page_probe"])
    with pytest.warns(RuntimeWarning), pytest.raises(SystemExit) as e:
        runpy.run_module("ingest.tn_tdec_page_probe", run_name="__main__")
    out = capsys.readouterr()
    assert e.value.code == 1 and out.out.splitlines()[-1] == "tn-page-probe: stopped: the probe failed"
    assert SECRET not in out.out + out.err and "Traceback" not in out.out + out.err


# ---------------------------------------------------------------- the real transport (no proxy service)

class Adapter(requests.adapters.BaseAdapter):
    """dataviewers.tdec.tn.gov behind the real transport: the first answer to a page without a session is a redirect
    to it in a new session (as APEX answers), then the page; or one fixed answer (status, headers, body)."""

    def __init__(self, fixed=None):
        super().__init__()
        self.fixed, self.seen = fixed, []

    def send(self, request, **kw):
        self.seen.append((request.url, request.headers.get("User-Agent")))
        r = requests.Response()
        r.request, r.url, r.encoding, r.reason = request, request.url, "utf-8", "answer"
        if self.fixed is not None:
            status, headers, body = self.fixed
        elif ":5000000000002:" not in request.url:
            cid = request.url.rsplit(":", 1)[-1]
            status, headers, body = 302, {"Location": FINAL.format(cid=cid), "Content-Length": "0"}, b""
        else:
            status, headers, body = 200, {"Content-Type": "text/html; charset=utf-8"}, page().encode("utf-8")
        r.status_code, r.headers, r.raw = status, CaseInsensitiveDict(headers), io.BytesIO(body)
        return r

    def close(self):
        pass


def session_with(adapter: Adapter) -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.mount("https://dataviewers.tdec.tn.gov/", adapter)
    return s


def test_the_real_transport_carries_the_probes_call_and_counts_each_redirect(capsys):
    a = Adapter()
    rc = P.main([], session=session_with(a))
    lines = capsys.readouterr().out.splitlines()
    assert rc == 0 and lines[-1] == ("tn-page-probe: done: 2 of 2 pages read; requests made: 4; "
                                     "the report page not asked")
    assert [u for u, _ in a.seen] == [URLS[0], FINAL.format(cid="28282"), URLS[1], FINAL.format(cid="10094")]
    assert {ua for _, ua in a.seen} == {R.HEADERS["User-Agent"]}
    assert sum(1 for ln in lines if ln.startswith("tn-page-probe:   ")) == 2 * len(EXPECTED)
    no_value_printed(lines)


def test_the_real_transport_handing_on_the_waf_challenge_stops_the_probe_at_one_request(capsys):
    a = Adapter(fixed=(202, {"x-amzn-waf-action": "challenge", "Content-Length": "0"}, b""))
    rc = P.main([], session=session_with(a))
    lines = capsys.readouterr().out.splitlines()
    assert rc == 1 and len(a.seen) == 1
    assert lines[-2] == "tn-page-probe: page 1 of 2: HTTP 202: stopped: " + P.STOPS["challenge"]


# ---------------------------------------------------------------- refresh.yml

def workflow() -> dict:
    d = yaml.safe_load(WORKFLOW.read_text())
    d["on"] = d.pop(True, d.get("on"))
    return d


def runs(expr: str, event: str, probe) -> bool:
    """A job's if: as GitHub reads these two (a missing input compares equal to '', as GitHub's null does)."""
    e = (expr.replace("github.event_name", repr(event)).replace("github.event.inputs.probe", repr(probe or ""))
         .replace("&&", " and ").replace("||", " or "))
    assert set(re.sub(r"'[^']*'", "", e).split()) <= {"==", "!=", "and", "or"}, e
    return bool(eval(e, {}, {}))         # the repository's own workflow text, two comparisons


def test_the_refresh_workflow_takes_the_probe_input_empty_by_default():
    i = workflow()["on"]["workflow_dispatch"]["inputs"]["probe"]
    assert i["default"] == "" and i["required"] is False and "tn-pages" in i["description"]
    assert set(workflow()["on"]["workflow_dispatch"]["inputs"]) == {"backfill", "release", "probe"}


@pytest.mark.parametrize("event,probe,refresh,probe_job", [
    ("schedule", None, True, False),
    ("workflow_dispatch", None, True, False),
    ("workflow_dispatch", "", True, False),
    ("workflow_dispatch", "tn-pages", False, True),
    ("workflow_dispatch", "something else", False, True),    # the probe step refuses it; no refresh runs
])
def test_a_probe_dispatch_runs_the_probe_job_alone_and_every_other_run_the_refresh_alone(event, probe, refresh,
                                                                                         probe_job):
    jobs = workflow()["jobs"]
    assert runs(jobs["refresh"]["if"], event, probe) is refresh
    assert runs(jobs["probe"]["if"], event, probe) is probe_job
    assert not any("if" in s for s in jobs["probe"]["steps"])


def test_the_probe_job_reads_no_state_holds_no_storage_key_and_has_a_short_limit():
    w = workflow()
    job = w["jobs"]["probe"]
    text = yaml.safe_dump(job)
    for word in ("wrangler", "state_paths", "r2-s3-keys", "removal_list", "refresh-data.sh", "gh release",
                 "CLOUDFLARE", "AWS_", "OPENROUTER", "OBL_API_KEY", "GH_TOKEN", "github.token", "R2", "upload"):
        assert word not in text, word
    # the probe job narrows the token to reading the repository; it holds no concurrency or needs of its own
    assert job["permissions"] == {"contents": "read"} and "concurrency" not in job and "needs" not in job
    assert job["timeout-minutes"] == 15 < w["jobs"]["refresh"]["timeout-minutes"]
    steps = job["steps"]
    assert [s.get("uses", "").split("@")[0] for s in steps[:2]] == ["actions/checkout", "actions/setup-python"]
    assert steps[0]["with"]["persist-credentials"] is False
    assert steps[2]["run"].startswith("python -m venv .venv && .venv/bin/pip install") and "env" not in steps[2]
    assert len(steps) == 4 and steps[3]["id"] == "probe"
    secrets = {k for s in steps for k, v in (s.get("env") or {}).items() if "secrets." in str(v)}
    assert secrets == {"WEBSHARE_API"} and not any("secrets." in str(v) for v in (job.get("env") or {}).values())


def test_the_probe_step_runs_the_module_under_the_supervisor_filtered_with_the_residential_tier_off():
    st = workflow()["jobs"]["probe"]["steps"][3]
    assert st["env"] == {"PROBE": "${{ github.event.inputs.probe }}", "WEBSHARE_API": "${{ secrets.WEBSHARE_API }}",
                         "WEBSHARE_MAX_BYTES": "2000000", "WEBSHARE_RESIDENTIAL_RUN_BYTES": "0"}
    run = st["run"]
    assert "${{" not in run and "inputs." not in run                  # the input reaches the shell through env
    assert "set -o pipefail" in run and "2>&1 | python3 -I scripts/log_redact.py" in run
    assert "(cd pipeline && .venv/bin/python proxy_run.py .venv/bin/python -m ingest.tn_tdec_page_probe $MODE)" in run


def test_the_steps_residential_bytes_keep_the_residential_tier_off(monkeypatch, tmp_path):
    # the transport's own caps read from the step's env: the run's residential cap 0 stops the tier before a request
    env = workflow()["jobs"]["probe"]["steps"][3]["env"]
    monkeypatch.setenv("WEBSHARE_RESIDENTIAL_RUN_BYTES", env["WEBSHARE_RESIDENTIAL_RUN_BYTES"])
    monkeypatch.setattr(HF, "RESIDENTIAL_DIR", tmp_path)
    s = HF.ProxyState(key="")
    assert s.residential_status()["stop"] == "run" and s.residential_claim(12_000) == 0


@pytest.mark.skipif(not shutil.which("bash"), reason="needs bash")
@pytest.mark.parametrize("probe,rc", [("tn-pages", 0), ("tn-columns", 0), ("", 2), ("tn-pages ", 2),
                                      ("tn-columns;", 2), ("x; echo leaked", 2), ("$(echo leaked)", 2)])
def test_the_probe_step_takes_only_tn_pages_and_never_echoes_the_input(probe, rc):
    run = workflow()["jobs"]["probe"]["steps"][3]["run"]
    case = run[:run.index("esac") + len("esac")]
    p = subprocess.run(["bash", "-e", "-c", case], env={"PROBE": probe, "PATH": "/usr/bin:/bin"}, text=True,
                       capture_output=True)
    assert p.returncode == rc and "leaked" not in p.stdout + p.stderr
    assert p.stdout == ("" if rc == 0 else "::error::unknown probe: the probes are tn-pages and tn-columns\n")


def test_the_workflow_keeps_its_secrets_permissions_and_concurrency_and_the_refresh_job_stays_first(monkeypatch):
    monkeypatch.delenv("JOB_LIMIT_MIN", raising=False)
    w = workflow()
    assert set(re.findall(r"secrets\.([A-Z0-9_]+)", WORKFLOW.read_text())) == {
        "CLOUDFLARE_R2_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "OPENROUTER_API_KEY", "OBL_API_KEY", "WEBSHARE_API"}
    assert w["permissions"] == {"contents": "write"}
    assert {name: j.get("permissions") for name, j in w["jobs"].items()} == {"refresh": None, "probe": {"contents": "read"}}
    assert w["concurrency"] == {"group": "refresh", "cancel-in-progress": False}
    assert list(w["jobs"]) == ["refresh", "probe"]
    refresh = w["jobs"]["refresh"]
    assert "probe" not in yaml.safe_dump(refresh["steps"])
    # scripts/state_paths.py reads the first timeout-minutes in the file as the refresh's limit
    sys.path.insert(0, str(ROOT / "scripts"))
    import state_paths
    assert state_paths.job_limit_s(WORKFLOW) == refresh["timeout-minutes"] * 60


def test_the_probe_is_not_a_feed_so_no_hourly_refresh_runs_it():
    """The probe runs only by the workflow's dispatch input: the words "not a feed" keep it off the Makefile's
    INGEST_MODULES (an hourly run asked a complaint page by it past the reader's 24-hour wait), and it is in no
    snapshot list either. The complaint reader itself does run in the hourly refresh, as the first of the
    snapshots, after the generic feeds."""
    from test_ingest_list_guard import make_ingest_modules
    assert "not a feed" in Path(P.__file__).read_text()
    mods = make_ingest_modules()
    assert "tn_tdec_page_probe" not in mods
    assert "tn_tdec_complaints_animal_waste" not in mods             # out of the module loop, so it runs once
    mk = (ROOT / "Makefile").read_text()
    snaps = re.search(r"^INGEST_SNAPSHOTS = (.*)$", mk, re.M).group(1).split("#")[0].split()
    assert "tn_tdec_page_probe" not in snaps
    assert snaps[0] == "tn_tdec_complaints_animal_waste"
    # and the hourly run's own commands: the snapshot loop asks the reader, nothing asks the probe
    if shutil.which("make"):
        r = subprocess.run(["make", "--no-print-directory", "-n", "-C", str(ROOT), "ingest", "PYTHON=python"],
                           capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr
        assert "tn_tdec_page_probe" not in r.stdout
        assert "tn_tdec_complaints_animal_waste" in r.stdout
