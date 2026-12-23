"""Delaware DNREC's public notices of applications for CAFO general permit coverage -> data/build/operations/
de-dnrec-cafo-notices.json.

Source (registry de-dnrec-cafo-notices; public web pages, no sign-in, no token)
  The Department of Natural Resources and Environmental Control (DNREC) posts a public notice each time a batch of
  farms applies for coverage under its general permits for concentrated animal feeding operations, with the
  Department of Agriculture's Nutrient Management Program. TAG, the department's page of pages tagged "cafo", lists
  every such notice with the other CAFO notices (a draft permit, a hearing) and each notice's Spanish and Haitian
  Creole copies. A notice of applications says, in the department's words (the notice WR20260399, read 2026-12-22):
  "hereby give notice that the following farms have applied for coverage under the National Pollutant Discharge
  Elimination System (NPDES) General Concentrated Animal Feeding Operation (CAFO) Permits", and below its table
  "DNREC proposes to authorize General NPDES CAFO permit coverage ... to the above referenced farms". So a row is a
  farm that applied for coverage, named in the notice on the notice's date; the notice does not say whether coverage
  was granted, and nothing here says so.
  The notices are HTML pages; the shared base reads ArcGIS layers and CSV files, so this module reads the tag page and
  each notice's table, or its farms written as text, itself (TableParser), through the shared fetch
  (operations.base.fetch: the pipeline's transport, its pause and its request budget).

A run: the tag page, every further tag page its pagination links to, then every English notice they list (11 requests on 2026-12-22: the tag page and ten notices;
about 0.8 MB). A notice page that is the host's firewall answer ("Request Rejected", served with status 200 to some
networks) fails the read (refused), as does a tag page without its "Pages Tagged With" heading or with no notice.

Which notices are read
  - A notice whose text holds STATUS_SENTENCE ("the following farms have applied for coverage") and a table whose
    header is HEADER: each farm row is read (five notices on 2026-12-23: 2021-11-17, 2022-03-23, 2024-12-04,
    2025-09-03, 2026-10-21; 162 farms).
  - A notice with that sentence and no such table: published before 2021 (TEXT_BEFORE), its farms written as text
    are read block by block (the notice of 2019-01-30: 24 farms); published later it fails the read (columns), as
    the table's form changed.
  - A notice with such a table and without the sentence fails the read (unknown_word): its rows would be a status the
    reader does not know.
  - Any other notice (a draft permit, a hearing) holds no farms and is counted, when the page carries its own
    "Published:" line or a "DNREC Notice No.": a listed page with neither and no farm table (a "temporarily
    unavailable" answer, an error page) fails the read (malformed), so no partial list of farms is ever kept.
  - The Spanish and Haitian Creole copies (addresses ending -espanol/ or -kreyol/) repeat an English notice and are
    not read.

The table: Farm Name and Address | Owner/Operator Name and Address | Animal Type | Animal Number | Watershed. A farm
with a second kind of animal has a second row holding only Animal Type and Animal Number (the other cells span both
rows). Cell text is read as the page shows it: each line (a <br> ends one) with its white space made single blanks,
the line trimmed (HTML collapses white space when it shows a page).

The farms in text (the notice of 2019-01-30): the page's visible text in lines (a <br>, a paragraph or a division
ends one), each farm a block of them (farms_in_text): "Farm Name and Address:", then three lines, the farm's name,
its street and "Town, Delaware 19963" (24 of 24 farms on 2026-12-23); "Owner/Operator Name and Address", with or
without a colon, then lines that are skipped to the next label and never read; "Animal Type: C" and "Animal Number:
110,800", a pair for each kind; "Watershed: ...". The notice's stated count is the number of times its visible text,
the Owner/Operator blocks left out unread, holds the heading "Farm Name and Address": a read whose heading lines or
farms differ from it fails (count_mismatch). A block of any other form (not a name, a street and a town; two towns;
a missing Animal Type or Animal Number; a label out of order) fails the read (malformed), as does a label's words
(TEXT_WORDS, in any case, with or without a colon) joined into a value, in a farm's three lines, before the first farm
or after the last, and a notice of applications in text with no farm: no notice is ever read in part.

Record (operations/schema.py)
  source_key  the notice gives no permit, application or farm number. A farm is recognized across notices by its
              name and town, each folded (fold): lower case, apostrophes dropped, other punctuation and runs of
              blanks made one blank, and a word of four or more letters ending in a single "s" without it, so
              "Example Older Farms" and "Example Older Farm, " are one farm. The key is "f" and the first 16
              hexadecimal digits of the SHA-256 of the folded name and folded town joined by a line feed (key_basis
              "farm name and town, case, punctuation and a plural ending folded").
              Still two records: a farm whose name changes by more than that folding (a word added, dropped or
              spelled otherwise), or that moves town.
              Never one record: rows of one folded name and town whose street lines (the farm cell's lines between
              the name and the town, with case, apostrophes, punctuation and blanks folded, and a street suffix or a
              direction written in one form (fold_street: "Road" and "Rd" agree, "Roadside" is unchanged); no
              plural ending dropped, nothing taken from a house number) differ, in one notice or across notices;
              none of them is published (counted; the key, never the name, in the log), as the notices cannot say
              whether they are one farm or two. The street lines are compared only and never kept in a record.
              A farm named in more than one notice is one operation, read from the latest notice (by its published
              date), the earlier notices listed in its link ids. Rows of one key in the same latest notice are one
              operation only when they agree on every cell read; else none is published (counted).
  name        the first line of the Farm Name and Address cell (in text, the first line after the heading), as
              written. Where the notice names a person as the farm, that is the notice's own text and is kept as
              written.
  town        the last line of that cell ("Town, DE 19933"): the text before ", DE"; in text, the last line of the
              farm's three lines ("Town, Delaware 19963"): the text before ", Delaware" or ", DE". A table cell's
              last line of another form is no town (counted); in text it fails the read. The street line(s) between
              are compared only (above), never kept. No county: the notice gives none.
  animals     one entry per row, {label "Animal Number", kind, count}: the kind is the Animal Type as written,
              except the codes C, L and T, which are written in words ("Chickens", "Laying hens", "Turkeys") when the
              notice itself defines them ("125,000 chickens (C), 82,000 laying hens (L), or 55,000 turkeys (T)",
              every farm notice on 2026-12-22); a code the notice does not define stays as written (counted). The
              count is the number the cell writes with its thousands separators ("306,000" is 306000); a cell of
              another form is kept as written (counted).
  status      "applied for coverage", the notice's own words (STATUS_SENTENCE); norm.status not_stated (the notice
              says the farms applied, not that coverage is in force), so no record is drawn as in force by its
              status. No point in any case.
  dates       "Published" and, where the notice gives it, "Comments due": the notice's own lines ("Published: Oct.
              21, 2026", "Comments Due: Nov. 20, 2026") written YYYY-MM-DD; a notice without a "Published" line
              (the notice of 2019) takes the date part of the page's own datePublished.
  point       none: the notices give no map point (point_basis none; listed, not mapped).
  norm        family from the kinds by KIND_FAMILY (chickens, laying hens, turkeys poultry; beef and dairy cows
              cattle; horses other); a kind the table does not hold counts as none (counted); class none.
  link_ids    dnrec_notice: the notice's own number ("DNREC Notice No. WR20260399"), or, for a notice with no
              number, its address's path (notice_id): the last part of a page under /public-notices/, the date and
              the last part of a dated post ("2019/01/30/general-concentrated-animal-feeding-operation-permits"),
              as that last part alone is the 2021-11-17 notice's too; a list, latest first, when the farm is in
              several notices.
  record_url  none: a notice lists many farms and is not one operation's own record.

Fields not kept, and why
  The Owner/Operator Name and Address cell (a person's or company's name and mailing address): never read; the
  parser drops the cell as it reads the row. In text, the Owner/Operator block's lines are skipped to the next label:
  never kept, compared or counted. The farm's street address: compared to tell farms apart (above), never
  kept (the farm's name and town are kept). Watershed: the operation record has no field for a watershed (it is not a receiving water: the notices say
  "There are currently no known existing production area discharge points at these farms"). The notices' contact
  lines (the departments' addresses, telephone numbers and e-mail addresses) are never read.

Contact text: every cell the record uses that reads as a telephone number or an e-mail address is left blank and
counted (operations.base.blank_contact_groups).

Measured 2026-12-23 (the tag page and its ten English notices, read whole): 186 farms read (162 in five tables, 24 in
the text of the notice of 2019-01-30), 181 operations. Of the 24 farms in text, 19 are named in no other notice (one
of them under a name a later notice gives in another town, so two records) and five are named again in a later
notice at the same street: one in the notice of 2024-12-04 word for word, four in WR20250317 or WR20260399 with the
suffix written "Road" in 2019 and "Rd" later (one street once the suffix is in one form). Each of the five is one
operation, read from the later notice, both notices in its link ids. No row is withheld.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from operations.base import CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, fetch
from operations.schema import family_of, operation

SOURCE_ID = "de-dnrec-cafo-notices"
STATE = "DE"
VERSION = 3
SITE = "https://dnrec.delaware.gov"
TAG = SITE + "/tag/cafo/"
TAG_PAGE = re.compile(re.escape(TAG) + r"page/\d{1,3}/")
TAG_HEADING = 'Pages Tagged With: "cafo"'
TRANSLATION = re.compile(r"-(?:espanol|kreyol)/?$")
# a notice page's address: /public-notices/<name>/ or a dated post /YYYY/MM/DD/<name>/
NOTICE_PATH = re.compile(r"/(?:public-notices/[a-z0-9-]+|\d{4}/\d{2}/\d{2}/[a-z0-9-]+)/?")
HEADER = ("Farm Name and Address", "Owner/Operator Name and Address", "Animal Type", "Animal Number", "Watershed")
FARM, OWNER, KIND, NUMBER, WATERSHED = range(5)
STATUS_SENTENCE = "the following farms have applied for coverage"
STATUS_WORDS = "applied for coverage"
TEXT_FARM = "Farm Name and Address:"     # an older notice's farm in text (no table) opens with this label
TEXT_BEFORE = date(2021, 1, 1)           # a notice of applications without a table is read in text only before this
# a farm written as text (the notice of 2019-01-30): its heading, the farm's name, street lines and town, the
# Owner/Operator heading and its lines (never read), then each Animal Type and Animal Number, then the Watershed
# the notice's stated count: the times its visible text, the Owner/Operator blocks left out unread, holds this heading
TEXT_HEADING = "Farm Name and Address"
TEXT_FARM_LINE = re.compile(r"Farm Name and Address:?")
TEXT_OWNER_LINE = re.compile(r"Owner/Operator Name and Address:?")
TEXT_LABEL = re.compile(r"Farm Name and Address|Owner/Operator Name and Address|Animal Type:|Animal Number:|Watershed:")
# a label's words anywhere in a line, in any case, with or without a colon ("Watershed" only at a line's start or with
# its colon: a page's menus name the department's watershed division)
TEXT_WORDS = re.compile(r"farm name and address|owner/operator|animal type|animal number|watershed:|^watershed\b", re.I)
TEXT_KIND = re.compile(r"Animal Type:\s*(?P<v>\S.*)")
TEXT_NUMBER = re.compile(r"Animal Number:\s*(?P<v>\S.*)")
TEXT_WATERSHED = re.compile(r"Watershed:\s*(?P<v>.*)")
TEXT_TOWN = re.compile(r"(?P<town>.+?),\s*(?:Delaware|DE\.?)(?:\s+\d{5}(?:-\d{4})?)?")
# the elements that end a line of a page's text (TableParser.text_lines)
BLOCK = frozenset({"address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "footer", "form", "h1",
                   "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
                   "table", "td", "th", "tr", "ul"})
# the codes a notice defines in its sentence on CAFO sizes ("125,000 chickens (C), 82,000 laying hens (L), or 55,000
# turkeys (T)"): the code in words only when that notice's text holds the code's own definition
CODES = {"C": ("Chickens", "chickens (C)"), "L": ("Laying hens", "laying hens (L)"), "T": ("Turkeys", "turkeys (T)")}
KIND_FAMILY = {"chicken": "poultry", "chickens": "poultry", "laying hens": "poultry", "turkeys": "poultry",
               "turkey": "poultry", "beef cow": "cattle", "beef cows": "cattle", "dairy cow": "cattle",
               "dairy cows": "cattle", "horse": "other", "horses": "other"}
COUNT = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")
TOWN = re.compile(r"(?P<town>.+?),\s*DE\.?(?:\s+\d{5}(?:-\d{4})?)?")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                      "dec"), 1)}
DAY = r"([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),\s+(\d{4})"
PUBLISHED = re.compile(r"Published:\s*" + DAY)
COMMENTS_DUE = re.compile(r"Comments Due:\s*" + DAY)
DATE_PUBLISHED = re.compile(r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})T')
NOTICE_NO = re.compile(r"DNREC Notice No\.\s*(WR\d{6,10})")
KEY_BASIS = "farm name and town, case, punctuation and a plural ending folded"
# the words a street line is compared by in one form, whole words only: thirteen street suffixes and their standard
# abbreviations in USPS Publication 28 ("Way", in two street lines on 2026-12-23, is written "Wy" in no notice and is
# not in the table), and the four directions and theirs, as a line's whole first or last word only
STREET_SUFFIX = {"road": "rd", "street": "st", "avenue": "ave", "lane": "ln", "drive": "dr", "highway": "hwy",
                 "boulevard": "blvd", "court": "ct", "circle": "cir", "place": "pl", "parkway": "pkwy",
                 "terrace": "ter", "trail": "trl"}
STREET_DIRECTION = {"north": "n", "south": "s", "east": "e", "west": "w"}


def line(text: str) -> str:
    """A line of a cell as the page shows it: white space made single blanks, trimmed."""
    return " ".join(text.split())


class TableParser(HTMLParser):
    """The page's visible text, its links inside <h2> headings and all its links, its tables as rows of cells (each
    cell a list of lines, a <br> ending a line), with each cell's rowspan, and its visible text as lines (a <br> or a
    block element such as a paragraph or a division ending a line). Scripts and styles are not text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.links, self.all_links, self.tables = [], [], [], []
        self._lines = [""]
        self._hidden, self._h2, self._row, self._cell, self._table = 0, 0, None, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in BLOCK:
            self._lines.append("")
        if tag in ("script", "style", "template"):
            self._hidden += 1
        elif tag == "h2":
            self._h2 += 1
        elif tag == "a" and a.get("href"):
            self.all_links.append(a["href"])
            if self._h2:
                self.links.append(a["href"])
        elif tag == "table":
            self._table = []
            self.tables.append(self._table)
        elif tag == "tr" and self._table is not None:
            self._row = []
            self._table.append(self._row)
        elif tag in ("td", "th") and self._row is not None:
            try:
                span = int(a.get("rowspan") or 1)
            except ValueError:
                span = 1
            self._cell = {"lines": [""], "rowspan": max(1, min(span, 50))}
            self._row.append(self._cell)
        elif tag == "br":
            if self._cell is not None:
                self._cell["lines"].append("")
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self._lines.append("")
        if tag in ("script", "style", "template"):
            self._hidden = max(0, self._hidden - 1)
        elif tag == "h2":
            self._h2 = max(0, self._h2 - 1)
        elif tag in ("td", "th"):
            self._cell = None
        elif tag == "tr":
            self._row, self._cell = None, None
        elif tag == "table":
            self._table, self._row, self._cell = None, None, None

    def handle_data(self, data):
        if self._hidden:
            return
        self.text.append(data)
        self._lines[-1] += data
        if self._cell is not None:
            self._cell["lines"][-1] += data

    def visible(self) -> str:
        return line(" ".join(self.text))

    def text_lines(self) -> list[str]:
        """The visible text as the page shows it in lines: each line's white space made single blanks, trimmed; blank
        lines left out."""
        return [x for x in (line(t) for t in self._lines) if x]


