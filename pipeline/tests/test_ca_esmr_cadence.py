"""eSMR refresh cost: daily version checks, no decode on unchanged versions, a link that skips unchanged inputs.

Rows come from the saved fixture (tests/fixtures/ca_esmr.json); targets are synthetic.
"""
import copy
import json
import random
import re
from pathlib import Path

import pytest

from ingest import ca_esmr as M
from ingest import ca_esmr_link as L

ROWS = json.loads((Path(__file__).parent / 'fixtures/ca_esmr.json').read_text())
T0 = '2026-11-28T02:05:00Z'
LATER = '2026-11-28T03:05:00Z'
NEXT_DAY = '2026-11-29T02:06:00Z'
RESOURCE = {'name': '2026 eSMR Analytical Data', 'id': 'res-2026', 'last_modified': '2026-11-04T10:00:00'}


class Reply:
    content = b'{}'

    def __init__(self, obj, status=200):
        self.obj, self.status_code = obj, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise M.requests.HTTPError('synthetic outage')

    def json(self):
        return {'success': True, 'result': self.obj}


class Session:
    """CKAN stand-in: package_show plus paged datastore SQL; counts every request."""

    def __init__(self, resource=RESOURCE, rows=ROWS, down=False):
        self.headers, self.calls = {}, []
        self.resource, self.rows, self.down = resource, rows, down

    def get(self, url, params=None, **kw):
        self.calls.append(url.rsplit('/', 1)[-1])
        if self.down:
            return Reply({}, 503)
        if url.endswith('package_show'):
            return Reply({'resources': [dict(self.resource)]})
        cursor = int(re.search(r'"_id" > (\d+)', params['sql'])[1])
        return Reply({'records': copy.deepcopy(sorted((r for r in self.rows if r['_id'] > cursor), key=lambda r: r['_id']))})


@pytest.fixture
def env(tmp_path, monkeypatch):
    events = tmp_path / 'data/build/events'
    events.mkdir(parents=True)
    monkeypatch.setattr(M, 'EVENTS_DIR', events)
    monkeypatch.setattr(L, 'EVENTS_DIR', events)
    monkeypatch.setattr(M, 'BUILD_DIR', tmp_path / 'data/build')
    monkeypatch.setattr(M, 'save_raw', lambda *a: None)
    monkeypatch.setattr(M.time, 'sleep', lambda *a: None)
    clock = {'now': T0}
    monkeypatch.setattr(M, 'now_iso', lambda: clock['now'])
    sessions = []

    def use(session):
        sessions.append(session)
        monkeypatch.setattr(M.requests, 'Session', lambda: session)
        return session
    return {'events': events, 'clock': clock, 'use': use, 'path': events / f'{M.SOURCE_ID}.json'}


def saved(env):
    return json.loads(env['path'].read_text())


def first_pull(env):
    env['use'](Session())
    assert M.main(['--since-year', '2026']) == 0
    return saved(env)


def test_not_due_run_makes_no_request_and_leaves_records_unchanged(env, monkeypatch, capsys):
    first = first_pull(env)
    assert first['meta']['pull']['last_attempt_at'] == T0
    before = env['path'].read_bytes()
    capsys.readouterr()
    env['clock']['now'] = LATER
    monkeypatch.setattr(M.requests, 'Session', lambda: pytest.fail('no network session when no pull is due'))
    monkeypatch.setattr(M, 'collect', lambda *a, **k: pytest.fail('no collect when no pull is due'))
    assert M.main(['--since-year', '2026']) == 0
    assert env['path'].read_bytes() == before
    assert capsys.readouterr().out.splitlines() == [f'{M.SOURCE_ID}: no pull due (last {T0})']


def test_due_run_with_unchanged_validators_decodes_nothing(env, monkeypatch, capsys):
    first = first_pull(env)
    # the cache would be the only thing a decode could read: remove it, and forbid normalizing
    for p in (M.BUILD_DIR / 'ca-esmr-cache').glob('*.json'):
        p.unlink()
    monkeypatch.setattr(M, 'normalize', lambda *a, **k: pytest.fail('unchanged versions decode nothing'))
    env['clock']['now'] = NEXT_DAY
    session = env['use'](Session())
    capsys.readouterr()
    assert M.main(['--since-year', '2026']) == 0
    assert session.calls == ['package_show']
    after = saved(env)
    assert after['records'] == first['records']
    assert after['ok'] is True and after['error'] is None   # a good version check is a good read
    assert after['meta']['checked_at'] == NEXT_DAY
    assert after['meta']['pull']['last_attempt_at'] == NEXT_DAY
    assert after['meta']['validators'] == first['meta']['validators']
    assert after['meta']['years'] == first['meta']['years']
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and 'unchanged' in out[0]


