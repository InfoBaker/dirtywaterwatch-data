"""California eSMR discharge monitoring results, with source sampling precision.

Only reviewed sewage discharge monitoring locations qualify. Routine treated effluent,
industrial/hatchery flows, internal bypasses and a generic duration parameter do not.
A monthly report can contain event measurements: calculated_method controls precision,
not report_name. Sampling times are never represented as confirmed incident starts;
no end is derived from duration. Monthly totals are context, not additional incidents.

The facility identifier and registry outfall plus sample date/time identify a
record across CKAN reloads; _id and SMR document numbers are provenance, not identity.
All published columns are retained. The private removal service operates at export.

Cadence: the source publishes monthly. One pull a day at most (PULL_INTERVAL, counted
from the last attempt, kept in the events file's meta.pull with the records it
describes); an hourly run before then makes no request, keeps the file and prints one
line. data.ca.gov's API answers without ETag or Last-Modified, so the validators are
CKAN's own resource versions: when every annual resource's last_modified, the query
and the decode fingerprint (this code and the registry rows it reads) match the saved
read, nothing is decoded and the saved records stand. A failed pull keeps the records
and is retried at the next due time; --force pulls now.

Run: python -m ingest.ca_esmr [--since-year 2006] [--snapshot-dir PATH] [--force]
The offline directory contains package.json and YYYY-candidates.json CKAN responses.
Production reads public CKAN directly; development reads use the approved proxy helper.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from decimal import Decimal
from functools import lru_cache
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import (BUILD_DIR, DATA_DIR, EVENTS_DIR, HEADERS, event, error_text, now_iso,
                    read_json, save_raw, write_events, write_json, load_outfall_registry)
from ingest.ca_datagov import API

SOURCE_ID = 'ca-swrcb-esmr'
PACKAGE = 'water-quality-effluent-electronic-self-monitoring-report-esmr-data'
URL = f'https://data.ca.gov/dataset/{PACKAGE}'
DICTIONARY = ('https://publish.data.ca.gov/dataset/203e5d1f-ec9d-4d07-93aa-d8b74d3fe71f/'
              'resource/675b79d9-a2ec-4685-980e-8b5881ea2251/download/esmr_data_dictionary.pdf')
TZ = ZoneInfo('America/Los_Angeles')
PAGE = 5000
PULL_INTERVAL = timedelta(days=1)
CADENCE = 'Published monthly; we check for new versions daily.'
CIWQS_SOURCES = ('ca-swrcb-ciwqs-spills-flatfile', 'ca-swrcb-ciwqs-sso-2006-order')
OES_SOURCE = 'ca-caloes-spill-reports'
LINK_SOURCES = frozenset(CIWQS_SOURCES + (OES_SOURCE,))
# Every field link_records and ca_caloes.link_ciwqs read from a target record (tests/test_ca_esmr_cadence.py
# records the reads): the post-feed link's inputs digest covers these and nothing else.
LINK_FIELDS = ('event_id', 'source_id', 'source_record_id', 'duplicate_of', 'npdes_permit', 'outfall_id',
               'sampled_at', 'started_at', 'time_precision', 'source_url', 'outfall_name', 'volume_gal')
LINK_RAW_FIELDS = ('caloes_control_number', 'ASSIGNED_CONTROL_NUMBER', 'location_name', 'municipality',
                   'City', 'city', 'CITY', 'county', 'County', 'COUNTY')
PARAMETERS = {'Flow', 'Duration of Discharge', 'Discharge Volume'}
# Names and permits reconciled to existing EPA registry rows. Only the named monitoring
# locations qualify. EFF-001B and EFF-002B at West County are combined and Richmond
# components of the same common outlet: retain both measurements in one outlet-day.
FACILITIES = {
    '215236': ('CA0079111', 'cso', {f'EFF-{n:03}': f'{n:03}' for n in range(2, 8)}),
    '222130': ('CA0038440', 'plant_bypass', {f'E-{n:03}': f'{n:03}' for n in range(1, 4)}),
    '215234': ('CA0038539', 'blended', {'EFF-001B': 'EF1B', 'EFF-002B': 'EF1B'}),
    '246217': ('CA0037559', 'plant_bypass', {'EFF-WW': 'EFWW'}),
    '236689': ('CA0038679', 'plant_bypass', {'M-002': 'EFF2', 'M-003': 'EFF3'}),
    '269044': ('CA0038733', 'plant_bypass', {'EFF-WW': '001'}),
    '882248': ('CA3000002', 'blended', {'EFF-001B': '001'}),
    '213889': ('CA0038628', 'blended', {'EFF-002B': '001'}),
    '236598': ('CA0037851', 'blended', {'EFF-001B (BLENDING)': '001/002'}),
}
# This broad discovery query keeps potential new locations visible in meta.excluded_locations;
# a new plant never becomes a sewage discharge based only on a keyword in its name.
WHERE = '''"parameter" IN ('Duration of Discharge','Discharge Volume') OR ("parameter" = 'Flow' AND ("facility_place_id" IN (222130,215236) OR "calculated_method" = 'Event Discharge' OR "location_desc" ILIKE '%when blending%' OR "location_desc" ILIKE '%primary%treated%' OR "location_desc" ILIKE '%overflow%'))'''
LOCATION_BASIS = {
    '213889': {'url': 'https://www.waterboards.ca.gov/sanfranciscobay/board_decisions/adopted_orders/2023/R2-2023-0006.pdf',
               'basis': 'Attachment E, Table E-1: EFF-002b monitors fully treated and primary-treated wastewater at the plant; Table 2 identifies discharge point 001.'},
    '882248': {'url': 'https://www.waterboards.ca.gov/rwqcb3/board_decisions/adopted_orders/2022/morro-bay-finalorder.pdf',
               'basis': 'Table 1 gives ocean outfall 001; Attachment E, Table E-1 identifies EFF-001B as SAFE primary and tertiary blending.'},
    '215234': {'url': URL,
               'basis': 'The source identifies combined effluent at EFF-001B and the Richmond component at EFF-002B. The existing registry places both at the common outfall. We keep their measurements in one outlet-day without summing components.'},
    '236598': {'url': URL,
               'basis': 'The source location description explicitly names either discharge point 001 or 002 to Miller Creek. Both registry points are retained; no single outlet is chosen.'},
}
REQUIRED = {'facility_place_id', 'location_place_id', 'location', 'parameter', 'result',
            'units', 'sampling_date', 'sampling_time', 'calculated_method', 'smr_document_id'}


def clean(value):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if k != '_full_text'}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def text(value):
    s = str(value or '').strip()
    return '' if s.lower() in {'na', 'n/a', 'nan', 'none', 'null'} else s


def number(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


@lru_cache(maxsize=1)
def registry():
    out = {(row['npdes_permit'], row['outfall']): row
           for row in load_outfall_registry(DATA_DIR, provisional=False) if row.get('state') == 'CA'}
    possibilities = [out[("CA0037851", n)] for n in ('001', '002') if ("CA0037851", n) in out]
    if len(possibilities) == 2:
        out[('CA0037851', '001/002')] = {
            'receiving_water_echo': 'Miller Creek', 'water_slug': 'miller-creek-ca',
            'lat': None, 'lon': None, 'echo_url': possibilities[0].get('echo_url'),
            'possible_outfalls': [{'outfall': o['outfall'], 'lat': o.get('lat'), 'lon': o.get('lon'),
                                  'source_url': o.get('echo_url')} for o in possibilities],
        }
    operators = {}
    for row in read_json(DATA_DIR / 'dischargers.json', []) or []:
        if row.get('state') == 'CA':
            for permit in row.get('npdes_permits') or [row.get('npdes_permit')]:
                operators[permit] = row['id']
    return out, operators


def sample(row):
    """Source's clock, with midnight conservatively treated as a date placeholder."""
    day, clock = text(row.get('sampling_date'))[:10], text(row.get('sampling_time'))
    try:
        d = datetime.strptime(day, '%Y-%m-%d')
        if not clock or clock == '00:00:00':
            return day, 'day', None
        dt = datetime.fromisoformat(f'{day}T{clock}')
        a, b = dt.replace(tzinfo=TZ, fold=0), dt.replace(tzinfo=TZ, fold=1)
        if a.utcoffset() != b.utcoffset():
            return day, 'day', 'Ambiguous or nonexistent Pacific clock time; we use day precision.'
        return a.isoformat(), ('second' if dt.second else 'minute'), None
    except ValueError:
        return None, None, 'The source sampling date or time could not be read.'