def parse(body: bytes) -> TableParser:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "a page is not UTF-8 text") from e
    if re.search(r"<title>\s*Request Rejected\s*</title>", text[:2000], re.I):
        raise ReadError("refused", "the host answered its request-rejected page")
    p = TableParser()
    p.page_published = page_published(text)
    p.feed(text)
    p.close()
    return p


def page_published(text: str) -> str | None:
    """The page's own datePublished (its structured data), the date part; None when absent or not a date."""
    m = DATE_PUBLISHED.search(text)
    if not m:
        return None
    try:
        return date.fromisoformat(m.group(1)).isoformat()
    except ValueError:
        return None


def notice_links(p: TableParser) -> tuple[list[str], list[str], int, int]:
    """(notice addresses in the page's order, further tag pages, translations skipped, other pages not read) from a
    tag page. A notice is read only from a link in the page's headings, an address of NOTICE_PATH's form on the
    department's own host; a further tag page (TAG_PAGE's form: the page's pagination, "Next", page numbers) from any
    link on the page."""
    if TAG_HEADING not in p.visible():
        raise ReadError("malformed", "the tag page does not carry its heading")
    notices, pages, skipped, others = [], [], 0, 0
    for href in p.all_links:
        url = urljoin(TAG, href)
        if TAG_PAGE.fullmatch(url) and url not in pages:
            pages.append(url)
    for href in p.links:
        url = urljoin(TAG, href)
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != urlsplit(SITE).netloc:
            continue
        if TAG_PAGE.fullmatch(url):
            continue
        elif not NOTICE_PATH.fullmatch(parts.path) or parts.query or parts.fragment:
            others += 1
        elif TRANSLATION.search(parts.path):
            skipped += 1
        elif url not in notices:
            notices.append(url)
    return notices, pages, skipped, others


