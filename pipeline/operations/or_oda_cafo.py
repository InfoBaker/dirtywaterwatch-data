"""Oregon Department of Agriculture's lists of feeding operations in its public notices of CAFO permit renewals ->
data/build/operations/or-oda-cafo.json.

Source (registry or-oda-cafo; public documents, no sign-in, no token)
  The department's CAFO page (oregon.gov/oda/natural-resources/pages/cafo.aspx, read 2026-12-23) says the
  department and the Department of Environmental Quality issued the CAFO NPDES General Permit #01-2026 to replace
  #01-2016, that operations registered to #01-2016 continue under it "until they renew to NPDES General Permit
  #01-2026", and that "All renewal applications are subject to public notice requirements". For a renewal notice
  the department posts a one-page list of the operations it names (DOCUMENTS): the list of the notice of Sept. 3,
  2026 ("OREGON CAFO NPDES GENERAL PERMIT #01-2026 - RENEWAL LIST FOR 9/3/2026 PUBLIC NOTICE"; the page no longer
  links it on 2026-12-23, and the department still serves it at its address) and the list of the notice of Oct.
  20, 2026 (the page's "List of operations", "... RENEWAL LIST FOR 10/20/2026 PUBLIC NOTICE"). A row is an
  operation whose renewal the department put out for public comment on that date. The lists are not the
  department's register of permitted operations, and they give no status. A later list is a code change (its
  address, title and layout added to DOCUMENTS).

A run: one GET a list (2 requests; about 73 KB on 2026-12-23). The documents give no data date, so they are read
whole each run.

The table (pypdf, the pipeline's PDF library, reads each text run with its position): each list is one page with
the title, the column headings MA#, Name of Operation, Facility City Name (Facility City in the October list),
Facility County Name (Facility County), Facility Zip Code and Animal Type, one row an operation, and below the
table one legend line, "SUBSTANTIAL CHANGES - ..." (the list marks some rows by colour, which is not read). Each
list's own layout is in DOCUMENTS: the title as written, each heading's text and position, and each column's span.
A list whose page count, title, headings or legend differ, a run of text outside every column, a row with a column
twice, or a row without its MA#, name, county or animal type fails the read (malformed or columns): the reader
never guesses at a cell. Each cell is the run's text with the blanks around it trimmed.

Count check: the lists state no count; the count is the table's own rows (as for a CSV file), each one read.

Record (operations/schema.py)
  source_key  MA#, the department's number for the operation as the lists write it (KEY: 5 to 7 digits on
              2026-12-23; 42 and 18 rows, no number in both lists). The lists do not expand MA. A row whose MA# does
              not match KEY is not published, counted, and its number never logged. Rows of one number (in one list
              or both) are one operation only when they agree on name, city, county and animal type; else none is
              published (counted, the number in the log). An operation in both lists takes the later notice's date.
  name        "Name of Operation" as written (a list that names an operation by a person's name names it so).
  town        "Facility City Name" as written; county "Facility County Name" as written. No street address: the
              lists give none. The ZIP code ("Facility Zip Code") has no field in the record and is not kept.
  animals     one entry {label "Animal Type", kind, count null}: the kind is the Animal Type as written; the lists
              give no number. Each word maps to families by the fixed table FAMILY_OF; a word the table does not
              hold fails the read (a new word is a code change).
  status      none: the lists give no status (status_as_written null, norm.status not_stated). The registry file
              says gives_no_status: true.
  dates       {"Renewal public notice": the notice's date from the list's title, YYYY-MM-DD}.
  permits     none: the lists give no permit number; the general permit is named in the title.
  point       none: the lists give no coordinates (point_basis none; listed, not mapped). None is made here.
  norm        status not_stated; family by FAMILY_OF; class none.
  record_url  none: no page per operation (the notices link some operations' plans, not records).
  link_ids    oda_ma_number (MA#). No federal permit number: the lists give none.

Contact text: the rows that share a number are compared as the lists give them; then every text cell the record uses
that reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not kept, and why
  "Facility Zip Code" (no field in the record), the rows' colour (the legend's mark for a substantial change), the
  legend line. The lists carry no owner, contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import io
import re

from operations.base import CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, fetch
from operations.schema import as_written, family_of, operation

SOURCE_ID = "or-oda-cafo"
STATE = "OR"
VERSION = 1
MAX_BYTES = 5_000_000
KEY = re.compile(r"\d{5,7}")
LEGEND = "SUBSTANTIAL CHANGES - "
DATE_LABEL = "Renewal public notice"
ANIMAL_LABEL = "Animal Type"
COLS = ("ma", "name", "city", "county", "zip", "animal")
SAME = ("name", "city", "county", "animal")
TOLERANCE = 1.5                     # points: a heading's position as the layout gives it, give or take
# each list: its address, the notice's date, its title as written, its headings (text, x) and each column's span of
# x [from, to): every text run of the table starts inside one span
DOCUMENTS = (
    {"url": "https://www.oregon.gov/oda/Documents/Publications/NaturalResources/CAFOList%20of%20Operations.pdf",
     "notice": "2026-09-03",
     "title": "OREGON CAFO NPDES GENERAL PERMIT #01-2026 - RENEWAL LIST FOR 9/3/2026 PUBLIC NOTICE",
     "headings": (("MA#", 32.0), ("Name of Operation", 168.8), ("Facility City Name", 354.4),
                  ("Facility County Name", 437.6), ("Facility Zip Code", 523.2), ("Animal Type", 658.4)),
     "spans": {"ma": (20, 60), "name": (60, 340), "city": (340, 436), "county": (436, 520), "zip": (550, 580),
               "animal": (585, 700)}},
    {"url": "https://www.oregon.gov/oda/natural-resources/Documents/CAFOPublicNotices/2026/"
            "Noticed-Facilities-102026.pdf",
     "notice": "2026-10-20",
     "title": "OREGON CAFO NPDES GENERAL PERMIT #01-2026 - RENEWAL LIST FOR 10/20/2026 PUBLIC NOTICE",
     "headings": (("MA#", 71.0), ("Name of Operation", 152.0), ("Facility City", 300.0),
                  ("Facility County", 386.0), ("Facility Zip Code", 474.0), ("Animal Type", 619.0)),
     "spans": {"ma": (60, 100), "name": (100, 275), "city": (275, 375), "county": (375, 470), "zip": (515, 545),
               "animal": (550, 700)}},
)
# the lists' animal types (trailing blanks trimmed) -> families
FAMILY_OF = {"Dairy cattle and milk production": {"cattle"}, "Cattle Feedlots, Fattening Cattle": {"cattle"},
             "Beef Cattle Ranching and Farming": {"cattle"}, "Broiler chicken production": {"poultry"},
             "Hog and Pig Farming": {"swine"}, "Fur-Bearing Animal and Rabbit Production": {"other"},
             "Hog and Pig Farming / Fur-Bearing Rabbits": {"swine", "other"}}


def page_runs(body: bytes, pages: int = 1) -> list[tuple[float, float, str]]:
    """Every text run of a one-page PDF as (y, x, text), the text's blanks around it trimmed, blank runs left out;
    a file that is not a PDF of that many pages fails the read."""
    from pypdf import PdfReader
    runs = []

    def visit(text, cm, tm, _font, _size):
        if text and text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            runs.append((round(y, 1), round(x, 1), text.strip()))
    try:
        reader = PdfReader(io.BytesIO(body))
        if len(reader.pages) != pages:
            raise ReadError("malformed", "the document has another number of pages than the reader knows")
        reader.pages[0].extract_text(visitor_text=visit)
    except ReadError:
        raise
    except Exception as e:          # pypdf raises many kinds on a file that is not a whole PDF
        raise ReadError("malformed", "the document could not be read as a PDF") from e
    return runs


def table_rows(body: bytes, doc: dict) -> list[dict]:
    """The list's rows as {column: text}, each with the notice's date, by the list's own layout (doc)."""
    bad = ReadError("malformed", "the document's table is not in the form the reader knows")
    runs = page_runs(body)
    titles = [r for r in runs if r[2] == doc["title"]]
    if len(titles) != 1:
        raise bad
    runs.remove(titles[0])
    for text, x in doc["headings"]:
        found = [r for r in runs if r[2] == text and abs(r[1] - x) <= TOLERANCE]
        if len(found) != 1:
            raise bad
        runs.remove(found[0])
    legends = [r for r in runs if r[2].startswith(LEGEND)]
    if len(legends) > 1:
        raise bad
    for r in legends:
        runs.remove(r)
    by_y: dict[float, dict] = {}
    for y, x, text in runs:
        col = next((c for c in COLS if doc["spans"][c][0] <= x < doc["spans"][c][1]), None)
        if col is None:
            raise ReadError("columns", "a run of text lies outside every column of the list")
        row = by_y.setdefault(y, {})
        if col in row:
            raise ReadError("columns", "a row holds a column twice")
        row[col] = text
    rows = []
    for y in sorted(by_y, reverse=True):
        row = by_y[y]
        if not all(row.get(c) for c in ("ma", "name", "county", "animal")):
            raise ReadError("columns", "a row of the list lacks its number, name, county or animal type")
        rows.append({**{c: row.get(c) for c in COLS}, "notice": doc["notice"]})
    if not rows:
        raise ReadError("empty", "the list holds no rows")
    return rows


