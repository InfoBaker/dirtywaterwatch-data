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

import os
import re
import sys
import time
import unicodedata
from html.parser import HTMLParser
from urllib.parse import urlsplit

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

def ask(url: str, sess, counter, deadline: float) -> tuple[int, CaseInsensitiveDict, str, bytes]:
    """(status, headers, final address, body) of one GET by the reader's route; the body (an answer under 400 only)
    held to the reader's page bound while it is received."""
    if time.monotonic() > deadline:
        raise _Stop("time")
    if not counter.take():
        raise _Stop("budget")
    r = http_get(url, get=sess.get, source_id=R.SOURCE_ID, headers=R.HEADERS, timeout=(20, 120), stream=True,
                 allow_redirects=True, request_budget=counter, residential=False)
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


# ---------------------------------------------------------------- the run

def main(argv=None, session=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv:
        say("takes no arguments")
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