def day(m) -> str | None:
    if not m:
        return None
    month = MONTHS.get(m.group(1)[:3].lower())
    if month is None:
        raise ReadError("malformed", "a notice's date has a month the reader does not know")
    try:
        return date(int(m.group(3)), month, int(m.group(2))).isoformat()
    except ValueError as e:
        raise ReadError("malformed", "a notice's date is not a calendar date") from e


def grid(table: list) -> list[list]:
    """The table's rows with every spanned cell filled in: [[(lines, spanned)] * columns]. A cell carried down from a
    row above is marked spanned."""
    out, carry = [], {}
    for row in table:
        cells, col, it = [], 0, iter(row)
        while True:
            if col in carry:
                lines, left = carry[col]
                cells.append((lines, True))
                if left > 1:
                    carry[col] = (lines, left - 1)
                else:
                    del carry[col]
                col += 1
                continue
            c = next(it, None)
            if c is None:
                break
            cells.append((c["lines"], False))
            if c["rowspan"] > 1:
                carry[col] = (c["lines"], c["rowspan"] - 1)
            col += 1
        out.append(cells)
    return out


def header_of(row) -> tuple:
    return tuple(line(" ".join(lines)) for lines, _ in row)


def cell(lines) -> str | None:
    return line(" ".join(lines)) or None


