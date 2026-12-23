"""Vermont Agency of Agriculture, Food and Markets' lists of farms permitted as large and medium farm operations ->
data/build/operations/vt-aafm-lfo-mfo.json.

Source (registry vt-aafm-lfo-mfo; public documents, no sign-in, no token)
  The agency's Large Farm Operations page (agriculture.vermont.gov/lfo) links "Farms Permitted as Large Farm
  Operations", and its page for the medium farm list (agriculture.vermont.gov/document/list-mfos-vt) links "MFO List
  2024.09.16.pdf" (both read 2026-12-23). Each is a one-page list (DOCUMENTS): "Farms Permitted as Large Farm
  Operations in Vermont", dated "March 3, 2025", with the columns "LFO Name" and "Town" (35 farms on 2026-12-23), and
  "Farms Permitted as Medium Farm Operations in Vermont", dated "September 16, 2024", with "MFO Name" and "Town" (95
  farms). A row is a farm the agency lists as permitted as a large or a medium farm operation on the list's date.
  A list under a new address or date is a code change (DOCUMENTS).

A run: one GET a list (2 requests; about 144 KB on 2026-12-23). The documents give no data date beyond their own,
so they are read whole each run.

The table (pypdf, the pipeline's PDF library, reads each text run with its position): each list's title, its date
and its two headings are found by their text and position (DOCUMENTS); every other run is a cell of the name or the
town column by its position. A list whose page count, title, date or headings differ, a run outside both columns, a
row with a column twice, or a row without a name or a town fails the read (malformed or columns). Each cell is the
run's text with the blanks around it trimmed (the lists' runs begin with a blank).

Count check: the lists state no count; the count is the table's own rows, each one read.

Record (operations/schema.py)
  source_key  the lists give no number for a farm. The key is the list ("lfo" or "mfo") followed directly by the first
              16 hexadecimal digits of the SHA-256 of the farm's name and town, each folded (fold: lower case,
              apostrophes dropped, every other run of characters that are not letters or digits one blank), joined
              by a line feed (key_basis below). Nothing separates the list from the digits, so a run of digits in
              the key always follows a letter and never reads as a telephone number. A farm renamed or listed under another town is a new key, and a farm
              that moves from one list to the other is a new key. Rows of one key that are not word for word the
              same are not published (counted; the key, never the name, in the log). Rows of one list written
              word for word alike are not published either: the list gives no number, so the same text does not
              show they are one farm (counted only, REPEATED). A farm named on both lists is two keys, one a list,
              and each is published.
  name        "LFO Name" or "MFO Name" as written: the list's one name column. Where a list names a farm by a
              person's name, that is the list's own text and is kept.
  town        "Town" as written. No address and no county: the lists give none.
  class       norm.class_as_listed "Large Farm Operation" or "Medium Farm Operation", from the list's title.
  dates       {"Date of the list": the list's date, YYYY-MM-DD}.
  status      none: the lists give no status (status_as_written null, norm.status not_stated). The registry file
              says gives_no_status: true.
  animals, permits  none: the lists give no animal and no permit number.
  point       none: the lists give no coordinates (point_basis none; listed, not mapped). None is made here.
  norm        status not_stated; family not_stated.
  record_url  none. link_ids: none (the lists give no id).

Contact text: every text cell the record uses that reads as a telephone number or an e-mail address is left blank and
counted (operations.base.blank_contact_groups).

The lists carry no owner, contact, mailing address, telephone number or e-mail address.
"""
from __future__ import annotations

import hashlib
import io
import re

from operations.base import CONTACT_NOTE, ReadError, ReadResult, blank_contact_groups, fetch
from operations.schema import as_written, operation

