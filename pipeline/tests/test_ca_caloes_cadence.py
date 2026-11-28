"""Daily pulls and bounded, restorable validators; all input rows are synthetic."""
from copy import deepcopy
import shutil
import tarfile

import pytest
from ingest import ca_caloes as C
from test_ca_caloes import FETCH, URL, doc, legacy
from test_state_paths import SP


@pytest.fixture
def run_env(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'EVENTS_DIR', tmp_path / 'data/build/events')
    monkeypatch.setattr(C, 'CACHE_DIR', tmp_path / 'data/build/ca-caloes-files')
    monkeypatch.setattr(C, 'STATE_FILE', tmp_path / 'data/build/ca-caloes-state.json', raising=False)
    monkeypatch.setattr(C, 'now_iso', lambda: FETCH)
    monkeypatch.setattr(C, 'save_raw', lambda *a: tmp_path / 'raw')
    from build import redact
    monkeypatch.setattr(redact, 'redact_events', lambda r: r)
    return tmp_path


def saved(records):
    C.write_events(C.SOURCE_ID, records, path=C.EVENTS_DIR / f'{C.SOURCE_ID}.json')


def records():
    return C.read_json(C.EVENTS_DIR / f'{C.SOURCE_ID}.json', {})['records']


def test_not_due_has_no_session_no_write_and_one_line(run_env, monkeypatch, capsys):
    saved(C.build([doc([legacy()])], FETCH, [], []))
    C.write_json(C.STATE_FILE, {'last_attempt_at': FETCH, 'files': {}})
    before = (C.EVENTS_DIR / f'{C.SOURCE_ID}.json').read_bytes()
    monkeypatch.setattr(C.requests, 'Session', lambda: pytest.fail('no network session'))
    assert C.main([]) == 0
    assert (C.EVENTS_DIR / f'{C.SOURCE_ID}.json').read_bytes() == before
    assert capsys.readouterr().out.splitlines() == [f'{C.SOURCE_ID}: no pull due (last {FETCH})']


class Response:
    def __init__(self, status=200, payload=None, content=b'workbook', etag='v1'):
        self.status_code, self.payload, self.content = status, payload, content
        self.headers = {'ETag': etag, 'Last-Modified': 'Sat, 28 Nov 2026 17:00:00 GMT'}
        self.text = '<a href="https://www.caloes.ca.gov/2023.xlsx">archive</a>'
    def json(self): return self.payload
    def raise_for_status(self):
        if self.status_code >= 400: raise C.requests.HTTPError('synthetic outage')


class Session:
    def __init__(self, changed=(), failed=()):
        self.headers, self.calls = {}, []
        self.changed, self.failed = changed, failed
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url == C.DASHBOARD_URL:
            return Response(payload={'files': [{'url': u} for u in (URL, URL.replace('2024', '2025'), URL.replace('.xlsx', '.pdf'))]})
        if url == C.HISTORY_URL: return Response()
        if url in self.failed: return Response(503)
        if kwargs.get('headers') and url not in self.changed: return Response(304)
        return Response(content=b'%PDF-synthetic' if url.endswith('.pdf') else url.encode(), etag='v2' if url in self.changed else 'v1')


def setup_pull(monkeypatch, session):
    monkeypatch.setattr(C.requests, 'Session', lambda: session)
    monkeypatch.setattr(C, 'read_rows', lambda content: [legacy(**{'Control#': '24-0123' if b'2024' in content else '25-0123'})])
    monkeypatch.setattr(C, 'read_pdf', lambda *a: {'24-0123': {'CAUSE': 'Blockage'}})


def tomorrow(monkeypatch):
    monkeypatch.setattr(C, 'now_iso', lambda: '2026-11-29T17:00:00Z')