def farms_of(table: list) -> tuple[list[dict], int]:
    """(farms, second rows) of a farm table: each farm {name, town, town_read, rows: [(kind, number)], watershed}.
    The Owner/Operator cell and the street lines are never kept."""
    rows = grid(table)
    farms, second = [], 0
    for cells in rows[1:]:
        if not any(cell(lines) for lines, _ in cells):
            continue
        if len(cells) != len(HEADER):
            raise ReadError("columns", "a farm row does not have the table's five cells")
        cells[OWNER] = ([], cells[OWNER][1])              # never read
        if cells[FARM][1]:                                 # the farm cell spans from the row above: a second kind
            if not farms:
                raise ReadError("malformed", "a second-kind row has no farm above it")
            farms[-1]["rows"].append((cell(cells[KIND][0]), cell(cells[NUMBER][0])))
            second += 1
            continue
        lines = [x for x in (line(t) for t in cells[FARM][0]) if x]
        if not lines:
            raise ReadError("malformed", "a farm row has no farm name")
        m = TOWN.fullmatch(lines[-1]) if len(lines) > 1 else None
        street = fold_streets(lines[1:-1] if m else lines[1:])     # compared only, never kept in a record
        farms.append({"name": lines[0], "town": m.group("town") if m else None, "town_read": bool(m), "street": street,
                      "rows": [(cell(cells[KIND][0]), cell(cells[NUMBER][0]))],
                      "watershed": cell(cells[WATERSHED][0])})
    return farms, second


