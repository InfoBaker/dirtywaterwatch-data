"""Mississippi MDEQ's active general permit coverages for animal feeding operations -> data/build/operations/ms-mdeq-afo.json.

Source (registry ms-mdeq-afo; public, no sign-in, no token, no bot check met on 2026-12-22)
  PAGE, the Mississippi Department of Environmental Quality's "Active Permit & Coverage Search" (enSearch Online, Office
  of Pollution Control, Environmental Permits Division). The page says its data come from "MDEQ's enSite (electronic
  environmental Site Information System)" and that "This search will return a maximum of 5000 permits"; "Results will
  show the ID, name, permit/coverage number, permit/coverage type, city, and county" (read 2026-12-22). It is an
  ASP.NET form: a read sends the page's own form back once per permit type (TYPES), with the page's hidden state
  fields (__VIEWSTATE, __VIEWSTATEGENERATOR, __EVENTVALIDATION), every other field blank or "all", sorted by permit
  number. Each answer is one table (uxGrid) with the number of results the page states above it (uxCount), no paging.

POINTS, the department's own map service of enSITE facilities: the hosted layer "Current_ENSITE_Facilities"
  (POINT_LAYER), whose fields latitude and longitude give a pair for an agency interest; the layer's description is
  its name alone and it says nothing of what the pair marks (read 2026-12-23). Its master_ai_id is the list's AI ID.
  After the list is read, the layer is asked for the records' ids (operations/agency_points.py: lists of at most 900
  ids joined by OR, one POST for the layer's own count and one for the rows, only master_ai_id, latitude, longitude
  and county_desc asked for and kept; the layer also holds addresses and staff contacts, never asked for).

A run: the form (one GET), then one POST a permit type, then two POSTs of the layer (6 requests; about 1.3 MB on
2026-12-22). The POSTs go through
the pipeline's shared transport like every GET (common.http_get): a POST is sent once, directly, and never retried
through a proxy (http_fallback retries a GET only). The source gives no data date, so it is read whole each run.

Count check: each answer's table rows must equal the count the page states for it (uxCount), every row's permit type
must be the type asked for, and the table's header must be the six columns of COLUMNS, in order. An answer whose
stated count reaches the search's maximum (LIMIT, 5,000) fails the read: the page does not say whether more coverages
matched, so such an answer is never taken as whole (the largest answer on 2026-12-22 was far below it).

Status: the search answers active permits and coverages only, by its title. That claim is not made here. The
operations' own pages (AI_URL) were read twice: six on 2026-12-22, whose "Active Coverages Available Online" part
agreed with the search, three of them giving the poultry coverage an end date of 10/31/2026, before the read, while
the search listed it; and ten on 2026-12-23, which agreed with the search's rows field by field, the six of them that
hold a poultry coverage each giving it an end date of 10/31/2026. Two operations were read both times: 14 operations
in all, seven with a poultry coverage the search lists and an end date of 10/31/2026 (the source file's
gives_no_status_basis names each by id).
The list has no status column, so every record's status_as_written is null and norm.status not_stated.

Record (operations/schema.py)
  source_key  "AI ID", MDEQ's agency interest id (KEY: a whole number of 1 to 7 digits; 21 to 189,000 range on
              2026-12-22); the operation's page is ai_info.aspx?ai=<AI ID>. An operation holding coverages of two
              types (8 on 2026-12-22: a poultry coverage and a dry litter coverage under one permit number) is one
              record with both coverages, when its rows agree on name, city and county; rows of one id that
              disagree are not published (counted, named in the log by id).
  name        "Agency Interest Name" as written: the list's one name column, MDEQ's name for the agency interest
              (the operation as the department records it).
  town        "City" as written: on the six operation pages read 2026-12-22 it was the city of the physical
              address in each case (and differed from the mailing city on three). The list gives no street address.
  county      "County" as written.
  point       the list and the operation's page give no coordinates; the point is the layer's latitude and longitude
              for the id (agency_points.give_points): kept only for an id with one row (or rows that agree), a pair
              that is a coordinate, and a point inside the county the list names or within 500 m of its outline
              (data/reference/ms-counties.json, operations/counties.py); else no point (point_basis none), counted.
              point_basis not_stated: the layer does not say what its latitude and longitude mark. It gives no method
              field: point_method_as_written null; point_words null. None is made here.
              EPA's point comes second: the source file still says points_from_epa: true, so EPA's permit file reader
              keeps EPA's facility point for the records' federal permit numbers, and the export gives it only to a
              record with no point of its own (export/operations.py, point_basis epa_facility): a record the layer
              gave a point keeps the layer's.
  permits     one entry a coverage: "Permit #" as the number (the placeholder "NOT AVAILABLE" is no number,
              counted), "Permit Type" as kind_as_written ("General Permit - CAFO", "General Permit - Poultry AFO",
              "General Permit - Dry Litter Poultry AFO").
  type        "Permit Type" as written when the operation has one; both in types_as_written when it has two.
  animals     none: the list gives no animal counts.
  norm        status not_stated; family by FAMILY: the two poultry types are poultry; "General Permit - CAFO" names no
              animal and is not_stated.
  record_url  AI_URL with the id: six such pages were opened 2026-12-22, each showing that operation's record (its id
              and county; the page is served whole, with no sign-in).
  link_ids    ms_ai_id (the AI ID); npdes_permit: the permit numbers in the federal form (MSG and six digits).

Placeholders: a city, county or permit number that is only a placeholder word (PLACEHOLDER: Address Unknown, Unknown,
TBD, N/A, NA, Not Available, None) is null.

Contact text: the rows that share an id are compared as the list gives them; then every text cell the record uses that
reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not read, and why
  The search's answer holds only the six columns above. The operation's own page (AI_URL) is never read by a run: it
  carries a mailing address and the department's staff contacts with telephone numbers, which are never part of a
  record. The page's other permit types (Dairy CAFO, Swine CAFO and Poultry CAFO answered no coverages on
  2026-12-22) and individual state operating permits found by industry code are not read.
"""
from __future__ import annotations

