"""The operator SSO reader's run budget, per-document limit, checkpoints and conditional rechecks.

Production run 46224585867 (2026-11-29): the reader held its 600 s cap and wrote no events file. One document may not
hold the reader; a run keeps its own budget, writes what it has, and the next run resumes; an unchanged document is
neither downloaded nor parsed again.
"""
import hashlib
import io
import json
import sys
import time
from datetime import datetime, timedelta

import pytest

from ingest import oh_sso_annual as S
from ingest import oh_cso_history as H

NOW = '2026-11-29T06:00:00Z'
OP = {'id': 'example', 'name': 'Example Ohio utility', 'permit': 'OH0012345'}
EPA_LINES = ['Annual SSO report', 'Table 2: SSO Event Information',
             '07/01/2025   301   Example Creek   0.002 [MG]', '07/09/2025   302   Example Creek   0.010 [MG]']


def later(**kw):
    return (datetime.fromisoformat(NOW.replace('Z', '+00:00')) + timedelta(**kw)).isoformat().replace('+00:00', 'Z')


def text_pdf(lines):
    """A small synthetic one-page PDF with a text layer (no personal data)."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Courier')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    stream = DecodedStreamObject()
    stream.set_data(('BT /F1 9 Tf 30 750 Td 12 TL ' + ' '.join(f'({s}) Tj T*' for s in lines) + ' ET').encode())
    page[NameObject('/Contents')] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def reviewed(url, body, site='401'):
    return {'url': url, 'operator': OP, 'format': 'reviewed', 'sha256': hashlib.sha256(body).hexdigest(),
            'observations': [{'date': '06/02/2025', 'site': site, 'water': 'Example Creek', 'volume': '0.001',
                              'unit': 'MG', 'page': 1, 'source_text': 'Synthetic checked row'}]}


class Resp:
    def __init__(self, body=b'', status=200, headers=None):
        self.content = body
        self.status_code = status
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise S.requests.HTTPError(f'HTTP {self.status_code}')


class Site:
    """Serves bodies by URL; answers 304 to a matching If-None-Match or If-Modified-Since."""

    def __init__(self, docs, clock=None, step=0.0):
        self.docs = dict(docs)
        self.calls = []
        self.clock = clock
        self.step = step
        self.stop_at = None

    def get(self, url, **kw):
        headers = dict(kw.get('headers') or {})
        self.calls.append((url, headers))
        if self.clock is not None:
            self.clock.t += self.step
        if self.stop_at is not None and len(self.calls) == self.stop_at:
            raise S.Stopped('stopped by signal')
        body, etag, modified = self.docs[url]
        if etag and headers.get('If-None-Match') == etag:
            return Resp(b'', 304)
        if modified and headers.get('If-Modified-Since') == modified:
            return Resp(b'', 304)
        out = {}
        if etag:
            out['ETag'] = etag
        if modified:
            out['Last-Modified'] = modified
        return Resp(body, 200, out)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture(autouse=True)
def _no_raw_saves(monkeypatch):
    monkeypatch.setattr(S, 'save_raw', lambda *a, **k: None)


def test_child_extraction_matches_in_process_text_and_rows():
    pdf = text_pdf(EPA_LINES)
    ex = S.Extractor(pdf, time.monotonic() + 60)
    assert ex.text() == H.pdf_text(pdf)
    doc = {'url': 'https://example.org/a.pdf', 'operator': OP, 'format': 'epa4238'}
    direct = S.parse_document(pdf, doc, NOW)
    isolated = S.parse_document(pdf, doc, NOW, S.Extractor(pdf, time.monotonic() + 60))
    assert direct == isolated and len(direct) == 2


def test_child_failure_is_a_recorded_read_error_not_a_crash():
    with pytest.raises(ValueError):
        S.Extractor(b'%PDF-1.4 truncated and unreadable', time.monotonic() + 60).text()


def test_slow_document_is_recorded_not_read_and_retried_on_a_later_day(tmp_path, monkeypatch):
    monkeypatch.setattr(S, 'extract_argv', lambda kind, src, dst: [sys.executable, '-c', 'import time; time.sleep(30)'])
    monkeypatch.setattr(S, 'EXTRACT_LIMIT_S', 2)
    slow, fast = 'https://example.org/slow.pdf', 'https://example.org/fast.pdf'
    body = b'checked scan'
    site = Site({slow: (text_pdf(EPA_LINES), None, None), fast: (body, None, None)})
    docs = [{'url': slow, 'operator': OP, 'format': 'epa4238'}, reviewed(fast, body)]
    path = tmp_path / 'state.json'
    began = time.monotonic()
    rows, meta = S.refresh_documents(docs, path, NOW, site, pause=False)
    assert time.monotonic() - began < 20
    assert slow in meta['not_read'] and 'longer than' in meta['not_read'][slow]
    assert [r['outfall_id'] for r in rows] == ['401']
    saved = json.loads(path.read_text())['documents']
    assert saved[slow]['parse'] == 'timeout' and saved[fast]['parse'] == 'read'
    # the next hourly run neither downloads nor parses either document; the not-read document stays listed
    rows, meta = S.refresh_documents(docs, path, later(hours=1), site, pause=False)
    assert len(site.calls) == 2 and slow in meta['not_read']
    # a day later the slow document is tried again; the read one waits for its weekly check
    S.refresh_documents(docs, path, later(hours=25), site, pause=False)
    assert [u for u, _ in site.calls[2:]] == [slow]


def test_budget_stop_writes_partial_events_with_progress_and_the_next_run_resumes(tmp_path):
    clock = Clock()
    urls = [f'https://example.org/r{i}.pdf' for i in range(3)]
    bodies = [f'checked scan {i}'.encode() for i in range(3)]
    site = Site({u: (b, None, None) for u, b in zip(urls, bodies)}, clock=clock, step=200)
    catalog = {'operators': [dict(OP, documents=[{k: v for k, v in reviewed(u, b, site=f'40{i}').items() if k != 'operator'}
                                                 for i, (u, b) in enumerate(zip(urls, bodies))])]}
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    assert S.run(catalog, state, out, NOW, site, budget=420, clock=clock, pause=False) == 1
    doc = json.loads(out.read_text())
    assert doc['ok'] is False and doc['partial_at'] and '1 document still to read' in doc['error']
    assert doc['meta']['still_to_read'] == [urls[2]]
    assert sorted(r['outfall_id'] for r in doc['records']) == ['400', '401']
    assert set(json.loads(state.read_text())['documents']) == set(urls[:2])
    clock.t = 0
    assert S.run(catalog, state, out, later(hours=1), site, budget=420, clock=clock, pause=False) == 0
    assert [u for u, _ in site.calls[2:]] == [urls[2]]
    doc = json.loads(out.read_text())
    assert doc['ok'] is True and sorted(r['outfall_id'] for r in doc['records']) == ['400', '401', '402']
    assert not doc['meta']['still_to_read']


def test_a_stop_signal_mid_run_still_writes_the_events_file(tmp_path):
    urls = [f'https://example.org/s{i}.pdf' for i in range(3)]
    bodies = [f'checked scan {i}'.encode() for i in range(3)]
    site = Site({u: (b, None, None) for u, b in zip(urls, bodies)})
    site.stop_at = 2
    catalog = {'operators': [dict(OP, documents=[{k: v for k, v in reviewed(u, b, site=f'50{i}').items() if k != 'operator'}
                                                 for i, (u, b) in enumerate(zip(urls, bodies))])]}
    out = tmp_path / 'events.json'
    assert S.run(catalog, tmp_path / 'state.json', out, NOW, site, pause=False) == 1
    doc = json.loads(out.read_text())
    assert [r['outfall_id'] for r in doc['records']] == ['500']
    assert doc['meta']['still_to_read'] == urls[1:] and 'still to read' in doc['error']


def test_unchanged_document_is_checked_conditionally_and_never_reparsed(tmp_path, monkeypatch):
    url = 'https://example.org/annual.pdf'
    pdf = text_pdf(EPA_LINES)
    site = Site({url: (pdf, '"v1"', None)})
    parsed = []
    original = S.parse_document

    def counting(*args):
        parsed.append(args[1]['url'])
        return original(*args)

    monkeypatch.setattr(S, 'parse_document', counting)
    docs = [{'url': url, 'operator': OP, 'format': 'epa4238'}]
    path = tmp_path / 'state.json'
    first, _ = S.refresh_documents(docs, path, NOW, site, pause=False)
    assert len(parsed) == 1 and len(first) == 2
    S.refresh_documents(docs, path, later(hours=1), site, pause=False)
    assert len(site.calls) == 1                       # inside the week: no request at all
    week, meta = S.refresh_documents(docs, path, later(days=8), site, pause=False)
    assert site.calls[-1][1].get('If-None-Match') == '"v1"' and len(parsed) == 1
    assert [r['event_id'] for r in week] == [r['event_id'] for r in first] and not meta['errors']
    assert all(r['raw']['_last_seen_in_source'] == later(days=8) for r in week)
    # validators dropped by the host: the same bytes are recognised by their digest
    site.docs[url] = (pdf, None, None)
    S.refresh_documents(docs, path, later(days=16), site, pause=False)
    assert len(parsed) == 1
    # changed bytes are parsed
    site.docs[url] = (text_pdf(EPA_LINES[:3]), None, None)
    S.refresh_documents(docs, path, later(days=24), site, pause=False)
    assert len(parsed) == 2
    # force reads and parses again
    S.refresh_documents(docs, path, later(days=24), site, force=True, pause=False)
    assert len(parsed) == 3 and 'If-None-Match' not in site.calls[-1][1]


def test_a_reader_code_change_parses_the_saved_document_again(tmp_path, monkeypatch):
    url = 'https://example.org/annual.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"v1"', None)})
    docs = [{'url': url, 'operator': OP, 'format': 'epa4238'}]
    path = tmp_path / 'state.json'
    S.refresh_documents(docs, path, NOW, site, pause=False)
    monkeypatch.setattr(S, 'CODE_VERSION', 'changed')
    S.refresh_documents(docs, path, later(days=8), site, pause=False)
    assert 'If-None-Match' not in site.calls[-1][1]
    assert json.loads(path.read_text())['documents'][url]['parse'] == 'read'


def test_known_parse_error_stays_listed_on_warm_runs_without_a_reparse(tmp_path):
    url = 'https://example.org/scan.pdf'
    site = Site({url: (text_pdf(['A scanned cover page']), '"s1"', None)})
    docs = [{'url': url, 'operator': OP, 'format': 'epa4238'}]
    path = tmp_path / 'state.json'
    _, meta = S.refresh_documents(docs, path, NOW, site, pause=False)
    assert 'absent or image-only' in meta['errors'][url]
    _, meta = S.refresh_documents(docs, path, later(hours=2), site, pause=False)
    assert len(site.calls) == 1 and 'absent or image-only' in meta['errors'][url]
    _, meta = S.refresh_documents(docs, path, later(days=8), site, pause=False)
    assert site.calls[-1][1].get('If-None-Match') == '"s1"' and 'absent or image-only' in meta['errors'][url]


def test_warm_run_makes_no_request_and_indexes_are_checked_daily(tmp_path):
    index = 'https://example.org/reports/'
    report = 'https://example.org/reports/2025.pdf'
    site = Site({index: (b'<a href="2025.pdf">2025 SSO annual report</a>', None, 'Sat, 28 Nov 2026 10:00:00 GMT'),
                 report: (text_pdf(EPA_LINES), '"r1"', None)})
    catalog = {'operators': [dict(OP, indexes=[{'url': index, 'match': r'SSO.*report'}], default_format='epa4238',
                                  documents=[])]}
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    assert S.run(catalog, state, out, NOW, site, pause=False) == 0
    assert [u for u, _ in site.calls] == [index, report]
    began = time.monotonic()
    assert S.run(catalog, state, out, later(hours=1), site, pause=False) == 0
    assert time.monotonic() - began < 5 and len(site.calls) == 2
    assert len(json.loads(out.read_text())['records']) == 2
    S.run(catalog, state, out, later(hours=25), site, pause=False)
    assert [u for u, _ in site.calls[2:]] == [index]
    assert site.calls[2][1].get('If-Modified-Since') == 'Sat, 28 Nov 2026 10:00:00 GMT'


def test_pdf_library_warnings_from_the_child_are_not_printed(tmp_path, monkeypatch, capfd):
    script = ("import json,sys; sys.stderr.write('Object 95 0 not defined.\\n'); "
              "json.dump({'text': '', 'warnings': 1}, open(sys.argv[1], 'w'))")
    monkeypatch.setattr(S, 'extract_argv', lambda kind, src, dst: [sys.executable, '-c', script, str(dst)])
    ex = S.Extractor(b'%PDF-1.4', time.monotonic() + 30)
    assert ex.text() == '' and ex.warnings == 1
    assert 'Object 95' not in capfd.readouterr().err


def test_a_document_cut_short_by_the_run_budget_is_still_to_read_not_slow(tmp_path, monkeypatch):
    monkeypatch.setattr(S, 'extract_argv', lambda kind, src, dst: [sys.executable, '-c', 'import time; time.sleep(30)'])
    monkeypatch.setattr(S, 'MIN_START_S', 1)
    url = 'https://example.org/big.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"b1"', None)})
    path = tmp_path / 'state.json'
    _, meta = S.refresh_documents([{'url': url, 'operator': OP, 'format': 'epa4238'}], path, NOW, site,
                                  pause=False, budget=3)
    assert meta['still_to_read'] == [url] and not meta['not_read']
    assert url not in json.loads(path.read_text())['documents']


def test_rows_live_in_one_file_per_document_and_a_saved_single_state_is_migrated(tmp_path):
    url = 'https://example.org/annual.pdf'
    path = tmp_path / 'state.json'
    rows = S.normalize([{'date': '07/01/2025', 'site': '301', 'water': 'Example Creek', 'page': 1,
                         'source_text': 'Synthetic row'}], OP, url, NOW)
    H.store_reports(path, {url + '?t=5': rows}, NOW)            # the layout saved before this change
    site = Site({url: (text_pdf(EPA_LINES), '"v1"', None)})
    got, _ = S.refresh_documents([{'url': url, 'operator': OP, 'format': 'epa4238'}], path, later(hours=1), site,
                                 pause=False)
    assert got == rows and not site.calls                      # migrated; not due inside the week
    state = json.loads(path.read_text())
    assert 'annual_reports' not in state and state['documents'][url]['checked_at'] == NOW
    assert json.loads(S.report_file(path, url).read_text())['records'] == rows
    got, _ = S.refresh_documents([{'url': url, 'operator': OP, 'format': 'epa4238'}], path, later(days=8), site,
                                 pause=False)
    assert {r['outfall_id'] for r in got} == {'301', '302'}    # the saved row is kept beside the new read
    assert len(path.read_text()) < 5000                        # the checkpoint holds no rows


def test_a_document_that_could_not_be_fetched_is_tried_again_the_next_day(tmp_path):
    url = 'https://example.org/annual.pdf'
    site = Site({url: (text_pdf(EPA_LINES), None, None)})
    calls = []

    class Flaky:
        def get(self, u, **kw):
            calls.append(u)
            if len(calls) == 1:
                raise S.requests.ConnectionError('offline')
            return site.get(u, **kw)

    docs = [{'url': url, 'operator': OP, 'format': 'epa4238'}]
    path = tmp_path / 'state.json'
    _, meta = S.refresh_documents(docs, path, NOW, Flaky(), pause=False)
    assert meta['errors'][url]
    S.refresh_documents(docs, path, later(hours=2), Flaky(), pause=False)
    assert len(calls) == 1
    rows, meta = S.refresh_documents(docs, path, later(hours=25), Flaky(), pause=False)
    assert len(calls) == 2 and len(rows) == 2 and not meta['errors']


class Index:
    def __init__(self, page):
        self.page = page

    def get(self, url, **kw):
        return Resp(self.page.encode())


def test_a_catalog_document_found_again_on_its_index_is_read_once(tmp_path):
    op = dict(OP, default_format='epa4238', indexes=[{'url': 'https://example.org/reports/', 'match': r'SSO.*Report'}],
              documents=[{'url': 'https://example.org/DocumentCenter/View/24779/October-2026-SSO-Report?bidId=',
                          'title': 'checked.pdf', 'format': 'epa4238'},
                         {'url': 'https://example.org/files/Water%20Recovery/2025_SSO-Report.pdf?t=2026061',
                          'title': 'wooster-like.pdf', 'format': 'epa4238'}])
    page = ('<a href="/DocumentCenter/View/24779">SSO Report - October 2026</a>'
            '<a href="/files/Water Recovery/2025_SSO-Report.pdf">2025 SSO Report</a>'
            '<a href="/DocumentCenter/View/24661">SSO Report - September 2026</a>')
    docs, _ = S.collect_documents({'operators': [op]}, tmp_path / 'indexes.json', NOW, Index(page), pause=False)
    assert sorted(d['url'] for d in docs) == sorted([
        'https://example.org/DocumentCenter/View/24779/October-2026-SSO-Report?bidId=',
        'https://example.org/files/Water%20Recovery/2025_SSO-Report.pdf',
        'https://example.org/DocumentCenter/View/24661'])


def test_only_the_newest_edition_of_a_cumulative_report_is_read(tmp_path):
    op = dict(OP, default_format='heights', indexes=[{'url': 'https://example.org/cd/', 'match': r'SSO Report|Annual Report'}],
              cumulative_editions={'match': r'^SSO Report - ', 'note': 'Each monthly report restates the whole matrix.'},
              documents=[{'url': 'https://example.org/DocumentCenter/View/24779/October-2026?bidId=',
                          'title': 'heights-2026-10.pdf', 'format': 'heights', 'report_period': '2026-10'},
                         {'url': 'https://example.org/DocumentCenter/View/3585', 'title': 'heights-2018-05.pdf',
                          'format': 'heights', 'report_period': '2018-05'}])
    page = ('<a href="/DocumentCenter/View/24900">SSO Report - November 2026</a>'
            '<a href="/DocumentCenter/View/24779">SSO Report - October 2026</a>'
            '<a href="/DocumentCenter/View/24661">SSO Report - September 2026</a>'
            '<a href="/DocumentCenter/View/10702">2021 Annual Report</a>')
    docs, meta = S.collect_documents({'operators': [op]}, tmp_path / 'indexes.json', NOW, Index(page), pause=False)
    assert sorted(d['url'].rsplit('/View/', 1)[1] for d in docs) == ['10702', '24779/October-2026?bidId=', '24900', '3585']
    gap = [g for g in meta['coverage_gaps'] if g.get('url', '').endswith('/24661')][0]
    assert 'earlier edition' in gap['reason']
    # no index edition newer than the catalog's newest: none of them is read
    page = page.replace('<a href="/DocumentCenter/View/24900">SSO Report - November 2026</a>', '')
    docs, _ = S.collect_documents({'operators': [op]}, tmp_path / 'indexes2.json', NOW, Index(page), pause=False)
    assert sorted(d['url'].rsplit('/View/', 1)[1] for d in docs) == ['10702', '24779/October-2026?bidId=', '3585']