def stated_in_text(lines: list[str]) -> int:
    """The notice's stated count: the times TEXT_HEADING stands in its visible text, its lines joined as the page shows
    them, with the lines of each Owner/Operator block (from its heading to the next line that opens with a label) left
    out unread."""
    counted, owner = [], False
    for s in lines:
        if owner and not TEXT_LABEL.match(s):
            continue                                     # a line of an Owner/Operator block: never read
        owner = bool(TEXT_OWNER_LINE.fullmatch(s))
        counted.append(s)
    return " ".join(counted).count(TEXT_HEADING)


def farms_in_text(lines: list[str]) -> tuple[list[dict], int]:
    """(farms, second kinds) of a notice that writes its farms as text, each farm as farms_of gives it. A notice whose
    stated count (stated_in_text) differs from its heading lines fails the read (count_mismatch) before any farm is
    read; each heading line then gives one farm or fails the read. A farm opens
    with its heading line ("Farm Name and Address:"); then three lines, its name, its street (compared only, never
    kept) and its town (the text before ", Delaware" or ", DE"), the form of every farm of the notice of 2019-01-30;
    then the Owner/Operator heading, whose lines are skipped to the next label and never read; then one or more pairs
    of an "Animal Type:" and an "Animal Number:" line; then the "Watershed:" line, after which only the next farm's
    heading may follow. A label's words (TEXT_WORDS, in any case, with or without a colon) inside a value, in the
    farm's three lines, before the first farm or after the last fail the read, as does a farm of any other form (no
    name, no street or no town, two towns, a missing Animal Type or Number, a label out of order): no partial
    notice."""
    bad = ReadError("malformed", "a farm written as text is not in the form the reader knows")
    starts = [i for i, s in enumerate(lines) if TEXT_FARM_LINE.fullmatch(s)]
    if stated_in_text(lines) != len(starts):
        raise ReadError("count_mismatch", "the farm headings of a notice in text differ from its heading lines")
    if any(TEXT_WORDS.search(s) for s in lines[:starts[0] if starts else len(lines)]):
        raise bad
    farms, second = [], 0
    for k, h in enumerate(starts):
        block = lines[h + 1:starts[k + 1] if k + 1 < len(starts) else len(lines)]
        o = next((i for i, s in enumerate(block) if TEXT_LABEL.match(s)), None)
        if o is None or not TEXT_OWNER_LINE.fullmatch(block[o]):
            raise bad
        farm = block[:o]
        m = TEXT_TOWN.fullmatch(farm[2]) if len(farm) == 3 else None
        if not m or any(TEXT_WORDS.search(s) for s in farm) or any(TEXT_TOWN.fullmatch(s) for s in farm[:2]):
            raise bad                                    # not a name, a street and a town; or two towns
        rest = block[o + 1:]
        a = next((i for i, s in enumerate(rest) if TEXT_LABEL.match(s)), len(rest))
        rest, rows = rest[a:], []                        # the Owner/Operator lines before the label are never read
        while rest and TEXT_KIND.fullmatch(rest[0]):
            number = TEXT_NUMBER.fullmatch(rest[1]) if len(rest) > 1 else None
            if not number:
                raise bad
            rows.append((TEXT_KIND.fullmatch(rest[0]).group("v"), number.group("v")))
            rest = rest[2:]
        shed = TEXT_WATERSHED.fullmatch(rest[0]) if rows and rest else None
        if not shed or any(TEXT_WORDS.search(v) for row in rows for v in row) or TEXT_WORDS.search(shed.group("v")):
            raise bad                                    # a label missing, or one joined into a value
        if (rest[1:] and k + 1 < len(starts)) or any(TEXT_WORDS.search(s) for s in rest[1:]):
            raise bad                                    # a line between farms, or a label's words after the last
        farms.append({"name": farm[0], "town": m.group("town"), "town_read": True,
                      "street": fold_street(farm[1]),   # compared only, never kept in a record
                      "rows": rows, "watershed": shed.group("v") or None})
        second += len(rows) - 1
    return farms, second


