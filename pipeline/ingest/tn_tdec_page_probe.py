"""A one-off probe of two TDEC Division of Water Resources complaint pages (page 34251, "Complaint Details"), run on
GitHub's runner by the refresh workflow's dispatch input probe=tn-pages, to learn the page's field labels before a
reader of those pages is built. No pipeline state is restored or stored and no page is kept; nothing but the lines
below is printed. It is not a feed: `make ingest` leaves it out (the words "not a feed" here keep it off the
Makefile's INGEST_MODULES), so no hourly refresh asks a page by it; the complaint pages are read only by
tn_tdec_complaints_animal_waste.py, at its pace and with its wait.

What it prints (the workflow's log is public)
  Per page: the HTTP status, the byte count, the route the transport took (direct or a proxy tier's name), whether
  the page is whole and names itself Complaint Details (yes or no), then the page's labels and item names in the
  page's order (page_lines):
    item P34251_SITE: Site               an APEX item and its label (the <label> element, or the element whose id is
                                         the item's name and _LABEL)
    item P34251_ROW_ID (no label)        an item the page names with no label (a hidden item, or one a link's
                                         address names: its name only)
    label: [withheld: ...]               a label that names no item (always withheld: it cannot be told from a value)
    column                               a report's column header (a <th> in a <thead>, of scope col, or with the
                                         theme's column header class); its text is never printed
    region                               a region starts (the theme's t-Region-title); its title is never printed
  Never a field's value, a name, an address, a narrative, a date or a number from the page; never an address the
  request went through, a cookie, a session id or a token; never an exception's own text. An item name is printed
  only in its own form (P, the page number, an underscore and capitals). A region's title can hold a substitution
  string, so its text is never printed and counts as a value; a column header's text is never printed either. A
  label is printed only when the page tells it from a value: an item's label only when the page shows that item (an
  element whose id is the item's name or the name and _DISPLAY, or a field of that name); any other is withheld as
  "not told from a value". A printed label also passes shown(): one holding a digit, an "@", a web
  address or any dotted word, an "at ... dot" address, more than eight words or sixty characters, a control
  character, or a value the page shows is withheld in fixed words. The values the page shows: cells, list values,
  text areas, options, display-only items, every element whose id is an item's name or the name and _DISPLAY, every
  element inside a label (the theme's u-VisuallyHidden hint aside), region titles and the value attributes of inputs.
  A label or header holding such an element, or standing inside one, is withheld as "holds a value the page shows".
  A list's terms (<dt>) and a row's header (<th scope="row">) can hold values and are never printed; scripts, styles,
  templates, noscript parts and the page's title are never read.
  read_page also keeps each item's value as the page shows it (fields: the text of its display element or of the
  element whose id is its name, the value of an input of its name, or the text of the option marked selected in a
  select list of its name; none for an element inside a label), for the complaints reader
  (tn_tdec_complaints_animal_waste), which reads the pages by item name; the probe never prints a field.

The route (the hourly reader's, tn_tdec_complaints_animal_waste)
  Each page is one GET by the shared transport, common.http_get, as that reader asks its report page: a requests
  session with the reader's headers (HEADERS), its source id (SOURCE_ID), its timeout, redirects followed (the page
  opens its own APEX session; the report page is never asked) and a request budget (MAX_REQUESTS) that counts every
  request the transport sends, its tier tries and redirect hops included. The host lists "session": true in
  data/residential-proxy-hosts.json, so the transport keeps the exit and the cookies of the tier that read the first
  page for the second. Each page is asked with residential=False, as the reader asks its pages, and the workflow
  step turns the residential tier off too (a run's residential bytes 0), so the pages are read by the direct,
  data-centre and ISP route and by nothing else. The pages are asked one at a time, PAUSE_S (one second) apart,
  within WALL_S.

Stops (fixed words; the page after it is not asked; nothing is retried another way; exit 1)
  - challenge: the transport's bot check (BotCheck: an x-amzn-waf-action or cf-mitigated header, a challenge page),
    an answer of 202 with no body, or a refusal for which the transport noted a bot check on a later tier;
  - sign-in: a password field, or a final address on the application's sign-in page;
  - refused: an HTTP status of 400 or more, or any status other than 200;
  - elsewhere: another page of the application answered (its final address is not page 34251 on the host);
  - deferred, budget, time, too large, failed (a transport failure's fixed kind, common.error_category, or
    "incomplete": an answer the transport cut short, a 200 cut mid-body or a redirect then a lost connection, whose
    words give a status under 400).

Run from pipeline/: python -m ingest.tn_tdec_page_probe (no arguments; in the workflow under proxy_run.py, which keeps
the proxy key out of this process).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests
from requests.structures import CaseInsensitiveDict

from common import error_category, http_get
from ingest import tn_tdec_complaints_animal_waste as R

PAGES = ("28282", "10094")       # two complaints of the reader's list, asked in this order
MAX_REQUESTS = 20                # every request of the probe: its own and the transport's tries and redirect hops
WALL_S = 10 * 60                 # the probe's time limit (the job's is 15 minutes)
PREFIX = "tn-page-probe:"
TIERS = ("proxy-datacenter", "proxy-isp", "proxy-residential")
CATEGORIES = ("timeout", "refused", "tls", "redirects", "reset", "dns", "unreachable", "unreadable", "incomplete")
LABEL_MAX_CHARS = 60
LABEL_MAX_WORDS = 8
ITEM = re.compile(r"P\d{1,6}_[A-Z][A-Z0-9_]{0,60}")
ITEM_SUFFIX = re.compile(r"_(?:LABEL|CONTAINER|DISPLAY|error_placeholder|inline_help|error)$")
ITEM_IN_ADDRESS = re.compile(r"(?<![A-Za-z0-9_])(P\d{1,6}_[A-Z][A-Z0-9_]{0,60})(?![A-Za-z0-9_])")
ON_PAGE = re.compile(r"[?&]p=2005:34251(?::|&|$)")
SIGN_IN_PAGE = re.compile(r"[?&]p=\d+:(?:LOGIN\w*|101|9999)(?::|&|$)", re.I)
PASSWORD = re.compile(rb"<input\b[^>]*\btype\s*=\s*[\"']?password\b", re.I)
STOPS = {
    "challenge": "a bot check answered (a challenge); it is not passed and nothing is retried another way",
    "sign-in": "the host asked for a sign-in; none is given and nothing is retried another way",
    "refused": "the host refused the request; nothing is retried another way",
    "elsewhere": "another page of the application answered, not Complaint Details; nothing is retried another way",
    "deferred": "not read: the transport's interval for this host; nothing is retried another way",
    "budget": "the probe's request budget is spent; nothing is retried another way",
    "time": "the probe's time limit passed; nothing is retried another way",
    "too large": "the answer passed the page's byte bound and is not read; nothing is retried another way",
    "failed": "the request failed ({kind}); nothing is retried another way",
}

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
HIDDEN = {"script", "style", "template", "noscript", "title"}
VALUE_TAGS = {"td", "dd", "textarea", "option", "pre"}
DISPLAY = re.compile(r"(?:^|\s)(?:display_only|apex-item-display-only)(?:\s|$)")
COLUMN = re.compile(r"(?:^|\s)(?:t-Report-colHead|a-IRR-header|a-GV-header)(?:\s|$)")
REGION = re.compile(r"(?:^|\s)t-(?:Hero)?Region-title(?:\s|$)")
HINT = re.compile(r"(?:^|\s)u-VisuallyHidden(?:\s|$)")      # the theme's hint inside a label, "(Value Required)"
ADDRESS = re.compile(r"(?i)@|\b(?:https?:|www\.)|\.(?:org|com|gov|net|us|edu|info)\b|\w\.\w|\bat\b.*\bdot\b"
                     r"|[\[(]\s*(?:at|dot)\s*[\])]")
HOLDS_VALUE = "[withheld: holds a value the page shows]"
NOT_TOLD = "[withheld: not told from a value]"


class _Stop(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def say(line: str) -> None:
    print(f"{PREFIX} {line}", flush=True)


def item_name(value: str | None) -> str | None:
    """An APEX item's name from an id, name or for attribute (its _LABEL, _CONTAINER, _DISPLAY ... suffix taken off),
    or None when the attribute is not an item's."""
    v = ITEM_SUFFIX.sub("", (value or "").strip())
    return v if ITEM.fullmatch(v) else None