SOURCE_ID = "vt-aafm-lfo-mfo"
STATE = "VT"
VERSION = 1
MAX_BYTES = 5_000_000
KEY_BASIS = "list, farm name and town (case, apostrophes, punctuation and blanks folded)"
DATE_LABEL = "Date of the list"
TOLERANCE = 1.5
# each list: its address, its own date (as written and as YYYY-MM-DD), its title, its headings (text, x), each
# column's span of x [from, to) and the class its title gives
DOCUMENTS = (
    {"list": "lfo", "url": "https://agriculture.vermont.gov/sites/agriculture/files/documents/LFO%20List%202025.03.03.pdf",
     "title": ("Farms Permitted as Large Farm Operations in Vermont", 97.6), "date": ("March 3, 2025", 220.7),
     "day": "2025-03-03", "headings": (("LFO Name", 38.4), ("Town", 281.5)),
     "spans": {"name": (20, 270), "town": (270, 500)}, "class": "Large Farm Operation"},
    {"list": "mfo", "url": "https://agriculture.vermont.gov/sites/agriculture/files/documents/MFO%20List%202024.09.16.pdf",
     "title": ("Farms Permitted as Medium Farm Operations in Vermont", 58.9), "date": ("September 16, 2024", 112.8),
     "day": "2024-09-16", "headings": (("MFO Name", 37.7), ("Town", 158.4)),
     "spans": {"name": (20, 150), "town": (150, 400)}, "class": "Medium Farm Operation"},
)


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
    """The list's rows as {name, town, list}, by the list's own layout (doc)."""
    bad = ReadError("malformed", "the document's table is not in the form the reader knows")
    runs = page_runs(body)
    for text, x in (doc["title"], doc["date"], *doc["headings"]):
        found = [r for r in runs if r[2] == text and abs(r[1] - x) <= TOLERANCE]
        if len(found) != 1:
            raise bad
        runs.remove(found[0])
    by_y: dict[float, dict] = {}
    for y, x, text in runs:
        col = next((c for c, (lo, hi) in doc["spans"].items() if lo <= x < hi), None)
        if col is None:
            raise ReadError("columns", "a run of text lies outside both columns of the list")
        row = by_y.setdefault(y, {})
        if col in row:
            raise ReadError("columns", "a row holds a column twice")
        row[col] = text
    rows = []
    for y in sorted(by_y, reverse=True):
        row = by_y[y]
        if not (row.get("name") and row.get("town")):
            raise ReadError("columns", "a row of the list lacks its name or town")
        rows.append({"name": row["name"], "town": row["town"], "list": doc["list"]})
    if not rows:
        raise ReadError("empty", "the list holds no rows")
    return rows


REPEATED = "rows of one list written with the same name and town"


def fold(text: str) -> str:
    """Lower case, apostrophes dropped, every other run of characters that are not letters or digits one blank."""
    t = re.sub(r"['’]", "", text.lower())
    return " ".join(re.sub(r"[^0-9a-z]+", " ", t).split())


def key_of(row: dict) -> str:
    digest = hashlib.sha256(f"{fold(row['name'])}\n{fold(row['town'])}".encode()).hexdigest()
    return f"{row['list']}{digest[:16]}"


def record(key: str, a: dict, read_at: str) -> dict:
    doc = next(d for d in DOCUMENTS if d["list"] == a["list"])
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["name"], town_as_written=a["town"], point_basis="none",
        dates_as_written={DATE_LABEL: doc["day"]}, read_at=read_at, key_basis=KEY_BASIS,
        norm={"family": "not_stated", "status": "not_stated", "class_as_listed": doc["class"]})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys); independent of row order."""
    groups, dropped = {}, {}
    for a in rows:
        if not (as_written(a["name"]) and as_written(a["town"])):
            raise ReadError("columns", "a row of the list lacks its name or town")
        groups.setdefault(key_of(a), []).append(a)
    withheld = sorted(k for k, rs in groups.items() if len({(as_written(x["name"]), as_written(x["town"]))
                                                            for x in rs}) > 1)
    # rows of one list written alike: the list gives no number, so the same text does not show they are one farm;
    # none is published (a count only)
    repeated = sorted(k for k, rs in groups.items() if len(rs) > 1 and k not in withheld)
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if len(rs) == 1}, ("name", "town"))
    out = [record(k, rs[0], read_at) for k, rs in kept.items()]
    if withheld:
        dropped["rows of one name and town that differ"] = sum(len(groups[k]) for k in withheld)
    if repeated:
        dropped[REPEATED] = sum(len(groups[k]) for k in repeated)
    notes = {CONTACT_NOTE: blanked, "operations without a point": len(out)}
    for doc in DOCUMENTS:
        notes[f"rows in the {doc['list'].upper()} list of {doc['day']}"] = sum(1 for a in rows
                                                                              if a["list"] == doc["list"])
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