@pytest.mark.parametrize('prior_validators', [False, True])
@pytest.mark.parametrize('pdf_failure', ['http', 'decode'])
def test_pdf_failure_refetches_workbook_for_narrative_only_control(
        run_env, monkeypatch, prior_validators, pdf_failure):
    pdf = URL.replace('.xlsx', '.pdf')
    if prior_validators:
        saved([])
        C.write_state({'files': {URL: {'etag': 'old', 'last_modified': 'old',
                                      'fetched_at': '2026-11-27T17:00:00Z'}}})
    first = Session(changed=[URL], failed=[pdf] if pdf_failure == 'http' else [])
    setup_pull(monkeypatch, first)
    row = legacy(**{'Water?': 'No', 'Water Way': ''})
    monkeypatch.setattr(C, 'read_rows', lambda content: [row] if b'2024' in content else [
        legacy(**{'Control#': '25-0123'})])
    if pdf_failure == 'decode':
        def invalid_pdf(*args):
            raise ValueError('invalid PDF')
        monkeypatch.setattr(C, 'read_pdf', invalid_pdf)
    assert C.main([]) == 1
    assert [r['source_record_id'] for r in records()] == ['25-0123']
    partial_state = C.read_json(C.STATE_FILE, {})
    monkeypatch.setattr(C.requests, 'Session', lambda: pytest.fail('retried before due'))
    assert C.main([]) == 0

    tomorrow(monkeypatch)
    recovered = Session()
    monkeypatch.setattr(C.requests, 'Session', lambda: recovered)
    monkeypatch.setattr(C, 'read_pdf', lambda *args: {
        '24-0123': {'Description': 'Sewage threatens Example Creek.',
                    'pdf_source_url': pdf + '#page=1'}})
    assert C.main([]) == 0
    result = records()
    assert [r['source_record_id'] for r in result] == ['24-0123', '25-0123']
    assert result[0]['raw']['Description'] == 'Sewage threatens Example Creek.'
    assert result[0]['raw']['threatens_water'] is True
    assert result[0]['raw']['reports'][0]['row'] == row
    assert URL not in partial_state['files']
    assert partial_state['last_attempt_at'] == FETCH
    assert next(kw['headers'] for url, kw in recovered.calls if url == URL) == {}

    monkeypatch.setattr(C, 'now_iso', lambda: '2026-11-30T17:00:00Z')
    unchanged = Session()
    monkeypatch.setattr(C.requests, 'Session', lambda: unchanged)
    monkeypatch.setattr(C, 'read_rows', lambda *args: pytest.fail('unchanged workbook decoded'))
    monkeypatch.setattr(C, 'read_pdf', lambda *args: pytest.fail('unchanged PDF decoded'))
    assert C.main([]) == 0
    assert records() == result
    assert all(kw['headers']['If-None-Match'] for _, kw in unchanged.calls[2:])


def test_restore_unchanged_decodes_nothing_and_changed_decodes_only_itself(run_env, monkeypatch):
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    original = deepcopy(records())
    archive = run_env / 'build.tar.gz'
    SP.pack_build(archive, root=run_env)
    with tarfile.open(archive) as tf:
        assert 'data/build/ca-caloes-state.json' in tf.getnames()
        assert not any('decoded' in name for name in tf.getnames())
    shutil.rmtree(run_env / 'data/build')
    SP.unpack_build(archive, root=run_env)
    tomorrow(monkeypatch)
    session = Session()
    monkeypatch.setattr(C.requests, 'Session', lambda: session)
    monkeypatch.setattr(C, 'read_rows', lambda *a: pytest.fail('unchanged workbook decoded'))
    monkeypatch.setattr(C, 'read_pdf', lambda *a: pytest.fail('unchanged PDF decoded'))
    assert C.main([]) == 0
    assert records() == original
    for url, kw in session.calls[2:]:
        assert kw['headers']['If-None-Match'] == 'v1'
        assert kw['headers']['If-Modified-Since']
    monkeypatch.setattr(C, 'now_iso', lambda: '2026-11-30T17:00:00Z')
    changed = Session(changed=[URL])
    monkeypatch.setattr(C.requests, 'Session', lambda: changed)
    decoded = []
    def decode(content):
        decoded.append(content)
        return [legacy(CAUSE='Corrected cause')]
    monkeypatch.setattr(C, 'read_rows', decode)
    assert C.main([]) == 0
    assert decoded == [URL.encode()]
    expected = C.build([doc([legacy(CAUSE='Corrected cause')], published_at=None, file_updated_at=None,
                            fetched_at='2026-11-30T17:00:00Z')],
                       '2026-11-30T17:00:00Z', original, [])
    assert records() == expected


def test_same_inputs_match_existing_build(run_env, monkeypatch):
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    documents = [doc([legacy(**{'Control#': '24-0123'})], published_at=None, file_updated_at=None, fetched_at=FETCH,
                     details={'24-0123': {'CAUSE': 'Blockage'}}, pdf_fetched_at=FETCH, pdf_published_at=None),
                 doc([legacy(**{'Control#': '25-0123'})], url=URL.replace('2024', '2025'),
                     published_at=None, file_updated_at=None, fetched_at=FETCH)]
    expected = C.build(documents, FETCH, [], [])
    for actual, want in zip(records(), expected):
        for key in want:
            assert actual[key] == want[key], key