class _Capture:
    __slots__ = ("tag", "depth", "kind", "item", "order", "text", "held", "told", "own", "rank", "raw")

    def __init__(self, tag, kind, item, order, held=False, told=False):
        self.tag, self.depth, self.kind, self.item, self.order, self.text = tag, 1, kind, item, order, []
        self.held = held     # a label or header that stands inside a value or holds one: withheld
        self.told = told     # a column header with the theme's class (told from a value)
        self.own, self.rank, self.raw = None, 0, []    # the item whose own element this is; its text with breaks


# a line break the markup makes (<br>, a paragraph, a division, a list entry or a table row), in a field's text
BREAK = "\ue000"   # the mark of a break: a private-use character
BREAK_TAGS = {"br", "p", "div", "li", "tr"}


def field_text(raw: str) -> str:
    """A field's text as the page shows it: each line's spaces made single, a break tag and the source's own line
    break beside it one line break, three or more in a row a blank line (a paragraph), outer blank lines dropped."""
    s = raw.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(rf"(?:\n[^\S\n]*)?{BREAK}(?:[^\S\n]*\n)?", "\n", s)
    out = "\n".join(" ".join(line.split()) for line in s.split("\n")).strip("\n")
    return re.sub(r"\n{3,}", "\n\n", out)


class _Page(HTMLParser):
    """The page's labels, column headers, regions and item names in order, and the values it shows (module
    docstring): texts of cells, list values, text areas, options, display-only items, elements whose id is an item's
    name or the name and _DISPLAY, elements inside a label, region titles, and the value attributes of its inputs."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.n = 0
        self.entries: list[tuple[int, str, str | None, str, bool, bool]] = []   # (order, kind, item, text, held, told)
        self.items: dict[str, int] = {}                               # item -> order of its first appearance
        self.shown_items: set[str] = set()                            # items the page shows (an element or a field)
        self.values: list[str] = []
        self.open: list[_Capture] = []
        self.hidden = 0
        self.thead = 0
        # item -> (rank, value): the text of its _DISPLAY element (rank 0), of the element whose id is its name or of
        # the option marked selected in a select list of that id or name (1), or the value attribute of an input of
        # that id or name (2); the lowest rank, then the first, is the item's
        self._shown: dict[str, tuple[int, str]] = {}
        self._select: str | None = None      # the item whose select list is open (outside a label)
        self._option: list[str] | None = None    # the text of its selected option while that option is open

    @property
    def fields(self) -> dict[str, str]:
        """{item: its value as the page shows it} (field_text), for every item the page shows (module docstring)."""
        return {item: field_text(v) for item, (_, v) in self._shown.items()}

    def _keep(self, item: str, rank: int, value: str) -> None:
        if item not in self._shown or rank < self._shown[item][0]:
            self._shown[item] = (rank, value)

    def _end_option(self) -> None:
        """The selected option ends (its close, the next option or group, the list's close): its text is the item's,
        on one line as a list shows it."""
        if self._option is not None and self._select:
            self._keep(self._select, 1, " ".join("".join(self._option).split()))
        self._option = None

    def _close(self, tags) -> None:
        for c in [c for c in self.open if c.tag in tags]:
            self._emit(c)
            self.open.remove(c)

    def _emit(self, c: _Capture) -> None:
        text = " ".join("".join(c.text).split())
        if c.kind in ("value", "region"):    # a region's title can hold a substitution string: a value, never printed
            if text:
                self.values.append(text)
        if c.kind != "value":
            self.entries.append((c.order, c.kind, c.item, text, c.held, c.told))
        elif c.own:
            self._keep(c.own, c.rank, "".join(c.raw))

    def handle_starttag(self, tag, attrs):
        self.n += 1
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in HIDDEN:
            self.hidden += 1
            return
        if self.hidden:                  # nothing inside a script, style, template, noscript or the title is read
            return
        if tag == "input" and a.get("value", "").strip():
            self.values.append(" ".join(a["value"].split()))
        for key in ("id", "name", "for"):
            name = item_name(a.get(key))
            if name:
                self.items.setdefault(name, self.n)
        ident = a.get("id", "").strip()
        own = item_name(ident)
        own = own if own and ident in (own, own + "_DISPLAY") else None     # the item's own element: its value
        field = a.get("name", "").strip() if tag in ("input", "select", "textarea", "button") else ""
        for name in (own, field if item_name(field) == field else None):
            if name:
                self.shown_items.add(name)          # the page shows this item: its label can be told from a value
                if tag == "input":
                    self._keep(name, 2, a.get("value", ""))
        if tag in BREAK_TAGS:
            for c in self.open:
                c.raw.append(BREAK)
        if tag in ("select", "option", "optgroup"):     # a select list's value: the option marked selected
            self._end_option()
            if tag == "select":
                named = own or (field if item_name(field) == field else None)
                self._select = None if any(c.kind == "label" for c in self.open) else named
            elif tag == "option" and self._select and "selected" in a:
                self._option = []
        for key in ("href", "src", "action"):      # an item an address names (f?p=...:P34251_X:...): its name only
            for name in ITEM_IN_ADDRESS.findall(a.get(key, "")):
                self.items.setdefault(name, self.n)
        # a cell or a list entry the page leaves open ends at the next one, so a header never takes a cell's text
        if tag in ("td", "th", "tr"):
            self._close({"td", "th"})
        elif tag in ("dt", "dd"):
            self._close({"dt", "dd"})
        if tag == "thead":
            self.thead += 1
        for c in self.open:
            if c.tag == tag:
                c.depth += 1
        if tag in VOID:
            return
        cls = a.get("class", "")
        in_label = any(c.kind == "label" for c in self.open)
        in_value = any(c.kind == "value" for c in self.open)
        kind = item = None
        told = False
        if in_label:                 # an element inside a label can hold a value; the theme's hint is the label's
            kind = None if HINT.search(cls) else "value"
        elif own:                    # the element whose id is an item's name or the name and _DISPLAY
            kind = "value"
        elif tag == "label" or (ident.endswith("_LABEL") and item_name(ident)):
            kind = "label"
            item = item_name(ident) if ident.endswith("_LABEL") else None
            item = item or item_name(a.get("for"))
        elif tag == "th":            # a row's header can hold a value: kept as a value, never printed
            scope = a.get("scope", "").lower()
            told = bool(COLUMN.search(cls))
            kind = "column" if scope != "row" and (told or scope == "col" or self.thead) else "value"
        elif REGION.search(cls):
            kind = "region"
        elif tag in VALUE_TAGS or tag == "dt" or DISPLAY.search(cls):
            kind = "value"           # a list's term can hold a value too: never printed, kept as a value
        if kind:
            cap = _Capture(tag, kind, item, self.n, held=in_value and kind != "value", told=told)
            if kind == "value" and own and not in_label and tag != "select":    # a list's options are no value
                cap.own, cap.rank = own, 0 if ident == own + "_DISPLAY" else 1
            self.open.append(cap)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in HIDDEN:
            self.hidden = max(0, self.hidden - 1)
            return
        if self.hidden:
            return
        if tag == "thead":
            self.thead = max(0, self.thead - 1)
        if tag in BREAK_TAGS:
            for c in self.open:
                c.raw.append(BREAK)
        if tag in ("select", "option", "optgroup"):
            self._end_option()
            if tag == "select":
                self._select = None
        for c in [c for c in self.open if c.tag == tag]:
            c.depth -= 1
            if c.depth == 0:
                self._emit(c)
                self.open.remove(c)

    def handle_data(self, data):
        if self.hidden:
            return
        inner = bool(data.strip())
        if self._option is not None:
            self._option.append(data)
        for i, c in enumerate(self.open):
            c.text.append(data)
            c.raw.append(data)
            # a label or header with a value open inside it holds that value's text: never printed
            if inner and c.kind != "value" and any(d.kind == "value" for d in self.open[i + 1:]):
                c.held = True

    def close(self):
        super().close()
        for c in self.open:              # left open at the page's end: a value is kept, a label is never printed
            if c.kind == "value":
                self._emit(c)
        self.open = []
        self._option = self._select = None      # a select list the page never closes gives no value


def read_page(page: str) -> _Page:
    p = _Page()
    p.feed(page)
    p.close()
    return p


def shown(text: str, values) -> str:
    """The label as printed, or fixed words saying why it is withheld (module docstring)."""
    if not text:
        return "(empty)"
    if re.search(r"\d", text):
        return "[withheld: holds a digit]"
    if ADDRESS.search(text):              # an e-mail or web address, any dotted word, "at ... dot", "[at]"
        return "[withheld: holds an address]"
    if len(text) > LABEL_MAX_CHARS or len(text.split()) > LABEL_MAX_WORDS:
        return "[withheld: too long for a label]"
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in text):     # a terminal escape, a direction mark
        return "[withheld: holds a control character]"
    low = text.casefold()
    if any(re.search(r"(?<!\w)" + re.escape(v) + r"(?!\w)", low) for v in values):
        return HOLDS_VALUE
    return text


def told_shown(text: str, values, held: bool, told: bool) -> str:
    """A label or header as printed: withheld as holding a value when it stands inside a value or holds one, as not
    told from a value when the page does not tell it from one (an item the page does not show, no item, a header
    without the theme's class), else shown() (module docstring)."""
    if text and held:
        return HOLDS_VALUE
    out = shown(text, values)
    return NOT_TOLD if text and out == text and not told else out


def page_lines(page: str) -> list[str]:
    """The page's labels and item names in the page's order, as printed (module docstring)."""
    p = read_page(page)
    values = {v.casefold() for v in p.values if len(v) >= 3}
    item_label: dict[str, str] = {}
    lines: list[tuple[int, str]] = []
    for order, kind, item, text, held, told in p.entries:
        if kind in ("region", "column"):      # a region's title and a column header's text are never printed
            lines.append((order, kind))
            continue
        said = told_shown(text, values, held, told if kind == "column" else item in p.shown_items)
        if kind == "label" and item:
            item_label.setdefault(item, said)
            p.items.setdefault(item, order)
        else:
            lines.append((order, f"{kind}: {said}"))
    for item, order in p.items.items():
        label = item_label.get(item)
        lines.append((order, f"item {item}: {label}" if label is not None else f"item {item} (no label)"))
    return [line for _, line in sorted(lines, key=lambda x: x[0])]


def named_complaint_details(page: str) -> bool:
    """Whether the page's title or its first heading is Complaint Details (the words are not printed)."""
    t = re.search(r"(?is)<title\b[^>]*>(.*?)</title>", page)
    h = re.search(r"(?is)<h1\b[^>]*>(.*?)</h1>", page)
    return any(m and "complaint details" in " ".join(re.sub(r"<[^>]+>", " ", m.group(1)).split()).casefold()
               for m in (t, h))


# ---------------------------------------------------------------- the reads

def ask(url: str, sess, counter, deadline: float, redirects: bool = True
        ) -> tuple[int, CaseInsensitiveDict, str, bytes]:
    """(status, headers, final address, body) of one GET by the reader's route; the body (an answer under 400 only)
    held to the reader's page bound while it is received. redirects False: a redirect is answered, not followed (the
    columns probe follows only a redirect to the report page on this host itself)."""
    if time.monotonic() > deadline:
        raise _Stop("time")
    if not counter.take():
        raise _Stop("budget")
    r = http_get(url, get=sess.get, source_id=R.SOURCE_ID, headers=R.HEADERS, timeout=(20, 120), stream=True,
                 allow_redirects=redirects, request_budget=counter, residential=False)
    try:
        status = int(r.status_code)
        headers = CaseInsensitiveDict(dict(r.headers or {}))
        body, n = [], 0
        if status < 400:
            for piece in r.iter_content(1 << 16):
                n += len(piece)
                if n > R.MAX_PAGE_BYTES:
                    raise _Stop("too large")
                body.append(piece)
                if time.monotonic() > deadline:
                    raise _Stop("time")
        final = str(getattr(r, "url", "") or "")
    finally:
        r.close()
    return status, headers, final, b"".join(body)


def _bot_page(headers, body: bytes) -> bool:
    """The transport's own recognizer (http_fallback._bot) on an answer it handed on: a direct read without the proxy
    service is not judged there."""
    from http_fallback import _bot

    class _Answer:
        pass
    answer = _Answer()
    answer.headers = headers
    try:
        return bool(_bot(answer, body))
    except Exception:  # noqa: BLE001 - a recognizer failure is no verdict; the page checks below still apply
        return False


def verdict(status: int, headers, final: str, body: bytes) -> str | None:
    """None for the complaint's page; else the kind of stop (module docstring)."""
    if (headers.get("x-amzn-waf-action") or "").strip().lower() in {"challenge", "captcha"} \
            or (headers.get("cf-mitigated") or "").strip().lower() == "challenge" \
            or (status == 202 and not body.strip()):
        return "challenge"
    if status != 200:                    # 400 and over, and any answer but the page's own 200
        return "refused"
    if _bot_page(headers, body):
        return "challenge"
    parts = urlsplit(final)
    if PASSWORD.search(body) or SIGN_IN_PAGE.search("?" + parts.query) \
            or re.search(r"(?i)/login(?:[/.]|$)", parts.path or ""):
        return "sign-in"
    if (parts.hostname or "").lower() != R.HOST or not ON_PAGE.search("?" + parts.query):
        return "elsewhere"
    return None


def failure(e: BaseException) -> tuple[str, int | None, str]:
    """(kind of stop, HTTP status or None, the failure's fixed kind) of a transport error; never its words."""
    m = re.match(r"HTTP (\d{3}) at ", str(e))       # the transport's fixed words for the status it ended on
    if m:
        code = int(m.group(1))
        if code == 202:
            return "challenge", code, ""
        # an answer cut short (a 200 cut mid-body, a redirect then a lost connection) is no refusal of the host
        return ("refused", code, "") if code >= 400 else ("failed", code, "incomplete")
    kind = error_category(e)
    return "failed", None, kind if kind in CATEGORIES else "failed"


# ---------------------------------------------------------------- tn-columns: the complaint list's report page

# The columns probe (probe=tn-columns, `python -m ingest.tn_tdec_page_probe columns`): what the complaint list's own
# report page (page 34250, the reader's window address) tells of its columns, by the reader's route, before a ruling
# on whether a bulk read can replace the complaint pages. One page, a second only as below, never a third. A page
# is asked by common.http_get, whose tier tries for a plain refusal (direct, data centre, ISP; never residential) are
# the transport's; a redirect is followed only to page 34250 of this host itself, at most REDIRECT_HOPS times for the
# first page, never for the second.
#   - the CSV's columns are known from the daily read (the reader's COLUMNS): printed as known, never asked again;
#   - from the one answer: the report's visible column headers; whether its markup carries a column chooser entry
#     (present, absent, not determinable); the saved or alternative reports its selector lists, with their number;
#     the download formats its settings name; whether its settings list columns beyond the visible ones, and their
#     labels if they do. Every label passes shown() against the page's values (its cells, terms' values, text areas,
#     list values, options outside the report selector, input values) and against every other string of the
#     report's settings (an identifier, a token), so a value or a token is withheld in fixed words;
#   - the report's settings are the object the page passes to its interactiveReport(...) call, read as JSON from the
#     script's code with its comments taken out; a setting that cannot be read so is "not determinable";
#   - a second page only when the selector lists a report other than the default (the option marked selected, else
#     the first, as HTML shows it) AND the page links that report by name with a request in the form APEX documents
#     (IR_REPORT_<alias> or IR[<region>]_REPORT_<alias>), on this host's /dataviewers/f, with the p argument alone and
#     the reader's own session or none. The address asked is built here from that request and the reader's session;
#     nothing else of the link is used;
#   - the column chooser's own call (the report's AJAX call with values the page's script carries) is never made;
#     where the chooser is present and the settings list no columns, the probe says so in fixed words.
COLUMNS_PREFIX = "tn-columns-probe:"
COLUMNS_ASKS = 2                 # pages of the probe's own: the report page, and one alternative report at most
REDIRECT_HOPS = 1                # the host's one redirect into its new session (the reader's REPORT read, step 1)
REPORT_PAGE = re.compile(r"[?&]p=2005:34250(?::|&|$)")
FORMATS = ("CSV", "HTML", "XLSX", "XLS", "PDF", "RTF", "XML", "JSON", "EMAIL")
IR_REQUEST = re.compile(r"IR(?:\[[A-Za-z0-9_]{1,64}\])?_REPORT_[A-Za-z0-9_]{1,64}")
ALIAS_P = re.compile(r"2005:34250:(\d{6,20})?:(" + IR_REQUEST.pattern + r")(?::*)")
CHOOSER_KEYS = ("selectColumns", "columnChooser", "showColumns", "columnsMenu", "columns")
CHOOSER_ID = re.compile(r"(?i)_(?:column_chooser|select_columns|columns_dialog)$|^apexir_COLUMNS$")
FORMAT_KEYS = ("download", "downloadFormats", "dlFormats", "formats")
NUMBERED = re.compile(r"^\s*\d{1,3}\.\s+")       # APEX numbers its saved reports ("1. Primary Report")
REPORT_CALL = re.compile(r"\binteractiveReport\s*\(\s*")
STOPS_COLUMNS = {**STOPS, "elsewhere": "another page of the application answered, not the complaint list's report; "
                                       "nothing is retried another way",
                 "redirect": "the host answered with a redirect away from the report page; it is not followed and "
                             "nothing is retried another way",
                 "third": "the probe asks two pages at most; nothing more is asked"}
VALUE_TEXT_TAGS = {"td", "dd", "textarea", "pre", "li"}
DISPLAY_ONLY = re.compile(r"(?:^|\s)(?:display_only|apex-item-display-only)(?:\s|$)")


def csay(line: str) -> None:
    print(f"{COLUMNS_PREFIX} {line}", flush=True)


def js_code(text: str) -> str:
    """A script's code with its comments taken out (/* ... */ and // to the line's end, outside strings)."""
    out, i, n, quote = [], 0, len(text), None
    while i < n:
        c = text[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
        elif c in "\"'`":
            quote = c
            out.append(c)
            i += 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def js_strings(code: str) -> tuple[str, list[str]]:
    """(the code with every string literal's contents blanked, same length; the string literals' contents)."""
    out, lits, i, n, quote, cur = [], [], 0, len(code), None, []
    while i < n:
        c = code[i]
        if quote:
            if c == "\\" and i + 1 < n:
                cur.append(code[i:i + 2])
                out.append("  ")
                i += 2
                continue
            if c == quote:
                quote = None
                lits.append("".join(cur))
                out.append(c)
            else:
                cur.append(c)
                out.append(" " if c != "\n" else "\n")
            i += 1
        elif c in "\"'`":
            quote, cur = c, []
            out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out), lits


class _Report(HTMLParser):
    """The report page's visible column headers, the values it shows, its saved-report selector, the links with a
    documented report request (their address and text), the ids of its elements, and its scripts' code."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.headers: list[str] = []
        self.groups = 0           # control break rows: a header cell over the row, "Column : Value"; never printed
        self.values: list[str] = []
        self.reports: list[tuple[str, str, bool]] = []        # (group label, option text, marked selected)
        self.links: list[tuple[str, str]] = []                # (href, text) of a link with a report request
        self.ids: set[str] = set()
        self.scripts: list[str] = []
        self.actions = False
        self._th: list[str] | None = None
        self._group_th = False
        self._value: list[tuple[str, list[str]]] = []
        self._script: list[str] | None = None
        self._select = 0          # 1 inside the saved-report selector, 2 inside another select
        self._group = ""
        self._option: tuple[list[str], bool] | None = None
        self._link: tuple[str, list[str]] | None = None
        self._hidden = 0

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "script":
            self._script = []
            return
        if tag in ("style", "template", "noscript", "title"):
            self._hidden += 1
            return
        cls = a.get("class", "")
        if "a-IRR-button--actions" in cls:
            self.actions = True
        if tag == "input" and a.get("value") and (a.get("type") or "").lower() not in ("submit", "button", "reset"):
            self.values.append(" ".join(a["value"].split()))
        if tag in ("option", "optgroup") and self._option is not None:
            self._end_option()                       # an option's end tag may be left out
        if tag == "th" and re.search(r"(?:^|\s)a-IRR-header(?:\s|$)", cls):
            # a control break's row is a header cell too, over the row ("Column : Value"): a value, never a header
            try:
                span = int((a.get("colspan") or "1").strip() or "1")
            except ValueError:
                span = 2
            self._group_th = bool(re.search(r"(?i)group|break", cls)) or span > 1
            self._th = []
        elif tag in VALUE_TEXT_TAGS or (tag not in VOID and (DISPLAY_ONLY.search(cls)
                                                               or a.get("id", "").endswith("_DISPLAY"))):
            self._value.append((tag, []))
        elif tag == "select":
            self._select = 1 if a.get("id", "").endswith("_saved_reports") else 2
        elif tag == "optgroup" and self._select == 1:
            self._group = " ".join(a.get("label", "").split())
        elif tag == "option" and self._select:
            self._option = ([], "selected" in a)
        elif tag == "a" and "href" in a:
            self._link = (a["href"], [])

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.scripts.append("".join(self._script))
            self._script = None
        elif tag in ("style", "template", "noscript", "title"):
            self._hidden = max(0, self._hidden - 1)
        elif tag == "th" and self._th is not None:
            text = " ".join("".join(self._th).split())
            if self._group_th:
                self.groups += 1
                if text:
                    self.values.append(text)     # held against every label, printed nowhere
            else:
                self.headers.append(text)
            self._th, self._group_th = None, False
        elif self._value and self._value[-1][0] == tag:
            v = " ".join("".join(self._value.pop()[1]).split())
            if v:
                self.values.append(v)
        elif tag == "option" and self._option is not None:
            self._end_option()
        elif tag == "select":
            if self._option is not None:
                self._end_option()
            self._select, self._group = 0, ""
        elif tag == "a" and self._link is not None:
            href, text = self._link
            if IR_REQUEST.search(href):
                self.links.append((href, " ".join("".join(text).split())))
            self._link = None

    def _end_option(self):
        text = " ".join("".join(self._option[0]).split())
        if self._select == 1:
            self.reports.append((self._group, text, self._option[1]))
        elif text:
            self.values.append(text)
        self._option = None

    def close(self):
        super().close()
        if self._option is not None:
            self._end_option()

    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)
            return
        if self._hidden:
            return
        if self._option is not None:
            self._option[0].append(data)
        if self._th is not None:
            self._th.append(data)
        for _, parts in self._value:
            parts.append(data)
        if self._link is not None:
            self._link[1].append(data)


def read_report(page: str) -> _Report:
    r = _Report()
    r.feed(page)
    r.close()
    return r


def report_settings(r: _Report) -> dict | None:
    """The object the page passes to its interactiveReport(...) call, read as JSON from the script's code (comments
    out); None when there is none or it cannot be read so."""
    for s in r.scripts:
        code = js_code(s)
        masked, _ = js_strings(code)
        for m in REPORT_CALL.finditer(masked):
            if code[m.end():m.end() + 1] != "{":
                continue
            try:
                obj, _ = json.JSONDecoder().raw_decode(code, m.end())
            except ValueError:
                continue
            if isinstance(obj, dict):
                return obj
    return None


def _walk(obj):
    """Every (key, value) pair of a settings object, at any depth."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def chooser_words(r: _Report, settings: dict | None) -> str:
    """Whether the page carries a column chooser entry, in fixed words: an element of the chooser's id or a setting
    true (present), a setting false or no Actions menu at all (absent), else not determinable."""
    if any(CHOOSER_ID.search(i) for i in r.ids):
        return "present"
    flags = [v for k, v in _walk(settings or {}) if k in CHOOSER_KEYS and isinstance(v, bool)]
    if True in flags:
        return "present"
    if False in flags or not r.actions:
        return "absent"
    return "not determinable"


def download_formats(settings: dict | None) -> list[str] | None:
    """The download formats the report's settings name, in FORMATS' words and order; None when there are no
    settings to read."""
    if settings is None:
        return None
    found = set()
    for k, v in _walk(settings):
        if k in FORMAT_KEYS:
            for x in (v if isinstance(v, list) else [v] if isinstance(v, str) else []):
                if isinstance(x, str) and x.strip().upper() in FORMATS:
                    found.add(x.strip().upper())
    return [f for f in FORMATS if f in found]


def listed_columns(settings: dict | None) -> list[str] | None:
    """The labels of the "columns" list in the report's settings, or None when the settings list none."""
    labels = []
    for k, v in _walk(settings or {}):
        if k == "columns" and isinstance(v, list):
            for c in v:
                if isinstance(c, dict):
                    lab = c.get("label", c.get("heading"))
                    if isinstance(lab, str):
                        labels.append(" ".join(lab.split()))
    return labels or None


def setting_strings(settings: dict | None) -> set[str]:
    """Every string of the settings but the column labels themselves: an identifier or a token a label must not
    repeat."""
    out = set()

    def walk(obj, key=None, in_column=False):
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, k, in_column)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, key, in_column or key == "columns")
        elif isinstance(obj, str) and not (in_column and key in ("label", "heading")):
            if len(obj.strip()) >= 3:
                out.add(obj.strip().casefold())
    walk(settings or {})
    return out


