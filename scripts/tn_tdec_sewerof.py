"""data/reference/tn-tdec-sewerof.json: the operator's Sewer Overflow event report (TDEC's copy of record) for each
row of TDEC's Events Report (tn-tdec-events-report), read by pipeline/ingest/tn_sewerof.py and joined by the reader.

The refresh never runs this: TDEC's document search is a POST, which the pipeline's proxy fallback does not replay
(pipeline/http_fallback.py replays GETs only), and the host refuses GitHub's runner directly. It is run by hand, from a
machine whose fetcher TDEC's document API answers, and it can be stopped and started again at any point.

Usage (after `python -m ingest.generic tn-tdec-events-report` has written data/build/events):
    pipeline/.venv/bin/python -I scripts/tn_tdec_sewerof.py --fetcher PROGRAM [--tier isp] [--events FILE]
        [--state DIR] [--max-docs 1000] [--max-bytes 300000000] [--max-doc-bytes 1500000] [--since YYYY-MM]
        [--until YYYY-MM] [--dry-run]
    pipeline/.venv/bin/python -I scripts/tn_tdec_sewerof.py --from-dir DIR [--from-dir DIR] --index FILE
        (documents already downloaded, named <document id>.pdf or .zip, with the search rows that list them; no network)
    pipeline/.venv/bin/python -I scripts/tn_tdec_sewerof.py --table-only   (the table again from the state)

The fetcher: a program that reads one public address through the named proxy tier and cuts off any answer larger than
the cap without saving it, called as
    PROGRAM URL OUTFILE --only TIER --max-bytes N [--post BODYFILE] [--header 'Name: value' ...]
and printing one line, "<tier> <status> <content type> <n> bytes", or a line saying why it failed. It holds the proxy
key itself: this script never sees a key, a proxy address or a credential.

Steps
1. Search: TDEC's Document Viewer (classId SewerOF) by submission month, statewide (DocDate is a prefix: "202611"),
   asking each document's title, size (ContentSize) and type (MimeType); an answer of SPLIT_AT rows or more is asked
   again by ten-day prefix, then by day. A month is asked again until 45 days after it ends (late filings), then kept.
2. Choose: a document whose permit has a row not yet matched that began within LOOKBACK_DAYS before the document's
   date. Never requested (skip_reason, the reason kept): a ZIP by its title or type (the report and its photographs,
   often tens of MB), a type other than a PDF, no type and no .pdf title, a listed size over --max-doc-bytes. Newest
   first.
3. Read: GET /docview_api/publicDoc/download/{Id}, at most the smaller of --max-doc-bytes and what is left of the run's
   budget; a larger answer is cut off unsaved and the document kept as not read. An answer whose type says ZIP or
   whose first bytes are a ZIP's (PK) is discarded unopened. The parsed events are kept in the state (not the PDF). A
   plain 403 (the host refuses some proxy exits) is tried again on another exit after a pause, at most twice; after
   MAX_FAILURES documents in a row fail, the run stops. A ZIP is opened only among files already on disk
   (--from-dir), for its one form PDF.
4. Match and write: every parsed event against every row of the permit the form gives (tn_sewerof.match_events, one
   each way; a form whose permit differs from TDEC's index is matched under the form's own permit, the index's kept
   as permit_in_index), and the table: {key: [lat, lon, water index, start time, end, reached, document id, k, n,
   (point as written and why it was refused, only when it was)]} with the points as the forms give them (decision
   57; --table-only builds the table again from the state, so a table written with three decimals before 2026-12-07
   takes the forms' precision without a new download), plus counts.
   Rows matched by an earlier run stay as long as their event is in the state.

Bytes: each document is about 260 KB (2026 forms; 2021 to 2024 forms about 60 KB); a run's bytes are the answers'
bodies plus OVERHEAD per request, counted in the state (bytes.total) and printed at the end. The caps are per answer
(--max-doc-bytes; searches SEARCH_CAP), per run (--max-bytes: hard, searches and retries included; checked before
every request, see Fetcher) and per run in documents (--max-docs).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

from ingest import tn_sewerof as T  # noqa: E402

EVENTS = ROOT / "data" / "build" / "events" / "tn-tdec-events-report.json"
STATE = ROOT / "data" / "build" / "tn-sewerof"
SPLIT_AT = 200
# a month search the host refuses (TDEC answers some exits with a 403) is left for the next run; this many refused
# in one run means the tier itself is refused, so the run stops
MAX_REFUSED_MONTHS = 12
LOOKBACK_DAYS = 90
RECHECK_DAYS = 45
OVERHEAD = 1_500
MAX_FAILURES = 10
MIN_ANSWER = 1_000          # a request is not made when the budget leaves room for less than this
SEARCH_CAP = 5_000_000      # a month's list is about 20 to 60 KB
# The search's fields: TDEC's index answers a title, a size and a type for each document (asked 2026-12-06), so a
# ZIP or an oversized document is never requested
SEARCH_FIELDS = ["SiteID", "PermitType", "PermitNumber", "DocDate", "DocumentTitle", "ContentSize", "MimeType"]
PDF_TYPES = {"application/pdf"}
PAUSE_S = 2.0
RETRY_PAUSE_S = 8.0
LINE = re.compile(r"^(\w+) (\d{3}) (.*?) (\d+) bytes$")
EVENT_KEYS = ("k", "n", "street", "type_as_written", "began_date", "began_time", "ended_date", "ended_time",
              "volume_gal", "location_as_written", "lat", "lon", "point_problem", "reached_water", "water_as_given",
              "segment_id")


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data)
    os.replace(tmp, path)


class State:
    """data/build/tn-sewerof/state.json: searches asked, documents read or not (with the parsed events), bytes."""

    def __init__(self, folder: Path):
        self.path = folder / "state.json"
        self.doc = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.doc.setdefault("searches", {})
        self.doc.setdefault("listed", {})       # document id -> its search row
        self.doc.setdefault("docs", {})         # document id -> {"status", "why", "bytes", "events", ...}
        self.doc.setdefault("bytes", {"total": 0, "requests": 0})

    def save(self) -> None:
        atomic_write(self.path, json.dumps(self.doc, separators=(",", ":"), sort_keys=True))

    def count(self, n: int) -> None:
        self.doc["bytes"]["total"] += n
        self.doc["bytes"]["requests"] += 1


class BudgetSpent(Exception):
    """The run's byte budget (--max-bytes) leaves too little for one more request."""


