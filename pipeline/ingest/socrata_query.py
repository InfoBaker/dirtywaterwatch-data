"""One query of a Socrata open-data table (SODA 2.0, /resource/<id>.json, or the table's metadata, /api/views/<id>.json),
for the farm waste readers of Texas's and Connecticut's open-data portals and the Maryland sewer overflow readers (not a
feed; no __main__).

  get_json(url, params, counter, source_id): one GET by the shared transport (common.http_get), counted against the
  run's request budget (ingest/echo_pacing.Requests), after a pause of PAUSE_S seconds; a redirect, an HTTP error, a
  body over the caller's byte limit (a stated Content-Length over it is refused before the body is read; a body that
  passes it while it is received is dropped), an answer that is not JSON, or a SODA error object is a QueryError with
  the pipeline's own words: the answer's code at most when it has SODA's own form ("query.soql.no-such-column",
  CODE_WORD), never its message and never a code of another form.
  read_all(url, where, order, ...): the service's count of a query, then every page of its rows ($limit PAGE_ROWS,
  $offset in $order) until the rows read equal the count; a page that is empty or short before then, rows beyond the
  count, or a run past its time limit (deadline, a time.monotonic() value) is a QueryError: the read is not used.
  fill_shares(rows, fields) and check_fill(prev, now, what): the share of rows that fill each field the reader uses,
  and a QueryError when a field the last good read filled is now filled on fewer than SHORT_SHARE (nine tenths) of
  that share (a renamed or emptied column: the saved records stay).
  count_of(answer): the whole number of a one-row count answer ([{"n": "114"}]).
  rows_updated_at(meta): the table's rowsUpdatedAt (epoch seconds) as UTC ISO, or None.

The retired export. Socrata answered the whole-table export /api/views/<id>/rows.csv?accessType=DOWNLOAD until it
retired that address on 2026-12-22 (HTTP 410 "feature_deprecated"; deprecated 2026-10-07). Readers whose record ids
and saved rows were built from that export read the same table through the resource address instead and write each
row in the export's own form, so a record keeps its id, its fields and its values:
  export_columns(meta): the table's columns from its metadata (columns: fieldName, the resource address's key; name,
  the export's header; dataTypeName and format, the export's value form), in their position order; the platform's own
  columns (a fieldName beginning ":") are left out. The name map is read from the metadata on every read, never kept
  in the code.
  export_text(column, value): a resource value in the export's form, as measured on 2026-12-26 against the last
  export reads of Maryland's two sewer overflow tables (all 27,479 rows of the frozen table equal): no value (the
  resource address leaves an empty cell out of its row) is ""; a calendar_date shown as a date ("view": "date") is
  MM/DD/YYYY ("2023-02-23T00:00:00.000" -> "02/23/2023"); a number drops the zeros after its decimal point
  ("84658.20" -> "84658.2", "771" unchanged); a currency number keeps its format's decimals ("750" -> "750.00"); text
  is as given. A column of another kind or display form, or a value of another shape, is a QueryError: its export
  form was never measured.
  read_export(domain, dataset, ...): the metadata, then read_all of /resource/<id>.json in :id order (the count, every
  page, rows equal to the count), then the metadata again; a read during which rowsUpdatedAt moved, a row with a
  field the metadata does not list, or a value that has no export form is a QueryError: the read is not used and the
  reader keeps its saved records. Returns {meta, count, header, rows}: header the export's column names, rows dicts
  keyed by them.
  export_csv(header, rows): the rows as CSV text under the export's header (the saved raw copy, replayable as a file).
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
from datetime import UTC, datetime
from decimal import Decimal

import requests

from common import HEADERS, http_get
from ingest.echo_pacing import Requests

PAUSE_S = 1.0               # between two requests to one host
TIMEOUT = (20, 180)
CODE_WORD = re.compile(r"query(?:\.[a-z][a-z-]{0,30}){1,4}")     # SODA's own codes: "query.soql.no-such-column"
PAGE_ROWS = 5000            # rows a page
SHORT_SHARE = 0.9


class QueryError(ValueError):
    """A query whose answer cannot be used (module docstring)."""


def take(counter: Requests) -> None:
    if not counter.take():
        raise QueryError("the run's request budget is spent")


def bounded_body(r, max_bytes: int, deadline: float | None = None) -> bytes:
    """The answer's body, held to max_bytes while it is received (a stated length over it is refused first) and to
    the run's time limit (deadline, a time.monotonic() value) while it is received."""
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > max_bytes:
        raise QueryError(f"the table's answer states more than {max_bytes} bytes: not read")
    body, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > max_bytes:
            raise QueryError(f"the table's answer passed {max_bytes} bytes: not read")
        if deadline is not None and time.monotonic() > deadline:
            raise QueryError("the run's time limit passed while an answer was received: the read is not used")
        body.append(piece)
    if deadline is not None and time.monotonic() > deadline:
        raise QueryError("the run's time limit passed while an answer was received: the read is not used")
    return b"".join(body)