def script_strings(r: _Report, settings: dict | None) -> set[str]:
    """Every string literal of the page's scripts (comments out) that is used for something besides a column label of
    the report's settings: a string written as often as it is a listed label is that label; one written more often is
    also something else (a token, an identifier) and is withheld wherever a label repeats it."""
    from collections import Counter
    lits = Counter()
    for s in r.scripts:
        for x in js_strings(js_code(s))[1]:
            try:
                x = json.loads(f'"{x}"')
            except ValueError:
                pass
            x = " ".join(str(x).split()).casefold()
            if len(x) >= 3:
                lits[x] += 1
    labels = Counter(" ".join(x.split()).casefold() for x in listed_columns(settings) or [])
    return {x for x, n in lits.items() if n > labels.get(x, 0)}


def report_verdict(status: int, headers, final: str, body: bytes) -> str | None:
    """None for the complaint list's report page; else the kind of stop (as verdict(), page 34250)."""
    v = verdict(status, headers, final, body)
    if v not in (None, "elsewhere"):        # a challenge, a sign-in or a refusal, as for the complaint pages
        return v
    parts = urlsplit(final)
    return None if (parts.hostname or "").lower() == R.HOST and REPORT_PAGE.search("?" + parts.query) else "elsewhere"


def report_address(href: str, session: str) -> str | None:
    """The address of another report as the probe asks it: built from the link's request in the form APEX documents
    (IR_REPORT_<alias>, IR[<region>]_REPORT_<alias>) and the reader's own session, only when the link is this host's
    /dataviewers/f with the p argument alone and carries the reader's session or none; else None."""
    parts = urlsplit(href.strip())
    if parts.scheme or parts.netloc:
        if parts.scheme != "https" or (parts.hostname or "").lower() != R.HOST or parts.port is not None \
                or parts.username or parts.password:
            return None
        path = parts.path
    else:
        path = "/dataviewers/" + parts.path if not parts.path.startswith("/") else parts.path
    if path not in ("/dataviewers/f",) or parts.fragment:
        return None
    from urllib.parse import parse_qsl
    q = parse_qsl(parts.query, keep_blank_values=True)
    if len(q) != 1 or q[0][0] != "p":
        return None
    m = ALIAS_P.fullmatch(q[0][1])
    if not m or (m.group(1) and m.group(1) != session) or not session:
        return None
    return R.BASE + f"f?p=2005:34250:{session}:{m.group(2)}"


