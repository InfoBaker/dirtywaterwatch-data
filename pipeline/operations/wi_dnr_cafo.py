"""Wisconsin DNR's concentrated animal feeding operation permits -> data/build/operations/wi-dnr-cafo.json.

Source (registry wi-dnr-cafo; public, no sign-in, no token, no bot check met on 2026-12-22)
  The Department of Natural Resources' "CAFO Search" (Runoff Management, PAGE). The page's own script posts JSON to
  the service SEARCH: {"ShowAll": false, "ReportOutput": "Table", "Region", "County", "Animal", "PermitteeName",
  "FIN", "PermitNumber", "PermitStatus"}, and the page's "Count by Status" tab posts an empty body to REGION_STATUS.
  The Permit Status field offers two words, Current and Expired (read 2026-12-22). A read sends one POST of the
  search a status (STATUSES), every other field blank, and one POST of the count by status. Each search answers
  {"success": true, "data": {"hasResult", "content", "reportOutput": "Table"}}, the content one HTML table with the
  columns of COLUMNS; each row's last cell links to the permit's detail page (/swampereporting/cafo/detail/<id>).

A run: three POSTs (3 requests; about 67 KB on 2026-12-22). The POSTs go through the pipeline's shared transport like
every GET (common.http_get): a POST is sent once, directly, and never retried through a proxy (http_fallback retries a
GET only). The service gives no data date, so it is read whole each run.

Count check: the count by status is a table of the department's regions with Current, Expired and Total permits
(REGION_COLUMNS); each region's Total must be its Current plus its Expired, and each search's rows must equal the
sum of that status's column (on 2026-12-22: 294 Current, 52 Expired, 346 in all, equal to the rows read).

Status (rule: from the permit version in force, never from every version). The status of a row is the Permit Status
its search asked for, as written: STATUS, Current in force, Expired not in force. An operation's rows are the
versions of its permit (the number's reissuance and modification numbers, "0061824-04-0"): the version in force is
the one of the greatest reissuance number, then modification number; its status and animal type are the record's,
and every version is a permit line with its own status. Rows of that version that disagree withhold the operation.

Record (operations/schema.py)
  source_key  the WPDES permit number, the seven digits before the reissuance number (KEY; "0061824"): the number
              stays when the permit is reissued. One record a number. The rows of one number must agree on name and
              county (SAME); rows that disagree are not published (counted, named in the log by number). On
              2026-12-22 one number was on two Current rows with different names, counties and detail pages: withheld.
  name        "Permittee Name" as written: the list's one name column, which the department heads Permittee Name (the
              person or company that holds the permit).
  town        none: the list gives none. address: none.
  county      "County" as written; a placeholder is no county.
  point       none: the list gives no coordinates (point_basis none; listed, not mapped). No point is joined from
              another source here and none is made.
  animals     one entry {label "Animal Type" (the column's heading), kind as written, count null}: the list gives no
              head count. Words of the page's own Animal Type field (read 2026-12-22) map to a family by FAMILY_OF;
              another word fails the read; a blank kind is no entry and family not_stated.
  permits     one entry a version: "Permit #" as written as the number, its status as written.
  norm        status by STATUS; family by FAMILY_OF; class none.
  record_url  the version in force's detail page (DETAIL_URL with the row's own id): five were opened 2026-12-22, each
              served whole with no sign-in, its permit number, reissuance number, county and animal type equal to
              the list's row.
  link_ids    wi_wpdes_permit (the seven digits); wi_dnr_permit_detail (the detail page's id); npdes_permit: "WI" and
              the seven digits, the form of the permit number in EPA's ICIS-NPDES file (on 2026-12-22, 265 of 346 rows
              matched a permit there, 224 of them under the same name).

Contact text: the rows that share a number are compared as the list gives them; then every text cell the record uses
that reads as a telephone number or an e-mail address is left blank and counted (operations.base.blank_contact_groups).

Fields not read, and why
  Region (the department's region code): the record has no field for it. The detail page is never read by a run: it
  carries the permittee's mailing address beside the location, never part of a record.
"""
from __future__ import annotations

import dataclasses
import json
import re
from html.parser import HTMLParser

import requests

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, fetch)
from operations.schema import as_written, family_of, operation