class Fetcher:
    """The fetcher program, one call per request, with the caps; counts every request's bytes in the state and in the
    run. The run's budget is hard: before every request (a search, a split search, a retry, a document) the bytes
    left are checked, and an answer's cap is the smaller of the per-answer cap and what is left, so that even an
    answer cut off at its cap (cap + 1 bytes read, plus OVERHEAD) cannot take the run past --max-bytes."""

    def __init__(self, program: str, tier: str, state: State, max_doc_bytes: int, max_bytes: int):
        self.program, self.tier, self.state, self.cap = program, tier, state, max_doc_bytes
        self.max_bytes = max_bytes
        self.run_bytes = 0

    def left(self) -> int:
        return self.max_bytes - self.run_bytes

    def answer_cap(self, cap: int) -> int:
        """The cap for the next answer, or BudgetSpent when the budget cannot hold one more request."""
        room = self.left() - OVERHEAD - 1
        if room < MIN_ANSWER:
            raise BudgetSpent(f"{self.left()} bytes left of the run's {self.max_bytes}")
        return min(cap, room)

    def _once(self, url: str, out: Path, post: dict | None, cap: int) -> dict:
        cap = self.answer_cap(cap)
        args = [sys.executable, "-I", self.program, url, str(out), "--only", self.tier, "--max-bytes", str(cap)]
        tmp = None
        if post is not None:
            tmp = tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", dir=str(out.parent))
            tmp.write(json.dumps(post))
            tmp.close()
            args += ["--post", tmp.name, "--header", "Content-Type: application/json",
                     "--header", "Accept: application/json, text/plain, */*"]
        else:
            args += ["--header", "Accept: application/pdf"]
        time.sleep(PAUSE_S)
        try:
            p = subprocess.run(args, capture_output=True, text=True, timeout=300)
            line = (p.stdout.strip().splitlines() or [""])[-1]
        except subprocess.TimeoutExpired:
            line = "failed: no answer within 300 s"
        finally:
            if tmp:
                os.unlink(tmp.name)
        m = LINE.match(line)
        if m:
            got = {"status": int(m.group(2)), "ctype": m.group(3), "bytes": int(m.group(4)), "why": None, "cap": cap}
            counted = got["bytes"] + OVERHEAD
        else:
            cut = "cut off" in line or "larger than" in line
            got = {"status": None, "ctype": "", "bytes": 0, "cap": cap,
                   "why": "the answer was larger than the cap (cut off, not saved)" if cut else "no answer"}
            counted = (cap + 1 + OVERHEAD) if cut else OVERHEAD
        self.state.count(counted)
        self.run_bytes += counted
        return got

    def get(self, url: str, out: Path, post: dict | None = None, cap: int | None = None) -> dict:
        cap = cap or self.cap
        for attempt in range(3):
            got = self._once(url, out, post, cap)
            if got["status"] != 403 or got["bytes"] > 400:
                return got
            if attempt < 2:
                time.sleep(RETRY_PAUSE_S)
        return got


