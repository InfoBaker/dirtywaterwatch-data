"""The tie between a farm waste record and a listed feeding operation: `listed_operation` on the record
(out/events/<f>.json, events.json, the CSV downloads) and `releases` on the listing (out/operations/<st>.json).

A farm waste record ties to a listed operation only when both agencies' records carry the same number: never by name,
address or distance.

The declaration. Each farm source that carries such a number says so in its source file
(data/sources/<source_id>.yaml):
  operation_tie:
    fields       dotted paths from the record's root (raw.st_fac_id), each to a value or a list of values; a list met
                 on the way is read item by item (raw.regulated_entities.rn reads every entity's rn). A value is text,
                 trimmed and not empty, or a whole number (written as its digits); anything else is no value.
    list_key     the key of a listing's link_ids that holds the same number (a value or a list of values), or
                 source_key: the listing's own key
    number_name  the agency's own name for the number, in lower case but for an abbreviation in capitals
                 ("state facility ID", "permit number")
    never        values that never tie, compared after trimming (a general permit shared by many farms: AWG100000)
    never_where  optional {key: words}: a value read from an object whose `key` holds text that starts with these
                 words (letter case and runs of blanks aside) never ties (TCEQ's placeholder entity, "GENERIC INCIDENT
                 ZIP CODE 75758", whose regulated entity number stands for a ZIP code)
  The declarations are read from the source files as committed (load_declarations): they are configuration, and a
  removal request never reaches them. A source file of role RECORD_ROLE (inspection and enforcement records, never
  farm waste records) declares its own tie, read by export/operation_records.py, never here. A committed declaration
  outside this form stops the export, naming the source id (DECLARATION); tests/test_operation_links.py pins every
  one.

The rule. A tie is decided on the records and the lists as read, before any removal request: a request never makes
one. A record ties when, as read, it is a farm waste record (category farm) published as a record of its own (a
duplicate of no other record, `duplicate_of`, the reader's own mark or the status build's: the record it duplicates
ties instead; and not superseded, by the status build's revision rule over the records as read); a record whose
`set_aside` lists waters the placement guard set aside is published and ties like any other. Its source declares
operation_tie; its state is one of the operations' live states (rules.json operations.live_states); and the values of
every declared field, pooled, after the values in `never` and `never_where` are dropped, hit exactly one listing of
its own state's operations file as read (drawn or not, every source of that state; export/operations.py prepare
`as_read`): a listing whose link_ids[list_key] (or source_key) equals one of the values. Values are compared after
trimming only: letter case and leading zeros are kept. Two copies of one permit, one of them mistyped, still tie when
only one of them hits a listing. Two or more listings hit, or none, tie nothing.

Requested removals (export/removals.py). A tie so decided is kept only when no request removed or changed either
side, and is otherwise cut, with nothing of it written:
  - the record or the listing is removed whole (absent from what is published);
  - the record (its event record or its placement in status.json) or the listing (its record in the readers' state,
    after EPA's point and the list beside EPA's file) differs from its form before the requests were applied
    (changed_records; export/operations.py build's `changed`); a record whose identifier a request rewrote counts as
    changed;
  - the requests would change a form the tie is written in, as the export's last pass over out/ reads it
    (RemovalList.changes): the record with its listed_operation, its slim copy in events.json and its CSV row
    ({column: cell}, so a request that names a CSV column is seen), and the listing with its releases.
The tie would otherwise put back what a request took away. The removal code reads listed_operation as the record's own
field, never as a copy of the operation's record, and removes the whole link where a request or a removed operation
would change it.

Outputs.
  listed_operation  on a tied record: {operation_id, state, number_name, number, drawn, status_as_written}: the
                    listing's operation id and state; the source's number_name; the value that tied, as the record
                    wrote it, trimmed (the first in the order of the declared fields); the listing's drawn mark and its
                    status as written. Absent when the record does not tie. The listing's name is never copied.
  releases          on every listing: the event ids of the records tied to it, the newest first by the record's start
                    (else its report, publication or sample time, as events.json orders records; a record with no time
                    last), then by event id; [] when none.
  detail_version    (out/operations/index.json) also follows each tied record's times, time precision and kind
                    (farm.record_kind: agency record or complaint), which the popup prints.
  The log: one line per declaring source, counts of the published records only, under fixed words (PRINTED). A tie a
  request cut is counted under no printed word: the removal list is private.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

DECLARATION = "the source file's operation_tie is not in its form"
TIE_KEYS = {"fields", "list_key", "number_name", "never", "never_where"}
REQUIRED = {"fields", "list_key", "number_name", "never"}
PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
LIST_KEY = re.compile(r"[a-z][a-z0-9_]*")
OWN_KEY = "source_key"
RECORD_ROLE = "operation_records"   # a record source's file: its operation_tie is export/operation_records.py's
UNPERMITTED_KEY = "unpermitted_facility"   # link id of EPA's records of operations without a permit
# lower-case words, or an abbreviation in capitals ("ID"), single-spaced
NUMBER_NAME = re.compile(r"(?:[a-z]+|[A-Z]{2,})(?: (?:[a-z]+|[A-Z]{2,}))*")
PRINTED = ("tied", "listings", "two or more listings", "no listing", "no number")
TIED, LISTINGS, MANY, NONE, NO_NUMBER = PRINTED
CUT = "cut"                         # counted for the tests, never printed
# what a popup prints of a tied record, beside its id (detail_version)
DETAIL_TIMES = ("started_at", "reported_at", "published_at", "sampled_at", "time_precision")


# ------------------------------------------------------------------ the declarations

def declaration(reg: dict | None, sid: str) -> dict | None:
    """The source file's operation_tie, checked; None when the file gives none. A declaration outside its form stops
    the export: the message names the source id, never a value."""
    tie = (reg or {}).get("operation_tie")
    if tie is None:
        return None
    bad = ValueError(f"{sid}: {DECLARATION}")
    if not isinstance(tie, dict) or set(tie) - TIE_KEYS or REQUIRED - set(tie):
        raise bad
    fields, key, name, never = tie["fields"], tie["list_key"], tie["number_name"], tie["never"]
    where = tie.get("never_where", {})
    if not (isinstance(fields, list) and fields and all(isinstance(f, str) and PATH.fullmatch(f) for f in fields)
            and len(set(fields)) == len(fields)):
        raise bad
    if not (isinstance(key, str) and LIST_KEY.fullmatch(key)):
        raise bad
    if not (isinstance(name, str) and NUMBER_NAME.fullmatch(name)):
        raise bad
    if not (isinstance(never, list) and all(isinstance(v, str) and v.strip() == v and v for v in never)):
        raise bad
    if not (isinstance(where, dict) and all(isinstance(k, str) and PATH.fullmatch(k) and "." not in k
                                            and isinstance(v, str) and v.strip() for k, v in where.items())):
        raise bad
    return {"fields": list(fields), "list_key": key, "number_name": name, "never": set(never),
            "never_where": {k: _fold(v) for k, v in where.items()}}


def declarations(registry: dict | None) -> dict[str, dict]:
    """{source_id: declaration} of every registry row that declares operation_tie (declaration)."""
    out = {}
    for sid, row in sorted((registry or {}).items()):
        tie = declaration(row if isinstance(row, dict) else {}, str(sid))
        if tie is not None:
            out[str(sid)] = tie
    return out


def load_declarations(sources_dir: Path) -> dict[str, dict]:
    """The declarations of the source files as committed (data/sources/*.yaml), read without the removal requests: a
    request never reaches configuration, so it can neither change a declaration nor stop the export. A file that
    cannot be read declares nothing (the registry's own loader reports it)."""
    import yaml
    rows = {}
    for p in sorted(Path(sources_dir).glob("*.yaml")) if Path(sources_dir).is_dir() else []:
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
        except Exception:                   # a half-written file from another builder must not stop the build
            continue
        if isinstance(d, dict) and "operation_tie" in d and d.get("role") != RECORD_ROLE:
            rows[str(d.get("id") or p.stem)] = d
    return declarations(rows)


def _fold(v) -> str:
    return " ".join(str(v).split()).casefold()


def _value(v) -> str | None:
    """A value as compared: text trimmed (None when empty), a whole number as its digits; anything else None."""
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return None


def _walk(node, parts: list[str], holder, out: list) -> None:
    if isinstance(node, list):
        for item in node:
            _walk(item, parts, holder, out)
        return
    if not parts:
        out.append((node, holder))
        return
    if isinstance(node, dict) and parts[0] in node:
        _walk(node[parts[0]], parts[1:], node, out)


def record_values(rec: dict, tie: dict) -> list[str]:
    """The record's values for its source's declaration: every declared field's, in order, trimmed, without the
    values in `never` and those `never_where` sets apart, each once."""
    out = []
    for path in tie["fields"]:
        found: list = []
        _walk(rec, path.split("."), None, found)
        for raw, holder in found:
            v = _value(raw)
            if v is None or v in tie["never"] or v in out:
                continue
            if any(isinstance(holder, dict) and isinstance(holder.get(k), str) and _fold(holder[k]).startswith(words)
                   for k, words in tie["never_where"].items()):
                continue
            out.append(v)
    return out


def published(rec: dict) -> bool:
    """A farm waste record published as a record of its own: category farm, a duplicate of no other record and not
    superseded. Its set_aside (the waters the placement guard set aside) has no bearing on it."""
    return (isinstance(rec, dict) and rec.get("category") == "farm" and not rec.get("duplicate_of")
            and not rec.get("superseded"))


# ------------------------------------------------------------------ the records as read, and what a request changed

def records_as_read(events: list, ties) -> dict[str, dict]:
    """{event_id: {record, category, state, duplicate, superseded}} of the records of the declaring sources as read,
    before the requests: the record itself, its category and state as the export gives them, whether the reader
    marks it a duplicate of another record (its own duplicate_of), and whether the status build's revision rule
    (build.status.resolve_revisions, over these sources' records as read) supersedes it."""
    from build import status as status_mod
    sources = set(ties)
    by_id: dict = {}
    for e in events or []:
        if isinstance(e, dict) and e.get("source_id") in sources and isinstance(e.get("event_id"), str):
            by_id.setdefault(e["event_id"], e)
    superseded, _ = status_mod.resolve_revisions(list(by_id.values()), by_id)
    return {eid: {"record": e, "category": status_mod.category_of(e.get("event_type")),
                  "state": status_mod.event_state(e),
                  "duplicate": bool(e.get("duplicate_of")) and e.get("duplicate_of") != eid,
                  "superseded": eid in superseded} for eid, e in by_id.items()}


def changed_records(before: list, before_places: dict | None, after: list, after_places: dict | None,
                    sources) -> set[str]:
    """The event ids of the records of these sources (after the requests) whose event record or placement differs
    from its form before the requests were applied, or whose id is not among the records before (a request rewrote
    it). Nothing when the requests changed nothing (the filter gives back the same objects)."""
    before_places, after_places = before_places or {}, after_places or {}
    if after is before and after_places is before_places:
        return set()
    sources = set(sources)
    old = {}
    for e in before or []:
        if isinstance(e, dict) and e.get("source_id") in sources:
            old.setdefault(e.get("event_id"), e)
    out = set()
    for e in after or []:
        if not isinstance(e, dict) or e.get("source_id") not in sources:
            continue
        eid = e.get("event_id")
        if eid not in old or old[eid] != e or before_places.get(eid) != after_places.get(eid):
            out.add(eid)
    return out


def changed_operations(before: list, after: list | None) -> set[str]:
    """The operation ids of the records after the requests whose record differs from its form before them, or whose
    id is not among the records before. Nothing when the filter gave back the same list."""
    if after is before or after is None:
        return set()
    old = {}
    for o in before or []:
        if isinstance(o, dict):
            old.setdefault(o.get("operation_id"), o)
    return {o.get("operation_id") for o in after
            if isinstance(o, dict) and (o.get("operation_id") not in old or old[o.get("operation_id")] != o)}


_CSV_CONTEXT = None


def record_forms(rec: dict) -> list[dict]:
    """The forms a tied record is written in, as the export's last pass reads them: the record (events/<f>.json), its
    slim copy (events.json) and its CSV row as {column: cell} (export/csv.py; the row's own cells, with no water,
    operator or source name of the export's other files)."""
    global _CSV_CONTEXT
    from export import csv as csv_mod
    from export.build import slim_event
    if _CSV_CONTEXT is None:
        _CSV_CONTEXT = csv_mod._Context([], [], {}, csv_mod.SiteLinks([], [], [], set()))
    cells, _ = csv_mod.event_row(rec, _CSV_CONTEXT)
    return [rec, slim_event(rec), dict(zip(csv_mod.COLUMNS, cells))]


# ------------------------------------------------------------------ the join

def _time_key(rec: dict) -> float:
    from build import status as status_mod
    for k in ("started_at", "reported_at", "published_at", "sampled_at"):
        t = status_mod.parse_time(rec.get(k))
        if t:
            return t.timestamp()
    return float("-inf")


class Linker:
    """The join over one export: built from the operations as prepared (export/operations.py prepare: the payloads
    after the requests with each listing's drawn mark, the lists as read and the listings a request changed), the
    declarations (load_declarations), the farm records a request changed, the records as read (records_as_read; None:
    each record is its own form as read) and the removal list in force (policy; None or empty: no request). link() is
    given every record as published, before its file is written; apply() then sets each listing's releases and its
    state's detail_version, before the operations files are written."""

    def __init__(self, prepared: dict, ties: dict | None, changed_records: set | None = None,
                 as_read: dict | None = None, policy=None, forms=record_forms):
        self.ties = dict(ties or {})
        self.live = set(prepared.get("states") or [])
        self.payloads = prepared.get("payloads") or {}
        self.lists_read = prepared.get("as_read")
        self.changed_listings = set(prepared.get("changed") or ())
        self.changed_records = set(changed_records or ())
        self.as_read = as_read
        self.policy = policy if policy is not None and getattr(policy, "entries", None) else None
        self.forms = forms
        self.index: dict[tuple, dict] = {}
        self.by_id: dict[str, dict] = {}
        self._indexed: set = set()
        self.tally = {sid: Counter() for sid in self.ties}
        self.listings = {sid: set() for sid in self.ties}
        self.tied: dict[str, list] = defaultdict(list)      # operation_id -> [(time key, event id, detail)]
        self.farm_ids: set[str] = set()                     # every farm waste record written

    def _published(self, st: str) -> dict:
        """{operation_id: listing} of the state's file as it will be written."""
        if st not in self._indexed:
            payload = self.payloads.get(st) if isinstance(self.payloads.get(st), dict) else {}
            for o in payload.get("operations") or []:
                if isinstance(o, dict) and isinstance(o.get("operation_id"), str):
                    self.by_id[o["operation_id"]] = o
            self._indexed.add(st)
        return self.by_id

    def _listings(self, st: str, key: str) -> dict:
        """{value: {operation_id}} of the state's listings as read, for one list key, built once (the published
        listings when the prepared operations give no lists as read)."""
        if (st, key) not in self.index:
            out = defaultdict(set)
            if self.lists_read is not None:
                rows = self.lists_read.get(st) or []
            else:
                payload = self.payloads.get(st) if isinstance(self.payloads.get(st), dict) else {}
                rows = [(o.get("operation_id"), o.get(OWN_KEY), o.get("link_ids") or {})
                        for o in payload.get("operations") or [] if isinstance(o, dict)]
            for oid, own, links in rows:
                if not isinstance(oid, str):
                    continue
                # EPA's record of an operation without a permit is keyed by its unpermitted facility number, which is
                # no permit or site number: a tie by a listing's own key never lands on it
                if key == OWN_KEY and isinstance(links, dict) and links.get(UNPERMITTED_KEY):
                    continue
                given = own if key == OWN_KEY else (links if isinstance(links, dict) else {}).get(key)
                for v in given if isinstance(given, list) else [given]:
                    v = _value(v)
                    if v is not None:
                        out[v].add(oid)
            self.index[(st, key)] = out
        return self.index[(st, key)]

    def _read(self, rec: dict) -> tuple[dict, bool]:
        """(the record's form as read, whether a request rewrote its id): its own form when no records as read are
        given, or when its id is not among them."""
        own = {"record": rec, "category": rec.get("category"), "state": rec.get("state"),
               "duplicate": bool(rec.get("duplicate_of")), "superseded": bool(rec.get("superseded"))}
        if self.as_read is None:
            return own, False
        read = self.as_read.get(rec.get("event_id"))
        return (read, False) if read is not None else (own, True)

    def _cut(self, rec: dict, tie: dict, listing: dict) -> bool:
        """True when the requests would change a form the tie is written in (the record with it, its slim copy, its
        CSV row; the listing with the record in its releases), as the last pass over out/ reads them."""
        if self.policy is None:
            return False
        if any(self.policy.changes(f) for f in self.forms({**rec, "listed_operation": tie})):
            return True
        return self.policy.changes({**listing, "releases": [rec["event_id"]]})

    def link(self, rec: dict) -> dict | None:
        """The record's listed_operation, or None; counts the published record under its case as read and keeps the
        tie for apply()."""
        if not isinstance(rec, dict):
            return None
        if rec.get("category") == "farm" and isinstance(rec.get("event_id"), str):
            self.farm_ids.add(rec["event_id"])
        if not published(rec):
            return None
        read, rewritten = self._read(rec)
        if read["category"] != "farm" or read["duplicate"] or read["superseded"]:
            return None
        sid, st = read["record"].get("source_id"), read["state"]
        tie = self.ties.get(sid)
        if tie is None or st not in self.live:
            return None
        values = record_values(read["record"], tie)
        if not values:
            self.tally[sid][NO_NUMBER] += 1
            return None
        found = self._listings(st, tie["list_key"])
        hits, number = set(), None
        for v in values:
            if found.get(v):
                hits |= found[v]
                number = number or v
        if len(hits) > 1:
            self.tally[sid][MANY] += 1
            return None
        if not hits:
            self.tally[sid][NONE] += 1
            return None
        oid = next(iter(hits))
        listing = self._published(st).get(oid)
        if (rewritten or rec["event_id"] in self.changed_records or listing is None or oid in self.changed_listings):
            self.tally[sid][CUT] += 1
            return None
        tie_out = {"operation_id": oid, "state": listing.get("state"), "number_name": tie["number_name"],
                   "number": number, "drawn": listing.get("drawn") is True,
                   "status_as_written": listing.get("status_as_written")}
        if self._cut(rec, tie_out, listing):
            self.tally[sid][CUT] += 1
            return None
        self.tally[sid][TIED] += 1
        self.listings[sid].add(oid)
        farm = rec.get("farm") if isinstance(rec.get("farm"), dict) else {}
        detail = {**{k: rec.get(k) for k in DETAIL_TIMES}, "kind": farm.get("record_kind")}
        self.tied[oid].append((_time_key(rec), rec["event_id"], detail))
        return tie_out

    def apply(self, prepared: dict) -> None:
        """Every listing's releases (newest first, then by id; [] when none) and, for a state with a tie, its
        detail_version over the operations, the source lines and the tied records' times and kinds."""
        from export import operations as operations_mod
        payloads, index = prepared.get("payloads") or {}, prepared.get("index") or {}
        for st, payload in payloads.items():
            details = {}
            for o in (payload or {}).get("operations") or []:
                rows = sorted(self.tied.get(o.get("operation_id"), ()), key=lambda r: (-r[0], r[1]))
                o["releases"] = [eid for _, eid, _ in rows]
                details.update({eid: d for _, eid, d in rows})
            if details and st in index:
                index[st]["detail_version"] = operations_mod.detail_version(payload["operations"], payload["sources"],
                                                                            details)

    def counts(self) -> dict[str, dict]:
        """{source_id: {case: count}} of every declaring source (PRINTED, listings: the listings tied; and CUT, the ties
        a request cut, for the tests only)."""
        out = {}
        for sid in sorted(self.ties):
            t = self.tally[sid]
            out[sid] = {TIED: t[TIED], LISTINGS: len(self.listings[sid]), MANY: t[MANY], NONE: t[NONE],
                        NO_NUMBER: t[NO_NUMBER], CUT: t[CUT]}
        return out

    def summary(self) -> list[str]:
        """One log line per declaring source: its id and counts under the printed words, nothing from the records and
        nothing of the removal requests."""
        return [f"farm records tied to a listed operation, {sid}: " + ", ".join(f"{k} {c[k]}" for k in PRINTED)
                for sid, c in self.counts().items()]