def resolve(row, outfalls):
    spec = FACILITIES.get(str(row.get('facility_place_id')))
    if not spec:
        return None
    permit, kind, locations = spec
    of = locations.get(str(row.get('location', '')).upper())
    if of is None or (permit, of) not in outfalls:
        return None
    return permit, kind, of, outfalls[(permit, of)]


def rejected(row):
    return bool({'R', 'U'} & set(re.split(r'[,;\s]+', text(row.get('qa_codes')))))


def usable(row):
    n = number(row.get('result'))
    return (n is not None and n > 0 and text(row.get('qualifier')) in {'', '=', '>', '>='}
            and not rejected(row))


def precision(row):
    return 'month' if ('month' in text(row.get('calculated_method')).lower()
                       or text(row.get('units')).upper() == 'MGM') else sample(row)[1]


def eligible(row):
    if row.get('parameter') not in PARAMETERS:
        return False
    if row.get('parameter') != 'Flow':
        return True
    method = text(row.get('calculated_method')).lower()
    if (method == 'event discharge' or precision(row) == 'month'
            or (str(row.get('facility_place_id')) == '222130' and method == 'daily discharge')):
        return True
    # Reviewed blended-effluent day measurements, not
    # instantaneous samples or routine daily rates at the two target facilities.
    return str(row.get('facility_place_id')) in {'215234', '213889', '236598'} and method in {'', 'daily average (mean)'}


