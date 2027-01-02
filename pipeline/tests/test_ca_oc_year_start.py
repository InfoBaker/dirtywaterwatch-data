"""Orange County's closure charts at the turn of a year (ingest/ca_oc_beaches.py main).

The county posts a year's chart some time after the year begins: on 2027-01-01 its download page listed charts to
2026. The clock is pinned through OC.clock, the HTTP session is stubbed and no host is asked anything. Chart texts are the
fixtures of tests/test_ca_county_beaches.py (fixtures/ca_county_beaches); the 2027 chart is the 2026 text with its
year changed (invented). Download pages are built here in the county's link form.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ingest import ca_oc_beaches as OC

FIX = Path(__file__).parent / 'fixtures' / 'ca_county_beaches'
CHART_2025 = (FIX / 'oc_closures_2025.txt').read_text()
CHART_2026 = (FIX / 'oc_closures_2026.txt').read_text()
CHART_2027 = CHART_2026.replace('2026', '2027').replace('26-035', '27-035')
CHART_2024 = CHART_2025.replace('2025', '2024').replace('25-0', '24-0')
TEXTS = {2024: CHART_2024, 2025: CHART_2025, 2026: CHART_2026, 2027: CHART_2027}
JAN_1 = datetime(2027, 1, 1, 17, 29, tzinfo=timezone.utc)
JULY = datetime(2027, 7, 15, 18, 0, tzinfo=timezone.utc)


def download_page(years, extra=''):
    links = ''.join(f'<li><a href="{OC.chart_url(y)}">{y} Closure Chart</a></li>' for y in years)
    return f'<html><body><h1>Downloads</h1><ul>{links}{extra}</ul></body></html>'


@pytest.fixture
def run(tmp_path, monkeypatch):
    asked = []

    def go(now, page, argv=(), state=None):
        asked.clear()
        monkeypatch.setattr(OC, 'clock', lambda: now)

        class Answer:
            def __init__(self, url):
                self.text = (FIX / 'oc_current.html').read_text() if url == OC.PAGE else page
                self.content = url.encode()

        def get(session, url):
            asked.append(url)
            if url not in (OC.PAGE, OC.DOWNLOAD) and not any(url == OC.chart_url(y) for y in TEXTS):
                raise AssertionError(url)
            return Answer(url)

        def pdf_text(data):
            return next(TEXTS[y] for y in TEXTS if OC.chart_url(y).encode() == data)

        monkeypatch.setattr(OC, 'get', get)
        monkeypatch.setattr(OC, 'pdf_text', pdf_text)
        out, state_path = tmp_path / 'events.json', tmp_path / 'state.json'
        if state is not None:
            state_path.write_text(json.dumps(state))
        code = OC.main(['--out', str(out), '--state', str(state_path), *argv])
        saved = json.loads(state_path.read_text()) if state_path.exists() else {}
        return code, json.loads(out.read_text()), saved, list(asked)
    return go


@pytest.fixture(autouse=True)
def no_session(monkeypatch):
    """A stand-in HTTP session: every request goes through the stubbed OC.get."""
    class Session:
        def __init__(self):
            self.headers = {}
    monkeypatch.setattr(OC.requests, 'Session', Session)


def chart_ids(doc):
    return {r['source_record_id'] for r in doc['records'] if r['raw'].get('collection') == 'chart'}


@pytest.mark.parametrize('now', [JAN_1, JULY], ids=['jan-1', 'july'])
def test_last_years_chart_listed_and_none_for_this_year_is_a_clean_check(run, now):
    code, doc, state, asked = run(now, download_page([2024, 2025, 2026]))
    assert code == 0 and doc['ok'] is True and doc['error'] is None
    assert doc['meta']['charts_read'] == [2026] and doc['meta']['charts_listed'] == [2024, 2025, 2026]
    assert state['charts_checked_at'] == now.strftime('%Y-%m-%dT%H:%M:%SZ')
    assert OC.chart_url(2026) in asked and OC.chart_url(2025) not in asked
    assert 'closure-26-035' in chart_ids(doc)


def test_a_page_with_neither_this_years_chart_nor_last_years_is_an_error_and_keeps_the_records(run, tmp_path):
    from common import write_events
    archive = OC.chart_records(CHART_2025, OC.chart_url(2025), '2026-11-28T13:00:00Z', 2025)
    write_events(OC.SOURCE_ID, archive, path=tmp_path / 'events.json')
    code, doc, state, asked = run(JAN_1, download_page([2024, 2025]),
                                  state={'charts_checked_at': '2026-12-31T16:05:57Z'})
    assert code == 1 and doc['ok'] is False
    assert doc['error'] == 'ValueError: county closure charts for this year and last are unavailable'
    assert state == {'charts_checked_at': '2026-12-31T16:05:57Z'}
    assert doc['meta']['charts_read'] == [] and doc['meta']['charts_listed'] == [2024, 2025]
    for r in archive:
        assert next(x for x in doc['records'] if x['event_id'] == r['event_id']) == r


def test_a_page_with_this_years_chart_reads_both_years(run):
    code, doc, state, asked = run(JAN_1, download_page([2025, 2026, 2027]))
    assert code == 0 and doc['ok'] is True
    assert doc['meta']['charts_read'] == [2026, 2027] and doc['meta']['charts_listed'] == [2025, 2026, 2027]
    assert {'closure-26-035', 'closure-27-035'} <= chart_ids(doc)
    assert state['charts_checked_at'] == '2027-01-01T17:29:00Z'


@pytest.mark.parametrize('extra', [
    '<li><a href="/wp-content/uploads/2027-Closures-OCBeachInfo.pdf">Closure chart</a></li>',
    '<li><a href="https://www.ocbeachinfo.com/wp-content/uploads/beach-report.pdf">2027 Beach Closures</a></li>',
    '<li><a href="/wp-content/uploads/2027-Closures.pdf?v=2">2027 Closures</a></li>',
    '<li><a href="/wp-content/uploads/2027-Closures.pdf#page=1">2027 Closures</a></li>',
    '<li><a href="/wp-content/uploads/Closure-Chart-2027-for-OCBeachInfo.pdf?v=2">Closure Chart</a></li>',
    '<li><a href="/wp-content/uploads/2027-Closures%2Epdf">2027 Closures</a></li>',
    '<li><a href="/wp-content/uploads/2027-Closures.p%64f">2027 Closures</a></li>',
    '<li><a href="/wp-content/uploads/Beach_Closure_2027.pdf">Beach report</a></li>',
], ids=['address', 'label', 'query', 'fragment', 'chart-name-with-query', 'encoded-dot', 'encoded-letter',
        'underscores'])
def test_a_closure_pdf_for_this_year_in_another_form_is_an_error_of_the_check(run, extra):
    code, doc, state, asked = run(JAN_1, download_page([2024, 2025, 2026], extra))
    assert code == 1 and doc['ok'] is False
    assert doc['error'] == 'ValueError: county download page links a closure PDF for this year that is not in the chart form'
    assert doc['meta']['charts_read'] == [2026] and 'closure-26-035' in chart_ids(doc)
    assert 'charts_checked_at' not in state


@pytest.mark.parametrize('extra', [
    '<li><a href="https://elsewhere.example/2027-closures.pdf">2027 Closures</a></li>',       # another host
    '<li><a href="/wp-content/uploads/2026-Closures-summary.pdf">2026 closures</a></li>',       # another year
    '<li><a href="/wp-content/uploads/2027-water-quality.pdf">2027 report</a></li>',            # no "closure"
    '<li><a href="/download/2027-closures/">2027 Closures</a></li>',                            # no PDF
    # the upload folder names the year of the upload, not of the chart
    '<li><a href="/wp-content/uploads/2027/01/Beach-Closure-Statistics-2026.pdf">2026 closures</a></li>',
    # "closure" inside another word
    '<li><a href="/wp-content/uploads/2027-disclosure.pdf">2027 Financial Disclosure</a></li>',
], ids=['host', 'year', 'word', 'pdf', 'upload-folder', 'disclosure'])
def test_the_guard_stays_narrow(run, extra):
    code, doc, state, asked = run(JAN_1, download_page([2024, 2025, 2026], extra))
    assert code == 0 and doc['ok'] is True and state['charts_checked_at']


def test_with_this_years_chart_listed_another_closure_pdf_for_the_year_is_no_error(run):
    extra = '<li><a href="/wp-content/uploads/2027-Closures.pdf?v=2">2027 Closures</a></li>'
    code, doc, state, asked = run(JAN_1, download_page([2025, 2026, 2027], extra))
    assert code == 0 and doc['ok'] is True and doc['error'] is None
    assert doc['meta']['charts_read'] == [2026, 2027] and state['charts_checked_at'] == '2027-01-01T17:29:00Z'


def test_backfill_reads_every_listed_chart_from_its_year(run):
    code, doc, state, asked = run(JAN_1, download_page([2024, 2025, 2026]), argv=['--backfill', '2024'])
    assert code == 0 and doc['ok'] is True
    assert doc['meta']['charts_read'] == [2024, 2025, 2026]
    assert {'closure-24-003', 'closure-25-003', 'closure-26-035'} <= chart_ids(doc)


def test_backfill_with_nothing_listed_in_its_window_is_an_error(run):
    code, doc, state, asked = run(JAN_1, download_page([2020, 2021]), argv=['--backfill', '2024'])
    assert code == 1 and doc['error'] == 'ValueError: county closure charts for this year and last are unavailable'
    assert doc['meta']['charts_read'] == []


def test_the_check_stays_daily(run):
    code, doc, state, asked = run(JAN_1, download_page([2024, 2025, 2026]),
                                  state={'charts_checked_at': '2027-01-01T05:00:00Z'})
    assert code == 0 and asked == [OC.PAGE] and state == {'charts_checked_at': '2027-01-01T05:00:00Z'}
    code, doc, state, asked = run(datetime(2027, 1, 2, 5, 0, 1, tzinfo=timezone.utc), download_page([2024, 2025, 2026]),
                                  state={'charts_checked_at': '2027-01-01T05:00:00Z'})
    assert code == 0 and OC.DOWNLOAD in asked and state['charts_checked_at'] == '2027-01-02T05:00:01Z'