def notice_id(url: str, m) -> str:
    """The notice's own number; for a notice with none, its address's path: the last part of a page under
    /public-notices/, the date and the last part of a dated post (the last part alone can repeat another notice's)."""
    if m:
        return m.group(1)
    return urlsplit(url).path.strip("/").removeprefix("public-notices/")


def read_notice(url: str, p: TableParser) -> dict:
    """{url, id, published, comments_due, kind: farms|text|none, farms, second, codes}."""
    text = p.visible()
    published = day(PUBLISHED.search(text)) or getattr(p, "page_published", None)
    tables = [t for t in p.tables if t and header_of(grid(t)[0]) == HEADER]
    has_sentence = STATUS_SENTENCE in text
    m = NOTICE_NO.search(text)
    n = {"url": url, "id": notice_id(url, m), "published": published, "comments_due": day(COMMENTS_DUE.search(text)),
         "farms": [], "second": 0,
         "codes": {code: words for code, (words, definition) in CODES.items() if definition in text}}
    if tables and not has_sentence:
        raise UnknownWord("notice sentence for its farms")
    if not tables:
        # the missing-notice check comes first: a page with no published line, no notice number and no farm listed
        # in text holds no notice, whatever sentence or structured date it carries
        if not (PUBLISHED.search(text) or m or (has_sentence and TEXT_FARM in text)):
            raise ReadError("malformed", "a listed notice page carries no farm table, no published line and no "
                                         "notice number")
        if has_sentence:
            if published is None or date.fromisoformat(published) >= TEXT_BEFORE:
                raise ReadError("columns", "a notice of applications holds no farm table of the known columns")
            farms, second = farms_in_text(p.text_lines())
            if not farms:
                raise ReadError("malformed", "a notice of applications in text lists no farm")
            if len(farms) != stated_in_text(p.text_lines()):
                raise ReadError("count_mismatch", "the farms read from a notice in text differ from its farm headings")
            n.update(kind="text", farms=farms, second=second)
        else:
            n["kind"] = "none"
        return n
    if published is None:
        raise ReadError("malformed", "a notice with farms gives no published date")
    for t in tables:
        farms, second = farms_of(t)
        n["farms"] += farms
        n["second"] += second
    n["kind"] = "farms"
    return n


