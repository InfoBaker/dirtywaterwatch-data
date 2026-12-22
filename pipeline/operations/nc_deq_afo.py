"""North Carolina DEQ's List of Permitted Animal Facilities (an XLSX file) -> data/build/operations/nc-deq-afo.json.

Source (registry nc-deq-afo; public, no sign-in, no token)
  PAGE, the Division of Water Resources' "Animal Facility Map" page, links the file as "List of Permitted Animal
  Facilities - 04-23-2026" at www.deq.nc.gov/listpermittedanimalfacilities<YYYYMMDD>xlsx/open (read 2026-12-22). The
  file's first cell is its title, "List of Permitted Animal Facilities: April 23, 2026"; the third row holds the 20
  column headings (HEADER); each row after it is one regulated activity of one permit. The page and the file
  describe no column. The page is read each run for the link (the file's name carries its date: the change probe).
  The division's ArcGIS layer of the same permits is not read: its data was last edited 2024-01-04.

A run: the page (the probe), then, when the link's date changed, the file (2 requests; 407,438 bytes on 2026-12-22, the file 331,692 of them:
2,344 rows, 2,099 permits). The file states no count: its own data rows are the count.

Status: the list has no status column, so the registry file says gives_no_status: true; every record's
status_as_written is null and norm.status not_stated, and the export draws each operation with a point while its
source line says the list gives no status. The page gives only the list's title; 113 of its rows carry an expiration
date before the list's own date (2026-04-23), so the registry file does not declare lists_only_current.

Record (operations/schema.py)
  source_key  "Permit Number", DWQ's permit or certificate of coverage number (KEY: three letters and six digits,
              AWS, AWC, AWI, AWP, ADC and NCA on 2026-12-22). One record per permit: its rows (one per regulated
              activity) are one operation only when they agree on every other column the record uses (SAME); else
              none is published (counted, named in the log by number). One activity twice with different counts
              withholds the permit too; an exact repeat is folded.
  name        "Facility Name" (the list also has "Combined Owner", the permit holder: never read).
  address     none. "Address 1", "Address 2", "City", "State" and "Zip" stand beside "Combined Owner" and neither
              the page nor the file says whose address they are; an address is kept only where the agency labels it
              the operation's location. None of these columns is read.
  county      "County Name" as written.
  animals     one entry per row: {label "Allowable Count", kind "Regulated Activity" as written, count "Allowable
              Count"} (a blank count: the entry without a count). The label is the list's own heading for the
              number.
  type        "Permit Type" as written (Swine State COC, Cattle NPDES COC, Animal Individual State ...); the list
              does not define COC: kept as written, counted ("permit types with a code the list does not define").
  permits     {number: the permit number, type_as_written: "Permit Type"}: the list's column is "Permit Number",
              so each entry is a permit.
  dates       "Issued Date", "Effective Date", "Expiration Date" under the list's own headings, as YYYY-MM-DD (the
              file stores them as spreadsheet day numbers, counted from 1899-12-30).
  point       "Location Lat Num" and "Location Long Num" as numbers; point_basis not_stated (the list does not say
              what the point marks).
  record_url  none: the list links no record of a permit.
  norm        status not_stated; family from "Regulated Operation" by FAMILY (Swine swine, Cattle cattle, Wet Poultry
              poultry, Horses, Sheep and Other Animals other; a blank adds none; another word stops the read); class
              none.
  link_ids    nc_permit: the permit number; npdes_permit as well where it has the federal form (NCA and six digits).

The key: a row whose permit number does not match KEY is not published, counted as "key outside its pattern", and its
key is never logged.

The file: an XLSX workbook read with the standard library (xlsx_table): its first sheet, shared strings and inline
strings as text, numbers as numbers; a member over XLSX_MAX bytes unpacked, a document type declaration, a formula
error cell or a malformed workbook fails the read. A cell beyond the list's columns (HEADER) fails the read before a
row is laid out, and a sheet of more than MAX_ROWS rows or MAX_CELLS cells fails it (too_large). The dates are day
numbers of the 1900 date system; a workbook that declares another (date1904) fails the read and is never converted. The title must be the list's title with a date; the header row must
be HEADER exactly, in order; a data row with a cell beyond the header fails the read.

Contact text: the rows that share a key are compared as the list gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address (operations.schema.reads_as_contact) is left blank and counted
(operations.base.blank_contact_groups), so one such cell never stops a read.

Fields not kept, and why
  "Combined Owner" (the permit holder's name), "Address 1", "Address 2", "City", "State", "Zip" (above); "Number Of
  Lagoons" (the record has no field for it); "Admin Region" (the DEQ regional office).
"""
from __future__ import annotations

