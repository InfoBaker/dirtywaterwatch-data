"""out/operation-records/<st>.json: the agencies' inspection and enforcement records of the listed feeding operations,
each tied to the one listing that carries the same number; and, on each listing of out/operations/<st>.json, its
records_count and records_by_kind.

Input: the record readers' last good reads in their own state (data/build/operation-records/<source_id>.json, beside
the lists' data/build/operations/: operations/base.py RECORD_READERS and RECORDS_STATE_DIR; operations/record_schema.py
records), read and never changed here, for the states named in data/rules.json operations.live_states.

The declaration. A record source's file (data/sources/<source_id>.yaml, role RECORD_ROLE) declares operation_tie:
  fields       the record's fields holding its number (dotted paths from the record's root), as a farm waste source
               declares them (export/operation_links.py)
  list_key     the key of every listing's link_ids that holds the same number, or source_key
  sources      when given, the list source ids list_key is read on (MDE's site numbers: the Maryland list's own key
               only); without it, every list
  number_name  the agency's own name for the number, as for a farm waste source
  never        values that never tie (master general permits)
  list_keys    further keys that hold the same number on the named lists only: [{list_key, sources, starts_with}]:
               sources the list source ids it is read on; starts_with, when given, the text a value begins with (Texas's
               TXG9 coverages: its WQ state permits never tie)
  not_tied     the keys of named lists whose values have EPA's permit form and that do not tie, each with its reason:
               [{list_key, sources, reason}]
  The declarations are read from the source files as committed (load_declarations), never through the removal
  requests, with the file's states (the states whose files carry the source's line). One outside this form stops the
  export, naming the source id (DECLARATION).

The form check. A list key whose values have the form of EPA's permit numbers (two letters and seven letters or digits,
operations/farm_permits.KEY), on any listing as read in a live state, must be declared or excluded with its reason; one
that is neither is named in the log by source id and key (FORM_WORDS, form_findings), and tests/test_operation_records.py
pins the list keys measured.

The rule (export/operation_links.py's, for these records). A record ties when its state is a live state and its number,
compared after trimming only, names exactly one listing of its own state's operations as read (every source of the
state, drawn or not, before any removal request: export/operations.py prepare `as_read`), by the declared keys. Two or
more listings, or none, tie nothing. An act the source enters under two numbers is a record under each (its
other_numbers names the others): each ties to its own listing, and an amount counts once per act in any total
(amount_total). A record is published only where it ties: the state's file holds its tied records alone.

Requested removals (export/removals.py). A request removes what it names, and a tie only where it removes a side
whole or changes what ties them. The tie is cut when:
  - the listing is removed (absent from the operations as published: a record request on its operation_id, or by
    its source text), or a request changed its state or the value that carried the number (its own key, or the
    link_ids key the declaration named: prepare's `changed` and the listings as read against the payloads);
  - the record is removed whole (a record request naming its record_id, a removed listing's identifier), or a request
    changes its tie's own values: record_id, operation_id, number, number_name, other_numbers (RemovalList.as_published
    over the record with its tie, which is how the export's last pass will leave it).
  A tie so cut writes nothing of the record: its place in the listing's records and in the state's file goes. Any
  other field or text request leaves the record tied: the export's last pass removes from it what the request names,
  as from every published record (its context is its own source and its listing, so a request scoped to either
  reaches its text). A request that removes the farm waste record of the same act takes the release link
  (release_event_id, or that event from release_event_ids) and leaves the record. Each listing's records_count and
  records_by_kind, and detail_version, are counted on the records as the last pass leaves them. A request never makes
  a tie: the tie is decided on the records and the lists as read.

Outputs.
  out/operation-records/<st>.json  {state, sources, count, records}, for every live state (count 0 and no records where
                   nothing ties): records each tied record (record_schema.py's fields but source_id, state,
                   discharge_finding_ids and same_act_event_ids, with operation_id, number_name and number, the value
                   that tied, after record_id), sorted by operation_id, then newest first (a record with no date last),
                   then record_id;
                   schedule_event_last (true), on the one record of each schedule event that the source's file
                   entered last: the records of a listing that share a source, a kind and a schedule_event_id are one
                   schedule event (EPA's file enters an event under a violation record per status code, C10 to C40, as
                   its status changes), and the last is the one whose record id ends in the highest number (EPA's
                   NPDES_VIOLATION_ID): a popup prints that record for the event; the file and the download keep
                   every record;
                   release_event_id, on a record whose act is in the export as a farm waste record: an action EPA's
                   file links to a discharge finding (the finding's record), or a record whose same_act_event_ids
                   names an event id the export wrote as a farm waste record (California's release reader's record of
                   the same enforcement id; MDE's inspection report reader's record of the same report, or of the
                   visit that report belongs to: that reader keeps one record per visit under its earliest report id
                   and lists the visit's other reports in raw.same_visit, so an inspection record whose report id is
                   listed there links to that record); its event id, or release_event_ids where the act is in two or
                   more such records;
                   sources one line per record source whose file names the state among its states: source_id,
                   agency, title, source_updated, source_times (each archive's or data set's own date), read_at (the
                   last good read), read_times (each archive's last read where the saved read keeps it), probed_at,
                   held {read_at} or null, failure {at, kind} or null.
  on each listing  records_count and records_by_kind ({kind: count}, kinds with none left out): its tied records, a
                   schedule event counted once (acts: one act per record, but one per schedule event).
  detail_version   (out/operations/index.json) also follows every tied record (operations.detail_version).
  The log: one line per record source under fixed words (PRINTED, with the records read by kind); a tie a request cut
  is counted under no printed word.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from export.operation_counts import CONTRACT_FAILURE
from export.operation_links import LIST_KEY, NUMBER_NAME, OWN_KEY, PATH, RECORD_ROLE, _value, record_values

FOLDER = "operation-records"
DECLARATION = "the source file's operation_tie is not in its form"
TIE_KEYS = {"fields", "list_key", "sources", "number_name", "never", "list_keys", "not_tied"}
PRINTED = ("tied", "listings gaining a record", "two or more listings", "no listing")
TIED, GAINING, MANY, NONE = PRINTED
CUT = "cut"                         # counted for the tests, never printed
FORM_WORDS = "lists whose numbers have the form of EPA's permit numbers, neither declared nor excluded"
EPA_FORM = re.compile(r"[A-Z]{2}[A-Z0-9]{7}")       # operations/farm_permits.KEY
PUBLIC_DROP = ("source_id", "state", "discharge_finding_ids", "same_act_event_ids")
LAST = "schedule_event_last"        # the export's mark on the record of a schedule event the source entered last
TRAILING_NUMBER = re.compile(r"(\d+)$")
# the record's own values that make its tie: a request that changes one cuts the tie (module docstring)
TIE_FIELDS = ("record_id", "operation_id", "number", "number_name", "other_numbers")
RELEASE_FIELDS = ("release_event_id", "release_event_ids")
ORDER = ("record_id", "operation_id", "number_name", "number", "other_numbers", "kind", "kind_as_written", "kind_code",
         "reason_as_written", "agency", "agency_as_written", "date", "date_kind", "date_as_written", "done_date",
         "done_date_as_written", "received_date", "received_date_as_written", "closed_date", "closed_date_as_written",
         "schedule_item_as_written", "schedule_item_code", "schedule_event_id", LAST, "amount_assessed", "amount_basis",
         "federal_amount_assessed", "state_local_amount_assessed", "penalty_amount_as_written",
         "penalty_type_as_written", "status_as_written", "outcome_as_written", "site_status_as_written",
         "case_number", "release_event_id", "release_event_ids", "title_as_written", "comment_as_written",
         "description_as_written", "recommended_actions_as_written", "compliance_assistance_as_written",
         "report_url_as_written", "record_url", "source_updated_at", "retrieved_at")
STATE_FILE = re.compile(r"operation-records/([a-z]{2})\.json")
FILE_KEYS = {"state", "sources", "count", "records"}
RECORD_ID = re.compile(r"[a-z]{2}-[a-z0-9-]+:[A-Za-z0-9][A-Za-z0-9._-]*")
OPERATION_ID = re.compile(r"[a-z]{2}-[a-z0-9-]+:[^\n\r]*\S")     # a listing's key may hold blanks ("21661 - 31041")
IDENTITY_KEYS = {"operation_id", "source_key", "record_id", "event_id", "operations", "records"}
FARM_SEV = "us-epa-icis-farm-sev"   # the discharge findings' records (ingest/us_epa_icis_farm_sev.py)


# ------------------------------------------------------------------ the declarations

def _sources(v) -> bool:
    return isinstance(v, list) and v and all(isinstance(s, str) and re.fullmatch(r"[a-z]{2}-[a-z0-9-]+", s) for s in v)


def declaration(reg: dict | None, sid: str) -> dict | None:
    """The record source file's operation_tie, checked (module docstring); None when the file gives none. One outside
    its form stops the export: the message names the source id, never a value."""
    tie = (reg or {}).get("operation_tie")
    if tie is None:
        return None
    bad = ValueError(f"{sid}: {DECLARATION}")
    if not isinstance(tie, dict) or set(tie) - TIE_KEYS or {"fields", "list_key", "number_name", "never"} - set(tie):
        raise bad
    fields, key, name, never = tie["fields"], tie["list_key"], tie["number_name"], tie["never"]
    if not (isinstance(fields, list) and fields and all(isinstance(f, str) and PATH.fullmatch(f) for f in fields)
            and len(set(fields)) == len(fields)):
        raise bad
    if not (isinstance(key, str) and LIST_KEY.fullmatch(key)) or not (isinstance(name, str)
                                                                     and NUMBER_NAME.fullmatch(name)):
        raise bad
    if not (isinstance(never, list) and all(isinstance(v, str) and v.strip() == v and v for v in never)):
        raise bad
    srcs = tie.get("sources")
    if srcs is not None and not _sources(srcs):
        raise bad
    keys = [(key, frozenset(srcs) if srcs is not None else None, None)]
    for e in tie.get("list_keys", []) if isinstance(tie.get("list_keys", []), list) else [None]:
        if not (isinstance(e, dict) and {"list_key", "sources"} <= set(e) <= {"list_key", "sources", "starts_with"}
                and isinstance(e["list_key"], str) and LIST_KEY.fullmatch(e["list_key"]) and _sources(e["sources"])
                and (e.get("starts_with") is None or (isinstance(e["starts_with"], str)
                                                      and EPA_FORM.match(e["starts_with"] + "0" * 9)))):
            raise bad
        keys.append((e["list_key"], frozenset(e["sources"]), e.get("starts_with")))
    not_tied = {}
    for e in tie.get("not_tied", []) if isinstance(tie.get("not_tied", []), list) else [None]:
        if not (isinstance(e, dict) and set(e) == {"list_key", "sources", "reason"} and isinstance(e["list_key"], str)
                and LIST_KEY.fullmatch(e["list_key"]) and _sources(e["sources"]) and isinstance(e["reason"], str)
                and e["reason"].strip() == e["reason"] and len(e["reason"]) >= 12 and e["reason"].endswith(".")):
            raise bad
        for s in e["sources"]:
            not_tied[(s, e["list_key"])] = e["reason"]
    return {"fields": list(fields), "list_key": key, "number_name": name, "never": set(never), "never_where": {},
            "keys": keys, "not_tied": not_tied}


def load_declarations(sources_dir: Path) -> dict[str, dict]:
    """{source_id: declaration} of the record sources' files as committed (role RECORD_ROLE), read without the removal
    requests. A file that cannot be read declares nothing (the registry's own loader reports it)."""
    import yaml
    out = {}
    for p in sorted(Path(sources_dir).glob("*.yaml")) if Path(sources_dir).is_dir() else []:
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("role") == RECORD_ROLE and "operation_tie" in d:
            sid = str(d.get("id") or p.stem)
            tie, states = declaration(d, sid), d.get("states")
            if tie is not None:
                out[sid] = {**tie, "states": frozenset(s for s in states if isinstance(s, str))
                            if isinstance(states, list) else None}
    return out


def covers(tie: dict, st: str) -> bool:
    """True when the record source's file names the state among its states (a file that names none covers every
    state)."""
    states = tie.get("states")
    return states is None or st in states


def declared(tie: dict, sid: str, key: str) -> bool:
    return any(k == key and (srcs is None or sid in srcs) for k, srcs, _s in tie["keys"])


def form_findings(as_read: dict | None, ties: dict) -> list[tuple[str, str]]:
    """The (list source id, key) pairs whose values on the listings as read have EPA's permit form and that no record
    source declares or excludes (module docstring, The form check)."""
    if not ties:
        return []
    seen = set()
    for rows in (as_read or {}).values():
        for oid, own, links in rows:
            if not isinstance(oid, str) or ":" not in oid:
                continue
            sid = oid.split(":", 1)[0]
            for key, vals in [(OWN_KEY, own), *((links or {}).items() if isinstance(links, dict) else [])]:
                for v in vals if isinstance(vals, list) else [vals]:
                    v = _value(v)
                    if v is not None and EPA_FORM.fullmatch(v):
                        seen.add((sid, key))
    return sorted(p for p in seen if not any(declared(t, *p) or p in t["not_tied"] for t in ties.values()))


# ------------------------------------------------------------------ the records as read

def load_records(state_dir: Path, sources) -> dict[str, tuple[list | None, str | None, dict]]:
    """{source_id: (records or None, failure word or None, index entry)} of each record source's last good read. A
    source with no read is state_missing; one whose saved read is not whole is state_unreadable."""
    from operations import base
    state_dir = Path(state_dir)
    try:
        index = json.loads((state_dir / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        index = None
    out = {}
    for sid in sorted(sources):
        entry = index.get(sid) if isinstance(index, dict) else None
        if not isinstance(entry, dict) or not isinstance(entry.get("last_good"), dict):
            out[sid] = (None, "state_missing", entry if isinstance(entry, dict) else {})
            continue
        try:
            doc = json.loads((state_dir / f"{sid}.json").read_text(encoding="utf-8"))
            base._check_records_doc(doc, sid)
            if any(entry["last_good"].get(k) != doc.get(k) for k in base.SUMMARY_KEYS):
                raise base.StateError("state_unreadable", "the index and the state file disagree")
        except (OSError, ValueError, base.StateError):
            out[sid] = (None, "state_unreadable", entry)
            continue
        out[sid] = (doc["records"], None,
                    {**entry, "_doc": {k: doc.get(k) for k in ("source_updated", "source_times", "archives")}})
    return out


def release_events(records) -> dict[str, str]:
    """{discharge finding id: the farm waste record's event id} from the records the export wrote: each violation of
    a discharge findings' record (raw.violation_ids)."""
    out = {}
    for r in records or []:
        if isinstance(r, dict) and r.get("source_id") == FARM_SEV and r.get("category") == "farm":
            for v in ((r.get("raw") or {}).get("violation_ids") or []):
                if isinstance(v, str):
                    out.setdefault(v, r["event_id"])
    return out


def farm_events(records) -> dict[str, str]:
    """{event id: the farm waste record's event id} of the farm waste records the export wrote (category farm): each
    record's own event id, and the event id each other report of its visit would have (raw.same_visit's report ids,
    under the record's source: MDE's report reader keeps one record per visit under its earliest report id). A record's
    same_act_event_ids names its act's farm waste record only where it is one of these keys."""
    out = {}
    for r in records or []:
        if not (isinstance(r, dict) and r.get("category") == "farm" and isinstance(r.get("event_id"), str)):
            continue
        out[r["event_id"]] = r["event_id"]
        sid = r.get("source_id") if isinstance(r.get("source_id"), str) else r["event_id"].split(":", 1)[0]
        for o in ((r.get("raw") or {}).get("same_visit") or []) if isinstance(r.get("raw"), dict) else []:
            rid = o.get("report_id") if isinstance(o, dict) else None
            if isinstance(rid, (str, int)) and str(rid).strip():
                out.setdefault(f"{sid}:{str(rid).strip()}", r["event_id"])
    return out


def amount_total(records) -> int | float:
    """The sum of the amounts assessed, each act once: the records of one act entered under two or more numbers carry
    the same amount, and the act is the record's id without its number (act_of)."""
    acts = {}
    for r in records or []:
        if isinstance(r, dict) and isinstance(r.get("amount_assessed"), (int, float)):
            acts.setdefault(act_of(r), r["amount_assessed"])
    return sum(acts.values())


def act_of(rec: dict) -> str:
    """The act a record is of: its record_id with its own number taken out where the id holds it between hyphens, as
    operations/us_epa_icis_farm_history.py writes an act's id (an act entered under two numbers is a record under
    each)."""
    rid, number = rec.get("record_id") or "", rec.get("number") or ""
    return rid.replace(f"-{number}-", "--", 1) if number and f"-{number}-" in rid else rid


def _entered(rec: dict) -> tuple:
    """The order the source's file entered a record in: the number its record id ends in (EPA's NPDES_VIOLATION_ID),
    then the record id."""
    rid = rec.get("record_id") if isinstance(rec.get("record_id"), str) else ""
    m = TRAILING_NUMBER.search(rid)
    return (int(m.group(1)) if m else -1, rid)


def _event(rec: dict) -> tuple | None:
    """The schedule event a record is of (its source, kind and schedule_event_id), or None."""
    ev = rec.get("schedule_event_id")
    if not (isinstance(ev, str) and ev and isinstance(rec.get("record_id"), str)):
        return None
    return (rec["record_id"].split(":", 1)[0], rec.get("kind"), ev)


def last_entered(records) -> set[str]:
    """The record ids of one listing's records that carry the mark: of each schedule event's records (_event), the one
    the source's file entered last (_entered)."""
    last = {}
    for r in records or []:
        ev = _event(r) if isinstance(r, dict) else None
        if ev is not None and (ev not in last or _entered(r) > _entered(last[ev])):
            last[ev] = r
    return {r["record_id"] for r in last.values()}


def acts(records) -> list[dict]:
    """The records that stand for an act each: every record of no schedule event, and of each schedule event the one
    marked (LAST). What records_count and records_by_kind count."""
    return [r for r in records or [] if isinstance(r, dict) and (_event(r) is None or r.get(LAST) is True)]


def _marked(rec: dict, last: bool) -> dict:
    """The record with the mark set (last) or taken away, in the published order."""
    out = {k: v for k, v in rec.items() if k != LAST}
    if last:
        out[LAST] = True
    return {**{k: out[k] for k in ORDER if k in out}, **{k: v for k, v in out.items() if k not in ORDER}}


# ------------------------------------------------------------------ the join

def _time(rec: dict) -> str:
    return rec.get("date") or ""


def _events(rec: dict) -> list[str]:
    """The farm waste records a record's release link names (release_event_id or release_event_ids)."""
    if isinstance(rec.get("release_event_id"), str):
        return [rec["release_event_id"]]
    ids = rec.get("release_event_ids")
    return [v for v in ids if isinstance(v, str)] if isinstance(ids, list) else []


def _with_events(rec: dict, events: list[str]) -> dict:
    """The record with its release link naming these farm waste records only (none: no link)."""
    out = {k: v for k, v in rec.items() if k not in RELEASE_FIELDS}
    if len(events) == 1:
        out["release_event_id"] = events[0]
    elif events:
        out["release_event_ids"] = events
    return {**{k: out[k] for k in ORDER if k in out}, **{k: v for k, v in out.items() if k not in ORDER}}


class RecordLinker:
    """The join over one export: built from the operations as prepared (export/operations.py prepare: the payloads
    after the requests, the lists as read and the listings a request changed), the declarations (load_declarations),
    the farm waste records' event ids by discharge finding (release_events), the event ids of the farm waste records
    written (farm_events) and the removal list in force (policy; None or empty: no request). link_source() ties a
    source's records as read; apply() sets each listing's counts and its state's detail_version; write() writes the
    state files."""

    def __init__(self, prepared: dict, ties: dict | None, policy=None, release_of: dict | None = None,
                 farm_ids: dict | set | None = None):
        self.ties = dict(ties or {})
        self.live = set(prepared.get("states") or [])
        self.payloads = prepared.get("payloads") or {}
        self.lists_read = prepared.get("as_read")
        self.changed = set(prepared.get("changed") or ())
        self.policy = policy if policy is not None and getattr(policy, "entries", None) else None
        self.release_of = dict(release_of or {})
        # {event id a record may name: the farm waste record's event id} (farm_events); a set names records alike
        self.farm_ids = dict(farm_ids) if isinstance(farm_ids, dict) else {v: v for v in farm_ids or ()}
        self.index: dict[tuple, dict] = {}
        self.by_id: dict[str, dict] = {}
        for st, payload in self.payloads.items():
            for o in (payload or {}).get("operations") or []:
                if isinstance(o, dict) and isinstance(o.get("operation_id"), str):
                    self.by_id[o["operation_id"]] = o
        self.tally = {sid: Counter() for sid in self.ties}
        self.read_kinds = {sid: {} for sid in self.ties}
        self.listings = {sid: set() for sid in self.ties}
        self.tied: dict[str, list] = defaultdict(list)      # operation_id -> [public record]
        # (operation_id, record_id) -> the record as the export's last pass leaves it (what is counted)
        self.seen: dict[tuple[str, str], dict] = {}
        self.read_of: dict[str, dict] = {}                   # state -> {operation_id: (source_key, link_ids) as read}
        self.loaded: dict[str, tuple] = {}

    def _listings(self, st: str, tie: dict) -> dict:
        """{value: {operation_id}} of the state's listings as read, by every key the declaration names."""
        k = (st, id(tie))
        if k not in self.index:
            out = defaultdict(set)
            if self.lists_read is not None:
                rows = self.lists_read.get(st) or []
            else:
                rows = [(o.get("operation_id"), o.get(OWN_KEY), o.get("link_ids") or {})
                        for o in (self.payloads.get(st) or {}).get("operations") or [] if isinstance(o, dict)]
            for oid, own, links in rows:
                if not isinstance(oid, str) or ":" not in oid:
                    continue
                sid = oid.split(":", 1)[0]
                for key, srcs, starts in tie["keys"]:
                    if srcs is not None and sid not in srcs:
                        continue
                    given = own if key == OWN_KEY else (links if isinstance(links, dict) else {}).get(key)
                    for v in given if isinstance(given, list) else [given]:
                        v = _value(v)
                        if v is not None and v not in tie["never"] and (starts is None or v.startswith(starts)):
                            out[v].add(oid)
            self.index[k] = out
        return self.index[k]

    def public(self, rec: dict, oid: str, tie: dict, number: str) -> dict:
        """The record as written: its fields but source_id, state, discharge_finding_ids and same_act_event_ids,
        with its tie and the farm waste record of the same act (release_event_id or release_event_ids)."""
        out = {k: v for k, v in rec.items() if k not in PUBLIC_DROP}
        out.update(operation_id=oid, number_name=tie["number_name"], number=number)
        events = sorted({self.release_of[v] for v in rec.get("discharge_finding_ids") or [] if v in self.release_of}
                        | {self.farm_ids[v] for v in rec.get("same_act_event_ids") or [] if v in self.farm_ids})
        if len(events) == 1:
            out["release_event_id"] = events[0]
        elif events:
            out["release_event_ids"] = events
        return {k: out[k] for k in ORDER if k in out}

    def link_source(self, sid: str, records: list | None) -> None:
        tie = self.ties.get(sid)
        if tie is None:
            return
        from operations.record_schema import counts_by_kind
        self.read_kinds[sid] = counts_by_kind(records or [])
        for rec in records or []:
            self.link(sid, tie, rec)

    def link(self, sid: str, tie: dict, rec: dict) -> dict | None:
        """The record as written when it ties, else None; counted under its case as read. A request cuts the tie only
        as the module docstring says (Requested removals)."""
        if not isinstance(rec, dict) or rec.get("state") not in self.live:
            return None
        st = rec["state"]
        found = self._listings(st, tie)
        hits, number = set(), None
        for v in record_values(rec, tie):
            if found.get(v):
                hits |= found[v]
                number = number or v
        if len(hits) != 1:
            self.tally[sid][MANY if hits else NONE] += 1
            return None
        oid = next(iter(hits))
        listing = self.by_id.get(oid)
        if listing is None or listing.get("state") != st or not self._carries(st, oid, listing, tie, number):
            self.tally[sid][CUT] += 1
            return None
        out = self.public(rec, oid, tie, number)
        seen = out
        if self.policy is not None:
            out, seen = self._requested(out)
            if out is None:
                self.tally[sid][CUT] += 1
                return None
        self.tally[sid][TIED] += 1
        self.listings[sid].add(oid)
        self.tied[oid].append(out)
        self.seen[(oid, out["record_id"])] = seen
        return out

    def _carries(self, st: str, oid: str, listing: dict, tie: dict, number: str) -> bool:
        """True unless a request changed a value of the listing that carried the number as read (its own key, or the
        link_ids key the declaration names for its list): every such value is the same in the listing as published.
        A listing no request changed (prepare's `changed`) carries it as read."""
        if oid not in self.changed or self.lists_read is None:
            return True
        if st not in self.read_of:
            self.read_of[st] = {o: (own, links) for o, own, links in self.lists_read.get(st) or []
                                if isinstance(o, str)}
        own, links = self.read_of[st].get(oid, (None, None))
        links = links if isinstance(links, dict) else {}
        now_links = listing.get("link_ids") if isinstance(listing.get("link_ids"), dict) else {}
        sid = oid.split(":", 1)[0]
        for key, srcs, _starts in tie["keys"]:
            if srcs is not None and sid not in srcs:
                continue
            given = own if key == OWN_KEY else links.get(key)
            if number not in {_value(v) for v in (given if isinstance(given, list) else [given])}:
                continue
            if (listing.get(OWN_KEY) if key == OWN_KEY else now_links.get(key)) != given:
                return False
        return True

    def _requested(self, out: dict) -> tuple[dict | None, dict | None]:
        """(the record to write, the record as the export's last pass leaves it), or (None, None) when the requests
        remove the record whole or change its tie's own values (TIE_FIELDS). A request that changes the release link
        takes the farm waste records it changes out of the link, never the record. The record is written as it is
        here: the last pass applies the requests to it as to every published record."""
        seen = self.policy.as_published(out)
        if seen is None or any(seen.get(k) != out.get(k) for k in TIE_FIELDS):
            return None, None
        before = _events(out)
        if before:
            kept = [e for e in before if e in set(_events(seen))]
            if kept != before:
                out, seen = _with_events(out, kept), _with_events(seen, kept)
        return out, seen

    def counted(self, oid: str, rows: list[dict]) -> list[dict]:
        """The listing's tied records as the export's last pass leaves them, in the order of rows."""
        return [self.seen.get((oid, r["record_id"]), r) for r in rows]

    @staticmethod
    def order(rows: list[dict]) -> list[dict]:
        """Newest first by date; a record with no date (none, or kept as written) last; then by record_id."""
        dated = sorted((r for r in rows if r.get("date")), key=lambda r: r["record_id"])
        dated.sort(key=_time, reverse=True)
        return dated + sorted((r for r in rows if not r.get("date")), key=lambda r: r["record_id"])

    def apply(self, prepared: dict, release_details: dict | None = None) -> None:
        """Each listing's records_count and records_by_kind (0 and {} where none tie), and every state's
        detail_version over its operations, source lines, tied farm waste records (release_details: {event id:
        detail}, export/operation_links.py) and tied records."""
        from export import operations as operations_mod
        from operations.record_schema import counts_by_kind
        payloads, index = prepared.get("payloads") or {}, prepared.get("index") or {}
        for st, payload in payloads.items():
            ops = (payload or {}).get("operations") or []
            records, releases = {}, {}
            for o in ops:
                oid = o.get("operation_id")
                rows = self.order(self.tied.get(oid, []))
                # counted as the last pass leaves them: a field or text request changes what a popup prints
                seen = self.counted(oid, rows)
                # each schedule event's record the source entered last, marked on the records as they are left
                last = last_entered(seen)
                rows = [_marked(r, r["record_id"] in last) for r in rows]
                seen = [_marked(r, r["record_id"] in last) for r in seen]
                self.tied[oid] = rows
                for r in seen:
                    self.seen[(oid, r["record_id"])] = r
                o["records_count"] = len(acts(seen))
                o["records_by_kind"] = counts_by_kind(acts(seen))
                records.update({r["record_id"]: r for r in seen})
                for eid in o.get("releases") or []:
                    if eid in (release_details or {}):
                        releases[eid] = release_details[eid]
            if st in index:
                index[st]["detail_version"] = operations_mod.detail_version(ops, payload.get("sources"), releases,
                                                                            records)

    def state_files(self, prepared: dict, loaded: dict, registry: dict | None, now) -> dict[str, dict]:
        """{ST: {state, sources, count, records}} for every live state; sources the lines of the record sources that
        cover the state (covers)."""
        lines = {sid: source_line(sid, *loaded.get(sid, (None, "state_missing", {})), registry, now)
                 for sid in sorted(self.ties)}
        out = {}
        for st in sorted(self.live):
            here = [dict(lines[sid]) for sid in sorted(self.ties) if covers(self.ties[sid], st)]
            ops = ((prepared.get("payloads") or {}).get(st) or {}).get("operations") or []
            records = [r for o in sorted(ops, key=lambda o: str(o.get("operation_id")))
                       for r in self.tied.get(o.get("operation_id"), [])]
            out[st] = {"state": st, "sources": here, "count": len(records), "records": records}
        return out

    def counts(self) -> dict[str, dict]:
        out = {}
        for sid in sorted(self.ties):
            t = self.tally[sid]
            out[sid] = {TIED: t[TIED], GAINING: len(self.listings[sid]), MANY: t[MANY], NONE: t[NONE], CUT: t[CUT]}
        return out

    def summary(self) -> list[str]:
        """One line per record source: its id, the records read by kind and the tie's counts under the printed words;
        nothing from the records and nothing of the removal requests."""
        lines = []
        for sid, c in self.counts().items():
            kinds = ", ".join(f"{k} {n}" for k, n in self.read_kinds.get(sid, {}).items()) or "none"
            lines.append(f"operation records, {sid}: records read {kinds}; " + ", ".join(f"{k} {c[k]}" for k in PRINTED))
        return lines


def source_line(sid: str, records, failure: str | None, entry: dict, registry: dict | None, now) -> dict:
    """A record source's line as published: names from its registry file, times and fixed words from the readers'
    index and the saved read (read_times: the time each archive was last read, where the saved read keeps it: EPA's
    case archive can be read after the ICIS archive, and the case fields are that read's). No count."""
    from export.operations import _stamp, failure_word, published_time
    reg = (registry or {}).get(sid) if registry is not None else None
    reg = reg if isinstance(reg, dict) else {}
    entry = entry if isinstance(entry, dict) else {}
    lg = entry.get("last_good") if isinstance(entry.get("last_good"), dict) else {}
    held = entry.get("held") if isinstance(entry.get("held"), dict) else None
    doc = entry.get("_doc") or {}
    reader_failure = entry.get("failure") if isinstance(entry.get("failure"), dict) else None
    has = records is not None
    times = doc.get("source_times") if isinstance(doc.get("source_times"), dict) else {}
    archives = doc.get("archives") if isinstance(doc.get("archives"), dict) else {}
    if failure:
        fail = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": failure}
    elif reader_failure:
        fail = {"at": _stamp(reader_failure.get("at")), "kind": failure_word(reader_failure.get("kind"))}
    else:
        fail = None
    return {"source_id": sid,
            "agency": reg.get("attribution").strip() if isinstance(reg.get("attribution"), str) else None,
            "title": reg.get("name").strip() if isinstance(reg.get("name"), str) else None,
            "source_updated": published_time(doc.get("source_updated")) if has else None,
            "source_times": {k: published_time(v) for k, v in sorted(times.items())
                             if isinstance(k, str) and published_time(v)} if has else {},
            "read_at": _stamp(lg.get("read_at")) if has else None,
            "read_times": {k: _stamp(a["read_at"]) for k, a in sorted(archives.items())
                           if isinstance(k, str) and isinstance(a, dict) and _stamp(a.get("read_at"))} if has else {},
            "probed_at": _stamp(entry.get("probed_at")) if has else None,
            "held": {"read_at": _stamp(held.get("read_at"))} if held else None,
            "failure": fail}


# ------------------------------------------------------------------ the published shape

def _holds_identity(value) -> bool:
    if isinstance(value, dict):
        return bool(IDENTITY_KEYS & set(value)) or any(_holds_identity(v) for v in value.values())
    if isinstance(value, list):
        return any(_holds_identity(v) for v in value)
    return False


def check_records_shape(relative: str, payload) -> None:
    """Raise ValueError(CONTRACT_FAILURE) unless a payload under operation-records/ has its published shape:
    {state, sources, count, records}, the state the file's own, count the records' number, each record an object with
    a record_id (<source_id>:<key>) and an operation_id, distinct record_ids per listing, and no object inside a record
    or a source line that carries a record's or an operation's identity. A payload emptied by a removal (null)
    passes."""
    def refuse():
        raise ValueError(CONTRACT_FAILURE)
    if payload is None:
        return
    m = STATE_FILE.fullmatch(relative)
    if not m or not isinstance(payload, dict) or set(payload) != FILE_KEYS or payload["state"] != m.group(1).upper():
        refuse()
    recs, sources = payload["records"], payload["sources"]
    if not isinstance(recs, list) or payload["count"] != len(recs) or not isinstance(sources, list):
        refuse()
    if any(not isinstance(s, dict) or _holds_identity(s) for s in sources):
        refuse()
    seen = set()
    for r in recs:
        if not isinstance(r, dict) or not isinstance(r.get("record_id"), str) or not RECORD_ID.fullmatch(r["record_id"]):
            refuse()
        if not isinstance(r.get("operation_id"), str) or not OPERATION_ID.fullmatch(r["operation_id"]):
            refuse()
        if (r["record_id"], r["operation_id"]) in seen or any(_holds_identity(v) for v in r.values()):
            refuse()
        seen.add((r["record_id"], r["operation_id"]))


def write(out_dir: Path, files: dict[str, dict]) -> list[Path]:
    """out/operation-records/ holds exactly the state files, each checked against the published shape before and after
    it is written; with no live state the folder is removed."""
    final = Path(out_dir) / FOLDER
    for st, payload in files.items():
        check_records_shape(f"{FOLDER}/{st.lower()}.json", payload)
    if final.exists():
        shutil.rmtree(final)
    if not files:
        return []
    final.mkdir(parents=True)
    paths = []
    for st, payload in sorted(files.items()):
        p = final / f"{st.lower()}.json"
        p.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        check_records_shape(f"{FOLDER}/{p.name}", json.loads(p.read_text(encoding="utf-8")))
        paths.append(p)
    return paths


# ------------------------------------------------------------------ the export's step

def prepare(prepared: dict, policy=None, written=None, state_dir: Path | None = None, sources_dir: Path | None = None,
            registry: dict | None = None):
    """The record sources' declarations and saved reads, tied to the operations as prepared: (RecordLinker, loaded
    reads, form findings). written: the farm waste records the export wrote (release_events)."""
    from common import DATA_DIR
    from operations.base import RECORDS_STATE_DIR
    ties = load_declarations(sources_dir or DATA_DIR / "sources")
    linker = RecordLinker(prepared, ties, policy, release_events(written), farm_events(written))
    if not prepared.get("states"):
        return linker, {}, []
    loaded = load_records(state_dir or RECORDS_STATE_DIR, ties)
    for sid in sorted(ties):
        linker.link_source(sid, loaded[sid][0])
    return linker, loaded, form_findings(prepared.get("as_read"), ties)


def export(prepared: dict, out_dir: Path, policy=None, written=None, release_details: dict | None = None,
           state_dir: Path | None = None, sources_dir: Path | None = None, registry: dict | None = None,
           now=None) -> tuple[RecordLinker, list[str], list[str]]:
    """Tie, count and write (module docstring); returns the linker, the log lines and the form check's warning (a
    line naming the list keys found, or none). The operations files are written after this, with each listing's
    counts."""
    from datetime import UTC, datetime
    now = now or datetime.now(UTC)
    linker, loaded, findings = prepare(prepared, policy, written, state_dir, sources_dir, registry)
    linker.apply(prepared, release_details)
    files = linker.state_files(prepared, loaded, registry, now) if prepared.get("states") else {}
    write(out_dir, files)
    warnings = [f"operation records: {FORM_WORDS}: " + ", ".join(f"{s} {k}" for s, k in findings)] if findings else []
    return linker, linker.summary(), warnings