def months(first: date, last: date) -> list[str]:
    out, y, m = [], first.year, first.month
    while (y, m) <= (last.year, last.month):
        out.append(f"{y:04d}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def month_end(prefix: str) -> date:
    y, m = int(prefix[:4]), int(prefix[4:6])
    return (date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)) - timedelta(days=1)


def search_rows(body: bytes) -> list[dict]:
    doc = json.loads(body)
    if isinstance(doc, str):                # the API sometimes answers a JSON string holding the list
        doc = json.loads(doc)
    if not isinstance(doc, list):
        raise ValueError("the search answered no list")
    return [r for r in doc if isinstance(r, dict) and r.get("Id")]


def search(fetch: Fetcher, state: State, prefix: str, work: Path, today: date) -> int | None:
    """Ask one prefix (splitting a full answer); the number of documents listed, or None when it failed."""
    seen = state.doc["searches"].get(prefix)
    if seen and seen.get("complete"):
        return seen.get("n")
    body = {"classId": "SewerOF", "criteria": {"versionStatus": 1, "DocDate": prefix}, "results": SEARCH_FIELDS}
    out = work / "search.json"
    got = fetch.get(T.SEARCH_URL, out, post=body, cap=SEARCH_CAP)
    if got["status"] != 200:
        return None
    try:
        rows = search_rows(out.read_bytes())
    except ValueError:
        return None
    if len(rows) >= SPLIT_AT and len(prefix) < 8:
        subs = [prefix + str(d) for d in range(4)] if len(prefix) == 6 else [prefix + str(d) for d in range(10)]
        n = 0
        for s in subs:
            got_n = search(fetch, state, s, work, today)
            if got_n is None:
                return None
            n += got_n
        return n
    for r in rows:
        state.doc["listed"][str(r["Id"]).strip("{}").upper()] = {
            k: r.get(k) for k in ("PermitNumber", "DocDate", "DocumentTitle", "ContentSize", "MimeType", "Id")}
    end = month_end(prefix[:6]) if len(prefix) >= 6 else today
    state.doc["searches"][prefix] = {"at": now_iso(), "n": len(rows),
                                     "complete": today > end + timedelta(days=RECHECK_DAYS)}
    state.save()
    return len(rows)


def load_records(path: Path) -> list[dict]:
    doc = json.loads(path.read_text())
    recs = doc.get("records") if isinstance(doc, dict) else doc
    # TDEC's repeats (id~2 ..., duplicate_of the first) are rows of the table too: two manholes on one street and
    # day are two events on the form
    return [r for r in recs or [] if r.get("source_record_id")]