# the fields of APEX's f?p argument after the session, in order, by the words a refused redirect names them with
P_FIELDS = ("request", "debug", "clear cache", "item names", "item values")
DIFFERS = ("scheme", "host", "path", "arguments besides p", "application or page", "session number missing or malformed",
           "request", "debug", "clear cache", "item names", "item values", "more fields than asked",
           "no Location header")


def redirect_differences(asked: str, location: str | None) -> list[str]:
    """[] when a redirect is the host's own into a new session, else what differs, in DIFFERS' fixed words (never a
    part of the address). The rule: https, this host, no port, no user, no fragment, path /dataviewers/f, the argument
    p alone; p's application and page 2005 and 34250; a session number of 6 to 20 digits where the asked address had
    none; every later field the asked one or empty; no field the asked address lacks. So a debug field going from NO to
    empty passes (the reader's own test models the host's final address so: ":::CIR:" where page_url writes
    "::NO:CIR:"); a request added, another page, another clear cache word, other item names or values do not."""
    from urllib.parse import parse_qsl
    if not location:
        return ["no Location header"]
    try:
        a, b = urlsplit(asked), urlsplit(location)
    except ValueError:                   # an authority urlsplit cannot read (an open bracket): another host
        return ["host"]
    out = []
    if b.scheme != "https":
        out.append("scheme")
    try:
        port = b.port
    except ValueError:                   # a port that is no number: another host, said in the fixed word
        port = -1
    if (b.hostname or "").lower() != R.HOST or port is not None or b.username or b.password:
        out.append("host")
    if b.path != "/dataviewers/f":
        out.append("path")
    qa, qb = parse_qsl(a.query, keep_blank_values=True), parse_qsl(b.query, keep_blank_values=True)
    if b.fragment or len(qb) != 1 or qb[0][0] != "p":
        out.append("arguments besides p")
    pa = qa[0][1] if len(qa) == 1 and qa[0][0] == "p" else ""
    pb = next((v for k, v in qb if k == "p"), "")
    fa, fb = pa.split(":"), pb.split(":")
    if fb[:2] != ["2005", "34250"] or fa[:2] != ["2005", "34250"]:
        out.append("application or page")
    if len(fa) < 3 or fa[2] != "" or len(fb) < 3 or re.fullmatch(r"\d{6,20}", fb[2]) is None:
        out.append("session number missing or malformed")
    for i, word in enumerate(P_FIELDS, 3):
        got = fb[i] if i < len(fb) else ""
        want = fa[i] if i < len(fa) else ""
        if got and got != want:
            out.append(word)
    # any field past the asked address's, an empty one included (a trailing ":" or "%3A"), or past the five named
    if len(fb) > max(len(fa), 3) or len(fb) > 3 + len(P_FIELDS):
        out.append("more fields than asked")
    return [w for w in DIFFERS if w in out]