def parse(body: bytes):
    """The JSON of an answer; QueryError for one that is not JSON or is a SODA error object."""
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise QueryError("the table did not answer JSON") from e
    if isinstance(d, dict) and (d.get("error") or (d.get("code") and d.get("message"))):
        code = str(d.get("code") or "")
        raise QueryError("the table answered an error" + (f" ({code})" if CODE_WORD.fullmatch(code) else ""))
    return d


def get_json(url: str, params: dict | None, counter: Requests, source_id: str, max_bytes: int, get=None,
             deadline: float | None = None):
    """One GET of a table's query or metadata (module docstring); with deadline, an answer still arriving when the
    run's time limit passes is not used."""
    time.sleep(PAUSE_S)
    take(counter)
    r = http_get(url, get=get or requests.get, source_id=source_id, headers=HEADERS, timeout=TIMEOUT,
                 params=params, stream=True, allow_redirects=False, request_budget=counter)
    try:
        if r.is_redirect:
            raise QueryError("the table answered with a redirect")
        r.raise_for_status()
        return parse(bounded_body(r, max_bytes, deadline))
    finally:
        r.close()


def count_of(answer, key: str = "n") -> int:
    """The count of a one-row count answer; QueryError when it is not one whole number of zero or more."""
    if not (isinstance(answer, list) and len(answer) == 1 and isinstance(answer[0], dict)):
        raise QueryError("the table's count answer is not one row")
    v = answer[0].get(key)
    if not (isinstance(v, (str, int)) and not isinstance(v, bool) and re.fullmatch(r"\d{1,9}", str(v))):
        raise QueryError("the table's count answer holds no count")
    return int(v)


def read_all(url: str, where: str | None, order: str, counter: Requests, source_id: str, max_bytes: int,
             deadline: float, get=None, page_rows: int | None = None, max_rows: int | None = None) -> dict:
    """{count, rows} of a whole query, paged (module docstring); where None reads the whole table; a count over
    max_rows is a QueryError before any page is asked."""
    size = page_rows or PAGE_ROWS
    filt = {"$where": where} if where else {}
    count = count_of(get_json(url, {"$select": "count(*) AS n", **filt}, counter, source_id, 100_000, get,
                              deadline))
    if max_rows is not None and count > max_rows:
        raise QueryError(f"the table counts {count} rows, more than the {max_rows} the reader takes: not read")
    rows: list = []
    while len(rows) < count:
        if time.monotonic() > deadline:
            raise QueryError(f"the run's time limit passed after {len(rows)} of {count} rows: the read is not used")
        page = get_json(url, {**filt, "$order": order, "$limit": str(size), "$offset": str(len(rows))},
                        counter, source_id, max_bytes, get, deadline)
        if not isinstance(page, list):
            raise QueryError("a page of the rows answer is not a list of rows")
        if not page or (len(page) < size and len(rows) + len(page) < count):
            raise QueryError(f"the query answered {len(rows) + len(page)} rows where it counts {count}: a short answer")
        rows += page
    if len(rows) != count:
        raise QueryError(f"the query answered {len(rows)} rows where it counts {count}: a changed answer")
    if time.monotonic() > deadline:
        raise QueryError("the run's time limit passed: the read is not used")
    return {"count": count, "rows": rows}


