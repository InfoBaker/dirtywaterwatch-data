"""Private, explicit removal requests. No heuristics, name lists, or entry logging.

Text matches are literal substrings (case insensitive unless case_sensitive is true).
Field matches are dotted paths or bare keys. Record matches are literal source text
or identifiers on inputs; derived outputs use removed identities only. Scopes use source_id and/or event_id; unknown provenance is treated
conservatively so a derived quote cannot escape a request. Known other records stay.

A feeding operation's record is identified by its operation_id (<source_id>:<source key>) as an event's is by its
event_id. A scope may name one operation_id (with source_id, which must agree); it reaches that operation's record,
copies nested inside it, and copies with no identity, never an event's record or another operation's. A field request
so scoped removes the field from that operation's own record only, and names lat and lon together (a point is whole
or absent). A removed operation's identifier anywhere else, in any letter case (a value, a list, a key, a string, a
file name), or its source key inside its own source's payload, withdraws what holds it whole; the last check fails if
one remains. Payloads under operations/ must have the published shape (export/operation_counts.py) or the export stops.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import hashlib
from pathlib import Path

from common import DATA_DIR

DEFAULT_PATH = DATA_DIR / 'private' / 'removal-list.json'
REMOVED = '[removed on request]'
DROP = object()
# A scalar that names a removed operation: the row or unidentified object holding it goes with it.
WITHDRAW = object()
OPERATION_ID = re.compile(r'[^\s:]+:\S+')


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
        self.field_texts = {e['id']: set() for e in self.entries if e['kind'] == 'field'}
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

    def context(self, obj, inherited):
        ctx = dict(inherited)
        if isinstance(obj, dict):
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
            elif obj.get('operation_id'):
                ctx = {'operation_id': str(obj['operation_id'])}
                sid = obj.get('source_id') or self.operations.get(ctx['operation_id'])
                if not sid and ':' in ctx['operation_id']:
                    sid = ctx['operation_id'].split(':', 1)[0]
                if sid:
                    ctx['source_id'] = str(sid)
            elif obj.get('source_id'):
                if not (inherited.get('operation_id') and inherited.get('source_id') == str(obj['source_id'])):
                    # A nested object repeating its operation's source stays the operation's.
                    ctx = {'source_id': str(obj['source_id'])}
        reverse = {v: k for k, v in self.aliases.items()}
        return {k: reverse.get(v, v) for k, v in ctx.items()}

    def scoped(self, e, ctx):
        oid = e.get('scope', {}).get('operation_id')
        if oid is not None:
            # One operation's request never reaches a record known to be another operation or an event.
            if 'operation_id' in ctx:
                return ctx['operation_id'] == oid
            if 'event_id' in ctx:
                return False
        elif 'event_id' in e.get('scope', {}) and 'operation_id' in ctx and 'event_id' not in ctx:
            # Likewise one event's request never reaches an operation's own record.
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
        # A field request on one operation removes the field from that operation's own record only.
        oid = e.get('scope', {}).get('operation_id')
        return self.scoped(e, ctx) and (oid is None or ctx.get('operation_id') == oid)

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
            ctx = self.context(value, ctx)
            if isinstance(value, dict):
                for e in self.entries:
                    if (records and e['kind'] == 'record' and self.scoped(e, ctx) and value.get('event_id')
                            and 'operation_id' not in e.get('scope', {})):
                        # Only source records carry source_record_id. Status reasons
                        # carry event_id too, but their generated text is not input.
                        target = value if 'source_record_id' in value else str(value['event_id'])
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
                            self.field_texts[e['id']].update(s for s in strings(v) if s)
                    visit(v, ctx, p)
            elif isinstance(value, list):
                for v in value:
                    visit(v, ctx, path)
        visit(obj, {})
        self.register_identifiers(obj)

    def register_identifiers(self, obj, ctx=None):
        ctx = self.context(obj, ctx or {})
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
                self.register_identifiers(value, ctx)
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

    def text(self, value, ctx, check=False, entries=None):
        for e in self.entries if entries is None else entries:
            if not self.scoped(e, ctx):
                continue
            if e['kind'] == 'record':
                continue
            patterns = ([self.patterns[e['id']]] if e['kind'] == 'text' else
                        [re.compile(re.escape(s), 0 if e.get('case_sensitive') else re.I)
                         for s in sorted(self.field_texts.get(e['id'], ()), key=len, reverse=True) if s])
            for rx in patterns:
                if rx.search(value):
                    if check:
                        return e['id']
                    value = rx.sub(lambda m: e.get('replacement', REMOVED), value)
        return None if check else value

    def apply(self, obj):
        if not self.entries and not self.removed_ids:
            return obj
        result = self._walk(obj, {})
        return None if result is DROP else result

    def _walk(self, obj, ctx, path='', check=False, hits=None, records=True, cells=False):
        ctx = self.context(obj, ctx)
        if isinstance(obj, dict):
            feature = obj.get('type') == 'Feature' and isinstance(obj.get('properties'), dict)
            if feature:
                ctx = self.context(obj['properties'], ctx)
            eid = str((obj['properties'] if feature else obj).get('event_id', ''))
            oid = '' if eid else str((obj['properties'] if feature else obj).get('operation_id') or '')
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
            for e in self.entries:
                if e['kind'] == 'record' and self.scoped(e, ctx) and eid and 'operation_id' not in e.get('scope', {}):
                    # Published derivations are withdrawn by identity only. Source
                    # text selects records during the input registration pass.
                    if (self.patterns[e['id']].fullmatch(eid) or
                            (records and not check and eid not in self.sources and self.matches(e, obj))):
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
            for k, v in obj.items():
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
                if request and check and cells and v == '' and not self.text(str(k), ctx, check=True):
                    # A CSV cell left empty in a column kept for other rows holds nothing to withdraw.
                    continue
                hit = request['id'] if request else self.text(str(k), ctx, check=True)
                if hit:
                    if check:
                        hits.add(hit)
                        self.withdraw(eid, oid, [hit], ctx)
                        return DROP
                    if request:
                        continue
                new_key = self.text(self.reference(str(k), ctx), ctx)
                child_hits = set() if check else None
                value = self._walk(v, ctx, p, check, child_hits, records)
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
                if value is DROP:
                    # A remaining scalar match removes its containing record.
                    if check and not isinstance(v, (dict, list)):
                        self.withdraw(eid, oid, hits, ctx)
                        return DROP
                    continue
                out[new_key] = value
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
                value = self._walk(v, ctx, path, check, hits, records)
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
            if check:
                hit = self.text(obj, ctx, check=True)
                if hit:
                    hits.add(hit)
                    return DROP
                return original
            out = self.text(self.reference(obj, ctx), ctx)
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
            hits.update(e['id'] for e in self.entries if e['kind'] == 'field'
                        and any(value.encode() in data for value in self.field_texts[e['id']]))
            return (None if hits else data), hits
        try:
            if path.suffix.lower() in ('.json', '.geojson'):
                obj = json.loads(text)
                # Compact events index rows need their named columns for field and scope rules.
                compact = isinstance(obj, dict) and isinstance(obj.get('fields'), list) and isinstance(obj.get('rows'), list)
                if compact:
                    obj['rows'] = [dict(zip(obj['fields'], r)) for r in obj['rows']]
                out = self._walk(obj, {}, check=check, hits=hits, records=False)
                if out is DROP or out is WITHDRAW:
                    return None, hits
                if compact:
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
                fields = [self.text(k, {}) for k in fields]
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
                    for value in self.field_texts.get(request['id'], ()):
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
        """Every payload under operations/ has a published shape this code can filter, or the export stops."""
        from export.operation_counts import CONTRACT_FAILURE, check_operations_shape
        root = Path(root)
        for path in self._files(root / 'operations'):
            relative = path.relative_to(root).as_posix()
            try:
                payload = json.loads(path.read_text(encoding='utf-8')) if path.suffix == '.json' else ...
            except (ValueError, UnicodeError):
                raise ValueError(CONTRACT_FAILURE) from None
            if payload is ...:
                raise ValueError(CONTRACT_FAILURE)
            check_operations_shape(relative, payload)