def into_session(asked: str, location: str) -> bool:
    """Whether a redirect is the host's own into a new session (redirect_differences finds nothing)."""
    return not redirect_differences(asked, location)


def report_lines(r: _Report, where: str, values: set[str]) -> list[str]:
    out = [f"{where}: {len(r.headers)} visible column headers"]
    if r.groups:
        out.append(f"{where}: {r.groups} group header rows, withheld")
    out += [f"  column: {shown(h, values)}" for h in r.headers]
    return out


def columns_main(session=None) -> int:
    from http_fallback import BotCheck, Deferred, RequestBudgetSpent, take_barriers, take_route
    from ingest.echo_pacing import Requests
    csay(f"the complaint list's report page of {R.HOST} (page 34250) by the hourly reader's route; labels only")
    csay("known from the daily read, not asked: the CSV's columns: " + ", ".join(R.COLUMNS))
    counter, deadline = Requests(MAX_REQUESTS), time.monotonic() + WALL_S
    sess = session if session is not None else requests.Session()
    sess.headers.update(R.HEADERS)
    asks = 0

    def one(url: str, where: str, hops: int):
        """One page of the probe's own: its answer's text and final address, or None after a stop in fixed words.
        A redirect is followed only to page 34250 of this host, at most hops times."""
        nonlocal asks
        if asks >= COLUMNS_ASKS:             # never a third page, whatever a page lists
            csay(f"{where}: stopped: " + STOPS_COLUMNS["third"])
            return None
        asks += 1
        status, kind, stop, page, final = None, "", None, None, url
        try:
            for hop in range(hops + 1):
                status, headers, final_at, body = ask(url, sess, counter, deadline, redirects=False)
                if status in (301, 302, 303, 307, 308):
                    loc = (headers.get("location") or "").strip()
                    # the address as Requests would ask it: resolved against the asked address as a browser does, its
                    # characters quoted as Requests quotes them (a tab is sent as %09, so it is judged as %09)
                    # (quoted first: urljoin itself drops a tab or a line break, which Requests would send quoted)
                    try:
                        nxt = urljoin(url, requests.utils.requote_uri(loc)) if loc else ""
                    except ValueError:           # an address urljoin cannot read: judged as written ("host")
                        nxt = loc
                    why = ["a second redirect" if hops else "a redirect on a page that follows none"] \
                        if hop >= hops else redirect_differences(url, nxt or None)
                    if why:
                        csay(f"{where}: HTTP {status}: redirect not followed; differs in: {', '.join(why)}"
                             if hop < hops else f"{where}: HTTP {status}: redirect not followed: {why[0]}")
                        stop = "redirect"
                        break
                    url = nxt
                    continue
                final = final_at or url
                stop = report_verdict(status, headers, final, body)
                page = body
                break
        except BotCheck:
            stop = "challenge"
        except Deferred:
            stop = "deferred"
        except RequestBudgetSpent:
            stop = "budget"
        except _Stop as e:
            stop = e.kind
        except (requests.RequestException, OSError, ValueError) as e:
            stop, status, kind = failure(e)
        route = take_route(R.SOURCE_ID)
        if stop:
            notes = take_barriers(R.SOURCE_ID)
            if stop == "refused" and any(str(n).startswith("bot check") for n in notes):
                stop = "challenge"
            if stop == "refused" and counter.spent:
                stop = "budget"
            csay(f"{where}: " + (f"HTTP {status}: " if isinstance(status, int) else "") + "stopped: "
                 + STOPS_COLUMNS[stop].format(kind=kind or "failed"))
            csay(f"stopped: pages asked {asks}; requests made: {counter.made}")
            return None
        csay(f"{where}: HTTP {status}, {len(page)} bytes, route {route if route in TIERS else 'direct'}, "
             f"whole page {'yes' if b'</html>' in page.lower() else 'no'}")
        return page.decode("utf-8", errors="replace"), final

    got = one(R.page_url("window"), "report page", REDIRECT_HOPS)
    if got is None:
        return 1
    text, final = got
    try:
        r = read_report(text)
        settings = report_settings(r)
    except Exception:  # noqa: BLE001 - fixed words only; the page's text never reaches the log
        csay("report page: the page could not be read for labels")
        take_barriers(R.SOURCE_ID)
        return 1
    values = {v.casefold() for v in r.values if len(v) >= 3} | setting_strings(settings) | script_strings(r, settings)
    for line in report_lines(r, "report page", values):
        csay(line)
    chooser = chooser_words(r, settings)
    csay(f"report page: column chooser entry: {chooser}")
    named = [(g, NUMBERED.sub("", o), sel) for g, o, sel in r.reports]
    default = next((i for i, x in enumerate(named) if x[2]), 0)     # as HTML shows a list: the marked option, else the first
    csay(f"report page: saved or alternative reports listed: {len(named)}")
    for i, (g, o, _) in enumerate(named):
        csay(f"  report: {shown(o, values)}" + (f" (group: {shown(g, values)})" if g else "")
             + (" (the one shown)" if i == default else ""))
    formats = download_formats(settings)
    csay("report page: download formats named: " + ("not determinable (no report settings read)" if formats is None
                                                    # a format is a word of FORMATS, read from the settings it
                                                    # is written in: held against the page's own values
                                                    else ", ".join(shown(f, {v.casefold() for v in r.values
                                                                             if len(v) >= 3}) for f in formats)
                                                    if formats
                                                    else "none in the settings"))
    listed = listed_columns(settings)
    if listed is None:
        csay("report page: a list of the report's columns beyond the visible ones: "
             + ("none in the settings" if settings is not None else "not determinable (no report settings read)"))
        if chooser == "present":
            csay("report page: the column chooser's own call (the report's AJAX call with values the page's script "
                 "carries) is the only way to its list; not made")
    else:
        csay(f"report page: a list of the report's columns in its settings: {len(listed)}")
        for label in listed:
            csay(f"  listed column: {shown(label, values)}")
    others = {o.casefold() for i, (_, o, _) in enumerate(named) if i != default and o}
    if not others:
        csay(f"done: pages asked {asks}; requests made: {counter.made}; no other report listed")
        take_barriers(R.SOURCE_ID)
        return 0
    sm = R.SESSION.search(final)
    session_id = sm.group(1) if sm else ""
    url = next((u for u in (report_address(h, session_id) for h, txt in r.links
                            if NUMBERED.sub("", txt).casefold() in others) if u), None)
    if url is None:
        csay("report page: another report is listed; the page links none of them by name with a request in the form "
             "APEX documents (IR_REPORT_<alias>) on this host and the reader's session; not asked")
        csay(f"done: pages asked {asks}; requests made: {counter.made}")
        take_barriers(R.SOURCE_ID)
        return 0
    time.sleep(R.PAUSE_S)
    got = one(url, "other report", 0)
    if got is None:
        return 1
    try:
        r2 = read_report(got[0])
        s2 = report_settings(r2)
    except Exception:  # noqa: BLE001
        csay("other report: the page could not be read for labels")
        take_barriers(R.SOURCE_ID)
        return 1
    for line in report_lines(r2, "other report", {v.casefold() for v in r2.values if len(v) >= 3} | setting_strings(s2)
                             | script_strings(r2, s2)):
        csay(line)
    take_barriers(R.SOURCE_ID)
    csay(f"done: pages asked {asks}; requests made: {counter.made}")
    return 0