import dataclasses
import re
from html.parser import HTMLParser

import requests

from operations.agency_points import NO_POINT, Layer, with_points
from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, fetch)
from operations.schema import as_written, operation

SOURCE_ID = "ms-mdeq-afo"
STATE = "MS"
VERSION = 3                 # 3: the point from the department's Current_ENSITE_Facilities layer (POINT_LAYER)
PAGE = "https://opcgis.deq.state.ms.us/ensearchonline/epd-active-permits-and-coverages.aspx"
AI_URL = "https://opcgis.deq.state.ms.us/ensearchonline/ai_info.aspx?ai={}"
POINT_LAYER = Layer(url="https://mgis19.mdeq.ms.gov/arcgis/rest/services/Hosted/Current_ENSITE_Data/FeatureServer/0",
                    id_field="master_ai_id", lat_field="latitude", lon_field="longitude", county_field="county_desc",
                    id_kind="number")
POINT_BASIS = "not_stated"      # the layer does not say what its latitude and longitude mark
TYPES = ("General Permit - CAFO", "General Permit - Poultry AFO", "General Permit - Dry Litter Poultry AFO")
FAMILY = {"General Permit - CAFO": None, "General Permit - Poultry AFO": "poultry",
          "General Permit - Dry Litter Poultry AFO": "poultry"}
COLUMNS = ("AI ID", "Agency Interest Name", "Permit #", "Permit Type", "City", "County")
HIDDEN = ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION")
LIMIT = 5000                 # the page's own cap on one answer
KEY = re.compile(r"[1-9]\d{0,6}")
NPDES = re.compile(r"MSG\d{6}")
PLACEHOLDER = {"address unknown", "unknown", "tbd", "n/a", "na", "not available", "none"}
TEXT = ("Agency Interest Name", "Permit #", "City", "County")      # the text cells blanked when one reads as contact
SAME = ("Agency Interest Name", "City", "County")                  # rows of one id fold only when these agree


