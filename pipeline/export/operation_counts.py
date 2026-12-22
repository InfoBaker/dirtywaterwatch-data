"""Counts of feeding operations, recomputed from the records that remain after requested removals.

An exporter applies the removal requests to each `out/operations/<st>.json` payload and then calls
`recount_operations` once, so every count a payload states comes from the records it still holds. Before the files
are published, `check_operation_counts` fails the export when a stated count and the records disagree.

The counts:
- a state file's `count`: its operations;
- the index's `count_listed`: the state's operations, drawn or not;
- `count_not_in_force`: those whose normalised status is not_in_force;
- `count_drawn`: those in force or with no status stated, with both coordinates, from a source that is mapped
  (the exporter names the sources that are listed but not mapped, such as a stale list).
"""
from __future__ import annotations

import re
from numbers import Real

COUNT_KEYS = ('count_drawn', 'count_listed', 'count_not_in_force')
DRAWN_STATUSES = ('in_force', 'not_stated')


def _coordinate(value):
    return isinstance(value, Real) and not isinstance(value, bool)


def is_drawn(operation, unmapped_sources=frozenset()):
    """unmapped_sources: a set (callers below read any iterable into one set once)."""
    status = (operation.get('norm') or {}).get('status')
    return (status in DRAWN_STATUSES and _coordinate(operation.get('lat')) and _coordinate(operation.get('lon'))
            and operation.get('source_id') not in unmapped_sources)


def operation_counts(payload, unmapped_sources=()):
    """The index's three counts for one state's payload, from its records."""
    operations = (payload or {}).get('operations') or []
    unmapped_sources = frozenset(unmapped_sources)
    return {
        'count_drawn': sum(1 for o in operations if is_drawn(o, unmapped_sources)),
        'count_listed': len(operations),
        'count_not_in_force': sum(1 for o in operations if (o.get('norm') or {}).get('status') == 'not_in_force'),
    }


def recount_operations(payloads, index=None, unmapped_sources=()):
    """Set every stated count from the remaining records, in place.

    payloads: {state: state payload}; a payload emptied by a removal (None) counts as no operations.
    index: the `out/operations/index.json` mapping {state: {...}}, or None.
    """
    unmapped_sources = frozenset(unmapped_sources)
    for state, payload in payloads.items():
        if isinstance(payload, dict):
            payload['count'] = len(payload.get('operations') or [])
    if index is not None:
        for state, row in index.items():
            if isinstance(row, dict):
                row.update(operation_counts(payloads.get(state), unmapped_sources))
    return payloads, index


def check_operation_counts(payloads, index=None, unmapped_sources=()):
    """Raise ValueError when a stated count differs from the records (no record content in the message)."""
    unmapped_sources = frozenset(unmapped_sources)
    for state, payload in payloads.items():
        if isinstance(payload, dict) and payload.get('count') != len(payload.get('operations') or []):
            raise ValueError(f'operations count for {state} does not match its records')
    if index is not None:
        for state, row in index.items():
            expected = operation_counts(payloads.get(state), unmapped_sources)
            if not isinstance(row, dict) or any(row.get(k) != v for k, v in expected.items()):
                raise ValueError(f'operations index counts for {state} do not match the records')
        for state, payload in payloads.items():
            if state not in index and (payload or {}).get('operations'):
                raise ValueError(f'operations index has no counts for {state}')


# The published shape of operations/. Removal requests can be honoured only in a shape the removal code knows, so
# the removal check stops the export on anything else under operations/.
CONTRACT_FAILURE = 'operations payload outside the published shape'
STATE_FILE = re.compile(r'operations/([a-z]{2})\.json')
STATE_KEYS = {'state', 'sources', 'count', 'operations'}
INDEX_KEYS = {'count_drawn', 'count_listed', 'count_not_in_force', 'sources'}
OPERATION_KEYS = {'operation_id', 'source_key', 'operations'}


def _refuse():
    raise ValueError(CONTRACT_FAILURE)


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _holds_operation(value):
    """True when a value holds an operation's identity or a list of operations anywhere inside it."""
    if isinstance(value, dict):
        return bool(OPERATION_KEYS & set(value)) or any(_holds_operation(v) for v in value.values())
    if isinstance(value, list):
        return any(_holds_operation(v) for v in value)
    return False


def _sources(value):
    if not isinstance(value, list) or any(not isinstance(s, dict) for s in value) or _holds_operation(value):
        _refuse()


def check_operations_shape(relative, payload):
    """Raise ValueError(CONTRACT_FAILURE) unless the payload at this path under operations/ has its published shape.

    - operations/<st>.json: {state, sources, count, operations}; each operation an object carrying operation_id,
      source_id and source_key, with operation_id == source_id + ":" + source_key, and no copy of an operation
      (an object with operation_id or source_key, or a list of operations) nested inside it.
    - operations/index.json: per state {count_drawn, count_listed, count_not_in_force, sources[, box]} and no
      operation-level content.
    A payload emptied by a removal (null) passes. Any other file or shape fails.
    """
    if payload is None:
        return
    match = STATE_FILE.fullmatch(relative)
    if relative == 'operations/index.json':
        if not isinstance(payload, dict):
            _refuse()
        for state, row in payload.items():
            if (not re.fullmatch(r'[A-Za-z]{2}', str(state)) or not isinstance(row, dict)
                    or not INDEX_KEYS <= set(row) <= INDEX_KEYS | {'box'}
                    or not all(_count(row[k]) for k in INDEX_KEYS - {'sources'})
                    or _holds_operation(row.get('box'))):
                _refuse()
            _sources(row['sources'])
        return
    if not match or not isinstance(payload, dict) or set(payload) != STATE_KEYS:
        _refuse()
    if payload['state'] != match.group(1).upper() or not _count(payload['count']):
        _refuse()
    _sources(payload['sources'])
    if not isinstance(payload['operations'], list):
        _refuse()
    for operation in payload['operations']:
        if not isinstance(operation, dict):
            _refuse()
        oid, sid, key = (operation.get(k) for k in ('operation_id', 'source_id', 'source_key'))
        if not all(isinstance(v, str) and v for v in (oid, sid, key)) or oid != f'{sid}:{key}':
            _refuse()
        if any(_holds_operation(v) for v in operation.values()):
            _refuse()