def test_changed_resource_version_decodes_again(env):
    first_pull(env)
    env['clock']['now'] = NEXT_DAY
    changed = copy.deepcopy(ROWS)
    changed[1]['result'] = 61000000
    session = env['use'](Session(resource=dict(RESOURCE, last_modified='2026-11-20T10:00:00'), rows=changed))
    assert M.main(['--since-year', '2026']) == 0
    assert 'datastore_search_sql' in session.calls
    rec = next(r for r in saved(env)['records'] if r['npdes_permit'] == 'CA0079111')
    assert rec['volume_gal'] == 61000000
    assert rec['raw']['correction_history']


def test_changed_registry_or_code_fingerprint_decodes_from_cache(env, monkeypatch):
    first = first_pull(env)
    env['clock']['now'] = NEXT_DAY
    monkeypatch.setattr(M, 'decode_fingerprint', lambda: 'a different registry or code')
    calls = []
    real = M.normalize
    monkeypatch.setattr(M, 'normalize', lambda *a, **k: calls.append(1) or real(*a, **k))
    session = env['use'](Session())
    assert M.main(['--since-year', '2026']) == 0
    assert calls and session.calls == ['package_show']    # versions unchanged: rows come from the saved cache
    assert {r['event_id'] for r in saved(env)['records']} == {r['event_id'] for r in first['records']}


def test_failed_pull_keeps_records_and_is_retried_at_the_next_due_time(env, monkeypatch):
    first = first_pull(env)
    env['clock']['now'] = NEXT_DAY
    env['use'](Session(down=True))
    assert M.main(['--since-year', '2026']) == 1
    failed = saved(env)
    assert failed['records'] == first['records'] and failed['ok'] is False
    assert failed['last_ok_at'] == first['last_ok_at']
    assert failed['meta']['pull']['last_attempt_at'] == NEXT_DAY
    assert failed['meta']['validators'] == first['meta']['validators']   # validators only from a saved read
    # within the day: no request
    env['clock']['now'] = '2026-11-29T03:06:00Z'
    monkeypatch.setattr(M.requests, 'Session', lambda: pytest.fail('a failed pull waits for the next due time'))
    assert M.main(['--since-year', '2026']) == 0
    # the next due time: pulled again
    env['clock']['now'] = '2026-11-30T02:07:00Z'
    session = env['use'](Session())
    assert M.main(['--since-year', '2026']) == 0
    assert session.calls == ['package_show']
    again = saved(env)
    assert again['ok'] is True and again['records'] == first['records']


def test_missing_events_file_or_force_pulls_now(env, monkeypatch):
    first_pull(env)
    env['clock']['now'] = LATER
    session = env['use'](Session())
    assert M.main(['--since-year', '2026', '--force']) == 0
    assert session.calls == ['package_show']
    env['path'].unlink()
    session = env['use'](Session())
    assert M.main(['--since-year', '2026']) == 0
    assert session.calls[0] == 'package_show' and saved(env)['records']


def test_future_attempt_clock_does_not_block_pulls(env):
    first_pull(env)
    doc = saved(env)
    doc['meta']['pull']['last_attempt_at'] = '2027-01-01T00:00:00Z'
    env['path'].write_text(json.dumps(doc))
    env['clock']['now'] = LATER
    session = env['use'](Session())
    assert M.main(['--since-year', '2026']) == 0
    assert session.calls == ['package_show']


def test_public_cadence_text_states_daily_check(env):
    meta = first_pull(env)['meta']
    assert meta['cadence'] == 'Published monthly; we check for new versions daily.'


# ---- the link -------------------------------------------------------------------------------------------------

def reference_link_records(records, targets):
    """The link as it stood before this change (one CIWQS index per record, full scans): the oracle."""
    from ingest.ca_caloes import link_ciwqs
    text = M.text
    ciwqs = [r for r in targets if r.get('source_id') in
             {'ca-swrcb-ciwqs-spills-flatfile', 'ca-swrcb-ciwqs-sso-2006-order'}]
    oes = [r for r in targets if r.get('source_id') == 'ca-caloes-spill-reports']
    all_records = records + targets
    for r in records:
        raw = r['raw']
        r['duplicate_of'] = None
        for key in ('related_records', 'related_monthly_records', 'related_event_records', '_duplicate_basis'):
            raw.pop(key, None)
        d = (r.get('sampled_at') or r.get('started_at') or '')[:10]
        same = [t for t in all_records if t['event_id'] != r['event_id']
                and t.get('npdes_permit') == r.get('npdes_permit') and t.get('outfall_id') == r.get('outfall_id')]
        for t in same:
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
        probe = {'event_id': r['event_id'], 'source_record_id': '', 'raw': {'Description': narrative}}
        link_ciwqs([probe], ciwqs)
        if probe.get('duplicate_of'):
            r['duplicate_of'] = probe['duplicate_of']
            raw['_duplicate_basis'] = probe['raw']['_duplicate_basis']
        controls = re.findall(r'Cal\s*OES\s+(?:control\s+)?(?:number|ID|#)\s*[:#]?\s*(\d{2,4}-\d+)', narrative, re.I)
        hits = {t.get('duplicate_of') or t['event_id'] for t in oes if t.get('source_record_id') in controls}
        if not r['duplicate_of'] and len(hits) == 1:
            r['duplicate_of'] = hits.pop()
            raw['_duplicate_basis'] = 'The eSMR comments cite the same Cal OES control number.'