import io
import re
import zipfile
import zlib
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, check_columns,
                             fetch)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "nc-deq-afo"
STATE = "NC"
VERSION = 1
SITE = "https://www.deq.nc.gov"
PAGE = (SITE + "/about/divisions/water-resources/water-quality-permitting/animal-feeding-operations/"
        "animal-facility-map")
LINK = re.compile(r'href="(?:https://www\.deq\.nc\.gov)?(/listpermittedanimalfacilities(\d{8})xlsx/open)"')
TITLE = re.compile(r"List of Permitted Animal Facilities: ([A-Z][a-z]+ \d{1,2}, \d{4})")
HEADER = ("Permit Number", "Facility Name", "Combined Owner", "Regulated Operation", "Permit Type",
          "Regulated Activity", "Allowable Count", "Number Of Lagoons", "Issued Date", "Effective Date",
          "Expiration Date", "Admin Region", "County Name", "Location Lat Num", "Location Long Num", "Address 1",
          "Address 2", "City", "State", "Zip")
# the columns the record uses; every other column of a row is dropped before anything else reads it
COLUMNS = {"Permit Number": ("text", True), "Facility Name": ("text", True), "Regulated Operation": ("text", True),
           "Permit Type": ("text", True), "Regulated Activity": ("text", True), "Allowable Count": ("number", True),
           "Issued Date": ("number", True), "Effective Date": ("number", True), "Expiration Date": ("number", True),
           "County Name": ("text", True), "Location Lat Num": ("number", True),
           "Location Long Num": ("number", True)}
DATES = ("Issued Date", "Effective Date", "Expiration Date")
# the columns that are the permit's, not the activity's: a permit's rows must agree on them
SAME = ("Facility Name", "Permit Type", *DATES, "County Name", "Location Lat Num", "Location Long Num")
TEXT = ("Facility Name", "Regulated Operation", "Permit Type", "Regulated Activity", "County Name")
ANIMAL_LABEL = "Allowable Count"
FAMILY = {"Swine": "swine", "Cattle": "cattle", "Wet Poultry": "poultry", "Horses": "other", "Sheep": "other",
          "Other Animals": "other"}
KEY = re.compile(r"[A-Z]{3}\d{6}")
NPDES = re.compile(r"NCA\d{6}")
CODE = re.compile(r"\bCOC\b")
EPOCH = date(1899, 12, 30)
XLSX_MAX = 50_000_000        # bytes unpacked, all members read
MAX_COLS = len(HEADER)       # a cell beyond the list's columns fails the read
MAX_ROWS = 100_000           # the sheet's rows, blank ones included (the list of 2026-04-23 has a few thousand)
MAX_CELLS = MAX_ROWS * MAX_COLS
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PNS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CELL = re.compile(r"([A-Z]{1,3})(\d+)")
INT = re.compile(r"-?\d+")
FLOAT = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


# ------------------------------------------------------------------ the XLSX file

def _xml(z: zipfile.ZipFile, name: str, budget: list) -> ET.Element:
    try:
        info = z.getinfo(name)
    except KeyError as e:
        raise ReadError("malformed", "the workbook lacks a part it needs") from e
    budget[0] -= info.file_size
    if budget[0] < 0:
        raise ReadError("too_large", "the workbook unpacks to more than the reader allows")
    data = z.read(name)
    if len(data) > info.file_size or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ReadError("malformed", "the workbook holds a part the reader refuses")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise ReadError("malformed", "a part of the workbook is not well-formed") from e