def measurement_key(row):
    """Bind a measurement independently of reload IDs, document IDs and result text.

    Different locations, sample clocks, methods or units are separate evidence.
    Ambiguous simultaneous results need a matching document before replacement.
    """
    return tuple(text(row.get(k)).casefold() for k in (
        'facility_place_id', 'location_place_id', 'location', 'parameter',
        'sampling_date', 'sampling_time', 'calculated_method',
        'analytical_method_code', 'units'))


def source_version(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def reconcile_measurements(values, old, resource_id, version):
    """Absence and unreadable results cannot withdraw a saved measurement.

    A numeric/QA correction applies only to its bound measurement. A source version
    older than the saved evidence cannot undo that evidence, regardless of fetch time.
    Keep per-row citations because a group may combine several source reads.
    """
    raw = (old or {}).get('raw') or {}
    prior = raw.get('measurement_sources')
    if prior is None:
        prior = [{'row': row, 'source_url': old.get('source_url'),
                  'resource_id': raw.get('resource_id'),
                  'resource_updated_at': raw.get('resource_updated_at'),
                  'fetched_at': old.get('fetched_at')} for row in raw.get('rows', [])]
    incoming, saved = defaultdict(list), defaultdict(list)
    superseded = {(measurement_key(row), text(row.get('smr_document_id')))
                  for revision in raw.get('correction_history', [])
                  for row in revision.get('rows') or []}
    current = {(measurement_key(item['row']), text(item['row'].get('smr_document_id')))
               for item in prior}
    superseded -= current
    for row in values:
        if (measurement_key(row), text(row.get('smr_document_id'))) in superseded:
            continue
        incoming[measurement_key(row)].append(row)
    for item in prior:
        saved[measurement_key(item['row'])].append(item)
    sources = []
    for key in sorted(saved.keys() | incoming.keys()):
        fresh, previous = incoming[key], saved[key]
        now = source_version(version)
        if any(source_version(item.get('resource_updated_at')) is not None and
               (now is None or now < source_version(item['resource_updated_at'])) for item in previous):
            sources.extend(previous)
            continue
        used = set()
        for item in previous:
            candidates = [i for i, row in enumerate(fresh)
                          if text(row.get('smr_document_id')) == text(item['row'].get('smr_document_id'))]
            same_document = sum(text(p['row'].get('smr_document_id')) ==
                                text(item['row'].get('smr_document_id')) for p in previous)
            if len(fresh) == len(previous) == 1:
                candidates = [0]
            elif len(candidates) != 1 or same_document != 1:
                candidates = []
            if candidates:
                i = candidates[0]
                row = fresh[i]
                used.add(i)
                if number(row.get('result')) is not None or rejected(row):
                    # An unchanged measurement keeps its original observation citation.
                    if row != item['row']:
                        sources.append({'row': row, 'source_url': f'{URL}/resource/{resource_id}',
                                        'resource_id': resource_id, 'resource_updated_at': version})
                        continue
            sources.append(item)
        for i, row in enumerate(fresh):
            if i not in used and not any(item['row'] == row for item in sources):
                sources.append({'row': row, 'source_url': f'{URL}/resource/{resource_id}',
                                'resource_id': resource_id, 'resource_updated_at': version})
    return [item['row'] for item in sources], sources


def normalize(rows, resource_id, previous_ids=(), *, previous_records=(), resource_updated_at=None):
    outfalls, operators = registry()
    previous = {r['event_id']: r for r in previous_records}
    previous_ids = set(previous_ids) | previous.keys()
    groups, excluded, latest = defaultdict(list), Counter(), {}
    for original in rows:
        row = clean(original)
        place = resolve(row, outfalls)
        if not place:
            if usable(row):
                excluded[f"{row.get('facility_place_id')}|{row.get('facility_name')}|{row.get('location')}"] += 1
            continue
        if not eligible(row):
            continue
        permit, kind, of, outlet = place
        when, prec, note = sample(row)
        monthly = precision(row) == 'month'
        # Group even explicit zero/rejected results so an existing identity can
        # be corrected instead of being mistaken for an absent source row.
        # A common-outlet day is one monitoring record even when its tributaries
        # have their own measurements. Otherwise preserve the source clock.
        key_date = (when[:7] if monthly else when) if when else str(row.get('sampling_date')) + '|' + str(row.get('sampling_time'))
        if permit == 'CA0038539' and when and not monthly:
            key_date = when[:10]
        groups[(str(row['facility_place_id']), permit, of, 'month' if monthly else 'sample', key_date)].append(row)
    records = []
    for (facility, permit, of, mode, key_date), values in sorted(groups.items()):
        srid = f'{facility}:{of}:{mode}:{key_date}'
        values, sources = reconcile_measurements(values, previous.get(f'{SOURCE_ID}:{srid}'),
                                                resource_id, resource_updated_at)
        for v in values:
            when = sample(v)[0]
            if mode == 'month' and when and (usable(v) or
                    (number(v.get('result')) == 0 and not rejected(v) and text(v.get('qualifier')) in {'', '='})):
                ym, key = when[:7], f'{permit}|{of}'
                if key not in latest or latest[key]['month'] <= ym:
                    prev = latest.get(key, {})
                    latest[key] = {'month': ym, 'discharged': usable(v) or
                                   (prev.get('month') == ym and prev.get('discharged', False))}
        # Stable ordering prevents a datastore reload from changing selected values.
        values.sort(key=lambda r: (text(r.get('location')), text(r.get('parameter')),
                                   text(r.get('calculated_method')), str(r.get('result')), str(r.get('smr_document_id'))))
        accepted = [v for v in values if usable(v)]
        explicit = any(number(v.get('result')) is not None or
                       rejected(v) for v in values)
        if not accepted and (f'{SOURCE_ID}:{srid}' not in previous_ids or not explicit):
            continue
        row = values[0]
        _, kind, _, outlet = resolve(row, outfalls)
        sampled, prec, note = sample(row)
        if mode == 'month':
            prec = 'month'
        elif permit == 'CA0038539' and sampled:
            prec = 'day'
        # Keep every distinct source result. Conflicting totals are not summed or
        # resolved by an unstable CKAN row number or an undocumented document order.
        durations = [v for v in accepted if v['parameter'] == 'Duration of Discharge' or
                     (v['parameter'] == 'Flow' and text(v['units']).lower() in {'minutes', 'seconds', 'hours'})]
        volumes = [v for v in accepted if v['parameter'] in {'Flow', 'Discharge Volume'} and v not in durations]
        if permit == 'CA0038539':
            volumes = [v for v in volumes if v['location'].upper() == 'EFF-001B']
        totals = {(str(v['result']), v['units'], text(v.get('qualifier'))): v for v in volumes
                  if text(v['units']).lower() in {'gallons', 'gal', 'million gallons', 'mgm'}
                  and (v['parameter'] == 'Discharge Volume' or
                       text(v.get('calculated_method')).lower() in {'event discharge', 'monthly discharge'}
                       or text(v['units']).upper() == 'MGM')}
        for v in volumes:
            if text(v.get('comments')).casefold() == 'total event discharge (mg)':
                totals[(str(v['result']), 'million gallons', text(v.get('qualifier')))] = v
        total = next(iter(totals.values())) if len(totals) == 1 else None
        volume, conversion = None, None
        if total and text(total.get('qualifier')) in {'', '='}:
            factor = 1 if text(total['units']).lower() in {'gallons', 'gal'} else 1_000_000
            volume = float(Decimal(str(total['result'])) * factor)
            if factor != 1:
                conversion = {'basis': 'We convert the reported total to gallons.',
                              'formula': 'reported value × 1000000 gallons',
                              'reported_value': total['result'], 'reported_unit': total['units']}
                if text(total.get('comments')).casefold() == 'total event discharge (mg)':
                    conversion['unit_basis'] = 'Source comments: Total Event Discharge (MG)'
        descriptions = sorted({(text(v.get('qualifier')) + ' ' if text(v.get('qualifier')) not in {'', '='} else '') + f"{v['result']} {v['units']} ({text(v.get('calculated_method')) or 'method not stated'}"
                               + (f"; source comments: {v['comments']}" if text(v.get('comments')).casefold() == 'total event discharge (mg)' else '') + ')'
                               for v in volumes})
        raw = {'rows': values, 'resource_id': resource_id, 'facility_place_id': facility,
               'monitoring_locations': sorted({v['location'] for v in values}),
               'smr_document_ids': sorted({str(v['smr_document_id']) for v in values}),
               'time_zone': 'America/Los_Angeles', 'cause': None,
               'monitoring_location_basis': LOCATION_BASIS.get(facility, {'url': DICTIONARY,
                    'basis': 'Source facility and monitoring-location names reconciled with the existing permit and outfall registry; the source rows retain both place identifiers.'}),
               'date_basis': 'Source sampling date and time; not a confirmed discharge start.',
               'duration_results': durations,
               'duration_text': '; '.join(sorted({f"{v['result']} {v['units']}" +
                    (' (source parameter: Flow)' if v['parameter'] == 'Flow' else '') for v in durations})) or None,
               'monitoring_only': True, 'discharged': bool(accepted), 'volume_conversion': conversion,
               'result_state': 'positive' if accepted else 'withdrawn',
               'outfall_basis': {'source': 'State Water Board permit, Table 1' if outlet.get('coords_source_url') else 'EPA ICIS-NPDES outfall registry', 'url': outlet.get('coords_source_url') or outlet.get('echo_url'),
                                'permit': permit, 'outfall': of},
               'location_description': row.get('location_desc'),
               'comments': '\n'.join(sorted({text(v.get('comments')) for v in values if text(v.get('comments'))})) or None}
        if outlet.get('possible_outfalls'):
            raw['possible_outfalls'] = outlet['possible_outfalls']
            raw['outfall_note'] = 'The monitoring location covers either outfall 001 or 002; the source does not identify which outlet discharged.'
        if note:
            raw['time_note'] = note
        if mode == 'month':
            raw['month'] = key_date
            raw['date_basis'] = 'Monthly monitoring result; individual discharge dates are not given by this result.'
        if not accepted:
            raw['date_basis'] += ' The current source results do not support a positive discharge measurement; earlier values remain in the correction history.'
        if len(totals) > 1:
            raw['volume_note'] = 'The source gives conflicting totals; we retain each result without choosing or adding them.'
        records.append(event(source_id=SOURCE_ID, source_record_id=srid, event_type=kind,
            status='unknown', discharger_id=operators.get(permit), discharger_name=row.get('facility_name'),
            npdes_permit=permit, outfall_id=of, outfall_name=row.get('location_desc'),
            waterbody_text=outlet.get('receiving_water_echo'),
            water_slugs=[outlet['water_slug']] if outlet.get('water_slug') else [],
            water_match='outfall_registry' if outlet.get('water_slug') else 'none',
            lat=outlet.get('lat'), lon=outlet.get('lon'),
            coord_source='outfall_layer' if outlet.get('lat') is not None else None,
            started_at=None, sampled_at=sampled, ended_at=None, time_precision=prec,
            material=('combined wastewater and stormwater' if kind == 'cso' else
                      'partly treated wastewater' if kind == 'blended' or facility == '222130' else
                      'treated wastewater'),
            volume_gal=volume, volume_text='; '.join(descriptions) or None,
            authority='California State Water Resources Control Board, CIWQS eSMR',
            source_url=f'{URL}/resource/{resource_id}', raw=raw,
            parse_error=note if sampled is None else None))
        for item in sources:
            if 'fetched_at' not in item:
                item['fetched_at'] = records[-1]['fetched_at']
        raw['measurement_sources'] = sources
    link_records(records, [])
    return records, {'excluded_locations': dict(excluded), 'latest_month_by_outfall': latest}


def link_records(records, targets):
    """Reuse existing duplicate_of/related-record conventions, never city/day guesses.

    An eSMR sample clock is not an incident-start clock. Only a source-cited spill ID
    or Cal OES control number suppresses a copy. Same permit/outfall/day is related
    evidence. Monthly aggregates are linked but never suppressed against incidents.
    The records are grouped by permit and outfall once and one CIWQS index serves every
    record (it was rebuilt for each record and every record of every file was scanned
    for each, about three minutes an hour); the result is the same.
    """
    from ingest.ca_caloes import link_ciwqs
    ciwqs = [r for r in targets if r.get('source_id') in CIWQS_SOURCES]
    oes = defaultdict(list)
    for t in targets:
        if t.get('source_id') == OES_SOURCE and isinstance(t.get('source_record_id'), str):
            oes[t['source_record_id']].append(t)
    # Canonical CIWQS links are owned by the existing Cal OES linker.
    all_records = records + targets
    places = defaultdict(list)
    for t in all_records:
        try:
            places[t.get('npdes_permit'), t.get('outfall_id')].append(t)
        except TypeError:   # an unhashable permit or outfall equals no monitoring record's
            continue

    def same_place(r):
        try:
            return places.get((r.get('npdes_permit'), r.get('outfall_id')), [])
        except TypeError:
            return [t for t in all_records if t.get('npdes_permit') == r.get('npdes_permit')
                    and t.get('outfall_id') == r.get('outfall_id')]
    probes = []
    for r in records:
        raw = r['raw']
        r['duplicate_of'] = None
        for key in ('related_records', 'related_monthly_records', 'related_event_records', '_duplicate_basis'):
            raw.pop(key, None)
        d = (r.get('sampled_at') or r.get('started_at') or '')[:10]
        for t in same_place(r):
            if t['event_id'] == r['event_id']:
                continue
            td = (t.get('sampled_at') or t.get('started_at') or '')[:10]
            monthly = r.get('time_precision') == 'month' or t.get('time_precision') == 'month'
            if not d or not td or (d[:7] != td[:7] if monthly else d != td):
                continue
            key = ('related_event_records' if r.get('time_precision') == 'month' and t.get('time_precision') != 'month'
                   else 'related_monthly_records' if monthly else 'related_records')
            raw.setdefault(key, []).append({'event_id': t['event_id'], 'source_url': t.get('source_url'),
                'basis': 'Same permit, outfall and month; monthly aggregate, not an additional incident.' if monthly
                         else 'Same permit, outfall and sample day; an incident identity is not established.'})
        if r.get('time_precision') == 'month':
            continue
        narrative = '\n'.join(text(v.get('comments')) for v in raw.get('rows', []))
        # Adapt explicit IDs to the established Cal OES/CIWQS linking interface.
        probes.append((r, {'event_id': r['event_id'], 'source_record_id': '', 'raw': {'Description': narrative}},
                       narrative))
    if probes:
        link_ciwqs([probe for _, probe, _ in probes], ciwqs)
    for r, probe, narrative in probes:
        raw = r['raw']
        if probe.get('duplicate_of'):
            r['duplicate_of'] = probe['duplicate_of']
            raw['_duplicate_basis'] = probe['raw']['_duplicate_basis']
        controls = re.findall(r'Cal\s*OES\s+(?:control\s+)?(?:number|ID|#)\s*[:#]?\s*(\d{2,4}-\d+)', narrative, re.I)
        hits = {t.get('duplicate_of') or t['event_id'] for c in controls for t in oes.get(c, ())}
        if not r['duplicate_of'] and len(hits) == 1:
            r['duplicate_of'] = hits.pop()
            raw['_duplicate_basis'] = 'The eSMR comments cite the same Cal OES control number.'


SAFE_TOKEN = re.compile(r'[A-Za-z0-9 ._:/-]+')


def link_targets(records, events_dir, exclude):
    """The records of the other events files that link_records can use, in file order.

    The same list as reading every file and keeping the CIWQS and Cal OES records and those
    of a monitoring record's permit and outfall. A file whose bytes name none of those
    sources or permits cannot hold such a record (JSON writes these ASCII values verbatim)
    and is not decoded; nothing else is kept in memory.
    """
    places, tokens, scan_all, keep_all = set(), {s.encode() for s in LINK_SOURCES}, False, False
    for r in records:
        place = (r.get('npdes_permit'), r.get('outfall_id'))
        try:
            places.add(place)
        except TypeError:
            keep_all = scan_all = True
            continue
        if isinstance(place[0], str) and SAFE_TOKEN.fullmatch(place[0]):
            tokens.add(place[0].encode())
        else:
            scan_all = True
    out = []
    for p in events_dir.glob('*.json'):
        if p == exclude:
            continue
        if not scan_all:
            data = p.read_bytes()
            if not any(token in data for token in tokens):
                continue
        for t in (read_json(p, {}) or {}).get('records', []):
            if keep_all:
                out.append(t)
            elif isinstance(t, dict):
                try:
                    if t.get('source_id') in LINK_SOURCES or (t.get('npdes_permit'), t.get('outfall_id')) in places:
                        out.append(t)
                except TypeError:
                    continue
    return out


def file_digest(*paths):
    h = hashlib.sha256()
    for path in paths:
        h.update(Path(path).read_bytes())
    return h.hexdigest()


def inputs_digest(targets):
    """The link's inputs from the other feeds: what it reads of each target, in order, and its code."""
    from ingest import ca_caloes
    h = hashlib.sha256(file_digest(__file__, ca_caloes.__file__).encode())
    for t in targets:
        raw = t.get('raw') if isinstance(t.get('raw'), dict) else {}
        h.update(json.dumps([[t.get(k) for k in LINK_FIELDS], [raw.get(k) for k in LINK_RAW_FIELDS]],
                            sort_keys=True, ensure_ascii=False, default=str).encode())
        h.update(b'\n')
    return h.hexdigest()


def records_digest(records):
    return hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def payload(response):
    if not isinstance(response, dict) or response.get('success') is not True or not isinstance(response.get('result'), dict):
        raise ValueError('CKAN response did not report success')
    return response['result']


def coverage_meta():
    return {'statewide': False, 'covers_permits': sorted({spec[0] for spec in FACILITIES.values()})}


def decode_fingerprint():
    """What a decode depends on besides the rows: this code, common.event and the registry rows it reads."""
    import common
    outfalls, operators = registry()
    used = {f'{permit}|{of}': outfalls.get((permit, of)) for permit, _, locations in FACILITIES.values()
            for of in sorted(set(locations.values()))}
    used.update({f'operator|{permit}': operators.get(permit) for permit, _, _ in FACILITIES.values()})
    h = hashlib.sha256(file_digest(__file__, common.__file__).encode())
    h.update(json.dumps(used, sort_keys=True, ensure_ascii=False, default=str).encode())
    return h.hexdigest()


def validators(resources, since_year):
    """The saved read's CKAN validators; None when a resource gives no version (always decoded)."""
    versions = {r['name'][:4]: [r['id'], r.get('last_modified')] for r in resources}
    if not all(v[1] for v in versions.values()):
        return None
    return {'resources': dict(sorted(versions.items())), 'since_year': since_year,
            'query': hashlib.sha256(WHERE.encode()).hexdigest(), 'fingerprint': decode_fingerprint()}


def pull_due(pull, at):
    try:
        last = datetime.fromisoformat(pull['last_attempt_at'].replace('Z', '+00:00'))
        now = datetime.fromisoformat(at.replace('Z', '+00:00'))
        return not timedelta(0) <= now - last < PULL_INTERVAL
    except (KeyError, TypeError, ValueError, AttributeError):
        return True


def collect(since_year=2006, snapshot_dir=None, session=None, saved_meta=None):
    """Records and meta of a read; (None, validators) when saved_meta's validators still hold."""
    session = session or requests.Session()
    session.headers.update(HEADERS)
    folder = Path(snapshot_dir) if snapshot_dir else None
    def get(action, params):
        r = session.get(f'{API}/{action}', params=params, timeout=(20, 120))
        r.raise_for_status()
        result = payload(r.json())
        save_raw(SOURCE_ID, r.content, f'{action}.json')
        return result
    pkg = payload(read_json(folder/'package.json')) if folder else get('package_show', {'id': PACKAGE})
    resources = [r for r in pkg.get('resources', []) if re.match(r'^\d{4} eSMR Analytical Data$', r.get('name', ''))
                 and int(r['name'][:4]) >= since_year]
    if not resources:
        raise ValueError('No annual eSMR resources found')
    current = None if folder else validators(resources, since_year)
    if current is not None and saved_meta is not None and saved_meta.get('validators') == current:
        return None, current
    previous = (read_json(EVENTS_DIR / f'{SOURCE_ID}.json', {}) or {}).get('records', [])
    records, years, excluded, latest, versions = [], {}, Counter(), {}, {}
    for res in sorted(resources, key=lambda r: r['name']):
        year, rid = res['name'][:4], res['id']
        cache = BUILD_DIR / 'ca-esmr-cache' / f'{rid}.json'
        saved = read_json(cache, {}) or {}
        version = res.get('last_modified')
        if folder:
            rows = payload(read_json(folder/f'{year}-candidates.json')).get('records')
            if rows is None or len(rows) >= 32000:
                raise ValueError('Incomplete offline annual resource')
        elif version and saved.get('modified') == version and saved.get('query') == WHERE:
            rows = saved['rows']
        else:
            rows, cursor = [], 0
            while True:
                sql = f'SELECT * FROM "{rid}" WHERE ({WHERE}) AND "_id" > {cursor} ORDER BY "_id" LIMIT {PAGE}'
                result = get('datastore_search_sql', {'sql': sql})
                page = result.get('records')
                if not isinstance(page, list):
                    raise ValueError('Missing CKAN records list')
                if result.get('records_truncated'):
                    raise ValueError('CKAN truncated the annual resource')
                if not page:
                    break
                if any(not REQUIRED <= r.keys() for r in page):
                    raise ValueError('eSMR columns changed')
                ids = [int(r['_id']) for r in page]
                if ids != sorted(set(ids)) or ids[0] <= cursor:
                    raise ValueError('CKAN pagination did not advance')
                rows.extend(page)
                cursor = ids[-1]
                time.sleep(2)
            write_json(cache, {'modified': version, 'query': WHERE, 'rows': clean(rows)})
        if any(not REQUIRED <= r.keys() for r in rows):
            raise ValueError('eSMR columns changed')
        rs, meta = normalize(rows, rid, previous_records=previous, resource_updated_at=version)
        for r in rs:
            r['raw']['resource_updated_at'] = version  # resource update is not a record publication time
        records.extend(rs)
        years[year] = dict(Counter('monthly' if r['time_precision']=='month' else 'sample_records' for r in rs))
        excluded.update(meta['excluded_locations'])
        for k, v in meta['latest_month_by_outfall'].items():
            if k not in latest or v['month'] > latest[k]['month']:
                latest[k] = v
        versions[year] = {'resource_id': rid, 'last_modified': version, 'rows_read': len(rows)}
    return records, {'registry_ids': [SOURCE_ID], **coverage_meta(), 'years': years, 'resources': versions,
                     'latest_month_by_outfall': latest, 'excluded_locations': dict(excluded),
                     'cadence': CADENCE, 'validators': current,
                     'date_basis': 'Sampling dates; monthly totals are not individual incidents.'}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--since-year', type=int, default=2006)
    ap.add_argument('--snapshot-dir', type=Path)
    ap.add_argument('--force', action='store_true', help='pull now, before a day has passed since the last attempt')
    args = ap.parse_args(argv)
    path = EVENTS_DIR / f'{SOURCE_ID}.json'
    at = now_iso()
    saved = read_json(path, {}) or {}
    saved_meta = saved.get('meta') or {}
    online = args.snapshot_dir is None
    pull = dict(saved_meta.get('pull') or {})
    if online and not args.force and path.exists() and not pull_due(pull, at):
        print(f'{SOURCE_ID}: no pull due (last {pull.get("last_attempt_at")})')
        return 0
    if online:
        pull['last_attempt_at'] = at   # a failed pull waits for the next due time like a good one
    try:
        unchanged = online and isinstance(saved.get('records'), list) and saved_meta.get('validators')
        records, meta = collect(args.since_year, args.snapshot_dir, saved_meta=saved_meta if unchanged else None)
        if records is None:
            # Same resource versions, query and fingerprint as the saved read: nothing decoded, the
            # saved records (linked after this hour's feeds by ca_esmr_link) stand as they are.
            write_events(SOURCE_ID, saved['records'], path=path, meta={
                **saved_meta, 'validators': meta, 'cadence': CADENCE, 'checked_at': at,
                'pull': {**pull, 'last_success_at': at}})
            print(f'{SOURCE_ID}: resource versions unchanged since {saved_meta.get("checked_at") or "the last read"}; '
                  f'{len(saved["records"])} monitoring records kept')
            return 0
        if online:
            meta.update(checked_at=at, pull={**pull, 'last_success_at': at})
        previous = saved
        # A narrowed read must not discard retained history. Corrections replace
        # the same identity; absent records remain explicitly marked as retained.
        current = {r['event_id']: r for r in records}
        for old in previous.get('records', []):
            new = current.get(old['event_id'])
            if new is None:
                old.setdefault('raw', {})['_retained_not_in_latest_read'] = True
                # Migrate earlier sampling-as-start records without changing their IDs.
                old['started_at'] = None
                old['raw']['monitoring_only'] = True
                current[old['event_id']] = old
                continue
            old_raw = old.get('raw') or {}
            history = list(old_raw.get('correction_history') or [])
            if old_raw.get('rows') != new['raw']['rows']:
                history.append({'rows': old_raw.get('rows'), 'source_url': old.get('source_url'),
                                'resource_id': old_raw.get('resource_id'),
                                'resource_updated_at': old_raw.get('resource_updated_at'),
                                'measurement_sources': old_raw.get('measurement_sources'),
                                'fetched_at': old.get('fetched_at')})
            if history:
                new['raw']['correction_history'] = history
        records = list(current.values())
        link_records(records, link_targets(records, EVENTS_DIR, path))
        write_events(SOURCE_ID, records, meta=meta, path=path)
        print(f'{SOURCE_ID}: {len(records)} monitoring records; by year {meta["years"]}')
        return 0
    except (requests.RequestException, ValueError, KeyError, TypeError, OSError) as exc:
        write_events(SOURCE_ID, [], ok=False, error=error_text(exc), path=path,
                     meta={**coverage_meta(), **({'pull': pull} if online else {})})
        print(f'{SOURCE_ID}: {error_text(exc)}; previous records kept', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
