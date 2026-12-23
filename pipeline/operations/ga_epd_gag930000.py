"""Georgia Environmental Protection Division's list of facilities covered under its General NPDES Permit for Animal
Feeding Operations (GAG930000) -> data/build/operations/ga-epd-gag930000.json.

Source (registry ga-epd-gag930000; a public document, no sign-in, no token)
  URL, the division's 2022 General NPDES Permit for Animal Feeding Operations, permit number GAG930000: one PDF
  package of 81 pages (662,977 bytes when read 2026-12-23), each page headed "General NPDES Permit GAG930000 November
  2022". Its first page ("SUMMARY PAGE") names the permit ("Permit Name": "General NPDES Permit for Animal Feeding
  Operations"; "NPDES Permit No.": "GAG930000") and holds the list "List of Facilities Covered under the Existing
  General NPDES Permit": numbered rows, each a facility's name and, in parentheses, its permit number ("3. Example
  Dairy, LLC (GAG930999)" form; 10 rows on 2026-12-23, GAG930004, GAG930005 and GAG930061 to GAG930068). The permit
  itself begins on page 18: "This general permit shall become effective on December 1, 2022.", "This permit and the
  authorization to discharge shall expire at midnight November 30, 2027.", and the director's signature dated
  "11/18/2022" (its "Issuance Date:" line is blank). A row is a facility the division lists as covered under the
  general permit in force when it reissued the permit in November 2022. A document under a new address, of another
  number of pages or with another layout is a code change (DOCUMENT): the read fails.

A run: one GET (1 request; about 0.66 MB). The document gives no data date beyond its own, so it is read whole each run.

The list (pypdf, the pipeline's PDF library, reads each text run with its position): the page header, the summary
page's title, the permit's name and number, the list's heading and the heading that follows the list are found by
their text and position (DOCUMENT); every run between the two headings is part of a row, by its height on the page.
A row is its runs from left to right, joined (the document draws a dash and some numbers in another font, so one row
can be several runs), with its blanks made single and trimmed (a PDF's text layer gives blanks by layout, and pypdf
adds one where a run starts after a gap): "<n>. <name> (<permit number>)". A row in another
form, a row that does not start at the list's left edge, a permit number that is not a coverage under GAG930000
("GAG93" and four digits) or that two rows give, or rows not numbered 1, 2, 3 ... from the top fail the read
(malformed or columns). The permit's first page must hold its effective and expiry sentences and the director's
date as above (malformed otherwise), so the package's own date in the source file (data_date) stays the document's.

Count check: the rows are numbered; the count is the last number, and every number from 1 to it is read once. The
document is fixed, so its count is too (DOCUMENT rows, 10): a row more or fewer (a last row lost to the text layer, for
instance, which the numbering alone would not show) fails the read.

Record (operations/schema.py), one a row
  source_key  the permit number as written (GAG930004 form).
  name        the facility's name as written between the row's number and its permit number. The list's one name
              column; the document calls each row a facility.
  permits     one entry: the number, and kind_as_written "General NPDES Permit for Animal Feeding Operations", the
              permit's name on the summary page (each number is a coverage under that general permit).
  link_ids    npdes_permit (the number, in the federal form: two letters and seven characters) and
              master_general_permit (GAG930000, the summary page's "NPDES Permit No.").
  status      none: the list gives no status (status_as_written null, norm.status not_stated). The registry file says
              gives_no_status: true.
  dates       none: the list gives no date for a row. The package's own date is the source file's data_date.
  point, address, town, county, animals, type  none: the list gives only the name and the permit number (point_basis
              none; listed, not mapped). No point is made or joined here.
  norm        family not_stated (the list names no animal), status not_stated, class none.
  record_url  none.

Contact text: a name that reads as a telephone number or an e-mail address is left blank and counted
(operations.base.blank_contact_groups).

The list carries no owner, contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import io
import logging
import re

from operations.base import CONTACT_NOTE, ReadError, ReadResult, blank_contact_groups, fetch
from operations.schema import as_written, operation

SOURCE_ID = "ga-epd-gag930000"
STATE = "GA"
VERSION = 1
URL = "https://epd.georgia.gov/document/document/gag930000-general-npdes-permit-animal-feeding-operations-2022/download"
MAX_BYTES = 5_000_000
TOLERANCE = 1.5
MASTER = "GAG930000"
KIND = "General NPDES Permit for Animal Feeding Operations"
# the package's layout as read 2026-12-23: its pages, and on each page read the runs (text, y, x) that must be there;
# the list's heading and the heading after it (text, y, x); the x at which every row starts
DOCUMENT = {
    "pages": 81,
    "summary": 0,
    "summary_runs": (("General NPDES Permit GAG930000 November 2022", 42.1, 54.0), ("SUMMARY PAGE", 662.6, 253.6),
                     ("Permit Name", 635.0, 54.0), (KIND, 635.0, 122.3), ("NPDES Permit No.", 607.4, 54.0),
                     (MASTER, 607.4, 162.0)),
    "heading": ("List of Facilities Covered under the Existing General NPDES Permit", 524.6, 54.0),
    "next": ("Please Note the Following Changes to the Proposed NPDES Permit from The Existing Permit", 345.2, 54.0),
    "row_x": 72.0,
    "rows": 10,
    "permit": 17,
    "permit_lines": ("Permit No. GAG930000",
                     "This general permit shall become effective on December 1, 2022.",
                     "This permit and the authorization to discharge shall expire at midnight November 30, 2027.",
                     "11/18/2022"),
}
ROW = re.compile(r"(\d{1,3})\. (\S(?:.*\S)?) \((GAG93\d{4})\)")


def _pages(body: bytes):
    """The document's pages (pypdf); a file that is not a PDF of DOCUMENT's page count fails the read. pypdf's own
    warnings (a font it cannot parse whole, for instance) name parts of the document, so they are not logged."""
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(body))
        pages = reader.pages
        if len(pages) != DOCUMENT["pages"]:
            raise ReadError("malformed", "the document has another number of pages than the reader knows")
        return pages
    except ReadError:
        raise
    except Exception as e:          # pypdf raises many kinds on a file that is not a whole PDF
        raise ReadError("malformed", "the document could not be read as a PDF") from e


def _runs(page) -> list[tuple[float, float, str]]:
    """Every text run of the page as (y, x, text), the text as written (blank runs left out)."""
    runs = []

    def visit(text, cm, tm, _font, _size):
        if text and text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            runs.append((round(y, 1), round(x, 1), text))
    try:
        page.extract_text(visitor_text=visit)
    except Exception as e:
        raise ReadError("malformed", "the document could not be read as a PDF") from e
    return runs


def _quiet(f, *a):
    log = logging.getLogger("pypdf")
    level = log.level
    log.setLevel(logging.CRITICAL + 1)
    try:
        return f(*a)
    finally:
        log.setLevel(level)


def _at(runs, text: str, y: float, x: float) -> bool:
    return sum(1 for ry, rx, t in runs if t.strip() == text and abs(ry - y) <= TOLERANCE
               and abs(rx - x) <= TOLERANCE) == 1


def table_rows(body: bytes) -> list[dict]:
    """The list's rows as {number, name, permit}, top to bottom, by DOCUMENT's layout."""
    return _quiet(_table_rows, body)


def _table_rows(body: bytes) -> list[dict]:
    bad = ReadError("malformed", "the document's list is not in the form the reader knows")
    pages = _pages(body)
    permit = " ".join(_text_lines(pages[DOCUMENT["permit"]]))
    if not all(line in permit for line in DOCUMENT["permit_lines"]):
        raise bad
    runs = _runs(pages[DOCUMENT["summary"]])
    for text, y, x in (*DOCUMENT["summary_runs"], DOCUMENT["heading"], DOCUMENT["next"]):
        if not _at(runs, text, y, x):
            raise bad
    top, bottom = DOCUMENT["heading"][1], DOCUMENT["next"][1]
    lines: dict[float, list] = {}
    for y, x, text in runs:
        if bottom + TOLERANCE < y < top - TOLERANCE:
            lines.setdefault(y, []).append((x, text))
    rows = []
    for y in sorted(lines, reverse=True):
        parts = sorted(lines[y])
        if abs(parts[0][0] - DOCUMENT["row_x"]) > TOLERANCE:
            raise ReadError("columns", "a row of the list does not start at the list's left edge")
        # the runs joined, their blanks made single: a PDF's text layer gives blanks by layout, and pypdf adds one
        # where a run starts after a gap
        text = " ".join("".join(t for _x, t in parts).split())
        m = ROW.fullmatch(text)
        if not m:
            raise ReadError("columns", "a row of the list is not a number, a name and a permit number")
        rows.append({"number": int(m.group(1)), "name": m.group(2), "permit": m.group(3)})
    if not rows:
        raise ReadError("empty", "the list holds no rows")
    if [a["number"] for a in rows] != list(range(1, len(rows) + 1)):
        raise ReadError("count_mismatch", "the list's rows are not numbered one by one from 1")
    if len(rows) != DOCUMENT["rows"]:
        raise ReadError("count_mismatch", "the list holds another number of rows than the document the reader knows")
    if len({a["permit"] for a in rows}) != len(rows):
        raise ReadError("columns", "two rows of the list give one permit number")
    return rows


def _text_lines(page) -> list[str]:
    try:
        text = page.extract_text() or ""
    except Exception as e:
        raise ReadError("malformed", "the document could not be read as a PDF") from e
    return [" ".join(line.split()) for line in text.splitlines()]


def record(a: dict, read_at: str) -> dict:
    return operation(
        SOURCE_ID, a["permit"], STATE,
        name_as_written=a["name"], point_basis="none",
        permits=[{"number": a["permit"], "kind_as_written": KIND}],
        link_ids={"npdes_permit": a["permit"], "master_general_permit": MASTER}, read_at=read_at,
        norm={"family": "not_stated", "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    groups = {}
    for a in rows:
        if not as_written(a["name"]):
            raise ReadError("columns", "a row of the list lacks its name")
        if a["permit"] in groups:
            raise ReadError("columns", "two rows of the list give one permit number")
        groups[a["permit"]] = [a]
    kept, blanked = blank_contact_groups(groups, ("name",))
    out = [record(rs[0], read_at) for _k, rs in sorted(kept.items())]
    notes = {CONTACT_NOTE: blanked, "operations without a point": len(out),
             "operations with a federal permit number": len(out)}
    return out, {}, {k: n for k, n in notes.items() if n}, []


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    rows = table_rows(fetch(ctx, URL, max_bytes=MAX_BYTES))
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=rows[-1]["number"], rows_read=len(rows), dropped=dropped,
                      notes=notes, withheld=withheld)