SOURCE_ID = "wi-dnr-cafo"
STATE = "WI"
VERSION = 1
PAGE = "https://apps.dnr.wi.gov/swampereporting/CAFO/Index"
SEARCH = "https://apps.dnr.wi.gov/swampereporting/api/CafoApi/Search"
REGION_STATUS = "https://apps.dnr.wi.gov/swampereporting/api/CafoApi/RegionStatus"
DETAIL_URL = "https://apps.dnr.wi.gov/swampereporting/cafo/detail/{}"
DETAIL = re.compile(r"/swampereporting/cafo/detail/([1-9]\d{0,8})")
COLUMNS = ("Permittee Name", "Permit #", "Animal Type", "County", "Region", "Actions")
REGION_COLUMNS = ("Region", "Current", "Expired", "Total")
STATUSES = ("Current", "Expired")
STATUS = {"Current": "in_force", "Expired": "not_in_force"}
PERMIT = re.compile(r"(\d{7})-(\d{2})-(\d)")
ANIMAL_LABEL = "Animal Type"
FAMILY_OF = {"Dairy": "cattle", "Beef": "cattle", "Veal Calves": "cattle", "Swine": "swine", "Chickens": "poultry",
             "Turkeys": "poultry", "Ducks": "poultry", "Sheep": "other", "Horses": "other"}
PLACEHOLDER = {"address unknown", "unknown", "tbd", "n/a", "na", "not available", "none"}
SAME = ("Permittee Name", "County")
TEXT = ("Permittee Name", "Animal Type", "County")
BODY = {"ShowAll": False, "ReportOutput": "Table", "Region": "", "County": "", "Animal": "", "PermitteeName": "",
        "FIN": "", "PermitNumber": ""}


def value(v):
    """A cell as written, a placeholder word null."""
    v = as_written(v)
    return None if v is not None and v.strip().lower() in PLACEHOLDER else v


class _Table(HTMLParser):
    """Every table's rows as lists of (text, first link) cells, header cells included."""

    def __init__(self):
        super().__init__()
        self.tables, self._row, self._cell, self._link = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._link = "", None
        elif tag == "a" and self._cell is not None and self._link is None:
            self._link = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append((self._cell, self._link))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.tables[-1].append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell += data


def _answer(body: bytes):
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the source did not answer JSON") from e
    if not isinstance(d, dict) or d.get("success") is not True or "data" not in d:
        raise ReadError("not_json", "the source's answer is not a successful result")
    return d["data"]


def _tables(html: str) -> list:
    p = _Table()
    p.feed(html)
    p.close()
    return p.tables


def stated_counts(body: bytes) -> dict:
    """{status: the count the department states} from the count by status, checked: one table with the header
    REGION_COLUMNS, every count a whole number, each region's Total its Current plus its Expired."""
    data = _answer(body)
    if not isinstance(data, str):
        raise ReadError("malformed", "the count by status is not a table")
    tables = _tables(data)
    if len(tables) != 1 or not tables[0]:
        raise ReadError("malformed", "the count by status does not hold one table")
    head = tuple(c.strip() for c, _ in tables[0][0])
    if head != REGION_COLUMNS:
        raise ReadError("columns", "the count by status's columns are not the ones the reader knows")
    total = {s: 0 for s in STATUSES}
    for cells in tables[0][1:]:
        nums = [c.strip() for c, _ in cells[1:]]
        if len(cells) != len(REGION_COLUMNS) or not all(n.isdigit() for n in nums):
            raise ReadError("malformed", "a row of the count by status is not three whole numbers")
        cur, exp, tot = (int(n) for n in nums)
        if cur + exp != tot:
            raise ReadError("count_mismatch", "a region's total is not its current and expired permits")
        total["Current"] += cur
        total["Expired"] += exp
    return total


def search_rows(body: bytes, status: str) -> list[dict]:
    """One search's rows as {column: cell}, with its status and its detail id: one table with the header of COLUMNS,
    each row's last cell linked to its detail page. An answer with no result and no table is no rows."""
    data = _answer(body)
    if not isinstance(data, dict) or data.get("reportOutput") != "Table":
        raise ReadError("malformed", "the search did not answer a table")
    content = data.get("content")
    if not isinstance(content, str):
        raise ReadError("malformed", "the search's answer holds no table")
    tables = _tables(content)
    if not tables and data.get("hasResult") is False:
        return []
    if len(tables) != 1 or not tables[0]:
        raise ReadError("malformed", "the search's answer does not hold one table")
    head = tuple(c.strip() for c, _ in tables[0][0])
    if head != COLUMNS:
        raise ReadError("columns", "the search's columns are not the ones the reader knows")
    rows = []
    for cells in tables[0][1:]:
        if len(cells) != len(COLUMNS):
            raise ReadError("malformed", "a result row's cells do not match the header")
        m = DETAIL.fullmatch(cells[-1][1] or "")
        if not m:
            raise ReadError("malformed", "a result row is not linked to its detail page")
        a = {c: text for c, (text, _) in zip(COLUMNS[:-1], cells)}
        a.update(status=status, detail=m.group(1))
        rows.append(a)
    return rows