def world(seed=7, n=60):
    """eSMR records citing CIWQS spill IDs and Cal OES controls, and targets of every kind that can touch them."""
    rnd = random.Random(seed)
    base = M.normalize(copy.deepcopy(ROWS), resource_id='res-2026')[0]
    records = []
    for i in range(n):
        r = copy.deepcopy(rnd.choice(base))
        day = f'2026-01-{rnd.randint(1, 6):02d}'
        r['event_id'] = f'{M.SOURCE_ID}:synthetic:{i}'
        if r['time_precision'] != 'month':
            r['sampled_at'] = day + 'T10:00:00-08:00'
        cite = rnd.choice(['', f'CIWQS spill ID {rnd.randint(1, 30)}', f'Cal OES control number 26-{rnd.randint(1, 30):04d}',
                           f'CIWQS spill ID {rnd.randint(1, 30)}; Cal OES control number 26-{rnd.randint(1, 30):04d}'])
        for row in r['raw']['rows']:
            row['comments'] = cite or 'NA'
        records.append(r)
    targets = []
    for i in range(1, 31):
        targets.append({'event_id': f'ca-swrcb-ciwqs-spills-flatfile:{i}', 'source_id': 'ca-swrcb-ciwqs-spills-flatfile',
                        'source_record_id': str(i), 'started_at': f'2026-01-0{rnd.randint(1, 6)}T09:00:00-08:00',
                        'duplicate_of': f'ca-swrcb-ciwqs-spills-flatfile:{i - 1}' if i % 7 == 0 else None,
                        'raw': {'caloes_control_number': f'26-{i:04d}'}})
        if i % 3:
            targets.append({'event_id': f'ca-caloes-spill-reports:26-{i:04d}', 'source_id': 'ca-caloes-spill-reports',
                            'source_record_id': f'26-{i:04d}', 'raw': {},
                            'duplicate_of': f'ca-swrcb-ciwqs-spills-flatfile:{i}' if i % 2 else None})
    for i, r in enumerate(base * 4):
        targets.append({'event_id': f'fed-echo-dmr:{i}', 'source_id': 'fed-echo-dmr', 'npdes_permit': r['npdes_permit'],
                        'outfall_id': r['outfall_id'], 'source_url': f'https://example.gov/dmr/{i}',
                        'time_precision': rnd.choice(['day', 'month']),
                        'started_at': f'2026-01-0{rnd.randint(1, 6)}', 'raw': {}})
    for i in range(40):
        targets.append({'event_id': f'ny-dec-sprtk:{i}', 'source_id': 'ny-dec-sprtk', 'npdes_permit': f'NY00{i:05d}',
                        'outfall_id': '001', 'started_at': '2026-01-02', 'raw': {}})
    return records, targets


@pytest.mark.parametrize('seed', range(6))
def test_indexed_link_matches_the_previous_link_exactly(seed):
    records, targets = world(seed)
    a, b = copy.deepcopy(records), copy.deepcopy(records)
    reference_link_records(a, copy.deepcopy(targets))
    M.link_records(b, copy.deepcopy(targets))
    assert b == a
    assert any(r['duplicate_of'] for r in a) and any(r['raw'].get('related_records') for r in a)


def write_world(events, records, targets):
    files = {}
    for t in targets:
        files.setdefault(t['source_id'], []).append(t)
    for sid, recs in files.items():
        M.write_json(events / f'{sid}.json', {'source_id': sid, 'fetched_at': T0, 'ok': True, 'records': recs})
    M.write_json(events / f'{M.SOURCE_ID}.json', {'source_id': M.SOURCE_ID, 'fetched_at': T0, 'ok': False,
                                                  'error': 'timeout', 'last_ok_at': '2026-11-01T00:00:00Z',
                                                  'meta': {'years': {}}, 'records': records})


def full_link(events, tmp):
    """What the previous link wrote: every events file read, the eSMR file linked and written whole."""
    path = events / f'{M.SOURCE_ID}.json'
    doc = json.loads(path.read_text())
    targets = []
    for other in events.glob('*.json'):
        if other != path:
            targets.extend(json.loads(other.read_text()).get('records', []))
    reference_link_records(doc['records'], targets)
    out = tmp / 'reference.json'
    M.write_json(out, doc)
    return out.read_bytes()