def value(v):
    """A cell as written, a placeholder word null."""
    v = as_written(v)
    return None if v is not None and v.strip().lower() in PLACEHOLDER else v


class _Form(HTMLParser):
    """The page's hidden state fields and the permit types its form offers."""

    def __init__(self):
        super().__init__()
        self.hidden, self.options, self._in_type = {}, [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and a.get("name") in HIDDEN:
            self.hidden[a["name"]] = a.get("value") or ""
        elif tag == "select":
            self._in_type = a.get("name") == "uxPermitType"
        elif tag == "option" and self._in_type:
            self.options.append(a.get("value"))

    def handle_endtag(self, tag):
        if tag == "select":
            self._in_type = False


class _Grid(HTMLParser):
    """The result table uxGrid as rows of (text, link) cells, and the count the page states (uxCount)."""

    def __init__(self):
        super().__init__()
        self.rows, self.count, self.grids = [], None, 0
        self._depth, self._row, self._cell, self._link, self._in_count = 0, None, None, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "span" and a.get("id") == "uxCount":
            self._in_count, self.count = True, ""
        if tag == "table":
            if a.get("id") == "uxGrid":
                self.grids += 1
                self._depth = 1
            elif self._depth:
                self._depth += 1
        if not self._depth:
            return
        if tag == "tr":
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell, self._link = "", None
        elif tag == "a" and self._cell is not None and self._link is None:
            self._link = a.get("href")

    def handle_endtag(self, tag):
        if tag == "span":
            self._in_count = False
        if not self._depth:
            return
        if tag == "td" and self._cell is not None:
            self._row.append((self._cell, self._link))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        elif tag == "table":
            self._depth -= 1

    def handle_data(self, data):
        if self._in_count:
            self.count += data
        if self._depth and self._cell is not None:
            self._cell += data


def _text(body: bytes) -> str:
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "the page is not UTF-8 text") from e


def form_state(body: bytes) -> dict:
    """The hidden state fields the form must send back; every permit type of TYPES must be offered."""
    p = _Form()
    p.feed(_text(body))
    if set(p.hidden) != set(HIDDEN) or not p.hidden["__VIEWSTATE"] or not p.hidden["__EVENTVALIDATION"]:
        raise ReadError("malformed", "the search form lacks its state fields")
    if not set(TYPES) <= set(p.options):
        raise ReadError("columns", "the search form no longer offers a permit type the reader asks for")
    return p.hidden


def form_body(state: dict, permit_type: str) -> dict:
    """The form as the page sends it for one permit type: every other field blank or "all", sorted by permit number."""
    return {**state, "__EVENTTARGET": "", "__EVENTARGUMENT": "", "uxName": "", "uxSIC": "",
            "uxCity$uxCity": "$$$", "uxCounty$uxCounty": "$$$", "uxBasin$uxBasin": "$$", "uxPermitNumber": "",
            "uxPermitType": permit_type, "uxSort": "PNUMBER", "uxSubmit": "SEARCH"}


def table(body: bytes, permit_type: str) -> tuple[list[dict], int]:
    """(rows as {column: cell}, the count the page states) of one answer, checked: one table with the header of
    COLUMNS, as many rows as the stated count, every row of the type asked for and its id linked to its own page."""
    g = _Grid()
    g.feed(_text(body))
    count = (g.count or "").strip()
    if not count.isdigit():
        raise ReadError("count_mismatch", "the answer states no count")
    n = int(count)
    if n >= LIMIT:              # the search's own cap reached: more coverages may match than it returned
        raise ReadError("count_mismatch", "the answer reaches the search's maximum of results and may be cut short")
    if n == 0 and g.grids == 0:
        return [], 0
    if g.grids != 1 or not g.rows:
        raise ReadError("malformed", "the answer does not hold one result table")
    head = tuple(" ".join(c.split()) for c, _ in g.rows[0])
    if head != COLUMNS:
        raise ReadError("columns", "the result table's columns are not the ones the reader uses")
    rows = []
    for cells in g.rows[1:]:
        if len(cells) != len(COLUMNS):
            raise ReadError("malformed", "a result row's cells do not match the header")
        a = {c: text for c, (text, _) in zip(COLUMNS, cells)}
        key = a["AI ID"].strip()
        if cells[0][1] != f"ai_info.aspx?ai={key}":
            raise ReadError("malformed", "a result row's id is not linked to its own page")
        if as_written(a["Permit Type"]) != permit_type:
            raise ReadError("malformed", "a result row is of another permit type than the one asked for")
        rows.append(a)
    if len(rows) != n:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the page states {n}")
    return rows, n