def fill_shares(rows: list[dict], fields: tuple[str, ...]) -> dict:
    n = len(rows) or 1
    return {f: round(sum(1 for r in rows if str(r.get(f) or "").strip()) / n, 4) for f in fields}


def check_fill(prev: dict | None, now: dict, what: str) -> None:
    """QueryError when a field the last good read filled is now filled on fewer than SHORT_SHARE of that share."""
    lost = [f for f, was in (prev or {}).items() if was and now.get(f, 0) < SHORT_SHARE * was]
    if lost:
        raise QueryError(f"{what} fills {', '.join(sorted(lost))} on fewer rows than the last good read: a changed "
                         "table, the saved records stay")


def rows_updated_at(meta) -> str | None:
    """rowsUpdatedAt of a table's metadata as UTC ISO ("2026-12-02T16:09:44Z"), or None."""
    v = meta.get("rowsUpdatedAt") if isinstance(meta, dict) else None
    if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
        return None
    return datetime.fromtimestamp(v, UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def check_rows(answer, needed: tuple[str, ...], key: str, what: str) -> list[dict]:
    """The rows of a rows answer; QueryError when it is not a list of objects, a row lacks its key, or a value the
    reader reads (needed) is neither absent nor text (SODA leaves an empty cell out of its row)."""
    if not isinstance(answer, list) or not all(isinstance(r, dict) for r in answer):
        raise QueryError(f"{what} is not a list of rows")
    for r in answer:
        if not isinstance(r.get(key), str) or not r[key].strip():
            raise QueryError(f"{what} has a row without its {key}")
        bad = [n for n in needed if n in r and not isinstance(r[n], str)]
        if bad:
            raise QueryError(f"{what} has a row whose {', '.join(bad)} the reader cannot read: a changed table, not "
                             "read")
    return answer


# ---------------------------------------------------------------- the retired export's form (module docstring)

EXPORT_KINDS = {"text", "number", "calendar_date"}
NUMBER_TEXT = re.compile(r"-?\d+(?:\.\d+)?")
FLOATING_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})T00:00:00(?:\.0{1,3})?")   # a date column's value: midnight only
EXPORT_PAGE_ROWS = 5000


def export_columns(meta) -> list[dict]:
    """[{field, name, kind, format}] of the table's own columns in position order (module docstring)."""
    cols = meta.get("columns") if isinstance(meta, dict) else None
    if not isinstance(cols, list) or not cols:
        raise QueryError("the table's metadata lists no columns")
    out = []
    for c in sorted((c for c in cols if isinstance(c, dict)), key=lambda c: c.get("position") or 0):
        field, name = c.get("fieldName"), c.get("name")
        if not (isinstance(field, str) and field and isinstance(name, str) and name.strip()):
            raise QueryError("the table's metadata has a column without its field name or name")
        if field.startswith(":"):
            continue
        fmt = c.get("format") if isinstance(c.get("format"), dict) else {}
        kind = c.get("dataTypeName")
        if kind not in EXPORT_KINDS:
            raise QueryError(f"the table has a column of kind {kind!r}, whose export form the reader does not know")
        if kind == "calendar_date" and fmt.get("view") != "date":
            raise QueryError("the table has a date column shown in a form the reader does not know")
        if kind == "number" and (fmt.get("precisionStyle") not in (None, "standard", "currency")
                                 or (fmt.get("precisionStyle") != "currency" and "precision" in fmt)):
            raise QueryError("the table has a number column shown in a form the reader does not know")
        out.append({"field": field, "name": name, "kind": kind, "format": fmt})
    if len({c["name"] for c in out}) != len(out) or len({c["field"] for c in out}) != len(out):
        raise QueryError("the table's metadata names two columns alike")
    return out