def fold(text: str | None) -> str:
    """A name or town folded for recognizing one farm across notices: lower case; an apostrophe dropped;
    every other mark of punctuation a blank; blanks made single; a word of four or more letters ending in a single
    "s" loses it ("Farms" is "farm", "Example's" is "example"; "Ross" stays "ross")."""
    words = re.sub(r"[^0-9a-z]+", " ", (text or "").casefold().replace("'", "").replace("\u2019", "")).split()
    return " ".join(w[:-1] if len(w) >= 4 and w.endswith("s") and not w.endswith("ss") else w for w in words)


def fold_street(text: str | None) -> str:
    """A street line folded for comparison only: lower case; an apostrophe dropped; every other mark of punctuation a
    blank; blanks made single; then each whole word of STREET_SUFFIX in its short form ("road" and "rd" are "rd"), and
    a direction of STREET_DIRECTION in its short form only as the line's whole first or last word. No plural ending is
    dropped, nothing is taken from a house number ("600S" stays "600s") and no word is changed in part ("roadside"
    stays "roadside")."""
    words = [STREET_SUFFIX.get(w, w) for w in re.sub(r"[^0-9a-z]+", " ", (text or "").casefold().replace("'", "")
                                                     .replace("\u2019", "")).split()]
    if words:
        words[0] = STREET_DIRECTION.get(words[0], words[0])
        words[-1] = STREET_DIRECTION.get(words[-1], words[-1])
    return " ".join(words)


def fold_streets(lines: list[str]) -> str:
    """A farm's street lines folded for comparison only (fold_street, line by line), joined by a blank."""
    return " ".join(x for x in (fold_street(s) for s in lines) if x)


def key_of(name: str, town: str | None) -> str:
    return "f" + hashlib.sha256(f"{fold(name)}\n{fold(town)}".encode()).hexdigest()[:16]


def animal(kind: str | None, number: str | None, codes: dict) -> tuple[dict | None, dict]:
    """({label, kind, count} or None for an empty row, counts for the notes)."""
    counted = {}
    if kind is None and number is None:
        return None, counted
    words = kind
    if kind in CODES:
        if kind in codes:
            words = codes[kind]
            counted["animal codes written in words (the notice defines them)"] = 1
        else:
            counted["animal codes kept as written (not defined in the notice)"] = 1
    count = None
    if number is not None:
        if COUNT.fullmatch(number):
            count = int(number.replace(",", ""))
        else:
            count = number
            counted["animal numbers kept as written (not a number)"] = 1
    return {k: v for k, v in {"label": "Animal Number", "kind": words, "count": count}.items() if v is not None}, \
        counted