def record(rows: list[dict], read_at: str) -> dict:
    a = rows[0]
    key = a["AI ID"].strip()
    coverages = sorted(((value(r["Permit #"]), as_written(r["Permit Type"])) for r in rows),
                       key=lambda p: (TYPES.index(p[1]), p[0] or ""))
    types = list(dict.fromkeys(t for _, t in coverages))
    numbers = list(dict.fromkeys(n for n, _ in coverages if n and NPDES.fullmatch(n)))
    links = {"ms_ai_id": key}
    if numbers:
        links["npdes_permit"] = numbers[0] if len(numbers) == 1 else numbers
    fams = {FAMILY[t] for t in types} - {None}
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a["Agency Interest Name"], address_as_written=None, address_basis=None,
        town_as_written=value(a["City"]), county_as_written=value(a["County"]),
        lat=None, lon=None, point_basis="none",
        type_as_written=types[0] if len(types) == 1 else None,
        types_as_written=types if len(types) > 1 else None,
        permits=[{k: v for k, v in (("number", n), ("kind_as_written", t)) if v} for n, t in coverages],
        status_as_written=None,
        record_url=AI_URL.format(key), link_ids=links, read_at=read_at,
        norm={"family": "not_stated" if not fams else (fams.pop() if len(fams) == 1 else "mixed"),
              "status": "not_stated", "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the answers' rows; independent of row order."""
    for a in rows:              # every row's type first: a row set aside below included
        if as_written(a["Permit Type"]) not in TYPES:
            raise UnknownWord("permit type (Permit Type)")
    groups, dropped = {}, {}
    for a in rows:
        key = a["AI ID"].strip()
        if not KEY.fullmatch(key):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(key, []).append(a)
    withheld = sorted((k for k, rs in groups.items() if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1),
                      key=lambda k: (len(k), k))
    # the rows of one id are compared as the list gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs, read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one id that disagree"] = sum(len(groups[k]) for k in withheld)
    no_number = sum(1 for rs in kept.values() for r in rs if as_written(r["Permit #"]) and not value(r["Permit #"]))
    notes = {CONTACT_NOTE: blanked,
             "operations with two or more coverages": sum(1 for rs in kept.values() if len(rs) > 1),
             NO_POINT: len(out),
             "coverages whose permit number is a placeholder": no_number}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def post(ctx, url: str, data: dict) -> bytes:
    """One POST of the form through the shared transport (base.fetch: counted, paused, size-held, bot check
    recorded); a POST is sent once and never retried through a proxy."""
    send = ctx.get or requests.post

    def poster(u, **kw):
        return send(u, data=data, **{**kw, "headers": {**kw.get("headers", {}), "Referer": PAGE}})
    return fetch(dataclasses.replace(ctx, get=poster), url)


def probe(ctx) -> dict:
    return {}                   # the source gives no data date: read whole each run


def read(ctx, probed: dict) -> ReadResult:
    state = form_state(fetch(ctx, PAGE))
    rows, stated = [], 0
    for t in TYPES:
        got, n = table(post(ctx, PAGE, form_body(state, t)), t)
        rows += got
        stated += n
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    records, notes = with_points(ctx, POINT_LAYER, POINT_BASIS, records, notes)
    return ReadResult(records=records, stated_count=stated, rows_read=len(rows), dropped=dropped, notes=notes,
                      withheld=withheld)