def all_events(state: State) -> list[dict]:
    out = []
    for gid, d in state.doc["docs"].items():
        if d.get("status") != "parsed":
            continue
        for e in d.get("events") or []:        # a staff note kept by an earlier reader is cut, a refused point read again
            out.append({**T.with_point_read_again(T.without_staff_notes(e)), "permit": d.get("permit"), "doc_id": gid, "submitted": d.get("submitted"),
                        "doc_date": d.get("doc_date"), "submission_version": d.get("submission_version")})
    return out


def keep_doc(state: State, gid: str, listed: dict, content: bytes | None, why: str | None, nbytes: int,
             allow_zip: bool = False) -> None:
    """Keep what a document gave: its parsed events, or why it was not read. A ZIP is opened only for a file already
    on disk (--from-dir, allow_zip); a ZIP answer of the API is discarded unread. The events are matched under the
    permit the form itself gives (the copy of record); where TDEC's index names another permit, that one is kept as
    permit_in_index and never used to match."""
    ent = {"doc_date": listed.get("DocDate"), "permit": str(listed.get("PermitNumber") or "").upper(),
           "title": listed.get("DocumentTitle"), "bytes": nbytes, "at": now_iso()}
    if content is None:
        ent.update(status="not read", why=why)
    elif content[:2] == b"PK" and not allow_zip:
        ent.update(status="not read", why="a ZIP (not opened)")
    else:
        doc = T.parse_document(content, allow_zip=allow_zip)
        if doc.get("read") is not True:
            ent.update(status="not read", why=doc.get("read"))
        else:
            permit = str(doc.get("permit") or "").upper()
            if permit and ent["permit"] and permit != ent["permit"]:
                ent["permit_in_index"] = ent["permit"]
            ent["permit"] = permit or ent["permit"]
            ent.update(status="parsed", form_version=doc.get("form_version"), submitted=doc.get("submitted"),
                       submission_version=doc.get("submission_version"), from_zip=doc.get("from_zip"),
                       events=[{k: e.get(k) for k in EVENT_KEYS} for e in doc["events"]])
    state.doc["docs"][gid] = ent


def skip_reason(row: dict, max_doc_bytes: int) -> str | None:
    """Why a listed document is not requested: a ZIP by its title or type, a type that is not a PDF (or no type and
    no .pdf title), or a size over the per-answer cap; None to request it."""
    title = str(row.get("DocumentTitle") or "").strip().lower()
    mime = str(row.get("MimeType") or "").strip().lower()
    if title.endswith(".zip") or "zip" in mime:
        return "a ZIP by its title or type (not read)"
    if mime and mime not in PDF_TYPES:
        return f"type {mime} (not read)"
    if not mime and not title.endswith(".pdf"):
        return "no type given and no .pdf title (not read)"
    size = str(row.get("ContentSize") or "").strip()
    if size.isdigit() and int(size) > max_doc_bytes:
        return f"larger than {max_doc_bytes} bytes by its listed size (not read)"
    return None