def _col(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _text(el) -> str:
    """A string item's text: its own t, or its runs' t (phonetic runs left out)."""
    t = el.find(NS + "t")
    if t is not None:
        return t.text or ""
    return "".join(r.findtext(NS + "t") or "" for r in el.findall(NS + "r"))


def xlsx_table(body: bytes) -> list[list]:
    """The first sheet's rows, each a list of cells by column (None for an empty cell): text as written, numbers as
    int or float. Raises ReadError (malformed, too_large) for anything the reader cannot read whole."""
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
    except (zipfile.BadZipFile, ValueError) as e:
        raise ReadError("malformed", "the file is not an XLSX workbook") from e
    budget = [XLSX_MAX]
    try:
        book = _xml(z, "xl/workbook.xml", budget)
        pr = book.find(NS + "workbookPr")
        if pr is not None and (pr.get("date1904") or "0").strip().lower() not in ("0", "false"):
            raise ReadError("malformed", "the workbook's dates are not in the 1900 date system")
        sheet = book.find(f"{NS}sheets/{NS}sheet")
        rid = sheet.get(RNS + "id") if sheet is not None else None
        rels = _xml(z, "xl/_rels/workbook.xml.rels", budget)
        target = next((r.get("Target") for r in rels.findall(PNS + "Relationship") if r.get("Id") == rid), None)
        if not target or ".." in target:
            raise ReadError("malformed", "the workbook names no first sheet")
        target = target.lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = [_text(si) for si in _xml(z, "xl/sharedStrings.xml", budget).findall(NS + "si")]
        rows, n_cells = [], 0
        for r in _xml(z, target, budget).iter(NS + "row"):
            if len(rows) >= MAX_ROWS:
                raise ReadError("too_large", "the sheet holds more rows than the reader allows")
            cells = {}
            for c in r.findall(NS + "c"):
                n_cells += 1
                if n_cells > MAX_CELLS:
                    raise ReadError("too_large", "the sheet holds more cells than the reader allows")
                m = CELL.fullmatch(c.get("r") or "")
                if not m:
                    raise ReadError("malformed", "a cell has no reference")
                if _col(m.group(1)) >= MAX_COLS:
                    raise ReadError("malformed", "a cell lies beyond the list's columns")
                kind, v = c.get("t"), c.findtext(NS + "v")
                if kind == "s":
                    if v is None or not v.isdigit() or int(v) >= len(shared):
                        raise ReadError("malformed", "a cell names no shared string")
                    val = shared[int(v)]
                elif kind == "inlineStr":
                    is_ = c.find(NS + "is")
                    val = _text(is_) if is_ is not None else None
                elif kind == "str":
                    val = v
                elif kind in (None, "n"):
                    if v is None:
                        val = None
                    elif INT.fullmatch(v):
                        val = int(v)
                    elif FLOAT.fullmatch(v):
                        val = float(v)
                    else:
                        raise ReadError("malformed", "a number cell holds no number")
                else:                       # e (an error), b (a true or false), d (a date as text)
                    raise ReadError("malformed", "a cell holds a kind of value the reader does not read")
                cells[_col(m.group(1))] = val
            rows.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
        return rows
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError, EOFError, zlib.error) as e:
        if isinstance(e, ReadError):
            raise
        raise ReadError("malformed", "the workbook could not be unpacked") from e


def day(v) -> str | None:
    """A spreadsheet day number as YYYY-MM-DD; None for none. A day with a fraction (a time) or out of range fails."""
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 2_958_465:
        raise ReadError("columns", "a date cell is not a whole day number")
    return (EPOCH + timedelta(days=v)).isoformat()


def list_rows(table: list[list]) -> tuple[list[dict], str]:
    """(data rows as {heading: cell} for COLUMNS only, the list's date YYYY-MM-DD) from the sheet's rows."""
    if not table or not table[0] or not isinstance(table[0][0], str):
        raise ReadError("malformed", "the file has no title")
    m = TITLE.fullmatch(table[0][0].strip())
    try:
        listed = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat() if m else None
    except ValueError:
        listed = None
    if not listed:
        raise ReadError("malformed", "the file's title is not the list's title with its date")
    i = 1
    while i < len(table) and not any(c is not None for c in table[i]):
        i += 1
    if i >= len(table) or tuple(as_written(c) if isinstance(c, str) else c for c in table[i]) != HEADER:
        raise ReadError("columns", "the file's header is not the list's columns")
    rows = []
    for cells in table[i + 1:]:
        if not any(c is not None for c in cells):
            continue
        if len(cells) > len(HEADER):
            raise ReadError("malformed", "a row has a cell beyond the header")
        full = dict(zip(HEADER, cells + [None] * (len(HEADER) - len(cells))))
        rows.append({k: full[k] for k in COLUMNS})
    if not rows:
        raise ReadError("empty", "the file holds no rows")
    return rows, listed


# ------------------------------------------------------------------ records

