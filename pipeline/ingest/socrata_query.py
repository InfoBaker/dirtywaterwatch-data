"""One query of a Socrata open-data table (SODA 2.0, /resource/<id>.json, or the table's metadata, /api/views/<id>.json),
for the farm waste readers of Texas's and Connecticut's open-data portals (not a feed; no __main__).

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
"""
from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime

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


def read_all(url: str, where: str, order: str, counter: Requests, source_id: str, max_bytes: int, deadline: float,
             get=None, page_rows: int | None = None) -> dict:
    """{count, rows} of a whole query, paged (module docstring)."""
    size = page_rows or PAGE_ROWS
    count = count_of(get_json(url, {"$select": "count(*) AS n", "$where": where}, counter, source_id, 100_000, get,
                              deadline))
    rows: list = []
    while len(rows) < count:
        if time.monotonic() > deadline:
            raise QueryError(f"the run's time limit passed after {len(rows)} of {count} rows: the read is not used")
        page = get_json(url, {"$where": where, "$order": order, "$limit": str(size), "$offset": str(len(rows))},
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