def write_table(state: State, records: list[dict], out: Path) -> dict:
    events = all_events(state)
    m = T.match_events(records, events)
    waters: list[str] = []
    rows = {}
    for rec, ev, _basis in sorted(m["pairs"], key=lambda p: p[0]["source_record_id"]):
        rows[T.record_key(rec["source_record_id"])] = T.table_entry(ev, waters)
    docs = state.doc["docs"]
    not_read = Counter(d.get("why") or "not read" for d in docs.values() if d.get("status") != "parsed")
    newest = max((d.get("doc_date") or "" for d in docs.values()), default="")
    by_key = {T.record_key(rec["source_record_id"]): rec for rec, _, _ in m["pairs"]}
    other_county = sum(1 for k, r in rows.items() if r[0] is not None and (by_key[k].get("raw") or {}).get("county")
                       and T.tn_county(r[0], r[1]) != by_key[k]["raw"]["county"])
    counts = {"documents_read": sum(1 for d in docs.values() if d.get("status") == "parsed"),
              "documents_not_read": dict(sorted(not_read.items())), "events": len(events),
              "rows_matched": len(rows), "events_unmatched": len(m["events_unmatched"]),
              "ambiguous": len(m["ambiguous"]), "resubmissions_replaced": len(m["replaced"]),
              "points": sum(1 for r in rows.values() if r[0] is not None),
              "points_refused": sum(1 for r in rows.values() if len(r) > 9),
              "points_outside_the_rows_county": other_county,
              "rows_of_the_table_read": len(records)}
    doc = {"format": T.TABLE_FORMAT,
           "about": ("The operator's Sewer Overflow event report (TDEC's copy of record, Document Viewer classId "
                     "SewerOF) for rows of TDEC's Events Report, tied by permit, start day, street, type and volume. "
                     "Built by scripts/tn_tdec_sewerof.py; read by pipeline/ingest/tn_sewerof.py."),
           "source": T.VIEWER_URL,
           "fields": ["lat", "lon", "water (index into waters: the Name of Receiving Water as written)",
                      "start (HH:MM, the form's approximate time on the row's start day)",
                      "end (HH:MM on the start day, or YYYY-MM-DDTHH:MM)", "reached (1 yes, 0 no, null not asked)",
                      "document id", "k", "n",
                      "only where the Location gave no point used: {as_written, why}"],
           "key": "the first 12 hex digits of the SHA-1 of the row's source_record_id",
           "built_at": now_iso(), "newest_document_date": newest, "counts": counts,
           "waters": waters, "rows": rows}
    atomic_write(out, json.dumps(doc, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n")
    return {**counts, "unmatched_events": [(e.get("doc_id"), e.get("k")) for e in m["events_unmatched"]][:50],
            "ambiguous_detail": m["ambiguous"][:50]}


def doc_date(value) -> date | None:
    """A document's DocDate: YYYYMMDD as the viewer writes it, or MMDDYYYY, which a few 2022 forms carry
    (12022022 is 2 December 2022); None for anything else."""
    dd = str(value or "")
    if not re.fullmatch(r"\d{8}", dd):
        return None
    for y, m, d in ((dd[:4], dd[4:6], dd[6:]), (dd[4:], dd[:2], dd[2:4])):
        if 2000 <= int(y) <= 2100:
            try:
                return date(int(y), int(m), int(d))
            except ValueError:
                pass
    return None


def choose(state: State, records: list[dict], matched_keys: set[str]) -> list[tuple[str, dict]]:
    """Documents worth reading: a permit with an unmatched row that began within LOOKBACK_DAYS before the
    document's date; newest first."""
    open_days: dict[str, list[str]] = {}
    for r in records:
        if T.record_key(r["source_record_id"]) in matched_keys:
            continue
        d = T.record_day(r)
        if d:
            open_days.setdefault(T.record_permit(r), []).append(d)
    out = []
    for gid, row in state.doc["listed"].items():
        if gid in state.doc["docs"]:
            continue
        permit = str(row.get("PermitNumber") or "").upper()
        doc_day = doc_date(row.get("DocDate"))
        if doc_day is None or permit not in open_days:
            continue
        lo = (doc_day - timedelta(days=LOOKBACK_DAYS)).isoformat()
        if any(lo <= d <= doc_day.isoformat() for d in open_days[permit]):
            out.append((gid, row))
    out.sort(key=lambda x: (str(x[1].get("DocDate") or ""), x[0]), reverse=True)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--fetcher")
    ap.add_argument("--tier", default="isp")
    ap.add_argument("--events", default=str(EVENTS))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--out", default=str(T.TABLE))
    ap.add_argument("--max-docs", type=int, default=1000)
    ap.add_argument("--max-bytes", type=int, default=300_000_000)
    ap.add_argument("--max-doc-bytes", type=int, default=T.MAX_BYTES)
    ap.add_argument("--since", help="YYYY-MM: rows that began in or after this month")
    ap.add_argument("--until", help="YYYY-MM: rows that began in or before this month")
    ap.add_argument("--from-dir", action="append", default=[])
    ap.add_argument("--index", help="JSON {document id: search row} for --from-dir")
    ap.add_argument("--table-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="search and choose, read no document")
    a = ap.parse_args(argv)
    state = State(Path(a.state))
    all_records = load_records(Path(a.events))
    records = all_records
    if a.since:
        records = [r for r in records if (T.record_day(r) or "") >= a.since]
    if a.until:
        records = [r for r in records if (T.record_day(r) or "")[:7] <= a.until]
    out = Path(a.out)
    if a.from_dir:
        index = {k.strip("{}").upper(): v for k, v in json.loads(Path(a.index).read_text()).items()} if a.index else {}
        for folder in a.from_dir:
            for f in sorted(Path(folder).iterdir()):
                gid = f.stem.upper()
                if f.suffix.lower() not in (".pdf", ".zip") or gid not in index:
                    continue
                state.doc["listed"][gid] = index[gid]
                keep_doc(state, gid, index[gid], f.read_bytes(), None, f.stat().st_size, allow_zip=True)
        state.save()
        print(json.dumps(write_table(state, all_records, out), indent=1))
        return 0
    if a.table_only:
        print(json.dumps(write_table(state, all_records, out), indent=1))
        return 0
    if not a.fetcher:
        ap.error("--fetcher is required to read TDEC's document API")
    work = Path(a.state)
    work.mkdir(parents=True, exist_ok=True)
    fetch = Fetcher(a.fetcher, a.tier, state, a.max_doc_bytes, a.max_bytes)
    today = datetime.now(UTC).date()
    days = sorted(d for d in (T.record_day(r) for r in records) if d)
    if not days:
        print("no rows to match")
        return 0
    first = date.fromisoformat(days[0])
    read = failures = 0
    stopped = None
    refused: list[str] = []
    try:
        for prefix in reversed(months(first, today)):
            if search(fetch, state, prefix, work, today) is None:
                refused.append(prefix)
                print(f"search {prefix}: no answer; left for the next run")
                state.save()
                if len(refused) >= MAX_REFUSED_MONTHS:
                    print(f"{len(refused)} month searches refused; stopping (the tier may refuse the host)")
                    print(json.dumps({"months_refused": refused, "stopped": "month searches refused"}, indent=1))
                    return 2
        table = T.load_table.__wrapped__() if out == T.TABLE else (json.loads(out.read_text()) if out.exists() else {})
        matched = set((table or {}).get("rows") or {})
        todo = choose(state, records, matched)
        print(f"{len(todo)} documents to read for {len(records)} rows ({len(matched)} matched already)")
        if a.dry_run:
            return 0
        for gid, row in todo:
            if read >= a.max_docs:
                break
            why = skip_reason(row, a.max_doc_bytes)
            if why:
                keep_doc(state, gid, row, None, why, 0)
                state.save()
                continue
            tmp = work / "doc.bin"
            tmp.unlink(missing_ok=True)
            got = fetch.get(T.DOWNLOAD_URL.format(id=row.get("Id") or "{" + gid + "}"), tmp)
            read += 1
            if got["status"] == 200 and tmp.exists():
                body = tmp.read_bytes()
                if "zip" in (got["ctype"] or "").lower() or body[:2] == b"PK":
                    keep_doc(state, gid, row, None, "a ZIP by the answer's type or first bytes (discarded)",
                             got["bytes"])
                else:
                    keep_doc(state, gid, row, body, None, got["bytes"])
                failures = 0
            else:
                failures += 1
                why = got["why"] or f"HTTP {got['status']}"
                if got["why"] and "cap" in got["why"]:
                    keep_doc(state, gid, row, None, f"larger than {got['cap']} bytes (not read)", 0)
                elif failures >= MAX_FAILURES:
                    print(f"{failures} documents in a row failed ({why}); stopping")
                    state.save()
                    break
            state.save()
            tmp.unlink(missing_ok=True)
    except BudgetSpent as e:
        stopped = f"the run's byte budget is spent ({e})"
        print(stopped)
        state.save()
    summary = write_table(state, all_records, out)
    summary.update(months_refused=refused, documents_read_this_run=read, run_bytes=fetch.run_bytes, total_bytes=state.doc["bytes"]["total"],
                   stopped=stopped)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
