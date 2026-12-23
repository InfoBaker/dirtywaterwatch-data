"""Connecticut's milk producer licenses (Department of Agriculture, through the state's eLicense credential file on CT
Open Data) -> data/build/operations/ct-doag-milk-producers.json.

Source (registry ct-doag-milk-producers; public, no sign-in, no token)
  RESOURCE, the Socrata data set ngch-56tr "State Licenses and Credentials" on data.ct.gov ("Licenses and Credentials
  recorded in Connecticut's eLicensing system. Updated daily.", attribution Department of Administrative Services &
  Department of Consumer Protection; read 2026-12-23). Its column list gives each column's name and type and no
  description. The rows of the credential "MILK PRODUCER" (credential type MPD) are the Department of Agriculture's
  milk producer licenses: the eLicense roster page lists "Milk Producers" under "Agriculture" ("Provides a list of Milk
  Producers registered in the State of Connecticut") and points to this data set for "credentials and contact data".
  235 licenses on 2026-12-23: ACTIVE 76, INACTIVE 159.

A run: a SoQL count of WHERE, then its rows in one answer (SELECT only, $limit one above the count, ordered by the
license number): 2 requests, about 0.07 MB. Every row must hold only the columns asked for, and the rows must equal the
count. The data set refreshes daily and gives each row its own refresh date, so there is no change probe; the list is
read whole each run.

Record (operations/schema.py), one per license
  source_key  credentialnumber as written (KEY: one to seven digits; 100 to 3xx on 2026-12-23). It is the license's own
              number, the one the department's credential code carries (fullcredentialcode "MPD.000100"); the data
              set's row id, credentialid, is the eLicense system's own and is not read. 235 numbers in 235 rows on
              2026-12-23. Rows of one number that differ are not published (counted, named in the log by number).
  name        businessname as written: the name on the license. The dba column is not read: the data set does not
              describe it, and on 2026-12-23 two of its five values were the business name with "LLC" added, not a
              trading name. The licensee person's name (name) is never asked for.
  place       none. The address, city and ZIP code are the license's address of record: the data set describes no
              column, names its geographic unit "Street address", and the roster page calls these fields contact
              data; nothing says they are the farm's location. They are never asked for. No point, no county.
  permits     one entry, the license: number credentialnumber, kind_as_written the credential as the data set names it
              ("MILK PRODUCER", every row; another word fails the read), status_as_written status, dates_as_written
              {"Issue date", "Effective date", "Expiration date"} where the row gives them (issuedate, effectivedate,
              expirationdate: SoQL calendar dates, "YYYY-MM-DDT00:00:00.000", written YYYY-MM-DD; any other form fails
              the read). The dates are said once, on the license's line.
  status      status as written, by the fixed table STATUS (2026-12-23: ACTIVE 76, INACTIVE 159):
                ACTIVE    in force
                INACTIVE  not in force
              Any other word fails the read.
  link_ids    ct_credential_code, fullcredentialcode as written where it has the department's form (MPD and digits).
  source_updated  the newest recordrefreshedon among the rows read (YYYY-MM-DD): the list's date as the reader reads
              it (2026-12-22 on 2026-12-23; each row carries its own refresh date, 2010-04-21 to 2026-12-22).
  norm        family not_stated (the license names no animal); status by STATUS; class none.

Two of the active licenses are farms that EPA's permit file also lists (by name and town on 2026-12-23). The license
carries no federal permit number, so the export keeps both: the department's license and EPA's discharge permit are
records of different things.

Contact text: every text cell the record uses that reads as a telephone number or an e-mail address is left blank and
counted (operations.base.blank_contact_groups).

Columns never asked for: name (the licensee person), address, city, state, zip (the address of record), dba, type,
statusreason, active, credentialid, credentialtype, credentialsubcategory.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlencode

from operations.base import (CONTACT_NOTE, ReadError, ReadResult, UnknownWord, blank_contact_groups, bounded_int,
                             fetch)
from operations.schema import as_written, operation

SOURCE_ID = "ct-doag-milk-producers"
STATE = "CT"
VERSION = 1
RESOURCE = "https://data.ct.gov/resource/ngch-56tr.json"
WHERE = "credential='MILK PRODUCER'"
CREDENTIAL = "MILK PRODUCER"
SELECT = ("credentialnumber", "fullcredentialcode", "credential", "businessname", "status", "issuedate",
          "effectivedate", "expirationdate", "recordrefreshedon")
KEY = re.compile(r"\d{1,7}")
CODE = re.compile(r"MPD\.\d{1,9}")
STATUS = {"ACTIVE": "in_force", "INACTIVE": "not_in_force"}
DATES = (("issuedate", "Issue date"), ("effectivedate", "Effective date"), ("expirationdate", "Expiration date"))
CALENDAR = re.compile(r"(\d{4}-\d{2}-\d{2})T00:00:00\.000")
MAX_ROWS = 50_000
TEXT = ("businessname",)


def day(v) -> str | None:
    """A SoQL calendar date as YYYY-MM-DD; None for none. Any other form fails the read."""
    if v is None:
        return None
    m = CALENDAR.fullmatch(v) if isinstance(v, str) else None
    if not m:
        raise ReadError("columns", "a date is not a calendar date in the form the reader knows")
    return m.group(1)


def soql(ctx, params: dict) -> list:
    """One SoQL query's answer: a JSON array of objects (an error object fails the read as refused)."""
    body = fetch(ctx, f"{RESOURCE}?" + urlencode(params))
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the source did not answer JSON") from e
    if isinstance(d, dict):
        raise ReadError("refused", "the source answered an error")
    if not isinstance(d, list) or not all(isinstance(a, dict) for a in d):
        raise ReadError("not_json", "the source's answer is not a list of rows")
    return d