def build(notices: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list, int]:
    """(records, dropped by reason, notes, withheld keys, farm rows read) from the notices read; independent of the
    order the notices are listed in."""
    dropped, notes, rows = {}, {}, []

    def note(k, n=1):
        if n:
            notes[k] = notes.get(k, 0) + n

    for n in notices:
        note("notices read")
        note({"text": "notices that list farms in text, not a table",
              "none": "notices with no farm table", "farms": "notices with a farm table"}[n["kind"]])
        if n["kind"] == "text":
            note("farms read from text, not a table", len(n["farms"]))
        note("second-kind rows", n["second"])
        rows += [(n, f) for f in n["farms"]]
    groups = {}
    for n, f in rows:
        groups.setdefault(key_of(f["name"], f["town"]), []).append((n, f))
    chosen, withheld, two_streets = {}, [], []
    for key, items in groups.items():
        if len({f["street"] for _, f in items}) > 1:
            two_streets.append(key)                     # one name and town at two street addresses: one farm or two
            continue
        items = sorted(items, key=lambda x: (x[0]["published"], x[0]["url"]), reverse=True)
        latest = [(n, f) for n, f in items if n["published"] == items[0][0]["published"]]
        if len({(tuple(f["rows"]), f["watershed"]) for _, f in latest}) > 1:
            withheld.append(key)
            continue
        note("rows folded into another row's operation", len(latest) - 1)
        ids = list(dict.fromkeys(n["id"] for n, _ in items))
        note("farms named in more than one notice", len(ids) > 1)
        chosen[key] = (latest[0][0], latest[0][1], ids)
    # the cells a record uses, as the notice gives them: a cell that reads as a contact is left blank and counted
    cells = {k: [{"name": f["name"], "town": f["town"], **{f"kind{i}": a for i, (a, _) in enumerate(f["rows"])},
                  **{f"number{i}": b for i, (_, b) in enumerate(f["rows"])}}] for k, (_, f, _) in chosen.items()}
    kept, blanked = blank_contact_groups(cells, sorted({c for rs in cells.values() for c in rs[0]}))
    note(CONTACT_NOTE, blanked)
    records = []
    for key, (n, f, ids) in chosen.items():
        c = kept[key][0]
        note("towns not read (the cell's last line is not a town and state)", not f["town_read"])
        animals, families = [], set()
        for i in range(len(f["rows"])):
            a, counted = animal(c.get(f"kind{i}"), c.get(f"number{i}"), n["codes"])
            for k, v in counted.items():
                note(k, v)
            if a is None:
                continue
            animals.append(a)
            fam = KIND_FAMILY.get((a.get("kind") or "").lower())
            note("animal kinds with no family in the table", fam is None)
            families.add(fam)
        dates = {k: v for k, v in (("Published", n["published"]), ("Comments due", n["comments_due"])) if v}
        records.append(operation(
            SOURCE_ID, key, STATE,
            name_as_written=c["name"], town_as_written=c["town"], point_basis="none", animals_as_written=animals,
            status_as_written=STATUS_WORDS, dates_as_written=dates,
            link_ids={"dnrec_notice": ids[0] if len(ids) == 1 else ids}, key_basis=KEY_BASIS, read_at=read_at,
            norm={"family": family_of({x for x in families if x}), "status": "not_stated", "class_as_listed": None}))
    if withheld:
        dropped["rows of one farm that disagree"] = sum(len(groups[k]) for k in withheld)
    if two_streets:
        dropped["rows of one farm name and town at different street addresses"] = sum(len(groups[k])
                                                                                      for k in two_streets)
    withheld += two_streets
    note("operations without a point", len(records))
    return records, dropped, notes, sorted(withheld), len(rows)


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    """The tag page (and any further tag pages it links), then each notice it lists; the request budget bounds it."""
    urls, pages, skipped, others = notice_links(parse(fetch(ctx, TAG)))
    seen = {TAG}
    while pages:
        page = pages.pop(0)
        if page in seen:
            continue
        seen.add(page)
        more, further, more_skipped, more_others = notice_links(parse(fetch(ctx, page)))
        urls += [u for u in more if u not in urls]
        pages += further
        skipped, others = skipped + more_skipped, others + more_others
    if not urls:
        raise ReadError("empty", "the tag page lists no notice")
    notices = [read_notice(u, parse(fetch(ctx, u))) for u in urls]
    records, dropped, notes, withheld, farm_rows = build(notices, ctx.read_at)
    for k, n in (("notice copies in other languages (not read)", skipped),
                 ("other tagged pages (not notices, not read)", others)):
        if n:
            notes[k] = n
    return ReadResult(records=records, stated_count=farm_rows, rows_read=farm_rows, dropped=dropped, notes=notes,
                      withheld=withheld)