def export_text(col: dict, value) -> str:
    """A resource value in the retired export's form (module docstring)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise QueryError(f"the table's {col['field']} holds a value the reader cannot read: a changed table, not read")
    if col["kind"] == "calendar_date":
        m = FLOATING_DATE.fullmatch(value)
        if not m:
            raise QueryError(f"the table's {col['field']} holds a date of a form the reader does not know")
        return f"{m[2]}/{m[3]}/{m[1]}"
    if col["kind"] == "number":
        if not NUMBER_TEXT.fullmatch(value):
            raise QueryError(f"the table's {col['field']} holds a number of a form the reader does not know")
        if col["format"].get("precisionStyle") == "currency":
            places = int(col["format"].get("precision", 2))
            return str(Decimal(value).quantize(Decimal(1).scaleb(-places)))
        return value.rstrip("0").rstrip(".") if "." in value else value
    return value


def header_key(name: str) -> str:
    """A column's name as the readers key it (snake case: "NPDES_NO" and "NPDES No." both read npdes_no)."""
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def read_export(domain: str, dataset: str, counter: Requests, source_id: str, max_bytes: int, deadline: float,
                get=None, page_rows: int | None = None, max_rows: int | None = None,
                required: tuple[str, ...] = ()) -> dict:
    """{meta, count, header, rows} of a whole table in the retired export's form (module docstring). required: the
    columns the reader reads, as it keys them (header_key): a table that no longer has one is not read, so a column
    renamed in the metadata never drops out of the records unnoticed. When the metadata gives no rowsUpdatedAt, the
    table's rows are counted again after the last page, and a count that moved refuses the read."""
    base = domain.rstrip("/")
    meta_url, url = f"{base}/api/views/{dataset}.json", f"{base}/resource/{dataset}.json"
    meta = get_json(meta_url, None, counter, source_id, 5_000_000, get, deadline)
    cols = export_columns(meta)
    have = {header_key(c["name"]) for c in cols}
    missing = [f for f in required if f not in have]
    if missing:
        raise QueryError(f"the table no longer has the column{'s' if len(missing) > 1 else ''} "
                         f"{', '.join(missing[:5])} the reader reads: not read")
    read = read_all(url, None, ":id", counter, source_id, max_bytes, deadline, get, page_rows or EXPORT_PAGE_ROWS,
                    max_rows)
    after = get_json(meta_url, None, counter, source_id, 5_000_000, get, deadline)
    if rows_updated_at(after) != rows_updated_at(meta):
        raise QueryError("the table was reloaded during the read (rowsUpdatedAt moved): the read is not used")
    if rows_updated_at(meta) is None:
        again = count_of(get_json(url, {"$select": "count(*) AS n"}, counter, source_id, 100_000, get, deadline))
        if again != read["count"]:
            raise QueryError(f"the table's row count moved during the read ({read['count']} to {again}), and its "
                             "metadata gives no rowsUpdatedAt: the read is not used")
    by_field = {c["field"]: c for c in cols}
    rows = []
    for r in read["rows"]:
        if not isinstance(r, dict):
            raise QueryError("a page of the rows answer holds a row that is not an object")
        extra = sorted(k for k in r if k not in by_field and not k.startswith(":"))
        if extra:
            raise QueryError(f"a row has a field the table's metadata does not list ({', '.join(extra[:3])}): the "
                             "name map is not complete, not read")
        rows.append({c["name"]: export_text(c, r.get(c["field"])) for c in cols})
    return {"meta": after, "count": read["count"], "header": [c["name"] for c in cols], "rows": rows}


def export_csv(header: list[str], rows: list[dict]) -> str:
    """The rows as CSV text under the export's header (module docstring)."""
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=header)          # "\r\n" ends a line, so a value holding \r or \n is quoted
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()