def count(ctx) -> int:
    d = soql(ctx, {"$select": "count(*)", "$where": WHERE})
    v = d[0].get("count") if len(d) == 1 else None
    if not (isinstance(v, str) and re.fullmatch(r"\d{1,7}", v)):
        raise ReadError("count_mismatch", "the data set's count is not a number")
    return bounded_int(int(v), 0, MAX_ROWS, "count")


def check_rows(rows: list[dict]) -> None:
    """Every row holds only the columns asked for (SoQL leaves a null cell out of the row), each a text value; the key,
    the credential and the status are given; every date has the form the reader knows."""
    for a in rows:
        if not set(a) <= set(SELECT):
            raise ReadError("columns", "a row holds a column the reader did not ask for")
        if not all(isinstance(v, str) for v in a.values()):
            raise ReadError("columns", "a column the reader uses holds a value of another type")
        if not all(a.get(c) for c in ("credentialnumber", "credential", "status")):
            raise ReadError("columns", "a row lacks its license number, credential or status")
        for c, _label in DATES:
            day(a.get(c))
        day(a.get("recordrefreshedon"))


def record(key: str, a: dict, read_at: str, source_updated: str | None) -> dict:
    status = as_written(a["status"])
    dates = {label: d for c, label in DATES if (d := day(a.get(c)))}
    licence = {"number": key, "kind_as_written": as_written(a["credential"]), "status_as_written": status,
               "dates_as_written": dates}
    code = as_written(a.get("fullcredentialcode"))
    return operation(
        SOURCE_ID, key, STATE,
        name_as_written=a.get("businessname"), point_basis="none",
        permits=[{k: v for k, v in licence.items() if v not in (None, {})}], status_as_written=status,
        link_ids={"ct_credential_code": code} if code and CODE.fullmatch(code) else {},
        source_updated=source_updated, read_at=read_at,
        norm={"family": "not_stated", "status": STATUS[status], "class_as_listed": None})


def build(rows: list[dict], read_at: str) -> tuple[list[dict], dict, dict, list, str | None]:
    """(records, dropped by reason, notes, withheld numbers, the list's date); independent of row order."""
    check_rows(rows)
    for a in rows:              # every row's words first: a row set aside below included
        if as_written(a["credential"]) != CREDENTIAL:
            raise UnknownWord("credential (credential)")
        if as_written(a["status"]) not in STATUS:
            raise UnknownWord("status (status)")
    refreshed = [d for a in rows if (d := day(a.get("recordrefreshedon")))]
    updated = max(refreshed) if refreshed else None
    groups, dropped = {}, {}
    for a in rows:
        k = as_written(a["credentialnumber"])
        if not (k and KEY.fullmatch(k)):
            dropped["key outside its pattern"] = dropped.get("key outside its pattern", 0) + 1
            continue
        groups.setdefault(k, []).append(a)
    # rows of one number are compared without the refresh date (a row refreshed again is the same license)
    def same(a):
        return tuple(as_written(a.get(c)) for c in SELECT if c != "recordrefreshedon")
    withheld = sorted((k for k, rs in groups.items() if len({same(a) for a in rs}) > 1), key=lambda k: (len(k), k))
    kept, blanked = blank_contact_groups({k: rs for k, rs in groups.items() if k not in withheld}, TEXT)
    out = [record(k, rs[0], read_at, updated) for k, rs in sorted(kept.items(), key=lambda x: (len(x[0]), x[0]))]
    if withheld:
        dropped["rows of one license number that disagree"] = sum(len(groups[k]) for k in withheld)
    notes = {CONTACT_NOTE: blanked,
             "rows folded into another row's operation": sum(len(rs) - 1 for rs in kept.values()),
             "operations without a point": len(out),
             "licenses with no expiration date": sum(1 for r in out
                                                     if "Expiration date" not in r["permits"][0].get("dates_as_written", {}))}
    return out, dropped, {k: n for k, n in notes.items() if n}, withheld, updated


def probe(ctx) -> dict:
    return {}


def read(ctx, probed: dict) -> ReadResult:
    n = count(ctx)
    if not n:
        raise ReadError("empty", "the data set holds no milk producer license")
    rows = soql(ctx, {"$select": ",".join(SELECT), "$where": WHERE, "$order": "credentialnumber", "$limit": n + 1})
    if len(rows) != n:
        raise ReadError("count_mismatch", f"{len(rows)} rows read where the data set states {n}")
    records, dropped, notes, withheld, updated = build(rows, ctx.read_at)
    return ReadResult(records=records, stated_count=n, rows_read=len(rows), source_updated=updated, dropped=dropped,
                      notes=notes, withheld=withheld)
