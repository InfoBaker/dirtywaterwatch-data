"""Private, explicit removal requests. No heuristics, name lists, or entry logging.

Text matches are literal substrings (case insensitive unless case_sensitive is true).
Field matches are dotted paths or bare keys. Record matches are literal source text
or identifiers on inputs; derived outputs use removed identities only. Scopes use source_id and/or event_id; unknown provenance is treated
conservatively so a derived quote cannot escape a request. Known other records stay.

A field request removes the field from the records in its scope: one with a scope removes it only from a record
known to be the one named, never from an object that names no record. The value the request names is then removed
from copies. A text value (or each text item of a list) is removed wherever the request reaches, where it stands
as a whole word or phrase: no letter or digit beside it, so "no" is not found inside "Notified". A key is renamed
only when the key is the value itself, never because it holds the value's letters. A named value that is a number
written as text ("12") is a number. A number is
removed from the rest of the same record only, and whole: a number equal to it goes with its key (in a list its
place stays, empty), and its digits are replaced where they stand as a whole number in a text value (no letter or
digit beside them, not a piece of another number); no number is ever partly rewritten or turned into text by a
field request. A row built from several events, which lists them (event_ids and the like), loses a number removed
from one of them; its own numbers are no event's. A nested object (a block) is removed whole and nothing inside it is looked for elsewhere:
its key names and values are the record's structure as much as its words, so a copy is removed by naming the field
that holds it (a dotted path) or by a text request; the last check prints a warning naming each such request by
its id. True, false, null and a value with no letter or digit are not text.

A feeding operation's record is identified by its operation_id (<source_id>:<source key>) as an event's is by its
event_id. A scope may name one operation_id (with source_id, which must agree); it reaches that operation's record,
copies nested inside it, and copies with no identity, never an event's record or another operation's. A field request
so scoped removes the field from that operation's own record only, and names lat and lon together (a point is whole
or absent). A removed operation's identifier anywhere else, in any letter case (a value, a list, a key, a string, a
file name), or its source key inside its own source's payload, withdraws what holds it whole; the last check fails if
one remains. Payloads under operations/ must have the published shape (export/operation_counts.py) or the export stops.

A farm waste record's link to a listed operation (its `listed_operation`, and its CSV cells listed_operation_id and
listed_operation_number: export/operation_links.py) is the record's own field, never a copy of the operation's record:
a request scoped to the record reaches inside it, one scoped to the operation does not, and record requests by
literal text never read it (as an operation's `releases` is not its source text). A request or a removed operation
that would change the link removes the whole link (both CSV cells) and leaves the record and its row. `changes()`
tells, without changing anything, whether the requests would change an object as the last pass reads it.

An inspection or enforcement record of a listed operation (export/operation_records.py) is identified by its
record_id (<source_id>:<key>): a record request naming it removes the record wherever it stands. Its context is its
own source and the operation it is tied to (its operation_id), so a request scoped to either reaches it, and a removed
operation takes its records with it. A field or text request removes what it names from the record, as from any
record; a number a field request removes is removed from the rest of that record only (its record_id owns it, never
the operation it is tied to). `as_published()` gives, without changing anything, an object as the last pass would
leave it (the export decides each tie by it). Payloads under operation-records/ must have their published shape
(export/operation_records.py check_records_shape) or the export stops.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

from common import DATA_DIR

DEFAULT_PATH = DATA_DIR / 'private' / 'removal-list.json'
REMOVED = '[removed on request]'
DROP = object()
# A scalar that names a removed operation: the row or unidentified object holding it goes with it.
WITHDRAW = object()
# A number equal to one a field request removed from the same record: its key goes; in a list its place stays, empty.
ABSENT = object()
OPERATION_ID = re.compile(r'[^\s:]+:\S+')
# An operation record's identifier (export/operation_records.py): <source_id>:<key>.
RECORD_ID = re.compile(r'[a-z]{2}-[a-z0-9-]+:[A-Za-z0-9][A-Za-z0-9._-]*')
# A record's link to a listed operation (export/operation_links.py): the record's own field, removed whole.
LINK = 'listed_operation'
LINK_CELLS = ('listed_operation_id', 'listed_operation_number')


def strings(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key)
            yield from strings(value)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            yield from strings(value)
    elif obj is not None:
        yield str(obj)


NUMERAL = re.compile(r'-?\d+(?:\.\d+)?')


def named_values(value):
    """The values a field request names: the field's own text or number, or each one in a list.

    A nested object is a block: it goes whole, and nothing inside it is a named value. True, false and null are
    not text.
    """
    if isinstance(value, (list, tuple)):
        for child in value:
            yield from named_values(child)
    elif value is None or isinstance(value, (bool, dict)):
        return
    else:
        yield value


def holds_block(value):
    """A nested object, or a list that holds one."""
    return isinstance(value, dict) or (isinstance(value, (list, tuple)) and any(holds_block(v) for v in value))


def exact_number(value):
    """One spelling for one number, compared exactly: 42, 42.0 and "042" are the same; no rounding through a float."""
    try:
        number = Decimal(str(value).strip())
        if not number.is_finite():
            return str(value).strip().lower()
        return '%d/%d' % number.as_integer_ratio()          # exact at any length
    except (InvalidOperation, ValueError):
        return str(value).strip().lower()


def whole_number(numeral):
    """A pattern finding one number where it stands whole in text.

    No letter or digit beside it (so never inside an identifier, a word or a number written with an exponent), and
    not a piece of a longer or another number: not the digits after a decimal point or before one, not a group of
    a number written with thousands separators (1,200 holds neither 1 nor 200), not an exponent (1e-12), and not
    the digits of a negative number (-12 is not 12; a hyphen after a letter or digit, as in 2026-12-21, is no minus
    sign). A comma that only separates two numbers (42.5,-93.5) does not join them.
    """
    before = r'(?<![^\W_])(?<!\d\.)' + (r'(?<!\d,)' if re.match(r'\d{3}(?!\d)', numeral) else '')
    if not numeral.startswith('-'):
        before += r'(?<!\d[eE][+-])(?<![^\w]-)(?<!^-)'
    after = r'(?![^\W_])(?!\.\d)' + ('' if '.' in numeral else r'(?!,\d{3}(?!\d))')
    return before + re.escape(numeral) + after


def whole_phrase(text):
    """A pattern finding a text value where it stands as a whole word or phrase: no letter or digit beside it.

    A side of the value that ends in punctuation has no such limit: "(212) 555-0123" is found after any character.
    """
    before = r'(?<![^\W_])' if text[:1].isalnum() else ''
    after = r'(?![^\W_])' if text[-1:].isalnum() else ''
    return before + re.escape(text) + after


def listed_events(obj):
    """The events a derived row says it was built from (a place put together from reports, for one)."""
    ids = []
    for key in ('_all_event_ids', 'event_ids', 'source_event_ids'):
        if isinstance(obj.get(key), list):
            ids += [v for v in obj[key] if isinstance(v, str) and v]
    return tuple(dict.fromkeys(ids))


class RemovalList:
    def __init__(self, entries):
        if not isinstance(entries, list):
            raise ValueError('removal list must be an array')
        self.entries = []
        ids = set()
        for e in entries:
            if (not isinstance(e, dict) or not isinstance(e.get('id'), str)
                    or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', e['id'])
                    or e['id'] in ids or not isinstance(e.get('added'), str)
                    or not e['added'] or e.get('kind') not in ('text', 'field', 'record')
                    or not isinstance(e.get('match'), str) or not e['match']
                    or not isinstance(e.get('scope', {}), dict)
                    or set(e.get('scope', {})) - {'source_id', 'event_id', 'operation_id'}
                    or any(not isinstance(v, str) or not v for v in e.get('scope', {}).values())
                    or not isinstance(e.get('replacement', REMOVED), str)
                    or not isinstance(e.get('case_sensitive', False), bool)):
                raise ValueError('invalid removal entry (contents withheld)')
            scope = e.get('scope', {})
            oid = scope.get('operation_id')
            # One operation: <source_id>:<key>; a record is an event or an operation, never both.
            if oid is not None and (not OPERATION_ID.fullmatch(oid) or 'event_id' in scope
                                    or scope.get('source_id', oid.split(':', 1)[0]) != oid.split(':', 1)[0]):
                raise ValueError('invalid removal entry (contents withheld)')
            ids.add(e['id'])
            self.entries.append(dict(e))
        # An operation's identifier names its source, so its scope never reaches a known other source.
        self.scopes = {e['id']: ({**e['scope'], 'source_id': e['scope']['operation_id'].split(':', 1)[0]}
                                 if e.get('scope', {}).get('operation_id') else e.get('scope', {}))
                       for e in self.entries}
        self.by_id = {e['id']: e for e in self.entries}
        self._operation_index = None
        self.patterns = {e['id']: re.compile(re.escape(e['match']), 0 if e.get('case_sensitive') else re.I)
                         for e in self.entries}
        self.sources = {}
        self.operations = {}
        self.removed_ids = {e['match'] for e in self.entries if e['kind'] == 'record'
                            and ':' in e['match'] and self.scoped(e, {
                                'event_id': e['match'], 'operation_id': e['match'],
                                'source_id': e['match'].split(':', 1)[0]})}
        self.removed_by = {eid: {e['id'] for e in self.entries if e['kind'] == 'record' and e['match'] == eid}
                           for eid in self.removed_ids}
        # Text values a field request names itself: removed wherever the request reaches.
        self.field_texts = {e['id']: set() for e in self.entries if e['kind'] == 'field'}
        # Per record (see identities): the numbers a removed field held, as written, and every way a removed
        # number is written as a value.
        self.record_numbers = {e['id']: {} for e in self.entries if e['kind'] == 'field'}
        self.record_values = {e['id']: {} for e in self.entries if e['kind'] == 'field'}
        self.text_entries = [e for e in self.entries if e['kind'] == 'text']
        # Every spelling a field request removed, with or without a record: used only to mask a log line.
        self.learned = {e['id']: set() for e in self.entries if e['kind'] == 'field'}
        # Field requests found naming a nested object: named in a warning at the last check.
        self.block_requests = set()
        self.aliases = {}
        self.alias_scopes = {}
        self.path_aliases = {}
        self.retired_files = set()

    def remove_id(self, eid, entry_ids):
        self.removed_ids.add(eid)
        self.removed_by.setdefault(eid, set()).update(entry_ids)

    @classmethod
    def load(cls, path=DEFAULT_PATH):
        try:
            data = Path(path).read_text(encoding='utf-8')
        except FileNotFoundError:
            return cls([])
        try:
            return cls(json.loads(data))
        except (ValueError, TypeError):
            raise ValueError('invalid removal list (contents withheld)') from None

    def context(self, obj, inherited, key=None):
        ctx = dict(inherited)
        if isinstance(obj, dict) and key == LINK and inherited.get('event_id') and not obj.get('event_id'):
            # A record's link to a listed operation is the record's own field, not the operation's record.
            pass
        elif isinstance(obj, dict):
            if obj.get('event_id'):
                ctx = {'event_id': str(obj['event_id'])}
                sid = obj.get('source_id') or self.sources.get(ctx['event_id'])
                if not sid and ':' in ctx['event_id']:
                    sid = ctx['event_id'].split(':', 1)[0]
                if sid:
                    ctx['source_id'] = sid
                if inherited.get('operation_id'):
                    # A copy inside an operation's record is the operation's too.
                    ctx['operation_id'] = inherited['operation_id']
            elif (isinstance(obj.get('record_id'), str) and RECORD_ID.fullmatch(obj['record_id'])
                  and not inherited.get('event_id') and not inherited.get('operation_id')):
                # An operation record: its own source, and the operation it is tied to.
                ctx = {'record_id': obj['record_id'], 'source_id': obj['record_id'].split(':', 1)[0]}
                if obj.get('operation_id'):
                    ctx['operation_id'] = str(obj['operation_id'])
            elif obj.get('operation_id'):
                ctx = {'operation_id': str(obj['operation_id'])}
                sid = obj.get('source_id') or self.operations.get(ctx['operation_id'])
                if not sid and ':' in ctx['operation_id']:
                    sid = ctx['operation_id'].split(':', 1)[0]
                if sid:
                    ctx['source_id'] = str(sid)
            elif obj.get('source_id'):
                if not ((inherited.get('operation_id') or inherited.get('event_id'))
                        and inherited.get('source_id') == str(obj['source_id'])):
                    # A nested object repeating its record's source stays that record's.
                    ctx = {'source_id': str(obj['source_id'])}
            if not obj.get('event_id') and not obj.get('operation_id'):
                listed = listed_events(obj)
                if listed:
                    # A row built from several events holds copies of their numbers (see identities).
                    ctx['event_ids'] = listed
        reverse = {v: k for k, v in self.aliases.items()}
        return {k: tuple(reverse.get(i, i) for i in v) if k == 'event_ids' else reverse.get(v, v)
                for k, v in ctx.items()}

    def scoped(self, e, ctx):
        oid = e.get('scope', {}).get('operation_id')
        if oid is not None:
            # One operation's request never reaches a record known to be another operation or an event.
            if 'operation_id' in ctx:
                return ctx['operation_id'] == oid
            if 'event_id' in ctx:
                return False
        elif 'event_id' in e.get('scope', {}) and ('operation_id' in ctx or 'record_id' in ctx) \
                and 'event_id' not in ctx:
            # Likewise one event's request never reaches an operation's own record, or an operation record.
            return False
        return all(key not in ctx or ctx[key] == value for key, value in self.scopes[e['id']].items())

    def operation_index(self):
        """Removed operation identifiers, a pattern finding them inside text, and their keys per source."""
        # Both sets only grow, so their sizes say when the index must be rebuilt.
        state = (len(self.removed_ids), len(self.operations))
        if self._operation_index is None or self._operation_index[0] != state:
            sources = set(self.operations.values())
            removed = [i for i in self.removed_ids if i in self.operations or i.split(':', 1)[0] in sources]
            # Case-insensitive; a dot may follow (a file extension), another key character may not.
            pattern = (re.compile(r'(?<![\w.:-])(?:' + '|'.join(re.escape(i) for i in sorted(removed, key=len, reverse=True))
                                  + r')(?![\w:-])', re.I) if removed else None)
            keys = {}
            for i in removed:
                sid, key = i.split(':', 1)
                keys.setdefault(sid, set()).add(key)
            self._operation_index = (state, pattern, keys)
        return self._operation_index[1], self._operation_index[2]

    def operation_hits(self, text):
        """Removed operation identifiers in text, as written, URL-encoded or in file-name encoding."""
        pattern, _ = self.operation_index()
        if pattern is None or not text:
            return set()
        from urllib.parse import unquote
        variants = {text}
        if '%' in text:
            variants.add(unquote(text))
        try:
            if '~' in text:
                variants.add(re.sub(r'(?:~[0-9A-Fa-f]{2})+',
                                    lambda m: bytes.fromhex(m.group(0).replace('~', '')).decode(), text))
        except (ValueError, UnicodeError):
            pass
        return {m.group(0) for t in variants for m in pattern.finditer(t)}

    def operation_key_removed(self, value, ctx):
        # Inside a source's own payload an operation can be named by its source key alone.
        _, keys = self.operation_index()
        return isinstance(value, str) and value in keys.get(ctx.get('source_id'), ())

    def entries_for(self, oids):
        return {entry for oid in oids for entry in self.removed_by.get(oid, ())} or {'operation'}

    def withdraw(self, eid, oid, entry_ids, ctx):
        """Withdraw the record a backstop hit was found in, everywhere it is carried.

        A hit for a request scoped to one operation withdraws that operation, never an event it lists. Any other
        hit inside an event nested in an operation's record withdraws that nested object only.
        """
        nested = bool(eid and ctx.get('operation_id'))
        for entry_id in entry_ids:
            entry = self.by_id.get(entry_id)
            if entry is None or entry['kind'] == 'record':
                continue
            target = entry.get('scope', {}).get('operation_id') or (None if nested else eid or oid)
            if target:
                self.remove_id(target, [entry_id])

    def field_scoped(self, e, ctx):
        # A field request with a scope removes the field only from a record known to be the one it names: an
        # operation's own record, or a record whose event and source are the ones named. An object that names no
        # record keeps its keys; the removed text is still replaced in it.
        scope = e.get('scope', {})
        if not self.scoped(e, ctx):
            return False
        if 'operation_id' in scope:
            return ctx.get('operation_id') == scope['operation_id']
        return all(ctx.get(key) == value for key, value in scope.items())

    @staticmethod
    def events_of(ctx):
        """The events a context is a record of: its own, or the ones a derived row lists."""
        return (ctx['event_id'],) if ctx.get('event_id') else tuple(ctx.get('event_ids', ()))

    def identities(self, ctx):
        """The records whose removed numbers a context may hold copies of: an event's (each one a derived row
        lists), an operation's, or both for an event listed in an operation's record; an operation record's own
        (its record_id: a record tied to an operation is a record of its own, never a copy of the operation's)."""
        if ctx.get('record_id') and not ctx.get('event_id'):
            return (f"record_id:{ctx['record_id']}",)
        return tuple([f'event_id:{i}' for i in self.events_of(ctx)]
                     + ([f"operation_id:{ctx['operation_id']}"] if ctx.get('operation_id') else []))

    @staticmethod
    def owner(ctx):
        """The one record a field is removed from: an event's own record, an operation record's own, else an
        operation's own. A row built from several events owns nothing: its numbers are no event's."""
        if ctx.get('event_id'):
            return (f"event_id:{ctx['event_id']}",)
        if ctx.get('record_id'):
            return (f"record_id:{ctx['record_id']}",)
        return (f"operation_id:{ctx['operation_id']}",) if ctx.get('operation_id') else ()

    def learn(self, e, value, ctx):
        """Remember the values a field request names, and for a number the record it was removed from."""
        own = self.owner(ctx)
        if holds_block(value):
            self.block_requests.add(e['id'])
        for item in named_values(value):
            self.learned[e['id']].add(str(item).strip())
            if isinstance(item, (int, float)):
                for record in own:
                    self.record_numbers[e['id']].setdefault(record, set()).add(str(item))
                    self.record_values[e['id']].setdefault(record, set()).add(exact_number(item))
                continue
            item = str(item).strip()                  # blanks around a value are not part of it
            if not any(ch.isalnum() for ch in item):
                continue
            if NUMERAL.fullmatch(item):
                # A number the source wrote as text is a number: looked for in its own record, whole.
                for record in own:
                    self.record_numbers[e['id']].setdefault(record, set()).add(item)
                    self.record_values[e['id']].setdefault(record, set()).add(exact_number(item))
                continue
            self.field_texts[e['id']].add(item)

    def record_pattern(self, e, own):
        """Finds, in a text value of the same record, the numbers a field request removed from it."""
        numbers = set()
        for record in own:
            numbers |= self.record_numbers[e['id']].get(record, set())
        if not numbers:
            return None
        return re.compile('|'.join(whole_number(n) for n in sorted(numbers, key=lambda n: (-len(n), n))))

    def number_request(self, number, ctx):
        """The field request that removed this number from the record it stands in, if one did."""
        own = self.identities(ctx)
        if not own:
            return None
        exact = exact_number(number)
        for e in self.entries:
            # A number is kept per record only where the request removed it, so finding it there is the reach.
            if e['kind'] == 'field' and any(
                    exact in self.record_values[e['id']].get(record, ()) for record in own):
                return e
        return None

    def field(self, e, path, key):
        equal = (lambda a, b: a == b) if e.get('case_sensitive') else (lambda a, b: a.casefold() == b.casefold())
        targets = [e['match']]
        if e.get('scope', {}).get('operation_id'):
            # Half a point is wrong: naming lat or lon on one operation removes both.
            head, dot, last = e['match'].rpartition('.')
            pair = {'lat': 'lon', 'lon': 'lat'}.get(last if e.get('case_sensitive') else last.casefold())
            if pair:
                targets.append(head + dot + pair)
        return any(equal(target, key) or equal(target, path) or equal('.' + target, path[-len(target)-1:])
                   for target in targets)

    @staticmethod
    def operation_text(obj):
        # An operation's releases name other records; they are not its source text.
        return {k: v for k, v in obj.items() if k != 'releases'}

    @staticmethod
    def event_text(obj):
        # A record's link to a listed operation names another record; it is not the record's source text.
        return {k: v for k, v in obj.items() if k != LINK} if isinstance(obj, dict) else obj

    def changes(self, obj):
        """True when the requests would change this object as the export's last pass reads it, or remove it. A probe:
        a copy is walked; nothing is registered or learned, and no identifier is withdrawn."""
        if not self.entries:
            return False
        import copy
        out = self._walk(copy.deepcopy(obj), {}, records=False)
        return out is DROP or out is WITHDRAW or out is ABSENT or out != obj

    def as_published(self, obj):
        """The object as the export's last pass would leave it, or None when the requests remove it whole. A probe, as
        changes() is: a copy is walked; nothing is registered or learned, and no identifier is withdrawn."""
        if not self.entries:
            return obj
        import copy
        out = self._walk(copy.deepcopy(obj), {}, records=False)
        return None if out is DROP or out is WITHDRAW or out is ABSENT else out

    def register(self, obj, *, records=True):
        """Learn identities and removed field values before any derived payload is written."""
        if not self.entries:
            return
        def identities(value):
            if isinstance(value, dict):
                if value.get('event_id') and value.get('source_id'):
                    self.sources[str(value['event_id'])] = str(value['source_id'])
                elif value.get('operation_id'):
                    oid = str(value['operation_id'])
                    self.operations[oid] = str(value.get('source_id') or oid.split(':', 1)[0])
                for child in value.values():
                    identities(child)
            elif isinstance(value, list):
                for child in value:
                    identities(child)
        identities(obj)

        def visit(value, ctx, path=''):
            ctx = self.context(value, ctx, path.rsplit('.', 1)[-1] if path else None)
            if isinstance(value, dict):
                for e in self.entries:
                    if (records and e['kind'] == 'record' and self.scoped(e, ctx) and value.get('event_id')
                            and 'operation_id' not in e.get('scope', {})):
                        # Only source records carry source_record_id. Status reasons
                        # carry event_id too, but their generated text is not input.
                        target = self.event_text(value) if 'source_record_id' in value else str(value['event_id'])
                        if (self.matches(e, target) if isinstance(target, dict)
                                else self.patterns[e['id']].fullmatch(target)):
                            self.remove_id(str(value['event_id']), [e['id']])
                    elif (records and e['kind'] == 'record' and self.scoped(e, ctx) and value.get('operation_id')
                            and not value.get('event_id') and 'event_id' not in e.get('scope', {})):
                        # As for events: literal text selects an operation's source record (it carries
                        # source_key); any other copy is selected by its whole identifier only.
                        oid = str(value['operation_id'])
                        target = self.operation_text(value) if 'source_key' in value else oid
                        if (self.matches(e, target) if isinstance(target, dict)
                                else self.patterns[e['id']].fullmatch(target)):
                            self.remove_id(oid, [e['id']])
                for k, v in value.items():
                    p = f'{path}.{k}' if path else str(k)
                    for e in self.entries:
                        if e['kind'] == 'field' and self.field_scoped(e, ctx) and self.field(e, p, str(k)):
                            self.learn(e, v, ctx)
                    visit(v, ctx, p)
            elif isinstance(value, list):
                for v in value:
                    visit(v, ctx, path)
        visit(obj, {})
        self.register_identifiers(obj)

    def register_identifiers(self, obj, ctx=None, key=None):
        ctx = self.context(obj, ctx or {}, key)
        if isinstance(obj, dict):
            eid = obj.get('event_id')
            if eid:
                self.sources.setdefault(str(eid), str(obj.get('source_id') or str(eid).split(':', 1)[0]))
            if eid and self.text(str(eid), ctx) != eid:
                sid = str(obj.get('source_id') or str(eid).split(':', 1)[0])
                if self.text(sid, ctx) != sid:
                    self.add_alias(sid, self.safe_id(sid), ctx)
                rid = self.safe_id(str(eid))
                self.add_alias(str(eid), self.reference(sid, ctx) + ':' + rid, ctx)
            for key, value in obj.items():
                if key in ('id', 'slug', 'key', 'source_id', 'discharger_id', 'water_slug', 'outfall_id') and isinstance(value, str):
                    if self.text(value, ctx) != value:
                        self.add_alias(value, self.safe_id(value), ctx)
                self.register_identifiers(value, ctx, key)
        elif isinstance(obj, list):
            for value in obj:
                self.register_identifiers(value, ctx)

    def safe_id(self, value):
        # No source text appears in an opaque replacement, including the filename.
        for salt in range(1000):
            candidate = 'r' + hashlib.sha256(f'{salt}:{value}'.encode()).hexdigest()[:32]
            if not self.text(candidate, {}, check=True):
                return candidate
        raise ValueError('no replacement identifier satisfies requested removals')

    def add_alias(self, old, new, ctx):
        # A shared source/operator identifier can have different request scopes.
        scopes = {tuple(sorted(self.scopes[e['id']].items())) for e in self.entries
                  if all(ctx.get(k) == v for k, v in self.scopes[e['id']].items())
                  and self.text(old, ctx, entries=[e]) != old}
        if scopes:
            self.aliases.setdefault(old, new)
            self.alias_scopes.setdefault(old, set()).update(scopes)

    def alias_applies(self, old, ctx):
        return any(all(ctx.get(k) == v for k, v in scope)
                   for scope in self.alias_scopes.get(old, ()))

    def reference(self, value, ctx=None):
        ctx = ctx or {}
        if value in self.path_aliases:
            return self.path_aliases[value]
        if value in self.aliases:
            identity_ctx = self.context({'event_id': value}, ctx) if value in self.sources else ctx
            if self.alias_applies(value, identity_ctx):
                return self.aliases[value]
        from export.build import event_file_name
        for old, new in self.aliases.items():
            if old in self.sources and self.alias_applies(old, self.context({'event_id': old}, {})):
                value = value.replace(event_file_name(old), event_file_name(new))
        return value

    def matches(self, e, obj):
        rx = self.patterns[e['id']]
        # Event identifiers are complete identities, not prefixes of other IDs.
        match = rx.fullmatch if e['kind'] == 'record' and re.fullmatch(r'[^\s:]+:[^\s]+', e['match']) else rx.search
        return any(match(s) for s in strings(obj))

    def text(self, value, ctx, check=False, entries=None, key=False):
        """Replace requested text in one string (check: name the first request that still matches it).

        key: the string is a key name. Keys are a record's structure: a removed number is looked for in values
        only, and a value a field request names renames a key only when the key is that value.

        A text request is a literal: found anywhere, inside words too. A value a field request names is found
        where it stands as a whole word or phrase.
        """
        own = () if key else self.identities(ctx)
        for e in self.entries if entries is None else entries:
            if e['kind'] == 'record':
                continue
            flags = 0 if e.get('case_sensitive') else re.I
            if not self.scoped(e, ctx):
                patterns = []
            elif e['kind'] == 'text':
                patterns = [self.patterns[e['id']]]
            elif key:
                # The key is the value: the whole key matches it, under the same case rule as in a value.
                patterns = [rx for rx in (re.compile(re.escape(s), flags) for s in self.field_texts.get(e['id'], ()))
                            if rx.fullmatch(value)][:1]
            else:
                patterns = [re.compile(whole_phrase(s), flags)
                            for s in sorted(self.field_texts.get(e['id'], ()), key=len, reverse=True) if s]
            for rx in patterns:
                if rx.search(value):
                    if check:
                        return e['id']
                    value = rx.sub(lambda m: e.get('replacement', REMOVED), value)
            # A removed number is kept per record, so it is looked for wherever that record's copies stand.
            rx = self.record_pattern(e, own) if e['kind'] == 'field' and own else None
            if rx is not None and rx.search(value):
                if check:
                    return e['id']
                value = rx.sub(lambda m: e.get('replacement', REMOVED), value)
        return None if check else value

    def apply(self, obj):
        if not self.entries and not self.removed_ids:
            return obj
        result = self._walk(obj, {})
        return None if result is DROP or result is ABSENT else result

    def _walk(self, obj, ctx, path='', check=False, hits=None, records=True, cells=False, compact=False):
        ctx = self.context(obj, ctx, path.rsplit('.', 1)[-1] if path else None)
        if isinstance(obj, dict):
            feature = obj.get('type') == 'Feature' and isinstance(obj.get('properties'), dict)
            if feature:
                ctx = self.context(obj['properties'], ctx)
            eid = str((obj['properties'] if feature else obj).get('event_id', ''))
            # a record's link to a listed operation names the operation; it is no operation's record
            link = path.rsplit('.', 1)[-1] in (LINK, *LINK_CELLS) and bool(ctx.get('event_id'))
            oid = '' if eid or link else str((obj['properties'] if feature else obj).get('operation_id') or '')
            # Cached event-derived registries/traces are indivisible inputs. Rebuilding
            # them from surviving events is preferable to retaining a copied name/count.
            provenance = (obj.get('_all_event_ids') or obj.get('event_ids') or obj.get('source_event_ids')
                          or (obj.get('events') if 'status' in obj or 'reason_short' in obj else []) or [])
            withdrawn = ({v for v in provenance if isinstance(v, str)} & self.removed_ids
                         if isinstance(provenance, list) else set())
            if withdrawn:
                if check:
                    for old in withdrawn:
                        hits.update(self.removed_by.get(old, ()))
                return DROP
            if eid in self.removed_ids:
                if check:
                    hits.update(self.removed_by.get(eid, ()))
                return DROP
            rid = '' if eid or link or feature else str(obj.get('record_id') or '')
            if rid and RECORD_ID.fullmatch(rid) and rid in self.removed_ids:
                # An operation record a request names goes whole, wherever it stands.
                if check:
                    hits.update(self.removed_by.get(rid, ()))
                return DROP
            for e in self.entries:
                if e['kind'] == 'record' and self.scoped(e, ctx) and eid and 'operation_id' not in e.get('scope', {}):
                    # Published derivations are withdrawn by identity only. Source
                    # text selects records during the input registration pass.
                    if (self.patterns[e['id']].fullmatch(eid) or
                            (records and not check and eid not in self.sources
                             and self.matches(e, self.event_text(obj)))):
                        if check:
                            hits.add(e['id'])
                        if eid:
                            self.remove_id(eid, [e['id']])
                        return DROP
            if oid in self.removed_ids or (oid and self.operation_hits(oid) == {oid}):
                if check:
                    hits.update(self.removed_by.get(oid, ()))
                return DROP
            for e in self.entries:
                if e['kind'] == 'record' and self.scoped(e, ctx) and oid and 'event_id' not in e.get('scope', {}):
                    if (self.patterns[e['id']].fullmatch(oid) or
                            (records and not check and oid not in self.operations
                             and self.matches(e, self.operation_text(obj)))):
                        if check:
                            hits.add(e['id'])
                        self.remove_id(oid, [e['id']])
                        return DROP
            out = {}
            link_gone = False
            for k, v in obj.items():
                if (str(k) == LINK or str(k) in LINK_CELLS) and ctx.get('event_id'):
                    # A record's link to a listed operation: a request or a removed operation that would change it
                    # takes the whole link away (both CSV cells) and leaves the record and its row.
                    p = f'{path}.{k}' if path else str(k)
                    link_hits = set()
                    value = self._walk(v, ctx, p, check, link_hits, records, compact=compact)
                    request = next((e for e in self.entries if e['kind'] == 'field' and self.field_scoped(e, ctx)
                                    and self.field(e, p, str(k))), None)
                    key_hit = self.text(str(k), ctx, check=True, key=True)
                    if (value is DROP or value is WITHDRAW or value is ABSENT or value != v or link_hits or request
                            or key_hit):
                        if check:
                            hits.update(link_hits | ({request['id']} if request else set())
                                        | ({key_hit} if key_hit else set()) or {LINK})
                        link_gone = True
                        continue
                    out[k] = value
                    continue
                if k == 'source_record_id' and self.reference(eid, ctx) != eid:
                    v = self.reference(eid, ctx).split(':', 1)[-1]
                if str(k) in self.removed_ids:
                    if check:
                        hits.update(self.removed_by.get(str(k), ()))
                    continue
                named = self.operation_hits(str(k))
                if named or self.operation_key_removed(str(k), ctx):
                    # A key naming a removed operation (or its source key in its source's payload) goes.
                    if check:
                        hits.update(self.entries_for(named or {f"{ctx.get('source_id')}:{k}"}))
                    continue
                p = f'{path}.{k}' if path else str(k)
                request = next((e for e in self.entries if e['kind'] == 'field' and self.field_scoped(e, ctx)
                                and self.field(e, p, str(k))), None)
                if (request and check and ((cells and v == '') or (compact and v is None))
                        and not self.text(str(k), ctx, check=True, key=True)):
                    # A cell left empty in a column kept for other rows (a CSV cell, a null in the compact index)
                    # holds nothing to withdraw.
                    continue
                hit = request['id'] if request else self.text(str(k), ctx, check=True, key=True)
                if hit:
                    if check:
                        hits.add(hit)
                        self.withdraw(eid, oid, [hit], ctx)
                        return DROP
                    if request:
                        continue
                new_key = self.text(self.reference(str(k), ctx), ctx, key=True)
                child_hits = set() if check else None
                value = self._walk(v, ctx, p, check, child_hits, records, compact=compact)
                if check:
                    hits.update(child_hits)
                if check and child_hits and (eid or feature or (oid and any(
                        h in self.by_id and self.by_id[h]['kind'] != 'record' and self.scoped(self.by_id[h], ctx)
                        for h in child_hits))):
                    # An operation goes for a hit of a request that reaches it, not for one scoped to an event
                    # nested inside it.
                    self.withdraw(eid, oid, child_hits, ctx)
                    return DROP
                if value is WITHDRAW:
                    # An object holding a value that names a removed operation goes whole, never left
                    # published without the identifier.
                    return DROP
                if value is ABSENT:
                    continue
                if value is DROP:
                    # A remaining scalar match removes its containing record.
                    if check and not isinstance(v, (dict, list)):
                        self.withdraw(eid, oid, hits, ctx)
                        return DROP
                    continue
                out[new_key] = value
            if link_gone:
                # the link goes whole: the record's listed_operation and both CSV cells
                for key in (LINK, *LINK_CELLS):
                    out.pop(key, None)
            for key in ('events', 'records', 'rows', 'waters', 'dischargers', 'outfalls', 'features', 'operations'):
                if (isinstance(obj.get(key), (list, dict)) and key in out and 'count' in out
                        and obj.get('count') == len(obj[key])):
                    out['count'] = len(out[key])
                    if key == 'records' and len(out[key]) != len(obj[key]) and isinstance(out.get('meta'), dict):
                        # Ingest-time counts summarize the unfiltered input. Preserve source
                        # provenance and runtime flags, but never publish stale aggregates.
                        for aggregate in ('left_out', 'listed_without_status', 'left_out_note'):
                            out['meta'].pop(aggregate, None)
                    break
            return out
        if isinstance(obj, list):
            # A history interval is one record; a list of event references is a collection.
            interval = 'intervals' in path.split('.') and len(obj) >= 5 and isinstance(obj[4], str)
            if interval:
                if obj[4] in self.removed_ids:
                    if check:
                        hits.update(self.removed_by.get(obj[4], ()))
                    return DROP
                ctx = self.context({'event_id': obj[4]}, ctx)
            if not interval and obj:
                scalars = [v for v in obj if isinstance(v, str)]
                named = set().union(*(self.operation_hits(v) for v in scalars)) if scalars else set()
                keyed = {v for v in scalars if self.operation_key_removed(v, ctx)}
                if named or keyed:
                    # A list holding a removed operation's identifier goes whole. Only a list of event
                    # identifiers loses just the removed event, below.
                    if check:
                        hits.update(self.entries_for(named or {f"{ctx.get('source_id')}:{v}" for v in keyed}))
                    return DROP
            out = []
            for v in obj:
                value = self._walk(v, ctx, path, check, hits, records, compact=compact)
                if value is ABSENT:
                    # A list keeps its places: the removed number leaves an empty one.
                    out.append(None)
                    continue
                if value is DROP and interval:
                    return DROP
                if value is not DROP and value is not WITHDRAW:
                    out.append(value)
            return out
        if isinstance(obj, (str, int, float)) and not isinstance(obj, bool):
            original = obj
            obj = str(obj)
            named = self.operation_hits(obj) if isinstance(original, str) else set()
            if obj in self.removed_ids and not named:
                if check:
                    hits.update(self.removed_by.get(obj, ()))
                return DROP
            if named or (isinstance(original, str) and path.rsplit('.', 1)[-1] in ('source_key', 'key')
                         and self.operation_key_removed(obj, ctx)):
                if check:
                    hits.update(self.entries_for(named or {obj}))
                return WITHDRAW
            if not isinstance(original, str):
                # A number is whole: a field request removes it, with its key, only where it equals a number that
                # request removed from the same record; it never rewrites part of a number or puts text where a
                # number stood. A text request reads its digits.
                request = self.number_request(original, ctx)
                if check:
                    hit = request['id'] if request else self.text(obj, ctx, check=True, entries=self.text_entries)
                    if hit:
                        hits.add(hit)
                        return DROP
                    return original
                if request:
                    return ABSENT
                # A number is no identifier: it is never exchanged for an identifier's replacement. Where a text
                # request rewrites its digits the result is text, and every request reads it.
                out = self.text(obj, ctx, entries=self.text_entries)
                return original if out == obj else self.text(out, ctx)
            # A compact index names its columns in `fields`: each name there is a key, as it is in every row.
            column = compact and path == 'fields'
            if check:
                hit = self.text(obj, ctx, check=True, key=column)
                if hit:
                    hits.add(hit)
                    return DROP
                return original
            out = self.text(self.reference(obj, ctx), ctx, key=column)
            return original if out == obj else out
        return obj

    def _files(self, root):
        return sorted(p for p in Path(root).rglob('*') if p.is_file())

    def identifier_hits(self, text):
        # Identifiers are tokens: withdrawing a:1 must not withdraw a:10.
        token = r"[\w.:/~%+-]"
        found = {entry for eid in self.removed_ids
                 if re.search(rf"(?<!{token}){re.escape(eid)}(?!{token})", text)
                 for entry in self.removed_by.get(eid, ())}
        named = self.operation_hits(text)
        return found | (self.entries_for(named) if named else set())

    def _file(self, path, check=False):
        """Decode JSON/GeoJSON and CSV; other payloads are conservatively a single record."""
        hits = set()
        data = path.read_bytes()
        try:
            text = data.decode('utf-8-sig')
        except UnicodeError:
            # Unknown binary payloads containing a requested literal cannot be published.
            hits = {e['id'] for e in self.entries if e['kind'] == 'text'
                    and self.patterns[e['id']].search(data.decode('latin-1'))}
            hits.update(self.identifier_hits(data.decode('latin-1')))
            # A value a field request names is looked for as in text: whole, under the request's case rule.
            readable = data.decode('utf-8', 'replace')
            hits.update(e['id'] for e in self.entries if e['kind'] == 'field' and any(
                re.search(whole_phrase(value), readable, 0 if e.get('case_sensitive') else re.I)
                for value in self.field_texts[e['id']]))
            return (None if hits else data), hits
        try:
            if path.suffix.lower() in ('.json', '.geojson'):
                obj = json.loads(text)
                # Compact events index rows need their named columns for field and scope rules.
                compact = isinstance(obj, dict) and isinstance(obj.get('fields'), list) and isinstance(obj.get('rows'), list)
                if compact:
                    obj['rows'] = [dict(zip(obj['fields'], r)) for r in obj['rows']]
                # In a compact index the walk reads each name in `fields` as a key (see _walk).
                out = self._walk(obj, {}, check=check, hits=hits, records=False, compact=compact)
                if out is DROP or out is WITHDRAW or out is ABSENT:
                    return None, hits
                if compact:
                    if not isinstance(out.get('fields'), list) or not isinstance(out.get('rows'), list):
                        # A request renamed or removed the index's own frame: nothing publishable is left of it.
                        raise ValueError('compact index lost its frame')
                    out['fields'] = [k for k in out['fields'] if not any(
                        e['kind'] == 'field' and not e.get('scope') and self.field(e, k, k)
                        for e in self.entries)]
                    out['rows'] = [[r.get(k) for k in out['fields']] for r in out['rows']]
                    out['count'] = len(out['rows'])
                result = json.dumps(out, ensure_ascii=False, separators=(',', ':')).encode()
            elif path.suffix.lower() == '.csv':
                reader = csv.DictReader(io.StringIO(text))
                rows = []
                for row in reader:
                    out = self._walk(row, {}, check=check, hits=hits, records=False, cells=True)
                    if out is not DROP:
                        rows.append(out)
                buf = io.StringIO(newline='')
                fields = [k for k in reader.fieldnames or [] if not any(
                    e['kind'] == 'field' and not e.get('scope') and self.field(e, k, k)
                    for e in self.entries)]
                if check:
                    # A header is published even where no row stands under it.
                    hits.update(h for h in (self.text(k, {}, check=True, key=True) for k in fields) if h)
                fields = [self.text(k, {}, key=True) for k in fields]
                writer = csv.DictWriter(buf, fieldnames=fields, extrasaction='ignore')
                writer.writeheader()
                writer.writerows(rows)
                result = buf.getvalue().encode()
            else:
                decoded = html.unescape(text)
                hits.update(self.identifier_hits(decoded))
                if check:
                    hit = self.text(decoded, {}, check=True)
                    if hit:
                        hits.add(hit)
                if hits:
                    return None, hits
                out = self._walk(text, {}, check=check, hits=hits, records=False)
                result = None if out is DROP or out is WITHDRAW else out.encode()
        except (ValueError, TypeError):
            raise ValueError('unreadable export payload during removal check') from None
        return result, hits

    def publish(self, root):
        if not self.entries and not self.removed_ids:
            return
        # The shape is checked as the exporter wrote it, before any request changes it.
        self.check_operations_contract(root)
        # Learn ALL field values before mutating any payload (including new enrichment).
        for path in self._files(root):
            if path.suffix.lower() in ('.json', '.geojson'):
                self.register(json.loads(path.read_text()), records=False)
            elif path.suffix.lower() == '.csv':
                self.register(list(csv.DictReader(io.StringIO(path.read_text()))), records=False)
        self.rename_files(root)
        for path in self._files(root):
            result, _ = self._file(path)
            if result is None:
                self.empty_file(path)
            else:
                path.write_bytes(result)

    def rename_files(self, root):
        from export.build import event_id_from_file
        root = Path(root)
        for path in self._files(root):
            relative = path.relative_to(root).as_posix()
            if self.operation_hits(str(Path(relative).with_suffix(''))) or self.operation_hits(relative):
                # A file of any type named for a removed operation is retired.
                self.retired_files.add(relative)
                path.unlink()
                continue
            try:
                eid = event_id_from_file(path.name) if path.suffix == '.json' else None
            except (ValueError, UnicodeError):
                eid = None
            if eid in self.removed_ids:
                self.retired_files.add(relative)
                path.unlink()
                continue
            ctx = self.context({'event_id': eid}, {}) if eid else {}
            if eid and self.text(eid, ctx, check=True):
                self.register_identifiers({'event_id': eid, 'source_id': eid.split(':', 1)[0]})
            target = self.reference(relative, ctx)
            if self.text(target, ctx, check=True):
                # Non-event paths can also contain requested text. Preserve extension,
                # use a safe opaque basename, and rewrite all links in the same pass.
                target = str(Path(target).with_name(self.safe_id(relative) + path.suffix))
                if self.text(target, ctx, check=True):
                    target = self.safe_id(relative)
                self.path_aliases[relative] = target
            if target != relative:
                self.retired_files.add(relative)
                dest = root / target
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    raise ValueError('requested removal filename collision')
                path.rename(dest)

    def save_deletions(self, path):
        from export.build import event_file_name
        # Operations are published in per-state files whose names never hold an operation id.
        self.retired_files.update('events/' + event_file_name(eid) for eid in self.removed_ids
                                  if eid not in self.operations)
        self.retired_files.update('events/' + event_file_name(eid) for eid in self.aliases if ':' in eid)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Retain retry work across exports. This manifest is never in out/ or a release.
        previous = json.loads(path.read_text()) if path.exists() else []
        import os
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(sorted(set(previous) | self.retired_files), f)

    @staticmethod
    def empty_file(path):
        # Uploaders replace existing object keys. Keeping an empty payload ensures a
        # removed standalone record cannot survive remotely as an older object.
        path.write_bytes(b'null\n' if path.suffix.lower() in ('.json', '.geojson') else b'')

    def enforce(self, root):
        """Final check: remove any record still matching; warn with file and entry id only.

        The second pass removes references/copies of records rejected by the first,
        including copies in files visited earlier. No request contents are logged.
        """
        if not self.entries:
            # With no request there is nothing to withdraw and no output is read.
            return 0
        self.check_operations_contract(root)
        for entry_id in sorted(self.block_requests):
            # Said every time: nobody should take a block request for more than it is.
            print(f'::warning::requested removal: entry {entry_id} names a nested object; it is removed whole and '
                  'nothing inside it is looked for elsewhere')
        count = 0
        # Filenames are publication too, including URL-encoded event identifiers.
        before = len(self.retired_files)
        self.rename_files(root)
        count += len(self.retired_files) - before
        for path in self._files(root):
            result, hits = self._file(path, check=True)
            if hits:
                count += 1
                filename = path.relative_to(root).as_posix()
                for request in self.entries:
                    filename = self.patterns[request['id']].sub('[removed]', filename)
                    held = set(self.field_texts.get(request['id'], ())) | self.learned.get(request['id'], set())
                    for values in self.record_numbers.get(request['id'], {}).values():
                        held |= values
                    for value in sorted((v for v in held if v), key=lambda v: (-len(v), v)):
                        filename = re.sub(re.escape(value), '[removed]', filename, flags=re.I)
                for entry_id in sorted(hits):
                    print(f'::warning::requested removal: {filename} entry {entry_id}')
                if result is None:
                    self.empty_file(path)
                else:
                    path.write_bytes(result)
        if count:
            self.publish(root)
        # A replacement may itself match a request. Never publish such residuals.
        for path in self._files(root):
            _, hits = self._file(path, check=True)
            from export.build import event_id_from_file
            try:
                eid = event_id_from_file(path.name) if path.suffix == '.json' else None
            except (ValueError, UnicodeError):
                eid = None
            ctx = self.context({'event_id': eid}, {}) if eid else {}
            if hits or self.text(path.relative_to(root).as_posix(), ctx, check=True):
                raise ValueError('requested removal remains after publication check')
        self.check_operations_contract(root)
        return count

    def check_operations_contract(self, root):
        """Every payload under operations/ and operation-records/ has a published shape this code can filter, or the
        export stops."""
        from export.operation_counts import CONTRACT_FAILURE, check_operations_shape
        from export.operation_records import FOLDER, check_records_shape
        root = Path(root)
        for path in self._files(root / FOLDER):
            relative = path.relative_to(root).as_posix()
            try:
                payload = json.loads(path.read_text(encoding='utf-8')) if path.suffix == '.json' else ...
            except (ValueError, UnicodeError):
                raise ValueError(CONTRACT_FAILURE) from None
            if payload is ...:
                raise ValueError(CONTRACT_FAILURE)
            check_records_shape(relative, payload)
        for path in self._files(root / 'operations'):
            relative = path.relative_to(root).as_posix()
            try:
                payload = json.loads(path.read_text(encoding='utf-8')) if path.suffix == '.json' else ...
            except (ValueError, UnicodeError):
                raise ValueError(CONTRACT_FAILURE) from None
            if payload is ...:
                raise ValueError(CONTRACT_FAILURE)
            check_operations_shape(relative, payload)