def test_link_target_reader_matches_reading_every_file(env):
    records, targets = world(3)
    write_world(env['events'], records, targets)
    (env['events'] / 'unrelated.json').write_text(json.dumps({'records': [{'event_id': 'x:1', 'source_id': 'x'}]}))
    every = []
    for p in env['events'].glob('*.json'):
        if p != env['path']:
            every.extend(json.loads(p.read_text()).get('records', []))
    wanted = [t for t in every if t.get('source_id') in M.LINK_SOURCES
              or (t.get('npdes_permit'), t.get('outfall_id')) in {(r['npdes_permit'], r['outfall_id']) for r in records}]
    assert M.link_targets(records, env['events'], env['path']) == wanted


def test_link_skips_unchanged_inputs_and_reruns_on_a_changed_input(env, tmp_path, monkeypatch, capsys):
    records, targets = world(5)
    write_world(env['events'], records, targets)
    expected = full_link(env['events'], tmp_path)
    assert L.main() == 0
    assert env['path'].read_bytes() == expected
    written = env['path'].read_bytes()
    # unchanged inputs: nothing linked, nothing written, one line
    capsys.readouterr()
    monkeypatch.setattr(L, 'link_records', lambda *a: pytest.fail('unchanged inputs are not linked again'))
    assert L.main() == 0
    assert env['path'].read_bytes() == written
    assert len(capsys.readouterr().out.splitlines()) == 1
    # a feed that rewrote its header or a field the link does not read is not a changed input
    flat = env['events'] / 'ca-swrcb-ciwqs-spills-flatfile.json'
    doc = json.loads(flat.read_text())
    doc['fetched_at'] = LATER
    for t in doc['records']:
        t['fetched_at'] = LATER
        t['advice_text'] = 'rewritten each hour'
    M.write_json(flat, doc)
    M.write_json(env['events'] / 'ny-dec-sprtk.json', {'records': [{'event_id': 'ny-dec-sprtk:new', 'npdes_permit': 'NY1'}]})
    assert L.main() == 0
    assert env['path'].read_bytes() == written
    monkeypatch.setattr(L, 'link_records', M.link_records)
    # a changed input: a CIWQS record now cited by an eSMR record's spill ID
    doc['records'][0]['duplicate_of'] = None
    doc['records'][0]['source_record_id'] = '999'
    M.write_json(flat, doc)
    expected = full_link(env['events'], tmp_path)
    assert L.main() == 0
    assert env['path'].read_bytes() == expected
    # a changed eSMR file (a new pull) is linked again in full
    esmr = json.loads(env['path'].read_text())
    esmr['records'][0]['raw']['rows'][0]['comments'] = 'Cal OES control number 26-0004'
    M.write_json(env['path'], esmr)
    expected = full_link(env['events'], tmp_path)
    assert L.main() == 0
    assert env['path'].read_bytes() == expected


@pytest.mark.parametrize('field', ['npdes_permit', 'outfall_id', 'started_at', 'time_precision', 'source_url',
                                   'event_id', 'duplicate_of', 'source_record_id'])
def test_each_field_the_link_reads_is_an_input(env, tmp_path, field):
    records, targets = world(2)
    write_world(env['events'], records, targets)
    assert L.main() == 0
    dmr = env['events'] / 'fed-echo-dmr.json'
    name = dmr if field in ('npdes_permit', 'outfall_id', 'started_at', 'time_precision', 'source_url') else \
        env['events'] / 'ca-swrcb-ciwqs-spills-flatfile.json'
    doc = json.loads(name.read_text())
    doc['records'][1][field] = 'changed'
    M.write_json(name, doc)
    now = L.inputs_digest(M.link_targets(records, env['events'], env['path']))
    assert json.loads(L.state_file().read_text())['inputs'] != now
    expected = full_link(env['events'], tmp_path)
    assert L.main() == 0
    assert env['path'].read_bytes() == expected


class Recording(dict):
    """A target that notes every key the link reads from it (and from its raw)."""
    seen = set()

    def __init__(self, value, prefix=''):
        super().__init__({k: Recording(v, k + '.') if k == 'raw' and isinstance(v, dict) else v
                          for k, v in value.items()})
        self.prefix = prefix

    def __getitem__(self, key):
        Recording.seen.add(self.prefix + key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        Recording.seen.add(self.prefix + key)
        return super().get(key, default)


def test_digest_covers_every_field_the_link_reads():
    records, targets = world(4)
    Recording.seen = set()
    M.link_records(records, [Recording(t) for t in targets])
    read = {k for k in Recording.seen}
    covered = set(M.LINK_FIELDS) | {'raw.' + k for k in M.LINK_RAW_FIELDS} | {'raw'}
    assert read <= covered, read - covered