def record(rows: list[dict], read_at: str, source_updated: str | None) -> dict:
    a = rows[0]
    key = as_written(a["Permit Number"])
    lat, lon = a["Location Lat Num"], a["Location Long Num"]
    has_point = lat is not None and lon is not None
    ptype = as_written(a["Permit Type"])
    dates = {label: d for label in DATES if (d := day(a[label]))}
    animals, seen = [], set()
    for r in rows:
        kind, count = as_written(r["Regulated Activity"]), r["Allowable Count"]
        if (kind, count) in seen:
            continue
        seen.add((kind, count))
        animals.append({k: v for k, v in {"label": ANIMAL_LABEL, "kind": kind, "count": count}.items()
                        if v is not None})
    families = []
    for r in rows:
        op = as_written(r["Regulated Operation"])
        if op is not None:
            families.append(FAMILY[op])
    links = {"nc_permit": key}
    if NPDES.fullmatch(key):
        links["npdes_permit"] = key
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["Facility Name"], county_as_written=a["County Name"],
        lat=lat if has_point else None, lon=lon if has_point else None,
        point_basis="not_stated" if has_point else "none",
        animals_as_written=animals, type_as_written=ptype,
        permits=[{k: v for k, v in {"number": key, "type_as_written": ptype}.items() if v}],
        dates_as_written=dates, link_ids=links, source_updated=source_updated, read_at=read_at,
        norm={"family": family_of(families), "status": "not_stated", "class_as_listed": None})


def _same(a: dict) -> tuple:
    return tuple(as_written(a[k]) if isinstance(a[k], str) else a[k] for k in SAME)


def build(rows: list[dict], read_at: str, source_updated: str | None = None,
          listed: str | None = None) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the list's rows; independent of row order."""
    check_columns(rows, COLUMNS)
    for a in rows:          # every row's animal word first: a row set aside below included
        op = as_written(a["Regulated Operation"])
        if op is not None and op not in FAMILY:
            raise UnknownWord("regulated operation")
        for d in DATES:
            day(a[d])
    groups, dropped = {}, {}
    for a in rows:
        key = as_written(a["Permit Number"])
        if not KEY.fullmatch(key or ""):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)

    def disagree(rs):
        if len({_same(x) for x in rs}) > 1:
            return True
        counts = {}
        for x in rs:
            counts.setdefault(as_written(x["Regulated Activity"]), set()).add(x["Allowable Count"])
        return any(len(v) > 1 for v in counts.values())

    withheld = sorted(k for k, rs in groups.items() if disagree(rs))
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = []
    for k in sorted(kept):
        rs = sorted(kept[k], key=lambda x: (as_written(x["Regulated Activity"]) or "",
                                            -1 if x["Allowable Count"] is None else x["Allowable Count"]))
        out.append(record(rs, read_at, source_updated))
    if withheld:
        dropped["rows of one permit that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": sum(1 for r in out if r["lat"] is None),
             "points outside the state's box": sum(1 for r in out if r.get("point_outside_box")),
             "points that are not coordinates": sum(1 for r in out if r.get("point_not_a_coordinate")),
             "permit types with a code the list does not define": sum(
                 1 for r in out if CODE.search(r["type_as_written"] or "")),
             "permits whose expiration date is before the list's date": sum(
                 1 for r in out if listed and (r["dates_as_written"].get("Expiration Date") or "9") < listed)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


# ------------------------------------------------------------------ the run

def file_link(page: bytes) -> tuple[str, str]:
    """(the file's address, its date YYYY-MM-DD) from the page: exactly one list file linked."""
    text = page.decode("utf-8", "replace")
    found = {(p, d) for p, d in LINK.findall(text)}
    if len(found) != 1:
        raise ReadError("malformed", "the page does not link exactly one list file")
    path, stamp = found.pop()
    try:
        when = datetime.strptime(stamp, "%Y%m%d").date().isoformat()
    except ValueError as e:
        raise ReadError("malformed", "the list file's name carries no date") from e
    return SITE + path, when


def probe(ctx) -> dict:
    url, when = file_link(fetch(ctx, PAGE, redirects=True, max_bytes=2_000_000))
    return {"source_updated": when, "url": url}


def read(ctx, probed: dict) -> ReadResult:
    url = probed.get("url") or file_link(fetch(ctx, PAGE, redirects=True, max_bytes=2_000_000))[0]
    rows, listed = list_rows(xlsx_table(fetch(ctx, url, redirects=True, max_bytes=20_000_000)))
    records, dropped, notes, withheld = build(rows, ctx.read_at, listed, listed)
    return ReadResult(records=records, stated_count=len(rows), rows_read=len(rows), dropped=dropped,
                      source_updated=listed, notes=notes, withheld=withheld)