def _version(a: dict) -> tuple[int, int]:
    m = PERMIT.fullmatch(a["Permit #"].strip())
    return int(m.group(2)), int(m.group(3))


def in_force(rows: list[dict]):
    """The rows of the version in force (the greatest reissuance, then modification number), or None when they
    disagree."""
    top = max(_version(r) for r in rows)
    tied = [r for r in rows if _version(r) == top]
    if len({tuple(sorted(r.items())) for r in tied}) > 1:
        return None
    return tied[0]


def record(rows: list[dict], read_at: str) -> dict:
    current = in_force(rows)
    key = PERMIT.fullmatch(current["Permit #"].strip()).group(1)
    kind = value(current["Animal Type"])
    versions = sorted(rows, key=_version)
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=value(current["Permittee Name"]), address_as_written=None, address_basis=None,
        town_as_written=None, county_as_written=value(current["County"]),
        lat=None, lon=None, point_basis="none",
        animals_as_written=[{"label": ANIMAL_LABEL, "kind": kind, "count": None}] if kind else [],
        permits=[{"number": as_written(r["Permit #"]), "status_as_written": r["status"]} for r in versions],
        status_as_written=current["status"],
        record_url=DETAIL_URL.format(current["detail"]),
        link_ids={"wi_wpdes_permit": key, "wi_dnr_permit_detail": current["detail"], "npdes_permit": f"WI{key}"},
        read_at=read_at,
        norm={"family": family_of({FAMILY_OF[kind]} if kind else set()), "status": STATUS[current["status"]],
              "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list]:
    """(records, dropped by reason, notes, withheld keys) from the searches' rows; independent of row order."""
    for a in rows:              # every row's words first: a row set aside below included
        if a["status"] not in STATUS:
            raise UnknownWord("permit status (Permit Status)")
        kind = value(a["Animal Type"])
        if kind is not None and kind not in FAMILY_OF:
            raise UnknownWord("kind of animal (Animal Type)")
    groups, dropped = {}, {}
    for a in rows:
        m = PERMIT.fullmatch((a["Permit #"] or "").strip())
        if not m:
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(m.group(1), []).append(a)
    folded = 0
    for k, rs in groups.items():                 # a row repeated word for word is one
        unique = list({tuple(sorted(r.items())): r for r in rs}.values())
        folded += len(rs) - len(unique)
        groups[k] = unique
    withheld = sorted(k for k, rs in groups.items()
                      if len({tuple(as_written(x[c]) for c in SAME) for x in rs}) > 1 or in_force(rs) is None)
    # the rows of one number are compared as the list gives them; only then is a contact cell blanked
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(rs, read_at) for rs in kept.values()]
    if withheld:
        dropped["rows of one permit number that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows repeated word for word": folded,
             "operations with two or more permit versions": sum(1 for rs in kept.values() if len(rs) > 1),
             "operations with a federal permit number": sum(1 for r in out if "npdes_permit" in r["link_ids"]),
             "operations without a point": len(out)}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld


def post(ctx, url: str, body: dict) -> bytes:
    """One POST through the shared transport (base.fetch: counted, paused, size-held, bot check recorded); a POST is
    sent once and never retried through a proxy."""
    send = ctx.get or requests.post

    def poster(u, **kw):
        return send(u, json=body, **{**kw, "headers": {**kw.get("headers", {}), "Referer": PAGE}})
    return fetch(dataclasses.replace(ctx, get=poster), url)


def probe(ctx) -> dict:
    return {}                   # the service gives no data date: read whole each run


def read(ctx, probed: dict) -> ReadResult:
    stated = stated_counts(post(ctx, REGION_STATUS, {}))
    rows = []
    for s in STATUSES:
        got = search_rows(post(ctx, SEARCH, {**BODY, "PermitStatus": s}), s)
        if len(got) != stated[s]:
            raise ReadError("count_mismatch", f"{len(got)} rows read where the department states {stated[s]}")
        rows += got
    records, dropped, notes, withheld = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=sum(stated.values()), rows_read=len(rows), dropped=dropped,
                      notes=notes, withheld=withheld)