# ---------------------------------------------------------------- the run

def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["columns"]:
        return columns_main(session)
    if argv:
        say("takes no arguments but columns")
        return 2
    from http_fallback import BotCheck, Deferred, RequestBudgetSpent, take_barriers, take_route
    from ingest.echo_pacing import Requests
    proxies = bool(os.environ.get("WEBSHARE_SOCKET") or os.environ.get("WEBSHARE_API"))
    say(f"two complaint pages of {R.HOST} (page 34251, Complaint Details) by the hourly reader's route; "
        "labels and item names only")
    say(f"proxy service: {'yes' if proxies else 'no'}")
    counter, deadline = Requests(MAX_REQUESTS), time.monotonic() + WALL_S
    sess = session if session is not None else requests.Session()
    sess.headers.update(R.HEADERS)
    read = 0
    for i, cid in enumerate(PAGES, 1):
        where = f"page {i} of {len(PAGES)}"
        if i > 1:
            time.sleep(R.PAUSE_S)
        status, kind, stop = None, "", None
        try:
            status, headers, final, body = ask(R.DETAIL_URL.format(cid=cid), sess, counter, deadline)
            stop = verdict(status, headers, final, body)
        except BotCheck:
            stop = "challenge"
        except Deferred:
            stop = "deferred"
        except RequestBudgetSpent:
            stop = "budget"
        except _Stop as e:
            stop = e.kind
        except (requests.RequestException, OSError, ValueError) as e:
            stop, status, kind = failure(e)
        route = take_route(R.SOURCE_ID)
        if stop:
            notes = take_barriers(R.SOURCE_ID)          # ends the session too: nothing more is asked
            if stop == "refused" and any(str(n).startswith("bot check") for n in notes):
                stop = "challenge"
            if stop == "refused" and counter.spent:
                stop = "budget"
            say(f"{where}: " + (f"HTTP {status}: " if isinstance(status, int) else "") + "stopped: "
                + STOPS[stop].format(kind=kind or "failed"))
            say(f"stopped: {read} of {len(PAGES)} pages read; requests made: {counter.made}; the report page not asked")
            return 1
        text = body.decode("utf-8", errors="replace")
        try:
            lines = page_lines(text)
        except Exception:  # noqa: BLE001 - fixed words only; the page's text never reaches the log
            lines = None
        say(f"{where}: HTTP {status}, {len(body)} bytes, route {route if route in TIERS else 'direct'}, "
            f"whole page {'yes' if b'</html>' in body.lower() else 'no'}, "
            f"Complaint Details {'yes' if named_complaint_details(text) else 'no'}")
        say(f"{where}: the page could not be read for labels" if lines is None else
            f"{where}: {len(lines)} labels and item names in the page's order" if lines else
            f"{where}: no labels or item names found")
        for line in lines or ():
            say(f"  {line}")
        read += 1
    take_barriers(R.SOURCE_ID)                           # the session the first page opened ends with the probe
    say(f"done: {read} of {len(PAGES)} pages read; requests made: {counter.made}; the report page not asked")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - no exception's words or traceback reach the public log
        say("stopped: the probe failed")
        sys.exit(1)