def families(kind):
    if kind is None:
        return set()
    if kind not in FAMILY_OF:
        raise UnknownWord("animal type")
    return FAMILY_OF[kind]


def record(key: str, rows: list[dict], read_at: str) -> dict:
    a = rows[0]
    kind = as_written(a["animal"])
    notice = max(r["notice"] for r in rows)
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["name"], town_as_written=a["city"], county_as_written=a["county"], point_basis="none",
        animals_as_written=[{"label": ANIMAL_LABEL, "kind": kind, "count": None}] if kind else [],
        dates_as_written={DATE_LABEL: notice}, link_ids={"oda_ma_number": key}, read_at=read_at,
        norm={"family": family_of(families(kind)), "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld numbers); independent of row order."""
    for a in rows:                      # every row's animal type first: a row set aside below included
        families(as_written(a["animal"]))
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["ma"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld},
                                         ("name", "city", "county", "animal"))
    out = [record(k, rs, read_at) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one number that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations in more than one list": sum(1 for rs in kept.values() if len({r["notice"] for r in rs}) > 1),
             "operations without a point": len(out)}
    for doc in DOCUMENTS:
        notes[f"rows in the list of {doc['notice']}"] = sum(1 for a in rows if a["notice"] == doc["notice"])
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    rows = []
    for doc in DOCUMENTS:
        rows += table_rows(fetch(ctx, doc["url"], max_bytes=MAX_BYTES), doc)
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=len(rows), rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
