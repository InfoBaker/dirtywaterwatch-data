"""LA County's press release archive at the year change: on 2027-01-01, from midnight Pacific time, the index answered
with the listing's title, a "2027 Health Advisories" heading and the words "No New Health Alerts at this time", with no
total line and no notice. The current year's index holding no notice is an empty year (no fault, earlier records kept);
the same page for another year, a page that is not the index, and notices without a total stay faults. The pages here
are invented, shaped like the county's."""
import json
import shutil
from pathlib import Path

import pytest

from ingest import ca_lacounty_beaches as LA

FIX = Path(__file__).parent / 'fixtures' / 'ca_local_beaches'
TITLE = '<title>LISTING OF L.A. COUNTY DPH HEALTH ADVISORY PRESS RELEASES</title>'


def page(year=2027, middle='<center>No New Health Alerts at this time</center>', title=TITLE):
    return (f'<html><head>{title}</head><body><main><h1>Department of Public Health</h1>'
            f'<h4>{year} Health Advisories</h4>{middle}</main></body></html>')


ROW = ('<div class="row"><div class="col-2">January 1</div><div class="col-8">Ocean Water Warning</div>'
       '<form><input type="hidden" value="5600" name="prid"></form></div>')


@pytest.fixture
def new_year(monkeypatch):
    monkeypatch.setattr(LA, 'current_year', lambda: 2027)


@pytest.mark.parametrize('body', [
    page(),                                                                       # as served on 2027-01-01
    page(middle='<p>Total number of Records: 0</p>'),                             # a zero total
    page(middle='<p>Total number of Records: 0</p><center>No New Health Alerts at this time</center>'),
])
def test_the_current_years_index_with_no_notice_is_an_empty_year(new_year, body):
    assert LA.parse_index(body) == ([], 0, None)
    assert LA.fetch_index(lambda url: body) == []


@pytest.mark.parametrize('body, words', [
    (page(year=2026), 'Missing LA archive year or total'),                        # another year, empty
    (page(title='<title>Error</title>'), 'Missing LA archive year or total'),      # not the listing
    ('<html><body>Request unsuccessful. Incident ID: 0</body></html>', 'Missing LA archive year or total'),
    (page(middle=ROW), 'Missing LA archive year or total'),                       # a notice and no total
    (page(middle=ROW + 'No New Health Alerts at this time'), 'Missing LA archive year or total'),
    (page(middle=ROW.replace('"', "'") + 'No New Health Alerts at this time'), 'Missing LA archive year or total'),
    (page(middle=ROW.replace('name="prid"', 'NAME = "prid" ') + 'No New Health Alerts at this time'),
     'Missing LA archive year or total'),
    (page(middle='<a href="mediapubhpdetail.cfm?prid=5600">Ocean Water Warning</a>No New Health Alerts at this time'),
     'Missing LA archive year or total'),
    (page(middle="<a href='?start=26'> Next </a>No New Health Alerts at this time"), 'Missing LA archive year or total'),
    (page(year=2026, middle='<p>Total number of Records: 0</p>'), 'did not return its published total'),
    (page(title='<title>Error</title>', middle='<p>Total number of Records: 0</p>'),
     'did not return its published total'),
    (page(middle='<center>Something else</center>'), 'Missing LA archive year or total'),
    (page(middle='<p>Total number of Records: 3</p>'), 'did not return its published total'),
])
def test_anything_else_stays_a_fault(new_year, body, words):
    with pytest.raises(ValueError, match=words):
        LA.fetch_index(lambda url: body)


def test_in_december_the_next_years_empty_page_is_a_fault(monkeypatch):
    monkeypatch.setattr(LA, 'current_year', lambda: 2026)
    with pytest.raises(ValueError, match='Missing LA archive year or total'):
        LA.fetch_index(lambda url: page(year=2027))


def test_the_year_is_pacific_time(monkeypatch):
    from datetime import datetime, timezone

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 1, 7, 59, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(LA, 'datetime', Frozen)
    assert LA.current_year() == 2026                       # 23:59 on Dec. 31 in Los Angeles


def test_the_reader_reads_the_empty_year_and_keeps_every_record(tmp_path, monkeypatch):
    saved = tmp_path / 'saved'
    saved.mkdir()
    for name in ('la.kml', 'pr-5501.html'):
        shutil.copyfile(FIX / name, saved / name)
    (saved / 'la.html').write_text('Beach Water Quality')
    out, state = tmp_path / 'events.json', tmp_path / 'state.json'
    args = ['--directory', str(saved), '--out', str(out), '--state', str(state)]
    # December 2026: the index lists one notice
    real = LA.fetch_index
    monkeypatch.setattr(LA, 'fetch_index', lambda get: [
        {'id': '5501', 'date': 'November 25, 2026', 'title': 'Ocean Water Warning'}])
    monkeypatch.setattr(LA, 'now_iso', lambda: '2026-12-31T20:00:00Z')
    assert LA.main(args) == 0
    before = json.loads(out.read_text())
    cache = json.loads(state.read_text())['releases']
    # 2027-01-01: the index for the new year holds no notice
    monkeypatch.setattr(LA, 'fetch_index', real)
    monkeypatch.setattr(LA, 'current_year', lambda: 2027)
    monkeypatch.setattr(LA, 'now_iso', lambda: '2027-01-01T12:12:00Z')
    (saved / 'index-0.html').write_text(page())
    assert LA.main(args) == 0
    after = json.loads(out.read_text())
    assert after['ok'] is True and not after.get('error')
    assert {r['event_id'] for r in after['records']} == {r['event_id'] for r in before['records']}
    press = {r['event_id']: r for r in after['records'] if r['raw'].get('action_kind')}
    held = {r['event_id']: r for r in before['records'] if r['raw'].get('action_kind')}
    diffs = {k for i in held for k in set(held[i]) | set(press[i]) if held[i].get(k) != press[i].get(k)}
    raw_diffs = {k for i in held for k in set(held[i]['raw']) | set(press[i]['raw'])
                 if held[i]['raw'].get(k) != press[i]['raw'].get(k)}
    # only the stamps of each read move: our read time and when the county's map last showed the area
    assert press.keys() == held.keys() and diffs <= {'fetched_at', 'raw'} and raw_diffs <= {'_last_seen_in_source'}
    assert json.loads(state.read_text())['releases'] == cache
    assert after['meta']['archive_by_year'] == {'2026': 1}