@pytest.mark.parametrize('failure', ['dashboard', 'file', 'decode'])
def test_failures_preserve_records_and_daily_attempt_clock(run_env, monkeypatch, failure):
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    previous = deepcopy(records())
    tomorrow(monkeypatch)
    session = Session(changed=[URL], failed=[URL] if failure == 'file' else [])
    monkeypatch.setattr(C.requests, 'Session', lambda: session)
    if failure == 'dashboard':
        monkeypatch.setattr(session, 'get', lambda *a, **k: (_ for _ in ()).throw(C.requests.Timeout()))
    if failure == 'decode':
        monkeypatch.setattr(C, 'read_rows', lambda *a: (_ for _ in ()).throw(ValueError('invalid workbook')))
    assert C.main([]) == 1
    assert records() == previous
    monkeypatch.setattr(C.requests, 'Session', lambda: pytest.fail('failed attempt retried too soon'))
    assert C.main([]) == 0
    assert records() == previous
    files = C.read_json(C.STATE_FILE, {})['files']
    if failure == 'dashboard':
        assert files[URL]['etag'] == 'v1'
    else:
        assert URL not in files


def test_validator_budget_is_enforced_without_replacing_good_state(run_env):
    C.write_state({'last_attempt_at': FETCH, 'files': {}})
    before = C.STATE_FILE.read_bytes()
    with pytest.raises(ValueError, match='budget'):
        C.write_state({'files': {'x': {'etag': 'x' * C.STATE_MAX_BYTES}}})
    assert C.STATE_FILE.read_bytes() == before
    assert len(before) < C.STATE_MAX_BYTES <= 64_000


def test_pdf_change_reuses_saved_workbook_and_keeps_other_records(run_env, monkeypatch):
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    previous = deepcopy(records())
    tomorrow(monkeypatch)
    pdf = URL.replace('.xlsx', '.pdf')
    monkeypatch.setattr(C.requests, 'Session', lambda: Session(changed=[pdf]))
    monkeypatch.setattr(C, 'read_rows', lambda *a: pytest.fail('unchanged workbook decoded'))
    decoded = []
    def decode(content, url):
        decoded.append(url)
        return {'24-0123': {'CAUSE': 'Updated PDF cause'}}
    monkeypatch.setattr(C, 'read_pdf', decode)
    assert C.main([]) == 0
    assert decoded == [pdf]
    assert records()[0]['raw']['CAUSE'] == 'Updated PDF cause'
    assert records()[0]['raw']['reports'] == previous[0]['raw']['reports']
    assert records()[1] == previous[1]


def test_partial_success_keeps_failed_records_and_commits_only_read_validators(run_env, monkeypatch):
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    previous = deepcopy(records())
    tomorrow(monkeypatch)
    other = URL.replace('2024', '2025')
    monkeypatch.setattr(C.requests, 'Session', lambda: Session(changed=[URL], failed=[other]))
    monkeypatch.setattr(C, 'read_rows', lambda *a: [legacy(CAUSE='Changed workbook cause')])
    assert C.main([]) == 1
    assert records()[0]['raw']['reports'][-1]['row']['CAUSE'] == 'Changed workbook cause'
    assert records()[1] == previous[1]
    files = C.read_json(C.STATE_FILE, {})['files']
    assert files[URL]['etag'] == 'v2' and other not in files


def test_build_failure_does_not_acknowledge_changed_file(run_env, monkeypatch):
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    previous = deepcopy(records())
    tomorrow(monkeypatch)
    monkeypatch.setattr(C.requests, 'Session', lambda: Session(changed=[URL]))
    monkeypatch.setattr(C, 'build', lambda *a: (_ for _ in ()).throw(ValueError('build failed')))
    assert C.main([]) == 1
    assert records() == previous
    assert C.read_json(C.STATE_FILE, {})['files'][URL]['etag'] == 'v1'


def test_success_removes_only_owned_obsolete_cache_files(run_env, monkeypatch):
    C.CACHE_DIR.mkdir(parents=True)
    old = C.CACHE_DIR / ('a' * 64 + '-decoded-v8.json')
    old.write_text('[]')
    unrelated = C.CACHE_DIR / 'keep.json'
    unrelated.write_text('{}')
    setup_pull(monkeypatch, Session())
    assert C.main([]) == 0
    assert not old.exists() and unrelated.exists()
    assert C.STATE_FILE.exists()


@pytest.mark.parametrize('at,due', [
    ('2026-11-29T16:59:59Z', False),
    ('2026-11-29T17:00:00Z', True),
    ('2026-11-27T17:00:00Z', True),
])
def test_daily_boundary(at, due):
    assert C.pull_due({'last_attempt_at': FETCH}, at) is due
