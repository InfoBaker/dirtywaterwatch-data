"""Counts of feeding operations, recomputed from the records that remain after requested removals.

An exporter applies the removal requests to each `out/operations/<st>.json` payload and then calls
`recount_operations` once, so every count a payload states comes from the records it still holds. Before the files
are published, `check_operation_counts` fails the export when a stated count and the records disagree.

The counts:
- a state file's `count`: its operations;
- the index's `count_listed`: the state's operations, drawn or not;
- `count_not_in_force`: those whose normalised status is not_in_force;
- `count_epa_unpermitted`: those that are EPA's records of an operation without a federal discharge permit (EPA's
  permit file's unpermitted facility records, marked by the reader: operations/us_epa_icis_cafo.py unpermitted);
- `count_drawn`: those in force, or with no status stated on a list that holds current permits only (its registry
  file says lists_only_current: true), on a list that gives no status (its registry file says gives_no_status:
  true) or as one of EPA's unpermitted facility records (they hold no permit, so "in force" does not apply: such a
  record is drawn like a listing whose list gives it no status), with both coordinates, from a source that is mapped
  (the exporter names each of these sets of sources; the unmapped ones are listed but not drawn, such as a stale
  list), and whose point is not marked outside its state's box (point_outside_box: listed and in the download with
  the point as the source gives it, never drawn).
- a source line's `count_outside_term`, only for a source whose records carry a term of ours (norm.term_basis: the
  Kansas Register): its records marked outside_term (export/operations.py mark_term), drawn never; absent otherwise.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from numbers import Real

COUNT_KEYS = ('count_drawn', 'count_listed', 'count_not_in_force', 'count_epa_unpermitted')
# not_stated only on a list of current permits or one with no status, or for EPA's unpermitted facility record
DRAWN_STATUSES = ('in_force', 'not_stated')


def epa_unpermitted(operation):
    """True for EPA's record of an operation without a federal discharge permit (the reader's mark: its link id,
    operations/us_epa_icis_cafo.py unpermitted)."""
    from operations.us_epa_icis_cafo import unpermitted
    return unpermitted(operation)


def _coordinate(value):
    return isinstance(value, Real) and not isinstance(value, bool)


def is_drawn(operation, unmapped_sources=frozenset(), current_sources=frozenset(), no_status_sources=frozenset()):
    """unmapped_sources, current_sources, no_status_sources: sets (callers below read any iterable into one set
    once). A record with no status stated is drawn on a list of current permits (current_sources) and on a list that
    gives no status (no_status_sources), and as EPA's unpermitted facility record (epa_unpermitted: it holds no
    permit, so the record's status is not stated and "in force" does not apply); on any other list it is listed and not
    drawn.

    A record whose point is marked outside its state's box (point_outside_box: the state's extent with its margin,
    operations/schema.py) is never drawn: such a point is not where the operation is (a longitude that lost its minus
    sign, a placeholder such as latitude 90, longitude 180), and the map would place a square in another state or on
    another continent. The record stays listed and in the download, with its point as the source gives it and the
    mark. Nor is a record marked outside_term (export/operations.py mark_term: a permit term of ours, from the state's
    rule, that does not run on the export's day): it stays listed with its last notice date."""
    status = (operation.get('norm') or {}).get('status')
    sid = operation.get('source_id')
    return ((status == 'in_force' or (status == 'not_stated' and (sid in current_sources or sid in no_status_sources
                                                                  or epa_unpermitted(operation))))
            and _coordinate(operation.get('lat')) and _coordinate(operation.get('lon'))
            and operation.get('point_outside_box') is not True
            and operation.get('outside_term') is not True
            and sid not in unmapped_sources)


def operation_counts(payload, unmapped_sources=(), current_sources=(), no_status_sources=()):
    """The index's four counts for one state's payload, from its records. count_not_in_force counts what a list
    says is not in force: never a record with no status, so 0 on a list that gives no status; count_epa_unpermitted
    counts EPA's unpermitted facility records (epa_unpermitted), drawn or not."""
    operations = (payload or {}).get('operations') or []
    unmapped_sources, current_sources = frozenset(unmapped_sources), frozenset(current_sources)
    no_status_sources = frozenset(no_status_sources)
    return {
        'count_drawn': sum(1 for o in operations if is_drawn(o, unmapped_sources, current_sources, no_status_sources)),
        'count_listed': len(operations),
        'count_not_in_force': sum(1 for o in operations if (o.get('norm') or {}).get('status') == 'not_in_force'),
        'count_epa_unpermitted': sum(1 for o in operations if isinstance(o, dict) and epa_unpermitted(o)),
    }


def outside_term_count(operations, source_id):
    """How many of a source's records are marked outside_term; None when none of its records carries a term of ours
    (norm.term_basis), so its source line carries no such count."""
    mine = [o for o in operations or [] if isinstance(o, dict) and o.get('source_id') == source_id]
    if not any(isinstance(o.get('norm'), dict) and 'term_basis' in o['norm'] for o in mine):
        return None
    return sum(1 for o in mine if o.get('outside_term') is True)


def _source_counts(sources, payload):
    """Each source line's count_outside_term from the payload's records, in place (taken out where None)."""
    operations = (payload or {}).get('operations') or []
    for s in sources if isinstance(sources, list) else []:
        if isinstance(s, dict):
            k = outside_term_count(operations, s.get('source_id'))
            if k is None:
                s.pop('count_outside_term', None)
            else:
                s['count_outside_term'] = k


def recount_operations(payloads, index=None, unmapped_sources=(), current_sources=(), no_status_sources=()):
    """Set every stated count from the remaining records, in place.

    payloads: {state: state payload}; a payload emptied by a removal (None) counts as no operations.
    index: the `out/operations/index.json` mapping {state: {...}}, or None.
    """
    unmapped_sources, current_sources = frozenset(unmapped_sources), frozenset(current_sources)
    no_status_sources = frozenset(no_status_sources)
    for state, payload in payloads.items():
        if isinstance(payload, dict):
            payload['count'] = len(payload.get('operations') or [])
            _source_counts(payload.get('sources'), payload)
    if index is not None:
        for state, row in index.items():
            if isinstance(row, dict):
                row.update(operation_counts(payloads.get(state), unmapped_sources, current_sources, no_status_sources))
                _source_counts(row.get('sources'), payloads.get(state))
    return payloads, index


def _source_counts_agree(sources, payload) -> bool:
    operations = (payload or {}).get('operations') or []
    return all(s.get('count_outside_term') == outside_term_count(operations, s.get('source_id'))
               for s in (sources if isinstance(sources, list) else []) if isinstance(s, dict))


def check_operation_counts(payloads, index=None, unmapped_sources=(), current_sources=(), no_status_sources=()):
    """Raise ValueError when a stated count differs from the records (no record content in the message)."""
    unmapped_sources, current_sources = frozenset(unmapped_sources), frozenset(current_sources)
    no_status_sources = frozenset(no_status_sources)
    for state, payload in payloads.items():
        if isinstance(payload, dict) and payload.get('count') != len(payload.get('operations') or []):
            raise ValueError(f'operations count for {state} does not match its records')
        if isinstance(payload, dict) and not _source_counts_agree(payload.get('sources'), payload):
            raise ValueError(f'operations source counts for {state} do not match the records')
        # a record's own drawn mark is the rule's, as the counts are
        for o in (payload or {}).get('operations') or []:
            if isinstance(o, dict) and 'drawn' in o \
                    and o['drawn'] is not is_drawn(o, unmapped_sources, current_sources, no_status_sources):
                raise ValueError(f'operations drawn mark for {state} does not match the rule')
    if index is not None:
        for state, row in index.items():
            expected = operation_counts(payloads.get(state), unmapped_sources, current_sources, no_status_sources)
            if not isinstance(row, dict) or any(row.get(k) != v for k, v in expected.items()):
                raise ValueError(f'operations index counts for {state} do not match the records')
            if not _source_counts_agree(row.get('sources'), payloads.get(state)):
                raise ValueError(f'operations index source counts for {state} do not match the records')
        for state, payload in payloads.items():
            if state not in index and (payload or {}).get('operations'):
                raise ValueError(f'operations index has no counts for {state}')


# The published shape of operations/. Removal requests can be honoured only in a shape the removal code knows, so
# the removal check stops the export on anything else under operations/.
CONTRACT_FAILURE = 'operations payload outside the published shape'
STATE_FILE = re.compile(r'operations/([a-z]{2})\.json')
STATE_KEYS = {'state', 'sources', 'count', 'operations'}
INDEX_KEYS = {'count_drawn', 'count_listed', 'count_not_in_force', 'count_epa_unpermitted', 'sources'}
OPERATION_KEYS = {'operation_id', 'source_key', 'operations'}
# the index's optional version of a state's detail content: a short lower-case hexadecimal hash, nothing else
DETAIL_VERSION = re.compile(r'[0-9a-f]{8,16}')
# a list's own date (a source line's data_date) in the form its source states it: a year, a month or a day
DATA_DATE = re.compile(r'([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?')


def data_date_end(value):
    """The last day of the period a list's own date states: "2017" gives Dec. 31, 2017, "2017-06" June 30, 2017, and
    "2017-06-30" that day. None for any other value: not text, another form, a month or a day that does not exist."""
    m = DATA_DATE.fullmatch(value) if isinstance(value, str) else None
    if not m:
        return None
    year, month, day = (int(g) if g else None for g in m.groups())
    try:
        if month is None:
            return date(year, 12, 31)
        if day is None:
            return date(year, month, calendar.monthrange(year, month)[1])
        return date(year, month, day)
    except ValueError:                       # a month or a day that does not exist (IllegalMonthError included)
        return None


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
    # a source line's last good and held reads carry their time only: no count from before the requests
    for s in value:
        for key in ('last_good', 'held'):
            if key in s and s[key] is not None and (not isinstance(s[key], dict) or set(s[key]) - {'read_at'}):
                _refuse()
        # the list's own date, null or as its source states it: a year, a month or a day (data_date_end)
        if s.get('data_date') is not None and data_date_end(s['data_date']) is None:
            _refuse()
        if 'count_outside_term' in s and not _count(s['count_outside_term']):
            _refuse()


def _releases(operation, farm_ids):
    """An operation's releases: a list of distinct event ids (non-empty text); with farm_ids given (the exporter's
    own check), present on every operation and each id one of the farm waste records the export wrote."""
    if 'releases' not in operation:
        if farm_ids is not None:
            _refuse()
        return
    ids = operation['releases']
    if not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        _refuse()
    if farm_ids is not None and not set(ids) <= set(farm_ids):
        _refuse()


def check_operations_shape(relative, payload, farm_ids=None):
    """Raise ValueError(CONTRACT_FAILURE) unless the payload at this path under operations/ has its published shape.

    - operations/<st>.json: {state, sources, count, operations}; each operation an object carrying operation_id,
      source_id and source_key, with operation_id == source_id + ":" + source_key, and no copy of an operation
      (an object with operation_id or source_key, or a list of operations) nested inside it; its releases, where it
      carries them, a list of distinct event ids. farm_ids (the exporter's own check before and after it writes: the
      event ids of the farm waste records the export wrote): every operation carries releases, and a releases id
      that names no such record fails.
    - in either file, a source line's last good and held reads carry their read_at only, and its data_date is null or
      a year, a month or a day that exists ("2017", "2017-06", "2017-06-30": data_date_end).
    - operations/index.json: per state {count_drawn, count_listed, count_not_in_force, count_epa_unpermitted,
      sources[, box][, detail_version]} and no operation-level content; detail_version is 8 to 16 lower-case
      hexadecimal digits.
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
                    or not INDEX_KEYS <= set(row) <= INDEX_KEYS | {'box', 'detail_version'}
                    or not all(_count(row[k]) for k in INDEX_KEYS - {'sources'})
                    or _holds_operation(row.get('box'))
                    or ('detail_version' in row and not (isinstance(row['detail_version'], str)
                                                         and DETAIL_VERSION.fullmatch(row['detail_version'])))):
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
        _releases(operation, farm_ids)
